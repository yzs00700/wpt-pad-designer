# -*- coding: utf-8 -*-
"""P1-4: the stored chain evidence passes the repeatable checker."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import wpt_chain_regression as chain  # noqa: E402


class ChainRegressionTests(unittest.TestCase):
    def test_check_passes(self):
        self.assertEqual(chain.check(), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
