# -*- coding: utf-8 -*-
"""单侧 TX 判定回归：铝板未安装时不得用空气电导率计算涡流损耗。

覆盖 2026-12-10 发现的问题：
- 铝板 aluOn=false 时 Peddy 仍乘 sqrt(σ_al/1e-9) → 损耗放大 ~1.9e8 倍；
- 单侧模型没有 RX，A06/A10 不应计算效率/电压比；
- 未安装铝板时 A09 不应给出表面温度。
"""
from __future__ import annotations

import json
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
except Exception:  # pragma: no cover - Playwright is a dev dependency
    sync_playwright = None


@unittest.skipIf(sync_playwright is None, "playwright not installed")
class SingleSideVerdictTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="wpt_verdict_ui_")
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

    def test_single_side_tx_has_no_eddy_or_rx_dependent_fail(self):
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(self.base, wait_until="load")
            page.wait_for_timeout(800)
            result = page.evaluate(
                """async () => {
                  const list = await (await fetch(API + '/projects')).json();
                  const item = list.items.find(i => i.name.indexOf('单侧TX') >= 0);
                  if (!item) return {error: '单侧TX 工程未找到'};
                  await loadProject(item.file);
                  await new Promise(r => setTimeout(r, 350));
                  const d = state.last || {};
                  const rows = (state.vcRows || []).map(x => ({id: x.id, status: x.status, val: x.val, ev: x.ev}));
                  const byId = {};
                  rows.forEach(x => { byId[x.id] = x; });
                  const pill = document.getElementById('vcPill');
                  return {
                    aluMat: d.aluMat, aluOn: d.aluOn,
                    peddy: d.Peddy, finT: d.finT, aluT: d.aluT,
                    etaCoil: d.etaCoil, vinRequired: d.vinRequired,
                    rows: rows, byId: byId,
                    verdict: (document.getElementById('vcVerdict') || {}).textContent,
                    pillStatus: pill ? pill.dataset.status : null,
                    pillText: pill ? pill.textContent.trim() : null,
                    scopeText: (document.getElementById('vcScope') || {}).textContent || '',
                  };
                }"""
            )
            browser.close()

        self.assertNotIn("error", result, result)
        self.assertEqual([], errors)
        # 铝板未安装：涡流损耗必须为 0，温度不得是非物理值
        self.assertEqual(result["aluMat"], "air")
        self.assertFalse(result["aluOn"])
        self.assertLess(abs(result["peddy"]), 1e-6, result["peddy"])
        self.assertLess(result["finT"], 500.0, result["finT"])
        self.assertLess(result["aluT"], 500.0, result["aluT"])
        # 单侧模型：无 RX 的指标不得判 FAIL
        self.assertEqual(result["byId"]["A10"]["status"], "NOT_RUN", result["byId"]["A10"])
        self.assertEqual(result["byId"]["A06"]["status"], "NOT_RUN", result["byId"]["A06"])
        self.assertEqual(result["byId"]["A09"]["status"], "NOT_RUN", result["byId"]["A09"])
        self.assertEqual(result["byId"]["A11"]["status"], "NOT_RUN", result["byId"]["A11"])
        self.assertIn("线圈级判定", result["scopeText"], result)
        # 没有 FAIL 项时总判定应为未验证，而不是不合格
        self.assertNotEqual(result["verdict"], "不合格", result)
        self.assertEqual(result["pillStatus"], "NOT_VERIFIED", result)
        self.assertNotIn("不合格", result["pillText"] or "", result)

    def test_single_side_ignores_pair_2d_k_and_labels_audit(self):
        """单侧模式下，2D 成对矩阵的 k 不得进入 A01；签核状态要标明单侧口径与偏心提示。"""
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(self.base, wait_until="load")
            page.wait_for_timeout(800)
            result = page.evaluate(
                """async () => {
                  const list = await (await fetch(API + '/projects')).json();
                  const item = list.items.find(i => i.name.indexOf('单侧TX') >= 0);
                  if (!item) return {error: '单侧TX 工程未找到'};
                  await loadProject(item.file);
                  await new Promise(r => setTimeout(r, 300));
                  state.fem = {
                    k: 0.72, M: 30.5, L: 52.1, ferrite_bmax_mT: 120,
                    stranded_loss_tx: 1.0, stranded_loss_rx: 1.0, alu_loss_total: 2.0,
                    audit: {case_id: 'fake2d'},
                    note: '2D 轴对称模型无法表达水平偏心，本次返回 δ=0 同轴结果'
                  };
                  renderVerdict();
                  renderAudit({base_url: '/fake/', case_id: 'fake2d', artifacts: {}, zip_url: '/fake.zip'}, state.fem);
                  const rows = (state.vcRows || []).map(x => ({id: x.id, status: x.status, val: x.val}));
                  const byId = {};
                  rows.forEach(x => { byId[x.id] = x; });
                  return {
                    a01: byId.A01,
                    auditText: (document.getElementById('auditStat') || {}).textContent || ''
                  };
                }"""
            )
            browser.close()
        self.assertNotIn("error", result, result)
        self.assertEqual([], errors)
        self.assertEqual(result["a01"]["status"], "NOT_RUN", result["a01"])
        self.assertIn("不适用", result["a01"]["val"], result["a01"])
        self.assertIn("不适用（单侧", result["auditText"], result["auditText"])
        self.assertIn("偏心", result["auditText"], result["auditText"])

    def test_aluminum_installed_without_icepak_keeps_a09_not_run(self):
        """装了铝板但没有 Icepak 温度场：A09 只能 NOT_RUN，解析温度不得判 FAIL。"""
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(self.base, wait_until="load")
            page.wait_for_timeout(800)
            result = page.evaluate(
                """async () => {
                  const list = await (await fetch(API + '/projects')).json();
                  const item = list.items.find(i => i.name.indexOf('AGV-3kW') >= 0) || list.items[0];
                  await loadProject(item.file);
                  await new Promise(r => setTimeout(r, 300));
                  const d = state.last || {};
                  const rows = (state.vcRows || []).map(x => ({id: x.id, status: x.status, val: x.val, ev: x.ev}));
                  const byId = {};
                  rows.forEach(x => { byId[x.id] = x; });
                  return {aluMat: d.aluMat, aluOn: d.aluOn, peddy: d.Peddy,
                          thermal: !!state.thermal, byId: byId};
                }"""
            )
            browser.close()
        if not result.get("aluOn"):
            self.skipTest("该种子工程未安装铝板")
        self.assertEqual(result["byId"].get("A09", {}).get("status"), "NOT_RUN", result)
        if not result.get("thermal"):
            self.assertIn("未跑温度场", result["byId"]["A09"].get("val", ""), result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
