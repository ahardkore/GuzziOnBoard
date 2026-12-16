"""Local offline workflow helpers for Triumph Keihin TuneECU ``.hex`` files.

Mirrors the bounded, symlink-safe file handling of :mod:`guzzionboard.ecu_tune`
and the atomic research-copy export convention of
``Api.post_tools_ecu_checksum``. Never opens any serial, FTDI, K-Line, or CAN
transport and never claims ECU physical validation (``hardware_tested=False``).
"""
from __future__ import annotations

import json
import os
import secrets
import tempfile
import time
from pathlib import Path
from typing import Any

from . import resources
from .ecu_tune import _read_stable
from .xdfs.triumph import triumph_keihin as tk

CONFIRM_BUILD = "BUILD RESEARCH TRIUMPH HEX"
RESEARCH_SUBDIR = "triumph-hex"


def _require_abs_path(path: Any, label: str = "path") -> str:
    if not isinstance(path, str) or not path or "\x00" in path:
        raise ValueError(f"{label} must be a non-empty string without NUL bytes")
    if not os.path.isabs(path):
        raise ValueError(f"{label} must be an absolute local file path")
    return path


def _safe_tag(value: str) -> str:
    cleaned = "".join(ch for ch in str(value) if ch.isalnum() or ch in ("-", "_"))
    return cleaned[:24] or "map"


