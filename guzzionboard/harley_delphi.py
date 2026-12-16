"""Offline Harley-Davidson Delphi (CAN & J1850) decoder, checksum, and bounded editor.

Clean-room implementation covering both raw ECU calibration/tune dumps and
TechnoResearch Centurion ``.ori`` containers verified against 9 external
public ``.ori`` files (5 CAN + 3 J1850 + 1 early J1850, 25/25 blocks; no
customer files, VINs, or firmware binaries are bundled here).

Supported layouts
-----------------
- ``centurion-can-ori`` (168,189 B = ``0x170`` header + XOR-``0x28`` payload of
  ``0x102`` zero prefix + 652 pages of 256 B interleaved with 651 ``0x00``
  separators: 8 ``config_low`` + 4 ``config_mid`` + 640 calibration pages =
  ``0x28000`` B).
- ``centurion-j1850-ori`` (67,952 B = ``0x170`` header + XOR-``0x28`` payload of
  ``0x800`` ``config_low`` + ``0x10000`` calibration).
- ``centurion-j1850-early-ori`` (65,904 B = ``0x170`` header + XOR-``0x28``
  payload of ``0x7C00`` opaque prefix/EEPROM/RAM + ``0x8000`` 32 KiB MC68HC912
  flash ``0x8000..0xFFFF`` + ``0x400`` all-``0xFF`` trailer; e.g. ``32772-01`` /
  ``BHB10503-000``).
- ``raw-can-cal`` (163,840 B = ``0x28000`` B, device ``0x7D8000..0x7FFFFF``).
- ``raw-can-tune`` (16,384 B = ``0x4000`` B, standalone ``BLK2``
  ``0x7F4000..0x7F7FFF``).
- ``raw-j1850-cal`` (65,536 B = ``0x10000`` B, device ``0xF0000..0xFFFFF``).
- ``raw-j1850-tune`` (standalone ``BLK2`` ``0xF8000..end``, 2 KiB-aligned size
  such as ``0x1800`` or ``0x2000``).
- ``raw-j1850-early`` (32,768 B = ``0x8000`` B, early MC68HC912 flash bank
  ``0x8000..0xFFFF``, header/EEPROM/VIN stripped).

Checksum rule (verified 25/25 blocks)
-------------------------------------
- CAN & 2005+ J1850 (24/24 blocks): every block carries a big-endian 16-bit
  unsigned two's-complement byte sum at offset ``+0``:
  ``(stored_u16be + sum(bytes[2:])) & 0xFFFF == 0``. The outer ``BLK1`` block
  excludes the nested ``BLK2`` inclusive address range. ``BLK0`` (CAN
  ``0x7FF800..0x7FFFFF``) and ``BLK6`` (J1850 ``0xFF800..0xFFFFF``) hold
  end-of-flash vectors/trailers and are strictly read-only.
- Early J1850 MC68HC912 (1/1 block, also confirmed directly in CPU12 ROM
  ``0xF62F..0xF66B``): ``BLK2`` at CPU ``0x8000..0xFFFF`` stores a **positive**
  big-endian 16-bit unsigned byte sum at offset ``+1``:
  ``u16be(bytes[1:3]) == sum(bytes[3:0x8000]) & 0xFFFF``. Generic diff/proposal
  repair is restricted to the calibration slice ``[0x0020, 0x1600)``; firmware
  code, boot markers (``0x77FB..0x7804``), and vectors stay read-only.

Privacy & safety invariants
---------------------------
- The Centurion header VIN slot (``[0x66, 0x98)``), timestamps, opaque
  header/``config_low``/``config_mid`` regions (including the early J1850
  EEPROM/RAM prefix ``[0x0000, 0x7C00)`` containing its VIN slot at
  ``[0x0928, 0x0939)``) are never decoded, returned, or logged, are preserved
  byte-for-byte verbatim on repack, and are stripped by ``extract-raw``.
- Non-``Delphi`` encrypted/newer ``.ori`` containers and partial/truncated CAN
  ``.ori`` files are refused.
- Never opens any CAN, J1850, or serial transport (``flash_ready=false``,
  ``hardware_tested=false``).
"""
from __future__ import annotations

import hashlib
import math
import struct
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

UPSTREAM_SOURCE = (
    "https://github.com/aaronlumen/Performance-Harley-Davidson-Tuning/tree/"
    "a3250e460e1781b8f594e1b400e5a05058d23534"
    " (GPL-3.0, mirrored in kaivyy/ApexECUVault@9fb8f2f5; no customer files bundled)"
)

ORI_HEADER_SIZE = 0x170
ORI_XOR_KEY = 0x28
ORI_FF_PAD_START = 0x9C
ORI_VERSION_OFFSET = 0x20
ORI_EXPECTED_FORMAT_VER = 3.0

CAN_PREFIX_SIZE = 0x102
CAN_PAGE_DATA_SIZE = 256
CAN_PAGE_STRIDE = 257
CAN_CONFIG_LOW_PAGES = 8
CAN_CONFIG_MID_PAGES = 4
CAN_CAL_PAGES = 640
CAN_TOTAL_PAGES = CAN_CONFIG_LOW_PAGES + CAN_CONFIG_MID_PAGES + CAN_CAL_PAGES
CAN_CONFIG_LOW_SIZE = CAN_CONFIG_LOW_PAGES * CAN_PAGE_DATA_SIZE  # 0x800
CAN_CONFIG_MID_SIZE = CAN_CONFIG_MID_PAGES * CAN_PAGE_DATA_SIZE  # 0x400
CAN_CAL_SIZE = CAN_CAL_PAGES * CAN_PAGE_DATA_SIZE  # 0x28000
CAN_TUNE_SIZE = 0x4000
CAN_TUNE_OFFSET = 0x1C000
CAN_BLK0_OFFSET = 0x27800
CAN_CAL_PAGE_OFFSET = CAN_PREFIX_SIZE + (CAN_CONFIG_LOW_PAGES + CAN_CONFIG_MID_PAGES) * CAN_PAGE_STRIDE  # 0x0D0E
CAN_ORI_DECODED_SIZE = CAN_PREFIX_SIZE + CAN_TOTAL_PAGES * CAN_PAGE_STRIDE - 1  # 0x28F8D
CAN_ORI_SIZE = ORI_HEADER_SIZE + CAN_ORI_DECODED_SIZE  # 168,189

CAN_BASE_ADDR = 0x7D8000
CAN_BLK1_END = 0x7FF7FF
CAN_BLK2_START = 0x7F4000
CAN_BLK2_END = 0x7F7FFF
CAN_BLK0_START = 0x7FF800
CAN_BLK0_END = 0x7FFFFF
CAN_DIAG_ID = 0x07E0

J1850_CONFIG_LOW_SIZE = 0x800
J1850_CAL_SIZE = 0x10000
J1850_ORI_SIZE = ORI_HEADER_SIZE + J1850_CONFIG_LOW_SIZE + J1850_CAL_SIZE  # 67,952
J1850_BASE_ADDR = 0xF0000
J1850_BLK1_OFFSETS = (0x0000, 0x4000)
J1850_BLK1_END = 0xFF7FF
J1850_BLK2_OFFSET = 0x8000
J1850_BLK2_START = 0xF8000
J1850_BLK6_OFFSET = 0xF800
J1850_BLK6_START = 0xFF800
J1850_BLK6_END = 0xFFFFF
J1850_TUNE_MIN_SIZE = 0x800
J1850_TUNE_MAX_SIZE = 0x7800

# Early 2001-2004 J1850 (MC68HC912B32, ECM 32772-01, 65,904 B Centurion .ori).
# Decoded 0x10000 payload maps CPU12 0x0400..0x103FF (file_off = cpu_addr - 0x0400):
#   [0x0000, 0x0900) 0x0436 fill
#   [0x0900, 0x0D00) EEPROM (0x0D00..0x0FFF, incl. VIN slot [0x0928, 0x0939)) + RAM/config
#   [0x0D00, 0x7C00) 0x0436 fill
#   [0x7C00, 0xFC00) 32 KiB flash bank (CPU12 0x8000..0xFFFF; zero VIN/PII)
#   [0xFC00, 0x10000) all-0xFF trailer
J1850_EARLY_PREFIX_SIZE = 0x7C00
J1850_EARLY_FLASH_SIZE = 0x8000
J1850_EARLY_TRAILER_SIZE = 0x400
J1850_EARLY_DECODED_SIZE = (
    J1850_EARLY_PREFIX_SIZE + J1850_EARLY_FLASH_SIZE + J1850_EARLY_TRAILER_SIZE
)  # 0x10000
J1850_EARLY_ORI_SIZE = ORI_HEADER_SIZE + J1850_EARLY_DECODED_SIZE  # 65,904
J1850_EARLY_FILL_WORD = b"\x04\x36"
J1850_EARLY_EEPROM_START = 0x0900
J1850_EARLY_EEPROM_END = 0x0D00
J1850_EARLY_BASE_ADDR = 0x8000
J1850_EARLY_END_ADDR = 0xFFFF
J1850_EARLY_HDR_SIZE = 0x20
J1850_EARLY_CAL_END = 0x1600  # CPU12 0x9600; [0x1600, 0x8000) is code + boot markers + vectors
J1850_EARLY_BOOT_SENTINEL_OFF = 0x77FF  # CPU12 0xF7FF == 0x55 (checked at 0xF85B)
J1850_EARLY_BOOT_MAGIC_A = 0x77FB  # CPU12 0xF7FB..0xF7FE (checked == 0xF801..0xF804 at 0xF861)
J1850_EARLY_BOOT_HEADER_OFF = 0x7800  # CPU12 0xF800 == 0x01
J1850_EARLY_BOOT_MAGIC_B = 0x7801
J1850_EARLY_RESET_VEC_OFF = 0x7FFE  # CPU12 0xFFFE
J1850_EARLY_FORMATS = ("centurion-j1850-early-ori", "raw-j1850-early")

MAGIC_PREFIX = b"\x23\xe1"
FLAGS_BLK1 = b"\x01\x02\x03\x04"
FLAGS_BLK2 = b"\x01\x01\x01\x01"
BLOCK_TAIL_SENTINEL = 0x55

# Minimum header bytes kept protected from generic proposals() diffs.
CAN_BLK1_HDR_SIZE = 0x18
CAN_BLK2_HDR_SIZE = 0x24
J1850_BLK1_HDR_SIZE = 0x16
J1850_BLK2_HDR_SIZE = 0x1E

# Bounded edit safety rails (matching the other offline editors).
SCALE_PCT_MAX = 15.0
CELL_SMALL_ABS_MARGIN = 4
SPARK_DELTA_MAX_RAW = 16  # +-4.0 deg at 0.25 deg/LSB
RPM_LIMIT_MIN = 3000
RPM_LIMIT_MAX = 7500
RPM_LIMIT_DELTA_MAX = 600


class HarleyDelphiError(ValueError):
    """Raised when a Harley-Davidson Delphi file or edit violates invariants."""


@dataclass(frozen=True)
class BlockInfo:
    name: str
    block_id: int
    cal_offset: int  # offset inside the active calibration/tune slice
    file_offset: int  # contiguous 2-byte checksum offset inside the input file
    device_start: int
    device_end: int  # inclusive
    length: int
    excluded_range: tuple[int, int] | None  # (cal_start, cal_end_excl) skipped in sum
    header_size: int
    has_tail_sentinel: bool
    read_only: bool
    stored: int
    computed: int
    ok: bool
    cal_version: int | None = None
    cal_id: str | None = None
    magic_hex: str | None = None
    diag_id: int | None = None
    cs_offset: int = 0  # offset of u16be checksum within block (1 for early J1850)
    cs_sum_start: int = 2  # start offset within block of summed bytes (3 for early J1850)
    cs_negated: bool = True  # True: (-sum) & 0xFFFF; False: (+sum) & 0xFFFF (early J1850)
    editable_end: int | None = None  # optional cal-relative exclusive cap for diff_is_repairable

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "block_id": self.block_id,
            "cal_offset": f"0x{self.cal_offset:05X}",
            "file_checksum_offset": f"0x{self.file_offset:05X}",
            "device_range": f"0x{self.device_start:06X}..0x{self.device_end:06X}",
            "length": self.length,
            "excludes_nested": (
                f"0x{self.excluded_range[0]:05X}..0x{self.excluded_range[1]:05X}"
                if self.excluded_range is not None
                else None
            ),
            "read_only": self.read_only,
            "stored": f"0x{self.stored:04X}",
            "computed": f"0x{self.computed:04X}",
            "ok": self.ok,
            "cal_version": self.cal_version,
            "cal_id": self.cal_id,
            "magic": self.magic_hex,
        }


@dataclass(frozen=True)
class ParsedImage:
    fmt: str  # centurion-can-ori, centurion-j1850-ori, raw-can-cal, raw-can-tune, raw-j1850-cal, raw-j1850-tune
    bus: str  # "can" or "j1850"
    is_container: bool
    is_standalone_tune: bool
    size: int
    sha256: str
    cal: bytes  # full 0x28000 / 0x10000 calibration, or standalone BLK2 bytes
    cal_sha256: str
    blk2_offset: int  # offset of BLK2 within `cal`
    blk2_length: int
    blocks: tuple[BlockInfo, ...]
    cal_version: int
    cal_id: str
    block_version_match: bool
    ori_header: bytes | None = None
    config_low: bytes | None = None
    config_mid: bytes | None = None
    ori_format_version: float | None = None
    ori_header_id: int | None = None


@dataclass(frozen=True)
class MapSpec:
    """Calibration map descriptor using offsets relative to ``BLK2`` start."""

    name: str
    category: str  # "lambda", "ve", "spark", "rpm_limit"
    rows: int
    cols: int
    elem_bytes: int  # 1 (u8) or 2 (u16be)
    z_offset: int  # relative to BLK2 start
    z_unit: str
    z_eq: str
    z_dec: int
    x_offset: int | None  # relative to BLK2 start (cols x u8/u16be)
    x_unit: str
    x_eq: str
    x_dec: int
    x_labels: tuple[str, ...] | None
    y_offset: int | None  # relative to BLK2 start (rows x u16be)
    y_unit: str
    y_labels: tuple[str, ...] | None
    note: str
    x_elem_bytes: int = 2  # 1 (u8) for J1850 load axes, 2 (u16be) for CAN Q8 & RPM axes
    x_kind: str = ""  # "map_q8", "tps_q8", "map_j1850", "tps_j1850", "rpm_table_x"

    @property
    def cells(self) -> int:
        return self.rows * self.cols

    @property
    def byte_size(self) -> int:
        return self.cells * self.elem_bytes


