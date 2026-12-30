import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import __version__, autonomy, news
from tests.release_version import VERSION

ROOT = Path(__file__).resolve().parent.parent


def garbled(text):
    """Text that was read with a legacy code page and saved again as UTF-8."""
    for match in re.finditer(r'[\u0080-\uffff]{2,}', text):
        for encoding in ('cp850', 'cp1252'):
            try:
                original = match.group(0).encode(encoding).decode('utf-8')
            except UnicodeError:
                continue
            if len(original) < len(match.group(0)):
                yield match.group(0)
                break


class RestingMissionTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        environment = patch.dict(os.environ, {'CODELABOON_CONFIG_DIR': directory.name,
                                              'CODELABOON_CACHE_DIR': directory.name})
        environment.start()
        self.addCleanup(environment.stop)

    def test_version(self):
        self.assertEqual(__version__, VERSION)

    def test_counting_offers_never_waits_for_a_crawl(self):
        with patch.object(news, 'fetch_all', side_effect=AssertionError('crawled')) as crawl, \
                patch.object(news, 'refresh_async') as refresh:
            self.assertGreater(autonomy.scouted(), 0)  # The curated addresses need no news.
        crawl.assert_not_called()
        refresh.assert_called_once()

    def test_the_resting_note_goes_away_with_the_rest(self):
        task = {'id': 't1', 'prompt': 'Keep improving', 'swarm': {
            'model': 'a/one', 'engine': 'opencode', 'autonomous': True, 'models': ['a/one', 'b/two']}}
        for model in ('a/one', 'b/two'):
            autonomy.penalize(self.root, model, 'rate_limited', now=1e12)
        with patch.object(autonomy, 'scouted', return_value=2), patch('sys.stderr'):
            self.assertGreater(autonomy.prepare(self.root, task)[1], 1e12)
        self.assertIn('2 new free API offer(s)', autonomy.load(self.root, task)['note'])
        with patch.object(autonomy, 'pick', return_value='b/two'):
            chosen, wait = autonomy.prepare(self.root, task)
        self.assertEqual((chosen['swarm']['model'], wait), ('b/two', 0))
        self.assertEqual(autonomy.load(self.root, task)['note'], '')


class TextTests(unittest.TestCase):
    def test_garbled_text_is_recognised(self):
        self.assertEqual(list(garbled('\u2713 Configured'.encode().decode('cp1252'))), ['\u00e2\u0153\u201c'])
        self.assertEqual(list(garbled('Ol\u00e1 \u00b7 \u2713 \u2014 \u505c\u6b62')), [])

    def test_shipped_files_have_none(self):
        found = {}
        for folder in ('codelaboon', 'providers', 'config'):
            for path in (ROOT / folder).rglob('*'):
                if path.suffix in ('.py', '.js', '.html', '.css', '.md') and path.is_file():
                    hits = list(garbled(path.read_text(encoding='utf-8')))
                    if hits:
                        found[path.relative_to(ROOT).as_posix()] = hits[:3]
        self.assertEqual(found, {})


if __name__ == '__main__':
    unittest.main()
