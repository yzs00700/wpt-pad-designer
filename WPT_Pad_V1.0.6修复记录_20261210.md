# V1.0.6 修复记录（启动图 / 3D 标注 / AEDT 报错 / 数据记忆 / Word 报告）

> 日期：2026-12-10  
> 桌面版：`dist\WPT Pad`，快捷方式 `WPT Pad 2026 R1.0.6`  
> 发布包：`dist\WPT-Pad-V1.0.6-win64.zip`

## 1. 启动图间距

- 原生 `brand/splash.png` 之前是旧图，改 HTML 不会改变它；本次用新 HTML 重新渲染 640×360 PNG。
- 间距：Logo→标题 10 px、标题→副标题 10 px、副标题→支持行约 19 px（含分隔线）、支持行→状态行 8 px、状态行→进度条 8 px。
- 截图：`E:\Personal\Temp\opencode\wpt_attachments\splash_v105.png`（1.0.5 起）；1.0.6 只是版本号改为 1.0.6。

## 2. 非最大化 3D 布局

- 之前窄窗口把“立体/正视/侧视/顶视”和“仿真设置参数”的字号、内边距一起缩小，看起来像另一套界面。
- V1.0.6 不再缩小这些按钮和图例；只把仿真状态胶囊/进度条下移：
  - ≤900 px：状态 50 px，进度 88 px；
  - ≤680 px：状态胶囊左右贴边；
  - ≤480 px：隐藏图例和状态副标题。
- 3D 底部标注改为紧凑写法：
  - `TX圆形` / `TX方形`
  - `RX圆形` / `RX方形`
  - `TX+RX圆形` / `TX+RX方形`
  - `TX+RX方形对比`
- 修改位置：`wpt-views-4.js` → `build-views.ps1` 重新内联。

## 3. AEDT 红色错误 `pi_tx/pi_rx/tim_tx/tim_rx`

- 原因：颜色循环无条件访问 `m.modeler["pi_tx"]` 等对象；未安装绝缘/TIM 或单侧模型时对象不存在，PyAEDT 先刷 `GetObjectIDByName: Part with name ... is not found`，再被 `try/except` 吞掉。
- 修复：`wpt_bridge_3d.py` 先判断 `_nm in mdl.object_names`，存在才设颜色。
- 这是显示层修复，不改变几何、材料、网格或求解设置。
- 3D 回归基线 `code_sha256` 已更新，并记录 `code_change_note`；历史 L/M/k 数值不变。

## 4. 数据记忆自动保存

- 2D 完成：`memAutoCurrent('2D', case)`；
- 3D 完成：`memAutoCurrent('3D', case)`；
- 锁定仿真记录：`memAutoRun(r)`，记忆条目同步 `locked=true`；
- 保存工程文件 / `persistActiveProject`：把 `memories` 一并写入 `.wptproj`；
- 打开工程：`memMerge(p.memories)` 合并到本机数据记忆；
- 同 job 去重，避免重复条目；
- 手动“保存本次仿真参数”保留。
- 回归：`tests/test_wpt_failure_record.py` 的 `test_locked_run_and_project_save_feed_data_memory`。

## 5. Word 报告格式

- 新增 `wordReportHTML`，在报告 HTML 注入 Word 专用 CSS：
  - A4、16 mm 页边距；
  - 正文微软雅黑/宋体 10.5 pt；
  - 标题层级、绿色左边线；
  - 表格 1 pt 实线边框、表头浅绿底、行不跨页；
  - 备注框、判定框、图片不跨页；
  - 取消屏幕端的 flex/grid。
- Word 仍为 `.doc`（HTML 兼容格式），WPS/Word 可直接打开。
- 回归：`tests/test_wpt_export.py` 断言下载文件含 `@page` 与 `border-collapse:collapse`。

## 6. 启动失败与 ARP

- 本次 3D 失败证据：`j3d_153512_1.res.json` 中 `Unable to create child process: 3dedy`；属于 AEDT 本机子进程/求解器问题。
- V1.0.5 起失败会自动写入工程 `runs`（job_id + 错误），可在仿真记录里看到。
- ARP 弹窗来自安全软件/局域网网关欺骗，不是 WPT Pad；桥接只绑定 `127.0.0.1`。

## 7. 发布

- 发布包：`dist\WPT-Pad-V1.0.6-win64.zip`
- SHA256：`65befdbd056c28b160525452d7aca2e4f737e7cbf499743ed7cabffae639eee0`
- 大小：17,249,576 B；1139 个文件
- 干净目录 1138 项哈希匹配；`verify_release.ps1 -Full` 真实 2D `38.5 s`，`RELEASE SMOKE PASS`
- 桌面：`dist\WPT Pad` 已替换为 V1.0.6；旧版备份 `dist\WPT Pad V1.0-old-20261210i`；快捷方式 `WPT Pad 2026 R1.0.6.lnk`
- 全量 **184 项 unittest** 通过；`wpt_ci.py` → `CI PASS`
