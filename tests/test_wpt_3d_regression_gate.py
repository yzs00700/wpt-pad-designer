# -*- coding: utf-8 -*-
"""Negative tests for the stored 3D regression evidence gate."""
from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import wpt_3d_regression as regression  # noqa: E402


class RegressionGateTests(unittest.TestCase):
    def _records(self):
        values = {
            "circular": (72.62, 51.31, 0.7066, 72.62),
            "dd": (59.82, 22.17, 0.3707, 59.90),
            "sq": (162.61, 115.47, 0.7101, 162.61),
            "rect": (198.99, 154.44, 0.7761, 198.99),
        }
        records = {}
        for name, (L, M, k, raw) in values.items():
            records[name] = {
                "solve_quality": {
                    "status": "Normal Completion",
                    "passes": 1,
                    "max_passes": 4,
                    "converged": True,
                },
                "audit": {"project_saved": True},
                "terminal_evidence": None,
                "code_sha256": "code",
                "input_sha256": "input",
                "L": L,
                "M": M,
                "k": k,
                "L_raw": raw,
                "M_raw": M,
                "k_raw": round(M / raw, 4),
                "seconds": 1.0,
                "params": dict(regression.CASES[name], side="both"),
            }
        records["dd"]["solve_quality"].update(
            convergence_source="Maxwell profile", profile_file="fixture.profile",
            profile_sha256="a" * 64, passes=8, max_passes=8)
        return records

    def _run(self, records):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            files = {}
            for name, record in records.items():
                path = root / ("validation_3d_%s.json" % name)
                path.write_text(json.dumps(record), encoding="utf-8")
                files[name] = path
            report = root / "report.md"
            with mock.patch.object(regression, "_code_hash", return_value="code"), \
                    mock.patch.object(regression, "_input_hash", return_value="input"), \
                    mock.patch.object(regression, "_func_src",
                                      return_value="WIRE_D =\nalu_tx = alu_rx = None"):
                out = io.StringIO()
                with redirect_stdout(out):
                    rc = regression.check(files=files, report_path=report)
            return rc, report.read_text(encoding="utf-8"), out.getvalue()

    def test_all_evidence_valid_passes_and_missing_terminal_is_not_faked(self):
        rc, report, stdout = self._run(self._records())
        self.assertEqual(rc, 0)
        self.assertIn("- 回归门禁：PASS", report)
        self.assertIn("- 数值回归：PASS", report)
        self.assertIn("- 收敛证据：PASS", report)
        self.assertIn("- 工程归档：PASS", report)
        self.assertIn("端子证据：PRESENT 0/4，terminal_verified 0/4", report)
        self.assertIn("端子证据：ABSENT", report)
        self.assertIn("written ", stdout)

    def test_echo_mismatch_even_with_matching_input_hash(self):
        for name, key, value in (("sq", "gap", 99), ("rect", "geomLout", "400"),
                                 ("dd", "freq", 85001), ("circular", "side", "tx"),
                                 ("circular", "rxSplit", True), ("dd", "N", None)):
            with self.subTest(name=name, key=key):
                records = self._records()
                records[name]["params"][key] = value
                self.assertNotEqual(self._run(records)[0], 0)

    def test_inconsistent_linked_matrix_is_not_evidence(self):
        for key, value in (("k", 0.95), ("k_raw", 0.98), ("M_raw", None), ("M_raw", 22.18)):
            with self.subTest(key=key):
                records = self._records()
                records["dd"][key] = value
                self.assertNotEqual(self._run(records)[0], 0)

    def test_non_true_convergence_fails(self):
        for value in (None, False, "true"):
            with self.subTest(converged=value):
                records = self._records()
                records["dd"]["solve_quality"]["converged"] = value
                rc, report, _ = self._run(records)
                self.assertNotEqual(rc, 0)
                self.assertIn("- 收敛证据：FAIL/NOT_VERIFIED", report)
                self.assertIn("- 回归门禁：FAIL", report)

    def test_dd_profile_reference_required(self):
        for key in ("convergence_source", "profile_file", "profile_sha256"):
            with self.subTest(key=key):
                records = self._records()
                del records["dd"]["solve_quality"][key]
                self.assertNotEqual(self._run(records)[0], 0)

    def test_invalid_pass_counts_rejected(self):
        for name, value in (("sq", 0), ("rect", None), ("sq", True), ("sq", 4),
                            ("circular", 5), ("dd", 9), ("dd", "7")):
            with self.subTest(name=name, value=value):
                records = self._records()
                records[name]["solve_quality"]["passes"] = value
                self.assertNotEqual(self._run(records)[0], 0)

    def test_invalid_raw_l_fails_without_crashing_or_inventing_zero(self):
        for value in (0, None, float("nan"), float("inf"), True, "59.90"):
            with self.subTest(value=value):
                records = self._records()
                records["dd"]["L_raw"] = value
                rc, report, _ = self._run(records)
                self.assertNotEqual(rc, 0)
                self.assertIn("- 数值回归：FAIL", report)
                if value != 0:
                    self.assertIn("raw —", report)

    def test_non_normal_completion_fails_even_if_converged_true(self):
        records = self._records()
        records["sq"]["solve_quality"]["status"] = "Completed with warnings"
        rc, report, _ = self._run(records)
        self.assertNotEqual(rc, 0)
        self.assertIn("求解状态：Completed with warnings（NOT_VERIFIED）", report)

    def test_non_true_project_saved_fails(self):
        for value in (False, None, "true"):
            with self.subTest(project_saved=value):
                records = self._records()
                records["rect"]["audit"]["project_saved"] = value
                rc, report, _ = self._run(records)
                self.assertNotEqual(rc, 0)
                self.assertIn("- 工程归档：FAIL/NOT_VERIFIED", report)
                self.assertIn("audit.project_saved=%r" % value, report)

    def test_missing_audit_or_project_saved_is_not_verified(self):
        for mode in ("missing_audit", "missing_project_saved"):
            with self.subTest(mode=mode):
                records = self._records()
                if mode == "missing_audit":
                    del records["dd"]["audit"]
                else:
                    del records["dd"]["audit"]["project_saved"]
                rc, report, _ = self._run(records)
                self.assertNotEqual(rc, 0)
                self.assertIn("工程归档：NOT_VERIFIED", report)
                self.assertIn("- 回归门禁：FAIL", report)

    def test_code_or_input_hash_mismatch_fails(self):
        for field in ("code_sha256", "input_sha256"):
            with self.subTest(field=field):
                records = self._records()
                records["dd"][field] = "stale"
                rc, report, _ = self._run(records)
                self.assertNotEqual(rc, 0)
                self.assertIn("- 代码/输入基线：FAIL", report)
                self.assertIn("- 回归门禁：FAIL", report)

    def test_terminal_evidence_present_but_unverified_is_reported(self):
        records = self._records()
        records["circular"]["terminal_evidence"] = {
            "terminal_verified": False,
            "terminal_verification": "NOT_VERIFIED",
        }
        rc, report, _ = self._run(records)
        self.assertEqual(rc, 0)
        self.assertIn("端子证据：PRESENT 1/4，terminal_verified 0/4", report)
        self.assertIn("terminal_verified=False", report)


if __name__ == "__main__":
    unittest.main(verbosity=2)
