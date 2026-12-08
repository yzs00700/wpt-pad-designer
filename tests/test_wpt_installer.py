# -*- coding: utf-8 -*-
"""P3 installer contract: launcher and shortcut helper are present."""
from __future__ import annotations

import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
INSTALLER = HERE / "install_wpt.ps1"


class InstallerContractTests(unittest.TestCase):
    def test_launcher_and_installer_exist(self):
        self.assertTrue((HERE / "launch_wpt.bat").exists())
        self.assertTrue(INSTALLER.exists())

    def test_installer_supports_install_check_and_uninstall(self):
        text = INSTALLER.read_text(encoding="utf-8")
        for token in ("WPT Pad Designer.lnk", "-NoShortcut", "-Uninstall",
                      "launch_wpt.bat", "AEDT CPython"):
            self.assertIn(token, text, token)

    def test_bridge_keeps_program_dir_clean(self):
        text = (HERE / "wpt_launcher.py").read_text(encoding="utf-8")
        self.assertIn('env["PYTHONDONTWRITEBYTECODE"] = "1"', text)
        self.assertIn("cwd=str(log_path.parent)", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
