# -*- coding: utf-8 -*-
"""Synthetic strict project-history migration tests (no real projects or files)."""
from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
POOL = Path(__file__).resolve().parents[1]
if str(POOL) not in sys.path:
    sys.path.insert(0, str(POOL))

from wpt_data_pool import DataPool  # noqa: E402
from wpt_pool_migration import (  # noqa: E402
    MigrationError,
    convert_legacy_payload,
    convert_project_history,
)

P1 = "11111111-1111-4111-8111-111111111111"
P2 = "22222222-2222-4222-8222-222222222222"


def seven_runs(pid1):
    return [
        {
            "id": "r01-explicit-p1",
            "projectId": pid1,
            "input": {"turnIns": 12},
            "results": {"fem3d": {"ok": True, "params": {"turnIns": 12}, "L": 12.5}},
        },
        {
            "id": "r02-no-project-id",
            "input": {"turnIns": 14},
            "results": {"fem3d": {"ok": True, "params": {"turnIns": 14}, "L": 8.2}},
        },
        {
            "id": "r03-result-only-p1",
            "input": {"turnIns": 16},
            "results": {"fem3d": {
                "projectId": pid1, "ok": True, "params": {"turnIns": 16}, "L": 6.1,
            }},
        },
        {
            "id": "r04-locked-no-id",
            "locked": True,
            "input": {"turnIns": 18},
            "results": {"fem3d": {"ok": True, "params": {"turnIns": 18}, "L": 4.4}},
        },
        {
            "id": "r05-explicit-zero-values",
            "input": {"OD": 0, "turnIns": 0, "N": 10},
            "results": {"fem3d": {
                "ok": True, "params": {"OD": 0, "turnIns": 0},
                "L": 0, "M": 0, "k": 0, "Rac": 0,
            }},
        },
        {
            "id": "r06-project-id-zero",
            "projectId": 0,
            "input": {"turnIns": 20},
            "results": {"fem3d": {"ok": True, "params": {"turnIns": 20}, "L": 2.2}},
        },
        {
            "id": "r07-locked-zero-no-id",
            "locked": 0,
            "input": {"turnIns": 22},
            "results": {"fem3d": {"ok": True, "params": {"turnIns": 22}, "L": 1.1}},
        },
    ]


def project(project_id, runs, name="同名工程"):
    return {
        "projectId": project_id,
        "name": name,
        "project": name,
        "input": {"shape": "circ", "OD": 100, "ID": 60, "N": 10},
        "runs": runs,
        "samples": [],
    }


def skipped_by_run(out):
    grouped = {}
    for item in out["report"]["skipped"]:
        grouped.setdefault(item.get("runIndex"), []).append(item)
    return grouped


