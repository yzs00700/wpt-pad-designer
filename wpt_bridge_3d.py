# -*- coding: utf-8 -*-
"""WPT 3D Maxwell 桥接内核（圆形 / DD 双 D）.

真实 3D 几何：实体线圈 + PI 绝缘 + 磁板 + 导热层 + 铝板；
外部端子 + 矩阵 + 85 kHz 涡流场。

注意：
  * 已支持 circ、dd（DD/DDQ）与 BP 矩形；DDQ 走独立模块
    wpt_bridge_3d_ddq.py，不能把 2D 结果冒充 3D。
  * 线圈为“等效 N 匝实体绕组”，不是逐匝螺旋。
  * 外部引线会引入电感，返回 raw 与近似修正后的 coil 值。
"""
import math
import os
import re
import subprocess
import sys
import time

from ansys.aedt.core import Maxwell3d
from ansys.aedt.core.modules.boundary.maxwell_boundary import (
    MatrixACMagnetic, SourceACMagnetic,
)

_DATA_DIR = os.environ.get("WPT_DATA_DIR")
OUT = os.path.join(_DATA_DIR, "jobs_3d") if _DATA_DIR else os.path.join(os.environ.get("TEMP", os.getcwd()), "wpt_sim", "ui_cases_3d")
os.makedirs(OUT, exist_ok=True)
AUDIT_OUT = os.path.join(_DATA_DIR, "simulation_outputs") if _DATA_DIR else os.path.join(os.path.dirname(os.path.abspath(__file__)), "simulation_outputs")
os.makedirs(AUDIT_OUT, exist_ok=True)
MU0 = 4 * math.pi * 1e-7


def _wait_image(path, tries=12):
    """AEDT 图片可能异步落盘；短暂等待后确认文件非空。"""
    for _ in range(tries):
        if path and os.path.exists(path) and os.path.getsize(path) > 1000:
            return True
        time.sleep(0.5)
    return bool(path and os.path.exists(path) and os.path.getsize(path) > 1000)


def _fit_model_view(m):
    """让 AEDT 图形窗口把整个模型缩放到视图中心；失败不影响求解。"""
    try:
        m.modeler["Region"].visibility = False
    except Exception:
        pass
    try:
        m.modeler.fit_all()
    except Exception:
        pass
    # FitAll 在部分版本会把隐藏的求解域也算进视野；ZoomToFit 只按可见对象收紧。
    try:
        m.modeler.oeditor.ZoomToFit()
    except Exception:
        pass


def _aedt_exe():
    p = os.path.dirname(sys.executable)
    for _ in range(6):
        p = os.path.dirname(p)
    exe = os.environ.get("WPT_AEDT_EXE") or os.path.join(p, "ansysedt.exe")
    return exe if os.path.exists(exe) else None


def _bmax_ironpython(project_file, design_name, fer_objects, freq_hz):
    """用 AEDT IronPython FieldsReporter 扫磁板最大 B（gRPC 的 CalcStack 不可用）。"""
    if not fer_objects:
        return {"error": "no ferrite objects"}
    exe = _aedt_exe()
    if not exe:
        return {"error": "ansysedt.exe not found"}
    script = os.path.join(OUT, "bmax_%s.py" % time.strftime("%H%M%S"))
    body = (
        "# -*- coding: utf-8 -*-\n"
        "import ScriptEnv\n"
        "ScriptEnv.Initialize(\"Ansoft.ElectronicsDesktop\")\n"
        "oDesktop.RestoreWindow()\n"
        "p = oDesktop.OpenProject(%r)\n"
        "d = p.SetActiveDesign(%r)\n"
        "m = d.GetModule(\"FieldsReporter\")\n"
        "best = -1.0\n"
        "best_name = \"\"\n"
        "for name in %r:\n"
        "    try:\n"
        "        m.CalcStack(\"clear\")\n"
        "        m.EnterQty(\"B\")\n"
        "        m.CalcOp(\"Mag\")\n"
        "        m.EnterVol(name)\n"
        "        m.CalcOp(\"Maximum\")\n"
        "        v = m.GetTopEntryValue(\"Setup1 : LastAdaptive\", [\"Freq:=\", %r])\n"
        "        f = float(v[0])\n"
        "        if f > best:\n"
        "            best = f\n"
        "            best_name = name\n"
        "    except Exception as e:\n"
        "        pass\n"
        "print(\"WPT_BMAX %%.9f %%s\" %% (best, best_name))\n"
        "p.Close()\n"
        "oDesktop.QuitApplication()\n"
    ) % (project_file, design_name, list(fer_objects), "%gHz" % freq_hz)
    try:
        with open(script, "w", encoding="utf-8") as f:
            f.write(body)
        r = subprocess.run([exe, "-ng", "-runscriptandexit", script],
                           capture_output=True, text=True, timeout=180)
        out = (r.stdout or "") + "\n" + (r.stderr or "")
        m = re.search(r"WPT_BMAX\s+([0-9.eE+-]+)\s+(\S+)", out)
        if not m:
            return {"error": "bmax script output missing", "log": out[-300:]}
        val = float(m.group(1))
        return {"bmax_T": val, "bmax_mT": round(val * 1000.0, 3),
                "tile": m.group(2), "tiles": len(fer_objects)}
    except Exception as e:
        return {"error": type(e).__name__ + ": " + str(e)[:200]}
    finally:
        try:
            os.remove(script)
        except Exception:
            pass


def _solve_quality(m, setup_name="Setup1", max_passes=4):
    """读取 AEDT profile：Passes / 状态。Passes < 最大 Passes 视为自适应收敛。"""
    try:
        prof = m.get_profile(setup_name)
        key = list(prof.keys())[0]
        p = prof[key]
        passes = getattr(p, "num_adaptive_passes", None)
        status = getattr(p, "status", None)
        st = str(status or "").lower()
        converged = None
        if passes is not None:
            if "normal" in st or "complet" in st:
                # 未到最大 Passes 才可认定自适应收敛；到上限时 ΔE 未回传，按需复核
                converged = True if passes < max_passes else None
            elif st:
                converged = False
        et = getattr(p, "elapsed_time", None)
        elapsed = et.total_seconds() if hasattr(et, "total_seconds") else None
        return {"passes": passes, "max_passes": max_passes, "status": status,
                "converged": converged, "elapsed_s": round(elapsed, 1) if elapsed else None}
    except Exception as e:
        return {"error": type(e).__name__ + ": " + str(e)[:160]}


def _model_manifest(mdl):
    """返回 AEDT 中实际存在的实体清单，用于核对“工作记录 = 导入仿真的模型”。"""
    out = []
    try:
        names = list(mdl.modeler.object_names)
    except Exception:
        return out
    for nm in names:
        try:
            o = mdl.modeler[nm]
            bb = [float(v) for v in o.bounding_box]
            dx = round(abs(bb[3] - bb[0]), 2)
            dy = round(abs(bb[4] - bb[1]), 2)
            dz = round(abs(bb[5] - bb[2]), 2)
            out.append({"name": str(nm), "material": str(getattr(o, "material_name", "") or ""),
                        "dx": dx, "dy": dy, "dz": dz, "zmin": round(min(bb[2], bb[5]), 2)})
        except Exception:
            out.append({"name": str(nm), "material": "", "dx": None, "dy": None,
                        "dz": None, "zmin": None})
    out.sort(key=lambda r: (r["zmin"] if r["zmin"] is not None else 1e9, r["name"]))
    return out[:120]


def _export_3d_audit(m, case_id, active_objects, ferrite_objects, sweep, freq):
    """导出 3D 真模型截图与 B 场云图；失败不影响 L/M/k 主结果。"""
    #  solve 后场图/模型图也重新全览一次，避免只拍到局部特征
    _fit_model_view(m)
    exports = os.path.join(AUDIT_OUT, case_id, "exports")
    os.makedirs(exports, exist_ok=True)
    artifacts, errors = {}, []

    def rel(path):
        return os.path.relpath(path, os.path.join(AUDIT_OUT, case_id)).replace("\\", "/")

    try:
        p = m.post.export_model_picture(os.path.join(exports, "model_geometry.png"),
            show_axis=True, show_grid=True, show_ruler=True, show_region=False,
            selections=active_objects, orientation="isometric", width=1800, height=1300)
        if _wait_image(p):
            artifacts["model"] = rel(p)
        else:
            errors.append("model:empty image")
    except Exception as e:
        errors.append("model:%s:%s" % (type(e).__name__, str(e)[:160]))

    for name, assignment, phase, kind, orient in (
            ("B_ferrite_0deg", ferrite_objects, "0deg", "volume", "isometric"),
            ("B_ferrite_90deg", ferrite_objects, "90deg", "volume", "isometric"),
            ("B_all_0deg", active_objects, "0deg", "surface", "isometric"),
            ("B_all_front", active_objects, "0deg", "surface", "front"),
            ("B_all_side", active_objects, "0deg", "surface", "right"),
            ("B_all_top", active_objects, "0deg", "surface", "top")):
        try:
            try:
                if kind == "volume":
                    m.post.create_fieldplot_volume(assignment=assignment, quantity="Mag_B", setup=sweep,
                        intrinsics={"Freq": "%gHz" % freq, "Phase": phase}, plot_name=name,
                        field_type="AC Magnetic Fields")
                else:
                    m.post.create_fieldplot_surface(assignment=assignment, quantity="Mag_B", setup=sweep,
                        intrinsics={"Freq": "%gHz" % freq, "Phase": phase}, plot_name=name,
                        field_type="AC Magnetic Fields")
            except Exception:
                # 某些模型/版本只接受另一种场图类型
                m.post.create_fieldplot_surface(assignment=assignment, quantity="Mag_B", setup=sweep,
                    intrinsics={"Freq": "%gHz" % freq, "Phase": phase}, plot_name=name,
                    field_type="AC Magnetic Fields")
            path = os.path.join(exports, name + ".png")
            _fit_model_view(m)
            p = m.post.export_model_picture(path, orientation=orient, width=1800, height=1300,
                field_selections=name, selections=active_objects, show_axis=True,
                show_grid=True, show_ruler=True, show_region=False)
            if _wait_image(p):
                artifacts[name] = rel(p)
            else:
                errors.append("%s:empty image" % name)
        except Exception as e:
            errors.append("%s:%s:%s" % (name, type(e).__name__, str(e)[:160]))
    return {"case_id": case_id, "base_url": "/artifacts/%s/" % case_id,
            "artifacts": artifacts, "errors": errors}


def _num(v):
    if v is None:
        return None
    # pyAEDT 的 get_expression_data 返回 (频率数组, 数值数组) 二元组；
    # 第一个数组是频率（GHz），第二个才是 L/M 数值（nH）。
    if isinstance(v, (tuple, list)) and len(v) == 2 and hasattr(v[0], "__len__") and hasattr(v[1], "__len__"):
        return _num(v[1])
    if hasattr(v, "__len__"):
        try:
            seq = list(v)
            for x in reversed(seq):
                r = _num(x)
                if r is not None:
                    return r
            return None
        except Exception:
            pass
    try:
        return complex(v).real
    except Exception:
        try:
            return float(v)
        except Exception:
            return None


def _matrix_uh(d, expr):
    """读取 Maxwell L 矩阵：AEDT 的 L 报告默认以 nH 返回。"""
    v = _num(d.get_expression_data(expr))
    return None if v is None else v / 1000.0


def _rounded_plate(mdl, name, xlen, ylen, z0, h, material, r=0.0):
    """Create a square/rect plate with vertical-edge fillet R.

    R=0 keeps the original sharp box. R close to half-width is approximated by a
    cylinder to avoid CAD fillet failures at tangency.
    """
    obj = mdl.create_box(origin=[-xlen / 2.0, -ylen / 2.0, z0],
                         sizes=[xlen, ylen, h], name=name, material=material)
    try:
        r = float(r or 0.0)
    except Exception:
        r = 0.0
    if r <= 0.01:
        return obj
    half = min(xlen, ylen) / 2.0
    if r >= half * 0.90:
        try:
            obj.delete()
        except Exception:
            pass
        return mdl.create_cylinder(orientation="Z", origin=[0, 0, z0],
                                   radius=half, height=h, name=name,
                                   material=material)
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
            obj.fillet(edges=edges, radius=r)
        except Exception:
            pass
    return obj


