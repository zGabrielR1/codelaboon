"""Firefox-family support for headless chat, over WebDriver BiDi.

Firefox has no Chrome DevTools Protocol, but its built-in remote agent speaks
the W3C WebDriver BiDi protocol on a loopback WebSocket.  ``BiDiClient`` and
``BiDiSession`` offer the same operations as the CDP client, so the chat flow
does not care which engine it is driving.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Iterable, Mapping

from providers import browser_process
from providers.browser_cdp import CDPBridgeError, CDPError, _WebSocket, normalize_cookie

FAMILY = ("firefox", "librewolf", "waterfox", "floorp", "zen")
# Keep first-run pages, update prompts and telemetry out of the automated profile.
PREFERENCES = {
    "browser.shell.checkDefaultBrowser": False,
    "browser.aboutwelcome.enabled": False,
    "browser.startup.homepage_override.mstone": "ignore",
    "datareporting.policy.dataSubmissionEnabled": False,
    "toolkit.telemetry.reportingpolicy.firstRun": False,
    "app.update.disabledForTesting": True,
}


def is_firefox(binary: Path | str) -> bool:
    return Path(binary).stem.lower().startswith(FAMILY)


def find() -> Path | None:
    """An installed Firefox-family browser, or None."""
    from providers.claude.firefox_bridge import find_firefox

    found = find_firefox()
    if found:
        return Path(found)
    for name in FAMILY[1:]:
        found = shutil.which(name)
        if found:
            return Path(found)
    candidates = []
    if os.name == "nt":
        for variable in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            base = os.environ.get(variable)
            if base:
                candidates += [Path(base) / "LibreWolf/librewolf.exe", Path(base) / "Waterfox/waterfox.exe",
                               Path(base) / "Ablaze Floorp/floorp.exe", Path(base) / "Zen Browser/zen.exe"]
    elif sys.platform == "darwin":
        candidates += [Path(f"/Applications/{app}.app/Contents/MacOS/{binary}")
                       for app, binary in (("LibreWolf", "librewolf"), ("Waterfox", "waterfox"),
                                           ("Floorp", "floorp"), ("Zen", "zen"))]
    return next((path for path in candidates if path.is_file()), None)


def command(binary: Path, profile: Path, *extra: str) -> list[str]:
    """A separate instance on its own profile; on Windows the launcher must wait."""
    wait = ["--wait-for-browser"] if os.name == "nt" else []
    return [str(binary), *wait, "-no-remote", "-profile", str(profile), *extra]


def write_preferences(profile: Path) -> None:
    lines = [f"user_pref({json.dumps(name)}, {json.dumps(value)});" for name, value in PREFERENCES.items()]
    (profile / "user.js").write_text("\n".join(lines) + "\n", encoding="utf-8")


def start(binary: Path, profile: Path, log_path: Path, *, headless: bool, timeout: float):
    """Launch Firefox and return ``(process, log handle, client)``."""
    write_preferences(profile)
    handle = log_path.open("ab")
    process = browser_process.start(
        command(binary, profile, *(["--headless"] if headless else []),
                "--remote-debugging-port", "0", "about:blank"), handle)
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            log = log_path.read_text(encoding="utf-8", errors="replace")
            found = re.search(r"WebDriver BiDi listening on (ws://[\w.\[\]:]+)", log)
            if found:
                return process, handle, BiDiClient(found.group(1).rstrip("/") + "/session")
            if process.poll() is not None:
                raise CDPError(f"Firefox exited during startup with status {process.returncode}. "
                               "Close other windows using this Codelaboon profile and retry. " + log[-400:])
            time.sleep(0.1)
        raise CDPError("Firefox did not open its automation port in time.")
    except Exception:
        process.kill()
        browser_process.release(process)
        handle.close()
        raise


def decode(value: Any) -> Any:
    """Turn a BiDi remote value back into plain Python data."""
    if not isinstance(value, dict):
        return value
    kind, inner = value.get("type"), value.get("value")
    if kind in ("undefined", "null"):
        return None
    if kind == "array":
        return [decode(item) for item in inner or []]
    if kind == "object":
        return {key if isinstance(key, str) else decode(key): decode(item) for key, item in inner or []}
    return inner


class BiDiClient:
    """Synchronous WebDriver BiDi client with the operations the chat flow needs."""

    def __init__(self, url: str, *, connect_timeout: float = 15.0):
        self.ws = _WebSocket(url, timeout=connect_timeout)
        self._next_id = 0
        self.call("session.new", {"capabilities": {}})

    def call(self, method: str, params: Mapping[str, Any] | None = None, *,
             timeout: float = 30.0) -> dict[str, Any]:
        if method == "Browser.close":  # The same clean shutdown request as CDP.
            method = "browser.close"
        self._next_id += 1
        request = self._next_id
        self.ws.send_text(json.dumps({"id": request, "method": method, "params": dict(params or {})}))
        deadline = time.monotonic() + timeout
        while True:
            try:
                data = json.loads(self.ws.recv_text(deadline))
            except json.JSONDecodeError:
                continue
            if not isinstance(data, dict) or data.get("id") != request:
                continue  # an event
            if data.get("type") == "error":
                raise CDPError(f"{method}: {data.get('message') or data.get('error')}")
            result = data.get("result")
            return result if isinstance(result, dict) else {}

    def quit(self) -> None:
        """Ask the browser to exit without reading: another thread may own the replies."""
        self.ws.send_text('{"id": 0, "method": "browser.close", "params": {}}')

    def open_page(self) -> "BiDiSession":
        context = self.call("browsingContext.create", {"type": "tab"}).get("context")
        if not context:
            raise CDPError("Firefox did not open a tab.")
        return BiDiSession(self, context)

    def close_page(self, session: "BiDiSession") -> None:
        try:
            self.call("browsingContext.close", {"context": session.target_id}, timeout=5.0)
        except Exception:
            pass

    def set_cookies(self, cookies: Iterable[Mapping[str, Any]]) -> int:
        count = 0
        for cookie in filter(None, (normalize_cookie(row) for row in cookies)):
            domain = cookie.get("domain")
            if not domain:
                continue
            record = {"name": cookie["name"], "value": {"type": "string", "value": cookie["value"]},
                      "domain": domain, "path": cookie["path"], "secure": cookie["secure"],
                      "httpOnly": cookie["httpOnly"]}
            if str(cookie.get("sameSite", "")).lower() in ("none", "lax", "strict"):
                record["sameSite"] = cookie["sameSite"].lower()
            if cookie.get("expires", -1) > 0:
                record["expiry"] = int(cookie["expires"])
            try:
                self.call("storage.setCookie", {"cookie": record}, timeout=15.0)
                count += 1
            except CDPError:
                continue  # One malformed cookie must not lose the sign-in.
        return count

    def get_cookies(self) -> list[dict[str, Any]]:
        rows = self.call("storage.getCookies", {}, timeout=15.0).get("cookies") or []
        return [{"name": row.get("name"), "value": decode(row.get("value")), "domain": row.get("domain"),
                 "path": row.get("path"), "secure": row.get("secure"), "httpOnly": row.get("httpOnly"),
                 "sameSite": str(row.get("sameSite") or "lax").title(), "expires": row.get("expiry", -1)}
                for row in rows]

    def close(self) -> None:
        self.ws.close()


class BiDiSession:
    """One tab."""

    def __init__(self, client: BiDiClient, context: str):
        self.client = client
        self.target_id = context

    def call(self, method: str, params: Mapping[str, Any] | None = None, *,
             timeout: float = 30.0) -> dict[str, Any]:
        if method == "Page.addScriptToEvaluateOnNewDocument":
            return self.client.call("script.addPreloadScript", {
                "functionDeclaration": "() => {" + (params or {})["source"] + "}",
                "contexts": [self.target_id]}, timeout=timeout)
        raise CDPError(f"{method} is not available in Firefox.")

    def evaluate(self, expression: str, *, timeout: float = 30.0) -> Any:
        result = self.client.call("script.evaluate", {
            "expression": expression, "target": {"context": self.target_id}, "awaitPromise": True,
            "userActivation": True, "resultOwnership": "none",
            "serializationOptions": {"maxObjectDepth": 8}}, timeout=timeout)
        if result.get("type") == "exception":
            details = result.get("exceptionDetails") or {}
            raise CDPBridgeError(str(details.get("text") or "Page script failed."))
        return decode(result.get("result"))

    def navigate(self, url: str, *, timeout: float = 45.0) -> None:
        try:
            self.client.call("browsingContext.navigate",
                             {"context": self.target_id, "url": url, "wait": "interactive"}, timeout=timeout)
        except CDPError as error:
            raise CDPBridgeError(f"Could not open {url}: {error}") from error
        time.sleep(0.15)
