"""Read a Denso ECU's own map-lookup table, so a dump can name its tables.

A Denso SuperH/M32R engine controller from roughly 2000-2010 stores a table of
*map descriptors* in its calibration area.  Each descriptor gives one
precalculated function's axes and data: how long the x and y axes are, where the
axis breakpoints live, where the z values live, and how wide each element is.
The ECU's own code walks this table at run time, which is why it is the one
place in a Denso image where table boundaries are stated rather than guessed.

The layout below is a reverse-engineering result, not this project's invention.
It was corroborated against the public ``tientuk3/DensoToXDF`` generator
(2025-04-17), which reads the same structure for "Suzuki/Kawasaki etc." Denso
ECUs of that era, and against the catalog research that Kawasaki used Denso on
the ZX-12R, ZX-10R, ZX-14R and first-generation KLR650 FI
(``docs/KAWASAKI_ECU_FAMILIES.md``).  Nothing here was read out of a Kawasaki
ECU by this project, and no vendor file is vendored or transcribed: the
descriptor shape is restated from that published finding, and every claim this
module makes about a *particular* dump is derived from that dump's own bytes.

What this module deliberately cannot do:

* name a map.  A descriptor carries no title.  Calling "3D map x16y16 at 0x1a2b4"
  a *fuel* table would be a guess dressed as a definition, so the table titles
  this module generates name the shape and address only, and every one carries a
  provenance string pointing at the descriptor it came from.
* say anything about checksums, fitment or flashing.  A value read from a
  descriptor is a claim about an offset in one file.

The output of :func:`to_definition_payload` is a payload for
:func:`guzzionboard.definition_authoring.build_definition`, so a definition
produced from a dump goes through the same provenance gate as any other authored
file and is never written into the bundled library.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Any, Iterator, Literal

SCHEMA = "guzzionboard.denso-lookup/v1"

#: A descriptor is 4-byte aligned; the scan walks in 4-byte steps.
ALIGNMENT = 4

#: How many consecutive plausible descriptors make a candidate lookup table.
#: One is a coincidence, five in a row is a structure.
MIN_CONSECUTIVE = 5

#: Element widths a descriptor can state, in bits.
ELEMENT_BITS = (8, 16)

#: The descriptor's first byte packs three 2-bit element-width fields:
#: ``[5:4]`` = y (``00`` on 2-D maps), ``[3:2]`` = x, ``[1:0]`` = z, where
#: ``01`` selects 8-bit and ``10`` selects 16-bit (bits 7..6 are unused).
MAX_KIND_BYTE = 0x2A
VALID_2D_KINDS = frozenset({0x05, 0x06, 0x09, 0x0A})
VALID_3D_KINDS = frozenset({0x15, 0x16, 0x19, 0x1A, 0x25, 0x26, 0x29, 0x2A})

#: ``>ccxxIIxxxx`` / ``<ccxxIIxxxx`` and ``>cccxIIIxxxx`` / ``<cccxIIIxxxx`` -
#: kind byte, length byte(s), pad, addresses, trailing zeros.
_FORMAT_2D_BE = ">BBxxIIxxxx"
_FORMAT_3D_BE = ">BBBxIIIxxxx"
_FORMAT_2D_LE = "<BBxxIIxxxx"
_FORMAT_3D_LE = "<BBBxIIIxxxx"
_FORMAT_2D = _FORMAT_2D_BE
_FORMAT_3D = _FORMAT_3D_BE
SIZE_2D = struct.calcsize(_FORMAT_2D)     # 16
SIZE_3D = struct.calcsize(_FORMAT_3D)     # 20

#: A z axis is read as this many cells at most, so one bad descriptor cannot ask
#: for a gigabyte of memory.
MAX_CELLS = 4096


class DensoLayoutError(ValueError):
    """A dump does not contain a lookup table this module can read."""


@dataclass(frozen=True)
class MapEntry:
    """One descriptor: an axis pair and the data they index."""

    kind: int                 # the descriptor's own first byte
    rows: int                 # y length (1 for a 2D map)
    cols: int                 # x length
    x_address: int
    y_address: int | None
    z_address: int
    x_bits: int
    y_bits: int | None
    z_bits: int
    offset: int               # where this descriptor sits in the image

    @property
    def is_3d(self) -> bool:
        return self.kind > 0xF

    @property
    def cells(self) -> int:
        return self.rows * self.cols

    @property
    def z_bytes(self) -> int:
        return self.cells * self.z_bits // 8

    @property
    def table(self) -> str:
        """What this descriptor is, stated as shape and address only."""
        if self.is_3d:
            return (f"3D map x{self.cols}y{self.rows} at 0x{self.z_address:X} "
                    f"(descriptor 0x{self.offset:X})")
        return f"2D map x{self.cols} at 0x{self.z_address:X} (descriptor 0x{self.offset:X})"

    def as_dict(self) -> dict[str, Any]:
        return {
            "table": self.table,
            "shape": "3d" if self.is_3d else "2d",
            "cols": self.cols,
            "rows": self.rows,
            "address": self.z_address,
            "z_bits": self.z_bits,
            "x_bits": self.x_bits,
            "y_bits": self.y_bits,
            "x_address": self.x_address,
            "y_address": self.y_address,
            "descriptor_offset": self.offset,
        }


def _kind_byte(byte: int) -> str:
    """``2d`` / ``3d`` for a valid kind byte, else raise."""
    if byte in VALID_2D_KINDS:
        return "2d"
    if byte in VALID_3D_KINDS:
        return "3d"
    if byte > MAX_KIND_BYTE:
        raise DensoLayoutError(f"descriptor kind byte 0x{byte:02X} is out of range")
    raise DensoLayoutError(f"descriptor kind byte 0x{byte:02X} has invalid width bits")


def _bits(value: int, shift: int) -> int:
    code = (value >> shift) & 0x3
    if code == 1:
        return 8
    if code == 2:
        return 16
    raise DensoLayoutError(
        f"descriptor kind byte 0x{value:02X} has invalid 2-bit width {code:#04b}"
    )


def _check_byteorder(byteorder: str) -> Literal["big", "little"]:
    if byteorder == "big":
        return "big"
    if byteorder == "little":
        return "little"
    raise DensoLayoutError(f"byteorder must be 'big' or 'little', got {byteorder!r}")


def read_entry(data: bytes, offset: int, *, byteorder: str = "big") -> MapEntry:
    """Read one descriptor at ``offset``, or raise :class:`DensoLayoutError`.

    Pass ``byteorder="little"`` for little-endian Renesas RH850 Denso images,
    which share the exact 16-byte 2-D and 20-byte 3-D descriptor layout.
    """
    bo = _check_byteorder(byteorder)
    if offset < 0 or offset + SIZE_2D > len(data):
        raise DensoLayoutError("descriptor would run off the end of the image")
    kind = data[offset]
    shape = _kind_byte(kind)
    if shape == "3d":
        if offset + SIZE_3D > len(data):
            raise DensoLayoutError("descriptor would run off the end of the image")
        fmt_3d = _FORMAT_3D_BE if bo == "big" else _FORMAT_3D_LE
        _, cols, rows, x_addr, y_addr, z_addr = struct.unpack_from(fmt_3d, data, offset)
    else:
        fmt_2d = _FORMAT_2D_BE if bo == "big" else _FORMAT_2D_LE
        _, cols, x_addr, z_addr = struct.unpack_from(fmt_2d, data, offset)
        rows, y_addr = 1, None
    if cols == 0 or rows == 0:
        raise DensoLayoutError("a descriptor names a zero-length axis")
    if rows * cols > MAX_CELLS:
        raise DensoLayoutError(
            f"a descriptor asks for {rows * cols} cells, above the {MAX_CELLS} limit"
        )
    x_bits = _bits(kind, 2)
    z_bits = _bits(kind, 0)
    y_bits = _bits(kind, 4) if shape == "3d" else None
    for name, address, width in (("x", x_addr, x_bits), ("z", z_addr, z_bits)):
        if address == 0 or address >= len(data):
            raise DensoLayoutError(f"a descriptor's {name} axis is outside the image")
    if y_addr is not None:
        if y_addr == 0 or y_addr >= len(data):
            raise DensoLayoutError("a descriptor's y axis is outside the image")
        if y_addr + rows * y_bits // 8 > len(data):
            raise DensoLayoutError("a descriptor's y axis runs off the end of the image")
    if x_addr + cols * x_bits // 8 > len(data):
        raise DensoLayoutError("a descriptor's x axis runs off the end of the image")
    if z_addr + rows * cols * z_bits // 8 > len(data):
        raise DensoLayoutError("a descriptor's data runs off the end of the image")
    return MapEntry(kind=kind, rows=rows, cols=cols, x_address=x_addr,
                    y_address=y_addr, z_address=z_addr, x_bits=x_bits,
                    y_bits=y_bits, z_bits=z_bits, offset=offset)


def _padding_ok(chunk: bytes, shape: str) -> bool:
    """The pad byte and the four trailing zero bytes are constant in both kinds."""
    if shape == "3d":
        # kind, cols, rows, pad, then three 4-byte addresses, then four zeros.
        return chunk[3] in (0x00, 0xFF) and chunk[-4:] == b"\x00\x00\x00\x00"
    return chunk[2] in (0x00, 0xFF) and chunk[-4:] == b"\x00\x00\x00\x00"


def _plausible(data: bytes, offset: int) -> MapEntry | None:
    try:
        shape = _kind_byte(data[offset])
        size = SIZE_3D if shape == "3d" else SIZE_2D
        chunk = data[offset:offset + size]
        if len(chunk) != size or not _padding_ok(chunk, shape):
            return None
        return read_entry(data, offset)
    except (DensoLayoutError, struct.error):
        return None


def find_lookup_table(data: bytes, *, position: int | None = None,
                      min_consecutive: int = MIN_CONSECUTIVE) -> int:
    """Return the byte offset where the descriptor table starts.

    ``position`` skips the scan: a caller who knows the offset from a disassembly
    can state it, and the descriptors are then read from there without the
    heuristics below ever deciding anything.
    """
    if position is not None:
        if not 0 <= position < len(data):
            raise DensoLayoutError("the given lookup-table offset is outside the image")
        return position
    if len(data) < SIZE_2D * min_consecutive:
        raise DensoLayoutError("the image is too small to contain a lookup table")
    scan = 0
    while scan + SIZE_2D <= len(data):
        started = _plausible(data, scan) is not None
        if not started:
            scan += ALIGNMENT
            continue
        offset, found, walk = scan, 0, scan
        while walk + SIZE_2D <= len(data) and _plausible(data, walk) is not None:
            found += 1
            if found >= min_consecutive:
                return offset
            walk += SIZE_3D if _plausible(data, walk).is_3d else SIZE_2D  # type: ignore[union-attr]
        scan = offset + ALIGNMENT
    raise DensoLayoutError(
        "no map lookup table was found in this image; pass the offset read from a "
        "disassembly, or the dump may not be a Denso SuperH/M32R calibration"
    )


def iter_entries(data: bytes, *, position: int | None = None) -> Iterator[MapEntry]:
    """Yield every descriptor in the table, stopping at the first implausible one."""
    offset = find_lookup_table(data, position=position)
    while offset + SIZE_2D <= len(data):
        entry = _plausible(data, offset)
        if entry is None:
            break
        yield entry
        offset += SIZE_3D if entry.is_3d else SIZE_2D


def read_axis(
    data: bytes, entry: MapEntry, axis: str, *, byteorder: str = "big"
) -> list[float]:
    """The breakpoints of one axis, in the descriptor's own declared width/order."""
    bo = _check_byteorder(byteorder)
    if axis == "x":
        address, count, bits = entry.x_address, entry.cols, entry.x_bits
    elif axis == "y":
        if entry.y_address is None or entry.y_bits is None:
            raise DensoLayoutError("a 2D map has no y axis to read")
        address, count, bits = entry.y_address, entry.rows, entry.y_bits
    else:
        raise DensoLayoutError(f"unknown axis {axis!r}")
    width = bits // 8
    return [float(int.from_bytes(data[address + i * width: address + (i + 1) * width],
                                 bo))
            for i in range(count)]


