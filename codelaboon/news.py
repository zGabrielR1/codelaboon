"""News channel: free AI/provider offers, crawled and ranked.

``codelaboon news`` (and the web News page) collect announcements about
free models, free API tiers/credits and new OpenAI-compatible providers
from public feeds only — official provider blogs, Google/Bing News RSS
searches, and (when configured) public Telegram channels via their
``t.me/s/<channel>`` preview pages. Login-walled feeds are read through
the user's own account, authenticated with OAuth in the CLI
(``codelaboon news login x|reddit``): X contributes the followed
official accounts' timelines, Reddit contributes subreddit search.
Telegram has no OAuth (private channels need MTProto, a phone login),
so only public preview pages are crawled there.

Ranking prefers intelligence and real offers over noise: an item's
score is dominated by source trust (an official provider domain beats
press, which beats aggregators/social), then free-offer signals, an
OpenAI-compatible-API signal, frontier-model intelligence hints, and
recency. Scammy or paid-only items are penalised. Results are cached on
disk (``news.json`` in the cache dir) so the page loads instantly and a
failed crawl falls back to the last good feed.

When an item names an OpenAI-compatible ``/v1`` base URL it can be added
as a compatible endpoint in one click (web page) using the existing
``compatible_endpoints`` machinery.
"""

import argparse
import html as html_lib
import json
import os
import re
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from xml.etree import ElementTree

import requests

# --- source catalogue -------------------------------------------------

# Official provider feeds: name, feed URL. Fetch failures are tolerated
# per source and reported in the payload's source status.
OFFICIAL_FEEDS = (
    ("OpenAI News", "https://openai.com/news/rss.xml"),
    ("Google AI Blog", "https://blog.google/technology/ai/rss/"),
    ("GitHub Changelog", "https://github.blog/changelog/feed/"),
    ("Cursor Changelog", "https://cursor.com/changelog/rss.xml"),
)

