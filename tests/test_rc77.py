"""RC77: News sources focus on actual free offers, not official-blog noise."""

import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from codelaboon import news, x_auth

NOW = datetime(2026, 12, 11, 12, 0, tzinfo=timezone.utc).timestamp()

RUNCOMPUTER_HTML = """
<table>
<tr><td>deepseek-v4.1-flash-1017</td><td>Gratis Off 100%</td><td>$0</td><td>$0</td><td>Gratis</td></tr>
<tr><td>deepseek-v4.1-flash</td><td></td><td>$0.103</td><td>$0.418</td><td>Tersedia</td></tr>
<tr><td>glm-5.3-flash</td><td>Off 13%</td><td>$0.098</td><td>$0.332</td></tr>
<tr><td>subq-savant-1.4</td><td></td><td>$0</td><td>$0</td><td>Gratis</td></tr>
</table>"""


def raw(title, snippet, url, source_url="", kind="search", published=NOW, **extra):
    item = {"title": title, "snippet": snippet, "url": url,
            "source": "Test", "source_url": source_url, "kind": kind,
            "published_at": published}
    item.update(extra)
    return item


class StrongOfferTests(unittest.TestCase):
    def test_customer_story_with_passing_free_word_is_excluded(self):
        # The RC75 top hit shape: an official customer story whose text
        # merely contains "free", with no actual offer.
        story = raw(
            "Legora is building the agentic operating system for legal work",
            "Legora uses ChatGPT to help lawyers do research for free "
            "inside their workflows every day.",
            "https://openai.com/index/legora", kind="official")
        self.assertEqual(news.enrich([story], NOW), [])

    def test_customer_story_url_is_downgraded_from_official(self):
        item = raw("Momentic builds software tests", "free tier for testing",
                   "https://openai.com/business/customer-stories/momentic",
                   kind="official")
        self.assertEqual(news.trust_tier(item), "press")

    def test_official_free_tier_announcement_still_ranks_top(self):
        offer = raw(
            "GPT-5 free tier API credits, limited time",
            "$50 in free credits for GPT-5 API, no credit card required",
            "https://openai.com/index/gpt-5-free-tier", kind="official")
        catalog = raw(
            "tiny-model-1b (free model on OpenRouter)",
            "Free model tiny/model:free via https://openrouter.ai/api/v1",
            "https://openrouter.ai/tiny/model", kind="catalog")
        rows = news.enrich([catalog, offer], NOW)
        self.assertEqual(len(rows), 2)
        self.assertIn("GPT-5", rows[0]["title"])
        self.assertGreater(rows[0]["score"], rows[1]["score"])

    def test_context_length_boosts_intelligence_ranking(self):
        base = raw("some-model (free model)", "a free model API",
                   "https://example.com/m", kind="catalog")
        small, _ = news.score_item({**base, "context_length": 8192}, NOW)
        large, _ = news.score_item({**base, "context_length": 1_048_576}, NOW)
        self.assertGreater(large, small)


class CatalogTests(unittest.TestCase):
    def test_openrouter_free_models_filters_paid_and_ranks_frontier_first(self):
        payload = {"data": [
            {"id": "someone/tiny-1b:free", "name": "Tiny 1B",
             "context_length": 8192, "description": "tiny help model",
             "pricing": {"prompt": "0", "completion": "0"}},
            {"id": "deepseek/deepseek-v4-flash:free",
             "name": "DeepSeek V4 Flash (free)", "context_length": 1048576,
             "description": "frontier flash model",
             "pricing": {"prompt": "0", "completion": "0"}},
            {"id": "openai/gpt-5", "name": "GPT-5", "context_length": 400000,
             "pricing": {"prompt": "0.001", "completion": "0.01"}},
        ]}
        items = news.parse_openrouter_free(payload)
        self.assertEqual(len(items), 2)  # paid GPT-5 excluded; :free kept
        self.assertEqual(items[0]["context_length"], 1048576)
        rows = news.enrich(items, NOW)
        self.assertIn("DeepSeek", rows[0]["title"])
        self.assertTrue(rows[0]["base_url"].endswith("/api/v1"))

    def test_runcomputer_only_zero_priced_rows_become_items(self):
        items = news.parse_runcomputer_free(RUNCOMPUTER_HTML)
        models = [item["title"].split(" ")[0] for item in items]
        self.assertIn("deepseek-v4.1-flash-1017", models)
        self.assertIn("subq-savant-1.4", models)
        self.assertNotIn("deepseek-v4.1-flash", models)
        self.assertNotIn("glm-5.3-flash", models)
        rows = news.enrich(items, NOW)
        self.assertTrue(rows)
        self.assertEqual(rows[0]["base_url"], "https://api.runcomputer.id/v1")
        self.assertEqual(rows[0]["trust"], "catalog")


    def test_runcomputer_text_fallback_does_not_bleed_into_next_row(self):
        # Live pricing markup is not always <tr> rows: a paid model
        # directly before a free one must not inherit its $0 prices.
        html = ("<div>deepseek-v4-pro $1.544 $3.326 Tersedia "
                "deepseek-v4.1-flash-1017 Gratis Off 100% $0 $0 Gratis "
                "deepseek-v4.1-flash-abliterated-fast $0.152 $0.571</div>")
        items = news.parse_runcomputer_free(html)
        models = [item["title"].split(" ")[0] for item in items]
        self.assertEqual(models, ["deepseek-v4.1-flash-1017"])


class XWatchlistTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.environment = patch.dict(
            os.environ, {"CODELABOON_CONFIG_DIR": str(Path(self.directory.name))},
            clear=True)
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def test_watchlist_handle_fetched_even_when_not_followed(self):
        def fake_get(url, token, user_agent=None):
            if url.endswith("/2/users/me"):
                return {"data": {"id": "42"}}
            if "followed_users" in url:
                return {"data": []}
            if "by/username/freemilk_ai" in url:
                return {"data": {"id": "7", "username": "freemilk_ai"}}
            if "/users/7/tweets" in url:
                return {"data": [{"id": "5", "created_at": "2026-12-11T10:00:00+00:00",
                                  "text": "DeepSeek V4.1 Flash on Runcomputer is free, "
                                          "no card, no top-up, just an API key"}]}
            return {"data": []}

        # freemilk_ai is only an example handle here, supplied the way
        # a user would via the environment — it is not a built-in default.
        with patch.dict(os.environ, {"CODELABOON_NEWS_X_WATCHLIST": "freemilk_ai"}), \
                patch.object(x_auth, "access_token", return_value="tok"), \
                patch.object(news, "_api_get", side_effect=fake_get):
            items = news.fetch_x_items()
        handles = [item["handle"] for item in items]
        self.assertIn("freemilk_ai", handles)
        rows = news.enrich(items, NOW)
        self.assertEqual(len(rows), 1)
        self.assertIn("Runcomputer", rows[0]["title"])

    def test_no_default_watchlist_accounts(self):
        self.assertEqual(news.x_watchlist(), [])

    def test_watchlist_env_extends_defaults(self):
        with patch.dict(os.environ,
                        {"CODELABOON_NEWS_X_WATCHLIST": "@extra_handle, freemilk_ai"}):
            watchlist = news.x_watchlist()
        self.assertIn("extra_handle", watchlist)
        self.assertEqual(watchlist.count("freemilk_ai"), 1)


if __name__ == "__main__":
    unittest.main()
