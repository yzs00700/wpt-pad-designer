from __future__ import annotations

import copy
import tempfile
import unittest

from wpt_data_pool import DataPool
from wpt_pool_migration import MigrationError, convert_legacy_payload


class LegacyMigrationTests(unittest.TestCase):
    def convert(self, **kwargs):
        base = {"project_id": "project-migration", "project_name": "Migration fixture"}
        base.update(kwargs)
        return convert_legacy_payload(**base)

    def test_project_identity_is_required(self):
        with self.assertRaises(MigrationError):
            convert_legacy_payload(project_id="", project_name="P")
        with self.assertRaises(MigrationError):
            convert_legacy_payload(project_id="P", project_name="")

    def test_fem2d_and_fem3d_are_distinct_and_rebuilt_from_their_own_params(self):
        run = {
            "id": "run-1",
            "ts": "2026-12-01T12:00:00Z",
            "locked": True,
            "results": {
                "fem2d": {"ok": True, "params": {"OD": 100, "turnIns": 0}, "L": 11.2, "M": None, "k": None},
                "fem3d": {"ok": True, "params": {"OD": 101, "turnIns": 0.2}, "L": 12.4, "M": 3.1, "k": 0.5},
            },
        }
        result = self.convert(runs=[run])
        records = result["payload"]["projects"][0]["records"]
        self.assertEqual(len(records), 2)
        by_source = {r["source"]["id"]: r for r in records}
        self.assertEqual(by_source["legacy-run:fem2d"]["input"], {"OD": 100, "turnIns": 0})
        self.assertEqual(by_source["legacy-run:fem3d"]["input"], {"OD": 101, "turnIns": 0.2})
        self.assertTrue(all(r["inputRebuilt"] for r in records))
        self.assertTrue(all(r["locked"] for r in records))
        self.assertIsNone(by_source["legacy-run:fem2d"]["result"]["M"])
        self.assertIsNone(by_source["legacy-run:fem2d"]["formulaVersion"])
        self.assertTrue(all(r["trainingUse"] == "none" for r in records))

    def test_explicit_input_and_zero_are_preserved_without_using_project_defaults(self):
        original = {"id": "run-2", "input": {"turnIns": 0, "N": 4}, "results": {"fem3d": {"ok": True, "params": {"turnIns": 9}, "L": 2}}}
        before = copy.deepcopy(original)
        record = self.convert(runs=[original])["payload"]["projects"][0]["records"][0]
        self.assertEqual(record["input"], {"turnIns": 0, "N": 4})
        self.assertFalse(record["inputRebuilt"])
        self.assertEqual(original, before)

    def test_missing_params_stays_missing_and_requires_review(self):
        record = self.convert(runs=[{"id": "run-3", "results": {"fem2d": {"L": 5}}}])["payload"]["projects"][0]["records"][0]
        self.assertIsNone(record["input"])
        self.assertTrue(record["inputRebuilt"])
        self.assertEqual(record["inputOrigin"], "missing")
        self.assertIn("review-required", record["tags"])
        self.assertEqual(record["trainingUse"], "none")

    def test_declared_measurement_is_forced_to_validation(self):
        document = {"source": "measured", "id": "bench-8", "input": {"gap": 3}, "L": 18.0}
        record = self.convert(validation_documents=[document])["payload"]["projects"][0]["records"][0]
        self.assertEqual(record["source"]["id"], "measurement:validation")
        self.assertEqual(record["trainingUse"], "validation")
        self.assertEqual(record["result"], document)

    def test_unknown_validation_document_is_not_guessed_as_measurement(self):
        doc = {"id": "opaque-1", "params": {"gap": 2}, "verified": {"tool": "solver"}, "L": 4}
        record = self.convert(validation_documents=[{"payload": doc, "source": "unknown"}])["payload"]["projects"][0]["records"][0]
        self.assertEqual(record["source"]["id"], "legacy-validation-json:validation")
        self.assertEqual(record["trainingUse"], "none")
        self.assertEqual(record["input"], {"gap": 2})
        self.assertTrue(record["inputRebuilt"])

    def test_validation_group_arrays_are_split_into_stable_independent_records(self):
        doc = {
            "date": "2026-12-07",
            "two_d": [{"job_id": "j2d-a", "L_uH": 7.2, "params": {"N": 8}}],
            "three_d": [{"job_id": "j3d-a", "L_uH": 8.1, "converged": True}],
            "thermal": [{"job_id": "jth-a", "hottest_C": 42.0}],
        }
        output = self.convert(validation_documents=[doc])
        records = output["payload"]["projects"][0]["records"]
        self.assertEqual(len(records), 3)
        self.assertEqual({r["source"]["id"] for r in records}, {
            "legacy-validation-json:fem2d", "legacy-validation-json:fem3d", "legacy-validation-json:thermal"
        })
        by_id = {r["runId"]: r for r in records}
        self.assertEqual(by_id["j2d-a"]["input"], {"N": 8})
        self.assertTrue(by_id["j2d-a"]["inputRebuilt"])
        self.assertIsNone(by_id["j3d-a"]["input"])
        self.assertTrue(all(r["trainingUse"] == "none" for r in records))

    def test_measured_coil_geometry_is_preserved_as_validation_input(self):
        doc = {
            "source": "用户实测 LCR 表（样例）",
            "coils": [{"id": "coil-1", "geometry": {"OD_mm": 107, "turns": 23}, "measured": {"Ls_uH": 31.368}}],
        }
        record = self.convert(validation_documents=[doc])["payload"]["projects"][0]["records"][0]
        self.assertEqual(record["source"]["id"], "measurement:measurement")
        self.assertEqual(record["trainingUse"], "validation")
        self.assertEqual(record["input"], {"OD_mm": 107, "turns": 23})
        self.assertFalse(record["inputRebuilt"])
        self.assertEqual(record["result"], doc["coils"][0])

    def test_failed_and_unknown_results_are_never_training_eligible(self):
        result = self.convert(runs=[{"id": "fail", "results": {"fem3d": {"ok": False, "params": {"N": 2}}}}, {"id": "unknown", "results": {"fem3d": {"L": 1}}}])
        records = result["payload"]["projects"][0]["records"]
        self.assertEqual(len(records), 2)
        self.assertTrue(all(r["trainingUse"] == "none" for r in records))
        states = {item["runId"]: item["state"] for item in result["report"]["converted"]}
        self.assertEqual(states, {"fail": "failed", "unknown": "unknown"})

    def test_identical_duplicate_is_skipped_and_conflicting_duplicate_quarantined(self):
        same = {"id": "dupe", "results": {"fem2d": {"ok": True, "params": {"N": 3}, "L": 8}}}
        output = self.convert(runs=[same, copy.deepcopy(same)])
        self.assertEqual(len(output["payload"]["projects"][0]["records"]), 1)
        self.assertEqual(output["report"]["summary"]["skipped"], 1)

        changed = copy.deepcopy(same)
        changed["results"]["fem2d"]["L"] = 9
        conflict = self.convert(runs=[same, changed])
        self.assertEqual(conflict["payload"]["projects"][0]["records"], [])
        self.assertEqual(len(conflict["report"]["conflicts"]), 1)

    def test_project_mismatch_is_reported_not_reassigned(self):
        output = self.convert(runs=[{"id": "foreign", "projectId": "other-project", "results": {"fem2d": {"ok": True}}}])
        self.assertEqual(output["payload"]["projects"][0]["records"], [])
        self.assertEqual(output["report"]["skipped"][0]["reason"], "project-id-mismatch")

    def test_anonymous_bad_number_does_not_drop_sibling_or_promote_failed_job(self):
        out=self.convert(validation_documents=[{"three_d":[
            {"L":float("nan")}, {"id":"a","ok":True,"solve_quality":{"converged":False}},
            {"id":"b","solve_quality":{"status":"not converged"}},
            {"id":"c","ok":True,"converged":None},
        ]}])
        self.assertEqual(out["report"]["skipped"][0]["itemIndex"],0)
        self.assertEqual({d["runId"]:d["state"] for d in out["report"]["converted"]},
                         {"a":"failed","b":"failed","c":"unknown"})

    def test_project_claims_are_checked_at_every_level(self):
        foreign = {"id":"wrong", "projectId":"other", "L":8}
        out = self.convert(
            runs=[{"id":"run","results":{"fem3d":foreign}}],
            validation_documents=[
                {"projectId":"project-migration", "payload":foreign},
                {"three_d":[foreign, {"id":"local","L":3}]},
            ])
        self.assertEqual([r["runId"] for r in out["payload"]["projects"][0]["records"]],["local"])
        self.assertEqual([r["reason"] for r in out["report"]["skipped"]],["project-id-mismatch"]*3)

    def test_measurement_markers_cannot_be_masked_by_device_or_wrapper(self):
        meter={"id":"instrument-A","type":"measured"}
        out=self.convert(validation_documents=[
            {"id":"bench", "source":meter, "L":3},
            {"source":"simulation", "payload":{"source":meter,"coils":[{"id":"coil","geometry":{"N":7}}]}},
            {"two_d":[{"id":"job", "source":meter,"params":{"turnIns":0}}]},
        ])
        records=out["payload"]["projects"][0]["records"]
        self.assertEqual(len(records),3)
        self.assertTrue(all(r["trainingUse"]=="validation" for r in records))
        with tempfile.TemporaryDirectory() as root:
            pool=DataPool(data_dir=root,current_project_id="project-migration")
            pool.import_data(out["payload"])
            self.assertTrue(all(not r["trainingEligible"] and r["trainingUse"]=="validation"
                                for r in pool.all()))
            self.assertEqual(pool.stats()["measurement"],3)

    def test_anonymous_records_are_stable_across_order_and_keep_own_input(self):
        a={"L":1,"input":{"turnIns":0},"params":{"turnIns":9}}
        b={"L":2,"input":{"turnIns":0.2}}
        def ids(rows):
            out=self.convert(validation_documents=[{"three_d":rows},{"L":3},{"L":4}])
            self.assertFalse(out["report"]["conflicts"])
            records=out["payload"]["projects"][0]["records"]
            self.assertEqual(len(records),4)
            self.assertEqual(next(r for r in records if r["result"]["L"]==1)["input"],a["input"])
            return {r["result"]["L"]:r["runId"] for r in records}
        self.assertEqual(ids([a,b,a]),ids([b,a]))

    def test_import_dry_run_real_import_and_replay_are_idempotent(self):
        output = self.convert(runs=[
            {"id": "run-a", "ts": "2026-12-01T00:00:00Z", "locked": True, "results": {"fem3d": {"ok": True, "params": {"turnIns": 0}, "L": 2}}},
            {"id": "run-b", "ts": "2026-12-02T00:00:00Z", "results": {"fem2d": {"ok": True, "params": {"turnIns": 0.2}, "L": 3}}},
        ])
        with tempfile.TemporaryDirectory() as root:
            pool = DataPool(data_dir=root, current_project_id="project-migration")
            dry = pool.import_data(output["payload"], dry_run=True)
            self.assertTrue(dry["dryRun"])
            self.assertEqual(len(pool.all(project_id="project-migration")), 0)
            first = pool.import_data(output["payload"])
            self.assertEqual(first["added"], 2)
            self.assertTrue(pool.all(project_id="project-migration")[0]["locked"] or pool.all(project_id="project-migration")[1]["locked"])
            replay = pool.import_data(output["payload"])
            self.assertEqual(replay["added"], 0)
            self.assertEqual(replay["updated"], 0)
            self.assertEqual(replay["unchanged"], 2)
            self.assertEqual(len(pool.all(project_id="project-migration")), 2)

    def test_empty_or_malformed_entries_are_reported_without_mutation(self):
        output = self.convert(runs=[None, {"id": "no-results"}, {"id": "bad", "results": {"fem2d": "not-object"}}])
        self.assertEqual(output["payload"]["projects"][0]["records"], [])
        self.assertEqual(output["report"]["summary"]["skipped"], 3)

    def test_runs_fem_alias_is_fem2d_with_snapshot_fields_preserved(self):
        fem = {
            "ok": True,
            "params": {"OD": 0, "turnIns": 0, "N": 10},
            "L": 0.0,
            "M": None,
            "k": None,
            "Rac": 0,
            "loss": {"core": 0, "copper": 0},
        }
        run = {
            "id": "snapshot-fem-1",
            "projectId": "project-migration",
            "locked": True,
            "input": {"OD": 0, "turnIns": 0, "N": 10},
            "results": {"fem": fem, "fem3d": None, "thermal": None},
        }
        before = copy.deepcopy(run)
        output = self.convert(runs=[run])
        records = output["payload"]["projects"][0]["records"]
        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual(record["runId"], "snapshot-fem-1")
        self.assertEqual(record["source"]["id"], "legacy-run:fem2d")
        self.assertTrue(record["locked"])
        self.assertEqual(record["input"], {"OD": 0, "turnIns": 0, "N": 10})
        self.assertFalse(record["inputRebuilt"])
        self.assertEqual(record["result"], fem)
        self.assertEqual(record["result"]["L"], 0.0)
        self.assertEqual(record["result"]["Rac"], 0)
        self.assertEqual(record["result"]["loss"], {"core": 0, "copper": 0})
        self.assertEqual(record["trainingUse"], "none")
        self.assertEqual(output["report"]["summary"]["converted"], 1)
        self.assertEqual(output["report"]["summary"]["skipped"], 0)
        self.assertEqual(output["report"]["summary"]["conflicts"], 0)
        self.assertEqual(output["report"]["converted"][0]["kind"], "fem2d")
        self.assertEqual(run, before)

    def test_validation_results_fem_alias_is_fem2d_with_snapshot_fields_preserved(self):
        fem = {
            "ok": True,
            "params": {"OD": 0},
            "L": 0,
            "M": 0,
            "k": 0,
            "Rac": 0,
            "extra": {"zero": 0},
        }
        document = {
            "id": "validation-snapshot-fem-1",
            "projectId": "project-migration",
            "locked": True,
            "input": {"OD": 0, "turnIns": 0},
            "results": {"fem": fem, "fem3d": None, "thermal": None},
        }
        output = self.convert(validation_documents=[document])
        records = output["payload"]["projects"][0]["records"]
        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual(record["runId"], "validation-snapshot-fem-1")
        self.assertEqual(record["source"]["id"], "legacy-validation-json:fem2d")
        self.assertTrue(record["locked"])
        self.assertEqual(record["input"], {"OD": 0, "turnIns": 0})
        self.assertFalse(record["inputRebuilt"])
        self.assertEqual(record["result"], fem)
        self.assertEqual(record["result"]["M"], 0)
        self.assertEqual(record["trainingUse"], "none")
        self.assertEqual(output["report"]["summary"]["converted"], 1)
        self.assertEqual(output["report"]["summary"]["skipped"], 0)
        self.assertEqual(output["report"]["summary"]["conflicts"], 0)
        self.assertEqual(output["report"]["converted"][0]["kind"], "fem2d")

    def test_fem_and_fem2d_dual_keys_deduplicate_and_conflict(self):
        fem = {"ok": True, "params": {"OD": 0}, "L": 0, "M": 0, "k": 0, "Rac": 0}
        equal_run = {
            "id": "dual-equal",
            "projectId": "project-migration",
            "locked": True,
            "input": {"OD": 0},
            "results": {
                "fem": copy.deepcopy(fem),
                "fem2d": copy.deepcopy(fem),
                "fem3d": None,
                "thermal": None,
            },
        }
        equal = self.convert(runs=[equal_run])
        equal_records = equal["payload"]["projects"][0]["records"]
        self.assertEqual(len(equal_records), 1)
        self.assertEqual(equal_records[0]["source"]["id"], "legacy-run:fem2d")
        self.assertEqual(equal_records[0]["result"], fem)
        self.assertEqual(equal["report"]["summary"]["converted"], 1)
        self.assertEqual(equal["report"]["summary"]["skipped"], 0)
        self.assertEqual(equal["report"]["summary"]["conflicts"], 0)

        different = copy.deepcopy(fem)
        different["L"] = 0.5
        conflict_run = copy.deepcopy(equal_run)
        conflict_run["id"] = "dual-conflict"
        conflict_run["results"]["fem2d"] = different
        conflict = self.convert(runs=[conflict_run])
        self.assertEqual(conflict["payload"]["projects"][0]["records"], [])
        self.assertEqual(conflict["report"]["summary"]["converted"], 0)
        self.assertEqual(conflict["report"]["summary"]["skipped"], 0)
        self.assertEqual(conflict["report"]["summary"]["conflicts"], 1)
        self.assertEqual(len(conflict["report"]["conflicts"]), 1)
        entry = conflict["report"]["conflicts"][0]
        self.assertEqual(entry["runId"], "dual-conflict")
        self.assertEqual(entry["sourceKey"], "legacy-run:fem2d")

    def test_validation_results_alias_dedup_conflict_and_null_sibling(self):
        fem = {"ok": True, "params": {"OD": 0}, "L": 0, "M": 0, "k": 0, "Rac": 0}
        equal_doc = {
            "id": "validation-dual-equal",
            "projectId": "project-migration",
            "input": {"OD": 0},
            "results": {
                "fem": copy.deepcopy(fem),
                "fem2d": copy.deepcopy(fem),
                "fem3d": None,
                "thermal": None,
            },
        }
        equal = self.convert(validation_documents=[equal_doc])
        equal_records = equal["payload"]["projects"][0]["records"]
        self.assertEqual(len(equal_records), 1)
        self.assertEqual(equal_records[0]["source"]["id"], "legacy-validation-json:fem2d")
        self.assertEqual(equal["report"]["summary"]["converted"], 1)
        self.assertEqual(equal["report"]["summary"]["skipped"], 0)
        self.assertEqual(equal["report"]["summary"]["conflicts"], 0)

        different = copy.deepcopy(fem)
        different["L"] = 0.25
        conflict_doc = copy.deepcopy(equal_doc)
        conflict_doc["id"] = "validation-dual-conflict"
        conflict_doc["results"]["fem2d"] = different
        conflict = self.convert(validation_documents=[conflict_doc])
        self.assertEqual(conflict["payload"]["projects"][0]["records"], [])
        self.assertEqual(conflict["report"]["summary"]["converted"], 0)
        self.assertEqual(conflict["report"]["summary"]["skipped"], 0)
        self.assertEqual(conflict["report"]["summary"]["conflicts"], 1)
        entry = conflict["report"]["conflicts"][0]
        self.assertEqual(entry["runId"], "validation-dual-conflict")
        self.assertEqual(entry["sourceKey"], "legacy-validation-json:fem2d")

        null_doc = {
            "id": "validation-null-alias",
            "projectId": "project-migration",
            "input": {"OD": 0},
            "results": {
                "fem": None,
                "fem2d": copy.deepcopy(fem),
                "fem3d": None,
                "thermal": None,
            },
        }
        null_out = self.convert(validation_documents=[null_doc])
        null_records = null_out["payload"]["projects"][0]["records"]
        self.assertEqual(len(null_records), 1)
        self.assertEqual(null_records[0]["source"]["id"], "legacy-validation-json:fem2d")
        self.assertEqual(null_out["report"]["summary"]["converted"], 1)
        self.assertEqual(null_out["report"]["summary"]["skipped"], 0)
        self.assertEqual(null_out["report"]["summary"]["conflicts"], 0)

    def test_fem_alias_null_sibling_does_not_mask_and_fem3d_is_independent(self):
        fem = {"ok": True, "params": {"OD": 0}, "L": 0, "M": 0, "k": 0, "Rac": 0}
        fem3d = {"ok": True, "params": {"OD": 0.2}, "L": 0.0, "M": 0.0, "k": 0.0, "Rac": 0.0}
        run = {
            "id": "snapshot-fem-3d",
            "projectId": "project-migration",
            "locked": True,
            "input": {"OD": 0, "turnIns": 0},
            "results": {
                "fem": copy.deepcopy(fem),
                "fem2d": None,
                "fem3d": copy.deepcopy(fem3d),
                "thermal": None,
            },
        }
        output = self.convert(runs=[run])
        records = output["payload"]["projects"][0]["records"]
        self.assertEqual(len(records), 2)
        by_source = {record["source"]["id"]: record for record in records}
        self.assertEqual(set(by_source), {"legacy-run:fem2d", "legacy-run:fem3d"})
        self.assertEqual(by_source["legacy-run:fem2d"]["result"], fem)
        self.assertEqual(by_source["legacy-run:fem3d"]["result"], fem3d)
        self.assertTrue(all(record["locked"] for record in records))
        self.assertEqual(output["report"]["summary"]["converted"], 2)
        self.assertEqual(output["report"]["summary"]["skipped"], 0)
        self.assertEqual(output["report"]["summary"]["conflicts"], 0)

        reverse_run = {
            "id": "snapshot-fem2d-null-fem",
            "projectId": "project-migration",
            "input": {"OD": 0, "turnIns": 0},
            "results": {
                "fem": None,
                "fem2d": copy.deepcopy(fem),
                "fem3d": None,
                "thermal": None,
            },
        }
        reverse = self.convert(runs=[reverse_run])
        reverse_records = reverse["payload"]["projects"][0]["records"]
        self.assertEqual(len(reverse_records), 1)
        self.assertEqual(reverse_records[0]["source"]["id"], "legacy-run:fem2d")
        self.assertEqual(reverse["report"]["summary"]["converted"], 1)
        self.assertEqual(reverse["report"]["summary"]["skipped"], 0)
        self.assertEqual(reverse["report"]["summary"]["conflicts"], 0)

if __name__ == "__main__":
    unittest.main()
