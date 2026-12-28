# -*- coding: utf-8 -*-
"""In-process, thread-safe job binding adapter over ``wpt_pool_intake``.

A trusted submit mints a unique ``job_id`` and binds it to the frozen
``Submission`` produced by ``submit_run``.  Legacy worker callbacks that do
not echo any identity can then be routed purely by ``job_id`` -- never by the
page's current project.  The adapter is intentionally process-local: the
binding table lives only in this ``JobBook`` instance, so after a process
restart every old ``job_id`` is unknown and rejected.

Terminal states are sticky.  ``succeeded`` accepts only an identical replay
(idempotent); a cancelled/failed job refuses a later success; and a terminal
identity cannot be bound again ("resurrection").
"""
from __future__ import annotations

import json
import threading
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from wpt_data_pool import DataPool, Submission
from wpt_pool_intake import (
    INTAKE_SOURCES,
    IntakeError,
    IntakeRejected,
    classify_outcome,
    complete_run,
    normalize_source,
    submit_run,
)

JOB_KIND = "wpt-data-pool-job-binding"

_STATE_PENDING = "pending"
_STATE_SUCCEEDED = "succeeded"
_STATE_FAILED = "failed"
_STATE_CANCELLED = "cancelled"
_TERMINAL_STATES = frozenset({_STATE_SUCCEEDED, _STATE_FAILED, _STATE_CANCELLED})
_NON_TERMINAL_STATUSES = frozenset({"queued", "running", "pending", "submitted", "started"})
_CANCELLED_STATUSES = frozenset({"cancelled", "canceled"})
_FAILED_STATUSES = frozenset(
    {"failed", "failure", "error", "errored", "aborted", "timeout", "timedout", "timed_out", "fatal"}
)

__all__ = [
    "JOB_KIND",
    "JobBinding",
    "JobBook",
    "JobConflictError",
    "JobError",
    "JobIdentityError",
    "JobNotTerminalError",
    "JobTerminalError",
    "UnknownJobError",
]


class JobError(ValueError):
    """Base error for the job binding adapter."""


class UnknownJobError(JobError):
    """The job_id is not bound in this process (e.g. after a restart)."""


class JobConflictError(JobError):
    """Binding conflict: duplicate job_id or a different identity for a job."""


class JobIdentityError(JobError):
    """An explicit identity claim does not match the frozen binding."""


class JobTerminalError(JobError):
    """The job already reached a terminal state (late success / resurrection)."""


class JobNotTerminalError(JobError):
    """The bridge status is still non-terminal; the job stays pending."""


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


@dataclass(frozen=True)
class JobBinding:
    """Immutable snapshot of one job binding returned to the caller."""

    job_id: str
    submission_id: str
    project_id: str
    run_id: str
    source_key: str
    state: str
    replayed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "jobId": self.job_id,
            "submissionId": self.submission_id,
            "projectId": self.project_id,
            "runId": self.run_id,
            "sourceKey": self.source_key,
            "state": self.state,
            "replayed": self.replayed,
        }


@dataclass
class _Job:
    job_id: str
    submission: Submission
    state: str = _STATE_PENDING
    result_canon: str | None = None
    accepted_status: dict[str, Any] | None = None
    reasons: list[str] = field(default_factory=list)
    record: dict[str, Any] | None = None


_IDENTITY_ALIASES = {
    "projectId": "project_id",
    "project_id": "project_id",
    "runId": "run_id",
    "run_id": "run_id",
    "caseId": "case_id",
    "case_id": "case_id",
    "submissionId": "submission_id",
    "submission_id": "submission_id",
}
_SOURCE_CLAIM_FIELDS = ("source", "sourceKey", "source_key")
_CANCEL_FIELDS = ("cancelled", "canceled", "cancelNote", "cancel_note")


def _truthy(value: Any) -> bool:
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


def _has_cancel_marker(*payloads: Mapping[str, Any]) -> bool:
    for payload in payloads:
        if not isinstance(payload, Mapping):
            continue
        for field in _CANCEL_FIELDS:
            if field in payload and _truthy(payload.get(field)):
                return True
    return False


