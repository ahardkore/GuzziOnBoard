"""ECU image checksum verification + opt-in, author-confirmed repair (offline research).

Source: NetworkDir/moto-ecu-checksum @ 0849357fbdee09779a8b1a910ee3cc29e03325e3
(MIT, LICENSES/Moto-ECU-checksum-MIT.txt; Round 16 in
docs/CAPTURE_SEARCH_2026-11-03.md plus Continental M3C PR #8).

POLICY: verify_* functions are read-only. The repair_* functions are
write-class and included ONLY because the upstream author confirms byte-identical
output vs. commercial flash tools / bench-tested images on the listed models.
They operate on local file images only; this module never communicates with an ECU.

Algorithms (22 verify/repair families + 1 verify-only + 3 report-only
program-frame checks):
  - yamaha_mt:       whole-image 16-bit BE word sum must equal 0x5AA5 (1 MB)
                     or 0xE81F (896 KB); checksum word at end-8 after the
                     8-char software ID (byte end-12 == 'Y'), followed by 64 02.
                     The word itself is target MINUS the sum of every other
                     word, so it is NOT 0x5AA5 and must not be compared to it -
                     `stored` here is that stored word, `computed` is what it
                     should be, and `ok` compares those two.
  - honda_keihin:    one byte makes the byte sum 0 mod 256 over the image scope
                     (whole image for every documented size except ADV350 768 KB
                     with "KN6" at end-0x80 -> 0x10000..end). The checksum slot
                     is NOT always end-8: it is resolved from structural
                     tail/header layout in ``_honda_checksum_layout`` (end-8
                     with 0xFF or 0xAAAAAAAA trailer, 0x7FFF8 on half-populated
                     1 MiB reads whose upper 512 KiB is 0xFF, 0x3FFFC on early
                     256 KiB MEL images, 0x3FFE0 on MEE/NL3 images with the
                     Keihin ID at 0x3FFC2, 0x7600 on 48 KiB M16C/R8C images
                     before a 7-char Keihin ID + " \\x00\\x00", and 0x0000 on
                     64 KiB M16C/R8C images before the same header). Blank
                     files and unmatched tails return None and are never edited.
  - bosch_mse6:      4-byte-aligned 16-byte BE records [start][end][cs][~cs]
                     found by structure (cs ^ ~cs == 0xFFFFFFFF); cs = sum of
                     16-bit BE words over ``range(start, end, 2)`` mod 2^32.
                     Self-invariant: [cs][~cs] always contributes 0x1FFFE.
  - bosch_mse8:      256 KB cal block found by the 8-byte footer signature
                     ``12 34 56 78 12 34 10 08`` at block+0x3FFE0; CRC-32 (zlib)
                     of block[0..0x3FFF8) XOR 0xA18AFC77 stored BE at +0x3FFF8.
  - bosch_mg1:       single- or multi-256-KB-block segments starting DEADBEEF on
                     a 256 KB boundary, ending with an exact 0x15C-byte
                     0x12345678 fill (not followed by 12 34 10 08) then BE
                     CRC-32 (reflected, poly 0xEDB88320, init 0xACC08E37,
                     xorout 0xFFFFFFFF) == zlib.crc32(block, 0x533F71C8) over
                     block..fill end; default ``update`` rewrites the CRC, and
                     opt-in ``keep`` preserves it via GF(2) compensation in the
                     eligible 4-byte slot immediately before ``FA*8``.
  - dellorto:        0xC0000 image with cal block at 0x80000 starting with "JL"
                     and "DellOrto 32bit Engine Management System" anywhere in
                     the image; BE 16-bit one's complement of the byte sum of
                     0x80000..0x921FD at 0x921FE.
  - qh250:           0x140000 image; 32 KB block at 0x0000 (starts AA AA, ends
                     55 54 AA 45); BE 16-bit words 0x0000..0x7FEF (checksum
                     included) sum to 0; checksum at 0x7FEE.
  - italjet_suzuki:  512 KB image; after the AA 55 CC 33 marker preceding the
                     12-char ASCII part number in 0x20000..end: LE 16-bit
                     checksum + complement; byte sum of 0x20000..end (value +
                     complement always adds 0x1FE).
  - continental_m3c: Continental (Siemens VDO) M3C on MC9S12X internal flash
                     (KTM / Husqvarna TPI two-strokes, e.g. TE300i 256 KB);
                     FF FF FF FF + BE16 CRC-16/MODBUS + BE16 count + count
                     banked [00 PP AAAA] start/end pairs on 16 KB PPAGE windows.
  - marelli_7sm:     Magneti Marelli IAW 7SM (Moto Guzzi California 1400 / V85
                     TT Euro 4, Aprilia RSV4; note V100 Mandello uses 11MP); LE 16-bit word sum over 0x6000..0x7FFF plus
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
  - triumph_keihin_hex: Triumph Keihin TuneECU .hex container (hdr[0]=103);
                     calibration footer, header[14:16], and trailer sums.
  - suzuki_denso_m32r: Suzuki Denso M32R 1 MiB P-Flash; whole-image BE16 word
                     sum == 0x5AA5, compensating word at 0xFFFF8.
  - suzuki_denso_sh: Suzuki Denso SuperH (SH7052/SH7055) 256 KiB P-Flash;
                     whole-image BE16 word sum == 0x5AA5, compensating word at
                     0x3FFF8 (Hayabusa Gen 1 BB34BB51/BB34BB35; GSX-R1000 K5/K6
                     32920-41G00 D47ASE02, 61 maps + 10 scalars).
  - suzuki_denso_rh850: Suzuki Denso RH850 (R7F701201) 2 MiB P-Flash; Field 1
                     CRC-16/CCITT-FALSE at 0x1FFAFE (BE16) plus Field 3
                     sum32le == 0x5AA5A55A at 0x1FFEF8 and sum32be == 0x5AA55AA5
                     at 0x1FFEFC; 0x1FFED4 OBD-II CVN constant is untouched.
  - yamaha_denso_rh850: Yamaha Denso RH850 1 MiB padded code-flash readout
                     (768 KiB active + 256 KiB 0xFF tail; Aerox 155 VVA
                     BBP-H594A-01 3X30Y051 and BBP-H594A-11 3X30Y061); read-only
                     PBL sum32be[0x00000, 0x10000) == 0 (@0x0FFFC) and
                     app/full-ROM sum32be[0x00000, 0xBFE00) == 0x5AA55AA5
                     (@0xBFBFC), plus PBL boot stamps (0xBF9F8/0xBF9FC/0xBFE00).
  - yamaha_rl78:     Yamaha RL78/F13 R5F10PLH 27,648-byte (0x6C00) calibration
                     slice (flash base 0x3000, 0x3000..0x9BFF); verify-only.
                     Header u16le checksum at 0x0000 equals sum_u16le of
                     [0x0002, 0x6C00) mod 2^16, gated by the NUL-padded ASCII
                     ID at 0x0002..0x0021 and duplicated u32le (n_3d, n_2d)
                     pointer directory at 0x0022. Repair is refused until the
                     trailing u16le word at 0x6BFE is proven from a full
                     bootloader ROM (compensation word vs secondary checksum).
  - honda_shindengen: Honda Shindengen ACG V850/RH850 (30400-*, 256/384 KiB);
                     0xA5A5A5A5 header at 0x10000, bypass byte 0x10004 == 0x00,
                     0x5A5A5A5A trailer at len-4, whole-image sum32le == 0, and
                     a unique 4-byte-aligned compensating slot anchor inside app
                     flash (bootloader [0x00000, 0x10000) is read-only).
  - harley_delphi:   Harley-Davidson Delphi CAN (160 KiB cal / 16 KiB BLK2 tune),
                     2005+ J1850 (64 KiB cal / 2 KiB-aligned BLK2 tune), and
                     early 2001-2004 J1850 MC68HC912 (32 KiB flash 0x8000..0xFFFF)
                     plus TechnoResearch Centurion .ori (168,189 B CAN /
                     67,952 B J1850 / 65,904 B early J1850); CAN/2005+ J1850 use
                     per-block u16be two's-complement byte sum at +0
                     (stored + sum(bytes[2:])) & 0xFFFF == 0 (outer BLK1 skips
                     nested BLK2; BLK0/BLK6 vectors are read-only); early J1850
                     uses positive u16be byte sum at +1
                     (stored == sum(bytes[3:]) & 0xFFFF, CPU12 ROM 0xF62F..0xF66B).
  - ktm_keihin_hex:  KTM Keihin TuneECU .hex container.
  - sagem_tuneecu_hex: Sagem MC1000/MC2000 TuneECU .hex container.
  - delphi_mt05_2:   Delphi MT05.2 (Infineon XC164CS-32, 256 KiB raw flash);
                     big-endian 16-bit word sum mod 2^16, stored little-endian
                     across three blocks: boot [0x00000, 0x01FFE) -> 0x01FFE,
                     calibration [0x05000, 0x0AFFE) -> 0x0AFFE, application
                     [0x0B000, 0x3FFFC) -> 0x3FFFE (excludes 0x3FFFC magic).
                     Recognised via the 128-slot XC164CS JMPS (0xFA) vector
                     table and 0x10000 trampoline; repair updates only 0x0AFFE
                     and refuses corrupt boot/app or 0xAA00 bypass magic.
  - walbro_tuneecu_hex: Walbro ECUA-1 (Benelli, TuneECU .hex, hdr[0]=104);
                     34 valid_mod == 0 mType IDs across eAddr[55..60] and
                     eBloc[60..66]. Verifies and repairs the 8-byte dual u32le
                     container trailer while preserving header[0:28] verbatim;
                     also reports the BE16 word sum over 0x10000..0x1FFFE that
                     TuneECU synthesizes into a 0x1FFE0 flash frame during
                     flashing (not stored inside the .hex file).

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
import struct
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


YAMAHA_MT_TARGETS: dict[int, int] = {0x100000: 0x5AA5, 0xE0000: 0xE81F}


def _yamaha_mt_layout(img: bytes | bytearray) -> tuple[int, int] | None:
    """Return ``(checksum_offset, target)`` for a Yamaha MT image, else ``None``."""
    n = len(img)
    target = YAMAHA_MT_TARGETS.get(n)
    if target is None or n % 2:
        return None
    if not all(0x30 <= img[n - 16 + i] <= 0x39 or 0x41 <= img[n - 16 + i] <= 0x5A for i in range(8)):
        return None
    if img[n - 12] != 0x59 or img[n - 6] != 0x64 or img[n - 5] != 0x02:
        return None
    return n - 8, target


def verify_yamaha_mt(img: bytes):
    """Whole-image BE16 word-sum target 0x5AA5 (1 MB) / 0xE81F (896 KB)."""
    img = bytes(img)
    layout = _yamaha_mt_layout(img)
    if layout is None:
        return None
    n = len(img)
    loc, target = layout
    stored = _be16(img, loc)
    # The stored word is target - sum(every other word), so it is only equal to
    # the target when the rest of the image sums to zero.  Reporting the stored
    # word without the value it should have made every corrected image look
    # broken to anyone reading the fields, and `computed` is what the reference
    # implementation compares against.
    sum_without = sum(_be16(img, i) for i in range(0, n, 2) if i != loc) & 0xFFFF
    total = (sum_without + stored) & 0xFFFF
    computed = (target - sum_without) & 0xFFFF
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
#: with other silicon needs its own evidence before the rule applies, and every
#: size must also match a known Honda Keihin checksum-slot layout before a byte
#: is verified or rewritten (see ``_honda_checksum_layout``).
HONDA_IMAGE_SCOPES: dict[int, int] = {
    0x0C000: 0x00000,   # 48 KiB   MSX125 K26-911 / 931 (M16C/R8C; slot at 0x7600)
    0x0E000: 0x00000,   # 56 KiB   CBR150R/250R KPP/KYJ/KYT/KYL (0xDFEF / half 0x7FEF)
    0x10000: 0x00000,   # 64 KiB   MSX125 K26-B13 / C31, CRF110F KYK-D12 (slot at 0x0000)
    0x18000: 0x00000,   # 96 KiB   Monkey/Grom K0F/K26-G01/K94/K2E (slot at 0x0000)
    0x20000: 0x00000,   # 128 KiB  experimental Honda reads (requires identity marker)
    0x40000: 0x00000,   # 256 KiB  38770-* (0x3FFF8/FC/E0), MPC560x, half-256K (0x1FFFA)
    0x80000: 0x00000,   # 512 KiB  MKH / MJE-TB1 / MKN-T11; also a Bosch MSE8 size
    0xC0000: 0x10000,   # 768 KiB  KN6 (ADV350) - requires KN6 at end-0x80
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

#: Keihin MPC560x/SPC560x (PowerPC VLE) 256 KiB identity markers (no ``MIKRTH``).
#:
#: ``00 5A 00 5A`` is the MPC560x BAM/RCHW word at offset ``0x0000``; the 56-byte
#: signature below is the 6-sector 256 KiB CFlash base/size descriptor table
#: followed by ``tasiro\x00\x00`` carried verbatim in ``0x0000..0x8000`` by
#: ``30400-K61-601`` (``0x0EC4``) and its ``MIKRTH``-bearing 256 KiB MPC560x
#: siblings ``38770-MGZ-A03`` (``0x3490``), ``38770-MJW-AQ1`` (``0x3504``), and
#: ``38770-MJE-D41`` (``0x37AC``). Combined with the ``[FF*8][cs][FF*7]`` tail at
#: ``0x3FFF0..0x40000``, it is strictly disjoint from Bosch MSE8, Suzuki Denso
#: SH, and Honda Shindengen 256 KiB images.
HONDA_MPC560_256K_RCHW: bytes = b'\x00\x5A\x00\x5A'
HONDA_MPC560_256K_CFLASH_SIG: bytes = (
    bytes.fromhex(
        '00000000000080000000c000000100000001800000020000'
        '000080000000400000004000000080000000800000020000'
    )
    + b'tasiro\x00\x00'
)


def _honda_keihin_id_at(
    img: bytes | bytearray, off: int, *, nul_pad: bool = False
) -> str | None:
    """Return a 7-char uppercase-alnum Keihin ID + trailing space at ``off``."""
    need = 10 if nul_pad else 8
    if off < 0 or off + need > len(img):
        return None
    if img[off + 7] != 0x20:
        return None
    if nul_pad and img[off + 8:off + 10] != b'\x00\x00':
        return None
    tag = img[off:off + 7]
    if not all(0x30 <= c <= 0x39 or 0x41 <= c <= 0x5A for c in tag):
        return None
    return bytes(tag).decode('ascii')


def _honda_56k_tail_match(img: bytes | bytearray) -> tuple[int, str, str] | None:
    """Match the 32-byte M16C/R8C tail on 56 KiB (``0xE000``) Keihin reads.

    Full 56 KiB reads (e.g. KPP, KYJ, KYT) end at ``0xE000`` with slot
    ``0xDFEF``; half-populated 32 KiB-in-56 KiB H8/300H reads carry the
    identical 32-byte tail ending at ``0x8000`` with slot ``0x7FEF``:

    * Standard erased upper 24 KiB (e.g. ``KYL-T01`` / ``KYLG102``,
      ``[0x8000, 0xE000)`` all ``0xFF``; ``0x6000 % 256 == 0``).
    * Resident 3 KiB K-Line flash loader (e.g. ``KWW-601`` / ``KWWA101``,
      bootloader flag ``img[0x07FD] == 0xFF``, ``[0x8000, 0xD400)`` all
      ``0xFF``, and ``[0xD400, 0xE000)`` independently verified zero-sum by
      ``jsr @0x01EC`` at boot ``0x016C..0x0180`` with trailing pad ``@0xDFFF``).
      A corrupted loader block is refused rather than repaired.
    """
    if len(img) != 0x0E000:
        return None
    for end, layout in ((0x0E000, 'm16c-cal-tail-0xdfef'), (0x08000, 'm16c-cal-tail-0x7fef')):
        if end == 0x08000:
            upper_erased = img[0x08000:] == b'\xFF' * 0x06000
            upper_aux_loader = (
                img[0x07FD] == 0xFF
                and img[0x08000:0x0D400] == b'\xFF' * 0x05400
                and (sum(img[0x0D400:0x0E000]) & 0xFF) == 0
            )
            if not (upper_erased or upper_aux_loader):
                continue
        base = end - 0x20
        kid = _honda_keihin_id_at(img, base + 0x10, nul_pad=True)
        if (
            kid is not None
            and img[base:base + 0x0F] == b'\xFF' * 0x0F
            and img[base + 0x1A:end] == b'\xFF\xFF\xFF\xFF\xAA\xAA'
        ):
            return base + 0x0F, layout, kid
    return None


def _honda_half_256k_match(img: bytes | bytearray) -> tuple[int, str, str] | None:
    """Match half-populated 256 KiB Keihin reads without a ``MIKRTH`` marker.

    Used by CRF450R ``MEN-E21`` and ``EKCJ-J000`` (upper 128 KiB entirely
    ``0xFF`` — strictly disjoint from Bosch MSE8 blocks, which place
    ``12 34 56 78 12 34 10 08`` at ``0x3FFE0``, and from 256 KiB Shindengen
    images). Checksum byte sits at ``0x1FFFA`` (``0x20000 - 6``) before
    ``FF AA AA AA AA``.
    """
    if len(img) != 0x40000 or img[0x20000:] != b'\xFF' * 0x20000:
        return None
    kid = _honda_keihin_id_at(img, 0x1FF74)
    if (
        kid is not None
        and img[0x1FF70:0x1FF74] == b'\x00\x01\xFF\xFF'
        and img[0x1FF7C:0x1FF80] == b'\xFF' * 4
        and img[0x1FFF0:0x1FFFA] == b'\x00' + b'\xFF' * 9
        and img[0x1FFFB:0x20000] == b'\xFF\xAA\xAA\xAA\xAA'
    ):
        return 0x1FFFA, 'half-tail-end-6-aaaa', kid
    return None


def _honda_mpc560_256k_match(img: bytes | bytearray) -> tuple[int, str, str] | None:
    """Match markerless 256 KiB Keihin MPC560x (PowerPC VLE) reads.

    Used by ``30400-K61-601`` (BeAT POP eSP), which lacks ``MIKRTH`` and
    ``38770-`` but carries the same MPC560x RCHW header, 56-byte CFlash
    descriptor table + ``tasiro\\x00\\x00`` in the ``0x0000..0x8000`` boot
    block, and ``[FF*8][cs][FF*7]`` tail at ``0x3FFF0..0x40000`` (slot
    ``0x3FFF8``) as ``38770-MGZ-A03``, ``MJW-AQ1``, and ``MJE-D41``.
    Disassembly of ``30400-K61-601`` confirms separate mod-256 byte sums over
    ``0x0000..0x8000`` (``0x01C88``) and ``0x8000..0x40000`` (``0x38FAA``).
    """
    if (
        len(img) == 0x40000
        and img[:4] == HONDA_MPC560_256K_RCHW
        and HONDA_MPC560_256K_CFLASH_SIG in img[:0x8000]
        and img[0x3FFE0:0x3FFE8] != BOSCH_MSE8_FOOTER_SIG
        and img[0x3FFF0:0x3FFF8] == b'\xFF' * 8
        and img[0x3FFF9:0x40000] == b'\xFF' * 7
    ):
        return 0x3FFF8, 'tail-end-8-ff', 'MPC560'
    return None


def _honda_scope(img: bytes | bytearray) -> tuple[int, str] | None:
    """Where a Honda Keihin byte sum starts, or ``None`` if this is not one.

    Narrowest tiers first:

    * X-ADV 750 (512 KiB, ``MKH`` marker) and ADV350 (768 KiB, ``KN6`` at
      ``end - 0x80``; unmatched 768 KiB buffers return ``None``);
    * shared sizes (256 KiB, 512 KiB, 1 MiB) and uncorroborated 128 KiB reads
      require ``MIKRTH`` or a ``38770[-_]`` part marker, except markerless
      256 KiB reads that are either half-populated (upper 128 KiB all ``0xFF``)
      with the exact ``0x1FF70`` Keihin ID block and ``0x1FFF0..0x20000``
      trailer, or Keihin MPC560x PowerPC VLE reads carrying the ``00 5A 00 5A``
      RCHW header, 56-byte CFlash table + ``tasiro\\x00\\x00`` in
      ``0x0000..0x8000``, and ``[FF*8][cs][FF*7]`` at ``0x3FFF0..0x40000``;
    * 48, 64, and 96 KiB M16C/R8C images require the Keihin calibration header
      (7 uppercase-alnum ASCII bytes + ``b' \\x00\\x00'``) at ``0x7601``
      (preceded by 8 ``0xFF`` bytes, 48 KiB) or ``0x0001`` (64/96 KiB);
    * 56 KiB M16C/R8C images require the 32-byte Keihin tail block
      (``FF*15 + cs + 7B ID + ' \\x00\\x00' + FF*4 + AA*2``) at ``0xDFE0``
      (full) or ``0x7FE0`` (upper 24 KiB all ``0xFF``).

    Note: passing ``_honda_scope`` checks size and identity only; callers that
    verify or edit bytes must also pass ``_honda_checksum_layout`` so no
    non-Honda tail, blank buffer, or vector table is ever overwritten.
    """
    n = len(img)
    if n == 0x80000 and img.find(b'MKH') >= 0:      # X-ADV 750
        return 0x00000, 'X-ADV 750'
    if n == 0xC0000:                                # ADV350 (marker required)
        if img[n - 0x80:n - 0x7D] == b'KN6':
            return 0x10000, 'ADV350'
        return None
    if n in HONDA_IDENTITY_SIZES or n == 0x20000:
        identified = _honda_identity(img)
        if identified is not None:
            return HONDA_IMAGE_SCOPES.get(n, 0x00000), f'Honda Keihin ({identified})'
        if n == 0x40000:
            half = _honda_half_256k_match(img)
            if half is not None:
                return 0x00000, f'Honda Keihin ({half[2]})'
            mpc = _honda_mpc560_256k_match(img)
            if mpc is not None:
                return 0x00000, f'Honda Keihin ({mpc[2]})'
        return None
    if n == 0x0C000:
        kid = _honda_keihin_id_at(img, 0x7601, nul_pad=True)
        if kid is not None and img[0x75F8:0x7600] == b'\xFF' * 8:
            return 0x00000, f'Honda Keihin ({kid})'
        return None
    if n == 0x0E000:
        tail = _honda_56k_tail_match(img)
        if tail is not None:
            return 0x00000, f'Honda Keihin ({tail[2]})'
        return None
    if n in (0x10000, 0x18000):
        kid = _honda_keihin_id_at(img, 0x0001, nul_pad=True)
        if kid is not None:
            return 0x00000, f'Honda Keihin ({kid})'
        return None
    return None


def _honda_checksum_layout(img: bytes | bytearray) -> tuple[int, str] | None:
    """Resolve ``(checksum_offset, layout_name)`` from structural layout, or ``None``.

    Refuses blank single-byte images, unmatched tails, and ambiguous all-0xFF
    256 KiB tails where 0x3FFFC vs 0x3FFF8 cannot be distinguished safely.
    """
    n = len(img)
    if n < 0x0C000 or img == img[0:1] * n:
        return None
    if n == 0x0C000:
        if (
            img[0x75F8:0x7600] == b'\xFF' * 8
            and _honda_keihin_id_at(img, 0x7601, nul_pad=True) is not None
        ):
            return 0x7600, 'm16c-cal-header-0x7600'
        return None
    if n == 0x0E000:
        tail = _honda_56k_tail_match(img)
        return (tail[0], tail[1]) if tail is not None else None
    if n in (0x10000, 0x18000):
        if _honda_keihin_id_at(img, 0x0001, nul_pad=True) is not None:
            return 0x0000, 'm16c-cal-header-0x0000'
        return None
    if n == 0x40000:
        half = _honda_half_256k_match(img)
        if half is not None:
            return half[0], half[1]
        mpc = _honda_mpc560_256k_match(img)
        if mpc is not None:
            return mpc[0], mpc[1]

    # Half-populated 1 MiB reads (e.g. VFR1200F MGE, CBR250RR K64-N01/N04) carry
    # an all-0xFF upper 512 KiB; the real checksum sits at 0x7FFF8, not 0xFFFF8.
    end = n // 2 if (n == 0x100000 and img[0x80000:] == b'\xFF' * 0x80000) else n

    # 1. [FF*8][cs][FF*3][AA*4] at active block end (handles cs == 0xFF, e.g. MGE-773;
    #    rejects anomalous non-FF bytes such as K64-R02 0x7FFF9 == 0x40).
    if (
        img[end - 16:end - 8] == b'\xFF' * 8
        and img[end - 7:end - 4] == b'\xFF' * 3
        and img[end - 4:end] == b'\xAA' * 4
    ):
        return end - 8, ('tail-end-8-aaaa' if end == n else 'half-tail-end-8-aaaa')

    if end != n:
        return None

    # 2. 256 KiB early CBR600RR MEE-612/622 & NL3-750: Keihin ID at 0x3FFC2,
    #    0x16 bytes of 0xFF, checksum at 0x3FFE0, then 0x1F bytes of 0xFF.
    if (
        n == 0x40000
        and _honda_keihin_id_at(img, end - 0x3E) is not None
        and img[end - 0x36:end - 0x20] == b'\xFF' * 0x16
        and img[end - 0x1F:end] == b'\xFF' * 0x1F
    ):
        return end - 0x20, 'tail-end-32-ff'

    # 3. 256 KiB images with a Keihin ID at 0x3FFDE and 0xFF trailer (no AAAA):
    #    2004-2005 CBR1000RR MEL and 2005-2006 CBR600RR MEE-F02 (MEEG10B, which
    #    shares the byte-for-byte identical 16 KiB M32R bootloader 76dd42ac...
    #    with MEL-613/643/672/772/D01) store the checksum at 0x3FFFC, whereas
    #    2012+ MGP/MJC stores it at 0x3FFF8. When 0x3FFE6..0x40000 is all 0xFF
    #    (checksum byte happens to equal 0xFF, e.g. stock MEE-F02), only
    #    disambiguate corroborated prefixes; refuse unknown prefixes rather than
    #    guessing between 0x3FFFC and 0x3FFF8.
    if n == 0x40000:
        tail_id = _honda_keihin_id_at(img, end - 0x22)
        if (
            tail_id is not None
            and img[end - 0x1A:end - 4] == b'\xFF' * 0x16
            and img[end - 3:end] == b'\xFF' * 3
        ):
            if img[end - 4] != 0xFF or tail_id.startswith(('MEL', 'MEEG')):
                return end - 4, 'tail-end-4-ff'
            if tail_id.startswith(('MGP', 'MJC')):
                return end - 8, 'tail-end-8-ff'
            return None

    # 4. Standard [FF*8][cs][FF*7] tail (MGP/MJC with cs != 0xFF, MGZ, MJE,
    #    MJW, MKH, MKN, ADV350).
    if img[end - 16:end - 8] == b'\xFF' * 8 and img[end - 7:end] == b'\xFF' * 7:
        return end - 8, 'tail-end-8-ff'
    return None


def _honda_identity(img: bytes | bytearray) -> str | None:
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
    """Verify the single-byte modulo-256 sum at the resolved Honda Keihin slot."""
    img = bytes(img)
    scope = _honda_scope(img)
    if scope is None:
        return None
    resolved = _honda_checksum_layout(img)
    if resolved is None:
        return None
    start, name = scope
    off, layout = resolved
    s = sum(img[start:len(img)]) & 0xFF
    return {'algorithm': 'honda_keihin', 'model': name, 'byte_sum_mod256': s,
            'scope_start': start, 'stored': img[off], 'checksum_offset': off,
            'checksum_layout': layout, 'ok': s == 0}


BOSCH_MSE8_BLOCK_SIZE = 0x40000
BOSCH_MSE8_FOOTER_REL = 0x3FFE0
BOSCH_MSE8_CRC_REL = 0x3FFF8
BOSCH_MSE8_FOOTER_SIG = bytes.fromhex('1234567812341008')
BOSCH_MSE8_XOR = 0xA18AFC77

BOSCH_MG1_SEED = 0x533F71C8
BOSCH_MG1_STEP = 0x40000
BOSCH_MG1_FILL_LEN = 0x15C
BOSCH_MG1_HEAD = bytes.fromhex('DEADBEEF')
BOSCH_MG1_FILL = bytes.fromhex('12345678')
BOSCH_MG1_MSE8_FOOTER = bytes.fromhex('12341008')
BOSCH_MG1_SIG_MARKER = b'\xFA' * 8
BOSCH_MG1_KEEP_BLOCK_LEN = 0x7F18
BOSCH_MG1_REPAIR_MODES: tuple[str, ...] = ('update', 'keep')

DELLORTO_IMAGE_SIZE = 0xC0000
DELLORTO_BLOCK_START = 0x80000
DELLORTO_CHECKSUM_OFFSET = 0x921FE
DELLORTO_PART_PREFIX = b'JL'
DELLORTO_SIGNATURE = b'DellOrto 32bit Engine Management System'

QH250_IMAGE_SIZE = 0x140000


def verify_bosch_mse6(img: bytes, scan_start=0x140000, scan_end=0x140400):
    """Structurally-found [start][end][cs][~cs] records; cs = BE16 word sum of region."""
    img = bytes(img)
    records = []
    limit = min(scan_end, len(img) - 16)
    for off in range(scan_start, limit + 1, 4):
        cs, ncs = _be32(img, off + 8), _be32(img, off + 12)
        if cs ^ ncs != 0xFFFFFFFF:
            continue
        start, end = _be32(img, off), _be32(img, off + 4)
        if not (0 <= start < end < len(img) and end - start >= 0x1000):
            continue
        # Matches upstream bosch_mse6_checksum.py / bosch-mse6.js:
        # ``for off in range(start, end, 2)`` (odd inclusive end includes the
        # word ending at ``end``; even end never reads a byte past ``end``).
        computed = sum(_be16(img, i) for i in range(start, end, 2)) & 0xFFFFFFFF
        records.append({'algorithm': 'bosch_mse6', 'record_offset': off,
                        'start': start, 'end': end, 'stored': cs,
                        'computed': computed, 'ok': cs == computed})
    return records


def verify_bosch_mse8(img: bytes):
    """256 KB cal block via footer signature at block+0x3FFE0; CRC32 ^ 0xA18AFC77 at +0x3FFF8."""
    img = bytes(img)
    pos = img.find(BOSCH_MSE8_FOOTER_SIG)
    while pos != -1:
        base = pos - BOSCH_MSE8_FOOTER_REL
        if base >= 0 and base + BOSCH_MSE8_BLOCK_SIZE <= len(img):
            stored = _be32(img, base + BOSCH_MSE8_CRC_REL)
            computed = (
                zlib.crc32(img[base:base + BOSCH_MSE8_CRC_REL]) ^ BOSCH_MSE8_XOR
            ) & 0xFFFFFFFF
            return {'algorithm': 'bosch_mse8', 'block': base,
                    'checksum_offset': base + BOSCH_MSE8_CRC_REL, 'stored': stored,
                    'computed': computed, 'ok': stored == computed}
        pos = img.find(BOSCH_MSE8_FOOTER_SIG, pos + 1)
    return None


def _bosch_mg1_keep_slot(img: bytes | bytearray, base: int, fill_start: int) -> int | None:
    """Return the 4-byte slot immediately before the block's first ``FA*8`` marker.

    Requires ``marker >= base + 8`` so the slot stays strictly past the 4-byte
    ``DEADBEEF`` header at ``[base, base + 4)`` and strictly before the
    ``0x15C``-byte ``12345678`` fill.
    """
    marker = bytes(img).find(BOSCH_MG1_SIG_MARKER, base, fill_start)
    return marker - 4 if marker >= base + 8 else None


def _bosch_mg1_compensate(buf: bytearray, base: int, end: int, slot: int, target: int) -> None:
    """Adjust the 4 bytes at ``slot`` in-place so the MG1 block CRC-32 equals ``target``.

    IEEE CRC-32 with a fixed seed is affine over GF(2) and its degree-32
    generator has constant term 1, so flipping the 32 bits at ``slot`` spans
    all 32-bit CRC syndromes uniquely.
    """
    want = target & 0xFFFFFFFF
    with memoryview(buf) as mv:
        prefix = zlib.crc32(mv[base:slot], BOSCH_MG1_SEED) & 0xFFFFFFFF
        current = zlib.crc32(mv[slot:end], prefix) & 0xFFFFFFFF
        delta = current ^ want
        if delta == 0:
            return
        pivots: dict[int, tuple[int, int]] = {}
        for bit in range(32):
            byte_off = slot + (bit >> 3)
            bit_mask = 1 << (bit & 7)
            mv[byte_off] ^= bit_mask
            syndrome = (zlib.crc32(mv[slot:end], prefix) & 0xFFFFFFFF) ^ current
            mv[byte_off] ^= bit_mask
            vec = 1 << bit
            while syndrome:
                lead = syndrome.bit_length() - 1
                piv = pivots.get(lead)
                if piv is None:
                    pivots[lead] = (syndrome, vec)
                    break
                syndrome ^= piv[0]
                vec ^= piv[1]
        solution = 0
        rem = delta
        while rem:
            lead = rem.bit_length() - 1
            piv = pivots.get(lead)
            if piv is None:
                raise ValueError('bosch_mg1 keep mode: could not solve CRC-32 compensation word')
            rem ^= piv[0]
            solution ^= piv[1]
        for bit in range(32):
            if (solution >> bit) & 1:
                mv[slot + (bit >> 3)] ^= 1 << (bit & 7)
        if (zlib.crc32(mv[slot:end], prefix) & 0xFFFFFFFF) != want:
            raise ValueError('bosch_mg1 keep mode: compensated CRC-32 self-check failed')


def verify_bosch_mg1(img: bytes):
    """DEADBEEF blocks on 256 KB boundaries; custom-init CRC-32 == zlib.crc32(block, 0x533F71C8)."""
    img = bytes(img)
    records = []
    pos = img.find(BOSCH_MG1_FILL)
    while pos != -1:
        end = pos
        while img[end:end + 4] == BOSCH_MG1_FILL:
            end += 4
        if (
            end - pos == BOSCH_MG1_FILL_LEN
            and end + 4 <= len(img)
            and img[end:end + 4] != BOSCH_MG1_MSE8_FOOTER
        ):
            base = (pos // BOSCH_MG1_STEP) * BOSCH_MG1_STEP
            while base >= 0 and img[base:base + 4] != BOSCH_MG1_HEAD:
                base -= BOSCH_MG1_STEP
            if base >= 0:
                stored = _be32(img, end)
                computed = zlib.crc32(img[base:end], BOSCH_MG1_SEED) & 0xFFFFFFFF
                keep_slot = _bosch_mg1_keep_slot(img, base, pos)
                keep_eligible = keep_slot is not None and (
                    img[keep_slot:keep_slot + 4] == b'\x00\x00\x00\x00'
                    or (end - base) == BOSCH_MG1_KEEP_BLOCK_LEN
                )
                records.append({
                    'algorithm': 'bosch_mg1',
                    'block': base,
                    'crc_offset': end,
                    'stored': stored,
                    'computed': computed,
                    'ok': stored == computed,
                    'keep_slot': keep_slot,
                    'keep_eligible': keep_eligible,
                })
        pos = img.find(BOSCH_MG1_FILL, max(end, pos + 1))
    return records


def verify_dellorto(img: bytes):
    """BE16 one's complement of byte sum 0x80000..0x921FD at 0x921FE."""
    img = bytes(img)
    if (
        len(img) != DELLORTO_IMAGE_SIZE
        or img[DELLORTO_BLOCK_START:DELLORTO_BLOCK_START + 2] != DELLORTO_PART_PREFIX
        or DELLORTO_SIGNATURE not in img
    ):
        return None
    s = sum(img[DELLORTO_BLOCK_START:DELLORTO_CHECKSUM_OFFSET]) & 0xFFFF
    stored = _be16(img, DELLORTO_CHECKSUM_OFFSET)
    computed = (~s) & 0xFFFF
    return {'algorithm': 'dellorto', 'checksum_offset': DELLORTO_CHECKSUM_OFFSET,
            'stored': stored, 'computed': computed, 'ok': stored == computed}


