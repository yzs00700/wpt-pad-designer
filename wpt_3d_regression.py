# -*- coding: utf-8 -*-
"""WPT 3D Maxwell 回归 / 复现脚本.

用法：
  python wpt_3d_regression.py --check
      核对存档的基线、数值、收敛证据和工程保存标志。
  python wpt_3d_regression.py --run circular|dd|sq|rect
      调用 AEDT Maxwell 3D 重算并覆盖对应 JSON。

注意：
  * DD 目前没有 2D 真模型基线，只做 3D 数值回归，另列收敛证据；
    不能把解析或 2D 轴对称结果当成 DD 的 3D 结果。
  * 圆形 3D 与 2D FEM 的对比容差为 L ±15%、k ±0.05。
  * 方形/矩形没有 2D 轴对称基线，只与历史解析值（含周长修正）做筛查级对比，
    容差 L ±25%、k ±0.15；历史值不代表当前页面公式或 3D 签核值。
"""
import argparse
import json
import math
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

CASES = {
    "circular": {
        "shape": "circ", "OD": 250, "ID": 120, "N": 12, "gap": 30,
        "freq": 85000, "tf": 3, "ta": 3, "Dfer": 300, "Dalu": 291,
        "ins": 0.25, "tim": 0.5, "ferMu": 3300, "aluSig": 3.55e7,
        "coilH": 4,
    },
    "dd": {
        "shape": "dd", "ddType": "dd", "ddL": 495, "ddW": 275, "N": 12,
        "gap": 30, "freq": 85000, "tf": 3, "ta": 3,
        "Dfer": 323, "DferL": 543, "Dalu": 313, "DaluL": 533,
        "ins": 0.25, "tim": 0.5, "ferMu": 3300, "aluSig": 3.55e7,
        "coilH": 4,
    },
    "sq": {
        "shape": "sq", "geomLout": 300, "geomWout": 300,
        "geomLin": 180, "geomWin": 180, "N": 12, "gap": 30,
        "freq": 85000, "tf": 3, "ta": 3,
        "Dfer": 360, "DferL": 360, "Dalu": 349, "DaluL": 349,
        "ins": 0.25, "tim": 0.5, "ferMu": 3300, "aluSig": 3.55e7,
        "coilH": 4,
    },
    "rect": {
        "shape": "rect", "geomLout": 400, "geomWout": 300,
        "geomLin": 240, "geomWin": 160, "N": 12, "gap": 30,
        "freq": 85000, "tf": 3, "ta": 3,
        "Dfer": 360, "DferL": 460, "Dalu": 349, "DaluL": 446,
        "ins": 0.25, "tim": 0.5, "ferMu": 3300, "aluSig": 3.55e7,
        "coilH": 4,
    },
}

FILES = {
    "circular": os.path.join(HERE, "validation_3d_circular.json"),
    "dd": os.path.join(HERE, "validation_3d_dd.json"),
    "sq": os.path.join(HERE, "validation_3d_sq.json"),
    "rect": os.path.join(HERE, "validation_3d_rect.json"),
}

# 2D Maxwell 轴对称基线（validation_results.json 的 base 工况）
for _case in CASES.values():
    _case.setdefault("exportImages", 0)   # 回归只要 L/M/k，无图形会话，避免弹 AEDT 窗口

FEM2D = {"L": 72.62, "M": 51.31, "k": 0.7066}

# 方形/矩形：历史页面解析（当时含周长修正）筛查基线，不是 3D/2D FEM 签核值
ANALYTIC = {
    "sq": {"L": 162.61, "M": 115.47, "k": 0.7101},
    "rect": {"L": 198.99, "M": 154.44, "k": 0.7761},
}


def _sha256_file(path):
    import hashlib
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            h.update(f.read())
    except Exception:
        return ""
    return h.hexdigest()


def _code_hash():
    import hashlib
    h = hashlib.sha256()
    for n in ("wpt_bridge_3d.py", "wpt_3d_worker.py"):
        p = os.path.join(HERE, n)
        if os.path.exists(p):
            with open(p, "rb") as f:
                h.update(f.read())
    return h.hexdigest()


