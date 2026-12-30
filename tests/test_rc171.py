import unittest
from unittest.mock import patch

import codelaboon
from codelaboon import __version__
from codelaboon.web import newer_install
from tests.release_version import VERSION


class RestartNoticeTests(unittest.TestCase):
    def test_nothing_to_say_when_current(self):
        self.assertEqual(newer_install(), '')

    def test_a_server_left_behind_names_the_installed_version(self):
        installed = codelaboon.__version__
        with patch.object(codelaboon, '__version__', '1.0.0rc0'):
            self.assertEqual(newer_install(), installed)

    def test_a_missing_file_is_not_an_update(self):
        with patch.object(codelaboon, '__file__', 'no/such/file.py'):
            self.assertEqual(newer_install(), '')

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
