# WPT Pad Designer · 2026-12-03 测试报告（DDQ 3D 两层 + DD 基线修正）

## 1. 今日结论

- DDQ 3D 两层模型（D 下层橙色、Q 上层蓝色，D 引线 +Y、Q 引线 -Y 经外侧走廊）已在 AEDT 2025 R2 Maxwell 3D 中跑通。**最终数值以第 9/10 节“真实多匝螺旋”为准**：
  - 495×275 TX+RX 16 端子：`L_D=52.86/47.85 µH`、`L_Q=17.76/21.57 µH`、`M_DQ=-0.69/-0.68 µH`、`M_DD=31.65 µH`、`k_DD=0.6293`、`M_QQ=14.40 µH`、`k_QQ=0.7356`，2/4 passes，837.4 s，`ui3d_ddq_130008.aedt`。
  - 495×275 TX 单侧 D+Q：`L_D=41.30 µH`、`L_Q=11.78 µH`、`M_DQ=-0.50 µH`、`k_DQ=-0.0228`，4/4 passes，311.9 s。
  - 第 4 节的 400×220 `49.71/92.05 µH` 与 495×275 `93.29/176.04 µH` 是**等效实体绕组**口径（单匝宽带 + conductors_number=N），已被真实螺旋取代，只保留作历史对照，不得再用于签核。
- D/Q 修正极性后呈**正交**：`M_DQ` 由旧值 4.64 µH（Q 后瓣接反）降到 ≈0；这是 DDQ 的设计目标，不是丢结果。
- **重要修正**：DD 3D 旧基线 `247.88 µH` 实际把每个 D 环的两个端子当成两组串联线圈，等效 12 匝/环（设计 6 匝/环），电感被放大 4 倍。已按每端子 3 匝修正：
  - 新 DD 基线：`L=59.82 µH`、`M=22.17 µH`、`k=0.3707`、`Bmax=1085 mT`，74.2 s。
  - 修正后 DD 的 D 层与 DDQ 的 D 层量级一致（DD 59.82 vs DDQ 引线修正前 69.87，差值为 DDQ 更长的 +Y 引线）。
- 四组 3D 回归（circular / dd / sq / rect）全部通过，`--check` 全绿。

## 2. DD 3D 匝数错误与修正依据

### 2.1 现象

同一 210×190 跑道弧线、同一 6 导体/端子：

| 模型 | 端子数/绕线 | 1 导体/端子的 L_raw | 6 导体/端子的 L_raw |
|---|---:|---:|---:|
| DD 单环 | 2 | 3.54 µH | 127.58 µH |
| DDQ 单瓣 | 2 | 1.06 µH | 38.23 µH |

两条弧线体积一致（DD 环 83,114 mm³，DDQ 瓣 87,514 mm³，差值仅为引线体积），说明差异不是几何，而是 AEDT 对“同一环两个 CoilTerminal”的计匝方式：

- DD 环：两个端子被当成两组串联线圈，1 导体/端子 = 2 匝；6 导体/端子 = 12 匝。
- DDQ 瓣：两个端子按一组线圈计，6 导体/端子 = 6 匝。

### 2.2 修正

DD 构建器把每个端子的导体数改为 `3`（每环 2×3=6 匝），并同步更新说明。实测 DD 单环 3 导体/端子 = **31.89 µH**，正好是 127.58 的 1/4，确认修正有效。

### 2.3 新旧 DD 基线

| 项 | 旧值（12 匝/环） | 新值（6 匝/环） | 说明 |
|---|---:|---:|---|
| L | 247.88 µH | **59.82 µH** | 4.14× 修正 |
| M | 88.69 µH | **22.17 µH** | 4.00× 修正 |
| k | 0.3578 | **0.3707** | 基本不变（引线修正口径） |
| Bmax@1A | 2169 mT | **1085 mT** | 随匝数减半 |

## 3. DDQ 3D 模型与端子

- 文件：`wpt_bridge_3d_ddq.py`（独立模块，DD/BP 路径不动）。
- 两层：
  - D 层：左右两个跑道，缺口在 +Y，两根引线平行从 +Y 引出，端子面在 `y=+RB`。
  - Q 层：前后两瓣，缺口朝中心；四根引线经中央开口转到外侧走廊，再下到 `y=-RB`。
- 端子清单（TX+RX 共 16 个，单侧 8 个）：
  - `C_D_tx_L_0/1`、`C_D_tx_R_0/1`、`C_Q_tx_F_0/1`、`C_Q_tx_B_0/1`
  - `C_D_rx_L_0/1`、`C_D_rx_R_0/1`、`C_Q_rx_F_0/1`、`C_Q_rx_B_0/1`
  - 每个 `Conductor number=6`，端子面均为 4×4 mm。
- 模型对象（17 个，取自 AEDT 模型树）：Region、alu_tx/rx、tim_tx/rx、fer_tx/rx、pi_tx/rx、8 个线圈实体。
- 极性修正：D 右瓣、Q 后瓣翻转（`flipR=1`），D/Q 均取同向串联；Q 后瓣修正使 `L_Q` 由 38.09 升到 119.58 µH（495×275 TX 单侧），同时把 `M_DQ` 从 7.55 降到 0.06 µH。

## 4. AEDT 实测结果（等效实体绕组 · 已作废，仅历史对照）

> 本节 `conductors_number=N` + 单匝宽带的等效实体绕组结果，不能代表真实多匝螺旋。真实螺旋见第 9/10 节。

### 4.1 400×220 TX 单侧（等效绕组）

| 指标 | 数值 |
|---|---:|
| L_D | 49.71 µH |
| L_Q | 92.05 µH |
| M_DQ | -0.01 µH |
| k_DQ | -0.0001 |
| Bmax@1A | 38.36 mT |
| 收敛 | 4/4 passes，Normal Completion |
| 时间 | 68.7 s |

### 4.2 495×275 TX+RX 全模型（等效绕组，已作废）

| 指标 | TX | RX |
|---|---:|---:|
| L_D | 93.29 µH | 93.08 µH |
| L_Q | 176.04 µH | 175.43 µH |
| M_DQ | 0.03 µH | -0.01 µH |
| k_DQ | 0.0002 | -0.0001 |

| 互感/耦合 | 数值 |
|---|---:|
| M_DD | 55.88 µH |
| k_DD | 0.5997 |
| M_QQ | 121.28 µH |
| k_QQ | 0.6901 |
| Bmax@1A | 74.79 mT（fer_tx） |
| 收敛 | 4/4 passes，Normal Completion |
| 时间 | 100.3 s |

