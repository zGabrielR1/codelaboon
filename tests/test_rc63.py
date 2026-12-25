"""RC63: launch-time update detection with background auto-update."""
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from codelaboon import cli, update as update_module


class UpdateCheckBase(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        env = patch.dict(os.environ, CODELABOON_CONFIG_DIR=str(self.root / 'config'))
        env.start(); self.addCleanup(env.stop)
        for key in ('CODELABOON_UPDATE_CHECK', 'CODELABOON_NO_AUTO_UPDATE', 'CODELABOON_AUTO_UPDATE',
                    'CODELABOON_UPDATE_INTERVAL_SECONDS'):
            os.environ.pop(key, None)


class CheckForUpdate(UpdateCheckBase):
    def test_fresh_cache_skips_fetch(self):
        update_module._write_cache('v9.9.9', when=int(time.time()))
        with patch.object(update_module, 'fetch_latest_tag', side_effect=AssertionError('must not fetch')):
            info = update_module.check_for_update()
        self.assertTrue(info['available'])
        self.assertEqual(info['latest_tag'], 'v9.9.9')

    def test_stale_cache_fetches_and_rewrites(self):
        update_module._write_cache('v1.0.0-rc.1', when=0)
        with patch.object(update_module, 'fetch_latest_tag', return_value='v1.0.0-rc.100'):
            info = update_module.check_for_update()
        self.assertEqual(info['latest_tag'], 'v1.0.0-rc.100')
        self.assertEqual(update_module._read_cache()['latest_tag'], 'v1.0.0-rc.100')

    def test_fetch_failure_falls_back_to_cache(self):
        update_module._write_cache('v1.0.0-rc.100', when=0)
        with patch.object(update_module, 'fetch_latest_tag', side_effect=RuntimeError('offline')):
            info = update_module.check_for_update(force=True)
        self.assertEqual(info['latest_tag'], 'v1.0.0-rc.100')

    def test_disabled_check_never_fetches(self):
        with patch.dict(os.environ, CODELABOON_UPDATE_CHECK='0'):
            with patch.object(update_module, 'fetch_latest_tag', side_effect=AssertionError('must not fetch')):
                info = update_module.check_for_update(force=True)
        self.assertFalse(info['enabled'])
        self.assertFalse(info['available'])

    def test_rc_ordering(self):
        from codelaboon.release_update import version as key
        self.assertLess(key('v1.0.0-rc.9'), key('v1.0.0-rc.10'))
        self.assertLess(key('1.0.0rc62'), key('1.0.0'))
        self.assertTrue(update_module._available('v1.0.0-rc.100', '1.0.0rc62'))
        self.assertFalse(update_module._available('v1.0.0-rc.62', '1.0.0rc62'))


class LaunchNotice(UpdateCheckBase):
    def test_notice_and_background_spawn_when_available(self):
        update_module._write_cache('v9.9.9', when=int(time.time()))
        err = io.StringIO()
        with patch.object(update_module, '_source_checkout', return_value=False), \
                patch.object(update_module.subprocess, 'Popen') as popen, patch('sys.stderr', err):
            update_module.launch_update_notice()
        self.assertIn('v9.9.9', err.getvalue())
        self.assertIn('background', err.getvalue())
        popen.assert_called_once()
        self.assertIn('--background', popen.call_args.args[0])

    def test_a_source_checkout_never_updates_the_installed_package(self):
        with patch.object(update_module, '_source_checkout', return_value=True), \
                patch.object(update_module.subprocess, 'Popen') as popen:
            self.assertFalse(update_module._spawn_background())
        popen.assert_not_called()

    def test_no_auto_update_still_notifies_without_spawn(self):
        update_module._write_cache('v9.9.9', when=int(time.time()))
        err = io.StringIO()
        with patch.dict(os.environ, CODELABOON_NO_AUTO_UPDATE='1'):
            with patch.object(update_module.subprocess, 'Popen') as popen, patch('sys.stderr', err):
                update_module.launch_update_notice()
        self.assertIn('codelaboon update', err.getvalue())
        popen.assert_not_called()

    def test_fresh_current_cache_spawns_nothing(self):
        update_module._write_cache('v1.0.0-rc.1', when=int(time.time()))
        with patch.object(update_module.subprocess, 'Popen') as popen:
            update_module.launch_update_notice()
        popen.assert_not_called()

    def test_running_lock_blocks_second_spawn(self):
        lock = update_module._lock_path()
        lock.parent.mkdir(parents=True, exist_ok=True)
        lock.write_text(json.dumps({'pid': os.getpid(), 'started_at': int(time.time())}), encoding='utf-8')
        self.assertTrue(update_module._update_running())
        with patch.object(update_module.subprocess, 'Popen') as popen:
            self.assertFalse(update_module._spawn_background())
            popen.assert_not_called()

    def test_check_disabled_is_silent(self):
        err = io.StringIO()
        with patch.dict(os.environ, CODELABOON_UPDATE_CHECK='0'):
            with patch.object(update_module.subprocess, 'Popen') as popen, patch('sys.stderr', err):
                self.assertIsNone(update_module.launch_update_notice())
            popen.assert_not_called()
        self.assertEqual(err.getvalue(), '')


class BackgroundAndCheck(UpdateCheckBase):
    def test_background_writes_lock_updates_and_cleans_up(self):
        seen = {}
        def fake_update(**kwargs):
            seen['lock_existed'] = update_module._lock_path().exists()
            return True
        with patch.object(update_module, 'check_for_update',
                          return_value={'available': True, 'latest_tag': 'v9.9.9'}), \
                patch.object(update_module, 'update', side_effect=fake_update):
            self.assertEqual(update_module._background_main(), 0)
        self.assertTrue(seen['lock_existed'])
        self.assertFalse(update_module._lock_path().exists())

    def test_print_check_exit_codes(self):
        with patch.object(update_module, 'check_for_update',
                          return_value={'enabled': True, 'latest_tag': 'v9.9.9',
                                        'available': True, 'current': '1.0.0rc62'}), \
                patch('sys.stdout', new_callable=io.StringIO) as out:
            self.assertEqual(update_module.print_check(), 2)
        self.assertIn('v9.9.9', out.getvalue())
        with patch.object(update_module, 'check_for_update',
                          return_value={'enabled': True, 'latest_tag': 'v1.0.0-rc.62',
                                        'available': False, 'current': '1.0.0rc62'}), \
                patch('sys.stdout', new_callable=io.StringIO):
            self.assertEqual(update_module.print_check(), 0)

    def test_cli_update_check_and_background_dispatch(self):
        with patch('sys.argv', ['codelaboon', 'update', '--check']), \
                patch('codelaboon.update.print_check', return_value=2) as check:
            with self.assertRaises(SystemExit) as raised:
                cli.main()
        self.assertEqual(raised.exception.code, 2)
        check.assert_called_once()
        with patch('sys.argv', ['codelaboon', 'update', '--background']), \
                patch('codelaboon.update._background_main', return_value=0) as background:
            with self.assertRaises(SystemExit) as raised:
                cli.main()
        self.assertEqual(raised.exception.code, 0)
        background.assert_called_once()


if __name__ == '__main__':
    unittest.main()