def check_axes(
    data: bytes, entry: MapEntry, *, byteorder: str = "big"
) -> dict[str, Any]:
    """What the breakpoints themselves say about this descriptor.

    A real axis is ordered: RPM rises, a load axis rises, a temperature axis
    falls or rises.  An unordered axis is the strongest cheap signal that the
    descriptor is aligned to the wrong place, so it is reported rather than
    silently accepted.
    """
    out: dict[str, Any] = {"ordered": True, "axes": {}}
    for axis in ("x", "y"):
        try:
            values = read_axis(data, entry, axis, byteorder=byteorder)
        except DensoLayoutError:
            continue
        rising = all(b >= a for a, b in zip(values, values[1:]))
        falling = all(b <= a for a, b in zip(values, values[1:]))
        changes = len({round(v, 6) for v in values}) > 1
        ordered = (rising or falling) and changes
        out["axes"][axis] = {
            "first": values[0], "last": values[-1],
            "min": min(values), "max": max(values),
            "ordered": ordered, "direction": (
                "rising" if rising and changes else "falling" if falling and changes
                else "constant" if not changes else "unordered"),
        }
        if not ordered:
            out["ordered"] = False
    return out


def scan_inline_entries(
    data: bytes,
    *,
    start: int = 0,
    end: int | None = None,
    byteorder: str = "little",
    min_axis: int = 2,
    max_axis: int = 64,
    require_ordered: bool = True,
    require_aligned_pointers: bool = True,
) -> list[MapEntry]:
    """Scan a calibration window for inline Denso map descriptors.

    Unlike big-endian SuperH/M32R images that pack descriptors into a single
    contiguous lookup array, little-endian Renesas RH850 Denso images interleave
    descriptors alongside their axes and table data.  Every candidate is gated
    on strict zero padding (pad byte(s) and trailing 4 zero bytes), pointers and
    payloads contained within ``[start, end)``, optional 2-byte alignment for
    16-bit elements, and (by default) monotonic non-constant axes.
    """
    bo = _check_byteorder(byteorder)
    hi = len(data) if end is None else end
    if not (0 <= start <= hi <= len(data)):
        raise DensoLayoutError("scan window [start, end) is outside the image")
    fmt_2d = _FORMAT_2D_BE if bo == "big" else _FORMAT_2D_LE
    fmt_3d = _FORMAT_3D_BE if bo == "big" else _FORMAT_3D_LE
    start_aligned = (start + ALIGNMENT - 1) & ~(ALIGNMENT - 1)
    entries: list[MapEntry] = []
    for off in range(start_aligned, hi - SIZE_2D + 1, ALIGNMENT):
        kind = data[off]
        if kind in VALID_3D_KINDS:
            if off + SIZE_3D > hi or data[off + 3] != 0:
                continue
            if data[off + 16 : off + 20] != b"\x00\x00\x00\x00":
                continue
            _, cols, rows, x_addr, y_addr, z_addr = struct.unpack_from(fmt_3d, data, off)
            if not (min_axis <= cols <= max_axis and min_axis <= rows <= max_axis):
                continue
            y_bits: int | None = 8 if ((kind >> 4) & 3) == 1 else 16
        elif kind in VALID_2D_KINDS:
            if data[off + 2] != 0 or data[off + 3] != 0:
                continue
            if data[off + 12 : off + 16] != b"\x00\x00\x00\x00":
                continue
            _, cols, x_addr, z_addr = struct.unpack_from(fmt_2d, data, off)
            if not (min_axis <= cols <= max_axis):
                continue
            rows, y_addr, y_bits = 1, None, None
        else:
            continue
        x_bits = 8 if ((kind >> 2) & 3) == 1 else 16
        z_bits = 8 if (kind & 3) == 1 else 16
        xw, zw = x_bits // 8, z_bits // 8
        if not (start <= x_addr and x_addr + cols * xw <= hi):
            continue
        if not (start <= z_addr and z_addr + rows * cols * zw <= hi):
            continue
        if require_aligned_pointers and ((xw == 2 and x_addr & 1) or (zw == 2 and z_addr & 1)):
            continue
        if y_addr is not None and y_bits is not None:
            yw = y_bits // 8
            if not (start <= y_addr and y_addr + rows * yw <= hi):
                continue
            if require_aligned_pointers and yw == 2 and y_addr & 1:
                continue
        entry = MapEntry(
            kind=kind, rows=rows, cols=cols, x_address=x_addr, y_address=y_addr,
            z_address=z_addr, x_bits=x_bits, y_bits=y_bits, z_bits=z_bits, offset=off,
        )
        if require_ordered and not check_axes(data, entry, byteorder=bo)["ordered"]:
            continue
        entries.append(entry)
    return entries