PRESS_FEEDS = (
    ("TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("The Verge", "https://www.theverge.com/rss/index.xml"),
    ("Hacker News (free offers)", "https://hnrss.org/newest?q=free+api+credits+llm"),
)

# Public news-search RSS endpoints; trust is judged per result by the
# publisher domain Google/Bing attribute the story to.
SEARCH_QUERIES = (
    "free API credits AI model limited time",
    '"free tier" LLM API free models',
    '"OpenAI-compatible" API free model provider',
    '"no credit card" free API key AI model',
    '"free credits" API DeepSeek OR GLM OR Qwen',
    "site:openai.com free ChatGPT API credits",
    "site:blog.google Gemini free AI",
    "site:anthropic.com Claude free credits",
    "site:cursor.com free credits AI coding",
    "site:runcomputer.id free model",
    "actually free AI API no top-up no card",
    '"just an API key" free AI model API no card',
    '"free forever" LLM API "no credit card" provider',
    '"no top-up" free model API key provider launch',
)

OFFICIAL_HOSTS = (
    "openai.com", "chatgpt.com", "anthropic.com", "claude.ai",
    "google.com", "blog.google", "deepmind.google", "ai.google",
    "cursor.com", "github.com", "github.blog", "microsoft.com",
    "groq.com", "cerebras.ai", "mistral.ai", "openrouter.ai",
    "deepseek.com", "nvidia.com", "x.ai", "meta.ai", "cohere.com",
    "together.ai", "fireworks.ai", "perplexity.ai", "huggingface.co",
    "cloud.google.com", "codeassist.google.com",
)
PRESS_HOSTS = (
    "techcrunch.com", "theverge.com", "wired.com", "arstechnica.com",
    "venturebeat.com", "thenextweb.com", "bloomberg.com", "reuters.com",
    "technologyreview.com", "ycombinator.com", "news.ycombinator.com",
)

TRUST_SCORE = {"official": 40, "press": 25, "search": 15, "social": 8,
               "catalog": 22}

OPENROUTER_FREE_MODELS_URL = "https://openrouter.ai/api/v1/models"
RUNCOMPUTER_URL = "https://runcomputer.id"
RUNCOMPUTER_BASE_URL = "https://api.runcomputer.id/v1"
# No default X watchlist accounts: example accounts are not hardcoded.
# Users who know free-offer accounts can set CODELABOON_NEWS_X_WATCHLIST
# (comma-separated handles); new actually-free providers are otherwise
# discovered through the search queries and catalog sources below.
DEFAULT_X_WATCHLIST = ()

# X handles whose posts count as official-provider announcements when
# the signed-in user follows them.
OFFICIAL_X_HANDLES = {
    "openai", "openaiapi", "googledeepmind", "geminiai", "anthropicai",
    "claudeai", "cursor_ai", "github", "groqinc", "mistralai",
    "perplexity_ai", "deepseek_ai", "togethercompute", "xai",
    "nvidiaai", "microsoftai", "cohere", "huggingface",
}
REDDIT_SUBREDDITS = ("LocalLLaMA", "OpenAI", "GeminiAI")
REDDIT_QUERIES = ("free credits", "free tier API")
MAX_AGE_SECONDS = 90 * 86400
DEFAULT_TTL_SECONDS = 6 * 3600
FORMAT = 3  # Bump when parsing changes so an old cache is crawled again.
MIN_SCORE = 30

# --- scoring ----------------------------------------------------------

_FREE_PHRASES = (
    ("free tier", 15), ("free credits", 14), ("free model", 12),
    ("free api", 12), ("no credit card", 6), ("limited-time", 10),
    ("limited time", 10), ("actually free", 12), ("no card", 6),
    ("not a trial", 6),
)
_FRONTIER = (
    (r"\b(gpt-5|gpt 5|codex)\b", 13),
    (r"\b(claude (opus|sonnet)|opus 4|sonnet 4)\b", 13),
    (r"\b(gemini [0-9.]+ pro|gemini [0-9.]+-pro)\b", 12),
    (r"\b(grok-[34]|deepseek-(r1|v4)|deepseek (r1|v4)|glm-[45]|qwen[0-9]?-(max|235b|3))\b", 11),
    (r"\b(frontier model|frontier ai)\b", 8),
)
_PENALTIES = (
    ("airdrop", 18), ("crypto giveaway", 18), ("you won", 15),
    ("claim your free tokens now", 15), ("subscription required", 10),
    ("paid plan", 6), ("customer stor", 14), ("case study", 10),
    ("into paid subscriptions", 12), ("announces partnership", 6),
    ("partnering with", 6),
    # Search-bait round-ups, not announcements.
    ("pricing 20", 12), ("best free", 12), ("top 10", 12), ("alternatives", 8),
    ("how to", 10), ("guide", 8), ("courses", 20), ("crypto", 15), ("student", 8),
)
_STRONG_FREE_PHRASES = (
    "free tier", "free credits", "free credit", "free model", "free api",
    "no credit card", "no top-up", "no top up", "off 100%", "100% off",
    "$0", "gratis", "actually free", "no card", "not a trial",
)
_MODEL_PATTERNS = (
    r"gpt-[0-9][0-9a-z.\-]*", r"claude[0-9a-z.\-]*", r"gemini[0-9a-z.\-]*",
    r"deepseek[0-9a-z.\-]*", r"glm-[0-9][0-9a-z.\-]*",
    r"qwen[0-9a-z.\-]*", r"grok-[0-9][0-9a-z.\-]*",
    r"llama[ -]?[0-9][0-9a-z.\-]*", r"mistral[0-9a-z.\-]*",
    r"codex[0-9a-z.\-]*",
)
_BASE_URL_RE = re.compile(
    r"https://[a-z0-9.\-]+(?::\d+)?(?:/[a-z0-9._\-~%]+)*/v1\b")
_TRACKING = {"utm_source", "utm_medium", "utm_campaign", "utm_term",
             "utm_content", "fbclid", "gclid", "ref"}


def _host(url):
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


# "Free 300 million token allocation", "the API is now free", and the like.
_OFFER_RE = re.compile(
    r"\bfree\b[^.!?]{0,40}\b(tokens?|credits?|api|tier|access|quota|usage|plan)\b|"
    r"\b(tokens?|credits?|api|models?|access)\b[^.!?]{0,40}\b(for free|free of charge|now free)\b|"
    r"\b(is|are|now|makes? [^.!?]{0,40}) free\b(?! and open)|\bfree (to use|in [a-z]+code|access|trial of)\b|"
    r"\b(add|use|get|try)\b[^.!?]{0,60}\bfor free\b")


def has_strong_offer(text):
    """A concrete free offer, as opposed to the word "free" in passing."""
    lowered = (text or "").lower()
    if any(phrase in lowered for phrase in _STRONG_FREE_PHRASES):
        return True
    if re.search(r"\$\s?\d+(\.\d+)?\s?(in )?(free )?(credits|credit)", lowered):
        return True
    if ("limited time" in lowered or "limited-time" in lowered) and "free" in lowered:
        return True
    return bool(_OFFER_RE.search(lowered) or re.search(r":[a-z0-9.\-]+free\b", lowered))


def trust_tier(item):
    """Official domain > press > search aggregator > social."""
    if str(item.get("handle") or "").lower() in OFFICIAL_X_HANDLES:
        return "official"
    if item.get("kind") == "catalog":
        return "catalog"
    path = urlsplit(item.get("url") or "").path.lower()
    if "/customer-stories/" in path or "/ads/" in path:
        return "press"  # marketing stories are not provider offers
    if item.get("kind") == "official":
        return "official"
    if item.get("kind") == "social":
        return "social"
    host = _host(item.get("source_url") or item.get("url") or "")
    if any(host == suffix or host.endswith("." + suffix)
           for suffix in OFFICIAL_HOSTS):
        return "official"
    if any(host == suffix or host.endswith("." + suffix)
           for suffix in PRESS_HOSTS):
        return "press"
    if item.get("kind") == "press":
        return "press"
    return "search"


def extract_models(text):
    found = []
    for pattern in _MODEL_PATTERNS:
        for match in re.findall(pattern, text.lower()):
            token = match.strip("-. ")
            if token and token not in found:
                found.append(token)
    return found[:8]


def extract_base_url(text):
    matches = _BASE_URL_RE.findall(text or "")
    return matches[0].rstrip("/") if matches else ""


def score_item(item, now=None):
    """Return (score 0-100, tags) for a raw item dict."""
    now = time.time() if now is None else now
    text = (str(item.get("title") or "") + " " +
            str(item.get("snippet") or "")).lower()
    tags = []
    tier = trust_tier(item)
    tags.append(tier)
    score = TRUST_SCORE[tier]
    for phrase, points in _FREE_PHRASES:
        if phrase in text:
            score += points
            tags.append("free-tier")
    if re.search(r"\$\s?\d+(\.\d+)?\s?(in )?(free )?(credits|credit)", text):
        score += 10
        tags.append("credits")
    if "limited time" in text or "limited-time" in text:
        tags.append("limited-time")
    if "openai-compatible" in text or "openai compatible" in text:
        score += 14
        tags.append("openai-compatible")
    if extract_base_url(item.get("snippet") or item.get("title") or ""):
        score += 10
        if "openai-compatible" not in tags:
            tags.append("openai-compatible")
    elif " api " in f" {text} ":
        score += 3
        tags.append("api")
    if has_strong_offer(text):
        score += 8
    if re.match(r"\s*\d+ ", text):
        score -= 12  # "7 free ..." round-ups
    for pattern, points in _FRONTIER:
        if re.search(pattern, text):
            score += points
    context = item.get("context_length") or 0
    if context >= 1_000_000:
        score += 6
    elif context >= 262_144:
        score += 4
    elif context >= 131_072:
        score += 2
    if item.get("published_at"):
        age_days = max(0.0, (now - item["published_at"]) / 86400.0)
        if age_days <= 2:
            score += 10
        elif age_days <= 7:
            score += 7
        elif age_days <= 30:
            score += 4
        elif age_days <= 90:
            score += 1
    for phrase, points in _PENALTIES:
        if phrase in text:
            score -= points
    if "free" in text and not has_strong_offer(text):
        score += 2  # the word alone is weak evidence of an offer
    elif has_strong_offer(text) and "subscription required" not in text:
        tags.append("free")
    deduped = list(dict.fromkeys(tags))
    return max(0, min(100, score)), deduped


def canonical_url(url):
    try:
        parts = urlsplit(url or "")
    except ValueError:
        return str(url or "")
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if k.lower() not in _TRACKING and not k.lower().startswith("utm_")]
    return urlunsplit((parts.scheme, parts.netloc.lower(),
                       parts.path.rstrip("/") or "/", urlencode(query), ""))


