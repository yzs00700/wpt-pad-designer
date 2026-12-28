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

    def click(self, selector):
        self.page.locator(selector).dispatch_event("click")

    def visible(self, selector):
        return self.ev(
            "(s)=>{const e=document.querySelector(s);if(!e)return null;"
            "const cs=getComputedStyle(e);return cs.display!=='none';}",
            selector,
        )

    def test_writeback_round_trip_preserves_measurements_and_drafts(self):
        self.ev("""() => { $('calL').value='28.9';state.rxEnabled=true;state.rx={N:8}; update(); }""")
        before=self.ev('readInputs()')
        self.page.select_option('#calPick','g1-20261215',force=True)
        self.click('[data-clapply="g1-20261215"]')
        box=self.page.locator('#calWriteDialog').bounding_box()
        self.assertAlmostEqual(box['y']+box['height']/2,480,delta=2)
        self.page.keyboard.press('Escape')
        self.assertEqual(before,self.ev('readInputs()'))
        for n, expected in [(1,['tx',107.5,30,23,False,False,1.6]),(3,['both',84,20,14,True,True,2.35]),
                            (2,['tx',98,47.5,15,True,False,1.7]),(1,['tx',107.5,30,23,False,False,1.6])]:
            self.ev('state.fem3d={L:123}')
            self.page.select_option('#calPick',f'g{n}-20261215',force=True)
            self.click(f'[data-clapply="g{n}-20261215"]')
            self.page.click('#calWriteOk')
            self.page.wait_for_function('!state.fem3d')
            self.assertEqual(self.ev("""()=>{const d=state.last;return [d.side,d.OD,d.ID,d.N,d.ferOn,d.aluOn,d.bundleOD]}"""),expected)
            self.assertEqual(self.ev("document.querySelector('#sideSel .on').dataset.v"),expected[0])
            self.assertEqual(self.ev("[$('rxSplit').checked,state.rx,$('calL').value]"),[False,None,'28.9'])
            self.assertEqual(self.ev("state.vcRows.filter(x=>x.applicable!==false).map(x=>x.id)"),['A12','A14','A15','S01'])
            if n==3:
                self.assertEqual(self.ev('[state.last.gap,state.last.tf,state.last.aluMat]'),[20.5,2,'fr4'])
            if n==2:
                self.assertEqual(self.ev('[state.last.tf,state.last.minWindow,state.last.windowAvailable]'),[5,26.9,25.25])
                self.assertEqual(self.ev("state.vcRows.find(x=>x.id==='A12').status"),'NOT_VERIFIED')
                self.ev("$('turnIns').value=0;update()")
                self.assertEqual(self.ev('state.last.minWindow'),25.5)
                self.click('#endSample')
                self.assertEqual(self.ev("state.vcRows.find(x=>x.id==='A12').status"),'FAIL')
                self.assertNotIn('A01',self.ev("$('vcTbl').textContent"))
        before=self.ev('readInputs()')
        self.page.select_option('#calPick','g4-20261215',force=True)
        self.click('[data-clapply="g4-20261215"]')
        self.assertFalse(self.page.locator('#calWriteOk').is_visible())
        self.page.keyboard.press('Escape')
        self.assertEqual(before,self.ev('readInputs()'))

    def test_wound_width_stays_distinct_from_per_turn_bundle_diameter(self):
        self.ev("""() => {
            const r={...CAL_SEEDS.find(x=>x.id==='g2-20261215'),id:'test-wound-width',base:false,locked:false,
                layerWidth:24.8,bundleD:1.7,turnGap:0.1,strands:450,wireD:0.08,leadLen:80};
            calLibSave([r]);calLibRender();
        }""")
        self.page.select_option('#calPick','test-wound-width',force=True)
        self.click('[data-clapply="test-wound-width"]')
        self.page.click('#calWriteOk')
        self.page.wait_for_function("state.last && state.sampleRef && state.sampleRef.id==='test-wound-width'")
        self.assertAlmostEqual(self.ev('state.last.bundleOD'),1.7,places=6)
        self.assertEqual(self.ev('build3dPayload(state.last).bundleOD'),1.7)
        self.assertEqual(self.ev("state.vcRows.find(x=>x.id==='A12').status"),'PASS')
        self.assertEqual(self.ev("calWireMismatch(state.sampleRef,state.last)"),'')
        self.assertIn('实测 24.80 mm',self.ev("$('vcTbl').textContent"))
        self.assertAlmostEqual(self.ev('state.last.minWindow'),26.9)
        self.ev("$('nt').value=16;update()")
        self.assertEqual(self.ev("state.vcRows.find(x=>x.id==='A12').status"),'NOT_VERIFIED')
        self.ev("applyInput({...readInputs(),N:15,sampleRef:{...state.sampleRef,layerWidth:25.26}})")
        self.assertEqual(self.ev("state.vcRows.find(x=>x.id==='A12').status"),'FAIL')

    def test_legacy_width_is_not_a_layer_measurement(self):
        self.ev("""()=>{
          const r={...CAL_SEEDS[1],id:'old',base:false,locked:false,woundWidth:1.6};
          calLibSave([r]);calLibEdit(r);calApplyToDesign(r);
        }""")
        self.page.click('#calWriteOk')
        self.page.wait_for_function("state.sampleRef?.id==='old'")
        self.assertEqual(self.ev("[state.last.bundleOD,$('calWoundWidth').value,$('calLegacyWidth').hidden]"),[1.7,'',False])
        self.assertEqual(self.ev("state.vcRows.find(x=>x.id==='A12').status"),'NOT_VERIFIED')
        self.ev("$('calWoundWidth').value=24.8;$('calLeadLen').value=0;$('calAddBtn').click()")
        self.assertEqual(self.ev("()=>{const r=calLibAll()[0];return [r.woundWidth,r.layerWidth,r.bundleD,r.leadLen]}"),[1.6,24.8,1.7,0])
        self.ev("$('calNewBtn').click()")
        self.assertEqual(self.ev("[$('calWoundWidth').value,$('calLegacyWidth').hidden]"),['',True])

    def test_3d_lead_and_turns_are_job_evidence_only(self):
        values = self.ev("""()=>{
          applyInput({...readInputs(),side:'both',rxEnabled:false,rx:null});
          const old={side:'both',L:12,M:4,k:0.333,lead_L:0.2,params:{rxSplit:false}};
          render3d(old);
          const cell=name=>[...$('fem3d').rows].find(x=>x.cells[0].textContent.startsWith(name)).cells[1].textContent;
          const missing=[cell('3D 引线修正'),cell('3D 匝数'),reportHTML(state.last,null,old,null).includes('修正口径待核')];
          const split={...old,params:{rxSplit:true,N:8,rx:{N:7}},lead_corr:1.23};
          render3d(split);
          const pair=[cell('3D 引线修正'),cell('3D 匝数'),reportHTML(state.last,null,split,null).includes('TX −1.23 µH / RX —')];
          const rx={...split,side:'rx'};
          return [missing,pair,leadCorrection3d(rx),leadCorrection3d({...rx,lead_corr_rx:0}).text,
             leadCorrection3d({params:{ddq:true},lead_corr_q:0.4}).text];
        }""")
        self.assertEqual(values[0], ['—','— 匝',True])
        self.assertEqual(values[1], ['TX −1.23 µH / RX —','TX 8 / RX 7 匝',True])
        self.assertEqual(values[2], {'text':'RX —','basis':'修正口径待核'})
        self.assertEqual(values[3:], ['RX 0.00 µH','D — / Q −0.40 µH'])

    def test_combined_3d_l_is_not_tx_or_independent_rx(self):
        self.ev("""()=>{
          applyInput({...readInputs(),side:'both',rxEnabled:false,rx:null});
          const f={side:'both',L:14.51,L_raw:16.38,lead_corr:1.87,L2:null,M:6.87,k:0.4732,
                   params:{rxSplit:false,gap:state.last.gap,freq:state.last.freq}};
          render3d(f);
        }""")
        self.assertIn('同规格等效 L',self.ev("$('rLLabel').textContent"))
        self.assertIn('取均值',self.ev("$('rLLabel').title"))
        self.assertIn('16.38',self.ev("$('fem3d').textContent"))
        self.assertNotIn('RX 自感 L2',self.ev("$('fem3d').textContent"))
        html=self.ev("reportHTML(state.last,null,state.fem3d,null)")
        self.assertIn('同规格等效 L',html)
        self.assertTrue('修正前 同规格等效 L' in html and '16.38' in html)
        self.ev("()=>{applyInput({...readInputs(),side:'both',rxEnabled:true,rx:{N:8,autoN:false}});render3d({side:'both',L:15,L2:12,params:{rxSplit:true,rx:{N:8}}})}")
        self.assertEqual(self.ev("$('rLLabel').textContent"),'TX 自感 L1')
        self.assertIn('RX 自感 L2',self.ev("$('fem3d').textContent"))

    def test_calibration_external_evidence_never_confirms_local_point(self):
        for value in (12.3,13.4):
            self.ev("""l=>calLibImportData(JSON.stringify({record:{id:'foreign',base:true,l,verified:true,
                     verification:{caseId:'remote',gap:30}}}))""",value)
            r=self.ev("calLibAll().find(r=>r.id==='foreign')")
            self.assertEqual(r['l'],value)
            self.assertFalse(r['verified'] or r['base'])
            self.assertNotIn('verification',r)
            self.assertEqual(r['externalVerification']['verification']['caseId'],'remote')
            self.assertIn('外部记录 · 待核',self.ev("$('calLibList').textContent"))
            self.assertNotIn('已核对单点',self.ev("$('calLibList').textContent"))

    def test_result_folds_are_independent_and_survive_recalculation(self):
        self.page.click("#expandL1")
        self.assertEqual("8.2", self.page.inner_text("#calLibFold .subno"))
        for selector in ("#calLibFold", "#vcDetail"):
            summary = self.page.locator(selector + " > summary")
            summary.click()
            self.assertTrue(self.ev("s=>document.querySelector(s).open", selector))
            summary.click()
            self.ev("update()")
            self.assertFalse(self.ev("s=>document.querySelector(s).open", selector))
            self.assertTrue(summary.evaluate("""e =>
                getComputedStyle(e, '::before').display === 'none' &&
                getComputedStyle(e, '::after').backgroundImage ===
                getComputedStyle(document.querySelector('.rsech'), '::after').backgroundImage"""))
        self.assertEqual(1,self.page.locator('#sampleFold').count())
        self.assertEqual(0,self.page.locator('.res #sampleFold').count())
        self.ev('openEngNotes()')
        self.page.locator('#engNotesHost #sampleFold > summary').click()
        self.assertTrue(self.page.locator('#sampleNote').is_visible())
        self.assertIn('TH2830',self.page.inner_text('#sampleNote'))
        self.page.click('#engNotesClose')
        self.page.click("#expandAll")
        self.assertTrue(self.ev("$('calLibFold').open && $('vcDetail').open"))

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
        self.assertTrue(self.ev("calPairMode()"))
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
        self.assertEqual(rec["scan"][0]["ls"], 14.1171)
        self.assertIn("固定高度", self.ev("$('calLibList').firstElementChild.textContent"))
        self.assertFalse(self.ev("!!$('calLibList').firstElementChild.querySelector('svg')"))
        self.assertEqual(rec["l"], 15.4505)
        self.assertFalse(rec["verified"])
        self.assertIn("待 2D/3D 仿真验证", self.ev("$('statusMsg').textContent"))
        self.assertIn("待仿真验证", self.ev("$('calLibList').textContent"))

    def test_pair_scan_matches_height_round_trips_and_stays_out_of_single(self):
        self.assertIsNone(self.ev("$('calCapModeSel')"))
        self.click('#calModeSel button[data-v="pair"]')
        self.click('#calInputModeSel button[data-v="measure"]')
        self.page.wait_for_function("!calDevBusy")
        err = self.ev("""async () => {
            let samples=[59.41,68,52.02,48];
            calDevApi=async()=>({latest:{primary_raw:samples.shift(),p_unit:'uH',secondary_raw:0.10167,s_unit:'Ω'}});
            const read=(g,kind)=>{ $('calScanGap').value=g; return calDevScanReadRaw(kind); };
            await read(43,'open');
            let msg='';
            try {await read(25,'short');}catch(e){msg=e.message;}
            await read(25,'open');
            await read(43,'short');
            calScanTo82();
            await read(25,'short');
            return msg;
        }""")
        self.assertIn("25 mm", err)
        self.click("#calAddBtn")
        record = self.ev("calLibAll()[0]")
        self.assertEqual(record["gap"], 43)
        self.assertEqual([(x["g"], x["lo"], x["ls"]) for x in record["scan"]],
                         [(43, 59.41, 52.02), (25, 68, 48)])
        self.assertAlmostEqual(record["scan"][0]["ro"], 101.67)
        self.assertTrue(record['scan'][0]['mDerived'] and record['scan'][0]['kDerived'])
        self.assertIsNone(record['levelV'])
        self.assertIn('M 估算',self.ev("$('calTbl').textContent"))
        self.page.reload()
        self.page.wait_for_function("window.__WPT_READY__")
        self.assertEqual(self.ev("calDevRows.length"), 2)
        self.assertEqual(self.ev("calScanRef.gap"), 43)
        fold = "$('calLibList').firstElementChild.querySelector('details')"
        self.assertFalse(self.ev(fold + ".open"))
        self.ev(fold + ".querySelector('summary').click()")
        self.assertTrue(self.ev(fold + ".open"))
        self.assertEqual(self.ev(fold + ".querySelectorAll('svg').length"), 2)
        self.ev("renderVerdict()")
        self.assertTrue(self.ev(fold + ".open"))
        self.click("#calNewBtn")
        self.assertEqual(self.ev("calDevRows.length"), 0)
        self.click('#calLibList .matItem:first-child [data-clselect]')
        self.click('#calOps [data-cledit]')
        self.assertEqual(self.ev("calCollect().scan"), record["scan"])
        self.click("#calAddBtn")
        self.assertEqual(self.ev("calLibAll()[0].id"), record["id"])
        self.assertEqual(self.ev("calLibAll()[0].scan"), record["scan"])
        self.click("#calLockBtn")
        self.click('#calModeSel button[data-v="single"]')
        self.ev("$('calL').value='56.62'")
        single = self.ev("calCollect()")
        self.assertNotIn("scan", single)
        for key in ("gap", "m", "k"):
            self.assertIsNone(single[key])

    def test_compare_only_uses_same_height_and_matching_fem(self):
        results = self.ev("""() => {
            const r={mode:'pair',freqHz:85000,align:'rated',shape:'circ',strands:450,wireD:0.08,bundleD:2.35,leadLen:0,ferOn:false,od:100,ID:40,n:10,l:30,gap:20,k:0.7,
              scan:[{g:20,lo:60,m:42,k:0.7},{g:43,lo:50,m:10,k:0.2}]};
            const coil={shape:'circ',OD:100,ID:40,N:10,ferOn:false,aluOn:false,insOn:false,timOn:false};
            state.last={...coil,side:'both',freq:85000,gap:43,bundleOD:2.35,nStr:450,litzD:0.08,leadLen:0,copperEqD:Math.sqrt(450)*0.08,rxLinked:true};
            state.fem=null; state.fem3d=null;
            const out=[calCompare(r)];
            const tg={turns:10,mode:'explicit',bundle_d_mm:2.35};
            state.fem={L:50,L2:50,M:10,k:0.2,model_objects:['tx','rx'].flatMap(t=>Array.from({length:10},(_,i)=>t+'_turn_'+String(i+1).padStart(2,'0'))),audit:{case_id:'fixture'},converged:true,turn_geometry:{...tg,rx:tg},
              params:{...coil,freq:85000,gap:43,rxSplit:false,litzN:450,litzD:0.08,bundleD:2.35,ins:0,tim:0}};
            out.push(calCompare(r));
            state.fem.M=13;state.fem.k=0.26;
            out.push(calCompare(r));
            state.fem.k=null;
            out.push(calCompare(r));
            state.fem.params.gap=state.last.gap=35;
            out.push(calCompare(r));
            state.last.N=12;
            out.push(calCompare(r));
            state.last.N=10;state.last.gap=43;state.fem=null;
            state.fem3d={side:'both',model_objects:[{name:'tx_spiral'},{name:'rx_spiral'}],L:50,M:10,k:0.2,params:{...coil,freq:85000,gap:43,rxSplit:false,
              lead_mm:0,lead_requested_mm:0,wireD:state.last.copperEqD}};
            const check={};out.push(calCompare(r,check),check.status);
            r.scan[1].freqHz=80000;out.push(calCompare(r));
            return out;
        }""")
        for value, expected in zip(results, ["待仿真验证", "43 mm 初筛通过", "超差", "待补", "无对应高度", "几何不一致", "未单列 TX", "NOT_VERIFIED", "测点频率不一致"]):
            self.assertIn(expected, value)

    def test_stage3_solver_evidence_cannot_be_filled_from_design(self):
        rows=self.ev("""()=>{
            const r={mode:'single',shape:'circ',side:'tx',od:110,ID:60,n:10,ferOn:false,aluOn:false,
              l:50,freqHz:85000,bundleD:1.6,strands:225,wireD:0.08,leadLen:80};
            const params={shape:'circ',side:'tx',OD:110,ID:60,N:10,freq:85000,wireD:1.2,lead_mm:80,lead_requested_mm:80,
              ferOn:false,aluOn:false,insOn:false,timOn:false};
            state.last={...params,bundleOD:1.6,nStr:225,litzD:0.08,leadLen:80,copperEqD:1.2,rxLinked:true};
            state.fem3dInputs={...state.last};state.fem=null;
            return [{},{OD:null},{shape:undefined},{ID:undefined},{N:null},{freq:null},{wireD:1.18},
              {lead_mm:95},{lead_mm:null},{lead_requested_mm:null},{ferOn:undefined},{aluOn:true},{insOn:true},
              {timOn:undefined},{side:null}].map(delta=>{
                state.fem3d={L:50,solve_quality:{converged:true},audit:{project_saved:true},
                  model_objects:[{name:'tx_spiral'}],params:{...params,...delta}};
                const check={};const msg=calCompare(r,check);return [check.status,msg];
            });
        }""")
        self.assertEqual(rows[0][0],'PASS',rows[0])
        for status,msg in rows[1:]:
            self.assertNotEqual(status,'PASS',msg)
            self.assertNotIn('初筛通过',msg)

    def test_stage3_split_rx_requires_actual_coil_and_matrix(self):
        rows=self.ev("""()=>{
            const r={mode:'pair',align:'rated',gap:30,shape:'circ',od:110,ID:60,n:10,ferOn:false,aluOn:false,
              rxDiff:true,rxOd:90,rxID:50,rxN:8,lo:50,k:0.4,m:12,freqHz:85000,bundleD:1.6,strands:225,wireD:0.08,leadLen:80};
            const tx={shape:'circ',OD:110,ID:60,N:10,wireD:1.2,lead_mm:80,lead_requested_mm:80,
              ferOn:false,aluOn:false,insOn:false,timOn:false};
            const rx={...tx,OD:90,ID:50,N:8};
            const wire={bundleOD:1.6,nStr:225,litzD:0.08,leadLen:80,copperEqD:1.2};
            state.last={...tx,...wire,side:'both',gap:30,freq:85000,rxLinked:false,rx:{...rx,...wire}};state.fem=null;
            const params={...tx,side:'both',gap:30,freq:85000,rxSplit:true,rx};
            const objs=[{name:'tx_spiral'},{name:'rx_spiral'}];
            return [{},{model_objects:objs.slice(0,1)},{model_objects:[...objs,{name:'alu_rx'}]},
                {params:{...params,rx:{...rx,ID:null}}},{params:{...params,rx:{...rx,wireD:1}}},
                {params:{...params,rx:{...rx,lead_mm:90}}},{L2:null},{k:0.41},{k:1.1},{M:'12'},{converged:null}].map(delta=>{
                state.fem3d={L:50,L2:18,M:12,k:0.4,converged:true,model_objects:objs,params,...delta};
                const check={};const msg=calCompare(r,check);return [check.status,msg];
            });
        }""")
        self.assertEqual(rows[0][0],'PASS',rows[0])
        for status,msg in rows[1:]:
            self.assertNotEqual(status,'PASS',msg)
            self.assertNotIn('初筛通过',msg)

    def test_verdict_prescreen_does_not_change_acceptance(self):
        result = self.ev("""() => {
            const before=$('vcPill').dataset.status;
            const rows=JSON.stringify(state.vcRows);
            state.last.checks=[{n:'预筛示例',v:'1',lim:'0',ok:false},{n:'温升',v:'2',lim:'仅参考',ok:null}];
            renderVerdict();
            return [document.querySelectorAll('#vcDetail table').length,
                    $('vcTbl').textContent, before===$('vcPill').dataset.status,
                    rows===JSON.stringify(state.vcRows)];
        }""")
        self.assertEqual(result[0], 1)
        self.assertIn("P01预筛示例", result[1])
        self.assertIn("P02温升", result[1])
        self.assertEqual(result[2:], [True, True])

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
            calDevApi = async (path, method) => {
                if(path!=='/calib/record_now'||method!=='POST') throw Error(path);
                window.__recordCalls++;
                await new Promise(r => setTimeout(r, 40));
                return {ok: true, state:{freq:85000, latest:{
                    primary:'+3.16760E-05', primary_fmt:'31.676 µH', p_unit:'H', p_label:'Ls',
                    secondary:'+7.44515E-02', secondary_fmt:'74.452 mΩ', s_unit:'Ω', s_label:'Rs',
                    status:'+0', time:'09:00:19', mode_label:'Ls-Rs', freq_fmt:'85 kHz'
                }}};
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
        self.ev("$('calDevRec1').click()")
        self.assertTrue(self.ev("$('calDevLast').disabled"))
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
        self.assertIn("已导入 14.3", done["hint"])
        self.assertEqual(self.ev("[$('calCapMain').textContent,$('calCapSec').textContent]"),
                         ["31.676 µH", "74.452 mΩ"])
        self.assertIn("09:00:19", self.ev("$('calCapMeta').textContent"))
        self.assertEqual(self.ev("[+$('calL').value,+$('calRac').value]"), [31.676, 74.452])
        self.assertEqual(done["btn"], "立即记录一条")
        self.assertFalse(done["readDisabled"])
        self.assertEqual(done["calls"], 1)

    def test_record_ack_without_reading_and_read_only_recovery(self):
        self.click('#calInputModeSel button[data-v="measure"]')
        self.ev("""() => {
            CAL_TEST_SECONDS=0.2;
            window.calls=[];
            calDevApi=async (path,method='GET')=>{
                calls.push(method+' '+path);
                if(method==='POST') return {ok:true};
                return {ok:true,rows:[{func:'Ls-Rs',freq:'85 kHz',volt:'125 mV',time:'09:02:05',
                    primary:'31.677 µH',primary_raw:'+3.16765E-05',secondary:'74.199 mΩ',
                    secondary_raw:'+7.41988E-02',status:'+0'}]};
            };
            $('calCapMain').textContent='old';
            $('calDevRec1').click();
        }""")
        self.page.wait_for_function("!calTestActive")
        self.assertIn("读取最近一条", self.ev("$('calTestHint').textContent"))
        self.assertEqual(self.ev("$('calCapMain').textContent"), "—")
        self.click('#calDevLast')
        self.page.wait_for_function("!calTestActive")
        self.assertEqual(self.ev("window.calls"), ["POST /calib/record_now", "GET /calib/records?limit=1"])
        self.assertEqual(self.ev("[+$('calL').value,+$('calRac').value]"), [31.6765, 74.199])
        self.assertEqual(self.ev("calCollect().levelV"), 0.125)
        self.assertIn("09:02:05", self.ev("$('calCapMeta').textContent"))
        self.assertIn("未新增记录", self.ev("$('calTestHint').textContent"))
        self.ev("window.originalSave=calLibSave; calLibSave=()=>false; $('calAddBtn').click()")
        self.assertEqual(self.ev("$('calCapMain').textContent"), "31.677 µH")
        self.ev("calLibSave=originalSave; $('calAddBtn').click()")
        self.assertEqual(self.ev("[$('calCapMain').textContent,$('calCapSec').textContent,calLibAll()[0].l]"),
                         ["—", "—", 31.6765])

    def test_record_preview_respects_auto_import_and_status(self):
        self.click('#calInputModeSel button[data-v="measure"]')
        result = self.ev("""async () => {
            CAL_TEST_SECONDS=0.2;
            $('calL').value='12';
            $('calRac').value='45';
            let status='+0';
            calDevApi=async()=>({ok:true,latest:{status,primary:'0.000031',primary_fmt:'31 µH',
              secondary:'0.05',secondary_fmt:'50 mΩ',p_label:'Ls',s_label:'Rs',p_unit:'H',s_unit:'Ω'}});
            $('calDevLink82').checked=false;
            await calManualRecord();
            const preview=[$('calCapMain').textContent,$('calL').value];
            $('calDevLink82').checked=true;
            status='+1';
            await calManualRecord();
            return [...preview,$('calL').value,$('calRac').value,$('calTestHint').textContent];
        }""")
        self.assertEqual(result[:4], ["31 µH", "12", "12", "45"])
        self.assertIn("状态异常", result[4])

    def test_clear_display_delete_and_reset_are_local(self):
        self.click('#calInputModeSel button[data-v="measure"]')
        self.ev("""() => {
            calSetPairMode(true);
            calDevRows=[{gap:20,lo:32,ls:30,k:0.25,m:8},{gap:43,lo:31}];
            calDevRowIdx=0;
            calScanTo82();
            $('calOD').value='150';
            window.saved=JSON.stringify(calLibAll());
            window.requests=[];
            calDevApi=async path=>requests.push(path);
            calDevCapShow({primary_fmt:'31.676 µH', secondary_fmt:'74.514 mΩ',time:'09:02:00'});
            calTestBarSet('done','记录完成','3 s','已记录',100);
        }""")
        self.click('#calClearScreen')
        self.assertEqual(self.ev("""[$('calCapMain').textContent,$('calCapSec').textContent,
            $('calTestLabel').textContent,$('calTestFill').style.width,calDevRows.length,
            calScanRef.gap,+$('calM').value]"""), ['—', '—', '测试就绪', '0%', 2, 20, 8])
        self.ev("calDevCapShow({primary_fmt:'30 µH'}); $('calScanDel').click()")
        self.assertEqual(self.ev("[calDevRows.length,calScanRef,$('calM').value,$('calCapMain').textContent]"),
                         [1, None, '', '—'])
        self.click('#calClearGroup')
        self.assertEqual(self.ev("""[calDevRows.length,calDevRowIdx,$('calScanGap').value,
            $('calGap').value,$('calOD').value,JSON.stringify(calLibAll())===saved,requests]"""),
                         [0, -1, '', '', '150', True, []])

    def test_clear_during_auto_read_ignores_late_response(self):
        self.click('#calInputModeSel button[data-v="measure"]')
        self.ev("""async () => {
            $('calL').value='12';
            calAutoSet(true);
            let reply;
            calDevApi=()=>new Promise(r=>reply=r);
            const pending=calDevReadOnce();
            $('calClearScreen').click();
            reply({latest:{primary:'0.000031',primary_fmt:'31 µH',p_unit:'H',p_label:'Ls',
                           secondary:'0.05',s_unit:'Ω',s_label:'Rs'}});
            await pending;
        }""")
        self.assertEqual(self.ev("[calDevTimer,$('calL').value,$('calCapMain').textContent,$('calCapMeta').textContent]"),
                         [None, '12', '—', '尚未读数'])
        self.click('#calClearGroup')
        self.assertEqual(self.ev("$('calL').value"), '')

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
        self.assertEqual(self.ev("$('calCapMain').textContent"), "mock L")
        self.ev("$('calScanShort').click()")
        self.page.wait_for_function("calTestActive", timeout=1000)
        self.assertIn("短接中", self.ev("$('calScanShort').textContent"))
        self.page.wait_for_function("!calTestActive", timeout=4000)
        short_done = self.ev("""() => ({
            label: $('calTestLabel').textContent, hint: $('calTestHint').textContent,
            row: calDevRows[0], calls: window.__scanCalls, table: $('calScanTbl').textContent,
        })""")
        self.assertIn("短接读数完成", short_done["label"])
        self.assertEqual(self.ev("[$('calCapMain').textContent,$('calCapSec').textContent]"), ["—", "—"])
        self.assertIn("已写入扫描表", self.ev("$('calCapMeta').textContent"))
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
        self.assertIn("频率 Hz,测试电平 V,k 来源,M 来源", dl["text"])
        self.assertIn("开短路推算,同规格估算", dl["text"])
        self.ev("$('calRxDiff').checked=true;calScanExportCsv()")
        self.assertNotIn("7.861",self.ev("window.__dl.text"))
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
                    rx: Object.assign({}, state.last.rx, {shape: 'rect',geomLout:180,geomWout:140,geomLin:110,geomWin:70}),
                });
                const before = calls.length;
                await startSolve3d();
                const s3dRect = $('stat3d').textContent;
                const postedRect = calls.length > before && JSON.parse(calls[before].body).rx;
                return {msgs, s3d, payload, p3, postBody,
                        s3dRect, postedRect};
            } finally {
                window.confirm = origConfirm; window.fetch = origFetch;
                clearInterval(job3dTimer); job3dTimer = null;
                job3d = null; state.fem3dInputs = null;
                try { simStop(); } catch (e) {}
                try { setSimLock(false); update3dBtn(); } catch (e) {}
            }
        }""")
        # 3D 分侧不再弹确认框，直接提交并携带 RX 几何
        self.assertEqual(res["msgs"], [])
        self.assertNotIn("已取消", res["s3d"])
        self.assertIn("分侧几何", res["s3d"])
        self.assertIsNotNone(res["postBody"])
        self.assertEqual(res["postBody"]["rx"]["shape"], "circ")
        self.assertEqual(res["postBody"]["rx"]["N"], 10)
        self.assertEqual(res["postBody"]["rx"]["OD"], 60)
        self.assertEqual(res["postedRect"]["shape"], "rect")
        self.assertEqual([res["postedRect"][k] for k in ("geomLout","geomWout","geomLin","geomWin")],
                         [180,140,110,70])
        rx = res["payload"]["rx"]
        self.assertEqual((rx["N"], rx["OD"], rx["ID"]), (10, 60, 20))
        self.assertEqual((rx["tf"], rx["ta"], rx["Dfer"]), (2, 1, 70))
        self.assertEqual(rx["litzN"], 200)
        self.assertEqual((res["payload"]["N"], res["payload"]["OD"]), (14, 84))
        rx3 = res["p3"]["rx"]
        self.assertEqual((rx3["shape"], rx3["N"], rx3["OD"], rx3["ID"]), ("circ", 10, 60, 20))
        self.assertEqual((rx3["tf"], rx3["ta"], rx3["Dfer"]), (2, 1, 70))
        self.assertEqual(res["p3"]["N"], 14)

    def test_selection_drives_toolbar_and_preview_independently_from_applied_sample(self):
        self.page.click('#expandAll')
        self.assertTrue(self.ev("$('calOps').hidden && $('calComparison').hidden"))
        self.page.select_option('#calPick','g1-20261215')
        self.assertTrue(self.page.is_checked('[data-clselect="g1-20261215"]'))
        self.assertEqual(self.ev("[...$('calOps').children].map(b=>b.textContent)"),['反写设计','设为基准','复制记录','导出选中'])
        self.assertEqual(self.page.locator('#calLibList button').count(),0)
        self.page.click('[data-clapply]')
        self.page.click('#calWriteOk')
        self.page.wait_for_function("state.sampleRef?.id==='g1-20261215'")
        self.assertIn('35.1232',self.ev("$('calTbl').textContent"))
        self.assertIn('线规待核',self.ev("$('calNote').textContent"))
        self.ev("state.fem3d={side:'tx',L:31.45,converged:true,params:{freq:85000}};update(true)")
        self.assertNotEqual('PASS',self.ev("state.vcRows.find(x=>x.id==='S01').status"))
        self.assertIn('仿真列暂不对照',self.ev("$('calNote').textContent"))
        self.ev('update()')
        self.page.locator('[data-clselect="g2-20261215"]').check()
        self.assertEqual(self.ev("$('calPick').value"),'g2-20261215')
        self.assertIn('31.027',self.ev("$('calTbl').textContent"))
        self.assertNotIn('35.1232',self.ev("$('calTbl').textContent"))
        self.assertIn('不一致',self.ev("$('calNote').textContent"))
        self.page.click('[data-cluse]')
        self.page.locator('[data-clselect="g2-20261215"]').uncheck()
        self.ev('renderVerdict()')
        self.assertEqual(self.ev("[$('calPick').value,$('calOps').hidden,$('calComparison').hidden,$('calTbl').textContent,calLoad().id,state.sampleRef.id]"),['',True,True,'','g2-20261215','g1-20261215'])
        self.page.select_option('#calPick','g3-20261215')
        self.page.click('[data-clcopy]')
        self.assertEqual(self.ev("$('calOps').children.length"),8)
        self.assertTrue(self.ev("[...$('calManage').querySelectorAll('button')].every(b=>b.textContent.length===4)"))
        self.page.click('[data-cldel]')
        self.assertTrue(self.ev("$('calOps').hidden && $('calComparison').hidden && !$('calPick').value"))
        self.page.reload()
        self.page.wait_for_function('window.__WPT_READY__')
        self.assertTrue(self.ev("$('calComparison').hidden && !document.querySelector('[data-clselect]:checked')"))

    def test_selected_actions_protect_records_and_keep_measurement_draft(self):
        self.page.click('#expandAll')
        first='[data-clselect="g1-20261215"]'
        third='[data-clselect="g3-20261215"]'
        self.assertFalse(self.page.locator('[data-clapply="g1-20261215"]').is_visible())
        self.page.locator(first).check()
        self.page.locator(third).check()
        self.assertFalse(self.page.locator(first).is_checked())
        self.ev("$('calL').value='28.9'")
        self.page.click('[data-cluse="g3-20261215"]')
        self.assertEqual('28.9', self.ev("$('calL').value"))
        self.assertIn('16.7107',self.ev("$('calTbl').textContent"))
        self.assertNotIn('DCR',self.ev("$('calTbl').textContent"))
        self.assertNotIn('15.4505',self.ev("$('calTbl').textContent"))
        self.page.click('[data-clcopy="g3-20261215"]')
        self.page.click('[data-cllock]')
        self.assertTrue(self.ev("calLibAll()[0].locked"))
        self.assertTrue(self.ev("document.querySelector('[data-cledit]').disabled"))
        self.assertTrue(self.ev("""()=>{const r=calLibAll()[0];try{calLibImportData(JSON.stringify([{...r,l:1}]))}catch(e){}return calLibAll()[0].l===r.l;}"""))
        self.assertEqual('g3-20261215',self.ev('calLoad().id'))

    def test_manual_record_writeback_result_and_invalidation(self):
        self.ev("""()=>{for(const [id,v] of Object.entries({calOD:107.5,calID:30,calN:23,calL:31.4565,calRac:89.01,calStrands:300,calWireD:0.08,calBundleD:1.6,calLeadLen:80,calFreqKHz:82.55,calLevelV:0.12,calInsSize:'107.5',calTimSize:'96×90',calShellSize:'125×112',calBackSize:'121×101'}))$(id).value=v;
        for(const k of ['Fer','Ins','Tim','Back','Shell']) $('cal'+k+'On').checked=false;}""")
        self.click('#calAddBtn')
        r=self.ev('calLibAll()[0]')
        self.assertEqual([82550,0.12,'107.5','96×90','125×112'],[r[k] for k in ['freqHz','levelV','insSize','timSize','shellSize']])
        self.assertFalse(self.ev('!!calLoad().locked'))
        self.click('#calOps [data-clapply]')
        self.page.click('#calWriteOk')
        self.page.wait_for_function('state.last.freq===82550')
        self.assertIn('82.55 kHz',self.ev("$('coilWinding').textContent"))
        self.assertIn('单侧 TX',self.ev("$('resultContext').textContent"))
        self.assertNotIn('系统效率',self.ev("$('loss').textContent"))
        self.assertNotIn('标称效率',self.ev("$('topoTbl').textContent"))
        self.ev("""()=>{state.fem3d={L:31.5,side:'tx',converged:true,params:{freq:82550,N:23,OD:107.5,ID:30}};update(true)}""")
        self.assertIn('线规待核',self.ev('calCompare({...state.sampleRef,strands:null,wireD:null,bundleD:null})'))
        self.assertIn('引线定义待核',self.ev('calCompare({...state.sampleRef,leadLen:null})'))
        self.ev('delete state.fem3d.params.freq')
        self.click('[data-clver]')
        self.assertFalse(self.ev('calLibAll()[0].verified'))
        self.assertIn('频率待核', self.ev('calCompare(calLibAll()[0])'))
        self.ev('state.fem3dInputs={freq:82550,side:"tx"}')
        self.click('[data-clver]')
        self.assertFalse(self.ev('calLibAll()[0].verified'))
        self.ev("state.fem3d.model_objects=[{name:'tx_spiral'}];Object.assign(state.fem3d.params,{shape:'circ',wireD:Math.sqrt(300)*0.08,lead_mm:80,lead_requested_mm:80,ferOn:false,aluOn:false,insOn:false,timOn:false})")
        self.click('[data-clver]')
        self.assertFalse(self.ev('calLibAll()[0].verified'), "设计快照的频率不能补齐求解器证据")
        self.ev("state.fem3d.params.freq=82550")
        self.click('[data-clver]')
        self.assertTrue(self.ev('calLibAll()[0].verified'))
        self.click('[data-cledit]')
        self.assertEqual('96×90',self.ev("$('calTimSize').value"))
        self.ev("$('calL').value='32'")
        self.click('#calAddBtn')
        self.assertFalse(self.ev('calLibAll()[0].verified'))
        self.assertNotIn('verification',self.ev('calLibAll()[0]'))
        self.click('[data-clver]')
        self.assertFalse(self.ev('calLibAll()[0].verified'))
        self.ev("$('nt').value='21';update()")
        self.assertNotIn('3D',self.ev("$('resultContext').textContent"))

    def test_right_outputs_follow_rx_and_never_fill_missing_maxwell_values(self):
        self.ev("""()=>{const o=readInputs();applyInput({...o,side:'rx',rxEnabled:true,rx:{shape:'circ',circLock:true,circOD:180,circID:70,N:8,autoN:false,autoInnerC:false,ferOn:false}})}""")
        self.assertIn('8 匝',self.ev("$('coilWinding').textContent"))
        self.assertIn('Ø180 mm',self.ev("$('dims').textContent"))
        self.assertIn('单侧 RX',self.ev("$('resultContext').textContent"))
        self.ev("""()=>{applyInput({...readInputs(),side:'both'});state.fem3d={L:14.556,side:'both'};update(true)}""")
        self.assertEqual(['—','—'],self.ev("[$('rM').textContent,$('rk').textContent]"))
        self.ev('state.fem3d.params={gap:99};update(true)')
        self.assertEqual('—',self.ev("$('rL').textContent"))
        self.assertIn('气隙不一致',self.ev("$('resultContext').textContent"))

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
