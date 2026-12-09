#!/usr/bin/env python3
"""Regression tests for source/catalog safety reconciliation."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import unittest


_spec = importlib.util.spec_from_file_location(
    "reconcile_guzzionboard_source_catalog",
    Path(__file__).with_name("reconcile_guzzionboard_source_catalog.py"),
)
assert _spec is not None and _spec.loader is not None
reconciler = importlib.util.module_from_spec(_spec)
sys.modules["reconcile_guzzionboard_source_catalog"] = reconciler
_spec.loader.exec_module(reconciler)


class SourceCatalogReconciliationTests(unittest.TestCase):
    def source_report(self) -> dict:
        return {
            "schema": reconciler.SOURCE_SCHEMA,
            "ok": True,
            "repository": {
                "name": "target",
                "git_commit": "abc123",
                "tracked_tree_sha256": "tree",
                "git_worktree_clean": True,
            },
            "counts": {
                "python_files": 3,
                "parseable_files": 3,
                "modules_with_read_or_request_calls": 1,
                "modules_with_write_or_mutation_calls": 1,
                "modules_with_boundary_guards": 1,
                "modules_with_service_or_frame_candidates": 1,
            },
            "files": [
                {
                    "path": "guzzionboard/protocol/example.py",
                    "sha256": "p" * 64,
                    "classes": ["Example"],
                    "functions": ["Example.request"],
                    "transport_calls": ["write"],
                    "call_sites": [
                        {"kind": "read_or_request", "name": "request", "line": 4},
                        {"kind": "write_or_mutation", "name": "write", "line": 5},
                    ],
                    "service_candidates": [{"line": 2}],
                    "literal_frames": [],
                    "read_only_or_boundary_guards": [{"line": 1}],
                },
                {
                    "path": "guzzionboard/other.py",
                    "sha256": "o" * 64,
                    "classes": [],
                    "functions": [],
                    "transport_calls": [],
                    "call_sites": [],
                    "service_candidates": [],
                    "literal_frames": [],
                    "read_only_or_boundary_guards": [],
                },
                {
                    "path": "guzzionboard/transports/example.py",
                    "sha256": "t" * 64,
                    "classes": [],
                    "functions": [],
                    "transport_calls": [],
                    "call_sites": [],
                    "service_candidates": [],
                    "literal_frames": [],
                    "read_only_or_boundary_guards": [],
                },
            ],
        }

    def catalog_report(self) -> dict:
        return {
            "schema": reconciler.CATALOG_SCHEMA,
            "ok": True,
            "repository": {
                "name": "target",
                "git_commit": "abc123",
                "tracked_tree_sha256": "catalog-tree",
                "git_worktree_clean": True,
            },
            "counts": {
                "profiles": 1,
                "vehicle_mappings": 1,
                "brands": 1,
                "xdf_files": 0,
                "profile_gap_codes": {"memory_read_not_admitted": 1},
            },
            "profiles": [
                {
                    "id": "example",
                    "memory_read_supported": False,
                    "memory_write_supported": False,
                    "physical_supported": False,
                }
            ],
            "safe_static_gate_candidates": [
                {"profile_id": "example", "path": "session.simulator_supported", "value": False}
            ],
        }

    def test_reconciliation_keeps_source_surfaces_separate_from_admissions(self):
        report = reconciler.reconcile_reports(self.source_report(), self.catalog_report())
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(report["source"]["protocol_module_count"], 1)
        self.assertEqual(report["source"]["transport_module_count"], 1)
        self.assertEqual(report["source"]["modules_with_write_or_mutation_calls"], 1)
        self.assertEqual(report["catalog"]["memory_write_profile_ids"], [])
        self.assertEqual(report["catalog"]["memory_read_profile_ids"], [])
        self.assertIn("blocked", report["gate_reconciliation"]["host_side_write_surface"]["disposition"])
        self.assertIn("not_promoted", report["gate_reconciliation"]["read_or_request_surface"]["disposition"])
        self.assertEqual(len(report["negative_gate_candidates"]), 1)

    def test_commit_mismatch_fails_closed(self):
        source = self.source_report()
        catalog = self.catalog_report()
        catalog["repository"]["git_commit"] = "different"
        report = reconciler.reconcile_reports(source, catalog)
        self.assertFalse(report["ok"])
        self.assertTrue(any("commit mismatch" in error for error in report["errors"]))


if __name__ == "__main__":
    unittest.main()