说明：
- DDQ 的 D 层是“两瓣同缺口朝 +Y”的平移结构，不是 DD 的左右镜像双 D；因此 `k_DD=0.600` 与 DD 的 0.371 不同，这是拓扑差异，不是求解错误。
- DDQ 全模型的 RX 叠层含 Q 层，且 RX 磁板位置更高；TX D 层受到 RX 磁板/铝板加载，`L_D` 比 TX 单侧高约 34%。
- `M_DQ≈0` 是 D/Q 正交的结果；报告里保留该行，避免把“正交”误读成“未提取”。

## 5. 四组 3D 回归（AEDT 2025 R2）

| 工况 | L (µH) | M (µH) | k | 时间 (s) | 结果 |
|---|---:|---:|---:|---:|---|
| circular | 69.54 | 49.59 | 0.7132 | 443.3 | ✅ |
| dd | 59.82 | 22.17 | 0.3707 | 74.2 | ✅ |
| sq | 195.50 | 164.48 | 0.8413 | 526.7 | ✅ |
| rect | 240.61 | 210.34 | 0.8742 | 541.9 | ✅ |

- `wpt_3d_regression.py --check` 全部通过，报告写入 `regression_3d_report.md`。
- circular 与 2D FEM 偏差：L −4.2%、k +0.0066，在 ±15% / ±0.05 内。
- sq/rect 与解析筛查基线偏差：L +20.2% / +20.9%，k +0.131 / +0.098，在 25% / 0.15 内；解析值不是 3D 签核值。

## 6. UI / 报告 smoke test

浏览器打开 `http://127.0.0.1:8765/`：

- 页面加载 0 console error。
- 选择 DDQ 后：`data-v="ddq"` 按钮 `class="on"`，`solve3dBtn` 可用，`stat3d` 显示“3D 真模型（圆形/方形/矩形/DD/DDQ/BP）”。
- 用本次 495×275 TX+RX 结果调用 `render3d`：表格正确显示
  - `L_D 93.29 µH`、`L_Q TX 176.04 / RX 175.43 µH`
  - `M_DQ TX 0.03 / RX -0.01 µH`、`k_DQ TX 0.000 / RX -0.000`
  - `M_DD 55.88 µH`、`k_DD 0.600`
  - 模型范围、磁板拼块 2 块、17 个对象清单、12 匝、D/Q 引线修正、4/4 passes、Bmax。
- `reportHTML` 与 `singleCoilReportHTML` 均无异常，包含 L_D/L_Q/M_DQ；0 console error。

## 7. NOT_VERIFIED / 限制

以下项目本次**未签核**，不得用近似值冒充：

1. **DDQ 磁板 Bmax / A03 工作点**：DDQ 的 Bmax@1A 为 74.8 mT，而修正后 DD 同量级 D 层为 1085 mT，差 14×；两者网格/角点不同，`Maximum` 对网格敏感。A03 的 `B1A×max(iTx,iRx)` 只能作趋势，绝对 Bmax 需统一网格/固定点探针后再签核 → `NOT_VERIFIED`。
2. **DDQ 铁损/磁滞损耗**：`fer_mu3300` 无 85 kHz、实际 B 下的 Pv 曲线，未计算 → `NOT_VERIFIED`。
3. **DDQ 铜损/铝损/温升**：本次只跑 L 矩阵，未做损耗/热闭环；Icepak 热模型未对 DDQ 重跑 → `NOT_VERIFIED`。
4. **3D 场图/截图**：非图形会话只返回 L/M/k；`audit.errors` 已注明“3D 图像导出需 AEDT 图形模式”。模型/结果对象清单已从 AEDT 模型树读取。
5. **DD 4× 修正的影响**：旧报告/PDF 中的 DD 247.88 µH 应视为 12 匝/环的旧口径；新报告请使用 59.82 µH。DD 无 2D 真模型基线，本次只做 3D 数值合法性与回归一致性检查，不是实测签核。

## 8. 证据与复现

- DDQ 单侧结果：`ddq3d_tx_result.json`（400×220）、日志 `ddq3d_tx_400_flip.log`。
- DDQ 全模型结果：`ddq3d_both_result.json`（17 个对象、16 个端子面、L/M/k）。
- DD 修正与单环/单匝探针：`validation_3d_dd.json`、日志 `dd_tx_only.log`、`dd_one_ring.log`、`one_turn_1.log`、`dd_half.log`。
- 四组回归：`validation_3d_circular.json`、`validation_3d_dd.json`、`validation_3d_sq.json`、`validation_3d_rect.json`、`regression_3d_report.md`。
- 复现命令（AEDT Python）：

```powershell
$py='D:\ANSYS2025R2\ANSYS Inc\v252\AnsysEM\commonfiles\CPython\3_10\winx64\Release\python\python.exe'
cd 'E:\Personal\Documents\Trae-CN\default'
& $py test_ddq3d.py          # 400×220 TX 单侧
& $py test_ddq3d_both.py     # 495×275 TX+RX
& $py wpt_3d_regression.py --run dd
& $py wpt_3d_regression.py --check
```

---

**结论**：DDQ 3D 两层模型、16 个端子面已由 AEDT 实际求解；最终真实螺旋值为 `L_D=52.86/47.85 µH`、`L_Q=17.76/21.57 µH`、`M_DQ=-0.69/-0.68 µH`、`M_DD=31.65 µH`、`M_QQ=14.40 µH`（第 10 节）。DD 旧基线的 4× 匝数错误已修正；第 4 节的等效绕组值已作废。铁损、热、绝对 Bmax 与 3D 场图仍为 `NOT_VERIFIED`，未冒充完整签核。

## 9. 2026-12-03 下午：真实螺旋 3D（等效绕组口径作废）

> 第 1–8 节的 DD 59.82 µH、DDQ 93.29 µH 等是“单匝宽带 + conductors_number=N”的**等效实体绕组**口径；本节是**真实多匝螺旋**的实际 AEDT 结果，两者不可混用。

### 9.1 0.23 µH 的错误与修正
- 用 bundleOD=7.39 mm 做线径、turnIns=0.2 mm 做匝隙时，匝间净距只有 0.24 mm；4 passes/8% 的自适应网格无法分辨，匝间被网格短路，单瓣 L 只有 0.23 µH。
- 改为 copperEqD=4.0 mm 做铜导体、bundleOD+turnIns=7.59 mm 做节距（净距 3.59 mm）后，网格能分辨匝间；单瓣 6 匝 L=20.02 µH。

