# -*- coding: utf-8 -*-
"""WPT Pad stage5-B: per-side heat-source contract tests (no AEDT, no solver).

Covers the full chain from payload -> wpt_thermal_spec normalization -> the
real wpt_icepak_thermal.solve_case_full object assignment and losses_W, using
a fake pyAEDT ``ansys.aedt.core`` module.  Also pins the old-format
(legacy-symmetric) contract, the modern per-side missing-heat errors, the
half-model loss_provenance side, and the sides.rx.losses semantics.
"""
from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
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

import wpt_thermal_spec as spec  # noqa: E402
import wpt_icepak_thermal as thermal  # noqa: E402


def repro(**overrides):
    """The linked-geometry, per-side-heat reproduction load (5/9/7 W RX)."""
    q = dict(
        fullModel=1, OD=200, ID=96, gap=30, ferOn=True, aluOn=True, tf=3, ta=2,
        loss_coil=4, loss_coil_rx=5, loss_fer=2, loss_fer_rx=9,
        loss_alu=1, loss_alu_rx=7,
    )
    q.update(overrides)
    return q


# ---------------------------------------------------------------------------
# Fake pyAEDT Icepak: records every assign_solid_block watts value.
# ---------------------------------------------------------------------------

class _FakeFace:
    def __init__(self, z, face_id):
        self.center = (0.0, 0.0, z)
        self.id = face_id


class _FakeRegion:
    def __init__(self):
        self.bounding_box = [0, 0, 0, 10, 10, 100]
        self.faces = [_FakeFace(0.0, 1), _FakeFace(100.0, 2)]


class _FakeModeler:
    def __init__(self):
        self.model_units = "mm"
        self._region = _FakeRegion()
        self.calls = []

    def change_region_padding(self, *a, **k):
        return True

    def __getitem__(self, key):
        if key == "Region":
            return self._region
        raise KeyError(key)

    def create_cylinder(self, *a, **k):
        return types.SimpleNamespace(name=k.get("name"))

    def create_box(self, *a, **k):
        return types.SimpleNamespace(name=k.get("name"))


class _FakeSetup:
    def __init__(self):
        self.props = {}

    def update(self):
        return True


class _FakePost:
    def get_temperature_extremum(self, **k):
        return (None, 50.0)


class FakeIcepak:
    """Minimal stand-in for the pyAEDT Icepak object used by solve_case_full."""

    instances = []

    def __init__(self, *a, **k):
        self.modeler = _FakeModeler()
        self.problem_type = None
        self.assignments = []          # (name, watts_string)
        self._solid_blocks = []
        self.post = _FakePost()
        self.existing_analysis_sweeps = ["SteadyState : 1"]
        FakeIcepak.instances.append(self)

    def edit_design_settings(self, **k):
        return True

    def assign_solid_block(self, name, watts, boundary_name=None, **k):
        self.assignments.append((name, watts))
        self._solid_blocks.append(name)
        return True

    def assign_stationary_wall_with_htc(self, ids, name=None, **k):
        return True

    def globalMeshSettings(self, *a, **k):
        return True

    def create_setup(self, *a, **k):
        return _FakeSetup()

    def validate_simple(self, log_file):
        return 1

    def analyze_setup(self, *a, **k):
        return True

    def save_project(self):
        return True

    def release_desktop(self, **k):
        return True


def _solid(mdl, name, *a, **k):
    return types.SimpleNamespace(name=name)


def run_full(payload):
    """Drive the real solve_case_full via solve_payload with a fake Icepak."""
    FakeIcepak.instances.clear()
    with mock.patch.object(thermal, "Icepak", FakeIcepak), \
         mock.patch.object(thermal, "add_material", lambda *a, **k: "mat"), \
         mock.patch.object(thermal, "_coil", side_effect=_solid), \
         mock.patch.object(thermal, "_plate", side_effect=_solid), \
         mock.patch.object(thermal, "export_temperature_image",
                           lambda *a, **k: (None, None, None)):
        result = thermal.solve_payload(payload)
    return result, FakeIcepak.instances[-1]


def watts_map(ipk):
    return {name: watts for name, watts in ipk.assignments}


HEAT_OBJECTS = ("Coil_TX", "Ferrite_TX", "AluminumPlate_TX",
                "Coil_RX", "Ferrite_RX", "AluminumPlate_RX")


