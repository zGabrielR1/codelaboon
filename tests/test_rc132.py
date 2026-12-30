import os
import unittest
from pathlib import Path
from unittest import mock

from codelaboon import __version__, engine_tasks, external_engines, grok_engine, team
from tests.release_version import VERSION


class GrokBuild(unittest.TestCase):
    def test_version(self):
        self.assertEqual(__version__, VERSION)

    def test_own_account_unless_a_codelaboon_model_is_named(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertFalse(grok_engine.wants_gateway([]))
            self.assertFalse(grok_engine.wants_gateway(['-p', 'x', '-m', 'grok-4.7']))
            self.assertFalse(grok_engine.wants_gateway(['login']))
            self.assertTrue(grok_engine.wants_gateway(['--model', 'free']))
            self.assertTrue(grok_engine.wants_gateway(['-m=ovh/some-model']))

    def test_gateway_model_is_named_the_way_grok_knows_it(self):
        rows = [{'id': 'free'}, {'id': 'ovh/some-model'}]
        default, command = grok_engine.choose(['-p', 'x', '--model', 'ovh/some-model'], rows, False)
        self.assertEqual(default, 'ovh/some-model')
        self.assertEqual(command, ['-m', 'codelaboon/ovh/some-model', '-p', 'x'])
        with self.assertRaises(RuntimeError):
            grok_engine.choose(['--model', 'ovh/missing'], rows, False)

    def test_settings_point_at_the_gateway_without_storing_the_token(self):
        import tomllib
        text = grok_engine.settings([{'id': 'free', 'name': 'Free "auto"'}], 'free', 'http://127.0.0.1:1/v1')
        data = tomllib.loads(text)
        model = data['model']['codelaboon/free']
        self.assertEqual(data['models']['default'], 'codelaboon/free')
        self.assertEqual(model['base_url'], 'http://127.0.0.1:1/v1')
        self.assertEqual(model['env_key'], 'CODELABOON_GATEWAY_TOKEN')
        self.assertNotIn('api_key', model)

    def test_task_and_team(self):
        self.assertIn('grok', engine_tasks.ENGINES)
        self.assertEqual(team.member('cursor'), ('grok', 'default'))
        prompt = Path(self.create('do it'))
        self.assertEqual(engine_tasks.command('grok', 'default', prompt), ['-p', 'do it', '--no-auto-update'])
        self.assertEqual(engine_tasks.command('grok', 'free', prompt)[-2:], ['-m', 'free'])

    def create(self, text):
        import tempfile
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / 'prompt.md'
        path.write_text(text, encoding='utf-8')
        return path

    def test_download_needs_a_valid_checksum(self):
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.text = 'not a checksum'
        with mock.patch.object(external_engines, '_grok_version', return_value='2.0.25'), \
                mock.patch.object(external_engines.requests, 'get', return_value=response), \
                mock.patch.object(external_engines, 'config_dir',
                                  return_value=Path(self.create('')).parent):
            with self.assertRaisesRegex(RuntimeError, 'checksum'):
                external_engines.setup('grok')


if __name__ == '__main__':
    unittest.main()