### 9.2 单瓣 6 匝螺旋实测（495×275，TX 单侧，无 Q）
| 项 | 数值 |
|---|---:|
| 模型 | 超椭圆连续螺旋，6 匝，4.0 mm 铜，7.59 mm 节距，径向 49.5 mm |
| 线圈 | 单 D 瓣，外端 +Y 出线；内端孔内下行 → 竖直过孔 → 抬高回流到 +Y |
| conductors_number | 1（几何本身就是 6 匝） |
| 端子面 | 2 个（y=+RB，4×4 mm） |
| L_D | **20.02 µH** |
| 引线修正 | 0（引线已实体建模） |
| 收敛 | 4/4 passes，Normal Completion |
| 时间 | 123.7 s |
| AEDT 工程 | `ui3d_ddq_121259.aedt` |

### 9.3 与等效绕组的差异
- 等效单匝宽带（6 conductors）单瓣 38.23 µH；真实 6 匝螺旋 20.02 µH。差异来自：真实匝间有 3.59 mm 净距、径向铺开 49.5 mm，等效模型把 6 匝压进 30 mm 宽的一条带。
- 因此 DD/DDQ/BP 的最终 L 必须以真实螺旋重跑为准；上面的 59.82 / 93.29 µH 不再作为最终值。

### 9.4 TX 单侧 D+Q 全模型（真实螺旋）

| 指标 | 第一版（Q 后瓣翻转） | 第二版（Q 后瓣不翻转） | 第三版（Q 局部 2.5 mm 网格） |
|---|---:|---:|---:|
| L_D | 41.30 µH | 41.27 µH | 41.30 µH |
| L_Q | 11.45 µH | 11.84 µH | 11.78 µH |
| M_DQ | 0.21 µH | -0.51 µH | -0.50 µH |
| k_DQ | 0.0094 | -0.023 | -0.0228 |
| 收敛 | 4/4 passes | 4/4 passes | 4/4 passes |
| 时间 | 298.1 s | 305.2 s | 311.9 s |
| AEDT 工程 | `ui3d_ddq_121710.aedt` | `ui3d_ddq_122310.aedt` | `ui3d_ddq_123556.aedt` |

- **D 层自洽且稳定**：单瓣 20.02 µH → 两瓣 41.3 µH；三次独立求解 41.30/41.27/41.30，差 ≤0.03 µH。两 D 瓣近似解耦（k_D≈0.03）。
- **Q 层真实值 ~11.8 µH，不是网格假象**：给 Q 线圈本体加 2.5 mm 局部长度网格后，L_Q 从 11.84 只变到 11.78；等效单匝宽带（6 conductors）的 119.58 µH 是 ~10× 高估，不能再用。
- Q 单瓣隔离测试得到 2.56 µH，但单瓣模型没加局部网格，且没有 F/B 互感；它**不能**当作“每瓣 L”。两瓣 Q 的 11.78 µH 才是有互感的结果，说明 Q 前后两瓣为同向/近似解耦（不是反向串联）。
- `M_DQ ≈ 0`（−0.50 µH，k≈−0.023）：D/Q 仍呈正交，符合 DDQ 设计目标。

### 9.5 当前状态

- TX 单侧 D+Q 全模型已跑通（8 个端子面：D L/R 各 2、Q F/B 各 2）。
- **TX+RX 16 端子真实螺旋已完成**：见第 10 节；DD 的 AEDT 真实螺旋仍未改（四组回归里的 dd 59.82 µH 仍是等效宽带），BP 的 `make_coil` 已是真螺旋但未重跑基线。
- 3D 预览（UI）已在提交 `6754329` 改为连续螺旋；2D 俯视图已改连续螺旋，并按束径 7.39 mm + 匝隙 0.2 mm（节距 7.59 mm）绘制，见第 10.4 节。
- DDQ 的 TX+RX/热/铁损/绝对 Bmax 仍为 `NOT_VERIFIED`（L/M/k 已有真实螺旋数值）。

### 9.5 复现
```powershell
$py='D:\ANSYS2025R2\ANSYS Inc\v252\AnsysEM\commonfiles\CPython\3_10\winx64\Release\python\python.exe'
cd 'E:\Personal\Documents\Trae-CN\default'
$env:WPT_DDQ_ONELOBE='1'; $env:WPT_DDQ_NOQ='1'
& $py test_ddq3d_ddparams.py   # 单瓣真实螺旋 → L_D=20.02 µH
```

## 10. 2026-12-03 13:14：TX+RX 16 端子真实螺旋全模型

### 10.1 模型

- 几何：495 × 275 mm DDQ，D 左右各 6 匝、Q 前后各 6 匝；线径按 **4.0 mm 铜等效**，节距 **7.59 mm**（束径 7.39 + 匝隙 0.20），线圈高 7.54 mm。
- 叠层：TX 为 D 下层（z≈1.77）+ Q 上层（z≈9.81）；RX 镜像为 Q 下层（z≈31.22，面向 TX）+ D 上层（z≈39.18），RX 磁板/铝板在 Q/D 之上（z≈61.4/64.9）。
- 端子：TX/RX 各 8 个，共 16 个 `CoilTerminal`；D/Q 各自独立 Winding。
- 对象：17 个（Region、alu/tim/fer/pi 各 2、8 个线圈实体）。
- 求解：Maxwell 3D，85 kHz，`Normal Completion`，**2/4 passes 收敛**，总耗时 837.4 s（求解 655 s）。
- AEDT 工程：`E:\Personal\Temp\wpt_sim\ui_cases_3d\ui3d_ddq_130008.aedt`；结果 JSON：`ddq3d_both_result.json`；日志：`ddq_spiral_both2.log`。

### 10.2 L / M / k（真实螺旋）

| 指标 | TX | RX |
|---|---:|---:|
| L_D | **52.86 µH** | **47.85 µH** |
| L_Q | **17.76 µH** | **21.57 µH** |
| M_DQ | **-0.69 µH** | **-0.68 µH** |
| k_DQ | **-0.0226** | **-0.0211** |

| 互感/耦合 | 数值 |
|---|---:|
| M_DD | **31.65 µH** |
| k_DD | **0.6293** |
| M_QQ | **14.40 µH** |
| k_QQ | **0.7356** |

### 10.3 解读与作废关系

