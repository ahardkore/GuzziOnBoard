"""ECU image checksum verification + opt-in, author-confirmed repair (offline research).

Source: NetworkDir/moto-ecu-checksum @ 0849357fbdee09779a8b1a910ee3cc29e03325e3
(MIT, LICENSES/Moto-ECU-checksum-MIT.txt; Round 16 in
docs/CAPTURE_SEARCH_2026-11-03.md plus Continental M3C PR #8).

POLICY: verify_* functions are read-only. The repair_* functions are
write-class and included ONLY because the upstream author confirms byte-identical
output vs. commercial flash tools / bench-tested images on the listed models.
They operate on local file images only; this module never communicates with an ECU.

Algorithms (13 families):
  - yamaha_mt:       whole-image 16-bit BE word sum must equal 0x5AA5 (1 MB)
                     or 0xE81F (896 KB); checksum word at end-8 after the
                     8-char software ID (byte end-12 == 'Y'), followed by 64 02.
                     The word itself is target MINUS the sum of every other
                     word, so it is NOT 0x5AA5 and must not be compared to it -
                     `stored` here is that stored word, `computed` is what it
                     should be, and `ok` compares those two.
  - honda_keihin:    one byte at end-8 makes the byte sum 0 mod 256 over the
                     whole image. Resolved in two steps: the two models with a
                     stated boundary (X-ADV 750, 512 KB, "MKH" -> whole image;
                     ADV350, 768 KB, "KN6" ID at end-0x80 -> 0x10000..end), then
                     the general Keihin rule for every other size - see
                     ``_honda_scope``. Cross-checked against 50 Honda factory
                     images spanning 25 part numbers, 48 KiB to 1 MiB.
  - bosch_mse6:      16-byte BE records [start][end][cs][~cs] found by
                     structure (cs ^ ~cs == 0xFFFFFFFF); cs = sum of 16-bit BE
                     words start..end inclusive mod 2^32. Self-invariant:
                     [cs][~cs] always contributes 0x1FFFE.
  - bosch_mse8:      256 KB cal block found by footer signature at block+0x3FFE0;
                     CRC-32 (zlib) of block[0..0x3FFF8) XOR 0xA18AFC77 stored
                     BE at block+0x3FFF8.
  - bosch_mg1:       blocks on 256 KB boundaries starting DEADBEEF, ending with
                     a 0x15C-byte 0x12345678 fill then BE CRC-32 (reflected,
                     poly 0xEDB88320, init 0xACC08E37, xorout 0xFFFFFFFF)
                     == zlib.crc32(block, 0x533F71C8) over block..fill end.
  - dellorto:        cal block at 0x80000 ("DellOrto 32bit Engine Management
                     System" signature); BE 16-bit one's complement of the byte
                     sum of 0x80000..0x921FD at 0x921FE.
  - qh250:           32 KB block at 0x0000 (starts AA AA, ends 55 54 AA 45);
                     BE 16-bit words 0x0000..0x7FEF sum to 0; checksum at 0x7FEE.
  - italjet_suzuki:  512 KB image; after the AA 55 CC 33 marker preceding the
                     12-char ASCII part number in 0x20000..end: LE 16-bit
                     checksum + complement; byte sum of 0x20000..end (value +
                     complement always adds 0x1FE).
  - continental_m3c: Continental (Siemens VDO) M3C on MC9S12X internal flash
                     (KTM / Husqvarna TPI two-strokes, e.g. TE300i 256 KB);
                     FF FF FF FF + BE16 CRC-16/MODBUS + BE16 count + count
                     banked [00 PP AAAA] start/end pairs on 16 KB PPAGE windows.
  - marelli_7sm:     Magneti Marelli IAW 7SM (Moto Guzzi V85 TT / V100, Aprilia
                     RSV4); LE 16-bit word sum over 0x6000..0x7FFF plus
                     0x18000..0xAFFFF, minus one, at 0x8FF9A, with 0xFFFF - sum
                     at 0x8FF9C.
  - marelli_5x:      Magneti Marelli IAW 5AM / 59M / 5SM / 5DM; byte sum of
                     0x4000..0x3FFFD (0x40000-byte device) or 0x4000..0x4FFFD
                     (0x50000-byte 5AM), sent in the program frame rather than
                     stored in a labelled field.
  - marelli_miug3:   Magneti Marelli MIU G3; byte sum of 0x20000..0x7FFFF, sent
                     in the program frame.
  - marelli_miu1:    Magneti Marelli MIU1 / MIU G1 (Piaggio / Vespa / Gilera
                     small-block); byte sum of 0x20000..0x4FFFD, sent in the
                     program frame. Same shape as MIU G3, different window.
  - marelli_15x:     Magneti Marelli IAW 15M / 15RC / 15P; big-endian 16-bit
                     word sum over [bound, 0x10000), where bound is the first
                     non-FF byte found in 0x1000..0x3FFF (stored as offset &
                     0xFF80, summed as bound & 0xFF00, 0x4000 when the window
                     is all FF), compared against the target word at 0xBFFC;
                     the correction word at 0xBFFE is rewritten on mismatch.
                     Recognised only in decoded form: the FA 00 cold jump
                     vector at 0xFFFE must be present.

The five marelli_* families are transcribed from disassembly of the closed
GuzziDiag writers that ship in vendor/guzzidiag/tools/ (IAW7SMWriter V0.08,
IAW5xWriter V0.24, IAWMIUG3Writer V0.06, IAW15xWriter V0.27, IAWMIUWriter
V0.01); the derivation,
every code address and the ranking of what is still unconfirmed are in
docs/GUZZIDIAG_BINARY_ANALYSIS.md. They are verify_* + repair_* on local file
images exactly like the families above: no transport, no ECU communication.
"""
from __future__ import annotations

import hashlib
import zlib

PROFILE = 'ecu_image_checksum_verify_only'


def _be16(b: bytes | bytearray, o: int) -> int:
    return (b[o] << 8) | b[o + 1]


def _le16(b: bytes | bytearray, o: int) -> int:
    return b[o] | (b[o + 1] << 8)


def _be32(b: bytes | bytearray, o: int) -> int:
    return int.from_bytes(b[o:o + 4], 'big')


_CRC16_MODBUS_TABLE: tuple[int, ...] | None = None


def _crc16_modbus(img: bytes | bytearray, ranges: list[tuple[int, int]]) -> int:
    global _CRC16_MODBUS_TABLE
    if _CRC16_MODBUS_TABLE is None:
        tbl = []
        for n in range(256):
            c = n
            for _ in range(8):
                c = ((c >> 1) ^ 0xA001) if (c & 1) else (c >> 1)
            tbl.append(c)
        _CRC16_MODBUS_TABLE = tuple(tbl)
    table = _CRC16_MODBUS_TABLE
    crc = 0xFFFF
    for start, end in ranges:
        for b in img[start:end + 1]:
            crc = (crc >> 8) ^ table[(crc ^ b) & 0xFF]
    return crc


