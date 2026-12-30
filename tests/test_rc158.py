import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import __version__, agent_acp
from codelaboon import agent_sessions as a
from tests.release_version import VERSION

# A small ACP agent: it asks permission before its one tool.
AGENT = r'''
import json, sys

def put(**message):
    print(json.dumps({'jsonrpc': '2.0', **message}), flush=True)

def update(what, **data):
    put(method='session/update', params={'update': {'sessionUpdate': what, **data}})

def said(kind, text):
    update(kind, content={'type': 'text', 'text': text})

for line in sys.stdin:
    row = json.loads(line)
    method, number = row.get('method'), row.get('id')
    if method == 'initialize':
        put(id=number, result={'agentCapabilities': {'loadSession': True}})
    elif method == 'session/new':
        put(id=number, result={'sessionId': 'sess-new-1'})
    elif method == 'session/load':
        said('user_message_chunk', 'earlier question')
        said('agent_message_chunk', 'earlier answer')
        put(id=number, result={})
    elif method == 'session/prompt':
        said('agent_message_chunk', 'got ' + row['params']['prompt'][0]['text'])
        put(id=900, method='session/request_permission', params={'toolCall': {'title': 'list files'}, 'options': [
            {'optionId': 'yes', 'kind': 'allow_once'}, {'optionId': 'no', 'kind': 'reject_once'}]})
        choice = json.loads(sys.stdin.readline())['result']['outcome']['optionId']
        if choice == 'yes':
            update('tool_call', toolCallId='t', kind='execute', status='pending', rawInput={'command': 'ls'})
            update('tool_call_update', toolCallId='t', status='completed')
        said('agent_message_chunk', 'finished')
        put(id=number, result={'stopReason': 'end_turn'})
'''


class OutsideAgentTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        script = self.folder / 'agent.py'
        script.write_text(AGENT, encoding='utf-8')
        patcher = patch.dict(os.environ, {'CODELABOON_CONFIG_DIR': str(self.folder / 'config')})
        patcher.start()
        self.addCleanup(patcher.stop)
        agent_acp.add('fake', [sys.executable, str(script)], a.AGENTS)

    def run_message(self, session='', auto=False):
        view = a.send('fake', 'hello', session, str(self.folder), auto=auto)
        for _ in range(300):
            view = a.poll(view['job'])
            if view['done']:
                return view
            time.sleep(0.05)
        a.stop_all()
        self.fail('the agent did not finish')

    def test_without_auto_approve_an_action_is_refused_and_said(self):
        view = self.run_message()
        self.assertEqual(view['session'], 'sess-new-1')
        self.assertEqual([e['kind'] for e in view['events']], ['text', 'error', 'text'])
        self.assertIn('list files', view['events'][1]['text'])

    def test_auto_approve_allows_it_and_the_tool_is_shown(self):
        view = self.run_message(auto=True)
        self.assertEqual(view['events'][1],
                         {'kind': 'tool', 'name': 'execute', 'detail': 'ls', 'status': 'completed'})

    def test_a_reopened_session_does_not_repeat_its_history(self):
        view = self.run_message('sess-old-1', auto=True)
        self.assertEqual(view['events'][0], {'kind': 'text', 'text': 'got hello'})
        found = a.history('fake', 'sess-old-1', str(self.folder))
        self.assertEqual(found['messages'], [{'role': 'user', 'content': 'earlier question'},
                                             {'role': 'assistant', 'content': 'earlier answer'}])

    def test_adding_and_removing_agents(self):
        self.assertIn('fake', a.agents())
        for name in ('claude', 'kilo', '-x', 'Bad Name'):
            with self.assertRaises(ValueError):
                agent_acp.add(name, ['x'], a.AGENTS)
        with self.assertRaises(ValueError):
            a.session_id('--auto', 'fake')
        self.assertTrue(agent_acp.remove('fake'))
        with self.assertRaises(ValueError):
            a.send('fake', 'hi', project=str(self.folder))

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
