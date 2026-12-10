#!/usr/bin/env python3
"""Extract static, source-attributed evidence from a GuzziOnBoard checkout.

This tool is a safe reverse-engineering aid.  It parses Python with ``ast``
and records hashes, declarations, literal service/frame candidates, and
side-effect call sites.  It never imports the target package, executes its
code, resolves network references, opens a serial/CAN transport, or treats a
static candidate as validated ECU behavior.

The output is intentionally a ledger of facts to verify next.  In particular,
a ``write`` call in source proves only that a host-side write surface exists;
a read-only guard, missing test, or catalog gate must not be weakened by this
report.
"""

from __future__ import annotations

import argparse
import ast
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any

SCHEMA = "guzzionboard-static-source-ledger/v1"
MAX_SOURCE_BYTES = 16 * 1024 * 1024
MAX_PYTHON_FILES = 5_000
MAX_LITERAL_BYTES = 64
MAX_EXAMPLES_PER_FILE = 100
WRITE_CALL_NAMES = {
    "write",
    "writeline",
    "send",
    "sendall",
    "transmit",
    "erase",
    "program",
    "flash",
    "request_download",
    "transfer_data",
    "write_memory",
    "clear_dtcs",
    "start_routine",
    "io_control",
}
READ_CALL_NAMES = {"read", "readline", "recv", "receive", "read_frame", "request"}
TRANSPORT_CALL_NAMES = {"serial", "serialexception", "connect", "open", "send", "recv", "read_frame", "write"}
SYMBOL_HINTS = (
    "service",
    "opcode",
    "request",
    "response",
    "session",
    "subfunction",
    "local_id",
    "identifier",
    "address",
    "target",
    "source",
    "tx",
    "rx",
    "ecu",
    "tester",
    "pid",
    "length",
    "width",
    "size",
    "baud",
    "bitrate",
    "timeout",
    "format",
)
GUARD_TERMS = (
    "read-only",
    "read only",
    "refuses",
    "blocked",
    "not implemented",
    "never authorizes",
    "synthetic",
    "unverified",
    "not tested",
)
HEX_TOKEN_RE = re.compile(r"^[0-9a-fA-F]+$")


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _call_name(node: ast.Call) -> str:
    function = node.func
    if isinstance(function, ast.Name):
        return function.id
    if isinstance(function, ast.Attribute):
        return function.attr
    return "<dynamic>"


def _qualified_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _qualified_name(node.value)
        return f"{parent}.{node.attr}" if parent else node.attr
    return None


def _target_names(node: ast.AST) -> list[str]:
    if isinstance(node, ast.Name):
        return [node.id]
    if isinstance(node, (ast.Tuple, ast.List)):
        names: list[str] = []
        for element in node.elts:
            names.extend(_target_names(element))
        return names
    return []


def _literal_ints(node: ast.AST) -> list[int]:
    return [
        child.value
        for child in ast.walk(node)
        if isinstance(child, ast.Constant)
        and isinstance(child.value, int)
        and not isinstance(child.value, bool)
        and 0 <= child.value <= 0xFF
    ]


def _hex_literal(node: ast.AST) -> bytes | None:
    if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
        return None
    compact = re.sub(r"[\s:_,-]+", "", node.value)
    if not compact or len(compact) % 2 or len(compact) > MAX_LITERAL_BYTES * 2:
        return None
    if not HEX_TOKEN_RE.fullmatch(compact):
        return None
    try:
        return bytes.fromhex(compact)
    except ValueError:
        return None


def _literal_byte_sequence(node: ast.AST) -> bytes | None:
    """Return bytes only for a fully literal list/tuple, never a partial payload."""
    if not isinstance(node, (ast.List, ast.Tuple)) or not node.elts:
        return None
    if len(node.elts) > MAX_LITERAL_BYTES:
        return None
    values: list[int] = []
    for element in node.elts:
        if (
            not isinstance(element, ast.Constant)
            or isinstance(element.value, bool)
            or not isinstance(element.value, int)
            or not 0 <= element.value <= 0xFF
        ):
            return None
        values.append(element.value)
    return bytes(values)


def _line_number(source: str, node: ast.AST) -> int:
    return int(getattr(node, "lineno", 0) or 0)


def _line_text(lines: list[str], line_number: int) -> str:
    if 1 <= line_number <= len(lines):
        return lines[line_number - 1].strip()[:240]
    return ""


def _walk_qualified_definitions(tree: ast.AST) -> tuple[list[str], list[str]]:
    functions: list[str] = []
    classes: list[str] = []

    def visit(node: ast.AST, prefix: str = "") -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                qualified = f"{prefix}.{child.name}" if prefix else child.name
                classes.append(qualified)
                visit(child, qualified)
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qualified = f"{prefix}.{child.name}" if prefix else child.name
                functions.append(qualified)
                visit(child, qualified)
            else:
                visit(child, prefix)

    visit(tree)
    return sorted(classes), sorted(functions)


