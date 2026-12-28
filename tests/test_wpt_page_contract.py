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
        self.assertIn("baseHtc: baseHtc", block)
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


class ProjectLibraryPageContractTests(unittest.TestCase):
    def test_project_controls_exist(self):
        for token in ('id="projDir"', 'id="projDirApply"', 'id="projDirDefault"',
                      'id="projOpenFile"', 'id="projFileInput"', 'id="projOpenFolder"',
                      'id="projStatus"', 'id="projList"', 'id="runList"',
                      'id="newProjectBtn"', 'id="delProjectBtn"',
                      'id="engName"', 'id="newEngBtn"'):
            self.assertIn(token, HTML, token)

    def test_project_section_is_grouped_and_has_no_notes(self):
        start = HTML.index('<section class="sec" id="secReport">')
        end = HTML.index('</section>', start)
        block = HTML[start:end]
        for label in ('<span>项目</span>', '<span>文件导出</span>', '<span>工程文件</span>'):
            self.assertIn(label, block, label)
        self.assertEqual(block.count('class="subhd"'), 3)
        self.assertNotIn('class="note"', block)
        self.assertIn('class="subLite"', block)

    def test_collapse_starts_closed_without_persistence(self):
        start = HTML.index("(function initCollapse(){")
        end = HTML.index("\n})();", start)
        block = HTML[start:end]
        self.assertIn("saved['sec'+i]=true", block)
        self.assertIn("saved['rsec'+i]=true", block)
        self.assertNotIn("localStorage.getItem", block)
        self.assertNotIn("localStorage.setItem", block)

    def test_project_store_uses_disk_endpoints(self):
        for endpoint in ("/projects'", "/projects/load?file=", "/projects/save",
                         "/projects/delete", "/projects/delete-group'",
                         "/projects/settings", "/projects/open-folder"):
            self.assertIn("projApi('" + endpoint if endpoint.endswith("'") else
                          "projApi('" + endpoint, HTML, endpoint)
        self.assertNotIn("lsAll(", HTML)
        self.assertNotIn("localStorage.setItem(LS,", HTML)

    def test_save_dedupes_unchanged_results(self):
        self.assertIn("function resultsSignature(res)", HTML)
        self.assertIn("sig!==prevSig", HTML)
        self.assertIn("sig!==newestSig", HTML)

    def test_thermal_signoff_window_exists(self):
        for token in ('id="htcBase"', 'id="htcCalibrated"', 'id="meshIndependent"',
                      'id="kCurveProvided"', 'id="thermalSignoffExport"',
                      'id="thermalSignoffImport"', 'id="contactRVal"'):
            self.assertIn(token, HTML, token)
        self.assertIn("function applyThermalSignoff(", HTML)
        self.assertIn("wpt-thermal-signoff-v1", HTML)

    def test_payload_carries_signoff_fields(self):
        block = thermal_payload_block()
        for token in ("baseHtc: baseHtc", "htcCalibrated: !!opts.htcCalibrated",
                      "meshIndependent: !!opts.meshIndependent", "kCurveProvided: !!opts.kCurveProvided"):
            self.assertIn(token, block, token)

    def test_word_export_is_available(self):
        self.assertIn('id="wordBtn"', HTML)
        self.assertIn("application/vnd.openxmlformats-officedocument.wordprocessingml.document", HTML)
        self.assertIn("inlineReportImages", HTML)

    def test_delete_active_project_clears_results(self):
        start = HTML.index("$('delBtn').addEventListener('click',async()=>{")
        end = HTML.index("async function applyProjDir(", start)
        block = HTML[start:end]
        self.assertIn("activeProject.file===file", block)
        self.assertIn("clearResultsUI()", block)
        self.assertIn("const last=siblings.length<=1", block)
        self.assertIn("if(last) $('projName').value=''", block)

    def test_project_group_save_and_delete_wiring(self):
        self.assertIn("project_name:projectName", HTML)
        self.assertIn("/projects/delete-group", HTML)
        self.assertIn("$('delProjectBtn').addEventListener", HTML)
        self.assertIn("$('newProjectBtn').addEventListener", HTML)


if __name__ == "__main__":
    unittest.main(verbosity=2)
