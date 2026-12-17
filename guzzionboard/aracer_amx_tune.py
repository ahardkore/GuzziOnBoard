"""Local offline workflow helpers for aRacer RC X-series ``.amx`` / ``.asx`` files.

Reuses the bounded symlink-safe reader from :mod:`guzzionboard.ecu_tune` and
atomic ``0600`` exclusive-write helpers from
:mod:`guzzionboard.triumph_keihin_tune`. Never opens any USB/BLE/serial
transport, never bundles or persists encryption keys, and never includes
supplied ``key1`` / ``key2`` values in manifests or error messages.
"""
from __future__ import annotations

import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

from . import aracer_amx as amx
from . import resources
from .ecu_tune import _read_stable
from .triumph_keihin_tune import (
    _require_abs_path,
    _safe_tag,
    _write_exclusive,
    _write_output,
)

CONFIRM_BUILD = "BUILD RESEARCH ARACER AMX FILE"
RESEARCH_SUBDIR = "aracer-amx"


def _research_dir() -> Path:
    out = resources.data_root() / "research" / RESEARCH_SUBDIR
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    return out


def _read_optional_defs(
    control_file: str | None,
    scale_data: str | None,
    *,
    key1: bytes | str | None,
    key2: bytes | str | None,
) -> tuple[amx.Definitions | None, dict[str, tuple[float, ...]] | None]:
    defs: amx.Definitions | None = None
    scales: dict[str, tuple[float, ...]] | None = None
    if control_file is not None:
        cf_abs = _require_abs_path(control_file, "control_file")
        cf_raw = _read_stable(Path(cf_abs))
        cf_xml, _, _ = amx.decode_container(cf_raw, key1=key1, key2=key2)
        defs = amx.parse_definitions(cf_xml)
    if scale_data is not None:
        sd_abs = _require_abs_path(scale_data, "scale_data")
        sd_raw = _read_stable(Path(sd_abs))
        sd_xml, _, _ = amx.decode_container(sd_raw, key1=key1, key2=key2)
        scales = amx.parse_scale_data(sd_xml)
    return defs, scales


def _validate_opt_str(value: Any, label: str) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{label} must be a string or null")
    return value


def inspect_aracer_amx(
    path: str,
    *,
    table: str | int | None = None,
    control_file: str | None = None,
    scale_data: str | None = None,
    key1: str | None = None,
    key2: str | None = None,
) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    if table is not None and (isinstance(table, bool) or not isinstance(table, (str, int))):
        raise ValueError("table must be a table name string, absid integer, or null")
    k1 = _validate_opt_str(key1, "key1")
    k2 = _validate_opt_str(key2, "key2")
    raw = _read_stable(Path(abs_path))
    defs, scales = _read_optional_defs(control_file, scale_data, key1=k1, key2=k2)
    return amx.inspect_tune(
        raw, abs_path, table=table, key1=k1, key2=k2, definitions=defs, scales=scales
    )


def verify_aracer_amx(
    path: str,
    *,
    control_file: str | None = None,
    scale_data: str | None = None,
    key1: str | None = None,
    key2: str | None = None,
) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    k1 = _validate_opt_str(key1, "key1")
    k2 = _validate_opt_str(key2, "key2")
    raw = _read_stable(Path(abs_path))
    defs, scales = _read_optional_defs(control_file, scale_data, key1=k1, key2=k2)
    rep = amx.verify_tune(raw, key1=k1, key2=k2, definitions=defs, scales=scales)
    return {
        "writes_file": False,
        "path": abs_path,
        "verification": rep,
        "flash_ready": False,
        "hardware_tested": False,
        "upstream_source": amx.UPSTREAM_SOURCE,
    }


def diff_aracer_amx(
    path_a: str,
    path_b: str,
    *,
    control_file: str | None = None,
    key1: str | None = None,
    key2: str | None = None,
) -> dict[str, Any]:
    abs_a = _require_abs_path(path_a, "path_a")
    abs_b = _require_abs_path(path_b, "path_b")
    k1 = _validate_opt_str(key1, "key1")
    k2 = _validate_opt_str(key2, "key2")
    raw_a = _read_stable(Path(abs_a))
    raw_b = _read_stable(Path(abs_b))
    defs, _ = _read_optional_defs(control_file, None, key1=k1, key2=k2)
    res = amx.diff_tunes(raw_a, raw_b, key1=k1, key2=k2, definitions=defs)
    res["path_a"] = abs_a
    res["path_b"] = abs_b
    return res


