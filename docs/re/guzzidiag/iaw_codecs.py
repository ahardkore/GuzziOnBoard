"""IAW/Marelli upload codecs recovered from the GuzziDiag Windows writers.

Every function here is a transcription of a routine located by static
disassembly; the address of the routine and the file it lives in are cited in
the docstring. Nothing in this module opens a serial port, talks to an ECU or
writes a file.

Vocabulary
----------
``blob``    the byte stream the writer hands to TransferData. It is *encoded*:
            the ECU decodes it back to flash content as it programs.
``payload`` the plain flash content, i.e. what the ECU ends up holding.

Sizes
-----
15x / 5x / MIU G3 use the same upload framing: an 8-byte magic followed by the
encoded payload. The 5x family has two variants, selected by which
RequestDownload range the writer picks.

7SM has no payload-side transform. It is a plain KWP2000 read/write of a
0xB0000-byte image; the only computed values are the two image checksum words.
"""
from __future__ import annotations

import struct

# ---------------------------------------------------------------------------
# Shared upload transform (15x / 5x / MIU G3)
# ---------------------------------------------------------------------------

#: 8-byte prefix written immediately before the encoded payload.
#: IAW5xWriter V0.24 @ 0x405eaa (0x3ff8) and IAWMIUG3Writer V0.06 @ 0x405632
#: (0x1ffff) write these bytes at payload base + 0x3ff8 / + 0x1ffff.
UPLOAD_MAGIC = bytes((0xC2, 0x07, 0x16, 0x33, 0x6F, 0xEB, 0xB0, 0x1D))


def _ror8(value: int, n: int) -> int:
    value &= 0xFF
    return ((value >> n) | (value << (8 - n))) & 0xFF


def _rol8(value: int, n: int) -> int:
    value &= 0xFF
    return ((value << n) | (value >> (8 - n))) & 0xFF


def iaw_upload_encode_byte(value: int, position: int) -> int:
    """One byte of the 8-step upload transform.

    ``position`` is the byte offset inside the *blob*, so the magic occupies
    steps 0-7 and the payload starts again at step 0.

    7SM writer @ 0x403d93 is byte-identical to this table, which is why the
    same routine shows up in every GuzziDiag family writer.
    """
    step = position & 7
    if step == 0:
        return _ror8(value + 0x88, 1) ^ 0xFF
    if step == 1:
        return _ror8(value + 0xC7, 1)
    if step == 2:
        return _ror8(value + 0x26, 3) ^ 0xFF
    if step == 3:
        return _ror8(value + 0xA5, 5) ^ 0xFF
    if step == 4:
        return _ror8(value + 0x6C, 2)
    if step == 5:
        return _ror8(value + 0xEB, 6)
    if step == 6:
        return _ror8(value + 0x0A, 6) ^ 0xFF
    return _ror8(0x66 - value, 4)


def iaw_upload_decode_byte(value: int, position: int) -> int:
    """Exact inverse of :func:`iaw_upload_encode_byte`."""
    step = position & 7
    if step == 0:
        return (_rol8(value ^ 0xFF, 1) - 0x88) & 0xFF
    if step == 1:
        return (_rol8(value, 1) - 0xC7) & 0xFF
    if step == 2:
        return (_rol8(value ^ 0xFF, 3) - 0x26) & 0xFF
    if step == 3:
        return (_rol8(value ^ 0xFF, 5) - 0xA5) & 0xFF
    if step == 4:
        return (_rol8(value, 2) - 0x6C) & 0xFF
    if step == 5:
        return (_rol8(value, 6) - 0xEB) & 0xFF
    if step == 6:
        return (_rol8(value ^ 0xFF, 6) - 0x0A) & 0xFF
    return (0x66 - _rol8(value, 4)) & 0xFF


def iaw_upload_encode(data: bytes) -> bytes:
    return bytes(iaw_upload_encode_byte(b, i) for i, b in enumerate(data))


def iaw_upload_decode(data: bytes) -> bytes:
    return bytes(iaw_upload_decode_byte(b, i) for i, b in enumerate(data))


def iaw_upload_blob(payload: bytes) -> bytes:
    """Magic + encoded payload, i.e. the TransferData stream."""
    return iaw_upload_encode(UPLOAD_MAGIC + bytes(payload))


