"""Headless chat automation through an installed browser.

Codelaboon drives a signed-in chat page over the Chrome DevTools Protocol using
Chrome, Edge, Chromium or Brave, or an already-running CDP endpoint; without
those it drives Firefox (or a fork) over WebDriver BiDi.  Each site gets its own
owner-only browser profile per engine.  The recommended way to sign in is
``codelaboon <site>-browser login``, which opens that profile in a normal window.
Without it, cookies and local storage are imported from a local browser profile
or an explicit export.
"""

from __future__ import annotations

import atexit
import http.client
import json
import os
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from codelaboon.paths import config_dir
from providers import browser_cookies, browser_custom, browser_firefox, browser_process, browser_sessions
from providers.browser_cdp import (
    CDPBridgeError,
    CDPClient,
    CDPError,
    CDPSession,
    close_page,
    get_cookies,
    open_page,
    set_cookies,
)

REPLY_TIMEOUT = 225.0
REPLY_STABLE_SECONDS = 1.5
ADDED_STABLE_SECONDS = 4.0  # Unrecognised markup gives weaker "finished" signals.
AUTOMATION_PATH = (
    Path(__file__).resolve().parent.parent
    / "codelaboon"
    / "integrations"
    / "chat-browser"
    / "cdp-automation.js"
)


class BrowserUnavailableError(RuntimeError):
    """No headless browser engine could be installed or started."""


class BrowserChatError(ValueError):
    """The signed-in chat page could not complete the request."""


# ``last.url`` is the chat of the last reply on this thread, so a conversation can be resumed.
# ``last.hung_up`` tells whether whoever asked for the current one is still waiting.
last = threading.local()
_open: set["HeadlessBrowser"] = set()


@atexit.register
def _close_all() -> None:
    """An engine may exit while a request of its is still running: take its browser along."""
    for browser in list(_open):
        browser.quit()


def _still_wanted() -> None:
    hung_up = getattr(last, "hung_up", None)
    if hung_up and hung_up():
        raise BrowserChatError("The engine that asked is no longer waiting, so this request was dropped.")


def headless_enabled() -> bool:
    """``CODELABOON_BROWSER_HEADLESS=0`` shows the window, e.g. to answer a site check."""
    return os.environ.get("CODELABOON_BROWSER_HEADLESS", "1").strip().lower() not in ("0", "false", "no")


def can_show_window() -> bool:
    """Whether a window may be opened on demand for a person to answer a site check.

    ``CODELABOON_BROWSER_HEADLESS=1`` keeps the browser hidden, and there is no window
    to open on a machine without a display or with a browser started by someone else.
    """
    if os.environ.get("CODELABOON_BROWSER_HEADLESS", "").strip() \
            or os.environ.get("CODELABOON_BROWSER_CDP_URL", "").strip():
        return False
    return os.name == "nt" or sys.platform == "darwin" \
        or bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def watch_enabled() -> bool:
    """Keep the window open and in view so the person can watch it work (the default).

    The ``browser_watch`` setting turns this off; ``CODELABOON_BROWSER_MINIMIZE``
    overrides the setting (``1`` minimizes, ``0`` never does).
    """
    override = os.environ.get("CODELABOON_BROWSER_MINIMIZE", "").strip()
    if override in ("0", "1"):
        return override == "0"
    from codelaboon import settings
    return settings.load()["browser_watch"]


# A site that needed a person once tends to refuse the hidden browser for a while.
WINDOW_MEMORY_SECONDS = 12 * 3600


def _window_marker(site: str) -> Path:
    return profile_dir(site) / "needs-window"


def _needed_window(site: str) -> bool:
    try:
        return time.time() - _window_marker(site).stat().st_mtime < WINDOW_MEMORY_SECONDS
    except OSError:
        return False


def _set_window(browser: Any, session: CDPSession, state: str) -> None:
    """Minimize or restore our own Chromium window. Firefox windows are left as they are."""
    if getattr(browser, "engine", "") != "chromium" or not session.target_id:
        return
    if state == "minimized" and watch_enabled():
        return
    try:
        window = browser.client.call("Browser.getWindowForTarget", {"targetId": session.target_id})["windowId"]
        browser.client.call("Browser.setWindowBounds", {"windowId": window, "bounds": {"windowState": state}})
    except (CDPError, CDPBridgeError, KeyError, TypeError):
        pass  # The window is a convenience; the chat works either way.


def _with_browser(site: str, start_url: str, run, *, watch: bool = False):
    """Run ``run`` in a window to be watched, or hidden until the site asks for a person."""
    if watch and can_show_window() and watch_enabled():
        with HeadlessBrowser(site, start_url=start_url, visible=True) as browser:
            return run(browser)
    tucked = can_show_window() and _needed_window(site)
    with HeadlessBrowser(site, start_url=start_url, **({"visible": True, "tucked": True} if tucked else {})) as browser:
        try:
            return run(browser)
        except BrowserCheckError:
            # Nothing was sent yet, so the request can safely start over.
            if tucked or not can_show_window():
                raise
    print("The site wants to check that you are there. Complete it in the browser window that opens.",
          file=sys.stderr, flush=True)
    with HeadlessBrowser(site, start_url=start_url, visible=True) as browser:
        result = run(browser)
    _window_marker(site).touch(mode=0o600)
    return result


