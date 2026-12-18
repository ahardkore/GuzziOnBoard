"""Clean-room stdlib-only ASAM MCD-2 MC (ASAP2 ``.a2l``) inspector & XDF exporter.

Parses the standard ASAM MCD-2 MC block grammar (``/begin`` ... ``/end``,
``/* ... */`` and ``//`` comments, double-quoted strings with ``""`` / ``\\``
escapes) without external dependencies and emits TunerPro 1.60 ``.xdf``
definitions compatible with :mod:`guzzionboard.maps`.

Supported constructs:

* ``MOD_COMMON`` ``BYTE_ORDER`` (``MSB_FIRST`` / ``MSB_LAST``).
* ``MEMORY_SEGMENT`` (reported on inspect and used to size the XDF ``REGION``).
* ``COMPU_METHOD``: ``IDENTICAL``, ``LINEAR`` (``COEFFS_LINEAR a b``),
  linear ``RAT_FUNC`` (``COEFFS a b c d e f`` with ``a == 0`` and ``d == 0``,
  inverted as ``PHYS = (f*X - c) / (b - e*X)`` per ASAM MCD-2 MC), and
  ``TAB_VERB`` (exported as raw integer ``X`` with verbal note).
* ``RECORD_LAYOUT``: ``FNC_VALUES``, ``AXIS_PTS_X``/``AXIS_PTS_Y``,
  ``NO_AXIS_PTS_X``/``NO_AXIS_PTS_Y``, ``FIX_NO_AXIS_PTS_X``/``Y``.
  Handles direct column/row-major ``INDEX_INCR``/``COLUMN_DIR``/``ROW_DIR`` and
  inline ``STD_AXIS`` when ``FIX_NO_AXIS_PTS`` gives exact sizes.
* ``AXIS_PTS`` (shared ``COM_AXIS`` breakpoint vectors).
* ``CHARACTERISTIC``: ``VALUE`` (1D scalar), ``VAL_BLK`` (1D vector or 2D grid
  when ``MATRIX_DIM`` is present), ``CURVE`` (2D), and ``MAP`` (3D), with
  ``STD_AXIS``, ``COM_AXIS`` (via ``AXIS_PTS_REF``), and ``FIX_AXIS``
  (``FIX_AXIS_PAR``, ``FIX_AXIS_PAR_DIST``, ``FIX_AXIS_PAR_LIST``).
* ``GROUP`` / ``FUNCTION`` category names (via ``REF_CHARACTERISTIC`` /
  ``DEF_CHARACTERISTIC``).

Unsupported items (``CUBOID``, ``CUBE_4``, ``CUBE_5``, ``ASCII``, ``A_INT64``,
``A_UINT64``, ``CURVE_AXIS``, ``RES_AXIS``, ``FORM``, quadratic ``RAT_FUNC``,
dynamic-length inline ``NO_AXIS_PTS`` without a binary read, or ``OFFSET_X``/
``NO_RESCALE``/``INDEX_DECR`` layouts) are **not** approximated; they are
listed transparently in ``skipped_items``.
"""
from __future__ import annotations

import hashlib
import math
import os
import re
import secrets
import stat
import struct
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

from . import resources
from .ecu_tune import _identity
from .hex_image import parse_address
from .triumph_keihin_tune import _require_abs_path, _safe_tag, _write_exclusive, _write_output

MAX_A2L_BYTES = 32 * 1024 * 1024
MAX_IMAGE_BYTES = 16 * 1024 * 1024
RESEARCH_SUBDIR = "asam-a2l"

_A2L_TYPES: dict[str, tuple[int, bool, bool]] = {
    # datatype -> (bits, signed, is_float)
    "UBYTE": (8, False, False),
    "SBYTE": (8, True, False),
    "UWORD": (16, False, False),
    "SWORD": (16, True, False),
    "ULONG": (32, False, False),
    "SLONG": (32, True, False),
    "FLOAT32_IEEE": (32, True, True),
    "FLOAT64_IEEE": (64, True, True),
}
_TOKEN_RE = re.compile(
    r'"(?:""|\\[^\r\n]|[^"\\\r\n])*"?'
    r"|/begin\b|/end\b"
    r"|[^\s\"/]+|/[^\s\"/*]",
    re.IGNORECASE,
)
_LINE_COMMENT_RE = re.compile(r'"(?:""|\\[^\r\n]|[^"\\\r\n])*"?|//[^\r\n]*')


class AsamA2lError(ValueError):
    """Raised when an ASAM MCD-2 MC (.a2l) file or export request is invalid."""


def _read_bounded_a2l(path: Path) -> bytes:
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode):
        raise AsamA2lError("A2L input must be a regular file, not a symlink or device")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or _identity(before) != _identity(opened):
            raise AsamA2lError("A2L input changed while opening")
        if opened.st_size > MAX_A2L_BYTES:
            raise AsamA2lError(f"A2L exceeds {MAX_A2L_BYTES // (1024 * 1024)} MiB limit")
        data = stream.read(MAX_A2L_BYTES + 1)
        if len(data) > MAX_A2L_BYTES:
            raise AsamA2lError(f"A2L exceeds {MAX_A2L_BYTES // (1024 * 1024)} MiB limit")
        if (
            _identity(opened) != _identity(os.fstat(stream.fileno()))
            or _identity(opened) != _identity(path.lstat())
            or len(data) != opened.st_size
        ):
            raise AsamA2lError("A2L input changed while reading")
    return data


def _strip_comments(text: str) -> str:
    # Strip // outside quotes first, then /* ... */ outside quotes via combined regex.
    def repl(m: re.Match[str]) -> str:
        s = m.group(0)
        return s if s.startswith('"') else " "

    no_line = _LINE_COMMENT_RE.sub(repl, text)
    # Remove /* ... */ while preserving quoted strings.
    out: list[str] = []
    i = 0
    n = len(no_line)
    in_str = False
    while i < n:
        ch = no_line[i]
        if in_str:
            out.append(ch)
            if ch in ("\r", "\n"):
                in_str = False
                i += 1
                continue
            if ch == "\\" and i + 1 < n and no_line[i + 1] not in ("\r", "\n"):
                out.append(no_line[i + 1])
                i += 2
                continue
            if ch == '"':
                if i + 1 < n and no_line[i + 1] == '"':
                    out.append('"')
                    i += 2
                    continue
                in_str = False
            i += 1
        elif ch == '"':
            in_str = True
            out.append(ch)
            i += 1
        elif ch == "/" and i + 1 < n and no_line[i + 1] == "*":
            end = no_line.find("*/", i + 2)
            if end == -1:
                raise AsamA2lError("Unterminated /* comment in A2L file")
            out.append(" ")
            i = end + 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _unquote(tok: str) -> str:
    if len(tok) >= 1 and tok[0] == '"':
        inner = tok[1:-1] if (len(tok) >= 2 and tok[-1] == '"') else tok[1:]
        inner = inner.replace('""', '"')
        inner = inner.replace('\\"', '"').replace("\\n", " ").replace("\\t", " ").replace("\\\\", "\\")
        return inner.rstrip() if not (len(tok) >= 2 and tok[-1] == '"') else inner
    return tok


def _to_int(tok: str) -> int:
    try:
        return int(tok, 0)
    except ValueError as exc:
        raise AsamA2lError(f"Expected integer token, got {tok!r}") from exc


def _to_float(tok: str) -> float:
    try:
        return float(tok)
    except ValueError as exc:
        raise AsamA2lError(f"Expected float token, got {tok!r}") from exc


def _parse_fmt_decimals(fmt: str | None) -> int:
    if not fmt:
        return 2
    m = re.search(r"\.(\d+)", fmt)
    if m:
        return min(6, max(0, int(m.group(1))))
    return 0


def _fmt_num(val: float) -> str:
    if val == 0:
        return "0"
    if val == int(val) and abs(val) < 1e12:
        return str(int(val))
    if 1e-12 <= abs(val) < 1e12:
        rendered = f"{val:.12f}".rstrip("0").rstrip(".")
        if rendered in ("", "-0"):
            rendered = "0"
        return rendered
    return f"{val:.12g}"


def _encode_flags(datatype: str, byte_order: str, col_major: bool = False) -> tuple[int, str] | None:
    spec = _A2L_TYPES.get(datatype.upper())
    if spec is None:
        return None
    bits, signed, is_float = spec
    is_le = byte_order.upper() in ("MSB_LAST", "LITTLE_ENDIAN", "BYTE_ORDER_MSB_LAST")
    if is_float:
        if bits != 32:
            return None
        flags = 0x10000 | (0x02 if is_le else 0x00) | (0x04 if col_major else 0x00)
        return bits, f"0x{flags:X}"
    flags = (0x01 if signed else 0x00) | (0x02 if (bits > 8 and is_le) else 0x00) | (0x04 if col_major else 0x00)
    return bits, f"0x{flags:02X}"


@dataclass(frozen=True)
class CompuMethod:
    name: str
    desc: str
    conv_type: str
    fmt: str
    unit: str
    coeffs: tuple[float, ...] = ()
    linear: tuple[float, float] | None = None

    def to_equation(self) -> tuple[str | None, str | None]:
        ct = self.conv_type.upper()
        if ct == "IDENTICAL":
            return "X", None
        if ct == "TAB_VERB":
            return "X", None
        if ct == "LINEAR" and self.linear is not None:
            a, b = self.linear
            if b == 0:
                return f"X*{_fmt_num(a)}", None
            return f"X*{_fmt_num(a)}+({_fmt_num(b)})", None
        if ct == "RAT_FUNC" and len(self.coeffs) == 6:
            a, b, c, d, e, f = self.coeffs
            if a != 0 or d != 0:
                return None, "quadratic RAT_FUNC unsupported"
            if b == 0 and e == 0:
                return None, "degenerate RAT_FUNC (b=e=0)"
            if e == 0:
                if f == b and c == 0:
                    return "X", None
                if c == 0:
                    return f"X*{_fmt_num(f / b)}", None
                return f"(({_fmt_num(f)}*X)-({_fmt_num(c)}))/{_fmt_num(b)}", None
            return f"(({_fmt_num(f)}*X)-({_fmt_num(c)}))/(({_fmt_num(b)})-({_fmt_num(e)}*X))", None
        return None, f"unsupported COMPU_METHOD {ct!r}"


