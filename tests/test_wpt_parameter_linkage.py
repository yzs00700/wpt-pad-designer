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

    def test_thermal_side_evidence_matches_report(self):
        full, half, missing = self.ev("""()=>{
          applyInput({...readInputs(),side:'both'});
          const show=r=>{
            renderThermal({...r,plausible:true,hottest_C:44,ambient_C:25,effective_htc_W_m2K:10},'2D');
            return [$('thermalTbl').textContent, reportHTML(state.last,null,null,null)];
          };
          return [show({full_model:true,losses_W:{coil_tx:2,coil_rx:4,ferrite:99,ferrite_tx:1,
                       aluminum_tx:0,aluminum_rx:3},loss_src:{fer:'TX 铁损',alu:'TX 铝损'}}),
                  show({model_side:'rx',losses_W:{ferrite:5,aluminum:0},loss_src:{fer:'RX 解析'}}),
                  show({full_model:true})];
        }""")
        for text in full:
            self.assertIn('TX 1.00 W（TX 铁损） / RX —', text)
            self.assertIn('TX 0.00 W（TX 铝损） / RX 3.00 W（来源待核）', text)
            self.assertNotIn('99.00 W', text)
        for text in half:
            self.assertIn('5.00 W（RX 解析）', text)
        for text in missing:
            self.assertIn('TX — / RX —', text)

    def test_stage2_network_power_balance_and_distinct_rx(self):
        rows=self.ev("""()=>['ss','slcc','lcc'].map(t=>{
            const w=2*Math.PI*85000, l1=45e-6, l2=28e-6, m=9e-6, r1=0.18, r2=0.09, rl=2;
            const c=topoDesign(t,l1,w,l2), r=topoSim(t,l1,m,w,c,rl,r1,32,l2,r2);
            const d=computePair({...readInputs(),side:'both',topo:t,rxEnabled:true,rx:{N:9,autoN:false,
              circLock:true,circOD:175,circID:80,autoInnerC:false,litzN:280,litzD:0.08}});
            return [r.Pin,r.P+r.iTx**2*r1+r.iRx**2*r2,r.P,r.iLoad**2*rl,
                d.workPoint.P,d.P,d.systemJ,Math.max(d.workPoint.iTx/d.Acu,d.workPoint.iRx/d.rx.Acu)*d.I_MARGIN,
                d.topoC.C2,1/((2*Math.PI*d.freq)**2*d.rx.L*1e-6*(t==='ss'?1:0.4)),
                d.Ploss,d.Pcu+d.rx.Pcu+d.Peddy+d.rx.Peddy+d.Pcore+d.rx.Pcore];
        })""")
        for row in rows:
            for a,b in zip(row[::2],row[1::2]):
                self.assertIsNotNone(a)
                self.assertAlmostEqual(a,b,delta=max(1e-14,abs(b)*1e-8))

    def test_stage2_window_units_and_split_bundle(self):
        results=self.ev("""()=>['circ','sq','rect'].map(shape=>{
            const d=computePair({...readInputs(),shape,circLock:true,circOD:180,rectLout:180,rectWout:150,
              autoInner:true,autoInnerC:true,autoN:false,N:10,lockGeom:false,litzN:100,litzD:0.08,
              bundleInput:2,turnIns:0.1,rxEnabled:true,rx:{shape:'circ',circOD:144,N:6,bundleInput:1.5,turnIns:0}});
            const q=solvePayload(d,1,0,0,0);
            return [d.geomLout-d.geomLin,d.geomWout-d.geomWin,d.minWindow,d.litzFit,q.bundleOD,q.rx.bundleOD,q.rx.turnIns];
        })""")
        for x,y,window,fit,*wire in results:
            self.assertAlmostEqual(window,20.9)
            self.assertAlmostEqual(x,41.8)
            self.assertAlmostEqual(y,41.8)
            self.assertTrue(fit)
            self.assertEqual(wire,[2,1.5,0])

    def test_stage2_heat_excludes_calibration_and_uses_per_side_core_loss(self):
        results=self.ev("""()=>[false,null,true].map(valid=>{
            const d={Pcu:4,Peddy:3,Pcore:2,rxLinked:false,rx:{Pcu:5,Peddy:7,Pcore:11}};
            const loss=WPTThermalPayload.losses(d,{fem3d:{alu_loss:0.02},fem:{loss_operating_valid:valid,excitation:{basis:'rms_to_peak_v1',I_tx_rms:2,I_rx_rms:1,I_tx_peak:2*Math.SQRT2,I_rx_peak:Math.SQRT2,phase_tx_deg:0,phase_rx_deg:-90},
              stranded_loss_tx:9,stranded_loss_rx:0,alu_loss_total:32,core_loss_total_range_W:[12,14]}});
            return [loss.coil,loss.coilRx,loss.alu,loss.aluRx,loss.fer,loss.ferRx];
        })""")
        self.assertEqual(results,[[4,5,3,7,2,11],[4,5,3,7,2,11],[9,0,3,7,2,11]])

    def test_stage2_incomplete_evidence_never_passes(self):
        result=self.ev("""()=>{
            state.fem3d=null;state.fem={k:1.1,solve_quality:{converged:'false'},stranded_loss_tx:10,
                stranded_loss_rx:0,alu_loss_total:0.001,loss_operating_valid:false};
            state.thermal={coil_max_C:'',aluminum_max_C:null,ferrite_max_C:null};
            renderVerdict();return Object.fromEntries(state.vcRows.map(x=>[x.id,x.status]));
        }""")
        for key in ('A01','A04','A07','A09','A14'):
            self.assertNotEqual(result[key],'PASS',key)

    def test_stage3_loaded_field_not_multiplied_and_matrix_not_accepted(self):
        result=self.ev("""()=>{
            const d=state.last;
            Object.assign(d,{side:'both',topo:'ss',rxLinked:true,shape:'circ',OD:150,ID:80,N:10,ferOn:true,tf:3,Dfer:160,
                mu0:3300,bs:0.4,gap:30,freq:85000,dx:0,dy:0,tilt:0,workPoint:{...d.workPoint,iTx:10,iRx:6,phaseTx:0,phaseRx:-90}});
            state.sampleRef=null;state.fem3d=null;state.vcMode='standard';
            const params={freq:85000,shape:'circ',OD:150,ID:80,N:10,rxSplit:false,gap:30,ferOn:true,tf:3,Dfer:160,
              ferMu:3300,I_tx:10,I_rx:6,phase_tx:0,phase_rx:-90};
            const e={basis:'rms_to_peak_v1',I_tx_peak:10*Math.SQRT2,I_rx_peak:6*Math.SQRT2,I_tx_rms:10,I_rx_rms:6,phase_tx_deg:0,phase_rx_deg:-90};
            // 真实完整四相位逐对象采样形状：0.12 T 最大值，上界 0.12/cos22.5°≈0.1299 < 0.60。
            const mk=(a)=>({ferrite_bmax_T:a[0],ferrite_bmax_mT:Math.round(a[0]*1000*1e4)/1e4,
              ferrite_b_phases_T:a.slice(),ferrite_b_samples:[0,45,90,135].map((deg,i)=>({phase_deg:deg,
                objects_T:{ferrite_tx:a[i],ferrite_rx:0.01},max_T:Math.max(a[i],0.01)}))});
            const f={params,excitation:e,loss_operating_valid:true,solve_quality:{converged:true},audit:{case_id:'fixture'},
              ferrite_b_method:'Mag_B_phase_v1',model_objects:['tx_coil','rx_coil','ferrite_tx','ferrite_rx'],
              ...mk([0.12,0.11,0.08,0.1]),stranded_loss_tx:123,stranded_loss_rx:77,alu_loss_total:3};
            const row=()=>{renderVerdict();const v=state.vcRows.find(x=>x.id==='A03');return [v.status,v.val,thermalLosses(d,'2D').coil]};
            const out=[];
            for(const patch of [{},{loss_operating_valid:false},{excitation:null},{excitation:{...e,I_rx_rms:7,I_rx_peak:7*Math.SQRT2}},{excitation:{...e,basis:null}},{excitation:{...e,I_tx_peak:10}},
              {excitation:{...e,phase_rx_deg:null}},{params:{...params,phase_rx:90}},{ferrite_b_phases_T:[0.12]},
              {ferrite_bmax_mT:'120'},{ferrite_b_note:'missing tile'},{ferrite_b_method:null},{audit:{}}]){
                state.fem={...f,...patch};out.push(row());
            }
            // 完整四相位高场：0.44 T，下界 1.10 > 0.85 → FAIL。
            state.fem={...f,...mk([0.44,0.37,0.2,0.4])};out.push(row());
            // SS 二次迭代后电流改为 8 A：仍满足同工况证据 → PASS。
            state.fem={...f,params:{...params,I_tx:8},excitation:{...e,I_tx_rms:8,I_tx_peak:8*Math.SQRT2},
              iteration:{I_tx_initial:10,I_tx_final:8,passes:2}};out.push(row());
            // 双缺失反例：无逐对象采样也无 model_objects，只剩汇总数值，A03 不得通过。
            const {ferrite_b_samples,model_objects,...summaryOnly}=f;
            state.fem=summaryOnly;out.push(row());
            state.fem=null;state.fem3d={side:'both',converged:true,bmax:{bmax_mT:5},model_objects:[{name:'fer_tx'}]};
            out.push(row());return out;
        }""")
        self.assertEqual(result[0],['PASS','0.300–0.325（采样 120.00 mT）',123])
        for status,_,_ in result[1:13]:
            self.assertEqual(status,'NOT_VERIFIED',result)
        for row in result[1:8]:
            self.assertNotEqual(row[2],123,row)
        self.assertEqual([x[0] for x in result[13:]],['FAIL','PASS','NOT_VERIFIED','NOT_VERIFIED'])
        self.assertIn('矩阵激励',result[-1][1])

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
        self.assertIn("热：TX/RX 分侧", self.summary())
        full, half = self.ev("""() => {
            const d=state.last;
            const loss=WPTThermalPayload.losses(d,{fem:{loss_operating_valid:true,stranded_loss_tx:4,excitation:{basis:'rms_to_peak_v1',I_tx_rms:2,I_rx_rms:1,I_tx_peak:2*Math.SQRT2,I_rx_peak:Math.SQRT2,phase_tx_deg:0,phase_rx_deg:-90},stranded_loss_rx:0}});
            return [true,false].map(fullModel=>WPTThermalPayload.build(d,loss,{fullModel}));
        }""")
        self.assertEqual(full["rx"]["geomLout"], 380)
        self.assertEqual(full["rx"]["geomWout"], 240)
        self.assertEqual(full["rx"]["coilH"], self.ev("state.last.rx.coilH"))
        self.assertEqual(full["loss_coil_rx"], 0)
        self.assertIsNone(half["rx"])
        self.assertEqual(half["modelSide"], "rx")
        self.assertEqual(half["loss_coil"], 0)
        self.assertEqual(half["geomLout"], 380)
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

    def test_split_square_window_and_rx_only_sweep(self):
        self.ev("$('rxSplit').click()")
        self.change("rxShape", "sq")
        self.change("rxLout", 240)
        self.ev("if($('rxAutoInner').checked) $('rxAutoInner').click()")
        self.change("rxLin", 120)
        self.ev("$('rxTimOn').click()")
        rx = self.ev("build3dPayload(state.last).rx")
        self.assertEqual([rx[k] for k in ("shape","geomLout","geomWout","geomLin","geomWin")],
                         ["sq",240,240,120,120])
        self.assertNotEqual(rx["timOn"],self.ev("state.last.timOn"))
        self.assertIn("240×240 / 120.0×120.0",self.summary())
        self.pick("sideSel","rx")
        self.assertTrue(self.ev("$('sweepParam').querySelector('[value=OD]').disabled"))
        sweep = self.ev("sweep3dPayload(state.last,'geomLout',210)")
        self.assertEqual((sweep["rx"]["geomLout"],sweep["rx"]["geomWout"]),(210,210))
        self.assertEqual(sweep["geomLout"],self.ev("state.last.tx.geomLout"))
        self.assertEqual(self.ev("state.last.rx.geomLout"),240)
        self.ev("applyInput(JSON.parse(JSON.stringify(readInputs()))); update()")
        self.assertEqual(self.ev("build3dPayload(state.last).rx"),rx)
        self.ev("startSolve()")
        self.assertIn("2D",self.ev("$('astat').textContent"))

    def test_square_tx_rect_rx_report_and_sweep(self):
        self.pick("shape", "rect")
        self.ev("if(!$('rectSquare').checked) $('rectSquare').click()")
        self.change("rectLout", 320, "input")
        self.ev("$('rxSplit').click()")
        self.assertEqual(self.ev("state.last.rx.shape"), "sq")
        self.change("rxShape", "rect")
        self.change("rxLout", 265)
        self.change("rxWout", 205)
        self.ev("if($('rxAutoInner').checked) $('rxAutoInner').click()")
        self.change("rxLin", 152)
        self.change("rxWin", 92)
        self.pick("sideSel", "both")
        sweep = self.ev("sweep3dPayload(state.last,'geomLout',340)")
        self.assertEqual((sweep["shape"],sweep["geomLout"],sweep["geomWout"]),("sq",340,340))
        self.assertEqual((sweep["rx"]["geomLout"],sweep["rx"]["geomWout"]),(265,205))
        self.assertTrue(self.ev("reportHTML(state.last,null,null,null).includes('矩形 265×205 / 152.0×92.0 mm')"))
        self.pick("sideSel", "rx")
        report = self.ev("""() => {
          const html=reportHTML(state.last,null,null,null);
          return new DOMParser().parseFromString(html,'text/html').body.textContent;
        }""")
        self.assertIn("矩形 · RX 接收线圈",report)
        self.assertIn("265×205 / 152.0×92.0 mm",report)
        self.assertNotIn("□320",report)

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
