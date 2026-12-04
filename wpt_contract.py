# -*- coding: utf-8 -*-
"""WPT Pad 的无 AEDT 契约层。

CI 只验证解析/契约/接口，不启动 Maxwell/Icepak。真正的求解仍在
wpt_bridge.py / wpt_bridge_3d.py / wpt_icepak_thermal.py 中执行。
"""
from __future__ import annotations

import math
from typing import Iterable, Mapping

# 2026-12-04：DD/DDQ/BP 开发暂停；桥接层也拒绝新的 DD 系列作业。
DD_PAUSED = True
SHAPES = ("circ", "sq", "rect", "dd")
SIDES = ("tx", "rx", "both", "compare")
STATUSES = ("PASS", "WARN", "FAIL", "NOT_VERIFIED", "NOT_RUN")


def _as_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def validate_3d_payload(q: Mapping) -> list[str]:
    """Return a list of contract errors for a /solve3d payload."""
    errors: list[str] = []
    if not isinstance(q, Mapping):
        return ["payload 必须是 JSON 对象"]

    shape = str(q.get("shape") or "").strip().lower()
    side = str(q.get("side") or "both").strip().lower()
    if shape not in SHAPES:
        errors.append("shape 必须是 circ/sq/rect（DD 系列暂停）")
    if side not in SIDES:
        errors.append("side 必须是 tx/rx/both/compare")
    if shape == "dd" and DD_PAUSED:
        errors.append("DD/DDQ/BP 开发暂停（延期），桥接拒绝新的 DD 系列 3D 作业")

    n = _as_float(q.get("N"))
    gap = _as_float(q.get("gap"))
    freq = _as_float(q.get("freq"))
    if n is None or n < 1 or abs(n - round(n)) > 1e-9:
        errors.append("N 必须是正整数")
    if gap is None or gap <= 0:
        errors.append("gap 必须 > 0 mm")
    if freq is None or freq <= 0:
        errors.append("freq 必须 > 0 Hz")

    if shape == "circ":
        od = _as_float(q.get("OD"))
        id_ = _as_float(q.get("ID"))
        if od is None or od <= 0:
            errors.append("圆形 OD 必须 > 0")
        if id_ is None or id_ < 0 or (od is not None and id_ >= od):
            errors.append("圆形 ID 必须 >= 0 且 < OD")
    elif shape in ("sq", "rect"):
        lo = _as_float(q.get("geomLout"))
        wo = _as_float(q.get("geomWout"))
        if lo is None or lo <= 0 or wo is None or wo <= 0:
            errors.append("矩形/方形 geomLout/geomWout 必须 > 0")
        if shape == "sq" and lo is not None and wo is not None and abs(lo - wo) > 1e-6:
            errors.append("方形要求 geomLout == geomWout")

    return errors


def validate_thermal_payload(q: Mapping) -> list[str]:
    """Thermal requests are contract-checked without importing Icepak."""
    if not isinstance(q, Mapping):
        return ["payload 必须是 JSON 对象"]
    errors: list[str] = []
    if _as_float(q.get("ambient")) is None and _as_float(q.get("ambient_C")) is None:
        errors.append("thermal 需要 ambient 或 ambient_C")
    has_loss = any(k in q for k in ("loss_coil", "loss_coil_W", "losses_W", "Pcu"))
    if not has_loss:
        errors.append("thermal 至少需要 loss_coil 或 losses_W")
    return errors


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
