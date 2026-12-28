# -*- coding: utf-8 -*-
"""Offline tests for the in-process job binding adapter.

All data is synthetic and lives in a temporary pool under
``tests/.tmp_pool_jobs``.  No user project, real record, bridge,
solver or service is touched.
"""
from __future__ import annotations

import copy
import os
import tempfile
import threading
import unittest
from pathlib import Path

from wpt_data_pool import DataPool, LockedRecordError
from wpt_pool_intake import IntakeRejected, complete_run, submit_run
from wpt_pool_jobs import (
    JobBook,
    JobConflictError,
    JobIdentityError,
    JobNotTerminalError,
    JobTerminalError,
    UnknownJobError,
)


TEST_DIR = Path(__file__).resolve().parent
TMP_ROOT = TEST_DIR / ".tmp_pool_jobs"

INPUT = {"freqHz": 85000, "turnIns": 0, "gapMm": 20.0, "rx": {"enabled": False}}
WORKER_OK = {"ok": True, "L": 60e-6, "M": 12e-6, "k": 0.4, "Rac": 0.8, "converged": True}


class JobBookTests(unittest.TestCase):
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

    @staticmethod
    def done(**extra):
        status = {"status": "done"}
        status.update(extra)
        return status


    def test_01_bind_routes_identityless_result_and_success_replay_is_idempotent(self):
        binding = self.submit()
        self.assertEqual(binding.state, "pending")
        self.assertTrue(binding.job_id.startswith("job-"))
        # 旧结果不带任何身份，只能靠 job_id 路由。
        record = self.book.route(binding.job_id, self.done(), copy.deepcopy(WORKER_OK))
        self.assertEqual(record["projectId"], "proj-jobs")
        self.assertEqual(record["runId"], "run-1")
        self.assertEqual(record["trainingUse"], "none")
        self.assertIs(record["trainingEligible"], False)
        self.assertEqual(self.book.state(binding.job_id), "succeeded")

        # 已成功重放幂等：不增记录、不改 revision。
        replay = self.book.route(binding.job_id, self.done(), copy.deepcopy(WORKER_OK))
        self.assertEqual(replay["revision"], record["revision"])
        self.assertEqual(len(self.pool.all(project_id="proj-jobs")), 1)
        # 不同结果重放被终态拒绝。
        with self.assertRaises(JobTerminalError):
            self.book.route(binding.job_id, self.done(), dict(WORKER_OK, L=999))
        self.assertEqual(self.pool.get(record["sampleId"])["result"]["L"], WORKER_OK["L"])

    def test_02_unknown_job_after_restart_is_rejected(self):
        binding = self.submit()
        # 新进程等价：新 JobBook 实例丢失全部进程内绑定。
        restarted = JobBook(DataPool(self.data_dir))
        with self.assertRaises(UnknownJobError):
            restarted.route(binding.job_id, self.done(), copy.deepcopy(WORKER_OK))
        with self.assertRaises(UnknownJobError):
            restarted.route("job-does-not-exist", self.done(), copy.deepcopy(WORKER_OK))
        # 原进程内仍可完成，说明拒绝只来自绑定丢失而非数据被删。
        record = self.book.route(binding.job_id, self.done(), copy.deepcopy(WORKER_OK))
        self.assertEqual(record["runId"], "run-1")

    def test_03_binding_conflicts_and_resurrection_are_rejected(self):
        handle = submit_run(
            self.pool, project_id="proj-jobs", run_id="run-1", source="fem2d",
            input=copy.deepcopy(INPUT),
            analytic={"L": 60e-6, "M": None, "k": None, "Rac": 0},
            formula_version="fem2d-v1",
        )
        binding = self.book.bind(handle)
        # 同一提交重复绑定同一作业：幂等重放。
        again = self.book.bind(handle)
        self.assertTrue(again.replayed)
        self.assertEqual(again.job_id, binding.job_id)
        # 同一提交改绑另一个 job_id：冲突。
        with self.assertRaises(JobConflictError):
            self.book.bind(handle, job_id="job-new")
        # job_id 已被另一提交占用：冲突。
        other = submit_run(
            self.pool, project_id="proj-jobs", run_id="run-2", source="fem2d",
            input=copy.deepcopy(INPUT),
            analytic={"L": 60e-6, "M": None, "k": None, "Rac": 0},
            formula_version="fem2d-v1",
        )
        with self.assertRaises(JobConflictError):
            self.book.bind(other, job_id=binding.job_id)
        # 已终态作业不能通过重新绑定复活。
        self.book.route(binding.job_id, self.done(), copy.deepcopy(WORKER_OK))
        with self.assertRaises(JobTerminalError):
            self.book.bind(handle)

    def test_04_wrong_identity_echo_is_rejected_and_nothing_written(self):
        binding = self.submit()
        for field, wrong in (
            ("projectId", "other"),
            ("runId", "run-2"),
            ("caseId", "other"),
            ("source", "fem3d"),
            ("sourceKey", "thermal"),
            ("submissionId", "other"),
        ):
            with self.subTest(field=field):
                with self.assertRaises(JobIdentityError):
                    self.book.route(
                        binding.job_id, self.done(**{field: wrong}), copy.deepcopy(WORKER_OK)
                    )
        self.assertEqual(self.pool.all(project_id="proj-jobs"), [])
        self.assertEqual(self.book.state(binding.job_id), "pending")
        # 正确的身份回显仍可通过。
        record = self.book.route(
            binding.job_id,
            self.done(projectId="proj-jobs", runId="run-1", source="fem2d"),
            copy.deepcopy(WORKER_OK),
        )
        self.assertEqual(record["runId"], "run-1")

    def test_05_cancel_then_late_success_is_refused_and_stays_terminal(self):
        binding = self.submit()
        with self.assertRaises(IntakeRejected):
            self.book.route(
                binding.job_id,
                {"status": "cancelled", "cancelled": True},
                copy.deepcopy(WORKER_OK),
            )
        self.assertEqual(self.book.state(binding.job_id), "cancelled")
        self.assertEqual(self.pool.all(project_id="proj-jobs"), [])
        # 迟到的成功被拒。
        with self.assertRaises(JobTerminalError):
            self.book.route(binding.job_id, self.done(), copy.deepcopy(WORKER_OK))
        self.assertEqual(self.book.state(binding.job_id), "cancelled")
        self.assertEqual(self.pool.all(project_id="proj-jobs"), [])

    def test_06_failure_is_terminal_and_non_terminal_status_keeps_pending(self):
        binding = self.submit()
        with self.assertRaises(JobNotTerminalError):
            self.book.route(binding.job_id, {"status": "running"}, copy.deepcopy(WORKER_OK))
        self.assertEqual(self.book.state(binding.job_id), "pending")
        with self.assertRaises(IntakeRejected):
            self.book.route(
                binding.job_id, self.done(), {"ok": False, "error": "boom", "converged": True}
            )
        self.assertEqual(self.book.state(binding.job_id), "failed")
        with self.assertRaises(JobTerminalError):
            self.book.route(binding.job_id, self.done(), copy.deepcopy(WORKER_OK))
        self.assertEqual(self.pool.all(project_id="proj-jobs"), [])

    def test_07_same_run_three_sources_route_independently(self):
        jobs = {}
        for source in ("fem2d", "fem3d", "thermal"):
            jobs[source] = self.submit(source=source)
        self.assertEqual(len({b.job_id for b in jobs.values()}), 3)
        for source, binding in jobs.items():
            self.assertEqual(binding.source_key, source)
        rec2d = self.book.route(jobs["fem2d"].job_id, self.done(), copy.deepcopy(WORKER_OK))
        rec3d = self.book.route(
            jobs["fem3d"].job_id, self.done(), dict(WORKER_OK, L=61e-6)
        )
        rect = self.book.route(jobs["thermal"].job_id, self.done(), dict(WORKER_OK, Rac=0))
        self.assertEqual(rec2d["sourceKey"], "fem2d")
        self.assertEqual(rec3d["sourceKey"], "fem3d")
        self.assertEqual(rect["sourceKey"], "thermal")
        self.assertEqual(len(self.pool.all(project_id="proj-jobs")), 3)
        # 路由不错位：3D 的结果没有落到 2D 记录。
        self.assertEqual(rec2d["result"]["L"], WORKER_OK["L"])
        self.assertEqual(rec3d["result"]["L"], 61e-6)

    def test_08_locked_record_and_other_sources_are_unaffected(self):
        binding = self.submit()
        record = self.book.route(binding.job_id, self.done(), copy.deepcopy(WORKER_OK))
        self.pool.lock(record["sampleId"], project_id="proj-jobs")
        same = self.book.route(binding.job_id, self.done(), copy.deepcopy(WORKER_OK))
        self.assertTrue(same["locked"])
        # 已成功终态优先：不同结果重放先被终态拒绝。
        with self.assertRaises(JobTerminalError):
            self.book.route(binding.job_id, self.done(), dict(WORKER_OK, L=1.0))
        # 直接锁定既有记录后，新绑定路由不同结果会撞到 LockedRecordError。
        handle = submit_run(
            self.pool, project_id="proj-jobs", run_id="run-locked", source="fem2d",
            input=copy.deepcopy(INPUT),
            analytic={"L": 60e-6, "M": None, "k": None, "Rac": 0},
            formula_version="fem2d-v1",
        )
        seeded = complete_run(self.pool, handle, self.done(), copy.deepcopy(WORKER_OK))
        self.pool.lock(seeded["sampleId"], project_id="proj-jobs")
        other_book = JobBook(self.pool)
        locked_binding = other_book.bind(handle)
        with self.assertRaises(LockedRecordError):
            other_book.route(
                locked_binding.job_id, self.done(), dict(WORKER_OK, L=1.0)
            )
        # 别的来源（实测）直接写池不受 JobBook 影响，仍为 validation。
        measured = self.pool.record(
            INPUT, project_id="proj-jobs", run_id="run-measured", source="measured",
            result={"L": 1.0}, training_use="validation",
        )
        self.assertEqual(measured["trainingUse"], "validation")
        self.assertIs(measured["trainingEligible"], False)
        self.assertEqual(len(self.pool.all(project_id="proj-jobs")), 3)


    def test_09_real_thread_race_admits_exactly_one_result(self):
        binding = self.submit()
        barrier = threading.Barrier(8)
        outcomes: list[object] = []
        lock = threading.Lock()

        def worker(index: int) -> None:
            result = dict(WORKER_OK, L=float(60 + index))
            barrier.wait()
            try:
                value = self.book.route(binding.job_id, self.done(), result)
            except Exception as exc:  # noqa: BLE001 - record for assertion
                with lock:
                    outcomes.append(exc)
            else:
                with lock:
                    outcomes.append(value)

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        records = self.pool.all(project_id="proj-jobs")
        self.assertEqual(len(records), 1)
        self.assertEqual(self.book.state(binding.job_id), "succeeded")
        # 恰好一个线程写入；其余全部是终态拒绝（不同结果重放）。
        successes = [o for o in outcomes if isinstance(o, dict)]
        rejections = [o for o in outcomes if isinstance(o, JobTerminalError)]
        self.assertEqual(len(successes), 1)
        self.assertEqual(len(rejections), 7)
        self.assertEqual(records[0]["result"]["L"], successes[0]["result"]["L"])

    def test_10_concurrent_same_result_replay_is_idempotent(self):
        binding = self.submit()
        barrier = threading.Barrier(8)
        results: list[object] = []
        lock = threading.Lock()

        def worker() -> None:
            barrier.wait()
            try:
                value = self.book.route(binding.job_id, self.done(), copy.deepcopy(WORKER_OK))
            except Exception as exc:  # noqa: BLE001
                with lock:
                    results.append(exc)
            else:
                with lock:
                    results.append(value)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        self.assertEqual(len(self.pool.all(project_id="proj-jobs")), 1)
        self.assertTrue(all(isinstance(r, dict) for r in results), results)
        self.assertEqual({r["revision"] for r in results}, {1})
        self.assertEqual(self.book.state(binding.job_id), "succeeded")


    def test_11_routing_ignores_current_project_and_blocks_completed_rebind(self):
        # 当前工程指向别处，路由仍按 job_id 落到绑定的工程，不读 current_project_id。
        self.pool.set_current_project("some-other-project")
        binding = self.submit(project_id="proj-jobs", run_id="run-route")
        record = self.book.route(binding.job_id, self.done(), copy.deepcopy(WORKER_OK))
        self.assertEqual(record["projectId"], "proj-jobs")
        self.assertEqual(self.pool.all(project_id="proj-jobs")[0]["sampleId"], record["sampleId"])

        # 完成后再 submit_run 得到 state=completed 的句柄，不能再绑定成新作业。
        completed = submit_run(
            self.pool, project_id="proj-jobs", run_id="run-route", source="fem2d",
            input=copy.deepcopy(INPUT),
            analytic={"L": 60e-6, "M": None, "k": None, "Rac": 0},
            formula_version="fem2d-v1",
        )
        self.assertEqual(completed.state, "completed")
        with self.assertRaises(JobTerminalError):
            self.book.bind(completed)


    # ---- B7 主审反例：无结果体终态、jobId 回显、取消优先、成功/取消并发 ----

    def test_12_job_identity_echo_and_two_job_cross_echo_are_rejected(self):
        first = self.submit(run_id="run-1")
        second = self.submit(run_id="run-2")
        record = self.book.route(
            first.job_id,
            self.done(jobId=first.job_id, job_id=first.job_id),
            copy.deepcopy(WORKER_OK),
        )
        self.assertEqual(record["runId"], "run-1")
        # 第二个作业回显第一个作业的 jobId / job_id：拒绝且不写池。
        for field in ("jobId", "job_id"):
            with self.subTest(field=field):
                with self.assertRaises(JobIdentityError):
                    self.book.route(
                        second.job_id,
                        self.done(**{field: first.job_id}),
                        copy.deepcopy(WORKER_OK),
                    )
        self.assertEqual(self.book.state(second.job_id), "pending")
        self.assertEqual(len(self.pool.all(project_id="proj-jobs")), 1)
        # 两个作业交叉回显彼此身份：同样拒绝。
        with self.assertRaises(JobIdentityError):
            self.book.route(
                second.job_id,
                self.done(jobId=first.job_id, runId="run-1"),
                copy.deepcopy(WORKER_OK),
            )
        self.assertEqual(self.book.state(second.job_id), "pending")
        ok = self.book.route(
            second.job_id, self.done(jobId=second.job_id), copy.deepcopy(WORKER_OK)
        )
        self.assertEqual(ok["runId"], "run-2")

    def test_13_dual_job_id_alias_conflict_is_rejected(self):
        binding = self.submit()
        with self.assertRaises(JobIdentityError):
            self.book.route(
                binding.job_id,
                self.done(jobId=binding.job_id, job_id="job-other"),
                copy.deepcopy(WORKER_OK),
            )
        with self.assertRaises(JobIdentityError):
            self.book.route(
                binding.job_id,
                self.done(jobId="job-other", job_id=binding.job_id),
                copy.deepcopy(WORKER_OK),
            )
        with self.assertRaises(JobIdentityError):
            self.book.route(
                binding.job_id,
                self.done(jobId="job-other", job_id="job-other"),
                copy.deepcopy(WORKER_OK),
            )
        # 其他身份双别名冲突同样拒绝。
        with self.assertRaises(JobIdentityError):
            self.book.route(
                binding.job_id,
                self.done(projectId="proj-jobs", project_id="other-project"),
                copy.deepcopy(WORKER_OK),
            )
        self.assertEqual(self.book.state(binding.job_id), "pending")
        self.assertEqual(self.pool.all(project_id="proj-jobs"), [])

    def test_14_cancel_or_failure_without_result_body_still_reaches_terminal(self):
        cancelled = self.submit(run_id="run-cancel-null")
        with self.assertRaises(IntakeRejected):
            self.book.route(
                cancelled.job_id, {"status": "cancelled", "cancelled": True}, None
            )
        self.assertEqual(self.book.state(cancelled.job_id), "cancelled")
        with self.assertRaises(JobTerminalError):
            self.book.route(cancelled.job_id, self.done(), copy.deepcopy(WORKER_OK))
        self.assertEqual(self.book.state(cancelled.job_id), "cancelled")
        self.assertEqual(self.pool.all(project_id="proj-jobs"), [])

        failed = self.submit(run_id="run-fail-null")
        with self.assertRaises(IntakeRejected):
            self.book.route(failed.job_id, {"status": "failed", "error": "boom"}, None)
        self.assertEqual(self.book.state(failed.job_id), "failed")
        with self.assertRaises(JobTerminalError):
            self.book.route(failed.job_id, self.done(), copy.deepcopy(WORKER_OK))
        self.assertEqual(self.book.state(failed.job_id), "failed")
        self.assertEqual(self.pool.all(project_id="proj-jobs"), [])

    def test_15_ordinary_non_terminal_without_result_body_stays_pending(self):
        binding = self.submit()
        for status in ("queued", "running", "pending", "submitted", "started"):
            with self.subTest(status=status):
                with self.assertRaises(JobNotTerminalError):
                    self.book.route(binding.job_id, {"status": status}, None)
                self.assertEqual(self.book.state(binding.job_id), "pending")
        self.assertEqual(self.pool.all(project_id="proj-jobs"), [])
        record = self.book.route(binding.job_id, self.done(), copy.deepcopy(WORKER_OK))
        self.assertEqual(record["runId"], "run-1")

    def test_16_running_with_explicit_cancel_marker_is_cancelled(self):
        binding = self.submit()
        with self.assertRaises(IntakeRejected):
            self.book.route(
                binding.job_id, {"status": "running", "cancelled": True}, None
            )
        self.assertEqual(self.book.state(binding.job_id), "cancelled")
        with self.assertRaises(JobTerminalError):
            self.book.route(binding.job_id, self.done(), copy.deepcopy(WORKER_OK))
        other = self.submit(run_id="run-cancel-marker")
        with self.assertRaises(IntakeRejected):
            self.book.route(
                other.job_id, {"status": "running"}, {"cancelNote": "user aborted"}
            )
        self.assertEqual(self.book.state(other.job_id), "cancelled")
        self.assertEqual(self.pool.all(project_id="proj-jobs"), [])

    def test_17_real_thread_race_success_versus_cancel_admits_exactly_one_side(self):
        lock = threading.Lock()
        round_states: list[str] = []
        for round_index in range(12):
            binding = self.submit(run_id="run-race-%d" % round_index)
            barrier = threading.Barrier(6)
            local: list[tuple[str, str]] = []

            def success_worker() -> None:
                barrier.wait()
                try:
                    self.book.route(binding.job_id, self.done(), copy.deepcopy(WORKER_OK))
                except Exception as exc:  # noqa: BLE001
                    with lock:
                        local.append(("success", type(exc).__name__))
                else:
                    with lock:
                        local.append(("success", "record"))

            def cancel_worker() -> None:
                barrier.wait()
                try:
                    self.book.route(
                        binding.job_id, {"status": "cancelled", "cancelled": True}, None
                    )
                except IntakeRejected:
                    with lock:
                        local.append(("cancel", "rejected"))
                except Exception as exc:  # noqa: BLE001
                    with lock:
                        local.append(("cancel", type(exc).__name__))
                else:
                    with lock:
                        local.append(("cancel", "record"))

            threads = [threading.Thread(target=success_worker) for _ in range(3)]
            threads += [threading.Thread(target=cancel_worker) for _ in range(3)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()

            state = self.book.state(binding.job_id)
            round_states.append(state)
            if state == "succeeded":
                self.assertEqual(local.count(("success", "record")), 1)
                self.assertEqual(local.count(("cancel", "rejected")), 0)
                self.assertTrue(
                    all(kind == "JobTerminalError" for who, kind in local if who == "cancel")
                )
            else:
                self.assertEqual(state, "cancelled")
                self.assertEqual(local.count(("cancel", "rejected")), 1)
                self.assertEqual(local.count(("success", "record")), 0)
                self.assertTrue(
                    all(kind == "JobTerminalError" for who, kind in local if who == "success")
                )
        self.assertEqual(
            len(self.pool.all(project_id="proj-jobs")),
            sum(1 for state in round_states if state == "succeeded"),
        )


if __name__ == "__main__":
    unittest.main()
