# -*- coding: utf-8 -*-
"""WPT Pad 第五阶段 C：样品反写与保存重开全链路回归。

只做隔离静态桥接下的 Playwright 界面回归，不启动 AEDT / 求解服务 / 仪器。
本文件只断言界面与状态层的反写语义，不声明国标合格。
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import os
import sys
import unittest

HERE = Path(__file__).resolve().parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import wpt_launcher

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "playwright not installed")
class WritebackCycleTests(unittest.TestCase):
    """内置组 1->3->2->1 反写、快照保存重开与失效关联的定向回归。"""

    @classmethod
    def setUpClass(cls):
        tmp = cls.enterClassContext(
            TemporaryDirectory(prefix=".wpt_writeback_", dir=str(HERE)))
        cls._old_data_dir = os.environ.get("WPT_DATA_DIR")
        os.environ["WPT_DATA_DIR"] = str(tmp)
        cls.addClassCleanup(cls._restore_data_dir)
        server, thread = wpt_launcher.start_static_bridge(0, Path(tmp))
        cls.addClassCleanup(thread.join, 5)
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        cls.url = f"http://127.0.0.1:{server.server_port}"
        pw = cls.enterClassContext(sync_playwright())
        cls.browser = pw.chromium.launch(headless=True)
        cls.addClassCleanup(cls.browser.close)

    @classmethod
    def _restore_data_dir(cls):
        if cls._old_data_dir is None:
            os.environ.pop("WPT_DATA_DIR", None)
        else:
            os.environ["WPT_DATA_DIR"] = cls._old_data_dir

    def setUp(self):
        self.page = self.browser.new_page(viewport={"width": 1600, "height": 960})
        self.addCleanup(self.page.close)
        self.errors = []
        self.dialogs = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.on("dialog", self._on_dialog)
        self.page.route("**/calib/state", lambda route: route.fulfill(
            json={"connected": True, "freq": 85000, "mode": "LSRS"}))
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

    # -------- helpers --------
    def click(self, selector):
        self.page.locator(selector).dispatch_event("click")

    def apply(self, rid, rev=None):
        """选中记录 -> 点反写 -> 确认 -> 等 sampleRef 落到该记录。

        rev 给出时同时等 sampleRef.revision 达到该值，避免与旧版样本同 id 时
        等待条件立即满足而读到上一版。
        """
        self.page.select_option("#calPick", rid, force=True)
        self.click(f'[data-clapply="{rid}"]')
        self.page.click("#calWriteOk")
        if rev is None:
            self.page.wait_for_function(
                "(id)=>state.sampleRef && state.sampleRef.id===id", arg=rid)
        else:
            self.page.wait_for_function(
                "(a)=>state.sampleRef && state.sampleRef.id===a.id "
                "&& state.sampleRef.revision===a.rev",
                arg={"id": rid, "rev": rev})

    def add_record(self, rid, **fields):
        """基于内置 g3 记录派生一条定标库记录并渲染。"""
        self.ev(
            """(a) => {
                const r = Object.assign({}, CAL_SEEDS.find(x=>x.id==='g3-20261215'),
                    a.fields, {id:a.id, base:false, locked:false});
                calLibSave(calLibAll().concat([r]));
                calLibRender();
            }""",
            {"id": rid, "fields": fields},
        )

    # -------- tests --------
    def test_writeback_round_trip_g1_g3_g2_g1(self):
        # 取消反写：设计不变
        self.ev("() => { $('calL').value='28.9'; state.rxEnabled=true; state.rx={N:8}; update(); }")
        before = self.ev("readInputs()")
        self.page.select_option("#calPick", "g1-20261215", force=True)
        self.click('[data-clapply="g1-20261215"]')
        self.assertTrue(self.ev("$('calWriteDialog').open"))
        self.page.keyboard.press("Escape")
        self.page.wait_for_function("!$('calWriteDialog').open")
        self.assertEqual(before, self.ev("readInputs()"))

        expected = {
            1: ["tx", 107.5, 30, 23, False, False, 1.6],
            3: ["both", 84, 20, 14, True, True, 2.35],
            2: ["tx", 98, 47.5, 15, True, False, 1.7],
        }
        for n in (1, 3, 2, 1):
            rid = f"g{n}-20261215"
            self.apply(rid)
            got = self.ev(
                "()=>{const d=state.last;return [d.side,d.OD,d.ID,d.N,d.ferOn,d.aluOn,d.bundleOD]}")
            self.assertEqual(got, expected[n], rid)
            self.assertEqual(
                self.ev("document.querySelector('#sideSel .on').dataset.v"), expected[n][0])
            self.assertEqual(
                self.ev("[$('rxSplit').checked,state.rx,$('calL').value]"),
                [False, None, "28.9"])
            self.assertEqual(
                self.ev("state.vcRows.filter(x=>x.applicable!==false).map(x=>x.id)"),
                ["A12", "A14", "A15", "S01"])
            if n == 3:
                self.assertEqual(self.ev("[state.last.gap,state.last.tf,state.last.aluMat]"),
                                 [20.5, 2, "fr4"])
            if n == 2:
                self.assertEqual(
                    self.ev("[state.last.tf,state.last.minWindow,state.last.windowAvailable]"),
                    [5, 26.9, 25.25])
                self.assertEqual(
                    self.ev("state.vcRows.find(x=>x.id==='A12').status"), "NOT_VERIFIED")
        # 组3 之后的单侧记录不写气隙；设计侧气隙保持 20.5
        self.assertEqual(self.ev("readInputs().gap"), 20.5)
        self.assertEqual(self.ev("state.last.rxLinked"), True)

    def test_g3_payload_preview_and_right_panel(self):
        self.apply("g3-20261215")
        p = self.ev("solvePayload(state.last,1,1,0,0)")
        self.assertEqual([p["freq"], p["gap"], p["N"], p["OD"], p["ID"]],
                         [85000, 20.5, 14, 84, 20])
        self.assertEqual(p["litzN"], 450)
        self.assertAlmostEqual(p["litzD"], 0.08)
        self.assertAlmostEqual(p["bundleOD"], 2.35)
        self.assertEqual(p["lead_mm"], 300)
        self.assertTrue(p["ferOn"])
        self.assertTrue(p["aluOn"])
        self.assertAlmostEqual(p["turnIns"], 0.1)
        self.assertIsNone(p["rx"])

        p3 = self.ev("build3dPayload(state.last)")
        self.assertEqual([p3["freq"], p3["gap"], p3["N"], p3["OD"], p3["ID"]],
                         [85000, 20.5, 14, 84, 20])
        self.assertAlmostEqual(p3["bundleOD"], 2.35)
        self.assertEqual(p3["lead_mm"], 300)
        self.assertTrue(p3["ferOn"])
        self.assertTrue(p3["aluOn"])
        self.assertAlmostEqual(p3["turnIns"], 0.1)
        self.assertIsNone(p3["rx"])
        self.assertNotIn("litzN", p3)
        self.assertNotIn("litzD", p3)

        self.assertEqual(self.ev("$('calContext').textContent"),
                         "TX + RX 成对 · 85 kHz · 气隙 20.5 mm · 额定对中")
        self.assertEqual(self.ev("$('calNote').textContent"), "待仿真验证")
        self.assertEqual(self.ev("$('calDetails').textContent"),
                         "成品束径 2.35 mm · 单侧 L 15.4505 µH · 线规待核 · 引线定义待核")
        tbl = self.ev("$('calTbl').textContent")
        for s in ("开路 L", "M 参考", "k 参考", "定标值", "解析", "仿真",
                  "16.7107", "27.4", "6.489", "0.3943"):
            self.assertIn(s, tbl)
        self.assertEqual(self.ev("$('resultContext').textContent"),
                         "组3 全装 150W · TX + RX 成对 · 85 kHz · 气隙 20.5 mm · 解析")
        self.assertEqual(self.ev("$('sampleName').textContent"), "样品复现 · 组3 全装 150W")
        wind = self.ev("$('coilWinding').textContent")
        for s in ("14 匝", "85 kHz", "引出线长度", "300 mm", "气隙", "20.5 mm"):
            self.assertIn(s, wind)
        litz = self.ev("$('coilLitz').textContent")
        self.assertIn("450 × 0.08 mm", litz)
        self.assertIn("2.35 mm", litz)
        dims = self.ev("$('dims').textContent")
        for s in ("TX + RX 成对", "Ø84 mm", "Ø20.0 mm", "100 × 100 mm",
                  "121 × 101 mm", "玻纤板 FR4/G10"):
            self.assertIn(s, dims)
        self.assertFalse(self.ev("$('calComparison').hidden"))
        self.assertFalse(self.ev("!!state.sampleRef.verified"))
        self.assertNotIn("verification", self.ev("Object.keys(state.sampleRef)"))
        self.assertEqual(self.ev("calCompare(state.sampleRef)"), "待仿真验证")
        self.assertNotIn("PASS", self.ev("state.vcRows.map(x=>x.status)"))
        self.assertEqual(self.ev("$('vcVerdict').dataset.status"), "NOT_VERIFIED")
        self.assertEqual(
            self.ev("state.vcRows.filter(x=>['A01','A03','A04'].includes(x.id)).map(x=>x.status)"),
            ["NOT_RUN", "NOT_RUN", "NOT_RUN"])
        self.assertEqual(self.ev("state.vcRows.find(x=>x.id==='S01').status"), "NOT_VERIFIED")

    def test_frequency_hz_and_khz_mapping(self):
        self.add_record("c-freq", name="freq", freqHz=82550)
        self.apply("c-freq")
        self.assertEqual(self.ev("state.last.freq"), 82550)
        self.assertEqual(self.ev("$('freq').value"), "82550")
        self.assertTrue(self.ev("[...$('freq').options].some(o=>+o.value===82550)"))
        self.assertIn("82.55 kHz", self.ev("$('coilWinding').textContent"))
        self.assertEqual(self.ev("solvePayload(state.last,1,1,0,0).freq"), 82550)
        self.assertEqual(self.ev("build3dPayload(state.last).freq"), 82550)
        # 回到内置组3，频率回 85000
        self.apply("g3-20261215")
        self.assertEqual(self.ev("state.last.freq"), 85000)
        self.assertEqual(self.ev("$('freq').value"), "85000")

    def test_supply_conditions_not_overwritten_by_test_level(self):
        self.ev("$('pw').value=150;$('vdc').value=24;$('vbat').value=30;"
                "$('modIndex').value=1;$('imaxCoil').value=15;update()")
        self.add_record("c-lvl", name="lvl", levelV=0.1)
        self.apply("c-lvl")
        self.assertEqual(self.ev("state.sampleRef.levelV"), 0.1)
        self.assertIn("0.1 V", self.ev("$('calDetails').textContent"))
        self.assertEqual(
            self.ev("[readInputs().P,readInputs().vdc,readInputs().vbat,"
                    "readInputs().modIndex,readInputs().imaxCoil]"),
            [150, 24, 30, 1, 15])
        self.assertEqual(
            self.ev("[state.last.P,state.last.vdc,state.last.vbat,"
                    "state.last.modIndex,state.last.imaxCoil]"),
            [150, 24, 30, 1, 15])
        self.assertEqual(self.ev("solvePayload(state.last,1,1,0,0).P"), 150)
        self.assertEqual(
            self.ev("(()=>{const r=calLibAll().find(x=>x.id==='c-lvl');"
                    "calLibEdit(r);return calCollect().levelV})()"),
            0.1)

    def test_old_results_cleared_on_writeback(self):
        self.ev("""()=>{
            state.fem={L:1,params:{freq:85000}};
            state.fem3d={L:2,params:{freq:85000}};
            state.audit={x:1};
            state.thermal={T:99};
            state.thermalSrc='x';
            state.thermalJobId='j1';
            state.fem3dInputs={a:1};
            state.view='fem';
        }""")
        self.apply("g1-20261215")
        self.assertEqual(
            self.ev("[state.fem,state.fem3d,state.audit,state.thermal,"
                    "state.thermalSrc,state.thermalJobId,state.fem3dInputs,state.view]"),
            [None, None, None, None, None, None, None, "ana"])

    def test_sample_ref_and_revision_lifecycle(self):
        self.page.select_option("#calPick", "g1-20261215", force=True)
        self.click('[data-clcopy="g1-20261215"]')
        cid = self.ev("$('calPick').value")
        self.assertNotEqual(cid, "g1-20261215")
        self.assertEqual(self.ev("calLibAll().find(x=>x.id===calPick.value).revision"), 1)

        self.apply(cid)
        self.assertEqual(self.ev("state.sampleRef.id"), cid)
        self.assertEqual(self.ev("state.sampleRef.revision"), 1)
        self.assertIn("已反写", self.ev("$('calLibList').textContent"))

        # 编辑副本：版本升到 2，但已反写样本仍是旧版
        self.click("[data-cledit]")
        self.page.wait_for_timeout(300)
        self.ev("$('calL').value='33.1'")
        self.page.click("#calAddBtn")
        self.page.wait_for_function(
            "(id)=>calLibAll().find(x=>x.id===id).revision===2", arg=cid)
        self.assertEqual(self.ev("state.sampleRef.revision"), 1)
        self.assertAlmostEqual(self.ev("state.sampleRef.l"), 31.4565)
        self.assertIn("待反写", self.ev("$('calLibList').textContent"))
        self.assertNotIn("已反写", self.ev("$('calLibList').textContent"))

        # 未反写新版就不能跑同工况仿真
        self.click("[data-clver]")
        self.page.wait_for_timeout(200)
        self.assertEqual(self.dialogs[-1],
                         ("alert", "请先反写这条记录的当前版本，再运行同工况仿真。"))
        self.assertFalse(self.ev("calLibAll().find(x=>x.id===calPick.value).verified"))

        # 重新反写 -> sampleRef 升到 2，和记录同版本
        self.apply(cid, rev=2)
        self.assertEqual(self.ev("state.sampleRef.revision"), 2)
        self.assertTrue(self.ev(
            "calRevision(state.sampleRef)===calRevision(calLibAll().find(x=>x.id===state.sampleRef.id))"))
        self.assertAlmostEqual(self.ev("state.sampleRef.l"), 33.1)
        self.assertIn("已反写", self.ev("$('calLibList').textContent"))

    def test_save_and_reopen_same_snapshot(self):
        self.apply("g3-20261215")
        self.page.click("#secReport .sech")
        self.page.wait_for_timeout(300)
        self.page.fill("#projName", "C回归工程")
        self.page.fill("#engName", "C回归样机")
        self.page.click("#saveBtn")
        self.page.wait_for_function("activeProject && activeProject.file")
        fname = self.ev("activeProject.file")

        snap_data = """JSON.stringify({inp:readInputs(), sr:state.sampleRef,
            rev:calRevision(state.sampleRef),
            ui:['sampleName','coilWinding','coilLitz','dims','resultContext']
                 .map(id=>$(id).textContent)})"""
        snap_full = """JSON.stringify({inp:readInputs(), sr:state.sampleRef,
            rev:calRevision(state.sampleRef),
            ui:['sampleName','coilWinding','coilLitz','dims','calContext',
                 'calDetails','calNote','resultContext']
                 .map(id=>$(id).textContent)})"""
        pre_data = self.ev(snap_data)
        pre_full = self.ev(snap_full)

        self.page.reload()
        self.page.wait_for_function("window.__WPT_READY__", timeout=8000)
        self.page.wait_for_timeout(600)
        self.page.click("#secReport .sech")
        self.page.wait_for_timeout(300)
        self.page.wait_for_function(
            "(f)=>[...document.querySelectorAll('#projList option')].some(o=>o.value===f)",
            arg=fname)
        self.page.select_option("#projList", fname)
        self.page.wait_for_function(
            "state.sampleRef && state.sampleRef.id==='g3-20261215'")
        self.page.wait_for_timeout(300)

        # 8.2 的比较预览按选中记录显示：重开后没有选中项，预览隐藏且不自动选。
        self.assertEqual(self.ev("$('calPick').value"), "")
        self.assertTrue(self.ev("$('calComparison').hidden"))
        self.assertEqual(self.ev(snap_data), pre_data)

        # 重新选中同一记录（不反写）后，完整快照与全部 UI 文案应一致。
        self.page.select_option("#calPick", "g3-20261215", force=True)
        self.page.wait_for_function("$('calContext').textContent.length > 0")
        self.assertEqual(self.ev(snap_full), pre_full)

    def test_set_base_only_does_not_change_design(self):
        self.apply("g1-20261215")
        self.page.select_option("#calPick", "g2-20261215", force=True)
        before = self.ev("JSON.stringify(readInputs())")
        self.click('[data-cluse="g2-20261215"]')
        self.assertEqual(self.ev("calLoad().id"), "g2-20261215")
        self.assertTrue(self.ev("calLoad().locked"))
        self.assertIn("当前基准 · 组2 线圈+磁背板", self.ev("$('calTagNote').textContent"))
        self.assertEqual(before, self.ev("JSON.stringify(readInputs())"))
        self.assertEqual(self.ev("state.sampleRef.id"), "g1-20261215")

        # 再点一次取消基准
        self.click('[data-cluse="g2-20261215"]')
        self.assertFalse(self.ev("calLoad().locked"))
        self.assertIn("未设基准", self.ev("$('calTagNote').textContent"))
        self.assertEqual(before, self.ev("JSON.stringify(readInputs())"))

    def test_multiheight_baseline_selection_does_not_extrapolate_group(self):
        self.ev("()=>{const r=calLibAll().find(x=>x.id==='g3-20261215');calLibEdit(r);}")
        self.assertEqual(self.ev("[calDevRows.length,calDevRowIdx,calScanRef.gap,calInputMode]"),
                         [8, 3, 20.5, "measure"])
        self.ev("document.querySelector('#calScanTbl [data-srow=\"1\"]').click()")
        self.assertEqual(self.ev("[calDevRowIdx,$('calScanGap').value,calScanRef.gap]"),
                         [1, "10", 20.5])
        got = self.ev("(()=>{const o=calCollect();return {gap:o.gap,k:o.k,m:o.m,scanIndex:o.scanIndex}})()")
        self.assertEqual([got["gap"], got["k"], got["m"], got["scanIndex"]], [20.5, 0.3943, 6.489, 3])

        self.ev("calScanTo82()")
        self.assertEqual(self.ev("[calDevRowIdx,calScanRef.gap,$('calK').value]"), [1, 10, "0.6585"])
        got = self.ev("(()=>{const o=calCollect();return {gap:o.gap,k:o.k,m:o.m,scanIndex:o.scanIndex}})()")
        self.assertEqual([got["gap"], got["k"], got["m"], got["scanIndex"]], [10, 0.6585, 12.955, 1])
        self.assertEqual(self.ev("calDevRows.length"), 8)
        self.assertEqual(self.ev("calCollect().scan.length"), 8)
        self.assertEqual(self.ev("[calCollect().scan[0].g,calCollect().scan[7].g]"), [5, 40.5])
        self.assertAlmostEqual(self.ev("calCollect().scan[0].k"), 0.8068, places=4)
        self.assertAlmostEqual(self.ev("calCollect().scan[7].k"), 0.1598, places=4)

    def test_independent_rx_switch_clears_stale_rx(self):
        self.add_record("c-rxdiff", name="RX独立", rxDiff=True,
                        rxOd=60, rxID=20, rxN=10, rxDfer=100)
        self.apply("c-rxdiff")
        self.assertTrue(self.ev("state.rxEnabled"))
        self.assertEqual(self.ev("[state.rx.shape,state.rx.circOD,state.rx.circID,state.rx.N]"),
                         ["circ", 60, 20, 10])
        self.assertAlmostEqual(self.ev("state.rx.bundleInput"), 2.35)
        self.assertTrue(self.ev("$('rxSplit').checked"))
        self.assertEqual(self.ev("readInputs().rx.circOD"), 60)
        self.assertFalse(self.ev("state.last.rxLinked"))
        self.assertEqual(self.ev("[state.last.rx.OD,state.last.rx.ID,state.last.rx.N]"),
                         [60, 20, 10])
        self.assertEqual(self.ev("[solvePayload(state.last,1,1,0,0).rx.OD,"
                                 "solvePayload(state.last,1,1,0,0).rx.ID,"
                                 "solvePayload(state.last,1,1,0,0).rx.N]"), [60, 20, 10])
        self.assertEqual(self.ev("[build3dPayload(state.last).rx.OD,"
                                 "build3dPayload(state.last).rx.ID,"
                                 "build3dPayload(state.last).rx.N]"), [60, 20, 10])
        self.assertEqual(
            self.ev("calGeometryMismatch(calLibAll().find(x=>x.id==='c-rxdiff'),state.last)"), "")

        # 切回单侧组1：独立 RX 必须清空（不能残留上一对象的数据）
        self.apply("g1-20261215")
        self.assertFalse(self.ev("state.rxEnabled"))
        self.assertIsNone(self.ev("state.rx"))
        self.assertIsNone(self.ev("readInputs().rx"))
        self.assertFalse(self.ev("$('rxSplit').checked"))
        self.assertTrue(self.ev("state.last.rxLinked"))
        self.assertIsNone(self.ev("solvePayload(state.last,1,1,0,0).rx"))
        self.assertIsNone(self.ev("build3dPayload(state.last).rx"))

        # 换另一个独立 RX 记录：不残留旧几何
        self.add_record("c-rxdiff2", name="RX独立2", rxDiff=True,
                        rxOd=70, rxID=25, rxN=12, rxDfer=100)
        self.apply("c-rxdiff2")
        self.assertEqual(self.ev("[state.rx.N,state.rx.circOD,state.rx.circID]"), [12, 70, 25])
        self.assertEqual(self.ev("[state.last.rx.N,state.last.rx.OD,state.last.rx.ID]"), [12, 70, 25])
        self.assertEqual(
            self.ev("calGeometryMismatch(calLibAll().find(x=>x.id==='c-rxdiff2'),state.last)"), "")

        # 再切到成对组3：独立 RX 清空
        self.apply("g3-20261215")
        self.assertFalse(self.ev("state.rxEnabled"))
        self.assertIsNone(self.ev("state.rx"))

    def test_g4_and_safety_blocks(self):
        before = self.ev("JSON.stringify(readInputs())")
        self.page.select_option("#calPick", "g4-20261215", force=True)
        self.click('[data-clapply="g4-20261215"]')
        self.assertTrue(self.ev("$('calWriteOk').hidden"))
        self.assertEqual(self.ev("$('calWriteTitle').textContent"), "暂不能反写")
        self.assertEqual(
            self.ev("$('calWriteText').textContent"),
            "请补齐有效内外尺寸、匝数和成对测试高度。仅有电参数或高度时可设为基准对比。")
        self.page.keyboard.press("Escape")
        self.page.wait_for_function("!$('calWriteDialog').open")
        self.assertEqual(before, self.ev("JSON.stringify(readInputs())"))

        self.add_record("c-off", name="off", align="offset")
        self.page.select_option("#calPick", "c-off", force=True)
        self.click('[data-clapply="c-off"]')
        self.assertEqual(self.ev("$('calWriteText').textContent"),
                         "偏移量与倾角尚未定标，不能按对中工况反写。")
        self.page.keyboard.press("Escape")
        self.page.wait_for_function("!$('calWriteDialog').open")
        self.assertEqual(before, self.ev("JSON.stringify(readInputs())"))

        self.add_record("c-rxbad", name="rxbad", rxDiff=True, rxOd=None, rxID=None, rxN=None)
        self.page.select_option("#calPick", "c-rxbad", force=True)
        self.click('[data-clapply="c-rxbad"]')
        self.assertEqual(self.ev("$('calWriteText').textContent"),
                         "独立 RX 需要完整的圆形内外径及匝数。矩形独立 RX 请在设计中设置。")
        self.page.keyboard.press("Escape")
        self.page.wait_for_function("!$('calWriteDialog').open")
        self.assertEqual(before, self.ev("JSON.stringify(readInputs())"))


if __name__ == "__main__":
    unittest.main()
