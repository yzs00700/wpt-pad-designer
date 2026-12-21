# WPT Pad V1.4 定标工具修复记录（2026-12-21）

本记录覆盖在 V1.4 基础上对 14.1 / 14.3 / 14.4 定标工具的修复、界面修正、解析模式补齐与重新打包验证。

## 1. 问题与修复

### 14.1 定标设备连接失败

- **根因**：V1.4 前端与桥接新增了 `/calib/*` 代理端点，但启动器 `API_VERSION` 仍为 2，旧后台桥接（API 2）会被复用，缺少 `/calib/*`；同时手填地址若带 `http://` 前缀会被再次拼接成非法 URL。
- **修复**：
  - `wpt_launcher.py`：`VERSION = "1.4"`、`API_VERSION = 3`；旧 API 2 桥接不再复用。
  - `wpt_bridge.py`：`/health` 返回 `api_version = 3`；新增 `_calib_norm()` 统一去除 `http(s)://` 与尾部 `/`；保存/读取 `calib_device.json` 时规范化地址。
  - `wpt-pad-designer.html`：`calDevAddr()` 规范化地址并回写输入框。
- **解析模式补齐（第二轮）**：`wpt_launcher.py` 的静态桥接（无 AEDT 时的解析模式）原先没有 `/calib/*`，14.1 会显示 `not found /calib/state`。现补齐 `GET /calib/config`、`/calib/state`、`/calib/records` 与 `POST /calib/config`、`/calib/measure`、`/calib/settings`、`/calib/record_now`、`/calib/record/start`、`/calib/record/stop` 代理，并共用 `calib_device.json` 地址配置。解析模式下也能连接 TH2830。
- **实测**：干净解压目录启动 `WPT Pad.exe --no-gui --no-browser`，`/health` 返回 `api_version=3`，`/calib/state` 返回 `connected=true`，TH2830 读数正常（约 31.65 µH / 74.67 mΩ，85 kHz）；页面自动连接显示“已连接”。

### 14.3 折叠与瀑布式表单

- 14.3 表单 `#calFormFold` 默认折叠。
- a–h 八个子项包装为独立 `<details class="calSec">`，同名手风琴：展开一项时其余自动收起。
- 修正 `initCalAccordion()` 把所有 `.row` 当成底栏的问题：现在只有含 `calAddBtn / calLockBtn` 的底部保存行才停止分组，b 项里的“按束径推算股数”和 RX 几何区不再漏在手风琴外面。
- `calGlossary` 与底部保存按钮保留在子项之外。

### 14.3 标题栏勾选与层级

- **安装勾选**：c–g 的安装勾选框移到对应手风琴小标题尾部（胶囊样式），尾部**只显示“安装”两个字**；完整名称在 `title` 悬浮提示里（安装磁板 / 安装绝缘层 / 安装导热层 / 安装背板 / 安装外壳）。点击勾选不会折叠/展开面板。
- **TX/RX 不同**：`b. 线圈几何` 标题栏尾部新增“TX/RX 不同”勾选；默认不勾选（TX 与 RX 相同）；勾选后在 b 项最后展开 RX 几何（外径 / 内径 / 匝数 / 磁板），取消勾选后隐藏。由于原 checkbox 在手风琴初始化时被重建，改在初始化后重新绑定 `change`（`calRxDiffSync`），避免勾选无效。
- **二级标题字号**：`.subhd` 由 12px 提升到 **14px / 800 加粗**，编号 `.subno` 12px，竖条 14px，明显大于正文（11.5–12.5px）；`#engNotesSec` 说明区保持紧凑覆盖。
- **模式按钮**：`#calInputModeSel` 按钮文字改为“手动输入”“实测采集”，不再带括号里的 14.3h / 14.4；提示文案同步修改。

### 14.3h 手动输入 / 14.4 实测采集切换

- 新增分段切换 `#calInputModeSel`，状态记忆到 `localStorage`。
- 手动模式：14.3h 可编辑，14.4 置灰（`calModeOff`），禁用“自动导入电参数”，停止自动读取定时器。
- 实测模式：14.4 启用，14.3h 的 L / M / k / Rs / DCR / Q 只读，读数自动回填。

