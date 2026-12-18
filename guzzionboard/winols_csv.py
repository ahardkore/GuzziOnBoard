"""Offline WinOLS map-list CSV (``;``-delimited) ↔ TunerPro 1.60 XDF converter.

Clean-room implementation of WinOLS's semicolon-delimited map-list export/import
column layout (header starting with ``Name;IdName;FolderName``; cross-checked
against ``nyetlabs/xdfkit`` @ ``4ec935562bb8``, LGPL-3.0; no code or map files
copied).

Honesty & safety rules:
- Input files must be absolute paths to regular, non-symlink files (<= 32 MiB).
- Rows that cannot be represented losslessly as a TunerPro 1.60 table/constant
  (``bReciprocal=1``, non-zero ``SkipBytes``/``LineSkipBytes``, bit-level
  ``eBits`` or unknown ``DataOrg``, backwards/additive/subtractive axes, or
  invalid addresses/dimensions) are **skipped** with explicit reasons in
  ``skipped_items`` rather than approximated.
- Generated XDFs are draft review definitions (``flash_ready: false``,
  ``hardware_tested: false``) with no checksum plugin or fitment claim.
- ``from-xdf`` exports tables and constants whose equations are linear
  (``a*X + b``) into the standard 64-column WinOLS map-list CSV (CRLF, ``;``,
  ``$HEX`` addresses), listing non-linear or unsupported items in
  ``skipped_items``.
"""

from __future__ import annotations

import csv
import hashlib
import io
import math
import os
import secrets
import stat
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

from . import maps, resources
from .asam_a2l import _fmt_num
from .ecu_tune import _identity
from .hex_image import parse_address
from .triumph_keihin_tune import _require_abs_path, _safe_tag, _write_exclusive, _write_output

MAX_CSV_BYTES = 32 * 1024 * 1024
RESEARCH_SUBDIR = "winols-csv"
MAGIC_PREFIX = "Name;IdName;FolderName"

WINOLS_HEADER: tuple[str, ...] = (
    "Name", "IdName", "FolderName", "Type", "ViewMode", "RWin", "DataOrg",
    "bReciprocal", "bSigned", "bDelta", "bPercent", "bOriginal", "bOriginalValues",
    "Columns", "Rows", "Radix", "Comment", "Precision", "SkipBytes", "LineSkipBytes",
    "ValueRangeMin", "ValueRangeMax", "ValueRangeLock", "Marker",
    "Fieldvalues.Name", "Fieldvalues.Unit", "Fieldvalues.Factor", "Fieldvalues.Offset",
    "Fieldvalues.StartAddr.Cpu", "Fieldvalues.StartAddr",
    "AxisX.Name", "AxisX.IdName", "AxisX.Unit", "AxisX.Factor", "AxisX.Offset", "AxisX.Radix",
    "AxisX.bBackwards", "AxisX.bReciprocal", "AxisX.bSigned", "AxisX.Precision",
    "AxisX.DataSrc", "AxisX.DataHeader", "AxisX.DataAddr.Cpu", "AxisX.DataAddr",
    "AxisX.DataOrg", "AxisX.SignatureByte", "AxisX.SkipBytes",
    "AxisY.Name", "AxisY.IdName", "AxisY.Unit", "AxisY.Factor", "AxisY.Offset", "AxisY.Radix",
    "AxisY.bBackwards", "AxisY.bReciprocal", "AxisY.bSigned", "AxisY.Precision",
    "AxisY.DataSrc", "AxisY.DataHeader", "AxisY.DataAddr.Cpu", "AxisY.DataAddr",
    "AxisY.DataOrg", "AxisY.SignatureByte", "AxisY.SkipBytes",
)

_DATA_ORG_MAP: dict[str, tuple[int, bool, bool]] = {
    # DataOrg -> (bits, little_endian, is_float)
    "ebyte": (8, False, False),
    "ehilo": (16, False, False),
    "elohi": (16, True, False),
    "ehilohilo": (32, False, False),
    "elohilohi": (32, True, False),
    "efloathilo": (32, False, True),
    "efloatlohi": (32, True, True),
}

_IMAGE_AXIS_SOURCES = {
    "erom", "eeprom", "edatasrcrom", "edatasrceprom",
}
_UNSUPPORTED_AXIS_SOURCES = {
    "eeproma": "additive",
    "eepromadd": "additive",
    "edatasrcepromadd": "additive",
    "eepromsub": "subtractive",
    "edatasrcepromsub": "subtractive",
    "eepromsubtract": "subtractive",
    "eeprombackwards": "backwards",
    "edatasrceprombackwards": "backwards",
}
_ORDINAL_AXIS_SOURCES = {"", "edatasrcnone", "none", "efreeeditable", "edatasrcfreeeditable"}


class WinolsCsvError(ValueError):
    """Raised when a WinOLS map-list CSV or XDF input is invalid or unsafe."""


