# V1.1 修复记录（3D 磁力线错开 / 磁场全同色 / 启动图）

> 日期：2026-12-11  
> 桌面版：`dist\WPT Pad`，快捷方式 `WPT Pad 2026 R1.1`  
> 发布包：`dist\WPT-Pad-V1.1-win64.zip`

## 1. 3D 磁力线 22.5° 错开

- 问题：TX+RX 时 TX/RX 两组 8 条环向磁力线使用同一个 `phi`，完全重合，在同一位置交叉。
- 修复：
  - 新增 `fieldPhiOffset(c)`：TX 为 `0`，RX 为 `π/8 = 22.5°`，单侧为 `0`。
  - 磁力线与亮点都使用该偏移；TX+RX 两组交错排列，不再重合。
  - 单侧仍为 8 条，不偏移。
- 回归：`phi1 - phi0 = π/8`。

## 2. 轴截面磁场全同色

- 去掉 `.cfline` 的固定 `stroke:#7fe9ff`，以及 `.cfarrow/.cfdot` 的固定 `fill`。
- 椭圆环、中心 6 线、箭头、亮点统一为 `_fieldCol`：
  - 深色/科技 `#22d3ee`；
  - 浅色 `#0e7490`。
- 回归：四类元素计算颜色一致（`sameColor`）。

## 3. 启动图尾数重叠

- 旧“8”在 x=416–418 的像素未被重绘区域覆盖，新“9”叠上去形成双数字。
- 重绘区域扩到 x=428，重新写入版本文字；V1.1 显示 `2026 R1.1`。
- 重新嵌入 `WPT Pad.exe`。

## 4. 版本号规则

- 从 V1.1 起使用两位版本：`1.1 / 1.2 / 1.3 …`，不再使用 `1.0.x` 三位。
- 启动器 `VERSION = "1.1"`、`DISPLAY_VERSION = "2026 R1.1"`；快捷方式 `WPT Pad 2026 R1.1.lnk`。

## 5. 验证

- 3D 偏移：`phi1 - phi0 = π/8`（22.5°）。
- 磁场同色：`ellipse.fieldline`、`path.cfline`、`path.cfarrow`、`circle.cfdot` 计算颜色一致。
- 配对 10 椭圆 / 6 中心线 / 6 箭头 / 30 亮点；单侧 0 中心线；viewBox 不裁切。
- 全量 **187 项 unittest** 通过；`wpt_ci.py` → `CI PASS`；`build_payload.py --check` OK。
- 干净目录解压：`SHA256SUMS.txt` 1138 项全部匹配。
- `verify_release.ps1 -Full`：真实 2D `44.2 s, L 72.6 µH / M 51.29 µH / k 0.7065`，`RELEASE SMOKE PASS`。

## 6. 发布

- 发布包：`dist\WPT-Pad-V1.1-win64.zip`
- SHA256：`a82d625c8a83a7c3705b68926426919ed342075c0eb56744454e153d1d34dcd0`
- 大小：17,240,544 B；zip 内 1139 个文件；`SHA256SUMS.txt` 覆盖 1138 个文件。
- 桌面：`dist\WPT Pad` 已替换为 V1.1；旧版备份 `dist\WPT Pad V1.0-old-20261211d`；快捷方式 `WPT Pad 2026 R1.1.lnk`。
- 启动器 `--check` 正常识别 AEDT 2025 R2 / PyAEDT。

## 7. 边界

- 热签核仍 `NOT_VERIFIED`；阵列、DD、DDQ 仍锁定。
- 页面文件 `D:\pagefile.sys`（32–64 GB）已设置，需手动重启一次生效；不再自动定时重启。
