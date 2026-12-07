# -*- coding: utf-8 -*-
"""P0-1/P0-2 thermal payload tests. No AEDT import."""
from __future__ import annotations

import copy
import math
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import wpt_thermal_spec as spec  # noqa: E402


def base(**overrides):
    q = {
        "ambient": 25,
        "loss_coil": 12.4,
        "loss_coil_rx": 10.1,
        "loss_alu": 1.0,
        "loss_fer": 2.0,
    }
    q.update(overrides)
    return q


class ThermalSpecZeroValueTests(unittest.TestCase):
    def test_zero_ambient_and_zero_thicknesses_are_preserved(self):
        s = spec.build_thermal_spec(base(ambient=0, ins=0, tim=0, tf=0, ta=0))
        self.assertEqual(s["ambient_C"], 0.0)
        self.assertEqual(s["geometry"]["ins_t"], 0.0)
        self.assertEqual(s["geometry"]["tim_t"], 0.0)
        self.assertEqual(s["geometry"]["fer_t"], 0.0)
        self.assertEqual(s["geometry"]["alu_t"], 0.0)
        self.assertEqual(s["input_snapshot"]["ambient"], 0)
        self.assertEqual(s["input_snapshot"]["ins"], 0)
        for name in ("ins", "tim", "fer", "alu"):
            self.assertFalse(s["layers"][name]["on"], name)
            self.assertEqual(s["layers"][name]["model_thickness_mm"], 0.0, name)

    def test_negative_ambient_is_allowed(self):
        s = spec.build_thermal_spec(base(ambient=-10))
        self.assertEqual(s["ambient_C"], -10.0)

    def test_missing_values_use_documented_defaults(self):
        s = spec.build_thermal_spec(base())
        self.assertEqual(s["ambient_C"], 25.0)
        self.assertEqual(s["geometry"]["ins_t"], 0.25)
        self.assertEqual(s["geometry"]["tim_t"], 0.5)
        self.assertEqual(s["geometry"]["fer_t"], 3.0)
        self.assertEqual(s["geometry"]["alu_t"], 3.0)
        for name in ("ins", "tim", "fer", "alu"):
            self.assertTrue(s["layers"][name]["on"], name)

    def test_zero_losses_are_not_backfilled(self):
        s = spec.build_thermal_spec(base(loss_coil=0, loss_coil_rx=0, loss_alu=0, loss_fer=0))
        self.assertEqual(s["losses"]["coil_tx_W"], 0.0)
        self.assertEqual(s["losses"]["coil_rx_W"], 0.0)
        self.assertEqual(s["losses"]["aluminum_both_W"], 0.0)
        self.assertEqual(s["losses"]["core_both_range_W"], [0.0, 0.0])


class ThermalSpecLayerTests(unittest.TestCase):
    def test_layer_flags_off_remove_objects_but_keep_input_thickness(self):
        s = spec.build_thermal_spec(base(insOn=False, timOn=False, ferOn=False, aluOn=False))
        for name, thickness in (("ins", 0.25), ("tim", 0.5), ("fer", 3.0), ("alu", 3.0)):
            layer = s["layers"][name]
            self.assertFalse(layer["on"], name)
            self.assertFalse(layer["requested_on"], name)
            self.assertEqual(layer["thickness_mm"], thickness, name)
            self.assertEqual(layer["model_thickness_mm"], 0.0, name)
        self.assertEqual(s["losses"]["aluminum_both_W"], 0.0)
        self.assertEqual(s["losses"]["core_both_range_W"], [0.0, 0.0])

    def test_zero_thickness_layer_is_inactive_even_when_flag_on(self):
        s = spec.build_thermal_spec(base(tim=0, timOn=True))
        layer = s["layers"]["tim"]
        self.assertTrue(layer["requested_on"])
        self.assertFalse(layer["on"])
        self.assertEqual(layer["reason"], "zero thickness")

    def test_each_layer_switch_is_independent(self):
        for name in ("ins", "tim", "fer", "alu"):
            s = spec.build_thermal_spec(base(**{name + "On": False}))
            for other in ("ins", "tim", "fer", "alu"):
                self.assertEqual(s["layers"][other]["on"], other != name, (name, other))

    def test_square_equivalence_is_reported(self):
        s = spec.build_thermal_spec(base(ferShape="square", Dfer=300, Dalu=291, timD=291))
        eq = math.sqrt(4.0 / math.pi)
        self.assertAlmostEqual(s["geometry"]["Dfer"], 300 * eq, places=6)
        self.assertAlmostEqual(s["geometry"]["Dalu"], 291 * eq, places=6)
        self.assertAlmostEqual(s["geometry"]["timD"], 291 * eq, places=6)


