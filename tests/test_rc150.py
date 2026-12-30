import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import __version__, mcp_servers
from tests.release_version import VERSION

TOKEN = 'token-value-for-tests'


class McpServerTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        environment = patch.dict(os.environ, {'CODELABOON_CONFIG_DIR': directory.name, 'TREG_TOKEN': TOKEN})
        environment.start()
        self.addCleanup(environment.stop)

    def command(self, *arguments):
        with patch('builtins.print'):
            return mcp_servers.main(list(arguments))

    def add(self):
        self.command('add', 'treg', 'https://treg.to/mcp/', '--token-env', 'TREG_TOKEN')

    def test_only_the_variable_name_is_stored(self):
        self.add()
        stored = (self.root / 'mcp.json').read_text(encoding='utf-8')
        self.assertNotIn(TOKEN, stored)
        self.assertEqual(json.loads(stored)['servers']['treg'],
                         {'url': 'https://treg.to/mcp/', 'token_env': 'TREG_TOKEN'})

    def test_each_engine_gets_its_own_form(self):
        self.add()
        config = {}
        mcp_servers.configure_opencode(config, 'coding', False)
        self.assertEqual(config['mcp']['treg']['headers'], {'Authorization': 'Bearer ' + TOKEN})
        claude = mcp_servers.claude_servers('coding', False)
        self.assertEqual(claude['treg']['headers'], {'Authorization': 'Bearer ${TREG_TOKEN}'})
        codex = mcp_servers.codex_settings('coding', False)
        self.assertEqual(codex, {'mcp_servers.treg.url': 'https://treg.to/mcp/',
                                 'mcp_servers.treg.bearer_token_env_var': 'TREG_TOKEN'})
        # Claude Code and Codex take these on their command line.
        self.assertNotIn(TOKEN, json.dumps([claude, codex]))

    def test_other_profiles_and_local_only_runs_get_nothing(self):
        self.add()
        for profile, local_only in (('security', False), ('local', True), ('coding', True)):
            self.assertEqual(mcp_servers.active(profile, local_only), {})

    def test_a_server_without_its_token_is_skipped(self):
        self.add()
        os.environ.pop('TREG_TOKEN')
        with patch('sys.stderr'):
            self.assertEqual(mcp_servers.active('coding', False), {})

    def test_a_damaged_file_does_not_stop_a_launch(self):
        (self.root / 'mcp.json').write_text('{', encoding='utf-8')
        with patch('sys.stderr'):
            self.assertEqual(mcp_servers.active('coding', False), {})

    def test_unsafe_entries_are_refused(self):
        for arguments in (('x', 'http://example.com/'), ('x', 'https://u:p@example.com/'),
                          ('x', 'https://example.com/?key=1'), ('X y', 'https://example.com/'),
                          ('codelaboon-desktop', 'https://example.com/'),
                          ('x', 'https://example.com/', '--token-env', 'aaa.bbb')):
            with self.subTest(arguments=arguments), self.assertRaises(SystemExit), patch('sys.stderr') as error:
                self.command('add', *arguments)
            self.assertNotIn('aaa.bbb', str(error.method_calls))
        self.assertFalse((self.root / 'mcp.json').exists())

    def test_remove(self):
        self.add()
        self.command('remove', 'treg')
        self.assertEqual(mcp_servers.load(), {})

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
