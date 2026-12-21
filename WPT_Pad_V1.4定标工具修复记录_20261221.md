# WPT Pad V1.4 定标工具修复记录（2026-12-21）

本记录覆盖在 V1.4 基础上对 14.1 / 14.3 / 14.4 定标工具的修复与重新打包验证。

## 1. 问题与修复

### 14.1 定标设备连接失败

- **根因**：V1.4 前端与桥接新增了 `/calib/*` 代理端点，但启动器 `API_VERSION` 仍为 2，旧后台桥接（API 2）会被复用，缺少 `/calib/*`；同时手填地址若带 `http://` 前缀会被再次拼接成非法 URL。
- **修复**：
  - `wpt_launcher.py`：`VERSION = "1.4"`、`API_VERSION = 3`；旧 API 2 桥接不再复用。
  - `wpt_bridge.py`：`/health` 返回 `api_version = 3`；新增 `_calib_norm()` 统一去除 `http(s)://` 与尾部 `/`；保存/读取 `calib_device.json` 时规范化地址。
  - `wpt-pad-designer.html`：`calDevAddr()` 规范化地址并回写输入框。
- **实测**：重新打包后的干净解压目录启动 `WPT Pad.exe --no-gui --no-browser`，`/health` 返回 `api_version=3`，`/calib/state` 返回 `connected=true`，TH2830 读数正常（约 31.68 µH / 74.66 mΩ，85 kHz）。

### 14.3 折叠与瀑布式表单

- 14.3 表单 `#calFormFold` 默认折叠。
- a–h 八个子项包装为独立 `<details class="calSec">`，同名手风琴：展开一项时其余自动收起。
- 原有节点（开关、输入框、事件绑定）保持在 `#calBody` 内移植，不丢事件；`calGlossary` 与底部保存按钮保留在子项之外。

### 14.3h 手动输入 / 14.4 实测采集切换

- 新增分段切换 `#calInputModeSel`：`手动输入（14.3h）` / `实测采集（14.4）`，状态记忆到 `localStorage`。
- 手动模式：14.3h 可编辑，14.4 置灰（`calModeOff`），禁用“自动导入电参数”，停止自动读取定时器。
- 实测模式：14.4 启用，14.3h 的 L / M / k / Rs / DCR / Q 只读，读数自动回填。

### 气隙 / 高度显示与联动

- 仅 `TX+RX 成对` 显示可填写的气隙或高度；单只线圈两者都不显示。
- 手动 + 成对：显示 14.3b `calGapGrp`（气隙），隐藏 14.4 `calScanGap`（高度）。
- 实测 + 成对：隐藏 14.3b 气隙，只显示 14.4 高度。
- `calGap` 与 `calScanGap` 双向输入联动；切换模式时带入已有值；`calCollect()` 与 `calStructureObj()` 在实测成对模式优先取高度值。

### 保存 / 应用入口统一

- 移除 14.4 的“存入定标库”（`calScanSave`）重复入口。
- 14.4 选中行 → “选中行写入 14.3 实测参数”：写入 gap / k / M，切到成对 + 实测，自动展开 14.3 表单与 h 项。
- 统一由 14.3 底部“保存到定标库”写入定标库并设为当前基准；新保存/编辑记录带 `verified=false`，定标库显示“待仿真验证”，状态栏提示“待 2D/3D 仿真验证”，需完成仿真对比后手动“标记已验证”。
- “应用到当前工程”更名为“设为当前基准 / 取消基准”，避免与“写回设计”混淆；定标库的“写回设计”保持原功能。

### 地址与测试

- `tests/test_wpt_calibration_ui.py`：3 项 Playwright 回归（默认折叠与手风琴、手动/实测切换与气隙显示、气隙联动、扫描写入与统一保存/待验证标记）。
- `tests/test_wpt_launcher_runtime.py`：新增 `_calib_norm` 地址规范化测试；更新 API 版本断言为 3。
- `tests/test_wpt_projects.py`：健康检查断言更新为 `api_version=3`。

## 2. 验证结果（2026-12-21）

- `wpt_ci.py` 退出码 0：**196 项 unittest 通过**、`build_payload.py --check` OK、2D 存储回归通过、3D 存储回归通过、链路证据通过，输出 `CI PASS`。
- 3D 回归：本轮 `wpt_bridge_3d.py` 仅新增可选 `ferName` 材料命名（回归工况未传该字段，名称与求解路径不变），保留原四组数值基线并刷新代码哈希，**未重跑 AEDT**。
- 发布包（重新构建 PyInstaller onedir + `tools/package_v14.py`）：
  - 目录：`dist\WPT Pad V1.4`，1139 个文件，`SHA256SUMS.txt` 1138 项全部匹配。
  - ZIP：`dist\WPT-Pad-V1.4-win64.zip`，17,156,932 B，1139 个文件，SHA256 `451b240e3d5d8aaef915b82025d7b4e81d8a5fbc2694daad0154f45ffb74fd7c`。
  - 旁路校验文件 `dist\WPT-Pad-V1.4-win64.zip.sha256` 与 ZIP 哈希一致。
  - `WPT Pad.exe` SHA256：`5219799d27f32eef6a869c7e52fdddb187744c4b2a23ce6da8cdacb8e7fc79af`（`dist_v14` 构建目录与 `dist\WPT Pad V1.4` 一致）。
  - `wpt-pad-designer.html` SHA256：`134669ac31d4ad3f443e063ec795e861bfb0d0f611ee629b8a43f956622d9697`（源码、发布目录、ZIP 内一致）。
- 干净解压冒烟：ZIP 解压到空目录后 1138 项哈希全部匹配；启动 exe 后 `/health` `api_version=3`（`app_dir` 指向解压目录）、页面包含 `calFormFold` 与 `calInputModeSel`、`/calib/state` `connected=true`、退出后端口关闭。
- 桌面快捷方式：`WPT Pad 2026 R1.4.lnk` → `dist\WPT Pad V1.4\WPT Pad.exe`。

## 3. 仍未覆盖 / 边界

- 3D 四组基线没有重新跑 AEDT（仅刷新代码哈希）。
- 热签核仍为 `NOT_VERIFIED`；DD / DDQ / 阵列仍锁定。
- 本次未自动重启或关机。