def _read_regular_bytes(path: Path, *, limit: int, label: str) -> bytes:
    try:
        before = path.lstat()
    except OSError as exc:
        raise WinolsCsvError(f"Cannot read {label} {path}: {exc}") from exc
    if stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(before.st_mode):
        raise WinolsCsvError(f"{label} must be a regular, non-symlink file: {path}")
    if before.st_size > limit:
        raise WinolsCsvError(f"{label} exceeds {limit // (1024 * 1024)} MiB limit")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise WinolsCsvError(f"Cannot open {label} {path}: {exc}") from exc
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or _identity(before) != _identity(opened):
            raise WinolsCsvError(f"{label} changed while opening")
        if opened.st_size > limit:
            raise WinolsCsvError(f"{label} exceeds {limit // (1024 * 1024)} MiB limit")
        data = stream.read(limit + 1)
        if len(data) > limit:
            raise WinolsCsvError(f"{label} exceeds {limit // (1024 * 1024)} MiB limit")
        if (
            _identity(opened) != _identity(os.fstat(stream.fileno()))
            or _identity(opened) != _identity(path.lstat())
            or len(data) != opened.st_size
        ):
            raise WinolsCsvError(f"{label} changed while reading")
    return data


def _decode_text(data: bytes) -> str:
    if b"\x00" in data[:1024]:
        raise WinolsCsvError("Binary bytes detected — expected text WinOLS map-list CSV")
    if data.startswith(b"\xef\xbb\xbf"):
        try:
            return data[3:].decode("utf-8")
        except UnicodeDecodeError:
            return data[3:].decode("latin-1")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def is_winols_csv(raw: bytes | bytearray | memoryview) -> bool:
    """Return True when ``raw`` starts with a WinOLS semicolon map-list header."""
    head = bytes(raw[:512])
    if not head or b"\x00" in head:
        return False
    if head.startswith(b"\xef\xbb\xbf"):
        head = head[3:]
    first_line = head.splitlines()[0].decode("latin-1", errors="ignore").strip()
    if first_line.startswith(MAGIC_PREFIX):
        return True
    parts = [p.strip().strip('"') for p in first_line.split(";")]
    return "Name" in parts and "Fieldvalues.StartAddr" in parts


def _parse_hex_addr(raw: str) -> int | None:
    s = raw.strip()
    if not s or s == "-":
        return None
    if s.startswith("$"):
        s = "0x" + s[1:]
    elif not s.lower().startswith("0x"):
        s = "0x" + s
    try:
        val = int(s, 16)
    except ValueError as exc:
        raise WinolsCsvError(f"Invalid WinOLS address {raw!r}") from exc
    if val < 0:
        raise WinolsCsvError(f"Negative WinOLS address {raw!r}")
    return val


def _parse_int(raw: str, default: int = 0) -> int:
    s = raw.strip()
    if not s or s == "-" or s.lower() == "none":
        return default
    try:
        return int(s, 10)
    except ValueError as exc:
        raise WinolsCsvError(f"Invalid integer {raw!r}") from exc


def _parse_float(raw: str, default: float) -> float:
    s = raw.strip()
    if not s or s == "-" or s.lower() == "none":
        return default
    # European WinOLS CSV exports are ';'-delimited and may write '0,75' for 0.75.
    if "." not in s and s.count(",") == 1:
        s = s.replace(",", ".")
    try:
        val = float(s)
    except ValueError as exc:
        raise WinolsCsvError(f"Invalid float {raw!r}") from exc
    if not math.isfinite(val):
        raise WinolsCsvError(f"Non-finite float {raw!r}")
    return val


def _clean_unit(raw: str) -> str:
    s = raw.strip()
    return "" if s == "-" else s


def _encode_flags(bits: int, signed: bool, little_endian: bool, is_float: bool, col_major: bool = False) -> str:
    if is_float:
        flags = 0x10000 | (0x02 if little_endian else 0x00) | (0x04 if col_major else 0x00)
        return f"0x{flags:X}"
    flags = (0x01 if signed else 0x00) | (0x02 if (bits > 8 and little_endian) else 0x00) | (0x04 if col_major else 0x00)
    return f"0x{flags:02X}"


def _linear_equation(factor: float, offset: float) -> str:
    if factor == 1.0 and offset == 0.0:
        return "X"
    if offset == 0.0:
        return f"X*{_fmt_num(factor)}"
    if factor == 1.0:
        return f"X+{_fmt_num(offset)}" if offset > 0 else f"X-{_fmt_num(-offset)}"
    if factor == 0.0:
        return _fmt_num(offset)
    sign = "+" if offset > 0 else "-"
    return f"X*{_fmt_num(factor)}{sign}{_fmt_num(abs(offset))}"


def _extract_linear_coeffs(equation: str | None) -> tuple[float, float] | None:
    """Recover ``(factor, offset)`` if ``equation`` is affine over ``X``."""
    eq = (equation or "X").strip()
    if not eq or eq == "X":
        return 1.0, 0.0
    try:
        y0 = float(maps.eval_math(eq, 0.0))
        y1 = float(maps.eval_math(eq, 1.0))
        y2 = float(maps.eval_math(eq, 10.0))
        ym = float(maps.eval_math(eq, 37.0))
    except Exception:
        return None
    if not all(math.isfinite(v) for v in (y0, y1, y2, ym)):
        return None
    factor = y1 - y0
    offset = y0
    scale = max(1.0, abs(y0), abs(y1), abs(y2), abs(ym))
    if abs(y2 - (factor * 10.0 + offset)) > 1e-6 * scale:
        return None
    if abs(ym - (factor * 37.0 + offset)) > 1e-6 * scale:
        return None
    return factor, offset


