#!/usr/bin/env python3
"""A0 read-only calibration audit for bundled validation files and seed runs.

Only two local, in-copy inputs are read:
  * validation_*.json in this directory
  * seed_projects/*.json, and only their ``runs`` arrays as run records

The script never imports product code, recomputes an analytic value, fits a
correction, or writes to the data files.  Run with:

  python -B -X utf8 audit_calibration.py

Use ``--json`` for a machine-readable dump.
"""

from __future__ import annotations

import argparse
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
SEED_DIR = ROOT / "seed_projects"
METRICS = ("L", "L2", "M", "k")
SOURCE_LABELS = {
    "validation_3d": "validation_3D(Maxwell)",
    "validation_2d": "validation_2D(Maxwell)",
    "validation_measured": "validation 实测(LCR)",
    "validation_thermal": "validation 热(Icepak/等效)",
    "seed_projects": "seed_projects runs(Maxwell3D)",
}
SIDE_LABELS = {
    "tx": "单侧TX",
    "rx": "单侧RX",
    "both_linked": "成对-同规格联动",
    "both_split": "成对-TX/RX独立",
    "both": "成对(热模型)",
    "unknown": "未知/未记",
}
ISSUE_LABELS = {
    "unconfirmed_convergence": "未证实收敛",
    "not_final": "工程记录未定稿",
    "conflicting_evidence": "重复记录的版本或数值冲突",
    "unpaired_evidence": "缺同一条记录的完整证据",
    "missing_then_analytic": "缺当时解析值",
    "missing_formula_version": "缺公式版本",
    "measured_only": "实测只验证",
    "incomparable": "不可比",
    "coverage_insufficient": "覆盖不足",
    "no_comparable_metric": "无共同可指标",
}
FORMULA_VERSION_RE = re.compile(
    r"^(?:(?:analytic|formula)[_-]?)?formula[_-]?ver(?:sion)?$", re.IGNORECASE
)


def num(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)) and math.isfinite(value):
        return float(value)
    return None


def first_num(obj: dict[str, Any], *keys: str) -> float | None:
    for key in keys:
        value = num(obj.get(key))
        if value is not None:
            return value
    return None


def first_bool(obj: dict[str, Any], *keys: str) -> bool | None:
    for key in keys:
        value = obj.get(key)
        if isinstance(value, bool):
            return value
    return None


def safe_json_rel(path: Path) -> str:
    """Resolve only files inside the directory containing this script."""
    resolved = path.resolve()
    try:
        rel = resolved.relative_to(ROOT)
    except ValueError as exc:
        raise RuntimeError(f"refusing to read outside audit copy: {path}") from exc
    return rel.as_posix()


def load_json(path: Path) -> Any:
    safe_json_rel(path)
    return json.loads(path.read_text(encoding="utf-8-sig"))


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def find_formula_versions(obj: Any) -> list[tuple[str, Any]]:
    found: list[tuple[str, Any]] = []

    def walk(value: Any, pointer: str) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                child_pointer = f"{pointer}/{key}"
                if FORMULA_VERSION_RE.match(str(key)):
                    found.append((child_pointer, child))
                walk(child, child_pointer)
        elif isinstance(value, list):
            for index, child in enumerate(value):
                walk(child, f"{pointer}/{index}")

    walk(obj, "")
    return found


def nonempty_formula_version(found: list[tuple[str, Any]]) -> tuple[str | None, list[str]]:
    entries = [(ptr, str(v).strip()) for ptr, v in found
               if type(v) in (str, int, float) and str(v).strip()]
    versions = {v for _, v in entries}
    return (next(iter(versions)) if len(versions) == 1 else None,
            [ptr for ptr, _ in entries])


def normalize_structure(top_shape: Any, rx_shape: Any, case_text: str = "") -> str:
    top = str(top_shape).lower() if isinstance(top_shape, str) and top_shape else ""
    rx = str(rx_shape).lower() if isinstance(rx_shape, str) and rx_shape else ""
    if top and rx and top != rx:
        return f"{top}/{rx}"
    if top:
        return top
    text = case_text or ""
    if "DD" in text:
        return "dd"
    if "方形" in text:
        return "sq"
    if "矩形" in text:
        return "rect"
    if "圆形" in text or "轴对称" in text:
        return "circ"
    return "unknown"


def normalize_side(
    side_raw: Any,
    rx_split: Any = None,
    rx_present: bool = False,
    *,
    default: str = "both_linked",
) -> str:
    if isinstance(side_raw, str) and side_raw in ("tx", "rx"):
        return side_raw
    if side_raw in ("both", "compare") or rx_present:
        if rx_split is True:
            return "both_split"
        return "both_linked"
    return default


