"""第四阶段 A：样品同点对照的合成正例与逐项删除/篡改反例。

只驱动页面里的 calCompare / calModelMismatch 纯逻辑；不启动 AEDT、不读用户库。
所有记录都是合成夹具，不代表实测或国标合格。
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import wpt_launcher

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


# 2D 同规格成对：完整正例（无磁板/背板/绝缘/导热层）。
PAIR_2D_SETUP = """
const r={mode:'pair',freqHz:85000,align:'rated',shape:'circ',strands:450,wireD:0.08,bundleD:2.35,
  leadLen:0,ferOn:false,aluOn:false,insOn:false,timOn:false,shellOn:false,
  od:100,ID:40,n:10,l:30,gap:20,k:0.7,
  scan:[{g:20,lo:60,m:42,k:0.7}]};
const coil={shape:'circ',OD:100,ID:40,N:10,ferOn:false,aluOn:false,insOn:false,timOn:false,ins:0,tim:0};
state.last={...coil,side:'both',freq:85000,gap:20,bundleOD:2.35,nStr:450,litzD:0.08,leadLen:0,
  copperEqD:Math.sqrt(450)*0.08,rxLinked:true};
state.fem3d=null;
const tg={turns:10,mode:'explicit',bundle_d_mm:2.35};
state.fem={L:60,L2:60,M:42,k:0.7,
  model_objects:['tx','rx'].flatMap(t=>Array.from({length:10},(_,i)=>t+'_turn_'+String(i+1).padStart(2,'0'))),
  audit:{case_id:'fixture'},converged:true,turn_geometry:{...tg,rx:tg},
  params:{...coil,freq:85000,gap:20,rxSplit:false,litzN:450,litzD:0.08,bundleD:2.35,ins:0,tim:0}};
"""


# 3D 独立 RX（分侧）：完整正例。
SPLIT_RX_SETUP = """
const r={mode:'pair',align:'rated',gap:30,shape:'circ',od:110,ID:60,n:10,ferOn:false,aluOn:false,
  insOn:false,timOn:false,shellOn:false,rxDiff:true,rxOd:90,rxID:50,rxN:8,
  lo:50,k:0.4,m:12,freqHz:85000,bundleD:1.6,strands:225,wireD:0.08,leadLen:80};
const tx={shape:'circ',OD:110,ID:60,N:10,wireD:1.2,lead_mm:80,lead_requested_mm:80,
  ferOn:false,aluOn:false,insOn:false,timOn:false,ins:0,tim:0};
const rx={...tx,OD:90,ID:50,N:8};
const wire={bundleOD:1.6,nStr:225,litzD:0.08,leadLen:80,copperEqD:1.2};
state.last={...tx,...wire,side:'both',gap:30,freq:85000,rxLinked:false,rx:{...rx,...wire}};
state.fem=null;
const params={...tx,side:'both',gap:30,freq:85000,rxSplit:true,rx};
const objs=[{name:'tx_spiral'},{name:'rx_spiral'}];
state.fem3d={L:50,L2:18,M:12,k:0.4,converged:true,model_objects:objs,params};
"""


# 3D 分侧 + 圆形磁板：叠层对象存在性与尺寸正例。
LAYER_3D_SETUP = """
const r={mode:'pair',align:'rated',gap:30,shape:'circ',od:110,ID:60,n:10,
  ferOn:true,ferShape:'round',ferMode:'mono',dfer:100,tf:2,ferMat:'pc95',
  aluOn:false,insOn:false,timOn:false,shellOn:false,
  rxDiff:true,rxOd:90,rxID:50,rxN:8,rxDfer:90,
  lo:50,k:0.4,m:12,freqHz:85000,bundleD:1.6,strands:225,wireD:0.08,leadLen:80};
const tx={shape:'circ',OD:110,ID:60,N:10,wireD:1.2,lead_mm:80,lead_requested_mm:80,
  ferOn:true,ferShape:'round',ferMode:'mono',Dfer:100,DferL:100,tf:2,ferMu:3300,ferMat:'pc95',
  aluOn:false,insOn:false,timOn:false,ins:0,tim:0,shellOn:false};
const rx={...tx,OD:90,ID:50,N:8,Dfer:90,DferL:90,tf:1};
const wire={bundleOD:1.6,nStr:225,litzD:0.08,leadLen:80,copperEqD:1.2,mu0:3300};
state.last={...tx,...wire,side:'both',gap:30,freq:85000,rxLinked:false,rx:{...rx,...wire}};
state.fem=null;
const params={...tx,side:'both',gap:30,freq:85000,rxSplit:true,rx};
const objs=[{name:'tx_spiral'},{name:'rx_spiral'},
  {name:'fer_tx',dx:100,dy:100,dz:2},{name:'fer_rx',dx:90,dy:90,dz:1}];
