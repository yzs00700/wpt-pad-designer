# -*- coding: utf-8 -*-
"""Stamp the patch version into the desktop/package HTML and repack V1.0.3."""
from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

ROOT = Path(r"E:\Personal\Documents\Trae-CN\default")
TARGETS = [
    ROOT / "wpt-pad-designer.html",
    ROOT / "dist" / "WPT Pad" / "wpt-pad-designer.html",
    ROOT / "dist" / "WPT Pad V1.0.3" / "wpt-pad-designer.html",
]
for path in TARGETS:
    text = path.read_text(encoding="utf-8")
    count = text.count("2026 R1")
    text = text.replace("2026 R1", "2026 R1.0.3")
    path.write_text(text, encoding="utf-8", newline="\n")
    print("stamped", path, "occurrences", count)

OUT = ROOT / "dist" / "WPT Pad V1.0.3"
files = sorted(
    (p for p in OUT.rglob("*") if p.is_file() and p.name != "SHA256SUMS.txt"),
    key=lambda p: p.relative_to(OUT).as_posix(),
)
lines = []
for path in files:
    rel = path.relative_to(OUT).as_posix()
    lines.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {rel}")
(OUT / "SHA256SUMS.txt").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

zip_path = ROOT / "dist" / "WPT-Pad-V1.0.3-win64.zip"
if zip_path.exists():
    zip_path.unlink()
with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
    for directory in sorted(p for p in OUT.rglob("*") if p.is_dir()):
        arc = Path("WPT Pad") / directory.relative_to(OUT).as_posix()
        info = zipfile.ZipInfo(arc.as_posix() + "/")
        info.external_attr = (0o40775 << 16) | 0x10
        z.writestr(info, b"")
    for path in sorted(p for p in OUT.rglob("*") if p.is_file()):
        arc = Path("WPT Pad") / path.relative_to(OUT).as_posix()
        z.write(path, arc.as_posix(), compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)

digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
(ROOT / "dist" / "WPT-Pad-V1.0.3-win64.zip.sha256").write_text(
    f"{digest}  {zip_path.name}\n", encoding="utf-8", newline="\n")
print("ZIP", zip_path)
print("SIZE", zip_path.stat().st_size)
print("SHA256", digest)
print("FILES", sum(1 for n in zipfile.ZipFile(zip_path).namelist() if not n.endswith("/")))
