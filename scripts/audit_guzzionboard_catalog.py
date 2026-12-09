#!/usr/bin/env python3
"""Audit a pinned GuzziOnBoard catalog without opening any transport.

This is a read-only, source-tree auditor for a GuzziOnBoard checkout.  It
checks catalog integrity and produces a provenance-bound coverage/gap report
for every ECU profile, vehicle mapping, brand, and bundled XDF directory it
can inspect.  It never imports or executes GuzziOnBoard code, opens a serial or
CAN transport, changes catalog files, or promotes a catalog claim into physical
support.

The report deliberately distinguishes structural errors from unresolved
research gaps.  A clean report means that the catalog is internally coherent;
it does not mean that a family is physically validated, that a memory read is
a complete backup, or that a write is authorized.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
from typing import Any, Iterable

SCHEMA = "guzzionboard-catalog-gap-audit/v1"
MAX_JSON_BYTES = 8 * 1024 * 1024
MAX_PROFILE_COUNT = 2_000
MAX_VEHICLE_COUNT = 100_000
PROFILE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
REQUIRED_PROFILE_KEYS = {
    "id",
    "family",
    "display_name",
    "transport",
    "confidence",
    "session",
    "identification",
    "memory",
    "capabilities",
    "sources",
}
ALLOWED_TRANSPORTS = {"kline", "can", "elm_j1850", "none", "serial", "unknown"}
MAKE_DIRECTORY_ALIASES: dict[str, tuple[str, ...]] = {
    "BMW Motorrad": ("bmw",),
    "GasGas": ("gasgas",),
    "Moto Guzzi": ("moto_guzzi",),
    "Moto Morini": ("morini",),
    "Vespa": ("piaggio",),
}


def _make_directories(make: str) -> tuple[str, ...]:
    return MAKE_DIRECTORY_ALIASES.get(make, (make.lower().replace(" ", "_"),))


def _xdf_count_for_makes(makes: Iterable[str], xdf_by_make: Counter[str]) -> int:
    return sum(
        xdf_by_make.get(directory, 0)
        for make in makes
        for directory in _make_directories(make)
    )


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )


def _canonical_sha256(value: Any) -> str:
    return _sha256(_canonical(value))


def _is_bool(value: Any) -> bool:
    return isinstance(value, bool)


def _git_value(root: Path, *arguments: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", *arguments],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    value = result.stdout.strip()
    return value or None


def _iter_relevant_files(root: Path) -> Iterable[Path]:
    catalog = root / "guzzionboard" / "catalog"
    xdfs = root / "guzzionboard" / "xdfs"
    candidates: list[Path] = []
    if catalog.is_dir():
        candidates.extend(path for path in catalog.rglob("*.json") if path.is_file())
    if xdfs.is_dir():
        candidates.extend(path for path in xdfs.rglob("*") if path.is_file())
    return sorted(set(candidates), key=lambda path: path.relative_to(root).as_posix())


def _file_receipts(root: Path, paths: Iterable[Path]) -> dict[str, dict[str, Any]]:
    receipts: dict[str, dict[str, Any]] = {}
    for path in paths:
        relative = path.relative_to(root).as_posix()
        data = path.read_bytes()
        receipts[relative] = {"bytes": len(data), "sha256": _sha256(data)}
    return receipts


def _tracked_tree_digest(root: Path) -> tuple[str | None, bool | None]:
    """Return a stable digest of tracked paths/content and dirty state when Git exists."""
    tracked = _git_value(root, "ls-files", "-z")
    if tracked is None:
        return None, None
    names = [name for name in tracked.split("\0") if name]
    records: list[dict[str, Any]] = []
    for name in sorted(names):
        path = root / name
        if not path.is_file():
            records.append({"path": name, "missing": True})
            continue
        data = path.read_bytes()
        records.append({"path": name, "bytes": len(data), "sha256": _sha256(data)})
    try:
        status_result = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        clean: bool | None = None
    else:
        clean = status_result.stdout == ""
    return _canonical_sha256(records), clean


def _load_json(path: Path, errors: list[str]) -> Any | None:
    try:
        if path.stat().st_size > MAX_JSON_BYTES:
            errors.append(f"JSON file exceeds {MAX_JSON_BYTES} bytes: {path.name}")
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        errors.append(f"cannot read JSON {path}: {exc}")
        return None


def _source_note(profile: dict[str, Any]) -> str:
    session = profile.get("session")
    if not isinstance(session, dict):
        return ""
    for key in ("physical_evidence_note", "physical_blocked_reason", "note"):
        value = session.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _profile_gap_codes(
    profile: dict[str, Any],
    *,
    vehicle_count: int,
    xdf_count_for_makes: int,
) -> list[str]:
    gaps: list[str] = []
    session = profile.get("session") if isinstance(profile.get("session"), dict) else {}
    identification = (
        profile.get("identification") if isinstance(profile.get("identification"), dict) else {}
    )
    memory = profile.get("memory") if isinstance(profile.get("memory"), dict) else {}
    capabilities = profile.get("capabilities")

    if "simulator_supported" not in session:
        gaps.append("missing_explicit_simulator_gate")
    if session.get("physical_supported") is False and not _source_note(profile):
        gaps.append("missing_physical_boundary_note")
    if session.get("physical_supported") is True and not _source_note(profile):
        gaps.append("physical_support_without_evidence_note")
    if "available" not in identification:
        gaps.append("missing_explicit_identity_gate")
    elif identification.get("available") is not True:
        gaps.append("authenticated_identity_not_admitted")
    if memory.get("read_supported") is not True:
        gaps.append("memory_read_not_admitted")
    else:
        if not isinstance(memory.get("image_size"), int) or memory.get("image_size", 0) <= 0:
            gaps.append("memory_geometry_incomplete")
        if not isinstance(memory.get("regions"), dict) or not memory.get("regions"):
            gaps.append("memory_regions_incomplete")
        if memory.get("complete_read_verified") is not True:
            gaps.append("complete_read_not_independently_verified")
    if memory.get("write_supported") is not False:
        gaps.append("write_gate_is_not_explicitly_false")
    if not isinstance(capabilities, list) or not capabilities:
        gaps.append("no_enabled_diagnostic_capability")
    elif "live" in capabilities and session.get("physical_supported") is not True:
        gaps.append("live_capability_without_physical_support")
    if (
        memory.get("read_supported") is True
        and isinstance(capabilities, list)
        and "memory_read" not in capabilities
    ):
        gaps.append("memory_read_without_declared_capability")
    if vehicle_count == 0:
        gaps.append("no_vehicle_mapping")
    if vehicle_count and xdf_count_for_makes == 0:
        gaps.append("no_bundled_xdf_for_mapped_brand")
    return gaps


def _validate_profile(
    path: Path,
    profile: Any,
    *,
    errors: list[str],
) -> dict[str, Any] | None:
    if not isinstance(profile, dict):
        errors.append(f"profile is not an object: {path.name}")
        return None
    missing = sorted(REQUIRED_PROFILE_KEYS - set(profile))
    if missing:
        errors.append(f"{path.name} is missing required keys: {', '.join(missing)}")
    profile_id = profile.get("id")
    if not isinstance(profile_id, str) or not PROFILE_ID_RE.fullmatch(profile_id):
        errors.append(f"{path.name} has an invalid profile id")
        return None
    if path.stem != profile_id:
        errors.append(f"profile filename/id mismatch: {path.name} declares {profile_id!r}")
    for key in ("family", "display_name", "confidence"):
        if not isinstance(profile.get(key), str) or not profile[key].strip():
            errors.append(f"{profile_id} has an invalid {key}")
    transport = profile.get("transport")
    if not isinstance(transport, str) or transport not in ALLOWED_TRANSPORTS:
        errors.append(f"{profile_id} has an unsupported transport value")
    session = profile.get("session")
    if not isinstance(session, dict):
        errors.append(f"{profile_id} session is not an object")
    elif not _is_bool(session.get("physical_supported")):
        errors.append(f"{profile_id} physical_supported is not an explicit boolean")
    identification = profile.get("identification")
    if not isinstance(identification, dict):
        errors.append(f"{profile_id} identification is not an object")
    memory = profile.get("memory")
    if not isinstance(memory, dict):
        errors.append(f"{profile_id} memory is not an object")
    else:
        for key in ("read_supported", "write_supported"):
            if not _is_bool(memory.get(key)):
                errors.append(f"{profile_id} memory.{key} is not an explicit boolean")
        if memory.get("write_supported") is True:
            errors.append(f"{profile_id} advertises memory write support; physical write remains blocked")
    capabilities = profile.get("capabilities")
    if not isinstance(capabilities, list) or not all(isinstance(item, str) for item in capabilities):
        errors.append(f"{profile_id} capabilities is not a string list")
    sources = profile.get("sources")
    if not isinstance(sources, list) or not sources or not all(
        isinstance(item, str) and item.strip() for item in sources
    ):
        errors.append(f"{profile_id} has no non-empty source list")
    return profile


def audit_repository(root: str | Path) -> dict[str, Any]:
    """Audit one local GuzziOnBoard checkout without importing its modules."""
    repository = Path(root).expanduser()
    errors: list[str] = []
    warnings: list[str] = []
    catalog = repository / "guzzionboard" / "catalog"
    profile_dir = catalog / "ecus"
    vehicles_path = catalog / "vehicles.json"
    if not repository.is_dir():
        return {
            "schema": SCHEMA,
            "ok": False,
            "repository": {"name": repository.name},
            "errors": [f"repository does not exist: {repository}"],
            "warnings": [],
        }
    if not profile_dir.is_dir():
        errors.append("missing guzzionboard/catalog/ecus directory")
    if not vehicles_path.is_file():
        errors.append("missing guzzionboard/catalog/vehicles.json")
    if errors:
        return {
            "schema": SCHEMA,
            "ok": False,
            "repository": {"name": repository.name},
            "errors": errors,
            "warnings": warnings,
        }

    profile_paths = sorted(profile_dir.glob("*.json"))
    if not profile_paths:
        errors.append("catalog contains no ECU profile JSON files")
    if len(profile_paths) > MAX_PROFILE_COUNT:
        errors.append(f"catalog has too many ECU profiles: {len(profile_paths)}")
        profile_paths = profile_paths[:MAX_PROFILE_COUNT]
    raw_profiles: dict[str, dict[str, Any]] = {}
    for path in profile_paths:
        profile = _load_json(path, errors)
        if (profile := _validate_profile(path, profile, errors=errors)) is not None:
            raw_profiles[profile["id"]] = profile

    vehicles = _load_json(vehicles_path, errors)
    if not isinstance(vehicles, dict) or not isinstance(vehicles.get("vehicles"), list):
        errors.append("vehicles.json must contain a vehicles list")
        vehicle_rows: list[Any] = []
    else:
        vehicle_rows = vehicles["vehicles"]
    if len(vehicle_rows) > MAX_VEHICLE_COUNT:
        errors.append(f"vehicle catalog exceeds {MAX_VEHICLE_COUNT} rows")
        vehicle_rows = vehicle_rows[:MAX_VEHICLE_COUNT]

    vehicle_by_profile: dict[str, list[dict[str, Any]]] = defaultdict(list)
    vehicle_errors: list[str] = []
    for index, vehicle in enumerate(vehicle_rows):
        if not isinstance(vehicle, dict):
            vehicle_errors.append(f"vehicle row {index} is not an object")
            continue
        profile_id = vehicle.get("ecu")
        make = vehicle.get("make")
        if not isinstance(profile_id, str) or profile_id not in raw_profiles:
            vehicle_errors.append(f"vehicle row {index} references unknown ECU profile {profile_id!r}")
            continue
        if not isinstance(make, str) or not make.strip():
            vehicle_errors.append(f"vehicle row {index} has no make")
            continue
        vehicle_by_profile[profile_id].append(vehicle)
    errors.extend(vehicle_errors)

    xdf_paths = [
        path
        for path in (repository / "guzzionboard" / "xdfs").rglob("*.xdf")
        if path.is_file()
    ] if (repository / "guzzionboard" / "xdfs").is_dir() else []
    xdf_by_make: Counter[str] = Counter(path.parent.name for path in xdf_paths)
    make_by_profile: dict[str, set[str]] = defaultdict(set)
    for profile_id, rows in vehicle_by_profile.items():
        make_by_profile[profile_id].update(str(row["make"]) for row in rows)

    profiles: list[dict[str, Any]] = []
    for profile_id in sorted(raw_profiles):
        profile = raw_profiles[profile_id]
        rows = vehicle_by_profile.get(profile_id, [])
        makes = sorted(make_by_profile.get(profile_id, set()))
        xdf_count = _xdf_count_for_makes(makes, xdf_by_make)
        gaps = _profile_gap_codes(
            profile,
            vehicle_count=len(rows),
            xdf_count_for_makes=xdf_count,
        )
        session = profile.get("session") if isinstance(profile.get("session"), dict) else {}
        memory = profile.get("memory") if isinstance(profile.get("memory"), dict) else {}
        profiles.append(
            {
                "id": profile_id,
                "family": profile["family"],
                "display_name": profile["display_name"],
                "transport": profile["transport"],
                "confidence": profile["confidence"],
                "mapped_makes": makes,
                "vehicle_count": len(rows),
                "xdf_count_for_mapped_makes": xdf_count,
                "physical_supported": session.get("physical_supported"),
                "simulator_supported": session.get("simulator_supported"),
                "identification_available": (
                    profile.get("identification", {}).get("available")
                    if isinstance(profile.get("identification"), dict)
                    else None
                ),
                "memory_read_supported": memory.get("read_supported"),
                "memory_write_supported": memory.get("write_supported"),
                "capabilities": sorted(profile.get("capabilities", []))
                if isinstance(profile.get("capabilities"), list)
                else [],
                "source_count": len(profile.get("sources", []))
                if isinstance(profile.get("sources"), list)
                else 0,
                "gap_codes": gaps,
                "disposition": "physical-gated"
                if session.get("physical_supported") is True
                else "offline-or-research-only",
            }
        )

    brand_profiles: dict[str, set[str]] = defaultdict(set)
    brand_vehicle_counts: Counter[str] = Counter()
    for profile_id, rows in vehicle_by_profile.items():
        for row in rows:
            make = str(row["make"])
            brand_profiles[make].add(profile_id)
            brand_vehicle_counts[make] += 1
    brands = []
    for make in sorted(brand_profiles):
        profile_ids = sorted(brand_profiles[make])
        brands.append(
            {
                "make": make,
                "profile_count": len(profile_ids),
                "profile_ids": profile_ids,
                "vehicle_count": brand_vehicle_counts[make],
                "xdf_count": _xdf_count_for_makes((make,), xdf_by_make),
                "physical_profile_count": sum(
                    1
                    for profile in profiles
                    if make in profile["mapped_makes"] and profile["physical_supported"] is True
                ),
                "memory_read_profile_count": sum(
                    1
                    for profile in profiles
                    if make in profile["mapped_makes"] and profile["memory_read_supported"] is True
                ),
            }
        )

    relevant_files = list(_iter_relevant_files(repository))
    receipts = _file_receipts(repository, relevant_files)
    tracked_digest, clean = _tracked_tree_digest(repository)
    if clean is False:
        warnings.append("source checkout has uncommitted tracked changes")
    if tracked_digest is None:
        warnings.append("source checkout is not a readable Git worktree")
    missing_simulator_gate = [
        profile["id"] for profile in profiles if "missing_explicit_simulator_gate" in profile["gap_codes"]
    ]
    if missing_simulator_gate:
        warnings.append(
            "profiles omit session.simulator_supported; absence is reported, not promoted: "
            + ", ".join(missing_simulator_gate)
        )

    profile_gap_counts = Counter(
        code for profile in profiles for code in profile.get("gap_codes", [])
    )
    explicit_negative_gate_candidates = [
        {
            "profile_id": profile["id"],
            "path": "session.simulator_supported",
            "value": False,
            "reason": "The pinned profile omits the gate; absence must not be treated as simulator support.",
        }
        for profile in profiles
        if "missing_explicit_simulator_gate" in profile["gap_codes"]
    ] + [
        {
            "profile_id": profile["id"],
            "path": "identification.available",
            "value": False,
            "reason": "The pinned profile omits an identity surface; absence must not be treated as authenticated identity.",
        }
        for profile in profiles
        if "missing_explicit_identity_gate" in profile["gap_codes"]
    ]
    return {
        "schema": SCHEMA,
        "ok": not errors,
        "repository": {
            "name": repository.name,
            "git_commit": _git_value(repository, "rev-parse", "HEAD"),
            "git_worktree_clean": clean,
            "tracked_tree_sha256": tracked_digest,
        },
        "source_scope": {
            "catalog_profiles": "guzzionboard/catalog/ecus/*.json",
            "vehicle_mappings": "guzzionboard/catalog/vehicles.json",
            "xdf_assets": "guzzionboard/xdfs/**/*.xdf",
            "execution": False,
            "transport_opened": False,
            "files_modified": False,
        },
        "counts": {
            "profiles": len(profiles),
            "vehicle_mappings": len(vehicle_rows),
            "brands": len(brands),
            "xdf_files": len(xdf_paths),
            "profile_gap_codes": dict(sorted(profile_gap_counts.items())),
        },
        "brands": brands,
        "profiles": profiles,
        "safe_static_gate_candidates": explicit_negative_gate_candidates,
        "file_receipts": receipts,
        "errors": errors,
        "warnings": warnings,
        "limitations": [
            "A catalog profile is not authenticated ECU identity or exact vehicle fitment.",
            "physical_supported is a catalog claim and does not prove a live session.",
            "memory_read_supported is not proof of a complete, independently verified backup.",
            "XDF presence is not proof that a definition matches an image or is safe to write.",
            "No checksum, signature, SecurityAccess, flash, recovery, serial, or CAN operation is performed.",
            "Missing simulator flags remain unknown in this report; they are never inferred as support.",
        ],
    }


def _write_new(path: Path, text: str) -> None:
    if path.exists():
        raise ValueError(f"refusing to overwrite existing report: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Audit a pinned GuzziOnBoard catalog offline without importing or executing it."
    )
    parser.add_argument("repository", type=Path, help="local GuzziOnBoard checkout")
    parser.add_argument("--output", type=Path, help="write a new JSON report instead of stdout")
    args = parser.parse_args(argv)
    try:
        report = audit_repository(args.repository)
        text = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        if args.output:
            _write_new(args.output.expanduser(), text)
        else:
            sys.stdout.write(text)
        return 0 if report["ok"] else 2
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
