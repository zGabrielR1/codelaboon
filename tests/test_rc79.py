"""RC79: DeepSeek-specific browser chat support and browser bridge hardening."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import __version__, free_auto
from codelaboon.paths import config_dir
from providers import browser_chat
from providers.browser_chat import MODEL, DeepSeekProvider, test_site

ROOT = Path(__file__).resolve().parent.parent
EXTENSION = ROOT / "codelaboon" / "integrations" / "chat-browser"


class DeepSeekBrowserTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.environment = patch.dict(os.environ, {"CODELABOON_CONFIG_DIR": self.directory.name})
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def enable(self):
        marker = config_dir() / "deepseek-browser-extension-enabled"
        marker.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        marker.touch(mode=0o600)

    def test_deepseek_profile_has_site_specific_dom_hooks(self):
        content = (EXTENSION / "content.js").read_text(encoding="utf-8")
        self.assertIn('"chat.deepseek.com"', content)
        for hook in ("#chat-input", ".ds-markdown", ".ds-message", ".ds-think-content",
                     "Message DeepSeek", "freshPath"):
            self.assertIn(hook, content)
        manifest = json.loads((EXTENSION / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["version"], "1.1.0")
        matches = [match for script in manifest["content_scripts"]
                   for match in script["matches"]]
        self.assertIn("https://chat.deepseek.com/*", matches)
        background = (EXTENSION / "background.js").read_text(encoding="utf-8")
        self.assertIn("https://chat.deepseek.com", background)
        self.assertIn("relay(", background)

    def test_shared_extension_files_are_packaged_in_sdist(self):
        manifest_in = (ROOT / "MANIFEST.in").read_text(encoding="utf-8")
        for name in ("manifest.json", "background.js", "content.js"):
            self.assertIn(f"codelaboon/integrations/chat-browser/{name}", manifest_in)

    def test_extension_javascript_parses(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        for name in ("content.js", "background.js"):
            result = subprocess.run(
                [node, "--check", str(EXTENSION / name)],
                capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_deepseek_setup_writes_marker_and_test_uses_deepseek_site(self):
        self.assertFalse(DeepSeekProvider("").validate_api_key())
        with patch.object(browser_chat.webbrowser, "open", return_value=True) as opened, \
                patch("builtins.print"):
            browser_chat.setup_site("deepseek")
        self.assertEqual(browser_chat.enable_site("deepseek"), browser_chat.extension_manifest())
        self.assertTrue(browser_chat.extension_manifest().is_file())
        self.assertTrue((config_dir() / "deepseek-browser-extension-enabled").is_file())
        self.assertIn("chat.deepseek.com", opened.call_args.args[0])
        with patch("providers.browser_chat.bridge_chat", return_value="works") as bridge:
            self.assertEqual(test_site("deepseek"), "works")
        self.assertEqual(bridge.call_args.kwargs["site"], "deepseek")

    def test_deepseek_joins_free_auto_with_browser_hint(self):
        self.enable()
        provider = DeepSeekProvider("")
        self.assertEqual(provider.list_models(), [MODEL])
        entry = next(e for e in free_auto.ranked({"deepseek": provider})
                     if e.provider == "deepseek" and e.model == MODEL)
        self.assertIn("DeepSeek", entry.display)
        self.assertIn("Browser", entry.display)

    def test_version_and_release_notes_exist(self):
        self.assertEqual(__version__, "1.0.0rc86")
        self.assertTrue((ROOT / "RELEASE-RC79.md").is_file())


if __name__ == "__main__":
    unittest.main()
