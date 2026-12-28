import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from codelaboon import __version__
from providers import browser_headless as bh


class Browser:
    opened = []

    def __init__(self, site, start_url=None, visible=False, tucked=False):
        self.headless, self.tucked, self.engine, self.client = not visible, tucked, 'chromium', Mock()
        Browser.opened.append((visible, tucked))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


def hidden_is_checked(browser):
    if browser.headless:
        raise bh.BrowserCheckError('check')
    return 'answered'


class WindowOnDemandTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        for patcher in (patch.dict(os.environ, {'CODELABOON_CONFIG_DIR': directory.name, 'DISPLAY': ':0'}),
                        patch.object(bh, 'HeadlessBrowser', Browser), patch('sys.stderr')):
            patcher.start()
            self.addCleanup(patcher.stop)
        os.environ.pop('CODELABOON_BROWSER_HEADLESS', None)
        os.environ.pop('CODELABOON_BROWSER_CDP_URL', None)
        Browser.opened = []

    def test_a_check_opens_a_window_and_the_site_is_remembered_minimized(self):
        self.assertEqual(bh._with_browser('deepseek', 'u', hidden_is_checked), 'answered')
        self.assertEqual(bh._with_browser('deepseek', 'u', hidden_is_checked), 'answered')
        self.assertEqual(Browser.opened, [(False, False), (True, False), (True, True)])

    def test_asking_for_no_window_is_respected(self):
        os.environ['CODELABOON_BROWSER_HEADLESS'] = '1'
        with self.assertRaises(bh.BrowserCheckError):
            bh._with_browser('deepseek', 'u', hidden_is_checked)
        self.assertEqual(Browser.opened, [(False, False)])

    def test_other_failures_are_not_retried(self):
        with self.assertRaises(bh.BrowserChatError):
            bh._with_browser('deepseek', 'u', Mock(side_effect=bh.BrowserChatError('sent already')))
        self.assertEqual(Browser.opened, [(False, False)])

    def test_our_window_is_minimized_and_restored(self):
        browser, session = Mock(engine='chromium'), Mock(target_id='t')
        browser.client.call.return_value = {'windowId': 7}
        bh._set_window(browser, session, 'minimized')
        browser.client.call.assert_called_with('Browser.setWindowBounds',
                                               {'windowId': 7, 'bounds': {'windowState': 'minimized'}})
        for other in (Mock(engine='firefox'), Mock(engine='external-cdp')):
            bh._set_window(other, session, 'minimized')
            other.client.call.assert_not_called()

    def test_version(self):
        self.assertEqual(__version__, '1.0.0rc156')


if __name__ == '__main__':
    unittest.main()
