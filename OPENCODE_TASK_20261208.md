# WPT Pad Designer · opencode 交接单（2026-12-08）

> **代码基线**：HEAD `60b73b2`，但工作区有大量未提交改动，见 §1。
> **交接前第一件事**：`git diff` 审阅后先提交一次，再开始新开发。

---

## 1. 未提交改动（都在工作区）

| 文件 | 内容 |
|---|---|
| `wpt-pad-designer.html` | 本轮 UI 主体：工程材料库、判定优化、优化向导、08 定标重构、工程说明紧凑化、拼板块数等 |
| `materials.json` | 13 种磁板材料增加 `ansys` 对照名 |
| `wpt_thermal_spec.py` | 新增 `fer/alu/ins/tim/shell_thermal` 五类热物性解析 |
| `wpt_icepak_thermal.py` | 按 payload 设置磁板/铝板/绝缘/TIM 物性，不再硬编码 PC95/Al1060/PI |
| `PROGRESS_20261202.md` | 12-07 / 12-08 全部改动记录（四之补13–27） |
| `WPT_Pad_V1.0_发布计划_20261207.md` | 材料库由“不做”改为“已完成” |
| `WPT_Pad_主计划与验收_20261204.md` | M4 状态更新 |
| `OPENCODE_TASK_20261204.md` | 旧交接单（历史） |
| `WPT_Pad_评审报告…_20261130.md` | 未跟踪，评审报告 |

建议提交信息：
```
feat(ui): 工程材料库/判定优化向导/08定标库/工程说明归并；热物性接入 Icepak
```

---

## 2. 2026-12-07 / 12-08 已完成（不要重做）

### 2.1 工程材料库（LC-05 / LC-06）
- 左栏「辅助工具 → 工程材料」，五类：磁板 / 铝板 / 绝缘 / 导热 / 外壳。
- 内置 13+ 种材料，带 ANSYS 对照名；只读可复制；自定义可新增/编辑/复制/锁定/删除/导入导出。
- 自定义存 `localStorage['wpt.materials.v1']`，格式 `{version, items[]}`；内置编辑存 override，可“恢复默认”。
- 材料数据已**内嵌**到 HTML（`<script id="matBuiltinData" type="application/json">`），`file://` 直接打开也能显示；桥接可用时 `/materials.json` 再刷新。
- 求解联动：磁板 μ/Bs/热物性 → 解析/2D/3D/Icepak；铝电导率 → Maxwell；铝/绝缘/TIM/外壳 k/ρ/cp → Icepak；报告显示材料 ID、来源、库版本、内置/自定义。

### 2.2 判定优化
- 分组标题「验收结论」→「判定优化」；01 仍叫「验收判定」。
- 01 内二级：**1.1 总判定**、**1.2 优化向导**。
- 01 标题只显示「不合格 + N 项」或「合格」，不重复。
- A01–A15 与 20 项解析预筛合并为一个折叠「判定明细（A01–A15 + 解析预筛）」。
- 优化向导：A/B/C 徽标 + 参数按钮（气隙/磁板厚/铝板厚/股数/散热/TIM/风量/铝板尺寸/母线/匝数），点击先弹 diff，确认后写回左侧、清旧结果，可撤销、一键重算。
- 「整改方向」改名「向导说明」，移到最后。

### 2.3 08 基准定标
- 结构：**8.1 公开案例**（收起）→ **8.2 手动定标**（收起三角在标题右）→ **8.3 手动定标库**。
- 8.2 分组 a/b/c/d：测量口径、线圈几何、磁板、实测电参数；单只/成对模式自动启用或禁用 M/k。
- 定标库：保存 / 设基准 / **写回设计** / 编辑 / 锁定 / 删除；旧版单条定标自动并入。
- 写回设计会把 OD/ID/匝数/气隙/磁板形状/安装方式/尺寸/厚度写回左侧，并关闭“内径自动生成”。
- k 标注「M/L 近似」；Q 留空按 ωL/Rac 自动算。
- 8.4「当前数据来源等级」移入「工程说明 → 定标与数据来源」。

### 2.4 其他 UI
- 02 结果总览：k 与 Q 并排，Q 随 TX/RX 配对状态标注。
- 显示对象：单侧 TX / 单侧 RX / TX+RX 配对 / TX/RX 对比。
- 拼装参数：拼装边长（块）+ 拼装块数（总），N×N 正方形联动，圆形默认整块、方形默认拼装。
- 绝缘/导热厚度支持手输三位小数（0.055），与滑块双向同步。
- 工程说明：6 个小节，字号层级 12 / 11.5 / 10.5，间距压缩；14.6 默认收起。
- 项目切换/加载记录后 3D 相机复位（iso、zoom=1、目标点为当前模型中心）。
- 右栏 03/05/08 标题标签隐藏，减少重复。

---

## 3. 待办（按优先级）

### P1-A 热签核（最高优先，部分依赖实测）
**目标**：把“温度筛查”推进到可签核口径。

