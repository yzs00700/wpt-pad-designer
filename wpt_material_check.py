# -*- coding: utf-8 -*-
"""Validate materials.json for the B11 material library.

Run:
    python wpt_material_check.py
"""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, "materials.json")

REQUIRED = ("id", "name", "category", "mu_i_25", "Bs_25", "density", "data_complete")


def main():
    with io.open(PATH, "r", encoding="utf-8") as f:
        data = json.load(f)
    mats = data.get("materials") or []
    errors = []
    ids = {}
    for m in mats:
        mid = m.get("id")
        if not mid:
            errors.append("material without id")
            continue
        if mid in ids:
            errors.append("duplicate id: %s" % mid)
        ids[mid] = m
        for key in REQUIRED:
            if key not in m:
                errors.append("%s missing %s" % (mid, key))
        pv = m.get("pv_temp")
        if pv is not None:
            if not isinstance(pv, list) or len(pv) < 2:
                errors.append("%s pv_temp must have >=2 points" % mid)
            else:
                temps = [p[0] for p in pv]
                vals = [p[1] for p in pv]
                if temps != sorted(temps):
                    errors.append("%s pv_temp temperature not monotonic" % mid)
                if any(float(v) <= 0 for v in vals):
                    errors.append("%s pv_temp has non-positive Pv" % mid)
        if m.get("data_complete") and mid != "air" and not pv and not m.get("steinmetz"):
            errors.append("%s data_complete but no Pv/Steinmetz" % mid)
    if not mats:
        errors.append("materials list is empty")
    complete = [m["id"] for m in mats if m.get("data_complete") and m["id"] != "air"]
    print("materials=%d complete=%d/%d" % (len(mats), len(complete), len(mats) - 1))
    if errors:
        print("FAIL")
        for e in errors:
            print(" - " + e)
        return 1
    print("OK: ids unique, required fields present, pv_temp valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
