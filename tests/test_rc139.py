import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from codelaboon import __version__, autonomy, engine_tasks, limits, native_gateway
from providers import browser_headless as headless
from providers import browser_process, browser_protocol, browser_sessions
from providers.browser_chat import KimiProvider
from tests.release_version import VERSION

ROOT = Path(__file__).resolve().parent.parent
SLEEP = [sys.executable, '-c', 'import time; time.sleep(90)']
ANSWER = '{"directive": {"role": "coder", "title": "t", "instruction": "i"}}'


class Isolated(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        environment = patch.dict(os.environ, {'CODELABOON_CONFIG_DIR': directory.name,
                                              'CODELABOON_CACHE_DIR': directory.name})
        environment.start()
        self.addCleanup(environment.stop)
        for name in ('CODELABOON_BROWSER_CDP_URL', 'CODELABOON_BROWSER_SESSION', 'CODELABOON_BROWSER_CONTEXT_CHARS'):
            os.environ.pop(name, None)

    def test_version(self):
        self.assertEqual(__version__, VERSION)


class NoBrowserLeftBehindTests(Isolated):
    def run_until_killed(self, command):
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        return process

    @unittest.skipUnless(os.name == 'nt', 'Windows ends the browser itself; elsewhere the next start clears it')
    def test_a_browser_ends_with_a_killed_codelaboon(self):
        parent = subprocess.Popen(
            [sys.executable, '-c', 'import json, sys; from providers import browser_process\n'
             'print(browser_process.start(json.loads(sys.argv[1]), None).pid, flush=True); sys.stdin.read()',
             json.dumps(SLEEP)], cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.addCleanup(parent.stdout.close)
        self.addCleanup(parent.stdin.close)
        browser = int(parent.stdout.readline())
        parent.kill()
        parent.wait(10)
        deadline = time.monotonic() + 10
        while str(browser).encode() in subprocess.run(['tasklist', '/FI', f'PID eq {browser}', '/NH'],
                                                      capture_output=True).stdout:
            self.assertLess(time.monotonic(), deadline, 'the browser outlived Codelaboon')
            time.sleep(0.2)

    def test_only_automated_browsers_on_that_profile_are_cleared(self):
        profile, other = self.root / 'site' / 'firefox', self.root / 'other' / 'firefox'
        leftover = self.run_until_killed([*SLEEP, '-profile', str(profile), '--remote-debugging-port', '0'])
        window = self.run_until_killed([*SLEEP, '-profile', str(profile)])
        elsewhere = self.run_until_killed([*SLEEP, '-profile', str(other), '--remote-debugging-port', '0'])
        by_hand = self.run_until_killed([*SLEEP, f'--user-data-dir={profile}', '--remote-debugging-port=9222'])
        self.assertTrue(browser_process.clear(profile))
        self.assertIsNotNone(leftover.wait(10))
        self.assertEqual([window.poll(), elsewhere.poll(), by_hand.poll()], [None, None, None])

    def test_a_blocked_profile_is_cleared_and_tried_again(self):
        def launch(browser, binary):
            tries.append(binary)
            if len(tries) == 1:
                raise RuntimeError('It exited during startup with status 0.')

        for cleared, expected in ((1, 2), (0, 1)):
            tries = []
            browser = headless.HeadlessBrowser('kimi')
            with patch.object(headless.HeadlessBrowser, '_find_browser', return_value=('firefox', Path('firefox'))), \
                    patch.object(headless.HeadlessBrowser, '_start_firefox', launch), \
                    patch.object(browser_process, 'locked', return_value=False), \
                    patch.object(browser_process, 'clear', return_value=cleared) as clear:
                if cleared:
                    browser.start()
                    browser.close()
                else:
                    with self.assertRaisesRegex(headless.BrowserUnavailableError, 'Could not start the Firefox browser'):
                        browser.start()
            clear.assert_called_once_with(headless.profile_dir('kimi') / 'firefox')
            self.assertEqual(len(tries), expected)
        self.assertNotIn(browser, headless._open)

    def test_a_browser_left_open_is_cleared_before_a_new_one_starts(self):
        steps = []
        with patch.object(headless.HeadlessBrowser, '_find_browser', return_value=('firefox', Path('firefox'))), \
                patch.object(headless.HeadlessBrowser, '_start_firefox', lambda browser, binary: steps.append('start')), \
                patch.object(browser_process, 'locked', return_value=True), \
                patch.object(browser_process, 'clear', lambda profile: steps.append('clear') or 1):
            headless.HeadlessBrowser('kimi').start().close()
        self.assertEqual(steps, ['clear', 'start'])

    def test_an_open_sign_in_window_is_reported_at_once(self):
        with patch.object(headless.HeadlessBrowser, '_find_browser', return_value=('firefox', Path('firefox'))), \
                patch.object(headless.HeadlessBrowser, '_start_firefox') as launch, \
                patch.object(browser_process, 'locked', return_value=True), \
                patch.object(browser_process, 'clear', return_value=0), \
                self.assertRaisesRegex(headless.BrowserChatError, 'still open. Close it'):
            headless.HeadlessBrowser('kimi').start()
        launch.assert_not_called()

    @unittest.skipUnless(os.name == 'nt', 'Elsewhere listing processes is quick enough to do every time')
    def test_only_a_lock_file_in_use_counts_as_an_open_browser(self):
        import _winapi
        self.assertFalse(browser_process.locked(self.root))
        for name in ('parent.lock', 'lockfile'):
            handle = _winapi.CreateFile(str(self.root / name), _winapi.GENERIC_WRITE, 0, 0, 2, 0, 0)
            self.assertTrue(browser_process.locked(self.root))
            _winapi.CloseHandle(handle)
            self.assertFalse(browser_process.locked(self.root))  # Firefox leaves the file itself behind.

    def test_open_browsers_are_closed_when_codelaboon_exits(self):
        polite, stuck = headless.HeadlessBrowser('kimi'), headless.HeadlessBrowser('glm')
        for browser in (polite, stuck):
            browser.client, browser.process = Mock(), Mock(**{'poll.return_value': None})
        stuck.process.wait.side_effect = subprocess.TimeoutExpired('firefox', 5)
        with patch.object(headless, '_open', {polite, stuck}):
            headless._close_all()
        polite.client.quit.assert_called_once()
        polite.process.kill.assert_not_called()
        stuck.process.kill.assert_called_once()


class SpentModelTests(Isolated):
    def test_engines_are_told_not_to_repeat_a_refused_request(self):
        class Spent:
            browser_chat = True
            model_names = {'web-default': 'Kimi'}

            def validate_api_key(self):
                return True

            def engine_response(self, model, body):
                raise headless.BrowserLimitError('Kimi rate limit reached: "You have used all your messages"')

        with patch.object(limits, 'data_dir', return_value=self.root), \
                patch.object(native_gateway, 'is_compatible', return_value=True), \
                native_gateway.serve({'kimi': Spent()}) as (gateway, url):
            answer = requests.post(url + '/chat/completions', headers={'Authorization': f'Bearer {gateway.token}'}, timeout=20,
                                   json={'model': 'kimi/web-default', 'messages': [{'role': 'user', 'content': 'hi'}]})
        self.assertEqual((answer.status_code, answer.headers.get('x-should-retry')), (400, 'false'))
        self.assertIn('rate limit reached', answer.text)


class NobodyWaitingTests(Isolated):
    def test_the_gateway_notices_a_closed_connection(self):
        engine, ours = socket.socketpair()
        self.addCleanup(ours.close)
        with patch.object(native_gateway.requester, 'connection', ours, create=True):
            self.assertFalse(native_gateway.hung_up())
            engine.close()
            self.assertTrue(native_gateway.hung_up())
        self.assertFalse(native_gateway.hung_up())

    def test_a_request_nobody_waits_for_opens_no_browser(self):
        with patch.object(headless.last, 'hung_up', lambda: True, create=True), \
                patch.object(headless.HeadlessBrowser, 'start', side_effect=AssertionError('opened')):
            with self.assertRaisesRegex(headless.BrowserChatError, 'no longer waiting'):
                headless.chat('hi', site='kimi', label='Kimi', start_url='https://www.kimi.com/')


class LastingChatTests(Isolated):
    STATE = [{'role': 'system', 'content': 'You orchestrate.'}, {'role': 'user', 'content': 'Goal and everything so far'}]

    def setUp(self):
        super().setUp()
        self.typed = []
        self.gone = False
        self.provider = KimiProvider('')
        enabled = patch.object(KimiProvider, 'validate_api_key', return_value=True)
        enabled.start()
        self.addCleanup(enabled.stop)

    def bridge(self, prompt, *, resume_url=None, background=False, model=None):
        self.typed.append((resume_url, prompt))
        if resume_url and self.gone:
            raise ValueError('Kimi saved chat could not be reopened.')
        headless.last.url = resume_url or f'https://www.kimi.com/chat/{len(self.typed)}'
        return 'reply'

    def ask(self, update, session='orchestrator:1', state=None):
        with patch.object(self.provider, '_bridge', self.bridge):
            self.provider.chat('web-default', state or self.STATE, session=session, update=update)
        return self.typed[-1]

    def test_the_orchestrator_stays_in_one_chat(self):
        url, first = self.ask('news 1')
        self.assertIsNone(url)
        self.assertIn('Goal and everything so far', first)
        changed = [self.STATE[0], {'role': 'user', 'content': 'A different state every time'}]
        self.assertEqual(self.ask('news 2', state=changed), ('https://www.kimi.com/chat/1', 'news 2'))
        self.assertEqual(self.ask('news 3', state=changed), ('https://www.kimi.com/chat/1', 'news 3'))
        self.assertIsNone(self.ask('news 1', session='orchestrator:2')[0])

    def test_a_full_or_deleted_chat_starts_over_with_the_whole_state(self):
        self.ask('news 1')
        with patch.dict(os.environ, CODELABOON_BROWSER_CONTEXT_CHARS='60'):
            url, prompt = self.ask('news 2')
        self.assertIsNone(url)
        self.assertNotIn('news 2', prompt)
        self.assertEqual(len(self.typed), 2)  # No message is spent on asking for a summary.
        self.gone = True
        url, prompt = self.ask('news 3')
        self.assertIsNone(url)
        self.assertIn('Goal and everything so far', prompt)
        self.assertNotIn(browser_protocol.CALL_KEY, prompt)  # It was never offered any tools.

    def test_busy_workers_do_not_push_the_lasting_chat_out(self):
        with patch.object(browser_sessions, 'MAX_ENTRIES', 3):
            browser_sessions.remember('mission', 'https://x/1', 1, 'kimi', lasting=True)
            for number in range(6):
                browser_sessions.remember(f'worker{number}', 'https://x/2', 1, 'kimi')
        self.assertEqual(set(browser_sessions._load()), {'mission', 'worker4', 'worker5'})

    def test_each_orchestrator_hears_what_it_missed(self):
        task = {'id': 't', 'prompt': 'the goal', 'swarm': {'model': 'a/x', 'models': ['a/x', 'b/x'], 'autonomous': True}}
        calls = []

        def ask(providers, model, messages, session, update):
            calls.append((session, update))
            return ANSWER

        with patch.object(limits, 'data_dir', return_value=self.root), patch.object(autonomy, 'ask', ask):
            for orchestrator, report in (('a/x', 'first'), ('b/x', 'second'), ('a/x', 'third')):
                mission = autonomy.load(self.root, task)
                autonomy.save(self.root, task, {**mission, 'orchestrator_model': orchestrator, 'directive': {
                    'role': 'coder', 'title': f'Did {report}', 'instruction': 'i'}})
                mission = autonomy.advance(self.root, task, report, {'model': 'a/x', 'status': 'succeeded'}, provider_map={})
            again = dict(task, prompt='another goal')
            autonomy.advance(self.root, again, 'fourth', {'model': 'a/x', 'status': 'succeeded'}, provider_map={})
        heard = [[name for name in ('first', 'second', 'third') if f'Did {name}: succeeded' in update] for _, update in calls]
        self.assertEqual(heard[:3], [['first'], ['first', 'second'], ['second', 'third']])
        self.assertNotIn('the goal', calls[2][1])
        self.assertIn('same format', calls[2][1])
        sessions = [session for session, _ in calls]
        self.assertEqual(len(set(sessions[:3])), 1)
        self.assertNotEqual(sessions[3], sessions[0])


class EngineSummaryTests(Isolated):
    """Engines compact a long history by asking for a summary, with their tools still attached."""
    TOOLS = [{'type': 'function', 'function': {'name': 'write', 'parameters': {}}}]
    SUMMARISE = 'Summarize the conversation above.\n\nDo not continue the task or call tools.\n\nReturn only the summary.'

    def typed_for(self, last, used):
        typed = []

        def bridge(prompt, *, resume_url=None, background=False, model=None):
            typed.append((resume_url, prompt))
            headless.last.url = resume_url or 'https://www.kimi.com/chat/1'
            return 'x' * used if len(typed) == 1 else 'fine'

        provider = KimiProvider('')
        rows = [{'role': 'user', 'content': 'task'}]
        with patch.object(KimiProvider, 'validate_api_key', return_value=True), patch.object(provider, '_bridge', bridge), \
                patch.dict(os.environ, CODELABOON_BROWSER_CONTEXT_CHARS='20000'):
            answer = provider.chat('web-default', rows, tools=self.TOOLS)
            provider.chat('web-default', rows + [{'role': 'assistant', 'content': answer}, {'role': 'user', 'content': last}],
                          tools=self.TOOLS)
        return typed[1:]

    def test_the_summary_is_asked_for_once_and_without_inviting_tools(self):
        for used in (5000, 19300):  # With room to spare, and just over the limit.
            [(url, prompt)] = self.typed_for(self.SUMMARISE, used)
            self.assertEqual(url, 'https://www.kimi.com/chat/1')
            self.assertNotIn(browser_protocol.CALL_KEY, prompt)

    def test_ordinary_messages_keep_the_reminder_and_the_handoff(self):
        [(_, prompt)] = self.typed_for('Now fix it. Do not call tools that delete files.', 5000)
        self.assertIn(browser_protocol.CALL_KEY, prompt)
        handoff, fresh = self.typed_for('Now fix it.', 19300)
        self.assertIn('handoff summary', handoff[1])
        self.assertIsNone(fresh[0])


class HeadingTests(unittest.TestCase):
    """OpenCode rejects a summary without the headings it asked for, which websites show as titles."""

    def test_headings_are_read_off_the_page(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('node is not installed')
        script = (ROOT / 'codelaboon/integrations/chat-browser/cdp-automation.js').read_text(encoding='utf-8')
        function = script[script.index('function markdown(node)'):]
        page = """
            const text = value => ({nodeType: 3, textContent: value});
            const tag = (name, ...childNodes) => ({nodeType: 1, tagName: name, childNodes});
            console.log(markdown(tag("DIV", tag("SPAN", text("Here:")), tag("H2", text("Objective ")),
              tag("UL", tag("LI", text("Create it"))), tag("H3", text("Active")), tag("H4", tag("BUTTON", text("Copy"))))));"""
        result = subprocess.run([node, '-e', function[:function.index('\n  }\n') + 4] + page],
                                capture_output=True, text=True, encoding='utf-8', timeout=30)
        self.assertEqual([line for line in result.stdout.splitlines() if line],
                         ['Here:', '## Objective', '- Create it', '### Active'], result.stderr)

    def test_a_limit_notice_set_as_a_title_is_still_recognised(self):
        with self.assertRaises(headless.BrowserLimitError):
            headless._reject_site_error('kimi', 'Kimi', "## You've reached your limit\n\nIt resets at 18:00.")
        headless._reject_site_error('kimi', 'Kimi', '## Limits\n\nThe function has a limit.')


class WebsiteMessageTests(Isolated):
    NAMING = ('You name conversations so the user can find them later in a list of past sessions.\n\n'
              'You will receive the first message of a conversation. Reply with a title for it and nothing else.')

    def test_naming_a_conversation_costs_no_website_message(self):
        body = {'model': 'kimi/web-default', 'messages': [
            {'role': 'system', 'content': self.NAMING},
            {'role': 'user', 'content': 'Here is the first message of the conversation:\n\n<message>\nFix the login bug.\n'
                                        '<file name="a.md">\nlong text\n</file>\n</message>\n\nReply with only the title.'}]}
        provider = KimiProvider('')
        with patch.object(provider, '_bridge', side_effect=AssertionError('typed')):
            answer = provider.engine_response('web-default', body).json()
        self.assertEqual(answer['choices'][0]['message']['content'], 'Fix the login bug')

    def test_everything_else_still_reaches_the_website(self):
        system = {'role': 'system', 'content': self.NAMING}
        for messages, tools in (
                ([{'role': 'user', 'content': 'Reply with a title for this conversation'}], None),
                ([system, {'role': 'user', 'content': 'hi'}], [{'type': 'function'}]),
                ([system, {'role': 'user', 'content': 'hi'}, {'role': 'assistant', 'content': 'Hi'}], None),
                ([{'role': 'system', 'content': 'You are a coding agent. Keep the title of each session page.'},
                  {'role': 'user', 'content': 'hi'}], None)):
            self.assertEqual(browser_protocol.conversation_title(messages, tools), '')

    def test_every_background_worker_has_its_own_chats(self):
        prompt = self.root / 'prompt.md'
        prompt.write_text('same instruction', encoding='utf-8')
        sessions = []

        def popen(command, **options):
            sessions.append(options['env']['CODELABOON_BROWSER_SESSION'])
            return Mock(returncode=0, **{'communicate.return_value': ('done', None)})

        with patch.object(engine_tasks.subprocess, 'Popen', side_effect=popen):
            for lane in ('one', 'two'):
                engine_tasks.run('grok', 'kimi/web-default', prompt, self.root / lane)
            with patch.dict(os.environ, CODELABOON_BROWSER_SESSION='mine'):
                engine_tasks.run('grok', 'kimi/web-default', prompt, self.root / 'three')
        self.assertEqual(len(set(sessions)), 3)
        self.assertEqual(sessions[2], 'mine')


if __name__ == '__main__':
    unittest.main()
