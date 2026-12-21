# WPT Pad Designer 项目状态审计

> 审计日期：2026-12-04（收工基线）
> 代码基线：`964ca82`（此前 `4df6f25` 热像说明、`24b7eaf` 紧凑色标、`91a3ccc` 仿真中显示、`bbb33fd` 3D 投影热像）
> 合并说明：执行计划与验收项已并入 `WPT_Pad_主计划与验收_20261204.md`；本文件保留为状态/证据索引。
> 判定口径：只有在本机 AEDT 2025 R2 端到端跑过，且有产物、日志或回归结果的项，才算“已验证”；静态检查、单次运行和“代码已写”都不算签核。
> 历史文档说明：`TEST_REPORT_2026*`、`PROGRESS_2026*`、旧验收规范保留当时基线与页数，不作为当前口径；当前以本文件与主计划为准。

## 0. 一句话结论

核心设计流程、2D/3D Maxwell、PDF 报告、仿真锁/中止/清理、候选搜索和开源发布已经完成并有实测证据。**2026-12-04 追加**：DD / DDQ / BP 暂停（延期，入口锁定）；圆形 TX+RX 3D→Icepak 全模型已跑通（`j3d_112501_1` / `j3t_113338_2`，L 42.07 µH、M 28.57 µH、k 0.6791、最高 43.87 °C，17 页 Edge PDF）；无 AEDT CI 12 项通过；4K/Edge PDF 目视通过。**2026-12-07 追加**：P0-1（热模型 0 值/安装状态）、P0-2（主动风冷进入 Icepak 边界）、P1-1（热/电磁几何契约）、P1-2（NaN/Infinity 校验）、P1-3（备用端口）已完成真实 job 收口，证据见 `THERMAL_P0_P1_EVIDENCE_20261207.md` 与 `validation_thermal_geometry_20261207.json`；TH-01–TH-06 通过。**仍未完成**：V1.0 绿色版干净机/同事机测试与最终 zip 校验（启动器/打包已完成）、完整热签核（k(T)/cp(T)、接触热阻实测、样机温度点、网格无关性）、Firefox/Safari PDF、GitHub Actions、DD 系列（延期）。

当前项目应定位为：**设计初选 + 2D/3D 电磁校核 + Icepak 全模型筛查的开源工具**，不是“全工况签核 / 量产批准”工具。

## 1. 完成并验证（有端到端证据）

| 模块 | 状态 | 证据 |
|---|---|---|
| 主页面与视图 | ✅ | 立体/正视/侧视/顶视、缩放/旋转/平移/复位、专注模式、层序标注、控制台 0 error |
| 功率范围 | ✅ | 滑块与数字框 10–10000 W、步进 10 W；10/100/500/1k/3k/10k 六点采样无 NaN |
| 3 kW 失败原因 | ✅ | 判为母线/电池电压边界不可实现，不是 Litz 选型失败；PDF 与页面均给出明确原因 |
| 1250×0.1 mm Litz | ✅ | 3 kW 工况可选并完成窗口/电流密度校核 |
| TX/RX 四种模式 | ✅ | TX only / RX only / combined / compare；单侧隐藏 Z 间隙、总高、TX→RX 箭头、间隙/偏心箭头和 RX 板 |
| 连续平面螺旋 3D | ✅ | 圆形/方形/矩形均为连续螺旋多段线，不是同心圆；引线、端帽、锥度无断口 |
| 安装复选框 | ✅ | 4/6/7/8/9 节标题左侧“安装”；取消后层隐藏、`ins=0`/`tim=0`、标注消失 |
| 磁板形态 7.1/7.2/7.3 | ✅ | 材料 / 整装-拼装 / 圆形-方形 / 厚度 / 外形自动-手动；整装隐藏 7.3；磁板形状独立于线圈；headless Edge 交互验证通过 |
| 磁板形状 3D | ✅ | 圆线圈 Ø250 + 300×300 方板：单侧 TX 237 s / L 51.59 µH；组合 443 s / L 73.63、M 54.56、k 0.741；矩形 400×300 + Ø560 圆板：单侧 TX 271 s / L 105.62 µH |
| 小线圈实测反推 | ✅ | 两支线成品 OD 均 1.65–1.8 mm，按同一种线处理；表中 DCR=Rs/AC_DC 为推算值，不是独立测量；130×0.1 / 160×0.1 是股数候选，需四线 DC 或拆线确认；页面解析 L 高估 21.8% / 25.7% |
| 方形磁板 R 角 | ✅ | 7.2 支持 0–宽度/2，自动同步铝板/绝缘/导热/外壳/2D/3D；AEDT 竖边倒圆，R20 3D 求解通过 |
| 小线圈 3D 自感 | ✅ | 线圈1 无磁板 30.94 µH（−1.4%）；线圈2 含约 180 mm×2 引线 ≈32.5 µH（−2.3%）；详见分析文档 |
| 3D 视图自动适配 | ✅ | 按当前视角投影 AABB 填满画布，排除边界框；旋转/缩放/改窗口自动重算 |
| 右侧 8.2 自建样品 | ✅ | 线圈1/2 实测 Ls、DCR、Q、3D 偏差表已加入右侧 08 |
| 右侧 09 多视角图 | ✅ | 3D 自动导出等轴测/正视/侧视/顶视 B 云图；温度 PNG 支持导入 |
| 闪电电流特效 | ✅ | TX/RX 间多股环形闪电，随 3D 模型旋转；旧三条波浪线已隐藏 |
| 5.6 引出线设置 | ✅ | 每根引线长度 L + 中心后出线/顶侧出线；进入报告与 3D `lead_mm` |
| 三级标题样式 | ✅ | `.subhd` 前改为 2 px 细竖线，统一 12 px/700 字体、编号 10.5 px；7.2 方形磁板 R 角等全部一致 |
| 线圈高度/内径校核 | ✅ | 取消固定 `coilH=4`，改为 `束径×层数+0.15 mm`；内径自动旁给出 `turnIns≈(OD−ID)/(2N)−束径` 反算提示 |
| 2D/3D 可选温度仿真 | ✅ | 勾选 + `/thermal` worker + 09 温度表；最小探针 ok，线圈2 链路 74.4 s / 77.5 °C / plausible；单侧半模型，非签核 |
| 2026-11-27 功能测试 | ✅ | 见 `TEST_REPORT_20261127.md`：2D 46.2 s、3D 单侧 252.7 s/7 图、2D/3D 中止、Icepak 60.1/39/74.4 s、PDF 内容 269,977 字符；修复 `side` 丢失 |
| 5 条 UI/参数整改 | ✅ | 3D 模型放大 1/3、9.2 独立铝板/散热器、TIM 移 8.2、三级标题圆点统一、温度开关改矩形按钮；headless 全验证，见测试报告 §6 |
| 单侧轴截面剔除外壳/磁板/铝板 | ✅ | 单侧只标线圈 OD/ID/N/束径/高；组合模式保留完整叠层标注 |
| 中间区域字体统一 | ✅ | SVG 文本改 UI 无衬线 + tabular-nums，`monoAny=false`，控制台 0 error |
| 标题层级与左栏分组 | ✅ | 一级绿色徽标、二级 `7.1` 纯文本；左栏“系统设置(1–3)/项目执行顺序(4–10)” |
| 默认折叠与备注 | ✅ | 所有节/备注/ANSYS 子任务默认折叠；备注 18×18 切换按钮 |
| 候选搜索漏斗 | ✅ | 功率带+范围 → 粗筛约 10–20 → 精修约 5；实测 320 组/14 显示 → 18 组/17 通过/5 显示 |
| 方案搜索锁定 | ✅ | `1.3 方案搜索` 启用后锁定 76 个控件，关闭恢复；控制台 0 error |
| 2D Maxwell | ✅ | 严格网格审计 `AGV-3kW-A_20261123_091206`：L 44.48 µH / M 30.37 µH / k 0.6829；Cu 14.239 W、Al 4.914 W、Bmax 106.57 mT；144.4 s |
| 2D worker 子进程 | ✅ | `AGV-3kW-A_20261123_093810` 数值与旧路径一致；196.2 s；56 文件 + 63.9 MB ZIP；4 张图 0 损坏；无残留进程 |
| 3D 组合 TX+RX | ✅ | `j3d_090020_1` / `3d_circ_090026`：380.9 s；L 42.92 µH / M 31.00 µH / k 0.7221；4 张场图；自动适配全模型 |
| 3D 单侧 TX | ✅ | `j3d_100733_4` / `3d_circ_100734`：173.6 s；L 32.92 µH；M/k 为 null |
| 3D 单侧 RX | ✅ | `j3d_101624_5` / `3d_circ_101625`：175.4 s；L 33.13 µH；M/k 为 null；图像为居中 RX 板 |
| 3D 回归 | ✅ | `wpt_3d_regression.py --check` 圆形/DD/方形/矩形 4 组全部通过 |
| 2D 回归 | ✅ | `wpt_regression.py` 16 项对比全部通过（解析 vs FEM 存档包络） |
| 仿真锁定 | ✅ | 2D/3D 均验证：`simLockOn=true`、124 控件 disabled、`.side[inert]`、仅“停止仿真”可用；解锁恢复 11 个常禁控件 |
| 2D 中止 | ✅ | `/solve/cancel` 0.19 s 返回 `killed=true`；worker+AEDT 消失；`/health` 约 0.2 s 恢复；UI 显示“已中止” |
| 3D 中止/关页/看门狗 | ✅ | `j3d_100326_1`（中止）、`j3d_100425_2`（beacon 关页）、`j3d_100613_3`（看门狗）均清理干净 |
| 关页自动清理 | ✅ | 2D 求解中关标签页，worker+AEDT 约 1 s 消失；`curl --max-time 10` 断开时 2–3 s 自动终止 |
| 无假阳性 | ✅ | 完整 2D 求解 42.4 s 正常返回 L 75.63 / M 54.12 / k 0.7157，未误判为断开 |
| PDF 双 2D+3D | ✅ | 240 KB 历史版；封面/摘要/参数/2D 表/3D 表/附A 4 图/附B 4 图；8 个产物 URL 均 200；A4 14 页、3 个分页、无空白页。当前 4K v2 为 17 页 |
| PDF 仅 2D | ✅ | 231 KB；附A 正常；附B 明确“未执行 Maxwell 3D，无 3D 原始图”；无 3D 表 |
| PDF 打开方式 | ✅ | `window.open(blobURL,'_blank')` 新窗口/标签页；`#reportWrap` 保持隐藏 |
| WebGL 降级 | ✅ | headless Edge `--disable-webgl` 运行验证，显示降级提示，不再白屏 |
| Icepak 求解器 | ✅ | OpenSSL DLL 修复后，最小探针与完整热模型均可求解（本轮新增，详见第 2 节） |
| 开源发布 | ✅ | GitHub `yzs00700/wpt-pad-designer`、Gitee `hello-yong/wpt-pad-designer`，public，MIT |
| 双远端同步 | ✅ | `sync.ps1` 实测 pull → commit → push GitHub + Gitee，exit 0 |

