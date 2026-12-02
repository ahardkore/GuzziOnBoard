"""Checks that pin the recovered GuzziDiag codecs to their disassembly facts.

Run with: python3 -m pytest docs/re/guzzidiag/test_iaw_codecs.py
"""
from __future__ import annotations

import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))

import iaw_codecs as c

# --- shared upload transform ------------------------------------------------


def test_transform_is_a_bijection_over_the_full_byte_range():
    data = bytes(range(256)) * 4
    assert c.iaw_upload_decode(c.iaw_upload_encode(data)) == data


def test_transform_step_table_matches_the_writer_immediates():
    # IAW5xWriter V0.24 @ 0x402b47..0x402d3c / 7SM writer @ 0x403d93:
    #   add 0x88 ror1 xorFF | add 0xC7 ror1 | add 0x26 ror3 xorFF |
    #   add 0xA5 ror5 xorFF | add 0x6C ror2 | add 0xEB ror6 |
    #   add 0x0A ror6 xorFF | (0x66 - v) ror4
    # step 0 at position 0 with value 0 -> ror8(0x88,1)^0xFF
    assert c.iaw_upload_encode_byte(0x00, 0) == (c._ror8(0x88, 1) ^ 0xFF)
    # step 7 is the negated-add case: ror8(0x66 - value, 4), no inversion
    assert c.iaw_upload_encode_byte(0x10, 7) == c._ror8(0x66 - 0x10, 4)


def test_magic_prefix_is_the_eight_bytes_both_writers_stamp():
    # IAW5xWriter @ 0x405eaa and IAWMIUG3Writer @ 0x405632.
    assert c.UPLOAD_MAGIC == bytes.fromhex('c20716336febb01d')


def test_blob_starts_with_the_encoded_magic_and_decodes_back_to_it():
    blob = c.iaw_upload_blob(b'\x00\x01\x02\x03')
    assert len(blob) == len(c.UPLOAD_MAGIC) + 4
    assert c.iaw_upload_decode(blob)[:8] == c.UPLOAD_MAGIC


# --- 15x (CANDIDATE rule; these pin one reading, not a verified algorithm) ---


def _iaw15x_image(stored: int, fill: int = 0) -> bytes:
    image = bytearray(b'\x00' * 0xC000)
    for offset in range(0, 0xBFFE, 2):
        image[offset:offset + 2] = struct.pack('>H', fill)
    image[0xBFFE:0xC000] = struct.pack('>H', stored)
    return bytes(image)


def test_iaw15x_candidate_sum_is_big_endian_words_over_the_low_region():
    # 0xBFFE bytes of big-endian 0x0001 words plus a zero stored word.
    image = _iaw15x_image(0, fill=1)
    words = 0xBFFE // 2
    assert c.iaw15x_checksum(image) == (words - 0xFFFF) & 0xFFFF


def test_iaw15x_candidate_writes_sum_minus_0xffff_using_the_stored_word_as_a_seed():
    image = _iaw15x_image(0x1234, fill=0)
    assert c.iaw15x_checksum(image) == (0x1234 - 0xFFFF) & 0xFFFF


def test_iaw15x_rejects_short_images():
    with pytest.raises(ValueError):
        c.iaw15x_checksum(b'\x00' * 0xBFFF)


# --- 5x --------------------------------------------------------------------


def test_iaw5x_sum_covers_the_declared_window_and_ignores_the_boot_header():
    image = bytearray(b'\x00' * 0x40000)
    image[0x0000:0x4000] = b'\xFF' * 0x4000   # boot area must not count
    image[0x4000:0x3FFFD + 1] = b'\x01' * (0x3FFFD - 0x4000 + 1)
    assert c.iaw5x_checksum(image, end=0x3FFFD) == (0x3FFFD - 0x4000 + 1) & 0xFFFF


def test_iaw5x_reserves_the_last_two_bytes_of_the_region():
    image = bytearray(b'\x00' * 0x40000)
    image[0x3FFFE:0x40000] = b'\xAA\xAA'
    assert c.iaw5x_checksum(image, end=0x3FFFD) == 0


def test_iaw5x_large_variant_extends_the_sum_window():
    image = bytearray(b'\x00' * 0x50000)
    image[0x4000:0x4FFFD + 1] = b'\x01' * (0x4FFFD - 0x4000 + 1)
    assert c.iaw5x_checksum(image, end=0x4FFFD) == (0x4FFFD - 0x4000 + 1) & 0xFFFF
    # 5AM's flash window is exactly the same number of bytes the board sums.
    assert c.IAW5X_VARIANTS[0x50000]['sum_end'] - c.IAW5X_VARIANTS[0x50000]['sum_start'] + 1 == 0x4BFFE
    with pytest.raises(ValueError):
        c.iaw5x_checksum(image, end=0x50000)   # one byte past the image


# --- MIU G3 ----------------------------------------------------------------


def test_miug3_sum_covers_0x20000_to_0x7ffff():
    image = bytearray(b'\x00' * 0x80000)
    image[0x20000:0x7FFFF + 1] = b'\x01' * (0x7FFFF - 0x20000 + 1)
    assert c.miug3_checksum(image) == (0x7FFFF - 0x20000 + 1) & 0xFFFF


# --- 7SM -------------------------------------------------------------------


def test_iaw7sm_stamps_a_complement_pair_that_sums_to_ffff():
    result = c.iaw7sm_checksums(bytes(0xB0000))
    assert result['pair_total'] == 0xFFFF
    # neg + 0xFFFF in the disassembly, i.e. 0xFFFF - sum rather than -sum.
    assert result['inverse'] == (0xFFFF - result['sum']) & 0xFFFF


def test_iaw7sm_sum_zeroes_the_checksum_words_before_accumulating():
    # A non-zero word planted in the checksum slots must not change the result.
    clean = bytearray(0xB0000)
    dirty = bytearray(clean)
    dirty[0x8FF9A:0x8FF9E] = b'\xFF\xFF\xFF\xFF'
    assert c.iaw7sm_checksums(clean)['sum'] == c.iaw7sm_checksums(dirty)['sum']


def test_iaw7sm_sum_only_reads_the_two_declared_ranges():
    base = c.iaw7sm_checksums(bytes(0xB0000))['sum']
    outside = bytearray(0xB0000)
    outside[0x100] = 0xFF                     # outside 0x6000..0xAFFFF
    assert c.iaw7sm_checksums(outside)['sum'] == base
    inside_low = bytearray(0xB0000)
    inside_low[0x6000] = 0x01
    assert c.iaw7sm_checksums(inside_low)['sum'] == (base + 1) & 0xFFFF


def test_iaw7sm_gap_between_the_ranges_does_not_count():
    # 0x8000-0x17FFF is skipped by the disassembly and must not affect the word sum,
    # while the *displayed* byte sum does cover it.
    gap = bytearray(0xB0000)
    gap[0x8000] = 0xFF
    clean = bytes(0xB0000)
    assert c.iaw7sm_checksums(gap)['sum'] == c.iaw7sm_checksums(clean)['sum']
    assert c.iaw7sm_display_checksum(gap) == c.iaw7sm_display_checksum(clean) + 0xFF


def test_iaw7sm_requires_the_exact_image_size():
    with pytest.raises(ValueError):
        c.iaw7sm_checksums(bytes(0xAFFFF))
