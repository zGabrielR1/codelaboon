"""RC64: Hermes provider, Hermes-style continuous tasks, hermetic smoke."""
import base64
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from codelaboon import hermes_auth, task_notepad, watch as watch_module
from codelaboon import work, work_queue
from providers.hermes.hermes_provider import HermesProvider


def jwt(exp):
    def seg(data):
        return base64.urlsafe_b64encode(json.dumps(data).encode()).rstrip(b'=').decode()
    return f"{seg({'alg': 'none'})}.{seg({'exp': exp})}.sig"


class HermesProviderTests(unittest.TestCase):
    def test_credential_precedence_and_account_base(self):
        provider = HermesProvider('explicit-key', base_url='http://custom.example/v1')
        self.assertEqual(provider.credential(), 'explicit-key')
        self.assertEqual(provider._effective_base('configured'), 'http://custom.example/v1')
        account = HermesProvider('', base_url='http://custom.example/v1')
        with patch('codelaboon.hermes_auth.token', return_value='account-tok'):
            self.assertEqual(account.credential(), 'account-tok')
            self.assertEqual(account._effective_base('account'),
                             'https://inference-api.nousresearch.com/v1')

    def test_list_models_filters_embeddings(self):
        provider = HermesProvider('k')
        response = Mock(status_code=200)
        response.json.return_value = {'data': [{'id': 'a/b'}, {'id': 'cohere/embed-x'}, {'id': 'c/d'}]}
        with patch('providers.hermes.hermes_provider.requests.get', return_value=response):
            self.assertEqual(provider.list_models(), ['a/b', 'c/d'])

    def test_chat_posts_bearer_and_parses_content(self):
        provider = HermesProvider('k')
        response = Mock(status_code=200)
        response.json.return_value = {'choices': [{'message': {'content': 'hello'}}]}
        with patch('providers.hermes.hermes_provider.requests.post', return_value=response) as post:
            self.assertEqual(provider.chat('m1', [{'role': 'user', 'content': 'hi'}]), 'hello')
        self.assertEqual(post.call_args.kwargs['headers']['Authorization'], 'Bearer k')
        self.assertIn('/chat/completions', post.call_args.args[0])

    def test_chat_requires_sign_in(self):
        provider = HermesProvider('')
        with patch.dict(os.environ, HERMES_API_KEY='', NOUS_API_KEY=''):
            with patch('codelaboon.hermes_auth.token', return_value=''):
                with self.assertRaisesRegex(ValueError, 'not signed in'):
                    provider.chat('m1', [])


class HermesAuthTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        env = patch.dict(os.environ, HOME=str(self.root / 'home'), USERPROFILE=str(self.root / 'home'),
                         CODELABOON_CONFIG_DIR=str(self.root / 'config'))
        env.start(); self.addCleanup(env.stop)
        (self.root / 'home').mkdir(parents=True, exist_ok=True)

    def write_store(self, nous):
        path = self.root / 'home/.hermes/auth.json'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({'providers': {'nous': nous}}), encoding='utf-8')

    def test_store_import_prefers_unexpired_agent_key_readonly(self):
        future = time.time() + 3600
        self.write_store({'agent_key': jwt(future), 'agent_key_expires_at': '',
                          'access_token': jwt(future), 'expires_at': ''})
        self.assertEqual(hermes_auth.hermes_store_token().split('.')[0], jwt(future).split('.')[0])
        self.write_store({'agent_key': jwt(10), 'agent_key_expires_at': jwt(10),
                          'access_token': jwt(future), 'expires_at': jwt(future)})
        self.assertTrue(hermes_auth.hermes_store_token())

    def test_store_import_expired_is_none(self):
        self.write_store({'agent_key': jwt(10), 'access_token': jwt(10), 'expires_at': jwt(10)})
        self.assertIsNone(hermes_auth.hermes_store_token())

    def test_refresh_posts_grant_and_saves_session(self):
        session = {'refresh_token': 'r1', 'access_token': jwt(10), 'expires_at': 10}
        response = Mock(status_code=200)
        fresh = jwt(int(time.time()) + 3600)
        response.json.return_value = {'access_token': fresh, 'refresh_token': 'r2', 'expires_in': 3600}
        with patch('codelaboon.hermes_auth.requests.post', return_value=response) as post:
            self.assertEqual(hermes_auth.refresh_session(session), fresh)
        self.assertEqual(post.call_args.kwargs['headers']['x-nous-refresh-token'], 'r1')
        self.assertEqual(post.call_args.kwargs['data']['grant_type'], 'refresh_token')
        self.assertEqual(hermes_auth.load_session()['refresh_token'], 'r2')

    def test_device_login_polls_and_saves(self):
        device = Mock(status_code=200)
        have_code = {'device_code': 'dc', 'user_code': 'ABCD', 'verification_uri': 'https://portal.test/verify',
                     'expires_in': 600, 'interval': 0}
        device.json.return_value = have_code
        pending = Mock(status_code=400); pending.json.return_value = {'error': 'authorization_pending'}
        granted = Mock(status_code=200)
        granted.json.return_value = {'access_token': jwt(int(time.time()) + 3600), 'refresh_token': 'rr'}
        reported = []
        with patch('codelaboon.hermes_auth.requests.post', side_effect=[device, pending, granted]), \
                patch('codelaboon.hermes_auth.webbrowser.open', return_value=True), \
                patch('codelaboon.hermes_auth.time.sleep', return_value=None):
            hermes_auth.login(report=reported.append)
        self.assertIn('https://portal.test/verify', reported)
        self.assertEqual(hermes_auth.load_session()['refresh_token'], 'rr')