1. 温度相关材料：磁板/铝/绝缘/TIM/铜的 `k(T)`、`cp(T)` 曲线（当前常数）。
2. 接触热阻：支持实测标定值并标注“实测/等效”。
3. 样机温度点：导入实测点（线圈/磁板/铝板），与 Icepak 输出偏差表。
4. 报告：区分“筛查/签核”，无实测数据保持 `NOT_VERIFIED`。

**验收**：一次 3D→Icepak 全模型返回 `job_id`、温度表、热点图；PDF 含本次图；有标定数据给偏差表，无数据明确未验证。

### P1-B 定标写回支持矩形
当前「写回设计」只写圆形 `circOD/circID`。矩形工程应按 `rectLout/rectWout/rectLin/rectWin` 写入，并同步 `rectSquare` 状态。

**验收**：矩形定标记录写回后，`geomLout/geomWout/geomLin/geomWin` 与记录一致。

### P1-C 优化向导覆盖更多项
当前 11 项有按钮（A01/A03/A04/A05/A06/A07/A08/A09/A10/A11/A12/A13）。A02 偏移、A14 收敛、A15 证据、B5 热、B11 材料仍只提示“需补仿真/实测”。

**验收**：至少把 A02（提示补偏移扫描）、A14（提示加密网格/放宽收敛）纳入向导说明。

### P2-A CI
- 解析/契约/接口测试，不依赖 AEDT。
- 回归执行真实代码路径，不只静态检查。
- 可选 nightly：`wpt_3d_regression.py --check`。

**验收**：一条命令跑完，失败能定位用例。

### P2-B 4K / PDF 兼容
- 3840×2160 目视：左右栏、3D、轴截面、结果表不重叠不截断。
- PDF 在 Firefox/Safari 打印预览：分页、图片、表格不溢出。

### P2-C 文档与 HEAD 同步
- `README.md`、`PROJECT_STATUS.md` 更新到当前 HEAD 与“DD 暂停”口径。
- 备份/临时文件归档。

### P3 Agent MVP（单目标效率最大）
- LLM 编排 + 确定性优化器 + A01–A15 裁判；LLM 不直接算参数。
- 范围：圆形/矩形；单目标效率最大；约束 k/Bmax/EMF/窗口/电压/温升。
- 流程：LHS 20–40 点 2D → 代理模型 → BO → Top-3 3D/热 → 裁判 → PDF。
- 护栏：预算、不自动签核、缺证据 `NOT_VERIFIED`、固定种子可复现。

---

## 4. 关键约束（不要让 opencode 破坏）

1. **DD / DDQ / BP 暂停**：`const DD_PAUSED=true`；不要为了 DD 改 3D 构建器或恢复入口。恢复时改 `false`。
2. **所有结论必须绑证据**：未跑、缺数据、未收敛一律 `NOT_VERIFIED`，不得写“合格”。
3. **材料库不要只改下拉**：必须同时进入 `FER_MAT` / `ALU_MAT` / `INS_MAT` / `TIM_MAT` / `SHELL_MAT` 与热 payload。
4. **改 `wpt-views-*.js` 后必须跑 `build-views.ps1`**，否则内联块与源不一致。
5. **3D 回归**：`python wpt_3d_regression.py --check` 退出码 0 才算过。
6. **不要手写 8.x 序号**：`.subhd` 有自动编号；手写会和自动编号叠加（已踩过坑）。
7. **`initSubNumbers` 只认 `.subhd` 和 `[data-sub]`**；新增内部小标题用 `.subLite` 避免抢序号。

---

## 5. 快速自检

```powershell
# 1. 桥接
curl.exe -s http://127.0.0.1:8765/health

# 2. 页面无 JS 错误（headless Edge）
& "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --headless=new --disable-gpu --virtual-time-budget=4000 --dump-dom http://127.0.0.1:8765/ 2>err.txt | Out-Null
Select-String -Path err.txt -Pattern "Uncaught|SyntaxError|ReferenceError|TypeError"

# 3. Python 语法
python -m py_compile wpt_thermal_spec.py wpt_icepak_thermal.py

# 4. 3D 回归
python wpt_3d_regression.py --check
```

**关键 DOM 检查点**：
- `#matList .matItem` 数量 = 当前类别材料数
- `#calLibList` 有记录时显示卡片，`#calTbl` 显示对比
- `#vcDetail` 默认收起，`#vcFix .vcFixRow` 有 A/B/C 徽标
- `#benchFold`、`#sampleFold`、`#credBody` 默认收起
- `#tileN` 总块数、`#tileNv` 显示「N 块 · n × n」

---

## 6. 已知限制（写进报告时不要夸大）

- 热签核 `NOT_VERIFIED`（常数物性、无实测标定）。
- 单侧口径 k 用 M/L 近似；TX/RX 不同规格时不准。
- 定标写回目前仅圆形几何。
- 3D 预览拼缝为视觉放大，不是真实 0.1 mm。
- 磁线智算仅为入口占位，未启用任何自动操作。
- 当前项目定位：**设计初选 + 2D/3D 电磁校核 + 单侧热筛查**，不是量产签核工具。
