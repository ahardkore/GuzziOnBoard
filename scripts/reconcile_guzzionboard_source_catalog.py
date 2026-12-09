#!/usr/bin/env python3
"""Reconcile static GuzziOnBoard source evidence with catalog safety gates.

This report joins two already-produced, source-scoped JSON ledgers.  It does
not import the target package, execute target code, inspect a live adapter, or
turn a source call site into a catalog capability.  The source ledger is
static AST evidence; the catalog audit is structural metadata evidence.  Their
intersection is deliberately conservative.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

SCHEMA = "guzzionboard-source-catalog-reconciliation/v1"
SOURCE_SCHEMA = "guzzionboard-static-source-ledger/v1"
CATALOG_SCHEMA = "guzzionboard-catalog-gap-audit/v1"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_report(path: Path, expected_schema: str) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"report is not an object: {path}")
    if value.get("schema") != expected_schema:
        raise ValueError(
            f"unexpected report schema for {path}: {value.get('schema')!r}; expected {expected_schema!r}"
        )
    return value


def _module_record(record: dict[str, Any], *, role: str) -> dict[str, Any]:
    call_sites = record.get("call_sites", [])
    write_names = sorted({site["name"] for site in call_sites if site.get("kind") == "write_or_mutation"})
    read_names = sorted({site["name"] for site in call_sites if site.get("kind") == "read_or_request"})
    return {
        "path": record.get("path"),
        "sha256": record.get("sha256"),
        "role": role,
        "classes": record.get("classes", []),
        "functions": record.get("functions", []),
        "transport_calls": record.get("transport_calls", []),
        "read_call_names": read_names,
        "write_call_names": write_names,
        "service_candidate_count": len(record.get("service_candidates", [])),
        "literal_frame_count": len(record.get("literal_frames", [])),
        "boundary_guard_count": len(record.get("read_only_or_boundary_guards", [])),
    }


def _record_role(path: str) -> str:
    if path.startswith("guzzionboard/protocol/"):
        return "protocol"
    if path.startswith("guzzionboard/transports/"):
        return "transport"
    return "application"


def _source_records(source: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        record
        for record in source.get("files", [])
        if isinstance(record, dict)
        and isinstance(record.get("path"), str)
        and not record.get("error")
        and str(record["path"]).endswith(".py")
    ]


def _source_modules(source: dict[str, Any]) -> list[dict[str, Any]]:
    modules: list[dict[str, Any]] = []
    for record in _source_records(source):
        path = record.get("path")
        if not isinstance(path, str) or record.get("error") or not path.endswith(".py"):
            continue
        if not (path.startswith("guzzionboard/protocol/") or path.startswith("guzzionboard/transports/")):
            continue
        role = _record_role(path)
        if path.rsplit("/", 1)[-1] == "__init__.py":
            continue
        modules.append(_module_record(record, role=role))
    return sorted(modules, key=lambda item: item["path"])


def _surface_modules(
    records: list[dict[str, Any]],
    predicate: Any,
) -> list[dict[str, Any]]:
    return [
        _module_record(record, role=_record_role(str(record["path"])))
        for record in sorted(records, key=lambda item: str(item["path"]))
        if predicate(record)
    ]


def reconcile_reports(
    source: dict[str, Any],
    catalog: dict[str, Any],
    *,
    source_report_sha256: str | None = None,
    catalog_report_sha256: str | None = None,
) -> dict[str, Any]:
    source_repository = source.get("repository") if isinstance(source.get("repository"), dict) else {}
    catalog_repository = catalog.get("repository") if isinstance(catalog.get("repository"), dict) else {}
    source_commit = source_repository.get("git_commit")
    catalog_commit = catalog_repository.get("git_commit")
    errors: list[str] = []
    warnings: list[str] = []
    if source.get("ok") is not True:
        errors.append("source ledger is not clean")
    if catalog.get("ok") is not True:
        errors.append("catalog audit is not clean")
    if source_commit and catalog_commit and source_commit != catalog_commit:
        errors.append(f"source/catalog commit mismatch: {source_commit} != {catalog_commit}")
    if not source_commit or not catalog_commit:
        warnings.append("one or both reports lack a Git commit; provenance is incomplete")

    source_counts = source.get("counts") if isinstance(source.get("counts"), dict) else {}
    catalog_counts = catalog.get("counts") if isinstance(catalog.get("counts"), dict) else {}
    profiles = [profile for profile in catalog.get("profiles", []) if isinstance(profile, dict)]
    memory_read_profiles = [profile for profile in profiles if profile.get("memory_read_supported") is True]
    memory_write_profiles = [profile for profile in profiles if profile.get("memory_write_supported") is True]
    physical_profiles = [profile for profile in profiles if profile.get("physical_supported") is True]
    source_records = _source_records(source)
    source_modules = _source_modules(source)
    protocol_modules = [module for module in source_modules if module["role"] == "protocol"]
    transport_modules = [module for module in source_modules if module["role"] == "transport"]
    source_write_modules = _surface_modules(
        source_records,
        lambda record: any(site.get("kind") == "write_or_mutation" for site in record.get("call_sites", [])),
    )
    source_read_modules = _surface_modules(
        source_records,
        lambda record: any(site.get("kind") == "read_or_request" for site in record.get("call_sites", [])),
    )
    source_guard_modules = _surface_modules(
        source_records,
        lambda record: bool(record.get("read_only_or_boundary_guards")),
    )
    source_candidate_modules = _surface_modules(
        source_records,
        lambda record: bool(record.get("service_candidates") or record.get("literal_frames")),
    )

    if source_write_modules and memory_write_profiles:
        warnings.append("source write surfaces and catalog write admissions both exist; review each gate")
    if source_write_modules and not memory_write_profiles:
        warnings.append("source write call sites remain host-side candidates; no catalog memory write is admitted")
    if source_read_modules and not memory_read_profiles:
        warnings.append("source read/request call sites do not by themselves admit a memory read")

    gap_counts = catalog_counts.get("profile_gap_codes", {})
    negative_candidates = catalog.get("safe_static_gate_candidates", [])
    return {
        "schema": SCHEMA,
        "ok": not errors,
        "inputs": {
            "source_report_sha256": source_report_sha256,
            "catalog_report_sha256": catalog_report_sha256,
            "source_report_schema": SOURCE_SCHEMA,
            "catalog_report_schema": CATALOG_SCHEMA,
        },
        "repository": {
            "name": source_repository.get("name") or catalog_repository.get("name"),
            "git_commit": source_commit or catalog_commit,
            "source_tracked_tree_sha256": source_repository.get("tracked_tree_sha256"),
            "source_git_worktree_clean": source_repository.get("git_worktree_clean"),
            "catalog_tracked_tree_sha256": catalog_repository.get("tracked_tree_sha256"),
            "catalog_git_worktree_clean": catalog_repository.get("git_worktree_clean"),
        },
        "catalog": {
            "counts": catalog_counts,
            "memory_read_profile_ids": sorted(profile.get("id") for profile in memory_read_profiles),
            "memory_write_profile_ids": sorted(profile.get("id") for profile in memory_write_profiles),
            "physical_profile_ids": sorted(profile.get("id") for profile in physical_profiles),
            "safe_static_gate_candidate_count": len(negative_candidates),
            "profile_gap_counts": gap_counts,
        },
        "source": {
            "counts": source_counts,
            "protocol_module_count": len(protocol_modules),
            "transport_module_count": len(transport_modules),
            "modules_with_read_or_request_calls": len(source_read_modules),
            "modules_with_write_or_mutation_calls": len(source_write_modules),
            "modules_with_boundary_guards": len(source_guard_modules),
            "modules_with_service_or_frame_candidates": len(source_candidate_modules),
            "protocol_modules": protocol_modules,
            "transport_modules": transport_modules,
            "write_surface_modules": source_write_modules,
            "read_surface_modules": source_read_modules,
            "boundary_guard_modules": source_guard_modules,
            "service_or_frame_candidate_modules": source_candidate_modules,
        },
        "gate_reconciliation": {
            "host_side_write_surface": {
                "source_module_count": len(source_write_modules),
                "catalog_memory_write_profile_count": len(memory_write_profiles),
                "disposition": "blocked: static write call sites are not ECU authorization or acceptance evidence",
            },
            "read_or_request_surface": {
                "source_module_count": len(source_read_modules),
                "catalog_memory_read_profile_count": len(memory_read_profiles),
                "disposition": "not_promoted: generic/request reads are not complete memory geometry or backup proof",
            },
            "literal_service_and_frame_surface": {
                "source_module_count": len(source_candidate_modules),
                "disposition": "candidate_only: service/frame literals require family-specific identity, capture, and validation",
            },
            "read_only_and_boundary_guards": {
                "source_module_count": len(source_guard_modules),
                "disposition": "retained_as_boundary_evidence: guard text does not prove every caller is safe",
            },
        },
        "negative_gate_candidates": negative_candidates,
        "errors": errors,
        "warnings": warnings,
        "limitations": [
            "A source call site is not proof that a request was transmitted, accepted, safe, or applicable to a vehicle.",
            "A literal service/frame candidate is not a protocol definition, ECU identity, fitment, or wire capture.",
            "A catalog physical flag is not a live validation result; memory-read flags are not complete-backup proof.",
            "No positive protocol, capability, catalog, memory, checksum, security, write, or recovery gate is inferred by this join.",
            "The negative-gate candidates remain proposals from the catalog audit and are not applied here.",
            "Source modules can be generic, offline, simulator, UI, file, or transport code; module counts are not family coverage counts.",
        ],
    }


def _write_new(path: Path, text: str) -> None:
    if path.exists():
        raise ValueError(f"refusing to overwrite existing report: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Reconcile static GuzziOnBoard source evidence with a catalog audit."
    )
    parser.add_argument("source_ledger", type=Path, help="JSON from reverse_engineer_guzzionboard_sources.py")
    parser.add_argument("catalog_audit", type=Path, help="JSON from audit_guzzionboard_catalog.py")
    parser.add_argument("--output", type=Path, help="write a new JSON reconciliation report")
    args = parser.parse_args(argv)
    try:
        source = _load_report(args.source_ledger, SOURCE_SCHEMA)
        catalog = _load_report(args.catalog_audit, CATALOG_SCHEMA)
        report = reconcile_reports(
            source,
            catalog,
            source_report_sha256=_sha256_file(args.source_ledger),
            catalog_report_sha256=_sha256_file(args.catalog_audit),
        )
        text = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        if args.output:
            _write_new(args.output.expanduser(), text)
        else:
            sys.stdout.write(text)
        return 0 if report["ok"] else 2
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
