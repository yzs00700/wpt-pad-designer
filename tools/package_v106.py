# -*- coding: utf-8 -*-
"""Assemble the WPT Pad V1.0.6 package from a PyInstaller onedir build."""
from __future__ import annotations

import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
VERSION = "1.0.6"
BUILD = HERE / "dist_v106" / "WPT Pad"
OUT = HERE / "dist" / f"WPT Pad V{VERSION}"
ZIP = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip"
SIDECAR = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip.sha256"
PREV_README = HERE / "dist" / "WPT Pad V1.0.5" / "README.md"
PREV_CHANGELOG = HERE / "dist" / "WPT Pad V1.0.5" / "CHANGELOG.md"
PREV_KNOWN = HERE / "dist" / "WPT Pad V1.0.5" / "KNOWN_ISSUES.md"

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

README_SECTION = """## V1.0.6 修复内容

- **3D 标注缩写**：底部标注改为 `TX圆形 / TX方形 / RX圆形 / RX方形 / TX+RX圆形 / TX+RX方形 / TX+RX方形对比`，不再显示长括号。
- **非最大化保持原样**：窄窗口只把仿真状态/进度下移，不再缩小视图按钮、参数按钮和图例字号。
- **AEDT 报错**：只给实际存在的 `pi_tx/pi_rx/tim_tx/tim_rx` 设颜色；未安装层不再刷 `GetObjectIDByName` 红色错误。
- **数据记忆自动保存**：2D/3D 完成、锁定仿真记录、保存工程文件时自动写入数据记忆；工程文件同时保存 `memories`，换机打开可合并。
- **Word 报告**：新增 Word 专用样式（A4、页边距、表格边框、标题层级、备注框），不再用屏幕样式硬套。
- **启动图**：原生 `brand/splash.png` 重新生成，文字间距按 1.0.5 的紧凑布局。
- **保留 V1.0.5**：失败作业自动落盘、失败卡片、启动页间距。

"""

CHANGELOG_SECTION = """## V1.0.6 · 2026-12-10（3D 标注 / AEDT 错误 / 数据记忆 / Word 报告）

### 修复

- 3D 画面标题后缀从 `（圆形 / TX 单侧）` 改为 `TX圆形` 等 4 种主组合；对比模式追加“对比”。
- 窄窗口不再压缩 viewset/xparam/legend 字号与内边距，只把 simchip 下移、进度条下移；小于 480 px 才隐藏图例/副标题。
- `wpt_bridge_3d.py` 颜色循环先检查 `_nm in mdl.object_names`，避免 `pi_tx/pi_rx/tim_tx/tim_rx` 不存在时 PyAEDT 刷 `GetObjectIDByName` 错误。
- 数据记忆：`memAutoCurrent`（2D/3D 完成）、`memAutoRun`（锁定记录）、`saveEngineeringFile`/`persistActiveProject` 自动写入；工程文件新增 `memories` 并在加载时合并。
- Word：`wordReportHTML` 注入 Word 专用 CSS（A4、16 mm 页边距、表格 1 pt 边框、标题层级、备注框）。
- 原生 splash 用新 HTML 渲染为 640×360 PNG，替换 `brand/splash.png`。
- 3D 回归基线 `code_sha256` 更新：仅颜色存在性守卫，几何/求解未变。

### 验证

- 全量 184 项 unittest；`wpt_ci.py` → `CI PASS`；`build_payload.py --check` OK。
- PDF 应用内预览、Word `.doc` 下载与 Word CSS 断言通过。
- 数据记忆自动写入与工程 `memories` 读回通过。

### 边界

- 阵列、DD、DDQ 仍锁定；热签核仍 `NOT_VERIFIED`。

"""

KNOWN_SECTION = """# 已知问题与证据边界（V1.0.6 内部测试）

> V1.0.6：3D 标注、窄窗口布局、AEDT 未安装层报错、数据记忆自动保存、Word 报告样式已修复；启动页/失败记录在 V1.0.5，导出在 V1.0.4。阵列、DD、DDQ 仍为 2026 R2 预留并锁定。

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
    readme = readme.replace("（V1.0.5 补丁）", "（V1.0.6 补丁）", 1)
    readme = readme.replace("版本：V1.0.5", "版本：V1.0.6", 1)
    marker = "## V1.0.5 修复内容"
    if marker not in readme:
        raise SystemExit("README marker not found")
    readme = readme.replace(marker, README_SECTION + marker, 1)
    readme = readme.replace("`WPT Pad 2026 R1.0.5` 快捷方式", "`WPT Pad 2026 R1.0.6` 快捷方式")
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
