# -*- coding: utf-8 -*-
"""WPT pad Icepak steady-state thermal screening model.

实验性脚本（未纳入工程签核）：默认 TX+RX 双侧全模型，也保留单侧半模型。
全模型独立建立两侧叠层与损耗，只有总损耗时由调用方分配；外部 HTC 可叠加显式外表面辐射，
接触热阻按 HTC 串联等效折算。输出温度只用于趋势与边界合理性检查，
不能作为设计结论或对外报告的签核值。

This is a solid-conduction + external HTC/radiation model, not a full CFD
fan/room model. It consumes Maxwell loss results and solves the requested case.
"""
import copy
import json
import math
import os
import re
import time
from pathlib import Path
from uuid import uuid4

from ansys.aedt.core import Icepak

from wpt_thermal_spec import build_thermal_spec

_DATA_DIR = os.environ.get("WPT_DATA_DIR")
OUT = os.path.join(_DATA_DIR, "jobs_thermal") if _DATA_DIR else os.path.join(os.environ.get("TEMP", r"E:\Personal\Temp"), "wpt_sim", "icepak")
AUDIT_OUT = os.path.join(_DATA_DIR, "simulation_outputs") if _DATA_DIR else os.path.join(os.path.dirname(os.path.abspath(__file__)), "simulation_outputs")
os.makedirs(OUT, exist_ok=True)
os.makedirs(AUDIT_OUT, exist_ok=True)


def export_temperature_image(ipk, objects, setup_name, label):
    """Export a temperature field image from the same Icepak project.

    Returns (image_url, local_path, error). image_url is served by wpt_bridge
    through /artifacts/<case>/thermal_hotspot.png.
    """
    if not objects:
        return None, None, "no temperature objects"
    names = [getattr(o, "name", str(o)) for o in objects]
    case_id = "thermal_%s_%s" % (label, time.strftime("%H%M%S"))
    out_dir = os.path.join(AUDIT_OUT, case_id)
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "thermal_hotspot.png")
    try:
        plot = ipk.post.create_fieldplot_surface(
            assignment=names, quantity="Temperature", setup=setup_name,
            plot_name="Temperature_Hotspot")
        ok = ipk.post.export_field_jpg(
            out_path, getattr(plot, "name", "Temperature_Hotspot"), "Temperature",
            orientation="isometric", width=1600, height=1000,
            display_wireframe=False, selections=names, show_axis=True,
            show_grid=False, show_ruler=False, show_region="Default")
        if ok and os.path.isfile(out_path) and os.path.getsize(out_path) > 1000:
            return "/artifacts/%s/thermal_hotspot.png" % case_id, out_path, None
        return None, None, "export_field_jpg returned empty"
    except Exception as exc:  # noqa: BLE001
        return None, None, "%s: %s" % (type(exc).__name__, str(exc)[:240])

GEOM = {
    "OD": 250.0, "ID": 120.0, "Dfer": 300.0, "DferL": 300.0,
    "Dalu": 291.0, "DaluL": 291.0, "timD": 291.0, "timL": 291.0,
    "ferShape": "round", "ferR": 0.0,
    "coil_h": 4.264, "pi_t": 0.25, "fer_t": 3.0, "tim_t": 0.50, "alu_t": 3.0,
    "fin_h": 15.0, "fin_w": 4.0, "fin_pitch": 12.0, "n_fin": 19,
}
TIM_K = 1.5
FER_K = 4.0          # W/mK, overridden by payload (material library)
FER_RHO = 4800.0     # kg/m3
FER_CP = 750.0       # J/kgK
FER_MATERIAL_NAME = "WPT_Ferrite_thermal"
FER_THERMAL = {}
ALU_K = 167.0
ALU_RHO = 2700.0
ALU_CP = 900.0
INS_K = 0.20
INS_RHO = 1420.0
INS_CP = 1090.0
TIM_RHO = 2500.0
TIM_CP = 1000.0
MAT_THERMALS = {}
MESH_TYPE = 3   # 1=coarse, 2=standard, 3=fine (thin layers need fine mesh)
LOSSES = {
    "coil_tx_W": 1.8871,
    "aluminum_both_W": 4.0625,
    "core_both_range_W": [3.0756, 5.8745],
}
AMBIENT_C = 25.0
BASE_HTC = 10.0
AREA_FACTOR = 2.83
CONTACT_R = 0.0       # m2K/W, series resistance at aluminum/cabinet interface
RADIATION = False     # explicit external-surface radiation on cabinet walls
HTC_CONV = BASE_HTC * AREA_FACTOR
HTC = HTC_CONV        # effective HTC after contact resistance


