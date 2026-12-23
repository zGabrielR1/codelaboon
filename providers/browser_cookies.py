"""Cookie/session import helpers for headless browser chat.

Codelaboon never asks users to paste passwords.  It imports only cookies and
local storage that belong to the chat site being used, from an explicit export
file or from the local browser profiles the user already signed in with.
Firefox stores cookie values in plaintext SQLite and localStorage in
``ls/data.sqlite``; Chromium-family cookie stores are read when the platform
cookie key is available, and Chromium localStorage uses explicit exports.
Imported values are copied into Codelaboon's own owner-only browser profile and
are never printed or sent anywhere else.
"""

from __future__ import annotations

import base64
import configparser
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Iterable, Mapping
from urllib.parse import urlsplit

from codelaboon.paths import config_dir
from providers.browser_cdp import normalize_cookie

SITE_DOMAINS = {
    "claude": ("claude.ai",),
    "kimi": ("kimi.com",),
    "deepseek": ("deepseek.com",),
    "glm": ("z.ai",),
}

SITE_ORIGINS = {
    "claude": ("https://claude.ai",),
    "kimi": ("https://www.kimi.com", "https://kimi.com"),
    "deepseek": ("https://chat.deepseek.com",),
    "glm": ("https://chat.z.ai",),
}


def site_domains(site: str) -> tuple[str, ...]:
    return SITE_DOMAINS.get(site, ())


def site_origins(site: str) -> tuple[str, ...]:
    return SITE_ORIGINS.get(site, ())


def _domain_matches(host: str, domains: Iterable[str]) -> bool:
    value = (host or "").strip().lower().lstrip(".")
    if not value:
        return False
    for domain in domains:
        candidate = domain.strip().lower().lstrip(".")
        if not candidate:
            continue
        if value == candidate or value.endswith("." + candidate):
            return True
    return False


def _cookie_host(cookie: Mapping[str, Any]) -> str:
    domain = cookie.get("domain") or cookie.get("host") or cookie.get("host_key")
    if isinstance(domain, str) and domain:
        return domain
    raw_url = cookie.get("url")
    if isinstance(raw_url, str) and raw_url:
        try:
            return urlsplit(raw_url).hostname or ""
        except ValueError:
            return ""
    return ""


def _filter_cookies(cookies: Iterable[Mapping[str, Any]], domains: tuple[str, ...]) -> list[dict[str, Any]]:
    if not domains:
        return []
    selected: list[dict[str, Any]] = []
    for raw in cookies:
        if not isinstance(raw, Mapping):
            continue
        host = _cookie_host(raw)
        if not _domain_matches(host, domains):
            continue
        normalized = normalize_cookie(raw)
        if not normalized:
            continue
        selected.append(normalized)
    return selected


def parse_cookie_file(path: Path) -> list[dict[str, Any]]:
    """Parse a JSON cookie export or a Netscape cookies.txt file."""
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    if raw.lstrip().startswith(("[", "{")):
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return []
        if isinstance(data, dict):
            cookies = data.get("cookies")
        else:
            cookies = data
        if isinstance(cookies, list):
            return [dict(item) for item in cookies if isinstance(item, dict)]
        return []
    cookies: list[dict[str, Any]] = []
    for line in raw.splitlines():
        line = line.strip()
        http_only = False
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_"):]
            http_only = True
        elif not line or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) < 7:
            continue
        domain, _flag, path_value, secure, expires, name, value = fields[:7]
        try:
            expiry = float(expires)
        except ValueError:
            expiry = -1
        cookies.append({
            "name": name,
            "value": value,
            "domain": domain,
            "path": path_value or "/",
            "secure": str(secure).upper() == "TRUE",
            "httpOnly": http_only,
            "expires": expiry if expiry > 0 else -1,
        })
    return cookies


