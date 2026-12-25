import unittest
from unittest.mock import patch

from codelaboon import claude_engine, external_engines
from providers import browser_headless as headless


class Provider:
    model_names = {"web-default": "Gemini"}
    ready = True

    def validate_api_key(self):
        return self.ready


class EngineModelTests(unittest.TestCase):
    def test_the_chosen_model_is_listed_even_if_discovery_has_not_reached_it(self):
        model = external_engines.requested_model(["--model", "gemini_browser/web-default"])
        rows = external_engines.with_requested([{"id": "free"}], {"gemini_browser": Provider()}, model)
        self.assertEqual([row["id"] for row in rows], ["free", model])
        self.assertEqual(external_engines.requested_model(["--model=codelaboon/a/b"]), "a/b")

    def test_an_unconfigured_choice_is_an_error_not_a_silent_fallback(self):
        provider = Provider()
        provider.ready = False
        with self.assertRaisesRegex(RuntimeError, "not set up"):
            external_engines.with_requested([], {"gemini_browser": provider}, "gemini_browser/web-default")

    def test_claude_code_gets_room_beyond_its_own_prompt(self):
        with patch.dict("os.environ", {"CODELABOON_CLAUDE_CONTEXT_TOKENS": ""}):
            self.assertEqual(claude_engine.context_tokens("free"), 128_000)
            self.assertEqual(claude_engine.context_tokens("gemini_browser/web-default"), 75_000)


class SiteErrorTests(unittest.TestCase):
    def test_a_site_failure_message_is_not_returned_as_an_answer(self):
        with self.assertRaisesRegex(headless.BrowserChatError, "its own error"):
            headless._reject_site_error("gemini", "Gemini",
                                        "I seem to be encountering an error. Can I try something else for you?")
        headless._reject_site_error("gemini", "Gemini", "Something went wrong. Here is why: " + "x" * 200)
        headless._reject_site_error("chatgpt", "ChatGPT", "Something went wrong.")


if __name__ == "__main__":
    unittest.main()
