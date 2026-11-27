# -*- coding: utf-8 -*-
"""Generate the WPT Pad Designer app icon (wpt.ico + wpt.png).
圆形发射线圈 + 中心闪电，深邃蓝底。
"""
import os
from PIL import Image, ImageDraw, ImageFilter

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "brand")
os.makedirs(OUT, exist_ok=True)

S = 512
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)

# 深邃蓝圆角底(带径向感)
bg = Image.new("RGBA", (S, S), (0, 0, 0, 0))
bd = ImageDraw.Draw(bg)
bd.rounded_rectangle([8, 8, S - 8, S - 8], radius=96, fill=(18, 32, 52, 255))
# 左上亮、右下暗的渐变网格(伪造立体)
ov = Image.new("RGBA", (S, S), (0, 0, 0, 0))
od = ImageDraw.Draw(ov)
od.ellipse([-S * 0.35, -S * 0.5, S * 0.9, S * 0.9], fill=(70, 120, 200, 70))
ov = ov.filter(ImageFilter.GaussianBlur(90))
bg.paste(ov, (0, 0), ov)
img.paste(bg, (0, 0), bg)

cx, cy, R = S / 2, S / 2, S * 0.33

def ring(r, w, color, width):
    return (int(cx - r), int(cy - r), int(cx + r), int(cy + r), int(w)), color, width

# 外圈: 三匝铜线圈(从外到内), 半透明铜色
rings = [
    ((cx - R, cy - R, cx + R, cy + R), 30, (205, 127, 50, 255)),
    ((cx - R * 0.78, cy - R * 0.78, cx + R * 0.78, cy + R * 0.78), 20, (220, 150, 70, 230)),
    ((cx - R * 0.56, cy - R * 0.56, cx + R * 0.56, cy + R * 0.56), 12, (180, 100, 35, 200)),
]
for (box, w, c) in rings:
    d.ellipse(box, outline=c, width=w)

# 磁力线弧(两条)
d.arc([cx - R * 1.02, cy - R * 1.02, cx + R * 1.02, cy + R * 1.02], 200, 250, fill=(80, 160, 255, 120), width=14)
d.arc([cx - R * 1.02, cy - R * 1.02, cx + R * 1.02, cy + R * 1.02], 330, 55, fill=(80, 160, 255, 100), width=12)

# 中心闪电(金黄→白渐变简洁形)
bolt = [(cx - 30, cy - 108), (cx - 92, cy + 6), (cx - 16, cy + 6), (cx - 54, cy + 108), (cx + 88, cy - 14), (cx + 10, cy - 14)]
d.polygon(bolt, fill=(255, 208, 52, 255))
d.line(bolt + [bolt[0]], fill=(255, 236, 130, 255), width=6)

# 保存
img.save(os.path.join(OUT, "wpt_512.png"))
# 生成多尺寸 ICO
sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
img.save(os.path.join(OUT, "wpt.ico"), sizes=sizes)
print("saved", os.listdir(OUT))