def _explicit_cookie_files(site: str) -> list[Path]:
    paths: list[Path] = []
    configured = os.environ.get("CODELABOON_BROWSER_COOKIE_FILE")
    if configured:
        paths.append(Path(configured).expanduser())
    inline = os.environ.get("CODELABOON_BROWSER_COOKIES")
    if inline:
        candidate = Path(inline).expanduser()
        if candidate.is_file():
            paths.append(candidate)
    root = config_dir() / "browser-cookies"
    for name in (f"{site}.json", f"{site}.txt", f"{site}-cookies.json", f"{site}-cookies.txt"):
        paths.append(root / name)
    return paths


def _parse_inline_env(site: str) -> list[dict[str, Any]]:
    inline = os.environ.get("CODELABOON_BROWSER_COOKIES")
    if not inline:
        return []
    candidate = Path(inline).expanduser()
    if candidate.is_file():
        return []
    if not inline.lstrip().startswith(("[", "{")):
        return []
    try:
        data = json.loads(inline)
    except (ValueError, TypeError):
        return []
    cookies = data.get("cookies") if isinstance(data, dict) else data
    if isinstance(cookies, list):
        return [dict(item) for item in cookies if isinstance(item, dict)]
    return []


def _cleanup_cookie_copy(temporary: str | None) -> None:
    if not temporary:
        return
    for suffix in ("", "-wal", "-shm"):
        try:
            Path(temporary + suffix).unlink(missing_ok=True)
        except OSError:
            pass


def _copy_sqlite(path: Path) -> tuple[sqlite3.Connection, str] | None:
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(prefix="codelaboon-cookies-", suffix=".sqlite", delete=False) as handle:
            temporary = handle.name
        shutil.copyfile(path, temporary)
        os.chmod(temporary, 0o600)
        # Live browser databases keep recent writes in WAL files. Copy them
        # beside the snapshot so a freshly signed-in cookie is not missed.
        for suffix in ("-wal", "-shm"):
            sidecar = path.with_name(path.name + suffix)
            if sidecar.is_file():
                target = Path(temporary + suffix)
                shutil.copyfile(sidecar, target)
                os.chmod(target, 0o600)
        connection = sqlite3.connect(f"file:{temporary}?mode=ro", uri=True)
        connection.row_factory = sqlite3.Row
        return connection, temporary
    except (OSError, sqlite3.Error):
        _cleanup_cookie_copy(temporary)
        return None


def _close_sqlite(copied: tuple[sqlite3.Connection, str]) -> None:
    connection, temporary = copied
    try:
        connection.close()
    finally:
        _cleanup_cookie_copy(temporary)


def _firefox_roots() -> list[Path]:
    roots: list[Path] = []
    configured = os.environ.get("CODELABOON_FIREFOX_PROFILE_DIR")
    if configured:
        roots.append(Path(configured).expanduser())
    home = Path.home()
    if os.name == "nt":
        appdata = os.environ.get("APPDATA")
        if appdata:
            roots.append(Path(appdata) / "Mozilla" / "Firefox")
    elif os.sys.platform == "darwin":
        roots.append(home / "Library" / "Application Support" / "Firefox")
    else:
        roots.extend([
            home / ".mozilla" / "firefox",
            home / "snap" / "firefox" / "common" / ".mozilla" / "firefox",
            home / ".var" / "app" / "org.mozilla.firefox" / ".mozilla" / "firefox",
        ])
    return [root for root in roots if root.is_dir()]


