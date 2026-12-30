import json
import unittest

from codelaboon import agent_cli


class GrokSessionTests(unittest.TestCase):
    def test_a_session_is_passed_back_to_grok(self):
        args, _ = agent_cli._arguments('grok', True, 'abc', 'hi', '', True, None)
        self.assertEqual(args[args.index('--resume') + 1], 'abc')
        self.assertEqual(args[args.index('--output-format') + 1], 'json')

    def test_the_reply_and_session_are_read(self):
        output = 'notice\n' + json.dumps({'text': ' hello ', 'sessionId': 'abc', 'is_error': False}, indent=2)
        self.assertEqual(agent_cli.parse_grok(output), ('abc', 'hello', False))

    def test_a_cancelled_turn_counts_as_a_failure(self):
        output = json.dumps({'text': '', 'sessionId': 'abc', 'is_error': True})
        self.assertEqual(agent_cli.parse_grok(output), ('abc', '', True))
        self.assertEqual(agent_cli.parse_grok('{"type":"error","message":"no"}'), ('', '', True))

    def test_plain_text_is_left_alone(self):
        self.assertIsNone(agent_cli.parse_grok('just words'))


if __name__ == '__main__':
    unittest.main()
