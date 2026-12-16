"""Clean-room offline verifier, inspector, and bounded editor for Yamaha Denso RH850 images.

Targets the 1 MiB (``0x100000``) padded code-flash readouts of the Yamaha Aerox
155 VVA Connected (``BBP-H594A-01`` STD / ``BBP-H594A-11`` ABS, Denso RH850
running ``PBL_RH_TMC_010B_S Ver1.40r2``, 768 KiB active code flash
``0x00000..0xBFFFF`` plus 256 KiB erased ``0xFF`` tail ``0xC0000..0x100000``).

Checksums (``yamaha_denso_rh850``)
----------------------------------
Unlike ``yamaha_mt`` (whole-image BE16 word sum at ``end - 8`` with an 8-char
``Y``-terminated trailer ID), this ECU uses a **big-endian 32-bit word sum**
modulo ``2**32`` guided by the self-describing header at ``0xBF080``:

1. **Primary bootloader (``[0x00000, 0x10000)``, read-only):**
   ``sum32be(buf[0x00000:0x10000]) == 0x00000000`` (compensating BE32 word at
   ``0x0FFFC``, ``0x3B62D811`` in both observed dumps). This tool **never**
   modifies the bootloader region and refuses to repair ``0xBFBFC`` if the
   bootloader sum is non-zero (so a corrupted bootloader cannot be silently
   masked).
2. **Application and full active ROM (``[0x10000, 0xBFE00)`` and
   ``[0x00000, 0xBFE00)``):**
   ``sum32be(buf[0x00000:0xBFE00]) == 0x5AA55AA5`` (compensating BE32 word at
   ``0xBFBFC``, ``0x90A34F23`` in ``BBP-H594A-01`` and ``0x1C413EFC`` in
   ``BBP-H594A-11``). Because the PBL sums to zero, the app/calibration range
   ``[0x10000, 0xBFE00)`` independently sums to ``0x5AA55AA5`` as well.

Machine-code provenance (direct RH850 inspection of ``BBP-H594A-01``/``-11``):

* ``0x52BE0`` (called from ``0x5D276``) sums ``u32be`` words from ``0x00000000``
  through ``0x000BFDFF`` inclusive in an unrolled 16-byte loop using ``bsw``
  (``0x52BEE``, ``0x52BF6``, ``0x52BFE``, ``0x52C06`` — the only four ``bsw``
  instructions in the firmware). ``0x5D27A`` compares the result to
  ``0x5AA55AA5`` and writes the equality flag (``setf z``) to RAM
  ``0xFEDFBAF9``.
* ``0x45A8E`` / ``0x46532`` runs an incremental 4-byte-per-tick version over the
  same ``[0x00000000, 0x000BFDFF]`` range via ``0x15310`` (byte-wise ``u32be``
  load).
* PBL routine ``0x0531E`` (with helper ``0x0530A``) gates app execution on the
  three little-endian magic words ``0xBF9F8 == 0x5AA5A55A``,
  ``0xBF9FC == 0xA55A5AA5``, and ``0xBFE00 == 0x5AA5A55A``, plus the entry
  pointer ``u32le(0xBFDE0)`` falling word-aligned inside
  ``[0x10000, 0xC0000)`` with ``u32le([0xBFDE0]) != 0xFFFFFFFF``.

Master calibration table and firmware type flags
------------------------------------------------
The calibration pointer container starts at ``0xA7800`` (32-byte ASCII build
string) followed by a 12-byte header at ``0xA7820``:
``[u16le n3d=77][u16le n2d=159][u32le p_sc=0xA7000][u32le p_dup=0xA7BDC]``,
then ``p3d[77]`` at ``0xA782C`` and ``p2d[159]`` at ``0xA7960``. ``p_dup`` at
``0xA7BDC`` holds an exact mirror of ``p3d + p2d`` (236 ``u32le`` entries,
ending at ``0xA7F8C``); firmware routine ``0x3D4E6`` (called from ``0x3D55E``)
compares all 236 pointers against ``p_dup`` and writes the fault flag at RAM
``0xFEDF939F``.

Every table is a 4-byte-aligned inline block with **signed** ``i16le`` axis
breakpoints (axis search ``0x528E6`` sign-extends inputs via ``sxh`` and loads
breakpoints with ``sld.h``):

* 3D (``0x52A86``, wrapper ``0x52BCC``): ``[u16le nx][nx * i16le x][u16le ny][ny * i16le y][z...]``
* 2D (``0x529B8``, wrapper ``0x52A74``): ``[u16le nx][nx * i16le x][z...]``

A 236-byte element-type descriptor table in code/rodata at ``0x082778`` gives
the exact storage format of every 3D table (``0x082778 + idx``, read at
``0x52B1E``) and 2D table (``0x082778 + n3d + idx``, read at ``0x52A0C``):
``0x00`` = ``i16le``, ``0x10`` = ``u16le``, ``0x01`` = ``i8``, ``0x11`` = ``u8``
(0/236 width mismatches against next-pointer spacing across both dumps). Bit 0
selects 8-bit vs 16-bit; on 8-bit tables bit 4 (``shr 5`` + ``bl`` at
``0x52A48``/``0x52B7A``) selects ``ld.bu`` over ``ld.b``. On 16-bit tables both
``0x00`` and ``0x10`` are loaded via ``ld.h``/``sld.h`` + ``sxh`` into signed
linear interpolation ``0x5298A``, so edits to ``u16le`` maps are capped at
``32767``.

Routine ``0x528AA`` (called from ``0x164A0``) copies the scalar calibration
block ``[0xA7000, 0xA7718)`` (``0x718`` bytes) and ``[0xA7718, 0xA77D8)``
(``0x0C0`` bytes) into RAM ``0xFEDE8000..0xFEDE87D8``. Routine ``0x311F4``
implements the progressive fuel-cut rev limiter from ``rev_limit_mode0``
(``0xA70C4``, 9000 RPM) and ``rev_limit_mode1`` (``0xA70C6``, 9900 RPM, selected
when RAM mode flag ``0xFEDF95E4 == 1``), ramping down over ``0xA70C8`` (500)
ticks via unsigned ``zxh(mode1 - mode0)`` at ``0x31264`` and stepping every
``0xA70CA`` (25) RPM through the 9-stage rotating 8-bit cut-pattern table
``2D[45]`` (``0xA8640``: ``0xFF..0x00``, full cut at ``+200`` RPM) at ``0x311A6``
(writing fuel-cut flag ``0xFEDF8F1C``, read at ``0x19078``/``0x1911A``/``0x34F3A``).

Ten named 3D maps (8 core fuel/ignition + 2 pressure) and the two fuel-cut rev
limiter scalars (``rev_limit_mode0``, ``rev_limit_mode1``) are exposed for
bounded editing after runtime validation of the master table, ``p_dup`` mirror,
``0x082778`` flag table, monotonic signed ``i16le`` axes, and non-overlapping
spans. O2/lambda/AFR-index tables, over-rev enrichment thresholds
(``0xA70D6``/``0xA70D8``), and mislabeled entries in the older recovered XDF
(``Limiter 3``/``4``, ``SVL Limiter 1``/``2``, ``VVA Control``) are excluded
from editing (all 236 master-table entries are reported read-only).

Offline only (``flash_ready=False``, ``hardware_tested=False``). Never opens any
CAN, UDS, K-Line, or serial transport. No firmware binaries are bundled.
"""
from __future__ import annotations

import hashlib
import math
import struct
from dataclasses import dataclass
from typing import Any

FLASH_SIZE = 0x100000  # 1 MiB padded dump (768 KiB active + 256 KiB 0xFF tail)
ACTIVE_FLASH_SIZE = 0xC0000  # 768 KiB active code flash (0x00000..0xBFFFF)
PBL_START = 0x00000
PBL_END = 0x10000
PBL_CHECKSUM_OFFSET = 0x0FFFC
PBL_TARGET = 0x00000000

PBL_BANNER_OFFSET = 0x00030
PBL_BANNER_PREFIX = b"PBL_RH_TMC_"
PBL_VENDOR_OFFSET = 0x0FF80
PBL_VENDOR_MAGIC = b"DEN\x00"

SW_ID_OFFSET = 0xBF080
SW_ID_LEN = 8
HEADER_WORDS_OFFSET = 0xBF088
HEADER_WORDS_COUNT = 6
EXPECTED_HEADER_WORDS = (
    0x00010000,  # app_start
    0x000BEFFC,
    0x000BEFFF,
    0x000BFEFF,
    0x000BFBFC,  # app checksum compensation word (BE32)
    0x000BFDFF,  # checksummed end address (inclusive)
)
HEADER_TAG_OFFSET = 0xBF0A0
HEADER_TAG_EXPECTED = b"00"

BOOT_STAMP_0_OFFSET = 0xBF9F8
BOOT_STAMP_0_VALUE = 0x5AA5A55A
BOOT_STAMP_1_OFFSET = 0xBF9FC
BOOT_STAMP_1_VALUE = 0xA55A5AA5
BOOT_STAMP_2_OFFSET = 0xBFE00
BOOT_STAMP_2_VALUE = 0x5AA5A55A
TAIL_FLAG_OFFSET = 0xBFF00
TAIL_FLAG_VALUE = 0x00000001

HW_ID_OFFSET = 0xBFB10
HW_ID_LEN = 4
VARIANT_BYTES_OFFSET = 0xBFB0C
BUILD_STR_OFFSET = 0xA7800
BUILD_STR_LEN = 32
ENTRY_PTR_OFFSET = 0xBFDE0

APP_START = 0x10000
APP_SUM_END_INCL = 0xBFDFF
APP_SUM_END = APP_SUM_END_INCL + 1  # 0xBFE00
APP_CHECKSUM_OFFSET = 0xBFBFC
APP_TARGET = 0x5AA55AA5

CHECKSUM_SPANS: tuple[tuple[int, int], ...] = ((APP_CHECKSUM_OFFSET, 4),)
CAL_SCAN_START = 0xA7000
CAL_SCAN_END = 0xBB030

# Master calibration container (0xA7800) & element-type flag table (0x082778).
MASTER_HDR_OFFSET = 0xA7820
MASTER_N3D_EXPECTED = 77
MASTER_N2D_EXPECTED = 159
MASTER_TOTAL_EXPECTED = MASTER_N3D_EXPECTED + MASTER_N2D_EXPECTED  # 236
MASTER_SCALAR_OFFSET = 0xA7000
MASTER_SCALAR_PART1_LEN = 0x718
MASTER_SCALAR_PART2_OFFSET = 0xA7718
MASTER_SCALAR_PART2_LEN = 0x0C0
MASTER_SCALAR_END = 0xA77D8
MASTER_SCALAR_RAM_BASE = 0xFEDE8000
MASTER_P3D_OFFSET = 0xA782C
MASTER_P2D_OFFSET = MASTER_P3D_OFFSET + MASTER_N3D_EXPECTED * 4  # 0xA7960
MASTER_PDUP_OFFSET = MASTER_P2D_OFFSET + MASTER_N2D_EXPECTED * 4  # 0xA7BDC
MASTER_PDUP_END = MASTER_PDUP_OFFSET + MASTER_TOTAL_EXPECTED * 4  # 0xA7F8C
MASTER_DATA_END = 0xB6000
FLAG_TABLE_OFFSET = 0x082778

