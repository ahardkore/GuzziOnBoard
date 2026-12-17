"""Local offline workflow helpers for ECUMaster EMU / EMU Black XML files.

Reuses the bounded symlink-safe reader from :mod:`guzzionboard.ecu_tune` and
atomic ``0600`` exclusive-write helpers from
:mod:`guzzionboard.triumph_keihin_tune`. Never opens any USB/CAN/serial
transport (``hardware_tested = false``).
"""
from __future__ import annotations

import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

from . import emublack_xml as emu
from . import resources
from .ecu_tune import _read_stable
from .triumph_keihin_tune import (
    _require_abs_path,
    _safe_tag,
    _write_exclusive,
    _write_output,
)

CONFIRM_BUILD = "BUILD RESEARCH EMUBLACK XML FILE"
CONFIRM_EMUBT = "EXPORT RESEARCH EMUBLACK EMUBT FILE"
RESEARCH_SUBDIR = "emublack-xml"


def _research_dir() -> Path:
    out = resources.data_root() / "research" / RESEARCH_SUBDIR
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    return out


def _write_exclusive_pair(out_path: Path, out_bytes: bytes, manifest_path: Path, manifest: dict[str, Any]) -> None:
    wrote = False
    try:
        _write_exclusive(out_path, out_bytes)
        wrote = True
        _write_exclusive(
            manifest_path,
            (json.dumps(manifest, indent=2, ensure_ascii=True) + "\n").encode("utf-8"),
        )
    except FileExistsError as exc:
        if wrote:
            out_path.unlink(missing_ok=True)
        raise ValueError(f"refusing to overwrite existing export file: {exc.filename}") from exc
    except BaseException:
        if wrote:
            out_path.unlink(missing_ok=True)
        raise


def inspect_emublack_file(
    path: str,
    *,
    symbol: str | None = None,
    kind: str | None = None,
    search: str | None = None,
) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    for fname, val in (("symbol", symbol), ("kind", kind), ("search", search)):
        if val is not None and not isinstance(val, str):
            raise ValueError(f"{fname} must be a string or null")
    if kind is not None and kind not in ("variable", "table"):
        raise ValueError("kind must be 'variable', 'table', or null")
    return emu.inspect_emublack_xml(
        _read_stable(Path(abs_path)),
        abs_path,
        symbol=symbol,
        kind=kind,
        search=search,
    )


def verify_emublack_file(path: str) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    res = emu.verify_emublack_xml(_read_stable(Path(abs_path)))
    res["path"] = abs_path
    return res


def diff_emublack_files(path_a: str, path_b: str) -> dict[str, Any]:
    abs_a = _require_abs_path(path_a, "path_a")
    abs_b = _require_abs_path(path_b, "path_b")
    res = emu.diff_emublack_xml(_read_stable(Path(abs_a)), _read_stable(Path(abs_b)))
    res["path_a"] = abs_a
    res["path_b"] = abs_b
    return res


def preview_emublack_build(
    path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
) -> tuple[dict[str, Any], bytes]:
    abs_path = _require_abs_path(path)
    if expected_source_sha256 is not None and not isinstance(expected_source_sha256, str):
        raise ValueError("expected_source_sha256 must be a string or null")
    meta, out_bytes = emu.apply_emublack_xml_edits(
        _read_stable(Path(abs_path)),
        edits,
        expected_source_sha256=expected_source_sha256,
    )
    payload = dict(meta)
    payload["source_path"] = abs_path
    payload["confirm_phrase_required"] = CONFIRM_BUILD
    return payload, out_bytes


