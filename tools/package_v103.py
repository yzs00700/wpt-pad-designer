# -*- coding: utf-8 -*-
"""Assemble the WPT Pad V1.0.3 package from a PyInstaller onedir build."""
from __future__ import annotations

import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
VERSION = "1.0.3"
BUILD = HERE / "dist_v103" / "WPT Pad"
OUT = HERE / "dist" / f"WPT Pad V{VERSION}"
ZIP = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip"
SIDECAR = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip.sha256"
PREV_README = HERE / "dist" / "WPT Pad V1.0.2" / "README.md"
PREV_CHANGELOG = HERE / "dist" / "WPT Pad V1.0.2" / "CHANGELOG.md"
PREV_KNOWN = HERE / "dist" / "WPT Pad V1.0.2" / "KNOWN_ISSUES.md"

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

README_SECTION = """## V1.0.3 补丁内容

- **1.2 文件导出**：JSON 导出改为带边框按钮，与 PDF / Word 一致。
- **顶部流程导航**：四步增加图标（工况 / 几何材料 / 校核 / 报告），保持单行。
- **左侧分类顺序**：线圈补偿 → 结构封装 → 绝缘材料 → 磁板屏蔽 → 导热材料 → 散热 / 冷却。
- **命名统一**：工况 / 公差、结构封装、磁板屏蔽、散热 / 冷却；方案搜索“补偿拓扑”改为“拓扑筛选”。
- **对齐统一**：紧凑数值输入框统一 72 px；左侧参数标签去重；章节图标补齐。
- **保留 V1.0.2 右侧参数审计与 V1.0.1 判定修复**。

"""

CHANGELOG_SECTION = """## V1.0.3 · 2026-12-10（左侧参数面板整理）

### 变更

- 1.2 文件导出：JSON 导出按钮由 `btn ghost` 改为 `btn`，有边框，与 PDF / Word 一致。
- 顶部流程导航增加四个 SVG 图标，压缩间距后保持单行显示。
- 项目工作流顺序改为线圈补偿 → 结构封装 → 绝缘材料 → 磁板屏蔽 → 导热材料 → 散热 / 冷却。
- 小节命名统一：工况 / 公差、结构封装、磁板屏蔽、散热 / 冷却；方案搜索“补偿拓扑”改为“拓扑筛选”，消除重复标签。
- 紧凑数值输入框统一 72 px（`valedit`、绝缘/导热厚度数字框）。
- 章节图标映射同步新名称，左侧一级标题图标补齐。
- 新增 `tests/test_wpt_left_panel.py`：流程图标、JSON 按钮边框、分类顺序、标签去重、输入宽度。

### 边界

- 阵列、DD、DDQ 仍锁定，属于 2026 R2；V1.0.3 不提供新建求解。
- 热签核仍 `NOT_VERIFIED`。

"""

KNOWN_SECTION = """# 已知问题与证据边界（V1.0.3 内部测试）

> V1.0.3：左侧参数面板已整理分类/对齐；右侧 01–09 已在 V1.0.2 完成审计。结构分类中的线性阵列、DD、DDQ 仍为 2026 R2 预留并锁定。V1.0.3 只改判定与显示，不改变求解器。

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
    readme = readme.replace("`WPT Pad 2026 R1` 快捷方式", "`WPT Pad 2026 R1.0.3` 快捷方式")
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
