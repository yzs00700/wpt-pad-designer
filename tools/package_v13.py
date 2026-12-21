# -*- coding: utf-8 -*-
"""Assemble the WPT Pad V1.3 package from a PyInstaller onedir build."""
from __future__ import annotations

import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
VERSION = "1.3"
BUILD = HERE / "dist_v13" / "WPT Pad"
OUT = HERE / "dist" / f"WPT Pad V{VERSION}"
ZIP = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip"
SIDECAR = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip.sha256"
PREV = HERE / "dist" / "WPT Pad V1.2"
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

README_SECTION = """## V1.3 修复内容

- **启动/主题性能**：首屏 `update()` 由 3 次合并为 1 次；主题切换只重绘配色，不重建 3D 网格与 SVG；原生启动去掉同步 PowerShell、重复端口探测与导入期 AEDT 扫描。
- **矩形线圈板件跟随**：磁板、绝缘、导热、铝板、外壳按板件形状显示；新增「跟随线圈」，可手动改圆/方并一键恢复。
- **顶部工具条**：移除原生文件/帮助菜单，页面顶行提供 文件 / 保存 / 帮助 与撤销、重做、刷新；撤销为参数快照栈，保存支持「工程 / 仅参数 / 仅结果」。
- **TX/RX 分开设置**：RX 可独立设置形状、匝数、外形、磁板与板件形状；默认联动，旧工程兼容；2D/3D 预览与工程保存已支持。AEDT 2D/3D 与热本轮仍按 TX（或联动）几何计算。
- **界面**：顶栏重做、窄窗口参数面板收窄、验收判定表列宽修正、无桥接时不再显示原始 404。

"""

CHANGELOG_SECTION = """## V1.3 · 2026-12-14（性能 / 板件跟随 / 工具条 / TX-RX 分侧）

### 新增与修复

- `wpt-pad-designer.html`：材料内容签名 + 首屏单次 `update()`；`initTheme.apply` 调用 `WPTView.refreshTheme()`；顶部工具条（文件/保存/帮助、撤销/重做/刷新）；参数快照撤销栈与 `Ctrl+Z/Ctrl+Y`；`saveParamsOnly/saveResultsOnly`；「跟随线圈」与板件尺寸 `dimOf` 修正；RX 独立参数面板；xparam 分侧两列；run 记录补 `input`。
- `wpt-views-2/3/4/5.js`：3D 按 `d.tx/d.rx` 分别建板；轴截面/平面按侧取尺寸；板件宽度按 `plateShapeOf`；`ensureGL()` 懒加载并补传首帧场景；`refreshTheme()`；`sceneKey` 纳入分侧字段与安装开关。
- `wpt_launcher.py` / `wpt_bridge.py`：移除原生菜单（`menu=None`）；`_expose_native_ui`；快捷方式标记+后台线程；桥接探测去重；`wait_ready` 退避；AEDT 检测懒加载。
- 版本号 `1.3` / `2026 R1.3`。

### 验证

- `build-views.ps1`、`build_payload.py --check` 通过；191 项 unittest、`wpt_ci.py` CI PASS。
- 浏览器实测：三主题切换无 3D 重建；矩形 RX 参数、分侧表格、2D 预览随输入更新；工程保存重开可恢复。

### 边界

- 本轮 AEDT 2D/3D 与 Icepak 仍按 TX（或联动）几何计算，分侧求解留待下一版。
- 热签核仍 `NOT_VERIFIED`；阵列、DD、DDQ 仍锁定。

"""

KNOWN_QUOTE = ("> V1.3：新增 TX/RX 分侧预览、顶部工具条与撤销/重做、矩形板件跟随；AEDT 2D/3D 与热仍按 TX/联动几何计算。阵列、DD、DDQ 仍为 2026 R2 预留并锁定。")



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
    readme = readme.replace("（V1.2 补丁）", "（V1.3 补丁）", 1)
    readme = readme.replace("版本：V1.2", "版本：V1.3", 1)
    marker = "## V1.2 修复内容"
    if marker not in readme:
        raise SystemExit("README marker not found")
    readme = readme.replace(marker, README_SECTION + marker, 1)
    readme = readme.replace("`WPT Pad 2026 R1.2` 快捷方式", "`WPT Pad 2026 R1.3` 快捷方式")
    (OUT / "README.md").write_text(readme, encoding="utf-8", newline="\n")

    changelog = PREV_CHANGELOG.read_text(encoding="utf-8")
    if changelog.startswith("# Changelog"):
        changelog = changelog.split("# Changelog", 1)[1].lstrip("\n")
    (OUT / "CHANGELOG.md").write_text(
        "# Changelog\n\n" + CHANGELOG_SECTION + changelog,
        encoding="utf-8", newline="\n")

    known = PREV_KNOWN.read_text(encoding="utf-8")
    known = known.replace("（V1.2 内部测试）", "（V1.3 内部测试）", 1)
    lines = known.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("> V1.2："):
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
