# -*- coding: utf-8 -*-
"""Explicit submit/complete adapter over the B5 ``DataPool`` lifecycle.

``wpt_pool_intake`` is a thin, read-nothing adapter for simulation sources
(``fem2d`` / ``fem3d`` / ``thermal``).  It never reads the current form, a
file or the environment: every call receives explicit project/run/source
values and an explicit input snapshot.

Flow::

    submission = submit_run(pool, project_id=..., run_id=..., source="fem2d",
                            input=input_snapshot, analytic=analytic,
                            formula_version=formula_version)
    record = complete_run(pool, submission, bridge_status=final_status,
                          worker_result=worker_result)

``submit_run`` freezes the input snapshot plus analytic evidence and formula
version at submission time and refuses a second, different input for the same
identity.  ``complete_run`` only admits a draft when the bridge final status is
``done``, the worker result has ``ok is True`` (strict bool) and there is no
error/cancelled marker.  Convergence is never the success criterion.  The
first release never marks any record as training data.
"""
from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from wpt_data_pool import DataPool, DataPoolError, Submission

INTAKE_KIND = "wpt-data-pool-intake"
INTAKE_SOURCES = ("fem2d", "fem3d", "thermal")
_SOURCE_LABEL_FIELDS = ("id", "type", "kind", "source", "name")


class IntakeError(ValueError):
    """Invalid intake request or contract violation."""


class IntakeRejected(IntakeError):
    """Bridge final state / worker result did not pass the completion gate."""

    def __init__(self, reasons: Sequence[str]) -> None:
        self.reasons = list(reasons)
        super().__init__("; ".join(self.reasons) if self.reasons else "intake rejected")


__all__ = [
    "INTAKE_KIND",
    "INTAKE_SOURCES",
    "IntakeError",
    "IntakeRejected",
    "classify_outcome",
    "complete_run",
    "normalize_source",
    "submit_run",
]


_FAILURE_FLAG_FIELDS = (
    "error",
    "errors",
    "cancelled",
    "canceled",
    "cancelNote",
    "cancel_note",
)


def _json_copy(value: Any, field: str) -> Any:
    """Return a detached finite-JSON copy, rejecting NaN/Infinity/non-JSON."""

    try:
        text = json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        )
        return json.loads(text)
    except (TypeError, ValueError, OverflowError) as exc:
        raise IntakeError("%s 必须是可序列化的有限 JSON 值：%s" % (field, exc)) from exc


def _canonical(value: Any) -> str:
    try:
        return json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
    except (TypeError, ValueError, OverflowError) as exc:
        raise IntakeError("值必须是可序列化的有限 JSON：%s" % exc) from exc


def _text_id(value: Any, field: str, *, required: bool = True) -> str | None:
    if value is None:
        if required:
            raise IntakeError("%s 不能为空" % field)
        return None
    if not isinstance(value, str):
        raise IntakeError("%s 必须是字符串" % field)
    text = value.strip()
    if not text:
        if required:
            raise IntakeError("%s 不能为空" % field)
        return None
    return text


def _flag_is_set(value: Any) -> bool:
    """True when a failure/cancel marker carries any real value."""

    if value is None or value is False:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple, dict, set, frozenset)):
        return len(value) > 0
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return bool(value)


def normalize_source(source: Any) -> dict[str, Any]:
    """Normalize an explicit simulation source to a canonical mapping.

    Only ``fem2d`` / ``fem3d`` / ``thermal`` are accepted.  Strings are
    lower-cased.  A mapping must carry at least one recognised label among
    ``id`` / ``type`` / ``kind`` / ``source`` / ``name`` and every non-empty
    label must agree; extra provenance keys are preserved verbatim.  The
    canonical id is always written so ``DataPool`` de-duplicates on the
    normalized source, never on a guess from a project name.
    """

    if isinstance(source, str):
        text = source.strip().casefold()
        if not text:
            raise IntakeError("source 不能为空")
        if text not in INTAKE_SOURCES:
            raise IntakeError(
                "source 必须是 %s 之一：%r" % ("、".join(INTAKE_SOURCES), source)
            )
        return {"id": text, "type": text}
    if isinstance(source, Mapping):
        clone = _json_copy(dict(source), "source")
        if not clone:
            raise IntakeError("source 不能为空对象")
        if clone.get("isMeasurement") is True:
            raise IntakeError("仿真来源不能标记为实测")
        labels: list[str] = []
        for field in _SOURCE_LABEL_FIELDS:
            item = clone.get(field)
            if item is None:
                continue
            if not isinstance(item, str) or not item.strip():
                raise IntakeError("source.%s 必须是非空字符串" % field)
            labels.append(item.strip().casefold())
        if not labels:
            raise IntakeError(
                "source 需要显式给出 %s 之一" % "/".join(_SOURCE_LABEL_FIELDS)
            )
        distinct = sorted(set(labels))
        if len(distinct) > 1:
            raise IntakeError("source 标签互相冲突：%s" % ", ".join(distinct))
        canonical = distinct[0]
        if canonical not in INTAKE_SOURCES:
            raise IntakeError(
                "source 必须是 %s 之一：%r" % ("、".join(INTAKE_SOURCES), canonical)
            )
        clone["id"] = canonical
        if clone.get("type") is None:
            clone["type"] = canonical
        return clone
    raise IntakeError("source 必须是字符串或对象")


