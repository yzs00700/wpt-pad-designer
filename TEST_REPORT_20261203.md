# WPT Pad Designer · 2026-12-03 测试报告（DDQ 3D 两层 + DD 基线修正）

## 1. 今日结论

- DDQ 3D 两层模型（D 下层橙色、Q 上层蓝色，D 引线 +Y、Q 引线 -Y 经外侧走廊）已在 AEDT 2025 R2 Maxwell 3D 中跑通：
  - 400×220 TX 单侧：`L_D=49.71 µH`、`L_Q=92.05 µH`、`M_DQ≈-0.01 µH`、`k_DQ≈0`，68.7 s，4/4 passes。
  - 495×275 TX+RX：`L_D=93.29/93.08 µH`、`L_Q=176.04/175.43 µH`、`M_DD=55.88 µH`、`k_DD=0.600`、`M_QQ=121.28 µH`、`k_QQ=0.690`、`M_DQ≈0.03 µH`、`k_DQ≈0.000`，100.3 s，4/4 passes。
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

## 4. AEDT 实测结果

### 4.1 400×220 TX 单侧

| 指标 | 数值 |
|---|---:|
| L_D | 49.71 µH |
| L_Q | 92.05 µH |
| M_DQ | -0.01 µH |
| k_DQ | -0.0001 |
| Bmax@1A | 38.36 mT |
| 收敛 | 4/4 passes，Normal Completion |
| 时间 | 68.7 s |

### 4.2 495×275 TX+RX 全模型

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

**结论**：DDQ 3D 两层模型、16 个端子面、L_D/L_Q/M_DQ/M_DD/M_QQ 已由 AEDT 实际求解给出；DD 旧基线的 4× 匝数错误已修正并与 DDQ 量级对齐。铁损、热、绝对 Bmax 与 3D 场图仍为 `NOT_VERIFIED`，未冒充完整签核。