def verify_yamaha_mt(img: bytes):
    """Whole-image BE16 word-sum target 0x5AA5 (1 MB) / 0xE81F (896 KB)."""
    img = bytes(img)
    targets = {0x100000: 0x5AA5, 0xE0000: 0xE81F}
    n = len(img)
    if n not in targets or n % 2:
        return None
    if not all(0x30 <= img[n - 16 + i] <= 0x39 or 0x41 <= img[n - 16 + i] <= 0x5A for i in range(8)):
        return None
    if img[n - 12] != 0x59 or img[n - 6] != 0x64 or img[n - 5] != 0x02:
        return None
    loc = n - 8
    target = targets[n]
    total = sum(_be16(img, i) for i in range(0, n, 2)) & 0xFFFF
    # The stored word is target - sum(every other word), so it is only equal to
    # the target when the rest of the image sums to zero.  Reporting the stored
    # word without the value it should have made every corrected image look
    # broken to anyone reading the fields, and `computed` is what the reference
    # implementation compares against.
    sum_without = sum(_be16(img, i) for i in range(0, n, 2) if i != loc) & 0xFFFF
    computed = (target - sum_without) & 0xFFFF
    stored = _be16(img, loc)
    return {'algorithm': 'yamaha_mt', 'target': target, 'word_sum': total,
            'stored': stored, 'computed': computed, 'checksum_offset': loc,
            'ok': stored == computed}


#: Honda Keihin image sizes that carry the modulo-256 tail byte, with the byte
#: sum scope each one uses.  Observed on Honda factory reads, not assumed: the
#: two entries with a stated boundary come from the X-ADV 750 / ADV350 write-ups,
#: and the rest are the sizes the same rule was verified on.
#:
#: A size alone is not an identity. 1 MiB is also a Denso calibration size - the
#: two Hayabusa images in this repository are exactly that - so a size shared
#: with other silicon needs its own evidence before the rule applies.  Getting
#: that wrong is not cosmetic: the repairer rewrites a byte at end-8, and on
#: those images end-8 is inside the calibration area, not a checksum field.
HONDA_IMAGE_SCOPES: dict[int, int] = {
    0x0C000: 0x00000,   # 48 KiB   CRF110F-class (KYK)
    0x10000: 0x00000,   # 64 KiB   MSX125 K26-B13 / C31
    0x20000: 0x00000,   # 128 KiB  K64 / KPP experimental reads
    0x40000: 0x00000,   # 256 KiB  every 38770-* calibration
    0x80000: 0x00000,   # 512 KiB  MKH / CBR1000RR MFL; also a Bosch MSE8 size
    0xC0000: 0x10000,   # 768 KiB  KN6 - boundary stated in the source
}

#: Sizes that other silicon in this tree also uses, so a size match alone must
#: not select the Honda rule: 256 KiB is a Bosch MSE8 block, 512 KiB is an MIU G3
#: device, and 1 MiB is a Denso calibration. An all-0xFF image of any of these
#: sizes also sums to zero trivially, which is how a blank file was being
#: certified before this check existed.
HONDA_IDENTITY_SIZES: frozenset[int] = frozenset({0x40000, 0x80000, 0x100000})

#: Identity bytes for a size shared with other silicon.
#:
#: ``MIKRTH`` is carried by all nine 1 MiB Honda calibrations this rule was
#: checked on (MKF, K64 x3, MGE x5) and by none of the three 1 MiB non-Honda
#: images in this repository, so it separates the two populations exactly on
#: that sample. A 38770-* part string next to it is accepted as a second form of
#: the same evidence. The rule itself looks like Keihin's rather than Honda's -
#: Keihin builds ECUs for other marques too - so an image is described by the
#: marker it carries rather than by a make claim the bytes do not support.
HONDA_ID_MARKERS: tuple[bytes, ...] = (b'MIKRTH',)
HONDA_PART_PREFIXES: tuple[bytes, ...] = (b'38770-', b'38770_')


def _honda_scope(img: bytes) -> tuple[int, str] | None:
    """Where a Honda Keihin byte sum starts, or ``None`` if this is not one.

    The arithmetic is the same at every size - one byte at end-8 makes the byte
    sum zero modulo 256 - so the only question is which images it applies to.
    Three tiers, narrowest first:

    * the two documented models keep their stated boundary and their own ID
      bytes (X-ADV ``MKH``, ADV350 ``KN6``);
    * a size nobody else in this tree uses is enough by itself (48 KiB to
      768 KiB, the 38770-* calibration sizes);
    * a size shared with another silicon family needs a 38770-* part string in
      the image before the rule is applied at all.

    An image that cannot be identified gets ``None`` rather than a verdict: on a
    file it cannot place, this module has no business rewriting end-8.
    """
    n = len(img)
    if n == 0x80000 and img.find(b'MKH') >= 0:      # X-ADV 750
        return 0x00000, 'X-ADV 750'
    if n == 0xC0000 and img[n - 0x80:n - 0x7D] == b'KN6':   # ADV350
        return 0x10000, 'ADV350'
    if n in HONDA_IDENTITY_SIZES:
        identified = _honda_identity(img)
        if identified is None:
            return None
        return HONDA_IMAGE_SCOPES.get(n, 0x00000), f'Honda Keihin ({identified})'
    if n in HONDA_IMAGE_SCOPES:
        return HONDA_IMAGE_SCOPES[n], 'Honda Keihin (general rule)'
    return None


def _honda_identity(img: bytes) -> str | None:
    """The marker that says this image is a Keihin calibration, or ``None``."""
    for marker in HONDA_ID_MARKERS:
        if marker in img:
            return marker.decode('ascii')
    for prefix in HONDA_PART_PREFIXES:
        where = img.find(prefix)
        while where >= 0:
            tail = img[where + 6:where + 12]
            if sum(1 for c in tail if 0x20 <= c < 0x7F) >= 3:
                return tail.decode('ascii', 'replace')
            where = img.find(prefix, where + 1)
    return None


def verify_honda_keihin(img: bytes):
    """Byte at end-8 makes the byte sum 0 mod 256 (scope resolved per size)."""
    img = bytes(img)
    scope = _honda_scope(img)
    if scope is None:
        return None
    start, name = scope
    n = len(img)
    s = sum(img[start:n]) & 0xFF
    return {'algorithm': 'honda_keihin', 'model': name, 'byte_sum_mod256': s,
            'scope_start': start, 'stored': img[n - 8], 'checksum_offset': n - 8,
            'ok': s == 0}


def verify_bosch_mse6(img: bytes, scan_start=0x140000, scan_end=0x140400):
    """Structurally-found [start][end][cs][~cs] records; cs = BE16 word sum of region."""
    img = bytes(img)
    records = []
    limit = min(scan_end, len(img) - 16)
    for off in range(scan_start, limit + 1, 2):
        cs, ncs = _be32(img, off + 8), _be32(img, off + 12)
        if cs ^ ncs != 0xFFFFFFFF:
            continue
        start, end = _be32(img, off), _be32(img, off + 4)
        if not (0 <= start < end < len(img) and end - start >= 0x1000):
            continue
        stop = end if (end - start) % 2 == 1 else min(end + 1, len(img) - 1)
        computed = sum(_be16(img, i) for i in range(start, stop, 2)) & 0xFFFFFFFF
        records.append({'algorithm': 'bosch_mse6', 'record_offset': off,
                        'start': start, 'end': end, 'stored': cs,
                        'computed': computed, 'ok': cs == computed})
    return records


def verify_bosch_mse8(img: bytes):
    """256 KB cal block via footer signature at block+0x3FFE0; CRC32 ^ 0xA18AFC77 at +0x3FFF8."""
    img = bytes(img)
    for base in range(0, len(img) - 0x40000 + 1, 0x40000):
        footer = img[base + 0x3FFE0:base + 0x40000]
        stored = _be32(img, base + 0x3FFF8)
        if stored == 0 and not any(footer):   # no signature and no CRC: not a cal block
            continue
        computed = (zlib.crc32(img[base:base + 0x3FFF8]) ^ 0xA18AFC77) & 0xFFFFFFFF
        return {'algorithm': 'bosch_mse8', 'block': base,
                'checksum_offset': base + 0x3FFF8, 'stored': stored,
                'computed': computed, 'ok': stored == computed}
    return None