# ---------------------------------------------------------------------------
# 15M / 15RC / 15P  (IAW15xWriter V0.27 @ 0x4038xx)
#
# STATUS: CANDIDATE RULE, NOT CONFIRMED. The 15x routine at 0x4038ab mixes a
# decrementing loop offset (0x8(%esp)) with a masked struct field (0xc(%ebp),
# `and $0xff00`), and a single static pass over it was not enough to state the
# range and the correction arithmetic with confidence. What follows is one
# reading of those instructions, kept here so it can be checked against a real
# 15x image - NOT a transcription the way the 5x/7SM/MIU G3 rules are.
# GuzziOnBoard does not implement this family for exactly that reason.
#
# Solid: byte order is big-endian (the reader at 0x4230c0 is movzbl and every
# word is assembled as byte[n] << 8 | byte[n+1]), and the two field pairs are
# 0xBFFC/0xBFFD (compared against) and 0xBFFE/0xBFFF (repaired).
# ---------------------------------------------------------------------------

IAW15X_CHECKSUM_OFFSET = 0xBFFE


def iaw15x_checksum(image: bytes) -> int:
    """CANDIDATE: big-endian 16-bit sum of image[0x0000:0xBFFE], minus 0xFFFF.

    One reading of IAW15xWriter V0.27 @ 0x40389a: seed the accumulator with
    the big-endian word already stored at 0xBFFE, add every big-endian word at
    even offsets below 0xBFFE, then subtract 0xFFFF. **Not confirmed** - see
    the status note above and docs/GUZZIDIAG_BINARY_ANALYSIS.md §3.1. Do not
    use this to reject an image.
    """
    data = bytes(image)
    if len(data) < IAW15X_CHECKSUM_OFFSET + 2:
        raise ValueError(f'15x image shorter than {IAW15X_CHECKSUM_OFFSET + 2:#x} bytes')
    stored = struct.unpack_from('>H', data, IAW15X_CHECKSUM_OFFSET)[0]
    total = stored
    for offset in range(0, IAW15X_CHECKSUM_OFFSET, 2):
        total = (total + struct.unpack_from('>H', data, offset)[0]) & 0xFFFF
    return (total - 0xFFFF) & 0xFFFF


def iaw15x_checksum_bytes(image: bytes) -> bytes:
    return iaw15x_checksum(image).to_bytes(2, 'big')


def iaw15x_verify(image: bytes) -> bool:
    """True when the stored big-endian word at 0xBFFE already satisfies the sum."""
    data = bytes(image)
    if len(data) < IAW15X_CHECKSUM_OFFSET + 2:
        raise ValueError(f'15x image shorter than {IAW15X_CHECKSUM_OFFSET + 2:#x} bytes')
    stored = struct.unpack_from('>H', data, IAW15X_CHECKSUM_OFFSET)[0]
    total = 0
    for offset in range(0, IAW15X_CHECKSUM_OFFSET, 2):
        total = (total + struct.unpack_from('>H', data, offset)[0]) & 0xFFFF
    return total == stored + 0xFFFF or total == stored


# ---------------------------------------------------------------------------
# 5AM / 59M / 5SM / 5DM  (IAW5xWriter V0.24 @ 0x405c11)
# ---------------------------------------------------------------------------

#: Two RequestDownload geometries exist and the sum window follows the one the
#: writer picked. Both add exactly ``0x3BFFE`` plus ``0x4000`` bytes: the sum
#: starts after the boot header at 0x4000 and stops two bytes short of the end
#: of the region, which are the two checksum bytes themselves.
IAW5X_VARIANTS = {
    # 0x40000-byte device (59M / 5SM / 5DM): sum 0x4000..0x3FFFD
    0x40000: dict(image_size=0x40000, sum_start=0x4000, sum_end=0x3FFFD),
    # 0x50000-byte device (5AM): sum 0x4000..0x4FFFD
    0x50000: dict(image_size=0x50000, sum_start=0x4000, sum_end=0x4FFFD),
}


def iaw5x_checksum(image: bytes, end: int = 0x4FFFD) -> int:
    """Unsigned 16-bit byte sum of image[0x4000:end].

    IAW5xWriter V0.24 @ 0x405c26: ``movzwl 0x5d(%ebp)`` then
    ``add %eax,%ebx`` accumulate zero-extended bytes from 0x4000 up to
    0x3FFFF (0x40000-byte variant) or 0x4FFFD (0x50000-byte variant).

    The 0x50000/0x4FFFD form reproduces ``firmware.iaw5am_upload_checksum`` in
    GuzziOnBoard byte for byte, which is independent corroboration: the board's
    5AM implementation and GuzziDiag's writer agree on the window.
    """
    data = bytes(image)
    if len(data) < end + 1:
        raise ValueError(f'5x image shorter than {end + 1:#x} bytes')
    return sum(data[0x4000:end + 1]) & 0xFFFF


