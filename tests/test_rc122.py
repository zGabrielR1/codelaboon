import argparse
import contextlib
import io
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from codelaboon import desktop_apps, storage
from codelaboon.command_line import port_number


class PortAndFolderTests(unittest.TestCase):
    def test_a_port_must_be_one_that_exists(self):
        self.assertEqual(port_number("8766"), 8766)
        for text in ("0", "-1", "99999", "abc"):
            with self.assertRaises(argparse.ArgumentTypeError):
                port_number(text)

    def test_the_command_still_runs_as_a_plain_script(self):
        script = Path(__file__).resolve().parents[1] / "codelaboon" / "cli.py"
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run([sys.executable, str(script), "--version"], cwd=folder,
                                    capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_no_configuration_is_printed_for_an_impossible_port(self):
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            with self.assertRaises(SystemExit):
                desktop_apps.main(["connect", "codex", "--port", "99999"])
        self.assertEqual(output.getvalue(), "")

    def test_storage_names_a_wrong_folder(self):
        errors = io.StringIO()
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stderr(errors):
            with self.assertRaises(SystemExit) as stopped:
                storage.main(["audit", "--project", folder])
        self.assertEqual(stopped.exception.code, 2)
        self.assertIn("source checkout", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
