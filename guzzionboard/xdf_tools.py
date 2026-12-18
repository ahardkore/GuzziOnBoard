"""Offline local-XDF utility suite.

Exposes already-implemented internal helpers plus two clean-room utilities over
a uniform symlink-safe, size-bounded offline interface:

- ``audit``: runs :func:`xdf_audit.audit_xdf` (and ``audit_against_image`` when
  ``image_path`` is provided) plus :func:`xdf_audit.verdict`.
- ``decrypt-inspect``: runs :func:`xdf_decrypt.describe` (read-only).
- ``decrypt``: runs :func:`xdf_decrypt.decrypt` (built-in public seed or caller
  password) and writes a separate plain XML copy under
  ``data_root()/research/xdf-tools/`` (or ``data_root()/xdfs/`` if opted in).
- ``diff``: structural comparison between two ``.xdf`` files (tables, constants,
  flags) reporting added, removed, and changed items with address deltas.
- ``relocate``: byte-exact Z-table (and independently unique embedded-axis)
  relocation from ``source_image_path`` to ``target_image_path``. Refuses tiny
  or low-entropy/uniform payloads (default ``min_bytes >= 16``,
  ``min_distinct_bytes >= 4``) and never auto-picks among multiple matches.
  Optional ``export_xdf=True`` emits a review-only draft XDF containing only
  ``unique`` matches.
- ``verify-sum10``: wraps :func:`tunerpro.verify_sum10` (``SUM1.0``,
  ``TWOSCOMP1.0``, ``ONESCOMP1.0``) over an operator-specified image range.
"""

from __future__ import annotations

import hashlib
import os
import secrets
import stat
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

from . import maps, resources, tunerpro, xdf_audit, xdf_decrypt
from .ecu_tune import _identity
from .hex_image import parse_address
from .triumph_keihin_tune import _require_abs_path, _safe_tag, _write_exclusive, _write_output

MAX_XDF_BYTES = 32 * 1024 * 1024
MAX_IMAGE_BYTES = 16 * 1024 * 1024
RESEARCH_SUBDIR = "xdf-tools"


class XdfToolsError(ValueError):
    """Raised when an XDF utility request is invalid or unsafe."""


def _read_regular_bytes(path: Path, *, limit: int, label: str) -> bytes:
    try:
        before = path.lstat()
    except OSError as exc:
        raise XdfToolsError(f"Cannot read {label} {path}: {exc}") from exc
    if stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(before.st_mode):
        raise XdfToolsError(f"{label} must be a regular, non-symlink file: {path}")
    if before.st_size > limit:
        raise XdfToolsError(f"{label} exceeds {limit // (1024 * 1024)} MiB limit")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise XdfToolsError(f"Cannot open {label} {path}: {exc}") from exc
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or _identity(before) != _identity(opened):
            raise XdfToolsError(f"{label} changed while opening")
        if opened.st_size > limit:
            raise XdfToolsError(f"{label} exceeds {limit // (1024 * 1024)} MiB limit")
        data = stream.read(limit + 1)
        if len(data) > limit:
            raise XdfToolsError(f"{label} exceeds {limit // (1024 * 1024)} MiB limit")
        if (
            _identity(opened) != _identity(os.fstat(stream.fileno()))
            or _identity(opened) != _identity(path.lstat())
            or len(data) != opened.st_size
        ):
            raise XdfToolsError(f"{label} changed while reading")
    return data


def _parse_xdf_bytes(data: bytes, label: str) -> maps.XdfFile:
    try:
        plain = xdf_decrypt.decrypt(data).data if xdf_decrypt.is_encrypted(data) else data
        try:
            text = plain.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = plain.decode("latin-1")
        return maps.XdfFile.from_string(text)
    except Exception as exc:
        raise XdfToolsError(f"Cannot parse XDF {label}: {exc}") from exc


def _load_local_xdf(abs_path: str) -> tuple[maps.XdfFile, bytes]:
    data = _read_regular_bytes(Path(abs_path), limit=MAX_XDF_BYTES, label="XDF")
    return _parse_xdf_bytes(data, abs_path), data


def audit_xdf_file(
    path: str,
    *,
    image_path: str | None = None,
    address_base: int | str = 0,
) -> dict[str, Any]:
    """Run ``xdf_audit`` (structure-only, or against a supplied binary image)."""
    abs_xdf = _require_abs_path(path, "path")
    xdf_bytes = _read_regular_bytes(Path(abs_xdf), limit=MAX_XDF_BYTES, label="XDF")
    base = parse_address(address_base, "address_base") or 0
    if image_path:
        abs_img = _require_abs_path(image_path, "image_path")
        img_bytes = _read_regular_bytes(Path(abs_img), limit=MAX_IMAGE_BYTES, label="image")
        report = xdf_audit.audit_against_image(abs_xdf, abs_img, address_base=base)
        report["image_sha256"] = hashlib.sha256(img_bytes).hexdigest()
    else:
        report = xdf_audit.audit_xdf(abs_xdf)
    return {
        "writes_file": False,
        "source_path": abs_xdf,
        "source_sha256": hashlib.sha256(xdf_bytes).hexdigest(),
        "verdict": xdf_audit.verdict(report),
        "report": report,
        "flash_ready": False,
        "hardware_tested": False,
    }


def inspect_xdf_encryption(path: str) -> dict[str, Any]:
    """Inspect whether a local ``.xdf`` is plain XML or encrypted (read-only)."""
    abs_path = _require_abs_path(path, "path")
    raw = _read_regular_bytes(Path(abs_path), limit=MAX_XDF_BYTES, label="XDF")
    info = xdf_decrypt.describe(raw)
    return {
        "writes_file": False,
        "source_path": abs_path,
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "source_bytes": len(raw),
        "is_plain_xdf": xdf_decrypt.is_plain_xdf(raw),
        "is_encrypted": xdf_decrypt.is_encrypted(raw),
        **info,
        "flash_ready": False,
        "hardware_tested": False,
    }


def decrypt_xdf_file(
    path: str,
    *,
    password: str | None = None,
    install_to_user_xdfs: bool = False,
    output_path: str | None = None,
    force: bool = False,
    tag: str = "decrypted",
) -> dict[str, Any]:
    """Decrypt a local encrypted ``.xdf`` into a separate file (never overwrites source)."""
    abs_path = _require_abs_path(path, "path")
    raw = _read_regular_bytes(Path(abs_path), limit=MAX_XDF_BYTES, label="XDF")
    if xdf_decrypt.is_plain_xdf(raw):
        raise XdfToolsError("XDF is already plain XML; nothing to decrypt.")
    try:
        dec = xdf_decrypt.decrypt(raw, password=password or None)
    except Exception as exc:
        raise XdfToolsError(f"Decryption failed: {exc}") from exc
    plain = dec.data
    try:
        parsed = _parse_xdf_bytes(plain, "decrypted output")
        table_count = len(parsed.tables)
        const_count = len(parsed.constants)
        flag_count = len(parsed.flags)
    except XdfToolsError as exc:
        raise XdfToolsError(f"Decrypted output did not parse as a valid XDF: {exc}") from exc

    safe = _safe_tag(tag or Path(abs_path).stem)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    if output_path is not None:
        dst = Path(_require_abs_path(output_path, "output_path"))
        if dst.resolve() == Path(abs_path).resolve():
            raise XdfToolsError("output_path must not overwrite the source XDF")
        dst.parent.mkdir(parents=True, exist_ok=True)
        _write_output(dst, plain, force=force)
    elif install_to_user_xdfs:
        xdf_dir = resources.data_root() / "xdfs"
        xdf_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        dst = xdf_dir / f"xdf-{safe}-{stamp}-{secrets.token_hex(4)}.xdf"
        _write_exclusive(dst, plain)
    else:
        out_dir = resources.data_root() / "research" / RESEARCH_SUBDIR
        out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        dst = out_dir / f"xdf-{safe}-{stamp}-{secrets.token_hex(4)}.xdf"
        _write_exclusive(dst, plain)

    return {
        "writes_file": True,
        "installed_to_user_xdfs": bool(install_to_user_xdfs and output_path is None),
        "source_path": abs_path,
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "xdf_path": str(dst),
        "xdf_sha256": hashlib.sha256(plain).hexdigest(),
        "xdf_bytes": len(plain),
        "method": dec.method,
        "tables": table_count,
        "constants": const_count,
        "flags": flag_count,
        "flash_ready": False,
        "hardware_tested": False,
    }


