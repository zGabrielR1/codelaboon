import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from codelaboon import autonomy
from providers import browser_headless as headless

ROOT = Path(__file__).resolve().parents[1]

PAGE = r"""
let open = false, model = 'Fast', clicks = [];
const row = ([name, note, kind]) => ({
  innerText: name + '\n' + note, disabled: false, dispatchEvent() { if (HEEDS_KEYS) open = false; },
  getClientRects: () => open ? [1] : [],
  hasAttribute: () => false,
  getAttribute: key => key === MARK ? String(name === model)
    : key === 'aria-haspopup' && kind === 'more' ? 'menu'
    : key === 'aria-disabled' && kind === 'off' ? 'true' : null,
  click() { clicks.push(name); open = false; if (!kind) model = name; }});
const rows = [['Fast', 'Quick'], ['Thinking Mini', 'Small'], ['Thinking', 'Longer'],
  ['Pro', 'Limit reached. Resets at 18:00', 'off'], ['Labs', 'Coming soon', 'off'], ['Ultra', 'Upgrade', 'offer'], ['Thinking level', 'High', 'more']].map(row);
const button = {dispatchEvent() {}, click() { open = !open; }};
const document = {querySelectorAll: () => rows};
class PointerEvent {} class KeyboardEvent {}
const site = () => ({label: 'Mock', modelSwitcher: ['x']}), pick = () => button;
const visible = el => el.getAttribute('aria-disabled') !== 'true' && el.getClientRects().length > 0;
const sleep = () => Promise.resolve(), squash = text => text.replace(/\s+/g, ' ').trim();
const until = async check => { for (let i = 0; i < 5; i++) if (check()) return check(); throw new Error('late'); };
"""


class WebsiteModelTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        environment = patch.dict(os.environ, {'CODELABOON_CONFIG_DIR': directory.name, 'CODELABOON_CACHE_DIR': directory.name})
        environment.start()
        self.addCleanup(environment.stop)

    def choose(self, name, mark='aria-checked', heeds_keys=True):
        node = shutil.which('node')
        if not node:
            self.skipTest('node is not installed')
        script = (ROOT / 'codelaboon/integrations/chat-browser/cdp-automation.js').read_text(encoding='utf-8')
        code = script[script.index('  const MENU_ENTRY = '):script.index('  async function models()')]
        ending = ("selectModel(" + json.dumps(name) + ").then(() => ({}), error => ({error: error.message, limit: "
                  "error.usageLimit === true})).then(result => console.log(JSON.stringify({...result, model, clicks, open})));")
        settings = f'const MARK = {json.dumps(mark)}, HEEDS_KEYS = {json.dumps(heeds_keys)};'
        done = subprocess.run([node, '-e', settings + PAGE + code + ending], capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout)
        self.assertFalse(result['open'], 'the menu was left open')
        return result

    def test_a_named_model_is_chosen(self):
        self.assertEqual(self.choose('thinking')['model'], 'Thinking')
        self.assertEqual(self.choose('mini')['model'], 'Thinking Mini')

    def test_each_way_of_marking_the_selected_model_is_read(self):
        for mark in ('aria-checked', 'aria-selected', 'data-selected'):
            self.assertIn('kept using Fast', self.choose('Ultra', mark=mark)['error'], mark)

    def test_a_menu_that_ignores_the_escape_key_is_still_closed(self):
        self.assertEqual(self.choose('Fast', heeds_keys=False)['clicks'], [])

    def test_an_entry_that_opens_another_menu_is_not_a_model(self):
        self.assertIn('no single model named', self.choose('Thinking level')['error'])

    def test_an_unreadable_menu_is_explained(self):
        page = Mock(**{'evaluate.return_value': {'ok': False, 'models': [], 'error': 'Mock did not offer a model menu.'}})
        with patch.object(headless, 'HeadlessBrowser'), patch.object(headless, 'open_page', return_value=page), \
                patch.object(headless, 'close_page'), patch.object(headless, '_snapshot', return_value={'signedIn': True}), \
                patch.object(headless, '_save_outline', return_value=' The page structure was saved.'), \
                self.assertRaisesRegex(headless.BrowserChatError, 'did not offer a model menu. The page structure was saved'):
            headless.list_models(site='deepseek', label='Mock', start_url='https://example.invalid/')

    def test_the_model_already_in_use_is_not_clicked_again(self):
        self.assertEqual(self.choose('Fast')['clicks'], [])

    def test_a_name_that_fits_several_models_is_refused(self):
        result = self.choose('think')
        self.assertIn('no single model named think', result['error'])
        self.assertEqual(result['clicks'], [])

    def test_a_model_the_site_did_not_switch_to_is_reported(self):
        result = self.choose('Ultra')
        self.assertIn('kept using Fast instead of Ultra', result['error'])
        self.assertFalse(result['limit'])

    def test_a_greyed_out_model_says_whether_its_limit_is_reached(self):
        self.assertTrue(self.choose('Pro')['limit'])
        self.assertFalse(self.choose('Labs')['limit'])

    def test_a_used_up_model_counts_as_a_usage_limit(self):
        page = {'ok': True, 'signedIn': True, 'url': 'https://example.invalid/', 'responses': []}
        for used_up, expected in ((True, headless.BrowserLimitError), (False, headless.BrowserChatError)):
            answer = {'ok': False, 'error': 'Mock does not let this account use Pro now', 'usageLimit': used_up}
            with patch.object(headless, 'open_page', return_value=Mock()), patch.object(headless, 'close_page'), \
                    patch.object(headless, '_inject_automation'), patch.object(headless, '_snapshot', return_value=page), \
                    patch.object(headless.browser_cookies, 'import_cookies', return_value=[]), \
                    patch.object(headless.browser_cookies, 'import_storage',
                                 return_value={'localStorage': {}, 'sessionStorage': {}}), \
                    patch.object(headless, '_send_prompt', return_value=answer), \
                    self.assertRaises(headless.BrowserChatError) as caught:
                headless._run_chat(Mock(), 'hi', site='kimi', label='Mock', start_url='https://example.invalid/',
                                   backend='firefox', timeout=30.0, model='Pro')
            self.assertIs(type(caught.exception), expected)

    def test_a_mission_leaves_a_model_the_account_lacks_for_hours(self):
        self.assertEqual(autonomy.classify('Mock kept using Fast instead of Ultra. This account may not include it.'), 'auth')
        self.assertEqual(autonomy.classify('Mock has no single model named Turbo. Offered: Fast'), 'auth')
        self.assertEqual(autonomy.classify(
            'Mock rate limit reached: Mock does not let this account use Pro now: "Resets at 18:00"'), 'rate_limited')


if __name__ == '__main__':
    unittest.main()
