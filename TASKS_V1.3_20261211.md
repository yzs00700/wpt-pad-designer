# WPT Pad V1.3 开发任务清单（2026-12-11 整理，2026-12-14 更新）

> **2026-12-14 进度：任务 1–4 已完成并通过回归（187 项 unittest + wpt_ci PASS）。**
> 剩余：发布打包/版本号（1.3）、payload 的 `rx` 块（可选，下一版桥接用）、AEDT/热分侧（下一版）。

> 用途：下周直接按本文继续开发；每项都含文件位置、改法、验收。
> 原则：改 `wpt-views-*.js` 后必须跑 `build-views.ps1`；改 `wpt-payload.js` 后必须跑 `build_payload.py --write`；不手改生成物。

---

## 一、今天已完成（源码已改）

### 1. 首屏只算一次（性能）
文件：`wpt-pad-designer.html`

- `applyMaterials(data, opts)`（约 5326-5387）：
  - 新增材料内容签名 `window.__MAT_SIG = version|materials|stored`；签名相同直接返回 `false`，不再触发 `update()`；
  - 新增 `opts.skipUpdate`，只应用数据不重算。
- 启动块（约 11496-11510）：
  - 顺序改为「应用内联材料（skipUpdate）→ 单次 `update()` → `fetch('/materials.json')`」；
  - `materials.json` 与内联一致时由签名跳过，不再触发第二次/第三次全量计算与重绘；
  - 新增 `window.__WPT_READY__ = true`（测试/诊断用）。
- 效果：首屏 `update()` 从 3 次降为 1 次（材料一致时）。

### 2. 并行改动（下周开工前先验收）

以下三组改动由并行任务完成，改的是源文件，**需要先跑一次构建再验收**：

| 组 | 文件 | 内容 |
|---|---|---|
| A | `wpt-views-5.js`、`wpt-views-4.js` | WebGL 改为幂等懒加载 `ensureGL()`（`initGL` 不再在解析期执行）；新增 `WPTView.refreshTheme()`（只重绘 3D+2D，不重新布局、不重建网格） |
| B | `wpt-views-3.js`、`wpt-views-2.js` | 轴截面/平面图/散热筋的板件宽度改按 `plateShapeOf(d)`（`ferShape`）判定，不再用线圈形状 |
| C | `wpt_launcher.py`、`wpt_bridge.py` | 快捷方式检查改标记文件+后台线程；桥接探测去重；`wait_ready` 退避；新增 `_expose_native_ui`（主题/数据目录/日志/关于/退出）；`AEDT_INFO` 懒加载 |

验收命令见「三、构建与验证」。

---

## 二、下周任务（按顺序）

### 任务 1（P0）主题切换收尾

**目标**：黑/白/科技切换 ≤150 ms，无整页缓变，原生标题栏即时变色。

1. `wpt-pad-designer.html: initTheme.apply`（约 11092-11105）
   - `if(window.WPTView&&state.last) WPTView.update(state.last);` 改为
     `if(window.WPTView&&state.last){ if(WPTView.refreshTheme) WPTView.refreshTheme(); else WPTView.update(state.last); }`
   - 切换瞬间给 `document.documentElement` 加 `theme-swap` 类，`requestAnimationFrame` 两次后移除。
2. CSS 过渡收敛（`wpt-pad-designer.html`）
   - 44-46 行：删除 `body` 的 `color` 过渡（保留 background 或一起删）。
   - 68、70 行：`.side`/`.res` 删除 `background/border-color` 过渡。
   - 209 行 `input/select`、481 行 `.btn`、289 行 `.seg button`、113 行 `.themes button`：把 `transition:.16s` 收窄为 `transition:border-color .12s, box-shadow .12s`。
   - 新增：`.theme-swap *{transition:none!important}`。
3. 原生同步（`wpt_launcher.py`）
   - 确认 `_expose_native_ui` 在两处 `create_window` 后调用；页面 `syncNativeTheme` 已能在点击时即时生效。
   - `_native_theme_watcher` 只作兜底（启动后短时间内轮询），不要无限 1.5 s 轮询。
4. 可选：`pal2d()`（`wpt-views-3.js` 约 39 行）增加 tech 分支（当前 tech 复用深色）。

