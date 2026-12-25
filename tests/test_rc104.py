import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class VerifyScriptTests(unittest.TestCase):
    """The release stops if verify.sh requires a file that was removed."""

    def test_every_required_path_exists(self):
        script = (ROOT / "scripts/verify.sh").read_text(encoding="utf-8")
        for name in ("required_files", "required_dirs"):
            body = re.search(name + r"=\((.*?)\n\)", script, re.S).group(1)
            missing = [path for path in re.findall(r'"([^"]+)"', body) if not (ROOT / path).exists()]
            self.assertEqual(missing, [], name)


if __name__ == "__main__":
    unittest.main()
