# -*- coding: utf-8 -*-
"""Audit the left-hand DESIGN PARAMETERS panel: sections, labels, widths, duplicates."""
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
    tmp = tempfile.mkdtemp(prefix="wpt_left_audit_")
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
                  const item = list.items.find(i => i.file.indexOf('TX') >= 0 && i.file.indexOf('100W-A') >= 0) || list.items[0];
                  await loadProject(item.file);
                  await new Promise(r => setTimeout(r, 300));
                  document.querySelectorAll('aside.side .sec').forEach(sec => {
                    sec.classList.remove('collapsed');
                    const h = sec.querySelector('.sech');
                    if (h) h.setAttribute('aria-expanded', 'true');
                  });
                  await new Promise(r => setTimeout(r, 250));
                  const sections = [...document.querySelectorAll('aside.side section.sec')].map(sec => {
                    const head = sec.querySelector('.sech');
                    const subheads = [...sec.querySelectorAll('.subhd span:last-child')]
                      .map(s => s.textContent.trim()).filter(Boolean);
                    const fields = [...sec.querySelectorAll('label')].map(label => {
                      const text = label.textContent.trim().replace(/\\s+/g, ' ');
                      let input = label.querySelector('input,select');
                      if (!input && label.parentElement) input = label.parentElement.querySelector('input,select');
                      const id = input ? input.id : '';
                      const type = input ? (input.tagName === 'SELECT' ? 'select' : input.type) : '';
                      const width = input ? Math.round(input.getBoundingClientRect().width) : null;
                      const height = input ? Math.round(input.getBoundingClientRect().height) : null;
                      const align = getComputedStyle(label).textAlign;
                      return {text, id, type, width, height, align};
                    }).filter(x => x.text && !x.text.startsWith('安装'));
                    return {
                      title: head ? head.textContent.trim().replace(/\\s+/g, ' ') : '',
                      id: sec.id,
                      subheads,
                      fields,
                    };
                  });
                  const all = [];
                  sections.forEach(s => s.fields.forEach(f => all.push({section: s.title, ...f})));
                  const counts = {};
                  all.forEach(f => { counts[f.text] = (counts[f.text] || 0) + 1; });
                  const widths = {};
                  all.forEach(f => { if (f.width != null) widths[f.width] = (widths[f.width] || 0) + 1; });
                  return {
                    sections,
                    duplicates: Object.entries(counts).filter(([k, v]) => v > 1),
                    widths,
                    total: all.length,
                  };
                }"""
            )
            browser.close()
    finally:
        srv.shutdown()
        srv.server_close()
        thread.join(timeout=5)
        shutil.rmtree(tmp, ignore_errors=True)

    Path(r"E:\Personal\Temp\opencode\left_audit.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
    print(json.dumps({"sections": len(data["sections"]), "total": data["total"],
                      "duplicates": data["duplicates"], "widths": data["widths"]},
                     ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
