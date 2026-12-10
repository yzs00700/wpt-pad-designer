# -*- coding: utf-8 -*-
"""Assemble the WPT Pad V1.0.1 patch package from a PyInstaller onedir build.

Usage:
    python tools/package_v101.py

Inputs:
    dist_v101/WPT Pad/        PyInstaller onedir build
    <repo>/...                 runtime sources and docs

Outputs:
    dist/WPT Pad V1.0.1/       release directory
    dist/WPT-Pad-V1.0.1-win64.zip
    dist/WPT-Pad-V1.0.1-win64.zip.sha256
"""
from __future__ import annotations

import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
BUILD = HERE / "dist_v101" / "WPT Pad"
OUT = HERE / "dist" / "WPT Pad V1.0.1"
ZIP = HERE / "dist" / "WPT-Pad-V1.0.1-win64.zip"
SIDECAR = HERE / "dist" / "WPT-Pad-V1.0.1-win64.zip.sha256"

RUNTIME_FILES = (
    "wpt-pad-designer.html",
    "wpt_bridge.py",
    "wpt_2d_worker.py",
    "wpt_3d_worker.py",
    "wpt_thermal_worker.py",
    "wpt_bridge_3d.py",
    "wpt_bridge_3d_ddq.py",
    "wpt_contract.py",
    "wpt_find_aedt.py",
    "wpt_icepak_thermal.py",
    "wpt_projects.py",
    "wpt_thermal_spec.py",
    "wpt_structure.py",
    "materials.json",
    "smoke_2d_request.json",
    "LICENSE",
)

README_PATCH = """# WPT Pad 2026 R1 · Windows 绿色版（V1.0.1 补丁）

构建日期：2026-12-10  
版本：V1.0.1（内部测试补丁；产品版本仍为 2026 R1）  
适用：Windows 10/11 x64。主窗口使用系统 WebView2 运行时（Win10/11 通常已自带）；若缺失，启动器会改用系统浏览器打开页面（该回退路径本机未实测）。

> 本包是内部测试版，不是正式签核工具。页面中的解析计算、2D/3D 电磁和 Icepak 温度结果都必须由工程师复核；温度场目前仍是筛查值，不能替代样机热测试。
>
> 支持 **ANSYS AEDT 2025 R2**（Maxwell / Icepak / PyAEDT）。未安装 AEDT 也能进入主窗口使用**本地解析计算**；2D/3D/热仿真需要 AEDT。

## V1.0.1 补丁内容

- **修复误判**：未安装铝板时，涡流损耗不再按空气电导率计算，避免效率、电压比、表面温度被放大到非物理值。
- **线圈级判定**：单侧 TX/RX 与裸线圈 / 线圈+磁板只做线圈级判定；效率、电压比、电流密度、铝板温度等系统项不参与“不合格”。
- **判定胶囊**：状态胶囊移到 01 标题行右侧，显示“不合格 N 项 / 未验证 N 项待补”。
- **参数整理**：04 与 4.1 去重；统一“解析电流 / 设计电流 / 设计电流密度”等标签。
- **系统边界**：明确 DC 母线是逆变输入；高频基波由母线 × 调制度计算；负载电压常用 12/24/48/96 V，可自定义。
- **利兹线**：5.6 显示按股数、单丝直径和填充率估算的成品外径。
- **结构分类**：单线圈 / 线性阵列 / 特定耦合结构为 2026 R2 预留；阵列、DD、DDQ 入口仍锁定，不能新建求解。

## 1. 快速开始
"""

CHANGELOG_PATCH = """# Changelog

## V1.0.1 · 2026-12-10（补丁，2026 R1）

### 修复

- 未安装铝板时，铝板涡流损耗错误地按空气电导率 `1e-9 S/m` 计算，损失被放大 1.88 亿倍；现仅在 `aluOn && sigma > 1e3` 时计算。
- 单侧 TX/RX 模型不再用无 RX 的解析值判 A06 线圈效率、A10 电压比；A11 电流密度改为系统级项。
- 未安装铝板/散热器时，A09 表面温度不再判定；温度 > 500 °C 时标 `NOT_VERIFIED`，不把非物理值当 FAIL。
- 总判定新增“线圈级判定”说明：系统项未建模时，不参与“不合格”。

### 变更

- “不合格 N 项”胶囊移到 01 标题行右侧、紧邻收纳箭头；颜色随状态。
- 03 系统工作点与 04 线圈电气去重；4.1 只保留 L / Q / 工作电流 / 平均匝长。
- 统一标签：解析电流（TX 端口）、设计电流密度、选用股数；单侧 04 设计电流按建模侧显示。
- 系统边界：DC 母线是逆变输入；高频基波由母线 × 调制度计算；负载电压提供 12/24/48/96 V 常用值。
- 5.6 利兹线选型新增估算成品外径（股数 × 单丝直径 + 填充率）。
- 取消“计入 3D 引线修正”一行的“备注”折叠标签。

### 边界

- 结构分类中的线性阵列、DD、DDQ 仍锁定，属于 2026 R2 开发内容；V1.0.1 不提供新建求解。
- 热签核仍为 `NOT_VERIFIED`；2–3 s 热启动目标仍未达成（按 3–4 s 接受）。

## 2026 R1 · 项目与工程文件两级管理（2026-12-10 构建）
"""