def _wall_htc(ipk, face_id, name, htc=None):
    """Assign external HTC; optionally add explicit external surface radiation."""
    kwargs = {
        "htc": "%gw_per_m2kel" % (HTC if htc is None else htc),
        "ref_temperature": "%gcel" % AMBIENT_C,
    }
    if RADIATION:
        kwargs.update({
            "ext_surf_rad": True,
            "ext_surf_rad_material": "Steel-oxidised-surface",
            "ext_surf_rad_ref_temp": "%gcel" % AMBIENT_C,
            "ext_surf_rad_view_factor": "1",
        })
    return ipk.assign_stationary_wall_with_htc([face_id], name=name, **kwargs)

def add_material(ipk, name, k, rho, cp):
    try:
        m = ipk.materials[name] if ipk.materials.exists_material(name) else ipk.materials.add_material(name)
    except Exception:
        m = ipk.materials.add_material(name)
    m.thermal_conductivity = k
    m.mass_density = rho
    m.specific_heat = cp
    return name


def _max_optional(*values):
    vals = [v for v in values if v is not None]
    return max(vals) if vals else None


def _layer_on(name):
    """True unless solve_payload explicitly turned the layer off."""
    layer = (GEOM.get("layers") or {}).get(name)
    return True if layer is None else bool(layer.get("on", True))


def _plate(mdl, name, xlen, ylen, z0, h, material, shape="round", r=0.0):
    """Create a round or square/rounded-square plate in Icepak."""
    if shape != "square":
        return mdl.create_cylinder("Z", [0, 0, z0], ylen / 2.0, h,
                                   name=name, material=material)
    obj = mdl.create_box(origin=[-xlen / 2.0, -ylen / 2.0, z0],
                         sizes=[xlen, ylen, h], name=name, material=material)
    try:
        r = float(r or 0.0)
    except Exception:
        r = 0.0
    if r <= 0.01:
        return obj
    half = min(xlen, ylen) / 2.0
    if r >= half and abs(xlen - ylen) < 1e-6:
        try:
            obj.delete()
        except Exception:
            pass
        return mdl.create_cylinder("Z", [0, 0, z0], half, h,
                                   name=name, material=material)
    edges = []
    for e in obj.edges:
        try:
            vs = e.vertices
            if len(vs) >= 2:
                p0, p1 = vs[0].position, vs[1].position
                if (abs(p0[0] - p1[0]) < 1e-3 and abs(p0[1] - p1[1]) < 1e-3
                        and abs(p0[2] - p1[2]) > h * 0.5):
                    edges.append(e.id)
        except Exception:
            pass
    if edges:
        try:
            obj.fillet(edges=edges, radius=min(r, half - 0.001))
        except Exception:
            pass
    return obj

def _coil(mdl, name, z, h, material, geom=None):
    """Build the coil envelope: round annulus or rectangular ring."""
    geom = GEOM if geom is None else geom
    shape = str(geom.get("coil_shape") or geom.get("raw_shape") or "circ").lower()
    if shape in ("sq", "rect", "square"):
        lout = float(geom.get("coil_lout") or geom["OD"])
        wout = float(geom.get("coil_wout") or lout)
        lin = float(geom.get("coil_lin") or 0.0)
        win = float(geom.get("coil_win") or 0.0)
        outer = mdl.create_box([-lout / 2.0, -wout / 2.0, z], [lout, wout, h],
                               name=name, material=material)
        if lin > 0 and win > 0:
            hole = mdl.create_box([-lin / 2.0, -win / 2.0, z], [lin, win, h],
                                  name=name + "_hole", material="air")
            mdl.subtract(outer, hole, keep_originals=False)
        return mdl[name]
    outer = mdl.create_cylinder("Z", [0, 0, z], geom["OD"] / 2.0, h,
                                name=name, material=material)
    if geom["ID"] == 0:
        return outer
    hole = mdl.create_cylinder("Z", [0, 0, z], geom["ID"] / 2.0, h,
                               name=name + "_hole", material="air")
    mdl.subtract(outer, hole, keep_originals=False)
    return mdl[name]


def _apply_mesh(ipk):
    # A requested mesh type is not evidence that Icepak applied it.
    if ipk.globalMeshSettings(int(MESH_TYPE)) is not True:
        raise RuntimeError("Icepak 未确认网格设置，停止求解")


def _configure_design(ipk):
    # The Icepak wrapper defaults to EntityCheckLevel=None even if intersection
    # checks are enabled. Request both explicitly on full and half designs.
    if ipk.edit_design_settings(
        gravity_dir=2, ambient_temperature=AMBIENT_C, radiation_temperature=AMBIENT_C,
        default_fluid="air", default_solid="Al-Extruded", check_level="Strict",
        skip_intersection_checks=False, ignore_unclassified_objects=False,
    ) is not True:
        raise RuntimeError("Icepak 未确认实体与相交检查设置")


