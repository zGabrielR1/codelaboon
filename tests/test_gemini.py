"""Offline tests for the Gemini account lane."""

import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from providers.gemini.gemini_provider import GeminiProvider


class GeminiProviderTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, {}, clear=True)
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def test_api_key_discovery_filters_non_chat_models(self):
        response = Mock(status_code=200)
        response.json.return_value = {
            "models": [
                {
                    "name": "models/gemini-4-argon",
                    "displayName": "Gemini 4 Argon",
                    "supportedGenerationMethods": ["generateContent"],
                },
                {"name": "models/text-embedding-004"},
                {"name": "models/imagen-4"},
            ]
        }
        provider = GeminiProvider("key", models=[])
        with patch("requests.get", return_value=response) as request:
            self.assertEqual(provider.list_models(), ["gemini-4-argon"])
        self.assertEqual(provider.model_names["gemini-4-argon"], "Gemini 4 Argon")
        self.assertEqual(request.call_args.kwargs["headers"]["x-goog-api-key"], "key")

    def test_api_key_chat_builds_generate_content_request(self):
        payload = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"text": "ignored", "thought": True},
                            {"text": "hello "},
                            {"text": "back"},
                        ]
                    }
                }
            ]
        }
        response = Mock(status_code=200)
        response.json.return_value = payload
        provider = GeminiProvider("key", models=[])
        with patch("requests.post", return_value=response) as request:
            answer = provider.chat(
                "gemini-4-argon",
                [
                    {"role": "system", "content": "Be brief."},
                    {"role": "user", "content": "hi"},
                ],
                max_tokens=64,
                temperature=0.2,
            )
        self.assertEqual(answer, "hello back")
        self.assertTrue(
            request.call_args.args[0].endswith(
                "/models/gemini-4-argon:generateContent"
            )
        )
        body = request.call_args.kwargs["json"]
        self.assertEqual(body["systemInstruction"]["parts"][0]["text"], "Be brief.")
        self.assertEqual(
            body["contents"], [{"role": "user", "parts": [{"text": "hi"}]}]
        )
        self.assertEqual(body["generationConfig"]["maxOutputTokens"], 64)

    def test_blocked_prompt_is_reported(self):
        payload = {"promptFeedback": {"blockReason": "SAFETY"}}
        response = Mock(status_code=200)
        response.json.return_value = payload
        provider = GeminiProvider("key", models=[])
        with patch("requests.post", return_value=response):
            with self.assertRaisesRegex(ValueError, "SAFETY"):
                provider.chat("gemini-4-argon", [{"role": "user", "content": "hi"}])

    def test_a_rejected_key_is_explained(self):
        provider = GeminiProvider("key", models=[])
        with patch("requests.post", return_value=Mock(status_code=403)):
            with self.assertRaisesRegex(ValueError, "rejected this API key"):
                provider.chat(
                    "gemini-4-argon", [{"role": "user", "content": "hi"}]
                )

    def test_an_account_is_never_used_without_a_key(self):
        provider = GeminiProvider("", models=["pinned"])
        with patch.dict(os.environ, {"GEMINI_API_KEY": "", "GOOGLE_API_KEY": ""}):
            self.assertFalse(provider.validate_api_key())
            with self.assertRaisesRegex(ValueError, "antigravity"):
                provider._credential()


if __name__ == "__main__":
    unittest.main()
