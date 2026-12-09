#!/usr/bin/env python3
"""Tests for the research-only Harley Delphi image inspector."""

from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest


SPEC = importlib.util.spec_from_file_location(
    "inspect_harley_delphi",
    Path(__file__).with_name("inspect_harley_delphi.py"),
)
assert SPEC is not None and SPEC.loader is not None
inspector = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(inspector)


class HarleyDelphiInspectorTests(unittest.TestCase):
    def test_reports_identity_and_candidate_coordinates_without_content(self):
        data = bytearray(b"\xff" * 0x30000)
        data[0:6] = b"Delphi"
        data[0x3E : 0x3E + 20] = b"PART-TEST-1234567890"
        data[0x1C000 : 0x1C100] = bytes(range(256))
        data[0x20000 : 0x20100] = b"\0" * 0x100

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "sample.ori"
            path.write_bytes(data)
            report = inspector.inspect_file(path)

        self.assertEqual(report["size"], len(data))
        self.assertEqual(report["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual(report["delphi_marker_offsets"], [0])
        self.assertNotIn("candidate_text", report["candidate_header_windows"][0])
        windows = {item["offset"]: item for item in report["candidate_header_windows"]}
        self.assertTrue(windows[0x3E]["looks_like_text"])
        self.assertEqual(
            {item["id"]: item["status"] for item in report["region_hypotheses"]},
            {"calibration_candidate": "available", "tune_candidate": "available"},
        )
        tune = next(item for item in report["region_hypotheses"] if item["id"] == "tune_candidate")
        self.assertEqual(tune["file_offset"], 0x1C000)
        self.assertEqual(tune["read_address"], 0x7F4000)
        self.assertTrue(report["research_only"])

    def test_reports_truncated_hypotheses_instead_of_padding(self):
        data = b"Delphi" + b"\0" * (0x1C000 - 6 + 32)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "short.ori"
            path.write_bytes(data)
            report = inspector.inspect_file(path)

        regions = {item["id"]: item for item in report["region_hypotheses"]}
        self.assertEqual(regions["calibration_candidate"]["status"], "truncated")
        self.assertEqual(regions["tune_candidate"]["status"], "truncated")
        self.assertEqual(regions["tune_candidate"]["available_length"], 32)

    def test_candidate_text_requires_explicit_opt_in(self):
        data = bytearray(b"\0" * 128)
        data[0x3E : 0x3E + 6] = b"SECRET"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "header.ori"
            path.write_bytes(data)
            report = inspector.inspect_file(path, include_candidate_text=True)
        window = report["candidate_header_windows"][0]
        self.assertEqual(window["candidate_text"], "SECRET")

    def test_rejects_inputs_over_the_research_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "too-large.ori"
            path.write_bytes(b"x")
            old_limit = inspector.MAX_INPUT_BYTES
            inspector.MAX_INPUT_BYTES = 0
            try:
                with self.assertRaises(ValueError):
                    inspector.inspect_file(path)
            finally:
                inspector.MAX_INPUT_BYTES = old_limit


if __name__ == "__main__":
    unittest.main()
