"""Reddit OAuth sign-in for the News channel.

Installed-app OAuth 2.0 with PKCE (``read identity``, permanent
duration for a refresh token), the same loopback-callback pattern as
the other ``*_auth`` modules. The user creates an "installed app" at
reddit.com/prefs/apps with redirect URI
``http://127.0.0.1:51123/oauth-callback`` and supplies its client ID
(and secret, for confidential script apps) once via
``CODELABOON_REDDIT_CLIENT_ID`` / ``CODELABOON_REDDIT_CLIENT_SECRET`` or
a ``reddit-oauth.json`` file in the config directory. Tokens are stored
in ``reddit-session.json`` (owner-only) and refresh automatically.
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

AUTH_URL = "https://www.reddit.com/api/v1/authorize"
TOKEN_URL = "https://oauth.reddit.com/api/v1/access_token"
ME_URL = "https://oauth.reddit.com/api/v1/me"
OAUTH_FILE = "reddit-oauth.json"
SESSION_FILE = "reddit-session.json"
SCOPES = "read identity"
PREFERRED_PORT = 51123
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
    client_id = os.environ.get("CODELABOON_REDDIT_CLIENT_ID", "").strip()
    client_secret = os.environ.get("CODELABOON_REDDIT_CLIENT_SECRET", "").strip()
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
        raise ValueError("A Reddit client ID is required.")
    _save_record(OAUTH_FILE, {"client_id": client_id,
                             "client_secret": client_secret.strip()})


def client():
    client_id, client_secret = read_client()
    if not client_id:
        raise ValueError(
            "Reddit sign-in needs your own Reddit app: create an "
            "'installed app' at https://www.reddit.com/prefs/apps with "
            f"redirect URI http://127.0.0.1:{PREFERRED_PORT}/oauth-callback, "
            "then set CODELABOON_REDDIT_CLIENT_ID (and "
            "CODELABOON_REDDIT_CLIENT_SECRET for a script app) or store "
            "them in reddit-oauth.json in the codelaboon config directory."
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


def user_agent():
    username = str(read_session().get("username") or "").strip()
    suffix = f" by u/{username}" if username else ""
    return f"codelaboon-news/1.0{suffix}"


def _pkce_pair():
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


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

    last_error = None
    for port in (PREFERRED_PORT, 0):
        try:
            server = HTTPServer(("127.0.0.1", port), Callback)
            server.timeout = 1
            return server, server.server_port, result
        except OSError as error:
            last_error = error
    raise ValueError(f"Cannot start the Reddit sign-in callback server: {last_error}")


def _me(token):
    try:
        response = requests.get(
            ME_URL, headers={"Authorization": f"Bearer {token}",
                             "User-Agent": user_agent()}, timeout=15)
        if response.status_code == 200:
            data = response.json()
            return data if isinstance(data, dict) else {}
    except (requests.RequestException, ValueError):
        pass
    return {}


def _token_request(data, client_id, client_secret):
    headers = {"Content-Type": "application/x-www-form-urlencoded",
               "User-Agent": user_agent()}
    auth = (client_id, client_secret) if client_secret else None
    if not client_secret:
        data = {**data, "client_id": client_id}
    return requests.post(TOKEN_URL, data=data, headers=headers, auth=auth, timeout=30)


def login(report=None):
    report = report or (lambda message: print(message, flush=True))
    client_id, client_secret = client()
    verifier, challenge = _pkce_pair()
    state = secrets.token_urlsafe(32)
    server, port, result = _open_server()
    redirect = f"http://127.0.0.1:{port}/oauth-callback"
    # reddit.com requires compact authorize params on old clients; the
    # standard endpoint accepts the same fields.
    params = {
        "client_id": client_id, "response_type": "code", "state": state,
        "redirect_uri": redirect, "duration": "permanent", "scope": SCOPES,
        "code_challenge": challenge, "code_challenge_method": "S256",
    }
    url = AUTH_URL + "?" + urlencode(params)
    report("Complete Reddit sign-in in your browser. Waiting up to 5 minutes.")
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
        raise ValueError("Reddit sign-in was cancelled or timed out.")
    if "error" in result:
        detail = result.get("error_description", result["error"])[0]
        raise ValueError(f"Reddit sign-in failed: {detail}")
    if not secrets.compare_digest(result.get("state", [""])[0], state):
        raise ValueError("Reddit sign-in returned an invalid state.")
    code = result.get("code", [""])[0]
    if not code:
        raise ValueError("Reddit sign-in returned no authorization code.")
    response = _token_request(
        {"grant_type": "authorization_code", "code": code,
         "redirect_uri": redirect, "code_verifier": verifier},
        client_id, client_secret)
    if response.status_code != 200:
        raise ValueError(f"Reddit code exchange failed (HTTP {response.status_code}).")
    tokens = response.json()
    if not isinstance(tokens, dict) or not tokens.get("access_token"):
        raise ValueError("Reddit code exchange returned no access token.")
    me = _me(tokens["access_token"])
    record = {
        "type": "reddit", "access_token": tokens["access_token"],
        "refresh_token": tokens.get("refresh_token", ""),
        "expires_at": time.time() + int(tokens.get("expires_in", 3600)),
        "oauth_client_id": client_id,
        "username": str(me.get("name") or ""),
    }
    _save_record(SESSION_FILE, record)
    label = f"u/{record['username']}" if record["username"] else "your account"
    report(f"Reddit connected as {label}. The News channel can now search with your account.")


def access_token():
    """Return a valid Reddit access token, refreshing when necessary."""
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
        raise ValueError("Reddit session expired. Run `codelaboon news login reddit` again.")
    configured_id, configured_secret = read_client()
    stored_id = str(session.get("oauth_client_id") or "")
    client_id = stored_id or configured_id
    client_secret = configured_secret if configured_id == client_id else ""
    response = _token_request(
        {"grant_type": "refresh_token", "refresh_token": refresh_token},
        client_id, client_secret)
    if response.status_code != 200 or not isinstance(response.json(), dict):
        raise ValueError("Reddit session expired. Run `codelaboon news login reddit` again.")
    tokens = response.json()
    if not tokens.get("access_token"):
        raise ValueError("Reddit session expired. Run `codelaboon news login reddit` again.")
    session.update(
        access_token=tokens["access_token"],
        refresh_token=tokens.get("refresh_token", refresh_token),
        expires_at=time.time() + int(tokens.get("expires_in", 3600)),
    )
    _save_record(SESSION_FILE, session)
    return str(session["access_token"])
