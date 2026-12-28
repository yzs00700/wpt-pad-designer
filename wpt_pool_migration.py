# -*- coding: utf-8 -*-
"""Read-only conversion of legacy WPT run and validation objects.

The caller supplies the source objects and explicit project identity. This module
does not read files, infer a project from a name/path, write the source objects,
or import anything into a DataPool. Its result contains a schema-v1 import
payload plus a review report; callers may first pass that payload to
``DataPool.import_data(..., dry_run=True)``.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from typing import Any

from wpt_data_pool import EXPORT_KIND, SCHEMA_VERSION

MIGRATION_KIND = "wpt-data-pool-legacy-migration-preview"
_STABLE_FALLBACK_TIME = "1970-01-01T00:00:00.000Z"
_INPUT_UNSET = object()


class MigrationError(ValueError):
    """Invalid migration request or ambiguous source evidence."""


def _json_copy(value: Any, field: str) -> Any:
    try:
        encoded = json.dumps(value, ensure_ascii=False, allow_nan=False)
        return json.loads(encoded)
    except (TypeError, ValueError) as exc:
        raise MigrationError(f"{field} must contain finite JSON values: {exc}") from exc


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def _text(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    return None


def _stable_run_id(raw: Mapping[str, Any]) -> tuple[str, bool]:
    direct = _text(raw.get("runId")) or _text(raw.get("id"))
    if direct:
        return direct, False
    normalized = _json_copy(raw, "anonymous entry")
    digest = hashlib.sha256(_canonical(normalized).encode("utf-8")).hexdigest()[:24]
    return f"legacy-{digest}", True


def _time(raw: Mapping[str, Any], result: Mapping[str, Any] | None = None) -> str:
    result = result or {}
    for source, keys in (
        (raw, ("createdAt", "submittedAt", "updatedAt", "ts", "timestamp", "savedAt", "date")),
        (result, ("createdAt", "submittedAt", "updatedAt", "ts", "timestamp", "savedAt", "date")),
    ):
        for key in keys:
            value = source.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    verified = result.get("verified")
    if isinstance(verified, Mapping):
        value = verified.get("date")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return _STABLE_FALLBACK_TIME


def _declared_source(value: Any, default_id: str) -> tuple[Any, bool]:
    """Return a JSON-safe source preserving provenance and explicit measured flag."""
    declared = _json_copy(value, "source") if value is not None else None
    if isinstance(declared, Mapping):
        labels = [declared.get(k) for k in ("id", "type", "kind", "source", "name")]
        marked = declared.get("isMeasurement") is True
    else:
        labels, marked = [declared], False
    is_measurement = marked or any(
        isinstance(label, str) and re.search(
            r"实测|测量|\b(measured|measurement|measure|experiment|experimental)\b", label, re.I
        ) for label in labels
    )
    source_id = "measurement" if is_measurement else default_id
    return {"id": source_id, "legacySource": declared}, is_measurement


def _check_project(project_id, *objects):
    for obj in objects:
        if obj.get("projectId") is not None and _text(obj["projectId"]) != project_id:
            raise MigrationError("project-id-mismatch")


def _result_state(result: Mapping[str, Any]) -> tuple[str, str]:
    """Conservatively label evidence state; this never enables training."""
    quality = result.get("solve_quality")
    if not isinstance(quality, Mapping):
        quality = {}
    flags = {key: result[key] for key in ("ok", "success", "converged") if key in result}
    if "converged" in quality:
        flags["solve_quality.converged"] = quality["converged"]
    for key, value in flags.items():
        if value is False:
            return "failed", f"{key}=False"
    status = str(quality.get("status") or "").casefold().strip().replace("_", " ")
    if any(token in status for token in ("fail", "error", "abort", "cancel", "not converged", "unconverged", "incomplete")):
        return "failed", f"solve_quality.status={status}"
    if any(value is not True for value in flags.values()):
        return "unknown", "ambiguous success/convergence marker"
    if flags:
        return "successful", f"{next(iter(flags))}=True"
    if status in {"complete", "completed", "success", "successful", "converged"}:
        return "successful", f"solve_quality.status={status}"
    return "unknown", "no explicit success/convergence marker"


def _tags(raw: Mapping[str, Any], result: Mapping[str, Any], *, rebuilt: bool, review: bool) -> list[str]:
    tags: list[str] = []
    for source in (raw.get("tags"), result.get("tags")):
        if isinstance(source, Sequence) and not isinstance(source, (str, bytes)):
            for item in source:
                if isinstance(item, str) and item.strip() and item.strip() not in tags:
                    tags.append(item.strip())
    for tag in (("legacy-migration",), ("input-rebuilt",) if rebuilt else (), ("review-required",) if review else ()):
        for item in tag:
            if item not in tags:
                tags.append(item)
    return tags


def _record(
    *, project_id: str, project_name: str, run_id: str, case_id: str | None,
    source: Any, raw: Mapping[str, Any], result: Mapping[str, Any],
    input_value: Mapping[str, Any] | None, rebuilt: bool, rebuilt_fields: list[str],
    input_origin: str, locked: bool, result_state: str, result_state_evidence: str,
    analytic: Any = None, formula_version: Any = None, quality: Any = None,
) -> dict[str, Any]:
    stamp = _time(raw, result)
    review = rebuilt or input_value is None or result_state != "successful" or not formula_version or analytic is None
    record: dict[str, Any] = {
        "runId": run_id,
        "caseId": case_id,
        "source": source,
        "submittedAt": stamp,
        "createdAt": stamp,
        "updatedAt": stamp,
        "input": _json_copy(input_value, "input") if input_value is not None else None,
        "inputOrigin": input_origin,
        "inputRebuilt": rebuilt,
        "rebuiltFields": rebuilt_fields,
        "result": _json_copy(result, "result"),
        "analytic": _json_copy(analytic, "analytic") if analytic is not None else None,
        "formulaVersion": formula_version if isinstance(formula_version, str) else None,
        "quality": _json_copy(quality, "quality") if quality is not None else None,
        "locked": locked,
        "lockedAt": stamp if locked else None,
        "trainingUse": "none",
        "tags": _tags(raw, result, rebuilt=rebuilt, review=review),
    }
    # Keep the assessment outside result/quality so original solver evidence is untouched.
    return record


def _fingerprint(record: Mapping[str, Any]) -> str:
    fields = ("caseId", "source", "input", "inputOrigin", "inputRebuilt", "rebuiltFields", "result", "analytic", "formulaVersion", "quality", "locked", "trainingUse", "tags")
    return hashlib.sha256(_canonical({key: record.get(key) for key in fields}).encode("utf-8")).hexdigest()


def _result_source(
    *, raw_run: Mapping[str, Any], source_declared: Any, default_source: str,
    result_kind: str, values: Sequence[Any] = (),
) -> tuple[dict[str, Any], bool]:
    """Resolve a result's source and measured flag without guessing."""
    source, measured = _declared_source(source_declared, f"{default_source}:{result_kind}")
    if raw_run.get("isMeasurement") is True:
        measured = True
    for value in values:
        if not isinstance(value, Mapping):
            continue
        if value.get("isMeasurement") is True or _declared_source(value.get("source"), "")[1]:
            measured = True
    if measured:
        source["id"] = f"measurement:{result_kind}"
    return source, measured


