"""Offline binary patch utility (``gob-json``, ``ips``, ``ips32``).

Lets tuners share reversible calibration deltas without redistributing OEM
firmware binaries:

- ``gob-json`` (``schema: "guzzionboard.bin-patch/v1"``, default): SHA-256
  pinned (``source_sha256`` and ``target_sha256``) contiguous byte hunks with
  both ``before`` and ``after`` hex payloads. Supports strict pre-image
  verification and lossless ``reverse=True`` application.
- ``ips``: classic International Patching System (``PATCH`` + 24-bit BE offset
  + 16-bit BE length + payload + ``EOF``; supports RLE on decode and avoids the
  ``0x454F46`` ``EOF`` offset sentinel on encode by stepping back 1 byte; max
  offset/size ``0xFFFFFF``). Optional 3-byte truncation suffix when shrinking.
- ``ips32``: 32-bit offset variant (``IPS32`` + 32-bit BE offset + 16-bit BE
  length + payload + ``EEOF``; avoids ``0x45454F46`` ``EEOF`` sentinel).

Safety rules:
- Regular, non-symlink files only; images and patches capped at 16 MiB.
- ``apply`` requires exact ``confirm == "APPLY RESEARCH BINARY PATCH"`` plus
  matching ``expected_source_sha256`` and ``expected_output_sha256`` from
  ``preview-apply``.
- Never overwrites the source image and performs **no** ECU checksum repair.
- ``reverse=True`` is supported only for ``gob-json`` (IPS/IPS32 carry no
  pre-image bytes).
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import stat
import struct
import time
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import resources
from .ecu_tune import _identity
from .triumph_keihin_tune import _require_abs_path, _safe_tag, _write_exclusive, _write_output

MAX_BIN_BYTES = 16 * 1024 * 1024
RESEARCH_SUBDIR = "bin-patch"
GOB_PATCH_SCHEMA = "guzzionboard.bin-patch/v1"
APPLY_CONFIRM_PHRASE = "APPLY RESEARCH BINARY PATCH"

_IPS_MAGIC = b"PATCH"
_BPS_MAGIC = b"BPS1"
_IPS_EOF = b"EOF"
_IPS_EOF_SENTINEL = 0x454F46
_IPS32_MAGIC = b"IPS32"
_IPS32_EOF = b"EEOF"
_IPS32_EOF_SENTINEL = 0x45454F46


class BinPatchError(ValueError):
    """Raised when a binary patch or apply request is invalid or unsafe."""


def _read_regular_bytes(path: Path, *, limit: int, label: str) -> bytes:
    try:
        before = path.lstat()
    except OSError as exc:
        raise BinPatchError(f"Cannot read {label} {path}: {exc}") from exc
    if stat.S_ISLNK(before.st_mode) or not stat.S_ISREG(before.st_mode):
        raise BinPatchError(f"{label} must be a regular, non-symlink file: {path}")
    if before.st_size > limit:
        raise BinPatchError(f"{label} exceeds {limit // (1024 * 1024)} MiB limit")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise BinPatchError(f"Cannot open {label} {path}: {exc}") from exc
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or _identity(before) != _identity(opened):
            raise BinPatchError(f"{label} changed while opening")
        if opened.st_size > limit:
            raise BinPatchError(f"{label} exceeds {limit // (1024 * 1024)} MiB limit")
        data = stream.read(limit + 1)
        if len(data) > limit:
            raise BinPatchError(f"{label} exceeds {limit // (1024 * 1024)} MiB limit")
        if (
            _identity(opened) != _identity(os.fstat(stream.fileno()))
            or _identity(opened) != _identity(path.lstat())
            or len(data) != opened.st_size
        ):
            raise BinPatchError(f"{label} changed while reading")
    return data


def detect_patch_format(raw: bytes | bytearray | memoryview) -> str | None:
    """Return ``'ips'``, ``'ips32'``, ``'gob-json'``, ``'xdf-patch'``, or ``None``."""
    head = bytes(raw[:512])
    if head.startswith(_IPS_MAGIC) and len(raw) >= 8:
        return "ips"
    if head.startswith(_IPS32_MAGIC) and len(raw) >= 9:
        return "ips32"
    if head.startswith(_BPS_MAGIC) and len(raw) >= 19:
        return "bps"
    stripped = head.lstrip(b" \t\r\n\xef\xbb\xbf")
    if stripped.startswith(b"{") and GOB_PATCH_SCHEMA.encode("ascii") in stripped:
        return "gob-json"
    if stripped.startswith(b"<"):
        if b"<XDFPATCH" in bytes(raw[:MAX_BIN_BYTES]).upper():
            return "xdf-patch"
    elif head.startswith(b"\x05\x22\x97"):
        from . import xdf_decrypt

        try:
            plain = xdf_decrypt.decrypt(bytes(raw[:MAX_BIN_BYTES])).data
        except Exception:
            plain = b""
        if plain and b"<XDFPATCH" in plain.upper():
            return "xdf-patch"
    return None


@dataclass(frozen=True)
class PatchHunk:
    offset: int
    after: bytes
    before: bytes | None = None
    is_rle: bool = False


@dataclass(frozen=True)
class ParsedPatch:
    fmt: str
    hunks: list[PatchHunk]
    source_size: int | None = None
    target_size: int | None = None
    source_sha256: str | None = None
    target_sha256: str | None = None
    truncate_size: int | None = None
    note: str = ""
    selected_patch: str | None = None
    available_patches: tuple[dict[str, Any], ...] = ()
    source_crc32: str | None = None
    target_crc32: str | None = None
    bps_actions: tuple[tuple[int, int, int, bytes], ...] = ()


def _diff_runs(source: bytes, target: bytes) -> list[tuple[int, int]]:
    """Return contiguous ``(start, end)`` indices where ``target`` differs from ``source``."""
    runs: list[tuple[int, int]] = []
    n_src = len(source)
    n_dst = len(target)
    common = min(n_src, n_dst)
    i = 0
    while i < common:
        if source[i] != target[i]:
            start = i
            i += 1
            while i < common and source[i] != target[i]:
                i += 1
            runs.append((start, i))
        else:
            i += 1
    if n_dst > common:
        if runs and runs[-1][1] == common:
            runs[-1] = (runs[-1][0], n_dst)
        else:
            runs.append((common, n_dst))
    return runs


def encode_gob_json(source: bytes, target: bytes, *, note: str = "") -> bytes:
    """Encode a SHA-256-pinned reversible ``gob-json`` patch (same-size only)."""
    if len(source) != len(target):
        raise BinPatchError(
            f"gob-json requires identical image sizes (source={len(source)} B, target={len(target)} B); use ips/ips32 for resized files."
        )
    runs = _diff_runs(source, target)
    hunks = [
        {
            "offset": f"0x{s:X}",
            "length": e - s,
            "before": source[s:e].hex(),
            "after": target[s:e].hex(),
        }
        for s, e in runs
    ]
    payload = {
        "schema": GOB_PATCH_SCHEMA,
        "source_size": len(source),
        "target_size": len(target),
        "source_sha256": hashlib.sha256(source).hexdigest(),
        "target_sha256": hashlib.sha256(target).hexdigest(),
        "hunk_count": len(hunks),
        "changed_bytes": sum(e - s for s, e in runs),
        "note": note,
        "hunks": hunks,
    }
    return (json.dumps(payload, indent=2) + "\n").encode("utf-8")


def encode_xdf_patch(
    source: bytes,
    target: bytes,
    *,
    title: str = "Binary patch",
    description: str = "",
) -> bytes:
    """Encode a same-size binary diff as a reversible TunerPro 1.60 ``<XDFPATCH>`` XML."""
    from xml.sax.saxutils import escape as _xml_escape

    if len(source) != len(target):
        raise BinPatchError(
            f"xdf-patch requires identical image sizes (source={len(source)} B, target={len(target)} B)."
        )
    if len(source) > MAX_BIN_BYTES:
        raise BinPatchError(f"Image exceeds {MAX_BIN_BYTES // (1024 * 1024)} MiB limit")
    runs = _diff_runs(source, target)
    if not runs:
        raise BinPatchError("Images are byte-identical; TunerPro <XDFPATCH> requires at least one differing byte.")
    # Split runs to honor TunerPro / maps.py <= 4096 bytes per entry and <= 512 entries.
    chunks: list[tuple[int, bytes, bytes]] = []
    for off, run_end in runs:
        pos = off
        rem = run_end - off
        while rem > 0:
            take = min(rem, 4096)
            chunks.append((pos, source[pos : pos + take], target[pos : pos + take]))
            pos += take
            rem -= take
    if len(chunks) > 512:
        raise BinPatchError(
            f"Diff produces {len(chunks)} XDFPATCHENTRY chunks (max 512 of <= 4096 B); use gob-json, ips, or ips32."
        )
    safe_title = _xml_escape((title or "Binary patch").strip() or "Binary patch")
    src_sha = hashlib.sha256(source).hexdigest()
    dst_sha = hashlib.sha256(target).hexdigest()
    desc_text = (
        f"{description.strip()} | " if description and description.strip() else ""
    ) + f"source_sha256={src_sha[:16]} target_sha256={dst_sha[:16]} size={len(source)}"
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<XDFFORMAT version="1.60">',
        "  <XDFHEADER>",
        "    <flags>0x1</flags>",
        "    <fileversion>1.0</fileversion>",
        f"    <deftitle>{safe_title}</deftitle>",
        f"    <description>{_xml_escape(desc_text)}</description>",
        "    <author>GuzziOnBoard (bin-patch xdf-patch export)</author>",
        f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{len(source):X}" '
        f'regioncolor="0x0" regionflags="0x0" name="Flash" desc="{safe_title}" />',
        "  </XDFHEADER>",
        '  <XDFPATCH uniqueid="0x1">',
        f"    <title>{safe_title}</title>",
        f"    <description>{_xml_escape(desc_text)}</description>",
    ]
    for idx, (off, before_b, after_b) in enumerate(chunks, 1):
        lines.append(
            f'    <XDFPATCHENTRY name="hunk_{idx}" address="0x{off:X}" '
            f'datasize="0x{len(after_b):X}" '
            f'basedata="{before_b.hex().upper()}" '
            f'patchdata="{after_b.hex().upper()}" />'
        )
    lines.extend(("  </XDFPATCH>", "</XDFFORMAT>", ""))
    return "\n".join(lines).encode("utf-8")


def _bps_vlq_encode(value: int) -> bytes:
    if value < 0:
        raise BinPatchError("BPS VLQ value cannot be negative")
    out = bytearray()
    n = value
    while True:
        x = n & 0x7F
        n >>= 7
        if n == 0:
            out.append(0x80 | x)
            return bytes(out)
        out.append(x)
        n -= 1


def _bps_vlq_decode(data: bytes, pos: int, end: int) -> tuple[int, int]:
    val = 0
    shift = 1
    while pos < end:
        x = data[pos]
        pos += 1
        val += (x & 0x7F) * shift
        if x & 0x80:
            return val, pos
        shift <<= 7
        val += shift
        if shift > (1 << 56):
            raise BinPatchError("BPS VLQ overflow")
    raise BinPatchError("Truncated BPS VLQ")


def encode_bps(source: bytes, target: bytes, *, metadata: str = "") -> bytes:
    """Encode ``source -> target`` as a CRC-32-verified ``BPS1`` (Beat Patch System) patch."""
    if len(source) > MAX_BIN_BYTES or len(target) > MAX_BIN_BYTES:
        raise BinPatchError(f"Image exceeds {MAX_BIN_BYTES // (1024 * 1024)} MiB limit")
    meta_bytes = (metadata or "").encode("utf-8")
    out = bytearray(_BPS_MAGIC)
    out.extend(_bps_vlq_encode(len(source)))
    out.extend(_bps_vlq_encode(len(target)))
    out.extend(_bps_vlq_encode(len(meta_bytes)))
    out.extend(meta_bytes)
    # Deterministic O(N) SourceRead(0) / TargetRead(1) stream (handles resizes cleanly).
    n_src, n_dst = len(source), len(target)
    i = 0
    while i < n_dst:
        if i < n_src and source[i] == target[i]:
            start = i
            while i < n_dst and i < n_src and source[i] == target[i]:
                i += 1
            out.extend(_bps_vlq_encode(((i - start - 1) << 2) | 0))
        else:
            start = i
            while i < n_dst and (i >= n_src or source[i] != target[i]):
                i += 1
            out.extend(_bps_vlq_encode(((i - start - 1) << 2) | 1))
            out.extend(target[start:i])
    out.extend(struct.pack("<II", zlib.crc32(source) & 0xFFFFFFFF, zlib.crc32(target) & 0xFFFFFFFF))
    patch_crc = zlib.crc32(out) & 0xFFFFFFFF
    out.extend(struct.pack("<I", patch_crc))
    return bytes(out)


def encode_ips(source: bytes, target: bytes, *, ips32: bool = False) -> bytes:
    """Encode a standard IPS or IPS32 patch."""
    if not ips32 and (len(source) > 0xFFFFFF or len(target) > 0xFFFFFF):
        raise BinPatchError("IPS is limited to 16 MiB - 1 (0xFFFFFF) bytes; use ips32 or gob-json.")
    magic = _IPS32_MAGIC if ips32 else _IPS_MAGIC
    eof = _IPS32_EOF if ips32 else _IPS_EOF
    sentinel = _IPS32_EOF_SENTINEL if ips32 else _IPS_EOF_SENTINEL
    out = bytearray(magic)
    for start, end in _diff_runs(source, target):
        pos = start
        while pos < end:
            if pos == sentinel:
                pos -= 1
            chunk_len = min(0xFFFF, end - pos)
            if ips32:
                out.extend(struct.pack(">IH", pos, chunk_len))
            else:
                out.extend(pos.to_bytes(3, "big"))
                out.extend(struct.pack(">H", chunk_len))
            out.extend(target[pos : pos + chunk_len])
            pos += chunk_len
    out.extend(eof)
    if len(target) < len(source):
        if ips32:
            raise BinPatchError("IPS32 does not define a standard truncation suffix; use ips for shrinking files <= 0xFFFFFF B.")
        out.extend(len(target).to_bytes(3, "big"))
    return bytes(out)


def parse_patch(
    raw: bytes | bytearray | memoryview,
    *,
    patch_index: int | None = None,
    patch_name: str | None = None,
    allow_multi_inspect: bool = False,
) -> ParsedPatch:
    """Parse ``gob-json``, ``ips``, ``ips32``, or ``xdf-patch`` bytes into :class:`ParsedPatch`."""
    data = bytes(raw)
    if len(data) > MAX_BIN_BYTES:
        raise BinPatchError(f"Patch exceeds {MAX_BIN_BYTES // (1024 * 1024)} MiB limit")
    fmt = detect_patch_format(data)
    if fmt is None:
        raise BinPatchError("Unrecognized patch format (expected IPS, IPS32, BPS, gob-json, or TunerPro <XDFPATCH> XML)")

    if fmt == "xdf-patch":
        from . import maps, xdf_decrypt

        xml_bytes = data
        if xdf_decrypt.is_encrypted(data):
            try:
                xml_bytes = xdf_decrypt.decrypt(data).data
            except Exception as exc:
                raise BinPatchError(f"Cannot decrypt encrypted XDF patch: {exc}") from exc
        try:
            text = xml_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = xml_bytes.decode("latin-1")
        try:
            xf = maps.XdfFile.from_string(text)
        except Exception as exc:
            raise BinPatchError(f"Invalid <XDFPATCH> XML: {exc}") from exc
        if not xf.patches:
            raise BinPatchError("XDF contains no <XDFPATCH> blocks")
        avail = tuple(
            {
                "index": i,
                "title": xp.title or f"patch #{i}",
                "entries": len(xp.entries),
                "bytes": sum(len(e.patch_bytes) for e in xp.entries),
                "reversible": bool(xp.entries) and all(e.base_bytes is not None for e in xp.entries),
            }
            for i, xp in enumerate(xf.patches)
        )
        if patch_index is not None and patch_name is not None and str(patch_name).strip():
            raise BinPatchError("Specify either patch_index or patch_name, not both")
        chosen = None
        if patch_index is not None:
            if isinstance(patch_index, bool) or not isinstance(patch_index, int) or not (0 <= patch_index < len(xf.patches)):
                raise BinPatchError(f"patch_index must be an integer 0..{len(xf.patches) - 1}")
            chosen = xf.patches[patch_index]
        elif patch_name is not None and str(patch_name).strip():
            want = str(patch_name).strip().lower()
            matches = [xp for xp in xf.patches if (xp.title or "").strip().lower() == want]
            if len(matches) != 1:
                names = ", ".join(repr(a["title"]) for a in avail[:10])
                raise BinPatchError(f"No unique <XDFPATCH> matches {patch_name!r} (available: {names})")
            chosen = matches[0]
        elif len(xf.patches) == 1:
            chosen = xf.patches[0]
        elif allow_multi_inspect:
            return ParsedPatch(
                fmt="xdf-patch",
                hunks=[],
                source_size=xf.region_size or None,
                target_size=xf.region_size or None,
                note=f"Contains {len(xf.patches)} <XDFPATCH> blocks; specify patch_index or patch_name.",
                available_patches=avail,
            )
        else:
            names = ", ".join(f"{a['index']}:{a['title']!r}" for a in avail[:10])
            raise BinPatchError(
                f"XDF contains {len(xf.patches)} <XDFPATCH> blocks ({names}); specify patch_index or patch_name."
            )
        xhunks: list[PatchHunk] = [
            PatchHunk(offset=ent.address, after=ent.patch_bytes, before=ent.base_bytes)
            for ent in chosen.entries
        ]
        return ParsedPatch(
            fmt="xdf-patch",
            hunks=xhunks,
            source_size=xf.region_size or None,
            target_size=xf.region_size or None,
            note=(chosen.title or "")[:512],
            selected_patch=chosen.title or None,
            available_patches=avail,
        )

    if fmt == "bps":
        if len(data) < 19 or not data.startswith(_BPS_MAGIC):
            raise BinPatchError("Truncated BPS patch")
        src_crc, dst_crc, stored_patch_crc = struct.unpack_from("<III", data, len(data) - 12)
        calc_patch_crc = zlib.crc32(data[:-4]) & 0xFFFFFFFF
        if calc_patch_crc != stored_patch_crc:
            raise BinPatchError(
                f"BPS patch CRC-32 mismatch (stored 0x{stored_patch_crc:08X}, computed 0x{calc_patch_crc:08X})"
            )
        body_end = len(data) - 12
        pos = 4
        src_sz, pos = _bps_vlq_decode(data, pos, body_end)
        dst_sz, pos = _bps_vlq_decode(data, pos, body_end)
        meta_sz, pos = _bps_vlq_decode(data, pos, body_end)
        if src_sz > MAX_BIN_BYTES or dst_sz > MAX_BIN_BYTES or pos + meta_sz > body_end:
            raise BinPatchError("BPS header sizes exceed bounds or 16 MiB limit")
        meta_txt = data[pos : pos + meta_sz].decode("utf-8", errors="replace")
        pos += meta_sz
        actions: list[tuple[int, int, int, bytes]] = []
        bhunks: list[PatchHunk] = []
        out_cursor = 0
        while pos < body_end:
            cmd, pos = _bps_vlq_decode(data, pos, body_end)
            act = cmd & 3
            length = (cmd >> 2) + 1
            if out_cursor + length > dst_sz:
                raise BinPatchError("BPS action writes past target_size")
            if act == 0:  # SourceRead
                actions.append((0, length, 0, b""))
            elif act == 1:  # TargetRead
                if pos + length > body_end:
                    raise BinPatchError("Truncated BPS TargetRead payload")
                payload = data[pos : pos + length]
                pos += length
                actions.append((1, length, 0, payload))
                bhunks.append(PatchHunk(offset=out_cursor, after=payload))
            else:  # SourceCopy (2) or TargetCopy (3)
                raw_off, pos = _bps_vlq_decode(data, pos, body_end)
                delta = -(raw_off >> 1) if (raw_off & 1) else (raw_off >> 1)
                actions.append((act, length, delta, b""))
            out_cursor += length
        if out_cursor != dst_sz:
            raise BinPatchError(f"BPS output length {out_cursor} does not match header target_size {dst_sz}")
        return ParsedPatch(
            fmt="bps",
            hunks=bhunks,
            source_size=src_sz,
            target_size=dst_sz,
            source_crc32=f"{src_crc:08x}",
            target_crc32=f"{dst_crc:08x}",
            note=meta_txt[:512],
            bps_actions=tuple(actions),
        )

    if fmt == "gob-json":
        try:
            obj = json.loads(data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise BinPatchError(f"Invalid gob-json patch: {exc}") from exc
        if not isinstance(obj, dict) or obj.get("schema") != GOB_PATCH_SCHEMA:
            raise BinPatchError(f"Unsupported gob-json schema (expected {GOB_PATCH_SCHEMA!r})")
        src_size = int(obj["source_size"])
        dst_size = int(obj["target_size"])
        if src_size != dst_size or src_size < 0 or src_size > MAX_BIN_BYTES:
            raise BinPatchError("Invalid or mismatched source_size/target_size in gob-json patch")
        src_sha = str(obj.get("source_sha256") or "").lower()
        dst_sha = str(obj.get("target_sha256") or "").lower()
        if len(src_sha) != 64 or len(dst_sha) != 64:
            raise BinPatchError("gob-json patch must include 64-char source_sha256 and target_sha256")
        raw_hunks = obj.get("hunks")
        if not isinstance(raw_hunks, list):
            raise BinPatchError("gob-json 'hunks' must be a list")
        hunks: list[PatchHunk] = []
        for idx_i, item in enumerate(raw_hunks):
            if not isinstance(item, dict):
                raise BinPatchError(f"Hunk #{idx_i} is not an object")
            off = int(str(item["offset"]), 0)
            before = bytes.fromhex(str(item["before"]))
            after = bytes.fromhex(str(item["after"]))
            if len(before) != len(after) or off < 0 or off + len(after) > src_size:
                raise BinPatchError(f"Hunk #{idx_i} offset/length out of bounds")
            hunks.append(PatchHunk(offset=off, before=before, after=after))
        return ParsedPatch(
            fmt="gob-json",
            hunks=hunks,
            source_size=src_size,
            target_size=dst_size,
            source_sha256=src_sha,
            target_sha256=dst_sha,
            note=str(obj.get("note") or ""),
        )

    ips32 = fmt == "ips32"
    off_len = 4 if ips32 else 3
    eof = _IPS32_EOF if ips32 else _IPS_EOF
    pos = len(_IPS32_MAGIC if ips32 else _IPS_MAGIC)
    n = len(data)
    hunks = []
    truncate_size: int | None = None
    saw_eof = False
    while pos < n:
        if pos + off_len <= n and data[pos : pos + off_len] == eof:
            pos += off_len
            saw_eof = True
            if not ips32 and pos + 3 == n:
                truncate_size = int.from_bytes(data[pos : pos + 3], "big")
                pos += 3
            elif pos != n:
                raise BinPatchError(f"Unexpected trailing {n - pos} byte(s) after {fmt.upper()} EOF")
            break
        if pos + off_len + 2 > n:
            raise BinPatchError(f"Truncated {fmt.upper()} hunk header at byte {pos}")
        off = int.from_bytes(data[pos : pos + off_len], "big")
        pos += off_len
        size = struct.unpack(">H", data[pos : pos + 2])[0]
        pos += 2
        if size == 0:
            if pos + 3 > n:
                raise BinPatchError(f"Truncated {fmt.upper()} RLE hunk at byte {pos}")
            rle_len = struct.unpack(">H", data[pos : pos + 2])[0]
            rle_val = data[pos + 2 : pos + 3]
            pos += 3
            if off + rle_len > MAX_BIN_BYTES:
                raise BinPatchError(f"{fmt.upper()} RLE hunk exceeds {MAX_BIN_BYTES // (1024 * 1024)} MiB output cap")
            hunks.append(PatchHunk(offset=off, after=rle_val * rle_len, is_rle=True))
        else:
            if pos + size > n:
                raise BinPatchError(f"Truncated {fmt.upper()} hunk payload at byte {pos}")
            if off + size > MAX_BIN_BYTES:
                raise BinPatchError(f"{fmt.upper()} hunk exceeds {MAX_BIN_BYTES // (1024 * 1024)} MiB output cap")
            hunks.append(PatchHunk(offset=off, after=data[pos : pos + size], is_rle=False))
            pos += size
    if not saw_eof:
        raise BinPatchError(f"Missing {eof.decode('ascii')} terminator in {fmt.upper()} patch")
    return ParsedPatch(fmt=fmt, hunks=hunks, truncate_size=truncate_size)


def apply_patch_bytes(source: bytes, patch: ParsedPatch, *, reverse: bool = False) -> tuple[bytes, int, list[str]]:
    """Apply ``patch`` to ``source`` in memory, returning ``(output, changed_bytes, warnings)``."""
    warnings: list[str] = [
        "Binary patching does NOT repair ECU checksums. Run Checksum workbench or ecu-checksum before any separate flash workflow.",
    ]
    if patch.fmt == "gob-json":
        expected_in_sha = patch.target_sha256 if reverse else patch.source_sha256
        expected_out_sha = patch.source_sha256 if reverse else patch.target_sha256
        actual_in_sha = hashlib.sha256(source).hexdigest()
        if patch.source_size is not None and len(source) != patch.source_size:
            raise BinPatchError(f"Source image size {len(source)} B does not match patch size {patch.source_size} B")
        if expected_in_sha and actual_in_sha != expected_in_sha:
            raise BinPatchError(
                f"Source SHA-256 mismatch (got {actual_in_sha[:16]}…, patch expects {expected_in_sha[:16]}…)"
            )
        out = bytearray(source)
        changed = 0
        for idx_i, h in enumerate(patch.hunks):
            assert h.before is not None
            want_pre = h.after if reverse else h.before
            write_val = h.before if reverse else h.after
            if bytes(out[h.offset : h.offset + len(want_pre)]) != want_pre:
                raise BinPatchError(f"Pre-image bytes mismatch at hunk #{idx_i} (0x{h.offset:X})")
            out[h.offset : h.offset + len(write_val)] = write_val
            changed += sum(1 for a, b in zip(want_pre, write_val) if a != b)
        result = bytes(out)
        actual_out_sha = hashlib.sha256(result).hexdigest()
        if expected_out_sha and actual_out_sha != expected_out_sha:
            raise BinPatchError("Resulting SHA-256 did not match patch post-image digest")
        return result, changed, warnings

    if patch.fmt == "bps":
        if reverse:
            raise BinPatchError("BPS patches carry no pre-image bytes and cannot be reversed; use gob-json or xdf-patch.")
        if patch.source_size is not None and len(source) != patch.source_size:
            raise BinPatchError(f"Source image size {len(source)} B does not match BPS source_size {patch.source_size} B")
        actual_crc = f"{zlib.crc32(source) & 0xFFFFFFFF:08x}"
        if patch.source_crc32 and actual_crc != patch.source_crc32:
            raise BinPatchError(f"BPS source CRC-32 mismatch (got 0x{actual_crc.upper()}, expects 0x{patch.source_crc32.upper()})")
        out_b = bytearray(patch.target_size or 0)
        out_pos = 0
        src_rel = 0
        dst_rel = 0
        n_src = len(source)
        for act, length, delta, payload in patch.bps_actions:
            if act == 0:  # SourceRead
                if out_pos + length > n_src:
                    raise BinPatchError("BPS SourceRead extends past source_size")
                out_b[out_pos : out_pos + length] = source[out_pos : out_pos + length]
                out_pos += length
            elif act == 1:  # TargetRead
                out_b[out_pos : out_pos + length] = payload
                out_pos += length
            elif act == 2:  # SourceCopy
                src_rel += delta
                if src_rel < 0 or src_rel + length > n_src:
                    raise BinPatchError("BPS SourceCopy extends outside source_size")
                out_b[out_pos : out_pos + length] = source[src_rel : src_rel + length]
                src_rel += length
                out_pos += length
            else:  # TargetCopy (byte-by-byte to support overlapping RLE copies)
                dst_rel += delta
                if dst_rel < 0 or dst_rel >= out_pos:
                    raise BinPatchError("BPS TargetCopy offset outside already-written target bytes")
                for _ in range(length):
                    out_b[out_pos] = out_b[dst_rel]
                    out_pos += 1
                    dst_rel += 1
        res_b = bytes(out_b)
        out_crc = f"{zlib.crc32(res_b) & 0xFFFFFFFF:08x}"
        if patch.target_crc32 and out_crc != patch.target_crc32:
            raise BinPatchError(f"BPS target CRC-32 mismatch after apply (got 0x{out_crc.upper()}, expects 0x{patch.target_crc32.upper()})")
        common = min(len(source), len(res_b))
        changed = sum(1 for a, b in zip(source[:common], res_b[:common]) if a != b) + abs(len(res_b) - len(source))
        return res_b, changed, warnings

    if patch.fmt == "xdf-patch":
        if reverse and any(h.before is None for h in patch.hunks):
            raise BinPatchError("XDFPATCH omits basedata on one or more entries and cannot be reversed.")
        warnings.insert(
            0,
            "TunerPro <XDFPATCH> does not enforce whole-image SHA-256 pins; per-entry basedata bytes are verified where present.",
        )
        out = bytearray(source)
        changed = 0
        for idx_i, h in enumerate(patch.hunks):
            end = h.offset + len(h.after)
            if h.offset < 0 or end > len(out):
                raise BinPatchError(
                    f"XDFPATCH entry #{idx_i + 1} (0x{h.offset:X}+{len(h.after)}) is outside {len(out)}-byte image"
                )
            if reverse:
                assert h.before is not None
                if bytes(out[h.offset:end]) != h.after:
                    raise BinPatchError(f"Post-image bytes mismatch at XDFPATCH entry #{idx_i + 1} (0x{h.offset:X})")
                write_val = h.before
            else:
                if h.before is not None and bytes(out[h.offset:end]) != h.before:
                    raise BinPatchError(f"basedata mismatch at XDFPATCH entry #{idx_i + 1} (0x{h.offset:X})")
                write_val = h.after
            cur = bytes(out[h.offset:end])
            out[h.offset:end] = write_val
            changed += sum(1 for a, b in zip(cur, write_val) if a != b)
        return bytes(out), changed, warnings

    if reverse:
        raise BinPatchError(f"{patch.fmt.upper()} patches carry no pre-image bytes and cannot be reversed; use gob-json or xdf-patch.")
    warnings.insert(
        0,
        f"{patch.fmt.upper()} contains NO embedded source/target SHA-256 verification; confirm the exact base ROM before applying.",
    )
    out = bytearray(source)
    for h in patch.hunks:
        end = h.offset + len(h.after)
        if end > MAX_BIN_BYTES:
            raise BinPatchError(f"Patch writes past {MAX_BIN_BYTES // (1024 * 1024)} MiB safety limit")
        if end > len(out):
            out.extend(b"\x00" * (end - len(out)))
        out[h.offset : end] = h.after
    if patch.truncate_size is not None and patch.truncate_size < len(out):
        del out[patch.truncate_size :]
    result = bytes(out)
    common = min(len(source), len(result))
    changed = sum(1 for i in range(common) if source[i] != result[i]) + abs(len(result) - len(source))
    return result, changed, warnings


def create_bin_patch(
    source_path: str,
    target_path: str,
    *,
    fmt: str = "gob-json",
    note: str = "",
    output_path: str | None = None,
    force: bool = False,
    tag: str = "patch",
) -> dict[str, Any]:
    """Create a ``gob-json``, ``ips``, or ``ips32`` patch between two local binaries."""
    abs_src = _require_abs_path(source_path, "path")
    abs_dst = _require_abs_path(target_path, "other_path")
    src = _read_regular_bytes(Path(abs_src), limit=MAX_BIN_BYTES, label="source binary")
    dst = _read_regular_bytes(Path(abs_dst), limit=MAX_BIN_BYTES, label="target binary")
    fmt_norm = str(fmt or "gob-json").strip().lower()
    if fmt_norm == "gob-json":
        patch_bytes = encode_gob_json(src, dst, note=note)
        ext = ".gobpatch.json"
    elif fmt_norm == "ips":
        patch_bytes = encode_ips(src, dst, ips32=False)
        ext = ".ips"
    elif fmt_norm == "ips32":
        patch_bytes = encode_ips(src, dst, ips32=True)
        ext = ".ips32"
    elif fmt_norm == "xdf-patch":
        patch_bytes = encode_xdf_patch(src, dst, title=tag or "Binary patch", description=note)
        ext = ".patch.xdf"
    elif fmt_norm == "bps":
        patch_bytes = encode_bps(src, dst, metadata=note)
        ext = ".bps"
    else:
        raise BinPatchError("format must be 'gob-json', 'ips', 'ips32', 'bps', or 'xdf-patch'")

    parsed = parse_patch(patch_bytes)
    safe = _safe_tag(tag or Path(abs_src).stem)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    if output_path is not None:
        out_p = Path(_require_abs_path(output_path, "output_path"))
        out_p.parent.mkdir(parents=True, exist_ok=True)
        _write_output(out_p, patch_bytes, force=force)
    else:
        out_dir = resources.data_root() / "research" / RESEARCH_SUBDIR
        out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        out_p = out_dir / f"{safe}-{stamp}-{secrets.token_hex(4)}{ext}"
        _write_exclusive(out_p, patch_bytes)

    return {
        "writes_file": True,
        "format": fmt_norm,
        "source_path": abs_src,
        "source_sha256": hashlib.sha256(src).hexdigest(),
        "source_bytes": len(src),
        "target_path": abs_dst,
        "target_sha256": hashlib.sha256(dst).hexdigest(),
        "target_bytes": len(dst),
        "patch_path": str(out_p),
        "patch_sha256": hashlib.sha256(patch_bytes).hexdigest(),
        "patch_bytes": len(patch_bytes),
        "hunk_count": len(parsed.hunks),
        "patched_bytes": sum(len(h.after) for h in parsed.hunks),
        "reversible": fmt_norm in ("gob-json", "xdf-patch"),
        "flash_ready": False,
        "hardware_tested": False,
    }


def inspect_bin_patch(
    patch_path: str,
    *,
    patch_index: int | None = None,
    patch_name: str | None = None,
) -> dict[str, Any]:
    """Read-only inspection of a local ``gob-json``, ``ips``, ``ips32``, or ``xdf-patch`` file."""
    abs_p = _require_abs_path(patch_path, "patch_path")
    raw = _read_regular_bytes(Path(abs_p), limit=MAX_BIN_BYTES, label="patch")
    parsed = parse_patch(raw, patch_index=patch_index, patch_name=patch_name, allow_multi_inspect=True)
    min_off = min((h.offset for h in parsed.hunks), default=None)
    max_end = max((h.offset + len(h.after) for h in parsed.hunks), default=None)
    return {
        "writes_file": False,
        "patch_path": abs_p,
        "patch_sha256": hashlib.sha256(raw).hexdigest(),
        "patch_bytes": len(raw),
        "format": parsed.fmt,
        "reversible": parsed.fmt == "gob-json" or (parsed.fmt == "xdf-patch" and bool(parsed.hunks) and all(h.before is not None for h in parsed.hunks)),
        "has_sha256_pins": parsed.fmt == "gob-json",
        "has_crc32_pins": parsed.fmt == "bps",
        **({"source_crc32": parsed.source_crc32, "target_crc32": parsed.target_crc32} if parsed.fmt == "bps" else {}),
        "source_size": parsed.source_size,
        "target_size": parsed.target_size,
        "source_sha256": parsed.source_sha256,
        "target_sha256": parsed.target_sha256,
        "truncate_size": parsed.truncate_size,
        "note": parsed.note,
        "hunk_count": len(parsed.hunks),
        "rle_hunk_count": sum(1 for h in parsed.hunks if h.is_rle),
        "patched_bytes": sum(len(h.after) for h in parsed.hunks),
        "min_offset": f"0x{min_off:X}" if min_off is not None else None,
        "max_end": f"0x{max_end:X}" if max_end is not None else None,
        "hunks": [
            {
                "offset": f"0x{h.offset:X}",
                "length": len(h.after),
                "is_rle": h.is_rle,
                "before_preview": h.before[:16].hex() if h.before is not None else None,
                "after_preview": h.after[:16].hex(),
            }
            for h in parsed.hunks[:64]
        ],
        "truncated": len(parsed.hunks) > 64,
        **({"selected_patch": parsed.selected_patch} if parsed.selected_patch is not None else {}),
        **({"available_patches": list(parsed.available_patches)} if parsed.available_patches else {}),
        "flash_ready": False,
        "hardware_tested": False,
    }


def preview_apply_bin_patch(
    source_path: str,
    patch_path: str,
    *,
    reverse: bool = False,
    patch_index: int | None = None,
    patch_name: str | None = None,
) -> dict[str, Any]:
    """Dry-run applying a patch in memory and return source/output SHA-256 digests."""
    abs_src = _require_abs_path(source_path, "path")
    abs_p = _require_abs_path(patch_path, "patch_path")
    src = _read_regular_bytes(Path(abs_src), limit=MAX_BIN_BYTES, label="source binary")
    raw_p = _read_regular_bytes(Path(abs_p), limit=MAX_BIN_BYTES, label="patch")
    parsed = parse_patch(raw_p, patch_index=patch_index, patch_name=patch_name)
    result, changed, warnings = apply_patch_bytes(src, parsed, reverse=bool(reverse))
    return {
        "writes_file": False,
        "format": parsed.fmt,
        "reverse": bool(reverse),
        "source_path": abs_src,
        "source_sha256": hashlib.sha256(src).hexdigest(),
        "source_bytes": len(src),
        "patch_path": abs_p,
        "patch_sha256": hashlib.sha256(raw_p).hexdigest(),
        "output_sha256": hashlib.sha256(result).hexdigest(),
        "output_bytes": len(result),
        "changed_bytes": changed,
        "confirm_phrase_required": APPLY_CONFIRM_PHRASE,
        "warnings": warnings,
        "flash_ready": False,
        "hardware_tested": False,
    }


def apply_bin_patch(
    source_path: str,
    patch_path: str,
    *,
    expected_source_sha256: str | None = None,
    expected_output_sha256: str | None = None,
    confirm: str | None = None,
    reverse: bool = False,
    patch_index: int | None = None,
    patch_name: str | None = None,
    output_path: str | None = None,
    force: bool = False,
    tag: str = "patched",
) -> dict[str, Any]:
    """Apply a patch to a local binary and write a new research copy."""
    if str(confirm or "").strip() != APPLY_CONFIRM_PHRASE:
        raise BinPatchError(f"Confirmation phrase required: set confirm={APPLY_CONFIRM_PHRASE!r}")
    abs_src = _require_abs_path(source_path, "path")
    abs_p = _require_abs_path(patch_path, "patch_path")
    src = _read_regular_bytes(Path(abs_src), limit=MAX_BIN_BYTES, label="source binary")
    raw_p = _read_regular_bytes(Path(abs_p), limit=MAX_BIN_BYTES, label="patch")
    src_sha = hashlib.sha256(src).hexdigest()
    if not expected_source_sha256 or str(expected_source_sha256).strip().lower() != src_sha:
        raise BinPatchError("expected_source_sha256 is required and must match the previewed source image")
    parsed = parse_patch(raw_p, patch_index=patch_index, patch_name=patch_name)
    result, changed, warnings = apply_patch_bytes(src, parsed, reverse=bool(reverse))
    out_sha = hashlib.sha256(result).hexdigest()
    if not expected_output_sha256 or str(expected_output_sha256).strip().lower() != out_sha:
        raise BinPatchError("expected_output_sha256 is required and must match the previewed output image")

    safe = _safe_tag(tag or Path(abs_src).stem)
    stamp = time.strftime("%Y%m%d-%H%M%S", time.gmtime())
    if output_path is not None:
        dst = Path(_require_abs_path(output_path, "output_path"))
        if dst.resolve() == Path(abs_src).resolve():
            raise BinPatchError("output_path must not overwrite the source binary")
        dst.parent.mkdir(parents=True, exist_ok=True)
        _write_output(dst, result, force=force)
    else:
        out_dir = resources.data_root() / "research" / RESEARCH_SUBDIR
        out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        suffix = Path(abs_src).suffix or ".bin"
        dst = out_dir / f"{safe}-{stamp}-{secrets.token_hex(4)}{suffix}"
        _write_exclusive(dst, result)

    return {
        "writes_file": True,
        "format": parsed.fmt,
        "reverse": bool(reverse),
        "source_path": abs_src,
        "source_sha256": src_sha,
        "patch_path": abs_p,
        "patch_sha256": hashlib.sha256(raw_p).hexdigest(),
        "output_path": str(dst),
        "output_sha256": out_sha,
        "output_bytes": len(result),
        "changed_bytes": changed,
        "warnings": warnings,
        "flash_ready": False,
        "hardware_tested": False,
    }