def _firefox_profiles() -> list[Path]:
    profiles: list[Path] = []
    seen: set[str] = set()
    for root in _firefox_roots():
        candidates: list[Path] = []
        if (root / "cookies.sqlite").is_file():
            candidates.append(root)
        try:
            candidates.extend(path.parent for path in root.glob("*/cookies.sqlite"))
        except OSError:
            pass
        ini = root / "profiles.ini"
        if ini.is_file():
            parser = configparser.ConfigParser()
            try:
                # read_file + an errors-replaced handle: ConfigParser.read's
                # `errors` kwarg differs across Python versions.
                with ini.open(encoding="utf-8", errors="replace") as handle:
                    parser.read_file(handle)
            except (configparser.Error, OSError):
                parser = None
            if parser is not None:
                for section in parser.sections():
                    if parser.has_option(section, "Path"):
                        candidate = root / parser.get(section, "Path")
                        if (candidate / "cookies.sqlite").is_file():
                            candidates.append(candidate)
        for candidate in candidates:
            key = str(candidate.resolve()) if candidate.exists() else str(candidate)
            if key not in seen and (candidate / "cookies.sqlite").is_file():
                seen.add(key)
                profiles.append(candidate)
    profiles.sort(key=lambda item: (item / "cookies.sqlite").stat().st_mtime, reverse=True)
    return profiles


def firefox_cookies(domains: tuple[str, ...]) -> list[dict[str, Any]]:
    cookies: list[dict[str, Any]] = []
    same_site = {0: "None", 1: "Lax", 2: "Strict"}
    for profile in _firefox_profiles():
        copied = _copy_sqlite(profile / "cookies.sqlite")
        if not copied:
            continue
        connection, _ = copied
        try:
            rows = connection.execute(
                "SELECT name, value, host, path, expiry, isSecure, isHttpOnly, sameSite FROM moz_cookies"
            ).fetchall()
        except sqlite3.Error:
            try:
                rows = connection.execute(
                    "SELECT name, value, host, path, expiry, isSecure, isHttpOnly FROM moz_cookies"
                ).fetchall()
            except sqlite3.Error:
                rows = []
        finally:
            _close_sqlite(copied)
        for row in rows:
            domain = row["host"]
            if not _domain_matches(domain, domains):
                continue
            try:
                expiry = float(row["expiry"] or 0)
            except (TypeError, ValueError):
                expiry = 0
            try:
                same_site_value = row["sameSite"]
            except (IndexError, KeyError):
                same_site_value = 1
            cookies.append({
                "name": row["name"],
                "value": row["value"] or "",
                "domain": domain,
                "path": row["path"] or "/",
                "secure": bool(row["isSecure"]),
                "httpOnly": bool(row["isHttpOnly"]),
                "sameSite": same_site.get(same_site_value, "Lax"),
                "expires": expiry if expiry > 0 else -1,
            })
    return cookies


def _chromium_roots() -> list[Path]:
    roots: list[Path] = []
    configured = os.environ.get("CODELABOON_CHROMIUM_PROFILE_DIR")
    if configured:
        roots.append(Path(configured).expanduser())
    home = Path.home()
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA")
        if local:
            base = Path(local)
            roots.extend([
                base / "Google" / "Chrome" / "User Data",
                base / "Chromium" / "User Data",
                base / "Microsoft" / "Edge" / "User Data",
                base / "BraveSoftware" / "Brave-Browser" / "User Data",
            ])
    elif os.sys.platform == "darwin":
        support = home / "Library" / "Application Support"
        roots.extend([
            support / "Google" / "Chrome",
            support / "Chromium",
            support / "Microsoft Edge",
            support / "BraveSoftware" / "Brave-Browser",
        ])
    else:
        config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
        roots.extend([
            config / "google-chrome",
            config / "chromium",
            config / "microsoft-edge",
            config / "BraveSoftware" / "Brave-Browser",
            config / "vivaldi",
            config / "opera",
        ])
    return [root for root in roots if root.is_dir()]


def _chromium_cookie_files() -> list[Path]:
    found: list[Path] = []
    seen: set[str] = set()
    for root in _chromium_roots():
        candidates: list[Path] = []
        if (root / "Cookies").is_file():
            candidates.append(root / "Cookies")
        try:
            candidates.extend(root.glob("*/Cookies"))
            candidates.extend(root.glob("*/Network/Cookies"))
        except OSError:
            pass
        for candidate in candidates:
            if not candidate.is_file():
                continue
            key = str(candidate.resolve())
            if key not in seen:
                seen.add(key)
                found.append(candidate)
    found.sort(key=lambda item: item.stat().st_mtime, reverse=True)
    return found


