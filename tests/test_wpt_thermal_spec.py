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

    def test_square_ferrite_uses_physical_box_dimensions(self):
        s = spec.build_thermal_spec(base(ferShape="square", Dfer=300, Dalu=291, timD=291))
        self.assertEqual(s["geometry"]["Dfer"], 300)
        self.assertEqual(s["geometry"]["Dalu"], 291)
        self.assertEqual(s["geometry"]["timD"], 291)
        self.assertEqual(s["geometry"]["ferShape"], "square")
        self.assertEqual(s["geometry_mode"], "as-drawn-shape")
        self.assertEqual(s["geometry_build"]["plate_build"], "box")
        self.assertIn("实体方板", s["geometry_note"])


class ThermalSpecGeometryTests(unittest.TestCase):
    def test_circular_coil_stays_as_drawn(self):
        s = spec.build_thermal_spec(base(shape="circ", OD=250, ID=120))
        self.assertEqual(s["geometry_mode"], "as-drawn-circle")
        self.assertEqual(s["coil_shape"], "circ")
        self.assertAlmostEqual(s["geometry"]["OD"], 250.0)
        self.assertAlmostEqual(s["geometry"]["ID"], 120.0)
        self.assertEqual(s["geometry_build"]["coil_build"], "cylinder-ring")
        self.assertIn("圆形实际尺寸", s["geometry_note"])

    def test_square_coil_uses_rectangular_ring(self):
        s = spec.build_thermal_spec(base(
            shape="sq", geomLout=250, geomWout=250, geomLin=100, geomWin=100))
        od, id_ = s["geometry"]["OD"], s["geometry"]["ID"]
        self.assertAlmostEqual(math.pi / 4.0 * (od * od - id_ * id_),
                               250 * 250 - 100 * 100, places=3)
        self.assertEqual(s["geometry"]["coil_lout"], 250.0)
        self.assertEqual(s["geometry"]["coil_lin"], 100.0)
        self.assertEqual(s["geometry_build"]["coil_shape"], "sq")
        self.assertEqual(s["geometry_build"]["coil_build"], "rect-ring")
        self.assertEqual(s["geometry_build"]["coil_source_outer_mm"], [250.0, 250.0])
        self.assertEqual(s["geometry_mode"], "as-drawn-shape")
        self.assertIn("实体方环", s["geometry_note"])

    def test_rect_coil_uses_rectangular_ring(self):
        s = spec.build_thermal_spec(base(
            shape="rect", geomLout=300, geomWout=200, geomLin=150, geomWin=100))
        od, id_ = s["geometry"]["OD"], s["geometry"]["ID"]
        self.assertAlmostEqual(math.pi / 4.0 * (od * od - id_ * id_),
                               300 * 200 - 150 * 100, places=3)
        self.assertEqual(s["geometry"]["coil_lout"], 300.0)
        self.assertEqual(s["geometry"]["coil_wout"], 200.0)
        self.assertEqual(s["geometry_build"]["coil_build"], "rect-ring")
        self.assertEqual(s["geometry_build"]["coil_source_outer_mm"], [300.0, 200.0])

    def test_rect_requires_both_outer_dimensions(self):
        with self.assertRaises(ValueError):
            spec.build_thermal_spec(base(shape="rect", geomLout=300))

    def test_square_rejects_mismatched_outer_dimensions(self):
        with self.assertRaises(ValueError):
            spec.build_thermal_spec(base(shape="sq", geomLout=300, geomWout=200))

    def test_inner_window_must_be_inside_outer_envelope(self):
        with self.assertRaises(ValueError):
            spec.build_thermal_spec(base(shape="sq", geomLout=250, geomWout=250,
                                         geomLin=250, geomWin=100))

    def test_legacy_square_without_geom_dims_is_marked_fallback(self):
        s = spec.build_thermal_spec(base(shape="sq", OD=250, ID=100))
        self.assertIsNotNone(s["geometry_fallback"])
        self.assertIn("OD/ID used", s["geometry_fallback"])
        self.assertAlmostEqual(s["geometry"]["OD"], 250 * math.sqrt(4.0 / math.pi))

    def test_invalid_shape_is_rejected(self):
        with self.assertRaises(ValueError):
            spec.build_thermal_spec(base(shape="triangle"))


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


CUSTOM_MATERIALS = {
    "fer_k": 3.3, "fer_rho": 4900, "fer_cp": 800,
    "alu_k": 200, "alu_rho": 2600, "alu_cp": 880,
    "ins_k": 0.25, "ins_rho": 1300, "ins_cp": 1000,
    "tim_k": 3.0, "tim_rho": 2400, "tim_cp": 950,
    "shell_k": 0.2, "shell_rho": 1700, "shell_cp": 1100,
}