@dataclass(frozen=True)
class CalProfile:
    cal_version: int
    label: str
    model_hint: str
    observed_cal_ids: tuple[str, ...]
    maps: tuple[MapSpec, ...]
    bus: str = "can"
    expected_blk2_length: int = CAN_TUNE_SIZE
    max_y_rpm: int = 9000
    rpm_pre_desc: tuple[int, int] | None = None  # (blk2_offset, count) strictly decreasing u16be anchor
    rpm_hyst_offset: int | None = None  # blk2_offset of 2 adjacent u16be RPM hysteresis words
    is_early_j1850: bool = False
    early_descriptors: tuple[tuple[int, int, int, int, int, int], ...] = ()
    early_byte_anchors: tuple[tuple[int, int], ...] = ()
    early_zero_words: tuple[int, int] | None = None  # (blk2_offset, count) u16be == 0
    early_marker: tuple[int, int] | None = None  # (blk2_offset, expected_u16be)

    @property
    def map_by_name(self) -> dict[str, MapSpec]:
        return {m.name: m for m in self.maps}


CanProfile = CalProfile  # backwards-compatible alias


def _make_can_maps(
    *,
    lambda_x: int,
    lambda_y: int,
    lambda_z: int,
    ve_x: int,
    ve_y: int,
    ve_front_z: int,
    ve_rear_z: int,
    spark_x: int,
    spark_y: int,
    spark_front_z: int,
    spark_rear_z: int,
    rev_x: int,
    rev_table_z: int,
    rev_scalar_z: int,
    cl_pair_off: int,
    ramp_off: int,
    hyst_off: int,
) -> tuple[MapSpec, ...]:
    return (
        MapSpec(
            name="main_lambda",
            category="lambda",
            rows=17,
            cols=17,
            elem_bytes=1,
            z_offset=lambda_z,
            z_unit="raw",
            z_eq="X",
            z_dec=0,
            x_offset=lambda_x,
            x_unit="kPa",
            x_eq="X / 256.0",
            x_dec=1,
            x_labels=None,
            y_offset=lambda_y,
            y_unit="RPM",
            y_labels=None,
            note=(
                "Main Lambda target table (17x17 u8, raw firmware counts; lower is richer, "
                "stock cruise ~210-223, WOT ~152). Exact ECU lambda slope/offset is not "
                f"assumed without a paired PVV/A2L; companion bytes at BLK2+0x{cl_pair_off:04X} "
                "([232, 210]) are untouched."
            ),
            x_kind="map_q8",
        ),
        MapSpec(
            name="ve_front_tps",
            category="ve",
            rows=27,
            cols=17,
            elem_bytes=1,
            z_offset=ve_front_z,
            z_unit="%",
            z_eq="X * 0.5",
            z_dec=1,
            x_offset=ve_x,
            x_unit="%",
            x_eq="X / 256.0",
            x_dec=1,
            x_labels=None,
            y_offset=ve_y,
            y_unit="RPM",
            y_labels=None,
            note=(
                "Volumetric efficiency front cylinder vs TPS% (Q8) and RPM "
                "(27x17 u8, 0.5%/LSB, 0..127.5% range; edits take raw u8 counts 0..255)."
            ),
            x_kind="tps_q8",
        ),
        MapSpec(
            name="ve_rear_tps",
            category="ve",
            rows=27,
            cols=17,
            elem_bytes=1,
            z_offset=ve_rear_z,
            z_unit="%",
            z_eq="X * 0.5",
            z_dec=1,
            x_offset=ve_x,
            x_unit="%",
            x_eq="X / 256.0",
            x_dec=1,
            x_labels=None,
            y_offset=ve_y,
            y_unit="RPM",
            y_labels=None,
            note=(
                "Volumetric efficiency rear cylinder vs TPS% (Q8) and RPM "
                "(27x17 u8, 0.5%/LSB, 0..127.5% range; edits take raw u8 counts 0..255)."
            ),
            x_kind="tps_q8",
        ),
        MapSpec(
            name="spark_front",
            category="spark",
            rows=21,
            cols=17,
            elem_bytes=1,
            z_offset=spark_front_z,
            z_unit="raw",
            z_eq="X",
            z_dec=0,
            x_offset=spark_x,
            x_unit="kPa",
            x_eq="X / 256.0",
            x_dec=1,
            x_labels=None,
            y_offset=spark_y,
            y_unit="RPM",
            y_labels=None,
            note=(
                "Main spark advance front cylinder vs MAP (Q8 kPa) and RPM "
                "(21x17 u8, raw counts; 0.25 deg/LSB observed from FP3 4-count steps, "
                "zero-degree offset kept unassumed without live-ECU verification)."
            ),
            x_kind="map_q8",
        ),
        MapSpec(
            name="spark_rear",
            category="spark",
            rows=21,
            cols=17,
            elem_bytes=1,
            z_offset=spark_rear_z,
            z_unit="raw",
            z_eq="X",
            z_dec=0,
            x_offset=spark_x,
            x_unit="kPa",
            x_eq="X / 256.0",
            x_dec=1,
            x_labels=None,
            y_offset=spark_y,
            y_unit="RPM",
            y_labels=None,
            note=(
                "Main spark advance rear cylinder vs MAP (Q8 kPa) and RPM "
                "(21x17 u8, raw counts; 0.25 deg/LSB observed from FP3 4-count steps, "
                "zero-degree offset kept unassumed without live-ECU verification)."
            ),
            x_kind="map_q8",
        ),
        MapSpec(
            name="rpm_limit_table",
            category="rpm_limit",
            rows=1,
            cols=9,
            elem_bytes=2,
            z_offset=rev_table_z,
            z_unit="RPM",
            z_eq="X",
            z_dec=0,
            x_offset=rev_x,
            x_unit="raw",
            x_eq="X",
            x_dec=0,
            x_labels=None,
            y_offset=None,
            y_unit="",
            y_labels=("RPM limit",),
            note=(
                "9-cell u16be RPM limit table (e.g. 5900 stock, 6500 Stage I 41000210C, "
                "6400 on 621SGH203-01) indexed by an unverified 9-point u16be axis (0..916). "
                f"Companion ramp table at BLK2+0x{ramp_off:04X} (3500..5100 RPM) is untouched."
            ),
            x_kind="rpm_table_x",
        ),
        MapSpec(
            name="rpm_limit_secondary",
            category="rpm_limit",
            rows=1,
            cols=1,
            elem_bytes=2,
            z_offset=rev_scalar_z,
            z_unit="RPM",
            z_eq="X",
            z_dec=0,
            x_offset=None,
            x_unit="",
            x_eq="X",
            x_dec=0,
            x_labels=("RPM",),
            y_offset=None,
            y_unit="",
            y_labels=("Limit",),
            note=(
                "Single u16be secondary RPM limit scalar (5100 stock, 5400 FP3, "
                "5700 Stage I 41000210C / 621SGH203-01). Adjacent u16be hysteresis words "
                f"(200, 100 RPM) at BLK2+0x{hyst_off:04X} are not altered automatically."
            ),
        ),
    )


CAN_PROFILES: dict[int, CanProfile] = {
    617: CanProfile(
        cal_version=617,
        label="Delphi CAN cal_ver 617 (0x0269)",
        model_hint="Harley-Davidson 2014-2016 Touring / Twin Cam 103 (ECM 41000057)",
        observed_cal_ids=("41000184F", "41000210C", "FP3:15T1031900"),
        maps=_make_can_maps(
            lambda_x=0x07C8,
            lambda_y=0x07EA,
            lambda_z=0x080C,
            ve_x=0x0C3F,
            ve_y=0x0C61,
            ve_front_z=0x0C97,
            ve_rear_z=0x0E62,
            spark_x=0x1F8B,
            spark_y=0x1FAD,
            spark_front_z=0x1FD7,
            spark_rear_z=0x213C,
            rev_x=0x2B2E,
            rev_table_z=0x2B40,
            rev_scalar_z=0x2B91,
            cl_pair_off=0x0984,
            ramp_off=0x2B64,
            hyst_off=0x2B93,
        ),
    ),
    621: CanProfile(
        cal_version=621,
        label="Delphi CAN cal_ver 621 (0x026D)",
        model_hint="Harley-Davidson 2014-2016 Touring / Twin Cam (ECM 41000057, 621 series)",
        observed_cal_ids=("621SGH203-01",),
        maps=_make_can_maps(
            lambda_x=0x07D8,
            lambda_y=0x07FA,
            lambda_z=0x081C,
            ve_x=0x0C4F,
            ve_y=0x0C71,
            ve_front_z=0x0CA7,
            ve_rear_z=0x0E72,
            spark_x=0x1F9C,
            spark_y=0x1FBE,
            spark_front_z=0x1FE8,
            spark_rear_z=0x214D,
            rev_x=0x2B41,
            rev_table_z=0x2B53,
            rev_scalar_z=0x2BA4,
            cl_pair_off=0x0994,
            ramp_off=0x2B77,
            hyst_off=0x2BA6,
        ),
    ),
}


def _make_j1850_maps(
    *,
    fuel_name: str,
    fuel_x: int,
    fuel_y: int,
    fuel_z: int,
    fuel_note: str,
    ve_front_name: str,
    ve_rear_name: str,
    ve_x_kind: str,  # "tps_j1850" or "map_j1850"
    ve_rows: int,
    ve_x: int,
    ve_y: int,
    ve_front_z: int,
    ve_rear_z: int,
    spark_rows: int,
    spark_x: int,
    spark_y: int,
    spark_front_z: int,
    spark_rear_z: int,
    rev_x: int | None = None,
    rev_table_z: int | None = None,
    rev_table_note: str = "",
    rev_scalar_z: int | None = None,
    rev_scalar_note: str = "",
) -> tuple[MapSpec, ...]:
    ve_axis_desc = (
        "TPS u8 (raw counts, observed 0..220 matching ~X/2.2% 0..100%; exact slope unassumed)"
        if ve_x_kind == "tps_j1850"
        else "MAP u8 (raw 1-bar counts, observed 0..243 matching ~10+X/2.7 kPa; exact scaling unassumed)"
    )
    items: list[MapSpec] = [
        MapSpec(
            name=fuel_name,
            category="lambda",
            rows=17,
            cols=17,
            elem_bytes=1,
            z_offset=fuel_z,
            z_unit="raw",
            z_eq="X",
            z_dec=0,
            x_offset=fuel_x,
            x_unit="raw",
            x_eq="X",
            x_dec=0,
            x_labels=None,
            y_offset=fuel_y,
            y_unit="RPM",
            y_labels=None,
            note=fuel_note,
            x_elem_bytes=1,
            x_kind="map_j1850",
        ),
        MapSpec(
            name=ve_front_name,
            category="ve",
            rows=ve_rows,
            cols=17,
            elem_bytes=1,
            z_offset=ve_front_z,
            z_unit="%",
            z_eq="X * 0.5",
            z_dec=1,
            x_offset=ve_x,
            x_unit="raw",
            x_eq="X",
            x_dec=0,
            x_labels=None,
            y_offset=ve_y,
            y_unit="RPM",
            y_labels=None,
            note=(
                f"Volumetric efficiency front cylinder vs {ve_axis_desc} and RPM "
                f"({ve_rows}x17 u8, 0.5%/LSB, 0..127.5% range; edits take raw u8 counts 0..255)."
            ),
            x_elem_bytes=1,
            x_kind=ve_x_kind,
        ),
        MapSpec(
            name=ve_rear_name,
            category="ve",
            rows=ve_rows,
            cols=17,
            elem_bytes=1,
            z_offset=ve_rear_z,
            z_unit="%",
            z_eq="X * 0.5",
            z_dec=1,
            x_offset=ve_x,
            x_unit="raw",
            x_eq="X",
            x_dec=0,
            x_labels=None,
            y_offset=ve_y,
            y_unit="RPM",
            y_labels=None,
            note=(
                f"Volumetric efficiency rear cylinder vs {ve_axis_desc} and RPM "
                f"({ve_rows}x17 u8, 0.5%/LSB, 0..127.5% range; edits take raw u8 counts 0..255)."
            ),
            x_elem_bytes=1,
            x_kind=ve_x_kind,
        ),
        MapSpec(
            name="spark_front",
            category="spark",
            rows=spark_rows,
            cols=17,
            elem_bytes=1,
            z_offset=spark_front_z,
            z_unit="raw",
            z_eq="X",
            z_dec=0,
            x_offset=spark_x,
            x_unit="raw",
            x_eq="X",
            x_dec=0,
            x_labels=None,
            y_offset=spark_y,
            y_unit="RPM",
            y_labels=None,
            note=(
                "Main spark advance front cylinder vs MAP u8 (raw counts, observed 0..243, "
                f"~10+X/2.7 kPa) and RPM ({spark_rows}x17 u8, raw counts; 0.25 deg/LSB observed "
                "from 4-count steps, zero-degree offset kept unassumed without live-ECU verification)."
            ),
            x_elem_bytes=1,
            x_kind="map_j1850",
        ),
        MapSpec(
            name="spark_rear",
            category="spark",
            rows=spark_rows,
            cols=17,
            elem_bytes=1,
            z_offset=spark_rear_z,
            z_unit="raw",
            z_eq="X",
            z_dec=0,
            x_offset=spark_x,
            x_unit="raw",
            x_eq="X",
            x_dec=0,
            x_labels=None,
            y_offset=spark_y,
            y_unit="RPM",
            y_labels=None,
            note=(
                "Main spark advance rear cylinder vs MAP u8 (raw counts, observed 0..243, "
                f"~10+X/2.7 kPa) and RPM ({spark_rows}x17 u8, raw counts; 0.25 deg/LSB observed "
                "from 4-count steps, zero-degree offset kept unassumed without live-ECU verification)."
            ),
            x_elem_bytes=1,
            x_kind="map_j1850",
        ),
    ]
    if rev_table_z is not None:
        items.append(
            MapSpec(
                name="rpm_limit_table",
                category="rpm_limit",
                rows=1,
                cols=9,
                elem_bytes=2,
                z_offset=rev_table_z,
                z_unit="RPM",
                z_eq="X",
                z_dec=0,
                x_offset=rev_x,
                x_unit="raw" if rev_x is not None else "",
                x_eq="X",
                x_dec=0,
                x_labels=None if rev_x is not None else tuple(str(i) for i in range(9)),
                y_offset=None,
                y_unit="",
                y_labels=("RPM limit",),
                note=rev_table_note,
                x_elem_bytes=2,
                x_kind="rpm_table_x" if rev_x is not None else "",
            )
        )
    if rev_scalar_z is not None:
        items.append(
            MapSpec(
                name="rpm_limit_secondary",
                category="rpm_limit",
                rows=1,
                cols=1,
                elem_bytes=2,
                z_offset=rev_scalar_z,
                z_unit="RPM",
                z_eq="X",
                z_dec=0,
                x_offset=None,
                x_unit="",
                x_eq="X",
                x_dec=0,
                x_labels=("RPM",),
                y_offset=None,
                y_unit="",
                y_labels=("Limit",),
                note=rev_scalar_note,
            )
        )
    return tuple(items)


