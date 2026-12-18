"""Clean-room, **read-only** offline inspector and TunerPro 1.60 XDF exporter
for Yamaha RL78/F13 (``R5F10PLH``) 27,648-byte (``0x6C00``) calibration slices.

Covers the duplicated pointer-directory format pinned across all 12 unique
public calibration slices in ``m44rif/FILE-BIN-YAMAHA-RL78-R5F10PLH@39bddd5674``
(Yamaha Grande ``B8A0``/``B8A1``/``B8B0``/``B8B1``, MX King 150
``2PV1``/``BKV1``/``B5V0``, WR155 ``B3M0``, MT-15 ``B8D0``/``BHM0``, and
YZF-R125 ``B5G0``; no OEM binary is bundled in this repository).

Layout (flash base ``0x3000``, file size ``0x6C00`` = 27,648 bytes)::

    0x0000..0x0001  u16le checksum = sum_u16le(data[0x0002:0x6C00]) & 0xFFFF
    0x0002..0x0021  32-byte NUL-padded printable ASCII calibration ID
    0x0022..0x0025  (u16le n_3d, u16le n_2d)
    0x0026..        n_3d 3D map ptrs + n_2d 2D curve ptrs (u32le, base 0x3000)
    +0..+7          (u32le scalar_ptr, u32le dup_table_ptr)
    +8..            byte-identical mirror of the (n_3d + n_2d) pointer list
    body            inline even-aligned blocks ending at scalar_ptr:
                      3D: [u16le nx][i16le x[nx]][u16le ny][i16le y[ny]][z[ny*nx]]
                      2D: [u16le nx][i16le x[nx]][z[nx]]
                      z element width is determined unambiguously from pointer
                      spacing (u16le when rem == 2*cells; u8 when rem ==
                      (cells + 1) & ~1, with odd trailing pad byte 0xFF).
    0x6BFE..0x6BFF  u16le trailing word (included in sum; role unresolved)

Across all 12 unique reference dumps, 491/491 3D maps and 1,143/1,143 2D curves
(1,634/1,634 total) decode with zero ambiguous widths, 2,125/2,125 monotonic
signed ``i16le`` axes (matching :mod:`guzzionboard.yamaha_denso_rh850`), and
``0xFF`` odd-length padding.

Strictly **read-only** — no editing, checksum repair, or flashing:
because the trailing ``0x6BFE`` word is unresolved (compensation word vs
secondary checksum, pending a full 192 KiB ``R5F10PLH`` bootloader ROM),
``yamaha_rl78`` remains ``VERIFY_ONLY`` in
:mod:`guzzionboard.ecu_image_checksums`. Z-cell signedness, physical units, and
functional table names are **not** inferred without firmware code/type-flag
proof; cells are emitted as raw unsigned integers.
"""
from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

from .ecu_image_checksums import verify_yamaha_rl78

FLASH_BASE = 0x3000
SLICE_SIZE = 0x6C00  # 27,648 bytes
DIR_START = 0x0026
TRAILER_OFFSET = 0x6BFE
UPSTREAM_SOURCE = (
    "m44rif/FILE-BIN-YAMAHA-RL78-R5F10PLH@39bddd56747cc9ff3f7b77702733b56b9ef1f051 "
    "(no license stated; structural verification only, no binaries bundled)"
)


class YamahaRl78Error(ValueError):
    """Raised when a buffer does not match a valid Yamaha RL78 calibration slice."""


