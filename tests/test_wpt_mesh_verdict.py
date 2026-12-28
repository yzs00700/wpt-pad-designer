"""Stage 6: synthetic results in an isolated page, no live solver or user library."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import wpt_launcher

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "playwright not installed")
class MeshVerdictTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = cls.enterClassContext(TemporaryDirectory())
        srv, thread = wpt_launcher.start_static_bridge(0, Path(tmp))
        cls.addClassCleanup(thread.join, 5)
        cls.addClassCleanup(srv.server_close)
        cls.addClassCleanup(srv.shutdown)
        cls.url = f"http://127.0.0.1:{srv.server_port}"
        pw = cls.enterClassContext(sync_playwright())
        cls.browser = pw.chromium.launch(headless=True)
        cls.addClassCleanup(cls.browser.close)

    def setUp(self):
        page = self.browser.new_page()
        self.addCleanup(page.close)
        self.errors = []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        page.goto(self.url)
        page.wait_for_function("window.__WPT_READY__", timeout=12000)
        self.ev = page.evaluate

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def test_mesh_contradictions(self):
        checks = self.ev("""()=>{
          const clean={coverage:'PASS',unmeshed_objects:[],missing_mesh_warning:false,
            boundary_overlap_warning:false,settings_accepted:true,messages_observed:true};
          return [{},{coverage:'FAIL'},{unmeshed_objects:['PI_TX']},{unmeshed_objects:null},
            {missing_mesh_warning:true},{boundary_overlap_warning:true},{messages_observed:false},
            {settings_accepted:1},{coverage:['PASS']},{unmeshed_objects:['']}].map(change=>{
            const r={mesh_evidence:{...clean,...change},converged:true,signoff_status:'PASS'};
            const e=thermalSignoffEvidence(r);
            return [e.mesh.ok,e.status];
          });
        }""")
        self.assertEqual(checks, [[True,'NOT_VERIFIED']]+[[False,'NOT_VERIFIED']]*9)

    def test_page_and_both_reports(self):
        results = self.ev("""()=>{
          const result=[];
          for(const side of ['both','tx']){
            applyInput({...readInputs(),side});
            Object.assign(state.last,{aluOn:true,aluMetal:true,ferOn:true,systemFeasible:true,checks:[]});
            Object.assign(state,{contactRSource:'measured',htcCalibrated:true,meshIndependent:true,kCurveProvided:true,
              thermalCal:{points:['coil','ferrite','aluminum'].map(part=>({part,measured_C:80}))}});
            const r={coil_max_C:80,ferrite_max_C:80,aluminum_max_C:80,hottest_C:80,mesh_type:3,
              full_model:false,model_side:'tx',signoff_status:'PASS',converged:true,plausible:true,
              mesh_evidence:{coverage:'FAIL',unmeshed_objects:['PI_TX','TIM_RX'],missing_mesh_warning:true,
              boundary_overlap_warning:true,settings_accepted:true,messages_observed:true}};
            renderThermal(r,'synthetic');
            const doc=new DOMParser().parseFromString(reportHTML(state.last,null,null,null),'text/html');
            result.push([state.vcRows.filter(x=>['A07','A08','A09'].includes(x.id)).map(x=>[x.status,x.val]),
              $('thermalStat').textContent,$('thermalTbl').textContent,doc.body.textContent]);
          }
          return result;
        }""")
        for rows, status, table, report in results:
            self.assertEqual(len(rows), 3)
            for verdict, value in rows:
                self.assertEqual(verdict, 'NOT_VERIFIED')
                self.assertIn('80.0', value)
            self.assertIn('热签核 NOT_VERIFIED',status)
            for text in (table,report):
                for part in ('PI_TX','TIM_RX','边界重叠','FAIL'):
                    self.assertIn(part,text)
                self.assertNotIn('CALIBRATED',text)
                self.assertNotIn('符合工程筛查条件',text)

    def test_legacy_missing_not_zero_or_fine(self):
        text,ev = self.ev("""()=>{
          renderThermal({hottest_C:null,coil_max_C:80,converged:true,signoff_status:'PASS'},'old');
          return [$('thermalStat').textContent,state.vcRows.find(x=>x.id==='A07')];
        }""")
        self.assertIn('最高 —',text)
        self.assertIn('网格 待核',text)
        self.assertIn('未回传',text)
        self.assertEqual(ev['status'],'NOT_VERIFIED')
        self.assertIn('80.0',ev['val'])

    def test_rx_only_aluminum_in_pair_is_not_omitted(self):
        row=self.ev("""()=>{
          const d=state.last;
          const rx={...d,aluOn:true,aluMetal:true};
          Object.assign(d,{side:'both',aluOn:false,aluMetal:false,rxLinked:false,rx});
          state.thermal={full_model:true,aluminum_max_C:58,aluminum_rx_max_C:58,
            mesh_evidence:{coverage:'FAIL'},signoff_status:'PASS',converged:true};
          renderVerdict();
          return state.vcRows.find(x=>x.id==='A09');
        }""")
        self.assertEqual(row['status'],'NOT_VERIFIED')
        self.assertIn('58.0',row['val'])

    def test_dd_separates_convergence(self):
        flags=self.ev("""()=>{
          const f={solve_quality:{converged:true},boundary_applicability:{verified:true,evidence:['ok']}};
          const check=shape=>{
            state.last.shape=shape;
            renderVerdict();
            return [solverConverged(f),ddBoundaryEvidence(f,{shape}).status,
              state.vcRows.find(x=>x.id==='B12')?.status??null];
          };
          return ['dd','circ'].map(check);
        }""")
        self.assertEqual(flags,[[True,'NOT_VERIFIED','NOT_VERIFIED'],[True,'N/A',None]])

    def test_dd_full_report_separates_convergence_and_boundary(self):
        flags=self.ev("""()=>{
          applyInput({...readInputs(),side:'both'});
          Object.assign(state.last,{shape:'dd',side:'both',ddType:'dd',ddL:495,ddW:275,N:12,
             freq:85000,gap:30,rxLinked:true,dx:0,dy:0,tilt:0});
          const f={side:'both',L:60,L2:60,M:30,k:0.5,solve_quality:{converged:true,passes:6,max_passes:8},
            params:{shape:'dd',N:12,freq:85000,gap:30},audit:{case_id:'synthetic'},model_objects:[{name:'Coil'}]};
          state.fem=null;
          render3d(f); renderVerdict();
          const report=reportHTML(state.last,null,f,null);
          const rows=Object.fromEntries(state.vcRows.map(x=>[x.id,x]));
          return [rows.A14.status,rows.A01.status,rows.A01.ev.includes('外边界'),
            report.includes('已收敛 · 6/8 passes'),report.includes('DD 外边界适用性</td><td>NOT_VERIFIED')];
        }""")
        self.assertEqual(flags,['PASS','NOT_VERIFIED',True,True,True])

    def test_side_peak_never_falls_back_to_other_side(self):
        for part in ('coil','ferrite','aluminum'):
            values=self.ev("""part=>{
              const f={full_model:true,[part+'_max_C']:91,[part+'_rx_max_C']:91};
              const p=r=>thermalPredicted(part+'_tx',r);
              return [p(f),p({...f,[part+'_tx_max_C']:0}),p({...f,[part+'_tx_max_C']:''}),
                p({...f,full_model:false,model_side:'rx'}),p({...f,full_model:false,model_side:'tx'}),
                p({[part+'_max_C']:91})];
            }""",part)
            self.assertEqual(values,[None,0,None,None,91,None])

    def test_invalid_point_import_is_atomic(self):
        flags=self.ev(r"""()=>{
          const snapshot=()=>JSON.stringify({...thermalSignoffData(),savedAt:null});
          const before=snapshot();
          const bad=fn=>{try{fn();return false;}catch{return true;}};
          const invalid=[null,false,[],{},'','   ','0x10','NaN'].every(measured_C=>
            bad(()=>applyThermalSignoff({baseHtc:123,points:[{part:'coil',measured_C}]})));
          return [invalid,before===snapshot(),
            bad(()=>parseThermalCal('part,measured_C\ncoil,43\ncoil_rx,')),
            bad(()=>parseThermalCal('coil,43\ncoil,44')),
            parseThermalCal('part,measured_C\ncoil,0').points[0].measured_C,
            WPTThermalPayload.calPoints({points:[{part:'coil',measured_C:null}]}).length];
        }""")
        self.assertEqual(flags,[True,True,True,True,0,0])

    def test_unmatched_point_blocks_calibration(self):
        result=self.ev("""()=>{
          Object.assign(state,{thermal:{full_model:true,coil_rx_max_C:44,hottest_C:44,coil_max_C:44},
            thermalCal:{points:['coil_rx','coil_tx','hottest'].map(part=>({part,measured_C:44}))},
            contactRSource:'measured',htcCalibrated:true,meshIndependent:true,kCurveProvided:true});
          return thermalCalStatus().text;
        }""")
        self.assertIn('缺同侧预测值',result)
        self.assertIn('NOT_VERIFIED',result)

