import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import agent_sessions as a

FAKE = """import json, sys
print(json.dumps({'type': 'text', 'sessionID': 'ses_abcdefgh1234', 'part': {'text': 'got ' + sys.stdin.read()}}))
print(json.dumps({'type': 'tool_use', 'sessionID': 'ses_abcdefgh1234',
                  'part': {'tool': 'shell', 'state': {'status': 'completed', 'input': {'command': 'ls'}}}}))
"""


class AgentSessionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        (self.folder / 'fake.py').write_text(FAKE, encoding='utf-8')
        patcher = patch.object(a, '_own_opencode', return_value='opencode')
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_session_id_is_taken_from_what_was_typed(self):
        self.assertEqual(a.session_id('opencode -s ses_d8160a8cefferewlgFRO1WJImL'), 'ses_d8160a8cefferewlgFRO1WJImL')
        self.assertEqual(a.session_id(''), '')
        with self.assertRaises(ValueError):
            a.session_id('--auto')
        with self.assertRaises(ValueError):
            a.session_id('ses_abcdefgh1234', 'claude')

    def test_the_message_is_never_an_argument(self):
        self.assertEqual(a.command('opencode', 'ses_abcdefgh1234'),
                         ['opencode', 'run', '--format', 'json', '--session', 'ses_abcdefgh1234'])
        self.assertIn('--auto', a.command('opencode', auto=True))
        for model in ('--auto', 'a b', 'x&y'):
            with self.assertRaises(ValueError):
                a.command('opencode', model=model)

    def test_a_message_is_sent_and_what_the_agent_did_comes_back(self):
        with patch.object(a, 'command', return_value=[sys.executable, str(self.folder / 'fake.py')]):
            view = a.send('opencode', '-x "quoted" & text', project=str(self.folder))
        for _ in range(200):
            view = a.poll(view['job'])
            if view['done']:
                break
            time.sleep(0.05)
        self.assertEqual(view['session'], 'ses_abcdefgh1234')
        self.assertEqual(view['events'], [
            {'kind': 'text', 'text': 'got -x "quoted" & text'},
            {'kind': 'tool', 'name': 'shell', 'detail': 'ls', 'status': 'completed'}])

    def test_a_launched_engine_reaches_your_own_sessions(self):
        inside = {'CODELABOON_GATEWAY_TOKEN': 't', 'XDG_DATA_HOME': 'private', 'OPENCODE_CONFIG_CONTENT': '{}'}
        with patch.dict(os.environ, inside):
            env = a._environment('opencode')
        self.assertNotIn('XDG_DATA_HOME', env)
        self.assertNotIn('OPENCODE_CONFIG_CONTENT', env)

    def test_a_claude_session_is_read_from_disk(self):
        session = '076e109b-314f-451d-8887-f4fe6d920fe4'
        saved = self.folder / 'projects' / 'p'
        saved.mkdir(parents=True)
        rows = [{'type': 'user', 'cwd': 'C:/work', 'message': {'content': 'hello'}},
                {'type': 'assistant', 'message': {'content': [
                    {'type': 'tool_use', 'name': 'Bash', 'input': {'command': 'ls'}},
                    {'type': 'text', 'text': 'done'}]}},
                {'type': 'user', 'message': {'content': [{'type': 'tool_result', 'content': 'x'}]}},
                {'type': 'assistant', 'message': {'model': '<synthetic>', 'content': 'No response requested.'}}]
        (saved / f'{session}.jsonl').write_text('\n'.join(map(json.dumps, rows)), encoding='utf-8')
        with patch.dict(os.environ, {'CLAUDE_CONFIG_DIR': str(self.folder)}):
            os.environ.pop('CODELABOON_GATEWAY_TOKEN', None)
            found = a.history('claude', session)
        self.assertEqual(found['project'], 'C:/work')
        self.assertEqual(found['messages'], [{'role': 'user', 'content': 'hello'},
                                             {'role': 'assistant', 'content': '> `Bash` ls\n\ndone'}])


if __name__ == '__main__':
    unittest.main()
