# -*- coding: utf-8 -*-
"""Tests for the portable AEDT finder (no real AEDT required)."""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import wpt_find_aedt as finder  # noqa: E402


def make_tree(base: Path, version="v252", with_python=True, with_plain_python=False):
    root = base / version
    (root / "AnsysEM").mkdir(parents=True)
    (root / "AnsysEM" / "ansysedt.exe").write_bytes(b"")
    py = None
    if with_python:
        py = (root / "AnsysEM" / "commonfiles" / "CPython" / "3_10" / "winx64"
              / "Release" / "python" / "python.exe")
        py.parent.mkdir(parents=True)
        py.write_bytes(b"")
    plain = None
    if with_plain_python:
        plain = (root / "commonfiles" / "CPython" / "3_10" / "winx64"
                 / "Release" / "python" / "python.exe")
        plain.parent.mkdir(parents=True)
        plain.write_bytes(b"")
    return root, py


def mark_pyaedt(py: Path):
    core = py.parent / "Lib" / "site-packages" / "ansys" / "aedt" / "core"
    core.mkdir(parents=True, exist_ok=True)
    return core


class AedtFinderTests(unittest.TestCase):
    def test_detect_from_version_root(self):
        with tempfile.TemporaryDirectory() as td:
            root, py = make_tree(Path(td))
            mark_pyaedt(py)
            found = finder.detect_from_root(root)
            self.assertIsNotNone(found)
            self.assertEqual(found["root"], str(root))
            self.assertEqual(found["version"], "2025 R2")
            self.assertEqual(found["python"], str(py))
            self.assertTrue(found["pyaedt"])

    def test_prefers_python_that_has_pyaedt(self):
        with tempfile.TemporaryDirectory() as td:
            root, py = make_tree(Path(td), with_plain_python=True)
            mark_pyaedt(py)
            found = finder.detect_from_root(root)
            self.assertEqual(found["python"], str(py))
            self.assertTrue(found["pyaedt"])
            self.assertIn("AnsysEM", found["python"])

    def test_detect_from_parent_root(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            make_tree(base / "ANSYS Inc")
            found = finder.detect_from_root(base)
            self.assertIsNotNone(found)
            self.assertTrue(found["root"].lower().endswith("v252"))

    def test_missing_python_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root, _ = make_tree(Path(td), with_python=False)
            found = finder.detect_from_root(root)
            self.assertIsNotNone(found)
            self.assertIsNone(found["python"])
            self.assertFalse(found["pyaedt"])

    def test_missing_ansysedt_returns_none(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "v252"
            (root / "AnsysEM").mkdir(parents=True)
            self.assertIsNone(finder.detect_from_root(root))

    def test_version_name(self):
        self.assertEqual(finder._version_name(Path("D:/ANSYS/v252")), "2025 R2")
        self.assertEqual(finder._version_name(Path("C:/ANSYS Inc/v242")), "2024 R2")
        self.assertEqual(finder._version_name(Path("C:/unknown")), "unknown")

    def test_real_machine_detection_when_present(self):
        found = finder.find_aedt(use_cache=False)
        if found is None:
            self.skipTest("AEDT not installed on this machine")
        self.assertTrue(Path(found["ansysedt"]).is_file())
        self.assertTrue(found["version"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