def _chrome_linux_password(browser_name: str) -> bytes | None:
    override = os.environ.get("CODELABOON_CHROME_COOKIE_KEY")
    if override:
        try:
            decoded = base64.b64decode(override, validate=True)
            if len(decoded) >= 8:
                return decoded
        except Exception:
            pass
        return override.encode()
    secret_tool = shutil.which("secret-tool")
    if secret_tool:
        application = browser_name.lower()
        try:
            result = subprocess.run(
                [secret_tool, "lookup", "application", application],
                capture_output=True, timeout=1.5, check=False,
            )
            password = result.stdout.strip()
            if result.returncode == 0 and password:
                return password
        except (OSError, subprocess.SubprocessError):
            pass
    return b"peanuts"


def _decrypt_chromium_linux(encrypted: bytes, host: str, browser_name: str = "chrome") -> str | None:
    if not encrypted.startswith((b"v10", b"v11")):
        return None
    try:
        from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    except Exception:
        return None
    password = _chrome_linux_password(browser_name)
    if not password:
        return None
    key = hashlib.pbkdf2_hmac("sha1", password, b"saltysalt", 1, 16)
    try:
        cipher = Cipher(algorithms.AES(key), modes.CBC(b" " * 16))
        decryptor = cipher.decryptor()
        plain = decryptor.update(encrypted[3:]) + decryptor.finalize()
    except Exception:
        return None
    if not plain:
        return None
    padding = plain[-1]
    if not 1 <= padding <= 16 or plain[-padding:] != bytes([padding]) * padding:
        return None
    plain = plain[:-padding]
    host_hash = hashlib.sha256(host.encode("utf-8")).digest()
    if plain.startswith(host_hash):
        plain = plain[32:]
    try:
        return plain.decode("utf-8")
    except UnicodeDecodeError:
        return None


def chromium_cookies(domains: tuple[str, ...]) -> list[dict[str, Any]]:
    cookies: list[dict[str, Any]] = []
    same_site = {-1: "Lax", 0: "None", 1: "Lax", 2: "Strict"}
    now = time.time()
    for path in _chromium_cookie_files():
        copied = _copy_sqlite(path)
        if not copied:
            continue
        connection, _ = copied
        try:
            rows = connection.execute(
                "SELECT host_key, name, value, encrypted_value, path, expires_utc, "
                "is_secure, is_httponly, samesite FROM cookies"
            ).fetchall()
        except sqlite3.Error:
            try:
                rows = connection.execute(
                    "SELECT host_key, name, value, encrypted_value, path, expires_utc, "
                    "is_secure, is_httponly FROM cookies"
                ).fetchall()
            except sqlite3.Error:
                rows = []
        finally:
            _close_sqlite(copied)
        browser_name = "chrome"
        lower_parts = [part.lower() for part in path.parts]
        for candidate in ("google-chrome", "chromium", "microsoft-edge", "brave", "vivaldi", "opera"):
            if any(candidate in part for part in lower_parts):
                browser_name = candidate
                break
        for row in rows:
            host = row["host_key"] or ""
            if not _domain_matches(host, domains):
                continue
            value = row["value"]
            if not value:
                encrypted = row["encrypted_value"] or b""
                if isinstance(encrypted, str):
                    encrypted = encrypted.encode("latin-1", "ignore")
                if encrypted:
                    value = _decrypt_chromium_linux(encrypted, host, browser_name)
            if value is None:
                continue
            try:
                expires_raw = int(row["expires_utc"] or 0)
            except (TypeError, ValueError):
                expires_raw = 0
            expires = expires_raw / 1_000_000 - 11644473600 if expires_raw > 0 else -1
            if expires > 0 and expires <= now:
                continue
            try:
                same_site_value = row["samesite"]
            except (IndexError, KeyError):
                same_site_value = 1
            cookies.append({
                "name": row["name"],
                "value": value,
                "domain": host,
                "path": row["path"] or "/",
                "secure": bool(row["is_secure"]),
                "httpOnly": bool(row["is_httponly"]),
                "sameSite": same_site.get(same_site_value, "Lax"),
                "expires": expires if expires > 0 else -1,
            })
    return cookies


