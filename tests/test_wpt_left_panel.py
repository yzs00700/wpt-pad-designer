# -*- coding: utf-8 -*-
"""左侧设计参数面板回归：流程图标、JSON 导出框、分类顺序、标签去重、紧凑输入宽度。"""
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
class LeftPanelLayoutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="wpt_left_panel_")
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

    def test_left_panel_is_categorized_and_consistent(self):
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
                  await loadProject(list.items[0].file);
                  await new Promise(r => setTimeout(r, 250));
                  document.querySelectorAll('aside.side .sec').forEach(sec => {
                    sec.classList.remove('collapsed');
                    const h = sec.querySelector('.sech'); if (h) h.setAttribute('aria-expanded', 'true');
                  });
                  await new Promise(r => setTimeout(r, 100));
                  const nav = [...document.querySelectorAll('.flowNav a')].map(a => ({
                    text: a.textContent.trim(), icon: !!a.querySelector('svg'), title: a.getAttribute('title') || ''
                  }));
                  const exportBtn = document.getElementById('export');
                  const exportStyle = exportBtn ? getComputedStyle(exportBtn) : null;
                  const titles = [...document.querySelectorAll('aside.side .sec > .sech')]
                    .map(h => h.textContent.trim().replace(/\\s+/g, ' ').replace(/\\s*安装$/, ''));
                  const labels = [];
                  document.querySelectorAll('aside.side .sec label').forEach(l => {
                    if (l.closest('#calLeftFormHost')) return;   /* 14.3 搬入的 8.2 定标表单（含 RX 几何）单独一块 */
                    const first = (l.childNodes[0] && l.childNodes[0].textContent || '').trim();
                    if (first && !first.startsWith('安装')) labels.push(first);
                  });
                  const counts = {};
                  labels.forEach(x => { counts[x] = (counts[x] || 0) + 1; });
                  const dup = Object.entries(counts).filter(([k, v]) => v > 1);
                  const valedit = [...document.querySelectorAll('.valedit')]
                    .map(e => Math.round(e.getBoundingClientRect().width)).filter(w => w > 0);
                  const sectionIcons = document.querySelectorAll('aside.side .sec > .sech .secico').length;
                  return {
                    nav, titles, dup, valedit, sectionIcons,
                    exportClass: exportBtn ? exportBtn.className : '',
                    exportBorder: exportStyle ? exportStyle.borderTopWidth : '',
                    exportText: exportBtn ? exportBtn.textContent.trim() : '',
                    overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                  };
                }"""
            )
            browser.close()

        self.assertEqual([], errors)
        self.assertEqual(4, len(result["nav"]))
        self.assertTrue(all(x["icon"] for x in result["nav"]), result["nav"])
        self.assertTrue(all(x["title"] for x in result["nav"]), result["nav"])
        self.assertIn("btn", result["exportClass"])
        self.assertNotIn("ghost", result["exportClass"])
        self.assertNotEqual("0px", result["exportBorder"], result)
        self.assertIn("导出参数数据", result["exportText"])
        self.assertEqual([], result["dup"], result["dup"])
        self.assertIn("线圈补偿", result["titles"])
        self.assertIn("结构封装", result["titles"])
        self.assertLess(result["titles"].index("线圈补偿"), result["titles"].index("结构封装"))
        self.assertTrue(all(w == 72 for w in result["valedit"]), result["valedit"])
        self.assertGreaterEqual(result["sectionIcons"], 8, result["sectionIcons"])
        self.assertEqual(0, result["overflow"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
