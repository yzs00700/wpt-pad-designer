# -*- coding: utf-8 -*-
"""Assemble the WPT Pad V1.4 package from a PyInstaller onedir build."""
from __future__ import annotations

import hashlib
import shutil
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
VERSION = "1.4"
BUILD = HERE / "dist_v14" / "WPT Pad"
OUT = HERE / "dist" / f"WPT Pad V{VERSION}"
ZIP = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip"
SIDECAR = HERE / "dist" / f"WPT-Pad-V{VERSION}-win64.zip.sha256"
PREV = HERE / "dist" / "WPT Pad V1.3"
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

README_SECTION = """## V1.4 修复内容

- **第三组标准默认模型**：打开软件默认载入第三组 150 W 全装参数（圆形 Ø84/Ø20 · 14 匝 · 450×0.08 Litz、方形拼装磁板 100×100×2（4×50×50，缝 0.1）、玻纤板 121×101×1、无外壳），工况 150 W / 母线 24 V / 负载 30 V。
- **散热面板**：新增玻纤板 FR4/G10 材质；独立铝板→独立板材、铝板短边/直径→板材短边/直径；可手动填板材长边。
- **验收判定三种模式**：经济 / 标准 / 高性能，门槛与判定表联动。
- **优化向导**：主瓶颈诊断、应用前预测、一键求解、扫描方案；按钮加图标、标题与备注简化。
- **定标**：8.2 加拼装总块数/单块边长/拼缝，实测参数口径更新（必填 L、Rs）；8.3 定标库内置 4 组实测并带 |k|、L 曲线图；内置参考样品换为 4 组。
- **视图**：2D/3D 箭头全部改小圆点；3D 右侧 TX/RX 两段分开；3D 场线亮点减密；主题切换缓存修复。
- **定标工具修复（2026-12-21）**：14.3 默认折叠、a–h 手风琴式展开；手动输入 / 实测采集切换，仅 TX+RX 成对显示气隙或高度且两者联动；14.4 选中行写入 14.3 后统一在 14.3 底部“保存到定标库”，记录标注“待仿真验证”；定标设备地址支持带 `http://` 输入并自动规范化；桥接 API 升至 3，旧后台桥接不再被复用。
- **定标界面修正（2026-12-21 第二轮）**：c–g 安装勾选框移到小标题（手风琴标题栏）尾部，尾部只显示“安装”二字（完整名称在悬浮提示里），点击勾选不再折叠面板；b. 线圈几何标题栏尾部新增“TX/RX 不同”勾选，默认不勾选（TX/RX 相同），勾选后在 b 项最后展开 RX 几何参数；修正 b 项内“按束径推算股数”和 RX 区漏在手风琴外面的问题；二级标题 14.1–14.4 加大到 14px 加粗、编号 12px，层级更清楚；手动/实测切换按钮去掉括号里的编号；14.4“立即测量”“立即记录一条”点击后显示 3 s 测试倒计时、进度条和完成/失败提示，测试期间其他测量按钮全部锁定。
- **解析模式定标设备**：无 AEDT 的静态桥接补齐 `/calib/config`、`/calib/state`、`/calib/records` 及测量/记录/设置代理，解析模式下 14.1 定标设备也能连接和读数。
- **定标库导入与测点反馈（2026-12-21 第三轮）**：定标库新增“导入定标库（JSON）”，支持导出文件回导、单条 record、同 id 覆盖更新、无效记录跳过；14.4“开路读数 / 短接读数”同样显示 3 s 倒计时并在测试期间锁定全部测量按钮与模式切换；新增“导出扫描表 CSV”；页面启动自动连接设备时不再覆盖状态栏里的用户操作提示。
- **2D Maxwell 支持 TX/RX 分侧几何（2026-12-21 第五轮）**：`solve2d` 载荷新增 `rx` 子对象；`wpt_bridge.py` 2D 建模按 TX / RX 各自的 OD/ID/匝数、叠层厚度、磁板/铝板尺寸、Litz 线规与逐匝窗口独立建模并求解，结果返回 TX 自感 L、RX 自感 L2、M、k；页面 09 的 FEM 结果新增“FEM RX 自感 L2（RX 独立几何）”行；2D 遇到 RX 矩形/方形线圈会明确阻止并提示。
- **3D Maxwell 支持 TX/RX 分侧几何（2026-12-21 第六轮）**：仅圆形 TX + 圆形 RX（TX/RX 各自 OD/ID/N/线径/叠层/磁板/铝板/材料独立建模，RX 位于 `Z = 气隙 + TX 线圈高` 上方）；3D 提交不再弹 TX 确认框，直接携带 `rx` 子对象；返回 TX 自感 `L`、RX 自感 `L2`、`M`、`k = M/√(L1·L2)`，引线修正分别按 TX `N²` 与 RX `RX_N²`；方形/矩形/DD 分侧会被明确阻止。Icepak 热模型仍按 TX 几何并保留提交前确认。
- **导出格式与 A4**：单侧线圈报告补齐 `@page{size:A4;margin:13mm 14mm}` 打印样式（此前单侧报告没有 A4 页面声明）；打印预览条提示“A4 纸张 · 建议缩放 100% · 另存为 PDF / Microsoft Print to PDF”。PDF 与 Word 内容同源、章节/表格/数值一致；Word 为 `.doc` HTML 兼容格式并带 `WordSection1` A4 页面设置，表格边框等 Word 专用 CSS 与 PDF 屏幕打印样式略有差异。

"""

