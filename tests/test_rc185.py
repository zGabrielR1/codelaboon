import os
import sqlite3
import tempfile
import unittest
from contextlib import closing, redirect_stderr
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from codelaboon import agent_cli
from codelaboon.crush_engine import SESSION_NOTE, run_and_note


class CrushSessionTests(unittest.TestCase):
    def note(self, new, arguments=('run', 'hi')):
        with tempfile.TemporaryDirectory() as folder:
            with closing(sqlite3.connect(Path(folder) / 'crush.db')) as database:
                database.execute('create table sessions (id text, parent_session_id text)')
                database.commit()

            def run():
                with closing(sqlite3.connect(Path(folder) / 'crush.db')) as database:
                    database.executemany('insert into sessions values (?, ?)', new)
                    database.commit()
                return 0

            errors = StringIO()
            with patch.dict(os.environ, CODELABOON_HEADLESS_TASK='1'), redirect_stderr(errors):
                self.assertEqual(run_and_note(run, folder, list(arguments)), 0)
            return errors.getvalue().strip()

    def test_the_new_session_is_reported(self):
        self.assertEqual(self.note([('abc', None), ('title', 'abc')]), SESSION_NOTE + 'abc')

    def test_nothing_is_claimed_when_two_appear(self):
        self.assertEqual(self.note([('a', None), ('b', None)]), '')

    def test_a_session_is_passed_back_to_crush(self):
        args, _ = agent_cli._arguments('crush', True, 'abc', 'hi', '', True, None)
        self.assertEqual(args, ['run', '--quiet', '--session', 'abc', 'hi'])

    def test_your_own_crush_cannot_be_continued(self):
        with self.assertRaisesRegex(ValueError, 'cannot continue'):
            agent_cli.prepare('crush', 'abc', 'hi', '', True, {})


if __name__ == '__main__':
    unittest.main()
