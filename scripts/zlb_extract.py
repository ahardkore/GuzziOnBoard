"""Multi-codec extractor for the `zlb\\x1a` installer container.

REA cannot open these installers itself (`extract-artifact` has no Inno reader and
no decompiler provider is configured here), so the container is unpacked in plain
Python and the resulting files are handed to `rea inspect-managed-*`.

Why this exists: the four vendor installers all begin their overlay with the same
four bytes `7a 6c 62 1a` (`zlb` + 0x1a), but they do **not** use the same codec
behind it, and the wrapper does not say which one it used:

    EcmSpy          raw bzip2        (BZh9...)
    TunerPro        raw zlib         (78da...)
    Rexxer EVO      raw LZMA1, lc=3 lp=0 pb=2, dict 64 KiB, payload at block+11

Two traps that ate a lot of time, both encoded below:

  * A magic-byte *count* proves nothing. Rexxer's overlay is 7.9999 bits/byte and
    contains 159 apparent zlib headers where randomness predicts 153. Counting
    magic bytes would have "found" a codec that is not there. Always try to
    actually decompress, and verify by entropy before concluding "encrypted".
  * LZMA members in these containers often carry no EndMark, so a one-shot
    `decompress()` raises even though the data is fine. Feed in slices and keep
    what came back before the exception.

Usage:
    python scripts/zlb_extract.py <installer.exe> <outdir>

Each recovered stream is written as `NNN_KIND.bin`; a JSON manifest records the
stored size, decoded size, offset, codec and SHA-256 of every stream.
"""
from __future__ import annotations

import bz2
import hashlib
import json
import lzma
import math
import sys
import zlib
from collections import Counter
from pathlib import Path

MAGIC = b"\x7a\x6c\x62\x1a"          # "zlb\x1a"
ZLIB_HINTS = (b"\x78\xda", b"\x78\x9c", b"\x78\x01", b"\x78\x5e")
LZMA_DICTS = (1 << 16, 1 << 18, 1 << 20, 1 << 22)
CHUNK = 4096


def entropy(buf: bytes) -> float:
    """Shannon entropy in bits/byte. ~8.0 means indistinguishable from random."""
    if not buf:
        return 0.0
    n = len(buf)
    return -sum(v / n * math.log2(v / n) for v in Counter(buf).values())


def classify(blob: bytes) -> str:
    if blob[:2] == b"MZ":
        return "PE"
    head = blob.lstrip()[:8]
    if head.startswith(b"<?xml"):
        return "XML"
    if blob[:2] in (b"IT", b"MS"):
        return "MSI"
    if blob[:4] == b"RIFF":
        return "WAV"
    sample = blob[:400]
    if sample and sum(32 <= c < 127 for c in sample) > len(sample) * 0.75:
        return "TEXT"
    return "BIN"


def decode_bzip2(buf: bytes) -> bytes | None:
    try:
        return bz2.BZ2Decompressor().decompress(buf, 64_000_000)
    except Exception:
        return None


def decode_zlib(buf: bytes) -> bytes | None:
    try:
        d = zlib.decompressobj()
        out = d.decompress(buf, 128_000_000)
        return out or None
    except Exception:
        return None


def _lzma_try(buf: bytes, dict_size: int) -> tuple[bytes, bool]:
    """Decode one raw LZMA1 member at a given dict size; report whether it ended cleanly.

    The dict size is NOT constant across a Rexxer container: small blocks use 64 KiB
    but several larger ones need 256 KiB. Choosing wrong does not fail loudly -- it
    silently truncates -- so every candidate must be tried and the clean one kept.
    """
    dec = lzma.LZMADecompressor(lzma.FORMAT_RAW, filters=[
        {"id": lzma.FILTER_LZMA1, "lc": 3, "lp": 0, "pb": 2, "dict_size": dict_size}])
    out, pos = b"", 0
    while pos < len(buf):
        try:
            out += dec.decompress(buf[pos:pos + CHUNK], 1 << 24)
        except lzma.LZMAError:
            break
        pos += CHUNK
        if dec.eof:
            break
    return out, dec.eof


def decode_lzma1(buf: bytes) -> bytes | None:
    """Best raw LZMA1 decode over the dict sizes these containers actually use.

    Preference order: a stream that reached its EndMark wins outright; otherwise the
    longest output wins. Never settle for the first dict size that returns bytes.
    """
    best: bytes | None = None
    for dict_size in LZMA_DICTS:
        out, eof = _lzma_try(buf, dict_size)
        if eof and out:
            return out
        if out and (best is None or len(out) > len(best)):
            best = out
    return best


