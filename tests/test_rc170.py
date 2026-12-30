import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import __version__, agent_cli, jcode_engine
from tests.release_version import VERSION


class JcodeSessionTests(unittest.TestCase):
    def test_a_session_is_continued(self):
        args, stdin = agent_cli._arguments('jcode', True, 'session_a_1', 'hello', '', False, None)
        self.assertEqual(args, ['--resume', 'session_a_1', 'run', '--json', 'hello'])
        self.assertEqual(stdin, '')
        self.assertEqual(agent_cli._arguments('jcode', True, '', 'hello', '', False, None)[0],
                         ['run', '--json', 'hello'])
        self.assertIn('jcode', agent_cli.RESUMES)

    def test_the_reply_and_session_are_read(self):
        output = 'note\n{\n "session_id": "session_a_1",\n "text": "done {ok}"\n}\n'
        self.assertEqual(agent_cli.parse_jcode(output), ('session_a_1', 'done {ok}'))
        self.assertEqual(agent_cli.parse_jcode('Error: nothing'), ('', ''))

    def test_the_folder_holding_a_session_is_found(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder) / 'jcode/runs/abc'
            (home / 'sessions').mkdir(parents=True)
            (home / 'sessions/session_a_1.json').write_text('{}')
            with patch.object(jcode_engine, 'data_dir', return_value=Path(folder)):
                self.assertEqual(jcode_engine.session_home('session_a_1'), home)
                self.assertIsNone(jcode_engine.session_home('session_b'))
                self.assertIsNone(jcode_engine.session_home('../*'))

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
