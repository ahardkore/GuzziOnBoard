"""Local offline workflow helpers for Harley-Davidson Delphi dumps and Centurion ``.ori`` files.

Reuses the bounded symlink-safe reader from :mod:`guzzionboard.ecu_tune` and
atomic ``0600`` exclusive-write helpers from
:mod:`guzzionboard.triumph_keihin_tune`. Never opens any CAN, J1850, or serial
transport, never reads or logs the Centurion VIN slot or opaque config pages,
and writes all HTTP-triggered outputs under ``data_root()/research/harley-delphi/``.
"""
from __future__ import annotations

import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

from . import harley_delphi as hd
from . import resources
from .ecu_tune import _read_stable
from .triumph_keihin_tune import (
    _require_abs_path,
    _safe_tag,
    _write_exclusive,
    _write_output,
)

CONFIRM_BUILD = "BUILD RESEARCH HARLEY DELPHI IMAGE"
CONFIRM_EXTRACT = "EXTRACT RESEARCH HARLEY DELPHI RAW"
RESEARCH_SUBDIR = "harley-delphi"


def _research_dir() -> Path:
    out = resources.data_root() / "research" / RESEARCH_SUBDIR
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    return out


def _output_ext(fmt: str) -> str:
    return ".ori" if fmt.endswith("-ori") else ".bin"


def inspect_harley_delphi(path: str, map_name: str | None = None) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    if map_name is not None and not isinstance(map_name, str):
        raise ValueError("map_name must be a string or null")
    return hd.inspect_image(_read_stable(Path(abs_path)), abs_path, map_name=map_name)


def verify_harley_delphi(path: str) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    rep = hd.verify_image(_read_stable(Path(abs_path)))
    return {
        "writes_file": False,
        "path": abs_path,
        "verification": rep.as_dict(),
        "vin_not_read": True,
        "flash_ready": False,
        "hardware_tested": False,
        "upstream_source": hd.UPSTREAM_SOURCE,
    }


def preview_harley_delphi_build(
    path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    allow_checksum_repair: bool = False,
) -> tuple[dict[str, Any], bytes]:
    abs_path = _require_abs_path(path)
    res = hd.apply_edits(
        _read_stable(Path(abs_path)),
        edits,
        expected_source_sha256=expected_source_sha256,
        allow_checksum_repair=allow_checksum_repair,
    )
    payload = res.metadata_dict()
    payload["writes_file"] = False
    payload["source_path"] = abs_path
    payload["confirm_phrase_required"] = CONFIRM_BUILD
    return payload, res.output_bytes


def export_harley_delphi_build(
    path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str,
    expected_output_sha256: str,
    confirm: str,
    allow_checksum_repair: bool = False,
) -> dict[str, Any]:
    """Write a confirmed, hash-pinned offline research copy under ``data_root()``."""
    if confirm != CONFIRM_BUILD:
        raise ValueError(f"confirmation phrase must equal {CONFIRM_BUILD!r}")
    if not isinstance(edits, list) or (not edits and not allow_checksum_repair):
        raise ValueError("build export requires at least one edit (or allow_checksum_repair)")
    if not isinstance(expected_source_sha256, str) or not expected_source_sha256.strip():
        raise ValueError("expected_source_sha256 is required")
    if not isinstance(expected_output_sha256, str) or not expected_output_sha256.strip():
        raise ValueError("expected_output_sha256 is required")

    meta, out_bytes = preview_harley_delphi_build(
        path,
        edits,
        expected_source_sha256=expected_source_sha256,
        allow_checksum_repair=allow_checksum_repair,
    )
    if meta["byte_identical_to_source"]:
        raise ValueError("requested edits produced zero byte changes; nothing to write")
    exp_out = expected_output_sha256.strip()
    if meta["output_sha256"] != exp_out:
        raise ValueError(
            f"output SHA-256 mismatch: expected {exp_out}, got {meta['output_sha256']}"
        )

    out_dir = _research_dir()
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    stem = (
        f"harley-delphi-{_safe_tag(meta['cal_id'])}-{stamp}-"
        f"{meta['output_sha256'][:12]}-{secrets.token_hex(4)}"
    )
    img_path = out_dir / f"{stem}{_output_ext(meta['format'])}"
    manifest_path = out_dir / f"{stem}.json"

    manifest = dict(meta)
    manifest.pop("confirm_phrase_required", None)
    manifest["writes_file"] = True
    manifest["written_utc"] = stamp
    manifest["output_path"] = str(img_path)
    manifest["manifest_path"] = str(manifest_path)

    wrote_img = False
    try:
        _write_exclusive(img_path, out_bytes)
        wrote_img = True
        _write_exclusive(
            manifest_path,
            (json.dumps(manifest, indent=2, ensure_ascii=True) + "\n").encode("utf-8"),
        )
    except FileExistsError as exc:
        if wrote_img:
            img_path.unlink(missing_ok=True)
        raise ValueError(f"refusing to overwrite existing export file: {exc.filename}") from exc
    except BaseException:
        if wrote_img:
            img_path.unlink(missing_ok=True)
        raise
    return manifest


