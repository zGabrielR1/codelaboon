"""Browser-less chat automation through Obscura or any Chromium CDP engine.

Codelaboon drives a signed-in chat page over the Chrome DevTools Protocol.
The preferred engine is Obscura: a self-contained headless browser with V8 and
a CDP server, so no desktop browser or browser add-on is required.  On first
use Codelaboon downloads the pinned release, verifies it against the release
checksum list, and stores it under the owner-only configuration directory.
If Obscura cannot be installed, a locally installed Chromium-family browser
(Chrome, Chromium, Edge, Brave) or an already-running CDP endpoint can be used
instead.

Sign-in is done once in any browser the user already uses.  Only cookies and
local storage for the target chat site are imported from that browser's
profile (or an explicit export) into Codelaboon's isolated browser profile.
"""

from __future__ import annotations

import hashlib
import http.client
import ipaddress
import json
import os
import platform
import secrets
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from codelaboon.paths import config_dir
from providers import browser_cookies
from providers.browser_cdp import (
    CDPBridgeError,
    CDPClient,
    CDPError,
    CDPSession,
    close_page,
    open_page,
    set_cookies,
)

OBSCURA_VERSION = "v0.2.9"
OBSCURA_REPOSITORY = "h4ckf0r0day/obscura"
OBSCURA_RELEASE_BASE = (
    f"https://github.com/{OBSCURA_REPOSITORY}/releases/download/{OBSCURA_VERSION}"
)
OBSCURA_DOWNLOAD_LIMIT = 512 * 1024 * 1024
REPLY_TIMEOUT = 225.0
REPLY_STABLE_SECONDS = 1.5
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


class BrowserEngineError(BrowserChatError):
    """The engine failed before the prompt was sent, so another engine may retry."""


def _browser_root() -> Path:
    return config_dir() / "browser"


def obscura_install_dir() -> Path:
    override = os.environ.get("CODELABOON_OBSCURA_DIR", "").strip()
    return Path(override).expanduser() if override else _browser_root() / "obscura"


def obscura_binary() -> Path:
    directory = obscura_install_dir()
    if os.name == "nt":
        return directory / "obscura.exe"
    return directory / "obscura"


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


def _arch_name(machine: str | None = None) -> str:
    value = (machine or platform.machine() or "").lower()
    if value in ("x86_64", "amd64", "x64"):
        return "x86_64"
    if value in ("aarch64", "arm64"):
        return "aarch64"
    raise BrowserUnavailableError(f"Obscura has no build for this CPU architecture: {value or 'unknown'}")


def obscura_asset(platform_name: str | None = None, machine: str | None = None) -> str:
    system = sys.platform if platform_name is None else platform_name
    arch = _arch_name(machine)
    if system.startswith("linux"):
        return f"obscura-{arch}-linux-stealth.tar.gz"
    if system == "darwin":
        if arch != "aarch64":
            arch = "x86_64"
        return f"obscura-{arch}-macos-stealth.tar.gz"
    if system.startswith(("win32", "cygwin")):
        if arch != "x86_64":
            raise BrowserUnavailableError("Obscura provides only x86_64 builds for Windows.")
        return "obscura-x86_64-windows-stealth.zip"
    raise BrowserUnavailableError(f"Obscura has no release for this platform: {system}")


def release_base_url() -> str:
    override = os.environ.get("CODELABOON_OBSCURA_RELEASE_URL", "").strip().rstrip("/")
    return override or OBSCURA_RELEASE_BASE


def _download(url: str, destination: Path, *, timeout: float = 60.0) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": "codelaboon-browser"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response, destination.open("wb") as output:
            total = 0
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                total += len(chunk)
                if total > OBSCURA_DOWNLOAD_LIMIT:
                    raise BrowserUnavailableError("Obscura download exceeded the safety size limit.")
                output.write(chunk)
    except BrowserUnavailableError:
        raise
    except Exception as error:
        raise BrowserUnavailableError(f"Could not download {url}: {error}") from error