- `M_DQ≈-0.69 µH`、`k_DQ≈-0.022`：D/Q 基本正交，和 TX 单侧的 -0.50 µH / -0.023 一致。
- TX 的 `L_D` 由单侧 41.30 升到 52.86 µH（+28%），`L_Q` 由 11.78 升到 17.76 µH（+51%）：全模型多了 RX 磁板/铝板，Q 层离 RX 磁板更近，提升更大；不是把 RX 线圈短路，L 矩阵中 RX 绕组是开路的。
- `M_DD=31.65 µH`、`k_DD=0.6293` 是 DDQ 的 D 两瓣互感；`M_QQ=14.40 µH`、`k_QQ=0.7356` 是 Q 前后两瓣互感。它们与 DD 拓扑的 `M=22.17/k=0.3707` 不可直接比较。
- **第 4 节的 93.29/176.04 µH 及 55.88/121.28 µH 是等效实体绕组口径，已作废**；本节的 52.86/17.76/31.65/14.40 µH 才是当前真实螺旋模型值。

### 10.4 显示口径：7.39 mm 束径 + 7.59 mm 节距

- UI 的 3D 预览和 2D 俯视图现在都按 **束径 7.39 mm** 画线、按 **7.59 mm** 排线（`pitch = bundleOD + turnIns`），相邻线只留 0.20 mm 匝隙，视觉上线靠线；不再用“内窗 0.16 均分”的 8.4–9 mm 节距。
- 2D 俯视图的 SVG 线宽按实际比例换算：在 `1 mm ≈ 0.28 px` 下，DDQ 的线宽为 2.06 px（≈7.36 mm），相邻中心线间距约 2.1 px（≈7.5 mm），与 7.39/7.59 mm 一致。
- AEDT 实体仍用 **4.0 mm 铜等效**，不是 7.39 mm 束径：7.39 mm 线 + 0.20 mm 净距在 8% 自适应网格下会把匝间短路（曾出现单瓣 0.23 µH 假值）；4.0 mm 铜 + 7.59 mm 节距的净距 3.59 mm 可稳定求解。显示按束径、求解按铜等效，这两个口径在报告和 UI 中必须同时标注，不能把 4.0 mm 铜等效说成完整利兹束。
- 浏览器实测（桥接页 `http://127.0.0.1:8765/`）：DDQ / DD / BP 切换后均无 JS console error；DDQ 495×275、12 匝、7.39 mm 束径下，3D 顶视放大可见每瓣 6 匝，2D 俯视图线靠线；状态栏显示 `AEDT 2025 R2 就绪`。
- 浏览器截图：`ddq_real_spiral_ui_20261203.jpeg`（3D 顶视放大，橙色 D + 蓝色 Q，每瓣 6 匝；右下为 2D 俯视图）。
- 磁场线是**界面特效，不是仿真结果**：只在 3D 仿真任务运行中（`simFx` 处于 on，如 3D/2D 求解、本地计算）显示，并带“磁场示意 · 仿真中”标签；未运行仿真、仿真结束或中止后均不显示。“磁场”复选框只控制是否允许显示该特效。
  - 未仿真截图：`field_idle_no_sim_20261203.jpeg`（无磁力线）。
  - 仿真运行中截图：`field_running_ui_20261203.jpeg`（界面通过 `simStart` 模拟运行状态，仅验证显示逻辑，并非真实求解）。
  - 该特效不代表 B 场分布；绝对 Bmax/场图仍 `NOT_VERIFIED`。

### 10.5 仍未签核

- 铁损/磁滞损耗：`fer_mu3300` 缺 85 kHz、实际 B 下的 Pv 曲线 → `NOT_VERIFIED`。
- 铜损/铝损/温升：只有 L 矩阵，未做损耗-热闭环 → `NOT_VERIFIED`。
- 绝对 Bmax/3D 场图：非图形会话无法导出 → `NOT_VERIFIED`。
- DD 的 AEDT 真实螺旋、BP 的真实螺旋回归：未完成 → `NOT_VERIFIED`。

## 11. 2026-12-04：3D 偏移/倾斜覆盖（额定对中 + NOT_VERIFIED）

### 11.1 结论

- AEDT 3D 构建器目前**只建额定对中几何**（dx=dy=0，tilt=0），没有把水平偏移/倾斜旋转写进 Maxwell 模型。
- 因此本轮采用 P1 允许的第二个分支：**UI/报告明确 `NOT_VERIFIED`**，不把对中 3D 结果冒充抗偏移/倾斜结果。
- `wpt_bridge_3d.py` 未改动，四组 3D 基线代码哈希不受影响。

### 11.2 实现

1. `build3dPayload()` 现在把 `dx/dy/tilt` 一并提交，作为请求元数据；AEDT 几何仍按对中建。
2. `update3dBtn()` 在偏移/倾斜非零时把按钮标为“仅对中”，并在 `stat3d` 明确提示：
   `当前偏移 22.4 mm / 倾斜 2.0° 不进入 3D：只按额定对中求解，抗偏移/倾斜结果标 NOT_VERIFIED`。
3. `startSolve3d()` 提交前弹确认框，列出 X/Y 偏移和倾斜角；取消则不创建 job，状态栏提示先把 `dx/dy/tilt` 归零。
4. `render3d()` 优先读取结果里的 `geometry_coverage`：
   - `offset_tilt_verified=false` 时，3D 表新增 `3D 几何覆盖` 行，标明“AEDT 仅建额定对中，NOT_VERIFIED”；
   - `stat3d` 同步追加“偏移/倾斜未建模（NOT_VERIFIED）”；
   - 结果按 `state.fem3dInputs` 的请求值记录，后续改滑块不会把旧结果误标成已覆盖。
5. `wpt_bridge_3d_ddq.py` 新增 `_geometry_coverage(q)`，DDQ 结果 JSON 现在带：
   ```json
   "geometry_coverage": {
     "modeled": "rated_centered_only",
     "requested_dx_mm": 20.0,
     "requested_dy_mm": 10.0,
     "requested_tilt_deg": 2.0,
     "offset_tilt_verified": false,
     "note": "AEDT 3D 只建额定对中几何；请求的偏移/倾斜未进入模型，抗偏移/倾斜指标 NOT_VERIFIED"
   }
   ```
6. 验收表 A02（抗偏移）仍固定为 `NOT_VERIFIED`，并写明“当前 3D 不含偏移/倾斜”。

### 11.3 浏览器验证

- `dx=20 mm`、`dy=10 mm`、`tilt=2.0°`：
  - 3D 按钮显示 `DDQ 两层 · TX 单侧 · 仅对中`；
  - `stat3d` 显示偏移 22.4 mm / 倾斜 2.0° 不进入 3D，结果标 `NOT_VERIFIED`；
  - 确认框取消后 `job3d=null`，状态显示“已取消 3D：偏移/倾斜未建模（NOT_VERIFIED）”。
