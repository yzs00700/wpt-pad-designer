# WPT Pad 热模型 P0 / P1 证据（2026-12-07）

> 结论：`P0-1`、`P0-2`、`P1-1`、`P1-2`、`P1-3` 已用本机 AEDT 2025 R2 真实作业收口；`TH-01–TH-06` 均有 job 证据。`P1-4` 已完成 2D/3D/热链路、重复性与 Windows 计划任务实跑。  
> **热签核仍是 `NOT_VERIFIED`**：HTC 为页面解析估算，未标定；接触热阻为等效值；缺 `k(T)/cp(T)`、样机温度点、网格无关性。  
> 3D 链路为 TX 单侧、非图形求解，无 M/k 与场图；已在链路证据中注明。

## 1. 代码与测试

| 文件 | 变更 |
|---|---|
| `wpt_thermal_spec.py` | 新增纯 payload → 热模型 spec；合法 `0` 不再回填；`insOn/timOn/ferOn/aluOn`；`cool/fan/fanQ/hEff`；NaN/Inf/负数/尺寸关系校验；`input_snapshot` |
| `wpt_icepak_thermal.py` | `solve_payload` 改为调用 `build_thermal_spec`；按层创建/跳过 Icepak 对象；圆形用圆环、方形/矩形用实体方环；结果返回 `layers`、`objects`、`input_snapshot`、`htc`、`geometry_build` |
| `wpt-pad-designer.html` | `/thermal` payload 增加层开关、`cool/fan/fanQ/hEff`、`shape/geomLout/geomWout/geomLin/geomWin`；结果栏显示 HTC 来源/状态、未安装层与热几何口径；`API` 改用 `location.origin` |
| `wpt_contract.py` | 3D 数值先 `isfinite`；热 payload 复用 `build_thermal_spec`；非法值返回结构化错误 |
| `wpt_bridge.py` | `/thermal` 先做契约检查再建 job；Origin 白名单按实际监听端口生成；日志补风冷/层开关 |
| `wpt_ci.py` | 除 unittest + 2D 回归外，新增 3D `--check`、链路 `--check`、UI payload 一致性 |
| `wpt-payload.js` | 2D/3D/热 payload、`thermalLosses`、`thermalPredicted`、热校准、`coreLossPv` 纯计算（无 DOM/全局状态） |
| `build_payload.py` | 将 `wpt-payload.js` 内联进 HTML；`--check` 核对源与产物一致 |
| `wpt_thermal_spec.py` | 19 项：零值、层开关独立性、风冷、板/散热器、NaN/Inf、快照 |
| `tests/test_wpt_icepak_payload.py` | 10 项：solver 接线、0 值、层开关、低/高风量、全模型分派、圆/方/矩形几何、证据字段 |
| `tests/test_wpt_page_contract.py` | 6 项：页面 payload、层开关、HTC 状态栏、热几何字段、`location.origin` |
| `tests/test_wpt_ci.py` | 增补 3D/热 NaN/Inf/负数/尺寸、两端口 400、Origin 动态端口 |
| `tests/test_wpt_geometry_evidence.py` | 3 项：热/电磁 job 完成、方/矩形环、同源尺寸对照 |
| `tests/test_wpt_chain_regression.py` | 1 项：链路检查器通过 |
| `tests/test_wpt_chain_evidence.py` | 3 项：2D 数值范围、3D 收敛、热对象/HTC 状态 |
| `tests/test_wpt_payload_build.py` | 3 项：内联块一致、页面调用 builder、关键字段 |
| `tests/test_wpt_core_golden.py` | 6 项：23 组 `computeCore` golden 的结构、有限性、功率/间隙/几何/风冷关系 |
| `tests/fixtures/wpt_compute_core_golden_20261207.json` | `computeCore` 23 组基准快照（后续重构对照） |
| `tests/compute_core_snapshot.js` | 浏览器快照复现脚本 |
| `wpt_chain_regression.py` | `--check` 校验链路证据；`--run-2d` 重跑两条 2D 并做 5% 容差对比 |
| `run_chain_nightly.ps1` | 夜间冒烟脚本模板（计划任务需本机启用） |
| `validation_chain_20261207.json` | 2D/3D/热真实链路、输入输出 SHA256、job_id |

验证命令与结果：

