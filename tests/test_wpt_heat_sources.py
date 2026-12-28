# -*- coding: utf-8 -*-
"""热源分侧映射定向测试（不启动 AEDT、不读用户库）。

只加载 wpt-payload.js 到空白页，验证 WPTThermalPayload.losses/build 的选择规则：
- 有明确侧别的分侧值（含真实 0）优先，且不重复计入总量；
- 2D 双侧合计 alu_loss_total / core_loss_total_range_W 不再被对半分给某侧；
- 缺失时退回该侧自身解析筛查（带侧别标签），解析值也不可用时显式 null（build 抛错），不写 0；
- 未安装层为 0，独立 RX 与半模型映射保持。
"""
from __future__ import annotations

import unittest
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright
except ImportError:  # pragma: no cover
    sync_playwright = None

HERE = Path(__file__).resolve().parents[1]
PAYLOAD_JS = (HERE / "wpt-payload.js").read_text(encoding="utf-8")

EXCITATION = {
    "basis": "rms_to_peak_v1",
    "I_tx_rms": 2, "I_rx_rms": 1,
    "I_tx_peak": 2 * 2 ** 0.5, "I_rx_peak": 2 ** 0.5,
    "phase_tx_deg": 0, "phase_rx_deg": -90,
}


def fem(**overrides):
    q = {"loss_operating_valid": True, "excitation": dict(EXCITATION)}
    q.update(overrides)
    return q


