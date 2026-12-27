"""Dependency-free Chrome DevTools Protocol client and page helpers.

Chromium-family browsers expose CDP over a loopback WebSocket.  This module
implements the small subset Codelaboon needs with the Python standard library
only: the WebSocket handshake/framing, browser discovery, target sessions,
navigation, evaluation, cookies, and clean shutdown.  No browser automation
package, extension, or Firefox installation is required.
"""

from __future__ import annotations

import base64
import hashlib
import http.client
import json
import os
import secrets
import socket
import ssl
import struct
import time
from typing import Any, Iterable, Mapping
from urllib.parse import urlsplit

DEFAULT_TIMEOUT = 30.0


class CDPError(RuntimeError):
    """A CDP command failed or the endpoint could not be reached."""


class CDPBridgeError(ValueError):
    """A page-side operation failed in a way that should reach the user."""


class _WebSocket:
    """Minimal RFC 6455 client sufficient for loopback CDP JSON traffic."""

    def __init__(self, url: str, *, token: str | None = None, timeout: float = 10.0):
        parts = urlsplit(url)
        if parts.scheme not in ("ws", "wss") or not parts.hostname:
            raise CDPError(f"Unsupported CDP WebSocket URL: {url}")
        host = parts.hostname
        port = parts.port or (443 if parts.scheme == "wss" else 80)
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        try:
            raw = socket.create_connection((host, port), timeout=timeout)
        except OSError as error:
            raise CDPError(f"Could not connect to CDP endpoint {host}:{port}: {error}") from error
        try:
            if parts.scheme == "wss":
                raw = ssl.create_default_context().wrap_socket(raw, server_hostname=host)
            raw.settimeout(0.5)
            raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            raw.close()
            raise
        self.sock = raw
        self._rx = bytearray()
        host_header = f"[{host}]" if ":" in host else host
        if port not in (80, 443):
            host_header += f":{port}"
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        lines = [
            f"GET {path} HTTP/1.1",
            f"Host: {host_header}",
            "Upgrade: websocket",
            "Connection: Upgrade",
            f"Sec-WebSocket-Key: {key}",
            "Sec-WebSocket-Version: 13",
        ]
        if token:
            lines.append(f"Authorization: Bearer {token}")
        request = ("\r\n".join(lines) + "\r\n\r\n").encode("latin-1")
        try:
            self.sock.sendall(request)
            head = self._read_http_head(time.monotonic() + timeout)
        except Exception:
            self.sock.close()
            raise
        status = head.split(b"\r\n", 1)[0]
        if b" 101 " not in status and not status.endswith(b" 101"):
            try:
                body = head.decode("utf-8", "replace")
            except Exception:  # pragma: no cover - defensive
                body = ""
            self.sock.close()
            raise CDPError(f"CDP WebSocket upgrade was refused: {status.decode('latin-1', 'replace')} {body[:300]}")
        expected = base64.b64encode(
            hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode("ascii")).digest()
        ).decode("ascii")
        headers = {}
        for line in head.split(b"\r\n")[1:]:
            if b":" in line:
                name, value = line.split(b":", 1)
                headers[name.strip().lower()] = value.strip()
        if headers.get(b"sec-websocket-accept", b"").decode("ascii", "replace") != expected:
            self.sock.close()
            raise CDPError("CDP WebSocket handshake returned an invalid accept key.")

    def _read_http_head(self, deadline: float) -> bytes:
        while b"\r\n\r\n" not in self._rx:
            chunk = self._recv(deadline)
            if not chunk:
                raise CDPError("CDP endpoint closed the connection during the WebSocket handshake.")
            self._rx.extend(chunk)
            if len(self._rx) > 65536:
                raise CDPError("CDP WebSocket handshake response was too large.")
        head, _, rest = bytes(self._rx).partition(b"\r\n\r\n")
        self._rx = bytearray(rest)
        return head

    def _recv(self, deadline: float) -> bytes:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise CDPError("Timed out waiting for the CDP endpoint.")
            try:
                return self.sock.recv(65536)
            except socket.timeout:
                continue
            except OSError as error:
                raise CDPError(f"CDP connection failed: {error}") from error

    def _need(self, count: int, deadline: float) -> bytes:
        while len(self._rx) < count:
            chunk = self._recv(deadline)
            if not chunk:
                raise CDPError("CDP endpoint closed the WebSocket connection.")
            self._rx.extend(chunk)
        data = bytes(self._rx[:count])
        del self._rx[:count]
        return data

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        header = bytearray([0x80 | opcode])
        length = len(payload)
        if length < 126:
            header.append(0x80 | length)
        elif length <= 0xFFFF:
            header.append(0x80 | 126)
            header.extend(struct.pack("!H", length))
        else:
            header.append(0x80 | 127)
            header.extend(struct.pack("!Q", length))
        mask = secrets.token_bytes(4)
        header.extend(mask)
        masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
        try:
            self.sock.sendall(bytes(header) + masked)
        except OSError as error:
            raise CDPError(f"Could not write to the CDP WebSocket: {error}") from error

    def send_text(self, text: str) -> None:
        self._send_frame(0x1, text.encode("utf-8"))

    def recv_text(self, deadline: float) -> str:
        fragments = bytearray()
        active_opcode = None
        while True:
            first, second = self._need(2, deadline)
            fin = bool(first & 0x80)
            opcode = first & 0x0F
            masked = bool(second & 0x80)
            length = second & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._need(2, deadline))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._need(8, deadline))[0]
            if length > 64 * 1024 * 1024:
                raise CDPError("CDP WebSocket frame was too large.")
            mask = self._need(4, deadline) if masked else None
            payload = bytearray(self._need(length, deadline))
            if mask:
                for index in range(len(payload)):
                    payload[index] ^= mask[index % 4]
            if opcode == 0x8:
                self._send_frame(0x8, b"")
                raise CDPError("CDP endpoint closed the WebSocket connection.")
            if opcode == 0x9:
                self._send_frame(0xA, bytes(payload))
                continue
            if opcode == 0xA:
                continue
            if opcode in (0x1, 0x2):
                active_opcode = opcode
                fragments = payload if fin else bytearray(payload)
                if not fin:
                    continue
                if active_opcode != 0x1:
                    continue
                return bytes(fragments).decode("utf-8", "replace")
            if opcode == 0x0:
                if active_opcode is None:
                    continue
                fragments.extend(payload)
                if fin:
                    if active_opcode != 0x1:
                        active_opcode = None
                        fragments.clear()
                        continue
                    return bytes(fragments).decode("utf-8", "replace")
                continue

    def close(self) -> None:
        try:
            self._send_frame(0x8, b"")
        except Exception:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