# Decoded directly from 0x529B8 (2D, at 0x52A0C/0x52A1A/0x52A48) and
# 0x52A86 (3D, at 0x52B1E/0x52B40/0x52B7A).
TABLE_FLAG_TYPES: dict[int, tuple[int, bool, str]] = {
    0x00: (2, True, "i16le"),
    0x10: (2, False, "u16le"),
    0x01: (1, True, "i8"),
    0x11: (1, False, "u8"),
}

SCALE_PCT_MAX = 15.0
CELL_SMALL_ABS_MARGIN = 5
IGN_DELTA_MAX = 50  # +-5.0 deg in 0.1 deg raw units
LOOKUP_U16_MAX = 0x7FFF  # 0x52A2A / 0x52B5C load 16-bit cells with ld.h + sxh
REV_LIMIT_DELTA_MAX = 1000
REV_LIMIT_MIN_RPM = 6000
REV_LIMIT_MAX_RPM = 12000

UPSTREAM_SOURCE = (
    "https://github.com/kaivyy/ApexECUVault/tree/"
    "9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b"
)
UPSTREAM_LICENSE = "MIT (mirror; original dump provenance: AutotronicCommunity/YAMAHA-AEROX-XDF--BIN@e2a30fc3, no license declared)"

NOT_CLAIMED: dict[str, str] = {
    "hardware_tested": "false - verified offline against 2 real external 1 MiB reads and RH850 disassembly; never flashed to a live ECU",
    "flash_transport": "none - offline inspection, checksum verification/repair, bounded editing, and XDF export only",
    "trimmed_768k_dumps": "refused - only observed 1 MiB (0x100000) padded reads with all-0xFF [0xC0000..0x100000) tail are accepted",
    "other_yamaha_models": "refused - only BBP-H594A-01 (3X30Y051) and BBP-H594A-11 (3X30Y061) are registered",
    "bootloader_repair": "refused - [0x00000..0x10000) is read-only; non-zero PBL sum blocks repair of 0xBFBFC",
    "unmodified_code_region": "code flash [0x10000..0x7DD77] was identical between -01 and -11; only calibration and header bytes differed (23 bytes total)",
    "o2_lambda_scalars": "excluded - O2/lambda/AFR-index tables, over-rev enrichment gates (0xA70D6/0xA70D8), and mislabeled recovered-XDF entries (Limiter 3/4, SVL 1/2, VVA Control) are not editable here",
}

_BLANK_TAIL = b"\xFF" * (FLASH_SIZE - ACTIVE_FLASH_SIZE)


class YamahaDensoRh850Error(ValueError):
    """Raised when a Yamaha Denso RH850 image or edit request fails validation."""


@dataclass(frozen=True)
class CalibrationProfile:
    ecu_id: str
    hw_id: str
    part_number: str
    model: str
    years: str
    build_prefix: str
    reference_sha256: str
    reference_md5: str
    reference_checksum: int


@dataclass(frozen=True)
class MapSpec:
    name: str
    category: str  # "fuel" | "fuel_corr" | "ign" | "pressure"
    table_index: int  # index in master 3D pointer table p3d[0..76] at 0xA782C
    header_offset: int
    rows: int
    cols: int
    elem_bytes: int  # 1 or 2
    signed: bool
    x_unit: str
    x_scale: float
    x_eq: str
    x_dec: int
    y_unit: str
    z_unit: str
    z_scale: float
    z_eq: str
    z_dec: int
    compact: bool
    note: str

    @property
    def x_address(self) -> int:
        return self.header_offset + 2

    @property
    def y_header_address(self) -> int:
        return self.x_address + self.cols * 2

    @property
    def y_address(self) -> int:
        return self.y_header_address + 2

    @property
    def z_address(self) -> int:
        return self.y_address + self.rows * 2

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
class ScalarSpec:
    name: str
    offset: int
    elem_bytes: int  # 1 or 2
    signed: bool
    unit: str
    editable: bool
    min_raw: int | None
    max_raw: int | None
    max_delta: int | None
    note: str

    @property
    def ram_address(self) -> int:
        return MASTER_SCALAR_RAM_BASE + (self.offset - MASTER_SCALAR_OFFSET)


PROFILES: dict[str, CalibrationProfile] = {
    "3X30Y051": CalibrationProfile(
        ecu_id="3X30Y051",
        hw_id="BBP1",
        part_number="BBP-H594A-01",
        model="Yamaha Aerox 155 VVA Connected STD",
        years="2020-2024",
        build_prefix="X30STD-",
        reference_sha256="cac271d6b1c33c1f21ae28f4c420b814a0c3b0d99e1781fbe2e25dfbc949a57c",
        reference_md5="6c914cceec621a8c3ac232b9a0efa1b8",
        reference_checksum=0x90A34F23,
    ),
    "3X30Y061": CalibrationProfile(
        ecu_id="3X30Y061",
        hw_id="BBP2",
        part_number="BBP-H594A-11",
        model="Yamaha Aerox 155 VVA Connected ABS",
        years="2021-2024",
        build_prefix="X30ABS-",
        reference_sha256="ea391447ed21cef8c3de511477b4cf868647056360047bf9e320eb4d7258604d",
        reference_md5="f12768cffd6016308bca2e3dfa350a3f",
        reference_checksum=0x1C413EFC,
    ),
}


# 10 named 3D maps verified identical in both BBP-H594A-01 and -11, with exact
# p3d indices (0xA782C) and element types from the 0x082778 flag table.
MAP_SPECS: dict[str, MapSpec] = {
    spec.name: spec
    for spec in (
        MapSpec(
            name="fuel_correction_1",
            category="fuel_corr",
            table_index=0,
            header_offset=0xA92B0,
            rows=31,
            cols=26,
            elem_bytes=2,
            signed=True,
            x_unit="TPS %",
            x_scale=0.1,
            x_eq="X/10",
            x_dec=1,
            y_unit="RPM",
            z_unit="raw (10000~1.00)",
            z_scale=0.01,
            z_eq="X/100",
            z_dec=2,
            compact=True,
            note="Candidate fuel correction map 1 (3D[0], flag 0x00 i16le; 10000 = 100.00%).",
        ),
        MapSpec(
            name="fuel_correction_2",
            category="fuel_corr",
            table_index=2,
            header_offset=0xA9A98,
            rows=31,
            cols=26,
            elem_bytes=2,
            signed=True,
            x_unit="TPS %",
            x_scale=0.1,
            x_eq="X/10",
            x_dec=1,
            y_unit="RPM",
            z_unit="raw (10000~1.00)",
            z_scale=0.01,
            z_eq="X/100",
            z_dec=2,
            compact=True,
            note="Candidate fuel correction map 2 (3D[2], flag 0x00 i16le; 10000 = 100.00%).",
        ),
        MapSpec(
            name="pressure_1",
            category="pressure",
            table_index=7,
            header_offset=0xAA5A4,
            rows=15,
            cols=15,
            elem_bytes=1,
            signed=True,
            x_unit="TPS %",
            x_scale=0.1,
            x_eq="X/10",
            x_dec=1,
            y_unit="RPM",
            z_unit="raw",
            z_scale=1.0,
            z_eq="X",
            z_dec=0,
            compact=False,
            note="Candidate pressure/load map 1 (3D[7], flag 0x01 i8 loaded via ld.b at 0x52B7E; stock 3..12).",
        ),
        MapSpec(
            name="pressure_2",
            category="pressure",
            table_index=8,
            header_offset=0xAA6C8,
            rows=15,
            cols=15,
            elem_bytes=1,
            signed=True,
            x_unit="TPS %",
            x_scale=0.1,
            x_eq="X/10",
            x_dec=1,
            y_unit="RPM",
            z_unit="raw",
            z_scale=1.0,
            z_eq="X",
            z_dec=0,
            compact=False,
            note="Candidate pressure/load map 2 (3D[8], flag 0x01 i8 loaded via ld.b at 0x52B7E; stock 3..18).",
        ),
        MapSpec(
            name="fuel_iap_1",
            category="fuel",
            table_index=9,
            header_offset=0xAA7EC,
            rows=31,
            cols=30,
            elem_bytes=2,
            signed=False,
            x_unit="MAP kPa",
            x_scale=0.01,
            x_eq="X/100",
            x_dec=1,
            y_unit="RPM",
            z_unit="raw",
            z_scale=1.0,
            z_eq="X",
            z_dec=0,
            compact=True,
            note="Candidate IAP/MAP main fuel map 1 (3D[9], flag 0x10 u16le; X axis 1600..12000; corrects swapped unit in older recovered XDF).",
        ),
        MapSpec(
            name="fuel_tps_1",
            category="fuel",
            table_index=10,
            header_offset=0xAAFB0,
            rows=31,
            cols=30,
            elem_bytes=2,
            signed=False,
            x_unit="TPS %",
            x_scale=0.1,
            x_eq="X/10",
            x_dec=1,
            y_unit="RPM",
            z_unit="raw",
            z_scale=1.0,
            z_eq="X",
            z_dec=0,
            compact=True,
            note="Candidate TPS main fuel map 1 (3D[10], flag 0x10 u16le; X axis 0..850; corrects swapped unit in older recovered XDF).",
        ),
        MapSpec(
            name="fuel_tps_2",
            category="fuel",
            table_index=11,
            header_offset=0xAB774,
            rows=31,
            cols=30,
            elem_bytes=2,
            signed=False,
            x_unit="TPS %",
            x_scale=0.1,
            x_eq="X/10",
            x_dec=1,
            y_unit="RPM",
            z_unit="raw",
            z_scale=1.0,
            z_eq="X",
            z_dec=0,
            compact=True,
            note="Candidate TPS main fuel map 2 (3D[11], flag 0x10 u16le; X axis 0..850).",
        ),
        MapSpec(
            name="fuel_iap_2",
            category="fuel",
            table_index=12,
            header_offset=0xABF38,
            rows=31,
            cols=30,
            elem_bytes=2,
            signed=False,
            x_unit="MAP kPa",
            x_scale=0.01,
            x_eq="X/100",
            x_dec=1,
            y_unit="RPM",
            z_unit="raw",
            z_scale=1.0,
            z_eq="X",
            z_dec=0,
            compact=True,
            note="Candidate IAP/MAP main fuel map 2 (3D[12], flag 0x10 u16le; X axis 1600..12000).",
        ),
        MapSpec(
            name="ignition_timing_1",
            category="ign",
            table_index=30,
            header_offset=0xAEA00,
            rows=31,
            cols=26,
            elem_bytes=2,
            signed=True,
            x_unit="TPS %",
            x_scale=0.1,
            x_eq="X/10",
            x_dec=1,
            y_unit="RPM",
            z_unit="deg BTDC",
            z_scale=0.1,
            z_eq="X/10",
            z_dec=1,
            compact=True,
            note="Candidate ignition timing map 1 (3D[30], flag 0x00 i16le, 0.1 deg BTDC; stock 0.0..62.0 deg).",
        ),
        MapSpec(
            name="ignition_timing_2",
            category="ign",
            table_index=31,
            header_offset=0xAF0C4,
            rows=31,
            cols=26,
            elem_bytes=2,
            signed=True,
            x_unit="TPS %",
            x_scale=0.1,
            x_eq="X/10",
            x_dec=1,
            y_unit="RPM",
            z_unit="deg BTDC",
            z_scale=0.1,
            z_eq="X/10",
            z_dec=1,
            compact=True,
            note="Candidate ignition timing map 2 (3D[31], flag 0x00 i16le, 0.1 deg BTDC; stock -3.0..60.0 deg — fixes unsigned bug in older recovered XDF).",
        ),
    )
}

