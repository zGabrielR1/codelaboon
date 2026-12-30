import tempfile
import unittest
from pathlib import Path
from unittest import mock

from codelaboon import __version__, autonomy, limits
from tests.release_version import VERSION


class RightCulprit(unittest.TestCase):
    def test_version(self):
        self.assertEqual(__version__, VERSION)

    def advance(self, team, resting):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        task = {'id': 't', 'prompt': 'x', 'swarm': {'team': team, 'model': 'mine/good', 'models': ['mine/good'],
                                                    'autonomous': True}}
        record = {'model': 'mine/good', 'status': 'failed', 'failure_kind': 'execution'}
        with mock.patch.object(limits, 'data_dir', return_value=root):
            for name in resting:
                limits.spent('account/' + name, 3600)
            before = autonomy.load(root, task)['number']
            with mock.patch.object(autonomy, 'ask', return_value='{"directive": {"role": "coder", "title": "t", "instruction": "i"}}') as asked:
                mission = autonomy.advance(root, task, 'report', record, provider_map={})
            return mission, mission['number'] - before, autonomy.ready_at(root, 'mine/good', 0), asked

    def test_used_up_accounts_keep_the_assignment_and_spare_the_model(self):
        mission, moved, wait, asked = self.advance(['grok', 'antigravity'], ['grok', 'antigravity'])
        self.assertEqual(mission['history'][-1]['outcome'], 'failed: every team account reached its usage limit')
        self.assertEqual((moved, wait), (1, 0))
        asked.assert_not_called()

    def test_an_ordinary_account_failure_spares_the_model_too(self):
        _, _, wait, asked = self.advance(['grok', 'antigravity'], [])
        self.assertEqual(wait, 0)
        asked.assert_called_once()

    def test_a_team_that_uses_the_model_still_counts_against_it(self):
        self.assertTrue(self.advance(['grok', 'claude'], [])[2])


if __name__ == '__main__':
    unittest.main()
