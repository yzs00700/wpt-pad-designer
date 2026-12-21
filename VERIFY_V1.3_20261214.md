# WPT Pad V1.3 验证交接（给 Codex，2026-12-14）

## 1. 地址

- 仓库根目录：`E:\Personal\Documents\Trae-CN\default`
- 分支：`feature/2026r2-structures`
- 交接包（V1.2 基线，含 bundle）：`E:\Personal\Documents\Trae-CN\default\handover\WPT_Pad_R1.2_20261211\`
- 任务与完成情况：`E:\Personal\Documents\Trae-CN\default\TASKS_V1.3_20261211.md`
- Python：`D:\Python\Python312\python.exe`

## 2. 本次改动文件（V1.3，未打包）

| 文件 | 改动 |
|---|---|
| `wpt-pad-designer.html` | 首屏单次 update、材料签名、主题 refreshTheme、顶部工具条（文件/帮助/保存+撤销/重做/刷新）、撤销快照栈、三种保存、xparam 分侧两列、RX 独立参数面板、板件尺寸 `dimOf` 修正 |
| `wpt-views-2.js` | 3D 按 `d.tx/d.rx` 分别建板；散热筋裁剪按板件形状 |
| `wpt-views-3.js` | 轴截面/平面按侧取尺寸；板件宽度按 `plateShapeOf` |
| `wpt-views-4.js` | `ensureGL()` 幂等懒加载 + 首次场景补传 |
| `wpt-views-5.js` | `refreshTheme()`；`init()` 不再解析期初始化 GL；`sceneKey` 加入分侧字段 |
| `wpt-views.js` | 生成物（已由 build-views.ps1 重新生成） |
| `wpt_launcher.py` | 原生菜单移除（menu=None）；`_expose_native_ui`；快捷方式标记+后台线程；桥接探测去重；wait_ready 退避 |
| `wpt_bridge.py` | `AEDT_INFO` 懒加载；`/detect` 保持字段不变；启动不再扫描 AEDT |

## 3. 构建与自动测试

```powershell
cd E:\Personal\Documents\Trae-CN\default
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\build-views.ps1
python build_payload.py --check
python -m unittest discover -s tests
python wpt_ci.py
```

基线结果：`build-views.ps1` PASS；187 项 unittest OK（含 CHAIN CHECK）；`wpt_ci.py` → `CI PASS`。

重点回归：
```powershell
python -m unittest tests.test_wpt_core_golden tests.test_wpt_shape_field_regression tests.test_wpt_verdict_single_side tests.test_wpt_export tests.test_wpt_projects_ui tests.test_wpt_installer -v
```

## 4. 手工验收清单

1. **启动/主题**：冷启动与热启动各 3 次；黑/白/科技各切 5 次，应无整页缓变、无 3D 重建（三角形数不变），原生标题栏随点击变色。
2. **矩形绝缘**：切矩形线圈 → xparam 显示磁板/绝缘/导热/铝板/外壳均为「长×宽」；手动「圆形」→ 全部变 `Ø`；「跟随线圈」→ 恢复矩形；2D 轴截面宽度同步。
3. **工具条**：窗口无原生文件/帮助菜单；顶行 文件▾/帮助▾/保存▾、撤销、重做、刷新可用；`Ctrl+Z/Ctrl+Y` 生效；三种保存后重开工程一致。
4. **TX/RX 分侧**：默认联动与旧行为一致；勾选「RX 使用独立参数」后改 RX 匝数/形状/磁板，TX 预览不变、RX 变化；xparam 两列；保存重开保留；旧工程（无 `rx`）加载正常。
5. **不回归**：DD/DDQ 仍锁定；热签核仍 `NOT_VERIFIED`；页面无 console error（无桥接时 `/detect` 404 属预期）。

## 5. 已知边界

- 本轮 AEDT 2D/3D 与 Icepak 仍按 TX（或联动）几何计算；分侧求解未做，界面已注明。
- 撤销/重做只覆盖参数，不含仿真结果。
- 原生文件/帮助动作依赖 `pywebview.api`，浏览器直开时降级提示。

---

## 6. UI / 布局专项检查（2026-12-14 晚）

已修正：

1. **顶栏重做**：去掉与品牌区不协调的图标+文字混排，改为「文件 / 帮助 / 保存」文字菜单 + 细线分隔 + `<` `>` `⟳` 线性图标；字号 12px 与 LOGO 副标题同层级，高度 30px 与品牌块居中对齐；下拉面板统一圆角/阴影。
2. **悬浮参数面板响应式**：宽屏 340px（分侧 510px）；≤1360px 收窄到 260/300px 且分侧改单列；≤1280px 220/230px。窄窗口下不再盖住整个 3D 模型。
3. **验收判定表**：固定列宽 + 6px 列间距 + 列分隔线，值列允许换行；「不适用（单侧）」不再与阈值「≥0.45」粘连。
4. **无桥接提示**：侧栏由原始「读取工程列表失败：HTTP 404」改为「未连接工程库（浏览器预览）」。

检查结论：

- 1180×800 无横向溢出，三主题 0 console error。
- RX 被散热器遮挡时，勾选视图栏「透视」即可看到两侧线圈，无需新增视角。
- UI 相关回归 27 项通过（page_contract / projects_ui / installer）。

### 顶栏二次调整（同日）
- 菜单顺序改为 **文件 → 保存 → 帮助**。
- 顶栏高度 54 → 44px、上下留白压缩，整行内容贴合窗口顶部，不再显得上下空。
- 其余样式不变：文字菜单 + 细线分隔 + `<` `>` `⟳` 图标。
