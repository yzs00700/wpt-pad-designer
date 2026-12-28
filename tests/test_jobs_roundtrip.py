# -*- coding: utf-8 -*-
"""JobBook -> DataPool 锁定 -> 快照导出 -> 独立临时池恢复 -> 重开比对 贯通回归。

所有数据都是合成夹具，位于 ``tests/.tmp_jobs_roundtrip`` 下的临时
目录；不读用户工程，不联网，不启服务或求解，不用 Git。
"""
from __future__ import annotations

import copy
import os
import tempfile
import unittest
from pathlib import Path

from wpt_data_pool import DataPool
from wpt_pool_intake import IntakeRejected
from wpt_pool_jobs import JobBook, JobTerminalError


TEST_DIR = Path(__file__).resolve().parent
TMP_ROOT = TEST_DIR / ".tmp_jobs_roundtrip"

INPUT_2D = {
    "freqHz": 85000,
    "turnIns": 0,
    "gapMm": 20.0,
    "rx": {"enabled": False, "turns": 0},
}
ANALYTIC_2D = {"L": 59e-6, "M": None, "k": None, "Rac": 0}
RESULT_2D = {"ok": True, "L": 60e-6, "M": None, "k": None, "Rac": 0, "converged": True}

INPUT_3D = {"freqHz": 85000, "turnIns": 0, "gapMm": 20.0, "mode": "3d"}
ANALYTIC_3D = {"L": 61e-6, "M": None, "k": None, "Rac": 0.8}
RESULT_3D = {"ok": True, "L": 61e-6, "M": None, "k": None, "Rac": 0.8, "converged": True}

ZERO_INPUT = {"freqHz": 85000, "turnIns": 0, "gapMm": 0.0, "nested": {"offset": 0}}
ZERO_ANALYTIC = {"L": 0, "M": 0, "k": 0, "Rac": 0, "convergence": False}
ZERO_RESULT = {"ok": True, "L": 0.0, "M": 0, "k": 0, "Rac": 0, "converged": True}


