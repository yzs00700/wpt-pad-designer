# -*- coding: utf-8 -*-
"""Offline tests for the explicit simulation-source intake adapter.

Every record here is a synthetic fixture written into a temporary data
directory under ``tests/.tmp_wpt_pool_intake``.  No user
project, PC95 measurement, solver, service or current form is read.
"""
from __future__ import annotations

import copy
import os
import tempfile
import unittest
from pathlib import Path

from wpt_data_pool import DataPool, LockedRecordError
from wpt_pool_intake import (
    INTAKE_SOURCES,
    IntakeError,
    IntakeRejected,
    classify_outcome,
    complete_run,
    normalize_source,
    submit_run,
)


TEST_DIR = Path(__file__).resolve().parent
TMP_ROOT = TEST_DIR / ".tmp_wpt_pool_intake"

INPUT_2D = {
    "freqHz": 85000,
    "turnIns": 0,
    "gapMm": 20.0,
    "rx": {"enabled": False, "turns": 0},
}
WORKER_OK = {
    "ok": True,
    "L": 60e-6,
    "M": 12e-6,
    "k": 0.4,
    "Rac": 0.8,
    "converged": True,
}


class IntakeAdapterTests(unittest.TestCase):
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
        self.pool = DataPool(self.data_dir, current_project_id="proj-intake")

    def tearDown(self):
        for key, value in self._old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tmp.cleanup()

    def submit(self, **kwargs):
        base = dict(
            project_id="proj-intake",
            project_name="同名工程",
            case_id="case-1",
            run_id="run-1",
            source="fem2d",
            input=copy.deepcopy(INPUT_2D),
            analytic={"L": 60e-6, "M": None, "k": None, "Rac": 0},
            formula_version="fem2d-v1",
        )
        base.update(kwargs)
        return submit_run(self.pool, **base)

    def done(self, **extra):
        status = {"status": "done"}
        status.update(extra)
        return status


    def test_01_submit_freezes_evidence_and_rejects_different_same_identity(self):
        analytic = {"L": 60e-6, "M": None, "k": None, "Rac": 0}
        input_value = copy.deepcopy(INPUT_2D)
        submission = self.submit(input=input_value, analytic=analytic)
        self.assertEqual(submission.state, "pending")
        self.assertFalse(submission.replayed)
        # 调用方事后改对象不得影响冻结快照。
        input_value["turnIns"] = 99
        analytic["L"] = 1.0
        self.assertEqual(submission.input["turnIns"], 0)
        self.assertEqual(submission.analytic["L"], 60e-6)
        self.assertEqual(submission.formula_version, "fem2d-v1")

        # 同身份同证据重放：幂等返回同一句柄。
        again = self.submit()
        self.assertTrue(again.replayed)
        self.assertEqual(again.submission_id, submission.submission_id)

        # 同身份不同 input / 解析证据：显式拒绝，不静默覆盖。
        with self.assertRaises(IntakeError):
            self.submit(input={"freqHz": 1})
        with self.assertRaises(IntakeError):
            self.submit(analytic={"L": 1.0, "M": None, "k": None, "Rac": 0})
        with self.assertRaises(IntakeError):
            self.submit(formula_version="fem2d-v2")
        self.assertEqual(self.pool.all(project_id="proj-intake"), [])

    def test_02_restart_completes_from_submission_id_and_keeps_frozen_values(self):
        submission = self.submit(analytic={"L": 60e-6, "M": None, "k": None, "Rac": 0})
        reopened = DataPool(self.data_dir)  # 无 current_project_id，仅凭 submission_id。
        record = complete_run(
            reopened, submission.submission_id, self.done(), copy.deepcopy(WORKER_OK)
        )
        self.assertEqual(record["formulaVersion"], "fem2d-v1")
        self.assertEqual(record["analytic"], {"L": 60e-6, "M": None, "k": None, "Rac": 0})
        self.assertEqual(record["input"], INPUT_2D)
        self.assertEqual(record["result"], WORKER_OK)
        self.assertEqual(record["status"], "draft")
        self.assertEqual(record["trainingUse"], "none")
        self.assertIs(record["trainingEligible"], False)

    def test_03_same_project_name_different_ids_are_isolated(self):
        self.submit(project_id="proj-a", project_name="同名工程", run_id="shared")
        self.submit(project_id="proj-b", project_name="同名工程", run_id="shared")
        complete_run(self.pool, self.submit(project_id="proj-a", project_name="同名工程", run_id="shared").submission_id, self.done(), copy.deepcopy(WORKER_OK))
        complete_run(self.pool, self.submit(project_id="proj-b", project_name="同名工程", run_id="shared").submission_id, self.done(), copy.deepcopy(WORKER_OK))
        a = self.pool.all(project_id="proj-a")
        b = self.pool.all(project_id="proj-b")
        self.assertEqual(len(a), 1)
        self.assertEqual(len(b), 1)
        self.assertNotEqual(a[0]["sampleId"], b[0]["sampleId"])
        self.assertNotEqual(a[0]["submissionId"], b[0]["submissionId"])
        self.assertEqual(a[0]["projectId"], "proj-a")
        self.assertEqual(b[0]["projectId"], "proj-b")

    def test_04_cancelled_with_successful_file_is_rejected_and_keeps_pending(self):
        submission = self.submit()
        with self.assertRaises(IntakeRejected):
            complete_run(
                self.pool,
                submission,
                {"status": "cancelled", "cancelled": True, "result": copy.deepcopy(WORKER_OK)},
                copy.deepcopy(WORKER_OK),
            )
        with self.assertRaises(IntakeRejected):
            complete_run(
                self.pool,
                submission,
                {"status": "done", "cancelled": True},
                copy.deepcopy(WORKER_OK),
            )
        self.assertEqual(self.pool.all(project_id="proj-intake"), [])
        # 待完成提交仍保留，之后可正常完成。
        record = complete_run(self.pool, submission, self.done(), copy.deepcopy(WORKER_OK))
        self.assertEqual(record["result"], WORKER_OK)
        self.assertEqual(len(self.pool.all(project_id="proj-intake")), 1)

    def test_05_failure_convergence_and_non_strict_ok_are_rejected(self):
        submission = self.submit()
        bad_cases = [
            ({"status": "error", "error": "boom"}, copy.deepcopy(WORKER_OK)),
            ({"status": "running"}, copy.deepcopy(WORKER_OK)),
            ({"status": "done"}, {"ok": False, "converged": True}),
            ({"status": "done"}, {"converged": True}),
            ({"status": "done"}, {"ok": 1, "converged": True}),
            ({"status": "done"}, {"ok": "true"}),
            ({"status": "done"}, {"ok": True, "error": "boom"}),
            ({"status": "done"}, {"ok": True, "cancelled": True}),
            ({"status": "done", "result": {"ok": True, "L": 1.0}}, copy.deepcopy(WORKER_OK)),
        ]
        for bridge_status, worker_result in bad_cases:
            with self.assertRaises(IntakeRejected):
                complete_run(self.pool, submission, bridge_status, worker_result)
        self.assertEqual(self.pool.all(project_id="proj-intake"), [])
        verdict = classify_outcome({"status": "done"}, {"ok": False, "converged": True})
        self.assertFalse(verdict["accepted"])
        self.assertTrue(verdict["reasons"])
        self.assertTrue(verdict["converged"])

    def test_06_repeat_completion_is_idempotent_and_lock_blocks_different_result(self):
        submission = self.submit()
        first = complete_run(self.pool, submission, self.done(), copy.deepcopy(WORKER_OK))
        second = complete_run(self.pool, submission, self.done(), copy.deepcopy(WORKER_OK))
        self.assertEqual(first["revision"], second["revision"])
        self.assertEqual(len(self.pool.all(project_id="proj-intake")), 1)

        self.pool.lock(first["sampleId"], project_id="proj-intake")
        same_again = complete_run(self.pool, submission, self.done(), copy.deepcopy(WORKER_OK))
        self.assertTrue(same_again["locked"])
        different = dict(WORKER_OK)
        different["L"] = 1.0
        with self.assertRaises(LockedRecordError):
            complete_run(self.pool, submission, self.done(), different)
        self.assertEqual(len(self.pool.all(project_id="proj-intake")), 1)

    def test_07_asymmetric_rx_explicit_zero_and_missing_side_are_lossless(self):
        rx_input = {
            "freqHz": 85000,
            "turnIns": 0,
            "tx": {"turns": 12, "layers": 2},
            "rx": {"enabled": True, "turns": 4, "bundle": [0, 0]},
            "gapMm": 0,
        }
        submission = self.submit(
            input=copy.deepcopy(rx_input),
            analytic={"L": 60e-6, "M": None, "k": None, "Rac": 0, "convergence": False},
        )
        result = {"ok": True, "L": 60e-6, "M": None, "k": None, "Rac": 0, "converged": True}
        record = complete_run(self.pool, submission, self.done(), result)
        self.assertEqual(record["input"], rx_input)
        self.assertEqual(record["input"]["turnIns"], 0)
        self.assertEqual(record["input"]["gapMm"], 0)
        self.assertIs(record["input"]["rx"]["enabled"], True)
        self.assertEqual(record["input"]["rx"]["bundle"], [0, 0])
        self.assertIn("M", record["result"])
        self.assertIsNone(record["result"]["M"])
        self.assertIsNone(record["result"]["k"])
        self.assertEqual(record["result"]["Rac"], 0)
        self.assertIsNone(record["analytic"]["M"])
        self.assertIs(record["analytic"]["convergence"], False)

    def test_08_source_normalization_is_whitelisted_and_keeps_provenance(self):
        self.assertEqual(normalize_source(" FEM3D "), {"id": "fem3d", "type": "fem3d"})
        mapped = normalize_source({"id": "thermal", "engine": "synthetic-thermal"})
        self.assertEqual(mapped["id"], "thermal")
        self.assertEqual(mapped["engine"], "synthetic-thermal")
        for bad in ("measured", "solver", "", None, 3):
            with self.assertRaises(IntakeError):
                normalize_source(bad)
        with self.assertRaises(IntakeError):
            normalize_source({"id": "fem2d", "type": "fem3d"})
        with self.assertRaises(IntakeError):
            normalize_source({"engine": "synthetic"})
        with self.assertRaises(IntakeError):
            normalize_source({"id": "fem2d", "isMeasurement": True})
        self.assertEqual(set(INTAKE_SOURCES), {"fem2d", "fem3d", "thermal"})

        record = complete_run(
            self.pool,
            self.submit(source={"id": "fem3d", "engine": "synthetic-3d"}, run_id="run-3d").submission_id,
            self.done(),
            copy.deepcopy(WORKER_OK),
        )
        self.assertEqual(record["source"]["id"], "fem3d")
        self.assertEqual(record["source"]["engine"], "synthetic-3d")

    def test_09_thermal_source_never_trains_and_rejected_write_is_empty(self):
        submission = self.submit(source="thermal", run_id="run-thermal")
        with self.assertRaises(IntakeRejected):
            complete_run(self.pool, submission, {"status": "error"}, copy.deepcopy(WORKER_OK))
        self.assertEqual(self.pool.all(project_id="proj-intake"), [])
        record = complete_run(self.pool, submission, self.done(), copy.deepcopy(WORKER_OK))
        self.assertEqual(record["trainingUse"], "none")
        self.assertIs(record["trainingEligible"], False)
        stats = self.pool.stats(project_id="proj-intake")
        self.assertEqual(stats["trainingEligible"], 0)


    def test_callback_identity_uses_persisted_submission_after_restart(self):
        handle = self.submit()
        reopened = DataPool(self.data_dir)
        for field, wrong in (("projectId", "other"), ("case_id", "other"),
                             ("runId", "run-2"), ("run_id", None),
                             ("source", {"id": "fem3d"}), ("sourceKey", "thermal"),
                             ("submissionId", "other")):
            for origin in ("bridge", "worker"):
                with self.subTest(field=field, origin=origin):
                    status, worker = self.done(), dict(WORKER_OK)
                    (status if origin == "bridge" else worker)[field] = wrong
                    with self.assertRaises(IntakeRejected):
                        complete_run(reopened, handle.submission_id, status, worker)
                    self.assertEqual(reopened.all(project_id=handle.project_id), [])
        worker = dict(WORKER_OK, runId=handle.run_id, source="FEM2D")
        status = self.done(id="separate-bridge-job", projectId=handle.project_id,
                           source={"type": "fem2d"}, result=worker)
        saved = complete_run(reopened, handle.submission_id, status, worker)
        self.assertEqual(saved["result"], worker)

    def test_wrong_identity_cannot_replace_existing_draft_or_forge_handle(self):
        handle = self.submit()
        first = complete_run(self.pool, handle, self.done(), WORKER_OK)
        for token, status in (
            (handle, self.done(runId="run-2")),
            (dict(handle.to_dict(), runId="run-2"), self.done(runId="run-2")),
            (handle.submission_id, self.done(runId=handle.run_id, run_id="run-2")),
        ):
            with self.assertRaises(IntakeRejected):
                complete_run(self.pool, token, status, dict(WORKER_OK, L=999))
            self.assertEqual(self.pool.get(first["sampleId"]), first)

    def test_cannot_complete_measurement_or_training_pending_as_simulation(self):
        for source, use in (("measured", "validation"), ("fem3d", "training")):
            pending = self.pool.submit(INPUT_2D, run_id="protected", source=source, training_use=use)
            with self.assertRaises(IntakeRejected):
                complete_run(self.pool, pending.submission_id, self.done(), WORKER_OK)
            self.assertEqual(self.pool.all(), [])

if __name__ == "__main__":
    unittest.main()