J1850_PROFILES: dict[int, CalProfile] = {
    9: CalProfile(
        cal_version=9,
        label="Delphi J1850 cal_ver 9 (0x09)",
        model_hint="Harley-Davidson ~2010 Touring / Twin Cam (J1850 ECM 34245-10, MAP-indexed VE; single sample: 34427-10C)",
        observed_cal_ids=("34427-10C",),
        bus="j1850",
        expected_blk2_length=0x2000,
        max_y_rpm=9000,
        rpm_hyst_offset=0x0BCC,
        maps=_make_j1850_maps(
            fuel_name="main_lambda",
            fuel_x=0x0C5F,
            fuel_y=0x0C70,
            fuel_z=0x0C92,
            fuel_note=(
                "Main Lambda target table (17x17 u8 vs MAP u8 and RPM, raw firmware counts; "
                "lower is richer, observed 213..216 cruise and 140 WOT, matching CAN 617/621 "
                "main_lambda encoding). Exact lambda slope/offset is not assumed without a "
                "paired PVV/A2L; companion closed-loop threshold bytes at BLK2+0x0DB3 "
                "([210, 210, 210]) are untouched."
            ),
            ve_front_name="ve_front_map",
            ve_rear_name="ve_rear_map",
            ve_x_kind="map_j1850",
            ve_rows=27,
            ve_x=0x0194,
            ve_y=0x01A5,
            ve_front_z=0x01DB,
            ve_rear_z=0x03A6,
            spark_rows=21,
            spark_x=0x058B,
            spark_y=0x059C,
            spark_front_z=0x05C6,
            spark_rear_z=0x072B,
            rev_x=0x0B67,
            rev_table_z=0x0B79,
            rev_table_note=(
                "9-cell u16be RPM limit table (observed 6400 across all 9 cells on 34427-10C) "
                "indexed by an unverified 9-point u16be axis (0..256 step 32). Companion ramp "
                "table at BLK2+0x0B9D (3500..5100 RPM) matches CAN 617 bit-for-bit and is untouched."
            ),
            rev_scalar_z=0x0BCA,
            rev_scalar_note=(
                "Single u16be secondary RPM limit scalar (observed 5700 on 34427-10C, at the "
                "same +0x51 byte offset after rpm_limit_table as CAN 617/621 following a 27-byte "
                "bit-identical header/flag block). Adjacent u16be hysteresis words (200, 50 RPM) "
                "at BLK2+0x0BCC are not altered automatically."
            ),
        ),
    ),
    105: CalProfile(
        cal_version=105,
        label="Delphi J1850 early cal_ver 105 (0x69, MC68HC912)",
        model_hint=(
            "Harley-Davidson 2001-2004 Big Twin EFI Softail/Touring "
            "(early J1850 ECM 32772-01, TPS-indexed VE; single sample + CPU12 ROM: BHB10503-000)"
        ),
        observed_cal_ids=("BHB10503-000",),
        bus="j1850",
        expected_blk2_length=J1850_EARLY_FLASH_SIZE,
        max_y_rpm=9000,
        rpm_pre_desc=(0x0A9C, 7),
        is_early_j1850=True,
        # Exact inline 8-byte CPU12 bilinear lookup descriptors (z_ptr, ny, y_ptr, nx, x_ptr)
        # passed to JSR $B54E (file_off = cpu_addr - 0x8000).
        early_descriptors=(
            (0x0173, 0x81CA, 31, 0x818C, 17, 0x817B),  # ve_front_tps (LDY@0xCC38)
            (0x03D9, 0x83E1, 31, 0x818C, 17, 0x817B),  # ve_rear_tps (LDY@0xCC3E)
            (0x062A, 0x8665, 17, 0x8643, 17, 0x8632),  # spark_front (LDY@0xE1E3)
            (0x0786, 0x878E, 17, 0x8643, 17, 0x8632),  # spark_rear (LDY@0xE1F1)
            (0x0B17, 0x8B52, 17, 0x8B30, 17, 0x8B1F),  # main_fuel_ratio (LDY@0xC568)
        ),
        # Load-axis selector bytes immediately preceding descriptors (0=TPS for VE, 1=MAP for spark/AFR).
        early_byte_anchors=((0x0172, 0x00), (0x0629, 0x01), (0x0B16, 0x01)),
        early_zero_words=(0x0AAA, 5),
        early_marker=(0x0AC4, 0x80C6),
        maps=_make_j1850_maps(
            fuel_name="main_fuel_ratio",
            fuel_x=0x0B1F,
            fuel_y=0x0B30,
            fuel_z=0x0B52,
            fuel_note=(
                "Main target fuel-ratio table (17x17 u8 vs MAP u8 and RPM, raw firmware counts; "
                "descriptor CPU 0x8B17, LDY@0xC568 -> JSR $B54E; observed 130..143 on active "
                "cells and 150..153 on repeated trailing 243-count columns 12..16). Like cal_ver "
                "127, higher raw values correlate with richer high-load cells (consistent with "
                "~128-scaled equivalence ratio, ~14.6*128/X); exact formula is kept unassumed."
            ),
            ve_front_name="ve_front_tps",
            ve_rear_name="ve_rear_tps",
            ve_x_kind="tps_j1850",
            ve_rows=31,
            ve_x=0x017B,
            ve_y=0x018C,
            ve_front_z=0x01CA,
            ve_rear_z=0x03E1,
            spark_rows=17,
            spark_x=0x0632,
            spark_y=0x0643,
            spark_front_z=0x0665,
            spark_rear_z=0x078E,
        )
        + (
            MapSpec(
                name="rpm_limit_front",
                category="rpm_limit",
                rows=1,
                cols=2,
                elem_bytes=2,
                z_offset=0x0AB4,
                z_unit="RPM",
                z_eq="X",
                z_dec=0,
                x_offset=None,
                x_unit="",
                x_eq="X",
                x_dec=0,
                x_labels=("cut", "resume"),
                y_offset=None,
                y_unit="",
                y_labels=("RPM",),
                note=(
                    "Primary/front-cylinder fuel-cut rev limiter pair [cut, resume] (1x2 u16be "
                    "at CPU 0x8AB4; observed [6500, 6400] RPM on BHB10503-000). Traced in CPU12 "
                    "0xC1F2..0xC278 (LDY #$8AB4, bit0 hysteresis INY;INY) and 0xC09E/0xC0C4 "
                    "(zeros injector PW on the same $A8 bit-3 cylinder as ve_front_tps 0x8173). "
                    "Adjacent high-mode words at +0x0AB8 ([8000, 8000]) are untouched. Edit via "
                    "kind='cell'; cut >= resume is enforced."
                ),
            ),
            MapSpec(
                name="rpm_limit_rear",
                category="rpm_limit",
                rows=1,
                cols=2,
                elem_bytes=2,
                z_offset=0x0ABC,
                z_unit="RPM",
                z_eq="X",
                z_dec=0,
                x_offset=None,
                x_unit="",
                x_eq="X",
                x_dec=0,
                x_labels=("cut", "resume"),
                y_offset=None,
                y_unit="",
                y_labels=("RPM",),
                note=(
                    "Secondary/rear-cylinder fuel-cut rev limiter pair [cut, resume] (1x2 u16be "
                    "at CPU 0x8ABC; observed [6700, 6600] RPM on BHB10503-000). Traced in CPU12 "
                    "0xC200..0xC278 (LDY #$8ABC) and 0xC09E/0xC0A2 (zeros injector PW on the "
                    "same $A8 bit-3 cylinder as ve_rear_tps 0x83D9). Adjacent high-mode words at "
                    "+0x0AC0 ([8000, 8000]) and marker 0x80C6 at +0x0AC4 are untouched. Edit via "
                    "kind='cell'; cut >= resume is enforced."
                ),
            ),
        ),
    ),
    127: CalProfile(
        cal_version=127,
        label="Delphi J1850 cal_ver 127 (0x7F)",
        model_hint="Harley-Davidson 2005 VRSC / V-Rod (J1850 ECM 32498-05 family, TPS-indexed VE; single sample: 127NG002-000)",
        observed_cal_ids=("127NG002-000",),
        bus="j1850",
        expected_blk2_length=0x1800,
        max_y_rpm=12000,
        maps=_make_j1850_maps(
            fuel_name="main_fuel_ratio",
            fuel_x=0x0ADD,
            fuel_y=0x0AEE,
            fuel_z=0x0B10,
            fuel_note=(
                "Main target fuel-ratio table (17x17 u8 vs MAP u8 and RPM, raw firmware counts; "
                "observed 131..144 on active low/mid-RPM cells, 146..165 at 6500..11000 RPM, "
                "and 187 on repeated trailing 243-count columns). Unlike cal_ver 141/9 and CAN, "
                "higher raw values correlate with richer high-load cells (consistent with "
                "~128-scaled equivalence ratio, ~14.6*128/X); exact formula is unassumed without "
                "a paired PVV/A2L. The 8-word RPM-limit candidate at BLK2+0x0A78 "
                "(9100/8800/12000/12000/9200/8900/12000/12000) is excluded pending a second sample."
            ),
            ve_front_name="ve_front_tps",
            ve_rear_name="ve_rear_tps",
            ve_x_kind="tps_j1850",
            ve_rows=31,
            ve_x=0x015F,
            ve_y=0x0170,
            ve_front_z=0x01AE,
            ve_rear_z=0x03BD,
            spark_rows=17,
            spark_x=0x0606,
            spark_y=0x0617,
            spark_front_z=0x0639,
            spark_rear_z=0x075A,
        ),
    ),
    141: CalProfile(
        cal_version=141,
        label="Delphi J1850 cal_ver 141 (0x8D)",
        model_hint="Harley-Davidson 2006 Touring 1450 (J1850 ECM 32498-05 family, TPS-indexed VE; single sample: 34232-06)",
        observed_cal_ids=("34232-06",),
        bus="j1850",
        expected_blk2_length=0x1800,
        max_y_rpm=9000,
        rpm_pre_desc=(0x0A13, 7),
        rpm_hyst_offset=0x0A3D,
        maps=_make_j1850_maps(
            fuel_name="main_afr",
            fuel_x=0x0AAB,
            fuel_y=0x0ABC,
            fuel_z=0x0ADE,
            fuel_note=(
                "Main target AFR table (17x17 u8 vs MAP u8 and RPM, raw firmware counts; "
                "lower is richer, observed 145 at cruise and 125 at high MAP/WOT, consistent "
                "with 0.1 AFR/LSB). Exact slope/offset is kept unassumed without a paired "
                "PVV/A2L; edits take raw u8 counts."
            ),
            ve_front_name="ve_front_tps",
            ve_rear_name="ve_rear_tps",
            ve_x_kind="tps_j1850",
            ve_rows=27,
            ve_x=0x0167,
            ve_y=0x0178,
            ve_front_z=0x01AE,
            ve_rear_z=0x0379,
            spark_rows=17,
            spark_x=0x057F,
            spark_y=0x0590,
            spark_front_z=0x05B2,
            spark_rear_z=0x06D3,
            rev_x=None,
            rev_table_z=0x0A21,
            rev_table_note=(
                "9-cell u16be RPM limit table (observed 6200 across all 9 cells on 34232-06, "
                "no inline X axis; anchored after the 7-word strictly decreasing table at "
                "BLK2+0x0A13). Five trailing zero words at BLK2+0x0A33 are untouched."
            ),
            rev_scalar_z=0x0A41,
            rev_scalar_note=(
                "Single u16be secondary RPM limit scalar (observed 6200 on 34232-06, immediately "
                "after the (200, 100) RPM hysteresis words at BLK2+0x0A3D and before the 0x80C6 "
                "block marker shared with cal_ver 127). Single-sample verified; hysteresis words "
                "are not altered automatically."
            ),
        ),
    ),
}


def _xor_bytes(data: bytes, key: int = ORI_XOR_KEY) -> bytes:
    return bytes(b ^ key for b in data)


def _is_printable_ascii(buf: bytes) -> bool:
    return bool(buf) and all(0x20 <= b <= 0x7E for b in buf)


def _decode_can_blk2_id(b2: bytes) -> str | None:
    prefix = b2[0x14:0x18]
    tail = b2[0x18:0x24]
    if not _is_printable_ascii(tail):
        return None
    if prefix == FLAGS_BLK2:
        val = tail.rstrip(b" ").decode("ascii")
        return val or None
    if _is_printable_ascii(prefix):
        val = (prefix + tail).rstrip(b" ").decode("ascii")
        return val or None
    return None


def _decode_j1850_blk2_id(b2: bytes) -> str | None:
    if b2[0x04:0x08] != FLAGS_BLK2:
        return None
    tail = b2[0x12:0x1E]
    if not _is_printable_ascii(tail):
        return None
    val = tail.rstrip(b" ").decode("ascii")
    return val or None


def _can_cal_to_file_offset(cal_off: int) -> int:
    page, in_page = divmod(cal_off, CAN_PAGE_DATA_SIZE)
    return ORI_HEADER_SIZE + CAN_CAL_PAGE_OFFSET + page * CAN_PAGE_STRIDE + in_page


def _compute_block_cs(
    cal: bytes,
    start: int,
    length: int,
    excluded: tuple[int, int] | None = None,
    *,
    sum_start: int = 2,
    negated: bool = True,
) -> int:
    end = start + length
    lo = start + sum_start
    if excluded is None:
        total = sum(cal[lo:end])
    else:
        ex_s, ex_e = excluded
        total = sum(cal[lo:ex_s]) + sum(cal[ex_e:end])
    return (-total if negated else total) & 0xFFFF


def _check_ori_header(data: bytes) -> tuple[int, float]:
    if len(data) < ORI_HEADER_SIZE:
        raise HarleyDelphiError("file is shorter than the 0x170-byte Centurion header")
    if not (data.startswith(b"Delphi\x00") or data.startswith(b"Delphi ")):
        raise HarleyDelphiError(
            "unsupported .ori container header (expected plaintext 'Delphi\\x00' or 'Delphi ')"
        )
    if data[ORI_FF_PAD_START:ORI_HEADER_SIZE] != b"\xff" * (ORI_HEADER_SIZE - ORI_FF_PAD_START):
        raise HarleyDelphiError("Centurion header padding [0x9C, 0x170) is not all 0xFF")
    f1, f2 = struct.unpack_from("<ff", data, ORI_VERSION_OFFSET)
    if not (math.isfinite(f1) and math.isfinite(f2)):
        raise HarleyDelphiError("Centurion header version floats at 0x20 are non-finite")
    if f2 != ORI_EXPECTED_FORMAT_VER:
        raise HarleyDelphiError(
            f"unsupported Centurion header format version {f2!r} at 0x24 (expected {ORI_EXPECTED_FORMAT_VER})"
        )
    return int(round(f1)), f2