def describe(data: bytes, *, position: int | None = None) -> dict[str, Any]:
    """Screen one dump: where the table is, what it declares, and what is odd."""
    offset = find_lookup_table(data, position=position)
    entries = list(iter_entries(data, position=offset))
    if not entries:
        raise DensoLayoutError("the lookup-table offset holds no readable descriptor")
    rows = []
    unordered = 0
    for entry in entries:
        axes = check_axes(data, entry)
        if not axes["ordered"]:
            unordered += 1
        rows.append({**entry.as_dict(), "axes": axes["axes"], "axes_ordered": axes["ordered"]})
    three_d = sum(1 for entry in entries if entry.is_3d)
    spans = sorted({(row["address"], row["address"] + entry.z_bytes)
                    for row, entry in zip(rows, entries)})
    overlap = any(a_end > b_start for (_, a_end), (b_start, _) in zip(spans, spans[1:]))
    return {
        "schema": SCHEMA,
        "mode": "denso-lookup",
        "lookup_table_offset": offset,
        "descriptors": len(entries),
        "maps_3d": three_d,
        "maps_2d": len(entries) - three_d,
        "unordered_axes": unordered,
        "data_regions_overlap": overlap,
        "tables": rows,
        "note": (
            "A descriptor states an axis pair and its data. It does not name the "
            "function, so these are shapes and addresses, not fuel or ignition "
            "tables. Nothing here is a checksum, fitment or flash claim."
        ),
    }