**验收**：三主题各切 5 次，无整页缓变/闪烁；DevTools 确认无 `buildScene`；原生标题栏颜色即时变化。

---

### 任务 2（P0）矩形线圈：板件跟随矩形 + 可手动改圆/方

**目标**：矩形线圈时磁板/绝缘/TIM/铝板/外壳在 xparam、2D 截面、2D 平面、3D、报告里全部按「长×宽」；手动改圆后全部变 Ø；可一键恢复跟随。

1. `wpt-pad-designer.html`
   - 10603 `dimOf` 改为统一 `plateDim(d, size, sizeL, thickness)`：
     - `ferShape==='round'`（或 `plateShapeOf` 回退为圆）→ `Ø size`；
     - 方形 → `(sizeL||size)×size`；
     - `sizeL` 缺失回退 `size`。
   - 10624 绝缘：`'Ø'+d.Dfer` → `plateDim(d, d.Dfer, d.DferL||d.Dfer, d.ins)`。
   - 10626 导热：`d.timD+'×'+d.timL` → `plateDim(d, d.timD, d.timL||d.timD, d.tim)`（统一「长×短」）。
   - 9940 报告 TIM 行同样按 `plateDim`。
   - 6612-6619、6727-6740 参数读数统一复用 `plateDim`。
2. 跟随逻辑
   - 1238-1241 `#ferShapeSel` 增加「跟随线圈」选项（或 4.3 区域加复选框 `ferShapeFollow`）。
   - 7046-7052：点圆/方时 `state.ferShapeManual=true`，取消跟随。
   - 7163-7166：线圈形状切换时，`!ferShapeManual` 才自动同步；选「跟随」时置 `ferShapeManual=false` 并立即按 `state.shape` 推导。
   - 6415 `readInputs()`、9121-9123 `applyInput()`：保留 `ferShapeManual`/follow 双向同步，工程保存/加载不丢。
3. 视图（并行任务 B 已改，验收后如需微调）
   - `wpt-views-3.js` 轴截面/尺寸文字/平面图包围盒按 `plateShapeOf`；
   - `wpt-views-2.js` `buildFins` 裁剪按 `plateShapeOf`。
4. 报告层表（9933-9946）与判定提示（6686）检查口径一致。

**验收**：
- 矩形工程（300×220）：xparam 显示 `磁板 300×220`、`绝缘 300×220`、`导热/铝板/外壳` 均为长×宽；2D 截面层宽为长边。
- 手动圆形：全部变 `Ø`，2D 截面变短边；线圈仍矩形。
- 圆形线圈+手动方板：板件长×宽、线圈 Ø。
- 旧工程加载不报错，跟随状态可保存/恢复。

---

### 任务 3（P0）顶部工具条 + 撤销/重做 + 快速保存

**目标**：去掉原生「文件/帮助」，页面顶行提供图标工具组；撤销/重做覆盖所有参数改动；保存参数/结果/两者三种模式可用。

1. 原生侧（`wpt_launcher.py`）
   - 两处 `webview.start(..., menu=_app_menu(...))` 改为 `menu=None`；保留 `_app_menu` 函数与中文字面量（`test_wpt_installer.py` 依赖），作为 expose 失败时的兜底。
   - `_expose_native_ui` 已暴露：`set_native_theme`、`open_data_dir`、`open_logs`、`about_app`、`quit_app`。
2. 页面顶栏（`wpt-pad-designer.html` 848-871）
   - `.tb-mid` 放入工具组：`文件▾`、`帮助▾`、`保存▾`（保存工程 / 仅保存参数 / 仅保存结果）、`撤销`、`重做`、`刷新`。
   - 图标用内联 SVG（16-18px）+ `title` 提示；样式沿用 `.btn/.tb-tools` 主题变量。
   - 菜单开合：点击外部/Esc 关闭；键盘可达（Tab/Enter）。
   - 文件菜单转发到现有按钮：`#newProjectBtn`、`#projOpenFile`、`#saveBtn`、`#export`；原生动作走 `window.pywebview.api.*`（`pywebviewready` 后可用，降级提示「仅桌面版」）。
3. 刷新
   - 11409-11416 抽成全局 `function wptReload(){...}`（保留 `simLocked` 确认），工具条按钮与旧按钮都调用它；旧 `#reloadBtn` 从 `.expandtools` 移除。