def _unpack_can_ori(data: bytes) -> tuple[bytes, bytes, bytes, bytes, int, float]:
    hdr_id, fmt_ver = _check_ori_header(data)
    if len(data) != CAN_ORI_SIZE:
        raise HarleyDelphiError(
            f"unsupported CAN Centurion .ori size {len(data)} (expected {CAN_ORI_SIZE})"
        )
    hdr = data[:ORI_HEADER_SIZE]
    dec = _xor_bytes(data[ORI_HEADER_SIZE:])
    if dec[:CAN_PREFIX_SIZE] != b"\x00" * CAN_PREFIX_SIZE:
        raise HarleyDelphiError("CAN Centurion .ori decoded prefix [0x000, 0x102) is not all 0x00")
    pages: list[bytes] = []
    pos = CAN_PREFIX_SIZE
    for idx in range(CAN_TOTAL_PAGES):
        pages.append(dec[pos : pos + CAN_PAGE_DATA_SIZE])
        pos += CAN_PAGE_DATA_SIZE
        if idx + 1 < CAN_TOTAL_PAGES:
            if dec[pos] != 0:
                raise HarleyDelphiError(
                    f"CAN Centurion .ori page {idx} has non-zero separator 0x{dec[pos]:02X}"
                )
            pos += 1
    if pos != len(dec):
        raise HarleyDelphiError("CAN Centurion .ori page-framing length mismatch")
    config_low = b"".join(pages[:CAN_CONFIG_LOW_PAGES])
    config_mid = b"".join(pages[CAN_CONFIG_LOW_PAGES : CAN_CONFIG_LOW_PAGES + CAN_CONFIG_MID_PAGES])
    cal = b"".join(pages[CAN_CONFIG_LOW_PAGES + CAN_CONFIG_MID_PAGES :])
    return hdr, config_low, config_mid, cal, hdr_id, fmt_ver


def _pack_can_ori(hdr: bytes, config_low: bytes, config_mid: bytes, cal: bytes) -> bytes:
    if len(hdr) != ORI_HEADER_SIZE:
        raise HarleyDelphiError("invalid Centurion header length")
    if len(config_low) != CAN_CONFIG_LOW_SIZE or len(config_mid) != CAN_CONFIG_MID_SIZE:
        raise HarleyDelphiError("invalid CAN config slice length")
    if len(cal) != CAN_CAL_SIZE:
        raise HarleyDelphiError("invalid CAN calibration length")
    combined = config_low + config_mid + cal
    dec = bytearray(CAN_ORI_DECODED_SIZE)
    pos = CAN_PREFIX_SIZE
    for idx in range(CAN_TOTAL_PAGES):
        src = idx * CAN_PAGE_DATA_SIZE
        dec[pos : pos + CAN_PAGE_DATA_SIZE] = combined[src : src + CAN_PAGE_DATA_SIZE]
        pos += CAN_PAGE_STRIDE
    return hdr + _xor_bytes(bytes(dec))


def _unpack_j1850_ori(data: bytes) -> tuple[bytes, bytes, bytes, int, float]:
    hdr_id, fmt_ver = _check_ori_header(data)
    if len(data) != J1850_ORI_SIZE:
        raise HarleyDelphiError(
            f"unsupported J1850 Centurion .ori size {len(data)} (expected {J1850_ORI_SIZE})"
        )
    dec = _xor_bytes(data[ORI_HEADER_SIZE:])
    return (
        data[:ORI_HEADER_SIZE],
        dec[:J1850_CONFIG_LOW_SIZE],
        dec[J1850_CONFIG_LOW_SIZE:],
        hdr_id,
        fmt_ver,
    )


def _pack_j1850_ori(hdr: bytes, config_low: bytes, cal: bytes) -> bytes:
    if len(hdr) != ORI_HEADER_SIZE or len(config_low) != J1850_CONFIG_LOW_SIZE or len(cal) != J1850_CAL_SIZE:
        raise HarleyDelphiError("invalid J1850 slice length")
    return hdr + _xor_bytes(config_low + cal)


