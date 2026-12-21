"""V1.3 页面联动。使用临时项目库和模拟结果，不启动 AEDT。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import wpt_launcher

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "playwright not installed")
class ParameterLinkTests(unittest.TestCase):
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
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.on("dialog", lambda dialog: (self.errors.append(dialog.message), dialog.dismiss()))
        self.page.goto(self.url)
        self.page.wait_for_function("window.__WPT_READY__", timeout=8000)
        self.page.locator("#xparamHead").click()
        self.ev = self.page.evaluate

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def pick(self, group, value):
        self.page.locator(f'#{group} button[data-v="{value}"]').dispatch_event("click")

    def change(self, name, value, event="change"):
        self.page.locator("#" + name).evaluate("(el,v)=>el.value=v", value)
        self.page.locator("#" + name).dispatch_event(event)

    def summary(self):
        return self.page.locator("#xparamBody").inner_text()

    def test_split_rx_keeps_tx_and_uses_each_plate_once(self):
        self.pick("sideSel", "compare")
        loss, tx_n = self.ev("[state.last.Ploss,state.last.N]")
        self.assertIsNone(self.ev("solvePayload(state.last,1,0,0,0).rx"))
        self.ev("$('rxSplit').click()")
        self.assertEqual(self.ev("solvePayload(state.last,1,0,0,0).rx.N"), tx_n)
        self.assertAlmostEqual(loss, self.ev("state.last.Ploss"))
        paths = "#xplan path[stroke-linecap=round]"
        before = self.page.locator(paths).evaluate_all("els=>els.map(el=>el.getAttribute('d'))")
        self.change("rxN", 16)
        self.assertEqual(self.page.locator("#rxN").input_value(), "16")
        self.assertEqual(self.ev("state.last.N"), tx_n)
        after = self.page.locator(paths).evaluate_all("els=>els.map(el=>el.getAttribute('d'))")
        self.assertEqual(before[0], after[0])
        self.assertNotEqual(before[1], after[1])
        self.change("rxID", 100)
        self.assertEqual(self.ev("state.last.rx.ID"), 100)
        p2 = self.ev("solvePayload(state.last,1,0,0,0)")
        self.assertEqual(p2["rx"]["N"], 16)
        self.assertEqual(p2["rx"]["ID"], 100)
        self.assertEqual(p2["rx"]["OD"], self.ev("state.last.rx.OD"))
        self.assertEqual(p2["N"], tx_n)
        self.assertGreater(p2["rx"]["litzN"], 0)
        self.change("rxShape", "rect")
        self.change("rxLout", 380)
        self.change("rxWout", 240)
        self.pick("sideSel", "rx")
        # 轴截面下方的尺寸文字已按需求移除，改查分侧几何本身
        self.assertEqual(self.ev("state.last.rx.geomLout"), 380)
        self.assertEqual(self.ev("state.last.rx.geomWout"), 240)
        self.assertIn("16 匝", self.summary())
        self.assertIn("热：按 TX", self.summary())
        self.assertEqual(self.ev("build3dPayload(state.last).N"), tx_n)
        p3 = self.ev("build3dPayload(state.last)")
        self.assertEqual(p3["rx"]["shape"], "rect")
        self.assertEqual(p3["rx"]["N"], 16)
        self.assertEqual(p3["rx"]["ID"], 100)
        self.assertEqual(p3["rx"]["tf"], self.ev("state.last.rx.tf"))
        self.assertEqual(p3["rx"]["Dfer"], self.ev("state.last.rx.Dfer"))
        self.assertEqual(p3["rx"]["lead_mm"], self.ev("state.last.rx.leadLen"))
        self.assertIsNone(self.ev("build3dPayload(Object.assign({},state.last,{rxLinked:true})).rx"))
        self.ev("$('rxCopyTx').click()")
        self.assertEqual(self.ev("state.last.rx.N"), tx_n)
        self.assertEqual(self.ev("build3dPayload(state.last).rx.N"), tx_n)

    def test_layer_toggle_rebuilds_cached_3d_geometry(self):
        self.ev("WPTView.setField(false)")
        before = self.page.locator("#c3d").screenshot()
        self.page.locator("#ferOn").evaluate("el=>{el.checked=false;el.dispatchEvent(new Event('change',{bubbles:true}))}")
        after = self.page.locator("#c3d").screenshot()
        self.assertNotEqual(before, after)

    def test_simulation_controls_history_and_project(self):
        self.assertIn("14 匝", self.summary())
        self.pick("regionModeSel", "accurate")
        self.assertIn("精确", self.summary())
        self.assertEqual(self.ev("build3dPayload(state.last).regionMode"), "accurate")
        self.pick("thermalOptSel", "on")
        self.pick("thermalMeshSel", 2)
        self.pick("thermalModelSel", "half")
        self.pick("thermalRadSel", 1)
        self.assertIn("单侧 · 标准网格 · 表面辐射", self.summary())
        self.page.locator("#tbUndo").click()
        self.assertIn("对流+辐射等效", self.summary())
        self.page.locator("#tbRedo").click()
        self.assertIn("表面辐射", self.summary())
        self.change("contactRVal", 0.005, "input")
        self.ev("$('rxSplit').click()")
        self.change("rxN", 15)
        self.ev("async()=>{$('engName').value='LinkQA'; await saveEngineeringFile(false)}")
        self.pick("regionModeSel", "fast")
        self.pick("thermalMeshSel", 3)
        self.pick("thermalModelSel", "full")
        self.pick("thermalRadSel", 0)
        self.change("rxN", 11)
        self.ev("loadProject(activeProject.file)")
        self.assertIn("单侧 · 标准网格 · 表面辐射", self.summary())
        self.assertEqual(self.ev("[regionMode(),readInputs().contactR,state.last.rx.N]"),
                         ["accurate", 0.005, 15])
        self.ev("()=>{let x=readInputs();delete x.rx;delete x.rxEnabled;applyInput(x)}")
        self.assertTrue(self.ev("state.last.rxLinked"))

    def test_old_results_are_only_loaded_with_their_own_parameters(self):
        self.ev("async()=>{$('engName').value='ResultsQA'; await saveParamsOnly()}")
        gap = self.ev("state.last.gap")
        self.ev("()=>{state.fem3d={L:123.45,side:'tx'};update(true)}")
        self.ev("saveResultsOnly()")
        self.ev("loadProject(activeProject.file)")
        self.assertIn("123.45", self.summary())
        self.change("litzD", 0.15, "input")
        self.assertIsNone(self.ev("state.fem3d"))
        self.assertNotIn("123.5", self.page.locator("#rL").text_content())
        self.assertNotIn("123.45", self.summary())
        self.change("gap", gap + 10, "input")
        self.ev("saveParamsOnly()")
        self.ev("loadProject(activeProject.file)")
        self.assertIsNone(self.ev("state.fem3d"))
        self.assertEqual(self.ev("state.last.gap"), gap + 10)
        self.ev("loadRun(projectRuns()[0].id)")
        self.assertEqual(self.ev("[state.last.gap,state.fem3d.L]"), [gap, 123.45])
