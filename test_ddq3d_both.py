# -*- coding: utf-8 -*-
"""DDQ 3D TX+RX 全模型：D 下层 + Q 上层，修正极性后提取 L_D/L_Q/M_DQ/M_DD。"""
import json
import sys

from wpt_bridge_3d_ddq import build_and_solve_ddq_3d

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

q = {
    "shape": "dd", "ddType": "ddq", "ddL": 495, "ddW": 275, "N": 12,
    "gap": 30, "freq": 85000, "tf": 3, "ta": 3,
    "Dfer": 323, "DferL": 543, "Dalu": 313, "DaluL": 533,
    "timD": 313, "timL": 313, "ins": 0.25, "tim": 0.5,
    "ferMu": 3300, "aluSig": 3.55e7, "coilH": 7.54, "qGap": 0.5,
    "bundleOD": 7.39, "copperEqD": 4.0, "turnIns": 0.2,
    "ferShape": "square", "ferMode": "tiled", "ferOn": 1,
    "aluOn": 1, "timOn": 1, "insOn": 1,
    "side": "both", "exportImages": 0, "regionMode": "fast", "flipR": 1, "maxPasses": 4,
}
r = build_and_solve_ddq_3d(q)
with open("ddq3d_both_result.json", "w", encoding="utf-8") as f:
    json.dump(r, f, ensure_ascii=False, indent=2)
print("OK DDQ_BOTH L_D=%s L_Q=%s M_DQ=%s k_DQ=%s M_DD=%s k_DD=%s sec=%s" % (
    r.get("L_D_tx"), r.get("L_Q_tx"), r.get("M_DQ_tx"), r.get("k_DQ_tx"),
    r.get("M_DD"), r.get("k_DD"), r.get("seconds")))