def _data_org_from_embedded(emb: maps.Embedded, *, default_little_endian: bool = False) -> str | None:
    le = default_little_endian if emb.little_endian is None else bool(emb.little_endian)
    if emb.is_float:
        if emb.size_bits != 32:
            return None
        return "eFloatLoHi" if le else "eFloatHiLo"
    if emb.size_bits == 8:
        return "eByte"
    if emb.size_bits == 16:
        return "eLoHi" if le else "eHiLo"
    if emb.size_bits == 32:
        return "eLoHiLoHi" if le else "eHiLoHiLo"
    return None


@dataclass(frozen=True)
class WinolsAxis:
    name: str
    id_name: str
    units: str
    factor: float
    offset: float
    precision: int
    source: str
    address: int | None
    data_org: str
    signed: bool
    backwards: bool
    reciprocal: bool
    skip_bytes: int


@dataclass(frozen=True)
class WinolsEntry:
    row_number: int
    name: str
    id_name: str
    folder: str
    kind: str
    data_org: str
    signed: bool
    reciprocal: bool
    columns: int
    rows: int
    precision: int
    skip_bytes: int
    line_skip_bytes: int
    comment: str
    units: str
    factor: float
    offset: float
    address: int
    axis_x: WinolsAxis
    axis_y: WinolsAxis


@dataclass
class ParsedWinolsCsv:
    header: list[str]
    entries: list[WinolsEntry] = field(default_factory=list)
    parse_errors: list[dict[str, Any]] = field(default_factory=list)
    folders: dict[str, int] = field(default_factory=dict)


def _cell(row: list[str], idx: dict[str, int], col: str) -> str:
    pos = idx.get(col)
    if pos is None or pos >= len(row):
        return ""
    return row[pos].strip()


def _parse_axis(row: list[str], idx: dict[str, int], prefix: str) -> WinolsAxis:
    return WinolsAxis(
        name=_cell(row, idx, f"{prefix}.Name"),
        id_name=_cell(row, idx, f"{prefix}.IdName"),
        units=_clean_unit(_cell(row, idx, f"{prefix}.Unit")),
        factor=_parse_float(_cell(row, idx, f"{prefix}.Factor"), 1.0),
        offset=_parse_float(_cell(row, idx, f"{prefix}.Offset"), 0.0),
        precision=min(6, max(0, _parse_int(_cell(row, idx, f"{prefix}.Precision"), 2))),
        source=_cell(row, idx, f"{prefix}.DataSrc"),
        address=_parse_hex_addr(_cell(row, idx, f"{prefix}.DataAddr")),
        data_org=_cell(row, idx, f"{prefix}.DataOrg"),
        signed=_cell(row, idx, f"{prefix}.bSigned") == "1",
        backwards=_cell(row, idx, f"{prefix}.bBackwards") == "1",
        reciprocal=_cell(row, idx, f"{prefix}.bReciprocal") == "1",
        skip_bytes=_parse_int(_cell(row, idx, f"{prefix}.SkipBytes"), 0),
    )


def parse_winols_csv(raw: bytes | bytearray | memoryview) -> ParsedWinolsCsv:
    """Parse a WinOLS semicolon-delimited map-list CSV into typed entries."""
    data = bytes(raw)
    if not data:
        raise WinolsCsvError("Empty WinOLS CSV file")
    if len(data) > MAX_CSV_BYTES:
        raise WinolsCsvError(f"WinOLS CSV exceeds {MAX_CSV_BYTES // (1024 * 1024)} MiB limit")
    text = _decode_text(data)
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=";")
    try:
        header = next(reader)
    except StopIteration as exc:
        raise WinolsCsvError("Empty WinOLS CSV file") from exc
    cleaned_header = [h.strip().lstrip("\ufeff") for h in header]
    idx = {name: i for i, name in enumerate(cleaned_header) if name}
    if "Name" not in idx:
        raise WinolsCsvError("Not a WinOLS map-list CSV (missing 'Name' column; expected ';'-delimited header)")
    if "Fieldvalues.StartAddr" not in idx:
        raise WinolsCsvError("Not a WinOLS map-list CSV (missing 'Fieldvalues.StartAddr' column)")

    parsed = ParsedWinolsCsv(header=cleaned_header)
    for row_num, row in enumerate(reader, start=2):
        if not any(cell.strip() for cell in row):
            continue
        name = _cell(row, idx, "Name")
        id_name = _cell(row, idx, "IdName")
        label = name or id_name or f"row_{row_num}"
        try:
            addr = _parse_hex_addr(_cell(row, idx, "Fieldvalues.StartAddr"))
            if addr is None:
                raise WinolsCsvError("missing Fieldvalues.StartAddr")
            cols = _parse_int(_cell(row, idx, "Columns"), 1)
            rows_n = _parse_int(_cell(row, idx, "Rows"), 1)
            if cols <= 0:
                cols = 1
            if rows_n <= 0:
                rows_n = 1
            folder = _cell(row, idx, "FolderName")
            entry = WinolsEntry(
                row_number=row_num,
                name=label,
                id_name=id_name,
                folder=folder,
                kind=_cell(row, idx, "Type"),
                data_org=_cell(row, idx, "DataOrg"),
                signed=_cell(row, idx, "bSigned") == "1",
                reciprocal=_cell(row, idx, "bReciprocal") == "1",
                columns=cols,
                rows=rows_n,
                precision=min(6, max(0, _parse_int(_cell(row, idx, "Precision"), 2))),
                skip_bytes=_parse_int(_cell(row, idx, "SkipBytes"), 0),
                line_skip_bytes=_parse_int(_cell(row, idx, "LineSkipBytes"), 0),
                comment=_cell(row, idx, "Comment"),
                units=_clean_unit(_cell(row, idx, "Fieldvalues.Unit")),
                factor=_parse_float(_cell(row, idx, "Fieldvalues.Factor"), 1.0),
                offset=_parse_float(_cell(row, idx, "Fieldvalues.Offset"), 0.0),
                address=addr,
                axis_x=_parse_axis(row, idx, "AxisX"),
                axis_y=_parse_axis(row, idx, "AxisY"),
            )
            parsed.entries.append(entry)
            if folder:
                parsed.folders[folder] = parsed.folders.get(folder, 0) + 1
        except WinolsCsvError as exc:
            parsed.parse_errors.append({"row": row_num, "name": label, "reason": str(exc)})
    return parsed


