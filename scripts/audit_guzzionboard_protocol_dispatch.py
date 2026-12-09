#!/usr/bin/env python3
"""Audit static catalog-to-diagnostics protocol references in GuzziOnBoard.

This is a bounded source audit, not a protocol validator.  It parses
``guzzionboard/diagnostics.py`` and reads ECU profile JSON documents without
importing or executing the target.  A literal protocol/profile reference is
reported as a navigation fact only; it does not establish ECU identity,
fitment, physical acceptance, or capability safety.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any

SCHEMA = "guzzionboard-protocol-dispatch-audit/v1"
MAX_JSON_BYTES = 8 * 1024 * 1024
MAX_SOURCE_BYTES = 16 * 1024 * 1024


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _canonical_sha256(value: Any) -> str:
    return _sha256(_canonical(value))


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
    return result.stdout.strip() or None


def _tracked_tree_digest(root: Path) -> tuple[str | None, bool | None]:
    tracked = _git_value(root, "ls-files", "-z")
    if tracked is None:
        return None, None
    records: list[dict[str, Any]] = []
    for name in sorted(item for item in tracked.split("\0") if item):
        path = root / name
        if not path.is_file():
            records.append({"path": name, "missing": True})
            continue
        try:
            data = path.read_bytes()
        except OSError:
            records.append({"path": name, "unreadable": True})
            continue
        records.append({"path": name, "bytes": len(data), "sha256": _sha256(data)})
    try:
        status = subprocess.run(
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
        clean = status.stdout == ""
    return _canonical_sha256(records), clean


def _load_json(path: Path) -> Any:
    if path.stat().st_size > MAX_JSON_BYTES:
        raise ValueError(f"JSON file exceeds {MAX_JSON_BYTES} bytes: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _line_text(lines: list[str], line: int) -> str:
    return lines[line - 1].strip()[:240] if 1 <= line <= len(lines) else ""


def _qualified_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _qualified_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return None


def _occurrences(tree: ast.AST, source: str, values: set[str]) -> dict[str, list[dict[str, Any]]]:
    lines = source.splitlines()
    found: dict[str, list[dict[str, Any]]] = {value: [] for value in values}
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value in values:
            line = int(getattr(node, "lineno", 0) or 0)
            found[node.value].append({"line": line, "text": _line_text(lines, line)})
    for value in found:
        found[value] = sorted(found[value], key=lambda item: (item["line"], item["text"]))
    return found


def _imports(tree: ast.AST) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        module = "." * node.level + (node.module or "")
        if not module.startswith(".protocol"):
            continue
        result.append({
            "module": module,
            "names": sorted(alias.name for alias in node.names),
            "line": int(getattr(node, "lineno", 0) or 0),
        })
    return sorted(result, key=lambda item: (item["line"], item["module"]))


def _session_constructors(tree: ast.AST) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = _qualified_name(node.func)
        if not name or not name.rsplit(".", 1)[-1].endswith("Session"):
            continue
        result.append({"name": name, "line": int(getattr(node, "lineno", 0) or 0)})
    unique: dict[tuple[str, int], dict[str, Any]] = {
        (item["name"], item["line"]): item for item in result
    }
    return [unique[key] for key in sorted(unique)]


def _read_profiles(root: Path, errors: list[str]) -> list[dict[str, Any]]:
    directory = root / "guzzionboard" / "catalog" / "ecus"
    if not directory.is_dir():
        errors.append("missing guzzionboard/catalog/ecus directory")
        return []
    profiles: list[dict[str, Any]] = []
    for path in sorted(directory.glob("*.json")):
        try:
            raw = _load_json(path)
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
            errors.append(f"{path.name}: cannot read profile: {exc}")
            continue
        if not isinstance(raw, dict) or not isinstance(raw.get("id"), str):
            errors.append(f"{path.name}: profile is not an object with a string id")
            continue
        session = raw.get("session") if isinstance(raw.get("session"), dict) else {}
        capabilities = raw.get("capabilities") if isinstance(raw.get("capabilities"), list) else []
        profiles.append({
            "id": raw["id"],
            "family": raw.get("family", ""),
            "protocol": session.get("protocol"),
            "physical_supported": session.get("physical_supported"),
            "capabilities": sorted(item for item in capabilities if isinstance(item, str)),
            "path": path.relative_to(root).as_posix(),
            "sha256": _sha256(path.read_bytes()),
        })
    return profiles


def audit_repository(root: str | Path) -> dict[str, Any]:
    """Build a static protocol dispatch audit for a local checkout."""
    repository = Path(root).expanduser()
    errors: list[str] = []
    if not repository.is_dir():
        return {"schema": SCHEMA, "ok": False, "repository": {"name": repository.name}, "errors": [f"repository does not exist: {repository}"], "warnings": []}

    diagnostics_path = repository / "guzzionboard" / "diagnostics.py"
    try:
        data = diagnostics_path.read_bytes()
    except OSError as exc:
        errors.append(f"cannot read diagnostics.py: {exc}")
        data = b""
    if len(data) > MAX_SOURCE_BYTES:
        errors.append(f"diagnostics.py exceeds {MAX_SOURCE_BYTES} bytes")
    try:
        source = data.decode("utf-8")
        tree = ast.parse(source, filename=diagnostics_path.as_posix())
    except (UnicodeDecodeError, SyntaxError) as exc:
        errors.append(f"diagnostics.py AST parse failed: {exc}")
        source = ""
        tree = ast.Module(body=[], type_ignores=[])

    profiles = _read_profiles(repository, errors)
    protocol_values = sorted({
        profile["protocol"]
        for profile in profiles
        if isinstance(profile.get("protocol"), str) and profile["protocol"]
    })
    profile_ids = sorted({profile["id"] for profile in profiles})
    occurrences = _occurrences(tree, source, set(protocol_values) | set(profile_ids))
    protocol_references = {
        value: occurrences.get(value, []) for value in protocol_values
    }
    profile_references = {
        value: occurrences.get(value, []) for value in profile_ids
    }

    profile_results: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    for profile in profiles:
        protocol = profile.get("protocol")
        references = protocol_references.get(protocol, []) if isinstance(protocol, str) else []
        if profile.get("physical_supported") is True and protocol is None:
            disposition = "physical_profile_uses_implicit_or_default_protocol"
            candidates.append({
                "code": "physical_profile_implicit_protocol",
                "profile_id": profile["id"],
                "reason": "physical_supported is true but session.protocol is omitted; the default path must remain explicitly reviewed",
            })
        elif references:
            disposition = "protocol_literal_referenced_in_diagnostics"
        elif profile.get("physical_supported") is True:
            disposition = "physical_profile_without_protocol_literal_reference"
            candidates.append({
                "code": "physical_profile_without_dispatch_reference",
                "profile_id": profile["id"],
                "protocol": protocol,
                "reason": "physical support is advertised but diagnostics.py has no exact protocol literal reference",
            })
        elif "live" in profile.get("capabilities", []):
            disposition = "nonphysical_live_capability_without_protocol_literal_reference"
            candidates.append({
                "code": "nonphysical_live_capability_without_dispatch_reference",
                "profile_id": profile["id"],
                "protocol": protocol,
                "reason": "live is advertised for a nonphysical profile without an exact diagnostics.py protocol literal reference; clarify capture-monitor versus ECU-session semantics",
            })
        else:
            disposition = "not_referenced_in_diagnostics_research_or_catalog_lane"
        profile_results.append({
            **profile,
            "diagnostics_protocol_references": references,
            "disposition": disposition,
        })

    tracked_tree_sha256, worktree_clean = _tracked_tree_digest(repository)
    warnings: list[str] = []
    if worktree_clean is False:
        warnings.append("source checkout has uncommitted tracked changes")
    if candidates:
        warnings.append("dispatch/capability candidates are review queues only; no catalog values were changed")
    return {
        "schema": SCHEMA,
        "ok": not errors,
        "repository": {
            "name": repository.name,
            "git_commit": _git_value(repository, "rev-parse", "HEAD"),
            "git_worktree_clean": worktree_clean,
            "tracked_tree_sha256": tracked_tree_sha256,
        },
        "scope": {
            "ast_only": True,
            "target_code_executed": False,
            "imports_executed": False,
            "transport_opened": False,
            "files_modified": False,
        },
        "inputs": {
            "diagnostics": {
                "path": diagnostics_path.relative_to(repository).as_posix(),
                "bytes": len(data),
                "sha256": _sha256(data),
            },
            "catalog_profile_count": len(profiles),
        },
        "diagnostics": {
            "protocol_imports": _imports(tree),
            "session_constructors": _session_constructors(tree),
            "protocol_literal_references": protocol_references,
            "profile_id_literal_references": profile_references,
        },
        "counts": {
            "profiles": len(profiles),
            "profiles_with_explicit_protocol": sum(profile.get("protocol") is not None for profile in profiles),
            "profiles_with_protocol_literal_reference": sum(
                bool(item["diagnostics_protocol_references"])
                for item in profile_results
                if item.get("protocol") is not None
            ),
            "physical_profiles": sum(profile.get("physical_supported") is True for profile in profiles),
            "physical_profiles_with_implicit_protocol": sum(
                item["disposition"] == "physical_profile_uses_implicit_or_default_protocol"
                for item in profile_results
            ),
            "candidate_count": len(candidates),
        },
        "profiles": profile_results,
        "review_candidates": candidates,
        "errors": errors,
        "warnings": warnings,
        "limitations": [
            "A literal protocol string is a source-navigation fact, not proof that the branch is reachable or safe.",
            "A missing literal reference can indicate a default path, offline decoder, research lane, or an actual catalog/dispatch gap; this audit does not decide which.",
            "A live capability on a nonphysical profile may describe passive capture monitoring rather than an ECU session; it requires maintainer clarification, not automatic removal or promotion.",
            "No ECU identity, fitment, wire capture, physical acceptance, memory geometry, checksum, security, write, or recovery claim is made.",
        ],
    }


def _write_new(path: Path, text: str, *, outside: Path | None = None) -> None:
    if outside is not None:
        try:
            path.expanduser().resolve().relative_to(outside.expanduser().resolve())
        except ValueError:
            pass
        else:
            raise ValueError(f"refusing to write report inside inspected repository: {path}")
    if path.exists():
        raise ValueError(f"refusing to overwrite existing report: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit static GuzziOnBoard catalog-to-diagnostics references.")
    parser.add_argument("repository", type=Path, help="local GuzziOnBoard checkout")
    parser.add_argument("--output", type=Path, help="write a new JSON report instead of stdout")
    args = parser.parse_args(argv)
    try:
        report = audit_repository(args.repository)
        text = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        if args.output:
            _write_new(args.output.expanduser(), text, outside=args.repository)
        else:
            sys.stdout.write(text)
        return 0 if report["ok"] else 2
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
