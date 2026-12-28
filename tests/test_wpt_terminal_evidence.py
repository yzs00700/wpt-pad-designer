# -*- coding: utf-8 -*-
"""第五阶段 A · 3D 引线/端子证据结构定向测试（离线，不连 AEDT）。

Run (from this copy's root):
    D:\\Python\\Python312\\python.exe -X utf8 -m unittest tests.test_wpt_terminal_evidence -v

只验证新增的独立命名结构 ``terminal_evidence`` 与共享引线公式的纯函数行为；
不启动求解、不读取 archive、不改旧字段含义。
"""
from __future__ import annotations

import importlib
import math
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _stub(name, **attrs):
    mod = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(mod, k, v)
    return mod


def load_bridge(tmpdir):
    """导入 wpt_bridge_3d，用 stub 顶替 AEDT；WPT_DATA_DIR 指向本副本内的临时目录。"""
    m3 = _stub("ansys.aedt.core", Maxwell3d=object)
    mb = _stub("ansys.aedt.core.modules.boundary.maxwell_boundary",
               MatrixACMagnetic=object, SourceACMagnetic=object)
    mods = {
        "ansys": _stub("ansys"),
        "ansys.aedt": _stub("ansys.aedt"),
        "ansys.aedt.core": m3,
        "ansys.aedt.core.modules": _stub("ansys.aedt.core.modules"),
        "ansys.aedt.core.modules.boundary": _stub("ansys.aedt.core.modules.boundary"),
        "ansys.aedt.core.modules.boundary.maxwell_boundary": mb,
    }
    env = dict(os.environ, WPT_DATA_DIR=str(tmpdir))
    with mock.patch.dict(sys.modules, mods), mock.patch.dict(os.environ, env):
        sys.modules.pop("wpt_bridge_3d", None)
        try:
            return importlib.import_module("wpt_bridge_3d")
        finally:
            sys.modules.pop("wpt_bridge_3d", None)


class TerminalEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory(dir=str(ROOT), prefix="_tmp_wpt_te_")
        cls.mod = load_bridge(cls._tmp.name)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    # ---- helpers ---------------------------------------------------------
    @staticmethod
    def _spec(n, lead, rb, r_out, wire_d=2.0, coil_h3=4.0):
        return {"n": n, "lead": lead, "rb": rb, "r_out": r_out,
                "wire_d": wire_d, "coil_h3": coil_h3}

    def _ev(self, **kw):
        base = dict(side="both", rx_split=True,
                    tx=self._spec(10, 20.0, 100.0, 80.0),
                    rx=self._spec(8, 30.0, 100.0, 70.0),
                    l1=20.0, l2=12.0, mm_signed=3.0,
                    lead_L=0.01, rx_lead_L=0.02)
        base.update(kw)
        return self.mod._terminal_evidence(**base)

    # ---- 两侧不同 --------------------------------------------------------
    def test_two_sides_differ_keep_their_own_numbers(self):
        ev = self._ev()
        self.assertEqual(ev["schema"], "wpt.terminal_evidence.v1")
        self.assertEqual(ev["topology"], "split_independent_both")
        self.assertTrue(ev["independent_sides"])
        self.assertFalse(ev["same_spec_linked"])
        tx, rx = ev["sides"]["tx"], ev["sides"]["rx"]
        self.assertEqual(tx["n_turns"], 10)
        self.assertEqual(tx["n2_factor"], 100)
        self.assertEqual(rx["n_turns"], 8)
        self.assertEqual(rx["n2_factor"], 64)
        self.assertEqual(tx["requested_lead_mm"], 20.0)
        self.assertEqual(tx["modeled_lead_mm"], 20.0)   # RB - r_out = 100 - 80
        self.assertEqual(rx["requested_lead_mm"], 30.0)
        self.assertEqual(rx["modeled_lead_mm"], 30.0)   # RB - r_out = 100 - 70
        self.assertAlmostEqual(tx["lead_correction_uH"], 100 * 0.01, places=4)
        self.assertAlmostEqual(rx["lead_correction_uH"], 64 * 0.02, places=4)
        self.assertNotEqual(tx["lead_correction_uH"], rx["lead_correction_uH"])

    # ---- 同规格联动：不虚构另一侧 ---------------------------------------
    def test_linked_same_spec_does_not_copy_mean_into_missing_side(self):
        tx = self._spec(10, 20.0, 100.0, 80.0)
        ev = self._ev(rx_split=False, tx=tx, rx=dict(tx),
                      l1=20.0, l2=None, mm_signed=3.0,
                      lead_L=0.01, rx_lead_L=0.01)
        self.assertEqual(ev["topology"], "linked_same_spec")
        self.assertTrue(ev["same_spec_linked"])
        self.assertFalse(ev["independent_sides"])
        self.assertIsNone(ev["raw_matrix"]["L2_uH"])
        self.assertEqual(ev["raw_matrix"]["L1_uH"], 20.0)
        # 均值只在 L1/L2 都真实存在时才算，绝不把均值复制为缺项
        self.assertIsNone(ev["mean_L_raw_uH"])
        self.assertFalse(ev["raw_matrix_complete"])
        self.assertIn("L2_raw", ev["missing_raw"])
        self.assertFalse(ev["all_sides_raw_present"])

    def test_linked_same_spec_mean_only_when_both_raw_present(self):
        tx = self._spec(10, 20.0, 100.0, 80.0)
        ev = self._ev(rx_split=False, tx=tx, rx=dict(tx),
                      l1=20.0, l2=18.0, mm_signed=3.0,
                      lead_L=0.01, rx_lead_L=0.01)
        self.assertAlmostEqual(ev["mean_L_raw_uH"], 19.0, places=4)
        self.assertTrue(ev["raw_matrix_complete"])
        self.assertTrue(ev["all_sides_raw_present"])

    # ---- RX 单侧：不虚构 TX ----------------------------------------------
    def test_rx_only_does_not_invent_tx(self):
        rx = self._spec(8, 30.0, 100.0, 70.0)
        ev = self._ev(side="rx", rx_split=False, rx=rx, rx_lead_L=0.02,
                      l1=None, l2=12.0, mm_signed=None)
        self.assertEqual(ev["topology"], "single_rx")
        self.assertTrue(ev["single_side"])
        self.assertIsNone(ev["raw_matrix"]["L1_uH"])
        self.assertEqual(ev["raw_matrix"]["L2_uH"], 12.0)
        self.assertFalse(ev["sides"]["tx"]["active"])
        self.assertIsNone(ev["sides"]["tx"]["n_turns"])
        self.assertIsNone(ev["sides"]["tx"]["lead_correction_uH"])
        self.assertTrue(ev["sides"]["rx"]["active"])
        self.assertFalse(ev["all_sides_raw_present"])
        # TX 不是本次请求的一侧：不是“缺项”，但也不得被虚构为有值。
        self.assertEqual(ev["missing_raw"], [])
        self.assertTrue(ev["raw_matrix_complete"])

    # ---- 请求 0，但实际外延非零（叠层包络放大） -------------------------
    def test_request_zero_still_has_nonzero_modeled_lead(self):
        tx = self._spec(10, 0.0, 113.0, 88.5)
        rx = self._spec(8, 0.0, 113.0, 60.8)
        ev = self._ev(tx=tx, rx=rx, lead_L=0.0013, rx_lead_L=0.0013)
        for side in ("tx", "rx"):
            row = ev["sides"][side]
            self.assertEqual(row["requested_lead_mm"], 0.0)
            self.assertGreater(row["modeled_lead_mm"], 0.0)
            self.assertTrue(row["envelope_expanded"])
            self.assertEqual(row["modeled_lead_source"], "RB - r_out")
            # 端子平面是建模识别到的 y = -RB，不是实测端子
            self.assertEqual(row["terminal_plane_y_mm"], -113.0)
        self.assertEqual(ev["sides"]["tx"]["modeled_lead_mm"], 24.5)
        self.assertEqual(ev["sides"]["rx"]["modeled_lead_mm"], 52.2)

    # ---- 缺 L1 或 L2 的反例 ---------------------------------------------
    def test_missing_l1_marks_incomplete_and_never_verified(self):
        ev = self._ev(l1=None, l2=12.0, mm_signed=3.0)
        self.assertIsNone(ev["raw_matrix"]["L1_uH"])
        self.assertEqual(ev["raw_matrix"]["L2_uH"], 12.0)
        self.assertIn("L1_raw", ev["missing_raw"])
        self.assertFalse(ev["raw_matrix_complete"])
        self.assertFalse(ev["terminal_verified"])
        self.assertEqual(ev["terminal_verification"], "NOT_VERIFIED")
        self.assertTrue(ev["applicability_unknown"])

    def test_missing_l2_marks_incomplete_and_never_verified(self):
        ev = self._ev(l1=20.0, l2=None, mm_signed=3.0)
        self.assertIsNone(ev["raw_matrix"]["L2_uH"])
        self.assertIn("L2_raw", ev["missing_raw"])
        self.assertFalse(ev["raw_matrix_complete"])
        self.assertFalse(ev["terminal_verified"])

    def test_missing_mutual_marks_incomplete(self):
        ev = self._ev(l1=20.0, l2=12.0, mm_signed=None)
        self.assertIsNone(ev["raw_matrix"]["M_signed_uH"])
        self.assertIsNone(ev["raw_matrix"]["M_abs_uH"])
        self.assertIn("M_signed", ev["missing_raw"])
        self.assertFalse(ev["raw_matrix_complete"])

    # ---- 有符号 M 原样保留 ------------------------------------------------
    def test_signed_mutual_is_preserved_not_absolute(self):
        ev = self._ev(mm_signed=-2.85)
        self.assertEqual(ev["raw_matrix"]["M_signed_uH"], -2.85)
        self.assertEqual(ev["raw_matrix"]["M_abs_uH"], 2.85)

    # ---- 公式：线性 + 各侧 N² --------------------------------------------
    def test_lead_formula_linear_in_lead_length(self):
        f = self.mod._lead_corr_per_turn
        a = f(4.0, 4.0, 80.0, 100.0)   # 20 mm 外延（系数为正的工况）
        b = f(4.0, 4.0, 80.0, 120.0)   # 40 mm 外延 = 2x
        self.assertGreater(a, 0.0)
        self.assertAlmostEqual(b, 2.0 * a, places=12)

    def test_lead_formula_matches_original_expression(self):
        f = self.mod._lead_corr_per_turn
        wire_d, coil_h3, r_out, rb = 2.0, 4.0, 80.0, 100.0
        sep = max(wire_d, 1.0)
        req = math.sqrt(3.0 * max(wire_d, 0.8) * coil_h3 / math.pi)
        lead_len = max(0.0, rb - r_out) * 1e-3
        expected = 0.4 * (math.log(sep / req) + 0.25) * lead_len
        self.assertAlmostEqual(f(wire_d, coil_h3, r_out, rb), expected, places=12)

    def test_lead_correction_scales_with_n_squared(self):
        tx = self._spec(10, 20.0, 100.0, 80.0)
        rx = self._spec(8, 20.0, 100.0, 80.0)
        ev = self._ev(tx=tx, rx=rx, lead_L=0.01, rx_lead_L=0.01)
        self.assertAlmostEqual(ev["sides"]["tx"]["lead_correction_uH"], 100 * 0.01, places=4)
        self.assertAlmostEqual(ev["sides"]["rx"]["lead_correction_uH"], 64 * 0.01, places=4)

    # ---- 非有限矩阵项：按缺项处理，保留 M=0 与符号 ----------------------
    def test_nonfinite_raw_items_are_null_and_missing(self):
        import json
        for bad in (float("nan"), float("inf"), float("-inf")):
            ev = self._ev(l1=20.0, l2=bad, mm_signed=3.0)
            self.assertIsNone(ev["raw_matrix"]["L2_uH"])
            self.assertIn("L2_raw", ev["missing_raw"])
            self.assertFalse(ev["raw_matrix_complete"])
            self.assertFalse(ev["terminal_verified"])
            # 严格 JSON（allow_nan=False）必须可序列化：不允许 NaN/Inf 混入
            json.dumps(ev, allow_nan=False)

    def test_nonfinite_l1_and_mutual_are_null_and_missing(self):
        import json
        ev = self._ev(l1=float("nan"), l2=12.0, mm_signed=float("inf"))
        self.assertIsNone(ev["raw_matrix"]["L1_uH"])
        self.assertIsNone(ev["raw_matrix"]["M_signed_uH"])
        self.assertIsNone(ev["raw_matrix"]["M_abs_uH"])
        self.assertIn("L1_raw", ev["missing_raw"])
        self.assertIn("M_signed", ev["missing_raw"])
        self.assertFalse(ev["raw_matrix_complete"])
        json.dumps(ev, allow_nan=False)

    def test_zero_mutual_is_kept_not_treated_as_missing(self):
        import json
        ev = self._ev(l1=20.0, l2=12.0, mm_signed=0.0)
        self.assertEqual(ev["raw_matrix"]["M_signed_uH"], 0.0)
        self.assertEqual(ev["raw_matrix"]["M_abs_uH"], 0.0)
        self.assertNotIn("M_signed", ev["missing_raw"])
        self.assertTrue(ev["raw_matrix_complete"])
        json.dumps(ev, allow_nan=False)

    # ---- 实际识别面中心 y 与设计平面分列 ---------------------------------
    def test_face_center_y_recorded_separately_from_design_plane(self):
        ev = self._ev(tx_face_centers=[-99.7, -100.0], rx_face_centers=[-99.8])
        tx, rx = ev["sides"]["tx"], ev["sides"]["rx"]
        self.assertEqual(tx["terminal_plane_y_mm"], -100.0)   # 设计平面 y=-RB
        self.assertEqual(tx["face_center_y_mm"], [-99.7, -100.0])
        self.assertTrue(tx["face_center_y_present"])
        self.assertEqual(rx["face_center_y_mm"], [-99.8])
        self.assertTrue(rx["face_center_y_present"])
        self.assertIn("design", tx["terminal_plane_kind"])

    def test_face_center_y_absent_flagged_not_invented(self):
        ev = self._ev()   # 未传入面中心 -> 不虚构
        tx = ev["sides"]["tx"]
        self.assertIsNone(tx["face_center_y_mm"])
        self.assertFalse(tx["face_center_y_present"])

    # ---- 永不自动核准 ----------------------------------------------------
    def test_never_auto_claims_terminal_verified(self):
        for kw in ({}, {"l1": None}, {"l2": None}, {"mm_signed": None},
                   {"side": "rx"}, {"side": "tx"}):
            ev = self._ev(**kw)
            self.assertFalse(ev["terminal_verified"])
            self.assertEqual(ev["terminal_verification"], "NOT_VERIFIED")
            self.assertTrue(ev["applicability_unknown"])


if __name__ == "__main__":
    unittest.main()
