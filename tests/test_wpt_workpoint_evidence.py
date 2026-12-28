# -*- coding: utf-8 -*-
"""Offline unit tests for wpt_workpoint_iterate evidence gates.

Every test replaces ``wpt_workpoint_iterate.solve`` with a local simulated
solver and blocks ``urllib.request.urlopen``: no real HTTP /solve request is
sent. The simulated responses follow the flat 2D response shape that
wpt_bridge.build_and_solve returns (solve_quality, excitation, params,
rac_*_mohm, stranded_loss_*, alu_loss_total, L, L2, M, k, turn_geometry, ...).

The positive fixture is a self-consistent simulated response: its params echo
the request geometry / gap / wire / turns / per-turn mode, its turn_geometry
and L/L2/M/k obey the bridge rounding rules, and its copper losses agree with
rac_*_mohm and the RMS excitation. The numbers here are synthetic unit-test
inputs, not measurements, not an archived AEDT result and not a
standard-compliance verdict.
"""
from __future__ import annotations

import math
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import wpt_workpoint_iterate as wp  # noqa: E402


def _echo(q):
    """Mirror wpt_bridge.build_and_solve's linked 2D params/turn_geometry echo."""
    od = float(q["OD"])
    id_ = float(q.get("ID", od * 0.48))
    n = int(round(float(q.get("N", 12))))
    gap = float(q.get("gap", 30))
    tf = float(q.get("tf", 5))
    ta = float(q.get("ta", 3))
    dfer = float(q.get("Dfer") or od + 30)
    dalu = float(q.get("Dalu") or dfer * 0.97)
    fer_mu = float(q.get("ferMu", 3300))
    alu_sig = float(q.get("aluSig", 3.55e7))
    coil_h = float(q.get("coilH", 4))
    tile = float(q.get("tile") or 0)
    gapt = float(q.get("gapTile") or 0)
    shape = str(q.get("shape", "circ"))
    fer_shape = str(q.get("ferShape", "round")).lower()
    fer_eq = False
    if shape == "circ" and fer_shape == "square":
        _d = max(1.0, dfer)
        _dl = max(1.0, float(q.get("DferL") or dfer))
        dfer = round(math.sqrt(4.0 * _d * _dl / math.pi), 2)
        _a = max(1.0, dalu)
        _al = max(1.0, float(q.get("DaluL") or dalu))
        dalu = round(math.sqrt(4.0 * _a * _al / math.pi), 2)
        fer_shape = "round"
        fer_eq = True
    if not q.get("ferOn", True):
        tf = 0.0
    if not q.get("aluOn", True):
        ta = 0.0
    dx = float(q.get("dx") or 0)
    dy = float(q.get("dy") or 0)
    delta = (dx * dx + dy * dy) ** 0.5
    litz_n = max(1, int(round(float(q.get("litzN") or 400))))
    litz_d = max(0.02, float(q.get("litzD") or 0.10))
    litz_twist = max(1.0, float(q.get("litzTwist") or 1.05))
    litz_fill = min(0.80, max(0.35, float(q.get("litzFill") or 0.55)))
    turn_ins = 0.20 if q.get("turnIns") is None else float(q["turnIns"])
    copper = math.sqrt(litz_n) * litz_d
    bundle = (copper / math.sqrt(litz_fill)
              if q.get("bundleOD") is None else float(q["bundleOD"]))
    explicit = bool(q.get("explicitTurns", False))
    window = od / 2.0 - id_ / 2.0
    turn_gap = (max(0.0, (window - n * bundle) / (n - 1))
                if (explicit and n > 1) else 0.0)
    return {
        "OD": od, "ID": id_, "N": n, "gap": gap, "tf": tf, "ta": ta,
        "Dfer": dfer, "Dalu": dalu, "ferMu": fer_mu, "aluSig": alu_sig,
        "coilH": coil_h, "tile": tile, "gapTile": gapt, "shape": shape,
        "ferShape": fer_shape, "ferEq": fer_eq,
        "ferMode": str(q.get("ferMode", "tiled")), "ferOn": q.get("ferOn", True),
        "aluOn": q.get("aluOn", True), "dx": dx, "dy": dy, "delta": delta,
        "litzN": litz_n, "litzD": litz_d, "litzTwist": litz_twist,
        "litzFill": litz_fill, "bundle": bundle, "turnIns": turn_ins,
        "explicitTurns": explicit, "turn_gap": turn_gap,
        "ins": float(q.get("ins", 0)) if q.get("insOn", False) else 0.0,
        "tim": float(q.get("tim", 0)) if q.get("timOn", False) else 0.0,
    }


