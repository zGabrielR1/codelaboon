"""RC83: stronger long-prompt echo guard."""
import unittest
from unittest import mock

from codelaboon import __version__
from tests.release_version import VERSION


class LongPromptEchoGuardTests(unittest.TestCase):
    def test_run_chat_ignores_long_prompt_prefix_echo(self):
        from providers import browser_headless

        prompt = "system:\n" + ("You are Claude Code. " * 40) + "\n\nuser:\nhi"
        echoed = prompt + "\n\n(claude ui chrome and transcript)"
        snapshots = [
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [], "stopping": False, "url": "https://claude.ai/"},
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [echoed], "stopping": False, "url": "https://claude.ai/"},
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [echoed], "stopping": False, "url": "https://claude.ai/"},
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [echoed, "Hello! How can I help?"], "stopping": False, "url": "https://claude.ai/"},
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [echoed, "Hello! How can I help?"], "stopping": False, "url": "https://claude.ai/"},
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [echoed, "Hello! How can I help?"], "stopping": False, "url": "https://claude.ai/"},
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [echoed, "Hello! How can I help?"], "stopping": False, "url": "https://claude.ai/"},
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [echoed, "Hello! How can I help?"], "stopping": False, "url": "https://claude.ai/"},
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
                browser, prompt, site="claude", label="Claude.ai",
                start_url="https://claude.ai/new", backend="test", timeout=60,
            )
        self.assertEqual(reply, "Hello! How can I help?")


class VersionTests(unittest.TestCase):
    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == "__main__":
    unittest.main()
