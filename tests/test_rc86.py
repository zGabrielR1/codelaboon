"""RC86: task model picker and prompt/log improvements."""
import unittest
from unittest import mock

from codelaboon import __version__
from tests.release_version import VERSION


class TaskModelChoicesTests(unittest.TestCase):
    def test_model_choices_includes_opencode_models(self):
        from codelaboon import task_api

        class P:
            models = ['m1']
            model_names = {'m1': 'Model One'}

        cli = mock.Mock()
        cli.providers = {'prov': P()}
        with mock.patch.object(task_api, '_opencode_models', return_value=[{'id': 'opencode/iceman-free', 'kind': 'opencode', 'provider': 'opencode'}]):
            rows = task_api.model_choices(cli, 'opencode')['models']
        ids = [r['id'] for r in rows]
        self.assertIn('free', ids)
        self.assertIn('prov/m1', ids)
        self.assertIn('opencode/iceman-free', ids)

    def test_prompt_section_is_capped(self):
        from codelaboon import task_notepad
        root = mock.Mock()
        with mock.patch.object(task_notepad, 'read', return_value={f'k{i}': 'x'*500 for i in range(50)}):
            text = task_notepad.prompt_section(root, 't1', max_chars=800)
        self.assertLessEqual(len(text), 900)
        self.assertIn('truncated', text)


class VersionTests(unittest.TestCase):
    def test_version(self):
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        self.assertEqual(__version__, VERSION)
        self.assertTrue((root / 'RELEASE-RC90.md').is_file())


if __name__ == '__main__':
    unittest.main()
