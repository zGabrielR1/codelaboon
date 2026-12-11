"""X (Twitter) OAuth 2.0 sign-in for the News channel.

Uses the Authorization Code flow with PKCE (``tweet.read users.read
follows.read offline.access``), the same loopback-callback pattern as
the other ``*_auth`` modules. The user creates their own app at
developer.x.com (Web app / Automated app) with redirect URL
``http://127.0.0.1:51122/oauth-callback`` and supplies its credentials
once via ``CODELABOON_X_CLIENT_ID`` / ``CODELABOON_X_CLIENT_SECRET`` or
an ``x-oauth.json`` file in the config directory. Tokens are stored in
``x-session.json`` (owner-only) and refresh automatically.
"""

import base64
import hashlib
import json
import os
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import requests

AUTH_URL = "https://twitter.com/i/oauth2/authorize"
TOKEN_URL = "https://api.twitter.com/2/oauth2/token"
ME_URL = "https://api.twitter.com/2/users/me"
OAUTH_FILE = "x-oauth.json"
SESSION_FILE = "x-session.json"
SCOPES = "tweet.read users.read follows.read offline.access"
PREFERRED_PORT = 51122
LOGIN_TIMEOUT = 300


def directory() -> Path:
    from codelaboon.paths import config_dir

    return config_dir()