def _check_identity(
    submission: Submission, *claims: Any, job_id: str | None = None
) -> None:
    """Reject any explicit identity echo that disagrees with the frozen binding."""

    for claim in claims:
        if not isinstance(claim, Mapping):
            continue
        if job_id is not None:
            for field in ("jobId", "job_id"):
                if field in claim and claim[field] != job_id:
                    raise JobIdentityError("%s 与已绑定的作业身份不符" % field)
        for field, attr in _IDENTITY_ALIASES.items():
            if field in claim and claim[field] != getattr(submission, attr):
                raise JobIdentityError(
                    "%s 与已绑定的提交身份不符" % field
                )
        for field in _SOURCE_CLAIM_FIELDS:
            if field not in claim:
                continue
            try:
                canonical = normalize_source(claim[field])["id"]
            except IntakeError as exc:
                raise JobIdentityError(str(exc)) from exc
            if canonical != submission.source_key:
                raise JobIdentityError("%s 与已绑定的仿真来源不符" % field)


class JobBook:
    """Thread-safe, process-local table binding ``job_id`` to a frozen submission.

    All mutations (``bind`` / ``route``) take one re-entrant lock, so a racing
    duplicate result can only ever be applied once; the loser sees the stored
    terminal state and replays idempotently.  The book never reads
    ``pool.current_project_id`` -- routing goes purely by ``job_id``.
    """

    def __init__(self, pool: DataPool) -> None:
        if not isinstance(pool, DataPool):
            raise JobError("pool 必须是 wpt_data_pool.DataPool 实例")
        self.pool = pool
        self._lock = threading.RLock()
        self._jobs: dict[str, _Job] = {}
        self._by_submission: dict[str, str] = {}
        self._by_identity: dict[tuple[str, str, str], str] = {}

    @staticmethod
    def _new_job_id() -> str:
        return "job-" + uuid.uuid4().hex

    def bind(self, submission: Submission, *, job_id: str | None = None) -> JobBinding:
        """Bind a trusted ``submit_run`` handle to a unique ``job_id``."""

        if not isinstance(submission, Submission):
            raise JobError("bind 只接受 submit_run 返回的 Submission 句柄")
        if submission.training_use != "none" or submission.training_eligible:
            raise JobError("作业绑定只接受不训练的仿真提交")
        if submission.source_key not in INTAKE_SOURCES:
            raise JobError("作业绑定只接受仿真来源：%r" % (submission.source_key,))
        if submission.state == "completed":
            raise JobTerminalError("该提交已完成，不能重新绑定复活为待办作业")
        if job_id is not None:
            if not isinstance(job_id, str) or not job_id.strip():
                raise JobError("job_id 必须是非空字符串")
            job_id = job_id.strip()
        identity = (submission.project_id, submission.source_key, submission.run_id)
        with self._lock:
            existing_id = self._by_submission.get(submission.submission_id)
            if existing_id is not None:
                existing = self._jobs[existing_id]
                if job_id is not None and job_id != existing_id:
                    raise JobConflictError("该提交已绑定到其他 job_id")
                if existing.state in _TERMINAL_STATES:
                    raise JobTerminalError("作业已终态，拒绝重复绑定复活")
                return self._snapshot(existing, replayed=True)
            if job_id is None:
                job_id = self._new_job_id()
                while job_id in self._jobs:
                    job_id = self._new_job_id()
            if job_id in self._jobs:
                raise JobConflictError("job_id 已被其他提交占用")
            if identity in self._by_identity:
                raise JobConflictError("同一 run/source 已绑定到其他作业")
            job = _Job(job_id=job_id, submission=submission)
            self._jobs[job_id] = job
            self._by_submission[submission.submission_id] = job_id
            self._by_identity[identity] = job_id
            return self._snapshot(job, replayed=False)

    def submit(self, **kwargs: Any) -> JobBinding:
        """Trusted submit: ``submit_run`` then bind to a fresh ``job_id``."""

        submission = submit_run(self.pool, **kwargs)
        return self.bind(submission)

    @staticmethod
    def _snapshot(job: _Job, *, replayed: bool) -> JobBinding:
        return JobBinding(
            job_id=job.job_id,
            submission_id=job.submission.submission_id,
            project_id=job.submission.project_id,
            run_id=job.submission.run_id,
            source_key=job.submission.source_key,
            state=job.state,
            replayed=replayed,
        )

    def binding(self, job_id: str) -> JobBinding:
        with self._lock:
            return self._snapshot(self._require_job(job_id), replayed=False)

    def state(self, job_id: str) -> str:
        with self._lock:
            return self._require_job(job_id).state

    def bindings(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                self._snapshot(job, replayed=False).to_dict()
                for job in sorted(self._jobs.values(), key=lambda j: j.job_id)
            ]

    def _require_job(self, job_id: str) -> _Job:
        if not isinstance(job_id, str) or not job_id.strip():
            raise JobError("job_id 必须是非空字符串")
        job = self._jobs.get(job_id)
        if job is None:
            raise UnknownJobError("未知 job_id：%r" % (job_id,))
        return job

    def route(
        self,
        job_id: str,
        bridge_status: Any,
        worker_result: Any,
    ) -> dict[str, Any]:
        """Route a legacy (identity-less) worker result to its bound job."""

        with self._lock:
            job = self._require_job(job_id)
            if not isinstance(bridge_status, Mapping):
                raise IntakeError("桥接状态必须是对象")
            # 真实 bridge 的 _job_status 用顶层 ``id`` 回显任务号（3D 与热同形）。
            # 带 id 就必须等于已绑定的 job_id；id 与 jobId/job_id 同时出现则逐一核对。
            if "id" in bridge_status and bridge_status["id"] != job.job_id:
                raise JobIdentityError("id 与已绑定的作业身份不符")
            _check_identity(
                job.submission, bridge_status, worker_result, job_id=job.job_id
            )
            # bridge_status.result 若为对象，其中显式 jobId 及工程/运行/来源归属
            # 也必须在落任何终态前核对；结果里的业务 id 不作为任务号。
            nested_result = bridge_status.get("result")
            if isinstance(nested_result, Mapping):
                _check_identity(job.submission, nested_result, job_id=job.job_id)
            status_value = bridge_status.get("status")
            # 取消/失败可能没有结果体（None），仍然必须落终态，否则迟到成功
            # 会被当成第一个成功结果写入。
            cancel_requested = status_value in _CANCELLED_STATUSES or _has_cancel_marker(
                bridge_status, worker_result
            )

            if job.state == _STATE_SUCCEEDED:
                if not isinstance(worker_result, Mapping):
                    raise JobTerminalError("作业已成功，拒绝缺少结果体的重放")
                verdict = classify_outcome(bridge_status, worker_result)
                if not verdict["accepted"]:
                    raise JobTerminalError("作业已成功，拒绝以非成功终态改写")
                if _canonical(worker_result) != job.result_canon:
                    raise JobTerminalError("作业已成功，拒绝不同结果重放")
                # Re-run the idempotent complete so the caller sees the latest
                # record (e.g. after an external lock), not a stale copy.
                fresh = complete_run(self.pool, job.submission, bridge_status, worker_result)
                job.record = fresh
                return fresh
            if job.state in (_STATE_FAILED, _STATE_CANCELLED):
                raise JobTerminalError(
                    "作业已终态 %s，拒绝迟到的成功或重复终态" % job.state
                )
            if cancel_requested:
                # 取消优先：即使桥接状态还写着 running，明确取消标记也先落终态。
                job.state = _STATE_CANCELLED
                job.reasons = ["桥接状态或结果带明确取消标记：status=%r" % (status_value,)]
                raise IntakeRejected(job.reasons)
            if status_value in _NON_TERMINAL_STATUSES:
                raise JobNotTerminalError("作业仍在进行：%r" % (status_value,))

            if not isinstance(worker_result, Mapping):
                if status_value in _FAILED_STATUSES:
                    # 明确失败且无结果体：落终态，迟到成功必须被拒。
                    job.state = _STATE_FAILED
                    job.reasons = ["桥接状态 %r 明确失败且没有 worker 结果体" % (status_value,)]
                    raise IntakeRejected(job.reasons)
                # 无结果体也不能确认为成功，但不构成明确失败：保持 pending 待补。
                raise IntakeRejected(["worker_result 缺失或不是对象，不能确认为成功"])
            verdict = classify_outcome(bridge_status, worker_result)
            if not verdict["accepted"]:
                job.state = _STATE_FAILED
                job.reasons = list(verdict["reasons"])
                raise IntakeRejected(verdict["reasons"])

            record = complete_run(self.pool, job.submission, bridge_status, worker_result)
            job.state = _STATE_SUCCEEDED
            job.result_canon = _canonical(worker_result)
            job.record = record
            return record

    def complete(self, job_id: str, bridge_status: Any, worker_result: Any) -> dict[str, Any]:
        """Alias for :meth:`route`."""

        return self.route(job_id, bridge_status, worker_result)
