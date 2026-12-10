"""RC72: per-chat Open folder in the OS file explorer."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import desktop, settings


class OpenFolderTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.environment = patch.dict(os.environ, {"CODELABOON_CONFIG_DIR": str(self.root)})
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def launched(self):
        return patch("codelaboon.desktop.subprocess.Popen"), patch.object(
            desktop.os, "startfile", create=True)

    def test_blank_path_uses_settings_default(self):
        project = self.root / "proj"
        project.mkdir()
        settings.save({"default_project": str(project)})
        popen_patch, startfile_patch = self.launched()
        with popen_patch as popen, startfile_patch as startfile:
            result = desktop.open_folder("")
            again = desktop.open_folder(None)
        self.assertEqual(result["path"], str(project.resolve()))
        self.assertEqual(again["path"], str(project.resolve()))
        self.assertTrue(popen.called or startfile.called)

    def test_blank_path_without_default_uses_workspace(self):
        with patch("codelaboon.desktop.subprocess.Popen"), patch.object(desktop.os, "startfile", create=True):
            result = desktop.open_folder("")
        self.assertEqual(result["path"], str(Path.cwd().resolve()))

    def test_env_vars_and_tilde_expand(self):
        project = self.root / "proj"
        project.mkdir()
        with patch.dict(os.environ, {"RC72_PROJ": str(self.root)}), \
                patch("codelaboon.desktop.subprocess.Popen"), \
                patch.object(desktop.os, "startfile", create=True):
            self.assertEqual(desktop.open_folder("$RC72_PROJ/proj")["path"], str(project.resolve()))
            with patch.dict(os.environ, {"HOME": str(self.root), "USERPROFILE": str(self.root)}):
                self.assertEqual(desktop.open_folder("~/proj")["path"], str(project.resolve()))

    def test_missing_directory_is_rejected(self):
        with self.assertRaises(ValueError):
            desktop.open_folder(str(self.root / "missing"))

    def test_linux_launcher_falls_back_to_gio(self):
        folder = self.root.resolve()
        with patch.object(desktop.os, "name", "posix"), \
                patch.object(desktop.sys, "platform", "linux"), \
                patch("codelaboon.desktop.subprocess.Popen",
                      side_effect=[FileNotFoundError("no xdg-open"), None]) as popen:
            desktop._launch_file_manager(folder)
        commands = [call.args[0] for call in popen.call_args_list]
        self.assertEqual(commands[0][0], "xdg-open")
        self.assertEqual(commands[1][:2], ["gio", "open"])


if __name__ == "__main__":
    unittest.main()
