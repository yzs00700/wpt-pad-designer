# -*- coding: utf-8 -*-
"""WPT Pad CI: no AEDT, but real Python/HTTP code paths.

Run:
    python wpt_ci.py
or:
    python -m unittest discover -s tests -v
"""
from __future__ import annotations

import json
import socket
import subprocess
import sys
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

HERE = Path(__file__).resolve().parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import wpt_contract as contract  # noqa: E402
import wpt_regression as regression  # noqa: E402


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _request(url: str, payload=None, timeout=5.0, headers=None):
    data = None
    hdrs = dict(headers or {})
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        hdrs["Content-Type"] = "application/json"
    req = Request(url, data=data, headers=hdrs)
    try:
        with urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


class RegressionContractTests(unittest.TestCase):
    def test_validation_cases_are_complete_and_pass(self):
        cases = regression.load_cases()
        self.assertEqual(set(cases), set(regression.ANALYTIC))
        for name, fem in cases.items():
            ok, rows = regression.check_case(name, fem, regression.ANALYTIC[name])
            self.assertTrue(ok, "%s failed: %s" % (name, rows))

    def test_dev_handles_zero_and_none(self):
        self.assertIsNone(regression.dev(None, 1))
        self.assertIsNone(regression.dev(1, 0))
        self.assertAlmostEqual(regression.dev(110, 100), 0.1)


class VerdictContractTests(unittest.TestCase):
    def test_precedence(self):
        self.assertEqual(contract.verdict_status(["PASS", "WARN"]), "WARN")
        self.assertEqual(contract.verdict_status(["PASS", "NOT_VERIFIED"]), "NOT_VERIFIED")
        self.assertEqual(contract.verdict_status(["NOT_RUN", "NOT_VERIFIED"]), "NOT_VERIFIED")
        self.assertEqual(contract.verdict_status(["WARN", "FAIL"]), "FAIL")
        self.assertEqual(contract.verdict_status(["PASS", "PASS"]), "PASS")

    def test_chinese_labels(self):
        self.assertEqual(contract.vc_cn("PASS"), "合格")
        self.assertEqual(contract.vc_cn("NOT_VERIFIED"), "未验证")
        self.assertEqual(contract.vc_cn("UNKNOWN"), "UNKNOWN")