def build_rx_condition(rx: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(rx, dict) or not rx:
        return {}
    out = {
        "shape": rx.get("shape"),
        "OD": first_num(rx, "OD"),
        "ID": first_num(rx, "ID"),
        "N": first_num(rx, "N"),
        "geomLout": first_num(rx, "geomLout"),
        "geomWout": first_num(rx, "geomWout"),
        "geomLin": first_num(rx, "geomLin"),
        "geomWin": first_num(rx, "geomWin"),
        "tf": first_num(rx, "tf"),
        "ta": first_num(rx, "ta"),
        "Dfer": first_num(rx, "Dfer"),
        "DferL": first_num(rx, "DferL"),
        "Dalu": first_num(rx, "Dalu"),
        "DaluL": first_num(rx, "DaluL"),
        "ferShape": rx.get("ferShape"),
        "ferMode": rx.get("ferMode"),
        "ferOn": rx.get("ferOn") if isinstance(rx.get("ferOn"), bool) else None,
        "aluOn": rx.get("aluOn") if isinstance(rx.get("aluOn"), bool) else None,
        "insOn": rx.get("insOn") if isinstance(rx.get("insOn"), bool) else None,
        "timOn": rx.get("timOn") if isinstance(rx.get("timOn"), bool) else None,
        "wireD": first_num(rx, "wireD"),
        "copperEqD": first_num(rx, "copperEqD", "copperEqD_mm"),
        "coilH": first_num(rx, "coilH3D", "coilH"),
        "turn_ins": first_num(rx, "turnIns", "turn_ins"),
        "bundle_od": first_num(rx, "bundleInput", "bundleOD", "bundle_od"),
        "lead_mm": first_num(rx, "lead_mm", "lead"),
        "ferMat": rx.get("ferMat"),
        "aluMat": rx.get("aluMat"),
        "insMat": rx.get("insMat"),
        "timMat": rx.get("timMat"),
        "tile": first_num(rx, "tile"),
        "gapTile": first_num(rx, "gapTile"),
        "ferMu": first_num(rx, "ferMu"),
        "aluSig": first_num(rx, "aluSig"),
        "ins": first_num(rx, "ins"),
        "tim": first_num(rx, "tim"),
    }
    return {key: value for key, value in out.items() if value is not None}


def build_condition(raw: dict[str, Any]) -> dict[str, Any]:
    raw = raw if isinstance(raw, dict) else {}
    rx = raw.get("rx") if isinstance(raw.get("rx"), dict) else {}
    c: dict[str, Any] = {
        "gap": first_num(raw, "gap", "gap_mm"),
        "freq": first_num(raw, "freq", "frequency"),
        "topology": raw.get("topo"),
        "N_tx": first_num(raw, "N"),
        "N_rx": first_num(rx, "N") if rx else None,
        "OD": first_num(raw, "OD"),
        "ID": first_num(raw, "ID"),
        "geomLout": first_num(raw, "geomLout"),
        "geomWout": first_num(raw, "geomWout"),
        "geomLin": first_num(raw, "geomLin"),
        "geomWin": first_num(raw, "geomWin"),
        "ddType": raw.get("ddType"),
        "ddL": first_num(raw, "ddL"),
        "ddW": first_num(raw, "ddW"),
        "halfL": first_num(raw, "halfL"),
        "halfR": first_num(raw, "halfR"),
        "tf": first_num(raw, "tf"),
        "ta": first_num(raw, "ta"),
        "Dfer": first_num(raw, "Dfer"),
        "DferL": first_num(raw, "DferL"),
        "Dalu": first_num(raw, "Dalu"),
        "DaluL": first_num(raw, "DaluL"),
        "fer_material": raw.get("ferMat"),
        "fer_mu": first_num(raw, "ferMu"),
        "fer_shape": raw.get("ferShape"),
        "fer_mode": raw.get("ferMode"),
        "fer_tile": first_num(raw, "tile"),
        "fer_gap_tile": first_num(raw, "gapTile"),
        "n_fer_tiles": first_num(raw, "tiled"),
        "alu_material": raw.get("aluMat"),
        "alu_sigma": first_num(raw, "aluSig"),
        "ins_material": raw.get("insMat"),
        "ins_t": first_num(raw, "ins", "insT"),
        "tim_material": raw.get("timMat"),
        "tim_t": first_num(raw, "tim", "timT"),
        "wire_d": first_num(raw, "wireD", "copperEqD", "copperEqD_mm"),
        "coil_h": first_num(raw, "coilH3D", "coilH"),
        "turn_ins": first_num(raw, "turnIns", "turn_ins"),
        "bundle_od": first_num(raw, "bundleInput", "bundleOD", "bundle_od"),
        "litz_n": first_num(raw, "litzN"),
        "litz_d": first_num(raw, "litzD"),
        "litz_twist": first_num(raw, "litzTwist"),
        "litz_fill": first_num(raw, "litzFill"),
        "lead_mm": first_num(raw, "lead_mm", "leadLen"),
        "turns_explicit": first_bool(raw, "explicitTurns"),
    }
    shape = str(raw.get("shape") or "").lower()
    if shape == "circ":
        # Circular inputs carry unused/default rectangular and DD form fields.
        for key in ("geomLout", "geomWout", "geomLin", "geomWin"):
            c[key] = None
    if shape != "dd":
        for key in ("ddType", "ddL", "ddW", "halfL", "halfR"):
            c[key] = None
    c["fer_on"] = first_bool(raw, "ferOn")
    if c["fer_on"] is None:
        if "ferrite" in raw:
            c["fer_on"] = isinstance(raw.get("ferrite"), dict)
        elif raw.get("ferMat") == "air":
            c["fer_on"] = False
        elif c["Dfer"] not in (None, 0.0) or raw.get("ferMat") or raw.get("ferShape"):
            c["fer_on"] = True
    c["alu_on"] = first_bool(raw, "aluOn")
    if c["alu_on"] is None:
        if raw.get("aluMat") == "air":
            c["alu_on"] = False
        elif c["Dalu"] not in (None, 0.0) and (
            c["alu_sigma"] is None or c["alu_sigma"] > 1e-6
        ):
            c["alu_on"] = True
    c["ins_on"] = first_bool(raw, "insOn")
    if c["ins_on"] is None and (
        raw.get("insMat") is not None or c["ins_t"] not in (None, 0.0)
    ):
        c["ins_on"] = True
    c["tim_on"] = first_bool(raw, "timOn")
    if c["tim_on"] is None and (
        raw.get("timMat") is not None or c["tim_t"] not in (None, 0.0)
    ):
        c["tim_on"] = True
    c["rx"] = build_rx_condition(rx) or None
    return c


def condition_score(record: dict[str, Any]) -> int:
    return sum(value is not None for value in record["condition"].values())


def observed_dict(data: dict[str, Any]) -> dict[str, float | None]:
    return {metric: num(data.get(metric)) for metric in METRICS}


def raw_observed_dict(data: dict[str, Any]) -> dict[str, float | None]:
    return {metric: num(data.get(f"{metric}_raw")) for metric in METRICS}


def core_key_2d(record: dict[str, Any]) -> str | None:
    c = record["condition"]
    if c.get("gap") is None and c.get("OD") is None:
        return None
    return canonical_json(
        {
            "dim": "2d",
            "materials": material_signature(c),
            "struct": record["structure"],
            "side": record["side_scope"],
            "gap": c.get("gap"),
            "freq": c.get("freq"),
            "N_tx": c.get("N_tx"),
            "N_rx": c.get("N_rx"),
            "OD": c.get("OD"),
            "ID": c.get("ID"),
            "tf": c.get("tf"),
            "ta": c.get("ta"),
            "Dfer": c.get("Dfer"),
            "DferL": c.get("DferL"),
            "Dalu": c.get("Dalu"),
            "DaluL": c.get("DaluL"),
            "fer_mu": c.get("fer_mu"),
            "alu_sigma": c.get("alu_sigma"),
            "coil_h": c.get("coil_h"),
            "turn_ins": c.get("turn_ins"),
            "bundle_od": c.get("bundle_od"),
            "fer_tile": c.get("fer_tile"),
            "fer_gap_tile": c.get("fer_gap_tile"),
            "n_fer_tiles": c.get("n_fer_tiles"),
            "rx": c.get("rx"),
        }
    )


def core_key_3d(record: dict[str, Any]) -> str | None:
    c = record["condition"]
    if c.get("gap") is None and c.get("OD") is None and c.get("geomLout") is None:
        return None
    fields = (
        "gap", "freq", "N_tx", "N_rx", "OD", "ID", "geomLout", "geomWout",
        "geomLin", "geomWin", "ddType", "ddL", "ddW", "halfL", "halfR",
        "tf", "ta", "Dfer", "DferL", "Dalu", "DaluL", "fer_material",
        "fer_mu", "fer_shape", "fer_mode", "fer_tile", "fer_gap_tile",
        "fer_on", "alu_on", "alu_material", "alu_sigma", "ins_on",
        "ins_material", "ins_t", "tim_on", "tim_material", "tim_t", "wire_d", "coil_h",
        "turn_ins", "bundle_od", "litz_n", "litz_d", "lead_mm", "rx",
    )
    payload = {"dim": "3d", "struct": record["structure"], "side": record["side_scope"]}
    payload.update({field: c.get(field) for field in fields})
    return canonical_json(payload)


def make_identity_key(job_id: str | None, hashes: dict[str, str | None]) -> str | None:
    if not job_id:
        return None
    req = hashes.get("req")
    res = hashes.get("res")
    if not req and not res:
        return None
    return f"job:{job_id}|req:{req or ''}|res:{res or ''}"


def add_record(
    records: list[dict[str, Any]],
    *,
    file: str,
    pointer: str,
    label: str | None,
    source_type: str,
    category: str,
    solver: str | None,
    structure: str,
    side_scope: str,
    raw_condition: dict[str, Any] | None,
    observed: dict[str, float | None] | None = None,
    observed_raw: dict[str, float | None] | None = None,
    analytic: dict[str, float | None] | None = None,
    analytic_origin: str | None = None,
    job_id: str | None = None,
    hashes: dict[str, str | None] | None = None,
    formula_found: list[tuple[str, Any]] | None = None,
    quality: dict[str, Any] | None = None,
    notes: list[str] | None = None,
    secondary: dict[str, Any] | None = None,
    run_id: str | None = None,
    locked: bool | None = None,
) -> None:
    formula_found = formula_found or []
    hashes = hashes or {}
    rec: dict[str, Any] = {
        "record_index": len(records),
        "file": file,
        "pointer": pointer,
        "label": label,
        "source_type": source_type,
        "category": category,
        "solver": solver,
        "structure": structure,
        "side_scope": side_scope,
        "condition": build_condition(raw_condition or {}),
        "observed": observed or {metric: None for metric in METRICS},
        "observed_raw": observed_raw or {metric: None for metric in METRICS},
        "analytic": {metric: num((analytic or {}).get(metric)) for metric in METRICS}
        if analytic
        else {},
        "analytic_origin": analytic_origin,
        "job_id": job_id,
        "hashes": hashes,
        "identity_key": make_identity_key(job_id, hashes),
        "formula_version": nonempty_formula_version(formula_found)[0],
        "formula_version_locations": nonempty_formula_version(formula_found)[1],
        "formula_version_keys_seen": [ptr for ptr, _ in formula_found],
        "quality": quality or {},
        "notes": notes or [],
        "secondary": secondary or {},
        "run_id": run_id,
        "locked": locked,
        "code_sha256": None,
    }
    rec["condition_key"] = None
    records.append(rec)


def extract_validation_files(records: list[dict[str, Any]]) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "validation_files": [],
        "seed_files": [],
        "request_only": [],
        "no_run_projects": [],
        "seed_projects_with_runs": [],
        "ignored_project_results": [],
        "thermal_notes": [],
        "anomalies": [],
    }

    for path in sorted(ROOT.glob("validation_*.json")):
        file = safe_json_rel(path)
        meta["validation_files"].append(file)
        data = load_json(path)
        base_formula = find_formula_versions(data)

        if file == "validation_3d_circular.json" or file in (
            "validation_3d_dd.json",
            "validation_3d_rect.json",
            "validation_3d_sq.json",
        ):
            params = data.get("params") or {}
            case_text = str(data.get("case") or "")
            rx_obj = params.get("rx") if isinstance(params.get("rx"), dict) else {}
            structure = normalize_structure(params.get("shape"), rx_obj.get("shape"), case_text)
            side = normalize_side(
                data.get("side"), params.get("rxSplit"), bool(rx_obj), default="both_linked"
            )
            hashes = {
                "req": data.get("input_sha256"),
                "res": None,
            }
            job_id = (data.get("audit") or {}).get("case_id")
            add_record(
                records, file=file, pointer="/", label=data.get("case"),
                source_type="validation_3d", category="em_solver", solver="maxwell_3d",
                structure=structure, side_scope=side, raw_condition=params,
                observed=observed_dict(data), observed_raw=raw_observed_dict(data),
                analytic=None, job_id=job_id, hashes=hashes,
                formula_found=base_formula,
                quality=data.get("solve_quality") or {},
                notes=[str(data.get("note") or "")] if data.get("note") else [],
            )
            records[-1]["code_sha256"] = data.get("code_sha256")
            te = data.get("terminal_evidence")
            if isinstance(te, dict):
                if te.get("same_spec_linked") and not te.get("independent_sides"):
                    records[-1]["notes"].append(
                        "terminal_evidence: same_spec_linked=true, independent_sides=false"
                    )
                    if data.get("L2") is None:
                        meta["anomalies"].append(
                            {
                                "kind": "same_spec_linked_without_top_level_L2",
                                "file": file,
                                "detail": (
                                    "side='both' but top-level L2 is null; terminal_evidence "
                                    "marks same_spec_linked=true, independent_sides=false"
                                ),
                            }
                        )
                if te.get("terminal_verified") is False:
                    records[-1]["notes"].append(
                        f"terminal_verification={te.get('terminal_verification')}"
                    )
            continue

        if file == "validation_split_rx_3d.json":
            params = data.get("params") or {}
            rx_obj = params.get("rx") if isinstance(params.get("rx"), dict) else {}
            structure = normalize_structure(params.get("shape"), rx_obj.get("shape"), str(data.get("case") or ""))
            side = normalize_side(data.get("side"), params.get("rxSplit"), bool(rx_obj), default="both_linked")
            add_record(
                records, file=file, pointer="/", label=data.get("case"),
                source_type="validation_3d", category="em_solver", solver="maxwell_3d",
                structure=structure, side_scope=side, raw_condition=params,
                observed=observed_dict(data), observed_raw=raw_observed_dict(data),
                job_id=(data.get("audit") or {}).get("case_id"),
                hashes={"req": None, "res": None},
                formula_found=base_formula,
                quality=data.get("solve_quality") or {},
                notes=[str(data.get("note") or ""), str((data.get("verified") or {}).get("note") or "")],
            )
            note = str((data.get("verified") or {}).get("note") or "")
            match = re.search(
                r"Baseline linked circular:\s*L\s*([0-9.]+)\s*/\s*M\s*([0-9.]+)\s*/\s*k\s*([0-9.]+)",
                note,
            )
            circ_path = ROOT / "validation_3d_circular.json"
            if match and circ_path.is_file():
                circ = load_json(circ_path)
                cited = tuple(float(match.group(i)) for i in (1, 2, 3))
                actual = (num(circ.get("L")), num(circ.get("M")), num(circ.get("k")))
                if all(v is not None for v in actual) and any(
                    abs(a - b) > 0.005 for a, b in zip(cited, actual)
                ):
                    meta["anomalies"].append(
                        {
                            "kind": "cross_file_note_value_drift",
                            "file": file,
                            "detail": (
                                "verified.note cites baseline L/M/k={}/{}/{} but "
                                "validation_3d_circular.json top-level is {}/{}/{}"
                            ).format(*cited, *actual),
                        }
                    )
            continue

        if file == "validation_split_sq_rect_result.json":
            params = data.get("params") or {}
            rx_obj = params.get("rx") if isinstance(params.get("rx"), dict) else {}
            structure = normalize_structure(params.get("shape"), rx_obj.get("shape"), str(data.get("case") or ""))
            side = normalize_side(data.get("side"), params.get("rxSplit"), bool(rx_obj), default="both_linked")
            add_record(
                records, file=file, pointer="/", label=data.get("case"),
                source_type="validation_3d", category="em_solver", solver="maxwell_3d",
                structure=structure, side_scope=side, raw_condition=params,
                observed=observed_dict(data), observed_raw=raw_observed_dict(data),
                job_id=(data.get("audit") or {}).get("case_id"),
                hashes={"req": None, "res": None},
                formula_found=base_formula,
                quality=data.get("solve_quality") or {},
                notes=[str(data.get("note") or "")] if data.get("note") else [],
            )
            continue

        if file == "validation_split_rx_2d.json":
            params = data.get("params") or {}
            rx_obj = params.get("rx") if isinstance(params.get("rx"), dict) else {}
            structure = normalize_structure(None, rx_obj.get("shape"), str(data.get("case") or ""))
            if structure == "unknown":
                structure = "circ"
            side = normalize_side("both", params.get("rxSplit"), bool(rx_obj), default="both_linked")
            add_record(
                records, file=file, pointer="/", label=data.get("case"),
                source_type="validation_2d", category="em_solver", solver="maxwell_2d",
                structure=structure, side_scope=side, raw_condition=params,
                observed=observed_dict(data), observed_raw=raw_observed_dict(data),
                formula_found=base_formula,
                quality=data.get("verified") or {},
                notes=[str(data.get("note") or "")] if data.get("note") else [],
                secondary={"loss_operating_valid": data.get("loss_operating_valid")},
            )
            continue

        if file == "validation_results.json":
            for idx, entry in enumerate(data):
                result = entry.get("result") or {}
                params = result.get("params") or {}
                case_text = str(result.get("case") or "")
                structure = normalize_structure(params.get("shape"), None, case_text)
                if structure == "unknown":
                    structure = "circ"
                side = normalize_side(None, params.get("rxSplit"), bool(params.get("rx")), default="both_linked")
                add_record(
                    records, file=file, pointer=f"/{idx}", label=entry.get("name"),
                    source_type="validation_2d", category="em_solver", solver="maxwell_2d",
                    structure=structure, side_scope=side, raw_condition=params,
                    observed=observed_dict(result), observed_raw=raw_observed_dict(result),
                    formula_found=base_formula,
                    quality={
                        "desktop_alive": result.get("desktop_alive"),
                        "eddy_effects": result.get("eddy_effects"),
                    },
                    notes=[str(result.get("note") or "")] if result.get("note") else [],
                )
            continue

        if file == "validation_chain_20261207.json":
            for idx, item in enumerate(data.get("two_d") or []):
                params = item.get("params") or {}
                structure = normalize_structure(params.get("shape"), None, str(item.get("case") or ""))
                if structure == "unknown":
                    structure = "circ"
                observed = {
                    "L": num(item.get("L_uH")),
                    "L2": None,
                    "M": num(item.get("M_uH")),
                    "k": num(item.get("k")),
                }
                add_record(
                    records, file=file, pointer=f"/two_d/{idx}", label=item.get("label"),
                    source_type="validation_2d", category="em_solver", solver="maxwell_2d",
                    structure=structure, side_scope="both_linked", raw_condition=params,
                    observed=observed, observed_raw={metric: None for metric in METRICS},
                    hashes={"req": item.get("input_sha256"), "res": item.get("output_sha256")},
                    formula_found=find_formula_versions(item),
                    quality={"status": "done"},
                    notes=["chain two_d fixture; input/output sha256 present"],
                )
            for idx, item in enumerate(data.get("three_d") or []):
                geom = item.get("geom_mm") if isinstance(item.get("geom_mm"), list) else []
                raw_cond: dict[str, Any] = {"shape": item.get("shape")}
                if len(geom) >= 1:
                    raw_cond["geomLout"] = geom[0]
                if len(geom) >= 2:
                    raw_cond["geomWout"] = geom[1]
                add_record(
                    records, file=file, pointer=f"/three_d/{idx}", label=item.get("label"),
                    source_type="validation_3d", category="em_solver", solver="maxwell_3d",
                    structure=normalize_structure(item.get("shape"), None, ""),
                    side_scope=str(item.get("side") or "unknown"),
                    raw_condition=raw_cond,
                    observed={"L": num(item.get("L_uH")), "L2": None, "M": None, "k": None},
                    job_id=item.get("job_id"),
                    hashes={"req": item.get("input_sha256"), "res": item.get("output_sha256")},
                    formula_found=find_formula_versions(item),
                    quality=item.get("solve_quality") or {"converged": item.get("converged")},
                    notes=["TX-only chain 3D record; shape/outer geometry only"],
                )
            for idx, item in enumerate(data.get("thermal") or []):
                add_record(
                    records, file=file, pointer=f"/thermal/{idx}", label=item.get("label"),
                    source_type="validation_thermal", category="thermal", solver="icepak",
                    structure=str(item.get("coil_shape") or "unknown"), side_scope="both",
                    raw_condition={"shape": item.get("coil_shape")},
                    observed={metric: None for metric in METRICS},
                    job_id=item.get("job_id"),
                    hashes={"req": item.get("input_sha256"), "res": item.get("output_sha256")},
                    formula_found=find_formula_versions(item),
                    quality={"status": item.get("status")},
                    notes=[
                        f"geometry_mode={item.get('geometry_mode')}",
                        f"htc_source={item.get('htc_source')}",
                        f"htc_status={item.get('htc_status')}",
                    ],
                    secondary={"hottest_C": num(item.get("hottest_C"))},
                )
            continue

        if file == "validation_coils_measured.json":
            for idx, coil in enumerate(data.get("coils") or []):
                geometry = coil.get("geometry") or {}
                measured = coil.get("measured") or {}
                ferrite = coil.get("ferrite") if isinstance(coil.get("ferrite"), dict) else None
                size = ferrite.get("size_mm") if ferrite else None
                raw_cond: dict[str, Any] = {
                    "shape": "circ",
                    "freq": 85000.0,
                    "gap": None,
                    "N": geometry.get("turns"),
                    "OD": geometry.get("OD_mm"),
                    "ID": geometry.get("ID_mm"),
                    "ferOn": bool(ferrite),
                    "ferMat": ferrite.get("material") if ferrite else None,
                    "ferShape": ferrite.get("shape") if ferrite else None,
                    "ferMode": ferrite.get("mode") if ferrite else None,
                    "tf": ferrite.get("thickness_mm") if ferrite else None,
                    "Dfer": size[0] if isinstance(size, list) and size else None,
                    "lead_mm": geometry.get("lead_length_mm"),
                }
                page = coil.get("page_analytic") or {}
                analytic = {"L": num(page.get("L_uH"))} if page else {}
                add_record(
                    records, file=file, pointer=f"/coils/{idx}", label=coil.get("name"),
                    source_type="validation_measured", category="measured_only", solver=None,
                    structure="circ", side_scope="tx", raw_condition=raw_cond,
                    observed={"L": num(measured.get("Ls_uH")), "L2": None, "M": None, "k": None},
                    analytic=analytic,
                    analytic_origin="page_analytic (stored value; formula version absent)",
                    formula_found=find_formula_versions(coil),
                    quality={"source": data.get("source")},
                    notes=[
                        "measured LCR Ls is target; measured-only verification",
                        "DCR is derived per file note (Rs/AC_DC), not an independent sample",
                    ],
                    secondary={
                        "coil_id": coil.get("id"),
                        "page_analytic": page,
                        "maxwell_3d": coil.get("maxwell_3d"),
                        "maxwell_3d_R20": coil.get("maxwell_3d_R20"),
                    },
                )
            continue

        if file == "validation_icepak_thermal_high.json" or file == "validation_icepak_thermal_low.json":
            entries = data if isinstance(data, list) else [data]
            for idx, item in enumerate(entries):
                add_record(
                    records, file=file, pointer=f"/{idx}", label=item.get("case"),
                    source_type="validation_thermal", category="thermal", solver="icepak",
                    structure="unknown", side_scope="unknown", raw_condition={},
                    observed={metric: None for metric in METRICS},
                    formula_found=find_formula_versions(item),
                    quality={"plausible": item.get("plausible")},
                    notes=["Icepak thermal record; no electromagnetic target"],
                    secondary={"hottest_C": num(item.get("hottest_C"))},
                )
            continue

        if file == "validation_thermal_geometry_20261207.json":
            for key in ("thermal", "intermediate_equivalent_jobs"):
                for idx, item in enumerate(data.get(key) or []):
                    mode = item.get("geometry_mode")
                    notes = [
                        f"geometry_mode={mode}",
                        f"htc_status={item.get('htc_status')}",
                    ]
                    if mode == "equivalent-circle":
                        notes.append("equivalent-circle thermal proxy; not a Maxwell actual-profile sample")
                    add_record(
                        records, file=file, pointer=f"/{key}/{idx}", label=item.get("label"),
                        source_type="validation_thermal", category="thermal", solver="icepak",
                        structure=str(item.get("coil_shape") or "unknown"), side_scope="both",
                        raw_condition={"shape": item.get("coil_shape")},
                        observed={metric: None for metric in METRICS},
                        job_id=item.get("job_id"),
                        hashes={"req": item.get("req_sha256"), "res": item.get("res_sha256")},
                        formula_found=find_formula_versions(item),
                        quality={"status": item.get("status"), "geometry_mode": mode},
                        notes=notes,
                        secondary={"hottest_C": num(item.get("hottest_C"))},
                    )
            for idx, item in enumerate(data.get("maxwell") or []):
                params = item.get("params") or {}
                add_record(
                    records, file=file, pointer=f"/maxwell/{idx}", label=item.get("label"),
                    source_type="validation_3d", category="em_solver", solver="maxwell_3d",
                    structure=normalize_structure(params.get("shape"), None, ""),
                    side_scope=str(item.get("side") or normalize_side(params.get("side"))),
                    raw_condition=params,
                    observed={"L": num(item.get("L_uH")), "L2": None, "M": num(item.get("M_uH")), "k": num(item.get("k"))},
                    job_id=item.get("job_id"),
                    hashes={"req": item.get("req_sha256"), "res": item.get("res_sha256")},
                    formula_found=find_formula_versions(item),
                    quality=item.get("solve_quality") or {},
                    notes=["thermal-electromagnetic geometry contract 3D TX-only record"],
                )
            continue

        if file == "validation_split_sq_rect_request.json":
            params = data
            rx_obj = params.get("rx") if isinstance(params.get("rx"), dict) else {}
            structure = normalize_structure(params.get("shape"), rx_obj.get("shape"), "")
            side = normalize_side(params.get("side"), True, bool(rx_obj), default="both_split")
            meta["request_only"].append(
                {
                    "file": file,
                    "pointer": "/",
                    "structure": structure,
                    "side_scope": side,
                    "reason": "request payload only; no solver/analytic result",
                }
            )
            continue

        meta["anomalies"].append(
            {"kind": "unhandled_validation_file", "file": file, "detail": "no adapter; ignored"}
        )

    return meta


