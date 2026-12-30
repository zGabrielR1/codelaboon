import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import __version__, security_assessment, security_reports
from tests.release_version import VERSION


class CoverageTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def command(self, *arguments):
        with patch('builtins.print') as printed:
            security_assessment.main(list(arguments))
        return json.loads(printed.call_args.args[0])

    def scope(self, *extra):
        # Nothing listens on port 1, so every probe is inconclusive.
        return self.command('scope', '--target', 'http://127.0.0.1:1/', '--output', str(self.root / 'scope.json'),
                            '--timeout', '1', *extra)

    def test_a_scope_says_when_its_budget_cannot_cover_it(self):
        summary = self.scope('--check', 'headers', '--check', 'cors', '--check', 'tls', '--max-requests', '1')
        self.assertEqual(summary['requests_needed'], 2)  # TLS does not apply to an http target.
        self.assertIn('--max-requests', summary['warning'])

    def test_a_scope_with_room_has_no_warning(self):
        self.assertNotIn('warning', self.scope('--check', 'headers'))

    def test_an_assessment_that_tested_nothing_does_not_look_clean(self):
        summary = self.scope('--check', 'headers', '--check', 'cors', '--max-requests', '1')
        result = self.root / 'result.json'
        outcome = self.command('assess', '--scope', str(self.root / 'scope.json'), '--approve', summary['scope_id'],
                               '--output', str(result))
        self.assertEqual(outcome['findings'], 0)
        self.assertEqual(outcome['completed'], 0)
        self.assertEqual(outcome['not_tested'], {'inconclusive': 1, 'budget_exhausted': 1})
        text = security_reports.markdown(json.loads(result.read_text(encoding='utf-8')))
        self.assertLess(text.index('2 check(s) were not completed'), text.index('## Findings'))

    def test_a_complete_result_has_no_coverage_warning(self):
        text = security_reports.markdown({'findings': [], 'checks': [
            {'target': 't', 'check': 'headers', 'status': 'completed'},
            {'target': 't', 'check': 'tls', 'status': 'not_applicable'}, {'file': 'f', 'sample_bytes': 1}]})
        self.assertNotIn('not completed', text)

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
