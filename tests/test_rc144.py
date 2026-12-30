import os
import stat
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import requests

from codelaboon import __version__, web
from tests.release_version import VERSION


class WorkspaceAccessTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = directory.name
        environment = patch.dict(os.environ, {'CODELABOON_CONFIG_DIR': directory.name, 'CODELABOON_CACHE_DIR': directory.name})
        environment.start()
        self.addCleanup(environment.stop)
        self.server = web.create_server(0, Mock(providers={}))
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = f'http://127.0.0.1:{self.server.server_port}'

    def get(self, path, **options):
        return requests.get(self.url + path, timeout=5, allow_redirects=False, **options)

    def test_the_token_is_not_given_to_whoever_connects(self):
        for headers in ({}, {'Cookie': f'codelaboon_{self.server.server_port}=guess'}, {'Cookie': 'codelaboon_1=\xff'}):
            response = self.get('/api/session', headers=headers)
            self.assertEqual(response.status_code, 403)
            self.assertNotIn('token', response.json())

    def test_the_printed_link_lets_a_browser_in(self):
        with requests.Session() as browser:
            response = browser.get(f'{self.url}/tasks?task=a&key={self.server.access_key}', timeout=5, allow_redirects=False)
            self.assertEqual(response.status_code, 303)
            self.assertEqual(response.headers['Location'], '/tasks?task=a')
            self.assertIn('HttpOnly; SameSite=Strict', response.headers['Set-Cookie'])
            self.assertIn('token', browser.get(self.url + '/api/session', timeout=5).json())

    def test_a_wrong_key_gives_no_cookie(self):
        for key in ('wrong', '%C3%BF'):
            response = self.get('/?key=' + key)
            self.assertNotEqual(response.status_code, 303)
            self.assertNotIn('Set-Cookie', response.headers)

    def test_the_key_opened_in_the_browser_works_once(self):
        self.server.one_time_keys.add('o' * 43)
        self.assertEqual(self.get('/?key=' + 'o' * 43).status_code, 303)
        self.assertNotIn('Set-Cookie', self.get('/?key=' + 'o' * 43).headers)

    def test_the_link_cannot_send_the_browser_elsewhere(self):
        response = self.get('//example.invalid/?key=' + self.server.access_key)
        self.assertTrue(response.headers['Location'].startswith('/example.invalid'))

    def test_the_browser_is_not_opened_with_the_lasting_key(self):
        server = Mock(server_port=8765, one_time_keys=set())
        server.serve_forever.side_effect = KeyboardInterrupt
        with patch.object(web, 'create_server', return_value=server), patch.object(web.webbrowser, 'open') as opened:
            web.serve(8765, start_path='/tasks?task=a')
        link = opened.call_args.args[0]
        self.assertNotIn(server.access_key, link)
        self.assertIn(link.rsplit('key=', 1)[1], server.one_time_keys)

    def test_the_saved_key_is_kept_and_private(self):
        first = web.saved_access_key()
        self.assertEqual(web.saved_access_key(), first)
        self.assertGreaterEqual(len(first), 32)
        if os.name != 'nt':
            self.assertEqual(stat.S_IMODE(os.stat(os.path.join(self.directory, 'web-key')).st_mode), 0o600)

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