def verify_bosch_mg1(img: bytes):
    """DEADBEEF blocks on 256 KB boundaries; custom-init CRC-32 == zlib.crc32(block, 0x533F71C8)."""
    img = bytes(img)
    records = []
    fill = b'\x12\x34\x56\x78' * 0x57
    for base in range(0, len(img) - 0x400, 0x40000):
        if img[base:base + 4] != b'\xDE\xAD\xBE\xEF':
            continue
        end = min(base + 0x40000 - 4, len(img) - 4)
        while end > base + 0x15C and img[end - 0x15C:end] != fill:
            end -= 2
        if end <= base + 0x15C or img[end - 0x15C:end] != fill:
            continue
        stored = _be32(img, end)
        computed = zlib.crc32(img[base:end], 0x533F71C8) & 0xFFFFFFFF
        records.append({'algorithm': 'bosch_mg1', 'block': base, 'crc_offset': end,
                        'stored': stored, 'computed': computed, 'ok': stored == computed})
    return records


def verify_dellorto(img: bytes):
    """BE16 one's complement of byte sum 0x80000..0x921FD at 0x921FE."""
    img = bytes(img)
    if len(img) < 0x92200 or b'DellOrto 32bit Engine Management System' not in img[0x80000:0x921FE]:
        return None
    s = sum(img[0x80000:0x921FE]) & 0xFFFF
    stored = _be16(img, 0x921FE)
    computed = (~s) & 0xFFFF
    return {'algorithm': 'dellorto', 'checksum_offset': 0x921FE,
            'stored': stored, 'computed': computed, 'ok': stored == computed}


def verify_qh250(img: bytes):
    """BE16 words 0x0000..0x7FEF sum to 0; checksum at 0x7FEE; block ends 55 54 AA 45."""
    img = bytes(img)
    if len(img) < 0x8000 or img[0:2] != b'\xAA\xAA' or img[0x7FFC:0x8000] != b'\x55\x54\xAA\x45':
        return None
    total = sum(_be16(img, i) for i in range(0, 0x7FF0, 2)) & 0xFFFF
    return {'algorithm': 'qh250', 'checksum_offset': 0x7FEE,
            'stored': _be16(img, 0x7FEE), 'word_sum': total, 'ok': total == 0}


def _find_italjet_suzuki_loc(img: bytes | bytearray) -> int:
    if len(img) != 0x80000:
        return -1
    mark = b'\xAA\x55\xCC\x33'
    pos = img.find(mark, 0x20000)
    while pos != -1:
        loc = pos + 16
        if (loc + 4 <= len(img)
                and all(0x20 <= img[i] <= 0x7E for i in range(pos + 4, loc))
                and (_le16(img, loc) ^ _le16(img, loc + 2)) == 0xFFFF):
            return loc
        pos = img.find(mark, pos + 1)
    return -1


def _compute_italjet_suzuki(img: bytes | bytearray, loc: int) -> int:
    # Value and its 16-bit complement always contribute 0x1FE to the byte sum.
    body = sum(img[0x20000:loc]) + sum(img[loc + 4:])
    return (0x1FE + body) & 0xFFFF


def verify_italjet_suzuki(img: bytes):
    """LE16 checksum + complement after the AA55CC33 marker + 12-char part number."""
    img = bytes(img)
    loc = _find_italjet_suzuki_loc(img)
    if loc < 0:
        return None
    stored = _le16(img, loc)
    computed = _compute_italjet_suzuki(img, loc)
    return {'algorithm': 'italjet_suzuki', 'checksum_offset': loc,
            'stored': stored, 'computed': computed,
            'byte_sum_tail': sum(img[0x20000:]) & 0xFFFF, 'ok': stored == computed}


def _m3c_to_offset(addr: int, size: int) -> int:
    page = (addr >> 16) & 0xFF
    win = addr & 0xFFFF
    if (addr >> 24) or page < 0xE0 or not (0x8000 <= win <= 0xBFFF):
        return -1
    pages = size // 0x4000
    return (page % pages) * 0x4000 + (win - 0x8000)


def _find_continental_m3c(img: bytes | bytearray) -> list[dict]:
    n = len(img)
    if n < 0x10000 or n > 0x100000 or (n % 0x4000) != 0 or (n & (n - 1)) != 0:
        return []
    descriptors: list[dict] = []
    for off in range(4, n - 11, 0x100):
        if img[off - 4:off] != b'\xFF\xFF\xFF\xFF':
            continue
        count = _be16(img, off + 2)
        if not (1 <= count <= 32) or off + 4 + count * 8 > n:
            continue
        ranges: list[tuple[int, int]] = []
        addrs: list[tuple[int, int]] = []
        valid = True
        for k in range(count):
            p = off + 4 + k * 8
            sa, ea = _be32(img, p), _be32(img, p + 4)
            s, e = _m3c_to_offset(sa, n), _m3c_to_offset(ea, n)
            if s < 0 or e < s or (sa >> 16) != (ea >> 16) or (s <= off + 1 and e >= off):
                valid = False
                break
            ranges.append((s, e))
            addrs.append((sa, ea))
        if valid:
            descriptors.append({'offset': off, 'ranges': ranges, 'addrs': addrs})
    # Real M3C reads hold multiple segment descriptors (boot/code/calibration).
    return descriptors if len(descriptors) >= 2 else []


def verify_continental_m3c(img: bytes):
    """Continental M3C (MC9S12X) FFFFFFFF-prefixed banked CRC-16/MODBUS descriptors."""
    img = bytes(img)
    descriptors = _find_continental_m3c(img)
    if not descriptors:
        return []
    records = []
    for d in descriptors:
        stored = _be16(img, d['offset'])
        computed = _crc16_modbus(img, d['ranges'])
        sa0, _ = d['addrs'][0]
        _, ea_last = d['addrs'][-1]
        label = (
            f"CRC-16 ({len(d['addrs'])} range(s) "
            f"{(sa0 >> 16) & 0xFF:02X}:{sa0 & 0xFFFF:04X}.."
            f"{(ea_last >> 16) & 0xFF:02X}:{ea_last & 0xFFFF:04X})"
        )
        records.append({
            'algorithm': 'continental_m3c',
            'label': label,
            'checksum_offset': d['offset'],
            'start': min(s for s, _ in d['ranges']),
            'end': max(e for _, e in d['ranges']),
            'stored': stored,
            'computed': computed,
            'ok': stored == computed,
        })
    return records


# ---- Magneti Marelli / GuzziDiag families ---------------------------------
#
# Transcribed from the closed GuzziDiag writers in vendor/guzzidiag/tools/.
# Derivation and code addresses: docs/GUZZIDIAG_BINARY_ANALYSIS.md.
#
# Standing caveat for all four: the algorithm is read out of the writer that
# flashes the ECU, which is stronger evidence than a single image - the writer
# computes the value the ECU ends up validating. It is still not the same as an
# ECU-accepted image: the range boundaries are asserted from `cmp` immediates
# and loop bounds (15x additionally from isolated instruction-level emulation
# of the writer's own bytes), and no stock read has confirmed them yet.

IAW7SM_IMAGE_SIZE = 0xB0000
IAW7SM_SUM_OFFSET = 0x8FF9A
IAW7SM_INV_OFFSET = 0x8FF9C
IAW7SM_SUM_RANGES = ((0x6000, 0x7FFF), (0x18000, 0xAFFFF))