def _validate_design(ipk, project):
    # ValidateDesign can return True and write warnings ONLY to the specified
    # file. Never accidentally consume an earlier job's log on a reused path.
    path = Path(project).with_suffix("." + uuid4().hex + ".validation.log")
    rc = ipk.validate_simple(str(path))
    if type(rc) not in (bool, int) or rc != 1:
        raise RuntimeError("Icepak validation failed: %s" % rc)
    try:
        raw = path.read_bytes()
        encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
        log = raw.decode(encoding)
        status = "OBSERVED" if log.strip() else "EMPTY"
    except FileNotFoundError:
        log, status = "", "MISSING"
    except UnicodeDecodeError:
        # Retain recognizable ASCII warnings even for a local 8-bit log.
        log, status = raw.decode("utf-8", errors="replace"), "INVALID"
    except OSError:
        log, status = "", "ERROR"
    if re.search(r"\[error\]|script macro error|skipped (?:entity|intersection)", log, re.I):
        raise RuntimeError("Icepak 校验报错或跳过检查：" + path.name)
    return {"file": path.name, "status": status, "lines": log.splitlines()}


def _mesh_evidence(ipk, result, validation=None):
    """Keep a solve with mesh warnings available for diagnosis, never signoff."""
    messages = []
    try:
        rows = ipk.odesktop.GetMessages(ipk.project_name, ipk.design_name, 1)
        if isinstance(rows, str):
            rows = [rows]
        if isinstance(rows, (dict, bytes)) or rows is None:
            raise TypeError("unexpected message collection")
        malformed = False
        for row in rows:
            if not isinstance(row, str):
                malformed = True
            elif row.strip():
                messages.extend(row.splitlines())
        read_status = "INVALID" if malformed else ("OBSERVED" if messages else "EMPTY")
    except Exception:
        # Keep any warnings already yielded by a partially failing iterator.
        read_status = "ERROR"
    validation = validation or {"file": None, "status": "NOT_REQUESTED", "lines": []}
    messages.extend(validation["lines"])
    macro_error = any("script macro error" in s.lower() for s in messages)
    missing = [s for s in messages if "object does not have mesh" in s.lower()]
    names = sorted({obj for obj in result["objects"] if any("'" + obj + "'" in s for s in missing)})
    overlap = any("boundary" in s.lower() and "overlap" in s.lower() for s in messages)
    pairs = sorted({tuple(sorted(pair)) for s in messages for pair in
                    re.findall(r"Boundary '([^']+)' and Boundary '([^']+)' overlap", s, re.I)})
    result["mesh_evidence"] = {
        "settings_accepted": True, "messages_observed": bool(messages),
        "message_read_status": read_status, "macro_error": macro_error,
        "validation_log_status": validation["status"], "validation_log": validation["file"],
        "boundary_overlap_pairs": [list(pair) for pair in pairs],
        "unmeshed_objects": names, "missing_mesh_warning": bool(missing),
        "boundary_overlap_warning": overlap, "coverage": "FAIL" if missing else "NOT_VERIFIED",
    }
    result["signoff_status"] = "NOT_VERIFIED"
    if missing:
        note = "存在无网格对象" + ("：" + "、".join(names) if names else "")
    else:
        note = "网格覆盖未核实"
    if overlap:
        note += "；边界重叠待核"
        if pairs:
            note += "（识别到 %d 组）" % len(pairs)
    if validation["status"] in ("MISSING", "ERROR", "INVALID", "EMPTY"):
        note += "；校验日志为空或读取不完整"
    if read_status in ("ERROR", "INVALID"):
        note += "；求解器消息读取异常"
    if macro_error:
        note += "；存在脚本宏错误"
    result["thermal_note"] += "；" + note + "，不得用于热签核"


