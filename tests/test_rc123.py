import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import swarm
from codelaboon.command_line import warn_missing_programs


class SwarmInputTests(unittest.TestCase):
    def test_a_scheduled_task_does_not_run_now(self):
        for extra in (["--schedule-at", "2030-01-01T00:00"], ["--depends-on", "x"], ["--review"]):
            errors = io.StringIO()
            with patch.object(swarm, "execute", side_effect=AssertionError("ran")):
                with contextlib.redirect_stderr(errors), self.assertRaises(SystemExit):
                    swarm.main(["task", *extra])
            self.assertIn(f"{extra[0]} belongs to --continuous", errors.getvalue())

    def test_only_a_missing_check_program_is_reported(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "test.sh").write_text("", encoding="utf-8")
            errors = io.StringIO()
            with contextlib.redirect_stderr(errors):
                warn_missing_programs([["./test.sh"], ["{python}", "-V"]], folder)
            self.assertEqual(errors.getvalue(), "")
            with contextlib.redirect_stderr(errors):
                warn_missing_programs([["no-such-program-here"]], folder)
            self.assertIn("no-such-program-here", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
