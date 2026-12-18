"""Clean-room Intel HEX and Motorola S-Record <-> flat binary converter & inspector.

Supports the formal ASCII firmware-interchange formats emitted by bench flashers
(Renesas FDT/RFP, Piasini, KTAG, Flash Magic, Freescale/Motorola, and EPROM
programmers):

* **Intel HEX** (``00`` data, ``01`` EOF, ``02`` extended segment address,
  ``03`` start segment address, ``04`` extended linear address, ``05`` start
  linear address; strict 8-bit two's-complement checksum on every record).
* **Motorola S-Record** (``S0`` header, ``S1``/``S2``/``S3`` 16/24/32-bit data,
  ``S5``/``S6`` record count, ``S7``/``S8``/``S9`` 32/24/16-bit start address;
  strict 8-bit one's-complement checksum on every record).

Distinct from TuneECU's obfuscated binary ``.hex`` containers (handled by
``triumph-hex``, ``ktm-hex``, ``sagem-hex``, and ``walbro-hex``); binary files
are refused clearly so the two are never confused.

Overlapping address records are refused rather than silently overwritten.
Never writes to an existing file unless ``force=True``, and never opens an ECU.
"""
from __future__ import annotations

import hashlib
import os
import secrets
import stat
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import resources
from .ecu_tune import _identity, _read_stable
from .triumph_keihin_tune import _require_abs_path, _safe_tag, _write_exclusive, _write_output

MAX_TEXT_BYTES = 32 * 1024 * 1024  # 32 MiB ASCII HEX/SREC (~12 MiB payload)
MAX_BIN_BYTES = 16 * 1024 * 1024   # 16 MiB flat binary window
RESEARCH_SUBDIR = "hex-image"


class HexImageError(ValueError):
    """Raised when an Intel HEX, Motorola S-Record, or binary conversion fails."""


@dataclass(frozen=True)
class Segment:
    start: int
    data: bytes

    @property
    def end(self) -> int:
        return self.start + len(self.data)


@dataclass(frozen=True)
class ParsedHexImage:
    fmt: str  # "intel-hex" or "motorola-srec"
    source_sha256: str
    source_bytes: int
    record_count: int
    data_record_count: int
    segments: tuple[Segment, ...]
    start_address: int | None
    header_text: str | None
    eof_seen: bool
    warnings: tuple[str, ...]

    @property
    def total_payload_bytes(self) -> int:
        return sum(len(s.data) for s in self.segments)

    @property
    def min_address(self) -> int | None:
        return self.segments[0].start if self.segments else None

    @property
    def max_address(self) -> int | None:
        return self.segments[-1].end if self.segments else None


def _read_bounded_text(path: Path) -> bytes:
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode):
        raise HexImageError("Input must be a regular file, not a symlink or device")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or _identity(before) != _identity(opened):
            raise HexImageError("Input changed while opening")
        if opened.st_size > MAX_TEXT_BYTES:
            raise HexImageError(f"Input exceeds {MAX_TEXT_BYTES // (1024 * 1024)} MiB limit")
        data = stream.read(MAX_TEXT_BYTES + 1)
        if len(data) > MAX_TEXT_BYTES:
            raise HexImageError(f"Input exceeds {MAX_TEXT_BYTES // (1024 * 1024)} MiB limit")
        if (
            _identity(opened) != _identity(os.fstat(stream.fileno()))
            or _identity(opened) != _identity(path.lstat())
            or len(data) != opened.st_size
        ):
            raise HexImageError("Input changed while reading")
    return data


def _merge_chunks(chunks: list[tuple[int, bytes]]) -> tuple[Segment, ...]:
    if not chunks:
        return ()
    chunks.sort(key=lambda item: item[0])
    merged: list[Segment] = []
    cur_start, first = chunks[0]
    buf = bytearray(first)
    for addr, payload in chunks[1:]:
        cur_end = cur_start + len(buf)
        if addr < cur_end:
            raise HexImageError(
                f"Overlapping data record at 0x{addr:X} (previous segment ends at 0x{cur_end:X})"
            )
        if addr == cur_end:
            buf.extend(payload)
        else:
            merged.append(Segment(cur_start, bytes(buf)))
            cur_start = addr
            buf = bytearray(payload)
    merged.append(Segment(cur_start, bytes(buf)))
    return tuple(merged)