def solve_case(label, core_total_w):
    tag = time.strftime("%H%M%S")
    project = os.path.join(OUT, "wpt_thermal_%s_%s.aedt" % (label, tag))
    ipk = Icepak(version="2025.2", non_graphical=True, new_desktop=True,
                 project=project, design="Thermal_%s" % label)
    try:
        ipk.modeler.model_units = "mm"
        ipk.problem_type = "TemperatureOnly"
        _configure_design(ipk)

        alu_mat = add_material(ipk, "WPT_Aluminum", ALU_K, ALU_RHO, ALU_CP)
        fer_mat = add_material(ipk, FER_MATERIAL_NAME, FER_K, FER_RHO, FER_CP)
        tim_mat = add_material(ipk, "WPT_TIM_%g" % TIM_K, TIM_K, TIM_RHO, TIM_CP)
        pi_mat = add_material(ipk, "WPT_Insulation", INS_K, INS_RHO, INS_CP)
        litz_mat = add_material(ipk, "WPT_Litz_effective", 40.0, 3200.0, 600.0)

        mdl = ipk.modeler
        shape = str(GEOM.get("ferShape", "round")).lower()
        ferr = float(GEOM.get("ferR", 0) or 0)

        alu = _plate(mdl, "AluminumPlate", GEOM["DaluL"], GEOM["Dalu"],
                     0, GEOM["alu_t"], alu_mat, shape, ferr) if _layer_on("alu") else None
        # 散热筋不显式建模；用面积增益2.83×折算到外表面HTC，保留叠层3D导热。

        z = GEOM["alu_t"] if alu is not None else 0.0
        tim = _plate(mdl, "TIM", GEOM["timL"], GEOM["timD"],
                     z, GEOM["tim_t"], tim_mat, shape, ferr) if _layer_on("tim") else None
        if tim is not None:
            z += GEOM["tim_t"]
        ferrite = _plate(mdl, "Ferrite", GEOM["DferL"], GEOM["Dfer"],
                         z, GEOM["fer_t"], fer_mat, shape, ferr) if _layer_on("fer") else None
        if ferrite is not None:
            z += GEOM["fer_t"]
        pi = _plate(mdl, "PI", GEOM["DferL"], GEOM["Dfer"],
                    z, GEOM["pi_t"], pi_mat, shape, ferr) if _layer_on("ins") else None
        if pi is not None:
            z += GEOM["pi_t"]
        coil = _coil(mdl, "Coil", z, GEOM["coil_h"], litz_mat)

        # 关键：HTC 必须挂在机柜（Region）外表面，代表铝板/散热筋向环境散热。
        # 给固体表面挂 HTC 只是“固体↔机柜内空气”的换热，封闭机柜没有热沉，
        # 热量出不去，温度会一路爬到上千度。
        # 底面留 2 mm 薄空气隙：完全重合会被 Icepak 当成绝热接触，
        # 只有侧面散热；2 mm 空气隙热阻可忽略，但能让底面参与导热。
        ipk.modeler.change_region_padding(
            ["50mm", "50mm", "50mm", "50mm", "50mm", "2mm"],
            ["Absolute Offset"] * 6,
            direction=["+X", "-X", "+Y", "-Y", "+Z", "-Z"])

        if coil is not None:
            ipk.assign_solid_block(coil.name, "%gW" % LOSSES["coil_tx_W"], boundary_name="CoilLoss")
        if ferrite is not None:
            ipk.assign_solid_block(ferrite.name, "%gW" % (core_total_w / 2.0), boundary_name="FerriteLoss")
        if alu is not None:
            ipk.assign_solid_block(alu.name, "%gW" % (LOSSES["aluminum_both_W"] / 2.0), boundary_name="AluminumLoss")
        if tim is not None:
            ipk.assign_solid_block(tim.name, "0W", boundary_name="TIMPassive")
        if pi is not None:
            ipk.assign_solid_block(pi.name, "0W", boundary_name="PIPassive")

        # 机柜底面作为唯一热沉：铝板底面与其接触，HTC 代表散热筋折算后的
        # 自然对流+辐射等效换热系数。不要给铝板表面再挂 HTC。
        region = ipk.modeler["Region"]
        bb = list(region.bounding_box)
        zmin = min(bb[2], bb[5])
        cabinet_bottom = None
        for face in region.faces:
            try:
                if abs(face.center[2] - zmin) < 1e-3:
                    cabinet_bottom = face
                    break
            except Exception:
                pass
        if cabinet_bottom is None:
            raise RuntimeError("未找到机柜底面，无法施加外部 HTC")
        _wall_htc(ipk, cabinet_bottom.id, "CabinetBottomHTC")

        _apply_mesh(ipk)
        setup = ipk.create_setup("SteadyState", setup_type=12)  # SteadyTemperatureOnly
        setup.props["Convergence Criteria - Max Iterations"] = 40
        setup.update()
        validation = _validate_design(ipk, project)
        ok = ipk.analyze_setup("SteadyState", cores=4, blocking=True)
        if not ok:
            try:
                msgs = list(ipk.odesktop.GetMessages(ipk.project_name, ipk.design_name, 2))
                detail = " | ".join(msgs[-5:])
            except Exception:
                detail = "no AEDT messages"
            raise RuntimeError("Icepak solve returned False: %s" % detail)

        sweep = ipk.existing_analysis_sweeps[0]
        setup_name = sweep.split(" : ")[0]
        def tmax(obj):
            if obj is None:
                return None
            # Icepak 原生取温接口（内部量名 Temp）；不要用 get_scalar_field_value
            # 的 "Temperature"+volume，该路径会回退到 Stack 并返回无效值。
            _pos, val = ipk.post.get_temperature_extremum(
                assignment=obj.name, max_min="Max", location="Volume", setup=setup_name)
            return val
        result = {
            "case": label, "ambient_C": AMBIENT_C, "base_htc_W_m2K": BASE_HTC,
            "area_factor": AREA_FACTOR, "contact_R_m2K_W": CONTACT_R,
            "radiation": RADIATION, "htc_convection_W_m2K": HTC_CONV,
            "effective_htc_W_m2K": HTC,
            "losses_W": {"coil": LOSSES["coil_tx_W"], "aluminum": LOSSES["aluminum_both_W"] / 2.0,
                          "ferrite": core_total_w / 2.0},
            "coil_max_C": tmax(coil), "ferrite_max_C": tmax(ferrite),
            "aluminum_max_C": tmax(alu), "project": project, "mesh_type": int(MESH_TYPE),
            "thermal_note": "单侧半模型；%s%s" % (
                "显式外表面辐射" if RADIATION else "HTC 等效对流+辐射",
                "；接触热阻已折算" if CONTACT_R > 0 else ""),
        }
        hottest = max(v for v in (result["coil_max_C"], result["ferrite_max_C"],
                                  result["aluminum_max_C"]) if v is not None)
        result["hottest_C"] = hottest
        result["objects"] = [o.name for o in (alu, tim, ferrite, pi, coil) if o is not None]
        _mesh_evidence(ipk, result, validation)
        result["plausible"] = bool(AMBIENT_C - 5 <= hottest <= 200)
        if not result["plausible"]:
            result["warning"] = "温度超出合理筛查范围，HTC/边界仍未生效，不得作为热结论"
        img_url, img_path, img_err = export_temperature_image(
            ipk, [o for o in (coil, ferrite, alu) if o is not None], setup_name, label)
        result["image_url"] = img_url
        result["image_path"] = img_path
        if img_err:
            result["image_error"] = img_err
        ipk.save_project()
        return result
    finally:
        try:
            ipk.release_desktop(close_projects=False)
        except Exception:
            pass

