import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from providers import browser_headless as headless, browser_process, browser_sessions


class SignInWindowTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        for change in (patch.dict(os.environ, {'CODELABOON_CONFIG_DIR': directory.name, 'CODELABOON_CACHE_DIR': directory.name}),
                       patch.object(headless.HeadlessBrowser, '_find_browser', return_value=('chromium', Path('chrome'))),
                       patch('builtins.print')):
            change.start()
            self.addCleanup(change.stop)

    def login(self):
        headless.login('kimi', label='Kimi', start_url='https://example.invalid', interactive=False)

    def signed_in(self):
        return headless._login_marker('kimi', 'chromium').is_file()

    def test_a_window_already_open_is_not_a_sign_in(self):
        with patch.object(browser_process, 'locked', return_value=True), \
                patch.object(browser_process, 'clear', return_value=0), patch('subprocess.Popen') as launch, \
                self.assertRaisesRegex(headless.BrowserChatError, 'already open'):
            self.login()
        launch.assert_not_called()
        self.assertFalse(self.signed_in())

    def test_a_window_that_closes_at_once_is_not_a_sign_in(self):
        with patch.object(browser_process, 'locked', return_value=False), \
                patch('subprocess.Popen', return_value=Mock(**{'poll.return_value': 0})), \
                self.assertRaisesRegex(headless.BrowserChatError, 'no sign-in was saved'):
            self.login()
        self.assertFalse(self.signed_in())

    def test_a_leftover_hidden_browser_is_cleared_first(self):
        steps = []
        window = Mock(**{'poll.return_value': None})
        with patch.object(browser_process, 'locked', return_value=True), \
                patch.object(browser_process, 'clear', lambda profile: steps.append('clear') or 1), \
                patch.object(headless, 'LOGIN_WINDOW_SECONDS', 0.0), \
                patch('subprocess.Popen', side_effect=lambda command: steps.append('window') or window):
            self.login()
        self.assertEqual(steps, ['clear', 'window'])
        self.assertTrue(self.signed_in())

    def test_a_request_using_the_site_is_not_interrupted(self):
        busy = patch.object(browser_sessions, 'file_lock', side_effect=ValueError('Another request is still using it.'))
        with busy, patch.object(browser_process, 'clear') as clear, patch('subprocess.Popen') as launch, \
                self.assertRaisesRegex(ValueError, 'Another request'):
            self.login()
        clear.assert_not_called()
        launch.assert_not_called()


if __name__ == '__main__':
    unittest.main()
