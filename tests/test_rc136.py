import tempfile
import unittest
from pathlib import Path
from unittest import mock

from codelaboon import __version__, autonomy, engine_tasks, limits, task_settings, team
from codelaboon.work_queue import validate_swarm
from tests.release_version import VERSION


def options(**extra):
    return {'controller': 'worker', 'workers': 1, 'timeout': 60, 'interval': 60, 'cycles': 0,
            'model': 'default', 'engine': 'grok', 'autonomous': True, 'models': ['mine/good'], **extra}


class OwnAccountTasks(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        patch = mock.patch.object(limits, 'data_dir', return_value=self.root)
        patch.start()
        self.addCleanup(patch.stop)

    def task(self, **extra):
        return {'id': 't', 'prompt': 'x', 'swarm': options(**extra)}

    def test_version(self):
        self.assertEqual(__version__, VERSION)

    def test_default_is_only_for_engines_with_an_account(self):
        validate_swarm(options())
        validate_swarm(options(engine='antigravity'))
        for bad in (options(engine='claude'), options(team=['grok', 'claude'])):
            with self.assertRaisesRegex(ValueError, 'own account'):
                validate_swarm(bad)

    def test_settings_accept_it(self):
        values = {'worker_model': 'default', 'orchestrator_mode': 'worker', 'orchestrator_model': 'free',
                  'worker_system_prompt': '', 'orchestrator_system_prompt': ''}
        self.assertEqual(task_settings.validate(values)['worker_model'], 'default')

    def test_every_engine_has_a_name(self):
        self.assertEqual(set(engine_tasks.NAMES), set(engine_tasks.ENGINES))

    def test_a_mission_stays_on_the_account(self):
        for engine, model in (('grok', 'default'), ('devin', 'devin/account-default')):
            task, wait = autonomy.prepare(self.root / engine, self.task(engine=engine, model=model))
            self.assertEqual((task['swarm']['model'], wait), (model, 0))
        self.assertEqual(autonomy.candidates(self.task(models=['default', 'mine/good'])), ['mine/good'])

    def test_a_used_up_account_waits_and_keeps_the_assignment(self):
        task = self.task()
        with mock.patch.object(autonomy, 'ask') as asked:
            mission = autonomy.advance(self.root, task, 'You have reached your usage limit.',
                                       {'model': 'default', 'status': 'failed', 'failure_kind': 'execution'}, {})
        asked.assert_not_called()
        self.assertEqual(mission['history'][-1]['outcome'], 'failed: the account reached its usage limit')
        self.assertTrue(autonomy.prepare(self.root, task)[1])

    def test_antigravity_reads_free_as_its_account(self):
        self.assertEqual(team.account_key('antigravity', 'free'), 'account/antigravity')
        self.assertIsNone(team.account_key('antigravity', 'gemini/x'))


if __name__ == '__main__':
    unittest.main()
