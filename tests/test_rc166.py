import json
import shutil
import subprocess
import unittest
from pathlib import Path

from codelaboon import __version__
from tests.release_version import VERSION

STATIC = Path(__file__).resolve().parent.parent / 'codelaboon' / 'static'

HARNESS = '''
const sent = [];
const token = 't', browserSites = { deepseek: 'deepseek' };
const $ = () => ({});
let fail = false;
async function api(path, options) {
  sent.push(JSON.parse(options.body));
  if (fail) throw Error('no');
  return { reply: 'SUMMARY ' + sent.length };
}
BLOCK
const chat = provider => ({ provider, model: 'm' });
const long = n => Array.from({ length: n }, (_, i) => ({ role: i % 2 ? 'assistant' : 'user', content: i + ' ' + 'x'.repeat(3000), route: 'r' }));
(async () => {
  const out = {};
  const short = chat('p');
  out.short = (await compacted(short, long(3))).length;
  out.shortAsked = sent.length;
  const big = chat('p'), messages = long(41);
  const rows = await compacted(big, messages);
  out.first = rows[0].content;
  out.roles = rows.map(r => r.role).join(',');
  out.last = rows.at(-1).content.startsWith('40 ');
  out.size = chatSize(rows);
  out.kept = messages.length;
  out.upto = big.summary.upto;
  out.asked = sent.length;
  await compacted(big, [...messages, { role: 'assistant', content: 'a' }, { role: 'user', content: 'b' }]);
  out.reused = sent.length;
  out.site = (await compacted(chat('deepseek'), long(41))).length;
  fail = true;
  out.failed = (await compacted(chat('p'), long(41))).length;
  console.log(JSON.stringify(out));
})();
'''


class CompactionTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node is not installed')
    def test_a_long_chat_is_summarised_once(self):
        source = (STATIC / 'app.js').read_text(encoding='utf-8')
        block = source[source.index('// Auto compaction:'):source.index("$('#export').onclick=")]
        done = subprocess.run([shutil.which('node'), '-'], input=HARNESS.replace('BLOCK', block),
                              capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        out = json.loads(done.stdout)
        self.assertEqual((out['short'], out['shortAsked']), (3, 0))
        self.assertIn('SUMMARY 1', out['first'])
        self.assertTrue(out['roles'].startswith('user,assistant,user'))
        self.assertTrue(out['last'])
        self.assertLess(out['size'], 60000)
        self.assertEqual(out['kept'], 41)  # Nothing is removed from the chat itself.
        self.assertGreater(out['upto'], 20)
        self.assertEqual((out['asked'], out['reused']), (1, 1))
        self.assertEqual(out['site'], 41)
        self.assertEqual(out['failed'], 41)

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
