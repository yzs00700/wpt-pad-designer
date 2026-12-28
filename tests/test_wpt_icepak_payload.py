# -*- coding: utf-8 -*-
"""Wiring tests for solve_payload without launching AEDT.

pyAEDT is imported at module level by wpt_icepak_thermal, so this test installs
a minimal fake ``ansys.aedt.core`` module.  The actual Icepak solve functions
are replaced, which lets the test inspect the model spec and returned evidence.
"""
from __future__ import annotations

import sys
import types
import unittest
from unittest import mock

if "ansys" not in sys.modules:
    ansys = types.ModuleType("ansys")
    aedt = types.ModuleType("ansys.aedt")
    core = types.ModuleType("ansys.aedt.core")
    core.Icepak = object
    ansys.aedt = aedt
    aedt.core = core
    sys.modules["ansys"] = ansys
    sys.modules["ansys.aedt"] = aedt
    sys.modules["ansys.aedt.core"] = core

import wpt_icepak_thermal as thermal  # noqa: E402


def payload(**overrides):
    q = {
        "ambient": 25,
        "loss_coil": 12.4,
        "loss_coil_rx": 10.1,
        "loss_alu": 1.0,
        "loss_fer": 2.0,
        "label": "unit",
    }
    q.update(overrides)
    return q


class SolvePayloadZeroTests(unittest.TestCase):
    def test_zero_values_and_off_layers_reach_the_solver(self):
        with mock.patch.object(thermal, "solve_case", return_value={"hottest_C": 30.0}):
            r = thermal.solve_payload(payload(
                ambient=0, ins=0, tim=0, tf=0, ta=0,
                insOn=False, timOn=False, ferOn=False, aluOn=False))
        self.assertEqual(thermal.AMBIENT_C, 0.0)
        self.assertEqual(thermal.GEOM["pi_t"], 0.0)
        self.assertEqual(thermal.GEOM["tim_t"], 0.0)
        self.assertEqual(thermal.GEOM["fer_t"], 0.0)
        self.assertEqual(thermal.GEOM["alu_t"], 0.0)
        self.assertEqual(thermal.LOSSES["aluminum_both_W"], 0.0)
        self.assertEqual(thermal.LOSSES["core_both_range_W"], [0.0, 0.0])
        self.assertEqual(r["input_snapshot"]["ambient"], 0)
        for name in ("ins", "tim", "fer", "alu"):
            self.assertFalse(r["layers"][name]["on"], name)
            self.assertEqual(r["layers"][name]["model_thickness_mm"], 0.0, name)

    def test_negative_ambient_is_not_replaced(self):
        with mock.patch.object(thermal, "solve_case", return_value={"hottest_C": 5.0}):
            thermal.solve_payload(payload(ambient=-10))
        self.assertEqual(thermal.AMBIENT_C, -10.0)


class SolvePayloadCoolingTests(unittest.TestCase):
    def test_active_cooling_hEff_enters_the_htc_boundary(self):
        with mock.patch.object(thermal, "solve_case", return_value={"hottest_C": 30.0}) as sc:
            r = thermal.solve_payload(payload(
                cool="active", fan="6015", fanQ=60, hEff=35.5,
                baseHtc=10, areaFactor=2.83))
        self.assertEqual(sc.call_args.args[1], 4.0)
        self.assertAlmostEqual(thermal.BASE_HTC, 35.5)
        self.assertAlmostEqual(thermal.HTC_CONV, 35.5 * 2.83)
        self.assertEqual(r["htc_source"], "hEff-analytical")
        self.assertEqual(r["htc_status"], "NOT_VERIFIED")
        self.assertEqual(r["cool"], "active")
        self.assertEqual(r["fan"], "6015")
        self.assertEqual(r["fanQ_m3h"], 60.0)

    def test_fan_flow_changes_the_effective_htc(self):
        with mock.patch.object(thermal, "solve_case", return_value={"hottest_C": 30.0}):
            low = thermal.solve_payload(payload(cool="active", fanQ=17, hEff=10.0))
            low_htc = low["htc_convection_W_m2K"]
            high = thermal.solve_payload(payload(cool="active", fanQ=85, hEff=40.0))
        self.assertLess(low_htc, high["htc_convection_W_m2K"])

    def test_passive_uses_baseHtc_not_page_hEff(self):
        with mock.patch.object(thermal, "solve_case", return_value={"hottest_C": 30.0}):
            r = thermal.solve_payload(payload(
                cool="passive", hEff=40.0, baseHtc=10, areaFactor=2.83))
        self.assertAlmostEqual(thermal.BASE_HTC, 10.0)
        self.assertEqual(r["htc_source"], "baseHtc-passive")

    def test_plate_aluminum_drops_area_gain(self):
        with mock.patch.object(thermal, "solve_case", return_value={"hottest_C": 30.0}):
            r = thermal.solve_payload(payload(
                aluType="plate", areaFactor=2.83, baseHtc=10))
        self.assertAlmostEqual(thermal.AREA_FACTOR, 1.0)
        self.assertAlmostEqual(thermal.HTC_CONV, 10.0)
        self.assertEqual(r["alu_type"], "plate")


