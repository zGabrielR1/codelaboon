"""RC80: browser-independent headless chat, cookie import, and TUI sync fix."""

import base64
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile
import threading
import time
import unittest
from contextlib import nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests

from codelaboon import __version__
from codelaboon.paths import config_dir
from codelaboon.web import create_server
from providers import browser_chat, browser_cookies, browser_headless
from providers import browser_cdp
from providers.browser_chat import DeepSeekProvider, MODEL
from providers.claude import browser_provider
from tests.release_version import VERSION

ROOT = Path(__file__).resolve().parent.parent


class TempConfigTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        keys = [
            "CODELABOON_BROWSER_CDP_URL",
            "CODELABOON_BROWSER_CDP_TOKEN", "CODELABOON_BROWSER_BIN",
            "CODELABOON_BROWSER_ALLOW_PRIVATE_NETWORK", "CODELABOON_BROWSER_COOKIE_FILE",
            "CODELABOON_BROWSER_COOKIES", "CODELABOON_FIREFOX_PROFILE_DIR",
            "CODELABOON_CHROMIUM_PROFILE_DIR", "CODELABOON_CHROME_COOKIE_KEY",
            "CODELABOON_BROWSER_STORAGE", "CODELABOON_BROWSER_STORAGE_FILE",
        ]
        environment = {"CODELABOON_CONFIG_DIR": str(self.root)}
        for key in keys:
            environment[key] = ""
        self.environment = patch.dict(os.environ, environment)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        for key in keys:
            os.environ.pop(key, None)


class FakeProcess:
    def __init__(self, status=None):
        self.status = status
        self.terminated = False
        self.killed = False
        self.waits = []

    def poll(self):
        return self.status

    def terminate(self):
        self.terminated = True

    def kill(self):
        self.killed = True

    def wait(self, timeout=None):
        self.waits.append(timeout)
        self.status = 0
        return 0


class HeadlessProcessTests(TempConfigTest):
    def test_discover_websocket_http_endpoint_and_errors(self):
        state = {"status": 200, "payload": {}, "auth": None}

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                state["auth"] = self.headers.get("Authorization")
                body = json.dumps(state["payload"]).encode()
                self.send_response(state["status"])
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join(timeout=2)))
        url = f"http://127.0.0.1:{server.server_port}"
        state["payload"] = {"webSocketDebuggerUrl": "ws://127.0.0.1:9222/devtools/browser/x"}
        self.assertEqual(browser_headless._discover_websocket(url, token="secret"),
                         "ws://127.0.0.1:9222/devtools/browser/x")
        self.assertEqual(state["auth"], "Bearer secret")
        self.assertEqual(browser_headless._discover_websocket("ws://127.0.0.1/ws"), "ws://127.0.0.1/ws")

        state["status"] = 500
        with self.assertRaisesRegex(browser_headless.BrowserUnavailableError, "HTTP 500"):
            browser_headless._discover_websocket(url)
        state["status"] = 200
        state["payload"] = {"unexpected": True}
        with self.assertRaisesRegex(browser_headless.BrowserUnavailableError, "did not advertise"):
            browser_headless._discover_websocket(url)
        with self.assertRaisesRegex(browser_headless.BrowserUnavailableError, "Unsupported"):
            browser_headless._discover_websocket("ftp://example.invalid")

    def test_start_chromium_and_reports_failures(self):
        class Client:
            def __init__(self, endpoint, **kwargs):
                self.endpoint = endpoint
                self.closed = False

            def close(self):
                self.closed = True

        process = FakeProcess()

        def fake_popen(command, **kwargs):
            user_data = next(arg.split("=", 1)[1] for arg in command if arg.startswith("--user-data-dir="))
            (Path(user_data) / "DevToolsActivePort").write_text("9222\n/devtools/browser/abc\n", encoding="utf-8")
            return process

        browser = browser_headless.HeadlessBrowser("kimi", start_url="https://www.kimi.com/")
        with patch.object(browser, "_find_chromium", return_value=self.root / "chromium"), \
                patch("subprocess.Popen", side_effect=fake_popen), \
                patch.object(browser_headless, "CDPClient", Client):
            browser.start()
            self.assertEqual(browser.engine, "chromium")
            self.assertEqual(browser.endpoint, "ws://127.0.0.1:9222/devtools/browser/abc")
            client = browser.client
            browser.close()
        self.assertTrue(process.terminated, "chromium process must be terminated")
        self.assertTrue(client.closed)

        failing = browser_headless.HeadlessBrowser("kimi")
        with patch.object(failing, "_find_chromium",
                             side_effect=browser_headless.BrowserUnavailableError("no chromium")), \
                patch.object(browser_headless.browser_firefox, "find", return_value=None):
            with self.assertRaisesRegex(browser_headless.BrowserUnavailableError,
                                        "No headless browser engine.*or Firefox was found"):
                failing.start()

    def test_external_cdp_endpoint_and_process_failures(self):
        client = Mock()
        os.environ["CODELABOON_BROWSER_CDP_URL"] = "http://127.0.0.1:9222"
        os.environ["CODELABOON_BROWSER_CDP_TOKEN"] = "token123"
        with patch.object(browser_headless, "_discover_websocket",
                          return_value="ws://127.0.0.1:9222/devtools/browser") as discover, \
                patch.object(browser_headless, "CDPClient", return_value=client) as client_class:
            browser = browser_headless.HeadlessBrowser("claude")
            browser.start()
            self.assertEqual(browser.engine, "external-cdp")
            discover.assert_called_once_with("http://127.0.0.1:9222", "token123")
            client_class.assert_called_once_with("ws://127.0.0.1:9222/devtools/browser", token="token123")
            browser.close()
        client.close.assert_called_once()


