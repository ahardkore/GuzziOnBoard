#!/usr/bin/env python3
"""Build a privacy-conscious, research-only Harley evidence manifest.

This tool combines bounded observations from local Delphi image candidates and
passive J1850 text logs. It hashes each artifact, preserves the source
inspector/analyzer observations, and leaves target, map, checksum, and device
readiness gates explicitly unknown. It never opens a transport, transmits a
frame, derives a key, edits an image, or writes to an input artifact.

Local paths are omitted from the manifest by default. Use --include-paths only
when the resulting manifest is being kept with the private evidence.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import sys
from types import ModuleType
from typing import Any

MAX_ARTIFACTS = 32


SCRIPT_DIR = Path(__file__).resolve().parent


def _load_helper(filename: str, module_name: str) -> ModuleType:
    """Load a sibling research helper without making scripts a package."""
    spec = importlib.util.spec_from_file_location(module_name, SCRIPT_DIR / filename)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"unable to load research helper: {filename}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_INSPECTOR = _load_helper("inspect_harley_delphi.py", "harley_delphi_manifest_inspector")
_ANALYZER = _load_helper("analyze_harley_j1850.py", "harley_j1850_manifest_analyzer")


def _resolved_file(path: str | Path) -> Path:
    resolved = Path(path).expanduser().resolve(strict=True)
    if not resolved.is_file():
        raise ValueError(f"not a regular file: {resolved}")
    return resolved


def _safe_inspection(report: dict[str, Any]) -> dict[str, Any]:
    """Remove the local path while retaining bounded non-sensitive observations."""
    return {key: value for key, value in report.items() if key != "input_path"}


def _safe_analysis(report: dict[str, Any]) -> dict[str, Any]:
    """Remove path and raw-frame fields from the passive analysis result."""
    return {key: value for key, value in report.items() if key != "input_path"}


def _artifact(
    role: str,
    ordinal: int,
    path: str | Path,
    *,
    include_paths: bool,
) -> dict[str, Any]:
    resolved = _resolved_file(path)
    if role == "image":
        report = _INSPECTOR.inspect_file(resolved)
        observation = _safe_inspection(report)
    elif role == "capture":
        report = _ANALYZER.analyze_file(resolved)
        observation = _safe_analysis(report)
    else:
        raise ValueError(f"unsupported artifact role: {role}")

    result: dict[str, Any] = {
        "artifact_id": f"{role}-{ordinal:02d}",
        "role": role,
        "size": report["size"],
        "sha256": report["sha256"],
        "observation": observation,
    }
    if include_paths:
        result["file_name"] = resolved.name
        result["local_path"] = str(resolved)
    return result


GATE_NAMES = (
    "exact_target_tuple",
    "map_definition_fit",
    "map_coordinates_validated",
    "independent_image_or_controlled_pair",
    "reserved_metadata_regions_identified",
    "offline_change_manifest_ready",
    "checksum_or_signature_coverage",
    "positive_negative_integrity_fixtures",
    "authorized_hardware",
    "read_backup_behavior",
    "authorization_behavior_without_bypass",
    "stable_power_and_retry_requirements",
    "cancellation_and_cleanup",
    "power_loss_recovery",
    "maintainer_scope_decision",
)


def build_manifest(
    *,
    images: list[str | Path] | None = None,
    captures: list[str | Path] | None = None,
    include_paths: bool = False,
    generated_at: str | None = None,
) -> dict[str, Any]:
    """Build a manifest from local artifacts without modifying any input."""
    image_paths = list(images or [])
    capture_paths = list(captures or [])
    if not image_paths and not capture_paths:
        raise ValueError("at least one --image or --capture is required")
    if len(image_paths) + len(capture_paths) > MAX_ARTIFACTS:
        raise ValueError(f"at most {MAX_ARTIFACTS} artifacts may be included")

    artifacts: list[dict[str, Any]] = []
    for index, path in enumerate(image_paths, start=1):
        artifacts.append(
            _artifact("image", index, path, include_paths=include_paths)
        )
    for index, path in enumerate(capture_paths, start=1):
        artifacts.append(
            _artifact("capture", index, path, include_paths=include_paths)
        )

    timestamp = generated_at or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    return {
        "kind": "harley-evidence-manifest",
        "schema_version": 1,
        "generated_at_utc": timestamp,
        "research_only": True,
        "scope": {
            "static_image_inspection": "allowed",
            "passive_log_analysis": "allowed",
            "offline_map_editing": "blocked",
            "ecu_read_backup": "blocked",
            "ecu_write_flash": "blocked_and_absent",
            "security_access": "blocked_and_absent",
            "checksum_repair": "blocked_and_absent",
            "recovery_operation": "blocked_and_absent",
        },
        "artifacts": artifacts,
        "evidence_gates": {name: "unknown" for name in GATE_NAMES},
        "unknowns": [
            "Artifact hashes establish byte identity for these files only; they do not establish ECU fitment.",
            "A Delphi marker, file size, candidate coordinate, or frame CRC does not identify a calibration family.",
            "Passive diagnostic observations do not establish a calibration read/write protocol or authorization.",
            "No map definition, checksum/signature specification, or recovery procedure is asserted.",
            "No ECU connection, transport, security access, mutation, or flash operation is performed.",
        ],
        "disposition": {
            "status": "static_and_passive_review_only",
            "next_required_state": "exact_target_intake_with_lawfully_owned_evidence",
        },
    }


def _write_new_json(path: str | Path, value: dict[str, Any]) -> None:
    """Create a new manifest without replacing an existing file."""
    destination = Path(path).expanduser().resolve()
    destination.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(value, indent=2, sort_keys=True) + "\n"
    try:
        with destination.open("x", encoding="utf-8") as stream:
            stream.write(encoded)
    except FileExistsError as exc:
        raise ValueError(f"refusing to overwrite existing manifest: {destination}") from exc


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build a privacy-conscious Harley static/passive evidence manifest."
    )
    parser.add_argument(
        "--image",
        action="append",
        default=[],
        metavar="PATH",
        help="local Delphi image/dump candidate; may be repeated",
    )
    parser.add_argument(
        "--capture",
        action="append",
        default=[],
        metavar="PATH",
        help="local passive J1850 text capture; may be repeated",
    )
    parser.add_argument(
        "--include-paths",
        action="store_true",
        help="include resolved local paths; use only for private manifests",
    )
    parser.add_argument(
        "--output",
        metavar="PATH",
        help="create a new JSON manifest instead of writing JSON to stdout",
    )
    args = parser.parse_args(argv)

    try:
        manifest = build_manifest(
            images=args.image,
            captures=args.capture,
            include_paths=args.include_paths,
        )
        encoded = json.dumps(manifest, indent=2, sort_keys=True) + "\n"
        if args.output:
            _write_new_json(args.output, manifest)
        else:
            sys.stdout.write(encoded)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
