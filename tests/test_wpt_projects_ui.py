# -*- coding: utf-8 -*-
"""Browser-level checks for the disk project library page.

Playwright is optional: when it is not installed the module is skipped so the
normal CI run stays dependency-free.
"""
from __future__ import annotations

import shutil
import tempfile
import time
import unittest
from pathlib import Path

import sys

HERE = Path(__file__).resolve().parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import wpt_launcher  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except Exception:  # pragma: no cover - optional dependency
    sync_playwright = None


@unittest.skipUnless(sync_playwright is not None, "playwright is not installed")
class ProjectLibraryPageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="wpt_projects_ui_")
        self.srv, self.thread = wpt_launcher.start_static_bridge(0, Path(self.tmp))
        self.base = "http://127.0.0.1:%d" % self.srv.server_address[1]

    def tearDown(self):
        try:
            self.srv.shutdown()
            self.srv.server_close()
        finally:
            self.thread.join(timeout=5)
            shutil.rmtree(self.tmp, ignore_errors=True)

    def test_project_library_page_flow(self):
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("console", lambda m: errors.append(m.text)
                    if m.type == "error" and "Failed to load resource" not in m.text else None)
            page.on("dialog", lambda d: d.accept())
            try:
                page.goto(self.base, wait_until="domcontentloaded")
                page.wait_for_timeout(1500)

                state = page.evaluate("""() => {
                  const s=[...document.querySelectorAll('.sec')], r=[...document.querySelectorAll('.rsec')];
                  const c=e=>e.classList.contains('collapsed');
                  return {sec:s.length, secOpen:s.filter(e=>!c(e)).length,
                          rsec:r.length, rsecOpen:r.filter(e=>!c(e)).length,
                          v5:localStorage.getItem('wpt.collapsed.v5')};
                }""")
                self.assertGreater(state["sec"], 0)
                self.assertEqual(state["secOpen"], 0)
                self.assertEqual(state["rsecOpen"], 0)
                self.assertIsNone(state["v5"])

                page.click("#secReport .sech")
                page.wait_for_timeout(300)
                for sel in ("#projDir", "#projStatus", "#projOpenFile", "#projFileInput",
                            "#projDirApply", "#projDirDefault", "#projOpenFolder"):
                    self.assertEqual(page.locator(sel).count(), 1, sel)

                # save twice without results -> no run entries
                page.fill("#projName", "UI测试工程")
                page.click("#saveBtn")
                page.wait_for_function(
                    "() => [...document.querySelectorAll('#projList option')]"
                    ".some(o => o.textContent === 'UI测试工程')")
                page.click("#saveBtn")
                page.wait_for_timeout(500)
                self.assertEqual(page.locator("#runList .runItem").count(), 0)

                # persists across reload
                page.reload(wait_until="domcontentloaded")
                page.wait_for_timeout(1200)
                page.click("#secReport .sech")
                page.wait_for_timeout(300)
                page.wait_for_function(
                    "() => [...document.querySelectorAll('#projList option')]"
                    ".some(o => o.textContent === 'UI测试工程')")

                # import the bundled old project with results + 2 runs
                page.set_input_files("#projFileInput", str(HERE / "seed_projects" / "edge_1.json"))
                page.wait_for_function(
                    "() => document.querySelectorAll('#runList .runItem').length === 2")
                self.assertEqual(page.locator("#runList [data-rundel][disabled]").count(), 1)

                # save twice -> still 2 runs (dedupe)
                page.click("#saveBtn")
                page.wait_for_timeout(700)
                page.click("#saveBtn")
                page.wait_for_timeout(700)
                self.assertEqual(page.locator("#runList .runItem").count(), 2)

                # deleting the active project clears name, runs and results
                page.click("#delBtn")
                page.wait_for_function("() => document.querySelector('#projName').value === ''")
                self.assertEqual(page.locator("#runList .runItem").count(), 0)

                self.assertEqual(errors, [])
            finally:
                browser.close()

    def test_word_report_download(self):
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            try:
                page.goto(self.base, wait_until="domcontentloaded")
                page.wait_for_timeout(1200)
                page.evaluate("update()")
                page.click("#secReport .sech")
                page.wait_for_timeout(300)
                target = Path(self.tmp) / "report.doc"
                with page.expect_download(timeout=60000) as info:
                    page.click("#wordBtn")
                download = info.value
                self.assertTrue(download.suggested_filename.endswith(".doc"))
                download.save_as(str(target))
                text = target.read_text(encoding="utf-8", errors="replace")
                self.assertIn("WPT Pad", text)
                self.assertIn("参数报告", text)
                self.assertIn("urn:schemas-microsoft-com:office:word", text)
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
