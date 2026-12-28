"""Build a separate local 1.4.6 trial directory and verify the portable ZIP."""
import hashlib
import shutil
import zipfile
from pathlib import Path

import package_v14 as pack


def main():
    root = Path(__file__).resolve().parents[1]
    stage = root / "build" / "r146-candidate"
    stage.mkdir(parents=True, exist_ok=False)
    pack.OUT = stage / "WPT Pad V1.4.6"
    pack.ZIP = stage / "WPT-Pad-V1.4.6-win64.zip"
    pack.SIDECAR = pack.ZIP.with_suffix(".zip.sha256")
    pack.BUILD = root / "build" / "r146-stage" / "WPT Pad"
    pack.copy_runtime()
    shutil.copytree(root / "vendor", pack.OUT / "vendor")
    docs = {
        "README.md": """# WPT Pad R1.4.6 · Windows 本地试用版

保存工程并退出旧版，完整解压 ZIP 后双击 WPT Pad.exe。请保留 _internal、vendor 与配套文件。首次启动可在 8.2 点“导出全部”备份定标 JSON。

1. 在 8.2 顶部下拉选择或勾选一条样品，操作栏和底部同点数据预览随之打开。取消选择后两者收起。选中不会写回设计。
2. 选择内置组 1 和组 3，查看两种单侧、成对记录的差异。点“反写设计”再确认，核对频率、几何、绕组、材料、结果视图和对象。
3. 自建样品可复制后编辑。修改数据会使旧验证失效。内置组 3 的 20.5 mm 成对记录，真实 Maxwell 3D 复核为 L 开路 −13.2%、M +5.9%、k +20.0%；保留为超差结果。
4. 真实 AEDT 2025 R2 求解结束后，请核对对象、同点、频率、模型尺寸、引线定义及材料，再考虑“定标验证”。存档求解与解析初筛不能替代新实物验证。
5. 帮助 → 工程说明含样品测量边界。详细结果见 AUDIT_R1.4.6_20261223.md 与 KNOWN_ISSUES.md。
""",
        "CHANGELOG.md": """# R1.4.6 · 2026-12-23

- 8.2 记录管理集中在顶部。统一选中框、卡片勾选和单记录操作，采用四字按钮文案；“写回设计”改为“反写设计”。
- 选择样品才显示参数预览和同点对照，取消勾选即收起；预览明确提示频率、对象、高度、几何不一致，选择动作不写回设计。
- 组 1 的成品束径 1.6 mm 小于 450×0.08 mm 假设换算的铜等效直径 1.697 mm，提示线规待核。
- 组 3 同点实测与真实 Maxwell 3D 返回结果一并展示。超出内部初筛范围时标出实际偏差与 WARN。
- 保留 14.2–14.4、工作流和 02–07 四端关联。审查发现与待完成项见审查计划。
""",
        "KNOWN_ISSUES.md": """# 试用边界

- 本版本真实 Maxwell 3D 测试：组 3，圆形 TX+RX，同规格、85 kHz、20.5 mm，结构输入 84/20 mm、14 匝、成品束径 2.35 mm、方形 PC95 磁板拼装、铝板 121×101×1 mm。求解收敛；结果 TX L=14.51 µH、M=6.87 µH、k=0.4732，对应的同点对照偏差为 −13.2%、+5.9%、+20.0%。不通过 ±10% 内部初筛。
- 该模型用连续圆截面等效铜线和径向引线，以经验式扣除引线电感。求解收敛只证明该数学模型完成求解，不代表与样机吻合。待核真实端子位置、引线长度、线圈间距定义、RX 自感、4 块磁板的建模对象清单、材料电导率和热源。
- 组 1 未记录线规和引线参数。当前设计全局线规为 450×0.08 mm，换算等效铜径约 1.697 mm，大于记录成品束径 1.6 mm；因此 S01 线规证据不足，不签核。样本 LCR 表另有线圈1无磁板实测 31.368 µH（可能不是相同批次/端子定义），待确认与组 1 记录的 31.4565 µH 是否同一实物和口径。
- 组 2 窗口估算最小 26.9 mm、可用径向窗口 25.25 mm。绕后尺寸、受压形态和多层排布尚未拆解核实；暂停以名义直径作通过判断。
- 600 W 用户样机与内置组 4 先分开。垫盒 43 mm 尚未证明等于线圈面气隙；样品编号、方向、开短路换算和外部补偿需留原始记录。
- 本次核查没有重跑真实 Icepak 或接仪器。热签核 NOT_VERIFIED。偏移、倾斜未进 3D。阵列、DD、DDQ 仍锁定。
- 本次解析和 ±10% 只作为内部筛查。AEDT 2025 R2 与 PyAEDT 用于真实 Maxwell 任务。
""",
        "AUDIT_R1.4.6_20261223.md": (root / "AUDIT_R1.4.6_20261223.md").read_text(encoding="utf-8"),
        "AUDIT_PLAN_R1.4.5_20261223.md": (root / "AUDIT_PLAN_R1.4.5_20261223.md").read_text(encoding="utf-8"),
    }
    for name, data in docs.items():
        (pack.OUT / name).write_text(data, encoding="utf-8")
    count = pack.write_sums()
    digest, size, n = pack.make_zip()
    with zipfile.ZipFile(pack.ZIP) as z:
        lines = z.read("WPT Pad/SHA256SUMS.txt").decode().splitlines()
        if z.testzip() is not None or len(lines) != count or n != count + 1:
            raise ValueError("ZIP contents or CRC mismatch")
        for line in lines:
            expected, rel = line.split("  ", 1)
            if hashlib.sha256(z.read("WPT Pad/" + rel)).hexdigest() != expected:
                raise ValueError("SHA256 mismatch: " + rel)
        z.extractall(stage / "smoke")
    print("CRC and SHA256 OK", count, n, size, digest)


if __name__ == "__main__":
    main()