def parse_address(value: int | str | None, name: str = "base_address") -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        raise HexImageError(f"{name} must be an integer or hex string")
    if isinstance(value, int):
        if value < 0 or value > 0xFFFFFFFF:
            raise HexImageError(f"{name} out of 32-bit range")
        return value
    if isinstance(value, str):
        s = value.strip()
        if not s:
            return None
        try:
            parsed = int(s, 0)
        except ValueError as exc:
            raise HexImageError(f"Invalid {name}: {value!r}") from exc
        if parsed < 0 or parsed > 0xFFFFFFFF:
            raise HexImageError(f"{name} out of 32-bit range")
        return parsed
    raise HexImageError(f"{name} must be an integer or hex string")


def parse_intel_hex(raw: bytes | bytearray | memoryview) -> ParsedHexImage:
    data = bytes(raw)
    if b"\x00" in data[:1024]:
        raise HexImageError(
            "Binary bytes detected — this is not ASCII Intel HEX "
            "(for TuneECU .hex containers use triumph-hex, ktm-hex, sagem-hex, or walbro-hex)."
        )
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError as exc:
        raise HexImageError(f"Intel HEX must be plain ASCII: {exc}") from exc

    upper_base = 0
    seg_base = 0
    use_segment = False
    chunks: list[tuple[int, bytes]] = []
    rec_count = 0
    data_count = 0
    start_addr: int | None = None
    eof_seen = False
    warnings: list[str] = []

    for lineno, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.strip()
        if not line:
            continue
        if not line.startswith(":"):
            raise HexImageError(f"Line {lineno}: Intel HEX record must start with ':'")
        if eof_seen:
            warnings.append(f"Line {lineno}: trailing record ignored after EOF (01).")
            continue
        hex_body = line[1:]
        if len(hex_body) < 10 or len(hex_body) % 2 != 0:
            raise HexImageError(f"Line {lineno}: malformed Intel HEX record length")
        try:
            rec = bytes.fromhex(hex_body)
        except ValueError as exc:
            raise HexImageError(f"Line {lineno}: invalid hex characters") from exc
        count = rec[0]
        addr = (rec[1] << 8) | rec[2]
        rtype = rec[3]
        if len(rec) != count + 5:
            raise HexImageError(
                f"Line {lineno}: byte count {count} does not match record length {len(rec) - 5}"
            )
        if (sum(rec) & 0xFF) != 0:
            expected = (-sum(rec[:-1])) & 0xFF
            raise HexImageError(
                f"Line {lineno}: checksum mismatch (got 0x{rec[-1]:02X}, expected 0x{expected:02X})"
            )
        payload = rec[4:-1]
        rec_count += 1
        if rtype == 0x00:
            base = seg_base if use_segment else upper_base
            if payload:
                chunks.append((base + addr, payload))
            data_count += 1
        elif rtype == 0x01:
            if count != 0:
                warnings.append(f"Line {lineno}: EOF record has non-zero byte count {count}.")
            eof_seen = True
        elif rtype == 0x02:
            if count != 2:
                raise HexImageError(f"Line {lineno}: type 02 extended segment record must be 2 bytes")
            seg_base = ((payload[0] << 8) | payload[1]) << 4
            use_segment = True
        elif rtype == 0x03:
            if count != 4:
                raise HexImageError(f"Line {lineno}: type 03 start segment record must be 4 bytes")
            cs = (payload[0] << 8) | payload[1]
            ip = (payload[2] << 8) | payload[3]
            start_addr = (cs << 4) + ip
        elif rtype == 0x04:
            if count != 2:
                raise HexImageError(f"Line {lineno}: type 04 extended linear record must be 2 bytes")
            upper_base = ((payload[0] << 8) | payload[1]) << 16
            use_segment = False
        elif rtype == 0x05:
            if count != 4:
                raise HexImageError(f"Line {lineno}: type 05 start linear record must be 4 bytes")
            start_addr = int.from_bytes(payload, "big")
        else:
            raise HexImageError(f"Line {lineno}: unsupported Intel HEX record type 0x{rtype:02X}")

    if rec_count == 0:
        raise HexImageError("Empty Intel HEX file")
    if not eof_seen:
        warnings.append("Missing Intel HEX EOF (type 01) record.")
    return ParsedHexImage(
        fmt="intel-hex",
        source_sha256=hashlib.sha256(data).hexdigest(),
        source_bytes=len(data),
        record_count=rec_count,
        data_record_count=data_count,
        segments=_merge_chunks(chunks),
        start_address=start_addr,
        header_text=None,
        eof_seen=eof_seen,
        warnings=tuple(warnings),
    )