### 气隙 / 高度显示与联动

- 仅 `TX+RX 成对` 显示可填写的气隙或高度；单只线圈两者都不显示。
- 手动 + 成对：显示 14.3b `calGapGrp`（气隙），隐藏 14.4 `calScanGap`（高度）。
- 实测 + 成对：隐藏 14.3b 气隙，只显示 14.4 高度。
- `calGap` 与 `calScanGap` 双向输入联动；切换模式时带入已有值；`calCollect()` 与 `calStructureObj()` 在实测成对模式优先取高度值。

### 14.4 测试倒计时与按钮锁定

- 新增 `#calTestBar` 状态条（标题、倒计时秒数、进度条、提示）和 `calTestRun()` 包装器；默认 `CAL_TEST_SECONDS = 3`（与实测 TH2830 约 2.7 s 的测量耗时匹配）。
- 点击“立即测量”或“立即记录一条”后：
  - 当前按钮变为“测量中 3s / 2s / 1s”或“记录中 3s / 2s / 1s”并显示旋转指示；
  - 状态条显示“立即测量进行中”及倒计时、进度、提示“其他测量按钮已锁定”；
  - 其他测量/仪器按钮（连接、应用参数、读取当前值、立即测量、立即记录一条、开路读数、短接读数、自动读取开始/停止）全部 `disabled`；
  - 请求超过 3 s 时显示“倒计时结束，等待仪器返回…”并继续保持锁定；
  - 完成后恢复按钮原状态和文字，状态条显示“完成 + 用时 + 读数/记录结果”；失败时显示红色错误信息。
- 仪器自动连接或扫描读数占用 `calDevBusy` 时点击测量，会在状态条提示“仪器正忙，请稍候”，不会静默无反应。
- 自动读取定时器在倒计时期间跳过；`calDevConnect` / `calDevScanRead` 也增加 `calTestActive` 保护。

### 定标库导入与测点反馈（第三轮后续）

- **定标库 JSON 导入**：定标库“导出全部（JSON）”旁新增“导入定标库（JSON）”；支持 `{records:[...]}`、单条 `{record:{...}}` 与数组；无效记录自动跳过；同 `id` 记录覆盖更新、不重复追加；成功后刷新定标库并提示新增/覆盖/跳过数量。
- **扫描表 CSV 导出**：14.4 成对扫描区新增“导出扫描表 CSV”，导出高度、开路 L/R、短接 L/R、k、M，带 UTF-8 BOM 便于 Excel 打开。
- **分侧 RX 求解前确认**：当 `rxLinked===false`（TX/RX 不同）时，3D 与 Icepak 热仿真提交前弹出确认，明确说明本轮 AEDT 3D/热只按 TX 几何建模、RX 独立参数仅用于预览与单板估算；取消后直接中止。2D 已支持分侧几何（见下），仅在 RX 为矩形/方形时阻止。
- **开路 / 短接读数倒计时**：14.4 的“开路读数”“短接读数”也接入 `calTestRun()`，点击后显示“开路中 3s / 短接中 3s”逐秒倒计时和进度条，完成后显示高度与结果提示；测试期间其他测量按钮同样锁定。
- **模式按钮锁定**：测试倒计时期间同时禁用“手动输入 / 实测采集”和“单只线圈 / TX+RX 成对”切换按钮，结束后恢复原状态。
- **静默自动连接**：页面启动时的 `calDevConnect(true)` 不再写状态栏“设备已连接”，避免覆盖用户刚操作的保存/导入提示；手动点击“连接”仍会更新状态栏。

### 2D Maxwell TX/RX 分侧几何（第五轮）

