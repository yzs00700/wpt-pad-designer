# -*- coding: utf-8 -*-
"""WPT Pad 的无 AEDT 契约层。

CI 只验证解析/契约/接口，不启动 Maxwell/Icepak。真正的求解仍在
wpt_bridge.py / wpt_bridge_3d.py / wpt_icepak_thermal.py 中执行。
"""
from __future__ import annotations

import math
from typing import Iterable, Mapping

from wpt_thermal_spec import build_thermal_spec
from wpt_structure import normalize_inputs, structure_shape, validate_structure

# 2026-12：DD/DDQ/BP 仍暂停；2026 R2 的分阶段开关集中在 wpt_structure.py。
# 这里保留常量给旧调用方；Phase 2 开放 DD 时以 wpt_structure.STRUCTURE_ENABLED 为准。
DD_PAUSED = True
SHAPES = ("circ", "sq", "rect", "dd")
SIDES = ("tx", "rx", "both", "compare")
STATUSES = ("PASS", "WARN", "FAIL", "NOT_VERIFIED", "NOT_RUN")

_3D_NUMERIC_KEYS = (
    "OD", "ID", "N", "gap", "freq", "tf", "ta", "Dfer", "DferL", "Dalu",
    "DaluL", "timD", "timL", "ins", "tim", "ferMu", "aluSig", "coilH",
    "tile", "gapTile", "copperEqD", "bundleOD", "lead_mm",
    "geomLout", "geomWout",
)


def _as_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _present(q: Mapping, key: str) -> bool:
    if key not in q or q[key] is None:
        return False
    return not (isinstance(q[key], str) and not q[key].strip())


def _finite_number(q: Mapping, key: str):
    if not _present(q, key):
        return None
    value = _as_float(q[key])
    if value is None or not math.isfinite(value):
        return None
    return value


def validate_3d_payload(q: Mapping) -> list[str]:
    """Return a list of contract errors for a /solve3d payload."""
    errors: list[str] = []
    if not isinstance(q, Mapping):
        return ["payload 必须是 JSON 对象"]

    shape = str(q.get("shape") or "").strip().lower()
    structure_type = str(q.get("structureType") or "").strip().lower()
    side = str(q.get("side") or "both").strip().lower()
    if not shape and not structure_type and not q.get("coilShape"):
        errors.append("shape 必须是 circ/sq/rect（DD 系列暂停）")
    elif shape and shape not in SHAPES and not structure_type:
        errors.append("shape 必须是 circ/sq/rect（DD 系列暂停）")
    else:
        errors.extend(validate_structure(q))
        shape = structure_shape(q)
    if side not in SIDES:
        errors.append("side 必须是 tx/rx/both/compare")

    for key in _3D_NUMERIC_KEYS:
        if _present(q, key) and _finite_number(q, key) is None:
            errors.append("%s 必须是有限数值" % key)

    n = _finite_number(q, "N")
    gap = _finite_number(q, "gap")
    freq = _finite_number(q, "freq")
    if n is None or n < 1 or abs(n - round(n)) > 1e-9:
        errors.append("N 必须是正整数")
    if gap is None or gap <= 0:
        errors.append("gap 必须 > 0 mm")
    if freq is None or freq <= 0:
        errors.append("freq 必须 > 0 Hz")

    if shape == "circ":
        od = _finite_number(q, "OD")
        id_ = _finite_number(q, "ID")
        if od is None or od <= 0:
            errors.append("圆形 OD 必须 > 0")
        if id_ is None or id_ < 0 or (od is not None and id_ >= od):
            errors.append("圆形 ID 必须 >= 0 且 < OD")
    elif shape in ("sq", "rect"):
        lo = _finite_number(q, "geomLout")
        wo = _finite_number(q, "geomWout")
        if lo is None or lo <= 0 or wo is None or wo <= 0:
            errors.append("矩形/方形 geomLout/geomWout 必须 > 0")
        if shape == "sq" and lo is not None and wo is not None and abs(lo - wo) > 1e-6:
            errors.append("方形要求 geomLout == geomWout")

    rx = q.get("rx")
    if rx is not None:
        if not isinstance(rx, Mapping):
            errors.append("rx 必须是对象或 null")
        else:
            rx_shape = str(rx.get("shape") or "circ").strip().lower()
            if rx_shape != "circ":
                errors.append("3D 分侧 RX 目前仅支持圆形（shape=circ）")
            if shape and shape != "circ":
                errors.append("3D 分侧目前仅支持圆形 TX+RX（TX shape 必须为 circ）")
            for key in ("OD", "ID", "N", "tf", "ta", "Dfer", "DferL", "Dalu", "DaluL",
                        "timD", "timL", "ins", "tim", "ferMu", "aluSig", "coilH", "tile",
                        "gapTile", "copperEqD", "bundleOD", "lead_mm"):
                if _present(rx, key) and _finite_number(rx, key) is None:
                    errors.append("rx.%s 必须是有限数值" % key)
            rn = _finite_number(rx, "N")
            if rn is not None and (rn < 1 or abs(rn - round(rn)) > 1e-9):
                errors.append("rx.N 必须是正整数")
            rod = _finite_number(rx, "OD")
            rid = _finite_number(rx, "ID")
            if rod is not None and rod <= 0:
                errors.append("rx.OD 必须 > 0")
            if rid is not None and rod is not None and (rid < 0 or rid >= rod):
                errors.append("rx.ID 必须 >= 0 且 < rx.OD")

    return list(dict.fromkeys(errors))


def validate_thermal_payload(q: Mapping) -> list[str]:
    """Thermal requests are contract-checked without importing Icepak."""
    if not isinstance(q, Mapping):
        return ["payload 必须是 JSON 对象"]
    errors: list[str] = []
    has_ambient = any(k in q for k in ("ambient", "ambient_C"))
    if not has_ambient:
        errors.append("thermal 需要 ambient 或 ambient_C")
    has_loss = any(k in q for k in ("loss_coil", "loss_coil_W", "losses_W", "Pcu"))
    if not has_loss:
        errors.append("thermal 至少需要 loss_coil 或 losses_W")
    try:
        build_thermal_spec(q)
    except (TypeError, ValueError) as exc:
        errors.append(str(exc))
    return list(dict.fromkeys(errors))


def verdict_status(statuses: Iterable[str]) -> str:
    """Canonical acceptance-card precedence: FAIL > NOT_VERIFIED > WARN > PASS."""
    vals = [str(s or "").upper() for s in statuses]
    if any(s == "FAIL" for s in vals):
        return "FAIL"
    if any(s in ("NOT_VERIFIED", "NOT_RUN") for s in vals):
        return "NOT_VERIFIED"
    if any(s == "WARN" for s in vals):
        return "WARN"
    return "PASS"


def vc_cn(status: str) -> str:
    return {
        "PASS": "合格",
        "WARN": "警告",
        "FAIL": "不合格",
        "NOT_VERIFIED": "未验证",
        "NOT_RUN": "未运行",
    }.get(str(status or "").upper(), str(status or ""))


def finite(value) -> bool:
    return _as_float(value) is not None and math.isfinite(float(value))
