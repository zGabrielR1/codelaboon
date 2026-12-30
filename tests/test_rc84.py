"""RC84: echo guard tolerates small leading-character rendering differences."""
import unittest
from unittest import mock

from codelaboon import __version__
from tests.release_version import VERSION


class RenderDifferenceEchoGuardTests(unittest.TestCase):
    def test_run_chat_ignores_prompt_echo_with_leading_char_difference(self):
        from providers import browser_headless

        prompt = "system:\n" + ("You are an AI agent running in OpenCode. " * 20) + "\n\nuser:\nHello"
        # Simulate DOM/text extraction dropping the leading "s".
        echoed = prompt[1:]
        snapshots = [
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [], "stopping": False, "url": "https://chat.deepseek.com/"},
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [echoed], "stopping": False, "url": "https://chat.deepseek.com/"},
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [echoed], "stopping": False, "url": "https://chat.deepseek.com/"},
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [echoed, "Hello!"], "stopping": False, "url": "https://chat.deepseek.com/"},
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [echoed, "Hello!"], "stopping": False, "url": "https://chat.deepseek.com/"},
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [echoed, "Hello!"], "stopping": False, "url": "https://chat.deepseek.com/"},
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [echoed, "Hello!"], "stopping": False, "url": "https://chat.deepseek.com/"},
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [echoed, "Hello!"], "stopping": False, "url": "https://chat.deepseek.com/"},
        ]
        snap_iter = iter(snapshots)
        times = iter([0.0 + i * 0.4 for i in range(200)])
        fake_session = mock.Mock()
        browser = mock.Mock()
        browser.client = object()
        browser.engine = "test"

        with mock.patch.object(browser_headless, "open_page", return_value=fake_session), mock.patch.object(
            browser_headless.browser_cookies, "import_cookies", return_value=[]
        ), mock.patch.object(browser_headless.browser_cookies, "import_storage", return_value={"localStorage": {}, "sessionStorage": {}}), mock.patch.object(
            browser_headless, "close_page"
        ), mock.patch.object(browser_headless, "_inject_automation"), mock.patch.object(
            browser_headless, "_snapshot", side_effect=lambda _s: next(snap_iter)
        ), mock.patch.object(browser_headless, "_send_prompt", return_value={"ok": True, "before": []}), mock.patch.object(
            browser_headless.time, "sleep"
        ), mock.patch.object(browser_headless.time, "monotonic", side_effect=lambda: next(times)):
            reply = browser_headless._run_chat(
                browser, prompt, site="deepseek", label="DeepSeek",
                start_url="https://chat.deepseek.com/", backend="test", timeout=60,
            )
        self.assertEqual(reply, "Hello!")


class VersionTests(unittest.TestCase):
    def test_version(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        self.assertEqual(__version__, VERSION)
        self.assertTrue((root / "RELEASE-RC90.md").is_file())


if __name__ == "__main__":
    unittest.main()
