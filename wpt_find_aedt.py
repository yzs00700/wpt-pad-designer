# -*- coding: utf-8 -*-
"""Locate ANSYS Electronics Desktop and its CPython on Windows.

Search order:
1. explicit root / cache
2. ANSYS environment variables (ANSYSEM_ROOT*, AWP_ROOT*)
3. registry uninstall/install keys
4. standard install paths
5. bounded scan of local drive roots (ANSYS*/v### directories)

The result is cached in %LOCALAPPDATA%\\WPT Pad\\aedt_path.json unless
``refresh=True``.  No AEDT process is started here.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

APP_DIR = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "WPT Pad"
CACHE = APP_DIR / "aedt_path.json"
CACHE_TTL_S = 7 * 24 * 3600
VERSION_NAMES = {
    "v252": "2025 R2", "v251": "2025 R1",
    "v242": "2024 R2", "v241": "2024 R1",
    "v232": "2023 R2", "v231": "2023 R1",
}
VERSION_RE = re.compile(r"^v(\d{3})$", re.I)


def _norm(path) -> Path:
    return Path(os.path.abspath(os.path.expandvars(str(path))))


def _version_name(root: Path) -> str:
    for part in reversed(root.parts):
        key = part.lower()
        if key in VERSION_NAMES:
            return VERSION_NAMES[key]
        m = VERSION_RE.match(key)
        if m:
            digits = m.group(1)
            return "20%s R%s" % (digits[:2], digits[2])
    return "unknown"


def _has_pyaedt(python_exe: Path) -> bool:
    base = python_exe.parent
    for lib in ("Lib", "lib"):
        if (base / lib / "site-packages" / "ansys" / "aedt" / "core").is_dir():
            return True
    return False


def _python_in(root: Path):
    bases = [
        root / "AnsysEM" / "commonfiles" / "CPython",
        root / "commonfiles" / "CPython",
    ]
    candidates = []
    for base in bases:
        if not base.is_dir():
            continue
        candidates.extend(base.glob("*/winx64/Release/python/python.exe"))
    # Prefer a Python whose site-packages actually contains PyAEDT.
    candidates = [p for p in candidates if p.is_file()]
    candidates.sort(key=lambda p: (0 if "3_10" in str(p) else 1, str(p)), reverse=False)
    for p in candidates:
        if _has_pyaedt(p):
            return p
    for p in candidates:
        return p
    return None


def _ansysedt_in(root: Path):
    for rel in ("AnsysEM/ansysedt.exe", "ansysedt.exe"):
        p = root / rel
        if p.is_file():
            return p
    return None


def detect_from_root(root, source="explicit"):
    """Return a detection dict for a candidate root, or None."""
    if not root:
        return None
    p = _norm(root)
    if p.name.lower() == "ansysem":
        p = p.parent
    ansysedt = _ansysedt_in(p)
    python = _python_in(p)
    if ansysedt is None:
        # A parent such as "D:\ANSYS2025R2" contains "ANSYS Inc\v252".
        for child in sorted(p.glob("*/v[0-9][0-9][0-9]")):
            found = detect_from_root(child, source)
            if found:
                return found
        return None
    return {
        "root": str(p),
        "ansysedt": str(ansysedt),
        "python": str(python) if python else None,
        "pyaedt": bool(python and _has_pyaedt(python)),
        "version": _version_name(p),
        "source": source,
    }


def _env_roots():
    for key, value in os.environ.items():
        if not value:
            continue
        upper = key.upper()
        if upper.startswith("ANSYSEM_ROOT") or upper.startswith("AWP_ROOT"):
            yield _norm(value), "env:" + key


def _registry_roots():
    if os.name != "nt":
        return
    try:
        import winreg
    except Exception:
        return
    views = [winreg.KEY_WOW64_64KEY]
    try:
        views.append(winreg.KEY_WOW64_32KEY)
    except Exception:
        pass
    bases = [
        r"SOFTWARE\ANSYS, Inc.\ANSYS",
        r"SOFTWARE\WOW6432Node\ANSYS, Inc.\ANSYS",
        r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
    ]
    for base in bases:
        for view in views:
            try:
                key = winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base, 0, winreg.KEY_READ | view)
            except OSError:
                continue
            try:
                for i in range(winreg.QueryInfoKey(key)[1]):
                    try:
                        name, value, _ = winreg.EnumValue(key, i)
                    except OSError:
                        continue
                    text = str(value)
                    if "ANSYS" in text.upper() or "ansysedt" in text.lower():
                        for token in re.findall(r"[A-Za-z]:\\[^;\"']+", text):
                            yield _norm(token), "registry:" + name
            finally:
                key.Close()


def _standard_roots():
    program_dirs = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")]
    for base in program_dirs:
        if not base:
            continue
        base_inc = _norm(base) / "ANSYS Inc"
        yield base_inc, "standard"
        if base_inc.is_dir():
            for v in sorted(base_inc.glob("v[0-9][0-9][0-9]")):
                yield v, "standard"
    # Common custom roots seen on engineering PCs.
    for drive in "CDEFGH":
        for name in ("ANSYS2025R2", "ANSYS2024R2", "ANSYS Inc", "ANSYS"):
            p = Path(drive + ":\\") / name
            if p.is_dir():
                yield p, "standard"


def _drive_scan_roots(max_drives=8):
    if os.name != "nt":
        return
    scanned = 0
    for letter in "CDEFGHIJ":
        drive = Path(letter + ":\\")
        if not drive.is_dir():
            continue
        scanned += 1
        if scanned > max_drives:
            return
        try:
            entries = list(drive.iterdir())
        except OSError:
            continue
        for entry in entries:
            if not entry.is_dir():
                continue
            name = entry.name.lower()
            if "ansys" in name or VERSION_RE.match(name):
                yield entry, "drive-scan"
            # one level for "ANSYS Inc\v252"
            if "ansys" in name:
                try:
                    for child in entry.iterdir():
                        if child.is_dir() and VERSION_RE.match(child.name.lower()):
                            yield child, "drive-scan"
                except OSError:
                    pass


def _cached():
    try:
        data = json.loads(CACHE.read_text(encoding="utf-8"))
    except Exception:
        return None
    if time.time() - float(data.get("ts", 0)) > CACHE_TTL_S:
        return None
    root = data.get("root")
    if not root:
        return None
    found = detect_from_root(root, source="cache")
    return found


def _save_cache(found):
    try:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps({"ts": time.time(), **found}, ensure_ascii=False, indent=2),
                         encoding="utf-8")
    except OSError:
        pass


def find_aedt(extra_roots=None, refresh=False, use_cache=True):
    """Return a dict with root/ansysedt/python/version/source, or None."""
    if use_cache and not refresh and not extra_roots:
        cached = _cached()
        if cached:
            return cached

    seen = set()
    groups = []
    if extra_roots:
        groups.append(((_norm(p), "explicit") for p in extra_roots))
    groups.extend([
        _env_roots(),
        _registry_roots(),
        _standard_roots(),
        _drive_scan_roots(),
    ])

    for group in groups:
        for root, source in group:
            key = str(root).lower()
            if key in seen:
                continue
            seen.add(key)
            found = detect_from_root(root, source)
            if found:
                _save_cache(found)
                return found
    return None


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", action="append", default=[])
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    found = find_aedt(extra_roots=args.root, refresh=args.refresh)
    if args.json:
        print(json.dumps(found or {}, ensure_ascii=False, indent=2))
    elif found:
        print("AEDT   :", found["version"], found["root"])
        print("exe    :", found["ansysedt"])
        print("python :", found["python"] or "NOT FOUND")
        print("source :", found["source"])
    else:
        print("AEDT not found. Use --root <v252 dir> to specify it.")
        return 2
    return 0 if found and found.get("python") else 1


if __name__ == "__main__":
    sys.exit(main())
