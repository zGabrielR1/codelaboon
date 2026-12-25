import os
import tempfile
import unittest
from unittest.mock import patch

from codelaboon import antigravity_engine, external_engines, team


class AntigravitySignInTests(unittest.TestCase):
    def setUp(self):
        clean = patch.dict(os.environ, {"CODELABOON_TASK_MODEL": "", "CODELABOON_TASK_CHAT_MODEL": ""})
        clean.start()
        self.addCleanup(clean.stop)

    def test_it_runs_on_its_own_unless_a_codelaboon_model_is_named(self):
        for arguments in ([], ["-p", "do it"], ["--model", "gemini-3-pro"], ["models"]):
            self.assertFalse(antigravity_engine.wants_gateway(arguments), arguments)
        for arguments in (["--model", "gemini/x"], ["--model=codelaboon/gemini/x"]):
            self.assertTrue(antigravity_engine.wants_gateway(arguments), arguments)

    def test_the_default_launch_starts_no_gateway_and_passes_no_token(self):
        with patch.object(external_engines, "executable", return_value="agy"), \
                patch.dict(os.environ, {"GOOGLE_GEMINI_BASE_URL": "http://127.0.0.1:1", "GEMINI_API_KEY": "token"}), \
                patch("codelaboon.native_gateway.serve") as serve, \
                patch("codelaboon.antigravity_engine.subprocess.call", return_value=0) as call:
            self.assertEqual(external_engines.launch("antigravity", ["-p", "do it"]), 0)
        serve.assert_not_called()
        self.assertEqual(call.call_args.args[0], ["agy", "-p", "do it"])
        self.assertNotIn("GOOGLE_GEMINI_BASE_URL", call.call_args.kwargs["env"])
        self.assertNotIn("GEMINI_API_KEY", call.call_args.kwargs["env"])

class TeamTests(unittest.TestCase):
    def run_team(self, replies, **kwargs):
        prompts = []

        def turn(engine, model, prompt, directory, timeout):
            prompts.append((engine, model, prompt))
            return replies.pop(0)

        with tempfile.TemporaryDirectory() as root, patch.object(team, "data_dir", return_value=team.Path(root)), \
                patch.object(team, "run_turn", side_effect=turn), patch("builtins.print"):
            code = team.collaborate("build it", [team.member("claude"), team.member("antigravity")], **kwargs)
        return code, prompts

    def test_members_take_turns_and_see_each_others_reports(self):
        code, prompts = self.run_team([(True, "wrote the parser"), (True, "fixed it\nTEAM: DONE")], rounds=3)
        self.assertEqual(code, 0)
        self.assertEqual([row[:2] for row in prompts], [("claude", "free"), ("antigravity", "default")])
        self.assertIn("wrote the parser", prompts[1][2])
        self.assertNotIn("TEAM: DONE", prompts[0][2])

    def test_a_failed_engine_hands_the_task_on(self):
        code, prompts = self.run_team([(False, "not installed"), (True, "did it")])
        self.assertEqual((code, len(prompts)), (0, 2))
        self.assertIn("FAILED", prompts[1][2])

    def test_a_team_needs_two_known_engines(self):
        for bad in (lambda: team.member("notepad"), lambda: team.collaborate("x", [team.member("claude")])):
            self.assertRaises(ValueError, bad)


if __name__ == "__main__":
    unittest.main()
