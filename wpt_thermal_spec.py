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


_RX_HEAT_KEYS = ("loss_coil_rx", "loss_fer_rx", "loss_alu_rx")


def _rx_heat_contract(q) -> str:
    """Classify the RX heat contract of a linked-geometry full model.

    ``per-side`` means the caller speaks the modern per-side heat contract:
    any ferrite/aluminium RX key is present at all (even an explicit null), or
    ``loss_coil_rx`` is present but blank.  In that mode a missing installed
    layer is a hard error before a solver starts, and an explicit null is
    missing - it never falls back to the TX numbers.  ``legacy`` means only a
    numeric ``loss_coil_rx`` (or no RX heat field at all): old payloads that
    predate per-side heat keep their previous symmetric mapping.
    """
    if "loss_fer_rx" in q or "loss_alu_rx" in q:
        return "per-side"
    if "loss_coil_rx" in q and not _supplied(q, "loss_coil_rx"):
        return "per-side"
    return "legacy"


def _missing_heat(q, layers, coil_keys, part_suffix):
    """Installed-layer heat keys absent from a modern per-side contract.

    ``part_suffix`` is ``""`` for the TX fields (``loss_fer`` ...) and
    ``"_rx"`` for the RX fields (``loss_fer_rx`` ...).  An explicit 0 W is a
    value and is never missing; a layer that is off needs no heat field.
    """
    missing = []
    if not any(_supplied(q, key) for key in coil_keys):
        missing.append(coil_keys[0])
    for part in ("fer", "alu"):
        if layers[part]["on"] and not _supplied(q, "loss_%s%s" % (part, part_suffix)):
            missing.append("loss_%s%s" % (part, part_suffix))
    return missing


def _validate_rx_heat_values(q):
    """Reject non-finite / negative per-side RX heat before any solver."""
    for key in _RX_HEAT_KEYS:
        if _supplied(q, key):
            _number(q, key, nonnegative=True)


def _apply_side_totals(tx, other):
    """Roll both sides' single-plate losses into the top-level aggregate.

    ``aluminum_both_W``/``core_both_range_W`` stay "both sides total".  With a
    real per-side split this is tx + rx; the legacy symmetric mode keeps 2xTX.
    """
    tx_loss, rx_loss = tx["losses"], other["losses"]
    tx_loss["aluminum_both_W"] = tx_loss["alu_W"] + rx_loss["alu_W"]
    total_fer = tx_loss["fer_W"] + rx_loss["fer_W"]
    tx_loss["core_both_range_W"] = [total_fer, total_fer]
    tx_loss["coil_rx_W"] = rx_loss["coil_W"]
    tx["loss_provenance"] = {"tx": dict(tx_loss["sources"]), "rx": dict(rx_loss["sources"])}


def _linked_heat_split(q, tx):
    """Full model with linked geometry: RX heat is per side only when declared.

    Geometry linkage is not heat linkage.  With the modern per-side contract
    the RX side gets its own values; a missing installed-layer field is an
    error before any solver runs (an explicit null is missing, never a silent
    reuse of TX).  Old full-model payloads with only a numeric ``loss_coil_rx``
    or no RX heat field at all keep the symmetric mapping (both sides reuse
    the TX values) and are labelled ``legacy-symmetric``.
    """
    if _rx_heat_contract(q) == "legacy":
        tx["rx_heat_split"] = False
        tx["loss_mode"] = "legacy-symmetric"
        tx["loss_provenance"] = {
            "tx": dict(tx["losses"]["sources"]),
            "rx": {"coil": "legacy-symmetric", "fer": "legacy-symmetric",
                   "alu": "legacy-symmetric"},
        }
        return tx
    _validate_rx_heat_values(q)
    missing = _missing_heat(q, tx["layers"], ("loss_coil", "loss_coil_W"), "")
    missing += _missing_heat(q, tx["layers"], ("loss_coil_rx",), "_rx")
    if missing:
        raise ValueError("分侧热模型缺少已装层热源：%s（允许显式 0 W）" % ", ".join(missing))
    rq = copy.deepcopy(dict(q))
    for key in ("rx", "loss_coil", "loss_coil_W", "loss_fer", "loss_alu",
                "loss_coil_rx", "loss_fer_rx", "loss_alu_rx"):
        rq.pop(key, None)
    rq["loss_coil"] = _number(q, "loss_coil_rx", nonnegative=True)
    if _supplied(q, "loss_fer_rx"):
        rq["loss_fer"] = _number(q, "loss_fer_rx", nonnegative=True)
    if _supplied(q, "loss_alu_rx"):
        rq["loss_alu"] = _number(q, "loss_alu_rx", nonnegative=True)
    rq["fullModel"] = 1
    try:
        other = _side_spec(rq)
    except (ValueError, TypeError) as exc:
        raise ValueError("rx: %s" % exc) from exc
    tx["rx"] = other
    tx["rx_heat_split"] = True
    tx["loss_mode"] = "linked-geometry-per-side-heat"
    _apply_side_totals(tx, other)
    return tx