def _plain(text):
    """Feed text without markup; search feeds put whole links in descriptions."""
    text = html_lib.unescape(str(text or ""))
    text = re.sub(r"<[^>]*(>|$)", " ", text)
    return re.sub(r"\s+", " ", html_lib.unescape(text)).strip()


def _web_url(url):
    return url if urlsplit(url or "").scheme in ("http", "https") else ""


def _unwrap(url):
    """The article behind a Bing News redirect, so its own publisher is judged."""
    parts = urlsplit(url or "")
    if parts.hostname in ("bing.com", "www.bing.com") and parts.path.lower() == "/news/apiclick.aspx":
        return dict(parse_qsl(parts.query)).get("url") or url
    return url


def dedup(items):
    seen_urls, seen_titles, out = set(), set(), []
    for item in items:
        key_url = canonical_url(item.get("url") or "")
        if key_url and key_url in seen_urls:
            continue
        seen_urls.add(key_url)
        title = item.get("title") or ""
        if item.get("kind") == "search" and " - " in title:
            title = title.rsplit(" - ", 1)[0]  # the publisher's name
        title_key = re.sub(r"[^a-z0-9]+", " ", title.lower()).strip()[:70]
        if title_key and title_key in seen_titles:
            continue
        seen_titles.add(title_key)
        out.append(item)
    return out


