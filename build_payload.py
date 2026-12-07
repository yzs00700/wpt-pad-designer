# -*- coding: utf-8 -*-
"""Inline wpt-payload.js into the single-file HTML, with a CI check.

Usage:
    python build_payload.py --init   # insert markers on first use
    python build_payload.py --write  # update inline block from source
    python build_payload.py --check  # verify inline block matches source
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
HTML = HERE / "wpt-pad-designer.html"
SRC = HERE / "wpt-payload.js"
START = "<!-- WPT_PAYLOAD_START -->"
END = "<!-- WPT_PAYLOAD_END -->"
ANCHOR = "\n</script>\n<script>\nconst MU0=4*Math.PI*1e-7;"


def render(source: str) -> str:
    return START + "\n<script>\n" + source.strip() + "\n</script>\n" + END


def block_bounds(html: str):
    start = html.find(START)
    end = html.find(END)
    if start < 0 or end < 0:
        return None
    return start, end + len(END)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--init", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    html = HTML.read_text(encoding="utf-8")
    source = SRC.read_text(encoding="utf-8")
    expected = render(source)

    if args.init:
        if block_bounds(html) is None:
            if ANCHOR not in html:
                raise SystemExit("anchor not found; cannot insert payload block")
            html = html.replace(ANCHOR, "\n</script>\n" + expected + ANCHOR, 1)
            HTML.write_text(html, encoding="utf-8")
            print("inserted payload block")
        else:
            print("payload block already present")
        return 0

    bounds = block_bounds(html)
    if bounds is None:
        print("FAIL: WPT_PAYLOAD markers not found")
        return 1
    start, end = bounds
    current = html[start:end]
    if current.replace("\r\n", "\n") != expected.replace("\r\n", "\n"):
        if args.write:
            html = html[:start] + expected + html[end:]
            HTML.write_text(html, encoding="utf-8")
            print("updated inline payload block")
            return 0
        print("FAIL: inline payload block differs from wpt-payload.js")
        return 1
    print("payload block OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