def _source_file_record(path: Path, root: Path) -> dict[str, Any]:
    relative = path.relative_to(root).as_posix()
    try:
        data = path.read_bytes()
    except OSError as exc:
        return {"path": relative, "error": f"read failed: {exc}"}
    record: dict[str, Any] = {"path": relative, "bytes": len(data), "sha256": _sha256(data)}
    if len(data) > MAX_SOURCE_BYTES:
        record["error"] = f"source exceeds {MAX_SOURCE_BYTES} bytes"
        return record
    try:
        source = data.decode("utf-8")
    except UnicodeDecodeError as exc:
        record["error"] = f"source is not UTF-8: {exc}"
        return record
    lines = source.splitlines()
    try:
        tree = ast.parse(source, filename=relative)
    except SyntaxError as exc:
        record["error"] = f"AST parse failed: {exc.msg} at line {exc.lineno}"
        return record

    classes, functions = _walk_qualified_definitions(tree)
    call_sites: list[dict[str, Any]] = []
    service_candidates: list[dict[str, Any]] = []
    literal_frames: list[dict[str, Any]] = []
    guards: list[dict[str, Any]] = []
    transport_calls: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = _call_name(node)
            lowered = name.lower()
            if lowered in WRITE_CALL_NAMES:
                call_sites.append({"kind": "write_or_mutation", "name": name, "line": _line_number(source, node), "text": _line_text(lines, _line_number(source, node))})
            elif lowered in READ_CALL_NAMES:
                call_sites.append({"kind": "read_or_request", "name": name, "line": _line_number(source, node), "text": _line_text(lines, _line_number(source, node))})
            if lowered in TRANSPORT_CALL_NAMES:
                transport_calls.add(name)
            if isinstance(node.func, ast.Attribute) and node.func.attr == "fromhex" and node.args:
                payload = _hex_literal(node.args[0])
                if payload is not None:
                    literal_frames.append({
                        "line": _line_number(source, node),
                        "length": len(payload),
                        "prefix_hex": payload[:16].hex(" ").upper(),
                        "sha256": _sha256(payload),
                    })
            if isinstance(node.func, ast.Name) and node.func.id == "bytes" and node.args:
                payload = _literal_byte_sequence(node.args[0])
                if payload is not None:
                    literal_frames.append({
                        "line": _line_number(source, node),
                        "length": len(payload),
                        "prefix_hex": payload[:16].hex(" ").upper(),
                        "sha256": _sha256(payload),
                    })
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = []
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    targets.extend(_target_names(target))
                value = node.value
            else:
                targets.extend(_target_names(node.target))
                value = node.value
            if not targets or value is None:
                continue
            relevant = any(any(hint in target.lower() for hint in SYMBOL_HINTS) for target in targets)
            if relevant:
                values = sorted(set(_literal_ints(value)))
                if values:
                    service_candidates.append({
                        "symbols": sorted(targets),
                        "line": _line_number(source, node),
                        "values_hex": [f"0x{value:02X}" for value in values],
                    })
        elif isinstance(node, ast.Constant) and isinstance(node.value, bytes):
            payload = bytes(node.value)
            if 0 < len(payload) <= MAX_LITERAL_BYTES:
                literal_frames.append({
                    "line": _line_number(source, node),
                    "length": len(payload),
                    "prefix_hex": payload[:16].hex(" ").upper(),
                    "sha256": _sha256(payload),
                })
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            lowered = node.value.lower()
            matched = [term for term in GUARD_TERMS if term in lowered]
            if matched:
                guards.append({
                    "line": _line_number(source, node),
                    "terms": matched,
                    "text_sha256": _sha256(node.value.encode("utf-8")),
                    "preview": " ".join(node.value.split())[:240],
                })

    def unique_records(records: list[dict[str, Any]], keys: tuple[str, ...]) -> list[dict[str, Any]]:
        seen: set[tuple[Any, ...]] = set()
        result: list[dict[str, Any]] = []
        for record in sorted(records, key=lambda item: (int(item.get("line", 0)), str(item))):
            key = tuple(record.get(name) if not isinstance(record.get(name), list) else tuple(record[name]) for name in keys)
            if key not in seen:
                seen.add(key)
                result.append(record)
        return result[:MAX_EXAMPLES_PER_FILE]

    record.update({
        "classes": classes,
        "functions": functions,
        "transport_calls": sorted(transport_calls),
        "call_sites": unique_records(call_sites, ("kind", "name", "line")),
        "service_candidates": unique_records(service_candidates, ("symbols", "line")),
        "literal_frames": unique_records(literal_frames, ("line", "length", "sha256")),
        "read_only_or_boundary_guards": unique_records(guards, ("line", "text_sha256")),
    })
    return record