def _browser_root() -> Path:
    return config_dir() / "browser"


def profile_dir(site: str) -> Path:
    root = _browser_root() / "profiles"
    path = root / site
    _private_dir(root)
    _private_dir(path)
    return path


def cookie_import_dir() -> Path:
    path = config_dir() / "browser-cookies"
    _private_dir(path)
    return path


def _private_dir(path: Path) -> None:
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        os.chmod(path, 0o700)
    except OSError:
        pass


def _private_file(path: Path) -> None:
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _discover_websocket(url: str, token: str | None = None) -> str:
    if url.startswith(("ws://", "wss://")):
        return url
    raw = url if "://" in url else "http://" + url
    parts = urlsplit(raw)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise BrowserUnavailableError(f"Unsupported CDP endpoint URL: {url}")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    connection_class = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    if parts.scheme == "https":
        connection = connection_class(parts.hostname, port, timeout=10.0, context=ssl.create_default_context())
    else:
        connection = connection_class(parts.hostname, port, timeout=10.0)
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        connection.request("GET", (parts.path.rstrip("/") if parts.path else "") + "/json/version", headers=headers)
        response = connection.getresponse()
        body = response.read(1024 * 1024)
    except Exception as error:
        raise BrowserUnavailableError(f"Could not query CDP endpoint {url}: {error}") from error
    finally:
        connection.close()
    if response.status != 200:
        raise BrowserUnavailableError(f"CDP endpoint {url} returned HTTP {response.status}.")
    try:
        data = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as error:
        raise BrowserUnavailableError(f"CDP endpoint {url} returned an invalid discovery response.") from error
    websocket = data.get("webSocketDebuggerUrl") if isinstance(data, dict) else None
    if not isinstance(websocket, str) or not websocket.startswith(("ws://", "wss://")):
        raise BrowserUnavailableError(f"CDP endpoint {url} did not advertise a WebSocket URL.")
    return websocket


def _read_tail(path: Path, limit: int = 600) -> str:
    try:
        with path.open("rb") as handle:
            handle.seek(0, os.SEEK_END)
            size = handle.tell()
            handle.seek(max(0, size - limit))
            return handle.read().decode("utf-8", "replace").strip()
    except OSError:
        return ""


