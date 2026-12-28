"""RC70: multiple OpenAI-compatible endpoints and true text streaming."""

import io
import json
import os
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

import requests

import config.providers as providers_config
from codelaboon import compatible_endpoints as endpoints
from codelaboon.cli import CodelaboonCLI
from codelaboon.native_gateway import Gateway, early_stream_error, serve
from codelaboon.streaming import iter_text_lines, stream_bytes
from providers.compatible import CustomCompatibleProvider


class FakeResponse:
    def __init__(self, payload=None, status_code=200):
        self.payload = payload or {}
        self.status_code = status_code
        self.headers = {}

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def json(self):
        return self.payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def close(self):
        pass


class FakeTransport:
    def __init__(self, response=None, error=None):
        self.response = response
        self.error = error
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if self.error is not None:
            raise self.error
        return self.response


CATALOG = {"data": [
    {"id": "vendor/free-model:free"},
    {"id": "vendor/paid-model", "pricing": {"prompt": "0.001", "completion": "0.002"}},
    {"id": "vendor/zero-model", "pricing": {"prompt": "0", "completion": "0.00"}},
    {"id": "vendor/flagged-model", "isFree": True},
    {"id": "vendor/plain-model"},
    {"no-id": True},
]}


def kitani_provider(**overrides):
    values = {"api_key": "test-key", "models": [], "base_url": "https://api.kitani.ai/v1",
              "name": "Kitani", "free": True}
    values.update(overrides)
    return CustomCompatibleProvider(**values)


class CompatibleConfigTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        root = Path(self.directory.name)
        self._patches = [
            patch.object(providers_config, "CONFIG_DIR", root),
            patch.object(providers_config, "PROVIDERS_CONFIG_FILE", root / "providers.toml"),
            patch.dict(os.environ, {"CODELABOON_CONFIG_DIR": str(root)}),
        ]
        for item in self._patches:
            item.start()
            self.addCleanup(item.stop)

    def test_any_number_of_endpoints_roundtrip_as_providers(self):
        first = endpoints.add_endpoint(
            {"name": "Kitani", "base_url": "https://api.kitani.ai/v1",
             "api_key": "kitani-key", "free": True})
        second = endpoints.add_endpoint(
            {"name": "Other Endpoint", "base_url": "https://other.example/v1",
             "api_key": "other-key"})
        self.assertEqual((first["id"], second["id"]), ("kitani", "other_endpoint"))
        stored = providers_config.get_providers_config()["compatible"]["endpoints"]
        self.assertEqual([row["id"] for row in stored], ["kitani", "other_endpoint"])

        cli = CodelaboonCLI()
        cli.load_providers()
        kitani = cli.providers["kitani"]
        self.assertEqual(kitani.base_url, "https://api.kitani.ai/v1")
        self.assertTrue(kitani.free_lane)
        self.assertTrue(kitani.compatible_endpoint)
        self.assertFalse(cli.providers["other_endpoint"].free_lane)

    def test_validation_rejects_unsafe_base_urls(self):
        for url in ("http://example.com/v1",
                    "https://user:pass@example.com/v1",
                    "https://example.com/v1?key=secret",
                    "https://example.com/v1#fragment",
                    "example.com/v1",
                    ""):
            with self.assertRaises(ValueError, msg=url):
                endpoints.normalize_endpoint({"name": "Bad", "base_url": url})
        loopback = endpoints.normalize_endpoint(
            {"name": "Local", "base_url": "http://127.0.0.1:1234/v1"})
        self.assertEqual(loopback["base_url"], "http://127.0.0.1:1234/v1")

    def test_reserved_and_duplicate_slugs_get_unique_ids(self):
        first = endpoints.normalize_endpoint({"name": "Kitani", "base_url": "https://a.example/v1"}, {"kitani"})
        self.assertEqual(first["id"], "kitani_2")
        reserved = endpoints.normalize_endpoint({"name": "Free", "base_url": "https://a.example/v1"})
        self.assertEqual(reserved["id"], "compat_free")

    def test_update_and_remove(self):
        endpoints.add_endpoint({"name": "Kitani", "base_url": "https://api.kitani.ai/v1",
                                "api_key": "k1"})
        updated = endpoints.update_endpoint("kitani", {"free": True, "api_key": "k2"})
        self.assertTrue(updated["free"])
        self.assertEqual(updated["api_key"], "k2")
        removed = endpoints.remove_endpoint("Kitani")
        self.assertEqual(removed["id"], "kitani")
        self.assertEqual(endpoints.stored_endpoints(), [])

    def test_legacy_single_pair_becomes_one_endpoint(self):
        config = providers_config.get_providers_config()
        section = {"api_key": "legacy-key", "base_url": "https://api.kitani.ai/v1/",
                   "models": ["m1"]}
        self.assertTrue(providers_config.save_provider_config("compatible", section))
        stored = endpoints.stored_endpoints()
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0]["id"], "compatible")
        self.assertEqual(stored[0]["base_url"], "https://api.kitani.ai/v1")
        self.assertEqual(stored[0]["models"], ["m1"])
        self.assertIsNotNone(config)

    def test_disabled_and_invalid_rows_do_not_break_loading(self):
        section = {"api_key": "", "base_url": "", "models": [], "endpoints": [
            {"name": "Good", "base_url": "https://good.example/v1", "api_key": "k"},
            {"name": "Off", "base_url": "https://off.example/v1", "api_key": "k", "enabled": False},
            {"name": "Bad", "base_url": "http://insecure.example/v1", "api_key": "k"},
        ]}
        self.assertTrue(providers_config.save_provider_config("compatible", section))
        cli = CodelaboonCLI()
        cli.load_providers()
        self.assertIn("good", cli.providers)
        self.assertNotIn("off", cli.providers)
        self.assertNotIn("bad", cli.providers)

    def test_cli_add_list_sources_check(self):
        with patch.object(CustomCompatibleProvider, "transport", FakeTransport(FakeResponse(CATALOG))):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(endpoints.main(
                    ["add", "Kitani", "--base-url", "https://api.kitani.ai/v1",
                     "--free", "--api-key", "secret-key"]), 0)
            self.assertIn("kitani", out.getvalue())
            self.assertNotIn("secret-key", out.getvalue())

            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(endpoints.main(["list", "--json"]), 0)
            rows = json.loads(out.getvalue())
            self.assertEqual(rows[0]["id"], "kitani")
            self.assertNotIn("secret-key", json.dumps(rows))

            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(endpoints.main(["check", "--json"]), 0)
            checked = json.loads(out.getvalue())
            self.assertEqual(checked[0]["status"], "ok")
            self.assertTrue(checked[0]["exists"])
            self.assertEqual(len(checked[0]["models"]), 5)
            self.assertEqual(len(checked[0]["free_models"]), 5)  # free lane: all free

            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(endpoints.main(["sources", "--json"]), 0)
            sources = json.loads(out.getvalue())
            self.assertTrue(sources[0]["configured"])
            self.assertEqual(sources[0]["base_url"], "https://api.kitani.ai/v1")

    def test_configure_compatible_interactive(self):
        cli = CodelaboonCLI()
        cli.load_providers()
        out = io.StringIO()
        with patch("builtins.input", side_effect=["Kitani", "https://api.kitani.ai/v1", "y", ""]), \
                patch("getpass.getpass", return_value="interactive-key"), \
                redirect_stdout(out):
            cli.configure_provider("compatible")
        self.assertIn("kitani", cli.providers)
        self.assertTrue(cli.providers["kitani"].free_lane)


class CompatibleProviderCheckTests(unittest.TestCase):
    def test_free_models_detected_from_catalog_rows(self):
        provider = kitani_provider(free=False)
        provider.transport = FakeTransport(FakeResponse(CATALOG))
        checked = provider.check()
        self.assertEqual(checked["status"], "ok")
        self.assertTrue(checked["exists"])
        self.assertEqual(checked["models"], [
            "vendor/free-model:free", "vendor/paid-model", "vendor/zero-model",
            "vendor/flagged-model", "vendor/plain-model"])
        self.assertEqual(checked["free_models"], [
            "vendor/free-model:free", "vendor/zero-model", "vendor/flagged-model"])
        self.assertEqual(provider.free_models(), checked["free_models"])

    def test_free_lane_treats_every_model_as_free(self):
        provider = kitani_provider(free=True)
        provider.transport = FakeTransport(FakeResponse(CATALOG))
        self.assertEqual(len(provider.free_models()), 5)

    def test_check_classifies_dead_and_rejecting_endpoints(self):
        provider = kitani_provider()
        provider.transport = FakeTransport(FakeResponse({}, status_code=401))
        checked = provider.check()
        self.assertEqual((checked["status"], checked["exists"]), ("auth_required", True))

        provider.transport = FakeTransport(FakeResponse({}, status_code=404))
        checked = provider.check()
        self.assertEqual((checked["status"], checked["exists"]), ("missing", False))

        provider.transport = FakeTransport(error=requests.ConnectionError("refused"))
        checked = provider.check()
        self.assertEqual(checked["status"], "unreachable")
        self.assertEqual(checked["error"], "ConnectionError")
        self.assertNotIn("test-key", json.dumps(checked))

    def test_check_without_key_does_not_call_upstream(self):
        provider = kitani_provider(api_key="")
        provider.transport = FakeTransport(FakeResponse(CATALOG))
        checked = provider.check()
        self.assertEqual(checked["status"], "not_configured")
        self.assertEqual(provider.transport.calls, [])

    def test_remote_http_and_embedded_credentials_rejected(self):
        for url in ("http://api.example/v1", "https://key@example.com/v1",
                    "https://example.com/v1?x=1"):
            with self.assertRaises(ValueError, msg=url):
                kitani_provider(base_url=url)


class CompatibleGatewayTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self._env = patch.dict(os.environ, {
            "CODELABOON_CONFIG_DIR": self.directory.name,
            "CODELABOON_MODEL_CHECKS": "1", "CODELABOON_METRICS": "0"})
        self._env.start()
        self.addCleanup(self._env.stop)

    def test_models_routes_and_free_lane(self):
        free = kitani_provider(free=True)
        free.transport = FakeTransport(FakeResponse(CATALOG))
        paid = kitani_provider(free=False, name="PaidOne", base_url="https://paid.example/v1")
        paid.transport = FakeTransport(FakeResponse(CATALOG))
        gateway = Gateway({"kitani": free, "paidone": paid}, health_checks=False)
        rows = gateway.models()
        ids = [row["id"] for row in rows]
        self.assertIn("kitani/vendor/plain-model", ids)
        self.assertIn("paidone/vendor/plain-model", ids)
        self.assertIn("free", ids)
        self.assertEqual(gateway.routes("kitani/vendor/plain-model"),
                         [("kitani", "vendor/plain-model")])
        free_routes = gateway.routes("free")
        self.assertTrue(any(name == "kitani" for name, _ in free_routes))
        self.assertFalse(any(name == "paidone" for name, _ in free_routes))
        with self.assertRaises(ValueError):
            gateway.routes("nosuch/model")