def _fetch_checksums(base_url: str) -> dict[str, str]:
    request = urllib.request.Request(
        base_url + "/SHA256SUMS", headers={"User-Agent": "codelaboon-browser"}
    )
    try:
        with urllib.request.urlopen(request, timeout=30.0) as response:
            body = response.read(2 * 1024 * 1024).decode("utf-8", "replace")
    except Exception as error:
        raise BrowserUnavailableError(f"Could not fetch the Obscura SHA256SUMS file: {error}") from error
    checksums: dict[str, str] = {}
    for line in body.splitlines():
        parts = line.strip().split()
        if len(parts) < 2:
            continue
        digest, name = parts[0].lower(), parts[-1].lstrip("*")
        if len(digest) == 64 and all(character in "0123456789abcdef" for character in digest):
            checksums[name] = digest
    return checksums


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_extract_tar(archive: Path, destination: Path) -> None:
    with tarfile.open(archive) as handle:
        for member in handle.getmembers():
            if not member.isfile():
                continue
            name = Path(member.name)
            if name.is_absolute() or ".." in name.parts or len(name.parts) != 1:
                continue
            if name.name not in ("obscura", "obscura-worker"):
                continue
            source = handle.extractfile(member)
            if source is None:
                continue
            target = destination / name.name
            with target.open("wb") as output:
                shutil.copyfileobj(source, output)
            _private_file(target)


def _safe_extract_zip(archive: Path, destination: Path) -> None:
    allowed = {"obscura", "obscura-worker", "obscura.exe", "obscura-worker.exe"}
    with zipfile.ZipFile(archive) as handle:
        for info in handle.infolist():
            if info.is_dir():
                continue
            name = Path(info.filename)
            if name.is_absolute() or ".." in name.parts:
                continue
            if name.name not in allowed:
                continue
            target = destination / name.name
            with handle.open(info) as source, target.open("wb") as output:
                shutil.copyfileobj(source, output)
            _private_file(target)


def install_obscura(*, base_url: str | None = None, asset: str | None = None) -> Path:
    """Download, verify, and install the pinned Obscura release."""
    directory = obscura_install_dir()
    existing = obscura_binary()
    if existing.is_file() and os.access(existing, os.X_OK):
        return existing
    resolved_asset = asset or obscura_asset()
    base = (base_url or release_base_url()).rstrip("/")
    checksums = _fetch_checksums(base)
    expected = checksums.get(resolved_asset)
    if expected is None:
        raise BrowserUnavailableError(
            f"The Obscura release did not publish a checksum for {resolved_asset}."
        )
    parent = directory.parent
    _private_dir(parent)
    _private_dir(directory)
    with tempfile.TemporaryDirectory(prefix=".obscura-install-", dir=parent) as temporary:
        staging = Path(temporary)
        archive = staging / resolved_asset
        _download(base + "/" + resolved_asset, archive)
        actual = _file_sha256(archive)
        if actual != expected:
            raise BrowserUnavailableError("The downloaded Obscura archive failed checksum verification.")
        extracted = staging / "extracted"
        extracted.mkdir(mode=0o700)
        if resolved_asset.endswith(".zip"):
            _safe_extract_zip(archive, extracted)
            names = ("obscura.exe", "obscura-worker.exe", "obscura", "obscura-worker")
        else:
            _safe_extract_tar(archive, extracted)
            names = ("obscura", "obscura-worker")
        found = [extracted / name for name in names if (extracted / name).is_file()]
        if not any(path.name.startswith("obscura") and "worker" not in path.name for path in found):
            raise BrowserUnavailableError("The Obscura archive did not contain the obscura executable.")
        for path in found:
            target = directory / path.name
            os.replace(path, target)
            _private_file(target)
            if path.name.endswith(("obscura", "obscura-worker")):
                try:
                    os.chmod(target, 0o700)
                except OSError:
                    pass
    binary = obscura_binary()
    if not binary.is_file():
        raise BrowserUnavailableError("Obscura installation did not produce an executable.")
    return binary


def find_obscura(*, download: bool = True) -> Path:
    explicit = os.environ.get("CODELABOON_OBSCURA_BIN", "").strip()
    if explicit:
        path = Path(explicit).expanduser()
        if not path.is_file():
            raise BrowserUnavailableError(f"CODELABOON_OBSCURA_BIN points to a missing file: {path}")
        if not os.access(path, os.X_OK):
            raise BrowserUnavailableError(f"CODELABOON_OBSCURA_BIN is not executable: {path}")
        return path
    installed = obscura_binary()
    if installed.is_file() and os.access(installed, os.X_OK):
        return installed
    on_path = shutil.which("obscura")
    if on_path:
        return Path(on_path)
    if not download or os.environ.get("CODELABOON_OBSCURA_NO_DOWNLOAD") not in (None, "", "0"):
        raise BrowserUnavailableError(
            "Obscura is not installed. Install it on PATH, or clear CODELABOON_OBSCURA_NO_DOWNLOAD to let Codelaboon download it."
        )
    return install_obscura()


