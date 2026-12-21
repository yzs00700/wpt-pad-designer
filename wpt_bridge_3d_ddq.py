# -*- coding: utf-8 -*-
"""DDQ 3D Maxwell 构建器（独立模块，避免改动已验证的 DD/BP 路径）.

拓扑（两层，D 在下、Q 在上）：
  * D 层：左右两个 D 跑道线圈，缺口在 +Y 上侧，两根引线从缺口两端
    平行向 +Y 引出，端子在 y=+RB 平面；
  * Q 层：前后两个 Q 跑道线圈，缺口在朝向中心的内侧；每瓣两根引线
    先进入中央开口，再沿外侧走廊向下，端子在 y=-RB 平面；
  * D/Q 各自独立 Winding，可提取 L_D、L_Q、M_DQ；
  * TX+RX 时镜像复制，D/Q 分别提取。

注意：COIL_MODE='spiral'（默认）按真实多匝螺旋建模；只有 coilMode='equiv'
才是“等效实体绕组”。引线会引入电感，返回 raw 与近似修正值，修正公式与 DD
构建器同口径。
"""
import math
import os
import time

from ansys.aedt.core import Maxwell3d
from ansys.aedt.core.modules.boundary.maxwell_boundary import (
    MatrixACMagnetic, SourceACMagnetic,
)

from wpt_bridge_3d import (
    OUT, _arc2d, _bmax_ironpython, _dedupe, _export_3d_audit,
    _fit_model_view, _matrix_uh, _model_manifest, _num, _rounded_plate,
    _solve_quality, _tile_cut,
)


def _signed_area(pts):
    s = 0.0
    for i in range(len(pts) - 1):
        x1, y1 = pts[i]
        x2, y2 = pts[i + 1]
        s += x1 * y2 - x2 * y1
    return 0.5 * s


def _rrect_loop_gap(cx, cy, w, d, r, gy, gap_side):
    """跑道形中心线，缺口在 T(+Y) 或 B(-Y) 边。

    起点为缺口左端，终点为缺口右端；T 为逆时针、B 为顺时针，
    两种走法都让缺口两侧的 ribbon 向缺口外侧延伸，避免把缺口填满。
    """
    xL, xR = cx - w / 2.0, cx + w / 2.0
    yB, yT = cy - d / 2.0, cy + d / 2.0
    r = max(2.0, min(r, w / 2.0 - 2.0, d / 2.0 - 2.0))
    gy = max(1.0, min(gy, w / 2.0 - r - 1.0))
    p = []
    if gap_side == "T":
        p += [[cx - gy, yT], [xL + r, yT]]
        p += _arc2d(xL + r, yT - r, r, math.pi / 2, math.pi)
        p += [[xL, yB + r]]
        p += _arc2d(xL + r, yB + r, r, math.pi, 3 * math.pi / 2)
        p += [[xR - r, yB]]
        p += _arc2d(xR - r, yB + r, r, 3 * math.pi / 2, 2 * math.pi)
        p += [[xR, yT - r]]
        p += _arc2d(xR - r, yT - r, r, 0, math.pi / 2)
        p += [[cx + gy, yT]]
    else:  # B（顺时针：两端都向缺口外侧延伸，避免 ribbon 把缺口填满）
        p += [[cx - gy, yB], [xL + r, yB]]
        p += _arc2d(xL + r, yB + r, r, 3 * math.pi / 2, math.pi)
        p += [[xL, yT - r]]
        p += _arc2d(xL + r, yT - r, r, math.pi, math.pi / 2)
        p += [[xR - r, yT]]
        p += _arc2d(xR - r, yT - r, r, math.pi / 2, 0)
        p += [[xR, yB + r]]
        p += _arc2d(xR - r, yB + r, r, 0, -math.pi / 2)
        p += [[cx + gy, yB]]
    return _dedupe(p)