def _tile_boxes(mdl, prefix, xlen, ylen, z0, th, tile, gap, material):
    """方形磁板拼块：直接生成独立实体，避免切槽在横竖交叉处产生薄片网格。"""
    tile = max(1.0, float(tile or 0.0))
    gap = max(0.0, float(gap or 0.0))
    nx = max(1, int(math.ceil(xlen / tile)))
    ny = max(1, int(math.ceil(ylen / tile)))
    sx, sy = xlen / nx, ylen / ny
    out = []
    for i in range(nx):
        for j in range(ny):
            x0 = -xlen / 2.0 + i * sx + (gap / 2.0 if i > 0 else 0.0)
            x1 = -xlen / 2.0 + (i + 1) * sx - (gap / 2.0 if i < nx - 1 else 0.0)
            y0 = -ylen / 2.0 + j * sy + (gap / 2.0 if j > 0 else 0.0)
            y1 = -ylen / 2.0 + (j + 1) * sy - (gap / 2.0 if j < ny - 1 else 0.0)
            if x1 - x0 < 0.05 or y1 - y0 < 0.05:
                continue
            out.append(mdl.create_box(origin=[x0, y0, z0],
                                      sizes=[x1 - x0, y1 - y0, th],
                                      name="%s_%d_%d" % (prefix, i + 1, j + 1),
                                      material=material))
    return out


