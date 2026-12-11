"""RC76: OAuth sign-in (CLI) for login-walled News feeds — X and Reddit."""

import io
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from codelaboon import news, reddit_auth, x_auth


class FakeCallbackServer:
    def __init__(self, result):
        self.result = result
        self.url = ""

    def handle_request(self):
        state = parse_qs(urlsplit(self.url).query)["state"][0]
        self.result.update({"code": ["fake-code"], "state": [state]})

    def server_close(self):
        pass


def run_login(module, me_return):
    result = {}
    fake = FakeCallbackServer(result)
    token_response = Mock(status_code=200)
    token_response.json.return_value = {
        "access_token": "tok", "refresh_token": "ref", "expires_in": 3600,
    }
    with patch.object(module, "_open_server", return_value=(fake, 9, result)), \
            patch.object(module.webbrowser, "open",
                         side_effect=lambda url, new=2: setattr(fake, "url", url) or True), \
            patch.object(module.requests, "post", return_value=token_response) as post, \
            patch.object(module, "_me", return_value=me_return):
        module.login(report=lambda message: None)
    return fake.url, post.call_args


class OAuthTestCase(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.environment = patch.dict(os.environ, {
            "CODELABOON_CONFIG_DIR": str(self.root),
            "CODELABOON_X_CLIENT_ID": "x-id",
            "CODELABOON_X_CLIENT_SECRET": "x-secret",
            "CODELABOON_REDDIT_CLIENT_ID": "r-id",
        }, clear=True)
        self.environment.start()
        self.addCleanup(self.environment.stop)


class XAuthTests(OAuthTestCase):
    def test_login_uses_pkce_and_basic_auth_and_saves_profile(self):
        url, call = run_login(x_auth, {"username": "me", "name": "Me", "id": "42"})
        params = parse_qs(urlsplit(url).query)
        self.assertEqual(params["response_type"], ["code"])
        self.assertEqual(params["client_id"], ["x-id"])
        self.assertIn("offline.access", params["scope"][0])
        self.assertIn("follows.read", params["scope"][0])
        self.assertEqual(params["code_challenge_method"], ["S256"])
        self.assertEqual(params["redirect_uri"],
                         ["http://127.0.0.1:9/oauth-callback"])
        self.assertEqual(call.kwargs["headers"]["Authorization"],
                         "Basic eC1pZDp4LXNlY3JldA==")
        self.assertIn("code_verifier", call.kwargs["data"])
        session = x_auth.read_session()
        self.assertEqual(session["username"], "me")
        self.assertEqual(session["user_id"], "42")
        self.assertTrue(x_auth.signed_in())

    def test_missing_client_explains_developer_app_setup(self):
        with patch.dict(os.environ,
                        {"CODELABOON_CONFIG_DIR": str(self.root)}, clear=True):
            with self.assertRaisesRegex(ValueError, "developer\\.x\\.com"):
                x_auth.client()

    def test_refresh_rotates_and_uses_basic_auth(self):
        x_auth._save_record(x_auth.SESSION_FILE, {
            "access_token": "old", "refresh_token": "ref", "expires_at": 0,
            "oauth_client_id": "x-id", "username": "me",
        })
        response = Mock(status_code=200)
        response.json.return_value = {
            "access_token": "new", "refresh_token": "ref2", "expires_in": 7200,
        }
        with patch.object(x_auth.requests, "post", return_value=response) as post:
            self.assertEqual(x_auth.access_token(), "new")
        call = post.call_args
        self.assertEqual(call.kwargs["data"]["grant_type"], "refresh_token")
        self.assertTrue(call.kwargs["headers"]["Authorization"].startswith("Basic "))
        session = x_auth.read_session()
        self.assertEqual(session["refresh_token"], "ref2")

    def test_logout_removes_session(self):
        x_auth._save_record(x_auth.SESSION_FILE, {"access_token": "tok"})
        self.assertTrue(x_auth.logout())
        self.assertFalse(x_auth.signed_in())
        self.assertFalse(x_auth.logout())


class RedditAuthTests(OAuthTestCase):
    def test_login_uses_permanent_pkce_without_secret_for_installed_app(self):
        url, call = run_login(reddit_auth, {"name": "redditor"})
        params = parse_qs(urlsplit(url).query)
        self.assertEqual(params["duration"], ["permanent"])
        self.assertEqual(params["scope"], ["read identity"])
        self.assertEqual(params["code_challenge_method"], ["S256"])
        self.assertIsNone(call.kwargs["auth"])
        self.assertEqual(call.kwargs["data"]["client_id"], "r-id")
        self.assertIn("code_verifier", call.kwargs["data"])
        self.assertEqual(reddit_auth.read_session()["username"], "redditor")
        self.assertIn("u/redditor", reddit_auth.user_agent())

    def test_refresh_with_secret_uses_basic_auth(self):
        with patch.dict(os.environ, {"CODELABOON_REDDIT_CLIENT_SECRET": "r-secret"}):
            reddit_auth._save_record(reddit_auth.SESSION_FILE, {
                "access_token": "old", "refresh_token": "ref", "expires_at": 0,
                "oauth_client_id": "r-id", "username": "redditor",
            })
            response = Mock(status_code=200)
            response.json.return_value = {"access_token": "new", "expires_in": 3600}
            with patch.object(reddit_auth.requests, "post", return_value=response) as post:
                self.assertEqual(reddit_auth.access_token(), "new")
        call = post.call_args
        self.assertEqual(call.kwargs["auth"], ("r-id", "r-secret"))
        self.assertNotIn("client_id", call.kwargs["data"])


class AuthenticatedFeedTests(OAuthTestCase):
    def test_x_timeline_items_and_official_handle_trust(self):
        def fake_get(url, token, user_agent=None):
            self.assertEqual(token, "tok")
            if url.endswith("/2/users/me"):
                return {"data": {"id": "42"}}
            if "followed_users" in url:
                return {"data": [{"id": "1", "username": "OpenAI"},
                                 {"id": "2", "username": "someone"}]}
            if "/users/1/tweets" in url:
                return {"data": [{"id": "99", "created_at": "2026-12-11T10:00:00+00:00",
                                  "text": "GPT-5 free tier API credits, limited time"}]}
            return {"data": []}

        with patch.object(x_auth, "access_token", return_value="tok"), \
                patch.object(news, "_api_get", side_effect=fake_get):
            items = news.fetch_x_items()
        self.assertEqual(len(items), 1)
        official = next(item for item in items if item["handle"] == "OpenAI")
        self.assertEqual(official["url"], "https://x.com/OpenAI/status/99")
        self.assertEqual(news.trust_tier(official), "official")

    def test_reddit_search_items(self):
        sample = {"data": {"children": [{"data": {
            "title": "Free tier API credits compilation",
            "selftext": "Updated list of free tiers",
            "permalink": "/r/LocalLLaMA/comments/abc/free/",
            "created_utc": 1796900000,
        }}]}}
        empty = {"data": {"children": []}}
        calls = []

        def fake_get(url, token, user_agent=None):
            calls.append(url)
            return sample if len(calls) == 1 else empty

        with patch.object(reddit_auth, "access_token", return_value="tok"), \
                patch.object(news, "_api_get", side_effect=fake_get):
            items = news.fetch_reddit_items()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["source"], "r/LocalLLaMA")
        self.assertTrue(items[0]["url"].endswith("/free/"))
        self.assertGreater(len(calls), 1)

    def test_fetch_all_reports_signed_out_sources_as_skipped(self):
        with patch.object(news, "_get", side_effect=RuntimeError("offline")):
            _, statuses = news.fetch_all()
        by_name = {row["name"]: row["status"] for row in statuses}
        self.assertEqual(by_name["X (your following)"], "skipped")
        self.assertEqual(by_name["Reddit (your account)"], "skipped")

    def test_cli_status_logout_and_login_dispatch(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(news.main(["status"]), 0)
        self.assertIn("X: not signed in", out.getvalue())
        self.assertIn("Reddit: not signed in", out.getvalue())

        with redirect_stdout(io.StringIO()):
            self.assertEqual(news.main(["logout", "x"]), 0)

        with patch.object(x_auth, "login") as login:
            with redirect_stderr(io.StringIO()):
                self.assertEqual(news.main(["login", "twitter"]), 0)
            login.assert_called_once()


if __name__ == "__main__":
    unittest.main()