CHANGELOG_SECTION = """## V1.4 · 2026-12-21（定标工具修复 / 第三组默认模型 / 验收模式 / 向导 / 定标库）

### 新增与修复

- `wpt-pad-designer.html`：第三组默认模型与参数；玻纤板材质 `fr4`（σ=0、k=0.30）；独立板材 / 板材短边 / 板材长边 `aluSizeL`；`aluMetal` 动态命名；`VC_MODES` 三种验收模式；`wizardDiag / simulatePlan / continuousSolve / scanCandidates`；`calTiles/calTileSize/calTileGap`；`CAL_SEEDS` 4 组定标 + `calScanSvg` 曲线；工程说明标题简化并新增“验收说明”。
- `wpt-views-2/3/4/5.js`：`svgHead` 圆点；`drawVec/dimLine` 圆点头；TX/RX 分段；3D 场线亮点 3→2、r 1.8；`SEC_CACHE` 带 sceneKey。
- 版本号 `1.4` / `2026 R1.4`。
- `wpt-launcher` / 定标工具（2026-12-21 修订）：14.3 折叠与 a–h 手风琴、手动/实测模式切换、气隙与高度联动、14.4 入口统一；`wpt_bridge.py` 的 `/calib/*` 代理地址规范化与 `api_version=3`；`wpt_launcher.py` 的 `api_version=3` 拒绝复用旧桥接。
- `wpt-pad-designer.html` 定标界面（2026-12-21 第二轮）：c–g 安装勾选框移入手风琴小标题尾部并简化为“安装”；b. 线圈几何标题栏尾部加入“TX/RX 不同”勾选，`#calRxWrap` 保留在 b 项末尾并修正 `initCalAccordion` 对内部 `.row` 的误截断与克隆后事件失效；`.subhd` 二级标题 14px / 800 加粗、`.subno` 12px；模式按钮改为“手动输入 / 实测采集”；新增 `calTestBar` 倒计时条与 `calTestRun` 锁定逻辑，14.4“立即测量 / 立即记录一条”测试期间锁定其他测量按钮并显示 3 s 倒计时、进度和结果。
- `wpt_launcher.py`（2026-12-21 第二轮）：静态解析模式桥接新增 `/calib/*` 设备配置、状态、记录查询与测量/记录/设置代理，复用 `calib_device.json` 地址配置。
- `wpt-pad-designer.html`（2026-12-21 第三轮）：新增 `calLibImportData` 与“导入定标库（JSON）”；`calDevScanReadRaw / calScanMeasure` 将开路/短接读数纳入 `calTestRun` 倒计时与锁定；`calTestRun` 同时锁定手动/实测和单只/成对模式按钮；`calDevConnect(true)` 静默自动连接，避免覆盖状态栏提示。
- `wpt-pad-designer.html`（2026-12-21 第四轮）：新增 `calScanExportCsv` 与“导出扫描表 CSV”；新增 `confirmSplitRxSolve`，对 `rxLinked===false` 的 3D / Icepak 提交前弹出 TX 几何确认，取消则中止并写入状态提示。
- `wpt-payload.js` / `wpt-pad-designer.html`（2026-12-21 第五轮）：`solve2d` 增加 `rx` 子对象（`pickRx2d`）；2D 求解去除分侧确认、改为校验 RX 形状为圆形；FEM 结果新增 RX 自感 L2 行；单侧报告新增 `@page A4`；打印预览提示 A4/100%；`confirmSplitRxSolve` 仅保留给 3D/Icepak。
- `wpt_bridge.py`（2026-12-21 第五轮）：`build_and_solve` 支持 RX 独立几何参数（OD/ID/N/叠层/磁板/铝板/Litz/逐匝），返回 `params.rx`、`params.rxSplit`、`turn_geometry.rx`、`litz_material_rx`；保留 RX 联动时行为与基线完全一致。AEDT 实测：基线 L 72.6 / L2 72.59 / M 51.29 / k 0.7065；分侧 RX（180/70 8 匝）L 60.18 / L2 18.25 / M 17.92 / k 0.5409（证据 `validation_split_rx_2d.json`）。
- `wpt_bridge_3d.py`（2026-12-21 第六轮）：`build_and_solve_3d` 圆形路径支持 `rx` 分侧几何——`make_coil(tagc, spec, z, up)` 参数化，TX/RX 各自 OD/ID/N/等效线径/叠层（PI/磁板/TIM/铝板）/磁板尺寸/铝材独立建模；RX 置于 `Z_RX = GAP + TX_COIL_H3`，叠层自 `Z_RX + RX_COIL_H3 + 0.05` 起；求解域包络 `RB` 与横向/纵向尺寸取参与侧最大值；返回 `params.rx`、`lead_corr_rx`、`L`（TX 自感）、`L2`（RX 自感）、`M`、`k = M/√(L1c·L2c)`；联动模式（无 `rx`）路径与基线等价。入口拦截非圆形 TX 分侧。AEDT 实测（`validation_split_rx_3d.json`）：TX 250/120 12 匝 + RX 180/70 8 匝（磁板 210 / 铝板 200 / tf 2 / ta 1）→ L 57.12 / L2 19.57 / M 18.45 / k 0.5519（TX 引线修正 0.53、RX 0.29 µH，371.5 s）。
- `wpt-payload.js` / `wpt-pad-designer.html` / `wpt_contract.py`（2026-12-21 第六轮）：`build3d` 在 `rxLinked===false` 时写入 `rx` 子对象（`pickRx3d`）；3D 提交与扫描不再弹 `confirmSplitRxSolve`，改为前端校验 RX 必须为圆形；`validate_3d_payload` 校验 `rx` 字段（仅圆形、数值有限、`N` 正整数、`OD>0`、`ID` 合法）；3D 结果/报告新增 RX 自感 L2 与 RX 引线修正行；状态与说明文案更新为“3D：圆形 TX/RX 分侧几何；热：按 TX”。

### 验证

- unittest 全量通过（共 207 项；新增定标界面 12 项、静态桥接定标代理 1 项与地址规范化 1 项、3D 分侧契约 1 项与入口守卫 1 项）；headless 浏览器检查：默认模型、三模式切换、向导预测/扫描、定标库种子与曲线、14.3 折叠联动、安装勾选与 TX/RX 不同位置、二级标题字号、14.4 测试倒计时与按钮锁定、开路/短接倒计时与 CSV 导出、定标库 JSON 导入/覆盖、2D 分侧 RX 载荷、3D 分侧载荷直传（无确认）与非圆形阻止、单侧报告 A4 打印样式与 Word 导出、统一保存入口无报错；1366/1600/1920 宽度无横向溢出。
- 3D 分侧 RX 与联动圆形基线经 AEDT 2025 R2 实测：分侧 RX（TX 250/120 12 匝 → RX 180/70 8 匝）L 57.12 / L2 19.57 / M 18.45 / k 0.5519（证据 `validation_split_rx_3d.json`）；联动圆形基线 L 69.54 / M 49.59 / k 0.7132（`validation_3d_circular.json`）。DD/方形/矩形 3D 回归沿用既有数值基线并刷新代码哈希（对应分支未改，未重跑 AEDT）。

### 边界

- AEDT 2D 支持圆形 TX/RX 分侧；3D 分侧仅支持圆形 TX+RX（方形/矩形/DD 分侧未实现，仍按 TX 或联动几何）；Icepak 热仍按 TX 几何（提交前确认）；热签核仍 NOT_VERIFIED；阵列、DD、DDQ 仍锁定；偏移/倾斜未进 3D 模型。
- 定标 4 组为 2026-12-15 实测；组4 未拆解几何待补。

"""

