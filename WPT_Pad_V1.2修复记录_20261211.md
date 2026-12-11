# V1.2 修复记录（3D 短轴 0.7 / 单双侧同特效 / 原生主题）

> 日期：2026-12-11  
> 桌面版：`dist\WPT Pad`，快捷方式 `WPT Pad 2026 R1.2`  
> 发布包：`dist\WPT-Pad-V1.2-win64.zip`

## 1. 3D 磁场线圈短轴 0.7×

- 线圈内侧半径与竖直长轴不动；
- 外侧向内收，径向短轴变为原来的 **0.7 倍**：
  `r = rOff + baseR × 0.7 × (1 - cosθ)`；
- 亮点使用同一比例；单侧/双侧都生效。

## 2. 3D 环向错开

- TX+RX 时 RX 组相对 TX 组错开 `π/8 = 22.5°`；
- 单侧仍为 8 条、不偏移；磁力线与亮点同步。

## 3. 轴截面磁场全同色/同透明度

- 5 个椭圆环、中心 6 线、箭头、亮点全部 `#22d3ee`、`opacity 0.5`；
- 浅色主题 `#0e7490`、`opacity 0.5`；
- 光晕统一 `3px / 0.45`，不再出现中心线发白。

## 4. 单侧/双侧同特效

- 单侧 TX、单侧 RX、双侧 TX+RX 都画中心 6 线；
- 单侧以本侧板中心为基准，双侧以气隙中点；
- 回归断言：单侧/双侧均为 10 椭圆 / 6 中心线 / 6 箭头 / 30 亮点。

## 5. 原生窗口主题

- 标题栏：调用 Windows DWM `DWMWA_USE_IMMERSIVE_DARK_MODE`，并强制重绘边框；
- 菜单栏：WinForms `MenuStrip` 使用自定义 `ProfessionalColorTable`，深色背景/浅色文字；
- 页面主题切换通过后台 watcher 每 1.5 s 读取 `document.body.dataset.theme`，同步原生菜单/标题栏；
- 说明：Windows 10 的标题栏最终颜色仍受系统 DWM 控制；菜单栏已跟随主题。

## 6. 验证

- 3D 短轴比例回归 `0.7`；环向偏移 `π/8`。
- 单侧/双侧均为 10 椭圆 / 6 中心线 / 6 箭头 / 30 亮点；四类元素颜色/透明度一致。
- 全量 **187 项 unittest** 通过；`wpt_ci.py` → `CI PASS`；`build_payload.py --check` OK。
- 干净目录解压：`SHA256SUMS.txt` 1138 项全部匹配。
- `verify_release.ps1 -Full`：真实 2D `43.7 s, L 72.6 µH / M 51.29 µH / k 0.7065`，`RELEASE SMOKE PASS`。

## 7. 发布

- 发布包：`dist\WPT-Pad-V1.2-win64.zip`
- SHA256：`0e51d2f24ade1359f54724962f8533076645a9f6b7f892ec53995f70f800f79a`
- 大小：17,246,567 B；zip 内 1139 个文件；`SHA256SUMS.txt` 覆盖 1138 个文件。
- 桌面：`dist\WPT Pad` 已替换为 V1.2；旧版备份 `dist\WPT Pad V1.1-old-20261211`；快捷方式 `WPT Pad 2026 R1.2.lnk`。

## 8. 边界

- 热签核仍 `NOT_VERIFIED`；阵列、DD、DDQ 仍锁定。
- 页面文件 `D:\pagefile.sys` 32–64 GB 已设置，需手动重启一次生效；不再自动定时重启。
- Windows 10 标题栏深色受系统 DWM 影响，菜单栏已跟随；若标题栏仍白，可在后续版本改无边框自绘标题栏。