@dataclass
class RecordLayout:
    name: str
    fnc_values: tuple[int, str, str, str] | None = None  # (pos, dtype, index_mode, addr_type)
    axis_pts_x: tuple[int, str, str, str] | None = None
    axis_pts_y: tuple[int, str, str, str] | None = None
    no_axis_pts_x: tuple[int, str] | None = None
    no_axis_pts_y: tuple[int, str] | None = None
    fix_no_axis_pts_x: int | None = None
    fix_no_axis_pts_y: int | None = None
    reserved: list[tuple[int, str]] = field(default_factory=list)
    unsupported_keys: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class AxisPts:
    name: str
    desc: str
    address: int
    deposit: str
    conversion: str
    max_axis_points: int
    lower: float
    upper: float
    byte_order: str | None = None
    fmt: str | None = None


@dataclass
class AxisDescr:
    attribute: str  # STD_AXIS, COM_AXIS, FIX_AXIS, CURVE_AXIS, RES_AXIS
    input_quantity: str
    conversion: str
    max_axis_points: int
    lower: float
    upper: float
    axis_pts_ref: str | None = None
    fix_par: tuple[float, float, int] | None = None
    fix_par_dist: tuple[float, float, int] | None = None
    fix_par_list: list[float] | None = None
    byte_order: str | None = None
    fmt: str | None = None


@dataclass
class Characteristic:
    name: str
    desc: str
    kind: str  # VALUE, VAL_BLK, CURVE, MAP, ...
    address: int
    deposit: str
    conversion: str
    lower: float
    upper: float
    byte_order: str | None = None
    fmt: str | None = None
    number: int | None = None
    matrix_dim: tuple[int, ...] = ()
    bit_mask: int | None = None
    axes: list[AxisDescr] = field(default_factory=list)


@dataclass(frozen=True)
class ParsedA2l:
    sha256: str
    bytes: int
    project_name: str
    module_name: str
    default_byte_order: str
    memory_segments: tuple[dict[str, Any], ...]
    compu_methods: dict[str, CompuMethod]
    record_layouts: dict[str, RecordLayout]
    axis_pts: dict[str, AxisPts]
    characteristics: tuple[Characteristic, ...]
    measurement_count: int
    categories: dict[str, str]
    align_word: int = 1
    align_long: int = 1


def _skip_block(tokens: list[str], i: int) -> int:
    depth = 1
    n = len(tokens)
    while i < n and depth > 0:
        low = tokens[i].lower()
        if low == "/begin":
            depth += 1
            i += 2
        elif low == "/end":
            depth -= 1
            i += 2
        else:
            i += 1
    return i


def _parse_axis_descr(tokens: list[str], i: int) -> tuple[AxisDescr, int]:
    if i + 6 > len(tokens):
        raise AsamA2lError("Truncated AXIS_DESCR block")
    ax = AxisDescr(
        attribute=tokens[i].upper(),
        input_quantity=tokens[i + 1],
        conversion=tokens[i + 2],
        max_axis_points=_to_int(tokens[i + 3]),
        lower=_to_float(tokens[i + 4]),
        upper=_to_float(tokens[i + 5]),
    )
    i += 6
    n = len(tokens)
    while i < n:
        tok = tokens[i].upper()
        if tok == "/END":
            return ax, i + 2
        if tok == "/BEGIN":
            sub = tokens[i + 1].upper() if i + 1 < n else ""
            if sub == "FIX_AXIS_PAR_LIST":
                i += 2
                vals: list[float] = []
                while i < n and tokens[i].upper() != "/END":
                    vals.append(_to_float(tokens[i]))
                    i += 1
                ax.fix_par_list = vals
                i += 2
            else:
                i = _skip_block(tokens, i + 2)
        elif tok == "AXIS_PTS_REF" and i + 1 < n:
            ax.axis_pts_ref = tokens[i + 1]
            i += 2
        elif tok == "FIX_AXIS_PAR" and i + 3 < n:
            ax.fix_par = (_to_float(tokens[i + 1]), _to_float(tokens[i + 2]), _to_int(tokens[i + 3]))
            i += 4
        elif tok == "FIX_AXIS_PAR_DIST" and i + 3 < n:
            ax.fix_par_dist = (_to_float(tokens[i + 1]), _to_float(tokens[i + 2]), _to_int(tokens[i + 3]))
            i += 4
        elif tok == "BYTE_ORDER" and i + 1 < n:
            ax.byte_order = tokens[i + 1].upper()
            i += 2
        elif tok == "FORMAT" and i + 1 < n:
            ax.fmt = _unquote(tokens[i + 1])
            i += 2
        else:
            i += 1
    return ax, i


def _parse_compu_method(tokens: list[str], i: int) -> tuple[CompuMethod, int]:
    if i + 5 > len(tokens):
        raise AsamA2lError("Truncated COMPU_METHOD block")
    name = tokens[i]
    desc = _unquote(tokens[i + 1])
    ctype = tokens[i + 2].upper()
    fmt = _unquote(tokens[i + 3])
    unit = _unquote(tokens[i + 4])
    i += 5
    coeffs: tuple[float, ...] = ()
    linear: tuple[float, float] | None = None
    n = len(tokens)
    while i < n:
        tok = tokens[i].upper()
        if tok == "/END":
            return CompuMethod(name, desc, ctype, fmt, unit, coeffs, linear), i + 2
        if tok == "/BEGIN":
            i = _skip_block(tokens, i + 2)
        elif tok == "COEFFS" and i + 6 < n:
            coeffs = tuple(_to_float(tokens[i + k]) for k in range(1, 7))
            i += 7
        elif tok == "COEFFS_LINEAR" and i + 2 < n:
            linear = (_to_float(tokens[i + 1]), _to_float(tokens[i + 2]))
            i += 3
        else:
            i += 1
    return CompuMethod(name, desc, ctype, fmt, unit, coeffs, linear), i


def _parse_record_layout(tokens: list[str], i: int) -> tuple[RecordLayout, int]:
    if i >= len(tokens):
        raise AsamA2lError("Truncated RECORD_LAYOUT")
    rl = RecordLayout(name=tokens[i])
    i += 1
    n = len(tokens)
    while i < n:
        tok = tokens[i].upper()
        if tok == "/END":
            return rl, i + 2
        if tok == "/BEGIN":
            i = _skip_block(tokens, i + 2)
        elif tok in ("FNC_VALUES", "AXIS_PTS_X", "AXIS_PTS_Y") and i + 2 < n:
            pos = _to_int(tokens[i + 1])
            dtype = tokens[i + 2].upper()
            j = i + 3
            idx_mode = "COLUMN_DIR" if tok == "FNC_VALUES" else "INDEX_INCR"
            addr_type = "DIRECT"
            _INDEX_MODES = {
                "INDEX_INCR", "INDEX_DECR", "COLUMN_DIR", "ROW_DIR",
                "ALTERNATE_CURVES", "ALTERNATE_WITH_X", "ALTERNATE_WITH_Y",
            }
            _ADDR_TYPES = {"DIRECT", "PBYTE", "PWORD", "PLONG", "PLONGLONG"}
            if j < n and tokens[j].upper() in _INDEX_MODES:
                idx_mode = tokens[j].upper()
                j += 1
            if j < n and tokens[j].upper() in _ADDR_TYPES:
                addr_type = tokens[j].upper()
                j += 1
            entry = (pos, dtype, idx_mode, addr_type)
            if tok == "FNC_VALUES":
                rl.fnc_values = entry
            elif tok == "AXIS_PTS_X":
                rl.axis_pts_x = entry
            else:
                rl.axis_pts_y = entry
            i = j
        elif tok == "NO_AXIS_PTS_X" and i + 2 < n:
            rl.no_axis_pts_x = (_to_int(tokens[i + 1]), tokens[i + 2].upper())
            i += 3
        elif tok == "NO_AXIS_PTS_Y" and i + 2 < n:
            rl.no_axis_pts_y = (_to_int(tokens[i + 1]), tokens[i + 2].upper())
            i += 3
        elif tok == "FIX_NO_AXIS_PTS_X" and i + 1 < n:
            rl.fix_no_axis_pts_x = _to_int(tokens[i + 1])
            i += 2
        elif tok == "FIX_NO_AXIS_PTS_Y" and i + 1 < n:
            rl.fix_no_axis_pts_y = _to_int(tokens[i + 1])
            i += 2
        elif tok == "RESERVED" and i + 2 < n:
            rpos = _to_int(tokens[i + 1])
            rsize = tokens[i + 2].upper()
            rmap = {"BYTE": "UBYTE", "WORD": "UWORD", "LONG": "ULONG"}
            if rsize in rmap:
                rl.reserved.append((rpos, rmap[rsize]))
            else:
                rl.unsupported_keys.append(f"RESERVED:{rsize}")
            i += 3
        elif tok in ("OFFSET_X", "OFFSET_Y", "NO_RESCALE_X", "NO_RESCALE_Y", "DIST_OP_X", "DIST_OP_Y", "SHIFT_OP_X", "SHIFT_OP_Y", "AXIS_RESCALE_X", "AXIS_RESCALE_Y"):
            rl.unsupported_keys.append(tok)
            i += 1
        else:
            i += 1
    return rl, i


def _parse_axis_pts(tokens: list[str], i: int) -> tuple[AxisPts, int]:
    if i + 9 > len(tokens):
        raise AsamA2lError("Truncated AXIS_PTS block")
    name = tokens[i]
    desc = _unquote(tokens[i + 1])
    addr = _to_int(tokens[i + 2])
    # i+3 input_quantity
    deposit = tokens[i + 4]
    # i+5 max_diff
    conv = tokens[i + 6]
    max_pts = _to_int(tokens[i + 7])
    lo = _to_float(tokens[i + 8])
    hi = _to_float(tokens[i + 9]) if i + 9 < len(tokens) else lo
    i += 10
    bo: str | None = None
    fmt: str | None = None
    n = len(tokens)
    while i < n:
        tok = tokens[i].upper()
        if tok == "/END":
            return AxisPts(name, desc, addr, deposit, conv, max_pts, lo, hi, bo, fmt), i + 2
        if tok == "/BEGIN":
            i = _skip_block(tokens, i + 2)
        elif tok == "BYTE_ORDER" and i + 1 < n:
            bo = tokens[i + 1].upper()
            i += 2
        elif tok == "FORMAT" and i + 1 < n:
            fmt = _unquote(tokens[i + 1])
            i += 2
        else:
            i += 1
    return AxisPts(name, desc, addr, deposit, conv, max_pts, lo, hi, bo, fmt), i


