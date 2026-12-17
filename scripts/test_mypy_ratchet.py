"""Unit tests for scripts/check_mypy_ratchet.py."""
from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_SPEC = importlib.util.spec_from_file_location("check_mypy_ratchet", ROOT / "scripts" / "check_mypy_ratchet.py")
assert _SPEC and _SPEC.loader
ratchet = importlib.util.module_from_spec(_SPEC)
sys.modules["check_mypy_ratchet"] = ratchet
_SPEC.loader.exec_module(ratchet)


class TestMypyRatchet(unittest.TestCase):
    def test_parse_normalizes_windows_separators_and_ignores_notes(self) -> None:
        sample = (
            "guzzionboard\\foo.py:10: error: boom  [misc]\n"
            "guzzionboard\\foo.py:10: note: details\n"
            "guzzionboard/bar.py:3: error: oops  [assignment]\n"
            "guzzionboard/foo.py:12: error: second  [misc]\n"
        )
        counts, lines = ratchet.parse_mypy_output(sample)
        self.assertEqual(dict(counts), {"guzzionboard/foo.py": 2, "guzzionboard/bar.py": 1})
        self.assertEqual(len(lines["guzzionboard/foo.py"]), 2)

    def test_evaluate_detects_new_file_regressions_and_improvements(self) -> None:
        ceilings = {"guzzionboard/a.py": 3, "guzzionboard/b.py": 2, "guzzionboard/c.py": 1}
        actual = {"guzzionboard/a.py": 4, "guzzionboard/b.py": 1, "guzzionboard/new.py": 1}
        regressions, improvements = ratchet.evaluate_counts(actual, ceilings)
        self.assertEqual(regressions, [("guzzionboard/a.py", 4, 3), ("guzzionboard/new.py", 1, 0)])
        self.assertEqual(improvements, [("guzzionboard/b.py", 1, 2), ("guzzionboard/c.py", 0, 1)])

    def test_legacy_table_keys_exist_and_are_sorted_positive(self) -> None:
        keys = list(ratchet.LEGACY_ERROR_COUNTS)
        self.assertEqual(keys, sorted(keys))
        for rel, limit in ratchet.LEGACY_ERROR_COUNTS.items():
            self.assertTrue((ROOT / rel).is_file(), f"stale ratchet entry: {rel}")
            self.assertGreater(limit, 0, rel)


if __name__ == "__main__":
    unittest.main()