```text
python -m unittest discover -s tests -v
Ran 81 tests ... OK

python wpt_ci.py
CI PASS: contract + interface + stored 2D/3D + chain evidence
```

证据：`simulation_outputs/thermal_p0_20261207/unittest_all3.log`、`contract_green.log`、`port_green.log`、`wpt_ci_p11.log`、`validation_thermal_geometry_20261207.json`、`validation_chain_20261207.json`。

## 2. P0-1 / TH-01 / TH-02：零值与安装状态

层名对应关系：`ins` = 绝缘/PI 膜对象，`tim` = TIM，`fer` = 磁板，`alu` = 铝板。结果里的 `model_thickness_mm=0` 表示该层未建，`thickness_mm` 保留用户输入。

| 目的 | job_id | ambient | 关闭层 | 实际对象 | 最高温 | 备注 |
|---|---|---|---:|---|---:|---|
| 零值 + 四层全关 | `j3t_092131_3` | 0 °C | ins/tim/fer/alu | `Coil_TX`, `Coil_RX` | 26.884 °C | 铝/铁损均为 0；`ambient_C=0.0` |
| 负环境 + 四层全关 | `j3t_094024_2` | -10 °C | ins/tim/fer/alu | `Coil_TX`, `Coil_RX` | 16.976 °C | `ambient_C=-10.0` 原样进入 |
| 只关磁板 | `j3t_094223_3` | 25 °C | fer | 无 `Ferrite_TX/RX`，其余保留 | 40.953 °C | 磁损 0 |
| 只关绝缘/PI | `j3t_094632_4` | 25 °C | ins | 无 `PI_TX/RX`，其余保留 | 40.881 °C | `ins` 层模型厚度 0，输入 0.25 mm 保留 |
| 只关 TIM | `j3t_094837_5` | 25 °C | tim | 无 `TIM_TX/RX`，其余保留 | 40.872 °C | TIM 模型厚度 0，输入 0.5 mm 保留 |
| 只关铝板 | `j3t_095048_6` | 25 °C | alu | 无 `AluminumPlate_TX/RX`，其余保留 | 45.030 °C | 少了扩热，温升最高；铝损 0 |

判定：

- `ambient=-10/0/25 °C` 均原样进入；`0` 不再变 25。
- 四层全关时 Icepak 只建两个线圈；逐层关闭时只删除对应对象，其他对象保留。
- `layers`、`objects`、`losses_W`、`input_snapshot` 与 job 同包返回。
- 铝板关闭后最高温 45.03 °C，高于正常 40.88 °C，符合“少扩热”的物理趋势。
- **P0-1：DONE；TH-01/TH-02：DONE。**

## 3. P0-2 / TH-03：主动风冷进入边界

固定几何、损耗、接触热阻与辐射，仅改风扇风量：

| 项 | 低风量 | 高风量 |
|---|---:|---:|
| job_id | `j3t_091109_1` | `j3t_091840_2` |
| 风扇/风量 | 6015 / 17 m³/h | 6015 / 85 m³/h |
| `hEff` | 19.7693 W/m²K | 28.2985 W/m²K |
| `htc_convection` | 56.042 W/m²K | 80.221 W/m²K |
| `effective_htc` | 54.515 W/m²K | 77.127 W/m²K |
| 最高温 | 41.648 °C | 40.881 °C |
| 用时 | 447.2 s（含首次 AEDT 启动） | 135.5 s |

温升解释：总损耗约 25.0 W，机柜外表面积约 0.1024 m²，且开启外表面辐射；低/高 HTC 差 22.6 W/m²K，理论平均温升差约 1 K，实测最高温差 0.767 K，方向与量级一致。温差不大的主因是辐射与固体扩热共同分流，不是边界没生效。

判定：

- 低/高风量确实形成不同 HTC 边界，温度可解释地下降。
- 两个结果均写 `htc_source=hEff-analytical`、`htc_status=NOT_VERIFIED`。
- **P0-2 边界接线：DONE；热签核：仍 `NOT_VERIFIED`。**

## 4. P1-2 / TH-05：NaN / Infinity / 非法值

