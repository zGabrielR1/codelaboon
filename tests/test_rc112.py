import os
import tempfile
import unittest
from unittest.mock import patch

from codelaboon import limits
from codelaboon.native_gateway import Gateway
from providers import browser_headless as headless


class Browser:
    browser_chat = True

    def __init__(self):
        self.models = ["web-default"]

    def validate_api_key(self):
        return True

    def engine_response(self, model, body):
        headless._reject_site_error("chatgpt", "ChatGPT", "You've reached your limit. Please try again later.")


class BrowserLimitTests(unittest.TestCase):
    def test_a_limit_notice_rests_the_model(self):
        with tempfile.TemporaryDirectory() as folder, \
                patch.dict(os.environ, CODELABOON_DATA_DIR=folder, CODELABOON_MODEL_CHECKS="0"), \
                patch("codelaboon.native_gateway.is_compatible", return_value=True):
            gateway = Gateway({"chatgpt_browser": Browser()})
            with self.assertRaises(headless.BrowserLimitError):
                gateway.request({"model": "chatgpt_browser/web-default", "messages": []}, "chat")
            self.assertTrue(limits.until("chatgpt_browser/web-default"))

    def test_an_answer_about_limits_is_still_an_answer(self):
        for reply in ("Rate limiting protects a server from too many requests.",
                      "You've reached your goal.",
                      "You've reached your limit in this example. " + "x" * 300):
            headless._reject_site_error("chatgpt", "ChatGPT", reply)


if __name__ == "__main__":
    unittest.main()