def _canonical_results(
    results: Mapping[str, Any],
) -> tuple[list[tuple[str, Any]], list[tuple[str, Any, Any]]]:
    """Resolve legacy ``fem`` to ``fem2d``; null siblings are absent, not conflicts.

    When both aliases are non-null and equal, emit one canonical entry. When
    both are non-null and differ, return a conflict pair so the caller can
    forbid import instead of silently choosing one value.
    """
    entries: list[tuple[str, Any]] = []
    conflicts: list[tuple[str, Any, Any]] = []
    fem_values = [
        (key, results[key])
        for key in ("fem2d", "fem")
        if key in results and results[key] is not None
    ]
    if len(fem_values) == 2:
        left, right = fem_values[0][1], fem_values[1][1]
        try:
            equal = _canonical(left) == _canonical(right)
        except (TypeError, ValueError):
            equal = False
        if equal:
            entries.append(("fem2d", left))
        else:
            conflicts.append(("fem2d", left, right))
    elif len(fem_values) == 1:
        entries.append(("fem2d", fem_values[0][1]))
    for kind in ("fem3d", "thermal"):
        if results.get(kind) is not None:
            entries.append((kind, results[kind]))
    return entries, conflicts


def _candidate_from_result(
    *, project_id: str, project_name: str, raw_run: Mapping[str, Any], result: Mapping[str, Any],
    result_kind: str, source_declared: Any, default_source: str,
    input_override: Any = _INPUT_UNSET, input_origin_override: str | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    _check_project(project_id, raw_run, result)
    run_id, generated_id = _stable_run_id(raw_run)
    source, measured = _result_source(
        raw_run=raw_run,
        source_declared=source_declared,
        default_source=default_source,
        result_kind=result_kind,
        values=(result,),
    )
    raw_input = raw_run.get("input")
    if input_override is not _INPUT_UNSET:
        input_value = _json_copy(input_override, "input override") if isinstance(input_override, Mapping) else None
        rebuilt = False
        input_origin = input_origin_override or "legacy-explicit-geometry"
        rebuilt_fields: list[str] = []
    elif isinstance(raw_input, Mapping):
        input_value = _json_copy(raw_input, "run.input")
        rebuilt = False
        input_origin = "legacy-run-input"
        rebuilt_fields = []
    else:
        rebuilt = True
        params = result.get("params")
        input_value = _json_copy(params, "result.params") if isinstance(params, Mapping) else None
        input_origin = "legacy-result-params" if input_value is not None else "missing"
        rebuilt_fields = sorted(str(key) for key in input_value) if input_value is not None else []
    if input_origin_override:
        input_origin = input_origin_override
    if input_value is not None and not isinstance(input_value, Mapping):
        input_value, input_origin = None, "missing"
    run_case = _text(raw_run.get("caseId")) or _text(result.get("caseId"))
    locked_value = raw_run.get("locked", result.get("locked", False))
    locked = locked_value if isinstance(locked_value, bool) else False
    formula = raw_run.get("formulaVersion", result.get("formulaVersion"))
    analytic = raw_run.get("analytic", result.get("analytic"))
    quality = raw_run.get("quality", result.get("quality"))
    state, state_evidence = _result_state(result)
    record = _record(
        project_id=project_id, project_name=project_name, run_id=run_id, case_id=run_case,
        source=source, raw=raw_run, result=result, input_value=input_value, rebuilt=rebuilt,
        rebuilt_fields=rebuilt_fields, input_origin=input_origin, locked=locked,
        result_state=state, result_state_evidence=state_evidence, analytic=analytic,
        formula_version=formula, quality=quality,
    )
    if measured:
        record["trainingUse"] = "validation"
    detail = {"runId": run_id, "kind": result_kind, "state": state, "stateEvidence": state_evidence, "runIdGenerated": generated_id, "sourceKey": source["id"]}
    return record, detail


def _validation_candidates(
    *, project_id: str, project_name: str, entry: Any, index: int, skipped: list,
    alias_conflicts: list[dict[str, Any]] | None = None,
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    if not isinstance(entry, Mapping):
        raise MigrationError("validation_documents entries must be objects")
    document = entry.get("payload", entry)
    if not isinstance(document, Mapping):
        raise MigrationError("validation payload must be an object")
    _check_project(project_id, entry, document)
    declared = entry.get("source", document.get("source"))
    if document is not entry and entry.get("source") != document.get("source"):
        declared = {
            "wrapper": entry.get("source"), "document": document.get("source"),
            "isMeasurement": any(_declared_source(obj.get("source"), "")[1] for obj in (entry, document)),
        }
    if entry.get("isMeasurement") is True or document.get("isMeasurement") is True:
        declared = {"isMeasurement": True, "legacySource": declared}
    candidates = []

    def emit(kind, item, group=None, item_index=None):
        where = {"validationIndex": index, "kind": kind}
        if group is not None:
            where.update(group=group, itemIndex=item_index)
        if not isinstance(item, Mapping):
            skipped.append({**where, "reason": "result-is-not-object"})
            return
        # Hash the complete anonymous entry, not just its date or display label.
        raw = dict(document if group == "results" else item)
        if not (_text(raw.get("id")) or _text(raw.get("runId"))):
            if job := _text(raw.get("job_id")):
                raw["id"] = job
        if not _text(raw.get("caseId")):
            raw["caseId"] = _text(raw.get("case")) or _text(raw.get("label"))
        if group is not None:
            raw.setdefault("date", document.get("date"))
        options = {}
        if group == "coils":
            geometry = item.get("geometry")
            options = dict(input_override=geometry,
                           input_origin_override="legacy-measured-geometry" if isinstance(geometry, Mapping) else "missing")
            raw["caseId"] = raw.get("caseId") or _text(item.get("id")) or _text(item.get("name"))
        try:
            record, detail = _candidate_from_result(
                project_id=project_id, project_name=project_name, raw_run=raw,
                result=item, result_kind=kind, source_declared=declared,
                default_source="legacy-validation-json", **options,
            )
        except MigrationError as exc:
            skipped.append({**where, "reason": str(exc)})
            return
        detail.update(where)
        candidates.append((record, detail))

    results = document.get("results")
    if isinstance(results, Mapping):
        if not any(k in results for k in ("fem2d", "fem", "fem3d", "thermal")):
            raise MigrationError("missing-supported-result")
        entries, conflicts = _canonical_results(results)
        for kind, item in entries:
            emit(kind, item, "results", kind)
        if conflicts:
            raw = dict(document)
            if not (_text(raw.get("id")) or _text(raw.get("runId"))):
                if job := _text(raw.get("job_id")):
                    raw["id"] = job
            if not _text(raw.get("caseId")):
                raw["caseId"] = _text(raw.get("case")) or _text(raw.get("label"))
            raw.setdefault("date", document.get("date"))
            for kind, left, right in conflicts:
                if alias_conflicts is not None:
                    alias_conflicts.append({
                        "raw_run": raw,
                        "source_declared": declared,
                        "default_source": "legacy-validation-json",
                        "result_kind": kind,
                        "values": (left, right),
                        "where": {
                            "validationIndex": index,
                            "group": "results",
                            "itemIndex": kind,
                            "kind": kind,
                        },
                    })
                else:
                    emit(kind, left, "results", kind)
                    emit(kind, right, "results", kind)
        return candidates
    has_arrays = False
    for group, kind in (
        ("two_d", "fem2d"), ("three_d", "fem3d"), ("maxwell", "fem3d"),
        ("thermal", "thermal"), ("intermediate_equivalent_jobs", "thermal"),
        ("coils", "measurement"),
    ):
        items = document.get(group)
        if isinstance(items, list):
            has_arrays = True
            for i, item in enumerate(items):
                emit(kind, item, group, i)
    if not has_arrays:
        emit("validation", document)
    return candidates


def convert_legacy_payload(
    *, project_id: str, project_name: str,
    runs: Sequence[Any] = (), validation_documents: Sequence[Any] = (),
) -> dict[str, Any]:
    """Convert caller-owned legacy objects into a dry-run-ready import payload.

    ``validation_documents`` may contain raw JSON objects or wrappers of the form
    ``{"source": "measured|simulation|unknown", "payload": {...}}``. Only an
    explicitly declared measured source is forced to validation; all generated
    records otherwise use ``trainingUse='none'``. Project identity is mandatory.
    """
    pid, pname = _text(project_id), _text(project_name)
    if not pid or not pname:
        raise MigrationError("project_id and project_name must be explicitly supplied")
    if not isinstance(runs, Sequence) or isinstance(runs, (str, bytes)):
        raise MigrationError("runs must be a sequence")
    if not isinstance(validation_documents, Sequence) or isinstance(validation_documents, (str, bytes)):
        raise MigrationError("validation_documents must be a sequence")

    report: dict[str, Any] = {"converted": [], "skipped": [], "rebuilt": [], "conflicts": [], "warnings": []}
    chosen: dict[tuple[str, str], tuple[dict[str, Any], dict[str, Any]]] = {}
    conflicted: set[tuple[str, str]] = set()

    def add(record: dict[str, Any], detail: dict[str, Any]) -> None:
        source_key = str(record["source"]["id"]).casefold()
        identity = (source_key, record["runId"])
        if identity in conflicted:
            report["skipped"].append({**detail, "reason": "identity-already-conflicted"})
            return
        previous = chosen.get(identity)
        if previous is None:
            chosen[identity] = (record, detail)
            return
        if _fingerprint(previous[0]) == _fingerprint(record):
            report["skipped"].append({**detail, "reason": "duplicate-identical", "keptRunId": record["runId"]})
            return
        chosen.pop(identity, None)
        conflicted.add(identity)
        report["conflicts"].append({"sourceKey": source_key, "runId": record["runId"], "reason": "same identity has different legacy content; excluded from payload"})

    def mark_alias_conflict(
        *, raw_run: Mapping[str, Any], source_declared: Any, default_source: str,
        result_kind: str, values: Sequence[Any], where: Mapping[str, Any],
    ) -> None:
        run_id, _ = _stable_run_id(raw_run)
        source, _ = _result_source(
            raw_run=raw_run, source_declared=source_declared,
            default_source=default_source, result_kind=result_kind, values=values,
        )
        source_key = str(source["id"]).casefold()
        identity = (source_key, run_id)
        if identity in conflicted:
            return
        chosen.pop(identity, None)
        conflicted.add(identity)
        report["conflicts"].append({
            "sourceKey": source_key,
            "runId": run_id,
            "reason": "fem and fem2d contain different legacy content; excluded from payload",
            **dict(where),
        })

    for run_index, run in enumerate(runs):
        if not isinstance(run, Mapping):
            report["skipped"].append({"runIndex": run_index, "reason": "run-is-not-object"})
            continue
        declared_project = _text(run.get("projectId"))
        if declared_project is not None and declared_project != pid:
            report["skipped"].append({"runIndex": run_index, "reason": "project-id-mismatch"})
            continue
        results = run.get("results")
        if not isinstance(results, Mapping):
            report["skipped"].append({"runIndex": run_index, "reason": "missing-results-object"})
            continue
        entries, alias_conflicts = _canonical_results(results)
        for kind, result in entries:
            if not isinstance(result, Mapping):
                report["skipped"].append({"runIndex": run_index, "kind": kind, "reason": "result-is-not-object"})
                continue
            try:
                record, detail = _candidate_from_result(
                    project_id=pid, project_name=pname, raw_run=run, result=result,
                    result_kind=kind, source_declared=run.get("source"), default_source="legacy-run",
                )
            except MigrationError as exc:
                report["skipped"].append({"runIndex": run_index, "kind": kind, "reason": str(exc)})
                continue
            detail["runIndex"] = run_index
            add(record, detail)
        for kind, left, right in alias_conflicts:
            mark_alias_conflict(
                raw_run=run, source_declared=run.get("source"), default_source="legacy-run",
                result_kind=kind, values=(left, right),
                where={"runIndex": run_index, "kind": kind},
            )


    for index, document in enumerate(validation_documents):
        pending_conflicts: list[dict[str, Any]] = []
        try:
            for record, detail in _validation_candidates(
                project_id=pid, project_name=pname, entry=document, index=index,
                skipped=report["skipped"], alias_conflicts=pending_conflicts,
            ):
                add(record, detail)
        except MigrationError as exc:
            report["skipped"].append({"validationIndex": index, "reason": str(exc)})
        for conflict in pending_conflicts:
            mark_alias_conflict(**conflict)

    records = []
    for identity, (record, detail) in sorted(chosen.items()):
        records.append(record)
        report["converted"].append(detail)
        if record["inputRebuilt"]:
            report["rebuilt"].append({"runId": record["runId"], "sourceKey": identity[0], "fields": list(record["rebuiltFields"]), "inputPresent": record["input"] is not None})

    payload = {
        "kind": EXPORT_KIND,
        "schemaVersion": SCHEMA_VERSION,
        "exportedAt": _STABLE_FALLBACK_TIME,
        "projects": [{"projectId": pid, "projectName": pname, "records": records}],
    }
    report["summary"] = {
        "converted": len(records),
        "skipped": len(report["skipped"]),
        "rebuilt": len(report["rebuilt"]),
        "conflicts": len(report["conflicts"]),
        "projectId": pid,
    }
    return {"payload": payload, "report": report}


_PROJECT_ID_UNSET = object()


def _strict_project_id(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _project_claim(obj: Any) -> tuple[bool, str | None]:
    """Return (declared, normalized claim); absent/null is not a declaration."""
    if not isinstance(obj, Mapping):
        return False, None
    raw = obj.get("projectId")
    if raw is None:
        return False, None
    return True, _strict_project_id(raw)


def convert_project_history(
    project: Mapping[str, Any],
    expected_project_id: Any = None,
    *,
    project_id: Any = _PROJECT_ID_UNSET,
) -> dict[str, Any]:
    """Strictly convert one complete identified project's history in memory.

    Unlike ``convert_legacy_payload``, ownership is never assumed from the
    caller's project id alone: the project's top-level ``projectId`` must be a
    valid non-empty string matching the expected id, and every result must have
    a matching explicit ``projectId`` on either its run or that result itself.
    No declaration is skipped for review; any conflicting declaration rejects
    that result. Sibling results cannot lend their claim to one another.
    """
    if project_id is not _PROJECT_ID_UNSET:
        if expected_project_id is not None:
            raise MigrationError("expected_project_id and project_id cannot both be supplied")
        expected_project_id = project_id
    if not isinstance(project, Mapping):
        raise MigrationError("project must be an object")
    top_pid = _strict_project_id(project.get("projectId"))
    if top_pid is None:
        raise MigrationError("project.projectId must be a non-empty string")
    pid = _strict_project_id(expected_project_id)
    if pid is None:
        raise MigrationError("expected_project_id must be a non-empty string")
    if top_pid != pid:
        raise MigrationError("project-id-mismatch")
    runs = project.get("runs")
    if runs is None:
        runs = ()
    if not isinstance(runs, Sequence) or isinstance(runs, (str, bytes)):
        raise MigrationError("project.runs must be a sequence")
    pname = _text(project.get("project")) or _text(project.get("name")) or pid

    report: dict[str, Any] = {"converted": [], "skipped": [], "rebuilt": [], "conflicts": [], "warnings": []}
    chosen: dict[tuple[str, str], tuple[dict[str, Any], dict[str, Any]]] = {}
    conflicted: set[tuple[str, str]] = set()

    def add(record: dict[str, Any], detail: dict[str, Any]) -> None:
        source_key = str(record["source"]["id"]).casefold()
        identity = (source_key, record["runId"])
        if identity in conflicted:
            report["skipped"].append({**detail, "reason": "identity-already-conflicted"})
            return
        previous = chosen.get(identity)
        if previous is None:
            chosen[identity] = (record, detail)
            return
        if _fingerprint(previous[0]) == _fingerprint(record):
            report["skipped"].append({**detail, "reason": "duplicate-identical", "keptRunId": record["runId"]})
            return
        chosen.pop(identity, None)
        conflicted.add(identity)
        report["conflicts"].append({"sourceKey": source_key, "runId": record["runId"], "reason": "same identity has different legacy content; excluded from payload"})

    def mark_alias_conflict(
        *, raw_run: Mapping[str, Any], source_declared: Any, default_source: str,
        result_kind: str, values: Sequence[Any], where: Mapping[str, Any],
    ) -> None:
        run_id, _ = _stable_run_id(raw_run)
        source, _ = _result_source(
            raw_run=raw_run, source_declared=source_declared,
            default_source=default_source, result_kind=result_kind, values=values,
        )
        source_key = str(source["id"]).casefold()
        identity = (source_key, run_id)
        if identity in conflicted:
            return
        chosen.pop(identity, None)
        conflicted.add(identity)
        report["conflicts"].append({
            "sourceKey": source_key,
            "runId": run_id,
            "reason": "fem and fem2d contain different legacy content; excluded from payload",
            **dict(where),
        })

    for run_index, run in enumerate(runs):
        if not isinstance(run, Mapping):
            report["skipped"].append({"runIndex": run_index, "reason": "run-is-not-object"})
            continue
        results = run.get("results")
        if not isinstance(results, Mapping):
            report["skipped"].append({"runIndex": run_index, "reason": "missing-results-object"})
            continue
        entries, alias_conflicts = _canonical_results(results)
        run_declared, run_claim = _project_claim(run)
        run_conflict = run_declared and run_claim != pid
        for kind, result in entries:
            if not isinstance(result, Mapping):
                report["skipped"].append({"runIndex": run_index, "kind": kind, "reason": "result-is-not-object"})
                continue
            result_declared, result_claim = _project_claim(result)
            result_conflict = result_declared and result_claim != pid
            if run_conflict or result_conflict:
                report["skipped"].append({"runIndex": run_index, "kind": kind, "reason": "project-id-mismatch"})
                continue
            if not (run_declared or result_declared):
                report["skipped"].append({"runIndex": run_index, "kind": kind, "reason": "project-id-missing"})
                continue
            try:
                record, detail = _candidate_from_result(
                    project_id=pid, project_name=pname, raw_run=run, result=result,
                    result_kind=kind, source_declared=run.get("source"), default_source="legacy-run",
                )
            except MigrationError as exc:
                report["skipped"].append({"runIndex": run_index, "kind": kind, "reason": str(exc)})
                continue
            detail["runIndex"] = run_index
            add(record, detail)
        for kind, left, right in alias_conflicts:
            side_declared = []
            side_conflict = False
            for value in (left, right):
                declared, claim = _project_claim(value)
                side_declared.append(declared)
                if declared and claim != pid:
                    side_conflict = True
            if run_conflict or side_conflict:
                report["skipped"].append({"runIndex": run_index, "kind": kind, "reason": "project-id-mismatch"})
                continue
            if not (run_declared or all(side_declared)):
                report["skipped"].append({"runIndex": run_index, "kind": kind, "reason": "project-id-missing"})
                continue
            mark_alias_conflict(
                raw_run=run, source_declared=run.get("source"), default_source="legacy-run",
                result_kind=kind, values=(left, right),
                where={"runIndex": run_index, "kind": kind},
            )

    records = []
    for identity, (record, detail) in sorted(chosen.items()):
        records.append(record)
        report["converted"].append(detail)
        if record["inputRebuilt"]:
            report["rebuilt"].append({"runId": record["runId"], "sourceKey": identity[0], "fields": list(record["rebuiltFields"]), "inputPresent": record["input"] is not None})

    payload = {
        "kind": EXPORT_KIND,
        "schemaVersion": SCHEMA_VERSION,
        "exportedAt": _STABLE_FALLBACK_TIME,
        "projects": [{"projectId": pid, "projectName": pname, "records": records}],
    }
    report["summary"] = {
        "converted": len(records),
        "skipped": len(report["skipped"]),
        "rebuilt": len(report["rebuilt"]),
        "conflicts": len(report["conflicts"]),
        "projectId": pid,
    }
    return {"payload": payload, "report": report}


__all__ = ["MIGRATION_KIND", "MigrationError", "convert_legacy_payload", "convert_project_history"]
