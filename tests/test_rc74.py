"""RC74: Gemini sign-in rejects no longer — real client, public scopes only.

Regression pins for the RC73 failure (Google ``Error 400: invalid_scope``):
the RC73 built-in client ID did not exist (``invalid_client``), its scope
list asked the built-in client for the unregistered ``cclog`` scope, and
any user-supplied client taken from a pre-RC73 install still asked for
the first-party ``aicode`` scope. Google's own Gemini CLI requests only
the three public scopes below, for its built-in client.
"""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from codelaboon import gemini_auth as auth

# Literal copies from upstream google-gemini/gemini-cli
# (packages/core/src/code_assist/oauth2.ts). Pinning the literals — not
# just the module constants — guards against transcription drift, which
# is what broke RC73: its built-in ID was not a registered client at all.
UPSTREAM_CLIENT_ID = (
    "681255809395-oo8ft2oprdrnp9e3aqf6av3hmdib135j"
    ".apps.googleusercontent.com"
)
UPSTREAM_CLIENT_SECRET = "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"
PUBLIC_SCOPES = [
    "https://www.googleapis.com/auth/cloud-platform",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
]
PRIVATE_SCOPES = (
    "https://www.googleapis.com/auth/aicode",
    "https://www.googleapis.com/auth/cclog",
    "https://www.googleapis.com/auth/experimentsandconfigs",
)


class FakeCallbackServer:
    def __init__(self, result):
        self.result = result
        self.url = ""

    def handle_request(self):
        state = parse_qs(urlsplit(self.url).query)["state"][0]
        self.result.update({"code": ["fake-code"], "state": [state]})

    def server_close(self):
        pass


class GeminiRc74Tests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.environment = patch.dict(
            os.environ, {"CODELABOON_CONFIG_DIR": str(self.root)}, clear=True
        )
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def run_login(self):
        result = {}
        fake = FakeCallbackServer(result)
        token_response = Mock(status_code=200)
        token_response.json.return_value = {
            "access_token": "tok",
            "refresh_token": "ref",
            "expires_in": 3600,
            "token_type": "Bearer",
        }
        with (
            patch.object(
                auth, "_open_server", return_value=(fake, 9, result)
            ),
            patch.object(
                auth.webbrowser,
                "open",
                side_effect=lambda url, new=2: setattr(fake, "url", url)
                or True,
            ),
            patch.object(
                auth.requests, "post", return_value=token_response
            ) as post,
            patch.object(auth, "_userinfo", return_value={}),
            patch.object(auth, "fetch_project", return_value="proj"),
        ):
            auth.login(report=lambda message: None)
        return fake.url, post.call_args.kwargs["data"]

    def test_builtin_client_is_the_registered_upstream_client(self):
        self.assertEqual(auth.BUILTIN_CLIENT_ID, UPSTREAM_CLIENT_ID)
        self.assertEqual(auth.BUILTIN_CLIENT_SECRET, UPSTREAM_CLIENT_SECRET)
        self.assertEqual(auth.client(), (UPSTREAM_CLIENT_ID, UPSTREAM_CLIENT_SECRET))

    def test_scopes_are_exactly_the_public_set_for_every_client(self):
        self.assertEqual(auth.SCOPES, PUBLIC_SCOPES)
        self.assertEqual(auth.BUILTIN_SCOPES, PUBLIC_SCOPES)
        for scope in PRIVATE_SCOPES:
            self.assertNotIn(scope, auth.SCOPES)
            self.assertNotIn(scope, auth.BUILTIN_SCOPES)

    def test_builtin_login_requests_public_scopes_and_loopback_redirect(self):
        auth_url, exchange = self.run_login()
        params = parse_qs(urlsplit(auth_url).query)
        self.assertEqual(params["client_id"], [UPSTREAM_CLIENT_ID])
        self.assertEqual(params["scope"], [" ".join(PUBLIC_SCOPES)])
        self.assertEqual(
            params["redirect_uri"], ["http://127.0.0.1:9/oauth2callback"]
        )
        self.assertEqual(exchange["redirect_uri"], params["redirect_uri"][0])
        self.assertEqual(exchange["client_secret"], UPSTREAM_CLIENT_SECRET)

    def test_stale_custom_client_login_no_longer_requests_aicode(self):
        # A gemini-oauth.json saved before RC74 (when a custom Desktop
        # client was mandatory) must not reintroduce invalid_scope.
        auth.save_oauth_client("my-id", "my-secret")
        auth_url, exchange = self.run_login()
        params = parse_qs(urlsplit(auth_url).query)
        self.assertEqual(params["client_id"], ["my-id"])
        self.assertEqual(params["scope"], [" ".join(PUBLIC_SCOPES)])
        for scope in PRIVATE_SCOPES:
            self.assertNotIn(scope, params["scope"][0])
        self.assertEqual(exchange["client_secret"], "my-secret")

    def test_refresh_with_custom_client_keeps_its_secret(self):
        auth.save_oauth_client("my-id", "my-secret")
        auth.save_record(
            "gemini-session.json",
            {
                "access_token": "old",
                "refresh_token": "ref",
                "expires_at": 0,
                "oauth_client_id": "my-id",
                "project_id": "proj",
            },
        )
        response = Mock(status_code=200)
        response.json.return_value = {
            "access_token": "new",
            "expires_in": 3600,
        }
        with patch.object(
            auth.requests, "post", return_value=response
        ) as post:
            self.assertEqual(auth.access_token(), "new")
        data = post.call_args.kwargs["data"]
        self.assertEqual(data["client_id"], "my-id")
        self.assertEqual(data["client_secret"], "my-secret")

    def test_refresh_with_builtin_client_uses_published_secret(self):
        auth.save_record(
            "gemini-session.json",
            {
                "access_token": "old",
                "refresh_token": "ref",
                "expires_at": 0,
                "oauth_client_id": UPSTREAM_CLIENT_ID,
                "project_id": "proj",
            },
        )
        response = Mock(status_code=200)
        response.json.return_value = {
            "access_token": "new",
            "expires_in": 3600,
        }
        with patch.object(
            auth.requests, "post", return_value=response
        ) as post:
            self.assertEqual(auth.access_token(), "new")
        data = post.call_args.kwargs["data"]
        self.assertEqual(data["client_id"], UPSTREAM_CLIENT_ID)
        self.assertEqual(data["client_secret"], UPSTREAM_CLIENT_SECRET)


if __name__ == "__main__":
    unittest.main()