class ThermalSpecCoolingTests(unittest.TestCase):
    def test_active_cooling_uses_page_hEff(self):
        s = spec.build_thermal_spec(base(
            cool="active", fan="6015", fanQ=60, hEff=35.5, baseHtc=10, areaFactor=2.83))
        self.assertEqual(s["cool"], "active")
        self.assertEqual(s["fan"], "6015")
        self.assertEqual(s["fanQ_m3h"], 60.0)
        self.assertEqual(s["hEff_W_m2K"], 35.5)
        self.assertEqual(s["base_htc_W_m2K"], 35.5)
        self.assertEqual(s["htc_source"], "hEff-analytical")
        self.assertEqual(s["htc_status"], "NOT_VERIFIED")
        self.assertAlmostEqual(s["htc"]["convection_W_m2K"], 35.5 * 2.83, places=6)

    def test_active_without_hEff_is_explicitly_unverified(self):
        s = spec.build_thermal_spec(base(cool="active", fanQ=60, baseHtc=10))
        self.assertEqual(s["base_htc_W_m2K"], 10.0)
        self.assertEqual(s["htc_source"], "active-no-hEff")
        self.assertEqual(s["htc_status"], "NOT_VERIFIED")

    def test_passive_keeps_base_htc_and_ignores_hEff(self):
        s = spec.build_thermal_spec(base(cool="passive", hEff=40, baseHtc=10))
        self.assertEqual(s["base_htc_W_m2K"], 10.0)
        self.assertEqual(s["htc_source"], "baseHtc-passive")

    def test_plate_aluminum_forces_area_factor_one(self):
        s = spec.build_thermal_spec(base(aluType="plate", areaFactor=2.83))
        self.assertEqual(s["alu_type"], "plate")
        self.assertEqual(s["area_factor"], 1.0)
        self.assertEqual(s["htc"]["convection_W_m2K"], s["base_htc_W_m2K"])

    def test_calibrated_htc_is_marked_calibrated(self):
        s = spec.build_thermal_spec(base(cool="active", hEff=35.5, htcCalibrated=True))
        self.assertEqual(s["htc_status"], "CALIBRATED")

    def test_contact_resistance_zero_is_preserved(self):
        s = spec.build_thermal_spec(base(contactR=0))
        self.assertEqual(s["contact_R_m2K_W"], 0.0)
        self.assertEqual(s["htc"]["effective_W_m2K"], s["htc"]["convection_W_m2K"])


class ThermalSpecValidationTests(unittest.TestCase):
    def test_non_mapping_is_rejected(self):
        with self.assertRaises(TypeError):
            spec.build_thermal_spec([])

    def test_nan_and_infinity_are_rejected(self):
        for key, value in (("ambient", float("nan")), ("hEff", float("inf")), ("OD", float("nan"))):
            with self.assertRaises(ValueError, msg=key):
                spec.build_thermal_spec(base(**{key: value}))

    def test_invalid_dimensions_are_rejected(self):
        for key, value in (("OD", 0), ("OD", -1), ("ta", -1), ("ins", -0.1), ("gap", -1)):
            with self.assertRaises(ValueError, msg=key):
                spec.build_thermal_spec(base(**{key: value}))

    def test_invalid_htc_and_area_factor_are_rejected(self):
        for key, value in (("baseHtc", 0), ("hEff", 0), ("areaFactor", 0)):
            with self.assertRaises(ValueError, msg=key):
                spec.build_thermal_spec(base(**{key: value}))

    def test_snapshot_is_a_copy(self):
        q = base(ambient=0)
        s = spec.build_thermal_spec(q)
        q["ambient"] = 99
        self.assertEqual(s["input_snapshot"]["ambient"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
