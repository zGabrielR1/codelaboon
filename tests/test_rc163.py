import json
import os
import shlex
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import __version__, agent_acp, agent_cli, agent_hub, agent_mcp, crush_engine
from codelaboon import agent_sessions as a
from tests.release_version import VERSION


# Answers the way each engine's headless mode does.
STAND_IN = """import json, sys
args, given = sys.argv[1:], sys.stdin.read()
if args[0] == 'exec':
    for row in ({'type': 'thread.started', 'thread_id': '0199a213-81c0-7800-8aa1-bbab2a035a53'},
                {'type': 'item.completed', 'item': {'type': 'command_execution', 'command': 'ls'}},
                {'type': 'item.completed', 'item': {'type': 'agent_message', 'text': 'codex read ' + given}}):
        print(json.dumps(row))
elif args[:3] == ['--print', '--mode', 'json']:
    print(json.dumps({'type': 'session', 'id': 'omp-session-1'}))
    print(json.dumps({'type': 'message_end', 'message': {'role': 'assistant',
                      'content': [{'type': 'text', 'text': 'omp read ' + args[-1]}]}}))
elif args[:2] == ['run', '--format']:
    print(json.dumps({'type': 'text', 'sessionID': 'ses_abcdefgh1234', 'part': {'text': 'kilo read ' + given}}))
elif 'stream-json' in args:
    print(json.dumps({'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': 'claude read ' + given}]}}))
else:
    print('plain reply to: ' + ' '.join(args))
    print(given)
"""


class CalledEngineTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        (self.folder / 'stand_in.py').write_text(STAND_IN, encoding='utf-8')
        patcher = patch.dict(os.environ, {'CODELABOON_CONFIG_DIR': str(self.folder / 'config')})
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop('CODELABOON_AGENT_DEPTH', None)
        os.environ.pop('CODELABOON_GATEWAY_TOKEN', None)
        self.addCleanup(a.stop_all)
        self.asked = []
        real = agent_cli.prepare

        def prepare(name, *rest):
            command, stdin, env, folder = real(name, *rest)
            self.asked.append((name, command, env))
            own = command[1:] if not name.startswith('codelaboon-') else command[command.index('--') + 1:]
            return [sys.executable, str(self.folder / 'stand_in.py'), *own], stdin, env, folder

        for target in (patch.object(agent_cli, 'prepare', prepare),
                       patch.object(agent_cli, 'find', lambda engine: engine + '-program')):
            target.start()
            self.addCleanup(target.stop)

    def run_agent(self, name, message='do it', **options):
        view = a.send(name, message, project=str(self.folder), **options)
        for _ in range(300):
            now = a.poll(view['job'])
            if now['done']:
                return now
            time.sleep(0.05)
        self.fail(name + ' did not finish')

    def test_every_engine_can_be_called(self):
        for name in agent_cli.names():
            with self.subTest(name):
                done = self.run_agent(name, auto=True)
                self.assertNotIn('error', [event['kind'] for event in done['events']], done['events'])
                self.assertIn('text', [event['kind'] for event in done['events']])

    def test_codex_and_omp_sessions_continue_and_can_be_read(self):
        for name in ('codex', 'omp'):
            with self.subTest(name):
                first = self.run_agent(name, 'first', auto=True)
                self.run_agent(name, 'second', session=first['session'], auto=True)
                self.assertIn(first['session'], self.asked[-1][1])
                found = a.history(name, first['session'])
                self.assertEqual([row['content'] for row in found['messages'] if row['role'] == 'user'],
                                 ['first', 'second'])
                self.assertEqual([row['id'] for row in a.sessions(name, str(self.folder))], [first['session']])

    def test_engines_that_never_ask_need_the_person_to_allow_it(self):
        for name in ('crush', 'hermes', 'omp', 'codelaboon-jcode'):
            with self.subTest(name), self.assertRaisesRegex(ValueError, 'auto-approve'):
                a.send(name, 'hi', project=str(self.folder))
        self.assertFalse([r for r in agent_hub.runs()])
        done = self.run_agent('codex')
        self.assertNotIn('--dangerously-bypass-approvals-and-sandbox', self.asked[-1][1])
        self.assertTrue(done['done'])

    def test_a_message_is_never_read_as_an_option(self):
        self.run_agent('grok', '--always-approve')
        command = self.asked[-1][1]
        self.assertNotIn('--always-approve', command)
        self.assertIn(' --always-approve', command)

    def test_codelaboons_providers_and_model_are_passed_on(self):
        self.run_agent('codelaboon-codex', model='codelaboon/kitani/qwen')
        _name, command, env = self.asked[-1]
        self.assertEqual(command[1:7], ['-P', '-m', 'codelaboon', 'tui', '--engine', 'codex'])
        self.assertEqual(env['CODELABOON_TASK_MODEL'], 'kitani/qwen')
        self.assertEqual(env['CODELABOON_WORK_PERMISSIONS'], 'default')


class EveryEngineTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        patcher = patch.dict(os.environ, {'CODELABOON_CONFIG_DIR': str(self.folder)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_jcode_gets_the_tools_beside_its_other_servers(self):
        path = self.folder / 'mcp.json'
        path.write_text(json.dumps({'mcpServers': {'mine': {'command': 'x'}}}), encoding='utf-8')
        agent_mcp.write_mcp_json(path, 'coding', False)
        self.assertEqual(set(json.loads(path.read_text())['mcpServers']), {'mine', agent_mcp.NAME})
        agent_mcp.write_mcp_json(path, 'security', False)
        self.assertEqual(set(json.loads(path.read_text())['mcpServers']), {'mine'})

    def test_an_unreadable_server_file_is_left_alone(self):
        path = self.folder / 'mcp.json'
        path.write_text('not json', encoding='utf-8')
        agent_mcp.write_mcp_json(path, 'coding', False)
        self.assertEqual(path.read_text(), 'not json')

    def test_crush_gets_the_tools_in_the_coding_profile_only(self):
        rows = [{'id': 'm', 'name': 'm', 'api': 'chat'}]
        self.assertIn(agent_mcp.NAME, crush_engine.configuration(rows, 'm', 'coding'))
        self.assertNotIn(agent_mcp.NAME, crush_engine.configuration(rows, 'm', 'security'))

    def test_grok_and_hermes_settings_name_the_tools(self):
        self.assertIn('[mcp_servers.codelaboon-agents]', agent_mcp.grok_toml('coding', False))
        self.assertEqual(agent_mcp.grok_toml('security', False), '')
        path = self.folder / 'config.yaml'
        path.write_text('model:\n  provider: nous\n', encoding='utf-8')
        for _ in range(2):
            agent_mcp.write_hermes_yaml(path, 'coding', False)
        self.assertEqual(path.read_text().count('mcp_servers:'), 1)
        agent_mcp.write_hermes_yaml(path, 'security', False)
        self.assertEqual(path.read_text(), 'model:\n  provider: nous\n')

    def test_crush_takes_each_argument_after_its_own_flag(self):
        words = shlex.split(agent_mcp.crush_line())
        self.assertEqual([words[i + 1] for i, word in enumerate(words) if word == '--args'], agent_mcp.ARGS)
        self.assertFalse([word for word in words if word.startswith('--args=')])

    def test_jcode_can_be_called(self):
        with patch('shutil.which', return_value='jcode-program'):
            self.assertEqual(agent_acp.command('jcode'), ['jcode-program', 'acp'])
            self.assertIn('jcode', agent_acp.available())

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
