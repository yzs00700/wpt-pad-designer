# -*- coding: utf-8 -*-
"""Static contract checks for the thermal request built by the page.

The page is a single HTML file with inline JavaScript, so these checks read the
payload block as text.  They are intentionally narrow: they guard the P0-2
wiring (cooling and layer switches) without pretending to execute the UI.
"""
from __future__ import annotations

import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
HTML = (HERE / "wpt-pad-designer.html").read_text(encoding="utf-8")


def thermal_payload_block() -> str:
    start = HTML.index("WPTThermalPayload.build(d,L,{")
    end = HTML.index("});", start)
    source = (HERE / "wpt-payload.js").read_text(encoding="utf-8")
    return HTML[start:end] + "\n" + source


class ThermalPagePayloadTests(unittest.TestCase):
    def test_payload_sends_active_cooling_inputs(self):
        block = thermal_payload_block()
        for token in ("cool: d.cool", "fan: d.fan", "fanQ: d.fanQ", "hEff: d.hEff"):
            self.assertIn(token, block, token)
        # baseHtc remains the passive fallback; active cooling must also carry hEff.
        self.assertIn("baseHtc: 10", block)
        self.assertIn("hEff: d.hEff", block)

    def test_payload_sends_layer_switches(self):
        block = thermal_payload_block()
        for token in ("insOn:", "timOn:", "ferOn:", "aluOn:"):
            self.assertIn(token, block, token)

    def test_result_panel_shows_htc_source_and_status(self):
        start = HTML.index("function renderThermal(r, src)")
        end = HTML.index("function ", start + 10)
        block = HTML[start:end]
        self.assertIn("htc_source", block)
        self.assertIn("htc_status", block)

    def test_payload_sends_geometry_shape(self):
        block = thermal_payload_block()
        for token in ("shape: d.shape", "geomLout:", "geomWout:", "geomLin:", "geomWin:"):
            self.assertIn(token, block, token)

    def test_result_panel_shows_thermal_note(self):
        start = HTML.index("function renderThermal(r, src)")
        end = HTML.index("function ", start + 10)
        block = HTML[start:end]
        self.assertIn("r.thermal_note", block)
        self.assertIn("热几何 / 口径", block)

    def test_four_step_navigation(self):
        for token in ('class="flowNav"', 'href="#secWork"', 'href="#secGeom"',
                      'href="#verdictSec"', 'href="#secReport"',
                      'id="secWork"', 'id="secGeom"', 'id="secReport"'):
            self.assertIn(token, HTML, token)

    def test_wide_layout_defaults(self):
        start = HTML.index("function defaults()")
        end = HTML.index("const D=defaults()", start)
        block = HTML[start:end]
        self.assertIn("vw>=1280", block)
        self.assertIn("340,520", block)
        self.assertIn("280,420", block)

    def test_api_uses_page_origin(self):
        line = next(l for l in HTML.splitlines() if "const API=" in l)
        self.assertIn("location.origin", line)
        self.assertIn("localhost:8765", line)  # file:// fallback only


if __name__ == "__main__":
    unittest.main(verbosity=2)
