#!/usr/bin/env python3
"""Regression tests for the static protocol-dispatch audit."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


_spec = importlib.util.spec_from_file_location(
    "audit_guzzionboard_protocol_dispatch",
    Path(__file__).with_name("audit_guzzionboard_protocol_dispatch.py"),
)
assert _spec is not None and _spec.loader is not None
auditor = importlib.util.module_from_spec(_spec)
sys.modules["audit_guzzionboard_protocol_dispatch"] = auditor
_spec.loader.exec_module(auditor)


class ProtocolDispatchAuditTests(unittest.TestCase):
    def make_repo(self) -> Path:
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        profiles = root / "guzzionboard" / "catalog" / "ecus"
        profiles.mkdir(parents=True)
        (root / "guzzionboard" / "diagnostics.py").write_text(
            """
from .protocol.example import ExampleSession
MARKER = "/tmp/dispatch-audit-must-not-execute"

def connect(profile):
    if profile.session.get("protocol") == "known-protocol":
        return ExampleSession()
    open(MARKER, "w").write("executed")
""",
            encoding="utf-8",
        )
        profiles_data = [
            {
                "id": "known",
                "family": "Known",
                "session": {"physical_supported": True, "protocol": "known-protocol"},
                "capabilities": ["live"],
            },
            {
                "id": "implicit",
                "family": "Implicit",
                "session": {"physical_supported": True},
                "capabilities": ["live"],
            },
            {
                "id": "broadcast",
                "family": "Broadcast",
                "session": {"physical_supported": False, "protocol": "broadcast-protocol"},
                "capabilities": ["live"],
            },
            {
                "id": "missing",
                "family": "Missing",
                "session": {"physical_supported": True, "protocol": "missing-protocol"},
                "capabilities": [],
            },
        ]
        for profile in profiles_data:
            (profiles / f"{profile['id']}.json").write_text(json.dumps(profile), encoding="utf-8")
        return root

    def test_reports_references_and_keeps_candidates_non_authoritative(self):
        root = self.make_repo()
        report = auditor.audit_repository(root)
        self.assertTrue(report["ok"], report["errors"])
        self.assertTrue(report["scope"]["ast_only"])
        self.assertFalse(report["scope"]["target_code_executed"])
        self.assertFalse(Path("/tmp/dispatch-audit-must-not-execute").exists())
        self.assertEqual(report["counts"]["profiles"], 4)
        self.assertEqual(report["counts"]["profiles_with_protocol_literal_reference"], 1)
        codes = {(item["code"], item["profile_id"]) for item in report["review_candidates"]}
        self.assertIn(("physical_profile_implicit_protocol", "implicit"), codes)
        self.assertIn(("nonphysical_live_capability_without_dispatch_reference", "broadcast"), codes)
        self.assertIn(("physical_profile_without_dispatch_reference", "missing"), codes)
        known = next(item for item in report["profiles"] if item["id"] == "known")
        self.assertEqual(known["disposition"], "protocol_literal_referenced_in_diagnostics")
        self.assertTrue(report["diagnostics"]["protocol_imports"])
        self.assertTrue(report["diagnostics"]["session_constructors"])

    def test_parse_error_is_reported_without_execution(self):
        root = self.make_repo()
        (root / "guzzionboard" / "diagnostics.py").write_text("def broken(:\n", encoding="utf-8")
        report = auditor.audit_repository(root)
        self.assertFalse(report["ok"])
        self.assertTrue(any("AST parse failed" in error for error in report["errors"]))

    def test_cli_writes_once_and_refuses_overwrite(self):
        root = self.make_repo()
        output = root.parent / f"{root.name}-dispatch.json"
        script = Path(__file__).with_name("audit_guzzionboard_protocol_dispatch.py")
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
