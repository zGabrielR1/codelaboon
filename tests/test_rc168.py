import json
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import requests

from codelaboon import __version__
from codelaboon.context_window import too_long
from codelaboon.native_gateway import FreeRoutingUnavailable, Gateway
from codelaboon.web import conversation_too_long
from tests.test_native_runtime import Provider
from tests.release_version import VERSION

STATIC = Path(__file__).resolve().parent.parent / 'codelaboon' / 'static'
REFUSAL = "This model's maximum context length is 8192 tokens."


def refused():
    return MagicMock(status_code=400, text=REFUSAL)


def two_providers():
    one, two = Provider(), Provider()
    one.models = ['deepseek-v4.1-flash-free']
    two.models = ['kilo-auto/free']
    return Gateway({'ourfree': one, 'kilo': two}, health_checks=False)


class OverflowTests(unittest.TestCase):
    def test_recognising_the_refusal(self):
        self.assertTrue(too_long(400, REFUSAL))
        self.assertTrue(too_long(413, None))
        self.assertFalse(too_long(429, REFUSAL))
        self.assertFalse(too_long(400, 'invalid model'))
        self.assertFalse(too_long(400, MagicMock()))
        self.assertTrue(conversation_too_long(requests.HTTPError(response=refused())))
        self.assertFalse(conversation_too_long(ValueError('connection failed')))

    def test_free_route_tries_a_larger_model(self):
        gateway, answer = two_providers(), MagicMock(status_code=200)
        with patch('codelaboon.native_gateway.requests.post', side_effect=[refused(), answer]):
            self.assertIs(gateway.request({'model': 'free', 'messages': []}, 'chat'), answer)
        self.assertEqual(gateway.cooldowns, {})

    def test_free_route_says_the_conversation_is_too_long(self):
        gateway = two_providers()
        with patch('codelaboon.native_gateway.requests.post', side_effect=[refused(), refused()]):
            with self.assertRaisesRegex(ValueError, 'context_length_exceeded') as raised:
                gateway.request({'model': 'free', 'messages': []}, 'chat')
        self.assertNotIsInstance(raised.exception, FreeRoutingUnavailable)

    @unittest.skipUnless(shutil.which('node'), 'Node is not installed')
    def test_web_chat_compacts_and_sends_again(self):
        source = (STATIC / 'app.js').read_text(encoding='utf-8')
        block = source[source.index('// Auto compaction:'):source.index("$('#export').onclick=")]
        script = """
const $ = () => ({}), token = 't', browserSites = {};
const sizes = [];
async function api(path, options) {
  const rows = JSON.parse(options.body).messages;
  if (rows[0].content.startsWith('Summarise')) return { reply: 'SUMMARY' };
  const size = rows.reduce((n, m) => n + m.content.length, 0);
  sizes.push(size);
  if (size > 20000) throw Object.assign(Error('too long'), { overflow: true });
  return { reply: 'ok' };
}
""" + block + """
const long = n => Array.from({ length: n }, (_, i) => ({ role: i % 2 ? 'assistant' : 'user', content: 'x'.repeat(3000) }));
(async () => {
  const chat = { provider: 'p', model: 'm' };
  const reply = (await ask(chat, long(13))).reply;
  let single = '';
  try { await ask({ provider: 'p', model: 'm' }, [{ role: 'user', content: 'y'.repeat(30000) }]); }
  catch (error) { single = error.message; }
  console.log(JSON.stringify({ reply, sizes, limit: chat.limit.model, single }));
})();
"""
        done = subprocess.run([shutil.which('node'), '-'], input=script, capture_output=True,
                              text=True, encoding='utf-8', timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        out = json.loads(done.stdout)
        self.assertEqual((out['reply'], out['limit']), ('ok', 'p/m'))
        first, second, alone = out['sizes']
        self.assertGreater(first, 20000)
        self.assertLessEqual(second, 20000)
        # A single message that cannot be shortened is reported, not resent.
        self.assertEqual((alone, out['single']), (30000, 'too long'))

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
