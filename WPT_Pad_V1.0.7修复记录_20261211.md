# V1.0.7 修复记录（矩形包络 / 标注 / 磁力线 / A09 / Word）

> 日期：2026-12-11  
> 桌面版：`dist\WPT Pad`，快捷方式 `WPT Pad 2026 R1.0.7`  
> 发布包：`dist\WPT-Pad-V1.0.7-win64.zip`

## 1. 矩形线圈包络

- `computeCore` 为磁板/铝板/导热层/外壳同时输出长边与短边：`DferL/DaluL/timL/DhousL`。
- 长边由线圈 `geomLout/geomWout + 边距` 推导，短边为 `ferSize`；矩形线圈不再被压成正方形。
- 磁板拼块改为 `nTileX × nTileZ`（按长/短边分别向上取整），`nTile` 为乘积。
- `wpt-views-1.js` 的 `outlineForD/outlineInsetD` 增加长边参数；3D 磁板、绝缘、TIM、铝板、外壳与 2D 轴截面、俯视图全部按矩形绘制。
- `syncFerUI` 拼块数由 `Math.round` 改为 `Math.ceil`，与计算一致。

## 2. 矩形 / 方形标注

- 3D 标注按实际长宽判断：`rect` 且长≠宽 → `矩形`；长=宽 → `方形`；`circ` → `圆形`。
- 覆盖 9 种组合：`TX矩形 / RX矩形 / TX+RX矩形`、`TX方形 / RX方形 / TX+RX方形`、`TX圆形 / RX圆形 / TX+RX圆形`，对比模式追加“对比”。
- 旧逻辑把 `sq` 与 `rect` 都映射成“方形”，已删除。

## 3. 配对磁场

- 轴截面：配对时左右各 5 个同心竖长椭圆，圆心在气隙中点 `Y(0)`，竖直半轴覆盖 `gap/2 + stack`，水平半轴从内径到外径；左右两组不越过 x=0 相交。
- 单侧模式：只围绕本侧线圈闭合；对比模式：TX/RX 各一组。
- 3D：配对只保留一组 `yc=0` 的闭合环，不再画 TX/RX 两组各 8 条；单侧/对比按本侧。
- 闪电保留为能量传输装饰，基础透明度 `0.72 → 0.38`，与磁力线区分。

## 4. A09 热判定

- 只有 `state.thermal.aluminum_max_C`（Icepak 铝板表面）存在时才判 PASS/WARN/FAIL。
- 未跑温度场：`NOT_RUN · 未跑温度场`；装了铝板也不再拿解析 `finT/aluT` 判 FAIL。
- 合规表新增“参考”状态（黄色），解析温升与叠层温降只作参考，不计入通过/超限；报告同步显示“参考”。
- `tests/test_wpt_verdict_single_side.py` 改为断言装铝板但无 Icepak 时 A09 必须 `NOT_RUN`。

## 5. Word / WPS 报告

- `wordReportHTML` 增加 `WordSection1` A4 页面、`mso-pagination:keep-with-next` 标题跟随、表格跨页控制。
- 封面、KPI、图片行改为块级布局，避免 WPS 打开时网格错位或图片并排。
- 保留表格 1 pt 边框、页边距、标题层级与备注框。

## 6. 版本号

- 启动器、页面标题、顶栏、报告封面/页脚、原生启动图统一为 `2026 R1.0.7`。
- `brand/splash.png` 版本文字已同步。

## 7. 验证

- 新增 `tests/test_wpt_shape_field_regression.py`：矩形包络长边、9 种标注、配对/单侧/对比磁力线几何（左右各 5 个、不越过中心线、单侧 yc<0、对比两组）。
- 全量 **186 项 unittest** 通过；`wpt_ci.py` → `CI PASS`；`build_payload.py --check` OK。
- 干净目录解压：`SHA256SUMS.txt` 1138 项全部匹配（0 缺失 / 0 不匹配）。
- `verify_release.ps1 -Full`：真实 2D `108.1 s, L 72.6 µH / M 51.29 µH / k 0.7065`，`RELEASE SMOKE PASS`。
- 截图证据：`E:\Personal\Temp\opencode\shots\pair_xsec.png`（配对轴截面）、`pair_3d.png`（3D 单组磁场）、`tx_xsec.png`（单侧）、`labels.json`（9 种标注）。

## 8. 发布

- 发布包：`dist\WPT-Pad-V1.0.7-win64.zip`
- SHA256：`765dd6d91e9e09a1c40a11842009cd15bd09f08b8ebb403e664e80d3285d60f3`
- 大小：17,238,759 B；zip 内 1139 个文件；`SHA256SUMS.txt` 覆盖 1138 个文件。
- 桌面：`dist\WPT Pad` 已替换为 V1.0.7；旧版备份 `dist\WPT Pad V1.0-old-20261211a`；快捷方式 `WPT Pad 2026 R1.0.7.lnk`。
- 启动器 `--check` 正常识别 AEDT 2025 R2 / PyAEDT。

## 9. 边界

- 热签核仍 `NOT_VERIFIED`；阵列、DD、DDQ 仍锁定。
- 磁场仍为示意，不是 FEM 真实场数据。
- AEDT 3D `Unable to create child process: 3dedy` 仍属本机环境问题，未在本轮解决。
