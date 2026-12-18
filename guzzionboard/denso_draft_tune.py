"""Local read-only workflow helpers for :mod:`guzzionboard.denso_draft` and
:mod:`guzzionboard.denso_lookup`.

Turns any user-supplied Denso SuperH/M32R (big-endian descriptor lookup table,
e.g. Suzuki/Kawasaki 2000–2010 era) flat binary dump into:

* ``scan`` — locate the descriptor lookup table and list all discovered 2D/3D
  table shapes, axis offsets, element widths, and axis ordering checks (never
  invents table names, checksums, or fitment).
* ``compare`` — diff two equal-size Denso dumps (stock vs edited) against the
  stock dump's descriptor table, classifying changed bytes as inside tables vs
  outside every declared table.
* ``export-xdf`` — emit an unreviewed, shape-and-address-only draft TunerPro
  1.60 ``.xdf`` (``confidence="authored-not-reviewed"``) under
  ``data_root()/research/denso-draft/`` (or ``data_root()/xdfs/`` when
  ``install_to_user_xdfs=True``).
"""
from __future__ import annotations

import hashlib
import secrets
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

from . import changed_sites, denso_draft, denso_lookup, resources
from .ecu_tune import _read_stable
from .hex_image import parse_address
from .triumph_keihin_tune import _require_abs_path, _safe_tag, _write_exclusive, _write_output

RESEARCH_SUBDIR = "denso-draft"


def scan_denso_file(
    path: str,
    *,
    position: int | str | None = None,
    limit: int = 500,
) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    if isinstance(limit, bool) or not isinstance(limit, int) or not (1 <= limit <= 5000):
        raise ValueError("limit must be an integer between 1 and 5000")
    pos = parse_address(position, "position")
    data = _read_stable(Path(abs_path))
    info = denso_lookup.describe(data, position=pos)
    entries = list(info.get("entries") or info.get("tables") or [])
    return {
        "writes_file": False,
        "read_only": True,
        "path": abs_path,
        "bytes": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
        "lookup_table_offset": info.get("offset") or info.get("lookup_table_offset"),
        "entry_count": len(entries),
        "tables": entries[:limit],
        "truncated": len(entries) > limit,
        "summary": {k: v for k, v in info.items() if k not in ("entries", "tables")},
        "note": (
            "Descriptor-table shapes and addresses only — no map names, scaling, "
            "or checksum algorithm are claimed. Does not apply to RH850 inline tables "
            "or 16-bit 68HC916 ECUs."
        ),
    }


def compare_denso_files(
    path: str,
    other_path: str,
    *,
    position: int | str | None = None,
) -> dict[str, Any]:
    abs_stock = _require_abs_path(path)
    abs_edited = _require_abs_path(other_path, "other_path")
    pos = parse_address(position, "position")
    stock = _read_stable(Path(abs_stock))
    edited = _read_stable(Path(abs_edited))
    report = denso_draft.compare_images(stock, edited, position=pos)
    return {
        "writes_file": False,
        "stock_path": abs_stock,
        "edited_path": abs_edited,
        **asdict(report),
    }


def describe_denso_sites(
    path: str,
    other_path: str,
    *,
    position: int | str | None = None,
    gap: int = 4,
) -> dict[str, Any]:
    """Group changed bytes between two equal-size Denso dumps into classified sites."""
    abs_stock = _require_abs_path(path)
    abs_edited = _require_abs_path(other_path, "other_path")
    if isinstance(gap, bool) or not isinstance(gap, int) or not (0 <= gap <= 256):
        raise ValueError("gap must be an integer between 0 and 256")
    pos = parse_address(position, "position")
    stock = _read_stable(Path(abs_stock))
    edited = _read_stable(Path(abs_edited))
    payload = changed_sites.describe_sites(stock, edited, position=pos, gap=gap)
    return {
        "writes_file": False,
        "read_only": True,
        "stock_path": abs_stock,
        "edited_path": abs_edited,
        "stock_sha256": hashlib.sha256(stock).hexdigest(),
        "edited_sha256": hashlib.sha256(edited).hexdigest(),
        "summary_text": changed_sites.summary(payload),
        **payload,
    }


