import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import __version__, security_assessment, security_reports
from tests.release_version import VERSION


def report(**finding):
    return security_reports.markdown({'checks': [], 'findings': [{'severity': 'low', **finding}]})


class ReportTests(unittest.TestCase):
    def test_ordinary_text_is_left_readable(self):
        text = report(rule='missing-x-content-type-options', target='http://h/a_b?x=1&y=2',
                      status='analyst_reported', description='Observed 1 cookie(s) with content-type.')
        for expected in ('missing-x-content-type-options', 'http://h/a_b?x=1&y=2', 'analyst_reported',
                         'Observed 1 cookie(s) with content-type.'):
            self.assertIn(expected, text)

    def test_text_that_would_change_the_rendering_is_still_escaped(self):
        for value, escaped in (('[a](b)', r'\[a\](b)'), ('<img>', r'\<img\>'), ('**b**', r'\*\*b\*\*'),
                               ('_e_', r'\_e\_'), ('`c`', r'\`c\`'), ('&lt;', r'\&lt;'), ('# h', r'\# h'),
                               ('- item', r'\- item'), ('1. item', r'1\. item'), ('a\\', 'a\\\\')):
            with self.subTest(value=value):
                self.assertIn('- Observation: ' + escaped + '\n', report(description=value))


class RetestTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.notes = Path(directory.name) / 'notes.json'
        security_reports.add_finding(self.notes, {'title': 'Env readable', 'severity': 'high', 'component': '/.env',
                                                  'observed': 'returned', 'reproduction': 'curl', 'fix': 'deny'})

    def retest(self, number='1', outcome='not_reproduced'):
        with patch('builtins.print'):
            security_assessment.main(['retest', '--notes', str(self.notes), '--finding', number,
                                      '--outcome', outcome, '--observed', '404 password=hunter2hunter2'])

    def test_a_retest_appears_in_the_report_without_secrets(self):
        self.retest()
        notes = security_reports.read_notes(self.notes)
        text = security_reports.markdown({'checks': [], 'findings': notes['findings']})
        self.assertIn('- Retest: not_reproduced: 404', text)
        self.assertNotIn('hunter2', self.notes.read_text(encoding='utf-8'))

    def test_an_unknown_finding_changes_nothing(self):
        before = self.notes.read_text(encoding='utf-8')
        for number in ('0', '2'):
            with self.assertRaises(SystemExit), patch('sys.stderr'):
                self.retest(number)
        self.assertEqual(self.notes.read_text(encoding='utf-8'), before)

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