KNOWN_QUOTE = ("> V1.4：第三组 150 W 标准默认模型（无外壳、玻纤板 121×101×1）；验收判定三模式、向导预测/一键求解/扫描、定标库 4 组实测+曲线。AEDT 2D 与 3D 支持圆形 TX/RX 分侧几何（3D 仅圆形 TX+RX）；Icepak 热仍按 TX 几何；阵列、DD、DDQ 仍锁定。")



def copy_runtime():
    if not BUILD.is_dir():
        raise SystemExit(f"build directory not found: {BUILD}")
    # Build in a staging directory and swap only after every file is copied.
    # This prevents a locked file (e.g. a running warm bridge) from leaving
    # dist/WPT Pad V1.4 half-deleted.
    staging = OUT.with_name(OUT.name + ".new")
    backup = OUT.with_name(OUT.name + ".old")
    if staging.exists():
        shutil.rmtree(staging)
    shutil.copytree(BUILD, staging)
    for name in RUNTIME_FILES:
        src = HERE / name
        if not src.is_file():
            src = HERE / "dist" / "WPT Pad" / name
        if not src.is_file():
            raise SystemExit(f"missing runtime file: {src}")
        shutil.copy2(src, staging / name)
    for name in ("brand", "seed_projects"):
        src = HERE / name
        if not src.is_dir():
            raise SystemExit(f"missing runtime directory: {src}")
        shutil.copytree(src, staging / name)
    shutil.copy2(HERE / "tools" / "verify_release.ps1", staging / "verify_release.ps1")
    if backup.exists():
        shutil.rmtree(backup)
    moved_old = False
    if OUT.exists():
        OUT.rename(backup)
        moved_old = True
    try:
        staging.rename(OUT)
    except Exception:
        if moved_old and backup.exists() and not OUT.exists():
            backup.rename(OUT)
        raise
    if backup.exists():
        shutil.rmtree(backup, ignore_errors=True)


