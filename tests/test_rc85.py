"""RC85: normalized prompt-echo guard and OpenCode browser model config."""
import unittest
from pathlib import Path
from unittest import mock

from codelaboon import __version__
from tests.release_version import VERSION


class WhitespaceEchoGuardTests(unittest.TestCase):
    def test_run_chat_ignores_prompt_echo_with_newlines_collapsed_to_spaces(self):
        from providers import browser_headless

        prompt = "system:\n" + ("You are an AI agent running in OpenCode. " * 20) + "\n\nuser:\nHello"
        echoed = prompt.replace("\n\n", " ").replace("\n", " ")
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


class OpenCodeBrowserConfigTests(unittest.TestCase):
    def test_browser_models_offer_emulated_tool_calling(self):
        from codelaboon.native_tui import opencode_config
        rows = [
            {"id": "deepseek/web-default", "name": "DeepSeek", "api": "chat"},
            {"id": "kimi/web-default", "name": "Kimi", "api": "chat"},
            {"id": "glm/web-default", "name": "GLM", "api": "chat"},
            {"id": "claude_browser/web-default", "name": "Claude", "api": "chat"},
            {"id": "chatgpt/gpt-4", "name": "ChatGPT", "api": "chat"},
        ]
        config = opencode_config(rows, "http://127.0.0.1:1/v1", "token")
        models = config["provider"]["codelaboon"]["models"]
        for identifier in ("deepseek/web-default", "kimi/web-default", "glm/web-default", "claude_browser/web-default"):
            self.assertTrue(models[identifier]["tool_call"], identifier)
        self.assertTrue(models["chatgpt/gpt-4"]["tool_call"])


class VersionTests(unittest.TestCase):
    def test_version(self):
        root = Path(__file__).resolve().parents[1]
        self.assertEqual(__version__, VERSION)
        self.assertTrue((root / "RELEASE-RC90.md").is_file())
        self.assertIn('## ' + VERSION, (root / "CHANGELOG.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
