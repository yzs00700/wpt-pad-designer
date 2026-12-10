# -*- coding: utf-8 -*-
"""Reorder left-panel sections: coil design before mechanical packaging."""
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "wpt-pad-designer.html"
t = p.read_text(encoding="utf-8")

mech_start = t.index('<section class="sec">\n      <div class="sech">机械封装')
coil_start = t.index('<section class="sec" id="secGeom">')
ins_start = t.index('<section class="sec">\n      <div class="sech">绝缘材料')
assert mech_start < coil_start < ins_start, (mech_start, coil_start, ins_start)

mech = t[mech_start:coil_start]
coil = t[coil_start:ins_start]
t = t[:mech_start] + coil + mech + t[ins_start:]

t = t.replace('<div class="sech">工况公差</div>', '<div class="sech">工况 / 公差</div>', 1)
t = t.replace('<div class="sech">机械封装<label', '<div class="sech">结构封装<label', 1)
t = t.replace('<div class="sech">磁芯屏蔽<label', '<div class="sech">磁板屏蔽<label', 1)
t = t.replace('<div class="sech">冷却环境<label', '<div class="sech">散热 / 冷却<label', 1)
p.write_text(t, encoding="utf-8", newline="\n")
print("reordered: coil -> mech; renamed headers")
