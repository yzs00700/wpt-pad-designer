# -*- coding: utf-8 -*-
"""Audit the right-hand OUTPUT SUMMARY panel: rows, alignment, duplicates."""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import wpt_launcher
from playwright.sync_api import sync_playwright


def main():
    tmp = tempfile.mkdtemp(prefix="wpt_audit_")
    srv, thread = wpt_launcher.start_static_bridge(0, Path(tmp))
    base = "http://127.0.0.1:%d" % srv.server_address[1]
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(base, wait_until="load")
            page.wait_for_timeout(1500)
            data = page.evaluate(
                """async () => {
                  await refreshProjects();
                  const list = await (await fetch(API + '/projects')).json();
                  const item = list.items.find(i => i.file.indexOf('100W-A') >= 0 && i.file.indexOf('TX') >= 0) || list.items[0];
                  await loadProject(item.file);
                  await new Promise(r => setTimeout(r, 300));
                  document.querySelectorAll('aside.res .rsec').forEach(sec => {
                    const head = sec.querySelector('.rsech');
                    if (head && sec.classList.contains('collapsed')) head.click();
                  });
                  await new Promise(r => setTimeout(r, 200));
                  const sections = [...document.querySelectorAll('aside.res .rsec')].map(sec => {
                    const head = sec.querySelector('.rsech');
                    const rows = [...sec.querySelectorAll('tr')].map(tr => {
                      const tds = [...tr.querySelectorAll('td')];
                      if (!tds.length) return null;
                      const labelCell = tds[0];
                      const valueCell = tds[1] || null;
                      const label = ((labelCell.childNodes[0] || {}).textContent || labelCell.textContent || '').trim();
                      const value = valueCell ? valueCell.textContent.trim() : '';
                      const la = getComputedStyle(labelCell).textAlign;
                      const va = valueCell ? getComputedStyle(valueCell).textAlign : '';
                      const lf = getComputedStyle(labelCell).fontSize;
                      const vf = valueCell ? getComputedStyle(valueCell).fontSize : '';
                      return {label, value, labelAlign: la, valueAlign: va, labelFont: lf, valueFont: vf};
                    }).filter(Boolean);
                    return {
                      title: head ? head.textContent.trim().replace(/\\s+/g, ' ') : '',
                      id: sec.id,
                      rows,
                    };
                  });
                  const all = [];
                  sections.forEach(s => s.rows.forEach(r => all.push({section: s.title, label: r.label, value: r.value})));
                  const counts = {};
                  all.forEach(r => { const k = r.label; counts[k] = (counts[k] || 0) + 1; });
                  return {
                    sections,
                    duplicates: Object.entries(counts).filter(([k, v]) => v > 1),
                    totalRows: all.length,
                  };
                }"""
            )
            browser.close()
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=5)
        shutil.rmtree(tmp, ignore_errors=True)

    print(json.dumps(data, ensure_ascii=False, indent=1))
    Path(r"E:\Personal\Temp\opencode\audit_v2.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