- 载入真实 DDQ 结果并注入上述 `geometry_coverage`：
  - 3D 表出现 `3D 几何覆盖：请求偏移 22.4 mm / 倾斜 2.0°：AEDT 仅建额定对中，NOT_VERIFIED`；
  - `stat3d` 追加“偏移/倾斜未建模（NOT_VERIFIED）”。
- 把 `dx/dy/tilt` 归零后重新渲染：几何覆盖行恢复“额定对中（dx=dy=0，tilt=0）”。
- 截图：`ddq_3d_offset_notverified_20261204.jpeg`。
- 控制台无 JS error。

### 11.4 仍未做

- 真正的 3D 偏移/倾斜建模（旋转 RX 组、扩大求解域、倾斜磁板/铝板）仍未实现；抗偏移/倾斜的 L/M/k 仍 `NOT_VERIFIED`。
- 若后续要真建，必须先定义旋转轴/ pivot、倾斜方向、外壳随动规则，并重跑 DD/DDQ 全模型；不能在当前对中结果上乘经验系数。

## 12. 2026-12-04：DD/DDQ/BP 暂停，开发聚焦圆形/矩形/方形

### 12.1 决策

- 为降低开发难度，DD、DDQ、BP 三条线暂停/延期；当前只开放 **圆形、矩形/方形**。
- 代码不删除：`wpt-pad-designer.html` 内 `const DD_PAUSED=true` 作为总开关；后期改 `false` 即可恢复入口。
- 历史 DD 工程仍可打开查看已有结果，但不允许按 DD 编辑尺寸或新建 3D 求解。

### 12.2 UI 行为

- “线圈结构”里的 DD 按钮显示“暂停”并禁用；`#ddSel` 的 DD/DDQ/BP 三个按钮禁用。
- 历史 DD 工程加载时保留原尺寸/结果，但隐藏 `#ddWrap`（不可编辑）。
- 3D 按钮在历史 DD 状态下显示 `DD/DDQ/BP 已暂停`，禁用且不提交 job；`startSolve3d` 也加了同样的早退保护。
- 2D `startSolve`、3D 参数扫描 `runSweep3d` 同样加了 DD 暂停早退，避免从侧门提交 DD 等效 2D/扫描。
- 圆形/矩形/方形切换、环形参数、2D/3D 求解路径不受影响。

### 12.3 浏览器验证

- 圆形 → 矩形切换正常；矩形 3D 按钮显示 `矩形 · TX 单侧`。
- DD 按钮 `disabled=true`，文本 `DD 暂停`；点击不改变 `state.shape`。
- 强制历史 DD 状态：`#ddWrap` 隐藏，3D 按钮 `disabled=true` 且文本 `DD/DDQ/BP 已暂停`，`stat3d` 显示暂停说明。
- 历史 DD 状态下调用 2D/3D/扫描入口：分别返回 `DD / DDQ / BP 开发暂停（延期）`，不创建 job。
- 方形：`Lout=Wout=300`，3D 按钮显示 `方形 · TX 单侧`。
- 控制台无 JS error。

## 13. 2026-12-04：热签核框架（样机温度点 + 接触热阻来源）

### 13.1 已实现

- **接触热阻来源**：新增“等效 / 未标定”和“实测标定”切换；来源写入项目输入/结果快照和 Icepak 请求元数据。
- **样机温度点导入**：支持 CSV / JSON，格式 `part,measured_C`；part 可用 `coil / ferrite / aluminum / hottest` 或 `coil_tx / coil_rx` 等分侧键。
- **偏差表**：导入后与当前 Icepak 结果逐点对比，显示实测、Icepak、偏差 K、偏差 %；没有 Icepak 结果时对应列显示 `—`。
- **温度相关材料状态**：铁氧体 / 铝 / TIM / 铜四类明确列出“常数 k/cp、缺 k(T)/cp(T) 曲线 → NOT_VERIFIED”。
- **报告/PDF**：主报告和单线圈报告都增加“Icepak 温度筛查与样机标定”块；无温度点时明确写“热签核 NOT_VERIFIED”，有温度点时附偏差表，不写“合格”。
- **B5 证据**：自动带上接触热阻来源、样机温度点数量和“k(T)/cp(T) 未接入”，状态仍为 `NOT_VERIFIED`。
- 项目保存/加载会保留 `contactRSource` 与 `thermalCal`，仿真记录也会保存同一份热标定数据。

### 13.2 浏览器验证

用 `validation_icepak_thermal_high.json`（单侧旧筛查值）做 UI 验证，导入 4 个样机点：

| 部位 | 实测 °C | Icepak °C | 偏差 K | 偏差 % |
|---|---:|---:|---:|---:|
| 线圈最高 | 38.0 | 35.7 | +2.3 | +6.5% |
| 磁板最高 | 36.5 | 35.6 | +0.9 | +2.5% |
| 铝板最高 | 36.0 | 35.5 | +0.5 | +1.3% |
| 全局最高点 | 38.0 | 35.7 | +2.3 | +6.5% |

- 状态栏：`已导入 4 点样机温度；接触热阻实测；k(T)/cp(T) 曲线未接入 · 热签核 NOT_VERIFIED`。
- 保存工程 → 重载 → 加载：4 个温度点和 `contactRSource=measured` 正常恢复；测试工程已删除。
- 主报告和单线圈报告均包含样机温度点表；无数据时显示“样机温度点未导入：热签核 NOT_VERIFIED”。
- 控制台无 JS error。

### 13.3 未完成 / 不得写成合格

- **没有实际跑一次 3D→Icepak 全模型作业**：本轮只验证了 UI、数据持久化和报告拼接，未产生新的 `job_id`/温度场图；任务单 P1-a 的“全模型作业 + PDF 含该次图”仍未签核。
- 铁氧体/铝/TIM/铜的 **k(T)/cp(T) 曲线未接入**；当前仍是常数物性。
- 没有真实样机温度点；上表是导入格式/对比逻辑的测试数据，不是实测。
- 因此 B5/热签核保持 `NOT_VERIFIED`；不得把筛查值或测试数据写成“热签核合格”。

## 14. 2026-12-04：圆形 TX+RX 真实 3D→Icepak 全模型作业

### 14.1 3D Maxwell

| 项 | 数值 |
|---|---|
| 3D job_id | `j3d_112501_1` |
| AEDT case_id | `3d_circ_112503` |
| 结构 | 圆形 TX+RX，12 匝，OD 250 / ID 67.9 mm，气隙 30 mm |
| L / M / k | **42.07 µH / 28.57 µH / 0.6791** |
| Bmax@1A | 1.092 mT（fer_rx，2 块） |
| 收敛 | 2/4 passes，`Normal Completion`，converged |
| 用时 | 505.5 s（总 507.4 s） |
| 图像 | `model_geometry.png`、`B_ferrite_0deg/90deg`、`B_all_0deg/front/side/top`，共 7 张，均从同一 AEDT 工程导出 |
| 证据文件 | `circ_3d_model_20261204.png`、`circ_3d_B_top_20261204.png` |