- 3D：`freq/gap/N/OD/ID/...` 先 `math.isfinite`，再验正整数、范围、尺寸关系；`N=NaN` 不再触发 `round()` 异常。
- 热：`validate_thermal_payload` 复用 `build_thermal_spec`，覆盖 NaN/Inf、负损耗、零 HTC、`ID>=OD`、负风量等。
- 桥接：`/thermal` 与 `/solve3d` 在创建 job 前返回 400；测试同时检查 `/health.job_active=false`。

实测：

```text
POST /thermal {"ambient": NaN, "loss_coil": 1} -> 400
POST /solve3d {"freq": NaN, ...}               -> 400
```

判定：**P1-2 / TH-05：DONE。**

## 5. P1-3 / TH-06：8765 / 8766 双端口

| 端口 | health | 非法热/3D | 错误 Origin | 合法热 job | 最高温 |
|---:|---|---|---|---|---:|
| 8765 | 200 | 400 | 403 | `j3t_093218_1` | 40.8816 °C |
| 8766 | 200 | 400 | 403 | `j3t_092818_1` | 40.8815 °C |

页面由桥接在 8766 提供时，`location.origin` 为 `http://127.0.0.1:8766`，页面 API 自动指向 8766；`Origin: http://127.0.0.1:8766` 不再 403。页面文件大小 518,906 bytes。

证据：`p1_port_8765.json`、`p1_port_8766.json`。

判定：**P1-3 / TH-06：DONE。**

## 6. P1-1 / TH-04：热/电磁几何契约

方/矩形不再强制等面积圆：`build_thermal_spec` 读取 `shape/geomLout/geomWout/geomLin/geomWin`，`_coil` 用 `create_box` + `Substract` 建实体方环；圆线圈仍为圆柱环。`ferShape=square` 时磁板/铝板/绝缘也按实体方板建。

| 项目 | 方形 | 矩形 |
|---|---|---|
| 页面源尺寸 | 250×250 / 内窗 100×100 mm | 300×200 / 内窗 150×100 mm |
| Maxwell 3D job | `j3d_102300_1`（TX） | `j3d_102826_2`（TX） |
| Maxwell 参数 | `shape=sq`, 250/250 | `shape=rect`, 300/200 |
| Maxwell L | 58.78 µH | 69.91 µH |
| Maxwell 收敛 | 2 passes / Normal Completion | 2 passes / Normal Completion |
| Icepak job | `j3t_100820_9` | `j3t_101026_10` |
| Icepak `.aedt` Coil_TX | Box 250×250，内窗洞 100×100 | Box 300×200，内窗洞 150×100 |
| 最高温 | 40.785 °C | 36.411 °C |
| `geometry_mode` | `as-drawn-shape` | `as-drawn-shape` |

边界说明：

- Maxwell 是 TX 单侧、非图形求解；没有 M/k 与截面截图，本项只对照源尺寸与 L。
- Icepak 线圈是“实体方环”，不是逐匝螺旋；R 角未建。结果 `thermal_note` 已写明。
- 过渡实现（等面积圆）的两条 job `j3t_100115_7` / `j3t_100337_8` 保留在证据 JSON 的 `intermediate_equivalent_jobs`，不作为最终口径。
- 判定：**P1-1 / TH-04：DONE（尺寸契约）；热签核仍 `NOT_VERIFIED`。**

证据：`validation_thermal_geometry_20261207.json`；测试 `tests/test_wpt_geometry_evidence.py`。

## 7. P1-4：2D / 3D / 热链路证据（DONE）

| 链路 | 标识 | 结果 | 说明 |
|---|---|---|---|
| 2D gap30 | `p1_chain_2d` | L 72.60 µH / M 51.29 µH / k 0.7065；43.7 s | 同步 `/solve`，无 job_id；以请求 SHA256 标识 |
| 2D gap20 | `p1_chain_2d_gap20` | L 85.93 µH / M 70.25 µH / k 0.8175；39.1 s | 同链路重复；与存档 FEM 趋势一致 |
| 3D 方形 TX | `j3d_102300_1` | L 58.78 µH；2 passes / Normal Completion | 250×250，非图形，无 M/k |
| 3D 矩形 TX | `j3d_102826_2` | L 69.91 µH；2 passes / Normal Completion | 300×200，非图形，无 M/k |
| 热方形 | `j3t_100820_9` | 40.785 °C；10 对象 | `as-drawn-shape`，HTC `NOT_VERIFIED` |
| 热矩形 | `j3t_101026_10` | 36.411 °C；10 对象 | `as-drawn-shape`，HTC `NOT_VERIFIED` |

