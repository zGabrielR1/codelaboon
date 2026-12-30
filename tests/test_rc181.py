import contextlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from codelaboon import __version__, mcp_servers
from tests.release_version import VERSION


class OmpAndGrokTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        isolated = patch.dict(os.environ, CODELABOON_CONFIG_DIR=folder.name, PROBE_TOKEN='secret-value')
        isolated.start()
        self.addCleanup(isolated.stop)
        self.folder = Path(folder.name)
        mcp_servers.add('probe', 'https://example.test/mcp', 'PROBE_TOKEN')

    def test_omp_gets_a_typed_server_without_the_token(self):
        path = self.folder / 'omp-home' / 'mcp.json'
        path.parent.mkdir()
        mcp_servers.write_file(path, 'coding', False, typed=True)
        self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['mcpServers']['probe'],
                         {'type': 'http', 'url': 'https://example.test/mcp',
                          'headers': {'Authorization': 'Bearer ${PROBE_TOKEN}'}})

    def test_grok_is_given_the_variable_name(self):
        text = mcp_servers.grok_toml('coding', False)
        self.assertIn('[mcp_servers.probe]\nurl = "https://example.test/mcp"\n'
                      'bearer_token_env_var = "PROBE_TOKEN"', text)
        self.assertNotIn('secret-value', text)
        self.assertEqual(mcp_servers.grok_toml('security', False), '')

    def test_the_omp_launch_writes_them(self):
        from codelaboon import native_tui
        gateway = MagicMock(token='t')
        gateway.models.return_value = [{'id': 'mock/m', 'name': 'm', 'api': 'chat'}]
        started = []
        with patch.dict(os.environ, CODELABOON_NATIVE_DIR=str(self.folder)), \
                patch.object(native_tui, '_binary_resolution', return_value=('omp', 'managed')), \
                patch.object(native_tui, '_omp_overlay', return_value=self.folder / 'models.json'), \
                patch('codelaboon.native_themes.install'), \
                patch('codelaboon.skills.ensure_engine_skill'), \
                patch('codelaboon.native_gateway.serve',
                      return_value=contextlib.nullcontext((gateway, 'http://127.0.0.1:1/v1'))), \
                patch('codelaboon.cli.CodelaboonCLI'), \
                patch('subprocess.call', side_effect=lambda *a, **k: started.append(a) or 0):
            self.assertEqual(native_tui.launch('omp', ['run']), 0)
        servers = json.loads((self.folder / 'omp' / 'mcp.json').read_text(encoding='utf-8'))['mcpServers']
        self.assertIn('probe', servers)
        self.assertTrue(started)

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
