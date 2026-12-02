# WPT Pad Designer UI 测试记录 · 2026-12-02

> 浏览器实测；本轮未调用 AEDT。

## 1. 磁场示意叠加
- 3D 舞台 `#c3dov` + 轴截面 `#xsec` 同时显示动态磁力线。
- TX 单侧：轴截面 3 条青色虚线；TX+RX：6 条（青 + 紫）。
- 关闭“磁场”开关：轴截面 `.fieldline` 数量 0，`WPTView.view.field=false`。
- 重新开启：恢复 3 条/6 条，3D 叠加层继续动画。
- 控制台：0 error。
- 口径：示意图，不是 AEDT 求解场图。

## 2. 仿真进度条
- 在 3D 舞台底部 TX/RX 状态条下侧显示渐变条 + 百分比。
- 测试任务 `expectedMs=10000`：
  - 2.2 s 时 `#simProgBar.style.width = 21.6%`，`#simProgTxt = 22%`。
- 正常 2D/3D 任务预期值：2D 150 s、3D 360 s、Icepak 120 s。

## 3. 数据记忆
- 未仿真时保存按钮禁用；渲染一个 3D 结果后启用。
- 保存“加载测试”后 `memCount=1`，列表显示来源/L/k/job。
- 点击锁定后条目状态“已锁定”，删除按钮 `disabled=true`。
- 修改 gap=45 后点击加载，gap 恢复为 **30**。
- 测试后已清空 `localStorage['wpt.mem.v1']`。

## 4. Agent 框架
- 左侧辅助工具出现“Agent”一级标题与“预留能力”二级标题。
- 下拉 `#agentMode` 与按钮 `#agentRun` 均为 `disabled=true`。
- 不触发任何自动操作。

## 5. 控制台
- 页面加载、开关磁场、进度条测试、记忆保存/锁定/加载：0 console error。
