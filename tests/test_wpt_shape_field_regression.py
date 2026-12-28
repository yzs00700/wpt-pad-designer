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
            for side in ('both', 'tx', 'rx', 'compare'):
                page.evaluate("v=>document.querySelector('#sideSel [data-v='+v+']').click()", side)
                info = page.evaluate("""() => {
                  const svg=$('xsec'), view=svg.closest('.xview');
                  const group=svg.querySelector('.sectionFlux');
                  const hidden=getComputedStyle(group).display==='none';
                  view.classList.add('simulating');
                  const {width,height}=svg.viewBox.baseVal;
                  const lines=[...group.querySelectorAll('path.fieldline')];
                  const arcs=lines.map(p=>{
                    const len=p.getTotalLength(), a=p.getPointAtLength(0), b=p.getPointAtLength(len/2);
                    const box=p.getBBox();
                    return {inner:Math.abs(a.x-width/2),outer:Math.abs(b.x-width/2),
                      closed:p.getAttribute('d').endsWith('Z'),solid:getComputedStyle(p).strokeDasharray==='none',
                      separate:(box.x+box.width<width/2||box.x>width/2),
                      inBounds:box.x>=0&&box.y>=0&&box.y+box.height<=height&&box.x+box.width<=width,
                      direction:p.getPointAtLength(1).y<a.y&&p.getPointAtLength(len/2+1).y>b.y};
                  });
                  const markers=[...group.querySelectorAll('animateMotion')];
                  svg.pauseAnimations();svg.setCurrentTime(0);
                  const x=group.querySelector('.fluxArrow').getCTM();svg.setCurrentTime(.4);
                  const y=group.querySelector('.fluxArrow').getCTM();
                  const result={arcs,hidden,visible:getComputedStyle(group).display!=='none',
                    moves:Math.hypot(x.e-y.e,x.f-y.f)>1,markers:markers.length,
                    tangent:markers.every(m=>m.getAttribute('rotate')==='auto'),
                    groups:WPTView.debugField(state.last).groups,
                    phi:WPTView.debugFieldPhiOffset(1)-WPTView.debugFieldPhiOffset(0),
                    ratio:WPTView.debugFieldShortRatio()};
                  view.classList.remove('simulating');return result;
                }""")
                self.assertTrue(all(info[k] for k in ('hidden','visible','moves','tangent')), info)
                arcs = info['arcs']
                self.assertGreaterEqual(len(arcs), 6)
                self.assertEqual(info['markers'], 2*len(arcs))
                for arc in arcs:
                    self.assertTrue(all(arc[k] for k in ('closed','solid','separate','inBounds','direction')), arc)
                left, right = arcs[:len(arcs)//2], arcs[len(arcs)//2:]
                for x,y in zip(left,right):
                    self.assertAlmostEqual(x['inner'],y['inner'],delta=.1)
                steps = [a['inner']-b['inner'] for a,b in zip(left,left[1:])]
                self.assertGreater(min(steps),0)
                self.assertLess(max(steps)-min(steps),.1)
                outer = [b['outer']-a['outer'] for a,b in zip(left,left[1:])]
                self.assertTrue(all(b>a>0 for a,b in zip(outer,outer[1:])))
                paired = side in ('both','compare')
                self.assertEqual(len(info['groups']), 2 if paired else 1)
                self.assertLess(info['groups'][0]['yc'] * (-1 if side=='rx' else 1),0)
                if paired:
                    self.assertGreater(info['groups'][1]['yc'],0)
                    self.assertAlmostEqual(info['phi'],math.pi/8,places=9)
                self.assertEqual(info['ratio'],.7)
            browser.close()
        self.assertEqual([], errors)


if __name__ == "__main__":
    unittest.main(verbosity=2)
