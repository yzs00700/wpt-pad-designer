# -*- coding: utf-8 -*-
"""Synthetic regression tests for the real bridge `_job_status` job id.

The real `wpt_bridge.py::_job_status` returns a dict that echoes
the job id as a top-level `id` (both the 3D and thermal job maps use
`{"id": jid, ...}`), not `jobId`.  `JobBook.route` must check that `id`
against the bound job id, and must also check the identity fields of an
embedded `bridge_status["result"]` before any terminal state is set.

All data here is synthetic and lives in a temporary pool under
`tests/.tmp_bridge_job_status`.  No user project, real record,
bridge, solver or service is touched.
"""
from __future__ import annotations

import copy
import os
import tempfile
import threading
import unittest
from pathlib import Path

from wpt_data_pool import DataPool
from wpt_pool_intake import IntakeRejected
from wpt_pool_jobs import JobBook, JobIdentityError, JobTerminalError


TEST_DIR = Path(__file__).resolve().parent
TMP_ROOT = TEST_DIR / ".tmp_bridge_job_status"

INPUT = {"freqHz": 85000, "turnIns": 0, "gapMm": 20.0, "rx": {"enabled": False}}
WORKER_OK = {"ok": True, "L": 60e-6, "M": 12e-6, "k": 0.4, "Rac": 0.8, "converged": True}


