import unittest
from unittest.mock import patch

from providers import browser_protocol as protocol
from providers.browser_chat import MODEL
from providers.browser_sites import SITES


def tool(name):
    return {"name": name, "description": "d" * 900,
            "parameters": {"type": "object", "required": ["path"], "properties": {
                "path": {"type": "string", "description": "x" * 900}, "limit": {"type": "integer"}}}}


class LongMessageTests(unittest.TestCase):
    def test_tool_descriptions_shrink_to_the_budget(self):
        tools = [tool(f"tool{n}") for n in range(23)]
        full = protocol.tool_instructions(tools)
        small = protocol.tool_instructions(tools, budget=15_000)
        self.assertGreater(len(full), 30_000)
        self.assertLess(len(small), 16_000)
        self.assertIn('"name":"tool22"', small)
        self.assertIn('"path":"string","limit":"integer?"', small)

    def test_an_engine_sized_request_fits_one_gemini_message(self):
        from providers.browser_chat import BaseBrowserChatProvider
        sent = []

        class Gemini(BaseBrowserChatProvider):
            site_id = "gemini"
            site_label = "Gemini"
            validate_api_key = lambda self: True
            _bridge = lambda self, prompt, **kwargs: sent.append(prompt) or "ok"

        with patch("providers.browser_chat.browser_sessions.resume", return_value=(None, 0)), \
                patch("providers.browser_chat.browser_sessions.remember"):
            Gemini("")._converse(MODEL, [{"role": "system", "content": "s" * 40_000},
                                         {"role": "user", "content": "u" * 20_000 + " FINAL TASK"}],
                                 tools=[{"type": "function", "function": tool(f"tool{n}")} for n in range(23)])
        self.assertLessEqual(len(sent[0]), SITES["gemini"]["message_chars"])
        self.assertIn("Do not say you lack access", sent[0][-600:])
        self.assertIn('"name":"tool22"', sent[0])
        self.assertIn("FINAL TASK\n\n---\n", sent[0])

    def test_a_disconnecting_engine_prints_nothing(self):
        from codelaboon.native_gateway import GatewayServer
        server = GatewayServer.__new__(GatewayServer)
        with patch("sys.stderr") as stderr:
            try:
                raise ConnectionResetError("closed")
            except ConnectionResetError:
                server.handle_error(None, ("127.0.0.1", 1))
        stderr.write.assert_not_called()


if __name__ == "__main__":
    unittest.main()
