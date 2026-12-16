"""RC81: fresh-Windows install, task service start, Firefox detection."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parent.parent


class InstallerScriptTests(unittest.TestCase):
    def ps1(self):
        return (ROOT / "scripts/install.ps1").read_text(encoding="utf-8")

    def test_powershell_installer_is_iex_safe(self):
        text = self.ps1()
        # The documented `irm ... | iex` flow cannot parse a param block
        # (comments may mention it; executable lines may not).
        code = "\n".join(line for line in text.splitlines()
                         if not line.strip().startswith("#"))
        self.assertNotIn("[CmdletBinding()]", code)
        self.assertNotIn("\nparam(", code)
        self.assertIn("CODELABOON_VERSION", text)

    def test_powershell_installer_extracts_wheel_via_zip_copy(self):
        text = self.ps1()
        self.assertIn("Expand-Archive", text)
        self.assertIn("-replace '\\.whl$'", text)
        self.assertIn(".zip", text)
        self.assertIn("Copy-Item (Join-Path $staging $wheel) $wheelZip", text)

    def test_installers_bootstrap_without_package_import(self):
        # A fresh machine has no requests/PyJWT, so `-m codelaboon`
        # (which imports cli.py) crashes before pip can install them.
        ps1 = self.ps1()
        sh = (ROOT / "scripts/install.sh").read_text(encoding="utf-8")
        self.assertIn("codelaboon/install.py", ps1)
        self.assertIn("codelaboon/install.py", sh)
        self.assertNotIn("-m codelaboon install", ps1)
        self.assertNotIn("-m codelaboon install", sh)

    def test_powershell_installer_refreshes_session_path(self):
        self.assertIn("GetEnvironmentVariable(\"Path\", \"User\")", self.ps1())

    def test_install_py_runs_without_third_party_imports(self):
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        completed = subprocess.run(
            [sys.executable, "-I", str(ROOT / "codelaboon/install.py"),
             "install", "--wheel", str(ROOT / "does-not-exist.whl"),
             "--no-path"],
            capture_output=True, text=True, timeout=120, env=env)
        output = (completed.stdout or "") + (completed.stderr or "")
        self.assertNotIn("ModuleNotFoundError", output)
        self.assertEqual(completed.returncode, 1)  # pip fails on the missing wheel, cleanly


class ServiceStartTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.runtime = self.root / "rt"
        self.config = self.root / "work.json"
        self.config.write_text(json.dumps(
            {"runtime": "rt", "keep_awake": False,
             "local_executable": str(self.root / "no-llama"),
             "local_model": str(self.root / "no-model.gguf"),
             "tasks": []}), encoding="utf-8")

    def test_background_reports_immediate_exit_with_log_tail(self):
        from codelaboon import service

        fake = Mock(pid=4242)
        fake.poll.return_value = 3
        with patch.object(service.subprocess, "Popen", return_value=fake):
            with self.assertRaisesRegex(RuntimeError, "exited immediately"):
                service.background(self.config)

    def test_serve_does_not_die_without_local_router(self):
        from codelaboon import service

        self.runtime.mkdir(parents=True, exist_ok=True)
        (self.runtime / "STOP").touch()
        with patch.object(service, "pending_work", return_value=True), \
                patch.object(service, "config_dir", return_value=self.root):
            service.serve(self.config)  # must return, not raise FileNotFoundError
        self.assertTrue((self.runtime / "service-info.json").is_file())


class TaskEnqueueMessageTests(unittest.TestCase):
    def test_worker_start_failure_detail_reaches_the_message(self):
        from codelaboon import task_api

        with tempfile.TemporaryDirectory() as project:
            body = {"objective": "do it", "project": project, "model": "m1"}
            with patch("codelaboon.engine_tasks.catalog",
                       return_value=[{"id": "jcode", "installed": True}]), \
                    patch("codelaboon.swarm.enqueue", return_value="task-1"), \
                    patch("codelaboon.work.start",
                          side_effect=RuntimeError("boom detail")):
                result = task_api.enqueue(body)
        self.assertFalse(result["worker_started"])
        self.assertIn("boom detail", result["message"])


class FirefoxDetectionTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.environment = patch.dict(
            os.environ,
            {"CODELABOON_CONFIG_DIR": self.directory.name}, clear=True)
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def test_find_firefox_honours_env_override(self):
        from providers.claude import firefox_bridge

        fake = Path(self.directory.name) / "firefox.exe"
        fake.touch()
        with patch.dict(os.environ, {"CODELABOON_FIREFOX": str(fake)}):
            self.assertEqual(firefox_bridge.find_firefox(), str(fake))

    def test_open_site_launches_firefox_directly_when_found(self):
        from providers.claude import firefox_bridge

        with patch.object(firefox_bridge, "find_firefox",
                          return_value="/fake/firefox.exe"), \
                patch.object(firefox_bridge.subprocess, "Popen") as popen, \
                patch.object(firefox_bridge.webbrowser, "open") as opener:
            self.assertTrue(firefox_bridge._open_site("https://chat.deepseek.com/"))
        popen.assert_called_once()
        self.assertEqual(popen.call_args.args[0][0], "/fake/firefox.exe")
        opener.assert_not_called()

    def test_browser_status_reports_marker_firefox_and_hint(self):
        from providers import browser_chat

        browser_chat.enable_site("deepseek")
        with patch("providers.claude.firefox_bridge.find_firefox",
                   return_value="/fake/firefox.exe"), \
                patch("providers.claude.firefox_bridge.firefox_is_default",
                      return_value=False):
            status = browser_chat.browser_status("deepseek")
        self.assertTrue(status["enabled"])
        self.assertTrue(status["firefox_found"])
        self.assertIs(status["firefox_is_default"], False)
        self.assertIn("temporary extension add-ons unload", status["hint"])
        self.assertIn("not the default browser", status["hint"])


if __name__ == "__main__":
    unittest.main()