### 14.2 Icepak 全模型

| 项 | 数值 |
|---|---|
| thermal job_id | `j3t_113338_2` |
| 模型 | TX+RX 双侧全模型，网格 3（细），显式外表面辐射 |
| 接触热阻 | 0.0005 m²K/W（**等效/未标定**） |
| 环境 / 有效 HTC | 25 °C / 27.95 W/m²K（对流 28.35） |
| 线圈最高 | TX 43.869 / RX 43.870 °C |
| 磁板最高 | TX 43.844 / RX 43.845 °C |
| 铝板最高 | TX 43.653 / RX 43.654 °C |
| 全局最高 | **43.870 °C** |
| 损耗 | 线圈 TX 12.44 / RX 12.44 W；磁板 0.0598 W/侧；铝板 0 W |
| 用时 | 136.7 s（总 140.2 s） |
| AEDT 工程 | `E:\Personal\Temp\wpt_sim\icepak\wpt_thermal_full_live_3d_113339.aedt` |

- 温度场图：`thermal_hotspot_3d_20261204.png`（1600×1000，Max 43.870 °C / Min 43.048 °C）。
- **部件温差只有 0.22 K**（线圈 43.87 / 磁板 43.84 / 铝板 43.65 °C）：这是当前“固体导热 + 外部 HTC”筛查模型的近等温结果，不是把三个部件强行设成同温。线圈损耗 12.44 W/侧，经 PI 0.25 mm（k0.2）、磁板 3 mm（k4）、TIM 0.5 mm（k1.5）和接触热阻 0.0005 m²K/W 后，内部温差远小于外部对流温升；因此 Litz 线圈、磁板、铝板最高点接近。局部热点、真实接触热阻和散热筋流场仍需 CFD/样机标定，B5 保持 `NOT_VERIFIED`。
- 图由同一个 Icepak 工程后处理导出：`create_fieldplot_surface(quantity="Temperature", setup="SteadyState : SteadyState")` + `export_field_jpg`；不是 worker 自动回传，属于**同一 job 的后处理证据**。
- 桥接 artifact URL：`/artifacts/thermal_hotspot_3d_20261204/thermal_hotspot.png`，浏览器返回 HTTP 200、120,970 bytes。

### 14.3 报告/PDF 证据

- 用真实结果调用 `reportHTML`：报告长度约 225,855 字符，包含：
  - `j3t_113338_2` 热 job_id；
  - Icepak 温度表（线圈/磁板/铝板/最高点）；
  - `thermal_hotspot_3d_20261204/thermal_hotspot.png` 图像标签；
  - 3D B 场图（`B_all_top` / `B_ferrite_0deg`）标签。
- 页面右侧 09 的 3D 实模图与 `L=42.07 µH` 已显示；浏览器控制台无 JS error。
- **未实际执行浏览器打印/PDF 导出**：只验证了 PDF 源 HTML 包含作业图与温度表；打印分页/Firefox/Safari 兼容仍按 P2-b 待验。

### 14.4 结论与限制

- 本轮已拿到 **3D job_id、Icepak job_id、L/M/k、全模型温度表、温度场图、3D B 场图**，比之前只有筛查值和手工导入图前进了一步。
- 仍不是热签核：接触热阻是等效值，样机温度点未导入，铁氧体/铝/TIM/铜的 k(T)/cp(T) 未接入；B5/热签核保持 `NOT_VERIFIED`。
- 温度场图是后处理导出，不是 thermal worker 自动返回；若要求“作业返回热点图”，还需把该导出步骤并入 worker 并重跑。

## 15. 2026-12-04：B11 材料库 UI 收尾

### 15.1 已实现

- **按类别分组**：铁氧体 MnZn（6）、铁氧体 NiZn（2）、纳米晶（1）、非晶（1）、金属粉芯/SMC（2）、未安装（空气，1）。
- **每个牌号显示**：
  - `μi` 25/100°C；
  - `Bs` 25/100°C；
  - `85 kHz · 0.2 T` 损耗（由 `coreLossPv()` 统一计算，单位 kW/m³）；
  - 数据来源、库版本、类别。
- **缺失数据标记**：
  - 完整牌号：`数据完整`；
  - 有 Steinmetz 但缺厂家 Pv 曲线：`Steinmetz 近似` + `铁损 NOT_VERIFIED`；
  - 无 Pv/Steinmetz：`铁损 NOT_VERIFIED`，Pv 显示“缺 Pv 曲线”。
- **国产等价**：当前未录入具体对应牌号，UI 明确写“国产等价：未录入/未验证（不自动替换，需厂家数据确认）”，不伪造对应关系。
- **PDF/报告**：主报告新增“磁板材料数据”段，引用同一 `materials.json` 来源、Pv85、库版本；单线圈报告仍保留材料名称与几何。

### 15.2 浏览器验证

- `#ferMat` 共 13 个选项，6 个 `optgroup`；分组数量与 `materials.json` 一致。
- PC95：`μi 3300/3000`、`Bs 0.53/0.41 T`、`Pv85≈220 kW/m³`、`数据完整`。
- 3C94：`Pv85≈278 kW/m³`，但标记 `Steinmetz 近似`、`铁损 NOT_VERIFIED`。
- N49：`Pv85 缺`，标记 `铁损 NOT_VERIFIED`。
- 主报告 `reportHTML` 包含“磁板材料数据”、`TDK PC95 datasheet` 与 `85 kHz/0.2 T 损耗`。
- 控制台无 JS error。

### 15.3 未完成

- 国产等价材料的具体牌号/厂家尚未录入；当前只显示“未验证”，不能自动替换。
- 3C94 / SMC / 非晶 / 纳米晶 / NiZn 的厂家 Pv 曲线仍缺，铁损相关结论保持 `NOT_VERIFIED`。
- 本项只完成 UI/数据展示与来源统一，不改变求解模型；材料数据是否可签核取决于厂家曲线与实测。

## 16. 2026-12-04：P2-a CI（无 AEDT 契约/接口测试）

### 16.1 新增

- `wpt_contract.py`：无 AEDT 的共享契约层，提供：
  - `validate_3d_payload()`：shape/side/N/gap/freq、圆形 OD/ID、矩形外尺寸、方形等边、DD 暂停拦截；
  - `validate_thermal_payload()`：热请求最小字段检查；
  - `verdict_status()` / `vc_cn()`：验收卡状态优先级 `FAIL > NOT_VERIFIED > WARN > PASS` 与中文映射。
