# -*- coding: utf-8 -*-
"""P1-4 evidence: one real 2D, 3D and thermal chain with stored hashes."""
from __future__ import annotations

import json
import math
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
EVIDENCE = HERE / "validation_chain_20261207.json"


class ChainEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not EVIDENCE.exists():
            raise unittest.SkipTest("chain evidence file is not present")
        cls.data = json.loads(EVIDENCE.read_text(encoding="utf-8"))

    def test_2d_jobs_are_real_and_in_range(self):
        rows = self.data["two_d"]
        self.assertEqual(len(rows), 2)
        expected = {
            30.0: (70.0, 75.0, 49.0, 54.0, 0.69, 0.72),
            20.0: (84.0, 88.0, 68.0, 72.0, 0.80, 0.83),
        }
        for row in rows:
            self.assertEqual(len(row["input_sha256"]), 64)
            self.assertEqual(len(row["output_sha256"]), 64)
            self.assertGreater(row["seconds"], 0)
            for key in ("L_uH", "M_uH", "k"):
                self.assertTrue(math.isfinite(row[key]), key)
            l0, l1, m0, m1, k0, k1 = expected[row["gap_mm"]]
            self.assertTrue(l0 <= row["L_uH"] <= l1, row)
            self.assertTrue(m0 <= row["M_uH"] <= m1, row)
            self.assertTrue(k0 <= row["k"] <= k1, row)
        by_gap = {row["gap_mm"]: row for row in rows}
        self.assertGreater(by_gap[20.0]["L_uH"], by_gap[30.0]["L_uH"])

    def test_3d_jobs_are_done_and_converged(self):
        rows = self.data["three_d"]
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(row["status"], "done")
            self.assertTrue(row["job_id"].startswith("j3d_"))
            self.assertGreater(row["L_uH"], 0)
            self.assertTrue(row["converged"])
            self.assertEqual(len(row["input_sha256"]), 64)

    def test_thermal_jobs_have_objects_and_status(self):
        rows = self.data["thermal"]
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertEqual(row["status"], "done")
            self.assertTrue(row["job_id"].startswith("j3t_"))
            self.assertTrue(row["objects"])
            self.assertEqual(row["geometry_mode"], "as-drawn-shape")
            self.assertEqual(row["htc_status"], "NOT_VERIFIED")
            self.assertEqual(len(row["output_sha256"]), 64)


if __name__ == "__main__":
    unittest.main(verbosity=2)