def _tile_cut(mdl, plate, xlen, ylen, z0, th, tile, gap):
    """在方形/矩形磁板上切出拼缝（air slots），保留磁板对象名。仅方形磁板使用。"""
    try:
        tile = float(tile or 0.0)
        gap = float(gap or 0.0)
    except Exception:
        return
    if tile <= 0.5 or gap <= 0.01 or xlen <= 1 or ylen <= 1:
        return
    nx = max(1, int(math.ceil(xlen / tile)))
    ny = max(1, int(math.ceil(ylen / tile)))
    if nx <= 1 and ny <= 1:
        return
    tools = []
    try:
        xcuts = [-xlen / 2.0 + i * xlen / nx for i in range(1, nx)]
        for i, x in enumerate(xcuts, 1):
            tools.append(mdl.create_box(
                origin=[x - gap / 2.0, -ylen / 2.0 - 2.0, z0 + 0.02],
                sizes=[gap, ylen + 4.0, max(0.01, th - 0.04)],
                name="_gapx_%d" % i, material="vacuum"))
        # 横向缝按纵向缝断开，避免切刀互相重叠（AEDT 会报 Parts ... intersect）
        xe = [-xlen / 2.0 - 2.0]
        for x in xcuts:
            xe += [x - gap / 2.0, x + gap / 2.0]
        xe += [xlen / 2.0 + 2.0]
        for j in range(1, ny):
            y = -ylen / 2.0 + j * ylen / ny
            for k in range(0, len(xe) - 1, 2):
                x0, x1 = xe[k], xe[k + 1]
                if x1 - x0 <= 0.05:
                    continue
                tools.append(mdl.create_box(
                    origin=[x0, y - gap / 2.0, z0 + 0.02],
                    sizes=[x1 - x0, gap, max(0.01, th - 0.04)],
                    name="_gapy_%d_%d" % (j, k // 2), material="vacuum"))
        for b in tools:
            try:
                mdl.subtract(plate, b, keep_originals=False)
            except Exception:
                try:
                    b.delete()
                except Exception:
                    pass
    except Exception:
        for b in tools:
            try:
                b.delete()
            except Exception:
                pass


def build_and_solve_3d(q):
    t0 = time.time()
    shape = str(q.get("shape", "circ"))
    if isinstance(q.get("rx"), dict) and shape != "circ":
        raise ValueError("3D 分侧 RX 目前仅支持圆形线圈（TX 必须为 circ）；方形/矩形/DD 请保持 TX/RX 同几何")
    if shape == "dd":
        _ddt = str(q.get("ddType") or "").lower()
        if _ddt == "bp":
            return build_and_solve_rect_3d(q)
        if _ddt == "ddq":
            from wpt_bridge_3d_ddq import build_and_solve_ddq_3d
            return build_and_solve_ddq_3d(q)
        return build_and_solve_dd_3d(q)
    if shape in ("sq", "rect"):
        return build_and_solve_rect_3d(q)
    if shape != "circ":
        raise ValueError("3D Maxwell 支持圆形、方形、矩形、DD、DDQ 与 BP；其他结构暂无 3D 模型")

    SIDE = str(q.get("side", "both") or "both").lower()
    if SIDE == "compare":
        SIDE = "both"
    if SIDE not in ("tx", "rx", "both"):
        SIDE = "both"
    PAIR = SIDE == "both"

    OD = float(q["OD"])
    ID = float(q.get("ID") or OD * 0.48)
    N = int(round(float(q.get("N", 12))))
    GAP = float(q.get("gap", 30))
    FREQ = float(q.get("freq", 85000))
    TF = float(q.get("tf", 3))
    TA = float(q.get("ta", 3))
    DFER = float(q.get("Dfer") or OD + 50)
    DALU = float(q.get("Dalu") or DFER * 0.97)
    DFERL = float(q.get("DferL") or DFER)
    DALUL = float(q.get("DaluL") or DALU)
    TIMD = max(2.0, float(q.get("timD") or DALU))
    TIMDL = max(2.0, float(q.get("timL") or TIMD))
    FER_SHAPE = str(q.get("ferShape", "round")).lower()
    FER_MODE = str(q.get("ferMode", "tiled")).lower()
    FER_ON = str(q.get("ferOn", "1")).lower() not in ("0", "false", "no")
    ALU_ON = str(q.get("aluOn", "1")).lower() not in ("0", "false", "no")
    TIM_ON = str(q.get("timOn", "1")).lower() not in ("0", "false", "no")
    INS_ON = str(q.get("insOn", "1")).lower() not in ("0", "false", "no")
    REGION_ACC = str(q.get("regionMode") or "fast").lower() in ("accurate", "precision", "precise")
    FER_R = float(q.get("ferR") or 0.0)
    LEAD = float(q.get("lead_mm") or 0.0)
    INS = float(q.get("ins") or 0.25)
    TIM = float(q.get("tim") or 0.5)
    FER_MU = float(q.get("ferMu", 3300))
    ALU_SIG = float(q.get("aluSig", 3.55e7))
    COIL_H = float(q.get("coilH", 4))
    RMEAN = (OD + ID) / 4.0

    RX_SPEC = q.get("rx") if isinstance(q.get("rx"), dict) else None
    RX_SPLIT = bool(RX_SPEC)
    if RX_SPLIT and str(RX_SPEC.get("shape") or "circ").lower() != "circ":
        raise ValueError("3D 分侧 RX 目前仅支持圆形线圈；RX 为方/矩形时请先改为圆形，或保持 TX/RX 同几何")

    def _rxv(key, fallback):
        if not RX_SPLIT:
            return fallback
        v = RX_SPEC.get(key)
        return fallback if v is None else v

    def _fer_label(v):
        return "".join(ch if ch.isalnum() else "_" for ch in str(v or "").strip()).strip("_")

    def _side_geom(od, id_, n, coil_h, wire_in):
        # 真实平面螺旋绕组：等效铜线直径，按实际节距限制避免匝间穿模
        wire_d = max(0.8, min(20.0, float(wire_in or 4.0)))
        r_out = max(wire_d, od / 2.0 - wire_d / 2.0)
        r_in = max(wire_d * 1.1, id_ / 2.0 + wire_d / 2.0)
        pitch = (r_out - r_in) / max(n, 1)
        if pitch < wire_d * 1.02:
            wire_d = max(0.8, pitch * 0.94)
            r_out = max(wire_d, od / 2.0 - wire_d / 2.0)
            r_in = min(max(wire_d * 1.1, id_ / 2.0 + wire_d / 2.0), r_out - wire_d * 1.1)
        # 圆线直径可能大于线圈标称高度：3D 绕组高度取两者较大值，保证线体不穿入 PI 层
        coil_h3 = max(coil_h, wire_d + 0.2)
        return {"od": od, "id": id_, "n": n, "wire_d": wire_d, "r_out": r_out,
                "r_in": r_in, "pitch": pitch, "coil_h": coil_h, "coil_h3": coil_h3}

    TX = _side_geom(OD, ID, N, COIL_H, q.get("copperEqD") or q.get("bundleOD") or 4.0)
    TX.update(tf=TF, ta=TA, dfer=DFER, dalu=DALU, dferl=DFERL, dalul=DALUL,
              timd=TIMD, timdl=TIMDL, fer_shape=FER_SHAPE, fer_mu=FER_MU,
              fer_label=_fer_label(q.get("ferName")), tile=q.get("tile"),
              gap_tile=q.get("gapTile"), fer_r=FER_R, ins=INS, tim=TIM, lead=LEAD)
    if RX_SPLIT:
        RX_OD = float(_rxv("OD", OD))
        RX_ID = float(RX_SPEC.get("ID") or RX_OD * 0.48)
        RX_N = int(round(float(_rxv("N", N))))
        RX_TF = float(_rxv("tf", TF))
        RX_TA = float(_rxv("ta", TA))
        RX_DFER = float(_rxv("Dfer", RX_OD + 50))
        RX_DALU = float(_rxv("Dalu", RX_DFER * 0.97))
        RX_DFERL = float(_rxv("DferL", RX_DFER))
        RX_DALUL = float(_rxv("DaluL", RX_DALU))
        RX_TIMD = max(2.0, float(_rxv("timD", RX_DALU)))
        RX_TIMDL = max(2.0, float(_rxv("timL", RX_TIMD)))
        RX_FER_SHAPE = str(_rxv("ferShape", "round")).lower()
        RX_FER_MU = float(_rxv("ferMu", FER_MU))
        RX_ALU_SIG = float(_rxv("aluSig", ALU_SIG))
        RX_FER_LABEL = _fer_label(_rxv("ferName", q.get("ferName") or ""))
        RX_COIL_H = float(_rxv("coilH", COIL_H))
        RX_WIRE_IN = _rxv("copperEqD", None) or _rxv("bundleOD", None) or q.get("copperEqD") or q.get("bundleOD") or 4.0
        RX_LEAD = float(_rxv("lead_mm", LEAD))
        RX_INS = float(_rxv("ins", INS))
        RX_TIM = float(_rxv("tim", TIM))
        RX_FER_R = float(_rxv("ferR", FER_R))
        RX = _side_geom(RX_OD, RX_ID, RX_N, RX_COIL_H, RX_WIRE_IN)
        RX.update(tf=RX_TF, ta=RX_TA, dfer=RX_DFER, dalu=RX_DALU, dferl=RX_DFERL, dalul=RX_DALUL,
                  timd=RX_TIMD, timdl=RX_TIMDL, fer_shape=RX_FER_SHAPE, fer_mu=RX_FER_MU,
                  alu_sig=RX_ALU_SIG, fer_label=RX_FER_LABEL, tile=_rxv("tile", q.get("tile")),
                  gap_tile=_rxv("gapTile", q.get("gapTile")), fer_r=RX_FER_R,
                  ins=RX_INS, tim=RX_TIM, lead=RX_LEAD)
    else:
        RX = dict(TX)

    # 引线/求解域包络：只计入实际安装的层，避免未安装的磁板/铝板把模型撑大
    def _lat_ref_of(s):
        lat = s["od"] / 2.0
        if INS_ON:
            lat = max(lat, s["dferl"] / 2.0)
        if FER_ON:
            lat = max(lat, s["dferl"] / 2.0)
        if TIM_ON:
            lat = max(lat, s["timd"] / 2.0)
        if ALU_ON:
            lat = max(lat, s["dalul"] / 2.0)
        return lat

    _lat_candidates = []
    if SIDE in ("tx", "both"):
        _lat_candidates += [_lat_ref_of(TX) + 10.0, TX["r_out"] + LEAD]
    if SIDE in ("rx", "both"):
        _lat_candidates += [_lat_ref_of(RX) + 10.0, RX["r_out"] + RX["lead"]]
    RB = max(_lat_candidates)
    _lat_ref = _lat_ref_of(TX)
    Z_RX = (GAP + TX["coil_h3"]) if PAIR else 0.0

    tag = time.strftime("%H%M%S")
    proj = os.path.join(OUT, "ui3d_%s" % tag)
    export_images = str(q.get("exportImages", "1")).lower() not in ("0", "false", "no")

    def make(new, gui=True):
        # 3D 截图/场图要求 AEDT 图形模式；求解可回退到非图形模式
        return Maxwell3d(version="2025.2", non_graphical=not (export_images and gui), new_desktop=new,
                         solution_type="EddyCurrent", project=proj, design="ui3d")

    try:
        m = make(export_images)
        desktop = "new-gui" if export_images else "reused"
    except Exception:
        try:
            m = make(True)
            desktop = "new"
        except Exception:
            export_images = False
            m = make(True, gui=False)
            desktop = "new-nogui"
    mdl = m.modeler
    mdl.model_units = "mm"

    try:
        fer_label = TX["fer_label"]
        fer_name = ("fer_" + fer_label + "_mu%d" % int(FER_MU)) if fer_label else ("fer_mu%d" % int(FER_MU))
        if not m.materials.exists_material(fer_name):
            fm = m.materials.add_material(fer_name)
            fm.permeability = FER_MU
            fm.conductivity = 1.0
        if abs(float(RX["fer_mu"]) - FER_MU) < 1e-9:
            rx_fer_name = fer_name
        else:
            rx_fer_name = "fer_rx_mu%d" % int(RX["fer_mu"])
            if not m.materials.exists_material(rx_fer_name):
                rm = m.materials.add_material(rx_fer_name)
                rm.permeability = RX["fer_mu"]
                rm.conductivity = 1.0
        alu_name = "alu_%d" % round(ALU_SIG / 1e5)
        if not m.materials.exists_material(alu_name):
            am = m.materials.add_material(alu_name)
            am.conductivity = ALU_SIG
            am.permeability = 1.00000037
        if abs(float(RX.get("alu_sig", ALU_SIG)) - ALU_SIG) < 1e-9:
            rx_alu_name = alu_name
        else:
            rx_alu_name = "alu_rx_%d" % round(float(RX["alu_sig"]) / 1e5)
            if not m.materials.exists_material(rx_alu_name):
                am = m.materials.add_material(rx_alu_name)
                am.conductivity = float(RX["alu_sig"])
                am.permeability = 1.00000037
        # 绝缘层/TIM 用独立材质（不挂 vacuum，避免被渲染成绿色误认为磁板）
        pi_name = "WPT_PI"
        if not m.materials.exists_material(pi_name):
            pm = m.materials.add_material(pi_name)
            try:
                pm.permittivity = 3.4
                pm.conductivity = 0.0
            except Exception:
                pass
        tim_name = "WPT_TIM"
        if not m.materials.exists_material(tim_name):
            tm = m.materials.add_material(tim_name)
            try:
                tm.permittivity = 4.0
                tm.conductivity = 0.0
            except Exception:
                pass

        def cyl(name, r, z0, h, material):
            return mdl.create_cylinder(orientation="Z", origin=[0, 0, z0], radius=r,
                                        height=h, name=name, material=material)

        def plate(name, xlen, ylen, z0, h, material):
            return mdl.create_box(origin=[-xlen / 2.0, -ylen / 2.0, z0],
                                  sizes=[xlen, ylen, h], name=name, material=material)

        alu_tx = alu_rx = None
        # TX 背面叠层：按安装开关逐层构建（PI / 磁板 / TIM / 铝板），z 链只在层存在时推进
        if SIDE in ("tx", "both"):
            sq = TX["fer_shape"] == "square"
            z = 0.0
            if INS_ON:
                if sq:
                    _rounded_plate(mdl, "pi_tx", TX["dferl"], TX["dfer"], z - TX["ins"], TX["ins"], pi_name, TX["fer_r"])
                else:
                    cyl("pi_tx", TX["dfer"] / 2, z - TX["ins"], TX["ins"], pi_name)
                z -= TX["ins"]
            if FER_ON:
                if sq:
                    _fer_tx = _rounded_plate(mdl, "fer_tx", TX["dferl"], TX["dfer"], z - TX["tf"], TX["tf"], fer_name, TX["fer_r"])
                    _tile_cut(mdl, _fer_tx, TX["dferl"], TX["dfer"], z - TX["tf"], TX["tf"], TX["tile"], TX["gap_tile"])
                else:
                    cyl("fer_tx", TX["dfer"] / 2, z - TX["tf"], TX["tf"], fer_name)
                z -= TX["tf"]
            if TIM_ON:
                if sq:
                    _rounded_plate(mdl, "tim_tx", TX["timdl"], TX["timd"], z - TX["tim"], TX["tim"], tim_name, TX["fer_r"])
                else:
                    cyl("tim_tx", TX["timd"] / 2, z - TX["tim"], TX["tim"], tim_name)
                z -= TX["tim"]
            if ALU_ON:
                if sq:
                    alu_tx = _rounded_plate(mdl, "alu_tx", TX["dalul"], TX["dalu"], z - TX["ta"], TX["ta"], alu_name, TX["fer_r"])
                else:
                    alu_tx = cyl("alu_tx", TX["dalu"] / 2, z - TX["ta"], TX["ta"], alu_name)
                z -= TX["ta"]
        # RX mirrored above gap（留 0.05 mm 间隙，避免与线圈顶面重合被判相交）
        if SIDE in ("rx", "both"):
            sq = RX["fer_shape"] == "square"
            zpi = (Z_RX + RX["coil_h3"] + 0.05) if PAIR else (RX["coil_h3"] + 0.05)
            z = zpi
            if INS_ON:
                if sq:
                    _rounded_plate(mdl, "pi_rx", RX["dferl"], RX["dfer"], z, RX["ins"], pi_name, RX["fer_r"])
                else:
                    cyl("pi_rx", RX["dfer"] / 2, z, RX["ins"], pi_name)
                z += RX["ins"]
            if FER_ON:
                if sq:
                    _fer_rx = _rounded_plate(mdl, "fer_rx", RX["dferl"], RX["dfer"], z, RX["tf"], rx_fer_name, RX["fer_r"])
                    _tile_cut(mdl, _fer_rx, RX["dferl"], RX["dfer"], z, RX["tf"], RX["tile"], RX["gap_tile"])
                else:
                    cyl("fer_rx", RX["dfer"] / 2, z, RX["tf"], rx_fer_name)
                z += RX["tf"]
            if TIM_ON:
                if sq:
                    _rounded_plate(mdl, "tim_rx", RX["timdl"], RX["timd"], z, RX["tim"], tim_name, RX["fer_r"])
                else:
                    cyl("tim_rx", RX["timd"] / 2, z, RX["tim"], tim_name)
                z += RX["tim"]
            if ALU_ON:
                if sq:
                    alu_rx = _rounded_plate(mdl, "alu_rx", RX["dalul"], RX["dalu"], z, RX["ta"], rx_alu_name, RX["fer_r"])
                else:
                    alu_rx = cyl("alu_rx", RX["dalu"] / 2, z, RX["ta"], rx_alu_name)
                z += RX["ta"]

        # 视觉区分：绝缘层淡蓝、TIM 淡黄（材质已独立，再用颜色强化，不影响求解）
        for _nm, _rgb in (("pi_tx", (120, 175, 235)), ("pi_rx", (120, 175, 235)),
                          ("tim_tx", (250, 205, 120)), ("tim_rx", (250, 205, 120))):
            try:
                if _nm in mdl.object_names:
                    mdl[_nm].color = _rgb
            except Exception:
                pass

        def make_coil(tagc, spec, z, up=True):
            """连续平面螺旋（外→内），圆截面铜线；两端径向引线做端子。
            TX 的内端子从上方越过线圈，RX 从下方（气隙侧）绕出，避免穿 PI/磁板。"""
            turns = max(1, spec["n"])
            r_out, r_in = spec["r_out"], spec["r_in"]
            wire_d, coil_h3 = spec["wire_d"], spec["coil_h3"]
            steps = max(180, int(turns * 56))
            a0 = -math.pi / 2.0
            pts = []
            for i in range(steps + 1):
                t = i / float(steps)
                ang = a0 + 2.0 * math.pi * turns * t
                r = r_out - (r_out - r_in) * t
                pts.append([r * math.cos(ang), r * math.sin(ang), z])
            arc = mdl.create_polyline(pts, xsection_type="Circle",
                                      xsection_width="%gmm" % wire_d,
                                      xsection_num_seg=8, name=tagc + "_spiral",
                                      material="copper")
            # 外端子：从外圈顶部沿 +Y 引出；内端子：从内圈顶部回到中心
            l1 = mdl.create_box(origin=[-wire_d / 2.0, -RB, z - coil_h3 / 2.0],
                                sizes=[wire_d, RB - r_out + wire_d, coil_h3],
                                name=tagc + "_lead_out", material="copper")
            # 内端子：从内圈顶部向上越过线圈，再径向引到区域边界，避免穿过 PI 层
            z_ret = z + (1.0 if up else -1.0) * (coil_h3 / 2.0 + wire_d * 0.75)
            via = mdl.create_box(origin=[-wire_d / 2.0, -r_in - wire_d / 2.0, min(z, z_ret)],
                                 sizes=[wire_d, wire_d, abs(z_ret - z)],
                                 name=tagc + "_via_in", material="copper")
            ret = mdl.create_box(origin=[-wire_d / 2.0, -RB, z_ret - wire_d / 2.0],
                                 sizes=[wire_d, RB - r_in + wire_d, wire_d],
                                 name=tagc + "_return_in", material="copper")
            u = mdl.unite([arc.name, l1.name, via.name, ret.name])
            nm = u[0] if isinstance(u, (list, tuple)) else u
            o = mdl.objects[nm] if isinstance(nm, str) else nm
            faces = []
            for f in o.faces:
                try:
                    cc = f.center
                    if abs(cc[1] + RB) < 0.6 and abs(cc[0]) < wire_d:
                        faces.append((f.id, cc, f.normal, "term"))
                except Exception:
                    pass
            faces.sort(key=lambda t: t[1][2])
            return o, [(f[0], f[1], f[2]) for f in faces]

        o1 = o2 = None
        f1 = f2 = []
        if SIDE in ("tx", "both"):
            o1, f1 = make_coil("tx", TX, TX["coil_h3"] / 2.0, True)
        if SIDE in ("rx", "both"):
            zcoil_rx = (Z_RX + RX["coil_h3"] / 2.0) if PAIR else (RX["coil_h3"] / 2.0)
            o2, f2 = make_coil("rx", RX, zcoil_rx, False)
        if SIDE in ("tx", "both") and len(f1) != 2:
            raise RuntimeError("TX 3D 线圈端子面识别失败")
        if SIDE in ("rx", "both") and len(f2) != 2:
            raise RuntimeError("RX 3D 线圈端子面识别失败")

        built = []
        if SIDE in ("tx", "both"):
            built.append(("tx", f1))
        if SIDE in ("rx", "both"):
            built.append(("rx", f2))
        for tagc, faces in built:
            for j, (fid, cc, nn) in enumerate(faces):
                m.assign_coil(assignment=[fid], conductors_number=1,
                              polarity="Positive" if j == 0 else "Negative",
                              name="C_%s_%d" % (tagc, j))
            m.assign_winding(assignment=None, winding_type="Current", is_solid=False,
                             current=1, name="W_%s" % tagc)
            m.add_winding_coils("W_%s" % tagc, ["C_%s_0" % tagc, "C_%s_1" % tagc])

        src_names = []
        if SIDE in ("tx", "both"):
            src_names.append("W_tx")
        if SIDE in ("rx", "both"):
            src_names.append("W_rx")
        m.assign_matrix(MatrixACMagnetic(
            signal_sources=[SourceACMagnetic(name=n) for n in src_names],
            matrix_name="Lmatrix"))

        try:
            eddy_targets = []
            if SIDE in ("tx", "both"):
                eddy_targets.append("alu_tx")
            if SIDE in ("rx", "both"):
                eddy_targets.append("alu_rx")
            m.eddy_effects_on(assignment=eddy_targets)
        except Exception:
            pass

        # 求解域：横向到引线末端 + 余量；z 按 TX/RX 各自实际叠层高度
        _pad = (max(180.0, 0.90 * RB) if REGION_ACC else max(120.0, 0.80 * RB))
        _reg = RB
        _below_tx = ((TX["ins"] if INS_ON else 0.0) + (TX["tf"] if FER_ON else 0.0)
                     + (TX["tim"] if TIM_ON else 0.0) + (TX["ta"] if ALU_ON else 0.0))
        _below_rx = ((RX["ins"] if INS_ON else 0.0) + (RX["tf"] if FER_ON else 0.0)
                     + (RX["tim"] if TIM_ON else 0.0) + (RX["ta"] if ALU_ON else 0.0))
        _z0 = -_below_tx - _pad
        if PAIR:
            _z1 = Z_RX + RX["coil_h3"] + _below_rx + _pad
        elif SIDE == "rx":
            _z1 = RX["coil_h3"] + _below_rx + _pad
        else:
            _z1 = TX["coil_h3"] + _below_tx + _pad
        box = mdl.create_box(origin=[-_reg, -_reg, _z0],
                             sizes=[2 * _reg, 2 * _reg, _z1 - _z0], name="Region")
        box.material_name = "vacuum"
        m.assign_radiation([box])
        # 隐藏求解域，再全览模型：否则 FitAll 会把巨大 Region 算进去，
        # 图形窗口里线圈只占很小一块。
        try:
            m.modeler[box.name].visibility = False
        except Exception:
            pass
        _fit_model_view(m)

        setup = m.create_setup("Setup1")
        setup.props["Frequency"] = "%gHz" % FREQ
        setup.props["MaximumPasses"] = 4
        setup.props["PercentError"] = 8
        setup.update()
        ok = m.analyze_setup("Setup1", cores=8, blocking=True)
        quality = _solve_quality(m)
        if not ok:
            try:
                msgs = list(m.odesktop.GetMessages(m.project_name, m.design_name, 2))
                note = " | ".join(msgs[-3:])
            except Exception:
                note = "3D 求解未收敛"
            raise RuntimeError(note[:500])

        sweep = "Setup1 : LastAdaptive"
        exprs = []
        if SIDE in ("tx", "both"):
            exprs.append("Lmatrix.L(W_tx,W_tx)")
        if SIDE in ("rx", "both"):
            exprs.append("Lmatrix.L(W_rx,W_rx)")
        if PAIR:
            exprs.append("Lmatrix.L(W_tx,W_rx)")
        sol = m.post.get_solution_data(
            expressions=exprs,
            report_category="L", setup_sweep_name=sweep)
        L1 = _matrix_uh(sol, "Lmatrix.L(W_tx,W_tx)") if SIDE in ("tx", "both") else None
        L2 = _matrix_uh(sol, "Lmatrix.L(W_rx,W_rx)") if SIDE in ("rx", "both") else None
        MM = _matrix_uh(sol, "Lmatrix.L(W_tx,W_rx)") if PAIR else None
        if PAIR:
            if RX_SPLIT:
                Lraw = L1 if L1 is not None else L2
            else:
                Lraw = (L1 + L2) / 2.0 if L1 and L2 else (L1 or L2)
        else:
            Lraw = L1 if SIDE == "tx" else L2
        Mraw = abs(MM) if (PAIR and MM) else None
        kraw = (Mraw / Lraw) if (Mraw and Lraw) else None

        # 外部引线电感修正（两条平行圆线，长度 RB - 各侧 R_OUT）
        def _lead_corr_of(spec):
            wire_d = spec["wire_d"]
            sep = max(wire_d, 1.0)
            req = math.sqrt(3.0 * max(wire_d, 0.8) * spec["coil_h3"] / math.pi)
            lead_len = max(0.0, RB - spec["r_out"]) * 1e-3
            return 0.4 * (math.log(sep / req) + 0.25) * lead_len  # µH / turn

        lead_L = _lead_corr_of(TX)
        lead_corr = N * N * lead_L
        if RX_SPLIT:
            rx_lead_L = _lead_corr_of(RX)
            rx_lead_corr = RX["n"] * RX["n"] * rx_lead_L
            Lc_tx = (L1 - lead_corr) if L1 else None
            Lc_rx = (L2 - rx_lead_corr) if L2 else None
            Lc = Lc_rx if SIDE == "rx" else Lc_tx
            kc = None
            if PAIR and Mraw and Lc_tx and Lc_rx and Lc_tx > 0 and Lc_rx > 0:
                kc = Mraw / math.sqrt(Lc_tx * Lc_rx)
            if PAIR and Mraw and L1 and L2 and L1 > 0 and L2 > 0:
                kraw = Mraw / math.sqrt(L1 * L2)
        else:
            rx_lead_L = lead_L
            rx_lead_corr = lead_corr
            Lc = (Lraw - lead_corr) if Lraw else None
            Lc_tx = (L1 - lead_corr) if L1 else None
            Lc_rx = (L2 - lead_corr) if L2 else None
            kc = (Mraw / Lc) if (Mraw and Lc) else None

        alu_loss = None
        if ALU_ON and (alu_tx is not None or alu_rx is not None):
            try:
                ctx_alu = "alu_tx" if SIDE in ("tx", "both") else "alu_rx"
                ld = m.post.get_solution_data(expressions=["SolidLoss"], report_category="Loss",
                                              context=ctx_alu, setup_sweep_name=sweep)
                if ld and ld.expressions:
                    alu_loss = _num(ld.get_expression_data(ld.expressions[0]))
            except Exception:
                pass

        case_id = "3d_circ_%s" % tag
        active = []
        if o1 is not None:
            active.append(o1.name)
        if o2 is not None:
            active.append(o2.name)
        fer_objs = []
        if SIDE in ("tx", "both"):
            if FER_ON:
                active.append("fer_tx"); fer_objs.append("fer_tx")
            if ALU_ON and alu_tx is not None:
                active.append("alu_tx")
        if SIDE in ("rx", "both"):
            if FER_ON:
                active.append("fer_rx"); fer_objs.append("fer_rx")
            if ALU_ON and alu_rx is not None:
                active.append("alu_rx")
        model_objects = _model_manifest(m)
        audit = (_export_3d_audit(m, case_id, active, fer_objs, sweep, FREQ) if export_images else
            {"case_id": case_id, "base_url": "", "artifacts": {},
             "errors": ["3D 图像导出需要 AEDT 图形模式；本次已回退到非图形求解，L/M/k 仍有效"]})
        try:
            m.save_project()
        except Exception:
            pass
        # gRPC 的 field calculator 在 2025 R2 会报 CalcStack；释放桌面后用 IronPython 扫 Bmax
        _bmax_design = m.design_name
        _bmax_proj = getattr(m, "project_file", None) or (proj + ".aedt")
        try:
            m.release_desktop(close_projects=True)
        except Exception:
            pass
        m = None
        bmax = _bmax_ironpython(_bmax_proj, _bmax_design, fer_objs, FREQ)

        side_cn = {"tx": "TX 单侧", "rx": "RX 单侧", "both": "TX+RX"}[SIDE]
        params = {"OD": OD, "ID": ID, "N": N, "gap": GAP, "tf": TF, "ta": TA,
                  "Dfer": DFER, "DferL": DFERL, "Dalu": DALU, "DaluL": DALUL, "timD": TIMD, "timL": TIMDL,
                  "ferShape": FER_SHAPE, "ferMode": FER_MODE, "ferOn": FER_ON, "ferR": FER_R,
                  "ins": INS, "tim": TIM,
                  "ferMu": FER_MU, "aluSig": ALU_SIG, "shape": shape, "side": SIDE,
                  "wireD": round(TX["wire_d"], 2), "coilH3D": round(TX["coil_h3"], 2), "RB": RB,
                  "lead_mm": round(max(0.0, RB - TX["r_out"]), 1), "rxSplit": RX_SPLIT}
        if RX_SPLIT:
            params["rx"] = {
                "OD": RX["od"], "ID": round(RX["id"], 1), "N": RX["n"], "tf": RX["tf"], "ta": RX["ta"],
                "Dfer": RX["dfer"], "DferL": RX["dferl"], "Dalu": RX["dalu"], "DaluL": RX["dalul"],
                "timD": RX["timd"], "timL": RX["timdl"], "ferShape": RX["fer_shape"],
                "ferMu": RX["fer_mu"], "aluSig": RX.get("alu_sig", ALU_SIG),
                "coilH": RX["coil_h"], "wireD": round(RX["wire_d"], 2),
                "coilH3D": round(RX["coil_h3"], 2), "lead_mm": round(max(0.0, RB - RX["r_out"]), 1)}
        if RX_SPLIT:
            _note = ("3D 圆形平面螺旋模型：%s，TX/RX 分侧独立几何——TX %d 匝（Ø%.1f/Ø%.1f，等效铜径 %.2f mm）→ RX %d 匝（Ø%.1f/Ø%.1f，等效铜径 %.2f mm）；"
                     "RX 磁板/铝板/叠层按 RX 参数独立建模；L 矩阵按 nH→µH 归一；外部引线按各自 N² 修正；L=TX 自感，L2=RX 自感，k=M/√(L1·L2)。"
                     % (side_cn, N, OD, ID, TX["wire_d"], RX["n"], RX["od"], RX["id"], RX["wire_d"]))
        else:
            _note = ("3D 圆形平面螺旋模型：%s，%d 匝连续圆线（等效铜径 %.2f mm），两端径向引线；L 矩阵按 nH→µH 归一；外部引线按 N² 修正；磁板按整块%s，拼缝见 2D。"
                     % (side_cn, N, TX["wire_d"], "方板" if FER_SHAPE == "square" else "圆柱"))
        return {
            "case": "3D Maxwell · 圆形 · %s · 平面螺旋 %s 匝绕组 · %.0f kHz" % (
                side_cn, ("%d/%d" % (N, RX["n"])) if RX_SPLIT else str(N), FREQ / 1000.0),
            "side": SIDE,
            "audit": audit,
            "model_objects": model_objects,
            "solve_quality": quality,
            "bmax": bmax,
            "desktop": desktop,
            "params": params,
            "L_raw": round(Lraw, 2) if Lraw else None,
            "L2_raw": round(L2, 2) if (RX_SPLIT and L2) else None,
            "M_raw": round(Mraw, 2) if Mraw else None,
            "k_raw": round(kraw, 4) if kraw else None,
            "lead_L": round(lead_L, 4),
            "lead_corr": round(lead_corr, 2),
            "lead_corr_rx": round(rx_lead_corr, 2) if RX_SPLIT else None,
            "L": round(Lc, 2) if Lc else None,
            "L2": round(Lc_rx, 2) if (RX_SPLIT and Lc_rx) else None,
            "M": round(Mraw, 2) if Mraw else None,
            "k": round(kc, 4) if kc else None,
            "alu_loss": round(alu_loss, 2) if alu_loss is not None else None,
            "seconds": round(time.time() - t0, 1),
            "note": _note,
        }
    finally:
        try:
            m.release_desktop(close_projects=False)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 方形 / 矩形 3D 模型：单个等效 N 匝矩形实体绕组 + 矩形叠层
# ---------------------------------------------------------------------------
def build_and_solve_rect_3d(q):
    t0 = time.time()
    shape = str(q.get("shape", "rect")).lower()
    BP = str(q.get("ddType") or "").lower() == "bp"
    if shape not in ("sq", "rect", "dd"):
        raise ValueError("rect 3D 只接受 shape='sq'/'rect'（或 dd+bp）")
    if shape == "dd" and not BP:
        raise ValueError("rect 3D 的 dd 仅支持 bp")
    FER_SHAPE = str(q.get("ferShape", "square")).lower()
    FER_MODE = str(q.get("ferMode", "tiled")).lower()
    FER_R = float(q.get("ferR") or 0.0)

    SIDE = str(q.get("side", "both") or "both").lower()
    if SIDE == "compare":
        SIDE = "both"
    if SIDE not in ("tx", "rx", "both"):
        SIDE = "both"
    PAIR = SIDE == "both"
    if BP:
        SIDE = "tx"          # BP 3D 先按 TX 单侧实现
        PAIR = False

    LOUT = float(q.get("geomLout") or q.get("rectLout") or q.get("OD") or 300)
    WOUT = float(q.get("geomWout") or q.get("rectWout") or q.get("OD") or LOUT)
    if shape == "dd":
        LOUT = float(q.get("ddL") or LOUT)
        WOUT = float(q.get("ddW") or WOUT)
        if LOUT < WOUT:
            LOUT, WOUT = WOUT, LOUT
    LIN = float(q.get("geomLin") or q.get("rectLin") or LOUT * 0.60)
    WIN = float(q.get("geomWin") or q.get("rectWin") or WOUT * 0.60)
    if shape == "sq":
        WOUT = LOUT
        WIN = LIN
    if LOUT < WOUT:
        LOUT, WOUT = WOUT, LOUT
    LIN = min(LIN, LOUT - 4.0)
    WIN = min(WIN, WOUT - 4.0)
    if LIN < 2.0 or WIN < 2.0:
        raise ValueError("矩形内边长必须大于 2 mm")

    N = int(round(float(q.get("N", 12))))
    GAP = float(q.get("gap", 30))
    FREQ = float(q.get("freq", 85000))
    TF = float(q.get("tf", 3))
    TA = float(q.get("ta", 3))
    DFER = float(q.get("Dfer") or WOUT + 30)
    DFERL = float(q.get("DferL") or LOUT + 30)
    DALU = float(q.get("Dalu") or DFER * 0.97)
    DALUL = float(q.get("DaluL") or DFERL * 0.97)
    TIMD = max(2.0, float(q.get("timD") or DALU))
    TIMDL = max(2.0, float(q.get("timL") or TIMD))
    if FER_SHAPE == "round":
        DFERL, DALUL = DFER, DALU
        TIMDL = TIMD
    INS = float(q.get("ins") or 0.25)
    TIM = float(q.get("tim") or 0.5)
    FER_ON = str(q.get("ferOn", "1")).lower() not in ("0", "false", "no")
    ALU_ON = str(q.get("aluOn", "1")).lower() not in ("0", "false", "no")
    TIM_ON = str(q.get("timOn", "1")).lower() not in ("0", "false", "no")
    INS_ON = str(q.get("insOn", "1")).lower() not in ("0", "false", "no")
    REGION_ACC = str(q.get("regionMode") or "fast").lower() in ("accurate", "precision", "precise")
    FER_MU = float(q.get("ferMu", 3300))
    ALU_SIG = float(q.get("aluSig", 3.55e7))
    COIL_H = float(q.get("coilH", 4))
    LEAD_R = float(q.get("lead_mm") or 0.0)

    WIRE_D = max(0.8, min(20.0, float(q.get("copperEqD") or q.get("bundleOD") or 4.0)))
    A_OUT = max(WIRE_D, (LOUT - WIRE_D) / 2.0)
    B_OUT = max(WIRE_D, (WOUT - WIRE_D) / 2.0)
    A_IN = max(WIRE_D * 1.1, (LIN + WIRE_D) / 2.0)
    B_IN = max(WIRE_D * 1.1, (WIN + WIRE_D) / 2.0)
    pitch = min((A_OUT - A_IN) / max(N, 1), (B_OUT - B_IN) / max(N, 1))
    if pitch < WIRE_D * 1.02:
        WIRE_D = max(0.8, pitch * 0.94)
        A_OUT = max(WIRE_D, (LOUT - WIRE_D) / 2.0)
        B_OUT = max(WIRE_D, (WOUT - WIRE_D) / 2.0)
        A_IN = min(max(WIRE_D * 1.1, (LIN + WIRE_D) / 2.0), A_OUT - WIRE_D * 1.1)
        B_IN = min(max(WIRE_D * 1.1, (WIN + WIRE_D) / 2.0), B_OUT - WIRE_D * 1.1)
    if A_IN >= A_OUT - WIRE_D or B_IN >= B_OUT - WIRE_D:
        raise ValueError("矩形绕组窗口/边宽过小，无法建立螺旋绕组")
    COIL_H3 = max(COIL_H, WIRE_D + 0.2)
    rb = max(max(LOUT, WOUT) / 2.0 + 10.0,
             (DFERL / 2.0) if FER_ON else 0.0,
             (DALUL / 2.0) if ALU_ON else 0.0,
             (TIMDL / 2.0) if TIM_ON else 0.0,
             WOUT / 2.0 + LEAD_R, WIRE_D * 2.0)
    z_rx = (GAP + COIL_H3) if PAIR else 0.0

    # BP 双极：等节距嵌套双矩形螺旋（反向电流）。节距由成品束径 + 匝间绝缘决定，
    # 中心窗由 2×NT 匝自然得到，不再用固定比例强行拉成方窗（否则长短边节距不同）。
    NT = max(1, int(round(N / 2.0)))
    BP_TURN = float(q.get("turnIns") or 0.2)
    BP_PITCH = max(WIRE_D * 1.02, float(q.get("bundleOD") or WIRE_D) + BP_TURN)
    NT = max(1, min(NT, int(((WOUT - 2.0 * WIRE_D - 2.0) / (2.0 * BP_PITCH) + 1.0) / 2.0)))
    AO_OUT = LOUT / 2.0 - WIRE_D / 2.0
    BO_OUT = WOUT / 2.0 - WIRE_D / 2.0
    AO_IN = AO_OUT - (NT - 1) * BP_PITCH
    BO_IN = BO_OUT - (NT - 1) * BP_PITCH
    AI_OUT = AO_IN - BP_PITCH
    BI_OUT = BO_IN - BP_PITCH
    AI_IN = AI_OUT - (NT - 1) * BP_PITCH
    BI_IN = BI_OUT - (NT - 1) * BP_PITCH
    BP_HOLE_L = 2.0 * (AI_IN - WIRE_D / 2.0)
    BP_HOLE_W = 2.0 * (BI_IN - WIRE_D / 2.0)
    if BP_HOLE_L < 2.0 or BP_HOLE_W < 2.0:
        raise ValueError("BP 匝数/线径放不下：请减少匝数或减小束径")

    tag = time.strftime("%H%M%S")
    proj = os.path.join(OUT, "ui3d_rect_%s" % tag)
    export_images = str(q.get("exportImages", "1")).lower() not in ("0", "false", "no")

    def make(new, gui=True):
        return Maxwell3d(version="2025.2", non_graphical=not (export_images and gui), new_desktop=new,
                         solution_type="EddyCurrent", project=proj, design="ui3d_rect")

    try:
        m = make(export_images)
        desktop = "new-gui" if export_images else "reused"
    except Exception:
        try:
            m = make(True)
            desktop = "new"
        except Exception:
            export_images = False
            m = make(True, gui=False)
            desktop = "new-nogui"
    mdl = m.modeler
    mdl.model_units = "mm"

    try:
        fer_label = "".join(ch if ch.isalnum() else "_" for ch in str(q.get("ferName") or "").strip()).strip("_")
        fer_name = ("fer_" + fer_label + "_mu%d" % int(FER_MU)) if fer_label else ("fer_mu%d" % int(FER_MU))
        if not m.materials.exists_material(fer_name):
            fm = m.materials.add_material(fer_name)
            fm.permeability = FER_MU
            fm.conductivity = 1.0
        alu_name = "alu_%d" % round(ALU_SIG / 1e5)
        if not m.materials.exists_material(alu_name):
            am = m.materials.add_material(alu_name)
            am.conductivity = ALU_SIG
            am.permeability = 1.00000037
        # 绝缘层/TIM 用独立材质（不挂 vacuum，避免被渲染成绿色误认为磁板）
        pi_name = "WPT_PI"
        if not m.materials.exists_material(pi_name):
            pm = m.materials.add_material(pi_name)
            try:
                pm.permittivity = 3.4
                pm.conductivity = 0.0
            except Exception:
                pass
        tim_name = "WPT_TIM"
        if not m.materials.exists_material(tim_name):
            tm = m.materials.add_material(tim_name)
            try:
                tm.permittivity = 4.0
                tm.conductivity = 0.0
            except Exception:
                pass

        def box(name, x0, x1, y0, y1, z0, z1, material):
            return mdl.create_box(origin=[x0, y0, z0],
                                  sizes=[x1 - x0, y1 - y0, z1 - z0],
                                  name=name, material=material)

        def plate(prefix, z0, z1, mat, xlen, ylen):
            return box(prefix, -xlen / 2.0, xlen / 2.0, -ylen / 2.0, ylen / 2.0,
                       z0, z1, mat)

        def cyl(name, r, z0, z1, material):
            return mdl.create_cylinder(orientation="Z", origin=[0, 0, z0],
                                        radius=r, height=z1 - z0, name=name,
                                        material=material)

        round_mag = FER_SHAPE == "round"
        alu_tx = alu_rx = None
        fer_names_tx, fer_names_rx = [], []
        # 拼块磁板时，0.25 mm PI 薄膜横跨 0.1 mm 拼缝会生成薄片网格；PI 在 85 kHz
        # 涡流场中可按空气等效（εr 影响可忽略），层厚仍保留为空气间隙，不建实体。
        tile_on_3d = (float(q.get("tile") or 0) > 0.5 and float(q.get("gapTile") or 0) > 0.01)
        skip_pi_3d = (FER_MODE == "tiled" and tile_on_3d and FER_ON and not round_mag and INS_ON)
        # TX 叠层；RX 沿 z 镜像（按安装开关逐层构建，z 链只在层存在时推进）
        if SIDE in ("tx", "both"):
            z = 0.0
            if INS_ON:
                if not skip_pi_3d:
                    if round_mag:
                        cyl("pi_tx", DFER / 2, z - INS, z, pi_name)
                    else:
                        _rounded_plate(mdl, "pi_tx", DFERL, DFER, z - INS, INS, pi_name, FER_R)
                z -= INS
            if FER_ON:
                if round_mag:
                    cyl("fer_tx", DFER / 2, z - TF, z, fer_name)
                elif (FER_MODE == "tiled" and FER_R <= 0.01
                      and float(q.get("tile") or 0) > 0.5 and float(q.get("gapTile") or 0) > 0.01):
                    fer_names_tx = [o.name for o in _tile_boxes(
                        mdl, "fer_tx", DFERL, DFER, z - TF, TF,
                        q.get("tile"), q.get("gapTile"), fer_name)]
                else:
                    _fer_tx = _rounded_plate(mdl, "fer_tx", DFERL, DFER, z - TF, TF, fer_name, FER_R)
                    _tile_cut(mdl, _fer_tx, DFERL, DFER, z - TF, TF, q.get("tile"), q.get("gapTile"))
                z -= TF
            if TIM_ON:
                if round_mag:
                    cyl("tim_tx", TIMD / 2, z - TIM, z, tim_name)
                else:
                    _rounded_plate(mdl, "tim_tx", TIMDL, TIMD, z - TIM, TIM, tim_name, FER_R)
                z -= TIM
            if ALU_ON:
                if round_mag:
                    alu_tx = cyl("alu_tx", DALU / 2, z - TA, z, alu_name)
                else:
                    alu_tx = _rounded_plate(mdl, "alu_tx", DALUL, DALU, z - TA, TA, alu_name, FER_R)
                z -= TA
        if SIDE in ("rx", "both"):
            zpi = (z_rx + COIL_H3 + 0.05) if PAIR else (COIL_H3 + 0.05)
            z = zpi
            if INS_ON:
                if not skip_pi_3d:
                    if round_mag:
                        cyl("pi_rx", DFER / 2, z, z + INS, pi_name)
                    else:
                        _rounded_plate(mdl, "pi_rx", DFERL, DFER, z, INS, pi_name, FER_R)
                z += INS
            if FER_ON:
                if round_mag:
                    cyl("fer_rx", DFER / 2, z, z + TF, fer_name)
                elif (FER_MODE == "tiled" and FER_R <= 0.01
                      and float(q.get("tile") or 0) > 0.5 and float(q.get("gapTile") or 0) > 0.01):
                    fer_names_rx = [o.name for o in _tile_boxes(
                        mdl, "fer_rx", DFERL, DFER, z, TF,
                        q.get("tile"), q.get("gapTile"), fer_name)]
                else:
                    _fer_rx = _rounded_plate(mdl, "fer_rx", DFERL, DFER, z, TF, fer_name, FER_R)
                    _tile_cut(mdl, _fer_rx, DFERL, DFER, z, TF, q.get("tile"), q.get("gapTile"))
                z += TF
            if TIM_ON:
                if round_mag:
                    cyl("tim_rx", TIMD / 2, z, z + TIM, tim_name)
                else:
                    _rounded_plate(mdl, "tim_rx", TIMDL, TIMD, z, TIM, tim_name, FER_R)
                z += TIM
            if ALU_ON:
                if round_mag:
                    alu_rx = cyl("alu_rx", DALU / 2, z, z + TA, alu_name)
                else:
                    alu_rx = _rounded_plate(mdl, "alu_rx", DALUL, DALU, z, TA, alu_name, FER_R)
                z += TA

        # 视觉区分：绝缘层淡蓝、TIM 淡黄（材质已独立，再用颜色强化，不影响求解）
        for _nm, _rgb in (("pi_tx", (120, 175, 235)), ("pi_rx", (120, 175, 235)),
                          ("tim_tx", (250, 205, 120)), ("tim_rx", (250, 205, 120))):
            try:
                if _nm in mdl.object_names:
                    mdl[_nm].color = _rgb
            except Exception:
                pass

        def make_coil(tagc, z, up=True, ao=None, bo=None, ai=None, bi=None, turns=None, sgn=-1, lx=None):
            """连续矩形平面螺旋（外→内），圆截面铜线 + 两端径向引线。
            sgn=-1 引线朝 -Y，sgn=+1 朝 +Y；lx 控制 +Y 引线的左右偏移。"""
            turns = max(1, int(turns if turns is not None else N))
            ao = A_OUT if ao is None else ao
            bo = B_OUT if bo is None else bo
            ai = A_IN if ai is None else ai
            bi = B_IN if bi is None else bi
            LX = 2.2 * WIRE_D if lx is None else float(lx)
            steps = max(180, int(turns * 56))
            a0 = (math.pi / 2.0 if sgn > 0 else -math.pi / 2.0)
            pts = []
            for i in range(steps + 1):
                t = i / float(steps)
                ang = a0 + 2.0 * math.pi * turns * t
                a = ao - (ao - ai) * t
                b = bo - (bo - bi) * t
                co, si = math.cos(ang), math.sin(ang)
                x = math.copysign(abs(co) ** 0.38, co) * a
                y = math.copysign(abs(si) ** 0.38, si) * b
                pts.append([x, y, z])
            arc = mdl.create_polyline(pts, xsection_type="Circle",
                                      xsection_width="%gmm" % WIRE_D,
                                      xsection_num_seg=8, name=tagc + "_spiral",
                                      material="copper")
            z_ret = z + (1.0 if up else -1.0) * (COIL_H3 / 2.0 + WIRE_D * 0.75)
            if sgn < 0:
                l1 = mdl.create_box(origin=[-WIRE_D / 2.0, -rb, z - COIL_H3 / 2.0],
                                    sizes=[WIRE_D, rb - bo + WIRE_D, COIL_H3],
                                    name=tagc + "_lead_out", material="copper")
                via = mdl.create_box(origin=[-WIRE_D / 2.0, -bi - WIRE_D / 2.0, min(z, z_ret)],
                                     sizes=[WIRE_D, WIRE_D, abs(z_ret - z)],
                                     name=tagc + "_via_in", material="copper")
                ret = mdl.create_box(origin=[-WIRE_D / 2.0, -rb, z_ret - WIRE_D / 2.0],
                                     sizes=[WIRE_D, rb - bi + WIRE_D, WIRE_D],
                                     name=tagc + "_return_in", material="copper")
                parts = [arc, l1, via, ret]
            else:
                # 两端抬高到 z_up，左右分开（x=±LX）跨过外圈后出到 +Y 边界
                z_up = z + COIL_H3 / 2.0 + WIRE_D * 1.1
                vo1 = mdl.create_box(origin=[-WIRE_D / 2.0, bo - WIRE_D / 2.0, z],
                                     sizes=[WIRE_D, WIRE_D, z_up - z],
                                     name=tagc + "_via_o", material="copper")
                t1 = mdl.create_box(origin=[-WIRE_D / 2.0, bo - WIRE_D / 2.0, z_up - WIRE_D / 2.0],
                                    sizes=[LX + WIRE_D / 2.0, WIRE_D, WIRE_D],
                                    name=tagc + "_trans_o", material="copper")
                l1 = mdl.create_box(origin=[LX - WIRE_D / 2.0, bo - WIRE_D, z_up - WIRE_D / 2.0],
                                    sizes=[WIRE_D, rb - bo + WIRE_D, WIRE_D],
                                    name=tagc + "_lead_out", material="copper")
                vo2 = mdl.create_box(origin=[-WIRE_D / 2.0, bi - WIRE_D / 2.0, z],
                                     sizes=[WIRE_D, WIRE_D, z_up - z],
                                     name=tagc + "_via_i", material="copper")
                t2 = mdl.create_box(origin=[-LX, bi - WIRE_D / 2.0, z_up - WIRE_D / 2.0],
                                    sizes=[LX + WIRE_D / 2.0, WIRE_D, WIRE_D],
                                    name=tagc + "_trans_i", material="copper")
                ret = mdl.create_box(origin=[-LX - WIRE_D / 2.0, bi - WIRE_D, z_up - WIRE_D / 2.0],
                                     sizes=[WIRE_D, rb - bi + WIRE_D, WIRE_D],
                                     name=tagc + "_return_in", material="copper")
                parts = [arc, vo1, t1, l1, vo2, t2, ret]
            u = mdl.unite([p.name for p in parts])
            nm = u[0] if isinstance(u, (list, tuple)) else u
            obj = mdl.objects[nm] if isinstance(nm, str) else nm
            faces = []
            for f in obj.faces:
                try:
                    cc = f.center
                    if sgn < 0:
                        if abs(cc[1] + rb) < 0.6 and abs(cc[0]) < WIRE_D:
                            faces.append((f.id, cc, f.normal, "term"))
                    else:
                        if abs(cc[1] - rb) < 0.6 and min(abs(cc[0] - LX), abs(cc[0] + LX)) < 0.6:
                            faces.append((f.id, cc, f.normal, "term"))
                except Exception:
                    pass
            faces.sort(key=lambda t: t[1][2])
            if len(faces) != 2:
                raise RuntimeError("%s 矩形端子面识别失败：%d" % (tagc, len(faces)))
            return obj, [(f[0], f[1], f[2]) for f in faces]

        o1 = o2 = None
        f1 = f2 = []
        built = []   # (tag, faces, current)
        if SIDE in ("tx", "both"):
            if BP:
                o1, f1 = make_coil("txo", COIL_H3 / 2.0, True, AO_OUT, BO_OUT, AO_IN, BO_IN, NT, -1)
                _ob, f1b = make_coil("txi", COIL_H3 / 2.0, True, AI_OUT, BI_OUT, AI_IN, BI_IN, NT, +1)
                built.append(("txo", f1, 1)); built.append(("txi", f1b, -1))
            else:
                o1, f1 = make_coil("tx", COIL_H3 / 2.0, True)
                built.append(("tx", f1, 1))
        if SIDE in ("rx", "both"):
            zcoil_rx = (z_rx + COIL_H3 / 2.0) if PAIR else (COIL_H3 / 2.0)
            if BP:
                o2, f2 = make_coil("rxo", zcoil_rx, False, AO_OUT, BO_OUT, AO_IN, BO_IN, NT, -1)
                _ob2, f2b = make_coil("rxi", zcoil_rx, False, AI_OUT, BI_OUT, AI_IN, BI_IN, NT, +1)
                built.append(("rxo", f2, 1)); built.append(("rxi", f2b, -1))
            else:
                o2, f2 = make_coil("rx", zcoil_rx, False)
                built.append(("rx", f2, 1))
        for tagc, faces, cur in built:
            for j, (fid, cc, nn) in enumerate(faces):
                m.assign_coil(assignment=[fid], conductors_number=1,
                              polarity="Positive" if j == 0 else "Negative",
                              name="C_%s_%d" % (tagc, j))
            m.assign_winding(assignment=None, winding_type="Current", is_solid=False,
                             current=cur, name="W_%s" % tagc)
            m.add_winding_coils("W_%s" % tagc, ["C_%s_0" % tagc, "C_%s_1" % tagc])

        src_names = ["W_%s" % t for t, _f, _c in built]
        m.assign_matrix(MatrixACMagnetic(
            signal_sources=[SourceACMagnetic(name=n) for n in src_names],
            matrix_name="Lmatrix"))

        try:
            eddy_targets = []
            if SIDE in ("tx", "both"):
                eddy_targets.append("alu_tx")
            if SIDE in ("rx", "both"):
                eddy_targets.append("alu_rx")
            m.eddy_effects_on(assignment=eddy_targets)
        except Exception:
            pass

        # 求解域：横向 = 引线末端 + 15%；z 按实际叠层（不再固定 460 mm）
        _pad = (max(180.0, 0.90 * rb) if REGION_ACC else max(120.0, 0.80 * rb))  # z ?????????????? 180?
        _reg = rb  # ????????????????????
        _below = (INS if INS_ON else 0.0) + (TF if FER_ON else 0.0) + (TIM if TIM_ON else 0.0) + (TA if ALU_ON else 0.0)
        z_bot = -_below - _pad
        z_top = ((z_rx + COIL_H) if PAIR else COIL_H) + _below + _pad
        region = box("Region", -_reg, _reg, -_reg, _reg, z_bot, z_top, "vacuum")
        m.assign_radiation([region])
        try:
            m.modeler[region.name].visibility = False
        except Exception:
            pass
        _fit_model_view(m)

        setup = m.create_setup("Setup1")
        setup.props["Frequency"] = "%gHz" % FREQ
        setup.props["MaximumPasses"] = 4
        setup.props["PercentError"] = 8
        setup.update()
        ok = m.analyze_setup("Setup1", cores=8, blocking=True)
        quality = _solve_quality(m)
        if not ok:
            try:
                msgs = list(m.odesktop.GetMessages(m.project_name, m.design_name, 2))
                note = " | ".join(msgs[-3:])
            except Exception:
                note = "3D 矩形求解未收敛"
            raise RuntimeError(note[:500])

        sweep = "Setup1 : LastAdaptive"
        if BP:
            pfx = "tx" if SIDE == "tx" else "rx"
            e1 = "Lmatrix.L(W_%so,W_%so)" % (pfx, pfx)
            e2 = "Lmatrix.L(W_%si,W_%si)" % (pfx, pfx)
            e3 = "Lmatrix.L(W_%so,W_%si)" % (pfx, pfx)
            d = m.post.get_solution_data(expressions=[e1, e2, e3],
                                         report_category="L", setup_sweep_name=sweep)
            L1 = _matrix_uh(d, e1)
            L2 = _matrix_uh(d, e2)
            MM = _matrix_uh(d, e3)
            Lraw = (L1 + L2 - 2.0 * abs(MM)) if (L1 and L2 and MM is not None) else (L1 or L2)
            Mraw = abs(MM) if MM is not None else None
            kraw = (Mraw / math.sqrt(L1 * L2)) if (L1 and L2 and Mraw) else None
            Lc = Lraw
            kc = kraw
            lead_L = 0.0
        else:
            exprs = []
            if SIDE in ("tx", "both"):
                exprs.append("Lmatrix.L(W_tx,W_tx)")
            if SIDE in ("rx", "both"):
                exprs.append("Lmatrix.L(W_rx,W_rx)")
            if PAIR:
                exprs.append("Lmatrix.L(W_tx,W_rx)")
            d = m.post.get_solution_data(
                expressions=exprs,
                report_category="L", setup_sweep_name=sweep)
            L1 = _matrix_uh(d, "Lmatrix.L(W_tx,W_tx)") if SIDE in ("tx", "both") else None
            L2 = _matrix_uh(d, "Lmatrix.L(W_rx,W_rx)") if SIDE in ("rx", "both") else None
            MM = _matrix_uh(d, "Lmatrix.L(W_tx,W_rx)") if PAIR else None
            if PAIR:
                Lraw = (L1 + L2) / 2.0 if L1 and L2 else (L1 or L2)
            else:
                Lraw = L1 if SIDE == "tx" else L2
            Mraw = abs(MM) if (PAIR and MM) else None
            kraw = (Mraw / Lraw) if (Mraw and Lraw) else None

            # 外部引线：两条平行圆线，按 N² 近似扣减
            lead_len = max(0.0, rb - B_OUT) * 1e-3
            req = math.sqrt(3.0 * max(WIRE_D, 0.8) * COIL_H3 / math.pi)
            lead_L = 0.4 * (math.log(max(WIRE_D, 1.0) / req) + 0.25) * lead_len
            Lc = (Lraw - N * N * lead_L) if Lraw else None
            kc = (Mraw / Lc) if (Mraw and Lc) else None

        alu_loss = None
        if ALU_ON and (alu_tx is not None or alu_rx is not None):
            try:
                ctx_alu = "alu_tx" if SIDE in ("tx", "both") else "alu_rx"
                ld = m.post.get_solution_data(expressions=["SolidLoss"], report_category="Loss",
                                              context=ctx_alu, setup_sweep_name=sweep)
                if ld and ld.expressions:
                    alu_loss = _num(ld.get_expression_data(ld.expressions[0]))
            except Exception:
                pass

        case_id = "3d_rect_%s" % tag
        active = []
        if o1 is not None:
            active.append(o1.name)
        if o2 is not None:
            active.append(o2.name)
        fer_objs = []
        if SIDE in ("tx", "both"):
            if FER_ON:
                _ft = fer_names_tx or ["fer_tx"]
                active.extend(_ft); fer_objs.extend(_ft)
            if ALU_ON and alu_tx is not None:
                active.append("alu_tx")
        if SIDE in ("rx", "both"):
            if FER_ON:
                _fr = fer_names_rx or ["fer_rx"]
                active.extend(_fr); fer_objs.extend(_fr)
            if ALU_ON and alu_rx is not None:
                active.append("alu_rx")
        model_objects = _model_manifest(m)
        audit = (_export_3d_audit(m, case_id, active, fer_objs, sweep, FREQ) if export_images else
            {"case_id": case_id, "base_url": "", "artifacts": {},
             "errors": ["3D 图像导出需要 AEDT 图形模式；本次已回退到非图形求解，L/M/k 仍有效"]})
        try:
            m.save_project()
        except Exception:
            pass
        _bmax_design = m.design_name
        _bmax_proj = getattr(m, "project_file", None) or (proj + ".aedt")
        try:
            m.release_desktop(close_projects=True)
        except Exception:
            pass
        m = None
        bmax = _bmax_ironpython(_bmax_proj, _bmax_design, fer_objs, FREQ)

        shape_cn = "方形" if shape == "sq" else "矩形"
        side_cn = {"tx": "TX 单侧", "rx": "RX 单侧", "both": "TX+RX"}[SIDE]
        case_txt = ("3D Maxwell · BP 双极 · 外/内反向 %d 匝/圈 · %.0f kHz" % (NT, FREQ / 1000.0)) if BP else (
            "3D Maxwell · %s · %s · 平面螺旋 %d 匝矩形绕组 · %.0f kHz" % (shape_cn, side_cn, N, FREQ / 1000.0))
        return {
            "case": case_txt,
            "side": SIDE,
            "audit": audit,
            "model_objects": model_objects,
            "solve_quality": quality,
            "bmax": bmax,
            "desktop": desktop,
            "params": {"shape": shape, "geomLout": LOUT, "geomWout": WOUT,
                       "geomLin": LIN, "geomWin": WIN, "N": N, "gap": GAP,
                       "tf": TF, "ta": TA, "Dfer": DFER, "DferL": DFERL,
                       "Dalu": DALU, "DaluL": DALUL, "timD": TIMD, "timL": TIMDL, "ferShape": FER_SHAPE, "ferMode": FER_MODE, "ferR": FER_R,
                       "ins": INS, "tim": TIM,
                       "ferMu": FER_MU, "aluSig": ALU_SIG, "coilH": COIL_H,
                       "RB": rb, "wireD": round(WIRE_D, 2), "side": SIDE,
                       "bp": BP, "turnsPerCoil": NT if BP else None,
                       "bpPitch": round(BP_PITCH, 3) if BP else None,
                       "bpCenterL": round(BP_HOLE_L, 2) if BP else None,
                       "bpCenterW": round(BP_HOLE_W, 2) if BP else None,
                       "bundleOD": round(float(q.get("bundleOD") or 0), 3) if BP else None,
                       "ferTiles3D": len(fer_names_tx) + len(fer_names_rx),
                       "L1": round(L1, 2) if (BP and L1) else None,
                       "L2": round(L2, 2) if (BP and L2) else None},
            "L_raw": round(Lraw, 2) if Lraw else None,
            "M_raw": round(Mraw, 2) if Mraw else None,
            "k_raw": round(kraw, 4) if kraw else None,
            "lead_L": round(lead_L, 4),
            "lead_corr": round(N * N * lead_L, 2),
            "L": round(Lc, 2) if Lc else None,
            "M": round(Mraw, 2) if Mraw else None,
            "k": round(kc, 4) if kc else None,
            "alu_loss": round(alu_loss, 2) if alu_loss is not None else None,
            "seconds": round(time.time() - t0, 1),
            "note": ("3D BP 等节距模型：外/内各 %d 匝，节距 %.2f mm，中心窗 %.1f×%.1f mm；%s；L 矩阵 nH→µH。" %
                     (NT, BP_PITCH, BP_HOLE_L, BP_HOLE_W,
                      ("磁板按 %d 块独立拼块（%.2f mm 拼缝）%s" % (len(fer_names_tx) + len(fer_names_rx), float(q.get("gapTile") or 0), "；PI/TIM 按空气等效（未建实体）" if skip_pi_3d else ""))
                      if (fer_names_tx or fer_names_rx) else "磁板按整块，拼缝未建模"))
                    if BP else
                    ("3D %s平面螺旋模型：%s，%d 匝连续圆线（等效铜径 %.2f mm），两端径向引线；L 矩阵 nH→µH；外部引线按 N² 修正；%s。" %
                     (shape_cn, side_cn, N, WIRE_D,
                      ("磁板按 %d 块独立拼块（%.2f mm 拼缝）%s" % (len(fer_names_tx) + len(fer_names_rx), float(q.get("gapTile") or 0), "；PI/TIM 按空气等效（未建实体）" if skip_pi_3d else ""))
                      if (fer_names_tx or fer_names_rx) else "磁板按整块，拼缝未建模")),
        }
    finally:
        try:
            m.release_desktop(close_projects=False)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# DD 双 D 3D 模型：两个跑道形实体绕组，按同向串联接入同一 Winding
# ---------------------------------------------------------------------------
def _arc2d(cx, cy, r, a0, a1, n=8):
    return [[cx + r * math.cos(a0 + (a1 - a0) * i / n),
             cy + r * math.sin(a0 + (a1 - a0) * i / n)] for i in range(n + 1)]


def _dedupe(pts, tol=1e-4):
    out = []
    for p in pts:
        if not out or abs(p[0] - out[-1][0]) > tol or abs(p[1] - out[-1][1]) > tol:
            out.append(p)
    return out


def _rrect_loop(cx, cy, w, d, r, gy, side):
    """跑道形中心线：从外侧缺口上端绕长边到缺口下端。"""
    xL, xR = cx - w / 2.0, cx + w / 2.0
    yB, yT = cy - d / 2.0, cy + d / 2.0
    r = max(2.0, min(r, w / 2.0 - 2.0, d / 2.0 - 2.0))
    gy = max(1.0, min(gy, d / 2.0 - r - 1.0))
    p = []
    if side == "L":
        p += [[xL, cy + gy], [xL, yT - r]]
        p += _arc2d(xL + r, yT - r, r, math.pi, math.pi / 2)
        p += [[xR - r, yT]]
        p += _arc2d(xR - r, yT - r, r, math.pi / 2, 0)
        p += [[xR, yB + r]]
        p += _arc2d(xR - r, yB + r, r, 0, -math.pi / 2)
        p += [[xL + r, yB]]
        p += _arc2d(xL + r, yB + r, r, -math.pi / 2, -math.pi)
        p += [[xL, cy - gy]]
    else:
        p += [[xR, cy + gy], [xR, yT - r]]
        p += _arc2d(xR - r, yT - r, r, 0, math.pi / 2)
        p += [[xL + r, yT]]
        p += _arc2d(xL + r, yT - r, r, math.pi / 2, math.pi)
        p += [[xL, yB + r]]
        p += _arc2d(xL + r, yB + r, r, math.pi, 3 * math.pi / 2)
        p += [[xR - r, yB]]
        p += _arc2d(xR - r, yB + r, r, 3 * math.pi / 2, 2 * math.pi)
        p += [[xR, cy - gy]]
    return _dedupe(p)


def build_and_solve_dd_3d(q):
    t0 = time.time()
    dd_type = str(q.get("ddType", "dd")).lower()
    if dd_type != "dd":
        raise ValueError("3D DD 模型目前只支持 ddType='dd'；DDQ/BP 的 Q/内外环 3D 正在开发")
    FER_SHAPE = str(q.get("ferShape", "square")).lower()
    FER_MODE = str(q.get("ferMode", "tiled")).lower()
    FER_R = float(q.get("ferR") or 0.0)

    SIDE = str(q.get("side", "both") or "both").lower()
    if SIDE == "compare":
        SIDE = "both"
    if SIDE not in ("tx", "rx", "both"):
        SIDE = "both"
    PAIR = SIDE == "both"
    ONE_RING = str(q.get("oneRing", "0")).lower() not in ("0", "false", "no")
    # AEDT 把同一 D 环的两个 CoilTerminal 当成两组串联线圈（1 导体/端子=2 匝）；
    # 设计 N=12 为两环共 12 匝，故每环 6 匝 → 每端子 3 匝。DDQ 单瓣经实测按 1 组线圈计，
    # 不改；此处只修 DD 环，避免 DD 3D 电感被放大 4 倍。
    COND_MUL = max(0.01, float(q.get("condMul", 0.5)))

    L = float(q.get("ddL") or 400)
    W = float(q.get("ddW") or 220)
    N = int(round(float(q.get("N", 12))))
    GAP = float(q.get("gap", 30))
    FREQ = float(q.get("freq", 85000))
    TF = float(q.get("tf", 3))
    TA = float(q.get("ta", 3))
    DFER = float(q.get("Dfer") or W + 55)
    DFERL = float(q.get("DferL") or DFER + (L - W))
    DALU = float(q.get("Dalu") or DFER * 0.97)
    DALUL = float(q.get("DaluL") or DALU + (L - W))
    TIMD = max(2.0, float(q.get("timD") or DALU))
    TIMDL = max(2.0, float(q.get("timL") or TIMD))
    if FER_SHAPE == "round":
        DFERL, DALUL = DFER, DALU
        TIMDL = TIMD
    INS = float(q.get("ins") or 0.25)
    TIM = float(q.get("tim") or 0.5)
    FER_ON = str(q.get("ferOn", "1")).lower() not in ("0", "false", "no")
    ALU_ON = str(q.get("aluOn", "1")).lower() not in ("0", "false", "no")
    TIM_ON = str(q.get("timOn", "1")).lower() not in ("0", "false", "no")
    INS_ON = str(q.get("insOn", "1")).lower() not in ("0", "false", "no")
    REGION_ACC = str(q.get("regionMode") or "fast").lower() in ("accurate", "precision", "precise")
    FER_MU = float(q.get("ferMu", 3300))
    ALU_SIG = float(q.get("aluSig", 3.55e7))
    COIL_H = float(q.get("coilH", 4))
    LEAD_D = float(q.get("lead_mm") or 0.0)
    WIRE_D = max(0.8, min(20.0, float(q.get("copperEqD") or q.get("bundleOD") or 4.0)))

    gap_c = max(2.0, L * 0.03)
    wd = (L - gap_c) / 2.0                 # 单个 D 的外宽
    dd = W * 0.80                          # 单个 D 的外深
    half_l = max(1, N // 2)
    half_r = max(1, N - half_l)
    pack = min(wd * 0.42, dd * 0.42, max(6.0, max(half_l, half_r) * 5.0))
    wc = max(12.0, wd - pack)              # 中心线宽
    dc = max(12.0, dd - pack)              # 中心线深
    cx = gap_c / 2.0 + wd / 2.0
    rb = max(max(L, W) / 2.0 + 10.0,
             (DFERL / 2.0) if FER_ON else 0.0,
             (DALUL / 2.0) if ALU_ON else 0.0,
             (TIMDL / 2.0) if TIM_ON else 0.0,
             L / 2.0 + LEAD_D, WIRE_D * 2.0)
    z_rx = (GAP + COIL_H) if PAIR else 0.0

    tag = time.strftime("%H%M%S")
    proj = os.path.join(OUT, "ui3d_dd_%s" % tag)
    export_images = str(q.get("exportImages", "1")).lower() not in ("0", "false", "no")

    def make(new, gui=True):
        return Maxwell3d(version="2025.2", non_graphical=not (export_images and gui), new_desktop=new,
                         solution_type="EddyCurrent", project=proj, design="ui3d_dd")

    try:
        m = make(export_images)
        desktop = "new-gui" if export_images else "reused"
    except Exception:
        try:
            m = make(True)
            desktop = "new"
        except Exception:
            export_images = False
            m = make(True, gui=False)
            desktop = "new-nogui"
    mdl = m.modeler
    mdl.model_units = "mm"

    try:
        fer_label = "".join(ch if ch.isalnum() else "_" for ch in str(q.get("ferName") or "").strip()).strip("_")
        fer_name = ("fer_" + fer_label + "_mu%d" % int(FER_MU)) if fer_label else ("fer_mu%d" % int(FER_MU))
        if not m.materials.exists_material(fer_name):
            fm = m.materials.add_material(fer_name)
            fm.permeability = FER_MU
            fm.conductivity = 1.0
        alu_name = "alu_%d" % round(ALU_SIG / 1e5)
        if not m.materials.exists_material(alu_name):
            am = m.materials.add_material(alu_name)
            am.conductivity = ALU_SIG
            am.permeability = 1.00000037
        # 绝缘层/TIM 用独立材质（不挂 vacuum，避免被渲染成绿色误认为磁板）
        pi_name = "WPT_PI"
        if not m.materials.exists_material(pi_name):
            pm = m.materials.add_material(pi_name)
            try:
                pm.permittivity = 3.4
                pm.conductivity = 0.0
            except Exception:
                pass
        tim_name = "WPT_TIM"
        if not m.materials.exists_material(tim_name):
            tm = m.materials.add_material(tim_name)
            try:
                tm.permittivity = 4.0
                tm.conductivity = 0.0
            except Exception:
                pass

        def box(name, x0, x1, y0, y1, z0, z1, material):
            return mdl.create_box(origin=[x0, y0, z0],
                                  sizes=[x1 - x0, y1 - y0, z1 - z0],
                                  name=name, material=material)

        def plate(prefix, z0, z1, mat, xlen, ylen):
            return box(prefix, -xlen / 2.0, xlen / 2.0, -ylen / 2.0, ylen / 2.0,
                       z0, z1, mat)

        def cyl(name, r, z0, z1, material):
            return mdl.create_cylinder(orientation="Z", origin=[0, 0, z0],
                                        radius=r, height=z1 - z0, name=name,
                                        material=material)

        round_mag = FER_SHAPE == "round"
        alu_tx = alu_rx = None
        # TX 叠层（与圆形模型同一 z 基准，按安装开关逐层构建）
        if SIDE in ("tx", "both"):
            z = 0.0
            if INS_ON:
                if round_mag:
                    cyl("pi_tx", DFER / 2, z - INS, z, pi_name)
                else:
                    _rounded_plate(mdl, "pi_tx", DFERL, DFER, z - INS, INS, pi_name, FER_R)
                z -= INS
            if FER_ON:
                if round_mag:
                    cyl("fer_tx", DFER / 2, z - TF, z, fer_name)
                else:
                    _fer_tx = _rounded_plate(mdl, "fer_tx", DFERL, DFER, z - TF, TF, fer_name, FER_R)
                    _tile_cut(mdl, _fer_tx, DFERL, DFER, z - TF, TF, q.get("tile"), q.get("gapTile"))
                z -= TF
            if TIM_ON:
                if round_mag:
                    cyl("tim_tx", TIMD / 2, z - TIM, z, tim_name)
                else:
                    _rounded_plate(mdl, "tim_tx", TIMDL, TIMD, z - TIM, TIM, tim_name, FER_R)
                z -= TIM
            if ALU_ON:
                if round_mag:
                    alu_tx = cyl("alu_tx", DALU / 2, z - TA, z, alu_name)
                else:
                    alu_tx = _rounded_plate(mdl, "alu_tx", DALUL, DALU, z - TA, TA, alu_name, FER_R)
                z -= TA
        # RX 镜像
        if SIDE in ("rx", "both"):
            zpi = (z_rx + COIL_H) if PAIR else COIL_H
            z = zpi
            if INS_ON:
                if round_mag:
                    cyl("pi_rx", DFER / 2, z, z + INS, pi_name)
                else:
                    _rounded_plate(mdl, "pi_rx", DFERL, DFER, z, INS, pi_name, FER_R)
                z += INS
            if FER_ON:
                if round_mag:
                    cyl("fer_rx", DFER / 2, z, z + TF, fer_name)
                else:
                    _fer_rx = _rounded_plate(mdl, "fer_rx", DFERL, DFER, z, TF, fer_name, FER_R)
                    _tile_cut(mdl, _fer_rx, DFERL, DFER, z, TF, q.get("tile"), q.get("gapTile"))
                z += TF
            if TIM_ON:
                if round_mag:
                    cyl("tim_rx", TIMD / 2, z, z + TIM, tim_name)
                else:
                    _rounded_plate(mdl, "tim_rx", TIMDL, TIMD, z, TIM, tim_name, FER_R)
                z += TIM
            if ALU_ON:
                if round_mag:
                    alu_rx = cyl("alu_rx", DALU / 2, z, z + TA, alu_name)
                else:
                    alu_rx = _rounded_plate(mdl, "alu_rx", DALUL, DALU, z, TA, alu_name, FER_R)
                z += TA

        # 视觉区分：绝缘层淡蓝、TIM 淡黄（材质已独立，再用颜色强化，不影响求解）
        for _nm, _rgb in (("pi_tx", (120, 175, 235)), ("pi_rx", (120, 175, 235)),
                          ("tim_tx", (250, 205, 120)), ("tim_rx", (250, 205, 120))):
            try:
                if _nm in mdl.object_names:
                    mdl[_nm].color = _rgb
            except Exception:
                pass

        def make_loop(tagc, cx0, side, z):
            # 跑道形线圈本体（外侧留缺口），引线用薄铜排单独建后 unite，
            # 避免“等截面扫掠”在端子处因宽度大于间距而自相交。
            gap_loop = max(6.0, min(dc * 0.14, pack * 0.65))
            gy = gap_loop / 2.0
            r = max(3.0, min(wc, dc) * 0.30)
            pts2 = _rrect_loop(cx0, 0.0, wc, dc, r, gy, side)
            pts = [[p[0], p[1], z] for p in pts2]
            arc = mdl.create_polyline(pts, xsection_type="Rectangle",
                                      xsection_width="%gmm" % pack,
                                      xsection_height="%gmm" % COIL_H,
                                      xsection_orient="Z", name=tagc + "_arc",
                                      material="copper")
            xL = cx0 - wc / 2.0
            xR = cx0 + wc / 2.0
            term_x = -rb if side == "L" else rb
            lw = max(2.0, min(4.0, pack * 0.18))
            if side == "L":
                x0, x1 = -rb, xL + pack / 2.0
            else:
                x0, x1 = xR - pack / 2.0, rb
            b1 = mdl.create_box(origin=[x0, gy - lw / 2.0, z - COIL_H / 2.0],
                                sizes=[x1 - x0, lw, COIL_H],
                                name=tagc + "_lead1", material="copper")
            b2 = mdl.create_box(origin=[x0, -gy - lw / 2.0, z - COIL_H / 2.0],
                                sizes=[x1 - x0, lw, COIL_H],
                                name=tagc + "_lead2", material="copper")
            u = mdl.unite([arc.name, b1.name, b2.name])
            nm = u[0] if isinstance(u, (list, tuple)) else u
            obj = mdl.objects[nm] if isinstance(nm, str) else nm
            faces = []
            for f in obj.faces:
                try:
                    cc = f.center
                    if abs(cc[0] - term_x) < 1.0:
                        faces.append((f.id, cc, f.normal))
                except Exception:
                    pass
            faces.sort(key=lambda t: t[1][1])
            if len(faces) != 2:
                raise RuntimeError("%s 端子面识别失败：%d" % (tagc, len(faces)))
            return obj, faces

        by_pad = {"tx": [], "rx": []}
        coil_objs = []
        pad_z = []
        if SIDE in ("tx", "both"):
            pad_z.append(("tx", COIL_H / 2.0))
        if SIDE in ("rx", "both"):
            pad_z.append(("rx", ((z_rx if PAIR else 0.0) + COIL_H / 2.0)))
        for pad, z in pad_z:
            d_rings = (("L", -cx, half_l),) if ONE_RING else (("L", -cx, half_l), ("R", cx, half_r))
            for side, cx0, turns in d_rings:
                tagc = "%s_%s" % (pad, side)
                obj, faces = make_loop(tagc, cx0, side, z)
                coil_objs.append(obj.name)
                # 左环路径顺时针；右环路径逆时针。
                # 让两环都保持顺时针：左环上端 Positive，右环上端 Negative。
                pol = ["Negative", "Positive"] if side == "L" else ["Positive", "Negative"]
                for j, (fid, cc, nn) in enumerate(faces):
                    cname = "C_%s_%s_%d" % (pad, side, j)
                    m.assign_coil(assignment=[fid], conductors_number=max(1, int(round(turns * COND_MUL))),
                                  polarity=pol[j], name=cname)
                    by_pad[pad].append(cname)
            m.assign_winding(assignment=None, winding_type="Current", is_solid=False,
                             current=1, name="W_%s" % pad)
            m.add_winding_coils("W_%s" % pad, by_pad[pad])

        src_names = []
        if SIDE in ("tx", "both"):
            src_names.append("W_tx")
        if SIDE in ("rx", "both"):
            src_names.append("W_rx")
        m.assign_matrix(MatrixACMagnetic(
            signal_sources=[SourceACMagnetic(name=n) for n in src_names],
            matrix_name="Lmatrix"))

        try:
            eddy_targets = []
            if SIDE in ("tx", "both"):
                eddy_targets.append("alu_tx")
            if SIDE in ("rx", "both"):
                eddy_targets.append("alu_rx")
            m.eddy_effects_on(assignment=eddy_targets)
        except Exception:
            pass

        # 求解域：横向 = 引线末端 + 15%；z 按实际叠层（不再固定 460 mm）
        _pad = (max(180.0, 0.90 * rb) if REGION_ACC else max(120.0, 0.80 * rb))  # z ?????????????? 180?
        _reg = rb  # ????????????????????
        _below = (INS if INS_ON else 0.0) + (TF if FER_ON else 0.0) + (TIM if TIM_ON else 0.0) + (TA if ALU_ON else 0.0)
        z_bot = -_below - _pad
        z_top = ((z_rx + COIL_H) if PAIR else COIL_H) + _below + _pad
        region = box("Region", -_reg, _reg, -_reg, _reg, z_bot, z_top, "vacuum")
        m.assign_radiation([region])
        try:
            m.modeler[region.name].visibility = False
        except Exception:
            pass
        _fit_model_view(m)

        setup = m.create_setup("Setup1")
        setup.props["Frequency"] = "%gHz" % FREQ
        setup.props["MaximumPasses"] = 4
        setup.props["PercentError"] = 8
        setup.update()
        ok = m.analyze_setup("Setup1", cores=8, blocking=True)
        quality = _solve_quality(m)
        if not ok:
            try:
                msgs = list(m.odesktop.GetMessages(m.project_name, m.design_name, 2))
                note = " | ".join(msgs[-3:])
            except Exception:
                note = "3D DD 求解未收敛"
            raise RuntimeError(note[:500])

        sweep = "Setup1 : LastAdaptive"
        exprs = []
        if SIDE in ("tx", "both"):
            exprs.append("Lmatrix.L(W_tx,W_tx)")
        if SIDE in ("rx", "both"):
            exprs.append("Lmatrix.L(W_rx,W_rx)")
        if PAIR:
            exprs.append("Lmatrix.L(W_tx,W_rx)")
        d = m.post.get_solution_data(
            expressions=exprs,
            report_category="L", setup_sweep_name=sweep)
        L1 = _matrix_uh(d, "Lmatrix.L(W_tx,W_tx)") if SIDE in ("tx", "both") else None
        L2 = _matrix_uh(d, "Lmatrix.L(W_rx,W_rx)") if SIDE in ("rx", "both") else None
        MM = _matrix_uh(d, "Lmatrix.L(W_tx,W_rx)") if PAIR else None
        if PAIR:
            Lraw = (L1 + L2) / 2.0 if L1 and L2 else (L1 or L2)
        else:
            Lraw = L1 if SIDE == "tx" else L2
        Mraw = abs(MM) if (PAIR and MM) else None
        kraw = (Mraw / Lraw) if (Mraw and Lraw) else None

        # 外部引线：左/右各 2 条，按每 D halfN 匝、两 D 串联近似
        gap = max(6.0, min(dc * 0.14, pack * 0.65))
        xgap = abs(cx) + wc / 2.0
        lead_len = max(0.0, rb - xgap) * 1e-3
        req = math.sqrt(3.0 * COIL_H / math.pi)
        lead_L = 0.4 * (math.log(max(gap, 0.5) / req) + 0.25) * lead_len  # µH/turn
        lead_corr = 0.5 * N * N * lead_L
        Lc = (Lraw - lead_corr) if Lraw else None
        kc = (Mraw / Lc) if (Mraw and Lc) else None

        alu_loss = None
        if ALU_ON and (alu_tx is not None or alu_rx is not None):
            try:
                ctx_alu = "alu_tx" if SIDE in ("tx", "both") else "alu_rx"
                ld = m.post.get_solution_data(expressions=["SolidLoss"], report_category="Loss",
                                              context=ctx_alu, setup_sweep_name=sweep)
                if ld and ld.expressions:
                    alu_loss = _num(ld.get_expression_data(ld.expressions[0]))
            except Exception:
                pass

        case_id = "3d_dd_%s" % tag
        active = list(coil_objs)
        fer_objs = []
        if SIDE in ("tx", "both"):
            if FER_ON:
                active.append("fer_tx"); fer_objs.append("fer_tx")
            if ALU_ON and alu_tx is not None:
                active.append("alu_tx")
        if SIDE in ("rx", "both"):
            if FER_ON:
                active.append("fer_rx"); fer_objs.append("fer_rx")
            if ALU_ON and alu_rx is not None:
                active.append("alu_rx")
        model_objects = _model_manifest(m)
        audit = (_export_3d_audit(m, case_id, active, fer_objs, sweep, FREQ) if export_images else
            {"case_id": case_id, "base_url": "", "artifacts": {},
             "errors": ["3D 图像导出需要 AEDT 图形模式；本次已回退到非图形求解，L/M/k 仍有效"]})
        try:
            m.save_project()
        except Exception:
            pass
        # gRPC 的 field calculator 在 2025 R2 会报 CalcStack；释放桌面后用 IronPython 扫 Bmax
        _bmax_design = m.design_name
        _bmax_proj = getattr(m, "project_file", None) or (proj + ".aedt")
        try:
            m.release_desktop(close_projects=True)
        except Exception:
            pass
        m = None
        bmax = _bmax_ironpython(_bmax_proj, _bmax_design, fer_objs, FREQ)

        side_cn = {"tx": "TX 单侧", "rx": "RX 单侧", "both": "TX+RX"}[SIDE]
        return {
            "case": "3D Maxwell · DD · %s · 双 D 同向串联 · %.0f kHz" % (side_cn, FREQ / 1000.0),
            "side": SIDE,
            "audit": audit,
            "model_objects": model_objects,
            "solve_quality": quality,
            "bmax": bmax,
            "desktop": desktop,
            "params": {"shape": "dd", "ddType": dd_type, "ddL": L, "ddW": W,
                       "N": N, "halfL": half_l, "halfR": half_r, "gap": GAP,
                       "tf": TF, "ta": TA, "Dfer": DFER, "DferL": DFERL,
                       "Dalu": DALU, "DaluL": DALUL, "timD": TIMD, "timL": TIMDL, "ferShape": FER_SHAPE, "ferMode": FER_MODE, "ferR": FER_R,
                       "ins": INS, "tim": TIM,
                       "ferMu": FER_MU, "aluSig": ALU_SIG, "coilH": COIL_H,
                       "RB": rb, "pack": round(pack, 2), "loopW": round(wc, 2),
                       "loopD": round(dc, 2), "side": SIDE},
            "L_raw": round(Lraw, 2) if Lraw else None,
            "M_raw": round(Mraw, 2) if Mraw else None,
            "k_raw": round(kraw, 4) if kraw else None,
            "lead_L": round(lead_L, 4),
            "lead_corr": round(lead_corr, 2),
            "L": round(Lc, 2) if Lc else None,
            "M": round(Mraw, 2) if Mraw else None,
            "k": round(kc, 4) if kc else None,
            "alu_loss": round(alu_loss, 2) if alu_loss is not None else None,
            "seconds": round(time.time() - t0, 1),
            "note": "3D DD 双 D 按同向串联（每环 %d/%d 匝；AEDT 将同一环两端子按两组串联计，故每端子 %d 匝）；%s；L 矩阵 nH→µH；外部引线按 0.5·N² 近似修正；磁板/铝板按整块%s，拼缝未建模。" % (
                half_l, half_r, max(1, int(round(half_l * COND_MUL))), side_cn,
                "矩形" if FER_SHAPE == "square" else "圆形"),
        }
    finally:
        try:
            m.release_desktop(close_projects=False)
        except Exception:
            pass
