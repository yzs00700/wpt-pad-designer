# -*- coding: utf-8 -*-
"""DDQ 3D 对照：用 DD 基线的 495×275 外形，检查 D 环极性/量级。"""
import json
import os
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
    "ferShape": "square", "ferOn": 1, "aluOn": 1, "timOn": 1, "insOn": 1,
    "side": "tx", "exportImages": 0, "regionMode": "fast",
    "flipR": 0 if os.environ.get("WPT_DDQ_NOFLIP") else 1,
    "oneLobe": 1 if os.environ.get("WPT_DDQ_ONELOBE") else 0,
    "oneQ": 1 if os.environ.get("WPT_DDQ_ONEQ") else 0,
    "noQ": 1 if os.environ.get("WPT_DDQ_NOQ") else 0,
}
r = build_and_solve_ddq_3d(q)
with open("ddq3d_tx_result.json", "w", encoding="utf-8") as f:
    json.dump(r, f, ensure_ascii=False, indent=2)
print("OK L_D=%s L_Q=%s M_DQ=%s k_DQ=%s sec=%s" % (
    r.get("L"), r.get("L_Q_tx"), r.get("M_DQ_tx"), r.get("k_DQ_tx"), r.get("seconds")))