def extract_seed_runs(records: list[dict[str, Any]], meta: dict[str, Any]) -> None:
    for path in sorted(SEED_DIR.glob("*.json")):
        if not path.is_file():
            continue
        file = safe_json_rel(path)
        meta["seed_files"].append(file)
        data = load_json(path)
        if not isinstance(data, dict):
            meta["anomalies"].append(
                {"kind": "seed_not_object", "file": file, "detail": type(data).__name__}
            )
            continue
        for project_name, project in data.items():
            if not isinstance(project, dict):
                continue
            runs = project.get("runs")
            if not isinstance(runs, list) or not runs:
                meta["no_run_projects"].append(
                    {"file": file, "project": project_name, "runs": 0}
                )
                continue
            meta["seed_projects_with_runs"].append(
                {"file": file, "project": project_name, "runs": len(runs)}
            )
            if isinstance(project.get("results"), dict):
                meta["ignored_project_results"].append(
                    {"file": file, "project": project_name, "reason": "task limits seed input to runs[]"}
                )
            project_input = project.get("input") if isinstance(project.get("input"), dict) else {}
            for idx, run in enumerate(runs):
                if not isinstance(run, dict):
                    continue
                results = run.get("results") if isinstance(run.get("results"), dict) else {}
                formula_found = find_formula_versions(run)
                run_label = f"{project_name}/{run.get('id') or idx}"
                handled = False
                fem = results.get("fem")
                if isinstance(fem, dict) and any(num(fem.get(metric)) is not None for metric in METRICS):
                    params = fem.get("params") if isinstance(fem.get("params"), dict) else {}
                    rx_obj = params.get("rx") if isinstance(params.get("rx"), dict) else {}
                    structure = normalize_structure(params.get("shape"), rx_obj.get("shape"), str(fem.get("case") or ""))
                    if structure == "unknown":
                        structure = "circ"
                    side = normalize_side(fem.get("side") or results.get("side"), params.get("rxSplit"), bool(rx_obj))
                    add_record(
                        records, file=file, pointer=f"/{project_name}/runs/{idx}/results/fem",
                        label=run_label, source_type="seed_projects", category="em_solver",
                        solver="maxwell_2d", structure=structure, side_scope=side,
                        raw_condition=params,
                        observed=observed_dict(fem), observed_raw=raw_observed_dict(fem),
                        formula_found=formula_found,
                        quality=fem.get("solve_quality") or {},
                        notes=[str(fem.get("note") or "")] if fem.get("note") else [],
                        run_id=str(run.get("id") or ""), locked=run.get("locked"),
                    )
                    handled = True
                fem3d = results.get("fem3d")
                if isinstance(fem3d, dict) and any(num(fem3d.get(metric)) is not None for metric in METRICS):
                    fi = results.get("fem3dInputs") if isinstance(results.get("fem3dInputs"), dict) else {}
                    params3 = fem3d.get("params") if isinstance(fem3d.get("params"), dict) else {}
                    raw_cond = {**params3, **fi}
                    rx_obj = raw_cond.get("rx") if isinstance(raw_cond.get("rx"), dict) else {}
                    structure = normalize_structure(raw_cond.get("shape"), rx_obj.get("shape"), str(fem3d.get("case") or ""))
                    if structure == "unknown":
                        structure = "circ"
                    side_raw = fi.get("side") or fem3d.get("side")
                    side = normalize_side(side_raw, raw_cond.get("rxSplit") if "rxSplit" in raw_cond else fi.get("rxSplit"), bool(rx_obj))
                    analytic = {}
                    if fi:
                        for metric in METRICS:
                            value = num(fi.get(metric))
                            if value is not None:
                                analytic[metric] = value
                    if analytic:
                        analytic_origin = "runs[].results.fem3dInputs (submission snapshot)"
                    else:
                        analytic_origin = None
                    obs = observed_dict(fem3d)
                    analytic = {metric: analytic.get(metric) for metric in METRICS} if analytic else {}
                    add_record(
                        records, file=file, pointer=f"/{project_name}/runs/{idx}",
                        label=run_label, source_type="seed_projects", category="em_solver",
                        solver="maxwell_3d", structure=structure, side_scope=side,
                        raw_condition=raw_cond, observed=obs, observed_raw=raw_observed_dict(fem3d),
                        analytic=analytic, analytic_origin=analytic_origin,
                        job_id=(fem3d.get("audit") or {}).get("case_id"),
                        hashes={"req": None, "res": None},
                        formula_found=formula_found,
                        quality=fem3d.get("solve_quality") or {},
                        notes=[
                            "submission-time snapshot is results.fem3dInputs; project.input is not used for this run",
                        ] + ([str(fem3d.get("note") or "")] if fem3d.get("note") else []),
                        secondary={
                            "analytical_snapshot_fields": {
                                metric: num(fi.get(metric)) for metric in METRICS
                            },
                            "project_input_ta": num(project_input.get("ta")),
                            "run_snapshot_ta": num(fi.get("ta")),
                            "run_timestamp": run.get("ts"),
                        },
                        run_id=str(run.get("id") or ""), locked=run.get("locked"),
                    )
                    rec = records[-1]
                    rec["condition_key"] = core_key_3d(rec)
                    if (
                        num(project_input.get("ta")) is not None
                        and num(fi.get("ta")) is not None
                        and num(project_input.get("ta")) != num(fi.get("ta"))
                    ):
                        meta["anomalies"].append(
                            {
                                "kind": "seed_project_input_vs_run_snapshot",
                                "file": file,
                                "detail": (
                                    f"{run_label}: project.input.ta={num(project_input.get('ta'))} "
                                    f"!= runs[].results.fem3dInputs.ta={num(fi.get('ta'))}; "
                                    "run snapshot used"
                                ),
                            }
                        )
                    handled = True
                if not handled:
                    meta["anomalies"].append(
                        {
                            "kind": "unhandled_seed_run",
                            "file": file,
                            "pointer": f"/{project_name}/runs/{idx}",
                            "detail": "no numeric fem/fem3d result; not counted",
                        }
                    )


