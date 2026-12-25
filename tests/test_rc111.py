import os
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from codelaboon import limits
from codelaboon.native_gateway import Gateway


class Provider:
    base_url = "https://api.example.ai/v1"
    api_key = "key"

    def __init__(self):
        self.models = ["m"]

    def validate_api_key(self):
        return True

    def _credential(self):
        return "key", "api"

    def _headers(self, credential, mode):
        return {}


def reply(retry_after):
    return MagicMock(status_code=429, headers={"Retry-After": retry_after})


class SpentModelTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher = patch.dict(os.environ, CODELABOON_DATA_DIR=folder.name, CODELABOON_METRICS="0",
                             CODELABOON_MODEL_CHECKS="0", CODELABOON_HEADLESS_TASK="1")
        patcher.start()
        self.addCleanup(patcher.stop)
        compatible = patch("codelaboon.native_gateway.is_compatible", return_value=True)
        compatible.start()
        self.addCleanup(compatible.stop)

    def ask(self, gateway):
        return gateway.request({"model": "mock/m", "messages": []}, "chat")

    def test_a_long_limit_is_final_and_is_not_asked_twice(self):
        gateway = Gateway({"mock": Provider()})
        with patch("codelaboon.native_gateway.requests.post", return_value=reply("600")) as post:
            for _ in range(2):
                with self.assertRaisesRegex(ValueError, "Rate limit reached for mock/m"):
                    self.ask(gateway)
        post.assert_called_once()
        self.assertTrue(limits.until("mock/m"))

    def test_a_short_limit_is_left_for_the_engine_to_retry(self):
        gateway = Gateway({"mock": Provider()})
        response = reply("5")
        with patch("codelaboon.native_gateway.requests.post", return_value=response):
            self.assertIs(self.ask(gateway), response)
        self.assertTrue(limits.until("mock/m"))


if __name__ == "__main__":
    unittest.main()
