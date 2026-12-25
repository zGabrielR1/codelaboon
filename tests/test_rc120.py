import contextlib
import io
import sys
import unittest
from unittest.mock import patch

from codelaboon import cli, routing_metrics


class PromptAndMessageTests(unittest.TestCase):
    def test_no_key_is_asked_for_a_provider_that_does_not_exist(self):
        harness = cli.CodelaboonCLI()
        output = io.StringIO()
        with patch("getpass.getpass", side_effect=AssertionError("asked")), contextlib.redirect_stdout(output):
            with self.assertRaises(SystemExit):
                harness.configure_provider("nope")
        self.assertIn("Provider 'nope' not found", output.getvalue())

    def test_a_prompt_without_input_ends_without_a_traceback(self):
        with patch.object(cli, "_dispatch", side_effect=EOFError), self.assertRaises(SystemExit) as stopped:
            cli.main()
        self.assertIn("input ended", stopped.exception.code)

    def test_a_cancelled_prompt_exits_as_interrupted(self):
        with patch.object(cli, "_dispatch", side_effect=KeyboardInterrupt), self.assertRaises(SystemExit) as stopped:
            with contextlib.redirect_stderr(io.StringIO()):
                cli.main()
        self.assertEqual(stopped.exception.code, 130)

    def test_errors_name_the_subcommand(self):
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors), self.assertRaises(SystemExit):
            routing_metrics.main(["nope"])
        self.assertIn("codelaboon routing: error", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
