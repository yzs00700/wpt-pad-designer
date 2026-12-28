"""A03 内部筛查。仅在静态页面回放合成的单频磁密数据，不连接求解器或仪器。"""
import copy
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import wpt_launcher

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


def field(peak, angle=0, minor=0, *, split=False):
    """给定最大半轴和相位，合成各对象的矢量模，按 2D 桥接的精度汇总。"""
    p = dict(freq=85000, shape="circ", OD=150, ID=80, N=10, gap=30,
             ferOn=True, tf=3, Dfer=160, ferMu=3300, ferEq=False, tiled=0,
             rxSplit=split, I_tx=10, I_rx=6, phase_tx=0, phase_rx=-90)
    objects = {"ferrite_tx": (peak, angle, minor), "ferrite_rx": (0.01, 90, 0)}
    if split:
        p["rx"] = dict(p, tiled=2)
        objects = {"ferrite_tx": (0.1, 0, 0), "ferrite_rx_0": (0.08, 90, 0),
                   "ferrite_rx_1": (peak, angle, minor)}
    rows = []
    for phase in (0, 45, 90, 135):
        values = {}
        for name, (a, offset, b) in objects.items():
            t = math.radians(phase - offset)
            values[name] = math.hypot(a * math.cos(t), b * math.sin(t))
        rows.append(dict(phase_deg=phase, objects_T=values, max_T=max(values.values())))
    maximum = max(r["max_T"] for r in rows)
    return dict(params=p, audit=dict(case_id="synthetic"), solve_quality=dict(converged=True),
                excitation=dict(basis="rms_to_peak_v1", I_tx_rms=10, I_rx_rms=6,
                                I_tx_peak=10*math.sqrt(2), I_rx_peak=6*math.sqrt(2),
                                phase_tx_deg=0, phase_rx_deg=-90),
                loss_operating_valid=True, model_objects=["tx_coil", "rx_coil", *objects],
                ferrite_b_method="Mag_B_phase_v1", ferrite_b_samples=rows,
                ferrite_b_phases_T=[round(r["max_T"], 7) for r in rows],
                ferrite_bmax_T=round(maximum, 7), ferrite_bmax_mT=round(maximum*1000, 4))