#: Device size -> end of the byte-sum window. GuzziDiag picks the RequestDownload
#: geometry by device size and the sum window follows it; in both cases the sum
#: stops two bytes short of the region end (the checksum bytes themselves).
IAW5X_SUM_WINDOWS = {0x40000: 0x3FFFD, 0x50000: 0x4FFFD}
IAW5X_SUM_START = 0x4000

MIUG3_IMAGE_SIZE = 0x80000
MIUG3_SUM_START = 0x20000
MIUG3_SUM_END = 0x7FFFF

#: MIU1 (MIU G1) is the same shape as MIU G3 one generation earlier: the same
#: 0x20000 start and the same "stop two bytes short of the region end" rule,
#: over a 0x50000-byte device instead of 0x80000. IAWMIUWriter V0.01 picks the
#: device geometry as 0x50000 (@0x4055ef) and walks 0x20000..0x4FFFE
#: (@0x40599b..@0x4059d9, bound ``cmp $0x4fffe`` at @0x4059a5), so the summed
#: bytes are 0x20000..0x4FFFD - the two words at 0x4FFFE are the writer's
#: 0xFFFF stamp and the value it carries in the 31 01 frame (@0x4059db).
MIU1_IMAGE_SIZE = 0x50000
MIU1_SUM_START = 0x20000
MIU1_SUM_END = 0x4FFFD
#: The writer's own 16-byte upload header and its 0xC2 07 16 33 6F EB B0 1D
#: magic, which sits at 0x1FFF8 (@0x405a31..@0x405a5c).
MIU1_UPLOAD_MAGIC = bytes((0xC2, 0x07, 0x16, 0x33, 0x6F, 0xEB, 0xB0, 0x1D))
MIU1_UPLOAD_MAGIC_OFFSET = 0x1FFF8

#: 15x admission and geometry, all from IAW15xWriter V0.27's local file
#: routine (0x4036b3..0x403b35): the file must be exactly 0x10000 bytes and
#: must carry the "cold jump vector" marker FA 00 at 0xFFFE, which the writer
#: rejects without (reports/marelli-security/15x-file-preparation.md).
IAW15X_IMAGE_SIZE = 0x10000
IAW15X_MARKER_OFFSET = 0xFFFE
IAW15X_MARKER = b'\xFA\x00'
#: The two big-endian fields at 0xBFFC..0xBFFF both sit *inside* the sum
#: window: 0xBFFC is the target the writer compares against, 0xBFFE is the
#: correction it rewrites.
IAW15X_TARGET_OFFSET = 0xBFFC
IAW15X_CORRECTION_OFFSET = 0xBFFE
#: The sum start is image-derived: scan 0x1000..0x3FFF for the first byte
#: that is not 0xFF (writer 0x4037d4..0x403837), store offset & 0xFF80,
#: fall back to 0x4000 when the window is all FF (logged as "15M"), then mask
#: the stored bound with 0xFF00 for the actual sum start (0x4038b2).
IAW15X_SCAN_START = 0x1000
IAW15X_SCAN_END = 0x3FFF
IAW15X_SCAN_FALLBACK = 0x4000


def _iaw7sm_sum(img: bytes) -> int:
    """Word sum with both checksum words read as zero.

    The writer zeroes 0x8FF9A and 0x8FF9C *before* it accumulates (@0x4058b0 /
    @0x4058c8) and only stamps the result afterwards, so the two words must not
    contribute to the sum. Both live inside the 0x18000-0xAFFFF window, so this
    is not a detail that can be skipped.
    """
    total = 0
    for start, end in IAW7SM_SUM_RANGES:
        for off in range(start, end + 1, 2):
            if off in (IAW7SM_SUM_OFFSET, IAW7SM_INV_OFFSET):
                continue
            total = (total + _le16(img, off)) & 0xFFFF
    return (total - 1) & 0xFFFF


#: The writer's own admission test (reports/marelli-security/7SM-image-admission.md):
#: the low 16 bits of the twenty jump-table dwords at 4*i, i = 1..20, are 0x1FA.
#: Entry 0 and the high half of each dword are not examined.
IAW7SM_GATE_WORD = 0x1FA
IAW7SM_GATE_FIRST = 1
IAW7SM_GATE_LAST = 20
#: Hardware label: eleven characters at the "IAW7SMHW" marker inside the
#: identification window, or - when that marker is absent - the two characters
#: eight bytes past "Boot7SM" in the boot banner.
IAW7SM_LABEL_WINDOW = (0x8FF60, 0x8FFFF)
IAW7SM_LABEL_MARKER = b'IAW7SMHW'
IAW7SM_LABEL_LENGTH = 11
IAW7SM_BOOT_WINDOW = (0x5FE0, 0x5FFF)
IAW7SM_BOOT_MARKER = b'Boot7SM'
IAW7SM_BOOT_TOKEN_OFFSET = 8
IAW7SM_BOOT_TOKENS = {'50': 'IAW7SMHW1xx', '64': 'IAW7SMHW3xx'}
#: The region RequestDownload names and TransferData streams, as start and length.
IAW7SM_PROGRAM_START = 0x6000
IAW7SM_PROGRAM_END = 0xAFFFF


def iaw7sm_admission(img: bytes) -> dict:
    """What the 7SM writer decides about a file before it will write it.

    Mirrors ``IAW7SMWriter V0.08`` at ``0x4056c6`` (the twenty-entry jump-table
    gate), ``0x405715`` (the eleven-character hardware label) and ``0x405793``
    (the boot-banner fallback), plus the program-region byte sum the writer keeps
    for the ``31 C5`` frame. This is a *file* description: it never implies an
    ECU would accept anything.

    A file that fails the gate has two very different explanations, which is why
    ``image_size_ok`` and ``plain_image`` are separate facts: the reader that
    produced the dump checks only the size, so a bad read and a genuinely
    non-plain image both surface here.
    """
    img = bytes(img)
    size_ok = len(img) == IAW7SM_IMAGE_SIZE
    bad_index = None
    if size_ok:
        for index in range(IAW7SM_GATE_FIRST, IAW7SM_GATE_LAST + 1):
            if _le16(img, 4 * index) != IAW7SM_GATE_WORD:
                bad_index = index
                break
    label = source = None
    if size_ok:
        start, end = IAW7SM_LABEL_WINDOW
        at = img.find(IAW7SM_LABEL_MARKER, start, end + 1)
        if at != -1:
            label = img[at:at + IAW7SM_LABEL_LENGTH].decode('ascii', 'replace')
            source = 'identification block'
        else:
            boot_start, boot_end = IAW7SM_BOOT_WINDOW
            boot_at = img.find(IAW7SM_BOOT_MARKER, boot_start, boot_end + 1)
            if boot_at != -1:
                token = img[boot_at + IAW7SM_BOOT_TOKEN_OFFSET:
                            boot_at + IAW7SM_BOOT_TOKEN_OFFSET + 2].decode('ascii', 'replace')
                label = IAW7SM_BOOT_TOKENS.get(token)
                source = 'boot banner' if label else None
    return {
        'image_size_ok': size_ok,
        'plain_image': size_ok and bad_index is None,
        'first_bad_index': bad_index,
        'hardware_label': label,
        'hardware_label_source': source,
        'program_range': [IAW7SM_PROGRAM_START, IAW7SM_PROGRAM_END],
        'program_sum': (sum(img[IAW7SM_PROGRAM_START:IAW7SM_PROGRAM_END + 1]) & 0xFFFF
                        if size_ok else None),
        'plain_image_rule': 'LE16 at 4*i == 0x1FA for i = 1..20',
    }


