import unittest

from codelaboon.work_queue import swarm_harness, validate_swarm

BASE = {"model": "free", "controller": "worker", "workers": 1, "timeout": 60, "interval": 60, "cycles": 1,
        "engine": "claude"}


class TeamTaskTests(unittest.TestCase):
    def test_a_team_task_runs_the_team_script_with_its_members(self):
        argv = swarm_harness({"id": "t", "swarm": dict(BASE, team=["claude", "opencode=a/b"])})["argv"]
        self.assertIn("{source}/codelaboon/team.py", argv)
        self.assertEqual(argv[-4:], ["--member", "claude", "--member", "opencode=a/b"])

    def test_bad_teams_are_refused(self):
        for extra in ({"team": ["claude"]}, {"team": ["claude", "notepad"]},
                      {"team": ["claude", "opencode"], "autonomous": True}):
            with self.assertRaises(ValueError):
                validate_swarm(dict(BASE, **extra))


if __name__ == "__main__":
    unittest.main()