def preview_aracer_amx_build(
    path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    control_file: str | None = None,
    key1: str | None = None,
    key2: str | None = None,
    last_save_time: str | None = None,
) -> tuple[dict[str, Any], bytes]:
    abs_path = _require_abs_path(path)
    k1 = _validate_opt_str(key1, "key1")
    k2 = _validate_opt_str(key2, "key2")
    raw = _read_stable(Path(abs_path))
    defs, _ = _read_optional_defs(control_file, None, key1=k1, key2=k2)
    result = amx.apply_edits(
        raw,
        edits,
        expected_source_sha256=expected_source_sha256,
        key1=k1,
        key2=k2,
        definitions=defs,
        last_save_time=last_save_time,
    )
    payload = result.metadata_dict()
    payload["writes_file"] = False
    payload["source_path"] = abs_path
    payload["confirm_phrase_required"] = CONFIRM_BUILD
    return payload, result.output_bytes


def export_aracer_amx_build(
    path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str,
    expected_output_sha256: str,
    confirm: str,
    control_file: str | None = None,
    key1: str | None = None,
    key2: str | None = None,
    last_save_time: str | None = None,
) -> dict[str, Any]:
    """Write a confirmed, hash-pinned offline copy under ``data_root()`` (mode ``0600``)."""
    if confirm != CONFIRM_BUILD:
        raise ValueError(f"confirmation phrase must equal {CONFIRM_BUILD!r}")
    if not isinstance(edits, list) or not edits:
        raise ValueError("build export requires at least one edit")
    if not isinstance(expected_source_sha256, str) or not expected_source_sha256.strip():
        raise ValueError("expected_source_sha256 is required")
    if not isinstance(expected_output_sha256, str) or not expected_output_sha256.strip():
        raise ValueError("expected_output_sha256 is required")

    meta, out_bytes = preview_aracer_amx_build(
        path,
        edits,
        expected_source_sha256=expected_source_sha256,
        control_file=control_file,
        key1=key1,
        key2=key2,
        last_save_time=last_save_time,
    )
    if meta["byte_identical_to_source"]:
        raise ValueError("all requested edits produced zero byte changes; nothing to write")
    exp_out = expected_output_sha256.strip().lower()
    if meta["output_sha256"] != exp_out:
        raise ValueError(
            f"output SHA-256 mismatch: expected {exp_out}, got {meta['output_sha256']}"
        )

    out_dir = _research_dir()
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    nonce = secrets.token_hex(4)
    ext = meta["map_type"].lower() if meta["map_type"].isalnum() else "amx"
    stem = (
        f"aracer-{_safe_tag(meta['map_type'])}-{_safe_tag(meta['table_id'])}-"
        f"{stamp}-{meta['output_sha256'][:12]}-{nonce}"
    )
    out_path = out_dir / f"{stem}.{ext}"
    manifest_path = out_dir / f"{stem}.json"

    manifest = dict(meta)
    manifest.pop("confirm_phrase_required", None)
    manifest["writes_file"] = True
    manifest["written_utc"] = stamp
    manifest["output_path"] = str(out_path)
    manifest["manifest_path"] = str(manifest_path)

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
    return manifest


def write_aracer_amx_file(
    source_path: str,
    output_path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    control_file: str | None = None,
    key1: str | None = None,
    key2: str | None = None,
    last_save_time: str | None = None,
    force: bool = False,
    manifest_path: str | None = None,
) -> dict[str, Any]:
    """CLI helper: write an edited aRacer tune copy to an explicit path (never in place)."""
    abs_src = _require_abs_path(source_path, "source_path")
    abs_dst = _require_abs_path(output_path, "output_path")
    if os.path.realpath(abs_src) == os.path.realpath(abs_dst):
        raise ValueError("refusing to overwrite the source tune file in place")

    meta, out_bytes = preview_aracer_amx_build(
        abs_src,
        edits,
        expected_source_sha256=expected_source_sha256,
        control_file=control_file,
        key1=key1,
        key2=key2,
        last_save_time=last_save_time,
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
            raise ValueError("refusing to overwrite the source tune file with manifest")
        man = Path(abs_man)
        man.parent.mkdir(parents=True, exist_ok=True)
        result["manifest_path"] = str(man)
        _write_output(
            man,
            (json.dumps(result, indent=2, ensure_ascii=True) + "\n").encode("utf-8"),
            force=force,
        )
    return result
