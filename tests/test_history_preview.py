"""A complete project fixture must never take the unclaimed legacy run path."""
import json
import tempfile
import unittest
from pathlib import Path

from wpt_data_pool import DataPool
from wpt_pool_preview import PreviewError, apply_legacy_fixture, preview_legacy_fixture


class HistoryPreviewTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = root / "fixtures" / "copy.json"
        self.source.parent.mkdir()
        self.pool = root / "pool"
        self.opts = dict(fixture_dir=self.source.parent, project_id="P2",
                         project_name="same", runs_files=["copy.json"], pool_dir=self.pool)
        self.doc = {"projectId": "P2", "input": {"turnIns": 0}, "name": "same", "runs": [
            {"id": "locked", "locked": True, "results": {"fem": {"L": 0}}},
            {"id": "claimed", "projectId": "P1", "results": {"fem": {"L": 1}}},
            {"id": "mixed", "results": {"fem": {"L": 0, "projectId": "P1"}, "fem3d": {"L": 2}}},
            {"id": "alias", "results": {"fem": {"L": 1}, "fem2d": {"L": 2}}},
        ]}

    def write(self):
        self.source.write_text(json.dumps(self.doc), encoding="utf-8")
        return self.source.read_bytes()

    def test_copy_only_reported_not_applied(self):
        before = self.write()
        result = preview_legacy_fixture(**self.opts)
        self.assertEqual(result["stats"]["converted"], 0)
        self.assertEqual(result["stats"]["bySkipReason"], {
            "project-id-missing": 3, "project-id-mismatch": 2})
        with self.assertRaises(PreviewError):
            apply_legacy_fixture(**self.opts, apply=True)
        self.assertFalse(self.pool.exists())
        self.assertEqual(self.source.read_bytes(), before)

    def test_mixed_results_only_explicit_owned_evidence_is_applied(self):
        self.doc["runs"][2]["results"]["fem3d"].update(projectId="P2", L=0)
        self.doc["runs"].append({"id": "new", "locked": True, "projectId": "P2",
                                 "input": {"N": 10}, "results": {"fem": {"L": 0}}})
        before = self.write()
        result = preview_legacy_fixture(**self.opts)
        self.assertEqual(result["stats"]["dryRunAdded"], 2)
        self.assertEqual(result["stats"]["locked"], 1)
        self.assertEqual(result["stats"]["unownedRecords"], 0)
        self.assertEqual(result["stats"]["trainingEligible"], 0)
        self.assertFalse(self.pool.exists())
        for added in (2, 0):
            applied = apply_legacy_fixture(**self.opts, apply=True)
            self.assertEqual(applied["importReport"]["added"], added)
            self.assertEqual(applied["preview"]["convertedPayload"], result["convertedPayload"])
        records = DataPool(pool_dir=self.pool, current_project_id="P2").all()
        self.assertEqual(sorted((r["runId"],r["result"]["L"]) for r in records),
                         [("mixed",0), ("new",0)])
        self.assertEqual(self.source.read_bytes(), before)

    def test_invalid_identity_and_mixed_documents_do_not_downgrade(self):
        for value in (None, 0, "P1", " "):
            self.doc["projectId"] = value
            self.write()
            with self.subTest(value=value), self.assertRaises(PreviewError):
                preview_legacy_fixture(**self.opts)
        self.doc["projectId"] = "P2"
        self.write()
        for fields in ({"runs_files":["copy.json","copy.json"]},
                       {"runs_files":[],"validation_files":["copy.json"]},
                       {"validation_files":["copy.json"]}):
            with self.subTest(fields=fields), self.assertRaises(PreviewError):
                preview_legacy_fixture(**{**self.opts, **fields})
        self.assertFalse(self.pool.exists())
