import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import __version__, mcp_servers
from tests.release_version import VERSION


class JcodeServerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        isolated = patch.dict(os.environ, CODELABOON_CONFIG_DIR=folder.name, PROBE_TOKEN='secret-value')
        isolated.start()
        self.addCleanup(isolated.stop)
        self.path = Path(folder.name) / 'home' / 'mcp.json'
        self.path.parent.mkdir()

    def servers(self):
        return json.loads(self.path.read_text(encoding='utf-8'))['mcpServers']

    def test_servers_are_added_without_the_token_and_removed_again(self):
        self.path.write_text(json.dumps({'mcpServers': {'mine': {'command': 'x'}}}), encoding='utf-8')
        mcp_servers.add('probe', 'https://example.test/mcp', 'PROBE_TOKEN')
        mcp_servers.write_file(self.path, 'coding', False)
        self.assertEqual(self.servers()['probe'], {'url': 'https://example.test/mcp',
                         'headers': {'Authorization': 'Bearer ${PROBE_TOKEN}'}})
        self.assertNotIn('secret-value', self.path.read_text(encoding='utf-8'))
        mcp_servers.remove('probe')
        mcp_servers.write_file(self.path, 'coding', False)
        self.assertEqual(list(self.servers()), ['mine'])

    def test_other_profiles_and_an_empty_list_add_nothing(self):
        mcp_servers.write_file(self.path, 'coding', False)
        self.assertFalse(self.path.exists())
        mcp_servers.add('probe', 'https://example.test/mcp')
        mcp_servers.write_file(self.path, 'security', False)
        self.assertFalse(self.path.exists())

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
