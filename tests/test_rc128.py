import contextlib
import io
import os
import unittest
from unittest.mock import patch

from codelaboon import external_engines, native_tui, runtime_management


class RepairTests(unittest.TestCase):
    def repair(self, found, managed=None, fetch="/new/opencode", engine="opencode", env=()):
        with patch.dict(os.environ, dict(env)), \
                patch.object(external_engines, "resolved_binary", return_value=found), \
                patch.object(external_engines, "current_managed", return_value=managed), \
                patch.object(external_engines, "setup", side_effect=[fetch]) as download, \
                patch.object(native_tui, "setup") as source, \
                patch.object(runtime_management, "engine_status", return_value={"state": "ready"}), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            os.environ.pop("CODELABOON_ENGINE_SOURCE", None)
            os.environ.update(dict(env))
            runtime_management.repair_engine(engine)
        return download.called, source.called

    def test_repair_fetches_the_binary_that_launches(self):
        managed = {"executable": "/old/opencode"}
        self.assertEqual(self.repair(("/old/opencode", (2, 0, 0)), managed), (True, False))
        self.assertEqual(self.repair(None), (True, False))

    def test_your_own_install_is_left_alone(self):
        self.assertEqual(self.repair(("/usr/bin/opencode", (2, 0, 0))), (False, False))
        self.assertEqual(self.repair(("/usr/bin/omp", (1, 0, 0)), engine="omp"), (False, False))

    def test_the_source_runtime_is_rebuilt_when_it_is_what_launches(self):
        self.assertEqual(self.repair(None, engine="omp"), (False, True))
        self.assertEqual(self.repair(None, fetch=OSError("offline")), (True, True))
        self.assertEqual(self.repair(None, env={"CODELABOON_ENGINE_SOURCE": "vendored"}), (False, True))


if __name__ == "__main__":
    unittest.main()
