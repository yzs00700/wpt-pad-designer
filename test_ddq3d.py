# -*- coding: utf-8 -*-
"""DDQ 3D 单侧快速验证（临时脚本）。"""
import json
import sys

from wpt_bridge_3d_ddq import build_and_solve_ddq_3d

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

q = {
    "shape": "dd", "ddType": "ddq", "ddL": 400, "ddW": 220, "N": 12,
    "gap": 30, "freq": 85000, "tf": 3, "ta": 3,
    "Dfer": 275, "DferL": 455, "Dalu": 267, "DaluL": 447,
    "timD": 267, "timL": 447, "ins": 0.25, "tim": 0.5,
    "ferMu": 3300, "aluSig": 3.55e7, "coilH": 7.54, "qGap": 0.5,
    "bundleOD": 7.39, "copperEqD": 4.0, "turnIns": 0.2,
    "ferShape": "square", "ferOn": 1, "aluOn": 1, "timOn": 1, "insOn": 1,
    "side": "tx", "exportImages": 0, "regionMode": "fast",
}
if len(sys.argv) > 1:
    q["side"] = sys.argv[1]
r = build_and_solve_ddq_3d(q)
with open("ddq3d_%s_result.json" % q["side"], "w", encoding="utf-8") as f:
    json.dump(r, f, ensure_ascii=False, indent=2)
print("OK side=%s L_D=%s L_Q=%s M_DQ=%s k_DQ=%s sec=%s" % (
    q["side"], r.get("L"), r.get("L_Q_tx") if q["side"] == "tx" else r.get("L_Q_rx"),
    r.get("M_DQ_tx") if q["side"] == "tx" else r.get("M_DQ_rx"),
    r.get("k_DQ_tx") if q["side"] == "tx" else r.get("k_DQ_rx"),
    r.get("seconds")))