def _storage_items(raw: Any) -> dict[str, str]:
    result: dict[str, str] = {}
    if isinstance(raw, Mapping):
        for key, value in raw.items():
            if not isinstance(key, str) or not key or value is None:
                continue
            if isinstance(value, (str, int, float, bool)):
                result[key] = value if isinstance(value, str) else str(value)
        return result
    if isinstance(raw, list):
        for item in raw:
            if not isinstance(item, Mapping):
                continue
            key = item.get("name", item.get("key"))
            value = item.get("value")
            if isinstance(key, str) and key and value is not None and isinstance(value, (str, int, float, bool)):
                result[key] = value if isinstance(value, str) else str(value)
    return result


def _origin_key(value: str) -> str:
    return value.strip().rstrip("/").lower()


def _storage_from_payload(data: Any, origins: tuple[str, ...] | None = None) -> dict[str, dict[str, str]]:
    local: dict[str, str] = {}
    session: dict[str, str] = {}
    allowed = {_origin_key(origin) for origin in origins} if origins else None

    def merge(target: dict[str, str], values: Mapping[str, str]) -> None:
        target.update(values)

    def collect_origin(entry: Any, origin: str | None = None) -> None:
        if not isinstance(entry, Mapping):
            return
        if allowed is not None:
            candidate = origin if origin is not None else entry.get("origin")
            if candidate is not None:
                if not isinstance(candidate, str) or _origin_key(candidate) not in allowed:
                    return
        merge(local, _storage_items(entry.get("localStorage", entry.get("local_storage"))))
        merge(session, _storage_items(entry.get("sessionStorage", entry.get("session_storage"))))

    if isinstance(data, Mapping):
        if any(key in data for key in ("localStorage", "local_storage", "sessionStorage", "session_storage")):
            collect_origin(data)
        elif isinstance(data.get("origins"), Mapping):
            for origin, entry in data["origins"].items():
                collect_origin(entry, origin if isinstance(origin, str) else None)
        elif isinstance(data.get("origins"), list):
            for entry in data["origins"]:
                collect_origin(entry)
        else:
            # A flat key/value mapping (for example console output from
            # Object.fromEntries(localStorage)) is the site's localStorage.
            merge(local, _storage_items(data))
    elif isinstance(data, list):
        # Accept either a list of {name, value} pairs or a list of origin
        # entries using localStorage/sessionStorage keys.
        if any(isinstance(item, Mapping) and any(key in item for key in (
            "localStorage", "local_storage", "sessionStorage", "session_storage", "origins"
        )) for item in data):
            for entry in data:
                if isinstance(entry, Mapping) and isinstance(entry.get("origins"), (Mapping, list)):
                    nested = {"origins": entry["origins"]}
                    collected = _storage_from_payload(nested, origins)
                    merge(local, collected["localStorage"])
                    merge(session, collected["sessionStorage"])
                else:
                    collect_origin(entry)
        else:
            merge(local, _storage_items(data))
    return {"localStorage": local, "sessionStorage": session}


def parse_storage_file(path: Path, origins: tuple[str, ...] | None = None) -> dict[str, dict[str, str]]:
    """Parse an explicit localStorage/sessionStorage JSON export."""
    try:
        raw = path.read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return {"localStorage": {}, "sessionStorage": {}}
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return {"localStorage": {}, "sessionStorage": {}}
    return _storage_from_payload(data, origins)