def assign_condition_keys(records: list[dict[str, Any]]) -> None:
    for record in records:
        if record["category"] == "thermal":
            record["condition_key"] = None
        elif record["category"] == "measured_only":
            record["condition_key"] = canonical_json(
                {"measured": record["file"], "pointer": record["pointer"], "label": record["label"]}
            )
        elif record["category"] == "em_solver":
            if record["condition_key"] is None:
                if record["solver"] == "maxwell_2d":
                    record["condition_key"] = core_key_2d(record)
                elif record["solver"] == "maxwell_3d":
                    record["condition_key"] = core_key_3d(record)


def build_independent_samples(
    records: list[dict[str, Any]], meta: dict[str, Any]
) -> list[dict[str, Any]]:
    n = len(records)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra == rb:
            return
        if ra < rb:
            parent[rb] = ra
        else:
            parent[ra] = rb

    identity_buckets: dict[str, list[int]] = defaultdict(list)
    condition_buckets: dict[str, list[int]] = defaultdict(list)
    for idx, record in enumerate(records):
        if record["identity_key"]:
            identity_buckets[record["identity_key"]].append(idx)
        if record["condition_key"]:
            condition_buckets[record["condition_key"]].append(idx)

    for buckets in (identity_buckets, condition_buckets):
        for indices in buckets.values():
            if len(indices) > 1:
                for other in indices[1:]:
                    union(indices[0], other)

    clusters: dict[int, list[int]] = defaultdict(list)
    for idx in range(n):
        clusters[find(idx)].append(idx)

    samples: list[dict[str, Any]] = []
    for indices in clusters.values():
        recs = [records[i] for i in indices]
        # Richness: observed metrics, then condition coverage, analytic, stable record order.
        best_obs = max(
            recs,
            key=lambda r: (
                sum(v is not None for v in r["observed"].values()),
                condition_score(r),
                1 if r["analytic"] else 0,
                -r["record_index"],
            ),
        )
        best_cond = max(
            recs,
            key=lambda r: (condition_score(r), 1 if r["analytic"] else 0, -r["record_index"]),
        )
        analytic = {k: v for k, v in (best_obs.get("analytic") or {}).items() if v is not None}
        analytic_origin = best_obs.get("analytic_origin") if analytic else None
        for rec in sorted(recs, key=lambda r: r["record_index"]):
            for metric, value in (rec.get("analytic") or {}).items():
                if metric not in analytic and value is not None:
                    analytic[metric] = value
                    analytic_origin = analytic_origin or rec.get("analytic_origin")
        # Diagnostics can show additional values from duplicates, but they must
        # never confer a version, convergence or a training pair on another run.
        versions = {r["formula_version"] for r in recs if r["formula_version"]}
        formula_version = best_obs["formula_version"]
        formula_locations = best_obs["formula_version_locations"]

        # Detect duplicate solves of the same condition with different observed values.
        discrepancies: list[dict[str, Any]] = []
        if len(recs) > 1:
            for metric in METRICS:
                values = [(r, r["observed"].get(metric)) for r in recs if r["observed"].get(metric) is not None]
                if len({round(v, 12) for _, v in values}) > 1:
                    base = values[0][1]
                    max_rel = max(abs(v - base) / abs(base) * 100.0 for _, v in values[1:]) if base else None
                    discrepancies.append(
                        {
                            "metric": metric,
                            "values": [
                                {"record": r["file"] + "#" + r["pointer"], "value": v}
                                for r, v in values
                            ],
                            "max_rel_diff_pct": max_rel,
                        }
                    )

        sample = {
            "sample_id": None,
            "category": best_obs["category"],
            "source_type": best_obs["source_type"],
            "solver": best_obs["solver"],
            "structure": best_obs["structure"],
            "side_scope": best_obs["side_scope"],
            "condition": best_cond["condition"],
            "observed": dict(best_obs["observed"]),
            "observed_raw": dict(best_obs["observed_raw"]),
            "analytic": analytic,
            "analytic_origin": analytic_origin,
            "formula_version": formula_version,
            "formula_version_locations": formula_locations,
            "quality": best_obs["quality"],
            "locked": best_obs["locked"],
            "version_conflict": len(versions) > 1,
            "paired_in_run": [
                metric for metric, value in (best_obs.get("analytic") or {}).items()
                if value is not None and best_obs["observed"].get(metric) is not None
                and analytic.get(metric) == value
            ],
            "provenance": [
                {
                    "record_index": r["record_index"],
                    "file": r["file"],
                    "pointer": r["pointer"],
                    "label": r["label"],
                    "job_id": r["job_id"],
                    "run_id": r["run_id"],
                    "locked": r["locked"],
                    "observed": r["observed"],
                    "analytic": r["analytic"],
                    "notes": r["notes"],
                    "secondary": r["secondary"],
                    "code_sha256": r["code_sha256"],
                }
                for r in sorted(recs, key=lambda r: r["record_index"])
            ],
            "raw_record_count": len(recs),
            "duplicate_discrepancies": discrepancies,
            "notes": list(dict.fromkeys(note for r in recs for note in r["notes"] if note)),
        }
        samples.append(sample)

    category_rank = {"em_solver": 0, "measured_only": 1, "thermal": 2}
    samples.sort(
        key=lambda s: (
            category_rank.get(s["category"], 9),
            s["source_type"],
            s["structure"],
            s["side_scope"],
            s["provenance"][0]["file"],
            s["provenance"][0]["pointer"],
        )
    )
    for idx, sample in enumerate(samples, start=1):
        sample["sample_id"] = f"S{idx:02d}"

    for sample in samples:
        if sample["raw_record_count"] > 1:
            for diff in sample["duplicate_discrepancies"]:
                meta["anomalies"].append(
                    {
                        "kind": "duplicate_condition_value_drift",
                        "sample_id": sample["sample_id"],
                        "detail": (
                            f"{diff['metric']} differs across duplicate records; "
                            + (f"max relative difference {diff['max_rel_diff_pct']:.4f}%"
                               if diff["max_rel_diff_pct"] is not None else "zero baseline, relative difference undefined")
                        ),
                    }
                )
    return samples