class ThermalMaterialFieldTests(unittest.TestCase):
    """Five-class material fields (fer / alu / ins / tim / shell) reach the spec."""

    def test_default_material_records_match_built_in_values(self):
        s = spec.build_thermal_spec(base())
        fer, alu, ins = s["fer_thermal"], s["alu_thermal"], s["ins_thermal"]
        tim, shell = s["tim_thermal"], s["shell_thermal"]
        self.assertEqual((fer["k_W_mK"], fer["rho_kg_m3"], fer["cp_J_kgK"]), (4.0, 4800.0, 750.0))
        self.assertEqual((alu["k_W_mK"], alu["rho_kg_m3"], alu["cp_J_kgK"]), (167.0, 2700.0, 900.0))
        self.assertEqual((ins["k_W_mK"], ins["rho_kg_m3"], ins["cp_J_kgK"]), (0.20, 1420.0, 1090.0))
        self.assertEqual((tim["k_W_mK"], tim["rho_kg_m3"], tim["cp_J_kgK"]), (1.5, 2500.0, 1000.0))
        self.assertEqual((shell["k_W_mK"], shell["rho_kg_m3"], shell["cp_J_kgK"]), (0.30, 1850.0, 1200.0))

    def test_tim_k_only_applies_to_both_records(self):
        s = spec.build_thermal_spec(base(tim_k=2.2))
        self.assertEqual(s["tim_thermal"]["k_W_mK"], 2.2)
        self.assertEqual(s["tim_k_W_mK"], 2.2)

    def test_timK_and_tim_k_equal_values_are_accepted(self):
        s = spec.build_thermal_spec(base(tim_k=2.2, timK=2.2))
        self.assertEqual(s["tim_thermal"]["k_W_mK"], 2.2)
        self.assertEqual(s["tim_k_W_mK"], 2.2)

    def test_custom_values_flow_into_all_five_classes(self):
        s = spec.build_thermal_spec(base(**CUSTOM_MATERIALS))
        self.assertEqual(s["fer_thermal"]["k_W_mK"], 3.3)
        self.assertEqual(s["fer_thermal"]["rho_kg_m3"], 4900.0)
        self.assertEqual(s["alu_thermal"]["k_W_mK"], 200.0)
        self.assertEqual(s["ins_thermal"]["k_W_mK"], 0.25)
        self.assertEqual(s["tim_thermal"]["k_W_mK"], 3.0)
        self.assertEqual(s["shell_thermal"]["k_W_mK"], 0.2)
        self.assertEqual(s["shell_thermal"]["cp_J_kgK"], 1100.0)

    def test_missing_material_fields_fall_back_to_defaults(self):
        partial = dict(CUSTOM_MATERIALS)
        for key in ("fer_rho", "alu_cp", "shell_k"):
            partial.pop(key)
        s = spec.build_thermal_spec(base(**partial))
        self.assertEqual(s["fer_thermal"]["rho_kg_m3"], 4800.0)
        self.assertEqual(s["alu_thermal"]["cp_J_kgK"], 900.0)
        self.assertEqual(s["shell_thermal"]["k_W_mK"], 0.30)

    def test_bad_material_values_rejected_with_field_name(self):
        for key in ("fer_k", "alu_k", "ins_k", "tim_k", "shell_k"):
            for bad in (0, -1, float("nan"), float("inf")):
                with self.assertRaises(ValueError, msg="%s=%r" % (key, bad)) as ctx:
                    spec.build_thermal_spec(base(**{key: bad}))
                self.assertIn(key, str(ctx.exception))

    def test_shell_is_report_only_not_an_icepak_layer(self):
        s = spec.build_thermal_spec(base(**CUSTOM_MATERIALS))
        self.assertIn("shell_thermal", s)
        self.assertNotIn("shell", s["layers"])
        src = (HERE / "wpt_icepak_thermal.py").read_text(encoding="utf-8")
        # the only Icepak reference is the material-name map; a new shell geometry must
        # be a deliberate change that updates this count
        self.assertEqual(src.lower().count("shell"), 2)

    def test_timK_and_tim_k_conflict_is_rejected(self):
        # The two historical keys must agree; otherwise the material record and
        # the Icepak material would silently use different conductivities.
        with self.assertRaises(ValueError) as ctx:
            spec.build_thermal_spec(base(tim_k=3.0, timK=1.5))
        message = str(ctx.exception)
        self.assertIn("timK", message)
        self.assertIn("tim_k", message)
        self.assertIn("不一致", message)


if __name__ == "__main__":
    unittest.main(verbosity=2)