def enrich(raw_items, now=None):
    """Score, tag and filter raw items into ranked news rows."""
    now = time.time() if now is None else now
    rows = []
    for item in raw_items:
        published = item.get("published_at")
        if published and now - published > MAX_AGE_SECONDS:
            continue
        score, tags = score_item(item, now)
        tier = trust_tier(item)
        # Every tier needs a concrete offer: official blogs publish
        # far more marketing/research copy than free-tier news, and
        # the generic word "free" in a customer story is not an offer.
        if score < MIN_SCORE or not has_strong_offer(
                (item.get("title") or "") + " " + (item.get("snippet") or "")):
            continue
        row = dict(item)
        row["score"] = score
        row["tags"] = tags
        row["trust"] = tier
        row["models"] = extract_models(
            (item.get("title") or "") + " " + (item.get("snippet") or ""))
        row["base_url"] = extract_base_url(
            (item.get("snippet") or "") + " " + (item.get("title") or ""))
        rows.append(row)
    rows = dedup(rows)
    # Trust breaks score ties (rich items clamp at 100): an official
    # announcement of the same offer outranks a social copy of it.
    rows.sort(key=lambda r: (-r["score"],
                               -TRUST_SCORE.get(r.get("trust"), 0),
                               -(r.get("published_at") or 0)))
    return rows


# --- fetching/parsing ---------------------------------------------------

def _get(url):
    response = requests.get(
        url, timeout=15,
        headers={"User-Agent": "codelaboon-news/1.0 (+https://github.com/zGabrielR1/codelaboon)"},
    )
    response.raise_for_status()
    return response.content[:2_000_000].decode("utf-8", "replace")


def _local(tag):
    return tag.rsplit("}", 1)[-1].lower()


def _child_text(elem, names):
    for child in elem:
        if _local(child.tag) in names:
            text = "".join(child.itertext()).strip()
            if text:
                return re.sub(r"\s+", " ", text)
    return ""


def _parse_date(value):
    value = (value or "").strip()
    if not value:
        return None
    try:
        parsed = parsedate_to_datetime(value)
        if parsed is not None:
            return parsed.timestamp()
    except (TypeError, ValueError):
        pass
    try:
        from datetime import datetime, timezone

        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.timestamp()
    except ValueError:
        return None


def parse_feed(content, source_name, kind):
    """Parse RSS or Atom feed text into raw item dicts."""
    items = []
    try:
        root = ElementTree.fromstring(content)
    except ElementTree.ParseError:
        return items
    for elem in root.iter():
        if _local(elem.tag) not in ("item", "entry"):
            continue
        title = _child_text(elem, {"title"})
        url = ""
        source_url = ""
        for child in elem:
            name = _local(child.tag)
            if name == "link" and not url:
                url = (child.get("href") or "".join(child.itertext())).strip()
            elif name == "source":
                source_url = (child.get("url") or "".join(child.itertext())).strip()
            elif name == "guid" and not url:
                candidate = "".join(child.itertext()).strip()
                if candidate.startswith("http"):
                    url = candidate
        snippet = _plain(_child_text(elem, {"description", "summary", "content"}))
        url = _web_url(_unwrap(url))
        date_raw = _child_text(elem, {"pubdate", "published", "updated", "date"})
        if not title or not url:
            continue
        items.append({
            "title": _plain(title)[:300],
            "url": url, "snippet": snippet[:600],
            "source": source_name, "source_url": source_url,
            "kind": kind, "published_at": _parse_date(date_raw),
        })
    return items


def parse_telegram(content, channel):
    """Extract messages from a public t.me/s/<channel> preview page."""
    items = []
    for chunk in re.split(r'tgme_widget_message(?=[\s"])', content)[1:]:
        post = re.search(r'data-post="([^"]+)"', chunk)
        link_match = re.search(r'href="(https://t\.me/' +
                               re.escape(channel) + r'/\d+)"', chunk)
        msg_url = link_match.group(1) if link_match else ""
        if post and not msg_url:
            digits = re.search(r"/(\d+)$", post.group(1))
            if digits:
                msg_url = "https://t.me/%s/%s" % (channel, digits.group(1))
        text_match = re.search(
            r'tgme_widget_message_text[^>]*>(.*?)</div>', chunk, re.S)
        if not text_match:
            continue
        text = re.sub(r"<[^>]+>", " ",
                      html_lib.unescape(text_match.group(1))).strip()
        text = re.sub(r"\s+", " ", text)
        if not text:
            continue
        date_match = re.search(r'datetime="([^"]+)"', chunk)
        items.append({
            "title": text[:120],
            "url": msg_url or f"https://t.me/s/{channel}",
            "snippet": text[:600], "source": f"Telegram @{channel}",
            "source_url": f"https://t.me/{channel}", "kind": "social",
            "published_at": _parse_date(date_match.group(1)) if date_match else None,
        })
    return items


def telegram_channels():
    raw = os.environ.get("CODELABOON_NEWS_TELEGRAM_CHANNELS", "")
    return [name.strip().lstrip("@") for name in raw.split(",")
            if name.strip().lstrip("@")]


def _google_news_url(query):
    params = urlencode({"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"})
    return f"https://news.google.com/rss/search?{params}"


def _bing_url(query):
    # The news feed: Bing's web-search feed ignores the query and returns popular sites.
    return "https://www.bing.com/news/search?" + urlencode(
        {"format": "rss", "q": query, "mkt": "en-US", "setlang": "en"})