def _input_hash(name):
    import hashlib
    import json
    payload = json.dumps(CASES.get(name, {}), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _func_src(name):
    p = os.path.join(HERE, "wpt_bridge_3d.py")
    try:
        src = open(p, "r", encoding="utf-8").read()
    except Exception:
        return ""
    i = src.find("def %s(" % name)
    if i < 0:
        return ""
    j = src.find("\ndef ", i + 1)
    return src[i:j if j > 0 else len(src)]


def run_case(name):
    code_sha = _code_hash()
    from wpt_bridge_3d import build_and_solve_3d
    q = dict(CASES[name])
    print("[3D] running %s ..." % name, flush=True)
    r = build_and_solve_3d(q)
    r["code_sha256"] = code_sha
    r["input_sha256"] = _input_hash(name)
    with open(FILES[name], "w", encoding="utf-8") as f:
        json.dump(r, f, ensure_ascii=False, indent=2)
    print("[3D] %s done in %.1fs: L=%s M=%s k=%s" %
          (name, r.get("seconds", 0), r.get("L"), r.get("M"), r.get("k")), flush=True)
    return r


def _num(v):
    if type(v) in (int, float):
        try:
            return float(v) if math.isfinite(v) else None
        except OverflowError:
            pass
    return None


def _echo_matches(name, params):
    """Check the solver echo, not just the hash of the original request."""
    if not isinstance(params, dict) or params.get("side") != "both" or params.get("rxSplit", False) is not False:
        return False
    for key, expected in CASES[name].items():
        if key == "exportImages":
            continue
        # Direct DD only records frequency in the saved Setup1. Circular
        # records effective wire height/diameter rather than input coilH.
        if name == "dd" and key == "freq" and key not in params:
            continue
        if name == "circular" and key == "coilH" and key not in params:
            key = "wireD"
        actual = params.get(key)
        if isinstance(expected, str):
            if actual != expected:
                return False
        elif _num(actual) != expected:
            return False
    return True


def _linked_ratio_ok(L, M, k):
    # Only these same-spec baselines use mean self-inductance. Both
    # inductances round to 0.01 uH and the ratio rounds to 0.0001.
    return (L is not None and M is not None and k is not None
            and L > 0.005 and M > 0 and 0 < k < 1
            and (k - 0.00005) * (L - 0.005) <= M + 0.005
            and (k + 0.00005) * (L + 0.005) >= M - 0.005)


def _evidence_flags(record, name):
    quality = record.get("solve_quality")
    quality = quality if isinstance(quality, dict) else {}
    audit = record.get("audit")
    terminal = record.get("terminal_evidence")
    status = quality.get("status")
    converged = quality.get("converged")
    status_ok = status == "Normal Completion"
    passes, limit = quality.get("passes"), quality.get("max_passes")
    valid_counts = type(passes) is int and type(limit) is int and 0 < passes <= limit
    # DD accepts final-pass convergence only with the solver profile reference.
    # Other paths still infer convergence from stopping before their pass limit.
    if name == "dd":
        digest = quality.get("profile_sha256")
        filename = quality.get("profile_file")
        basis_ok = (quality.get("convergence_source") == "Maxwell profile"
                    and isinstance(digest, str) and bool(re.fullmatch(r"[0-9a-f]{64}", digest))
                    and isinstance(filename, str) and filename.endswith(".profile")
                    and len(filename) > len(".profile"))
    else:
        basis_ok = valid_counts and passes < limit
    if status_ok and converged is True and valid_counts and basis_ok:
        convergence_status = "PASS"
    elif converged is False:
        convergence_status = "FAIL"
    else:
        convergence_status = "NOT_VERIFIED"
    if not isinstance(audit, dict) or "project_saved" not in audit:
        archive_status = "NOT_VERIFIED"
    elif audit.get("project_saved") is True:
        archive_status = "PASS"
    elif audit.get("project_saved") is False:
        archive_status = "FAIL"
    else:
        archive_status = "NOT_VERIFIED"
    return {
        "quality": quality, "status": status, "status_ok": status_ok,
        "converged": converged, "convergence_status": convergence_status,
        "convergence_ok": convergence_status == "PASS",
        "project_saved": audit.get("project_saved") if isinstance(audit, dict) else None,
        "archive_status": archive_status, "archive_ok": archive_status == "PASS",
        "terminal_present": isinstance(terminal, dict),
        "terminal_verified": isinstance(terminal, dict) and terminal.get("terminal_verified") is True,
    }


def check(files=None, report_path=None):
    file_map = FILES if files is None else files
    lines = ["# WPT 3D Maxwell 回归报告", "",
             "数据来源：AEDT 2025 R2 Maxwell 3D 涡流场；单位 mm / µH。", ""]
    static_ok = True
    baseline_ok = True
    numeric_ok = True
    convergence_ok = True
    archive_ok = True
    terminal_present_count = 0
    terminal_verified_count = 0

    # 静态检查：P0 变量必须存在（代码漂移即失败）
    dd_src = _func_src("build_and_solve_dd_3d")
    rect_src = _func_src("build_and_solve_rect_3d")
    static = [
        ("DD 构建器含 WIRE_D 赋值", "WIRE_D =" in dd_src),
        ("DD 构建器初始化 alu_tx/alu_rx", "alu_tx = alu_rx = None" in dd_src),
        ("矩形构建器初始化 alu_tx/alu_rx", "alu_tx = alu_rx = None" in rect_src),
    ]
    for label, ok in static:
        lines.append("- %s %s" % ("✅" if ok else "❌", label))
        static_ok = static_ok and ok
    lines.append("")

    for name in ("circular", "dd", "sq", "rect"):
        path = os.fspath(file_map[name])
        lines.append("## %s" % name)
        if not os.path.exists(path):
            lines.append("- ❌ 缺少 `%s`，请先运行 `--run %s`。" % (os.path.basename(path), name))
            baseline_ok = False
            numeric_ok = False
            convergence_ok = False
            archive_ok = False
            lines.append("")
            continue
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        flags = _evidence_flags(d, name)
        quality = flags["quality"]
        terminal_present_count += int(flags["terminal_present"])
        terminal_verified_count += int(flags["terminal_verified"])

        # 求解正常结束、自适应收敛、工程归档、端子证据分别呈现。
        lines.append("- 求解状态：%s（%s）" % (
            flags["status"] or "无状态",
            "正常结束" if flags["status_ok"] else "NOT_VERIFIED"))
        lines.append("- 收敛证据：%s（converged=%r；自适应 %s/%s）" % (
            flags["convergence_status"], flags["converged"],
            quality.get("passes", "—"), quality.get("max_passes", "—")))
        if name == "dd":
            lines.append("- DD 收敛依据为作业 profile。此处检查归档引用格式，原始文件须另行核对。")
        else:
            lines.append("- 此项按正常结束且自适应次数小于上限推断收敛，原始 profile 须另行核对。")
        lines.append("- 工程归档：%s（audit.project_saved=%r）" % (
            flags["archive_status"], flags["project_saved"]))
        if flags["terminal_present"]:
            lines.append("- 端子证据：PRESENT（terminal_verified=%r；仅报告，不替代实测核准）" %
                         flags["terminal_verified"])
        else:
            lines.append("- 端子证据：ABSENT（保持 NOT_VERIFIED；不得据此宣称端子已核准）")
        convergence_ok = convergence_ok and flags["convergence_ok"]
        archive_ok = archive_ok and flags["archive_ok"]
        base_hash = d.get("code_sha256")
        if not base_hash:
            lines.append("- ❌ 基线缺少 code_sha256（旧格式）：无法判断是否过期，请 `--run %s` 重算" % name)
            baseline_ok = False
        elif base_hash != _code_hash():
            lines.append("- ❌ STALE：代码已变更，基线过期；请 `--run %s` 重算" % name)
            baseline_ok = False
        else:
            lines.append("- ✅ 代码哈希与基线一致")
        if d.get("input_sha256") != _input_hash(name):
            lines.append("- ❌ STALE：回归工况参数已变更；请 `--run %s` 重算" % name)
            baseline_ok = False
        else:
            lines.append("- ✅ 工况参数与基线一致")
        L = _num(d.get("L"))
        M = _num(d.get("M"))
        k = _num(d.get("k"))
        Lraw = _num(d.get("L_raw"))
        Mraw = _num(d.get("M_raw"))
        sec = _num(d.get("seconds"))
        checks = []
        checks.append(("两侧联动及回传工况与请求一致", _echo_matches(name, d.get("params"))))
        if name == "dd":
            lines.append("- DD 未回传频率时，须另查保存工程 Setup1 的频率。")
        checks.append(("同规格 k 与 M/L 在输出舍入范围内一致", _linked_ratio_ok(L, M, k)))
        checks.append(("原始互感与输出互感相同，原始 k 与 M_raw/L_raw 一致",
                       Mraw == M and _linked_ratio_ok(Lraw, Mraw, _num(d.get("k_raw")))))
        checks.append(("L 有限且 > 0", L is not None and L > 0))
        checks.append(("M 有限且 > 0", M is not None and M > 0))
        checks.append(("k 在 (0,1)", k is not None and 0 < k < 1))
        checks.append(("M ≤ L", M is not None and L is not None and M <= L * 1.0001))
        checks.append(("L 与 raw 同量级", L is not None and Lraw is not None and Lraw > 0 and 0.5 < L / Lraw < 1.5))
        if name == "circular":
            dL = 100 * (L - FEM2D["L"]) / FEM2D["L"] if L else None
            dk = (k - FEM2D["k"]) if k else None
            checks.append(("3D vs 2D L 偏差 ≤15%", dL is not None and abs(dL) <= 15.0))
            checks.append(("3D vs 2D k 偏差 ≤0.05", dk is not None and abs(dk) <= 0.05))
        elif name in ("sq", "rect"):
            a = ANALYTIC[name]
            dL = 100 * (L - a["L"]) / a["L"] if L else None
            dk = (k - a["k"]) if k else None
            # 方形/矩形解析式只是筛查基线（无 2D 轴对称基线），20% 左右偏差属已知模型差异；
            # 这里用 25% / 0.15 防“量级错误”，真实签核以 3D/实测为准。
            checks.append(("3D vs 历史解析（周长修正）L 偏差 ≤25%",
                           dL is not None and abs(dL) <= 25.0))
            checks.append(("3D vs 历史解析（周长修正）k 偏差 ≤0.15",
                           dk is not None and abs(dk) <= 0.15))
        case_numeric_ok = True
        for label, ok in checks:
            lines.append("- %s %s" % ("✅" if ok else "❌", label))
            case_numeric_ok = case_numeric_ok and ok
        numeric_ok = numeric_ok and case_numeric_ok
        lines.append("- 数值：L %s µH（raw %s）、M %s µH、k %s；求解 %s s" %
                     tuple(fmt % v if v is not None else "—" for fmt, v in (
                         ("%.2f", L), ("%.2f", Lraw), ("%.2f", M), ("%.4f", k), ("%.1f", sec))))
        if name == "circular" and L and k:
            lines.append("- 与 2D FEM（base）：L %+.1f%%、k %+.4f" %
                         (100 * (L - FEM2D["L"]) / FEM2D["L"], k - FEM2D["k"]))
        if name in ("sq", "rect") and L and k:
            a = ANALYTIC[name]
            lines.append("- 与历史解析（当时含周长修正，非当前页面重算）：L %+.1f%%、k %+.4f；解析仅为筛查基线" %
                         (100 * (L - a["L"]) / a["L"], k - a["k"]))
        if name == "dd":
            lines.append("- 说明：DD 无 2D 真模型基线，本项只做 3D 数值回归，另列收敛证据；"
                         "解析或 2D 轴对称结果不能替代 DD 3D。")
            lines.append("- DD 外边界适用性：NOT_VERIFIED。端子位于区域边界，结果对辐射边界范围敏感；"
                         "数值回归通过不表明边界设置正确。")
        if name in ("sq", "rect"):
            lines.append("- 说明：方形/矩形没有 2D 轴对称基线；本项只验证 3D 数值合法性与"
                         "解析筛查同量级，磁板整块未建拼缝，不能据此单独签核。")
        if d.get("note"):
            lines.append("- 备注：%s" % d["note"])
        lines.append("")

    all_ok = static_ok and baseline_ok and numeric_ok and convergence_ok and archive_ok
    lines.append("## 结论")
    lines.append("- 回归门禁：%s" % ("PASS" if all_ok else "FAIL"))
    lines.append("- 数值回归：%s" % ("PASS" if numeric_ok else "FAIL"))
    lines.append("- 代码/输入基线：%s" % ("PASS" if baseline_ok else "FAIL"))
    lines.append("- 收敛证据：%s" % ("PASS" if convergence_ok else "FAIL/NOT_VERIFIED"))
    lines.append("- 工程归档：%s" % ("PASS" if archive_ok else "FAIL/NOT_VERIFIED"))
    lines.append("- 端子证据：PRESENT %d/4，terminal_verified %d/4；缺失或未核验不会自动变为通过。" %
                 (terminal_present_count, terminal_verified_count))
    lines.append("- 注意：回归门禁通过仅覆盖静态检查、代码/输入基线、数值合法性/容差、"
                 "求解正常结束与收敛证据、工程归档；不代表端子实测、样品合格或全部工况收敛。")
    report = "\n".join(lines) + "\n"
    out = os.fspath(report_path) if report_path is not None else os.path.join(HERE, "regression_3d_report.md")
    with open(out, "w", encoding="utf-8") as f:
        f.write(report)
    print(report)
    print("written %s" % out)
    return 0 if all_ok else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", choices=["circular", "dd", "sq", "rect"],
                    help="调用 AEDT 重算指定 3D 工况")
    ap.add_argument("--check", action="store_true", help="只做回归检查")
    args = ap.parse_args()
    if args.run:
        run_case(args.run)
    if args.check or not args.run:
        return check()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
