#!/usr/bin/env python3
"""Tests for the research-only Harley J1850 passive log analyzer."""

from __future__ import annotations

import gzip
import hashlib
import importlib.util
from pathlib import Path
import tempfile
import unittest


SPEC = importlib.util.spec_from_file_location(
    "analyze_harley_j1850",
    Path(__file__).with_name("analyze_harley_j1850.py"),
)
assert SPEC is not None and SPEC.loader is not None
analyzer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(analyzer)


def frame(header: int, destination: int, source: int, payload: bytes = b"") -> bytes:
    return analyzer._frame_with_crc(header, destination, source, payload)


def hex_frame(value: bytes) -> str:
    return value.hex(" ").upper()


class HarleyJ1850AnalyzerTests(unittest.TestCase):
    def test_parses_crc_and_known_public_frame_patterns(self):
        rpm = frame(0x28, 0x1B, 0x10, bytes((0x02, 0x0A, 0xF0)))
        speed = frame(0x48, 0x29, 0x10, bytes((0x02, 0x32, 0x00)))
        identity = frame(0x0C, 0xF1, 0x10, bytes((0x7C, 0x01)) + b"ABCDEF")
        dtc = frame(0x6C, 0xF1, 0x10, bytes((0x59, 0x01, 0x23)))
        bad_rpm = bytearray(rpm)
        bad_rpm[-1] ^= 1
        log = "\n".join(
            (
                "a line of prose mentioning J1850 but no frame",
                f"00> [1] #1 OK : {hex_frame(rpm)}",
                f"00> [2] #2 BAD : {hex_frame(bytes(bad_rpm))}",
                f"J{speed.hex().upper()}",
                f"00> [4] #4 OK : {hex_frame(identity)}",
                f"00> [5] #5 OK : {hex_frame(dtc)}",
                "00> [6] #6 OK : RPM=700",
                "00> DTC response from 0x10 [historic] (1 code):",
                "00>   P1010",
            )
        ) + "\n"

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "capture.log"
            path.write_text(log, encoding="utf-8")
            report = analyzer.analyze_file(path)

        self.assertEqual(report["frame_count"], 5)
        self.assertEqual(report["crc_counts"], {"invalid": 1, "valid": 4})
        self.assertEqual(report["known_kind_counts"]["rpm"], 1)
        self.assertEqual(report["known_kind_counts"]["speed"], 1)
        self.assertEqual(report["dtc_code_counts"], {"P0123": 1})
        self.assertEqual(report["identity_observations"][0]["field"], "ECM_part_number_segment_1")
        self.assertEqual(report["identity_observations"][0]["length"], 6)
        self.assertNotIn("value_hex", report["identity_observations"][0])
        self.assertEqual(report["destination_counts"]["0x1B"], 2)
        self.assertEqual(report["human_annotation_counts"]["annotated_rpm"], 1)
        self.assertEqual(report["human_annotation_value_ranges"]["annotated_rpm"], {"min": 700.0, "max": 700.0})
        self.assertEqual(report["human_annotation_dtc_counts"], {"P1010": 1})
        self.assertTrue(report["research_only"])

    def test_classifies_diagnostic_requests_without_replaying_them(self):
        identity_request = frame(0x0C, 0x10, 0xF1, bytes((0x3C, 0x01)))
        dtc_request = frame(0x6C, 0x10, 0xF1, bytes((0x19, 0x52, 0xFF, 0x00)))
        clear_request = frame(0x6C, 0x10, 0xF1, bytes((0x14,)))
        clear_response = frame(0x6C, 0xF1, 0x10, bytes((0x54,)))
        log = "\n".join(
            hex_frame(value)
            for value in (identity_request, dtc_request, clear_request, clear_response)
        )

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "diagnostics.log"
            path.write_text(log + "\n", encoding="utf-8")
            report = analyzer.analyze_file(path, include_frames=True)

        self.assertEqual(
            report["known_kind_counts"],
            {
                "diagnostic_clear_dtc_request": 1,
                "diagnostic_clear_dtc_response": 1,
                "diagnostic_dtc_request": 1,
                "diagnostic_identity_request": 1,
            },
        )
        self.assertEqual(report["mutating_observed_frame_count"], 1)
        clear = next(
            item
            for item in report["frames"]
            if item["decoded"].get("kind") == "diagnostic_clear_dtc_request"
        )
        self.assertFalse(clear["decoded"]["safe_to_send"])
        self.assertEqual(clear["decoded"]["disposition"], "excluded_mutating_diagnostic_action")

    def test_sensitive_identity_and_bounded_frame_output_are_opt_in(self):
        identity = frame(0x0C, 0xF1, 0x10, bytes((0x7C, 0x0F)) + b"VIN123")
        speed = frame(0x48, 0x29, 0x10, bytes((0x02, 0x32, 0x00)))
        log = f"J{identity.hex().upper()}\nJ{speed.hex().upper()}\n"

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "identity.log"
            path.write_text(log, encoding="utf-8")
            before = hashlib.sha256(path.read_bytes()).hexdigest()
            report = analyzer.analyze_file(
                path,
                include_frames=True,
                include_sensitive=True,
                max_frames=1,
            )
            after = hashlib.sha256(path.read_bytes()).hexdigest()

        self.assertEqual(before, after)
        self.assertEqual(report["stored_frame_count"], 1)
        self.assertTrue(report["frames_truncated"])
        self.assertIn("bytes", report["frames"][0])
        self.assertEqual(report["identity_observations"][0]["value_ascii"], "VIN123")
        self.assertEqual(report["identity_observations"][0]["value_hex"], "56494E313233")

    def test_parses_legacy_harleydroid_csv_without_exposing_identity(self):
        log = "\n".join(
            (
                "20261208120000000,VIN,1HD4TESTVIN12345,,,,",
                "20261208120001000,EPN,41000509,,,,",
                "20261208120002000,ECI,CAL-2006-TEST,,,,",
                "20261208120003000,ESL,12,,,,",
                "20261208120004000,RPM,700,,,,",
                "20261208120005000,DTC,P0123,P0456,,,,",
            )
        ) + "\n"

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "harleydroid.log"
            path.write_text(log, encoding="utf-8")
            report = analyzer.analyze_file(path)

        self.assertEqual(report["input_encoding"], "text")
        self.assertEqual(report["frame_count"], 0)
        self.assertEqual(report["human_annotation_counts"]["annotated_identity_field"], 3)
        self.assertEqual(report["human_annotation_counts"]["annotated_harleydroid_rpm"], 1)
        self.assertEqual(report["human_annotation_dtc_counts"], {"P0123": 1, "P0456": 1})
        identity = report["human_annotation_identity_observations"]
        self.assertEqual({item["field"] for item in identity}, {"VIN", "ECM_part_number", "ECM_calibration_id"})
        self.assertTrue(all("value_ascii" not in item for item in identity))
        self.assertNotIn("1HD4TESTVIN12345", str(report))

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "harleydroid-sensitive.log"
            path.write_text(log, encoding="utf-8")
            report = analyzer.analyze_file(path, include_sensitive=True)
        sensitive = {item["field"]: item for item in report["human_annotation_identity_observations"]}
        self.assertEqual(sensitive["VIN"]["value_ascii"], "1HD4TESTVIN12345")

    def test_parses_bounded_gzip_harleydroid_log(self):
        log = b"20261208120000000,EPN,41000509,,,,\n"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "harleydroid.log.gz"
            with gzip.open(path, "wb") as stream:
                stream.write(log)
            original_digest = hashlib.sha256(path.read_bytes()).hexdigest()
            report = analyzer.analyze_file(path)
            after_digest = hashlib.sha256(path.read_bytes()).hexdigest()

        self.assertEqual(report["input_encoding"], "gzip")
        self.assertEqual(report["sha256"], original_digest)
        self.assertEqual(original_digest, after_digest)
        self.assertEqual(report["line_count"], 1)
        self.assertEqual(report["human_annotation_identity_observations"][0]["field"], "ECM_part_number")

    def test_rejects_gzip_expansion_over_the_research_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "expanded.log.gz"
            with gzip.open(path, "wb") as stream:
                stream.write(b"x" * 128)
            old_limit = analyzer.MAX_DECOMPRESSED_BYTES
            analyzer.MAX_DECOMPRESSED_BYTES = 64
            try:
                with self.assertRaises(ValueError):
                    analyzer.analyze_file(path)
            finally:
                analyzer.MAX_DECOMPRESSED_BYTES = old_limit

    def test_crc_decoder_covers_all_diagnostic_prefixes(self):
        self.assertEqual(analyzer._decode_dtc(0x01, 0x23), "P0123")
        self.assertEqual(analyzer._decode_dtc(0x41, 0x23), "C0123")
        self.assertEqual(analyzer._decode_dtc(0x81, 0x23), "B0123")
        self.assertEqual(analyzer._decode_dtc(0xC1, 0x23), "U0123")

    def test_accepts_contiguous_plain_hex_frames(self):
        speed = frame(0x48, 0x29, 0x10, bytes((0x02, 0x32, 0x00)))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plain.log"
            path.write_text(speed.hex().upper() + "\n", encoding="utf-8")
            report = analyzer.analyze_file(path)

        self.assertEqual(report["frame_count"], 1)
        self.assertEqual(report["crc_counts"], {"valid": 1})
        self.assertEqual(report["known_kind_counts"], {"speed": 1})

    def test_rejects_inputs_over_the_research_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "too-large.log"
            path.write_text("x", encoding="utf-8")
            old_limit = analyzer.MAX_INPUT_BYTES
            analyzer.MAX_INPUT_BYTES = 0
            try:
                with self.assertRaises(ValueError):
                    analyzer.analyze_file(path)
            finally:
                analyzer.MAX_INPUT_BYTES = old_limit


if __name__ == "__main__":
    unittest.main()
