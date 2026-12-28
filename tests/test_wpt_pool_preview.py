from __future__ import annotations

import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from wpt_data_pool import DataPool
from wpt_pool_preview import (
    PreviewError,
    apply_legacy_fixture,
    preview_legacy_fixture,
)


def _write_json(path: Path, data: object) -> bytes:
    raw = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return raw


def _fixture_document(project_id: str) -> dict:
    """Synthetic fixtures only: no user projects, PC95 data or real devices."""

    runs = {
        "projectId": project_id,
        "runs": [
            {
                "id": "shared-run-id",
                "projectId": project_id,
                "ts": "2026-12-01T00:00:00Z",
                "locked": True,
                "input": {"OD": 100, "turnIns": 0, "N": 10},
                "source": {"type": "solver", "engine": "synthetic-fem"},
                "results": {
                    "fem2d": {
                        "ok": True,
                        "params": {"OD": 100, "turnIns": 0, "N": 10},
                        "L": 12.5,
                        "M": None,
                        "k": None,
                        "Rac": 0,
                        "converged": True,
                    },
                    "fem3d": {
                        "ok": True,
                        "params": {"OD": 101, "turnIns": 0.2, "N": 10},
                        "L": 13.5,
                        "M": 4.2,
                        "k": 0.42,
                        "Rac": 0.3,
                        "converged": True,
                    },
                },
            },
            {
                "id": "rebuilt-from-params",
                "projectId": project_id,
                "ts": "2026-12-01T01:00:00Z",
                "results": {
                    "fem2d": {
                        "ok": True,
                        "params": {"OD": 90, "turnIns": 0},
                        "L": 11.0,
                    }
                },
            },
            {
                "id": "missing-params",
                "projectId": project_id,
                "results": {"fem3d": {"ok": True, "L": 10.0}},
            },
            {
                "id": "failed-run",
                "projectId": project_id,
                "results": {"fem3d": {"ok": False, "params": {"OD": 80}, "L": 9.0}},
            },
            {
                "id": "foreign-project-run",
                "projectId": "other-project",
                "results": {"fem2d": {"ok": True, "L": 8.0}},
            },
            {
                "id": "duplicate-run",
                "projectId": project_id,
                "results": {"fem2d": {"ok": True, "params": {"OD": 70}, "L": 7.0}},
            },
            {
                "id": "duplicate-run",
                "projectId": project_id,
                "results": {"fem2d": {"ok": True, "params": {"OD": 70}, "L": 7.0}},
            },
            {
                "id": "conflict-run",
                "projectId": project_id,
                "results": {"fem2d": {"ok": True, "params": {"OD": 60}, "L": 6.0}},
            },
            {
                "id": "conflict-run",
                "projectId": project_id,
                "results": {"fem2d": {"ok": True, "params": {"OD": 60}, "L": 6.5}},
            },
        ],
    }
    measured = {
        "projectId": project_id,
        "source": "measured LCR bench (synthetic)",
        "id": "bench-shared-id",
        "input": {"OD": 110, "turnIns": 0},
        "L": 15.0,
        "M": None,
        "k": None,
        "ok": True,
    }
    simulation = {
        "projectId": project_id,
        "source": "simulation",
        "id": "sim-shared-id",
        "params": {"OD": 120, "turnIns": 0.3},
        "L": 16.0,
        "ok": True,
    }
    return {"runs": runs, "measured": measured, "simulation": simulation}


def _without_conflicts(document: dict) -> dict:
    cleaned = copy.deepcopy(document)
    cleaned["runs"]["runs"] = [
        run for run in cleaned["runs"]["runs"] if run.get("id") != "conflict-run"
    ]
    return cleaned


class MigrationPreviewTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="wpt-preview-test-")
        self.root = Path(self._tmp.name)
        self.fixtures = self.root / "fixtures"
        self.fixtures.mkdir()
        self.pool_dir = self.root / "isolated-pool"
        self.project_id = "synthetic-project-a"
        docs = _fixture_document(self.project_id)
        self.runs_raw = _write_json(self.fixtures / "runs.json", docs["runs"])
        self.runs_clean_raw = _write_json(
            self.fixtures / "runs_clean.json", _without_conflicts(docs)["runs"]
        )
        self.measured_raw = _write_json(self.fixtures / "validation_measured.json", docs["measured"])
        self.sim_raw = _write_json(self.fixtures / "validation_simulation.json", docs["simulation"])

    def tearDown(self):
        self._tmp.cleanup()

    def preview(self, **kwargs):
        params = {
            "fixture_dir": self.fixtures,
            "project_id": self.project_id,
            "project_name": "Synthetic project A",
            "runs_files": ["runs.json"],
            "validation_files": ["validation_measured.json", "validation_simulation.json"],
        }
        params.update(kwargs)
        return preview_legacy_fixture(**params)

    def apply(self, **kwargs):
        params = {
            "fixture_dir": self.fixtures,
            "project_id": self.project_id,
            "project_name": "Synthetic project A",
            "runs_files": ["runs_clean.json"],
            "validation_files": ["validation_measured.json", "validation_simulation.json"],
            "pool_dir": self.pool_dir,
            "apply": True,
        }
        params.update(kwargs)
        return apply_legacy_fixture(**params)

    def test_preview_is_default_read_only_and_records_source_manifest(self):
        result = self.preview()
        self.assertEqual(result["schemaVersion"], 1)
        self.assertEqual(result["kind"], "wpt-data-pool-legacy-migration-preview")
        self.assertFalse(self.pool_dir.exists())
        self.assertFalse(result["dryRun"]["poolPersisted"])
        self.assertTrue(result["dryRun"]["performed"])
        self.assertEqual(
            [entry["role"] for entry in result["sourceManifest"]],
            ["runs", "validation", "validation"],
        )
        self.assertEqual(result["sourceManifest"][0]["itemCount"], 9)
        self.assertEqual(result["sourceManifest"][0]["sha256"], hashlib.sha256(self.runs_raw).hexdigest())
        self.assertEqual((self.fixtures / "runs.json").read_bytes(), self.runs_raw)
        self.assertEqual((self.fixtures / "validation_measured.json").read_bytes(), self.measured_raw)
        self.assertEqual((self.fixtures / "validation_simulation.json").read_bytes(), self.sim_raw)
        self.assertEqual(result["dryRun"]["report"]["added"], result["stats"]["converted"])

    def test_2d_3d_full_fields_explicit_zero_and_missing_mk_are_preserved(self):
        result = self.preview()
        records = result["convertedPayload"]["projects"][0]["records"]
        by_identity = {
            (record["source"]["id"], record["runId"]): record for record in records
        }
        fem2d = by_identity[("legacy-run:fem2d", "shared-run-id")]
        fem3d = by_identity[("legacy-run:fem3d", "shared-run-id")]
        self.assertEqual(fem2d["result"]["L"], 12.5)
        self.assertIsNone(fem2d["result"]["M"])
        self.assertIsNone(fem2d["result"]["k"])
        self.assertEqual(fem2d["result"]["Rac"], 0)
        self.assertEqual(fem2d["input"], {"OD": 100, "turnIns": 0, "N": 10})
        self.assertFalse(fem2d["inputRebuilt"])
        self.assertTrue(fem2d["locked"])
        self.assertEqual(fem3d["result"]["L"], 13.5)
        self.assertEqual(fem3d["result"]["M"], 4.2)
        self.assertEqual(fem3d["result"]["k"], 0.42)
        self.assertEqual(fem3d["result"]["Rac"], 0.3)
        self.assertEqual(fem3d["input"], {"OD": 100, "turnIns": 0, "N": 10})
        self.assertEqual(fem3d["result"]["params"], {"OD": 101, "turnIns": 0.2, "N": 10})
        self.assertFalse(fem3d["inputRebuilt"])
        self.assertTrue(fem3d["locked"])
        self.assertIsNone(fem2d["formulaVersion"])
        self.assertIsNone(fem2d["analytic"])

    def test_rebuild_uses_only_own_params_and_missing_stays_null(self):
        result = self.preview()
        records = result["convertedPayload"]["projects"][0]["records"]
        by_run = {
            (record["source"]["id"], record["runId"]): record for record in records
        }
        rebuilt = by_run[("legacy-run:fem2d", "rebuilt-from-params")]
        self.assertEqual(rebuilt["input"], {"OD": 90, "turnIns": 0})
        self.assertTrue(rebuilt["inputRebuilt"])
        self.assertEqual(rebuilt["inputOrigin"], "legacy-result-params")
        self.assertEqual(rebuilt["rebuiltFields"], ["OD", "turnIns"])
        self.assertIn("review-required", rebuilt["tags"])
        missing = by_run[("legacy-run:fem3d", "missing-params")]
        self.assertIsNone(missing["input"])
        self.assertTrue(missing["inputRebuilt"])
        self.assertEqual(missing["inputOrigin"], "missing")
        self.assertEqual(missing["rebuiltFields"], [])
        self.assertIn("review-required", missing["tags"])
        self.assertEqual(result["stats"]["rebuilt"], 5)
        self.assertEqual(result["stats"]["rebuiltWithoutInput"], 1)
        self.assertEqual(
            {(item["runId"], item["kind"]): item["inputPresent"] for item in result["rebuiltInputs"]},
            {
                ("duplicate-run", "fem2d"): True,
                ("rebuilt-from-params", "fem2d"): True,
                ("failed-run", "fem3d"): True,
                ("missing-params", "fem3d"): False,
                ("sim-shared-id", "validation"): True,
            },
        )

    def test_measured_is_always_validation_and_unknown_simulation_are_none(self):
        result = self.preview()
        records = result["convertedPayload"]["projects"][0]["records"]
        measured = [record for record in records if record["trainingUse"] == "validation"]
        self.assertEqual(len(measured), 1)
        self.assertEqual(measured[0]["source"]["id"], "measurement:validation")
        self.assertEqual(measured[0]["result"]["L"], 15.0)
        simulation = next(
            record for record in records if record["runId"] == "sim-shared-id"
        )
        self.assertEqual(simulation["trainingUse"], "none")
        self.assertNotIn("trainingEligible", simulation)
        classification = {
            (item["sourceKey"], item["runId"]): item for item in result["classification"]
        }
        self.assertFalse(classification[("legacy-validation-json:validation", "sim-shared-id")]["trainingEligible"])
        self.assertFalse(classification[("measurement:validation", "bench-shared-id")]["trainingEligible"])
        self.assertEqual(result["stats"]["measuredValidation"], 1)
        self.assertEqual(result["stats"]["trainingEligible"], 0)
        self.assertEqual(result["stats"]["byTrainingUse"], {"none": 7, "validation": 1})
        # Unknown/failed run stays in payload as non-training and is flagged for review.
        failed = next(record for record in records if record["runId"] == "failed-run")
        self.assertEqual(failed["trainingUse"], "none")
        self.assertIn("review-required", failed["tags"])
        self.assertEqual(
            {item["runId"]: item["state"] for item in result["conversionReport"]["converted"] if item["runId"] == "failed-run"},
            {"failed-run": "failed"},
        )

    def test_project_isolation_same_run_id_duplicates_conflicts_and_skips(self):
        result = self.preview()
        records = result["convertedPayload"]["projects"][0]["records"]
        identities = [(record["source"]["id"], record["runId"]) for record in records]
        self.assertEqual(len(identities), len(set(identities)))
        self.assertEqual(len(records), 8)
        self.assertEqual(result["stats"]["skipped"], 2)
        self.assertEqual(result["stats"]["conflicts"], 1)
        reasons = result["stats"]["bySkipReason"]
        self.assertEqual(reasons["duplicate-identical"], 1)
        self.assertEqual(reasons["project-id-mismatch"], 1)
        self.assertNotIn("identity-already-conflicted", reasons)
        self.assertEqual(result["conflicts"][0]["runId"], "conflict-run")
        self.assertNotIn("conflict-run", {record["runId"] for record in records})
        self.assertIn("duplicate-run", {record["runId"] for record in records})
        self.assertEqual(result["ownership"]["unownedCount"], 0)
        self.assertEqual(result["ownership"]["foreignCount"], 1)
        self.assertEqual(result["ownership"]["explicitCount"], 10)

    def test_explicit_pool_import_requires_opt_in_and_is_idempotent(self):
        with self.assertRaises(PreviewError):
            apply_legacy_fixture(
                fixture_dir=self.fixtures,
                project_id=self.project_id,
                project_name="Synthetic project A",
                runs_files=["runs.json"],
                validation_files=["validation_measured.json", "validation_simulation.json"],
                pool_dir=self.pool_dir,
            )
        self.assertFalse(self.pool_dir.exists())

        first = self.apply()
        self.assertTrue(first["applied"])
        self.assertEqual(first["importReport"]["added"], 8)
        self.assertTrue(Path(first["poolDir"]).is_dir())
        pool = DataPool(pool_dir=self.pool_dir, current_project_id=self.project_id)
        stored = pool.all(project_id=self.project_id)
        self.assertEqual(len(stored), 8)
        self.assertTrue(all(record["trainingEligible"] is False for record in stored))
        self.assertEqual(sum(1 for record in stored if record["trainingUse"] == "validation"), 1)
        self.assertEqual(
            sum(1 for record in stored if record["locked"]),
            2,
        )
        # Replay is idempotent and does not duplicate samples.
        second = self.apply()
        self.assertEqual(second["importReport"]["added"], 0)
        self.assertEqual(second["importReport"]["updated"], 0)
        self.assertEqual(second["importReport"]["unchanged"], 8)
        self.assertEqual(len(pool.all(project_id=self.project_id)), 8)

    def test_cross_project_isolation_same_run_id_and_unknown_project_not_guessed(self):
        # A separate synthetic fixture for another explicit project.
        other_docs = _fixture_document("synthetic-project-b")
        _write_json(self.fixtures / "runs_b.json", other_docs["runs"])
        _write_json(self.fixtures / "runs_b_clean.json", _without_conflicts(other_docs)["runs"])
        result_b = preview_legacy_fixture(
            fixture_dir=self.fixtures,
            project_id="synthetic-project-b",
            project_name="Synthetic project B",
            runs_files=["runs_b.json"],
        )
        self.assertEqual(result_b["stats"]["byProject"], {"synthetic-project-b": 6})
        self.assertEqual(len(result_b["convertedPayload"]["projects"]), 1)
        self.assertEqual(result_b["convertedPayload"]["projects"][0]["projectId"], "synthetic-project-b")
        self.assertEqual(result_b["ownership"]["foreignCount"], 1)
        self.assertEqual(result_b["ownership"]["explicitCount"], 8)
        # A project name alone never establishes ownership.
        self.assertNotIn("projectName", result_b["ownership"])
        self.assertEqual(result_b["ownership"]["checks"][0]["ownership"], "explicit")
        # Previewing project A against project B's runs must never reassign
        # project-B records to A; they are skipped as foreign/mismatched.
        wrong = self.preview(runs_files=["runs_b.json"], validation_files=[])
        self.assertEqual(wrong["stats"]["converted"], 0)
        self.assertEqual(wrong["stats"]["skipped"], 9)
        self.assertEqual(wrong["ownership"]["foreignCount"], 9)
        # Same run IDs in two explicit projects are isolated when both are
        # imported into one isolated pool.
        apply_legacy_fixture(
            fixture_dir=self.fixtures,
            project_id=self.project_id,
            project_name="Synthetic project A",
            runs_files=["runs_clean.json"],
            pool_dir=self.pool_dir,
            apply=True,
        )
        apply_legacy_fixture(
            fixture_dir=self.fixtures,
            project_id="synthetic-project-b",
            project_name="Synthetic project B",
            runs_files=["runs_b_clean.json"],
            pool_dir=self.pool_dir,
            apply=True,
        )
        pool = DataPool(pool_dir=self.pool_dir, current_project_id=self.project_id)
        self.assertEqual(len(pool.all(project_id=self.project_id)), 6)
        self.assertEqual(len(pool.all(project_id="synthetic-project-b")), 6)
        all_records = pool.all(include_all_projects=True)
        self.assertEqual(len(all_records), 12)
        self.assertEqual({record["projectId"] for record in all_records}, {self.project_id, "synthetic-project-b"})
        with tempfile.TemporaryDirectory() as other_root:
            # Two explicit projects can share the same runId in isolated pools.
            other_pool = Path(other_root) / "pool-b"
            apply_legacy_fixture(
                fixture_dir=self.fixtures,
                project_id="synthetic-project-b",
                project_name="Synthetic project B",
                runs_files=["runs_b_clean.json"],
                pool_dir=other_pool,
                apply=True,
            )
            self.assertEqual(len(DataPool(pool_dir=other_pool, current_project_id="synthetic-project-b").all()), 6)

    def test_unsafe_paths_and_implicit_import_are_rejected(self):
        outside = self.root / "outside.json"
        outside.write_text("{}", encoding="utf-8")
        with self.assertRaises(PreviewError):
            self.preview(runs_files=["../outside.json"])
        with self.assertRaises(PreviewError):
            self.preview(runs_files=[str(outside)])
        with self.assertRaises(PreviewError):
            self.preview(runs_files=["runs.txt"])
        with self.assertRaises(PreviewError):
            self.preview(runs_files=["missing.json"])
        with self.assertRaises(PreviewError):
            self.preview(fixture_dir=self.root / "missing")
        with self.assertRaises(PreviewError):
            self.preview(project_id="")
        with self.assertRaises(PreviewError):
            self.preview(project_name="")

    def test_invalid_json_and_nonstandard_numbers_are_rejected_without_writes(self):
        (self.fixtures / "broken.json").write_text("{not json", encoding="utf-8")
        (self.fixtures / "nan.json").write_text('{"runs": [{"id": "x", "L": NaN}]}', encoding="utf-8")
        with self.assertRaises(PreviewError):
            self.preview(runs_files=["broken.json"])
        with self.assertRaises(PreviewError):
            self.preview(runs_files=["nan.json"])
        self.assertFalse(self.pool_dir.exists())

    def test_preview_rejects_production_paths_and_never_creates_caller_pool(self):
        result = self.preview(pool_dir=self.pool_dir)
        self.assertFalse(self.pool_dir.exists())
        self.assertFalse(result["dryRun"]["poolPersisted"])

        fake_production = self.root / "fake-production-pool"
        with mock.patch(
            "wpt_pool_preview.resolve_pool_dir", return_value=fake_production
        ):
            with self.assertRaises(PreviewError):
                self.preview(pool_dir=fake_production)
            with self.assertRaises(PreviewError):
                self.apply(pool_dir=fake_production)
            with self.assertRaises(PreviewError):
                self.preview(pool_dir=fake_production.parent)
            with self.assertRaises(PreviewError):
                self.preview(fixture_dir=fake_production.parent)
        self.assertFalse(fake_production.exists())

        with self.assertRaises(PreviewError):
            self.preview(fixture_dir="relative-fixtures")
        with self.assertRaises(PreviewError):
            self.preview(pool_dir="relative-pool")
        with self.assertRaises(PreviewError):
            self.apply(on_conflict="update")
        self.assertFalse(self.pool_dir.exists())

    def test_missing_project_ownership_is_never_silently_trusted(self):
        docs = _fixture_document(self.project_id)
        unowned = docs["runs"]["runs"][1]
        unowned.pop("projectId")
        unowned["formulaVersion"] = "synthetic-formula-v1"
        unowned["analytic"] = {"L": 11.0}
        unowned["results"]["fem2d"]["M"] = 2.0
        unowned["results"]["fem2d"]["k"] = 0.2
        _write_json(
            self.fixtures / "runs_unowned.json",
            _without_conflicts(docs)["runs"],
        )

        result = self.preview(
            runs_files=["runs_unowned.json"], validation_files=[]
        )
        record = next(
            item
            for item in result["convertedPayload"]["projects"][0]["records"]
            if item["runId"] == "rebuilt-from-params"
        )
        self.assertIn("review-required", record["tags"])
        self.assertEqual(record["trainingUse"], "none")
        entry = next(
            item
            for item in result["classification"]
            if item["runId"] == "rebuilt-from-params"
        )
        self.assertEqual(entry["ownership"], "unowned")
        self.assertIn("ownership-unowned", entry["reviewReasons"])
        self.assertFalse(entry["trainingEligible"])
        self.assertTrue(entry["needsReview"])
        self.assertEqual(result["stats"]["unownedRecords"], 1)
        self.assertEqual(result["stats"]["trainingEligible"], 0)

        applied = self.apply(
            runs_files=["runs_unowned.json"], validation_files=[]
        )
        self.assertEqual(applied["importReport"]["added"], 6)
        stored = DataPool(pool_dir=self.pool_dir, current_project_id=self.project_id).all()
        record = next(item for item in stored if item["runId"] == "rebuilt-from-params")
        self.assertIn("review-required", record["tags"])
        self.assertFalse(record["trainingEligible"])
        self.assertEqual(record["trainingUse"], "none")

    def test_failed_import_restores_original_project_bytes_and_backups(self):
        # First create a valid existing project state, then force a post-write
        # failure by changing the fixture after preview/import planning.
        first = self.apply()
        project_file = Path(first["poolDir"]) / "projects" / (
            hashlib.sha256(self.project_id.encode("utf-8")).hexdigest() + ".json"
        )
        original = project_file.read_bytes()
        backup_root = Path(first["poolDir"]) / "backups" / (
            hashlib.sha256(self.project_id.encode("utf-8")).hexdigest()
        )
        backups_before = sorted(path.name for path in backup_root.glob("rev-*.json"))
        # Rollback must not sweep unrelated subdirectories or stale files
        # whose names happen to look like this project's temporary files.
        extra = backup_root / "notes" / "keep.txt"
        extra.parent.mkdir()
        sentinels = [extra, project_file.with_name(project_file.name + ".tmp-other"),
                     project_file.with_name(project_file.name + ".rollback")]
        for path in sentinels:
            path.write_bytes(b"preserve")

        # Change the fixture so the import has a real write to attempt (an
        # unlocked new record), then monkeypatch DataPool.all to fail after
        # DataPool has written.
        docs = _fixture_document(self.project_id)
        docs["runs"]["runs"].append(
            {
                "id": "rollback-added-run",
                "projectId": self.project_id,
                "results": {"fem2d": {"ok": True, "params": {"OD": 55}, "L": 5.5}},
            }
        )
        _write_json(self.fixtures / "runs_clean.json", _without_conflicts(docs)["runs"])
        original_all = DataPool.all
        calls = {"n": 0}

        def flaky_all(pool_self, *args, **kwargs):
            calls["n"] += 1
            records = original_all(pool_self, *args, **kwargs)
            if any(row["runId"] == "rollback-added-run" for row in records):
                raise RuntimeError("injected verification failure")
            return records

        with mock.patch("wpt_pool_preview.DataPool.all", new=flaky_all):
            with self.assertRaises(RuntimeError):
                self.apply()
        self.assertGreaterEqual(calls["n"], 1)
        self.assertEqual(project_file.read_bytes(), original)
        self.assertEqual(
            sorted(path.name for path in backup_root.glob("rev-*.json")),
            backups_before,
        )
        self.assertEqual(list(backup_root.glob("apply-before-*.json")), [])
        for path in sentinels:
            with self.subTest(name=path.name):
                self.assertTrue(path.is_file())
                self.assertEqual(path.read_bytes(), b"preserve")

    def test_restore_failure_preserves_recovery_copy_and_releases_pool_lock(self):
        from concurrent.futures import ThreadPoolExecutor

        self.apply()
        pool = DataPool(pool_dir=self.pool_dir, current_project_id=self.project_id)
        key = hashlib.sha256(self.project_id.encode("utf-8")).hexdigest()
        original = (pool.root / "projects" / (key + ".json")).read_bytes()
        docs = _fixture_document(self.project_id)
        docs["runs"]["runs"].append({
            "id": "restore-error", "projectId": self.project_id,
            "results": {"fem2d": {"ok": True, "L": 5.5}},
        })
        _write_json(self.fixtures / "runs_clean.json", _without_conflicts(docs)["runs"])
        original_all = DataPool.all

        def fail_verification(instance, *args, **kwargs):
            records = original_all(instance, *args, **kwargs)
            if any(row["runId"] == "restore-error" for row in records):
                raise RuntimeError("injected verification failure")
            return records

        with mock.patch.object(DataPool, "all", new=fail_verification), mock.patch(
            "wpt_pool_preview._atomic_write_bytes", side_effect=OSError("restore failed")
        ):
            with self.assertRaisesRegex(OSError, "restore failed"):
                self.apply()
        backup, = (pool.root / "backups" / key).glob("apply-before-*.json")
        self.assertEqual(backup.read_bytes(), original)

        def try_lock():
            if not pool._mutex.acquire(timeout=1):
                return False
            pool._mutex.release()
            return True

        with ThreadPoolExecutor(max_workers=1) as executor:
            self.assertTrue(executor.submit(try_lock).result())

    def test_corrupt_primary_is_refused_without_auto_recovery_or_mutation(self):
        first = self.apply()
        project_file = Path(first["poolDir"]) / "projects" / (
            hashlib.sha256(self.project_id.encode("utf-8")).hexdigest() + ".json"
        )
        project_file.write_bytes(b"{corrupt-primary")
        before = {
            str(path.relative_to(self.pool_dir)): path.read_bytes()
            for path in self.pool_dir.rglob("*") if path.is_file()
        }
        with self.assertRaises(Exception):
            self.apply()
        after = {
            str(path.relative_to(self.pool_dir)): path.read_bytes()
            for path in self.pool_dir.rglob("*") if path.is_file()
        }
        self.assertEqual(after, before)

    def test_failed_import_restores_backups_even_when_pool_would_rotate_them(self):
        first = self.apply()
        project_file = Path(first["poolDir"]) / "projects" / (
            hashlib.sha256(self.project_id.encode("utf-8")).hexdigest() + ".json"
        )
        backup_root = Path(first["poolDir"]) / "backups" / (
            hashlib.sha256(self.project_id.encode("utf-8")).hexdigest()
        )
        original_all = DataPool.all
        for i in range(7):
            docs = _fixture_document(self.project_id)
            docs["runs"]["runs"].append(
                {"id": f"rotation-{i}", "projectId": self.project_id,
                 "results": {"fem2d": {"ok": True, "params": {"OD": 55+i}, "L": 5.5}}}
            )
            _write_json(self.fixtures / "runs_clean.json", _without_conflicts(docs)["runs"])
            self.apply()
        original = project_file.read_bytes()
        backups = {p.name: p.read_bytes() for p in backup_root.iterdir() if p.is_file()}
        docs = _fixture_document(self.project_id)
        docs["runs"]["runs"].append(
            {"id": "rotation-failure", "projectId": self.project_id,
             "results": {"fem2d": {"ok": True, "params": {"OD": 56}, "L": 5.6}}}
        )
        _write_json(self.fixtures / "runs_clean.json", _without_conflicts(docs)["runs"])
        def fail_after_write(pool_self, *args, **kwargs):
            records = original_all(pool_self, *args, **kwargs)
            if any(row["runId"] == "rotation-failure" for row in records):
                raise RuntimeError("injected after write and backup rotation")
            return records
        with mock.patch("wpt_pool_preview.DataPool.all", new=fail_after_write):
            with self.assertRaises(RuntimeError):
                self.apply()
        self.assertEqual(project_file.read_bytes(), original)
        self.assertEqual({p.name: p.read_bytes() for p in backup_root.iterdir() if p.is_file()}, backups)

    def test_conflicting_legacy_source_is_not_applied(self):
        # The raw fixture contains an intra-file conflict; a guarded import
        # must refuse before creating any pool or backup directory.
        with self.assertRaises(PreviewError):
            self.apply(runs_files=["runs.json"])
        self.assertFalse(self.pool_dir.exists())

        # Re-applying a different value under the same legacy identity would
        # update an unlocked draft; locked records must never be overwritten.
        self.apply()
        docs = _fixture_document(self.project_id)
        docs["runs"]["runs"][0]["results"]["fem2d"]["L"] = 999.0
        _write_json(self.fixtures / "runs_clean.json", _without_conflicts(docs)["runs"])
        result = self.apply(on_conflict="error")
        self.assertEqual(result["importReport"]["skippedLocked"], 1)
        stored = DataPool(pool_dir=self.pool_dir, current_project_id=self.project_id).all()
        locked = next(record for record in stored if record["runId"] == "shared-run-id" and record["sourceKey"] == "legacy-run:fem2d")
        self.assertEqual(locked["result"]["L"], 12.5)

    def test_source_files_are_unchanged_after_apply(self):
        before = {
            path.name: path.read_bytes() for path in self.fixtures.glob("*.json")
        }
        self.apply()
        after = {
            path.name: path.read_bytes() for path in self.fixtures.glob("*.json")
        }
        self.assertEqual(before, after)

    def test_preview_stats_are_complete_and_json_serializable(self):
        result = self.preview()
        self.assertEqual(
            result["stats"],
            {
                "byConflictRunId": {"conflict-run": 1},
                "byInputOrigin": {
                    "legacy-result-params": 4,
                    "legacy-run-input": 3,
                    "missing": 1,
                },
                "byKind": {
                    "fem2d": 3,
                    "fem3d": 3,
                    "measurement": 1,
                    "validation": 1,
                },
                "byProject": {self.project_id: 8},
                "bySkipReason": {
                    "duplicate-identical": 1,
                    "project-id-mismatch": 1,
                },
                "byTrainingUse": {"none": 7, "validation": 1},
                "conflicts": 1,
                "converted": 8,
                "dryRunAdded": 8,
                "dryRunUnchanged": 0,
                "dryRunUpdated": 0,
                "foreignRecords": 0,
                "locked": 2,
                "measuredValidation": 1,
                "measuredValidationSourceKeys": ["measurement:validation"],
                "needsReview": 8,
                "rebuilt": 5,
                "rebuiltWithoutInput": 1,
                "skipped": 2,
                "trainingEligible": 0,
                "unownedRecords": 0,
            },
        )
        encoded = json.dumps(result, ensure_ascii=False, allow_nan=False)
        self.assertEqual(json.loads(encoded)["stats"], result["stats"])
    def test_snapshot_fem_alias_preview_apply_and_dual_key_conflict_refusal(self):
        fem = {
            "ok": True,
            "params": {"OD": 0, "turnIns": 0},
            "L": 0.0,
            "M": None,
            "k": None,
            "Rac": 0,
            "loss": {"core": 0},
        }
        runs = {
            "projectId": self.project_id,
            "runs": [
                {
                    "id": "snapshot-fem-1",
                    "projectId": self.project_id,
                    "locked": True,
                    "input": {"OD": 0, "turnIns": 0, "N": 10},
                    "results": {"fem": copy.deepcopy(fem), "fem3d": None, "thermal": None},
                }
            ],
        }
        validation = {
            "projectId": self.project_id,
            "id": "snapshot-validation-fem-1",
            "locked": True,
            "input": {"OD": 0, "turnIns": 0},
            "results": {"fem": copy.deepcopy(fem), "fem3d": None, "thermal": None},
        }
        _write_json(self.fixtures / "runs_fem.json", runs)
        _write_json(self.fixtures / "validation_fem.json", validation)
        preview = preview_legacy_fixture(
            fixture_dir=self.fixtures,
            project_id=self.project_id,
            project_name="Synthetic project A",
            runs_files=["runs_fem.json"],
            validation_files=["validation_fem.json"],
        )
        self.assertEqual(preview["stats"]["converted"], 2)
        self.assertEqual(preview["stats"]["skipped"], 0)
        self.assertEqual(preview["stats"]["conflicts"], 0)
        self.assertEqual(preview["stats"]["locked"], 2)
        self.assertEqual(preview["stats"]["byKind"], {"fem2d": 2})
        self.assertEqual(preview["stats"]["byProject"], {self.project_id: 2})
        self.assertEqual(preview["ownership"]["explicitCount"], 2)
        self.assertEqual(preview["ownership"]["unownedCount"], 0)
        self.assertEqual(preview["ownership"]["foreignCount"], 0)
        self.assertEqual(
            {
                (item["sourceKey"], item["kind"], item["ownership"], item["locked"])
                for item in preview["classification"]
            },
            {
                ("legacy-run:fem2d", "fem2d", "explicit", True),
                ("legacy-validation-json:fem2d", "fem2d", "explicit", True),
            },
        )
        records = {
            record["source"]["id"]: record
            for record in preview["convertedPayload"]["projects"][0]["records"]
        }
        self.assertEqual(records["legacy-run:fem2d"]["result"], fem)
        self.assertEqual(records["legacy-run:fem2d"]["input"], {"OD": 0, "turnIns": 0, "N": 10})
        self.assertTrue(records["legacy-run:fem2d"]["locked"])
        self.assertEqual(records["legacy-validation-json:fem2d"]["result"], fem)
        self.assertEqual(records["legacy-validation-json:fem2d"]["input"], {"OD": 0, "turnIns": 0})
        self.assertTrue(records["legacy-validation-json:fem2d"]["locked"])
        self.assertFalse(self.pool_dir.exists())

        applied = apply_legacy_fixture(
            fixture_dir=self.fixtures,
            project_id=self.project_id,
            project_name="Synthetic project A",
            runs_files=["runs_fem.json"],
            validation_files=["validation_fem.json"],
            pool_dir=self.pool_dir,
            apply=True,
        )
        self.assertTrue(applied["applied"])
        self.assertEqual(applied["importReport"]["added"], 2)
        stored = DataPool(pool_dir=self.pool_dir, current_project_id=self.project_id).all()
        self.assertEqual(len(stored), 2)
        self.assertTrue(all(record["locked"] for record in stored))
        replay = apply_legacy_fixture(
            fixture_dir=self.fixtures,
            project_id=self.project_id,
            project_name="Synthetic project A",
            runs_files=["runs_fem.json"],
            validation_files=["validation_fem.json"],
            pool_dir=self.pool_dir,
            apply=True,
        )
        self.assertEqual(replay["importReport"]["added"], 0)
        self.assertEqual(replay["importReport"]["unchanged"], 2)

        conflict_runs = {
            "projectId": self.project_id,
            "runs": [
                {
                    "id": "snapshot-fem-conflict",
                    "projectId": self.project_id,
                    "locked": True,
                    "input": {"OD": 0},
                    "results": {
                        "fem": {"ok": True, "params": {"OD": 0}, "L": 0.0, "M": 0, "k": 0, "Rac": 0},
                        "fem2d": {"ok": True, "params": {"OD": 0}, "L": 0.5, "M": 0, "k": 0, "Rac": 0},
                        "fem3d": None,
                        "thermal": None,
                    },
                }
            ],
        }
        _write_json(self.fixtures / "runs_fem_conflict.json", conflict_runs)
        conflict_preview = preview_legacy_fixture(
            fixture_dir=self.fixtures,
            project_id=self.project_id,
            project_name="Synthetic project A",
            runs_files=["runs_fem_conflict.json"],
        )
        self.assertEqual(conflict_preview["stats"]["converted"], 0)
        self.assertEqual(conflict_preview["stats"]["skipped"], 0)
        self.assertEqual(conflict_preview["stats"]["conflicts"], 1)
        self.assertEqual(conflict_preview["conflicts"][0]["runId"], "snapshot-fem-conflict")
        conflict_pool = self.root / "conflict-pool"
        with self.assertRaises(PreviewError):
            apply_legacy_fixture(
                fixture_dir=self.fixtures,
                project_id=self.project_id,
                project_name="Synthetic project A",
                runs_files=["runs_fem_conflict.json"],
                pool_dir=conflict_pool,
                apply=True,
            )
        self.assertFalse(conflict_pool.exists())

if __name__ == "__main__":
    unittest.main()
