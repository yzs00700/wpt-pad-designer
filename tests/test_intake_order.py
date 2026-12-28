# -*- coding: utf-8 -*-
"""Synthetic out-of-order intake tests for one project/run across three sources.

Only a temporary ``DataPool`` directory and caller-owned synthetic inputs are
used.  No user project, real dataset, service, network, solver or Git is read.
"""
from __future__ import annotations

import copy
import sys
import tempfile
import unittest
from pathlib import Path

sys.dont_write_bytecode = True
POOL_DIR = Path(__file__).resolve().parents[1]
if str(POOL_DIR) not in sys.path:
    sys.path.insert(0, str(POOL_DIR))

from wpt_data_pool import DataPool  # noqa: E402
from wpt_pool_intake import INTAKE_SOURCES, complete_run, submit_run  # noqa: E402

PROJECT_ID = "proj-order-synthetic"
PROJECT_NAME = "shared-display-name"
RUN_ID = "run-shared-across-sources"


class IntakeOrderTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="wpt_intake_order_")
        self.data_dir = Path(self._tmp.name) / "data"

    def tearDown(self):
        self._tmp.cleanup()

    def _fixtures(self):
        return {
            "fem2d": {
                "input": {
                    "freqHz": 85000,
                    "turnIns": 0,
                    "gapMm": 25.0,
                    "rx": {"enabled": False, "turns": 0},
                },
                "analytic": {"L": 60e-6, "M": 0, "k": 0.0, "Rac": 0},
                "formula_version": "fem2d-v1",
                "result": {
                    "ok": True,
                    "L": 60e-6,
                    "M": 0,
                    "k": 0.0,
                    "Rac": 0,
                    "converged": True,
                },
            },
            "fem3d": {
                "input": {
                    "freqHz": 85000,
                    "turnIns": 0,
                    "gapMm": 20.0,
                    "N": 0,
                    "OD": 0.0,
                    "layers": 0,
                },
                "analytic": {"L": 0, "M": 0, "k": 0, "flux": 0.0},
                "formula_version": "fem3d-v1",
                "result": {
                    "ok": True,
                    "L": 0,
                    "M": 0,
                    "k": 0,
                    "turns": 0,
                    "converged": True,
                },
            },
            "thermal": {
                "input": {
                    "ambientC": 0,
                    "lossW": 0.0,
                    "turnIns": 0,
                    "rxTurns": 0,
                    "cooling": False,
                },
                "analytic": {"riseC": 0, "lossW": 0.0, "maxC": 0},
                "formula_version": "thermal-v1",
                "result": {
                    "ok": True,
                    "riseC": 0,
                    "lossW": 0.0,
                    "maxC": 0,
                    "converged": True,
                },
            },
        }

    def _assert_explicit_zero(self, value):
        self.assertIn(type(value), (int, float))
        self.assertEqual(value, 0)

    def test_same_run_three_sources_submit_reopen_reverse_complete_lock_and_repeat(self):
        self.assertEqual(INTAKE_SOURCES, ("fem2d", "fem3d", "thermal"))
        fixtures = self._fixtures()
        expected = copy.deepcopy(fixtures)
        pool = DataPool(self.data_dir, current_project_id=PROJECT_ID)

        # Submit all three sources before completing any of them.
        submissions = {}
        for source in ("fem2d", "fem3d", "thermal"):
            case = fixtures[source]
            submission = submit_run(
                pool,
                project_id=PROJECT_ID,
                project_name=PROJECT_NAME,
                run_id=RUN_ID,
                source=source,
                input=case["input"],
                analytic=case["analytic"],
                formula_version=case["formula_version"],
            )
            submissions[source] = submission
            self.assertEqual(submission.state, "pending")
            self.assertFalse(submission.replayed)
            self.assertEqual(submission.project_id, PROJECT_ID)
            self.assertEqual(submission.run_id, RUN_ID)
            self.assertEqual(submission.source["id"], source)
            self.assertEqual(submission.input, expected[source]["input"])
            self.assertEqual(submission.analytic, expected[source]["analytic"])
            self.assertEqual(submission.formula_version, expected[source]["formula_version"])
            self.assertEqual(submission.training_use, "none")
            self.assertIs(submission.training_eligible, False)

            # Mutating caller-owned inputs after submit must not change the frozen snapshot.
            case["input"]["turnIns"] = 999
            case["input"]["poison"] = "caller-mutation"
            if "rx" in case["input"]:
                case["input"]["rx"]["turns"] = 99
                case["input"]["rx"]["enabled"] = True
            case["analytic"]["poison"] = "caller-mutation"

        self.assertEqual(len({s.submission_id for s in submissions.values()}), 3)
        self.assertEqual(pool.all(project_id=PROJECT_ID), [])

        # Simulate reopening the pool without a current project and complete in reverse order.
        reopened = DataPool(self.data_dir)
        self.assertEqual(reopened.all(project_id=PROJECT_ID), [])
        records = {}
        completion_order = []
        for source in reversed(("fem2d", "fem3d", "thermal")):
            submission = submissions[source]
            record = complete_run(
                reopened,
                submission.submission_id,
                {"status": "done"},
                copy.deepcopy(expected[source]["result"]),
            )
            records[source] = record
            completion_order.append(record["sourceKey"])
            rows = reopened.all(project_id=PROJECT_ID)
            self.assertEqual(len(rows), len(records))
            self.assertEqual([r["sourceKey"] for r in rows], list(completion_order))

            self.assertEqual(record["projectId"], PROJECT_ID)
            self.assertEqual(record["runId"], RUN_ID)
            self.assertEqual(record["sourceKey"], source)
            self.assertEqual(record["source"], {"id": source, "type": source})
            self.assertEqual(record["submissionId"], submission.submission_id)
            self.assertEqual(record["input"], expected[source]["input"])
            self.assertEqual(record["analytic"], expected[source]["analytic"])
            self.assertEqual(record["formulaVersion"], expected[source]["formula_version"])
            self.assertEqual(record["result"], expected[source]["result"])
            self.assertFalse(record["locked"])
            self.assertEqual(record["status"], "draft")
            self.assertEqual(record["trainingUse"], "none")
            self.assertIs(record["trainingEligible"], False)

        self.assertEqual(completion_order, ["thermal", "fem3d", "fem2d"])
        self.assertEqual([r["sourceKey"] for r in reopened.all(project_id=PROJECT_ID)], completion_order)

        # Three records coexist for the same project/run: one per source with distinct IDs.
        rows = reopened.all(project_id=PROJECT_ID)
        self.assertEqual(len(rows), 3)
        self.assertEqual({r["runId"] for r in rows}, {RUN_ID})
        self.assertEqual({r["sourceKey"] for r in rows}, set(INTAKE_SOURCES))
        self.assertEqual(len({r["sampleId"] for r in rows}), 3)
        self.assertEqual(len({r["submissionId"] for r in rows}), 3)

        # Explicit zeros in both inputs and analytic/result payloads are preserved per source.
        self._assert_explicit_zero(records["fem2d"]["input"]["turnIns"])
        self._assert_explicit_zero(records["fem2d"]["input"]["rx"]["turns"])
        self.assertIs(records["fem2d"]["input"]["rx"]["enabled"], False)
        self._assert_explicit_zero(records["fem2d"]["analytic"]["M"])
        self._assert_explicit_zero(records["fem2d"]["result"]["Rac"])
        self._assert_explicit_zero(records["fem3d"]["input"]["turnIns"])
        self._assert_explicit_zero(records["fem3d"]["input"]["N"])
        self._assert_explicit_zero(records["fem3d"]["input"]["OD"])
        self._assert_explicit_zero(records["fem3d"]["analytic"]["flux"])
        self._assert_explicit_zero(records["fem3d"]["result"]["L"])
        self._assert_explicit_zero(records["fem3d"]["result"]["M"])
        self._assert_explicit_zero(records["thermal"]["input"]["ambientC"])
        self._assert_explicit_zero(records["thermal"]["input"]["lossW"])
        self._assert_explicit_zero(records["thermal"]["input"]["turnIns"])
        self._assert_explicit_zero(records["thermal"]["input"]["rxTurns"])
        self._assert_explicit_zero(records["thermal"]["analytic"]["riseC"])
        self._assert_explicit_zero(records["thermal"]["result"]["maxC"])

        # Locking one source must not change either sibling record.
        before_lock = {r["sourceKey"]: copy.deepcopy(r) for r in reopened.all(project_id=PROJECT_ID)}
        locked_source = "fem3d"
        locked = reopened.lock(before_lock[locked_source]["sampleId"], project_id=PROJECT_ID)
        self.assertIs(locked["locked"], True)
        self.assertEqual(locked["status"], "final")
        self.assertTrue(locked["lockedAt"])
        self.assertEqual(locked["revision"], before_lock[locked_source]["revision"] + 1)
        for field in (
            "sampleId", "submissionId", "projectId", "runId", "source", "sourceKey",
            "input", "inputOrigin", "inputRebuilt", "rebuiltFields", "analytic",
            "formulaVersion", "result", "quality", "trainingUse", "trainingEligible",
            "tags", "createdAt", "submittedAt",
        ):
            self.assertEqual(locked[field], before_lock[locked_source][field], field)

        after_lock = {r["sourceKey"]: r for r in reopened.all(project_id=PROJECT_ID)}
        self.assertEqual(len(after_lock), 3)
        self.assertEqual(after_lock[locked_source], locked)
        for sibling in ("fem2d", "thermal"):
            self.assertEqual(after_lock[sibling], before_lock[sibling])
            self.assertFalse(after_lock[sibling]["locked"])
            self.assertEqual(after_lock[sibling]["status"], "draft")
            self.assertEqual(after_lock[sibling]["trainingUse"], "none")
            self.assertIs(after_lock[sibling]["trainingEligible"], False)

        # Repeating every completion callback is idempotent and adds no rows or revisions.
        before_repeat = {r["sourceKey"]: copy.deepcopy(r) for r in reopened.all(project_id=PROJECT_ID)}
        for source in ("fem2d", "fem3d", "thermal"):
            repeated = complete_run(
                reopened,
                submissions[source].submission_id,
                {"status": "done"},
                copy.deepcopy(expected[source]["result"]),
            )
            self.assertEqual(repeated, before_repeat[source])
            self.assertEqual(len(reopened.all(project_id=PROJECT_ID)), 3)

        final_rows = reopened.all(project_id=PROJECT_ID)
        self.assertEqual(len(final_rows), 3)
        self.assertEqual([r["sourceKey"] for r in final_rows], completion_order)
        final_by_source = {r["sourceKey"]: r for r in final_rows}
        for source in INTAKE_SOURCES:
            self.assertEqual(final_by_source[source], before_repeat[source])
            self.assertEqual(final_by_source[source]["trainingUse"], "none")
            self.assertIs(final_by_source[source]["trainingEligible"], False)
            self.assertEqual(final_by_source[source]["input"], expected[source]["input"])
            self.assertEqual(final_by_source[source]["analytic"], expected[source]["analytic"])
            self.assertEqual(final_by_source[source]["formulaVersion"], expected[source]["formula_version"])
            self.assertEqual(final_by_source[source]["result"], expected[source]["result"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
