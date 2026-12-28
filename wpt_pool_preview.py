# -*- coding: utf-8 -*-
"""Explicit, offline migration preview and guarded import for WPT DataPool.

This module is separate from the pure in-memory converter in
``wpt_pool_migration.py``. It reads only JSON files under an explicitly
supplied fixture directory and never discovers or scans user projects.
Writes require ``apply=True`` and an explicit, isolated ``pool_dir``;
the configured production location is always rejected.

``preview_legacy_fixture(...)`` reads explicit legacy run/validation JSON,
converts with the existing converter, dry-runs through an isolated temporary
DataPool, and returns a reviewable source manifest, classifications and
statistics. Nothing is written to the real pool.

``apply_legacy_fixture(...)`` is the explicit opt-in import. It limits the
import to one project, backs up any existing project file, verifies the record
count after writing, and restores the exact original bytes if anything fails.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from wpt_data_pool import DataPool, _atomic_write_bytes, _parse_project_bytes, resolve_pool_dir
from wpt_pool_migration import MigrationError, convert_legacy_payload, convert_project_history

PREVIEW_KIND = "wpt-data-pool-legacy-migration-preview"
PREVIEW_SCHEMA_VERSION = 1
_MAX_JSON_BYTES = 16 * 1024 * 1024


class PreviewError(ValueError):
    """Invalid preview request or unsafe source/target location."""


@dataclass(frozen=True)
class _SourceEvidence:
    """One source object paired with its exact location and ownership."""

    role: str
    index: int
    item: Mapping[str, Any]
    ownership: str


def _reject_constant(token: str) -> None:
    raise ValueError("non-standard JSON constant: %s" % token)


def _read_json(path: Path) -> tuple[Any, bytes]:
    try:
        size = path.stat().st_size
        if size > _MAX_JSON_BYTES:
            raise PreviewError("source file exceeds size limit: %s" % path.name)
        raw = path.read_bytes()
    except OSError as exc:
        raise PreviewError("cannot read source file %s: %s" % (path.name, exc)) from exc
    try:
        return json.loads(raw.decode("utf-8-sig"), parse_constant=_reject_constant), raw
    except (UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise PreviewError("invalid JSON in %s: %s" % (path.name, exc)) from exc


def _safe_source_file(fixture_dir: Path, relative: str) -> tuple[Path, str]:
    """Resolve a caller-supplied relative JSON path strictly inside fixture_dir."""

    if not isinstance(relative, str) or not relative.strip():
        raise PreviewError("fixture file paths must be non-empty strings")
    candidate = Path(relative)
    if candidate.is_absolute() or candidate.drive or candidate.root:
        raise PreviewError("absolute paths are not allowed: %s" % relative)
    if any(part in ("..", "") for part in candidate.parts):
        raise PreviewError("path traversal is not allowed: %s" % relative)
    if candidate.suffix.lower() != ".json":
        raise PreviewError("only .json fixture files are accepted: %s" % relative)
    root = fixture_dir.resolve()
    target = (fixture_dir / candidate).resolve()
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise PreviewError("fixture path escapes the explicit directory: %s" % relative) from exc
    if not target.is_file():
        raise PreviewError("fixture file does not exist: %s" % relative)
    return target, candidate.as_posix()


def _manifest_entry(relative: str, role: str, data: Any, raw: bytes) -> dict[str, Any]:
    # Pin the exact bytes parsed, not a second read of a potentially changed file.
    entry: dict[str, Any] = {
        "role": role,
        "path": relative,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "bytes": len(raw),
    }
    if role == "runs":
        if not isinstance(data, Mapping) or not isinstance(data.get("runs"), list):
            raise PreviewError("runs file must be an object with a runs[] list: %s" % relative)
        entry["itemCount"] = len(data["runs"])
        entry["format"] = "legacy-runs"
        if "projectId" in data:
            entry["declaredProjectId"] = data.get("projectId")
    else:
        if not isinstance(data, Mapping):
            raise PreviewError("validation file must contain a JSON object: %s" % relative)
        entry["format"] = "legacy-validation"
        if isinstance(data.get("two_d"), list):
            entry["itemCount"] = len(data["two_d"])
        elif isinstance(data.get("three_d"), list):
            entry["itemCount"] = len(data["three_d"])
        elif isinstance(data.get("coils"), list):
            entry["itemCount"] = len(data["coils"])
        elif isinstance(data.get("results"), Mapping):
            entry["itemCount"] = len(data["results"])
        else:
            entry["itemCount"] = 1
    return entry


def _project_claim_owner(item: Mapping[str, Any], project_id: str) -> str:
    """Classify only top-level explicit projectId evidence; never infer from names."""

    raw = item.get("projectId")
    if raw is None:
        return "unowned"
    if not isinstance(raw, str) or not raw.strip():
        return "unowned"
    return "explicit" if raw.strip() == project_id else "foreign"


def _runs_list(data: Any, relative: str) -> list[Any]:
    if not isinstance(data, Mapping) or not isinstance(data.get("runs"), list):
        raise PreviewError("runs file must be an object with a runs[] list: %s" % relative)
    return data["runs"]


def _validation_document(data: Any, relative: str) -> dict[str, Any]:
    if not isinstance(data, Mapping):
        raise PreviewError("validation file must contain a JSON object: %s" % relative)
    # A validation file is data, not a source declaration. Without an explicit
    # measured marker in the document itself it must remain non-training.
    return dict(data)


def _classify_missing_fields(record: Mapping[str, Any]) -> list[str]:
    """Describe missing evidence without guessing or synthesizing values."""

    missing: list[str] = []
    if record.get("input") is None:
        missing.append("input")
    result = record.get("result")
    if isinstance(result, Mapping):
        for field in ("L", "M", "k", "params"):
            if field not in result:
                missing.append("result.%s" % field)
        if record.get("analytic") is None:
            missing.append("analytic")
        if not record.get("formulaVersion"):
            missing.append("formulaVersion")
    elif record.get("analytic") is None:
        missing.append("analytic")
    return missing


def _classify_conflicts(conflicts: Sequence[Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in conflicts:
        key = str(item.get("runId") or "") if isinstance(item, Mapping) else ""
        label = key or "unspecified"
        counts[label] = counts.get(label, 0) + 1
    return dict(sorted(counts.items()))


def _result_kind(source_key: str, record: Mapping[str, Any]) -> str:
    if source_key.startswith("measurement"):
        return "measurement"
    for suffix in (":fem2d", ":fem3d", ":thermal"):
        if source_key.endswith(suffix):
            return suffix[1:]
    result = record.get("result")
    if isinstance(result, Mapping):
        for kind in ("fem2d", "fem3d", "thermal"):
            if kind in result:
                return kind
    return "validation"


def _build_preview(
    *,
    fixture_dir: Path,
    project_id: str,
    project_name: str,
    runs_files: Sequence[str],
    validation_files: Sequence[str],
    pool_dir: Path,
) -> dict[str, Any]:
    manifest: list[dict[str, Any]] = []
    runs: list[Any] = []
    validation: list[dict[str, Any]] = []
    project_doc = None
    for relative in runs_files:
        path, normalized = _safe_source_file(fixture_dir, relative)
        data, raw = _read_json(path)
        manifest.append(_manifest_entry(normalized, "runs", data, raw))
        if "input" in data or "schema_version" in data:
            if len(runs_files) != 1 or validation_files:
                raise PreviewError("a complete project must be reviewed separately")
            project_doc = data
            manifest[-1]["format"] = "project-history"
        runs.extend(_runs_list(data, relative))

    for relative in validation_files:
        path, normalized = _safe_source_file(fixture_dir, relative)
        data, raw = _read_json(path)
        if isinstance(data, Mapping) and "runs" in data:
            raise PreviewError("project history cannot be imported as a validation document")
        manifest.append(_manifest_entry(normalized, "validation", data, raw))
        validation.append(_validation_document(data, relative))

    # Only top-level, explicit projectId claims count as ownership evidence.
    # Missing or foreign ownership is reported, never guessed from names.
    evidence: list[_SourceEvidence] = []
    for index, item in enumerate(runs):
        if isinstance(item, Mapping):
            evidence.append(
                _SourceEvidence(
                    role="runs",
                    index=index,
                    item=item,
                    ownership=_project_claim_owner(item, project_id),
                )
            )
    for index, item in enumerate(validation):
        evidence.append(
            _SourceEvidence(
                role="validation",
                index=index,
                item=item,
                ownership=_project_claim_owner(item, project_id),
            )
        )
    ownership_by_location = {(item.role, item.index): item.ownership for item in evidence}
    ownership_checks = [
        {
            "index": item.index,
            "role": item.role,
            "declaredProjectId": item.item.get("projectId"),
            "ownership": item.ownership,
            "accepted": item.ownership == "explicit",
        }
        for item in evidence
    ]

    if project_doc is not None:
        try:
            converted = convert_project_history(project_doc, project_id)
        except MigrationError as exc:
            raise PreviewError(str(exc)) from exc
        converted["payload"]["projects"][0]["projectName"] = project_name
    else:
        converted = convert_legacy_payload(
            project_id=project_id, project_name=project_name,
            runs=runs, validation_documents=validation,
        )
    payload = converted["payload"]
    conversion_report = converted["report"]
    records = payload["projects"][0]["records"]
    converted_details = conversion_report.get("converted", [])
    if len(records) != len(converted_details):
        raise PreviewError("conversion report does not match converted payload")

    # The converter's chosen payload is the authoritative set of records that
    # would be imported. Keep duplicate/conflict reasons visible even though
    # the converter already removed those entries from the payload.
    conflicts_by_identity = {
        (str(item.get("sourceKey") or "").casefold(), str(item.get("runId") or "")): item
        for item in conversion_report.get("conflicts", [])
    }
    skipped_by_reason: dict[str, int] = {}
    for item in conversion_report.get("skipped", []):
        reason = str(item.get("reason") or "unspecified")
        skipped_by_reason[reason] = skipped_by_reason.get(reason, 0) + 1

    classification: list[dict[str, Any]] = []
    rebuilt_inputs: list[dict[str, Any]] = []
    for record, detail in zip(records, converted_details):
        source_key = str(record.get("sourceKey") or record.get("source", {}).get("id") or "")
        kind = _result_kind(source_key.casefold(), record)
        missing = _classify_missing_fields(record)
        ownership = "unknown"
        if project_doc is not None:
            # The strict converter accepted either this result's own ID or
            # the enclosing run's, never a sibling's or the file's alone.
            ownership = "explicit"
        elif "runIndex" in detail:
            ownership = ownership_by_location.get(("runs", int(detail["runIndex"])), "unknown")
        elif "validationIndex" in detail:
            ownership = ownership_by_location.get(
                ("validation", int(detail["validationIndex"])), "unknown"
            )
        review_reasons: list[str] = []
        if ownership != "explicit":
            review_reasons.append("ownership-%s" % ownership)
            tags = record.setdefault("tags", [])
            if "review-required" not in tags:
                tags.append("review-required")
        tags_now = record.get("tags") or []
        classification.append(
            {
                "runId": record["runId"],
                "sampleId": record.get("sampleId"),
                "sourceKey": source_key,
                "kind": kind,
                "ownership": ownership,
                "reviewReasons": review_reasons,
                "trainingUse": record.get("trainingUse"),
                "trainingEligible": (
                    record.get("trainingUse") == "training"
                    and bool(record.get("trainingEligible"))
                ),
                "locked": bool(record.get("locked")),
                "inputPresent": record.get("input") is not None,
                "inputRebuilt": bool(record.get("inputRebuilt")),
                "inputOrigin": record.get("inputOrigin"),
                "missingFields": missing,
                "needsReview": bool(missing)
                or bool(review_reasons)
                or "review-required" in tags_now,
            }
        )
        if record.get("inputRebuilt"):
            rebuilt_inputs.append(
                {
                    "runId": record["runId"],
                    "sourceKey": source_key,
                    "kind": kind,
                    "fields": list(record.get("rebuiltFields") or []),
                    "inputPresent": record.get("input") is not None,
                    "inputOrigin": record.get("inputOrigin"),
                }
            )

    # Dry-run against an isolated, disposable pool only after ownership flags
    # have been applied to the payload, so the dry-run sees the exact payload
    # a guarded apply would use. This path is never the caller's target pool
    # and is removed automatically.
    with tempfile.TemporaryDirectory(prefix="wpt-migration-preview-") as scratch:
        preview_pool = DataPool(
            data_dir=scratch,
            pool_dir=Path(scratch) / "data_pool",
            current_project_id=project_id,
        )
        dry_run = preview_pool.import_data(payload, dry_run=True)
        dry_pool_created = preview_pool.root.exists()

    # Re-check hashes after conversion to prove the read-only source files did
    # not change while the preview was being built.
    for entry in manifest:
        path, _ = _safe_source_file(fixture_dir, entry["path"])
        if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
            raise PreviewError("source file changed during preview: %s" % entry["path"])

    # A measured declaration must never be overwritten by a later simulation
    # declaration on the same source key. The converter already normalizes
    # measured markers; this records the independent invariant for reviewers.
    measured_sources = sorted(
        {
            str(record.get("sourceKey") or (record.get("source") or {}).get("id") or "")
            for record in records
            if record.get("trainingUse") == "validation"
        }
    )
    if any(item["trainingEligible"] for item in classification):
        raise PreviewError("migration preview must never mark records training-eligible")

    stats = {
        "converted": len(records),
        "skipped": conversion_report["summary"]["skipped"],
        "conflicts": conversion_report["summary"]["conflicts"],
        "rebuilt": len(rebuilt_inputs),
        "rebuiltWithoutInput": sum(1 for item in rebuilt_inputs if not item["inputPresent"]),
        "locked": sum(1 for item in classification if item["locked"]),
        "needsReview": sum(1 for item in classification if item["needsReview"]),
        "measuredValidation": sum(1 for item in classification if item["trainingUse"] == "validation"),
        "trainingEligible": sum(1 for item in classification if item["trainingEligible"]),
        "unownedRecords": sum(1 for item in classification if item["ownership"] == "unowned"),
        "foreignRecords": sum(1 for item in classification if item["ownership"] == "foreign"),
        "dryRunAdded": dry_run["added"],
        "dryRunUpdated": dry_run["updated"],
        "dryRunUnchanged": dry_run["unchanged"],
        "bySkipReason": dict(sorted(skipped_by_reason.items())),
        "byProject": {project_id: len(records)},
        "byKind": {},
        "byInputOrigin": {},
        "byTrainingUse": {},
        "byConflictRunId": _classify_conflicts(conversion_report.get("conflicts", [])),
        "measuredValidationSourceKeys": measured_sources,
    }
    for item in classification:
        for key, label in (("byKind", "kind"), ("byInputOrigin", "inputOrigin"), ("byTrainingUse", "trainingUse")):
            value = str(item.get(label) or "missing")
            stats[key][value] = stats[key].get(value, 0) + 1
    stats["byKind"] = dict(sorted(stats["byKind"].items()))
    stats["byInputOrigin"] = dict(sorted(stats["byInputOrigin"].items()))
    stats["byTrainingUse"] = dict(sorted(stats["byTrainingUse"].items()))

    return {
        "kind": PREVIEW_KIND,
        "schemaVersion": PREVIEW_SCHEMA_VERSION,
        "projectId": project_id,
        "projectName": project_name,
        "sourceManifest": manifest,
        "convertedPayload": payload,
        "conversionReport": conversion_report,
        "classification": classification,
        "rebuiltInputs": rebuilt_inputs,
        "skipped": conversion_report["skipped"],
        "conflicts": conversion_report["conflicts"],
        "conflictDetails": list(conflicts_by_identity.values()),
        "ownership": {
            "checks": ownership_checks,
            "unownedCount": sum(1 for item in ownership_checks if item["ownership"] == "unowned"),
            "foreignCount": sum(1 for item in ownership_checks if item["ownership"] == "foreign"),
            "explicitCount": sum(1 for item in ownership_checks if item["ownership"] == "explicit"),
            "policy": "explicit projectId required; missing or foreign ownership is reported, never guessed or reassigned",
        },
        "stats": stats,
        "dryRun": {
            "performed": True,
            "isolatedPool": True,
            "poolPersisted": dry_pool_created,
            "report": dry_run,
        },
    }


def _assert_fixture_directory(fixture_dir: Any) -> Path:
    if fixture_dir is None or not str(fixture_dir).strip():
        raise PreviewError("fixture_dir must be explicitly supplied")
    path = Path(os.path.expandvars(os.path.expanduser(str(fixture_dir))))
    if not path.is_absolute():
        raise PreviewError("fixture_dir must be an absolute path")
    if not path.is_dir():
        raise PreviewError("fixture_dir does not exist or is not a directory: %s" % path)
    return path.resolve()


def _assert_explicit_pool_directory(pool_dir: Any) -> Path:
    if pool_dir is None or not str(pool_dir).strip():
        raise PreviewError("pool_dir must be explicitly supplied")
    path = Path(os.path.expandvars(os.path.expanduser(str(pool_dir))))
    if not path.is_absolute():
        raise PreviewError("pool_dir must be an absolute path")
    # Never accept the production default location or a parent that contains
    # it. The wrapper is for isolated copies only.
    resolved = path.resolve()
    production = resolve_pool_dir(None, None).resolve()
    try:
        resolved.relative_to(production)
    except ValueError:
        pass
    else:
        raise PreviewError("refusing to write into the production data pool")
    try:
        production.relative_to(resolved)
    except ValueError:
        pass
    else:
        raise PreviewError("pool_dir must not contain the production data pool")
    return resolved


def _assert_source_directory(fixture_dir: Any) -> Path:
    root = _assert_fixture_directory(fixture_dir)
    production_data = resolve_pool_dir(None, None).resolve().parent
    # Never read the default production data directory, its parent, or any
    # location that contains it (for example a user home or workspace root).
    # Only explicit, isolated fixture directories are accepted.
    try:
        root.relative_to(production_data)
    except ValueError:
        pass
    else:
        raise PreviewError("refusing to treat the production data directory as a fixture source")
    try:
        production_data.relative_to(root)
    except ValueError:
        return root
    raise PreviewError("refusing to treat a directory containing production data as a fixture source")


def preview_legacy_fixture(
    *,
    fixture_dir: Any,
    project_id: str,
    project_name: str,
    runs_files: Sequence[str] = (),
    validation_files: Sequence[str] = (),
    pool_dir: Any = None,
) -> dict[str, Any]:
    """Preview explicit synthetic fixture files without writing any pool.

    ``runs_files`` and ``validation_files`` are paths relative to
    ``fixture_dir``. Absolute paths, parent traversal, symlink escapes and
    non-JSON files are rejected. The optional ``pool_dir`` is only compared for
    safety and is never written; dry-run uses a disposable temporary pool.
    """

    fixture_root = _assert_source_directory(fixture_dir)
    if not isinstance(runs_files, Sequence) or isinstance(runs_files, (str, bytes)):
        raise PreviewError("runs_files must be a sequence of relative paths")
    if not isinstance(validation_files, Sequence) or isinstance(validation_files, (str, bytes)):
        raise PreviewError("validation_files must be a sequence of relative paths")
    if not runs_files and not validation_files:
        raise PreviewError("at least one explicit fixture file is required")
    target_pool_dir: Path | None = None
    if pool_dir is not None:
        target_pool_dir = _assert_explicit_pool_directory(pool_dir)
    if not isinstance(project_id, str) or not project_id.strip():
        raise PreviewError("project_id must be explicitly supplied")
    if not isinstance(project_name, str) or not project_name.strip():
        raise PreviewError("project_name must be explicitly supplied")
    return _build_preview(
        fixture_dir=fixture_root,
        project_id=project_id.strip(),
        project_name=project_name.strip(),
        runs_files=list(runs_files),
        validation_files=list(validation_files),
        pool_dir=target_pool_dir,
    )


def apply_legacy_fixture(
    *,
    fixture_dir: Any,
    project_id: str,
    project_name: str,
    runs_files: Sequence[str] = (),
    validation_files: Sequence[str] = (),
    pool_dir: Any,
    apply: bool = False,
    on_conflict: str = "error",
) -> dict[str, Any]:
    """Explicitly import a synthetic fixture into an isolated pool.

    ``apply`` must be ``True``; omitting it is a hard error, not a prompt. The
    target must be an explicit absolute ``pool_dir`` outside the production
    pool. Only one project is ever imported. A full snapshot of the target
    project is written to a transaction backup before mutation; on any
    exception the original project file (or its absence) and backup directory
    are restored byte-for-byte.
    """

    if apply is not True:
        raise PreviewError("apply must be explicitly set to True for a real import")
    target_pool_dir = _assert_explicit_pool_directory(pool_dir)
    fixture_root = _assert_source_directory(fixture_dir)
    if not isinstance(runs_files, Sequence) or isinstance(runs_files, (str, bytes)):
        raise PreviewError("runs_files must be a sequence of relative paths")
    if not isinstance(validation_files, Sequence) or isinstance(validation_files, (str, bytes)):
        raise PreviewError("validation_files must be a sequence of relative paths")
    if not runs_files and not validation_files:
        raise PreviewError("at least one explicit fixture file is required")
    if not isinstance(project_id, str) or not project_id.strip():
        raise PreviewError("project_id must be explicitly supplied")
    if not isinstance(project_name, str) or not project_name.strip():
        raise PreviewError("project_name must be explicitly supplied")
    if on_conflict not in {"error", "skip"}:
        raise PreviewError("on_conflict must be 'error' or 'skip' for a guarded import")

    preview = _build_preview(
        fixture_dir=fixture_root,
        project_id=project_id.strip(),
        project_name=project_name.strip(),
        runs_files=list(runs_files),
        validation_files=list(validation_files),
        pool_dir=target_pool_dir,
    )
    if preview["stats"]["conflicts"]:
        raise PreviewError("refusing import because legacy source conflicts were detected")
    if not preview["stats"]["converted"] and preview["sourceManifest"][0]["format"] == "project-history":
        raise PreviewError("no explicitly owned project history to import")

    # Track only revisions written by this import. A directory snapshot
    # cannot safely tell which other files this transaction owns.
    created: list[Path] = []

    class ImportPool(DataPool):
        def _write_backup_locked(self, key, payload, revision):
            path = super()._write_backup_locked(key, payload, revision)
            created.append(path)
            return path

    pool = ImportPool(pool_dir=target_pool_dir, current_project_id=project_id.strip())
    project_key = hashlib.sha256(project_id.strip().encode("utf-8")).hexdigest()
    project_file = pool.root / "projects" / (project_key + ".json")
    backup_root = pool.root / "backups" / project_key

    # Reject a corrupt existing target before creating any transaction state;
    # DataPool would otherwise silently auto-recover from an older backup.
    # Hold the same pool-wide lock across preflight, commit and rollback.
    # Validate the primary bytes directly: DataPool.all() may auto-recover a
    # damaged primary from backup, which would violate a read-only refusal.
    with pool._mutex:
        existed_before = project_file.exists()
        original_bytes = project_file.read_bytes() if existed_before else None
        if existed_before:
            _parse_project_bytes(original_bytes, project_key)
        directories = (backup_root, backup_root.parent, project_file.parent, pool.root)
        missing_dirs = [path for path in directories if not path.exists()]
        # Keep all prior revisions; this single-project import adds at most one.
        if backup_root.is_dir():
            pool.max_backups = max(pool.max_backups, 2 + sum(1 for _ in backup_root.iterdir()))
        transaction_backup = None
        try:
            if existed_before:
                backup_root.mkdir(parents=True, exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=backup_root, prefix="apply-before-",
                                                 suffix=".json", delete=False) as backup:
                    transaction_backup = Path(backup.name)
                    created.append(transaction_backup)
                    backup.write(original_bytes)
                    backup.flush()
                    os.fsync(backup.fileno())

            result = pool.import_data(
                preview["convertedPayload"],
                target_project_id=project_id.strip(),
                target_project_name=project_name.strip(),
                on_conflict=on_conflict,
                dry_run=False,
            )

            # Verify the persisted count against the DataPool report and ensure
            # every source fixture still matches its pre-import digest.
            expected_count = int(result["projects"][0]["persistedCount"])
            persisted_records = pool.all(project_id=project_id.strip())
            if len(persisted_records) != expected_count:
                raise PreviewError("post-import count verification failed")
            for entry in preview["sourceManifest"]:
                path, _ = _safe_source_file(fixture_root, entry["path"])
                if hashlib.sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
                    raise PreviewError("source fixture changed during import: %s" % entry["path"])
            response = {
                "kind": PREVIEW_KIND,
                "schemaVersion": PREVIEW_SCHEMA_VERSION,
                "applied": True,
                "projectId": project_id.strip(),
                "projectName": project_name.strip(),
                "poolDir": str(target_pool_dir),
                "importReport": result,
                "preview": preview,
                "rollbackBackup": str(transaction_backup) if transaction_backup else None,
            }
            return response
        except Exception:
            # If restoration itself fails, leave recovery copies in place.
            # The context manager still releases the project lock.
            if existed_before:
                if not project_file.exists() or project_file.read_bytes() != original_bytes:
                    _atomic_write_bytes(project_file, original_bytes)
            elif project_file.exists():
                project_file.unlink()
            for path in reversed(created):
                path.unlink(missing_ok=True)
            for directory in missing_dirs:
                try:
                    directory.rmdir()  # Only empty directories created by this import.
                except OSError:
                    pass
            raise