def export_emublack_build(
    path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str,
    expected_output_sha256: str,
    confirm: str,
) -> dict[str, Any]:
    if confirm != CONFIRM_BUILD:
        raise ValueError(f"confirmation phrase must equal {CONFIRM_BUILD!r}")
    if not isinstance(edits, list) or not edits:
        raise ValueError("build export requires at least one edit")
    if not isinstance(expected_source_sha256, str) or not expected_source_sha256.strip():
        raise ValueError("expected_source_sha256 is required")
    if not isinstance(expected_output_sha256, str) or not expected_output_sha256.strip():
        raise ValueError("expected_output_sha256 is required")

    meta, out_bytes = preview_emublack_build(
        path, edits, expected_source_sha256=expected_source_sha256
    )
    if meta["payload_identical_to_source"]:
        raise ValueError("all requested edits produced zero payload byte changes; nothing to write")
    exp_out = expected_output_sha256.strip().lower()
    if meta["output_sha256"] != exp_out:
        raise ValueError(f"output SHA-256 mismatch: expected {exp_out}, got {meta['output_sha256']}")

    ext_map = {"emubt": ".emubt", "emub3_xml": ".xml.emub3", "emub_v2": ".emub"}
    ext = ext_map.get(meta["file_kind"], ".xml")
    out_dir = _research_dir()
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    nonce = secrets.token_hex(4)
    kind_tag = _safe_tag(meta["file_kind"])
    stem = f"emublack-{kind_tag}-{stamp}-{meta['output_sha256'][:12]}-{nonce}"
    out_path = out_dir / f"{stem}{ext}"
    manifest_path = out_dir / f"{stem}.json"

    manifest = dict(meta)
    manifest.pop("confirm_phrase_required", None)
    manifest["writes_file"] = True
    manifest["written_utc"] = stamp
    manifest["output_path"] = str(out_path)
    manifest["manifest_path"] = str(manifest_path)
    _write_exclusive_pair(out_path, out_bytes, manifest_path, manifest)
    return manifest


def write_emublack_file(
    source_path: str,
    output_path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    force: bool = False,
    manifest_path: str | None = None,
) -> dict[str, Any]:
    abs_src = _require_abs_path(source_path, "source_path")
    abs_dst = _require_abs_path(output_path, "output_path")
    if os.path.realpath(abs_src) == os.path.realpath(abs_dst):
        raise ValueError("refusing to overwrite the source ECUMaster file in place")

    meta, out_bytes = preview_emublack_build(
        abs_src, edits, expected_source_sha256=expected_source_sha256
    )
    dst = Path(abs_dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    _write_output(dst, out_bytes, force=force)

    result = dict(meta)
    result.pop("confirm_phrase_required", None)
    result["writes_file"] = True
    result["output_path"] = str(dst)
    if manifest_path is not None:
        abs_man = _require_abs_path(manifest_path, "manifest_path")
        if os.path.realpath(abs_man) == os.path.realpath(abs_src):
            raise ValueError("refusing to overwrite the source ECUMaster file with manifest")
        man = Path(abs_man)
        man.parent.mkdir(parents=True, exist_ok=True)
        _write_output(
            man,
            (json.dumps(result, indent=2, ensure_ascii=True) + "\n").encode("utf-8"),
            force=force,
        )
        result["manifest_path"] = str(man)
    return result


def export_emubt_file(
    source_path: str,
    tables: list[str],
    *,
    output_path: str | None = None,
    edits: list[dict[str, Any]] | None = None,
    confirm: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Export one or more tables as a double-quoted ``.emubt`` single/multi-table file."""
    abs_src = _require_abs_path(source_path, "source_path")
    raw = _read_stable(Path(abs_src))
    meta, out_bytes = emu.build_emubt_bytes(raw, tables, edits=edits)
    result = dict(meta)
    result["source_path"] = abs_src

    if output_path is not None:
        abs_dst = _require_abs_path(output_path, "output_path")
        if os.path.realpath(abs_src) == os.path.realpath(abs_dst):
            raise ValueError("refusing to overwrite the source ECUMaster file in place")
        dst = Path(abs_dst)
        dst.parent.mkdir(parents=True, exist_ok=True)
        _write_output(dst, out_bytes, force=force)
        result["writes_file"] = True
        result["output_path"] = str(dst)
        return result

    if confirm != CONFIRM_EMUBT:
        raise ValueError(f"confirmation phrase must equal {CONFIRM_EMUBT!r}")
    out_dir = _research_dir()
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    nonce = secrets.token_hex(4)
    tag = _safe_tag(tables[0])
    stem = f"emubt-{tag}-{stamp}-{meta['output_sha256'][:12]}-{nonce}"
    out_path = out_dir / f"{stem}.emubt"
    manifest_path = out_dir / f"{stem}.json"
    result["writes_file"] = True
    result["written_utc"] = stamp
    result["output_path"] = str(out_path)
    result["manifest_path"] = str(manifest_path)
    _write_exclusive_pair(out_path, out_bytes, manifest_path, result)
    return result