def write_harley_delphi_file(
    source_path: str,
    output_path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    allow_checksum_repair: bool = False,
    force: bool = False,
    manifest_path: str | None = None,
) -> dict[str, Any]:
    """CLI helper: write an edited Harley Delphi copy to an explicit path."""
    abs_src = _require_abs_path(source_path, "source_path")
    abs_dst = _require_abs_path(output_path, "output_path")
    if os.path.realpath(abs_src) == os.path.realpath(abs_dst):
        raise ValueError("refusing to overwrite the source file in place")

    meta, out_bytes = preview_harley_delphi_build(
        abs_src,
        edits,
        expected_source_sha256=expected_source_sha256,
        allow_checksum_repair=allow_checksum_repair,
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
            raise ValueError("refusing to overwrite the source file with manifest")
        man = Path(abs_man)
        man.parent.mkdir(parents=True, exist_ok=True)
        result["manifest_path"] = str(man)
        _write_output(
            man,
            (json.dumps(result, indent=2, ensure_ascii=True) + "\n").encode("utf-8"),
            force=force,
        )
    return result


def extract_harley_delphi_raw(
    path: str,
    *,
    output_path: str | None = None,
    confirm: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Extract the raw calibration (header/VIN/config stripped) from a Centurion ``.ori``."""
    abs_src = _require_abs_path(path, "source_path")
    if output_path is None and confirm != CONFIRM_EXTRACT:
        raise ValueError(f"confirmation phrase must equal {CONFIRM_EXTRACT!r}")

    parsed, cal_bytes = hd.extract_raw_calibration(_read_stable(Path(abs_src)))
    if output_path is not None:
        abs_dst = _require_abs_path(output_path, "output_path")
        if os.path.realpath(abs_src) == os.path.realpath(abs_dst):
            raise ValueError("refusing to overwrite the source .ori file in place")
        dst = Path(abs_dst)
        dst.parent.mkdir(parents=True, exist_ok=True)
    else:
        out_dir = _research_dir()
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        stem = (
            f"harley-delphi-raw-{_safe_tag(parsed.cal_id)}-{stamp}-"
            f"{parsed.cal_sha256[:12]}-{secrets.token_hex(4)}"
        )
        dst = out_dir / f"{stem}.bin"
        force = False

    _write_output(dst, cal_bytes, force=force)
    return {
        "writes_file": True,
        "source_path": abs_src,
        "source_format": parsed.fmt,
        "source_sha256": parsed.sha256,
        "bus": parsed.bus,
        "cal_version": parsed.cal_version,
        "cal_id": parsed.cal_id,
        "raw_format": (
            "raw-can-cal"
            if parsed.bus == "can"
            else (
                "raw-j1850-early"
                if parsed.fmt == "centurion-j1850-early-ori"
                else "raw-j1850-cal"
            )
        ),
        "raw_size": len(cal_bytes),
        "raw_sha256": parsed.cal_sha256,
        "output_path": str(dst),
        "header_and_config_stripped": True,
        "vin_not_read": True,
        "flash_ready": False,
        "hardware_tested": False,
    }


def export_harley_delphi_xdf(
    path: str,
    *,
    output_path: str | None = None,
    title: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Export a TunerPro 1.60 ``.xdf`` for a verified CAN 617/621 or J1850 9/105/127/141 image."""
    abs_path = _require_abs_path(path)
    raw = _read_stable(Path(abs_path))
    rep = hd.verify_image(raw)
    xdf_xml = hd.export_xdf(raw, title=title)
    assert rep.profile is not None and rep.cal_id is not None

    if output_path is not None:
        abs_out = _require_abs_path(output_path, "output_path")
        dst = Path(abs_out)
        dst.parent.mkdir(parents=True, exist_ok=True)
    else:
        out_dir = _research_dir()
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        stem = (
            f"harley-delphi-{_safe_tag(rep.cal_id)}-{stamp}-"
            f"{(rep.cal_sha256 or rep.sha256)[:12]}-{secrets.token_hex(4)}"
        )
        dst = out_dir / f"{stem}.xdf"
        force = False

    _write_output(dst, xdf_xml.encode("utf-8"), force=force)
    return {
        "writes_file": True,
        "source_path": abs_path,
        "source_sha256": rep.sha256,
        "cal_sha256": rep.cal_sha256,
        "format": rep.fmt,
        "cal_version": rep.cal_version,
        "cal_id": rep.cal_id,
        "xdf_path": str(dst),
        "targets_raw_unpacked": True,
        "vin_not_read": True,
        "flash_ready": False,
        "hardware_tested": False,
    }