def _unpack_j1850_early_ori(data: bytes) -> tuple[bytes, bytes, bytes, bytes, int, float]:
    hdr_id, fmt_ver = _check_ori_header(data)
    if len(data) != J1850_EARLY_ORI_SIZE:
        raise HarleyDelphiError(
            f"unsupported early J1850 Centurion .ori size {len(data)} (expected {J1850_EARLY_ORI_SIZE})"
        )
    dec = _xor_bytes(data[ORI_HEADER_SIZE:])
    prefix = dec[:J1850_EARLY_PREFIX_SIZE]
    flash = dec[J1850_EARLY_PREFIX_SIZE : J1850_EARLY_PREFIX_SIZE + J1850_EARLY_FLASH_SIZE]
    trailer = dec[J1850_EARLY_PREFIX_SIZE + J1850_EARLY_FLASH_SIZE :]
    fill_lo = J1850_EARLY_FILL_WORD * (J1850_EARLY_EEPROM_START // 2)
    fill_hi = J1850_EARLY_FILL_WORD * ((J1850_EARLY_PREFIX_SIZE - J1850_EARLY_EEPROM_END) // 2)
    if prefix[:J1850_EARLY_EEPROM_START] != fill_lo:
        raise HarleyDelphiError(
            "early J1850 Centurion .ori prefix [0x0000, 0x0900) is not 0x0436 fill"
        )
    if prefix[J1850_EARLY_EEPROM_END:] != fill_hi:
        raise HarleyDelphiError(
            "early J1850 Centurion .ori prefix [0x0D00, 0x7C00) is not 0x0436 fill"
        )
    if trailer != b"\xff" * J1850_EARLY_TRAILER_SIZE:
        raise HarleyDelphiError(
            "early J1850 Centurion .ori trailer [0xFC00, 0x10000) is not all 0xFF"
        )
    return data[:ORI_HEADER_SIZE], prefix, trailer, flash, hdr_id, fmt_ver


def _pack_j1850_early_ori(hdr: bytes, prefix: bytes, trailer: bytes, flash: bytes) -> bytes:
    if (
        len(hdr) != ORI_HEADER_SIZE
        or len(prefix) != J1850_EARLY_PREFIX_SIZE
        or len(trailer) != J1850_EARLY_TRAILER_SIZE
        or len(flash) != J1850_EARLY_FLASH_SIZE
    ):
        raise HarleyDelphiError("invalid early J1850 slice length")
    return hdr + _xor_bytes(prefix + flash + trailer)


def _parse_j1850_early_blocks(
    flash: bytes, *, is_container: bool
) -> tuple[tuple[BlockInfo, ...], int, str]:
    if len(flash) != J1850_EARLY_FLASH_SIZE:
        raise HarleyDelphiError(
            f"expected {J1850_EARLY_FLASH_SIZE}-byte early J1850 flash, got {len(flash)}"
        )
    if flash[0] != 0x02 or flash[3:7] != FLAGS_BLK1:
        raise HarleyDelphiError("early J1850 flash header block ID/flags mismatch at 0x0000")
    cs = struct.unpack_from(">H", flash, 1)[0]
    ver = flash[7]
    id_a = flash[8:20]
    id_b = flash[20:32]
    if id_a != id_b or not _is_printable_ascii(id_a):
        raise HarleyDelphiError("early J1850 flash calibration ID at 0x0008..0x0020 invalid or mismatched")
    cal_id = id_a.rstrip(b" ").decode("ascii")
    if not cal_id:
        raise HarleyDelphiError("early J1850 flash calibration ID is empty")
    if flash[J1850_EARLY_BOOT_SENTINEL_OFF] != BLOCK_TAIL_SENTINEL:
        raise HarleyDelphiError("early J1850 flash missing 0x55 boot sentinel at 0x77FF")
    magic_a = flash[J1850_EARLY_BOOT_MAGIC_A : J1850_EARLY_BOOT_MAGIC_A + 4]
    magic_b = flash[J1850_EARLY_BOOT_MAGIC_B : J1850_EARLY_BOOT_MAGIC_B + 4]
    if flash[J1850_EARLY_BOOT_HEADER_OFF] != 0x01 or magic_a != magic_b:
        raise HarleyDelphiError("early J1850 flash boot header/magic mismatch at 0x77FB..0x7804")
    reset_vec = struct.unpack_from(">H", flash, J1850_EARLY_RESET_VEC_OFF)[0]
    if not (J1850_EARLY_BASE_ADDR <= reset_vec < 0xFFC0):
        raise HarleyDelphiError(f"early J1850 flash reset vector 0x{reset_vec:04X} outside 0x8000..0xFFBF")
    comp = _compute_block_cs(flash, 0, J1850_EARLY_FLASH_SIZE, sum_start=3, negated=False)
    file_off = (ORI_HEADER_SIZE + J1850_EARLY_PREFIX_SIZE + 1) if is_container else 1
    blk2 = BlockInfo(
        name="BLK2",
        block_id=2,
        cal_offset=0,
        file_offset=file_off,
        device_start=J1850_EARLY_BASE_ADDR,
        device_end=J1850_EARLY_END_ADDR,
        length=J1850_EARLY_FLASH_SIZE,
        excluded_range=None,
        header_size=J1850_EARLY_HDR_SIZE,
        has_tail_sentinel=False,
        read_only=False,
        stored=cs,
        computed=comp,
        ok=(cs == comp),
        cal_version=ver,
        cal_id=cal_id,
        magic_hex=magic_a.hex(),
        cs_offset=1,
        cs_sum_start=3,
        cs_negated=False,
        editable_end=J1850_EARLY_CAL_END,
    )
    return (blk2,), ver, cal_id


def _parse_can_blocks(cal: bytes, *, standalone_tune: bool, is_container: bool) -> tuple[tuple[BlockInfo, ...], int, str, bool]:
    def foff(cal_off: int) -> int:
        return _can_cal_to_file_offset(cal_off) if is_container else cal_off

    if standalone_tune:
        if len(cal) != CAN_TUNE_SIZE:
            raise HarleyDelphiError(f"expected {CAN_TUNE_SIZE}-byte CAN BLK2 tune, got {len(cal)}")
        b2 = cal
        cs2, id2, s2, e2 = struct.unpack_from(">HHII", b2, 0)
        magic2 = b2[0x0C:0x10]
        ver2, diag2 = struct.unpack_from(">HH", b2, 0x10)
        if id2 != 2 or s2 != CAN_BLK2_START or e2 != CAN_BLK2_END:
            raise HarleyDelphiError("CAN standalone tune BLK2 header/range mismatch")
        if not magic2.startswith(MAGIC_PREFIX) or diag2 != CAN_DIAG_ID:
            raise HarleyDelphiError("CAN standalone tune magic/diag ID mismatch")
        if b2[-1] != BLOCK_TAIL_SENTINEL:
            raise HarleyDelphiError("CAN standalone tune missing 0x55 tail sentinel")
        cal_id = _decode_can_blk2_id(b2)
        if cal_id is None:
            raise HarleyDelphiError("CAN standalone tune calibration ID/flags invalid")
        comp2 = _compute_block_cs(cal, 0, CAN_TUNE_SIZE)
        blk2 = BlockInfo(
            name="BLK2",
            block_id=2,
            cal_offset=0,
            file_offset=0,
            device_start=s2,
            device_end=e2,
            length=CAN_TUNE_SIZE,
            excluded_range=None,
            header_size=CAN_BLK2_HDR_SIZE,
            has_tail_sentinel=True,
            read_only=False,
            stored=cs2,
            computed=comp2,
            ok=(cs2 == comp2),
            cal_version=ver2,
            cal_id=cal_id,
            magic_hex=magic2.hex(),
            diag_id=diag2,
        )
        return (blk2,), ver2, cal_id, True

    if len(cal) != CAN_CAL_SIZE:
        raise HarleyDelphiError(f"expected {CAN_CAL_SIZE}-byte CAN calibration, got {len(cal)}")

    cs1, id1, s1, e1 = struct.unpack_from(">HHII", cal, 0)
    magic1 = cal[0x0C:0x10]
    ver1, diag1 = struct.unpack_from(">HH", cal, 0x10)
    if id1 != 1 or s1 != CAN_BASE_ADDR or e1 != CAN_BLK1_END:
        raise HarleyDelphiError("CAN BLK1 header/range mismatch")
    if not magic1.startswith(MAGIC_PREFIX) or diag1 != CAN_DIAG_ID or cal[0x14:0x18] != FLAGS_BLK1:
        raise HarleyDelphiError("CAN BLK1 magic/diag/flags mismatch")
    if cal[CAN_BLK0_OFFSET - 1] != BLOCK_TAIL_SENTINEL:
        raise HarleyDelphiError("CAN BLK1 missing 0x55 tail sentinel")

    b2 = cal[CAN_TUNE_OFFSET : CAN_TUNE_OFFSET + CAN_TUNE_SIZE]
    cs2, id2, s2, e2 = struct.unpack_from(">HHII", b2, 0)
    magic2 = b2[0x0C:0x10]
    ver2, diag2 = struct.unpack_from(">HH", b2, 0x10)
    if id2 != 2 or s2 != CAN_BLK2_START or e2 != CAN_BLK2_END:
        raise HarleyDelphiError("CAN BLK2 header/range mismatch")
    if magic2 != magic1 or diag2 != CAN_DIAG_ID:
        raise HarleyDelphiError("CAN BLK2 magic/diag mismatch")
    if b2[-1] != BLOCK_TAIL_SENTINEL:
        raise HarleyDelphiError("CAN BLK2 missing 0x55 tail sentinel")
    cal_id = _decode_can_blk2_id(b2)
    if cal_id is None:
        raise HarleyDelphiError("CAN BLK2 calibration ID/flags invalid")

    b0 = cal[CAN_BLK0_OFFSET:]
    cs0, id0, s0, e0 = struct.unpack_from(">HHII", b0, 0)
    magic0 = b0[0x0C:0x10]
    ver0, diag0 = struct.unpack_from(">HH", b0, 0x10)
    if id0 != 0 or s0 != CAN_BLK0_START or e0 != CAN_BLK0_END:
        raise HarleyDelphiError("CAN BLK0 header/range mismatch")
    if magic0 != magic1 or diag0 != CAN_DIAG_ID:
        raise HarleyDelphiError("CAN BLK0 magic/diag mismatch")

    ex = (CAN_TUNE_OFFSET, CAN_TUNE_OFFSET + CAN_TUNE_SIZE)
    comp1 = _compute_block_cs(cal, 0, CAN_BLK0_OFFSET, excluded=ex)
    comp2 = _compute_block_cs(cal, CAN_TUNE_OFFSET, CAN_TUNE_SIZE)
    comp0 = _compute_block_cs(cal, CAN_BLK0_OFFSET, CAN_CAL_SIZE - CAN_BLK0_OFFSET)

    blk1 = BlockInfo(
        name="BLK1",
        block_id=1,
        cal_offset=0,
        file_offset=foff(0),
        device_start=s1,
        device_end=e1,
        length=CAN_BLK0_OFFSET,
        excluded_range=ex,
        header_size=CAN_BLK1_HDR_SIZE,
        has_tail_sentinel=True,
        read_only=False,
        stored=cs1,
        computed=comp1,
        ok=(cs1 == comp1),
        cal_version=ver1,
        magic_hex=magic1.hex(),
        diag_id=diag1,
    )
    blk2 = BlockInfo(
        name="BLK2",
        block_id=2,
        cal_offset=CAN_TUNE_OFFSET,
        file_offset=foff(CAN_TUNE_OFFSET),
        device_start=s2,
        device_end=e2,
        length=CAN_TUNE_SIZE,
        excluded_range=None,
        header_size=CAN_BLK2_HDR_SIZE,
        has_tail_sentinel=True,
        read_only=False,
        stored=cs2,
        computed=comp2,
        ok=(cs2 == comp2),
        cal_version=ver2,
        cal_id=cal_id,
        magic_hex=magic2.hex(),
        diag_id=diag2,
    )
    blk0 = BlockInfo(
        name="BLK0",
        block_id=0,
        cal_offset=CAN_BLK0_OFFSET,
        file_offset=foff(CAN_BLK0_OFFSET),
        device_start=s0,
        device_end=e0,
        length=CAN_CAL_SIZE - CAN_BLK0_OFFSET,
        excluded_range=None,
        header_size=0x14,
        has_tail_sentinel=False,
        read_only=True,
        stored=cs0,
        computed=comp0,
        ok=(cs0 == comp0),
        cal_version=ver0,
        magic_hex=magic0.hex(),
        diag_id=diag0,
    )
    return (blk1, blk2, blk0), ver2, cal_id, (ver1 == ver2)


def _parse_j1850_blocks(cal: bytes, *, standalone_tune: bool, is_container: bool) -> tuple[tuple[BlockInfo, ...], int, str, int, bool]:
    base_file = (ORI_HEADER_SIZE + J1850_CONFIG_LOW_SIZE) if is_container else 0

    if standalone_tune:
        n = len(cal)
        if not (J1850_TUNE_MIN_SIZE <= n <= J1850_TUNE_MAX_SIZE and (n & 0x7FF) == 0):
            raise HarleyDelphiError(f"unsupported J1850 standalone tune size {n}")
        cs2, id2 = struct.unpack_from(">HH", cal, 0)
        ver2 = cal[8]
        s2, e2 = struct.unpack_from(">II", cal, 10)
        if id2 != 2 or s2 != J1850_BLK2_START or e2 != J1850_BLK2_START + n - 1:
            raise HarleyDelphiError("J1850 standalone tune BLK2 header/range mismatch")
        if cal[-1] != BLOCK_TAIL_SENTINEL:
            raise HarleyDelphiError("J1850 standalone tune missing 0x55 tail sentinel")
        cal_id = _decode_j1850_blk2_id(cal)
        if cal_id is None:
            raise HarleyDelphiError("J1850 standalone tune calibration ID/flags invalid")
        comp2 = _compute_block_cs(cal, 0, n)
        blk2 = BlockInfo(
            name="BLK2",
            block_id=2,
            cal_offset=0,
            file_offset=0,
            device_start=s2,
            device_end=e2,
            length=n,
            excluded_range=None,
            header_size=J1850_BLK2_HDR_SIZE,
            has_tail_sentinel=True,
            read_only=False,
            stored=cs2,
            computed=comp2,
            ok=(cs2 == comp2),
            cal_version=ver2,
            cal_id=cal_id,
        )
        return (blk2,), ver2, cal_id, n, True

    if len(cal) != J1850_CAL_SIZE:
        raise HarleyDelphiError(f"expected {J1850_CAL_SIZE}-byte J1850 calibration, got {len(cal)}")

    if cal[:4] == b"\xff\xff\xff\xff":
        b1_off = 0x4000
        if cal[:b1_off] != b"\xff" * b1_off:
            raise HarleyDelphiError("J1850 erased prefix [0x0000, 0x4000) contains non-0xFF bytes")
    else:
        b1_off = 0x0000

    cs1, id1 = struct.unpack_from(">HH", cal, b1_off)
    flags1 = cal[b1_off + 4 : b1_off + 8]
    ver1 = cal[b1_off + 8]
    s1, e1 = struct.unpack_from(">II", cal, b1_off + 10)
    magic1 = cal[b1_off + 0x12 : b1_off + 0x16]
    if id1 != 1 or flags1 != FLAGS_BLK1 or s1 != J1850_BASE_ADDR + b1_off or e1 != J1850_BLK1_END:
        raise HarleyDelphiError("J1850 BLK1 header/range mismatch")
    if not magic1.startswith(MAGIC_PREFIX) or cal[J1850_BLK6_OFFSET - 1] != BLOCK_TAIL_SENTINEL:
        raise HarleyDelphiError("J1850 BLK1 magic/sentinel mismatch")

    b2_slice = cal[J1850_BLK2_OFFSET:J1850_BLK6_OFFSET]
    cs2, id2 = struct.unpack_from(">HH", b2_slice, 0)
    ver2 = b2_slice[8]
    s2, e2 = struct.unpack_from(">II", b2_slice, 10)
    b2_len = e2 - s2 + 1
    if (
        id2 != 2
        or s2 != J1850_BLK2_START
        or not (J1850_TUNE_MIN_SIZE <= b2_len <= J1850_TUNE_MAX_SIZE)
        or (b2_len & 0x7FF) != 0
    ):
        raise HarleyDelphiError("J1850 BLK2 header/range mismatch")
    if cal[J1850_BLK2_OFFSET + b2_len - 1] != BLOCK_TAIL_SENTINEL:
        raise HarleyDelphiError("J1850 BLK2 missing 0x55 tail sentinel")
    cal_id = _decode_j1850_blk2_id(b2_slice)
    if cal_id is None:
        raise HarleyDelphiError("J1850 BLK2 calibration ID/flags invalid")

    b6 = cal[J1850_BLK6_OFFSET:]
    cs6, id6 = struct.unpack_from(">HH", b6, 0)
    magic6 = b6[4:8]
    s6, e6 = struct.unpack_from(">II", b6, 10)
    if id6 != 6 or s6 != J1850_BLK6_START or e6 != J1850_BLK6_END or magic6 != magic1:
        raise HarleyDelphiError("J1850 BLK6 header/range/magic mismatch")

    ex = (J1850_BLK2_OFFSET, J1850_BLK2_OFFSET + b2_len)
    b1_len = J1850_BLK6_OFFSET - b1_off
    comp1 = _compute_block_cs(cal, b1_off, b1_len, excluded=ex)
    comp2 = _compute_block_cs(cal, J1850_BLK2_OFFSET, b2_len)
    comp6 = _compute_block_cs(cal, J1850_BLK6_OFFSET, J1850_CAL_SIZE - J1850_BLK6_OFFSET)

    blk1 = BlockInfo(
        name="BLK1",
        block_id=1,
        cal_offset=b1_off,
        file_offset=base_file + b1_off,
        device_start=s1,
        device_end=e1,
        length=b1_len,
        excluded_range=ex,
        header_size=J1850_BLK1_HDR_SIZE,
        has_tail_sentinel=True,
        read_only=False,
        stored=cs1,
        computed=comp1,
        ok=(cs1 == comp1),
        cal_version=ver1,
        magic_hex=magic1.hex(),
    )
    blk2 = BlockInfo(
        name="BLK2",
        block_id=2,
        cal_offset=J1850_BLK2_OFFSET,
        file_offset=base_file + J1850_BLK2_OFFSET,
        device_start=s2,
        device_end=e2,
        length=b2_len,
        excluded_range=None,
        header_size=J1850_BLK2_HDR_SIZE,
        has_tail_sentinel=True,
        read_only=False,
        stored=cs2,
        computed=comp2,
        ok=(cs2 == comp2),
        cal_version=ver2,
        cal_id=cal_id,
    )
    blk6 = BlockInfo(
        name="BLK6",
        block_id=6,
        cal_offset=J1850_BLK6_OFFSET,
        file_offset=base_file + J1850_BLK6_OFFSET,
        device_start=s6,
        device_end=e6,
        length=J1850_CAL_SIZE - J1850_BLK6_OFFSET,
        excluded_range=None,
        header_size=0x12,
        has_tail_sentinel=False,
        read_only=True,
        stored=cs6,
        computed=comp6,
        ok=(cs6 == comp6),
        magic_hex=magic6.hex(),
    )
    return (blk1, blk2, blk6), ver2, cal_id, b2_len, (ver1 == ver2)


def parse_image(raw: bytes | bytearray | memoryview) -> ParsedImage:
    """Strictly parse a Harley-Davidson Delphi raw dump or Centurion ``.ori``."""
    data = bytes(raw)
    n = len(data)
    sha = hashlib.sha256(data).hexdigest()

    if n == CAN_ORI_SIZE and (data.startswith(b"Delphi\x00") or data.startswith(b"Delphi ")):
        hdr, clow, cmid, cal, hdr_id, fmt_ver = _unpack_can_ori(data)
        blocks, ver, cal_id, ver_match = _parse_can_blocks(cal, standalone_tune=False, is_container=True)
        return ParsedImage(
            fmt="centurion-can-ori",
            bus="can",
            is_container=True,
            is_standalone_tune=False,
            size=n,
            sha256=sha,
            cal=cal,
            cal_sha256=hashlib.sha256(cal).hexdigest(),
            blk2_offset=CAN_TUNE_OFFSET,
            blk2_length=CAN_TUNE_SIZE,
            blocks=blocks,
            cal_version=ver,
            cal_id=cal_id,
            block_version_match=ver_match,
            ori_header=hdr,
            config_low=clow,
            config_mid=cmid,
            ori_format_version=fmt_ver,
            ori_header_id=hdr_id,
        )

    if n == J1850_ORI_SIZE and (data.startswith(b"Delphi\x00") or data.startswith(b"Delphi ")):
        hdr, clow, cal, hdr_id, fmt_ver = _unpack_j1850_ori(data)
        blocks, ver, cal_id, b2_len, ver_match = _parse_j1850_blocks(
            cal, standalone_tune=False, is_container=True
        )
        return ParsedImage(
            fmt="centurion-j1850-ori",
            bus="j1850",
            is_container=True,
            is_standalone_tune=False,
            size=n,
            sha256=sha,
            cal=cal,
            cal_sha256=hashlib.sha256(cal).hexdigest(),
            blk2_offset=J1850_BLK2_OFFSET,
            blk2_length=b2_len,
            blocks=blocks,
            cal_version=ver,
            cal_id=cal_id,
            block_version_match=ver_match,
            ori_header=hdr,
            config_low=clow,
            ori_format_version=fmt_ver,
            ori_header_id=hdr_id,
        )

    if n == CAN_CAL_SIZE:
        blocks, ver, cal_id, ver_match = _parse_can_blocks(data, standalone_tune=False, is_container=False)
        return ParsedImage(
            fmt="raw-can-cal",
            bus="can",
            is_container=False,
            is_standalone_tune=False,
            size=n,
            sha256=sha,
            cal=data,
            cal_sha256=sha,
            blk2_offset=CAN_TUNE_OFFSET,
            blk2_length=CAN_TUNE_SIZE,
            blocks=blocks,
            cal_version=ver,
            cal_id=cal_id,
            block_version_match=ver_match,
        )

    if n == CAN_TUNE_SIZE:
        blocks, ver, cal_id, ver_match = _parse_can_blocks(data, standalone_tune=True, is_container=False)
        return ParsedImage(
            fmt="raw-can-tune",
            bus="can",
            is_container=False,
            is_standalone_tune=True,
            size=n,
            sha256=sha,
            cal=data,
            cal_sha256=sha,
            blk2_offset=0,
            blk2_length=CAN_TUNE_SIZE,
            blocks=blocks,
            cal_version=ver,
            cal_id=cal_id,
            block_version_match=ver_match,
        )

    if n == J1850_CAL_SIZE:
        blocks, ver, cal_id, b2_len, ver_match = _parse_j1850_blocks(
            data, standalone_tune=False, is_container=False
        )
        return ParsedImage(
            fmt="raw-j1850-cal",
            bus="j1850",
            is_container=False,
            is_standalone_tune=False,
            size=n,
            sha256=sha,
            cal=data,
            cal_sha256=sha,
            blk2_offset=J1850_BLK2_OFFSET,
            blk2_length=b2_len,
            blocks=blocks,
            cal_version=ver,
            cal_id=cal_id,
            block_version_match=ver_match,
        )

    if J1850_TUNE_MIN_SIZE <= n <= J1850_TUNE_MAX_SIZE and (n & 0x7FF) == 0:
        blocks, ver, cal_id, b2_len, ver_match = _parse_j1850_blocks(
            data, standalone_tune=True, is_container=False
        )
        return ParsedImage(
            fmt="raw-j1850-tune",
            bus="j1850",
            is_container=False,
            is_standalone_tune=True,
            size=n,
            sha256=sha,
            cal=data,
            cal_sha256=sha,
            blk2_offset=0,
            blk2_length=b2_len,
            blocks=blocks,
            cal_version=ver,
            cal_id=cal_id,
            block_version_match=ver_match,
        )

    if n == J1850_EARLY_ORI_SIZE and (data.startswith(b"Delphi\x00") or data.startswith(b"Delphi ")):
        hdr, prefix, trailer, flash, hdr_id, fmt_ver = _unpack_j1850_early_ori(data)
        blocks, ver, cal_id = _parse_j1850_early_blocks(flash, is_container=True)
        return ParsedImage(
            fmt="centurion-j1850-early-ori",
            bus="j1850",
            is_container=True,
            is_standalone_tune=False,
            size=n,
            sha256=sha,
            cal=flash,
            cal_sha256=hashlib.sha256(flash).hexdigest(),
            blk2_offset=0,
            blk2_length=J1850_EARLY_FLASH_SIZE,
            blocks=blocks,
            cal_version=ver,
            cal_id=cal_id,
            block_version_match=True,
            ori_header=hdr,
            config_low=prefix,
            config_mid=trailer,
            ori_format_version=fmt_ver,
            ori_header_id=hdr_id,
        )

    if n == J1850_EARLY_FLASH_SIZE:
        blocks, ver, cal_id = _parse_j1850_early_blocks(data, is_container=False)
        return ParsedImage(
            fmt="raw-j1850-early",
            bus="j1850",
            is_container=False,
            is_standalone_tune=False,
            size=n,
            sha256=sha,
            cal=data,
            cal_sha256=sha,
            blk2_offset=0,
            blk2_length=J1850_EARLY_FLASH_SIZE,
            blocks=blocks,
            cal_version=ver,
            cal_id=cal_id,
            block_version_match=True,
        )

    if data.startswith(b"Delphi\x00") or data.startswith(b"Delphi "):
        raise HarleyDelphiError(
            f"unsupported Centurion Delphi .ori size {n} "
            f"(supported: {CAN_ORI_SIZE} CAN, {J1850_ORI_SIZE} J1850, "
            f"{J1850_EARLY_ORI_SIZE} early J1850; partial/truncated dumps are excluded)"
        )
    raise HarleyDelphiError(
        f"unrecognised Harley-Davidson Delphi image (size {n}; expected "
        f"{CAN_ORI_SIZE}/{J1850_ORI_SIZE}/{J1850_EARLY_ORI_SIZE} Centurion .ori or raw "
        "0x28000/0x4000/0x10000/0x8000/2 KiB-aligned BLK2 dump)"
    )


def _try_parse(raw: bytes | bytearray | memoryview) -> ParsedImage | None:
    try:
        return parse_image(raw)
    except HarleyDelphiError:
        return None


def _repack(parsed: ParsedImage, new_cal: bytes) -> bytes:
    if parsed.fmt == "centurion-can-ori":
        assert parsed.ori_header is not None and parsed.config_low is not None and parsed.config_mid is not None
        return _pack_can_ori(parsed.ori_header, parsed.config_low, parsed.config_mid, new_cal)
    if parsed.fmt == "centurion-j1850-ori":
        assert parsed.ori_header is not None and parsed.config_low is not None
        return _pack_j1850_ori(parsed.ori_header, parsed.config_low, new_cal)
    if parsed.fmt == "centurion-j1850-early-ori":
        assert parsed.ori_header is not None and parsed.config_low is not None and parsed.config_mid is not None
        return _pack_j1850_early_ori(parsed.ori_header, parsed.config_low, parsed.config_mid, new_cal)
    return new_cal


def _repair_cal(parsed: ParsedImage, cal_buf: bytearray) -> None:
    for blk in parsed.blocks:
        if blk.read_only:
            comp = _compute_block_cs(
                bytes(cal_buf),
                blk.cal_offset,
                blk.length,
                sum_start=blk.cs_sum_start,
                negated=blk.cs_negated,
            )
            stored = struct.unpack_from(">H", cal_buf, blk.cal_offset + blk.cs_offset)[0]
            if stored != comp:
                raise HarleyDelphiError(
                    f"refusing to repair read-only {blk.name} ({blk.device_start:#x}..{blk.device_end:#x}); "
                    f"stored 0x{stored:04X} != computed 0x{comp:04X}"
                )
    # Repair BLK2 first, then BLK1 (BLK1 skips BLK2 anyway).
    for blk in sorted(parsed.blocks, key=lambda b: (b.block_id != 2, b.cal_offset)):
        if blk.read_only:
            continue
        comp = _compute_block_cs(
            bytes(cal_buf),
            blk.cal_offset,
            blk.length,
            excluded=blk.excluded_range,
            sum_start=blk.cs_sum_start,
            negated=blk.cs_negated,
        )
        struct.pack_into(">H", cal_buf, blk.cal_offset + blk.cs_offset, comp)


def checksum_record(raw: bytes | bytearray | memoryview) -> dict[str, Any] | None:
    """Return an ``ecu_image_checksums`` verifier record, or ``None`` if unmatched."""
    parsed = _try_parse(raw)
    if parsed is None:
        return None
    blk2 = next(b for b in parsed.blocks if b.block_id == 2)
    ro_ok = all(b.ok for b in parsed.blocks if b.read_only)
    return {
        "algorithm": "harley_delphi",
        "format": parsed.fmt,
        "bus": parsed.bus,
        "cal_version": parsed.cal_version,
        "cal_id": parsed.cal_id,
        "block_version_match": parsed.block_version_match,
        "checksum_offset": blk2.file_offset,
        "checksum_spans": [(b.file_offset, 2) for b in parsed.blocks],
        "stored": blk2.stored,
        "computed": blk2.computed,
        "read_only_blocks_ok": ro_ok,
        "blocks": [b.as_dict() for b in parsed.blocks],
        "ok": all(b.ok for b in parsed.blocks),
    }


def repair_checksum(raw: bytes | bytearray | memoryview) -> bytes:
    """Recompute editable ``BLK2`` (and ``BLK1``) block checksums.

    Uses two's-complement ``u16be`` byte sum at ``+0`` for CAN/2005+ J1850 and
    positive ``u16be`` byte sum ``sum(bytes[3:]) & 0xFFFF`` at ``+1`` for early
    J1850 MC68HC912 flash. Refuses read-only ``BLK0``/``BLK6`` and unrecognised
    inputs.
    """
    parsed = parse_image(raw)
    cal_buf = bytearray(parsed.cal)
    _repair_cal(parsed, cal_buf)
    return _repack(parsed, bytes(cal_buf))


def _file_offset_to_cal(parsed: ParsedImage, pos: int) -> int | None:
    """Map an input-file byte offset to its ``cal`` offset, or ``None`` if wrapper/config."""
    if not parsed.is_container:
        return pos if 0 <= pos < len(parsed.cal) else None
    if parsed.fmt == "centurion-j1850-ori":
        start = ORI_HEADER_SIZE + J1850_CONFIG_LOW_SIZE
        return (pos - start) if start <= pos < parsed.size else None
    if parsed.fmt == "centurion-j1850-early-ori":
        start = ORI_HEADER_SIZE + J1850_EARLY_PREFIX_SIZE
        end = start + J1850_EARLY_FLASH_SIZE
        return (pos - start) if start <= pos < end else None
    if parsed.fmt == "centurion-can-ori":
        start = ORI_HEADER_SIZE + CAN_CAL_PAGE_OFFSET
        if not (start <= pos < parsed.size):
            return None
        page, in_page = divmod(pos - start, CAN_PAGE_STRIDE)
        if in_page >= CAN_PAGE_DATA_SIZE or page >= CAN_CAL_PAGES:
            return None
        return page * CAN_PAGE_DATA_SIZE + in_page
    return None


def diff_is_repairable(original: bytes, candidate: bytes) -> bool:
    """Return True iff every diff byte sits inside a repairable block payload."""
    if len(original) != len(candidate):
        return False
    parsed = _try_parse(original)
    if parsed is None:
        return False
    editable_blocks = [b for b in parsed.blocks if not b.read_only]
    for pos, (a, b) in enumerate(zip(original, candidate)):
        if a == b:
            continue
        cal_off = _file_offset_to_cal(parsed, pos)
        if cal_off is None:
            return False
        allowed = False
        for blk in editable_blocks:
            body_lo = blk.cal_offset + blk.header_size
            body_hi = (
                blk.editable_end
                if blk.editable_end is not None
                else blk.cal_offset + blk.length - (1 if blk.has_tail_sentinel else 0)
            )
            if body_lo <= cal_off < body_hi:
                if blk.excluded_range is not None:
                    ex_s, ex_e = blk.excluded_range
                    if ex_s <= cal_off < ex_e:
                        continue
                allowed = True
                break
        if not allowed:
            return False
    return True


def _is_non_decreasing(vals: tuple[int, ...]) -> bool:
    return all(vals[i] <= vals[i + 1] for i in range(len(vals) - 1))


def _read_axis(b2: bytes, offset: int, count: int, elem_bytes: int) -> tuple[int, ...]:
    fmt = f">{count}B" if elem_bytes == 1 else f">{count}H"
    return struct.unpack_from(fmt, b2, offset)


def _validate_profile(b2: bytes, prof: CalProfile) -> list[str]:
    errs: list[str] = []
    exp_len = prof.expected_blk2_length
    if len(b2) != exp_len:
        return [f"BLK2 size {len(b2)} != {exp_len}"]
    for spec in prof.maps:
        if spec.z_offset + spec.byte_size > exp_len - 1:
            errs.append(f"{spec.name}: data overflows BLK2")
            continue
        if spec.x_offset is not None:
            if spec.x_offset + spec.cols * spec.x_elem_bytes > exp_len - 1:
                errs.append(f"{spec.name}: X axis overflows BLK2")
                continue
            xs = _read_axis(b2, spec.x_offset, spec.cols, spec.x_elem_bytes)
            if not _is_non_decreasing(xs) or xs[0] == xs[-1]:
                errs.append(f"{spec.name}: X axis at +0x{spec.x_offset:04X} not monotonic")
            if spec.x_kind == "map_q8":
                if not (5 <= xs[0] / 256.0 <= 40 and 80 <= xs[-1] / 256.0 <= 120):
                    errs.append(f"{spec.name}: MAP X axis range out of bounds")
            elif spec.x_kind == "tps_q8":
                if not (0 <= xs[0] / 256.0 <= 15 and 80 <= xs[-1] / 256.0 <= 105):
                    errs.append(f"{spec.name}: TPS X axis range out of bounds")
            elif spec.x_kind == "map_j1850":
                if not (0 <= xs[0] <= 80 and 200 <= xs[-1] <= 255):
                    errs.append(f"{spec.name}: J1850 MAP X axis range ({xs[0]}..{xs[-1]}) out of bounds")
            elif spec.x_kind == "tps_j1850":
                if not (0 <= xs[0] <= 33 and 176 <= xs[-1] <= 255):
                    errs.append(f"{spec.name}: J1850 TPS X axis range ({xs[0]}..{xs[-1]}) out of bounds")
            elif spec.x_kind == "rpm_table_x":
                if not (xs[0] == 0 and 100 <= xs[-1] <= 4096):
                    errs.append(f"{spec.name}: RPM limit X axis range out of bounds")
        if spec.y_offset is not None:
            if spec.y_offset + spec.rows * 2 > exp_len - 1:
                errs.append(f"{spec.name}: Y axis overflows BLK2")
                continue
            ys = struct.unpack_from(f">{spec.rows}H", b2, spec.y_offset)
            if not _is_non_decreasing(ys) or ys[0] == ys[-1]:
                errs.append(f"{spec.name}: Y axis at +0x{spec.y_offset:04X} not monotonic")
            if not (400 <= ys[0] <= 1500 and 5000 <= ys[-1] <= prof.max_y_rpm):
                errs.append(f"{spec.name}: RPM Y axis range ({ys[0]}..{ys[-1]}) out of bounds")
        if spec.category == "rpm_limit":
            vals = struct.unpack_from(f">{spec.cells}H", b2, spec.z_offset)
            if any(not (RPM_LIMIT_MIN <= v <= RPM_LIMIT_MAX) for v in vals):
                errs.append(f"{spec.name}: RPM values {vals} outside {RPM_LIMIT_MIN}..{RPM_LIMIT_MAX}")
            if spec.x_labels == ("cut", "resume") and vals[0] < vals[1]:
                errs.append(f"{spec.name}: cut RPM {vals[0]} < resume RPM {vals[1]}")
    if prof.rpm_pre_desc is not None:
        p_off, p_cnt = prof.rpm_pre_desc
        if p_off + p_cnt * 2 > exp_len - 1:
            errs.append(f"pre-rev-limit anchor at +0x{p_off:04X} overflows BLK2")
        else:
            p_vals = struct.unpack_from(f">{p_cnt}H", b2, p_off)
            if not all(p_vals[i] > p_vals[i + 1] for i in range(p_cnt - 1)):
                errs.append(f"pre-rev-limit anchor at +0x{p_off:04X} not strictly decreasing")
    if prof.rpm_hyst_offset is not None:
        h_off = prof.rpm_hyst_offset
        if h_off + 4 > exp_len - 1:
            errs.append(f"RPM hysteresis anchor at +0x{h_off:04X} overflows BLK2")
        else:
            h0, h1 = struct.unpack_from(">HH", b2, h_off)
            if not (10 <= h0 <= 1000 and 10 <= h1 <= 1000):
                errs.append(f"RPM hysteresis at +0x{h_off:04X} ({h0}, {h1}) outside 10..1000")
    for d_off, zp, ny, yp, nx, xp in prof.early_descriptors:
        if d_off + 8 > exp_len:
            errs.append(f"CPU12 descriptor at +0x{d_off:04X} overflows flash")
        elif struct.unpack_from(">HBHBH", b2, d_off) != (zp, ny, yp, nx, xp):
            errs.append(
                f"CPU12 descriptor mismatch at +0x{d_off:04X} "
                f"(expected z=0x{zp:04X} {ny}x{nx} y=0x{yp:04X} x=0x{xp:04X})"
            )
    for b_off, expected in prof.early_byte_anchors:
        if b_off >= exp_len or b2[b_off] != expected:
            errs.append(f"load-selector byte at +0x{b_off:04X} != 0x{expected:02X}")
    if prof.early_zero_words is not None:
        z_off, z_cnt = prof.early_zero_words
        if z_off + z_cnt * 2 > exp_len or any(
            v != 0 for v in struct.unpack_from(f">{z_cnt}H", b2, z_off)
        ):
            errs.append(f"expected {z_cnt} zero words at +0x{z_off:04X}")
    if prof.early_marker is not None:
        m_off, m_val = prof.early_marker
        if m_off + 2 > exp_len or struct.unpack_from(">H", b2, m_off)[0] != m_val:
            errs.append(f"marker at +0x{m_off:04X} != 0x{m_val:04X}")
    return errs


@dataclass(frozen=True)
class VerificationReport:
    ok: bool
    size: int
    sha256: str
    fmt: str | None
    bus: str | None
    is_container: bool
    is_standalone_tune: bool
    cal_sha256: str | None
    cal_version: int | None
    cal_id: str | None
    block_version_match: bool
    checksum_ok: bool
    read_only_blocks_ok: bool
    repairable: bool
    editable: bool
    layout_ok: bool
    profile: CalProfile | None
    blocks: tuple[BlockInfo, ...]
    blocked_reason: str | None
    layout_errors: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "size": self.size,
            "sha256": self.sha256,
            "format": self.fmt,
            "bus": self.bus,
            "is_container": self.is_container,
            "is_standalone_tune": self.is_standalone_tune,
            "cal_sha256": self.cal_sha256,
            "cal_version": self.cal_version,
            "cal_id": self.cal_id,
            "block_version_match": self.block_version_match,
            "profile_label": self.profile.label if self.profile else None,
            "model_hint": self.profile.model_hint if self.profile else None,
            "checksum_ok": self.checksum_ok,
            "read_only_blocks_ok": self.read_only_blocks_ok,
            "repairable": self.repairable,
            "editable": self.editable,
            "layout_ok": self.layout_ok,
            "blocks": [b.as_dict() for b in self.blocks],
            "blocked_reason": self.blocked_reason,
            "layout_errors": list(self.layout_errors),
        }


def verify_image(raw: bytes | bytearray | memoryview) -> VerificationReport:
    """Verify structure, per-block checksums, and (if registered) map layout."""
    data = bytes(raw)
    sha = hashlib.sha256(data).hexdigest()
    try:
        parsed = parse_image(data)
    except HarleyDelphiError as exc:
        return VerificationReport(
            ok=False,
            size=len(data),
            sha256=sha,
            fmt=None,
            bus=None,
            is_container=False,
            is_standalone_tune=False,
            cal_sha256=None,
            cal_version=None,
            cal_id=None,
            block_version_match=False,
            checksum_ok=False,
            read_only_blocks_ok=False,
            repairable=False,
            editable=False,
            layout_ok=False,
            profile=None,
            blocks=(),
            blocked_reason=str(exc),
            layout_errors=(),
        )

    cs_ok = all(b.ok for b in parsed.blocks)
    ro_ok = all(b.ok for b in parsed.blocks if b.read_only)
    repairable = ro_ok

    prof: CalProfile | None = None
    layout_errors: list[str] = []
    layout_ok = False
    editable = False
    blocked: str | None = None

    is_early = parsed.fmt in J1850_EARLY_FORMATS
    registry = CAN_PROFILES if parsed.bus == "can" else J1850_PROFILES if parsed.bus == "j1850" else {}
    cand_prof = registry.get(parsed.cal_version)
    if cand_prof is not None and cand_prof.is_early_j1850 == is_early:
        prof = cand_prof
        b2 = parsed.cal[parsed.blk2_offset : parsed.blk2_offset + parsed.blk2_length]
        layout_errors = _validate_profile(b2, prof)
        if not parsed.block_version_match:
            layout_errors.append("BLK1 and BLK2 cal_version mismatch")
        layout_ok = not layout_errors
        editable = layout_ok and ro_ok
        if not layout_ok:
            blocked = f"layout check failed: {'; '.join(layout_errors)}"
    else:
        bus_desc = "early J1850" if is_early else parsed.bus.upper()
        blocked = (
            f"checksum-only for {bus_desc} cal_version={parsed.cal_version} "
            "(map editing is limited to verified CAN cal_version 617/621 and "
            "J1850 cal_version 9/105/127/141)"
        )

    if not ro_ok:
        bad_ro = ", ".join(b.name for b in parsed.blocks if b.read_only and not b.ok)
        blocked = f"read-only block checksum failed ({bad_ro}); refusing repair/edit"
        editable = False

    return VerificationReport(
        ok=cs_ok,
        size=parsed.size,
        sha256=parsed.sha256,
        fmt=parsed.fmt,
        bus=parsed.bus,
        is_container=parsed.is_container,
        is_standalone_tune=parsed.is_standalone_tune,
        cal_sha256=parsed.cal_sha256,
        cal_version=parsed.cal_version,
        cal_id=parsed.cal_id,
        block_version_match=parsed.block_version_match,
        checksum_ok=cs_ok,
        read_only_blocks_ok=ro_ok,
        repairable=repairable,
        editable=editable,
        layout_ok=layout_ok,
        profile=prof,
        blocks=parsed.blocks,
        blocked_reason=blocked if not editable else None,
        layout_errors=tuple(layout_errors),
    )


def _read_elem(buf: bytes | bytearray, off: int, elem_bytes: int) -> int:
    return buf[off] if elem_bytes == 1 else struct.unpack_from(">H", buf, off)[0]


def _write_elem(buf: bytearray, off: int, elem_bytes: int, val: int) -> None:
    if elem_bytes == 1:
        buf[off] = val
    else:
        struct.pack_into(">H", buf, off, val)


def _scale_axis(raw_vals: tuple[int, ...], eq: str, dec: int) -> list[float | int]:
    if eq == "X / 256.0":
        return [round(v / 256.0, dec) for v in raw_vals]
    return list(raw_vals)


def _scale_z(raw_val: int, eq: str) -> float | int:
    if eq == "X * 0.5":
        return round(raw_val * 0.5, 1)
    return raw_val


def _summarize_map(b2: bytes, spec: MapSpec, *, include_grid: bool) -> dict[str, Any]:
    raw_vals = [
        _read_elem(b2, spec.z_offset + i * spec.elem_bytes, spec.elem_bytes)
        for i in range(spec.cells)
    ]
    entry: dict[str, Any] = {
        "name": spec.name,
        "category": spec.category,
        "rows": spec.rows,
        "cols": spec.cols,
        "elem_bytes": spec.elem_bytes,
        "blk2_offset": f"0x{spec.z_offset:04X}",
        "unit": spec.z_unit,
        "equation": spec.z_eq,
        "min_raw": min(raw_vals),
        "max_raw": max(raw_vals),
        "min_value": _scale_z(min(raw_vals), spec.z_eq),
        "max_value": _scale_z(max(raw_vals), spec.z_eq),
        "note": spec.note,
    }
    if spec.x_offset is not None:
        xr = _read_axis(b2, spec.x_offset, spec.cols, spec.x_elem_bytes)
        entry["x_axis"] = {"unit": spec.x_unit, "values": _scale_axis(xr, spec.x_eq, spec.x_dec)}
    elif spec.x_labels is not None:
        entry["x_axis"] = {"unit": spec.x_unit, "labels": list(spec.x_labels)}
    if spec.y_offset is not None:
        yr = struct.unpack_from(f">{spec.rows}H", b2, spec.y_offset)
        entry["y_axis"] = {"unit": spec.y_unit, "values": list(yr)}
    elif spec.y_labels is not None:
        entry["y_axis"] = {"unit": spec.y_unit, "labels": list(spec.y_labels)}
    if include_grid:
        entry["raw_grid"] = [
            raw_vals[r * spec.cols : (r + 1) * spec.cols] for r in range(spec.rows)
        ]
        if spec.z_eq != "X":
            entry["value_grid"] = [
                [_scale_z(v, spec.z_eq) for v in raw_vals[r * spec.cols : (r + 1) * spec.cols]]
                for r in range(spec.rows)
            ]
    return entry


def inspect_image(
    raw: bytes | bytearray | memoryview,
    path: str | None = None,
    *,
    map_name: str | None = None,
) -> dict[str, Any]:
    """Read-only inspection summary (never exposes VIN, header text, or config bytes)."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.fmt is None:
        raise HarleyDelphiError(rep.blocked_reason or "unrecognised image")
    parsed = parse_image(data)
    maps_out: list[dict[str, Any]] = []
    if rep.profile is not None and rep.layout_ok:
        if map_name is not None and map_name not in rep.profile.map_by_name:
            raise HarleyDelphiError(
                f"unknown map {map_name!r}; available: {sorted(rep.profile.map_by_name)}"
            )
        b2 = parsed.cal[parsed.blk2_offset : parsed.blk2_offset + parsed.blk2_length]
        for spec in rep.profile.maps:
            maps_out.append(_summarize_map(b2, spec, include_grid=(map_name == spec.name)))
    elif map_name is not None:
        raise HarleyDelphiError(
            f"cannot inspect map {map_name!r}: {rep.blocked_reason or 'no map profile'}"
        )

    out: dict[str, Any] = {
        "writes_file": False,
        "path": path,
        "verification": rep.as_dict(),
        "opaque_regions_preserved": parsed.is_container,
        "vin_not_read": True,
        "map_count": len(maps_out),
        "maps": maps_out,
        "flash_ready": False,
        "hardware_tested": False,
        "upstream_source": UPSTREAM_SOURCE,
    }
    return out


def extract_raw_calibration(raw: bytes | bytearray | memoryview) -> tuple[ParsedImage, bytes]:
    """Unpack the raw calibration bytes from a Centurion ``.ori`` (or return raw dump).

    Strips the ``0x170`` Centurion header (including VIN slot), ``config_low``,
    ``config_mid``, and CAN page-framing separators.
    """
    parsed = parse_image(raw)
    if not parsed.is_container:
        raise HarleyDelphiError(
            f"input is already a raw {parsed.fmt} dump ({parsed.size} bytes), not a Centurion .ori"
        )
    return parsed, parsed.cal


@dataclass(frozen=True)
class BuildResult:
    output_bytes: bytes
    source_sha256: str
    output_sha256: str
    fmt: str
    bus: str
    cal_version: int
    cal_id: str
    byte_identical_to_source: bool
    changed_cells: int
    changed_file_bytes: int
    blocks_before: tuple[dict[str, Any], ...]
    blocks_after: tuple[dict[str, Any], ...]
    edits_applied: int
    container_opaque_preserved: bool

    def metadata_dict(self) -> dict[str, Any]:
        return {
            "source_sha256": self.source_sha256,
            "output_sha256": self.output_sha256,
            "format": self.fmt,
            "bus": self.bus,
            "cal_version": self.cal_version,
            "cal_id": self.cal_id,
            "byte_identical_to_source": self.byte_identical_to_source,
            "changed_cells": self.changed_cells,
            "changed_file_bytes": self.changed_file_bytes,
            "edits_applied": self.edits_applied,
            "container_opaque_preserved": self.container_opaque_preserved,
            "blocks_before": list(self.blocks_before),
            "blocks_after": list(self.blocks_after),
            "vin_not_read": True,
            "flash_ready": False,
            "hardware_tested": False,
            "upstream_source": UPSTREAM_SOURCE,
        }


def _require_int(val: Any, label: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise HarleyDelphiError(f"{label} must be an integer")
    return val


def _require_num(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise HarleyDelphiError(f"{label} must be a finite number")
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
    """Apply bounded edits to ``BLK2`` and recompute block checksums."""
    if not isinstance(edits, list):
        raise HarleyDelphiError("edits must be a JSON list")
    data = bytes(raw)
    src_sha = hashlib.sha256(data).hexdigest()
    if expected_source_sha256 is not None:
        if not isinstance(expected_source_sha256, str) or src_sha != expected_source_sha256.strip():
            raise HarleyDelphiError(
                f"source SHA-256 mismatch: expected {expected_source_sha256!r}, got {src_sha}"
            )

    rep = verify_image(data)
    if rep.fmt is None:
        raise HarleyDelphiError(rep.blocked_reason or "unrecognised image")
    if not rep.repairable:
        raise HarleyDelphiError(rep.blocked_reason or "image is not repairable")
    if not rep.checksum_ok and not allow_checksum_repair:
        raise HarleyDelphiError(
            "source checksum is invalid; pass allow_checksum_repair=true to repair it"
        )
    if edits and (rep.profile is None or not rep.editable):
        raise HarleyDelphiError(
            f"editing refused: {rep.blocked_reason or 'unregistered or invalid map layout'}"
        )

    parsed = parse_image(data)
    cal_buf = bytearray(parsed.cal)
    b2_off = parsed.blk2_offset
    touched: set[int] = set()
    changed_cells = 0

    def _claim(off: int, length: int, label: str) -> None:
        span = set(range(off, off + length))
        if span & touched:
            raise HarleyDelphiError(f"overlapping edit touching {label} at BLK2+0x{off - b2_off:04X}")
        touched.update(span)

    by_name = rep.profile.map_by_name if rep.profile is not None else {}

    for idx, ed in enumerate(edits):
        if not isinstance(ed, dict):
            raise HarleyDelphiError(f"edit[{idx}] must be a JSON object")
        kind = ed.get("kind")

        if kind == "cell":
            extra = set(ed) - {"kind", "map", "row", "col", "raw"}
            if extra:
                raise HarleyDelphiError(f"edit[{idx}] unknown cell fields: {sorted(extra)}")
            mname = ed.get("map")
            if not isinstance(mname, str) or mname not in by_name:
                raise HarleyDelphiError(f"edit[{idx}] unknown map {mname!r}")
            spec = by_name[mname]
            row = _require_int(ed.get("row"), f"edit[{idx}].row")
            col = _require_int(ed.get("col"), f"edit[{idx}].col")
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            if not (0 <= row < spec.rows and 0 <= col < spec.cols):
                raise HarleyDelphiError(f"edit[{idx}] ({row},{col}) outside {spec.rows}x{spec.cols}")
            hi = (1 << (spec.elem_bytes * 8)) - 1
            if not (0 <= new_raw <= hi):
                raise HarleyDelphiError(f"edit[{idx}].raw {new_raw} outside 0..{hi}")
            off = b2_off + spec.z_offset + (row * spec.cols + col) * spec.elem_bytes
            old_raw = _read_elem(cal_buf, off, spec.elem_bytes)
            if spec.category == "spark":
                if abs(new_raw - old_raw) > SPARK_DELTA_MAX_RAW:
                    raise HarleyDelphiError(
                        f"edit[{idx}] spark delta {new_raw - old_raw:+d} exceeds +-{SPARK_DELTA_MAX_RAW}"
                    )
            elif spec.category == "rpm_limit":
                if not (RPM_LIMIT_MIN <= new_raw <= RPM_LIMIT_MAX):
                    raise HarleyDelphiError(
                        f"edit[{idx}] RPM {new_raw} outside {RPM_LIMIT_MIN}..{RPM_LIMIT_MAX}"
                    )
                if abs(new_raw - old_raw) > RPM_LIMIT_DELTA_MAX:
                    raise HarleyDelphiError(
                        f"edit[{idx}] RPM delta {new_raw - old_raw:+d} exceeds +-{RPM_LIMIT_DELTA_MAX}"
                    )
            else:
                margin = max(
                    int(math.ceil(abs(old_raw) * SCALE_PCT_MAX / 100.0)),
                    CELL_SMALL_ABS_MARGIN,
                )
                if abs(new_raw - old_raw) > margin:
                    raise HarleyDelphiError(
                        f"edit[{idx}] delta {new_raw - old_raw:+d} exceeds +-{margin} "
                        f"(+-{SCALE_PCT_MAX:.0f}% / min +-{CELL_SMALL_ABS_MARGIN})"
                    )
            _claim(off, spec.elem_bytes, f"{spec.name}[{row},{col}]")
            if new_raw != old_raw:
                _write_elem(cal_buf, off, spec.elem_bytes, new_raw)
                changed_cells += 1

        elif kind == "scale":
            extra = set(ed) - {"kind", "map", "pct"}
            if extra:
                raise HarleyDelphiError(f"edit[{idx}] unknown scale fields: {sorted(extra)}")
            mname = ed.get("map")
            if not isinstance(mname, str) or mname not in by_name:
                raise HarleyDelphiError(f"edit[{idx}] unknown map {mname!r}")
            spec = by_name[mname]
            if spec.category not in ("ve", "lambda"):
                raise HarleyDelphiError(
                    f"edit[{idx}] kind='scale' is only allowed on VE/lambda maps, not {spec.category!r}"
                )
            pct = _require_num(ed.get("pct"), f"edit[{idx}].pct")
            if not (-SCALE_PCT_MAX <= pct <= SCALE_PCT_MAX):
                raise HarleyDelphiError(f"edit[{idx}].pct {pct} outside +-{SCALE_PCT_MAX:.0f}%")
            base = b2_off + spec.z_offset
            _claim(base, spec.byte_size, spec.name)
            factor = 1.0 + pct / 100.0
            for i in range(spec.cells):
                off = base + i
                old_raw = cal_buf[off]
                new_raw = max(0, min(255, _round_half_away(old_raw * factor)))
                if new_raw != old_raw:
                    cal_buf[off] = new_raw
                    changed_cells += 1

        elif kind == "offset":
            extra = set(ed) - {"kind", "map", "delta_raw"}
            if extra:
                raise HarleyDelphiError(f"edit[{idx}] unknown offset fields: {sorted(extra)}")
            mname = ed.get("map")
            if not isinstance(mname, str) or mname not in by_name:
                raise HarleyDelphiError(f"edit[{idx}] unknown map {mname!r}")
            spec = by_name[mname]
            if spec.category != "spark":
                raise HarleyDelphiError(
                    f"edit[{idx}] kind='offset' is only allowed on spark maps, not {spec.category!r}"
                )
            delta = _require_int(ed.get("delta_raw"), f"edit[{idx}].delta_raw")
            if not (-SPARK_DELTA_MAX_RAW <= delta <= SPARK_DELTA_MAX_RAW):
                raise HarleyDelphiError(
                    f"edit[{idx}].delta_raw {delta} exceeds +-{SPARK_DELTA_MAX_RAW}"
                )
            base = b2_off + spec.z_offset
            _claim(base, spec.byte_size, spec.name)
            for i in range(spec.cells):
                off = base + i
                old_raw = cal_buf[off]
                new_raw = max(0, min(255, old_raw + delta))
                if new_raw != old_raw:
                    cal_buf[off] = new_raw
                    changed_cells += 1

        elif kind in ("set_all", "set_scalar"):
            extra = set(ed) - {"kind", "map", "rpm"}
            if extra:
                raise HarleyDelphiError(f"edit[{idx}] unknown {kind} fields: {sorted(extra)}")
            expected_map = "rpm_limit_table" if kind == "set_all" else "rpm_limit_secondary"
            if expected_map not in by_name:
                raise HarleyDelphiError(
                    f"edit[{idx}] {kind} is not supported on this profile (no {expected_map!r} map)"
                )
            mname = ed.get("map", expected_map)
            if mname != expected_map:
                raise HarleyDelphiError(f"edit[{idx}] {kind} requires map={expected_map!r}")
            spec = by_name[mname]
            rpm = _require_int(ed.get("rpm"), f"edit[{idx}].rpm")
            if not (RPM_LIMIT_MIN <= rpm <= RPM_LIMIT_MAX):
                raise HarleyDelphiError(
                    f"edit[{idx}] rpm {rpm} outside {RPM_LIMIT_MIN}..{RPM_LIMIT_MAX}"
                )
            base = b2_off + spec.z_offset
            for i in range(spec.cells):
                old_rpm = struct.unpack_from(">H", cal_buf, base + i * 2)[0]
                if abs(rpm - old_rpm) > RPM_LIMIT_DELTA_MAX:
                    raise HarleyDelphiError(
                        f"edit[{idx}] {spec.name}[{i}] delta {rpm - old_rpm:+d} "
                        f"exceeds +-{RPM_LIMIT_DELTA_MAX} RPM (current {old_rpm})"
                    )
            _claim(base, spec.byte_size, spec.name)
            for i in range(spec.cells):
                off = base + i * 2
                old_rpm = struct.unpack_from(">H", cal_buf, off)[0]
                if rpm != old_rpm:
                    struct.pack_into(">H", cal_buf, off, rpm)
                    changed_cells += 1

        else:
            raise HarleyDelphiError(
                f"edit[{idx}] unsupported kind {kind!r}; "
                "expected cell, scale, offset, set_all, or set_scalar"
            )

    if rep.profile is not None:
        for spec in rep.profile.maps:
            if spec.category == "rpm_limit" and spec.x_labels == ("cut", "resume"):
                cut_v, res_v = struct.unpack_from(">HH", cal_buf, b2_off + spec.z_offset)
                if cut_v < res_v:
                    raise HarleyDelphiError(
                        f"{spec.name}: post-edit cut RPM ({cut_v}) must be >= resume RPM ({res_v})"
                    )

    _repair_cal(parsed, cal_buf)
    new_cal = bytes(cal_buf)

    # Assert strictly bounded diff inside calibration (only claimed cells + editable block checksums).
    allowed_cal = set(touched)
    for blk in parsed.blocks:
        if not blk.read_only:
            cs_pos = blk.cal_offset + blk.cs_offset
            allowed_cal.update((cs_pos, cs_pos + 1))
    stray = [i for i, (a, b) in enumerate(zip(parsed.cal, new_cal)) if a != b and i not in allowed_cal]
    if stray:
        raise HarleyDelphiError(f"internal invariant failure: unexpected cal diff at 0x{stray[0]:05X}")

    out_bytes = _repack(parsed, new_cal)
    after_rep = verify_image(out_bytes)
    if not after_rep.checksum_ok:
        raise HarleyDelphiError("internal invariant failure: repaired image failed checksum verification")
    if parsed.is_container:
        after_parsed = parse_image(out_bytes)
        if (
            after_parsed.ori_header != parsed.ori_header
            or after_parsed.config_low != parsed.config_low
            or after_parsed.config_mid != parsed.config_mid
        ):
            raise HarleyDelphiError("internal invariant failure: opaque container bytes changed")

    out_sha = hashlib.sha256(out_bytes).hexdigest()
    changed_file_bytes = sum(1 for a, b in zip(data, out_bytes) if a != b)
    return BuildResult(
        output_bytes=out_bytes,
        source_sha256=src_sha,
        output_sha256=out_sha,
        fmt=parsed.fmt,
        bus=parsed.bus,
        cal_version=parsed.cal_version,
        cal_id=parsed.cal_id,
        byte_identical_to_source=(out_bytes == data),
        changed_cells=changed_cells,
        changed_file_bytes=changed_file_bytes,
        blocks_before=tuple(b.as_dict() for b in parsed.blocks),
        blocks_after=tuple(b.as_dict() for b in after_rep.blocks),
        edits_applied=len(edits),
        container_opaque_preserved=parsed.is_container,
    )


def _xdf_embedded_axis_be(
    axis_id: str,
    addr: int,
    count: int,
    unit: str,
    equation: str,
    dec: int,
    elem_bytes: int = 2,
) -> str:
    return "\n".join(
        (
            f'    <XDFAXIS id="{axis_id}" uniqueid="0x0">',
            f'      <EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x{addr:X}" '
            f'mmedelementsizebits="{elem_bytes * 8}" mmedcolcount="{count}" '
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
) -> str:
    """Emit a TunerPro 1.60 ``.xdf`` for a verified CAN or J1850 calibration or tune."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HarleyDelphiError(f"XDF export refused: {rep.blocked_reason}")
    parsed = parse_image(data)
    prof = rep.profile
    blk2_base = parsed.blk2_offset
    region_size = len(parsed.cal)
    bus_label = parsed.bus.upper()
    ro_block = "BLK6" if parsed.bus == "j1850" else "BLK0"
    is_early = parsed.fmt in J1850_EARLY_FORMATS
    if is_early:
        target_note = (
            "Targets the unpacked raw 32 KiB MC68HC912 flash bank 0x8000..0xFFFF "
            "(run extract-raw first to strip the Centurion header and EEPROM/VIN prefix; "
            "do NOT load a Centurion .ori directly into TunerPro)."
            if parsed.is_container
            else "Targets the raw 32 KiB early J1850 MC68HC912 flash bank (0x8000..0xFFFF)."
        )
        cs_note = (
            "Recompute BLK2 positive u16be checksum at 0x0001 "
            "(u16be(bytes[1:3]) == sum(bytes[3:]) & 0xFFFF) via harley_delphi after editing; "
            "code/vectors [0x1600, 0x8000) are read-only."
        )
    elif parsed.bus == "j1850":
        target_note = (
            "Targets the unpacked raw 64 KiB calibration (run extract-raw first; "
            "do NOT load a Centurion .ori directly into TunerPro)."
            if parsed.is_container
            else (
                f"Targets the raw {region_size // 1024} KiB BLK2 tune dump "
                f"(0xF8000..0x{J1850_BLK2_START + region_size - 1:X})."
                if parsed.is_standalone_tune
                else "Targets the raw 64 KiB calibration dump (0xF0000..0xFFFFF)."
            )
        )
        cs_note = (
            "Recompute BLK2 u16be checksum ((stored + sum(bytes[2:])) & 0xFFFF == 0) "
            f"via harley_delphi after editing; BLK1 skips BLK2; {ro_block} is read-only."
        )
    else:
        target_note = (
            "Targets the unpacked raw 160 KiB calibration (run extract-raw first; "
            "do NOT load a Centurion .ori directly into TunerPro)."
            if parsed.is_container
            else (
                "Targets the raw 16 KiB BLK2 tune dump (0x7F4000..0x7F7FFF)."
                if parsed.is_standalone_tune
                else "Targets the raw 160 KiB calibration dump (0x7D8000..0x7FFFFF)."
            )
        )
        cs_note = (
            "Recompute BLK2 u16be checksum ((stored + sum(bytes[2:])) & 0xFFFF == 0) "
            f"via harley_delphi after editing; BLK1 skips BLK2; {ro_block} is read-only."
        )
    hdr_title = title or f"Harley Delphi {bus_label} {prof.cal_version} - {parsed.cal_id}"
    desc = (
        f"Generated offline for {prof.label} (cal_id {parsed.cal_id}, "
        f"cal SHA-256 {parsed.cal_sha256[:16]}). {target_note} "
        f"Big-endian (lsbfirst=0). {cs_note} Offline only; hardware_tested=false."
    )
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<XDFFORMAT version="1.60">',
        "  <XDFHEADER>",
        "    <flags>0x1</flags>",
        "    <fileversion>1.0</fileversion>",
        f"    <deftitle>{_xml_escape(hdr_title)}</deftitle>",
        f"    <description>{_xml_escape(desc)}</description>",
        f"    <author>GuzziOnBoard (clean-room Harley Delphi {bus_label} export)</author>",
        '    <BASEOFFSET offset="0" subtract="0" />',
        '    <DEFAULTS datasizeinbits="8" sigdigits="2" outputtype="1" '
        'signed="0" lsbfirst="0" float="0" />',
        f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{region_size:X}" '
        'regioncolor="0x0" regionflags="0x0" name="Calibration" '
        f'desc="Harley Delphi {bus_label} ({region_size // 1024} KiB raw)" />',
        "  </XDFHEADER>",
    ]
    uid = 0xA00
    for spec in prof.maps:
        uid += 1
        bits = spec.elem_bytes * 8
        # TunerPro 1.60 / maps.Embedded treat a positive major stride on a 1xN
        # row vector (with minor=0) as the per-element stride; emit 0 for 1xN
        # vectors so contiguous packed elements use size_bits.
        stride = 0 if spec.rows == 1 else spec.cols * bits
        x_xml = (
            _xdf_embedded_axis_be(
                "x",
                blk2_base + spec.x_offset,
                spec.cols,
                spec.x_unit,
                spec.x_eq,
                spec.x_dec,
                elem_bytes=spec.x_elem_bytes,
            )
            if spec.x_offset is not None
            else _xdf_label_axis("x", spec.x_labels or tuple(str(i) for i in range(spec.cols)))
        )
        y_xml = (
            _xdf_embedded_axis_be("y", blk2_base + spec.y_offset, spec.rows, spec.y_unit, "X", 0)
            if spec.y_offset is not None
            else _xdf_label_axis("y", spec.y_labels or tuple(str(i) for i in range(spec.rows)))
        )
        lines.extend(
            (
                f'  <XDFTABLE uniqueid="0x{uid:X}" flags="0x0">',
                f"    <title>{_xml_escape(spec.name)}</title>",
                f"    <description>{_xml_escape(spec.note)}</description>",
                x_xml,
                y_xml,
                '    <XDFAXIS id="z">',
                f'      <EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x{blk2_base + spec.z_offset:X}" '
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
        f"File: {info.get('path', '<memory>')} ({v['size']} bytes, format={v['format']}, sha256={v['sha256'][:16]}...)",
        f"Calibration: bus={v['bus']} cal_version={v['cal_version']} cal_id={v['cal_id']!r} cal_sha256={(v['cal_sha256'] or '')[:16]}...",
        f"Status: ok={v['ok']} checksum_ok={v['checksum_ok']} ro_ok={v['read_only_blocks_ok']} repairable={v['repairable']} editable={v['editable']}",
    ]
    if v.get("profile_label"):
        lines.append(f"Profile: {v['profile_label']} — {v.get('model_hint') or ''}")
    for blk in v.get("blocks") or ():
        ro = " [read-only]" if blk["read_only"] else ""
        ex = f" (skips {blk['excludes_nested']})" if blk["excludes_nested"] else ""
        lines.append(
            f"  {blk['name']} {blk['device_range']}{ex} "
            f"stored={blk['stored']} computed={blk['computed']} ok={blk['ok']}{ro}"
        )
    if v.get("blocked_reason"):
        lines.append(f"Note: {v['blocked_reason']}")
    if info.get("maps"):
        lines.append(f"Maps ({len(info['maps'])}):")
        for m in info["maps"]:
            lines.append(
                f"  - {m['name']} ({m['rows']}x{m['cols']} u{m['elem_bytes']*8} @BLK2+{m['blk2_offset']}) "
                f"{m['min_value']}..{m['max_value']} {m['unit']}"
            )
    return "\n".join(lines)