def parse_srec(raw: bytes | bytearray | memoryview) -> ParsedHexImage:
    data = bytes(raw)
    if b"\x00" in data[:1024]:
        raise HexImageError("Binary bytes detected — this is not an ASCII Motorola S-Record file.")
    try:
        text = data.decode("ascii")
    except UnicodeDecodeError as exc:
        raise HexImageError(f"Motorola S-Record must be plain ASCII: {exc}") from exc

    chunks: list[tuple[int, bytes]] = []
    rec_count = 0
    data_count = 0
    start_addr: int | None = None
    header_parts: list[str] = []
    eof_seen = False
    warnings: list[str] = []
    addr_sizes = {"0": 2, "1": 2, "2": 3, "3": 4, "5": 2, "6": 3, "7": 4, "8": 3, "9": 2}

    for lineno, raw_line in enumerate(text.splitlines(), 1):
        line = raw_line.strip()
        if not line:
            continue
        if len(line) < 10 or line[0] != "S" or line[1] not in addr_sizes:
            raise HexImageError(f"Line {lineno}: malformed Motorola S-Record prefix")
        if len(line) % 2 != 0:
            raise HexImageError(f"Line {lineno}: odd S-Record hex length")
        stype = line[1]
        try:
            rec = bytes.fromhex(line[2:])
        except ValueError as exc:
            raise HexImageError(f"Line {lineno}: invalid hex characters") from exc
        count = rec[0]
        if len(rec) != count + 1:
            raise HexImageError(
                f"Line {lineno}: byte count {count} does not match record length {len(rec) - 1}"
            )
        expected = (~sum(rec[:-1])) & 0xFF
        if rec[-1] != expected:
            raise HexImageError(
                f"Line {lineno}: checksum mismatch (got 0x{rec[-1]:02X}, expected 0x{expected:02X})"
            )
        asz = addr_sizes[stype]
        if count < asz + 1:
            raise HexImageError(f"Line {lineno}: S{stype} record too short for {asz}-byte address")
        addr = int.from_bytes(rec[1 : 1 + asz], "big")
        payload = rec[1 + asz : -1]
        rec_count += 1
        if stype == "0":
            header_parts.append(payload.decode("latin-1", errors="replace").rstrip("\x00"))
        elif stype in ("1", "2", "3"):
            if payload:
                chunks.append((addr, payload))
            data_count += 1
        elif stype in ("5", "6"):
            if addr != data_count:
                warnings.append(
                    f"Line {lineno}: S{stype} count {addr} does not match {data_count} preceding data records."
                )
        elif stype in ("7", "8", "9"):
            if payload:
                warnings.append(f"Line {lineno}: S{stype} termination record carries unexpected data.")
            start_addr = addr
            eof_seen = True

    if rec_count == 0:
        raise HexImageError("Empty Motorola S-Record file")
    if not eof_seen:
        warnings.append("Missing S7/S8/S9 termination record.")
    return ParsedHexImage(
        fmt="motorola-srec",
        source_sha256=hashlib.sha256(data).hexdigest(),
        source_bytes=len(data),
        record_count=rec_count,
        data_record_count=data_count,
        segments=_merge_chunks(chunks),
        start_address=start_addr,
        header_text="; ".join(p for p in header_parts if p) or None,
        eof_seen=eof_seen,
        warnings=tuple(warnings),
    )


def detect_ascii_format(raw: bytes | bytearray | memoryview) -> str | None:
    sample = bytes(raw[:4096]).lstrip()
    if sample.startswith(b":") and b"\x00" not in sample[:256]:
        return "intel-hex"
    if len(sample) >= 2 and sample[0:1] == b"S" and sample[1:2] in b"012356789" and b"\x00" not in sample[:256]:
        return "motorola-srec"
    return None


def parse_hex_or_srec(raw: bytes | bytearray | memoryview) -> ParsedHexImage:
    fmt = detect_ascii_format(raw)
    if fmt == "intel-hex":
        return parse_intel_hex(raw)
    if fmt == "motorola-srec":
        return parse_srec(raw)
    raise HexImageError(
        "Unrecognised format: expected ASCII Intel HEX (lines starting with ':') "
        "or Motorola S-Record (lines starting with 'S0'..'S9'). "
        "TuneECU binary .hex containers are handled by triumph-hex, ktm-hex, sagem-hex, or walbro-hex."
    )