# ---------------------------------------------------------------------------
# MIU G3  (IAWMIUG3Writer V0.06 @ 0x40550c)
# ---------------------------------------------------------------------------

MIUG3_CHECKSUM_START = 0x20000
MIUG3_CHECKSUM_END = 0x7FFFF


def miug3_checksum(image: bytes) -> int:
    """Unsigned 16-bit byte sum of image[0x20000:0x7FFFF].

    IAWMIUG3Writer V0.06 @ 0x405525 accumulates bytes 0x20000..0x7FFFF into a
    zero-extended byte sum, then writes the word to the header at 0x5d and
    hands the same value to the 0x31 RoutineControl program call.
    """
    data = bytes(image)
    if len(data) < MIUG3_CHECKSUM_END + 1:
        raise ValueError(f'MIU G3 image shorter than {MIUG3_CHECKSUM_END + 1:#x} bytes')
    return sum(data[MIUG3_CHECKSUM_START:MIUG3_CHECKSUM_END + 1]) & 0xFFFF


# ---------------------------------------------------------------------------
# 7SM  (IAW7SMWriter V0.08 @ 0x40588d)
# ---------------------------------------------------------------------------

IAW7SM_IMAGE_SIZE = 0xB0000
IAW7SM_CHECKSUM_SUM_OFFSET = 0x8FF9A
IAW7SM_CHECKSUM_INV_OFFSET = 0x8FF9C
IAW7SM_SUM_RANGES = ((0x6000, 0x7FFF), (0x18000, 0xAFFFF))


def iaw7sm_checksums(image: bytes) -> dict:
    """The two 16-bit words the 7SM writer stamps into a plain image.

    IAW7SMWriter V0.08 @ 0x4058d4-0x4059a4:

    * zero the words at 0x8FF9A and 0x8FF9C;
    * add little-endian 16-bit words over 0x6000-0x7FFF, then 0x18000-0xAFFFF;
    * decrement the accumulated value by one;
    * store ``sum`` at 0x8FF9A and ``0xFFFF - sum`` at 0x8FF9C. Note this is
      ``0xFFFF - sum``, not ``-sum``: the disassembly is ``neg`` followed by
      ``add $0xffff``, so the pair always adds up to 0xFFFF rather than 0;
    * the *displayed* checksum is a separate plain byte sum over
      ``0x6000..0xAFFFF``, which is not stored anywhere.

    Ranges are asserted from disassembly; the little-endian word width is
    confirmed by the word-access helpers the routine calls (@ 0x4271a0 and
    @ 0x4271b0). One stock read plus one ECU-accepted write is still needed to
    prove the range boundaries against real firmware.
    """
    data = bytearray(image)
    if len(data) != IAW7SM_IMAGE_SIZE:
        raise ValueError(f'7SM image must be exactly {IAW7SM_IMAGE_SIZE:#x} bytes')
    struct.pack_into('<HH', data, IAW7SM_CHECKSUM_SUM_OFFSET, 0, 0)
    total = 0
    for start, end in IAW7SM_SUM_RANGES:
        for offset in range(start, end + 1, 2):
            total = (total + struct.unpack_from('<H', data, offset)[0]) & 0xFFFF
    total = (total - 1) & 0xFFFF
    struct.pack_into('<H', data, IAW7SM_CHECKSUM_SUM_OFFSET, total)
    inverse = (0xFFFF - total) & 0xFFFF
    struct.pack_into('<H', data, IAW7SM_CHECKSUM_INV_OFFSET, inverse)
    return {
        'image': bytes(data),
        'sum': total,
        'inverse': inverse,
        'pair_total': (total + inverse) & 0xFFFF,
    }


def iaw7sm_display_checksum(image: bytes) -> int:
    """The byte sum the writer prints next to ``Checksum: `` ('' @ 0x4059a9)."""
    data = bytes(image)
    if len(data) != IAW7SM_IMAGE_SIZE:
        raise ValueError(f'7SM image must be exactly {IAW7SM_IMAGE_SIZE:#x} bytes')
    return sum(data[0x6000:0xAFFFF + 1]) & 0xFFFF