### 1.1 关键数值基线

| 项目 | 数值 |
|---|---|
| 2D 严格网格（3 kW / 85 kHz / 30 mm / Ø250） | L 44.48 µH、M 30.37 µH、k 0.6829（`AGV-3kW-A_20261123_091206`） |
| 3D 早期组合 TX+RX | L 42.92 µH、M 31.00 µH、k 0.7221（`j3d_090020_1`，历史基线） |
| 3D 最新真实全模型 | L 42.07 µH、M 28.57 µH、k 0.6791（`j3d_112501_1` / `3d_circ_112503`） |
| 3D 单侧 TX / RX | L 32.92 / 33.13 µH；M/k 为空 |
| 2D vs 3D | L +3.6%、M −2.0%、k −5.4%（轴对称近似已知偏差方向） |
| Icepak 单侧低/高损耗 | 33.5 / 35.7 °C（半模型损耗，非签核） |
| Icepak 全模型 | 43.869 °C；线圈 43.869 / 磁板 43.844 / 铝板 43.653 °C（`j3t_113338_2`） |

## 2. 本轮新增：Icepak 热筛查修复（2026-11-26）

### 2.1 根因

1. **求解器启动失败**：早期 `Failed to run solver` 不是许可证拒绝，而是 Fluent/Icepak 引擎缺 OpenSSL DLL。把 `libssl-3-x64.dll` / `libcrypto-3-x64.dll` 从 `...\fluent\ntbin\win64` 复制到 `...\fluent\fluent25.2.0\cortex\win64` 后，最小探针和完整模型都能求解。
2. **温度 1548 °C 的错误**：第一版把 HTC 挂在铝板固体表面。Icepak 将其解释为“固体 ↔ 机柜内空气”的换热；封闭机柜没有热沉，热量出不去，温度一路爬到 1548 °C。最小 1 W 铝块试验同样得到 1701–4727 °C，确认是边界类型问题。
3. **正确边界**：HTC 必须挂在**机柜（Region）外表面**，代表铝板/散热筋向环境散热；铝板与机柜底面之间保留 2 mm 薄空气隙，避免完全重合被当成绝热接触。最小模型 1 W / 10 W/m²K / 40×40 mm 底面得到 **87.7 °C**，与解析 87.5 °C 一致。

### 2.2 全模型结果

模型：TX 单侧；线圈损耗 1.8871 W；铝板取双面总损耗的一半 2.03125 W；磁板取双面总损耗的一半；HTC 28.3 W/m²K（基板 10 × 面积增益 2.83）；环境 25 °C；稳态 TemperatureOnly。

| 工况 | 总损耗 | 线圈最高 | 磁板最高 | 铝板最高 | 合理性 |
|---|---:|---:|---:|---:|---|
| core_low | 5.46 W | 33.51 °C | 33.45 °C | 33.38 °C | ✅ |
| core_high | 6.86 W | 35.66 °C | 35.60 °C | 35.52 °C | ✅ |

产物：`validation_icepak_thermal_low.json`、`validation_icepak_thermal_high.json`；脚本：`wpt_icepak_thermal.py`。

### 2.3 仍不能签核的原因

- 只有 TX 单侧，未含 RX 线圈及其损耗。
- 铝板/磁板取“半模型损耗”，不是完整 TX+RX 工作点。
- 未建外壳、散热筋实体、辐射、温度相关材料（PC95 B-P、铜/铝电阻率随温度变化）。
- 未做网格无关性、收敛敏感性、瞬态和样机温升标定。
- 页面/PDF 已能取到本次 `/thermal` 结果与温度图（`j3t_132426_1`）；独立 CLI `wpt_icepak_thermal.py` 仍保留硬编码默认损耗。P0-1/P0-2 已于 2026-12-07 修复并实跑；P1-1 已改为方/矩形实体环并完成同尺寸 Maxwell/Icepak 对照。

## 3. 已实现但未充分测试 / 有限验证

| 项目 | 现状 | 缺口 |
|---|---|---|
| 4K / 高 DPI 标注 | Edge 3840×2160 已目视复核 | 结果栏相对画布偏窄、文字密集；Firefox/Safari 未测 |
| PDF 浏览器兼容 | Edge/Chromium headless 打印通过 | Firefox/Safari 未测；打印对话框设置未覆盖所有浏览器 |
| 3D 回归 `--run` | `--check` 4 组通过 | 本轮未重跑 `--run`（单次 1–6 分钟）；数值来自此前端到端运行 |
| 2D 回归 `--rerun` | 默认 `--check` 16 项通过 | 本轮未用 AEDT 重跑 4 组基线 |
| Icepak 重复性 | 低/高各跑 1 次，结果合理 | 未做重复运行、网格无关性、HTC 敏感性扫描 |
| Icepak 取温 | 已自动导出温度场图 `j3t_132426_1` | 只取体最大值；未做网格无关性/重复性，热点位置物理合理性未核对 |
| 单侧 3D 图像 | TX/RX 各 1 次，图像已核对 | 未覆盖所有形状/偏心/倾斜组合 |
| 候选搜索 | 圆形/方形/矩形已跑 | DD/DDQ/BP 的候选与 3D 未闭环 |
| 关页清理 | 2D/3D 均验证 | 极端断网、系统休眠、AEDT 自身崩溃未覆盖 |
| Gitee 同步 | 已实测 | Token 有有效期；过期后 Gitee push 会失败，GitHub 不受影响 |

## 4. 未开发 / 明确缺口

| 优先级 | 项目 | 说明 |
|---|---|---|
| ~~P0~~ | ~~热模型 0 值 / 安装状态~~ | **DONE（2026-12-07）**：`wpt_thermal_spec.py` 区分缺字段与 0；`insOn/ferOn/timOn/aluOn`；真实 job `j3t_092131_3` / `j3t_094024_2` / `j3t_094223_3` / `j3t_094632_4` / `j3t_094837_5` / `j3t_095048_6` |
| ~~P0~~ | ~~主动风冷进入 Icepak~~ | **DONE（边界接线，2026-12-07）**：低/高风量 `j3t_091109_1` / `j3t_091840_2`；HTC 来源与状态随 job/页面返回；热签核仍 `NOT_VERIFIED` |
| ~~P1~~ | ~~热/电磁几何契约~~ | **DONE（2026-12-07）**：`shape/geom*` 进入热 payload；方/矩形实体方环；Maxwell `j3d_102300_1`/`j3d_102826_2` 与 Icepak `j3t_100820_9`/`j3t_101026_10` 同尺寸对照 |
| ~~P1~~ | ~~3D payload 数值校验~~ | **DONE（2026-12-07）**：`math.isfinite` + 范围/整数/尺寸关系；3D、热 payload 非法值均 400 且不创建 job |
| ~~P1~~ | ~~备用端口~~ | **DONE（2026-12-07）**：页面用 `location.origin`；桥接按实际端口放行 Origin；8765/8766 真实 job 与非法 Origin 403 |
| ~~P1~~ | ~~回归物理覆盖~~ | **DONE（2026-12-07）**：2D gap30/gap20、3D 方/矩形 TX、热方/矩形链路与哈希；`wpt_chain_regression.py --run-2d` 偏差 0.0%；计划任务 `WPT Pad Chain` 实跑 `LastTaskResult=0` |
| P1 | 完整热签核 | 已有 TX+RX 全模型/辐射/接触热阻；仍缺 k(T)/cp(T)、接触热阻实测、样机温度点、网格无关性 |
| P1 | 拼块磁板 3D 拼缝 | 3D 磁板按整块建模，L/k 相对实际拼块偏高 |
| P2 | 样机与实测 | 无物理样机、温升、Rac/Q、EMC/ICNIRP 实测 |
| P2 | 4K 结果栏密度 | DONE（3840 实测 `--rw` 526 px；四步导航；1471 计算 340 px；`ui_4k_20261207.png`） |
| P2 | CI/自动化 | 本地 CI 70 项 unittest + 2D/3D/链路检查通过；`WPT Pad Chain` 每日 12:00 已实跑；GitHub Actions 托管仍缺 `workflow` scope |
| P2 | 文档/编码 | `PROJECT_STATUS` 旧段落自相矛盾，2026-11-30 附录编码损坏；需按主计划统一口径 |
| P3 | 安装包/一键环境 | **PARTIAL（2026-12-08）**：`launch_wpt.bat` + `install_wpt.ps1`（检查 AEDT CPython、快捷方式、`-NoShortcut`/`-Uninstall`）；`wpt_find_aedt.py` 自动扫描/缓存 AEDT；`WPT Pad.exe` 与 zip 已打包并完成真实 2D/静态回退/默认数据目录验证；干净机未测 |
| P3 | 多语言/主题 | 非本轮目标 |
| P3 | DD/DDQ/BP | 暂停（延期）；按 M4/LC 顺序恢复，不能只改 `DD_PAUSED` |

## 5. 发布与同步状态

| 项目 | 状态 |
|---|---|
| GitHub | https://github.com/yzs00700/wpt-pad-designer（public） |
| Gitee | https://gitee.com/hello-yong/wpt-pad-designer（public，默认 `main`） |
| 许可证 | MIT |
| 基线提交 | `964ca82`（代码基线）；文档/修复已同步，最近功能提交 `48200ca`（`02962ff` 为历史发布基线） |
| 同步脚本 | `sync.ps1` / `sync.bat`：pull → add/commit → push origin + gitee |
| 认证 | GitHub 用 `gh` keyring；Gitee 用 Windows Credential Manager 中的 `hello-yong` token |
| 风险 | Gitee token 有有效期（约 7 天）；过期后需续期，否则 Gitee push 失败 |

