"""RC75: News channel — crawl parsing, trust/intelligence ranking, cache."""

import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from codelaboon import news
from config import providers as providers_config

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc).timestamp()
RECENT_RFC822 = "Thu, 11 Dec 2026 10:00:00 GMT"
OLD_RFC822 = "Fri, 11 Sep 2026 10:00:00 GMT"  # ~91 days before NOW

RSS = f"""<?xml version="1.0"?>
<rss version="2.0"><channel><title>Example</title>
<item><title>OpenAI offers GPT-5 on a free tier, limited time</title>
<link>https://openai.com/index/gpt-5-free?utm_source=news</link>
<description>$20 in free credits for the OpenAI-compatible API at
https://api.openai.com/v1 — Claude Sonnet users can test GPT-5 free.</description>
<pubDate>{RECENT_RFC822}</pubDate><source url="https://openai.com">OpenAI</source></item>
<item><title>Old offer</title><link>https://example.com/old</link>
<description>free tier expired</description><pubDate>{OLD_RFC822}</pubDate></item>
<item><title>New AI gadget announced</title><link>https://example.com/gadget</link>
<description>Available now for everyone.</description>
<pubDate>{RECENT_RFC822}</pubDate></item>
</channel></rss>"""

ATOM = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>Feed</title>
<entry><title>Gemini 3.1 Pro free credits</title>
<link href="https://blog.google/technology/ai/gemini-free"/>
<summary>Google Cloud gives free tier credits for Gemini 3.1 Pro.</summary>
<updated>2026-12-11T09:00:00+00:00</updated></entry></feed>"""

TELEGRAM = """
<div class="tgme_widget_message js-widget_message" data-post="freeoffers/42">
<div class="tgme_widget_message_text js-message_text">DeepSeek V4 free API credits,
OpenAI-compatible at https://api.deepseek.com/v1</div>
<a href="https://t.me/freeoffers/42"><time datetime="2026-12-11T11:00:00+00:00"></time></a></div>
"""


def raw(title, snippet, url, source_url="", kind="search", published=NOW):
    return {"title": title, "snippet": snippet, "url": url,
            "source": "Test", "source_url": source_url, "kind": kind,
            "published_at": published}


class NewsParsingTests(unittest.TestCase):
    def test_parse_rss_items(self):
        items = news.parse_feed(RSS, "Example", "search")
        self.assertEqual(len(items), 3)
        first = items[0]
        self.assertEqual(first["source_url"], "https://openai.com")
        self.assertAlmostEqual(first["published_at"], NOW - 7200, delta=1)

    def test_parse_atom_items(self):
        items = news.parse_feed(ATOM, "Feed", "official")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["url"],
                         "https://blog.google/technology/ai/gemini-free")
        self.assertIsNotNone(items[0]["published_at"])

    def test_parse_telegram_preview(self):
        items = news.parse_telegram(TELEGRAM, "freeoffers")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["url"], "https://t.me/freeoffers/42")
        self.assertEqual(items[0]["kind"], "social")
        self.assertIn("DeepSeek V4", items[0]["snippet"])


class NewsScoringTests(unittest.TestCase):
    TEXT = "GPT-5 free tier API"

    def test_official_beats_press_beats_social_for_same_offer(self):
        official, _ = news.score_item(raw(
            self.TEXT, self.TEXT, "https://openai.com/x",
            source_url="https://openai.com"), NOW)
        press, _ = news.score_item(raw(
            self.TEXT, self.TEXT, "https://techcrunch.com/x",
            source_url="https://techcrunch.com", kind="press"), NOW)
        social, _ = news.score_item(raw(
            self.TEXT, self.TEXT, "https://t.me/freeoffers/1",
            kind="social"), NOW)
        self.assertGreater(official, press)
        self.assertGreater(press, social)

    def test_scammy_paid_copy_is_penalised(self):
        clean, _ = news.score_item(raw(
            "free tier API credits", "free tier API credits",
            "https://groq.com/x", source_url="https://groq.com"), NOW)
        scammy, _ = news.score_item(raw(
            "free tier API credits airdrop!! you won claim your free tokens now",
            "crypto giveaway subscription required",
            "https://groq.com/x", source_url="https://groq.com"), NOW)
        self.assertLess(scammy, clean)

    def test_enrich_filters_stale_and_noise_and_extracts_actions(self):
        rows = news.enrich(news.parse_feed(RSS, "Example", "search"), NOW)
        titles = [row["title"] for row in rows]
        self.assertEqual(len(rows), 1)
        self.assertIn("GPT-5", titles[0])
        row = rows[0]
        self.assertEqual(row["trust"], "official")
        self.assertEqual(row["base_url"], "https://api.openai.com/v1")
        self.assertIn("gpt-5", row["models"])
        self.assertIn("limited-time", row["tags"])
        self.assertIn("openai-compatible", row["tags"])

    def test_dedup_ignores_tracking_parameters(self):
        a = raw("Same title here", "free tier", "https://example.com/x?utm_campaign=a")
        b = raw("Same title here", "free tier", "https://example.com/x?utm_campaign=b")
        c = raw("Other title", "free tier", "https://example.com/y")
        self.assertEqual(len(news.dedup([a, b, c])), 2)


class NewsCollectTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.environment = patch.dict(os.environ, {
            "CODELABOON_CACHE_DIR": str(self.root / "cache"),
            "CODELABOON_CONFIG_DIR": str(self.root / "config"),
        }, clear=True)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        # add_from_news writes providers.toml, whose path is an
        # import-time constant; patch it so tests never touch the
        # developer's real configuration (see test_rc70).
        for item in (
            patch.object(providers_config, "CONFIG_DIR", self.root / "config"),
            patch.object(providers_config, "PROVIDERS_CONFIG_FILE",
                         self.root / "config" / "providers.toml"),
        ):
            item.start()
            self.addCleanup(item.stop)

    def test_collect_crawls_once_then_serves_cache(self):
        calls = []

        def fake_get(url):
            calls.append(url)
            if url == "https://openai.com/news/rss.xml":
                return RSS
            raise RuntimeError("dead feed")

        with patch.object(news, "_get", side_effect=fake_get):
            payload = news.collect(force=True, now=NOW)
            first_count = len(calls)
            again = news.collect(now=NOW + 60)
        self.assertGreater(first_count, 0)
        self.assertEqual(len(calls), first_count)  # cache hit, no new crawl
        self.assertEqual(again["fetched_at"], payload["fetched_at"])
        self.assertEqual(len(payload["items"]), 1)
        self.assertEqual(payload["items"][0]["trust"], "official")
        statuses = {row["name"]: row["status"] for row in payload["sources"]}
        self.assertEqual(statuses["OpenAI News"], "ok")

    def test_collect_falls_back_to_stale_cache_on_total_failure(self):
        with patch.object(news, "_get", return_value=RSS):
            good = news.collect(force=True, now=NOW)

        def boom(url):
            raise RuntimeError("offline")

        with patch.object(news, "_get", side_effect=boom):
            stale = news.collect(force=True, now=NOW + 10)
        self.assertTrue(stale["stale"])
        self.assertEqual(stale["items"], good["items"])

    def test_add_from_news_registers_compatible_endpoint(self):
        row = news.add_from_news("https://api.example.com/v1", "Example Co",
                                 "https://example.com/signup", free=True)
        self.assertEqual(row["base_url"], "https://api.example.com/v1")
        self.assertTrue(row["free"])
        self.assertEqual(row["signup_url"], "https://example.com/signup")


if __name__ == "__main__":
    unittest.main()
