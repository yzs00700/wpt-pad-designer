# -*- coding: utf-8 -*-
"""WPT9-B 数据池核心离线测试。

所有记录均为合成夹具；临时根目录固定在 tests/.tmp_wpt_data_pool，
通过 WPT_DATA_DIR 与显式 data_dir 隔离，不读取任何用户记录。
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path

from wpt_data_pool import (
    ALL_PROJECTS,
    EXPORT_KIND,
    METRIC_NAMES,
    SCHEMA_VERSION,
    CorruptionError,
    DataPool,
    ImportConflictError,
    LockedRecordError,
    SchemaVersionError,
    ValidationError,
)


TEST_DIR = Path(__file__).resolve().parent
TMP_ROOT = TEST_DIR / ".tmp_wpt_data_pool"
DEFAULT_INPUT = {
    "freqHz": 85000,
    "turnIns": 0,
    "gapMm": 20.0,
    "parallelWires": 1,
    "windingLayers": 1,
}
DEFAULT_RESULT = {
    "L": 60e-6,
    "L2": 20e-6,
    "M": 12e-6,
    "k": 0.4,
    "Rac": 0.8,
    "converged": True,
    "params": {"freq": 85000, "gap": 20.0},
}


class DataPoolCoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        TMP_ROOT.mkdir(parents=True, exist_ok=True)

    @classmethod
    def tearDownClass(cls):
        try:
            TMP_ROOT.rmdir()
        except OSError:
            pass

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="case-", dir=str(TMP_ROOT))
        self.tmp = Path(self._tmp.name)
        self.data_dir = self.tmp / "data"
        self._old_env = {
            key: os.environ.get(key) for key in ("WPT_DATA_DIR", "WPT_PROJECTS_DIR")
        }
        os.environ["WPT_DATA_DIR"] = str(self.data_dir)
        os.environ["WPT_PROJECTS_DIR"] = str(self.tmp / "projects")
        self.pool = DataPool(self.data_dir, current_project_id="proj-alpha")

    def tearDown(self):
        for key, value in self._old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tmp.cleanup()

    def add_record(
        self,
        pool: DataPool | None = None,
        *,
        project_id: str = "proj-alpha",
        project_name: str = "同名工程",
        case_id: str | None = "case-1",
        run_id: str = "run-1",
        source="2d",
        input_value=None,
        result_value=None,
        analytic=None,
        formula_version="2d-v1",
        quality="ok",
        tags=None,
        training_use=None,
    ):
        owner = pool if pool is not None else self.pool
        return owner.record(
            copy.deepcopy(DEFAULT_INPUT if input_value is None else input_value),
            project_id=project_id,
            project_name=project_name,
            case_id=case_id,
            run_id=run_id,
            source=source,
            result=copy.deepcopy(DEFAULT_RESULT if result_value is None else result_value),
            analytic=analytic,
            formula_version=formula_version,
            quality=quality,
            tags=tags,
            training_use=training_use,
        )

    def test_01_submit_snapshot_replay_and_complete_are_idempotent(self):
        pool = DataPool(self.tmp / "replay-root", current_project_id="proj-replay")
        submitted_input = {
            "rxEnabled": False,
            "turnIns": 0,
            "freqHz": 85000,
            "rx": {"turns": 0, "bundleInput": 0},
        }
        source = {"type": "2d", "engine": "synthetic-fixture"}
        submission = pool.submit(
            submitted_input,
            project_id="proj-replay",
            project_name="重放工程",
            case_id="case-replay",
            run_id="run-replay",
            source=source,
            tags=["tag-a", "tag-a"],
            training_use="training",
        )
        self.assertEqual(submission.state, "pending")
        self.assertFalse(submission.replayed)
        self.assertEqual(submission.tags, ["tag-a"])
        self.assertEqual(submission.source_key, "2d")

        # 模拟提交后页面继续修改同一份输入对象；结果到达时不得读取新值。
        submitted_input["freqHz"] = 123000
        submitted_input["rx"]["turns"] = 99
        changed_input = copy.deepcopy(submitted_input)
        pending_replay = pool.submit(
            changed_input,
            project_id="proj-replay",
            project_name="重放工程",
            case_id="case-replay",
            run_id="run-replay",
            source={"type": "2d", "engine": "another-callback"},
            tags=["other"],
        )
        self.assertTrue(pending_replay.replayed)
        self.assertEqual(pending_replay.submission_id, submission.submission_id)
        self.assertEqual(pending_replay.input["freqHz"], 85000)
        self.assertEqual(pending_replay.input["rx"]["turns"], 0)

        raw_result = {
            "L": 60e-6,
            "L_raw": 61e-6,
            "M": None,
            "k": None,
            "converged": True,
            "params": {"freq": 85000, "turnIns": 0},
            "raw_rows": [{"index": 0, "value": 0}],
        }
        record = pool.complete(
            pending_replay,
            raw_result,
            analytic={"L": 60e-6, "M": None},
            formula_version="2d-v1",
            quality="A",
            tags=["tag-a"],
        )
        self.assertEqual(record["input"]["freqHz"], 85000)
        self.assertEqual(record["input"]["rx"]["turns"], 0)
        self.assertEqual(record["input"]["rx"]["bundleInput"], 0)
        self.assertEqual(record["result"], raw_result)
        self.assertIsNone(record["result"]["M"])
        self.assertEqual(record["inputOrigin"], "submitted")
        self.assertEqual(record["source"], source)
        self.assertEqual(record["formulaVersion"], "2d-v1")
        self.assertEqual(record["quality"], "A")
        self.assertFalse(record["locked"])
        self.assertEqual(record["status"], "draft")

        completed_replay = pool.submit(
            changed_input,
            project_id="proj-replay",
            case_id="case-replay",
            run_id="run-replay",
            source={"type": "2d", "engine": "late-duplicate"},
        )
        self.assertEqual(completed_replay.state, "completed")
        self.assertTrue(completed_replay.replayed)
        self.assertEqual(completed_replay.sample_id, record["sampleId"])
        self.assertEqual(completed_replay.input["freqHz"], 85000)

        completed_again = pool.complete(
            submission,
            raw_result,
            analytic={"L": 60e-6, "M": None},
            formula_version="2d-v1",
            quality="A",
            tags=["tag-a"],
        )
        self.assertEqual(completed_again["sampleId"], record["sampleId"])
        self.assertEqual(completed_again["revision"], record["revision"])
        self.assertEqual(pool.stats(project_id="proj-replay")["total"], 1)

        # 直接 record 重放仍命中同一运行身份，且继续使用首次提交时快照。
        direct_replay = pool.record(
            changed_input,
            project_id="proj-replay",
            project_name="重放工程",
            case_id="case-replay",
            run_id="run-replay",
            source={"type": "2d", "engine": "third-callback"},
            result=raw_result,
            analytic={"L": 60e-6, "M": None},
            formula_version="2d-v1",
            quality="A",
            tags=["tag-a"],
            training_use="training",
        )
        self.assertEqual(direct_replay["sampleId"], record["sampleId"])
        self.assertEqual(direct_replay["input"]["freqHz"], 85000)
        self.assertEqual(len(pool.all(project_id="proj-replay")), 1)

    def test_02_same_project_name_different_ids_are_isolated(self):
        pool = self.pool
        a = self.add_record(
            pool,
            project_id="project-A",
            project_name="同名工程",
            run_id="shared-run",
            input_value={"marker": "A", "turnIns": 0},
            result_value={"L": 1.0, "converged": True},
        )
        b = self.add_record(
            pool,
            project_id="project-B",
            project_name="同名工程",
            run_id="shared-run",
            input_value={"marker": "B", "turnIns": 0},
            result_value={"L": 2.0, "converged": True},
        )
        self.assertNotEqual(a["sampleId"], b["sampleId"])
        self.assertEqual(a["projectId"], "project-A")
        self.assertEqual(b["projectId"], "project-B")

        pool.set_current_project("project-A")
        only_a = pool.all()
        self.assertEqual(len(only_a), 1)
        self.assertEqual(only_a[0]["input"]["marker"], "A")

        pool.set_current_project("project-B")
        only_b = pool.all()
        self.assertEqual(len(only_b), 1)
        self.assertEqual(only_b[0]["input"]["marker"], "B")

        cross = pool.all(include_all_projects=True)
        self.assertEqual(len(cross), 2)
        self.assertEqual({item["projectId"] for item in cross}, {"project-A", "project-B"})
        self.assertEqual(len(pool.all(project_id=ALL_PROJECTS)), 2)
        self.assertEqual(pool.stats()["total"], 1)
        self.assertEqual(pool.stats(include_all_projects=True)["total"], 2)

        queried = pool.query(project_id="project-A", source="2d")
        self.assertEqual(len(queried), 1)
        self.assertEqual(queried[0]["input"]["marker"], "A")
        with self.assertRaises(ValidationError):
            pool.all(project_id="project-A", include_all_projects=True)
        with self.assertRaises(ValidationError):
            DataPool(self.data_dir).all()

    def test_03_explicit_zero_is_preserved_and_counted_as_evidence(self):
        input_zero = {
            "turnIns": 0,
            "bundleInput": 0,
            "parallelWires": 0,
            "gapMm": 0.0,
            "nested": {"offset": 0},
        }
        result_zero = {
            "L": 0.0,
            "L_raw": 0,
            "L2": 0,
            "M": 0,
            "k": 0,
            "Rac": 0,
            "converged": False,
            "params": {"turnIns": 0, "gap": 0.0, "enabled": False},
        }
        analytic_zero = {
            "L": 0,
            "L_raw": 0,
            "L2": 0,
            "M": 0,
            "k": 0,
            "Rac": 0,
            "convergence": False,
        }
        record = self.add_record(
            project_id="proj-zero",
            input_value=input_zero,
            result_value=result_zero,
            analytic=analytic_zero,
            quality=0,
            tags=["zero"],
        )
        self.assertIs(type(record["input"]["turnIns"]), int)
        self.assertEqual(record["input"]["turnIns"], 0)
        self.assertEqual(record["input"]["bundleInput"], 0)
        self.assertEqual(record["input"]["gapMm"], 0.0)
        self.assertIs(record["input"]["nested"]["offset"], 0)
        self.assertIs(type(record["result"]["L"]), float)
        self.assertEqual(record["result"]["L"], 0.0)
        self.assertEqual(record["result"]["M"], 0)
        self.assertEqual(record["result"]["k"], 0)
        self.assertEqual(record["result"]["Rac"], 0)
        self.assertIs(record["result"]["converged"], False)
        self.assertIs(record["analytic"]["convergence"], False)
        self.assertEqual(record["quality"], 0)

        reloaded = DataPool(self.data_dir, current_project_id="proj-zero").get(record["sampleId"])
        self.assertEqual(reloaded["input"], input_zero)
        self.assertEqual(reloaded["result"], result_zero)
        self.assertEqual(reloaded["analytic"], analytic_zero)
        self.assertEqual(reloaded["quality"], 0)

        evidence = self.pool.evidence(record["sampleId"], project_id="proj-zero")
        for metric in METRIC_NAMES:
            self.assertTrue(evidence[metric], "显式零/False 也应算证据：%s" % metric)
        stats = self.pool.stats(project_id="proj-zero")
        for metric in METRIC_NAMES:
            self.assertEqual(stats["evidence"][metric], 1)
        self.assertEqual(len(self.pool.query(project_id="proj-zero", has_metric="M")), 1)
        self.assertEqual(len(self.pool.query(project_id="proj-zero", quality=0)), 1)

    def test_04_single_side_missing_M_k_keeps_L_evidence(self):
        asymmetric_input = {
            "tx": {"shape": "square", "turns": 10, "strands": 1000},
            "rxEnabled": True,
            "rx": {"shape": "rect", "turns": 8, "strands": 500},
            "turnIns": 0,
        }
        partial_result = {
            "TX": {"L": 60e-6, "Rac": 0.8},
            "RX": {"L": 20e-6, "Rac": 0.4},
            "M": None,
            "k": None,
            "converged": True,
            "params": {"rxSplit": True, "gap": 20.0},
        }
        record = self.add_record(
            project_id="proj-partial",
            input_value=asymmetric_input,
            result_value=partial_result,
            analytic={"L": 60e-6, "L2": 20e-6, "M": None, "k": None, "Rac": 0.9},
            formula_version="partial-v1",
        )
        self.assertEqual(record["result"], partial_result)
        self.assertIsNone(record["result"]["M"])
        self.assertIsNone(record["result"]["k"])
        self.assertIsNone(record["analytic"]["M"])
        self.assertIsNone(record["analytic"]["k"])
        self.assertEqual(record["input"]["tx"]["shape"], "square")
        self.assertEqual(record["input"]["rx"]["shape"], "rect")
        self.assertIs(record["input"]["turnIns"], 0)

        evidence = self.pool.evidence(record["sampleId"], project_id="proj-partial")
        self.assertTrue(evidence["L"])
        self.assertTrue(evidence["L2"])
        self.assertTrue(evidence["Rac"])
        self.assertFalse(evidence["M"])
        self.assertFalse(evidence["k"])
        self.assertTrue(evidence["params"])

        stats = self.pool.stats(project_id="proj-partial")
        self.assertEqual(stats["total"], 1)
        self.assertEqual(stats["evidence"]["L"], 1)
        self.assertEqual(stats["evidence"]["M"], 0)
        self.assertEqual(stats["evidence"]["k"], 0)
        self.assertEqual(stats["lOnlyMissingMK"], 1)
        self.assertEqual(len(self.pool.query(project_id="proj-partial", has_metric="L")), 1)
        self.assertEqual(len(self.pool.query(project_id="proj-partial", has_metric="M")), 0)
        self.assertEqual(len(self.pool.query(project_id="proj-partial", missing_metric="M")), 1)
    def test_05_lock_unlock_persist_and_quality_is_independent(self):
        project_id = "proj-lock"
        record = self.add_record(
            project_id=project_id,
            quality="raw",
            tags=["locked"],
        )
        locked = self.pool.lock(record["sampleId"], project_id=project_id)
        self.assertTrue(locked["locked"])
        self.assertEqual(locked["status"], "final")
        self.assertIsNotNone(locked["lockedAt"])
        self.assertEqual(locked["quality"], "raw")
        self.assertEqual(locked["revision"], record["revision"] + 1)

        reopened = DataPool(self.data_dir, current_project_id=project_id)
        persisted = reopened.get(record["sampleId"])
        self.assertTrue(persisted["locked"])
        self.assertEqual(persisted["status"], "final")
        self.assertEqual(persisted["lockedAt"], locked["lockedAt"])

        quality_updated = reopened.set_quality(
            record["sampleId"], "A", project_id=project_id
        )
        self.assertEqual(quality_updated["quality"], "A")
        self.assertTrue(quality_updated["locked"])
        self.assertEqual(quality_updated["status"], "final")
        self.assertEqual(quality_updated["lockedAt"], locked["lockedAt"])

        # 锁定后相同内容重放应幂等，不得增加修订或重复记录。
        same_replay = self.add_record(
            pool=reopened,
            project_id=project_id,
            quality="A",
            tags=["locked"],
        )
        self.assertEqual(same_replay["sampleId"], record["sampleId"])
        self.assertEqual(same_replay["revision"], quality_updated["revision"])
        self.assertEqual(same_replay["quality"], "A")
        self.assertTrue(same_replay["locked"])

        changed_result = copy.deepcopy(DEFAULT_RESULT)
        changed_result["L"] = 99e-6
        with self.assertRaises(LockedRecordError):
            self.add_record(
                pool=reopened,
                project_id=project_id,
                quality="A",
                tags=["locked"],
                result_value=changed_result,
            )
        still_locked = DataPool(self.data_dir, current_project_id=project_id).get(
            record["sampleId"]
        )
        self.assertEqual(still_locked["result"], DEFAULT_RESULT)
        self.assertTrue(still_locked["locked"])

        unlocked = reopened.unlock(record["sampleId"], project_id=project_id)
        self.assertFalse(unlocked["locked"])
        self.assertEqual(unlocked["status"], "draft")
        self.assertIsNone(unlocked["lockedAt"])
        self.assertIsNotNone(unlocked["unlockedAt"])
        self.assertEqual(unlocked["quality"], "A")

        after_unlock = DataPool(self.data_dir, current_project_id=project_id)
        persisted_unlocked = after_unlock.get(record["sampleId"])
        self.assertFalse(persisted_unlocked["locked"])
        self.assertEqual(persisted_unlocked["status"], "draft")
        self.assertEqual(persisted_unlocked["quality"], "A")

        new_result = copy.deepcopy(DEFAULT_RESULT)
        new_result["L"] = 61e-6
        new_result["M"] = None
        new_result["k"] = None
        updated = self.add_record(
            pool=after_unlock,
            project_id=project_id,
            quality="B",
            tags=["locked", "after"],
            result_value=new_result,
        )
        self.assertEqual(updated["sampleId"], record["sampleId"])
        self.assertEqual(updated["revision"], unlocked["revision"] + 1)
        self.assertEqual(updated["result"], new_result)
        self.assertEqual(updated["input"], DEFAULT_INPUT)
        self.assertEqual(updated["quality"], "B")
        self.assertEqual(updated["tags"], ["locked", "after"])
        self.assertFalse(updated["locked"])
        self.assertEqual(updated["status"], "draft")
        self.assertEqual(updated["unlockedAt"], unlocked["unlockedAt"])

        relocked = after_unlock.lock(updated["sampleId"], project_id=project_id)
        self.assertTrue(relocked["locked"])
        final = DataPool(self.data_dir, current_project_id=project_id).get(
            updated["sampleId"]
        )
        self.assertTrue(final["locked"])
        self.assertEqual(final["status"], "final")
        self.assertEqual(final["quality"], "B")
        self.assertEqual(final["result"], new_result)
        self.assertEqual(len(after_unlock.all(project_id=project_id)), 1)

    def test_measurement_type_is_not_hidden_by_instrument_id(self):
        for field, label in [('type', 'measurement'), ('kind', '实测'), ('source', 'MEASURED:LCR')]:
            with self.subTest(field=field):
                item = self.pool.record({}, run_id=field, source={'id':'LCR-01', field:label},
                                        result={'L':0}, training_use='training')
                self.assertEqual(item['trainingUse'], 'validation')
                self.assertFalse(item['trainingEligible'])
        self.assertEqual(self.pool.stats()['measurement'], 3)
        self.assertFalse(self.pool.query(training_eligible=True))

    def test_measurement_and_solver_cannot_reuse_same_identity(self):
        sim = {'id':'device', 'type':'3d'}
        measured = {'id':'device', 'type':'measurement'}
        self.pool.submit({}, source=sim, run_id='pending')
        with self.assertRaises(ValidationError):
            self.pool.submit({}, source=measured, run_id='pending')
        self.pool.record({}, source=sim, run_id='done', result={'L':1})
        with self.assertRaises(ValidationError):
            self.pool.record({}, source=measured, run_id='done', result={'L':2}, training_use=True)
        self.assertEqual(self.pool.all()[0]['result'], {'L':1})

    def test_import_does_not_reclassify_measurement_as_solver(self):
        self.pool.record({}, source={'id':'device','isMeasurement':True}, run_id='r', result={'L':0})
        payload = self.pool.export()
        row = payload['projects'][0]['records'][0]
        row['source'] = {'id':'device','type':'3d'}
        row['trainingUse'] = 'training'
        with self.assertRaises(ValidationError):
            self.pool.import_data(payload)
        self.assertFalse(self.pool.query(training_eligible=True))

    def test_import_cannot_claim_inflight_submission(self):
        other = DataPool(self.tmp / 'other', current_project_id='proj-alpha')
        other.record({}, source={'id':'lab','type':'3d'}, run_id='r', result={'L':10})
        saved = self.pool.submit({'turnIns':0}, source={'id':'lab','type':'实测'}, run_id='r')
        for dry in [True, False]:
            with self.subTest(dry=dry), self.assertRaises(ImportConflictError):
                self.pool.import_data(other.export(), dry_run=dry)
        item = self.pool.complete(saved, {'L':1}, training_use=True)
        self.assertEqual(item['trainingUse'], 'validation')
        self.assertEqual(item['input'], {'turnIns':0})
        self.assertEqual(len(self.pool.all()), 1)

    def test_06_measurement_sources_never_become_training_eligible(self):
        project_id = "proj-measure"
        measurement_sources = [
            "measured",
            {"type": "measurement", "instrument": "LCR"},
            {"id": "lab-bench", "isMeasurement": True},
        ]
        measured_records = []
        for index, source in enumerate(measurement_sources):
            measured_records.append(
                self.add_record(
                    project_id=project_id,
                    run_id="lab-run-%d" % index,
                    source=source,
                    result_value={
                        "L": 50e-6,
                        "M": None,
                        "k": None,
                        "converged": True,
                        "params": {"instrument": "LCR"},
                    },
                    quality="measured",
                    tags=["measured"],
                    training_use="training",
                )
            )

        for record in measured_records:
            self.assertEqual(record["trainingUse"], "validation")
            self.assertFalse(record["trainingEligible"])
            self.assertEqual(record["sourceKey"] in {"measured", "measurement", "lab-bench"}, True)

        # 即使事后显式申请进入训练，也必须保持 validation。
        forced = self.pool.set_training_use(
            measured_records[0]["sampleId"], "training", project_id=project_id
        )
        self.assertEqual(forced["trainingUse"], "validation")
        self.assertFalse(forced["trainingEligible"])

        trained = self.add_record(
            project_id=project_id,
            run_id="shared-run",
            source={"type": "3d", "engine": "synthetic"},
            training_use="training",
        )
        validated = self.add_record(
            project_id=project_id,
            run_id="shared-run",
            source={"type": "2d", "engine": "synthetic"},
            training_use="validation",
        )
        self.assertNotEqual(trained["sampleId"], validated["sampleId"])
        self.assertEqual(trained["runId"], validated["runId"])
        self.assertEqual(trained["trainingUse"], "training")
        self.assertTrue(trained["trainingEligible"])
        self.assertEqual(validated["trainingUse"], "validation")
        self.assertFalse(validated["trainingEligible"])

        eligible = self.pool.query(project_id=project_id, training_eligible=True)
        self.assertEqual([item["sampleId"] for item in eligible], [trained["sampleId"]])
        self.assertEqual(
            self.pool.query(project_id=project_id, training_use="training"),
            [trained],
        )
        self.assertEqual(
            len(self.pool.query(project_id=project_id, training_use="validation")), 4
        )
        self.assertEqual(
            len(self.pool.query(project_id=project_id, source="measured")), 1
        )

        stats = self.pool.stats(project_id=project_id)
        self.assertEqual(stats["total"], 5)
        self.assertEqual(stats["measurement"], 3)
        self.assertEqual(stats["trainingEligible"], 1)
        self.assertEqual(stats["byTrainingUse"], {"training": 1, "validation": 4})

        # 导入路径同样不得把实测样本洗成训练样本。
        import_pool = DataPool(
            self.tmp / "measure-import", current_project_id="proj-measure-import"
        )
        import_payload = {
            "schemaVersion": SCHEMA_VERSION,
            "kind": EXPORT_KIND,
            "projects": [
                {
                    "projectId": "proj-measure-import",
                    "projectName": "实测导入",
                    "records": [
                        {
                            "runId": "lab-import-1",
                            "source": "measured",
                            "caseId": "lab-case",
                            "input": {"turnIns": 0},
                            "result": {"L": 49e-6, "converged": True},
                            "trainingUse": "training",
                            "trainingEligible": True,
                            "tags": ["measured-import"],
                        }
                    ],
                }
            ],
        }
        report = import_pool.import_data(import_payload)
        self.assertEqual(report["added"], 1)
        imported = import_pool.get(
            import_pool.all(project_id="proj-measure-import")[0]["sampleId"],
            project_id="proj-measure-import",
        )
        self.assertEqual(imported["trainingUse"], "validation")
        self.assertFalse(imported["trainingEligible"])
        self.assertEqual(
            import_pool.stats(project_id="proj-measure-import")["trainingEligible"], 0
        )

    def test_07_over_40_records_and_over_12_projects_are_never_truncated(self):
        bulk_root = self.tmp / "bulk-root"
        pool = DataPool(
            bulk_root,
            current_project_id="bulk-main",
            max_backups=2,
        )
        main_records = []
        for index in range(45):
            partial = index % 3 == 0
            result = {
                "L": (50.0 + index) * 1e-6,
                "M": None if partial else (10.0 + index) * 1e-6,
                "k": None if partial else 0.3,
                "converged": True,
                "params": {"index": index},
            }
            main_records.append(
                pool.record(
                    {
                        "caseIndex": index,
                        "turnIns": 0 if index % 2 == 0 else index % 5,
                        "freqHz": 85000 + index,
                    },
                    project_id="bulk-main",
                    project_name="共享工程名",
                    case_id="case-%d" % (index % 5),
                    run_id="main-run-%03d" % index,
                    source="2d" if index % 2 == 0 else {"type": "3d", "solver": "fixture"},
                    result=result,
                    formula_version="bulk-v1",
                    quality="A" if index % 3 == 0 else "ok",
                    tags=["even"] if index % 2 == 0 else ["odd"],
                    training_use="training" if index % 4 == 0 else "validation",
                )
            )

        extra_records = []
        for index in range(13):
            extra_records.append(
                pool.record(
                    {"turnIns": 0, "projectIndex": index},
                    project_id="extra-%02d" % index,
                    project_name="共享工程名",
                    case_id="extra-case",
                    run_id="shared-run",
                    source="2d",
                    result={"L": (70.0 + index) * 1e-6, "converged": True},
                    formula_version="extra-v1",
                    quality="ok",
                    tags=["extra"],
                    training_use="none",
                )
            )

        reopened = DataPool(
            bulk_root,
            current_project_id="bulk-main",
            max_backups=2,
        )
        project_files = list((reopened.root / "projects").glob("*.json"))
        self.assertEqual(len(project_files), 14)
        self.assertGreater(len(project_files), 12)

        current_all = reopened.all()
        self.assertEqual(len(current_all), 45)
        self.assertEqual(len(reopened.query()), 45)
        limited = reopened.query(limit=40)
        self.assertEqual(len(limited), 40)
        self.assertEqual(len(reopened.query(order="oldest")), 45)
        self.assertEqual(reopened.stats()["total"], 45)
        self.assertEqual(reopened.stats()["trainingEligible"], 12)
        self.assertEqual(reopened.stats(project_id="extra-05")["total"], 1)

        cross_all = reopened.all(include_all_projects=True)
        self.assertEqual(len(cross_all), 58)
        self.assertEqual(len(reopened.all(project_id=ALL_PROJECTS)), 58)
        self.assertEqual(len(reopened.query(include_all_projects=True)), 58)
        self.assertEqual(len({item["sampleId"] for item in cross_all}), 58)
        self.assertEqual(
            {item["projectId"] for item in cross_all},
            {"bulk-main"} | {"extra-%02d" % index for index in range(13)},
        )
        cross_stats = reopened.stats(include_all_projects=True)
        self.assertEqual(cross_stats["total"], 58)
        self.assertEqual(cross_stats["trainingEligible"], 12)
        self.assertEqual(cross_stats["bySource"], {"2d": 36, "3d": 22})
        self.assertEqual(sum(cross_stats["byQuality"].values()), 58)

        current_snapshot = reopened.snapshot()
        self.assertEqual(current_snapshot["summary"], {"projectCount": 1, "recordCount": 45})
        self.assertEqual(len(current_snapshot["projects"][0]["records"]), 45)
        current_export = reopened.export()
        self.assertEqual(current_export["summary"], {"projectCount": 1, "recordCount": 45})

        cross_snapshot = reopened.snapshot(include_all_projects=True)
        self.assertEqual(cross_snapshot["summary"], {"projectCount": 14, "recordCount": 58})
        self.assertEqual(
            sum(len(project["records"]) for project in cross_snapshot["projects"]),
            58,
        )
        cross_export = reopened.export(project_id=ALL_PROJECTS)
        self.assertEqual(cross_export["summary"], {"projectCount": 14, "recordCount": 58})

        export_path = reopened.write_export(
            self.tmp / "bulk-export.json", include_all_projects=True
        )
        written = json.loads(export_path.read_text(encoding="utf-8"))
        self.assertEqual(written["summary"], {"projectCount": 14, "recordCount": 58})
        self.assertEqual(
            sum(len(project["records"]) for project in written["projects"]),
            58,
        )
    def test_08_atomic_persistence_backup_fallback_and_schema_rejection(self):
        def paths_for(pool, project_id):
            key = hashlib.sha256(project_id.encode("utf-8")).hexdigest()
            return (
                pool.root / "projects" / (key + ".json"),
                pool.root / "backups" / key,
            )

        # 1) 主文件损坏时，从最新有效备份恢复并修复主文件，不丢最近记录。
        latest_root = self.tmp / "recover-latest"
        pool = DataPool(
            latest_root, current_project_id="proj-recover", max_backups=4
        )
        for index in range(1, 4):
            self.add_record(
                pool=pool,
                project_id="proj-recover",
                run_id="run-%d" % index,
                result_value={"L": (60.0 + index) * 1e-6, "converged": True},
            )
        primary, backup_dir = paths_for(pool, "proj-recover")
        backups_before = sorted(backup_dir.glob("rev-*.json"))
        self.assertEqual(len(backups_before), 4)
        healthy_payload = primary.read_bytes()
        self.assertEqual(healthy_payload, backups_before[-1].read_bytes())

        primary.write_bytes(b"{broken-json")
        recovered_pool = DataPool(
            latest_root, current_project_id="proj-recover", max_backups=4
        )
        records = recovered_pool.all()
        self.assertEqual([item["runId"] for item in records], ["run-1", "run-2", "run-3"])
        self.assertEqual(len(recovered_pool.recovery_events), 1)
        event = recovered_pool.recovery_events[0]
        self.assertEqual(event["projectId"], "proj-recover")
        self.assertEqual(event["backup"], backups_before[-1].name)
        self.assertEqual(primary.read_bytes(), healthy_payload)
        self.assertEqual(json.loads(primary.read_text(encoding="utf-8"))["schemaVersion"], 1)
        self.assertEqual(list(primary.parent.glob("*.tmp-*")), [])

        # 2) 未知 schemaVersion 必须明确拒绝，不能静默回退到旧版备份。
        schema_root = self.tmp / "recover-schema"
        schema_pool = DataPool(
            schema_root, current_project_id="proj-schema", max_backups=3
        )
        self.add_record(pool=schema_pool, project_id="proj-schema", run_id="schema-run")
        schema_primary, _schema_backup_dir = paths_for(schema_pool, "proj-schema")
        schema_obj = json.loads(schema_primary.read_text(encoding="utf-8"))
        schema_obj["schemaVersion"] = SCHEMA_VERSION + 1
        schema_primary.write_text(
            json.dumps(schema_obj, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        with self.assertRaises(SchemaVersionError):
            DataPool(schema_root, current_project_id="proj-schema").all(
                project_id="proj-schema"
            )

        # 3) 最新备份也损坏时，回退到更早有效备份；待完成提交仍可继续完成。
        fallback_root = self.tmp / "recover-fallback"
        fallback_pool = DataPool(
            fallback_root, current_project_id="proj-fallback", max_backups=10
        )
        for index in range(1, 4):
            self.add_record(
                pool=fallback_pool,
                project_id="proj-fallback",
                run_id="run-%d" % index,
            )
        fallback_primary, fallback_backups = paths_for(fallback_pool, "proj-fallback")
        ordered_backups = sorted(fallback_backups.glob("rev-*.json"))
        self.assertEqual(len(ordered_backups), 6)
        older_valid = ordered_backups[-2]
        older_bytes = older_valid.read_bytes()
        ordered_backups[-1].write_bytes(b"not-json")
        fallback_primary.write_bytes(b"{broken")

        reopened = DataPool(
            fallback_root, current_project_id="proj-fallback", max_backups=10
        )
        restored = reopened.all()
        self.assertEqual([item["runId"] for item in restored], ["run-1", "run-2"])
        self.assertEqual(reopened.recovery_events[0]["backup"], older_valid.name)
        self.assertEqual(fallback_primary.read_bytes(), older_bytes)

        pending = reopened.submit(
            DEFAULT_INPUT,
            project_id="proj-fallback",
            project_name="同名工程",
            case_id="case-1",
            run_id="run-3",
            source="2d",
        )
        self.assertEqual(pending.state, "pending")
        self.assertTrue(pending.replayed)
        completed = reopened.complete(
            pending,
            DEFAULT_RESULT,
            formula_version="2d-v1",
            quality="ok",
        )
        self.assertEqual(completed["runId"], "run-3")
        self.assertEqual(len(reopened.all(project_id="proj-fallback")), 3)

        # 4) 主文件及全部备份均损坏时抛出 CorruptionError，不能当作空池。
        corrupt_root = self.tmp / "recover-all-corrupt"
        corrupt_pool = DataPool(
            corrupt_root, current_project_id="proj-corrupt", max_backups=2
        )
        self.add_record(pool=corrupt_pool, project_id="proj-corrupt")
        corrupt_primary, corrupt_backups = paths_for(corrupt_pool, "proj-corrupt")
        corrupt_primary.write_bytes(b"{broken")
        corrupt_files = sorted(corrupt_backups.glob("rev-*.json"))
        self.assertGreaterEqual(len(corrupt_files), 1)
        for backup_file in corrupt_files:
            backup_file.write_bytes(b"not-json")
        with self.assertRaises(CorruptionError):
            DataPool(corrupt_root, current_project_id="proj-corrupt").all(
                project_id="proj-corrupt"
            )

    def test_09_export_dry_run_import_conflicts_and_project_remap(self):
        source_pool = DataPool(
            self.tmp / "import-source",
            current_project_id="proj-a",
            max_backups=4,
        )
        input_r1 = {
            "freqHz": 85000,
            "turnIns": 0,
            "tx": {"turns": 10},
            "rxEnabled": True,
            "rx": {"turns": 8},
        }
        record_r1 = source_pool.record(
            input_r1,
            project_id="proj-a",
            project_name="工程甲",
            case_id="case-import-1",
            run_id="run-1",
            source={"type": "2d", "engine": "pool-test", "version": 1},
            result={
                "L": 60e-6,
                "L_raw": 61e-6,
                "L2": 20e-6,
                "M": 12e-6,
                "k": 0.4,
                "Rac": 0.8,
                "converged": True,
                "params": {"gap": 20},
            },
            analytic={"L": 59e-6, "M": 11e-6, "k": 0.39},
            formula_version="2d-v1",
            quality="A",
            tags=["imported", "alpha"],
            training_use="training",
            input_origin="rebuilt_from_params",
            input_rebuilt=True,
            rebuilt_fields=["freqHz", "gapMm"],
        )
        record_r1 = source_pool.lock(record_r1["sampleId"], project_id="proj-a")
        record_r2 = source_pool.record(
            {"freqHz": 85000, "turnIns": 0, "txShape": "square", "rxShape": "rect"},
            project_id="proj-a",
            project_name="工程甲",
            case_id="case-import-2",
            run_id="run-2",
            source={"type": "3d", "solver": "fixture"},
            result={"L": 62e-6, "M": None, "k": None, "converged": True},
            formula_version="3d-v1",
            quality="needs_review",
            tags=["imported"],
            training_use="none",
        )
        record_r3 = source_pool.record(
            {"turnIns": 0, "probe": "LCR"},
            project_id="proj-b",
            project_name="工程乙",
            case_id="lab-case",
            run_id="lab-run",
            source="measured",
            result={"L": 55e-6, "M": None, "k": None, "converged": True},
            analytic={"L": 54e-6},
            formula_version="measured-v1",
            quality="verified",
            tags=["lab"],
            training_use=True,
        )
        self.assertEqual(record_r3["trainingUse"], "validation")
        self.assertFalse(record_r3["trainingEligible"])

        default_export = source_pool.export()
        self.assertEqual(default_export["kind"], EXPORT_KIND)
        self.assertEqual(default_export["summary"], {"projectCount": 1, "recordCount": 2})
        self.assertEqual([p["projectId"] for p in default_export["projects"]], ["proj-a"])

        bundle = source_pool.export(include_all_projects=True)
        self.assertEqual(bundle["summary"], {"projectCount": 2, "recordCount": 3})
        export_path = source_pool.write_export(
            self.tmp / "exports" / "cross.json", include_all_projects=True
        )
        written = json.loads(export_path.read_text(encoding="utf-8"))
        self.assertEqual(written["schemaVersion"], SCHEMA_VERSION)
        self.assertEqual(written["kind"], EXPORT_KIND)
        self.assertEqual(written["summary"], {"projectCount": 2, "recordCount": 3})

        # dry_run 不得创建主文件、目录或备份。
        dry_pool = DataPool(
            self.tmp / "import-dry", current_project_id="proj-a"
        )
        dry_report = dry_pool.import_data(bundle, dry_run=True)
        self.assertTrue(dry_report["dryRun"])
        self.assertEqual(dry_report["added"], 3)
        self.assertEqual(dry_report["updated"], 0)
        self.assertEqual(len(dry_report["projects"]), 2)
        self.assertFalse(dry_pool.root.exists())

        # 首次导入应保留全部独立字段，包括输入重建标记与锁定状态。
        target = DataPool(
            self.tmp / "import-target", current_project_id="proj-a", max_backups=6
        )
        report = target.import_data(bundle)
        self.assertTrue(report["ok"])
        self.assertEqual(report["added"], 3)
        self.assertEqual(report["updated"], 0)
        self.assertEqual(report["unchanged"], 0)
        for project_report in report["projects"]:
            self.assertEqual(
                project_report["persistedCount"], project_report["after"]
            )

        imported_r1 = target.get(record_r1["sampleId"], project_id="proj-a")
        for field in (
            "sampleId",
            "projectId",
            "projectName",
            "caseId",
            "runId",
            "source",
            "sourceKey",
            "submittedAt",
            "createdAt",
            "updatedAt",
            "revision",
            "input",
            "inputOrigin",
            "inputRebuilt",
            "rebuiltFields",
            "result",
            "analytic",
            "formulaVersion",
            "quality",
            "locked",
            "lockedAt",
            "status",
            "trainingUse",
            "trainingEligible",
            "tags",
        ):
            self.assertEqual(
                imported_r1[field], record_r1[field], "导入字段不一致：%s" % field
            )
        imported_r3 = target.get(record_r3["sampleId"], project_id="proj-b")
        self.assertEqual(imported_r3["trainingUse"], "validation")
        self.assertFalse(imported_r3["trainingEligible"])
        self.assertEqual(target.stats(project_id="proj-b")["measurement"], 1)

        # 重复导入完全相同的导出：幂等，不写盘、不新增备份、不重复样本。
        key_a = hashlib.sha256("proj-a".encode("utf-8")).hexdigest()
        primary_a = target.root / "projects" / (key_a + ".json")
        backups_a = target.root / "backups" / key_a
        primary_before_repeat = primary_a.read_bytes()
        backups_before_repeat = sorted(backups_a.glob("rev-*.json"))
        repeat_report = target.import_data(bundle)
        self.assertEqual(repeat_report["added"], 0)
        self.assertEqual(repeat_report["updated"], 0)
        self.assertEqual(repeat_report["unchanged"], 3)
        self.assertEqual(primary_a.read_bytes(), primary_before_repeat)
        self.assertEqual(sorted(backups_a.glob("rev-*.json")), backups_before_repeat)

        # 锁定记录遇不同内容应保持原值并计入 skippedLocked。
        locked_tamper = copy.deepcopy(bundle)
        project_a_payload = next(
            item for item in locked_tamper["projects"] if item["projectId"] == "proj-a"
        )
        raw_r1 = next(
            item for item in project_a_payload["records"] if item["runId"] == "run-1"
        )
        raw_r1["result"]["L"] = 999e-6
        raw_r1["tags"].append("tampered")
        locked_report = target.import_data(locked_tamper)
        self.assertEqual(locked_report["skippedLocked"], 1)
        self.assertEqual(locked_report["updated"], 0)
        self.assertEqual(locked_report["unchanged"], 2)
        still_original = target.get(record_r1["sampleId"], project_id="proj-a")
        self.assertEqual(still_original["result"]["L"], 60e-6)
        self.assertEqual(still_original["tags"], ["imported", "alpha"])
        self.assertTrue(still_original["locked"])
        self.assertEqual(primary_a.read_bytes(), primary_before_repeat)

        # 未锁定草稿可以更新，身份和 sampleId 保持不变。
        updated_bundle = copy.deepcopy(bundle)
        project_a_updated = next(
            item for item in updated_bundle["projects"] if item["projectId"] == "proj-a"
        )
        raw_r2 = next(
            item for item in project_a_updated["records"] if item["runId"] == "run-2"
        )
        raw_r2["result"]["L"] = 44e-6
        raw_r2["tags"] = ["imported", "reviewed"]
        raw_r2["quality"] = "reviewed"
        update_report = target.import_data(updated_bundle)
        self.assertEqual(update_report["updated"], 1)
        self.assertEqual(update_report["unchanged"], 2)
        updated_r2 = target.get(record_r2["sampleId"], project_id="proj-a")
        self.assertEqual(updated_r2["result"]["L"], 44e-6)
        self.assertEqual(updated_r2["tags"], ["imported", "reviewed"])
        self.assertEqual(updated_r2["quality"], "reviewed")
        self.assertEqual(updated_r2["revision"], record_r2["revision"] + 1)
        self.assertEqual(updated_r2["createdAt"], record_r2["createdAt"])
        self.assertEqual(updated_r2["submittedAt"], record_r2["submittedAt"])

        # skip 不改草稿；error 在写盘前整体拒绝。
        skip_bundle = copy.deepcopy(bundle)
        skip_raw_r2 = next(
            record
            for project in skip_bundle["projects"]
            if project["projectId"] == "proj-a"
            for record in project["records"]
            if record["runId"] == "run-2"
        )
        skip_raw_r2["result"]["L"] = 33e-6
        skip_report = target.import_data(skip_bundle, on_conflict="skip")
        self.assertEqual(skip_report["skippedExisting"], 1)
        self.assertEqual(skip_report["updated"], 0)
        self.assertEqual(skip_report["unchanged"], 2)
        self.assertEqual(
            target.get(record_r2["sampleId"], project_id="proj-a")["result"]["L"],
            44e-6,
        )

        pre_error_primary = primary_a.read_bytes()
        pre_error_backups = sorted(backups_a.glob("rev-*.json"))
        error_bundle = copy.deepcopy(bundle)
        error_raw_r2 = next(
            record
            for project in error_bundle["projects"]
            if project["projectId"] == "proj-a"
            for record in project["records"]
            if record["runId"] == "run-2"
        )
        error_raw_r2["result"]["L"] = 22e-6
        with self.assertRaises(ImportConflictError):
            target.import_data(error_bundle, on_conflict="error")
        self.assertEqual(primary_a.read_bytes(), pre_error_primary)
        self.assertEqual(sorted(backups_a.glob("rev-*.json")), pre_error_backups)
        self.assertEqual(
            target.get(record_r2["sampleId"], project_id="proj-a")["result"]["L"],
            44e-6,
        )

        # 同 runId 但来源不同，或同来源 runId 不同，都必须新增为独立记录。
        plus_bundle = copy.deepcopy(updated_bundle)
        project_b_payload = next(
            item for item in plus_bundle["projects"] if item["projectId"] == "proj-b"
        )
        base_raw = copy.deepcopy(project_b_payload["records"][0])
        other_source = copy.deepcopy(base_raw)
        other_source.pop("sampleId", None)
        other_source.pop("submissionId", None)
        other_source["source"] = {"type": "2d", "engine": "counterpart"}
        other_source["result"] = {"L": 71e-6, "converged": True}
        other_source["tags"] = ["same-run-other-source"]
        new_run = copy.deepcopy(base_raw)
        new_run.pop("sampleId", None)
        new_run.pop("submissionId", None)
        new_run["runId"] = "lab-run-2"
        new_run["result"] = {"L": 72e-6, "converged": True}
        new_run["tags"] = ["new-run"]
        project_b_payload["records"].extend([other_source, new_run])
        plus_report = target.import_data(plus_bundle)
        self.assertEqual(plus_report["added"], 2)
        self.assertEqual(plus_report["unchanged"], 3)
        project_b_records = target.all(project_id="proj-b")
        self.assertEqual(len(project_b_records), 3)
        self.assertEqual(
            {(item["runId"], item["sourceKey"]) for item in project_b_records},
            {("lab-run", "measured"), ("lab-run", "2d"), ("lab-run-2", "measured")},
        )
        self.assertEqual(len({item["sampleId"] for item in project_b_records}), 3)

        # 重映射到新工程 ID 与工程名，记录字段保留且不串入原工程。
        remap_pool = DataPool(
            self.tmp / "import-remap",
            current_project_id="proj-remapped",
            max_backups=4,
        )
        remap_report = remap_pool.import_data(
            bundle,
            target_project_id="proj-remapped",
            target_project_name="重映射工程",
        )
        self.assertEqual(remap_report["added"], 3)
        self.assertEqual(len(remap_report["projects"]), 1)
        self.assertEqual(remap_report["projects"][0]["projectId"], "proj-remapped")
        remapped_records = remap_pool.all()
        self.assertEqual(len(remapped_records), 3)
        self.assertEqual(
            {item["projectId"] for item in remapped_records}, {"proj-remapped"}
        )
        self.assertEqual(
            {item["projectName"] for item in remapped_records}, {"重映射工程"}
        )
        self.assertEqual(remap_pool.all(project_id="proj-a"), [])
        self.assertEqual(remap_pool.all(project_id="proj-b"), [])
        remapped_r1 = remap_pool.get(record_r1["sampleId"], project_id="proj-remapped")
        self.assertEqual(remapped_r1["sampleId"], record_r1["sampleId"])
        for field in (
            "caseId",
            "runId",
            "source",
            "sourceKey",
            "input",
            "result",
            "analytic",
            "formulaVersion",
            "quality",
            "locked",
            "status",
            "lockedAt",
            "inputOrigin",
            "inputRebuilt",
            "rebuiltFields",
            "tags",
            "trainingUse",
            "trainingEligible",
        ):
            self.assertEqual(
                remapped_r1[field], record_r1[field], "重映射字段不一致：%s" % field
            )

        bad_schema = copy.deepcopy(bundle)
        bad_schema["schemaVersion"] = SCHEMA_VERSION + 1
        with self.assertRaises(SchemaVersionError):
            remap_pool.import_data(bad_schema)

    def test_10_query_combined_filters_stats_and_snapshot(self):
        pool = DataPool(self.tmp / "query-root", current_project_id="proj-query")
        r1 = pool.record(
            {"case": "full", "turnIns": 0, "gapMm": 20.0},
            project_id="proj-query",
            project_name="查询工程",
            case_id="case-one",
            run_id="run-1",
            source="2d",
            result=copy.deepcopy(DEFAULT_RESULT),
            analytic={"L_raw": 59e-6, "M": 11e-6, "convergence": True},
            formula_version="2d-v1",
            quality="ok",
            tags=["alpha", "beta"],
            training_use="training",
            input_origin="reconstructed",
            input_rebuilt=True,
            rebuilt_fields=["freqHz"],
        )
        r2 = pool.record(
            {"case": "partial", "turnIns": 0},
            project_id="proj-query",
            project_name="查询工程",
            case_id="case-one",
            run_id="run-2",
            source={"type": "3d", "solver": "fixture"},
            result={
                "TX": {"L": 60e-6},
                "RX": {"L": 20e-6},
                "M": None,
                "k": None,
                "converged": True,
            },
            formula_version="3d-v1",
            quality="A",
            tags=["alpha"],
            training_use="validation",
        )
        r3 = pool.record(
            {"case": "no-evidence", "turnIns": 0},
            project_id="proj-query",
            project_name="查询工程",
            case_id="case-two",
            run_id="run-3",
            source={"type": "2d", "engine": "grid"},
            result={"stage": "failed", "message": "no metrics"},
            formula_version="2d-v1",
            quality="ok",
            tags=["gamma"],
            training_use="none",
        )
        r4 = pool.record(
            {"case": "other-project", "turnIns": 0},
            project_id="proj-other",
            project_name="另一个工程",
            case_id="case-one",
            run_id="run-1",
            source="2d",
            result=copy.deepcopy(DEFAULT_RESULT),
            formula_version="2d-v1",
            quality="A",
            tags=["alpha"],
            training_use="training",
        )
        pool.lock(r1["sampleId"], project_id="proj-query")

        self.assertEqual(len(pool.all()), 3)
        self.assertEqual(len(pool.all(project_id="proj-other")), 1)
        self.assertEqual(
            {item["sampleId"] for item in pool.query(source="2d")},
            {r1["sampleId"], r3["sampleId"]},
        )
        self.assertEqual(
            {item["sampleId"] for item in pool.query(source={"type": "2d"})},
            {r1["sampleId"], r3["sampleId"]},
        )
        self.assertEqual(len(pool.query(source={"id": "2d", "engine": "x"})), 2)
        self.assertEqual(
            [item["sampleId"] for item in pool.query(run_id="run-1")],
            [r1["sampleId"]],
        )
        self.assertEqual(
            {item["sampleId"] for item in pool.query(run_id="run-1", include_all_projects=True)},
            {r1["sampleId"], r4["sampleId"]},
        )
        self.assertEqual(
            {item["sampleId"] for item in pool.query(case_id="case-one")},
            {r1["sampleId"], r2["sampleId"]},
        )
        self.assertEqual(
            [item["sampleId"] for item in pool.query(sample_id=r2["sampleId"])],
            [r2["sampleId"]],
        )
        self.assertEqual(len(pool.query(tags=["alpha"])), 2)
        self.assertEqual(
            [item["sampleId"] for item in pool.query(tags=["alpha", "beta"])],
            [r1["sampleId"]],
        )
        self.assertEqual(len(pool.query(tags=[])), 3)
        self.assertEqual(len(pool.query(quality="ok")), 2)
        self.assertEqual(len(pool.query(quality="A")), 1)
        self.assertEqual(
            [item["sampleId"] for item in pool.query(locked=True)], [r1["sampleId"]]
        )
        self.assertEqual(
            {item["sampleId"] for item in pool.query(locked=False)},
            {r2["sampleId"], r3["sampleId"]},
        )
        self.assertEqual(
            [item["sampleId"] for item in pool.query(training_use="training")],
            [r1["sampleId"]],
        )
        self.assertEqual(len(pool.query(training_use="validation")), 1)
        self.assertEqual(len(pool.query(training_use="none")), 1)
        self.assertEqual(
            [item["sampleId"] for item in pool.query(training_eligible=True)],
            [r1["sampleId"]],
        )
        self.assertEqual(len(pool.query(training_eligible=False)), 2)
        self.assertEqual(
            len(pool.query(training_eligible=True, include_all_projects=True)), 2
        )
        self.assertEqual(
            [item["sampleId"] for item in pool.query(input_origin="reconstructed")],
            [r1["sampleId"]],
        )
        self.assertEqual(len(pool.query(input_origin="submitted")), 2)
        self.assertEqual(
            {item["sampleId"] for item in pool.query(has_metric="L")},
            {r1["sampleId"], r2["sampleId"]},
        )
        self.assertEqual(
            [item["sampleId"] for item in pool.query(has_metric="M")],
            [r1["sampleId"]],
        )
        self.assertEqual(
            {item["sampleId"] for item in pool.query(missing_metric="M")},
            {r2["sampleId"], r3["sampleId"]},
        )
        self.assertEqual(
            {item["sampleId"] for item in pool.query(has_metric="L", missing_metric="M")},
            {r2["sampleId"]},
        )
        self.assertEqual(
            [item["sampleId"] for item in pool.query(text="case-two")],
            [r3["sampleId"]],
        )
        self.assertEqual(
            {item["sampleId"] for item in pool.query(text="ALPHA")},
            {r1["sampleId"], r2["sampleId"]},
        )
        self.assertEqual(len(pool.query(text="查询工程")), 3)

        expected_oldest = sorted(
            pool.all(),
            key=lambda item: (item.get("createdAt") or "", item.get("sampleId") or ""),
        )
        oldest = pool.query(order="oldest")
        self.assertEqual(
            [item["sampleId"] for item in oldest],
            [item["sampleId"] for item in expected_oldest],
        )
        self.assertEqual(
            [item["sampleId"] for item in pool.query(order="newest")],
            [item["sampleId"] for item in reversed(expected_oldest)],
        )
        self.assertEqual(pool.query(order="oldest", offset=1, limit=1), expected_oldest[1:2])
        self.assertEqual(pool.query(limit=0), [])
        for invalid_filter in (
            {"has_metric": "R"},
            {"missing_metric": "unknown"},
            {"limit": True},
            {"offset": -1},
            {"order": "random"},
        ):
            with self.assertRaises(ValidationError):
                pool.query(**invalid_filter)

        stats = pool.stats()
        self.assertEqual(stats["schemaVersion"], SCHEMA_VERSION)
        self.assertEqual(stats["total"], 3)
        self.assertEqual(stats["locked"], 1)
        self.assertEqual(stats["draft"], 2)
        self.assertEqual(stats["measurement"], 0)
        self.assertEqual(stats["trainingEligible"], 1)
        self.assertEqual(stats["bySource"], {"2d": 2, "3d": 1})
        self.assertEqual(stats["byQuality"], {"A": 1, "ok": 2})
        self.assertEqual(stats["byInputOrigin"], {"reconstructed": 1, "submitted": 2})
        self.assertEqual(
            stats["byTrainingUse"], {"none": 1, "training": 1, "validation": 1}
        )
        self.assertEqual(
            stats["evidence"],
            {
                "L": 2,
                "L_raw": 1,
                "L2": 1,
                "M": 1,
                "k": 1,
                "Rac": 1,
                "params": 1,
                "convergence": 2,
            },
        )
        self.assertEqual(stats["lOnlyMissingMK"], 1)

        cross_stats = pool.stats(include_all_projects=True)
        self.assertEqual(cross_stats["total"], 4)
        self.assertEqual(cross_stats["locked"], 1)
        self.assertEqual(cross_stats["draft"], 3)
        self.assertEqual(cross_stats["trainingEligible"], 2)
        self.assertEqual(cross_stats["bySource"], {"2d": 3, "3d": 1})
        self.assertEqual(cross_stats["byQuality"], {"A": 2, "ok": 2})
        self.assertEqual(
            cross_stats["byTrainingUse"], {"none": 1, "training": 2, "validation": 1}
        )
        self.assertEqual(cross_stats["evidence"]["L"], 3)
        self.assertEqual(cross_stats["evidence"]["M"], 2)
        self.assertEqual(cross_stats["evidence"]["convergence"], 3)
        self.assertEqual(cross_stats["lOnlyMissingMK"], 1)

        snapshot = pool.snapshot()
        self.assertEqual(snapshot["schemaVersion"], SCHEMA_VERSION)
        self.assertEqual(snapshot["kind"], "wpt-data-pool-snapshot")
        self.assertEqual(snapshot["summary"], {"projectCount": 1, "recordCount": 3})
        self.assertEqual(
            [project["projectId"] for project in snapshot["projects"]], ["proj-query"]
        )
        self.assertEqual(len(snapshot["projects"][0]["records"]), 3)
        self.assertIn("capturedAt", snapshot)

        cross_snapshot = pool.snapshot(project_id=ALL_PROJECTS)
        self.assertEqual(cross_snapshot["summary"], {"projectCount": 2, "recordCount": 4})
        self.assertEqual(
            {project["projectId"] for project in cross_snapshot["projects"]},
            {"proj-other", "proj-query"},
        )
        self.assertEqual(
            sum(len(project["records"]) for project in cross_snapshot["projects"]), 4
        )

        other_snapshot = pool.snapshot(project_id="proj-other")
        self.assertEqual(other_snapshot["summary"], {"projectCount": 1, "recordCount": 1})
        self.assertEqual(other_snapshot["projects"][0]["records"][0]["sampleId"], r4["sampleId"])


    def test_11_submit_freezes_analytic_and_formula_across_restart(self):
        root = self.tmp / "freeze-root"
        pool = DataPool(root, current_project_id="proj-freeze")
        submitted_analytic = {
            "L": 60e-6,
            "M": None,
            "k": None,
            "Rac": 0,
            "convergence": False,
        }
        expected_analytic = copy.deepcopy(submitted_analytic)
        submitted_input = {"turnIns": 0, "rxEnabled": False, "gapMm": 20.0}
        submission = pool.submit(
            submitted_input,
            project_id="proj-freeze",
            project_name="冻结工程",
            case_id="case-freeze",
            run_id="run-freeze",
            source={"type": "2d", "engine": "synthetic-fixture"},
            analytic=submitted_analytic,
            formula_version="2d-v2",
        )
        self.assertEqual(submission.state, "pending")
        self.assertFalse(submission.replayed)

        # 提交后修改调用方对象不得影响已持久化冻结值。
        submitted_input["turnIns"] = 99
        submitted_analytic["L"] = 1.0
        submitted_analytic["M"] = 1.0
        reopened = DataPool(root)  # 不设当前工程，仅凭 submission_id 恢复。
        raw_result = {"L": 60e-6, "M": None, "k": None, "converged": True}
        record = reopened.complete(submission.submission_id, raw_result)
        self.assertEqual(record["analytic"], expected_analytic)
        self.assertEqual(record["formulaVersion"], "2d-v2")
        self.assertEqual(record["input"]["turnIns"], 0)
        self.assertIs(record["input"]["rxEnabled"], False)
        self.assertIsNone(record["analytic"]["M"])
        self.assertIsNone(record["analytic"]["k"])
        self.assertEqual(record["analytic"]["Rac"], 0)
        self.assertIs(record["analytic"]["convergence"], False)
        self.assertIsNone(record["result"]["M"])
        self.assertIsNone(record["result"]["k"])
        self.assertEqual(reopened.all(project_id="proj-freeze"), [record])

        key = hashlib.sha256("proj-freeze".encode("utf-8")).hexdigest()
        project_file = root / "data_pool" / "projects" / (key + ".json")
        stored = json.loads(project_file.read_text(encoding="utf-8"))
        self.assertEqual(stored["submissions"], [])
        self.assertEqual(stored["records"][0]["analytic"], expected_analytic)

        replayed = reopened.complete(
            submission.submission_id,
            raw_result,
            analytic=expected_analytic,
            formula_version="2d-v2",
        )
        self.assertEqual(replayed["revision"], record["revision"])
        self.assertEqual(replayed["analytic"], expected_analytic)
        self.assertEqual(replayed["formulaVersion"], "2d-v2")


    def test_12_frozen_evidence_rejects_callback_tampering_and_keeps_pending(self):
        pool = DataPool(self.tmp / "tamper-root", current_project_id="proj-tamper")
        frozen_analytic = {"L": 60e-6, "M": None, "k": None, "Rac": 0}
        submission = pool.submit(
            DEFAULT_INPUT,
            project_id="proj-tamper",
            run_id="run-tamper",
            source="2d",
            analytic=frozen_analytic,
            formula_version="2d-v1",
        )
        with self.assertRaises(ValidationError):
            pool.complete(
                submission.submission_id,
                DEFAULT_RESULT,
                analytic={"L": 61e-6, "M": None, "k": None, "Rac": 0},
                formula_version="2d-v1",
            )
        with self.assertRaises(ValidationError):
            pool.complete(
                submission.submission_id,
                DEFAULT_RESULT,
                analytic=frozen_analytic,
                formula_version="2d-v2",
            )
        # 失败回调不得消费 pending 或写入部分记录。
        self.assertEqual(pool.all(project_id="proj-tamper"), [])
        record = pool.complete(
            submission.submission_id,
            DEFAULT_RESULT,
            analytic={"Rac": 0, "k": None, "M": None, "L": 60e-6},
            formula_version="2d-v1",
        )
        self.assertEqual(record["analytic"], frozen_analytic)
        self.assertEqual(record["formulaVersion"], "2d-v1")
        self.assertEqual(len(pool.all(project_id="proj-tamper")), 1)

        # 显式冻结 null 也必须拒绝非 null 回调，而不能按未提供处理。
        frozen_none = pool.submit(
            DEFAULT_INPUT,
            project_id="proj-tamper",
            run_id="run-none",
            source="2d",
            analytic=None,
            formula_version=None,
        )
        with self.assertRaises(ValidationError):
            pool.complete(frozen_none.submission_id, DEFAULT_RESULT, analytic={"L": 0})
        with self.assertRaises(ValidationError):
            pool.complete(
                frozen_none.submission_id, DEFAULT_RESULT, formula_version="2d-v1"
            )
        none_record = pool.complete(frozen_none.submission_id, DEFAULT_RESULT)
        self.assertIsNone(none_record["analytic"])
        self.assertIsNone(none_record["formulaVersion"])
        self.assertEqual(len(pool.all(project_id="proj-tamper")), 2)


    def test_13_same_id_different_evidence_replay_rejected_for_pending_and_completed(self):
        root = self.tmp / "evidence-replay"
        pool = DataPool(root, current_project_id="proj-evidence")
        submission = pool.submit(
            DEFAULT_INPUT,
            project_id="proj-evidence",
            run_id="run-evidence",
            source="2d",
            analytic={"L": 60e-6, "M": None},
            formula_version="2d-v1",
        )
        with self.assertRaises(ValidationError):
            pool.submit(
                DEFAULT_INPUT,
                project_id="proj-evidence",
                run_id="run-evidence",
                source="2d",
                analytic={"L": 61e-6, "M": None},
                formula_version="2d-v1",
            )
        with self.assertRaises(ValidationError):
            pool.submit(
                DEFAULT_INPUT,
                project_id="proj-evidence",
                run_id="run-evidence",
                source="2d",
                analytic={"L": 60e-6, "M": None},
                formula_version="2d-v2",
            )
        # 同值重放（键顺序不同）仍幂等，且不会替换已冻结证据。
        pending_replay = pool.submit(
            DEFAULT_INPUT,
            project_id="proj-evidence",
            run_id="run-evidence",
            source="2d",
            analytic={"M": None, "L": 60e-6},
            formula_version="2d-v1",
        )
        self.assertTrue(pending_replay.replayed)
        self.assertEqual(pending_replay.state, "pending")
        record = pool.complete(submission.submission_id, DEFAULT_RESULT)
        self.assertEqual(record["analytic"], {"L": 60e-6, "M": None})
        self.assertEqual(record["formulaVersion"], "2d-v1")
        revision = record["revision"]
        for kwargs in (
            {"analytic": {"L": 61e-6, "M": None}},
            {"formula_version": "2d-v2"},
            {"analytic": None},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValidationError):
                    pool.complete(submission.submission_id, DEFAULT_RESULT, **kwargs)
                self.assertEqual(
                    pool.get(record["sampleId"], project_id="proj-evidence")["revision"],
                    revision,
                )
        with self.assertRaises(ValidationError):
            pool.submit(
                DEFAULT_INPUT,
                project_id="proj-evidence",
                run_id="run-evidence",
                source="2d",
                analytic={"L": 61e-6, "M": None},
            )
        locked = pool.lock(record["sampleId"], project_id="proj-evidence")
        self.assertTrue(locked["locked"])
        with self.assertRaises(ValidationError):
            pool.complete(
                submission.submission_id,
                DEFAULT_RESULT,
                analytic={"L": 61e-6, "M": None},
                formula_version="2d-v1",
            )
        same = pool.complete(
            submission.submission_id,
            DEFAULT_RESULT,
            analytic={"M": None, "L": 60e-6},
            formula_version="2d-v1",
        )
        self.assertEqual(same["revision"], locked["revision"])
        self.assertTrue(same["locked"])
        # 旧便捷入口同身份重放不同证据同样拒绝。
        with self.assertRaises(ValidationError):
            pool.record(
                DEFAULT_INPUT,
                project_id="proj-evidence",
                run_id="run-evidence",
                source="2d",
                result=DEFAULT_RESULT,
                analytic={"L": 62e-6, "M": None},
                formula_version="2d-v1",
            )


    def test_14_legacy_pending_measurement_isolation_and_restore_are_lossless(self):
        root = self.tmp / "legacy-freeze"
        pool = DataPool(root, current_project_id="proj-legacy")
        old_submission = pool.submit(
            DEFAULT_INPUT,
            project_id="proj-legacy",
            run_id="run-old",
            source="2d",
        )
        key = hashlib.sha256("proj-legacy".encode("utf-8")).hexdigest()
        project_file = root / "data_pool" / "projects" / (key + ".json")
        pending_raw = json.loads(project_file.read_text(encoding="utf-8"))[
            "submissions"
        ][0]
        self.assertNotIn("analytic", pending_raw)
        self.assertNotIn("formulaVersion", pending_raw)
        old_record = pool.complete(
            old_submission.submission_id,
            DEFAULT_RESULT,
            analytic={"L": 60e-6, "M": None, "Rac": 0},
            formula_version="legacy-v1",
        )
        self.assertEqual(old_record["analytic"], {"L": 60e-6, "M": None, "Rac": 0})
        self.assertEqual(old_record["formulaVersion"], "legacy-v1")

        measured = pool.submit(
            {"turnIns": 0, "fixture": "synthetic-measurement"},
            project_id="proj-legacy",
            run_id="run-measured",
            source={
                "type": "measured",
                "instrument": "synthetic-LCR",
                "engine": "fixture",
            },
            training_use="training",
            analytic={"L": 55e-6, "M": None, "k": None, "Rac": 0},
            formula_version="measured-v1",
        )
        reopened = DataPool(root)
        measured_record = reopened.complete(
            measured.submission_id,
            {"L": 55e-6, "M": None, "k": None, "Rac": 0, "converged": True},
        )
        self.assertEqual(measured_record["trainingUse"], "validation")
        self.assertFalse(measured_record["trainingEligible"])
        self.assertEqual(measured_record["analytic"]["Rac"], 0)
        self.assertIsNone(measured_record["analytic"]["M"])
        self.assertIsNone(measured_record["analytic"]["k"])
        self.assertEqual(measured_record["formulaVersion"], "measured-v1")

        for record in (old_record, measured_record):
            sample_id = record["sampleId"]
            if not reopened.get(sample_id, project_id="proj-legacy")["locked"]:
                reopened.lock(sample_id, project_id="proj-legacy")
        snapshot = reopened.snapshot(project_id="proj-legacy")
        exported = reopened.export(project_id="proj-legacy")
        restored = DataPool(self.tmp / "restored-freeze", current_project_id="proj-legacy")
        dry_run = restored.import_data(exported, dry_run=True)
        self.assertEqual(dry_run["added"], 2)
        self.assertEqual(restored.all(project_id="proj-legacy"), [])
        report = restored.import_data(exported)
        self.assertEqual(report["added"], 2)
        snapshot_records = snapshot["projects"][0]["records"]
        restored_records = restored.all(project_id="proj-legacy")
        self.assertEqual(restored_records, snapshot_records)
        self.assertEqual(restored_records, exported["projects"][0]["records"])
        self.assertTrue(all(item["locked"] for item in restored_records))
        self.assertEqual(restored.stats(project_id="proj-legacy")["trainingEligible"], 0)
        by_run = {item["runId"]: item for item in restored_records}
        self.assertEqual(by_run["run-old"]["analytic"]["Rac"], 0)
        self.assertIsNone(by_run["run-old"]["analytic"]["M"])
        self.assertEqual(by_run["run-measured"]["formulaVersion"], "measured-v1")
        self.assertIsNone(by_run["run-measured"]["result"]["M"])
        self.assertIsNone(by_run["run-measured"]["result"]["k"])


    def test_15_submit_validates_frozen_evidence_and_corrupt_pending_is_rejected(self):
        root = self.tmp / "freeze-validation"
        pool = DataPool(root, current_project_id="proj-freeze-check")
        with self.assertRaises(ValidationError):
            pool.submit(
                DEFAULT_INPUT,
                project_id="proj-freeze-check",
                run_id="run-bad-formula",
                source="2d",
                formula_version=123,
            )
        with self.assertRaises(ValidationError):
            pool.submit(
                DEFAULT_INPUT,
                project_id="proj-freeze-check",
                run_id="run-nan",
                source="2d",
                analytic={"L": float("nan")},
            )
        self.assertEqual(pool.all(project_id="proj-freeze-check"), [])

        pool.submit(
            DEFAULT_INPUT,
            project_id="proj-freeze-check",
            run_id="run-corrupt",
            source="2d",
        )
        key = hashlib.sha256("proj-freeze-check".encode("utf-8")).hexdigest()
        project_file = root / "data_pool" / "projects" / (key + ".json")
        env = json.loads(project_file.read_text(encoding="utf-8"))
        env["submissions"][0]["formulaVersion"] = 123
        project_file.write_bytes(
            (json.dumps(env, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        )
        backup_dir = root / "data_pool" / "backups" / key
        for backup in backup_dir.glob("rev-*.json"):
            backup.unlink()
        reopened = DataPool(root, current_project_id="proj-freeze-check")
        with self.assertRaises(CorruptionError):
            reopened.all(project_id="proj-freeze-check")


if __name__ == "__main__":
    unittest.main()