def _build_axis_xml(axis_id: str, count: int, ax: WinolsAxis, base_offset: int) -> tuple[str | None, str | None]:
    src_key = ax.source.strip().lower()
    if src_key in _UNSUPPORTED_AXIS_SOURCES:
        return None, f"{axis_id} axis uses unsupported {_UNSUPPORTED_AXIS_SOURCES[src_key]} DataSrc ({ax.source!r})"
    if ax.backwards:
        return None, f"{axis_id} axis has bBackwards=1"
    if ax.reciprocal:
        return None, f"{axis_id} axis has bReciprocal=1"
    if ax.skip_bytes != 0:
        return None, f"{axis_id} axis has non-zero SkipBytes ({ax.skip_bytes})"

    is_image = src_key in _IMAGE_AXIS_SOURCES
    if not is_image and src_key not in _ORDINAL_AXIS_SOURCES:
        return None, f"{axis_id} axis uses unrecognized DataSrc ({ax.source!r})"

    units_xml = f"<units>{_xml_escape(ax.units)}</units>" if ax.units else ""
    lines = [f'    <XDFAXIS id="{axis_id}">']
    if is_image and ax.address is not None and ax.address > 0:
        org_key = ax.data_org.strip().lower()
        spec = _DATA_ORG_MAP.get(org_key)
        if spec is None:
            return None, f"{axis_id} axis uses unsupported DataOrg ({ax.data_org!r})"
        bits, is_le, is_float = spec
        rel = ax.address - base_offset
        if rel < 0:
            return None, f"{axis_id} axis address 0x{ax.address:X} is below base_offset 0x{base_offset:X}"
        flags = _encode_flags(bits, ax.signed, is_le, is_float)
        eq = _linear_equation(ax.factor, ax.offset)
        lines.append(
            f'      <EMBEDDEDDATA mmedtypeflags="{flags}" mmedaddress="0x{rel:X}" '
            f'mmedelementsizebits="{bits}" mmedcolcount="{count}" mmedmajorstridebits="0" mmedminorstridebits="0" />'
        )
        lines.append(f"      <indexcount>{count}</indexcount>")
        if units_xml:
            lines.append(f"      {units_xml}")
        lines.append(f"      <decimalpl>{ax.precision}</decimalpl>")
        lines.append(f'      <MATH equation="{_xml_escape(eq)}"><VAR id="X" /></MATH>')
    else:
        lines.append(f"      <indexcount>{count}</indexcount>")
        if units_xml:
            lines.append(f"      {units_xml}")
        lines.append(f"      <decimalpl>{ax.precision}</decimalpl>")
        lines.append("      <embedinfo type=\"1\" />")
        for idx_i in range(count):
            lines.append(f'      <LABEL index="{idx_i}" value="{idx_i}" />')
        lines.append('      <MATH equation="X"><VAR id="X" /></MATH>')
    lines.append("    </XDFAXIS>")
    return "\n".join(lines), None