def _geometry_coverage(q):
    """3D 几何覆盖元数据：AEDT 只建额定对中，请求的 dx/dy/tilt 不进入模型."""
    dx = float(q.get("dx") or 0.0)
    dy = float(q.get("dy") or 0.0)
    tilt = float(q.get("tilt") or 0.0)
    unv = (math.hypot(dx, dy) > 1e-6) or (tilt > 1e-6)
    return {
        "modeled": "rated_centered_only",
        "requested_dx_mm": round(dx, 3),
        "requested_dy_mm": round(dy, 3),
        "requested_tilt_deg": round(tilt, 3),
        "offset_tilt_verified": not unv,
        "note": ("AEDT 3D 只建额定对中几何；请求的偏移/倾斜未进入模型，"
                 "抗偏移/倾斜指标 NOT_VERIFIED") if unv else
                "额定对中（dx=dy=0，tilt=0）",
    }


def _spiral_pts(ao, bo, ai, bi, turns, a0, steps=None):
    """连续超椭圆螺旋中心线（外→内），与 BP/2D 预览同口径。"""
    steps = steps or max(180, int(turns * 56))
    pts = []
    for i in range(steps + 1):
        t = i / float(steps)
        ang = a0 + 2.0 * math.pi * turns * t
        a = ao - (ao - ai) * t
        b = bo - (bo - bi) * t
        co, si = math.cos(ang), math.sin(ang)
        x = math.copysign(abs(co) ** 0.38, co) * a
        y = math.copysign(abs(si) ** 0.38, si) * b
        pts.append([x, y])
    return pts