_MAP_NAME_BY_3D_INDEX: dict[int, str] = {spec.table_index: spec.name for spec in MAP_SPECS.values()}

NAMED_2D_READONLY: dict[int, tuple[str, str]] = {
    45: (
        "rev_limit_cut_pattern",
        "9-stage rotating 8-bit fuel-cut mask table (0xA8640; read by 0x311A6/0x311F4; "
        "0xFF=8/8 fire down to 0x00=0/8 fire at stage 8 = +200 RPM above threshold).",
    ),
}

# Firmware-verified scalars in the 0xA7000..0xA77D8 block (copied to RAM
# 0xFEDE8000..0xFEDE87D8 by 0x528AA). Only the two fuel-cut rev-limiter
# thresholds are editable; companion parameters are reported read-only.
SCALAR_SPECS: dict[str, ScalarSpec] = {
    spec.name: spec
    for spec in (
        ScalarSpec(
            name="rev_limit_mode0",
            offset=0xA70C4,
            elem_bytes=2,
            signed=False,
            unit="RPM",
            editable=True,
            min_raw=REV_LIMIT_MIN_RPM,
            max_raw=REV_LIMIT_MAX_RPM,
            max_delta=REV_LIMIT_DELTA_MAX,
            note=(
                "Fuel-cut rev limiter base threshold (mode 0, RAM 0xFEDF95E4 != 1; "
                "stock 9000 RPM, full 8/8 cut at +200 RPM via 2D[45]; must stay <= rev_limit_mode1 "
                "because 0x31264 computes unsigned zxh(mode1 - mode0))."
            ),
        ),
        ScalarSpec(
            name="rev_limit_mode1",
            offset=0xA70C6,
            elem_bytes=2,
            signed=False,
            unit="RPM",
            editable=True,
            min_raw=REV_LIMIT_MIN_RPM,
            max_raw=REV_LIMIT_MAX_RPM,
            max_delta=REV_LIMIT_DELTA_MAX,
            note=(
                "Fuel-cut rev limiter threshold (mode 1, RAM 0xFEDF95E4 == 1; "
                "stock 9900 RPM, full 8/8 cut at +200 RPM via 2D[45]; read at 0x31220)."
            ),
        ),
        ScalarSpec(
            name="rev_limit_ramp_ticks",
            offset=0xA70C8,
            elem_bytes=2,
            signed=False,
            unit="ticks",
            editable=False,
            min_raw=None,
            max_raw=None,
            max_delta=None,
            note="Read-only mode-1 to mode-0 rev-limit ramp timer reload (stock 500; 0x31260/0x31306).",
        ),
        ScalarSpec(
            name="rev_limit_step_rpm",
            offset=0xA70CA,
            elem_bytes=2,
            signed=False,
            unit="RPM/stage",
            editable=False,
            min_raw=None,
            max_raw=None,
            max_delta=None,
            note="Read-only progressive cut-stage RPM divisor into 2D[45] (stock 25 RPM/stage; 0x312A2).",
        ),
        ScalarSpec(
            name="overrev_latch_rpm",
            offset=0xA70CC,
            elem_bytes=2,
            signed=False,
            unit="RPM",
            editable=False,
            min_raw=None,
            max_raw=None,
            max_delta=None,
            note="Read-only upper over-rev latch threshold returned by 0x31320 (stock 12000 RPM; checked at 0x2F350/0x2F386).",
        ),
        ScalarSpec(
            name="overrev_counter_reset_rpm",
            offset=0xA7512,
            elem_bytes=2,
            signed=False,
            unit="RPM",
            editable=False,
            min_raw=None,
            max_raw=None,
            max_delta=None,
            note="Read-only hysteresis reset for over-rev counter flag 0xFEDF939A (stock 9400 RPM; 0x3D34A).",
        ),
        ScalarSpec(
            name="abs_present_flag",
            offset=0xA77B4,
            elem_bytes=1,
            signed=False,
            unit="flag",
            editable=False,
            min_raw=None,
            max_raw=None,
            max_delta=None,
            note="Read-only ABS variant flag (0=STD BBP-H594A-01, 1=ABS BBP-H594A-11; 0x3A468..0x3B5F6).",
        ),
    )
}


def sum32be(data: bytes | bytearray | memoryview, start: int, end: int) -> int:
    """Return the modulo-2**32 sum of big-endian 32-bit words in ``[start, end)``."""
    length = end - start
    if length < 0 or length % 4 != 0:
        raise ValueError(f"sum32be range [0x{start:X}, 0x{end:X}) is not 4-byte aligned")
    count = length // 4
    if count == 0:
        return 0
    return sum(struct.unpack_from(f">{count}I", data, start)) & 0xFFFFFFFF


def _read_cstr(data: bytes | bytearray | memoryview, offset: int, max_len: int) -> str:
    raw = bytes(data[offset : offset + max_len])
    cut = raw.split(b"\x00", 1)[0].rstrip(b"\xFF")
    try:
        text = cut.decode("ascii")
    except UnicodeDecodeError:
        return ""
    return text if all(0x20 <= ord(ch) <= 0x7E for ch in text) else ""


def _read_elem(data: bytes | bytearray | memoryview, offset: int, elem_bytes: int, signed: bool) -> int:
    if elem_bytes == 1:
        val = data[offset]
        return val - 256 if signed and val >= 128 else val
    fmt = "<h" if signed else "<H"
    return struct.unpack_from(fmt, data, offset)[0]


def _write_elem(buf: bytearray, offset: int, elem_bytes: int, signed: bool, value: int) -> None:
    if elem_bytes == 1:
        buf[offset] = value & 0xFF
        return
    fmt = "<h" if signed else "<H"
    struct.pack_into(fmt, buf, offset, value)


def _elem_bounds(elem_bytes: int, signed: bool) -> tuple[int, int]:
    if elem_bytes == 1:
        return (-128, 127) if signed else (0, 255)
    return (-32768, 32767) if signed else (0, 65535)


def _table_elem_bounds(elem_bytes: int, signed: bool) -> tuple[int, int]:
    """Bounds enforced for 2D/3D lookup tables (0x52A2A/0x52B5C load 16-bit via ld.h)."""
    if elem_bytes == 2 and not signed:
        return (0, LOOKUP_U16_MAX)
    return _elem_bounds(elem_bytes, signed)