class PayloadContractTests(unittest.TestCase):
    def base(self):
        return {
            "shape": "circ", "side": "both", "OD": 250, "ID": 67.9, "N": 12,
            "gap": 30, "freq": 85000, "tf": 3, "ta": 3, "Dfer": 300,
            "DferL": 300, "Dalu": 291, "DaluL": 291, "timD": 291, "timL": 291,
            "ins": 0.25, "tim": 0.5, "ferMu": 3300, "aluSig": 3.55e7,
            "coilH": 7.54, "tile": 100, "gapTile": 0.1, "copperEqD": 5.48,
            "bundleOD": 7.39, "lead_mm": 80, "regionMode": "fast",
        }

    def test_valid_circular_payload(self):
        self.assertEqual(contract.validate_3d_payload(self.base()), [])

    def test_split_rx_contract(self):
        q = self.base()
        q["rx"] = {"shape": "circ", "OD": 180, "ID": 70, "N": 8, "Dfer": 200,
                   "DferL": 200, "Dalu": 194, "DaluL": 194, "timD": 194, "timL": 194,
                   "tf": 2, "ta": 1, "coilH": 3, "copperEqD": 2.0, "bundleOD": 2.3,
                   "lead_mm": 50, "ferMu": 3300, "aluSig": 3.55e7, "ins": 0.25, "tim": 0.5}
        self.assertEqual(contract.validate_3d_payload(q), [])
        bad_shape = dict(q)
        bad_shape["rx"] = dict(q["rx"], shape="rect")
        self.assertTrue(any("rx.geomLout" in e for e in contract.validate_3d_payload(bad_shape)))
        sq = dict(shape="sq", geomLout=200, geomWout=200, geomLin=110, geomWin=110, N=8)
        rect = dict(shape="rect", geomLout=230, geomWout=160, geomLin=110, geomWin=70, N=6)
        for a in (q["rx"], sq, rect):
            for b in (q["rx"], sq, rect):
                self.assertEqual(contract.validate_3d_payload({**q, **a, "rx": b}), [], (a,b))
        for bad in (dict(sq,geomWin=80),dict(rect,geomWin=160),dict(rect,geomLin=float("nan")),
                    dict(sq,N=2.5),dict(rect,structureType="array"),dict(rect,shape="dd"),{}):
            self.assertTrue(contract.validate_3d_payload(dict(q,rx=bad)),bad)
        bad_rx = dict(q)
        bad_rx["rx"] = dict(q["rx"], N=0, OD=100, ID=150, tf=float("nan"))
        errors = contract.validate_3d_payload(bad_rx)
        self.assertTrue(any("rx.N" in e for e in errors), errors)
        self.assertTrue(any("rx.ID" in e for e in errors), errors)
        self.assertTrue(any("rx.tf" in e for e in errors), errors)
        not_obj = dict(q)
        not_obj["rx"] = "circ"
        self.assertTrue(any("rx 必须是对象" in e for e in contract.validate_3d_payload(not_obj)))

    def test_missing_and_bad_numbers(self):
        q = self.base()
        q["N"] = 0
        q["gap"] = -1
        errors = contract.validate_3d_payload(q)
        self.assertTrue(any("N" in e for e in errors))
        self.assertTrue(any("gap" in e for e in errors))

    def test_rect_requires_outer_dimensions(self):
        q = self.base()
        q["shape"] = "rect"
        q.pop("geomLout", None)
        q.pop("geomWout", None)
        errors = contract.validate_3d_payload(q)
        self.assertTrue(any("geomLout" in e for e in errors))

    def test_dd_is_paused(self):
        q = self.base()
        q["shape"] = "dd"
        errors = contract.validate_3d_payload(q)
        self.assertTrue(any("DD/DDQ/BP" in e for e in errors))

    def test_thermal_contract(self):
        self.assertTrue(contract.validate_thermal_payload({"ambient": 25}))
        self.assertEqual(contract.validate_thermal_payload({"ambient": 25, "loss_coil": 12.4}), [])

    def test_3d_nan_and_infinity_are_rejected(self):
        for key, value in (("freq", float("nan")), ("gap", float("inf")),
                           ("N", float("nan")), ("OD", float("inf")),
                           ("ID", float("nan"))):
            q = self.base()
            q[key] = value
            errors = contract.validate_3d_payload(q)
            self.assertTrue(errors, key)
            self.assertTrue(any(key in e for e in errors), (key, errors))

    def test_thermal_nan_inf_negative_and_bad_dimensions_are_rejected(self):
        cases = (
            {"ambient": float("nan"), "loss_coil": 1},
            {"ambient": 25, "loss_coil": float("inf")},
            {"ambient": 25, "loss_coil": -1},
            {"ambient": 25, "loss_coil": 1, "hEff": float("nan")},
            {"ambient": 25, "loss_coil": 1, "OD": float("inf")},
            {"ambient": 25, "loss_coil": 1, "ID": 300, "OD": 250},
            {"ambient": 25, "loss_coil": 1, "baseHtc": 0},
            {"ambient": 25, "loss_coil": 1, "fanQ": -5},
        )
        for q in cases:
            errors = contract.validate_thermal_payload(q)
            self.assertTrue(errors, q)

    def test_thermal_zero_values_are_valid(self):
        q = {"ambient": 0, "loss_coil": 0, "ins": 0, "tim": 0, "tf": 0, "ta": 0}
        self.assertEqual(contract.validate_thermal_payload(q), [])


