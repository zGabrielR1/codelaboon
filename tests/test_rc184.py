import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import antigravity_engine


class AntigravityApprovalTests(unittest.TestCase):
    def command(self, permissions):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        with patch.dict(os.environ, CODELABOON_CONFIG_DIR=folder.name,
                        CODELABOON_WORK_PERMISSIONS=permissions), \
                patch.object(antigravity_engine, 'home', return_value=Path(folder.name)), \
                patch.object(antigravity_engine.subprocess, 'call', return_value=0) as call:
            antigravity_engine.launch('agy', ['-p', 'hi'], 'coding', False,
                                      [{'id': 'mock/g', 'api': 'google'}], 'http://127.0.0.1:1/v1', 't')
        return call.call_args.args[0]

    def test_auto_approve_is_passed_on(self):
        command = self.command('full')
        self.assertEqual(command.count('--dangerously-skip-permissions'), 1)
        self.assertEqual(command[-2:], ['-p', 'hi'])

    def test_it_is_not_added_otherwise(self):
        self.assertNotIn('--dangerously-skip-permissions', self.command('default'))


if __name__ == '__main__':
    unittest.main()