KNOWN_PATCH = """# 已知问题与证据边界（V1.0.1 内部测试）

> V1.0.1 补丁：结构分类中的线性阵列、DD、DDQ 为 2026 R2 预留，入口锁定；不能新建 3D 求解。V1.0.1 只修复判定与参数显示，不改变求解器。

本文件随包发布。所有条目按当前证据状态记录，不用“代码已写”代替实测。
"""


def copy_runtime():
    if not BUILD.is_dir():
        raise SystemExit(f"build directory not found: {BUILD}")
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(BUILD, OUT)
    for name in RUNTIME_FILES:
        src = HERE / name
        if not src.is_file():
            src = HERE / "dist" / "WPT Pad" / name
        if not src.is_file():
            raise SystemExit(f"missing runtime file: {src}")
        shutil.copy2(src, OUT / name)
    for name in ("brand", "seed_projects"):
        src = HERE / name
        if not src.is_dir():
            raise SystemExit(f"missing runtime directory: {src}")
        shutil.copytree(src, OUT / name)
    shutil.copy2(HERE / "tools" / "verify_release.ps1", OUT / "verify_release.ps1")


def patch_docs():
    # README: replace the header up to the "1. 快速开始" heading
    base_readme = (HERE / "dist" / "WPT Pad" / "README.md").read_text(encoding="utf-8")
    marker = "## 1. 快速开始"
    tail = base_readme.split(marker, 1)[1] if marker in base_readme else base_readme
    (OUT / "README.md").write_text(README_PATCH + tail, encoding="utf-8", newline="\n")

    base_changelog = (HERE / "dist" / "WPT Pad" / "CHANGELOG.md").read_text(encoding="utf-8")
    marker = "## 2026 R1 · 项目与工程文件两级管理"
    tail = base_changelog.split(marker, 1)[1] if marker in base_changelog else base_changelog
    (OUT / "CHANGELOG.md").write_text(CHANGELOG_PATCH + tail, encoding="utf-8", newline="\n")

    base_known = (HERE / "dist" / "WPT Pad" / "KNOWN_ISSUES.md").read_text(encoding="utf-8")
    marker = "本文件随包发布。"
    tail = base_known.split(marker, 1)[1] if marker in base_known else base_known
    (OUT / "KNOWN_ISSUES.md").write_text(KNOWN_PATCH + tail, encoding="utf-8", newline="\n")


def write_sums():
    files = sorted(
        (p for p in OUT.rglob("*") if p.is_file() and p.name != "SHA256SUMS.txt"),
        key=lambda p: p.relative_to(OUT).as_posix(),
    )
    lines = []
    for path in files:
        rel = path.relative_to(OUT).as_posix()
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{digest}  {rel}")
    (OUT / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return len(lines)


def make_zip():
    if ZIP.exists():
        ZIP.unlink()
    root = "WPT Pad"
    with zipfile.ZipFile(ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for directory in sorted(p for p in OUT.rglob("*") if p.is_dir()):
            arc = Path(root) / directory.relative_to(OUT).as_posix()
            info = zipfile.ZipInfo(arc.as_posix() + "/")
            info.external_attr = (0o40775 << 16) | 0x10
            z.writestr(info, b"")
        for path in sorted(p for p in OUT.rglob("*") if p.is_file()):
            arc = Path(root) / path.relative_to(OUT).as_posix()
            z.write(path, arc.as_posix(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
    digest = hashlib.sha256(ZIP.read_bytes()).hexdigest()
    SIDECAR.write_text(f"{digest}  {ZIP.name}\n", encoding="utf-8", newline="\n")
    with zipfile.ZipFile(ZIP) as z:
        count = sum(1 for n in z.namelist() if not n.endswith("/"))
    return digest, ZIP.stat().st_size, count


def main():
    copy_runtime()
    patch_docs()
    n_sums = write_sums()
    digest, size, count = make_zip()
    print(f"OUT   {OUT}")
    print(f"FILES {count}")
    print(f"SUMS  {n_sums}")
    print(f"ZIP   {ZIP}")
    print(f"SIZE  {size}")
    print(f"SHA256 {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
