import tempfile
import unittest
from unittest.mock import patch

from codelaboon import autonomy, swarm, work_queue


class RoleModelTests(unittest.TestCase):
    def test_command_line_passes_per_role_models_to_the_mission(self):
        with patch.object(swarm, 'enqueue') as enqueue:
            swarm.main(['goal', '--autonomous', '--role-model', 'coder=deepseek/web-default',
                        '--role-model', 'planner=chatgpt_browser/web-default'])
        self.assertEqual(enqueue.call_args.kwargs['mission']['role_models'],
                         {'coder': 'deepseek/web-default', 'planner': 'chatgpt_browser/web-default'})

    def test_a_malformed_or_misplaced_role_model_is_refused(self):
        for arguments in (['goal', '--autonomous', '--role-model', 'coder'],
                          ['goal', '--role-model', 'coder=a/b']):
            with patch.object(swarm, 'enqueue'), patch('sys.stderr'), self.assertRaises(SystemExit):
                swarm.main(arguments)

    def test_unknown_roles_are_named(self):
        options = {'workers': 1, 'timeout': 60, 'interval': 5, 'cycles': 0, 'model': 'free', 'controller': 'worker',
                   'role_models': {'codr': 'a/b'}}
        with self.assertRaisesRegex(ValueError, 'codr'):
            work_queue.validate_swarm(options)

    def test_the_persons_role_model_wins_until_it_is_cooling_down(self):
        task = {'swarm': {'role_models': {'coder': 'me/model'}}}
        mission = {'models': ['pool/model'], 'role_models': {'coder': 'orchestrator/model'}}
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(autonomy.pick(root, task, mission, 'coder'), 'me/model')
            autonomy.penalize(root, 'me/model', 'rate_limited')
            self.assertEqual(autonomy.pick(root, task, mission, 'coder'), 'orchestrator/model')


if __name__ == '__main__':
    unittest.main()
