"""Nous Portal sign-in for the Hermes provider (device-code OAuth).

A login here is Codelaboon's own session (`hermes-session.json`, owner-only),
minted with the same device-code flow Hermes Agent itself uses against the
Nous Portal (`hermes-cli` client, `inference:invoke` scope). As a fallback,
a still-valid token from an existing Hermes Agent login
(`~/.hermes/auth.json`, providers.nous) is imported **read-only**: Codelaboon
never writes that store and never redeems Hermes' refresh token (Portal
treats refresh-token reuse as theft and revokes the chain), so an imported
token is used only while unexpired.
"""
import base64
import json
import os
from pathlib import Path
import time
import webbrowser

import requests

from codelaboon.paths import config_dir, home

DEFAULT_PORTAL_URL = "https://portal.nousresearch.com"
DEFAULT_INFERENCE_URL = "https://inference-api.nousresearch.com/v1"
CLIENT_ID = "hermes-cli"
SCOPE = "inference:invoke"
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"


def _portal_url(session=None):
    env = os.environ.get("CODELABOON_HERMES_PORTAL_URL", "").strip().rstrip("/")
    if env:
        return env
    stored = (session or {}).get("portal_base_url") or ""
    return str(stored).rstrip("/") or DEFAULT_PORTAL_URL


def inference_base_url(session=None):
    env = os.environ.get("NOUS_INFERENCE_BASE_URL", "").strip().rstrip("/")
    if env:
        return env
    stored = (session or {}).get("inference_base_url") or ""
    return str(stored).rstrip("/") or DEFAULT_INFERENCE_URL


def session_path():
    return config_dir() / "hermes-session.json"


def _jwt_expiry(token):
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload))
        return float(data["exp"]) if isinstance(data.get("exp"), (int, float)) else None
    except Exception:
        return None


def _iso_expiry(value):
    if isinstance(value, (int, float)):
        return float(value)
    if not isinstance(value, str) or not value.strip():
        return None
    from datetime import datetime, timezone
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.timestamp()


def _unexpired(token, expires_at):
    if not token:
        return False
    expiry = expires_at if isinstance(expires_at, (int, float)) else _jwt_expiry(token)
    return expiry is None or expiry > time.time() + 30


def load_session():
    try:
        value = json.loads(session_path().read_text(encoding='utf-8'))
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


def _save_session(data):
    path = session_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name('.hermes-session-' + str(os.getpid()) + '.tmp')
    try:
        with os.fdopen(os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'w', encoding='utf-8') as stream:
            json.dump(data, stream)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def _session_from_payload(payload, previous=None):
    now = time.time()
    access = str(payload.get("access_token") or "")
    expires = payload.get("expires_in")
    expiry = (now + float(expires)) if isinstance(expires, (int, float)) else _jwt_expiry(access)
    return {
        "access_token": access,
        "refresh_token": str(payload.get("refresh_token") or (previous or {}).get("refresh_token") or ""),
        "expires_at": expiry,
        "portal_base_url": _portal_url(previous),
        "inference_base_url": inference_base_url(previous),
        "obtained_at": now,
    }


def refresh_session(session):
    """Refresh Codelaboon's own Hermes session; returns the access token."""
    refresh = str(session.get("refresh_token") or "")
    if not refresh:
        raise ValueError("Hermes session has no refresh token; run codelaboon login hermes")
    response = requests.post(
        f"{_portal_url(session)}/api/oauth/token",
        headers={"x-nous-refresh-token": refresh},
        data={"grant_type": "refresh_token", "client_id": CLIENT_ID},
        timeout=30,
    )
    if response.status_code != 200:
        raise ValueError(f"Hermes token refresh failed (HTTP {response.status_code}); run codelaboon login hermes")
    refreshed = _session_from_payload(response.json(), previous=session)
    if not refreshed["access_token"]:
        raise ValueError("Hermes token refresh returned no access token")
    _save_session(refreshed)
    return refreshed["access_token"]


def hermes_store_token():
    """A still-valid token from an existing Hermes Agent login, or None.

    Read-only: the agent key (invoke JWT) is preferred, then the portal
    access token. Expired material is ignored rather than refreshed here —
    redeeming Hermes' refresh token from a second process would trip
    Portal's refresh-reuse revocation.
    """
    path = home() / ".hermes" / "auth.json"
    try:
        store = json.loads(path.read_text(encoding='utf-8'))
        nous = store.get("providers", {}).get("nous", {})
    except (OSError, ValueError, AttributeError):
        return None
    if not isinstance(nous, dict):
        return None
    for token_key, expiry_key in (("agent_key", "agent_key_expires_at"), ("access_token", "expires_at")):
        token = str(nous.get(token_key) or "")
        if _unexpired(token, _iso_expiry(nous.get(expiry_key)) or _jwt_expiry(token)):
            return token
    return None


def token():
    """Best current Hermes/Nous access token, or '' when not signed in."""
    session = load_session()
    if session:
        access = str(session.get("access_token") or "")
        if _unexpired(access, session.get("expires_at")):
            return access
        if session.get("refresh_token"):
            try:
                return refresh_session(session)
            except (ValueError, requests.RequestException):
                pass
    return hermes_store_token() or ""


def login(report=None):
    """Device-code sign-in against the Nous Portal; saves Codelaboon's session.

    ``report`` (web UI) receives the verification URL and progress text;
    without it, instructions are printed.
    """
    def emit(text):
        if report is not None:
            report(text)
        else:
            print(text)
    portal = _portal_url()
    try:
        response = requests.post(
            f"{portal}/api/oauth/device/code",
            data={"client_id": CLIENT_ID, "scope": SCOPE}, timeout=30)
        response.raise_for_status()
        device = response.json()
    except (requests.RequestException, ValueError) as error:
        raise ValueError(f"Could not start Hermes sign-in: {error}") from error
    required = ("device_code", "user_code", "verification_uri", "expires_in")
    if any(field not in device for field in required):
        raise ValueError("Hermes device-code response was incomplete")
    url = str(device.get("verification_uri_complete") or device["verification_uri"])
    if report is not None:
        report(url)
        emit(f"Enter code {device['user_code']} at the verification page.")
    else:
        print()
        print("To continue:")
        print(f"  1. Open: {url}")
        print(f"  2. If prompted, enter code: {device['user_code']}")
    try:
        if not webbrowser.open(url):
            emit("Could not open the browser automatically — use the URL above.")
    except Exception:
        emit("Could not open the browser automatically — use the URL above.")
    deadline = time.time() + float(device.get("expires_in") or 300)
    interval = max(1, int(device.get("interval") or 5))
    while time.time() < deadline:
        time.sleep(interval)
        try:
            reply = requests.post(
                f"{portal}/api/oauth/token",
                data={"grant_type": DEVICE_GRANT, "client_id": CLIENT_ID,
                      "device_code": device["device_code"]},
                timeout=30)
        except requests.RequestException:
            continue
        if reply.status_code == 200:
            session = _session_from_payload(reply.json())
            if not session["access_token"]:
                raise ValueError("Hermes token response did not include an access token")
            _save_session(session)
            emit("Hermes sign-in successful! Models are available as provider 'hermes'.")
            return
        try:
            error = str(reply.json().get("error") or "")
        except ValueError:
            error = ""
        if error == "slow_down":
            interval = min(interval + 5, 30)
            continue
        if error in ("authorization_pending", ""):
            continue
        raise ValueError(f"Hermes sign-in failed: {error or reply.status_code}")
    raise ValueError(
        "Timed out waiting for Hermes device authorization. Finish signing in at "
        f"{portal}/login in a normal browser tab, then retry: codelaboon login hermes")
