#!/usr/bin/env python3
"""Tests for the passive Harley CAN/ISO-TP capture analyzer."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest


SPEC = importlib.util.spec_from_file_location(
    "analyze_harley_uds_capture",
    Path(__file__).with_name("analyze_harley_uds_capture.py"),
)
assert SPEC is not None and SPEC.loader is not None
analyzer = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = analyzer
SPEC.loader.exec_module(analyzer)


def frame_line(timestamp: int, can_id: int, data: bytes, annotation: str = "") -> str:
    return f"{timestamp:10d}  0x{can_id:03X}  {len(data)}  {data.hex():<16}  {annotation}\n"


def iso_tp_frames(payload: bytes) -> list[bytes]:
    if len(payload) <= 7:
        return [bytes([len(payload)]) + payload + bytes(7 - len(payload))]
    if len(payload) > 0xFFF:
        raise ValueError("test payload is outside the 12-bit ISO-TP length")
    frames = [bytes([0x10 | ((len(payload) >> 8) & 0x0F), len(payload) & 0xFF]) + payload[:6]]
    remaining = payload[6:]
    sequence = 1
    while remaining:
        chunk = remaining[:7]
        remaining = remaining[7:]
        frames.append(bytes([0x20 | sequence]) + chunk + bytes(7 - len(chunk)))
        sequence = (sequence + 1) & 0x0F
    return frames


class HarleyUdsCaptureTests(unittest.TestCase):
    def test_reassembles_requests_responses_and_transfer_hashes_without_raw_bytes(self):
        request_download = bytes.fromhex("3400440000400000004000")
        block_one = bytes([0x36, 0x01]) + b"A" * 8
        block_two = bytes([0x36, 0x02]) + b"B" * 8
        response_download = bytes.fromhex("740044")
        response_block = bytes.fromhex("7601")
        lines = ["# static fixture\n"]
        timestamp = 1
        for data in iso_tp_frames(request_download):
            lines.append(frame_line(timestamp, 0x7E0, data))
            timestamp += 1
        for data in iso_tp_frames(block_one):
            lines.append(frame_line(timestamp, 0x7E0, data))
            timestamp += 1
        for data in iso_tp_frames(block_two):
            lines.append(frame_line(timestamp, 0x7E0, data))
            timestamp += 1
        for data in iso_tp_frames(response_download):
            lines.append(frame_line(timestamp, 0x7E8, data))
            timestamp += 1
        for data in iso_tp_frames(response_block):
            lines.append(frame_line(timestamp, 0x7E8, data))
            timestamp += 1
        text = "".join(lines)

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "capture.txt"
            path.write_text(text, encoding="utf-8")
            before = hashlib.sha256(path.read_bytes()).hexdigest()
            report = analyzer.analyze_file(path)
            filtered = analyzer.analyze_file(path, can_ids={0x7E0})
            after = hashlib.sha256(path.read_bytes()).hexdigest()

        self.assertEqual(before, after)
        self.assertEqual(report["sha256"], before)
        self.assertEqual(report["frame_count"], 8)
        self.assertEqual(report["parse_error_count"], 0)
        self.assertEqual(report["iso_tp"]["structural_error_count"], 0)
        self.assertEqual(report["request_downloads"][0]["address"], 0x4000)
        self.assertEqual(report["request_downloads"][0]["length"], 0x4000)
        self.assertEqual(
            report["service_counts_by_can_id"],
            {"0x7E0": {"0x34": 1, "0x36": 2}, "0x7E8": {"0x74": 1, "0x76": 1}},
        )
        group = report["transfer_groups"][0]
        self.assertEqual(group["data_bytes"], 16)
        self.assertEqual(
            group["data_sha256"],
            hashlib.sha256(b"A" * 8 + b"B" * 8).hexdigest(),
        )
        self.assertNotIn("AAAAAAAA", json.dumps(report))
        self.assertTrue(report["research_only"])

        self.assertEqual(filtered["analyzed_can_ids"], ["0x7E0"])
        self.assertEqual(filtered["skipped_frame_count"], 2)
        self.assertEqual(filtered["iso_tp"]["structural_error_count"], 0)

    def test_reports_sequence_errors_and_unterminated_messages(self):
        payload = bytes([0x36, 0x01]) + b"C" * 8
        frames = iso_tp_frames(payload)
        frames[-1] = bytes([0x22]) + frames[-1][1:]
        log = frame_line(1, 0x7E0, frames[0]) + frame_line(2, 0x7E0, frames[-1])
        log += frame_line(3, 0x7E8, bytes.fromhex("100a7401" + "00" * 4))

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "incomplete.txt"
            path.write_text(log, encoding="utf-8")
            report = analyzer.analyze_file(path)

        self.assertGreater(report["iso_tp"]["structural_error_count"], 0)
        codes = report["iso_tp"]["structural_error_codes"]
        self.assertIn("consecutive_frame_sequence_mismatch", codes)
        self.assertIn("unterminated_first_frame", codes)

    def test_ignores_annotations_and_rejects_bad_dlc_without_modifying_input(self):
        log = frame_line(1, 0x7E0, bytes.fromhex("023e00"), "TesterPresent")
        log += "2 0x7E0 8 023e00\n"  # DLC/data mismatch is recorded, not guessed.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "annotated.txt"
            path.write_text(log, encoding="utf-8")
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            report = analyzer.analyze_file(path)
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), digest)

        self.assertEqual(report["frame_count"], 1)
        self.assertEqual(report["parse_error_codes"], {"data_length_does_not_match_dlc": 1})
        self.assertEqual(report["service_counts_by_can_id"], {"0x7E0": {"0x3E": 1}})

    def test_rejects_input_over_research_budget(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "large.txt"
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
