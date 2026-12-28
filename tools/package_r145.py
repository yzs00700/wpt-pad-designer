"""Build a separate local 1.4.5 trial directory and verify the portable ZIP."""
import hashlib
import shutil
import zipfile
from pathlib import Path

import package_v14 as pack


def main():
    root = Path(__file__).resolve().parents[1]
    stage = root / "build" / "r145-candidate"
    stage.mkdir(parents=True, exist_ok=False)
    pack.OUT = stage / "WPT Pad V1.4.5"
    pack.ZIP = stage / "WPT-Pad-V1.4.5-win64.zip"
    pack.SIDECAR = pack.ZIP.with_suffix(".zip.sha256")
    pack.BUILD = root / "build" / "r145-stage" / "WPT Pad"
    pack.copy_runtime()
    shutil.copytree(root / "vendor", pack.OUT / "vendor")
    docs = {
        "README.md": """# WPT Pad R1.4.5 · Windows 本地试用版

保存工程并退出旧版。完整解压 ZIP，双击 WPT Pad.exe。请保留同目录下的 _internal、vendor 及配套文件。建议在 8.2 先导出定标库 JSON 作为备份。

1. 在 8.2 勾选内置组 1，写回设计。检查 02 结果总览为单侧 TX，M、k 显示不适用。
2. 再勾选组 3 写回，核对 TX + RX 成对、85 kHz、气隙 20.5 mm。8.2 的开路 L 为 16.7107 µH，单侧 L 为 15.4505 µH，两项定义不同。
3. 内置组可先复制再编辑。14.3 保存后，在 8.2 重新勾选记录，写回设计，核对几何和工况。14.4 支持固定高度或多高度开短路采集，检查仪表设置后再测量。
4. 真实求解需要 AEDT 2025 R2 与 PyAEDT。取得同工况且明确收敛的结果后，在 8.2 查看实测与模型对比。核对材料、尺寸和接线后点“定标验证”，只确认当前测点。锁定用于防误改，基准用于对照。
5. 内置样品测量说明见帮助 → 工程说明。限制见 KNOWN_ISSUES.md。
""",
        "CHANGELOG.md": """# R1.4.5 · 2026-12-23

- 统一 14 定标工具、8.2 定标库、设计工作流与右侧 02–07 的主要对象、频率、测点与结果来源。单侧、成对和独立 RX 按适用范围显示。
- 8.2 勾选一条后展开操作。基准与编辑分开，编辑使原验证失效。单点确认需核对记录版本、同工况、收敛和偏差。
- 区分单侧与开路电感、实测 Rs 与解析铜损电阻、推算 Q 与实测 Q。保存测量频率、电平与叠层信息。
- 结果总览标明来源；仿真缺项留空，已识别的工况不一致提示重新计算。内置样品说明移入工程说明。
""",
        "KNOWN_ISSUES.md": """# 试用边界

- 解析与 ±10% 对照用于初筛，单点核对不能代表整条曲线或采购验收。旧档测量频率或求解证据不全时请补测或重新仿真。
- 组 2 待核绕后宽度和磁板尺寸，组 3 线规需确认，未拆解样品不能按假设结构签核。测试垫盒高度与绕组面间气隙须分开核实。写回后逐项检查自动估计的线规、层数、材料和尺寸。
- 本次回归使用存档求解数据和模拟设备，未重新实算 Maxwell、Icepak 或接入真实仪器。热签核 NOT_VERIFIED。
- 2D 限适用的轴对称几何。3D 按额定对中建模，偏移、倾角未进入求解。DD、DDQ、阵列仍锁定。定标工具独立 RX 写回仅支持完整圆形数据。
- 启动时若出现旧窗口，请保存并退出旧版本后重试。WPS 可能沿用上次打开比例，离线文档组件许可见 vendor/docx.LICENSE。
""",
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
