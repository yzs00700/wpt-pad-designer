# -*- coding: utf-8 -*-
"""Pure thermal payload -> Icepak model spec.

This module deliberately does not import pyAEDT, so the payload rules can be
tested without AEDT.  The important P0 rule is: a legal numeric zero is not a
missing value.  Only an absent/blank field falls back to a default.
"""
from __future__ import annotations

import copy
import math
from collections.abc import Mapping

DEFAULT_AMBIENT_C = 25.0
DEFAULT_BASE_HTC = 10.0
DEFAULT_AREA_FACTOR = 2.83
DEFAULT_TIM_K = 1.5
DEFAULT_LAYER_MM = {
    "ins": 0.25,
    "tim": 0.50,
    "fer": 3.0,
    "alu": 3.0,
}

_TRUE = {True, 1, 1.0, "1", "true", "yes", "on"}
_FALSE = {False, 0, 0.0, "0", "false", "no", "off"}


def _number(q, *keys, default=None, positive=False, nonnegative=False):
    """Read the first present numeric key; preserve zero.

    A missing key, None, or blank string means "not supplied" and returns the
    default.  A supplied value is parsed and checked, never replaced because it
    happens to be 0.
    """
    for key in keys:
        if key not in q:
            continue
        raw = q[key]
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError("%s 必须是数值" % key) from exc
        if not math.isfinite(value):
            raise ValueError("%s 必须是有限数值" % key)
        if positive and value <= 0:
            raise ValueError("%s 必须 > 0" % key)
        if nonnegative and value < 0:
            raise ValueError("%s 必须 >= 0" % key)
        return value
    return default


def _flag(q, key, default=False):
    if key not in q or q[key] is None or (isinstance(q[key], str) and not q[key].strip()):
        return bool(default)
    raw = q[key]
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)) and raw in (0, 1):
        return bool(raw)
    text = str(raw).strip().lower()
    if text in _TRUE:
        return True
    if text in _FALSE:
        return False
    raise ValueError("%s 必须是布尔值" % key)


def _layer(requested_on, thickness):
    thickness = float(thickness)
    active = bool(requested_on) and thickness > 0
    reason = "active" if active else ("off" if not requested_on else "zero thickness")
    return {
        "requested_on": bool(requested_on),
        "on": active,
        "thickness_mm": thickness,
        "model_thickness_mm": thickness if active else 0.0,
        "reason": reason,
    }