def _is_private_host(host: str) -> bool:
    host = (host or "").strip().strip("[]").lower()
    if host in ("localhost",) or host.endswith(".localhost"):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return address.is_loopback or address.is_private or address.is_link_local


def _allow_private(start_url: str | None = None) -> bool:
    override = os.environ.get("CODELABOON_BROWSER_ALLOW_PRIVATE_NETWORK", "").strip().lower()
    if override in ("1", "true", "yes", "on"):
        return True
    if override in ("0", "false", "no", "off"):
        return False
    if start_url:
        try:
            return _is_private_host(urlsplit(start_url).hostname or "")
        except ValueError:
            return False
    return False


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


def _wait_ready_file(path: Path, process: subprocess.Popen, timeout: float) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        status = process.poll()
        if status is not None:
            raise BrowserUnavailableError(f"Obscura exited during startup with status {status}.")
        if path.is_file():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = None
            if isinstance(data, dict) and isinstance(data.get("port"), int):
                return data
        time.sleep(0.08)
    raise BrowserUnavailableError("Obscura did not become ready in time.")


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
        binary: Path | None = None,
        download: bool = True,
        startup_timeout: float = 45.0,
        engine: str | None = None,
    ):
        self.site = site
        self.start_url = start_url
        self.binary = binary
        self.download = download
        self.startup_timeout = startup_timeout
        self.requested_engine = (
            engine or os.environ.get("CODELABOON_BROWSER_ENGINE", "")
        ).strip().lower()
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
            token = (
                os.environ.get("CODELABOON_BROWSER_CDP_TOKEN")
                or os.environ.get("OBSCURA_CDP_TOKEN")
                or None
            )
            endpoint = _discover_websocket(configured, token)
            self.endpoint = endpoint
            self.engine = "external-cdp"
            try:
                self.client = CDPClient(endpoint, token=token)
            except CDPError as error:
                raise BrowserUnavailableError(str(error)) from error
            return self

        errors: list[str] = []
        if self.requested_engine != "chromium":
            try:
                target = self.binary or find_obscura(download=self.download)
                self._start_obscura(target)
                return self
            except Exception as error:
                message = str(error) if isinstance(error, BrowserUnavailableError) else (
                    f"Could not prepare Obscura: {error}"
                )
                errors.append(message)
                self.close()
                self._closed = False

        try:
            target = self._find_chromium()
            self._start_chromium(target)
            return self
        except Exception as error:
            message = str(error) if isinstance(error, BrowserUnavailableError) else (
                f"Could not start the Chromium browser: {error}"
            )
            errors.append(message)
            self.close()

        raise BrowserUnavailableError(
            "No headless browser engine is available. "
            + " ".join(errors)
            + " Set CODELABOON_BROWSER_CDP_URL to an existing CDP endpoint, "
            "or install Chrome/Chromium and sign in there."
        )

    def _start_obscura(self, binary: Path) -> None:
        storage = profile_dir(self.site)
        self.storage_dir = storage
        temporary = tempfile.mkdtemp(prefix="codelaboon-obscura-")
        self.temp_directory = temporary
        _private_dir(Path(temporary))
        ready_path = Path(temporary) / "ready.json"
        log_path = Path(temporary) / "browser.log"
        log_path.touch(mode=0o600, exist_ok=True)
        _private_file(log_path)
        token = secrets.token_urlsafe(32)
        env = dict(os.environ)
        env["OBSCURA_CDP_TOKEN"] = token
        if _allow_private(self.start_url):
            env["OBSCURA_ALLOW_PRIVATE_NETWORK"] = "1"
        command = [
            str(binary),
            "serve",
            "--port", "0",
            "--host", "127.0.0.1",
            "--ready-file", str(ready_path),
            "--storage-dir", str(storage),
            "--stealth",
            "--quiet",
        ]
        if _allow_private(self.start_url):
            command.append("--allow-private-network")
        self.log_handle = log_path.open("ab")
        _private_file(log_path)
        try:
            self.process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=self.log_handle,
                stderr=subprocess.STDOUT,
                env=env,
                close_fds=True,
            )
        except OSError as error:
            raise BrowserUnavailableError(f"Could not start Obscura: {error}") from error
        try:
            ready = _wait_ready_file(ready_path, self.process, self.startup_timeout)
        except BrowserUnavailableError as error:
            tail = _read_tail(log_path)
            raise BrowserUnavailableError(f"{error} {tail}".strip()) from error
        host = ready.get("host") or "127.0.0.1"
        if host in ("0.0.0.0", "::"):
            host = "127.0.0.1"
        port = int(ready["port"])
        path = ready.get("websocket_path") or "/devtools/browser"
        if not isinstance(path, str) or not path.startswith("/"):
            path = "/devtools/browser"
        endpoint = f"ws://{host}:{port}{path}"
        self.endpoint = endpoint
        self.engine = "obscura"
        try:
            self.client = CDPClient(endpoint, token=token, connect_timeout=15.0)
        except CDPError as error:
            raise BrowserUnavailableError(f"Could not connect to Obscura: {error}") from error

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
            "--headless=new",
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
        try:
            self.process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=self.log_handle,
                stderr=subprocess.STDOUT,
                close_fds=True,
            )
        except OSError as error:
            raise BrowserUnavailableError(f"Could not start the Chromium browser: {error}") from error
        deadline = time.monotonic() + self.startup_timeout
        endpoint = None
        while time.monotonic() < deadline:
            status = self.process.poll()
            if status is not None:
                tail = _read_tail(log_path)
                raise BrowserUnavailableError(
                    f"The Chromium browser exited during startup with status {status}. {tail}".strip()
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
                f"The Chromium browser did not expose a CDP endpoint in time. {tail}".strip()
            )
        self.endpoint = endpoint
        self.engine = "chromium"
        try:
            self.client = CDPClient(endpoint, connect_timeout=15.0)
        except CDPError as error:
            raise BrowserUnavailableError(f"Could not connect to the Chromium browser: {error}") from error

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
        client, self.client = self.client, None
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
        if self.log_handle is not None:
            try:
                self.log_handle.close()
            except OSError:
                pass
            self.log_handle = None
        temporary, self.temp_directory = self.temp_directory, None
        if temporary:
            shutil.rmtree(temporary, ignore_errors=True)