def export_denso_draft_xdf(
    path: str,
    *,
    profile: str = "denso_draft_unidentified",
    family: str = "Denso SuperH/M32R (draft)",
    provenance: str = "Local user-supplied dump descriptor scan (unreviewed, unnamed)",
    title: str | None = None,
    position: int | str | None = None,
    max_tables: int = 512,
    output_path: str | None = None,
    install_to_user_xdfs: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    for label, val in (("profile", profile), ("family", family), ("provenance", provenance)):
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"{label} must be a non-empty string")
    if title is not None and not isinstance(title, str):
        raise ValueError("title must be a string or null")
    if isinstance(max_tables, bool) or not isinstance(max_tables, int) or not (1 <= max_tables <= 512):
        raise ValueError("max_tables must be an integer between 1 and 512")
    if not isinstance(install_to_user_xdfs, bool):
        raise ValueError("install_to_user_xdfs must be a boolean")
    pos = parse_address(position, "position")
    data = _read_stable(Path(abs_path))
    draft = denso_draft.draft_from_image(
        data,
        profile=profile.strip(),
        family=family.strip(),
        provenance=provenance.strip(),
        title=title,
        source=Path(abs_path).name,
        position=pos,
        max_tables=max_tables,
    )
    xml_bytes = draft.to_xdf().encode("utf-8")
    tag = _safe_tag(Path(abs_path).stem)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    if output_path is not None:
        dst = Path(_require_abs_path(output_path, "output_path"))
        dst.parent.mkdir(parents=True, exist_ok=True)
        _write_output(dst, xml_bytes, force=force)
    elif install_to_user_xdfs:
        xdf_dir = resources.data_root() / "xdfs"
        xdf_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        dst = xdf_dir / f"denso-draft-{tag}-{stamp}-{secrets.token_hex(4)}.xdf"
        _write_exclusive(dst, xml_bytes)
    else:
        out_dir = resources.data_root() / "research" / RESEARCH_SUBDIR
        out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        dst = out_dir / f"denso-draft-{tag}-{stamp}-{secrets.token_hex(4)}.xdf"
        _write_exclusive(dst, xml_bytes)
    return {
        "writes_file": True,
        "installed_to_user_xdfs": bool(install_to_user_xdfs and output_path is None),
        "source_path": abs_path,
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "xdf_path": str(dst),
        "xdf_sha256": hashlib.sha256(xml_bytes).hexdigest(),
        "xdf_bytes": len(xml_bytes),
        "description": draft.describe(),
        "tables_emitted": len(draft.tables),
        "evidence": draft.payload.get("evidence"),
        "confidence": draft.payload.get("confidence"),
        "unverified": draft.payload.get("unverified"),
        "flash_ready": False,
        "hardware_tested": False,
    }


