import contextlib
import io
import unittest
from unittest.mock import patch

from codelaboon import swarm


class MissionLimitTests(unittest.TestCase):
    def test_a_cycle_limit_is_not_silently_dropped(self):
        errors = io.StringIO()
        with patch.object(swarm, "enqueue", side_effect=AssertionError("queued")):
            with contextlib.redirect_stderr(errors), self.assertRaises(SystemExit):
                swarm.main(["task", "--autonomous", "--cycles", "2"])
        self.assertIn("--cycles does not apply", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