class DripHandler(BaseHTTPRequestHandler):
    payloads = []

    def log_message(self, *args):
        pass

    def _frames(self, tokens):
        frames = []
        for token in tokens:
            frames.append("data: " + json.dumps({
                "choices": [{"delta": {"content": token}, "finish_reason": None}]}) + "\n\n")
        frames.append("data: " + json.dumps({
            "choices": [{"delta": {}, "finish_reason": "stop"}]}) + "\n\n")
        frames.append("data: [DONE]\n\n")
        return frames

    def send_frames(self, tokens):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        for index, frame in enumerate(self._frames(tokens)):
            self.wfile.write(frame.encode())
            self.wfile.flush()
            if index < len(tokens):
                time.sleep(0.25)

    def do_GET(self):
        if self.path.startswith("/json"):
            data = json.dumps({"choices": [{"message": {"content": "cached reply"}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if self.path.startswith("/drip-error"):
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Connection", "close")
            self.end_headers()
            role = "data: " + json.dumps(
                {"choices": [{"delta": {"role": "assistant"}, "finish_reason": None}]}) + "\n\n"
            self.wfile.write(role.encode())
            self.wfile.flush()
            time.sleep(0.05)
            error = "data: " + json.dumps({"error": {"message": "credit card required"}}) + "\n\n"
            self.wfile.write(error.encode())
            self.wfile.flush()
            return
        self.send_frames(["token0", "token1", "token2", "token3", "token4"])

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length) or b"{}")
        type(self).payloads.append(body)
        if not body.get("stream"):
            data = json.dumps({"model": body.get("model", "fixture"),
                               "choices": [{"message": {"content": "full reply"},
                                            "finish_reason": "stop"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        self.send_frames(["token0", "token1", "token2", "token3", "token4"])


class StreamingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        settings = patch.dict(os.environ, {"CODELABOON_CONFIG_DIR": directory.name})
        settings.start()
        self.addCleanup(settings.stop)

    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), DripHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def test_stream_bytes_yields_before_upstream_finishes(self):
        started = time.monotonic()
        arrivals = []
        with requests.get(self.base + "/drip", stream=True, timeout=10) as response:
            for chunk in stream_bytes(response):
                arrivals.append((time.monotonic() - started, chunk))
        self.assertTrue(arrivals)
        self.assertLess(arrivals[0][0], 0.4)
        self.assertGreater(arrivals[-1][0] - arrivals[0][0], 0.5)
        joined = b"".join(chunk for _, chunk in arrivals).decode()
        for token in ("token0", "token4", "[DONE]"):
            self.assertIn(token, joined)

    def test_early_stream_error_commits_early_and_replays(self):
        with requests.get(self.base + "/drip", stream=True, timeout=10) as response:
            started = time.monotonic()
            self.assertEqual(early_stream_error(response), "")
            self.assertLess(time.monotonic() - started, 0.4)
            replayed = b"".join(stream_bytes(response)).decode()
        self.assertIn("token0", replayed)
        self.assertIn("token4", replayed)
        self.assertIn("[DONE]", replayed)

    def test_stream_bytes_replays_body_consumed_via_json(self):
        # A non-streaming upstream on a free route: the prelude check reads
        # .json() (caching the body); the reply must still reach the client.
        with requests.get(self.base + "/json", stream=True, timeout=10) as response:
            self.assertEqual(early_stream_error(response), "")
            body = b"".join(stream_bytes(response)).decode()
        self.assertIn("cached reply", body)

    def test_early_stream_error_detects_upstream_gate(self):
        with requests.get(self.base + "/drip-error", stream=True, timeout=10) as response:
            self.assertIn("credit card", early_stream_error(response))

    def test_gateway_streams_chat_text_token_by_token(self):
        DripHandler.payloads.clear()
        provider = kitani_provider(base_url=self.base + "/v1")
        with serve({"kitani": provider}, port=0) as (gateway, url):
            started = time.monotonic()
            first_token_at = None
            seen = ""
            with requests.post(url + "/chat/completions", stream=True, timeout=10,
                               headers={"Authorization": f"Bearer {gateway.token}"},
                               json={"model": "kitani/fixture", "stream": True,
                                     "messages": [{"role": "user", "content": "hi"}]}) as response:
                self.assertEqual(response.status_code, 200)
                self.assertIn("text/event-stream", response.headers.get("Content-Type", ""))
                for chunk in response.iter_content(chunk_size=1):
                    seen += chunk.decode()
                    if first_token_at is None and "token0" in seen:
                        first_token_at = time.monotonic() - started
            total = time.monotonic() - started
        self.assertIsNotNone(first_token_at)
        self.assertLess(first_token_at, 0.45)
        self.assertGreater(total - first_token_at, 0.45)
        for token in ("token1", "token4", "[DONE]"):
            self.assertIn(token, seen)
        self.assertTrue(DripHandler.payloads[-1]["stream"])
        self.assertEqual(DripHandler.payloads[-1]["model"], "fixture")

    def test_gateway_nonstreaming_json_still_works(self):
        provider = kitani_provider(base_url=self.base + "/v1")
        with serve({"kitani": provider}, port=0) as (gateway, url):
            with requests.post(url + "/chat/completions", timeout=10,
                               headers={"Authorization": f"Bearer {gateway.token}"},
                               json={"model": "kitani/fixture", "stream": False,
                                     "messages": [{"role": "user", "content": "hi"}]}) as response:
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["choices"][0]["message"]["content"], "full reply")

    def test_iter_text_lines_over_real_response(self):
        with requests.get(self.base + "/drip", stream=True, timeout=10) as response:
            lines = list(iter_text_lines(response))
        self.assertTrue(any("token0" in line for line in lines))
        self.assertTrue(any("token4" in line for line in lines))


class FakeStreamResponse:
    status_code = 200
    headers = {"Content-Type": "text/event-stream"}

    def __init__(self, frames):
        self.frames = frames
        self.consumed = 0

    def iter_content(self, chunk_size=None, decode_unicode=False):
        for frame in self.frames:
            self.consumed += 1
            yield frame.encode() if isinstance(frame, str) else frame

    def close(self):
        pass


def chat_frame(content=None, finish=None, tool_calls=None):
    delta = {}
    if content:
        delta["content"] = content
    if tool_calls:
        delta["tool_calls"] = tool_calls
    return "data: " + json.dumps(
        {"choices": [{"delta": delta, "finish_reason": finish}]}) + "\n\n"


class BridgeStreamingTests(unittest.TestCase):
    def test_responses_bridge_emits_deltas_before_upstream_ends(self):
        frames = [chat_frame(), chat_frame("Hel"), chat_frame("lo "),
                  chat_frame("world", finish="stop"), "data: [DONE]\n\n"]
        upstream = FakeStreamResponse(frames)
        from codelaboon.responses_bridge import ResponsesResponse

        wrapped = ResponsesResponse(upstream, {"model": "free", "stream": True})
        events = wrapped.iter_content()
        deltas = []
        while True:
            block = next(events)
            payload = json.loads(block.decode().split("data: ", 1)[1])
            if payload["type"] == "response.output_text.delta":
                deltas.append(payload["delta"])
                # The first text delta must arrive before the upstream
                # generator is exhausted: streaming, not buffering.
                self.assertLess(upstream.consumed, len(frames))
                break
        rest = [json.loads(block.decode().split("data: ", 1)[1]) for block in events]
        self.assertEqual("".join(deltas), "Hel")
        completed = rest[-1]
        self.assertEqual(completed["type"], "response.completed")
        text = completed["response"]["output"][0]["content"][0]["text"]
        self.assertEqual(text, "Hello world")

    def test_responses_bridge_preserves_stream_flag(self):
        from codelaboon.responses_bridge import to_chat

        self.assertTrue(to_chat({"model": "free", "stream": True, "input": "hi"})["stream"])
        self.assertFalse(to_chat({"model": "free", "input": "hi"})["stream"])

    def test_anthropic_bridge_emits_deltas_before_upstream_ends(self):
        frames = [chat_frame("Hel"), chat_frame("lo", finish="stop"), "data: [DONE]\n\n"]
        upstream = FakeStreamResponse(frames)
        from codelaboon.anthropic_bridge import MessagesResponse

        wrapped = MessagesResponse(upstream, "free", True)
        events = wrapped.iter_content()
        first_delta = None
        for block in events:
            if b"text_delta" in block:
                first_delta = block
                self.assertLess(upstream.consumed, len(frames))
                break
        self.assertIsNotNone(first_delta)
        self.assertIn(b"Hel", first_delta)

    def test_measured_response_streams_with_none_chunk_size(self):
        from codelaboon.routing_metrics import MeasuredResponse

        frames = [chat_frame("Hel"), chat_frame("lo", finish="stop"), "data: [DONE]\n\n"]
        upstream = FakeStreamResponse(frames)
        provider = Mock()
        measured = MeasuredResponse(upstream, "kitani", provider, "fixture", "coding", time.monotonic())
        chunks = measured.iter_content(chunk_size=None)
        first = next(chunks)
        self.assertIn(b"Hel", first)
        self.assertLess(upstream.consumed, len(frames))
        rest = b"".join(chunks)
        self.assertIn(b"lo", rest)
        measured.close()


class WebCompatibleTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        root = Path(self.directory.name)
        for item in (patch.object(providers_config, "CONFIG_DIR", root),
                     patch.object(providers_config, "PROVIDERS_CONFIG_FILE", root / "providers.toml"),
                     patch.dict(os.environ, {"CODELABOON_CONFIG_DIR": str(root)})):
            item.start()
            self.addCleanup(item.stop)
        from codelaboon.web import create_server

        self.cli = Mock(providers={})
        self.server = create_server(0, self.cli)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.token = requests.get(self.url + "/api/session", timeout=10, headers={'Cookie': self.server.session_cookie()}).json()["token"]

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)

    def test_add_inspect_and_remove_endpoint_without_leaking_key(self):
        headers = {"X-Codelaboon-Token": self.token}
        response = requests.post(self.url + "/api/compatible", headers=headers, timeout=10, json={
            "name": "Kitani", "base_url": "https://api.kitani.ai/v1",
            "api_key": "web-secret-key", "free": True})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["endpoint"]["id"], "kitani")
        self.assertNotIn("web-secret-key", response.text)

        connections = requests.get(self.url + "/api/connections", headers=headers, timeout=10).json()
        self.assertEqual(connections["compatible"][0]["id"], "kitani")
        self.assertTrue(connections["compatible"][0]["configured"])
        self.assertNotIn("web-secret-key", json.dumps(connections))

        bad = requests.post(self.url + "/api/compatible", headers=headers, timeout=10, json={
            "name": "Bad", "base_url": "http://example.com/v1", "api_key": "x"})
        self.assertEqual(bad.status_code, 400)

        removed = requests.post(self.url + "/api/compatible/remove", headers=headers,
                                timeout=10, json={"endpoint": "kitani"})
        self.assertEqual(removed.status_code, 200)
        self.assertEqual(removed.json()["compatible"], [])


if __name__ == "__main__":
    unittest.main()
