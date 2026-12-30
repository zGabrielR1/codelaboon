import json
import unittest

from codelaboon import agent_cli


class AntigravityConversationTests(unittest.TestCase):
    def test_a_conversation_is_passed_back(self):
        args, _ = agent_cli._arguments('antigravity', True, 'abc', 'hi', '', False, None)
        self.assertEqual(args[args.index('--conversation') + 1], 'abc')
        self.assertEqual(args[-2:], ['-p', 'hi'])
        self.assertNotIn('--dangerously-skip-permissions', args)

    def test_auto_approve_is_passed_without_a_model(self):
        args, _ = agent_cli._arguments('antigravity', True, '', 'hi', '', True, None)
        self.assertIn('--dangerously-skip-permissions', args)

    def test_the_reply_is_read(self):
        output = json.dumps({'conversation_id': 'abc', 'status': 'SUCCESS', 'response': 'hello\n'})
        self.assertEqual(agent_cli.parse_antigravity(output), ('abc', 'hello', False))

    def test_an_error_counts_as_a_failure(self):
        output = json.dumps({'conversation_id': 'abc', 'status': 'ERROR', 'response': ''})
        self.assertEqual(agent_cli.parse_antigravity(output), ('abc', '', True))
        self.assertIsNone(agent_cli.parse_antigravity('plain words'))


if __name__ == '__main__':
    unittest.main()