def _build_stack(ipk, spec, side, z, litz_mat):
    """Build from the TX back plate up to the RX back plate, skipping absent layers."""
    g, layers = spec["geometry"], spec["layers"]
    mdl = ipk.modeler
    names = {"alu": "AluminumPlate", "tim": "TIM", "fer": "Ferrite", "ins": "PI", "coil": "Coil"}
    size = {"alu": ("DaluL", "Dalu"), "tim": ("timL", "timD"),
            "fer": ("DferL", "Dfer"), "ins": ("DferL", "Dfer")}
    objects, stack = {}, []
    order = ("alu", "tim", "fer", "ins", "coil")
    for key in (order if side == "TX" else reversed(order)):
        name = names[key] + "_" + side
        if key == "coil":
            height = g["coil_h"]
            obj = _coil(mdl, name, z, height, litz_mat, g)
            length, width = g["coil_lout"], g["coil_wout"]
        else:
            if not layers[key]["on"]:
                continue
            height = layers[key]["model_thickness_mm"]
            mat = spec[key + "_thermal"]
            material = add_material(ipk, "WPT_" + name, mat["k_W_mK"],
                                    mat["rho_kg_m3"], mat["cp_J_kgK"])
            length, width = (g[k] for k in size[key])
            if g["ferShape"] == "round":
                length = width
            obj = _plate(mdl, name, length, width, z, height, material, g["ferShape"], g["ferR"])
        if not obj:
            raise RuntimeError("Icepak 建模失败：" + name)
        objects[key] = obj
        stack.append({"name": obj.name, "size_mm": [length, width, height], "z_mm": [z, z + height]})
        z += height
    return objects, stack, z