- 证据文件：`validation_chain_20261207.json`（含输入/输出 SHA256）；测试：`tests/test_wpt_chain_evidence.py`。
- 可重复检查：`wpt_chain_regression.py --check`；`--run-2d` 于 2026-12-07 重跑两条 2D，L/M/k 偏差均为 0.0%，日志 `simulation_outputs/chain_run_20261207_105026.json`。
- `wpt_ci.py` 已把 3D `--check` 与链路 `--check` 纳入 CI；`run_chain_nightly.ps1` 自起停桥接，手动执行通过。
- Windows 计划任务 `WPT Pad Chain` 已注册并实跑：每日 12:00；`LastRunTime 2026-12-07 10:51:51`、`LastTaskResult 0`、下次 `2026-12-07 12:00`；任务日志 `simulation_outputs/chain_nightly_20261207_105127.log` 以 `PASS` 结束。
- 判定：**P1-4：DONE（链路、重复性、计划任务）。** 3D 为 TX 单侧且非图形，无 M/k/场图；热链路有温度图，签核仍 `NOT_VERIFIED`。

## 8. 仍未完成 / 不得写成签核

| 项 | 状态 | 原因 |
|---|---|---|
| 完整热签核 | `NOT_VERIFIED` | HTC 未标定；接触热阻 0.0005 m²K/W 为等效值；缺 `k(T)/cp(T)`、样机温度点、网格无关性 |
| 页面提交 | 未提交 | `wpt-pad-designer.html` 含用户此前未提交改动；本轮不把整文件提交，避免混入用户工作 |

## 9. 复现

```powershell
cd 'E:\Personal\Documents\Trae-CN\default'
python -m unittest discover -s tests -v
python wpt_ci.py

& 'D:\ANSYS2025R2\ANSYS Inc\v252\AnsysEM\commonfiles\CPython\3_10\winx64\Release\python\python.exe' wpt_bridge.py 8765
# 另一个终端：按 p0_fan_low.req.json / p0_fan_high.req.json POST /thermal
# 方/矩形：python run_geometry_actual.py；Maxwell TX：python run_3d_geometry_tx.py
# 2D 链路：python run_2d_chain.py
```

本目录 `thermal_p0_20261207` 保留了请求/结果 JSON、测试日志和 `manifest_sha256.json`；运行脚本在 `E:\Personal\Temp\opencode\wpt-pad-sdd-20261207\`。方/矩形几何证据汇总在仓库根 `validation_thermal_geometry_20261207.json`；2D/3D/热链路汇总在 `validation_chain_20261207.json`。

## 10. 证据哈希（关键文件）

| 文件 | SHA256 |
|---|---|
| `p0_fan_low.req.json` | `5651c8c1b38d0800a6bf3a9b73dee37a76fd40adc11abc6874f665f30ae7157d` |
| `p0_fan_low.res.json` | `6644e5f19f8b3baf43f32d1f2550710489607eebc5ee9c8b37a733007cfaa704` |
| `p0_fan_high.req.json` | `6ed368c5f07d27b4c26fb01a5b17fa25a39503762635b41078effac8278fdf78` |
| `p0_fan_high.res.json` | `cf5aa51797dd1150ce6afa8ac9a8b36f4063e0009a9b3a01c707e7ee3ce5ec28` |
| `p0_zero_off.req.json` | `4f7f852550cdb94ce6786cec7b47d7d3393dd60ed27f5062ec103b208f1296d2` |
| `p0_zero_off.res.json` | `f21f0cf09af9702faca39ab8f58615e6e172882aa566f93477c5b98e0d200edf` |
| `p0_ambient_neg10.res.json` | `e09557d34adaf3dd1e6242f96aa978b1a18ca05b484bda16dd8a1dde8442688f` |
| `p1_port_8765.json` | `de24d2d554b975e9097f3a9ee4ff453959c149332d7adced65e24cf03b8e516d` |
| `p1_port_8766.json` | `5fcdf8b55f8d072924adc798a756a9663bcbf2b037d530785a6038ff3d315b6f` |
| `unittest_all3.log` | 见 `manifest_sha256.json` |

完整清单：`simulation_outputs/thermal_p0_20261207/manifest_sha256.json`。