- `wpt_bridge.py`：`/solve3d` 在创建 job 之前调用 `validate_3d_payload()`；非法 payload 返回 HTTP 400 + `errors`，DD 系列请求被桥接层拒绝（与 `DD_PAUSED=true` 一致）。
- `tests/test_wpt_ci.py`：12 个无 AEDT 测试：
  - `wpt_regression.py` 的 4 个存档工况与包络；
  - 验收状态优先级/中文映射；
  - 圆形/矩形/方形 payload 契约、非法数字、DD 暂停；
  - 热 payload 契约；
  - 真实启动一个测试 bridge 子进程（独立端口），验证 `/health`、非法 `/solve3d` 返回 400、DD `/solve3d` 返回 400，不创建 job。
- `wpt_ci.py`：一条命令跑完 `unittest` + `wpt_regression.py`，失败返回非零。

### 16.2 实测输出

```text
$ python wpt_ci.py
Ran 12 tests in 0.779s
OK
wpt_regression.py: 4 cases × 4 indicators, 全部通过
CI PASS: contract + interface + stored 2D FEM regression
```

- 回归工况：`base_tf3`、`base_tf5`、`gap20`、`gap50`；16 行指标全部在包络内。
- 接口测试使用临时端口，不占用 `8765`，不启动 AEDT，不创建 3D/热 job。
- 该 CI 不覆盖 AEDT 求解、3D 回归和 Icepak；后者仍由 `wpt_3d_regression.py --check`、AEDT job 日志和 `TEST_REPORT` 第 10/14 节提供证据。

### 16.3 注意

- 正在运行的旧 bridge 进程不会自动加载新 `wpt_contract.py`；修改后需重启 `wpt_bridge.py` 才生效。
- CI 的验收卡优先级是 Python 契约层的权威定义；UI 的 JS `renderVerdict` 仍需在 UI 改动时同步，当前已人工核对一致。
- 未添加 GitHub Actions 工作流；当前为本地单命令 CI。若要让 GitHub 托管运行，需要再加 `.github/workflows` 并确认 Runner 能启动本地 bridge 子进程。

## 17. 2026-12-04：P2-b 4K / PDF 兼容

### 17.1 4K 目视

- 环境：Microsoft Edge `158.0.4370.45`，headless，`--window-size=3840,2160`，`--force-device-scale-factor=1`。
- 截图：`ui_4k_20261204.png`，实测 **3840×2160**。
- 目视结果：
  - 左栏、中央 3D、轴截面 X–Z、俯视 X–Y、右栏结果区无重叠；
  - 左右栏内容未横向截断（页面自身可滚动）；
  - 3D 模型和下方两联视图完整显示，状态栏未被遮挡。
- 说明：4K 下左右栏仍按最大 330/372 px 显示，文字相对偏小；本轮验证的是“不重叠/不截断”，未把 UI 放大到 4K 专用比例。

### 17.2 PDF

- 生成：Edge headless `--print-to-pdf`，报告源为含真实 3D+Icepak 数据的 `reportHTML`；关闭页眉页脚。
- 文件：`wpt_report_4k_v2_20261204.pdf`，**3,174,984 bytes**（本地生成；仓库 `.gitignore` 忽略 `*.pdf`，未入库）。
- 页数/纸张：**17 页**，A4 `594.96 × 841.92 pt`。
- 目视抽查：
  - 第 5 页：Icepak 温度表 + 温度场图完整，无溢出；
  - 第 16 页：结论/说明页，3D 与 Icepak 动态文字已正确，无旧的 `33.5/35.7 °C` 或“未执行 ANSYS”残留；
  - 表格跨页时表头重复，图片未超出页面。
- 页图证据：`pdf_v2_page_05.png`、`pdf_v2_page_16.png`。

### 17.3 未验证

- 本机未安装 Firefox/Safari，**Firefox/Safari 打印预览未验证**（`NOT_VERIFIED`）。
- 未通过真实浏览器打印对话框执行；使用 Edge headless `--print-to-pdf`。用户本机打印驱动/纸张设置可能影响分页。
- 4K 下左右栏字号偏小，是否需要 4K 专用放大/缩放策略仍需产品确认。

## 18. 2026-12-04：Icepak 温度场图自动导出（并入 worker）

### 18.1 改动

- `wpt_icepak_thermal.py` 新增 `export_temperature_image()`：
  - 在同一次 Icepak 求解后创建 `Temperature` 表面场图；
  - `export_field_jpg(..., 1600×1000, folder="Temperature")`；
  - 输出到 `simulation_outputs/thermal_<label>_<timestamp>/thermal_hotspot.png`；
  - 结果回传 `image_url`（`/artifacts/<case>/thermal_hotspot.png`）和 `image_path`；
  - 半模型与 TX+RX 全模型都调用；失败时回传 `image_error`，不伪装成功。
- UI `renderThermal()` 读取 `image_url` 自动显示温度场图；报告 `thermalBlock` 自动嵌入同一图。
- 该步骤在 worker 内完成，不再需要手工运行后处理脚本。

### 18.2 实测

| 项 | 数值 |
|---|---|
| thermal job_id | `j3t_132426_1` |
| 模型 | TX+RX 全模型，细网格，显式辐射，接触热阻 0.0005 m²K/W |
| 最高温度 | **43.869 °C** |
| 用时 | 180.2 s（含图像导出；此前同模型 136.7 s） |
| 图像 | `image_url=/artifacts/thermal_live_3d_132715/thermal_hotspot.png`，1600×1000 |
| 本地证据 | `thermal_hotspot_auto_20261204.png`，111,576 bytes |
| UI | 浏览器显示图片 `naturalWidth=1600`、`complete=true`；状态栏“Icepak 温度筛查完成 · 热签核 NOT_VERIFIED” |

- 温度场图 Max 43.869 °C / Min 43.049 °C，与温度表一致。
- 该图由 worker 在同一次作业内导出，满足“作业返回热点图”的形式要求；但材料温度曲线、接触热阻实测、样机温度点仍缺，热签核仍 `NOT_VERIFIED`。

### 18.3 注意

- 图像导出会增加约 40–50 s；若 Icepak 非图形会话不支持，会返回 `image_error`，不影响温度表。
- 图像文件在 `simulation_outputs/`（`.gitignore` 忽略）；仓库只保留 `thermal_hotspot_auto_20261204.png` 证据图。

## 19. 2026-12-04：Icepak 全模型仿真闪电恢复

### 19.1 原因

