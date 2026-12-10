# -*- coding: utf-8 -*-
"""3D stage overlay + simulation button busy-state regression."""
from __future__ import annotations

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
class StageOverlayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="wpt_stage_ui_")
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

    def test_narrow_stage_does_not_overlap_controls(self):
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1280, "height": 800})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(self.base, wait_until="load")
            page.wait_for_timeout(1200)
            result = page.evaluate(
                """async () => {
                  await refreshProjects();
                  const list = await (await fetch(API + '/projects')).json();
                  await loadProject(list.items[0].file);
                  await new Promise(r => setTimeout(r, 250));
                  document.getElementById('simFx').classList.add('on');
                  document.getElementById('simLabel').textContent = 'ANSYS 3D 求解中';
                  await new Promise(r => setTimeout(r, 100));
                  const box = id => {
                    const r = document.getElementById(id).getBoundingClientRect();
                    return {top: Math.round(r.top), bottom: Math.round(r.bottom), left: Math.round(r.left), right: Math.round(r.right)};
                  };
                  const stage = box('stage');
                  const v = box('viewset');
                  const x = box('xparam');
                  const s = box('simFx');
                  const chip = box('simFx');
                  const chipEl = document.querySelector('.simchip').getBoundingClientRect();
                  const progEl = document.querySelector('.simprogWrap').getBoundingClientRect();
                  return {
                    stageW: stage.right - stage.left,
                    viewBottom: v.bottom,
                    xparamBottom: x.bottom,
                    chipTop: Math.round(chipEl.top),
                    chipBottom: Math.round(chipEl.bottom),
                    progTop: Math.round(progEl.top),
                    chipLeft: Math.round(chipEl.left),
                    chipRight: Math.round(chipEl.right),
                    stageLeft: stage.left,
                    stageRight: stage.right,
                    overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
                    errors: [],
                  };
                }"""
            )
            browser.close()

        self.assertEqual([], errors)
        self.assertEqual(0, result["overflow"])
        # Narrow stage must move the sim chip below the top controls.
        self.assertGreaterEqual(result["chipTop"], result["viewBottom"] + 2, result)
        self.assertGreaterEqual(result["chipTop"], result["xparamBottom"] + 2, result)
        self.assertGreaterEqual(result["progTop"], result["chipBottom"] + 2, result)
        self.assertGreaterEqual(result["chipLeft"], result["stageLeft"] - 1, result)
        self.assertLessEqual(result["chipRight"], result["stageRight"] + 1, result)

    def test_run_button_shows_busy_effect(self):
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 1600, "height": 960})
            page.goto(self.base, wait_until="load")
            page.wait_for_timeout(1200)
            result = page.evaluate(
                """() => {
                  const b = document.getElementById('runSelectedBtn');
                  const idle = b.innerHTML;
                  setSimLock(true);
                  const busy = {
                    cls: b.className,
                    html: b.innerHTML,
                    aria: b.getAttribute('aria-busy'),
                    disabled: b.disabled,
                    after: getComputedStyle(b, '::after').content,
                  };
                  setSimLock(false);
                  return {idle, busy, restored: b.innerHTML, restoredCls: b.className};
                }"""
            )
            browser.close()
        self.assertIn("busy", result["busy"]["cls"], result)
        self.assertIn("仿真运行中", result["busy"]["html"], result)
        self.assertEqual("true", result["busy"]["aria"], result)
        self.assertTrue(result["busy"]["disabled"], result)
        self.assertNotEqual("none", result["busy"]["after"], result)
        self.assertEqual(result["idle"], result["restored"], result)
        self.assertNotIn("busy", result["restoredCls"], result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
