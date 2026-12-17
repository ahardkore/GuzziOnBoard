"""Local offline workflow helpers for VESC Tool XML configuration files.

Reuses the bounded symlink-safe reader from :mod:`guzzionboard.ecu_tune` and
atomic ``0600`` exclusive-write helpers from
:mod:`guzzionboard.triumph_keihin_tune`. Never opens any USB/CAN/UART/BLE
transport (``hardware_tested = false``).
"""
from __future__ import annotations

import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

from . import resources
from . import vesc_xml as vx
from .ecu_tune import _read_stable
from .triumph_keihin_tune import (
    _require_abs_path,
    _safe_tag,
    _write_exclusive,
    _write_output,
)

CONFIRM_BUILD = "BUILD RESEARCH VESC XML FILE"
RESEARCH_SUBDIR = "vesc-xml"


def _research_dir() -> Path:
    out = resources.data_root() / "research" / RESEARCH_SUBDIR
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    return out


def _read_optional(path: str | None, field: str) -> tuple[str | None, bytes | None]:
    if path is None:
        return None, None
    abs_p = _require_abs_path(path, field)
    return abs_p, _read_stable(Path(abs_p))


def inspect_vesc_xml_file(
    path: str,
    *,
    group: str | None = None,
    editable_only: bool = False,
    schema_path: str | None = None,
    factory_path: str | None = None,
) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    if group is not None and not isinstance(group, str):
        raise ValueError("group must be a string or null")
    if not isinstance(editable_only, bool):
        raise ValueError("editable_only must be a boolean")
    raw = _read_stable(Path(abs_path))
    abs_sc, sc_raw = _read_optional(schema_path, "schema_path")
    abs_fp, fp_raw = _read_optional(factory_path, "factory_path")
    res = vx.inspect_vesc_xml(
        raw,
        abs_path,
        group=group,
        editable_only=editable_only,
        schema_data=sc_raw,
        factory_data=fp_raw,
    )
    if abs_sc is not None:
        res["schema_path"] = abs_sc
    if abs_fp is not None:
        res["factory_path"] = abs_fp
    return res


def verify_vesc_xml_file(
    path: str,
    *,
    schema_path: str | None = None,
    factory_path: str | None = None,
) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    raw = _read_stable(Path(abs_path))
    abs_sc, sc_raw = _read_optional(schema_path, "schema_path")
    abs_fp, fp_raw = _read_optional(factory_path, "factory_path")
    res = vx.verify_vesc_xml(raw, schema_data=sc_raw, factory_data=fp_raw)
    res["path"] = abs_path
    if abs_sc is not None:
        res["schema_path"] = abs_sc
    if abs_fp is not None:
        res["factory_path"] = abs_fp
    return res


def diff_vesc_xml_files(path_a: str, path_b: str) -> dict[str, Any]:
    abs_a = _require_abs_path(path_a, "path_a")
    abs_b = _require_abs_path(path_b, "path_b")
    res = vx.diff_vesc_xml(_read_stable(Path(abs_a)), _read_stable(Path(abs_b)))
    res["path_a"] = abs_a
    res["path_b"] = abs_b
    return res


def preview_vesc_xml_build(
    path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    schema_path: str | None = None,
    factory_path: str | None = None,
) -> tuple[dict[str, Any], bytes]:
    abs_path = _require_abs_path(path)
    if expected_source_sha256 is not None and not isinstance(expected_source_sha256, str):
        raise ValueError("expected_source_sha256 must be a string or null")
    raw = _read_stable(Path(abs_path))
    abs_sc, sc_raw = _read_optional(schema_path, "schema_path")
    abs_fp, fp_raw = _read_optional(factory_path, "factory_path")
    meta, out_bytes = vx.apply_vesc_xml_edits(
        raw,
        edits,
        schema_data=sc_raw,
        factory_data=fp_raw,
        expected_source_sha256=expected_source_sha256,
    )
    payload = dict(meta)
    payload["source_path"] = abs_path
    if abs_sc is not None:
        payload["schema_path"] = abs_sc
    if abs_fp is not None:
        payload["factory_path"] = abs_fp
    payload["confirm_phrase_required"] = CONFIRM_BUILD
    return payload, out_bytes


def export_vesc_xml_build(
    path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str,
    expected_output_sha256: str,
    confirm: str,
    schema_path: str | None = None,
    factory_path: str | None = None,
) -> dict[str, Any]:
    """Write a confirmed, hash-pinned offline VESC XML copy under ``data_root()`` (mode ``0600``)."""
    if confirm != CONFIRM_BUILD:
        raise ValueError(f"confirmation phrase must equal {CONFIRM_BUILD!r}")
    if not isinstance(edits, list) or not edits:
        raise ValueError("build export requires at least one edit")
    if not isinstance(expected_source_sha256, str) or not expected_source_sha256.strip():
        raise ValueError("expected_source_sha256 is required")
    if not isinstance(expected_output_sha256, str) or not expected_output_sha256.strip():
        raise ValueError("expected_output_sha256 is required")

    meta, out_bytes = preview_vesc_xml_build(
        path,
        edits,
        expected_source_sha256=expected_source_sha256,
        schema_path=schema_path,
        factory_path=factory_path,
    )
    if meta["payload_identical_to_source"]:
        raise ValueError("all requested edits produced zero payload byte changes; nothing to write")
    exp_out = expected_output_sha256.strip().lower()
    if meta["output_sha256"] != exp_out:
        raise ValueError(
            f"output SHA-256 mismatch: expected {exp_out}, got {meta['output_sha256']}"
        )

    out_dir = _research_dir()
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    nonce = secrets.token_hex(4)
    kind_tag = _safe_tag(meta["config_type"])
    stem = f"vesc-{kind_tag}-{stamp}-{meta['output_sha256'][:12]}-{nonce}"
    out_path = out_dir / f"{stem}.xml"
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


def write_vesc_xml_file(
    source_path: str,
    output_path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    schema_path: str | None = None,
    factory_path: str | None = None,
    force: bool = False,
    manifest_path: str | None = None,
) -> dict[str, Any]:
    """CLI helper: write an edited VESC XML copy to an explicit path (never in place)."""
    abs_src = _require_abs_path(source_path, "source_path")
    abs_dst = _require_abs_path(output_path, "output_path")
    if os.path.realpath(abs_src) == os.path.realpath(abs_dst):
        raise ValueError("refusing to overwrite the source VESC XML file in place")

    meta, out_bytes = preview_vesc_xml_build(
        abs_src,
        edits,
        expected_source_sha256=expected_source_sha256,
        schema_path=schema_path,
        factory_path=factory_path,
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
            raise ValueError("refusing to overwrite the source VESC XML file with manifest")
        man = Path(abs_man)
        man.parent.mkdir(parents=True, exist_ok=True)
        _write_output(
            man,
            (json.dumps(result, indent=2, ensure_ascii=True) + "\n").encode("utf-8"),
            force=force,
        )
        result["manifest_path"] = str(man)
    return result
