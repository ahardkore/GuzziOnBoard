"""Offline inspector, checksum engine, and bounded editor for Honda Shindengen ACG ECUs.

Covers the 256 KiB Renesas RH850 (``SH850T01R100_PV103``) and 384 KiB Renesas V850
(``SV850T06C121RV101``) ``30400-*`` ACG/PGM-FI flash readouts verified against six
real external stock dumps (none bundled; ``hardware_tested = False``):

- Honda BeAT 110 eSP (256 KiB RH850, ``35 x 29`` fuel/ignition maps):
  ``30400-K1A-N01``, ``30400-K1A-N11``, ``30400-K1A-N12``.
- Honda PCX 150 (384 KiB V850, ``35 x 25`` fuel/ignition maps):
  ``30400-K97G-N01`` (CBS), ``30400-K97G-N31`` (ABS).
- Honda Vario 125 eSP (384 KiB V850, ``29 x 25`` fuel/ignition maps):
  ``30400-K60R-B71``.

Checksum contract (confirmed directly in both bootloader and application machine code):

- Read-only bootloader lives in ``[0x00000, 0x10000)`` with a Renesas ``jr32``
  reset vector (``0x02E0``) at ``0x00000`` jumping into ``(0x00400, 0x10000)``.
- Application header magic at ``0x10000`` is ``0xA5A5A5A5`` (LE32); trailer magic
  at ``len - 4`` is ``0x5A5A5A5A`` (LE32).
- Byte ``0x10004`` is a firmware checksum-bypass/development flag (``0x00`` =
  verify normally). Both bootloaders and app startup skip verification when
  ``raw[0x10004] != 0x00``. This module fails closed on non-zero values and never
  writes or tolerates a bypass.
- Whole-image little-endian 32-bit word sum satisfies
  ``sum32le(raw[0:len(raw)]) == 0x00000000`` (mod ``2**32``).
- The compensating 4-byte ``u32le`` word moves across builds and has no direct
  code pointer; it sits inside a 4-byte-aligned calibration trailer record anchored
  by ``00 00 [u32le slot] d0 07 <u16> <u16 x> <u16 2x> <u16> 01 00 <u16> <6B> 0f <ver> ee 00``.
  Only the 4-byte ``slot`` is rewritten on repair, and only when the anchor matches
  uniquely (and matches the registered profile offset on known variants).

Security & provenance hygiene:

- Bootloader bytes at ``id_offset + 4 .. id_offset + 10`` and the 6-byte paired
  model bytes at ``slot + 18 .. slot + 24`` are treated as opaque protected bytes
  and are never logged, decoded, computed, or exported.
- No ECU transport, flashing, or seed/key exchange is implemented.
- Distinct from :func:`guzzionboard.ecu_image_checksums.verify_honda_keihin`
  (single-byte modulo-256 sum on Keihin 38770/30400-K61 images).
"""
from __future__ import annotations

import hashlib
import math
import struct
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

FLASH_SIZE_RH850 = 0x40000  # 256 KiB
FLASH_SIZE_V850 = 0x60000  # 384 KiB
VALID_SIZES = frozenset({FLASH_SIZE_RH850, FLASH_SIZE_V850})

BOOT_START = 0x00000
BOOT_END = 0x10000  # Read-only bootloader + ECMID + opaque constants
APP_MAGIC_OFFSET = 0x10000
APP_MAGIC_VALUE = 0xA5A5A5A5
BYPASS_FLAG_OFFSET = 0x10004
TRAILER_MAGIC_VALUE = 0x5A5A5A5A

RESET_JR32_OPCODE = 0x02E0
MOV_IMM32_MASK = 0xFFE0
MOV_IMM32_OPCODE = 0x0620

BANNER_MARKER = b"\x91\x91\x0d\x00"
BANNER_SCAN_START = 0x0400
BANNER_SCAN_END = 0x2000

SLOT_SCAN_START = 0x10008
SLOT_TAIL_MARGIN = 32
SUM32_TARGET = 0x00000000

TPS_SCALE = 100.0 / 1024.0  # 0.09765625 (10-bit Q10 of 100%)
TPS_EQ = "X * 0.09765625"
TRIM_SCALE = 1.0 / 128.0  # 0.0078125 (128 = 1.000)
TRIM_EQ = "X * 0.0078125"

SCALE_PCT_MAX = 15.0
CELL_SMALL_ABS_MARGIN = 5
IGN_DELTA_MAX = 20  # +-20 raw u8 counts
REV_LIMIT_MIN_RPM = 4000
REV_LIMIT_MAX_RPM = 15000
REV_LIMIT_MIN_HYST_RPM = 50
REV_LIMIT_DELTA_MAX_RPM = 2000

UPSTREAM_SOURCE = (
    "https://github.com/kaivyy/ApexECUVault/tree/"
    "9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b"
)

NOT_CLAIMED: dict[str, str] = {
    "hardware_tested": (
        "false - verified offline against 6 real external stock dumps and "
        "V850/RH850 disassembly; never flashed to a live ECU"
    ),
    "flash_transport": (
        "none - offline inspection, checksum verification/repair, bounded "
        "editing, and XDF export only"
    ),
    "seed_key": (
        "not implemented - bootloader seed/key constants and XOR-0xFF boot "
        "strings are treated as opaque protected bytes and never exposed"
    ),
    "bypass_flag": (
        "refused - byte 0x10004 must be 0x00; non-zero bypass images are "
        "reported ok=false and refused for repair or editing"
    ),
    "bootloader_repair": (
        "refused - [0x00000, 0x10000) is read-only and never modified"
    ),
    "raw_units": (
        "fuel (u16le), ignition (u8), and aux_u16_3d (u16le) are stored as raw "
        "firmware counts because injector timer divisors and ignition deg/offset "
        "constants are not yet confirmed from hardware/firmware scaling"
    ),
    "secondary_rev_thresholds": (
        "only the primary rev_limit_primary (resume, cut) pair referenced by "
        "both fuel-cut and ignition code is editable; additional RPM hysteresis "
        "pairs (e.g. K1A 0x37F02/0x38078, PCX 0x18A02, Vario 0x18FF2) are not "
        "automatically moved"
    ),
    "obd_cvn": (
        "PCX/Vario routine 0x36C3C (sum16 +/- xor16) populates a live OBD-II "
        "Mode 09 PID 06 CVN buffer (0x49 0x06 0x01) rather than checking a "
        "flash-stored checksum, and is not a gate"
    ),
    "honda_keihin": (
        "distinct - Keihin 38770-* and 30400-K61-601 (PPC BAM) images are not "
        "matched here"
    ),
}


class HondaShindengenError(ValueError):
    """Raised when a Honda Shindengen image or edit request fails validation."""


@dataclass(frozen=True)
class MapSpec:
    name: str
    category: str  # "fuel" | "ign" | "trim" | "aux" | "rev_limit"
    z_address: int
    rows: int
    cols: int
    elem_bytes: int  # 1 or 2 (always unsigned LE when 2)
    x_address: int | None
    y_address: int | None
    x_labels: tuple[str, ...] | None
    y_labels: tuple[str, ...] | None
    x_unit: str
    x_scale: float
    x_eq: str
    x_dec: int
    y_unit: str
    z_unit: str
    z_scale: float
    z_eq: str
    z_dec: int
    code_ref: int | None  # offset of 4-byte imm32 operand inside `mov imm32, rN`
    compact: bool
    note: str

    @property
    def cells(self) -> int:
        return self.rows * self.cols

    @property
    def byte_size(self) -> int:
        return self.cells * self.elem_bytes

    @property
    def end_address(self) -> int:
        return self.z_address + self.byte_size


@dataclass(frozen=True)
class CalibrationProfile:
    ecu_id: str  # part number, e.g. "30400-K1A-N01"
    part_number: str
    model: str
    years: str
    mcu: str
    flash_size: int
    boot_stamp_offset: int
    boot_stamp: str
    id_offset: int
    ecmid_hex: str  # 3-byte ID + "0000" (10 uppercase hex chars)
    cal_rev_hex: str  # 2-byte trailer rev at slot+24, e.g. "0F01"
    checksum_offset: int
    blank_tail_start: int
    tps_address: int
    tps_count: int
    tps_code_ref: int
    rpm_address: int
    rpm_count: int
    rpm_code_ref: int
    maps: tuple[MapSpec, ...]
    reference_sha256: str
    reference_md5: str
    reference_checksum: int
    code_loop_note: str

    @property
    def map_by_name(self) -> dict[str, MapSpec]:
        return {m.name: m for m in self.maps}


