"""Build a separate local 1.4.3 trial directory and verify the portable ZIP."""
import hashlib
import shutil
import zipfile
from pathlib import Path

import package_v14 as pack


def main():
    root = Path(__file__).resolve().parents[1]
    stage = root / "build" / "r144-candidate"
    stage.mkdir(parents=True, exist_ok=False)
    pack.OUT = stage / "WPT Pad V1.4.4"
    pack.ZIP = stage / "WPT-Pad-V1.4.4-win64.zip"
    pack.SIDECAR = pack.ZIP.with_suffix(".zip.sha256")
    pack.BUILD = root / "build" / "r144-stage" / "WPT Pad"
    pack.copy_runtime()
    shutil.copytree(root / "vendor", pack.OUT / "vendor")
    docs = {
        "README.md": """# WPT Pad 2026 R1.4.4 本地试用版

保存工程，退出旧版窗口。完整解压 ZIP，双击 WPT Pad.exe。请保留同目录的 _internal、vendor 和所有配套文件。

1. 左侧设置 TX；若为方形，请选择矩形并勾选“正方形”。
2. 勾选“RX 使用独立参数”，选择 RX 形状、匝数、内外尺寸和叠层。需要手填内窗时取消自动生成。
3. 选择 TX+RX，核对中间“仿真参数”内的两组尺寸，开启 ANSYS 仿真与电磁仿真，选择 3D 并运行。
4. 查看两侧自感、互感、耦合系数、收敛状态和实际对象清单。单侧只返回对应侧自感。
5. 3D 扫描：组合与对比模式扫 TX，RX 单侧扫 RX。每次只扫描选定参数，其他尺寸固定；频率、气隙为全局参数。

需要 AEDT 2025 R2 和 PyAEDT 才能真实求解。热、定标与导出说明见 KNOWN_ISSUES.md。
""",
        "CHANGELOG.md": """# R1.4.4 · 2026-12-22

- Maxwell 3D：圆形、方形、矩形单线圈可分侧配对，按各自内外尺寸、匝数、线径、材料和叠层建模。桥接 API 5。
- RX 支持方形等边联动、自动或手动内窗、独立叠层开关；修正顶部参数、扫描和 RX 单侧报告的数据来源。
- 右侧“04 · 线圈电气”统一二级标题，按 4.1 至 4.5 连续编号。
- 延续 R1.4.2 的 Icepak 分侧模型、定标采集与清屏、折叠面板和原生 A4 DOCX 导出。
""",
        "KNOWN_ISSUES.md": """# 试用边界

- Maxwell 3D 按额定对中建模，偏移与倾角未进入求解；2D 适用于圆形线圈与圆形磁板。DD、DDQ、阵列仍锁定，BP 不开放。
- 方形与矩形绕组采用超椭圆螺旋和等效铜径。输入尺寸为名义外框与内窗；实体包围盒还包括引线，不能当作实测尺寸。已实算方形 TX + 矩形 RX，其他分侧配对未逐一实算。
- Icepak 热签核仍为 NOT_VERIFIED；请核对热源、材料、接触热阻与实测温度。600 W 样机尚未拆解，不能作为已定标模型使用。
- 设备采集需要连接本地设备。WPS 可能沿用上次显示比例，可调至页宽或 100%。离线 DOCX 组件许可见 vendor/docx.LICENSE。
- 旧版本运行时可能激活已有窗口，建议先保存并退出旧版。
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
