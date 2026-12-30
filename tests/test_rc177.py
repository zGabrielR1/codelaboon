import json
import shutil
import subprocess
import unittest
from pathlib import Path

from codelaboon import __version__
from tests.release_version import VERSION

STATIC = Path(__file__).resolve().parent.parent / 'codelaboon' / 'static'

HARNESS = '''
let sessions = [], current = null, saved = 0;
const session = {}, render = () => {}, persist = () => { saved++; }, $ = () => ({});
BLOCK
const failed = [{ role: 'user', content: ASK }, { role: 'assistant', content: '**Error:** no credits' }];
const hi = { role: 'user', content: 'hi' };
sessions = [
  { title: 'stuck', agent: { session: 'ses_1' }, messages: [hi, ...failed] },
  { title: 'continued', agent: { session: 'ses_2' }, messages: [hi, ...failed, hi] },
  { title: 'converted', agent: { session: 'ses_3' }, messages: [hi, { role: 'user', content: ASK }, { role: 'assistant', content: 'ok' }] },
];
console.log(JSON.stringify({ waiting: waiting().map(s => s.title), saved,
  rows: sessions.map(s => [s.messages.length, !!s.agent]) }));
'''


class RepairTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node is not installed')
    def test_only_a_stuck_chat_is_repaired(self):
        source = (STATIC / 'agent.js').read_text(encoding='utf-8')
        block = source[source.index('let stopped = false;'):source.index('const action = (id')]
        done = subprocess.run([shutil.which('node'), '-'], input=HARNESS.replace('BLOCK', block),
                              capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout)
        self.assertEqual((result['waiting'], result['saved']), (['stuck'], 1))
        self.assertEqual(result['rows'], [[1, False], [4, True], [3, True]])

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
