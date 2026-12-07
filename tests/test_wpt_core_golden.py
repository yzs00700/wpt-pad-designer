# -*- coding: utf-8 -*-
"""Characterization baseline for computeCore.

The fixture is captured from the browser with tests/compute_core_snapshot.js
(or the equivalent page evaluate).  It is not a re-implementation; it is the
golden output a future extraction must match.
"""
from __future__ import annotations

import json
import math
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
FIXTURE = HERE / "tests" / "fixtures" / "wpt_compute_core_golden_20261207.json"


class ComputeCoreGoldenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = json.loads(FIXTURE.read_text(encoding="utf-8"))
        cls.rows = {r["name"]: r for r in cls.data["rows"]}

    def test_fixture_shape(self):
        self.assertEqual(self.data["count"], 23)
        self.assertEqual(len(self.rows), 23)
        self.assertEqual({r["shape"] for r in self.rows.values()}, {"circ", "rect", "sq"})

    def test_numeric_outputs_are_finite(self):
        keys = ("L", "M", "k", "Pcu", "Peddy", "Pcore", "Bmax", "dT", "etaCoil", "hEff")
        for name, row in self.rows.items():
            for key in keys:
                self.assertIn(key, row, (name, key))
                self.assertTrue(math.isfinite(float(row[key])), (name, key))
            self.assertGreater(row["L"], 0)
            self.assertGreater(row["M"], 0)
            self.assertTrue(0 < row["k"] < 1)

    def test_copper_loss_tracks_power(self):
        p1 = self.rows["circ_P1000"]["Pcu"]
        p3 = self.rows["circ_P3000"]["Pcu"]
        p6 = self.rows["circ_P6000"]["Pcu"]
        self.assertLess(p1, p3)
        self.assertLess(p3, p6)
        self.assertGreater(p3, p1 * 3.0)
        self.assertGreater(p6, p3 * 2.0)

    def test_gap_changes_coupling_monotonically(self):
        self.assertGreater(self.rows["circ_gap20"]["k"], self.rows["circ_gap30"]["k"])
        self.assertGreater(self.rows["circ_gap30"]["k"], self.rows["circ_gap50"]["k"])

    def test_rect_and_square_dimensions(self):
        rect = self.rows["rect_300x200_gap30"]
        self.assertEqual((rect["geomLout"], rect["geomWout"]), (300, 200))
        self.assertEqual((rect["geomLin"], rect["geomWin"]), (150, 100))
        sq = self.rows["sq_250_gap30"]
        self.assertEqual((sq["geomLout"], sq["geomWout"]), (250, 250))
        self.assertEqual((sq["geomLin"], sq["geomWin"]), (100, 100))

    def test_active_cooling_changes_h_eff(self):
        self.assertGreater(self.rows["circ_cool_active"]["hEff"],
                           self.rows["circ_cool_passive"]["hEff"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
