# -*- coding: utf-8 -*-
"""2026 R2 Phase 0：结构分类、数据模型与旧工程迁移。"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import wpt_contract as contract  # noqa: E402
import wpt_projects as projects  # noqa: E402
import wpt_structure as structure  # noqa: E402


class StructureDerivationTests(unittest.TestCase):
    def test_legacy_shapes_map_to_structures(self):
        cases = (
            ({"shape": "circ"}, "single", "circ"),
            ({"shape": "rect"}, "single", "rect"),
            ({"shape": "sq"}, "single", "sq"),
            ({"shape": "dd", "ddType": "dd"}, "dd", ""),
            ({"shape": "dd", "ddType": "ddq"}, "ddq", ""),
            ({"shape": "dd", "ddType": "bp"}, "legacy_bp", ""),
            ({"shape": "dd"}, "dd", ""),
            ({}, "", ""),
        )
        for data, expected_type, expected_coil in cases:
            info = structure.derive_structure(data)
            self.assertEqual(info["structureType"], expected_type, data)
            self.assertEqual(info["coilShape"], expected_coil, data)

    def test_explicit_structure_type_wins(self):
        info = structure.derive_structure(
            {"structureType": "ddq", "shape": "dd", "ddType": "ddq"})
        self.assertEqual(info["structureType"], "ddq")
        self.assertEqual(structure.structure_shape({"structureType": "ddq"}), "dd")

    def test_normalize_inputs_does_not_mutate_and_keeps_geometry(self):
        legacy = {"shape": "rect", "geomLout": 300, "geomWout": 200, "nLayer": 3}
        out = structure.normalize_inputs(legacy)
        self.assertNotIn("structureType", legacy)
        self.assertEqual(legacy["geomLout"], 300)
        self.assertEqual(out["structureType"], "single")
        self.assertEqual(out["coilShape"], "rect")
        self.assertEqual(out["geomLout"], 300)
        self.assertEqual(out["nLayer"], 3)

    def test_nlayer_is_not_used_for_structure_or_array(self):
        out = structure.normalize_inputs({"shape": "circ", "nLayer": 4})
        self.assertEqual(out["nLayer"], 4)
        self.assertEqual(out["structureType"], "single")
        self.assertNotIn("arrayCount", out)


class StructureValidationTests(unittest.TestCase):
    def test_single_coil_shapes_are_valid(self):
        for shape in ("circ", "rect", "sq"):
            errors = structure.validate_structure({"structureType": "single", "shape": shape})
            self.assertEqual(errors, [], shape)

    def test_dd_ddq_are_still_locked_in_phase_0(self):
        for data, expected in (
            ({"shape": "dd", "ddType": "dd"}, "DD/DDQ/BP"),
            ({"shape": "dd", "ddType": "ddq"}, "DD/DDQ/BP"),
            ({"structureType": "dd", "shape": "dd"}, "DD/DDQ/BP"),
        ):
            errors = structure.validate_structure(data)
            self.assertTrue(any(expected in e for e in errors), (data, errors))

    def test_bp_is_read_only_and_removed_from_new_designs(self):
        errors = structure.validate_structure({"shape": "dd", "ddType": "bp"})
        self.assertTrue(any("BP" in e and "只读" in e for e in errors), errors)

    def test_array_is_not_open_until_phase_3(self):
        errors = structure.validate_structure({
            "structureType": "array", "shape": "rect", "coilShape": "rect",
            "arrayLayout": "tile", "arrayCount": 2, "arrayActiveTx": 1,
        })
        self.assertTrue(any("Phase 3" in e for e in errors), errors)

    def test_array_field_bounds(self):
        base = {"structureType": "array", "shape": "rect", "coilShape": "rect"}
        bad = (
            {"arrayLayout": "diagonal"},
            {"arrayCount": 4},
            {"arrayCount": 2, "arrayActiveTx": 3},
            {"arrayCount": 2, "arrayActiveTx": 0},
        )
        for extra in bad:
            data = dict(base)
            data.update(extra)
            errors = structure.validate_structure(data)
            self.assertTrue(errors, extra)

    def test_conflicting_structure_and_shape_are_rejected(self):
        errors = structure.validate_structure({"structureType": "single", "shape": "dd"})
        self.assertTrue(any("冲突" in e for e in errors), errors)
        errors = structure.validate_structure(
            {"structureType": "single", "shape": "circ", "coilShape": "rect"})
        self.assertTrue(any("不一致" in e for e in errors), errors)


class ContractIntegrationTests(unittest.TestCase):
    def base(self):
        return {
            "shape": "circ", "side": "both", "OD": 250, "ID": 67.9, "N": 12,
            "gap": 30, "freq": 85000, "tf": 3, "ta": 3, "Dfer": 300,
            "DferL": 300, "Dalu": 291, "DaluL": 291, "timD": 291, "timL": 291,
            "ins": 0.25, "tim": 0.5, "ferMu": 3300, "aluSig": 3.55e7,
            "coilH": 7.54, "tile": 100, "gapTile": 0.1, "copperEqD": 5.48,
            "bundleOD": 7.39, "lead_mm": 80, "regionMode": "fast",
        }

    def test_legacy_single_payload_stays_valid(self):
        self.assertEqual(contract.validate_3d_payload(self.base()), [])

    def test_explicit_single_structure_is_valid(self):
        q = self.base()
        q.update({"structureType": "single", "coilShape": "circ"})
        self.assertEqual(contract.validate_3d_payload(q), [])

    def test_rect_single_structure_requires_dimensions(self):
        q = self.base()
        q.update({"shape": "rect", "structureType": "single", "coilShape": "rect"})
        errors = contract.validate_3d_payload(q)
        self.assertTrue(any("geomLout" in e for e in errors), errors)

    def test_dd_still_rejected_by_contract(self):
        q = self.base()
        q.update({"shape": "dd", "structureType": "dd", "ddType": "dd", "ddL": 400, "ddW": 220})
        errors = contract.validate_3d_payload(q)
        self.assertTrue(any("DD/DDQ/BP" in e for e in errors), errors)

    def test_array_rejected_with_clear_reason(self):
        q = self.base()
        q.update({"shape": "rect", "structureType": "array", "coilShape": "rect",
                  "arrayLayout": "tile", "arrayCount": 2, "arrayActiveTx": 1})
        errors = contract.validate_3d_payload(q)
        self.assertTrue(any("Phase 3" in e for e in errors), errors)


class ProjectMigrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wpt_structure_projects_")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_legacy_project_is_migrated_in_memory_only(self):
        directory = projects.current_projects_dir(self.tmp)
        directory.mkdir(parents=True, exist_ok=True)
        legacy = {
            "name": "旧矩形", "project": "旧项目",
            "input": {"shape": "rect", "geomLout": 300, "geomWout": 200, "nLayer": 3},
            "results": {"fem": {"L": 12.3}}, "runs": [],
        }
        path = directory / "旧矩形.wptproj"
        path.write_text(json.dumps(legacy, ensure_ascii=False), encoding="utf-8")
        on_disk_before = json.loads(path.read_text(encoding="utf-8"))
        loaded = projects.load_project(path.name, self.tmp)["project"]
        self.assertEqual(loaded["input"]["structureType"], "single")
        self.assertEqual(loaded["input"]["coilShape"], "rect")
        self.assertEqual(loaded["input"]["geomLout"], 300)
        self.assertEqual(loaded["input"]["nLayer"], 3)
        self.assertNotIn("schema_version", loaded)
        self.assertEqual(json.loads(path.read_text(encoding="utf-8")), on_disk_before)

    def test_save_persists_schema_version_and_keeps_geometry(self):
        saved = projects.save_project({
            "name": "迁移保存",
            "project": {"input": {"shape": "circ", "OD": 250, "N": 12}},
        }, self.tmp)
        stored = json.loads(Path(saved["path"]).read_text(encoding="utf-8"))
        self.assertEqual(stored["schema_version"], 2)
        self.assertEqual(stored["input"]["structureType"], "single")
        self.assertEqual(stored["input"]["coilShape"], "circ")
        self.assertEqual(stored["input"]["OD"], 250)
        self.assertEqual(stored["input"]["N"], 12)

    def test_bp_project_migrates_to_read_only_structure(self):
        directory = projects.current_projects_dir(self.tmp)
        directory.mkdir(parents=True, exist_ok=True)
        legacy = {"name": "旧BP", "input": {"shape": "dd", "ddType": "bp", "ddL": 400}}
        path = directory / "旧BP.wptproj"
        path.write_text(json.dumps(legacy, ensure_ascii=False), encoding="utf-8")
        loaded = projects.load_project(path.name, self.tmp)["project"]
        self.assertEqual(loaded["input"]["structureType"], "legacy_bp")
        self.assertEqual(loaded["input"]["ddType"], "bp")
        errors = structure.validate_structure(loaded["input"])
        self.assertTrue(any("只读" in e for e in errors), errors)


if __name__ == "__main__":
    unittest.main(verbosity=2)
