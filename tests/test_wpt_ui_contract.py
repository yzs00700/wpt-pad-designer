# -*- coding: utf-8 -*-
"""Static contract checks for the 09 simulation panel and fix confirmation UI."""
from __future__ import annotations

import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
HTML = (HERE / "wpt-pad-designer.html").read_text(encoding="utf-8")


class SimPanelContractTests(unittest.TestCase):
    def test_section_title_and_state_badges(self):
        self.assertIn("09 · 计算仿真", HTML)
        self.assertNotIn("09 · 计算与仿真", HTML)
        self.assertIn('id="emStateBadge"', HTML)
        self.assertIn('id="thermalStateBadge"', HTML)
        self.assertIn("function syncSimStateBadges()", HTML)
        self.assertIn("const precision=(dim==='2d'||acc)?'精确':'快速';", HTML)

    def test_master_switch_removed_and_status_moved_below_run(self):
        self.assertNotIn('id="simMasterSel"', HTML)
        self.assertNotIn('id="simMasterNote"', HTML)
        self.assertIn('class="simRunMeta"', HTML)
        self.assertGreater(HTML.index('id="aedtTag"'), HTML.index('id="runSelectedBtn"'))

    def test_fix_action_uses_custom_confirmation_modal(self):
        self.assertIn('id="fixModal"', HTML)
        self.assertIn('id="fixModalOk"', HTML)
        self.assertIn('id="fixModalCancel"', HTML)
        self.assertIn("function openFixModal(", HTML)
        self.assertIn("function confirmFix(", HTML)
        self.assertNotIn("confirm('应用整改", HTML)

    def test_litz_action_only_writes_legal_select_options(self):
        # V1.3：整改改为“一次到位”，但仍只写入下拉里实际存在的股数档
        start = HTML.index("function litzOptions(")
        end = HTML.index("function planLitzJ(", start)
        block = HTML[start:end]
        self.assertIn(".options", block)
        self.assertIn("opts.find", block)

    def test_fix_preview_shows_old_and_new_values(self):
        start = HTML.index("function openFixModal(")
        end = HTML.index("function applyFix(", start)
        block = HTML[start:end]
        self.assertIn("当前", block)
        self.assertIn("应用后", block)
        self.assertIn("旧仿真结果", block)

    def test_calibration_writeback_supports_rect_and_square(self):
        for token in ('id="calShape"', 'id="calRectLout"', 'id="calRectWout"',
                      'id="calRectLin"', 'id="calRectWin"'):
            self.assertIn(token, HTML, token)
        start = HTML.index("function calApplyToDesign(")
        end = HTML.index("function calLibRender(", start)
        block = HTML[start:end]
        for token in ("rectLout", "rectWout", "rectLin", "rectWin", "rectSquare", "rect?'rect':'circ'", "applyInput(o)"):
            self.assertIn(token, block, token)

    def test_guide_only_fixes_do_not_change_parameters(self):
        start = HTML.index("const FIXES={")
        end = HTML.index("let pendingFix=null;", start)
        block = HTML[start:end]
        self.assertIn("A02:[", block)
        self.assertIn("A14:[", block)
        self.assertIn("guide:", block)
        self.assertIn("function openGuideModal(", HTML)
        self.assertIn("if(pendingFix.guide)", HTML)
        self.assertIn("if(o.a.guide) return true;", HTML)


if __name__ == "__main__":
    unittest.main(verbosity=2)