def _parse_characteristic(tokens: list[str], i: int) -> tuple[Characteristic, int]:
    if i + 9 > len(tokens):
        raise AsamA2lError("Truncated CHARACTERISTIC block")
    ch = Characteristic(
        name=tokens[i],
        desc=_unquote(tokens[i + 1]),
        kind=tokens[i + 2].upper(),
        address=_to_int(tokens[i + 3]),
        deposit=tokens[i + 4],
        conversion=tokens[i + 6],
        lower=_to_float(tokens[i + 7]),
        upper=_to_float(tokens[i + 8]),
    )
    i += 9
    n = len(tokens)
    while i < n:
        tok = tokens[i].upper()
        if tok == "/END":
            return ch, i + 2
        if tok == "/BEGIN":
            sub = tokens[i + 1].upper() if i + 1 < n else ""
            if sub == "AXIS_DESCR":
                ax, i = _parse_axis_descr(tokens, i + 2)
                ch.axes.append(ax)
            else:
                i = _skip_block(tokens, i + 2)
        elif tok == "BYTE_ORDER" and i + 1 < n:
            ch.byte_order = tokens[i + 1].upper()
            i += 2
        elif tok == "FORMAT" and i + 1 < n:
            ch.fmt = _unquote(tokens[i + 1])
            i += 2
        elif tok == "NUMBER" and i + 1 < n:
            ch.number = _to_int(tokens[i + 1])
            i += 2
        elif tok == "BIT_MASK" and i + 1 < n:
            ch.bit_mask = _to_int(tokens[i + 1])
            i += 2
        elif tok == "MATRIX_DIM":
            i += 1
            dims: list[int] = []
            while i < n and re.fullmatch(r"(?:0[xX][0-9a-fA-F]+|\d+)", tokens[i]):
                dims.append(int(tokens[i], 0))
                i += 1
            ch.matrix_dim = tuple(dims)
        else:
            i += 1
    return ch, i


def parse_a2l(raw: bytes | bytearray | memoryview) -> ParsedA2l:
    data = bytes(raw)
    if not data:
        raise AsamA2lError("Empty A2L file")
    if len(data) > MAX_A2L_BYTES:
        raise AsamA2lError(f"A2L exceeds {MAX_A2L_BYTES // (1024 * 1024)} MiB limit")
    if b"\x00" in data[:1024]:
        raise AsamA2lError("Binary bytes detected — expected text ASAM MCD-2 MC (.a2l)")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    cleaned = _strip_comments(text)
    tokens = _TOKEN_RE.findall(cleaned)
    if not any(t.lower() == "/begin" for t in tokens):
        raise AsamA2lError("No /begin block found — not a valid ASAM MCD-2 MC (.a2l) file")

    project_name = ""
    module_name = ""
    default_bo = "MSB_LAST"
    align_word = 1
    align_long = 1
    mem_segs: list[dict[str, Any]] = []
    compu: dict[str, CompuMethod] = {}
    layouts: dict[str, RecordLayout] = {}
    axis_pts: dict[str, AxisPts] = {}
    chars: list[Characteristic] = []
    meas_count = 0
    categories: dict[str, str] = {}

    i = 0
    n = len(tokens)
    while i < n:
        if tokens[i].upper() == "/BEGIN" and i + 1 < n:
            kind = tokens[i + 1].upper()
            i += 2
            if kind == "PROJECT" and i < n:
                project_name = tokens[i]
                i += 2 if i + 1 < n else 1
            elif kind == "MODULE" and i < n:
                module_name = tokens[i]
                i += 2 if i + 1 < n else 1
            elif kind == "MOD_COMMON":
                i += 1
                saw_align_w = False
                saw_align_l = False
                while i < n and tokens[i].upper() != "/END":
                    mk = tokens[i].upper()
                    if mk == "BYTE_ORDER" and i + 1 < n:
                        default_bo = tokens[i + 1].upper()
                        i += 2
                    elif mk == "S_REC_LAYOUT" and i + 1 < n:
                        if _unquote(tokens[i + 1]).upper() == "DAMOS":
                            if not saw_align_w:
                                align_word = 2
                            if not saw_align_l:
                                align_long = 2
                        i += 2
                    elif mk == "ALIGNMENT_WORD" and i + 1 < n:
                        try:
                            align_word = max(1, min(16, _to_int(tokens[i + 1])))
                            saw_align_w = True
                        except AsamA2lError:
                            pass
                        i += 2
                    elif mk == "ALIGNMENT_LONG" and i + 1 < n:
                        try:
                            align_long = max(1, min(16, _to_int(tokens[i + 1])))
                            saw_align_l = True
                        except AsamA2lError:
                            pass
                        i += 2
                    else:
                        i += 1
                i += 2
            elif kind == "MOD_PAR":
                i += 1
                while i < n and tokens[i].upper() != "/END":
                    if tokens[i].upper() == "/BEGIN" and i + 1 < n:
                        sub = tokens[i + 1].upper()
                        if sub == "MEMORY_SEGMENT" and i + 7 < n:
                            seg_name = tokens[i + 2]
                            seg_type = tokens[i + 4].upper()
                            seg_mem = tokens[i + 5].upper()
                            seg_attr = tokens[i + 6].upper()
                            try:
                                seg_addr = _to_int(tokens[i + 7])
                                seg_size = _to_int(tokens[i + 8])
                                mem_segs.append({
                                    "name": seg_name,
                                    "type": seg_type,
                                    "memory": seg_mem,
                                    "attribute": seg_attr,
                                    "address": f"0x{seg_addr:X}",
                                    "size": f"0x{seg_size:X}",
                                    "size_bytes": seg_size,
                                })
                            except (AsamA2lError, IndexError):
                                pass
                        i = _skip_block(tokens, i + 2)
                    else:
                        i += 1
                i += 2
            elif kind == "COMPU_METHOD":
                cm, i = _parse_compu_method(tokens, i)
                compu[cm.name] = cm
            elif kind == "RECORD_LAYOUT":
                rl, i = _parse_record_layout(tokens, i)
                layouts[rl.name] = rl
            elif kind == "AXIS_PTS":
                ap, i = _parse_axis_pts(tokens, i)
                axis_pts[ap.name] = ap
            elif kind == "CHARACTERISTIC":
                ch, i = _parse_characteristic(tokens, i)
                chars.append(ch)
            elif kind == "MEASUREMENT":
                meas_count += 1
                i = _skip_block(tokens, i)
            elif kind in ("GROUP", "FUNCTION") and i < n:
                gname = tokens[i]
                i += 2 if i + 1 < n else 1
                while i < n and tokens[i].upper() != "/END":
                    if tokens[i].upper() == "/BEGIN" and i + 1 < n:
                        sub = tokens[i + 1].upper()
                        i += 2
                        if sub in ("REF_CHARACTERISTIC", "DEF_CHARACTERISTIC"):
                            while i < n and tokens[i].upper() != "/END":
                                categories.setdefault(tokens[i], gname)
                                i += 1
                            i += 2
                        else:
                            i = _skip_block(tokens, i)
                    else:
                        i += 1
                i += 2
            elif kind in ("IF_DATA", "COMPU_TAB", "COMPU_VTAB", "COMPU_VTAB_RANGE", "ANNOTATION", "A2ML"):
                i = _skip_block(tokens, i)
            else:
                i += 1
        elif tokens[i].upper() == "/END":
            i += 2
        else:
            i += 1

    return ParsedA2l(
        sha256=hashlib.sha256(data).hexdigest(),
        bytes=len(data),
        project_name=project_name,
        module_name=module_name,
        default_byte_order=default_bo,
        memory_segments=tuple(mem_segs),
        compu_methods=compu,
        record_layouts=layouts,
        axis_pts=axis_pts,
        characteristics=tuple(chars),
        measurement_count=meas_count,
        categories=categories,
        align_word=align_word,
        align_long=align_long,
    )


def _lookup_compu(parsed: ParsedA2l, name: str) -> tuple[str, str, int] | tuple[None, str, int]:
    if not name or name.upper() == "NO_COMPU_METHOD":
        return "X", "raw", 2
    cm = parsed.compu_methods.get(name)
    if cm is None:
        return None, f"missing COMPU_METHOD {name!r}", 0
    eq, err = cm.to_equation()
    if eq is None:
        return None, err or "unsupported COMPU_METHOD", 0
    return eq, cm.unit or "raw", _parse_fmt_decimals(cm.fmt)


def _static_axis_xml(axis_id: str, values: list[str], units: str, dec: int) -> str:
    labels = [
        f'      <LABEL index="{idx}" value="{_xml_escape(v, {chr(34): "&quot;"})}" />'
        for idx, v in enumerate(values)
    ]
    return "\n".join((
        f'    <XDFAXIS id="{axis_id}" uniqueid="0x0">',
        f"      <indexcount>{len(values)}</indexcount>",
        *labels,
        f"      <units>{_xml_escape(units)}</units>",
        f"      <decimalpl>{dec}</decimalpl>",
        "      <outputtype>1</outputtype>",
        '      <MATH equation="X"><VAR id="X" /></MATH>',
        "    </XDFAXIS>",
    ))


def _embedded_axis_xml(
    axis_id: str, addr: int, count: int, bits: int, flags: str, eq: str, units: str, dec: int
) -> str:
    return "\n".join((
        f'    <XDFAXIS id="{axis_id}" uniqueid="0x0">',
        f'      <EMBEDDEDDATA mmedtypeflags="{flags}" mmedaddress="0x{addr:X}" '
        f'mmedelementsizebits="{bits}" mmedcolcount="{count}" '
        'mmedmajorstridebits="0" mmedminorstridebits="0" />',
        f"      <indexcount>{count}</indexcount>",
        f"      <units>{_xml_escape(units)}</units>",
        f"      <decimalpl>{dec}</decimalpl>",
        "      <outputtype>1</outputtype>",
        f'      <MATH equation="{_xml_escape(eq, {chr(34): "&quot;"})}"><VAR id="X" /></MATH>',
        "    </XDFAXIS>",
    ))