class WallEnhancementTests(unittest.TestCase):
    def test_uninstalled_or_bare_layers_have_no_fin_gain(self):
        for changes in (dict(aluOn=False), dict(ta=0), dict(finH=0), dict(aluType="plate")):
            for factor in ({}, {"areaFactor": 2.83}):
                with self.subTest(changes=changes, factor=factor):
                    q = repro(baseHtc=10, contactR=0.01, **changes, **factor)
                    s = spec.build_thermal_spec(q)
                    self.assertEqual(s["area_factor"], 1)
                    self.assertEqual(s["htc"]["convection_W_m2K"], 10)
                    self.assertAlmostEqual(s["effective_htc_W_m2K"], 1 / 0.11)
                    if factor:
                        self.assertEqual(s["input_snapshot"]["areaFactor"], 2.83)

    def test_split_wall_gain_is_side_specific(self):
        for tx_on in (True, False):
            rx = dict(shape="rect", geomLout=162, geomWout=124, geomLin=98, geomWin=60,
                      coilH=3, aluOn=not tx_on, aluType="heatsink", finH=15, areaFactor=2)
            q = repro(aluOn=tx_on, rx=rx, baseHtc=10, areaFactor=2.83, contactR=0)
            with mock.patch.object(FakeIcepak, "assign_stationary_wall_with_htc",
                                   return_value=True) as walls:
                result, _ = run_full(q)
            assigned = {call.kwargs["name"]: call.kwargs["htc"] for call in walls.call_args_list}
            self.assertEqual(assigned, {
                "CabinetBottomHTC": ("28.3" if tx_on else "10") + "w_per_m2kel",
                "CabinetTopHTC": ("10" if tx_on else "20") + "w_per_m2kel",
            })
            self.assertEqual(result["sides"]["rx"]["htc"]["area_factor"], 1 if tx_on else 2)

    def test_disabled_half_model_uses_no_gain(self):
        q = repro(fullModel=0, modelSide="rx", aluOn=False, cool="active", hEff=30)
        self.assertEqual(spec.build_thermal_spec(q)["effective_htc_W_m2K"], 30)