def verify_marelli_7sm(img: bytes):
    """IAW 7SM: LE word sum at 0x8FF9A with the 0xFFFF complement at 0x8FF9C."""
    img = bytes(img)
    if len(img) != IAW7SM_IMAGE_SIZE:
        return None
    stored = _le16(img, IAW7SM_SUM_OFFSET)
    stored_inv = _le16(img, IAW7SM_INV_OFFSET)
    computed = _iaw7sm_sum(img)
    # The complement rule is what makes a 7SM read self-checking: the two
    # words must add to 0xFFFF *and* the sum must reproduce from the contents.
    return {
        'algorithm': 'marelli_7sm',
        'label': 'LE16 word sum 0x6000..0x7FFF + 0x18000..0xAFFFF, minus one',
        'checksum_offset': IAW7SM_SUM_OFFSET,
        'complement_offset': IAW7SM_INV_OFFSET,
        'start': IAW7SM_SUM_RANGES[0][0],
        'end': IAW7SM_SUM_RANGES[-1][1],
        'stored': stored,
        'stored_complement': stored_inv,
        'computed': computed,
        'computed_complement': (0xFFFF - computed) & 0xFFFF,
        'complement_ok': (stored + stored_inv) & 0xFFFF == 0xFFFF,
        'ok': stored == computed and (stored + stored_inv) & 0xFFFF == 0xFFFF,
        # The writer's own gate and label, so a caller can tell "wrong file"
        # from "wrong checksum" without re-deriving either rule.
        'admission': iaw7sm_admission(img),
    }


def repair_marelli_7sm(img: bytes) -> bytes:
    """Rewrite 0x8FF9A/0x8FF9C from the image contents. Unknown size raises."""
    img = bytearray(img)
    if len(img) != IAW7SM_IMAGE_SIZE:
        raise ValueError(f'7SM image must be exactly {IAW7SM_IMAGE_SIZE:#x} bytes')
    img[IAW7SM_SUM_OFFSET:IAW7SM_INV_OFFSET + 2] = b'\x00\x00\x00\x00'
    total = _iaw7sm_sum(bytes(img))
    img[IAW7SM_SUM_OFFSET:IAW7SM_SUM_OFFSET + 2] = total.to_bytes(2, 'little')
    img[IAW7SM_INV_OFFSET:IAW7SM_INV_OFFSET + 2] = ((0xFFFF - total) & 0xFFFF).to_bytes(2, 'little')
    return bytes(img)


def verify_marelli_5x(img: bytes):
    """IAW 5AM/59M/5SM/5DM: byte sum of the flash payload sent in the program frame.

    The value is not stored in a labelled field - the GuzziDiag writer computes
    it and sends it in the ``31 01`` routine-control frame. There is therefore
    nothing in the file to compare it against, so this reports the value the
    writer would send and leaves ``ok`` unset on purpose rather than inventing a
    stored field to compare with. ``stored`` is only populated when the image
    carries a checksum word at the region end, which no stock 5AM image does.
    """
    img = bytes(img)
    end = IAW5X_SUM_WINDOWS.get(len(img))
    if end is None:
        return None
    values = sum(img[IAW5X_SUM_START:end + 1]) & 0xFFFF
    return {
        'algorithm': 'marelli_5x',
        'label': f'byte sum 0x{IAW5X_SUM_START:04X}..0x{end:04X} (program-frame value)',
        'checksum_offset': None,
        'start': IAW5X_SUM_START,
        'end': end,
        'computed': values,
        'verdict': 'report-only',
        'note': 'sent in the 31 01 program frame; nothing in the image to compare against',
    }


def verify_marelli_miug3(img: bytes):
    """MIU G3: byte sum of 0x20000..0x7FFFF, sent in the program frame."""
    img = bytes(img)
    if len(img) != MIUG3_IMAGE_SIZE:
        return None
    values = sum(img[MIUG3_SUM_START:MIUG3_SUM_END + 1]) & 0xFFFF
    return {
        'algorithm': 'marelli_miug3',
        'label': f'byte sum 0x{MIUG3_SUM_START:05X}..0x{MIUG3_SUM_END:05X} (program-frame value)',
        'checksum_offset': None,
        'start': MIUG3_SUM_START,
        'end': MIUG3_SUM_END,
        'computed': values,
        'verdict': 'report-only',
        'note': 'sent in the 31 01 program frame; nothing in the image to compare against',
    }


def verify_marelli_miu1(img: bytes):
    """MIU1: byte sum of 0x20000..0x4FFFD, sent in the program frame.

    IAWMIUWriter V0.01 @0x4059a5..@0x4059d9 accumulates zero-extended bytes
    from 0x20000 up to and including 0x4FFFE into the 16-bit header field at
    ``0x5d``, and @0x405b41 hands that field to the 31 01 program call.

    The image is recognised by size plus the writer's own upload magic at
    0x1FFF8: this is the one family here where the pre-program header is
    visible in a real dump, so a 0x50000 file that lacks it is *not* silently
    checksummed as a MIU1 - a plain 0x50000 5AM image would otherwise look
    identical in shape. ``ok`` is unset for the same reason as the other
    program-frame families: there is no stored field to compare against.
    """
    img = bytes(img)
    if len(img) != MIU1_IMAGE_SIZE:
        return None
    if img[MIU1_UPLOAD_MAGIC_OFFSET:MIU1_UPLOAD_MAGIC_OFFSET + 8] != MIU1_UPLOAD_MAGIC:
        return None
    values = sum(img[MIU1_SUM_START:MIU1_SUM_END + 1]) & 0xFFFF
    return {
        'algorithm': 'marelli_miu1',
        'label': (f'byte sum 0x{MIU1_SUM_START:05X}..0x{MIU1_SUM_END:05X} '
                  '(program-frame value)'),
        'checksum_offset': None,
        'start': MIU1_SUM_START,
        'end': MIU1_SUM_END,
        'computed': values,
        'verdict': 'report-only',
        'note': ('sent in the 31 01 program frame; the words at 0x4FFFE are the '
                 "writer's own 0xFFFF marker and the value, not a stock field"),
    }


def _iaw15x_bound(img: bytes) -> int:
    """Writer's admission scan (0x4037d4..0x403837): first non-FF byte in
    0x1000..0x3FFF stored as ``offset & 0xFF80``; 0x4000 when the whole
    window is FF."""
    for offset in range(IAW15X_SCAN_START, IAW15X_SCAN_END + 1):
        if img[offset] != 0xFF:
            return offset & 0xFF80
    return IAW15X_SCAN_FALLBACK


def _iaw15x_sum(img: bytes) -> int:
    """Big-endian 16-bit word sum over ``[bound & 0xFF00, 0x10000)``
    (writer 0x40389a..0x40399e; the loop actually walks down from 0xFFFE,
    which sums the same words)."""
    lower = _iaw15x_bound(img) & 0xFF00
    total = 0
    for offset in range(lower, IAW15X_IMAGE_SIZE, 2):
        total = (total + _be16(img, offset)) & 0xFFFF
    return total


