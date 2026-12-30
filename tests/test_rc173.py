import json
import shutil
import subprocess
import unittest
from pathlib import Path

from codelaboon import __version__
from tests.release_version import VERSION

STATIC = Path(__file__).resolve().parent.parent / 'codelaboon' / 'static'

HARNESS = '''
const fields = {};
const $ = id => fields[id] ||= { value: '', textContent: '' };
const mode = {}, agent = {}, session = {};
let busy = false, current = null, shown = '';
const project = () => '', show = () => {}, render = () => {}, persist = () => {}, loadModels = async () => {};
const showError = text => { shown = text; };
let sessions = [], fails = new Set(), asked = 0;
async function work() {
  asked++;
  current.messages.push({ role: 'user', content: 'prompt' });
  current.agent.session = 'ses_' + asked;  // Made before the model is asked.
  if (fails.has(current.title)) current.messages.push({ role: 'assistant',
    content: "**Error:** {'type': 'provider.auth', 'message': 'no credits', 'status': 401}" });
  else current.messages.push({ role: 'assistant', content: 'ok' });
}
BLOCK
const chats = names => names.split('').map(title => ({ title, messages: [{ role: 'user', content: 'hi' }] }));
async function run(names, failing) {
  fails = new Set(failing); asked = 0; shown = '';
  const rows = chats(names);
  await convertAll(rows);
  return { asked, shown, label: fields['#compose-label'].textContent,
    left: rows.filter(r => fails.has(r.title)).map(r => r.agent ? 'kept a session' : r.messages.length) };
}
(async () => console.log(JSON.stringify([await run('abcd', 'b'), await run('abcdef', 'abcd')])))();
'''


class ConvertAllTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node is not installed')
    def test_one_failure_does_not_stop_the_rest(self):
        source = (STATIC / 'agent.js').read_text(encoding='utf-8')
        block = source[source.index('let stopped = false;'):source.index('const action = (id')]
        done = subprocess.run([shutil.which('node'), '-'], input=HARNESS.replace('BLOCK', block),
                              capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        one, many = json.loads(done.stdout)
        self.assertEqual((one['asked'], one['label']), (4, 'Turned 3 of 4 chats into agent sessions'))
        self.assertEqual(one['shown'], 'Not converted: b. no credits')
        self.assertEqual(one['left'], [1])
        self.assertEqual(many['asked'], 3)
        self.assertIn('Stopped after three failures', many['shown'])
        self.assertEqual(many['left'], [1, 1, 1, 1])

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
