# -*- coding: utf-8 -*-
"""Assemble the WPT Pad V1.0.4 package from a PyInstaller onedir build."""
from __future__ import annotations

import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
VERSION = "1.0.4"
BUILD = HERE / "dist_v104" / "WPT Pad"
OUT = HERE / "dist" / f"WPT Pad V{VERSION}"
ZIP = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip"
SIDECAR = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip.sha256"
PREV_README = HERE / "dist" / "WPT Pad V1.0.3" / "README.md"
PREV_CHANGELOG = HERE / "dist" / "WPT Pad V1.0.3" / "CHANGELOG.md"
PREV_KNOWN = HERE / "dist" / "WPT Pad V1.0.3" / "KNOWN_ISSUES.md"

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

README_SECTION = """## V1.0.4 修复内容

- **PDF 导出**：不再把 `blob:` 交给外部 Edge；改为应用内报告预览 + 打印 / 另存为 PDF。
- **Word 导出**：启用 WebView2 下载（`ALLOW_DOWNLOADS=True`），`.doc` 直接保存到下载目录。
- **启动页**：状态与提示改为两行；所有文字行距压到 1.3，不再超过半个字高。
- **3D 窄窗口**：视图按钮、参数按钮、仿真状态/进度、图例按视口宽度分层，窗口不最大化时不再重叠。
- **仿真按钮**：运行中显示旋转指示、扫描高光和“仿真运行中…”，结束后恢复。
- **单侧结果**：单侧/裸线圈的“互感 M / 耦合 k”显示“不适用”，不再用解析假设值冒充 3D 结果。
- **保留 V1.0.1–V1.0.3 全部修复**。

"""

CHANGELOG_SECTION = """## V1.0.4 · 2026-12-10（导出 / 启动页 / 窄窗口 / 仿真动效）

### 修复

- PDF：原 `window.open(blob:)` 在 WebView2 中交给外部 Edge，blob 作用域失效导致 `ERR_FILE_NOT_FOUND`；改为 `#reportWrap` 应用内 iframe 预览 + 打印。
- Word：pywebview 默认 `ALLOW_DOWNLOADS=False` 拦截下载；启动器设置 `ALLOW_DOWNLOADS=True`。
- 单侧/裸线圈：02 结果总览的互感 M、耦合 k 改为“不适用”，不再显示解析假设的 0.754 / 25.0 µH。
- 启动页：状态/提示拆为上下两行；`line-height` 统一压到 1.3。
- 3D 窄窗口：增加容器查询，仿真状态下移，视图/参数按钮与图例按宽度收缩。
- 运行所选仿真：增加 busy 旋转指示、扫描高光、`aria-busy`，结束后恢复原文案。

### 验证

- 新增 `tests/test_wpt_export.py`、`tests/test_wpt_stage_overlay.py`、`tests/test_wpt_left_panel.py`。
- 全量 unittest、`wpt_ci.py`、`build_payload.py --check` 通过。

### 边界

- 阵列、DD、DDQ 仍锁定；热签核仍 `NOT_VERIFIED`。

"""

KNOWN_SECTION = """# 已知问题与证据边界（V1.0.4 内部测试）

> V1.0.4：PDF/Word 导出、启动页行距、窄窗口 3D 叠层、仿真按钮动效、单侧 k/M 已修复。结构分类中的线性阵列、DD、DDQ 仍为 2026 R2 预留并锁定。V1.0.4 不改变求解器。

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
    readme = readme.replace("（V1.0.2 补丁）", "（V1.0.4 补丁）", 1)
    readme = readme.replace("版本：V1.0.2", "版本：V1.0.4", 1)
    marker = "## V1.0.2 补丁内容"
    if marker not in readme:
        raise SystemExit("README marker not found")
    readme = readme.replace(marker, README_SECTION + marker, 1)
    readme = readme.replace("`WPT Pad 2026 R1.0.3` 快捷方式", "`WPT Pad 2026 R1.0.4` 快捷方式")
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
