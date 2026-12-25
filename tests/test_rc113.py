import unittest
from unittest.mock import patch

from codelaboon import swarm


class TeamCommandTests(unittest.TestCase):
    def test_a_team_is_queued_with_its_first_engine(self):
        with patch.object(swarm, "enqueue") as enqueue:
            swarm.main(["do it", "--autonomous", "--member", "claude", "--member", "opencode=a/b",
                        "--check", "python -V"])
        self.assertEqual(enqueue.call_args.kwargs["team"], ["claude", "opencode=a/b"])
        self.assertIn("claude", enqueue.call_args.args)

    def test_a_team_needs_a_queued_task(self):
        with self.assertRaises(SystemExit):
            swarm.main(["do it", "--member", "claude", "--member", "opencode"])


if __name__ == "__main__":
    unittest.main()
