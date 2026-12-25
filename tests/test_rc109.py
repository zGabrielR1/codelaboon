import unittest
from unittest.mock import MagicMock, patch

from codelaboon import scout


def resolve(address):
    return lambda *args, **kwargs: [(None, None, None, "", (address, 443))]


class PrivateAddressTests(unittest.TestCase):
    def test_a_name_that_points_inward_is_refused(self):
        for address in ("127.0.0.1", "10.0.0.5", "192.168.1.2", "169.254.169.254", "::1"):
            with patch.object(scout.socket, "getaddrinfo", resolve(address)), \
                    patch.object(scout.requests, "get") as get, patch.object(scout.requests, "post") as post:
                self.assertEqual(scout.fetch_page("https://inside.example.ai/x"), "")
                self.assertEqual(scout.probe("https://inside.example.ai/v1"), ("unreachable", []))
            get.assert_not_called()
            post.assert_not_called()

    def test_a_redirect_to_a_local_address_is_not_followed(self):
        redirect = MagicMock(is_redirect=True, headers={"Location": "http://127.0.0.1:8765/api"})
        redirect.__enter__.return_value = redirect
        with patch.object(scout.socket, "getaddrinfo", resolve("93.184.216.34")), \
                patch.object(scout.requests, "get", return_value=redirect) as get:
            self.assertEqual(scout.fetch_page("https://example.ai/page"), "")
        self.assertEqual(get.call_count, 1)

    def test_providers_are_named_after_their_domain(self):
        for url, name in (("https://api-inference.modelscope.cn/v1", "Modelscope"),
                          ("https://proxy.gonkabroker.com/v1", "Gonkabroker"),
                          ("https://api.example.co.uk/v1", "Example")):
            self.assertEqual(scout._proposal(url, "", "", "search")["name"], name)

    def test_an_installed_opencode_counts_as_installed(self):
        from codelaboon import engine_tasks, external_engines
        with patch.object(external_engines, "existing_binary", return_value="/bin/opencode"), \
                patch.object(external_engines, "managed_executable", return_value=None), \
                patch("codelaboon.runtime_management.inspect", return_value={"state": "not_installed"}), \
                patch("codelaboon.runtime_management.is_enabled", return_value=True):
            rows = {row["id"]: row for row in engine_tasks.catalog()}
        self.assertTrue(rows["opencode"]["installed"])

    def test_a_team_does_not_need_the_single_engine_selected_above_it(self):
        from codelaboon import task_api
        rows = [{"id": name, "installed": name != "jcode"} for name in ("jcode", "claude", "opencode")]
        body = {"objective": "x", "project": ".", "model": "free", "team": ["claude", "opencode"],
                "permissions": "nonsense"}
        # Reaching the policy check means the engines were accepted.
        with patch("codelaboon.engine_tasks.catalog", return_value=rows), \
                self.assertRaisesRegex(ValueError, "Invalid task policy"):
            task_api.enqueue(body)


if __name__ == "__main__":
    unittest.main()