def _require_pool(pool: Any) -> DataPool:
    if not isinstance(pool, DataPool):
        raise IntakeError("pool 必须是 wpt_data_pool.DataPool 实例")
    return pool


def submit_run(
    pool: DataPool,
    *,
    project_id: str,
    run_id: str,
    source: Any,
    input: Any,
    project_name: str | None = None,
    case_id: str | None = None,
    analytic: Any = None,
    formula_version: str | None = None,
    tags: Sequence[str] | None = None,
    sample_id: str | None = None,
) -> Submission:
    """Freeze the input, analytic evidence and formula version for one run.

    ``project_id`` and ``run_id`` must be supplied explicitly; the adapter
    never reads the current form, a project file or the environment.  The
    call goes through ``DataPool.submit`` with ``training_use="none"`` so the
    first release never marks a record for training.  Replaying the same
    identity with the same input/evidence returns the frozen handle
    (``replayed=True``); replaying it with different evidence is refused.
    """

    owner = _require_pool(pool)
    pid = _text_id(project_id, "projectId")
    rid = _text_id(run_id, "runId")
    normalized = normalize_source(source)
    if input is None or not isinstance(input, Mapping):
        raise IntakeError("input 必须是提交时的对象快照")
    input_clone = _json_copy(dict(input), "input")
    if not isinstance(input_clone, Mapping):
        raise IntakeError("input 必须是提交时的对象快照")
    analytic_clone = _json_copy(analytic, "analytic")
    if formula_version is not None and not isinstance(formula_version, str):
        raise IntakeError("formulaVersion 必须是字符串或 null")
    if tags is not None and (
        isinstance(tags, (str, bytes, bytearray)) or not isinstance(tags, Sequence)
    ):
        raise IntakeError("tags 必须是字符串列表")
    try:
        submission = owner.submit(
            input_clone,
            project_id=pid,
            project_name=project_name,
            case_id=case_id,
            run_id=rid,
            source=normalized,
            tags=list(tags) if tags is not None else None,
            training_use="none",
            sample_id=sample_id,
            analytic=analytic_clone,
            formula_version=formula_version,
        )
    except DataPoolError as exc:
        raise IntakeError(str(exc)) from exc

    if submission.project_id != pid or submission.run_id != rid:
        raise IntakeError("提交句柄的工程或运行标识与请求不一致")
    if submission.source_key != normalized["id"].casefold():
        raise IntakeError("提交句柄的来源与请求不一致")
    if _canonical(submission.input) != _canonical(input_clone):
        raise IntakeError("同一身份已冻结的 input 与本次提交不一致，拒绝静默覆盖")
    if _canonical(submission.analytic) != _canonical(analytic_clone):
        raise IntakeError("同一身份已冻结的 analytic 与本次提交不一致")
    if submission.formula_version != formula_version:
        raise IntakeError("同一身份已冻结的 formulaVersion 与本次提交不一致")
    if sample_id is not None and submission.sample_id not in (None, sample_id):
        raise IntakeError("同一身份已冻结的 sampleId 与本次提交不一致")
    if submission.training_use != "none" or submission.training_eligible:
        raise IntakeError("首版 intake 不训练，提交句柄的 training 标记异常")
    return submission


def _marker_reasons(label: str, payload: Mapping[str, Any]) -> list[str]:
    reasons: list[str] = []
    for field in _FAILURE_FLAG_FIELDS:
        if field in payload and _flag_is_set(payload.get(field)):
            reasons.append("%s 含失败/取消标记 %s" % (label, field))
    return reasons


