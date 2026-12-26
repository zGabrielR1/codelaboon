import contextlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codelaboon import cli, settings, task_console, work
from config import providers
from providers import browser_custom

BROKEN = 'api_key = "keep-me"\n[oops\n'


class DamagedFileTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        for target in (patch.object(providers, "CONFIG_DIR", self.root),
                       patch.object(providers, "PROVIDERS_CONFIG_FILE", self.root / "providers.toml"),
                       patch.dict("os.environ", {"CODELABOON_CONFIG_DIR": folder.name})):
            target.start()
            self.addCleanup(target.stop)

    def damaged(self, name):
        path = self.root / name
        path.write_text(BROKEN, encoding="utf-8")
        return path

    def test_saving_a_provider_keeps_an_unreadable_file(self):
        path = self.damaged("providers.toml")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(providers.save_provider_config("groq", {"api_key": "new"}))
        self.assertEqual(path.read_text(encoding="utf-8"), BROKEN)

    def test_configure_stops_before_asking_for_a_key(self):
        self.damaged("providers.toml")
        with contextlib.redirect_stdout(io.StringIO()):
            harness = cli.CodelaboonCLI()
        with patch("getpass.getpass", side_effect=AssertionError("asked")):
            with self.assertRaises(SystemExit) as stopped:
                harness.configure_provider("groq")
        self.assertIn("nothing was saved", stopped.exception.code)

    def test_websites_and_settings_are_not_overwritten(self):
        for name, save in ((browser_custom.FILE, lambda: browser_custom.add(
                {"name": "Example", "url": "https://example.com"})),
                ("settings.json", lambda: settings.save({"update_checks": False}))):
            path = self.damaged(name)
            with self.assertRaisesRegex(ValueError, "nothing was saved"):
                save()
            self.assertEqual(path.read_text(encoding="utf-8"), BROKEN)

    def test_work_config_and_port_are_reported(self):
        path = self.root / "work.json"
        path.write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "JSON object"):
            work.configuration(path)
        errors = io.StringIO()
        with contextlib.redirect_stderr(errors), self.assertRaises(SystemExit):
            task_console.main(["--open", "--port", "70000"])
        self.assertIn("Port must be between", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