class BridgeJobStatusTests(unittest.TestCase):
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
        self.pool = DataPool(self.data_dir, current_project_id="proj-jobs")
        self.book = JobBook(self.pool)

    def tearDown(self):
        for key, value in self._old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tmp.cleanup()

    def submit(self, **kwargs):
        base = dict(
            project_id="proj-jobs",
            project_name="同名工程",
            case_id="case-1",
            run_id="run-1",
            source="fem2d",
            input=copy.deepcopy(INPUT),
            analytic={"L": 60e-6, "M": None, "k": None, "Rac": 0},
            formula_version="fem2d-v1",
        )
        base.update(kwargs)
        return self.book.submit(**base)

    def bridge_done(self, jid, **extra):
        """A dict shaped like `wpt_bridge._job_status` for a finished job."""
        status = {"id": jid, "status": "done", "kind": "3d"}
        status.update(extra)
        return status

    # ---- real bridge shape: top-level id is the job id (3D and thermal) ----

    def test_01_real_bridge_shape_3d_and_thermal_route_normally(self):
        three_d = self.submit(source="fem3d", run_id="run-3d")
        thermal = self.submit(source="thermal", run_id="run-thermal")
        rec3d = self.book.route(
            three_d.job_id,
            self.bridge_done(three_d.job_id, kind="3d", result=copy.deepcopy(WORKER_OK)),
            copy.deepcopy(WORKER_OK),
        )
        self.assertEqual(rec3d["sourceKey"], "fem3d")
        self.assertEqual(rec3d["runId"], "run-3d")
        self.assertEqual(self.book.state(three_d.job_id), "succeeded")
        # 已成功的同结果重放幂等（含 id 回显）。
        replay = self.book.route(
            three_d.job_id,
            self.bridge_done(three_d.job_id, kind="3d", result=copy.deepcopy(WORKER_OK)),
            copy.deepcopy(WORKER_OK),
        )
        self.assertEqual(replay["revision"], rec3d["revision"])

        rec_t = self.book.route(
            thermal.job_id,
            self.bridge_done(thermal.job_id, kind="thermal", result=copy.deepcopy(WORKER_OK)),
            copy.deepcopy(WORKER_OK),
        )
        self.assertEqual(rec_t["sourceKey"], "thermal")
        self.assertEqual(self.book.state(thermal.job_id), "succeeded")
        self.assertEqual(len(self.pool.all(project_id="proj-jobs")), 2)

    # ---- top-level id must equal the bound job id ----

    def test_02_top_level_id_mismatch_is_rejected_without_pollution(self):
        first = self.submit(run_id="run-a")
        second = self.submit(run_id="run-b")
        # 桥接状态顶层 id 指向另一个作业：拒绝，两作业都保持 pending，不写池。
        with self.assertRaises(JobIdentityError):
            self.book.route(
                first.job_id,
                self.bridge_done(second.job_id),
                copy.deepcopy(WORKER_OK),
            )
        self.assertEqual(self.book.state(first.job_id), "pending")
        self.assertEqual(self.book.state(second.job_id), "pending")
        self.assertEqual(self.pool.all(project_id="proj-jobs"), [])

        # id 与 jobId 同时出现：逐一核对，任一不符都拒绝。
        with self.assertRaises(JobIdentityError):
            self.book.route(
                first.job_id,
                self.bridge_done(first.job_id, jobId="job-other"),
                copy.deepcopy(WORKER_OK),
            )
        with self.assertRaises(JobIdentityError):
            self.book.route(
                first.job_id,
                self.bridge_done("job-other", jobId=first.job_id),
                copy.deepcopy(WORKER_OK),
            )
        with self.assertRaises(JobIdentityError):
            self.book.route(
                first.job_id,
                self.bridge_done(first.job_id, job_id=second.job_id),
                copy.deepcopy(WORKER_OK),
            )
        self.assertEqual(self.book.state(first.job_id), "pending")
        self.assertEqual(self.pool.all(project_id="proj-jobs"), [])

        # id 与 jobId 都正确时正常通过。
        record = self.book.route(
            first.job_id,
            self.bridge_done(first.job_id, jobId=first.job_id, job_id=first.job_id),
            copy.deepcopy(WORKER_OK),
        )
        self.assertEqual(record["runId"], "run-a")
        self.assertEqual(self.book.state(second.job_id), "pending")

    # ---- a mis-routed cancel must not cancel the wrong job, nor allow a late success ----

    def test_03_cancel_misroute_is_rejected_and_late_success_is_refused(self):
        first = self.submit(run_id="run-a")
        second = self.submit(run_id="run-b")
        with self.assertRaises(JobIdentityError):
            self.book.route(
                first.job_id,
                {"id": second.job_id, "status": "cancelled", "cancelled": True},
                None,
            )
        self.assertEqual(self.book.state(first.job_id), "pending")
        self.assertEqual(self.book.state(second.job_id), "pending")

        # 正确 id 的取消落终态。
        with self.assertRaises(IntakeRejected):
            self.book.route(
                first.job_id,
                {"id": first.job_id, "status": "cancelled", "cancelled": True},
                None,
            )
        self.assertEqual(self.book.state(first.job_id), "cancelled")
        # 迟到的成功（id 正确）也被终态拒绝，不写池。
        with self.assertRaises(JobTerminalError):
            self.book.route(
                first.job_id,
                self.bridge_done(first.job_id),
                copy.deepcopy(WORKER_OK),
            )
        self.assertEqual(self.book.state(first.job_id), "cancelled")
        self.assertEqual(self.pool.all(project_id="proj-jobs"), [])

        # 另一个作业不受影响，仍可正常完成。
        record = self.book.route(
            second.job_id,
            self.bridge_done(second.job_id),
            copy.deepcopy(WORKER_OK),
        )
        self.assertEqual(record["runId"], "run-b")
        self.assertEqual(len(self.pool.all(project_id="proj-jobs")), 1)

    # ---- bridge_status.result identity is checked before any terminal state ----

    def test_04_bridge_result_identity_checked_before_terminal(self):
        binding = self.submit()
        for field, wrong in (
            ("jobId", "job-other"),
            ("job_id", "job-other"),
            ("projectId", "other-project"),
            ("runId", "run-other"),
            ("source", "fem3d"),
        ):
            with self.subTest(field=field):
                # 桥接内嵌 result 带错配身份，而传入的 worker_result 干净：
                # 必须在落终态前以身份错配拒绝，而不是被当成结果不一致 -> failed。
                bad_result = dict(WORKER_OK, **{field: wrong})
                with self.assertRaises(JobIdentityError):
                    self.book.route(
                        binding.job_id,
                        self.bridge_done(binding.job_id, result=bad_result),
                        copy.deepcopy(WORKER_OK),
                    )
                self.assertEqual(self.book.state(binding.job_id), "pending")
                self.assertEqual(self.pool.all(project_id="proj-jobs"), [])
        # 结果里的业务 id 不是任务号：不得拿它来核对 job id。
        with_id = dict(WORKER_OK, id="coil-business-id")
        record = self.book.route(
            binding.job_id,
            self.bridge_done(binding.job_id, result=copy.deepcopy(with_id)),
            copy.deepcopy(with_id),
        )
        self.assertEqual(record["runId"], "run-1")

        # 结果里显式给出的身份与归属一致时仍可通过。
        other = self.submit(run_id="run-2")
        good = dict(
            WORKER_OK,
            jobId=other.job_id,
            projectId="proj-jobs",
            runId="run-2",
            source="fem2d",
        )
        ok = self.book.route(
            other.job_id,
            self.bridge_done(other.job_id, result=copy.deepcopy(good)),
            copy.deepcopy(good),
        )
        self.assertEqual(ok["runId"], "run-2")

    # ---- cross echo under real threads: no cross-pollution ----

    def test_05_cross_echo_under_threads_is_rejected_and_then_correct_route_works(self):
        first = self.submit(run_id="run-a")
        second = self.submit(run_id="run-b")
        barrier = threading.Barrier(4)
        errors: list[type] = []
        lock = threading.Lock()

        def cross(job_id, other_id):
            barrier.wait()
            try:
                self.book.route(
                    job_id,
                    self.bridge_done(other_id),
                    copy.deepcopy(WORKER_OK),
                )
            except JobIdentityError:
                with lock:
                    errors.append(JobIdentityError)

        threads = [
            threading.Thread(target=cross, args=(first.job_id, second.job_id)),
            threading.Thread(target=cross, args=(first.job_id, second.job_id)),
            threading.Thread(target=cross, args=(second.job_id, first.job_id)),
            threading.Thread(target=cross, args=(second.job_id, first.job_id)),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(len(errors), 4)
        self.assertEqual(self.book.state(first.job_id), "pending")
        self.assertEqual(self.book.state(second.job_id), "pending")
        self.assertEqual(self.pool.all(project_id="proj-jobs"), [])

        rec_a = self.book.route(
            first.job_id, self.bridge_done(first.job_id), copy.deepcopy(WORKER_OK)
        )
        rec_b = self.book.route(
            second.job_id, self.bridge_done(second.job_id), copy.deepcopy(WORKER_OK)
        )
        self.assertEqual(rec_a["runId"], "run-a")
        self.assertEqual(rec_b["runId"], "run-b")
        self.assertEqual(len(self.pool.all(project_id="proj-jobs")), 2)


if __name__ == "__main__":
    unittest.main()