@dataclass(frozen=True)
class Rl78Table:
    """One self-describing inline 2D curve or 3D surface inside an RL78 slice."""

    name: str
    kind: str  # "3d" or "2d"
    index: int
    header_offset: int
    end_offset: int
    cols: int
    rows: int
    x_offset: int
    y_offset: int | None
    z_offset: int
    elem_bytes: int  # 1 (u8 raw) or 2 (u16le raw)
    pad_byte: int | None
    x_monotone: bool
    y_monotone: bool | None

    @property
    def cells(self) -> int:
        return self.rows * self.cols

    @property
    def z_type_raw(self) -> str:
        return "u16le_raw" if self.elem_bytes == 2 else "u8_raw"

    def summary_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "kind": self.kind,
            "index": self.index,
            "header_offset": f"0x{self.header_offset:04X}",
            "flash_address": f"0x{FLASH_BASE + self.header_offset:05X}",
            "span_bytes": self.end_offset - self.header_offset,
            "rows": self.rows,
            "cols": self.cols,
            "cells": self.cells,
            "x_offset": f"0x{self.x_offset:04X}",
            "y_offset": f"0x{self.y_offset:04X}" if self.y_offset is not None else None,
            "z_offset": f"0x{self.z_offset:04X}",
            "z_type": self.z_type_raw,
            "pad_byte": f"0x{self.pad_byte:02X}" if self.pad_byte is not None else None,
            "x_monotone_i16": self.x_monotone,
            "y_monotone_i16": self.y_monotone,
            "editable": False,
        }


@dataclass(frozen=True)
class ParsedRl78:
    """Parsed checksum header, directory metadata, and inline table catalog."""

    sha256: str
    cal_id: str
    checksum: dict[str, Any]
    n_3d: int
    n_2d: int
    scalar_offset: int
    scalar_span_bytes: int
    tables: tuple[Rl78Table, ...]
    warnings: tuple[str, ...]


def _is_monotone(values: tuple[int, ...]) -> bool:
    if len(values) <= 1:
        return True
    non_dec = all(values[i] <= values[i + 1] for i in range(len(values) - 1))
    non_inc = all(values[i] >= values[i + 1] for i in range(len(values) - 1))
    return non_dec or non_inc


def _resolve_elem_bytes(rem: int, cells: int, label: str, offset: int) -> tuple[int, bool]:
    """Return ``(elem_bytes, has_pad_byte)`` from the remaining block byte span."""
    matches_16 = rem == cells * 2
    matches_8 = rem == ((cells + 1) & ~1)
    if matches_16 and matches_8:
        raise YamahaRl78Error(
            f"{label} at 0x{offset:04X} has ambiguous Z width (cells={cells}, rem={rem})"
        )
    if matches_16:
        return 2, False
    if matches_8:
        return 1, bool(cells & 1)
    raise YamahaRl78Error(
        f"{label} at 0x{offset:04X} Z span mismatch: cells={cells}, rem={rem} bytes"
    )