def _save_record(name, data):
    root = directory()
    root.mkdir(parents=True, exist_ok=True)
    path = root / name
    temporary = root / (name + "." + secrets.token_hex(8) + ".tmp")
    fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def read_session():
    try:
        data = json.loads((directory() / SESSION_FILE).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (FileNotFoundError, ValueError, OSError):
        return {}


def read_client():
    """Return the user's X app ``(client_id, client_secret)``."""
    client_id = os.environ.get("CODELABOON_X_CLIENT_ID", "").strip()
    client_secret = os.environ.get("CODELABOON_X_CLIENT_SECRET", "").strip()
    if client_id:
        return client_id, client_secret
    try:
        data = json.loads((directory() / OAUTH_FILE).read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError, OSError):
        data = {}
    if isinstance(data, dict):
        client_id = client_id or str(data.get("client_id") or "").strip()
        client_secret = client_secret or str(data.get("client_secret") or "").strip()
    return client_id, client_secret


def save_client(client_id, client_secret=""):
    client_id = client_id.strip()
    if not client_id:
        raise ValueError("An X client ID is required.")
    _save_record(OAUTH_FILE, {"client_id": client_id,
                             "client_secret": client_secret.strip()})


def client():
    client_id, client_secret = read_client()
    if not client_id:
        raise ValueError(
            "X sign-in needs your own X developer app: create one at "
            "https://developer.x.com (Web app / Automated app) with "
            f"redirect URL http://127.0.0.1:{PREFERRED_PORT}/oauth-callback, "
            "then set CODELABOON_X_CLIENT_ID / CODELABOON_X_CLIENT_SECRET "
            "or save them with `codelaboon news login x` guidance in x-oauth.json."
        )
    return client_id, client_secret


def signed_in():
    session = read_session()
    return bool(session.get("refresh_token") or session.get("access_token"))


def logout():
    path = directory() / SESSION_FILE
    existed = path.exists()
    path.unlink(missing_ok=True)
    return existed


def _pkce_pair():
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def _basic(client_id, client_secret):
    if not client_secret:
        return {}
    raw = base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    return {"Authorization": f"Basic {raw}"}


def _open_server():
    result = {}

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            parsed = urlsplit(self.path)
            params = parse_qs(parsed.query)
            valid = parsed.path == "/oauth-callback"
            if valid and not result:
                result.update(params)
            text = (b"<h1>Login successful</h1><p>You can close this window.</p>"
                    if valid else b"<h1>Login failed</h1>")
            self.send_response(200 if valid else 400)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(text)

    try:
        server = HTTPServer(("127.0.0.1", PREFERRED_PORT), Callback)
    except OSError as error:
        raise ValueError(
            f"Cannot start the X sign-in callback server on port "
            f"{PREFERRED_PORT} ({error}); X requires this exact registered "
            "redirect URL, so free the port and retry."
        )
    server.timeout = 1
    return server, PREFERRED_PORT, result


def _me(token):
    try:
        response = requests.get(
            ME_URL, headers={"Authorization": f"Bearer {token}"}, timeout=15)
        if response.status_code == 200:
            data = response.json().get("data") or {}
            return data if isinstance(data, dict) else {}
    except (requests.RequestException, ValueError):
        pass
    return {}


def login(report=None):
    report = report or (lambda message: print(message, flush=True))
    client_id, client_secret = client()
    verifier, challenge = _pkce_pair()
    state = secrets.token_urlsafe(32)
    server, port, result = _open_server()
    redirect = f"http://127.0.0.1:{port}/oauth-callback"
    params = {
        "response_type": "code", "client_id": client_id,
        "redirect_uri": redirect, "scope": SCOPES, "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256",
    }
    url = AUTH_URL + "?" + urlencode(params)
    report("Complete X sign-in in your browser. Waiting up to 5 minutes.")
    try:
        report(url)
        if not webbrowser.open(url):
            report("Open the sign-in link to continue.")
        deadline = time.monotonic() + LOGIN_TIMEOUT
        while not result and time.monotonic() < deadline:
            server.handle_request()
    finally:
        server.server_close()
    if not result:
        raise ValueError("X sign-in was cancelled or timed out.")
    if "error" in result:
        detail = result.get("error_description", result["error"])[0]
        raise ValueError(f"X sign-in failed: {detail}")
    if not secrets.compare_digest(result.get("state", [""])[0], state):
        raise ValueError("X sign-in returned an invalid state.")
    code = result.get("code", [""])[0]
    if not code:
        raise ValueError("X sign-in returned no authorization code.")
    headers = {"Content-Type": "application/x-www-form-urlencoded", **_basic(client_id, client_secret)}
    data = {"code": code, "grant_type": "authorization_code",
            "redirect_uri": redirect, "code_verifier": verifier}
    if not client_secret:
        data["client_id"] = client_id
    response = requests.post(TOKEN_URL, data=data, headers=headers, timeout=30)
    if response.status_code != 200:
        raise ValueError(f"X code exchange failed (HTTP {response.status_code}).")
    tokens = response.json()
    if not isinstance(tokens, dict) or not tokens.get("access_token"):
        raise ValueError("X code exchange returned no access token.")
    me = _me(tokens["access_token"])
    record = {
        "type": "x", "access_token": tokens["access_token"],
        "refresh_token": tokens.get("refresh_token", ""),
        "expires_at": time.time() + int(tokens.get("expires_in", 7200)),
        "oauth_client_id": client_id,
        "username": me.get("username", ""), "name": me.get("name", ""),
        "user_id": str(me.get("id") or ""),
    }
    _save_record(SESSION_FILE, record)
    label = f"@{record['username']}" if record["username"] else "your account"
    report(f"X connected as {label}. The News channel can now read your following timeline.")


def access_token():
    """Return a valid X access token, refreshing when necessary."""
    session = read_session()
    if not session:
        return ""
    try:
        expires_at = float(session.get("expires_at", 0))
    except (TypeError, ValueError):
        expires_at = 0
    if expires_at >= time.time() + 60:
        return str(session.get("access_token") or "")
    refresh_token = str(session.get("refresh_token") or "")
    if not refresh_token:
        raise ValueError("X session expired. Run `codelaboon news login x` again.")
    configured_id, configured_secret = read_client()
    stored_id = str(session.get("oauth_client_id") or "")
    client_id = stored_id or configured_id
    client_secret = configured_secret if configured_id == client_id else ""
    headers = {"Content-Type": "application/x-www-form-urlencoded",
               **_basic(client_id, client_secret)}
    data = {"grant_type": "refresh_token", "refresh_token": refresh_token}
    if not client_secret:
        data["client_id"] = client_id
    response = requests.post(TOKEN_URL, data=data, headers=headers, timeout=30)
    if response.status_code != 200 or not isinstance(response.json(), dict):
        raise ValueError("X session expired. Run `codelaboon news login x` again.")
    tokens = response.json()
    if not tokens.get("access_token"):
        raise ValueError("X session expired. Run `codelaboon news login x` again.")
    session.update(
        access_token=tokens["access_token"],
        refresh_token=tokens.get("refresh_token", refresh_token),
        expires_at=time.time() + int(tokens.get("expires_in", 7200)),
    )
    _save_record(SESSION_FILE, session)
    return str(session["access_token"])
