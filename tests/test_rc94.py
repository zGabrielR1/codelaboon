import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from providers import browser_firefox, browser_headless
from providers.browser_cdp import set_cookies


class BrowserChoiceTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        environment = patch.dict(os.environ, {"CODELABOON_CONFIG_DIR": folder.name, "CODELABOON_BROWSER": "",
                                              "CODELABOON_BROWSER_BIN": ""})
        environment.start()
        self.addCleanup(environment.stop)
        self.browser = browser_headless.HeadlessBrowser("muse")
        self.missing = browser_headless.BrowserUnavailableError("none")

    def test_firefox_is_used_only_when_there_is_no_chromium(self):
        with patch.object(self.browser, "_find_chromium", return_value=Path("chrome.exe")):
            self.assertEqual(self.browser._find_browser()[0], "chromium")
        with patch.object(self.browser, "_find_chromium", side_effect=self.missing), \
                patch.object(browser_firefox, "find", return_value=Path("firefox.exe")):
            self.assertEqual(self.browser._find_browser(), ("firefox", Path("firefox.exe")))

    def test_an_explicit_choice_is_respected(self):
        os.environ["CODELABOON_BROWSER"] = "chromium"
        with patch.object(self.browser, "_find_chromium", side_effect=self.missing), \
                self.assertRaises(browser_headless.BrowserUnavailableError):
            self.browser._find_browser()
        os.environ["CODELABOON_BROWSER"] = "firefox"
        with patch.object(browser_firefox, "find", return_value=Path("librewolf")):
            self.assertEqual(self.browser._find_browser()[0], "firefox")
        self.assertTrue(browser_firefox.is_firefox("/usr/bin/librewolf"))
        self.assertFalse(browser_firefox.is_firefox("msedge.exe"))

    def test_each_engine_keeps_its_own_sign_in_marker(self):
        self.assertNotEqual(browser_headless._login_marker("muse", "chromium"),
                            browser_headless._login_marker("muse", "firefox"))

    def test_protocol_values_and_cookies(self):
        value = {"type": "object", "value": [["ok", {"type": "boolean", "value": True}],
                                             ["rows", {"type": "array", "value": [{"type": "string", "value": "a"}]}],
                                             ["none", {"type": "null"}]]}
        self.assertEqual(browser_firefox.decode(value), {"ok": True, "rows": ["a"], "none": None})
        client = object.__new__(browser_firefox.BiDiClient)
        calls = []
        client.call = lambda method, params=None, **_: calls.append((method, params)) or {}
        set_cookies(client, None, [{"name": "s", "value": "1", "domain": ".muse.ai", "sameSite": "Lax"}])
        self.assertEqual(calls[0][0], "storage.setCookie")
        self.assertEqual(calls[0][1]["cookie"]["sameSite"], "lax")


if __name__ == "__main__":
    unittest.main()
