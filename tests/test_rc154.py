import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest.mock import patch

from codelaboon import __version__, mcp_servers
from codelaboon.web import create_server
from tests.release_version import VERSION

ROOT = Path(__file__).resolve().parent.parent / 'codelaboon' / 'static'


class ConnectionsPageTests(unittest.TestCase):
    def test_every_jump_link_has_a_section(self):
        page = (ROOT / 'connections.html').read_text(encoding='utf-8')
        nav = page[page.index('class="jump-links"'):page.index('</nav>', page.index('class="jump-links"'))]
        targets = [part.split('"')[0] for part in nav.split('href="#')[1:]]
        self.assertEqual(len(targets), 6)
        for target in targets:
            self.assertIn(f'id="{target}"', page)

    def test_the_dialog_checkboxes_sit_beside_their_text(self):
        page = (ROOT / 'connections.html').read_text(encoding='utf-8')
        for name in ('compatible-free', 'compatible-keyless'):
            self.assertIn(f'<label class="check-label"><input id="{name}"', page)

    def test_version(self):
        self.assertEqual(__version__, VERSION)


class McpApiTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        environment = patch.dict(os.environ, {'CODELABOON_CONFIG_DIR': directory.name})
        environment.start()
        self.addCleanup(environment.stop)
        self.server = create_server(0)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.base = f'http://127.0.0.1:{self.server.server_address[1]}'
        self.token = self.call('/api/session')['token']

    def call(self, path, body=None, token=None):
        headers = {'Cookie': self.server.session_cookie(), 'Content-Type': 'application/json'}
        if body is not None:
            headers['X-Codelaboon-Token'] = token or self.token
        request = urllib.request.Request(self.base + path, json.dumps(body).encode() if body is not None else None, headers)
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read())

    def test_add_and_remove(self):
        added = self.call('/api/mcp', {'name': 'treg', 'url': 'https://treg.to/mcp/', 'token_env': 'TREG_TOKEN'})
        self.assertEqual(added['mcp'], [{'name': 'treg', 'url': 'https://treg.to/mcp/',
                                         'token_env': 'TREG_TOKEN', 'token_set': False}])
        self.assertEqual(self.call('/api/mcp/remove', {'name': 'treg'})['mcp'], [])

    def test_bad_requests_change_nothing(self):
        for body, token, status in (({'name': 'x', 'url': 'http://example.com/'}, None, 400),
                                    ({'name': 'x', 'url': 'https://example.com/'}, 'wrong', 403)):
            try:
                self.call('/api/mcp', body, token)
                self.fail('The request was accepted')
            except urllib.error.HTTPError as error:
                self.assertEqual(error.code, status)
                error.close()
            except ConnectionError:
                # A refused token is answered without reading the body; Windows can report a reset.
                self.assertEqual(status, 403)
        self.assertEqual(mcp_servers.load(), {})


if __name__ == '__main__':
    unittest.main()
