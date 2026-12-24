from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from codelaboon import desktop


def answer(path="", code=0, errors=b""):
    return subprocess.CompletedProcess([], code, path.encode(), errors)


class PickFolderTests(unittest.TestCase):
    def test_the_chosen_folder_is_returned(self):
        with tempfile.TemporaryDirectory() as root, patch.object(subprocess, "run", return_value=answer(root)):
            self.assertEqual(desktop.pick_folder("")["path"], str(Path(root).resolve()))

    def test_cancelling_chooses_nothing(self):
        for code in (0, 1):
            with patch.object(subprocess, "run", return_value=answer(code=code)):
                self.assertIsNone(desktop.pick_folder(None)["path"])

    def test_a_broken_dialog_is_reported(self):
        with patch.object(subprocess, "run", return_value=answer(code=1, errors=b"Traceback: no display")):
            with self.assertRaisesRegex(ValueError, "Type the folder path"):
                desktop.pick_folder(None)


if __name__ == "__main__":
    unittest.main()
