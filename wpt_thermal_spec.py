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


def _supplied(q, key) -> bool:
    """True when a payload actually carries a usable value for ``key``."""
    if key not in q:
        return False
    raw = q[key]
    return raw is not None and not (isinstance(raw, str) and not raw.strip())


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

    if _supplied(q, "timK") and _supplied(q, "tim_k"):
        top = _number(q, "timK", positive=True)
        mat = _number(q, "tim_k", positive=True)
        if abs(top - mat) > 1e-9:
            raise ValueError(
                "timK 与 tim_k 同时给出且不一致（%g vs %g）；请只给一个或给相同值" % (top, mat))

    coil_shape = str(q.get("shape") or q.get("coilShape") or "circ").strip().lower()
    coil_shape = {"circle": "circ", "round": "circ", "square": "sq",
                  "rectangle": "rect"}.get(coil_shape, coil_shape)
    if coil_shape not in ("circ", "sq", "rect"):
        raise ValueError("shape 必须是 circ/sq/rect")
    fer_shape = str(q.get("ferShape") or "round").strip().lower()
    fer_shape = {"sq": "square", "rect": "square"}.get(fer_shape, fer_shape)
    if fer_shape not in ("round", "square"):
        raise ValueError("ferShape 必须是 round/square")

    od = _number(q, "OD", default=250.0, positive=True)
    id_ = _number(q, "ID", default=120.0, nonnegative=True)
    if coil_shape == "circ" and id_ >= od:
        raise ValueError("ID 必须小于 OD")

    geom_lout = _number(q, "geomLout", default=None, positive=True)
    geom_wout = _number(q, "geomWout", default=None, positive=True)
    geom_lin = _number(q, "geomLin", default=None, nonnegative=True)
    geom_win = _number(q, "geomWin", default=None, nonnegative=True)
    geometry_fallback = None
    if coil_shape == "circ":
        coil_od, coil_id = od, id_
        source_l, source_w = od, od
        source_lin, source_win = id_, id_
    else:
        if geom_lout is None and geom_wout is None:
            # Legacy square payloads only carried OD/ID.  Treat them as the
            # outer/inner envelope, but record that this was a fallback.
            geom_lout = geom_wout = od
            geom_lin = geom_win = id_
            geometry_fallback = "geomLout/geomWout missing; OD/ID used as envelope"
        elif coil_shape == "sq" and geom_wout is None:
            geom_wout = geom_lout
        elif coil_shape == "sq" and geom_lout is None:
            geom_lout = geom_wout
        elif geom_lout is None or geom_wout is None:
            raise ValueError("矩形线圈需要同时提供 geomLout/geomWout")
        if (geom_lin is None) != (geom_win is None):
            raise ValueError("geomLin/geomWin 需同时提供或同时省略")
        if geom_lin is None:
            geom_lin = geom_win = 0.0
        if coil_shape == "sq" and abs(geom_lout - geom_wout) > 1e-6:
            raise ValueError("方形线圈要求 geomLout == geomWout")
        if geom_lin >= geom_lout or geom_win >= geom_wout:
            raise ValueError("内窗 geomLin/geomWin 必须小于 geomLout/geomWout")
        # Preserve the copper footprint: pi/4*(OD^2-ID^2) == L*W - Lin*Win.
        coil_od = math.sqrt(4.0 * geom_lout * geom_wout / math.pi)
        coil_id = math.sqrt(4.0 * geom_lin * geom_win / math.pi)
        source_l, source_w = geom_lout, geom_wout
        source_lin, source_win = geom_lin, geom_win
        if coil_id >= coil_od:
            raise ValueError("等效线圈内径必须小于外径")
    coil_lout, coil_wout = source_l, source_w
    coil_lin, coil_win = source_lin, source_win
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
    tim_k = _number(q, "timK", "tim_k", default=DEFAULT_TIM_K, positive=True)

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

    notes = []
    if coil_shape != "circ":
        notes.append("线圈按 %.1f×%.1f mm / 内窗 %.1f×%.1f mm 实体方环建（非逐匝螺旋；R 角未建）" % (
            source_l, source_w, source_lin, source_win))
    if fer_shape == "square":
        notes.append("方形磁板/铝板/绝缘按 %.1f×%.1f mm 实体方板建（R 角未建）" % (
            dfer_l, dfer))
    if not notes:
        notes.append("热几何按圆形实际尺寸建")
    geometry_note = "；".join(notes)
    geometry_mode = ("as-drawn-circle"
                     if coil_shape == "circ" and fer_shape == "round"
                     else "as-drawn-shape")
    geometry_build = {
        "mode": geometry_mode,
        "coil_shape": coil_shape,
        "ferrite_shape": fer_shape,
        "coil_build": "cylinder-ring" if coil_shape == "circ" else "rect-ring",
        "plate_build": "cylinder" if fer_shape == "round" else "box",
        "coil_source_outer_mm": [source_l, source_w],
        "coil_source_inner_mm": [source_lin, source_win],
        "equal_area_reference_diameter_mm": [coil_od, coil_id],
        "fallback": geometry_fallback,
    }

    geometry = {
        "OD": coil_od,
        "ID": coil_id,
        "Dfer": dfer,
        "DferL": dfer_l,
        "Dalu": dalu,
        "DaluL": dalu_l,
        "timD": tim_d,
        "timL": tim_l,
        "ferShape": fer_shape,
        "raw_shape": coil_shape,
        "coil_shape": coil_shape,
        "coil_lout": coil_lout,
        "coil_wout": coil_wout,
        "coil_lin": coil_lin,
        "coil_win": coil_win,
        "fer_shape": fer_shape,
        "geometry_mode": geometry_mode,
        "geometry_fallback": geometry_fallback,
        "ferR": fer_r,
        "coil_h": coil_h,
        "gap": gap,
        "ins_t": ins_t,
        "tim_t": tim_t,
        "fer_t": fer_t,
        "alu_t": alu_t,
    }

    fer_thermal = {
        "id": str(q.get("fer_id") or q.get("ferMat") or "ferrite"),
        "name": str(q.get("fer_name") or q.get("ferMat") or "ferrite"),
        "k_W_mK": _number(q, "fer_k", "ferK", default=4.0, positive=True),
        "rho_kg_m3": _number(q, "fer_rho", "ferRho", default=4800.0, positive=True),
        "cp_J_kgK": _number(q, "fer_cp", "ferCp", default=750.0, positive=True),
        "source": str(q.get("fer_source") or ""),
        "origin": str(q.get("fer_origin") or ""),
    }
    ins_thermal = {
        "id": str(q.get("insMat") or "pi"),
        "name": str(q.get("ins_name") or q.get("insMat") or "insulation"),
        "k_W_mK": _number(q, "ins_k", default=0.20, positive=True),
        "rho_kg_m3": _number(q, "ins_rho", default=1420.0, positive=True),
        "cp_J_kgK": _number(q, "ins_cp", default=1090.0, positive=True),
        "source": str(q.get("ins_source") or ""),
        "origin": str(q.get("ins_origin") or ""),
    }
    tim_thermal = {
        "id": str(q.get("timMat") or "pad"),
        "name": str(q.get("tim_name") or q.get("timMat") or "tim"),
        "k_W_mK": tim_k,
        "rho_kg_m3": _number(q, "tim_rho", default=2500.0, positive=True),
        "cp_J_kgK": _number(q, "tim_cp", default=1000.0, positive=True),
        "source": str(q.get("tim_source") or ""),
        "origin": str(q.get("tim_origin") or ""),
    }
    alu_thermal = {
        "id": str(q.get("aluMat") or "6061"),
        "name": str(q.get("alu_name") or q.get("aluMat") or "aluminum"),
        "k_W_mK": _number(q, "alu_k", default=167.0, positive=True),
        "rho_kg_m3": _number(q, "alu_rho", default=2700.0, positive=True),
        "cp_J_kgK": _number(q, "alu_cp", default=900.0, positive=True),
        "source": str(q.get("alu_source") or ""),
        "origin": str(q.get("alu_origin") or ""),
    }
    shell_thermal = {
        "id": str(q.get("shellMat") or "fr4"),
        "name": str(q.get("shell_name") or q.get("shellMat") or "shell"),
        "k_W_mK": _number(q, "shell_k", default=0.30, positive=True),
        "rho_kg_m3": _number(q, "shell_rho", default=1850.0, positive=True),
        "cp_J_kgK": _number(q, "shell_cp", default=1200.0, positive=True),
        "source": str(q.get("shell_source") or ""),
        "origin": str(q.get("shell_origin") or ""),
    }

    return {
        "ambient_C": _number(q, "ambient", "ambient_C", default=DEFAULT_AMBIENT_C),
        "geometry": geometry,
        "fer_thermal": fer_thermal,
        "ins_thermal": ins_thermal,
        "tim_thermal": tim_thermal,
        "alu_thermal": alu_thermal,
        "shell_thermal": shell_thermal,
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
        "raw_shape": coil_shape,
        "coil_shape": coil_shape,
        "fer_shape": fer_shape,
        "geometry_mode": geometry_mode,
        "geometry_note": geometry_note,
        "geometry_fallback": geometry_fallback,
        "geometry_build": geometry_build,
    }
