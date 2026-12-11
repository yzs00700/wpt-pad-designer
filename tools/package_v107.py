# -*- coding: utf-8 -*-
"""Assemble the WPT Pad V1.0.7 package from a PyInstaller onedir build."""
from __future__ import annotations

import hashlib
import re
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
VERSION = "1.0.7"
BUILD = HERE / "dist_v107" / "WPT Pad"
OUT = HERE / "dist" / f"WPT Pad V{VERSION}"
ZIP = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip"
SIDECAR = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip.sha256"
PREV = HERE / "dist" / "WPT Pad V1.0.6"
PREV_README = PREV / "README.md"
PREV_CHANGELOG = PREV / "CHANGELOG.md"
PREV_KNOWN = PREV / "KNOWN_ISSUES.md"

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

README_SECTION = """## V1.0.7 修复内容

- **矩形线圈包络**：磁板、绝缘层、导热层、铝板、外壳按线圈实际长×宽同步，不再把矩形线圈强制套成正方形；3D 网格、2D 轴截面和俯视图使用同一组长/短边。
- **矩形 / 方形标注**：3D 底部标注按实际几何区分 `矩形` 与 `方形`，覆盖 TX/RX、TX+RX、对比共 9 种组合；圆形仍标 `圆形`。
- **配对磁场**：TX+RX 配对时只画一组跨越气隙、同时包住两片的闭合磁力线；单侧模式围绕本侧线圈；对比模式两侧各一组。闪电保留为能量传输装饰并降低不透明度。
- **热判定边界**：A09 只接受 Icepak 铝板表面温度；未跑温度场时保持 `NOT_RUN · 未跑温度场`，解析温升只作参考，不再据此判 `FAIL`。
- **Word / WPS 报告**：新增 `WordSection1` A4 页面、标题与表格跨页控制、封面/KPI/图片行块级布局；WPS 与 Word 打开不再出现网格错位或图片并排。
- **拼块显示**：磁板拼块数改为向上取整，与计算一致，避免界面块数少于实际。
- **保留 V1.0.6**：3D 标注缩写、窄窗口、AEDT 颜色守卫、数据记忆、Word 专用样式。

"""

CHANGELOG_SECTION = """## V1.0.7 · 2026-12-11（矩形包络 / 标注 / 磁力线 / A09 / Word）

### 修复

- `computeCore` 的磁板/铝板/导热层/外壳同时给出长边与短边；矩形线圈不再被压成正方形，拼块按 `nTileX × nTileZ` 计算。
- 2D/3D 视图 `outlineForD` / `outlineInsetD` 支持长边参数；3D 磁板、绝缘、TIM、铝板、外壳与 2D 轴截面、俯视图全部按矩形绘制。
- 3D 标注改为 `TX矩形 / RX矩形 / TX+RX矩形 / TX+RX矩形对比` 等 9 种组合；方形与矩形按实际长宽区分。
- 轴截面配对磁力线改为左右各 5 个同心竖长椭圆，圆心在气隙中点、竖直覆盖 TX+RX；3D 配对只保留一组 `yc=0` 的闭合环；单侧/对比按本侧绘制；闪电基础透明度 0.72 → 0.38。
- A09 仅在 `state.thermal.aluminum_max_C` 存在时判定；无 Icepak 时 `NOT_RUN · 未跑温度场`。解析温升在合规表中标为“参考”，不计入通过/超限。
- Word 报告 CSS 增加 `WordSection1`、A4 页面、`mso-pagination` 标题跟随、表格跨页控制，封面/KPI/图片行改为块级，兼容 WPS。
- 版本号更新为 2026 R1.0.7；原生启动图版本同步。

### 验证

- 新增 `tests/test_wpt_shape_field_regression.py`：矩形包络长边、9 种标注、配对/单侧/对比磁力线几何。
- `tests/test_wpt_verdict_single_side.py`：装铝板但无 Icepak 时 A09 必须 `NOT_RUN`。
- `tests/test_wpt_export.py`：Word 导出包含 `WordSection1`、块级布局与 `mso-paper-source`。
- 全量 unittest、`wpt_ci.py`、`build_payload.py --check` 通过。

### 边界

- 阵列、DD、DDQ 仍锁定；热签核仍 `NOT_VERIFIED`。

"""

KNOWN_QUOTE = ("> V1.0.7：矩形线圈包络、矩形/方形标注、配对磁力线、A09 温度判定和 Word/WPS 报告已修复；"
               "启动页/失败记录在 V1.0.5，导出在 V1.0.4。阵列、DD、DDQ 仍为 2026 R2 预留并锁定。")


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
    readme = readme.replace("（V1.0.6 补丁）", "（V1.0.7 补丁）", 1)
    readme = readme.replace("版本：V1.0.6", "版本：V1.0.7", 1)
    readme = readme.replace("构建日期：2026-12-10", "构建日期：2026-12-11", 1)
    marker = "## V1.0.6 修复内容"
    if marker not in readme:
        raise SystemExit("README marker not found")
    readme = readme.replace(marker, README_SECTION + marker, 1)
    readme = readme.replace("`WPT Pad 2026 R1.0.6` 快捷方式", "`WPT Pad 2026 R1.0.7` 快捷方式")
    (OUT / "README.md").write_text(readme, encoding="utf-8", newline="\n")

    changelog = PREV_CHANGELOG.read_text(encoding="utf-8")
    if changelog.startswith("# Changelog"):
        changelog = changelog.split("# Changelog", 1)[1].lstrip("\n")
    (OUT / "CHANGELOG.md").write_text(
        "# Changelog\n\n" + CHANGELOG_SECTION + changelog,
        encoding="utf-8", newline="\n")

    known = PREV_KNOWN.read_text(encoding="utf-8")
    known = known.replace("（V1.0.6 内部测试）", "（V1.0.7 内部测试）", 1)
    lines = known.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("> V1.0.6："):
            lines[i] = KNOWN_QUOTE
            break
    # 去掉历史打包累积的重复说明行，只保留一次（含“本文件随包发布。”前缀那一行）
    dup = "所有条目按当前证据状态记录，不用“代码已写”代替实测。"
    seen = False
    cleaned = []
    for line in lines:
        if dup in line:
            if seen:
                continue
            seen = True
        cleaned.append(line)
    known = "\n".join(cleaned) + "\n"
    (OUT / "KNOWN_ISSUES.md").write_text(known, encoding="utf-8", newline="\n")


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