def classify_samples(samples: list[dict[str, Any]]) -> None:
    for sample in samples:
        category = sample["category"]
        observed = sample["observed"]
        analytic = sample["analytic"]
        usable_obs = {k: v for k, v in observed.items() if v is not None}
        usable_ana = {k: v for k, v in analytic.items() if v is not None}
        comparable = sorted(k for k in usable_obs if k in usable_ana)
        issues: set[str] = set()
        if category == "thermal":
            issues.add("incomparable")
        elif category == "measured_only":
            issues.add("measured_only")
        elif category == "em_solver":
            if not usable_ana:
                issues.add("missing_then_analytic")
            elif not comparable:
                issues.add("no_comparable_metric")
        if category in ("em_solver", "measured_only") and not sample["formula_version"]:
            issues.add("missing_formula_version")

        paired_errors: list[dict[str, Any]] = []
        if category in ("em_solver", "measured_only"):
            for metric in diagnostic_metrics(sample):
                if metric not in sample["paired_in_run"]:
                    continue
                a = num(analytic.get(metric))
                r = num(observed.get(metric))
                if a is not None and r is not None:
                    paired_errors.append(
                        {
                            "metric": metric,
                            "analytic": a,
                            "reference": r,
                            "signed_error": a - r,
                            "abs_error": abs(a - r),
                            "rel_error_pct": ((a - r) / r * 100.0) if r != 0 else None,
                            "reference_kind": "measured_Ls" if category == "measured_only" else "solver_final",
                            "primary": True,
                        }
                    )
                raw_ref = num(sample["observed_raw"].get(metric))
                if a is not None and raw_ref is not None and raw_ref != r:
                    paired_errors.append(
                        {
                            "metric": metric,
                            "analytic": a,
                            "reference": raw_ref,
                            "signed_error": a - raw_ref,
                            "abs_error": abs(a - raw_ref),
                            "rel_error_pct": ((a - raw_ref) / raw_ref * 100.0) if raw_ref != 0 else None,
                            "reference_kind": "solver_raw",
                            "primary": False,
                        }
                    )
        if category in ("em_solver", "measured_only"):
            analytic_without_ref = sorted(
                metric for metric, value in usable_ana.items()
                if value is not None and metric not in usable_obs
            )
            observed_without_analytic = sorted(
                metric for metric, value in usable_obs.items()
                if value is not None and metric not in usable_ana
            )
        else:
            analytic_without_ref = []
            observed_without_analytic = []
        sample["comparable_metrics"] = comparable
        sample["paired_errors"] = paired_errors
        sample["analytic_without_reference"] = analytic_without_ref
        sample["observed_without_analytic"] = observed_without_analytic
        quality = sample.get("quality") or {}
        metrics = set(sample["paired_in_run"]).intersection(comparable)
        if sample["side_scope"] in ("tx", "rx"):
            metrics.intersection_update({"L"})
        if category == "em_solver":
            if not isinstance(quality, dict) or quality.get("converged") is not True:
                issues.add("unconfirmed_convergence")
            if sample["locked"] is False or (sample["source_type"] == "seed_projects"
                                             and sample["locked"] is not True):
                issues.add("not_final")
            if sample["version_conflict"] or sample["duplicate_discrepancies"]:
                issues.add("conflicting_evidence")
            if comparable and not metrics:
                issues.add("unpaired_evidence")
        sample["issues"] = sorted(issues)
        sample["fit_metrics"] = sorted(metrics) if category == "em_solver" and not issues else []
        sample["fit_eligible"] = bool(sample["fit_metrics"])
        sample["holdout_eligible"] = sample["fit_eligible"]


def diagnostic_metrics(sample: dict[str, Any]) -> tuple[str, ...]:
    return ("L",) if sample["side_scope"] in ("tx", "rx") else METRICS


def material_signature(condition: dict[str, Any]) -> str:
    """A domain key, not rounded display text. Keep names and physical inputs together."""
    fields = (
        ("铁氧体", "fer_on", "ferOn"), ("磁材", "fer_material", "ferMat"),
        ("μ", "fer_mu", "ferMu"), ("形", "fer_shape", "ferShape"),
        ("式", "fer_mode", "ferMode"), ("拼块", "fer_tile", "tile"),
        ("拼缝", "fer_gap_tile", "gapTile"), ("铝屏蔽", "alu_on", "aluOn"),
        ("铝材", "alu_material", "aluMat"), ("σ", "alu_sigma", "aluSig"),
        ("绝缘", "ins_on", "insOn"), ("绝缘材料", "ins_material", "insMat"),
        ("绝缘厚度", "ins_t", "ins"), ("TIM", "tim_on", "timOn"),
        ("TIM材料", "tim_material", "timMat"), ("TIM厚度", "tim_t", "tim"),
    )
    dimensions = ("tf", "ta", "Dfer", "DferL", "Dalu", "DaluL")
    parts = []
    for prefix, side in (("", condition), ("RX.", condition.get("rx") or {})):
        for label, tx_key, rx_key in fields + tuple((k, k, k) for k in dimensions):
            value = side.get(rx_key if prefix else tx_key)
            if value is None:
                continue
            if isinstance(value, bool):
                text = "有" if value else "无"
            else:
                text = canonical_json(value)
            parts.append(f"{prefix}{label}={text}")
    return "；".join(parts) or "材料未记"


def domain_compact(condition: dict[str, Any]) -> str:
    c = condition
    bits: list[str] = []
    if c.get("gap") is not None:
        bits.append(f"gap={c['gap']:g}mm")
    if c.get("freq") is not None:
        bits.append(f"f={c['freq'] / 1000.0:g}kHz")
    n_bits = []
    if c.get("N_tx") is not None:
        n_bits.append(f"TX{c['N_tx']:g}T")
    if c.get("N_rx") is not None:
        n_bits.append(f"RX{c['N_rx']:g}T")
    if n_bits:
        bits.append("/".join(n_bits))
    if c.get("turn_ins") is not None:
        bits.append(f"TX净隙={c['turn_ins']:g}mm")
    if c.get("bundle_od") is not None:
        bits.append(f"TX束径={c['bundle_od']:g}mm")
    rx = c.get("rx") if isinstance(c.get("rx"), dict) else {}
    if rx.get("turn_ins") is not None:
        bits.append(f"RX净隙={rx['turn_ins']:g}mm")
    if rx.get("bundle_od") is not None:
        bits.append(f"RX束径={rx['bundle_od']:g}mm")
    dims = []
    if c.get("OD") is not None:
        dims.append(f"OD{c['OD']:g}")
        if c.get("ID") is not None:
            dims.append(f"ID{c['ID']:g}")
    if c.get("geomLout") is not None:
        dims.append(f"{c['geomLout']:g}×{c.get('geomWout') if c.get('geomWout') is not None else 0:g}")
        if c.get("geomLin") is not None:
            dims.append(f"窗{c['geomLin']:g}×{c.get('geomWin') if c.get('geomWin') is not None else 0:g}")
    if c.get("ddL") is not None:
        dims.append(f"DD {c['ddL']:g}×{c.get('ddW') if c.get('ddW') is not None else 0:g}")
    if dims:
        bits.append(" ".join(dims))
    bits.append(material_signature(c))
    return "；".join(bits)


def scope_summary(condition: dict[str, Any]) -> str:
    c = condition
    gaps = sorted({c["gap"] for c in [c] if c.get("gap") is not None})
    freqs = sorted({c["freq"] for c in [c] if c.get("freq") is not None})
    n_tx = sorted({c["N_tx"] for c in [c] if c.get("N_tx") is not None})
    n_rx = sorted({c["N_rx"] for c in [c] if c.get("N_rx") is not None})
    bits: list[str] = []
    bits.append("gap=" + ("/".join(f"{v:g}" for v in gaps) + "mm" if gaps else "n/a"))
    if freqs:
        bits.append("f=" + "/".join(f"{v / 1000.0:g}" for v in freqs) + "kHz")
    n_txt = []
    if n_tx:
        n_txt.append("TX" + "/".join(f"{v:g}" for v in n_tx) + "T")
    if n_rx:
        n_txt.append("RX" + "/".join(f"{v:g}" for v in n_rx) + "T")
    if n_txt:
        bits.append(" ".join(n_txt))
    return "；".join(bits) + "；" + material_signature(c)