class CDPClient:
    """Synchronous JSON-RPC client for a browser-level CDP WebSocket."""

    def __init__(self, url: str, *, token: str | None = None, connect_timeout: float = 10.0):
        self.url = url
        self.ws = _WebSocket(url, token=token, timeout=connect_timeout)
        self._next_id = 0

    def call(
        self,
        method: str,
        params: Mapping[str, Any] | None = None,
        *,
        session_id: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> dict[str, Any]:
        self._next_id += 1
        request_id = self._next_id
        payload: dict[str, Any] = {"id": request_id, "method": method, "params": dict(params or {})}
        if session_id:
            payload["sessionId"] = session_id
        self.ws.send_text(json.dumps(payload, separators=(",", ":")))
        deadline = time.monotonic() + timeout
        while True:
            try:
                message = self.ws.recv_text(deadline)
            except CDPError:
                raise
            try:
                data = json.loads(message)
            except json.JSONDecodeError:
                continue
            if not isinstance(data, dict) or data.get("id") != request_id:
                # Events are intentionally ignored by these short synchronous calls.
                continue
            if "error" in data and data["error"] is not None:
                error = data["error"]
                if isinstance(error, dict):
                    text = error.get("message") or error.get("data") or str(error)
                else:
                    text = str(error)
                raise CDPError(f"{method}: {text}")
            result = data.get("result")
            return result if isinstance(result, dict) else {}

    def quit(self) -> None:
        """Ask the browser to exit without reading: another thread may own the replies."""
        self.ws.send_text('{"id": 0, "method": "Browser.close"}')

    def close(self) -> None:
        self.ws.close()

    def __enter__(self) -> "CDPClient":
        return self

    def __exit__(self, *_exc) -> None:
        self.close()


class CDPSession:
    """A flattened target session on a CDP connection."""

    def __init__(
        self,
        client: CDPClient,
        session_id: str,
        target_id: str | None = None,
    ):
        self.client = client
        self.session_id = session_id
        self.target_id = target_id

    def call(
        self,
        method: str,
        params: Mapping[str, Any] | None = None,
        *,
        timeout: float = DEFAULT_TIMEOUT,
    ) -> dict[str, Any]:
        return self.client.call(method, params, session_id=self.session_id, timeout=timeout)

    def evaluate(self, expression: str, *, timeout: float = DEFAULT_TIMEOUT) -> Any:
        result = self.call(
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": True,
                "userGesture": True,
            },
            timeout=timeout,
        )
        if result.get("exceptionDetails"):
            details = result["exceptionDetails"]
            exception = details.get("exception") if isinstance(details, dict) else None
            if isinstance(exception, dict):
                description = exception.get("description") or exception.get("value")
            else:
                description = None
            if not description:
                description = details.get("text") if isinstance(details, dict) else "Page script failed."
            raise CDPBridgeError(str(description))
        remote = result.get("result") if isinstance(result.get("result"), dict) else {}
        if remote.get("type") == "undefined":
            return None
        if "value" in remote:
            return remote["value"]
        if remote.get("subtype") == "null":
            return None
        if "unserializableValue" in remote:
            return remote["unserializableValue"]
        return remote.get("description")

    def navigate(self, url: str, *, timeout: float = 45.0) -> None:
        result = self.call("Page.navigate", {"url": url}, timeout=timeout)
        error_text = result.get("errorText")
        if error_text:
            raise CDPBridgeError(f"Could not open {url}: {error_text}")
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                state = self.evaluate("document.readyState", timeout=min(5.0, max(1.0, deadline - time.monotonic())))
            except CDPBridgeError:
                state = None
            except CDPError:
                state = None
            if state in ("interactive", "complete"):
                break
            time.sleep(0.15)
        else:
            raise CDPBridgeError(f"{url} did not finish loading.")
        time.sleep(0.15)