def _explicit_storage_files(site: str) -> list[Path]:
    paths: list[Path] = []
    configured = os.environ.get("CODELABOON_BROWSER_STORAGE_FILE")
    if configured:
        paths.append(Path(configured).expanduser())
    inline = os.environ.get("CODELABOON_BROWSER_STORAGE")
    if inline:
        candidate = Path(inline).expanduser()
        if candidate.is_file():
            paths.append(candidate)
    root = config_dir() / "browser-cookies"
    for name in (f"{site}-storage.json", f"{site}-storage.txt", f"{site}-local-storage.json"):
        paths.append(root / name)
    return paths


def _parse_inline_storage(site: str, origins: tuple[str, ...]) -> dict[str, dict[str, str]]:
    inline = os.environ.get("CODELABOON_BROWSER_STORAGE")
    if not inline:
        return {"localStorage": {}, "sessionStorage": {}}
    candidate = Path(inline).expanduser()
    if candidate.is_file():
        return {"localStorage": {}, "sessionStorage": {}}
    if not inline.lstrip().startswith(("[", "{")):
        return {"localStorage": {}, "sessionStorage": {}}
    try:
        data = json.loads(inline)
    except (ValueError, TypeError):
        return {"localStorage": {}, "sessionStorage": {}}
    return _storage_from_payload(data, origins)


def _snappy_decompress(data: bytes) -> bytes | None:
    """Decode a raw Snappy block (as used by Firefox storage values)."""
    index = 0
    length = 0
    shift = 0
    while True:
        if index >= len(data) or shift > 35:
            return None
        byte = data[index]
        index += 1
        length |= (byte & 0x7F) << shift
        if not byte & 0x80:
            break
        shift += 7
    if length > 64 * 1024 * 1024:
        return None
    output = bytearray()
    while index < len(data):
        tag = data[index]
        index += 1
        kind = tag & 0x03
        if kind == 0:
            size = tag >> 2
            if size < 60:
                size += 1
            else:
                extra = size - 59
                if index + extra > len(data) or extra > 4:
                    return None
                size = int.from_bytes(data[index:index + extra], "little") + 1
                index += extra
            if index + size > len(data):
                return None
            output.extend(data[index:index + size])
            index += size
        else:
            if kind == 1:
                if index >= len(data):
                    return None
                size = 4 + ((tag >> 2) & 0x07)
                offset = ((tag & 0xE0) << 3) | data[index]
                index += 1
            elif kind == 2:
                if index + 2 > len(data):
                    return None
                size = 1 + (tag >> 2)
                offset = int.from_bytes(data[index:index + 2], "little")
                index += 2
            else:
                if index + 4 > len(data):
                    return None
                size = 1 + (tag >> 2)
                offset = int.from_bytes(data[index:index + 4], "little")
                index += 4
            if offset <= 0 or offset > len(output):
                return None
            for _ in range(size):
                output.append(output[-offset])
    if len(output) != length:
        return None
    return bytes(output)


def _decode_storage_text(value: Any, compressed: Any = 0) -> str | None:
    if isinstance(value, str):
        return value
    if isinstance(value, (bytes, bytearray, memoryview)):
        payload = bytes(value)
        if compressed:
            decoded = _snappy_decompress(payload)
            if decoded is None:
                return None
            payload = decoded
        try:
            return payload.decode("utf-8")
        except UnicodeDecodeError:
            try:
                return payload.decode("utf-16-le")
            except UnicodeDecodeError:
                return None
    if value is None:
        return None
    return str(value)


