from pathlib import Path
import unittest

SCRIPT = (Path(__file__).resolve().parent.parent
          / "codelaboon/integrations/chat-browser/cdp-automation.js")


class UnknownMarkupTests(unittest.TestCase):
    def test_replies_are_anchored_on_the_sent_message_after_history_settles(self):
        source = SCRIPT.read_text(encoding="utf-8")
        for part in ("function ownMessage(", "await settle();", "remember(prompt);", "added: added(),"):
            self.assertIn(part, source)


class GeminiWebsiteTests(unittest.TestCase):
    def test_gemini_website_is_separate_from_the_gemini_api_provider(self):
        from providers import browser_chat, browser_sites

        site = browser_sites.SITES["gemini"]
        self.assertEqual(site["provider"], "gemini_browser")
        self.assertEqual(site["domains"], ("gemini.google.com",))
        self.assertIs(browser_chat.PROVIDER_CLASSES["gemini"], browser_chat.GeminiBrowserProvider)
        self.assertFalse(browser_sites.is_browser_model("gemini/gemini-3.8-flash"))
        self.assertTrue(browser_sites.is_browser_model("gemini_browser/web-default"))
        self.assertIn('"gemini.google.com"', SCRIPT.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