def parse_slice(raw: bytes | bytearray | memoryview) -> ParsedRl78:
    """Parse and validate a 27,648-byte Yamaha RL78/F13 calibration slice.

    Does not require the header checksum to match (so stale-checksum or
    spliced-tail dumps can still be inspected and exported read-only), but
    strictly validates the duplicated pointer directory and every inline block.
    """
    data = bytes(raw)
    cs = verify_yamaha_rl78(data)
    if cs is None:
        raise YamahaRl78Error(
            f"Not a recognised Yamaha RL78/F13 {SLICE_SIZE}-byte calibration slice "
            "(expected 0x6C00 bytes with NUL-padded ASCII ID and duplicated pointer directory)."
        )
    n_3d = int(cs["n_3d"])
    n_2d = int(cs["n_2d"])
    total = n_3d + n_2d
    ptrs = struct.unpack_from(f"<{total}I", data, DIR_START)
    scalar_offset = int(cs["scalar_offset"])
    offs = [p - FLASH_BASE for p in ptrs] + [scalar_offset]
    warnings: list[str] = []
    if not cs["ok"]:
        warnings.append(str(cs["note"]))

    tables: list[Rl78Table] = []
    for idx in range(total):
        start = offs[idx]
        end = offs[idx + 1]
        is_3d = idx < n_3d
        sub_idx = idx if is_3d else idx - n_3d
        name = f"map3d_{sub_idx:03d}" if is_3d else f"curve2d_{sub_idx:03d}"
        if start + 2 > end:
            raise YamahaRl78Error(f"{name} at 0x{start:04X} truncated before nx")
        nx = struct.unpack_from("<H", data, start)[0]
        if nx < 1 or nx > 512:
            raise YamahaRl78Error(f"{name} at 0x{start:04X} has invalid nx={nx}")
        x_off = start + 2
        if x_off + 2 * nx > end:
            raise YamahaRl78Error(f"{name} at 0x{start:04X} truncated inside X axis")
        xs = struct.unpack_from(f"<{nx}h", data, x_off)
        x_mono = _is_monotone(xs)
        if not x_mono:
            warnings.append(f"{name} (0x{start:04X}) X axis is not monotonic as signed i16le.")

        y_off: int | None = None
        y_mono: bool | None = None
        if is_3d:
            ny_off = x_off + 2 * nx
            if ny_off + 2 > end:
                raise YamahaRl78Error(f"{name} at 0x{start:04X} truncated before ny")
            ny = struct.unpack_from("<H", data, ny_off)[0]
            if ny < 1 or ny > 512:
                raise YamahaRl78Error(f"{name} at 0x{start:04X} has invalid ny={ny}")
            y_off = ny_off + 2
            if y_off + 2 * ny > end:
                raise YamahaRl78Error(f"{name} at 0x{start:04X} truncated inside Y axis")
            ys = struct.unpack_from(f"<{ny}h", data, y_off)
            y_mono = _is_monotone(ys)
            if not y_mono:
                warnings.append(f"{name} (0x{start:04X}) Y axis is not monotonic as signed i16le.")
            z_off = y_off + 2 * ny
            rows = ny
        else:
            z_off = x_off + 2 * nx
            rows = 1

        cells = rows * nx
        rem = end - z_off
        elem_bytes, has_pad = _resolve_elem_bytes(rem, cells, name, start)
        pad_byte = data[z_off + cells] if has_pad else None
        if pad_byte is not None and pad_byte != 0xFF:
            warnings.append(
                f"{name} (0x{start:04X}) trailing odd-length pad byte is 0x{pad_byte:02X} "
                "(expected 0xFF on reference slices)."
            )
        tables.append(
            Rl78Table(
                name=name,
                kind="3d" if is_3d else "2d",
                index=sub_idx,
                header_offset=start,
                end_offset=end,
                cols=nx,
                rows=rows,
                x_offset=x_off,
                y_offset=y_off,
                z_offset=z_off,
                elem_bytes=elem_bytes,
                pad_byte=pad_byte,
                x_monotone=x_mono,
                y_monotone=y_mono,
            )
        )

    return ParsedRl78(
        sha256=hashlib.sha256(data).hexdigest(),
        cal_id=str(cs["cal_id"]),
        checksum=cs,
        n_3d=n_3d,
        n_2d=n_2d,
        scalar_offset=scalar_offset,
        scalar_span_bytes=TRAILER_OFFSET - scalar_offset,
        tables=tuple(tables),
        warnings=tuple(warnings),
    )


def _read_table_values(data: bytes, table: Rl78Table) -> dict[str, Any]:
    x_vals = list(struct.unpack_from(f"<{table.cols}h", data, table.x_offset))
    y_vals = (
        list(struct.unpack_from(f"<{table.rows}h", data, table.y_offset))
        if table.y_offset is not None
        else None
    )
    if table.elem_bytes == 2:
        flat = list(struct.unpack_from(f"<{table.cells}H", data, table.z_offset))
    else:
        flat = list(data[table.z_offset : table.z_offset + table.cells])
    grid = [flat[r * table.cols : (r + 1) * table.cols] for r in range(table.rows)]
    return {
        **table.summary_dict(),
        "x_axis_i16": x_vals,
        "y_axis_i16": y_vals,
        "values": grid if table.kind == "3d" else flat,
        "min_raw": min(flat),
        "max_raw": max(flat),
        "note": (
            "Raw unsigned Z counts (signedness and physical scaling are not inferred "
            "without a full RL78/F13 firmware image); axes are signed i16le breakpoints."
        ),
    }