def group_scope_summary(members: list[dict[str, Any]]) -> str:
    gaps = sorted({s["condition"]["gap"] for s in members if s["condition"].get("gap") is not None})
    freqs = sorted({s["condition"]["freq"] for s in members if s["condition"].get("freq") is not None})
    n_tx = sorted({s["condition"]["N_tx"] for s in members if s["condition"].get("N_tx") is not None})
    n_rx = sorted({s["condition"]["N_rx"] for s in members if s["condition"].get("N_rx") is not None})
    bits: list[str] = []
    bits.append("gap=" + ("/".join(f"{v:g}" for v in gaps) + "mm" if gaps else "n/a"))
    if freqs:
        bits.append("f=" + "/".join(f"{v / 1000.0:g}" for v in freqs) + "kHz")
    n_txt = []
    if n_tx:
        n_txt.append("TX" + "/".join(f"{v:g}" for v in n_tx) + "T")
    if n_rx:
        n_txt.append("RX" + "/".join(f"{v:g}" for v in n_rx) + "T")
    if n_txt:
        bits.append(" ".join(n_txt))
    material_variants = sorted({material_signature(s["condition"]) for s in members})
    if len(material_variants) <= 2:
        bits.extend(material_variants)
    else:
        bits.extend(material_variants[:2])
        bits.append(f"…共{len(material_variants)}个材料/叠层子域")
    return "；".join(bits)


def frequency_key(condition: dict[str, Any]) -> str:
    """A domain key: exact numeric frequency, never the rounded display text.

    Missing frequency is its own key ("n/a"), so unknown and known values
    never pool. 85000 and 85000.0 collapse to the same key while values that
    only look equal after kHz rounding stay apart.
    """
    value = condition.get("freq")
    if value is None:
        return "n/a"
    number = num(value)
    if number is None:
        return "n/a"
    return repr(number)


def sample_domain_key(sample: dict[str, Any]) -> tuple[str, str, str, str, str, str, str]:
    c = sample["condition"]
    gap_key = str(c["gap"]).removesuffix(".0") if c.get("gap") is not None else "n/a"
    return (
        sample["source_type"],
        sample["structure"],
        sample["side_scope"],
        sample["category"],
        gap_key,
        material_signature(c),
        frequency_key(c),
    )


