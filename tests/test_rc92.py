import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import desktop_apps, operator_agent, vault
from providers import browser_custom
from providers.browser_sites import SITES, is_browser_model


class Isolated(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        environment = patch.dict(os.environ, {"CODELABOON_CONFIG_DIR": str(self.root / "config"),
                                              "CODELABOON_DATA_DIR": str(self.root / "data")})
        environment.start()
        self.addCleanup(environment.stop)
        self.addCleanup(self.forget_custom_sites)

    def forget_custom_sites(self):
        for site in [site for site, row in SITES.items() if row.get("custom")]:
            del SITES[site]


class CustomSiteTests(Isolated):
    def test_add_register_and_remove(self):
        row = browser_custom.add({"name": "My Chat!", "url": "https://www.chat.example.com/c",
                                  "selectors": {"composer": "textarea#q"}})
        self.assertEqual(row["id"], "web_my_chat")
        self.assertEqual(SITES["web_my_chat"]["domains"], ("chat.example.com",))
        self.assertTrue(is_browser_model("web_my_chat/web-default"))
        self.assertEqual(browser_custom.override("web_my_chat"),
                         {"composer": ["textarea#q"], "label": "My Chat!"})
        self.assertTrue(browser_custom.remove("web_my_chat"))
        self.assertNotIn("web_my_chat", SITES)

    def test_builtin_selectors_can_be_overridden_without_replacing_the_site(self):
        browser_custom.add({"id": "deepseek", "selectors": {"send": ["button.new"]}})
        self.assertEqual(browser_custom.override("deepseek"), {"send": ["button.new"]})
        self.assertFalse(SITES["deepseek"].get("custom"))

    def test_rejects_unsafe_addresses_and_unknown_selectors(self):
        for raw in ({"name": "a", "url": "http://example.com/"},
                    {"name": "a", "url": "https://user:pw@example.com/"},
                    {"name": "a", "url": "https://example.com/", "selectors": {"script": "x"}},
                    {"name": "!!!", "url": "https://example.com/"}):
            with self.assertRaises(ValueError):
                browser_custom.normalize(raw)


class VaultTests(Isolated):
    def test_round_trip_and_tamper_detection(self):
        config = self.root / "config"
        config.mkdir()
        (config / "providers.toml").write_text('[x]\napi_key = "secret-value"\n', encoding="utf-8")
        (config / "unrelated.log").write_text("no", encoding="utf-8")
        text = vault.seal(vault.collect(), "a long passphrase")
        self.assertNotIn("secret-value", text)
        self.assertNotIn(base64.b64encode(b"secret-value").decode(), text)
        payload = vault.unseal(text, "a long passphrase")
        self.assertEqual(list(payload["files"]), ["providers.toml"])
        with self.assertRaisesRegex(ValueError, "Wrong passphrase"):
            vault.unseal(text, "another passphrase")
        document = json.loads(text)
        document["data"] = base64.b64encode(b"x" * 64).decode()
        with self.assertRaises(ValueError):
            vault.unseal(json.dumps(document), "a long passphrase")

    def test_short_passphrase_and_costly_parameters_are_refused(self):
        with self.assertRaises(ValueError):
            vault.seal({}, "short")
        document = json.loads(vault.seal({}, "a long passphrase"))
        document["kdf"]["n"] = 2 ** 30
        with self.assertRaisesRegex(ValueError, "not a Codelaboon export"):
            vault.unseal(json.dumps(document), "a long passphrase")

    def test_restore_ignores_other_paths_and_keeps_existing_files(self):
        config = self.root / "config"
        config.mkdir()
        (config / "settings.json").write_text("old", encoding="utf-8")
        encoded = base64.b64encode(b"new").decode()
        payload = {"files": {"../escape-session.json": encoded, "evil.py": encoded, "settings.json": encoded}}
        result = vault.restore(payload, report=lambda _: None)
        self.assertEqual(result["kept"], ["settings.json"])
        self.assertEqual(result["files"], [])
        self.assertFalse((self.root / "escape-session.json").exists())
        vault.restore(payload, overwrite=True, report=lambda _: None)
        self.assertEqual((config / "settings.json").read_text(), "new")
        self.assertEqual([p.read_text() for p in config.glob("backups/*/settings.json")], ["old"])


class FakeDevice:
    def __init__(self):
        self.actions = []

    def observe(self):
        return b"png", 800, 600

    def act(self, action):
        self.actions.append(action["action"])


class OperatorTests(Isolated):
    def run_replies(self, replies, *, approval="sensitive", answer=True):
        device, asked = FakeDevice(), []
        run = operator_agent.Run("open settings", "p/vision", approval=approval)

        def approve(step, action):
            asked.append(action["action"])
            return answer

        with patch.object(operator_agent.time, "sleep"):
            state = run.execute(device=device, ask=lambda messages: replies.pop(0), approve=approve)
        return state, device.actions, asked

    def test_acts_until_done_and_asks_only_for_sensitive_steps(self):
        state, actions, asked = self.run_replies([
            '{"action":"click","x":1,"y":2,"target":"Settings tab"}',
            'Sure: {"action":"click","x":3,"y":4,"target":"Authorize app"}',
            '{"action":"done","summary":"open"}'])
        self.assertEqual((state["status"], actions, asked), ("done", ["click", "click"], ["click"]))

    def test_denial_stops_before_acting(self):
        state, actions, _ = self.run_replies(
            ['{"action":"key","keys":["enter"]}'], answer=False)
        self.assertEqual((state["status"], actions), ("declined", []))

    def test_saving_a_key_asks_even_in_auto_mode(self):
        action = {"action": "save_provider", "name": "a", "base_url": "https://a.example/v1"}
        self.assertTrue(operator_agent.needs_approval(action, "auto"))
        self.assertFalse(operator_agent.needs_approval({"action": "click", "sensitive": True}, "auto"))

    def test_stops_for_the_user_and_after_repeated_nonsense(self):
        self.assertEqual(self.run_replies(['{"action":"need_user","reason":"password"}'])[0]["status"], "needs_user")
        self.assertEqual(self.run_replies(["no"] * 4)[0]["status"], "failed")

    def test_clipboard_must_hold_a_key(self):
        with patch.object(operator_agent, "read_clipboard", return_value="https://example.com/page"):
            with self.assertRaisesRegex(ValueError, "does not hold"):
                operator_agent.save_provider("a", "https://a.example/v1")

    def test_run_ids_cannot_escape_the_runs_folder(self):
        with self.assertRaises(ValueError):
            operator_agent.read("../../config")


class DesktopAppTests(unittest.TestCase):
    def test_profiles_point_at_the_local_proxy_without_secrets(self):
        rows = {row["id"]: row for row in desktop_apps.detect("free", 8766)}
        self.assertIn('wire_api = "responses"', "\n".join(rows["codex"]["steps"]))
        self.assertIn("http://127.0.0.1:8766", "\n".join(rows["claude-desktop"]["steps"]))
        self.assertEqual(rows["antigravity"]["mode"], "unsupported")


class ManagedAppTests(Isolated):
    def setUp(self):
        super().setUp()
        environment = patch.dict(os.environ, {"CODEX_HOME": str(self.root / "codex"),
                                              "LOCALAPPDATA": str(self.root / "local")})
        environment.start()
        self.addCleanup(environment.stop)

    def test_codex_setup_keeps_other_settings_and_restores_the_originals(self):
        import tomllib

        path = desktop_apps.codex_config_path()
        path.parent.mkdir(parents=True)
        path.write_text('model = "old"\napproval_policy = "never"\n\n[mcp_servers.x]\ncommand = "x"\n',
                        encoding="utf-8")
        desktop_apps.setup("codex", "free", 8766)
        desktop_apps.setup("codex", "deepseek/web-default", 8766)
        value = tomllib.loads(path.read_text(encoding="utf-8"))
        self.assertEqual((value["model"], value["model_provider"]), ("deepseek/web-default", "codelaboon"))
        self.assertEqual(value["mcp_servers"]["x"]["command"], "x")
        self.assertTrue(value["model_providers"]["codelaboon"]["http_headers"]["Authorization"].startswith("Bearer "))
        desktop_apps.restore("codex")
        value = tomllib.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(value, {"model": "old", "approval_policy": "never", "mcp_servers": {"x": {"command": "x"}}})

    def test_codex_setup_without_a_config_leaves_nothing_behind(self):
        desktop_apps.setup("codex")
        desktop_apps.restore("codex")
        self.assertFalse(desktop_apps.codex_config_path().exists())

    @unittest.skipUnless(os.name == "nt", "path layout under LOCALAPPDATA")
    def test_claude_setup_and_restore_keep_the_previous_configuration_applied(self):
        library = desktop_apps.claude_library()
        library.mkdir(parents=True)
        (library / "_meta.json").write_text(json.dumps({"appliedId": "mine", "entries": [{"id": "mine"}]}))
        desktop_apps.setup("claude-desktop", "free", 8766, ["deepseek/web-default"])
        meta = json.loads((library / "_meta.json").read_text())
        written = json.loads((library / (meta["appliedId"] + ".json")).read_text())
        self.assertEqual(written["inferenceProvider"], "gateway")
        self.assertEqual([row["name"] for row in written["inferenceModels"]], ["free", "deepseek/web-default"])
        desktop_apps.restore("claude-desktop")
        meta = json.loads((library / "_meta.json").read_text())
        self.assertEqual((meta["appliedId"], meta["entries"]), ("mine", [{"id": "mine"}]))


class GatewayTests(Isolated):
    def test_apps_reach_a_website_provider_over_all_three_apis(self):
        import requests

        from codelaboon.native_gateway import serve

        browser_custom.add({"name": "site", "url": "https://chat.example.com/"})
        provider = browser_custom.provider_class("web_site")("")
        with patch.object(provider, "validate_api_key", return_value=True), \
                patch.object(provider, "_bridge", return_value="pong"), serve({"web_site": provider}) as (gateway, url):
            headers = {"Authorization": "Bearer " + gateway.token}
            model = "web_site/web-default"
            for path, body in (
                    ("/chat/completions", {"messages": [{"role": "user", "content": "ping"}]}),
                    ("/messages", {"max_tokens": 50, "messages": [{"role": "user", "content": "ping"}]}),
                    ("/responses", {"input": "ping"})):
                response = requests.post(url + path, json=dict(body, model=model), headers=headers, timeout=20)
                self.assertEqual(response.status_code, 200, (path, response.text))
                self.assertIn("pong", response.text, path)


if __name__ == "__main__":
    unittest.main()
