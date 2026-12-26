import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

from codelaboon import update

ROOT = Path(__file__).resolve().parents[1]
# The order GitHub has really returned, plus entries that must not be picked.
LISTING = [{"tag_name": tag, "draft": draft} for tag, draft in (
    ("v1.0.0-rc.99", False), ("v1.0.0-rc.120", False), ("v1.0.0-rc.100", False),
    ("nightly", False), ("v1.0.0-rc.500", True))]
FINAL = LISTING + [{"tag_name": "v1.0.0", "draft": False}]


def function(script, start, end):
    text = (ROOT / "scripts" / script).read_text(encoding="utf-8").replace("\r\n", "\n")
    body = text[text.index(start):]
    return body[:body.index(end) + len(end)]


class NewestReleaseTests(unittest.TestCase):
    cases = ((LISTING, "v1.0.0-rc.120"), (FINAL, "v1.0.0"))

    def test_update_check(self):
        for listing, newest in self.cases:
            with patch("requests.get") as get:
                get.return_value.__enter__.return_value.json.return_value = listing
                self.assertEqual(update.fetch_latest_tag(), newest)

    @unittest.skipIf(os.name == "nt" or not shutil.which("bash"), "needs a Unix bash")
    def test_shell_installer(self):
        source = function("install.sh", "latest_version() {", "\n}\n")
        for listing, newest in self.cases:
            result = subprocess.run(
                ["bash", "-c", 'curl() { printf "%s" "$LISTING"; }\n' + source + "latest_version"],
                env={**os.environ, "LISTING": json.dumps(listing), "PYTHON": sys.executable, "REPO": "x/y"},
                capture_output=True, text=True, timeout=30)
            self.assertEqual(result.stdout.strip(), newest, result.stderr)

    @unittest.skipUnless(shutil.which("pwsh") or shutil.which("powershell"), "needs PowerShell")
    def test_powershell_installer(self):
        shell = shutil.which("pwsh") or shutil.which("powershell")
        source = function("install.ps1", "function Select-NewestTag", "\n}\n")
        for listing, newest in self.cases:
            result = subprocess.run(
                [shell, "-NoProfile", "-Command",
                 source + "Select-NewestTag ($env:LISTING | ConvertFrom-Json)"],
                env={**os.environ, "LISTING": json.dumps(listing)},
                capture_output=True, text=True, timeout=60)
            self.assertEqual(result.stdout.strip(), newest, result.stderr)


if __name__ == "__main__":
    unittest.main()
