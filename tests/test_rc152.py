import json
import shutil
import subprocess
import unittest
from pathlib import Path

from codelaboon import __version__
from tests.release_version import VERSION

SOURCE = (Path(__file__).resolve().parent.parent / 'codelaboon' / 'integrations' / 'chat-browser'
          / 'cdp-automation.js').read_text(encoding='utf-8')


class ThinkingLabelTests(unittest.TestCase):
    def test_labels_are_filtered_from_reply_nodes(self):
        self.assertEqual(SOURCE.count('filter(text => text && !PLACEHOLDER.test(text))'), 2)

    @unittest.skipUnless(shutil.which('node'), 'needs node to run the page regex')
    def test_what_counts_as_a_label(self):
        pattern = next(line for line in SOURCE.splitlines() if line.strip().startswith('const PLACEHOLDER ='))
        labels = ['Pensando', 'PensandoPensando', 'Thinking...', 'Thinking\nThinking', 'Pensou por 5 segundos',
                  'Thought for 12 seconds']
        replies = ['Thinking about it: the answer is 4.', 'Pensando bem, a resposta é 4.',
                   'Thought for 2 seconds\nThe answer is 4.', 'Working as intended.']
        script = pattern + '\nconst test = t => PLACEHOLDER.test(t);' \
            + f'console.log(JSON.stringify([{json.dumps(labels)}.map(test), {json.dumps(replies)}.map(test)]))'
        output = subprocess.run([shutil.which('node'), '-'], input=script, capture_output=True, text=True,
                                encoding='utf-8', check=True, timeout=60).stdout
        matched_labels, matched_replies = json.loads(output)
        self.assertEqual(matched_labels, [True] * len(labels))
        self.assertEqual(matched_replies, [False] * len(replies))

    def test_version(self):
        self.assertEqual(__version__, VERSION)


if __name__ == '__main__':
    unittest.main()
