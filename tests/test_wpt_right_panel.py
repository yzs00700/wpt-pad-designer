# -*- coding: utf-8 -*-
"""右侧输出面板结构回归：分类、去重、对齐、利兹线外径、备注清理。"""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import wpt_launcher  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except Exception:  # pragma: no cover
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "playwright not installed")
class RightPanelLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="wpt_right_panel_")
        cls.srv, cls.thread = wpt_launcher.start_static_bridge(0, Path(cls.tmp))
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]

    @classmethod
    def tearDownClass(cls):
        try:
            cls.srv.shutdown()
            cls.srv.server_close()
        finally:
            cls.thread.join(timeout=5)
            shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_right_panel_is_categorized_deduplicated_and_aligned(self):
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(self.base, wait_until="load")
            page.wait_for_timeout(1200)
            result = page.evaluate(
                """async () => {
                  await refreshProjects();
                  const list = await (await fetch(API + '/projects')).json();
                  const item = list.items.find(i => i.file.indexOf('100W-A') >= 0 && i.file.indexOf('TX') >= 0) || list.items[0];
                  await loadProject(item.file);
                  await new Promise(r => setTimeout(r, 300));
                  const section = document.getElementById('params').closest('.rsec');
                  const headings = () => [...section.querySelectorAll('.subhd')].map(h =>
                    h.querySelector('.subno').textContent + ' ' + h.lastElementChild.textContent);
                  const groups = headings();
                  const split = document.getElementById('rxSplit');
                  split.click();
                  const splitGroups = headings();
                  split.click();
                  const labels = id => [...document.querySelectorAll('#' + id + ' tr')]
                    .map(tr => {
                      const td = tr.querySelector('td');
                      if (!td || td.classList.contains('grp')) return '';
                      return ((td.childNodes[0] || {}).textContent || td.textContent || '').trim();
                    }).filter(Boolean);
                  const names = ['params', 'sideTbl', 'topoTbl', 'loss', 'dims'];
                  const all = [];
                  names.forEach(id => labels(id).forEach(x => all.push({id, label: x})));
                  const counts = {};
                  all.forEach(x => { counts[x.label] = (counts[x.label] || 0) + 1; });
                  const dup = Object.entries(counts).filter(([k, v]) => v > 1);
                  const aligns = id => [...document.querySelectorAll('#' + id + ' tr')]
                    .map(tr => {
                      const tds = [...tr.querySelectorAll('td')];
                      if (tds.length !== 2) return null;
                      return [getComputedStyle(tds[0]).textAlign, getComputedStyle(tds[1]).textAlign];
                    }).filter(Boolean);
                  const lead = document.getElementById('leadNote');
                  return {
                    groups, splitGroups,
                    dup,
                    topoAligns: aligns('topoTbl'),
                    litz: (document.getElementById('litzODHint') || {}).textContent || '',
                    leadClass: lead ? lead.className : '',
                    leadBefore: lead ? getComputedStyle(lead, '::before').display : '',
                    leadAfter: lead ? getComputedStyle(lead, '::after').display : '',
                    overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                  };
                }"""
            )
            browser.close()

        self.assertEqual([], errors)
        self.assertEqual(
            ["4.1 绕组与工作点", "4.2 利兹线与铜截面", "4.3 电阻与损耗", "4.4 磁场与 EMC",
             "4.5 线圈 TX / RX · 自感与 Q"],
            result["groups"],
        )
        self.assertEqual(result["groups"], result["splitGroups"])
        self.assertEqual([], result["dup"], result["dup"])
        for align in result["topoAligns"]:
            self.assertEqual(["start", "right"], align, result["topoAligns"])
        self.assertIn("估算成品外径", result["litz"])
        self.assertIn("mm", result["litz"])
        self.assertIn("noTag", result["leadClass"])
        self.assertEqual("none", result["leadBefore"])
        self.assertEqual("none", result["leadAfter"])
        self.assertEqual(0, result["overflow"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
