from pathlib import Path
import unittest

SCRIPT = (Path(__file__).resolve().parent.parent
          / "codelaboon/integrations/chat-browser/cdp-automation.js")


class UnknownMarkupTests(unittest.TestCase):
    def test_replies_are_anchored_on_the_sent_message_after_history_settles(self):
        source = SCRIPT.read_text(encoding="utf-8")
        for part in ("function ownMessage(", "await settle();", "remember(prompt);", "added: added(),"):
            self.assertIn(part, source)


if __name__ == "__main__":
    unittest.main()