def build_thermal_spec(q) -> dict:
    """Normalize the payload; geometry linkage and heat linkage stay separate.

    ``rx_split`` keeps its original meaning: whether RX carries its own thermal
    geometry.  Heat sources may be split per side even when the geometry is
    linked (``rx_heat_split``).
    """
    tx = _side_spec(q)
    rx = q.get("rx")
    tx["rx_split"] = rx is not None
    tx["model_side"] = "both" if tx["full_model"] else q.get("modelSide", "tx")
    if tx["model_side"] not in ("both", "tx", "rx") or (not tx["full_model"] and tx["model_side"] == "both"):
        raise ValueError("半模型 modelSide 必须是 tx/rx")
    if rx is None:
        if not tx["full_model"]:
            tx["rx_heat_split"] = False
            tx["loss_mode"] = "half-model"
            tx["loss_provenance"] = {tx["model_side"]: dict(tx["losses"]["sources"])}
            return tx
        return _linked_heat_split(q, tx)
    if not tx["full_model"]:
        raise ValueError("独立 rx 需要 fullModel；半模型请直接提交所选侧几何")
    if not isinstance(rx, Mapping) or not rx or "rx" in rx:
        raise ValueError("rx 必须是独立的热几何对象")
    if not _supplied(q, "loss_coil_rx"):
        raise ValueError("分侧热模型必须给出 loss_coil_rx（允许 0 W）")
    # 只共享工况；禁止漏传线圈几何时静默造出默认圆环。
    shape = str(rx.get("shape") or "").lower()
    required = ("OD", "ID") if shape == "circ" else ("geomLout", "geomWout", "geomLin", "geomWin")
    if shape not in ("circ", "sq", "rect") or not all(_supplied(rx, k) for k in (*required, "coilH")):
        raise ValueError("rx 缺少有效的 shape、内外尺寸或 coilH")
    shared = ("gap", "ambient", "ambient_C", "cool", "fan", "fanQ", "baseHtc",
              "contactR", "radiation", "htcCalibrated", "meshType")
    rq = {k: v for k, v in rx.items() if k not in shared}
    for key in shared:
        if key in q:
            rq[key] = q[key]
    # rx 是独立热几何对象；任何随几何夹带的 loss_* 键都不可信，逐侧热源只认顶层 *_rx。
    for key in ("loss_coil", "loss_coil_W", "loss_fer", "loss_alu",
                "loss_coil_rx", "loss_fer_rx", "loss_alu_rx"):
        rq.pop(key, None)
    rq["gap"] = tx["geometry"]["gap"]
    rq["ambient"] = tx["ambient_C"]
    rq["contactR"] = tx["contact_R_m2K_W"]
    rq.setdefault("hEff", tx["hEff_W_m2K"])
    rq["loss_coil"] = tx["losses"]["coil_rx_W"]
    # Per-side RX heat comes only from its own *_rx field; never fall back to TX.
    if _supplied(q, "loss_fer_rx"):
        rq["loss_fer"] = _number(q, "loss_fer_rx", nonnegative=True)
    if _supplied(q, "loss_alu_rx"):
        rq["loss_alu"] = _number(q, "loss_alu_rx", nonnegative=True)
    try:
        other = _side_spec(rq)
    except (ValueError, TypeError) as exc:
        raise ValueError("rx: %s" % exc) from exc
    missing = _missing_heat(q, other["layers"], ("loss_coil_rx",), "_rx")
    missing += _missing_heat(q, tx["layers"], ("loss_coil", "loss_coil_W"), "")
    if missing:
        raise ValueError("rx 缺少已装层热源：%s（允许显式 0 W）" % ", ".join(missing))
    tx["rx"] = other
    tx["rx_heat_split"] = True
    tx["loss_mode"] = "split-geometry-per-side-heat"
    _apply_side_totals(tx, other)
    tx["geometry_note"] = "TX：%s；RX：%s" % (tx["geometry_note"], other["geometry_note"])
    return tx


def _side_spec(q) -> dict:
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

    geom_lout = _number(q, "geomLout", default=None, positive=True) if coil_shape != "circ" else None
    geom_wout = _number(q, "geomWout", default=None, positive=True) if coil_shape != "circ" else None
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
    # The enhancement represents fin area, not a multiplier on bare walls.
    # Preserve the legacy default only for an installed, potentially finned sink.
    fin_h = _number(q, "finH", default=None, nonnegative=True)
    if not layers["alu"]["on"] or alu_type == "plate" or fin_h == 0:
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

    def _loss_source(part, supplied):
        if part in ("fer", "alu") and not layers[part]["on"]:
            return "not-installed"
        return "explicit" if supplied else "missing-default-0"

    coil_supplied = _supplied(q, "loss_coil") or _supplied(q, "loss_coil_W")
    losses = {
        "coil_tx_W": loss_coil,
        "coil_rx_W": loss_rx,
        "aluminum_both_W": loss_alu * 2.0 if layers["alu"]["on"] else 0.0,
        "core_both_range_W": [loss_fer * 2.0, loss_fer * 2.0] if layers["fer"]["on"] else [0.0, 0.0],
        # 单侧单板值：全模型逐侧赋热直接消费这三个字段。
        "coil_W": loss_coil,
        "fer_W": loss_fer if layers["fer"]["on"] else 0.0,
        "alu_W": loss_alu if layers["alu"]["on"] else 0.0,
        "sources": {
            "coil": _loss_source("coil", coil_supplied),
            "fer": _loss_source("fer", _supplied(q, "loss_fer")),
            "alu": _loss_source("alu", _supplied(q, "loss_alu")),
        },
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
