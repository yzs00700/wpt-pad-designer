# -*- coding: utf-8 -*-
"""Assemble the WPT Pad V1.0.8 package from a PyInstaller onedir build."""
from __future__ import annotations

import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
VERSION = "1.0.8"
BUILD = HERE / "dist_v108" / "WPT Pad"
OUT = HERE / "dist" / f"WPT Pad V{VERSION}"
ZIP = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip"
SIDECAR = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip.sha256"
PREV = HERE / "dist" / "WPT Pad V1.0.7"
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

README_SECTION = """## V1.0.8 修复内容

- **轴截面磁场**：按定稿预览重做。每侧 5 个竖长椭圆（内侧 2 mm 等距、外侧 1+0.04k+0.01k² 递增）；配对时中心 6 根流动线，中段 ±2/±6/±10 mm、端点外张到线圈内缘，二次贝塞尔弯曲、切线箭头、5 个亮点/线；流速为旧效果的一半；单侧模式隐藏中心线。
- **3D 状态栏**：缩短并移到视口顶部中间；去掉“实体绕组”，只保留 `ANSYS 3D 求解中 · 涡流场 · 时间 · 中止`。
- **轴截面文字**：删除截面内“上：RX 接收板（镜像）”和“截面：X–Z 平面”两行。
- **俯视图文字**：删除右上角“TX / RX 轮廓 · 偏心”。
- **3D 磁力线**：回退到 V1.0.6 原效果（TX/RX 两组各 8 条、青/紫两色、闪电透明度 0.72），不再使用 V1.0.7 的单组方案。
- **保留 V1.0.7**：矩形包络、矩形/方形标注、A09 温度门禁、Word/WPS 报告。

"""

CHANGELOG_SECTION = """## V1.0.8 · 2026-12-11（轴截面磁场 / 状态栏 / 3D 回退）

### 修复

- `wpt-views-3.js` 轴截面改为定稿效果：5 个椭圆/侧 + 配对时中心 6 根流动线；`waistMM=4`、`endMM=WcoilIn/2` 固定值；`ry=max(halfH,1.1rx)`；左右反向流动。
- 中心线：`centerSpecs/centerPoint/arrowAngle` 按预览实现；顶部箭头沿切线；SMIL `animateMotion` 亮点 5 个/线；CSS 3.6 s（旧速一半）。
- `viewBox` 高度按最大椭圆半轴扩展，避免高椭圆上下被裁。
- 3D 状态栏 `simStart` 副文案去掉“实体绕组”和“可中止”；`.simchip` 回到顶部 13 px，窄视口也保持顶部中间；进度条紧随其下。
- 删除轴截面内两行说明文字和俯视图 `planSub`。
- `wpt-views-4.js` 的 `drawField` 回退到 V1.0.6 两组各 8 条；闪电 0.38/0.82 → 0.72/1.0；`fieldLayout` 仅保留回归用的两组布局。
- 版本号更新为 2026 R1.0.8；原生启动图同步。

### 验证

- 配对：10 个椭圆（左右各 5）、6 根中心线、6 个箭头、30 个亮点；单侧 TX：全部为 0。
- 深色/浅色/科技三主题截图；椭圆包围盒全部在 viewBox 内；页面 0 pageerror。
- 新增回归断言：中心线/箭头/亮点数量、单侧隐藏、viewBox 不裁切。
- 全量 unittest、`wpt_ci.py`、`build_payload.py --check` 通过。

### 边界

- 阵列、DD、DDQ 仍锁定；热签核仍 `NOT_VERIFIED`。

"""

KNOWN_QUOTE = ("> V1.0.8：轴截面磁场按定稿预览重做（5 椭圆/侧 + 中心 6 线），3D 状态栏缩短上移，"
               "轴截面/俯视图多余文字删除，3D 磁力线回退 V1.0.6。阵列、DD、DDQ 仍为 2026 R2 预留并锁定。")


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
    readme = readme.replace("（V1.0.7 补丁）", "（V1.0.8 补丁）", 1)
    readme = readme.replace("版本：V1.0.7", "版本：V1.0.8", 1)
    marker = "## V1.0.7 修复内容"
    if marker not in readme:
        raise SystemExit("README marker not found")
    readme = readme.replace(marker, README_SECTION + marker, 1)
    readme = readme.replace("`WPT Pad 2026 R1.0.7` 快捷方式", "`WPT Pad 2026 R1.0.8` 快捷方式")
    (OUT / "README.md").write_text(readme, encoding="utf-8", newline="\n")

    changelog = PREV_CHANGELOG.read_text(encoding="utf-8")
    if changelog.startswith("# Changelog"):
        changelog = changelog.split("# Changelog", 1)[1].lstrip("\n")
    (OUT / "CHANGELOG.md").write_text(
        "# Changelog\n\n" + CHANGELOG_SECTION + changelog,
        encoding="utf-8", newline="\n")

    known = PREV_KNOWN.read_text(encoding="utf-8")
    known = known.replace("（V1.0.7 内部测试）", "（V1.0.8 内部测试）", 1)
    lines = known.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("> V1.0.7："):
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
