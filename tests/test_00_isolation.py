"""Runs first: keeps the whole suite out of the developer's own Codelaboon settings.

``unittest discover`` imports every module before running a test, and this one sorts first, so the
folder is in place before ``config.providers`` reads it. ``scripts/test.sh`` sets its own.
"""

import os
import tempfile
import unittest

if not os.environ.get("CODELABOON_CONFIG_DIR", "").strip():
    _directory = tempfile.TemporaryDirectory(prefix="codelaboon-tests-", ignore_cleanup_errors=True)
    os.environ["CODELABOON_CONFIG_DIR"] = _directory.name


class IsolationTests(unittest.TestCase):
    def test_settings_are_not_the_real_ones(self):
        from codelaboon.paths import config_dir, home
        from config import providers

        real = (home() / ".config" / "codelaboon").resolve()
        self.assertNotEqual(config_dir().resolve(), real)
        self.assertNotEqual(providers.CONFIG_DIR.resolve(), real)


if __name__ == "__main__":
    unittest.main()
