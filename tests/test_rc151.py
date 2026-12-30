import unittest
from pathlib import Path

from codelaboon import __version__, native_tui
from tests.release_version import VERSION


def adapt(arguments, version=(2, 6, 7)):
    return native_tui._opencode_binary_args(version, arguments, Path('project'))


class OpenCodeSubcommandTests(unittest.TestCase):
    def test_subcommands_are_not_taken_as_a_folder(self):
        for arguments in (['mcp', 'list'], ['models'], ['debug', 'config'], ['auth', 'login'], ['stats']):
            with self.subTest(arguments=arguments):
                self.assertEqual(adapt(arguments), ['--standalone', *arguments])

    def test_the_private_server_flag_is_left_off_where_opencode_rejects_it(self):
        for arguments in (['mcp'], ['mcp', 'add', 'x'], ['mcp', '--help'], ['debug', 'paths'],
                          ['plugin', 'remove', 'x'], ['service', 'status'], ['serve'], ['upgrade']):
            with self.subTest(arguments=arguments):
                self.assertEqual(adapt(arguments), arguments)

    def test_opencode_1_gets_its_arguments_unchanged(self):
        for arguments in (['mcp', 'list'], ['agent', 'list'], ['run', '--model', 'codelaboon/free', 'hi']):
            with self.subTest(arguments=arguments):
                self.assertEqual(adapt(arguments, (1, 2, 27)), arguments)

    def test_a_session_still_opens_the_project(self):
        self.assertEqual(adapt(['--continue']), ['--standalone', 'project', '--continue'])

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
