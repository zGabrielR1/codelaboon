import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import antigravity_engine


class AntigravitySettingsTests(unittest.TestCase):
    def test_the_settings_file_holds_only_what_agy_accepts(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        with patch.dict(os.environ, CODELABOON_CONFIG_DIR=folder.name), \
                patch.object(antigravity_engine, 'home', return_value=Path(folder.name)), \
                patch.object(antigravity_engine.subprocess, 'call', return_value=0) as call:
            antigravity_engine.launch('agy', ['-p', 'hi'], 'coding', False,
                                      [{'id': 'mock/g', 'api': 'google'}], 'http://127.0.0.1:1/v1', 't')
        command = call.call_args.args[0]
        written = json.loads(Path(command[command.index('--settings') + 1]).read_text(encoding='utf-8'))
        self.assertEqual(set(written), {'modelProvider', 'model', 'customModelsConfig'})


if __name__ == '__main__':
    unittest.main()