- 3D 闪电由 WebGL `lightningGeom()` 绘制，只有 `VIEW.flow=true` 时才启用；旧的 `.chargeflow` 三条 SVG 波浪已被 CSS 隐藏，由 3D 闪电替代。
- `startThermal()` 调用 `simStart()` 时没有传 `flow`，所以 Icepak 全模型仿真只有磁力线/进度条，没有 TX/RX 之间的闪电。
- 单侧 `side=tx/rx` 本来就不应绘制闪电（没有第二个线圈）。

### 19.2 修复

- `startThermal()` 在全模型且 `side=both/compare` 时传 `flow:true`：
  ```js
  const flowFx=fullModel&&((d.side||'both')==='both'||d.side==='compare');
  simStart(...,{abort:true,expectedMs:120000,flow:flowFx});
  ```
- 3D 电磁 `startSolve3d()` 原有的 `flow` 逻辑不变；单侧/半模型仍不显示闪电。

### 19.3 验证

- 浏览器用 `simStart(...,{flow:true})` 模拟 Icepak 全模型：TX/RX 之间出现青色锯齿电弧，`simFx` 同时有 `on` 和 `flow` class。
- 截图：`iepak_lightning_20261204.jpeg`（闪电在上下 TX/RX 之间，磁场线在外圈）。
- 停止/结束后 `simStop()` 清除 class，闪电消失；控制台无 JS error。
- 该闪电是视觉特效，不代表电流路径或场强结果。

## 20. 2026-12-04：3D 热像示意（线圈/磁板/铝板/散热器）

### 20.1 实现

- 3D 顶栏新增 **“热像”** 开关；存在 `state.thermal` 时自动开启，`renderThermal()` 会启动 `WPTView.setThermal(true)`。
- **只在仿真进行中显示**：`drawThermal()` 检查 `#simFx.on`，未运行/已停止/已中止时自动隐藏；不再把上次热像长期贴在静态预览上。
- 色标标题改为中文 **`温度℃`**；面板右缘与顶部“仿真设置参数”按钮同右缘、向下对齐。
- 色标紧凑化：面板 `64×172 px`、色条 `10×96 px`，刻度/部件温度用 8px 字体，去掉右侧大块留白。
- `drawThermal()` 按 Icepak 结果的节点温度给三类部件着色：
  - 线圈：`coil_max_C` / 分侧值；
  - 磁板：`ferrite_max_C`；
  - 铝板/散热器：`aluminum_max_C`（若安装散热筋，标签合并为“铝板/散热器”）。
- 温度色标：环境温度 → 最高温度，蓝→青→绿→黄→橙→红；右侧显示中文 `温度℃` 色标、刻度和部件温度摘要。
- 等温色带：每个部件画 7 层同心椭圆，外圈蓝（接近环境）、内圈橙红（接近部件最高温度），模拟热像仪的等温云图。
- 覆盖范围按部件实际外径：线圈 OD、磁板 Dfer、铝板 Dalu、散热器 Dhous；线圈按 ID 挖孔，不再只画中心小光斑。
- 色带轮廓是 **3D 轮廓投影**（圆/圆角矩形按当前相机投影），不是屏幕坐标椭圆：顶视是圆，旋转到立体视图会跟着模型变成透视椭圆，不再“一转就不圆/贴纸感”。
- 色带用 7 个环带（外环到内环分离）而不是 7 层叠加，降低透明度，模型纹理仍可见。
- 热流示意：线圈→磁板→铝板/散热器之间画动态虚线 + 亮点，表示热传递方向。
- 该效果是 **按 Icepak 节点温度着色的示意叠加**，不是温度场云图；真实温度场图仍是 `thermal_hotspot_auto_20261204.png`。

### 20.2 浏览器验证

- 用真实 Icepak 温度（线圈 43.869、磁板 43.844、铝板 43.653 °C）调用 `renderThermal()`：
  - 3D 中出现覆盖整个线圈/磁板/铝板/散热器的蓝→绿→黄→橙等温色带、右侧中文 `温度℃` 色标与线圈/磁板/铝板温度摘要；
  - 顶视为圆形，切到立体视图后等温带随模型透视变化（不再固定屏幕圆）；
  - 色标面板与“仿真设置参数”按钮同右缘向下对齐；
  - 仿真停止后热像/色标消失，“热像”复选框可关闭/恢复；
  - 控制台无 JS error。
- 截图：`thermal_overlay_20261204.jpeg`。

### 20.3 限制

- 叠加按部件最高温度着色，不能显示部件内部温度梯度；真实梯度看 Icepak 温度场图。
- 散热器没有独立温度测点，当前与铝板同温显示。
- 该效果不参与任何验收判定，只作可视化。

## 21. 2026-12-04：参考设计收录（WEVJ DD/DDQ 论文）

已把以下论文作为公开参考设计加入 UI/PDF 的 `ENGINEERING_BENCHMARKS` 表：

- **标题**：Design and Performance Analysis of Misalignment Tolerant Charging Coils for Wireless Electric Vehicle Charging Systems
- **作者**：Eiman ElGhanam, Mohamed Hassan, Ahmed Osman, Hanin Kabalan
- **出处**：World Electric Vehicle Journal 2021, 12(3), 89
- **DOI**：`10.3390/wevj12030089`
- **链接**：`https://www.mdpi.com/2032-6653/12/3/89`

收录的参数：

| 项 | 数值 |
|---|---|
| 功率/频率 | 25 kW 级 / 85 kHz（SAE 79–90 kHz） |
| 线圈 | DD 800×600 mm²，13 匝 |
| 线径 / 匝距 | 4 mm 线径，边到边 6 mm |
| 横向偏移 | ±200 mm |
| 铁氧体 | 900×700×16 mm，9 条 900×37.5 mm，μr≈3000 |
| 铝屏蔽 | 1000×800×1.8 mm，1050A，σ≈33.9 MS/m |
| 结论 | 论文比较矩形 / DD / DDQ；DDQ 在副边增加正交线圈可改善横向偏移容忍度；样机 L 与 FEM 平均误差约 15%，ESR 因手工绕线约为仿真 10 倍 |

**用途与限制**：

- 只作为 DD/DDQ 公开参考设计，用于检查本工具的几何/偏移量级和 DDQ 抗偏移方向，不作为本项目的签核数据。
- 当前 DD/DDQ/BP 开发暂停；该条目只进入参考表，不恢复 DD 入口或自动替换当前圆形/矩形设计。
- 论文的 25 kW/±200 mm 工况与本项目 3 kW/30 mm 不同，不能直接套用其 L/M/k 或温升。
