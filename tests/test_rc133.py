import tempfile
import unittest
from pathlib import Path
from unittest import mock

from codelaboon import __version__, limits, team
from tests.release_version import VERSION


class AccountLimits(unittest.TestCase):
    def test_version(self):
        self.assertEqual(__version__, VERSION)

    def run_team(self, replies, task='do it', members=(('grok', 'default'), ('claude', 'free'))):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        ran = []

        def turn(engine, model, prompt, folder, timeout):
            ran.append(engine)
            return replies[engine]

        root = Path(directory.name)
        with mock.patch.object(team, 'data_dir', return_value=root), \
                mock.patch.object(limits, 'data_dir', return_value=root), \
                mock.patch.object(team, 'run_turn', side_effect=turn), \
                mock.patch('codelaboon.task_conversation.save_reply'):
            team.collaborate(task, list(members), rounds=2)
            resting = bool(limits.until('account/grok'))
        return ran, resting

    def test_a_used_up_account_is_skipped(self):
        ran, resting = self.run_team({'grok': (False, 'Error: you have reached your weekly usage limit.'),
                                      'claude': (True, 'ok')})
        self.assertEqual(ran, ['grok', 'claude', 'claude'])
        self.assertTrue(resting)

    def test_the_first_real_pass_cannot_sign_itself_off(self):
        ran, _ = self.run_team({'grok': (False, 'usage limit reached'),
                                'claude': (True, 'fine\\n' + team.DONE)})
        self.assertEqual(ran, ['grok', 'claude', 'claude'])

    def test_ordinary_failures_and_tasks_about_limits_do_not_rest_it(self):
        self.assertFalse(self.run_team({'grok': (False, 'syntax error'), 'claude': (True, 'ok')})[1])
        self.assertFalse(self.run_team({'grok': (False, 'the test "rate limit exceeded" failed'),
                                        'claude': (True, 'ok')}, task='Return "rate limit exceeded" on 429')[1])

    def test_only_own_accounts_are_tracked(self):
        self.assertIsNone(team.account_key('grok', 'free'))
        self.assertIsNone(team.account_key('claude', 'free'))
        self.assertEqual(team.account_key('devin', 'devin/account-default'), 'account/devin')


if __name__ == '__main__':
    unittest.main()