def verify_qh250(img: bytes):
    """BE16 words 0x0000..0x7FEF sum to 0; checksum at 0x7FEE; block ends 55 54 AA 45."""
    img = bytes(img)
    if (
        len(img) != QH250_IMAGE_SIZE
        or img[0:2] != b'\xAA\xAA'
        or img[0x7FFC:0x8000] != b'\x55\x54\xAA\x45'
    ):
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
    buf = bytearray(img)
    if len(buf) != IAW7SM_IMAGE_SIZE:
        raise ValueError(f'7SM image must be exactly {IAW7SM_IMAGE_SIZE:#x} bytes')
    buf[IAW7SM_SUM_OFFSET:IAW7SM_INV_OFFSET + 2] = b'\x00\x00\x00\x00'
    total = _iaw7sm_sum(bytes(buf))
    buf[IAW7SM_SUM_OFFSET:IAW7SM_SUM_OFFSET + 2] = total.to_bytes(2, 'little')
    buf[IAW7SM_INV_OFFSET:IAW7SM_INV_OFFSET + 2] = ((0xFFFF - total) & 0xFFFF).to_bytes(2, 'little')
    return bytes(buf)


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
    Refuses images of the wrong size or without the FA 00 cold jump vector
    at 0xFFFE: the writer rejects both before touching the checksum."""
    buf = bytearray(img)
    if len(buf) != IAW15X_IMAGE_SIZE:
        raise ValueError(f'15x image must be exactly {IAW15X_IMAGE_SIZE:#x} bytes')
    if buf[IAW15X_MARKER_OFFSET:IAW15X_MARKER_OFFSET + 2] != IAW15X_MARKER:
        raise ValueError('15x image lacks the FA 00 cold jump vector at 0xFFFE')
    computed = _iaw15x_sum(bytes(buf))
    target = _be16(buf, IAW15X_TARGET_OFFSET)
    if computed != target:
        old = _be16(buf, IAW15X_CORRECTION_OFFSET)
        new = (old + target - computed) & 0xFFFF
        buf[IAW15X_CORRECTION_OFFSET:IAW15X_CORRECTION_OFFSET + 2] = new.to_bytes(2, 'big')
    return bytes(buf)


# ---- Opt-in repair (author-confirmed; local file images only) -------------

def repair_yamaha_mt(img: bytes) -> bytes:
    """Write the checksum word, or refuse an image that is not a Yamaha MT one."""
    buf = bytearray(img)
    n = len(buf)
    if n not in YAMAHA_MT_TARGETS:
        # Indexing the target table by size without checking it raised KeyError
        # for every other image, which is a crash rather than a refusal.
        raise ValueError(
            f"a {n}-byte image is not a Yamaha MT image; the two sizes this "
            "checksum is confirmed for are 1 MiB (0x5AA5) and 896 KiB (0xE81F)")
    layout = _yamaha_mt_layout(buf)
    if layout is None:
        raise ValueError(
            "image is not a Yamaha MT image; expected an 8-char alphanumeric "
            "software ID with 'Y' at end-12 and trailer bytes 64 02 at end-6")
    loc, target = layout
    base = sum(_be16(buf, i) for i in range(0, n, 2) if i != loc) & 0xFFFF
    v = (target - base) & 0xFFFF
    buf[loc], buf[loc + 1] = v >> 8, v & 0xFF
    return bytes(buf)


def repair_honda_keihin(img: bytes) -> bytes:
    """Rewrite the structurally resolved Honda Keihin checksum byte so the sum is 0.

    Only the single byte returned by ``_honda_checksum_layout`` is touched.
    Blank images, unidentified sizes, and files whose tail/header does not match
    a known Honda Keihin layout are returned untouched.
    """
    buf = bytearray(img)
    scope = _honda_scope(buf)
    if scope is None:
        return bytes(buf)
    resolved = _honda_checksum_layout(buf)
    if resolved is None:
        return bytes(buf)
    start, _name = scope
    off, _layout = resolved
    buf[off] = 0
    buf[off] = (-sum(buf[start:len(buf)])) & 0xFF
    return bytes(buf)


def repair_bosch_mse6(img: bytes, scan_start=0x140000, scan_end=0x140400) -> bytes:
    buf = bytearray(img)
    for rec in verify_bosch_mse6(bytes(buf), scan_start, scan_end):
        if not rec['ok']:
            off = rec['record_offset']
            buf[off + 8:off + 12] = rec['computed'].to_bytes(4, 'big')
            buf[off + 12:off + 16] = (~rec['computed'] & 0xFFFFFFFF).to_bytes(4, 'big')
    return bytes(buf)


def repair_bosch_mse8(img: bytes) -> bytes:
    buf = bytearray(img)
    r = verify_bosch_mse8(bytes(buf))
    if r and not r['ok']:
        base = r['block']
        buf[base + 0x3FFF8:base + 0x3FFFC] = (r['computed'] & 0xFFFFFFFF).to_bytes(4, 'big')
    return bytes(buf)


def repair_bosch_mg1(img: bytes, *, mode: str = 'update') -> bytes:
    """Repair mismatched Bosch MG1 block CRCs in ``update`` (default) or ``keep`` mode.

    * ``update`` rewrites the big-endian CRC-32 immediately after the ``12345678`` fill.
    * ``keep`` preserves the stored CRC-32 and solves the 4-byte compensating word
      immediately before the block's first ``FA*8`` signature marker; refuses any
      mismatched block whose slot is absent or neither zero-filled nor part of a
      ``0x7F18``-byte block (matching ``NetworkDir/moto-ecu-checksum@0849357fbd``).
    """
    if mode not in BOSCH_MG1_REPAIR_MODES:
        raise ValueError(
            f'unknown Bosch MG1 repair mode {mode!r}; expected one of {BOSCH_MG1_REPAIR_MODES}'
        )
    buf = bytearray(img)
    for rec in verify_bosch_mg1(bytes(buf)):
        if rec['ok']:
            continue
        if mode == 'keep':
            slot = rec['keep_slot']
            if slot is None or not rec['keep_eligible']:
                raise ValueError(
                    'bosch_mg1 keep mode: no eligible free 4-byte slot before the FA*8 '
                    f'signature marker in block 0x{rec["block"]:X}; use mode="update"'
                )
            _bosch_mg1_compensate(buf, rec['block'], rec['crc_offset'], slot, rec['stored'])
        else:
            buf[rec['crc_offset']:rec['crc_offset'] + 4] = rec['computed'].to_bytes(4, 'big')
    return bytes(buf)


def repair_dellorto(img: bytes) -> bytes:
    raw = bytes(img)
    if verify_dellorto(raw) is None:
        return raw
    buf = bytearray(raw)
    s = sum(buf[DELLORTO_BLOCK_START:DELLORTO_CHECKSUM_OFFSET]) & 0xFFFF
    buf[DELLORTO_CHECKSUM_OFFSET:DELLORTO_CHECKSUM_OFFSET + 2] = ((~s) & 0xFFFF).to_bytes(2, 'big')
    return bytes(buf)


def repair_qh250(img: bytes) -> bytes:
    raw = bytes(img)
    if verify_qh250(raw) is None:
        return raw
    buf = bytearray(raw)
    others = sum(_be16(buf, i) for i in range(0, 0x7FF0, 2) if i != 0x7FEE) & 0xFFFF
    buf[0x7FEE:0x7FF0] = ((-others) & 0xFFFF).to_bytes(2, 'big')
    return bytes(buf)


def repair_italjet_suzuki(img: bytes) -> bytes:
    buf = bytearray(img)
    loc = _find_italjet_suzuki_loc(buf)
    if loc < 0:
        return bytes(buf)
    v = _compute_italjet_suzuki(buf, loc)
    buf[loc:loc + 2] = v.to_bytes(2, 'little')
    buf[loc + 2:loc + 4] = (~v & 0xFFFF).to_bytes(2, 'little')
    return bytes(buf)


def repair_continental_m3c(img: bytes) -> bytes:
    buf = bytearray(img)
    descriptors = _find_continental_m3c(buf)
    if not descriptors:
        return bytes(buf)
    # Two passes in case one segment's range covers another segment's CRC word.
    for _ in range(2):
        for d in descriptors:
            v = _crc16_modbus(buf, d['ranges'])
            buf[d['offset']:d['offset'] + 2] = v.to_bytes(2, 'big')
    return bytes(buf)


def _is_triumph_keihin_candidate(img: bytes | bytearray | memoryview) -> bool:
    if len(img) < 34:
        return False
    magic = int.from_bytes(img[:4], 'little')
    return (magic & 0xFFFFFFF0) == 0x18041360 and img[0] == 103


def verify_triumph_keihin_hex(img: bytes | bytearray | memoryview) -> list[dict]:
    """Verify a Triumph Keihin TuneECU ``.hex`` container (header type 103)."""
    if not _is_triumph_keihin_candidate(img):
        return []
    from .xdfs.triumph import triumph_keihin as tk

    try:
        report = tk.verify_checksums(bytes(img))
    except ValueError:
        return []
    rec = report.as_dict()
    rec['checksum_offset'] = (
        report.plaintext_checksum_spans[0][0]
        if report.plaintext_checksum_spans
        else 14
    )
    return [rec]


def repair_triumph_keihin_hex(img: bytes | bytearray | memoryview) -> bytes:
    """Repair calibration footer, header[14:16], and trailer sums on a ``.hex``."""
    raw = bytes(img)
    if not _is_triumph_keihin_candidate(raw):
        return raw
    from .xdfs.triumph import triumph_keihin as tk

    try:
        return tk.repair_checksums(raw)
    except ValueError:
        return raw


def verify_suzuki_denso_m32r(img: bytes | bytearray | memoryview) -> dict | None:
    """Verify the 0xFFFF8 BE16 sum-to-0x5AA5 checksum on a 1 MiB Suzuki M32R dump."""
    from . import suzuki_denso as sd

    return sd.checksum_record(img)


def repair_suzuki_denso_m32r(img: bytes | bytearray | memoryview) -> bytes:
    """Repair the 0xFFFF8 BE16 checksum word on a 1 MiB Suzuki Denso M32R dump."""
    from . import suzuki_denso as sd

    return sd.repair_checksum(img)


def verify_suzuki_denso_sh(img: bytes | bytearray | memoryview) -> dict | None:
    """Verify the 0x3FFF8 BE16 sum-to-0x5AA5 checksum on a 256 KiB Suzuki SH dump."""
    from . import suzuki_denso_sh as sds

    return sds.checksum_record(img)


def repair_suzuki_denso_sh(img: bytes | bytearray | memoryview) -> bytes:
    """Repair the 0x3FFF8 BE16 checksum word on a 256 KiB Suzuki Denso SH dump."""
    from . import suzuki_denso_sh as sds

    return sds.repair_checksum(img)


def verify_suzuki_denso_rh850(img: bytes | bytearray | memoryview) -> dict | None:
    """Verify Field 1 CRC-16 and Field 3a/3b 32-bit sums on a 2 MiB Suzuki RH850 dump."""
    from . import suzuki_denso_rh850 as sdr

    return sdr.checksum_record(img)


def repair_suzuki_denso_rh850(img: bytes | bytearray | memoryview) -> bytes:
    """Repair Field 1 (0x1FFAFE) and Field 3 (0x1FFEF8..0x1FFEFF) on a plaintext 2 MiB RH850 dump."""
    from . import suzuki_denso_rh850 as sdr

    return sdr.repair_checksum(img)


def verify_yamaha_denso_rh850(img: bytes | bytearray | memoryview) -> dict | None:
    """Verify PBL zero-sum, boot stamps, and 0xBFBFC sum32be on a 1 MiB Yamaha RH850 dump."""
    from . import yamaha_denso_rh850 as ydr

    return ydr.checksum_record(img)


def repair_yamaha_denso_rh850(img: bytes | bytearray | memoryview) -> bytes:
    """Repair only the 4-byte BE32 word at 0xBFBFC on a 1 MiB Yamaha RH850 dump."""
    from . import yamaha_denso_rh850 as ydr

    return ydr.repair_checksum(img)


_YAMAHA_RL78_SIZE = 0x6C00  # 27,648 B calibration slice (flash 0x3000..0x9BFF)
_YAMAHA_RL78_BASE = 0x3000
_YAMAHA_RL78_ID_START = 0x0002
_YAMAHA_RL78_ID_END = 0x0022
_YAMAHA_RL78_DIR_START = 0x0026
_YAMAHA_RL78_TRAILER_OFF = 0x6BFE


def verify_yamaha_rl78(img: bytes | bytearray | memoryview) -> dict | None:
    """Verify the header u16le word sum on a 27,648-byte Yamaha RL78 R5F10PLH slice.

    Recognises ``0x6C00``-byte calibration slices (flash base ``0x3000``) strictly
    by their NUL-padded ASCII calibration ID at ``0x0002..0x0021`` and their
    duplicated ``u32le`` ``(n_3d, n_2d)`` pointer directory at ``0x0022``::

        0x0000..0x0001  u16le checksum = sum_u16le(data[0x0002:0x6C00]) & 0xFFFF
        0x0002..0x0021  32-byte NUL-padded printable ASCII calibration ID
        0x0022..0x0025  (u16le n_3d, u16le n_2d)
        0x0026..        n_3d 3D map ptrs + n_2d 2D curve ptrs (u32le, base 0x3000)
        +0..+7          (u32le scalar_ptr, u32le dup_table_ptr)
        +8..            byte-identical second copy of the (n_3d + n_2d) ptrs
        0x6BFE..0x6BFF  u16le trailing word (included in sum; role unresolved)

    Verify-only: repair is refused until the role of the trailing ``0x6BFE``
    word (compensation word vs secondary checksum) is proven from a full
    bootloader ROM.
    """
    data = bytes(img)
    if len(data) != _YAMAHA_RL78_SIZE:
        return None
    raw_id = data[_YAMAHA_RL78_ID_START:_YAMAHA_RL78_ID_END]
    if b'\x00' not in raw_id:
        return None
    id_bytes, pad_bytes = raw_id.split(b'\x00', 1)
    if not (4 <= len(id_bytes) <= 31) or any(b != 0 for b in pad_bytes):
        return None
    if any(not (0x21 <= b <= 0x7E) for b in id_bytes):
        return None
    n_3d, n_2d = struct.unpack_from('<HH', data, _YAMAHA_RL78_ID_END)
    total_ptrs = n_3d + n_2d
    if not (1 <= n_3d <= 256 and 1 <= n_2d <= 256):
        return None
    tbl_bytes = total_ptrs * 4
    mid = _YAMAHA_RL78_DIR_START + tbl_bytes
    dup_off = mid + 8
    body_min = dup_off + tbl_bytes
    if body_min >= _YAMAHA_RL78_TRAILER_OFF:
        return None
    scalar_ptr, dup_ptr = struct.unpack_from('<II', data, mid)
    if dup_ptr != _YAMAHA_RL78_BASE + dup_off:
        return None
    ptrs1 = data[_YAMAHA_RL78_DIR_START:mid]
    ptrs2 = data[dup_off:body_min]
    if ptrs1 != ptrs2:
        return None
    ptrs = struct.unpack(f'<{total_ptrs}I', ptrs1)
    prev = _YAMAHA_RL78_BASE + body_min - 2
    max_ptr = _YAMAHA_RL78_BASE + _YAMAHA_RL78_TRAILER_OFF
    for ptr in ptrs:
        if ptr <= prev or ptr >= max_ptr or (ptr & 1):
            return None
        prev = ptr
    if scalar_ptr <= prev or scalar_ptr >= max_ptr or (scalar_ptr & 1):
        return None
    stored = struct.unpack_from('<H', data, 0)[0]
    computed = sum(struct.unpack('<13823H', data[2:])) & 0xFFFF
    trailer_word = struct.unpack_from('<H', data, _YAMAHA_RL78_TRAILER_OFF)[0]
    trailer_padded = all(b == 0xFF for b in data[_YAMAHA_RL78_TRAILER_OFF - 16:_YAMAHA_RL78_TRAILER_OFF])
    cal_id = id_bytes.decode('ascii')
    note = (
        'Header checksum matches u16le sum of [0x0002, 0x6C00).'
        if stored == computed
        else (
            'Header checksum mismatch; bytes before 0x6BFE are non-0xFF '
            '(e.g. code spliced into 0x4C00..0x6BFF) rather than standard 0xFF padding.'
            if not trailer_padded
            else 'Header checksum mismatch (stale/un-rechecksummed edit or altered ID).'
        )
    )
    return {
        'algorithm': 'yamaha_rl78',
        'cal_id': cal_id,
        'checksum_offset': 0,
        'stored': stored,
        'computed': computed,
        'trailer_offset': _YAMAHA_RL78_TRAILER_OFF,
        'trailer_word': trailer_word,
        'trailer_padded': trailer_padded,
        'n_3d': n_3d,
        'n_2d': n_2d,
        'scalar_offset': scalar_ptr - _YAMAHA_RL78_BASE,
        'flash_base': _YAMAHA_RL78_BASE,
        'ok': stored == computed,
        'repairable': False,
        'note': note,
    }


def verify_honda_shindengen(img: bytes | bytearray | memoryview) -> dict | None:
    """Verify a 256 KiB / 384 KiB Honda Shindengen ACG V850/RH850 dump."""
    from . import honda_shindengen as hs

    return hs.checksum_record(img)


def repair_honda_shindengen(img: bytes | bytearray | memoryview) -> bytes:
    """Repair only the unique 4-byte LE32 compensating slot on a Honda Shindengen dump."""
    from . import honda_shindengen as hs

    return hs.repair_checksum(img)


def verify_harley_delphi(img: bytes | bytearray | memoryview) -> dict | None:
    """Verify a Harley-Davidson Delphi CAN/J1850 raw dump or Centurion ``.ori``."""
    from . import harley_delphi as hd

    return hd.checksum_record(img)


def repair_harley_delphi(img: bytes | bytearray | memoryview) -> bytes:
    """Repair ``BLK2`` (and ``BLK1``) checksums on a Harley-Davidson Delphi image."""
    from . import harley_delphi as hd

    return hd.repair_checksum(img)


def verify_ktm_keihin_hex(img: bytes | bytearray | memoryview) -> list[dict]:
    """Verify a KTM Keihin TuneECU ``.hex`` container (header type 97)."""
    from . import ktm_keihin as kk

    return kk.checksum_record(img)


def repair_ktm_keihin_hex(img: bytes | bytearray | memoryview) -> bytes:
    """Repair calibration footer (``cal_end - 2``) and trailer sums on a KTM ``.hex``."""
    from . import ktm_keihin as kk

    return kk.repair_checksum_safe(img)


def verify_sagem_tuneecu_hex(img: bytes | bytearray | memoryview) -> list[dict]:
    """Verify a Sagem MC1000/MC2000 TuneECU ``.hex`` container (header type 100)."""
    from . import sagem_tuneecu as st

    return st.checksum_record(img)


def repair_sagem_tuneecu_hex(img: bytes | bytearray | memoryview) -> bytes:
    """Repair ``header[14:16]`` and trailer sums on a Sagem TuneECU ``.hex``."""
    from . import sagem_tuneecu as st

    return st.repair_checksum_safe(img)


def verify_delphi_mt05_2(img: bytes | bytearray | memoryview) -> list[dict]:
    """Verify boot/calibration/application checksums on a 256 KiB Delphi MT05.2 dump."""
    from . import delphi_mt05 as mt05

    return mt05.checksum_records(img)


def repair_delphi_mt05_2(img: bytes | bytearray | memoryview) -> bytes:
    """Repair only the 0x0AFFE LE16 calibration checksum on a 256 KiB Delphi MT05.2 dump."""
    from . import delphi_mt05 as mt05

    return mt05.repair_checksum_safe(img)


def verify_walbro_tuneecu_hex(img: bytes | bytearray | memoryview) -> list[dict]:
    """Verify a Walbro ECUA-1 (Benelli) TuneECU ``.hex`` container (header type 104)."""
    from . import walbro_tuneecu as wt

    return wt.checksum_record(img)


def repair_walbro_tuneecu_hex(img: bytes | bytearray | memoryview) -> bytes:
    """Repair the dual ``u32le`` trailer sums on a Walbro ECUA-1 TuneECU ``.hex``."""
    from . import walbro_tuneecu as wt

    return wt.repair_checksum_safe(img)


_TUNEECU_HEX_FAMILIES = (
    'triumph_keihin_hex',
    'ktm_keihin_hex',
    'sagem_tuneecu_hex',
    'walbro_tuneecu_hex',
)


def _compare_view(family: str, data: bytes) -> bytes | None:
    if family not in _TUNEECU_HEX_FAMILIES:
        return data
    from .xdfs.triumph import triumph_keihin as tk

    try:
        return tk.decrypt(data)
    except ValueError:
        return None


_DEFAULT_SOURCE = (
    'https://github.com/NetworkDir/moto-ecu-checksum/tree/'
    '0849357fbdee09779a8b1a910ee3cc29e03325e3'
)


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
    'triumph_keihin_hex': repair_triumph_keihin_hex,
    'suzuki_denso_m32r': repair_suzuki_denso_m32r,
    'suzuki_denso_sh': repair_suzuki_denso_sh,
    'suzuki_denso_rh850': repair_suzuki_denso_rh850,
    'yamaha_denso_rh850': repair_yamaha_denso_rh850,
    'honda_shindengen': repair_honda_shindengen,
    'harley_delphi': repair_harley_delphi,
    'ktm_keihin_hex': repair_ktm_keihin_hex,
    'sagem_tuneecu_hex': repair_sagem_tuneecu_hex,
    'delphi_mt05_2': repair_delphi_mt05_2,
    'walbro_tuneecu_hex': repair_walbro_tuneecu_hex,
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
    'triumph_keihin_hex': verify_triumph_keihin_hex,
    'suzuki_denso_m32r': verify_suzuki_denso_m32r,
    'suzuki_denso_sh': verify_suzuki_denso_sh,
    'suzuki_denso_rh850': verify_suzuki_denso_rh850,
    'yamaha_denso_rh850': verify_yamaha_denso_rh850,
    'honda_shindengen': verify_honda_shindengen,
    'harley_delphi': verify_harley_delphi,
    'ktm_keihin_hex': verify_ktm_keihin_hex,
    'sagem_tuneecu_hex': verify_sagem_tuneecu_hex,
    'delphi_mt05_2': verify_delphi_mt05_2,
    'walbro_tuneecu_hex': verify_walbro_tuneecu_hex,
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

#: Families with a verified *in-image* stored checksum that can return a real
#: ``ok`` verdict, yet have **no** repairer because an additional in-image word
#: (or bootloader contract) is not yet proven from firmware disassembly. They
#: are included in ``verify_image()`` and ``inspect_and_propose()`` (with
#: ``repairable=False``), omitted from ``VERIFIERS``/``REPAIRERS`` and
#: ``proposals()``, and refused by ``repair=true`` API requests.
VERIFY_ONLY = {
    'yamaha_rl78': verify_yamaha_rl78,
}


ALGORITHM_METADATA = {
    'yamaha_mt': {
        'label': 'Yamaha MT series (1 MiB 0x5AA5 / 896 KiB 0xE81F word sum)',
        'tested': 'MT-25 2019, MT-07 2014-2021, MT-09 SP 2019',
        'caveat': 'Only the whole-image 16-bit word sum at end-8 is updated; cryptographic signatures and fitment are not verified.',
    },
    'yamaha_denso_rh850': {
        'label': 'Yamaha Denso RH850 1 MiB padded (PBL zero-sum + 0xBFBFC sum32be 0x5AA55AA5)',
        'tested': (
            'Verified on both public 1 MiB padded Yamaha Aerox 155 VVA Connected dumps '
            '(none bundled; 768 KiB active + 256 KiB 0xFF tail): '
            'BBP-H594A-01 STD 3X30Y051 / BBP1 (SHA-256 cac271d6..., @0xBFBFC=0x90A34F23, '
            'PBL @0x0FFFC=0x3B62D811) and BBP-H594A-11 ABS 3X30Y061 / BBP2 '
            '(SHA-256 ea391447..., @0xBFBFC=0x1C413EFC). The 23 bytes differing between '
            '-01 and -11 balance exactly to zero modulo 2^32 at 0xBFBFC.'
        ),
        'confirmation': (
            'Confirmed directly in RH850 machine code: routine 0x52BE0 (called from '
            '0x5D276) uses the firmware only four bsw instructions to compute '
            'sum32be[0x00000..0x000BFDFF] and 0x5D27A compares the result to 0x5AA55AA5; '
            '0x45A8E/0x46532 performs the same sum incrementally via 0x15310. PBL routine '
            '0x0531E/0x0530A checks the three LE32 boot stamps at 0xBF9F8 (0x5AA5A55A), '
            '0xBF9FC (0xA55A5AA5), and 0xBFE00 (0x5AA5A55A) plus the entry pointer at 0xBFDE0.'
        ),
        'caveat': (
            'Distinct from yamaha_mt (BE16 whole-image sum at end-8). Only registered '
            'BBP-H594A-01/-11 1 MiB padded reads with an all-0xFF [0xC0000..0x100000) tail '
            'are accepted (trimmed 768 KiB reads are refused). Only the 4 bytes at 0xBFBFC '
            'are repaired; PBL [0x00000..0x10000) is read-only and a non-zero PBL sum or '
            'altered boot stamp blocks repair. Code flash [0x10000..0x7DD77] was identical '
            'between -01 and -11; hardware_tested=false, flash_ready=false.'
        ),
        'source': (
            'https://github.com/kaivyy/ApexECUVault/tree/'
            '9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b'
        ),
    },
    'yamaha_rl78': {
        'label': 'Yamaha RL78/F13 R5F10PLH 27,648 B calibration (verify-only, u16le sum @0x0000)',
        'tested': (
            'Verified on 14 public 27,648-byte (0x6C00) Yamaha RL78 R5F10PLH dumps '
            '(12 unique SHA-256s; none bundled) from m44rif/FILE-BIN-YAMAHA-RL78-R5F10PLH '
            '(also mirrored in ApexECUVault@9fb8f2f5): 9/14 files (7/12 unique) match '
            'u16le[0:2] == sum_u16le[2:0x6C00] mod 2^16 exactly (GRANDE_B8A0 0x1B21, '
            'GRANDE_B8A1 0x5FAB, GRANDE_B8B0 + 2 byte-identical copies 0x17CF, '
            'GRANDE_B8B1_41 0xEF3D, MX_KING_2PV1 0x4FF9, MX_KING_BKV1 0x0B79, '
            'WR155_B3M0 0x9C7F); an 8th (GRANDE_B8A1-40, 0x67EE) matches once its '
            '2-byte ASCII edit 081A->075A (+0x00FC) is reverted. The remaining 4 '
            'mismatch: MT_15_B8D0/BHM0 splice 8 KiB of RL78 code into 0x4C00..0x6BFF '
            '(trailer_padded=False), while MX_KING_B5V0 and YZF-R125_B5G0 carry stale '
            'checksums matching the upstream README notice. All 12/12 pass the '
            'duplicated (n_3d, n_2d) pointer-directory check at 0x0022 (base 0x3000).'
        ),
        'confirmation': (
            'Empirical 16-bit LE word-sum verification across 8 independent public '
            'images (7 exact + 1 exact on reverting 081A->075A); no full 192 KiB '
            'R5F10PLH bootloader ROM has been disassembled yet.'
        ),
        'caveat': (
            'Verify-only: repair is refused because every 0xFF-padded dump carries a '
            'non-0xFFFF u16le trailing word at 0x6BFE (included in the sum) whose role '
            '(compensation word holding 0x0000 fixed vs independent secondary checksum) '
            'is not yet proven from bootloader disassembly. Distinct from yamaha_mt '
            '(BE16 sum), yamaha_denso_rh850 (1 MiB Aerox), and 32 KiB Yamaha M16C '
            '2PV0 (0x8000, sum_u16le == 0x87A6, compensation word @0x3BFE, no public '
            'binary yet). hardware_tested=false, flash_ready=false.'
        ),
        'source': (
            'https://github.com/m44rif/FILE-BIN-YAMAHA-RL78-R5F10PLH/tree/'
            '39bddd56747cc9ff3f7b77702733b56b9ef1f051'
        ),
    },
    'honda_shindengen': {
        'label': 'Honda Shindengen ACG V850/RH850 256/384 KiB (whole-image sum32le == 0)',
        'tested': (
            'Verified on 6 public stock Honda 30400-* dumps (none bundled): 3x 256 KiB RH850 '
            'BeAT 110 eSP (30400-K1A-N01/N11/N12, slot 0x3BF1C) and 3x 384 KiB V850 '
            '(PCX 150 30400-K97G-N01 slot 0x1C33C, N31 slot 0x1C354; Vario 125 30400-K60R-B71 '
            'slot 0x1BF70). Between K1A-N11 and K1A-N12 (209 differing bytes), the outside-slot '
            'u32le delta (0x6EBE5918) and 0x3BF1C delta (0x9141A6E8) sum to 0 mod 2^32.'
        ),
        'confirmation': (
            'Confirmed directly in V850/RH850 machine code: K1A boot loop 0x0140A..0x014B6 '
            '(r28=0x40000 @0x008EC) and app loop 0x140B0..0x14132 (0x10004 check @0x14122); '
            'PCX-N01 boot loop 0x04DB8..0x04EA8 and app loop 0x180CC..0x1813C (0x10004 check '
            '@0x1813C). PCX-N01 0x36C3C (sum16 +/- xor16) populates a live OBD-II Mode 09 PID 06 '
            'CVN buffer (0x49 0x06 0x01 @0x34B08), not a stored-checksum gate.'
        ),
        'caveat': (
            'Distinct from honda_keihin (38770-* and 30400-K61-601 PPC BAM). Requires size '
            '256 KiB or 384 KiB, jr32 reset vector (0x02E0), 0xA5A5A5A5 @0x10000, bypass flag '
            '0x10004 == 0x00, 0x5A5A5A5A @len-4, SH850/SV850 stamp or 91 91 0D 00 marker, and '
            'a unique 4-byte-aligned compensating slot anchor inside [0x10008, len-32). Only '
            'the 4-byte slot is rewritten; bootloader [0x00000, 0x10000) is read-only and '
            'non-zero 0x10004 bypass bytes are refused. hardware_tested=false, flash_ready=false.'
        ),
        'source': (
            'https://github.com/kaivyy/ApexECUVault/tree/'
            '9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b'
        ),
    },
    'harley_delphi': {
        'label': 'Harley-Davidson Delphi CAN/J1850 & Centurion .ori (u16be -sum8 / early +sum8)',
        'tested': (
            'Verified 25/25 blocks across 9 external public Centurion .ori files (no customer '
            'files or VINs bundled): 5 CAN 168,189 B files for ECM 41000057 (cal_ver 617 '
            '41000184F, 41000210C, FP3:15T1031900; 2x cal_ver 621 621SGH203-01), 3 J1850 '
            '67,952 B files (32498-05/34245-10: 34232-06, 127NG002-000, 34427-10C), and '
            '1 early J1850 65,904 B MC68HC912 file (32772-01, cal_ver 105 BHB10503-000, '
            'SHA-256 5cdbdc37..., BLK2 @0x7D71 = 0x41FB). Also covers unpacked raw CAN '
            '160 KiB cal / 16 KiB BLK2 tune, raw J1850 64 KiB cal / 2 KiB-aligned BLK2 tune, '
            'and raw early J1850 32 KiB flash (0x8000..0xFFFF).'
        ),
        'confirmation': (
            'CAN and 2005+ J1850 blocks store u16be at +0 such that '
            '(stored + sum(bytes[2:])) & 0xFFFF == 0, with outer BLK1 skipping the nested BLK2 '
            'inclusive address range (confirmed across a 3-way CAN 617 stock/Stage-I/FP3 diff). '
            'Early J1850 (MC68HC912) stores a positive u16be byte sum at +1 such that '
            'stored == sum(bytes[3:0x8000]) & 0xFFFF; confirmed both on BHB10503-000 (0x41FB) '
            'and directly in CPU12 ROM routine 0xF62F..0xF66B (ADDB 1,X-; ADCA #0 from 0xFFFF '
            'down to 0x8003, CPD $8001).'
        ),
        'caveat': (
            'BLK0 (CAN 0x7FF800..0x7FFFFF) and BLK6 (J1850 0xFF800..0xFFFFF) are strictly '
            'read-only end-of-flash vector blocks; on early J1850 generic repair proposals are '
            'restricted to calibration [0x0020, 0x1600) while firmware code, boot markers '
            '(0x77FB..0x7804), and vectors stay read-only. Refuses partial CAN .ori dumps, '
            'non-Delphi encrypted .ori files, and unverified 2017+ M8 layouts. Centurion header, '
            'VIN slots (incl. early J1850 EEPROM [0x0928, 0x0939)), config_low, and config_mid '
            'are never read, stay verbatim on repack, and are stripped on extract-raw. '
            'hardware_tested=false, flash_ready=false.'
        ),
        'source': (
            'https://github.com/aaronlumen/Performance-Harley-Davidson-Tuning/tree/'
            'a3250e460e1781b8f594e1b400e5a05058d23534'
        ),
    },
    'honda_keihin': {
        'label': 'Honda Keihin (layout-resolved single-byte modulo-256 sum)',
        'tested': ('Checked against 90 public GPL-3.0 Honda Keihin binaries '
                   '(including all 52 entries in catalog/honda_keihin_corpus.json '
                   'and two stock-vs-modified VFR1200F 38770-MGE-773 pairs), '
                   'ADV350 (KN6, 768 KiB), and 21 additional Honda Keihin bins '
                   'in kaivyy/ApexECUVault@9fb8f2f5 (111 Keihin total alongside '
                   '6 Shindengen): 89/90 match a layout in the 90-file set '
                   '(85 ok, 4 non-zero sum: MFL-631, NL3-750, KYJ-971, EKCJ-J000) '
                   '— 59 end-8, 7 half-populated 1 MiB at 0x7FFF8, 6 early '
                   'MEL/MEE-F02 at 0x3FFFC, 3 MEE/NL3 at 0x3FFE0, 2 K26-911/931 '
                   'at 0x7600, 3 64 KiB K26-B13/C31/KYK-D12 at 0x0000, 6 × 56 KiB '
                   'at 0xDFEF, 1 × 96 KiB K0F-A01 at 0x0000, and 2 half-populated '
                   '256 KiB at 0x1FFFA (MEN-E21, EKCJ-J000); 1/90 is refused '
                   '(anomalous K64-R02 dump b3981d96..., sum 201, 0x7FFF9=0x40). '
                   'Across the 111-file ApexECUVault Keihin set: 110/111 match '
                   '(100 ok, 10 non-zero; 116/117 with Shindengen), including '
                   'MEE-F02 (0x3FFFC), markerless MPC560x 30400-K61-601 (0x3FFF8), '
                   'half-populated 56 KiB KYL-T01 at 0x7FEF, and 4 extra 96 KiB '
                   'reads (K0F-T01, K26-G01, K94-T02, K2E-T02).'),
        'caveat': ('Only the single structurally resolved modulo-256 checksum byte '
                   'is updated. No live-ECU flash or boot acceptance is claimed; '
                   'K26-911/931 (0x7600), 56 KiB (0xDFEF/0x7FEF), 96 KiB (0x0000), '
                   'half-populated 256 KiB (0x1FFFA), MEE-F02 (0x3FFFC), and '
                   'MPC560x 30400-K61-601 (0x3FFF8) are verified offline rather '
                   'than on a flashed ECU. Bootloader regions (e.g. 0x0000..0x8000 '
                   'on MPC560x and SH-2A) are summed separately by the MCU and must '
                   'not be edited via the tail slot. ECU fitment is not verified.'),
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
        'caveat': (
            'Supports update mode (default, rewrites DEADBEEF block CRC-32 values) and '
            'explicit opt-in keep mode (preserves the stored CRC-32 via the free 4-byte '
            'slot before FA*8 when zeroed or in a 0x7F18-byte block; refuses otherwise, '
            'e.g. Duke 390). MG1 ECUs also carry an FA FA signature block that is never '
            'touched and must be handled by the flash tool. Offline only; synthetic-verified '
            '(no MG1 binary bundled); gob_hardware_tested=false.'
        ),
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
        'confirmation': (
            'independently matched against hardlinetek/OpenM3C@9d175f65 '
            '(crates/m3c-core/src/checksum.rs, checked by upstream against '
            'KM557EU2125101.bin and Flex; no license declared, consulted under '
            'docs/EXTERNAL_MOTORCYCLE_RESEARCH.md standing policy)'
        ),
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
            'same 0x20000 start (MIU1 stops two bytes short of 0x50000 at 0x4FFFD, like '
            '5AM at 0x4FFFD, whereas MIU G3 sums through 0x7FFFF inclusive) - but '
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
        'confirmation': (
            'Algorithm read from IAW15xWriter V0.27 disassembly (@0x40377a-0x403999) and '
            'replayed in isolated instruction-level emulation over synthetic images '
            '(reports/marelli-security/15x-checksum-bounds.md, 15x-checksum-results.json). '
            'Also directly confirmed in real 68HC11 ECU firmware disassembly inside the '
            'upper 64 KiB of a public 128 KiB AM28F010 Ducati 900 SS EU dump (IAW 15M.A0, '
            '6160037301 / D9SE3601, ApexECUVault@9fb8f2f5, SHA-256 ef05380f..., none '
            'bundled; 0xFFFE=FA 00): init at 0x4463..0x446E ($022F=0xFFFE, $0231=0), '
            'runtime decrementing loop at 0x6DC3..0x6E06 (ADDD 0,X from 0xFFFE down to '
            '0x4000, CPD $BFFC), and diagnostic loop at 0x8480..0x84D2; no unmodified '
            'checksum-passing 64 KiB stock read yet.'
        ),
        'caveat': (
            'The sum window is image-derived: the writer scans 0x1000-0x3FFF for the first '
            'non-FF byte, stores offset & 0xFF80, sums from that bound & 0xFF00 (0x4000 when '
            'the window is all FF), and compares against the target at 0xBFFC, rewriting only '
            'the correction at 0xBFFE. Recognition requires 64 KiB and the FA 00 cold jump '
            'vector at 0xFFFE (128 KiB AM28F010 programmer reads with an all-0xFF lower 64 KiB '
            'must slice [0x10000:0x20000] first); encoded inputs are not decoded here. On the '
            'single Ducati 900 SS AM28F010 dump, the runtime check is gated off by '
            '0xB704 == 0x00 (LDAA $B704; BEQ $6DDE at 0x6DBE) and the stored sum mismatches '
            '(computed 0x2687 vs 0xBFFC=0xDD30, 0xBFFE=0x22CF=~0xDD30); verify_marelli_15x '
            'remains strict with no 0xB704 bypass. Confirm on a passing stock read pair before '
            'treating a repair as authoritative.'
        ),
    },
    'triumph_keihin_hex': {
        'label': 'Triumph Keihin TuneECU .hex (ValidMod + BE16 calibration sum + header[14:16] + dual u32le trailer)',
        'tested': (
            'bundled 20207Map.hex (Daytona 675 VIN 294378-323544, eAddr[25], typT=40, '
            'SHA-256 33617bfe541972d40cbf10700c54cd9ed7d4e3179f10b3e7e37156fd10b301cf) '
            'plus synthetic edit/corruption, ValidMod indirect/range-sum, 0x30000 window, '
            'and cal_end split-mode round-trips across all 22 admitted eAddr rows'
        ),
        'confirmation': (
            'clean-room derivation from AGroupOfBears/OpenShimFTDI@998e2f01874f147b0829d4fdfb1481591c644255 '
            '(GPL-3.0, Tune.cs / IMap.cs / ISOMain.cs, incl. Tune258 mType/eBloc and chkMap); '
            'verified against bundled 20207Map.hex '
            '(cal 0x10C3, fw 0x688F, trailer 0x016CD88F / 0x00289C69)'
        ),
        'caveat': (
            'Admits 543 of 545 Triumph Keihin (hdr[0]=103) map IDs across 22 eAddr rows '
            '(16..28, 30, 32..39): 165 valid_mod == 0 in 0x50000..0x60000, 51 valid_mod == 0 '
            'in 0x30000..0x40000, and 327 ValidMod != 0 (128 indirect-pointer classes 1/3/4/5 '
            'excl. 20256Map, plus 199 range-sum classes 8..12) in 0x50000..0x60000. Only '
            'eAddr[25] has a bundled real binary in this repository; all other 21 rows (520 IDs) '
            'are synthetic-verified only. Refuses 20256Map (0x02561954), eAddr[29] race-kit (1 ID), '
            'invalid/colliding ValidMod pointers, KTM hdr[0]=97, Sagem, Walbro, firmware-corrupted '
            'files, and non-zero >=12,292-byte trim suffixes. Spans are reported in '
            'decrypted-container space because the container uses CBC-like XOR obfuscation. '
            'Offline only; gob_hardware_tested=false.'
        ),
        'source': (
            'https://github.com/AGroupOfBears/OpenShimFTDI/tree/'
            '998e2f01874f147b0829d4fdfb1481591c644255'
        ),
    },
    'suzuki_denso_m32r': {
        'label': 'Suzuki Denso M32R 1 MiB (BE16 whole-image word sum == 0x5AA5, word at 0xFFFF8)',
        'tested': (
            'verified sum16 == 0x5AA5 across 17 unique upstream 1 MiB stock ECU IDs in '
            'mkorkalo/BusaECUeditor@0a6088e1 (Hayabusa Gen 2 DJ18SE11 K8.bin '
            'SHA-256 11d3e9d0e5a900c3903287a3580b54ade57d27f21e783c156e642c2ef6721189 '
            '@0xFFFF8=0x710D, B-King DJ47SE01/20, GSX-R600/750/1000 K7-L1); '
            'bundled docs/STOCK ECU OPEN.bin differs from K8.bin by 2 bytes '
            '(0x04069/0x04761 0x80->0x9A, sum16=0x5AD9=0x5AA5+0x34, stored 0x710D)'
        ),
        'confirmation': (
            'clean-room derivation from mkorkalo/BusaECUeditor@0a6088e128c1887bb014619a1179b83d26cd3e61 '
            '(GPL-3.0-or-later, Common/main.vb M32R flash checksum at 0xFFFF8 targeting 0x5AA5)'
        ),
        'caveat': (
            'Requires exact 1 MiB size, non-blank header, six trailing 0xFF bytes at '
            '0xFFFFA..0xFFFFF, and one of the 26 known DJ*SE* ASCII ECU IDs at 0xFFFF0..0xFFFF7. '
            'Rewrites only the 2-byte word at 0xFFFF8. Offline only; gob_hardware_tested=false.'
        ),
        'source': (
            'https://github.com/mkorkalo/BusaECUeditor/tree/'
            '0a6088e128c1887bb014619a1179b83d26cd3e61'
        ),
    },
    'suzuki_denso_sh': {
        'label': 'Suzuki Denso SH7052/SH7055 256 KiB (BE16 whole-image word sum == 0x5AA5, word at 0x3FFF8)',
        'tested': (
            'verified sum16 == 0x5AA5 across all 3 real 256 KiB stock dumps (none bundled): '
            'Hayabusa Gen 1 EU BB34BB51 (G1BusaEUdefault.bin, SHA-256 '
            '295e56a3e724d029c768c260f81f87ef6109991e438a21d240de7178df5c315e, @0x3FFF8=0x1543), '
            'US BB34BB35 (G1BusaUSdefault.bin, SHA-256 '
            'b3fd1e6b2adbf6f9af7db528995016c563063e3a697b4609948b1c873dc022f9, @0x3FFF8=0x2256), '
            'and GSX-R1000 K5/K6 32920-41G00 D47ASE02 (SHA-256 '
            '266a52a9896cf7344a3c413cf157294d5b240e8ee6380967f090cf2fd1a2480a, @0x3FFF8=0x271A)'
        ),
        'confirmation': (
            'verified directly in SH-2 ROM machine code: 0x66EE..0x674E in BB34BB51/BB34BB35 '
            '(sums [0x00000, 0x28000) + [0x28000, 0x40000), compares extu.w == 0x5AA5) and '
            '0x63E0..0x6440 in D47ASE02 ([0x00000, 0x2C000) + [0x2C000, 0x40000)). Upstream '
            'BusaECUeditor@0a6088e1 omits Gen 1 checksum updates when exporting for Renesas FDT'
        ),
        'caveat': (
            'Requires exact 256 KiB size, non-blank header, six trailing 0xFF bytes at '
            '0x3FFFA..0x3FFFF, and a known 8-byte ASCII ECU ID at 0x3FFF0..0x3FFF7 '
            '(BB34BB51, BB34BB35, D47ASE02). Rewrites only the 2-byte word at 0x3FFF8. '
            'Offline only; gob_hardware_tested=false.'
        ),
        'source': (
            'https://github.com/mkorkalo/BusaECUeditor/tree/'
            '0a6088e128c1887bb014619a1179b83d26cd3e61'
        ),
    },
    'suzuki_denso_rh850': {
        'label': 'Suzuki Denso RH850 R7F701201 2 MiB (F1 CRC-16/CCITT-FALSE + F3 sum32le/be)',
        'tested': (
            'verified all 3 fields across all 12 plaintext real 2 MiB dumps (none bundled): '
            'Hayabusa Gen 3 5JCZSJ00 (68f9a893..., F1=0x7A9F, W0=0xA7C81FCD, W1=0x6B9C22D8), '
            '5JCZSJ10 (c790a446..., F1=0x7DA2, W0=0x76F5438E, W1=0x679A23E8), '
            '5JCZSJ20 (9d10bf24..., F1=0x6239, W0=0x9B5FF6B9, W1=0x6C9C23D6), '
            '5JCZSJ30 (a3a81f3e..., F1=0x94B8, W0=0x605C06EC, W1=0x679B23E8), '
            '5JCZSJ40 (676daf1c..., F1=0x8752, W0=0x8338BA54, W1=0x6C9B23D6), '
            '5JCZSJA0 (a112eb07..., F1=0xD24A, W0=0xCD1261AB, W1=0x6C9C23D6), '
            '5JCZSJB0 (00d074c4..., F1=0xF16A, W0=0x064345E5, W1=0x0AE81D67), '
            '5JCZSNC0 (1d2fa485..., F1=0x767D, W0=0x88042A37, W1=0x809B22E5), and '
            'GSX-R1000/R M7 8J16ST01 (309a2b35...), 8J16ST11 (02f55bc2...), '
            '8J16ST21 (6477865d...), and 8J16ST30 (e14f8103...). '
            'Bundled docs/Hayabusa gen 3 stock.bin (5JCXSJ10, 7e6d1145...) has scrambled '
            'lower flash (entropy 7.997) and is reported ok=False / refused by repair.'
        ),
        'confirmation': (
            'Field 3a (sum32le(0x10000..0x1FFEFC) == 0x5AA5A55A, descriptor @0x1FFEF0) '
            'verified directly in RH850 ROM code (FUN_ram_000279b4, sets fault 0x102); '
            'Field 1 (CRC-16/CCITT-FALSE BE16 @0x1FFAFE over 0x10000..0x1FFAFB) and '
            'Field 3b (sum32be(0x10000..0x1FFF00) == 0x5AA55AA5 @0x1FFEFC) verify 12/12 '
            'on plaintext factory reads. 0x1FFED4 is confirmed as the OBD-II Mode 09 '
            'PID 06 CVN adjustment (FUN_ram_00056c14) and is never modified.'
        ),
        'caveat': (
            'Requires exact 2 MiB size, dual 0x5AA5A55A trailer magics, Field 1/3 range '
            'descriptors, known 8-byte ASCII ECU ID at 0x1FFCD0, erased 0xFF bootloader '
            '(0x00000..0x0FFFF), and plaintext code entropy < 7.5. Rewrites only '
            '0x1FFAFE..0x1FFAFF and 0x1FFEF8..0x1FFEFF (in order F1 -> W0 -> W1); '
            '0x1FFED4 is preserved untouched. Bootloader 0x00000..0x0FFFF is unread in '
            'standard 2 MiB reads, so extra bootloader checks cannot be ruled out. '
            'Offline only; gob_hardware_tested=false.'
        ),
        'source': (
            'https://github.com/clintchipley21-ui/Gen3-hayabusa-bin-xdf/tree/'
            '7fb2e500ba7c50b06e09b7294e5f9025667688bf; '
            '5 remaining stock Hayabusa Gen 3 reads verified against '
            'https://github.com/clintchipley21-ui/Gen-3-hayabusa-binary-and-xdf/tree/'
            '69290effd3191f0321b8c8358e01f8d661c7c877 (standing license policy, stock bins only)'
        ),
    },
    'ktm_keihin_hex': {
        'label': 'KTM Keihin TuneECU .hex (hdr[0]=97, BE16 cal_end-2 sum + dual u32le trailer)',
        'tested': (
            'no real KTM .hex binary bundled; shared TuneECU XOR/CBC codec, b"nfo" block '
            'table, and BE16 MapChecksum math are cross-verified on bundled Triumph '
            '20207Map.hex (SHA-256 33617bfe541972d40cbf10700c54cd9ed7d4e3179f10b3e7e37156fd10b301cf); '
            'all 37 KTM mType IDs (12 eAddr rows, 13 eBloc layouts) verified on synthetic '
            'round-trip fixtures only'
        ),
        'confirmation': (
            'clean-room derivation from AGroupOfBears/OpenShimFTDI@998e2f01874f147b0829d4fdfb1481591c644255 '
            '(GPL-3.0: Tune.cs 2.5.8, ISOMain.cs, ISORead.cs, IMap.cs encodeHex/MapChecksum/MakeMemoryFlash)'
        ),
        'caveat': (
            'Admits only the 37 valid_mod == 0 KTM / Husqvarna Keihin (hdr[0]=97) mType IDs '
            'across 0x30000..0x40000 (11 eAddr rows: LC8 990/RC8, LC4 690 FI & EP, HV16 typT=140) '
            'and 0x60000..0x80000 (eAddr[45] typT=92: 2011+ 1190 RC8 R). Preserves header[4:20] '
            'verbatim (ASCII map ID; IMap.cs:296 skips header[14:16] when TypTable >= 80). '
            'Refuses mismatched eBloc layouts, invalid firmware checksums, non-zero >=12,292-byte '
            'trim suffixes, Sagem, Walbro, and Triumph hdr[0]=103. Spans are in decrypted-container '
            'space. Offline only; live_binary_verified=false; gob_hardware_tested=false.'
        ),
        'source': (
            'https://github.com/AGroupOfBears/OpenShimFTDI/tree/'
            '998e2f01874f147b0829d4fdfb1481591c644255'
        ),
    },
    'sagem_tuneecu_hex': {
        'label': 'Sagem MC1000/MC2000 TuneECU .hex (hdr[0]=100, p6-seeded header[14:16] + dual u32le trailer)',
        'tested': (
            'no real Sagem .hex binary bundled; shared TuneECU XOR/CBC codec and b"nfo" '
            'framing are cross-verified on bundled Triumph 20207Map.hex '
            '(SHA-256 33617bfe541972d40cbf10700c54cd9ed7d4e3179f10b3e7e37156fd10b301cf); '
            'all 100 Sagem mType IDs (13 eAddr rows, 12 eBloc layouts) verified on '
            'synthetic round-trip fixtures only'
        ),
        'confirmation': (
            'clean-room derivation from AGroupOfBears/OpenShimFTDI@998e2f01874f147b0829d4fdfb1481591c644255 '
            '(GPL-3.0: Tune.cs 2.5.8, ISOMain.cs, ISORead.cs, IMap.cs identifyMap/encodeHex/MapChecksum)'
        ),
        'caveat': (
            'Admits only the 100 valid_mod == 0 Sagem MC1000/MC2000 (hdr[0]=100) mType IDs '
            'across 0x08000..0x10000 (32 KiB): Triumph triples (61), Triumph fours (8), '
            'Aprilia V-twins (19), and Benelli Tornado Tre 900 (12). Checks header[24:28] '
            'against mType seed p6 (LE32), cross-checks the 0x6000..0x7FFF low-firmware byte '
            'sum against (seed_low - seed_cal) & 0xFFFF, and repairs only BE16 header[14:16] '
            'and the 8-byte dual u32le trailer (10 plaintext bytes). Preserves all other header '
            'bytes, including date bytes. Refuses mismatched eBloc layouts, low-firmware or seed '
            'mismatches, non-zero >=12,292-byte trim suffixes, Walbro, hdr[0]=109, KTM (97), and '
            'Triumph Keihin (103). Spans are in decrypted-container space. Offline only; '
            'live_binary_verified=false; gob_hardware_tested=false.'
        ),
        'source': (
            'https://github.com/AGroupOfBears/OpenShimFTDI/tree/'
            '998e2f01874f147b0829d4fdfb1481591c644255'
        ),
    },
    'delphi_mt05_2': {
        'label': 'Delphi MT05.2 (256 KiB XC164CS, 3-block BE16 word sum / LE16 stored)',
        'tested': (
            'verified on 4 real 256 KiB Mash Black Seven 125 Euro 4 (2018) read dumps '
            '(3 distinct adaptation logs: mash_dump.bin / mash_dump_1.bin, '
            'mash_dump_05_0_2.bin, mash_dump_05_2_2.bin; boot 0xEE88, cal 0x8D79, '
            'app 0x25C2); no vendor dump bundled (read dumps only, unflashed)'
        ),
        'confirmation': (
            'clean-room derivation from Njavris/m05.2@e71e243273d5fd626ee296b88c390da58472556c '
            '(MIT for original analysis/docs/tools; NOTICE excludes vendor dumps and '
            'derived tables; C166SV2 disassembly of checksum16_be @0xC0037E, '
            'boot_main @0xC00200, and cal_checksum @0xC11B9A)'
        ),
        'caveat': (
            'Matches 256 KiB XC164CS images carrying the 128-slot JMPS (0xFA) vector table '
            'and 0x10000 application trampoline. Checks boot [0x00000, 0x01FFE) -> 0x01FFE, '
            'calibration [0x05000, 0x0AFFE) -> 0x0AFFE, and application [0x0B000, 0x3FFFC) '
            '-> 0x3FFFE (excluding the 0x3FFFC magic word; fixes upstream ecu_tool '
            'main.c:208 length 0x34FFE vs 0x34FFC). Repair updates ONLY 0x0AFFE and refuses '
            'if boot or application mismatches or if the 0xAA00 bypass magic is set at '
            '0x3FFFC. Adaptation log (0x04000..0x04D00) and 0x02000..0x04000 are outside '
            'all checksums and preserved verbatim. Refuses 128 KiB XC164CM MT05, MT05.3 CAN, '
            'and Harley-Davidson Delphi CAN (MC9S12XEP768). Offline only; unflashed; '
            'gob_hardware_tested=false.'
        ),
        'source': (
            'https://github.com/Njavris/m05.2/tree/'
            'e71e243273d5fd626ee296b88c390da58472556c'
        ),
    },
    'walbro_tuneecu_hex': {
        'label': 'Walbro ECUA-1 (Benelli) TuneECU .hex (hdr[0]=104, dual u32le trailer + reported 0x1FFFE flash sum)',
        'tested': (
            'no real Walbro .hex binary bundled; shared TuneECU XOR/CBC codec and b"nfo" '
            'framing are cross-verified on bundled Triumph 20207Map.hex '
            '(SHA-256 33617bfe541972d40cbf10700c54cd9ed7d4e3179f10b3e7e37156fd10b301cf); '
            'all 34 Walbro mType IDs (6 eAddr rows 55..60, 7 eBloc layouts 60..66) '
            'verified on synthetic round-trip fixtures only'
        ),
        'confirmation': (
            'clean-room derivation from AGroupOfBears/OpenShimFTDI@998e2f01874f147b0829d4fdfb1481591c644255 '
            '(GPL-3.0: Tune.cs 2.5.8, ISOMain.cs, IMap.cs encodeHex/MapChecksum/MakeMemRestore)'
        ),
        'caveat': (
            'Admits only the 34 valid_mod == 0 Walbro ECUA-1 (hdr[0]=104) Benelli mType IDs '
            'across 0x10000..0x20000 (64 KiB): 28 dual-map 1130 IDs (TnT/Tornado/Tre-K/R160) '
            'and 6 single-map 899 IDs (typT=2058). Preserves header[0:28] verbatim (typT >= 80 '
            'does not write header[14:16]) and repairs only the 8-byte dual u32le trailer '
            '(cal_end split primary; cal_base also accepted). The ECU flash calibration checksum '
            '(BE16 word sum of 0x10000..0x1FFFE) is NOT stored in the .hex file — TuneECU '
            'synthesizes it at 0x1FFFE inside a trailing 32-byte 0x1FFE0 frame during flashing '
            '— so it is computed and reported only (not verified against disk). Refuses unknown '
            'IDs, mismatched eBloc layouts, missing trailers, non-zero >=12,292-byte trim '
            'suffixes, hdr[0]=109, Triumph (103), KTM (97), and Sagem (100). Spans are in '
            'decrypted-container space. Offline only; live_binary_verified=false; '
            'gob_hardware_tested=false.'
        ),
        'source': (
            'https://github.com/AGroupOfBears/OpenShimFTDI/tree/'
            '998e2f01874f147b0829d4fdfb1481591c644255'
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
    for name, fn in {**VERIFIERS, **VERIFY_ONLY, **PROGRAM_FRAME_CHECKS}.items():
        r = fn(img)
        if r:
            out[name] = r
    return out


def _records_list(result) -> list[dict]:
    if not result:
        return []
    return list(result) if isinstance(result, list) else [result]


def _checksum_spans(
    algorithm: str, records: list[dict], *, repair_mode: str = 'update'
) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for rec in records:
        if algorithm == 'bosch_mse6':
            spans.append((rec['record_offset'] + 8, 8))
        elif algorithm == 'bosch_mg1':
            if repair_mode == 'keep':
                if rec.get('keep_slot') is not None and rec.get('keep_eligible'):
                    spans.append((int(rec['keep_slot']), 4))
            else:
                spans.append((rec['crc_offset'], 4))
        elif algorithm == 'bosch_mse8':
            spans.append((rec['checksum_offset'], 4))
        elif algorithm == 'italjet_suzuki':
            spans.append((rec['checksum_offset'], 4))
        elif algorithm in (
            'yamaha_mt', 'dellorto', 'qh250', 'continental_m3c', 'suzuki_denso_m32r',
            'suzuki_denso_sh', 'delphi_mt05_2',
        ):
            spans.append((rec['checksum_offset'], 2))
        elif algorithm == 'suzuki_denso_rh850':
            spans.append((0x1FFAFE, 2))
            spans.append((0x1FFEF8, 8))
        elif algorithm == 'yamaha_denso_rh850':
            # Only the 0xBFBFC application word is repairable; PBL 0x0FFFC is read-only.
            spans.append((0xBFBFC, 4))
        elif algorithm == 'honda_shindengen':
            if rec.get('checksum_offset') is not None:
                spans.append((rec['checksum_offset'], 4))
        elif algorithm == 'harley_delphi':
            for pair in rec.get('checksum_spans') or ():
                spans.append((int(pair[0]), int(pair[1])))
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
        elif algorithm in _TUNEECU_HEX_FAMILIES:
            for pair in rec.get('plaintext_checksum_spans') or ():
                spans.append((int(pair[0]), int(pair[1])))
    return spans


def repair_with_mode(algorithm: str, img: bytes, repair_mode: str = 'update') -> bytes:
    """Invoke a registered checksum repairer with an optional ``repair_mode``.

    ``repair_mode='keep'`` is accepted only for ``bosch_mg1`` (explicit opt-in).
    Raises ``ValueError`` for unknown families, unknown modes, or unsupported
    family/mode combinations.
    """
    if repair_mode not in BOSCH_MG1_REPAIR_MODES:
        raise ValueError(
            f'unknown repair_mode {repair_mode!r}; expected one of {BOSCH_MG1_REPAIR_MODES}'
        )
    if algorithm not in REPAIRERS:
        raise ValueError(f'unknown repairable ECU checksum family {algorithm!r}')
    if repair_mode != 'update':
        if algorithm != 'bosch_mg1':
            raise ValueError(
                f"repair_mode={repair_mode!r} is only supported with algorithm='bosch_mg1'"
            )
        return repair_bosch_mg1(img, mode=repair_mode)
    return REPAIRERS[algorithm](img)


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
        if family in _TUNEECU_HEX_FAMILIES:
            orig_view = _compare_view(family, orig_b)
            cand_view = _compare_view(family, cand_b)
            if orig_view is None or cand_view is None:
                continue
            fam_diffs = {i for i, (a, b) in enumerate(zip(orig_view, cand_view)) if a != b}
        else:
            cand_view = cand_b
            fam_diffs = diff_offsets
        if fam_diffs & protected:
            continue
        if family == 'honda_shindengen' and any(
            pos < 0x10005 or pos >= len(cand_b) - 4 for pos in fam_diffs
        ):
            continue
        if family == 'harley_delphi':
            from . import harley_delphi as hd

            if not hd.diff_is_repairable(orig_b, cand_b):
                continue
        try:
            repaired = REPAIRERS[family](cand_b)
        except ValueError:
            continue
        rep_recs = _records_list(verify_fn(repaired))
        if not rep_recs or not all(r.get('ok') for r in rep_recs):
            continue
        rep_view = _compare_view(family, repaired)
        if rep_view is None:
            continue
        cs_diffs = {i for i, (a, b) in enumerate(zip(cand_view, rep_view)) if a != b}
        if not cs_diffs <= protected:
            continue
        byte_changes = []
        for start, length in spans:
            before = cand_view[start:start + length]
            after = rep_view[start:start + length]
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
            'coordinate_space': (
                'decrypted-container' if family in _TUNEECU_HEX_FAMILIES else 'raw-image'
            ),
            'records_total': len(rep_recs),
            'checksum_start': min_off,
            'checksum_end_exclusive': max_end,
            'byte_changes': byte_changes,
            'already_valid': len(byte_changes) == 0,
            'output_sha256': hashlib.sha256(repaired).hexdigest(),
            'source': meta.get('source', _DEFAULT_SOURCE),
        })
    return results


def inspect_and_propose(
    img: bytes, algorithm: str = 'auto', *, repair_mode: str = 'update'
) -> list[dict]:
    """Inspect a standalone binary image against one or all known checksum families.

    When a matched image belongs to a ``REPAIRERS`` family whose repairer refuses
    the input with ``ValueError`` (for example, corrupted read-only PBL/stamps on
    ``yamaha_denso_rh850``, a non-zero ``0x10004`` bypass byte on
    ``honda_shindengen``, or an ineligible block in ``bosch_mg1`` ``keep`` mode),
    the match is still returned with ``repairable=False``, ``repaired_ok=False``,
    its diagnostic ``records``, and ``repair_error`` instead of aborting.
    """
    if repair_mode not in BOSCH_MG1_REPAIR_MODES:
        raise ValueError(
            f'unknown repair_mode {repair_mode!r}; expected one of {BOSCH_MG1_REPAIR_MODES}'
        )
    if repair_mode != 'update' and algorithm != 'bosch_mg1':
        raise ValueError(
            f"repair_mode={repair_mode!r} is only supported with algorithm='bosch_mg1'"
        )
    data = bytes(img)
    all_checkers = {**VERIFIERS, **VERIFY_ONLY}
    names = list(all_checkers) if algorithm in ('', 'auto') else [algorithm]
    out: list[dict] = []
    for name in names:
        if name not in all_checkers:
            raise ValueError(f'unknown ECU checksum family {name!r}')
        recs = _records_list(all_checkers[name](data))
        if not recs:
            continue
        meta = ALGORITHM_METADATA[name]
        admission = next((r['admission'] for r in recs if 'admission' in r), None)
        if name in VERIFY_ONLY:
            out.append({
                'admission': admission,
                'family': name,
                'label': meta['label'],
                'tested': meta['tested'],
                'caveat': meta['caveat'],
                'coordinate_space': 'raw-image',
                'ok': all(r.get('ok') for r in recs),
                'repairable': False,
                'records': recs,
                'repaired_ok': False,
                'byte_changes': [],
                'output_sha256': None,
                'source': meta.get('source', _DEFAULT_SOURCE),
            })
            continue
        spans = _checksum_spans(name, recs, repair_mode=repair_mode)
        repair_error: str | None = None
        try:
            repaired = repair_with_mode(name, data, repair_mode)
        except ValueError as exc:
            repaired = None
            repair_error = str(exc)
        if repaired is None:
            repaired_ok = False
            byte_changes: list[dict] = []
            output_sha256: str | None = None
        else:
            rep_recs = _records_list(VERIFIERS[name](repaired))
            repaired_ok = bool(rep_recs) and all(r.get('ok') for r in rep_recs)
            data_view = _compare_view(name, data) or data
            rep_view = _compare_view(name, repaired) or repaired
            byte_changes = []
            for start, length in spans:
                before = data_view[start:start + length]
                after = rep_view[start:start + length]
                if before != after:
                    byte_changes.append({
                        'offset': f'0x{start:X}',
                        'offset_int': start,
                        'length': length,
                        'before_hex': before.hex(),
                        'after_hex': after.hex(),
                    })
            output_sha256 = hashlib.sha256(repaired).hexdigest() if repaired_ok else None
        entry: dict = {
            'admission': admission,
            'family': name,
            'label': meta['label'],
            'tested': meta['tested'],
            'caveat': meta['caveat'],
            'coordinate_space': (
                'decrypted-container' if name in _TUNEECU_HEX_FAMILIES else 'raw-image'
            ),
            'ok': all(r.get('ok') for r in recs),
            'repairable': repaired_ok,
            'records': recs,
            'repaired_ok': repaired_ok,
            'byte_changes': byte_changes,
            'output_sha256': output_sha256,
            'source': meta.get('source', _DEFAULT_SOURCE),
        }
        if name == 'bosch_mg1':
            entry['repair_mode'] = repair_mode
        if repair_error is not None:
            entry['repair_error'] = repair_error
        out.append(entry)
    return out
