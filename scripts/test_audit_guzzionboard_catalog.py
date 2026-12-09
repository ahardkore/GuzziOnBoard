#!/usr/bin/env python3
"""Regression tests for the read-only GuzziOnBoard catalog auditor."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


_spec = importlib.util.spec_from_file_location(
    "audit_guzzionboard_catalog", Path(__file__).with_name("audit_guzzionboard_catalog.py")
)
assert _spec is not None and _spec.loader is not None
auditor = importlib.util.module_from_spec(_spec)
sys.modules["audit_guzzionboard_catalog"] = auditor
_spec.loader.exec_module(auditor)


class GuzziOnBoardCatalogAuditTests(unittest.TestCase):
    def make_repo(self) -> Path:
        temporary = Path(self.enterContext(tempfile.TemporaryDirectory()))
        catalog = temporary / "guzzionboard" / "catalog"
        profiles = catalog / "ecus"
        profiles.mkdir(parents=True)
        (temporary / "guzzionboard" / "xdfs" / "alpha").mkdir(parents=True)
        (temporary / "guzzionboard" / "xdfs" / "beta").mkdir(parents=True)

        alpha = {
            "id": "alpha",
            "family": "Synthetic Alpha K-Line",
            "display_name": "Alpha",
            "transport": "kline",
            "confidence": "documented",
            "session": {
                "physical_supported": False,
                "simulator_supported": False,
                "physical_blocked_reason": "fixture only",
            },
            "identification": {"available": False},
            "memory": {"read_supported": False, "write_supported": False},
            "capabilities": ["live"],
            "sources": ["synthetic://alpha"],
        }
        beta = {
            "id": "beta",
            "family": "Synthetic Beta CAN",
            "display_name": "Beta",
            "transport": "can",
            "confidence": "verified-capture",
            "session": {
                "physical_supported": True,
                "physical_evidence_note": "fixture evidence note",
            },
            "identification": {"available": True},
            "memory": {
                "image_size": 16,
                "read_supported": True,
                "write_supported": False,
                "regions": {"flash": {"start": 0, "size": 16}},
            },
            "capabilities": ["identify"],
            "sources": ["synthetic://beta"],
        }
        (profiles / "alpha.json").write_text(json.dumps(alpha), encoding="utf-8")
        (profiles / "beta.json").write_text(json.dumps(beta), encoding="utf-8")
        vehicles = {
            "schema_version": 1,
            "vehicles": [
                {"make": "Alpha Motors", "model": "A1", "ecu": "alpha", "year_from": 2000},
                {"make": "Beta Works", "model": "B1", "ecu": "beta", "year_from": 2001},
            ],
        }
        (catalog / "vehicles.json").write_text(json.dumps(vehicles), encoding="utf-8")
        (temporary / "guzzionboard" / "xdfs" / "alpha" / "A1.xdf").write_text(
            "<xdf />", encoding="utf-8"
        )
        return temporary

    def test_report_covers_profiles_mappings_brands_xdfs_and_hashes(self):
        root = self.make_repo()
        report = auditor.audit_repository(root)
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["counts"]["profiles"], 2)
        self.assertEqual(report["counts"]["vehicle_mappings"], 2)
        self.assertEqual(report["counts"]["brands"], 2)
        self.assertEqual(report["counts"]["xdf_files"], 1)
        self.assertEqual(report["repository"]["git_commit"], None)
        self.assertIn("guzzionboard/catalog/ecus/alpha.json", report["file_receipts"])
        self.assertIn("guzzionboard/xdfs/alpha/A1.xdf", report["file_receipts"])
        alpha = next(profile for profile in report["profiles"] if profile["id"] == "alpha")
        self.assertIn("live_capability_without_physical_support", alpha["gap_codes"])
        beta = next(profile for profile in report["profiles"] if profile["id"] == "beta")
        self.assertIn("missing_explicit_simulator_gate", beta["gap_codes"])
        self.assertIn("complete_read_not_independently_verified", beta["gap_codes"])
        self.assertIn("memory_read_without_declared_capability", beta["gap_codes"])
        self.assertEqual(beta["xdf_count_for_mapped_makes"], 0)
        self.assertTrue(any("simulator_supported" in warning for warning in report["warnings"]))
        self.assertEqual(report["safe_static_gate_candidates"], [
            {
                "profile_id": "beta",
                "path": "session.simulator_supported",
                "value": False,
                "reason": "The pinned profile omits the gate; absence must not be treated as simulator support.",
            }
        ])
        self.assertFalse(report["source_scope"]["execution"])
        self.assertFalse(report["source_scope"]["transport_opened"])
        self.assertFalse(report["source_scope"]["files_modified"])

    def test_structural_errors_and_write_promotion_fail_closed(self):
        root = self.make_repo()
        profile_path = root / "guzzionboard" / "catalog" / "ecus" / "alpha.json"
        profile = json.loads(profile_path.read_text(encoding="utf-8"))
        profile["memory"]["write_supported"] = True
        profile_path.write_text(json.dumps(profile), encoding="utf-8")
        vehicles_path = root / "guzzionboard" / "catalog" / "vehicles.json"
        vehicles = json.loads(vehicles_path.read_text(encoding="utf-8"))
        vehicles["vehicles"].append({"make": "Unknown", "model": "U", "ecu": "missing"})
        vehicles_path.write_text(json.dumps(vehicles), encoding="utf-8")

        report = auditor.audit_repository(root)
        self.assertFalse(report["ok"])
        self.assertTrue(any("memory write support" in error for error in report["errors"]))
        self.assertTrue(any("unknown ECU profile" in error for error in report["errors"]))

    def test_cli_writes_once_and_refuses_overwrite(self):
        root = self.make_repo()
        script = Path(__file__).with_name("audit_guzzionboard_catalog.py")
        output = root / "report.json"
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
