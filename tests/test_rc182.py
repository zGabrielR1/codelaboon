import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import agent_mcp, mcp_servers


class HermesServerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        isolated = patch.dict(os.environ, CODELABOON_CONFIG_DIR=folder.name, PROBE_TOKEN='secret-value')
        isolated.start()
        self.addCleanup(isolated.stop)
        self.path = Path(folder.name) / 'config.yaml'
        mcp_servers.add('probe', 'https://example.test/mcp', 'PROBE_TOKEN')

    def write(self, profile='coding'):
        agent_mcp.write_hermes_yaml(self.path, profile, False)
        return self.path.read_text(encoding='utf-8')

    def test_the_server_is_added_once_without_the_token(self):
        self.write()
        text = self.write()
        self.assertEqual(text.count('mcp_servers:'), 1)
        self.assertEqual(text.count('"probe":'), 1)
        self.assertIn('Authorization: "Bearer ${PROBE_TOKEN}"', text)
        self.assertNotIn('secret-value', text)

    def test_a_removed_server_is_taken_out(self):
        self.write()
        mcp_servers.remove('probe')
        self.assertNotIn('example.test', self.write())

    def test_existing_servers_are_left_alone(self):
        self.path.write_text('mcp_servers:\n  mine:\n    url: x\n', encoding='utf-8')
        self.assertNotIn('example.test', self.write())


if __name__ == '__main__':
    unittest.main()
