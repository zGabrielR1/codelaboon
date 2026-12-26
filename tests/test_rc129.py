import tempfile
import unittest
from pathlib import Path

from codelaboon.watch import read_state


class QueueStateTests(unittest.TestCase):
    def test_a_damaged_state_file_is_named_and_left_alone(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state.json"
            self.assertEqual(read_state(path), {})
            for damaged in ("{bad", "[1]", ""):
                path.write_text(damaged, encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "state.json"):
                    read_state(path)
                self.assertEqual(path.read_text(encoding="utf-8"), damaged)
            path.write_text('{"done": ["a"]}', encoding="utf-8")
            self.assertEqual(read_state(path), {"done": ["a"]})


if __name__ == "__main__":
    unittest.main()