def _make_maps(
    *,
    tps_addr: int,
    tps_n: int,
    rpm_addr: int,
    rpm_n: int,
    fuel_1: tuple[int, int],
    fuel_2: tuple[int, int],
    fuel_1d: tuple[int, int] | None,
    ign_1: tuple[int, int],
    ign_2: tuple[int, int] | None,
    ign_1d: tuple[int, int],
    trim_3d: tuple[int, int],
    aux_u16: tuple[int, int],
    rev_addr: int,
    rev_note: str,
) -> tuple[MapSpec, ...]:
    out: list[MapSpec] = [
        MapSpec(
            name="fuel_primary",
            category="fuel",
            z_address=fuel_1[0],
            rows=rpm_n,
            cols=tps_n,
            elem_bytes=2,
            x_address=tps_addr,
            y_address=rpm_addr,
            x_labels=None,
            y_labels=None,
            x_unit="%",
            x_scale=TPS_SCALE,
            x_eq=TPS_EQ,
            x_dec=1,
            y_unit="RPM",
            z_unit="raw",
            z_scale=1.0,
            z_eq="X",
            z_dec=0,
            code_ref=fuel_1[1],
            compact=True,
            note="Primary 2D fuel map (rows=RPM, cols=TPS; raw u16le injector pulsewidth counts)",
        ),
        MapSpec(
            name="fuel_secondary",
            category="fuel",
            z_address=fuel_2[0],
            rows=rpm_n,
            cols=tps_n,
            elem_bytes=2,
            x_address=tps_addr,
            y_address=rpm_addr,
            x_labels=None,
            y_labels=None,
            x_unit="%",
            x_scale=TPS_SCALE,
            x_eq=TPS_EQ,
            x_dec=1,
            y_unit="RPM",
            z_unit="raw",
            z_scale=1.0,
            z_eq="X",
            z_dec=0,
            code_ref=fuel_2[1],
            compact=True,
            note="Secondary 2D fuel map (rows=RPM, cols=TPS; raw u16le, richer at low TPS, matches WOT)",
        ),
    ]
    if fuel_1d is not None:
        out.append(
            MapSpec(
                name="fuel_fallback_rpm",
                category="fuel",
                z_address=fuel_1d[0],
                rows=1,
                cols=rpm_n,
                elem_bytes=2,
                x_address=rpm_addr,
                y_address=None,
                x_labels=None,
                y_labels=("fuel_1d",),
                x_unit="RPM",
                x_scale=1.0,
                x_eq="X",
                x_dec=0,
                y_unit="",
                z_unit="raw",
                z_scale=1.0,
                z_eq="X",
                z_dec=0,
                code_ref=fuel_1d[1],
                compact=True,
                note="1D fuel vs RPM fallback curve (raw u16le; 1 RPM/LSB axis)",
            )
        )
    out.append(
        MapSpec(
            name="ignition_primary",
            category="ign",
            z_address=ign_1[0],
            rows=rpm_n,
            cols=tps_n,
            elem_bytes=1,
            x_address=tps_addr,
            y_address=rpm_addr,
            x_labels=None,
            y_labels=None,
            x_unit="%",
            x_scale=TPS_SCALE,
            x_eq=TPS_EQ,
            x_dec=1,
            y_unit="RPM",
            z_unit="raw",
            z_scale=1.0,
            z_eq="X",
            z_dec=0,
            code_ref=ign_1[1],
            compact=True,
            note="Primary 2D ignition timing map (rows=RPM, cols=TPS; raw u8 counts, higher = more advance)",
        )
    )
    if ign_2 is not None:
        out.append(
            MapSpec(
                name="ignition_secondary",
                category="ign",
                z_address=ign_2[0],
                rows=rpm_n,
                cols=tps_n,
                elem_bytes=1,
                x_address=tps_addr,
                y_address=rpm_addr,
                x_labels=None,
                y_labels=None,
                x_unit="%",
                x_scale=TPS_SCALE,
                x_eq=TPS_EQ,
                x_dec=1,
                y_unit="RPM",
                z_unit="raw",
                z_scale=1.0,
                z_eq="X",
                z_dec=0,
                code_ref=ign_2[1],
                compact=True,
                note="Secondary 2D ignition timing map (identical to primary on stock K1A; edit both together)",
            )
        )
    out.extend(
        (
            MapSpec(
                name="ignition_fallback_rpm",
                category="ign",
                z_address=ign_1d[0],
                rows=1,
                cols=rpm_n,
                elem_bytes=1,
                x_address=rpm_addr,
                y_address=None,
                x_labels=None,
                y_labels=("ign_1d",),
                x_unit="RPM",
                x_scale=1.0,
                x_eq="X",
                x_dec=0,
                y_unit="",
                z_unit="raw",
                z_scale=1.0,
                z_eq="X",
                z_dec=0,
                code_ref=ign_1d[1],
                compact=True,
                note="1D ignition timing vs RPM fallback curve (raw u8 counts)",
            ),
            MapSpec(
                name="rev_limit_primary",
                category="rev_limit",
                z_address=rev_addr,
                rows=1,
                cols=2,
                elem_bytes=2,
                x_address=None,
                y_address=None,
                x_labels=("resume_rpm", "cut_rpm"),
                y_labels=("rev_limit",),
                x_unit="",
                x_scale=1.0,
                x_eq="X",
                x_dec=0,
                y_unit="",
                z_unit="RPM",
                z_scale=1.0,
                z_eq="X",
                z_dec=0,
                code_ref=None,
                compact=True,
                note=rev_note,
            ),
            MapSpec(
                name="trim_3d",
                category="trim",
                z_address=trim_3d[0],
                rows=rpm_n,
                cols=tps_n,
                elem_bytes=1,
                x_address=tps_addr,
                y_address=rpm_addr,
                x_labels=None,
                y_labels=None,
                x_unit="%",
                x_scale=TPS_SCALE,
                x_eq=TPS_EQ,
                x_dec=1,
                y_unit="RPM",
                z_unit="ratio",
                z_scale=TRIM_SCALE,
                z_eq=TRIM_EQ,
                z_dec=3,
                code_ref=trim_3d[1],
                compact=False,
                note="128-centered 2D u8 multiplier/trim map (128 = 1.000; research-only, --all-maps)",
            ),
            MapSpec(
                name="aux_u16_3d",
                category="aux",
                z_address=aux_u16[0],
                rows=rpm_n,
                cols=tps_n,
                elem_bytes=2,
                x_address=tps_addr,
                y_address=rpm_addr,
                x_labels=None,
                y_labels=None,
                x_unit="%",
                x_scale=TPS_SCALE,
                x_eq=TPS_EQ,
                x_dec=1,
                y_unit="RPM",
                z_unit="raw",
                z_scale=1.0,
                z_eq="X",
                z_dec=0,
                code_ref=aux_u16[1],
                compact=False,
                note="Auxiliary 2D u16le map on (TPS, RPM) (all-zero on PCX150; role unconfirmed, --all-maps)",
            ),
        )
    )
    return tuple(out)


_K1A_MAPS = _make_maps(
    tps_addr=0x39BFE,
    tps_n=29,
    rpm_addr=0x39C38,
    rpm_n=35,
    fuel_1=(0x3815E, 0x19BE8),
    fuel_2=(0x3894C, 0x19BFE),
    fuel_1d=(0x3913A, 0x19C40),
    ign_1=(0x39CA1, 0x21446),
    ign_2=(0x3A098, 0x21432),
    ign_1d=(0x39C7E, 0x21456),
    trim_3d=(0x3A83C, 0x2218E),
    aux_u16=(0x3AD2E, 0x18D7E),
    rev_addr=0x37E18,
    rev_note=(
        "Primary rev-limiter hysteresis pair [resume, cut] RPM (stock 9100/9200; "
        "read in fuel-cut 0x1A760 and ignition 0x213B0). Note: secondary pairs at "
        "0x37F02 and 0x38078 (9000/9100) are not altered automatically."
    ),
)

_PCX_N01_MAPS = _make_maps(
    tps_addr=0x19634,
    tps_n=25,
    rpm_addr=0x19666,
    rpm_n=35,
    fuel_1=(0x196AC, 0x25E46),
    fuel_2=(0x19D82, 0x25DF6),
    fuel_1d=None,
    ign_1=(0x1A47B, 0x2A4FC),
    ign_2=None,
    ign_1d=(0x1A458, 0x2A4B6),
    trim_3d=(0x1AA66, 0x2B2B6),
    aux_u16=(0x1B252, 0x25542),
    rev_addr=0x1890A,
    rev_note=(
        "Primary rev-limiter hysteresis pair [resume, cut] RPM (stock 9400/9600; "
        "read in fuel-cut 0x25F4C and ignition 0x2A474). Note: secondary pairs at "
        "0x18A02/0x18B74/0x1920C (9300/9400) are not altered automatically."
    ),
)

