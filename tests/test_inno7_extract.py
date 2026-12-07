"""Tests for the Inno Setup 7.x extractor.

The extractor exists because the two TunerPro 6.0.540 installers are Inno Setup
7.0.0.3, which innoextract cannot read, and the files inside them are the
evidence base for the checksum findings. A tool that silently mis-decodes a
block or a relative CALL would hand back a plausible DLL with a wrong body, so
the three fragile steps - block framing, LZMA1 framing, the x86 CALL transform -
are each tested here against inputs built by hand from the format description.

The real installers are exercised by the extraction run recorded in
``_reference/EXE-RE-REPORT.md``; these tests are the part that runs without the
~21 MB binaries present.
"""
from __future__ import annotations

import lzma
import struct
import zlib

import pytest

from scripts import extract_inno7_installer as inno7

BLOCK = 4100  # 4-byte CRC + 4096 data, per Compression.Base.pas


def _framed(payload: bytes) -> bytes:
    """Split ``payload`` into the 4 KiB chunks a block body is made of."""
    out = bytearray()
    for off in range(0, len(payload), 4096):
        piece = payload[off : off + 4096]
        out += struct.pack("<I", zlib.crc32(piece) & 0xFFFFFFFF)
        out += piece
    return bytes(out)


def _block(payload: bytes, *, compressed: bool) -> bytes:
    body = _framed(payload)
    header = struct.pack("<qB", len(body), compressed)
    return struct.pack("<I", zlib.crc32(header) & 0xFFFFFFFF) + header + body


def _lzma1(payload: bytes, dict_size: int = 1 << 16) -> bytes:
    filters = [
        {"id": lzma.FILTER_LZMA1, "dict_size": dict_size, "lc": 3, "lp": 0, "pb": 2}
    ]
    raw = lzma.compress(payload, format=lzma.FORMAT_RAW, filters=filters)
    misc = 3 + 9 * (0 + 5 * 2)  # lc=3, lp=0, pb=2 packed per Compression.Base
    return bytes([misc]) + struct.pack("<I", dict_size) + raw


def test_parse_block_reads_an_uncompressed_block():
    payload = bytes(range(256)) * 40  # two chunks and a part-full third
    raw, end = inno7.parse_block(_block(payload, compressed=False), 0)
    assert raw == payload
    assert end == len(_block(payload, compressed=False))


def test_parse_block_decompresses_an_lzma1_block():
    payload = b"Inno Setup Setup Data (7.0.0.3)" + bytes(5000)
    blob = _block(_lzma1(payload), compressed=True)
    raw, end = inno7.parse_block(blob, 0)
    assert raw == payload
    assert end == len(blob)


def test_parse_block_parses_at_an_offset():
    tail = _block(b"second", compressed=False)
    blob = b"prefix!" + tail
    raw, end = inno7.parse_block(blob, len(b"prefix!"))
    assert raw == b"second"
    assert end == len(blob)


def test_parse_block_rejects_a_corrupt_chunk():
    blob = bytearray(_block(b"0123456789", compressed=False))
    blob[20] ^= 0xFF
    with pytest.raises(ValueError, match="chunk CRC mismatch"):
        inno7.parse_block(bytes(blob), 0)


def test_parse_block_rejects_a_corrupt_header():
    blob = bytearray(_block(b"0123456789", compressed=False))
    blob[0] ^= 0xFF
    with pytest.raises(ValueError, match="header CRC mismatch"):
        inno7.parse_block(bytes(blob), 0)


def test_decode_calls_leaves_other_bytes_alone():
    buf = b"\x90" * 64 + b"\xE8\x11\x22\x33\x44" + b"\x90" * 8
    # 0x44 is neither 0x00 nor 0xFF, so the two-byte test rejects it.
    assert inno7.decode_calls(buf) == buf
    assert inno7.decode_calls(bytes(bytearray(b"\x00" * 1024))) == bytes(1024)


def test_decode_calls_rewrites_a_relative_call_using_the_block_offset():
    """Hand-computed from the decoder's own arithmetic.

    Opcode at 0, displacement at index 1, so ``addr = (0 + 1 + 4) and $FFFFFF``
    = 5. Stored 0x00000010 becomes 0x10 - 5 = 0x0B; bit 23 is clear, so the
    fourth byte keeps its 0x00.
    """
    assert inno7.decode_calls(b"\xE8\x10\x00\x00\x00") == b"\xE8\x0B\x00\x00\x00"