@unittest.skipIf(sync_playwright is None, "playwright not installed")
class PhaseBoundTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = cls.enterClassContext(TemporaryDirectory())
        server, thread = wpt_launcher.start_static_bridge(0, Path(tmp))
        cls.addClassCleanup(thread.join, 5)
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}"
        pw = cls.enterClassContext(sync_playwright())
        browser = pw.chromium.launch(headless=True)
        cls.addClassCleanup(browser.close)
        cls.page = browser.new_page()
        cls.page.route("**/*", lambda route: route.continue_()
                       if route.request.url.startswith(url + "/") and "/calib/" not in route.request.url
                       else route.abort())
        cls.page.goto(url)
        cls.page.wait_for_function("window.__WPT_READY__", timeout=8000)

    def verdict(self, f, mode="standard", rx_bs=0.4):
        return self.page.evaluate("""([f,mode,bs])=>{
            const d=state.last;
            Object.assign(d,{side:'both',topo:'ss',rxLinked:!f.params.rxSplit,shape:'circ',
                OD:150,ID:80,N:10,ferOn:f.params.ferOn,tf:3,Dfer:160,mu0:3300,bs:0.4,
                gap:30,freq:85000,dx:0,dy:0,tilt:0,
                workPoint:{...d.workPoint,iTx:10,iRx:6,phaseTx:0,phaseRx:-90}});
            if(!d.rxLinked)d.rx={...d,rx:null,ferOn:true,bs};
            state.sampleRef=null;state.fem3d=null;state.fem=f;state.vcMode=mode;
            renderVerdict();
            return state.vcRows.find(x=>x.id==='A03');
        }""", [f, mode, rx_bs])

    def test_midpoint_peak_is_hidden_by_four_samples(self):
        f = field(0.25, 22.5)
        self.assertAlmostEqual(f["ferrite_bmax_T"], 0.25*math.cos(math.pi/8), places=7)
        self.assertLess(f["ferrite_bmax_mT"], 240)
        row = self.verdict(f)
        self.assertEqual(row["status"], "NOT_VERIFIED")
        for label in ("22.5°", "1.08239", "单频", "线性", "B-H", "跨"):
            self.assertIn(label, row["ev"])
        self.assertIn("0.625", row["val"])

    def test_both_thresholds_and_all_modes(self):
        for mode, limit in (("economy", 0.7), ("standard", 0.6), ("high", 0.5)):
            warn = limit + 0.25
            for ratio, expected in ((limit*math.cos(math.pi/8)-1e-6, "PASS"),
                                    (limit*math.cos(math.pi/8)+1e-6, "NOT_VERIFIED"),
                                    (limit-1e-6, "NOT_VERIFIED"), (limit+1e-6, "WARN"),
                                    (warn*math.cos(math.pi/8)-1e-6, "WARN"),
                                    (warn*math.cos(math.pi/8)+1e-6, "NOT_VERIFIED"),
                                    (warn+1e-6, "FAIL")):
                with self.subTest(mode=mode, ratio=ratio):
                    self.assertEqual(self.verdict(field(ratio*0.4), mode)["status"], expected)

    def test_unrounded_field_controls_decision(self):
        edge = 0.24*math.cos(math.pi/8)
        a, b = field(edge-1e-9), field(edge+1e-9)
        self.assertEqual(a["ferrite_bmax_mT"], b["ferrite_bmax_mT"])
        self.assertEqual(self.verdict(a)["status"], "PASS")
        self.assertEqual(self.verdict(b)["status"], "NOT_VERIFIED")

    def test_vector_and_multiple_boards(self):
        f = field(0.19, 112.5, 0.04, split=True)
        row = self.verdict(f)
        self.assertEqual(row["status"], "PASS")
        self.assertIn("采样", row["ev"])
        self.assertEqual(self.verdict(f, rx_bs=0.35)["status"], "NOT_VERIFIED")
        self.assertEqual(self.verdict(field(0.25, 112.5, 0.04, split=True))["status"], "NOT_VERIFIED")
        self.assertEqual(self.verdict(field(0.36, 90, split=True))["status"], "FAIL")
        f["params"]["ferOn"] = False
        f["model_objects"].remove("ferrite_tx")
        for r in f["ferrite_b_samples"]:
            del r["objects_T"]["ferrite_tx"]
        # 该例 0° 的 TX 可能主导，按仅 RX 的原始对象重算四项。
        for i, r in enumerate(f["ferrite_b_samples"]):
            r["max_T"] = max(r["objects_T"].values())
            f["ferrite_b_phases_T"][i] = round(r["max_T"], 7)
        self.assertEqual(self.verdict(f)["status"], "PASS")

    def test_partial_or_conflicting_evidence(self):
        original = field(0.15, 0, split=True)
        for name, patch in {
            "missing rows": lambda f: f.pop("ferrite_b_samples"),
            "missing model": lambda f: f.pop("model_objects"),
            "missing phase": lambda f: f["ferrite_b_samples"].pop(),
            "duplicate phase": lambda f: f["ferrite_b_samples"][1].update(phase_deg=0),
            "wrong grid": lambda f: f["ferrite_b_samples"][3].update(phase_deg=136),
            "row max": lambda f: f["ferrite_b_samples"][1].update(max_T=0.09),
            "phase summary": lambda f: f["ferrite_b_phases_T"].__setitem__(1, 0.09),
            "T summary": lambda f: f.update(ferrite_bmax_T=0.14),
            "mT summary": lambda f: f.update(ferrite_bmax_mT=149.9999),
            "missing tile": lambda f: f["ferrite_b_samples"][0]["objects_T"].pop("ferrite_rx_0"),
            "extra tile": lambda f: f["ferrite_b_samples"][1]["objects_T"].update(ferrite_rx_2=0),
            "bad count": lambda f: f["params"]["rx"].update(tiled=3),
            "bad model": lambda f: f["model_objects"].remove("ferrite_tx"),
            "duplicate model": lambda f: f["model_objects"].append("ferrite_tx"),
            "invalid method": lambda f: f.update(ferrite_b_method="legacy"),
            "field error": lambda f: f.update(ferrite_b_note="missing"),
            "no job": lambda f: f.update(audit={}),
            "unconverged": lambda f: f["solve_quality"].update(converged=False),
            "no excitation": lambda f: f.pop("excitation"),
            # 双缺失：既无逐对象采样也无 model_objects，仅剩汇总值，不得据此通过。
            "no samples and no model": lambda f: (f.pop("ferrite_b_samples"), f.pop("model_objects")),
            # 异常 tiled 不能进入循环拖垮页面：先按清单长度核对再决定是否枚举。
            "huge rx tiled": lambda f: f["params"]["rx"].update(tiled=10**9),
            "huge tx tiled": lambda f: f["params"].update(tiled=10**9),
            "float tiled": lambda f: f["params"]["rx"].update(tiled=2.5),
            "negative tiled": lambda f: f["params"]["rx"].update(tiled=-1),
        }.items():
            with self.subTest(name=name):
                f = copy.deepcopy(original)
                patch(f)
                self.assertEqual(self.verdict(f)["status"], "NOT_VERIFIED")
        for value in (None, False, -0.01, "0.01", math.nan, math.inf):
            with self.subTest(value=value):
                f = copy.deepcopy(original)
                f["ferrite_b_samples"][0]["objects_T"]["ferrite_rx_0"] = value
                self.assertEqual(self.verdict(f)["status"], "NOT_VERIFIED")

    def test_summary_only_never_passes_even_when_values_are_self_consistent(self):
        # 完整采样被删后，剩下的汇总值互相一致（0.15 T -> 150 mT）也仍须 NOT_VERIFIED。
        f = field(0.15, 0, split=True)
        f.pop("ferrite_b_samples")
        f.pop("model_objects")
        row = self.verdict(f)
        self.assertEqual(row["status"], "NOT_VERIFIED")
        self.assertIn("仅参考", row["val"])

    def test_missing_weak_tile_in_every_row_is_detected(self):
        f = field(0.15, 0, 0.1, split=True)
        for row in f["ferrite_b_samples"]:
            del row["objects_T"]["ferrite_rx_0"]
        self.assertEqual(self.verdict(f)["status"], "NOT_VERIFIED")
        f["model_objects"].remove("ferrite_rx_0")
        self.assertEqual(self.verdict(f)["status"], "NOT_VERIFIED")