def _sources():
    rows = [(name, url, "official") for name, url in OFFICIAL_FEEDS]
    rows += [(name, url, "press") for name, url in PRESS_FEEDS]
    for query in SEARCH_QUERIES:
        rows.append((f"Google News: {query[:40]}", _google_news_url(query), "search"))
    for query in SEARCH_QUERIES[:3]:
        rows.append((f"Bing: {query[:40]}", _bing_url(query), "search"))
    return rows


def _api_get(url, token, user_agent=None):
    headers = {"Authorization": f"Bearer {token}"}
    if user_agent:
        headers["User-Agent"] = user_agent
    response = requests.get(url, headers=headers, timeout=15)
    response.raise_for_status()
    return response.json()


def fetch_x_items(limit_users=25):
    """Recent posts from official accounts the signed-in user follows on X."""
    from codelaboon import x_auth

    token = x_auth.access_token()
    if not token:
        raise ValueError("not signed in to X")
    me = _api_get("https://api.twitter.com/2/users/me", token).get("data") or {}
    user_id = str(me.get("id") or x_auth.read_session().get("user_id") or "")
    if not user_id:
        raise ValueError("X profile lookup returned no user id")
    followed = _api_get(
        f"https://api.twitter.com/2/users/{user_id}/followed_users"
        "?max_results=100&user_fields=username,name", token).get("data") or []
    followed.sort(key=lambda u: str(u.get("username") or "").lower()
                  not in OFFICIAL_X_HANDLES)
    items = []
    for user in followed[:limit_users]:
        handle = str(user.get("username") or "")
        uid = str(user.get("id") or "")
        if not handle or not uid:
            continue
        try:
            tweets = _api_get(
                f"https://api.twitter.com/2/users/{uid}/tweets"
                "?max_results=15&exclude=retweets,replies"
                "&tweet.fields=created_at,text", token).get("data") or []
        except Exception:
            continue  # one protected/suspended account must not sink the feed
        for tweet in tweets:
            text = re.sub(r"\s+", " ", str(tweet.get("text") or "")).strip()
            if not text:
                continue
            items.append({
                "title": text[:160], "snippet": text[:600],
                "url": f"https://x.com/{handle}/status/{tweet.get('id', '')}",
                "source": f"X @{handle}", "source_url": f"https://x.com/{handle}",
                "kind": "social", "handle": handle,
                "published_at": _parse_date(tweet.get("created_at")),
            })
    # User-configured free-offer watchlist (CODELABOON_NEWS_X_WATCHLIST),
    # read through the signed-in user's token even when not followed.
    fetched = {str(u.get("username") or "").lower()
               for u in followed[:limit_users]}
    for handle in x_watchlist():
        if handle.lower() in fetched:
            continue
        try:
            resolved = (_api_get(
                f"https://api.twitter.com/2/users/by/username/{handle}",
                token).get("data") or {})
            uid = str(resolved.get("id") or "")
            name = str(resolved.get("username") or handle)
            if not uid:
                continue
            tweets = _api_get(
                f"https://api.twitter.com/2/users/{uid}/tweets"
                "?max_results=15&exclude=retweets,replies"
                "&tweet.fields=created_at,text", token).get("data") or []
        except Exception:
            continue
        for tweet in tweets:
            text = re.sub(r"\s+", " ", str(tweet.get("text") or "")).strip()
            if not text:
                continue
            items.append({
                "title": text[:160], "snippet": text[:600],
                "url": f"https://x.com/{name}/status/{tweet.get('id', '')}",
                "source": f"X @{name}", "source_url": f"https://x.com/{name}",
                "kind": "social", "handle": name,
                "published_at": _parse_date(tweet.get("created_at")),
            })
    return items


def fetch_reddit_items():
    """Subreddit search for free offers, using the user's Reddit OAuth token."""
    from codelaboon import reddit_auth

    token = reddit_auth.access_token()
    if not token:
        raise ValueError("not signed in to Reddit")
    items = []
    for subreddit in REDDIT_SUBREDDITS:
        for query in REDDIT_QUERIES:
            url = ("https://oauth.reddit.com/r/" + subreddit +
                   "/search?" + urlencode({"q": query, "restrict_sr": 1,
                                            "sort": "new", "limit": 15}))
            try:
                data = _api_get(url, token, reddit_auth.user_agent())
            except Exception:
                continue
            for child in ((data.get("data") or {}).get("children") or []):
                post = child.get("data") or {}
                title = str(post.get("title") or "").strip()
                if not title:
                    continue
                items.append({
                    "title": title[:300],
                    "snippet": re.sub(r"\s+", " ", str(post.get("selftext") or ""))[:600],
                    "url": "https://www.reddit.com" + str(post.get("permalink") or ""),
                    "source": f"r/{subreddit}",
                    "source_url": f"https://www.reddit.com/r/{subreddit}",
                    "kind": "social",
                    "published_at": float(post["created_utc"]) if post.get("created_utc") else None,
                })
    return items