class HeadlessBrowser:
    """Owner of one headless browser process and CDP connection."""

    def __init__(
        self,
        site: str,
        *,
        start_url: str | None = None,
        startup_timeout: float = 45.0,
        visible: bool = False,
        tucked: bool = False,
    ):
        self.headless = headless_enabled() and not visible
        self.tucked = tucked  # Visible, but minimized until the site asks for something.
        self.site = site
        self.start_url = start_url
        self.startup_timeout = startup_timeout
        self.client: CDPClient | None = None
        self.endpoint: str | None = None
        self.process: subprocess.Popen | None = None
        self.temp_directory: str | None = None
        self.log_handle: Any = None
        self.engine = ""
        self.storage_dir: Path | None = None
        self._closed = False

    def __enter__(self) -> "HeadlessBrowser":
        self.start()
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    def start(self) -> "HeadlessBrowser":
        self._closed = False
        configured = os.environ.get("CODELABOON_BROWSER_CDP_URL", "").strip()
        if configured:
            token = os.environ.get("CODELABOON_BROWSER_CDP_TOKEN") or None
            endpoint = _discover_websocket(configured, token)
            self.endpoint = endpoint
            self.engine = "external-cdp"
            try:
                self.client = CDPClient(endpoint, token=token)
            except CDPError as error:
                raise BrowserUnavailableError(str(error)) from error
            return self

        try:
            kind, binary = self._find_browser()
        except BrowserUnavailableError as error:
            raise BrowserUnavailableError(
                f"No headless browser engine is available. {error} "
                "Set CODELABOON_BROWSER_CDP_URL to an existing CDP endpoint, "
                "or install Chrome, Chromium, Edge, Brave, or Firefox."
            ) from error
        launch = self._start_firefox if kind == "firefox" else self._start_chromium
        profile = profile_dir(self.site) / kind
        # A second browser on an open profile only hangs. End one that an interrupted run left behind.
        if browser_process.locked(profile) is not False and not browser_process.clear(profile) \
                and browser_process.locked(profile):
            raise BrowserChatError(
                f"A {kind.title()} window opened by Codelaboon for this site, such as the one for signing in, "
                "is still open. Close it, then try again.")
        try:
            try:
                launch(binary)
            except Exception:
                self.close()
                if not browser_process.clear(profile):
                    raise
                self._closed = False
                launch(binary)
        except Exception as error:
            self.close()
            raise BrowserUnavailableError(f"Could not start the {kind.title()} browser: {error}") from error
        _open.add(self)
        return self

    def _find_browser(self) -> tuple[str, Path]:
        """Chromium first, then Firefox; ``CODELABOON_BROWSER`` picks one."""
        choice = os.environ.get("CODELABOON_BROWSER", "").strip().lower()
        if choice != "firefox":
            try:
                binary = self._find_chromium()
                return ("firefox" if browser_firefox.is_firefox(binary) else "chromium"), binary
            except BrowserUnavailableError:
                if choice == "chromium" or os.environ.get("CODELABOON_BROWSER_BIN", "").strip():
                    raise
        found = browser_firefox.find()
        if found:
            return "firefox", found
        raise BrowserUnavailableError("No Chrome, Edge, Chromium, Brave or Firefox was found.")

    def _find_chromium(self) -> Path:
        explicit = os.environ.get("CODELABOON_BROWSER_BIN", "").strip()
        if explicit:
            path = Path(explicit).expanduser()
            if path.is_file():
                return path
            found = shutil.which(explicit)
            if found:
                return Path(found)
            raise BrowserUnavailableError(f"CODELABOON_BROWSER_BIN was not found: {explicit}")
        names = (
            "google-chrome", "google-chrome-stable", "chromium", "chromium-browser",
            "microsoft-edge", "microsoft-edge-stable", "brave-browser", "brave",
        )
        for name in names:
            found = shutil.which(name)
            if found:
                return Path(found)
        candidates: list[Path] = []
        if sys.platform == "darwin":
            candidates.extend([
                Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                Path("/Applications/Chromium.app/Contents/MacOS/Chromium"),
                Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
                Path("/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"),
            ])
        elif os.name == "nt":
            for variable in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
                base = os.environ.get(variable)
                if not base:
                    continue
                root = Path(base)
                candidates.extend([
                    root / "Google/Chrome/Application/chrome.exe",
                    root / "Chromium/Application/chrome.exe",
                    root / "Microsoft/Edge/Application/msedge.exe",
                    root / "BraveSoftware/Brave-Browser/Application/brave.exe",
                ])
        for candidate in candidates:
            if candidate.is_file():
                return candidate
        raise BrowserUnavailableError(
            "No Chromium-family browser was found on PATH. Install Chrome, Chromium, Edge, or Brave."
        )

    def _start_firefox(self, binary: Path) -> None:
        storage = profile_dir(self.site)
        profile = storage / "firefox"
        _private_dir(profile)
        temporary = tempfile.mkdtemp(prefix="codelaboon-firefox-")
        self.temp_directory = temporary
        log_path = Path(temporary) / "browser.log"
        log_path.touch(mode=0o600)
        self.storage_dir = storage
        self.engine = "firefox"
        self.process, self.log_handle, self.client = browser_firefox.start(
            binary, profile, log_path, headless=self.headless, timeout=self.startup_timeout)

    def _start_chromium(self, binary: Path) -> None:
        storage = profile_dir(self.site)
        user_data = storage / "chromium"
        _private_dir(user_data)
        temporary = tempfile.mkdtemp(prefix="codelaboon-chromium-")
        self.temp_directory = temporary
        _private_dir(Path(temporary))
        log_path = Path(temporary) / "browser.log"
        log_path.touch(mode=0o600, exist_ok=True)
        _private_file(log_path)
        self.storage_dir = storage
        command = [
            str(binary),
            # A minimized window must keep running the chat page at full speed.
            *(["--headless=new"] if self.headless else [
                "--disable-background-timer-throttling", "--disable-backgrounding-occluded-windows",
                "--disable-renderer-backgrounding"]),
            "--remote-debugging-port=0",
            f"--user-data-dir={user_data}",
            "--no-first-run",
            "--no-default-browser-check",
            "--disable-gpu",
            "--disable-dev-shm-usage",
            "--disable-extensions",
            "--disable-background-networking",
            "--disable-sync",
            "--disable-translate",
            "--mute-audio",
            "--hide-scrollbars",
            "--window-size=1280,900",
        ]
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            command.append("--no-sandbox")
        command.append("about:blank")
        # A port file left by an earlier run would point at a dead browser.
        active_port = user_data / "DevToolsActivePort"
        active_port.unlink(missing_ok=True)
        self.log_handle = log_path.open("ab")
        _private_file(log_path)
        self.process = browser_process.start(command, self.log_handle)
        deadline = time.monotonic() + self.startup_timeout
        endpoint = None
        while time.monotonic() < deadline:
            status = self.process.poll()
            if status is not None:
                tail = _read_tail(log_path)
                raise BrowserUnavailableError(
                    f"It exited during startup with status {status}. "
                    f"Close other windows using this Codelaboon profile and retry. {tail}".strip()
                )
            if active_port.is_file():
                try:
                    lines = active_port.read_text(encoding="utf-8", errors="replace").splitlines()
                    if len(lines) >= 2 and lines[0].strip().isdigit() and lines[1].strip().startswith("/"):
                        endpoint = f"ws://127.0.0.1:{int(lines[0].strip())}{lines[1].strip()}"
                        break
                except OSError:
                    pass
            time.sleep(0.1)
        if not endpoint:
            tail = _read_tail(log_path)
            raise BrowserUnavailableError(
                f"It did not expose a CDP endpoint in time. {tail}".strip()
            )
        self.endpoint = endpoint
        self.engine = "chromium"
        try:
            self.client = CDPClient(endpoint, connect_timeout=15.0)
        except CDPError as error:
            raise BrowserUnavailableError(f"Could not connect to it: {error}") from error

    def quit(self) -> None:
        """End the browser although another thread may still be waiting for a reply from it."""
        process, client = self.process, self.client
        if process is None:
            return
        try:
            if process.poll() is None:
                client.quit()  # Politely first, so the profile is written to disk.
                process.wait(timeout=5.0)
        except Exception:
            try:
                process.kill()
            except OSError:
                pass
        browser_process.release(process)

    def diagnostics(self) -> str:
        """Short engine state for error messages; read before close()."""
        parts = []
        if self.process is not None and self.process.poll() is not None:
            parts.append(f"the browser process exited with status {self.process.returncode}")
        if self.temp_directory:
            tail = _read_tail(Path(self.temp_directory) / "browser.log")
            if tail:
                parts.append(f"browser log: {tail}")
        return "; ".join(parts)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        _open.discard(self)
        client, self.client = self.client, None
        if client is not None and self.process is not None:
            try:
                client.call("Browser.close", timeout=5.0)
                self.process.wait(timeout=10.0)
            except Exception:
                pass  # Fall through to terminating the process.
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
        process, self.process = self.process, None
        if process is not None:
            try:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=12.0)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        try:
                            process.wait(timeout=5.0)
                        except subprocess.TimeoutExpired:
                            pass
            except OSError:
                pass
            browser_process.release(process)
        if self.log_handle is not None:
            try:
                self.log_handle.close()
            except OSError:
                pass
            self.log_handle = None
        temporary, self.temp_directory = self.temp_directory, None
        if temporary:
            shutil.rmtree(temporary, ignore_errors=True)


