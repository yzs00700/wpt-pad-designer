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

    def test_native_window_logo_and_shortcut_contract(self):
        import wpt_launcher as _L
        text = (HERE / "wpt_launcher.py").read_text(encoding="utf-8")
        for token in ("_desktop_loading_html", "ensure_desktop_shortcut",
                      "webview.create_window", f"WPT Pad {_L.DISPLAY_VERSION}.lnk",
                      '"brand" / "wpt_512.png"', "支持 ANSYS AEDT 2025 R2",
                      "--force-static", "_window_icon", "focus_existing_window",
                      "_app_menu", "完全退出（关闭桥接）", "打开数据目录"):
            self.assertIn(token, text, token)


if __name__ == "__main__":
    unittest.main(verbosity=2)
