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

    def test_subheadings_are_larger_and_mode_labels_have_no_section_refs(self):
        sizes = self.ev("""() => {
            const sub = getComputedStyle(document.querySelector('#calibToolSec .subhd')).fontSize;
            const body = getComputedStyle(document.querySelector('#calBody .calSecBody input') || document.body).fontSize;
            return [parseFloat(sub), parseFloat(body)];
        }""")
        self.assertGreaterEqual(sizes[0], 14)
        self.assertGreater(sizes[0], sizes[1])
        self.assertEqual(
            self.ev("[...document.querySelectorAll('#calInputModeSel button')].map(b=>b.textContent.trim())"),
            ["手动输入", "实测采集"],
        )
        self.assertNotIn("14.3h", self.ev("$('calInputModeSel').textContent"))
        self.assertNotIn("14.4", self.ev("$('calInputModeSel').textContent"))

    def test_install_checkboxes_sit_at_section_header_tail(self):
        info = self.ev("""() => ['calFerOn','calInsOn','calTimOn','calBackOn','calShellOn'].map(id => {
            const e = $(id);
            return {
                id, inSummary: !!e.closest('summary'), inBody: !!e.closest('.calSecBody'),
                label: (e.closest('label') || {}).textContent.trim(),
                marginLeft: getComputedStyle(e.closest('label')).marginLeft,
            };
        })""")
        self.assertTrue(all(x["inSummary"] and not x["inBody"] for x in info))
        self.assertEqual([x["label"] for x in info], ["安装"] * 5)
        self.assertTrue(all(x["marginLeft"] == "auto" for x in info))
        # 打开定标工具与 c. 磁板后点标题栏里的安装勾选框：只切换勾选，不折叠手风琴
        self.page.locator("#calibToolSec > .sech").click()
        self.page.wait_for_timeout(120)
        self.ev("""() => {
            const fold = $('calFormFold'); fold.open = true;
            const c = [...document.querySelectorAll('#calBody details.calSec')][2]; c.open = true;
        }""")
        self.page.wait_for_timeout(80)
        self.page.locator("#calFerOn").click()
        self.ev("""() => {
            const c = [...document.querySelectorAll('#calBody details.calSec')][2];
            return c.open;
        }""")
        self.assertFalse(self.ev("$('calFerOn').checked"))
        self.assertTrue(self.ev("$('calFerOn').closest('details').open"))
        self.assertFalse(self.visible("#calFerBody"))
        self.page.locator("#calFerOn").click()
        self.assertTrue(self.ev("$('calFerOn').checked"))
        self.assertTrue(self.visible("#calFerBody"))

    def test_rx_diff_checkbox_is_at_coil_geometry_header_tail(self):
        info = self.ev("""() => {
            const e = $('calRxDiff');
            const label = e.closest('label');
            const sec = e.closest('details.calSec');
            const body = sec.querySelector('.calSecBody');
            return {
                inSummary: !!e.closest('summary'), inBody: !!e.closest('.calSecBody'),
                title: (sec.querySelector('summary span') || {}).textContent.trim(),
                label: label.textContent.trim(), marginLeft: getComputedStyle(label).marginLeft,
                checked: e.checked, wrapLast: body.lastElementChild && body.lastElementChild.id,
                wrapDisplay: getComputedStyle($('calRxWrap')).display,
            };
        }""")
        self.assertTrue(info["inSummary"])
        self.assertFalse(info["inBody"])
        self.assertEqual(info["title"], "b. 线圈几何")
        self.assertEqual(info["label"], "TX/RX 不同")
        self.assertEqual(info["marginLeft"], "auto")
        self.assertFalse(info["checked"])
        self.assertEqual(info["wrapLast"], "calRxWrap")
        self.assertEqual(info["wrapDisplay"], "none")
        # 打开 b. 线圈几何后勾选：不折叠，末尾出现 RX 几何；取消勾选后隐藏
        self.page.locator("#calibToolSec > .sech").click()
        self.page.wait_for_timeout(120)
        self.ev("""() => {
            $('calFormFold').open = true;
            const secs = [...document.querySelectorAll('#calBody details.calSec')];
            secs.forEach(d => d.open = false);
            secs[1].open = true;
        }""")
        self.page.wait_for_timeout(100)
        self.page.locator("#calRxDiff").click()
        self.assertTrue(self.ev("$('calRxDiff').checked"))
        self.assertTrue(self.ev("$('calRxDiff').closest('details').open"))
        self.assertTrue(self.visible("#calRxWrap"))
        self.assertEqual(self.ev("""() => {
            const secs = [...document.querySelectorAll('#calBody details.calSec')];
            return secs[1].querySelector('.calSecBody').lastElementChild.id;
        }"""), "calRxWrap")
        self.page.locator("#calRxDiff").click()
        self.assertFalse(self.ev("$('calRxDiff').checked"))
        self.assertFalse(self.visible("#calRxWrap"))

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

    def test_manual_measure_shows_countdown_and_locks_other_measure_buttons(self):
        self.click('#calModeSel button[data-v="pair"]')
        self.click('#calInputModeSel button[data-v="measure"]')
        self.page.wait_for_function("!calDevBusy", timeout=8000)
        self.ev("""() => {
            CAL_TEST_SECONDS = 1.2;
            window.__measureCalls = 0;
            calDevMeasure = async () => {
                window.__measureCalls++;
                await new Promise(r => setTimeout(r, 80));
                return {l: 15.4, r: 25.3, fmt: '15.4 µH / 25.3 mΩ'};
            };
        }""")
        self.ev("$('calDevRead').click()")
        active = self.ev("""() => ({
            active: calTestActive,
            disabled: ['calDevRead','calDevRec1','calScanOpen','calScanShort','calDevApply','calDevRefresh','calDevConn','calAutoStart']
                .map(id => $(id).disabled),
            label: $('calTestLabel').textContent,
            count: $('calTestCount').textContent,
            btn: $('calDevRead').textContent,
            hint: $('calTestHint').textContent,
            bar: $('calTestBar').className,
            modeDisabled: [...document.querySelectorAll('#calInputModeSel button,#calModeSel button')].every(b => b.disabled),
        })""")
        self.assertTrue(active["active"])
        self.assertTrue(all(active["disabled"]), active)
        self.assertTrue(active["modeDisabled"])
        self.assertIn("进行中", active["label"])
        self.assertIn("2 s", active["count"])
        self.assertIn("测量中", active["btn"])
        self.assertIn("其他测量按钮已锁定", active["hint"])
        self.assertIn("active", active["bar"])
        self.page.wait_for_timeout(400)
        mid = self.ev("[$('calTestCount').textContent, $('calDevRead').textContent, calTestActive]")
        self.assertEqual(mid[0], "1 s")
        self.assertIn("1s", mid[1])
        self.assertTrue(mid[2])
        self.page.wait_for_function("!calTestActive", timeout=4000)
        done = self.ev("""() => ({
            label: $('calTestLabel').textContent,
            count: $('calTestCount').textContent,
            hint: $('calTestHint').textContent,
            btn: $('calDevRead').textContent,
            readDisabled: $('calDevRead').disabled,
            recDisabled: $('calDevRec1').disabled,
            openDisabled: $('calScanOpen').disabled,
            applyDisabled: $('calDevApply').disabled,
            autoStopDisabled: $('calAutoStop').disabled,
            calls: window.__measureCalls,
        })""")
        self.assertIn("完成", done["label"])
        self.assertIn("用时", done["count"])
        self.assertIn("读数 15.4 µH / 25.3 mΩ", done["hint"])
        self.assertEqual(done["btn"], "立即测量")
        self.assertFalse(done["readDisabled"])
        self.assertFalse(done["recDisabled"])
        self.assertFalse(done["openDisabled"])
        self.assertFalse(done["applyDisabled"])
        self.assertTrue(done["autoStopDisabled"])
        self.assertEqual(done["calls"], 1)

    def test_manual_record_shows_countdown_and_blocks_measure_during_test(self):
        self.click('#calInputModeSel button[data-v="measure"]')
        self.page.wait_for_function("!calDevBusy", timeout=8000)
        self.ev("""() => {
            CAL_TEST_SECONDS = 0.7;
            window.__recordCalls = 0;
            calDevRecordNow = async () => {
                window.__recordCalls++;
                await new Promise(r => setTimeout(r, 40));
                return {ok: true};
            };
        }""")
        self.ev("$('calDevRec1').click()")
        active = self.ev("""() => ({
            active: calTestActive,
            label: $('calTestLabel').textContent,
            count: $('calTestCount').textContent,
            btn: $('calDevRec1').textContent,
            readDisabled: $('calDevRead').disabled,
            applyDisabled: $('calDevApply').disabled,
        })""")
        self.assertTrue(active["active"])
        self.assertIn("立即记录一条进行中", active["label"])
        self.assertRegex(active["count"], r"^[01] s$")
        self.assertIn("记录中", active["btn"])
        self.assertTrue(active["readDisabled"])
        self.assertTrue(active["applyDisabled"])
        # 测试期间点击测量按钮不会触发第二次操作
        self.ev("$('calDevRead').click()")
        self.assertEqual(self.ev("window.__recordCalls"), 1)
        self.page.wait_for_function("!calTestActive", timeout=4000)
        done = self.ev("""() => ({
            label: $('calTestLabel').textContent,
            hint: $('calTestHint').textContent,
            btn: $('calDevRec1').textContent,
            readDisabled: $('calDevRead').disabled,
            calls: window.__recordCalls,
        })""")
        self.assertIn("完成", done["label"])
        self.assertIn("已在记录台记录一条", done["hint"])
        self.assertEqual(done["btn"], "立即记录一条")
        self.assertFalse(done["readDisabled"])
        self.assertEqual(done["calls"], 1)

    def test_scan_buttons_show_countdown_and_compute_row(self):
        self.click('#calModeSel button[data-v="pair"]')
        self.click('#calInputModeSel button[data-v="measure"]')
        self.page.wait_for_function("!calDevBusy", timeout=8000)
        self.ev("""() => {
            CAL_TEST_SECONDS = 0.7;
            calScanGap.value = '20';
            calScanGap.dispatchEvent(new Event('input', {bubbles: true}));
            window.__scanCalls = 0;
            calDevApi = async (path) => {
                if (path !== '/calib/measure') return {ok: true};
                window.__scanCalls++;
                await new Promise(r => setTimeout(r, 30));
                const p = window.__scanCalls === 1 ? '0.0000167' : '0.0000130';
                return {ok: true, state: {latest: {
                    primary_raw: p, p_unit: 'H', primary_fmt: 'mock L', mode_label: 'Ls-Rs',
                    secondary_raw: '0.029', s_unit: 'Ω', secondary_fmt: '29.0 mΩ', status: '+0', time: 't',
                }}};
            };
        }""")
        self.ev("$('calScanOpen').click()")
        active = self.ev("""() => ({
            active: calTestActive, label: $('calTestLabel').textContent,
            btn: $('calScanOpen').textContent, readDisabled: $('calDevRead').disabled,
            shortDisabled: $('calScanShort').disabled,
        })""")
        self.assertTrue(active["active"])
        self.assertIn("开路读数进行中", active["label"])
        self.assertIn("开路中", active["btn"])
        self.assertTrue(active["readDisabled"])
        self.assertTrue(active["shortDisabled"])
        self.page.wait_for_function("!calTestActive", timeout=4000)
        open_done = self.ev("""() => ({
            label: $('calTestLabel').textContent, hint: $('calTestHint').textContent,
            btn: $('calScanOpen').textContent, rows: calDevRows.length,
            openL: calDevRows[0].lo, modeDisabled: [...document.querySelectorAll('#calInputModeSel button')].some(b => b.disabled),
            table: $('calScanTbl').textContent,
        })""")
        self.assertIn("开路读数完成", open_done["label"])
        self.assertIn("高度 20 mm", open_done["hint"])
        self.assertEqual(open_done["btn"], "开路读数")
        self.assertEqual(open_done["rows"], 1)
        self.assertAlmostEqual(open_done["openL"], 16.7, places=3)
        self.assertFalse(open_done["modeDisabled"])
        self.assertIn("16.70", open_done["table"])
        self.ev("$('calScanShort').click()")
        self.page.wait_for_function("calTestActive", timeout=1000)
        self.assertIn("短接中", self.ev("$('calScanShort').textContent"))
        self.page.wait_for_function("!calTestActive", timeout=4000)
        short_done = self.ev("""() => ({
            label: $('calTestLabel').textContent, hint: $('calTestHint').textContent,
            row: calDevRows[0], calls: window.__scanCalls, table: $('calScanTbl').textContent,
        })""")
        self.assertIn("短接读数完成", short_done["label"])
        self.assertIn("已记录短接读数", short_done["hint"])
        self.assertEqual(short_done["calls"], 2)
        self.assertAlmostEqual(short_done["row"]["ls"], 13.0, places=3)
        self.assertGreater(short_done["row"]["k"], 0.4)
        self.assertLess(short_done["row"]["k"], 0.6)
        self.assertIn("0.47", short_done["table"])
        # 导出当前扫描表 CSV
        self.ev("""() => {
            window.__dl = null;
            calDownload = (name, text) => { window.__dl = {name, text}; };
            $('calScanExport').click();
        }""")
        dl = self.ev("window.__dl")
        self.assertTrue(dl["name"].startswith("WPT-定标扫描-"))
        self.assertTrue(dl["name"].endswith(".csv"))
        self.assertIn("高度 mm,开路 L µH,开路 R mΩ,短接 L µH,短接 R mΩ,k,M µH", dl["text"])
        self.assertIn("20,16.7000,29.00,13.0000,29.00,0.4707,7.861", dl["text"])
        self.assertIn("导出 1 行定标扫描数据", self.ev("$('statusMsg').textContent"))

    def test_split_rx_3d_payload_carries_rx_geometry_without_confirm(self):
        res = self.ev("""async () => {
            const origConfirm = window.confirm, origFetch = window.fetch;
            const msgs = [], calls = [];
            window.confirm = (m) => { msgs.push(m); return true; };
            window.fetch = (url, opt) => {
                const u = String(url);
                if (/\\/solve3d$/.test(u)) {
                    calls.push({url: u, body: opt && opt.body});
                    return Promise.resolve(new Response(JSON.stringify({ok: true, id: 'j3d_unit'}), {
                        status: 200, headers: {'Content-Type': 'application/json'}}));
                }
                return new Promise(() => {});
            };
            try {
                if ($('simMaster')) $('simMaster').checked = true;
                if ($('emOpt')) $('emOpt').checked = true;
                const linkedOk = confirmSplitRxSolve({rxLinked: true}, '测试');
                const splitAsk = confirmSplitRxSolve({
                    rxLinked: false,
                    tx: {N: 14, OD: 84, ID: 20},
                    rx: {N: 10, OD: 60, ID: 20},
                }, 'Icepak 热模型');
                const askCount = msgs.length;
                const askMsgs = msgs.slice();
                msgs.length = 0;
                state.last = Object.assign({}, state.last, {
                    shape: 'circ', ferShape: 'round', rxLinked: false,
                    tx: Object.assign({}, state.last.tx || state.last, {N: 14, OD: 84, ID: 20}),
                    rx: Object.assign({}, state.last.rx || state.last, {
                        shape: 'circ', N: 10, OD: 60, ID: 20, nStr: 200, litzD: 0.1,
                        litzTwist: 1.05, litzFill: 0.55, turnIns: 0.2, explicitTurns: false,
                        tf: 2, ta: 1, Dfer: 70, Dalu: 68, tile: 0, gapTile: 0, coilH: 2,
                    }),
                });
                const payload = solvePayload(state.last, 1, 0, 0, 0);
                const p3 = build3dPayload(state.last);
                await startSolve3d();
                const s3d = $('stat3d').textContent;
                const post = calls.find(c => /\\/solve3d$/.test(c.url));
                const postBody = post && post.body ? JSON.parse(post.body) : null;
                clearInterval(job3dTimer); job3dTimer = null; job3d = null;
                state.last = Object.assign({}, state.last, {
                    rx: Object.assign({}, state.last.rx, {shape: 'rect'}),
                });
                const before = calls.length;
                await startSolve3d();
                const s3dRect = $('stat3d').textContent;
                const postedRect = calls.length > before;
                return {linkedOk, splitAsk, askCount, askMsgs, msgs, s3d, payload, p3, postBody,
                        s3dRect, postedRect};
            } finally {
                window.confirm = origConfirm; window.fetch = origFetch;
                clearInterval(job3dTimer); job3dTimer = null;
                job3d = null; state.fem3dInputs = null;
                try { simStop(); } catch (e) {}
                try { setSimLock(false); update3dBtn(); } catch (e) {}
            }
        }""")
        self.assertTrue(res["linkedOk"])
        self.assertTrue(res["splitAsk"])
        self.assertEqual(res["askCount"], 1)
        self.assertIn("只按 TX 几何", res["askMsgs"][0])
        self.assertIn("Icepak 热模型", res["askMsgs"][0])
        # 3D 分侧不再弹确认框，直接提交并携带 RX 几何
        self.assertEqual(res["msgs"], [])
        self.assertNotIn("已取消", res["s3d"])
        self.assertIn("分侧几何", res["s3d"])
        self.assertIsNotNone(res["postBody"])
        self.assertEqual(res["postBody"]["rx"]["shape"], "circ")
        self.assertEqual(res["postBody"]["rx"]["N"], 10)
        self.assertEqual(res["postBody"]["rx"]["OD"], 60)
        # RX 非圆形：前端明确阻止，不提交
        self.assertIn("仅支持圆形", res["s3dRect"])
        self.assertFalse(res["postedRect"])
        rx = res["payload"]["rx"]
        self.assertEqual((rx["N"], rx["OD"], rx["ID"]), (10, 60, 20))
        self.assertEqual((rx["tf"], rx["ta"], rx["Dfer"]), (2, 1, 70))
        self.assertEqual(rx["litzN"], 200)
        self.assertEqual((res["payload"]["N"], res["payload"]["OD"]), (14, 84))
        rx3 = res["p3"]["rx"]
        self.assertEqual((rx3["shape"], rx3["N"], rx3["OD"], rx3["ID"]), ("circ", 10, 60, 20))
        self.assertEqual((rx3["tf"], rx3["ta"], rx3["Dfer"]), (2, 1, 70))
        self.assertEqual(res["p3"]["N"], 14)

    def test_calibration_library_import_merges_and_overwrites(self):
        import json as _json
        before = self.ev("calLibAll().length")
        payload = {
            "schema": "wpt.callib.v1",
            "records": [
                {"id": "imp-1", "name": "导入A", "l": 12.3, "rac": 45.6, "gap": 10, "mode": "pair", "verified": False},
                {"id": "imp-2", "name": "无效记录"},
            ],
        }
        self.page.locator("#calImportFile").set_input_files({
            "name": "calib.json", "mimeType": "application/json",
            "buffer": _json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        })
        self.page.wait_for_function("calLibAll().some(r => r.id === 'imp-1')")
        self.assertEqual(self.ev("calLibAll().length"), before + 1)
        rec = self.ev("calLibAll().find(r => r.id === 'imp-1')")
        self.assertEqual(rec["name"], "导入A")
        self.assertAlmostEqual(rec["l"], 12.3)
        self.assertFalse(rec["verified"])
        status = self.ev("$('statusMsg').textContent")
        self.assertIn("新增 1 条", status)
        self.assertIn("跳过无效 1 条", status)
        self.assertIn("导入A", self.ev("$('calLibList').textContent"))
        self.assertIn("待仿真验证", self.ev("$('calLibList').textContent"))
        # 同 id 再次导入：覆盖更新，不重复增加
        payload["records"][0]["name"] = "导入A改"
        payload["records"][0]["l"] = 13.4
        self.page.locator("#calImportFile").set_input_files({
            "name": "calib2.json", "mimeType": "application/json",
            "buffer": _json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        })
        self.page.wait_for_function("calLibAll().find(r => r.id === 'imp-1').name === '导入A改'")
        after = self.ev("calLibAll().length")
        self.assertEqual(after, before + 1)
        rec = self.ev("calLibAll().find(r => r.id === 'imp-1')")
        self.assertAlmostEqual(rec["l"], 13.4)
        self.assertIn("覆盖 1 条", self.ev("$('statusMsg').textContent"))


if __name__ == "__main__":
    unittest.main()
