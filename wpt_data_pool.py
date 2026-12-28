# -*- coding: utf-8 -*-
"""WPT Pad 数据池核心（schemaVersion=1）。

本模块只处理离线、可独立测试的数据层，不读取表单，也不读取任何既有用户
记录。调用方必须显式给出项目、运行和提交时输入；目录可由 ``WPT_DATA_DIR``
或构造参数指定。

磁盘布局（每个工程独立文件）::

    <data_dir>/data_pool/projects/<sha256(projectId)>.json
    <data_dir>/data_pool/backups/<sha256(projectId)>/rev-*.json

一次写入先落新版本备份，再以同目录临时文件 + ``os.replace`` 原子替换主文件。
主文件 JSON 损坏时自动从最近的有效备份恢复；未知 schemaVersion 明确拒绝，
不会静默回退到旧版本。

去重身份为 ``(projectId, source 标识, runId)``；工程名不参与身份判断。
``submit()`` 冻结提交时输入快照，``complete()`` 只接收结果及结果侧元数据，
不接收也不读取当前输入。相同身份重放更新同一条草稿记录，锁定的定稿记录拒绝
覆盖（相同内容重放仍返回原记录）。实测来源始终仅用于验证，不进入训练集。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

APP_NAME = "WPT Pad"
SCHEMA_VERSION = 1
POOL_KIND = "wpt-data-pool-project"
EXPORT_KIND = "wpt-data-pool-export"
SNAPSHOT_KIND = "wpt-data-pool-snapshot"
ALL_PROJECTS = "*"
METRIC_NAMES = ("L", "L_raw", "L2", "M", "k", "Rac", "params", "convergence")

_UNSET = object()
_PROJECT_KEY_RE = re.compile(r"^[0-9a-f]{64}$")
_BACKUP_NAME_RE = re.compile(r"^rev-(\d{8})-(.+)\.json$")
_LOCK_REGISTRY_LOCK = threading.Lock()
_LOCK_REGISTRY: dict[str, threading.RLock] = {}


class DataPoolError(Exception):
    """数据池基础异常。"""


class ValidationError(DataPoolError, ValueError):
    """调用参数或导入数据不符合 schema。"""


class SchemaVersionError(DataPoolError):
    """遇到当前实现不支持的 schemaVersion。"""


class CorruptionError(DataPoolError):
    """主文件及全部备份均无法解析，拒绝把损坏当作空池。"""


class RecordNotFoundError(DataPoolError, LookupError):
    """指定工程中不存在该 sampleId。"""


class LockedRecordError(DataPoolError):
    """试图用不同内容覆盖已锁定的定稿记录。"""


class SubmissionNotFoundError(DataPoolError, LookupError):
    """找不到提交令牌对应的待完成提交或已完成记录。"""


class ImportConflictError(DataPoolError):
    """on_conflict='error' 时发现同身份不同内容。"""


@dataclass(frozen=True)
class Submission:
    """提交时冻结的输入句柄；可安全跨 ``result`` 到达后使用。"""

    submission_id: str
    project_id: str
    project_name: str
    case_id: str | None
    run_id: str
    source: Any
    source_key: str
    input: Any
    input_origin: str
    input_rebuilt: bool
    rebuilt_fields: list[str]
    tags: list[str]
    training_use: str
    training_eligible: bool
    submitted_at: str
    state: str
    sample_id: str | None
    replayed: bool
    analytic: Any = None
    formula_version: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return _json_clone(
            {
                "submissionId": self.submission_id,
                "projectId": self.project_id,
                "projectName": self.project_name,
                "caseId": self.case_id,
                "runId": self.run_id,
                "source": self.source,
                "sourceKey": self.source_key,
                "input": self.input,
                "inputOrigin": self.input_origin,
                "inputRebuilt": self.input_rebuilt,
                "rebuiltFields": self.rebuilt_fields,
                "analytic": self.analytic,
                "formulaVersion": self.formula_version,
                "tags": self.tags,
                "trainingUse": self.training_use,
                "trainingEligible": self.training_eligible,
                "submittedAt": self.submitted_at,
                "state": self.state,
                "sampleId": self.sample_id,
                "replayed": self.replayed,
            },
            "submission",
        )


def _now_iso() -> str:
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def _expand_path(value: Any) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(str(value))))


def standard_data_dir() -> Path:
    """与既有工程库一致的默认生产数据目录；不会自动读取其中内容。"""

    return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / APP_NAME


def resolve_data_dir(explicit: Any = None) -> Path:
    if explicit is not None and str(explicit).strip():
        return _expand_path(explicit)
    env = os.environ.get("WPT_DATA_DIR")
    if env and env.strip():
        return _expand_path(env)
    return standard_data_dir()


def resolve_pool_dir(data_dir: Any = None, pool_dir: Any = None) -> Path:
    if pool_dir is not None and str(pool_dir).strip():
        return _expand_path(pool_dir)
    return resolve_data_dir(data_dir) / "data_pool"


def _reject_json_constant(token: str) -> None:
    raise ValueError("非标准 JSON 常量：%s" % token)


def _json_clone(value: Any, field: str) -> Any:
    try:
        text = json.dumps(
            value,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        )
        return json.loads(text, parse_constant=_reject_json_constant)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValidationError("%s 必须是可序列化的有限 JSON 值：%s" % (field, exc)) from exc


def _canonical_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _dump_bytes(value: Any) -> bytes:
    try:
        text = json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValidationError("数据池内容不是有限 JSON：%s" % exc) from exc
    return (text + "\n").encode("utf-8")


def _text_id(value: Any, field: str, *, required: bool = True) -> str | None:
    if value is None:
        if required:
            raise ValidationError("%s 不能为空" % field)
        return None
    if not isinstance(value, str):
        raise ValidationError("%s 必须是字符串" % field)
    text = value.strip()
    if not text:
        if required:
            raise ValidationError("%s 不能为空" % field)
        return None
    return text


def _project_name(value: Any, fallback: str) -> str:
    if value is None:
        return fallback
    if not isinstance(value, str) or not value.strip():
        raise ValidationError("projectName 必须是非空字符串")
    return value.strip()


def _normalize_tags(value: Any, field: str = "tags") -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, Sequence) or isinstance(value, (bytes, bytearray)):
        raise ValidationError("%s 必须是字符串列表" % field)
    result: list[str] = []
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ValidationError("%s 只能包含非空字符串" % field)
        text = item.strip()
        if text not in seen:
            seen.add(text)
            result.append(text)
    return result


def _source_key(source: Any) -> str:
    if isinstance(source, str):
        text = source.strip()
        if not text:
            raise ValidationError("source 不能为空")
        return text.casefold()
    if isinstance(source, Mapping):
        clone = _json_clone(source, "source")
        if not clone:
            raise ValidationError("source 不能为空对象")
        for field in ("id", "type", "kind", "source", "name"):
            item = clone.get(field)
            if isinstance(item, str) and item.strip():
                return item.strip().casefold()
        return _canonical_json(clone)
    raise ValidationError("source 必须是字符串或对象")


_MEASUREMENT_ALIASES = {
    "measured",
    "measurement",
    "measure",
    "experiment",
    "experimental",
    "实测",
    "测量",
}


def _is_measurement_source(source: Any, source_key: str | None = None) -> bool:
    # sourceKey 优先选设备 ID 做去重，但设备 ID 不能盖过实测类型。
    labels = [source_key or _source_key(source)]
    if isinstance(source, Mapping):
        if source.get("isMeasurement") is True:
            return True
        labels.extend(source.get(k) for k in ("id", "type", "kind", "source", "name"))
    for label in labels:
        if isinstance(label, str) and re.split(r"[:/|]", label, 1)[0].strip().casefold() in _MEASUREMENT_ALIASES:
            return True
    return False


def _check_source_class(previous: Mapping[str, Any], measurement: bool) -> None:
    if _is_measurement_source(previous["source"], previous["sourceKey"]) != measurement:
        raise ValidationError("同一来源和运行标识不能在实测与非实测之间切换")


def _normalize_training_use(requested: Any, measurement: bool) -> tuple[str, bool]:
    """实测无条件归入验证；其余来源允许 training/validation/none。"""

    if measurement:
        return "validation", False
    if requested is None:
        return "none", False
    if isinstance(requested, bool):
        return ("training", True) if requested else ("none", False)
    if not isinstance(requested, str) or not requested.strip():
        if requested == "":
            return "none", False
        raise ValidationError("trainingUse 必须是 training、validation 或 none")
    text = requested.strip().casefold()
    aliases = {
        "training": "training",
        "train": "training",
        "fit": "training",
        "训练": "training",
        "validation": "validation",
        "validate": "validation",
        "valid": "validation",
        "holdout": "validation",
        "hold_out": "validation",
        "validation_only": "validation",
        "验证": "validation",
        "none": "none",
        "exclude": "none",
        "disabled": "none",
        "off": "none",
        "not_for_training": "none",
        "否": "none",
    }
    use = aliases.get(text)
    if use is None:
        raise ValidationError("trainingUse 必须是 training、validation 或 none")
    return use, use == "training"


def _input_origin(value: Any, input_value: Any) -> str:
    if value is None:
        return "submitted" if input_value is not None else "missing"
    if not isinstance(value, str) or not value.strip():
        raise ValidationError("inputOrigin 必须是非空字符串")
    return value.strip()


def _project_key(project_id: str) -> str:
    return hashlib.sha256(project_id.encode("utf-8")).hexdigest()


def _identity_digest(project_id: str, source_key: str, run_id: str) -> str:
    payload = json.dumps(
        [project_id, source_key, run_id],
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _sample_id_for(project_id: str, source_key: str, run_id: str) -> str:
    return "smp-" + _identity_digest(project_id, source_key, run_id)[:24]


def _submission_id_for(project_id: str, source_key: str, run_id: str) -> str:
    return "sub-" + _identity_digest(project_id, source_key, run_id)[:24]

def _path_lock(root: Path) -> threading.RLock:
    key = str(root.resolve()).casefold() if root.exists() else str(root.absolute()).casefold()
    with _LOCK_REGISTRY_LOCK:
        lock = _LOCK_REGISTRY.get(key)
        if lock is None:
            lock = threading.RLock()
            _LOCK_REGISTRY[key] = lock
        return lock


def _atomic_write_bytes(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    # Keep the atomic sibling short: the project digest already costs 64 characters.
    fd, tmp_name = tempfile.mkstemp(prefix=".tmp-", dir=str(path.parent))
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(str(tmp), str(path))
    except Exception:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _empty_envelope(project_id: str, project_name: str | None = None) -> dict[str, Any]:
    return {
        "schemaVersion": SCHEMA_VERSION,
        "kind": POOL_KIND,
        "projectId": project_id,
        "projectName": project_name or project_id,
        "revision": 0,
        "updatedAt": None,
        "records": [],
        "submissions": [],
    }


def _assemble_record(
    *,
    project_id: str,
    project_name: str,
    case_id: str | None,
    run_id: str,
    source: Any,
    source_key: str,
    sample_id: str,
    submission_id: str,
    submitted_at: str,
    created_at: str,
    updated_at: str,
    revision: int,
    input_value: Any,
    input_origin: str,
    input_rebuilt: bool,
    rebuilt_fields: list[str],
    result: Any,
    analytic: Any,
    formula_version: str | None,
    quality: Any,
    locked: bool,
    locked_at: str | None,
    unlocked_at: str | None,
    training_use: str,
    training_eligible: bool,
    tags: list[str],
) -> dict[str, Any]:
    return {
        "schemaVersion": SCHEMA_VERSION,
        "sampleId": sample_id,
        "projectId": project_id,
        "projectName": project_name,
        "caseId": case_id,
        "runId": run_id,
        "source": source,
        "sourceKey": source_key,
        "submissionId": submission_id,
        "submittedAt": submitted_at,
        "createdAt": created_at,
        "updatedAt": updated_at,
        "revision": revision,
        "input": input_value,
        "inputOrigin": input_origin,
        "inputRebuilt": input_rebuilt,
        "rebuiltFields": rebuilt_fields,
        "result": result,
        "analytic": analytic,
        "formulaVersion": formula_version,
        "quality": quality,
        "locked": locked,
        "lockedAt": locked_at,
        "unlockedAt": unlocked_at,
        "status": "final" if locked else "draft",
        "trainingUse": training_use,
        "trainingEligible": training_eligible,
        "tags": tags,
    }


_SIGNATURE_EXCLUDE = {
    "updatedAt",
    "revision",
    "lockedAt",
    "unlockedAt",
    "status",
    "submissionId",
}


def _record_signature(record: Mapping[str, Any]) -> str:
    content = {k: v for k, v in record.items() if k not in _SIGNATURE_EXCLUDE}
    return _canonical_json(content)


def _effective_training_eligible(record: Mapping[str, Any]) -> bool:
    if _is_measurement_source(record.get("source"), record.get("sourceKey")):
        return False
    return bool(record.get("trainingEligible")) and record.get("trainingUse") == "training"


_EVIDENCE_ALIASES = {
    "L": "L",
    "l": "L",
    "L_raw": "L_raw",
    "l_raw": "L_raw",
    "Lraw": "L_raw",
    "lraw": "L_raw",
    "L2": "L2",
    "l2": "L2",
    "M": "M",
    "m": "M",
    "k": "k",
    "K": "k",
    "Rac": "Rac",
    "RAC": "Rac",
    "rac": "Rac",
    "r_ac": "Rac",
    "params": "params",
    "PARAMS": "params",
    "convergence": "convergence",
    "converged": "convergence",
    "converged_ok": "convergence",
}


def _collect_evidence(value: Any, path: str, depth: int, output: dict[str, list]) -> None:
    if depth > 4:
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            name = str(key)
            metric = _EVIDENCE_ALIASES.get(name)
            child_path = "%s.%s" % (path, name) if path else name
            if metric is not None and item is not None:
                output.setdefault(metric, []).append(
                    {"path": child_path, "value": _json_clone(item, "evidence.%s" % metric)}
                )
            if isinstance(item, (Mapping, list, tuple)):
                _collect_evidence(item, child_path, depth + 1, output)
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            child_path = "%s[%d]" % (path, index)
            if isinstance(item, (Mapping, list, tuple)):
                _collect_evidence(item, child_path, depth + 1, output)


def extract_evidence(record: Mapping[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """扫描当时解析值与原始结果中的可用证据，显式 0/False 均算存在。

    返回值为每个规范指标名对应的出现位置列表；值为 None 的字段不列入证据，
    但仍原样保留在记录中。
    """

    output: dict[str, list] = {name: [] for name in METRIC_NAMES}
    for container in ("analytic", "result"):
        value = record.get(container)
        if isinstance(value, (Mapping, list, tuple)):
            _collect_evidence(value, container, 0, output)
    return {name: output.get(name, []) for name in METRIC_NAMES}


_RECORD_REQUIRED_FIELDS = (
    "schemaVersion",
    "sampleId",
    "projectId",
    "projectName",
    "caseId",
    "runId",
    "source",
    "sourceKey",
    "submissionId",
    "submittedAt",
    "createdAt",
    "updatedAt",
    "revision",
    "input",
    "inputOrigin",
    "inputRebuilt",
    "rebuiltFields",
    "result",
    "analytic",
    "formulaVersion",
    "quality",
    "locked",
    "lockedAt",
    "unlockedAt",
    "status",
    "trainingUse",
    "trainingEligible",
    "tags",
)


def _validate_loaded_record(record: Any, project_id: str) -> None:
    if not isinstance(record, dict):
        raise CorruptionError("记录不是对象")
    missing = [field for field in _RECORD_REQUIRED_FIELDS if field not in record]
    if missing:
        raise CorruptionError("记录缺字段：%s" % ", ".join(missing))
    if record.get("schemaVersion") != SCHEMA_VERSION:
        raise CorruptionError("记录 schemaVersion 不匹配")
    if record.get("projectId") != project_id:
        raise CorruptionError("记录 projectId 与工程文件不一致")
    for field in ("sampleId", "projectName", "runId", "submittedAt", "createdAt", "updatedAt", "submissionId"):
        value = record.get(field)
        if not isinstance(value, str) or not value.strip():
            raise CorruptionError("记录 %s 非法" % field)
    if record.get("caseId") is not None and not isinstance(record.get("caseId"), str):
        raise CorruptionError("记录 caseId 非法")
    source = record.get("source")
    if not isinstance(source, (str, Mapping)):
        raise CorruptionError("记录 source 非法")
    try:
        expected_source_key = _source_key(source)
    except ValidationError as exc:
        raise CorruptionError("记录 source 非法：%s" % exc) from exc
    if record.get("sourceKey") != expected_source_key:
        raise CorruptionError("记录 sourceKey 与 source 不一致")
    if not isinstance(record.get("inputOrigin"), str) or not record.get("inputOrigin").strip():
        raise CorruptionError("记录 inputOrigin 非法")
    if not isinstance(record.get("inputRebuilt"), bool):
        raise CorruptionError("记录 inputRebuilt 非法")
    if not isinstance(record.get("rebuiltFields"), list) or not all(
        isinstance(item, str) for item in record.get("rebuiltFields", [])
    ):
        raise CorruptionError("记录 rebuiltFields 非法")
    if not isinstance(record.get("locked"), bool):
        raise CorruptionError("记录 locked 非法")
    if record.get("status") != ("final" if record.get("locked") else "draft"):
        raise CorruptionError("记录 status 与 locked 不一致")
    if record.get("trainingUse") not in {"training", "validation", "none"}:
        raise CorruptionError("记录 trainingUse 非法")
    if not isinstance(record.get("trainingEligible"), bool):
        raise CorruptionError("记录 trainingEligible 非法")
    if not isinstance(record.get("tags"), list) or not all(
        isinstance(item, str) and item.strip() for item in record.get("tags", [])
    ):
        raise CorruptionError("记录 tags 非法")
    if not isinstance(record.get("revision"), int) or isinstance(record.get("revision"), bool) or record.get("revision") < 1:
        raise CorruptionError("记录 revision 非法")
    if record.get("formulaVersion") is not None and not isinstance(record.get("formulaVersion"), str):
        raise CorruptionError("记录 formulaVersion 非法")
    for field in ("lockedAt", "unlockedAt"):
        if record.get(field) is not None and not isinstance(record.get(field), str):
            raise CorruptionError("记录 %s 非法" % field)


def _validate_loaded_submission(submission: Any, project_id: str) -> None:
    if not isinstance(submission, dict):
        raise CorruptionError("待完成提交不是对象")
    for field in (
        "submissionId",
        "projectId",
        "projectName",
        "runId",
        "sourceKey",
        "submittedAt",
        "inputOrigin",
        "trainingUse",
    ):
        value = submission.get(field)
        if not isinstance(value, str) or not value.strip():
            raise CorruptionError("待完成提交 %s 非法" % field)
    if submission.get("projectId") != project_id:
        raise CorruptionError("待完成提交 projectId 不一致")
    for field in ("input", "source", "caseId", "rebuiltFields", "tags"):
        if field not in submission:
            raise CorruptionError("待完成提交缺字段：%s" % field)
    if not isinstance(submission.get("inputRebuilt"), bool):
        raise CorruptionError("待完成提交 inputRebuilt 非法")
    if not isinstance(submission.get("trainingEligible"), bool):
        raise CorruptionError("待完成提交 trainingEligible 非法")
    try:
        expected_source_key = _source_key(submission.get("source"))
    except ValidationError as exc:
        raise CorruptionError("待完成提交 source 非法：%s" % exc) from exc
    if submission.get("sourceKey") != expected_source_key:
        raise CorruptionError("待完成提交 sourceKey 不一致")
    if "formulaVersion" in submission:
        formula_version = submission.get("formulaVersion")
        if formula_version is not None and not isinstance(formula_version, str):
            raise CorruptionError("待完成提交 formulaVersion 非法")


def _validate_project_envelope(obj: Any, expected_key: str) -> dict[str, Any]:
    if not isinstance(obj, dict):
        raise CorruptionError("数据池文件不是 JSON 对象")
    if "schemaVersion" not in obj:
        raise CorruptionError("数据池文件缺 schemaVersion")
    version = obj.get("schemaVersion")
    if isinstance(version, bool) or not isinstance(version, int) or version != SCHEMA_VERSION:
        raise SchemaVersionError(
            "不支持的数据池 schemaVersion=%r，当前仅支持 %d" % (version, SCHEMA_VERSION)
        )
    if obj.get("kind") != POOL_KIND:
        raise CorruptionError("数据池文件 kind 非法")
    project_id = obj.get("projectId")
    if not isinstance(project_id, str) or not project_id.strip():
        raise CorruptionError("数据池文件 projectId 非法")
    if _project_key(project_id) != expected_key:
        raise CorruptionError("数据池文件名与 projectId 不一致")
    project_name = obj.get("projectName")
    if not isinstance(project_name, str) or not project_name.strip():
        raise CorruptionError("数据池文件 projectName 非法")
    revision = obj.get("revision")
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 0:
        raise CorruptionError("数据池文件 revision 非法")
    if obj.get("updatedAt") is not None and not isinstance(obj.get("updatedAt"), str):
        raise CorruptionError("数据池文件 updatedAt 非法")
    records = obj.get("records")
    submissions = obj.get("submissions", [])
    if not isinstance(records, list) or not isinstance(submissions, list):
        raise CorruptionError("数据池 records/submissions 不是列表")
    seen_identities: set[tuple[str, str]] = set()
    seen_samples: set[str] = set()
    for record in records:
        _validate_loaded_record(record, project_id)
        identity = (record["runId"], record["sourceKey"])
        if identity in seen_identities:
            raise CorruptionError("数据池存在重复运行身份")
        seen_identities.add(identity)
        if record["sampleId"] in seen_samples:
            raise CorruptionError("数据池存在重复 sampleId")
        seen_samples.add(record["sampleId"])
    seen_submissions: set[str] = set()
    for submission in submissions:
        _validate_loaded_submission(submission, project_id)
        sid = submission["submissionId"]
        if sid in seen_submissions:
            raise CorruptionError("数据池存在重复待完成提交")
        seen_submissions.add(sid)
    if "submissions" not in obj:
        obj["submissions"] = []
    return obj


def _parse_project_bytes(payload: bytes, expected_key: str) -> dict[str, Any]:
    try:
        text = payload.decode("utf-8-sig")
        obj = json.loads(text, parse_constant=_reject_json_constant)
    except (UnicodeError, json.JSONDecodeError, ValueError) as exc:
        raise CorruptionError("数据池 JSON 无法解析：%s" % exc) from exc
    return _validate_project_envelope(obj, expected_key)


def _backup_revision(path: Path) -> int:
    match = _BACKUP_NAME_RE.match(path.name)
    return int(match.group(1)) if match else -1


def _timestamp_or(value: Any, fallback: str, field: str) -> str:
    if value is None:
        return fallback
    if not isinstance(value, str) or not value.strip():
        raise ValidationError("%s 必须是非空时间字符串" % field)
    return value.strip()


def _normalize_import_record(
    raw: Any,
    *,
    target_project_id: str,
    target_project_name: str,
    now: str,
) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        raise ValidationError("导入记录必须是对象")
    run_id = _text_id(raw.get("runId"), "runId")
    if "source" not in raw:
        raise ValidationError("导入记录缺 source")
    source = _json_clone(raw.get("source"), "source")
    source_key = _source_key(source)
    if "result" not in raw:
        raise ValidationError("导入记录缺 result")
    result = _json_clone(raw.get("result"), "result")
    input_value = _json_clone(raw.get("input"), "input") if "input" in raw else None
    if input_value is not None and not isinstance(input_value, Mapping):
        raise ValidationError("input 必须是对象或 null")
    case_id = _text_id(raw.get("caseId"), "caseId", required=False)
    sample_id = _text_id(raw.get("sampleId"), "sampleId", required=False)
    if sample_id is None:
        sample_id = _sample_id_for(target_project_id, source_key, run_id)
    submission_id = _text_id(raw.get("submissionId"), "submissionId", required=False)
    if submission_id is None:
        submission_id = _submission_id_for(target_project_id, source_key, run_id)
    created_at = _timestamp_or(raw.get("createdAt"), now, "createdAt")
    submitted_at = _timestamp_or(raw.get("submittedAt"), created_at, "submittedAt")
    updated_at = _timestamp_or(raw.get("updatedAt"), now, "updatedAt")
    locked = raw.get("locked", False)
    if not isinstance(locked, bool):
        raise ValidationError("locked 必须是布尔值")
    locked_at = raw.get("lockedAt")
    if locked_at is not None and (not isinstance(locked_at, str) or not locked_at.strip()):
        raise ValidationError("lockedAt 非法")
    if locked and locked_at is None:
        locked_at = now
    unlocked_at = raw.get("unlockedAt")
    if unlocked_at is not None and (not isinstance(unlocked_at, str) or not unlocked_at.strip()):
        raise ValidationError("unlockedAt 非法")
    revision = raw.get("revision", 1)
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 1:
        raise ValidationError("revision 必须是正整数")
    input_rebuilt = raw.get("inputRebuilt", False)
    if not isinstance(input_rebuilt, bool):
        raise ValidationError("inputRebuilt 必须是布尔值")
    rebuilt_fields = _normalize_tags(raw.get("rebuiltFields"), "rebuiltFields")
    analytic = _json_clone(raw.get("analytic"), "analytic") if "analytic" in raw else None
    formula_version = raw.get("formulaVersion")
    if formula_version is not None and not isinstance(formula_version, str):
        raise ValidationError("formulaVersion 必须是字符串或 null")
    quality = _json_clone(raw.get("quality"), "quality") if "quality" in raw else None
    input_origin = _input_origin(raw.get("inputOrigin"), input_value)
    tags = _normalize_tags(raw.get("tags"))
    measurement = _is_measurement_source(source, source_key)
    training_use, training_eligible = _normalize_training_use(raw.get("trainingUse"), measurement)
    return _assemble_record(
        project_id=target_project_id,
        project_name=target_project_name,
        case_id=case_id,
        run_id=run_id,
        source=source,
        source_key=source_key,
        sample_id=sample_id,
        submission_id=submission_id,
        submitted_at=submitted_at,
        created_at=created_at,
        updated_at=updated_at,
        revision=revision,
        input_value=input_value,
        input_origin=input_origin,
        input_rebuilt=input_rebuilt,
        rebuilt_fields=rebuilt_fields,
        result=result,
        analytic=analytic,
        formula_version=formula_version,
        quality=quality,
        locked=locked,
        locked_at=locked_at,
        unlocked_at=unlocked_at,
        training_use=training_use,
        training_eligible=training_eligible,
        tags=tags,
    )

class DataPool:
    """单一数据池读写边界。

    ``current_project_id`` 是默认查询/写入工程；跨工程查询或统计必须显式传入
    ``include_all_projects=True`` 或 ``project_id='*'``。实例不缓存记录，所有
    变更均落盘后再返回。
    """

    def __init__(
        self,
        data_dir: Any = None,
        *,
        pool_dir: Any = None,
        current_project_id: str | None = None,
        max_backups: int = 5,
    ) -> None:
        self.data_dir = resolve_data_dir(data_dir)
        self.root = resolve_pool_dir(data_dir=data_dir, pool_dir=pool_dir)
        if not isinstance(max_backups, int) or isinstance(max_backups, bool) or max_backups < 1:
            raise ValidationError("max_backups 必须是 >=1 的整数")
        self.max_backups = max_backups
        self.current_project_id = (
            _text_id(current_project_id, "current_project_id") if current_project_id is not None else None
        )
        self._mutex = _path_lock(self.root)
        self.recovery_events: list[dict[str, Any]] = []

    def set_current_project(self, project_id: str) -> None:
        self.current_project_id = _text_id(project_id, "projectId")

    def _project_file(self, key: str) -> Path:
        return self.root / "projects" / (key + ".json")

    def _backup_dir(self, key: str) -> Path:
        return self.root / "backups" / key

    def _load_project_key_locked(
        self,
        key: str,
        fallback_project_id: str | None = None,
    ) -> dict[str, Any] | None:
        primary = self._project_file(key)
        backup_dir = self._backup_dir(key)
        primary_error: CorruptionError | None = None
        try:
            payload = primary.read_bytes()
        except FileNotFoundError:
            payload = None
        else:
            try:
                return _parse_project_bytes(payload, key)
            except SchemaVersionError:
                raise
            except CorruptionError as exc:
                primary_error = exc
        backup_files: list[Path] = []
        if backup_dir.is_dir():
            backup_files = sorted(
                (path for path in backup_dir.iterdir() if path.is_file() and _BACKUP_NAME_RE.match(path.name)),
                key=lambda path: (_backup_revision(path), path.name),
                reverse=True,
            )
        for backup in backup_files:
            try:
                backup_payload = backup.read_bytes()
                restored = _parse_project_bytes(backup_payload, key)
            except (OSError, SchemaVersionError, CorruptionError):
                continue
            _atomic_write_bytes(primary, backup_payload)
            self.recovery_events.append(
                {
                    "at": _now_iso(),
                    "projectId": restored["projectId"],
                    "backup": backup.name,
                    "revision": restored.get("revision"),
                    "reason": str(primary_error) if primary_error is not None else "primary missing",
                }
            )
            return restored
        if primary_error is not None:
            raise CorruptionError(
                "工程主文件损坏，且没有可恢复的有效备份：%s" % primary_error
            ) from primary_error
        if backup_files:
            raise CorruptionError("工程主文件缺失，且全部备份均不可用")
        if fallback_project_id is None:
            return None
        return _empty_envelope(fallback_project_id)

    def _load_project_locked(self, project_id: str) -> dict[str, Any]:
        key = _project_key(project_id)
        env = self._load_project_key_locked(key, fallback_project_id=project_id)
        if env is None:  # 理论上仅跨工程扫描时可能遇到并发删除。
            return _empty_envelope(project_id)
        return env

    def _project_keys_locked(self) -> list[str]:
        keys: set[str] = set()
        projects_dir = self.root / "projects"
        if projects_dir.is_dir():
            for path in projects_dir.iterdir():
                if path.is_file() and path.suffix == ".json" and _PROJECT_KEY_RE.match(path.stem):
                    keys.add(path.stem)
        backups_dir = self.root / "backups"
        if backups_dir.is_dir():
            for path in backups_dir.iterdir():
                if not path.is_dir() or not _PROJECT_KEY_RE.match(path.name):
                    continue
                if any(child.is_file() and _BACKUP_NAME_RE.match(child.name) for child in path.iterdir()):
                    keys.add(path.name)
        return sorted(keys)

    def _write_backup_locked(self, key: str, payload: bytes, revision: int) -> Path:
        backup_dir = self._backup_dir(key)
        backup_dir.mkdir(parents=True, exist_ok=True)
        base = "rev-%08d-%s" % (revision, _stamp())
        candidate = backup_dir / (base + ".json")
        counter = 1
        while candidate.exists():
            candidate = backup_dir / ("%s-%d.json" % (base, counter))
            counter += 1
        _atomic_write_bytes(candidate, payload)
        backups = sorted(
            (path for path in backup_dir.iterdir() if path.is_file() and _BACKUP_NAME_RE.match(path.name)),
            key=lambda path: (_backup_revision(path), path.name),
            reverse=True,
        )
        for stale in backups[self.max_backups :]:
            try:
                stale.unlink()
            except OSError:
                pass
        return candidate

    def _save_project_locked(
        self,
        project_id: str,
        env: dict[str, Any],
    ) -> tuple[dict[str, Any], Path]:
        key = _project_key(project_id)
        env["schemaVersion"] = SCHEMA_VERSION
        env["kind"] = POOL_KIND
        env["projectId"] = project_id
        env["projectName"] = _project_name(env.get("projectName"), project_id)
        old_revision = env.get("revision", 0)
        if not isinstance(old_revision, int) or isinstance(old_revision, bool) or old_revision < 0:
            raise ValidationError("工程 revision 非法")
        env["revision"] = old_revision + 1
        env["updatedAt"] = _now_iso()
        env.setdefault("records", [])
        env.setdefault("submissions", [])
        payload = _dump_bytes(env)
        backup = self._write_backup_locked(key, payload, env["revision"])
        _atomic_write_bytes(self._project_file(key), payload)
        return env, backup

    def _resolve_write_project(self, project_id: str | None) -> str:
        if project_id is None:
            project_id = self.current_project_id
        resolved = _text_id(project_id, "projectId")
        if resolved == ALL_PROJECTS:
            raise ValidationError("写入必须指定一个确定工程，不能使用 '*'")
        return resolved

    def _resolve_read_projects(
        self,
        project_id: str | None,
        include_all_projects: bool,
    ) -> tuple[list[str], bool]:
        if include_all_projects:
            if project_id not in (None, ALL_PROJECTS):
                raise ValidationError("include_all_projects=True 时不能再指定单个 project_id")
            return self._project_keys_locked(), True
        if project_id == ALL_PROJECTS:
            return self._project_keys_locked(), True
        selected = self._resolve_write_project(project_id)
        return [selected], False

    @staticmethod
    def _find_record(env: Mapping[str, Any], run_id: str, source_key: str) -> dict[str, Any] | None:
        for record in env.get("records", []):
            if record.get("runId") == run_id and record.get("sourceKey") == source_key:
                return record
        return None

    @staticmethod
    def _find_pending(env: Mapping[str, Any], run_id: str, source_key: str) -> dict[str, Any] | None:
        for pending in env.get("submissions", []):
            if pending.get("runId") == run_id and pending.get("sourceKey") == source_key:
                return pending
        return None

    @staticmethod
    def _find_record_by_submission(env: Mapping[str, Any], submission_id: str) -> dict[str, Any] | None:
        for record in env.get("records", []):
            if record.get("submissionId") == submission_id:
                return record
        return None

    @staticmethod
    def _find_pending_by_id(env: Mapping[str, Any], submission_id: str) -> dict[str, Any] | None:
        for pending in env.get("submissions", []):
            if pending.get("submissionId") == submission_id:
                return pending
        return None

    @staticmethod
    def _submission_from_pending(pending: Mapping[str, Any], *, replayed: bool) -> Submission:
        return Submission(
            submission_id=pending["submissionId"],
            project_id=pending["projectId"],
            project_name=pending["projectName"],
            case_id=pending.get("caseId"),
            run_id=pending["runId"],
            source=_json_clone(pending["source"], "source"),
            source_key=pending["sourceKey"],
            input=_json_clone(pending["input"], "input"),
            input_origin=pending["inputOrigin"],
            input_rebuilt=pending["inputRebuilt"],
            rebuilt_fields=list(pending["rebuiltFields"]),
            analytic=(
                _json_clone(pending["analytic"], "analytic")
                if "analytic" in pending
                else None
            ),
            formula_version=pending.get("formulaVersion"),
            tags=list(pending["tags"]),
            training_use=pending["trainingUse"],
            training_eligible=pending["trainingEligible"],
            submitted_at=pending["submittedAt"],
            state="pending",
            sample_id=pending.get("requestedSampleId"),
            replayed=replayed,
        )

    @staticmethod
    def _submission_from_record(record: Mapping[str, Any], *, replayed: bool) -> Submission:
        return Submission(
            submission_id=record["submissionId"],
            project_id=record["projectId"],
            project_name=record["projectName"],
            case_id=record.get("caseId"),
            run_id=record["runId"],
            source=_json_clone(record["source"], "source"),
            source_key=record["sourceKey"],
            input=_json_clone(record["input"], "input"),
            input_origin=record["inputOrigin"],
            input_rebuilt=record["inputRebuilt"],
            rebuilt_fields=list(record["rebuiltFields"]),
            analytic=_json_clone(record["analytic"], "analytic"),
            formula_version=record.get("formulaVersion"),
            tags=list(record["tags"]),
            training_use=record["trainingUse"],
            training_eligible=record["trainingEligible"],
            submitted_at=record["submittedAt"],
            state="completed",
            sample_id=record["sampleId"],
            replayed=replayed,
        )

    def submit(
        self,
        input: Mapping[str, Any],
        *,
        project_id: str | None = None,
        project_name: str | None = None,
        case_id: str | None = None,
        run_id: str,
        source: Any,
        input_origin: str | None = None,
        input_rebuilt: bool = False,
        rebuilt_fields: Sequence[str] | None = None,
        tags: Sequence[str] | None = None,
        training_use: Any = None,
        sample_id: str | None = None,
        analytic: Any = _UNSET,
        formula_version: Any = _UNSET,
    ) -> Submission:
        """冻结并持久化提交时输入与解析证据快照，返回可重放的提交句柄。

        仅当调用方显式提供 ``analytic`` 或 ``formula_version`` 时写入 pending；
        未提供时保持旧接口语义，由完成回调补充。显式 ``None`` 会被冻结。
        """

        analytic_given = analytic is not _UNSET
        analytic_value = _json_clone(analytic, "analytic") if analytic_given else None
        formula_given = formula_version is not _UNSET
        if formula_given and formula_version is not None and not isinstance(formula_version, str):
            raise ValidationError("formulaVersion 必须是字符串或 null")
        pid = self._resolve_write_project(project_id)
        if input is None or not isinstance(input, Mapping):
            raise ValidationError("提交时 input 必须是对象快照")
        snapshot = _json_clone(input, "input")
        if not isinstance(snapshot, Mapping):
            raise ValidationError("提交时 input 必须是对象快照")
        rid = _text_id(run_id, "runId")
        if source is None:
            raise ValidationError("source 不能为空")
        source_clone = _json_clone(source, "source")
        source_key = _source_key(source_clone)
        cid = _text_id(case_id, "caseId", required=False)
        origin = _input_origin(input_origin, snapshot)
        if not isinstance(input_rebuilt, bool):
            raise ValidationError("inputRebuilt 必须是布尔值")
        rebuilt = _normalize_tags(rebuilt_fields, "rebuiltFields")
        tag_list = _normalize_tags(tags)
        requested_sample_id = _text_id(sample_id, "sampleId", required=False)
        explicit_project_name = _project_name(project_name, pid) if project_name is not None else None
        measurement = _is_measurement_source(source_clone, source_key)
        training, eligible = _normalize_training_use(training_use, measurement)
        submission_id = _submission_id_for(pid, source_key, rid)
        with self._mutex:
            env = self._load_project_locked(pid)
            existing = self._find_record(env, rid, source_key)
            if existing is not None:
                _check_source_class(existing, measurement)
                if analytic_given and _canonical_json(analytic_value) != _canonical_json(
                    existing.get("analytic")
                ):
                    raise ValidationError("提交重放 analytic 与已完成记录不一致")
                if formula_given and formula_version != existing.get("formulaVersion"):
                    raise ValidationError("提交重放 formulaVersion 与已完成记录不一致")
                return self._submission_from_record(existing, replayed=True)
            pending = self._find_pending(env, rid, source_key)
            if pending is not None:
                _check_source_class(pending, measurement)
                if (
                    "analytic" in pending
                    and analytic_given
                    and _canonical_json(analytic_value)
                    != _canonical_json(pending["analytic"])
                ):
                    raise ValidationError("提交重放 analytic 与已冻结证据不一致")
                if (
                    "formulaVersion" in pending
                    and formula_given
                    and formula_version != pending["formulaVersion"]
                ):
                    raise ValidationError("提交重放 formulaVersion 与已冻结证据不一致")
                return self._submission_from_pending(pending, replayed=True)
            resolved_name = explicit_project_name or env.get("projectName") or pid
            env["projectName"] = resolved_name
            pending = {
                "submissionId": submission_id,
                "projectId": pid,
                "projectName": resolved_name,
                "caseId": cid,
                "runId": rid,
                "source": source_clone,
                "sourceKey": source_key,
                "submittedAt": _now_iso(),
                "input": snapshot,
                "inputOrigin": origin,
                "inputRebuilt": input_rebuilt,
                "rebuiltFields": rebuilt,
                "tags": tag_list,
                "trainingUse": training,
                "trainingEligible": eligible,
                "requestedSampleId": requested_sample_id,
            }
            if analytic_given:
                pending["analytic"] = analytic_value
            if formula_given:
                pending["formulaVersion"] = formula_version
            env["submissions"].append(pending)
            self._save_project_locked(pid, env)
            return self._submission_from_pending(pending, replayed=False)
    def _locate_submission_locked(
        self,
        submission: Submission | Mapping[str, Any] | str,
        project_id: str | None,
    ) -> tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any] | None]:
        object_project: str | None = None
        if isinstance(submission, Submission):
            object_project = submission.project_id
            submission_id = submission.submission_id
        elif isinstance(submission, Mapping):
            raw_pid = submission.get("projectId", submission.get("project_id"))
            object_project = _text_id(raw_pid, "projectId", required=False)
            raw_sid = submission.get("submissionId", submission.get("submission_id"))
            submission_id = _text_id(raw_sid, "submissionId")
        elif isinstance(submission, str):
            submission_id = _text_id(submission, "submissionId")
        else:
            raise ValidationError("submission 必须是 submit() 返回值、提交令牌或对象")
        explicit_project = _text_id(project_id, "projectId", required=False)
        if object_project and explicit_project and object_project != explicit_project:
            raise ValidationError("submission 与 project_id 不属于同一工程")
        target_project = object_project or explicit_project
        if target_project is not None:
            env = self._load_project_locked(target_project)
            pending = self._find_pending_by_id(env, submission_id)
            record = self._find_record_by_submission(env, submission_id)
            if pending is None and record is None:
                raise SubmissionNotFoundError("找不到提交：%s" % submission_id)
            return env, pending, record
        matches: list[tuple[dict[str, Any], dict[str, Any] | None, dict[str, Any] | None]] = []
        for key in self._project_keys_locked():
            env = self._load_project_key_locked(key, fallback_project_id=None)
            if env is None:
                continue
            pending = self._find_pending_by_id(env, submission_id)
            record = self._find_record_by_submission(env, submission_id)
            if pending is not None or record is not None:
                matches.append((env, pending, record))
        if not matches:
            raise SubmissionNotFoundError("找不到提交：%s" % submission_id)
        if len(matches) > 1:
            raise ValidationError("提交令牌在多个工程中重复，请显式传入 project_id")
        return matches[0]

    def complete(
        self,
        submission: Submission | Mapping[str, Any] | str,
        result: Any,
        *,
        project_id: str | None = None,
        analytic: Any = _UNSET,
        formula_version: Any = _UNSET,
        quality: Any = _UNSET,
        tags: Any = _UNSET,
        training_use: Any = _UNSET,
        validate_submission: Callable[[Submission], None] | None = None,
    ) -> dict[str, Any]:
        """用落盘快照完成记录。可选的纯校验函数在锁内、写前运行，失败须抛异常。"""

        result_value = _json_clone(result, "result")
        analytic_given = analytic is not _UNSET
        analytic_value = _json_clone(analytic, "analytic") if analytic_given else None
        formula_given = formula_version is not _UNSET
        if formula_given and formula_version is not None and not isinstance(formula_version, str):
            raise ValidationError("formulaVersion 必须是字符串或 null")
        quality_given = quality is not _UNSET
        quality_value = _json_clone(quality, "quality") if quality_given else None
        tags_given = tags is not _UNSET
        tags_value = _normalize_tags(tags) if tags_given else None
        training_given = training_use is not _UNSET

        with self._mutex:
            env, pending, existing = self._locate_submission_locked(submission, project_id)
            if validate_submission is not None:
                frozen = (self._submission_from_record(existing, replayed=True)
                          if existing is not None else self._submission_from_pending(pending, replayed=False))
                validate_submission(frozen)
            submission_id = (
                submission.submission_id
                if isinstance(submission, Submission)
                else _text_id(
                    submission.get("submissionId", submission.get("submission_id"))
                    if isinstance(submission, Mapping)
                    else submission,
                    "submissionId",
                )
            )
            if existing is not None:
                if analytic_given and _canonical_json(analytic_value) != _canonical_json(
                    existing.get("analytic")
                ):
                    raise ValidationError(
                        "已完成记录 %s 的 analytic 与重放证据不一致" % submission_id
                    )
                if formula_given and formula_version != existing.get("formulaVersion"):
                    raise ValidationError(
                        "已完成记录 %s 的 formulaVersion 与重放证据不一致" % submission_id
                    )
                candidate = _json_clone(existing, "record")
                candidate["result"] = result_value
                if analytic_given:
                    candidate["analytic"] = analytic_value
                if formula_given:
                    candidate["formulaVersion"] = formula_version
                if quality_given:
                    candidate["quality"] = quality_value
                if tags_given:
                    candidate["tags"] = _normalize_tags(tags_value)
                if training_given:
                    measurement = _is_measurement_source(candidate["source"], candidate["sourceKey"])
                    use, eligible = _normalize_training_use(training_use, measurement)
                    candidate["trainingUse"] = use
                    candidate["trainingEligible"] = eligible
                if _record_signature(candidate) == _record_signature(existing):
                    return existing
                if existing.get("locked"):
                    raise LockedRecordError(
                        "样本 %s 已锁定，拒绝用不同内容覆盖" % existing["sampleId"]
                    )
                candidate["updatedAt"] = _now_iso()
                candidate["revision"] = int(existing["revision"]) + 1
                for index, item in enumerate(env["records"]):
                    if item.get("submissionId") == submission_id:
                        env["records"][index] = candidate
                        break
                env["submissions"] = [
                    item for item in env.get("submissions", []) if item.get("submissionId") != submission_id
                ]
                self._save_project_locked(env["projectId"], env)
                return candidate
            if pending is None:
                raise SubmissionNotFoundError("找不到提交：%s" % submission_id)
            if "analytic" in pending:
                if analytic_given and _canonical_json(analytic_value) != _canonical_json(
                    pending["analytic"]
                ):
                    raise ValidationError(
                        "待完成提交 %s 已冻结 analytic，拒绝回调篡改" % submission_id
                    )
                resolved_analytic = _json_clone(pending["analytic"], "analytic")
            else:
                resolved_analytic = analytic_value if analytic_given else None
            if "formulaVersion" in pending:
                if formula_given and formula_version != pending["formulaVersion"]:
                    raise ValidationError(
                        "待完成提交 %s 已冻结 formulaVersion，拒绝回调篡改" % submission_id
                    )
                resolved_formula = pending["formulaVersion"]
            else:
                resolved_formula = formula_version if formula_given else None
            measurement = _is_measurement_source(pending["source"], pending["sourceKey"])
            if training_given:
                use, eligible = _normalize_training_use(training_use, measurement)
            else:
                use = pending["trainingUse"]
                eligible = False if measurement else bool(pending["trainingEligible"])
                if measurement:
                    use = "validation"
            sample_id = pending.get("requestedSampleId") or _sample_id_for(
                pending["projectId"], pending["sourceKey"], pending["runId"]
            )
            if any(record.get("sampleId") == sample_id for record in env.get("records", [])):
                raise ValidationError("sampleId 已被其他运行占用：%s" % sample_id)
            now = _now_iso()
            record = _assemble_record(
                project_id=pending["projectId"],
                project_name=pending["projectName"],
                case_id=pending.get("caseId"),
                run_id=pending["runId"],
                source=_json_clone(pending["source"], "source"),
                source_key=pending["sourceKey"],
                sample_id=sample_id,
                submission_id=pending["submissionId"],
                submitted_at=pending["submittedAt"],
                created_at=now,
                updated_at=now,
                revision=1,
                input_value=_json_clone(pending["input"], "input"),
                input_origin=pending["inputOrigin"],
                input_rebuilt=pending["inputRebuilt"],
                rebuilt_fields=list(pending["rebuiltFields"]),
                result=result_value,
                analytic=resolved_analytic,
                formula_version=resolved_formula,
                quality=quality_value if quality_given else None,
                locked=False,
                locked_at=None,
                unlocked_at=None,
                training_use=use,
                training_eligible=eligible,
                tags=_normalize_tags(tags_value) if tags_given else list(pending["tags"]),
            )
            env["submissions"] = [
                item for item in env.get("submissions", []) if item.get("submissionId") != submission_id
            ]
            env["records"].append(record)
            self._save_project_locked(env["projectId"], env)
            return record

    def record(
        self,
        input: Mapping[str, Any],
        *,
        project_id: str | None = None,
        project_name: str | None = None,
        case_id: str | None = None,
        run_id: str,
        source: Any,
        result: Any,
        analytic: Any = None,
        formula_version: str | None = None,
        quality: Any = None,
        tags: Sequence[str] | None = None,
        training_use: Any = None,
        input_origin: str | None = None,
        input_rebuilt: bool = False,
        rebuilt_fields: Sequence[str] | None = None,
        sample_id: str | None = None,
    ) -> dict[str, Any]:
        """便捷入口：同一事务语义下先冻结输入快照，再完成结果记录。"""

        submission = self.submit(
            input,
            project_id=project_id,
            project_name=project_name,
            case_id=case_id,
            run_id=run_id,
            source=source,
            input_origin=input_origin,
            input_rebuilt=input_rebuilt,
            rebuilt_fields=rebuilt_fields,
            tags=tags,
            training_use=training_use,
            sample_id=sample_id,
        )
        return self.complete(
            submission,
            result,
            analytic=analytic,
            formula_version=formula_version,
            quality=quality,
            tags=tags,
            training_use=training_use,
        )

    def _mutate_record(
        self,
        project_id: str | None,
        sample_id: str,
        mutator,
    ) -> dict[str, Any]:
        pid = self._resolve_write_project(project_id)
        sid = _text_id(sample_id, "sampleId")
        with self._mutex:
            env = self._load_project_locked(pid)
            for index, record in enumerate(env.get("records", [])):
                if record.get("sampleId") != sid:
                    continue
                candidate, changed = mutator(_json_clone(record, "record"))
                if not changed:
                    return record
                candidate["updatedAt"] = _now_iso()
                candidate["revision"] = int(record["revision"]) + 1
                env["records"][index] = candidate
                self._save_project_locked(pid, env)
                return candidate
        raise RecordNotFoundError("工程 %s 中找不到样本 %s" % (pid, sid))

    def lock(self, sample_id: str, *, project_id: str | None = None) -> dict[str, Any]:
        """锁定为定稿；不改变 quality，也不把质量作为锁定门槛。"""

        def mutate(record: dict[str, Any]) -> tuple[dict[str, Any], bool]:
            if record.get("locked"):
                return record, False
            record["locked"] = True
            record["status"] = "final"
            record["lockedAt"] = _now_iso()
            return record, True

        return self._mutate_record(project_id, sample_id, mutate)

    def unlock(self, sample_id: str, *, project_id: str | None = None) -> dict[str, Any]:
        """解除定稿恢复草稿；quality 保持不变。"""

        def mutate(record: dict[str, Any]) -> tuple[dict[str, Any], bool]:
            if not record.get("locked"):
                return record, False
            record["locked"] = False
            record["status"] = "draft"
            record["lockedAt"] = None
            record["unlockedAt"] = _now_iso()
            return record, True

        return self._mutate_record(project_id, sample_id, mutate)

    def set_quality(self, sample_id: str, quality: Any, *, project_id: str | None = None) -> dict[str, Any]:
        """质量与定稿独立：可单独修改，锁定状态不变。"""

        new_quality = _json_clone(quality, "quality")

        def mutate(record: dict[str, Any]) -> tuple[dict[str, Any], bool]:
            if record.get("quality") == new_quality:
                return record, False
            record["quality"] = new_quality
            return record, True

        return self._mutate_record(project_id, sample_id, mutate)

    def set_training_use(
        self,
        sample_id: str,
        training_use: Any,
        *,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        """设置训练用途；实测来源无论传入何值都固定为 validation。"""

        def mutate(record: dict[str, Any]) -> tuple[dict[str, Any], bool]:
            measurement = _is_measurement_source(record.get("source"), record.get("sourceKey"))
            use, eligible = _normalize_training_use(training_use, measurement)
            if record.get("trainingUse") == use and record.get("trainingEligible") == eligible:
                return record, False
            record["trainingUse"] = use
            record["trainingEligible"] = eligible
            return record, True

        return self._mutate_record(project_id, sample_id, mutate)

    def all(
        self,
        project_id: str | None = None,
        *,
        include_all_projects: bool = False,
    ) -> list[dict[str, Any]]:
        """返回完整记录；默认仅当前工程，跨工程必须显式选择。"""

        with self._mutex:
            project_ids, cross = self._resolve_read_projects(project_id, include_all_projects)
            if not cross:
                env = self._load_project_locked(project_ids[0])
                return list(env.get("records", []))
            environments: list[dict[str, Any]] = []
            for key in project_ids:
                env = self._load_project_key_locked(key, fallback_project_id=None)
                if env is not None:
                    environments.append(env)
            environments.sort(key=lambda env: env["projectId"])
            records: list[dict[str, Any]] = []
            for env in environments:
                records.extend(env.get("records", []))
            return records

    def get(self, sample_id: str, *, project_id: str | None = None) -> dict[str, Any]:
        sid = _text_id(sample_id, "sampleId")
        pid = self._resolve_write_project(project_id)
        with self._mutex:
            env = self._load_project_locked(pid)
            for record in env.get("records", []):
                if record.get("sampleId") == sid:
                    return record
        raise RecordNotFoundError("工程 %s 中找不到样本 %s" % (pid, sid))

    def evidence(self, sample_id: str, *, project_id: str | None = None) -> dict[str, list[dict[str, Any]]]:
        return extract_evidence(self.get(sample_id, project_id=project_id))
    def query(
        self,
        project_id: str | None = None,
        *,
        include_all_projects: bool = False,
        source: Any = _UNSET,
        run_id: str | None = None,
        case_id: str | None = None,
        sample_id: str | None = None,
        tags: Sequence[str] | None = None,
        quality: Any = _UNSET,
        locked: bool | None = None,
        training_use: Any = _UNSET,
        training_eligible: bool | None = None,
        input_origin: str | None = None,
        has_metric: str | None = None,
        missing_metric: str | None = None,
        text: str | None = None,
        limit: int | None = None,
        offset: int = 0,
        order: str | None = None,
    ) -> list[dict[str, Any]]:
        """按条件完整查询；未传 limit 时不截断。"""

        if source is not _UNSET:
            source_key_filter = _source_key(_json_clone(source, "source"))
        else:
            source_key_filter = None
        if run_id is not None:
            run_filter = _text_id(run_id, "runId")
        else:
            run_filter = None
        if case_id is not None:
            case_filter = _text_id(case_id, "caseId")
        else:
            case_filter = None
        if sample_id is not None:
            sample_filter = _text_id(sample_id, "sampleId")
        else:
            sample_filter = None
        tag_filter = _normalize_tags(tags) if tags is not None else []
        if quality is not _UNSET:
            quality_filter = _json_clone(quality, "quality")
            has_quality_filter = True
        else:
            quality_filter = None
            has_quality_filter = False
        if locked is not None and not isinstance(locked, bool):
            raise ValidationError("locked 过滤条件必须是布尔值")
        if training_use is not _UNSET:
            training_filter, _ = _normalize_training_use(training_use, False)
        else:
            training_filter = None
        if training_eligible is not None and not isinstance(training_eligible, bool):
            raise ValidationError("training_eligible 过滤条件必须是布尔值")
        if input_origin is not None:
            origin_filter = _text_id(input_origin, "inputOrigin")
        else:
            origin_filter = None
        for label, metric in (("has_metric", has_metric), ("missing_metric", missing_metric)):
            if metric is not None and metric not in METRIC_NAMES:
                raise ValidationError("%s 只能是 %s" % (label, ", ".join(METRIC_NAMES)))
        if text is not None and (not isinstance(text, str) or not text.strip()):
            raise ValidationError("text 必须是非空字符串")
        if limit is not None and (not isinstance(limit, int) or isinstance(limit, bool) or limit < 0):
            raise ValidationError("limit 必须是 >=0 的整数或 None")
        if not isinstance(offset, int) or isinstance(offset, bool) or offset < 0:
            raise ValidationError("offset 必须是 >=0 的整数")
        if order not in (None, "oldest", "newest"):
            raise ValidationError("order 只能是 None、oldest 或 newest")

        records = self.all(project_id, include_all_projects=include_all_projects)
        result: list[dict[str, Any]] = []
        needle = text.strip().casefold() if text is not None else None
        for record in records:
            if source_key_filter is not None and record.get("sourceKey") != source_key_filter:
                continue
            if run_filter is not None and record.get("runId") != run_filter:
                continue
            if case_filter is not None and record.get("caseId") != case_filter:
                continue
            if sample_filter is not None and record.get("sampleId") != sample_filter:
                continue
            if tag_filter and not all(tag in record.get("tags", []) for tag in tag_filter):
                continue
            if has_quality_filter and record.get("quality") != quality_filter:
                continue
            if locked is not None and bool(record.get("locked")) is not locked:
                continue
            if training_filter is not None and record.get("trainingUse") != training_filter:
                continue
            if training_eligible is not None and _effective_training_eligible(record) is not training_eligible:
                continue
            if origin_filter is not None and record.get("inputOrigin") != origin_filter:
                continue
            evidence: dict[str, list] | None = None
            if has_metric is not None or missing_metric is not None:
                evidence = extract_evidence(record)
            if has_metric is not None and not evidence[has_metric]:
                continue
            if missing_metric is not None and evidence[missing_metric]:
                continue
            if needle is not None:
                haystack = " ".join(
                    str(value)
                    for value in (
                        record.get("sampleId"),
                        record.get("projectId"),
                        record.get("projectName"),
                        record.get("caseId"),
                        record.get("runId"),
                        record.get("sourceKey"),
                        " ".join(record.get("tags", [])),
                    )
                    if value is not None
                ).casefold()
                if needle not in haystack:
                    continue
            result.append(record)
        if order is not None:
            result.sort(
                key=lambda item: (item.get("createdAt") or "", item.get("sampleId") or ""),
                reverse=order == "newest",
            )
        if offset:
            result = result[offset:]
        if limit is not None:
            result = result[:limit]
        return result

    @staticmethod
    def _quality_label(value: Any) -> str:
        if value is None:
            return "missing"
        if isinstance(value, str):
            return value
        return _canonical_json(value)

    def stats(
        self,
        project_id: str | None = None,
        *,
        include_all_projects: bool = False,
    ) -> dict[str, Any]:
        """统计完整样本集，并分开报告证据、锁定和训练资格。"""

        records = self.all(project_id, include_all_projects=include_all_projects)
        by_source: dict[str, int] = {}
        by_quality: dict[str, int] = {}
        by_origin: dict[str, int] = {}
        by_training: dict[str, int] = {}
        evidence_counts = {name: 0 for name in METRIC_NAMES}
        locked_count = 0
        draft_count = 0
        measurement_count = 0
        training_count = 0
        l_only_missing_mk = 0
        for record in records:
            source_key = str(record.get("sourceKey") or "")
            by_source[source_key] = by_source.get(source_key, 0) + 1
            quality_key = self._quality_label(record.get("quality"))
            by_quality[quality_key] = by_quality.get(quality_key, 0) + 1
            origin = str(record.get("inputOrigin") or "")
            by_origin[origin] = by_origin.get(origin, 0) + 1
            use = str(record.get("trainingUse") or "")
            by_training[use] = by_training.get(use, 0) + 1
            if record.get("locked"):
                locked_count += 1
            else:
                draft_count += 1
            if _is_measurement_source(record.get("source"), record.get("sourceKey")):
                measurement_count += 1
            if _effective_training_eligible(record):
                training_count += 1
            evidence = extract_evidence(record)
            present = {name for name in METRIC_NAMES if evidence[name]}
            for name in present:
                evidence_counts[name] += 1
            if present.intersection({"L", "L_raw", "L2"}) and "M" not in present and "k" not in present:
                l_only_missing_mk += 1
        total = len(records)
        return {
            "schemaVersion": SCHEMA_VERSION,
            "total": total,
            "locked": locked_count,
            "draft": draft_count,
            "measurement": measurement_count,
            "trainingEligible": training_count,
            "bySource": dict(sorted(by_source.items())),
            "byQuality": dict(sorted(by_quality.items())),
            "byInputOrigin": dict(sorted(by_origin.items())),
            "byTrainingUse": dict(sorted(by_training.items())),
            "evidence": evidence_counts,
            "lOnlyMissingMK": l_only_missing_mk,
        }

    def _selected_envelopes(
        self,
        project_id: str | None,
        include_all_projects: bool,
    ) -> list[dict[str, Any]]:
        with self._mutex:
            project_ids, cross = self._resolve_read_projects(project_id, include_all_projects)
            if not cross:
                return [self._load_project_locked(project_ids[0])]
            environments: list[dict[str, Any]] = []
            for key in project_ids:
                env = self._load_project_key_locked(key, fallback_project_id=None)
                if env is not None:
                    environments.append(env)
            environments.sort(key=lambda env: env["projectId"])
            return environments

    def _bundle(
        self,
        kind: str,
        project_id: str | None,
        include_all_projects: bool,
    ) -> dict[str, Any]:
        environments = self._selected_envelopes(project_id, include_all_projects)
        projects: list[dict[str, Any]] = []
        record_count = 0
        for env in environments:
            records = env.get("records", [])
            record_count += len(records)
            projects.append(
                {
                    "projectId": env["projectId"],
                    "projectName": env["projectName"],
                    "revision": env.get("revision", 0),
                    "updatedAt": env.get("updatedAt"),
                    "records": records,
                }
            )
        bundle: dict[str, Any] = {
            "schemaVersion": SCHEMA_VERSION,
            "kind": kind,
            "projects": projects,
            "summary": {
                "projectCount": len(projects),
                "recordCount": record_count,
            },
        }
        timestamp_key = "capturedAt" if kind == SNAPSHOT_KIND else "exportedAt"
        bundle[timestamp_key] = _now_iso()
        return bundle

    def snapshot(
        self,
        project_id: str | None = None,
        *,
        include_all_projects: bool = False,
    ) -> dict[str, Any]:
        """返回可审计、完整、不减量的数据池快照（不含待完成提交）。"""

        return self._bundle(SNAPSHOT_KIND, project_id, include_all_projects)

    def export(
        self,
        project_id: str | None = None,
        *,
        include_all_projects: bool = False,
    ) -> dict[str, Any]:
        """导出完整 JSON 对象；默认仅当前工程，显式选择才跨工程。"""

        return self._bundle(EXPORT_KIND, project_id, include_all_projects)

    def write_export(
        self,
        path: Any,
        project_id: str | None = None,
        *,
        include_all_projects: bool = False,
    ) -> Path:
        target = _expand_path(path)
        payload = self.export(project_id, include_all_projects=include_all_projects)
        _atomic_write_bytes(target, _dump_bytes(payload))
        return target
    @staticmethod
    def _decode_import_payload(payload: Any) -> dict[str, Any]:
        if isinstance(payload, Mapping):
            obj = _json_clone(payload, "importPayload")
        elif isinstance(payload, Path):
            try:
                raw = payload.read_bytes()
            except OSError as exc:
                raise ValidationError("无法读取导入文件：%s" % exc) from exc
            try:
                obj = json.loads(raw.decode("utf-8-sig"), parse_constant=_reject_json_constant)
            except (UnicodeError, json.JSONDecodeError, ValueError) as exc:
                raise ValidationError("导入文件不是有效 JSON：%s" % exc) from exc
        elif isinstance(payload, str):
            stripped = payload.strip()
            try:
                if stripped.startswith("{"):
                    obj = json.loads(stripped, parse_constant=_reject_json_constant)
                else:
                    raw = Path(stripped).read_bytes()
                    obj = json.loads(raw.decode("utf-8-sig"), parse_constant=_reject_json_constant)
            except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
                raise ValidationError("导入 JSON 或文件不可用：%s" % exc) from exc
        else:
            raise ValidationError("导入内容必须是对象、JSON 字符串或文件路径")
        if not isinstance(obj, dict):
            raise ValidationError("导入对象必须是 JSON 对象")
        if "schemaVersion" not in obj:
            raise ValidationError("导入对象缺 schemaVersion")
        version = obj.get("schemaVersion")
        if isinstance(version, bool) or not isinstance(version, int) or version != SCHEMA_VERSION:
            raise SchemaVersionError(
                "不支持的导入 schemaVersion=%r，当前仅支持 %d" % (version, SCHEMA_VERSION)
            )
        kind = obj.get("kind")
        if kind == POOL_KIND:
            return {"projects": [obj]}
        if kind not in {EXPORT_KIND, SNAPSHOT_KIND}:
            raise ValidationError("不支持的导入 kind：%r" % (kind,))
        projects = obj.get("projects")
        if not isinstance(projects, list):
            raise ValidationError("导入对象 projects 必须是列表")
        return {"projects": projects}

    def import_data(
        self,
        payload: Any,
        *,
        target_project_id: str | None = None,
        target_project_name: str | None = None,
        on_conflict: str = "update",
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """导入 export/snapshot JSON；按工程与运行来源更新同一记录。

        ``dry_run=True`` 只返回预计增改数，不写主文件也不创建备份。真实导入在
        每个受影响工程写盘前自动落备份，写后重新加载核数。
        """

        if on_conflict not in {"update", "skip", "error"}:
            raise ValidationError("on_conflict 只能是 update、skip 或 error")
        if not isinstance(dry_run, bool):
            raise ValidationError("dry_run 必须是布尔值")
        target_pid = (
            self._resolve_write_project(target_project_id) if target_project_id is not None else None
        )
        if target_project_name is not None:
            if not isinstance(target_project_name, str) or not target_project_name.strip():
                raise ValidationError("target_project_name 必须是非空字符串")
            target_project_name = target_project_name.strip()
        decoded = self._decode_import_payload(payload)
        raw_projects = decoded["projects"]
        if target_project_name is not None and target_pid is None and len(raw_projects) != 1:
            raise ValidationError("重命名导入时只能包含一个工程，或同时指定 target_project_id")

        groups: dict[str, dict[str, Any]] = {}
        for raw_project in raw_projects:
            if not isinstance(raw_project, Mapping):
                raise ValidationError("导入 projects 的每一项必须是对象")
            source_pid = _text_id(raw_project.get("projectId"), "projects[].projectId")
            target_pid_for_group = target_pid or source_pid
            raw_name = raw_project.get("projectName")
            if raw_name is not None and (not isinstance(raw_name, str) or not raw_name.strip()):
                raise ValidationError("导入 projectName 必须是非空字符串")
            records = raw_project.get("records")
            if not isinstance(records, list):
                raise ValidationError("导入工程 records 必须是列表")
            group = groups.setdefault(
                target_pid_for_group,
                {
                    "projectId": target_pid_for_group,
                    "payloadProjectName": target_project_name or (raw_name.strip() if raw_name else None),
                    "records": [],
                },
            )
            if group["payloadProjectName"] is None and raw_name:
                group["payloadProjectName"] = raw_name.strip()
            group["records"].extend(records)

        now = _now_iso()
        with self._mutex:
            plans: list[dict[str, Any]] = []
            conflicts: list[str] = []
            for pid in sorted(groups):
                group = groups[pid]
                env = self._load_project_locked(pid)
                desired_name = (
                    target_project_name
                    or group["payloadProjectName"]
                    or env.get("projectName")
                    or pid
                )
                desired_name = _project_name(desired_name, pid)
                plan_env = _json_clone(env, "project")
                before_count = len(plan_env.get("records", []))
                name_changed = plan_env.get("projectName") != desired_name
                plan_env["projectName"] = desired_name
                by_identity: dict[tuple[str, str], int] = {}
                by_sample_id: dict[str, int] = {}
                pending_keys = {(s["runId"], s["sourceKey"]) for s in plan_env["submissions"]}
                reserved_ids = {s["submissionId"] for s in plan_env["submissions"]}
                for index, record in enumerate(plan_env.get("records", [])):
                    by_identity[(record["runId"], record["sourceKey"])] = index
                    by_sample_id[record["sampleId"]] = index
                    reserved_ids.add(record["submissionId"])
                counters = {
                    "added": 0,
                    "updated": 0,
                    "unchanged": 0,
                    "skippedLocked": 0,
                    "skippedExisting": 0,
                }
                for raw_record in group["records"]:
                    normalized = _normalize_import_record(
                        raw_record,
                        target_project_id=pid,
                        target_project_name=desired_name,
                        now=now,
                    )
                    identity = (normalized["runId"], normalized["sourceKey"])
                    existing_index = by_identity.get(identity)
                    if existing_index is not None:
                        existing = plan_env["records"][existing_index]
                        if _record_signature(existing) == _record_signature(normalized):
                            counters["unchanged"] += 1
                            continue
                        if existing.get("locked"):
                            counters["skippedLocked"] += 1
                            continue
                        if on_conflict == "skip":
                            counters["skippedExisting"] += 1
                            continue
                        if on_conflict == "error":
                            conflicts.append(
                                "%s/%s/%s" % (pid, normalized["sourceKey"], normalized["runId"])
                            )
                            continue
                        _check_source_class(existing, _is_measurement_source(normalized["source"]))
                        candidate = _json_clone(normalized, "record")
                        candidate["sampleId"] = existing["sampleId"]
                        candidate["submissionId"] = existing.get(
                            "submissionId", candidate["submissionId"]
                        )
                        candidate["createdAt"] = existing["createdAt"]
                        candidate["submittedAt"] = existing["submittedAt"]
                        candidate["updatedAt"] = now
                        candidate["revision"] = int(existing["revision"]) + 1
                        plan_env["records"][existing_index] = candidate
                        counters["updated"] += 1
                        continue
                    # complete() 按 submissionId 路由，导入不能占用在途快照或其他记录的回调。
                    if identity in pending_keys or normalized["submissionId"] in reserved_ids:
                        conflicts.append("%s/%s/%s 提交标识已占用" % (pid, normalized["sourceKey"], normalized["runId"]))
                        continue
                    reserved_ids.add(normalized["submissionId"])
                    sample_id = normalized["sampleId"]
                    if sample_id in by_sample_id:
                        raise ValidationError("导入样本 sampleId 冲突：%s" % sample_id)
                    new_index = len(plan_env["records"])
                    plan_env["records"].append(normalized)
                    by_identity[identity] = new_index
                    by_sample_id[sample_id] = new_index
                    counters["added"] += 1
                changed = bool(
                    name_changed
                    or counters["added"]
                    or counters["updated"]
                )
                plans.append(
                    {
                        "projectId": pid,
                        "projectName": desired_name,
                        "env": plan_env,
                        "before": before_count,
                        "after": len(plan_env["records"]),
                        "changed": changed,
                        "backup": None,
                        "persistedCount": None,
                        **counters,
                    }
                )
            if conflicts:
                raise ImportConflictError("导入冲突：%s" % ", ".join(conflicts))
            if not dry_run:
                for plan in plans:
                    if plan["changed"]:
                        _saved, backup = self._save_project_locked(plan["projectId"], plan["env"])
                        plan["backup"] = str(backup)
                        persisted = self._load_project_locked(plan["projectId"])
                        persisted_count = len(persisted.get("records", []))
                        if persisted_count != plan["after"]:
                            raise CorruptionError(
                                "导入后核数不一致：%s 期望 %d，实际 %d"
                                % (plan["projectId"], plan["after"], persisted_count)
                            )
                        plan["persistedCount"] = persisted_count
                    else:
                        plan["persistedCount"] = plan["before"]
            report_projects: list[dict[str, Any]] = []
            totals = {
                "added": 0,
                "updated": 0,
                "unchanged": 0,
                "skippedLocked": 0,
                "skippedExisting": 0,
            }
            for plan in plans:
                item = {
                    "projectId": plan["projectId"],
                    "projectName": plan["projectName"],
                    "before": plan["before"],
                    "after": plan["after"],
                    "added": plan["added"],
                    "updated": plan["updated"],
                    "unchanged": plan["unchanged"],
                    "skippedLocked": plan["skippedLocked"],
                    "skippedExisting": plan["skippedExisting"],
                    "backup": plan["backup"],
                    "persistedCount": plan["persistedCount"],
                }
                report_projects.append(item)
                for key in totals:
                    totals[key] += int(plan[key])
            return {
                "schemaVersion": SCHEMA_VERSION,
                "kind": "wpt-data-pool-import-report",
                "ok": True,
                "dryRun": dry_run,
                "projects": report_projects,
                **totals,
            }

    import_records = import_data
    import_bundle = import_data


# 对外别名：调用方既可写 DataPool，也可写 WptDataPool。
WptDataPool = DataPool


def open_pool(
    data_dir: Any = None,
    *,
    pool_dir: Any = None,
    current_project_id: str | None = None,
    max_backups: int = 5,
) -> DataPool:
    return DataPool(
        data_dir,
        pool_dir=pool_dir,
        current_project_id=current_project_id,
        max_backups=max_backups,
    )


__all__ = [
    "ALL_PROJECTS",
    "DataPool",
    "DataPoolError",
    "CorruptionError",
    "ImportConflictError",
    "LockedRecordError",
    "RecordNotFoundError",
    "SCHEMA_VERSION",
    "SchemaVersionError",
    "Submission",
    "SubmissionNotFoundError",
    "ValidationError",
    "WptDataPool",
    "extract_evidence",
    "open_pool",
    "resolve_data_dir",
    "resolve_pool_dir",
    "standard_data_dir",
]
