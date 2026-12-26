import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from codelaboon import work


class DependencyTests(unittest.TestCase):
    def test_a_task_can_only_wait_for_a_task_that_exists(self):
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
            config = Path(folder) / "work.json"
            work.initialize(config)
            first = work.add(folder, "first", [["true"]], config)
            work.add(folder, "second", [["true"]], config, depends_on=[first])
            with self.assertRaisesRegex(ValueError, "No task has the ID nope"):
                work.add(folder, "third", [["true"]], config, depends_on=[first, "nope"])


if __name__ == "__main__":
    unittest.main()
