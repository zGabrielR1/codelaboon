import unittest
from pathlib import Path
from unittest.mock import patch

from providers import browser_headless as headless
from providers.browser_cdp import CDPBridgeError

SCRIPT = (Path(__file__).resolve().parent.parent
          / "codelaboon/integrations/chat-browser/cdp-automation.js").read_text(encoding="utf-8")


class RealSiteTests(unittest.TestCase):
    def run_chat(self, snapshots):
        ready = {"ok": True, "signedIn": True}
        browser = type("Browser", (), {"client": object(), "engine": "chromium"})()
        with patch.object(headless, "open_page", return_value=type("Page", (), {
                    "navigate": lambda *a: None, "call": lambda *a, **k: None})()), \
                patch.object(headless, "close_page"), patch.object(headless, "_inject_automation"), \
                patch.object(headless, "_snapshot", side_effect=[ready, *snapshots]), \
                patch.object(headless, "_send_prompt", return_value={"ok": True, "before": []}), \
                patch.object(headless, "REPLY_STABLE_SECONDS", 0), patch.object(headless.time, "sleep"), \
                patch.object(headless.browser_cookies, "import_cookies", return_value=[]), \
                patch.object(headless.browser_cookies, "import_storage",
                             return_value={"localStorage": {}, "sessionStorage": {}}):
            return headless._run_chat(browser, "hi", site="glm", label="GLM", start_url="https://chat.z.ai/",
                                      backend="chromium", timeout=5)

    def test_a_verification_puzzle_is_reported_and_never_returned_as_the_reply(self):
        with self.assertRaisesRegex(headless.BrowserChatError, "verification check"):
            self.run_chat([{"challenge": True, "added": "Please drag the slider"}])

    def test_reading_continues_after_the_page_navigates(self):
        reply = {"responses": ["done"]}
        self.assertEqual(self.run_chat([CDPBridgeError("Inspected target navigated or closed"), reply, reply]), "done")

    def test_page_script_knows_the_real_site_pages(self):
        for part in ("um momento", "aliyunCaptcha-window-popup", "signInPrompt()", "refused: refused()"):
            self.assertIn(part, SCRIPT)


if __name__ == "__main__":
    unittest.main()