4. 撤销/重做（快照栈）
   - 新增 `HIST={stack:[],i:-1,suspend:false}`；在 `update()`（6458）里 `const inp=readInputs()` 之后 `historyPush(inp)`：
     - `suspend` 时跳过；与栈顶相同跳过；500 ms 内合并；上限 100。
   - `undo/redo`：`HIST.suspend=true; applyInput(JSON.parse(stack[i±1])); ...`；恢复后 `HIST.suspend=false`。
   - 挂 `window.WPTEdit={undo,redo}`；监听 `Ctrl+Z`/`Ctrl+Y`（避免与输入框冲突：焦点在 input/textarea 且非 shift 时仍走浏览器原生撤销，可按需判断）。
5. 保存
   - 「保存工程」复用 `saveEngineeringFile(false)`（9238，已含参数+结果+runs 去重）。
   - 「仅保存参数」新增 `saveParamsOnly()`：POST `/projects/save`，`project.input=readInputs()`（后端 `wpt_projects.py` 只强制要求 `input`）。
   - 「仅保存结果」：`snapshotResults()` + `persistActiveProject()`；无活动工程时提示先保存工程。

**验收**：
- 桌面版无原生菜单；顶行图标组可用；文件/帮助全部动作正常；刷新在顶行。
- 撤销 10 步、重做 10 步结果一致；滑块拖动只产生少量历史（合并生效）。
- 三种保存模式后重新打开工程，参数/结果符合预期。

---

### 任务 4（P1）TX/RX 分开设置（仅 UI + 预览 + 保存兼容）

**目标**：默认联动（行为与 V1.2 完全一致）；开启后 TX/RX 几何/绕组/板件可不同，2D/3D 预览正确，工程可保存/恢复。**本轮不改 AEDT 3D/热/报告分侧。**

1. 数据模型（`wpt-pad-designer.html`）
   - `state`（6377）增加 `rxEnabled:false`、`rx:null`。
   - `readInputs()`（6393-6416）仅在 `rxEnabled` 时输出 `rx`（白名单覆盖键，缺省不写空对象）。
   - `applyInput()`（9088-9227）恢复 `rxEnabled/rx`；旧工程无 `rx` → 联动。
2. 计算
   - 新增 `computeSidePair(inp)`：`d.tx = computeCore(txInput)`；`d.rx = linked ? d.tx : computeCore(rxInput)`；`d.rxLinked`。
   - 顶层字段保持等于 TX（旧调用点零改动）。
   - 系统量：`M = k√(L1·L2)`、`Ploss = Pplate_tx + Pplate_rx`；`topoSim` 分 `L1/L2/R1/R2`（新增 `topoSimAsym`，不改 `computeCore` 公式）。
   - 单侧 `tx/rx` 仍不显示 k/M（沿用现有逻辑）。
3. UI
   - 新增「接收端 RX 设置」区（或 4.1 旁「参数分离」开关 + 编辑对象选择）。
   - 字段白名单：shape、N、OD/ID、rect 长宽、litz、磁板/绝缘/导热/铝板/外壳的开关/尺寸/材料。
   - 「从 TX 复制」按钮；关闭分离时保留覆盖数据但不参与计算。
4. 视图
   - `wpt-views-2.js`：`buildPad(meshes, d.tx, 'tx')`、`buildPad(meshes, d.rx, 'rx')`。
   - `wpt-views-3.js`：轴截面/平面图 TX/RX 各用自己的宽度/叠层；`gap/dx/dy/tilt` 仍共享。
   - `wpt-views-5.js` `sceneKey()` 加入每侧几何与 `rxLinked`（否则缓存不刷新）。
   - xparam 分侧时输出 TX/RX 两列（窄窗口降级单列）。
5. Payload（`wpt-payload.js`，改后跑 `build_payload.py --write`）
   - 顶层仍单套（TX/联动值）；分离时追加 `rx` 块。
   - `losses()` 的 `coilRx` 优先 FEM `stranded_loss_rx` → `d.rx.Pcu` → 原回退。
   - 不改 `wpt_bridge_3d.py`/`wpt_bridge.py`/热 worker；UI 标注「分侧预览，仿真按 TX/联动几何」。
