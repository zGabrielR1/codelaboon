import unittest
from pathlib import Path

from codelaboon import __version__

ROOT = Path(__file__).resolve().parent.parent / 'codelaboon'


class EndpointSettingsLinkTests(unittest.TestCase):
    def test_the_chat_page_links_to_an_endpoints_settings(self):
        app = (ROOT / 'static' / 'app.js').read_text(encoding='utf-8')
        connections = (ROOT / 'static' / 'connections.js').read_text(encoding='utf-8')
        server = (ROOT / 'web.py').read_text(encoding='utf-8')
        self.assertIn('"endpoint": getattr(p, "compatible_endpoint", False) is True', server)
        self.assertIn("'/connections#compatible-'+provider", app)
        self.assertIn("location.hash==='#compatible-'+endpoint.id", connections)

    def test_version(self):
        self.assertEqual(__version__, '1.0.0rc154')


if __name__ == '__main__':
    unittest.main()