_PCX_N31_MAPS = _make_maps(
    tps_addr=0x19644,
    tps_n=25,
    rpm_addr=0x19676,
    rpm_n=35,
    fuel_1=(0x196BC, 0x25E6A),
    fuel_2=(0x19D92, 0x25E1A),
    fuel_1d=None,
    ign_1=(0x1A48B, 0x2A520),
    ign_2=None,
    ign_1d=(0x1A468, 0x2A4DA),
    trim_3d=(0x1AA76, 0x2B2DA),
    aux_u16=(0x1B268, 0x25566),
    rev_addr=0x1891A,
    rev_note=(
        "Primary rev-limiter hysteresis pair [resume, cut] RPM (stock 9400/9600). "
        "Note: secondary pair at 0x18A12 (9300/9400) is not altered automatically."
    ),
)

_VAR_B71_MAPS = _make_maps(
    tps_addr=0x1A6D0,
    tps_n=25,
    rpm_addr=0x1A702,
    rpm_n=29,
    fuel_1=(0x19208, 0x1FB00),
    fuel_2=(0x197B2, 0x1FB5C),
    fuel_1d=(0x19D5C, 0x1FAE6),
    ign_1=(0x1A759, 0x25884),
    ign_2=None,
    ign_1d=(0x1A73C, 0x2583C),
    trim_3d=(0x1AC4C, 0x26666),
    aux_u16=(0x1AFE4, 0x1F16A),
    rev_addr=0x18F30,
    rev_note=(
        "Primary rev-limiter hysteresis pair [resume, cut] RPM (stock 9850/10200; "
        "read in fuel-cut 0x1FCCA and ignition 0x25800). Note: secondary pairs at "
        "0x18FF2/0x19122/0x1A34E (9750/10200) are not altered automatically."
    ),
)

_K1A_LOOP = "boot 0x0140A..0x014B6 (r28=0x40000 @0x008EC); app 0x140B0..0x14132 (0x10004 check @0x14122)"
_V850_LOOP = "boot 0x04DB8..0x04EA8 (PCX-N01); app 0x180CC..0x1813C (0x10004 check @0x1813C)"

PROFILES: dict[str, CalibrationProfile] = {
    "30400-K1A-N01": CalibrationProfile(
        ecu_id="30400-K1A-N01",
        part_number="30400-K1A-N01",
        model="Honda BeAT 110 eSP (CBS)",
        years="2020-2023",
        mcu="Renesas RH850 (SH850)",
        flash_size=FLASH_SIZE_RH850,
        boot_stamp_offset=0x0577C,
        boot_stamp="SH850T01R100_PV103",
        id_offset=0x00800,
        ecmid_hex="01037A0000",
        cal_rev_hex="0F01",
        checksum_offset=0x3BF1C,
        blank_tail_start=0x3C4FC,
        tps_address=0x39BFE,
        tps_count=29,
        tps_code_ref=0x18D70,
        rpm_address=0x39C38,
        rpm_count=35,
        rpm_code_ref=0x18D5C,
        maps=_K1A_MAPS,
        reference_sha256="5ee9a7e786bca8c469747ae35be0875605aa50476163b11c0fe8955aaa09ac75",
        reference_md5="3302e568cfffa84c36ef463c4a759d88",
        reference_checksum=0x65861AD5,
        code_loop_note=_K1A_LOOP,
    ),
    "30400-K1A-N11": CalibrationProfile(
        ecu_id="30400-K1A-N11",
        part_number="30400-K1A-N11",
        model="Honda BeAT 110 eSP (CBS-ISS / Deluxe, rev 0F01)",
        years="2020-2023",
        mcu="Renesas RH850 (SH850)",
        flash_size=FLASH_SIZE_RH850,
        boot_stamp_offset=0x0577C,
        boot_stamp="SH850T01R100_PV103",
        id_offset=0x00800,
        ecmid_hex="0103790000",
        cal_rev_hex="0F01",
        checksum_offset=0x3BF1C,
        blank_tail_start=0x3C4FC,
        tps_address=0x39BFE,
        tps_count=29,
        tps_code_ref=0x18D70,
        rpm_address=0x39C38,
        rpm_count=35,
        rpm_code_ref=0x18D5C,
        maps=_K1A_MAPS,
        reference_sha256="8bc79882a7e8f45dd64f6bbc67438282c575af415211efe7f1ae3f526d239a3d",
        reference_md5="b98710752a3dba49cb3b938b0f20d6af",
        reference_checksum=0x570B70F8,
        code_loop_note=_K1A_LOOP,
    ),
    "30400-K1A-N12": CalibrationProfile(
        ecu_id="30400-K1A-N12",
        part_number="30400-K1A-N12",
        model="Honda BeAT 110 eSP (CBS-ISS / Deluxe, rev 0F02)",
        years="2021-2023",
        mcu="Renesas RH850 (SH850)",
        flash_size=FLASH_SIZE_RH850,
        boot_stamp_offset=0x0577C,
        boot_stamp="SH850T01R100_PV103",
        id_offset=0x00800,
        ecmid_hex="0103790000",
        cal_rev_hex="0F02",
        checksum_offset=0x3BF1C,
        blank_tail_start=0x3C4FC,
        tps_address=0x39BFE,
        tps_count=29,
        tps_code_ref=0x18D70,
        rpm_address=0x39C38,
        rpm_count=35,
        rpm_code_ref=0x18D5C,
        maps=_K1A_MAPS,
        reference_sha256="e6a3dc2202d08beaae0ac6bdd461f2b30bfe4a8973c1439f8da4921c7adaea15",
        reference_md5="d170bbb3c338fb4e7b6a9070d8c9b3a6",
        reference_checksum=0xE84D17E0,
        code_loop_note=_K1A_LOOP,
    ),
    "30400-K97G-N01": CalibrationProfile(
        ecu_id="30400-K97G-N01",
        part_number="30400-K97G-N01",
        model="Honda PCX 150 CBS",
        years="2018-2020",
        mcu="Renesas V850 (SV850)",
        flash_size=FLASH_SIZE_V850,
        boot_stamp_offset=0x0696C,
        boot_stamp="SV850T06C121RV101",
        id_offset=0x00788,
        ecmid_hex="0102C70000",
        cal_rev_hex="0F01",
        checksum_offset=0x1C33C,
        blank_tail_start=0x3801E,
        tps_address=0x19634,
        tps_count=25,
        tps_code_ref=0x25532,
        rpm_address=0x19666,
        rpm_count=35,
        rpm_code_ref=0x2551E,
        maps=_PCX_N01_MAPS,
        reference_sha256="0c2c0ca4767e2dc6310eb4a7076161c844b56990a55273e3600dc90447de68de",
        reference_md5="58a174dea9f7980b4025d60dc03af71e",
        reference_checksum=0xEF1F5F7E,
        code_loop_note=_V850_LOOP,
    ),
    "30400-K97G-N31": CalibrationProfile(
        ecu_id="30400-K97G-N31",
        part_number="30400-K97G-N31",
        model="Honda PCX 150 ABS",
        years="2018-2020",
        mcu="Renesas V850 (SV850)",
        flash_size=FLASH_SIZE_V850,
        boot_stamp_offset=0x0696C,
        boot_stamp="SV850T06C121RV101",
        id_offset=0x00788,
        ecmid_hex="0103470000",
        cal_rev_hex="0F01",
        checksum_offset=0x1C354,
        blank_tail_start=0x381BE,
        tps_address=0x19644,
        tps_count=25,
        tps_code_ref=0x25556,
        rpm_address=0x19676,
        rpm_count=35,
        rpm_code_ref=0x25542,
        maps=_PCX_N31_MAPS,
        reference_sha256="717bfc2d4d695da5bca6297e92fa626be6724d791af914cd19b464a652a9e8f8",
        reference_md5="5215fec0e7ee8e5875bf402e11a04784",
        reference_checksum=0x1D0E4D7B,
        code_loop_note=_V850_LOOP,
    ),
    "30400-K60R-B71": CalibrationProfile(
        ecu_id="30400-K60R-B71",
        part_number="30400-K60R-B71",
        model="Honda Vario 125 eSP",
        years="2018-2022",
        mcu="Renesas V850 (SV850)",
        flash_size=FLASH_SIZE_V850,
        boot_stamp_offset=0x06B9C,
        boot_stamp="SV850T06C121RV101",
        id_offset=0x00788,
        ecmid_hex="0103090000",
        cal_rev_hex="0F01",
        checksum_offset=0x1BF70,
        blank_tail_start=0x37728,
        tps_address=0x1A6D0,
        tps_count=25,
        tps_code_ref=0x1F15A,
        rpm_address=0x1A702,
        rpm_count=29,
        rpm_code_ref=0x1F146,
        maps=_VAR_B71_MAPS,
        reference_sha256="8beede78b26ef2fb515efe1736131657208ca5dbbeb31ed5495ac304cd35baf1",
        reference_md5="adf476ba9c89765108e3542399829453",
        reference_checksum=0xF53370FC,
        code_loop_note=_V850_LOOP,
    ),
}


