# -*- coding: utf-8 -*-
"""Failed simulation must be persisted as a visible run record."""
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
class FailureRecordTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="wpt_fail_record_")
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

    def test_locked_run_and_project_save_feed_data_memory(self):
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(self.base, wait_until="load")
            page.wait_for_timeout(1200)
            result = page.evaluate(
                """async () => {
                  await refreshProjects();
                  const list = await (await fetch(API + '/projects')).json();
                  const item = list.items.find(i => i.name.indexOf('TX') >= 0) || list.items[0];
                  await loadProject(item.file);
                  await new Promise(r => setTimeout(r, 250));
                  const runs = (activeProject.data && activeProject.data.runs) || [];
                  if (runs.length && typeof memAutoRun === 'function') memAutoRun(runs[0]);
                  await new Promise(r => setTimeout(r, 200));
                  const before = document.getElementById('memList').textContent;
                  await saveEngineeringFile(false);
                  await new Promise(r => setTimeout(r, 400));
                  const saved = await (await fetch(API + '/projects/load?file=' + encodeURIComponent(item.file))).json();
                  return {
                    before,
                    memCount: memAll().length,
                    projectMem: (saved.project && saved.project.memories || []).length,
                  };
                }"""
            )
            browser.close()
        self.assertIn("·", result["before"], result)
        self.assertGreaterEqual(result["memCount"], 1, result)
        self.assertGreaterEqual(result["projectMem"], 1, result)

    def test_failed_3d_job_is_recorded_and_saved(self):
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(self.base, wait_until="load")
            page.wait_for_timeout(1200)
            result = page.evaluate(
                """async () => {
                  await refreshProjects();
                  const list = await (await fetch(API + '/projects')).json();
                  const item = list.items.find(i => i.file.indexOf('100W-A') >= 0 && i.file.indexOf('TX') < 0) || list.items[0];
                  await loadProject(item.file);
                  await new Promise(r => setTimeout(r, 250));
                  await recordRunFailure('3D', 'j3d_test_fail', 'Unable to create child process: 3dedy');
                  await new Promise(r => setTimeout(r, 350));
                  const saved = await (await fetch(API + '/projects/load?file=' + encodeURIComponent(item.file))).json();
                  const runs = saved.project && saved.project.runs || [];
                  return {
                    text: document.getElementById('runList').textContent,
                    status: runs[0] && runs[0].status,
                    label: runs[0] && runs[0].label,
                    jobId: runs[0] && runs[0].jobId,
                    error: runs[0] && runs[0].error,
                  };
                }"""
            )
            browser.close()
        self.assertEqual([], errors)
        self.assertIn("失败", result["text"], result)
        self.assertIn("3dedy", result["text"], result)
        self.assertEqual("failed", result["status"], result)
        self.assertIn("失败", result["label"], result)
        self.assertEqual("j3d_test_fail", result["jobId"], result)
        self.assertIn("3dedy", result["error"], result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