def open_page(client: CDPClient, *, url: str = "about:blank") -> CDPSession:
    """Create a target, attach a flattened session, and enable page domains."""
    if hasattr(client, "open_page"):  # Firefox
        return client.open_page()
    created = client.call("Target.createTarget", {"url": url}, timeout=45.0)
    target_id = created.get("targetId")
    if not isinstance(target_id, str) or not target_id:
        raise CDPError("Target.createTarget did not return a targetId")
    attached = client.call("Target.attachToTarget", {"targetId": target_id, "flatten": True}, timeout=15.0)
    session_id = attached.get("sessionId")
    if not isinstance(session_id, str) or not session_id:
        raise CDPError("Target.attachToTarget did not return a sessionId")
    session = CDPSession(client, session_id, target_id)
    for method in ("Page.enable", "Runtime.enable", "Network.enable"):
        try:
            session.call(method, {}, timeout=10.0)
        except CDPError:
            pass
    return session


def close_page(client: CDPClient, session: CDPSession | None) -> None:
    if session is None or not session.target_id:
        return
    if hasattr(client, "close_page"):
        client.close_page(session)
        return
    try:
        client.call("Target.closeTarget", {"targetId": session.target_id}, timeout=5.0)
    except Exception:
        try:
            session.call("Page.close", {}, timeout=3.0)
        except Exception:
            pass


