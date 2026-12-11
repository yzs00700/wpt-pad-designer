# -*- coding: utf-8 -*-
"""Assemble the WPT Pad V1.2 package from a PyInstaller onedir build."""
from __future__ import annotations

import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
VERSION = "1.2"
BUILD = HERE / "dist_v12" / "WPT Pad"
OUT = HERE / "dist" / f"WPT Pad V{VERSION}"
ZIP = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip"
SIDECAR = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip.sha256"
PREV = HERE / "dist" / "WPT Pad V1.1"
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

README_SECTION = """## V1.2 修复内容

- **3D 线圈短轴 0.7×**：3D 磁场线圈内侧与高度不动，只把外侧向内收；短轴变为原来的 0.7 倍，椭圆更明显，不再偏圆。
- **3D 环向错开**：TX+RX 时 RX 组相对 TX 组错开 22.5°，两组 8 条不再重合；单侧仍为 8 条。
- **轴截面全同色/同透明度**：5 个椭圆环、中心 6 线、箭头、亮点全部 `#22d3ee` + `opacity 0.5`（浅色 `#0e7490` + 0.5），不再有发白的中心线。
- **单侧/双侧同特效**：单侧 TX、单侧 RX、双侧 TX+RX 都画中心 6 线；单侧以本侧板中心为基准。
- **原生窗口主题**：标题栏尝试 DWM 深色，WinForms 菜单栏改为跟随主题的深色 ProfessionalColorTable；网页切换黑/白/科技时通过 `pywebview.api` 同步。
- **启动图**：版本文字 `2026 R1.2`，旧数字残留已清理。
- **保留 V1.1**：两位版本号、轴截面 5 椭圆/侧 + 中心 6 线、3D 状态栏缩短上移、文字删除、3D 磁力线回退 V1.0.6。

"""

CHANGELOG_SECTION = """## V1.2 · 2026-12-11（3D 短轴 0.7 / 单双侧同特效 / 原生主题）

### 修复

- `wpt-views-4.js` 增加 `FIELD_SHORT_RATIO = 0.7`：3D 磁场线圈的径向短轴收为 0.7×，线圈内侧与竖直高度保持；亮点同步。
- 轴截面椭圆透明度改为固定 0.5，中心线/箭头/亮点统一 0.5；颜色统一 `_fieldCol`。
- 单侧 TX/RX 也输出中心 6 线，基准移到本侧板中心；双侧仍居中。
- `wpt_launcher.py` 增加原生主题：DWM 深色标题栏、WinForms 菜单栏 ProfessionalColorTable；页面主题切换调用 `pywebview.api.set_native_theme`。
- 版本号 `1.2` / `2026 R1.2`；启动图同步。

### 验证

- 3D 短轴比例回归 `0.7`；环向偏移 `π/8`。
- 单侧/双侧均为 10 椭圆 / 6 中心线 / 6 箭头 / 30 亮点；四类元素颜色/透明度一致。
- 全量 unittest、`wpt_ci.py`、`build_payload.py --check` 通过。

### 边界

- 热签核仍 `NOT_VERIFIED`；页面文件需手动重启生效。

"""

KNOWN_QUOTE = ("> V1.2：3D 磁场线圈短轴收为 0.7×，TX+RX 环向错开 22.5°；轴截面椭圆/中心线/箭头/亮点全同色同透明度，单侧/双侧都画中心 6 线；原生菜单栏跟随主题。阵列、DD、DDQ 仍为 2026 R2 预留并锁定。")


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
    readme = readme.replace("（V1.1 补丁）", "（V1.2 补丁）", 1)
    readme = readme.replace("版本：V1.1", "版本：V1.2", 1)
    marker = "## V1.1 修复内容"
    if marker not in readme:
        raise SystemExit("README marker not found")
    readme = readme.replace(marker, README_SECTION + marker, 1)
    readme = readme.replace("`WPT Pad 2026 R1.1` 快捷方式", "`WPT Pad 2026 R1.2` 快捷方式")
    (OUT / "README.md").write_text(readme, encoding="utf-8", newline="\n")

    changelog = PREV_CHANGELOG.read_text(encoding="utf-8")
    if changelog.startswith("# Changelog"):
        changelog = changelog.split("# Changelog", 1)[1].lstrip("\n")
    (OUT / "CHANGELOG.md").write_text(
        "# Changelog\n\n" + CHANGELOG_SECTION + changelog,
        encoding="utf-8", newline="\n")

    known = PREV_KNOWN.read_text(encoding="utf-8")
    known = known.replace("（V1.1 内部测试）", "（V1.2 内部测试）", 1)
    lines = known.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("> V1.1："):
            lines[i] = KNOWN_QUOTE
            break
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
