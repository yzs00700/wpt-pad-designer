# -*- coding: utf-8 -*-
"""One-command CI for WPT Pad.

Runs the no-AEDT contract/unit/interface tests, then the stored 2D FEM
regression check. Exit code is non-zero if any step fails.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def run(cmd):
    print("\n$ " + " ".join(cmd), flush=True)
    p = subprocess.run(cmd, cwd=str(HERE))
    if p.returncode != 0:
        raise SystemExit(p.returncode)


def main():
    run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"])
    run([sys.executable, "build_payload.py", "--check"])
    run([sys.executable, "wpt_regression.py"])
    run([sys.executable, "wpt_3d_regression.py", "--check"])
    run([sys.executable, "wpt_chain_regression.py", "--check"])
    print("\nCI PASS: contract + UI payload + stored 2D/3D + chain evidence", flush=True)


if __name__ == "__main__":
    main()
