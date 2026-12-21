"""V1.4 定标工具界面：折叠、手动/实测切换、气隙联动与统一保存入口。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import wpt_launcher

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "playwright not installed")
class CalibrationUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = cls.enterClassContext(TemporaryDirectory())
        server, thread = wpt_launcher.start_static_bridge(0, Path(tmp))
        cls.addClassCleanup(thread.join, 5)
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        cls.url = f"http://127.0.0.1:{server.server_port}"
        pw = cls.enterClassContext(sync_playwright())
        cls.browser = pw.chromium.launch(headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        self.page = self.browser.new_page(viewport={"width": 1600, "height": 960})
        self.addCleanup(self.page.close)
        self.errors = []
        self.dialogs = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.on("dialog", self._on_dialog)
        self.page.goto(self.url)
        self.page.wait_for_function("window.__WPT_READY__", timeout=8000)
        # 让首屏自动连接逻辑结束，避免和测试操作抢占 calDevBusy
        self.page.wait_for_timeout(600)
        self.ev = self.page.evaluate

    def _on_dialog(self, dialog):
        self.dialogs.append((dialog.type, dialog.message))
        if dialog.type == "prompt":
            dialog.accept("UI回归定标")
        elif dialog.type == "confirm":
            dialog.accept()
        else:
            dialog.dismiss()

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def click(self, selector):
        self.page.locator(selector).dispatch_event("click")

    def visible(self, selector):
        return self.ev(
            "(s)=>{const e=document.querySelector(s);if(!e)return null;"
            "const cs=getComputedStyle(e);return cs.display!=='none';}",
            selector,
        )

    def test_form_is_folded_by_default_and_sections_work_as_accordion(self):
        self.assertFalse(self.ev("$('calFormFold').open"))
        info = self.ev("""async () => {
            const sleep = (ms) => new Promise(r => setTimeout(r, ms));
            const secs = [...document.querySelectorAll('#calBody details.calSec')];
            const out = {
                n: secs.length,
                open: secs.map(d => d.open),
                titles: secs.map(d => (d.querySelector('summary') || {}).textContent.trim()),
            };
            secs[0].open = true; await sleep(80);
            secs[1].open = true; await sleep(80);
            out.after = secs.map(d => d.open);
            return out;
        }""")
        self.assertEqual(info["n"], 8)
        self.assertEqual(info["open"], [False] * 8)
        self.assertEqual([t[:2] for t in info["titles"]],
                         ["a.", "b.", "c.", "d.", "e.", "f.", "g.", "h."])
        # 打开 b 时 a 自动收起
        self.assertFalse(info["after"][0])
        self.assertEqual(info["after"].count(True), 1)
        self.assertTrue(info["after"][1])
        # 14.4 不再保留第二个“存入定标库”入口
        self.assertFalse(self.ev("!!document.getElementById('calScanSave')"))
        self.assertEqual(self.ev("$('calLockBtn').textContent.trim()"), "设为当前基准")

    def test_manual_and_measured_modes_switch_gap_and_height(self):
        # 默认手动单只：气隙、高度都不显示
        self.assertTrue(self.ev("$('calInputModeSel').querySelector('.on').dataset.v === 'manual'"))
        self.assertTrue(self.ev("$('calCapSection').classList.contains('calModeOff')"))
        self.assertFalse(self.visible("#calGapGrp"))
        self.assertFalse(self.visible("#calScanGap"))
        # 手动 + 成对：只显示 14.3b 气隙
        self.click('#calModeSel button[data-v="pair"]')
        self.assertTrue(self.visible("#calGapGrp"))
        self.assertFalse(self.visible("#calScanGap"))
        self.assertFalse(self.ev("$('calL').readOnly"))
        # 成对 + 实测：隐藏 14.3b 气隙，只显示 14.4 高度
        self.click('#calInputModeSel button[data-v="measure"]')
        self.assertTrue(self.ev("!$('calCapSection').classList.contains('calModeOff')"))
        self.assertFalse(self.visible("#calGapGrp"))
        self.assertTrue(self.visible("#calScanGap"))
        self.assertTrue(self.visible("#calCapPair"))
        self.assertTrue(self.ev("$('calL').readOnly && $('calK').readOnly"))
        self.assertFalse(self.ev("$('calDevLink82').disabled"))
        # 单只 + 实测：高度也隐藏
        self.click('#calModeSel button[data-v="single"]')
        self.assertFalse(self.visible("#calGapGrp"))
        self.assertFalse(self.visible("#calScanGap"))
        self.assertTrue(self.visible("#calCapSingle"))
        # 切回手动单只：恢复可编辑并停止自动读取
        self.click('#calInputModeSel button[data-v="manual"]')
        self.assertFalse(self.ev("$('calL').readOnly"))
        self.assertTrue(self.ev("$('calDevLink82').disabled"))
        self.assertTrue(self.ev("$('calCapSection').classList.contains('calModeOff')"))

    def test_gap_and_height_stay_in_sync(self):
        self.click('#calModeSel button[data-v="pair"]')
        self.ev("()=>{const g=$('calGap');g.value='25';g.dispatchEvent(new Event('input',{bubbles:true}));}")
        self.assertEqual(self.ev("$('calScanGap').value"), "25")
        self.click('#calInputModeSel button[data-v="measure"]')
        self.ev("()=>{const g=$('calScanGap');g.value='35.5';g.dispatchEvent(new Event('input',{bubbles:true}));}")
        self.assertEqual(self.ev("$('calGap').value"), "35.5")
        self.ev("()=>{$('calL').value='15.4';$('calRac').value='25.3';}")
        gap = self.ev("calCollect().gap")
        self.assertEqual(gap, 35.5)
        # 字段被隐藏时用高度计算写入值与结构对象
        self.assertEqual(self.ev("calStructureObj().gap"), "35.5")

    def test_scan_result_writes_to_14_3_and_uses_unified_save(self):
        self.ev("""() => {
            calDevRows = [{gap: 20.5, lo: 16.7107, ls: 14.1171, ro: 27.4, rs: 29.91,
                           k: 0.3943, m: 6.489}];
            calDevRowIdx = 0;
            calScanRender();
        }""")
        self.ev("$('calScanTo82').click()")
        self.page.wait_for_timeout(150)
        self.assertTrue(self.ev("$('calFormFold').open"))
        self.assertEqual(self.ev("$('calInputModeSel').querySelector('.on').dataset.v"), "measure")
        self.assertEqual(self.ev("$('calModeSel').querySelector('.on').dataset.v"), "pair")
        self.assertEqual(self.ev("$('calK').value"), "0.3943")
        self.assertEqual(self.ev("$('calM').value"), "6.49")
        self.assertEqual(self.ev("$('calScanGap').value"), "20.5")
        self.assertTrue(self.ev("""() => {
            const secs = [...document.querySelectorAll('#calBody details.calSec')];
            const open = secs.filter(d => d.open);
            return open.length === 1 && open[0].querySelector('summary').textContent.trim().startsWith('h.');
        }"""))
        # 14.3h 显示读数且为只读，保存走统一的“保存到定标库”
        self.assertTrue(self.ev("$('calL').readOnly"))
        self.ev("() => { $('calL').value = '15.4505'; $('calRac').value = '25.35'; }")
        before = self.ev("calLibAll().length")
        self.click("#calAddBtn")
        self.page.wait_for_timeout(120)
        self.assertEqual(self.ev("calLibAll().length"), before + 1)
        rec = self.ev("calLibAll()[0]")
        self.assertEqual(rec["name"], "UI回归定标")
        self.assertEqual(rec["gap"], 20.5)
        self.assertEqual(rec["l"], 15.4505)
        self.assertFalse(rec["verified"])
        self.assertIn("待 2D/3D 仿真验证", self.ev("$('statusMsg').textContent"))
        self.assertIn("待仿真验证", self.ev("$('calLibList').textContent"))


if __name__ == "__main__":
    unittest.main()