def sum32le(buf: bytes | bytearray | memoryview) -> int:
    """Return modulo-2^32 sum of little-endian 32-bit unsigned words over ``buf``."""
    mv = memoryview(buf)
    if len(mv) % 4 != 0:
        raise HondaShindengenError(f"image length {len(mv)} is not 4-byte aligned")
    return sum(struct.unpack(f"<{len(mv) // 4}I", mv)) & 0xFFFFFFFF


def _find_banner_marker(data: bytes) -> list[int]:
    hits: list[int] = []
    pos = BANNER_SCAN_START
    while True:
        idx = data.find(BANNER_MARKER, pos, BANNER_SCAN_END)
        if idx < 0:
            break
        hits.append(idx)
        pos = idx + 1
    return hits


def _find_boot_stamp(data: bytes) -> tuple[int, str] | None:
    for prefix in (b"SH850", b"SV850"):
        idx = data.find(prefix, 0, BOOT_END)
        if idx >= 0:
            end = idx
            while end < min(BOOT_END, idx + 32) and 0x20 <= data[end] < 0x7F:
                end += 1
            if end - idx >= 10:
                return idx, data[idx:end].decode("ascii")
    return None


def find_checksum_slots(data: bytes | bytearray | memoryview) -> list[int]:
    """Return every 4-byte-aligned compensating-slot candidate inside app flash."""
    buf = bytes(data)
    hits: list[int] = []
    hi = len(buf) - SLOT_TAIL_MARGIN
    for s in range(SLOT_SCAN_START, hi, 4):
        if buf[s - 2 : s] != b"\x00\x00":
            continue
        if buf[s + 4 : s + 6] != b"\xd0\x07":
            continue
        v8, v10 = struct.unpack_from("<HH", buf, s + 8)
        if v8 == 0 or v10 != 2 * v8:
            continue
        if buf[s + 14 : s + 16] != b"\x01\x00":
            continue
        if buf[s + 24] != 0x0F or buf[s + 26 : s + 28] != b"\xee\x00":
            continue
        hits.append(s)
    return hits


def _match_header_envelope(data: bytes) -> bool:
    if len(data) not in VALID_SIZES:
        return False
    if struct.unpack_from("<H", data, 0)[0] != RESET_JR32_OPCODE:
        return False
    disp = struct.unpack_from("<i", data, 2)[0]
    if not (0x0400 < disp < BOOT_END and disp % 2 == 0):
        return False
    if struct.unpack_from("<I", data, APP_MAGIC_OFFSET)[0] != APP_MAGIC_VALUE:
        return False
    if struct.unpack_from("<I", data, len(data) - 4)[0] != TRAILER_MAGIC_VALUE:
        return False
    return _find_boot_stamp(data) is not None or bool(_find_banner_marker(data))


def _read_ecmid(data: bytes, id_offset: int) -> str | None:
    if id_offset < 0 or id_offset + 14 > BOOT_END:
        return None
    if data[id_offset + 3] != 0x00:
        return None
    if data[id_offset + 10 : id_offset + 14] != BANNER_MARKER:
        return None
    # Only the 3-byte public ECMID is read; bytes +4..+10 are opaque and never accessed.
    return (data[id_offset : id_offset + 3] + b"\x00\x00").hex().upper()


def _match_profile(
    data: bytes,
    ecmid_hex: str | None,
    slot: int | None,
    cal_rev_hex: str | None,
) -> CalibrationProfile | None:
    if ecmid_hex is None or slot is None or cal_rev_hex is None:
        return None
    for prof in PROFILES.values():
        if prof.flash_size != len(data):
            continue
        if prof.ecmid_hex != ecmid_hex or prof.cal_rev_hex != cal_rev_hex:
            continue
        if prof.checksum_offset != slot:
            continue
        stamp_bytes = prof.boot_stamp.encode("ascii")
        if data[prof.boot_stamp_offset : prof.boot_stamp_offset + len(stamp_bytes)] != stamp_bytes:
            continue
        if _read_ecmid(data, prof.id_offset) != prof.ecmid_hex:
            continue
        return prof
    return None


def checksum_record(raw: bytes | bytearray | memoryview) -> dict[str, Any] | None:
    """Return checksum verification record for a Honda Shindengen dump, or ``None``."""
    data = bytes(raw)
    if not _match_header_envelope(data):
        return None

    stamp_hit = _find_boot_stamp(data)
    stamp_off = stamp_hit[0] if stamp_hit else None
    boot_stamp = stamp_hit[1] if stamp_hit else None

    marker_hits = _find_banner_marker(data)
    default_id_off = 0x00800 if len(data) == FLASH_SIZE_RH850 else 0x00788
    if data[default_id_off + 10 : default_id_off + 14] == BANNER_MARKER:
        id_offset: int | None = default_id_off
    else:
        id_offset = marker_hits[0] - 10 if marker_hits else None
    ecmid_hex = _read_ecmid(data, id_offset) if id_offset is not None else None

    bypass_byte = data[BYPASS_FLAG_OFFSET]
    bypass_ok = bypass_byte == 0x00

    slots = find_checksum_slots(data)
    slot = slots[0] if len(slots) == 1 else None
    cal_rev_hex = data[slot + 24 : slot + 26].hex().upper() if slot is not None else None

    prof = _match_profile(data, ecmid_hex, slot, cal_rev_hex)
    whole_sum = sum32le(data)
    sum_ok = whole_sum == SUM32_TARGET

    stored: int | None = None
    computed: int | None = None
    if slot is not None:
        stored = struct.unpack_from("<I", data, slot)[0]
        computed = (SUM32_TARGET - ((whole_sum - stored) & 0xFFFFFFFF)) & 0xFFFFFFFF

    reasons: list[str] = []
    if not bypass_ok:
        reasons.append(
            f"checksum-bypass flag byte at 0x{BYPASS_FLAG_OFFSET:05X} is "
            f"0x{bypass_byte:02X}, expected 0x00 (refused)"
        )
    if len(slots) == 0:
        reasons.append("compensating checksum-slot anchor not found (repair refused)")
    elif len(slots) > 1:
        reasons.append(
            f"ambiguous compensating checksum-slot anchors ({[hex(s) for s in slots]}; repair refused)"
        )
    if not sum_ok:
        if slot is not None and stored is not None and computed is not None:
            reasons.append(
                f"whole-image sum32le is 0x{whole_sum:08X}, expected 0x00000000 "
                f"(slot 0x{slot:05X}: 0x{stored:08X} -> 0x{computed:08X})"
            )
        else:
            reasons.append(
                f"whole-image sum32le is 0x{whole_sum:08X}, expected 0x00000000"
            )

    repairable = bool(bypass_ok and slot is not None and (prof is None or prof.checksum_offset == slot))
    ok = bool(bypass_ok and sum_ok and slot is not None)

    return {
        "algorithm": "honda_shindengen",
        "ecu_id": prof.ecu_id if prof else None,
        "part_number": prof.part_number if prof else None,
        "model": prof.model if prof else None,
        "mcu": prof.mcu if prof else ("Renesas RH850 (SH850)" if len(data) == FLASH_SIZE_RH850 else "Renesas V850 (SV850)"),
        "ecmid": ecmid_hex,
        "cal_rev": cal_rev_hex,
        "boot_stamp": boot_stamp,
        "boot_stamp_offset": stamp_off,
        "flash_size": len(data),
        "checksum_offset": slot,
        "checksum_spans": [[slot, 4]] if slot is not None else [],
        "slot_candidates": len(slots),
        "stored": stored,
        "computed": computed,
        "target": SUM32_TARGET,
        "sum32le": whole_sum,
        "sum_ok": sum_ok,
        "bypass_flag": bypass_byte,
        "bypass_ok": bypass_ok,
        "repairable": repairable,
        "reasons": reasons,
        "ok": ok,
    }


