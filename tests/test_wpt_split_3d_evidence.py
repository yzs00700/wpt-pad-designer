"""Check the archived Maxwell split run against the actual AEDT model manifest."""
import json
import math
from pathlib import Path
import unittest

from wpt_contract import validate_3d_payload


ROOT = Path(__file__).resolve().parents[1]


class Split3dEvidenceTests(unittest.TestCase):
    def test_split_matrix_and_layer_manifest(self):
        def load(kind):
            return json.loads((ROOT / f"validation_split_sq_rect_{kind}.json").read_text(encoding="utf-8"))

        req, result = load("request"), load("result")
        self.assertEqual(validate_3d_payload(req), [])
        self.assertTrue(result["ok"])
        self.assertTrue(result["solve_quality"]["converged"])
        self.assertNotEqual(result["L"], result["L2"])
        self.assertAlmostEqual(result["M"] / math.sqrt(result["L"] * result["L2"]),
                               result["k"], delta=0.002)
        params = result["params"]
        objects = {row["name"]: row for row in result["model_objects"]}
        for side, spec, actual in (("tx", req, params), ("rx", req["rx"], params["rx"])):
            self.assertIn(side + "_spiral", objects)
            for key in ("shape", "N", "geomLout", "geomWout", "geomLin", "geomWin"):
                self.assertEqual(actual[key], spec[key], (side, key))
            for tag, flag in (("pi", "insOn"), ("fer", "ferOn"), ("tim", "timOn"), ("alu", "aluOn")):
                self.assertEqual(tag + "_" + side in objects, spec[flag], (side, tag))
            plate = objects["fer_" + side]
            self.assertEqual((plate["dx"], plate["dy"], plate["dz"]),
                             (spec["DferL"], spec["Dfer"], spec["tf"]))
        # This fixture has no RX insulation; the backing starts 0.05 mm above RX.
        gap = objects["fer_rx"]["zmin"] - params["coilH3D"] - params["rx"]["coilH3D"] - 0.05
        self.assertAlmostEqual(gap, req["gap"], places=2)
