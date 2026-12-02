# WPT Pad Designer UI 测试记录 · 2026-12-02

> 浏览器实测 + AEDT/Icepak 实跑记录；UI 部分不调用 AEDT。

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

## 3.1 3D Bmax（A03）
- AEDT gRPC 的 `get_scalar_field_value` 报 `CalcStack`，不可用。
- 改用 `ansysedt.exe -ng -runscriptandexit` + IronPython `FieldsReporter`：
  `EnterQty B → CalcOp Mag → EnterVol <fer> → CalcOp Maximum → GetTopEntryValue`。
- BP 36 块拼装：最大 **74.3 mT**（`fer_tx_4_6`），扫描 36 块 **2.2 s**。
- DD：最大 **2.17 T**（`fer_rx`）；sq 357 mT；circular/rect 约 1.3/1.4 mT。
- 口径：1 A 矩阵激励、体积最大值（含边缘），**不是工作点/相位下的 Bmax**。
- A03 增加工作点线性估算 `B1A × max(iTx,iRx)`：
  - 估算 > Bs → **FAIL（实际必饱和）**；
  - 估算 ≤ Bs → **NOT_VERIFIED（饱和未建模）**。
- 3 kW BP：74.3 mT × 34.7 A = 2579 mT > Bs，A03 判 FAIL。
- 已写入 3D 结果 `bmax`，页面/PDF 显示；无 3D 时回退 2D Bmax。

## 4. Agent 框架
- 左侧辅助工具出现“Agent”一级标题与“预留能力”二级标题。
- 下拉 `#agentMode` 与按钮 `#agentRun` 均为 `disabled=true`。
- 不触发任何自动操作。

## 4.1 3D 参数扫描 k 曲线
- 扫描面板新增 SVG 折线图：k vs N/gap/freq/tf。
- 3 个测试点：3 个圆点、7 个文本、图表 `display:block`，0 console error。
- 少于 2 点自动隐藏。

## 4.2 DDQ 3D 原型（失败，已回退）
- `j3d_105353_1`：289×275，N=13，DDQ，mono。
- AEDT 报 `Failed to create boundary CoilTerminal C_tx_L_0`。
- 第二层 Q 与 D 的端子/几何干涉；已回退，DDQ 只保留分层预览，DD/BP 3D 恢复已验证路径。

## 4.3 B11 材料库 v1（初始记录；最新状态见 4.6）
- 新增 `materials.json`（13 项）与 `GET /materials.json` 端点。
- 页面下拉重建为 13 项；PC95 选中显示 `μ3300 · Bs 0.53 T`。
- PC95/PC47/3C97/3C95/3C94/PC200/SMC 已带 Steinmetz 近似（k/α/β，100 kHz/0.2 T 锚定）；`coreLossPv()` 优先用 Steinmetz，缺数据回退标量。
- 材料说明：`Steinmetz 近似，待厂家 Pv 曲线校核 → 铁损 NOT_VERIFIED`。
- 验收卡 B11：`Steinmetz 近似 / NOT_VERIFIED`。
- 0 console error；Pcore 正常（PC95 默认工况约 0.14 W）。
- 未完成：厂家 Pv 曲线插值、温度相关 Bs/μ、叠片系数修正。

## 4.4 热损耗映射（热闭环第一段）
- 铜损优先 2D Litz，铝损优先 3D `alu_loss`，铁损优先 2D 中值/2；`loss_src` 回显。
- 实测 `j3t_112006_1`：5/2/1 W，hottest 37.29 °C，损耗来源
  `2D Litz / 3D alu_loss / 2D 铁损中值/2`。
- B5 行：`单侧半模型 / TX+RX/辐射未建模 → NOT_VERIFIED`。
- 页面新增热网格选择（1/2/3，默认 3），随 `/thermal` 传入；粗网格仅诊断。
- 当时未完成：TX+RX 全模型、显式辐射、温度相关材料、接触热阻、样机标定；后续见 4.5/4.6。

## 4.5 热闭环第二段：TX+RX 全模型
- `solve_case_full`：TX 铝/TIM/磁板/PI/线圈 + 气隙 + RX 线圈/PI/磁板/TIM/铝；上下 HTC。
- 页面“热模型范围”默认 TX+RX 全模型；热网格 1/2/3。
- 实测 `j3t_113350_2`：对称 5/2/1 W，gap30，细网格；最高 **37.52 °C**；
  TX/RX 线圈 37.52/37.52 °C，磁板 37.51/37.51，铝板 37.41/37.41。