def solve_case_full(label, spec):
    """Full TX/RX enclosure, with separate material and boundary assignments."""
    tag = time.strftime("%H%M%S")
    project = os.path.join(OUT, "wpt_thermal_full_%s_%s.aedt" % (label, tag))
    ipk = Icepak(version="2025.2", non_graphical=True, new_desktop=True,
                 project=project, design="Thermal_full_%s" % label)
    try:
        ipk.modeler.model_units = "mm"
        ipk.problem_type = "TemperatureOnly"
        _configure_design(ipk)
        other = spec.get("rx", spec)
        litz_mat = add_material(ipk, "WPT_Litz_effective", 40.0, 3200.0, 600.0)
        tx, tx_stack, tx_end = _build_stack(ipk, spec, "TX", 0.0, litz_mat)
        rx, rx_stack, _ = _build_stack(ipk, other, "RX", tx_end + spec["geometry"]["gap"], litz_mat)
        coil_tx, coil_rx = tx["coil"], rx["coil"]
        fer_tx, fer_rx = tx.get("fer"), rx.get("fer")
        alu_tx, alu_rx = tx.get("alu"), rx.get("alu")

        ipk.modeler.change_region_padding(
            ["50mm", "50mm", "50mm", "50mm", "2mm", "2mm"],
            ["Absolute Offset"] * 6,
            direction=["+X", "-X", "+Y", "-Y", "+Z", "-Z"])

        losses = {}
        for suffix, objects, model in (("tx", tx, spec), ("rx", rx, other)):
            watts = model["losses"]
            # Per-side, per-part watts come from that side's own single-plate
            # fields.  The legacy aggregate (core_both_range_W/aluminum_both_W)
            # is only a both-sides total and must not be split in half here.
            # RX copper keeps its own loss_coil_rx (coil_rx_W); a legacy payload
            # with only a numeric loss_coil_rx must not be overwritten by TX.
            coil_w = watts["coil_W"] if suffix == "tx" else watts.get("coil_rx_W", watts["coil_W"])
            values = {"coil": coil_w,
                      "fer": watts["fer_W"],
                      "alu": watts["alu_W"]}
            for key, title in (("coil", "coil"), ("fer", "ferrite"), ("alu", "aluminum")):
                losses[title + "_" + suffix] = values[key]
                if suffix == "tx":
                    losses[title] = values[key]  # legacy reports
            for key, obj in objects.items():
                if not ipk.assign_solid_block(obj.name, "%gW" % values.get(key, 0.0),
                                              boundary_name="Loss_" + obj.name):
                    raise RuntimeError("Icepak 热源设置失败：" + obj.name)

        region = ipk.modeler["Region"]
        bb = list(region.bounding_box)
        zmin, zmax = min(bb[2], bb[5]), max(bb[2], bb[5])
        bottom = top = None
        for face in region.faces:
            try:
                if abs(face.center[2] - zmin) < 1e-3:
                    bottom = face
                if abs(face.center[2] - zmax) < 1e-3:
                    top = face
            except Exception:
                pass
        if bottom is None or top is None:
            raise RuntimeError("未找到机柜上/下表面，无法施加双侧 HTC")
        for f, nm, model in ((bottom, "CabinetBottomHTC", spec), (top, "CabinetTopHTC", other)):
            if not _wall_htc(ipk, f.id, nm, model["effective_htc_W_m2K"]):
                raise RuntimeError("Icepak 边界设置失败：" + nm)

        _apply_mesh(ipk)
        setup = ipk.create_setup("SteadyState", setup_type=12)
        setup.props["Convergence Criteria - Max Iterations"] = 40
        setup.update()
        validation = _validate_design(ipk, project)
        ok = ipk.analyze_setup("SteadyState", cores=4, blocking=True)
        if not ok:
            raise RuntimeError("Icepak full-model solve returned False")
        sweep = ipk.existing_analysis_sweeps[0]
        setup_name = sweep.split(" : ")[0]

        def tmax(obj):
            if obj is None:
                return None
            _pos, val = ipk.post.get_temperature_extremum(
                assignment=obj.name, max_min="Max", location="Volume", setup=setup_name)
            return val

        tx_t, rx_t = tmax(coil_tx), tmax(coil_rx)
        ft, fr = tmax(fer_tx), tmax(fer_rx)
        at, ar = tmax(alu_tx), tmax(alu_rx)
        result = {
            "case": label, "full_model": True, "ambient_C": AMBIENT_C,
            "base_htc_W_m2K": BASE_HTC, "area_factor": AREA_FACTOR,
            "contact_R_m2K_W": CONTACT_R, "radiation": RADIATION,
            "htc_convection_W_m2K": HTC_CONV,
            "effective_htc_W_m2K": HTC, "mesh_type": int(MESH_TYPE),
            "coil_tx_max_C": tx_t, "coil_rx_max_C": rx_t,
            "coil_max_C": _max_optional(tx_t, rx_t),
            "ferrite_tx_max_C": ft, "ferrite_rx_max_C": fr,
            "ferrite_max_C": _max_optional(ft, fr),
            "aluminum_tx_max_C": at, "aluminum_rx_max_C": ar,
            "aluminum_max_C": _max_optional(at, ar),
            "losses_W": losses,
            "project": project,
            "objects": [o.name for o in (*tx.values(), *rx.values())],
            "stack_mm": {"tx": tx_stack, "rx": rx_stack},
            "thermal_note": "TX+RX 双侧全模型（%s）；%s%s" % (
                "分侧几何" if spec["rx_split"] else "联动几何",
                "显式外表面辐射" if RADIATION else "HTC 等效对流+辐射，未显式辐射",
                "；接触热阻已折算" if CONTACT_R > 0 else ""),
        }
        _mesh_evidence(ipk, result, validation)
        result["hottest_C"] = _max_optional(
            result["coil_max_C"], result["ferrite_max_C"], result["aluminum_max_C"])
        result["plausible"] = bool(AMBIENT_C - 5 <= result["hottest_C"] <= 200)
        img_url, img_path, img_err = export_temperature_image(
            ipk, [o for o in (coil_tx, coil_rx, fer_tx, fer_rx, alu_tx, alu_rx)
                 if o is not None], setup_name, label)
        result["image_url"] = img_url
        result["image_path"] = img_path
        if img_err:
            result["image_error"] = img_err
        ipk.save_project()
        return result
    finally:
        try:
            ipk.release_desktop(close_projects=False)
        except Exception:
            pass