def repair_checksum(raw: bytes | bytearray | memoryview) -> bytes:
    """Recompute the unique 4-byte ``u32le`` compensating slot so ``sum32le == 0``.

    Never modifies ``[0x00000, 0x10000)`` or any byte outside the 4-byte slot.
    Refuses unrecognised images, non-zero ``0x10004`` bypass flags, and missing
    or ambiguous slot anchors.
    """
    data = bytes(raw)
    rec = checksum_record(data)
    if rec is None:
        raise HondaShindengenError(
            "image is not a recognised 256 KiB / 384 KiB Honda Shindengen V850/RH850 readout"
        )
    if not rec["bypass_ok"]:
        raise HondaShindengenError(
            f"refusing to repair image with non-zero checksum-bypass byte "
            f"0x{rec['bypass_flag']:02X} at 0x{BYPASS_FLAG_OFFSET:05X}"
        )
    slot = rec["checksum_offset"]
    if slot is None or not rec["repairable"] or rec["computed"] is None:
        raise HondaShindengenError(
            f"refusing to repair image without a unique compensating checksum slot "
            f"(found {rec['slot_candidates']})"
        )
    if slot < SLOT_SCAN_START or slot + 4 > len(data) - 4:
        raise HondaShindengenError(f"checksum slot 0x{slot:05X} outside writable app flash")
    out = bytearray(data)
    struct.pack_into("<I", out, slot, rec["computed"])
    if sum32le(out) != SUM32_TARGET:
        raise HondaShindengenError("internal error: repaired sum32le is non-zero")
    return bytes(out)


def _check_mov_imm32(data: bytes, operand_off: int, target: int, label: str) -> str | None:
    if operand_off < BOOT_END + 2 or operand_off + 4 > len(data) or operand_off % 2 != 0:
        return f"{label} code ref 0x{operand_off:05X} out of range"
    op = struct.unpack_from("<H", data, operand_off - 2)[0]
    if (op & MOV_IMM32_MASK) != MOV_IMM32_OPCODE:
        return f"{label} at 0x{operand_off - 2:05X} is opcode 0x{op:04X}, expected mov imm32"
    val = struct.unpack_from("<I", data, operand_off)[0]
    if val != target:
        return f"{label} code ref 0x{operand_off:05X} loads 0x{val:08X}, expected 0x{target:08X}"
    return None


def _is_non_decreasing(vals: tuple[int, ...]) -> bool:
    return len(vals) >= 2 and all(a <= b for a, b in zip(vals, vals[1:])) and vals[0] < vals[-1]


def _validate_profile_layout(data: bytes, prof: CalibrationProfile) -> list[str]:
    errs: list[str] = []
    for lbl, ref, target in (
        ("tps_axis", prof.tps_code_ref, prof.tps_address),
        ("rpm_axis", prof.rpm_code_ref, prof.rpm_address),
    ):
        e = _check_mov_imm32(data, ref, target, lbl)
        if e:
            errs.append(e)

    tps = struct.unpack_from(f"<{prof.tps_count}H", data, prof.tps_address)
    rpm = struct.unpack_from(f"<{prof.rpm_count}H", data, prof.rpm_address)
    if not _is_non_decreasing(tps):
        errs.append(f"TPS axis at 0x{prof.tps_address:05X} is not non-decreasing")
    if not _is_non_decreasing(rpm):
        errs.append(f"RPM axis at 0x{prof.rpm_address:05X} is not non-decreasing")

    spans: list[tuple[int, int, str]] = [
        (prof.checksum_offset, prof.checksum_offset + 4, "checksum_slot"),
        (prof.tps_address, prof.tps_address + prof.tps_count * 2, "tps_axis"),
        (prof.rpm_address, prof.rpm_address + prof.rpm_count * 2, "rpm_axis"),
    ]
    for spec in prof.maps:
        if spec.z_address < BOOT_END + 8 or spec.end_address > len(data) - 4:
            errs.append(f"{spec.name} at 0x{spec.z_address:05X} outside writable app flash")
            continue
        if spec.code_ref is not None:
            e = _check_mov_imm32(data, spec.code_ref, spec.z_address, spec.name)
            if e:
                errs.append(e)
        if spec.category == "rev_limit":
            res, cut = struct.unpack_from("<HH", data, spec.z_address)
            if not (REV_LIMIT_MIN_RPM <= res < cut <= REV_LIMIT_MAX_RPM):
                errs.append(
                    f"rev_limit_primary at 0x{spec.z_address:05X} ({res}, {cut}) RPM is implausible"
                )
        spans.append((spec.z_address, spec.end_address, spec.name))

    spans.sort()
    for (s0, e0, n0), (s1, _e1, n1) in zip(spans, spans[1:]):
        if s1 < e0:
            errs.append(f"overlapping spans: {n0} ends 0x{e0:05X}, {n1} starts 0x{s1:05X}")
    return errs


def _format_checksum_dict(rec: dict[str, Any], prof: CalibrationProfile | None) -> dict[str, Any]:
    slot = rec["checksum_offset"]
    return {
        "algorithm": "honda_shindengen",
        "range": f"0x00000..0x{rec['flash_size'] - 1:05X}",
        "bootloader_read_only": f"0x{BOOT_START:05X}..0x{BOOT_END - 1:05X}",
        "offset": f"0x{slot:05X}" if slot is not None else None,
        "slot_candidates": rec["slot_candidates"],
        "stored": f"0x{rec['stored']:08X}" if rec["stored"] is not None else None,
        "computed": f"0x{rec['computed']:08X}" if rec["computed"] is not None else None,
        "sum32le": f"0x{rec['sum32le']:08X}",
        "target": f"0x{SUM32_TARGET:08X}",
        "bypass_flag": f"0x{rec['bypass_flag']:02X}",
        "bypass_ok": bool(rec["bypass_ok"]),
        "ecu_routine": prof.code_loop_note if prof else "bootloader + app sum32le == 0 loop",
        "repairable": bool(rec["repairable"]),
        "reasons": list(rec["reasons"]),
        "ok": bool(rec["ok"]),
    }


@dataclass(frozen=True)
class VerificationReport:
    ok: bool
    layout_ok: bool
    checksum_ok: bool
    repairable: bool
    editable: bool
    size: int
    sha256: str
    ecu_id: str | None
    ecmid: str | None
    cal_rev: str | None
    mcu: str | None
    boot_stamp: str | None
    profile: CalibrationProfile | None
    checksum: dict[str, Any] | None
    map_errors: tuple[str, ...]
    blocked_reason: str | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "layout_ok": self.layout_ok,
            "checksum_ok": self.checksum_ok,
            "repairable": self.repairable,
            "editable": self.editable,
            "size": self.size,
            "sha256": self.sha256,
            "ecu_id": self.ecu_id,
            "part_number": self.profile.part_number if self.profile else None,
            "model": self.profile.model if self.profile else None,
            "years": self.profile.years if self.profile else None,
            "mcu": self.mcu,
            "ecmid": self.ecmid,
            "cal_rev": self.cal_rev,
            "boot_stamp": self.boot_stamp,
            "matches_reference_sha256": bool(
                self.profile and self.sha256 == self.profile.reference_sha256
            ),
            "checksum": self.checksum,
            "map_errors": list(self.map_errors),
            "blocked_reason": self.blocked_reason,
        }


def verify_image(raw: bytes | bytearray | memoryview) -> VerificationReport:
    data = bytes(raw)
    sha = hashlib.sha256(data).hexdigest()
    rec = checksum_record(data)
    if rec is None:
        return VerificationReport(
            ok=False,
            layout_ok=False,
            checksum_ok=False,
            repairable=False,
            editable=False,
            size=len(data),
            sha256=sha,
            ecu_id=None,
            ecmid=None,
            cal_rev=None,
            mcu=None,
            boot_stamp=None,
            profile=None,
            checksum=None,
            map_errors=(),
            blocked_reason=(
                "not a recognised 256 KiB / 384 KiB Honda Shindengen V850/RH850 readout "
                "(requires jr32 reset vector, 0xA5A5A5A5 @0x10000, 0x5A5A5A5A @end-4, "
                "and SH850/SV850 stamp or boot banner marker)"
            ),
        )

    prof = PROFILES.get(rec["ecu_id"]) if rec["ecu_id"] else None
    map_errors: list[str] = []
    if prof is not None:
        map_errors = _validate_profile_layout(data, prof)

    layout_ok = bool(prof is not None and not map_errors and rec["bypass_ok"])
    checksum_ok = bool(rec["ok"])
    repairable = bool(rec["repairable"])
    editable = bool(layout_ok and repairable)
    ok = bool(checksum_ok and (prof is None or not map_errors))

    blocked: str | None = None
    if not rec["bypass_ok"]:
        blocked = rec["reasons"][0]
    elif rec["checksum_offset"] is None:
        blocked = "; ".join(rec["reasons"])
    elif prof is None:
        blocked = (
            f"unregistered Honda Shindengen variant (size=0x{len(data):X}, "
            f"ecmid={rec['ecmid']!r}, cal_rev={rec['cal_rev']!r}, "
            f"slot=0x{rec['checksum_offset']:05X}); checksum verification/repair only"
        )
    elif map_errors:
        blocked = "; ".join(map_errors[:4])
    elif not checksum_ok:
        blocked = "; ".join(rec["reasons"])

    return VerificationReport(
        ok=ok,
        layout_ok=layout_ok,
        checksum_ok=checksum_ok,
        repairable=repairable,
        editable=editable,
        size=len(data),
        sha256=sha,
        ecu_id=rec["ecu_id"],
        ecmid=rec["ecmid"],
        cal_rev=rec["cal_rev"],
        mcu=rec["mcu"],
        boot_stamp=rec["boot_stamp"],
        profile=prof,
        checksum=_format_checksum_dict(rec, prof),
        map_errors=tuple(map_errors),
        blocked_reason=blocked,
    )