def _login_marker(site: str, engine: str = "chromium") -> Path:
    """Each engine has its own profile, so each needs its own sign-in."""
    return profile_dir(site) / ("own-sign-in-firefox" if engine == "firefox" else "own-sign-in")


# Nobody signs in faster than this, so a window gone by then never was a sign-in.
LOGIN_WINDOW_SECONDS = 3.0


def login(site: str, *, label: str, start_url: str, interactive: bool = True) -> None:
    """Open the site's Codelaboon profile in a visible window so the user can sign in."""
    kind, binary = HeadlessBrowser(site)._find_browser()
    user_data = profile_dir(site) / kind
    _private_dir(user_data)
    if kind == "firefox":
        command = browser_firefox.command(binary, user_data, start_url)
    else:
        command = [str(binary), f"--user-data-dir={user_data}", "--no-first-run",
                   "--no-default-browser-check", "--disable-background-mode", start_url]
    # A browser that finds its profile open hands the address over and exits, which would look
    # like a finished sign-in. Holding the site's lock also keeps requests out until ours has it.
    with browser_sessions.file_lock(site, timeout=5.0):
        if browser_process.locked(user_data) is not False and not browser_process.clear(user_data) \
                and browser_process.locked(user_data):
            raise BrowserChatError(f"A {kind.title()} window for {label} is already open. Finish signing in there, "
                                   "or close it and try again.")
        if kind == "firefox":
            browser_firefox.write_preferences(user_data)
        print(f"A {kind.title()} window is opening. Sign in to {label}, then close that window.")
        process = subprocess.Popen(command)
        deadline = time.monotonic() + LOGIN_WINDOW_SECONDS
        while process.poll() is None and time.monotonic() < deadline:
            time.sleep(0.1)
        if process.poll() is not None:
            raise BrowserChatError(f"The {kind.title()} window closed at once, so no sign-in was saved. If another "
                                   f"window for {label} is open, close it and try again.")
    if interactive:
        input("Press Enter here after you have closed the window... ")
        if process.poll() is None:
            print("The window is still open. Close it to finish.")
    process.wait()
    _login_marker(site, kind).touch(mode=0o600)
    command = f"codelaboon sites test {site}" if site.startswith(browser_custom.PREFIX) else f"codelaboon {site}-browser test"
    print("Saved. Check it with: " + command)


def _automation_source() -> str:
    if not AUTOMATION_PATH.is_file():
        raise BrowserChatError("The Codelaboon browser automation script is missing.")
    return AUTOMATION_PATH.read_text(encoding="utf-8")


def _inject_automation(session: CDPSession) -> None:
    if session.evaluate("typeof globalThis.__codelaboon !== 'undefined'") is True:
        return
    override = getattr(session, "site_override", None)
    if isinstance(override, dict):
        session.evaluate("globalThis.__codelaboonSiteOverride = " + json.dumps(override))
    session.evaluate(_automation_source())
    if session.evaluate("typeof globalThis.__codelaboon !== 'undefined'") is not True:
        raise BrowserChatError("Codelaboon could not attach to the chat page.")


def _snapshot(session: CDPSession) -> dict[str, Any]:
    _inject_automation(session)
    value = session.evaluate("globalThis.__codelaboon.snapshot()")
    if not isinstance(value, dict):
        raise BrowserChatError("The chat page returned an invalid snapshot.")
    return value