> 历史说明：2026-11-26 的 Icepak 修复与状态文档曾提交为 `7fb92fa`；当前两端 `main` 已包含 `48200ca`。旧提交只作历史，不再代表当前状态。

## 6. 复现 / 验收命令

```powershell
# 1) 启动桥接（必须用 AEDT CPython）
& 'D:\ANSYS2025R2\ANSYS Inc\v252\AnsysEM\commonfiles\CPython\3_10\winx64\Release\python\python.exe' wpt_bridge.py

# 2) 静态编译检查
& $py -m py_compile wpt_bridge.py wpt_bridge_3d.py wpt_2d_worker.py wpt_3d_worker.py `
  wpt_regression.py wpt_3d_regression.py wpt_icepak_thermal.py

# 3) 2D 回归（默认不启动 AEDT）
& $py wpt_regression.py

# 4) 3D 回归（只读基线）
& $py wpt_3d_regression.py --check

# 5) 3D 真跑（单次 1–6 分钟）
& $py wpt_3d_regression.py --run circular

# 6) Icepak 单侧热筛查（单次约 2 分钟）
& $py wpt_icepak_thermal.py low
& $py wpt_icepak_thermal.py high
```

## 7. 建议下一步

1. **P0-1 零值/安装状态**：修 `wpt_icepak_thermal.py` 的 `q.get(...) or 默认值`，加 `insOn/ferOn/timOn/aluOn`；验收见主计划 TH-01/TH-02。
2. **P0-2 主动风冷**：把 `cool/fanQ/hEff` 或标定 HTC 写入 `/thermal` payload 与报告；验收 TH-03。
3. **P1-2 数值校验**：`validate_3d_payload` 加 `isfinite`/范围检查，非法输入结构化 400；验收 TH-05。
4. **P1-3 备用端口**：页面改用同源 `location.origin`，桥接按实际端口构造 Origin；验收 TH-06。
5. **P1-1 热/电磁几何**：DONE（方/矩形实体环 + 同尺寸 Maxwell/Icepak 对照）。
6. **P1-4 回归补物理路径**：0 值、风冷、端口、真实 2D/3D/热各一条；更新 CI。
7. **真实链路复跑**：圆形 TX+RX 3D→Icepak，保存 job/温度图/PDF；热签核等实测数据。
8. **文档收口**：按 `WPT_Pad_主计划与验收_20261204.md` 统一基线、数值、勾选表；修复编码损坏。
9. **后期**：LC-01–07 结构/材料库；DD/DDQ 按 Gate 恢复。

---

## 8. 审计勾选表

- [x] 主页面、视图、层序、安装复选框、TX/RX 四模式
- [x] 功率 10 W–10 kW、3 kW 边界原因、1250×0.1 Litz
- [x] 连续平面螺旋 3D、引线/端帽/锥度
- [x] 第 7 节 7.1/7.2/7.3 磁板形态（整装/拼装、圆形/方形、自动/手动外形）
- [x] 方形磁板 R 角 0–宽度/2，页面与 3D 建模同步
- [x] 两组小线圈 Maxwell 3D 自感复核（线圈1 −1.4%，线圈2 含引线 −2.3%）
- [x] 3D 视图自动适配、右侧 8.2 自建样品表、09 多视角图/温度图导入
- [x] TX/RX 3D 闪电电流特效（随模型旋转）
- [x] 5.6 引出线长度/出线方式；三级标题统一细竖线样式
- [x] 圆形线圈+方形磁板、矩形线圈+圆形磁板的 3D 单侧/组合求解
- [x] 两组小线圈 DCR 反推利兹线候选（130×0.1 / 160×0.1）与设计器偏差记录
- [x] 2D 轴对称对方形磁板明确拒绝并提示改用 3D
- [x] 候选搜索漏斗与方案锁定
- [x] 2D Maxwell 端到端 + worker 取消/关页清理
- [x] 3D 组合/单侧 TX/单侧 RX + 自动适配 + 回归
- [x] 仿真锁定、中止、看门狗、无假阳性
- [x] PDF 双 2D+3D / 仅 2D、附A/附B、新窗口
- [x] WebGL 降级
- [x] Icepak 求解器修复 + 单侧半模型 33.5/35.7 °C
- [x] Icepak TX+RX 全模型作业：`j3t_113338_2` / 自动图 `j3t_132426_1`，最高 43.87 °C
- [x] Icepak 温度场图自动导出并回传 `image_url`（worker 内完成）
- [x] 3D 投影热像（3D 轮廓投影 + 等温色带 + 中文 `温度℃` 色标；仅仿真中显示）
- [~] Maxwell → Icepak 损耗映射：页面/桥接已传 `losses_W`；独立 CLI 仍硬编码默认值
- [x] GitHub/Gitee 发布与 `sync.ps1` 双推（已同步；最近功能提交 `48200ca`）
- [x] 17 页 A4 PDF / 4K Edge 3840×2160 目视
- [x] WEVJ 2021 DD/DDQ 参考设计收录（`964ca82`）
- [x] P0-1 热模型 0 值/安装状态（`j3t_092131_3` 等 6 条真实 job）
- [x] P0-2 主动风冷进入 Icepak 边界（`j3t_091109_1` / `j3t_091840_2`；HTC 未标定）
- [x] P1-1 热/电磁几何契约（TH-04；`j3d_102300_1`/`j3d_102826_2` 与 `j3t_100820_9`/`j3t_101026_10`）
- [x] P1-2 `NaN/Infinity` 数值校验（49 项 unittest + 双端口 400）
- [x] P1-3 备用端口页面求解（`j3t_093218_1` / `j3t_092818_1`）
- [x] P1-4 回归补物理路径（2D×2/3D×2/热×2；`--run-2d` 0.0%；计划任务实跑 0）
- [ ] 完整热签核：k(T)/cp(T)、接触热阻实测、样机温度点
- [x] V1.0 / 2026 R1 已发布（**2026-12-10 提前发布，只发 zip**）：AEDT 自动查找、启动器、发布目录、打包 exe 2D、zip/SHA256、`verify_release.ps1 -Full` 均通过；同事机测试仍由你安排，不阻塞本次交付。计划见 `WPT_Pad_V1.0_发布计划_20261207.md`
- [~] DD / DDQ / BP：2026-12-04 暂停（延期），入口锁定，历史只读
- [x] 3D 参数扫描 UI（19 项）
- [ ] 拼块磁板 3D 拼缝
- [ ] 样机温升 / Rac/Q / EMC 实测
- [~] PDF 在 Firefox/Safari 的兼容性：Firefox 159 / WebKit 27.2 引擎级已验证报告与 Word；macOS 实机 Safari 仍未验证
- [x] 本地 CI 自动回归（`python wpt_ci.py`：unittest 61 项 + 2D/3D 存档回归通过）
- [ ] GitHub Actions 托管运行（当前 token 缺 `workflow` scope，未接入）


## 2026-11-30 收尾记录（编码损坏后重建）

> 原文 6 行中文在 `e0ff8d7` 写入时已损坏为 `?`，git 历史无法恢复；以下仅按 `TEST_REPORT` 与提交记录重建要点，不冒充原文。

- 2D 单侧/组合链路复测：约 195.4 / 189.6 s，另一条约 43.6 s；L 约 35.13 µH。
- 发现 L 计算约 1.09 倍偏差的 bug；修正后 38.23 / 35.05 µH，对比 31.368 µH 约 +11.7%。
- 0.6 / 0.8 mm 线径对比：L 21.88 / 19.90 µH，对比 20.03 µH 约 0.6%。
- `wpt_supervisor.ps1` 守护链路复测约 16 s。
- GitHub + Gitee 双远端同步。
- 当时剩余：DDQ/BP 3D、Firefox/Safari PDF。

---

## 2026-12-04 变更记录

- 基线由 `c1294ee` 更正为 `964ca82`；补最新 3D `j3d_112501_1`（42.07 / 28.57 / 0.6791）、Icepak 全模型 `j3t_113338_2`（43.869 °C）与温度图 `j3t_132426_1`。
- 4K 改为“Edge 3840×2160 已目视通过”；3D 扫描 UI、损耗映射、Icepak 接入改为当前口径；勾选表按证据重写。
- 2026-11-30 损坏附录按 `TEST_REPORT` 与提交记录重建，并标注“重建”。
- 新增 `WPT_Pad_主计划与验收_20261204.md` 作为唯一执行入口；本文件保留为状态/证据索引。
- 仍未完成：P1-1/TH-04（热/电磁几何契约）、P1-4（回归补物理路径）、热签核、Firefox/Safari PDF、GitHub Actions；DD/DDQ/BP 暂停。

## 2026-12-07 变更记录

- P0-1/P0-2/P1-2/P1-3 收口：新增 `wpt_thermal_spec.py`，`solve_payload` 改为 spec 驱动；层开关/零值/风冷/HTC 来源进入 job 与页面结果。
- 真实 Icepak job：零值 `j3t_092131_3`、负环境 `j3t_094024_2`、逐层关闭 `j3t_094223_3`/`j3t_094632_4`/`j3t_094837_5`/`j3t_095048_6`、低/高风量 `j3t_091109_1`/`j3t_091840_2`、双端口 `j3t_093218_1`/`j3t_092818_1`。
- 测试：`python -m unittest discover -s tests -v` 87 项 OK；`python wpt_ci.py` 通过（含 3D/链路/UI payload 一致性）。
- P1-1/TH-04：方/矩形改为实体方环；Maxwell TX `j3d_102300_1`/`j3d_102826_2`，Icepak `j3t_100820_9`/`j3t_101026_10`，同尺寸 250×250 / 300×200；证据 `validation_thermal_geometry_20261207.json`。
- P1-4：补真实 2D gap30/gap20（72.60/85.93 µH）与 3D/热链路哈希；`wpt_chain_regression.py --run-2d` 重跑偏差 0.0%；计划任务 `WPT Pad Chain` 已注册并实跑（`LastTaskResult=0`，每日 12:00，下次 2026-12-07 12:00）；证据 `validation_chain_20261207.json`。3D 为 TX 单侧非图形，无场图；链路判定 DONE。
- CL-02：三主题实机截图与悬停色已过（`ui_theme_dark/light/tech_20261207.jpeg`）；CL-03 在真实全模型作业 `j3t_111505_1` 运行中完成三主题闪电截图（`ui_lightning_dark/light/tech_20261207.jpeg`；153.6 s、220.36 °C、`plausible=false`，仅视觉证据）；P2-7 三主题/闪电已实机，DD 引线按暂停范围排除（CL-01 仍 PARTIAL）。
- P2-2：4K/宽屏结果栏与四步导航已完成；3840 实测 `--rw` 526 px，1471 计算 340 px；证据 `ui_4k_20261207.png`、`ui_nav_20261207.jpeg`；页面契约 8 项通过。
- P3-4：新增 `install_wpt.ps1`（AEDT/Python 检查、桌面/开始菜单快捷方式、`-NoShortcut`/`-Uninstall`）；README 补安装说明；契约测试 2 项；未打包 AEDT/Python。
- P3-4：新增 `wpt_find_aedt.py`：环境变量/注册表/标准路径/盘符浅扫描，缓存 7 天；本机找到 2025 R2 `D:\ANSYS2025R2\...\v252`；新增 6 项测试；V1.0 exe 将复用该查找器。
- V1.0 绿色版发布：本周每个工作日 5.5–6 h，周末不排；目标 2026-12-14~16；详细计划 `WPT_Pad_V1.0_发布计划_20261207.md`；当前 AEDT 自动查找、启动器、发布目录、打包 exe 2D 和 zip/SHA256 已完成，干净机测试待做。
- P2-3：2D/3D/热 payload、`thermalLosses`、`solvePayload`、`thermalPredicted`、热校准、`coreLossPv` 已抽到 `wpt-payload.js`；`computeCore` 已抓 23 组 golden（圆/方/矩形、功率、间隙、层开关、风冷）；`build_payload.py --check` 已入 CI；主计算/UI/报告仍未拆。
- 证据：`THERMAL_P0_P1_EVIDENCE_20261207.md` + `simulation_outputs/thermal_p0_20261207/`（含 `manifest_sha256.json`）。
- 热签核仍 `NOT_VERIFIED`：HTC 未标定、接触热阻为等效值、缺 k(T)/cp(T)、样机温度点与网格无关性。

## 2026-12-08 材料库/热物性复核

**结论：LC-05 UI/数据层 PARTIAL，LC-06 材料→求解联动 PARTIAL；热签核仍 `NOT_VERIFIED`。**

- 页面级（Playwright + headless Edge）：五类材料数量 13/11/6/7/8；自定义铝材保存后刷新仍在，选中后 payload `alu_k=99`；内置 PC95 解锁改 `fer_k=3.3` 后 payload 生效，恢复默认回到 4.0；console 0 error。脚本与 JSON 在 `E:\Personal\Temp\opencode\wpt-pad-sdd-20261207\verify_material_ui_20261208.*`。
- Payload 同步：Claude 只改了 HTML 内联 payload，`wpt-payload.js` 缺 `fer_/alu_/ins_/tim_/shell_` 字段，`build_payload.py --check` 失败；已补源文件并 `--write`，`--check` 通过。87 项 unittest、`wpt_ci.py`（含 3D/链路存量证据）全绿。
- 热 A/B（真实 Icepak job）：默认材料 `j3t_094812_1` 最高 218.34 °C；四类低导热 `j3t_095157_2` 最高 223.23 °C（+4.89 °C）；材料 ID/名称/k/ρ/cp 均进入结果 `materials`。证据：`verify_mat_ab_base.*`、`verify_mat_ab_lowk.*`、`verify_mat_ab_summary.json`。
- 电磁 2D 极端点（真实 Maxwell job，`auditMode`）：基准 `L 72.64 µH / M 51.33 / k 0.7066 / 铝损 0.0163 W`；`ferMu=1` → `L 5.51 µH / M 0.67 / k 0.1206`（μ 确实生效）；`aluSig=3.55e6` → `L 72.76 / 铝损 0.0378 W`（3 mm 铝板远厚于 85 kHz 趋肤深度 ≈0.29 mm，厚板涡流损耗随 σ 下降而升高，方向正确）。证据：`verify_2d_*` 与 `verify_2d_material_extreme_summary.json`。
- 边界：热 A/B 是“四类材料同时改”，**不是逐材料单变量**；`shell_thermal` 只进报告，Icepak 无外壳几何；`add_material()` 的同项目复用路径未单独验证（每次 job 新建工程）。k(T)/cp(T)、接触热阻实测、样机温度点、网格无关性仍缺 → 不能写“热签核合格”。
- 桥接环境：本机 8765 当前由系统 Python 3.12 启动，子进程 `ModuleNotFoundError: ansys`，热/3D 会直接失败；改用 AEDT CPython 3.10 的 8766 后同一请求成功。V1.0 启动器必须以 AEDT 自带 Python 启动桥接；`wpt_launcher.py` 已按此实现（待打包与干净机验证）。
- 顺带修复：`/detect` 在系统 Python 无 `ansys` 时 `importlib.util.find_spec('ansys.aedt.core')` 抛异常导致空响应；已包 `try/except`，返回 `pyaedt:false`。

## 2026-12-08 V1.0 启动器 / 09 UI / 发布目录

**结论：V1.0 本地 RC 已组装并验证（未对外发布），打包 exe 通过真实 AEDT 2D 冒烟；完整 CI PASS。干净机/同事机测试仍未做。**

- 发布状态：**2026-12-10 已提前发布**，只发 zip（`dist\WPT-Pad-V1.0-win64.zip`），不建 Gitee/GitHub Release、未上传 Release；同事机测试由用户另行安排。

- 09 UI：标题改为“计算仿真”；9.1/9.2 标题加状态徽标（`开启/3D/快速`、`关闭/双侧/细`，随 2D/3D、快速/精确、单侧/双侧、粗/标准/细联动）；移除顶部“启用/关闭仿真”总开关；把“ANSYS 仿真 + AEDT 检测状态”移到“运行所选仿真”按钮下方；桥接未连接时按钮禁用并显示原因。
- 优化向导：原生 `confirm()` 改为自定义整改弹窗，显示当前值 → 应用值、自动开关变化、清旧结果警告；确认写回，取消不改；股数只写 `<select>` 合法档位，Rac 整改为“单丝 −0.02 mm + 股数升档”，匝数下限 4，删除不可靠 A13；A02/A14 增加“只给建议、不改参数”弹窗（偏移扫描、收敛/网格）。
- 定标写回：新增圆形/矩形/方形形状选择与矩形尺寸字段；矩形写回 `rectLout/rectWout/rectLin/rectWin`，方形同步 `rectSquare`。Playwright 验证矩形 420×300 / 260×160、方形 400 / 250、圆形 260 / 140 均正确落地，console 0 error。
- 启动器：`wpt_launcher.py` + `WPT Pad.exe`（PyInstaller 6.22.3，约 16.5 MB）；**原生 WebView2 主窗口**，不是浏览器标签页；自动查找 AEDT/PyAEDT、端口回退、`%LOCALAPPDATA%\WPT Pad\` 数据目录、静态回退、关闭清理、单实例。源码启动器已验证 8767 新起、静态模式、关闭后端口释放。
- 启动页：方形 LOGO + 方形呼吸光效（LOGO 居中）；文字为 `WPT Pad`、`无线充设计器 2026 R1`（版本小字紧跟中文名）、`支持 ANSYS AEDT 2025 R2`；整块 320px 居中列、进度条与文字列左右对齐；不含长英文副标题，未安装提示不在启动页显示。
- 首次运行自动创建桌面快捷方式 `WPT Pad 2026 R1.lnk`，目标为发布目录 `WPT Pad.exe`，图标取 exe 图标。
- 发布目录 `dist\WPT Pad V1.0\`：exe + 页面 + 桥接/worker/契约/热物性/AEDT 查找 py + `materials.json` + LICENSE + README/CHANGELOG/KNOWN_ISSUES；文件 SHA256 与源码一致。
- 打包 exe 2D（真实 AEDT）：`j2d_111334_815`，42.9 s，L 72.6 µH、M 51.29 µH、k 0.7065、铝损 0.0173 W；`/detect` 找到 2025 R2 且 `outdir` 落在发布测试数据目录；`/solve` 200；测试后 8797 端口关闭。默认数据目录也已验证：不带 `--data-dir` 启动时 `outdir = C:\Users\dell\AppData\Local\WPT Pad\jobs_2d`。证据：`release_e2e_data\jobs_2d\jobs2d\j2d_111334_815.res.json`、`release_e2e_data\logs\bridge_8797.log`、`release_e2e_summary_20261208.json`。
- 验证：97 项 unittest OK；`build_payload.py --check` OK；`wpt_ci.py` 输出 `CI PASS: contract + UI payload + stored 2D/3D + chain evidence`；3D circular/dd/sq/rect 用真实 AEDT 重算（rect 597.8 s，circular 649.9 s）。
- 运行目录卫生：打包 exe 解压目录跑完 2D 后无 `batch.log` / `__pycache__` / `.pyc`；`batch.log` 与 `bridge_*.log` 落在数据目录 `logs\`。
- 打包 exe 运行行为：8765 被旧桥占用时自动选 8766 并 `/health` 200；GUI 窗口 WM_CLOSE 后 2.0 s 端口释放、`launcher.json` 清理。
- 页面“运行所选仿真”真实点击（打包桥接，2D）：`AGV-3kW-A_20261208_121534`，L 44.480 µH、M 30.370 µH、k 0.6829、铜损 31.108 W、铝损 10.735 W，`auditStat` 显示工程签核完成，console 0 error。证据：`verify_ui_run_2d_20261208.png` 与 `ui_run_data/`。
- 页面自动接续热仿真（EM 2D + 温度场，单侧/标准网格）：工程签核完成后自动提交 Icepak `j3t_122410_1`，最高 224.2 °C、105.1 s，热签核 `NOT_VERIFIED`；console 0 error。证据：`ui_thermal_data/`。
- 页面 3D 单侧实测（打包桥接）：`3d_circ_124108`，L 33.59 µH（TX 单侧仅自感/Bmax，M/k 不适用），`stat3d` 显示求解完成，console 0 error。证据：`ui_run_3d_data/`。
- 无 AEDT 原生静态模式：`--force-static` 启动原生窗口，`/health` 返回 `mode=static`，页面显示“AEDT 未连接”、运行按钮禁用；本地解析计算 19 ms 完成，仍可使用界面。打包 exe 静态窗口实测通过。
- 热启动：关闭主窗口默认保留后台桥接；打包 exe 二次打开实测 **3.21 s**；`--stop` 可完全停止桥接并释放端口，`--close-bridge` 可恢复“关闭即停”。
- 原生菜单：文件 → 打开数据目录 / 打开日志目录 / 完全退出（关闭桥接）；帮助 → 关于 WPT Pad。
- PDF 报告：单线圈报告 2 页、155 KB；完整 TX+RX 报告 10 页、1.29 MB，全部非空页；A4 打印，版本 `2026 R1`、中文名 `无线充设计器`；PDF 由 Edge/WebView2 内核生成。
- 发布包：`dist\WPT-Pad-V1.0-win64.zip`，SHA256 `594c2aecfd4ee4dede773aa658f34ce56410faf3c9973d61350511e9c3e2741e`；解压到空目录后 `SHA256SUMS.txt` 21 个文件全部匹配，exe 启动后 `/health` 200、`/detect` 找到 2025 R2、页面含“09 · 计算仿真”且无总开关；`verify_release.ps1 -Full` 自检通过。
- 边界：打包 exe UI 已实测 2D 电磁 + 自动接续热 + 3D 单侧；热签核 `NOT_VERIFIED`、材料库 `PARTIAL` 不变；干净机/同事机测试未完成。

## 2026-12-21 V1.4 定标工具修复重新发布（14.1 / 14.3 / 14.4 / 2D+3D 圆形分侧 RX）

**结论：V1.4 在原有第三组默认模型 / 验收三模式 / 向导 / 定标库基础上，完成定标工具修复、2D 与 3D Maxwell 圆形 TX/RX 分侧 RX 几何支持、导出 A4 修正并重新打包。14.1 桥接 API 升至 3 并规范化设备地址；解析模式静态桥接补齐 `/calib/*`；14.3 默认折叠、a–h 手风琴；手动 / 实测切换、气隙联动、统一保存；c–g 安装勾选尾部只显示“安装”，b 项标题栏 TX/RX 不同；二级标题 14px 加粗；14.4 全部测量按钮 3 s 倒计时锁定；定标库 JSON 导入/导出与扫描表 CSV；2D Maxwell 按 TX/RX 各自几何建模（AEDT 实测 RX 180/70 8 匝：L 60.18 / L2 18.25 / M 17.92 / k 0.5409；基线 72.6 / 72.59 / 51.29 / 0.7065 不变）；3D Maxwell 圆形 TX+RX 分侧独立建模（AEDT 实测 TX 250/120 12 匝 → RX 180/70 8 匝：L 57.12 / L2 19.57 / M 18.45 / k 0.5519；联动圆形基线 L 69.54 / M 49.59 / k 0.7132 不变），3D 提交不再弹确认框，方形/矩形/DD 分侧明确阻止；Icepak 热仍按 TX 几何并在提交前确认；单侧报告补齐 `@page A4`，PDF/Word 同源内容、Word 为 `.doc` + `WordSection1` A4。207 项测试通过，CI PASS，干净解压 exe 冒烟通过。**

- 发布包：`dist\WPT-Pad-V1.4-win64.zip`，SHA256 `90e47fc09af0cb195ed278a53c849e6a7a90266ef30875615e55b0856bd02250`，17,172,783 B，zip 内 1139 个文件；`SHA256SUMS.txt` 覆盖 1138 个文件；旁路 `.sha256` 匹配。
- 发布目录：`dist\WPT Pad V1.4\`（1139 个文件，`_internal\tcl86t.dll` 等运行时文件齐全；旧目录 `dist\WPT Pad\` 仍为 V1.2，不随本版更新；桌面快捷方式 `WPT Pad 2026 R1.4.lnk` 指向 V1.4）。
- 打包 exe：`WPT Pad.exe` SHA256 `c1db81d39bfcfba40de37ff8dde9af7f02187b1750e519e41e2396cbf6bb7edc`；`wpt-pad-designer.html` SHA256 `ea4f1a4425f2b8adba99b71eacdba60ef8e92aee50274f36cbc25324438e93d9`；`wpt-payload.js` SHA256 `b54d632938c24fc52c61a2fb8d7520476ec21458b47b9701c4a6f327f21eade6`；`wpt_bridge.py` SHA256 `20f53679f3c8a3bc29b1aa3b28f0de07af2aa0454674412471c4f4d77f4e7a2b`；`wpt_bridge_3d.py` SHA256 `359fd8d4e68d4e4cf3864c3106dbd54d72c9923368f0b133db256ba763d94588`；`wpt_contract.py` SHA256 `e83a0830bf5383e5e6b9ca6b57483d561c45f06ba164989f13b18c91c372fd35`（源码/发布目录/ZIP 一致）。
- 验证：`wpt_ci.py` 退出码 0（207 项 unittest、payload、2D/3D 存储回归、链路证据）；干净解压后 1138 项哈希全匹配、1139 个文件、`tcl86t.dll` 存在；启动 exe 后 `/health` `api_version=3`、页面含 `pickRx2d` / `pickRx3d` / 单侧 `@page A4` / 打印预览提示 / `calTestBar` / 缩略“安装”勾选 / `calRxDiff` / `calScanExport`、`/calib/config` 返回 `172.16.5.78:8088`、`/calib/state` 返回 `connected=true`（TH2830 读数正常）、退出后端口关闭且无残留进程；headless 审计 1366/1600/1920 无横向溢出、0 JS/控制台错误、真实 3 s 倒计时测量回填成功；2D 分侧几何 AEDT 证据 `validation_split_rx_2d.json`。
- 导出：PDF/Word 同源内容；PDF 单侧与完整报告均有 A4 `@page` 样式；Word 为 `.doc` HTML 兼容格式并带 `WordSection1` A4；PDF 通过打印预览选择“另存为 PDF / Microsoft Print to PDF”。
- 3D 分侧 RX：`wpt_bridge_3d.py` 圆形路径按 TX/RX 各自 OD/ID/N/线径/叠层/磁板/铝板/材料独立建模，RX 位于 `Z = 气隙 + TX 线圈高`，返回 `L`（TX 自感）/ `L2`（RX 自感）/ `M` / `k = M/√(L1·L2)`，引线修正分别按 TX 与 RX 的 `N²`；`wpt_contract.py` 校验 `rx` 子对象且仅允许圆形；`wpt-payload.js` 写入 `rx`；页面 3D 提交/扫描移除确认框并阻止非圆形分侧，结果/报告新增 L2 与 RX 引线修正行。AEDT 实测：分侧 RX L 57.12 / L2 19.57 / M 18.45 / k 0.5519（`validation_split_rx_3d.json`，371.5 s）。
- 3D 回归：联动圆形基线本轮重跑 AEDT，L 69.54 / M 49.59 / k 0.7132 与原基线一致；DD/方形/矩形分支未改，沿用既有数值基线并刷新代码哈希（未重跑 AEDT）。
- 打包脚本：`tools/package_v14.py` 改为先写 `.new` 暂存目录再切换，避免暖桥接占用 DLL 时把发布目录删到一半。
- 修复记录：`WPT_Pad_V1.4定标工具修复记录_20261221.md`；V1.4 包内文档同步更新构建日期 2026-12-21。
- 边界：2D 与 3D 已支持圆形 TX/RX 分侧几何（3D 仅圆形 TX+RX）；3D 方形/矩形/DD 分侧未实现；Icepak 热仍按 TX/联动几何并在提交前确认；热签核 `NOT_VERIFIED`；DD/DDQ/阵列仍锁定；偏移/倾斜未进 3D 模型。

## 2026-12-11 V1.2 3D 短轴 0.7 / 单双侧同特效 / 原生主题发布

**结论：V1.2 已构建并更新桌面。3D 磁场线圈短轴收为 0.7×；TX+RX 环向错开 22.5°；轴截面椭圆/中心线/箭头/亮点全同色同透明度；单侧/双侧都画中心 6 线；原生菜单栏跟随主题（标题栏 DWM 深色）。187 项测试通过，CI PASS。**

- 发布包：`dist\WPT-Pad-V1.2-win64.zip`，SHA256 `0e51d2f24ade1359f54724962f8533076645a9f6b7f892ec53995f70f800f79a`，17,246,567 B，zip 内 1139 个文件；`SHA256SUMS.txt` 覆盖 1138 个文件。
- 桌面版：`dist\WPT Pad\` 已更新为 V1.2；旧版备份 `dist\WPT Pad V1.1-old-20261211`；快捷方式 `WPT Pad 2026 R1.2.lnk`；标题/顶栏/启动图 `2026 R1.2`。
- 干净目录：1138 项哈希全部匹配；`verify_release.ps1 -Full` 通过：真实 2D `43.7 s, L 72.6 / M 51.29 / k 0.7065`，`RELEASE SMOKE PASS`。
- 3D：短轴比例 0.7、环向偏移 π/8；轴截面单侧/双侧均 10 椭圆 / 6 中心线 / 6 箭头 / 30 亮点，四类颜色/透明度一致。
- 原生窗口：菜单栏 ProfessionalColorTable 跟随主题；标题栏 DWM 深色（Win10 最终由系统控制）。
- 修复记录：`WPT_Pad_V1.2修复记录_20261211.md`。
- 边界：热签核 `NOT_VERIFIED`；页面文件需手动重启；标题栏若仍白，后续可改无边框自绘标题栏。

## 2026-12-11 V1.1 3D 磁力线错开 / 全同色 / 启动图发布

**结论：V1.1 已构建并更新桌面。TX+RX 时 RX 组磁力线相对 TX 组错开 22.5°，两组不再重合；轴截面椭圆环/中心线/箭头/亮点全同色；启动图尾数重叠修复；版本号改为两位（1.1、1.2…）。187 项测试通过，CI PASS。**

- 发布包：`dist\WPT-Pad-V1.1-win64.zip`，SHA256 `a82d625c8a83a7c3705b68926426919ed342075c0eb56744454e153d1d34dcd0`，17,240,544 B，zip 内 1139 个文件；`SHA256SUMS.txt` 覆盖 1138 个文件。
- 桌面版：`dist\WPT Pad\` 已更新为 V1.1；旧版备份 `dist\WPT Pad V1.0-old-20261211d`；快捷方式 `WPT Pad 2026 R1.1.lnk`；标题/顶栏/启动图 `2026 R1.1`。
- 干净目录：1138 项哈希全部匹配；`verify_release.ps1 -Full` 通过：真实 2D `44.2 s, L 72.6 / M 51.29 / k 0.7065`，`RELEASE SMOKE PASS`。
- 3D 偏移：`fieldPhiOffset(0)=0`、`fieldPhiOffset(1)=π/8`；单侧 0。
- 修复记录：`WPT_Pad_V1.1修复记录_20261211.md`。
- 边界：热签核 `NOT_VERIFIED`；页面文件已设 D: 32–64 GB，需手动重启生效；不再自动定时重启。

## 2026-12-11 V1.0.9 轴截面磁场全同色发布

**结论：V1.0.9 已构建并更新桌面。轴截面的椭圆环、中心 6 根线、箭头、亮点统一为同一颜色（深色/科技 `#22d3ee`，浅色 `#0e7490`）；去掉 CSS 固定分色并新增同色回归断言。187 项测试通过，CI PASS。**

- 发布包：`dist\WPT-Pad-V1.0.9-win64.zip`，SHA256 `ead49279f0f4d76bf2988531201cc3649e6a8ea46665a0cefbbf1b0901b29fc3`，17,240,258 B，zip 内 1139 个文件；`SHA256SUMS.txt` 覆盖 1138 个文件。
- 桌面版：`dist\WPT Pad\` 已更新为 V1.0.9；旧版备份 `dist\WPT Pad V1.0-old-20261211c`；快捷方式 `WPT Pad 2026 R1.0.9.lnk`；标题/顶栏/启动图 `2026 R1.0.9`。
- 干净目录：1138 项哈希全部匹配；`verify_release.ps1 -Full` 通过：真实 2D `45.2 s, L 72.6 / M 51.29 / k 0.7065`，`RELEASE SMOKE PASS`。
- 启动图：版本尾数“9”与旧“8”重叠已修复（重绘区域扩到 x=428 并重新嵌入 exe）。
- 同色验收：椭圆环/中心线/箭头/亮点计算颜色一致；单侧 0 中心线；viewBox 不裁切。
- 修复记录：`WPT_Pad_V1.0.9修复记录_20261211.md`。
- 边界：热签核 `NOT_VERIFIED`；3D 内存问题已设 D: 页面文件 32–64 GB，待重启生效。

## 2026-12-11 V1.0.8 轴截面磁场 / 状态栏 / 3D 回退发布

**结论：V1.0.8 已构建并更新桌面。轴截面磁场按定稿预览重做（每侧 5 个椭圆 + 配对时中心 6 根流动线，流速减半、单侧隐藏）；3D 状态栏缩短上移并去掉“实体绕组”；轴截面/俯视图多余文字删除；3D 磁力线回退 V1.0.6 原效果。187 项测试通过，CI PASS。**

- 发布包：`dist\WPT-Pad-V1.0.8-win64.zip`，SHA256 `229e5b63fe08e3db575db4578e888b72856a782c78ab38557e7249eb7526869c`，17,238,915 B，zip 内 1139 个文件；`SHA256SUMS.txt` 覆盖 1138 个文件。
- 桌面版：`dist\WPT Pad\` 已更新为 V1.0.8；旧版备份 `dist\WPT Pad V1.0-old-20261211b`；快捷方式 `WPT Pad 2026 R1.0.8.lnk`；标题/顶栏/启动图 `2026 R1.0.8`。
- 干净目录：1138 项哈希全部匹配；`verify_release.ps1 -Full` 通过：真实 2D `74.1 s, L 72.6 / M 51.29 / k 0.7065`，`RELEASE SMOKE PASS`。
- 轴截面验收：配对 10 椭圆/6 中心线/6 箭头/30 亮点；单侧 0 中心线；viewBox 不裁切；三主题截图通过。
- 修复记录：`WPT_Pad_V1.0.8修复记录_20261211.md`。
- 边界：热签核 `NOT_VERIFIED`；阵列/DD/DDQ 仍锁定。

## 2026-12-11 V1.0.7 矩形包络 / 标注 / 磁力线 / A09 / Word 修复发布

**结论：V1.0.7 已构建并更新桌面。矩形线圈的磁板/绝缘/TIM/铝板/外壳按长×宽同步；3D 标注区分矩形与方形；配对磁力线改为跨气隙单组闭合环；A09 只在 Icepak 铝板温度存在时判定；Word/WPS 报告补 A4 页面与跨页控制；仿真组合审计补齐单侧 2D 口径与偏心提示。187 项测试通过，CI PASS。**

- 发布包：`dist\WPT-Pad-V1.0.7-win64.zip`，SHA256 `ab36a18e65e490adaf40c632ec97973bc6e861cceaf4e936c79639206faa5d26`，17,238,942 B，zip 内 1139 个文件；`SHA256SUMS.txt` 覆盖 1138 个文件。
- 桌面版：`dist\WPT Pad\` 已更新为 V1.0.7；旧版备份 `dist\WPT Pad V1.0-old-20261211a`；快捷方式 `WPT Pad 2026 R1.0.7.lnk`；标题/顶栏/启动图 `2026 R1.0.7`。
- 干净目录：1138 项哈希全部匹配；`verify_release.ps1 -Full` 通过：真实 2D `182 s, L 72.6 / M 51.29 / k 0.7065`，`RELEASE SMOKE PASS`。
- 新增回归：`tests/test_wpt_shape_field_regression.py`（矩形包络、9 种标注、配对/单侧/对比磁力线）；`test_wpt_verdict_single_side.py` 改为无 Icepak 时 A09 `NOT_RUN`，并新增单侧 2D 成对 k 门禁。
- 仿真审计：`WPT_Pad_仿真组合审计_20261211.md`；修复单侧 2D 签核状态误显示 M/k、A01 误用成对 k、2D 偏心提示未显示。
- 修复记录：`WPT_Pad_V1.0.7修复记录_20261211.md`。
- 边界：热签核 `NOT_VERIFIED`；阵列/DD/DDQ 仍锁定。

## 2026-12-10 V1.0.6 修复发布

**结论：V1.0.6 已构建并更新桌面。原生启动图重做、3D 标注缩写、非最大化不再缩按钮、AEDT 未安装层报错修复、数据记忆自动保存并写入工程、Word 报告专用样式。184 项测试通过，CI PASS。**

- 发布包：`dist\WPT-Pad-V1.0.6-win64.zip`，SHA256 `65befdbd056c28b160525452d7aca2e4f737e7cbf499743ed7cabffae639eee0`，17,249,576 B，zip 内 1139 个文件；`SHA256SUMS.txt` 覆盖 1138 个文件。
- 桌面版：`dist\WPT Pad\` 已更新为 V1.0.6；旧版备份 `dist\WPT Pad V1.0-old-20261210i`；快捷方式 `WPT Pad 2026 R1.0.6.lnk`；标题/顶栏 `2026 R1.0.6`。
- 干净目录：1138 项哈希全部匹配；`verify_release.ps1 -Full` 通过：真实 2D `38.5 s, L 72.6 / M 51.29 / k 0.7065`，`RELEASE SMOKE PASS`。
- 修复记录：`WPT_Pad_V1.0.6修复记录_20261210.md`。
- 边界：热签核 `NOT_VERIFIED`；阵列/DD/DDQ 仍锁定。

## 2026-12-10 V1.0.5 启动页间距与失败记录发布

**结论：V1.0.5 已构建并更新桌面。启动页块间距压缩到约一个字高；3D 失败自动写入工程 runs 并保存，仿真记录显示 job_id 与 AEDT 错误；导出/窄窗口/仿真动效沿用 V1.0.4。182 项测试通过。**

- 发布包：`dist\WPT-Pad-V1.0.5-win64.zip`，SHA256 `2f613322182bc5252123eef781e1e084067344b3ff40d0dc11246a1474c9cd45`，17,106,029 B，zip 内 1139 个文件；`SHA256SUMS.txt` 覆盖 1138 个文件。
- 桌面版：`dist\WPT Pad\` 已更新为 V1.0.5；旧版备份 `dist\WPT Pad V1.0-old-20261210g`；快捷方式 `WPT Pad 2026 R1.0.5.lnk`；标题/顶栏 `2026 R1.0.5`。
- 失败证据：`j3d_153512_1.res.json` / `.log`；错误 `Unable to create child process: 3dedy`，属于 AEDT 本机子进程问题；现已自动落盘为失败记录。
- 修复记录：`WPT_Pad_V1.0.5修复记录_20261210.md`。
- 边界：热签核 `NOT_VERIFIED`；阵列/DD/DDQ 仍锁定。

## 2026-12-10 V1.0.4 导出与窄窗口修复发布

**结论：V1.0.4 已构建并更新桌面。PDF 改为应用内预览/打印，Word 启用 WebView2 下载；启动页状态两行、行距 1.3；3D 窄窗口状态胶囊下移；仿真按钮增加运行特效；单侧 k/M 显示不适用。182 项测试通过。**

- 发布包：`dist\WPT-Pad-V1.0.4-win64.zip`，SHA256 `4be9ffbdcd4fe53f297ae51eb2854fdec9f3f14611e2f73c6fe97c8a31ad749a`，17,106,284 B，zip 内 1139 个文件；`SHA256SUMS.txt` 覆盖 1138 个文件。
- 桌面版：`dist\WPT Pad\` 已更新为 V1.0.4；旧版备份 `dist\WPT Pad V1.0-old-20261210e`；快捷方式 `WPT Pad 2026 R1.0.4.lnk`；标题/顶栏 `2026 R1.0.4`。
- 干净目录：1138 项哈希全部匹配；`verify_release.ps1 -Full` 通过：真实 2D `47.7 s, L 72.6 / M 51.29 / k 0.7065`，`RELEASE SMOKE PASS`。
- 修复记录：`WPT_Pad_V1.0.4修复记录_20261210.md`。
- 边界：热签核 `NOT_VERIFIED`；阵列/DD/DDQ 仍锁定。

## 2026-12-10 V1.0.3 左侧参数面板整理发布

**结论：V1.0.3 已构建并发布，只发 zip。左侧 14 个区、85 个标签完成分类/对齐审计：JSON 导出改为有边框按钮；顶部流程导航四步增加图标并保持单行；项目工作流顺序改为线圈补偿 → 结构封装 → 绝缘 → 磁板屏蔽 → 导热 → 散热/冷却；标签重复 0；紧凑数值框统一 72 px。179 项测试通过。**

- 发布包：`dist\WPT-Pad-V1.0.3-win64.zip`，SHA256 `161f978df364cdeb4534d4330bbda0f1c7d0514b5a419004b7f4b361e319e154`，17,103,799 B，zip 内 1139 个文件；`SHA256SUMS.txt` 覆盖 1138 个文件。
- 桌面版已更新：`dist\WPT Pad\` 为 V1.0.3（旧版备份 `dist\WPT Pad V1.0-old-20261210`）；桌面快捷方式 `WPT Pad 2026 R1.0.3.lnk` 指向该目录；界面标题/顶栏显示 `2026 R1.0.3`。
- 干净目录：1138 项哈希全部匹配；`verify_release.ps1 -Full` 通过：真实 2D `44.6 s, L 72.6 / M 51.29 / k 0.7065`，`RELEASE SMOKE PASS`，端口关闭。
- 打包 exe UI 实测：流程导航 1 行 / 4 图标；JSON 按钮 `btn`、边框 1 px；线圈补偿在结构封装之前；14 个区图标；无横向溢出、0 pageerror。
- 审计记录：`WPT_Pad_左侧参数审计_20261210.md`。
- 边界：V1.0.3 仍包含 R2 分类预留，阵列/DD/DDQ 锁定；热签核 `NOT_VERIFIED`。

## 2026-12-10 V1.0.2 参数面板审计发布

**结论：V1.0.2 已构建并发布，只发 zip。右侧 01–09 参数做了全量审计：04 拆为 4.1–4.4，删除补偿电容/选用股数/候选电流密度等重复项；05、09 改为左标签/右数值；未安装层不再显示假尺寸；单侧 Bmax 工作点按 TX 电流显示。178 项测试通过，打包 exe 实测 0 FAIL。**

- 发布包：`dist\WPT-Pad-V1.0.2-win64.zip`，SHA256 `5569afe409284623784f41e6ed5efcd2f5a59a481f2326bb5435005261b07101`，17,103,751 B，zip 内 1139 个文件；`SHA256SUMS.txt` 覆盖 1138 个文件。
- 干净目录：1138 项哈希全部匹配；`verify_release.ps1 -Full` 通过：真实 2D `34.1 s, L 72.6 / M 51.29 / k 0.7065`，`RELEASE SMOKE PASS`，端口关闭。
- 打包 exe UI 实测：单侧工程 `未验证 10 项待补`、0 FAIL；04 分组 4.1–4.4 存在；利兹线外径 1.54 mm；3D Bmax 5 mT @1.4 A。
- 审计记录：`WPT_Pad_右侧参数审计_20261210.md`。
- 边界：V1.0.2 仍包含 R2 分类预留，阵列/DD/DDQ 锁定；热签核 `NOT_VERIFIED`。

## 2026-12-10 V1.0.1 补丁发布（判定修复 / 参数整理）

**结论：V1.0.1 补丁已构建并发布，只发 zip。包内运行时与 UI 修复已用打包 exe 实测：单侧工程判定为“未验证 10 项待补”，0 项 FAIL；利兹线估算外径 1.54 mm 正常显示；系统边界提示正确。**

- 发布包：`dist\WPT-Pad-V1.0.1-win64.zip`，SHA256 `e256cf7bbe24ff46a5e56ec8f0bb88fb50ebe8630af83772aa41da169c852712`，17,101,029 B，zip 内 1139 个文件；`SHA256SUMS.txt` 覆盖 1138 个文件。
- 干净目录：1138 项 `SHA256SUMS.txt` 全部匹配；`verify_release.ps1 -Full` 通过：`/health` 200、AEDT 2025 R2、`/projects` 3 个种子工程、页面 OK、真实 2D `44.6 s, L=72.6, M=51.29, k=0.7065`、`PORT CLOSED`。
- 打包 exe UI 实测：加载 `单侧TX+线圈磁板-100W-A`，`Peddy=0`，总判定 `未验证`，胶囊 `未验证 10 项待补`，FAIL 项 0；A11 按线圈级 `NOT_RUN`；`litzODHint` 显示 `估算成品外径 ≈ 1.54 mm`；系统边界提示 DC 母线/高频基波/负载电压口径。
- 包内文档：`README.md`、`CHANGELOG.md`、`KNOWN_ISSUES.md` 已写 V1.0.1 补丁说明；`wpt_structure.py` 已随包发布。
- 边界：V1.0.1 包含 2026 R2 的“单线圈 / 线性阵列 / 特定耦合结构”分类预留，但阵列、DD、DDQ 仍锁定，不能新建求解；热签核仍 `NOT_VERIFIED`。

## 2026-12-10 V1.0 / 2026 R1 提前发布（正式交付）

**结论：V1.0 / 2026 R1 于 2026-12-10 提前发布，只发 zip；包内代码与 12-10 已验收版本一致，仅对齐 README/CHANGELOG 日期并重算 SHA256。干净目录复核通过：1135 个文件哈希全匹配，`verify_release.ps1 -Full` 真实 2D 39.5 s、L 72.6 µH / M 51.29 µH / k 0.7065，`RELEASE SMOKE PASS`，端口关闭。**

- 发布包：`dist\WPT-Pad-V1.0-win64.zip`，SHA256 `bcd477aaedba8551fe483efc06fafd8bbc1f3ef80c189a3b7b3094409996b479`，17,084,810 B，1136 个文件；旁路校验 `dist\WPT-Pad-V1.0-win64.zip.sha256`。
- 包内 `README.md`：构建日期 2026-12-10，发布日期 2026-12-10（提前发布；原计划窗口 2026-12-14 ~ 16）。
- 包内 `CHANGELOG.md`：新增 `V1.0 · 2026-12-10 发布` 条目，记录 1.5× 启动图、4K @150% 复核、热启动按 3–4 s 接受、验证项与只发 zip 的决定。
- 旧包保留：`dist\archive\WPT-Pad-V1.0-win64_7d9a07ba.zip`（回退用，不进入发布）。
- 验证：干净目录解压 + `SHA256SUMS.txt` 1135 项全部匹配；`verify_release.ps1 -Full`：`/health` 200、AEDT 2025 R2、`/projects` 3 个种子工程、页面 OK、真实 2D `39.5 s, L=72.6, M=51.29, k=0.7065`、`PORT CLOSED`。
- 分发：只发 zip；不建 Gitee/GitHub Release。同事机/另一台机器实测仍由用户安排，属于后续独立验证，不改变本次发布事实。
- 边界不变：热签核 `NOT_VERIFIED`；DD/DDQ/BP 仍不在 V1.0 范围。

## 2026-12-10 项目面板重排 / 两级工程文件 / 闪屏文字放大 1.5 倍

**结论：项目面板改为 `1.1 项目 / 1.2 文件导出 / 1.3 工程文件` 三段，项目下可管理多个工程文件；删除项目/最后一个工程文件均有连带删除确认；面板内说明性“备注”全部移除；闪屏文字缩至原来约一半。157 项 unittest、`wpt_ci.py` 与打包 exe 冒烟均通过。**

- 面板结构：`1.1 项目`（项目名称、新建项目、删除项目）；`1.2 文件导出`（PDF / Word / JSON）；`1.3 工程文件`（工程文件名称、新建、打开、保存、删除、工程文件夹、按项目分组的工程文件列表、仿真记录）。
- 两级模型：工程文件 JSON 新增 `project` 字段；`name` 仍为工程文件名；`GET /projects` 每项返回 `project`，无该字段的旧文件自动归入同名项目。
- 删除确认：删除项目时列出其下工程文件并二次确认，`POST /projects/delete-group` 批量删除（含 `.bak`）；删除工程文件时，若是项目内最后一个，提示项目将一并移除。
- 保存联动：工程文件保存同时写入项目名；活动工程保存/导出前仍会持久化当前工程文件，不再单独提供“保存工程”按钮。
- 启动图：`brand/splash.png` 标题约 16.5 pt、副标题与状态约 9.75 pt（在首轮减半基础上放大 1.5 倍），行距与段间距同步放大 1.5 倍；打包 exe 屏幕实测文字清晰、居中。
- 打包实测（2026-12-10）：闪屏 0.17 s 出现，主窗口 1.84 s 出现，窗口 `(160,40)` / `1600×960`；`verify_release.ps1` 通过（`/health`、`/detect` 2025 R2、`/projects` 3 个种子工程、页面检查）；真实 exe 内新建 2 个工程文件 → 按项目批量删除 2 个 → 剩余 3 个种子工程；`%TEMP%\_MEI*` 跑前/跑后 48 → 48（差值 0）。
- 发布包：`dist\WPT-Pad-V1.0-win64.zip`，SHA256 `bcd477aaedba8551fe483efc06fafd8bbc1f3ef80c189a3b7b3094409996b479`，1136 个文件，17,084,810 B（2026-12-10 发布版：闪屏 1.5× + 发布文档日期对齐）。
- 验证：157 项 unittest 通过；`build_payload.py --check` OK；`wpt_ci.py` 输出 `CI PASS`。
- 发布口径（2026-12-10 确认并执行）：**只发 zip**，不建 Gitee/GitHub Release；版本/日期冻结为 **`V1.0 / 2026-12-10`**（提前发布）；2026 R2 结构开发计划已批准，**12-10 起在独立分支启动 Phase 0**。
- 遗留不变：热签核 `NOT_VERIFIED`；另一台机器/同事机实测未做；热启动 3.9–5.1 s，已按 3–4 s 接受，不再阻塞 V1.0。

## 2026-12-09 启动页重排 / 桥接看门狗 / 启动体验

**结论：启动页按 380px 栅格重做（删除长英文、版本号紧跟中文名、整列左右对齐、上下间距成体系）；桥接掉线自动重启已实测；热启动 4.0–5.1 s；冷启动窗口约 35 s（首次启动允许范围）。干净机/同事机测试仍未做，热签核仍 `NOT_VERIFIED`。**

- 启动页（`_desktop_loading_html`）：LOGO 居中 + 方形呼吸光效；`WPT Pad` → `无线充设计器 2026 R1`（版本小字同排）→ 分隔线 → `支持 ANSYS AEDT 2025 R2`（纯文字）→ 状态行（左"正在检测 AEDT 并启动桥接…"、右"首次启动最长约 180 秒"）→ 进度条；所有块共用 300px 列宽，左右边缘对齐；已删除 `WPT · Wireless Power Transfer`。预览：`loading_preview_20261209.png`。
- 桥接看门狗（`_bridge_watchdog`）：以 TCP 端口存活判定（避免 2D/3D 求解期间 `/health` 变慢被误判为掉线），连续两次不可达后显示 WPT Pad 启动页 → 重启桥接 → 重新加载页面；重启失败显示带日志路径的错误页。**不再出现 WebView2 自带 Edge 错误页。**
- 热启动安全：单实例路径打开窗口前校验 `/health`；不可用则清理过期 `launcher.json` 并按正常流程启动。
- `--stop` 安全：仅当目标 PID 命令行含 `wpt_bridge.py` 才结束进程，避免 PID 复用误杀无关进程。
- 冷启动顺序：窗口显示后再启动桥接（`window.events.shown`，最多等 10 s）。
- 实测（打包 exe，默认数据目录 `%LOCALAPPDATA%\WPT Pad`）：
  - 冷启动：窗口 35.1–35.9 s 出现，桥接就绪约 70–80 s，页面随后加载；
  - 热启动：4.00 / 4.03 / 4.16 / 4.53 / 5.09 s（多次测量）；
  - 外部 `taskkill` 桥接：窗口自动恢复，新桥接进程接管，全程无 Edge 错误页（`final_after_bridge_kill_20261209.png` / `final_after_recover_20261209.png`）；
  - `--stop`：端口释放、`launcher.json` 清除。
- 本轮新增（2026-12-09 下午）：
  - `--close-bridge` 修复：看门狗重启的桥接与热启动复用的桥接，关窗时也会停止；打包 exe 实测 A 冷启动 `--close-bridge` 关窗 → 桥接停止；B 默认模式关窗 → 桥接保留；C 热启动 `--close-bridge` 关窗 → 桥接停止（证据 `close_bridge_fix_20261209.txt`）。
  - 发布目录残留空 `simulation_outputs/` 已删除，zip 条目 24 → 23。
  - 热物性测试 +7 项（五类默认/自定义/缺省/非法值/shell 仅报告/`tim_k`–`timK` 冲突当前行为）。**发现不一致**：`tim_k` 与 `timK` 同时给且不同时，材料记录取 `tim_k`，Icepak 取 `timK`；页面只发送同一值，正常不触发；未改生产代码，待主会话决定。
  - 4K 复核（3840×2160 @100%，headless Edge）：无横向溢出、0 控制台错误，证据 `E:\Personal\Temp\claude_20261209\uhd_4k_check_20261209.json`；正文字号偏小，建议 150% 缩放复核。Firefox 未安装未验证；Safari 不适用于 Windows。
  - 发布文档校对 10 项不一致已修正，清单 `E:\Personal\Temp\claude_20261209\DOC_PROOFREAD_20261209.md`。
  - 启动目标未达成：再次打开实测 3.9–5.1 s，需求目标 2–3 s。
- 验证：122 项 unittest 通过（退出码 0）；`build_payload.py --check` OK；`wpt_ci.py` 退出码 0，输出 `CI PASS`。
- 干净环境模拟（2026-12-09 09:40）：最终 zip 解压到空目录、使用全新临时数据目录，跑 `verify_release.ps1 -Full`：`/health` 200、`/detect` 找到 2025 R2、页面检查通过、真实 2D `102.2 s, L 72.6 µH, M 51.29 µH, k 0.7065`，`RELEASE SMOKE PASS`，端口关闭、无残留进程；21 文件校验通过、0 垃圾文件。证据：`E:\Personal\Temp\opencode\wpt-pad-sdd-20261207\clean_sim_20261209\clean_sim_evidence.txt`。**这是同一台机器上的干净目录/干净数据目录模拟，不等于另一台机器实测。**
- 发布包：`dist\WPT-Pad-V1.0-win64.zip`，SHA256 `bcd477aaedba8551fe483efc06fafd8bbc1f3ef80c189a3b7b3094409996b479`，1136 个文件（2026-12-10 发布版：闪屏 1.5× 调整 + 文档日期对齐）；
  打包方式 onedir（`WPT Pad/WPT Pad.exe + _internal/`），解压后目录内 `SHA256SUMS.txt` 校验通过，exe 启动后 `/health` 200、`/detect` 找到 2025 R2、`/projects` 返回 3 个种子工程、页面检查通过；跑前/跑后 `%TEMP%\_MEI*` 目录数差值为 0。
- 启动体验：双击后品牌闪屏 0.2–1.0 s 出现，主窗口 2.0 s 出现；窗口 1600×960，居中于工作区 `(160,40)`，不再被任务栏挡住。
- 工程库：`/projects` 端点 + `wpt_projects.py`；默认 `我的文档\WPT Pad\工程`（本机为 `E:\Personal\Documents\WPT Pad\工程`），可修改文件夹、打开外部工程文件、删除；首次启动幂等导入 3 个旧工程（`seed_projects/`）。2026-12-10 起工程文件带 `project` 字段，列表按项目分组，并支持 `POST /projects/delete-group` 批量删除。
- 旧工程恢复：从 Edge `Profile 2` 的 localStorage 解析出 2 个工程（`裸线圈-100W-A`、`单侧TX+线圈磁板-100W-A`），与磁盘 seed 逐字段一致；后者保留 `results.fem/fem3d/audit/thermal` 与 2 条 `runs`（1 条 locked）。证据：`E:\Personal\Temp\claude_20261209\edge_recovered_projects.json`。
- 启动状态：所有一级标题（左栏与右栏）默认收起，不再持久化展开态。
- 旧桥接保护：`/health` 增加 `api_version=2`；新版不会复用 8765 上缺少 `/projects` 的旧后台桥接，实测自动在 8766 启动新桥并返回 3 个工程。
- 数据安全：覆盖保存前保留 `*.wptproj.bak`；删除工程时一并清理；结果未变化时重复保存不再堆叠 `runs`。
- 报告导出：PDF（WebView2/Edge 打印）之外新增 Word（`.doc`，Word 兼容 HTML，图片尽量内嵌），打包 exe 实测下载 4356 B，含标题/`参数报告`/Word 命名空间。
- 热签核定标窗口：09 热设置内可录入 HTC、接触热阻、k(T)/cp(T)、网格无关性、样机温度点；支持 JSON 模板导出/导入；数据齐全且偏差 ≤5 K 才显示 `CALIBRATED`（工程内部），否则保持 `NOT_VERIFIED`。
- 跨引擎：Firefox 159 与 WebKit 27.2（Playwright）下页面 14 个一级/9 个二级全收起，`wpt.collapsed.v5=null`，报告窗口可打开，Word 下载成功，0 JS 错误、无横向溢出；macOS 实机 Safari 与系统安装版 Firefox 的打印对话框仍未测。
- 3D 场图恢复：`3d_circ_140327` / `3d_circ_162336` 已从仓库 `simulation_outputs` 复制到 `%LOCALAPPDATA%\WPT Pad\simulation_outputs`；实测 `model_geometry.png` 1800×1300 正常加载。图片缺失时显示“原始 AEDT 图未随工程迁移”，不再黑屏。
- 热物性：`timK` 与 `tim_k` 已统一为同一 TIM 导热系数；只给一个时两处同时使用，同时给出且不一致返回 400。
- 验证：157 项 unittest 通过（工程库、真实 AEDT 桥接、Playwright 工程/Word/热签核 UI、窗口几何、页面契约）；`build_payload.py --check` OK；`wpt_ci.py` 退出码 0，输出 `CI PASS`。
- 遗留：冷启动窗口出现前约 35 s 无界面（WebView2 + pythonnet 初始化）；再次打开 3.9–5.1 s，未达 2–3 s 目标；**另一台机器/同事机实测未做**（本机干净目录模拟已通过）；150% 缩放 4K 复核未做。

## 2026-12-04 后期专项指针

| 专项 | 入口 |
|---|---|
| 结构分类（单线圈 / 线性阵列 / 特定耦合） | 主计划 §5.3.1 |
| 阵列参数硬约束（N、安装平面、单圈绕线层数） | 主计划 §5.3.1、LC-03 |
| 通用材料库（磁板/外壳/绝缘/TIM/铝材） | 主计划 §5.3.2、LC-05/LC-06 |
| ANSYS 材料导入 | 主计划 §5.3.3、LC-07 |
| DD/DDQ/BP | 暂停；按主计划 §5.3 顺序恢复，不能只改 `DD_PAUSED` |

## 2026-12-07 文档合并

- 主计划补 Claude 计划 CL-01–CL-05 / P2-7、C1–C6、Gate M1–M3/AG 明细、§4.8 结果栏/报告硬规则、Codex 结构/材料库 §5.3.1–5.3.3。
- 本文件补后期专项指针；代码基线 `964ca82`、关键数值与未完成项不变。
- 文档/修复提交 `025bc15`、`6c008cd`、`49976b1`、`e8afc15`、`48200ca` 已推 Gitee 与 GitHub；当前两端已同步（最近功能提交 `48200ca`），GitHub 网络已恢复。
