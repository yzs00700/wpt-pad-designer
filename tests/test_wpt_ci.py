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
