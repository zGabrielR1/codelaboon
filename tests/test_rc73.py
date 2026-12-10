"""RC73: Gemini sign-in with a built-in public OAuth client (PKCE, no secret)."""

import base64
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from codelaboon import gemini_auth as auth


class FakeCallbackServer:
    def __init__(self, result):
        self.result = result
        self.url = ""

    def handle_request(self):
        state = parse_qs(urlsplit(self.url).query)["state"][0]
        self.result.update({"code": ["fake-code"], "state": [state]})

    def server_close(self):
        pass


class BuiltinGeminiClientTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.environment = patch.dict(
            os.environ, {"CODELABOON_CONFIG_DIR": str(self.root)}, clear=True)
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def run_login(self):
        result = {}
        fake = FakeCallbackServer(result)
        token_response = Mock(status_code=200)
        token_response.json.return_value = {
            "access_token": "tok", "refresh_token": "ref", "expires_in": 3600,
            "token_type": "Bearer",
        }
        with patch.object(auth, "_open_server", return_value=(fake, 9, result)), \
                patch.object(auth.webbrowser, "open",
                             side_effect=lambda url, new=2: setattr(fake, "url", url) or True), \
                patch.object(auth.requests, "post", return_value=token_response) as post, \
                patch.object(auth, "_userinfo", return_value={}), \
                patch.object(auth, "fetch_project", return_value="proj"):
            auth.login(report=lambda message: None)
        auth_url = fake.url
        exchange = post.call_args.kwargs["data"]
        return auth_url, exchange

    def test_builtin_client_when_none_configured(self):
        self.assertEqual(
            auth.client(),
            (auth.BUILTIN_CLIENT_ID, auth.BUILTIN_CLIENT_SECRET),
        )

    def test_user_client_takes_precedence_and_secret_is_optional(self):
        auth.save_oauth_client("my-id", "my-secret")
        self.assertEqual(auth.client(), ("my-id", "my-secret"))
        auth.save_oauth_client("pkce-only-id")
        self.assertEqual(auth.client(), ("pkce-only-id", ""))

    def test_login_uses_pkce_for_builtin_client(self):
        auth_url, exchange = self.run_login()
        params = parse_qs(urlsplit(auth_url).query)
        self.assertEqual(params["client_id"], [auth.BUILTIN_CLIENT_ID])
        self.assertEqual(params["scope"], [" ".join(auth.SCOPES)])
        self.assertNotIn("aicode", params["scope"][0])
        self.assertNotIn("cclog", params["scope"][0])
        self.assertEqual(params["code_challenge_method"], ["S256"])
        expected = base64.urlsafe_b64encode(
            hashlib.sha256(exchange["code_verifier"].encode()).digest()
        ).rstrip(b"=").decode()
        self.assertEqual(params["code_challenge"], [expected])
        self.assertEqual(exchange["client_id"], auth.BUILTIN_CLIENT_ID)
        self.assertEqual(
            exchange["client_secret"], auth.BUILTIN_CLIENT_SECRET
        )
        session = auth.read_session()
        self.assertEqual(session["oauth_client_id"], auth.BUILTIN_CLIENT_ID)
        self.assertEqual(session["project_id"], "proj")

    def test_login_with_user_client_keeps_secret_but_only_public_scopes(self):
        auth.save_oauth_client("my-id", "my-secret")
        auth_url, exchange = self.run_login()
        params = parse_qs(urlsplit(auth_url).query)
        self.assertEqual(params["client_id"], ["my-id"])
        self.assertEqual(params["scope"], [" ".join(auth.SCOPES)])
        self.assertNotIn("aicode", params["scope"][0])
        self.assertNotIn("cclog", params["scope"][0])
        self.assertNotIn("experimentsandconfigs", params["scope"][0])
        self.assertEqual(exchange["client_secret"], "my-secret")
        self.assertIn("code_verifier", exchange)
        self.assertEqual(auth.read_session()["oauth_client_id"], "my-id")

    def test_refresh_uses_issuing_builtin_client_and_secret(self):
        auth.save_record("gemini-session.json", {
            "access_token": "old", "refresh_token": "ref", "expires_at": 0,
            "oauth_client_id": auth.BUILTIN_CLIENT_ID, "project_id": "proj",
        })
        response = Mock(status_code=200)
        response.json.return_value = {"access_token": "new", "expires_in": 3600}
        with patch.object(auth.requests, "post", return_value=response) as post:
            self.assertEqual(auth.access_token(), "new")
        data = post.call_args.kwargs["data"]
        self.assertEqual(data["client_id"], auth.BUILTIN_CLIENT_ID)
        self.assertEqual(data["client_secret"], auth.BUILTIN_CLIENT_SECRET)
        self.assertEqual(auth.read_session()["access_token"], "new")


if __name__ == "__main__":
    unittest.main()