def _resolve_fix_axis_labels(ax: AxisDescr) -> list[str] | None:
    if ax.fix_par_list is not None:
        return [_fmt_num(v) for v in ax.fix_par_list]
    if ax.fix_par_dist is not None:
        offset, dist, count = ax.fix_par_dist
        return [_fmt_num(offset + k * dist) for k in range(max(0, count))]
    if ax.fix_par is not None:
        offset, shift, count = ax.fix_par
        step = float(2 ** shift) if -32 <= shift <= 32 else 1.0
        return [_fmt_num(offset + k * step) for k in range(max(0, count))]
    return None


def _read_bounded_image(path: Path) -> bytes:
    try:
        before = path.lstat()
    except OSError as exc:
        raise AsamA2lError(f"Cannot read image {path}: {exc}") from exc
    if stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(before.st_mode):
        raise AsamA2lError(f"image_path must be a regular, non-symlink file: {path}")
    if before.st_size > MAX_IMAGE_BYTES:
        raise AsamA2lError(f"image exceeds {MAX_IMAGE_BYTES // (1024 * 1024)} MiB limit")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise AsamA2lError(f"Cannot open image {path}: {exc}") from exc
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or _identity(before) != _identity(opened):
            raise AsamA2lError("image changed while opening")
        data = stream.read(MAX_IMAGE_BYTES + 1)
        if len(data) > MAX_IMAGE_BYTES:
            raise AsamA2lError(f"image exceeds {MAX_IMAGE_BYTES // (1024 * 1024)} MiB limit")
        if (
            _identity(opened) != _identity(os.fstat(stream.fileno()))
            or _identity(opened) != _identity(path.lstat())
            or len(data) != opened.st_size
        ):
            raise AsamA2lError("image changed while reading")
    return data