class DesignValidationTests(unittest.TestCase):
    warning = "[warning] Warning - Boundary 'Loss_Ferrite_RX' and Boundary 'Loss_Coil_RX' overlap."

    def test_strict_settings_for_validation(self):
        with mock.patch.object(FakeIcepak, "edit_design_settings", return_value=True) as settings:
            result, _ = run_full(repro())
        self.assertEqual(settings.call_args.kwargs["check_level"], "Strict")
        self.assertIs(settings.call_args.kwargs["skip_intersection_checks"], False)
        self.assertIs(settings.call_args.kwargs["ignore_unclassified_objects"], False)
        self.assertEqual(result["mesh_evidence"]["validation_log_status"], "MISSING")
        self.assertEqual(result["signoff_status"], "NOT_VERIFIED")

    def test_settings_and_validation_failure_stop_before_analysis(self):
        for method, rc in (("edit_design_settings", False), ("validate_simple", 0),
                           ("validate_simple", 1.0), ("validate_simple", None)):
            with self.subTest(method=method, rc=rc), \
                    mock.patch.object(FakeIcepak, method, return_value=rc), \
                    mock.patch.object(FakeIcepak, "analyze_setup") as analyze:
                with self.assertRaises(RuntimeError):
                    run_full(repro())
                analyze.assert_not_called()

    def test_validation_file_only_warning_reaches_result(self):
        def log_only(path):
            Path(path).write_text(self.warning, encoding="utf8")
            return True
        with TemporaryDirectory() as tmp, mock.patch.object(thermal, "OUT", tmp), \
                mock.patch.object(FakeIcepak, "validate_simple", side_effect=log_only):
            r, _ = run_full(repro())
            ev = r["mesh_evidence"]
            self.assertTrue((Path(tmp) / ev["validation_log"]).is_file())
            self.assertEqual(ev["validation_log_status"], "OBSERVED")
            self.assertTrue(ev["boundary_overlap_warning"])
            self.assertEqual(ev["boundary_overlap_pairs"], [["Loss_Coil_RX", "Loss_Ferrite_RX"]])
            self.assertIn("识别到 1 组", r["thermal_note"])
            self.assertEqual(r["signoff_status"], "NOT_VERIFIED")

    def test_reversed_pairs_are_unique_and_missing_mesh_is_retained(self):
        with TemporaryDirectory() as tmp:
            ipk = mock.Mock()
            def validate(path):
                Path(path).write_text(self.warning, encoding="utf-16")
                return 1
            ipk.validate_simple.side_effect = validate
            ipk.odesktop.GetMessages.return_value = [
                "Boundary 'Loss_Coil_RX' and Boundary 'Loss_Ferrite_RX' overlap.",
                "'PI_TX': Object does not have mesh."]
            r = {"objects": ["PI_TX"], "thermal_note": ""}
            thermal._mesh_evidence(ipk, r, thermal._validate_design(ipk, Path(tmp) / "same.aedt"))
            self.assertEqual(len(r["mesh_evidence"]["boundary_overlap_pairs"]), 1)
            self.assertEqual(r["mesh_evidence"]["coverage"], "FAIL")
            self.assertEqual(r["mesh_evidence"]["unmeshed_objects"], ["PI_TX"])

    def test_no_reuse_of_previous_log(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "same.aedt"
            ipk = mock.Mock()
            ipk.validate_simple.return_value = True
            a = thermal._validate_design(ipk, p)
            (p.parent / a["file"]).write_text(self.warning)
            b = thermal._validate_design(ipk, p)
            self.assertNotEqual(a["file"], b["file"])
            self.assertEqual(b["status"], "MISSING")
            self.assertFalse(b["lines"])

    def test_skipped_checks_or_errors_stop_even_on_true(self):
        with TemporaryDirectory() as tmp, mock.patch.object(thermal, "OUT", tmp):
            for line in ("Skipped entity checks.", "Skipped intersection checks.", "[error] invalid"):
                def log(path):
                    Path(path).write_text(line)
                    return True
                with mock.patch.object(FakeIcepak, "validate_simple", side_effect=log), \
                        mock.patch.object(FakeIcepak, "analyze_setup") as analyze:
                    with self.assertRaises(RuntimeError):
                        run_full(repro())
                    analyze.assert_not_called()


class MeshEvidenceTests(unittest.TestCase):
    def read_messages(self, rows):
        ipk = mock.Mock()
        if isinstance(rows, Exception):
            ipk.odesktop.GetMessages.side_effect = rows
        else:
            ipk.odesktop.GetMessages.return_value = rows
        r = {"thermal_note": "诊断", "objects": ["PI_TX", "TIM_RX"], "signoff_status": "PASS"}
        thermal._mesh_evidence(ipk, r)
        self.assertEqual(r["signoff_status"], "NOT_VERIFIED")
        self.assertNotEqual(r["mesh_evidence"]["coverage"], "PASS")
        return r["mesh_evidence"]

    def test_single_multiline_message_never_loses_warning(self):
        ev = self.read_messages("'PI_TX': Object does not have mesh.\nBoundary 'TIM_RX' overlap")
        self.assertEqual(ev["unmeshed_objects"], ["PI_TX"])
        self.assertTrue(ev["boundary_overlap_warning"])
        self.assertEqual(ev["coverage"], "FAIL")

    def test_macro_error_is_visible(self):
        ev = self.read_messages("[error] Script macro error: Command is read only.")
        self.assertTrue(ev["macro_error"])
        self.assertEqual(ev["message_read_status"], "OBSERVED")
        self.assertEqual(ev["coverage"], "NOT_VERIFIED")

    def test_no_message_is_distinct_from_read_failure(self):
        for rows, expected in (([], "EMPTY"), (" ", "EMPTY"), (RuntimeError(), "ERROR"),
                               (None, "ERROR"), ([None], "INVALID")):
            ev = self.read_messages(rows)
            self.assertFalse(ev["messages_observed"])
            self.assertEqual(ev["message_read_status"], expected)

    def test_partial_read_retains_known_failure(self):
        def rows():
            yield "'TIM_RX': Object does not have mesh."
            raise RuntimeError()
        ev = self.read_messages(rows())
        self.assertEqual(ev["message_read_status"], "ERROR")
        self.assertEqual(ev["unmeshed_objects"], ["TIM_RX"])
        self.assertEqual(ev["coverage"], "FAIL")

    def test_unconfirmed_mesh_stops_before_solving(self):
        for value in (False, None):
            with mock.patch.object(FakeIcepak, "globalMeshSettings", return_value=value), \
                    mock.patch.object(FakeIcepak, "analyze_setup") as solve:
                with self.assertRaisesRegex(RuntimeError, "网格"):
                    run_full(repro())
                solve.assert_not_called()

    def test_mesh_exception_propagates(self):
        with mock.patch.object(FakeIcepak, "globalMeshSettings", side_effect=RuntimeError("mesh failed")):
            with self.assertRaisesRegex(RuntimeError, "mesh failed"):
                run_full(repro())

    def test_no_messages_is_not_evidence(self):
        r, _ = run_full(repro())
        self.assertEqual(r["signoff_status"], "NOT_VERIFIED")
        self.assertEqual(r["mesh_evidence"]["coverage"], "NOT_VERIFIED")
        self.assertFalse(r["mesh_evidence"]["messages_observed"])

    def test_missing_mesh_and_overlap_in_report(self):
        ipk = mock.Mock()
        ipk.odesktop.GetMessages.return_value = [
            "'PI_TX': Object does not have mesh.", "'TIM_RX': Object does not have mesh.",
            "Warning - Boundary 'A' and Boundary 'B' overlap."]
        r = {"thermal_note": "分侧", "objects": ["TIM_RX", "PI_TX"]}
        thermal._mesh_evidence(ipk, r)
        self.assertEqual(r["mesh_evidence"]["coverage"], "FAIL")
        self.assertEqual(r["mesh_evidence"]["unmeshed_objects"], ["PI_TX", "TIM_RX"])
        self.assertIn("PI_TX、TIM_RX", r["thermal_note"])
        self.assertIn("边界重叠", r["thermal_note"])
        self.assertEqual(r["signoff_status"], "NOT_VERIFIED")


class ReproLinkedPerSideHeatTests(unittest.TestCase):
    def test_repro_spec_splits_rx_heat_without_geometry_split(self):
        s = spec.build_thermal_spec(repro())
        self.assertFalse(s["rx_split"])
        self.assertTrue(s["rx_heat_split"])
        self.assertEqual(s["loss_mode"], "linked-geometry-per-side-heat")
        self.assertIn("rx", s)
        self.assertEqual(s["losses"]["coil_rx_W"], 5.0)
        self.assertEqual(s["losses"]["aluminum_both_W"], 8.0)
        self.assertEqual(s["losses"]["core_both_range_W"], [11.0, 11.0])
        rx = s["rx"]["losses"]
        self.assertEqual((rx["coil_W"], rx["fer_W"], rx["alu_W"]), (5.0, 9.0, 7.0))
        self.assertEqual(rx["aluminum_both_W"], 14.0)
        self.assertEqual(rx["core_both_range_W"], [18.0, 18.0])

    def test_repro_real_object_assignment_and_losses_W(self):
        result, ipk = run_full(repro())
        got = watts_map(ipk)
        self.assertEqual(got["Coil_TX"], "4W")
        self.assertEqual(got["Ferrite_TX"], "2W")
        self.assertEqual(got["AluminumPlate_TX"], "1W")
        self.assertEqual(got["Coil_RX"], "5W")
        self.assertEqual(got["Ferrite_RX"], "9W")
        self.assertEqual(got["AluminumPlate_RX"], "7W")
        # Non-heat layers are still assigned 0 W; only the six above are sources.
        self.assertEqual(got["PI_TX"], "0W")
        self.assertEqual(got["TIM_TX"], "0W")
        lw = result["losses_W"]
        self.assertEqual((lw["coil_tx"], lw["ferrite_tx"], lw["aluminum_tx"]), (4.0, 2.0, 1.0))
        self.assertEqual((lw["coil"], lw["ferrite"], lw["aluminum"]), (4.0, 2.0, 1.0))
        self.assertEqual((lw["coil_rx"], lw["ferrite_rx"], lw["aluminum_rx"]), (5.0, 9.0, 7.0))
        # Totals: coil 4+5, ferrite 2+9, aluminum 1+7; six source objects sum 28 W.
        self.assertEqual(lw["coil_tx"] + lw["coil_rx"], 9.0)
        self.assertEqual(lw["ferrite_tx"] + lw["ferrite_rx"], 11.0)
        self.assertEqual(lw["aluminum_tx"] + lw["aluminum_rx"], 8.0)
        self.assertEqual(sum(float(w.rstrip("W")) for w in got.values()), 28.0)
        self.assertEqual(result["htc_status"], "NOT_VERIFIED")

    def test_sides_losses_are_single_side_and_match_losses_W(self):
        result, _ = run_full(repro())
        tx = result["sides"]["tx"]["losses"]
        rx = result["sides"]["rx"]["losses"]
        # Only the three single-plate watts plus their sources are serialized;
        # no *_both_* aggregate, no other-side field, no coil_tx_W/coil_rx_W.
        self.assertEqual(set(tx), {"coil_W", "fer_W", "alu_W", "sources"})
        self.assertEqual(set(rx), {"coil_W", "fer_W", "alu_W", "sources"})
        self.assertEqual((tx["coil_W"], tx["fer_W"], tx["alu_W"]), (4.0, 2.0, 1.0))
        self.assertEqual((rx["coil_W"], rx["fer_W"], rx["alu_W"]), (5.0, 9.0, 7.0))
        for side in ("tx", "rx"):
            self.assertNotIn("coil_tx_W", result["sides"][side]["losses"])
            self.assertNotIn("coil_rx_W", result["sides"][side]["losses"])
            self.assertNotIn("aluminum_both_W", result["sides"][side]["losses"])
            self.assertNotIn("core_both_range_W", result["sides"][side]["losses"])
        lw = result["losses_W"]
        self.assertEqual(tx["coil_W"], lw["coil_tx"])
        self.assertEqual(tx["fer_W"], lw["ferrite_tx"])
        self.assertEqual(tx["alu_W"], lw["aluminum_tx"])
        self.assertEqual(rx["coil_W"], lw["coil_rx"])
        self.assertEqual(rx["fer_W"], lw["ferrite_rx"])
        self.assertEqual(rx["alu_W"], lw["aluminum_rx"])
        # Sources stay in step with the top-level loss_provenance.
        self.assertEqual(tx["sources"], result["loss_provenance"]["tx"])
        self.assertEqual(rx["sources"], result["loss_provenance"]["rx"])
        for part in ("coil", "fer", "alu"):
            self.assertEqual(tx["sources"][part], "explicit")
            self.assertEqual(rx["sources"][part], "explicit")


class MissingHeatContractTests(unittest.TestCase):
    def test_explicit_null_rx_keys_do_not_fall_back_to_legacy(self):
        q = repro(loss_coil_rx=None, loss_fer_rx=None, loss_alu_rx=None)
        with self.assertRaises(ValueError) as ctx:
            spec.build_thermal_spec(q)
        msg = str(ctx.exception)
        for key in ("loss_coil_rx", "loss_fer_rx", "loss_alu_rx"):
            self.assertIn(key, msg)

    def test_only_fer_rx_supplied_blocks_before_assigning_zero(self):
        q = {k: v for k, v in repro().items() if k not in ("loss_coil_rx", "loss_alu_rx")}
        with self.assertRaises(ValueError) as ctx:
            spec.build_thermal_spec(q)
        msg = str(ctx.exception)
        self.assertIn("loss_coil_rx", msg)
        self.assertIn("loss_alu_rx", msg)

    def test_missing_tx_installed_heat_is_blocked(self):
        q = repro(loss_fer=None, loss_alu=None)
        with self.assertRaises(ValueError) as ctx:
            spec.build_thermal_spec(q)
        self.assertIn("loss_fer", str(ctx.exception))
        self.assertIn("loss_alu", str(ctx.exception))

    def test_independent_rx_missing_installed_heat_is_blocked(self):
        rx = dict(shape="circ", OD=150, ID=70, coilH=3, ferOn=True, aluOn=True)
        q = repro(rx=rx)
        q.pop("loss_fer_rx"); q.pop("loss_alu_rx")
        with self.assertRaises(ValueError) as ctx:
            spec.build_thermal_spec(q)
        msg = str(ctx.exception)
        self.assertIn("rx", msg)
        self.assertIn("loss_fer_rx", msg)
        self.assertIn("loss_alu_rx", msg)

    def test_independent_rx_off_alu_layer_needs_no_heat(self):
        rx = dict(shape="circ", OD=150, ID=70, coilH=3, ferOn=True, aluOn=False)
        q = repro(rx=rx)
        q.pop("loss_alu_rx")
        s = spec.build_thermal_spec(q)
        self.assertEqual(s["rx"]["losses"]["alu_W"], 0.0)
        self.assertEqual(s["rx"]["losses"]["sources"]["alu"], "not-installed")

    def test_off_layer_rx_heat_null_is_allowed_and_zero(self):
        q = repro(aluOn=False, loss_alu_rx=None)
        s = spec.build_thermal_spec(q)
        self.assertEqual(s["rx"]["losses"]["alu_W"], 0.0)
        self.assertEqual(s["rx"]["losses"]["sources"]["alu"], "not-installed")


class ZeroAndInvalidHeatTests(unittest.TestCase):
    def test_explicit_zero_rx_heat_is_explicit_not_missing(self):
        q = repro(loss_coil_rx=0, loss_fer_rx=0, loss_alu_rx=0)
        s = spec.build_thermal_spec(q)
        self.assertEqual(s["rx"]["losses"]["coil_W"], 0.0)
        self.assertEqual(s["rx"]["losses"]["fer_W"], 0.0)
        self.assertEqual(s["rx"]["losses"]["alu_W"], 0.0)
        for part in ("coil", "fer", "alu"):
            self.assertEqual(s["rx"]["losses"]["sources"][part], "explicit")
        self.assertEqual(s["losses"]["aluminum_both_W"], 1.0)   # TX only
        self.assertEqual(s["losses"]["core_both_range_W"], [2.0, 2.0])

    def test_nonfinite_and_negative_rx_heat_rejected_with_key(self):
        for key in ("loss_coil_rx", "loss_fer_rx", "loss_alu_rx"):
            for bad in (float("nan"), float("inf"), -1):
                with self.assertRaises(ValueError, msg="%s=%r" % (key, bad)) as ctx:
                    spec.build_thermal_spec(repro(**{key: bad}))
                self.assertIn(key, str(ctx.exception))


class LegacySymmetricTests(unittest.TestCase):
    def test_no_rx_heat_keys_stays_legacy_symmetric(self):
        q = dict(fullModel=1, OD=200, ID=96, gap=30, tf=3, ta=2,
                 loss_coil=4, loss_fer=2, loss_alu=1)
        s = spec.build_thermal_spec(q)
        self.assertEqual(s["loss_mode"], "legacy-symmetric")
        self.assertFalse(s["rx_heat_split"])
        self.assertNotIn("rx", s)
        self.assertEqual(s["loss_provenance"]["rx"],
                         {"coil": "legacy-symmetric", "fer": "legacy-symmetric",
                          "alu": "legacy-symmetric"})

    def test_legacy_real_assignment_reuses_tx_for_both_sides(self):
        q = dict(fullModel=1, OD=200, ID=96, gap=30, tf=3, ta=2,
                 loss_coil=4, loss_fer=2, loss_alu=1)
        _, ipk = run_full(q)
        got = watts_map(ipk)
        for side in ("TX", "RX"):
            self.assertEqual(got["Coil_" + side], "4W")
            self.assertEqual(got["Ferrite_" + side], "2W")
            self.assertEqual(got["AluminumPlate_" + side], "1W")

    def test_legacy_numeric_coil_rx_keeps_its_own_copper_value(self):
        q = dict(fullModel=1, OD=200, ID=96, gap=30, tf=3, ta=2,
                 loss_coil=4, loss_fer=2, loss_alu=1, loss_coil_rx=10.1)
        s = spec.build_thermal_spec(q)
        self.assertEqual(s["loss_mode"], "legacy-symmetric")
        _, ipk = run_full(q)
        got = watts_map(ipk)
        self.assertEqual(got["Coil_RX"], "10.1W")
        self.assertEqual(got["Coil_TX"], "4W")
        self.assertEqual(got["Ferrite_RX"], "2W")
        self.assertEqual(got["AluminumPlate_RX"], "1W")


    def test_legacy_numeric_coil_rx_side_losses_and_provenance(self):
        # Reviewer counterexample: loss_coil_rx=10.1 is really assigned 10.1 W
        # to Coil_RX, so sides.rx.losses.coil_W must be 10.1 (not 4) and the
        # source must be explicit - both in sides and in loss_provenance.
        q = dict(fullModel=1, OD=200, ID=96, gap=30, tf=3, ta=2,
                 loss_coil=4, loss_fer=2, loss_alu=1, loss_coil_rx=10.1)
        result, ipk = run_full(q)
        self.assertEqual(watts_map(ipk)["Coil_RX"], "10.1W")
        tx = result["sides"]["tx"]["losses"]
        rx = result["sides"]["rx"]["losses"]
        self.assertEqual(set(tx), {"coil_W", "fer_W", "alu_W", "sources"})
        self.assertEqual(set(rx), {"coil_W", "fer_W", "alu_W", "sources"})
        self.assertEqual(rx["coil_W"], 10.1)
        self.assertEqual(tx["coil_W"], 4.0)
        self.assertEqual((rx["fer_W"], rx["alu_W"]), (2.0, 1.0))
        self.assertEqual(rx["sources"], {"coil": "explicit", "fer": "legacy-symmetric",
                                         "alu": "legacy-symmetric"})
        self.assertEqual(result["loss_provenance"]["rx"], rx["sources"])
        self.assertEqual(result["loss_provenance"]["tx"], tx["sources"])
        lw = result["losses_W"]
        self.assertEqual(rx["coil_W"], lw["coil_rx"])
        self.assertEqual(rx["fer_W"], lw["ferrite_rx"])
        self.assertEqual(rx["alu_W"], lw["aluminum_rx"])

    def test_legacy_no_rx_fields_side_losses_are_symmetric(self):
        q = dict(fullModel=1, OD=200, ID=96, gap=30, tf=3, ta=2,
                 loss_coil=4, loss_fer=2, loss_alu=1)
        result, _ = run_full(q)
        rx = result["sides"]["rx"]["losses"]
        self.assertEqual((rx["coil_W"], rx["fer_W"], rx["alu_W"]), (4.0, 2.0, 1.0))
        self.assertEqual(rx["sources"], {"coil": "legacy-symmetric",
                                         "fer": "legacy-symmetric",
                                         "alu": "legacy-symmetric"})
        self.assertEqual(result["loss_provenance"]["rx"], rx["sources"])

    def test_legacy_off_layer_side_source_is_not_installed(self):
        q = dict(fullModel=1, OD=200, ID=96, gap=30, tf=3, ta=2,
                 loss_coil=4, loss_fer=2, loss_alu=1, aluOn=False,
                 loss_coil_rx=10.1)
        result, _ = run_full(q)
        rx = result["sides"]["rx"]["losses"]
        self.assertEqual(rx["alu_W"], 0.0)
        self.assertEqual(rx["sources"]["alu"], "not-installed")
        self.assertEqual(rx["sources"]["coil"], "explicit")
        self.assertEqual(result["loss_provenance"]["rx"], rx["sources"])


class HalfModelProvenanceTests(unittest.TestCase):
    def test_half_model_rx_provenance_uses_actual_side(self):
        q = dict(fullModel=0, modelSide="rx", loss_coil=5, loss_fer=9, loss_alu=7)
        s = spec.build_thermal_spec(q)
        self.assertEqual(s["model_side"], "rx")
        self.assertEqual(s["loss_mode"], "half-model")
        self.assertFalse(s["rx_heat_split"])
        self.assertEqual(s["loss_provenance"],
                         {"rx": {"coil": "explicit", "fer": "explicit", "alu": "explicit"}})

    def test_half_model_tx_provenance_uses_tx(self):
        q = dict(fullModel=0, modelSide="tx", loss_coil=5, loss_fer=9, loss_alu=7)
        s = spec.build_thermal_spec(q)
        self.assertEqual(s["loss_provenance"],
                         {"tx": {"coil": "explicit", "fer": "explicit", "alu": "explicit"}})

    def test_half_model_rx_solve_payload_keeps_rx_side_provenance(self):
        q = dict(fullModel=0, modelSide="rx", loss_coil=5, loss_fer=9, loss_alu=7)
        with mock.patch.object(thermal, "solve_case",
                               return_value={"hottest_C": 30.0, "coil_max_C": 30.0,
                                             "ferrite_max_C": 30.0, "aluminum_max_C": 30.0}):
            r = thermal.solve_payload(q)
        self.assertEqual(r["model_side"], "rx")
        self.assertIn("rx", r["loss_provenance"])
        self.assertNotIn("tx", r["loss_provenance"])
        self.assertIn("coil_rx_max_C", r)


if __name__ == "__main__":
    unittest.main(verbosity=2)
