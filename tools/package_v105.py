# -*- coding: utf-8 -*-
"""Assemble the WPT Pad V1.0.5 package from a PyInstaller onedir build."""
from __future__ import annotations

import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
VERSION = "1.0.5"
BUILD = HERE / "dist_v105" / "WPT Pad"
OUT = HERE / "dist" / f"WPT Pad V{VERSION}"
ZIP = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip"
SIDECAR = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip.sha256"
PREV_README = HERE / "dist" / "WPT Pad V1.0.4" / "README.md"
PREV_CHANGELOG = HERE / "dist" / "WPT Pad V1.0.4" / "CHANGELOG.md"
PREV_KNOWN = HERE / "dist" / "WPT Pad V1.0.4" / "KNOWN_ISSUES.md"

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

README_SECTION = """## V1.0.5 修复内容

- **启动页间距**：Logo、标题、副标题、支持行、状态行之间的上下间距压缩到约一个字高；不再出现大段空白。
- **3D 失败记录**：作业失败时自动写入工程 `runs`，显示失败标签、job_id 与 AEDT 错误，并自动保存到当前工程文件。
- **失败可见**：仿真记录里直接显示失败原因，不再只闪一下状态栏；成功记录仍可加载/锁定/删除。
- **保留 V1.0.4**：PDF 应用内预览/打印、Word 允许下载、窄窗口 3D、仿真按钮动效、单侧 k/M 不适用。

"""

CHANGELOG_SECTION = """## V1.0.5 · 2026-12-10（启动页间距 / 失败记录）

### 修复

- 启动页：Logo 下间距 28→10 px，分隔线 22→10 px，支持行 16→8 px，状态行 14→8 px，进度条 12→8 px；行高 1.3。
- 3D 失败：`poll3d` 失败分支与提交失败分支调用 `recordRunFailure`，把 `status=failed`、job_id、错误文本、输入快照写入当前工程 `runs`，并调用 `persistActiveProject` 自动保存。
- 仿真记录：新增失败卡片，直接显示 job_id 和错误原因；失败记录只允许删除，不提供“加载”。
- 新增 `tests/test_wpt_failure_record.py`：失败记录写入并可从工程文件读回。

### 已知

- ARP 网关欺骗提示来自安全软件/局域网，不是 WPT Pad 发起；程序桥接只绑定 `127.0.0.1`。
- 本次 AEDT 失败原因为 `Unable to create child process: 3dedy`，属于 AEDT/本机子进程问题，失败已落盘。

### 边界

- 阵列、DD、DDQ 仍锁定；热签核仍 `NOT_VERIFIED`。

"""

KNOWN_SECTION = """# 已知问题与证据边界（V1.0.5 内部测试）

> V1.0.5：启动页间距与 3D 失败记录已修复；PDF/Word 导出、窄窗口 3D、仿真按钮动效、单侧 k/M 在 V1.0.4。结构分类中的线性阵列、DD、DDQ 仍为 2026 R2 预留并锁定。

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
    readme = readme.replace("（V1.0.4 补丁）", "（V1.0.5 补丁）", 1)
    readme = readme.replace("版本：V1.0.4", "版本：V1.0.5", 1)
    marker = "## V1.0.4 修复内容"
    if marker not in readme:
        raise SystemExit("README marker not found")
    readme = readme.replace(marker, README_SECTION + marker, 1)
    readme = readme.replace("`WPT Pad 2026 R1.0.4` 快捷方式", "`WPT Pad 2026 R1.0.5` 快捷方式")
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