def _automation_source() -> str:
    if not AUTOMATION_PATH.is_file():
        raise BrowserChatError("The Codelaboon browser automation script is missing.")
    return AUTOMATION_PATH.read_text(encoding="utf-8")


def _inject_automation(session: CDPSession) -> None:
    if session.evaluate("typeof globalThis.__codelaboon !== 'undefined'") is True:
        return
    session.evaluate(_automation_source())
    if session.evaluate("typeof globalThis.__codelaboon !== 'undefined'") is not True:
        raise BrowserChatError("Codelaboon could not attach to the chat page.")


def _snapshot(session: CDPSession) -> dict[str, Any]:
    _inject_automation(session)
    value = session.evaluate("globalThis.__codelaboon.snapshot()")
    if not isinstance(value, dict):
        raise BrowserChatError("The chat page returned an invalid snapshot.")
    return value


def _send_prompt(session: CDPSession, prompt: str) -> dict[str, Any]:
    _inject_automation(session)
    value = session.evaluate(
        "globalThis.__codelaboon.send(" + json.dumps(prompt) + ")"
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
        f"{label} is not signed in. Sign in to {label} in any browser, then retry "
        f"codelaboon {site}-browser test. Codelaboon imports only {label} cookies "
        "from Firefox, Chrome, Chromium, Edge, or Brave automatically; you can also "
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


def _run_chat(
    browser: HeadlessBrowser,
    prompt: str,
    *,
    site: str,
    label: str,
    start_url: str,
    backend: str,
    timeout: float,
) -> str:
    client = browser.client
    if client is None:
        raise BrowserUnavailableError("The headless browser did not expose a CDP connection.")
    session: CDPSession | None = None
    prompt_sent = False
    try:
        session = open_page(client, url="about:blank")
        imported = browser_cookies.import_cookies(site)
        if imported:
            try:
                set_cookies(client, session, imported)
            except CDPError as error:
                raise BrowserEngineError(f"Could not import {label} cookies ({backend}): {error}") from error
        imported_storage = browser_cookies.import_storage(site)
        storage_script = None
        if imported_storage["localStorage"] or imported_storage["sessionStorage"]:
            storage_script = _storage_script(site, imported_storage)
            try:
                session.call("Page.addScriptToEvaluateOnNewDocument",
                             {"source": storage_script}, timeout=10.0)
            except CDPError:
                pass  # Engines without early injection still get the current-page fallback.
        session.navigate(start_url)
        if storage_script:
            try:
                session.evaluate(storage_script)
            except CDPBridgeError as error:
                raise BrowserEngineError(f"Could not import {label} browser storage ({backend}): {error}") from error
        _inject_automation(session)

        # Heavy SPAs (DeepSeek/Claude) can take a while to load in Obscura.
        # Leave enough time for the reply phase and for extension fallback.
        sign_in_wait = min(75.0, max(20.0, timeout - 45.0))
        deadline = time.monotonic() + sign_in_wait
        snapshot: dict[str, Any] | None = None
        login_detected = False
        last_page_error: CDPBridgeError | None = None
        while time.monotonic() < deadline:
            try:
                snapshot = _snapshot(session)
                last_page_error = None
            except CDPBridgeError as error:
                last_page_error = error
                time.sleep(0.25)
                continue
            if snapshot.get("ok") and snapshot.get("signedIn"):
                break
            if snapshot.get("loginPage"):
                login_detected = True
                break
            time.sleep(0.25)
        else:
            if last_page_error is not None:
                raise BrowserEngineError(
                    f"{label} page became unavailable ({backend}): {last_page_error}"
                ) from last_page_error
            if not (snapshot and snapshot.get("ok") and snapshot.get("signedIn")):
                # Path only: queries and fragments can carry sign-in tokens.
                where = str((snapshot or {}).get("url") or "").split("?")[0].split("#")[0]
                title = str((snapshot or {}).get("title") or "")[:80]
                raise BrowserEngineError(
                    f"Page was at {where or 'unknown'} (title: {title!r}). "
                    f"{label} chat box did not appear within {int(sign_in_wait)} seconds ({backend}). "
                    "The page did not finish loading in this engine, or the session is not signed in."
                )
        if login_detected or not (snapshot and snapshot.get("ok") and snapshot.get("signedIn")):
            raise _login_error(site, label)

        # From here on the site may have received the prompt: never retry it.
        prompt_sent = True
        sent = _send_prompt(session, prompt)
        if not sent.get("ok"):
            error = sent.get("error") if isinstance(sent.get("error"), str) else "The chat page rejected the prompt."
            if "not signed in" in error.lower():
                raise _login_error(site, label)
            raise BrowserChatError(error)
        baseline = [item for item in sent.get("before", []) if isinstance(item, str)]
        reply_deadline = time.monotonic() + timeout
        candidate: str | None = None
        stable_since: float | None = None
        prompt_text = prompt.strip()
        while time.monotonic() < reply_deadline:
            try:
                snap = _snapshot(session)
            except CDPBridgeError as error:
                raise BrowserChatError(f"{label} page became unavailable: {error}") from error
            if snap.get("loginPage"):
                raise _login_error(site, label)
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
            now = time.monotonic()
            if latest is None:
                candidate = None
                stable_since = None
            elif latest != candidate:
                candidate = latest
                stable_since = now
            elif (not snap.get("stopping") and stable_since is not None
                  and now - stable_since >= REPLY_STABLE_SECONDS):
                return latest.strip()
            time.sleep(0.3)
        raise BrowserChatError(
            f"{label} did not return a reply within {int(timeout)} seconds ({backend})."
        )
    except BrowserChatError:
        raise
    except (CDPBridgeError, CDPError) as error:
        stage = "after sending the prompt" if prompt_sent else "while loading the page"
        message = f"{label} browser automation failed ({backend}, {stage}): {error}"
        details = browser.diagnostics()
        if details:
            message = f"{message} [{details}]"
        failure = BrowserChatError if prompt_sent else BrowserEngineError
        raise failure(message) from error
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
) -> str:
    """Send one prompt to a chat site in a fresh headless browser page.

    If Obscura starts but cannot load or drive the page, the prompt is retried
    once in an installed Chromium-family browser, as long as it was never sent.
    """
    del background, start_url_override  # kept in the signature for bridge parity
    effective_timeout = timeout if timeout is not None else REPLY_TIMEOUT

    def attempt(browser: HeadlessBrowser) -> str:
        return _run_chat(
            browser,
            prompt,
            site=site,
            label=label,
            start_url=start_url,
            backend=browser.engine,
            timeout=effective_timeout,
        )

    with HeadlessBrowser(site, start_url=start_url) as browser:
        try:
            return attempt(browser)
        except BrowserEngineError as error:
            if browser.engine != "obscura" or browser.requested_engine == "obscura":
                raise
            first = error
    # BrowserUnavailableError must not escape here: callers treat it as
    # "no headless engine at all" and switch to the browser extension.
    try:
        with HeadlessBrowser(site, start_url=start_url, engine="chromium") as browser:
            return attempt(browser)
    except (BrowserUnavailableError, BrowserChatError) as error:
        raise BrowserChatError(f"{first} Retry in Chrome/Edge also failed: {error}") from error