def _is_monotonic_axis(vals: tuple[int, ...]) -> bool:
    if len(vals) < 3 or vals[0] == vals[-1] or vals[-1] >= 0xF000:
        return False
    if any(vals[i] > vals[i + 1] for i in range(len(vals) - 1)):
        return False
    inc = sum(1 for i in range(len(vals) - 1) if vals[i] < vals[i + 1])
    return inc >= max(2, len(vals) // 2)


def _is_signed_monotonic_axis(vals: tuple[int, ...], *, min_len: int = 1) -> bool:
    """Check non-decreasing signed i16le breakpoints (matching 0x528E6 sld.h/sxh)."""
    if len(vals) < min_len:
        return False
    return all(vals[i] <= vals[i + 1] for i in range(len(vals) - 1))


def _round_half_away(value: float) -> int:
    return int(math.floor(value + 0.5)) if value >= 0 else int(math.ceil(value - 0.5))


def _require_int(val: Any, label: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"{label} must be an integer (got {type(val).__name__})")
    return val


def _require_num(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{label} must be a number (got {type(val).__name__})")
    fv = float(val)
    if not math.isfinite(fv):
        raise ValueError(f"{label} must be finite")
    return fv


def _xml_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def extract_sw_id(data: bytes | bytearray | memoryview) -> str | None:
    if len(data) < SW_ID_OFFSET + SW_ID_LEN:
        return None
    raw = bytes(data[SW_ID_OFFSET : SW_ID_OFFSET + SW_ID_LEN])
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        return None
    return text if text.isalnum() else None


def checksum_record(raw: bytes | bytearray | memoryview) -> dict[str, Any] | None:
    """Inspect a candidate 1 MiB Yamaha Denso RH850 dump for ``ecu_image_checksums``.

    Returns ``None`` when the image does not positively match a registered
    ``PBL_RH_TMC_`` Aerox 155 calibration (wrong size, non-blank upper 256 KiB
    tail, missing ``PBL_RH_TMC_``/``DEN\\x00`` markers, or unknown SW ID).
    """
    mv = memoryview(raw)
    if len(mv) != FLASH_SIZE:
        return None
    if mv[ACTIVE_FLASH_SIZE:FLASH_SIZE].tobytes() != _BLANK_TAIL:
        return None
    if mv[PBL_BANNER_OFFSET : PBL_BANNER_OFFSET + len(PBL_BANNER_PREFIX)].tobytes() != PBL_BANNER_PREFIX:
        return None
    if mv[PBL_VENDOR_OFFSET : PBL_VENDOR_OFFSET + len(PBL_VENDOR_MAGIC)].tobytes() != PBL_VENDOR_MAGIC:
        return None
    sw_id = extract_sw_id(mv)
    if sw_id is None or sw_id not in PROFILES:
        return None

    prof = PROFILES[sw_id]
    hw_id = _read_cstr(mv, HW_ID_OFFSET, HW_ID_LEN + 2)
    hw_id_ok = hw_id == prof.hw_id

    header_words = struct.unpack_from(f"<{HEADER_WORDS_COUNT}I", mv, HEADER_WORDS_OFFSET)
    header_tag = mv[HEADER_TAG_OFFSET : HEADER_TAG_OFFSET + 2].tobytes()
    header_ok = header_words == EXPECTED_HEADER_WORDS and header_tag == HEADER_TAG_EXPECTED

    stamp0 = struct.unpack_from("<I", mv, BOOT_STAMP_0_OFFSET)[0]
    stamp1 = struct.unpack_from("<I", mv, BOOT_STAMP_1_OFFSET)[0]
    stamp2 = struct.unpack_from("<I", mv, BOOT_STAMP_2_OFFSET)[0]
    tail_flag = struct.unpack_from("<I", mv, TAIL_FLAG_OFFSET)[0]
    boot_stamps_ok = (
        stamp0 == BOOT_STAMP_0_VALUE
        and stamp1 == BOOT_STAMP_1_VALUE
        and stamp2 == BOOT_STAMP_2_VALUE
        and tail_flag == TAIL_FLAG_VALUE
    )

    entry_ptr = struct.unpack_from("<I", mv, ENTRY_PTR_OFFSET)[0]
    entry_word = (
        struct.unpack_from("<I", mv, entry_ptr)[0]
        if APP_START <= entry_ptr <= ACTIVE_FLASH_SIZE - 4 and entry_ptr % 4 == 0
        else 0xFFFFFFFF
    )
    entry_ok = (
        APP_START <= entry_ptr < ACTIVE_FLASH_SIZE
        and entry_ptr % 4 == 0
        and entry_word != 0xFFFFFFFF
    )

    pbl_stored = struct.unpack_from(">I", mv, PBL_CHECKSUM_OFFSET)[0]
    pbl_sum = sum32be(mv, PBL_START, PBL_END)
    pbl_expected = (PBL_TARGET - ((pbl_sum - pbl_stored) & 0xFFFFFFFF)) & 0xFFFFFFFF
    pbl_ok = pbl_sum == PBL_TARGET

    app_stored = struct.unpack_from(">I", mv, APP_CHECKSUM_OFFSET)[0]
    app_sum = sum32be(mv, APP_START, APP_SUM_END)
    app_expected = (APP_TARGET - ((app_sum - app_stored) & 0xFFFFFFFF)) & 0xFFFFFFFF
    full_sum = (pbl_sum + app_sum) & 0xFFFFFFFF
    app_ok = app_sum == APP_TARGET
    full_ok = full_sum == APP_TARGET

    repairable = bool(pbl_ok and header_ok and boot_stamps_ok and entry_ok and hw_id_ok)
    ok = bool(repairable and app_ok and full_ok)

    reasons: list[str] = []
    if not hw_id_ok:
        reasons.append(f"HW ID at 0x{HW_ID_OFFSET:05X} is {hw_id!r}, expected {prof.hw_id!r}")
    if not header_ok:
        reasons.append(f"header at 0x{HEADER_WORDS_OFFSET:05X} does not match expected layout")
    if not boot_stamps_ok:
        reasons.append("PBL boot-validity stamps (0xBF9F8/0xBF9FC/0xBFE00/0xBFF00) mismatch")
    if not entry_ok:
        reasons.append(f"entry pointer 0x{entry_ptr:08X} at 0x{ENTRY_PTR_OFFSET:05X} is invalid or erased")
    if not pbl_ok:
        reasons.append(
            f"read-only PBL [0x{PBL_START:05X}, 0x{PBL_END:05X}) sum32be is 0x{pbl_sum:08X}, "
            "expected 0x00000000"
        )
    if not app_ok:
        reasons.append(
            f"app [0x{APP_START:05X}, 0x{APP_SUM_END:05X}) sum32be is 0x{app_sum:08X}, "
            f"expected 0x{APP_TARGET:08X} (0x{APP_CHECKSUM_OFFSET:05X}: "
            f"0x{app_stored:08X} -> 0x{app_expected:08X})"
        )

    return {
        "algorithm": "yamaha_denso_rh850",
        "ecu_id": sw_id,
        "hw_id": hw_id,
        "part_number": prof.part_number,
        "model": prof.model,
        "pbl_banner": _read_cstr(mv, PBL_BANNER_OFFSET, 32),
        "checksum_offset": APP_CHECKSUM_OFFSET,
        "checksum_spans": [[s, ln] for s, ln in CHECKSUM_SPANS],
        "stored": app_stored,
        "computed": app_expected,
        "target": APP_TARGET,
        "app_sum32be": app_sum,
        "app_ok": app_ok,
        "full_sum32be": full_sum,
        "full_ok": full_ok,
        "pbl_checksum_offset": PBL_CHECKSUM_OFFSET,
        "pbl_stored": pbl_stored,
        "pbl_computed": pbl_expected,
        "pbl_sum32be": pbl_sum,
        "pbl_ok": pbl_ok,
        "header_words": list(header_words),
        "header_ok": header_ok,
        "boot_stamps": {
            "0xBF9F8": stamp0,
            "0xBF9FC": stamp1,
            "0xBFE00": stamp2,
            "0xBFF00": tail_flag,
        },
        "boot_stamps_ok": boot_stamps_ok,
        "entry_point": entry_ptr,
        "entry_ok": entry_ok,
        "hw_id_ok": hw_id_ok,
        "tail_blank_ff": True,
        "repairable": repairable,
        "reasons": reasons,
        "ok": ok,
    }


def repair_checksum(raw: bytes | bytearray | memoryview) -> bytes:
    """Recompute the 4-byte BE32 word at ``0xBFBFC`` so ``sum32be == 0x5AA55AA5``.

    Refuses unrecognised images and images whose read-only PBL
    (``[0x00000, 0x10000)``), HW ID, self-describing header, boot stamps, or
    entry pointer are invalid. Never modifies any byte outside ``0xBFBFC..0xBFBFF``.
    """
    data = bytes(raw)
    rec = checksum_record(data)
    if rec is None:
        raise YamahaDensoRh850Error(
            "image is not a recognised 1 MiB Yamaha Denso RH850 (BBP-H594A) readout"
        )
    if not rec["repairable"]:
        detail = "; ".join(rec["reasons"]) or "structural/PBL gate failed"
        raise YamahaDensoRh850Error(
            f"refusing to repair {rec['ecu_id']} without touching read-only PBL/header: {detail}"
        )
    if rec["ok"]:
        return data
    out = bytearray(data)
    struct.pack_into(">I", out, APP_CHECKSUM_OFFSET, rec["computed"])
    after = checksum_record(out)
    if after is None or not after["ok"]:
        raise YamahaDensoRh850Error("post-repair verification failed unexpectedly")
    return bytes(out)


def scan_inline_3d_maps(
    data: bytes | bytearray | memoryview,
    *,
    start: int = CAL_SCAN_START,
    end: int = CAL_SCAN_END,
) -> list[dict[str, Any]]:
    """Legacy heuristic scan for unsigned ``[nx, x[], ny, y[], z...]`` headers.

    Superseded by :func:`parse_master_table`, which reads the authoritative
    ``0xA7800`` pointer table (77 3D + 159 2D), ``0xA7BDC`` mirror, and
    ``0x082778`` flag table. On ``BBP-H594A-01``/``-11`` this heuristic finds
    70 hits (67 real 3D tables + 3 false positives inside 2D tables at
    ``0xB50CA``, ``0xB53D8``, and ``0xB542C``) and misses 10 real 3D tables (9
    with negative ``i16le`` axis values and ``3D[32]`` with ``ny=3``).
    """
    if len(data) < end or start < 0 or end <= start:
        return []
    hits: list[dict[str, Any]] = []
    off = (start + 1) & ~1
    while off + 16 < end:
        nx = struct.unpack_from("<H", data, off)[0]
        if 4 <= nx <= 64 and off + 2 + nx * 2 + 2 < end:
            xs = struct.unpack_from(f"<{nx}H", data, off + 2)
            if _is_monotonic_axis(xs):
                y_hdr = off + 2 + nx * 2
                ny = struct.unpack_from("<H", data, y_hdr)[0]
                if 4 <= ny <= 64 and y_hdr + 2 + ny * 2 < end:
                    ys = struct.unpack_from(f"<{ny}H", data, y_hdr + 2)
                    if _is_monotonic_axis(ys):
                        z_off = y_hdr + 2 + ny * 2
                        hits.append({
                            "header_offset": f"0x{off:05X}",
                            "z_offset": f"0x{z_off:05X}",
                            "rows": ny,
                            "cols": nx,
                            "aligned_4": (off % 4 == 0),
                            "x_raw_range": [xs[0], xs[-1]],
                            "y_raw_range": [ys[0], ys[-1]],
                        })
                        off = z_off + 2
                        continue
        off += 2
    return hits


def _z_min_max(
    data: bytes | bytearray | memoryview,
    offset: int,
    count: int,
    elem_bytes: int,
    signed: bool,
) -> list[int]:
    if count == 0:
        return [0, 0]
    fmt = "<" + str(count) + ({(1, False): "B", (1, True): "b", (2, False): "H", (2, True): "h"}[(elem_bytes, signed)])
    vals = struct.unpack_from(fmt, data, offset)
    return [min(vals), max(vals)]


def parse_master_table(data: bytes | bytearray | memoryview) -> dict[str, Any]:
    """Parse and validate the ``0xA7800`` master calibration table and ``0x082778`` flags.

    Validates the 12-byte header at ``0xA7820``, the ``p_dup`` pointer mirror at
    ``0xA7BDC`` (matching firmware routine ``0x3D4E6`` -> RAM ``0xFEDF939F``),
    the 236-byte element-type flag table at ``0x082778``, 4-byte alignment and
    uniqueness of all 236 pointers, non-decreasing signed ``i16le`` axes
    (matching ``0x528E6``), and non-overlapping spans inside
    ``[0xA7F8C, 0xB6000)``.
    """
    errors: list[str] = []
    if len(data) < MASTER_DATA_END:
        return {
            "ok": False,
            "errors": [f"image too short for master calibration container ({len(data)} bytes)"],
            "header_offset": f"0x{MASTER_HDR_OFFSET:05X}",
            "pdup_ok": False,
            "flag_table_ok": False,
            "count_3d": 0,
            "count_2d": 0,
            "total_tables": 0,
            "tables_3d": [],
            "tables_2d": [],
        }

    n3d, n2d, p_sc, p_dup = struct.unpack_from("<HHII", data, MASTER_HDR_OFFSET)
    if n3d != MASTER_N3D_EXPECTED or n2d != MASTER_N2D_EXPECTED:
        errors.append(
            f"master table counts at 0x{MASTER_HDR_OFFSET:05X} are ({n3d}, {n2d}), "
            f"expected ({MASTER_N3D_EXPECTED}, {MASTER_N2D_EXPECTED})"
        )
        return {
            "ok": False,
            "errors": errors,
            "header_offset": f"0x{MASTER_HDR_OFFSET:05X}",
            "scalar_offset": f"0x{p_sc:05X}",
            "pdup_offset": f"0x{p_dup:05X}",
            "pdup_ok": False,
            "flag_table_ok": False,
            "count_3d": n3d,
            "count_2d": n2d,
            "total_tables": n3d + n2d,
            "tables_3d": [],
            "tables_2d": [],
        }

    if p_sc != MASTER_SCALAR_OFFSET:
        errors.append(f"p_sc at 0x{MASTER_HDR_OFFSET + 4:05X} is 0x{p_sc:05X}, expected 0x{MASTER_SCALAR_OFFSET:05X}")
    if p_dup != MASTER_PDUP_OFFSET:
        errors.append(f"p_dup at 0x{MASTER_HDR_OFFSET + 8:05X} is 0x{p_dup:05X}, expected 0x{MASTER_PDUP_OFFSET:05X}")

    p3d = struct.unpack_from(f"<{n3d}I", data, MASTER_P3D_OFFSET)
    p2d = struct.unpack_from(f"<{n2d}I", data, MASTER_P2D_OFFSET)
    pdup = struct.unpack_from(f"<{MASTER_TOTAL_EXPECTED}I", data, MASTER_PDUP_OFFSET)
    pdup_ok = (p3d + p2d == pdup)
    if not pdup_ok:
        mismatch = next(i for i, (a, b) in enumerate(zip(p3d + p2d, pdup)) if a != b)
        errors.append(
            f"p_dup mirror mismatch at entry {mismatch} (0x{MASTER_PDUP_OFFSET + 4 * mismatch:05X}; "
            "checked by firmware 0x3D4E6)"
        )

    raw_flags = bytes(data[FLAG_TABLE_OFFSET : FLAG_TABLE_OFFSET + MASTER_TOTAL_EXPECTED])
    bad_flags = [(i, b) for i, b in enumerate(raw_flags) if b not in TABLE_FLAG_TYPES]
    flag_table_ok = not bad_flags
    if bad_flags:
        idx0, b0 = bad_flags[0]
        errors.append(
            f"unknown table type flag 0x{b0:02X} at 0x{FLAG_TABLE_OFFSET + idx0:05X} (entry {idx0}); "
            "expected one of 0x00, 0x01, 0x10, 0x11"
        )

    tables_3d: list[dict[str, Any]] = []
    tables_2d: list[dict[str, Any]] = []
    dtype_counts_3d: dict[str, int] = {}
    dtype_counts_2d: dict[str, int] = {}
    spans: list[tuple[int, int, str]] = []
    seen_ptrs: dict[int, str] = {}

    if flag_table_ok:
        for i, addr in enumerate(p3d):
            label = f"3D[{i}]"
            if addr % 4 != 0 or not (MASTER_PDUP_END <= addr < MASTER_DATA_END):
                errors.append(f"{label} pointer 0x{addr:08X} out of range or unaligned")
                continue
            if addr in seen_ptrs:
                errors.append(f"{label} duplicates pointer 0x{addr:05X} of {seen_ptrs[addr]}")
                continue
            seen_ptrs[addr] = label
            fl = raw_flags[i]
            elem_bytes, signed, dtype = TABLE_FLAG_TYPES[fl]
            nx = struct.unpack_from("<H", data, addr)[0]
            y_hdr = addr + 2 + nx * 2
            if nx < 1 or y_hdr + 2 > MASTER_DATA_END:
                errors.append(f"{label} invalid nx={nx} at 0x{addr:05X}")
                continue
            xs = struct.unpack_from(f"<{nx}h", data, addr + 2)
            ny = struct.unpack_from("<H", data, y_hdr)[0]
            z_off = y_hdr + 2 + ny * 2
            end_off = z_off + nx * ny * elem_bytes
            if ny < 1 or end_off > MASTER_DATA_END:
                errors.append(f"{label} invalid ny={ny} / end 0x{end_off:05X} at 0x{addr:05X}")
                continue
            ys = struct.unpack_from(f"<{ny}h", data, y_hdr + 2)
            if not _is_signed_monotonic_axis(xs) or not _is_signed_monotonic_axis(ys):
                errors.append(f"{label} at 0x{addr:05X} has non-monotonic signed i16le axis")
                continue
            spans.append((addr, end_off, label))
            dtype_counts_3d[dtype] = dtype_counts_3d.get(dtype, 0) + 1
            entry: dict[str, Any] = {
                "index": i,
                "header_offset": f"0x{addr:05X}",
                "z_offset": f"0x{z_off:05X}",
                "end_offset": f"0x{end_off:05X}",
                "rows": ny,
                "cols": nx,
                "flag": f"0x{fl:02X}",
                "dtype": dtype,
                "elem_bytes": elem_bytes,
                "signed": signed,
                "x_raw_range": [xs[0], xs[-1]],
                "y_raw_range": [ys[0], ys[-1]],
                "z_raw_range": _z_min_max(data, z_off, nx * ny, elem_bytes, signed),
            }
            if i in _MAP_NAME_BY_3D_INDEX:
                entry["name"] = _MAP_NAME_BY_3D_INDEX[i]
            tables_3d.append(entry)

        for i, addr in enumerate(p2d):
            label = f"2D[{i}]"
            if addr % 4 != 0 or not (MASTER_PDUP_END <= addr < MASTER_DATA_END):
                errors.append(f"{label} pointer 0x{addr:08X} out of range or unaligned")
                continue
            if addr in seen_ptrs:
                errors.append(f"{label} duplicates pointer 0x{addr:05X} of {seen_ptrs[addr]}")
                continue
            seen_ptrs[addr] = label
            fl = raw_flags[n3d + i]
            elem_bytes, signed, dtype = TABLE_FLAG_TYPES[fl]
            nx = struct.unpack_from("<H", data, addr)[0]
            z_off = addr + 2 + nx * 2
            end_off = z_off + nx * elem_bytes
            if nx < 1 or end_off > MASTER_DATA_END:
                errors.append(f"{label} invalid nx={nx} / end 0x{end_off:05X} at 0x{addr:05X}")
                continue
            xs = struct.unpack_from(f"<{nx}h", data, addr + 2)
            if not _is_signed_monotonic_axis(xs):
                errors.append(f"{label} at 0x{addr:05X} has non-monotonic signed i16le axis")
                continue
            spans.append((addr, end_off, label))
            dtype_counts_2d[dtype] = dtype_counts_2d.get(dtype, 0) + 1
            entry2: dict[str, Any] = {
                "index": i,
                "header_offset": f"0x{addr:05X}",
                "z_offset": f"0x{z_off:05X}",
                "end_offset": f"0x{end_off:05X}",
                "count": nx,
                "flag": f"0x{fl:02X}",
                "dtype": dtype,
                "elem_bytes": elem_bytes,
                "signed": signed,
                "x_raw_range": [xs[0], xs[-1]],
                "z_raw_range": _z_min_max(data, z_off, nx, elem_bytes, signed),
            }
            if i in NAMED_2D_READONLY:
                entry2["name"], entry2["note"] = NAMED_2D_READONLY[i]
            tables_2d.append(entry2)

        spans.sort()
        for (s0, e0, l0), (s1, _e1, l1) in zip(spans, spans[1:]):
            if s1 < e0:
                errors.append(f"overlapping master tables: {l0} ends 0x{e0:05X}, {l1} starts 0x{s1:05X}")

    return {
        "ok": not errors,
        "errors": errors,
        "header_offset": f"0x{MASTER_HDR_OFFSET:05X}",
        "scalar_offset": f"0x{p_sc:05X}",
        "scalar_end": f"0x{MASTER_SCALAR_END:05X}",
        "scalar_ram_base": f"0x{MASTER_SCALAR_RAM_BASE:08X}",
        "p3d_offset": f"0x{MASTER_P3D_OFFSET:05X}",
        "p2d_offset": f"0x{MASTER_P2D_OFFSET:05X}",
        "pdup_offset": f"0x{p_dup:05X}",
        "pdup_ok": pdup_ok,
        "pdup_routine": "0x3D4E6 (called from 0x3D55E, fault flag RAM 0xFEDF939F)",
        "flag_table_offset": f"0x{FLAG_TABLE_OFFSET:05X}",
        "flag_table_ok": flag_table_ok,
        "count_3d": n3d,
        "count_2d": n2d,
        "total_tables": n3d + n2d,
        "named_editable_3d": len(MAP_SPECS),
        "named_readonly_2d": len(NAMED_2D_READONLY),
        "dtype_counts_3d": dict(sorted(dtype_counts_3d.items())),
        "dtype_counts_2d": dict(sorted(dtype_counts_2d.items())),
        "tables_3d": tables_3d,
        "tables_2d": tables_2d,
    }


def _validate_map_spec(
    data: bytes | bytearray | memoryview,
    spec: MapSpec,
) -> tuple[tuple[int, ...], tuple[int, ...], str | None]:
    if spec.end_address > ACTIVE_FLASH_SIZE:
        return (), (), f"{spec.name} exceeds active 768 KiB flash"
    rx = struct.unpack_from("<H", data, spec.header_offset)[0]
    if rx != spec.cols:
        return (), (), f"{spec.name} nx at 0x{spec.header_offset:05X} is {rx}, expected {spec.cols}"
    xs = struct.unpack_from(f"<{spec.cols}h", data, spec.x_address)
    if not _is_signed_monotonic_axis(xs, min_len=3) or xs[0] == xs[-1]:
        return (), (), f"{spec.name} X axis is not monotonic"
    ry = struct.unpack_from("<H", data, spec.y_header_address)[0]
    if ry != spec.rows:
        return (), (), f"{spec.name} ny at 0x{spec.y_header_address:05X} is {ry}, expected {spec.rows}"
    ys = struct.unpack_from(f"<{spec.rows}h", data, spec.y_address)
    if not _is_signed_monotonic_axis(ys, min_len=3) or ys[0] == ys[-1]:
        return (), (), f"{spec.name} Y axis is not monotonic"
    return xs, ys, None


def _validate_all_maps(
    data: bytes | bytearray | memoryview,
    master: dict[str, Any] | None = None,
) -> tuple[dict[str, tuple[MapSpec, tuple[int, ...], tuple[int, ...]]], list[str]]:
    resolved: dict[str, tuple[MapSpec, tuple[int, ...], tuple[int, ...]]] = {}
    errors: list[str] = []
    spans: list[tuple[int, int, str]] = []
    if master is None:
        master = parse_master_table(data)
    if not master["ok"]:
        errors.extend(master["errors"])
    by_idx = {t["index"]: t for t in master["tables_3d"]}
    for name, spec in MAP_SPECS.items():
        if master["ok"]:
            mt = by_idx.get(spec.table_index)
            if mt is None:
                errors.append(f"{spec.name} missing master 3D[{spec.table_index}]")
                continue
            if int(mt["header_offset"], 16) != spec.header_offset:
                errors.append(
                    f"{spec.name} 3D[{spec.table_index}] points to {mt['header_offset']}, "
                    f"expected 0x{spec.header_offset:05X}"
                )
                continue
            if (mt["elem_bytes"], mt["signed"]) != (spec.elem_bytes, spec.signed):
                errors.append(
                    f"{spec.name} 3D[{spec.table_index}] flag {mt['flag']} ({mt['dtype']}) "
                    f"disagrees with expected {'i' if spec.signed else 'u'}{spec.elem_bytes * 8}"
                )
                continue
        xs, ys, err = _validate_map_spec(data, spec)
        if err is not None:
            errors.append(err)
            continue
        resolved[name] = (spec, xs, ys)
        spans.append((spec.header_offset, spec.end_address, name))
    spans.sort()
    for (s0, e0, n0), (s1, _e1, n1) in zip(spans, spans[1:]):
        if s1 < e0:
            errors.append(f"overlapping map spans: {n0} ends 0x{e0:05X}, {n1} starts 0x{s1:05X}")
    return resolved, errors


def _validate_scalars(data: bytes | bytearray | memoryview) -> list[str]:
    errors: list[str] = []
    m0 = _read_elem(data, SCALAR_SPECS["rev_limit_mode0"].offset, 2, False)
    m1 = _read_elem(data, SCALAR_SPECS["rev_limit_mode1"].offset, 2, False)
    if not (REV_LIMIT_MIN_RPM <= m0 <= REV_LIMIT_MAX_RPM):
        errors.append(f"rev_limit_mode0 {m0} RPM outside {REV_LIMIT_MIN_RPM}..{REV_LIMIT_MAX_RPM}")
    if not (REV_LIMIT_MIN_RPM <= m1 <= REV_LIMIT_MAX_RPM):
        errors.append(f"rev_limit_mode1 {m1} RPM outside {REV_LIMIT_MIN_RPM}..{REV_LIMIT_MAX_RPM}")
    if m0 > m1:
        errors.append(
            f"rev_limit_mode0 ({m0}) exceeds rev_limit_mode1 ({m1}); "
            "0x31264 computes unsigned zxh(mode1 - mode0)"
        )
    return errors


def _format_checksum_dict(rec: dict[str, Any]) -> dict[str, Any]:
    return {
        "algorithm": "yamaha_denso_rh850",
        "pbl": {
            "range": f"0x{PBL_START:05X}..0x{PBL_END - 1:05X}",
            "offset": f"0x{PBL_CHECKSUM_OFFSET:05X}",
            "stored": f"0x{rec['pbl_stored']:08X}",
            "computed": f"0x{rec['pbl_computed']:08X}",
            "sum32be": f"0x{rec['pbl_sum32be']:08X}",
            "target": f"0x{PBL_TARGET:08X}",
            "read_only": True,
            "ok": bool(rec["pbl_ok"]),
        },
        "app": {
            "range": f"0x{APP_START:05X}..0x{APP_SUM_END_INCL:05X}",
            "offset": f"0x{APP_CHECKSUM_OFFSET:05X}",
            "stored": f"0x{rec['stored']:08X}",
            "computed": f"0x{rec['computed']:08X}",
            "sum32be": f"0x{rec['app_sum32be']:08X}",
            "target": f"0x{APP_TARGET:08X}",
            "ok": bool(rec["app_ok"]),
        },
        "full_active": {
            "range": f"0x{PBL_START:05X}..0x{APP_SUM_END_INCL:05X}",
            "sum32be": f"0x{rec['full_sum32be']:08X}",
            "target": f"0x{APP_TARGET:08X}",
            "ecu_routine": "0x52BE0 (called from 0x5D276) and incremental 0x45A8E/0x46532",
            "ok": bool(rec["full_ok"]),
        },
        "boot_stamps": {
            k: f"0x{v:08X}" for k, v in rec["boot_stamps"].items()
        },
        "boot_stamps_ok": bool(rec["boot_stamps_ok"]),
        "header_ok": bool(rec["header_ok"]),
        "entry_point": f"0x{rec['entry_point']:08X}",
        "entry_ok": bool(rec["entry_ok"]),
        "hw_id_ok": bool(rec["hw_id_ok"]),
        "tail_blank_ff": bool(rec["tail_blank_ff"]),
        "repairable": bool(rec["repairable"]),
        "ok": bool(rec["ok"]),
    }


@dataclass(frozen=True)
class VerificationReport:
    ok: bool
    layout_ok: bool
    checksum_ok: bool
    repairable: bool
    size: int
    sha256: str
    ecu_id: str | None
    hw_id: str | None
    build_string: str | None
    variant_bytes: str | None
    pbl_banner: str | None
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
            "size": self.size,
            "sha256": self.sha256,
            "ecu_id": self.ecu_id,
            "hw_id": self.hw_id,
            "part_number": self.profile.part_number if self.profile else None,
            "model": self.profile.model if self.profile else None,
            "years": self.profile.years if self.profile else None,
            "build_string": self.build_string,
            "variant_bytes": self.variant_bytes,
            "pbl_banner": self.pbl_banner,
            "matches_reference_sha256": bool(
                self.profile and self.sha256 == self.profile.reference_sha256
            ),
            "checksum": self.checksum,
            "map_errors": list(self.map_errors),
            "blocked_reason": self.blocked_reason,
            "flash_ready": False,
            "hardware_tested": False,
        }


def verify_image(raw: bytes | bytearray | memoryview) -> VerificationReport:
    """Run full structural, checksum, and inline-map header checks on a candidate image."""
    data = bytes(raw)
    sha = hashlib.sha256(data).hexdigest()
    size = len(data)
    if size != FLASH_SIZE:
        hint = " (768 KiB trimmed reads are not accepted; expected 1 MiB padded dump)" if size == ACTIVE_FLASH_SIZE else ""
        return VerificationReport(
            ok=False, layout_ok=False, checksum_ok=False, repairable=False,
            size=size, sha256=sha, ecu_id=None, hw_id=None, build_string=None,
            variant_bytes=None, pbl_banner=None, profile=None, checksum=None,
            map_errors=(), blocked_reason=f"expected {FLASH_SIZE} bytes (1 MiB), got {size}{hint}",
        )
    if data[ACTIVE_FLASH_SIZE:] != _BLANK_TAIL:
        return VerificationReport(
            ok=False, layout_ok=False, checksum_ok=False, repairable=False,
            size=size, sha256=sha, ecu_id=extract_sw_id(data), hw_id=None,
            build_string=None, variant_bytes=None,
            pbl_banner=_read_cstr(data, PBL_BANNER_OFFSET, 32) or None,
            profile=None, checksum=None, map_errors=(),
            blocked_reason="upper 256 KiB tail [0xC0000, 0x100000) is not blank 0xFF",
        )
    pbl_banner = _read_cstr(data, PBL_BANNER_OFFSET, 32) or None
    if not data[PBL_BANNER_OFFSET:].startswith(PBL_BANNER_PREFIX) or data[PBL_VENDOR_OFFSET : PBL_VENDOR_OFFSET + 4] != PBL_VENDOR_MAGIC:
        return VerificationReport(
            ok=False, layout_ok=False, checksum_ok=False, repairable=False,
            size=size, sha256=sha, ecu_id=extract_sw_id(data), hw_id=None,
            build_string=None, variant_bytes=None, pbl_banner=pbl_banner,
            profile=None, checksum=None, map_errors=(),
            blocked_reason="missing PBL_RH_TMC_ banner (0x00030) or DEN\\x00 marker (0x0FF80)",
        )
    sw_id = extract_sw_id(data)
    if sw_id not in PROFILES:
        return VerificationReport(
            ok=False, layout_ok=False, checksum_ok=False, repairable=False,
            size=size, sha256=sha, ecu_id=sw_id,
            hw_id=_read_cstr(data, HW_ID_OFFSET, HW_ID_LEN + 2) or None,
            build_string=_read_cstr(data, BUILD_STR_OFFSET, BUILD_STR_LEN) or None,
            variant_bytes=data[VARIANT_BYTES_OFFSET : VARIANT_BYTES_OFFSET + 4].hex(),
            pbl_banner=pbl_banner, profile=None, checksum=None, map_errors=(),
            blocked_reason=f"unregistered SW ID {sw_id!r} at 0x{SW_ID_OFFSET:05X}",
        )

    rec = checksum_record(data)
    assert rec is not None
    prof = PROFILES[sw_id]
    master = parse_master_table(data)
    _, map_errors = _validate_all_maps(data, master=master)
    map_errors.extend(_validate_scalars(data))
    layout_ok = bool(rec["repairable"] and not map_errors)
    checksum_ok = bool(rec["ok"])
    ok = bool(layout_ok and checksum_ok)
    reasons = list(rec["reasons"]) + list(map_errors)
    blocked = "; ".join(reasons) if reasons else None
    return VerificationReport(
        ok=ok,
        layout_ok=layout_ok,
        checksum_ok=checksum_ok,
        repairable=bool(rec["repairable"]),
        size=size,
        sha256=sha,
        ecu_id=sw_id,
        hw_id=rec["hw_id"],
        build_string=_read_cstr(data, BUILD_STR_OFFSET, BUILD_STR_LEN) or None,
        variant_bytes=data[VARIANT_BYTES_OFFSET : VARIANT_BYTES_OFFSET + 4].hex(),
        pbl_banner=pbl_banner,
        profile=prof,
        checksum=_format_checksum_dict(rec),
        map_errors=tuple(map_errors),
        blocked_reason=blocked,
    )


def _display_val(raw: int, scale: float, dec: int) -> float | int:
    if scale == 1.0:
        return raw
    return round(raw * scale, dec)


def inspect_image(
    raw: bytes | bytearray | memoryview,
    path: str = "<memory>",
    *,
    map_name: str | None = None,
) -> dict[str, Any]:
    """Return a read-only inspection dictionary for a 1 MiB Yamaha Denso RH850 dump."""
    data = bytes(raw)
    rep = verify_image(data)
    maps_out: dict[str, Any] = {}
    scalars_out: dict[str, Any] = {}
    master_out: dict[str, Any] | None = None
    inline_summary: dict[str, Any] | None = None

    if rep.profile is not None and len(data) == FLASH_SIZE:
        master_out = parse_master_table(data)
        resolved, _ = _validate_all_maps(data, master=master_out)
        if map_name is not None and map_name not in resolved:
            raise YamahaDensoRh850Error(
                f"unknown or invalid map {map_name!r}; available: {sorted(resolved)}"
            )
        flag_by_idx = {t["index"]: (t["flag"], t["dtype"]) for t in master_out["tables_3d"]}
        for name, (spec, xs, ys) in resolved.items():
            grid = [
                [
                    _read_elem(
                        data,
                        spec.z_address + (r * spec.cols + c) * spec.elem_bytes,
                        spec.elem_bytes,
                        spec.signed,
                    )
                    for c in range(spec.cols)
                ]
                for r in range(spec.rows)
            ]
            flat = [v for row in grid for v in row]
            fl_str, dt_str = flag_by_idx.get(
                spec.table_index,
                ("?", f"{'i' if spec.signed else 'u'}{spec.elem_bytes * 8}" + ("le" if spec.elem_bytes == 2 else "")),
            )
            item: dict[str, Any] = {
                "category": spec.category,
                "table_index": spec.table_index,
                "flag": fl_str,
                "dtype": dt_str,
                "header_offset": f"0x{spec.header_offset:05X}",
                "x_offset": f"0x{spec.x_address:05X}",
                "y_offset": f"0x{spec.y_address:05X}",
                "z_offset": f"0x{spec.z_address:05X}",
                "rows": spec.rows,
                "cols": spec.cols,
                "elem_bytes": spec.elem_bytes,
                "signed": spec.signed,
                "x_unit": spec.x_unit,
                "y_unit": spec.y_unit,
                "z_unit": spec.z_unit,
                "x_raw_range": [xs[0], xs[-1]],
                "y_raw_range": [ys[0], ys[-1]],
                "raw_range": [min(flat), max(flat)],
                "display_range": [
                    _display_val(min(flat), spec.z_scale, spec.z_dec),
                    _display_val(max(flat), spec.z_scale, spec.z_dec),
                ],
                "compact": spec.compact,
                "note": spec.note,
            }
            if map_name == name:
                item["x_axis"] = [_display_val(v, spec.x_scale, spec.x_dec) for v in xs]
                item["y_axis"] = list(ys)
                item["raw_grid"] = grid
                item["display_grid"] = [
                    [_display_val(v, spec.z_scale, spec.z_dec) for v in row] for row in grid
                ]
            maps_out[name] = item

        for sname, sc in SCALAR_SPECS.items():
            sval = _read_elem(data, sc.offset, sc.elem_bytes, sc.signed)
            sdtype = f"{'i' if sc.signed else 'u'}{sc.elem_bytes * 8}" + ("le" if sc.elem_bytes == 2 else "")
            sitem: dict[str, Any] = {
                "offset": f"0x{sc.offset:05X}",
                "ram_address": f"0x{sc.ram_address:08X}",
                "elem_bytes": sc.elem_bytes,
                "signed": sc.signed,
                "dtype": sdtype,
                "raw": sval,
                "unit": sc.unit,
                "editable": sc.editable,
                "note": sc.note,
            }
            if sc.editable:
                sitem["min_raw"] = sc.min_raw
                sitem["max_raw"] = sc.max_raw
                sitem["max_delta"] = sc.max_delta
            scalars_out[sname] = sitem

        scanned = scan_inline_3d_maps(data)
        inline_summary = {
            "scan_range": f"0x{CAL_SCAN_START:05X}..0x{CAL_SCAN_END:05X}",
            "total_headers": len(scanned),
            "aligned_4_headers": sum(1 for h in scanned if h["aligned_4"]),
            "named_editable": len(maps_out),
            "unlabeled_count": max(0, len(scanned) - len(maps_out)),
            "headers": scanned,
        }

    return {
        "writes_file": False,
        "path": path,
        "verification": rep.as_dict(),
        "map_count": len(maps_out),
        "maps": maps_out,
        "scalar_count": len(scalars_out),
        "scalars": scalars_out,
        "master_table": master_out,
        "inline_3d_summary": inline_summary,
        "flash_ready": False,
        "hardware_tested": False,
        "upstream_source": UPSTREAM_SOURCE,
        "upstream_license": UPSTREAM_LICENSE,
        "not_claimed": dict(NOT_CLAIMED),
    }


@dataclass(frozen=True)
class BuildResult:
    source_sha256: str
    output_sha256: str
    output_bytes: bytes
    ecu_id: str
    hw_id: str
    part_number: str
    model: str
    changed_bytes: int
    changed_cells: int
    checksum_before: str
    checksum_after: str
    checksum_updated: bool
    pbl_preserved: bool
    tail_preserved: bool
    byte_identical_to_source: bool
    flash_ready: bool = False
    hardware_tested: bool = False

    def metadata_dict(self) -> dict[str, Any]:
        return {
            "source_sha256": self.source_sha256,
            "output_sha256": self.output_sha256,
            "ecu_id": self.ecu_id,
            "hw_id": self.hw_id,
            "part_number": self.part_number,
            "model": self.model,
            "changed_bytes": self.changed_bytes,
            "changed_cells": self.changed_cells,
            "checksum_offset": f"0x{APP_CHECKSUM_OFFSET:05X}",
            "checksum_before": self.checksum_before,
            "checksum_after": self.checksum_after,
            "checksum_updated": self.checksum_updated,
            "pbl_preserved": self.pbl_preserved,
            "tail_preserved": self.tail_preserved,
            "byte_identical_to_source": self.byte_identical_to_source,
            "flash_ready": self.flash_ready,
            "hardware_tested": self.hardware_tested,
        }


def apply_edits(
    raw: bytes | bytearray | memoryview,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    allow_checksum_repair: bool = False,
) -> BuildResult:
    """Apply bounded map edits and recompute the 4-byte ``0xBFBFC`` checksum."""
    if not isinstance(edits, list):
        raise ValueError("edits must be a JSON list of edit objects")
    data = bytes(raw)
    src_sha = hashlib.sha256(data).hexdigest()
    if expected_source_sha256 is not None:
        if not isinstance(expected_source_sha256, str) or src_sha != expected_source_sha256.strip():
            raise ValueError(
                f"source SHA-256 mismatch: expected {expected_source_sha256!r}, got {src_sha}"
            )

    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise YamahaDensoRh850Error(f"edit refused: {rep.blocked_reason}")
    if not rep.checksum_ok and not allow_checksum_repair:
        raise YamahaDensoRh850Error(
            f"source checksum is invalid ({rep.blocked_reason}); "
            "pass allow_checksum_repair=True to explicitly repair 0xBFBFC"
        )

    before_rec = checksum_record(data)
    assert before_rec is not None
    cs_before = f"0x{before_rec['stored']:08X}"

    resolved, _ = _validate_all_maps(data)
    out = bytearray(data)
    touched: set[int] = set()
    changed_cells = 0

    def _claim(off: int, length: int, label: str) -> None:
        span = set(range(off, off + length))
        if span & touched:
            raise ValueError(f"overlapping edit touching {label} at 0x{off:05X}")
        touched.update(span)

    for idx, ed in enumerate(edits):
        if not isinstance(ed, dict):
            raise ValueError(f"edit[{idx}] must be a JSON object")
        kind = ed.get("kind")
        if kind == "cell":
            extra = set(ed) - {"kind", "map", "row", "col", "raw"}
            if extra:
                raise ValueError(f"edit[{idx}] unknown cell fields: {sorted(extra)}")
            entry = resolved.get(ed.get("map"))  # type: ignore[arg-type]
            if entry is None:
                raise ValueError(f"edit[{idx}] unknown map {ed.get('map')!r}")
            spec = entry[0]
            row = _require_int(ed.get("row"), f"edit[{idx}].row")
            col = _require_int(ed.get("col"), f"edit[{idx}].col")
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            if not (0 <= row < spec.rows and 0 <= col < spec.cols):
                raise ValueError(f"edit[{idx}] ({row},{col}) outside {spec.rows}x{spec.cols}")
            lo, hi = _table_elem_bounds(spec.elem_bytes, spec.signed)
            if not (lo <= new_raw <= hi):
                raise ValueError(f"edit[{idx}].raw {new_raw} outside {lo}..{hi}")
            off = spec.z_address + (row * spec.cols + col) * spec.elem_bytes
            old_raw = _read_elem(out, off, spec.elem_bytes, spec.signed)
            if spec.category == "ign":
                if abs(new_raw - old_raw) > IGN_DELTA_MAX:
                    raise ValueError(
                        f"edit[{idx}] ignition delta {new_raw - old_raw:+d} exceeds +-{IGN_DELTA_MAX}"
                    )
            else:
                margin = max(int(math.ceil(abs(old_raw) * SCALE_PCT_MAX / 100.0)), CELL_SMALL_ABS_MARGIN)
                if abs(new_raw - old_raw) > margin:
                    raise ValueError(
                        f"edit[{idx}] delta {new_raw - old_raw:+d} exceeds +-{margin} "
                        f"(+-{SCALE_PCT_MAX:.0f}% / min +-{CELL_SMALL_ABS_MARGIN})"
                    )
            _claim(off, spec.elem_bytes, f"{spec.name}[{row},{col}]")
            if new_raw != old_raw:
                _write_elem(out, off, spec.elem_bytes, spec.signed, new_raw)
                changed_cells += 1

        elif kind == "scale":
            extra = set(ed) - {"kind", "map", "pct"}
            if extra:
                raise ValueError(f"edit[{idx}] unknown scale fields: {sorted(extra)}")
            entry = resolved.get(ed.get("map"))  # type: ignore[arg-type]
            if entry is None:
                raise ValueError(f"edit[{idx}] unknown map {ed.get('map')!r}")
            spec = entry[0]
            if spec.category == "ign":
                raise ValueError(f"edit[{idx}] use kind='offset' on ignition maps, not 'scale'")
            pct = _require_num(ed.get("pct"), f"edit[{idx}].pct")
            if not (-SCALE_PCT_MAX <= pct <= SCALE_PCT_MAX):
                raise ValueError(f"edit[{idx}].pct {pct} outside +-{SCALE_PCT_MAX:.0f}%")
            _claim(spec.z_address, spec.byte_size, spec.name)
            factor = 1.0 + pct / 100.0
            lo, hi = _table_elem_bounds(spec.elem_bytes, spec.signed)
            for i in range(spec.cells):
                off = spec.z_address + i * spec.elem_bytes
                old_raw = _read_elem(out, off, spec.elem_bytes, spec.signed)
                new_raw = max(lo, min(hi, _round_half_away(old_raw * factor)))
                if new_raw != old_raw:
                    _write_elem(out, off, spec.elem_bytes, spec.signed, new_raw)
                    changed_cells += 1

        elif kind == "offset":
            extra = set(ed) - {"kind", "map", "delta_raw"}
            if extra:
                raise ValueError(f"edit[{idx}] unknown offset fields: {sorted(extra)}")
            entry = resolved.get(ed.get("map"))  # type: ignore[arg-type]
            if entry is None:
                raise ValueError(f"edit[{idx}] unknown map {ed.get('map')!r}")
            spec = entry[0]
            if spec.category != "ign":
                raise ValueError(f"edit[{idx}] kind='offset' is allowed on ignition maps only")
            delta = _require_int(ed.get("delta_raw"), f"edit[{idx}].delta_raw")
            if not (-IGN_DELTA_MAX <= delta <= IGN_DELTA_MAX):
                raise ValueError(f"edit[{idx}].delta_raw {delta} exceeds +-{IGN_DELTA_MAX}")
            _claim(spec.z_address, spec.byte_size, spec.name)
            lo, hi = _table_elem_bounds(spec.elem_bytes, spec.signed)
            for i in range(spec.cells):
                off = spec.z_address + i * spec.elem_bytes
                old_raw = _read_elem(out, off, spec.elem_bytes, spec.signed)
                new_raw = max(lo, min(hi, old_raw + delta))
                if new_raw != old_raw:
                    _write_elem(out, off, spec.elem_bytes, spec.signed, new_raw)
                    changed_cells += 1

        elif kind == "scalar":
            extra = set(ed) - {"kind", "name", "raw", "rpm"}
            if extra:
                raise ValueError(f"edit[{idx}] unknown scalar fields: {sorted(extra)}")
            if ("raw" in ed) == ("rpm" in ed):
                raise ValueError(f"edit[{idx}] scalar edit must specify exactly one of 'raw' or 'rpm'")
            sc = SCALAR_SPECS.get(ed.get("name"))  # type: ignore[arg-type]
            if sc is None:
                raise ValueError(f"edit[{idx}] unknown scalar {ed.get('name')!r}")
            if not sc.editable:
                raise ValueError(f"edit[{idx}] scalar {sc.name!r} at 0x{sc.offset:05X} is read-only")
            if "rpm" in ed:
                if sc.unit != "RPM":
                    raise ValueError(f"edit[{idx}] 'rpm' is only valid for RPM scalars")
                new_raw = _require_int(ed["rpm"], f"edit[{idx}].rpm")
            else:
                new_raw = _require_int(ed["raw"], f"edit[{idx}].raw")
            assert sc.min_raw is not None and sc.max_raw is not None and sc.max_delta is not None
            if not (sc.min_raw <= new_raw <= sc.max_raw):
                raise ValueError(
                    f"edit[{idx}] {sc.name} {new_raw} outside {sc.min_raw}..{sc.max_raw} {sc.unit}"
                )
            old_raw = _read_elem(out, sc.offset, sc.elem_bytes, sc.signed)
            if abs(new_raw - old_raw) > sc.max_delta:
                raise ValueError(
                    f"edit[{idx}] {sc.name} delta {new_raw - old_raw:+d} exceeds +-{sc.max_delta} {sc.unit}"
                )
            _claim(sc.offset, sc.elem_bytes, sc.name)
            if new_raw != old_raw:
                _write_elem(out, sc.offset, sc.elem_bytes, sc.signed, new_raw)
                changed_cells += 1

        else:
            raise ValueError(
                f"edit[{idx}] unsupported kind {kind!r}; expected 'cell', 'scale', 'offset', or 'scalar'"
            )

    scalar_errors = _validate_scalars(out)
    if scalar_errors:
        raise ValueError("; ".join(scalar_errors))

    repaired = repair_checksum(out)
    after_rec = checksum_record(repaired)
    assert after_rec is not None
    cs_after = f"0x{after_rec['stored']:08X}"

    pbl_preserved = repaired[PBL_START:PBL_END] == data[PBL_START:PBL_END]
    tail_preserved = repaired[ACTIVE_FLASH_SIZE:] == data[ACTIVE_FLASH_SIZE:]
    if not pbl_preserved or not tail_preserved:
        raise YamahaDensoRh850Error("internal invariant violation: PBL or blank tail altered")

    changed_bytes = sum(1 for a, b in zip(data, repaired) if a != b)
    out_sha = hashlib.sha256(repaired).hexdigest()
    prof = rep.profile
    return BuildResult(
        source_sha256=src_sha,
        output_sha256=out_sha,
        output_bytes=repaired,
        ecu_id=prof.ecu_id,
        hw_id=prof.hw_id,
        part_number=prof.part_number,
        model=prof.model,
        changed_bytes=changed_bytes,
        changed_cells=changed_cells,
        checksum_before=cs_before,
        checksum_after=cs_after,
        checksum_updated=(cs_after != cs_before),
        pbl_preserved=pbl_preserved,
        tail_preserved=tail_preserved,
        byte_identical_to_source=(repaired == data),
    )


def _xdf_axis_xml(
    axis_id: str,
    addr: int,
    count: int,
    unit: str,
    equation: str,
    dec: int,
) -> str:
    return "\n".join((
        f'    <XDFAXIS id="{axis_id}" uniqueid="0x0">',
        f'      <EMBEDDEDDATA mmedtypeflags="0x03" mmedaddress="0x{addr:X}" '
        f'mmedelementsizebits="16" mmedcolcount="{count}" '
        'mmedmajorstridebits="0" mmedminorstridebits="0" />',
        f"      <indexcount>{count}</indexcount>",
        f"      <units>{_xml_escape(unit)}</units>",
        f"      <decimalpl>{dec}</decimalpl>",
        "      <outputtype>1</outputtype>",
        f'      <MATH equation="{equation}"><VAR id="X" /></MATH>',
        "    </XDFAXIS>",
    ))


def export_xdf(raw: bytes | bytearray | memoryview, *, title: str | None = None, all_maps: bool = False) -> str:
    """Emit a TunerPro 1.60 ``.xdf`` from runtime-validated master-table headers."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise YamahaDensoRh850Error(f"XDF export refused: {rep.blocked_reason}")
    prof = rep.profile
    hdr_title = title or f"Yamaha Denso RH850 {prof.ecu_id} ({prof.part_number}) - {prof.model}"
    desc = (
        f"Generated offline from validated 0xA7800 master-table headers and 0x082778 "
        f"type flags for {prof.ecu_id} ({prof.part_number}, HW {prof.hw_id}, "
        f"SHA-256 {rep.sha256[:16]}). Repair 0xBFBFC (BE32 sum32be[0x00000..0xBFE00) "
        "== 0x5AA55AA5) via yamaha_denso_rh850 after editing; leave PBL "
        "[0x00000..0x10000), p_dup (0xA7BDC), and boot stamps (0xBF9F8/0xBF9FC/0xBFE00) "
        "untouched. ignition_timing_1/2 and fuel_correction_1/2 are signed i16le (0x03); "
        "pressure_1/2 are signed i8 (0x01, matching ld.b at 0x52B7E); rev_limit_mode0/1 "
        "are u16le (0x02) with mode0 <= mode1. Offline only; hardware_tested=false."
    )
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<XDFFORMAT version="1.60">',
        "  <XDFHEADER>",
        "    <flags>0x1</flags>",
        "    <fileversion>1.0</fileversion>",
        f"    <deftitle>{_xml_escape(hdr_title)}</deftitle>",
        f"    <description>{_xml_escape(desc)}</description>",
        "    <author>GuzziOnBoard (clean-room inline RH850 header export)</author>",
        '    <BASEOFFSET offset="0" subtract="0" />',
        '    <DEFAULTS datasizeinbits="16" sigdigits="2" outputtype="1" '
        'signed="0" lsbfirst="1" float="0" />',
        f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{FLASH_SIZE:X}" '
        'regioncolor="0x0" regionflags="0x0" name="P-Flash" '
        'desc="Yamaha Denso RH850 1 MiB padded (768 KiB active)" />',
        "  </XDFHEADER>",
    ]
    uid = 0x800
    for spec in MAP_SPECS.values():
        if not all_maps and not spec.compact:
            continue
        uid += 1
        bits = spec.elem_bytes * 8
        stride = spec.cols * bits
        tflags = "0x03" if (spec.elem_bytes > 1 and spec.signed) else ("0x02" if spec.elem_bytes > 1 else ("0x01" if spec.signed else "0x00"))
        lines.extend((
            f'  <XDFTABLE uniqueid="0x{uid:X}" flags="0x0">',
            f"    <title>{_xml_escape(spec.name)}</title>",
            f"    <description>{_xml_escape(spec.note)} (hdr 0x{spec.header_offset:05X})</description>",
            _xdf_axis_xml("x", spec.x_address, spec.cols, spec.x_unit, spec.x_eq, spec.x_dec),
            _xdf_axis_xml("y", spec.y_address, spec.rows, spec.y_unit, "X", 0),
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
        ))
    for sc in SCALAR_SPECS.values():
        if not sc.editable:
            continue
        uid += 1
        bits = sc.elem_bytes * 8
        tflags = "0x03" if (sc.elem_bytes > 1 and sc.signed) else ("0x02" if sc.elem_bytes > 1 else ("0x01" if sc.signed else "0x00"))
        lines.extend((
            f'  <XDFCONSTANT uniqueid="0x{uid:X}" flags="0x0">',
            f"    <title>{_xml_escape(sc.name)}</title>",
            f"    <description>{_xml_escape(sc.note)}</description>",
            f'    <EMBEDDEDDATA mmedtypeflags="{tflags}" mmedaddress="0x{sc.offset:X}" '
            f'mmedelementsizebits="{bits}" mmedmajorstridebits="0" mmedminorstridebits="0" />',
            f"    <units>{_xml_escape(sc.unit)}</units>",
            "    <decimalpl>0</decimalpl>",
            "    <outputtype>1</outputtype>",
            '    <MATH equation="X"><VAR id="X" /></MATH>',
            "  </XDFCONSTANT>",
        ))
    lines.append("</XDFFORMAT>")
    return "\n".join(lines) + "\n"


def format_report(info: dict[str, Any]) -> str:
    """Format an ``inspect_image`` payload as concise plain text."""
    v = info["verification"]
    lines = [
        f"File: {info.get('path', '<memory>')} ({v['size']} bytes, sha256={v['sha256'][:16]}...)",
        f"ECU: {v.get('ecu_id') or '?'} / HW {v.get('hw_id') or '?'} / {v.get('part_number') or '?'} — {v.get('model') or 'unrecognised'}",
        f"PBL: {v.get('pbl_banner') or '?'}  Build: {v.get('build_string') or '?'}",
        f"Status: ok={v['ok']} layout_ok={v['layout_ok']} checksum_ok={v['checksum_ok']} repairable={v['repairable']}",
    ]
    cs = v.get("checksum")
    if cs:
        lines.append(
            f"  PBL  [0x00000..0x0FFFF] @0x0FFFC={cs['pbl']['stored']} sum32be={cs['pbl']['sum32be']} ok={cs['pbl']['ok']} (read-only)"
        )
        lines.append(
            f"  APP  [0x10000..0xBFDFF] @0xBFBFC={cs['app']['stored']} expected={cs['app']['computed']} sum32be={cs['app']['sum32be']} ok={cs['app']['ok']}"
        )
        lines.append(
            f"  FULL [0x00000..0xBFDFF] sum32be={cs['full_active']['sum32be']} target=0x5AA55AA5 ok={cs['full_active']['ok']}"
        )
        lines.append(
            f"  Boot stamps ok={cs['boot_stamps_ok']}  Header ok={cs['header_ok']}  Entry={cs['entry_point']} ok={cs['entry_ok']}"
        )
    if v.get("blocked_reason"):
        lines.append(f"Blocked: {v['blocked_reason']}")
    mt = info.get("master_table")
    if mt:
        lines.append(
            f"Master table ({mt['header_offset']}): ok={mt['ok']} "
            f"{mt['count_3d']} 3D + {mt['count_2d']} 2D = {mt['total_tables']} total "
            f"(p_dup_ok={mt['pdup_ok']}, flag_table_ok={mt['flag_table_ok']})"
        )
    if info.get("maps"):
        lines.append("Named 3D maps:")
        for name, m in info["maps"].items():
            lines.append(
                f"  3D[{m['table_index']:2d}] {name:18s} {m['z_offset']} {m['rows']:2d}x{m['cols']:2d} "
                f"{m['dtype']:5s} raw={m['raw_range']} disp={m['display_range']} {m['z_unit']}"
            )
    if info.get("scalars"):
        lines.append("Verified scalars (0xA7000..0xA77D8 -> RAM 0xFEDE8000..0xFEDE87D8):")
        for sname, s in info["scalars"].items():
            tag = "editable" if s["editable"] else "read-only"
            lines.append(
                f"  {sname:26s} {s['offset']} (RAM {s['ram_address']}) "
                f"{s['dtype']:5s} = {s['raw']} {s['unit']} [{tag}]"
            )
    lines.append("Offline only (flash_ready=false, hardware_tested=false).")
    return "\n".join(lines)