def to_definition_payload(data: bytes, *, family: str, title: str,
                          provenance: str, profile: str | None = None,
                          image_sha256: str = "", source: str = "",
                          position: int | None = None,
                          require_ordered: bool = True) -> dict[str, Any]:
    """Build a ``build_definition()`` payload from a dump's own descriptors.

    ``source`` names where the offset came from and is recorded on every table.
    With ``require_ordered`` (the default) a descriptor whose axes are not ordered
    is not turned into a table: an unordered axis means the descriptor is
    probably misplaced, and an editable table at the wrong offset is exactly the
    failure this module exists to avoid.
    """
    if not str(source).strip():
        raise DensoLayoutError(
            "a definition from a dump must say where the layout came from; pass "
            "source= with the lookup-table offset's origin"
        )
    report = describe(data, position=position)
    tables = []
    skipped = []
    for row in report["tables"]:
        if require_ordered and not row["axes_ordered"]:
            skipped.append({"table": row["table"], "reason": "axes are not ordered"})
            continue
        tables.append({
            "title": row["table"],
            "address": row["address"],
            "rows": row["rows"],
            "cols": row["cols"],
            "element_bytes": row["z_bits"] // 8,
            "signed": False,
            "little_endian": False,
            "units": "",
            "equation": "X",
            # The breakpoints are read back from this image, so the authored
            # definition carries their real addresses instead of placeholder
            # labels taken from whatever sits at offset 0.
            "x_axis": {"address": row["x_address"],
                       "element_bytes": row["x_bits"] // 8,
                       "little_endian": False},
            **({"y_axis": {"address": row["y_address"],
                           "element_bytes": row["y_bits"] // 8,
                           "little_endian": False}}
               if row["y_address"] else {}),
            "source": (
                f"{source}: descriptor at 0x{row['descriptor_offset']:X}, axes at "
                f"0x{row['x_address']:X}"
                + (f" / 0x{row['y_address']:X}" if row["y_address"] else "")
            ),
            "verified": (
                "axis breakpoints read back from this image and are ordered; the "
                "function this map computes is not identified"
            ),
        })
    payload: dict[str, Any] = {
        "title": title,
        "family": family,
        "provenance": provenance,
        "image_sha256": image_sha256,
        "region_size": len(data),
        "tables": tables,
    }
    if profile:
        payload["profile"] = profile
    return {"payload": payload, "screened": report, "skipped": skipped}