def segments_to_bytes(
    parsed: ParsedHexImage,
    *,
    base_address: int | None = None,
    size: int | None = None,
    fill_byte: int = 0xFF,
) -> tuple[bytes, int, int]:
    """Flatten parsed segments into a bounded contiguous binary window."""
    if not parsed.segments:
        raise HexImageError("File contains no data records to export")
    if isinstance(fill_byte, bool) or not isinstance(fill_byte, int) or not (0 <= fill_byte <= 0xFF):
        raise HexImageError("fill_byte must be an integer 0..255")
    base = parsed.segments[0].start if base_address is None else base_address
    if size is None:
        end = parsed.segments[-1].end
        if end <= base:
            raise HexImageError(f"base_address 0x{base:X} is at or beyond highest data byte 0x{end:X}")
        win_size = end - base
    else:
        if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
            raise HexImageError("size must be a positive integer")
        win_size = size
    if win_size > MAX_BIN_BYTES:
        raise HexImageError(
            f"Requested binary window (0x{win_size:X} bytes) exceeds {MAX_BIN_BYTES // (1024 * 1024)} MiB limit; "
            "pass explicit base_address and size to extract one flash segment."
        )
    out = bytearray([fill_byte]) * win_size
    written = 0
    win_end = base + win_size
    for seg in parsed.segments:
        lo = max(seg.start, base)
        hi = min(seg.end, win_end)
        if lo >= hi:
            continue
        out[lo - base : hi - base] = seg.data[lo - seg.start : hi - seg.start]
        written += hi - lo
    if written == 0:
        raise HexImageError(
            f"No data records fall inside [0x{base:X}..0x{win_end:X})"
        )
    return bytes(out), base, written


def encode_intel_hex(
    data: bytes | bytearray | memoryview,
    *,
    base_address: int = 0,
    bytes_per_line: int = 16,
    skip_fill: int | None = None,
) -> str:
    buf = bytes(data)
    if not (1 <= bytes_per_line <= 64):
        raise HexImageError("bytes_per_line must be between 1 and 64")
    if base_address < 0 or base_address + len(buf) > 0x100000000:
        raise HexImageError("base_address + length exceeds 32-bit Intel HEX range")
    lines: list[str] = []
    cur_upper: int | None = None

    def emit(count: int, addr: int, rtype: int, payload: bytes) -> None:
        hdr = bytes((count, (addr >> 8) & 0xFF, addr & 0xFF, rtype)) + payload
        csum = (-sum(hdr)) & 0xFF
        lines.append(":" + (hdr + bytes((csum,))).hex().upper())

    for off in range(0, len(buf), bytes_per_line):
        chunk = buf[off : off + bytes_per_line]
        if skip_fill is not None and all(b == skip_fill for b in chunk):
            continue
        abs_addr = base_address + off
        low = abs_addr & 0xFFFF
        # Avoid crossing a 64 KiB boundary in one record.
        parts: tuple[tuple[int, bytes], ...]
        if low + len(chunk) > 0x10000:
            first_len = 0x10000 - low
            parts = ((abs_addr, chunk[:first_len]), (abs_addr + first_len, chunk[first_len:]))
        else:
            parts = ((abs_addr, chunk),)
        for p_addr, p_bytes in parts:
            pu = (p_addr >> 16) & 0xFFFF
            if pu != cur_upper:
                emit(2, 0, 0x04, pu.to_bytes(2, "big"))
                cur_upper = pu
            emit(len(p_bytes), p_addr & 0xFFFF, 0x00, p_bytes)
    emit(0, 0, 0x01, b"")
    return "\n".join(lines) + "\n"


