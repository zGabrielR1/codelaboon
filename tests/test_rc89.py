"""RC89: browser chat falls back to extension only when headless engine unavailable."""
import unittest
from unittest import mock

from codelaboon import __version__
from tests.release_version import VERSION


class BrowserFallbackTests(unittest.TestCase):
    def test_bridge_chat_does_not_fallback_on_headless_chat_error(self):
        from providers import browser_chat, browser_headless

        with mock.patch.object(browser_headless, 'chat', side_effect=browser_headless.BrowserChatError('timeout')):
            with mock.patch.object(browser_chat, 'extension_chat') as ext:
                with self.assertRaises(browser_headless.BrowserChatError):
                    browser_chat.bridge_chat('hi', site='deepseek')
        ext.assert_not_called()

    def test_bridge_chat_falls_back_on_unavailable(self):
        from providers import browser_chat, browser_headless

        with mock.patch.object(browser_headless, 'chat', side_effect=browser_headless.BrowserUnavailableError('no browser')):
            with mock.patch.object(browser_chat, 'extension_chat', return_value='ok') as ext:
                out = browser_chat.bridge_chat('hi', site='deepseek')
        self.assertEqual(out, 'ok')
        ext.assert_called_once()


class VersionTests(unittest.TestCase):
    def test_version(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        self.assertEqual(__version__, VERSION)
        self.assertTrue((root / 'RELEASE-RC90.md').is_file())


if __name__ == '__main__':
    unittest.main()
