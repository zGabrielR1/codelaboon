import json
import shutil
import subprocess
import unittest
from pathlib import Path

from codelaboon import __version__
from tests.release_version import VERSION

ROOT = Path(__file__).resolve().parents[1]

PAGE = r"""
let open = false, further = false, model = 'Fast', clicks = [];
const row = (name, {sub, more} = {}) => ({
  innerText: name, disabled: false,
  dispatchEvent(event) { if (event.key === 'Escape') open = further = false; },
  getClientRects: () => open && (!sub || further) && !(DRILL && further && !sub) ? [1] : [],
  hasAttribute: () => false,
  getAttribute: key => key === 'aria-checked' && !more ? String(name === model)
    : key === 'aria-haspopup' && more ? 'menu' : null,
  click() {
    if (more) { further = true; clicks.push(name); return; }
    clicks.push(name); open = further = false; if (name !== 'Offer') model = name;
  }});
const rows = [row('Fast'), row('Opus 4.5'), row('Effort level', {more: true}), row('More models', {more: true}),
  row('Opus 4', {sub: true}), row('Offer', {sub: true}), row('Older', {sub: true})];
const button = {dispatchEvent() {}, click() { open = !open; further = false; }};
const document = {querySelectorAll: () => rows};
class PointerEvent {} class KeyboardEvent { constructor(type, init) { this.key = init.key; } }
const site = () => ({label: 'Mock', modelSwitcher: ['x']}), pick = () => button;
const visible = el => el.getClientRects().length > 0;
const sleep = () => Promise.resolve(), squash = text => text.replace(/\s+/g, ' ').trim();
const until = async check => { for (let i = 0; i < 5; i++) if (check()) return check(); throw new Error('late'); };
"""


class FurtherModelMenuTests(unittest.TestCase):
    def run_page(self, call, drill=False):
        node = shutil.which('node')
        if not node:
            self.skipTest('node is not installed')
        script = (ROOT / 'codelaboon/integrations/chat-browser/cdp-automation.js').read_text(encoding='utf-8')
        code = script[script.index('  const MENU_ENTRY = '):script.index('  // Fallback for pages whose markup')]
        ending = (call + ".then(value => value || {}, error => ({error: error.message}))"
                  ".then(result => console.log(JSON.stringify({...result, model, clicks, open})));")
        done = subprocess.run([node, '-e', f'const DRILL = {json.dumps(drill)};' + PAGE + code + ending],
                              capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout)
        self.assertFalse(result['open'], 'the menu was left open')
        return result

    def choose(self, name, **options):
        return self.run_page(f'selectModel({json.dumps(name)})', **options)

    def test_a_model_in_a_further_menu_is_chosen(self):
        for drill in (False, True):
            self.assertEqual(self.choose('older', drill=drill)['model'], 'Older', drill)

    def test_an_exact_name_further_in_beats_part_of_a_name(self):
        self.assertEqual(self.choose('Opus 4')['model'], 'Opus 4')

    def test_part_of_a_name_still_works_when_the_further_menu_replaces_the_first(self):
        self.assertEqual(self.choose('4.5', drill=True)['model'], 'Opus 4.5')

    def test_a_model_shown_first_does_not_open_the_further_menu(self):
        self.assertEqual(self.choose('Opus 4.5')['clicks'], ['Opus 4.5'])

    def test_a_further_model_the_site_did_not_switch_to_is_reported(self):
        self.assertIn('kept using Fast instead of Offer', self.choose('Offer')['error'])

    def test_a_missing_model_lists_both_menus(self):
        self.assertIn('Offered: Fast, Opus 4.5, Opus 4, Offer, Older', self.choose('Turbo')['error'])

    def test_listing_includes_the_further_menu_but_not_the_effort_level(self):
        for drill in (False, True):
            result = self.run_page('models()', drill=drill)
            self.assertEqual(result['models'], ['Fast', 'Opus 4.5', 'Opus 4', 'Offer', 'Older'])
            self.assertNotIn('Effort level', result['clicks'])

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