def verify_slice(raw: bytes | bytearray | memoryview) -> dict[str, Any]:
    """Verify header checksum and inline directory structure (read-only)."""
    parsed = parse_slice(raw)
    return {
        "ok": bool(parsed.checksum["ok"]),
        "structure_ok": True,
        "sha256": parsed.sha256,
        "bytes": SLICE_SIZE,
        "cal_id": parsed.cal_id,
        "checksum": parsed.checksum,
        "table_count_3d": parsed.n_3d,
        "table_count_2d": parsed.n_2d,
        "table_count_total": len(parsed.tables),
        "scalar_offset": f"0x{parsed.scalar_offset:04X}",
        "scalar_span_bytes": parsed.scalar_span_bytes,
        "repairable": False,
        "editable": False,
        "flash_ready": False,
        "hardware_tested": False,
        "warnings": list(parsed.warnings),
        "caveat": (
            "Read-only and verify-only: checksum repair and editing are refused until "
            "the trailing 0x6BFE word is proven from a full 192 KiB R5F10PLH bootloader ROM."
        ),
    }


def inspect_slice(
    raw: bytes | bytearray | memoryview,
    source_label: str = "<memory>",
    *,
    table_name: str | None = None,
) -> dict[str, Any]:
    """Inspect a Yamaha RL78/F13 slice and optionally return one decoded table."""
    data = bytes(raw)
    parsed = parse_slice(data)
    selected: dict[str, Any] | None = None
    if table_name is not None:
        by_name = {t.name: t for t in parsed.tables}
        hit = by_name.get(table_name)
        if hit is None:
            raise YamahaRl78Error(
                f"Unknown table {table_name!r}; expected one of map3d_000..map3d_{parsed.n_3d - 1:03d} "
                f"or curve2d_000..curve2d_{parsed.n_2d - 1:03d}."
            )
        selected = _read_table_values(data, hit)
    return {
        "writes_file": False,
        "read_only": True,
        "editable": False,
        "repairable": False,
        "flash_ready": False,
        "hardware_tested": False,
        "path": source_label,
        "sha256": parsed.sha256,
        "bytes": SLICE_SIZE,
        "cal_id": parsed.cal_id,
        "checksum": parsed.checksum,
        "table_count_3d": parsed.n_3d,
        "table_count_2d": parsed.n_2d,
        "table_count_total": len(parsed.tables),
        "scalar_offset": f"0x{parsed.scalar_offset:04X}",
        "scalar_span_bytes": parsed.scalar_span_bytes,
        "maps": [t.summary_dict() for t in parsed.tables],
        "selected_map": selected,
        "warnings": list(parsed.warnings),
        "upstream_source": UPSTREAM_SOURCE,
    }


def _xdf_axis_xml(axis_id: str, addr: int, count: int) -> str:
    return "\n".join((
        f'    <XDFAXIS id="{axis_id}" uniqueid="0x0">',
        f'      <EMBEDDEDDATA mmedtypeflags="0x03" mmedaddress="0x{addr:X}" '
        f'mmedelementsizebits="16" mmedcolcount="{count}" '
        'mmedmajorstridebits="0" mmedminorstridebits="0" />',
        f"      <indexcount>{count}</indexcount>",
        "      <units>raw_i16</units>",
        "      <decimalpl>0</decimalpl>",
        "      <outputtype>1</outputtype>",
        '      <MATH equation="X"><VAR id="X" /></MATH>',
        "    </XDFAXIS>",
    ))


def _xdf_const_y_axis_xml() -> str:
    return "\n".join((
        '    <XDFAXIS id="y" uniqueid="0x0">',
        "      <indexcount>1</indexcount>",
        '      <LABEL index="0" value="0" />',
        "      <units>raw</units>",
        "      <decimalpl>0</decimalpl>",
        "      <outputtype>1</outputtype>",
        '      <MATH equation="X"><VAR id="X" /></MATH>',
        "    </XDFAXIS>",
    ))