def encode_srec(
    data: bytes | bytearray | memoryview,
    *,
    base_address: int = 0,
    bytes_per_line: int = 16,
    variant: str = "s37",
    header: str = "GuzziOnBoard",
    skip_fill: int | None = None,
) -> str:
    buf = bytes(data)
    if not (1 <= bytes_per_line <= 64):
        raise HexImageError("bytes_per_line must be between 1 and 64")
    v = variant.lower()
    if v == "s19":
        asz, dtype, etype, limit = 2, "1", "9", 0x10000
    elif v == "s28":
        asz, dtype, etype, limit = 3, "2", "8", 0x1000000
    elif v in ("s37", "srec", "mot"):
        asz, dtype, etype, limit = 4, "3", "7", 0x100000000
    else:
        raise HexImageError(f"Unsupported S-Record variant {variant!r}; use s19, s28, or s37")
    if base_address < 0 or base_address + len(buf) > limit:
        raise HexImageError(f"Address range exceeds {v.upper()} maximum (0x{limit:X})")

    def emit(stype: str, addr_len: int, addr: int, payload: bytes) -> str:
        body = bytes((addr_len + len(payload) + 1,)) + addr.to_bytes(addr_len, "big") + payload
        csum = (~sum(body)) & 0xFF
        return f"S{stype}" + (body + bytes((csum,))).hex().upper()

    lines: list[str] = []
    if header:
        hdr_bytes = header.encode("ascii", errors="ignore")[:64]
        lines.append(emit("0", 2, 0, hdr_bytes))
    data_count = 0
    for off in range(0, len(buf), bytes_per_line):
        chunk = buf[off : off + bytes_per_line]
        if skip_fill is not None and all(b == skip_fill for b in chunk):
            continue
        lines.append(emit(dtype, asz, base_address + off, chunk))
        data_count += 1
    if data_count <= 0xFFFF:
        lines.append(emit("5", 2, data_count, b""))
    elif data_count <= 0xFFFFFF:
        lines.append(emit("6", 3, data_count, b""))
    lines.append(emit(etype, asz, base_address, b""))
    return "\n".join(lines) + "\n"


def _summary_dict(parsed: ParsedHexImage, path: str) -> dict[str, Any]:
    return {
        "writes_file": False,
        "path": path,
        "format": parsed.fmt,
        "source_sha256": parsed.source_sha256,
        "source_bytes": parsed.source_bytes,
        "record_count": parsed.record_count,
        "data_record_count": parsed.data_record_count,
        "total_payload_bytes": parsed.total_payload_bytes,
        "segment_count": len(parsed.segments),
        "segments": [
            {
                "start": f"0x{s.start:X}",
                "end": f"0x{s.end:X}",
                "bytes": len(s.data),
                "sha256": hashlib.sha256(s.data).hexdigest()[:16],
            }
            for s in parsed.segments[:128]
        ],
        "min_address": f"0x{parsed.min_address:X}" if parsed.min_address is not None else None,
        "max_address": f"0x{parsed.max_address:X}" if parsed.max_address is not None else None,
        "span_bytes": (parsed.max_address - parsed.min_address)
        if (parsed.min_address is not None and parsed.max_address is not None)
        else 0,
        "start_address": f"0x{parsed.start_address:X}" if parsed.start_address is not None else None,
        "header_text": parsed.header_text,
        "eof_seen": parsed.eof_seen,
        "checksums_ok": True,
        "warnings": list(parsed.warnings),
    }


def _default_out(stem: str, suffix: str) -> Path:
    out_dir = resources.data_root() / "research" / RESEARCH_SUBDIR
    out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    return out_dir / f"{_safe_tag(stem)}-{stamp}-{secrets.token_hex(4)}{suffix}"


def _save_output(dst_arg: str | None, default_stem: str, suffix: str, payload: bytes, force: bool) -> Path:
    if dst_arg is not None:
        dst = Path(_require_abs_path(dst_arg, "output_path"))
        dst.parent.mkdir(parents=True, exist_ok=True)
        _write_output(dst, payload, force=force)
        return dst
    dst = _default_out(default_stem, suffix)
    _write_exclusive(dst, payload)
    return dst


def inspect_hex_file(path: str) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    parsed = parse_hex_or_srec(_read_bounded_text(Path(abs_path)))
    return _summary_dict(parsed, abs_path)


