# -*- coding: utf-8 -*-
"""Export regression: PDF preview modal + Word download + single-side k/M."""
from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
import zipfile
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
class ExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="wpt_export_ui_")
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

    def test_pdf_uses_in_app_preview_and_word_downloads(self):
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1600, "height": 960}, accept_downloads=True)
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(self.base, wait_until="load")
            page.wait_for_timeout(1200)
            page.evaluate(
                """async () => {
                  await refreshProjects();
                  const list = await (await fetch(API + '/projects')).json();
                  const item = list.items.find(i => i.file.indexOf('100W-A') >= 0 && i.file.indexOf('TX') < 0) || list.items[0];
                  await loadProject(item.file);
                  await new Promise(r => setTimeout(r, 250));
                  const sec = document.getElementById('pdfBtn').closest('section.sec');
                  sec.classList.remove('collapsed');
                  const h = sec.querySelector('.sech'); if (h) h.setAttribute('aria-expanded', 'true');
                }"""
            )
            page.wait_for_timeout(250)
            single = page.evaluate(
                """() => ({
                  k: document.getElementById('rk').textContent,
                  m: document.getElementById('rM').textContent,
                  mNote: document.getElementById('rM2').textContent,
                })"""
            )
            self.assertEqual("—", single["k"], single)
            self.assertTrue(single["m"].startswith("—"), single)
            self.assertIn("单侧模型不适用", single["mNote"], single)

            page.click("#pdfBtn")
            page.wait_for_timeout(400)
            pdf = page.evaluate(
                r"""() => {
                  const wrap = document.getElementById('reportWrap');
                  const frame = document.getElementById('rpFrame');
                  return {
                    display: getComputedStyle(wrap).display,
                    srcdocLength: (frame.srcdoc || '').length,
                    hasTitle: (frame.srcdoc || '').indexOf('WPT Pad') >= 0,
                    hasA4: /@page\s*\{\s*size\s*:\s*A4/i.test(frame.srcdoc || ''),
                    url: location.href,
                  };
                }"""
            )
            self.assertEqual("flex", pdf["display"], pdf)
            self.assertGreater(pdf["srcdocLength"], 1000, pdf)
            self.assertTrue(pdf["hasTitle"], pdf)
            self.assertTrue(pdf["hasA4"], pdf)
            self.assertTrue(pdf["url"].startswith("http://127.0.0.1:"), pdf)
            page.evaluate("() => document.getElementById('rpClose').click()")
            page.wait_for_timeout(150)

            with page.expect_download(timeout=60000) as download_info:
                page.click("#wordBtn")
            download = download_info.value
            self.assertTrue(download.suggested_filename.endswith(".docx"), download.suggested_filename)
            self.assertIsNone(download.failure(), download.failure())
            path = download.path()
            self.assertIsNotNone(path)
            with zipfile.ZipFile(path) as z:
                doc = z.read("word/document.xml").decode("utf-8")
                settings = z.read("word/settings.xml").decode("utf-8")
                self.assertIn("WPT Pad", doc)
                self.assertIn("单线圈参数", doc)
                self.assertIn('w:pgSz w:w="11906" w:h="16838" w:orient="portrait"', doc)
                self.assertIn('<w:view w:val="print"', settings)
                self.assertIn('<w:zoom w:percent="100"', settings)
            self.assertEqual([], errors)
            browser.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
