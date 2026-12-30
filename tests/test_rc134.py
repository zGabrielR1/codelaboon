import tempfile
import unittest
from pathlib import Path
from unittest import mock

from codelaboon import __version__, autonomy, limits
from tests.release_version import VERSION


class WaitForAccounts(unittest.TestCase):
    def test_version(self):
        self.assertEqual(__version__, VERSION)

    def prepare(self, team, resting):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        task = {'id': 't', 'prompt': 'x', 'swarm': {'team': team, 'model': 'free', 'models': ['free'],
                                                    'autonomous': True}}
        with mock.patch.object(limits, 'data_dir', return_value=root):
            for name in resting:
                limits.spent('account/' + name, 3600)
            _, wait = autonomy.prepare(root, task)
            return wait, [limits.until('account/' + name) for name in resting]

    def test_waits_only_when_every_member_is_resting(self):
        wait, untils = self.prepare(['grok', 'antigravity'], ['grok', 'antigravity'])
        self.assertEqual(wait, min(untils))
        self.assertEqual(self.prepare(['grok', 'claude'], ['grok'])[0], 0)
        self.assertEqual(self.prepare(['grok', 'antigravity'], ['grok'])[0], 0)


if __name__ == '__main__':
    unittest.main()
