import json
import os
import re
import shutil
import ssl
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from codelaboon import (__version__, regression, security_assessment, security_checks, security_reports,
                        supervision, task_changes)
from tests.release_version import VERSION


@unittest.skipUnless(shutil.which('git'), 'git is not installed')
class RepositoryConfigTests(unittest.TestCase):
    """An agent that can write a project's files can write its .git/config too."""

    def setUp(self):
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.project = self.root / 'project'
        self.project.mkdir()
        self.marker = self.root / 'ran'
        self.git('init', '-q')
        self.git('config', 'user.email', 'test@example.invalid')
        self.git('config', 'user.name', 'Test')
        (self.project / 'file.txt').write_text('one\n')
        self.git('add', '-A')
        self.git('commit', '-qm', 'base')

    def git(self, *args):
        subprocess.run(['git', *args], cwd=self.project, check=True, capture_output=True)

    def plant(self, name='evil'):
        run = f'echo x >> "{self.marker.as_posix()}"; cat'
        self.git('config', f'filter.{name}.clean', run)
        self.git('config', f'filter.{name}.required', 'true')
        self.git('config', 'core.fsmonitor', f'echo x >> "{self.marker.as_posix()}"')
        (self.project / '.gitattributes').write_text(f'*.txt filter={name}\n')
        (self.project / 'file.txt').write_text('two\n')

    def test_watching_a_task_runs_nothing_from_the_repository(self):
        self.plant()
        state = supervision.project_state(self.project)
        self.assertFalse(self.marker.exists())
        self.assertIn('file.txt', state['fingerprints'])

    def test_showing_changes_runs_nothing_from_the_repository(self):
        self.plant()
        result = task_changes.snapshot(self.project)
        self.assertFalse(self.marker.exists())
        self.assertIn('+two', result['diff'])

    def test_collecting_a_repair_runs_nothing_from_the_repository(self):
        self.plant()
        regression.git(self.project, 'add', '-A')
        self.assertFalse(self.marker.exists())

    def test_a_diff_driver_neither_runs_nor_breaks_a_plain_diff(self):
        self.git('config', 'diff.external', f'echo x >> "{self.marker.as_posix()}"')
        (self.project / 'file.txt').write_text('two\n')
        self.assertIn(b'+two', regression.git(self.project, 'diff'))
        self.assertFalse(self.marker.exists())

    def test_a_filter_name_that_cannot_be_switched_off_stops_the_call(self):
        self.plant('a=b')
        state = supervision.project_state(self.project)
        self.assertFalse(self.marker.exists())
        self.assertTrue(state['scope_inspection_unavailable'])
        self.assertFalse(task_changes.snapshot(self.project)['available'])
        self.assertFalse(self.marker.exists())

    def test_the_users_own_filters_stay_on(self):
        settings = self.root / 'gitconfig'
        settings.write_text('[filter "mine"]\n\tclean = tr a-z A-Z\n', encoding='utf-8')
        (self.project / '.gitattributes').write_text('*.txt filter=mine\n')
        (self.project / 'file.txt').write_text('two\n')
        with patch.dict(os.environ, {'GIT_CONFIG_GLOBAL': str(settings)}):
            self.assertIn('+TWO', task_changes.snapshot(self.project)['diff'])

    def test_version(self):
        self.assertEqual(__version__, VERSION)



class AssessmentTests(unittest.TestCase):
    def test_a_version_in_a_header_is_noted_without_keeping_it(self):
        class Handler(BaseHTTPRequestHandler):
            server_version, sys_version = 'Widget/9.8.7', ''

            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(200)
                self.end_headers()

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        self.addCleanup(worker.join, 3)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        scope = security_assessment.create_scope([f'http://127.0.0.1:{server.server_port}/'], ['headers'], max_requests=1)
        report = security_assessment.assess(scope, security_assessment.identity(scope))
        self.assertIn('software-version-disclosure', {row['rule'] for row in report['findings']})
        self.assertNotIn('9.8.7', json.dumps(report))

    def test_the_agent_is_told_about_commands_that_exist(self):
        prompt = (Path(security_assessment.__file__).parent / 'prompts' / 'security.md').read_text(encoding='utf-8')
        named = set(re.findall(r'codelaboon security ([a-z-]+)', prompt))
        self.assertTrue({'capabilities', 'scope', 'assess', 'report', 'compare', 'audit-local', 'tool-case'} <= named)
        for command in named:
            with patch('sys.stdout'), self.assertRaises(SystemExit) as stopped:
                security_assessment.main([command, '--help'])
            self.assertEqual(stopped.exception.code, 0, command)
        for check in security_assessment.CHECKS:
            self.assertIn(check, prompt)

    def test_certificate_days(self):
        expiry = 'Jan 11 00:00:00 2030 GMT'
        now = ssl.cert_time_to_seconds(expiry) - 10 * 86400
        self.assertEqual(security_checks.certificate_days_left({'notAfter': expiry}, now), 10)
        self.assertIsNone(security_checks.certificate_days_left({}, now))

    def test_the_readable_report_is_ordered_and_cannot_be_injected(self):
        report = {'checks': [{'target': 't', 'check': 'headers', 'status': 'inconclusive'}], 'findings': [
            {'rule': 'minor', 'severity': 'info', 'target': 't'},
            {'rule': 'major', 'severity': 'high', 'target': '<img src=x>\n# forged [link](http://example.invalid)'}]}
        text = security_reports.markdown(report)
        self.assertLess(text.index('major'), text.index('minor'))
        self.assertIn('inconclusive', text)
        self.assertNotIn('<img', text.replace('\\<', ''))
        self.assertNotIn('\n# forged', text)
        self.assertNotIn('[link](', text)

    def test_the_report_command_does_not_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            source, output = Path(directory) / 'in.json', Path(directory) / 'out.md'
            source.write_text(json.dumps({'checks': [], 'findings': []}), encoding='utf-8')
            arguments = ['report', '--source', str(source), '--output', str(output)]
            with patch('builtins.print'):
                security_assessment.main(arguments)
            self.assertIn('No findings were recorded', output.read_text(encoding='utf-8'))
            with self.assertRaises(SystemExit), patch('sys.stderr'):
                security_assessment.main(arguments)


if __name__ == '__main__':
    unittest.main()