def _response(q, *, M=40.16, L=76.0, L2=76.0, rac_tx_mohm=55.0, rac_rx_mohm=30.0,
              alu_loss=0.25):
    """A self-consistent flat 2D /solve response in the shape wpt_bridge returns."""
    i_tx, i_rx = q["I_tx"], q["I_rx"]
    e = _echo(q)
    if e["explicitTurns"]:
        tg = {"mode": "explicit", "bundle_d_mm": round(e["bundle"], 4),
              "turn_gap_mm": round(e["turn_gap"], 4),
              "min_insulation_mm": e["turnIns"], "turns": e["N"]}
        # Linked explicit winding: wpt_bridge echoes RX per-turn geometry too.
        tg["rx"] = dict(tg)
    else:
        tg = {"mode": "equivalent", "turns": e["N"]}
    return {
        "solve_quality": {"passes": 4, "max_passes": 10, "status": "Normal completion",
                          "converged": True, "elapsed_s": 1.0},
        "loss_operating_valid": True,
        "coil_mode": "coil",
        "eddy_effects": True,
        "excitation": {
            "I_tx_rms": i_tx, "I_rx_rms": i_rx,
            "phase_tx_deg": q["phase_tx"], "phase_rx_deg": q["phase_rx"],
            "I_tx_peak": i_tx * math.sqrt(2.0), "I_rx_peak": i_rx * math.sqrt(2.0),
            "basis": "rms_to_peak_v1",
        },
        "params": {
            "OD": e["OD"], "ID": e["ID"], "shape": e["shape"], "ferOn": e["ferOn"],
            "aluOn": e["aluOn"], "ins": e["ins"], "tim": e["tim"], "N": e["N"], "gap": e["gap"],
            "freq": q["freq"], "tf": e["tf"], "ta": e["ta"],
            "Dfer": round(e["Dfer"], 1), "Dalu": round(e["Dalu"], 1),
            "ferMu": e["ferMu"], "aluSig": e["aluSig"], "coilH": e["coilH"],
            "tile": e["tile"], "gapTile": e["gapTile"], "ferShape": e["ferShape"],
            "ferMode": e["ferMode"], "ferEq": e["ferEq"], "dx": e["dx"], "dy": e["dy"],
            "delta": round(e["delta"], 1), "litzN": e["litzN"], "litzD": e["litzD"],
            "litzTwist": e["litzTwist"], "litzFill": e["litzFill"],
            "bundleD": round(e["bundle"], 4), "turnIns": e["turnIns"],
            "explicitTurns": e["explicitTurns"], "rxSplit": False,
            "I_tx": i_tx, "I_rx": i_rx, "phase_tx": q["phase_tx"],
            "phase_rx": q["phase_rx"],
        },
        "rac_tx_mohm": rac_tx_mohm, "rac_rx_mohm": rac_rx_mohm,
        "stranded_loss_tx": round(rac_tx_mohm * i_tx * i_tx * 1e-3, 4),
        "stranded_loss_rx": round(rac_rx_mohm * i_rx * i_rx * 1e-3, 4),
        "alu_loss_total": alu_loss,
        "M": M, "L": L, "L2": L2, "k": round(M / math.sqrt(L * L2), 4),
        "turn_geometry": tg,
        "seconds": 1.2,
    }