def firefox_local_storage(origins: tuple[str, ...]) -> dict[str, dict[str, str]]:
    """Read localStorage values from local Firefox profiles for the origins."""
    local: dict[str, str] = {}
    session: dict[str, str] = {}
    if not origins:
        return {"localStorage": local, "sessionStorage": session}
    encoded = {origin.replace("://", "+++"): origin for origin in origins}
    for profile in _firefox_profiles():
        for container in ("storage/default", "storage/permanent"):
            root = profile / container
            if not root.is_dir():
                continue
            for directory_name, origin in encoded.items():
                db_path = root / directory_name / "ls" / "data.sqlite"
                if not db_path.is_file():
                    continue
                copied = _copy_sqlite(db_path)
                if not copied:
                    continue
                connection, _ = copied
                try:
                    columns = {
                        str(row[1]).lower(): str(row[1])
                        for row in connection.execute("PRAGMA table_info(data)").fetchall()
                    }
                    if "key" in columns and "value" in columns:
                        select = f"SELECT {columns['key']}, {columns['value']}"
                        if "compressed" in columns:
                            select += f", {columns['compressed']}"
                        rows = connection.execute(select + " FROM data").fetchall()
                        for row in rows:
                            key = _decode_storage_text(row[0])
                            if not key or key.startswith("\x00"):
                                continue
                            compressed = row[2] if len(row) > 2 else 0
                            value = _decode_storage_text(row[1], compressed)
                            if value is not None:
                                local[key] = value
                except sqlite3.Error:
                    pass
                finally:
                    _close_sqlite(copied)
    return {"localStorage": local, "sessionStorage": session}


def import_storage(site: str, *, origins: tuple[str, ...] | None = None,
                   include_browsers: bool = True) -> dict[str, dict[str, str]]:
    """Collect site localStorage/sessionStorage from browsers and exports."""
    target_origins = tuple(origins) if origins is not None else site_origins(site)
    local: dict[str, str] = {}
    session: dict[str, str] = {}
    if not target_origins:
        return {"localStorage": local, "sessionStorage": session}
    if include_browsers:
        collected = firefox_local_storage(target_origins)
        local.update(collected["localStorage"])
        session.update(collected["sessionStorage"])
    for source in [_parse_inline_storage(site, target_origins)] + [
        parse_storage_file(path, target_origins)
        for path in _explicit_storage_files(site)
        if path.is_file()
    ]:
        local.update(source["localStorage"])
        session.update(source["sessionStorage"])
    return {"localStorage": local, "sessionStorage": session}


def import_cookies(site: str, *, domains: tuple[str, ...] | None = None,
                   include_browsers: bool = True) -> list[dict[str, Any]]:
    """Collect site cookies from local browsers and explicit export files."""
    target_domains = tuple(domains) if domains is not None else site_domains(site)
    if not target_domains:
        return []
    collected: list[dict[str, Any]] = []
    if include_browsers:
        collected.extend(_filter_cookies(firefox_cookies(target_domains), target_domains))
        collected.extend(_filter_cookies(chromium_cookies(target_domains), target_domains))
    collected.extend(_parse_inline_env(site))
    for path in _explicit_cookie_files(site):
        if path.is_file():
            collected.extend(parse_cookie_file(path))
    result: list[dict[str, Any]] = []
    seen: dict[tuple[str, str, str], int] = {}
    for cookie in _filter_cookies(collected, target_domains):
        key = (cookie.get("name", ""), str(cookie.get("domain", "")).lower(),
               cookie.get("path", "/"))
        if key in seen:
            result[seen[key]] = cookie
        else:
            seen[key] = len(result)
            result.append(cookie)
    return result


def merge_cookies(existing: Iterable[Mapping[str, Any]], incoming: Iterable[Mapping[str, Any]],
                  *, overwrite: bool = False) -> list[dict[str, Any]]:
    """Merge cookie records, preserving profile cookies unless overwrite is set."""
    merged: dict[tuple[str, str, str], dict[str, Any]] = {}
    order: list[tuple[str, str, str]] = []
    for cookie in list(existing) + list(incoming):
        normalized = normalize_cookie(cookie) if isinstance(cookie, Mapping) else None
        if not normalized:
            continue
        key = (normalized["name"], str(normalized.get("domain", "")).lower(),
               normalized.get("path", "/"))
        if key not in merged:
            order.append(key)
            merged[key] = normalized
        elif overwrite:
            merged[key] = normalized
    return [merged[key] for key in order]
