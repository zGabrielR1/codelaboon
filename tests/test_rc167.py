import json
import shutil
import subprocess
import unittest
from pathlib import Path
from types import SimpleNamespace

from codelaboon import __version__
from codelaboon.claude_engine import context_tokens
from codelaboon.context_window import known, sizes, window
from codelaboon.crush_engine import configuration
from codelaboon.grok_engine import settings
from codelaboon.native_tui import omp_config, opencode_config
from tests.release_version import VERSION

STATIC = Path(__file__).resolve().parent.parent / 'codelaboon' / 'static'
PROVIDER = SimpleNamespace(catalog_rows=[
    {'id': 'a', 'context_length': 200000}, {'id': 'b', 'max_model_len': 8192},
    {'id': 'c'}, {'id': 'd', 'context_window': 'large'}, {'id': 'e', 'context_window': 0}])


def rows():
    return [{'id': 'p/a', 'name': 'a', 'api': 'chat', **known(PROVIDER, 'a')},
            {'id': 'p/c', 'name': 'c', 'api': 'chat', **known(PROVIDER, 'c')}]


class ContextWindowTests(unittest.TestCase):
    def test_sizes_are_read_from_the_model_list(self):
        self.assertEqual(sizes(PROVIDER), {'a': 200000, 'b': 8192})
        self.assertEqual(sizes(object()), {})
        self.assertEqual(window({'id': 'p/c'}), 32768)
        self.assertEqual(window({'id': 'local/c'}), 8192)

    def test_engines_are_given_the_real_size(self):
        models = opencode_config(rows(), 'http://x', 't')['provider']['codelaboon']['models']
        self.assertEqual([models[m]['limit']['context'] for m in ('p/a', 'p/c')], [200000, 32768])
        omp = omp_config(rows(), 'http://x')['providers']['codelaboon']['models']
        self.assertEqual([m['contextWindow'] for m in omp], [200000, 32768])
        self.assertIn('--context-window 200000', configuration(rows(), 'p/a'))
        grok = settings(rows(), 'p/a', 'http://x')
        self.assertIn('context_window = 200000', grok)
        self.assertIn('context_window = 128000', grok)
        self.assertEqual(context_tokens('p/a', 200000), 200000)
        self.assertEqual(context_tokens('p/b', 8192), 32000)
        self.assertEqual(context_tokens('p/c'), 128000)

    @unittest.skipUnless(shutil.which('node'), 'Node is not installed')
    def test_web_chat_compacts_a_small_model_sooner(self):
        source = (STATIC / 'app.js').read_text(encoding='utf-8')
        block = source[source.index('// Auto compaction:'):source.index("$('#export').onclick=")]
        script = block + '''
contextSizes.p = { small: 8192, large: 200000 };
console.log(JSON.stringify(['small', 'large', 'other'].map(model => compactLimit({ provider: 'p', model }))
  .concat(compactLimit({ provider: 'local', model: 'm' }))));
'''
        script = "const $=()=>({}),token='t',browserSites={};\n" + script
        done = subprocess.run([shutil.which('node'), '-'], input=script, capture_output=True,
                              text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), [16384, 60000, 60000, 16384])

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