class WorkpointEvidenceTests(unittest.TestCase):
    def setUp(self):
        # Any real HTTP attempt would hit this and fail the test loudly.
        patcher = mock.patch("urllib.request.urlopen",
                             side_effect=AssertionError("real HTTP /solve is not allowed"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def _run(self, respond):
        with mock.patch.object(wp, "solve", side_effect=respond) as fake:
            out = wp.run_candidate(1000)
        return out, fake

    def _run_one(self, mutate):
        """Run one iteration against a response mutated in place."""
        seen = []

        def respond(q):
            r = _response(q)
            mutate(r)
            seen.append(q)
            return r

        out, _ = self._run(respond)
        return out, seen

    def _request(self, **over):
        q = dict(wp.BASE)
        q.update(litzN=1000, I_tx=1.0, I_rx=1.0)
        q.update(over)
        return q

    # ------------------------------------------------------------ positive
    def test_converged_positive_reports_bounded_eta_denominator(self):
        out, fake = self._run(lambda q: _response(q))
        self.assertEqual(out["status"], "converged")
        self.assertIs(out["converged"], True)
        self.assertEqual(len(out["iterations"]), 1)
        self.assertIs(out["final"], out["iterations"][-1])
        final = out["final"]
        self.assertIs(final["converged"], True)
        self.assertEqual(fake.call_count, 1)

        q = fake.call_args[0][0]
        r = _response(q)
        denominator = wp.P_OUT + r["stranded_loss_tx"] + r["stranded_loss_rx"] + r["alu_loss_total"]
        self.assertAlmostEqual(final["eta_em_denominator_W"], denominator, places=4)
        self.assertAlmostEqual(final["eta_em_percent"], 100.0 * wp.P_OUT / denominator, places=4)
        # The denominator is target Pout + TX copper + RX copper + total aluminum loss only.
        self.assertLess(final["eta_em_percent"], 100.0)
        self.assertEqual(final["Pcu_total_W"], round(r["stranded_loss_tx"] + r["stranded_loss_rx"], 6))
        self.assertEqual(final["Palu_total_W_normalized"], r["alu_loss_total"])
        self.assertEqual(final["solve_quality"]["converged"], True)
        self.assertEqual(final["excitation"]["basis"], "rms_to_peak_v1")

        self.assertEqual(out["Rac_basis"], wp.RAC_BASIS)
        self.assertEqual(out["eta_em_scope"], wp.ETA_SCOPE)
        self.assertIn("these currents and phases only", wp.RAC_BASIS)
        self.assertIn("not an independent winding", wp.RAC_BASIS)
        self.assertIn("TX copper", wp.ETA_SCOPE)
        self.assertIn("RX copper", wp.ETA_SCOPE)
        self.assertIn("aluminum", wp.ETA_SCOPE)
        self.assertIn("Excludes core", wp.ETA_SCOPE)
        self.assertIn("Not measured", wp.ETA_SCOPE)

    def test_zero_aluminum_loss_is_accepted_as_a_real_zero(self):
        out, _ = self._run(lambda q: _response(q, alu_loss=0.0))
        self.assertEqual(out["status"], "converged")
        self.assertEqual(out["final"]["eta_em_denominator_W"],
                         round(wp.P_OUT + out["final"]["Pcu_total_W"], 6))

    def test_ss_current_formula_is_rms_and_dimensionally_amperes(self):
        seen = []

        def respond(q):
            seen.append(dict(q))
            return _response(q)

        out, _ = self._run(respond)
        q = seen[0]
        i_rx = math.sqrt(wp.P_OUT / wp.RL)
        omega = 2.0 * math.pi * wp.FREQ
        expected_i_tx = i_rx * (wp.RL + 0.03) / (omega * 40.16e-6)
        self.assertAlmostEqual(q["I_rx"], i_rx, places=12)
        self.assertAlmostEqual(q["I_tx"], expected_i_tx, places=12)
        # omega*M is ohms; multiplying by RMS amperes gives RMS volts.
        self.assertAlmostEqual(omega * 40.16e-6 * expected_i_tx,
                               i_rx * (wp.RL + 0.03), places=9)
        self.assertEqual(q["phase_tx"], 0.0)
        self.assertEqual(q["phase_rx"], -90.0)
        self.assertEqual(q["freq"], wp.FREQ)
        self.assertEqual(q["litzN"], 1000)
        # The bridge drives peak = sqrt(2) * RMS, never the RMS value directly.
        e = out["final"]["excitation"]
        self.assertAlmostEqual(e["I_tx_peak"], math.sqrt(2.0) * e["I_tx_rms"], places=9)
        self.assertAlmostEqual(e["I_rx_peak"], math.sqrt(2.0) * e["I_rx_rms"], places=9)

    # ------------------------------------------------------- missing fields
    def test_missing_rac_copper_or_aluminum_loss_is_invalid_not_zero(self):
        for field in ("rac_tx_mohm", "rac_rx_mohm", "stranded_loss_tx",
                      "stranded_loss_rx", "alu_loss_total"):
            for mode in ("delete", "none"):
                with self.subTest(field=field, mode=mode):
                    def mutate(r, field=field, mode=mode):
                        if mode == "delete":
                            del r[field]
                        else:
                            r[field] = None
                    out, _ = self._run_one(mutate)
                    self.assertEqual(out["status"], "invalid_evidence")
                    self.assertIs(out["converged"], False)
                    self.assertIsNone(out["final"])
                    self.assertEqual(out["failed_iteration"], 1)
                    self.assertIn("missing or invalid", out["error"])
                    for row in out["iterations"]:
                        self.assertIsNone(row["eta_em_percent"])

    def test_missing_evidence_blocks_or_convergence_flag_is_invalid(self):
        for field in ("solve_quality", "loss_operating_valid", "coil_mode",
                      "eddy_effects", "excitation", "params"):
            with self.subTest(field=field):
                out, _ = self._run_one(lambda r, field=field: r.pop(field))
                self.assertEqual(out["status"], "invalid_evidence")
                self.assertIsNone(out["final"])

    # --------------------------------------------------------- invalid values
    def test_invalid_rac_and_loss_values_are_rejected(self):
        cases = {
            "rac_tx_zero": lambda r: r.update(rac_tx_mohm=0.0),
            "rac_rx_negative": lambda r: r.update(rac_rx_mohm=-1.0),
            "rac_tx_string": lambda r: r.update(rac_tx_mohm="55.0"),
            "rac_rx_bool": lambda r: r.update(rac_rx_mohm=True),
            "copper_tx_zero": lambda r: r.update(stranded_loss_tx=0.0),
            "copper_rx_negative": lambda r: r.update(stranded_loss_rx=-0.1),
            "copper_nan": lambda r: r.update(stranded_loss_tx=float("nan")),
            "copper_inconsistent_with_rac": lambda r: r.update(stranded_loss_tx=999.0),
            "alu_negative": lambda r: r.update(alu_loss_total=-0.01),
            "alu_nan": lambda r: r.update(alu_loss_total=float("nan")),
            "alu_string": lambda r: r.update(alu_loss_total="0.2"),
            "M_zero": lambda r: r.update(M=0.0),
            "M_negative": lambda r: r.update(M=-40.16),
            "M_missing": lambda r: r.pop("M"),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name):
                out, _ = self._run_one(mutate)
                self.assertEqual(out["status"], "invalid_evidence", (name, out.get("error")))
                self.assertIs(out["converged"], False)
                self.assertIsNone(out["final"])
                self.assertEqual(out["iterations"], [])

    # ------------------------------------------- unconfirmed convergence etc.
    def test_unconfirmed_convergence_is_invalid(self):
        def sq(**kw):
            def mutate(r):
                r["solve_quality"].update(kw)
            return mutate

        cases = {
            "converged_none": sq(converged=None),
            "converged_false": sq(converged=False),
            "converged_string": sq(converged="true"),
            "pass_limit_reached": sq(converged=True, passes=10, max_passes=10),
            "passes_above_limit": sq(converged=True, passes=12, max_passes=10),
            "passes_bad_type": sq(converged=True, passes="4", max_passes=10),
            "status_stopped": sq(status="Stopped"),
            "quality_error": lambda r: r["solve_quality"].update(error="profile missing"),
            "loss_operating_valid_false": lambda r: r.update(loss_operating_valid=False),
            "loss_operating_valid_missing": lambda r: r.pop("loss_operating_valid"),
            "coil_mode_fallback": lambda r: r.update(coil_mode="winding_fallback"),
            "eddy_effects_false": lambda r: r.update(eddy_effects=False),
            "top_level_converged_false": lambda r: r.update(converged=False),
            "top_level_converged_none": lambda r: r.update(converged=None),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name):
                out, _ = self._run_one(mutate)
                self.assertEqual(out["status"], "invalid_evidence", (name, out.get("error")))
                self.assertIs(out["converged"], False)
                self.assertIsNone(out["final"])
                self.assertEqual(out["iterations"], [])

    def test_mismatched_excitation_or_request_params_is_invalid(self):
        def ex(**kw):
            def mutate(r):
                r["excitation"].update(kw)
            return mutate

        def pm(**kw):
            def mutate(r):
                r["params"].update(kw)
            return mutate

        def scale(key, factor):
            def mutate(r):
                r["excitation"][key] = r["excitation"][key] * factor
            return mutate

        cases = {
            "tx_rms_mismatch": scale("I_tx_rms", 1.01),
            "rx_rms_mismatch": scale("I_rx_rms", 0.99),
            "tx_phase_mismatch": ex(phase_tx_deg=10.0),
            "rx_phase_mismatch": ex(phase_rx_deg=0.0),
            "tx_peak_not_sqrt2": lambda r: r["excitation"].update(
                I_tx_peak=r["excitation"]["I_tx_rms"]),
            "rx_peak_not_sqrt2": lambda r: r["excitation"].update(
                I_rx_peak=r["excitation"]["I_rx_rms"] * 1.5),
            "excitation_basis": ex(basis="peak_v1"),
            "excitation_rms_missing": lambda r: r["excitation"].pop("I_tx_rms"),
            "params_tx_current_mismatch": pm(I_tx=99.0),
            "params_rx_phase_mismatch": pm(phase_rx=0.0),
            "params_freq_mismatch": pm(freq=100000.0),
            "params_litzN_mismatch": pm(litzN=999),
            "params_alu_off": pm(aluOn=False),
            "params_rx_split": pm(rxSplit=True),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name):
                out, _ = self._run_one(mutate)
                self.assertEqual(out["status"], "invalid_evidence", (name, out.get("error")))
                self.assertIs(out["converged"], False)
                self.assertIsNone(out["final"])
                self.assertEqual(out["iterations"], [])

    # ------------------------------------------------------ iteration limit
    def test_iteration_limit_is_marked_and_never_reports_eta(self):
        calls = []

        def respond(q):
            i = len(calls)
            calls.append(q)
            # Each response moves M and Rac_rx by more than the thresholds.
            return _response(q, M=40.16 + 2.0 * (i + 1), rac_rx_mohm=30.0 + 3.0 * (i + 1))

        out, fake = self._run(respond)
        self.assertEqual(out["status"], "iteration_limit")
        self.assertIs(out["converged"], False)
        self.assertIsNone(out["final"])
        self.assertEqual(len(out["iterations"]), wp.MAX_ITER)
        self.assertEqual(fake.call_count, wp.MAX_ITER)
        self.assertIn("did not converge", out["error"])
        self.assertIn(str(wp.MAX_ITER), out["error"])
        for row in out["iterations"]:
            self.assertIs(row["converged"], False)
            self.assertIsNone(row["eta_em_percent"])
            self.assertIsNone(row["eta_em_denominator_W"])
            self.assertGreaterEqual(row["M_relative_change"], 0.002)
            self.assertGreaterEqual(row["Rac_rx_relative_change"], 0.01)

    def test_second_iteration_convergence_sets_eta_only_on_final_row(self):
        calls = []

        def respond(q):
            i = len(calls)
            calls.append(dict(q))
            if i == 0:
                return _response(q, M=42.16, rac_rx_mohm=33.0)   # far from initial guess
            return _response(q, M=42.16, rac_rx_mohm=33.0)        # repeat -> no change

        out, _ = self._run(respond)
        self.assertEqual(out["status"], "converged")
        self.assertEqual(len(out["iterations"]), 2)
        first, second = out["iterations"]
        self.assertIs(first["converged"], False)
        self.assertIsNone(first["eta_em_percent"])
        self.assertIs(second["converged"], True)
        self.assertIsNotNone(second["eta_em_percent"])
        self.assertIs(out["final"], second)
        # The second request must be built from the first response's M and Rac.
        expected_i_tx = math.sqrt(wp.P_OUT / wp.RL) * (wp.RL + 0.033) / (
            2.0 * math.pi * wp.FREQ * 42.16e-6)
        self.assertAlmostEqual(calls[1]["I_tx"], expected_i_tx, places=9)

    # ---------------------------------------------------------- solve errors
    def test_solver_error_and_error_payloads_are_reported(self):
        def boom(q):
            raise OSError("connection refused")

        out, _ = self._run(boom)
        self.assertEqual(out["status"], "solver_error")
        self.assertEqual(out["failed_iteration"], 1)
        self.assertIn("connection refused", out["error"])
        self.assertIs(out["converged"], False)

        for payload in ({"error": "2D 求解已取消", "cancelled": True},
                        {"error": "AEDT failed"},
                        {"cancelled": True},
                        None):
            with self.subTest(payload=payload):
                out, _ = self._run(lambda q, payload=payload: payload)
                self.assertEqual(out["status"], "invalid_evidence")
                self.assertIsNone(out["final"])
                self.assertEqual(out["iterations"], [])


    # ---------------------------------------------- response must echo request
    def test_reviewer_repro_gap_turns_mode_and_top_level_k_are_rejected(self):
        def pm(**kw):
            def mutate(r):
                r["params"].update(kw)
            return mutate

        cases = {
            "params_gap_45": pm(gap=45.0),
            "params_N_6": pm(N=6),
            "params_explicitTurns_false": pm(explicitTurns=False),
            "top_level_k_1_25": lambda r: r.update(k=1.25),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name):
                out, _ = self._run_one(mutate)
                self.assertEqual(out["status"], "invalid_evidence", (name, out.get("error")))
                self.assertIs(out["converged"], False)
                self.assertIsNone(out["final"])
                self.assertEqual(out["iterations"], [])

    def test_geometry_gap_wire_and_turn_geometry_must_match_request(self):
        def pm(**kw):
            def mutate(r):
                r["params"].update(kw)
            return mutate

        def tg(**kw):
            def mutate(r):
                r["turn_geometry"].update(kw)
            return mutate

        cases = {
            "OD": pm(OD=251.0), "ID": pm(ID=121.0), "tf": pm(tf=4.0), "ta": pm(ta=4.0),
            "ferMu": pm(ferMu=3000.0), "aluSig": pm(aluSig=3.0e7),
            "coilH": pm(coilH=5.0), "tile": pm(tile=99.0), "gapTile": pm(gapTile=0.2),
            "shape": pm(shape="sq"), "ferShape": pm(ferShape="square"),
            "ferEq": pm(ferEq=True), "ferOn": pm(ferOn=False),
            "Dfer": pm(Dfer=300.5), "Dalu": pm(Dalu=291.5), "delta": pm(delta=1.0),
            "litzD": pm(litzD=0.11), "litzTwist": pm(litzTwist=1.10),
            "litzFill": pm(litzFill=0.60), "turnIns": pm(turnIns=0.25),
            "bundleD": pm(bundleD=4.265),
            "turn_geometry_missing": lambda r: r.pop("turn_geometry"),
            "turn_geometry_mode": tg(mode="equivalent"),
            "turn_geometry_turns": tg(turns=6),
            "turn_geometry_bundle": tg(bundle_d_mm=4.0),
            "turn_geometry_gap": tg(turn_gap_mm=0.5),
            "turn_geometry_insulation": tg(min_insulation_mm=0.3),
            "turn_geometry_gap_negative": tg(turn_gap_mm=-0.5),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name):
                out, _ = self._run_one(mutate)
                self.assertEqual(out["status"], "invalid_evidence", (name, out.get("error")))
                self.assertIs(out["converged"], False)
                self.assertIsNone(out["final"])
                self.assertEqual(out["iterations"], [])

    def test_int_and_bool_echo_types_are_not_coerced(self):
        q = self._request()
        cases = {
            "N_float": lambda r: r["params"].update(N=12.0),
            "N_string": lambda r: r["params"].update(N="12"),
            "litzN_float": lambda r: r["params"].update(litzN=1000.0),
            "explicitTurns_int_1": lambda r: r["params"].update(explicitTurns=1),
            "explicitTurns_int_0": lambda r: r["params"].update(explicitTurns=0),
            "turn_geometry_turns_float": lambda r: r["turn_geometry"].update(turns=12.0),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name):
                r = _response(q)
                mutate(r)
                with self.assertRaises(ValueError):
                    wp._check_evidence(r, q)

    def test_equivalent_mode_response_is_accepted(self):
        q = self._request(explicitTurns=False)
        r = _response(q)
        self.assertEqual(r["turn_geometry"]["mode"], "equivalent")
        wp._check_evidence(r, q)

    # ------------------------- linked RX turn_geometry / spacers echo (both sides)
    def test_linked_explicit_response_echoes_rx_turn_geometry_and_zero_spacers(self):
        q = self._request()  # explicitTurns=True, insOn/timOn absent
        r = _response(q)
        self.assertEqual(r["params"]["ins"], 0.0)
        self.assertEqual(r["params"]["tim"], 0.0)
        self.assertEqual(r["turn_geometry"]["rx"]["mode"], "explicit")
        self.assertEqual(r["turn_geometry"]["rx"]["turns"], 12)
        wp._check_evidence(r, q)

    def test_linked_equivalent_response_has_no_rx_turn_geometry(self):
        q = self._request(explicitTurns=False)
        r = _response(q)
        self.assertNotIn("rx", r["turn_geometry"])
        wp._check_evidence(r, q)

    def test_reviewer_repro_rx_turn_geometry_and_ins_are_rejected(self):
        def rx(**kw):
            def mutate(r):
                r["turn_geometry"]["rx"].update(kw)
            return mutate

        cases = {
            # reviewer repro: turn_geometry.rx = {turns: 6, mode: equivalent}
            "rx_geometry_turns_6_mode_equivalent": lambda r: r["turn_geometry"].update(
                rx={"turns": 6, "mode": "equivalent"}),
            "params_ins_3": lambda r: r["params"].update(ins=3.0),
            "params_tim_3": lambda r: r["params"].update(tim=3.0),
            "params_rx_dict_in_linked_mode": lambda r: r["params"].update(
                rx={"N": 6, "OD": 200.0}),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name):
                out, _ = self._run_one(mutate)
                self.assertEqual(out["status"], "invalid_evidence", (name, out.get("error")))
                self.assertIs(out["converged"], False)
                self.assertIsNone(out["final"])
                self.assertEqual(out["iterations"], [])

    def test_linked_rx_turn_geometry_must_match_the_same_winding_as_tx(self):
        q = self._request()
        cases = {
            "rx_missing": lambda r: r["turn_geometry"].pop("rx"),
            "rx_not_dict": lambda r: r["turn_geometry"].update(rx=[]),
            "rx_mode": lambda r: r["turn_geometry"]["rx"].update(mode="equivalent"),
            "rx_turns": lambda r: r["turn_geometry"]["rx"].update(turns=6),
            "rx_turns_float": lambda r: r["turn_geometry"]["rx"].update(turns=12.0),
            "rx_bundle": lambda r: r["turn_geometry"]["rx"].update(bundle_d_mm=4.0),
            "rx_gap": lambda r: r["turn_geometry"]["rx"].update(turn_gap_mm=0.5),
            "rx_insulation": lambda r: r["turn_geometry"]["rx"].update(min_insulation_mm=0.3),
            "rx_gap_negative": lambda r: r["turn_geometry"]["rx"].update(turn_gap_mm=-0.5),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name):
                r = _response(q)
                mutate(r)
                with self.assertRaises(ValueError):
                    wp._check_evidence(r, q)

    def test_linked_equivalent_must_not_carry_rx_turn_geometry(self):
        q = self._request(explicitTurns=False)
        r = _response(q)
        r["turn_geometry"]["rx"] = {"mode": "equivalent", "turns": 12}
        with self.assertRaises(ValueError):
            wp._check_evidence(r, q)

    def test_linked_explicit_rx_geometry_rounding_boundary(self):
        q = self._request()
        r = _response(q)
        wp._check_evidence(r, q)
        for field in ("bundle_d_mm", "turn_gap_mm"):
            good = r["turn_geometry"]["rx"][field]
            for delta in (0.0001, -0.0001):
                r = _response(q)
                r["turn_geometry"]["rx"][field] = round(good + delta, 4)
                with self.assertRaises(ValueError):
                    wp._check_evidence(r, q)

    def test_spacers_only_count_when_their_on_flag_is_set(self):
        # Bridge spacers(): ins/tim are zero unless insOn/timOn is truthy.
        q = self._request(ins=3.0, insOn=False, tim=2.0, timOn=False)
        r = _response(q)
        self.assertEqual((r["params"]["ins"], r["params"]["tim"]), (0.0, 0.0))
        wp._check_evidence(r, q)
        # With the flag set the spacer is echoed and must match the request.
        q_on = self._request(ins=3.0, insOn=True, tim=2.0, timOn=True)
        r_on = _response(q_on)
        self.assertEqual((r_on["params"]["ins"], r_on["params"]["tim"]), (3.0, 2.0))
        wp._check_evidence(r_on, q_on)
        r_on["params"]["ins"] = 0.0
        with self.assertRaises(ValueError):
            wp._check_evidence(r_on, q_on)

    # --------------------------------------- inductance / coupling constraints
    def test_inductance_and_coupling_are_physical_and_consistent(self):
        q = self._request()
        cases = {
            "L_missing": lambda r: r.pop("L"),
            "L_zero": lambda r: r.update(L=0.0),
            "L_negative": lambda r: r.update(L=-76.0),
            "L_nan": lambda r: r.update(L=float("nan")),
            "L_string": lambda r: r.update(L="76.0"),
            "L2_missing": lambda r: r.pop("L2"),
            "L2_zero": lambda r: r.update(L2=0.0),
            "L2_negative": lambda r: r.update(L2=-76.0),
            "M_nan": lambda r: r.update(M=float("nan")),
            "k_missing": lambda r: r.pop("k"),
            "k_zero": lambda r: r.update(k=0.0),
            "k_one": lambda r: r.update(k=1.0),
            "k_above_one": lambda r: r.update(k=1.25),
            "k_negative": lambda r: r.update(k=-0.5),
            "k_nan": lambda r: r.update(k=float("nan")),
            "k_string": lambda r: r.update(k="0.5284"),
            "k_inconsistent_high": lambda r: r.update(k=0.60),
            "k_inconsistent_low": lambda r: r.update(k=0.50),
            "M_inconsistent_with_k": lambda r: r.update(M=50.0),
            "L2_inconsistent_with_k": lambda r: r.update(L2=50.0),
        }
        for name, mutate in cases.items():
            with self.subTest(case=name):
                r = _response(q)
                mutate(r)
                with self.assertRaises(ValueError):
                    wp._check_evidence(r, q)

    def test_inductance_rounding_tolerance_accepts_consistent_k(self):
        q = self._request()
        wp._check_evidence(_response(q), q)  # L=L2=76, M=40.16, k=0.5284 self-consistent
        for k in (0.5283, 0.5284, 0.5285):
            r = _response(q)
            r["k"] = k
            wp._check_evidence(r, q)
        for k in (0.5282, 0.5286):
            r = _response(q)
            r["k"] = k
            with self.assertRaises(ValueError):
                wp._check_evidence(r, q)

    # ------------------------------------------------------- rounding boundary
    def test_rounded_echo_fields_accept_expected_value_and_reject_neighbour(self):
        q = self._request(Dfer=300.04, Dalu=291.04)
        r = _response(q)
        self.assertEqual(r["params"]["Dfer"], 300.0)
        self.assertEqual(r["params"]["Dalu"], 291.0)
        wp._check_evidence(r, q)
        for key, bad in (("Dfer", 300.1), ("Dalu", 291.1)):
            r = _response(q)
            r["params"][key] = bad
            with self.assertRaises(ValueError):
                wp._check_evidence(r, q)

    def test_turn_geometry_rounding_boundary(self):
        q = self._request()
        r = _response(q)
        wp._check_evidence(r, q)
        for field in ("bundle_d_mm", "turn_gap_mm"):
            good = r["turn_geometry"][field]
            for delta in (0.0001, -0.0001):
                r = _response(q)
                r["turn_geometry"][field] = round(good + delta, 4)
                with self.assertRaises(ValueError):
                    wp._check_evidence(r, q)

    def test_geometry_echo_accepts_exact_value_and_rejects_small_drift(self):
        q = self._request()
        wp._check_evidence(_response(q), q)
        r = _response(q)
        r["params"]["gap"] = 30.001
        with self.assertRaises(ValueError):
            wp._check_evidence(r, q)
        r = _response(q)
        r["params"]["OD"] = 250.001
        with self.assertRaises(ValueError):
            wp._check_evidence(r, q)


if __name__ == "__main__":
    unittest.main(verbosity=2)
