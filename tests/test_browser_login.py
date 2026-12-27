import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from providers import browser_cookies
from providers import browser_headless as bh


class BrowserLoginTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        environment = patch.dict(os.environ, {"CODELABOON_CONFIG_DIR": directory.name})
        environment.start()
        self.addCleanup(environment.stop)

    def test_login_opens_the_profile_headless_chat_uses_and_marks_it(self):
        process = Mock(**{"poll.return_value": None})
        with patch.object(bh.HeadlessBrowser, "_find_chromium", return_value="chrome"), \
                patch("subprocess.Popen", return_value=process) as popen, \
                patch.object(bh, "LOGIN_WINDOW_SECONDS", 0.0), \
                patch("builtins.input", return_value=""), patch("builtins.print"):
            bh.login("deepseek", label="DeepSeek", start_url="https://example.invalid")
        command = popen.call_args.args[0]
        self.assertIn(f"--user-data-dir={bh.profile_dir('deepseek') / 'chromium'}", command)
        self.assertFalse(any(arg.startswith("--headless") for arg in command))
        self.assertTrue(bh._login_marker("deepseek").is_file())

    def test_own_sign_in_is_not_overwritten_by_imports(self):
        bh._login_marker("deepseek").touch()
        browser = SimpleNamespace(client=object())
        with patch.object(bh, "open_page", side_effect=bh.CDPError("stop")) as page, \
                patch.object(browser_cookies, "import_cookies") as cookies, \
                patch.object(browser_cookies, "import_storage") as storage:
            page.side_effect = None
            page.return_value = Mock(**{"navigate.side_effect": bh.CDPError("stop")})
            browser.diagnostics = lambda: ""
            with patch.object(bh, "close_page"), self.assertRaisesRegex(bh.BrowserChatError, "stop"):
                bh._run_chat(browser, "hi", site="deepseek", label="DeepSeek",
                             start_url="https://example.invalid", backend="chromium", timeout=1.0)
        cookies.assert_not_called()
        storage.assert_not_called()


if __name__ == "__main__":
    unittest.main()
