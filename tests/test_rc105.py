import unittest
from unittest.mock import patch

from codelaboon import scout, web_features

ROW = {"id": "abc", "host": "api.example.ai", "name": "Example", "base_url": "https://api.example.ai/v1",
       "signup_url": ""}


class ScoutWebTests(unittest.TestCase):
    def post(self, body, status="open", models=("m",), added=None):
        with patch.dict(web_features._offers, {"abc": ROW}, clear=True), \
                patch.object(scout, "probe", return_value=(status, list(models))), \
                patch.object(scout, "add_open", return_value=added), \
                patch.object(web_features.operator_agent, "start") as start:
            return web_features.post("/api/scout/connect", body, lambda: None), start

    def test_only_an_address_from_the_search_can_be_connected(self):
        (status, _), start = self.post({"id": "other", "base_url": "https://evil.test/v1"})
        self.assertEqual(status, 404)
        start.assert_not_called()

    def test_an_address_that_needs_a_key_goes_to_the_operator_with_approvals(self):
        (status, value), start = self.post({"id": "abc", "model": "p/vision"}, status="needs_key", models=())
        self.assertEqual(status, 200)
        self.assertEqual(start.call_args.kwargs, {"approval": "sensitive"})
        self.assertIn("Desktop", value["message"])

    def test_without_a_vision_model_nothing_is_started(self):
        (_, value), start = self.post({"id": "abc"}, status="needs_key", models=())
        start.assert_not_called()
        self.assertIn("needs a key", value["message"])

    def test_an_open_address_is_added(self):
        (_, value), _ = self.post({"id": "abc"}, added={"id": "example"})
        self.assertIn("example", value["message"])


if __name__ == "__main__":
    unittest.main()