class FakeSession:
    def __init__(self, snapshots, send_result=None, snapshot_error=None, snapshot_error_after=0):
        self.snapshots = list(snapshots)
        self.send_result = send_result if send_result is not None else {"ok": True, "before": []}
        self.snapshot_error = snapshot_error
        self.snapshot_error_after = snapshot_error_after
        self.snapshot_calls = 0
        self.expressions = []
        self.calls = []
        self.navigated = None
        self.target_id = "target-1"

    def call(self, method, params=None, **kwargs):
        self.calls.append((method, params or {}))
        return {}

    def navigate(self, url, **kwargs):
        self.navigated = url

    def evaluate(self, expression, **kwargs):
        self.expressions.append(expression)
        if expression == "typeof globalThis.__codelaboon !== 'undefined'":
            return True
        if expression == "globalThis.__codelaboon.snapshot()":
            self.snapshot_calls += 1
            if self.snapshot_error is not None and self.snapshot_calls > self.snapshot_error_after:
                error, self.snapshot_error = self.snapshot_error, None
                raise error
            if len(self.snapshots) > 1:
                return self.snapshots.pop(0)
            return self.snapshots[0] if self.snapshots else {"ok": True, "signedIn": True}
        if expression.startswith("globalThis.__codelaboon.send("):
            return self.send_result
        return None


