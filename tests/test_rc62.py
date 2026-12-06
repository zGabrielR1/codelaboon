"""RC62: curl-installable releases (verified wheel mode, source mode kept)."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from codelaboon import cli, install as install_module

ROOT = Path(__file__).resolve().parent.parent


class WheelArtifactInstall(unittest.TestCase):
    def test_install_main_parses_wheel_flag(self):
        with patch.object(install_module, 'install', return_value=True) as install:
            self.assertEqual(install_module.main(['--wheel', '/tmp/codelaboon.whl', '--no-path']), 0)
        self.assertEqual(install.call_args.kwargs['artifact'], '/tmp/codelaboon.whl')

    def test_cli_install_forwards_wheel(self):
        with patch('sys.argv', ['codelaboon', 'install', '--wheel', '/tmp/codelaboon.whl', '--no-path']), \
                patch.object(install_module, 'install', return_value=True) as install, \
                patch('codelaboon.skills.install_skills', return_value=[]):
            cli.main()
        self.assertEqual(install.call_args.kwargs['artifact'], '/tmp/codelaboon.whl')


class VendoredSourceSelection(unittest.TestCase):
    def test_vendored_env_skips_binary_resolution(self):
        from codelaboon import native_tui
        with patch.dict(os.environ, CODELABOON_ENGINE_SOURCE='vendored'), \
                patch('codelaboon.external_engines.resolved_binary') as resolved:
            self.assertIsNone(native_tui._binary_resolution('opencode'))
            resolved.assert_not_called()


class InstallerScripts(unittest.TestCase):
    def test_shell_installer_is_verified_wheel_flow_with_source_fallback(self):
        text = (ROOT / 'scripts/install.sh').read_text(encoding='utf-8')
        for needle in ('releases/download', 'SHA256SUMS', '--wheel', 'zipfile',
                       'python3.13', 'CODELABOON_VERSION', 'CODELABOON_RELEASE_BASE',
                       'install_source', 'curl -fsSL'):
            self.assertIn(needle, text)
        self.assertNotIn('git clone', text.split('install_release()')[1].split('install_source()')[0])

    def test_shell_installer_syntax(self):
        bash = shutil.which('bash')
        if not bash:
            self.skipTest('bash not available')
        subprocess.run([bash, '-n', str(ROOT / 'scripts/install.sh')], check=True)

    def test_powershell_installer_mirrors_wheel_flow(self):
        text = (ROOT / 'scripts/install.ps1').read_text(encoding='utf-8')
        for needle in ('Get-FileHash', 'Expand-Archive', '--wheel', 'CODELABOON_RELEASE_BASE',
                       '"3.13"', 'SHA256SUMS', 'Install-Source'):
            self.assertIn(needle, text)

    def test_release_workflow_stages_installers(self):
        text = (ROOT / '.github/workflows/release.yml').read_text(encoding='utf-8')
        self.assertIn('Stage curl installers', text)
        self.assertIn('cp scripts/install.sh scripts/install.ps1 dist/', text)
        # Installers must be staged before checksums are written.
        self.assertLess(text.index('Stage curl installers'), text.index('Write checksums'))


if __name__ == '__main__':
    unittest.main()
