"""RC60: one-step session handoff, reusable engine installations, antigravity."""
import contextlib
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from codelaboon import antigravity_engine, engine_tasks, external_engines as ext
from codelaboon import native_tui, runtime_management as runtime
from codelaboon import session_transfer as transfer


def codex_doc():
    return transfer.decode('opencode', {
        'info': {'id': 'ses_original', 'directory': '/project', 'title': 'Work'},
        'messages': [
            {'info': {'role': 'user'}, 'parts': [{'type': 'text', 'text': 'Preserve nonce Z9'}]},
            {'info': {'role': 'assistant'}, 'parts': [{'type': 'text', 'text': 'Implemented Z9'}]},
        ]}, 'fixture')


class SessionHandoff(unittest.TestCase):
    def test_import_positional_shorthand(self):
        out = io.StringIO()
        with patch.object(transfer, 'read_source', return_value=codex_doc()) as read, \
                patch.object(transfer, 'save', return_value='universal1'), \
                contextlib.redirect_stdout(out):
            transfer.main(['import', 'codex', 'native-1'])
        self.assertEqual(out.getvalue().strip(), 'universal1')
        read.assert_called_once_with('codex', 'native-1', None)

    def test_open_imports_native_id_and_resumes_universal(self):
        out = io.StringIO()
        with patch.object(transfer, 'load', side_effect=ValueError('unknown')), \
                patch.object(transfer, 'read_source', return_value=codex_doc()), \
                patch.object(transfer, 'save', return_value='universal1'), \
                patch.object(transfer, 'resume', return_value=0) as resume, \
                contextlib.redirect_stdout(out):
            with self.assertRaises(SystemExit) as raised:
                transfer.main(['open', 'native-1', '--from', 'codex', '--engine', 'opencode'])
        self.assertEqual(raised.exception.code, 0)
        self.assertIn('Universal ID: universal1', out.getvalue())
        resume.assert_called_once_with('universal1', 'opencode', None, None, 'free')

    def test_resume_native_id_without_from_shows_the_fix(self):
        err = io.StringIO()
        with patch.object(transfer, 'load', side_effect=ValueError('Unknown universal session ID: x')):
            with contextlib.redirect_stderr(err):
                with self.assertRaises(SystemExit) as raised:
                    transfer.main(['resume', 'native-1'])
        self.assertEqual(raised.exception.code, 1)
        self.assertIn('Unknown universal session ID', err.getvalue())

    def test_load_error_teaches_open_command(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, CODELABOON_DATA_DIR=directory):
                with self.assertRaisesRegex(ValueError, 'sessions open'):
                    transfer.load('missing')

    def test_convert_positional_default_output_never_overwrites(self):
        with tempfile.TemporaryDirectory() as directory:
            sentinel = Path(directory) / 'opencode-session.json'
            sentinel.write_text('keep me', encoding='utf-8')
            previous = Path.cwd()
            os.chdir(directory)
            try:
                with patch.object(transfer, 'read_source', return_value=codex_doc()), \
                        patch('sys.stdout', new_callable=io.StringIO):
                    transfer.main(['convert', 'codex', 'native-1', 'opencode'])
            finally:
                os.chdir(previous)
            self.assertEqual(sentinel.read_text(encoding='utf-8'), 'keep me')
            created = Path(directory) / 'opencode-session-2.json'
            self.assertTrue(created.is_file())
            messages = transfer.decode('opencode', json.loads(created.read_text()), 'x')['messages']
            self.assertEqual([m['content'] for m in messages], ['Preserve nonce Z9', 'Implemented Z9'])

    def test_export_from_native_source_without_library(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'out.json'
            with patch.object(transfer, 'read_source', return_value=codex_doc()), \
                    patch('sys.stdout', new_callable=io.StringIO):
                transfer.main(['export', 'native-1', '--from', 'codex', '--engine', 'opencode',
                               '--output', str(output)])
            self.assertTrue(output.is_file())
            messages = transfer.decode('opencode', json.loads(output.read_text()), 'x')['messages']
            self.assertEqual(messages[0]['content'], 'Preserve nonce Z9')


class OpenCodeV2Sessions(unittest.TestCase):
    def test_v2_encode_decode_roundtrip(self):
        identity, value = transfer.encode(codex_doc(), 'opencode', '/project', 'codelaboon/free',
                                          opencode_format='v2')
        self.assertTrue(identity.startswith('ses_'))
        self.assertEqual(value['info']['location'], {'directory': str(Path('/project').resolve())})
        self.assertEqual(value['messages'][0]['type'], 'user')
        self.assertEqual(value['messages'][1]['content'], [{'type': 'text', 'text': 'Implemented Z9'}])
        back = transfer.decode('opencode', value, 'x')
        self.assertEqual(back['origin']['native_id'], identity)
        self.assertEqual([m['content'] for m in back['messages']],
                         ['Preserve nonce Z9', 'Implemented Z9'])

    def test_v2_database_reads_typed_messages(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'opencode.db'
            db = sqlite3.connect(path)
            db.execute('CREATE TABLE session_v2 (id TEXT, directory TEXT, title TEXT)')
            db.execute('CREATE TABLE session_message (id TEXT, session_id TEXT, type TEXT, seq INTEGER, time_created INTEGER, data TEXT)')
            db.execute("INSERT INTO session_v2 VALUES ('ses_v2', '/work', 'Title')")
            db.execute("INSERT INTO session_message VALUES ('m1','ses_v2','user',0,1,?)",
                       (json.dumps({'id': 'm1', 'time': {'created': 1}, 'text': 'hi', 'files': []}),))
            db.execute("INSERT INTO session_message VALUES ('m2','ses_v2','assistant',1,2,?)",
                       (json.dumps({'id': 'm2', 'time': {'created': 2},
                                    'content': [{'type': 'text', 'text': 'hello'}]}),))
            db.commit(); db.close()
            docs = list(transfer.from_database('opencode', path, 'ses_v2'))
            self.assertEqual(len(docs), 1)
            self.assertEqual(docs[0]['cwd'], '/work')
            self.assertEqual([m['content'] for m in docs[0]['messages']], ['hi', 'hello'])

    def test_format_follows_installed_major(self):
        with patch('codelaboon.external_engines.resolved_binary', return_value=('/bin/opencode', (2, 4, 5))):
            self.assertEqual(transfer.opencode_format(), 'v2')
        with patch('codelaboon.external_engines.resolved_binary', return_value=('/bin/opencode', (1, 2, 27))):
            self.assertEqual(transfer.opencode_format(), 'v1')
        self.assertEqual(transfer.opencode_format('v1'), 'v1')


class BinaryResolution(unittest.TestCase):
    def test_version_parsing(self):
        self.assertEqual(ext.version_tuple('opencode v2.4.5'), (2, 4, 5))
        self.assertIsNone(ext.version_tuple('no version here'))
        with patch.object(ext.subprocess, 'check_output', return_value='1.2.27\n'):
            self.assertEqual(ext.executable_version('/bin/opencode'), (1, 2, 27))

    def test_env_override_wins(self):
        with tempfile.TemporaryDirectory() as directory:
            fake = Path(directory) / 'opencode'
            fake.write_text('x', encoding='utf-8')
            with patch.dict(os.environ, CODELABOON_OPENCODE_BIN=str(fake)), \
                    patch.object(ext, 'executable_version', return_value=(2, 4, 5)), \
                    patch.object(ext.shutil, 'which', return_value=None):
                self.assertEqual(ext.resolved_binary('opencode'), (str(fake.resolve()), (2, 4, 5)))

    def test_opencode_asset_names(self):
        with patch.object(ext.platform, 'system', return_value='Linux'), \
                patch.object(ext.platform, 'machine', return_value='x86_64'), \
                patch.object(ext.platform, 'libc_ver', return_value=('glibc', '2.35')):
            self.assertEqual(ext.opencode_asset(), 'opencode-linux-x64-baseline.tar.gz')
        with patch.object(ext.platform, 'system', return_value='Darwin'), \
                patch.object(ext.platform, 'machine', return_value='arm64'):
            self.assertEqual(ext.opencode_asset(), 'opencode-darwin-arm64.zip')

    def test_binary_argument_adaptation(self):
        project = Path('/work')
        self.assertEqual(native_tui._opencode_binary_args((2, 4, 5), ['import', '/tmp/s.json'], project),
                         ['--standalone', 'session', 'import', '/tmp/s.json'])
        self.assertEqual(native_tui._opencode_binary_args((1, 2, 27), ['import', '/tmp/s.json'], project),
                         ['import', '/tmp/s.json'])
        self.assertEqual(native_tui._opencode_binary_args((2, 4, 5), ['--session', 'ses_x', '--model', 'codelaboon/free'], project),
                         ['--standalone', str(project), '--session', 'ses_x'])
        self.assertEqual(native_tui._opencode_binary_args((1, 2, 27), ['--session', 'ses_x', '--model', 'codelaboon/free'], project),
                         [str(project), '--session', 'ses_x', '--model', 'codelaboon/free'])


class AntigravityEngine(unittest.TestCase):
    ROWS = [{'id': 'free', 'name': 'free (Auto)', 'api': 'chat'},
            {'id': 'gemini/gemini-2.5-flash', 'name': 'Flash', 'api': 'google'}]

    def test_settings_only_google_lane(self):
        value = antigravity_engine.settings(self.ROWS, 'gemini/gemini-2.5-flash')
        self.assertEqual(value['modelProvider'], 'gemini')
        self.assertEqual(value['customModelsConfig']['customModels'], {
            'codelaboon/gemini/gemini-2.5-flash': {
                'apiProvider': 'API_PROVIDER_GOOGLE_GEMINI',
                'modelName': 'gemini/gemini-2.5-flash'}})

    def test_default_model_honours_task_model_and_requires_google_lane(self):
        with patch.dict(os.environ, CODELABOON_TASK_MODEL='gemini/gemini-2.5-flash'):
            self.assertEqual(antigravity_engine.default_model(self.ROWS, False), 'gemini/gemini-2.5-flash')
        with self.assertRaisesRegex(RuntimeError, 'Gemini-protocol'):
            antigravity_engine.default_model([self.ROWS[0]], False)

    def test_launch_writes_overlay_and_gateway_env(self):
        with tempfile.TemporaryDirectory() as directory:
            captured = {}
            def fake_call(command, cwd=None, env=None):
                captured['command'], captured['env'] = command, env
                return 0
            with patch('codelaboon.antigravity_engine.home', return_value=Path(directory)), \
                    patch.object(antigravity_engine.subprocess, 'call', side_effect=fake_call):
                self.assertEqual(antigravity_engine.launch(
                    '/bin/agy', [], 'coding', False, self.ROWS, 'http://127.0.0.1:9999/v1', 'tok'), 0)
            command = captured['command']
            self.assertEqual(command[:3], ['/bin/agy', '--settings', command[2]])
            self.assertIn('--model', command)
            written = json.loads(Path(command[2]).read_text(encoding='utf-8'))
            self.assertEqual(written['modelProvider'], 'gemini')
            self.assertEqual(captured['env']['GOOGLE_GEMINI_BASE_URL'], 'http://127.0.0.1:9999')
            self.assertEqual(captured['env']['GEMINI_API_KEY'], 'tok')

    def test_plain_subcommands_skip_gateway(self):
        with patch.object(antigravity_engine.subprocess, 'call', return_value=0) as call:
            antigravity_engine.launch('/bin/agy', ['conversations', 'list'], 'coding', False, [], '', '')
        self.assertEqual(call.call_args.args[0], ['/bin/agy', 'conversations', 'list'])

    def test_stable_channel_and_manifest_validation(self):
        self.assertIsNone(ext.pinned_version('antigravity'))
        with patch.object(ext, '_antigravity_manifest', return_value={'version': '1.5.25'}):
            self.assertEqual(ext.stable_version('antigravity'), '1.5.25')
        bad = {'version': '1.5.25', 'url': 'https://evil.example/a.tar.gz', 'sha512': 'a' * 128}
        with patch.object(ext, 'metadata', return_value=bad):
            with self.assertRaisesRegex(RuntimeError, 'host/path'):
                ext._antigravity_manifest()

    def test_task_engine_protocol(self):
        self.assertIn('antigravity', engine_tasks.ENGINES)
        with tempfile.TemporaryDirectory() as directory:
            prompt = Path(directory) / 'task.txt'
            prompt.write_text('do it', encoding='utf-8')
            self.assertEqual(engine_tasks.command('antigravity', 'free', prompt), ['-p', 'do it'])


class EngineUpdates(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        env = patch.dict(os.environ, CODELABOON_CONFIG_DIR=str(self.root / 'config'))
        env.start(); self.addCleanup(env.stop)

    def test_outdated_source_pin_is_refreshed_and_legacy_removed(self):
        from codelaboon.engine_assets import record
        current = self.root / 'config/runtime' / ('opencode-' + record('opencode')['sha256'][:16])
        current.mkdir(parents=True)
        legacy = self.root / 'config/runtime/opencode-deadbeefdeadbeef'
        legacy.mkdir(parents=True)
        (legacy / 'stale.txt').write_text('x', encoding='utf-8')
        rows = [{'engine': 'opencode', 'state': 'not_installed'},
                {'engine': 'opencode', 'state': 'ready', 'version': '1.2.27'}]
        with patch.object(runtime, 'inspect', side_effect=rows), \
                patch('codelaboon.native_tui.setup') as setup:
            result = runtime._update_source('opencode', None)
        setup.assert_called_once_with('opencode')
        self.assertEqual(result['action'], 'updated')
        self.assertFalse(legacy.exists())

    def test_absent_source_runtime_stays_lazy(self):
        with patch.object(runtime, 'inspect', return_value={'engine': 'omp', 'state': 'not_installed'}), \
                patch.object(runtime, 'legacy_source_dirs', return_value=[]), \
                patch('codelaboon.native_tui.setup') as setup:
            result = runtime._update_source('omp', None)
        setup.assert_not_called()
        self.assertEqual(result['state'], 'not_installed')

    def test_managed_update_only_when_version_moved(self):
        managed_old = {'version': '1.0.0', 'executable': Path('/x/opencode')}
        managed_new = {'version': '2.0.0', 'executable': Path('/y/opencode')}
        with patch.object(ext, 'current_managed', side_effect=[managed_old, managed_new]), \
                patch.object(ext, 'stable_version', return_value='2.0.0'), \
                patch.object(ext, 'setup', return_value=Path('/y/opencode')) as setup, \
                patch.object(ext, 'cleanup_managed') as cleanup:
            result = runtime._update_managed('opencode', None)
        setup.assert_called_once_with('opencode')
        cleanup.assert_called_once()
        self.assertEqual((result['from_version'], result['to_version']), ('1.0.0', '2.0.0'))
        with patch.object(ext, 'current_managed', return_value=managed_new), \
                patch.object(ext, 'stable_version', return_value='2.0.0'), \
                patch.object(ext, 'setup') as setup:
            self.assertEqual(runtime._update_managed('opencode', None)['action'], 'current')
            setup.assert_not_called()

    def test_system_opencode_is_kept_not_downloaded(self):
        with patch.object(ext, 'existing_binary', return_value='/usr/bin/opencode'), \
                patch.object(ext, 'current_managed', return_value=None), \
                patch.object(ext, 'setup') as setup:
            rows = runtime.update_installed(['opencode'])
        setup.assert_not_called()
        self.assertEqual(rows[0]['action'], 'kept')

    def test_system_antigravity_self_updates(self):
        with patch.object(ext, 'existing_binary', return_value='/home/u/.local/bin/agy'), \
                patch.object(ext, 'current_managed', return_value=None), \
                patch.object(ext, 'executable_version', return_value=(1, 6, 0)), \
                patch.object(runtime.subprocess, 'run', return_value=Mock(returncode=0)) as run:
            rows = runtime.update_installed(['antigravity'])
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0], ['/home/u/.local/bin/agy', 'update'])
        self.assertEqual(rows[0]['action'], 'updated')

    def test_status_reports_system_antigravity(self):
        with patch.object(ext, 'current_managed', return_value=None), \
                patch.object(ext, 'existing_binary', return_value='/home/u/.local/bin/agy'), \
                patch.object(ext, 'executable_version', return_value=(1, 5, 25)):
            row = runtime.engine_status('antigravity')
        self.assertEqual((row['state'], row['version']), ('system', '1.5.25'))

    def test_update_without_engine_update_skips_refresh_flag(self):
        with patch('codelaboon.install.installation_python', return_value=('python', self.root)), \
                patch.object(runtime.subprocess, 'call', return_value=0) as call:
            # finish_runtime_update lives in codelaboon.update; drive it through there.
            from codelaboon import update as update_module
            with patch.object(update_module.subprocess, 'call', return_value=0) as update_call:
                self.assertTrue(update_module.finish_runtime_update(self.root, False, 'opencode', True, False))
                self.assertNotIn('--update-installed', update_call.call_args.args[0])
            call.assert_not_called()


class BundledManifest(unittest.TestCase):
    def test_versions_recorded_for_status_and_bump_tooling(self):
        manifest = json.loads((Path(__file__).resolve().parent.parent
                               / 'codelaboon/_vendor/engines.json').read_text())['engines']
        for engine in ('opencode', 'omp'):
            self.assertEqual(len(manifest[engine]['sha256']), 64)
            self.assertTrue(manifest[engine]['version'])
            self.assertEqual(len(manifest[engine]['revision']), 40)
            self.assertTrue(manifest[engine]['repository'].startswith('https://github.com/'))


if __name__ == '__main__':
    unittest.main()