class HeadlessChatFlowTests(TempConfigTest):
    def test_run_chat_imports_cookies_sends_and_waits_for_stable_reply(self):
        session = FakeSession(
            [
                {"ok": True, "signedIn": True, "loginPage": False},
                {"ok": True, "signedIn": True, "loginPage": False, "responses": ["old"], "stopping": True},
                {"ok": True, "signedIn": True, "loginPage": False, "responses": ["old", "fresh answer"], "stopping": True},
                {"ok": True, "signedIn": True, "loginPage": False, "responses": ["old", "fresh answer"], "stopping": False},
            ],
            send_result={"ok": True, "before": ["old"]},
        )
        browser = SimpleNamespace(client=object(), engine="chromium")
        imported = [{"name": "sid", "value": "secret", "domain": ".deepseek.com", "path": "/"}]
        storage = {"localStorage": {"userToken": "tok"}, "sessionStorage": {"tab": "1"}}
        with patch.object(browser_headless, "open_page", return_value=session) as open_page, \
                patch.object(browser_headless, "close_page") as close_page, \
                patch.object(browser_cookies, "import_cookies", return_value=imported) as import_cookies, \
                patch.object(browser_cookies, "import_storage", return_value=storage) as import_storage, \
                patch.object(browser_headless, "set_cookies") as set_cookies, \
                patch.object(browser_headless, "REPLY_STABLE_SECONDS", 0.0), \
                patch("time.sleep"):
            result = browser_headless._run_chat(
                browser, "hello", site="deepseek", label="DeepSeek",
                start_url="https://chat.deepseek.com/", backend="chromium", timeout=5.0)
        self.assertEqual(result, "fresh answer")
        open_page.assert_called_once_with(browser.client, url="about:blank")
        import_cookies.assert_called_once_with("deepseek")
        import_storage.assert_called_once_with("deepseek")
        set_cookies.assert_called_once_with(browser.client, session, imported)
        self.assertEqual(session.navigated, "https://chat.deepseek.com/")
        self.assertIn("Page.addScriptToEvaluateOnNewDocument", [call[0] for call in session.calls])
        script = session.calls[0][1]["source"]
        self.assertIn("userToken", script)
        self.assertIn("https://chat.deepseek.com", script)
        self.assertTrue(any("localStorage.setItem" in expr and "userToken" in expr
                            for expr in session.expressions))
        self.assertTrue(any("globalThis.__codelaboon.send(" in expr and "hello" in expr
                            for expr in session.expressions))
        close_page.assert_called_once_with(browser.client, session)

    def test_run_chat_login_and_send_errors_do_not_become_extension_fallback(self):
        browser = SimpleNamespace(client=object(), engine="chromium")
        login_session = FakeSession([{"ok": True, "signedIn": False, "loginPage": True}])
        with patch.object(browser_headless, "open_page", return_value=login_session), \
                patch.object(browser_headless, "close_page") as close_page, \
                patch.object(browser_cookies, "import_cookies", return_value=[]), \
                patch.object(browser_cookies, "import_storage",
                             return_value={"localStorage": {}, "sessionStorage": {}}):
            with self.assertRaisesRegex(browser_headless.BrowserChatError,
                                        "DeepSeek is not signed in.*browser-cookies"):
                browser_headless._run_chat(
                    browser, "hello", site="deepseek", label="DeepSeek",
                    start_url="https://chat.deepseek.com/", backend="chromium", timeout=5.0)
        close_page.assert_called_once_with(browser.client, login_session)

        send_session = FakeSession([{"ok": True, "signedIn": True, "loginPage": False}],
                                   send_result={"ok": False, "error": "The chat page rejected the prompt."})
        with patch.object(browser_headless, "open_page", return_value=send_session), \
                patch.object(browser_headless, "close_page"), \
                patch.object(browser_cookies, "import_cookies", return_value=[]), \
                patch.object(browser_cookies, "import_storage",
                             return_value={"localStorage": {}, "sessionStorage": {}}):
            with self.assertRaisesRegex(browser_headless.BrowserChatError, "rejected the prompt"):
                browser_headless._run_chat(
                    browser, "hello", site="deepseek", label="DeepSeek",
                    start_url="https://chat.deepseek.com/", backend="chromium", timeout=5.0)

    def test_run_chat_timeout_and_bridge_errors(self):
        browser = SimpleNamespace(client=object(), engine="chromium")
        timeout_session = FakeSession(
            [{"ok": True, "signedIn": True, "loginPage": False, "responses": [], "stopping": False}],
            send_result={"ok": True, "before": []},
        )
        with patch.object(browser_headless, "open_page", return_value=timeout_session), \
                patch.object(browser_headless, "close_page"), \
                patch.object(browser_cookies, "import_cookies", return_value=[]), \
                patch.object(browser_cookies, "import_storage",
                             return_value={"localStorage": {}, "sessionStorage": {}}):
            with self.assertRaisesRegex(browser_headless.BrowserChatError, "did not return a reply within 0"):
                browser_headless._run_chat(
                    browser, "hello", site="deepseek", label="DeepSeek",
                    start_url="https://chat.deepseek.com/", backend="chromium", timeout=0.0)

        error_session = FakeSession(
            [{"ok": True, "signedIn": True, "loginPage": False}],
            snapshot_error=browser_cdp.CDPBridgeError("page crashed"),
            snapshot_error_after=1,
            send_result={"ok": True, "before": ["old"]},
        )
        with patch.object(browser_headless, "open_page", return_value=error_session), \
                patch.object(browser_headless, "close_page"), \
                patch.object(browser_cookies, "import_cookies", return_value=[]), \
                patch.object(browser_cookies, "import_storage",
                             return_value={"localStorage": {}, "sessionStorage": {}}), \
                patch.object(browser_headless, "REPLY_STABLE_SECONDS", 0.0), \
                patch("time.sleep"):
            with self.assertRaisesRegex(browser_headless.BrowserChatError, "page crashed"):
                browser_headless._run_chat(
                    browser, "hello", site="deepseek", label="DeepSeek",
                    start_url="https://chat.deepseek.com/", backend="chromium", timeout=5.0)

        missing = browser_headless.HeadlessBrowser("kimi")
        with self.assertRaisesRegex(browser_headless.BrowserUnavailableError, "did not expose"):
            browser_headless._run_chat(
                missing, "hello", site="kimi", label="Kimi",
                start_url="https://www.kimi.com/", backend="chromium", timeout=5.0)

    def test_latest_response_and_snapshot_validation(self):
        self.assertEqual(browser_headless._latest_response(["a", "b"], ["a"]), "b")
        self.assertIsNone(browser_headless._latest_response(["a"], ["a"]))
        self.assertEqual(browser_headless._latest_response(["b"], ["a"]), "b")
        self.assertIsNone(browser_headless._latest_response([], ["a"]))

        session = FakeSession([{"ok": True, "signedIn": True}])
        self.assertEqual(browser_headless._snapshot(session), {"ok": True, "signedIn": True})
        bad = Mock()
        bad.evaluate.side_effect = lambda expr, **kw: False if "typeof" in expr else "not-a-dict"
        with self.assertRaisesRegex(browser_headless.BrowserChatError, "could not attach"):
            browser_headless._inject_automation(bad)

    def test_chat_context_wires_engine_and_timeout(self):
        calls = {}

        class Browser:
            def __init__(self, site, start_url=None, **_window):
                calls["site"] = site
                calls["start_url"] = start_url
                self.engine = "chromium"

            def __enter__(self):
                return self

            def __exit__(self, *args):
                calls["closed"] = True

        with patch.object(browser_headless, "HeadlessBrowser", Browser), \
                patch.object(browser_headless, "_run_chat", return_value="ok") as run:
            self.assertEqual(browser_headless.chat(
                "hi", site="deepseek", label="DeepSeek",
                start_url="https://chat.deepseek.com/", background=True, timeout=7.0), "ok")
        self.assertEqual(calls, {"site": "deepseek", "start_url": "https://chat.deepseek.com/", "closed": True})
        self.assertEqual(run.call_args.kwargs["backend"], "chromium")
        self.assertEqual(run.call_args.kwargs["timeout"], 7.0)