class Bridge3dSplitGuardTests(unittest.TestCase):
    """3D 分侧入口守卫：不需要 AEDT，校验窗口、引线位置与未开放结构。"""

    def _load(self, tmpdir):
        import importlib
        import os
        import types
        from unittest import mock

        def stub(name, **attrs):
            mod = types.ModuleType(name)
            for k, v in attrs.items():
                setattr(mod, k, v)
            return mod

        m3 = stub("ansys.aedt.core", Maxwell3d=object)
        mb = stub("ansys.aedt.core.modules.boundary.maxwell_boundary",
                  MatrixACMagnetic=object, SourceACMagnetic=object)
        mods = {
            "ansys": stub("ansys"),
            "ansys.aedt": stub("ansys.aedt"),
            "ansys.aedt.core": m3,
            "ansys.aedt.core.modules": stub("ansys.aedt.core.modules"),
            "ansys.aedt.core.modules.boundary": stub("ansys.aedt.core.modules.boundary"),
            "ansys.aedt.core.modules.boundary.maxwell_boundary": mb,
        }
        env = dict(os.environ, WPT_DATA_DIR=tmpdir)
        with mock.patch.dict(sys.modules, mods), mock.patch.dict(os.environ, env):
            sys.modules.pop("wpt_bridge_3d", None)
            try:
                return importlib.import_module("wpt_bridge_3d")
            finally:
                sys.modules.pop("wpt_bridge_3d", None)

    def test_incomplete_split_is_rejected_before_modeling(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            mod = self._load(tmp)
            with self.assertRaises(ValueError) as cm:
                mod.build_and_solve_3d({"shape": "rect", "OD": 250, "ID": 120, "N": 12,
                                        "rx": {"shape": "circ", "OD": 180, "ID": 70, "N": 8}})
            self.assertIn("geomLout", str(cm.exception))
            with self.assertRaises(ValueError):
                mod.build_and_solve_3d({"shape": "sq", "OD": 250, "ID": 120, "N": 12,
                                        "rx": {"shape": "circ"}})
            with self.assertRaises(ValueError):
                mod.build_and_solve_3d({"shape": "dd", "OD": 250, "ID": 120, "N": 12,
                                        "rx": {"shape": "circ"}})
            with self.assertRaises(ValueError) as cm2:
                mod.build_and_solve_3d({"shape": "circ", "OD": 250, "ID": 120, "N": 12,
                                        "rx": {"shape": "rect", "OD": 180, "ID": 70, "N": 8}})
            self.assertIn("rx.geomWout", str(cm2.exception))

    def test_spiral_does_not_change_requested_conductor(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            mod = self._load(tmp)
            for kind in ('circ', 'rect', 'sq'):
                q = dict(OD=100, ID=60, geomLout=100, geomWout=100, geomLin=60, geomWin=60, N=10)
                with self.subTest(kind=kind):
                    with self.assertRaisesRegex(ValueError, '窗口不足'):
                        mod._winding_3d(q, kind, 2, 3)
                    self.assertEqual(mod._winding_3d(q, kind, 1.5, 3)['wire_d'], 1.5)
                    with self.assertRaisesRegex(ValueError, '线径'):
                        mod._winding_3d(q, kind, 0.6, 3)

    def test_rect_spiral_uses_each_axis_and_negative_y_terminals(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            mod = self._load(tmp)
            q = dict(geomLout=240, geomWout=160, geomLin=120, geomWin=80, N=5)
            side = mod._winding_3d(q, "rect", 3, 4)
            pts = mod._spiral_points(side, 8)
            self.assertEqual(pts[0], [0, -78.5, 8])
            self.assertEqual(pts[-1], [0, -41.5, 8])
            self.assertAlmostEqual(max(p[0] for p in pts), 115.65, delta=0.2)
            self.assertTrue(all(p[2] == 8 for p in pts))
            with self.assertRaisesRegex(ValueError, "窗口不足"):
                mod._winding_3d(dict(q, geomWin=158), "rect", 3, 4)


class Winding2dTests(unittest.TestCase):
    def test_ferrite_samples_preserve_phase_and_reject_missing_tile(self):
        from types import SimpleNamespace
        from wpt_bridge import _ferrite_phases_2d
        def read(**kw):
            self.assertEqual((kw['quantity'], kw['is_vector']), ('Mag_B', False))
            phase = int(kw['intrinsics']['Phase'][:-3])
            if kw['object_name'] == 'missing' and phase == 45:
                return None
            return (phase + (2 if kw['object_name'] == 'tx' else 1)) / 1000
        post = SimpleNamespace(get_scalar_field_value=read)
        rows, errors = _ferrite_phases_2d(post, 'Setup1', 85000, ['tx', 'rx'])
        self.assertFalse(errors)
        self.assertEqual([x['max_T'] for x in rows], [.002, .047, .092, .137])
        rows, errors = _ferrite_phases_2d(post, 'Setup1', 85000, ['tx', 'missing'])
        self.assertIn('missing@45deg', errors[0])
        self.assertEqual([x['max_T'] for x in rows], [.002, None, .092, .137])
        self.assertEqual(_ferrite_phases_2d(post, 'Setup1', 85000, []), ([], []))

    def test_sinusoidal_rms_is_converted_once_at_solver_boundary(self):
        from wpt_bridge import _excitation_2d
        q = dict(I_tx=2, I_rx=1, phase_tx=10, phase_rx=-80)
        e = _excitation_2d(q)
        self.assertEqual(e['basis'], 'rms_to_peak_v1')
        for side in ('tx', 'rx'):
            self.assertEqual(e[f'phase_{side}_deg'], q[f'phase_{side}'])
            self.assertEqual(e[f'I_{side}_rms'], q[f'I_{side}'])
            self.assertAlmostEqual(e[f'I_{side}_peak']**2 / 2, q[f'I_{side}']**2)
        self.assertEqual(_excitation_2d({})['I_rx_peak'], 0)
        for bad in (dict(I_tx=0), dict(I_tx=float('inf')), dict(I_rx=-1), dict(phase_rx=float('nan'))):
            with self.assertRaises(ValueError):
                _excitation_2d(bad)

    def test_zero_gap_bundle_conflicts_and_small_inner_radius(self):
        from wpt_bridge import _bundle_2d, _radii_2d
        self.assertEqual(_bundle_2d(dict(turnIns=0, bundleOD=1.6), 100, .1, .55, .2, 'TX'), (1.6, 0))
        self.assertEqual(_bundle_2d({}, 100, .1, .25, .2, 'TX'), (2, .2))
        self.assertEqual(_radii_2d(12, 4, 2, 'RX'), (2, 6))
        for q in (dict(bundleOD=0.8), dict(bundleOD=float('nan')), dict(turnIns=-.1)):
            with self.assertRaises(ValueError):
                _bundle_2d(q, 100, .1, .55, .2, 'TX')
        with self.assertRaises(ValueError):
            _radii_2d(12, 4, 2.5, 'RX')


class BridgeInterfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = _free_port()
        cls.proc = subprocess.Popen(
            [sys.executable, str(HERE / "wpt_bridge.py"), str(cls.port)],
            cwd=str(HERE), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace")
        cls.base = "http://127.0.0.1:%d" % cls.port
        deadline = time.time() + 20
        last = None
        while time.time() < deadline:
            try:
                status, body = _request(cls.base + "/health", timeout=1.5)
                if status == 200 and body.get("ok"):
                    cls.health = body
                    return
            except Exception as e:  # noqa: BLE001
                last = e
            time.sleep(0.25)
        out = ""
        try:
            cls.proc.terminate()
            out = cls.proc.communicate(timeout=5)[0] or ""
        except Exception:
            pass
        raise RuntimeError("bridge did not start: %s\n%s" % (last, out))

    @classmethod
    def tearDownClass(cls):
        try:
            cls.proc.terminate()
            cls.proc.communicate(timeout=5)
        except Exception:
            try:
                cls.proc.kill()
            except Exception:
                pass

    def test_health(self):
        self.assertTrue(self.health.get("ok"))
        self.assertIn("busy", self.health)

    def test_invalid_solve3d_is_400_without_job(self):
        status, body = _request(self.base + "/solve3d", {})
        self.assertEqual(status, 400)
        self.assertIn("error", body)
        self.assertTrue(body.get("errors"))

    def test_dd_solve3d_is_rejected(self):
        q = PayloadContractTests().base()
        q["shape"] = "dd"
        status, body = _request(self.base + "/solve3d", q)
        self.assertEqual(status, 400)
        self.assertTrue(any("DD/DDQ/BP" in e for e in body.get("errors", [])))

    def test_solve3d_nan_is_400_without_job(self):
        q = PayloadContractTests().base()
        q["freq"] = float("nan")
        status, body = _request(self.base + "/solve3d", q)
        self.assertEqual(status, 400)
        self.assertTrue(any("freq" in e for e in body.get("errors", [])))
        status, health = _request(self.base + "/health")
        self.assertFalse(health.get("job_active"))

    def test_thermal_nan_is_400_without_job(self):
        q = {"ambient": float("nan"), "loss_coil": 1.0}
        status, body = _request(self.base + "/thermal", q)
        self.assertEqual(status, 400)
        self.assertTrue(body.get("errors"))
        status, health = _request(self.base + "/health")
        self.assertFalse(health.get("job_active"))

    def test_origin_follows_actual_port(self):
        origin = "http://127.0.0.1:%d" % self.port
        status, body = _request(self.base + "/solve3d", {}, headers={"Origin": origin})
        self.assertEqual(status, 400, body)
        self.assertNotEqual(body.get("error"), "origin not allowed")
        status, body = _request(self.base + "/solve3d", {},
                                headers={"Origin": "http://127.0.0.1:1"})
        self.assertEqual(status, 403)


if __name__ == "__main__":
    unittest.main(verbosity=2)
