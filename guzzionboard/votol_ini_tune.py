"""Local offline workflow helpers for VOTOL EM ``.ini`` (119-byte) parameter files.

Reuses the bounded symlink-safe reader from :mod:`guzzionboard.ecu_tune` and
atomic ``0600`` exclusive-write helpers from
:mod:`guzzionboard.triumph_keihin_tune`. Never opens any serial or CAN port.
"""
from __future__ import annotations

import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

from . import resources
from . import votol_ini as vi
from .ecu_tune import _read_stable
from .triumph_keihin_tune import (
    _require_abs_path,
    _safe_tag,
    _write_exclusive,
    _write_output,
)

CONFIRM_BUILD = "BUILD RESEARCH VOTOL INI FILE"
RESEARCH_SUBDIR = "votol-ini"


def _research_dir() -> Path:
    out = resources.data_root() / "research" / RESEARCH_SUBDIR
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    return out


def _read_optional_factory(factory_path: str | None) -> tuple[str | None, bytes | None]:
    if factory_path is None:
        return None, None
    abs_fp = _require_abs_path(factory_path, "factory_path")
    return abs_fp, _read_stable(Path(abs_fp))


def inspect_votol_ini(
    path: str,
    *,
    group: str | None = None,
    editable_only: bool = False,
    include_ports: bool = False,
    factory_path: str | None = None,
) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    if group is not None and not isinstance(group, str):
        raise ValueError("group must be a string or null")
    if not isinstance(editable_only, bool):
        raise ValueError("editable_only must be a boolean")
    if not isinstance(include_ports, bool):
        raise ValueError("include_ports must be a boolean")
    raw = _read_stable(Path(abs_path))
    abs_fp, factory_raw = _read_optional_factory(factory_path)
    res = vi.inspect_ini(
        raw,
        abs_path,
        group=group,
        editable_only=editable_only,
        include_ports=include_ports,
        factory_data=factory_raw,
    )
    res["factory_path"] = abs_fp
    return res


def verify_votol_ini(
    path: str,
    *,
    factory_path: str | None = None,
) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    raw = _read_stable(Path(abs_path))
    abs_fp, factory_raw = _read_optional_factory(factory_path)
    rep = vi.verify_ini(raw, factory_data=factory_raw)
    return {
        "writes_file": False,
        "path": abs_path,
        "factory_path": abs_fp,
        "verification": rep,
        "flash_ready": False,
        "hardware_tested": False,
        "upstream_source": vi.UPSTREAM_SOURCE,
    }


def diff_votol_ini(path_a: str, path_b: str) -> dict[str, Any]:
    abs_a = _require_abs_path(path_a, "path_a")
    abs_b = _require_abs_path(path_b, "path_b")
    raw_a = _read_stable(Path(abs_a))
    raw_b = _read_stable(Path(abs_b))
    res = vi.diff_inis(raw_a, raw_b)
    res["path_a"] = abs_a
    res["path_b"] = abs_b
    return res


def preview_votol_ini_build(
    path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    factory_path: str | None = None,
) -> tuple[dict[str, Any], bytes]:
    abs_path = _require_abs_path(path)
    raw = _read_stable(Path(abs_path))
    abs_fp, factory_raw = _read_optional_factory(factory_path)
    result = vi.apply_edits(
        raw,
        edits,
        expected_source_sha256=expected_source_sha256,
        factory_data=factory_raw,
    )
    payload = result.metadata_dict()
    payload["writes_file"] = False
    payload["source_path"] = abs_path
    payload["factory_path"] = abs_fp
    payload["confirm_phrase_required"] = CONFIRM_BUILD
    return payload, result.output_bytes


def export_votol_ini_build(
    path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str,
    expected_output_sha256: str,
    confirm: str,
    factory_path: str | None = None,
) -> dict[str, Any]:
    """Write a confirmed, hash-pinned offline ``.ini`` copy under ``data_root()`` (mode ``0600``)."""
    if confirm != CONFIRM_BUILD:
        raise ValueError(f"confirmation phrase must equal {CONFIRM_BUILD!r}")
    if not isinstance(edits, list) or not edits:
        raise ValueError("build export requires at least one edit")
    if not isinstance(expected_source_sha256, str) or not expected_source_sha256.strip():
        raise ValueError("expected_source_sha256 is required")
    if not isinstance(expected_output_sha256, str) or not expected_output_sha256.strip():
        raise ValueError("expected_output_sha256 is required")

    meta, out_bytes = preview_votol_ini_build(
        path,
        edits,
        expected_source_sha256=expected_source_sha256,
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
    model_tag = _safe_tag(meta["identity"]["model_name"])
    stem = f"votol-{model_tag}-{stamp}-{meta['output_sha256'][:12]}-{nonce}"
    out_path = out_dir / f"{stem}.ini"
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


def write_votol_ini_file(
    source_path: str,
    output_path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    factory_path: str | None = None,
    force: bool = False,
    manifest_path: str | None = None,
) -> dict[str, Any]:
    """CLI helper: write an edited VOTOL EM ``.ini`` copy to an explicit path (never in place)."""
    abs_src = _require_abs_path(source_path, "source_path")
    abs_dst = _require_abs_path(output_path, "output_path")
    if os.path.realpath(abs_src) == os.path.realpath(abs_dst):
        raise ValueError("refusing to overwrite the source INI file in place")

    meta, out_bytes = preview_votol_ini_build(
        abs_src,
        edits,
        expected_source_sha256=expected_source_sha256,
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
            raise ValueError("refusing to overwrite the source INI file with manifest")
        man = Path(abs_man)
        man.parent.mkdir(parents=True, exist_ok=True)
        result["manifest_path"] = str(man)
        _write_output(
            man,
            (json.dumps(result, indent=2, ensure_ascii=True) + "\n").encode("utf-8"),
            force=force,
        )
    return result
