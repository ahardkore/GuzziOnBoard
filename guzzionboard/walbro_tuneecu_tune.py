"""Local offline workflow helpers for Walbro ECUA-1 (Benelli) TuneECU ``.hex`` files.

Reuses the bounded symlink-safe reader from :mod:`guzzionboard.ecu_tune` and
atomic ``0600`` exclusive-write helpers from
:mod:`guzzionboard.triumph_keihin_tune`. Never opens any FTDI/serial/CAN
transport and never exposes O2-sensor disable toggles or seed/key logic.
"""
from __future__ import annotations

import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

from . import resources
from . import walbro_tuneecu as wt
from .ecu_tune import _read_stable
from .triumph_keihin_tune import (
    _require_abs_path,
    _safe_tag,
    _write_exclusive,
    _write_output,
)

CONFIRM_BUILD = "BUILD RESEARCH WALBRO HEX"
RESEARCH_SUBDIR = "walbro-tuneecu"


def _research_dir() -> Path:
    out = resources.data_root() / "research" / RESEARCH_SUBDIR
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    return out


def inspect_walbro_hex(path: str, map_name: str | None = None) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    if map_name is not None and not isinstance(map_name, str):
        raise ValueError("map_name must be a string or null")
    return wt.read_image(_read_stable(Path(abs_path)), abs_path).as_dict(
        map_name=map_name
    )


def verify_walbro_hex(path: str) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    rep = wt.verify_checksums(_read_stable(Path(abs_path)))
    return {
        "writes_file": False,
        "path": abs_path,
        "verification": rep.as_dict(),
        "flash_ready": False,
        "hardware_tested": False,
        "live_binary_verified": wt.LIVE_BINARY_VERIFIED,
        "upstream_source": wt.UPSTREAM_SOURCE,
    }


def preview_walbro_hex_build(
    path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    allow_checksum_repair: bool = False,
) -> tuple[dict[str, Any], bytes]:
    abs_path = _require_abs_path(path)
    res = wt.apply_edits(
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


def export_walbro_hex_build(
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
        raise ValueError(
            "build export requires at least one edit (or allow_checksum_repair)"
        )
    if not isinstance(expected_source_sha256, str) or not expected_source_sha256.strip():
        raise ValueError("expected_source_sha256 is required")
    if not isinstance(expected_output_sha256, str) or not expected_output_sha256.strip():
        raise ValueError("expected_output_sha256 is required")

    meta, out_bytes = preview_walbro_hex_build(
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
    tag = _safe_tag(meta["walbro_id"] or meta["map_id"] or meta["ident"])
    stem = f"walbro-{tag}-{stamp}-{meta['output_sha256'][:12]}-{secrets.token_hex(4)}"
    hex_path = out_dir / f"{stem}.hex"
    manifest_path = out_dir / f"{stem}.json"

    manifest = dict(meta)
    manifest.pop("confirm_phrase_required", None)
    manifest["writes_file"] = True
    manifest["written_utc"] = stamp
    manifest["output_path"] = str(hex_path)
    manifest["manifest_path"] = str(manifest_path)

    wrote_hex = False
    try:
        _write_exclusive(hex_path, out_bytes)
        wrote_hex = True
        _write_exclusive(
            manifest_path,
            (json.dumps(manifest, indent=2, ensure_ascii=True) + "\n").encode("utf-8"),
        )
    except FileExistsError as exc:
        if wrote_hex:
            hex_path.unlink(missing_ok=True)
        raise ValueError(
            f"refusing to overwrite existing export file: {exc.filename}"
        ) from exc
    except BaseException:
        if wrote_hex:
            hex_path.unlink(missing_ok=True)
        raise
    return manifest


def write_walbro_hex_file(
    source_path: str,
    output_path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    allow_checksum_repair: bool = False,
    force: bool = False,
    manifest_path: str | None = None,
) -> dict[str, Any]:
    """CLI helper: write an edited Walbro ``.hex`` copy to an explicit path."""
    abs_src = _require_abs_path(source_path, "source_path")
    abs_dst = _require_abs_path(output_path, "output_path")
    if os.path.realpath(abs_src) == os.path.realpath(abs_dst):
        raise ValueError("refusing to overwrite the source .hex file in place")

    meta, out_bytes = preview_walbro_hex_build(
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
            raise ValueError("refusing to overwrite the source .hex file with manifest")
        man = Path(abs_man)
        man.parent.mkdir(parents=True, exist_ok=True)
        result["manifest_path"] = str(man)
        _write_output(
            man,
            (json.dumps(result, indent=2, ensure_ascii=True) + "\n").encode("utf-8"),
            force=force,
        )
    return result


def export_walbro_xdf(
    path: str,
    *,
    output_dir: str | None = None,
    title: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Export the 64 KiB calibration ``.bin`` and matching TunerPro 1.60 ``.xdf``."""
    abs_path = _require_abs_path(path)
    raw = _read_stable(Path(abs_path))
    img = wt.read_image(raw, abs_path)
    xdf_xml, cal_bytes = wt.export_calibration_xdf(raw, title=title)
    assert img.layout is not None

    tag = _safe_tag(
        img.container.walbro_id or img.container.map_id or f"0x{img.container.ident:08X}"
    )
    if output_dir is not None:
        abs_dir = _require_abs_path(output_dir, "output_dir")
        target_dir = Path(abs_dir)
        target_dir.mkdir(parents=True, exist_ok=True)
        stem = f"walbro-{tag}"
    else:
        target_dir = _research_dir()
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        stem = (
            f"walbro-{tag}-{stamp}-{img.container.raw_sha256[:12]}-"
            f"{secrets.token_hex(4)}"
        )
        force = False

    xdf_path = target_dir / f"{stem}.xdf"
    bin_path = target_dir / f"{stem}.bin"
    _write_output(xdf_path, xdf_xml.encode("utf-8"), force=force)
    _write_output(bin_path, cal_bytes, force=force)

    return {
        "writes_file": True,
        "source_path": abs_path,
        "source_sha256": img.container.raw_sha256,
        "walbro_id": img.container.walbro_id,
        "map_id": img.container.map_id,
        "ident": f"0x{img.container.ident:08X}",
        "make": img.layout.make,
        "eaddr_row": img.layout.eaddr_row,
        "typ_t": img.layout.typ_t,
        "has_map1": img.layout.has_map1,
        "xdf_path": str(xdf_path),
        "bin_path": str(bin_path),
        "bin_size": len(cal_bytes),
        "cal_window": f"0x{wt.CAL_BASE:05X}..0x{wt.CAL_END:05X}",
        "flash_cal_checksum": f"0x{img.checksums.flash_cal_checksum:04X}",
        "flash_ready": False,
        "hardware_tested": False,
        "live_binary_verified": wt.LIVE_BINARY_VERIFIED,
        "note": (
            "Offline 64 KiB calibration window (0x10000..0x20000, 0xFF-filled gaps) "
            "plus matching TunerPro 1.60 XDF (column-major 32x16 2D maps, BE16 words). "
            "The 0x1FFFE flash calibration checksum is synthesized by TuneECU during "
            "flashing and is not stored inside the .hex container. To emit a "
            "trailer-valid TuneECU .hex container, apply edits via the walbro-hex build tool."
        ),
    }