def convert_hex_to_bin(
    path: str,
    *,
    output_path: str | None = None,
    base_address: int | str | None = None,
    size: int | str | None = None,
    fill_byte: int = 0xFF,
    force: bool = False,
) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    parsed = parse_hex_or_srec(_read_bounded_text(Path(abs_path)))
    base = parse_address(base_address, "base_address")
    win_size = parse_address(size, "size")
    blob, used_base, written = segments_to_bytes(
        parsed, base_address=base, size=win_size, fill_byte=fill_byte
    )
    dst = _save_output(output_path, Path(abs_path).stem, ".bin", blob, force)
    return {
        "writes_file": True,
        "source_path": abs_path,
        "source_format": parsed.fmt,
        "source_sha256": parsed.source_sha256,
        "output_path": str(dst),
        "output_sha256": hashlib.sha256(blob).hexdigest(),
        "output_bytes": len(blob),
        "base_address": f"0x{used_base:X}",
        "end_address": f"0x{used_base + len(blob):X}",
        "payload_bytes_written": written,
        "fill_bytes": len(blob) - written,
        "fill_byte": f"0x{fill_byte:02X}",
        "warnings": list(parsed.warnings),
    }


def convert_bin_to_hex(
    path: str,
    *,
    fmt: str = "ihex",
    output_path: str | None = None,
    base_address: int | str | None = 0,
    bytes_per_line: int = 16,
    skip_fill: int | None = None,
    force: bool = False,
) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    raw = _read_stable(Path(abs_path))
    base = parse_address(base_address, "base_address") or 0
    if isinstance(bytes_per_line, bool) or not isinstance(bytes_per_line, int):
        raise HexImageError("bytes_per_line must be an integer")
    if skip_fill is not None and (isinstance(skip_fill, bool) or not isinstance(skip_fill, int) or not (0 <= skip_fill <= 0xFF)):
        raise HexImageError("skip_fill must be an integer 0..255 or null")
    if not isinstance(fmt, str):
        raise HexImageError("format must be a string (ihex, s19, s28, s37)")
    low = fmt.strip().lower()
    if low in ("ihex", "intel-hex", "hex"):
        text = encode_intel_hex(raw, base_address=base, bytes_per_line=bytes_per_line, skip_fill=skip_fill)
        out_fmt, suffix = "intel-hex", ".hex"
    elif low in ("s19", "s28", "s37", "srec", "mot"):
        text = encode_srec(
            raw, base_address=base, bytes_per_line=bytes_per_line, variant=low, skip_fill=skip_fill
        )
        out_fmt = f"motorola-{low}" if low in ("s19", "s28", "s37") else "motorola-s37"
        suffix = f".{low}" if low in ("s19", "s28", "s37", "mot") else ".srec"
    else:
        raise HexImageError("format must be one of: ihex, s19, s28, s37")
    out_bytes = text.encode("ascii")
    dst = _save_output(output_path, Path(abs_path).stem, suffix, out_bytes, force)
    return {
        "writes_file": True,
        "source_path": abs_path,
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "source_bytes": len(raw),
        "output_path": str(dst),
        "output_format": out_fmt,
        "output_sha256": hashlib.sha256(out_bytes).hexdigest(),
        "output_bytes": len(out_bytes),
        "base_address": f"0x{base:X}",
        "end_address": f"0x{base + len(raw):X}",
        "skip_fill": f"0x{skip_fill:02X}" if skip_fill is not None else None,
    }


def _load_as_bytes(abs_path: str, base_address: int | None, fill_byte: int) -> tuple[str, bytes, int, str]:
    raw = _read_bounded_text(Path(abs_path))
    fmt = detect_ascii_format(raw)
    if fmt is not None:
        parsed = parse_hex_or_srec(raw)
        blob, base, _ = segments_to_bytes(parsed, base_address=base_address, fill_byte=fill_byte)
        return fmt, blob, base, parsed.source_sha256
    if len(raw) > MAX_BIN_BYTES:
        raise HexImageError("Binary file exceeds 16 MiB limit")
    return "bin", raw, base_address or 0, hashlib.sha256(raw).hexdigest()


