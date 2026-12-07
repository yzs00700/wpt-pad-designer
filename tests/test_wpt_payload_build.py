# -*- coding: utf-8 -*-
"""P2-3: wpt-payload.js source and the inline HTML block stay identical."""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
HTML = (HERE / "wpt-pad-designer.html").read_text(encoding="utf-8")


class PayloadBuildTests(unittest.TestCase):
    def test_inline_block_matches_source(self):
        p = subprocess.run([sys.executable, "build_payload.py", "--check"],
                           cwd=str(HERE), capture_output=True, text=True)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)

    def test_html_uses_payload_builder(self):
        self.assertIn("<!-- WPT_PAYLOAD_START -->", HTML)
        self.assertIn("<!-- WPT_PAYLOAD_END -->", HTML)
        self.assertIn("WPTThermalPayload.build(d,L,{", HTML)
        self.assertIn("WPTThermalPayload.losses", HTML)
        self.assertIn("WPTThermalPayload.build3d(d,ov,{", HTML)
        self.assertIn("WPTThermalPayload.solve2d(d,itx,irx,ptx,prx", HTML)
        self.assertIn("WPTThermalPayload.predicted(part,r)", HTML)
        self.assertIn("WPTThermalPayload.calPoints", HTML)
        self.assertIn("WPTThermalPayload.calStatus", HTML)
        self.assertIn("WPTThermalPayload.coreLossPv(FM,f,B_T,T)", HTML)
        self.assertIn("global.WPTThermalPayload", HTML)

    def test_builder_keeps_required_keys(self):
        src = (HERE / "wpt-payload.js").read_text(encoding="utf-8")
        for key in ("loss_coil", "loss_coil_rx", "loss_alu", "loss_fer",
                    "shape", "geomLout", "geomWout", "geomLin", "geomWin",
                    "cool", "fan", "fanQ", "hEff", "htcCalibrated",
                    "meshType", "fullModel", "contactR", "radiation",
                    "function losses", "function build3d", "core_loss_total_range_W",
                    "regionMode", "function solve2d", "projectName",
                    "function predicted", "ferrite_tx_max_C",
                    "function calPoints", "function calStatus", "热签核 NOT_VERIFIED",
                    "function coreLossPv", "pv_temp"):
            self.assertIn(key, src, key)


if __name__ == "__main__":
    unittest.main(verbosity=2)