class ProjectHistoryMigrationTests(unittest.TestCase):
    def test_numeric_owner_is_not_a_string_project_id(self):
        doc = project("0", [
            {"id": "a", "projectId": 0, "results": {"fem": {"L": 0}}},
            {"id": "b", "projectId": "0", "results": {"fem": {"projectId": 0, "L": 0}}},
            {"id": "c", "results": {"fem": {"projectId": "0", "L": 0}}},
        ])
        out = convert_project_history(doc, "0")
        self.assertEqual([r["runId"] for r in out["payload"]["projects"][0]["records"]], ["c"])
        self.assertEqual(out["report"]["summary"]["skipped"], 2)

    def test_seven_cases_p1_has_two_explicit_records_and_saveas_p2_has_zero(self):
        p1 = project(P1, seven_runs(P1))
        p2 = project(P2, copy.deepcopy(p1["runs"]))
        p1_before = copy.deepcopy(p1)
        p2_before = copy.deepcopy(p2)

        out1 = convert_project_history(p1, expected_project_id=P1)
        self.assertEqual(out1["payload"]["projects"][0]["projectId"], P1)
        self.assertEqual(out1["payload"]["projects"][0]["projectName"], "同名工程")
        records1 = out1["payload"]["projects"][0]["records"]
        self.assertEqual([r["runId"] for r in records1], ["r01-explicit-p1", "r03-result-only-p1"])
        self.assertEqual(out1["report"]["summary"]["converted"], 2)
        self.assertEqual(out1["report"]["summary"]["skipped"], 5)
        self.assertEqual(out1["report"]["summary"]["conflicts"], 0)
        self.assertEqual(out1["report"]["summary"]["rebuilt"], 0)
        skips1 = skipped_by_run(out1)
        self.assertEqual(skips1[1][0]["reason"], "project-id-missing")
        self.assertEqual(skips1[3][0]["reason"], "project-id-missing")
        self.assertEqual(skips1[4][0]["reason"], "project-id-missing")
        self.assertEqual(skips1[5][0]["reason"], "project-id-mismatch")
        self.assertEqual(skips1[6][0]["reason"], "project-id-missing")

        out2 = convert_project_history(p2, expected_project_id=P2)
        self.assertEqual(out2["payload"]["projects"][0]["projectId"], P2)
        self.assertEqual(out2["payload"]["projects"][0]["records"], [])
        self.assertEqual(out2["report"]["summary"]["converted"], 0)
        self.assertEqual(out2["report"]["summary"]["skipped"], 7)
        skips2 = skipped_by_run(out2)
        for index in (0, 2, 5):
            self.assertEqual(skips2[index][0]["reason"], "project-id-mismatch")
        for index in (1, 3, 4, 6):
            self.assertEqual(skips2[index][0]["reason"], "project-id-missing")

        self.assertEqual(p1, p1_before)
        self.assertEqual(p2, p2_before)
        # Top-level identity mismatch is rejected before any run is considered.
        with self.assertRaises(MigrationError):
            convert_project_history(p1, expected_project_id=P2)

    def test_p2_new_owned_results_keep_locked_and_explicit_zero(self):
        runs = [
            {
                "id": "p2-run-owned",
                "projectId": P2,
                "locked": True,
                "input": {"OD": 0, "turnIns": 0, "N": 4},
                "results": {"fem3d": {
                    "ok": True, "params": {"OD": 0, "turnIns": 0},
                    "L": 0, "M": 0, "Rac": 0,
                }},
            },
            {
                "id": "p2-result-owned",
                "input": {"turnIns": 0},
                "results": {"fem2d": {"ok": True, "params": {"turnIns": 0}, "L": 5.5, "projectId": P2}},
            },
        ]
        p2 = project(P2, runs, name="P2 新工程")
        before = copy.deepcopy(p2)
        out = convert_project_history(p2, P2)
        records = {r["runId"]: r for r in out["payload"]["projects"][0]["records"]}
        self.assertEqual(set(records), {"p2-run-owned", "p2-result-owned"})
        self.assertEqual(out["report"]["summary"]["converted"], 2)
        self.assertEqual(out["report"]["summary"]["skipped"], 0)
        first = records["p2-run-owned"]
        self.assertTrue(first["locked"])
        self.assertEqual(first["input"], {"OD": 0, "turnIns": 0, "N": 4})
        self.assertEqual(first["result"]["L"], 0)
        self.assertEqual(first["result"]["M"], 0)
        self.assertFalse(first["inputRebuilt"])
        second = records["p2-result-owned"]
        self.assertFalse(second["locked"])
        self.assertEqual(second["result"]["L"], 5.5)
        self.assertEqual(p2, before)

    def test_mixed_provenance_is_decided_per_result_without_borrowing_claims(self):
        runs = [
            {
                "id": "a-run-conflict-result-match",
                "projectId": P1,
                "results": {"fem3d": {"projectId": P2, "ok": True, "params": {"N": 1}, "L": 1}},
            },
            {
                "id": "b-run-match-result-conflict",
                "projectId": P2,
                "results": {"fem3d": {"projectId": P1, "ok": True, "params": {"N": 1}, "L": 2}},
            },
            {
                "id": "c-run-claim-covers-both",
                "projectId": P2,
                "results": {
                    "fem2d": {"ok": True, "params": {"N": 2}, "L": 3},
                    "fem3d": {"ok": True, "params": {"N": 3}, "L": 4},
                },
            },
            {
                "id": "d-sibling-result-not-borrowed",
                "results": {
                    "fem2d": {"ok": True, "params": {"N": 4}, "L": 5},
                    "fem3d": {"projectId": P2, "ok": True, "params": {"N": 5}, "L": 6},
                },
            },
            {
                "id": "e-no-claims",
                "results": {
                    "fem2d": {"ok": True, "params": {"N": 6}, "L": 7},
                    "fem3d": {"ok": True, "params": {"N": 7}, "L": 8},
                },
            },
            {
                "id": "f-one-conflict-one-match",
                "results": {
                    "fem2d": {"projectId": P1, "ok": True, "params": {"N": 8}, "L": 9},
                    "fem3d": {"projectId": P2, "ok": True, "params": {"N": 9}, "L": 10},
                },
            },
            {
                "id": "g-run-conflict-result-missing",
                "projectId": P1,
                "results": {"fem3d": {"ok": True, "params": {"N": 10}, "L": 11}},
            },
        ]
        p2 = project(P2, runs)
        before = copy.deepcopy(p2)
        out = convert_project_history(p2, P2)
        records = out["payload"]["projects"][0]["records"]
        got = sorted((r["runId"], r["source"]["id"]) for r in records)
        self.assertEqual(got, [
            ("c-run-claim-covers-both", "legacy-run:fem2d"),
            ("c-run-claim-covers-both", "legacy-run:fem3d"),
            ("d-sibling-result-not-borrowed", "legacy-run:fem3d"),
            ("f-one-conflict-one-match", "legacy-run:fem3d"),
        ])
        skips = skipped_by_run(out)
        self.assertEqual([(i, x["reason"]) for i in sorted(skips) for x in skips[i]], [
            (0, "project-id-mismatch"),
            (1, "project-id-mismatch"),
            (3, "project-id-missing"),
            (4, "project-id-missing"),
            (4, "project-id-missing"),
            (5, "project-id-mismatch"),
            (6, "project-id-mismatch"),
        ])
        self.assertEqual(out["report"]["summary"]["converted"], 4)
        self.assertEqual(out["report"]["summary"]["skipped"], 7)
        self.assertEqual(out["report"]["summary"]["conflicts"], 0)
        self.assertEqual(p2, before)

    def test_same_id_boundaries_alias_duplicate_and_original_objects(self):
        # Same explicit expected ID is accepted; invalid/missing top or expected IDs are rejected.
        good = project(P2, [{
            "id": "same-id-owned",
            "projectId": P2,
            "results": {"fem3d": {"ok": True, "params": {"N": 1}, "L": 1}},
        }], name="不同显示名")
        self.assertEqual(convert_project_history(good, P2)["report"]["summary"]["converted"], 1)
        self.assertEqual(convert_project_history(project=good, project_id=P2)["report"]["summary"]["converted"], 1)

        for bad_top in (None, "", "   ", 0, 123, {}, []):
            broken = project(bad_top, good["runs"])
            with self.subTest(bad_top=bad_top):
                with self.assertRaises(MigrationError):
                    convert_project_history(broken, P2)
        for bad_expected in (None, "", "   ", 0, 123, {}, []):
            with self.subTest(bad_expected=bad_expected):
                with self.assertRaises(MigrationError):
                    convert_project_history(good, bad_expected)
        missing_top = {"runs": good["runs"], "name": "P"}
        with self.assertRaises(MigrationError):
            convert_project_history(missing_top, P2)
        with self.assertRaises(MigrationError):
            convert_project_history("not-an-object", P2)

        # Alias conflicts remain conflicts, not records or ownership skips.
        alias_conflict = project(P2, [{
            "id": "alias-conflict",
            "projectId": P2,
            "results": {
                "fem": {"ok": True, "params": {"N": 1}, "L": 1},
                "fem2d": {"ok": True, "params": {"N": 1}, "L": 2},
            },
        }])
        alias_before = copy.deepcopy(alias_conflict)
        out_alias = convert_project_history(alias_conflict, P2)
        self.assertEqual(out_alias["report"]["summary"]["converted"], 0)
        self.assertEqual(out_alias["report"]["summary"]["conflicts"], 1)
        self.assertEqual(out_alias["report"]["conflicts"][0]["runId"], "alias-conflict")
        self.assertEqual(alias_conflict, alias_before)

        # Duplicate-identical and conflicting duplicate identity rules remain intact.
        duplicate_same = project(P2, [
            {"id": "dupe", "projectId": P2, "results": {"fem3d": {"ok": True, "L": 2}}},
            {"id": "dupe", "projectId": P2, "results": {"fem3d": {"ok": True, "L": 2}}},
        ])
        out_same = convert_project_history(duplicate_same, P2)
        self.assertEqual(out_same["report"]["summary"]["converted"], 1)
        self.assertEqual(out_same["report"]["summary"]["skipped"], 1)
        self.assertEqual(out_same["report"]["skipped"][0]["reason"], "duplicate-identical")

        duplicate_diff = project(P2, [
            {"id": "dupe", "projectId": P2, "results": {"fem3d": {"ok": True, "L": 2}}},
            {"id": "dupe", "projectId": P2, "results": {"fem3d": {"ok": True, "L": 3}}},
        ])
        out_diff = convert_project_history(duplicate_diff, P2)
        self.assertEqual(out_diff["report"]["summary"]["converted"], 0)
        self.assertEqual(out_diff["report"]["summary"]["conflicts"], 1)

    def test_legacy_api_default_compatibility_and_temp_pool_dry_run(self):
        legacy_runs = [{
            "id": "legacy-no-id",
            "locked": True,
            "input": {"turnIns": 0, "N": 5},
            "results": {"fem3d": {"ok": True, "params": {"turnIns": 0}, "L": 0}},
        }]
        legacy_before = copy.deepcopy(legacy_runs)
        legacy = convert_legacy_payload(project_id="legacy-project", project_name="旧接口", runs=legacy_runs)
        self.assertEqual(legacy["report"]["summary"]["converted"], 1)
        self.assertEqual(legacy["report"]["summary"]["skipped"], 0)
        self.assertEqual(legacy["payload"]["projects"][0]["records"][0]["runId"], "legacy-no-id")
        self.assertEqual(legacy_runs, legacy_before)

        p1 = project(P1, seven_runs(P1))
        strict = convert_project_history(p1, P1)
        with tempfile.TemporaryDirectory(prefix="wpt_project_history_pool_") as root:
            pool = DataPool(data_dir=root, current_project_id=P1)
            dry = pool.import_data(strict["payload"], dry_run=True)
            self.assertTrue(dry["dryRun"])
            self.assertEqual(pool.all(project_id=P1), [])
            imported = pool.import_data(strict["payload"])
            self.assertEqual(imported["added"], 2)
            stored = pool.all(project_id=P1)
            self.assertEqual({r["runId"] for r in stored}, {"r01-explicit-p1", "r03-result-only-p1"})
            self.assertEqual({r["projectId"] for r in stored}, {P1})


if __name__ == "__main__":
    unittest.main(verbosity=2)
