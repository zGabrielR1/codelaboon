import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import __version__, agent_check, agent_cli
from codelaboon import agent_sessions as a
from tests.release_version import VERSION

STAND_IN = """import sys
sys.stdin.read()
if sys.argv[1] == 'bad':
    sys.exit('no such option')
print('OK')
"""


class AgentCheckTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        (self.folder / 'stand_in.py').write_text(STAND_IN, encoding='utf-8')
        patcher = patch.dict(os.environ, {'CODELABOON_CONFIG_DIR': str(self.folder)})
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop('CODELABOON_AGENT_DEPTH', None)
        self.addCleanup(a.stop_all)

        def prepare(name, session, message, model, auto, environment):
            mode = 'bad' if name == 'grok' else 'good'
            return [sys.executable, str(self.folder / 'stand_in.py'), mode], message, environment, None

        for target in (patch.object(agent_cli, 'prepare', prepare),
                       patch.object(agent_cli, 'find', lambda engine: None)):
            target.start()
            self.addCleanup(target.stop)

    def run_check(self, names):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            status = agent_check.report(names, timeout=30)
        return status, output.getvalue()

    def test_each_named_agent_is_asked_and_failures_are_shown(self):
        status, text = self.run_check(['devin', 'grok'])
        self.assertEqual(status, 1)
        self.assertIn('devin: OK', text)
        self.assertIn('grok: FAILED', text)
        self.assertIn('no such option', text)

    def test_listing_sends_nothing(self):
        with patch.object(a, 'send', side_effect=AssertionError('sent')):
            status, text = self.run_check([])
        self.assertEqual(status, 0)
        self.assertRegex(text, r'missing +codex')
        self.assertRegex(text, r'missing +crush \(needs --auto\)')

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