class JobsRoundtripTests(unittest.TestCase):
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
        self.book = JobBook(self.pool)

    def tearDown(self):
        for key, value in self._old_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self._tmp.cleanup()

    def submit(self, *, project_id="proj-alpha", project_name="工程甲",
               case_id="case-1", run_id="run-1", source="fem2d",
               input_value=None, analytic=None, formula_version="fem2d-v1"):
        return self.book.submit(
            project_id=project_id,
            project_name=project_name,
            case_id=case_id,
            run_id=run_id,
            source=source,
            input=copy.deepcopy(INPUT_2D if input_value is None else input_value),
            analytic=copy.deepcopy(ANALYTIC_2D if analytic is None else analytic),
            formula_version=formula_version,
        )

    def complete(self, binding, result=None):
        return self.book.route(
            binding.job_id,
            {"status": "done"},
            copy.deepcopy(RESULT_2D if result is None else result),
        )

    def test_01_jobbook_route_lock_snapshot_export_restore_and_reopen(self):
        # 工程甲 / 工程乙 同一 runId、同一来源，值不同：必须按工程隔离。
        alpha = self.complete(
            self.submit(project_id="proj-alpha", project_name="工程甲", run_id="run-same")
        )
        beta = self.complete(
            self.submit(
                project_id="proj-beta",
                project_name="工程乙",
                run_id="run-same",
                analytic={"L": 70e-6, "M": 12e-6, "k": 0.4, "Rac": 0.8},
            ),
            {"ok": True, "L": 70e-6, "M": 12e-6, "k": 0.4, "Rac": 0.8, "converged": True},
        )
        # 显式零（输入/解析/结果都含 0 与 False）。
        zero = self.complete(
            self.submit(
                project_id="proj-alpha",
                run_id="run-zero",
                input_value=ZERO_INPUT,
                analytic=ZERO_ANALYTIC,
            ),
            ZERO_RESULT,
        )
        # 3D 独立来源，同样缺 M/k。
        three = self.complete(
            self.submit(
                project_id="proj-alpha",
                run_id="run-3d",
                source="fem3d",
                input_value=INPUT_3D,
                analytic=ANALYTIC_3D,
                formula_version="fem3d-v1",
            ),
            RESULT_3D,
        )
        self.assertEqual(alpha["result"]["L"], 60e-6)
        self.assertIsNone(alpha["result"]["M"])
        self.assertIsNone(alpha["result"]["k"])
        self.assertEqual(alpha["analytic"]["L"], 59e-6)  # 冻结的解析值，不是结果值
        self.assertEqual(beta["result"]["L"], 70e-6)
        self.assertEqual(zero["result"]["L"], 0.0)
        self.assertEqual(three["sourceKey"], "fem3d")

        # 锁定工程甲的 run-same，再取快照/导出。
        locked = self.pool.lock(alpha["sampleId"], project_id="proj-alpha")
        self.assertTrue(locked["locked"])
        self.assertEqual(locked["status"], "final")
        locked_at = locked["lockedAt"]

        source_records = self.pool.all(include_all_projects=True)
        self.assertEqual(len(source_records), 4)
        snapshot = self.pool.snapshot(include_all_projects=True)
        self.assertEqual(snapshot["summary"], {"projectCount": 2, "recordCount": 4})
        export_payload = self.pool.export(include_all_projects=True)
        self.assertEqual(export_payload["summary"], {"projectCount": 2, "recordCount": 4})

        # 独立临时池：由 export 恢复。
        restored_dir = self.tmp / "restored-pool"
        restored = DataPool(restored_dir, current_project_id="proj-alpha")
        report = restored.import_data(export_payload)
        self.assertTrue(report["ok"])
        self.assertEqual(report["added"], 4)
        self.assertEqual(report["updated"], 0)
        self.assertEqual(report["unchanged"], 0)
        self.assertEqual(restored.all(include_all_projects=True), source_records)

        # 独立临时池：由 snapshot 恢复，同样逐字段一致。
        snap_target = DataPool(self.tmp / "snap-pool", current_project_id="proj-alpha")
        snap_report = snap_target.import_data(snapshot)
        self.assertEqual(snap_report["added"], 4)
        self.assertEqual(snap_target.all(include_all_projects=True), source_records)

        # 重开（新 DataPool 实例读同一目录）比对。
        reopened = DataPool(restored_dir, current_project_id="proj-alpha")
        self.assertEqual(reopened.all(include_all_projects=True), source_records)
        reopened_snapshot = reopened.snapshot(include_all_projects=True)
        self.assertEqual(
            [p["records"] for p in reopened_snapshot["projects"]],
            [p["records"] for p in snapshot["projects"]],
        )

        by_identity = {
            (r["projectId"], r["runId"], r["sourceKey"]): r
            for r in restored.all(include_all_projects=True)
        }
        alpha_r = by_identity[("proj-alpha", "run-same", "fem2d")]
        beta_r = by_identity[("proj-beta", "run-same", "fem2d")]
        zero_r = by_identity[("proj-alpha", "run-zero", "fem2d")]
        three_r = by_identity[("proj-alpha", "run-3d", "fem3d")]

        # 同 run 不同工程：值各自保留，sampleId 不同。
        self.assertEqual(alpha_r["result"]["L"], 60e-6)
        self.assertEqual(beta_r["result"]["L"], 70e-6)
        self.assertNotEqual(alpha_r["sampleId"], beta_r["sampleId"])
        self.assertEqual(alpha_r["projectName"], "工程甲")
        self.assertEqual(beta_r["projectName"], "工程乙")

        # 显式零不丢：0.0/0/False 类型与值都保留。
        self.assertEqual(zero_r["result"], ZERO_RESULT)
        self.assertEqual(zero_r["input"], ZERO_INPUT)
        self.assertEqual(zero_r["analytic"], ZERO_ANALYTIC)
        self.assertIs(type(zero_r["result"]["L"]), float)
        self.assertEqual(zero_r["result"]["L"], 0.0)
        self.assertEqual(zero_r["result"]["M"], 0)
        self.assertEqual(zero_r["input"]["turnIns"], 0)
        self.assertIs(zero_r["analytic"]["convergence"], False)

        # 冻结的输入与解析版本：解析值 59e-6 与结果 60e-6 互不覆盖。
        self.assertEqual(alpha_r["formulaVersion"], "fem2d-v1")
        self.assertEqual(alpha_r["analytic"], ANALYTIC_2D)
        self.assertEqual(alpha_r["input"], INPUT_2D)
        self.assertEqual(alpha_r["inputOrigin"], "submitted")
        self.assertIs(alpha_r["inputRebuilt"], False)
        self.assertEqual(alpha_r["rebuiltFields"], [])
        self.assertEqual(three_r["formulaVersion"], "fem3d-v1")
        self.assertEqual(three_r["input"], INPUT_3D)

        # 单侧缺 M/k：L 有证据，M/k 为空。
        self.assertIsNone(alpha_r["result"]["M"])
        self.assertIsNone(alpha_r["result"]["k"])
        evidence = restored.evidence(alpha_r["sampleId"], project_id="proj-alpha")
        self.assertTrue(evidence["L"])
        self.assertEqual(evidence["M"], [])
        self.assertEqual(evidence["k"], [])

        # 锁定状态与不训练保持。
        self.assertTrue(alpha_r["locked"])
        self.assertEqual(alpha_r["status"], "final")
        self.assertEqual(alpha_r["lockedAt"], locked_at)
        self.assertFalse(beta_r["locked"])
        self.assertEqual(beta_r["status"], "draft")
        for record in restored.all(include_all_projects=True):
            self.assertEqual(record["trainingUse"], "none")
            self.assertIs(record["trainingEligible"], False)
        stats = restored.stats(include_all_projects=True)
        self.assertEqual(stats["total"], 4)
        self.assertEqual(stats["locked"], 1)
        self.assertEqual(stats["draft"], 3)
        self.assertEqual(stats["trainingEligible"], 0)
        self.assertEqual(stats["byTrainingUse"], {"none": 4})
        self.assertEqual(stats["lOnlyMissingMK"], 2)

        # 锁定在恢复池中仍是锁：不同内容导入被 skippedLocked，原值不动。
        tampered = copy.deepcopy(export_payload)
        for project in tampered["projects"]:
            for record in project["records"]:
                if record["sampleId"] == alpha["sampleId"]:
                    record["result"]["L"] = 999e-6
        tamper_report = restored.import_data(tampered)
        self.assertEqual(tamper_report["skippedLocked"], 1)
        self.assertEqual(
            restored.get(alpha["sampleId"], project_id="proj-alpha")["result"]["L"], 60e-6
        )
        # 恢复池里仍可解锁，解锁后为草稿。
        unlocked = restored.unlock(alpha["sampleId"], project_id="proj-alpha")
        self.assertFalse(unlocked["locked"])
        self.assertEqual(unlocked["status"], "draft")


    def test_02_cancelled_job_never_produces_a_completed_record_after_roundtrip(self):
        # 正常完成 1 条，另 1 条作业被取消（无结果体），再导出/恢复。
        ok_binding = self.submit(project_id="proj-alpha", run_id="run-ok")
        ok_record = self.complete(ok_binding)

        cancel_binding = self.submit(project_id="proj-alpha", run_id="run-cancelled")
        with self.assertRaises(IntakeRejected):
            self.book.route(
                cancel_binding.job_id, {"status": "cancelled", "cancelled": True}, None
            )
        self.assertEqual(self.book.state(cancel_binding.job_id), "cancelled")
        # 取消后迟到的成功被终态拒绝，且不产生完成记录。
        with self.assertRaises(JobTerminalError):
            self.complete(cancel_binding)
        self.assertEqual(self.book.state(cancel_binding.job_id), "cancelled")

        records = self.pool.all(include_all_projects=True)
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["sampleId"], ok_record["sampleId"])
        self.assertNotIn("run-cancelled", [r["runId"] for r in records])

        # 快照/导出都不含被取消作业的完成记录。
        snapshot = self.pool.snapshot(include_all_projects=True)
        export_payload = self.pool.export(include_all_projects=True)
        self.assertEqual(snapshot["summary"]["recordCount"], 1)
        self.assertEqual(export_payload["summary"]["recordCount"], 1)

        restored = DataPool(self.tmp / "cancelled-restore", current_project_id="proj-alpha")
        report = restored.import_data(export_payload)
        self.assertEqual(report["added"], 1)
        restored_records = restored.all(include_all_projects=True)
        self.assertEqual(len(restored_records), 1)
        self.assertEqual(restored_records[0]["runId"], "run-ok")
        self.assertEqual(restored_records[0]["result"]["L"], 60e-6)
        self.assertNotIn("run-cancelled", [r["runId"] for r in restored_records])


if __name__ == "__main__":
    unittest.main()