@unittest.skipIf(sync_playwright is None, "playwright not installed")
class HeatSourceSideMappingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(headless=True)
        cls.page = cls.browser.new_page()
        cls.page.goto("about:blank")
        cls.page.add_script_tag(content=PAYLOAD_JS)
        assert cls.page.evaluate("typeof window.WPTThermalPayload === 'object'")

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()

    def ev(self, body, arg=None):
        return self.page.evaluate(body, arg)

    def losses(self, d, f=None):
        return self.ev(
            "([d,f]) => WPTThermalPayload.losses(d, {fem: f})", [d, f])

    # ---- 1. 有效分侧铝损优先，不重复加总量 ----
    def test_explicit_per_side_alu_wins_and_total_is_not_added_again(self):
        d = {"rxLinked": True, "Pcu": 2, "Peddy": 3, "Pcore": 4,
             "aluOn": True, "ferOn": True}
        f = fem(alu_loss_tx=1.25, alu_loss_rx=4.75, alu_loss_total=99,
                stranded_loss_tx=10, stranded_loss_rx=20)
        r = self.losses(d, f)
        self.assertEqual((r["alu"], r["aluRx"]), (1.25, 4.75))
        self.assertEqual(r["src"]["alu"], "2D TX 铝损")
        self.assertEqual(r["src"]["aluRx"], "2D RX 铝损")
        # 不是 99/2，也没有在分侧值上再加总量
        self.assertNotAlmostEqual(r["alu"], 49.5)
        self.assertNotAlmostEqual(r["alu"] + r["aluRx"], 99)
        self.assertAlmostEqual(r["alu"] + r["aluRx"], 6.0)
        self.assertEqual(r["src"]["coil"], "2D Litz TX")
        self.assertEqual(r["src"]["coilRx"], "2D Litz RX")
        # 铁损没有分侧字段 -> 各侧自身解析 Pcore，标签带侧别
        self.assertEqual((r["fer"], r["ferRx"]), (4, 4))
        self.assertEqual(r["src"]["fer"], "TX 解析 Pcore")
        self.assertEqual(r["src"]["ferRx"], "RX 解析 Pcore")

    # ---- 2. 同几何但电流不同：仅有总铝损/总铁损时不得对半分 ----
    def test_total_only_does_not_half_split_when_currents_differ(self):
        # rxLinked:true（同几何联动），但两侧解析筛查值因工作电流不同而不同
        d = {"rxLinked": True, "aluOn": True, "ferOn": True,
             "Pcu": 2, "Peddy": 3, "Pcore": 2,
             "rx": {"Pcu": 5, "Peddy": 7, "Pcore": 11}}
        f = fem(alu_loss_total=32, core_loss_total_range_W=[12, 14],
                ferrite_b_method="Mag_B_phase_v1")
        r = self.losses(d, f)
        self.assertEqual((r["alu"], r["aluRx"]), (3, 7))
        self.assertEqual((r["fer"], r["ferRx"]), (2, 11))
        self.assertEqual(r["src"]["alu"], "TX 解析 Peddy")
        self.assertEqual(r["src"]["aluRx"], "RX 解析 Peddy")
        self.assertEqual(r["src"]["fer"], "TX 解析 Pcore")
        self.assertEqual(r["src"]["ferRx"], "RX 解析 Pcore")
        # 绝不能出现 32/2 或 (12+14)/4 的对半分摊值
        self.assertNotIn(16, (r["alu"], r["aluRx"]))
        self.assertNotIn(6.5, (r["fer"], r["ferRx"]))
        self.assertNotIn("对称分摊", " ".join(r["src"].values()))
        self.assertAlmostEqual(r["alu"] + r["aluRx"], 10)
        self.assertAlmostEqual(r["fer"] + r["ferRx"], 13)

    # ---- 3. 单侧缺失且解析值也不可用 -> 显式 null，build 抛错 ----
    def test_missing_side_evidence_is_explicit_null_not_zero(self):
        d = {"rxLinked": True, "aluOn": True, "ferOn": True, "Pcu": 2,
             "Pcore": 4}  # 无 Peddy
        f = fem(alu_loss_total=32)
        r = self.losses(d, f)
        self.assertIsNone(r["alu"])
        self.assertIsNone(r["aluRx"])
        self.assertEqual(r["src"]["alu"], "缺少有效损耗")
        self.assertEqual(r["src"]["aluRx"], "缺少有效损耗")
        with self.assertRaisesRegex(Exception, "缺少有效热源 alu"):
            self.ev("([d,L]) => WPTThermalPayload.build(d, L, {fullModel: true})",
                    [d, r])

    def test_one_side_missing_does_not_backfill_other_side(self):
        # TX 有显式分侧铝损，RX 缺失且无 Peddy -> RX 为 null；TX 不受影响
        d = {"rxLinked": True, "aluOn": True, "ferOn": True, "Pcu": 2,
             "Pcore": 4, "rx": {"Pcu": 5, "Pcore": 11}}
        f = fem(alu_loss_tx=1.5)
        r = self.losses(d, f)
        self.assertEqual(r["alu"], 1.5)
        self.assertIsNone(r["aluRx"])
        self.assertEqual(r["src"]["alu"], "2D TX 铝损")
        self.assertEqual(r["src"]["aluRx"], "缺少有效损耗")

    # ---- 4. 真实零与未安装 ----
    def test_true_zero_per_side_value_is_kept(self):
        d = {"rxLinked": True, "aluOn": True, "ferOn": True,
             "Pcu": 2, "Peddy": 3, "Pcore": 4}
        f = fem(alu_loss_tx=0, alu_loss_rx=2.5)
        r = self.losses(d, f)
        self.assertEqual(r["alu"], 0)
        self.assertEqual(r["src"]["alu"], "2D TX 铝损")
        self.assertEqual(r["aluRx"], 2.5)

    def test_off_layer_is_zero_even_when_total_exists(self):
        d = {"rxLinked": True, "aluOn": False, "ferOn": False,
             "Pcu": 2, "Peddy": 3, "Pcore": 4}
        f = fem(alu_loss_total=32, core_loss_total_range_W=[12, 14],
                ferrite_b_method="Mag_B_phase_v1", alu_loss_tx=9)
        r = self.losses(d, f)
        self.assertEqual((r["alu"], r["aluRx"], r["fer"], r["ferRx"]), (0, 0, 0, 0))
        for k in ("alu", "aluRx", "fer", "ferRx"):
            self.assertEqual(r["src"][k], "未安装")

    def test_rx_only_off_does_not_affect_tx(self):
        d = {"rxLinked": True, "aluOn": True, "ferOn": True,
             "Pcu": 2, "Peddy": 3, "Pcore": 4,
             "rx": {"Pcu": 5, "Peddy": 7, "Pcore": 11,
                    "aluOn": False, "ferOn": False}}
        r = self.losses(d, None)
        self.assertEqual((r["alu"], r["fer"]), (3, 4))
        self.assertEqual((r["aluRx"], r["ferRx"]), (0, 0))
        self.assertEqual(r["src"]["aluRx"], "未安装")
        self.assertEqual(r["src"]["ferRx"], "未安装")

    # ---- 5. 独立 RX 与半模型映射 ----
    def test_independent_rx_and_half_model_mapping(self):
        d = {"rxLinked": False, "aluOn": True, "ferOn": True,
             "Pcu": 2, "Peddy": 3, "Pcore": 4, "side": "both",
             "OD": 100, "ID": 50, "coilH": 2,
             "rx": {"Pcu": 5, "Peddy": 7, "Pcore": 11,
                    "aluOn": True, "ferOn": True,
                    "OD": 80, "ID": 40, "coilH": 1.5}}
        r = self.losses(d, None)
        self.assertEqual((r["coil"], r["alu"], r["fer"]), (2, 3, 4))
        self.assertEqual((r["coilRx"], r["aluRx"], r["ferRx"]), (5, 7, 11))

        full = self.ev("([d,L]) => WPTThermalPayload.build(d, L, {fullModel: true})",
                       [d, r])
        self.assertEqual((full["loss_coil"], full["loss_coil_rx"]), (2, 5))
        self.assertEqual((full["loss_alu"], full["loss_alu_rx"]), (3, 7))
        self.assertEqual((full["loss_fer"], full["loss_fer_rx"]), (4, 11))
        self.assertEqual(full["modelSide"], "both")
        self.assertEqual(full["rx"]["OD"], 80)

        d_rx = dict(d, side="rx")
        half = self.ev("([d,L]) => WPTThermalPayload.build(d, L, {fullModel: false})",
                       [d_rx, r])
        self.assertEqual(half["modelSide"], "rx")
        self.assertIsNone(half["rx"])
        self.assertEqual((half["loss_coil"], half["loss_alu"], half["loss_fer"]),
                         (5, 7, 11))
        self.assertEqual(half["loss_src"]["coil"], "RX 解析 Pcu")
        self.assertEqual(half["loss_src"]["alu"], "RX 解析 Peddy")
        self.assertEqual(half["loss_src"]["fer"], "RX 解析 Pcore")
        self.assertEqual(half["OD"], 80)

        d_tx = dict(d, side="tx")
        half_tx = self.ev("([d,L]) => WPTThermalPayload.build(d, L, {fullModel: false})",
                          [d_tx, r])
        self.assertEqual(half_tx["modelSide"], "tx")
        self.assertEqual((half_tx["loss_coil"], half_tx["loss_alu"], half_tx["loss_fer"]),
                         (2, 3, 4))

    # ---- 6. 单位与不重复计算（W 值） ----
    def test_units_watts_and_no_double_counting(self):
        # 分侧铜损与铝损都是 W；total 只是合计，不能当每侧值再进 build。
        d = {"rxLinked": True, "aluOn": True, "ferOn": True,
             "Pcu": 1, "Peddy": 2, "Pcore": 3}
        f = fem(stranded_loss_tx=1.2, stranded_loss_rx=0.8,
                alu_loss_tx=0.5, alu_loss_rx=1.5, alu_loss_total=2.0)
        r = self.losses(d, f)
        self.assertAlmostEqual(r["coil"] + r["coilRx"], 2.0)
        self.assertAlmostEqual(r["alu"] + r["aluRx"], 2.0)  # 分侧和 = 总量，不是 2.0+2.0
        self.assertAlmostEqual(r["alu"] + r["aluRx"] + r["coil"] + r["coilRx"], 4.0)
        full = self.ev("([d,L]) => WPTThermalPayload.build(d, L, {fullModel: true})",
                       [d, r])
        self.assertAlmostEqual(full["loss_alu"], 0.5)
        self.assertAlmostEqual(full["loss_alu_rx"], 1.5)
        self.assertAlmostEqual(full["loss_coil"], 1.2)
        self.assertAlmostEqual(full["loss_coil_rx"], 0.8)


if __name__ == "__main__":
    unittest.main(verbosity=2)
