#!/usr/bin/env python3
"""Tests for the research-only Harley evidence manifest builder."""

from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


SPEC = importlib.util.spec_from_file_location(
    "build_harley_evidence_manifest",
    Path(__file__).with_name("build_harley_evidence_manifest.py"),
)
assert SPEC is not None and SPEC.loader is not None
manifest_builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(manifest_builder)

ANALYZER = manifest_builder._ANALYZER


def frame(header: int, destination: int, source: int, payload: bytes = b"") -> bytes:
    return ANALYZER._frame_with_crc(header, destination, source, payload)


class HarleyEvidenceManifestTests(unittest.TestCase):
    def test_combines_bounded_observations_and_keeps_paths_private(self):
        image = bytearray(b"\xff" * 0x30000)
        image[:6] = b"Delphi"
        image[0x3E : 0x3E + 10] = b"PRIVATE-ID"
        capture = frame(0x6C, 0x10, 0xF1, bytes((0x14,)))

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            image_path = root / "private-image.ori"
            capture_path = root / "private-capture.log"
            image_path.write_bytes(image)
            capture_path.write_bytes(capture.hex().upper().encode("ascii") + b"\n")
            manifest = manifest_builder.build_manifest(
                images=[image_path],
                captures=[capture_path],
                generated_at="2026-12-08T00:00:00Z",
            )

        self.assertEqual(manifest["kind"], "harley-evidence-manifest")
        self.assertEqual(manifest["generated_at_utc"], "2026-12-08T00:00:00Z")
        self.assertTrue(manifest["research_only"])
        self.assertEqual([item["role"] for item in manifest["artifacts"]], ["image", "capture"])
        self.assertNotIn("file_name", manifest["artifacts"][0])
        self.assertNotIn("local_path", manifest["artifacts"][0])
        self.assertNotIn(str(root), json.dumps(manifest))
        self.assertEqual(
            manifest["artifacts"][0]["sha256"],
            hashlib.sha256(image).hexdigest(),
        )
        capture_report = manifest["artifacts"][1]["observation"]
        self.assertEqual(capture_report["mutating_observed_frame_count"], 1)
        self.assertEqual(
            capture_report["known_kind_counts"],
            {"diagnostic_clear_dtc_request": 1},
        )
        self.assertEqual(
            manifest["scope"]["ecu_write_flash"],
            "blocked_and_absent",
        )
        self.assertTrue(all(value == "unknown" for value in manifest["evidence_gates"].values()))

    def test_paths_are_explicitly_opt_in(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "capture.log"
            path.write_text("", encoding="utf-8")
            manifest = manifest_builder.build_manifest(
                captures=[path], include_paths=True, generated_at="fixed"
            )

        self.assertEqual(manifest["artifacts"][0]["file_name"], "capture.log")
        self.assertEqual(manifest["artifacts"][0]["local_path"], str(path.resolve()))

    def test_rejects_empty_input_and_too_many_artifacts(self):
        with self.assertRaises(ValueError):
            manifest_builder.build_manifest(generated_at="fixed")

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "capture.log"
            path.write_text("", encoding="utf-8")
            with self.assertRaises(ValueError):
                manifest_builder.build_manifest(
                    captures=[path] * (manifest_builder.MAX_ARTIFACTS + 1),
                    generated_at="fixed",
                )

    def test_output_creation_does_not_overwrite_existing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            capture = root / "capture.log"
            capture.write_text("", encoding="utf-8")
            output = root / "manifest.json"
            output.write_text("keep", encoding="utf-8")
            with self.assertRaises(ValueError):
                manifest_builder._write_new_json(output, {"kind": "test"})
            self.assertEqual(output.read_text(encoding="utf-8"), "keep")


if __name__ == "__main__":
    unittest.main()
