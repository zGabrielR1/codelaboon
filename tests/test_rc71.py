"""RC71: engine streaming normalization, web settings/projects, browser free lanes."""

import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

import requests

from codelaboon import desktop, execution_policy, model_health, settings
from codelaboon.native_gateway import Gateway, normalize_chat_stream, serve
from codelaboon.paths import config_dir
from codelaboon.web import create_server
from providers.browser_chat import MODEL, DeepSeekProvider, GLMProvider, KimiProvider, test_site
from providers.compatible import CustomCompatibleProvider


class TempConfigTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.environment = patch.dict(os.environ, {"CODELABOON_CONFIG_DIR": str(self.root)})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        for key in ("CODELABOON_MODEL_CHECKS", "CODELABOON_METRICS", "CODELABOON_WORK_PERMISSIONS",
                    "CODELABOON_UPDATE_CHECK", "CODELABOON_NO_AUTO_UPDATE"):
            os.environ.pop(key, None)


class SettingsTests(TempConfigTest):
    def test_save_load_roundtrip_and_validation(self):
        saved = settings.save({"routing_preset": "fast", "model_checks": False,
                               "default_project": "/tmp/project"})
        self.assertEqual(settings.load(), saved)
        self.assertEqual(saved["routing_preset"], "fast")
        self.assertFalse(saved["model_checks"])
        with self.assertRaises(ValueError):
            settings.save({"routing_preset": "warp"})
        with self.assertRaises(ValueError):
            settings.save({"model_checks": "yes"})
        with self.assertRaises(ValueError):
            settings.save({"unknown_setting": True})

    def test_environment_still_overrides_settings(self):
        settings.save({"model_checks": True, "full_access_default": True})
        self.assertTrue(model_health.enabled())
        self.assertTrue(execution_policy.full_access())
        with patch.dict(os.environ, {"CODELABOON_MODEL_CHECKS": "0"}):
            self.assertFalse(model_health.enabled())
        with patch.dict(os.environ, {"CODELABOON_WORK_PERMISSIONS": "default"}):
            self.assertFalse(execution_policy.full_access())


class NormalizeChatStreamTests(unittest.TestCase):
    def frame(self, **choice):
        return ("data: " + json.dumps({"id": "x", "object": "chat.completion.chunk", "model": "m",
                                       "choices": [choice]}) + "\n\n").encode()

    def test_missing_finish_before_done_is_synthesized(self):
        chunks = [self.frame(index=0, delta={"content": "hi"}, finish_reason=None), b"data: [DONE]\n\n"]
        output = b"".join(normalize_chat_stream(chunks, "m")).decode()
        self.assertIn('"content": "hi"', output)
        self.assertLess(output.index("finish_reason"), output.index("[DONE]"))
        self.assertIn('"finish_reason": "stop"', output)

    def test_missing_finish_at_eof_is_synthesized_with_done(self):
        chunks = [self.frame(index=0, delta={"content": "hi"}, finish_reason=None)]
        output = b"".join(normalize_chat_stream(chunks, "m")).decode()
        self.assertIn('"finish_reason": "stop"', output)
        self.assertTrue(output.endswith("data: [DONE]\n\n"))

    def test_tool_delta_without_finish_reports_tool_calls(self):
        chunk = self.frame(index=0, delta={"tool_calls": [{"index": 0, "id": "c1"}]}, finish_reason=None)
        output = b"".join(normalize_chat_stream([chunk], "m")).decode()
        self.assertIn('"finish_reason": "tool_calls"', output)

    def test_complete_stream_passes_through_unchanged(self):
        chunks = [
            self.frame(index=0, delta={"content": "hi"}, finish_reason=None),
            self.frame(index=0, delta={}, finish_reason="stop"),
            b"data: [DONE]\n\n",
        ]
        self.assertEqual(b"".join(normalize_chat_stream(chunks, "m")), b"".join(chunks))

    def test_split_frames_across_chunks(self):
        wire = self.frame(index=0, delta={"content": "hello"}, finish_reason=None) + b"data: [DONE]\n\n"
        chunks = [wire[:10], wire[10:25], wire[25:]]
        output = b"".join(normalize_chat_stream(chunks, "m")).decode()
        self.assertIn("hello", output)
        self.assertIn('"finish_reason": "stop"', output)

    def test_json_completion_becomes_sse(self):
        body = json.dumps({"id": "chatcmpl-1", "model": "fixture",
                           "choices": [{"index": 0, "message": {"role": "assistant", "content": "json reply"},
                                        "finish_reason": "stop"}]}).encode()
        chunks = [body[:20], body[20:]]
        output = b"".join(normalize_chat_stream(chunks, "m")).decode()
        self.assertIn('"content": "json reply"', output)
        self.assertIn('"finish_reason": "stop"', output)
        self.assertTrue(output.endswith("data: [DONE]\n\n"))


class DripHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        if not body.get("stream"):
            data = json.dumps({"model": "fixture", "choices": [{"message": {"content": "full reply"},
                                                                 "finish_reason": "stop"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        for token in ("alpha ", "beta ", "gamma"):
            frame = "data: " + json.dumps({"choices": [{"delta": {"content": token},
                                                        "finish_reason": None}]}) + "\n\n"
            self.wfile.write(frame.encode())
            self.wfile.flush()
            import time as _time

            _time.sleep(0.2)
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


class GatewayChunkedTests(TempConfigTest):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), DripHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}/v1"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def test_streaming_response_is_chunked_sse_with_synthesized_finish(self):
        provider = CustomCompatibleProvider(api_key="k", models=["fixture"], base_url=self.base)
        with serve({"kilo": provider}) as (gateway, url):
            with requests.Session() as client:
                client.trust_env = False
                response = client.post(url + "/chat/completions", timeout=15,
                                       headers={"Authorization": f"Bearer {gateway.token}"},
                                       json={"model": "kilo/fixture", "stream": True,
                                             "messages": [{"role": "user", "content": "hi"}]})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers.get("Transfer-Encoding"), "chunked")
                self.assertIn("text/event-stream", response.headers.get("Content-Type", ""))
                text = response.text
        for token in ("alpha", "beta", "gamma"):
            self.assertIn(token, text)
        self.assertIn('"finish_reason": "stop"', text)
        self.assertIn("[DONE]", text)

    def test_nonstreaming_response_still_returns_json(self):
        provider = CustomCompatibleProvider(api_key="k", models=["fixture"], base_url=self.base)
        with serve({"kilo": provider}) as (gateway, url):
            with requests.Session() as client:
                client.trust_env = False
                response = client.post(url + "/chat/completions", timeout=15,
                                       headers={"Authorization": f"Bearer {gateway.token}"},
                                       json={"model": "kilo/fixture", "stream": False,
                                             "messages": [{"role": "user", "content": "hi"}]})
                self.assertEqual(response.json()["choices"][0]["message"]["content"], "full reply")


class BrowserChatProviderTests(TempConfigTest):
    def enable(self, site):
        marker = config_dir() / f"{site}-browser-extension-enabled"
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.touch()

    def test_marker_gates_models(self):
        provider = KimiProvider("")
        self.assertFalse(provider.validate_api_key())
        self.assertEqual(provider.list_models(), [])
        self.enable("kimi")
        self.assertTrue(provider.validate_api_key())
        self.assertEqual(provider.list_models(), [MODEL])
        self.assertTrue(provider.browser_chat)

    def test_chat_flattens_messages_and_rejects_tools(self):
        self.enable("glm")
        provider = GLMProvider("")
        with patch("providers.browser_chat.bridge_chat", return_value="glmed") as bridge:
            reply = provider.chat(MODEL, [{"role": "system", "content": "be brief"},
                                          {"role": "user", "content": "hello"}])
        self.assertEqual(reply, "glmed")
        prompt, kwargs = bridge.call_args.args[0], bridge.call_args.kwargs
        self.assertIn("system:\nbe brief", prompt)
        self.assertIn("user:\nhello", prompt)
        self.assertEqual(kwargs["site"], "glm")
        with self.assertRaises(ValueError):
            provider.chat(MODEL, [{"role": "user", "content": "x"}], tools=[{}])

    def test_engine_response_stream_shape(self):
        self.enable("deepseek")
        provider = DeepSeekProvider("")
        with patch("providers.browser_chat.bridge_chat", return_value="hi there"):
            response = provider.engine_response(
                MODEL, {"model": "deepseek/web-default", "stream": True,
                        "messages": [{"role": "user", "content": "hello"}]})
        self.assertIn("text/event-stream", response.headers["Content-Type"])
        wire = response._content.decode()
        self.assertIn("hi there", wire)
        self.assertIn('"finish_reason": "stop"', wire)
        self.assertIn("[DONE]", wire)

    def test_test_site_uses_matching_bridge_site(self):
        self.enable("glm")
        with patch("providers.browser_chat.bridge_chat", return_value="works") as bridge:
            self.assertEqual(test_site("glm"), "works")
        self.assertEqual(bridge.call_args.kwargs["site"], "glm")

    def test_browser_lanes_join_free_routing_without_probing(self):
        self.enable("kimi")
        gateway = Gateway({"kimi": KimiProvider("")}, health_checks=False)
        self.assertIn(("kimi", MODEL), gateway.routes("free"))
        self.assertEqual(gateway.routes("kimi/web-default"), [("kimi", MODEL)])
        self.assertFalse(gateway.health_applies("kimi", KimiProvider("")))
        rows = model_health.check_provider("kimi", KimiProvider(""))
        self.assertEqual(rows[0]["status"], "skipped")
        self.assertIn("not probed", rows[0]["reason"])


class BridgeSiteTests(TempConfigTest):
    def test_bridge_opens_site_url_and_relays_prompt_and_reply(self):
        from providers.claude.firefox_bridge import chat
        from urllib.parse import parse_qs, urlsplit

        captured = {}

        def fake_open(url, new=2):
            captured["url"] = url
            return True

        outcome = {}

        def run():
            try:
                outcome["reply"] = chat("bridge prompt", site="kimi")
            except Exception as error:  # pragma: no cover - failure path
                outcome["error"] = error

        with patch("providers.claude.firefox_bridge.webbrowser.open", side_effect=fake_open), \
                patch("providers.claude.firefox_bridge.find_firefox", return_value=""):
            thread = threading.Thread(target=run, daemon=True)
            thread.start()
            for _ in range(100):
                if "url" in captured:
                    break
                threading.Event().wait(0.05)
            self.assertIn("www.kimi.com", captured.get("url", ""))
            token = parse_qs(urlsplit(captured["url"]).fragment)["codelaboon"][0]
            headers = {"Authorization": f"Bearer {token}"}
            prompt_response = requests.get("http://127.0.0.1:18767/prompt", headers=headers, timeout=10)
            self.assertEqual(prompt_response.json()["prompt"], "bridge prompt")
            reply_response = requests.post("http://127.0.0.1:18767/reply", headers=headers,
                                           json={"reply": "bridge reply"}, timeout=10)
            self.assertEqual(reply_response.status_code, 200)
            thread.join(timeout=10)
        self.assertFalse(thread.is_alive())
        self.assertEqual(outcome.get("reply"), "bridge reply")


class OpenFolderTests(TempConfigTest):
    def test_open_folder_validates_and_opens_existing_dir(self):
        with self.assertRaises(ValueError):
            desktop.open_folder(str(self.root / "missing"))
        with patch("codelaboon.desktop.subprocess.Popen") as popen, \
                patch.object(desktop.os, "startfile", create=True) as startfile:
            result = desktop.open_folder(str(self.root))
        self.assertEqual(result["path"], str(self.root.resolve()))
        self.assertTrue(popen.called or startfile.called)


class WebSettingsTests(TempConfigTest):
    def setUp(self):
        super().setUp()
        self.cli = Mock(providers={})
        self.server = create_server(0, self.cli)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.token = requests.get(self.url + "/api/session", timeout=10).json()["token"]

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    @property
    def headers(self):
        return {"X-Codelaboon-Token": self.token}

    def test_settings_get_post_and_validation(self):
        self.assertEqual(requests.get(self.url + "/api/settings", timeout=10).status_code, 403)
        values = requests.get(self.url + "/api/settings", headers=self.headers, timeout=10).json()
        self.assertEqual(values["routing_preset"], "balanced")
        self.assertTrue(values["model_checks"])
        saved = requests.post(self.url + "/api/settings", headers=self.headers, timeout=10, json={
            "routing_preset": "fast", "model_checks": False, "default_project": "/tmp/project"})
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["routing_preset"], "fast")
        self.assertFalse(saved.json()["model_checks"])
        self.assertEqual(settings.load()["default_project"], "/tmp/project")
        bad = requests.post(self.url + "/api/settings", headers=self.headers, timeout=10,
                            json={"routing_preset": "warp"})
        self.assertEqual(bad.status_code, 400)

    def test_open_folder_endpoint_rejects_missing_dir(self):
        response = requests.post(self.url + "/api/desktop", headers=self.headers, timeout=10, json={
            "action": "open_folder", "path": str(self.root / "missing")})
        self.assertEqual(response.status_code, 400)


if __name__ == "__main__":
    unittest.main()
