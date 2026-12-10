# -*- coding: utf-8 -*-
"""Assemble the WPT Pad V1.0.2 package from a PyInstaller onedir build."""
from __future__ import annotations

import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
VERSION = "1.0.2"
BUILD = HERE / "dist_v102" / "WPT Pad"
OUT = HERE / "dist" / f"WPT Pad V{VERSION}"
ZIP = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip"
SIDECAR = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip.sha256"
PREV_README = HERE / "dist" / "WPT Pad V1.0.1" / "README.md"
PREV_CHANGELOG = HERE / "dist" / "WPT Pad V1.0.1" / "CHANGELOG.md"
PREV_KNOWN = HERE / "dist" / "WPT Pad V1.0.1" / "KNOWN_ISSUES.md"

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

README_SECTION = """## V1.0.2 补丁内容

- **右侧参数全量审计**：04 线圈电气拆为 4.1 绕组与工作点 / 4.2 利兹线与铜截面 / 4.3 电阻与损耗 / 4.4 磁场与 EMC。
- **去重**：04 补偿电容移入 05；选用股数并入利兹线规格；自感区分为“解析自感 L”与 09“3D 自感 L”。
- **对齐统一**：05 补偿失谐、09 计算仿真改为左标签 / 右数值，与 03/04/06/07 一致。
- **未安装层**：07 铝板/导热/外壳尺寸显示“未安装”；06 铝损、散热方式同步，不再出现 0.01 mm 假尺寸。
- **09 Bmax 工作点**：按建模侧电流显示（单侧 TX 不再误用 RX 最大电流）。
- **保留 V1.0.1 全部修复**：铝板涡流误算、单侧/线圈级判定、判定胶囊、DC 母线/负载电压提示、利兹线估算外径。

"""

CHANGELOG_SECTION = """## V1.0.2 · 2026-12-10（右侧参数面板审计）

### 变更

- 04 线圈电气分为 4.1 绕组与工作点、4.2 利兹线与铜截面、4.3 电阻与损耗、4.4 磁场与 EMC 四组；取消平铺 26 行。
- 04 删除与 05 重复的“补偿电容”；删除与“利兹线规格”重复的“选用股数”；“自感 L”改为“解析自感 L”，与 09“3D 自感 L”区分。
- 05 补偿失谐、09 计算仿真去掉 `tbl multi` 居中样式，统一为左标签 / 右数值。
- 07 未安装的铝板/导热/外壳尺寸改为“未安装”，不再显示 0.01/0.00/0.0 mm 假尺寸；06 铝损与散热方式同步。
- 09 磁板 Bmax 工作点电流按 `side=tx/rx/both` 取建模侧电流，单侧 TX 不再显示 RX 4.6 A。
- 01 解析预筛：单侧模型系统电压/温升/效率标“不适用（单侧）”，电流密度按建模侧显示，删除重复的“候选电流密度”。
- 新增右侧面板回归：`tests/test_wpt_right_panel.py`（分组、去重、对齐、利兹线外径、备注清理）。

### 边界

- 阵列、DD、DDQ 仍锁定，属于 2026 R2；V1.0.2 不提供新建求解。
- 热签核仍 `NOT_VERIFIED`。

"""

KNOWN_SECTION = """# 已知问题与证据边界（V1.0.2 内部测试）

> V1.0.2：右侧参数面板已做分类/去重/对齐审计；结构分类中的线性阵列、DD、DDQ 仍为 2026 R2 预留并锁定。V1.0.2 只改判定与显示，不改变求解器。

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
    readme = PREV_README.read_text(encoding="utf-8")
    readme = readme.replace("（V1.0.1 补丁）", "（V1.0.2 补丁）", 1)
    readme = readme.replace("版本：V1.0.1", "版本：V1.0.2", 1)
    marker = "## V1.0.1 补丁内容"
    if marker not in readme:
        raise SystemExit("README marker not found")
    readme = readme.replace(marker, README_SECTION + marker, 1)
    (OUT / "README.md").write_text(readme, encoding="utf-8", newline="\n")

    changelog = PREV_CHANGELOG.read_text(encoding="utf-8")
    if changelog.startswith("# Changelog"):
        changelog = changelog.split("# Changelog", 1)[1].lstrip("\n")
    (OUT / "CHANGELOG.md").write_text(
        "# Changelog\n\n" + CHANGELOG_SECTION + changelog,
        encoding="utf-8", newline="\n")

    known = PREV_KNOWN.read_text(encoding="utf-8")
    marker = "本文件随包发布。"
    tail = known.split(marker, 1)[1] if marker in known else known
    (OUT / "KNOWN_ISSUES.md").write_text(
        KNOWN_SECTION + tail, encoding="utf-8", newline="\n")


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