def verify_marelli_15x(img: bytes) -> dict | None:
    """15M / 15RC / 15P: ``BE16 sum [bound, 0x10000)`` must equal the target
    word at 0xBFFC. Returns None for images the writer would not admit
    (wrong size, or no FA 00 cold jump vector at 0xFFFE)."""
    img = bytes(img)
    if len(img) != IAW15X_IMAGE_SIZE:
        return None
    if img[IAW15X_MARKER_OFFSET:IAW15X_MARKER_OFFSET + 2] != IAW15X_MARKER:
        return None
    bound = _iaw15x_bound(img)
    lower = bound & 0xFF00
    computed = _iaw15x_sum(img)
    target = _be16(img, IAW15X_TARGET_OFFSET)
    return {
        'algorithm': 'marelli_15x',
        'label': 'BE16 word sum [scan-aligned bound, 0x10000), target at 0xBFFC',
        'checksum_offset': IAW15X_CORRECTION_OFFSET,
        'target_offset': IAW15X_TARGET_OFFSET,
        'bound': bound,
        'start': lower,
        'end': IAW15X_IMAGE_SIZE - 1,
        'stored': target,
        'correction': _be16(img, IAW15X_CORRECTION_OFFSET),
        'computed': computed,
        'ok': computed == target,
    }


def repair_marelli_15x(img: bytes) -> bytes:
    """Rewrite only the correction word at 0xBFFE with the writer's own
    formula ``(old + target - sum) & 0xFFFF`` (0x403926..0x403999), which
    makes the sum equal the target without touching the target itself.
    The marker is not touched: the writer rejects a file that lacks it
    rather than repairing it."""
    img = bytearray(img)
    if len(img) != IAW15X_IMAGE_SIZE:
        raise ValueError(f'15x image must be exactly {IAW15X_IMAGE_SIZE:#x} bytes')
    computed = _iaw15x_sum(bytes(img))
    target = _be16(img, IAW15X_TARGET_OFFSET)
    if computed != target:
        old = _be16(img, IAW15X_CORRECTION_OFFSET)
        new = (old + target - computed) & 0xFFFF
        img[IAW15X_CORRECTION_OFFSET:IAW15X_CORRECTION_OFFSET + 2] = new.to_bytes(2, 'big')
    return bytes(img)


# ---- Opt-in repair (author-confirmed; local file images only) -------------

def repair_yamaha_mt(img: bytes) -> bytes:
    """Write the checksum word, or refuse an image that is not a Yamaha MT one."""
    img = bytearray(img)
    n = len(img)
    targets = {0x100000: 0x5AA5, 0xE0000: 0xE81F}
    if n not in targets:
        # Indexing the target table by size without checking it raised KeyError
        # for every other image, which is a crash rather than a refusal.
        raise ValueError(
            f"a {n}-byte image is not a Yamaha MT image; the two sizes this "
            "checksum is confirmed for are 1 MiB (0x5AA5) and 896 KiB (0xE81F)")
    loc = n - 8
    base = sum(_be16(img, i) for i in range(0, n, 2) if i != loc) & 0xFFFF
    v = (targets[n] - base) & 0xFFFF
    img[loc], img[loc + 1] = v >> 8, v & 0xFF
    return bytes(img)


def repair_honda_keihin(img: bytes) -> bytes:
    """Rewrite the single end-8 byte so the byte sum returns to zero.

    Only that one byte at end-8 is touched, and only for an image whose size is
    a known Honda calibration size. The checksum byte sits inside an 0xFF run at
    the tail on factory reads, so the repair cannot land on program code.
    """
    img = bytearray(img)
    scope = _honda_scope(img)
    if scope is None:
        return bytes(img)
    start, _name = scope
    n = len(img)
    img[n - 8] = 0
    img[n - 8] = (-sum(img[start:n])) & 0xFF
    return bytes(img)


def repair_bosch_mse6(img: bytes, scan_start=0x140000, scan_end=0x140400) -> bytes:
    img = bytearray(img)
    for rec in verify_bosch_mse6(bytes(img), scan_start, scan_end):
        if not rec['ok']:
            off = rec['record_offset']
            img[off + 8:off + 12] = rec['computed'].to_bytes(4, 'big')
            img[off + 12:off + 16] = (~rec['computed'] & 0xFFFFFFFF).to_bytes(4, 'big')
    return bytes(img)


def repair_bosch_mse8(img: bytes) -> bytes:
    img = bytearray(img)
    r = verify_bosch_mse8(bytes(img))
    if r and not r['ok']:
        base = r['block']
        img[base + 0x3FFF8:base + 0x3FFFC] = (r['computed'] & 0xFFFFFFFF).to_bytes(4, 'big')
    return bytes(img)


def repair_bosch_mg1(img: bytes) -> bytes:
    img = bytearray(img)
    for rec in verify_bosch_mg1(bytes(img)):
        if not rec['ok']:
            img[rec['crc_offset']:rec['crc_offset'] + 4] = rec['computed'].to_bytes(4, 'big')
    return bytes(img)


def repair_dellorto(img: bytes) -> bytes:
    img = bytearray(img)
    s = sum(img[0x80000:0x921FE]) & 0xFFFF
    img[0x921FE:0x92200] = ((~s) & 0xFFFF).to_bytes(2, 'big')
    return bytes(img)


def repair_qh250(img: bytes) -> bytes:
    img = bytearray(img)
    others = sum(_be16(img, i) for i in range(0, 0x7FF0, 2) if i != 0x7FEE) & 0xFFFF
    img[0x7FEE:0x7FF0] = ((-others) & 0xFFFF).to_bytes(2, 'big')
    return bytes(img)


def repair_italjet_suzuki(img: bytes) -> bytes:
    img = bytearray(img)
    loc = _find_italjet_suzuki_loc(img)
    if loc < 0:
        return bytes(img)
    v = _compute_italjet_suzuki(img, loc)
    img[loc:loc + 2] = v.to_bytes(2, 'little')
    img[loc + 2:loc + 4] = (~v & 0xFFFF).to_bytes(2, 'little')
    return bytes(img)


def repair_continental_m3c(img: bytes) -> bytes:
    img = bytearray(img)
    descriptors = _find_continental_m3c(img)
    if not descriptors:
        return bytes(img)
    # Two passes in case one segment's range covers another segment's CRC word.
    for _ in range(2):
        for d in descriptors:
            v = _crc16_modbus(img, d['ranges'])
            img[d['offset']:d['offset'] + 2] = v.to_bytes(2, 'big')
    return bytes(img)


REPAIRERS = {
    'yamaha_mt': repair_yamaha_mt,
    'honda_keihin': repair_honda_keihin,
    'bosch_mse6': repair_bosch_mse6,
    'bosch_mse8': repair_bosch_mse8,
    'bosch_mg1': repair_bosch_mg1,
    'dellorto': repair_dellorto,
    'qh250': repair_qh250,
    'italjet_suzuki': repair_italjet_suzuki,
    'continental_m3c': repair_continental_m3c,
    'marelli_7sm': repair_marelli_7sm,
    'marelli_15x': repair_marelli_15x,
}


VERIFIERS = {
    'yamaha_mt': verify_yamaha_mt,
    'honda_keihin': verify_honda_keihin,
    'bosch_mse6': verify_bosch_mse6,
    'bosch_mse8': verify_bosch_mse8,
    'bosch_mg1': verify_bosch_mg1,
    'dellorto': verify_dellorto,
    'qh250': verify_qh250,
    'italjet_suzuki': verify_italjet_suzuki,
    'continental_m3c': verify_continental_m3c,
    'marelli_7sm': verify_marelli_7sm,
    'marelli_15x': verify_marelli_15x,
}