def patch_docs():
    readme = PREV_README.read_text(encoding="utf-8")
    readme = readme.replace("（V1.3 补丁）", "（V1.4 补丁）", 1)
    readme = readme.replace("版本：V1.3", "版本：V1.4", 1)
    readme = readme.replace("构建日期：2026-12-11", "构建日期：2026-12-21", 1)
    marker = "## V1.3 修复内容"
    if marker not in readme:
        raise SystemExit("README marker not found")
    readme = readme.replace(marker, README_SECTION + marker, 1)
    readme = readme.replace("`WPT Pad 2026 R1.3` 快捷方式", "`WPT Pad 2026 R1.4` 快捷方式")
    (OUT / "README.md").write_text(readme, encoding="utf-8", newline="\n")

    changelog = PREV_CHANGELOG.read_text(encoding="utf-8")
    if changelog.startswith("# Changelog"):
        changelog = changelog.split("# Changelog", 1)[1].lstrip("\n")
    (OUT / "CHANGELOG.md").write_text(
        "# Changelog\n\n" + CHANGELOG_SECTION + changelog,
        encoding="utf-8", newline="\n")

    known = PREV_KNOWN.read_text(encoding="utf-8")
    known = known.replace("（V1.3 内部测试）", "（V1.4 内部测试）", 1)
    lines = known.splitlines()
    for i, line in enumerate(lines):
        if line.startswith("> V1.3："):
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