def x_watchlist():
    """Curated free-offer X handles, plus CODELABOON_NEWS_X_WATCHLIST."""
    extra = [name.strip().lstrip("@") for name in
             os.environ.get("CODELABOON_NEWS_X_WATCHLIST", "").split(",")
             if name.strip().lstrip("@")]
    seen, out = set(), []
    for handle in (*DEFAULT_X_WATCHLIST, *extra):
        if handle.lower() not in seen:
            seen.add(handle.lower())
            out.append(handle)
    return out


def _frontier_rank(text, context_length=0):
    points = sum(weight for pattern, weight in _FRONTIER
                 if re.search(pattern, (text or "").lower()))
    return (points, context_length or 0)


def parse_openrouter_free(payload):
    """Free rows from OpenRouter's public models API (no key needed)."""
    items = []
    for model in (payload or {}).get("data") or []:
        model_id = str(model.get("id") or "")
        pricing = model.get("pricing") or {}
        def _zero(value):
            return str(value).strip() in ("0", "0.0", "0.00", "")
        outputs = (model.get("architecture") or {}).get("output_modalities") or ["text"]
        # Media models report $0 per token but charge per item.
        free = model_id.endswith(":free") or (
            all(_zero(value) for value in pricing.values()) and bool(pricing)
            and outputs == ["text"] and "$" not in str(model.get("description") or ""))
        if not model_id or not free:
            continue
        slug = model_id[:-5] if model_id.endswith(":free") else model_id
        context = int(model.get("context_length") or 0)
        items.append({
            "title": f"{model.get('name') or model_id} (free model on OpenRouter)",
            "snippet": (f"Free model {model_id} on OpenRouter: "
                        f"{str(model.get('description') or '')[:240]} "
                        "OpenAI-compatible API at https://openrouter.ai/api/v1")[:600],
            "url": f"https://openrouter.ai/{slug}",
            "source": "OpenRouter free catalog", "source_url": "https://openrouter.ai",
            "kind": "catalog", "published_at": None, "context_length": context,
        })
    items.sort(key=lambda row: _frontier_rank(
        row["title"] + " " + row["snippet"], row.get("context_length")), reverse=True)
    return items[:60]


def fetch_openrouter_free():
    return parse_openrouter_free(json.loads(_get(OPENROUTER_FREE_MODELS_URL)))


def _strip_tags(fragment):
    text = re.sub(r"<[^>]+>", " ", fragment or "")
    return re.sub(r"\s+", " ", html_lib.unescape(text)).strip()


def parse_runcomputer_free(content):
    """$0-priced rows from Runcomputer's public pricing table."""
    items, seen = [], set()

    def add(model, row_text):
        if not model or model.lower() in seen:
            return
        seen.add(model.lower())
        items.append({
            "title": f"{model} (free on Runcomputer)",
            "snippet": (f"Free model {model} on Runcomputer: $0 pricing "
                        f"({row_text[:120]}). OpenAI-compatible API at "
                        f"{RUNCOMPUTER_BASE_URL} — one API key, no top-up "
                        "needed for this model")[:600],
            "url": RUNCOMPUTER_URL, "source": "Runcomputer free catalog",
            "source_url": RUNCOMPUTER_URL, "kind": "catalog",
            "published_at": None, "context_length": None,
        })

    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", content or "", re.S | re.I)
    model_re = re.compile(r"\b([a-z][a-z0-9]*(?:[.\-][a-z0-9]+)+)\b")
    zero_re = re.compile(r"\$0(?![\d.])")  # standalone $0, not $0.103
    for row in rows:
        text = _strip_tags(row)
        if not zero_re.search(text) or (
                "gratis" not in text.lower() and len(zero_re.findall(text)) < 2):
            continue
        match = model_re.search(text[:140].lower())
        if match:
            add(match.group(1), text)
    if items:
        return items
    text = _strip_tags(content)
    matches = list(model_re.finditer(text.lower()))
    for index, match in enumerate(matches):
        # Stop at the next model token: pricing rows are adjacent in
        # the stripped text, and an unbounded window would credit a
        # paid model with the following row's $0 prices.
        end = (matches[index + 1].start() if index + 1 < len(matches)
               else len(text))
        window = text[match.end():min(end, match.end() + 80)]
        if zero_re.search(window) and (
                "gratis" in window.lower() or len(zero_re.findall(window)) >= 2):
            add(match.group(1), window)
    return items


def fetch_runcomputer_free():
    return parse_runcomputer_free(_get(RUNCOMPUTER_URL))


