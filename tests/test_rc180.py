import os
import shlex
import tempfile
import unittest
from unittest.mock import patch

from codelaboon import __version__, mcp_servers
from codelaboon.crush_engine import configuration
from tests.release_version import VERSION

ROWS = [{'id': 'mock/m', 'name': 'm', 'api': 'chat'}]


class CrushServerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        isolated = patch.dict(os.environ, CODELABOON_CONFIG_DIR=folder.name, PROBE_TOKEN='secret-value')
        isolated.start()
        self.addCleanup(isolated.stop)
        mcp_servers.add('probe', 'https://example.test/mcp', 'PROBE_TOKEN')

    def test_the_server_is_added_without_the_token(self):
        text = configuration(ROWS, 'mock/m')
        line = next(row for row in text.splitlines() if row.startswith('mcp add probe '))
        self.assertEqual(shlex.split(line), ['mcp', 'add', 'probe', '--type', 'http', '--url',
                         'https://example.test/mcp', '--header', 'Authorization', 'Bearer $PROBE_TOKEN'])
        self.assertNotIn('secret-value', text)

    def test_the_security_profile_gets_none(self):
        self.assertNotIn('mcp add probe', configuration(ROWS, 'mock/m', 'security'))

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
