import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import autonomy, limits

DECISION = json.dumps({"directive": {"role": "coder", "title": "Fix it", "instruction": "Make the check pass."}})


class LimitAndCheckTests(unittest.TestCase):
    def advance(self, failure_kind):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        environment = patch.dict(os.environ, CODELABOON_DATA_DIR=folder.name)
        environment.start()
        self.addCleanup(environment.stop)
        limits.spent("a/x", 60)
        task = {"id": "t", "prompt": "goal", "swarm": {"model": "a/x", "models": ["a/x", "b/y"]}}
        record = {"status": "failed", "failure_kind": failure_kind, "model": "a/x"}
        with patch.object(autonomy, "ask", return_value=DECISION) as ask:
            mission = autonomy.advance(Path(folder.name), task, "report", record, provider_map={})
        return mission, ask

    def test_failed_checks_reach_the_orchestrator_despite_a_limit(self):
        mission, ask = self.advance("verification")
        ask.assert_called_once()
        self.assertEqual(mission["directive"]["title"], "Fix it")
        self.assertNotIn("rate limit", mission["history"][-1]["outcome"])

    def test_an_interrupted_cycle_still_counts_as_the_limit(self):
        mission, ask = self.advance("execution")
        ask.assert_not_called()
        self.assertIn("rate limit", mission["history"][-1]["outcome"])


if __name__ == "__main__":
    unittest.main()
