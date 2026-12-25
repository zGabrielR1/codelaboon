import contextlib
import io
import unittest
from unittest.mock import patch

from codelaboon import compatible_endpoints, external_engines, vault


class BadInputTests(unittest.TestCase):
    def test_claude_is_not_given_a_provider_that_does_not_exist(self):
        with self.assertRaisesRegex(RuntimeError, "no provider named nope"):
            external_engines.reject_unknown("claude", "nope/model", {"groq"})
        for model in ("", "free", "sonnet", "groq/any", "task/abc"):
            external_engines.reject_unknown("claude", model, {"groq"})
        external_engines.reject_unknown("opencode", "nope/model", {"groq"})

    def test_a_missing_vault_file_is_reported_before_the_passphrase(self):
        errors = io.StringIO()
        with patch("getpass.getpass", side_effect=AssertionError("asked")), contextlib.redirect_stderr(errors):
            self.assertEqual(vault.main(["import", "no-such-file.vault"]), 2)
        self.assertIn("No such file", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