class QueueGates(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def task(self, **extra):
        return {'id': 't1', 'project': '.', 'prompt': 'x', 'verify_argv': [], **extra}

    def test_ready_dependencies_blocked_scheduled_review(self):
        root, task = self.root, self.task()
        self.assertTrue(work_queue.ready(task, {}, root, now=1000))
        dep = self.task(id='t2', depends_on=['t1'])
        self.assertFalse(work_queue.ready(dep, {}, root, now=1000))
        self.assertTrue(work_queue.ready(dep, {'done': ['t1']}, root, now=1000))
        control = work_queue.controls(root, 't1')
        control.mkdir(parents=True)
        (control / 'BLOCKED').touch()
        self.assertFalse(work_queue.ready(task, {}, root, now=1000))
        (control / 'BLOCKED').unlink()
        (control / 'SCHEDULED.json').write_text(json.dumps({'at': 2000}))
        self.assertFalse(work_queue.ready(task, {}, root, now=1000))
        self.assertTrue(work_queue.ready(task, {}, root, now=2000))
        self.assertFalse(work_queue.ready(task, {'review': {'t1': {}}}, root, now=3000))

    def test_validate_rejects_self_dependency(self):
        with self.assertRaisesRegex(ValueError, 'itself'):
            work_queue.validate_inbox_task(self.task(depends_on=['t1'], verify_argv=[['true']]))

    def test_record_cycle_success_review_and_done(self):
        state = {}
        task = self.task(review_required=True, swarm={'cycles': 0})
        self.assertEqual(work_queue.record_cycle_success(state, task), 'review')
        self.assertIn('t1', state['review'])
        self.assertNotIn('t1', state.get('done', []))
        state2 = {}
        self.assertEqual(work_queue.record_cycle_success(state2, self.task(swarm={'cycles': 1})), 'done')
        self.assertIn('t1', state2['done'])

    def test_consume_reviews_approve_and_changes(self):
        root = self.root
        control = work_queue.controls(root, 't1')
        control.mkdir(parents=True)
        state = {'review': {'t1': {'cycle': 1}}, 'done': [], 'plans': {'t1': 'p'}, 'next_run': {}}
        (control / 'REVIEW_APPROVE').touch()
        self.assertTrue(work_queue.consume_reviews(root, {'t1': self.task()}, state))
        self.assertIn('t1', state['done'])
        self.assertNotIn('t1', state['review'])
        state = {'review': {'t1': {'cycle': 1}}, 'done': [], 'plans': {'t1': 'p'}, 'next_run': {}}
        (control / 'REVIEW_CHANGES.json').write_text(json.dumps({'message': 'fix the edge case'}))
        self.assertTrue(work_queue.consume_reviews(root, {'t1': self.task()}, state))
        self.assertNotIn('t1', state['review'])
        self.assertEqual(state['corrections']['t1'], 'fix the edge case')

    def test_reclaim_stale_running_attempt(self):
        attempt = self.root / 'attempt1'
        attempt.mkdir()
        old = time.time() - 1000
        (attempt / 'result.json').write_text(json.dumps(
            {'task': 't1', 'status': 'running', 'started': old}), encoding='utf-8')
        (attempt / 'heartbeat').touch()
        os.utime(attempt / 'heartbeat', (old, old))
        state = {}
        self.assertTrue(work_queue.reclaim_stale(self.root, state, now=time.time()))
        record = json.loads((attempt / 'result.json').read_text())
        self.assertEqual((record['status'], record['failure_kind']), ('failed', 'interrupted'))
        self.assertEqual(state['last_attempts']['t1'], str(attempt))
        # Fresh heartbeat is left alone.
        (attempt / 'result.json').write_text(json.dumps(
            {'task': 't1', 'status': 'running', 'started': time.time()}), encoding='utf-8')
        (attempt / 'heartbeat').touch()
        self.assertFalse(work_queue.reclaim_stale(self.root, {}, now=time.time()))


class NotepadAndHeartbeat(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        env = patch.dict(os.environ, CODELABOON_CONFIG_DIR=str(self.root / 'config'),
                         CODELABOON_DATA_DIR=str(self.root / 'data'), HOME=str(self.root / 'home'))
        env.start(); self.addCleanup(env.stop)
        (self.root / 'home').mkdir(parents=True, exist_ok=True)

    def test_notepad_crud_and_prompt_section(self):
        task_notepad.set_key(self.root, 't1', 'decision', 'use sqlite')
        self.assertEqual(task_notepad.read(self.root, 't1'), {'decision': 'use sqlite'})
        section = task_notepad.prompt_section(self.root, 't1')
        self.assertIn('Durable task notepad', section)
        self.assertIn('"use sqlite"', section)
        task_notepad.delete_key(self.root, 't1', 'decision')
        self.assertEqual(task_notepad.read(self.root, 't1'), {})
        with self.assertRaises(ValueError):
            task_notepad.set_key(self.root, 't1', 'k', 'x' * 9000)

    def test_task_api_notepad_roundtrip(self):
        from codelaboon import task_api
        work.initialize()
        identity = work.add(self.root, 'do a thing', [['true']])
        result = task_api.notepad(identity, {'op': 'set', 'key': 'note', 'value': 'hello'})
        self.assertEqual(result['values']['note'], 'hello')
        self.assertEqual(task_api.notepad(identity, {'op': 'get', 'key': 'note'})['value'], 'hello')

    def test_execute_touches_heartbeat(self):
        heartbeat = self.root / 'attempt' / 'heartbeat'
        output = self.root / 'attempt' / 'output.log'
        output.parent.mkdir(parents=True, exist_ok=True)
        code = watch_module.execute([sys.executable, '-c', 'import time; time.sleep(0.3)'],
                                     self.root, output, 30, heartbeat=heartbeat)
        self.assertEqual(code, 0)
        self.assertTrue(heartbeat.exists())
        (self.root / 'attempt' / 'heartbeat.stop').touch()


class SmokeHermetic(unittest.TestCase):
    def test_fixture_disables_update_check_and_reply_waits_longer(self):
        root = Path(__file__).resolve().parent.parent
        self.assertIn('CODELABOON_UPDATE_CHECK="0"', (root / 'scripts/native_fixture.py').read_text())
        smoke = (root / 'scripts/smoke_ui.py').read_text()
        self.assertIn('CODELABOON_UPDATE_CHECK=0', smoke)
        self.assertIn('timeout=120', smoke)


class HermesEngineTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        env = patch.dict(os.environ, HOME=str(self.root / 'home'), USERPROFILE=str(self.root / 'home'),
                         CODELABOON_CONFIG_DIR=str(self.root / 'config'),
                         CODELABOON_NATIVE_DIR=str(self.root / 'native'))
        env.start(); self.addCleanup(env.stop)
        (self.root / 'home/.hermes').mkdir(parents=True)
        (self.root / 'home/.hermes/auth.json').write_text('{"providers": {}}', encoding='utf-8')
        (self.root / 'home/.hermes/config.yaml').write_text(
            'model:\n  default: "some/free-model"\n  provider: nous\n', encoding='utf-8')

    def test_command_and_catalog(self):
        from codelaboon import engine_tasks
        with tempfile.TemporaryDirectory() as directory:
            prompt = Path(directory) / 'task.txt'
            prompt.write_text('do it', encoding='utf-8')
            self.assertEqual(engine_tasks.command('hermes', 'free', prompt), ['-z', 'do it'])
        with patch('codelaboon.external_engines.managed_executable', return_value=None), \
                patch('codelaboon.external_engines.existing_binary', return_value='/bin/hermes'), \
                patch.object(engine_tasks.shutil, 'which', return_value=None):
            rows = {row['id']: row for row in engine_tasks.catalog()}
        self.assertTrue(rows['hermes']['installed'])
        self.assertEqual(rows['hermes']['prepare_command'], 'hermes portal login')

    def test_launch_seeds_profile_and_passes_model(self):
        from codelaboon import hermes_engine
        captured = {}
        def fake_call(command, cwd=None, env=None):
            captured['command'], captured['env'] = command, env
            return 0
        with patch.dict(os.environ, CODELABOON_TASK_MODEL='free'), \
                patch.object(hermes_engine.subprocess, 'call', side_effect=fake_call):
            self.assertEqual(hermes_engine.launch('/bin/hermes', ['-z', 'hi']), 0)
        home = self.root / 'native/hermes'
        self.assertEqual(captured['env']['HERMES_HOME'], str(home))
        self.assertIn('-m', captured['command'])
        self.assertIn('some/free-model', captured['command'])
        self.assertTrue((home / 'auth.json').is_symlink() or (home / 'auth.json').exists())
        self.assertIn('provider: nous', (home / 'config.yaml').read_text(encoding='utf-8'))

    def test_native_tui_routes_to_hermes_engine(self):
        from codelaboon import native_tui
        with patch('codelaboon.skills.ensure_engine_skill', return_value=[]), \
                patch('codelaboon.hermes_engine.resolve_binary', return_value='/bin/hermes'), \
                patch('codelaboon.hermes_engine.launch', return_value=7) as launch:
            self.assertEqual(native_tui.launch('hermes', ['-z', 'hi']), 7)
        launch.assert_called_once_with('/bin/hermes', ['-z', 'hi'], 'coding', False)


if __name__ == '__main__':
    unittest.main()
