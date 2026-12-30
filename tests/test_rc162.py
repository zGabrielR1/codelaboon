import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import __version__, agent_hub, agent_sessions
from tests.release_version import VERSION


class StopElsewhereTests(unittest.TestCase):
    def test_a_task_another_process_runs_can_be_stopped(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {'CODELABOON_CONFIG_DIR': folder}):
            run = 'a' * 32
            agent_hub.write({'run': run, 'done': False, 'started': time.time()})
            self.assertEqual(agent_sessions.stop(run), {'stopped': True})
            self.assertTrue(agent_hub.stop_wanted(run))
            self.assertEqual(agent_sessions.stop('b' * 32), {'stopped': False})

    def test_the_page_lists_running_tasks(self):
        script = (Path(__file__).parents[1] / 'codelaboon/static/agent.js').read_text(encoding='utf-8')
        self.assertIn('showRuns(data.running)', script)

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
