import unittest
from unittest.mock import patch

from codelaboon import command_line


class SplitCommandTests(unittest.TestCase):
    def test_windows_paths_and_quotes_survive(self):
        with patch.object(command_line.os, "name", "nt"):
            self.assertEqual(command_line.split_command(r'python scripts\test.py'), ["python", r"scripts\test.py"])
            self.assertEqual(command_line.split_command(r'"C:\Program Files\x.exe" -c "print(1) # no comment"'),
                             [r"C:\Program Files\x.exe", "-c", "print(1) # no comment"])

    def test_other_systems_keep_shell_rules(self):
        with patch.object(command_line.os, "name", "posix"):
            self.assertEqual(command_line.split_command(r"echo a\ b"), ["echo", "a b"])


if __name__ == "__main__":
    unittest.main()
