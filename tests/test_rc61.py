"""RC61: distinct engine disable/remove and the engine-aware harness skill."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from codelaboon import engine_tasks, external_engines as ext, native_tui
from codelaboon import runtime_management as runtime
from codelaboon import skills as skills_module


class EngineStateBase(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        env = patch.dict(os.environ, CODELABOON_CONFIG_DIR=str(self.root / 'config'),
                         CODELABOON_DATA_DIR=str(self.root / 'data'), HOME=str(self.root / 'home'),
                         USERPROFILE=str(self.root / 'home'))
        env.start(); self.addCleanup(env.stop)
        (self.root / 'home').mkdir(parents=True, exist_ok=True)


class DisableEnable(EngineStateBase):
    def test_disable_persists_and_enable_restores(self):
        self.assertTrue(runtime.is_enabled('kilo'))
        runtime.set_enabled('kilo', False)
        self.assertFalse(runtime.is_enabled('kilo'))
        saved = json.loads((self.root / 'config/engine-state.json').read_text())
        self.assertEqual(saved['disabled'], ['kilo'])
        runtime.set_enabled('kilo', True)
        self.assertTrue(runtime.is_enabled('kilo'))

    def test_env_override_adds_without_rewriting_file(self):
        with patch.dict(os.environ, CODELABOON_DISABLED_ENGINES='crush, kilo'):
            self.assertEqual(runtime.disabled_engines(), {'crush', 'kilo'})
            runtime.set_enabled('kilo', True)
            self.assertFalse(runtime.is_enabled('kilo'))  # env still wins
        self.assertTrue(runtime.is_enabled('kilo'))

    def test_status_short_circuits_disabled_and_reports_capabilities(self):
        runtime.set_enabled('kilo', False)
        with patch.object(ext, 'resolved_binary', side_effect=AssertionError('must not probe')):
            row = runtime.engine_status('kilo')
        self.assertEqual((row['state'], row['enabled']), ('disabled', False))
        self.assertEqual(row['launch_command'], 'codelaboon kilo')
        self.assertTrue(row['task_engine'])
        self.assertTrue(row['session_library'])
        antigravity = runtime.engine_status('antigravity')
        self.assertTrue(antigravity['task_engine'])
        self.assertFalse(antigravity['session_library'])

    def test_launch_and_setup_refuse_disabled_engine(self):
        runtime.set_enabled('kilo', False)
        with self.assertRaisesRegex(RuntimeError, 'runtime enable'):
            native_tui.launch('kilo', [])
        with self.assertRaisesRegex(RuntimeError, 'runtime enable'):
            native_tui.setup('kilo')

    def test_update_skips_disabled_engine(self):
        runtime.set_enabled('crush', False)
        with patch.object(ext, 'setup') as setup:
            rows = runtime.update_installed(['crush'])
        setup.assert_not_called()
        self.assertEqual(rows[0]['state'], 'disabled')

    def test_task_catalog_marks_disabled_not_installed(self):
        runtime.set_enabled('kilo', False)
        with patch.object(ext, 'managed_executable', return_value=None), \
                patch.object(ext, 'existing_binary', return_value=None), \
                patch.object(engine_tasks.shutil, 'which', return_value=None):
            rows = {row['id']: row for row in engine_tasks.catalog()}
        self.assertFalse(rows['kilo']['enabled'])
        self.assertFalse(rows['kilo']['installed'])
        self.assertTrue(rows['omp']['enabled'])


class RemoveEngine(EngineStateBase):
    def test_remove_managed_keeps_engine_enabled(self):
        root = self.root / 'config/runtime/native-clis/kilo/7.8.27-linux-x64/bin'
        root.mkdir(parents=True)
        (root / 'kilo').write_bytes(b'x' * 2048)
        (self.root / 'config/runtime/native-clis/kilo/current.json').write_text('{}')
        with patch.object(ext, 'existing_binary', return_value=None), \
                patch.object(ext, 'current_managed', return_value=None):
            result = runtime.remove_engine('kilo')
        self.assertFalse((self.root / 'config/runtime/native-clis/kilo').exists())
        self.assertGreater(result['freed_bytes'], 0)
        self.assertTrue(result['enabled'])
        self.assertTrue(runtime.is_enabled('kilo'))

    def test_remove_vendored_source_dirs(self):
        from codelaboon.engine_assets import record
        current = self.root / 'config/runtime' / ('oh-my-pi-' + record('omp')['sha256'][:16])
        legacy = self.root / 'config/runtime/oh-my-pi-deadbeef'
        for path in (current, legacy):
            path.mkdir(parents=True)
            (path / 'file').write_text('x', encoding='utf-8')
        with patch.object(ext, 'existing_binary', return_value=None), \
                patch.object(ext, 'current_managed', return_value=None):
            result = runtime.remove_engine('omp')
        self.assertFalse(current.exists())
        self.assertFalse(legacy.exists())
        self.assertEqual(len(result['removed']), 2)

    def test_system_binary_kept_unless_delete_system(self):
        binary = self.root / 'agy'
        binary.write_bytes(b'agy')
        with patch.object(ext, 'existing_binary', return_value=str(binary)), \
                patch.object(ext, 'current_managed', return_value=None):
            kept = runtime.remove_engine('antigravity')
            self.assertTrue(binary.exists())
            self.assertEqual(kept['kept_system_binary'], str(binary))
            gone = runtime.remove_engine('antigravity', delete_system=True)
        self.assertFalse(binary.exists())
        self.assertIn(str(binary), gone['removed'])

    def test_remove_does_not_disable(self):
        runtime.set_enabled('crush', False)
        with patch.object(ext, 'existing_binary', return_value=None), \
                patch.object(ext, 'current_managed', return_value=None):
            runtime.remove_engine('crush')
        self.assertFalse(runtime.is_enabled('crush'))  # still disabled, unchanged


class HarnessSkill(EngineStateBase):
    def test_install_skips_disabled_and_writes_catalog(self):
        runtime.set_enabled('crush', False)
        written = skills_module.install_skills()
        self.assertTrue(written)
        skill = self.root / 'home/.agents/skills/harness-framework/SKILL.md'
        self.assertTrue(skill.is_file())
        text = skill.read_text(encoding='utf-8')
        self.assertIn('codelaboon runtime status --json', text)
        self.assertIn('sessions open', text)
        self.assertIn('runtime enable', text)
        catalog = (skill.parent / 'ENGINES.md').read_text(encoding='utf-8')
        self.assertIn('| kilo | yes |', catalog)
        self.assertIn('| crush | no |', catalog)
        self.assertIn('| antigravity | yes |', catalog)
        # Disabled engine gets no private skill dir; enabled kilo does.
        self.assertFalse((self.root / 'config/crush/global/skills/harness-framework').exists())
        self.assertTrue((self.root / 'config/kilo/config/kilo/skills/harness-framework/SKILL.md').is_file())
        self.assertEqual(skills_module.install_skills(), [])  # idempotent

    def test_ensure_one_engine_and_remove(self):
        written = skills_module.ensure_engine_skill('omp')
        self.assertTrue(any('omp' in path for path in written))
        self.assertTrue((self.root / 'config/omp/skills/harness-framework/SKILL.md').is_file())
        removed = skills_module.remove_skills()
        self.assertTrue(removed)
        self.assertFalse((self.root / 'home/.agents/skills/harness-framework').exists())

    def test_shipped_skill_text(self):
        shipped = (Path(__file__).resolve().parent.parent
                   / 'codelaboon/skills/harness-framework/SKILL.md').read_text(encoding='utf-8')
        for needle in ('runtime status --json', 'task_engine', 'session_library',
                       'sessions open', 'Disable and remove are', 'observe'):
            self.assertIn(needle.lower(), shipped.lower())


if __name__ == '__main__':
    unittest.main()