- `wpt-payload.js`：`solve2d` 新增 `pickRx2d(rx)` 与 `rx` 子对象（联动时为 `null`），携带 RX 的 OD / ID / N / 叠层厚度 / 磁板与铝板尺寸 / 材料 µr / Litz 线规 / 逐匝参数。
- `wpt_bridge.py` 2D `build_and_solve`：按 TX、RX 各自参数建模——独立外内径、匝数、线圈高度与 Litz 束径、独立铁氧体/铝板叠层与拼块、独立逐匝窗口校验；联动时完全沿用原逻辑。
- 结果新增 `params.rxSplit`、`params.rx`、`turn_geometry.rx`、`litz_material_rx` 与 `note` 中的 TX/RX 分侧尺寸说明；返回 TX 自感 `L`、RX 自感 `L2`、互感 `M`、`k`。
- 页面：2D 求解不再弹 TX 确认，改为校验 RX 形状必须为圆形；结果面板新增“FEM RX 自感 L2（RX 独立几何）”行并对比解析 RX 自感；3D/Icepak 仍按 TX 几何并在提交前确认。
- **AEDT 2025 R2 实测**（`validation_split_rx_2d.json`）：
  - 基线（无 `rx`，TX 250/120 12 匝）：L 72.6 / L2 72.59 / M 51.29 / k 0.7065，与原基线一致。
  - 分侧 RX（TX 250/120 12 匝 → RX 180/70 8 匝，RX 磁板 210 / 铝板 200）：L 60.18 / L2 18.25 / M 17.92 / k 0.5409，`params.rxSplit=true`、`turn_geometry.rx.turns=8`。

### PDF / Word 导出与 A4

- 导出内容同源：PDF 与 Word 都由 `reportHTML` / `singleCoilReportHTML` 生成，章节、表格、数值、图片一致。
- 版式差异：PDF 为页面打印样式（预览 iframe → 浏览器打印/另存为 PDF）；Word 为 `.doc`（HTML 兼容格式，带 Office 命名空间与 `WordSection1`）并叠加 Word 专用 CSS（表格实线边框、分页控制、cover/figrow 块布局、页边距 16/16/18/16mm）。
- 单侧线圈报告此前没有 `@page` A4 声明（打印依赖默认纸张），现已补 `@page{size:A4;margin:13mm 14mm}` 与 `@media print{body{margin:0}}`；完整报告已有 `@page{size:A4;margin:18mm 16mm 20mm 16mm}`；Word 两种报告都带 `WordSection1` A4（210×297mm）。
- 打印预览条新增提示：“打印预览：A4 纸张 · 建议缩放 100% · 选择‘另存为 PDF / Microsoft Print to PDF’可直接保存 PDF”，按钮文案带“（A4）”。
- 自动化验证：单侧项目 PDF srcdoc 含 `@page size:A4`、Word 文件含 `@page` / `WordSection1` / `mso-paper-source`；Playwright 用 `format=A4, prefer_css_page_size=True` 打印 PDF 得到 MediaBox 595.92 × 842.88 pt（A4）。

### 保存 / 应用入口统一

- 移除 14.4 的“存入定标库”（`calScanSave`）重复入口。
- 14.4 选中行 → “选中行写入 14.3 实测参数”：写入 gap / k / M，切到成对 + 实测，自动展开 14.3 表单与 h 项。
- 统一由 14.3 底部“保存到定标库”写入定标库并设为当前基准；新保存/编辑记录带 `verified=false`，定标库显示“待仿真验证”，状态栏提示“待 2D/3D 仿真验证”，需完成仿真对比后手动“标记已验证”。
- “应用到当前工程”更名为“设为当前基准 / 取消基准”，避免与“写回设计”混淆；定标库的“写回设计”保持原功能。

### 打包脚本安全

- `tools/package_v14.py` 改为先复制到 `WPT Pad V1.4.new` 全部完成后，再将旧目录改名为 `.old`、新目录改名为正式目录；任一步失败都保留原发布目录完整，避免运行中的暖桥接占用 DLL 时把 `dist\WPT Pad V1.4` 删到一半导致启动报 `Failed to load Tcl DLL / tcl86t.dll`。

### 测试

