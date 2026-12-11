# -*- coding: utf-8 -*-
"""形状/标注/磁场布局回归：矩形包络、九种标注组合、配对与单侧磁力线。

覆盖 2026-12-11 修复轮：
- 矩形线圈驱动磁板/绝缘/TIM/铝板/外壳的长边，不再强制正方形；
- 3D 标注 rect→矩形、sq/等长矩形→方形、circ→圆形，并保留对比后缀；
- 配对磁力线只有一组、圆心在气隙中点；单侧只围绕本侧；
- 左右两组椭圆不越过 x=0 相交。
"""
from __future__ import annotations

import json
import math
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import wpt_launcher  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except Exception:  # pragma: no cover
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "playwright not installed")
class ShapeFieldRegressionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="wpt_shape_field_")
        cls.srv, cls.thread = wpt_launcher.start_static_bridge(0, Path(cls.tmp))
        cls.base = "http://127.0.0.1:%d" % cls.srv.server_address[1]

    @classmethod
    def tearDownClass(cls):
        try:
            cls.srv.shutdown()
            cls.srv.server_close()
        finally:
            cls.thread.join(timeout=5)
            shutil.rmtree(cls.tmp, ignore_errors=True)

    def _open_rect(self, page, long_side=300, short_side=180):
        page.goto(self.base, wait_until="load")
        page.wait_for_timeout(1000)
        page.evaluate(
            """async () => {
              const list = await (await fetch(API + '/projects')).json();
              const item = list.items.find(i => i.name.indexOf('AGV-3kW') >= 0) || list.items[0];
              await loadProject(item.file);
              await new Promise(r => setTimeout(r, 350));
              document.querySelector('#shape button[data-v="rect"]').click();
            }"""
        )
        page.wait_for_timeout(200)
        page.evaluate(
            """({l, w}) => {
              const sq = document.getElementById('rectSquare');
              if (sq && sq.checked) { sq.checked = false; sq.dispatchEvent(new Event('change', {bubbles:true})); }
              const set = (id, v) => { const e = document.getElementById(id); e.value = v;
                e.dispatchEvent(new Event('input', {bubbles:true}));
                e.dispatchEvent(new Event('change', {bubbles:true})); };
              set('rectLout', l); set('rectWout', w);
              set('rectLin', Math.max(20, l * 0.6)); set('rectWin', Math.max(20, w * 0.5));
              document.querySelector('#sideSel button[data-v="both"]').click();
            }""",
            {"l": long_side, "w": short_side},
        )
        page.wait_for_timeout(500)

    def test_rectangular_envelope_and_all_labels(self):
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            self._open_rect(page, 300, 180)
            result = page.evaluate(
                """() => {
                  const d = state.last;
                  const mk = (shape, l, w, side) => WPTView.debugCompactLabel({shape, geomLout:l, geomWout:w, side});
                  return {
                    shape: d.shape, ferShape: d.ferShape,
                    coil: [d.geomLout, d.geomWout],
                    Dfer: d.Dfer, DferL: d.DferL,
                    Dalu: d.Dalu, DaluL: d.DaluL,
                    timD: d.timD, timL: d.timL,
                    Dhous: d.Dhous, DhousL: d.DhousL,
                    nTileX: d.nTileX, nTileZ: d.nTileZ, nTile: d.nTile,
                    labels: [
                      mk('rect', 300, 180, 'tx'), mk('rect', 300, 180, 'rx'),
                      mk('rect', 300, 180, 'both'), mk('rect', 300, 180, 'compare'),
                      mk('rect', 200, 200, 'tx'), mk('rect', 200, 200, 'rx'),
                      mk('rect', 200, 200, 'both'), mk('rect', 200, 200, 'compare'),
                      mk('circ', 0, 0, 'tx'), mk('circ', 0, 0, 'rx'),
                      mk('circ', 0, 0, 'both'), mk('circ', 0, 0, 'compare')
                    ]
                  };
                }"""
            )
            browser.close()

        self.assertEqual([], errors)
        self.assertEqual(result["shape"], "rect")
        self.assertEqual(result["ferShape"], "square")
        self.assertEqual(result["coil"], [300, 180])
        # 矩形线圈：每一层长边 > 短边，且跟随线圈长宽
        for name in ("Dfer", "Dalu", "Dhous"):
            self.assertGreater(result[name + "L"], result[name], result)
        self.assertGreater(result["timL"], result["timD"], result)
        self.assertEqual(result["nTile"], result["nTileX"] * result["nTileZ"], result)
        self.assertEqual(
            result["labels"],
            [
                "TX矩形", "RX矩形", "TX+RX矩形", "TX+RX矩形对比",
                "TX方形", "RX方形", "TX+RX方形", "TX+RX方形对比",
                "TX圆形", "RX圆形", "TX+RX圆形", "TX+RX圆形对比",
            ],
            result["labels"],
        )

    def test_pair_and_single_field_geometry(self):
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            self._open_rect(page, 300, 180)
            pair = page.evaluate(
                """() => {
                  document.querySelectorAll('.xview').forEach(v => v.classList.add('simulating'));
                  const d = state.last;
                  const ell = [...document.querySelectorAll('#xsec ellipse.fieldline')].map(e => ({
                    cx: +e.getAttribute('cx'), rx: +e.getAttribute('rx'),
                    cy: +e.getAttribute('cy'), ry: +e.getAttribute('ry')
                  }));
                  const svg = document.getElementById('xsec');
                  const vb = svg.viewBox.baseVal;
                  const cx0 = vb.width / 2;
                  const left = ell.filter(e => e.cx < cx0);
                  const right = ell.filter(e => e.cx > cx0);
                  const disp = getComputedStyle(document.querySelector('#xsec ellipse.fieldline')).display;
                  const inside = ell.every(e => e.cx - e.rx >= vb.x - 0.5 && e.cx + e.rx <= vb.x + vb.width + 0.5 &&
                    e.cy - e.ry >= vb.y - 0.5 && e.cy + e.ry <= vb.y + vb.height + 0.5);
                  const colorOf = (sel, prop) => {
                    const e = document.querySelector(sel);
                    return e ? getComputedStyle(e)[prop] : null;
                  };
                  const colors = [
                    colorOf('#xsec ellipse.fieldline', 'stroke'),
                    colorOf('#xsec path.cfline', 'stroke'),
                    colorOf('#xsec path.cfarrow', 'fill'),
                    colorOf('#xsec circle.cfdot', 'fill')
                  ];
                  const opacityOf = (sel) => {
                    const e = document.querySelector(sel);
                    return e ? parseFloat(getComputedStyle(e).opacity) : null;
                  };
                  const opEll = opacityOf('#xsec ellipse.fieldline');
                  const opLine = opacityOf('#xsec path.cfline');
                  const opArrow = opacityOf('#xsec path.cfarrow');
                  const opDot = opacityOf('#xsec circle.cfdot');
                  return {
                    field: WPTView.debugField(d),
                    ellCount: ell.length, leftCount: left.length, rightCount: right.length,
                    leftMaxEdge: Math.max(...left.map(e => e.cx + e.rx)),
                    rightMinEdge: Math.min(...right.map(e => e.cx - e.rx)),
                    center: cx0, display: disp, inside: inside,
                    colors: colors, sameColor: colors.every(c => c && c === colors[0]),
                    opEll: opEll, opLine: opLine, opArrow: opArrow, opDot: opDot,
                    sameOpacity: [opEll, opLine, opArrow, opDot].every(
                      v => v != null && Math.abs(v - opEll) < 0.02),
                    phi0: WPTView.debugFieldPhiOffset(0),
                    phi1: WPTView.debugFieldPhiOffset(1),
                    shortRatio: WPTView.debugFieldShortRatio(),
                    cySpread: Math.max(...ell.map(e => e.cy)) - Math.min(...ell.map(e => e.cy)),
                    ryMin: Math.min(...ell.map(e => e.ry)),
                    cfline: document.querySelectorAll('#xsec path.cfline').length,
                    cfarrow: document.querySelectorAll('#xsec path.cfarrow').length,
                    cfdot: document.querySelectorAll('#xsec circle.cfdot').length,
                    gap: d.gap, stack: d.stack
                  };
                }"""
            )
            page.evaluate("document.querySelector('#sideSel button[data-v=\"tx\"]').click()")
            page.wait_for_timeout(400)
            tx = page.evaluate("""() => ({
              field: WPTView.debugField(state.last), side: state.last.side,
              cfline: document.querySelectorAll('#xsec path.cfline').length,
              cfarrow: document.querySelectorAll('#xsec path.cfarrow').length,
              cfdot: document.querySelectorAll('#xsec circle.cfdot').length
            })""")
            page.evaluate("document.querySelector('#sideSel button[data-v=\"compare\"]').click()")
            page.wait_for_timeout(400)
            cmp_ = page.evaluate("""() => ({
              field: WPTView.debugField(state.last), side: state.last.side,
              cfline: document.querySelectorAll('#xsec path.cfline').length
            })""")
            browser.close()

        self.assertEqual([], errors)
        # 3D 保持 V1.0.6 原效果：配对时 TX/RX 各一组，分别在本侧
        self.assertEqual(len(pair["field"]["groups"]), 2, pair["field"])
        self.assertLess(pair["field"]["groups"][0]["yc"], 0, pair["field"])
        self.assertGreater(pair["field"]["groups"][1]["yc"], 0, pair["field"])
        # 轴截面左右各 5 个，两组不越过中心线相交
        self.assertEqual(pair["ellCount"], 10, pair)
        self.assertEqual(pair["leftCount"], 5, pair)
        self.assertEqual(pair["rightCount"], 5, pair)
        self.assertLess(pair["leftMaxEdge"], pair["center"] - 2, pair)
        self.assertGreater(pair["rightMinEdge"], pair["center"] + 2, pair)
        self.assertEqual(pair["cySpread"], 0, pair)
        self.assertGreaterEqual(pair["ryMin"], (pair["gap"] / 2 + pair["stack"]) * 0.5, pair)
        self.assertNotEqual(pair["display"], "none", pair)
        self.assertTrue(pair["inside"], pair)
        # 椭圆环、中心线、箭头、亮点必须是同一个颜色（CSS 不能强制分色）
        self.assertTrue(pair["sameColor"], pair)
        # 中心线与最内层椭圆还必须是同一透明度，不能一个发白一个发青
        self.assertTrue(pair["sameOpacity"], pair)
        # 3D TX+RX：RX 组相对 TX 组错开 22.5°（π/8），单侧不偏移
        self.assertAlmostEqual(pair["phi1"] - pair["phi0"], math.pi / 8, places=9, msg=pair)
        # 3D 线圈短轴 = 0.7 × 原短轴（内侧与高度不变）
        self.assertAlmostEqual(pair["shortRatio"], 0.7, places=6, msg=pair)
        # 配对：中心 6 根线、6 个箭头、每线 5 个亮点；单侧必须隐藏
        self.assertEqual(pair["cfline"], 6, pair)
        self.assertEqual(pair["cfarrow"], 6, pair)
        self.assertEqual(pair["cfdot"], 30, pair)
        # 单侧：围绕 TX 自己，且与双侧一样画中心 6 线
        self.assertEqual(tx["side"], "tx")
        self.assertEqual(len(tx["field"]["groups"]), 1, tx)
        self.assertLess(tx["field"]["groups"][0]["yc"], 0, tx)
        self.assertEqual(tx["cfline"], 6, tx)
        self.assertEqual(tx["cfarrow"], 6, tx)
        self.assertEqual(tx["cfdot"], 30, tx)
        # 对比：TX/RX 各一组，分别在本侧；中心线仍显示
        self.assertEqual(cmp_["side"], "compare")
        self.assertEqual(len(cmp_["field"]["groups"]), 2, cmp_)
        self.assertEqual(cmp_["cfline"], 6, cmp_)
        self.assertLess(cmp_["field"]["groups"][0]["yc"], 0, cmp_)
        self.assertGreater(cmp_["field"]["groups"][1]["yc"], 0, cmp_)


if __name__ == "__main__":
    unittest.main(verbosity=2)
