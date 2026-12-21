# WPT Pad V1.4 定标工具修复记录（2026-12-21）

本记录覆盖在 V1.4 基础上对 14.1 / 14.3 / 14.4 定标工具的修复、界面修正与重新打包验证。

## 1. 问题与修复

### 14.1 定标设备连接失败

- **根因**：V1.4 前端与桥接新增了 `/calib/*` 代理端点，但启动器 `API_VERSION` 仍为 2，旧后台桥接（API 2）会被复用，缺少 `/calib/*`；同时手填地址若带 `http://` 前缀会被再次拼接成非法 URL。
- **修复**：
  - `wpt_launcher.py`：`VERSION = "1.4"`、`API_VERSION = 3`；旧 API 2 桥接不再复用。
  - `wpt_bridge.py`：`/health` 返回 `api_version = 3`；新增 `_calib_norm()` 统一去除 `http(s)://` 与尾部 `/`；保存/读取 `calib_device.json` 时规范化地址。
  - `wpt-pad-designer.html`：`calDevAddr()` 规范化地址并回写输入框。
- **实测**：重新打包后的干净解压目录启动 `WPT Pad.exe --no-gui --no-browser`，`/health` 返回 `api_version=3`，`/calib/state` 返回 `connected=true`，TH2830 读数正常（约 31.65 µH / 74.6 mΩ，85 kHz）。

### 14.3 折叠与瀑布式表单

- 14.3 表单 `#calFormFold` 默认折叠。
- a–h 八个子项包装为独立 `<details class="calSec">`，同名手风琴：展开一项时其余自动收起。
- 修正 `initCalAccordion()` 把所有 `.row` 当成底栏的问题：现在只有含 `calAddBtn / calLockBtn` 的底部保存行才停止分组，b 项里的“按束径推算股数”和 RX 几何区不再漏在手风琴外面。
- `calGlossary` 与底部保存按钮保留在子项之外。

### 14.3 标题栏勾选与层级

- **安装勾选**：c–g 的“安装磁板 / 安装绝缘层 / 安装导热层 / 安装背板 / 安装外壳”勾选框移到对应手风琴小标题尾部（胶囊样式），点击勾选不会折叠/展开面板。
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

### 保存 / 应用入口统一

- 移除 14.4 的“存入定标库”（`calScanSave`）重复入口。
- 14.4 选中行 → “选中行写入 14.3 实测参数”：写入 gap / k / M，切到成对 + 实测，自动展开 14.3 表单与 h 项。
- 统一由 14.3 底部“保存到定标库”写入定标库并设为当前基准；新保存/编辑记录带 `verified=false`，定标库显示“待仿真验证”，状态栏提示“待 2D/3D 仿真验证”，需完成仿真对比后手动“标记已验证”。
- “应用到当前工程”更名为“设为当前基准 / 取消基准”，避免与“写回设计”混淆；定标库的“写回设计”保持原功能。

### 测试

- `tests/test_wpt_calibration_ui.py`：8 项 Playwright 回归——默认折叠与手风琴、二级标题字号与模式按钮无编号、安装勾选位于小标题尾部且不折叠面板、TX/RX 不同勾选位于 b 标题尾部且 RX 几何在 b 末尾展开、手动/实测切换与气隙显示、气隙联动、立即测量倒计时与按钮锁定、立即记录一条倒计时/期间阻止其他测量、扫描写入与统一保存/待验证标记。
- `tests/test_wpt_launcher_runtime.py`：新增 `_calib_norm` 地址规范化测试；更新 API 版本断言为 3。
- `tests/test_wpt_projects.py`：健康检查断言更新为 `api_version=3`。

## 2. 验证结果（2026-12-21 最终）

- `wpt_ci.py` 退出码 0：**201 项 unittest 通过**、`build_payload.py --check` OK、2D 存储回归通过、3D 存储回归通过、链路证据通过，输出 `CI PASS`。
- 3D 回归：本轮 `wpt_bridge_3d.py` 仅新增可选 `ferName` 材料命名（回归工况未传该字段，名称与求解路径不变），保留原四组数值基线并刷新代码哈希，**未重跑 AEDT**。
- 发布包（`tools/package_v14.py` 重新组装，PyInstaller exe 沿用 `dist_v14`）：
  - 目录：`dist\WPT Pad V1.4`，1139 个文件，`SHA256SUMS.txt` 1138 项全部匹配。
  - ZIP：`dist\WPT-Pad-V1.4-win64.zip`，17,159,726 B，1139 个文件，SHA256 `085b8b22c189e38f9e7a406423c6b3fd4aec0c43459be434e478ce72c628d251`。
  - 旁路校验文件 `dist\WPT-Pad-V1.4-win64.zip.sha256` 与 ZIP 哈希一致。
  - `WPT Pad.exe` SHA256：`5219799d27f32eef6a869c7e52fdddb187744c4b2a23ce6da8cdacb8e7fc79af`（exe 未改）。
  - `wpt-pad-designer.html` SHA256：`cf16414141470843d92a20020768499147a2811e7a315143b872ccecf0044bcf`（源码、发布目录、ZIP 内一致）。
- 干净解压冒烟：ZIP 解压到空目录后 1138 项哈希全部匹配；启动 exe 后 `/health` `api_version=3`（`app_dir` 指向解压目录）、页面包含 `calTestBar` / `calRxDiff` / 新按钮文字 / b 标题栏勾选、`/calib/state` `connected=true`、退出后端口关闭、无残留 `WPT Pad` 进程。
- 桌面快捷方式：`WPT Pad 2026 R1.4.lnk` → `dist\WPT Pad V1.4\WPT Pad.exe`。

## 3. 仍未覆盖 / 边界

- 3D 四组基线没有重新跑 AEDT（仅刷新代码哈希）。
- 热签核仍为 `NOT_VERIFIED`；DD / DDQ / 阵列仍锁定。
- 本次未自动重启或关机。