class SolvePayloadGeometryTests(unittest.TestCase):
    def test_split_stack_extent_gap_material_and_zero_watts(self):
        q = payload(fullModel=1, gap=43, shape="circ", OD=200, ID=96, coilH=4,
                    rx=dict(shape="circ", OD=150, ID=70, coilH=3, ferShape="square",
                            DferL=180, Dfer=164, tf=2, fer_k=4.5, aluOn=False, gap=12),
                    loss_coil_rx=0, loss_fer_rx=0, loss_alu_rx=0.2)
        with mock.patch.object(thermal, "solve_case_full", return_value={}) as solve:
            result = thermal.solve_payload(q)
        tx = solve.call_args.args[1]
        rx = tx["rx"]
        self.assertEqual(tx["losses"]["coil_rx_W"], 0)
        self.assertEqual(rx["losses"]["core_both_range_W"], [0, 0])
        self.assertEqual(rx["losses"]["aluminum_both_W"], 0)
        self.assertEqual(result["sides"]["rx"]["materials"]["fer"]["k_W_mK"], 4.5)
        self.assertEqual(rx["geometry"]["gap"], 43)
        self.assertEqual(result["sides"]["tx"]["geometry"]["OD"], 200)
        def solid(mdl, name, *args):
            return types.SimpleNamespace(name=name)
        with mock.patch.object(thermal, "_coil", side_effect=solid), \
             mock.patch.object(thermal, "_plate", side_effect=solid), \
             mock.patch.object(thermal, "add_material"):
            ipk = mock.Mock()
            _, a, end = thermal._build_stack(ipk, tx, "TX", 0, "wire")
            objects, b, _ = thermal._build_stack(ipk, rx, "RX", end + 43, "wire")
        self.assertEqual(a[-1]["size_mm"], [200, 200, 4])
        self.assertEqual(b[0]["size_mm"], [150, 150, 3])
        self.assertEqual(b[0]["z_mm"][0] - a[-1]["z_mm"][1], 43)
        self.assertEqual(b[2]["size_mm"], [180, 164, 2])
        self.assertNotIn("alu", objects)

    def test_reject_incomplete_split_before_icepak(self):
        for rx in ({}, {"shape":"circ", "OD":100, "ID":110, "coilH":2},
                   {"shape":"rect","coilH":2}):
            with self.assertRaisesRegex(ValueError, "rx"):
                thermal.solve_payload(payload(fullModel=1, rx=rx))

    def test_square_coil_uses_rectangular_ring_and_reports_note(self):
        with mock.patch.object(thermal, "solve_case", return_value={"hottest_C": 30.0}):
            r = thermal.solve_payload(payload(
                shape="sq", geomLout=250, geomWout=250, geomLin=100, geomWin=100))
        self.assertEqual(thermal.GEOM["coil_lout"], 250.0)
        self.assertEqual(thermal.GEOM["coil_lin"], 100.0)
        self.assertEqual(r["geometry_mode"], "as-drawn-shape")
        self.assertEqual(r["coil_shape"], "sq")
        self.assertIn("实体方环", r["thermal_note"])
        self.assertEqual(r["geometry_build"]["coil_build"], "rect-ring")
        self.assertEqual(r["geometry_build"]["coil_source_outer_mm"], [250.0, 250.0])

    def test_circular_geometry_has_no_rectangular_note(self):
        with mock.patch.object(thermal, "solve_case", return_value={"hottest_C": 30.0}):
            r = thermal.solve_payload(payload(shape="circ", OD=250, ID=120))
        self.assertEqual(r["geometry_mode"], "as-drawn-circle")
        self.assertIn("圆形实际尺寸", r["thermal_note"])
        self.assertNotIn("实体方环", r["thermal_note"])


class SolvePayloadDispatchTests(unittest.TestCase):
    def test_full_model_flag_dispatches_to_full_solver(self):
        with mock.patch.object(thermal, "solve_case_full", return_value={"hottest_C": 30.0}) as full:
            r = thermal.solve_payload(payload(fullModel=1, label="full_unit"))
        full.assert_called_once()
        self.assertEqual(full.call_args.args[0], "full_unit")
        self.assertTrue(r["full_model"])

    def test_result_carries_htc_and_snapshot_evidence(self):
        with mock.patch.object(thermal, "solve_case",
                               return_value={"hottest_C": 30.0, "objects": ["Coil", "Ferrite"]}):
            r = thermal.solve_payload(payload())
        for key in ("htc", "htc_source", "htc_status", "layers", "input_snapshot", "objects"):
            self.assertIn(key, r)
        self.assertEqual(r["objects"], ["Coil", "Ferrite"])
        self.assertEqual(r["htc"]["status"], "NOT_VERIFIED")


if __name__ == "__main__":
    unittest.main(verbosity=2)