def convert_winols_csv_to_xdf(
    parsed: ParsedWinolsCsv,
    *,
    base_offset: int = 0,
    search: str | None = None,
    folder: str | None = None,
    title: str | None = None,
    max_items: int = 2000,
) -> tuple[str, dict[str, Any]]:
    """Convert a parsed WinOLS CSV into TunerPro 1.60 XDF XML + summary metadata."""
    if base_offset < 0:
        raise WinolsCsvError("base_offset must be non-negative")
    if not (1 <= max_items <= 20000):
        raise WinolsCsvError("max_items must be between 1 and 20000")

    needle = (search or "").strip().casefold()
    folder_filter = (folder or "").strip().casefold()

    categories: dict[str, int] = {}
    body_blocks: list[str] = []
    skipped: list[dict[str, Any]] = list(parsed.parse_errors)
    matched = 0
    converted_tables = 0
    converted_constants = 0
    max_end = 0
    uid_counter = 1
    truncated = False

    for entry in parsed.entries:
        if folder_filter and entry.folder.casefold() != folder_filter:
            continue
        if needle and needle not in entry.name.casefold() and needle not in entry.id_name.casefold():
            continue
        matched += 1
        if converted_tables + converted_constants >= max_items:
            truncated = True
            break
        if entry.reciprocal:
            skipped.append({"row": entry.row_number, "name": entry.name, "reason": "bReciprocal=1 is not converted"})
            continue
        if entry.skip_bytes != 0 or entry.line_skip_bytes != 0:
            skipped.append({
                "row": entry.row_number,
                "name": entry.name,
                "reason": f"non-zero stride (SkipBytes={entry.skip_bytes}, LineSkipBytes={entry.line_skip_bytes})",
            })
            continue
        org_key = entry.data_org.strip().lower()
        spec = _DATA_ORG_MAP.get(org_key)
        if spec is None:
            skipped.append({"row": entry.row_number, "name": entry.name, "reason": f"unsupported DataOrg {entry.data_org!r}"})
            continue
        bits, is_le, is_float = spec
        rel_addr = entry.address - base_offset
        if rel_addr < 0:
            skipped.append({
                "row": entry.row_number,
                "name": entry.name,
                "reason": f"address 0x{entry.address:X} is below base_offset 0x{base_offset:X}",
            })
            continue
        if entry.columns > 4096 or entry.rows > 4096 or entry.columns * entry.rows > 65536:
            skipped.append({
                "row": entry.row_number,
                "name": entry.name,
                "reason": f"dimensions {entry.columns}x{entry.rows} exceed safety limit",
            })
            continue

        cat_xml = ""
        if entry.folder:
            cat_idx = categories.setdefault(entry.folder, len(categories))
            cat_xml = f'    <CATEGORYMEM index="0" category="{cat_idx + 1}" />'

        desc_parts = [p for p in (entry.id_name if entry.id_name != entry.name else "", entry.comment) if p]
        desc_xml = f"    <description>{_xml_escape(' — '.join(desc_parts))}</description>" if desc_parts else ""
        units_xml = f"    <units>{_xml_escape(entry.units)}</units>" if entry.units else ""
        eq = _linear_equation(entry.factor, entry.offset)
        item_end = rel_addr + (entry.rows * entry.columns * (bits // 8))
        max_end = max(max_end, item_end)

        if entry.rows == 1 and entry.columns == 1 and entry.kind not in ("eZweidim", "eZweidimInverse", "e2dInverse"):
            flags = _encode_flags(bits, entry.signed, is_le, is_float)
            block = [
                f'  <XDFCONSTANT uniqueid="0x{uid_counter:X}">',
                f"    <title>{_xml_escape(entry.name)}</title>",
            ]
            if desc_xml:
                block.append(desc_xml)
            if cat_xml:
                block.append(cat_xml)
            if units_xml:
                block.append(units_xml)
            block.append(
                f'    <EMBEDDEDDATA mmedtypeflags="{flags}" mmedaddress="0x{rel_addr:X}" '
                f'mmedelementsizebits="{bits}" mmedmajorstridebits="0" mmedminorstridebits="0" />'
            )
            block.append(f"    <decimalpl>{entry.precision}</decimalpl>")
            block.append(f'    <MATH equation="{_xml_escape(eq)}"><VAR id="X" /></MATH>')
            block.append("  </XDFCONSTANT>")
            body_blocks.append("\n".join(block))
            converted_constants += 1
            uid_counter += 1
            continue

        col_major = entry.kind in ("eZweidimInverse", "e2dInverse")
        x_xml, x_err = _build_axis_xml("x", entry.columns, entry.axis_x, base_offset)
        if x_err or x_xml is None:
            skipped.append({"row": entry.row_number, "name": entry.name, "reason": x_err or "invalid X axis"})
            continue
        y_xml, y_err = _build_axis_xml("y", entry.rows, entry.axis_y, base_offset)
        if y_err or y_xml is None:
            skipped.append({"row": entry.row_number, "name": entry.name, "reason": y_err or "invalid Y axis"})
            continue

        flags = _encode_flags(bits, entry.signed, is_le, is_float, col_major=col_major)
        block = [
            f'  <XDFTABLE uniqueid="0x{uid_counter:X}">',
            f"    <title>{_xml_escape(entry.name)}</title>",
        ]
        if desc_xml:
            block.append(desc_xml)
        if cat_xml:
            block.append(cat_xml)
        block.append(x_xml)
        block.append(y_xml)
        block.append('    <XDFAXIS id="z">')
        block.append(
            f'      <EMBEDDEDDATA mmedtypeflags="{flags}" mmedaddress="0x{rel_addr:X}" '
            f'mmedelementsizebits="{bits}" mmedrowcount="{entry.rows}" mmedcolcount="{entry.columns}" '
            f'mmedmajorstridebits="0" mmedminorstridebits="0" />'
        )
        if units_xml:
            block.append(f"  {units_xml}")
        block.append(f"      <decimalpl>{entry.precision}</decimalpl>")
        block.append(f'      <MATH equation="{_xml_escape(eq)}"><VAR id="X" /></MATH>')
        block.append("    </XDFAXIS>")
        block.append("  </XDFTABLE>")
        body_blocks.append("\n".join(block))
        converted_tables += 1
        uid_counter += 1

    region_size = max(0x1000, max_end)
    def_title = (title or "WinOLS CSV Import (Draft)").strip() or "WinOLS CSV Import (Draft)"
    header_lines = [
        '<XDFFORMAT version="1.60">',
        "  <XDFHEADER>",
        "    <flags>0x1</flags>",
        "    <fileversion>0.1-draft</fileversion>",
        f"    <deftitle>{_xml_escape(def_title)}</deftitle>",
        "    <description>Converted from user-supplied WinOLS map-list CSV. Review-only draft; no checksum or fitment claim.</description>",
        "    <author>GuzziOnBoard winols_csv</author>",
        '    <BASEOFFSET offset="0" subtract="0" />',
        f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{region_size:X}" regionflags="0x0" name="Binary File" desc="Imported WinOLS CSV draft" />',
    ]
    for cat_name, cat_idx in categories.items():
        header_lines.append(f'    <CATEGORY index="0x{cat_idx:X}" name="{_xml_escape(cat_name)}" />')
    header_lines.append("  </XDFHEADER>")
    xdf_xml = "\n".join(header_lines + body_blocks + ["</XDFFORMAT>", ""])

    meta: dict[str, Any] = {
        "title": def_title,
        "base_offset": f"0x{base_offset:X}",
        "total_entries": len(parsed.entries),
        "matched_entries": matched,
        "converted_tables": converted_tables,
        "converted_constants": converted_constants,
        "converted_items": converted_tables + converted_constants,
        "truncated": truncated,
        "max_items": max_items,
        "skipped_count": len(skipped),
        "skipped_items": skipped[:100],
        "categories": len(categories),
    }
    return xdf_xml, meta


def convert_xdf_to_winols_csv(xdf: maps.XdfFile) -> tuple[bytes, dict[str, Any]]:
    """Export an ``XdfFile`` into standard 64-column WinOLS map-list CSV bytes."""
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    writer.writerow(WINOLS_HEADER)

    col_idx = {name: i for i, name in enumerate(WINOLS_HEADER)}
    skipped: list[dict[str, Any]] = []
    exported_tables = 0
    exported_constants = 0

    def _new_row() -> list[str]:
        return [""] * len(WINOLS_HEADER)

    def _fill_axis(row: list[str], prefix: str, ax: maps.Axis | None) -> str | None:
        if ax is None or ax.embedded is None:
            row[col_idx[f"{prefix}.Unit"]] = (ax.units if ax and ax.units else "-")
            row[col_idx[f"{prefix}.Factor"]] = "1"
            row[col_idx[f"{prefix}.Offset"]] = "0"
            row[col_idx[f"{prefix}.DataSrc"]] = "eDataSrcNone"
            row[col_idx[f"{prefix}.DataAddr"]] = "$0"
            return None
        emb = ax.embedded
        org = _data_org_from_embedded(emb, default_little_endian=xdf.little_endian)
        if org is None:
            return f"{prefix} uses unsupported element type ({emb.size_bits}-bit float={emb.is_float})"
        coeffs = _extract_linear_coeffs(ax.math)
        if coeffs is None:
            return f"{prefix} equation {ax.math!r} is not linear"
        factor, offset = coeffs
        row[col_idx[f"{prefix}.Name"]] = ax.ident or ""
        row[col_idx[f"{prefix}.Unit"]] = ax.units or "-"
        row[col_idx[f"{prefix}.Factor"]] = _fmt_num(factor)
        row[col_idx[f"{prefix}.Offset"]] = _fmt_num(offset)
        row[col_idx[f"{prefix}.Radix"]] = "10"
        row[col_idx[f"{prefix}.bBackwards"]] = "0"
        row[col_idx[f"{prefix}.bReciprocal"]] = "0"
        row[col_idx[f"{prefix}.bSigned"]] = "1" if emb.signed else "0"
        row[col_idx[f"{prefix}.Precision"]] = "2"
        row[col_idx[f"{prefix}.DataSrc"]] = "eRom"
        row[col_idx[f"{prefix}.DataHeader"]] = "0"
        row[col_idx[f"{prefix}.DataAddr"]] = f"${emb.address:X}"
        row[col_idx[f"{prefix}.DataOrg"]] = org
        row[col_idx[f"{prefix}.SkipBytes"]] = "0"
        return None

    for const in xdf.constants:
        emb = const.embedded
        if emb is None:
            skipped.append({"kind": "constant", "name": const.title, "reason": "missing EMBEDDEDDATA"})
            continue
        org = _data_org_from_embedded(emb, default_little_endian=xdf.little_endian)
        if org is None:
            skipped.append({"kind": "constant", "name": const.title, "reason": f"unsupported width {emb.size_bits}"})
            continue
        coeffs = _extract_linear_coeffs(const.math)
        if coeffs is None:
            skipped.append({"kind": "constant", "name": const.title, "reason": f"non-linear equation {const.math!r}"})
            continue
        factor, offset = coeffs
        row = _new_row()
        row[col_idx["Name"]] = const.title
        row[col_idx["IdName"]] = const.uniqueid or const.title
        row[col_idx["FolderName"]] = const.category or ""
        row[col_idx["Type"]] = "eEinzel"
        row[col_idx["ViewMode"]] = "eViewText"
        row[col_idx["RWin"]] = "eBars"
        row[col_idx["DataOrg"]] = org
        row[col_idx["bReciprocal"]] = "0"
        row[col_idx["bSigned"]] = "1" if emb.signed else "0"
        row[col_idx["bDelta"]] = "0"
        row[col_idx["bPercent"]] = "0"
        row[col_idx["bOriginal"]] = "0"
        row[col_idx["bOriginalValues"]] = "0"
        row[col_idx["Columns"]] = "1"
        row[col_idx["Rows"]] = "1"
        row[col_idx["Radix"]] = "10"
        row[col_idx["Comment"]] = const.description or ""
        row[col_idx["Precision"]] = str(const.decimalpl if const.decimalpl is not None else 2)
        row[col_idx["SkipBytes"]] = "0"
        row[col_idx["LineSkipBytes"]] = "0"
        row[col_idx["ValueRangeLock"]] = "0"
        row[col_idx["Marker"]] = "0"
        row[col_idx["Fieldvalues.Unit"]] = const.units or "-"
        row[col_idx["Fieldvalues.Factor"]] = _fmt_num(factor)
        row[col_idx["Fieldvalues.Offset"]] = _fmt_num(offset)
        row[col_idx["Fieldvalues.StartAddr"]] = f"${emb.address:X}"
        _fill_axis(row, "AxisX", None)
        _fill_axis(row, "AxisY", None)
        writer.writerow(row)
        exported_constants += 1

    for tbl in xdf.tables:
        emb = tbl.embedded
        if emb is None:
            skipped.append({"kind": "table", "name": tbl.title, "reason": "missing EMBEDDEDDATA"})
            continue
        org = _data_org_from_embedded(emb, default_little_endian=xdf.little_endian)
        if org is None:
            skipped.append({"kind": "table", "name": tbl.title, "reason": f"unsupported width {emb.size_bits}"})
            continue
        if not emb.is_contiguous():
            skipped.append({"kind": "table", "name": tbl.title, "reason": "non-contiguous element stride"})
            continue
        coeffs = _extract_linear_coeffs(tbl.math)
        if coeffs is None:
            skipped.append({"kind": "table", "name": tbl.title, "reason": f"non-linear equation {tbl.math!r}"})
            continue
        factor, offset = coeffs
        rows_n = max(1, emb.rows or (tbl.y.count if tbl.y else 1))
        cols_n = max(1, emb.cols or (tbl.x.count if tbl.x else 1))
        row = _new_row()
        row[col_idx["Name"]] = tbl.title
        row[col_idx["IdName"]] = tbl.uniqueid or tbl.title
        row[col_idx["FolderName"]] = tbl.category or ""
        if emb.column_major:
            row[col_idx["Type"]] = "eZweidimInverse"
        elif rows_n > 1 and cols_n > 1:
            row[col_idx["Type"]] = "eZweidim"
        else:
            row[col_idx["Type"]] = "eEindim"
        row[col_idx["ViewMode"]] = "eViewText"
        row[col_idx["RWin"]] = "eBars"
        row[col_idx["DataOrg"]] = org
        row[col_idx["bReciprocal"]] = "0"
        row[col_idx["bSigned"]] = "1" if emb.signed else "0"
        row[col_idx["bDelta"]] = "0"
        row[col_idx["bPercent"]] = "0"
        row[col_idx["bOriginal"]] = "0"
        row[col_idx["bOriginalValues"]] = "0"
        row[col_idx["Columns"]] = str(cols_n)
        row[col_idx["Rows"]] = str(rows_n)
        row[col_idx["Radix"]] = "10"
        row[col_idx["Comment"]] = tbl.description or ""
        row[col_idx["Precision"]] = str(tbl.decimalpl if tbl.decimalpl is not None else 2)
        row[col_idx["SkipBytes"]] = "0"
        row[col_idx["LineSkipBytes"]] = "0"
        row[col_idx["ValueRangeLock"]] = "0"
        row[col_idx["Marker"]] = "0"
        row[col_idx["Fieldvalues.Unit"]] = tbl.units or "-"
        row[col_idx["Fieldvalues.Factor"]] = _fmt_num(factor)
        row[col_idx["Fieldvalues.Offset"]] = _fmt_num(offset)
        row[col_idx["Fieldvalues.StartAddr"]] = f"${emb.address:X}"
        x_err = _fill_axis(row, "AxisX", tbl.x)
        if x_err:
            skipped.append({"kind": "table", "name": tbl.title, "reason": x_err})
            continue
        y_err = _fill_axis(row, "AxisY", tbl.y)
        if y_err:
            skipped.append({"kind": "table", "name": tbl.title, "reason": y_err})
            continue
        writer.writerow(row)
        exported_tables += 1

    for flag in xdf.flags:
        skipped.append({"kind": "flag", "name": flag.title, "reason": "bitmask XDFFLAG not represented in map-list CSV"})

    text = buf.getvalue()
    try:
        out_bytes = text.encode("latin-1")
        encoding = "latin-1"
    except UnicodeEncodeError:
        out_bytes = text.encode("utf-8")
        encoding = "utf-8"

    return out_bytes, {
        "xdf_title": xdf.title,
        "exported_tables": exported_tables,
        "exported_constants": exported_constants,
        "exported_items": exported_tables + exported_constants,
        "skipped_count": len(skipped),
        "skipped_items": skipped[:100],
        "encoding": encoding,
        "bytes": len(out_bytes),
    }


def inspect_winols_csv(path: str, *, search: str | None = None, folder: str | None = None) -> dict[str, Any]:
    """Read-only summary of a local WinOLS map-list CSV."""
    abs_path = _require_abs_path(path, "path")
    data = _read_regular_bytes(Path(abs_path), limit=MAX_CSV_BYTES, label="WinOLS CSV")
    parsed = parse_winols_csv(data)
    _, meta = convert_winols_csv_to_xdf(parsed, search=search, folder=folder, max_items=20000)
    top_folders = [
        {"folder": name, "count": count}
        for name, count in sorted(parsed.folders.items(), key=lambda kv: (-kv[1], kv[0]))[:40]
    ]
    sample = [
        {
            "row": e.row_number,
            "name": e.name,
            "id_name": e.id_name,
            "folder": e.folder,
            "type": e.kind,
            "data_org": e.data_org,
            "size": f"{e.columns}x{e.rows}",
            "address": f"0x{e.address:X}",
            "units": e.units,
        }
        for e in parsed.entries[:50]
    ]
    return {
        "writes_file": False,
        "source_path": abs_path,
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "source_bytes": len(data),
        "columns_in_header": len(parsed.header),
        "total_entries": len(parsed.entries),
        "parse_error_count": len(parsed.parse_errors),
        "convertible_tables": meta["converted_tables"],
        "convertible_constants": meta["converted_constants"],
        "skipped_count": meta["skipped_count"],
        "skipped_sample": meta["skipped_items"][:25],
        "folders": top_folders,
        "sample_entries": sample,
        "flash_ready": False,
        "hardware_tested": False,
    }


def export_winols_csv_to_xdf(
    path: str,
    *,
    base_offset: int | str = 0,
    search: str | None = None,
    folder: str | None = None,
    title: str | None = None,
    max_items: int = 2000,
    install_to_user_xdfs: bool = False,
    output_path: str | None = None,
    force: bool = False,
    tag: str = "winols-csv",
) -> dict[str, Any]:
    """Convert a local WinOLS map-list CSV into a draft TunerPro 1.60 XDF."""
    abs_path = _require_abs_path(path, "path")
    base = parse_address(base_offset, "base_offset") or 0
    data = _read_regular_bytes(Path(abs_path), limit=MAX_CSV_BYTES, label="WinOLS CSV")
    parsed = parse_winols_csv(data)
    xdf_xml, meta = convert_winols_csv_to_xdf(
        parsed,
        base_offset=base,
        search=search,
        folder=folder,
        title=title or f"{Path(abs_path).stem} (WinOLS CSV draft)",
        max_items=int(max_items),
    )
    if meta["converted_items"] == 0:
        raise WinolsCsvError(
            f"No convertible items found (skipped {meta['skipped_count']} row(s)); no XDF written."
        )
    xml_bytes = xdf_xml.encode("utf-8")
    # Self-verify generated XML parses with the repo's XDF reader.
    try:
        maps.XdfFile.from_string(xdf_xml)
    except Exception as exc:
        raise WinolsCsvError(f"Generated XDF failed self-check: {exc}") from exc

    safe = _safe_tag(tag or Path(abs_path).stem)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    if output_path is not None:
        dst = Path(_require_abs_path(output_path, "output_path"))
        dst.parent.mkdir(parents=True, exist_ok=True)
        _write_output(dst, xml_bytes, force=force)
    elif install_to_user_xdfs:
        xdf_dir = resources.data_root() / "xdfs"
        xdf_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        dst = xdf_dir / f"winols-{safe}-{stamp}-{secrets.token_hex(4)}.xdf"
        _write_exclusive(dst, xml_bytes)
    else:
        out_dir = resources.data_root() / "research" / RESEARCH_SUBDIR
        out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        dst = out_dir / f"winols-{safe}-{stamp}-{secrets.token_hex(4)}.xdf"
        _write_exclusive(dst, xml_bytes)

    return {
        "writes_file": True,
        "installed_to_user_xdfs": bool(install_to_user_xdfs and output_path is None),
        "source_path": abs_path,
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "xdf_path": str(dst),
        "xdf_sha256": hashlib.sha256(xml_bytes).hexdigest(),
        "xdf_bytes": len(xml_bytes),
        **meta,
        "flash_ready": False,
        "hardware_tested": False,
    }


def export_xdf_to_winols_csv(
    path: str,
    *,
    output_path: str | None = None,
    force: bool = False,
    tag: str = "xdf-export",
) -> dict[str, Any]:
    """Export a local TunerPro ``.xdf`` into a WinOLS map-list CSV."""
    abs_path = _require_abs_path(path, "path")
    data = _read_regular_bytes(Path(abs_path), limit=MAX_CSV_BYTES, label="XDF")
    try:
        from . import xdf_decrypt

        plain = xdf_decrypt.decrypt(data).data if xdf_decrypt.is_encrypted(data) else data
        try:
            xdf_text = plain.decode("utf-8-sig")
        except UnicodeDecodeError:
            xdf_text = plain.decode("latin-1")
        xdf = maps.XdfFile.from_string(xdf_text)
    except Exception as exc:
        raise WinolsCsvError(f"Cannot parse XDF {abs_path}: {exc}") from exc
    csv_bytes, meta = convert_xdf_to_winols_csv(xdf)
    if meta["exported_items"] == 0:
        raise WinolsCsvError(
            f"No exportable tables or constants in XDF (skipped {meta['skipped_count']}); no CSV written."
        )
    safe = _safe_tag(tag or Path(abs_path).stem)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    if output_path is not None:
        dst = Path(_require_abs_path(output_path, "output_path"))
        dst.parent.mkdir(parents=True, exist_ok=True)
        _write_output(dst, csv_bytes, force=force)
    else:
        out_dir = resources.data_root() / "research" / RESEARCH_SUBDIR
        out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        dst = out_dir / f"xdf-{safe}-{stamp}-{secrets.token_hex(4)}.csv"
        _write_exclusive(dst, csv_bytes)
    return {
        "writes_file": True,
        "source_path": abs_path,
        "source_sha256": hashlib.sha256(data).hexdigest(),
        "csv_path": str(dst),
        "csv_sha256": hashlib.sha256(csv_bytes).hexdigest(),
        **meta,
        "flash_ready": False,
        "hardware_tested": False,
    }