def _send_prompt(session: CDPSession, prompt: str, options: dict[str, Any] | None = None) -> dict[str, Any]:
    _inject_automation(session)
    extra = "," + json.dumps(options) if options else ""
    value = session.evaluate(
        "globalThis.__codelaboon.send(" + json.dumps(prompt) + extra + ")", timeout=120.0
    )
    if not isinstance(value, dict):
        raise BrowserChatError("The chat page did not accept the prompt.")
    return value


def _latest_response(responses: list[str], baseline: list[str]) -> str | None:
    if not responses:
        return None
    last = responses[-1]
    if not isinstance(last, str) or not last.strip():
        return None
    if len(responses) > len(baseline):
        return last
    if len(responses) == len(baseline):
        return last if not baseline or last != baseline[-1] else None
    if baseline and last in baseline:
        return None
    return last


def _login_error(site: str, label: str) -> BrowserChatError:
    return BrowserChatError(
        f"{label} is not signed in. Run codelaboon {site}-browser login and sign in "
        "in the window that opens. Alternatively, sign in with Firefox, or "
        f"export cookies (JSON or Netscape) to {cookie_import_dir() / (site + '.json')} "
        "or set CODELABOON_BROWSER_COOKIE_FILE. If the site keeps its sign-in in "
        f"localStorage, export it as JSON to {cookie_import_dir() / (site + '-storage.json')} "
        "or set CODELABOON_BROWSER_STORAGE."
    )


def _storage_script(site: str, storage: dict[str, dict[str, str]]) -> str:
    origins = list(browser_cookies.site_origins(site))
    local = storage.get("localStorage") or {}
    session = storage.get("sessionStorage") or {}
    return (
        "(() => { try {"
        f" const origins = {json.dumps(origins)};"
        " if (!origins.includes(location.origin)) return;"
        f" const local = {json.dumps(local)};"
        f" const session = {json.dumps(session)};"
        " for (const [key, value] of Object.entries(local)) localStorage.setItem(key, String(value));"
        " for (const [key, value] of Object.entries(session)) sessionStorage.setItem(key, String(value));"
        " } catch (error) {} })();"
    )


class BrowserLimitError(BrowserChatError):
    """The website says the account's usage limit is reached."""

    usage_limit = True


# How sites open such a notice. Only a short reply that starts this way counts.
_LIMIT_NOTICES = ("you've reached your", "you’ve reached your", "you have reached your", "you've hit your",
                  "you’ve hit your", "you've hit the", "you’ve hit the", "rate limit reached", "rate limit exceeded",
                  "too many requests", "usage limit reached", "message limit reached",
                  "você atingiu", "você alcançou")
_LIMIT_WORDS = ("limit", "limite", "too many requests")


# A limit banner only explains a reply that has not arrived after this long.
NOTICE_GRACE_SECONDS = 15


def _limit_notice(snapshot) -> str:
    """The page's own "limit reached" banner, or nothing."""
    for text in (snapshot or {}).get("notices") or ():
        if isinstance(text, str):
            lowered = text.lower()
            if any(mark in lowered for mark in _LIMIT_NOTICES) and any(word in lowered for word in _LIMIT_WORDS):
                return text
    return ""


class BrowserCheckError(BrowserChatError):
    """The site wants a person before anything was sent to it."""


def _challenge_error(label: str) -> BrowserChatError:
    return BrowserCheckError(
        f"{label} is showing a human verification check. Codelaboon does not bypass it. "
        "Set CODELABOON_BROWSER_HEADLESS=0, retry, and complete the check in the window."
    )


def _reject_site_error(site: str, label: str, reply: str) -> None:
    """Raise when the whole reply is the site's own failure message, not an answer."""
    from providers.browser_sites import SITES
    opening = reply.lstrip("# ")  # Sites may set the notice as a title.
    lowered = opening.lower()
    if len(reply) < 300 and lowered.startswith(_LIMIT_NOTICES) and any(word in lowered for word in _LIMIT_WORDS):
        raise BrowserLimitError(f'{label} rate limit reached: "{reply}"')
    marks = (SITES.get(site) or {}).get("error_replies") or ()
    if len(reply) < 160 and opening.startswith(tuple(marks) or ("\0",)):
        raise BrowserChatError(
            f'{label} answered with its own error instead of a reply: "{reply}" '
            "Retry in a moment. If it keeps happening, run the login command again.")


def _page_replaced(error: Exception) -> bool:
    """The page navigated while being read, as chats do after the first message."""
    text = str(error).lower()
    return any(mark in text for mark in ("navigated", "context was destroyed", "cannot find context", "unload"))


def _save_outline(session: CDPSession, site: str) -> str:
    """Keep the page's structure (no text) so its selectors can be fixed."""
    try:
        outline = session.evaluate("globalThis.__codelaboon.outline()")
        if not isinstance(outline, str) or not outline:
            return ""
        path = _browser_root() / f"{site}-page-outline.txt"
        path.write_text(outline, encoding="utf-8")
        _private_file(path)
    except Exception:
        return ""
    return f" The page structure, without its text, was saved to {path}."