def diff_hex_images(
    path: str,
    other_path: str,
    *,
    base_address: int | str | None = None,
    fill_byte: int = 0xFF,
    limit: int = 200,
) -> dict[str, Any]:
    abs_a = _require_abs_path(path)
    abs_b = _require_abs_path(other_path, "other_path")
    if isinstance(limit, bool) or not isinstance(limit, int) or not (1 <= limit <= 5000):
        raise HexImageError("limit must be an integer between 1 and 5000")
    base = parse_address(base_address, "base_address")
    fmt_a, buf_a, base_a, sha_a = _load_as_bytes(abs_a, base, fill_byte)
    fmt_b, buf_b, base_b, sha_b = _load_as_bytes(abs_b, base, fill_byte)
    lo = min(base_a, base_b)
    hi = max(base_a + len(buf_a), base_b + len(buf_b))
    if hi - lo > MAX_BIN_BYTES:
        raise HexImageError("Combined address span exceeds 16 MiB diff limit")
    diffs: list[dict[str, Any]] = []
    total_diffs = 0
    for addr in range(lo, hi):
        va = buf_a[addr - base_a] if base_a <= addr < base_a + len(buf_a) else None
        vb = buf_b[addr - base_b] if base_b <= addr < base_b + len(buf_b) else None
        if va != vb:
            total_diffs += 1
            if len(diffs) < limit:
                diffs.append({
                    "address": f"0x{addr:X}",
                    "a": f"0x{va:02X}" if va is not None else None,
                    "b": f"0x{vb:02X}" if vb is not None else None,
                })
    return {
        "writes_file": False,
        "a": {"path": abs_a, "format": fmt_a, "base": f"0x{base_a:X}", "bytes": len(buf_a), "sha256": sha_a[:16]},
        "b": {"path": abs_b, "format": fmt_b, "base": f"0x{base_b:X}", "bytes": len(buf_b), "sha256": sha_b[:16]},
        "identical": total_diffs == 0,
        "differing_bytes": total_diffs,
        "diffs": diffs,
        "truncated": total_diffs > limit,
    }