class CookieImportTests(TempConfigTest):
    def setUp(self):
        super().setUp()
        self.firefox_root = self.root / "firefox-profile"
        self.chromium_root = self.root / "chromium-profile"
        self.firefox_root.mkdir()
        self.chromium_root.mkdir()
        os.environ["CODELABOON_FIREFOX_PROFILE_DIR"] = str(self.firefox_root)
        os.environ["CODELABOON_CHROMIUM_PROFILE_DIR"] = str(self.chromium_root)
        # Never read the browser profiles of whoever runs the tests.
        for name in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA"):
            os.environ[name] = str(self.root / "home")

    def test_parse_cookie_file_json_and_netscape(self):
        json_file = self.root / "cookies.json"
        json_file.write_text(json.dumps([
            {"name": "sid", "value": "v", "domain": ".deepseek.com", "path": "/"},
            {"name": "other", "value": "x", "domain": "example.com"},
        ]), encoding="utf-8")
        parsed = browser_cookies.parse_cookie_file(json_file)
        self.assertEqual(len(parsed), 2)
        wrapped = self.root / "wrapped.json"
        wrapped.write_text(json.dumps({"cookies": [{"name": "a", "value": "b", "domain": "claude.ai"}]}),
                           encoding="utf-8")
        self.assertEqual(browser_cookies.parse_cookie_file(wrapped)[0]["name"], "a")
        bad = self.root / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        self.assertEqual(browser_cookies.parse_cookie_file(bad), [])
        self.assertEqual(browser_cookies.parse_cookie_file(self.root / "missing.json"), [])

        netscape = self.root / "cookies.txt"
        netscape.write_text(
            "# Netscape HTTP Cookie File\n\n"
            "#HttpOnly_chat.deepseek.com\tTRUE\t/\tTRUE\t0\tsid\tsecret\n"
            "chat.z.ai\tFALSE\t/\tFALSE\t1999999999\tz\tvalue\n",
            encoding="utf-8",
        )
        cookies = browser_cookies.parse_cookie_file(netscape)
        self.assertEqual(len(cookies), 2)
        self.assertTrue(cookies[0]["httpOnly"])
        self.assertTrue(cookies[0]["secure"])
        self.assertEqual(cookies[0]["expires"], -1)
        self.assertEqual(cookies[1]["expires"], 1999999999.0)

    def test_domain_filtering_and_normalize_cookie(self):
        cookies = browser_cookies._filter_cookies([
            {"name": "sid", "value": "1", "domain": ".chat.deepseek.com", "secure": 1,
             "httpOnly": True, "expiry": 100, "sameSite": "no_restriction"},
            {"name": "bare", "value": "2", "domain": "deepseek.com", "isSecure": True,
             "is_httponly": 1, "same_site": "lax"},
            {"name": "evil", "value": "3", "domain": "evil-deepseek.com"},
            {"name": "urlonly", "value": "4", "url": "https://chat.deepseek.com/"},
            {"name": "", "value": "5", "domain": "deepseek.com"},
            "not-a-cookie",
        ], ("deepseek.com",))
        by_name = {cookie["name"]: cookie for cookie in cookies}
        self.assertEqual(set(by_name), {"sid", "bare", "urlonly"})
        self.assertEqual(by_name["sid"]["sameSite"], "None")
        self.assertTrue(by_name["sid"]["secure"])
        self.assertTrue(by_name["sid"]["httpOnly"])
        self.assertEqual(by_name["bare"]["sameSite"], "Lax")
        self.assertEqual(by_name["urlonly"]["path"], "/")
        self.assertIsNone(browser_cdp.normalize_cookie({"name": "x", "value": "1"}))
        self.assertIsNone(browser_cdp.normalize_cookie({"domain": "deepseek.com", "value": "1"}))
        self.assertEqual(browser_cdp.normalize_cookie(
            {"name": "x", "value": 3, "domain": "chat.deepseek.com", "sameSite": "strict"})["sameSite"],
            "Strict")

    def test_firefox_cookie_import_reads_sqlite_and_wal(self):
        db_path = self.firefox_root / "cookies.sqlite"
        connection = sqlite3.connect(db_path)
        self.addCleanup(connection.close)
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA wal_autocheckpoint=0")
        connection.execute(
            "CREATE TABLE moz_cookies (name TEXT, value TEXT, host TEXT, path TEXT, "
            "expiry INTEGER, isSecure INTEGER, isHttpOnly INTEGER, sameSite INTEGER)")
        connection.execute(
            "INSERT INTO moz_cookies VALUES ('sid', 'secret', '.deepseek.com', '/', 0, 1, 1, 2)")
        connection.execute(
            "INSERT INTO moz_cookies VALUES ('other', 'value', 'example.com', '/', 0, 0, 0, 1)")
        connection.commit()
        self.assertTrue(Path(str(db_path) + "-wal").is_file())
        cookies = browser_cookies.firefox_cookies(("deepseek.com",))
        self.assertEqual(len(cookies), 1)
        self.assertEqual(cookies[0]["name"], "sid")
        self.assertEqual(cookies[0]["value"], "secret")
        self.assertEqual(cookies[0]["sameSite"], "Strict")
        self.assertTrue(cookies[0]["secure"])
        self.assertEqual(cookies[0]["expires"], -1)

        old_profile = self.firefox_root / "old"
        old_profile.mkdir()
        old = sqlite3.connect(old_profile / "cookies.sqlite")
        old.execute(
            "CREATE TABLE moz_cookies (name TEXT, value TEXT, host TEXT, path TEXT, "
            "expiry INTEGER, isSecure INTEGER, isHttpOnly INTEGER)")
        old.execute(
            "INSERT INTO moz_cookies VALUES ('old', 'value', 'kimi.com', '/', 0, 0, 0)")
        old.commit()
        old.close()
        kimi = browser_cookies.firefox_cookies(("kimi.com",))
        self.assertEqual([cookie["name"] for cookie in kimi], ["old"])
        self.assertEqual(kimi[0]["sameSite"], "Lax")

    def test_chromium_cookie_import_plain_and_encrypted(self):
        cookies_dir = self.chromium_root / "Default"
        cookies_dir.mkdir()
        db_path = cookies_dir / "Cookies"
        connection = sqlite3.connect(db_path)
        connection.execute(
            "CREATE TABLE cookies (host_key TEXT, name TEXT, value TEXT, encrypted_value BLOB, "
            "path TEXT, expires_utc INTEGER, is_secure INTEGER, is_httponly INTEGER, samesite INTEGER)")
        future = int((time.time() + 3600 + 11644473600) * 1_000_000)
        old = int((time.time() - 3600 + 11644473600) * 1_000_000)
        connection.execute(
            "INSERT INTO cookies VALUES ('.deepseek.com', 'sid', 'plain', '', '/', ?, 1, 1, 2)",
            (future,))
        connection.execute(
            "INSERT INTO cookies VALUES ('.deepseek.com', 'expired', 'old', '', '/', ?, 1, 0, 1)",
            (old,))
        connection.execute(
            "INSERT INTO cookies VALUES ('example.com', 'other', 'x', '', '/', ?, 1, 0, 1)",
            (future,))
        connection.commit()
        connection.close()
        cookies = browser_cookies.chromium_cookies(("deepseek.com",))
        self.assertEqual([cookie["name"] for cookie in cookies], ["sid"])
        self.assertEqual(cookies[0]["value"], "plain")
        self.assertEqual(cookies[0]["sameSite"], "Strict")
        self.assertEqual(cookies[0]["httpOnly"], True)

        try:
            from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
        except Exception:
            self.skipTest("cryptography is not installed")
        host = ".deepseek.com"
        password = b"peanuts"
        digest = hashlib.pbkdf2_hmac("sha1", password, b"saltysalt", 1, 16)
        plain = hashlib.sha256(host.encode()).digest() + b"encrypted-token"
        padding = 16 - (len(plain) % 16)
        encryptor = Cipher(algorithms.AES(digest), modes.CBC(b" " * 16)).encryptor()
        encrypted = b"v10" + encryptor.update(plain + bytes([padding]) * padding) + encryptor.finalize()
        connection = sqlite3.connect(db_path)
        connection.execute(
            "INSERT INTO cookies VALUES ('.deepseek.com', 'enc', '', ?, '/', ?, 1, 0, 1)",
            (encrypted, future))
        connection.commit()
        connection.close()
        with patch.object(browser_cookies, "_chrome_linux_password", return_value=password):
            cookies = browser_cookies.chromium_cookies(("deepseek.com",))
        by_name = {cookie["name"]: cookie for cookie in cookies}
        self.assertEqual(by_name["enc"]["value"], "encrypted-token")
        self.assertEqual(browser_cookies._decrypt_chromium_linux(b"plain", host), None)

    def test_storage_import_parse_firefox_and_snappy(self):
        raw = {"userToken": "token-json", "theme": 1}
        self.assertEqual(browser_cookies._storage_from_payload(raw, ("https://chat.deepseek.com",)),
                         {"localStorage": {"userToken": "token-json", "theme": "1"},
                          "sessionStorage": {}})
        wrapped = {
            "origins": {
                "https://chat.deepseek.com": {
                    "localStorage": {"userToken": "token-origin"},
                    "sessionStorage": {"tab": "abc"},
                },
                "https://example.com": {"localStorage": {"wrong": "x"}},
            }
        }
        parsed = browser_cookies._storage_from_payload(wrapped, ("https://chat.deepseek.com",))
        self.assertEqual(parsed, {"localStorage": {"userToken": "token-origin"},
                                  "sessionStorage": {"tab": "abc"}})
        listed = [{"name": "userToken", "value": "token-list"}]
        self.assertEqual(browser_cookies._storage_from_payload(listed)["localStorage"],
                         {"userToken": "token-list"})

        storage_file = self.root / "deepseek-storage.json"
        storage_file.write_text(json.dumps({"localStorage": {"userToken": "from-file"}}),
                                encoding="utf-8")
        os.environ["CODELABOON_BROWSER_STORAGE"] = json.dumps(
            {"localStorage": {"userToken": "from-env", "extra": "yes"}})
        explicit = browser_cookies.parse_storage_file(storage_file, ("https://chat.deepseek.com",))
        self.assertEqual(explicit["localStorage"], {"userToken": "from-file"})
        inline = browser_cookies._parse_inline_storage("deepseek", ("https://chat.deepseek.com",))
        self.assertEqual(inline["localStorage"], {"userToken": "from-env", "extra": "yes"})
        os.environ.pop("CODELABOON_BROWSER_STORAGE", None)

        # Raw Snappy block: varint length 5, literal "hello".
        self.assertEqual(browser_cookies._snappy_decompress(b"\x05\x10hello"), b"hello")
        self.assertIsNone(browser_cookies._snappy_decompress(b"\xff\xff"))
        # Copy tag: length 12, literal "ab", copy offset 2 length 10.
        compressed = b"\x0c\x04ab\x19\x02"
        self.assertEqual(browser_cookies._snappy_decompress(compressed), b"ab" * 6)

        sqlite3.connect(self.firefox_root / "cookies.sqlite").close()
        origin_dir = self.firefox_root / "storage" / "default" / "https+++chat.deepseek.com" / "ls"
        origin_dir.mkdir(parents=True)
        db_path = origin_dir / "data.sqlite"
        connection = sqlite3.connect(db_path)
        connection.execute(
            "CREATE TABLE data (key TEXT PRIMARY KEY, value, utf16_length INTEGER, compressed INTEGER)")
        connection.execute("INSERT INTO data VALUES ('userToken', 'firefox-token', 26, 0)")
        connection.execute("INSERT INTO data VALUES ('blobkey', 'smoke', 10, 0)")
        connection.commit()
        connection.close()
        stored = browser_cookies.firefox_local_storage(("https://chat.deepseek.com",))
        self.assertEqual(stored["localStorage"]["userToken"], "firefox-token")
        self.assertEqual(stored["localStorage"]["blobkey"], "smoke")
        self.assertEqual(browser_cookies.import_storage("deepseek"), {
            "localStorage": {"userToken": "firefox-token", "blobkey": "smoke"},
            "sessionStorage": {},
        })
        os.environ["CODELABOON_BROWSER_STORAGE"] = json.dumps(
            {"localStorage": {"userToken": "override", "extra": "yes"}})
        merged = browser_cookies.import_storage("deepseek")
        self.assertEqual(merged["localStorage"],
                         {"userToken": "override", "blobkey": "smoke", "extra": "yes"})
        os.environ.pop("CODELABOON_BROWSER_STORAGE", None)

    def test_explicit_exports_override_browser_cookies_and_merge(self):
        firefox = sqlite3.connect(self.firefox_root / "cookies.sqlite")
        firefox.execute(
            "CREATE TABLE moz_cookies (name TEXT, value TEXT, host TEXT, path TEXT, "
            "expiry INTEGER, isSecure INTEGER, isHttpOnly INTEGER, sameSite INTEGER)")
        firefox.execute(
            "INSERT INTO moz_cookies VALUES ('sid', 'old', '.deepseek.com', '/', 0, 1, 1, 1)")
        firefox.commit()
        firefox.close()
        import_root = config_dir() / "browser-cookies"
        import_root.mkdir(mode=0o700, parents=True)
        (import_root / "deepseek.json").write_text(json.dumps([
            {"name": "sid", "value": "new", "domain": ".deepseek.com", "path": "/", "secure": True},
            {"name": "theme", "value": "dark", "domain": "chat.deepseek.com"},
            {"name": "foreign", "value": "x", "domain": "example.com"},
        ]), encoding="utf-8")
        os.environ["CODELABOON_BROWSER_COOKIES"] = json.dumps([
            {"name": "extra", "value": "1", "domain": "deepseek.com"},
        ])
        cookies = browser_cookies.import_cookies("deepseek")
        by_name = {cookie["name"]: cookie for cookie in cookies}
        self.assertEqual(by_name["sid"]["value"], "new")
        self.assertEqual(set(by_name), {"sid", "theme", "extra"})
        self.assertEqual(len(cookies), 3)

        explicit_file = self.root / "claude-export.txt"
        explicit_file.write_text("claude.ai\tTRUE\t/\tTRUE\t0\tclaude_sid\tabc\n", encoding="utf-8")
        os.environ["CODELABOON_BROWSER_COOKIE_FILE"] = str(explicit_file)
        claude = browser_cookies.import_cookies("claude", include_browsers=False)
        self.assertEqual([(c["name"], c["value"]) for c in claude], [("claude_sid", "abc")])
        self.assertEqual(browser_cookies.import_cookies("unknown"), [])

        existing = [{"name": "a", "value": "1", "domain": ".deepseek.com", "path": "/"}]
        incoming = [
            {"name": "a", "value": "2", "domain": ".deepseek.com", "path": "/"},
            {"name": "b", "value": "3", "domain": ".deepseek.com", "path": "/"},
        ]
        kept = browser_cookies.merge_cookies(existing, incoming)
        self.assertEqual([(c["name"], c["value"]) for c in kept], [("a", "1"), ("b", "3")])
        overwritten = browser_cookies.merge_cookies(existing, incoming, overwrite=True)
        self.assertEqual([(c["name"], c["value"]) for c in overwritten], [("a", "2"), ("b", "3")])