def _index_xdf_items(xdf: maps.XdfFile) -> dict[tuple[str, str, int], dict[str, Any]]:
    seen: dict[tuple[str, str], int] = {}
    out: dict[tuple[str, str, int], dict[str, Any]] = {}

    def _put(kind: str, title: str, payload: dict[str, Any]) -> None:
        norm = title.strip().casefold()
        occ = seen.get((kind, norm), 0)
        seen[(kind, norm)] = occ + 1
        out[(kind, norm, occ)] = {"kind": kind, "title": title, **payload}

    for tbl in xdf.tables:
        e = tbl.embedded
        if e is None:
            continue
        _put("table", tbl.title, {
            "category": tbl.category or "",
            "address": e.address,
            "size_bits": e.size_bits,
            "rows": e.rows or (tbl.y.count if tbl.y else 1),
            "cols": e.cols or (tbl.x.count if tbl.x else 1),
            "signed": e.signed,
            "little_endian": e.little_endian,
            "column_major": e.column_major,
            "is_float": e.is_float,
            "equation": tbl.math or "X",
            "units": tbl.units or "",
            "x_count": tbl.x.count if tbl.x else 0,
            "x_address": tbl.x.embedded.address if (tbl.x and tbl.x.embedded) else None,
            "y_count": tbl.y.count if tbl.y else 0,
            "y_address": tbl.y.embedded.address if (tbl.y and tbl.y.embedded) else None,
        })
    for const in xdf.constants:
        e = const.embedded
        if e is None:
            continue
        _put("constant", const.title, {
            "category": const.category or "",
            "address": e.address,
            "size_bits": e.size_bits,
            "signed": e.signed,
            "little_endian": e.little_endian,
            "is_float": e.is_float,
            "equation": const.math or "X",
            "units": const.units or "",
        })
    for flag in xdf.flags:
        e = flag.embedded
        if e is None:
            continue
        _put("flag", flag.title, {
            "category": flag.category or "",
            "address": e.address,
            "size_bits": e.size_bits,
            "mask": f"0x{flag.mask:X}",
        })
    return out


def diff_xdf_files(path: str, other_path: str, *, limit: int = 500) -> dict[str, Any]:
    """Compare two local ``.xdf`` definitions structurally by ``(kind, title)``."""
    abs_a = _require_abs_path(path, "path")
    abs_b = _require_abs_path(other_path, "other_path")
    if not (1 <= limit <= 10000):
        raise XdfToolsError("limit must be between 1 and 10000")
    xdf_a, raw_a = _load_local_xdf(abs_a)
    xdf_b, raw_b = _load_local_xdf(abs_b)
    idx_a = _index_xdf_items(xdf_a)
    idx_b = _index_xdf_items(xdf_b)

    added: list[dict[str, Any]] = []
    removed: list[dict[str, Any]] = []
    changed: list[dict[str, Any]] = []
    unchanged = 0

    for key in sorted(set(idx_a) | set(idx_b)):
        in_a = key in idx_a
        in_b = key in idx_b
        if in_a and not in_b:
            item = idx_a[key]
            removed.append({"kind": item["kind"], "title": item["title"], "address": f"0x{item['address']:X}"})
        elif in_b and not in_a:
            item = idx_b[key]
            added.append({"kind": item["kind"], "title": item["title"], "address": f"0x{item['address']:X}"})
        else:
            a, b = idx_a[key], idx_b[key]
            diffs: dict[str, Any] = {}
            for field_name in sorted(set(a) | set(b)):
                if field_name in ("kind", "title"):
                    continue
                if a.get(field_name) != b.get(field_name):
                    va, vb = a.get(field_name), b.get(field_name)
                    if field_name.endswith("address"):
                        diffs[field_name] = {
                            "before": f"0x{va:X}" if isinstance(va, int) else None,
                            "after": f"0x{vb:X}" if isinstance(vb, int) else None,
                        }
                        if isinstance(va, int) and isinstance(vb, int):
                            diffs[f"{field_name}_delta"] = vb - va
                    else:
                        diffs[field_name] = {"before": va, "after": vb}
            if diffs:
                changed.append({"kind": a["kind"], "title": a["title"], "changes": diffs})
            else:
                unchanged += 1

    return {
        "writes_file": False,
        "left_path": abs_a,
        "left_sha256": hashlib.sha256(raw_a).hexdigest(),
        "left_title": xdf_a.title,
        "left_items": len(idx_a),
        "right_path": abs_b,
        "right_sha256": hashlib.sha256(raw_b).hexdigest(),
        "right_title": xdf_b.title,
        "right_items": len(idx_b),
        "unchanged_count": unchanged,
        "added_count": len(added),
        "removed_count": len(removed),
        "changed_count": len(changed),
        "added": added[:limit],
        "removed": removed[:limit],
        "changed": changed[:limit],
        "truncated": any(len(lst) > limit for lst in (added, removed, changed)),
        "flash_ready": False,
        "hardware_tested": False,
    }


def _find_exact_matches(haystack: bytes, needle: bytes, *, max_hits: int) -> tuple[list[int], bool]:
    hits: list[int] = []
    start = 0
    while True:
        pos = haystack.find(needle, start)
        if pos == -1:
            return hits, False
        hits.append(pos)
        if len(hits) >= max_hits:
            more = haystack.find(needle, pos + 1) != -1
            return hits, more
        start = pos + 1


def _encode_embedded_flags(emb: maps.Embedded, *, default_little_endian: bool = False) -> str:
    le = default_little_endian if emb.little_endian is None else bool(emb.little_endian)
    if emb.is_float:
        flags = 0x10000 | (0x02 if le else 0x00) | (0x04 if emb.column_major else 0x00)
        return f"0x{flags:X}"
    flags = (
        (0x01 if emb.signed else 0x00)
        | (0x02 if (emb.size_bits > 8 and le) else 0x00)
        | (0x04 if emb.column_major else 0x00)
    )
    return f"0x{flags:02X}"


def _relocate_slice(
    src: bytes,
    dst: bytes,
    addr: int,
    byte_len: int,
    *,
    source_base: int,
    min_bytes: int,
    min_distinct: int,
    max_hits: int,
) -> dict[str, Any]:
    off = addr - source_base
    if off < 0 or off + byte_len > len(src):
        return {"status": "skipped", "reason": f"source slice 0x{addr:X}+{byte_len} out of bounds"}
    if byte_len < min_bytes:
        return {"status": "skipped", "reason": f"payload {byte_len} B < min_bytes {min_bytes}"}
    payload = src[off : off + byte_len]
    distinct = len(set(payload))
    if distinct < min_distinct:
        return {"status": "skipped", "reason": f"only {distinct} distinct byte(s) < {min_distinct} (too uniform)"}
    hits, more = _find_exact_matches(dst, payload, max_hits=max_hits)
    if len(hits) == 0:
        return {"status": "not_found", "bytes": byte_len, "distinct_bytes": distinct}
    if len(hits) == 1 and not more:
        return {
            "status": "unique",
            "bytes": byte_len,
            "distinct_bytes": distinct,
            "source_offset": off,
            "target_offset": hits[0],
            "delta": hits[0] - off,
        }
    return {
        "status": "ambiguous",
        "bytes": byte_len,
        "distinct_bytes": distinct,
        "hit_count": len(hits),
        "has_more_hits": more,
        "candidate_offsets": [f"0x{h:X}" for h in hits],
    }