6. 持久化
   - 工程保存自动带 `input.rx`；成功 run 记录（9256）补 `input` 快照；`loadRun`（9482）先恢复 input 再恢复 results。

**验收**：
- 默认联动：与 V1.2 行为一致，旧工程打开正常。
- 分离：改 RX 匝数/形状/磁板后，TX 预览不变、RX 预览变化；both/compare 两块不同。
- 保存→重开：`rxEnabled/rx` 完整恢复。
- 2D/3D 求解请求仍成功；payload 顶层字段不变。

---

### 任务 5（收尾）回归、构建、发布准备

1. 构建：
   ```powershell
   powershell -NoProfile -ExecutionPolicy RemoteSigned -File build-views.ps1
   python build_payload.py --write
   python build_payload.py --check
   ```
2. 回归：
   ```powershell
   python -m unittest discover -s tests -v
   python wpt_ci.py
   ```
   重点：`test_wpt_core_golden`、`test_wpt_shape_field_regression`、`test_wpt_verdict_single_side`、`test_wpt_export`、`test_wpt_projects_ui`、`test_wpt_payload_build`、`test_wpt_page_contract`、`test_wpt_installer`。
3. 手工验收：启动计时、三主题、矩形/圆形、工具条、撤销重做、保存加载、TX/RX 联动与分离。
4. 发布：更新 `PROJECT_STATUS.md`、修复记录、`tools/package_vXX.py`；版本号按两位递增（1.3）。

---

## 三、构建与验证

```powershell
cd E:\Personal\Documents\Trae-CN\default
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\build-views.ps1
python build_payload.py --write
python build_payload.py --check
python -m unittest discover -s tests -v
python wpt_ci.py
```

- 视图改动只在 `wpt-views-1..5.js`，构建后自动内联进 `wpt-pad-designer.html`。
- payload 改动只在 `wpt-payload.js`，构建后写入 `WPT_PAYLOAD_START/END` 块。
- 不手改 `wpt-views.js`、HTML 内联块。

## 四、红线（不要做）

- 不做 AEDT 3D/2D/热/报告分侧（下一版）。
- 不改 `computeCore` 的 L/M/k/损耗公式（分侧用新增 helper）。
- 不改 `DD_PAUSED`（DD/DDQ/阵列保持锁定）。
- 不宣称热签核（保持 `NOT_VERIFIED`）。
- 不做原生菜单加图标/无边框标题栏（已定页面自绘工具条）。
- 不放宽或删除现有测试断言。

## 五、今日末状态（2026-12-11 收工）

已完成并验证：

- `wpt-pad-designer.html`：材料签名 + 首屏单次 `update()`（3→1 次）。
- 视图 A：`wpt-views-4.js` 幂等 `ensureGL()`（并修复「懒加载后首次场景未上传」）；`wpt-views-5.js` 新增并导出 `WPTView.refreshTheme()`、`init()` 不再在解析期初始化 GL。
- 视图 B：`wpt-views-3.js` 轴截面/尺寸文字/平面包围盒改按 `plateShapeOf(d)`；`wpt-views-2.js` 散热筋裁剪同步。
- 原生 C：`wpt_launcher.py` 快捷方式标记+后台线程、桥接探测去重、`wait_ready` 退避、新增 `_expose_native_ui`（主题/数据目录/日志/关于/退出）；`wpt_bridge.py` `AEDT_INFO` 懒加载。

构建与检查结果：

- `build-views.ps1`：PASS（内联块 104,968 → 105,094 字符）。
- `python -c "ast.parse(...)"`：`wpt_launcher.py`、`wpt_bridge.py` 均 OK。
- 无头页面冒烟（Playwright + 本地静态服务）：`__WPT_READY__=true`、`WPTView.refreshTheme` 存在、3D 场景正常渲染（11,888 三角形），无 JS 页面错误（仅无桥接时 `/detect` 等 2 个 404，属预期）。
- 回归子集：`test_wpt_page_contract`、`test_wpt_installer`、`test_wpt_core_golden` 共 28 项全部通过。

尚未完成（下周任务 1-4）：

