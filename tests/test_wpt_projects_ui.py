# -*- coding: utf-8 -*-
"""Browser-level checks for the disk project library page.

Playwright is optional: when it is not installed the module is skipped so the
normal CI run stays dependency-free.
"""
from __future__ import annotations

import json
import shutil
import tempfile
import time
import unittest
import zipfile
import xml.etree.ElementTree as ET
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

    def test_project_and_engineering_file_grouping(self):
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("dialog", lambda d: d.accept())
            try:
                page.goto(self.base, wait_until="domcontentloaded")
                page.wait_for_timeout(1500)
                page.click("#secReport .sech")
                page.wait_for_timeout(300)
                self.assertEqual(page.locator("#secReport .note").count(), 0)
                page.wait_for_function(
                    "() => document.querySelectorAll('#secReport .subno').length === 3")
                labels = page.eval_on_selector_all(
                    "#secReport .subhd",
                    "els => els.map(e => e.textContent.replace(/\\s+/g, ''))")
                self.assertEqual(labels, ["1.1项目", "1.2文件导出", "1.3工程文件"])

                before = page.eval_on_selector_all(
                    "#projList option", "els => els.filter(e => e.textContent).length")
                page.fill("#projName", "项目甲")
                page.fill("#engName", "方案一")
                page.click("#saveBtn")
                page.wait_for_function(
                    "() => [...document.querySelectorAll('#projList option')]"
                    ".some(o => o.textContent === '方案一')")
                page.fill("#engName", "方案二")
                page.click("#newEngBtn")
                page.wait_for_function(
                    "n => [...document.querySelectorAll('#projList option')]"
                    ".filter(o => o.textContent).length === n", arg=before + 2)
                groups = page.eval_on_selector_all(
                    "#projList optgroup", "els => els.map(e => e.label)")
                self.assertIn("项目甲", groups)
                status = page.inner_text("#projStatus")
                self.assertIn("已保存工程文件", status)

                page.click("#delProjectBtn")
                page.wait_for_function(
                    "() => document.querySelector('#projName').value === ''")
                page.wait_for_function(
                    "n => [...document.querySelectorAll('#projList option')]"
                    ".filter(o => o.textContent).length === n", arg=before)
                self.assertFalse(page.eval_on_selector_all(
                    "#projList option",
                    "els => els.some(o => o.textContent === '方案一' || o.textContent === '方案二')"))
                self.assertNotIn("项目甲", page.eval_on_selector_all(
                    "#projList optgroup", "els => els.map(e => e.label)"))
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
                target = Path(self.tmp) / "report.docx"
                with page.expect_download(timeout=60000) as info:
                    page.click("#wordBtn")
                download = info.value
                self.assertTrue(download.suggested_filename.endswith(".docx"))
                download.save_as(str(target))
                with zipfile.ZipFile(target) as z:
                    root = ET.fromstring(z.read("word/document.xml"))
                    text = "".join(root.itertext())
                    self.assertIn("WPT Pad", text)
                    self.assertIn("详细工程附录", text)
                    self.assertIn("当前电压、工作电流", text)
                    self.assertNotIn("undefined", text)
                    self.assertNotIn("${d.", text)
                    self.assertGreaterEqual(len(root.findall(".//{*}drawing")), 4)
                    for extent in root.findall(".//{*}extent"):
                        self.assertLessEqual(int(extent.get("cx")), 10092 * 635)
                    tables = root.findall(".//{*}tbl")
                    self.assertTrue(tables)
                    for table in tables:
                        grid = table.findall("./{*}tblGrid/{*}gridCol")
                        self.assertEqual(10092, sum(int(c.get("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}w")) for c in grid))
                        self.assertIsNone(table.find(".//{*}noWrap"))
            finally:
                browser.close()

    def test_thermal_signoff_export_import(self):
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            try:
                page.goto(self.base, wait_until="domcontentloaded")
                page.wait_for_timeout(1200)
                target = Path(self.tmp) / "signoff.json"
                with page.expect_download(timeout=30000) as info:
                    page.evaluate("document.querySelector('#thermalSignoffExport').click()")
                info.value.save_as(str(target))
                exported = json.loads(target.read_text(encoding="utf-8"))
                self.assertEqual(exported["schema"], "wpt-thermal-signoff-v1")
                self.assertEqual(exported["baseHtc"], 10)

                payload = {
                    "baseHtc": 22.5,
                    "htcCalibrated": True,
                    "contactR": 0.0004,
                    "contactRSource": "measured",
                    "meshIndependent": True,
                    "kCurveProvided": True,
                    "note": "unit test",
                    "points": [{"part": "coil", "measured_C": 91.2}],
                }
                page.set_input_files("#thermalSignoffFile", files=[{
                    "name": "signoff.json",
                    "mimeType": "application/json",
                    "buffer": json.dumps(payload).encode("utf-8"),
                }])
                page.wait_for_function("() => document.querySelector('#htcBase').value === '22.5'")
                self.assertTrue(page.is_checked("#htcCalibrated"))
                self.assertTrue(page.is_checked("#meshIndependent"))
                self.assertTrue(page.is_checked("#kCurveProvided"))
                self.assertEqual(page.input_value("#contactRVal"), "0.0004")
                status = page.inner_text("#thermalCalStat")
                self.assertIn("NOT_VERIFIED", status)  # no Icepak result yet
            finally:
                browser.close()


    def test_missing_aedt_model_shows_placeholder(self):
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("dialog", lambda d: d.accept())
            try:
                page.goto(self.base, wait_until="domcontentloaded")
                page.wait_for_timeout(1200)
                page.click("#secReport .sech")
                page.wait_for_timeout(300)
                page.set_input_files("#projFileInput", str(HERE / "seed_projects" / "edge_1.json"))
                page.wait_for_function(
                    "() => document.querySelectorAll('#runList .runItem').length === 2")
                page.wait_for_function(
                    "() => { const e=document.querySelector('#aedtModelMissing');"
                    " return e && getComputedStyle(e).display !== 'none'"
                    " && e.textContent.includes('未随工程迁移'); }", timeout=20000)
                self.assertEqual(errors, [])
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