def classify_outcome(bridge_status: Any, worker_result: Any) -> dict[str, Any]:
    """Decide whether a completed worker result may enter a draft record.

    Success is exactly ``bridge_status["status"] == "done"`` and
    ``worker_result["ok"] is True`` (strict bool) with no error/cancelled
    marker on either object.  ``converged``/``convergence`` is never treated
    as a success signal: a solver that stopped without ``ok is True`` is a
    failure.  A bridge ``result`` that disagrees with the supplied worker
    result is refused.
    """

    reasons: list[str] = []
    if not isinstance(bridge_status, Mapping):
        raise IntakeError("bridge_status 必须是对象")
    if not isinstance(worker_result, Mapping):
        raise IntakeError("worker_result 必须是对象")

    status = bridge_status.get("status")
    if not isinstance(status, str) or status != "done":
        reasons.append("桥接最终状态不是 done：%r" % (status,))
    reasons.extend(_marker_reasons("bridge_status", bridge_status))

    if worker_result.get("ok") is not True:
        reasons.append(
            "worker_result.ok 必须严格为 True（得到 %r）" % (worker_result.get("ok"),)
        )
    reasons.extend(_marker_reasons("worker_result", worker_result))

    if "result" in bridge_status and bridge_status.get("result") is not None:
        try:
            bridge_result_canon = _canonical(bridge_status.get("result"))
            worker_canon = _canonical(worker_result)
        except IntakeError:
            reasons.append("桥接或 worker 结果不是有限 JSON")
        else:
            if bridge_result_canon != worker_canon:
                reasons.append("bridge_status.result 与传入 worker_result 不一致")

    return {
        "accepted": not reasons,
        "reasons": reasons,
        "bridgeStatus": status,
        "workerOk": worker_result.get("ok"),
        "converged": worker_result.get("converged"),
    }


def _verify_identity(frozen: Submission, *claims: Mapping[str, Any]) -> None:
    """Validate every explicit identity, including conflicting aliases, before any write."""
    if frozen.training_use != "none" or frozen.training_eligible:
        raise IntakeRejected(["不能以仿真草稿覆盖训练或验证记录"])
    fields = {
        "projectId": frozen.project_id, "project_id": frozen.project_id,
        "runId": frozen.run_id, "run_id": frozen.run_id,
        "caseId": frozen.case_id, "case_id": frozen.case_id,
        "submissionId": frozen.submission_id, "submission_id": frozen.submission_id,
    }
    for claim in ({"source": frozen.source}, *claims):
        for field, expected in fields.items():
            if field in claim and claim[field] != expected:
                raise IntakeRejected([f"{field} 与已保存的提交身份不符"])
        for field in ("source", "sourceKey", "source_key"):
            if field not in claim:
                continue
            try:
                source = normalize_source(claim[field])["id"]
            except IntakeError as exc:
                raise IntakeRejected([str(exc)]) from exc
            if source != frozen.source_key:
                raise IntakeRejected([f"{field} 与已保存的仿真来源不符"])


def complete_run(
    pool: DataPool,
    submission: Submission | Mapping[str, Any] | str,
    bridge_status: Any,
    worker_result: Any,
) -> dict[str, Any]:
    """Admit a draft record only for an unambiguous successful outcome.

    The call receives only the submission handle plus the bridge final
    status and the complete worker result.  It never accepts input,
    analytic, formula version or quality overrides: those stay frozen at
    submission time.  A rejected outcome leaves the pending submission in
    place so a corrected result can still be completed later.
    """

    owner = _require_pool(pool)
    if not isinstance(bridge_status, Mapping) or not isinstance(worker_result, Mapping):
        raise IntakeError("桥接状态和 worker 结果必须是对象")
    status = _json_copy(dict(bridge_status), "bridge_status")
    result = _json_copy(dict(worker_result), "worker_result")
    verdict = classify_outcome(status, result)
    if not verdict["accepted"]:
        raise IntakeRejected(verdict["reasons"])
    # DataPool errors (e.g. LockedRecordError) propagate unchanged so the
    # caller can tell a locked/storage problem from an invalid request.
    handle = submission.to_dict() if isinstance(submission, Submission) else submission
    if isinstance(handle, Mapping):
        handle = _json_copy(dict(handle), "submission")
    claims = handle if isinstance(handle, Mapping) else {}
    return owner.complete(
        handle, result, training_use="none",
        validate_submission=lambda frozen: _verify_identity(frozen, claims, status, result),
    )
