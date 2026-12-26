import contextlib
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from codelaboon import install


@unittest.skipIf(os.name == "nt", "Windows stores PATH in the registry")
class StartupFileTests(unittest.TestCase):
    def run_install(self, shell, existing=()):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        home = Path(folder.name)
        for name in existing:
            (home / name).write_text("", encoding="utf-8")
        with patch.dict(os.environ, {"HOME": folder.name, "SHELL": shell}, clear=True):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertTrue(install.add_to_path(home / "bin"))
                self.assertTrue(install.add_to_path(home / "bin"), "a second install")
        written = {str(path.relative_to(home)): path.read_text(encoding="utf-8")
                   for path in home.rglob("*") if path.is_file()}
        for text in written.values():
            self.assertLessEqual(text.count(install.MARKER), 1)
        return {name for name, text in written.items() if install.MARKER in text}

    def test_the_login_shell_gets_the_line(self):
        self.assertEqual(self.run_install("/bin/zsh"), {".zshrc"})
        self.assertEqual(self.run_install("/bin/zsh", [".profile"]), {".profile", ".zshrc"})
        self.assertEqual(self.run_install("/usr/bin/fish"), {".config/fish/config.fish"})
        self.assertEqual(self.run_install("/bin/bash"), {".bashrc", ".profile"})

    def test_no_profile_is_created_over_an_existing_one(self):
        self.assertEqual(self.run_install("/bin/bash", [".bash_profile"]), {".bash_profile"})


if __name__ == "__main__":
    unittest.main()