def _read_elem(buf: bytes | bytearray, off: int, elem_bytes: int) -> int:
    return buf[off] if elem_bytes == 1 else struct.unpack_from("<H", buf, off)[0]


def _write_elem(buf: bytearray, off: int, elem_bytes: int, val: int) -> None:
    if elem_bytes == 1:
        buf[off] = val
    else:
        struct.pack_into("<H", buf, off, val)


def _summarize_map(data: bytes, spec: MapSpec, *, include_grid: bool) -> dict[str, Any]:
    raw_vals = [
        _read_elem(data, spec.z_address + i * spec.elem_bytes, spec.elem_bytes)
        for i in range(spec.cells)
    ]
    lo_r, hi_r = min(raw_vals), max(raw_vals)
    lo_d = round(lo_r * spec.z_scale, spec.z_dec) if spec.z_dec else int(round(lo_r * spec.z_scale))
    hi_d = round(hi_r * spec.z_scale, spec.z_dec) if spec.z_dec else int(round(hi_r * spec.z_scale))
    entry: dict[str, Any] = {
        "name": spec.name,
        "category": spec.category,
        "z_offset": f"0x{spec.z_address:05X}",
        "rows": spec.rows,
        "cols": spec.cols,
        "elem_bytes": spec.elem_bytes,
        "signed": False,
        "x_offset": f"0x{spec.x_address:05X}" if spec.x_address is not None else None,
        "y_offset": f"0x{spec.y_address:05X}" if spec.y_address is not None else None,
        "code_ref": f"0x{spec.code_ref:05X}" if spec.code_ref is not None else None,
        "x_unit": spec.x_unit,
        "y_unit": spec.y_unit,
        "z_unit": spec.z_unit,
        "z_scale": spec.z_scale,
        "compact": spec.compact,
        "raw_range": [lo_r, hi_r],
        "display_range": [lo_d, hi_d],
        "note": spec.note,
    }
    if include_grid:
        if spec.x_address is not None:
            xs = struct.unpack_from(f"<{spec.cols}H", data, spec.x_address)
            entry["x_axis_raw"] = list(xs)
            entry["x_axis"] = [
                round(v * spec.x_scale, spec.x_dec) if spec.x_dec else v for v in xs
            ]
        elif spec.x_labels is not None:
            entry["x_axis"] = list(spec.x_labels)
        if spec.y_address is not None:
            ys = list(struct.unpack_from(f"<{spec.rows}H", data, spec.y_address))
            entry["y_axis_raw"] = ys
            entry["y_axis"] = ys
        elif spec.y_labels is not None:
            entry["y_axis"] = list(spec.y_labels)
        grid_raw = [raw_vals[r * spec.cols : (r + 1) * spec.cols] for r in range(spec.rows)]
        entry["values_raw"] = grid_raw
        entry["values"] = [
            [round(v * spec.z_scale, spec.z_dec) if spec.z_dec else v for v in row]
            for row in grid_raw
        ]
    return entry


def inspect_image(
    raw: bytes | bytearray | memoryview,
    path: str | None = None,
    *,
    map_name: str | None = None,
) -> dict[str, Any]:
    data = bytes(raw)
    rep = verify_image(data)
    maps_out: dict[str, Any] = {}
    selected: dict[str, Any] | None = None
    if rep.profile is not None and rep.layout_ok:
        by_name = rep.profile.map_by_name
        if map_name is not None and map_name not in by_name:
            raise HondaShindengenError(
                f"unknown map {map_name!r} for {rep.profile.ecu_id}; "
                f"available: {sorted(by_name)}"
            )
        for spec in rep.profile.maps:
            maps_out[spec.name] = _summarize_map(data, spec, include_grid=False)
        if map_name is not None:
            selected = _summarize_map(data, by_name[map_name], include_grid=True)
    elif map_name is not None:
        raise HondaShindengenError(
            f"cannot inspect map {map_name!r}: {rep.blocked_reason or 'layout unavailable'}"
        )

    payload: dict[str, Any] = {
        "writes_file": False,
        "path": path,
        "ecu_id": rep.ecu_id,
        "part_number": rep.profile.part_number if rep.profile else None,
        "model": rep.profile.model if rep.profile else None,
        "mcu": rep.mcu,
        "ecmid": rep.ecmid,
        "cal_rev": rep.cal_rev,
        "boot_stamp": rep.boot_stamp,
        "verification": rep.as_dict(),
        "maps": maps_out,
        "selected_map": selected,
        "flash_ready": False,
        "hardware_tested": False,
        "upstream_source": UPSTREAM_SOURCE,
        "not_claimed": dict(NOT_CLAIMED),
    }
    return payload


@dataclass(frozen=True)
class BuildResult:
    source_sha256: str
    output_sha256: str
    output_bytes: bytes
    ecu_id: str
    part_number: str
    model: str
    ecmid: str
    cal_rev: str
    checksum_offset: int
    changed_bytes: int
    changed_cells: int
    checksum_before: str
    checksum_after: str
    checksum_updated: bool
    bootloader_preserved: bool
    byte_identical_to_source: bool

    def metadata_dict(self) -> dict[str, Any]:
        return {
            "source_sha256": self.source_sha256,
            "output_sha256": self.output_sha256,
            "size": len(self.output_bytes),
            "ecu_id": self.ecu_id,
            "part_number": self.part_number,
            "model": self.model,
            "ecmid": self.ecmid,
            "cal_rev": self.cal_rev,
            "checksum_offset": f"0x{self.checksum_offset:05X}",
            "changed_bytes": self.changed_bytes,
            "changed_cells": self.changed_cells,
            "checksum_before": self.checksum_before,
            "checksum_after": self.checksum_after,
            "checksum_updated": self.checksum_updated,
            "bootloader_preserved": self.bootloader_preserved,
            "byte_identical_to_source": self.byte_identical_to_source,
            "flash_ready": False,
            "hardware_tested": False,
        }


