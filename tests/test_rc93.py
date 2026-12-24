import json
import os
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch

from codelaboon import desktop_apps, free_auto, model_health, news
from providers import browser_chat, browser_sites


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


class Isolated(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        environment = patch.dict(os.environ, {
            "CODELABOON_CONFIG_DIR": str(self.root), "CODEX_HOME": str(self.root / "codex"),
            "CODELABOON_MODEL_CHECKS": "0", "CODELABOON_METRICS": "0"})
        environment.start()
        self.addCleanup(environment.stop)


class MuseTests(Isolated):
    def test_muse_is_a_browser_provider_outside_free_routing(self):
        self.assertEqual(browser_sites.SITES["muse"]["start_url"], "https://muse.ai/")
        self.assertIn("muse", browser_chat.PROVIDER_CLASSES)
        self.assertTrue(browser_sites.is_browser_model("muse/web-default"))
        self.assertNotIn("muse", {row.provider for row in free_auto.CATALOG})
        self.assertFalse(model_health.is_free_provider("muse", browser_chat.MuseProvider("")))
        script = Path("codelaboon/integrations/chat-browser/cdp-automation.js").read_text(encoding="utf-8")
        self.assertIn('"muse.ai"', script)

    def test_without_a_headless_browser_it_does_not_try_the_extension(self):
        missing = browser_chat.browser_headless.BrowserUnavailableError("no browser")
        with patch.object(browser_chat.browser_headless, "chat", side_effect=missing), \
                patch.object(browser_chat, "extension_chat") as extension, \
                self.assertRaisesRegex(ValueError, "no browser"):
            browser_chat.bridge_chat("hi", site="muse")
        extension.assert_not_called()


class NewsTests(unittest.TestCase):
    FEED = """<rss><channel><item>
      <title>Free 300 million token allocation for a new model - Example Wire</title>
      <link>https://news.example.com/a</link>
      <description>&lt;a href="https://news.example.com/a"&gt;Free token offer&lt;/a&gt; &lt;font&gt;Wire&lt;/font&gt;</description>
    </item><item><title>Bad link</title><link>javascript:alert(1)</link></item></channel></rss>"""

    def test_feed_text_has_no_markup_and_only_web_links(self):
        rows = news.parse_feed(self.FEED, "Search", "search")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["snippet"], "Free token offer Wire")

    def test_offers_worded_freely_are_recognised_and_listicles_rank_lower(self):
        self.assertTrue(news.has_strong_offer("Free 300 million token allocation for GLM"))
        self.assertTrue(news.has_strong_offer("The API is now free for developers"))
        self.assertFalse(news.has_strong_offer("Feel free to read our customer story"))
        offer = {"title": "New model free tier", "kind": "search", "url": "https://x.example"}
        bait = dict(offer, title="Best free models: pricing 2026 and free tier")
        self.assertGreater(news.score_item(offer)[0], news.score_item(bait)[0])

    def test_the_same_story_from_two_publishers_appears_once(self):
        rows = [{"title": f"Model X is free - {name}", "kind": "search", "url": f"https://{name}.example"}
                for name in ("one", "two")]
        self.assertEqual(len(news.dedup(rows)), 1)

    def test_media_models_billed_per_item_are_not_listed_as_free(self):
        zero = {"prompt": "0", "completion": "0"}
        rows = news.parse_openrouter_free({"data": [
            {"id": "a/text", "pricing": zero},
            {"id": "a/song", "pricing": zero, "description": "Songs are $0.10 each."},
            {"id": "a/video", "pricing": zero, "architecture": {"output_modalities": ["video"]}},
            {"id": "a/image", "pricing": dict(zero, image="0.04")}]})
        self.assertEqual([row["url"] for row in rows], ["https://openrouter.ai/a/text"])


class DesktopRouteTests(Isolated):
    def test_both_app_protocols_reach_a_browser_model_through_the_gateway(self):
        from codelaboon.native_gateway import serve
        from codelaboon.proxy import credential

        provider = browser_chat.MuseProvider("")
        browser_chat.enable_site("muse")
        port = free_port()
        with patch.object(browser_chat, "bridge_chat", return_value="ready"), \
                serve({"muse": provider}, port=port, token=credential(self.root / "proxy.token")):
            self.assertEqual(desktop_apps.gateway_state(port), "ours")
            for app in desktop_apps.MANAGED:
                self.assertIn("ready", desktop_apps.verify(app, "muse/web-default", port))
        self.assertEqual(desktop_apps.gateway_state(port), "")

    def test_a_port_held_by_another_program_changes_no_settings(self):
        with socket.socket() as other:
            other.bind(("127.0.0.1", 0))
            other.listen()
            with self.assertRaisesRegex(ValueError, "another program"):
                desktop_apps.launch("codex", "free", other.getsockname()[1])
        self.assertFalse(desktop_apps.codex_config_path().exists())

    def test_the_background_gateway_starts_is_reused_and_stops_on_restore(self):
        port = free_port()
        self.addCleanup(desktop_apps.stop_gateway)
        with patch.object(desktop_apps, "open_app", return_value=False):
            desktop_apps.launch("codex", "free", port)
        self.assertEqual(desktop_apps.gateway_state(port), "ours")
        self.assertFalse(desktop_apps.start_gateway("free", port))
        desktop_apps.restore("codex")
        for _ in range(50):
            if not desktop_apps.gateway_state(port):
                break
        self.assertEqual(desktop_apps.gateway_state(port), "")


if __name__ == "__main__":
    unittest.main()
