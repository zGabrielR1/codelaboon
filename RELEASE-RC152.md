# Codelaboon 1.0.0-rc.152

This release fixes a browser chat answer that was only the website's thinking label.

With DeepSeek (Browser), Codelaboon could answer "PensandoPensando": it read the label
shown while the model was still thinking. Such labels, repeated or not, and a lone
"thought for N seconds" heading are now ignored, so Codelaboon waits for the answer.

Checked on a mock DeepSeek page, not on the real website.
