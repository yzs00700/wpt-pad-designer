# -*- coding: utf-8 -*-
"""结构分类、校验与旧工程迁移（2026 R2 Phase 0）。

单一事实来源：
- ``structureType``：single / array / dd / ddq / legacy_bp
- ``coilShape``：circ / sq / rect（仅单线圈与线性阵列的单只线圈）
- ``array*``：阵列数量、摆放方式、中心距/搭接量、安装平面高度差、当前选通 TX
- ``nLayer``：仍是单只线圈的绕线层数，不参与结构分类，禁止挪用为阵列层数

本模块只做数据模型与校验，不启动 AEDT、不改变求解数值。
Phase 0 阶段 array / dd / ddq 入口仍关闭；开放时只改 ``STRUCTURE_ENABLED``，
真实求解能力另由 3D 模块和 Gate 证据决定。
"""
from __future__ import annotations

from typing import Mapping

SCHEMA_VERSION = 2
STRUCTURE_TYPES = ("single", "array", "dd", "ddq", "legacy_bp")
COIL_SHAPES = ("circ", "sq", "rect")
ARRAY_LAYOUTS = ("tile", "stack")
ARRAY_COUNTS = (2, 3)

# 分阶段开放；Phase 0 只建模型，入口保持关闭。
STRUCTURE_ENABLED = {
    "single": True,
    "array": False,
    "dd": False,
    "ddq": False,
    "legacy_bp": False,
}

_STRUCTURE_SHAPE = {
    "single": None,      # 由 coilShape 决定
    "array": "rect",     # 首版阵列只用矩形单只线圈；求解入口 Phase 3 才开
    "dd": "dd",
    "ddq": "dd",
    "legacy_bp": "dd",
}
_DD_TYPE = {"dd": "dd", "ddq": "ddq", "legacy_bp": "bp"}


def _text(value) -> str:
    return str(value or "").strip().lower()


def _int(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not number.is_integer():
        return None
    return int(number)


def derive_structure(data: Mapping) -> dict:
    """从显式字段或旧 ``shape + ddType`` 推导结构，不修改入参。"""
    if not isinstance(data, Mapping):
        return {"structureType": "", "coilShape": "", "legacyShape": "", "ddType": ""}
    shape = _text(data.get("shape"))
    dd_type = _text(data.get("ddType"))
    structure = _text(data.get("structureType"))
    if structure not in STRUCTURE_TYPES:
        if shape == "dd":
            if dd_type == "ddq":
                structure = "ddq"
            elif dd_type == "bp":
                structure = "legacy_bp"
            else:
                structure = "dd"
        elif shape in COIL_SHAPES:
            structure = "single"
        else:
            structure = ""
    coil = _text(data.get("coilShape"))
    if coil not in COIL_SHAPES:
        coil = shape if shape in COIL_SHAPES else ""
    if structure == "single" and not coil:
        coil = "circ"
    if structure in ("dd", "ddq", "legacy_bp"):
        coil = ""
    if structure == "array" and not coil:
        coil = "rect"
    return {
        "structureType": structure,
        "coilShape": coil,
        "legacyShape": shape,
        "ddType": dd_type or _DD_TYPE.get(structure, ""),
    }


def structure_shape(data: Mapping) -> str:
    """返回桥接层兼容用的旧 ``shape``；无法判定时返回空串。"""
    info = derive_structure(data)
    structure = info["structureType"]
    if structure == "single":
        return info["coilShape"] or "circ"
    if structure == "array":
        return info["coilShape"] or "rect"
    return _STRUCTURE_SHAPE.get(structure) or _text(data.get("shape"))


def normalize_inputs(data: Mapping) -> dict:
    """在内存中补齐新字段；不删除旧字段，不改变任何几何数值。"""
    if not isinstance(data, Mapping):
        return {}
    out = dict(data)
    info = derive_structure(data)
    structure = info["structureType"]
    if not structure:
        return out
    out["structureType"] = structure
    if structure in ("single", "array"):
        out["coilShape"] = info["coilShape"] or "circ"
        if not _text(out.get("shape")):
            out["shape"] = out["coilShape"]
    else:
        out["ddType"] = info["ddType"]
        if not _text(out.get("shape")):
            out["shape"] = "dd"
        out.pop("coilShape", None)
    if structure == "array":
        out.setdefault("arrayLayout", "tile")
        out.setdefault("arrayCount", 2)
        out.setdefault("arrayActiveTx", 1)
    return out


def normalize_project(project: Mapping, persist: bool = False) -> dict:
    """迁移旧工程：只在内存补字段；``persist=True`` 时才写 schema_version。

    几何数值、结果、运行记录一律不改。
    """
    if not isinstance(project, Mapping):
        return project
    out = dict(project)
    inputs = out.get("input")
    if isinstance(inputs, Mapping):
        migrated = normalize_inputs(inputs)
        if migrated != inputs:
            out["input"] = migrated
    if persist:
        out["schema_version"] = SCHEMA_VERSION
    return out


def validate_structure(data: Mapping) -> list[str]:
    """返回结构字段错误；不负责几何数值校验（由契约层继续做）。"""
    if not isinstance(data, Mapping):
        return ["payload 必须是 JSON 对象"]
    errors: list[str] = []
    explicit = _text(data.get("structureType"))
    if explicit and explicit not in STRUCTURE_TYPES:
        return ["structureType 必须是 single/array/dd/ddq/legacy_bp"]

    info = derive_structure(data)
    structure = info["structureType"]
    shape = _text(data.get("shape"))
    coil = info["coilShape"]

    if not structure:
        return ["无法判定 structureType；请给 structureType 或合法 shape"]

    if structure == "legacy_bp":
        errors.append("BP 已从新方案移除，历史工程只读；不能新建 3D 求解")
    elif structure == "array":
        if not STRUCTURE_ENABLED["array"]:
            errors.append("线性阵列尚未开放（Phase 3）；当前只支持单线圈与 DD 系列")
    elif structure in ("dd", "ddq"):
        if not STRUCTURE_ENABLED[structure]:
            errors.append("DD/DDQ/BP 开发暂停（延期），桥接拒绝新的 DD 系列 3D 作业")

    if structure == "single":
        if coil not in COIL_SHAPES:
            errors.append("coilShape 必须是 circ/sq/rect")
        if shape == "dd":
            errors.append("structureType=single 与 shape=dd 冲突")
        elif shape in COIL_SHAPES and coil and shape != coil:
            errors.append("structureType/coilShape 与 shape 不一致（%s/%s）" % (coil, shape))
    elif structure in ("dd", "ddq", "legacy_bp"):
        if shape and shape != "dd":
            errors.append("structureType=%s 要求 shape=dd（兼容字段）" % structure)
        dd_type = _text(data.get("ddType"))
        expected = _DD_TYPE[structure]
        if dd_type and dd_type != expected:
            errors.append("structureType=%s 要求 ddType=%s" % (structure, expected))

    if structure == "array":
        layout = _text(data.get("arrayLayout"))
        if layout and layout not in ARRAY_LAYOUTS:
            errors.append("arrayLayout 必须是 tile/stack")
        count = _int(data.get("arrayCount"))
        if count is not None and count not in ARRAY_COUNTS:
            errors.append("arrayCount 首版只支持 2 或 3")
        active = _int(data.get("arrayActiveTx"))
        if active is not None and (active < 1 or (count is not None and active > count)):
            errors.append("arrayActiveTx 必须在 1..arrayCount")

    return list(dict.fromkeys(errors))
