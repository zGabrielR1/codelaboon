"""One-request loopback fallback transport for the browser extension."""

import json
import os
import secrets
import shutil
import subprocess
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import quote

PORT = 18767
HOST = f"127.0.0.1:{PORT}"
MAX_REPLY = 2_000_000

# Chat websites the browser extension can drive, by site id.  The start
# URL receives a ``#codelaboon=<token>`` fragment the extension picks up.
SITES = {
    "claude": {"label": "Claude.ai", "start_url": "https://claude.ai/new"},
    "kimi": {"label": "Kimi", "start_url": "https://www.kimi.com/"},
    "deepseek": {"label": "DeepSeek", "start_url": "https://chat.deepseek.com/"},
    "glm": {"label": "GLM (Z.ai)", "start_url": "https://chat.z.ai/"},
}


def find_firefox():
    """Locate the Firefox executable (never guesses a different browser)."""
    override = os.environ.get("CODELABOON_FIREFOX", "").strip()
    if override and Path(override).is_file():
        return override
    found = shutil.which("firefox") or shutil.which("firefox.exe")
    if found:
        return found
    candidates = []
    if sys.platform.startswith("win"):
        for var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.environ.get(var, "")
            if base:
                candidates.append(Path(base) / "Mozilla Firefox" / "firefox.exe")
    elif sys.platform == "darwin":
        candidates.append(Path("/Applications/Firefox.app/Contents/MacOS/firefox"))
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return ""


def firefox_is_default():
    """True/False on Windows from the https UserChoice, else None."""
    if not sys.platform.startswith("win"):
        return None
    try:
        import winreg

        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice")
        try:
            progid, _ = winreg.QueryValueEx(key, "ProgId")
            return "firefox" in str(progid).lower()
        finally:
            winreg.CloseKey(key)
    except (OSError, ImportError):
        return None


def _open_site(url):
    """Open the chat site in Firefox directly when it is installed.

    The extension only exists in Firefox, so opening the OS-default
    browser (often Edge/Chrome) guarantees a silent timeout.
    """
    executable = find_firefox()
    if executable:
        try:
            subprocess.Popen([executable, url],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return True
        except OSError:
            pass
    return bool(webbrowser.open(url, new=2))


def chat(prompt, *, background=False, site="claude"):
    config = SITES.get(site)
    if config is None:
        raise ValueError(f"Unknown browser chat site: {site}")
    token = secrets.token_urlsafe(32)
    result = {}
    prompt_requested = False

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def respond(self, status, payload):
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def authorized(self):
            return (self.headers.get("Host") == HOST and
                    secrets.compare_digest(self.headers.get("Authorization", ""), f"Bearer {token}"))

        def do_GET(self):
            nonlocal prompt_requested
            if not self.authorized() or self.path != "/prompt":
                self.respond(404, {})
                return
            self.respond(200, {"prompt": prompt, "background": background})
            prompt_requested = True

        def do_POST(self):
            if not self.authorized() or self.path != "/reply":
                self.respond(404, {})
                return
            try:
                count = int(self.headers.get("Content-Length", 0))
                if not 0 < count <= MAX_REPLY:
                    raise ValueError()
                data = json.loads(self.rfile.read(count))
                if not isinstance(data, dict) or not any(
                    isinstance(data.get(key), str) and data[key].strip() for key in ("reply", "error")
                ):
                    raise ValueError()
            except (ValueError, OSError):
                self.respond(400, {})
                return
            self.respond(200, {})
            result.update(data)

        def setup(self):
            super().setup()
            self.connection.settimeout(5)

    try:
        server = HTTPServer(("127.0.0.1", PORT), Handler)
    except OSError as error:
        raise ValueError("The default-browser bridge port is busy. Finish the other request first.") from error
    with server:
        server.timeout = 0.5
        if not _open_site(f"{config['start_url']}#codelaboon={quote(token)}"):
            raise ValueError("Could not open Firefox (or your default browser).")
        now = time.monotonic()
        connect_deadline = now + 60
        reply_deadline = now + 240
        while not result and time.monotonic() < (reply_deadline if prompt_requested else connect_deadline):
            server.handle_request()
    if not result:
        if not prompt_requested:
            raise ValueError(
                "The browser extension did not connect. Open the chat site in the "
                "browser where the Codelaboon extension is loaded (in Firefox: "
                "about:debugging#/runtime/this-firefox -> Load Temporary Add-on; "
                "temporary add-ons unload when the browser closes, so reload after "
                "every restart), then retry — or retry with the headless browser "
                "engine available.")
        raise ValueError(
            f"The browser extension did not return a reply. Check that the browser "
            f"is open on {config['label']}, the Codelaboon extension is loaded "
            f"there, and you are signed in to {config['label']} in that browser "
            f"profile.")
    if result.get("error"):
        raise ValueError(result["error"])
    return result["reply"]