def relocate_xdf_tables(
    xdf_path: str,
    source_image_path: str,
    target_image_path: str,
    *,
    source_base: int | str = 0,
    target_base: int | str = 0,
    min_bytes: int = 16,
    min_distinct_bytes: int = 4,
    max_hits: int = 10,
    export_xdf: bool = False,
    install_to_user_xdfs: bool = False,
    output_path: str | None = None,
    force: bool = False,
    tag: str = "relocated",
) -> dict[str, Any]:
    """Search ``target_image_path`` for byte-exact matches of XDF table payloads."""
    abs_xdf = _require_abs_path(xdf_path, "path")
    abs_src = _require_abs_path(source_image_path, "source_image_path")
    abs_dst = _require_abs_path(target_image_path, "target_image_path")
    s_base = parse_address(source_base, "source_base") or 0
    t_base = parse_address(target_base, "target_base") or 0
    if not (4 <= int(min_bytes) <= 4096):
        raise XdfToolsError("min_bytes must be between 4 and 4096")
    if not (1 <= int(min_distinct_bytes) <= 256):
        raise XdfToolsError("min_distinct_bytes must be between 1 and 256")
    if not (2 <= int(max_hits) <= 100):
        raise XdfToolsError("max_hits must be between 2 and 100")

    xdf, raw_xdf = _load_local_xdf(abs_xdf)
    src = _read_regular_bytes(Path(abs_src), limit=MAX_IMAGE_BYTES, label="source image")
    dst = _read_regular_bytes(Path(abs_dst), limit=MAX_IMAGE_BYTES, label="target image")

    results: list[dict[str, Any]] = []
    counts = {"unique": 0, "ambiguous": 0, "not_found": 0, "skipped": 0}
    xml_tables: list[str] = []
    categories: dict[str, int] = {}
    uid = 1
    max_end = 0

    for tbl in xdf.tables:
        e = tbl.embedded
        if e is None:
            results.append({"title": tbl.title, "status": "skipped", "reason": "missing EMBEDDEDDATA"})
            counts["skipped"] += 1
            continue
        if e.size_bits not in (8, 16, 32):
            rec: dict[str, Any] = {"title": tbl.title, "status": "skipped", "reason": f"unsupported width {e.size_bits}"}
            results.append(rec)
            counts["skipped"] += 1
            continue
        if not e.is_contiguous():
            results.append({"title": tbl.title, "status": "skipped", "reason": "non-contiguous element stride"})
            counts["skipped"] += 1
            continue
        rows_n = max(1, e.rows or (tbl.y.count if tbl.y else 1))
        cols_n = max(1, e.cols or (tbl.x.count if tbl.x else 1))
        byte_len = rows_n * cols_n * (e.size_bits // 8)
        z_res = _relocate_slice(
            src, dst, e.address, byte_len,
            source_base=s_base,
            min_bytes=int(min_bytes),
            min_distinct=int(min_distinct_bytes),
            max_hits=int(max_hits),
        )
        status = z_res["status"]
        counts[status] += 1
        entry: dict[str, Any] = {
            "title": tbl.title,
            "size": f"{cols_n}x{rows_n}",
            "source_address": f"0x{e.address:X}",
            **z_res,
        }
        if status == "unique":
            t_addr = z_res["target_offset"] + t_base
            entry["target_address"] = f"0x{t_addr:X}"
            max_end = max(max_end, z_res["target_offset"] + byte_len)
            axis_notes: dict[str, Any] = {}
            relocated_axes: dict[str, int | None] = {"x": None, "y": None}
            for ax_id, ax, ax_cnt in (("x", tbl.x, cols_n), ("y", tbl.y, rows_n)):
                if ax and ax.embedded and ax.embedded.size_bits in (8, 16, 32):
                    ae = ax.embedded
                    a_len = ax_cnt * (ae.size_bits // 8)
                    a_res = _relocate_slice(
                        src, dst, ae.address, a_len,
                        source_base=s_base,
                        min_bytes=max(4, min(int(min_bytes), a_len)),
                        min_distinct=max(2, min(int(min_distinct_bytes), 3)),
                        max_hits=int(max_hits),
                    )
                    if a_res["status"] == "unique":
                        ax_t_addr = int(a_res["target_offset"]) + t_base
                        relocated_axes[ax_id] = ax_t_addr
                        axis_notes[ax_id] = {"status": "unique", "target_address": f"0x{ax_t_addr:X}", "delta": a_res["delta"]}
                    else:
                        axis_notes[ax_id] = {"status": a_res["status"], "reason": a_res.get("reason", "not uniquely matched; omitted from draft axis address")}
            if axis_notes:
                entry["axes"] = axis_notes
            if export_xdf:
                cat_xml = ""
                if tbl.category:
                    ci = categories.setdefault(tbl.category, len(categories))
                    cat_xml = f'    <CATEGORYMEM index="0" category="{ci + 1}" />'
                lines = [
                    f'  <XDFTABLE uniqueid="0x{uid:X}">',
                    f"    <title>{_xml_escape(tbl.title)}</title>",
                ]
                if cat_xml:
                    lines.append(cat_xml)
                for ax_id, ax, ax_cnt in (("x", tbl.x, cols_n), ("y", tbl.y, rows_n)):
                    lines.append(f'    <XDFAXIS id="{ax_id}">')
                    rel_ax_addr = relocated_axes[ax_id]
                    if ax and ax.embedded and rel_ax_addr is not None:
                        ae = ax.embedded
                        lines.append(
                            f'      <EMBEDDEDDATA mmedtypeflags="{_encode_embedded_flags(ae, default_little_endian=xdf.little_endian)}" '
                            f'mmedaddress="0x{rel_ax_addr:X}" mmedelementsizebits="{ae.size_bits}" '
                            f'mmedcolcount="{ax_cnt}" mmedmajorstridebits="0" mmedminorstridebits="0" />'
                        )
                        lines.append(f"      <indexcount>{ax_cnt}</indexcount>")
                        if ax.units:
                            lines.append(f"      <units>{_xml_escape(ax.units)}</units>")
                        lines.append(f'      <MATH equation="{_xml_escape(ax.math or "X")}"><VAR id="X" /></MATH>')
                    else:
                        lines.append(f"      <indexcount>{ax_cnt}</indexcount>")
                        if ax and ax.units:
                            lines.append(f"      <units>{_xml_escape(ax.units)}</units>")
                        lines.append('      <embedinfo type="1" />')
                        for idx_i in range(ax_cnt):
                            lbl = str(ax.labels[idx_i]) if (ax and ax.labels and idx_i < len(ax.labels)) else str(idx_i)
                            lines.append(f'      <LABEL index="{idx_i}" value="{_xml_escape(lbl)}" />')
                        lines.append('      <MATH equation="X"><VAR id="X" /></MATH>')
                    lines.append("    </XDFAXIS>")
                lines.append('    <XDFAXIS id="z">')
                lines.append(
                    f'      <EMBEDDEDDATA mmedtypeflags="{_encode_embedded_flags(e, default_little_endian=xdf.little_endian)}" '
                    f'mmedaddress="0x{t_addr:X}" mmedelementsizebits="{e.size_bits}" '
                    f'mmedrowcount="{rows_n}" mmedcolcount="{cols_n}" '
                    f'mmedmajorstridebits="0" mmedminorstridebits="0" />'
                )
                if tbl.units:
                    lines.append(f"      <units>{_xml_escape(tbl.units)}</units>")
                lines.append(f"      <decimalpl>{tbl.decimalpl if tbl.decimalpl is not None else 2}</decimalpl>")
                lines.append(f'      <MATH equation="{_xml_escape(tbl.math or "X")}"><VAR id="X" /></MATH>')
                lines.append("    </XDFAXIS>")
                lines.append("  </XDFTABLE>")
                xml_tables.append("\n".join(lines))
                uid += 1
        results.append(entry)

    out: dict[str, Any] = {
        "writes_file": False,
        "installed_to_user_xdfs": False,
        "xdf_source_path": abs_xdf,
        "xdf_source_sha256": hashlib.sha256(raw_xdf).hexdigest(),
        "source_image_path": abs_src,
        "source_image_sha256": hashlib.sha256(src).hexdigest(),
        "target_image_path": abs_dst,
        "target_image_sha256": hashlib.sha256(dst).hexdigest(),
        "min_bytes": int(min_bytes),
        "min_distinct_bytes": int(min_distinct_bytes),
        "counts": counts,
        "total_tables": len(xdf.tables),
        "results": results[:500],
        "truncated": len(results) > 500,
        "review_status": "authored-not-reviewed",
        "warning": (
            "Byte-exact matches do not prove semantic equivalence, ECU fitment, or checksum coverage. "
            "Ambiguous, tiny, or low-entropy tables are never auto-relocated; embedded axes without a unique match fall back to labels/ordinals."
        ),
        "flash_ready": False,
        "hardware_tested": False,
    }

    if export_xdf:
        if not xml_tables:
            raise XdfToolsError("No uniquely relocated tables to export; no XDF written.")
        region_size = max(len(dst), max_end, 0x1000)
        hdr = [
            '<XDFFORMAT version="1.60">',
            "  <XDFHEADER>",
            "    <flags>0x1</flags>",
            "    <fileversion>0.1-relocated-draft</fileversion>",
            f"    <deftitle>{_xml_escape((xdf.title or Path(abs_xdf).stem) + ' (relocated draft)')}</deftitle>",
            "    <description>authored-not-reviewed: byte-exact relocation of unique table payloads only. Verify every table and axis before use.</description>",
            "    <author>GuzziOnBoard xdf_tools relocate</author>",
            '    <BASEOFFSET offset="0" subtract="0" />',
            f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{region_size:X}" regionflags="0x0" name="Binary File" desc="Relocated draft" />',
        ]
        for cat_name, ci in categories.items():
            hdr.append(f'    <CATEGORY index="0x{ci:X}" name="{_xml_escape(cat_name)}" />')
        hdr.append("  </XDFHEADER>")
        xdf_xml = "\n".join(hdr + xml_tables + ["</XDFFORMAT>", ""])
        xml_bytes = xdf_xml.encode("utf-8")
        try:
            maps.XdfFile.from_string(xdf_xml)
        except Exception as exc:
            raise XdfToolsError(f"Generated relocated XDF failed self-check: {exc}") from exc
        safe = _safe_tag(tag or Path(abs_xdf).stem)
        stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
        if output_path is not None:
            dst_path = Path(_require_abs_path(output_path, "output_path"))
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            _write_output(dst_path, xml_bytes, force=force)
        elif install_to_user_xdfs:
            xdf_dir = resources.data_root() / "xdfs"
            xdf_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            dst_path = xdf_dir / f"relocated-{safe}-{stamp}-{secrets.token_hex(4)}.xdf"
            _write_exclusive(dst_path, xml_bytes)
        else:
            out_dir = resources.data_root() / "research" / RESEARCH_SUBDIR
            out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            dst_path = out_dir / f"relocated-{safe}-{stamp}-{secrets.token_hex(4)}.xdf"
            _write_exclusive(dst_path, xml_bytes)
        out["writes_file"] = True
        out["installed_to_user_xdfs"] = bool(install_to_user_xdfs and output_path is None)
        out["xdf_path"] = str(dst_path)
        out["xdf_sha256"] = hashlib.sha256(xml_bytes).hexdigest()
        out["xdf_bytes"] = len(xml_bytes)
        out["tables_emitted"] = len(xml_tables)

    return out


def verify_xdf_sum10(
    image_path: str,
    *,
    data_start: int | str,
    data_end: int | str,
    store_address: int | str,
    data_size_bits: int = 16,
    store_size_bits: int = 16,
    little_endian: bool = False,
    mode: str = "sum",
) -> dict[str, Any]:
    """Verify a TunerPro ``SUM1.0`` / ``TWOSCOMP1.0`` / ``ONESCOMP1.0`` region."""
    abs_img = _require_abs_path(image_path, "image_path")
    data = _read_regular_bytes(Path(abs_img), limit=MAX_IMAGE_BYTES, label="image")
    start = parse_address(data_start, "data_start")
    end = parse_address(data_end, "data_end")
    store = parse_address(store_address, "store_address")
    if start is None or end is None or store is None:
        raise XdfToolsError("data_start, data_end, and store_address are required")
    mode_norm = str(mode or "sum").strip().lower()
    if mode_norm not in ("sum", "twos", "ones"):
        raise XdfToolsError("mode must be 'sum', 'twos', or 'ones'")
    try:
        res = tunerpro.verify_sum10(
            data,
            data_start=start,
            data_end=end,
            data_size_bits=int(data_size_bits),
            store_address=store,
            store_size_bits=int(store_size_bits),
            little_endian=bool(little_endian),
            mode=mode_norm,
        )
    except Exception as exc:
        raise XdfToolsError(f"SUM1.0 verification failed: {exc}") from exc
    payload = asdict(res)
    payload["computed_hex"] = f"0x{res.computed:X}"
    payload["stored_hex"] = f"0x{res.stored:X}" if res.stored is not None else None
    return {
        "writes_file": False,
        "image_path": abs_img,
        "image_sha256": hashlib.sha256(data).hexdigest(),
        "image_bytes": len(data),
        "mode": mode_norm,
        "data_start": f"0x{start:X}",
        "data_end": f"0x{end:X}",
        "store_address": f"0x{store:X}",
        "check": payload,
        "note": "Read-only verification of TunerPro TPChecksumPlugin SUM1.0 semantics (stored word is NOT excluded from the summed range).",
        "flash_ready": False,
        "hardware_tested": False,
    }


def export_xdf_values_csv(
    path: str,
    image_path: str,
    *,
    address_base: int | str = 0,
    table: str | None = None,
    include_constants: bool = True,
    output_path: str | None = None,
    force: bool = False,
    tag: str = "values",
) -> dict[str, Any]:
    """Render calibrated table/constant values for ``path`` + ``image_path`` to CSV."""
    import csv
    import io

    from . import csvsafe
    from .firmware import FirmwareImage

    abs_xdf = _require_abs_path(path, "path")
    abs_img = _require_abs_path(image_path, "image_path")
    base = parse_address(address_base, "address_base") or 0
    xdf, raw_xdf = _load_local_xdf(abs_xdf)
    img = _read_regular_bytes(Path(abs_img), limit=MAX_IMAGE_BYTES, label="image")
    fw = FirmwareImage(data=img, path=abs_img)
    rendered = xdf.render(fw, address_base=base)

    all_tables: list[dict[str, Any]] = list(rendered.get("tables") or [])
    all_consts: list[dict[str, Any]] = list(rendered.get("constants") or [])
    selected_tables = all_tables
    single_mode = False
    if table:
        needle = str(table).strip().casefold()
        exact = [
            t for t in all_tables
            if str(t.get("id") or "").casefold() == needle or str(t.get("title") or "").casefold() == needle
        ]
        if not exact:
            raise XdfToolsError(f"No rendered table matches {table!r}")
        if len(exact) > 1:
            raise XdfToolsError(f"Multiple tables match {table!r}; pass the exact table id")
        selected_tables = exact
        single_mode = True

    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    exported_tables = 0
    exported_constants = 0

    def _fmt_cell(v: Any) -> str:
        if v is None:
            return ""
        if isinstance(v, float):
            return f"{v:.8g}"
        return str(v)

    for tbl in selected_tables:
        x_vals = list(tbl.get("x") or [])
        y_vals = list(tbl.get("y") or [])
        grid = list(tbl.get("values") or [])
        if not grid:
            continue
        title = str(tbl.get("title") or tbl.get("id") or "Table")
        if not single_mode:
            writer.writerow(csvsafe.row([
                f"# Table: {title} | id={tbl.get('id', '')} | addr={tbl.get('address', '')} "
                f"| units={tbl.get('units', '')} | size={tbl.get('cols', 0)}x{tbl.get('rows', 0)}"
            ]))
        corner = f"{tbl.get('y_units') or 'Y'} \\ {tbl.get('x_units') or 'X'}"
        writer.writerow(csvsafe.row([corner] + [_fmt_cell(xv) for xv in x_vals]))
        for r_idx, row_vals in enumerate(grid):
            y_lbl = _fmt_cell(y_vals[r_idx]) if r_idx < len(y_vals) else str(r_idx)
            writer.writerow(csvsafe.row([y_lbl] + [_fmt_cell(cv) for cv in row_vals]))
        if not single_mode:
            writer.writerow([])
        exported_tables += 1

    if not single_mode and include_constants and all_consts:
        writer.writerow(["# Constants"])
        writer.writerow(["Title", "ID", "Address", "Value", "Raw", "Units", "Category"])
        for c in all_consts:
            writer.writerow(csvsafe.row([
                str(c.get("title") or ""),
                str(c.get("id") or ""),
                str(c.get("address") or ""),
                _fmt_cell(c.get("value")),
                _fmt_cell(c.get("raw")),
                str(c.get("units") or ""),
                str(c.get("category") or ""),
            ]))
            exported_constants += 1

    if exported_tables == 0 and exported_constants == 0:
        raise XdfToolsError("No rendered tables or constants to export; no CSV written.")

    csv_bytes = buf.getvalue().encode("utf-8")
    safe = _safe_tag(tag or Path(abs_xdf).stem)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    if output_path is not None:
        dst = Path(_require_abs_path(output_path, "output_path"))
        dst.parent.mkdir(parents=True, exist_ok=True)
        _write_output(dst, csv_bytes, force=force)
    else:
        out_dir = resources.data_root() / "research" / RESEARCH_SUBDIR
        out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        dst = out_dir / f"values-{safe}-{stamp}-{secrets.token_hex(4)}.csv"
        _write_exclusive(dst, csv_bytes)

    return {
        "writes_file": True,
        "source_path": abs_xdf,
        "source_sha256": hashlib.sha256(raw_xdf).hexdigest(),
        "image_path": abs_img,
        "image_sha256": hashlib.sha256(img).hexdigest(),
        "address_base": f"0x{base:X}",
        "single_table": single_mode,
        "csv_path": str(dst),
        "csv_sha256": hashlib.sha256(csv_bytes).hexdigest(),
        "csv_bytes": len(csv_bytes),
        "exported_tables": exported_tables,
        "exported_constants": exported_constants,
        "render_errors": list(rendered.get("errors") or [])[:50],
        "flash_ready": False,
        "hardware_tested": False,
    }


STOCK_TP_CHECKSUM_PLUGIN_ID = "910A3CF2-FCBB-4CC0-B3F6-1F0D724E7607"


def diff_xdf_images(
    path: str,
    source_image_path: str,
    target_image_path: str,
    *,
    address_base: int | str | None = None,
) -> dict[str, Any]:
    """Compare two equal-size local ``.bin`` images through a local ``.xdf``."""
    abs_xdf = _require_abs_path(path, "path")
    abs_src = _require_abs_path(source_image_path, "source_image_path")
    abs_dst = _require_abs_path(target_image_path, "target_image_path")
    xdf, raw_xdf = _load_local_xdf(abs_xdf)
    src = _read_regular_bytes(Path(abs_src), limit=MAX_IMAGE_BYTES, label="source_image")
    dst = _read_regular_bytes(Path(abs_dst), limit=MAX_IMAGE_BYTES, label="target_image")
    if len(src) != len(dst):
        raise XdfToolsError(
            f"images differ in size ({len(src)} vs {len(dst)} bytes); compare like with like"
        )
    base: int | None = None
    if address_base is not None and address_base != "":
        base = parse_address(address_base, "address_base")
    diff = xdf.diff(src, dst, address_base=base)
    changed_bytes = sum(1 for a, b in zip(src, dst) if a != b)
    return {
        "writes_file": False,
        "read_only": True,
        "source_xdf": abs_xdf,
        "source_xdf_sha256": hashlib.sha256(raw_xdf).hexdigest(),
        "source_image_path": abs_src,
        "source_image_sha256": hashlib.sha256(src).hexdigest(),
        "target_image_path": abs_dst,
        "target_image_sha256": hashlib.sha256(dst).hexdigest(),
        "image_bytes": len(src),
        "raw_changed_bytes": changed_bytes,
        "changed_tables": len(diff.get("tables") or []),
        "changed_constants": len(diff.get("constants") or []),
        "changed_flags": len(diff.get("flags") or []),
        "changed_patches": len(diff.get("patches") or []),
        "diff": diff,
        "note": (
            "Named calibrated differences only; raw_changed_bytes may exceed the sum "
            "of named table changes when edits sit outside items declared in the XDF."
        ),
        "flash_ready": False,
        "hardware_tested": False,
    }


def _extract_region_data_size_bits(raw_xdf: bytes) -> list[int | None]:
    """Read optional ``<datasizebits>`` from each ``<XDFCHECKSUM>/<REGION>`` in order."""
    import xml.etree.ElementTree as ET

    from . import xdf_decrypt

    plain = xdf_decrypt.decrypt(raw_xdf).data if xdf_decrypt.is_encrypted(raw_xdf) else raw_xdf
    try:
        text = plain.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = plain.decode("latin-1")
    out: list[int | None] = []
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return out
    for cs in root.iter():
        if cs.tag.rsplit("}", 1)[-1].upper() != "XDFCHECKSUM":
            continue
        for reg in cs:
            if reg.tag.rsplit("}", 1)[-1].upper() != "REGION":
                continue
            val: int | None = None
            for child in reg:
                if child.tag.rsplit("}", 1)[-1].upper() == "DATASIZEBITS" and child.text:
                    try:
                        val = int(child.text.strip(), 0)
                    except ValueError:
                        val = None
            out.append(val)
    return out


def verify_xdf_checksums(
    path: str,
    image_path: str,
    *,
    little_endian: bool | None = None,
    data_size_bits: int | None = None,
    address_base: int | str = 0,
) -> dict[str, Any]:
    """Verify every stock ``<XDFCHECKSUM>/<REGION>`` declared by ``path`` against ``image_path``.

    Per ``docs/TUNERPRO_GAPS.md`` §12, ``<XDFCHECKSUM>`` carries no endianness
    attribute, so ``little_endian`` is never inferred automatically: callers must
    pass ``True`` or ``False`` explicitly to run stock SUM1.0/TWOSCOMP1.0/ONESCOMP1.0
    checks (otherwise regions report ``status="needs_endianness"``).
    """
    from dataclasses import asdict

    from . import tunerpro

    abs_xdf = _require_abs_path(path, "path")
    abs_img = _require_abs_path(image_path, "image_path")
    if little_endian is not None and not isinstance(little_endian, bool):
        raise XdfToolsError("little_endian must be true, false, or omitted")
    if data_size_bits is not None and (
        isinstance(data_size_bits, bool)
        or not isinstance(data_size_bits, int)
        or data_size_bits not in (8, 16, 32)
    ):
        raise XdfToolsError("data_size_bits must be 8, 16, or 32 when provided")
    base = parse_address(address_base, "address_base") or 0
    xdf, raw_xdf = _load_local_xdf(abs_xdf)
    img = _read_regular_bytes(Path(abs_img), limit=MAX_IMAGE_BYTES, label="image")
    mode_by_idx = {idx: name for idx, _, name in tunerpro.TP_CHECKSUM_MODES}
    xml_data_bits = _extract_region_data_size_bits(raw_xdf)

    results: list[dict[str, Any]] = []
    verified_ok = 0
    mismatches = 0
    unverified = 0
    for idx, reg in enumerate(xdf.checksum_regions):
        pid = str(reg.get("plugin_id") or "").strip().upper().strip("{}")
        title = str(reg.get("title") or f"checksum #{idx + 1}")
        d_start = reg.get("data_start")
        d_end = reg.get("data_end")
        s_addr = reg.get("store_address")
        s_bits = reg.get("store_size_bits")
        method = reg.get("calculation_method")
        declared_d_bits = xml_data_bits[idx] if idx < len(xml_data_bits) else None
        entry: dict[str, Any] = {
            "index": idx,
            "title": title,
            "plugin_id": pid or None,
            "data_start": f"0x{d_start:X}" if d_start is not None else None,
            "data_end": f"0x{d_end:X}" if d_end is not None else None,
            "store_address": f"0x{s_addr:X}" if s_addr is not None else None,
            "store_size_bits": s_bits,
            "data_size_bits_declared": declared_d_bits,
            "calculation_method": method,
        }
        is_stock = pid in ("", STOCK_TP_CHECKSUM_PLUGIN_ID)
        if not is_stock:
            entry["status"] = "unsupported_plugin"
            entry["reason"] = f"Third-party TunerPro plugin GUID {pid} is not executed or emulated."
            unverified += 1
            results.append(entry)
            continue
        if None in (d_start, d_end, s_addr, s_bits):
            entry["status"] = "incomplete_region"
            entry["reason"] = "Region is missing datastart, dataend, storeaddress, or storesizebits."
            unverified += 1
            results.append(entry)
            continue
        assert d_start is not None and d_end is not None and s_addr is not None and s_bits is not None
        m_idx = 0 if method is None else int(method)
        if m_idx not in mode_by_idx:
            entry["status"] = "unsupported_method"
            entry["reason"] = f"calculationmethod {m_idx} is outside stock SUM1.0/TWOSCOMP1.0/ONESCOMP1.0 (0..2)."
            unverified += 1
            results.append(entry)
            continue
        if little_endian is None:
            entry["status"] = "needs_endianness"
            entry["mode"] = mode_by_idx[m_idx]
            entry["reason"] = (
                "XDF <REGION> carries no endianness attribute; pass little_endian=true or false explicitly."
            )
            unverified += 1
            results.append(entry)
            continue
        eff_d_bits = data_size_bits if data_size_bits is not None else declared_d_bits
        if eff_d_bits not in (8, 16, 32):
            entry["status"] = "needs_data_size_bits"
            entry["mode"] = mode_by_idx[m_idx]
            entry["reason"] = (
                "Region omits a valid <datasizebits> (8/16/32); pass data_size_bits explicitly."
            )
            unverified += 1
            results.append(entry)
            continue
        rel_start = d_start - base
        rel_end = d_end - base
        rel_store = s_addr - base
        try:
            chk = tunerpro.verify_sum10(
                img,
                data_start=rel_start,
                data_end=rel_end,
                data_size_bits=int(eff_d_bits),
                store_address=rel_store,
                store_size_bits=int(s_bits),
                little_endian=little_endian,
                mode=mode_by_idx[m_idx],
            )
        except ValueError as exc:
            entry["status"] = "error"
            entry["reason"] = str(exc)
            unverified += 1
            results.append(entry)
            continue
        entry["mode"] = mode_by_idx[m_idx]
        entry["little_endian"] = little_endian
        entry["data_size_bits_used"] = int(eff_d_bits)
        entry["check"] = asdict(chk)
        if chk.ok is True:
            entry["status"] = "ok"
            verified_ok += 1
        elif chk.ok is False:
            entry["status"] = "mismatch"
            mismatches += 1
        else:
            entry["status"] = "skipped_width"
            unverified += 1
        results.append(entry)

    overall = (
        "no_regions" if not results
        else ("mismatch" if mismatches else ("ok" if verified_ok == len(results) else "incomplete"))
    )
    return {
        "writes_file": False,
        "read_only": True,
        "source_xdf": abs_xdf,
        "source_xdf_sha256": hashlib.sha256(raw_xdf).hexdigest(),
        "image_path": abs_img,
        "image_sha256": hashlib.sha256(img).hexdigest(),
        "address_base": f"0x{base:X}",
        "declared_checksum_names": list(xdf.checksums),
        "region_count": len(results),
        "verified_ok": verified_ok,
        "mismatches": mismatches,
        "unverified": unverified,
        "status": overall,
        "regions": results,
        "note": (
            "Read-only check against declared <XDFCHECKSUM>/<REGION> blocks. "
            "Stock plugin GUID 910A3CF2-FCBB-4CC0-B3F6-1F0D724E7607 (SUM1.0/TWOSCOMP1.0/ONESCOMP1.0) "
            "requires explicit little_endian; third-party plugins are never executed."
        ),
        "flash_ready": False,
        "hardware_tested": False,
    }


REPAIR_CHECKSUM_CONFIRM_PHRASE = "REPAIR RESEARCH XDF CHECKSUM"


def repair_xdf_checksums(
    path: str,
    image_path: str,
    *,
    little_endian: bool | None = None,
    data_size_bits: int | None = None,
    address_base: int | str = 0,
    dry_run: bool = False,
    expected_image_sha256: str | None = None,
    confirm: str | None = None,
    output_path: str | None = None,
    force: bool = False,
    tag: str = "repaired",
) -> dict[str, Any]:
    """Recalculate stock TunerPro ``<XDFCHECKSUM>/<REGION>`` checksums into a new image copy.

    Supports only the stock plugin GUID ``910A3CF2-FCBB-4CC0-B3F6-1F0D724E7607``
    (or blank GUID) with ``calculationmethod`` in ``0..2`` (``SUM1.0``,
    ``TWOSCOMP1.0``, ``ONESCOMP1.0``) and 8/16/32-bit stored fields whose store
    bytes lie strictly **outside** every declared summed range (because
    ``TPChecksumPlugin.dll`` does not exclude the stored field from the
    accumulator; see ``docs/TUNERPRO_GAPS.md`` §12). Never guesses byte order:
    ``little_endian`` must be passed explicitly as ``True`` or ``False``.
    """
    abs_xdf = _require_abs_path(path, "path")
    abs_img = _require_abs_path(image_path, "image_path")
    if not isinstance(little_endian, bool):
        raise XdfToolsError("little_endian is required and must be explicitly true or false (never guessed from XDF)")
    if not isinstance(dry_run, bool):
        raise XdfToolsError("dry_run must be a boolean")
    if data_size_bits is not None and (
        isinstance(data_size_bits, bool)
        or not isinstance(data_size_bits, int)
        or data_size_bits not in (8, 16, 32)
    ):
        raise XdfToolsError("data_size_bits must be 8, 16, or 32 when provided")
    base = parse_address(address_base, "address_base") or 0
    xdf, raw_xdf = _load_local_xdf(abs_xdf)
    img = _read_regular_bytes(Path(abs_img), limit=MAX_IMAGE_BYTES, label="image")
    img_sha = hashlib.sha256(img).hexdigest()
    if not dry_run:
        if str(confirm or "").strip() != REPAIR_CHECKSUM_CONFIRM_PHRASE:
            raise XdfToolsError(
                f"Confirmation phrase required: set confirm={REPAIR_CHECKSUM_CONFIRM_PHRASE!r} (or pass dry_run=true)"
            )
        if not expected_image_sha256 or str(expected_image_sha256).strip().lower() != img_sha:
            raise XdfToolsError("expected_image_sha256 is required and must match the previewed source image")

    mode_by_idx = {idx: name for idx, _, name in tunerpro.TP_CHECKSUM_MODES}
    xml_data_bits = _extract_region_data_size_bits(raw_xdf)
    all_ranges: list[tuple[int, int, int]] = []
    for idx, reg in enumerate(xdf.checksum_regions):
        ds, de = reg.get("data_start"), reg.get("data_end")
        if ds is not None and de is not None:
            all_ranges.append((idx, int(ds) - base, int(de) - base))

    planned: list[tuple[int, str, int, int, int, int, int, str]] = []
    skipped: list[dict[str, Any]] = []
    store_spans: list[tuple[int, int, int]] = []
    for idx, reg in enumerate(xdf.checksum_regions):
        pid = str(reg.get("plugin_id") or "").strip().upper().strip("{}")
        title = str(reg.get("title") or f"checksum #{idx + 1}")
        d_start, d_end = reg.get("data_start"), reg.get("data_end")
        s_addr, s_bits = reg.get("store_address"), reg.get("store_size_bits")
        method = reg.get("calculation_method")
        if pid not in ("", STOCK_TP_CHECKSUM_PLUGIN_ID):
            skipped.append({"index": idx, "title": title, "reason": f"unsupported third-party plugin GUID {pid}"})
            continue
        if None in (d_start, d_end, s_addr, s_bits):
            skipped.append({"index": idx, "title": title, "reason": "incomplete <REGION> bounds"})
            continue
        assert d_start is not None and d_end is not None and s_addr is not None and s_bits is not None
        m_idx = 0 if method is None else int(method)
        if m_idx not in mode_by_idx:
            skipped.append({"index": idx, "title": title, "reason": f"unsupported calculationmethod {m_idx}"})
            continue
        sb = int(s_bits)
        if sb not in (8, 16, 32):
            skipped.append({"index": idx, "title": title, "reason": f"store_size_bits={sb} is not 8/16/32"})
            continue
        declared_d_bits = xml_data_bits[idx] if idx < len(xml_data_bits) else None
        eff_db = data_size_bits if data_size_bits is not None else declared_d_bits
        if eff_db not in (8, 16, 32):
            skipped.append({"index": idx, "title": title, "reason": "missing valid data_size_bits (8/16/32)"})
            continue
        rel_start, rel_end, rel_store = int(d_start) - base, int(d_end) - base, int(s_addr) - base
        width = sb // 8
        store_hi = rel_store + width - 1
        if rel_store < 0 or rel_store + width > len(img):
            skipped.append({"index": idx, "title": title, "reason": f"store 0x{rel_store:X}+{width} out of bounds"})
            continue
        if rel_start <= store_hi and rel_store <= rel_end:
            skipped.append({
                "index": idx,
                "title": title,
                "reason": (
                    "store field overlaps its own summed range; TPChecksumPlugin.dll does not exclude "
                    "stored bytes from SUM1.0, so repairing without a fixed-point/exclusion rule is refused"
                ),
            })
            continue
        coupled = [r_i for r_i, rs, re_ in all_ranges if r_i != idx and rs <= store_hi and rel_store <= re_]
        if coupled:
            skipped.append({
                "index": idx,
                "title": title,
                "reason": f"store field overlaps another checksum region's summed range ({coupled}); refused",
            })
            continue
        overlap_s = [o_i for o_i, os_, oe_ in store_spans if os_ <= store_hi and rel_store <= oe_]
        if overlap_s:
            skipped.append({
                "index": idx,
                "title": title,
                "reason": f"store field overlaps another checksum region's store address ({overlap_s}); refused",
            })
            continue
        store_spans.append((idx, rel_store, store_hi))
        planned.append((idx, title, rel_start, rel_end, int(eff_db), rel_store, sb, mode_by_idx[m_idx]))

    out = bytearray(img)
    repaired: list[dict[str, Any]] = []
    already_ok = 0
    changed_regions = 0
    for idx, title, rel_start, rel_end, eff_db, rel_store, sb, mode in planned:
        width = sb // 8
        mask = (1 << sb) - 1
        before_val = int.from_bytes(
            out[rel_store : rel_store + width], "little" if little_endian else "big"
        )
        try:
            computed = tunerpro.calculate_sum10(
                bytes(out), rel_start, rel_end, eff_db, little_endian=little_endian, mode=mode
            ) & mask
        except ValueError as exc:
            skipped.append({"index": idx, "title": title, "reason": str(exc)})
            continue
        changed = computed != before_val
        if changed:
            out[rel_store : rel_store + width] = computed.to_bytes(
                width, "little" if little_endian else "big"
            )
            changed_regions += 1
        else:
            already_ok += 1
        chk = tunerpro.verify_sum10(
            bytes(out),
            data_start=rel_start,
            data_end=rel_end,
            data_size_bits=eff_db,
            store_address=rel_store,
            store_size_bits=sb,
            little_endian=little_endian,
            mode=mode,
        )
        if chk.ok is not True:
            raise XdfToolsError(f"Post-repair self-check failed on region #{idx} ({title}): {chk.note}")
        repaired.append({
            "index": idx,
            "title": title,
            "mode": mode,
            "store_address": f"0x{rel_store:X}",
            "store_size_bits": sb,
            "data_size_bits": eff_db,
            "before": f"0x{before_val:0{width * 2}X}",
            "after": f"0x{computed:0{width * 2}X}",
            "changed": changed,
        })

    out_bytes = bytes(out)
    out_sha = hashlib.sha256(out_bytes).hexdigest()
    result: dict[str, Any] = {
        "writes_file": False,
        "dry_run": dry_run,
        "source_xdf": abs_xdf,
        "source_xdf_sha256": hashlib.sha256(raw_xdf).hexdigest(),
        "image_path": abs_img,
        "image_sha256": img_sha,
        "output_sha256": out_sha,
        "little_endian": little_endian,
        "address_base": f"0x{base:X}",
        "changed_regions": changed_regions,
        "already_ok_regions": already_ok,
        "skipped_count": len(skipped),
        "repaired_regions": repaired,
        "skipped_regions": skipped,
        "confirm_phrase_required": REPAIR_CHECKSUM_CONFIRM_PHRASE,
        "flash_ready": False,
        "hardware_tested": False,
    }
    if dry_run or changed_regions == 0:
        if not dry_run and changed_regions == 0:
            result["note"] = "All eligible checksum regions already matched; no file written."
        return result

    safe = _safe_tag(tag or Path(abs_img).stem)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    if output_path is not None:
        dst = Path(_require_abs_path(output_path, "output_path"))
        if dst.resolve() == Path(abs_img).resolve():
            raise XdfToolsError("output_path must not overwrite the source image")
        dst.parent.mkdir(parents=True, exist_ok=True)
        _write_output(dst, out_bytes, force=force)
    else:
        out_dir = resources.data_root() / "research" / RESEARCH_SUBDIR
        out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        suffix = Path(abs_img).suffix or ".bin"
        dst = out_dir / f"{safe}-{stamp}-{secrets.token_hex(4)}{suffix}"
        _write_exclusive(dst, out_bytes)
    result["writes_file"] = True
    result["output_path"] = str(dst)
    result["output_bytes"] = len(out_bytes)
    return result

_XDF_MERGE_ITEM_TAGS = (
    "XDFTABLE", "XDFCONSTANT", "XDFFLAG", "XDFPATCH", "XDFCHECKSUM", "XDFTEXT", "XDFFUNCTION",
)


def _decode_plain_xdf_text(data: bytes) -> str:
    plain = xdf_decrypt.decrypt(data).data if xdf_decrypt.is_encrypted(data) else data
    try:
        return plain.decode("utf-8-sig")
    except UnicodeDecodeError:
        return plain.decode("latin-1")


def _parse_xml_root_safe(text: str, label: str) -> Any:
    import re
    import xml.etree.ElementTree as ET

    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", text, re.IGNORECASE):
        raise XdfToolsError(f"{label}: DTD and entity declarations are not supported")
    try:
        return ET.fromstring(text, parser=ET.XMLParser(target=maps._BoundedXmlTree()))
    except Exception as exc:
        raise XdfToolsError(f"{label}: XML parse failed: {exc}") from exc


def _xdf_int(val: str | None, default: int = 0) -> int:
    if not val:
        return default
    try:
        return int(str(val).strip(), 0)
    except ValueError:
        return default


def _detect_cat_offset(root: Any) -> int:
    header = root.find("XDFHEADER")
    if header is None:
        return 0
    cat_indices = {_xdf_int(c.get("index")) for c in header.findall("CATEGORY") if c.get("index") is not None}
    mem_cats = [
        _xdf_int(m.get("category"))
        for child in root
        if child.tag in _XDF_MERGE_ITEM_TAGS
        for m in child.findall("CATEGORYMEM")
        if m.get("category") is not None
    ]
    if 0 in cat_indices and mem_cats and 0 not in mem_cats and all((m - 1) in cat_indices for m in mem_cats):
        return 1
    return 0


def merge_xdf_files(
    path: str,
    other_path: str,
    *,
    on_conflict: str = "skip",
    title: str | None = None,
    install_to_user_xdfs: bool = False,
    output_path: str | None = None,
    force: bool = False,
    tag: str = "merged",
) -> dict[str, Any]:
    """Merge ``other_path`` (overlay XDF) into ``path`` (base XDF), writing a new XDF.

    Refuses to merge if ``BASEOFFSET`` or ``DEFAULTS`` differ so addresses,
    endianness, default element size, and signedness are never silently altered.
    ``on_conflict`` must be ``'skip'``, ``'replace'``, ``'rename'``, or ``'error'``.
    """
    import copy
    import xml.etree.ElementTree as ET

    policy = str(on_conflict or "skip").strip().lower()
    if policy not in ("skip", "replace", "rename", "error"):
        raise XdfToolsError("on_conflict must be 'skip', 'replace', 'rename', or 'error'")

    abs_base = _require_abs_path(path, "path")
    abs_over = _require_abs_path(other_path, "other_path")
    if Path(abs_base).resolve() == Path(abs_over).resolve():
        raise XdfToolsError("path and other_path must be two distinct XDF files")

    base_xdf, base_raw = _load_local_xdf(abs_base)
    over_xdf, over_raw = _load_local_xdf(abs_over)

    if (base_xdf.base_offset, base_xdf.base_subtract) != (over_xdf.base_offset, over_xdf.base_subtract):
        raise XdfToolsError(
            f"BASEOFFSET mismatch: base=(0x{base_xdf.base_offset:X}, subtract={base_xdf.base_subtract}) "
            f"vs overlay=(0x{over_xdf.base_offset:X}, subtract={over_xdf.base_subtract})"
        )
    base_defs = (base_xdf.default_size_bits, base_xdf.little_endian, base_xdf.signed_default, base_xdf.float_default)
    over_defs = (over_xdf.default_size_bits, over_xdf.little_endian, over_xdf.signed_default, over_xdf.float_default)
    if base_defs != over_defs:
        raise XdfToolsError(
            f"DEFAULTS mismatch: base={base_defs} vs overlay={over_defs} "
            "(datasizeinbits, lsbfirst, signed, float)"
        )

    base_root = _parse_xml_root_safe(_decode_plain_xdf_text(base_raw), abs_base)
    over_root = _parse_xml_root_safe(_decode_plain_xdf_text(over_raw), abs_over)
    base_hdr = base_root.find("XDFHEADER")
    over_hdr = over_root.find("XDFHEADER")
    if base_hdr is None or over_hdr is None:
        raise XdfToolsError("Both XDF files must contain an <XDFHEADER> element")

    base_cat_off = _detect_cat_offset(base_root)
    over_cat_off = _detect_cat_offset(over_root)

    # Map normalized category name -> base CATEGORY index
    base_cat_by_name: dict[str, int] = {}
    used_cat_idx: set[int] = set()
    for cnode in base_hdr.findall("CATEGORY"):
        idx = _xdf_int(cnode.get("index"))
        used_cat_idx.add(idx)
        cname = (cnode.get("name") or "").strip().casefold()
        if cname and cname not in base_cat_by_name:
            base_cat_by_name[cname] = idx

    over_idx_to_base_idx: dict[int, int] = {}
    added_categories = 0
    for cnode in over_hdr.findall("CATEGORY"):
        oidx = _xdf_int(cnode.get("index"))
        raw_name = (cnode.get("name") or "").strip()
        key = raw_name.casefold()
        if key and key in base_cat_by_name:
            over_idx_to_base_idx[oidx] = base_cat_by_name[key]
        else:
            new_idx = 0
            while new_idx in used_cat_idx:
                new_idx += 1
            used_cat_idx.add(new_idx)
            nc = ET.SubElement(base_hdr, "CATEGORY")
            nc.set("index", f"0x{new_idx:X}")
            nc.set("name", raw_name or f"Category {new_idx}")
            if key:
                base_cat_by_name[key] = new_idx
            over_idx_to_base_idx[oidx] = new_idx
            added_categories += 1

    # Grow REGION size if overlay declares a larger region
    base_reg = base_hdr.find("REGION")
    over_reg = over_hdr.find("REGION")
    if base_reg is not None and over_reg is not None and over_reg.get("size"):
        b_sz = _xdf_int(base_reg.get("size"))
        o_sz = _xdf_int(over_reg.get("size"))
        if o_sz > b_sz:
            base_reg.set("size", f"0x{o_sz:X}")

    if title and title.strip():
        dt_node = base_hdr.find("deftitle")
        if dt_node is None:
            dt_node = ET.SubElement(base_hdr, "deftitle")
        dt_node.text = title.strip()

    # Collect existing uniqueids & index existing items by (tag, normalized title)
    used_uids: set[int] = set()
    existing: dict[tuple[str, str], list[int]] = {}
    base_children = list(base_root)
    for pos, child in enumerate(base_children):
        if child.tag not in _XDF_MERGE_ITEM_TAGS:
            continue
        if child.get("uniqueid"):
            used_uids.add(_xdf_int(child.get("uniqueid")))
        tkey = ((child.findtext("title") or "").strip()).casefold()
        existing.setdefault((child.tag, tkey), []).append(pos)

    next_uid = (max(used_uids) + 1) if used_uids else 1

    def _alloc_uid() -> str:
        nonlocal next_uid
        while next_uid in used_uids:
            next_uid += 1
        used_uids.add(next_uid)
        val = f"0x{next_uid:X}"
        next_uid += 1
        return val

    def _remap_clone(node: Any) -> Any:
        cloned = copy.deepcopy(node)
        raw_uid = cloned.get("uniqueid")
        if raw_uid is None or _xdf_int(raw_uid) in used_uids:
            cloned.set("uniqueid", _alloc_uid())
        else:
            used_uids.add(_xdf_int(raw_uid))
        for mem in cloned.findall("CATEGORYMEM"):
            raw_cat = mem.get("category")
            if raw_cat is None:
                continue
            oidx = _xdf_int(raw_cat) - over_cat_off
            if oidx in over_idx_to_base_idx:
                mem.set("category", str(over_idx_to_base_idx[oidx] + base_cat_off))
        return cloned

    added = 0
    replaced = 0
    skipped = 0
    renamed = 0
    conflicts: list[dict[str, str]] = []

    for child in list(over_root):
        if child.tag not in _XDF_MERGE_ITEM_TAGS:
            continue
        raw_title = (child.findtext("title") or "").strip()
        tkey = raw_title.casefold()
        hit = existing.get((child.tag, tkey))
        if hit:
            conflicts.append({"tag": child.tag, "title": raw_title or "(untitled)", "action": policy})
            if policy == "error":
                raise XdfToolsError(f"XDF merge conflict on {child.tag} {raw_title!r} (pass on_conflict='skip'|'replace'|'rename')")
            if policy == "skip":
                skipped += 1
                continue
            cloned = _remap_clone(child)
            if policy == "replace":
                slot = hit[0]
                old_el = base_root[slot]
                base_root.remove(old_el)
                base_root.insert(slot, cloned)
                replaced += 1
            else:  # rename
                suffix = 2
                base_t = raw_title or child.tag
                while (child.tag, f"{base_t} ({suffix})".casefold()) in existing:
                    suffix += 1
                new_t = f"{base_t} ({suffix})"
                tnode = cloned.find("title")
                if tnode is None:
                    tnode = ET.SubElement(cloned, "title")
                tnode.text = new_t
                base_root.append(cloned)
                existing.setdefault((child.tag, new_t.casefold()), []).append(len(base_root) - 1)
                renamed += 1
        else:
            cloned = _remap_clone(child)
            base_root.append(cloned)
            existing.setdefault((child.tag, tkey), []).append(len(base_root) - 1)
            added += 1

    xml_text = ET.tostring(base_root, encoding="unicode", xml_declaration=True) + "\n"
    try:
        merged_xdf = maps.XdfFile.from_string(xml_text)
    except Exception as exc:
        raise XdfToolsError(f"Merged XDF failed validation: {exc}") from exc

    xml_bytes = xml_text.encode("utf-8")
    safe = _safe_tag(tag or f"{Path(abs_base).stem}-{Path(abs_over).stem}")
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    if output_path is not None:
        dst = Path(_require_abs_path(output_path, "output_path"))
        if dst.resolve() in (Path(abs_base).resolve(), Path(abs_over).resolve()):
            raise XdfToolsError("output_path must not overwrite either input XDF")
        dst.parent.mkdir(parents=True, exist_ok=True)
        _write_output(dst, xml_bytes, force=force)
    elif install_to_user_xdfs:
        xdf_dir = resources.data_root() / "xdfs"
        xdf_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        dst = xdf_dir / f"xdf-{safe}-{stamp}-{secrets.token_hex(4)}.xdf"
        _write_exclusive(dst, xml_bytes)
    else:
        out_dir = resources.data_root() / "research" / RESEARCH_SUBDIR
        out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        dst = out_dir / f"xdf-{safe}-{stamp}-{secrets.token_hex(4)}.xdf"
        _write_exclusive(dst, xml_bytes)

    return {
        "writes_file": True,
        "installed_to_user_xdfs": bool(install_to_user_xdfs and output_path is None),
        "base_path": abs_base,
        "base_sha256": hashlib.sha256(base_raw).hexdigest(),
        "overlay_path": abs_over,
        "overlay_sha256": hashlib.sha256(over_raw).hexdigest(),
        "xdf_path": str(dst),
        "xdf_sha256": hashlib.sha256(xml_bytes).hexdigest(),
        "on_conflict": policy,
        "added_items": added,
        "replaced_items": replaced,
        "skipped_items": skipped,
        "renamed_items": renamed,
        "added_categories": added_categories,
        "conflict_count": len(conflicts),
        "conflicts": conflicts[:200],
        "merged_counts": {
            "tables": len(merged_xdf.tables),
            "constants": len(merged_xdf.constants),
            "flags": len(merged_xdf.flags),
            "patches": len(merged_xdf.patches),
            "checksums": len(merged_xdf.checksums),
        },
        "warnings": [
            "Merged XDF is unreviewed; verify item addresses, scaling, and any <XDFCHECKSUM> declarations against a real ECU backup before use.",
        ],
    }
