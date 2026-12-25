import contextlib
import io
import unittest
from unittest.mock import patch

from codelaboon import swarm


class MissingEngineTests(unittest.TestCase):
    def test_a_missing_team_engine_is_named_but_still_queued(self):
        rows = [{"id": "claude", "installed": True}, {"id": "antigravity", "installed": False}]
        errors = io.StringIO()
        with patch("codelaboon.engine_tasks.catalog", return_value=rows), patch.object(swarm, "enqueue") as enqueue, \
                contextlib.redirect_stderr(errors):
            swarm.main(["do it", "--continuous", "--member", "claude", "--member", "antigravity",
                        "--check", "python -V"])
        enqueue.assert_called_once()
        self.assertIn("antigravity does not look installed", errors.getvalue())
        self.assertNotIn("claude does not", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
