"""Local offline workflow helpers for TunerStudio ``.msq`` tune files.

Reuses the bounded symlink-safe reader from :mod:`guzzionboard.ecu_tune` and
atomic ``0600`` exclusive-write helpers from
:mod:`guzzionboard.triumph_keihin_tune`. Never opens any serial/CAN transport
(``hardware_tested = false``).
"""
from __future__ import annotations

import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

from . import resources
from . import tunerstudio_msq as tm
from .ecu_tune import _read_stable
from .triumph_keihin_tune import (
    _require_abs_path,
    _safe_tag,
    _write_exclusive,
    _write_output,
)

CONFIRM_BUILD = "BUILD RESEARCH TUNERSTUDIO MSQ FILE"
RESEARCH_SUBDIR = "tunerstudio-msq"


def _research_dir() -> Path:
    out = resources.data_root() / "research" / RESEARCH_SUBDIR
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    return out


def _read_optional_ini(ini_path: str | None) -> tuple[str | None, bytes | None]:
    if ini_path is None:
        return None, None
    abs_p = _require_abs_path(ini_path, "ini_path")
    return abs_p, _read_stable(Path(abs_p))


def inspect_msq_file(
    path: str,
    *,
    constant_name: str | None = None,
    page: int | None = None,
    kind: str | None = None,
    editable_only: bool = False,
    ini_path: str | None = None,
) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    if constant_name is not None and not isinstance(constant_name, str):
        raise ValueError("constant must be a string or null")
    if page is not None and (isinstance(page, bool) or not isinstance(page, int)):
        raise ValueError("page must be an integer or null")
    if kind is not None and not isinstance(kind, str):
        raise ValueError("kind must be a string or null")
    if not isinstance(editable_only, bool):
        raise ValueError("editable_only must be a boolean")
    raw = _read_stable(Path(abs_path))
    abs_ini, ini_raw = _read_optional_ini(ini_path)
    res = tm.inspect_msq(
        raw,
        abs_path,
        constant_name=constant_name,
        page=page,
        kind=kind,
        editable_only=editable_only,
        ini_data=ini_raw,
    )
    if abs_ini is not None:
        res["ini_path"] = abs_ini
    return res


def verify_msq_file(path: str, *, ini_path: str | None = None) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    raw = _read_stable(Path(abs_path))
    abs_ini, ini_raw = _read_optional_ini(ini_path)
    res = tm.verify_msq(raw, ini_data=ini_raw)
    res["path"] = abs_path
    if abs_ini is not None:
        res["ini_path"] = abs_ini
    return res


def diff_msq_files(path_a: str, path_b: str) -> dict[str, Any]:
    abs_a = _require_abs_path(path_a, "path_a")
    abs_b = _require_abs_path(path_b, "path_b")
    res = tm.diff_msq(_read_stable(Path(abs_a)), _read_stable(Path(abs_b)))
    res["path_a"] = abs_a
    res["path_b"] = abs_b
    return res


def preview_msq_build(
    path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    ini_path: str | None = None,
) -> tuple[dict[str, Any], bytes]:
    abs_path = _require_abs_path(path)
    if expected_source_sha256 is not None and not isinstance(expected_source_sha256, str):
        raise ValueError("expected_source_sha256 must be a string or null")
    raw = _read_stable(Path(abs_path))
    abs_ini, ini_raw = _read_optional_ini(ini_path)
    meta, out_bytes = tm.apply_msq_edits(
        raw,
        edits,
        ini_data=ini_raw,
        expected_source_sha256=expected_source_sha256,
    )
    payload = dict(meta)
    payload["source_path"] = abs_path
    if abs_ini is not None:
        payload["ini_path"] = abs_ini
    payload["confirm_phrase_required"] = CONFIRM_BUILD
    return payload, out_bytes


def export_msq_build(
    path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str,
    expected_output_sha256: str,
    confirm: str,
    ini_path: str | None = None,
) -> dict[str, Any]:
    """Write a confirmed, hash-pinned offline ``.msq`` copy under ``data_root()`` (mode ``0600``)."""
    if confirm != CONFIRM_BUILD:
        raise ValueError(f"confirmation phrase must equal {CONFIRM_BUILD!r}")
    if not isinstance(edits, list) or not edits:
        raise ValueError("build export requires at least one edit")
    if not isinstance(expected_source_sha256, str) or not expected_source_sha256.strip():
        raise ValueError("expected_source_sha256 is required")
    if not isinstance(expected_output_sha256, str) or not expected_output_sha256.strip():
        raise ValueError("expected_output_sha256 is required")

    meta, out_bytes = preview_msq_build(
        path,
        edits,
        expected_source_sha256=expected_source_sha256,
        ini_path=ini_path,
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
    fam_tag = _safe_tag(meta["identity"].get("family") or "msq")
    stem = f"msq-{fam_tag}-{stamp}-{meta['output_sha256'][:12]}-{nonce}"
    out_path = out_dir / f"{stem}.msq"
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


def write_msq_file(
    source_path: str,
    output_path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    ini_path: str | None = None,
    force: bool = False,
    manifest_path: str | None = None,
) -> dict[str, Any]:
    """CLI helper: write an edited ``.msq`` copy to an explicit path (never in place)."""
    abs_src = _require_abs_path(source_path, "source_path")
    abs_dst = _require_abs_path(output_path, "output_path")
    if os.path.realpath(abs_src) == os.path.realpath(abs_dst):
        raise ValueError("refusing to overwrite the source MSQ file in place")

    meta, out_bytes = preview_msq_build(
        abs_src,
        edits,
        expected_source_sha256=expected_source_sha256,
        ini_path=ini_path,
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
            raise ValueError("refusing to overwrite the source MSQ file with manifest")
        man = Path(abs_man)
        man.parent.mkdir(parents=True, exist_ok=True)
        _write_output(
            man,
            (json.dumps(result, indent=2, ensure_ascii=True) + "\n").encode("utf-8"),
            force=force,
        )
        result["manifest_path"] = str(man)
    return result