def _legacy_rx_sources(spec):
    """Where the legacy-symmetric RX side's watts actually come from.

    Old full-model payloads only had a numeric ``loss_coil_rx`` (or nothing):
    the RX coil then carries that explicit value while RX ferrite/aluminium
    reuse the TX numbers (``legacy-symmetric``).  A layer that is off is
    ``not-installed`` and contributes 0 W.  Mirrors solve_case_full order.
    """
    snap = spec.get("input_snapshot") or {}
    raw = snap.get("loss_coil_rx")
    coil_supplied = raw is not None and not (isinstance(raw, str) and not raw.strip())
    layers = spec.get("layers") or {}
    out = {"coil": "explicit" if coil_supplied else "legacy-symmetric"}
    for part in ("fer", "alu"):
        on = bool((layers.get(part) or {}).get("on"))
        out[part] = "legacy-symmetric" if on else "not-installed"
    return out


def solve_payload(q):
    """Run a single thermal screening case from a page/bridge payload.

    Normalization lives in wpt_thermal_spec: legal numeric zeros are preserved,
    layer switches are explicit, and the original request is returned as
    ``input_snapshot`` evidence.
    """
    global GEOM, LOSSES, AMBIENT_C, BASE_HTC, AREA_FACTOR, CONTACT_R, RADIATION
    global HTC_CONV, HTC, TIM_K, MESH_TYPE
    global FER_K, FER_RHO, FER_CP, FER_MATERIAL_NAME, FER_THERMAL
    global ALU_K, ALU_RHO, ALU_CP, INS_K, INS_RHO, INS_CP, TIM_RHO, TIM_CP, MAT_THERMALS
    spec = build_thermal_spec(q)
    geometry = dict(spec["geometry"])
    GEOM.update(geometry)
    GEOM["pi_t"] = geometry["ins_t"]
    GEOM["layers"] = spec["layers"]
    TIM_K = spec["tim_k_W_mK"]
    MESH_TYPE = spec["mesh_type"]
    ft = spec.get("fer_thermal") or {}
    FER_K = float(ft.get("k_W_mK", 4.0))
    FER_RHO = float(ft.get("rho_kg_m3", 4800.0))
    FER_CP = float(ft.get("cp_J_kgK", 750.0))
    FER_THERMAL = ft
    at = spec.get("alu_thermal") or {}
    it = spec.get("ins_thermal") or {}
    tt = spec.get("tim_thermal") or {}
    st = spec.get("shell_thermal") or {}
    ALU_K = float(at.get("k_W_mK", 167.0)); ALU_RHO = float(at.get("rho_kg_m3", 2700.0)); ALU_CP = float(at.get("cp_J_kgK", 900.0))
    INS_K = float(it.get("k_W_mK", 0.20)); INS_RHO = float(it.get("rho_kg_m3", 1420.0)); INS_CP = float(it.get("cp_J_kgK", 1090.0))
    TIM_RHO = float(tt.get("rho_kg_m3", 2500.0)); TIM_CP = float(tt.get("cp_J_kgK", 1000.0))
    MAT_THERMALS = {"ferrite": ft, "alu": at, "ins": it, "tim": tt, "shell": st}
    LOSSES = dict(spec["losses"])
    AMBIENT_C = spec["ambient_C"]
    BASE_HTC = spec["base_htc_W_m2K"]
    AREA_FACTOR = spec["area_factor"]
    CONTACT_R = spec["contact_R_m2K_W"]
    RADIATION = bool(spec["radiation"])
    HTC_CONV = spec["htc_convection_W_m2K"]
    # Contact resistance is not a separate solid layer here: fold it into the
    # series resistance of the external convection path.  This is a screening
    # approximation and is reported explicitly in the result.
    HTC = spec["effective_htc_W_m2K"]
    core_total_w = float(spec["losses"]["core_both_range_W"][1])
    label = spec["label"]
    if spec["full_model"]:
        r = solve_case_full(label, spec)
    else:
        r = solve_case(label, core_total_w)
    r["rx_split"] = spec["rx_split"]
    r["rx_heat_split"] = spec.get("rx_heat_split", False)
    r["loss_mode"] = spec.get("loss_mode")
    r["loss_provenance"] = spec.get("loss_provenance")
    r["model_side"] = spec["model_side"]
    if spec["full_model"]:
        legacy = spec.get("loss_mode") == "legacy-symmetric"
        r["sides"] = {}
        for side, model in (("tx", spec), ("rx", spec.get("rx", spec))):
            r["sides"][side] = {k: model[k] for k in ("geometry", "geometry_build", "layers", "htc")}
            r["sides"][side]["materials"] = {k: model[k + "_thermal"] for k in ("fer", "alu", "ins", "tim")}
            # Per-side losses only: the three single-plate watts actually
            # assigned to this side plus where they came from.  The internal
            # spec's *_both_* aggregates are NOT per-side values and are never
            # serialized here, so this block always matches losses_W.
            watts = model["losses"]
            coil_w = watts["coil_W"] if side == "tx" else watts.get("coil_rx_W", watts["coil_W"])
            if side == "rx" and legacy:
                sources = _legacy_rx_sources(spec)
            else:
                sources = dict(watts["sources"])
            r["sides"][side]["losses"] = {
                "coil_W": coil_w,
                "fer_W": watts["fer_W"],
                "alu_W": watts["alu_W"],
                "sources": sources,
            }
        if legacy:
            # Keep the top-level provenance in step with the actual per-side
            # labels (an explicit numeric loss_coil_rx is not a symmetric copy).
            prov = copy.deepcopy(spec.get("loss_provenance"))
            if isinstance(prov, dict) and "rx" in prov:
                prov["rx"] = dict(r["sides"]["rx"]["losses"]["sources"])
                r["loss_provenance"] = prov
    else:
        for part in ("coil", "ferrite", "aluminum"):
            r[part + "_" + spec["model_side"] + "_max_C"] = r.get(part + "_max_C")
    r["loss_src"] = q.get("loss_src") or {}
    r["alu_type"] = spec["alu_type"]
    r["tim_size_mm"] = round(geometry["timD"], 2)
    r["tim_k_W_mK"] = TIM_K
    r["fer_thermal"] = FER_THERMAL
    r["fer_material"] = FER_THERMAL.get("name", "")
    r["materials"] = MAT_THERMALS
    note = r.get("thermal_note") or ""
    if spec.get("geometry_note"):
        note = (note + "；" if note else "") + spec["geometry_note"]
    r["thermal_note"] = note
    r["geometry_mode"] = spec["geometry_mode"]
    r["geometry_note"] = spec["geometry_note"]
    r["coil_shape"] = spec["coil_shape"]
    r["fer_shape"] = spec["fer_shape"]
    r["geometry_fallback"] = spec["geometry_fallback"]
    r["geometry_build"] = spec["geometry_build"]
    r["contact_R_m2K_W"] = CONTACT_R
    r["radiation"] = RADIATION
    r["htc_convection_W_m2K"] = HTC_CONV
    r["effective_htc_W_m2K"] = HTC
    r["base_htc_W_m2K"] = BASE_HTC
    r["area_factor"] = AREA_FACTOR
    r["htc"] = spec["htc"]
    r["htc_source"] = spec["htc_source"]
    r["htc_status"] = spec["htc_status"]
    r["htc_calibrated"] = spec["htc_calibrated"]
    r["cool"] = spec["cool"]
    r["fan"] = spec["fan"]
    r["fanQ_m3h"] = spec["fanQ_m3h"]
    r["hEff_W_m2K"] = spec["hEff_W_m2K"]
    r["layers"] = spec["layers"]
    r["input_snapshot"] = spec["input_snapshot"]
    r["full_model"] = spec["full_model"]
    return r


def main():
    import sys
    mode = sys.argv[1] if len(sys.argv) > 1 else "low"
    cases = [("core_low", LOSSES["core_both_range_W"][0])] if mode == "low" else [("core_high", LOSSES["core_both_range_W"][1])]
    out = []
    for label, loss in cases:
        try:
            r = solve_case(label, loss)
            print(label, r)
            out.append(r)
        except Exception as e:
            print(label, type(e).__name__, e)
            out.append({"case": label, "error": "%s: %s" % (type(e).__name__, e)})
    with open("validation_icepak_thermal_%s.json" % mode, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)

if __name__ == "__main__":
    main()