- 主题切换还没接到 `refreshTheme()`，CSS 过渡未收敛（任务 1）。
- 矩形绝缘只改了视图层；xparam/`dimOf`/报告/`ferShape` 跟随 UI 还没改（任务 2）。
- 顶部工具条、撤销/重做、快速保存未开始（任务 3）。
- TX/RX 分侧未开始（任务 4）。
- 全量 187 项 unittest 与 `wpt_ci.py` 未跑（下周开工先跑一遍）。

---

## 六、2026-12-14 完成情况

### 任务 1（主题切换）
- `initTheme.apply` 改调 `WPTView.refreshTheme()`（不重新布局、不重建网格/字符串）；切换瞬间加 `html.theme-swap` 两帧禁用过渡。
- CSS 收敛：去掉 `body` 的 color 过渡、`.side/.res` 与 `.card` 的背景过渡；`input/.btn/.seg/.themes` 改为只过渡交互属性。
- 冒烟：三主题切换 6 次，三角形数不变、0 console error、`theme-swap` 自动移除。

### 任务 2（矩形绝缘跟随）
- xparam 改统一 `dimOf`：绝缘/导热不再写死 `Ø`，按板件形状输出 `长×宽×厚`（实测绝缘 350×300、导热 340×291）。
- 报告层表 TIM 行按 `ferShape` 输出。
- 磁板形态新增「跟随线圈」选项；`computeCore`/`readInputs`/`syncFerUI` 在 `ferShapeManual=false` 时按线圈形状推导；手动圆/方可一键恢复跟随。
- 形状-磁场回归 2 项通过。

### 任务 3（顶部工具条 + 撤销/重做 + 快速保存）
- 原生菜单移除（`wpt_launcher.py` 两处 `menu=None`），保留 `_app_menu` 供测试与兜底。
- 页面顶栏：`文件▾ / 帮助▾ / 保存▾`（保存工程、仅保存参数、仅保存结果）+ 撤销/重做/刷新图标；刷新已从 `.expandtools` 移到顶行。
- 撤销/重做：快照栈（500ms 合并、上限 100），挂 `update()`；`Ctrl+Z / Ctrl+Y`；按钮置灰同步。
- 保存：`saveParamsOnly()`、`saveResultsOnly()` 新增；工程保存复用原逻辑。
- 冒烟：撤销/重做形状切换正确、菜单开合正常、0 error。

### 任务 4（TX/RX 分开设置，本轮 UI + 预览 + 保存）
- 数据：`state.rxEnabled/rx`；`readInputs` 输出 `rx`（仅启用且有覆盖）；`applyInput` 兼容旧工程（无 `rx` = 联动）。
- 计算：`computePair()` — 两侧各自 `compute()`；分侧时 `k=√(k_tx·k_rx)`、`M=k√(L_tx·L_rx)`、`Ploss` 相加；顶层字段仍等于 TX。
- 视图：`wpt-views-2.js` 按 `d.tx/d.rx` 建两块板；`wpt-views-3.js` 轴截面按侧取宽度/叠层；`sceneKey` 加入两侧几何与 `rxLinked`。
- UI：左侧新增「TX / RX 分开设置」面板（形状、匝数、OD/ID、矩形长宽、磁板短边/长边/厚度、板件形状、从 TX 复制）。
- xparam：分侧时 TX/RX 两列层表（窄窗口降级单列）。
- 持久化：工程保存带 `input.rx`；仿真 run 记录补 `input` 快照；`loadRun` 先恢复输入再套结果。
- 说明：本轮 AEDT 2D/3D 与热仍按 TX（或联动）几何计算，界面已注明。

### 验证
- `python -m unittest discover -s tests`：**187 项全部通过**（含 CHAIN CHECK）。
- `python wpt_ci.py`：**CI PASS**（contract + UI payload + stored 2D/3D + chain evidence）。
- 无头冒烟：首页/主题/工具条/分侧 4 组，均 0 page error（仅无桥接时 `/detect` 404，属预期）。

### 待办（下一版）
- 发布打包：版本号改 1.3、`tools/package_vXX.py`、`PROJECT_STATUS.md`、修复记录、zip/SHA。
- `wpt-payload.js` 的 `rx` 块（供下一版桥接分侧使用）。
- AEDT 3D/2D、Icepak、报告的分侧求解与分侧结论。