def _align_up(offset: int, dtype: str, align_word: int, align_long: int) -> int:
    spec = _A2L_TYPES.get(dtype.upper())
    if spec is None:
        return offset
    sz = max(1, spec[0] // 8)
    al = align_long if (sz >= 4 and align_long > 1) else (align_word if (sz >= 2 and align_word > 1) else 1)
    if al > 1 and offset % al != 0:
        return offset + (al - offset % al)
    return offset


def _read_count_from_image(
    image: bytes, offset: int, dtype: str, byte_order: str, max_pts: int
) -> tuple[int | None, str | None]:
    spec = _A2L_TYPES.get(dtype.upper())
    if spec is None or spec[2]:
        return None, f"unsupported NO_AXIS_PTS datatype {dtype!r}"
    bits, signed, _ = spec
    sz = bits // 8
    if offset < 0 or offset + sz > len(image):
        return None, f"NO_AXIS_PTS offset 0x{offset:X}+{sz} out of image bounds ({len(image)} B)"
    is_le = byte_order.upper() in ("MSB_LAST", "LITTLE_ENDIAN", "BYTE_ORDER_MSB_LAST")
    prefix = "<" if is_le else ">"
    code = {8: "b", 16: "h", 32: "i"}[bits]
    if not signed:
        code = code.upper()
    val = int(struct.unpack_from(prefix + code, image, offset)[0])
    cap = min(4096, max_pts) if max_pts > 0 else 4096
    if val < 1 or val > cap:
        return None, f"NO_AXIS_PTS value {val} at 0x{offset:X} outside 1..{cap}"
    return val, None


def _build_axis(
    parsed: ParsedA2l,
    axis_id: str,
    ax: AxisDescr,
    default_bo: str,
    base_offset: int,
    std_slot: tuple[int, str, int] | None,
    *,
    image: bytes | None = None,
) -> tuple[str | None, int, str | None, bool]:
    eq, units, dec = _lookup_compu(parsed, ax.conversion)
    if ax.fmt:
        dec = _parse_fmt_decimals(ax.fmt)
    if ax.attribute == "FIX_AXIS":
        vals = _resolve_fix_axis_labels(ax)
        if not vals:
            return None, 0, f"{axis_id.upper()} FIX_AXIS missing FIX_AXIS_PAR*", False
        return _static_axis_xml(axis_id, vals, units if eq else "raw", dec), len(vals), None, False
    if ax.attribute == "COM_AXIS":
        if not ax.axis_pts_ref or ax.axis_pts_ref not in parsed.axis_pts:
            return None, 0, f"{axis_id.upper()} COM_AXIS references missing AXIS_PTS {ax.axis_pts_ref!r}", False
        ap = parsed.axis_pts[ax.axis_pts_ref]
        ap_rl = parsed.record_layouts.get(ap.deposit)
        if ap_rl is None or ap_rl.axis_pts_x is None:
            return None, 0, f"{axis_id.upper()} COM_AXIS missing AXIS_PTS_X layout {ap.deposit!r}", False
        if ap_rl.axis_pts_x[2] == "INDEX_DECR":
            return None, 0, f"{axis_id.upper()} COM_AXIS INDEX_DECR unsupported", False
        if eq is None:
            eq, units, dec = _lookup_compu(parsed, ap.conversion)
        if eq is None:
            return None, 0, f"{axis_id.upper()} axis: {units}", False
        ap_bo = ap.byte_order or ax.byte_order or default_bo
        enc = _encode_flags(ap_rl.axis_pts_x[1], ap_bo)
        if enc is None:
            return None, 0, f"{axis_id.upper()} axis unsupported datatype {ap_rl.axis_pts_x[1]!r}", False
        addr = ap.address - base_offset
        if addr < 0:
            return None, 0, f"{axis_id.upper()} axis address 0x{ap.address:X} below base_offset", False
        runtime_used = False
        if ap_rl.no_axis_pts_x is not None or ap_rl.reserved:
            if ap_rl.no_axis_pts_x is not None and image is None:
                return None, 0, f"{axis_id.upper()} COM_AXIS uses runtime NO_AXIS_PTS_X (supply image_path to resolve)", False
            members: list[tuple[int, str, str]] = [
                (ap_rl.axis_pts_x[0], "ax", ap_rl.axis_pts_x[1]),
                *((rp, "res", rdt) for rp, rdt in ap_rl.reserved),
            ]
            if ap_rl.no_axis_pts_x is not None:
                members.append((ap_rl.no_axis_pts_x[0], "nx", ap_rl.no_axis_pts_x[1]))
            members.sort(key=lambda t: t[0])
            off = 0
            cnt_opt: int | None = None if ap_rl.no_axis_pts_x is not None else (ap_rl.fix_no_axis_pts_x or ap.max_axis_points)
            ax_rel = 0
            for _, role, dt in members:
                off = _align_up(off, dt, parsed.align_word, parsed.align_long)
                dt_spec = _A2L_TYPES.get(dt.upper())
                if dt_spec is None:
                    return None, 0, f"{axis_id.upper()} COM_AXIS unsupported datatype {dt!r}", False
                if role == "res":
                    off += dt_spec[0] // 8
                elif role == "nx":
                    assert image is not None
                    cnt_opt, r_err = _read_count_from_image(image, addr + off, dt, ap_bo, ap.max_axis_points)
                    if r_err or cnt_opt is None:
                        return None, 0, f"{axis_id.upper()} COM_AXIS: {r_err}", False
                    off += dt_spec[0] // 8
                else:
                    if cnt_opt is None:
                        return None, 0, f"{axis_id.upper()} COM_AXIS places AXIS_PTS_X before NO_AXIS_PTS_X", False
                    ax_rel = off
                    off += (dt_spec[0] // 8) * cnt_opt
            assert cnt_opt is not None
            addr = addr + ax_rel
            cnt = cnt_opt
            runtime_used = ap_rl.no_axis_pts_x is not None
        else:
            cnt = ap_rl.fix_no_axis_pts_x or ap.max_axis_points
        return _embedded_axis_xml(axis_id, addr, cnt, enc[0], enc[1], eq, units, dec), cnt, None, runtime_used
    if ax.attribute == "STD_AXIS":
        if std_slot is None:
            return None, 0, f"{axis_id.upper()} STD_AXIS could not be statically placed (dynamic NO_AXIS_PTS)", False
        if eq is None:
            return None, 0, f"{axis_id.upper()} axis: {units}", False
        s_addr, s_dtype, s_cnt = std_slot
        if s_addr < 0:
            return None, 0, f"{axis_id.upper()} STD_AXIS address below base_offset", False
        enc = _encode_flags(s_dtype, ax.byte_order or default_bo)
        if enc is None:
            return None, 0, f"{axis_id.upper()} STD_AXIS unsupported datatype {s_dtype!r}", False
        return _embedded_axis_xml(axis_id, s_addr, s_cnt, enc[0], enc[1], eq, units, dec), s_cnt, None, False
    return None, 0, f"{axis_id.upper()} axis attribute {ax.attribute!r} unsupported", False


def _compute_std_offsets(
    rl: RecordLayout,
    base_addr: int,
    count_x: int,
    count_y: int,
    *,
    image: bytes | None = None,
    byte_order: str = "MSB_LAST",
    align_word: int = 1,
    align_long: int = 1,
    max_x: int = 0,
    max_y: int = 0,
) -> tuple[int, tuple[int, str, int] | None, tuple[int, str, int] | None, bool, str | None]:
    """Place inline ``NO_AXIS_PTS``/``AXIS_PTS``/``FNC_VALUES`` by position."""
    has_dyn = rl.no_axis_pts_x is not None or rl.no_axis_pts_y is not None
    if has_dyn and image is None:
        return 0, None, None, False, "uses dynamic inline NO_AXIS_PTS (supply image_path to resolve)"
    if rl.fnc_values is None:
        return 0, None, None, False, "missing FNC_VALUES"
    items: list[tuple[int, str, str]] = []
    if rl.no_axis_pts_x is not None:
        items.append((rl.no_axis_pts_x[0], "nx", rl.no_axis_pts_x[1]))
    if rl.no_axis_pts_y is not None:
        items.append((rl.no_axis_pts_y[0], "ny", rl.no_axis_pts_y[1]))
    if rl.axis_pts_x is not None:
        if rl.axis_pts_x[2] == "INDEX_DECR":
            return 0, None, None, False, "AXIS_PTS_X INDEX_DECR unsupported"
        if rl.axis_pts_x[3].upper() != "DIRECT":
            return 0, None, None, False, f"AXIS_PTS_X addr_type {rl.axis_pts_x[3]!r} unsupported"
        items.append((rl.axis_pts_x[0], "x", rl.axis_pts_x[1]))
    if rl.axis_pts_y is not None:
        if rl.axis_pts_y[2] == "INDEX_DECR":
            return 0, None, None, False, "AXIS_PTS_Y INDEX_DECR unsupported"
        if rl.axis_pts_y[3].upper() != "DIRECT":
            return 0, None, None, False, f"AXIS_PTS_Y addr_type {rl.axis_pts_y[3]!r} unsupported"
        items.append((rl.axis_pts_y[0], "y", rl.axis_pts_y[1]))
    for rp, rdt in rl.reserved:
        items.append((rp, "res", rdt))
    items.append((rl.fnc_values[0], "z", rl.fnc_values[1]))
    items.sort(key=lambda t: t[0])

    cx: int | None = None if rl.no_axis_pts_x is not None else count_x
    cy: int | None = None if rl.no_axis_pts_y is not None else count_y
    rel_off = 0
    z_addr = base_addr
    x_slot: tuple[int, str, int] | None = None
    y_slot: tuple[int, str, int] | None = None
    for _, role, dtype in items:
        spec = _A2L_TYPES.get(dtype.upper())
        if spec is None:
            return 0, None, None, False, f"unsupported inline datatype {dtype!r}"
        rel_off = _align_up(rel_off, dtype, align_word, align_long)
        sz = spec[0] // 8
        if role == "res":
            rel_off += sz
        elif role == "nx":
            assert image is not None
            val, err = _read_count_from_image(image, base_addr + rel_off, dtype, byte_order, max_x or count_x)
            if err or val is None:
                return 0, None, None, False, err
            cx = val
            rel_off += sz
        elif role == "ny":
            assert image is not None
            val, err = _read_count_from_image(image, base_addr + rel_off, dtype, byte_order, max_y or count_y)
            if err or val is None:
                return 0, None, None, False, err
            cy = val
            rel_off += sz
        elif role == "x":
            if cx is None:
                return 0, None, None, False, "AXIS_PTS_X appears before NO_AXIS_PTS_X"
            x_slot = (base_addr + rel_off, dtype, cx)
            rel_off += sz * cx
        elif role == "y":
            if cy is None:
                return 0, None, None, False, "AXIS_PTS_Y appears before NO_AXIS_PTS_Y"
            y_slot = (base_addr + rel_off, dtype, cy)
            rel_off += sz * cy
        else:
            if cx is None or cy is None:
                return 0, None, None, False, "FNC_VALUES appears before NO_AXIS_PTS"
            z_addr = base_addr + rel_off
            rel_off += sz * max(1, cx) * max(1, cy)
    return z_addr, x_slot, y_slot, has_dyn, None


def convert_a2l_to_xdf(
    parsed: ParsedA2l,
    *,
    base_offset: int = 0,
    search: str | None = None,
    group: str | None = None,
    title: str | None = None,
    limit: int = 2000,
    image: bytes | None = None,
) -> tuple[str, dict[str, Any]]:
    q = (search or "").strip().lower()
    gf = (group or "").strip().lower()
    cats: list[str] = []
    cat_idx: dict[str, int] = {}
    body: list[str] = []
    skipped: list[dict[str, str]] = []
    converted = 0
    converted_flags = 0
    matched = 0
    runtime_resolved = 0
    uid = 0x3000

    for ch in parsed.characteristics:
        gname = parsed.categories.get(ch.name, "General")
        if gf and gname.lower() != gf:
            continue
        if q and q not in f"{ch.name} {ch.desc} {gname}".lower():
            continue
        matched += 1
        if converted >= limit:
            continue
        if ch.kind not in ("VALUE", "VAL_BLK", "CURVE", "MAP"):
            skipped.append({"name": ch.name, "kind": ch.kind, "reason": f"unsupported CHARACTERISTIC type {ch.kind}"})
            continue
        rl = parsed.record_layouts.get(ch.deposit)
        if rl is None or rl.fnc_values is None:
            skipped.append({"name": ch.name, "kind": ch.kind, "reason": f"missing RECORD_LAYOUT {ch.deposit!r}"})
            continue
        if rl.unsupported_keys:
            skipped.append({"name": ch.name, "kind": ch.kind, "reason": f"unsupported RECORD_LAYOUT keys {sorted(set(rl.unsupported_keys))}"})
            continue
        eq, units, dec = _lookup_compu(parsed, ch.conversion)
        if ch.fmt:
            dec = _parse_fmt_decimals(ch.fmt)
        if eq is None:
            skipped.append({"name": ch.name, "kind": ch.kind, "reason": units})
            continue
        bo = ch.byte_order or parsed.default_byte_order
        idx_mode = rl.fnc_values[2].upper()
        if idx_mode not in ("INDEX_INCR", "COLUMN_DIR", "ROW_DIR"):
            skipped.append({"name": ch.name, "kind": ch.kind, "reason": f"FNC_VALUES index mode {idx_mode!r} unsupported"})
            continue
        fnc_addr_type = rl.fnc_values[3].upper()
        if fnc_addr_type != "DIRECT":
            skipped.append({"name": ch.name, "kind": ch.kind, "reason": f"FNC_VALUES addr_type {fnc_addr_type!r} unsupported"})
            continue
        col_major = idx_mode == "COLUMN_DIR"
        enc = _encode_flags(rl.fnc_values[1], bo, col_major=col_major if ch.kind == "MAP" else False)
        if enc is None:
            skipped.append({"name": ch.name, "kind": ch.kind, "reason": f"unsupported datatype {rl.fnc_values[1]!r}"})
            continue
        bits, flags = enc
        rel_addr = ch.address - base_offset
        if rel_addr < 0:
            skipped.append({"name": ch.name, "kind": ch.kind, "reason": f"address 0x{ch.address:X} below base_offset 0x{base_offset:X}"})
            continue

        emit_flag_mask: int | None = None
        if ch.bit_mask is not None:
            is_float_flag = (int(flags, 16) & 0x10000) != 0
            full_mask = (1 << bits) - 1
            if ch.kind != "VALUE":
                skipped.append({"name": ch.name, "kind": ch.kind, "reason": f"BIT_MASK unsupported on {ch.kind}"})
                continue
            if is_float_flag:
                skipped.append({"name": ch.name, "kind": ch.kind, "reason": "BIT_MASK unsupported on floating-point datatype"})
                continue
            if ch.bit_mask <= 0 or ch.bit_mask > full_mask:
                skipped.append({"name": ch.name, "kind": ch.kind, "reason": f"invalid {bits}-bit BIT_MASK 0x{ch.bit_mask:X}"})
                continue
            if ch.bit_mask == full_mask:
                emit_flag_mask = None  # full-width mask is equivalent to scalar VALUE
            elif ch.bit_mask.bit_count() == 1:
                if eq != "X":
                    skipped.append({"name": ch.name, "kind": ch.kind, "reason": f"single-bit BIT_MASK with non-identity conversion {eq!r} unsupported"})
                    continue
                emit_flag_mask = ch.bit_mask
            else:
                skipped.append({"name": ch.name, "kind": ch.kind, "reason": f"multi-bit BIT_MASK 0x{ch.bit_mask:X} unsupported"})
                continue

        if gname not in cat_idx:
            cat_idx[gname] = len(cats)
            cats.append(gname)
        cat_ref = cat_idx[gname] + 1
        uid += 1

        if ch.kind == "VALUE" and emit_flag_mask is not None:
            uflags = f"0x{(int(flags, 16) & ~0x01):02X}"
            body.extend((
                f'  <XDFFLAG uniqueid="0x{uid:X}">',
                f"    <title>{_xml_escape(ch.name)}</title>",
                *(f"    <description>{_xml_escape(ch.desc)}</description>" for _ in (0,) if ch.desc),
                f'    <CATEGORYMEM index="0" category="0x{cat_ref:X}" />',
                f'    <EMBEDDEDDATA mmedtypeflags="{uflags}" mmedaddress="0x{rel_addr:X}" '
                f'mmedelementsizebits="{bits}" />',
                f"    <mask>0x{emit_flag_mask:X}</mask>",
                "  </XDFFLAG>",
            ))
            converted += 1
            converted_flags += 1
            continue

        if ch.kind == "VALUE":
            body.extend((
                f'  <XDFCONSTANT uniqueid="0x{uid:X}">',
                f"    <title>{_xml_escape(ch.name)}</title>",
                *(f"    <description>{_xml_escape(ch.desc)}</description>" for _ in (0,) if ch.desc),
                f'    <CATEGORYMEM index="0" category="0x{cat_ref:X}" />',
                f'    <EMBEDDEDDATA mmedtypeflags="{flags}" mmedaddress="0x{rel_addr:X}" '
                f'mmedelementsizebits="{bits}" mmedmajorstridebits="0" mmedminorstridebits="0" />',
                f"    <units>{_xml_escape(units)}</units>",
                f"    <decimalpl>{dec}</decimalpl>",
                "    <outputtype>1</outputtype>",
                f'    <MATH equation="{_xml_escape(eq, {chr(34): "&quot;"})}"><VAR id="X" /></MATH>',
                "  </XDFCONSTANT>",
            ))
            converted += 1
            continue

        if ch.kind == "VAL_BLK":
            dims = ch.matrix_dim or ((ch.number,) if ch.number else ())
            if not dims or len(dims) > 2 or any(d < 1 for d in dims):
                skipped.append({"name": ch.name, "kind": ch.kind, "reason": f"invalid VAL_BLK dimensions {dims}"})
                continue
            rows, cols = (1, dims[0]) if len(dims) == 1 else (dims[1], dims[0])
            x_xml = _static_axis_xml("x", [str(k) for k in range(cols)], "index", 0)
            y_xml = _static_axis_xml("y", [str(k) for k in range(rows)], "index", 0)
            z_addr = rel_addr
        elif ch.kind == "CURVE":
            if not ch.axes:
                skipped.append({"name": ch.name, "kind": ch.kind, "reason": "CURVE missing AXIS_DESCR"})
                continue
            ax_x = ch.axes[0]
            cx = rl.fix_no_axis_pts_x or ax_x.max_axis_points
            if ax_x.attribute == "STD_AXIS":
                z_addr, x_slot, _, dyn_used, p_err = _compute_std_offsets(
                    rl, rel_addr, cx, 1,
                    image=image, byte_order=bo,
                    align_word=parsed.align_word, align_long=parsed.align_long,
                    max_x=ax_x.max_axis_points, max_y=1,
                )
                if p_err is not None:
                    skipped.append({"name": ch.name, "kind": ch.kind, "reason": f"CURVE {p_err}"})
                    continue
            else:
                z_addr, x_slot, dyn_used = rel_addr, None, False
            x_xml_opt, cols, x_err, ax_dyn = _build_axis(parsed, "x", ax_x, bo, base_offset, x_slot, image=image)
            if x_err or x_xml_opt is None:
                skipped.append({"name": ch.name, "kind": ch.kind, "reason": x_err or "axis error"})
                continue
            if dyn_used or ax_dyn:
                runtime_resolved += 1
            x_xml = x_xml_opt
            y_xml = _static_axis_xml("y", ["0"], "index", 0)
            rows = 1
        else:  # MAP
            if len(ch.axes) < 2:
                skipped.append({"name": ch.name, "kind": ch.kind, "reason": "MAP requires 2 AXIS_DESCR blocks"})
                continue
            ax_x, ax_y = ch.axes[0], ch.axes[1]
            cx = rl.fix_no_axis_pts_x or ax_x.max_axis_points
            cy = rl.fix_no_axis_pts_y or ax_y.max_axis_points
            needs_std = ax_x.attribute == "STD_AXIS" or ax_y.attribute == "STD_AXIS"
            if needs_std:
                z_addr, x_slot, y_slot, dyn_used, p_err = _compute_std_offsets(
                    rl, rel_addr, cx, cy,
                    image=image, byte_order=bo,
                    align_word=parsed.align_word, align_long=parsed.align_long,
                    max_x=ax_x.max_axis_points, max_y=ax_y.max_axis_points,
                )
                if p_err is not None:
                    skipped.append({"name": ch.name, "kind": ch.kind, "reason": f"MAP {p_err}"})
                    continue
            else:
                z_addr, x_slot, y_slot, dyn_used = rel_addr, None, None, False
            x_xml_opt, cols, x_err, x_dyn = _build_axis(parsed, "x", ax_x, bo, base_offset, x_slot, image=image)
            if x_err or x_xml_opt is None:
                skipped.append({"name": ch.name, "kind": ch.kind, "reason": x_err or "X axis error"})
                continue
            y_xml_opt, rows, y_err, y_dyn = _build_axis(parsed, "y", ax_y, bo, base_offset, y_slot, image=image)
            if y_err or y_xml_opt is None:
                skipped.append({"name": ch.name, "kind": ch.kind, "reason": y_err or "Y axis error"})
                continue
            if dyn_used or x_dyn or y_dyn:
                runtime_resolved += 1
            x_xml, y_xml = x_xml_opt, y_xml_opt

        body.extend((
            f'  <XDFTABLE uniqueid="0x{uid:X}" flags="0x0">',
            f"    <title>{_xml_escape(ch.name)}</title>",
            *(f"    <description>{_xml_escape(ch.desc)}</description>" for _ in (0,) if ch.desc),
            f'    <CATEGORYMEM index="0" category="0x{cat_ref:X}" />',
            x_xml,
            y_xml,
            '    <XDFAXIS id="z">',
            f'      <EMBEDDEDDATA mmedtypeflags="{flags}" mmedaddress="0x{z_addr:X}" '
            f'mmedelementsizebits="{bits}" mmedrowcount="{rows}" mmedcolcount="{cols}" '
            'mmedmajorstridebits="0" mmedminorstridebits="0" />',
            f"      <units>{_xml_escape(units)}</units>",
            f"      <decimalpl>{dec}</decimalpl>",
            "      <outputtype>1</outputtype>",
            f'      <MATH equation="{_xml_escape(eq, {chr(34): "&quot;"})}"><VAR id="X" /></MATH>',
            "    </XDFAXIS>",
            "  </XDFTABLE>",
        ))
        converted += 1

    hdr_title = title or " ".join(p for p in (parsed.project_name, parsed.module_name) if p) or "ASAM A2L export"
    is_le = parsed.default_byte_order.upper() in ("MSB_LAST", "LITTLE_ENDIAN")
    region_size = max((int(s["size_bytes"]) for s in parsed.memory_segments), default=0x200000)
    desc = (
        f"Converted offline from ASAM MCD-2 MC (.a2l) {hdr_title} "
        f"(SHA-256 {parsed.sha256[:16]}, default_byte_order={parsed.default_byte_order}, "
        f"base_offset=0x{base_offset:X}). Review addresses, scaling, axis orientation, "
        "and ECU checksum rules before modifying any binary."
    )
    header = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<XDFFORMAT version="1.60">',
        "  <XDFHEADER>",
        "    <flags>0x1</flags>",
        "    <fileversion>1.0</fileversion>",
        f"    <deftitle>{_xml_escape(hdr_title)}</deftitle>",
        f"    <description>{_xml_escape(desc)}</description>",
        "    <author>GuzziOnBoard (ASAM MCD-2 MC A2L conversion)</author>",
        '    <BASEOFFSET offset="0" subtract="0" />',
        f'    <DEFAULTS datasizeinbits="8" sigdigits="2" outputtype="1" '
        f'signed="0" lsbfirst="{1 if is_le else 0}" float="0" />',
        f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{region_size:X}" '
        f'regioncolor="0x0" regionflags="0x0" name="Flash" desc="{_xml_escape(hdr_title)}" />',
        *(
            f'    <CATEGORY index="0x{idx:X}" name="{_xml_escape(cn, {chr(34): "&quot;"})}" />'
            for idx, cn in enumerate(cats)
        ),
        "  </XDFHEADER>",
    ]
    xml_out = "\n".join((*header, *body, "</XDFFORMAT>")) + "\n"
    meta = {
        "project": parsed.project_name or None,
        "module": parsed.module_name or None,
        "base_offset": f"0x{base_offset:X}",
        "total_characteristics": len(parsed.characteristics),
        "matched_characteristics": matched,
        "converted_items": converted,
        "converted_flags": converted_flags,
        "runtime_resolved_items": runtime_resolved,
        "skipped_count": len(skipped),
        "skipped_items": skipped[:200],
        "categories": len(cats),
    }
    return xml_out, meta


def inspect_a2l_file(
    path: str,
    *,
    search: str | None = None,
    group: str | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    if search is not None and not isinstance(search, str):
        raise AsamA2lError("search must be a string or null")
    if group is not None and not isinstance(group, str):
        raise AsamA2lError("group must be a string or null")
    if isinstance(limit, bool) or not isinstance(limit, int) or not (1 <= limit <= 2000):
        raise AsamA2lError("limit must be an integer between 1 and 2000")
    parsed = parse_a2l(_read_bounded_a2l(Path(abs_path)))
    q = (search or "").strip().lower()
    gf = (group or "").strip().lower()
    rows = []
    for ch in parsed.characteristics:
        gname = parsed.categories.get(ch.name, "General")
        if gf and gname.lower() != gf:
            continue
        if q and q not in f"{ch.name} {ch.desc} {gname}".lower():
            continue
        cm = parsed.compu_methods.get(ch.conversion)
        rows.append({
            "name": ch.name,
            "kind": ch.kind,
            "group": gname,
            "address": f"0x{ch.address:X}",
            "deposit": ch.deposit,
            "conversion": ch.conversion,
            "units": cm.unit if cm else None,
            "axes": [ax.attribute for ax in ch.axes],
            "description": ch.desc[:120],
        })
    return {
        "writes_file": False,
        "read_only": True,
        "path": abs_path,
        "sha256": parsed.sha256,
        "bytes": parsed.bytes,
        "project": parsed.project_name or None,
        "module": parsed.module_name or None,
        "default_byte_order": parsed.default_byte_order,
        "memory_segments": list(parsed.memory_segments[:64]),
        "counts": {
            "characteristics": len(parsed.characteristics),
            "measurements": parsed.measurement_count,
            "axis_pts": len(parsed.axis_pts),
            "compu_methods": len(parsed.compu_methods),
            "record_layouts": len(parsed.record_layouts),
            "groups": len(set(parsed.categories.values())),
        },
        "groups": sorted(set(parsed.categories.values()))[:200],
        "matched_count": len(rows),
        "tables": rows[:limit],
        "truncated": len(rows) > limit,
    }


def export_a2l_xdf(
    path: str,
    *,
    output_path: str | None = None,
    base_offset: int | str | None = 0,
    search: str | None = None,
    group: str | None = None,
    title: str | None = None,
    limit: int = 2000,
    image_path: str | None = None,
    install_to_user_xdfs: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    if title is not None and not isinstance(title, str):
        raise AsamA2lError("title must be a string or null")
    if isinstance(limit, bool) or not isinstance(limit, int) or not (1 <= limit <= 10000):
        raise AsamA2lError("limit must be an integer between 1 and 10000")
    if not isinstance(install_to_user_xdfs, bool):
        raise AsamA2lError("install_to_user_xdfs must be a boolean")
    bo = parse_address(base_offset, "base_offset") or 0
    parsed = parse_a2l(_read_bounded_a2l(Path(abs_path)))
    img_bytes: bytes | None = None
    img_meta: dict[str, Any] = {}
    if image_path:
        abs_img = _require_abs_path(image_path, "image_path")
        img_bytes = _read_bounded_image(Path(abs_img))
        img_meta = {
            "image_path": abs_img,
            "image_sha256": hashlib.sha256(img_bytes).hexdigest(),
            "image_bytes": len(img_bytes),
        }
    xml_text, meta = convert_a2l_to_xdf(
        parsed, base_offset=bo, search=search, group=group, title=title, limit=limit, image=img_bytes
    )
    xml_bytes = xml_text.encode("utf-8")
    tag = _safe_tag(parsed.module_name or parsed.project_name or Path(abs_path).stem)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    if output_path is not None:
        dst = Path(_require_abs_path(output_path, "output_path"))
        dst.parent.mkdir(parents=True, exist_ok=True)
        _write_output(dst, xml_bytes, force=force)
    elif install_to_user_xdfs:
        xdf_dir = resources.data_root() / "xdfs"
        xdf_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        dst = xdf_dir / f"a2l-{tag}-{stamp}-{secrets.token_hex(4)}.xdf"
        _write_exclusive(dst, xml_bytes)
    else:
        out_dir = resources.data_root() / "research" / RESEARCH_SUBDIR
        out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        dst = out_dir / f"a2l-{tag}-{stamp}-{secrets.token_hex(4)}.xdf"
        _write_exclusive(dst, xml_bytes)
    return {
        "writes_file": True,
        "installed_to_user_xdfs": bool(install_to_user_xdfs and output_path is None),
        "source_path": abs_path,
        "source_sha256": parsed.sha256,
        "xdf_path": str(dst),
        "xdf_sha256": hashlib.sha256(xml_bytes).hexdigest(),
        "xdf_bytes": len(xml_bytes),
        "flash_ready": False,
        "hardware_tested": False,
        **img_meta,
        **meta,
    }


def _a2l_ident(raw: str, used: dict[str, int], *, fallback: str = "ITEM") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", (raw or "").strip()).strip("_")
    if not cleaned:
        cleaned = fallback
    if cleaned[0].isdigit():
        cleaned = f"_{cleaned}"
    cleaned = cleaned[:96]
    key = cleaned.upper()
    cnt = used.get(key, 0)
    used[key] = cnt + 1
    return cleaned if cnt == 0 else f"{cleaned}_{cnt + 1}"


def _a2l_quote(text: str) -> str:
    s = " ".join(str(text or "").replace("\r", " ").replace("\n", " ").split())
    s = s.replace("\\", "\\\\").replace('"', '""')
    return f'"{s[:255]}"'


def _a2l_dtype(emb: Any) -> str | None:
    if emb.is_float:
        return "FLOAT32_IEEE" if emb.size_bits == 32 else None
    return {
        (8, False): "UBYTE",
        (8, True): "SBYTE",
        (16, False): "UWORD",
        (16, True): "SWORD",
        (32, False): "ULONG",
        (32, True): "SLONG",
    }.get((emb.size_bits, bool(emb.signed)))


def _a2l_limits(dtype: str, factor: float, offset: float) -> tuple[str, str]:
    bounds = {
        "UBYTE": (0.0, 255.0),
        "SBYTE": (-128.0, 127.0),
        "UWORD": (0.0, 65535.0),
        "SWORD": (-32768.0, 32767.0),
        "ULONG": (0.0, 4294967295.0),
        "SLONG": (-2147483648.0, 2147483647.0),
        "FLOAT32_IEEE": (-1e9, 1e9),
    }.get(dtype, (0.0, 65535.0))
    v0 = bounds[0] * factor + offset
    v1 = bounds[1] * factor + offset
    lo, hi = (v0, v1) if v0 <= v1 else (v1, v0)
    return _fmt_num(lo), _fmt_num(hi)


def convert_xdf_to_a2l(
    xdf: Any,
    *,
    project: str | None = None,
    module: str | None = None,
    base_offset: int = 0,
) -> tuple[str, dict[str, Any]]:
    """Export a parsed :class:`maps.XdfFile` to clean-room ASAM MCD-2 MC 1.51 ``.a2l``."""
    from .winols_csv import _extract_linear_coeffs

    used_names: dict[str, int] = {}
    proj_id = _a2l_ident(project or xdf.title or "GUZZIONBOARD", {}, fallback="GUZZIONBOARD")
    mod_id = _a2l_ident(module or "CALIBRATION", {}, fallback="CALIBRATION")
    default_bo = "MSB_LAST" if getattr(xdf, "little_endian", False) else "MSB_FIRST"
    region_size = int(getattr(xdf, "region_size", 0) or 0x100000)

    compu_defs: dict[tuple[str, str, int, str], str] = {}
    compu_lines: list[str] = []
    used_cm: dict[str, int] = {}

    def _get_compu(factor: float, offset: float, dec: int | None, units: str) -> str:
        d = 2 if dec is None else max(0, min(6, int(dec)))
        u = (units or "").strip()
        if factor == 1.0 and offset == 0.0 and not u:
            return "NO_COMPU_METHOD"
        fk = _fmt_num(factor)
        ok = _fmt_num(offset)
        key = (fk, ok, d, u)
        if key in compu_defs:
            return compu_defs[key]
        cname = _a2l_ident(f"CM_{u or 'VAL'}", used_cm, fallback="CM")
        compu_defs[key] = cname
        fmt_str = f"%8.{d}"
        if factor == 1.0 and offset == 0.0:
            compu_lines.extend((
                f"    /begin COMPU_METHOD {cname} {_a2l_quote(u or 'identity')}",
                f'      IDENTICAL "{fmt_str}" {_a2l_quote(u)}',
                "    /end COMPU_METHOD",
            ))
        else:
            compu_lines.extend((
                f"    /begin COMPU_METHOD {cname} {_a2l_quote(f'{fk}*X+{ok}')}",
                f'      LINEAR "{fmt_str}" {_a2l_quote(u)}',
                f"      COEFFS_LINEAR {fk} {ok}",
                "    /end COMPU_METHOD",
            ))
        return cname

    rl_defs: dict[tuple[str, str, str], str] = {}
    rl_lines: list[str] = []

    def _get_rl(kind: str, dtype: str, mode: str) -> str:
        key = (kind, dtype, mode)
        if key in rl_defs:
            return rl_defs[key]
        rname = f"RL_{kind}_{dtype}_{mode}"
        rl_defs[key] = rname
        if kind == "AXIS":
            rl_lines.extend((
                f"    /begin RECORD_LAYOUT {rname}",
                f"      AXIS_PTS_X 1 {dtype} INDEX_INCR DIRECT",
                "    /end RECORD_LAYOUT",
            ))
        else:
            rl_lines.extend((
                f"    /begin RECORD_LAYOUT {rname}",
                f"      FNC_VALUES 1 {dtype} {mode} DIRECT",
                "    /end RECORD_LAYOUT",
            ))
        return rname

    axis_lines: list[str] = []
    used_ap: dict[str, int] = {}
    ap_cache: dict[tuple[int, str, str, int, str], str] = {}

    def _axis_descr(ax: Any, count: int, label_hint: str) -> tuple[list[str] | None, str | None]:
        if ax is not None and ax.embedded is not None:
            ae = ax.embedded
            dt = _a2l_dtype(ae)
            if dt is None:
                return None, f"{label_hint} axis unsupported width {ae.size_bits}"
            coeffs = _extract_linear_coeffs(ax.math)
            if coeffs is None:
                return None, f"{label_hint} axis equation {ax.math!r} is not linear"
            bo = "MSB_LAST" if (xdf.little_endian if ae.little_endian is None else ae.little_endian) else "MSB_FIRST"
            cm = _get_compu(coeffs[0], coeffs[1], 2, ax.units or "")
            rl = _get_rl("AXIS", dt, "INDEX_INCR")
            addr = base_offset + ae.address
            ck = (addr, dt, bo, count, cm)
            ap_name = ap_cache.get(ck)
            if ap_name is None:
                ap_name = _a2l_ident(f"AP_{label_hint}_{addr:X}", used_ap, fallback="AP")
                ap_cache[ck] = ap_name
                lo_s, hi_s = _a2l_limits(dt, coeffs[0], coeffs[1])
                axis_lines.extend((
                    f"    /begin AXIS_PTS {ap_name} {_a2l_quote(ax.units or label_hint)}",
                    f"      0x{addr:X} NO_INPUT_QUANTITY {rl} 0 {cm} {count} {lo_s} {hi_s}",
                    f"      BYTE_ORDER {bo}",
                    "    /end AXIS_PTS",
                ))
            lo_s, hi_s = _a2l_limits(dt, coeffs[0], coeffs[1])
            return [
                f"      /begin AXIS_DESCR COM_AXIS NO_INPUT_QUANTITY {cm} {count} {lo_s} {hi_s}",
                f"        AXIS_PTS_REF {ap_name}",
                "      /end AXIS_DESCR",
            ], None
        # Static / label axis -> FIX_AXIS_PAR_LIST (requires numeric values)
        nums: list[float] = []
        raw_labels = list(ax.labels) if (ax is not None and ax.labels) else []
        for k in range(count):
            if k < len(raw_labels) and str(raw_labels[k]).strip() != "":
                try:
                    fv = float(str(raw_labels[k]).strip())
                except ValueError:
                    return None, f"{label_hint} static axis label {raw_labels[k]!r} is not numeric"
                if not math.isfinite(fv):
                    return None, f"{label_hint} static axis label is not finite"
                nums.append(fv)
            else:
                nums.append(float(k))
        lo_s, hi_s = _fmt_num(min(nums)), _fmt_num(max(nums))
        vals_str = " ".join(_fmt_num(v) for v in nums)
        cm = _get_compu(1.0, 0.0, 2, (ax.units or "") if ax is not None else "")
        return [
            f"      /begin AXIS_DESCR FIX_AXIS NO_INPUT_QUANTITY {cm} {count} {lo_s} {hi_s}",
            f"        /begin FIX_AXIS_PAR_LIST {vals_str} /end FIX_AXIS_PAR_LIST",
            "      /end AXIS_DESCR",
        ], None

    char_lines: list[str] = []
    groups: dict[str, list[str]] = {}
    skipped: list[dict[str, str]] = []
    exported_constants = 0
    exported_tables = 0
    exported_flags = 0

    for const in xdf.constants:
        e = const.embedded
        if e is None:
            skipped.append({"kind": "constant", "name": const.title, "reason": "missing EMBEDDEDDATA"})
            continue
        dt = _a2l_dtype(e)
        if dt is None:
            skipped.append({"kind": "constant", "name": const.title, "reason": f"unsupported width {e.size_bits}"})
            continue
        coeffs = _extract_linear_coeffs(const.math)
        if coeffs is None:
            skipped.append({"kind": "constant", "name": const.title, "reason": f"non-linear equation {const.math!r}"})
            continue
        cname = _a2l_ident(const.title, used_names, fallback="CONST")
        cm = _get_compu(coeffs[0], coeffs[1], const.decimalpl, const.units or "")
        rl = _get_rl("VAL", dt, "ROW_DIR")
        bo = "MSB_LAST" if (xdf.little_endian if e.little_endian is None else e.little_endian) else "MSB_FIRST"
        lo_s, hi_s = _a2l_limits(dt, coeffs[0], coeffs[1])
        char_lines.extend((
            f"    /begin CHARACTERISTIC {cname} {_a2l_quote(const.title)}",
            f"      VALUE 0x{base_offset + e.address:X} {rl} 0 {cm} {lo_s} {hi_s}",
            f"      BYTE_ORDER {bo}",
            "    /end CHARACTERISTIC",
        ))
        groups.setdefault((const.category or "General").strip() or "General", []).append(cname)
        exported_constants += 1

    for tbl in xdf.tables:
        e = tbl.embedded
        if e is None:
            skipped.append({"kind": "table", "name": tbl.title, "reason": "missing EMBEDDEDDATA"})
            continue
        dt = _a2l_dtype(e)
        if dt is None:
            skipped.append({"kind": "table", "name": tbl.title, "reason": f"unsupported width {e.size_bits}"})
            continue
        if not e.is_contiguous():
            skipped.append({"kind": "table", "name": tbl.title, "reason": "non-contiguous element stride"})
            continue
        coeffs = _extract_linear_coeffs(tbl.math)
        if coeffs is None:
            skipped.append({"kind": "table", "name": tbl.title, "reason": f"non-linear equation {tbl.math!r}"})
            continue
        rows_n = max(1, e.rows or (tbl.y.count if tbl.y else 1))
        cols_n = max(1, e.cols or (tbl.x.count if tbl.x else 1))
        idx_mode = "COLUMN_DIR" if e.column_major else "ROW_DIR"
        ax_blocks: list[str] = []
        if rows_n == 1 and cols_n == 1:
            ckind = "VALUE"
        elif rows_n > 1 and cols_n > 1:
            ckind = "MAP"
            xb, xe = _axis_descr(tbl.x, cols_n, f"{tbl.title}_X")
            if xe or xb is None:
                skipped.append({"kind": "table", "name": tbl.title, "reason": xe or "X axis error"})
                continue
            yb, ye = _axis_descr(tbl.y, rows_n, f"{tbl.title}_Y")
            if ye or yb is None:
                skipped.append({"kind": "table", "name": tbl.title, "reason": ye or "Y axis error"})
                continue
            ax_blocks = xb + yb
        else:
            ckind = "CURVE"
            src_ax, cnt, hint = (tbl.y, rows_n, f"{tbl.title}_Y") if rows_n > 1 else (tbl.x, cols_n, f"{tbl.title}_X")
            ab, ae = _axis_descr(src_ax, cnt, hint)
            if ae or ab is None:
                skipped.append({"kind": "table", "name": tbl.title, "reason": ae or "axis error"})
                continue
            ax_blocks = ab

        cname = _a2l_ident(tbl.title, used_names, fallback="MAP")
        cm = _get_compu(coeffs[0], coeffs[1], tbl.decimalpl, tbl.units or "")
        rl = _get_rl(ckind, dt, idx_mode)
        bo = "MSB_LAST" if (xdf.little_endian if e.little_endian is None else e.little_endian) else "MSB_FIRST"
        lo_s, hi_s = _a2l_limits(dt, coeffs[0], coeffs[1])
        char_lines.extend((
            f"    /begin CHARACTERISTIC {cname} {_a2l_quote(tbl.title)}",
            f"      {ckind} 0x{base_offset + e.address:X} {rl} 0 {cm} {lo_s} {hi_s}",
            f"      BYTE_ORDER {bo}",
            *ax_blocks,
            "    /end CHARACTERISTIC",
        ))
        groups.setdefault((tbl.category or "General").strip() or "General", []).append(cname)
        exported_tables += 1

    for flag in xdf.flags:
        fe = flag.embedded
        if fe is None:
            skipped.append({"kind": "flag", "name": flag.title, "reason": "missing EMBEDDEDDATA"})
            continue
        if fe.is_float or fe.size_bits not in (8, 16, 32):
            skipped.append({"kind": "flag", "name": flag.title, "reason": f"unsupported flag width {fe.size_bits}"})
            continue
        f_full = (1 << fe.size_bits) - 1
        if flag.mask <= 0 or flag.mask > f_full or flag.mask.bit_count() != 1:
            skipped.append({"kind": "flag", "name": flag.title, "reason": f"multi-bit XDFFLAG mask 0x{flag.mask:X} not exported"})
            continue
        fdt = {8: "UBYTE", 16: "UWORD", 32: "ULONG"}[fe.size_bits]
        fname = _a2l_ident(flag.title, used_names, fallback="FLAG")
        frl = _get_rl("VAL", fdt, "ROW_DIR")
        fbo = "MSB_LAST" if (xdf.little_endian if fe.little_endian is None else fe.little_endian) else "MSB_FIRST"
        char_lines.extend((
            f"    /begin CHARACTERISTIC {fname} {_a2l_quote(flag.title)}",
            f"      VALUE 0x{base_offset + fe.address:X} {frl} 0 NO_COMPU_METHOD 0 1",
            f"      BYTE_ORDER {fbo}",
            f"      BIT_MASK 0x{flag.mask:X}",
            "    /end CHARACTERISTIC",
        ))
        groups.setdefault((flag.category or "General").strip() or "General", []).append(fname)
        exported_flags += 1

    group_lines: list[str] = []
    used_grp: dict[str, int] = {}
    for gtitle, members in groups.items():
        gid = _a2l_ident(gtitle, used_grp, fallback="GROUP")
        group_lines.extend((
            f"    /begin GROUP {gid} {_a2l_quote(gtitle)}",
            "      /begin REF_CHARACTERISTIC",
            *(f"        {m}" for m in members),
            "      /end REF_CHARACTERISTIC",
            "    /end GROUP",
        ))

    out_lines = [
        "ASAP2_VERSION 1 51",
        f"/begin PROJECT {proj_id} {_a2l_quote(xdf.title or proj_id)}",
        f"  /begin MODULE {mod_id} {_a2l_quote('Exported offline from TunerPro XDF by GuzziOnBoard')}",
        '    /begin MOD_COMMON ""',
        f"      BYTE_ORDER {default_bo}",
        "      ALIGNMENT_BYTE 1",
        "      ALIGNMENT_WORD 1",
        "      ALIGNMENT_LONG 1",
        "    /end MOD_COMMON",
        '    /begin MOD_PAR ""',
        f'      /begin MEMORY_SEGMENT FLASH "Flash" DATA FLASH INTERN 0x{base_offset:X} 0x{region_size:X} -1 -1 -1 -1 -1',
        "      /end MEMORY_SEGMENT",
        "    /end MOD_PAR",
        *rl_lines,
        *compu_lines,
        *axis_lines,
        *char_lines,
        *group_lines,
        "  /end MODULE",
        "/end PROJECT",
        "",
    ]
    return "\n".join(out_lines), {
        "project": proj_id,
        "module": mod_id,
        "base_offset": f"0x{base_offset:X}",
        "xdf_title": xdf.title,
        "exported_constants": exported_constants,
        "exported_tables": exported_tables,
        "exported_flags": exported_flags,
        "exported_items": exported_constants + exported_tables + exported_flags,
        "axis_pts_count": len(ap_cache),
        "compu_method_count": len(compu_defs),
        "groups": len(groups),
        "skipped_count": len(skipped),
        "skipped_items": skipped[:200],
    }


def export_xdf_to_a2l(
    path: str,
    *,
    project: str | None = None,
    module: str | None = None,
    base_offset: int | str = 0,
    output_path: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Export a local TunerPro ``.xdf`` (plain or encrypted) to ASAM MCD-2 MC 1.51 ``.a2l``."""
    from . import maps, xdf_decrypt

    abs_path = _require_abs_path(path)
    bo = parse_address(base_offset, "base_offset") or 0
    if bo < 0:
        raise AsamA2lError("base_offset must be >= 0")
    raw = _read_bounded_image(Path(abs_path))
    try:
        plain = xdf_decrypt.decrypt(raw).data if xdf_decrypt.is_encrypted(raw) else raw
        try:
            xdf_text = plain.decode("utf-8-sig")
        except UnicodeDecodeError:
            xdf_text = plain.decode("latin-1")
        xdf = maps.XdfFile.from_string(xdf_text)
    except Exception as exc:
        raise AsamA2lError(f"Cannot parse XDF {abs_path}: {exc}") from exc

    a2l_text, meta = convert_xdf_to_a2l(xdf, project=project, module=module, base_offset=bo)
    if meta["exported_items"] == 0:
        raise AsamA2lError(
            f"No exportable tables or constants in XDF (skipped {meta['skipped_count']}); no A2L written."
        )
    a2l_bytes = a2l_text.encode("utf-8")
    # Self-verify round-trip through parse_a2l and convert_a2l_to_xdf.
    try:
        reparsed = parse_a2l(a2l_bytes)
        _, rmeta = convert_a2l_to_xdf(reparsed, base_offset=bo, limit=max(2000, meta["exported_items"]))
    except Exception as exc:
        raise AsamA2lError(f"Generated A2L failed self-check: {exc}") from exc
    if rmeta["converted_items"] != meta["exported_items"]:
        raise AsamA2lError(
            f"Generated A2L self-check mismatch ({rmeta['converted_items']} of {meta['exported_items']} re-converted)"
        )

    tag = _safe_tag(Path(abs_path).stem or meta["project"])
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    if output_path is not None:
        dst = Path(_require_abs_path(output_path, "output_path"))
        dst.parent.mkdir(parents=True, exist_ok=True)
        _write_output(dst, a2l_bytes, force=force)
    else:
        out_dir = resources.data_root() / "research" / RESEARCH_SUBDIR
        out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        dst = out_dir / f"xdf-{tag}-{stamp}-{secrets.token_hex(4)}.a2l"
        _write_exclusive(dst, a2l_bytes)
    return {
        "writes_file": True,
        "source_path": abs_path,
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "a2l_path": str(dst),
        "a2l_sha256": hashlib.sha256(a2l_bytes).hexdigest(),
        "a2l_bytes": len(a2l_bytes),
        "flash_ready": False,
        "hardware_tested": False,
        **meta,
    }
