import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import __version__, account_engines, antigravity_engine, engine_tasks, execution_policy, grok_engine, hermes_engine
from codelaboon import security_assessment, security_reports
from tests.release_version import VERSION

ROWS = [{'id': 'gemini/flash', 'name': 'Flash', 'api': 'google'}]


class Isolated(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        environment = patch.dict(os.environ, {'CODELABOON_CONFIG_DIR': directory.name, 'CODELABOON_CACHE_DIR': directory.name})
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop('CODELABOON_WORK_PROFILE', None)


class GuidedEngineTests(Isolated):
    def antigravity(self, arguments, profile):
        with patch.object(antigravity_engine, 'home', return_value=self.root), \
                patch.object(antigravity_engine.subprocess, 'call', return_value=0) as call:
            antigravity_engine.launch('agy', arguments, profile, False, ROWS, 'http://127.0.0.1:1/v1', 'token')
        return call.call_args.args[0]

    def test_antigravity_gets_the_instructions_before_its_prompt(self):
        command = self.antigravity(['-p', 'check the lab'], 'security')
        self.assertTrue(command[-1].startswith('You are Codelaboon Security'))
        self.assertTrue(command[-1].endswith('check the lab'))
        self.assertEqual(self.antigravity(['-p', 'check the lab'], 'coding')[-1], 'check the lab')

    def test_a_session_that_cannot_be_guided_is_refused(self):
        with self.assertRaisesRegex(RuntimeError, 'one-off prompt'):
            self.antigravity([], 'security')

    def test_hermes_follows_the_profile_of_a_queued_task(self):
        os.environ['CODELABOON_WORK_PROFILE'] = 'security'
        with patch.object(hermes_engine, '_profile_home', return_value=self.root / 'hermes'), \
                patch.object(hermes_engine, '_seed_auth'), patch.object(hermes_engine, '_seed_config'), \
                patch.object(hermes_engine.subprocess, 'call', return_value=0) as call:
            hermes_engine.launch('hermes', ['-z', 'check the lab', '-m', 'nous/model'])
            self.assertIn('You are Codelaboon Security', call.call_args.args[0][call.call_args.args[0].index('-z') + 1])
            with self.assertRaisesRegex(RuntimeError, 'one-off prompt'):
                hermes_engine.launch('hermes', ['-m', 'nous/model'])

    def test_grok_one_off_prompts_are_guided(self):
        with patch.object(grok_engine.subprocess, 'call', return_value=0) as call:
            grok_engine.launch('grok', ['-p', 'check the lab'], 'security', False, ROWS, 'http://127.0.0.1:1/v1', 'token')
        command = call.call_args.args[0]
        self.assertTrue(command[command.index('-p') + 1].startswith('You are Codelaboon Security'))
        with self.assertRaisesRegex(RuntimeError, 'one-off prompt'):
            grok_engine.launch('grok', [], 'security', False, ROWS, 'http://127.0.0.1:1/v1', 'token')

    def test_devin_tasks_get_the_instructions(self):
        prompt = self.root / 'task.md'
        prompt.write_text('check the lab', encoding='utf-8')
        os.environ['CODELABOON_WORK_PROFILE'] = 'security'
        with patch.object(account_engines, 'run_task', return_value='done') as run:
            engine_tasks.run('devin', 'devin/account-default', prompt, self.root / 'runtime')
        text = run.call_args.args[1].read_text(encoding='utf-8')
        self.assertTrue(text.startswith('You are Codelaboon Security'))
        self.assertTrue(text.endswith('check the lab'))


class FindingTests(Isolated):
    def run_command(self, *arguments):
        with patch('builtins.print'), patch('sys.stderr'):
            security_assessment.main(list(arguments))

    def finding(self, **changes):
        values = {'title': 'Open redirect', 'severity': 'medium', 'component': '/go', 'observed': 'Left the site.',
                  'reproduction': 'curl -i http://127.0.0.1/go?to=x\n<script>alert(1)</script>',
                  'fix': 'Allow known targets only.', **changes}
        return ['finding', '--notes', str(self.root / 'notes.json'),
                *(part for name, value in values.items() for part in ('--' + name, value))]

    def test_findings_are_collected_and_reported(self):
        self.run_command(*self.finding())
        self.run_command(*self.finding(title='Weak cookie', severity='high', observed='api_key=abc123secret was returned'))
        notes = (self.root / 'notes.json').read_text(encoding='utf-8')
        self.assertNotIn('abc123secret', notes)
        self.assertEqual({row['status'] for row in json.loads(notes)['findings']}, {'analyst_reported'})
        self.run_command('report', '--notes', str(self.root / 'notes.json'), '--output', str(self.root / 'report.md'))
        text = (self.root / 'report.md').read_text(encoding='utf-8')
        self.assertLess(text.index('Weak cookie'), text.index('Open redirect'))
        self.assertIn('\n    <script>alert(1)</script>', text)

    def test_an_incomplete_finding_or_a_foreign_file_is_refused(self):
        with self.assertRaises(SystemExit):
            self.run_command(*self.finding(fix=' '))
        self.assertFalse((self.root / 'notes.json').exists())
        (self.root / 'notes.json').write_text('{"kind": "other"}', encoding='utf-8')
        with self.assertRaises(SystemExit):
            self.run_command(*self.finding())
        self.assertEqual((self.root / 'notes.json').read_text(encoding='utf-8'), '{"kind": "other"}')

    def test_the_agent_is_told_how_to_record_a_finding(self):
        prompt = execution_policy.security_prompt()
        self.assertIn('codelaboon security finding', prompt)
        for name in security_reports.FINDING_FIELDS:
            self.assertIn('--' + name, prompt)

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