def _python_paths(root: Path) -> list[Path]:
    package = root / "guzzionboard"
    if not package.is_dir():
        return []
    paths = [path for path in package.rglob("*.py") if path.is_file() and "__pycache__" not in path.parts]
    return sorted(paths, key=lambda path: path.relative_to(root).as_posix())


def reverse_engineer(root: str | Path) -> dict[str, Any]:
    """Build a static evidence ledger for a local source checkout."""
    repository = Path(root).expanduser()
    if not repository.is_dir():
        return {"schema": SCHEMA, "ok": False, "repository": {"name": repository.name}, "errors": [f"repository does not exist: {repository}"], "files": []}
    paths = _python_paths(repository)
    errors: list[str] = []
    if not paths:
        errors.append("missing guzzionboard Python source tree")
    if len(paths) > MAX_PYTHON_FILES:
        errors.append(f"source tree exceeds {MAX_PYTHON_FILES} Python files")
        paths = paths[:MAX_PYTHON_FILES]
    files = [_source_file_record(path, repository) for path in paths]
    for record in files:
        if record.get("error"):
            errors.append(f"{record['path']}: {record['error']}")

    parseable = [record for record in files if not record.get("error")]
    parse_errors = sum(
        1 for record in files if str(record.get("error", "")).startswith("AST parse failed:")
    )
    write_modules = [record for record in parseable if any(site["kind"] == "write_or_mutation" for site in record.get("call_sites", []))]
    read_modules = [record for record in parseable if any(site["kind"] == "read_or_request" for site in record.get("call_sites", []))]
    guard_modules = [record for record in parseable if record.get("read_only_or_boundary_guards")]
    service_modules = [record for record in parseable if record.get("service_candidates") or record.get("literal_frames")]
    call_counter = Counter(
        site["name"]
        for record in parseable
        for site in record.get("call_sites", [])
        if site["kind"] == "write_or_mutation"
    )
    tracked_tree_sha256, worktree_clean = _tracked_tree_digest(repository)
    return {
        "schema": SCHEMA,
        "ok": not errors,
        "repository": {
            "name": repository.name,
            "source_root": "guzzionboard",
            "git_commit": _git_value(repository, "rev-parse", "HEAD"),
            "git_worktree_clean": worktree_clean,
            "tracked_tree_sha256": tracked_tree_sha256,
        },
        "scope": {
            "ast_only": True,
            "imports_executed": False,
            "target_code_executed": False,
            "network_access": False,
            "transport_opened": False,
            "files_modified": False,
        },
        "counts": {
            "python_files": len(files),
            "parseable_files": len(parseable),
            "parse_errors": parse_errors,
            "file_errors": len(files) - len(parseable),
            "modules_with_write_or_mutation_calls": len(write_modules),
            "modules_with_read_or_request_calls": len(read_modules),
            "modules_with_boundary_guards": len(guard_modules),
            "modules_with_service_or_frame_candidates": len(service_modules),
            "write_call_names": dict(sorted(call_counter.items())),
        },
        "files": files,
        "errors": errors,
        "limitations": [
            "Static literals and call sites are source evidence, not wire captures or ECU acceptance results.",
            "Dynamic imports, generated payloads, decorators, runtime configuration, and branches not evaluated by AST are unresolved.",
            "A host-side write call does not authorize an ECU write; catalog gates and physical validation remain authoritative.",
            "A read-only guard is not proof that every caller is safe; the complete application path remains out of scope.",
            "No source claim is promoted into model fitment, ECU identity, memory geometry, checksum, security, write, or recovery support.",
        ],
    }


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _canonical_sha256(value: Any) -> str:
    return _sha256(_canonical(value))


def _git_value(root: Path, *arguments: str) -> str | None:
    import subprocess

    try:
        result = subprocess.run(["git", *arguments], cwd=root, check=True, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() or None


def _tracked_tree_digest(root: Path) -> tuple[str | None, bool | None]:
    """Hash tracked path/content records and report whether the worktree is clean."""
    import subprocess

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
        try:
            data = path.read_bytes()
        except OSError:
            records.append({"path": name, "unreadable": True})
            continue
        records.append({"path": name, "bytes": len(data), "sha256": _sha256(data)})
    try:
        result = subprocess.run(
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
        clean = result.stdout == ""
    return _canonical_sha256(records), clean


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
    parser = argparse.ArgumentParser(description="Static AST-only reverse engineering of a GuzziOnBoard checkout.")
    parser.add_argument("repository", type=Path, help="local GuzziOnBoard checkout")
    parser.add_argument("--output", type=Path, help="write a new JSON ledger instead of stdout")
    args = parser.parse_args(argv)
    try:
        report = reverse_engineer(args.repository)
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