def slice_hex_image(
    path: str,
    *,
    start: int | str,
    end: int | str | None = None,
    length: int | str | None = None,
    base_address: int | str | None = None,
    fill_byte: int = 0xFF,
    output_path: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Extract a contiguous ``[start, end)`` window from a ``.bin``, Intel HEX, or S-Record to flat ``.bin``."""
    abs_path = _require_abs_path(path)
    if isinstance(fill_byte, bool) or not isinstance(fill_byte, int) or not (0 <= fill_byte <= 0xFF):
        raise HexImageError("fill_byte must be an integer 0..255")
    base_ovr = parse_address(base_address, "base_address")
    s_addr = parse_address(start, "start")
    if s_addr is None or s_addr < 0:
        raise HexImageError("start address is required and must be >= 0")
    if end is not None and end != "" and length is not None and length != "":
        raise HexImageError("Specify either end or length, not both")
    if end is not None and end != "":
        e_addr = parse_address(end, "end")
        if e_addr is None or e_addr <= s_addr:
            raise HexImageError("end must be strictly greater than start")
    elif length is not None and length != "":
        ln = parse_address(length, "length")
        if ln is None or ln <= 0:
            raise HexImageError("length must be > 0")
        e_addr = s_addr + ln
    else:
        e_addr = None

    fmt, blob, base, src_sha = _load_as_bytes(abs_path, base_ovr, fill_byte)
    src_end = base + len(blob)
    if e_addr is None:
        e_addr = src_end
    if s_addr < base or e_addr > src_end or s_addr >= e_addr:
        raise HexImageError(
            f"slice window 0x{s_addr:X}..0x{e_addr:X} falls outside image span 0x{base:X}..0x{src_end:X}"
        )
    if e_addr - s_addr > MAX_BIN_BYTES:
        raise HexImageError(f"slice exceeds {MAX_BIN_BYTES // (1024 * 1024)} MiB limit")
    sliced = blob[s_addr - base : e_addr - base]
    dst = _save_output(output_path, f"slice-{Path(abs_path).stem}-0x{s_addr:X}", ".bin", sliced, force)
    return {
        "writes_file": True,
        "source_path": abs_path,
        "source_format": fmt,
        "source_sha256": src_sha,
        "start_address": f"0x{s_addr:X}",
        "end_address": f"0x{e_addr:X}",
        "output_path": str(dst),
        "output_sha256": hashlib.sha256(sliced).hexdigest(),
        "output_bytes": len(sliced),
        "flash_ready": False,
        "hardware_tested": False,
    }


def merge_hex_images(
    inputs: list[dict[str, Any]],
    *,
    fill_byte: int = 0xFF,
    output_format: str = "bin",
    base_address: int | str | None = None,
    allow_overlap: bool = False,
    bytes_per_line: int = 16,
    skip_fill: int | None = None,
    output_path: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Merge 2..16 ``.bin``/Intel HEX/S-Record images into a single flat ``.bin``, HEX, or S-Record."""
    if not isinstance(inputs, list) or not (2 <= len(inputs) <= 16):
        raise HexImageError("inputs must be a list of 2 to 16 image objects ({path, base_address?})")
    if isinstance(fill_byte, bool) or not isinstance(fill_byte, int) or not (0 <= fill_byte <= 0xFF):
        raise HexImageError("fill_byte must be an integer 0..255")
    if not isinstance(allow_overlap, bool):
        raise HexImageError("allow_overlap must be a boolean")
    fmt_key = str(output_format or "bin").strip().lower()
    if fmt_key not in ("bin", "ihex", "intel-hex", "hex", "s19", "motorola-s19", "s28", "motorola-s28", "s37", "motorola-s37"):
        raise HexImageError("output_format must be bin, ihex, s19, s28, or s37")

    loaded: list[tuple[str, str, bytes, int, str]] = []
    for idx, item in enumerate(inputs):
        if not isinstance(item, dict) or not isinstance(item.get("path"), str) or not item["path"].strip():
            raise HexImageError(f"inputs[{idx}] must be an object with a non-empty 'path'")
        abs_p = _require_abs_path(item["path"], f"inputs[{idx}].path")
        ib = parse_address(item.get("base_address"), f"inputs[{idx}].base_address")
        ifmt, iblob, ibase, isha = _load_as_bytes(abs_p, ib, fill_byte)
        if not iblob:
            continue
        loaded.append((abs_p, ifmt, iblob, ibase, isha))
    if not loaded:
        raise HexImageError("All input images are empty")

    lo = min(x[3] for x in loaded)
    hi = max(x[3] + len(x[2]) for x in loaded)
    base_ovr = parse_address(base_address, "base_address")
    if base_ovr is not None:
        if base_ovr > lo:
            raise HexImageError(f"base_address 0x{base_ovr:X} is above lowest input address 0x{lo:X}")
        lo = base_ovr
    span = hi - lo
    if span > MAX_BIN_BYTES:
        raise HexImageError(f"Merged address span ({span} B) exceeds {MAX_BIN_BYTES // (1024 * 1024)} MiB limit")

    buf = bytearray([fill_byte]) * span
    written = bytearray(span)
    overlap_bytes = 0
    for abs_p, _, iblob, ibase, _ in loaded:
        rel = ibase - lo
        for k, bval in enumerate(iblob):
            pos = rel + k
            if written[pos]:
                if buf[pos] != bval:
                    if not allow_overlap:
                        raise HexImageError(
                            f"Overlapping differing byte at 0x{lo + pos:X} (0x{buf[pos]:02X} vs 0x{bval:02X}) from {Path(abs_p).name}; pass allow_overlap=true to override"
                        )
                    overlap_bytes += 1
            buf[pos] = bval
            written[pos] = 1

    merged = bytes(buf)
    if fmt_key == "bin":
        payload = merged
        suffix = ".bin"
        out_label = "bin"
    elif fmt_key in ("ihex", "intel-hex", "hex"):
        payload = encode_intel_hex(merged, base_address=lo, bytes_per_line=bytes_per_line, skip_fill=skip_fill).encode("ascii")
        suffix = ".hex"
        out_label = "intel-hex"
    else:
        srec_bits = 19 if "19" in fmt_key else (28 if "28" in fmt_key else 37)
        srec_kind = f"s{srec_bits}"
        payload = encode_srec(merged, base_address=lo, variant=srec_kind, bytes_per_line=bytes_per_line, skip_fill=skip_fill).encode("ascii")
        suffix = f".{srec_kind}"
        out_label = f"motorola-{srec_kind}"

    dst = _save_output(output_path, f"merged-{Path(loaded[0][0]).stem}", suffix, payload, force)
    return {
        "writes_file": True,
        "output_format": out_label,
        "base_address": f"0x{lo:X}",
        "end_address": f"0x{hi:X}",
        "span_bytes": span,
        "overlap_bytes_overwritten": overlap_bytes,
        "output_path": str(dst),
        "output_sha256": hashlib.sha256(payload).hexdigest(),
        "output_bytes": len(payload),
        "inputs": [
            {"path": p, "format": f, "base": f"0x{b:X}", "bytes": len(bl), "sha256": sh[:16]}
            for p, f, bl, b, sh in loaded
        ],
        "flash_ready": False,
        "hardware_tested": False,
    }
