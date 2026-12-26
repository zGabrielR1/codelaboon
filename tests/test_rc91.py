import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from codelaboon import autonomy
from codelaboon.work_queue import controls, validate_swarm
from providers import browser_chat, browser_headless, browser_protocol, browser_sessions

TOOLS = [{"type": "function", "function": {"name": "read", "parameters": {"type": "object"}}}]


class Isolated(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        environment = patch.dict(os.environ, {"CODELABOON_CONFIG_DIR": directory.name,
                                              "CODELABOON_BROWSER_SESSION": ""})
        environment.start()
        self.addCleanup(environment.stop)


class ProtocolTests(unittest.TestCase):
    def test_fenced_and_bare_calls_become_tool_calls(self):
        reply = 'Reading it.\n```json\n{"codelaboon_call": {"name": "read", "arguments": {"path": "a"}}}\n```'
        text, calls = browser_protocol.parse_tool_calls(reply, {"read"})
        self.assertEqual(text, "Reading it.")
        self.assertEqual(json.loads(calls[0]["function"]["arguments"]), {"path": "a"})
        rendered = 'json\n{"codelaboon_call": {"name": "read", "arguments": {}}}'
        self.assertEqual(browser_protocol.parse_tool_calls(rendered, {"read"})[0], "")

    def test_unoffered_or_malformed_calls_stay_text(self):
        for reply in ('{"codelaboon_call": {"name": "shell", "arguments": {}}}',
                      '{"codelaboon_call": {"name": "read", "arguments": "nope"}}',
                      '{"codelaboon_call": '):
            text, calls = browser_protocol.parse_tool_calls(reply, {"read"})
            self.assertEqual((text, calls), (reply.strip(), []))


class BrowserConversationTests(Isolated):
    def setUp(self):
        super().setUp()
        self.provider = browser_chat.ChatGPTBrowserProvider("")
        browser_chat.enable_site("chatgpt")
        self.sent = []
        self.replies = []

        def bridge(prompt, **kwargs):
            self.sent.append((prompt, kwargs.get("resume_url")))
            browser_headless.last.url = "https://chatgpt.com/c/%d" % len(self.sent)
            return self.replies.pop(0)

        patcher = patch("providers.browser_chat.bridge_chat", side_effect=bridge)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_tool_round_trip_reuses_the_same_chat_and_sends_only_new_rows(self):
        self.replies = ['{"codelaboon_call": {"name": "read", "arguments": {"path": "x"}}}', "done"]
        messages = [{"role": "system", "content": "sys"}, {"role": "user", "content": "open x"}]
        first = self.provider.engine_response("web-default", {
            "model": "chatgpt_browser/web-default", "messages": messages, "tools": TOOLS}).json()
        choice = first["choices"][0]
        self.assertEqual(choice["finish_reason"], "tool_calls")
        self.assertIn("codelaboon_call", self.sent[0][0])
        messages += [choice["message"], {"role": "tool", "tool_call_id": choice["message"]["tool_calls"][0]["id"],
                                         "content": "file body"}]
        second = self.provider.engine_response("web-default", {
            "model": "chatgpt_browser/web-default", "messages": messages, "tools": TOOLS}).json()
        self.assertEqual(second["choices"][0]["message"]["content"], "done")
        prompt, url = self.sent[1]
        self.assertTrue(prompt.startswith("[read result]\nfile body\n\n("), prompt)
        self.assertNotIn("sys", prompt)
        self.assertEqual(url, "https://chatgpt.com/c/1")

    def test_streamed_tool_calls_carry_an_index(self):
        self.replies = ['{"codelaboon_call": {"name": "read", "arguments": {}}}']
        response = self.provider.engine_response("web-default", {
            "model": "m", "stream": True, "tools": TOOLS, "messages": [{"role": "user", "content": "go"}]})
        first = json.loads(response.text.split("\n")[0][6:])
        self.assertEqual(first["choices"][0]["delta"]["tool_calls"][0]["index"], 0)

    def test_full_chat_is_summarised_into_a_new_one(self):
        self.replies = ["a1", "handoff notes", "a2"]
        messages = [{"role": "user", "content": "goal"}]
        with patch.dict(os.environ, {"CODELABOON_BROWSER_CONTEXT_CHARS": "200"}):
            self.provider.chat("web-default", messages)
            messages += [{"role": "assistant", "content": "a1"}, {"role": "user", "content": "x" * 250}]
            self.assertEqual(self.provider.chat("web-default", messages), "a2")
        self.assertEqual(self.sent[1][1], "https://chatgpt.com/c/1")
        self.assertIsNone(self.sent[2][1])

    def test_deleted_chat_is_rebuilt_from_history(self):
        self.replies = ["a1"]
        messages = [{"role": "user", "content": "hello"}]
        self.provider.chat("web-default", messages)
        messages += [{"role": "assistant", "content": "a1"}, {"role": "user", "content": "again"}]

        def bridge(prompt, **kwargs):
            if kwargs.get("resume_url"):
                raise ValueError("ChatGPT saved chat could not be reopened.")
            self.sent.append((prompt, None))
            return "a2"

        with patch("providers.browser_chat.bridge_chat", side_effect=bridge):
            self.assertEqual(self.provider.chat("web-default", messages), "a2")
        self.assertIn("hello", self.sent[-1][0])

    def test_picked_model_and_cached_menu(self):
        browser_sessions.cache_models("chatgpt", ["Thinking"])
        self.assertEqual(self.provider.list_models(), ["web-default", "web:Thinking"])
        self.replies = ["ok"]
        self.provider.chat("web:Thinking", [{"role": "user", "content": "hi"}])
        with self.assertRaises(ValueError):
            self.provider.chat("gpt-9", [{"role": "user", "content": "hi"}])


class MissionTests(Isolated):
    def task(self, **swarm):
        return {"id": "t1", "prompt": "Keep improving", "swarm": {
            "controller": "worker", "workers": 1, "timeout": 10, "interval": 1, "cycles": 0,
            "model": "a/one", "engine": "opencode", "autonomous": True,
            "models": ["a/one", "b/two"], **swarm}}

    def provider(self, reply=None, error=None):
        return Mock(browser_chat=False, chat=Mock(return_value=reply, side_effect=error))

    def decision(self, **extra):
        return json.dumps({"memory": "m", "directive": {"role": "tester", "title": "Test it",
                                                        "instruction": "Run tests"}, **extra})

    def test_success_report_still_gets_a_next_assignment(self):
        providers = {"a": self.provider(self.decision(next_orchestrator="b/two")), "b": self.provider()}
        mission = autonomy.advance(self.root, self.task(), "I am completely done.",
                                   {"status": "succeeded", "model": "a/one"}, providers)
        self.assertEqual(mission["number"], 2)
        self.assertEqual(mission["directive"]["title"], "Test it")
        self.assertEqual(mission["orchestrator_model"], "b/two")
        self.assertIn("Test it", autonomy.prompt_section(self.root, self.task()))

    def test_rate_limited_orchestrator_hands_over(self):
        providers = {"a": self.provider(error=ValueError("429 too many requests")),
                     "b": self.provider(self.decision())}
        mission = autonomy.advance(self.root, self.task(), "report", {"status": "succeeded", "model": "b/two"}, providers)
        self.assertEqual(mission["orchestrator_model"], "b/two")
        self.assertEqual(autonomy.pool_state(self.root)["a/one"]["reason"], "rate_limited")
        task, wait = autonomy.prepare(self.root, self.task())
        self.assertEqual((task["swarm"]["model"], wait), ("b/two", 0))

    def test_no_orchestrator_falls_back_and_unlisted_switches_are_ignored(self):
        broken = {name: self.provider(error=ValueError("down")) for name in ("a", "b")}
        mission = autonomy.advance(self.root, self.task(), "r", {"status": "succeeded", "model": "a/one"}, broken)
        self.assertTrue(mission["directive"]["instruction"])
        providers = {"a": self.provider(self.decision(next_orchestrator="paid/x", role_models={"coder": "paid/x"}))}
        autonomy.reward(self.root, "a/one")
        mission = autonomy.advance(self.root, self.task(), "r", {"status": "succeeded", "model": "a/one"}, providers)
        self.assertEqual(mission["role_models"], {})
        self.assertIn(mission["orchestrator_model"], ["a/one", "b/two"])

    def test_waits_when_every_model_is_cooling(self):
        for model in ("a/one", "b/two"):
            autonomy.penalize(self.root, model, "rate_limited", now=1e12)
        with patch("codelaboon.autonomy.scouted", return_value=0):
            _, wait = autonomy.prepare(self.root, self.task())
        self.assertGreater(wait, 1e12)

    def test_hourly_limit_switches_before_the_provider_does(self):
        for _ in range(2):
            autonomy.used(self.root, "a/one")
        task, _ = autonomy.prepare(self.root, self.task(hourly_limit=2))
        self.assertEqual(task["swarm"]["model"], "b/two")

    def test_options_are_validated(self):
        validate_swarm(self.task()["swarm"])
        with self.assertRaises(ValueError):
            validate_swarm(self.task(models="a/one")["swarm"])

    def test_supervisor_keeps_a_finished_worker_going(self):
        from codelaboon import watch

        task = self.task(models=["missing/model"])
        task.update(project=str(self.root), verify_argv=[])
        config = {"runtime": "run", "tasks": [task],
                  "harnesses": [{"id": "idle", "argv": [sys.executable, "-c", "pass"]}]}
        (self.root / "work.json").write_text(json.dumps(config), encoding="utf-8")
        harness = {"id": "swarm-t1", "argv": [sys.executable, "-c", "print('All done, nothing left.')"],
                   "timeout_seconds": 60}
        with patch.object(watch, "swarm_harness", return_value=harness), patch("builtins.print"):
            watch.run(self.root / "work.json", once=True)
        runtime = self.root / "run"
        state = json.loads((runtime / "state.json").read_text(encoding="utf-8"))
        self.assertNotIn("t1", state["done"])
        mission = autonomy.load(runtime, task)
        self.assertEqual(mission["number"], 2)
        self.assertEqual(mission["history"][0]["outcome"], "succeeded")


if __name__ == "__main__":
    unittest.main()
