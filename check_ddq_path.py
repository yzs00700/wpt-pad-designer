# -*- coding: utf-8 -*-
"""DDQ 路径几何自检（不启动 AEDT）。"""
import math

from wpt_bridge_3d_ddq import _rrect_loop_gap, _signed_area


def seg_int(p, q, r, s):
    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    d1, d2 = cross(r, s, p), cross(r, s, q)
    d3, d4 = cross(p, q, r), cross(p, q, s)
    return ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0))


def check(name, pts):
    area = _signed_area(pts)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    bad = []
    n = len(pts) - 1
    for i in range(n):
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if seg_int(pts[i], pts[i + 1], pts[j], pts[j + 1]):
                bad.append((i, j))
    print("%s: n=%d area=%.1f bbox=(%.1f..%.1f, %.1f..%.1f) self_int=%d %s"
          % (name, len(pts), area, min(xs), max(xs), min(ys), max(ys), len(bad), bad[:5]))
    return area, bad


for gap in ("T", "B"):
    check("D_T", _rrect_loop_gap(-103.0, 0.0, 164.0, 146.0, 30.0, 9.75, gap))
check("Q_F_B", _rrect_loop_gap(0.0, 58.0, 178.0, 74.0, 22.2, 15.0, "B"))
check("Q_B_T", _rrect_loop_gap(0.0, -58.0, 178.0, 74.0, 22.2, 15.0, "T"))
