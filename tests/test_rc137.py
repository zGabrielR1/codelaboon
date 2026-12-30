import unittest
from pathlib import Path

from codelaboon import __version__
from tests.release_version import VERSION

SCRIPT = (Path(__file__).resolve().parent.parent
          / 'codelaboon/integrations/chat-browser/cdp-automation.js').read_text(encoding='utf-8')


class GrokWebsite(unittest.TestCase):
    def test_version(self):
        self.assertEqual(__version__, VERSION)

    def test_it_is_registered_apart_from_the_engine(self):
        from codelaboon import free_auto, model_health
        from providers import browser_chat, browser_sites
        site = browser_sites.SITES['grok']
        self.assertEqual((site['provider'], site['domains']), ('grok_browser', ('grok.com',)))
        self.assertIs(browser_chat.PROVIDER_CLASSES['grok'], browser_chat.GrokBrowserProvider)
        self.assertTrue(browser_sites.is_browser_model('grok_browser/web-default'))
        self.assertIn('grok_browser', model_health.FREE_PROVIDERS)
        self.assertIn('grok_browser', Path(free_auto.__file__).read_text(encoding='utf-8'))

    def test_replies_are_the_bubbles_the_user_did_not_write(self):
        block = SCRIPT.split('"grok.com": {')[1].split('"muse.ai": {')[0]
        for part in ('[data-message-bubble]:not([data-testid="user-message"])', '[data-no-copy="true"]',
                     '[data-testid="composer-stop"]', 'anon-paywall-sign-up-card'):
            self.assertIn(part, block)


if __name__ == '__main__':
    unittest.main()