- `tests/test_wpt_calibration_ui.py`：12 项 Playwright 回归——默认折叠与手风琴、二级标题字号与模式按钮无编号、安装勾选位于小标题尾部（文字仅为“安装”）且不折叠面板、TX/RX 不同勾选位于 b 标题尾部且 RX 几何在 b 末尾展开、手动/实测切换与气隙显示、气隙联动、立即测量倒计时与按钮锁定（含模式按钮锁定）、立即记录一条倒计时/期间阻止其他测量、开路/短接读数倒计时与 k/M 计算、扫描表 CSV 导出、定标库 JSON 导入/覆盖/跳过无效、分侧 RX 求解确认、扫描写入与统一保存/待验证标记。
- `tests/test_wpt_launcher_runtime.py`：新增 `_calib_norm` 地址规范化测试、静态桥接 `/calib/*` 代理测试（模拟上游设备）；更新 API 版本断言为 3。
- `tests/test_wpt_projects.py`：健康检查断言更新为 `api_version=3`。

## 2. 验证结果（2026-12-21 最终）

- `wpt_ci.py` 退出码 0：**205 项 unittest 通过**、`build_payload.py --check` OK、2D 存储回归通过、3D 存储回归通过、链路证据通过，输出 `CI PASS`。
- 3D 回归：本轮 `wpt_bridge_3d.py` 仅新增可选 `ferName` 材料命名（回归工况未传该字段，名称与求解路径不变），保留原四组数值基线并刷新代码哈希，**未重跑 AEDT**。
- 发布包（PyInstaller 重新构建 `dist_v14` + `tools/package_v14.py` 组装）：
  - 目录：`dist\WPT Pad V1.4`，1139 个文件，`SHA256SUMS.txt` 1138 项全部匹配，`_internal\tcl86t.dll` 等运行时文件齐全。
  - ZIP：`dist\WPT-Pad-V1.4-win64.zip`，17,168,786 B，1139 个文件，SHA256 `f5a339dd91dd0d5c76fee463e8c0df2dbdb22762dd6cef3b979747ed7f9a7a7e`。
  - 旁路校验文件 `dist\WPT-Pad-V1.4-win64.zip.sha256` 与 ZIP 哈希一致。
  - `WPT Pad.exe` SHA256：`c1db81d39bfcfba40de37ff8dde9af7f02187b1750e519e41e2396cbf6bb7edc`（含静态桥接 `/calib/*` 与 `--stop` 等）。
  - `wpt-pad-designer.html` SHA256：`9dc31fe316ad4fa529949b9c90ad5b2bb08929f25bf81764caeda67ce436e529`（源码、发布目录、ZIP 内一致）。
  - `wpt_bridge.py` SHA256：`20f53679f3c8a3bc29b1aa3b28f0de07af2aa0454674412471c4f4d77f4e7a2b`（源码、发布目录、ZIP 内一致）。
- 干净解压冒烟：ZIP 解压到空目录后 1138 项哈希全部匹配、1139 个文件、`_internal\tcl86t.dll` 存在；启动 exe 后 `/health` `api_version=3`、页面含 `pickRx2d` / 单侧 `@page A4` / 打印预览提示 / `calTestBar` / 缩略“安装”勾选 / `calRxDiff` / `calScanExport`、`/calib/config` 返回 `172.16.5.78:8088`、`/calib/state` `connected=true`（TH2830 读数正常）、退出后端口关闭且无残留 `WPT Pad` 进程。
- 浏览器审计（headless）：1366×768 / 1600×960 / 1920×1080 均无横向溢出；14 个左侧分区展开 0 JS/控制台错误；解析模式 14.1 显示“已连接 · TH2830 · Ls-Rs · 85 kHz · 0.1 V”；真实点击“立即测量”经历 3 s 倒计时并完成，读数回填 `calL=31.6518`、`calRac=75.23`。
- 桌面快捷方式：`WPT Pad 2026 R1.4.lnk` → `dist\WPT Pad V1.4\WPT Pad.exe`。

## 3. 仍未覆盖 / 边界

- 3D 四组基线没有重新跑 AEDT（仅刷新代码哈希）。
- 热签核仍为 `NOT_VERIFIED`；DD / DDQ / 阵列仍锁定。
- 2D Maxwell 已支持 TX/RX 独立几何（圆形 RX）；3D 与 Icepak 热模型仍按 TX/联动几何，尚未按独立 RX 几何求解。
- 本次未自动重启或关机。
