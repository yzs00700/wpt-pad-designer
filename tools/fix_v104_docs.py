# -*- coding: utf-8 -*-
"""Patch the V1.0.3/V1.0.4 release lines in the planning docs."""
from pathlib import Path

ROOT = Path(r"E:\Personal\Documents\Trae-CN\default")

plan = ROOT / "WPT_Pad_V1.0_发布计划_20261207.md"
lines = plan.read_text(encoding="utf-8").splitlines()
out = []
replaced = False
for line in lines:
    if (not replaced) and "V1.0.3" in line and "SHA256" in line:
        out.append("- [x] **V1.0.3 左侧参数整理（2026-12-10）**：JSON 导出按钮、流程图标、左侧分类顺序、标签去重、72 px 紧凑框；桌面已更新为 `dist\\WPT Pad\\`，快捷方式 `WPT Pad 2026 R1.0.3`；`dist\\WPT-Pad-V1.0.3-win64.zip`，SHA256 `161f978d…19e154`；179 项测试通过")
        out.append("- [x] **V1.0.4 导出/窄窗口修复（2026-12-10）**：PDF 应用内预览、Word 允许下载、启动页两行/行距 1.3、3D 窄窗口、仿真按钮特效、单侧 k/M 不适用；桌面快捷方式 `WPT Pad 2026 R1.0.4`；`dist\\WPT-Pad-V1.0.4-win64.zip`，SHA256 `4be9ffbd…ad749a`；182 项测试通过")
        replaced = True
    else:
        out.append(line)
plan.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")

task = ROOT / "WPT_Pad_未完成任务与计划_20261210.md"
lines = task.read_text(encoding="utf-8").splitlines()
out = []
replaced = False
for line in lines:
    if (not replaced) and line.startswith("| A9 |"):
        out.append("| A9 | V1.0.3 左侧参数整理 | **DONE（2026-12-10）**：JSON 按钮、流程图标、分类顺序、标签去重、72 px 紧凑框；桌面 `dist\\WPT Pad` 已更新，快捷方式 `WPT Pad 2026 R1.0.3`；zip SHA256 `161f978d…19e154` | AI | 已完成 |")
        out.append("| A10 | V1.0.4 导出/窄窗口修复 | **DONE（2026-12-10）**：PDF 应用内预览、Word 允许下载、启动页两行/行距 1.3、3D 窄窗口、仿真按钮特效、单侧 k/M 不适用；桌面快捷方式 `WPT Pad 2026 R1.0.4`；zip SHA256 `4be9ffbd…ad749a` | AI | 已完成 |")
        replaced = True
    else:
        out.append(line)
task.write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
print("patched", plan.name, task.name)