- B5 仍 NOT_VERIFIED：TX/RX 对称损耗、样机标定未做。

## 4.6 显式辐射 / 接触热阻 / 热态材料
- 新增显式外表面辐射：`ext_surf_rad=True`，`Steel-oxidised-surface`、视角系数 1、参考温度 25 ℃。
- 新增接触热阻：`HTC_eff=1/(1/HTC_conv+R_contact)`，默认 0。
- 实测 `j3t_120409_3`：TX+RX 全模型，5/5/2/1 W，Rcontact=0.001，
  显式辐射，细网格；HTC 27.52 W/m²K，最高 **37.06 °C**；
  TX/RX 线圈 37.06/37.06，磁板 37.04/37.04，铝板 36.95/36.95。
- 页面：辐射选择、接触热阻滑条、结果“辐射”行；0 console error。
- 浏览器内 `thermalLosses` 映射检查：注入 2D TX 10 W / RX 8 W、3D 铝损 6 W、2D 铁损 [2,4] W，
  输出 10/8/6/1.5 W，来源分别为 2D Litz TX / 2D Litz RX / 3D alu_loss / 2D 铁损中值/2。
- 页面材料库：13 项下拉正常；库内 5/12 完整；PC200 频段不匹配会提示
  “优选 700–4000 kHz，当前 85 kHz 超出范围”，避免把 B11 数据完整误当成适用。
- `wpt_material_check.py`：13 个 id 唯一、必填字段齐全、`pv_temp` 温度单调且 Pv>0、5 个非空气材料完整，退出 0。
- B11：5 个牌号已录入厂家 Pv 温度曲线 + Bs 25/100 ℃（PC95/PC47/3C95/3C97/PC200），
  `data_complete=true`，B11 PASS；PC95 Steinmetz α/β 采用厂家拟合 1.4919/2.4512；
  库内 5/12 完整（不含空气），其余仍 NOT_VERIFIED。
  PC200 参数修正为 μ800、Bs 480/410 mT、优选 0.7–4 MHz。
- 热态 μ 仅做诊断，不改变 25 ℃ 电磁基线。
- `coreLossPv` 抽查：PC95 100 kHz/0.2 T/100 ℃ = 280 kW/m³，25 ℃ = 350，
  85 kHz/0.2 T/85 ℃ = 222.7 kW/m³。
- PDF 主报告新增 Icepak 温度筛查段：模型范围/网格/辐射/接触热阻/TX-RX 温度/损耗来源。
  实测 `j3t_121212_4` 渲染报告含该段，0 console error；无热结果时显示“本次未运行 Icepak”。
- 网格敏感性：同一工况粗网格 `j3t_131030_5` 最高 **190.8 °C**，细网格 `j3t_120409_3` 为 **37.06 °C**；
  薄层（PI/TIM/磁板）粗网格严重高估，粗网格只能诊断，不能作为温度结论。
- 全模型分侧铜损：实测 `j3t_121212_4`（TX 5 W / RX 3.5 W，细网格）最高 37.36 ℃；
  TX/RX 线圈 37.36/35.32 ℃，磁板 37.35/35.31，铝板 37.25/35.24；0 console error。

## 4.7 3D 回归基线重跑（2026-12-02）
- 原因：基线 JSON 的 `code_sha256` 与当前 `wpt_bridge_3d.py` 不一致，`--check` 判 STALE；本次未改 3D 构建器，只重跑对齐哈希。
- `dd`：72.4 s，L 247.88 µH / M 88.69 µH / k 0.3578，Bmax 2169 mT。
- `circular`：410.5 s，L 69.54 µH / M 49.59 µH / k 0.7132，Bmax 1.312 mT。
- `sq`：493.0 s，L 195.50 µH / M 164.48 µH / k 0.8413，Bmax 357.3 mT。
- `rect`：509.9 s，L 240.61 µH / M 210.34 µH / k 0.8742，Bmax 1.42 mT。
- `wpt_3d_regression.py --check`：退出 **0**，四组代码哈希/工况/数值检查全部通过；L/M/k 与重跑前一致。

## 5. 控制台
- 页面加载、开关磁场、进度条测试、记忆保存/锁定/加载：0 console error。
- Python 编译检查：`wpt_bridge.py`、`wpt_bridge_3d.py`、`wpt_3d_worker.py`、`wpt_thermal_worker.py`、`wpt_icepak_thermal.py`、`wpt_3d_regression.py`、`wpt_material_check.py` 均退出 0。
