# V1.0.4 修复记录（导出 / 启动页 / 窄窗口 / 仿真动效）

> 日期：2026-12-10  
> 桌面版：`dist\WPT Pad`（快捷方式 `WPT Pad 2026 R1.0.4`）  
> 发布包：`dist\WPT-Pad-V1.0.4-win64.zip`

## 1. PDF / Word 导不出

### 根因

- **PDF**：按钮用 `window.open(blob:...)` 打开报告。pywebview 会把新窗口交给外部 Edge，但 `blob:` 只在 WebView2 会话内有效，外部 Edge 访问时得到 `ERR_FILE_NOT_FOUND`。
- **Word**：`a.download` 被 pywebview 默认设置 `ALLOW_DOWNLOADS=False` 拦截；浏览器里正常，桌面版不落盘。

### 修复

- PDF 改为应用内 `#reportWrap` + `#rpFrame.srcdoc` 预览，自动调用 iframe `print()`；用户可“打印 / 另存为 PDF”。不再创建 blob、不再打开外部 Edge。
- 启动器在两处（冷启动 / 热启动）设置 `webview.settings['ALLOW_DOWNLOADS'] = True`，Word `.doc` 走 WebView2 下载。
- 导出回归：`tests/test_wpt_export.py`：
  - PDF 点击后 `#reportWrap` 为 `flex`，iframe `srcdoc` 含报告；
  - Word 触发下载，文件名 `.doc`，无 failure；
  - 单侧工程 `k` / `M` 显示“—”，M 备注“单侧模型不适用”。

## 2. 启动页两行与行距

- `正在检测 AEDT 并启动桥接…` 与 `首次启动最长约 180 秒` 从左右一行改为上下两行居中。
- 所有文字 `line-height` 压到 **1.3**（小于 1.5 倍字高），块间距同步收紧。
- 版本显示 `2026 R1.0.4`。

## 3. 3D 视口窄窗口重叠

- 原因：仿真状态胶囊绝对居中，与左上视图按钮、右上参数按钮同一行；窗口不最大化时宽度不足。
- 修复：给 `.stage` 加容器查询：
  - `≤900px`：仿真胶囊下移到 50px，进度条到 88px；
  - `≤680px`：视图/参数按钮收缩，仿真胶囊改为左右贴边、隐藏副标题，图例缩小；
  - `≤480px`：隐藏图例，进一步压缩按钮。
- 回归：`tests/test_wpt_stage_overlay.py` 在 1280×800 下断言胶囊在视图/参数按钮下方，进度条不压胶囊。

## 4. “运行所选仿真”工作特效

- 运行中按钮加：
  - 旋转指示 `btnspin`；
  - 横向扫描高光；
  - 文案 `仿真运行中…`；
  - `aria-busy="true"`。
- 结束后恢复原文案，`setSimLock(false)` 负责复位。
- 回归：`tests/test_wpt_stage_overlay.py` 断言 busy 类、文案、aria、禁用态与恢复。

## 5. 单侧结果总览

- 02 结果总览原先把解析模型的 `k`、`M` 当成结果显示，单侧/裸线圈也会出现 0.754 / 25.0 µH。
- 现在单侧（`side=tx/rx`）强制 `k`/`M` 为“—”，M 卡片备注“单侧模型不适用”；需要 M/k 必须跑 TX+RX 或对比模式。

## 6. 发布与桌面

- 桌面目录：`dist\WPT Pad` 已替换为 V1.0.4；旧版备份 `dist\WPT Pad V1.0-old-20261210e`。
- 快捷方式：`WPT Pad 2026 R1.0.4.lnk`（旧 1.0.3 快捷方式已删除）。
- 应用标题/顶栏：`2026 R1.0.4`。
- 发布包：`dist\WPT-Pad-V1.0.4-win64.zip`
  - SHA256 `4be9ffbdcd4fe53f297ae51eb2854fdec9f3f14611e2f73c6fe97c8a31ad749a`
  - 17,106,284 B；1139 个文件
- 干净目录 1138 项哈希匹配；`verify_release.ps1 -Full` 真实 2D `47.7 s`，`RELEASE SMOKE PASS`。
- 全量 **182 项 unittest** 通过；`wpt_ci.py` → `CI PASS`。

## 7. 边界

- 热签核仍 `NOT_VERIFIED`。
- 阵列、DD、DDQ 仍锁定，属于 2026 R2。
- PDF 仍是浏览器打印链路；最终 PDF 由 Edge/WebView2 打印引擎生成，未引入第三方 PDF 库。