def _write_exclusive(path: Path, data: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    fd = os.open(str(path), flags, 0o600)
    try:
        view = memoryview(data)
        written = 0
        while written < len(view):
            written += os.write(fd, view[written:])
    finally:
        os.close(fd)


def _write_output(path: Path, data: bytes, *, force: bool = False) -> None:
    if path.exists() and path.is_dir():
        raise ValueError(f"output path is a directory: {path}")
    if path.is_symlink():
        raise ValueError(f"refusing to write through symlink: {path}")
    if not force:
        _write_exclusive(path, data)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".triumph-hex-", dir=str(path.parent))
    try:
        os.chmod(fd, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _research_dir() -> Path:
    out = resources.data_root() / "research" / RESEARCH_SUBDIR
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    return out


def inspect_triumph_hex(path: str, table: str | None = None) -> dict[str, Any]:
    """Read-only inspection of a local Triumph/KTM Keihin TuneECU ``.hex`` file."""
    abs_path = _require_abs_path(path)
    if table is not None and not isinstance(table, str):
        raise ValueError("table must be a string or null")
    raw = _read_stable(Path(abs_path))
    img = tk.read_image(raw, abs_path)
    payload = img.as_dict(table=table)
    payload["writes_file"] = False
    payload["upstream_source"] = tk.UPSTREAM_SOURCE
    payload["upstream_license"] = tk.UPSTREAM_LICENSE
    return payload


def verify_triumph_hex(path: str) -> dict[str, Any]:
    """Read-only four-point checksum verification of a local TuneECU ``.hex`` file."""
    abs_path = _require_abs_path(path)
    raw = _read_stable(Path(abs_path))
    container = tk.parse_container(raw)
    report = tk.verify_checksums(container)
    return {
        "writes_file": False,
        "path": abs_path,
        "size": container.size,
        "sha256": container.raw_sha256,
        "hdr_family": container.hdr_family,
        "description": container.description,
        "checksums": report.as_dict(),
        "flash_ready": False,
        "hardware_tested": False,
        "upstream_source": tk.UPSTREAM_SOURCE,
        "upstream_license": tk.UPSTREAM_LICENSE,
    }


def preview_triumph_hex_build(
    path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    allow_source_derived_scalars: bool = False,
) -> tuple[dict[str, Any], bytes]:
    """Validate and preview an offline TuneECU ``.hex`` build without writing files."""
    abs_path = _require_abs_path(path)
    raw = _read_stable(Path(abs_path))
    result = tk.apply_edits(
        raw,
        edits,
        expected_source_sha256=expected_source_sha256,
        allow_source_derived_scalars=allow_source_derived_scalars,
    )
    payload = result.metadata_dict()
    payload["writes_file"] = False
    payload["source_path"] = abs_path
    payload["confirm_phrase_required"] = CONFIRM_BUILD
    return payload, result.output_bytes


def export_triumph_hex_build(
    path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str,
    expected_output_sha256: str,
    confirm: str,
    allow_source_derived_scalars: bool = False,
) -> dict[str, Any]:
    """Write a confirmed, hash-pinned offline research copy under ``data_root()``."""
    if confirm != CONFIRM_BUILD:
        raise ValueError(f"confirmation phrase must equal {CONFIRM_BUILD!r}")
    if not isinstance(edits, list) or not edits:
        raise ValueError("build export requires at least one calibration edit")
    if not isinstance(expected_source_sha256, str) or not expected_source_sha256.strip():
        raise ValueError("expected_source_sha256 is required")
    if not isinstance(expected_output_sha256, str) or not expected_output_sha256.strip():
        raise ValueError("expected_output_sha256 is required")

    meta, out_bytes = preview_triumph_hex_build(
        path,
        edits,
        expected_source_sha256=expected_source_sha256,
        allow_source_derived_scalars=allow_source_derived_scalars,
    )
    if meta["change_count"] == 0:
        raise ValueError("all requested edits matched existing values; nothing to write")
    exp_out = expected_output_sha256.strip()
    if meta["output_sha256"] != exp_out:
        raise ValueError(
            f"output SHA-256 mismatch: expected {exp_out}, got {meta['output_sha256']}"
        )

    out_dir = _research_dir()
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    nonce = secrets.token_hex(4)
    stem = (
        f"triumph-hex-{_safe_tag(meta['map_number'])}-"
        f"{stamp}-{meta['output_sha256'][:12]}-{nonce}"
    )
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
        raise ValueError(f"refusing to overwrite existing export file: {exc.filename}") from exc
    except BaseException:
        if wrote_hex:
            hex_path.unlink(missing_ok=True)
        raise
    return manifest


def write_triumph_hex_file(
    source_path: str,
    output_path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    allow_source_derived_scalars: bool = False,
    force: bool = False,
    manifest_path: str | None = None,
) -> dict[str, Any]:
    """CLI helper: write an edited TuneECU ``.hex`` copy to an explicit path."""
    abs_src = _require_abs_path(source_path, "source_path")
    abs_dst = _require_abs_path(output_path, "output_path")
    if os.path.realpath(abs_src) == os.path.realpath(abs_dst):
        raise ValueError("refusing to overwrite the source .hex file in place")

    meta, out_bytes = preview_triumph_hex_build(
        abs_src,
        edits,
        expected_source_sha256=expected_source_sha256,
        allow_source_derived_scalars=allow_source_derived_scalars,
    )
    dst = Path(abs_dst)
    if not dst.parent.exists():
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
        result["manifest_path"] = str(man)
        _write_output(
            man,
            (json.dumps(result, indent=2, ensure_ascii=True) + "\n").encode("utf-8"),
            force=force,
        )
    return result


def export_triumph_xdf(
    path: str,
    *,
    output_dir: str | None = None,
    title: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Export a 64 KiB calibration ``.bin`` and matching TunerPro 1.60 ``.xdf``."""
    abs_path = _require_abs_path(path)
    raw = _read_stable(Path(abs_path))
    container = tk.parse_container(raw)
    xdf_xml, cal_bytes = tk.export_calibration_xdf(raw, title=title)

    if output_dir is not None:
        abs_dir = _require_abs_path(output_dir, "output_dir")
        target_dir = Path(abs_dir)
        target_dir.mkdir(parents=True, exist_ok=True)
        stem = f"triumph-keihin-{_safe_tag(container.map_number)}"
    else:
        target_dir = _research_dir()
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        stem = (
            f"triumph-keihin-{_safe_tag(container.map_number)}-"
            f"{stamp}-{container.raw_sha256[:12]}-{secrets.token_hex(4)}"
        )
        force = False

    xdf_path = target_dir / f"{stem}.xdf"
    bin_path = target_dir / f"{stem}.bin"
    _write_output(xdf_path, xdf_xml.encode("utf-8"), force=force)
    _write_output(bin_path, cal_bytes, force=force)

    spec = tk.EADDR_SPECS.get(container.eaddr_row) if container.eaddr_row is not None else None
    cal_window = (
        f"0x{spec[0]:05X}..0x{spec[1]:05X}"
        if spec is not None
        else "0x50000..0x60000"
    )
    return {
        "writes_file": True,
        "source_path": abs_path,
        "source_sha256": container.raw_sha256,
        "map_number": container.map_number,
        "ident": f"0x{container.ident:08X}",
        "eaddr_row": container.eaddr_row,
        "typ_t": container.typ_t,
        "xdf_path": str(xdf_path),
        "bin_path": str(bin_path),
        "bin_size": len(cal_bytes),
        "cal_window": cal_window,
        "flash_ready": False,
        "hardware_tested": False,
        "note": (
            "Offline 64 KiB calibration window (0xFF-filled gaps) plus matching "
            "TunerPro 1.60 XDF. To emit a checksum-valid TuneECU .hex container, "
            "apply edits via the triumph-hex build tool."
        ),
    }