def scan_denso_inline(
    path: str,
    *,
    start: int | str = 0,
    end: int | str | None = None,
    byteorder: str = "little",
    min_axis: int = 2,
    max_axis: int = 64,
    require_ordered: bool = True,
    require_aligned_pointers: bool = True,
    limit: int = 500,
    export_xdf: bool = False,
    profile: str = "denso_rh850_inline_unidentified",
    family: str = "Denso RH850 inline (draft)",
    provenance: str = "Local user-supplied dump inline descriptor scan (unreviewed, unnamed)",
    title: str | None = None,
    max_tables: int = 512,
    output_path: str | None = None,
    install_to_user_xdfs: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Scan a Denso image window for interleaved inline descriptors (e.g. RH850)."""
    abs_path = _require_abs_path(path)
    if byteorder not in ("little", "big"):
        raise ValueError("byteorder must be 'little' or 'big'")
    for label, val, lo, hi in (
        ("min_axis", min_axis, 1, 255),
        ("max_axis", max_axis, 1, 255),
        ("limit", limit, 1, 5000),
        ("max_tables", max_tables, 1, 512),
    ):
        if isinstance(val, bool) or not isinstance(val, int) or not (lo <= val <= hi):
            raise ValueError(f"{label} must be an integer between {lo} and {hi}")
    if min_axis > max_axis:
        raise ValueError("min_axis must be <= max_axis")
    for label, val in (
        ("require_ordered", require_ordered),
        ("require_aligned_pointers", require_aligned_pointers),
        ("export_xdf", export_xdf),
        ("install_to_user_xdfs", install_to_user_xdfs),
    ):
        if not isinstance(val, bool):
            raise ValueError(f"{label} must be a boolean")

    data = _read_stable(Path(abs_path))
    s_off = parse_address(start, "start") or 0
    e_off = len(data) if end is None or end == "" else (parse_address(end, "end") or 0)
    if s_off < 0 or e_off > len(data) or s_off >= e_off:
        raise ValueError(f"scan window 0x{s_off:X}..0x{e_off:X} is invalid for {len(data)}-byte image")

    bo = "little" if byteorder == "little" else "big"
    is_le = bo == "little"
    entries = denso_lookup.scan_inline_entries(
        data,
        start=s_off,
        end=e_off,
        byteorder=bo,
        min_axis=min_axis,
        max_axis=max_axis,
        require_ordered=require_ordered,
        require_aligned_pointers=require_aligned_pointers,
    )
    digest = hashlib.sha256(data).hexdigest()
    rows: list[dict[str, Any]] = []
    for entry in entries[:limit]:
        chk = denso_lookup.check_axes(data, entry, byteorder=bo)
        rows.append({**entry.as_dict(), "axes_ordered": bool(chk.get("ordered"))})

    result: dict[str, Any] = {
        "writes_file": False,
        "read_only": not export_xdf,
        "path": abs_path,
        "bytes": len(data),
        "sha256": digest,
        "window_start": f"0x{s_off:X}",
        "window_end": f"0x{e_off:X}",
        "byteorder": bo,
        "entry_count": len(entries),
        "tables": rows,
        "truncated": len(entries) > limit,
        "note": (
            "Inline descriptor-scan candidates only — shapes and addresses, no "
            "map names, scaling, fitment, or checksum claims. Heuristic gating "
            "checks zero padding, pointer bounds, alignment, and monotonic axes."
        ),
    }
    if export_xdf:
        for label, sval in (("profile", profile), ("family", family), ("provenance", provenance)):
            if not isinstance(sval, str) or not sval.strip():
                raise ValueError(f"{label} must be a non-empty string")
        if title is not None and not isinstance(title, str):
            raise ValueError("title must be a string or null")
        if not entries:
            raise ValueError("Inline descriptor scan found no candidate tables; no draft XDF written.")
        src_name = Path(abs_path).name
        table_specs: list[dict[str, Any]] = []
        for entry in entries[:max_tables]:
            spec: dict[str, Any] = {
                "title": entry.table,
                "address": entry.z_address,
                "rows": entry.rows,
                "cols": entry.cols,
                "element_bytes": entry.z_bits // 8,
                "signed": False,
                "little_endian": is_le,
                "units": "",
                "equation": "X",
                "x_axis": {
                    "address": entry.x_address,
                    "element_bytes": entry.x_bits // 8,
                    "little_endian": is_le,
                },
                "source": (
                    f"{src_name}: inline {bo}-endian descriptor at 0x{entry.offset:X}, "
                    f"axes at 0x{entry.x_address:X}"
                    + (f" / 0x{entry.y_address:X}" if entry.y_address is not None else "")
                ),
                "verified": (
                    "inline descriptor candidate (padding, bounds, and axis check only); "
                    "the function this map computes is not identified"
                ),
            }
            if entry.y_address is not None and entry.y_bits is not None:
                spec["y_axis"] = {
                    "address": entry.y_address,
                    "element_bytes": entry.y_bits // 8,
                    "little_endian": is_le,
                }
            table_specs.append(spec)
        payload: dict[str, Any] = {
            "title": title or f"Denso inline draft {profile.strip()} {digest[:8]} - table shapes only",
            "profile": profile.strip(),
            "family": family.strip(),
            "provenance": provenance.strip(),
            "image_sha256": digest,
            "region_size": len(data),
            "tables": table_specs,
            "confidence": "authored-not-reviewed",
            "evidence": {
                "method": "denso-inline-descriptor-scan",
                "byteorder": bo,
                "window_start": s_off,
                "window_end": e_off,
                "descriptors": len(entries),
                "tables_emitted": len(table_specs),
                "image_bytes": len(data),
                "image_sha256": digest,
                "note": denso_draft.DRAFT_NOTE,
            },
            "unverified": [
                "No table name: an inline descriptor states a shape and an address only.",
                "No checksum: nothing in this path certifies an edited image.",
                "No fitment: verify every candidate table against the target ECU.",
            ],
        }
        draft = denso_draft.DraftDefinition(payload=payload)
        xml_bytes = draft.to_xdf().encode("utf-8")
        tag = _safe_tag(Path(abs_path).stem)
        stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
        if output_path is not None:
            dst = Path(_require_abs_path(output_path, "output_path"))
            dst.parent.mkdir(parents=True, exist_ok=True)
            _write_output(dst, xml_bytes, force=force)
        elif install_to_user_xdfs:
            xdf_dir = resources.data_root() / "xdfs"
            xdf_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            dst = xdf_dir / f"denso-inline-{tag}-{stamp}-{secrets.token_hex(4)}.xdf"
            _write_exclusive(dst, xml_bytes)
        else:
            out_dir = resources.data_root() / "research" / RESEARCH_SUBDIR
            out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            dst = out_dir / f"denso-inline-{tag}-{stamp}-{secrets.token_hex(4)}.xdf"
            _write_exclusive(dst, xml_bytes)
        result.update({
            "writes_file": True,
            "installed_to_user_xdfs": bool(install_to_user_xdfs and output_path is None),
            "xdf_path": str(dst),
            "xdf_sha256": hashlib.sha256(xml_bytes).hexdigest(),
            "xdf_bytes": len(xml_bytes),
            "tables_emitted": len(table_specs),
            "confidence": "authored-not-reviewed",
            "flash_ready": False,
            "hardware_tested": False,
        })
    return result