#: Families whose checksum is computed by the official writer and *sent in the
#: 31 01 program frame* rather than stored in the image. There is nothing on
#: disk to compare against, so they can report the value a writer would use but
#: can never return an ``ok`` verdict - and for the same reason they have no
#: repairer, which is why they are not in ``VERIFIERS``.
PROGRAM_FRAME_CHECKS = {
    'marelli_5x': verify_marelli_5x,
    'marelli_miug3': verify_marelli_miug3,
    'marelli_miu1': verify_marelli_miu1,
}


ALGORITHM_METADATA = {
    'yamaha_mt': {
        'label': 'Yamaha MT series (1 MiB 0x5AA5 / 896 KiB 0xE81F word sum)',
        'tested': 'MT-25 2019, MT-07 2014-2021, MT-09 SP 2019',
        'caveat': 'Only the whole-image 16-bit word sum at end-8 is updated; cryptographic signatures and fitment are not verified.',
    },
    'honda_keihin': {
        'label': 'Honda Keihin modern (X-ADV 750 / ADV350 end-8 byte sum)',
        'tested': ('Honda X-ADV 750 2019 (MKH), ADV350 2024 (KN6), '
                   'and 48 more factory images across 25 part numbers, 48 KiB '
                   'to 1 MiB: 50 of 52 sum to zero, 48 are certified after the '
                   'identity check (2 of those sizes are shared with other '
                   'silicon, and one Honda image carries no marker)'),
        'caveat': 'Only the single modulo-256 checksum byte at end-8 is updated; ECU fitment is not verified.',
    },
    'bosch_mse6': {
        'label': 'Bosch MSE6.0 ([start][end][cs][~cs] 16-bit word sum)',
        'tested': 'CFMoto NK250 2024, CFMoto 450SR 2023',
        'caveat': 'Repairs structural [start][end][cs][~cs] records only. Untouched 450SR factory reads can report mismatched records on 0x140000-0x14FFFF.',
    },
    'bosch_mse8': {
        'label': 'Bosch MSE8.0 / E186 (256 KiB calibration CRC-32 XOR 0xA18AFC77)',
        'tested': 'RKS RZ125S 2024 (F01RB0D2G0_XD105A1A25)',
        'caveat': 'Updates the 256 KiB calibration block CRC-32 at +0x3FFF8 only; signatures are not verified.',
    },
    'bosch_mg1': {
        'label': 'Bosch MG1 / MG1CA094 (DEADBEEF block CRC-32)',
        'tested': 'KTM Duke 390 2017, Bajaj Pulsar NS200 2018-2022, NS125, RS200',
        'caveat': 'Updates DEADBEEF block CRC-32 values only. MG1 ECUs also carry an FA FA signature block that must be handled by the flash tool.',
    },
    'dellorto': {
        'label': "Dell'Orto 32-bit EMS (0x80000..0x921FD byte sum complement)",
        'tested': 'Bajaj Pulsar RS200 2024 (JL351458010651)',
        'caveat': 'Updates only the 16-bit complement at 0x921FE; other regions and signatures are not verified.',
    },
    'qh250': {
        'label': 'QH250 (32 KiB 0x0000..0x7FEF BE16 zero-sum at 0x7FEE)',
        'tested': 'QH250 (E2400-05)',
        'caveat': 'Updates only the 16-bit word at 0x7FEE; fitment is not verified.',
    },
    'italjet_suzuki': {
        'label': 'Italjet / Suzuki-type (AA55CC33 LE16 tail byte sum + complement)',
        'tested': 'Italjet Dragster 200 2023 (5710BL01 / 33950-03K00)',
        'caveat': 'Updates only the 4-byte checksum + complement after the part-number marker.',
    },
    'continental_m3c': {
        'label': 'Continental M3C MC9S12X (FFFFFFFF banked CRC-16/MODBUS)',
        'tested': 'Husqvarna TE300i 2020 (KM557EU2025002)',
        'caveat': 'Updates FFFFFFFF-prefixed banked segment CRC-16 words only; boot/security signatures are not verified.',
    },
    'marelli_7sm': {
        'label': 'Magneti Marelli IAW 7SM (LE16 word sum, two ranges, complement)',
        'tested': '',
        'confirmation': (
            'algorithm read from IAW7SMWriter V0.08 disassembly (@0x405834-0x4059a4); '
            'reproduced on the stock read guzzionboard/xdfs/moto_guzzi/hw310-6404DB51-2016Tuono-stock.bin '
            '(0xB0000 bytes, SHA-256 680517fbe4aef526e938bb3e0c2671416d7a673d14f352beceec9f851425fe4a, '
            'Google Drive id 1q2G6YMjo4mtQ2Na5NMmwCa10V7BjI2AT, repo commit f9aec2a): stored 0x8B00 at '
            '0x8FF9A, complement 0x74FF at 0x8FF9C, zeroed-field word sum 0x8B01 = stored + 1; '
            'a second image is still required before treating a repair as authoritative'
        ),
        'caveat': (
            'Sum is 16-bit little-endian words over 0x6000-0x7FFF and 0x18000-0xAFFFF '
            '(the gap 0x8000-0x17FFF is skipped), decremented by one, stored at 0x8FF9A '
            'with 0xFFFF - sum at 0x8FF9C. The 0x8FF9E/0x8FFA0 and 0x8FFE2/0x8FFE4 pairs '
            'named by the V85 TT definition are NOT written by the tool. Confirm on two '
            'images before treating a repair as authoritative.'
        ),
    },
    'marelli_5x': {
        'label': 'Magneti Marelli IAW 5AM/59M/5SM/5DM (0x4000..end byte sum)',
        'tested': '',
        'confirmation': 'algorithm read from IAW5xWriter V0.24 disassembly (@0x405bd8-0x405daf) and independently reproduced by firmware.iaw5am_upload_checksum, which was derived from denandz/5am_util with no knowledge of the writer',
        'caveat': (
            'The value is not stored in the image: it is sent in the 31 01 program frame, so '
            'there is nothing on disk to verify against and this family is report-only. '
            'Window is 0x4000..0x3FFFD for a 0x40000-byte device and 0x4000..0x4FFFD for 5AM.'
        ),
    },
    'marelli_miug3': {
        'label': 'Magneti Marelli MIU G3 (0x20000..0x7FFFF byte sum)',
        'tested': '',
        'confirmation': 'algorithm read from IAWMIUG3Writer V0.06 disassembly (@0x4054d3-0x405665); the 0x20000-0x7FFFF window agrees with the ASW-NEXT MIUG4 flash figure already cited in catalog/ecus/miug4.json, which is a different family and therefore adjacency, not proof',
        'caveat': (
            'The value is not stored in the image: it is sent in the 31 01 program frame, so '
            'this family is report-only. Range boundaries are from loop bounds and have not '
            'been confirmed against an accepted image.'
        ),
    },
    'marelli_miu1': {
        'label': 'Magneti Marelli MIU1 / MIU G1 (0x20000..0x4FFFD byte sum)',
        'tested': '',
        'confirmation': (
            'algorithm read from IAWMIUWriter V0.01 disassembly (@0x40599b-@0x4059d9, '
            'bound @0x4059a5, device geometry @0x4055ef, frame stamp @0x4059db-@0x405a2e, '
            '31 01 hand-off @0x405b41). The window shape is the same one this project '
            'already ships for MIU G3 from IAWMIUG3Writer V0.06 (@0x40550c-@0x405542) - '
            'same 0x20000 start, same "stop two bytes short of the region end" rule - but '
            'that is a shared writer lineage, not an independent confirmation'
        ),
        'caveat': (
            'The value is not stored in the image: it is sent in the 31 01 program frame, '
            'so this family is report-only. The 0x50000 device size and the upload-magic '
            'gate come from the writer; no MIU1 image has been read here to confirm them.'
        ),
    },
    'marelli_15x': {
        'label': 'Magneti Marelli IAW 15M/15RC/15P (BE16 word sum from scan-aligned bound, target at 0xBFFC)',
        'tested': '',
        'confirmation': 'algorithm read from IAW15xWriter V0.27 disassembly (@0x40377a-0x403999) and replayed in isolated instruction-level emulation of the writer\u0027s own correction loop over synthetic images (reports/marelli-security/15x-checksum-bounds.md, 15x-checksum-results.json); not yet confirmed against a stock read',
        'caveat': (
            'The sum window is image-derived: the writer scans 0x1000-0x3FFF for the first '
            'non-FF byte, stores offset & 0xFF80, sums from that bound & 0xFF00 (0x4000 when '
            'the window is all FF), and compares against the target at 0xBFFC, rewriting only '
            'the correction at 0xBFFE. Recognition additionally requires the FA 00 cold jump '
            'vector at 0xFFFE - the writer rejects a file without it - and encoded inputs are '
            'not decoded here. Confirm on two images before treating a repair as authoritative.'
        ),
    },
}