def qualified_cohorts(members: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Qualified independent samples sharing version, metric, and domain.

    One sample may contribute to more than one metric cohort when several
    comparable metrics exist; counts always use distinct independent samples.
    """
    buckets: dict[tuple[str, str, tuple[str, ...]], dict[str, dict[str, Any]]] = defaultdict(dict)
    for sample in members:
        if not sample.get("fit_eligible"):
            continue
        version = sample.get("formula_version")
        if not version:
            continue
        domain = sample_domain_key(sample)
        for metric in sample["fit_metrics"]:
            if metric not in METRICS:
                continue
            buckets[(str(version), metric, domain)][sample["sample_id"]] = sample

    cohorts: list[dict[str, Any]] = []
    for (version, metric, domain), by_id in buckets.items():
        ordered = [by_id[sample_id] for sample_id in sorted(by_id)]
        holdout_ids = [s["sample_id"] for s in ordered if s.get("holdout_eligible")]
        cohorts.append(
            {
                "formula_version": version,
                "metric": metric,
                "domain": {
                    "gap_mm": domain[4],
                    "material_signature": domain[5],
                    "frequency_hz": domain[6],
                },
                "n_qualified": len(ordered),
                "n_holdout_candidates": len(holdout_ids),
                "qualified_sample_ids": [s["sample_id"] for s in ordered],
                "holdout_candidate_ids": holdout_ids,
            }
        )
    cohorts.sort(
        key=lambda c: (
            -c["n_qualified"],
            -c["n_holdout_candidates"],
            c["formula_version"],
            c["metric"],
            c["domain"]["gap_mm"],
            c["domain"]["material_signature"],
            c["domain"]["frequency_hz"],
        )
    )
    return cohorts


def cohort_fields(members: list[dict[str, Any]]) -> dict[str, Any]:
    cohorts = qualified_cohorts(members)
    best = cohorts[0] if cohorts else None
    n_qualified = best["n_qualified"] if best else 0
    n_holdout_candidates = best["n_holdout_candidates"] if best else 0
    capacity_ready = bool(n_qualified >= 20 and n_holdout_candidates >= 5)
    return {
        "n_qualified": n_qualified,
        "n_holdout_candidates": n_holdout_candidates,
        "qualified_formula_version": best["formula_version"] if best else None,
        "qualified_metric": best["metric"] if best else None,
        "qualified_metrics": [best["metric"]] if best else [],
        "qualified_domain": best["domain"] if best else None,
        "qualified_sample_ids": best["qualified_sample_ids"] if best else [],
        "holdout_candidate_ids": best["holdout_candidate_ids"] if best else [],
        "qualified_cohorts": cohorts,
        "partition_capacity_ready": capacity_ready,
        "actually_partitioned": False,
        "actual_holdout_sample_ids": [],
        "actual_train_sample_ids": [],
        "holdout_sample_ids": [],
        "train_sample_ids": [],
    }


def metric_diagnostics(members: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One domain only. Pair counts diagnose evidence; qualification is stricter."""
    versions = defaultdict(list)
    for sample in members:
        versions[sample["formula_version"]].append(sample)
    rows = []
    for version, subset in sorted(versions.items(), key=lambda pair: pair[0] or ""):
        measured = subset[0]["category"] == "measured_only"
        for metric in diagnostic_metrics(subset[0]):
            pairs = {s["sample_id"]: e for s in subset for e in s["paired_errors"]
                     if e["primary"] and e["metric"] == metric}
            relative = [abs(e["rel_error_pct"]) for e in pairs.values() if e["rel_error_pct"] is not None]
            qualified = [s for s in subset if metric in s["fit_metrics"]]
            candidates = [s for s in qualified if s["holdout_eligible"]]
            n = len(pairs)
            rows.append({
                "formula_version": version,
                "metric": metric,
                "n_independent": len(subset),
                "n_paired": n,
                "paired_sample_ids": sorted(pairs),
                "mae": math.fsum(e["abs_error"] for e in pairs.values()) / n if n else None,
                "bias": math.fsum(e["signed_error"] for e in pairs.values()) / n if n else None,
                "n_relative": len(relative),
                "mape_pct": math.fsum(relative) / len(relative) if relative else None,
                "n_qualified": len(qualified),
                "n_holdout_candidates": len(candidates),
                "need_more_to_20": None if measured else max(0, 20 - len(qualified)),
                "need_more_holdout_to_5": None if measured else max(0, 5 - len(candidates)),
                "calibrated_holdout_error": None,
            })
    return rows


def group_samples(samples: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    groups: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    domain_groups: dict[tuple[str, str, str, str, str, str, str], list[dict[str, Any]]] = defaultdict(list)
    thermal_groups: dict[tuple[str, str, str, str], list[dict[str, Any]]] = defaultdict(list)

    for sample in samples:
        key = (sample["source_type"], sample["structure"], sample["side_scope"], sample["category"])
        if sample["category"] == "thermal":
            thermal_groups[key].append(sample)
            continue
        groups[key].append(sample)
        domain_groups[sample_domain_key(sample)].append(sample)

    source_order = list(SOURCE_LABELS)
    def group_sort(item: tuple[tuple[str, ...], list[dict[str, Any]]]):
        key = item[0]
        return (
            min(source_order.index(x) if x in source_order else 99 for x in [key[0]]),
            key[1], key[2],
        )

    def summarize_group(key: tuple[str, ...], members: list[dict[str, Any]]) -> dict[str, Any]:
        n = len(members)
        fit = sum(1 for s in members if s["fit_eligible"])
        holdout = sum(1 for s in members if s["holdout_eligible"])
        cohort = cohort_fields(members)
        paired = [s for s in members if s["paired_errors"]]
        issues: Counter[str] = Counter()
        for s in members:
            issues.update(s["issues"])
        if not cohort["partition_capacity_ready"]:
            issues["coverage_insufficient"] += n
        result = {
            "key": key,
            "source_type": key[0],
            "structure": key[1],
            "side_scope": key[2],
            "category": key[3],
            "n_independent": n,
            "n_fit_eligible": fit,
            "n_holdout_eligible": holdout,
            "meets_threshold": cohort["partition_capacity_ready"],
            "meets_20_train_plus_5_holdout": bool(
                cohort["n_qualified"] >= 25 and cohort["n_holdout_candidates"] >= 5
            ),
            # Legacy counters are distances, not a recommendation to train on measurements.
            "need_more_to_20": max(0, 20 - cohort["n_qualified"]),
            "need_more_holdout_to_5": max(0, 5 - cohort["n_holdout_candidates"]),
            "issue_counts": dict(issues),
            "paired_error_sample_count": len(paired),
            "primary_error_summary": None,
            "sample_ids": [s["sample_id"] for s in members],
            "provenance_files": sorted({p["file"] for s in members for p in s["provenance"]}),
            "condition": members[0]["condition"] if len(members) == 1 else None,
            "domain_summary": group_scope_summary(members),
            "calibrated_holdout_error": None,
        }
        result.update(cohort)
        return result

    group_list = [summarize_group(key, members) for key, members in sorted(groups.items(), key=group_sort)]
    thermal_list = [summarize_group(key, members) for key, members in sorted(thermal_groups.items(), key=group_sort)]
    domain_list = []
    summaries = defaultdict(list)
    for key, members in sorted(domain_groups.items(), key=lambda item: (group_sort((item[0][:4], item[1]))[0:3], item[0][4], item[0][5], item[0][6])):
        n = len(members)
        fit = sum(1 for s in members if s["fit_eligible"])
        holdout = sum(1 for s in members if s["holdout_eligible"])
        cohort = cohort_fields(members)
        domain_entry = {
            "domain_id": f"D{len(domain_list) + 1:02d}",
            "metric_diagnostics": metric_diagnostics(members),
            "source_type": key[0],
            "structure": key[1],
            "side_scope": key[2],
            "category": key[3],
            "gap_mm": key[4],
            "material_signature": key[5],
            "frequency_hz": key[6],
            "n_independent": n,
            "n_fit_eligible": fit,
            "n_holdout_eligible": holdout,
            "meets_threshold": cohort["partition_capacity_ready"],
            "meets_20_train_plus_5_holdout": bool(
                cohort["n_qualified"] >= 25 and cohort["n_holdout_candidates"] >= 5
            ),
            "need_more_to_20": max(0, 20 - cohort["n_qualified"]),
            "need_more_holdout_to_5": max(0, 5 - cohort["n_holdout_candidates"]),
            "sample_ids": [s["sample_id"] for s in members],
        }
        domain_entry.update(cohort)
        domain_list.append(domain_entry)
        for row in domain_entry["metric_diagnostics"]:
            if row["n_paired"]:
                mape = "—" if not row["n_relative"] else f"{row['mape_pct']:.2f}%"
                summaries[key[:4]].append(
                    f"{domain_entry['domain_id']} / {row['formula_version'] or '版本缺失'} / "
                    f"{row['metric']} n={row['n_paired']} MAE={row['mae']:.4g} "
                    f"MAPE={mape} (n={row['n_relative']})"
                )
    for group in group_list:
        group["primary_error_summary"] = "；".join(summaries[group["key"]]) or None
    return group_list, domain_list, thermal_list


def fmt_num(value: Any, digits: int = 4) -> str:
    if value is None:
        return "—"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if abs(value) >= 1000:
            return f"{value:.1f}"
        return f"{value:.{digits}f}".rstrip("0").rstrip(".")
    return str(value)


def md_escape(text: Any) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def build_missing_plan(groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    missing_plan: list[dict[str, Any]] = []
    for g in groups:
        version = g.get("qualified_formula_version") or "无"
        metric = g.get("qualified_metric") or "无"
        cohort_desc = (
            f"最大同版本/同指标/同域合格={g['n_qualified']}（版本={version}，指标={metric}），"
            f"候选留出={g['n_holdout_candidates']}；独立总数={g['n_independent']}，"
            f"合格拟合总数={g['n_fit_eligible']}"
        )
        if g["meets_threshold"] and not g["actually_partitioned"]:
            evidence = cohort_desc + "；已具备样本划分条件，但尚未实际划分训练/留出"
            action = (
                "如进入 A2，需先按独立样本 ID 实际冻结≥5个留出并记录版本/指标/域；"
                "本次 A0 不拟合、不启用校准。"
            )
        elif g["meets_threshold"] and g["actually_partitioned"]:
            evidence = cohort_desc + "；已实际划分"
            action = "复核划分隔离后才可进入 A2；本次 A0 不拟合、不启用校准。"
        elif g["category"] == "measured_only":
            evidence = "实测仅验证；" + cohort_desc
            action = "实测不训练、不调参；核实同次解析值和版本，仅用于验证。电磁补样按对应求解域另计。"
        elif g["source_type"] == "seed_projects":
            evidence = "仅 L 可对应，M/k 无单侧MAXWELL参照；" + cohort_desc
            action = (
                f"为该 run 补 formulaVersion；M/k 补成对/分侧观测或用可对应侧；"
                f"同版本/同指标/同域再补≥{g['need_more_to_20']}个独立工况并预划≥"
                f"{g['need_more_holdout_to_5']}个留出，实际划分前不得拟合。"
            )
        elif "missing_then_analytic" in g["issue_counts"]:
            evidence = "缺当时解析值/公式版本；" + cohort_desc
            action = (
                "先补提交时解析 L/L2/M/k 与 formulaVersion（不得用现公式回填冒充）；"
                f"同版本/同指标/同域再补≥{g['need_more_to_20']}个独立工况，"
                f"并预划≥{g['need_more_holdout_to_5']}个留出；实际划分前不得拟合。"
            )
        else:
            evidence = "单版本/单指标/单域合格不足或未实际划分；" + cohort_desc
            action = (
                "固定同一公式版本、同一可比指标和同一适用域，"
                f"补≥{g['need_more_to_20']}个合格独立工况及≥{g['need_more_holdout_to_5']}个"
                "不重复候选留出，再冻结实际训练/留出；不得跨版本、跨指标、跨域凑数。"
            )
        missing_plan.append(
            {
                "group": g,
                "evidence_gap": evidence,
                "action": action,
            }
        )
    return missing_plan


def build_summary(
    records: list[dict[str, Any]],
    samples: list[dict[str, Any]],
    meta: dict[str, Any],
    groups: list[dict[str, Any]],
    domain_groups: list[dict[str, Any]],
    thermal_groups: list[dict[str, Any]],
) -> dict[str, Any]:
    by_category = Counter(s["category"] for s in samples)
    by_source = Counter(s["source_type"] for s in samples)
    version_present = sum(1 for s in samples if s["formula_version"])
    fit_eligible = sum(1 for s in samples if s["fit_eligible"])
    holdout_eligible = sum(1 for s in samples if s["holdout_eligible"])
    ready_groups = sum(1 for g in groups if g["meets_threshold"])
    partitioned_groups = sum(1 for g in groups if g["actually_partitioned"])
    thermal_ready = sum(1 for g in thermal_groups if g["meets_threshold"])
    thermal_partitioned = sum(1 for g in thermal_groups if g["actually_partitioned"])
    domain_ready = sum(1 for d in domain_groups if d["meets_threshold"])
    domain_partitioned = sum(1 for d in domain_groups if d["actually_partitioned"])
    return {
        "validation_files_scanned": len(meta["validation_files"]),
        "seed_files_scanned": len(meta["seed_files"]),
        "raw_evaluation_records": len(records),
        "duplicate_records_collapsed": len(records) - len(samples),
        "independent_conditions": len(samples),
        "independent_by_category": dict(by_category),
        "independent_by_source": dict(by_source),
        "formula_version_present": version_present,
        "fit_eligible_samples": fit_eligible,
        "holdout_eligible_samples": holdout_eligible,
        "em_plus_measured_groups": len(groups),
        "thermal_groups": len(thermal_groups),
        "groups_meeting_20_and_5": ready_groups,
        "groups_with_partition_capacity": ready_groups,
        "groups_actually_partitioned": partitioned_groups,
        "thermal_groups_meeting_20_and_5": thermal_ready,
        "thermal_groups_with_partition_capacity": thermal_ready,
        "thermal_groups_actually_partitioned": thermal_partitioned,
        "domain_strata": len(domain_groups),
        "domain_strata_meeting_20_and_5": domain_ready,
        "domain_strata_with_partition_capacity": domain_ready,
        "domain_strata_actually_partitioned": domain_partitioned,
        "request_only_records": meta["request_only"],
        "no_run_projects": meta["no_run_projects"],
        "fit_performed": False,
        "calibrated_holdout_error": None,
    }


def build_markdown(payload: dict[str, Any]) -> str:
    summary = payload["summary"]
    samples = payload["samples"]
    groups = payload["groups"]
    domain_groups = payload["domain_groups"]
    thermal_groups = payload["thermal_groups"]
    errors = payload["errors"]
    missing_plan = payload["missing_plan"]
    meta = payload["meta"]
    anomalies = payload["anomalies"]

    lines: list[str] = []
    lines.append("# WPT9-C A0 只读校准诊断")
    lines.append("")
    lines.append("## 覆盖范围与结论")
    lines.append("")
    lines.append(
        f"- 只读输入：`{summary['validation_files_scanned']}` 个 `validation_*.json`，"
        f"`{summary['seed_files_scanned']}` 个 `seed_projects/*.json`（仅读取 `runs[]`）。"
    )
    lines.append(
        f"- 原始评估记录 `{summary['raw_evaluation_records']}` 条，按同一工况/同一 job 去重折叠 "
        f"`{summary['duplicate_records_collapsed']}` 条，得到独立工况 "
        f"`{summary['independent_conditions']}` 个："
        + "、".join(f"{k}={v}" for k, v in summary["independent_by_category"].items())
        + "。"
    )
    lines.append(
        f"- 划分资格（同公式版本+同可比指标+同适用域：合格独立≥20 且不重复候选留出≥5）："
        f"电磁/实测具备划分条件 `{summary['groups_with_partition_capacity']}`/"
        f"`{summary['em_plus_measured_groups']}` 组，已实际划分 "
        f"`{summary['groups_actually_partitioned']}` 组；热组具备条件 "
        f"`{summary['thermal_groups_with_partition_capacity']}`/`{summary['thermal_groups']}` 组，"
        f"已实际划分 `{summary['thermal_groups_actually_partitioned']}` 组（热组全部不可比）。"
    )
    lines.append(
        f"- 域分层具备划分条件 `{summary['domain_strata_with_partition_capacity']}`/"
        f"`{summary['domain_strata']}` 个域，已实际划分 `{summary['domain_strata_actually_partitioned']}` 个域。"
    )
    lines.append(
        f"- 单样本合格拟合（未按同版本/指标/域合并）`{summary['fit_eligible_samples']}`，"
        f"单样本合格留出候选 `{summary['holdout_eligible_samples']}`；记录到公式版本的样本 "
        f"`{summary['formula_version_present']}/{summary['independent_conditions']}`。"
    )
    lines.append(
        "- 结论：" + ("部分组满足数量条件，尚未实际划分。" if summary["groups_with_partition_capacity"]
                    else "数据不足。") + "A0 不拟合、不启用校准。"
    )
    if meta.get("no_run_projects"):
        no_runs = "、".join(f"`{x['file']}`/{x['project']}" for x in meta["no_run_projects"])
        lines.append(f"- 无 `runs[]` 的 seed 工程（不计入样本）：{no_runs}。")
    if meta.get("ignored_project_results"):
        ignored = "、".join(f"`{x['project']}`" for x in meta["ignored_project_results"])
        lines.append(f"- seed 工程顶层 `results` 未作为 run 样本计数：{ignored}。")
    if summary.get("request_only_records"):
        req = "、".join(f"`{x['file']}`" for x in summary["request_only_records"])
        lines.append(f"- 仅请求、无结果，未计入样本：{req}。")
    lines.append("")

    lines.append("## 分组达标表（电磁 + 实测）")
    lines.append("")
    lines.append(
        "| 组 | 来源 | 结构 | 侧别 | 独立 | 拟合合格(总) | 同版/同指标/同域合格 | 候选留出 | 具备划分条件 | 已实际划分 | 距20缺 | 距留出5缺 | 可对应误差 | 适用域摘要 |"
    )
    lines.append("|---|---|---|---|---:|---:|---|---:|---|:---:|---:|---:|---|---|")
    for idx, g in enumerate(groups, start=1):
        err = g["primary_error_summary"] or "无同次可比数据"
        qualified = "{}（{} / {}）".format(
            g["n_qualified"],
            g["qualified_formula_version"] or "—",
            g["qualified_metric"] or "—",
        )
        lines.append(
            "| G{:02d} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
                idx,
                md_escape(SOURCE_LABELS.get(g['source_type'], g['source_type'])),
                md_escape(g["structure"]),
                md_escape(SIDE_LABELS.get(g["side_scope"], g["side_scope"])),
                g["n_independent"],
                g["n_fit_eligible"],
                md_escape(qualified),
                g["n_holdout_candidates"],
                "是" if g["meets_threshold"] else "否",
                "是" if g["actually_partitioned"] else "否",
                g["need_more_to_20"] if g["category"] == "em_solver" else "—",
                g["need_more_holdout_to_5"] if g["category"] == "em_solver" else "—",
                md_escape(err),
                md_escape(g["domain_summary"]),
            )
        )
    lines.append("")
    lines.append(
        "注：阈值只取同一公式版本、同一可比指标、同一适用域（来源/结构/侧别/气隙/材料叠层/频率）的最大合格独立队列："
        "`同版/同指标/同域合格` 与 `候选留出` 均来自该队列，候选留出按独立样本 ID 去重。"
        "`具备划分条件` 仅表示样本数与候选池达到≥20合格且≥5候选留出；`已实际划分` 才表示已冻结实际训练/留出 ID，"
        "本次 A0 未做实际划分（全部为否）。不可用、跨版本、跨指标、跨域记录均不计入该队列。"
        "最低 20 个合格独立工况中应至少留出 5 个。"
    )
    lines.append("")

    lines.append("## 材料与气隙域分层（去重后）")
    lines.append("")
    lines.append(
        "| 域 | 来源 | 结构 | 侧别 | 气隙mm | 频率Hz | 材料/叠层域 | 独立 | 同版/同指标合格 | 候选留出 | 具备划分条件 | 已实际划分 | 覆盖判定 | 样本 |"
    )
    lines.append("|---|---|---|---|---:|---|---|---:|---|---:|---|:---:|---|---|")
    for d in domain_groups:
        qualified = "{}（{} / {}）".format(
            d["n_qualified"],
            d["qualified_formula_version"] or "—",
            d["qualified_metric"] or "—",
        )
        lines.append(
            "| {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
                d["domain_id"],
                md_escape(SOURCE_LABELS.get(d["source_type"], d["source_type"])),
                md_escape(d["structure"]),
                md_escape(SIDE_LABELS.get(d["side_scope"], d["side_scope"])),
                md_escape(d["gap_mm"]),
                md_escape(d["frequency_hz"]),
                md_escape(d["material_signature"]),
                d["n_independent"],
                md_escape(qualified),
                d["n_holdout_candidates"],
                "是" if d["meets_threshold"] else "否",
                "是" if d["actually_partitioned"] else "否",
                "仅验证" if d["category"] == "measured_only" else ("达标" if d["meets_threshold"] else "覆盖不足"),
                ", ".join(d["sample_ids"]),
            )
        )
    lines.append("")

    lines.append("## 分域误差与缺样（按版本、指标）")
    lines.append("")
    lines.append("偏差为解析值减参照值的均值。MAE 含零参照，MAPE 只计非零参照。仅计同次主参照，原始敏感性值不重复计入。")
    lines.append("缺版本只作诊断，补样须固定可核实版本；留出 5 个包含在 20 个内，缺口不相加。实测仅验证。— 表示无可比值或不适用，未拟合、未实际留出。")
    lines.append("")
    lines.append("| 域 | 版本 | 指标 | 独立 | 同次配对 | MAE | 偏差 | 相对 n | MAPE % | 合格 | 候选留出 | 缺至20 | 缺至5 | 校准后留出误差 |")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for domain in domain_groups:
        for row in domain["metric_diagnostics"]:
            cells = [domain["domain_id"], md_escape(row["formula_version"] or "缺失"), row["metric"]]
            cells.extend(fmt_num(row[k], 6) for k in (
                "n_independent", "n_paired", "mae", "bias", "n_relative", "mape_pct",
                "n_qualified", "n_holdout_candidates", "need_more_to_20",
                "need_more_holdout_to_5", "calibrated_holdout_error",
            ))
            lines.append("| " + " | ".join(cells) + " |")
    lines.append("")
    lines.append("## 逐独立工况去重与分类")
    lines.append("")
    lines.append("| 样本 | 类别 | 来源 | 结构/侧别 | 原始记录数 | 工况摘要 | 公式版本 | 问题分类 | 可对应误差 |")
    lines.append("|---|---|---|---|---:|---|---|---|---|")
    for s in samples:
        issue_txt = "、".join(ISSUE_LABELS.get(i, i) for i in s["issues"])
        extras = []
        if s["analytic_without_reference"]:
            extras.append("解析有但参照无:" + "/".join(s["analytic_without_reference"]))
        if s["observed_without_analytic"]:
            extras.append("参照有但解析无:" + "/".join(s["observed_without_analytic"]))
        if extras:
            issue_txt += "（" + "；".join(extras) + "）"
        if s["category"] == "thermal":
            err_txt = "N/A（热目标无解析温度对应）"
        elif s["paired_errors"]:
            parts = []
            for e in s["paired_errors"]:
                if e.get("primary"):
                    value = (f"{e['rel_error_pct']:+.2f}%" if e["rel_error_pct"] is not None
                             else f"绝对误差 {e['abs_error']:.6g}")
                    parts.append(f"{e['metric']} {value}")
            err_txt = "；".join(parts) + "（仅诊断，不拟合）" if parts else "N/A"
        else:
            err_txt = "N/A（无同次可比数据）"
        prov_files = ",".join(sorted({p["file"] for p in s["provenance"]}))
        cat_label = {
            "em_solver": "电磁求解",
            "measured_only": "实测只验证",
            "thermal": "热/不可比",
        }.get(s["category"], s["category"])
        lines.append(
            "| {} | {} | {} | {}/{} | {} | {} | {} | {} | {} |".format(
                s["sample_id"],
                cat_label,
                md_escape(prov_files),
                md_escape(s["structure"]),
                md_escape(SIDE_LABELS.get(s["side_scope"], s["side_scope"])),
                s["raw_record_count"],
                md_escape(domain_compact(s["condition"])),
                md_escape(s["formula_version"] or "缺失"),
                md_escape(issue_txt),
                md_escape(err_txt),
            )
        )
    lines.append("")

    lines.append("## 可对应误差（仅诊断，不用于训练/拟合）")
    lines.append("")
    lines.append(
        "只有解析值与同一工况的目标同时存在且数值可对应时才计算；`solver_raw` 仅作最终值与原始值的敏感性对照。"
    )
    lines.append("")
    lines.append("| 样本 | 状态 | 指标 | 当时解析值 | 参照值 | 参照类型 | 绝对误差 | 相对误差% | 用途 |")
    lines.append("|---|---|---|---:|---:|---|---:|---:|---|")
    for e in errors:
        s = next(x for x in samples if x["sample_id"] == e["sample_id"])
        status = "实测只验证" if s["category"] == "measured_only" else md_escape(s["formula_version"] or "缺公式版本")
        purpose = "实测验证；不训练" if s["category"] == "measured_only" else (
            "同次配对，仅诊断" if e.get("primary") else "原始值敏感性，仅诊断"
        )
        lines.append(
            "| {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
                e["sample_id"],
                status,
                e["metric"],
                fmt_num(e["analytic"], 6),
                fmt_num(e["reference"], 6),
                e["reference_kind"],
                fmt_num(e["abs_error"], 6),
                f"{e['rel_error_pct']:+.2f}" if e["rel_error_pct"] is not None else "—",
                purpose,
            )
        )
    lines.append("")

    lines.append("## 缺样清单（按主要分组）")
    lines.append("")
    lines.append("| 组 | 独立/总拟合/同域同版合格 | 候选留出 | 具备划分条件 | 已实际划分 | 补至合格20 | 补至候选留出5 | 证据缺口 | 建议补样/证据 |")
    lines.append("|---|---:|---:|---|---|---:|---:|---|---|")
    for idx, item in enumerate(missing_plan, start=1):
        g = item["group"]
        lines.append(
            "| G{:02d} | {}/{}/{} | {} | {} | {} | {} | {} | {} | {} |".format(
                idx,
                g["n_independent"],
                g["n_fit_eligible"],
                g["n_qualified"],
                g["n_holdout_candidates"],
                "是" if g["meets_threshold"] else "否",
                "是" if g["actually_partitioned"] else "否",
                g["need_more_to_20"] if g["category"] == "em_solver" else "—",
                g["need_more_holdout_to_5"] if g["category"] == "em_solver" else "—",
                md_escape(item["evidence_gap"]),
                md_escape(item["action"]),
            )
        )
    lines.append("")

    lines.append("## 热记录与不可比项")
    lines.append("")
    lines.append("| 组 | 来源 | 结构 | 侧别 | 独立工况 | 问题 | 说明 |")
    lines.append("|---|---|---|---|---:|---|---|")
    for idx, g in enumerate(thermal_groups, start=1):
        lines.append(
            "| T{:02d} | {} | {} | {} | {} | 不可比 | 热/等效记录无当时解析温度目标；不进入电磁 L/L2/M/k 校准 |".format(
                idx,
                md_escape(SOURCE_LABELS.get(g["source_type"], g["source_type"])),
                md_escape(g["structure"]),
                md_escape(SIDE_LABELS.get(g["side_scope"], g["side_scope"])),
                g["n_independent"],
            )
        )
    lines.append("")

    lines.append("## 异常与限制")
    lines.append("")
    for anomaly in anomalies:
        sid = f"[{anomaly['sample_id']}] " if anomaly.get("sample_id") else ""
        lines.append(f"- {sid}{anomaly['kind']}: {anomaly['detail']}")
    lines.append("- 代码指纹不替代公式版本。单侧样本仅核对 L，实测仅供验证；同一工况不得跨训练和留出。")
    lines.append("- 未证实收敛、证据冲突或未定稿的工程记录不纳入合格队列。热记录与电磁误差分开。")
    lines.append("")
    lines.append("## 实跑命令")
    lines.append("")
    lines.append("```powershell")
    lines.append("python -B -X utf8 audit_calibration.py")
    lines.append("```")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description="A0 read-only calibration audit")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of Markdown")
    args = parser.parse_args()

    records: list[dict[str, Any]] = []
    meta = extract_validation_files(records)
    extract_seed_runs(records, meta)
    assign_condition_keys(records)
    samples = build_independent_samples(records, meta)
    classify_samples(samples)
    groups, domain_groups, thermal_groups = group_samples(samples)
    summary = build_summary(records, samples, meta, groups, domain_groups, thermal_groups)
    errors = [
        {**e, "sample_id": s["sample_id"], "source_type": s["source_type"], "category": s["category"]}
        for s in samples for e in s["paired_errors"]
    ]
    missing_plan = build_missing_plan(groups)

    payload = {
        "summary": summary,
        "meta": meta,
        "groups": groups,
        "domain_groups": domain_groups,
        "thermal_groups": thermal_groups,
        "samples": samples,
        "errors": errors,
        "missing_plan": missing_plan,
        "anomalies": meta["anomalies"],
    }
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(build_markdown(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
