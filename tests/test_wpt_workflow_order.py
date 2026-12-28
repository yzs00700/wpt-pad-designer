"""Workflow order, moved controls and calibration bindings, without a solver."""
import tempfile
import unittest
from pathlib import Path

import wpt_launcher

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipUnless(sync_playwright, "playwright not installed")
class WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        server, thread = wpt_launcher.start_static_bridge(0, Path(cls.tmp.name))
        cls.addClassCleanup(thread.join, 5)
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        cls.url = "http://127.0.0.1:%d" % server.server_address[1]
        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        cls.browser = pw.chromium.launch(headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page()
        self.addCleanup(self.page.close)
        self.errors = []
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.page.goto(self.url)
        self.page.wait_for_function("window.__WPT_READY__ && state.last != null")

    def tearDown(self):
        self.assertEqual([], self.errors)

    def test_workflow(self):
        p = self.page
        self.assertEqual(p.locator("aside.side .sec").nth(2).locator(".subhd").all_text_contents(),
                         ["3.1电源 / 负载（解析预筛）", "3.2线圈对象", "3.3RX 参数设置",
                          "3.4线圈结构", "3.5补偿拓扑"])
        self.assertEqual(p.evaluate("""() => [...document.querySelectorAll('aside.side .sec')]
            .slice(3,9).map(s => [s.querySelector('.subno').textContent,
                s.querySelector('.secInstall input')?.id || null])"""),
                         [["4.1", None], ["5.1", "insOn"], ["6.1", "ferOn"],
                          ["7.1", "timOn"], ["8.1", "aluOn"], ["9.1", "shellOn"]])
        for w, h in ((1024, 768), (1366, 768), (1920, 1080)):
            with self.subTest(width=w):
                p.set_viewport_size(dict(width=w, height=h))
                p.locator("aside.side .sec > .sech").nth(2).click(timeout=4000)
                self.assertTrue(p.locator("#rxSplit").is_visible())
                self.assertTrue(p.locator("#topoSel").is_visible())
                p.locator('.flowNav a[href="#secGeom"]').click(timeout=4000)
                if not p.locator("#dims53Head").is_visible():
                    p.locator("#secGeom > .sech").click(timeout=4000)
                self.assertTrue(p.locator("#dims53Head").is_visible())
                self.assertFalse(p.locator("#rxSplit").is_visible())
                self.assertEqual(0, p.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth"))

    def test_search_lock(self):
        p = self.page
        result = p.evaluate("""() => {
            const flags = () => ['vdc','rxSplit','sideSel','shape','topoSel','circOD','shellOn']
                .map(id => ($(id).querySelector('button') || $(id)).disabled);
            const before = flags();
            $('searchMode').click();
            const locked = flags();
            $('searchMode').click();
            return {before, locked, after:flags(), future:$('structureSel').querySelector('[data-v=array]').disabled};
        }""")
        self.assertEqual(result["before"], result["after"])
        self.assertEqual(result["locked"], [False] + [True] * 6)
        self.assertTrue(result["future"])

    def test_calibration_order_and_binding(self):
        p = self.page
        self.assertEqual(p.locator("#calBody details.calSec > summary > span").all_text_contents(),
                         ["a. 定标定义", "b. 线圈几何", "c. 绝缘材料", "d. 磁板屏蔽",
                          "e. 导热材料", "f. 背板 / 冷却", "g. 结构封装", "h. 实测电参数"])
        p.locator("#calibToolSec > .sech").click()
        for key, name, other in [("c", "Ins", "Fer"), ("d", "Fer", "Ins")]:
            p.evaluate("k => openCalForm(k)", key)
            panel = p.locator("#calBody details.calSec[open]")
            self.assertEqual(panel.locator("#cal" + name + "Mat").count(), 1)
            checkbox = panel.locator("#cal" + name + "On")
            other_box = p.locator("#cal" + other + "On")
            old = other_box.is_checked()
            checkbox.uncheck(timeout=4000)
            self.assertFalse(panel.locator("#cal" + name + "Body").is_visible())
            checkbox.check(timeout=4000)
            self.assertTrue(panel.locator("#cal" + name + "Body").is_visible())
            self.assertEqual(other_box.is_checked(), old)