def verify_image(img: bytes):
    """Run every verifier; return {name: result-or-records} for recognised images.

    ``PROGRAM_FRAME_CHECKS`` families are included when recognised even though
    they carry no ``ok`` verdict - the point of reporting them is to show the
    operator the value the official writer would send, and to say plainly that
    a local file cannot confirm it.
    """
    out = {}
    for name, fn in {**VERIFIERS, **PROGRAM_FRAME_CHECKS}.items():
        r = fn(img)
        if r:
            out[name] = r
    return out


def _records_list(result) -> list[dict]:
    if not result:
        return []
    return list(result) if isinstance(result, list) else [result]


def _checksum_spans(algorithm: str, records: list[dict]) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for rec in records:
        if algorithm == 'bosch_mse6':
            spans.append((rec['record_offset'] + 8, 8))
        elif algorithm == 'bosch_mg1':
            spans.append((rec['crc_offset'], 4))
        elif algorithm == 'bosch_mse8':
            spans.append((rec['checksum_offset'], 4))
        elif algorithm == 'italjet_suzuki':
            spans.append((rec['checksum_offset'], 4))
        elif algorithm in ('yamaha_mt', 'dellorto', 'qh250', 'continental_m3c'):
            spans.append((rec['checksum_offset'], 2))
        elif algorithm == 'honda_keihin':
            spans.append((rec['checksum_offset'], 1))
        elif algorithm == 'marelli_7sm':
            # The summed pair the writer stamps: LE16 sum plus its complement.
            spans.append((rec['checksum_offset'], 2))
            spans.append((rec['complement_offset'], 2))
        elif algorithm == 'marelli_15x':
            # Only the correction word is rewritten; the target at 0xBFFC is a
            # constant the writer compares against, never a value it sets.
            spans.append((rec['checksum_offset'], 2))
        elif algorithm == 'continental_m3c':
            spans.append((rec['checksum_offset'], 4))
    return spans


def proposals(original: bytes, candidate: bytes) -> list[dict]:
    """Return verified checksum-repair proposals for an edited research image.

    A family is proposed only when:
      1. ``original`` and ``candidate`` have equal length and differ in at least one byte;
      2. ``original`` matches the family's structural layout and already passes ``ok``
         (eliminating accidental heuristic collisions on unrelated ROMs);
      3. user edits do not directly overwrite the family's checksum bytes; and
      4. ``repair_*(candidate)`` re-verifies ``ok`` across all records and changes only
         bytes inside the declared checksum spans.
    """
    orig_b = bytes(original)
    cand_b = bytes(candidate)
    if len(orig_b) != len(cand_b) or orig_b == cand_b:
        return []
    diff_offsets = {i for i, (a, b) in enumerate(zip(orig_b, cand_b)) if a != b}
    results: list[dict] = []
    for family, verify_fn in VERIFIERS.items():
        orig_recs = _records_list(verify_fn(orig_b))
        if not orig_recs or not all(r.get('ok') for r in orig_recs):
            continue
        spans = _checksum_spans(family, orig_recs)
        if not spans:
            continue
        protected = {pos for start, length in spans for pos in range(start, start + length)}
        if diff_offsets & protected:
            continue
        repaired = REPAIRERS[family](cand_b)
        rep_recs = _records_list(verify_fn(repaired))
        if not rep_recs or not all(r.get('ok') for r in rep_recs):
            continue
        cs_diffs = {i for i, (a, b) in enumerate(zip(cand_b, repaired)) if a != b}
        if not cs_diffs <= protected:
            continue
        byte_changes = []
        for start, length in spans:
            before = cand_b[start:start + length]
            after = repaired[start:start + length]
            if before != after:
                byte_changes.append({
                    'offset': f'0x{start:X}',
                    'offset_int': start,
                    'length': length,
                    'before_hex': before.hex(),
                    'after_hex': after.hex(),
                })
        meta = ALGORITHM_METADATA[family]
        min_off = min(start for start, _ in spans)
        max_end = max(start + length for start, length in spans)
        results.append({
            'family': family,
            'label': meta['label'],
            'tested': meta['tested'],
            'caveat': meta['caveat'],
            'records_total': len(rep_recs),
            'checksum_start': min_off,
            'checksum_end_exclusive': max_end,
            'byte_changes': byte_changes,
            'already_valid': len(byte_changes) == 0,
            'output_sha256': hashlib.sha256(repaired).hexdigest(),
            'source': 'https://github.com/NetworkDir/moto-ecu-checksum/tree/0849357fbdee09779a8b1a910ee3cc29e03325e3',
        })
    return results


def inspect_and_propose(img: bytes, algorithm: str = 'auto') -> list[dict]:
    """Inspect a standalone binary image against one or all known checksum families."""
    data = bytes(img)
    names = list(VERIFIERS) if algorithm in ('', 'auto') else [algorithm]
    out: list[dict] = []
    for name in names:
        if name not in VERIFIERS:
            raise ValueError(f'unknown ECU checksum family {name!r}')
        recs = _records_list(VERIFIERS[name](data))
        if not recs:
            continue
        spans = _checksum_spans(name, recs)
        repaired = REPAIRERS[name](data)
        rep_recs = _records_list(VERIFIERS[name](repaired))
        repaired_ok = bool(rep_recs) and all(r.get('ok') for r in rep_recs)
        byte_changes = []
        for start, length in spans:
            before = data[start:start + length]
            after = repaired[start:start + length]
            if before != after:
                byte_changes.append({
                    'offset': f'0x{start:X}',
                    'offset_int': start,
                    'length': length,
                    'before_hex': before.hex(),
                    'after_hex': after.hex(),
                })
        meta = ALGORITHM_METADATA[name]
        admission = next((r['admission'] for r in recs if 'admission' in r), None)
        out.append({
            'admission': admission,
            'family': name,
            'label': meta['label'],
            'tested': meta['tested'],
            'caveat': meta['caveat'],
            'ok': all(r.get('ok') for r in recs),
            'records': recs,
            'repaired_ok': repaired_ok,
            'byte_changes': byte_changes,
            'output_sha256': hashlib.sha256(repaired).hexdigest() if repaired_ok else None,
            'source': 'https://github.com/NetworkDir/moto-ecu-checksum/tree/0849357fbdee09779a8b1a910ee3cc29e03325e3',
        })
    return out
