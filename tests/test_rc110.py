import unittest

from codelaboon.work_queue import swarm_harness, validate_swarm

MISSION = {"model": "one/a", "controller": "worker", "workers": 1, "timeout": 60, "interval": 5, "cycles": 0,
           "engine": "claude", "autonomous": True, "team": ["claude", "opencode=two/b"]}


class TeamMissionTests(unittest.TestCase):
    def test_a_mission_may_use_a_team(self):
        self.assertEqual(validate_swarm(dict(MISSION))["team"], ["claude", "opencode=two/b"])

    def test_the_orchestrators_model_reaches_members_without_their_own(self):
        argv = swarm_harness({"id": "t", "swarm": dict(MISSION, model="other/c")})["argv"]
        self.assertEqual(argv[argv.index("--model") + 1], "other/c")
        self.assertIn("opencode=two/b", argv)


if __name__ == "__main__":
    unittest.main()
