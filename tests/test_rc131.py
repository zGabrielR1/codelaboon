import os
import tempfile
import unittest
from unittest.mock import patch

from codelaboon import limits


class RestingModelTests(unittest.TestCase):
    def test_limits_and_mission_use_appear_together(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, CODELABOON_DATA_DIR=folder):
            limits.spent("web/limited", 600, now=1000)
            limits.spent("a/both", 600, now=1000)
            pool = {"a/both": {"until": 1100, "reason": "blocked", "uses": [1, 2]}, "b/used": {"uses": [3]}}
            rows = {row["model"]: row for row in limits.report(pool, now=1050)}
        self.assertEqual((rows["web/limited"]["reason"], rows["web/limited"]["calls_last_hour"]), ("usage_limit", None))
        self.assertEqual((rows["a/both"]["until"], rows["a/both"]["reason"], rows["a/both"]["calls_last_hour"]),
                         (1600, "usage_limit", 2))
        self.assertEqual((rows["b/used"]["until"], rows["b/used"]["calls_last_hour"]), (0, 1))


if __name__ == "__main__":
    unittest.main()
