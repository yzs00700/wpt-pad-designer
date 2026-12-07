# -*- coding: utf-8 -*-
"""Repeatable P1-4 chain checks for the stored 2D/3D/thermal evidence.

Usage:
    python wpt_chain_regression.py --check
    python wpt_chain_regression.py --run-2d [--bridge http://127.0.0.1:8765]

``--check`` is pure and runs in CI.  ``--run-2d`` posts the two stored 2D
payloads to a running bridge, compares L/M/k against the tracked baseline, and
writes a timestamped run log under ``simulation_outputs/``.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import math
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE / "validation_chain_20261207.json"
RUN_DIR = HERE / "simulation_outputs"


def load_evidence() -> dict:
    return json.loads(EVIDENCE.read_text(encoding="utf-8"))


def _finite(value) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def check() -> int:
    data = load_evidence()
    errors: list[str] = []
    two_d = data.get("two_d") or []
    if len(two_d) != 2:
        errors.append("2D rows: expected 2, got %d" % len(two_d))
    for row in two_d:
        for key in ("L_uH", "M_uH", "k"):
            if not _finite(row.get(key)):
                errors.append("2D %s %s is not finite" % (row.get("label"), key))
        if len(str(row.get("input_sha256", ""))) != 64:
            errors.append("2D %s input hash missing" % row.get("label"))
        if row.get("gap_mm") not in (20.0, 30.0):
            errors.append("2D %s unexpected gap" % row.get("label"))

    three_d = data.get("three_d") or []
    if len(three_d) != 2:
        errors.append("3D rows: expected 2, got %d" % len(three_d))
    for row in three_d:
        if row.get("status") != "done" or not str(row.get("job_id", "")).startswith("j3d_"):
            errors.append("3D %s is not a done job" % row.get("label"))
        if not _finite(row.get("L_uH")) or float(row["L_uH"]) <= 0:
            errors.append("3D %s L is invalid" % row.get("label"))
        if not row.get("converged"):
            errors.append("3D %s did not converge" % row.get("label"))
        if len(str(row.get("input_sha256", ""))) != 64:
            errors.append("3D %s input hash missing" % row.get("label"))

    thermal = data.get("thermal") or []
    if len(thermal) != 2:
        errors.append("thermal rows: expected 2, got %d" % len(thermal))
    for row in thermal:
        if row.get("status") != "done" or not str(row.get("job_id", "")).startswith("j3t_"):
            errors.append("thermal %s is not a done job" % row.get("label"))
        if not row.get("objects"):
            errors.append("thermal %s has no object list" % row.get("label"))
        if row.get("htc_status") != "NOT_VERIFIED":
            errors.append("thermal %s must keep HTC NOT_VERIFIED" % row.get("label"))

    if errors:
        for e in errors:
            print("FAIL:", e)
        return 1
    print("CHAIN CHECK PASS: 2D x%d, 3D x%d, thermal x%d" %
          (len(two_d), len(three_d), len(thermal)))
    return 0


def _post(base: str, path: str, payload: dict, timeout: int = 900) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(base + path, data=data,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def run_2d(base: str) -> int:
    data = load_evidence()
    rows = []
    ok = True
    for stored in data["two_d"]:
        payload = dict(stored.get("params") or {})
        payload.update({"P": 3000, "shape": "circ", "N": 12, "freq": 85000,
                        "Dfer": 300, "Dalu": 291, "ferMu": 3300,
                        "aluSig": 35500000, "coilH": 4.0, "tile": 100,
                        "gapTile": 0.1, "ferShape": "round", "ferMode": "tiled",
                        "litzN": 1250, "litzD": 0.1, "litzFill": 0.55,
                        "litzTwist": 1.05, "turnIns": 0.2, "auditMode": False})
        try:
            got = _post(base, "/solve", payload)
        except Exception as exc:  # noqa: BLE001
            rows.append({"stored": stored["label"], "error": str(exc)})
            ok = False
            continue
        row = {"stored": stored["label"], "gap_mm": stored["gap_mm"],
               "L_uH": got.get("L"), "M_uH": got.get("M"), "k": got.get("k"),
               "seconds": got.get("seconds"), "error": got.get("error")}
        for key in ("L_uH", "M_uH", "k"):
            if not _finite(row.get(key)):
                ok = False
                row["error"] = row.get("error") or ("%s not finite" % key)
                continue
            ref = float(stored[key])
            dev = abs(float(row[key]) - ref) / max(abs(ref), 1e-9)
            row[key + "_dev_pct"] = round(dev * 100.0, 2)
            if dev > 0.05:
                ok = False
        rows.append(row)
    RUN_DIR.mkdir(exist_ok=True)
    stamp = _dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    out = RUN_DIR / ("chain_run_%s.json" % stamp)
    out.write_text(json.dumps({"base": base, "rows": rows}, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    print(json.dumps({"ok": ok, "log": str(out), "rows": rows}, ensure_ascii=False, indent=2))
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--run-2d", action="store_true")
    ap.add_argument("--bridge", default="http://127.0.0.1:8765")
    args = ap.parse_args()
    if args.check:
        return check()
    if args.run_2d:
        return run_2d(args.bridge.rstrip("/"))
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
