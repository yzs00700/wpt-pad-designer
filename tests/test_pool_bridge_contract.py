"""Exercise the actual bridge status serializer, without launching workers."""
import os
import tempfile
import unittest
from unittest.mock import patch

from wpt_data_pool import DataPool
from wpt_pool_intake import submit_run, IntakeRejected
from wpt_pool_jobs import JobBook, JobIdentityError, JobTerminalError


class PoolBridgeContract(unittest.TestCase):
    def test_concurrent_sources_and_project_switch(self):
        root = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, WPT_DATA_DIR=root))
        import wpt_bridge
        with patch.object(wpt_bridge, "JOBS", {}):
            pool = DataPool(pool_dir=root, current_project_id="destination")
            book = JobBook(pool)
            ids = {"fem3d": "j3d_case_1", "thermal": "j3t_case_2"}
            for source, jid in ids.items():
                submission = submit_run(
                    pool, project_id="origin", run_id="same", source=source,
                    input={"N": 10, "rx": {"N": 8, "turnIns": 0}},
                    analytic={"L": 0}, formula_version="fixture-v1",
                )
                book.bind(submission, job_id=jid)
                wpt_bridge.JOBS[jid] = {"id": jid, "status": "done", "result": {"ok": True}}
            thermal = wpt_bridge.JOBS[ids["thermal"]]
            thermal.update(kind="thermal", cancelled=True, status="cancelled")
            cancel = wpt_bridge._job_status(ids["thermal"])
            success = wpt_bridge._job_status(ids["fem3d"])
            # Both results look successful. Only the status envelope names the job.
            with self.assertRaises(JobIdentityError):
                book.route(ids["fem3d"], cancel, cancel["result"])
            with self.assertRaises(JobIdentityError):
                book.route(ids["thermal"], success, success["result"])
            self.assertEqual(pool.all(include_all_projects=True), [])
            with self.assertRaises(IntakeRejected):
                book.route(ids["thermal"], cancel, cancel["result"])
            thermal.update(status="done", cancelled=False)
            with self.assertRaises(JobTerminalError):
                book.route(ids["thermal"], wpt_bridge._job_status(ids["thermal"]), thermal["result"])
            saved = book.route(ids["fem3d"], success, success["result"])
            self.assertEqual(saved["input"]["rx"], {"N": 8, "turnIns": 0})
            self.assertEqual(saved["sourceKey"], "fem3d")
            self.assertEqual(saved["trainingUse"], "none")
            self.assertEqual(pool.all(), [])
            self.assertEqual(DataPool(pool_dir=root).all(project_id="origin"), [saved])