class ProviderDispatchTests(TempConfigTest):
    def test_browser_chat_headless_dispatch_and_extension_fallback(self):
        with patch("providers.browser_chat.browser_headless.chat", return_value="headless") as headless, \
                patch("providers.browser_chat.extension_chat", return_value="extension") as extension:
            self.assertEqual(browser_chat.bridge_chat("hello", site="deepseek", background=True), "headless")
            extension.assert_not_called()
        kwargs = headless.call_args.kwargs
        self.assertEqual(kwargs["site"], "deepseek")
        self.assertEqual(kwargs["label"], "DeepSeek")
        self.assertEqual(kwargs["start_url"], "https://chat.deepseek.com/")
        self.assertTrue(kwargs["background"])

        with patch("providers.browser_chat.browser_headless.chat",
                   side_effect=browser_headless.BrowserUnavailableError("no engine")), \
                patch("providers.browser_chat.extension_chat", return_value="extension") as extension:
            self.assertEqual(browser_chat.bridge_chat("hello", site="kimi"), "extension")
            extension.assert_called_once_with("hello", background=False, site="kimi")

        with patch("providers.browser_chat.browser_headless.chat",
                   side_effect=browser_headless.BrowserChatError("not signed in")), \
                patch("providers.browser_chat.extension_chat") as extension:
            with self.assertRaisesRegex(browser_headless.BrowserChatError, "not signed in"):
                browser_chat.bridge_chat("hello", site="glm")
            extension.assert_not_called()

        with patch("providers.browser_chat.browser_headless.chat",
                   side_effect=browser_headless.BrowserUnavailableError("no engine")), \
                patch("providers.browser_chat.extension_chat", side_effect=ValueError("did not connect")):
            with self.assertRaisesRegex(ValueError, "no engine.*did not connect"):
                browser_chat.bridge_chat("hello", site="deepseek")
        with self.assertRaisesRegex(ValueError, "Unknown browser chat site"):
            browser_chat.bridge_chat("hello", site="unknown")

    def test_claude_provider_headless_dispatch_and_self_enable(self):
        with patch("providers.claude.browser_provider.browser_headless.chat", return_value="claude-headless") as headless, \
                patch("providers.claude.browser_provider.extension_chat") as extension:
            self.assertEqual(browser_provider.chat("hello", background=True), "claude-headless")
            extension.assert_not_called()
        self.assertEqual(headless.call_args.kwargs["site"], "claude")
        self.assertEqual(headless.call_args.kwargs["label"], "Claude.ai")
        self.assertEqual(headless.call_args.kwargs["start_url"], "https://claude.ai/new")
        self.assertTrue(headless.call_args.kwargs["background"])

        with patch("providers.claude.browser_provider.browser_headless.chat",
                   side_effect=browser_headless.BrowserUnavailableError("no engine")), \
                patch("providers.claude.browser_provider.extension_chat", return_value="extension") as extension:
            self.assertEqual(browser_provider.chat("hello"), "extension")
            extension.assert_called_once_with("hello", background=False, site="claude")

        with patch("providers.claude.browser_provider.browser_headless.chat",
                   side_effect=browser_headless.BrowserChatError("login")), \
                patch("providers.claude.browser_provider.extension_chat") as extension:
            with self.assertRaisesRegex(browser_headless.BrowserChatError, "login"):
                browser_provider.chat("hello")
            extension.assert_not_called()

        provider = browser_provider.ClaudeBrowserProvider("")
        self.assertFalse(provider.validate_api_key())
        with patch.object(browser_provider, "chat", return_value="verified") as chat:
            self.assertEqual(browser_provider.test_connection(provider), "verified")
        self.assertTrue(provider.validate_api_key())
        self.assertIn("Codelaboon browser bridge works", chat.call_args.args[0])

    def test_site_test_self_enables_marker_and_setup_wording(self):
        self.assertFalse(DeepSeekProvider("").validate_api_key())
        with patch("providers.browser_chat.bridge_chat", return_value="works") as bridge:
            self.assertEqual(browser_chat.test_site("deepseek"), "works")
        self.assertTrue(browser_chat.profile_marker("deepseek").is_file())
        self.assertEqual(bridge.call_args.kwargs["site"], "deepseek")
        self.assertIn("Codelaboon browser bridge works", bridge.call_args.args[0])
        with self.assertRaisesRegex(ValueError, "Unknown browser chat site"):
            browser_chat.test_site("unknown")

        with patch("builtins.print") as output:
            browser_chat.setup_site("kimi")
        printed = "\n".join(str(call.args[0]) for call in output.call_args_list if call.args)
        self.assertIn("codelaboon kimi-browser login", printed)
        self.assertIn("Optional extension fallback manifest", printed)

    def test_web_site_setup_manifest_and_test_contract(self):
        provider = DeepSeekProvider("")
        server = create_server(0, Mock(providers={"deepseek": provider}))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            url = f"http://127.0.0.1:{server.server_port}"
            token = requests.get(url + "/api/session", timeout=5, headers={'Cookie': server.session_cookie()}).json()["token"]
            headers = {"X-Codelaboon-Token": token}
            setup = url + "/api/deepseek-browser/setup"
            test = url + "/api/deepseek-browser/test"
            self.assertEqual(requests.post(setup, timeout=5).status_code, 403)
            self.assertEqual(requests.post(test, headers=headers, timeout=5).status_code, 400)
            result = requests.post(setup, headers=headers, timeout=5)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json(), {"manifest": str(browser_chat.extension_manifest())})
            self.assertTrue(provider.validate_api_key())
            with patch("providers.browser_chat.test_site", return_value="ok") as tested:
                response = requests.post(test, headers=headers, timeout=5)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), {"connected": True})
            tested.assert_called_once_with("deepseek")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