def build_and_solve_ddq_3d(q):
    t0 = time.time()
    FER_SHAPE = str(q.get("ferShape", "square")).lower()
    FER_MODE = str(q.get("ferMode", "tiled")).lower()
    FER_R = float(q.get("ferR") or 0.0)

    SIDE = str(q.get("side", "both") or "both").lower()
    if SIDE == "compare":
        SIDE = "both"
    if SIDE not in ("tx", "rx", "both"):
        SIDE = "both"
    PAIR = SIDE == "both"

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
    BUNDLE_OD = max(WIRE_D, float(q.get("bundleOD") or WIRE_D))
    TURN_INS = max(0.0, float(q.get("turnIns", 0.2)))
    PITCH = max(WIRE_D * 1.02, BUNDLE_OD + TURN_INS)
    COIL_MODE = str(q.get("coilMode", "spiral") or "spiral").lower()
    QGAP = max(0.5, float(q.get("qGap") or 0.5))
    FLIP_R = str(q.get("flipR", "1")).lower() not in ("0", "false", "no")
    ONE_LOBE = str(q.get("oneLobe", "0")).lower() not in ("0", "false", "no")
    ONE_Q = str(q.get("oneQ", "0")).lower() not in ("0", "false", "no")
    NO_Q = str(q.get("noQ", "0")).lower() not in ("0", "false", "no")
    LEAD_SHORT = str(q.get("leadShort", "0")).lower() not in ("0", "false", "no")
    COND_MUL = max(0.01, float(q.get("condMul", 1)))

    gap_c = max(2.0, L * 0.03)
    wd = (L - gap_c) / 2.0
    dd = W * 0.80
    half_l = max(1, N // 2)
    half_r = max(1, N - half_l)
    pack = min(wd * 0.42, dd * 0.42, max(6.0, max(half_l, half_r) * PITCH + WIRE_D))
    wc = max(12.0, wd - pack)
    dc = max(12.0, dd - pack)
    cx = gap_c / 2.0 + wd / 2.0

    # Q 两瓣：外轮廓与 2D 预览同参（宽 0.52L，深 (W-gap)/2，前后各一瓣）；
    # 3D 用等宽实体绕组，中心线 = 外轮廓内缩 pack/2。
    wq = max(12.0, L * 0.52)
    dq = max(12.0, (W - gap_c) / 2.0)
    zq = gap_c / 2.0 + dq / 2.0
    wqc = max(12.0, wq - pack)
    dqc = max(12.0, dq - pack)
    rq = max(3.0, min(wqc, dqc) * 0.30)
    lead_w = max(2.0, min(4.0, pack * 0.18))
    gq = max(2.0 * lead_w + 2.0, min(wq * 0.10, pack * 0.50))
    gq = min(gq, wqc / 2.0 - rq - 1.0)
    if gq <= lead_w + 1.0:
        raise RuntimeError("DDQ Q 缺口宽度不足：gq=%.2f lead_w=%.2f" % (gq, lead_w))
    q_run = max(1.2, gap_c / 4.0)
    if q_run + lead_w / 2.0 >= gap_c / 2.0 - 0.5:
        raise RuntimeError("DDQ 中央开口不足：gap_c=%.2f q_run=%.2f" % (gap_c, q_run))
    # 前后两瓣的四根引线走两条互不重叠的外侧走廊
    xq_in = wq / 2.0 + WIRE_D * 1.5
    xq_out = xq_in + WIRE_D * 1.8

    # D 引线从 +Y 引出；Q 引线从 -Y 引出
    rb = max(max(L, W) / 2.0 + 10.0,
             (DFERL / 2.0) if FER_ON else 0.0,
             (DALUL / 2.0) if ALU_ON else 0.0,
             (TIMDL / 2.0) if TIM_ON else 0.0,
             L / 2.0 + LEAD_D,
             W / 2.0 + lead_w,
             xq_out + lead_w,
             WIRE_D * 2.0)

    z_d_tx = COIL_H / 2.0
    z_q_tx = COIL_H + QGAP + COIL_H / 2.0
    z_rx0 = (GAP + 2.0 * COIL_H + QGAP) if PAIR else 0.0
    z_q_rx = z_rx0 + COIL_H / 2.0
    z_d_rx = z_rx0 + COIL_H + QGAP + COIL_H / 2.0
    z_rx_plate = z_rx0 + 2.0 * COIL_H + QGAP

    tag = time.strftime("%H%M%S")
    proj = os.path.join(OUT, "ui3d_ddq_%s" % tag)
    export_images = str(q.get("exportImages", "1")).lower() not in ("0", "false", "no")

    def make(new, gui=True):
        return Maxwell3d(version="2025.2", non_graphical=not (export_images and gui), new_desktop=new,
                         solution_type="EddyCurrent", project=proj, design="ui3d_ddq")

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

        if SIDE in ("rx", "both"):
            z = z_rx_plate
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

        for _nm, _rgb in (("pi_tx", (120, 175, 235)), ("pi_rx", (120, 175, 235)),
                          ("tim_tx", (250, 205, 120)), ("tim_rx", (250, 205, 120))):
            try:
                m.modeler[_nm].color = _rgb
            except Exception:
                pass

        def make_d_loop(tagc, cx0, z):
            """真实多匝跑道螺旋（线径 WIRE_D）：外端+内端都从 +Y 引出。

            内端：孔内下到 y_via → 竖直过孔到 z_up → 抬高回流到 y=+rb。
            z_up 取在 Q 层顶面之上，避免与 Q 层/引线相碰；D 层本身仍按 6/6 匝。
            """
            turns = half_l if tagc.endswith("_L") else half_r
            ao = wd / 2.0 - WIRE_D / 2.0
            bo = dd / 2.0 - WIRE_D / 2.0
            ai = max(WIRE_D / 2.0 + 0.5, wd / 2.0 - pack + WIRE_D / 2.0)
            bi = max(WIRE_D / 2.0 + 0.5, dd / 2.0 - pack + WIRE_D / 2.0)
            pts2 = _spiral_pts(ao, bo, ai, bi, turns, math.pi / 2.0)
            pts = [[cx0 + p[0], p[1], z] for p in pts2]
            spiral = mdl.create_polyline(
                pts, xsection_type="Circle", xsection_width="%gmm" % WIRE_D,
                xsection_num_seg=8, name=tagc + "_spiral", material="copper")
            out_lead = box(tagc + "_lead_out",
                           cx0 - WIRE_D / 2.0, cx0 + WIRE_D / 2.0,
                           bo, rb, z - WIRE_D / 2.0, z + WIRE_D / 2.0, "copper")
            y_via = -min(12.0, max(3.0, bi * 0.25))
            z_q = z + COIL_H + QGAP
            z_up = z_q + COIL_H / 2.0 + WIRE_D * 1.1
            in_lead = box(tagc + "_lead_in",
                          cx0 - WIRE_D / 2.0, cx0 + WIRE_D / 2.0,
                          y_via, bi, z - WIRE_D / 2.0, z + WIRE_D / 2.0, "copper")
            via = box(tagc + "_via",
                      cx0 - WIRE_D / 2.0, cx0 + WIRE_D / 2.0,
                      y_via - WIRE_D / 2.0, y_via + WIRE_D / 2.0,
                      z - WIRE_D / 2.0, z_up + WIRE_D / 2.0, "copper")
            ret = box(tagc + "_return",
                      cx0 - WIRE_D / 2.0, cx0 + WIRE_D / 2.0,
                      y_via, rb, z_up - WIRE_D / 2.0, z_up + WIRE_D / 2.0, "copper")
            u = mdl.unite([spiral.name, out_lead.name, in_lead.name, via.name, ret.name])
            nm = u[0] if isinstance(u, (list, tuple)) else u
            obj = mdl.objects[nm] if isinstance(nm, str) else nm
            try:
                obj.color = (255, 140, 0)  # D 层橙色
            except Exception:
                pass
            faces = []
            for f in obj.faces:
                try:
                    cc = f.center
                    if abs(cc[1] - rb) < 1.0 and abs(cc[0] - cx0) < WIRE_D:
                        faces.append((f.id, cc))
                except Exception:
                    pass
            if len(faces) != 2:
                raise RuntimeError("%s 端子面识别失败：%d（期望 2，y=+%.1f）" % (tagc, len(faces), rb))
            faces.sort(key=lambda t: t[1][2])
            # 外端（低 z）为 Negative，内端抬高回流（高 z）为 Positive
            pols = ["Negative", "Positive"]
            if FLIP_R and tagc.endswith("_R"):
                pols = ["Positive", "Negative"]
            return obj, [(faces[0][0], pols[0]), (faces[1][0], pols[1])]

        def make_q_loop(tagc, cy, gap_side, z, x_corr):
            """真实多匝 Q 螺旋：外端经中央开口转外侧走廊下到 -rb；内端竖直过孔到 Q 上方，再转另一侧走廊下到 -rb。"""
            turns = half_l if gap_side == "B" else half_r
            ao = wq / 2.0 - WIRE_D / 2.0
            bo = dq / 2.0 - WIRE_D / 2.0
            ai = max(WIRE_D / 2.0 + 0.5, wq / 2.0 - pack + WIRE_D / 2.0)
            bi = max(WIRE_D / 2.0 + 0.5, dq / 2.0 - pack + WIRE_D / 2.0)
            a0 = -math.pi / 2.0 if gap_side == "B" else math.pi / 2.0
            s = -1.0 if gap_side == "B" else 1.0
            pts2 = _spiral_pts(ao, bo, ai, bi, turns, a0)
            pts = [[p[0], cy + p[1], z] for p in pts2]
            spiral = mdl.create_polyline(
                pts, xsection_type="Circle", xsection_width="%gmm" % WIRE_D,
                xsection_num_seg=8, name=tagc + "_spiral", material="copper")
            y_out = cy + s * bo
            y_in = cy + s * bi
            y_mid = -s * max(2.0, WIRE_D * 1.25)
            x_out = -s * x_corr
            x_in = s * x_corr
            z_up = z + COIL_H / 2.0 + WIRE_D * 1.1 + WIRE_D + 1.5
            boxes = []
            boxes.append(box(tagc + "_out_v0", -WIRE_D / 2.0, WIRE_D / 2.0,
                             min(y_out, y_mid), max(y_out, y_mid),
                             z - WIRE_D / 2.0, z + WIRE_D / 2.0, "copper"))
            boxes.append(box(tagc + "_out_h", min(0.0, x_out), max(0.0, x_out),
                             y_mid - WIRE_D / 2.0, y_mid + WIRE_D / 2.0,
                             z - WIRE_D / 2.0, z + WIRE_D / 2.0, "copper"))
            boxes.append(box(tagc + "_out_v1", x_out - WIRE_D / 2.0, x_out + WIRE_D / 2.0,
                             -rb, y_mid,
                             z - WIRE_D / 2.0, z + WIRE_D / 2.0, "copper"))
            boxes.append(box(tagc + "_in_via", -WIRE_D / 2.0, WIRE_D / 2.0,
                             y_in - WIRE_D / 2.0, y_in + WIRE_D / 2.0,
                             z - WIRE_D / 2.0, z_up + WIRE_D / 2.0, "copper"))
            boxes.append(box(tagc + "_in_h", min(0.0, x_in), max(0.0, x_in),
                             y_in - WIRE_D / 2.0, y_in + WIRE_D / 2.0,
                             z_up - WIRE_D / 2.0, z_up + WIRE_D / 2.0, "copper"))
            boxes.append(box(tagc + "_in_v1", x_in - WIRE_D / 2.0, x_in + WIRE_D / 2.0,
                             -rb, y_in,
                             z_up - WIRE_D / 2.0, z_up + WIRE_D / 2.0, "copper"))
            u = mdl.unite([spiral.name] + [b.name for b in boxes])
            nm = u[0] if isinstance(u, (list, tuple)) else u
            obj = mdl.objects[nm] if isinstance(nm, str) else nm
            try:
                obj.color = (70, 130, 255)  # Q 层蓝色
            except Exception:
                pass
            faces = []
            for f in obj.faces:
                try:
                    cc = f.center
                    if abs(cc[1] + rb) < 1.0 and abs(abs(cc[0]) - x_corr) < WIRE_D:
                        faces.append((f.id, cc))
                except Exception:
                    pass
            if len(faces) != 2:
                raise RuntimeError("%s 端子面识别失败：%d（期望 2，y=-%.1f）" % (tagc, len(faces), rb))
            faces.sort(key=lambda t: t[1][2])
            pols = ["Negative", "Positive"]
            return obj, [(faces[0][0], pols[0]), (faces[1][0], pols[1])]

        by_w = {}
        coil_objs = []
        pad_specs = []
        if SIDE in ("tx", "both"):
            pad_specs.append(("tx", z_d_tx, z_q_tx))
        if SIDE in ("rx", "both"):
            pad_specs.append(("rx", z_d_rx, z_q_rx))
        for pad, zd, zql in pad_specs:
            # D：左右两个跑道（诊断模式只建左瓣）
            d_sides = (("L", -cx, half_l),) if ONE_LOBE else (("L", -cx, half_l), ("R", cx, half_r))
            for side, cx0, turns in d_sides:
                tagc = "D_%s_%s" % (pad, side)
                obj, faces = make_d_loop(tagc, cx0, zd)
                coil_objs.append(obj.name)
                for j, (fid, pol) in enumerate(faces):
                    cname = "C_%s_%d" % (tagc, j)
                    m.assign_coil(assignment=[fid], conductors_number=1 if COIL_MODE == "spiral" else max(1, int(round(turns * COND_MUL))),
                                  polarity=pol, name=cname)
                    by_w.setdefault("W_d_%s" % pad, []).append(cname)
            # Q：前后两个跑道；前瓣缺口朝下，后瓣缺口朝上
            if not NO_Q:
                for side, cy, gap_side, x_corr in (("F", zq, "B", xq_out), ("B", -zq, "T", xq_in)):
                    if ONE_Q and side == "B":
                        continue
                    tagc = "Q_%s_%s" % (pad, side)
                    obj, faces = make_q_loop(tagc, cy, gap_side, zql, x_corr)
                    coil_objs.append(obj.name)
                    for j, (fid, pol) in enumerate(faces):
                        cname = "C_%s_%d" % (tagc, j)
                        m.assign_coil(assignment=[fid], conductors_number=1 if COIL_MODE == "spiral" else (half_l if side == "F" else half_r),
                                      polarity=pol, name=cname)
                        by_w.setdefault("W_q_%s" % pad, []).append(cname)

        for wn, coils in by_w.items():
            m.assign_winding(assignment=None, winding_type="Current", is_solid=False,
                             current=1, name=wn)
            m.add_winding_coils(wn, coils)

        # Q 的 4 mm 线/3.59 mm 净距在全局 8% 网格下会失真（单瓣 2.56 vs 两瓣 11.84），
        # 给 Q 线圈本体加局部长度网格；D 层已验证稳定，不额外加。
        if COIL_MODE == "spiral" and not NO_Q:
            q_mesh_objs = [str(o) for o in coil_objs if str(o).startswith("Q_")]
            if q_mesh_objs:
                try:
                    m.mesh.assign_length_mesh(assignment=q_mesh_objs,
                                              maximum_length=2.5, name="mesh_q_coil")
                except Exception:
                    pass

        src_names = sorted(by_w.keys())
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

        _pad = (max(180.0, 0.90 * rb) if REGION_ACC else max(120.0, 0.80 * rb))
        _reg = rb
        _below = (INS if INS_ON else 0.0) + (TF if FER_ON else 0.0) + (TIM if TIM_ON else 0.0) + (TA if ALU_ON else 0.0)
        z_bot = -_below - _pad
        if PAIR:
            z_top = z_rx_plate + _below + _pad
        elif SIDE == "tx":
            z_top = 2.0 * COIL_H + QGAP + _pad
        else:
            z_top = z_rx_plate + _below + _pad
        region = box("Region", -_reg, _reg, -_reg, _reg, z_bot, z_top, "vacuum")
        m.assign_radiation([region])
        try:
            m.modeler[region.name].visibility = False
        except Exception:
            pass
        _fit_model_view(m)

        setup = m.create_setup("Setup1")
        setup.props["Frequency"] = "%gHz" % FREQ
        setup.props["MaximumPasses"] = int(q.get("maxPasses", 4))
        setup.props["PercentError"] = float(q.get("percentError", 8))
        setup.update()
        ok = m.analyze_setup("Setup1", cores=8, blocking=True)
        quality = _solve_quality(m)
        if not ok:
            try:
                msgs = list(m.odesktop.GetMessages(m.project_name, m.design_name, 2))
                note = " | ".join(msgs[-3:])
            except Exception:
                note = "3D DDQ 求解未收敛"
            raise RuntimeError(note[:500])

        sweep = "Setup1 : LastAdaptive"
        exprs = []
        for wn in src_names:
            exprs.append("Lmatrix.L(%s,%s)" % (wn, wn))
        for i, a in enumerate(src_names):
            for b in src_names[i + 1:]:
                exprs.append("Lmatrix.L(%s,%s)" % (a, b))
        d = m.post.get_solution_data(expressions=exprs, report_category="L",
                                     setup_sweep_name=sweep)

        def mm(a, b):
            v = _matrix_uh(d, "Lmatrix.L(%s,%s)" % (a, b))
            if v is None:
                v = _matrix_uh(d, "Lmatrix.L(%s,%s)" % (b, a))
            return v

        Ld = {}
        Lq = {}
        Mdq = {}
        Mdd = Mqq = None
        for pad in ("tx", "rx"):
            if "W_d_%s" % pad in by_w:
                Ld[pad] = mm("W_d_%s" % pad, "W_d_%s" % pad)
                if "W_q_%s" % pad in by_w:
                    Lq[pad] = mm("W_q_%s" % pad, "W_q_%s" % pad)
                    Mdq[pad] = mm("W_d_%s" % pad, "W_q_%s" % pad)
        if PAIR:
            Mdd = mm("W_d_tx", "W_d_rx")
            Mqq = mm("W_q_tx", "W_q_rx")

        # 引线修正：D/Q 引线长度不同，分别按同口径近似
        req = math.sqrt(3.0 * COIL_H / math.pi)
        lead_len_d = max(0.0, rb - (dc / 2.0 - pack / 2.0)) * 1e-3
        lead_len_q = max(0.0, (dqc / 2.0 + pack / 2.0 - q_run) +
                         (xq_out - gq) + (q_run + rb)) * 1e-3
        lead_L_d = 0.4 * (math.log(max(lead_w, 0.5) / req) + 0.25) * lead_len_d
        lead_L_q = 0.4 * (math.log(max(lead_w, 0.5) / req) + 0.25) * lead_len_q
        lead_corr_d = 0.0 if COIL_MODE == "spiral" else (0.5 * N * N * lead_L_d)
        lead_corr_q = 0.5 * N * N * lead_L_q
        Ld_c = {k: (v - lead_corr_d if v else v) for k, v in Ld.items()}
        Lq_c = {k: (v - lead_corr_q if v else v) for k, v in Lq.items()}
        kdq = {}
        for pad in Ld:
            if pad not in Lq_c or not Mdq.get(pad):
                continue
            den = math.sqrt(max(1e-9, Ld_c[pad] * Lq_c[pad]))
            kdq[pad] = (Mdq[pad] / den) if Mdq.get(pad) else None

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

        case_id = "3d_ddq_%s" % tag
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
        _bmax_design = m.design_name
        _bmax_proj = getattr(m, "project_file", None) or (proj + ".aedt")
        try:
            m.release_desktop(close_projects=True)
        except Exception:
            pass
        m = None
        bmax = _bmax_ironpython(_bmax_proj, _bmax_design, fer_objs, FREQ)

        side_cn = {"tx": "TX 单侧", "rx": "RX 单侧", "both": "TX+RX"}[SIDE]
        if PAIR:
            Lpair = (Ld_c.get("tx", 0) + Ld_c.get("rx", 0)) / 2.0 if Ld_c else None
            kdd = (Mdd / math.sqrt(max(1e-9, Ld_c["tx"] * Ld_c["rx"]))) if (Mdd and "tx" in Ld_c and "rx" in Ld_c) else None
            kqq = (Mqq / math.sqrt(max(1e-9, Lq_c["tx"] * Lq_c["rx"]))) if (Mqq and "tx" in Lq_c and "rx" in Lq_c) else None
            Lout = Lpair
            Mout = abs(Mdd) if Mdd else None
            kout = kdd
        else:
            pad = "tx" if SIDE == "tx" else "rx"
            Lout = Ld_c.get(pad)
            Mout = None  # 单侧无 D-D 互感；D/Q 互感见 M_DQ_*
            kout = None
            kdd = kqq = None

        # 3D 当前只建“额定对中”几何；请求的 dx/dy/tilt 只作为元数据回传，
        # 不进入 AEDT 模型。UI 必须据此把抗偏移/倾斜结论标 NOT_VERIFIED。
        geometry_coverage = _geometry_coverage(q)
        geo_dx = geometry_coverage["requested_dx_mm"]
        geo_dy = geometry_coverage["requested_dy_mm"]
        geo_tilt = geometry_coverage["requested_tilt_deg"]

        params = {"shape": "dd", "ddType": "ddq", "ddL": L, "ddW": W,
                  "N": N, "halfL": half_l, "halfR": half_r, "gap": GAP,
                  "tf": TF, "ta": TA, "Dfer": DFER, "DferL": DFERL,
                  "Dalu": DALU, "DaluL": DALUL, "timD": TIMD, "timL": TIMDL,
                  "ferShape": FER_SHAPE, "ferMode": FER_MODE, "ferR": FER_R,
                  "ins": INS, "tim": TIM, "ferMu": FER_MU, "aluSig": ALU_SIG,
                  "coilH": COIL_H, "qGap": QGAP, "RB": rb, "pack": round(pack, 2),
                  "loopW": round(wc, 2), "loopD": round(dc, 2), "side": SIDE,
                  "ddq": True, "wq": round(wq, 2), "dq": round(dq, 2),
                  "wq_c": round(wqc, 2), "dq_c": round(dqc, 2), "zq": round(zq, 2),
                  "lead_w": round(lead_w, 2), "gq": round(gq, 2),
                  "xq_in": round(xq_in, 2), "xq_out": round(xq_out, 2),
                  "dx": round(geo_dx, 2), "dy": round(geo_dy, 2),
                  "tilt": round(geo_tilt, 2),
                  "flipR": 1 if FLIP_R else 0}
        result = {
            "case": "3D Maxwell · DDQ · %s · D+Q 两层 · %.0f kHz" % (side_cn, FREQ / 1000.0),
            "side": SIDE,
            "audit": audit,
            "model_objects": model_objects,
            "solve_quality": quality,
            "bmax": bmax,
            "desktop": desktop,
            "geometry_coverage": geometry_coverage,
            "params": params,
            "L_raw": round(Lout + lead_corr_d, 2) if Lout else None,
            "M_raw": round(Mout, 2) if Mout else None,
            "k_raw": round(kout, 4) if kout else None,
            "lead_L": round(lead_L_d, 4),
            "lead_corr": round(lead_corr_d, 2),
            "lead_L_q": round(lead_L_q, 4),
            "lead_corr_q": round(lead_corr_q, 2),
            "L": round(Lout, 2) if Lout else None,
            "M": round(Mout, 2) if Mout else None,
            "k": round(kout, 4) if kout else None,
            "L_D_tx": round(Ld_c["tx"], 2) if "tx" in Ld_c else None,
            "L_D_rx": round(Ld_c["rx"], 2) if "rx" in Ld_c else None,
            "L_Q_tx": round(Lq_c["tx"], 2) if "tx" in Lq_c else None,
            "L_Q_rx": round(Lq_c["rx"], 2) if "rx" in Lq_c else None,
            "M_DQ_tx": round(Mdq["tx"], 2) if "tx" in Mdq else None,
            "M_DQ_rx": round(Mdq["rx"], 2) if "rx" in Mdq else None,
            "k_DQ_tx": round(kdq["tx"], 4) if kdq.get("tx") else None,
            "k_DQ_rx": round(kdq["rx"], 4) if kdq.get("rx") else None,
            "M_DD": round(Mdd, 2) if Mdd else None,
            "k_DD": round(kdd, 4) if kdd else None,
            "M_QQ": round(Mqq, 2) if Mqq else None,
            "k_QQ": round(kqq, 4) if kqq else None,
            "alu_loss": round(alu_loss, 2) if alu_loss is not None else None,
            "seconds": round(time.time() - t0, 1),
            "note": "3D DDQ 两层：D 在下（缺口在 +Y，引线从 +Y 上侧引出），Q 在上"
                    "（前后两瓣，缺口朝中心，引线经中央开口转到外侧走廊后从 -Y 下侧引出）；"
                    "D/Q 各自独立 Winding；每瓣 %d/%d 匝；D 右瓣/Q 后瓣极性按实测修正；"
                    "L 矩阵 nH→µH；D/Q 引线分别按 0.5·N² 近似修正；磁板/铝板按整块%s，"
                    "拼缝未建模；3D 图像需图形会话。" % (
                        half_l, half_r, "矩形" if FER_SHAPE == "square" else "圆形"),
        }
        return result
    finally:
        try:
            m.release_desktop(close_projects=False)
        except Exception:
            pass