def _run_chat(
    browser: HeadlessBrowser,
    prompt: str,
    *,
    site: str,
    label: str,
    start_url: str,
    backend: str,
    timeout: float,
    resume_url: str | None = None,
    model: str | None = None,
) -> str:
    client = browser.client
    if client is None:
        raise BrowserUnavailableError("The headless browser did not expose a CDP connection.")
    session: CDPSession | None = None
    prompt_sent = False
    hidden = getattr(browser, "headless", headless_enabled()) is not False
    tucked = False
    try:
        session = open_page(client, url="about:blank")
        if not hidden and getattr(browser, "tucked", False) is True:
            _set_window(browser, session, "minimized")
            tucked = True
        session.site_override = browser_custom.override(site)
        # A profile the user signed into directly must not be overwritten by
        # older cookies or storage from another browser or an export file.
        own_sign_in = _login_marker(site, getattr(browser, "engine", "")).is_file()
        imported = [] if own_sign_in else browser_cookies.import_cookies(site)
        if imported:
            try:
                set_cookies(client, session, imported)
            except CDPError as error:
                raise BrowserChatError(f"Could not import {label} cookies ({backend}): {error}") from error
        imported_storage = (
            {"localStorage": {}, "sessionStorage": {}} if own_sign_in
            else browser_cookies.import_storage(site)
        )
        storage_script = None
        if imported_storage["localStorage"] or imported_storage["sessionStorage"]:
            storage_script = _storage_script(site, imported_storage)
            try:
                session.call("Page.addScriptToEvaluateOnNewDocument",
                             {"source": storage_script}, timeout=10.0)
            except CDPError:
                pass  # Engines without early injection still get the current-page fallback.
        session.navigate(resume_url or start_url)
        if storage_script:
            try:
                session.evaluate(storage_script)
            except CDPBridgeError as error:
                raise BrowserChatError(f"Could not import {label} browser storage ({backend}): {error}") from error
        _inject_automation(session)

        # Heavy SPAs (DeepSeek/Claude) can take a while to load headless.
        # Leave enough time for the reply phase and for extension fallback.
        sign_in_wait = min(75.0, max(20.0, timeout - 45.0))
        if not hidden:
            sign_in_wait = max(sign_in_wait, 180.0)  # Time to answer a site check by hand.
        deadline = time.monotonic() + sign_in_wait
        snapshot: dict[str, Any] | None = None
        login_detected = False
        last_page_error: CDPBridgeError | None = None
        while time.monotonic() < deadline:
            _still_wanted()
            try:
                snapshot = _snapshot(session)
                last_page_error = None
            except CDPBridgeError as error:
                last_page_error = error
                time.sleep(0.25)
                continue
            if snapshot.get("ok") and snapshot.get("signedIn") and (hidden or not snapshot.get("challenge")):
                break
            if tucked and (snapshot.get("challenge") or snapshot.get("refused")):
                _set_window(browser, session, "normal")
                tucked = False
            if snapshot.get("loginPage") or snapshot.get("signedOut"):
                login_detected = True
                break
            if snapshot.get("challenge") and hidden:
                raise _challenge_error(label)
            if snapshot.get("refused"):
                if hidden:
                    raise BrowserCheckError(
                        f"{label} refused this browser with a blocked page. Codelaboon does not work around it. "
                        "Set CODELABOON_BROWSER_HEADLESS=0 and retry in a visible window."
                    )
                raise BrowserChatError(
                    f"{label} refused this browser with a blocked page, also in a visible window. "
                    "Wait a while before retrying, or check the site in your own browser."
                )
            time.sleep(0.25)
        else:
            if last_page_error is not None:
                raise BrowserChatError(
                    f"{label} page became unavailable ({backend}): {last_page_error}"
                ) from last_page_error
            if not (snapshot and snapshot.get("ok") and snapshot.get("signedIn")):
                # Path only: queries and fragments can carry sign-in tokens.
                where = str((snapshot or {}).get("url") or "").split("?")[0].split("#")[0]
                title = str((snapshot or {}).get("title") or "")[:80]
                raise BrowserChatError(
                    f"Page was at {where or 'unknown'} (title: {title!r}). "
                    f"{label} chat box did not appear within {int(sign_in_wait)} seconds ({backend}). "
                    f"The page did not finish loading, or you are not signed in: run codelaboon {site}-browser login."
                )
        if login_detected or not (snapshot and snapshot.get("ok") and snapshot.get("signedIn")):
            raise _login_error(site, label)

        if not hidden:
            _set_window(browser, session, "minimized")
        checking = False

        # From here on the site may have received the prompt: never retry it.
        prompt_sent = True
        options = {name: value for name, value in (("keep", bool(resume_url)), ("model", model)) if value}
        try:
            sent = _send_prompt(session, prompt, options) if options else _send_prompt(session, prompt)
        except (CDPBridgeError, CDPError) as error:
            # A new chat has no earlier replies to mistake for this one, so keep reading.
            if resume_url or not _page_replaced(error):
                raise
            sent = {"ok": True, "before": []}
        if not sent.get("ok"):
            error = sent.get("error") if isinstance(sent.get("error"), str) else "The chat page rejected the prompt."
            if "not signed in" in error.lower():
                raise _login_error(site, label)
            if sent.get("usageLimit") is True:  # The model is greyed out in the site's menu.
                raise BrowserLimitError(f'{label} rate limit reached: {error}')
            try:  # A used-up account often just disables the send button.
                notice = _limit_notice(_snapshot(session))
            except (CDPBridgeError, CDPError):
                notice = ""
            if notice:
                raise BrowserLimitError(f'{label} rate limit reached: "{notice}"')
            raise BrowserChatError(error)
        baseline = [item for item in sent.get("before", []) if isinstance(item, str)]
        sent_at = time.monotonic()
        reply_deadline = sent_at + timeout
        candidate: str | None = None
        stable_since: float | None = None
        prompt_text = prompt.strip()
        replaced = 0
        while time.monotonic() < reply_deadline:
            _still_wanted()
            try:
                snap = _snapshot(session)
            except (CDPBridgeError, CDPError) as error:
                replaced += 1
                if replaced > 5 or not _page_replaced(error):
                    raise BrowserChatError(f"{label} page became unavailable: {error}") from error
                time.sleep(0.5)
                try:
                    _inject_automation(session)
                except (CDPBridgeError, CDPError):
                    pass  # Still loading; the next attempt tries again.
                continue
            if snap.get("loginPage"):
                raise _login_error(site, label)
            if snap.get("challenge"):
                if hidden:
                    if can_show_window():  # Sent already, so only the next message gets the window.
                        _window_marker(site).touch(mode=0o600)
                    raise _challenge_error(label)
                if not checking:
                    _set_window(browser, session, "normal")
                    checking = True
                time.sleep(0.5)  # The person is answering it; its text is not a reply.
                continue
            if checking:
                _set_window(browser, session, "minimized")
                checking = False
            responses = [item for item in (snap.get("responses") or []) if isinstance(item, str)]
            latest = _latest_response(responses, baseline)
            # Ignore the user's own prompt echoed back as a "response" node
            # (some sites render the sent message in a node matching response selectors).
            if isinstance(latest, str):
                normalized = latest.strip()
                prompt_ws = " ".join(prompt_text.split())
                normalized_ws = " ".join(normalized.split())
                if normalized == prompt_text or normalized_ws == prompt_ws:
                    latest = None
                elif prompt_text and len(prompt_text) > 80:
                    probe = prompt_text[: min(len(prompt_text), 300)]
                    probe_ws = " ".join(probe.split())
                    if normalized.startswith(probe) or (probe_ws and normalized_ws.startswith(probe_ws)):
                        latest = None
                    else:
                        # Tolerate small rendering differences (dropped/changed leading chars
                        # or whitespace normalization such as newlines rendered as spaces).
                        mid = prompt_text[min(20, len(prompt_text) // 4): min(220, len(prompt_text))]
                        mid_ws = " ".join(mid.split())
                        pos = normalized.find(mid) if len(mid) >= 60 else -1
                        if pos == -1 and len(mid_ws) >= 60:
                            pos = normalized_ws.find(mid_ws)
                        if pos != -1 and pos < 80:
                            latest = None
                if latest is not None and prompt_text and (
                    normalized.startswith(prompt_text) or normalized_ws.startswith(prompt_ws)
                ):
                    tail = normalized_ws[len(prompt_ws):].strip() if normalized_ws.startswith(prompt_ws) else normalized[len(prompt_text):].strip()
                    # Allow a real answer that happens to quote a short prompt; only
                    # drop when the remainder is empty/tiny UI chrome.
                    if len(tail) < 120:
                        latest = None
            needed = REPLY_STABLE_SECONDS
            added = snap.get("added")
            if latest is None and isinstance(added, str) and added.strip() and " ".join(added.split()) != " ".join(prompt_text.split()):
                latest, needed = added, ADDED_STABLE_SECONDS
            now = time.monotonic()
            if latest is None and not snap.get("stopping") and now - sent_at >= NOTICE_GRACE_SECONDS:
                notice = _limit_notice(snap)
                if notice:
                    raise BrowserLimitError(f'{label} rate limit reached: "{notice}"')
                if snap.get("signedOut") is True:
                    raise _login_error(site, label)  # A sign-up card took the reply's place.
            if latest is None:
                candidate = None
                stable_since = None
            elif latest != candidate:
                candidate = latest
                stable_since = now
            elif (not snap.get("stopping") and stable_since is not None
                  and now - stable_since >= needed):
                url = snap.get("url")
                last.url = url.split("#")[0] if isinstance(url, str) else None
                _reject_site_error(site, label, latest.strip())
                return latest.strip()
            time.sleep(0.3)
        raise BrowserChatError(
            f"{label} did not return a reply within {int(timeout)} seconds ({backend}).{_save_outline(session, site)}"
        )
    except BrowserChatError:
        raise
    except (CDPBridgeError, CDPError) as error:
        stage = "after sending the prompt" if prompt_sent else "while loading the page"
        message = f"{label} browser automation failed ({backend}, {stage}): {error}"
        details = browser.diagnostics()
        if details:
            message = f"{message} [{details}]"
        raise BrowserChatError(message) from error
    finally:
        if session is not None:
            close_page(client, session)


def chat(
    prompt: str,
    *,
    site: str,
    label: str,
    start_url: str,
    background: bool = False,
    timeout: float | None = None,
    start_url_override: str | None = None,
    resume_url: str | None = None,
    model: str | None = None,
) -> str:
    """Send one prompt to a chat site, in a new chat or in ``resume_url``."""
    del background, start_url_override  # kept in the signature for bridge parity
    effective_timeout = timeout if timeout is not None else REPLY_TIMEOUT
    last.url = None
    extra = {name: value for name, value in (("resume_url", resume_url), ("model", model)) if value}
    with browser_sessions.file_lock(site):
        _still_wanted()  # It may have waited a long time for its turn.
        return _with_browser(site, start_url, lambda browser: _run_chat(
            browser,
            prompt,
            site=site,
            label=label,
            start_url=start_url,
            backend=browser.engine,
            timeout=effective_timeout,
            **extra,
        ), watch=True)


def list_models(*, site: str, label: str, start_url: str) -> list[str]:
    """Read the model menu of the signed-in chat page."""
    def read(browser) -> list[str]:
        hidden = getattr(browser, "headless", headless_enabled()) is not False
        session = open_page(browser.client, url="about:blank")
        tucked = not hidden and getattr(browser, "tucked", False) is True
        if tucked:
            _set_window(browser, session, "minimized")
        session.site_override = browser_custom.override(site)
        try:
            session.navigate(start_url)
            deadline = time.monotonic() + (45.0 if hidden else 180.0)
            while time.monotonic() < deadline:
                snapshot = _snapshot(session)
                if snapshot.get("loginPage") or snapshot.get("signedOut"):
                    raise _login_error(site, label)
                blocked = snapshot.get("challenge") or snapshot.get("refused")
                if blocked and hidden:
                    raise _challenge_error(label)
                if tucked and blocked:
                    _set_window(browser, session, "normal")
                    tucked = False
                if snapshot.get("signedIn") and not blocked:
                    if not hidden:
                        _set_window(browser, session, "minimized")
                    break
                time.sleep(0.25)
            else:
                raise BrowserChatError(f"{label} chat box did not appear.")
            value = session.evaluate("globalThis.__codelaboon.models()", timeout=30.0)
            names = value.get("models") if isinstance(value, dict) else None
            if not names:
                reason = value.get("error") if isinstance(value, dict) else ""
                raise BrowserChatError(f"{reason or f'{label} did not list any models.'}{_save_outline(session, site)}")
            return [name for name in names or [] if isinstance(name, str)]
        except (CDPBridgeError, CDPError) as error:
            raise BrowserChatError(f"Could not read {label} models: {error}") from error
        finally:
            close_page(browser.client, session)

    with browser_sessions.file_lock(site):
        return _with_browser(site, start_url, read)


def export_session(site: str) -> dict[str, Any]:
    """Cookies and local storage of the site's profile, limited to the site itself."""
    with browser_sessions.file_lock(site):
        with HeadlessBrowser(site) as browser:
            session = open_page(browser.client, url="about:blank")
            try:
                domains = browser_cookies.site_domains(site)
                cookies = [
                    cookie for cookie in get_cookies(browser.client, session)
                    if any(str(cookie.get("domain", "")).lstrip(".") == domain
                           or str(cookie.get("domain", "")).endswith("." + domain) for domain in domains)
                ]
                storage = {}
                for origin in browser_cookies.site_origins(site):
                    session.navigate(origin)
                    value = session.evaluate(
                        "location.origin === " + json.dumps(origin)
                        + " ? Object.assign({}, localStorage) : null")
                    if value:
                        storage[origin] = value
                return {"cookies": cookies, "localStorage": storage}
            finally:
                close_page(browser.client, session)


def import_session(site: str, data: dict[str, Any]) -> None:
    """Write an exported sign-in into the site's profile on this machine."""
    domains = browser_cookies.site_domains(site)
    cookies = [
        cookie for cookie in data.get("cookies") or []
        if any(str(cookie.get("domain", "")).lstrip(".") == domain
               or str(cookie.get("domain", "")).endswith("." + domain) for domain in domains)
    ]
    with browser_sessions.file_lock(site):
        with HeadlessBrowser(site) as browser:
            session = open_page(browser.client, url="about:blank")
            try:
                if cookies:
                    set_cookies(browser.client, session, cookies)
                for origin, values in (data.get("localStorage") or {}).items():
                    if origin not in browser_cookies.site_origins(site):
                        continue
                    session.navigate(origin)
                    session.evaluate(
                        "if (location.origin === " + json.dumps(origin) + ") for (const [k, v] of Object.entries("
                        + json.dumps(values) + ")) localStorage.setItem(k, v)")
            finally:
                close_page(browser.client, session)
            engine = browser.engine
    _login_marker(site, engine).touch(mode=0o600)

