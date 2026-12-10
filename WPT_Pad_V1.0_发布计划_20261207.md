# WPT Pad V1.0 绿色版发布计划（2026-12-07）

> 目标：**2026-12-14 至 12-16** 向老板/同事发布内部测试版 `WPT-Pad-V1.0-win64.zip`；**实际 2026-12-10 提前发布，只发 zip**。  
> 版本/日期口径：**`V1.0 / 2026-12-10`**（2026 R1）。
> 节奏：本周每个工作日投入 **5.5–6 小时**；当天未完成顺延到下一个工作日，周末不排、不压缩验收。  
> 形态：解压即用，`WPT Pad.exe` 启动器 + 页面/桥接；**不打包 AEDT**，目标机需已安装 ANSYS AEDT 与许可证。

## 1. V1.0 范围

### 必须有

- `WPT Pad.exe`：自动查找 AEDT → 启动桥接 → 打开默认浏览器
- 自动查找 AEDT：环境变量、注册表、标准路径、本地盘浅扫描、7 天缓存、手动 `--root`
- 端口冲突自动回退（8765 → 8766/8767）
- 数据写 `%LOCALAPPDATA%\WPT Pad\`，不写个人目录
- 关闭启动器时清理桥接；异常退出可再次启动
- zip 内含 README、CHANGELOG、已知限制、样例、SHA256
- 无 AEDT 时页面仍可做解析筛查；求解按钮明确提示需要 AEDT

### 明确不做

- 不打包 ANSYS/AEDT、许可证或驱动
- 不做安装器/管理员权限/自动更新
- 不做代码签名（内部测试先发 zip；如公司杀软拦截再补）
- 不承诺热签核；Icepak 仍是筛查
- 不新增结构分类/线性阵列/DD 功能（见主计划 §5.3.1、LC-01/LC-03；V1.1）
- ~~不做可编辑通用材料库界面~~ → **UI/数据层完成（PARTIAL，2026-12-08）**：磁板/铝板/绝缘/导热/外壳五类，自定义可增删改导入导出；页面→payload→热物性已用 Playwright 验证，Icepak A/B 温度随材料变化（218.34 → 223.23 °C，+4.89 °C）。**仍缺**：逐材料单变量 A/B、外壳未建几何（仅报告，未进 Icepak）、k(T)/cp(T)/接触热阻/实测温度点，热签核 `NOT_VERIFIED`。不阻塞 V1.0。

## 2. 本周每个工作日 5.5–6 小时

| 日期 | 任务 | 产出 | 完成标准 |
|---|---|---|---|
| 周一 12-07 | AEDT 自动查找器 | `wpt_find_aedt.py` + 6 项测试 | 本机找到 2025 R2；87 项测试通过（已完成） |
| 周二 12-08 | 启动器 + 便携化 + 首次打包（5.5–6 h） | `wpt_launcher.py`、`WPT Pad.exe`、端口回退、`%LOCALAPPDATA%` 数据目录、zip 骨架 | 本机解压可启动；`/health` 200；8765 占用可换端口；不写个人目录 |
| 周三 12-09 | 干净机测试 + 修阻塞（5.5–6 h） | 1 台装 AEDT 的同事机/VM 实测；修路径/权限/杀软问题 | 2D 冒烟通过；启动器自动找到 AEDT |
| 周四 12-10 | 全链路 smoke + 文档 + RC（5.5–6 h） | 2D/3D/热各 1 条；README、CHANGELOG、已知限制、SHA256 | `V1.0-rc` 可交付；无 P0 阻塞 |
| 周五 12-11 | Buffer/最终候选（5.5–6 h） | 修复试用问题、最终 checksum、发布清单 | 周五下班前冻结候选；未完成项周一上午处理 |
| 周一 12-14 | 最终候选/内部发布 | 最后 smoke + 发 zip + 快速开始 | 老板/同事可解压运行；发布窗口可延到 12-15/16 |
| 周二–三 12-15/16 | 试用反馈 | 收集问题、修阻塞项 | 阻塞项清零或明确延期 |

> 按每个工作日 5.5–6 小时排：首版 exe + 打包约 1 天，干净机测试约 1 天，全链路/文档约 1 天；周五是 buffer。**周末不排**；若周五仍未冻结，周一上午做最后修复，发布窗口保留到周三。首次 PyInstaller 构建、杀软拦截或 AEDT 版本差异可能各占 2–3 小时。

## 3. 发布验收清单

- [x] `WPT-Pad-V1.0-win64.zip` 解压到空目录可启动（解压后 exe `/health` 200、`/detect` 找到 2025 R2、页面正常）
- [x] `WPT Pad.exe` 自动找到 AEDT 2025 R2（或手动指定）
- [x] 页面 `http://127.0.0.1:<port>/` 打开，控制台 0 error（发布目录静态验证）
- [x] `/health` 返回 `ok:true`
- [x] 2D 求解冒烟通过（打包 exe，真实 AEDT）
- [x] 3D/Icepak 至少各 1 条链路或明确标 `NOT_VERIFIED`（存量 3D/热链路 + CI；热签核 `NOT_VERIFIED`）
- [x] 数据写入 `%LOCALAPPDATA%\WPT Pad\`（打包 exe 默认目录实测）
- [x] 关闭窗口默认保留后台桥接（热启动 4.0–5.1 s）；`--stop` 完全停止并释放端口、清理 `launcher.json`
- [x] 桥接被外部结束后窗口自动重启桥接并重新加载页面，不出现 WebView2 自带错误页
- [x] 启动页按 300px 栅格排版：LOGO 居中、`无线充设计器 2026 R1`、支持 AEDT 纯文字行、状态行左右对齐、进度条与列同宽；无长英文副标题、无胶囊标签
- [x] 品牌闪屏文字放大 1.5 倍（标题约 16.5 pt、副标题/状态约 9.75 pt），行距/段间距同步放大，打包 exe 实测 0.17 s 出现
- [x] 无 AEDT 机器：页面可用，求解按钮有明确提示（静态回退实测）
- [x] README/CHANGELOG/已知限制/SHA256 齐全（`SHA256SUMS.txt` 1135 个文件校验通过；zip SHA256 `bcd477aa…996b479`）
- [x] 工程库落盘（`wpt_projects.py` + `/projects`）；项目/工程文件两级管理（1.1 项目、1.2 文件导出、1.3 工程文件；按项目分组、批量删除）
- [x] 启动全部收起
- [x] onedir 打包（根除 `_MEI` 弹窗）
- [x] `--close-bridge` 关窗释放桥接（冷启动 / 热启动两条路径，打包 exe 实测）
- [x] 4K 3840×2160 @100% 复核：无横向溢出、0 控制台错误
- [x] 4K 3840×2160 @150% 复核（2026-12-10）：2560×1440 CSS + DPR 1.5 等效；`scrollWidth=clientWidth=2560`，无横向溢出，0 console error；截图 `E:\Personal\Temp\opencode\wpt_attachments\uhd_150_20261210.png`
- [x] 启动速度目标调整为 3–4 s（用户已接受；当前实测 3.9–5.1 s，不再作为 V1.0 阻塞项）
- [x] 干净目录 + 全新数据目录模拟验收（`verify_release.ps1 -Full`：`102.2 s`，L 72.6 / M 51.29 / k 0.7065，SMOKE PASS，端口关闭）
- [ ] 另一台机器/同事机独立实测（本机模拟已通过，不替代）
- [x] 版本号 V1.0，日期 2026-12-10（提前发布）

## 4. 主要风险

| 风险 | 影响 | 处理 |
|---|---|---|
| PyInstaller 未安装/首次构建失败 | 周四打包延期 | 周二先 `pip install pyinstaller` 并做最小 exe 验证 |
| 同事机 AEDT 版本/路径不同 | 找不到求解器 | 查找器支持 v252/v251/v242；失败时手动 `--root` |
| 杀软/SmartScreen 拦截未签名 exe | 同事不敢运行 | 内部 zip + 说明；必要时公司白名单/签名 |
| 干净机没有 AEDT 或许可证 | 2D/3D 无法验收 | 优先找有 AEDT 的机器；否则只验收页面/解析并明确标注 |
| 临时会议/打断 | 当日任务顺延 | 次日/周五 buffer；周末不排；不减少验收项 |

## 5. 当前进度（2026-12-08）

- [x] `wpt_find_aedt.py`：环境变量/注册表/标准路径/盘符浅扫描/缓存；本机找到 2025 R2
- [x] `launch_wpt.bat`、`install_wpt.ps1`：现有启动/快捷方式基础
- [x] `WPT Pad.exe` 构建：PyInstaller 6.22.3，约 12 MB，窗口版
- [x] 便携数据目录：`WPT_DATA_DIR` / `--data-dir`，写入 `%LOCALAPPDATA%\WPT Pad\`
- [x] 端口回退：8765 被占用时自动换端口（源码版实测）
- [x] 静态回退：无 AEDT 时仅解析模式，`/health` 200、`/detect` 正常、`/solve` 503
- [x] 发布目录组装：exe + 页面 + 桥接/worker/契约/查找器 + `materials.json` + LICENSE + README/CHANGELOG/KNOWN_ISSUES
- [x] 09 面板标题与状态徽标；总开关移除，ANSYS/AEDT 状态移到运行按钮下
- [x] 原生 WebView2 主窗口（非浏览器标签页）；启动页方形 LOGO + 方形呼吸光效、`WPT Pad` / `无线充设计器` / `2026 R1`
- [x] 首次运行自动创建桌面快捷方式 `WPT Pad 2026 R1.lnk`
- [x] 启动页只保留“支持 ANSYS AEDT 2025 R2”；未安装提示默认不在启动页显示
- [x] 无 AEDT 原生静态模式：`--force-static` 原生窗口 + 本地解析 19 ms，运行按钮禁用
- [x] 热启动：关闭窗口保留桥接，二次打开 3.21 s；`--stop` 完全停止，`--close-bridge` 关闭即停
- [x] 原生菜单：打开数据目录 / 日志目录 / 完全退出（关闭桥接）/ 关于
- [x] PDF 报告：单线圈 2 页 / 155 KB；完整 TX+RX 10 页 / 1.29 MB；版本 2026 R1，无空白页
- [x] 优化向导自定义整改确认弹窗；股数按合法档位写回；匝数下限 4
- [x] 97 项 unittest + 静态服务页面 0 console error
- [x] 发布目录 exe 真实 AEDT 2D 冒烟：`j2d_111334_815`，42.9 s，L 72.6 / M 51.29 / k 0.7065
- [x] 页面“运行所选仿真”真实点击（打包桥接）：2D 工程签核 `AGV-3kW-A_20261208_121534`，L 44.480 / M 30.370 / k 0.6829，console 0 error
- [x] 页面“EM 2D + 温度场”自动接续：工程签核后自动提交 Icepak `j3t_122410_1`，最高 224.2 °C、105.1 s，热签核 `NOT_VERIFIED`
- [x] 页面 3D 单侧真实点击：`3d_circ_124108`，L 33.59 µH，`stat3d` 完成，console 0 error
- [x] 打包 exe 端口回退：8765 被旧桥占用时自动选 8766，`/health` 200
- [x] 打包 GUI 关闭清理：WM_CLOSE 后 2.0 s 端口释放，`launcher.json` 删除
- [x] 定标写回支持矩形/方形：`rectLout/rectWout/rectLin/rectWin` 与 `rectSquare`，圆形回归通过
- [x] 优化向导 A02/A14 建议弹窗：只给偏移扫描/收敛网格建议，不自动改参数
- [x] 运行目录卫生：worker 在数据目录 `logs` 运行，发布目录不再出现 `batch.log`/`__pycache__`
- [x] 一键自检脚本 `verify_release.ps1`：health/detect/page，`-Full` 2D 通过
- [x] 3D circular/dd/sq/rect 基线重算与完整 `wpt_ci.py`：CI PASS
- [x] V1.0 zip/校验和：`dist\WPT-Pad-V1.0-win64.zip`，SHA256 见下方“当前进度”更新
- [x] 2026-12-10 最新重建：项目面板重排为 `1.1 项目 / 1.2 文件导出 / 1.3 工程文件`，工程文件按项目分组并支持连带删除确认；闪屏文字放大 1.5 倍且行距/段间距同步放大；157 项 unittest、`wpt_ci.py` CI PASS、打包 exe 冒烟与 `_MEI` 差值 0 均通过；zip SHA256 `bcd477aa…996b479`
- [x] **2026-12-10 提前发布**：只发 zip；包内 README/CHANGELOG 日期对齐后重打包，干净目录 1135 项哈希全匹配，`verify_release.ps1 -Full` 真实 2D 39.5 s / L 72.6 / M 51.29 / k 0.7065，`RELEASE SMOKE PASS`
- [x] **V1.0.1 补丁（2026-12-10）**：判定修复 + 参数整理 + 判定胶囊 + 利兹线估算外径；`dist\WPT-Pad-V1.0.1-win64.zip`，SHA256 `e256cf7b…c852712`；干净目录 1138 项哈希全匹配，`verify_release.ps1 -Full` 真实 2D 44.6 s，打包 exe UI 实测 0 FAIL
- [ ] 干净机/同事机测试
- [x] 代码提交/推送（Gitee + GitHub）；发布包未上传 Release

## 6. 参考

- 主计划：`WPT_Pad_主计划与验收_20261204.md` §5.1
- 状态：`PROJECT_STATUS.md`
- 自动查找：`wpt_find_aedt.py`
- 启动：`launch_wpt.bat` / `install_wpt.ps1`