def _require_int(val: Any, label: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise HondaShindengenError(f"{label} must be an integer")
    return val


def _require_num(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise HondaShindengenError(f"{label} must be a finite number")
    return float(val)


def _round_half_away(x: float) -> int:
    return int(math.floor(x + 0.5)) if x >= 0 else int(math.ceil(x - 0.5))


def apply_edits(
    raw: bytes | bytearray | memoryview,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    allow_checksum_repair: bool = False,
) -> BuildResult:
    """Apply bounded calibration edits and recompute the compensating ``u32le`` slot."""
    if not isinstance(edits, list):
        raise HondaShindengenError("edits must be a JSON list")
    data = bytes(raw)
    src_sha = hashlib.sha256(data).hexdigest()
    if expected_source_sha256 is not None:
        if not isinstance(expected_source_sha256, str) or src_sha != expected_source_sha256.strip():
            raise HondaShindengenError(
                f"source SHA-256 mismatch: expected {expected_source_sha256!r}, got {src_sha}"
            )

    rep = verify_image(data)
    if rep.checksum is None:
        raise HondaShindengenError(rep.blocked_reason or "unrecognised image")
    if not rep.repairable:
        raise HondaShindengenError(rep.blocked_reason or "image is not repairable")
    if not rep.checksum_ok and not allow_checksum_repair:
        raise HondaShindengenError(
            "source checksum is invalid; pass allow_checksum_repair=true to repair it"
        )

    before_rec = checksum_record(data)
    assert before_rec is not None and before_rec["checksum_offset"] is not None
    slot = int(before_rec["checksum_offset"])
    cs_before = f"0x{before_rec['stored']:08X}"

    if edits and (rep.profile is None or not rep.editable):
        raise HondaShindengenError(
            f"editing refused: {rep.blocked_reason or 'unregistered or invalid map layout'}"
        )

    out = bytearray(data)
    touched: set[int] = set()
    changed_cells = 0

    def _claim(off: int, length: int, label: str) -> None:
        span = set(range(off, off + length))
        if span & touched:
            raise HondaShindengenError(f"overlapping edit touching {label} at 0x{off:05X}")
        touched.update(span)

    by_name = rep.profile.map_by_name if rep.profile is not None else {}

    for idx, ed in enumerate(edits):
        if not isinstance(ed, dict):
            raise HondaShindengenError(f"edit[{idx}] must be a JSON object")
        kind = ed.get("kind")
        if kind == "cell":
            extra = set(ed) - {"kind", "map", "row", "col", "raw"}
            if extra:
                raise HondaShindengenError(f"edit[{idx}] unknown cell fields: {sorted(extra)}")
            mname = ed.get("map")
            if not isinstance(mname, str) or mname not in by_name:
                raise HondaShindengenError(f"edit[{idx}] unknown map {mname!r}")
            spec = by_name[mname]
            if spec.category == "rev_limit":
                raise HondaShindengenError(
                    f"edit[{idx}] use kind='rev_limit' (with resume_rpm and cut_rpm) for rev_limit_primary"
                )
            row = _require_int(ed.get("row"), f"edit[{idx}].row")
            col = _require_int(ed.get("col"), f"edit[{idx}].col")
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            if not (0 <= row < spec.rows and 0 <= col < spec.cols):
                raise HondaShindengenError(
                    f"edit[{idx}] ({row},{col}) outside {spec.rows}x{spec.cols}"
                )
            hi = (1 << (spec.elem_bytes * 8)) - 1
            if not (0 <= new_raw <= hi):
                raise HondaShindengenError(f"edit[{idx}].raw {new_raw} outside 0..{hi}")
            off = spec.z_address + (row * spec.cols + col) * spec.elem_bytes
            old_raw = _read_elem(out, off, spec.elem_bytes)
            if spec.category == "ign":
                if abs(new_raw - old_raw) > IGN_DELTA_MAX:
                    raise HondaShindengenError(
                        f"edit[{idx}] ignition delta {new_raw - old_raw:+d} exceeds +-{IGN_DELTA_MAX}"
                    )
            else:
                margin = max(
                    int(math.ceil(abs(old_raw) * SCALE_PCT_MAX / 100.0)),
                    CELL_SMALL_ABS_MARGIN,
                )
                if abs(new_raw - old_raw) > margin:
                    raise HondaShindengenError(
                        f"edit[{idx}] delta {new_raw - old_raw:+d} exceeds +-{margin} "
                        f"(+-{SCALE_PCT_MAX:.0f}% / min +-{CELL_SMALL_ABS_MARGIN})"
                    )
            _claim(off, spec.elem_bytes, f"{spec.name}[{row},{col}]")
            if new_raw != old_raw:
                _write_elem(out, off, spec.elem_bytes, new_raw)
                changed_cells += 1

        elif kind == "scale":
            extra = set(ed) - {"kind", "map", "pct"}
            if extra:
                raise HondaShindengenError(f"edit[{idx}] unknown scale fields: {sorted(extra)}")
            mname = ed.get("map")
            if not isinstance(mname, str) or mname not in by_name:
                raise HondaShindengenError(f"edit[{idx}] unknown map {mname!r}")
            spec = by_name[mname]
            if spec.category not in ("fuel", "trim", "aux"):
                raise HondaShindengenError(
                    f"edit[{idx}] kind='scale' is not allowed on {spec.category!r} maps"
                )
            pct = _require_num(ed.get("pct"), f"edit[{idx}].pct")
            if not (-SCALE_PCT_MAX <= pct <= SCALE_PCT_MAX):
                raise HondaShindengenError(f"edit[{idx}].pct {pct} outside +-{SCALE_PCT_MAX:.0f}%")
            _claim(spec.z_address, spec.byte_size, spec.name)
            factor = 1.0 + pct / 100.0
            hi = (1 << (spec.elem_bytes * 8)) - 1
            for i in range(spec.cells):
                off = spec.z_address + i * spec.elem_bytes
                old_raw = _read_elem(out, off, spec.elem_bytes)
                new_raw = max(0, min(hi, _round_half_away(old_raw * factor)))
                if new_raw != old_raw:
                    _write_elem(out, off, spec.elem_bytes, new_raw)
                    changed_cells += 1

        elif kind == "offset":
            extra = set(ed) - {"kind", "map", "delta_raw"}
            if extra:
                raise HondaShindengenError(f"edit[{idx}] unknown offset fields: {sorted(extra)}")
            mname = ed.get("map")
            if not isinstance(mname, str) or mname not in by_name:
                raise HondaShindengenError(f"edit[{idx}] unknown map {mname!r}")
            spec = by_name[mname]
            if spec.category != "ign":
                raise HondaShindengenError(
                    f"edit[{idx}] kind='offset' is allowed on ignition maps only"
                )
            delta = _require_int(ed.get("delta_raw"), f"edit[{idx}].delta_raw")
            if not (-IGN_DELTA_MAX <= delta <= IGN_DELTA_MAX):
                raise HondaShindengenError(
                    f"edit[{idx}].delta_raw {delta} exceeds +-{IGN_DELTA_MAX}"
                )
            _claim(spec.z_address, spec.byte_size, spec.name)
            for i in range(spec.cells):
                off = spec.z_address + i * spec.elem_bytes
                old_raw = out[off]
                new_raw = max(0, min(255, old_raw + delta))
                if new_raw != old_raw:
                    out[off] = new_raw
                    changed_cells += 1

        elif kind == "rev_limit":
            extra = set(ed) - {"kind", "resume_rpm", "cut_rpm"}
            if extra:
                raise HondaShindengenError(f"edit[{idx}] unknown rev_limit fields: {sorted(extra)}")
            spec = by_name["rev_limit_primary"]
            resume_rpm = _require_int(ed.get("resume_rpm"), f"edit[{idx}].resume_rpm")
            cut_rpm = _require_int(ed.get("cut_rpm"), f"edit[{idx}].cut_rpm")
            if not (REV_LIMIT_MIN_RPM <= resume_rpm < cut_rpm <= REV_LIMIT_MAX_RPM):
                raise HondaShindengenError(
                    f"edit[{idx}] rev_limit ({resume_rpm}, {cut_rpm}) must satisfy "
                    f"{REV_LIMIT_MIN_RPM} <= resume < cut <= {REV_LIMIT_MAX_RPM}"
                )
            if cut_rpm - resume_rpm < REV_LIMIT_MIN_HYST_RPM:
                raise HondaShindengenError(
                    f"edit[{idx}] rev_limit hysteresis {cut_rpm - resume_rpm} RPM "
                    f"is below minimum {REV_LIMIT_MIN_HYST_RPM} RPM"
                )
            old_res, old_cut = struct.unpack_from("<HH", out, spec.z_address)
            if (
                abs(resume_rpm - old_res) > REV_LIMIT_DELTA_MAX_RPM
                or abs(cut_rpm - old_cut) > REV_LIMIT_DELTA_MAX_RPM
            ):
                raise HondaShindengenError(
                    f"edit[{idx}] rev_limit step exceeds +-{REV_LIMIT_DELTA_MAX_RPM} RPM "
                    f"(stock/current {old_res}/{old_cut})"
                )
            _claim(spec.z_address, 4, spec.name)
            if resume_rpm != old_res:
                struct.pack_into("<H", out, spec.z_address, resume_rpm)
                changed_cells += 1
            if cut_rpm != old_cut:
                struct.pack_into("<H", out, spec.z_address + 2, cut_rpm)
                changed_cells += 1

        else:
            raise HondaShindengenError(
                f"edit[{idx}] unsupported kind {kind!r}; expected "
                "'cell', 'scale', 'offset', or 'rev_limit'"
            )

    repaired = repair_checksum(out)
    after_rec = checksum_record(repaired)
    assert after_rec is not None and after_rec["stored"] is not None
    cs_after = f"0x{after_rec['stored']:08X}"

    boot_ok = repaired[BOOT_START:BOOT_END] == data[BOOT_START:BOOT_END]
    if not boot_ok or repaired[BYPASS_FLAG_OFFSET] != 0x00:
        raise HondaShindengenError("internal invariant violation: bootloader or bypass byte altered")

    changed_bytes = sum(1 for a, b in zip(data, repaired) if a != b)
    out_sha = hashlib.sha256(repaired).hexdigest()
    ecu_label = rep.profile.ecu_id if rep.profile else f"UNKNOWN-{rep.ecmid or 'SHINDENGEN'}"
    return BuildResult(
        source_sha256=src_sha,
        output_sha256=out_sha,
        output_bytes=repaired,
        ecu_id=ecu_label,
        part_number=rep.profile.part_number if rep.profile else "unknown",
        model=rep.profile.model if rep.profile else "Honda Shindengen (unregistered, checksum-only)",
        ecmid=rep.ecmid or "",
        cal_rev=rep.cal_rev or "",
        checksum_offset=slot,
        changed_bytes=changed_bytes,
        changed_cells=changed_cells,
        checksum_before=cs_before,
        checksum_after=cs_after,
        checksum_updated=(cs_after != cs_before),
        bootloader_preserved=boot_ok,
        byte_identical_to_source=(repaired == data),
    )


def _xdf_embedded_axis(
    axis_id: str,
    addr: int,
    count: int,
    unit: str,
    equation: str,
    dec: int,
) -> str:
    return "\n".join(
        (
            f'    <XDFAXIS id="{axis_id}" uniqueid="0x0">',
            f'      <EMBEDDEDDATA mmedtypeflags="0x02" mmedaddress="0x{addr:X}" '
            f'mmedelementsizebits="16" mmedcolcount="{count}" '
            'mmedmajorstridebits="0" mmedminorstridebits="0" />',
            f"      <indexcount>{count}</indexcount>",
            f"      <units>{_xml_escape(unit)}</units>",
            f"      <decimalpl>{dec}</decimalpl>",
            "      <outputtype>1</outputtype>",
            f'      <MATH equation="{equation}"><VAR id="X" /></MATH>',
            "    </XDFAXIS>",
        )
    )


def _xdf_label_axis(axis_id: str, labels: tuple[str, ...]) -> str:
    rows = [
        f'    <XDFAXIS id="{axis_id}" uniqueid="0x0">',
        f"      <indexcount>{len(labels)}</indexcount>",
        "      <outputtype>1</outputtype>",
    ]
    for i, lbl in enumerate(labels):
        rows.append(f'      <LABEL index="{i}" value="{_xml_escape(lbl)}" />')
    rows.append("    </XDFAXIS>")
    return "\n".join(rows)


def export_xdf(
    raw: bytes | bytearray | memoryview,
    *,
    title: str | None = None,
    all_maps: bool = False,
) -> str:
    """Emit a TunerPro 1.60 ``.xdf`` from firmware-referenced table addresses."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaShindengenError(f"XDF export refused: {rep.blocked_reason}")
    prof = rep.profile
    hdr_title = title or f"Honda Shindengen {prof.part_number} - {prof.model}"
    desc = (
        f"Generated offline from firmware-referenced addresses for {prof.part_number} "
        f"({prof.model}, {prof.mcu}, ECMID {prof.ecmid_hex}, rev {prof.cal_rev_hex}, "
        f"SHA-256 {rep.sha256[:16]}). Repair LE32 slot 0x{prof.checksum_offset:X} so "
        f"sum32le[0..0x{prof.flash_size:X}) == 0 via honda_shindengen after editing; "
        "keep [0x00000..0x10000) and byte 0x10004 (0x00) untouched. Fuel (u16le) and "
        "ignition (u8) are raw firmware counts. Offline only; hardware_tested=false."
    )
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<XDFFORMAT version="1.60">',
        "  <XDFHEADER>",
        "    <flags>0x1</flags>",
        "    <fileversion>1.0</fileversion>",
        f"    <deftitle>{_xml_escape(hdr_title)}</deftitle>",
        f"    <description>{_xml_escape(desc)}</description>",
        "    <author>GuzziOnBoard (clean-room firmware-referenced Shindengen export)</author>",
        '    <BASEOFFSET offset="0" subtract="0" />',
        '    <DEFAULTS datasizeinbits="16" sigdigits="2" outputtype="1" '
        'signed="0" lsbfirst="1" float="0" />',
        f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{prof.flash_size:X}" '
        'regioncolor="0x0" regionflags="0x0" name="Flash" '
        f'desc="Honda Shindengen {prof.mcu} ({prof.flash_size // 1024} KiB)" />',
        "  </XDFHEADER>",
    ]
    uid = 0x900
    for spec in prof.maps:
        if not all_maps and not spec.compact:
            continue
        uid += 1
        bits = spec.elem_bytes * 8
        stride = spec.cols * bits
        tflags = "0x02" if spec.elem_bytes == 2 else "0x00"
        x_xml = (
            _xdf_embedded_axis("x", spec.x_address, spec.cols, spec.x_unit, spec.x_eq, spec.x_dec)
            if spec.x_address is not None
            else _xdf_label_axis("x", spec.x_labels or tuple(str(i) for i in range(spec.cols)))
        )
        y_xml = (
            _xdf_embedded_axis("y", spec.y_address, spec.rows, spec.y_unit, "X", 0)
            if spec.y_address is not None
            else _xdf_label_axis("y", spec.y_labels or tuple(str(i) for i in range(spec.rows)))
        )
        ref_note = f"mov imm32 @0x{spec.code_ref:05X}" if spec.code_ref is not None else "ld.hu pair"
        lines.extend(
            (
                f'  <XDFTABLE uniqueid="0x{uid:X}" flags="0x0">',
                f"    <title>{_xml_escape(spec.name)}</title>",
                f"    <description>{_xml_escape(spec.note)} ({ref_note})</description>",
                x_xml,
                y_xml,
                '    <XDFAXIS id="z">',
                f'      <EMBEDDEDDATA mmedtypeflags="{tflags}" mmedaddress="0x{spec.z_address:X}" '
                f'mmedelementsizebits="{bits}" mmedrowcount="{spec.rows}" '
                f'mmedcolcount="{spec.cols}" mmedmajorstridebits="{stride}" mmedminorstridebits="0" />',
                f"      <units>{_xml_escape(spec.z_unit)}</units>",
                f"      <decimalpl>{spec.z_dec}</decimalpl>",
                "      <outputtype>1</outputtype>",
                f'      <MATH equation="{spec.z_eq}"><VAR id="X" /></MATH>',
                "    </XDFAXIS>",
                "  </XDFTABLE>",
            )
        )
    lines.append("</XDFFORMAT>")
    return "\n".join(lines) + "\n"


def format_report(info: dict[str, Any]) -> str:
    """Format an ``inspect_image`` payload as concise plain text."""
    v = info["verification"]
    lines = [
        f"File: {info.get('path', '<memory>')} ({v['size']} bytes, sha256={v['sha256'][:16]}...)",
        f"ECU: {v.get('part_number') or 'unregistered'} — {v.get('model') or 'Honda Shindengen'} ({v.get('mcu') or '?'})",
        f"ECMID: {v.get('ecmid') or '?'}  CalRev: {v.get('cal_rev') or '?'}  BootStamp: {v.get('boot_stamp') or '?'}",
        f"Status: ok={v['ok']} layout_ok={v['layout_ok']} checksum_ok={v['checksum_ok']} repairable={v['repairable']} editable={v['editable']}",
    ]
    cs = v.get("checksum")
    if cs:
        lines.append(
            f"  FULL {cs['range']} sum32le={cs['sum32le']} target={cs['target']} "
            f"slot={cs['offset']} stored={cs['stored']} expected={cs['computed']} ok={cs['ok']}"
        )
        lines.append(
            f"  Bypass @0x10004={cs['bypass_flag']} ok={cs['bypass_ok']}  "
            f"Bootloader {cs['bootloader_read_only']} (read-only)"
        )
    if v.get("blocked_reason"):
        lines.append(f"Blocked: {v['blocked_reason']}")
    if info.get("maps"):
        lines.append("Firmware-referenced tables:")
        for name, m in info["maps"].items():
            kind = f"u{m['elem_bytes'] * 8}"
            tag = "" if m["compact"] else " [all-maps]"
            lines.append(
                f"  {name:22s} {m['z_offset']} {m['rows']:2d}x{m['cols']:2d} {kind:3s} "
                f"raw={m['raw_range']} disp={m['display_range']} {m['z_unit']}{tag}"
            )
    lines.append("Offline only (flash_ready=false, hardware_tested=false).")
    return "\n".join(lines)
