import unittest
from unittest.mock import patch

from providers import browser_headless as bh


class FakeBrowser:
    created: list = []
    chromium_missing = False

    def __init__(self, site, *, start_url=None, engine=None):
        self.requested_engine = engine or ""
        self.engine = engine or "obscura"
        FakeBrowser.created.append(self.engine)

    def __enter__(self):
        if self.engine == "chromium" and FakeBrowser.chromium_missing:
            raise bh.BrowserUnavailableError("no chrome")
        return self

    def __exit__(self, *_exc):
        return None


class EngineRetryTests(unittest.TestCase):
    def setUp(self):
        FakeBrowser.created = []
        FakeBrowser.chromium_missing = False

    def chat(self, outcomes):
        with patch.object(bh, "HeadlessBrowser", FakeBrowser), \
                patch.object(bh, "_run_chat", side_effect=outcomes):
            return bh.chat("hi", site="deepseek", label="DeepSeek", start_url="https://example.invalid")

    def test_engine_failure_before_send_retries_in_chromium(self):
        self.assertEqual(self.chat([bh.BrowserEngineError("dropped"), "answer"]), "answer")
        self.assertEqual(FakeBrowser.created, ["obscura", "chromium"])

    def test_failure_after_send_is_not_retried(self):
        with self.assertRaisesRegex(bh.BrowserChatError, "no reply"):
            self.chat([bh.BrowserChatError("no reply")])
        self.assertEqual(FakeBrowser.created, ["obscura"])

    def test_missing_chromium_reports_both_errors_as_chat_error(self):
        FakeBrowser.chromium_missing = True
        with self.assertRaisesRegex(bh.BrowserChatError, "dropped.*no chrome"):
            self.chat([bh.BrowserEngineError("dropped")])


if __name__ == "__main__":
    unittest.main()