def export_xdf(raw: bytes | bytearray | memoryview, *, title: str | None = None) -> str:
    """Emit a read-only-inspection TunerPro 1.60 ``.xdf`` for all inline RL78 tables.

    Table titles are index-based (``map3d_NNN`` / ``curve2d_NNN``) and Z cells
    are exported as unsigned raw integers (``0x02`` for ``u16le``, ``0x00`` for
    ``u8``) without inventing functional labels, signedness, or scaling.
    """
    parsed = parse_slice(raw)
    hdr_title = title or f"Yamaha RL78/F13 {parsed.cal_id} (read-only inline export)"
    desc = (
        f"Read-only offline inspection XDF generated from the validated duplicated "
        f"pointer directory of Yamaha RL78/F13 calibration {parsed.cal_id} "
        f"(SHA-256 {parsed.sha256[:16]}, {parsed.n_3d} 3D maps + {parsed.n_2d} 2D curves, "
        f"scalar region 0x{parsed.scalar_offset:04X}..0x{TRAILER_OFFSET:04X}, flash base "
        f"0x{FLASH_BASE:04X}). Axes use signed i16le (0x03). Z cells are exported as raw "
        f"unsigned counts (u16le=0x02, u8=0x00); table meanings, Z signedness, and physical "
        f"units are NOT identified without the full 192 KiB firmware image. Header checksum "
        f"status: {'OK' if parsed.checksum['ok'] else 'MISMATCH'}. DO NOT edit and flash "
        f"with this XDF alone: the trailing 0x6BFE word is unresolved and yamaha_rl78 is "
        f"verify-only (hardware_tested=false)."
    )
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<XDFFORMAT version="1.60">',
        "  <XDFHEADER>",
        "    <flags>0x1</flags>",
        "    <fileversion>1.0</fileversion>",
        f"    <deftitle>{_xml_escape(hdr_title)}</deftitle>",
        f"    <description>{_xml_escape(desc)}</description>",
        "    <author>GuzziOnBoard (clean-room Yamaha RL78 inline export)</author>",
        '    <BASEOFFSET offset="0" subtract="0" />',
        '    <DEFAULTS datasizeinbits="16" sigdigits="0" outputtype="1" '
        'signed="0" lsbfirst="1" float="0" />',
        f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{SLICE_SIZE:X}" '
        'regioncolor="0x0" regionflags="0x0" name="Calibration" '
        'desc="Yamaha RL78/F13 R5F10PLH 27,648-byte slice (flash 0x3000..0x9BFF)" />',
        '    <CATEGORY index="0x0" name="3D Maps (unidentified raw)" />',
        '    <CATEGORY index="0x1" name="2D Curves (unidentified raw)" />',
        "  </XDFHEADER>",
    ]
    uid = 0x1000
    for table in parsed.tables:
        uid += 1
        bits = table.elem_bytes * 8
        tflags = "0x02" if table.elem_bytes == 2 else "0x00"
        stride = table.cols * bits
        cat = "0x1" if table.kind == "3d" else "0x2"
        lines.extend((
            f'  <XDFTABLE uniqueid="0x{uid:X}" flags="0x0">',
            f"    <title>{_xml_escape(table.name)}</title>",
            f"    <description>{table.kind.upper()} #{table.index} @ file 0x{table.header_offset:04X} "
            f"(flash 0x{FLASH_BASE + table.header_offset:05X}), {table.rows}x{table.cols}, "
            f"{table.z_type_raw}, read-only inspection.</description>",
            f'    <CATEGORYMEM index="0" category="{cat}" />',
            _xdf_axis_xml("x", table.x_offset, table.cols),
            _xdf_axis_xml("y", table.y_offset, table.rows)
            if table.y_offset is not None
            else _xdf_const_y_axis_xml(),
            '    <XDFAXIS id="z">',
            f'      <EMBEDDEDDATA mmedtypeflags="{tflags}" mmedaddress="0x{table.z_offset:X}" '
            f'mmedelementsizebits="{bits}" mmedrowcount="{table.rows}" '
            f'mmedcolcount="{table.cols}" mmedmajorstridebits="{stride}" mmedminorstridebits="0" />',
            f"      <units>{table.z_type_raw}</units>",
            "      <decimalpl>0</decimalpl>",
            "      <outputtype>1</outputtype>",
            '      <MATH equation="X"><VAR id="X" /></MATH>',
            "    </XDFAXIS>",
            "  </XDFTABLE>",
        ))
    lines.append("</XDFFORMAT>")
    return "\n".join(lines) + "\n"