def fetch_all(now=None):
    """Crawl every source concurrently; return (ranked items, source rows)."""
    now = time.time() if now is None else now

    def load(source):
        name, url, kind = source
        try:
            return name, parse_feed(_get(url), name, kind), ""
        except Exception as error:  # one dead feed must not sink the rest
            return name, [], str(error)[:160]

    raw, statuses = [], []
    with ThreadPoolExecutor(max_workers=8) as pool:
        for name, items, error in pool.map(load, _sources()):
            raw.extend(items)
            statuses.append({"name": name, "status": "error" if error else "ok",
                             "count": len(items), "error": error})
    for channel in telegram_channels():
        name = f"Telegram @{channel}"
        try:
            items = parse_telegram(_get(f"https://t.me/s/{channel}"), channel)
            raw.extend(items)
            statuses.append({"name": name, "status": "ok", "count": len(items),
                             "error": ""})
        except Exception as error:
            statuses.append({"name": name, "status": "error", "count": 0,
                             "error": str(error)[:160]})
    # Authenticated feeds: present only when the user signed in via
    # `codelaboon news login <source>`; otherwise reported as skipped.
    for label, signed_in, loader, hint in (
        ("X (your following)", None, fetch_x_items, "run `codelaboon news login x`"),
        ("Reddit (your account)", None, fetch_reddit_items, "run `codelaboon news login reddit`"),
    ):
        module_name = "x_auth" if label.startswith("X") else "reddit_auth"
        try:
            from codelaboon import x_auth as _x_auth
            from codelaboon import reddit_auth as _reddit_auth

            signed = (_x_auth if module_name == "x_auth" else _reddit_auth).signed_in()
        except Exception:
            signed = False
        if not signed:
            statuses.append({"name": label, "status": "skipped", "count": 0,
                             "error": f"not signed in — {hint}"})
            continue
        try:
            loaded = loader()
            raw.extend(loaded)
            statuses.append({"name": label, "status": "ok",
                             "count": len(loaded), "error": ""})
        except Exception as error:
            statuses.append({"name": label, "status": "error", "count": 0,
                             "error": str(error)[:160]})
    # Evergreen free-model catalogues (no login): OpenRouter's public
    # models API filtered to $0 pricing, and Runcomputer's $0 rows.
    for label, loader in (
        ("OpenRouter free catalog", fetch_openrouter_free),
        ("Runcomputer free catalog", fetch_runcomputer_free),
    ):
        try:
            loaded = loader()
            raw.extend(loaded)
            statuses.append({"name": label, "status": "ok",
                             "count": len(loaded), "error": ""})
        except Exception as error:
            statuses.append({"name": label, "status": "error", "count": 0,
                             "error": str(error)[:160]})
    return enrich(raw, now), statuses


# --- cache / refresh ----------------------------------------------------

def _cache_path():
    from codelaboon.paths import cache_dir

    return cache_dir() / "news.json"


def ttl_seconds():
    try:
        return max(60, int(os.environ.get("CODELABOON_NEWS_TTL_SECONDS") or DEFAULT_TTL_SECONDS))
    except ValueError:
        return DEFAULT_TTL_SECONDS


def load_cached():
    try:
        data = json.loads(_cache_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _save_cached(payload):
    path = _cache_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload), encoding="utf-8")
        tmp.replace(path)
    except OSError:
        pass


def collect(force=False, now=None):
    """Return the news payload, crawling when the cache is stale/absent."""
    now = time.time() if now is None else now
    cached = load_cached()
    if (cached and not force and cached.get("format") == FORMAT
            and now - float(cached.get("fetched_at") or 0) < ttl_seconds()):
        return cached
    try:
        items, statuses = fetch_all(now)
    except Exception as error:
        if cached:
            return {**cached, "stale": True, "refresh_error": str(error)[:200]}
        raise
    attempted = [s for s in statuses if s["status"] != "skipped"]
    if cached and attempted and all(s["status"] == "error" for s in attempted):
        # Every source failed: keep the last good feed instead of
        # overwriting it with an empty one.
        return {**cached, "stale": True,
                "refresh_error": "all news sources failed to respond"}
    payload = {"fetched_at": now, "items": items, "sources": statuses,
               "stale": False, "format": FORMAT}
    _save_cached(payload)
    return payload


_lock = threading.Lock()
_state = {"refreshing": False, "error": ""}


def refresh_async():
    """Start a background crawl if one is not already running."""
    with _lock:
        if _state["refreshing"]:
            return False
        _state.update(refreshing=True, error="")

    def run():
        try:
            collect(force=True)
        except Exception as error:
            with _lock:
                _state["error"] = str(error)[:200]
        finally:
            with _lock:
                _state["refreshing"] = False

    threading.Thread(target=run, daemon=True).start()
    return True


def snapshot(now=None):
    """Cache-first payload for the web page; never blocks on a crawl."""
    now = time.time() if now is None else now
    cached = load_cached() or {"fetched_at": 0, "items": [], "sources": []}
    age = now - float(cached.get("fetched_at") or 0)
    payload = dict(cached)
    payload["stale"] = age >= ttl_seconds() or cached.get("format") != FORMAT
    with _lock:
        payload["refreshing"] = _state["refreshing"]
        payload["refresh_error"] = _state["error"]
    if payload["stale"] and not payload["refreshing"]:
        refresh_async()
    payload["watch_links"] = {
        "x_search": "https://x.com/search?" + urlencode(
            {"q": "free AI model API credits"}),
        "telegram_channels": [f"https://t.me/s/{name}"
                              for name in telegram_channels()],
    }
    return payload