class ExtensionAndBundleTests(TempConfigTest):
    def test_chromium_and_firefox_manifests_cover_sites(self):
        chat = ROOT / "codelaboon" / "integrations" / "chat-browser"
        claude = ROOT / "codelaboon" / "integrations" / "claude-browser"
        for directory, expected in ((chat, {"https://chat.deepseek.com/*", "https://chat.z.ai/*",
                                            "https://www.kimi.com/*", "https://claude.ai/new*"}),
                                    (claude, {"https://claude.ai/new*"})):
            firefox = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
            chromium = json.loads((directory / "manifest.chromium.json").read_text(encoding="utf-8"))
            self.assertEqual(firefox["manifest_version"], 3)
            self.assertEqual(chromium["manifest_version"], 3)
            self.assertEqual(firefox["version"], chromium["version"])
            self.assertEqual(chromium["background"]["service_worker"], "background.js")
            self.assertEqual(firefox["background"]["scripts"], ["background.js"])
            self.assertEqual(firefox.get("permissions", []), chromium.get("permissions", []))
            self.assertEqual(firefox["host_permissions"], chromium["host_permissions"])
            firefox_matches = {match for script in firefox["content_scripts"]
                               for match in script["matches"]}
            chromium_matches = {match for script in chromium["content_scripts"]
                                for match in script["matches"]}
            self.assertTrue(expected.issubset(firefox_matches))
            self.assertEqual(firefox_matches, chromium_matches)
            self.assertEqual(chromium["host_permissions"], ["http://127.0.0.1/*"])

    def test_extension_javascript_compatibility_and_syntax(self):
        files = [
            ROOT / "codelaboon/integrations/chat-browser/background.js",
            ROOT / "codelaboon/integrations/chat-browser/content.js",
            ROOT / "codelaboon/integrations/claude-browser/background.js",
            ROOT / "codelaboon/integrations/claude-browser/content.js",
            ROOT / "codelaboon/integrations/chat-browser/cdp-automation.js",
        ]
        for path in files:
            source = path.read_text(encoding="utf-8")
            if path.name != "cdp-automation.js":
                self.assertIn("globalThis.browser || globalThis.chrome", source, path)
                self.assertIn("__codelaboonBridgeError", source, path)
        automation = files[-1].read_text(encoding="utf-8")
        for token in ("globalThis.__codelaboon", "chat.deepseek.com", "Message DeepSeek",
                      "excludeResponse", "freshPath"):
            self.assertIn(token, automation)
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        for path in files:
            result = subprocess.run([node, "--check", str(path)], capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, f"{path}: {result.stderr}")

    def test_packaging_includes_headless_and_chromium_files(self):
        manifest_in = (ROOT / "MANIFEST.in").read_text(encoding="utf-8")
        for entry in (
            "recursive-include providers *.py",
            "codelaboon/integrations/chat-browser/cdp-automation.js",
            "codelaboon/integrations/chat-browser/manifest.chromium.json",
            "codelaboon/integrations/claude-browser/manifest.chromium.json",
        ):
            self.assertIn(entry, manifest_in)
        pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
        self.assertIn("integrations/chat-browser/*", pyproject)
        self.assertIn("integrations/claude-browser/*", pyproject)

    def test_vendored_opencode_bundle_has_live_sync_merge_fix(self):
        engine_path = ROOT / "codelaboon" / "_vendor" / "engines.json"
        engines = json.loads(engine_path.read_text(encoding="utf-8"))["engines"]
        info = engines["opencode"]
        archive = ROOT / "codelaboon" / "_vendor" / "opencode.tar.gz"
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        self.assertEqual(info["sha256"], digest)
        self.assertEqual(info["asset"], f"codelaboon-engine-opencode-{digest[:16]}.tar.gz")
        self.assertTrue(info["url"].endswith("/" + info["asset"]))
        with tarfile.open(archive) as bundle:
            manifest = json.loads(bundle.extractfile("UPSTREAM.json").read())
            sync = bundle.extractfile(
                "packages/opencode/src/cli/cmd/tui/context/sync.tsx").read().decode()
        self.assertIn("packages/opencode/src/cli/cmd/tui/context/sync.tsx", manifest["fork_sha256"])
        for marker in ("liveRevision", "dirtySince", "mergeById", "dirtyParts"):
            self.assertIn(marker, sync)
        patch_text = (ROOT / "scripts" / "patches" / "opencode.patch").read_text(encoding="utf-8")
        self.assertIn("a/packages/opencode/src/cli/cmd/tui/context/sync.tsx", patch_text)
        self.assertIn("dirtySince", patch_text)

    def test_version_and_release_notes(self):
        self.assertEqual(__version__, VERSION)
        self.assertTrue((ROOT / "RELEASE-RC90.md").is_file())
        changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn('## ' + VERSION, changelog)


if __name__ == "__main__":
    unittest.main()
