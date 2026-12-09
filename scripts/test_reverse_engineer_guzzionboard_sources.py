#!/usr/bin/env python3
"""Regression tests for AST-only GuzziOnBoard source reconnaissance."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import unittest


_spec = importlib.util.spec_from_file_location(
    "reverse_engineer_guzzionboard_sources",
    Path(__file__).with_name("reverse_engineer_guzzionboard_sources.py"),
)
assert _spec is not None and _spec.loader is not None
ledger = importlib.util.module_from_spec(_spec)
sys.modules["reverse_engineer_guzzionboard_sources"] = ledger
_spec.loader.exec_module(ledger)


class StaticGuzziOnBoardSourceLedgerTests(unittest.TestCase):
    def make_repo(self) -> Path:
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        package = root / "guzzionboard" / "protocol"
        package.mkdir(parents=True)
        (root / "guzzionboard" / "__init__.py").write_text("", encoding="utf-8")
        (package / "__init__.py").write_text("", encoding="utf-8")
        (package / "example.py").write_text(
            """
MARKER = "/tmp/this-must-not-be-created"

class ExampleSession:
    REQUEST_SERVICE = 0x21
    RESPONSE_SERVICE = 0x61
    ECU_ADDRESS = 0x11

    def request(self, payload):
        if payload != bytes.fromhex("21 09"):
            raise PermissionError("read-only session refuses this request")
        self.connection.write(bytes.fromhex("80 11 F1 02 21 09"))
        self.connection.write(bytes([0x80, self.target, 0xF1]))
        return self.connection.read_frame()

    def erase(self):
        raise RuntimeError("blocked")


def dangerous_import_side_effect():
    open(MARKER, "w").write("executed")
""",
            encoding="utf-8",
        )
        return root

    def test_ast_ledger_extracts_hashes_services_frames_and_boundaries_without_execution(self):
        root = self.make_repo()
        report = ledger.reverse_engineer(root)
        self.assertTrue(report["ok"], report["errors"])
        self.assertTrue(report["scope"]["ast_only"])
        self.assertFalse(report["scope"]["target_code_executed"])
        self.assertFalse(Path("/tmp/this-must-not-be-created").exists())
        record = next(item for item in report["files"] if item["path"].endswith("protocol/example.py"))
        self.assertEqual(len(record["sha256"]), 64)
        self.assertIn("write_or_mutation", {item["kind"] for item in record["call_sites"]})
        self.assertIn("read_or_request", {item["kind"] for item in record["call_sites"]})
        self.assertEqual(record["transport_calls"], ["open", "read_frame", "write"])
        self.assertTrue(any("0x21" in value for item in record["service_candidates"] for value in item["values_hex"]))
        self.assertTrue(any(frame["prefix_hex"].startswith("21 09") for frame in record["literal_frames"]))
        self.assertFalse(any(frame["prefix_hex"] == "80 F1" for frame in record["literal_frames"]))
        self.assertTrue(record["read_only_or_boundary_guards"])

    def test_parse_error_is_reported_without_importing_source(self):
        root = self.make_repo()
        (root / "guzzionboard" / "broken.py").write_text("def broken(:\n", encoding="utf-8")
        report = ledger.reverse_engineer(root)
        self.assertFalse(report["ok"])
        self.assertTrue(any("AST parse failed" in error for error in report["errors"]))

    def test_cli_writes_once_and_refuses_overwrite(self):
        root = self.make_repo()
        script = Path(__file__).with_name("reverse_engineer_guzzionboard_sources.py")
        output = root.parent / f"{root.name}-ledger.json"
        first = subprocess.run(
            [sys.executable, str(script), str(root), "--output", str(output)],
            check=True,
            capture_output=True,
            text=True,
        )
        self.assertEqual(first.stdout, "")
        self.assertTrue(json.loads(output.read_text(encoding="utf-8"))["ok"])
        second = subprocess.run(
            [sys.executable, str(script), str(root), "--output", str(output)],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(second.returncode, 0)
        self.assertIn("refusing to overwrite", second.stderr)


if __name__ == "__main__":
    unittest.main()