def add_from_news(base_url, name="", signup_url="", free=True, free_models=None):
    """Add a discovered /v1 base URL as a compatible endpoint.

    When specific free models are known, only those models are marked
    free — asserting a whole free lane for a mostly-paid endpoint
    (e.g. one $0 model among many) would be wrong.
    """
    from codelaboon.compatible_endpoints import add_endpoint, inspect_endpoints

    clean = extract_base_url(base_url) or str(base_url or "").strip().rstrip("/")
    labels = [p for p in _host(clean).split(".") if p and p not in ("api", "www")]
    label = (name or "").strip() or (labels[0].title() if labels else "Endpoint")
    models = [str(m).strip() for m in (free_models or []) if str(m).strip()]
    endpoint = add_endpoint({"name": label, "base_url": clean, "api_key": "",
                             "free": bool(free) and not models,
                             "free_models": models,
                             "signup_url": signup_url or ""})
    return inspect_endpoints([endpoint])[0]


# --- CLI ------------------------------------------------------------------

def _account_command(action, source):
    from codelaboon import reddit_auth, x_auth

    modules = {"x": x_auth, "twitter": x_auth, "reddit": reddit_auth}
    names = {"x": "X", "twitter": "X", "reddit": "Reddit"}
    wanted = [source] if source else ["x", "reddit"]
    if action == "status":
        for key in wanted:
            module = modules[key]
            session = module.read_session()
            state = "signed in" if module.signed_in() else "not signed in"
            who = session.get("username") or ""
            print(f"{names[key]}: {state}" + (f" as {who}" if who else ""))
        return 0
    for key in wanted:
        module = modules[key]
        if action == "logout":
            print(f"{names[key]}: signed out" if module.logout()
                  else f"{names[key]}: was not signed in")
            continue
        try:
            module.login(report=lambda message: print(message, flush=True))
        except (ValueError, OSError) as error:
            print(f"{names[key]} sign-in failed: {error}", file=sys.stderr)
            return 2
    return 0


def main(arguments=None):
    parser = argparse.ArgumentParser(
        prog="codelaboon news",
        description="Free AI/provider offers news, ranked by trust and intelligence")
    parser.add_argument("action", nargs="?", default="list",
                        choices=("list", "login", "logout", "status"),
                        help="list news (default), or manage OAuth sign-in for login-walled feeds")
    parser.add_argument("source", nargs="?", choices=("x", "twitter", "reddit"),
                        help="OAuth source for login/logout/status (default: both)")
    parser.add_argument("--refresh", action="store_true", help="Force a fresh crawl")
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--min-score", type=int, default=0)
    parser.add_argument("--category", choices=("official", "free-tier",
                                                "limited-time", "openai-compatible", "api", "catalog"),
                        help="Only rows tagged with this category")
    parser.add_argument("--search", default="", help="Only rows mentioning this text")
    parser.add_argument("--newest", action="store_true", help="Sort by date instead of rank")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(arguments)
    if args.action != "list":
        return _account_command(args.action, args.source)
    try:
        payload = collect(force=args.refresh)
    except Exception as error:
        print(f"News crawl failed: {error}", file=sys.stderr)
        return 1
    items = [row for row in payload.get("items") or []
             if row.get("score", 0) >= args.min_score]
    if args.category:
        needle = "official" if args.category == "official" else args.category
        items = [row for row in items if needle in (row.get("tags") or [])]
    if args.search:
        needle = args.search.lower()
        items = [row for row in items
                 if needle in f"{row.get('title')} {row.get('snippet')} {row.get('source')}".lower()]
    if args.newest:
        items.sort(key=lambda row: -(row.get("published_at") or 0))
    items = items[: max(0, args.limit)]
    if args.json:
        print(json.dumps({"fetched_at": payload.get("fetched_at"),
                          "items": items,
                          "sources": payload.get("sources") or []}, indent=2))
        return 0
    if not items:
        print("No news yet. Run `codelaboon news --refresh` to crawl sources.")
        return 0
    for row in items:
        when = ""
        if row.get("published_at"):
            when = time.strftime("%Y-%m-%d", time.gmtime(row["published_at"]))
        tags = ",".join(row.get("tags") or [])
        print(f"[{row.get('score', 0):3d}] {row.get('title')}")
        print(f"      {row.get('source')} · {when} · {tags}")
        print(f"      {row.get('url')}")
        if row.get("models"):
            print(f"      models: {', '.join(row['models'])}")
        if row.get("base_url"):
            print(f"      api: {row['base_url']}  (add: codelaboon compatible add "
                  f"{_host(row['base_url']).split('.')[0].title()} "
                  f"--base-url {row['base_url']} --free)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