def test_decode_calls_encodes_against_each_blocks_own_address():
    """A block 0x100000 bytes in gives addr 0x100005 and a flipped high byte.

    0x10 - 0x100005 = 0xFFF0000B; bit 23 is set, so the fourth byte (0x00)
    becomes 0xFF and the low three bytes are 0B 00 F0.
    """
    buf = bytearray(b"\x90" * 0x100000 + b"\xE8\x10\x00\x00\x00")
    out = inno7.decode_calls(bytes(buf))
    assert out[-5:] == b"\xE8\x0B\x00\xF0\xFF"
    assert out[:0x100000] == b"\x90" * 0x100000


def test_decode_calls_works_one_64k_block_at_a_time():
    """The per-buffer address is what makes the block size part of the format.

    ``DecompressFile`` calls the transform once per 64 KiB buffer with that
    buffer's offset, so the same five bytes decode differently at 0 and at
    0x10000 - and a displacement running past the buffer end is not examined at
    all, because the loop stops four bytes short of the buffer.
    """
    # (the 0xFFFC case below is the one that is genuinely too close to the end)
    call = b"\xE8\x10\x00\x00\x00"
    at_zero = inno7.decode_calls(call + b"\x90" * 70000)[:5]
    at_64k = inno7.decode_calls(b"\x90" * 0x10000 + call)[-5:]
    assert at_zero == b"\xE8\x0B\x00\x00\x00"
    assert at_64k != at_zero
    # Same bytes at the very end of a block: no room for four displacement
    # bytes before the loop's len-4 stop, so they are copied through.
    edge = inno7.decode_calls(b"\x90" * 0xFFFC + call)
    assert edge[-5:] == call


def test_extract_refuses_a_file_that_is_not_an_inno7_installer(tmp_path):
    fake = tmp_path / "setup.exe"
    fake.write_bytes(b"MZ" + b"\x00" * 512)
    with pytest.raises(SystemExit, match="not an Inno Setup 7"):
        inno7.extract(str(fake), str(tmp_path / "out"))


def test_main_without_arguments_explains_itself(capsys):
    assert inno7.main(["extract_inno7_installer.py"]) == 2
    assert "usage:" in capsys.readouterr().out


def test_the_recorded_payload_manifest_matches_the_installers():
    """The provenance file is the audit trail for every claim read from a DLL.

    It carries no payload - only names, sizes and SHA-256 values - so it can be
    committed while the installers stay out of the tree. If an installer is
    replaced, these numbers stop matching and the findings that cite the DLL
    have to be re-derived rather than silently inherited.
    """
    import json
    from pathlib import Path

    record = json.loads(
        (Path(__file__).resolve().parent.parent / "_reference" / "tunerpro-6.0.540-payload.json")
        .read_text(encoding="utf-8")
    )
    rt, free = record["installers"]
    assert rt["file"] == "SetupTunerProRT_v6_0_540.exe"
    assert rt["sha256"] == (
        "741b0a1c3a47e0417bfbb70f1e41c3b6daa47423767962c88a67d1a7e358fd62"
    )
    assert free["file"] == "SetupTunerProFree_v6_0_540.exe"
    assert free["sha256"] == (
        "de1d9a49873d25ec171092578bafc6d790e584c604afb132f786987b1b980fa5"
    )
    for entry in (rt, free):
        assert entry["setup_data_version"] == "Inno Setup Setup Data (7.0.0.3)"
        assert entry["extracted"] == entry["verified"]
    assert (rt["extracted"], free["extracted"]) == (46, 29)

    comparison = record["comparison"]
    assert comparison["differing"] == [
        "TPChecksumPlugin.dll", "TunerPro.exe", "TunerProHelp.chm", "XDFEditor.dll",
    ]
    assert len(comparison["rt_only"]) == 17
    assert "ScannerProModule.dll" in comparison["rt_only"]
    # Every listed file must carry the hash the installer itself declares.
    for entry in (rt, free):
        for item in entry["files"]:
            assert item["sha_ok"] is True
            assert len(item["sha256"]) == 64