state.fem3d={L:50,L2:18,M:12,k:0.4,converged:true,model_objects:objs,params};
"""


@unittest.skipIf(sync_playwright is None, "playwright not installed")
class SampleEvidenceTests(unittest.TestCase):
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
        self.page.route("**/calib/state", lambda route: route.fulfill(
            json={"connected": True, "freq": 85000, "mode": "LSRS"}))
        self.page.goto(self.url)
        self.page.wait_for_function("window.__WPT_READY__", timeout=8000)
        self.page.wait_for_timeout(600)
        self.ev = self.page.evaluate

    def tearDown(self):
        self.assertEqual(self.errors, [])

    def _compare(self, setup, mutation=""):
        """在给定夹具上执行一次 calCompare，返回 (status, message)。"""
        return self.ev(
            "()=>{" + setup + mutation +
            "const check={};const msg=calCompare(r,check);return [check.status,msg];}")

    # ---- 1. 同规格成对：缺开路自感 / M / k 不得静默通过 -------------------
    def test_same_spec_pair_requires_open_inductance_and_mutual_evidence(self):
        status, msg = self._compare(PAIR_2D_SETUP)
        self.assertEqual(status, "PASS", msg)
        self.assertIn("初筛通过", msg)

        for mutation, expected in [
            ("delete r.scan[0].lo;", "缺开路自感"),
            ("delete r.scan[0].m;", "待补 M 或 k"),
            ("delete r.scan[0].k;", "待补 M 或 k"),
            ("r.scan[0].lo=0;", "缺开路自感"),
            ("state.fem.audit={};", "缺少收敛或作业证据"),
        ]:
            status, msg = self._compare(PAIR_2D_SETUP, mutation)
            self.assertNotEqual(status, "PASS", (mutation, msg))
            self.assertNotIn("初筛通过", msg, (mutation, msg))
            self.assertIn(expected, msg, (mutation, msg))

        # 缺 L2（同规格成对需要两侧矩阵对角元）与篡改 M/k 都必须拦下。
        for mutation in ["state.fem.L2=null;", "state.fem.M=100;state.fem.k=0.9;",
                         "state.fem.M=42;state.fem.k=0.9;"]:
            status, msg = self._compare(PAIR_2D_SETUP, mutation)
            self.assertNotEqual(status, "PASS", (mutation, msg))
            self.assertNotIn("初筛通过", msg, (mutation, msg))

    # ---- 2. 3D 独立 RX：自身 L2、线规、实际引线、绕组对象 ---------------
    def test_split_rx_requires_own_matrix_wire_and_coil_evidence(self):
        status, msg = self._compare(SPLIT_RX_SETUP)
        self.assertEqual(status, "PASS", msg)
        self.assertIn("初筛通过", msg)

        for mutation, expected in [
            ("state.fem3d.L2=null;", None),
            ("state.fem3d.M=100;state.fem3d.k=0.9;", None),
            ("delete r.strands;", "测量线规待核"),
            ("r.wireProvisional=true;", "测量线规待核"),
            ("state.fem3d.params.lead_requested_mm=90;", "实际引线长度待核"),
            ("state.fem3d.params.lead_mm=90;", "实际引线长度待核"),
            ("state.fem3d.model_objects=state.fem3d.model_objects.filter(o=>o.name!=='rx_spiral');",
             "绕组对象待核"),
            ("delete r.lo;", "缺开路自感"),
            ("delete r.k;", "待补 k"),
        ]:
            status, msg = self._compare(SPLIT_RX_SETUP, mutation)
            self.assertNotEqual(status, "PASS", (mutation, msg))
            self.assertNotIn("初筛通过", msg, (mutation, msg))
            if expected:
                self.assertIn(expected, msg, (mutation, msg))

        # 独立 RX 的 UI 会把同规格 M 置空；只有 k 也必须能初筛通过。
        status, msg = self._compare(SPLIT_RX_SETUP, "r.m=null;")
        self.assertEqual(status, "PASS", msg)

    # ---- 3. 3D 叠层对象：精确名称 + 有尺寸时必须一致 ---------------------
    def test_3d_stack_object_names_and_dimensions_must_match(self):
        status, msg = self._compare(LAYER_3D_SETUP)
        self.assertEqual(status, "PASS", msg)
        self.assertIn("初筛通过", msg)

        for mutation, expected in [
            # 前缀冒充：fer_tx_bad 不能被当成 fer_tx。
            ("state.fem3d.model_objects=state.fem3d.model_objects.map(o=>o.name==='fer_tx'?"
             "{...o,name:'fer_tx_bad'}:o);", "磁板或背板对象待核"),
            ("state.fem3d.model_objects=state.fem3d.model_objects.map(o=>o.name==='fer_rx'?"
             "{...o,name:'fer_rx_bad'}:o);", "磁板或背板对象待核"),
            ("state.fem3d.model_objects=state.fem3d.model_objects.filter(o=>o.name!=='fer_rx');",
             "磁板或背板对象待核"),
            ("state.fem3d.model_objects.find(o=>o.name==='fer_rx').dz=9;", "叠层对象尺寸待核"),
            ("state.fem3d.model_objects.find(o=>o.name==='fer_tx').dx=120;", "叠层对象尺寸待核"),
            ("state.fem3d.model_objects.find(o=>o.name==='fer_tx').dy=null;", "叠层对象尺寸待核"),
            # 已启用且确认存在的 3D 叠层若完全没有尺寸字段，同样只能待核。
            ("state.fem3d.model_objects=state.fem3d.model_objects.map(o=>"
             "o.name.startsWith('fer_')?{name:o.name}:o);", "叠层对象尺寸待核"),
            # 尺寸被写成字符串（非数值类型）不算有效尺寸。
            ("state.fem3d.model_objects.find(o=>o.name==='fer_tx').dx='100';", "叠层对象尺寸待核"),
            # 同名重复对象不能靠其中一份蒙混过关。
            ("state.fem3d.model_objects=[...state.fem3d.model_objects,"
             "{name:'fer_tx',dx:100,dy:100,dz:2}];", "模型对象重复待核"),
        ]:
            status, msg = self._compare(LAYER_3D_SETUP, mutation)
            self.assertNotEqual(status, "PASS", (mutation, msg))
            self.assertNotIn("初筛通过", msg, (mutation, msg))
            self.assertIn(expected, msg, (mutation, msg))

        # 未安装的层不要求对象或尺寸（正例已覆盖：aluOn/insOn/timOn 为 false）。
        status, msg = self._compare(LAYER_3D_SETUP)
        self.assertEqual(status, "PASS", msg)


if __name__ == "__main__":
    unittest.main()
