import json
import unittest

from codelaboon import __version__
from codelaboon.agent_sessions import OverflowRecovery
from tests.release_version import VERSION

REFUSAL = {'kind': 'error', 'text': "This model's maximum context length is exceeded."}


def text(value):
    return {'kind': 'text', 'text': value}


def run(*events):
    recovery = OverflowRecovery(lambda line: ('s', [json.loads(line)]))
    shown = [event for row in events for event in recovery.parse(json.dumps(row))[1]]
    later, status = recovery.settle(1)
    return shown + later, status


class KiloOverflowTests(unittest.TestCase):
    def test_an_answer_after_compaction_succeeds(self):
        self.assertEqual(run(REFUSAL, text('summary'), text('answer')), ([text('answer')], 0))

    def test_without_an_answer_the_error_stays(self):
        self.assertEqual(run(REFUSAL), ([REFUSAL], 1))
        self.assertEqual(run(REFUSAL, text('summary')), ([text('summary'), REFUSAL], 1))

    def test_other_runs_are_untouched(self):
        other = {'kind': 'error', 'text': 'invalid key'}
        self.assertEqual(run(text('a'), other), ([text('a'), other], 1))

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
