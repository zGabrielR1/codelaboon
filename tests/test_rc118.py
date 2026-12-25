import unittest
from unittest.mock import patch

from codelaboon import cli


class FirstUseTests(unittest.TestCase):
    def test_work_before_init_explains_instead_of_crashing(self):
        hint = ValueError("Initialize the background worker with codelaboon work init")
        with patch("sys.argv", ["codelaboon", "work", "status"]), \
                patch("codelaboon.work.main", side_effect=hint), self.assertRaises(SystemExit) as stop:
            cli.main()
        self.assertEqual(stop.exception.code, f"codelaboon work: {hint}")


if __name__ == "__main__":
    unittest.main()
