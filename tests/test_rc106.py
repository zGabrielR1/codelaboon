import unittest
from unittest.mock import MagicMock, patch

from codelaboon import scout


def reply(status):
    response = MagicMock(status_code=status)
    response.json.return_value = {"choices": [{}]}
    return response


class KeylessCheckTests(unittest.TestCase):
    def check(self, *statuses):
        with patch.object(scout.requests, "post", side_effect=[reply(status) for status in statuses]) as post:
            return scout.answering("https://api.example.ai/v1", [f"m{n}" for n in range(30)]), post.call_count

    def test_models_that_cannot_chat_are_skipped(self):
        models, calls = self.check(400, 400, 404, 400, 400, 200)
        self.assertEqual((models[0], calls), ("m5", 6))

    def test_it_stops_once_a_key_is_clearly_required_or_the_rate_is_limited(self):
        self.assertEqual(self.check(401, 401), ([], 2))
        self.assertEqual(self.check(429), ([], 1))


if __name__ == "__main__":
    unittest.main()
