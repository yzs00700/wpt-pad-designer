# V1.0.9 修复记录（轴截面磁场全同色）

> 日期：2026-12-11  
> 桌面版：`dist\WPT Pad`，快捷方式 `WPT Pad 2026 R1.0.9`  
> 发布包：`dist\WPT-Pad-V1.0.9-win64.zip`

## 1. 问题

- 轴截面磁场里，椭圆环使用 `#22d3ee`，中心 6 根线/箭头/亮点被 CSS 强制成 `#7fe9ff`，看起来是两种颜色。
- 用户要求：**椭圆环、中心 6 根线、箭头、亮点全部同一颜色**。

## 2. 修复

- 去掉 `.cfline` 的固定 `stroke:#7fe9ff`，去掉 `.cfarrow/.cfdot` 的固定 `fill`。
- 视图统一输出一个 `_fieldCol`：
  - 深色/科技：`#22d3ee`；
  - 浅色：`#0e7490`。
- 椭圆环、中心 6 线、箭头、亮点全部使用 `_fieldCol`；不再分色。
- 光晕改为与线条一致的青色；浅色主题保留深青。
- 回归新增 `sameColor` 断言：`ellipse.fieldline`、`path.cfline`、`path.cfarrow`、`circle.cfdot` 的计算颜色必须相同。

## 3. 保留 V1.0.8

- 每侧 5 个椭圆 + 配对时中心 6 根流动线（waist=4、end=WcoilIn/2、流速减半、单侧隐藏）。
- 3D 状态栏缩短上移，去掉“实体绕组”。
- 轴截面/俯视图多余文字删除。
- 3D 磁力线回退 V1.0.6。

## 4. 验证

- 配对：10 椭圆 / 6 中心线 / 6 箭头 / 30 亮点；四类元素计算颜色一致（同色断言通过）。
- 单侧：中心线/箭头/亮点为 0；viewBox 不裁切。
- 全量 **187 项 unittest** 通过；`wpt_ci.py` → `CI PASS`；`build_payload.py --check` OK。
- 干净目录解压：`SHA256SUMS.txt` 1138 项全部匹配。
- `verify_release.ps1 -Full`：真实 2D `45.2 s, L 72.6 µH / M 51.29 µH / k 0.7065`，`RELEASE SMOKE PASS`。

## 4b. 启动图尾数重叠修复

- 现象：原生启动图版本文字末尾“9”与旧“8”重叠。
- 原因：重绘区域只到 x=415，旧“8”在 x=416–418 的像素未被覆盖。
- 修复：重绘区域扩到 x=428，重新写入 `2026 R1.0.9`；重新嵌入 `WPT Pad.exe` 并重打包。
- 新启动图 `brand/splash.png` 已随包；`brand/wpt_icon` 不变。

## 5. 发布

- 发布包：`dist\WPT-Pad-V1.0.9-win64.zip`（启动图修正后重新打包）
- SHA256：`ead49279f0f4d76bf2988531201cc3649e6a8ea46665a0cefbbf1b0901b29fc3`
- 大小：17,240,258 B；zip 内 1139 个文件；`SHA256SUMS.txt` 覆盖 1138 个文件。
- 桌面：`dist\WPT Pad` 已替换为 V1.0.9（含新 exe/启动图）；旧版备份 `dist\WPT Pad V1.0-old-20261211c`；快捷方式 `WPT Pad 2026 R1.0.9.lnk`。
- 启动器 `--check` 正常识别 AEDT 2025 R2 / PyAEDT。

## 6. 边界

- 热签核仍 `NOT_VERIFIED`；阵列、DD、DDQ 仍锁定。
- 3D 内存问题：已设置 `D:\pagefile.sys` 32–64 GB，需重启生效；重启后再跑 3D。
