# -*- coding: utf-8 -*-
"""P1-1 evidence: thermal and Maxwell jobs use the same source envelope."""
from __future__ import annotations

import json
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
EVIDENCE = HERE / "validation_thermal_geometry_20261207.json"


class GeometryEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not EVIDENCE.exists():
            raise unittest.SkipTest("geometry evidence file is not present")
        cls.data = json.loads(EVIDENCE.read_text(encoding="utf-8"))

    def test_thermal_jobs_build_rectangular_rings(self):
        rows = self.data.get("thermal") or []
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertIsNotNone(row, row)
            self.assertEqual(row["status"], "done")
            self.assertTrue(str(row["job_id"]).startswith("j3t_"))
            self.assertEqual(row["geometry_mode"], "as-drawn-shape")
            self.assertEqual(row["geometry_build"]["coil_build"], "rect-ring")
            self.assertIn(row["coil_shape"], ("sq", "rect"))
            self.assertTrue(row["objects"])
            self.assertTrue(row["thermal_note"])

    def test_maxwell_jobs_are_real_and_done(self):
        rows = self.data.get("maxwell") or []
        self.assertEqual(len(rows), 2)
        for row in rows:
            self.assertIsNotNone(row, row)
            self.assertEqual(row["status"], "done")
            self.assertTrue(str(row["job_id"]).startswith("j3d_"))
            self.assertGreater(row["L_uH"], 0)
            self.assertIn(row["params"]["shape"], ("sq", "rect"))

    def test_maxwell_and_thermal_share_source_dimensions(self):
        thermal = {row["coil_shape"]: row for row in self.data["thermal"]}
        for row in self.data["maxwell"]:
            shape = row["params"]["shape"]
            source = thermal[shape]["geometry_build"]["coil_source_outer_mm"]
            self.assertEqual(source, [row["params"]["geomLout"], row["params"]["geomWout"]])


if __name__ == "__main__":
    unittest.main(verbosity=2)
