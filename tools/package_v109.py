# -*- coding: utf-8 -*-
"""Assemble the WPT Pad V1.0.9 package from a PyInstaller onedir build."""
from __future__ import annotations

import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
VERSION = "1.0.9"
BUILD = HERE / "dist_v109" / "WPT Pad"
OUT = HERE / "dist" / f"WPT Pad V{VERSION}"
ZIP = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip"
SIDECAR = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip.sha256"
PREV = HERE / "dist" / "WPT Pad V1.0.8"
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

README_SECTION = """## V1.0.9 修复内容

- **磁场全同色**：轴截面的 5 个椭圆环、中心 6 根流动线、箭头、亮点统一使用同一个颜色（深色/科技 `#22d3ee`，浅色 `#0e7490`）；不再出现椭圆环与中心线两种颜色。
- **CSS 不再强制分色**：去掉 `.cfline/.cfarrow/.cfdot` 的固定 `stroke/fill`，颜色由视图按主题统一输出；新增回归断言检查四类元素计算颜色一致。
- **保留 V1.0.8**：轴截面 5 椭圆/侧 + 中心 6 线、流速减半、单侧隐藏；3D 状态栏缩短上移；轴截面/俯视图多余文字删除；3D 磁力线回退 V1.0.6。

"""

CHANGELOG_SECTION = """## V1.0.9 · 2026-12-11（轴截面磁场同色）

### 修复

- `.cfline` 去掉 CSS 固定 `stroke:#7fe9ff`，`.cfarrow/.cfdot` 去掉固定 `fill`；改为使用 `wpt-views-3.js` 输出的统一 `_fieldCol`。
- 椭圆环、中心 6 线、箭头、亮点统一颜色：深色/科技 `#22d3ee`，浅色 `#0e7490`。
- 中心线/箭头/亮点光晕改为与椭圆一致的青色（浅色主题保留深青）。
- 回归新增 `sameColor` 断言：`ellipse.fieldline`、`path.cfline`、`path.cfarrow`、`circle.cfdot` 的计算颜色必须相同。
- 版本号更新为 2026 R1.0.9；原生启动图同步。

### 验证

- 配对：10 椭圆 / 6 中心线 / 6 箭头 / 30 亮点，四类元素计算颜色一致。
- 单侧：中心线/箭头/亮点为 0；viewBox 不裁切。
- 全量 unittest、`wpt_ci.py`、`build_payload.py --check` 通过。

### 边界

- 阵列、DD、DDQ 仍锁定；热签核仍 `NOT_VERIFIED`。

"""

KNOWN_QUOTE = ("> V1.0.9：轴截面磁场统一为同一颜色（椭圆环/中心线/箭头/亮点），不再出现两种颜色；"
               "3D 状态栏、轴截面/俯视图文字、3D 磁力线回退沿用 V1.0.8。阵列、DD、DDQ 仍为 2026 R2 预留并锁定。")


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
    readme = readme.replace("（V1.0.8 补丁）", "（V1.0.9 补丁）", 1)
    readme = readme.replace("版本：V1.0.8", "版本：V1.0.9", 1)
    marker = "## V1.0.8 修复内容"
    if marker not in readme:
        raise SystemExit("README marker not found")
    readme = readme.replace(marker, README_SECTION + marker, 1)
    readme = readme.replace("`WPT Pad 2026 R1.0.8` 快捷方式", "`WPT Pad 2026 R1.0.9` 快捷方式")
    (OUT / "README.md").write_text(readme, encoding="utf-8", newline="\n")

    changelog = PREV_CHANGELOG.read_text(encoding="utf-8")
    if changelog.startswith("# Changelog"):
        changelog = changelog.split("# Changelog", 1)[1].lstrip("\n")
    (OUT / "CHANGELOG.md").write_text(
        "# Changelog\n\n" + CHANGELOG_SECTION + changelog,
        encoding="utf-8", newline="\n")

    known = PREV_KNOWN.read_text(encoding="utf-8")
    known = known.replace("（V1.0.8 内部测试）", "（V1.0.9 内部测试）", 1)
    lines = known.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("> V1.0.8："):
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
