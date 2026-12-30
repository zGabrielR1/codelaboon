import io
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import __version__, agent_hub, agent_mcp, settings
from codelaboon import agent_sessions as a
from tests.release_version import VERSION

SLOW = """import sys, time
sys.stdin.read()
time.sleep(60)
"""
QUICK = """import json, os, sys
sys.stdin.read()
print(json.dumps({'type': 'text', 'sessionID': 'ses_abcdefgh1234',
                  'part': {'text': 'depth ' + os.environ['CODELABOON_AGENT_DEPTH']}}))
"""


def tool(name, **arguments):
    return agent_mcp.handle({'jsonrpc': '2.0', 'id': 1, 'method': 'tools/call',
                             'params': {'name': name, 'arguments': arguments}})['result']


class AgentHubTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        (self.folder / 'slow.py').write_text(SLOW, encoding='utf-8')
        (self.folder / 'quick.py').write_text(QUICK, encoding='utf-8')
        environment = {'CODELABOON_CONFIG_DIR': str(self.folder / 'config'), 'XDG_DATA_HOME': str(self.folder / 'data'),
                       'CLAUDE_CONFIG_DIR': str(self.folder / 'claude'), 'CODELABOON_NATIVE_DIR': str(self.folder / 'n')}
        patcher = patch.dict(os.environ, environment)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name in ('CODELABOON_AGENT_DEPTH', 'CODELABOON_AGENT_AUTO', 'CODELABOON_GATEWAY_TOKEN'):
            os.environ.pop(name, None)
        self.addCleanup(a.stop_all)

    def script(self, name):
        return patch.object(a, 'command', return_value=[sys.executable, str(self.folder / name)])

    def settle(self, run):
        for _ in range(300):
            record = agent_hub.run(run)
            if record and record['done']:
                return record
            time.sleep(0.05)
        self.fail('the run did not finish')

    def test_one_agent_calls_another_and_gets_the_reply(self):
        with self.script('quick.py'):
            result = tool('agent_send', agent='opencode', message='hi', project=str(self.folder))
        self.assertFalse(result['isError'], result)
        self.assertIn('depth 1', result['content'][0]['text'])
        self.assertIn('state: finished', result['content'][0]['text'])

    def test_a_running_agent_is_seen_and_can_be_stopped(self):
        with self.script('slow.py'):
            view = a.send('opencode', 'long job', project=str(self.folder))
        seen = json.loads(tool('agents_activity')['content'][0]['text'])
        self.assertEqual([row['task'] for row in seen['running']], ['long job'])
        self.assertIn('Stopping', tool('run_stop', run=view['job'])['content'][0]['text'])
        self.assertEqual(self.settle(view['job'])['events'][-1]['text'], 'Stopped.')

    def test_agents_cannot_multiply_without_end(self):
        with patch.dict(os.environ, {'CODELABOON_AGENT_DEPTH': str(agent_hub.MAX_DEPTH)}):
            self.assertIn('too deeply', tool('agent_send', agent='opencode', message='hi')['content'][0]['text'])
        for number in range(agent_hub.MAX_RUNNING):
            agent_hub.write({'run': f'{number:032x}', 'done': False, 'started': time.time()})
        with self.script('quick.py'):  # Works on machines without OpenCode.
            result = tool('agent_send', agent='opencode', message='hi', project=str(self.folder))
        self.assertIn('already working', result['content'][0]['text'])

    def test_only_the_person_can_allow_auto_approve(self):
        self.assertNotIn('auto', agent_mcp.TOOLS[4]['inputSchema']['properties'])
        for value, expected in ((None, False), ('1', True)):
            with patch.dict(os.environ, {'CODELABOON_AGENT_AUTO': value} if value else {}), \
                    patch.object(a, 'send', side_effect=ValueError('stop here')) as send:
                tool('agent_send', agent='opencode', message='hi', auto=True)
            self.assertIs(send.call_args.kwargs['auto'], expected)

    def test_sessions_of_every_project_are_found_and_busy_ones_marked(self):
        database = self.folder / 'data/opencode/opencode.db'
        database.parent.mkdir(parents=True)
        now = int(time.time() * 1000)
        connection = sqlite3.connect(database)
        connection.execute('create table session_v2 (id, parent_id, title, directory, time_updated, '
                           'time_busy, time_idle, time_archived)')
        connection.executemany('insert into session_v2 values (?,?,?,?,?,?,?,?)', [
            ('ses_busy', None, 'writing', str(self.folder), now, now, now - 5000, None),
            ('ses_done', None, 'finished', 'elsewhere', now - 9000, now - 9000, now - 8000, None)])
        connection.commit()
        connection.close()
        found = agent_hub.saved_sessions(a.environment)
        self.assertEqual([(row['id'], row['working']) for row in found], [('ses_busy', True), ('ses_done', False)])
        here = agent_hub.saved_sessions(a.environment, project=str(self.folder))
        self.assertEqual([row['id'] for row in here], ['ses_busy'])

    def test_the_server_answers_an_mcp_client(self):
        requests = [{'jsonrpc': '2.0', 'id': 1, 'method': 'initialize', 'params': {}},
                    {'jsonrpc': '2.0', 'method': 'notifications/initialized'},
                    {'jsonrpc': '2.0', 'id': 2, 'method': 'tools/list'}]
        sink = io.BytesIO()
        agent_mcp.serve(io.BytesIO('\n'.join(map(json.dumps, requests)).encode()), sink)
        replies = [json.loads(line) for line in sink.getvalue().splitlines()]
        self.assertEqual([reply['id'] for reply in replies], [1, 2])
        self.assertIn('agent_send', [row['name'] for row in replies[1]['result']['tools']])

    def test_engines_get_the_tools_unless_switched_off(self):
        config = {}
        agent_mcp.configure_opencode(config, 'coding', False)
        self.assertIn(agent_mcp.NAME, config['mcp'])
        for profile, local_only in (('security', False), ('coding', True)):
            self.assertFalse(agent_mcp.enabled(profile, local_only))
        settings.save({'agent_tools': False})
        self.assertFalse(agent_mcp.enabled())

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