def build_thermal_spec(q) -> dict:
    """Return a validated, JSON-friendly thermal model spec.

    Raises TypeError for a non-mapping payload and ValueError for non-finite or
    physically invalid numbers.  The original payload is copied into
    ``input_snapshot`` so a job/report can prove what was requested.
    """
    if not isinstance(q, Mapping):
        raise TypeError("thermal payload 必须是 JSON 对象")

    raw_shape = str(q.get("ferShape") or "round").strip().lower()
    eq = math.sqrt(4.0 / math.pi) if raw_shape in ("square", "sq") else 1.0

    od = _number(q, "OD", default=250.0, positive=True)
    id_ = _number(q, "ID", default=120.0, nonnegative=True)
    if id_ >= od:
        raise ValueError("ID 必须小于 OD")
    dfer = _number(q, "Dfer", default=300.0, positive=True)
    dfer_l = _number(q, "DferL", default=dfer, positive=True)
    dalu = _number(q, "Dalu", default=291.0, positive=True)
    dalu_l = _number(q, "DaluL", default=dalu, positive=True)
    tim_d = _number(q, "timD", default=dalu, positive=True)
    tim_l = _number(q, "timL", default=tim_d, positive=True)
    coil_h = _number(q, "coilH", "coil_h", default=4.0, positive=True)
    gap = _number(q, "gap", default=30.0, nonnegative=True)
    fer_r = _number(q, "ferR", default=0.0, nonnegative=True)

    ins_t = _number(q, "ins", default=DEFAULT_LAYER_MM["ins"], nonnegative=True)
    tim_t = _number(q, "tim", default=DEFAULT_LAYER_MM["tim"], nonnegative=True)
    fer_t = _number(q, "tf", default=DEFAULT_LAYER_MM["fer"], nonnegative=True)
    alu_t = _number(q, "ta", default=DEFAULT_LAYER_MM["alu"], nonnegative=True)
    tim_k = _number(q, "timK", default=DEFAULT_TIM_K, positive=True)

    layers = {
        "ins": _layer(_flag(q, "insOn", True), ins_t),
        "tim": _layer(_flag(q, "timOn", True), tim_t),
        "fer": _layer(_flag(q, "ferOn", True), fer_t),
        "alu": _layer(_flag(q, "aluOn", True), alu_t),
    }

    cool = str(q.get("cool") or "passive").strip().lower()
    if cool not in ("active", "passive"):
        raise ValueError("cool 必须是 active 或 passive")
    alu_type = str(q.get("aluType") or "heatsink").strip().lower()
    if alu_type not in ("heatsink", "plate"):
        raise ValueError("aluType 必须是 heatsink 或 plate")
    fan = str(q.get("fan") or "auto").strip() or "auto"
    fan_q = _number(q, "fanQ", "fan_q", default=0.0, nonnegative=True)
    h_eff = _number(q, "hEff", "h_eff", default=None, positive=True)
    base_htc = _number(q, "baseHtc", "base_htc", default=None, positive=True)
    area_factor = _number(q, "areaFactor", "area_factor", default=DEFAULT_AREA_FACTOR, positive=True)
    if alu_type == "plate":
        area_factor = 1.0

    contact_r = _number(q, "contactR", "contact_r", default=0.0, nonnegative=True)
    calibrated = _flag(q, "htcCalibrated", False)
    radiation = _flag(q, "radiation", False)

    if cool == "active" and h_eff is not None:
        base_htc = h_eff
        htc_source = "hEff-analytical"
        htc_note = "主动风冷 hEff 来自页面解析估算，未标定；热签核仍为 NOT_VERIFIED"
    elif cool == "active" and base_htc is not None:
        htc_source = "active-no-hEff"
        htc_note = "主动风冷缺少 hEff，按 baseHtc 建模；风冷未真正进入边界，NOT_VERIFIED"
    elif cool == "active":
        base_htc = DEFAULT_BASE_HTC
        htc_source = "default-active-no-hEff"
        htc_note = "主动风冷缺少 hEff/baseHtc，退回自然对流默认值，NOT_VERIFIED"
    elif base_htc is not None:
        htc_source = "baseHtc-passive"
        htc_note = "自然对流按 baseHtc 建模；未做实测标定"
    else:
        base_htc = DEFAULT_BASE_HTC
        htc_source = "default-passive"
        htc_note = "自然对流默认 HTC=10 W/m2K；未做实测标定"

    htc_convection = base_htc * area_factor
    effective_htc = 1.0 / (1.0 / max(htc_convection, 1e-9) + contact_r)
    htc_status = "CALIBRATED" if calibrated else "NOT_VERIFIED"
    htc = {
        "base_W_m2K": base_htc,
        "area_factor": area_factor,
        "convection_W_m2K": htc_convection,
        "effective_W_m2K": effective_htc,
        "contact_R_m2K_W": contact_r,
        "source": htc_source,
        "calibrated": bool(calibrated),
        "status": htc_status,
        "note": htc_note,
        "cool": cool,
        "fan": fan,
        "fanQ_m3h": fan_q,
        "hEff_W_m2K": h_eff,
    }

    loss_coil = _number(q, "loss_coil", "loss_coil_W", default=0.0, nonnegative=True)
    loss_rx = _number(q, "loss_coil_rx", default=None, nonnegative=True)
    if loss_rx is None:
        loss_rx = loss_coil
    loss_alu = _number(q, "loss_alu", default=0.0, nonnegative=True)
    loss_fer = _number(q, "loss_fer", default=0.0, nonnegative=True)
    losses = {
        "coil_tx_W": loss_coil,
        "coil_rx_W": loss_rx,
        "aluminum_both_W": loss_alu * 2.0 if layers["alu"]["on"] else 0.0,
        "core_both_range_W": [loss_fer * 2.0, loss_fer * 2.0] if layers["fer"]["on"] else [0.0, 0.0],
    }

    mesh_type = int(_number(q, "meshType", default=3, positive=True))
    if mesh_type not in (1, 2, 3):
        raise ValueError("meshType 必须是 1/2/3")
    full_model = _flag(q, "fullModel", False)
    label = str(q.get("label") or "core_live")

    geometry = {
        "OD": od,
        "ID": id_,
        "Dfer": dfer * eq,
        "DferL": dfer_l * eq,
        "Dalu": dalu * eq,
        "DaluL": dalu_l * eq,
        "timD": tim_d * eq,
        "timL": tim_l * eq,
        "ferShape": "round",
        "raw_shape": raw_shape,
        "ferR": fer_r,
        "coil_h": coil_h,
        "gap": gap,
        "ins_t": ins_t,
        "tim_t": tim_t,
        "fer_t": fer_t,
        "alu_t": alu_t,
    }

    return {
        "ambient_C": _number(q, "ambient", "ambient_C", default=DEFAULT_AMBIENT_C),
        "geometry": geometry,
        "layers": layers,
        "losses": losses,
        "tim_k_W_mK": tim_k,
        "base_htc_W_m2K": base_htc,
        "area_factor": area_factor,
        "contact_R_m2K_W": contact_r,
        "htc_convection_W_m2K": htc_convection,
        "effective_htc_W_m2K": effective_htc,
        "htc": htc,
        "htc_source": htc_source,
        "htc_status": htc_status,
        "htc_calibrated": bool(calibrated),
        "radiation": bool(radiation),
        "cool": cool,
        "fan": fan,
        "fanQ_m3h": fan_q,
        "hEff_W_m2K": h_eff,
        "alu_type": alu_type,
        "mesh_type": mesh_type,
        "full_model": full_model,
        "label": label,
        "input_snapshot": copy.deepcopy(dict(q)),
        "raw_shape": raw_shape,
    }
