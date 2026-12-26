import unittest

from providers import browser_headless


class LimitBannerTests(unittest.TestCase):
    def test_only_a_limit_notice_counts(self):
        banner = "Sorry, you've reached your message limit. Try again later."
        self.assertEqual(browser_headless._limit_notice({"notices": ["Copied", banner]}), banner)
        for snapshot in (None, {}, {"notices": ["New chat", "Upload limit: 10 MB"]},
                         {"notices": ["You have reached your destination"]}):
            self.assertEqual(browser_headless._limit_notice(snapshot), "")


if __name__ == "__main__":
    unittest.main()