def normalize_cookie(cookie: Mapping[str, Any]) -> dict[str, Any] | None:
    """Return a CDP-compatible cookie record, accepting common export formats."""
    name = cookie.get("name")
    value = cookie.get("value")
    if not isinstance(name, str) or not name:
        return None
    if value is None:
        value = ""
    if not isinstance(value, str):
        value = str(value)
    domain = cookie.get("domain") or cookie.get("host") or cookie.get("host_key")
    raw_url = cookie.get("url")
    if not domain and not raw_url:
        return None
    normalized: dict[str, Any] = {"name": name, "value": value}
    if isinstance(domain, str) and domain:
        normalized["domain"] = domain
    if isinstance(raw_url, str) and raw_url:
        normalized["url"] = raw_url
    normalized["path"] = cookie.get("path") if isinstance(cookie.get("path"), str) and cookie.get("path") else "/"
    secure = cookie.get("secure", cookie.get("isSecure", cookie.get("is_secure", False)))
    normalized["secure"] = bool(secure)
    http_only = cookie.get("httpOnly", cookie.get("isHttpOnly", cookie.get("is_httponly", cookie.get("httponly", False))))
    normalized["httpOnly"] = bool(http_only)
    expires = cookie.get("expires", cookie.get("expiry", cookie.get("expirationDate")))
    if expires is not None:
        try:
            expiry = float(expires)
            if expiry > 0:
                normalized["expires"] = expiry
            else:
                normalized["expires"] = -1
        except (TypeError, ValueError):
            pass
    same_site = cookie.get("sameSite", cookie.get("same_site"))
    if isinstance(same_site, str):
        mapping = {"none": "None", "lax": "Lax", "strict": "Strict", "no_restriction": "None",
                   "unspecified": "Lax", "0": "None", "1": "Lax", "2": "Strict"}
        normalized["sameSite"] = mapping.get(same_site.strip().lower(), same_site)
    elif isinstance(same_site, int):
        normalized["sameSite"] = {0: "None", 1: "Lax", 2: "Strict"}.get(same_site, "Lax")
    return normalized


def set_cookies(
    client: CDPClient,
    session: CDPSession | None,
    cookies: Iterable[Mapping[str, Any]],
) -> int:
    if hasattr(client, "set_cookies"):
        return client.set_cookies(cookies)
    cleaned = [item for item in (normalize_cookie(cookie) for cookie in cookies) if item]
    if not cleaned:
        return 0
    attempts: list[tuple[CDPSession | None, str]] = []
    if session is not None:
        attempts.append((session, "Network.setCookies"))
    attempts.append((None, "Network.setCookies"))
    attempts.append((None, "Storage.setCookies"))
    last_error: Exception | None = None
    for target_session, method in attempts:
        try:
            if target_session is not None:
                target_session.call(method, {"cookies": cleaned}, timeout=15.0)
            else:
                client.call(method, {"cookies": cleaned}, timeout=15.0)
            return len(cleaned)
        except CDPError as error:
            last_error = error
            continue
    raise CDPError(f"Could not install browser cookies: {last_error}")


def get_cookies(client: CDPClient, session: CDPSession | None = None) -> list[dict[str, Any]]:
    if hasattr(client, "get_cookies"):
        return client.get_cookies()
    calls: list[tuple[CDPSession | None, str]] = []
    if session is not None:
        calls.append((session, "Network.getAllCookies"))
    calls.extend([(None, "Storage.getCookies"), (None, "Network.getAllCookies")])
    for target_session, method in calls:
        try:
            if target_session is not None:
                result = target_session.call(method, {}, timeout=15.0)
            else:
                result = client.call(method, {}, timeout=15.0)
        except CDPError:
            continue
        cookies = result.get("cookies")
        if isinstance(cookies, list):
            return [item for item in cookies if isinstance(item, dict)]
    return []