def find_stream_offsets(data: bytes) -> list[int]:
    """Offsets where a block payload starts, per codec, in file order."""
    marks = []
    i = data.find(MAGIC)
    while i != -1:
        marks.append(i)
        i = data.find(MAGIC, i + 1)
    if marks:
        return marks
    # No zlb markers: fall back to codec magics (some builds omit the wrapper).
    hits = [m.start() for h in ZLIB_HINTS for m in _find_all(data, h)]
    hits += _find_all(data, b"BZh")
    return sorted(set(hits))


def _find_all(data: bytes, needle: bytes) -> list:
    out, i = [], data.find(needle)
    while i != -1:
        out.append(i)
        i = data.find(needle, i + 1)
    return out


def carve(path: Path, outdir: Path) -> dict:
    raw = path.read_bytes()
    outdir.mkdir(parents=True, exist_ok=True)

    # Locate the overlay via the PE header rather than guessing an offset.
    pe_off = int.from_bytes(raw[0x3C:0x40], "little")
    nsec = int.from_bytes(raw[pe_off + 6:pe_off + 8], "little")
    opt_size = int.from_bytes(raw[pe_off + 20:pe_off + 22], "little")
    sec_tab = pe_off + 24 + opt_size
    overlay = 0
    for k in range(nsec):
        s = sec_tab + k * 40
        size = int.from_bytes(raw[s + 16:s + 20], "little")
        ptr = int.from_bytes(raw[s + 20:s + 24], "little")
        overlay = max(overlay, ptr + size)

    data = raw[overlay:]
    offsets = find_stream_offsets(data)
    manifest = {"installer": path.name, "total_bytes": len(raw),
                "overlay_offset": overlay, "overlay_bytes": len(data),
                "overlay_entropy": round(entropy(data), 4),
                "codec": None, "streams": []}
    if not offsets:
        return manifest

    # Pick a codec by trying all three on the first block and keeping the winner.
    first = data[offsets[0]:offsets[1] if len(offsets) > 1 else len(data)]
    for name, fn in (("bzip2", decode_bzip2), ("zlib", decode_zlib),
                     ("lzma1", decode_lzma1)):
        # LZMA1 blocks begin at +11; bzip2/zlib sit right after the wrapper (+4).
        for skip in (4, 11, 0):
            blob = fn(first[skip:])
            if blob and len(blob) > 32:
                manifest["codec"] = name
                manifest["codec_skip"] = skip
                break
        if manifest["codec"]:
            break
    if not manifest["codec"]:
        return manifest

    decoder = {"bzip2": decode_bzip2, "zlib": decode_zlib,
               "lzma1": decode_lzma1}[manifest["codec"]]
    skip = manifest["codec_skip"]

    seen = {}
    for i, off in enumerate(offsets):
        end = offsets[i + 1] if i + 1 < len(offsets) else len(data)
        blob = decoder(data[off + skip:end])
        if not blob:
            manifest["streams"].append({"index": i, "offset": off, "status": "empty",
                                        "stored": end - off})
            continue
        digest = hashlib.sha256(blob).hexdigest()
        kind = classify(blob)
        rec = {"index": i, "offset": off, "stored": end - off,
               "decoded": len(blob), "kind": kind, "sha256": digest,
               "status": "ok"}
        if digest not in seen:
            out = outdir / f"{i:03d}_{kind}.bin"
            out.write_bytes(blob)
            seen[digest] = out.name
            rec["path"] = out.name
        else:
            rec["duplicate_of"] = seen[digest]
        manifest["streams"].append(rec)

    manifest["decoded_bytes"] = sum(s.get("decoded", 0) for s in manifest["streams"])
    manifest["unique_streams"] = len(seen)
    (outdir / "manifest.json").write_text(json.dumps(manifest, indent=1))
    return manifest


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 2
    m = carve(Path(argv[1]), Path(argv[2]))
    if not m.get("codec"):
        print(f"{m['installer']}: no decodable stream "
              f"(overlay {m['overlay_bytes']:,} B, entropy {m['overlay_entropy']})")
        return 1
    ok = [s for s in m["streams"] if s.get("status") == "ok"]
    print(f"{m['installer']}")
    print(f"  overlay  : {m['overlay_bytes']:,} B @0x{m['overlay_offset']:x}"
          f"  entropy {m['overlay_entropy']}")
    print(f"  codec    : {m['codec']} (payload at block+{m['codec_skip']})")
    print(f"  streams  : {len(ok)}/{len(m['streams'])} decoded, "
          f"{m.get('decoded_bytes', 0):,} B, {m.get('unique_streams', 0)} unique")
    for kind in sorted({s["kind"] for s in ok}):
        n = sum(1 for s in ok if s["kind"] == kind)
        print(f"    {kind:5} {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
