"""RC82: browser chat prompt-echo guard and tolerant message validation."""
import unittest
from unittest import mock

from codelaboon import __version__
from tests.release_version import VERSION


class BrowserChatValidationTests(unittest.TestCase):
    def test_chat_accepts_conversation_when_last_role_not_user(self):
        from providers.browser_chat import DeepSeekProvider

        provider = DeepSeekProvider("unused")
        with mock.patch.object(provider, "validate_api_key", return_value=True), mock.patch(
            "providers.browser_chat.bridge_chat", return_value="ok"
        ) as bridge:
            reply = provider.chat(
                "web-default",
                [
                    {"role": "system", "content": "rules"},
                    {"role": "user", "content": "Hi"},
                    {"role": "assistant", "content": "previous"},
                ],
            )
        self.assertEqual(reply, "ok")
        prompt = bridge.call_args.args[0]
        self.assertIn("user:\nHi", prompt)
        self.assertIn("assistant:\nprevious", prompt)

    def test_chat_requires_some_user_text_message(self):
        from providers.browser_chat import DeepSeekProvider

        provider = DeepSeekProvider("unused")
        with mock.patch.object(provider, "validate_api_key", return_value=True):
            with self.assertRaises(ValueError) as ctx:
                provider.chat("web-default", [{"role": "system", "content": "rules"}])
        self.assertIn("last role: 'system'", str(ctx.exception))

    def test_chat_accepts_text_part_content(self):
        from providers.browser_chat import DeepSeekProvider

        provider = DeepSeekProvider("unused")
        with mock.patch.object(provider, "validate_api_key", return_value=True), mock.patch(
            "providers.browser_chat.bridge_chat", return_value="ok"
        ) as bridge:
            provider.chat(
                "web-default",
                [{"role": "user", "content": [{"type": "text", "text": "Hi"}]}],
            )
        self.assertEqual(bridge.call_args.args[0], "Hi")


class BrowserHeadlessEchoGuardTests(unittest.TestCase):
    def test_run_chat_ignores_prompt_echo_then_returns_real_reply(self):
        from providers import browser_headless

        prompt = "system:\nrules\n\nuser:\nHi"
        snapshots = [
            # initial signed-in check
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [], "stopping": False, "url": "https://chat.deepseek.com/"},
            # after send: prompt echoed back (user message rendered as matching node)
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [prompt], "stopping": False, "url": "https://chat.deepseek.com/"},
            # still echoing
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [prompt], "stopping": False, "url": "https://chat.deepseek.com/"},
            # real answer appears
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [prompt, "Real answer"], "stopping": False, "url": "https://chat.deepseek.com/"},
            # stable
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [prompt, "Real answer"], "stopping": False, "url": "https://chat.deepseek.com/"},
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [prompt, "Real answer"], "stopping": False, "url": "https://chat.deepseek.com/"},
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [prompt, "Real answer"], "stopping": False, "url": "https://chat.deepseek.com/"},
            {"ok": True, "signedIn": True, "loginPage": False, "responses": [prompt, "Real answer"], "stopping": False, "url": "https://chat.deepseek.com/"},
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
        self.assertEqual(reply, "Real answer")


class VersionTests(unittest.TestCase):
    def test_version_and_release_notes(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        self.assertEqual(__version__, VERSION)
        self.assertTrue((root / "RELEASE-RC90.md").is_file())
        changelog = (root / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn('## ' + VERSION, changelog)


if __name__ == "__main__":
    unittest.main()
