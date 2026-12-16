"""Offline Honda Keihin CBR250RR MC51 (``38770-K64-*``, SH7058/SH-2A, 1 MiB) editor.

Clean-room, stdlib-only verifier, inspector, bounded calibration editor, and
TunerPro 1.60 XDF exporter for 1 MiB (``0x100000``) big-endian Renesas
SH7058 / SH-2A flash readouts of the Honda CBR250RR (MC51, 2017-2022).

Supported verified software IDs (zero binaries or upstream XDFs bundled):
  * ``38770-K64-N01`` (``K64A208`` at ``0x7FF5C``, Thailand 2017-2019, half-1 MiB,
    ``half-tail-end-8-aaaa`` checksum byte at ``0x7FFF8``, 52 editable entries).
  * ``38770-K64-N04`` (``K64A209`` at ``0x7FF5C``, Indonesia 2017-2019, half-1 MiB,
    ``half-tail-end-8-aaaa`` checksum byte at ``0x7FFF8``, 52 editable entries).
  * ``38770-K64-ND1`` (``K64J108`` at ``0xFFF5C``, Indonesia 2020-2022 SP QS,
    full 1 MiB, ``tail-end-8-aaaa`` checksum byte at ``0xFFFF8``, 54 editable entries).

Explicitly refused:
  * ``38770-K64-R02`` HRC (``K64FR04``, anomalous public dump with
    ``0x7FFF9 = 0x40`` and app sum ``0xC9 != 0``; ``verify_honda_keihin`` rejects it).
  * Any image with a non-zero bootloader byte sum (``[0x00000, 0x08000)``),
    missing/mismatched ``MIKRTH`` marker or 12-byte Keihin tail header, non-``0xFF``
    upper half on half-1 MiB builds, or checksum-bypass flag bit 7 (``0x80``) set.

Checksum architecture (verified directly in SH-2A machine code):
  * Bootloader (``0x127C..0x13BC``, identical across N01/N04/ND1): sums
    ``[0x00000, 0x08000)`` 4 bytes at a time via ``shlr8`` + ``add`` and requires
    ``sum & 0xFF == 0`` (halts with error ``0xC301`` otherwise; no bypass bit).
    Bootloader flash is strictly read-only here; repair is refused if it fails.
  * Application (``0x08D50..0x08EA0`` on N01/N04; ``0x08E3C..0x08F8C`` on ND1):
    sums ``[0x08000, 0x100000)`` and requires ``sum & 0xFF == 0``. If non-zero,
    it checks bit 7 (``0x80``) of the calibration flag byte (``0x4FEEB`` on N01,
    ``0x500E7`` on N04, ``0x6FC0B`` on ND1); this module requires bit 7 == 0 and
    never exposes or modifies it.
  * Repair delegates the single-byte checksum rewrite to
    :func:`guzzionboard.ecu_image_checksums.repair_honda_keihin` (``0x7FFF8`` or
    ``0xFFFF8``) only after verifying the bootloader sum and bypass bit.

Provenance & clean-room verification:
  * External reference dumps are pinned by SHA-256 against the MIT mirror
    ``kaivyy/ApexECUVault`` commit ``9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b``
    (upstream ``kelvinvalencio/cbr250rr-ecu-binary-definition`` declares no
    license; consulted under ``docs/EXTERNAL_MOTORCYCLE_RESEARCH.md`` standing
    policy as a secondary lead only). No proprietary bytes, upstream XDF XML,
    or K-Line/CAN flash routines are included.
  * Every axis, ROM pointer table, 20-entry TBW descriptor table, direct map
    pointer, and scalar is verified directly from SH-2 ``mov.l @(disp,PC), rN``
    instructions and pointer-table slots in the binary at load time.
  * Excludes emissions/immobilizer/sensor-defeat flags (O2 sensor/heater, AIS,
    immobilizer, front speed-sensor error disable, decel fuel cut), dead
    4-cylinder template slots (``Fuel2``/``Fuel4`` and ``IgnX[2]/[3]``), the
    mislabeled ``0x5AC2C`` axis, and the ``ND1`` ``0x6F9F4`` SOI RPM band.
  * Offline only (``flash_ready = False``, ``hardware_tested = False``).
"""
from __future__ import annotations

import hashlib
import math
import struct
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

from . import ecu_image_checksums as _cs

UPSTREAM_COMMIT = "9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b"
UPSTREAM_SOURCE = f"https://github.com/kaivyy/ApexECUVault/tree/{UPSTREAM_COMMIT}"
UPSTREAM_SECONDARY = "https://github.com/kelvinvalencio/cbr250rr-ecu-binary-definition"
UPSTREAM_LICENSE_NOTE = (
    "MIT mirror (ApexECUVault); upstream cbr250rr-ecu-binary-definition declares no "
    "license (consulted under docs/EXTERNAL_MOTORCYCLE_RESEARCH.md standing policy; "
    "every address verified directly in SH-2A machine code)"
)

FLASH_SIZE = 0x100000  # 1,048,576 bytes (SH7058 / SH-2A)
HALF_SIZE = 0x80000    # 524,288 bytes (populated flash on N01/N04)
BOOT_END = 0x8000      # 32,768 bytes (read-only bootloader)

EXPECTED_RESET_PC = 0x00001000
EXPECTED_RESET_SP = 0xFFFF1000
TAIL_HEADER_MAGIC = bytes.fromhex("000000000000010000bd00ff")
TAIL_SUFFIX = bytes.fromhex("ffffffaaaaaaaa")
BYPASS_BIT_MASK = 0x80

TPS_COUNT = 25
MAP_COUNT = 25
RPM_COUNT = 35
TBW_AXIS_COUNT = 29
SOI_ROWS = 10
SOI_COLS = 5
TBW_DESC_COUNT = 20
TBW_DESC_STRIDE = 12
TBW_EXPECTED_KEYS: tuple[int, ...] = (
    0,
    10, 11, 12,
    20, 21, 22,
    30, 31, 32,
    40, 41, 42,
    50, 51, 52,
    60, 61, 62,
    99,
)
TBW_KEY_TABLE_EXPECTED = bytes([
    0, 0, 0,
    10, 11, 12,
    20, 21, 22,
    30, 31, 32,
    40, 41, 42,
    50, 51, 52,
    60, 61, 62,
])
TBW_MODE_LABELS = {0: "Comfort", 1: "Sport", 2: "Sport+"}

# Firmware-verified ignition clamp [0, 1024] (0x1233E / 0x14B26 on N04).
IGN_MAX_RAW = 1024
TBW_MAX_RAW = 16384  # Q14 target throttle scale; stock WOT max is 13238.

# Conservative offline edit bounds (never widens beyond storage width).
SCALE_PCT_MAX = 25.0
CELL_SMALL_ABS_MARGIN = 64
IGN_DELTA_MAX = 96
SOI_DELTA_MAX = 6

REV_LIMIT_MIN_RPM = 6000
REV_LIMIT_MAX_RPM = 16000
REV_LIMIT_DELTA_MAX_RPM = 1500
REV_LIMIT_MIN_HYST_RPM = 50

SPEED_LIMIT_MIN_RAW = 1000
SPEED_LIMIT_MAX_RAW = 65535
SPEED_LIMIT_DELTA_MAX_RAW = 8192
SPEED_LIMIT_MIN_HYST_RAW = 10

MAP_CATEGORIES = frozenset({"fuel", "fuel_aux", "ign", "ign_gear_limit", "soi", "tbw"})
SCALE_CATEGORIES = frozenset({"fuel", "fuel_aux", "tbw"})
OFFSET_CATEGORIES = frozenset({"ign", "ign_gear_limit", "soi"})
PAIR_CATEGORIES = frozenset({"rev_limit_pair", "speed_limit_pair"})
SCALAR_CATEGORIES = frozenset({"rev_limit_scalar", "speed_limit_scalar"})

REFUSED_EXTERNAL_DUMPS: dict[str, str] = {
    "b3981d9613e73a3017e34cd4d5d88bf0149e158e052d05d39bf3424b1753f9f3": (
        "38770-K64-R02 (K64FR04) HRC dump: non-0xFF byte 0x40 at 0x7FFF9 and "
        "app byte sum 0xC9 != 0; refused by honda_keihin and honda_keihin_k64"
    ),
}


class HondaKeihinK64Error(ValueError):
    """Raised when a K64 image, verification gate, or edit is invalid."""


@dataclass(frozen=True)
class MapSpec:
    name: str
    category: str
    z_address: int
    rows: int
    cols: int
    elem_bytes: int
    x_kind: str | None  # "tps", "map", "tbw", or None
    y_kind: str | None  # "rpm", or None
    z_unit: str
    code_refs: tuple[int, ...] = ()
    ptr_slot: int | None = None
    tbw_key: int | None = None
    note: str = ""

    @property
    def cells(self) -> int:
        return self.rows * self.cols

    @property
    def byte_size(self) -> int:
        return self.cells * self.elem_bytes


@dataclass(frozen=True)
class PtrTableCheck:
    label: str
    base: int
    code_ref: int
    entries: tuple[int, ...]


@dataclass(frozen=True)
class CalibrationProfile:
    ecu_id: str
    part_number: str
    sw_id: str
    sw_id_raw: bytes
    model: str
    years: str
    mcu: str
    region: str
    half_populated: bool
    tail_base: int
    checksum_offset: int
    checksum_layout: str
    expected_manual_reset_pc: int
    mikrth_offset: int
    bypass_offset: int
    bypass_code_ref: int
    tps_address: int
    tps_code_ref: int
    map_address: int
    map_code_ref: int
    rpm_address: int
    rpm_code_ref: int
    tbw_axis_address: int
    tbw_axis_code_ref: int
    tbw_desc_offset: int
    tbw_desc_code_ref: int
    tbw_key_table_offset: int
    tbw_key_table_code_ref: int
    ptr_tables: tuple[PtrTableCheck, ...]
    maps: tuple[MapSpec, ...]
    reference_sha256: str
    reference_md5: str
    reference_checksum: int
    csum_loop_note: str

    @property
    def id_offset(self) -> int:
        return self.tail_base + 0x5C

    @property
    def tail_header_offset(self) -> int:
        return self.tail_base + 0x50

    @property
    def map_by_name(self) -> dict[str, MapSpec]:
        return {m.name: m for m in self.maps}


@dataclass(frozen=True)
class VerificationReport:
    ok: bool
    layout_ok: bool
    checksum_ok: bool
    boot_ok: bool
    app_ok: bool
    bypass_ok: bool
    repairable: bool
    editable: bool
    size: int
    sha256: str
    ecu_id: str | None
    sw_id: str | None
    checksum_offset: int | None
    checksum_layout: str | None
    stored_checksum: int | None
    boot_sum: int | None
    app_sum: int | None
    profile: CalibrationProfile | None
    errors: tuple[str, ...]
    blocked_reason: str | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "layout_ok": self.layout_ok,
            "checksum_ok": self.checksum_ok,
            "boot_ok": self.boot_ok,
            "app_ok": self.app_ok,
            "bypass_ok": self.bypass_ok,
            "repairable": self.repairable,
            "editable": self.editable,
            "size": self.size,
            "sha256": self.sha256,
            "ecu_id": self.ecu_id,
            "sw_id": self.sw_id,
            "part_number": self.profile.part_number if self.profile else None,
            "model": self.profile.model if self.profile else None,
            "checksum_family": "honda_keihin",
            "checksum_offset": (
                f"0x{self.checksum_offset:05X}" if self.checksum_offset is not None else None
            ),
            "checksum_layout": self.checksum_layout,
            "stored_checksum": (
                f"0x{self.stored_checksum:02X}" if self.stored_checksum is not None else None
            ),
            "boot_sum_mod256": self.boot_sum,
            "app_sum_mod256": self.app_sum,
            "map_count": len(self.profile.maps) if self.profile else 0,
            "errors": list(self.errors),
            "blocked_reason": self.blocked_reason,
        }


@dataclass(frozen=True)
class BuildResult:
    output_bytes: bytes
    source_sha256: str
    output_sha256: str
    ecu_id: str
    sw_id: str
    part_number: str
    model: str
    checksum_offset: int
    checksum_before: int
    checksum_after: int
    changed_cells: int
    changed_bytes: int
    byte_identical_to_source: bool
    applied_edits: tuple[dict[str, Any], ...]

    def metadata_dict(self) -> dict[str, Any]:
        return {
            "ecu_id": self.ecu_id,
            "sw_id": self.sw_id,
            "part_number": self.part_number,
            "model": self.model,
            "source_sha256": self.source_sha256,
            "output_sha256": self.output_sha256,
            "checksum_family": "honda_keihin",
            "checksum_offset": f"0x{self.checksum_offset:05X}",
            "checksum_before": f"0x{self.checksum_before:02X}",
            "checksum_after": f"0x{self.checksum_after:02X}",
            "changed_cells": self.changed_cells,
            "changed_bytes": self.changed_bytes,
            "byte_identical_to_source": self.byte_identical_to_source,
            "applied_edits": list(self.applied_edits),
            "flash_ready": False,
            "hardware_tested": False,
            "upstream_source": UPSTREAM_SOURCE,
        }


def _tbw_name_and_note(key: int) -> tuple[str, str]:
    if key == 0:
        return (
            "tbw_neutral",
            "TBW descriptor key=0 (Neutral; all 3 riding modes map to 0 in key table); "
            "raw Q14 throttle target (stock WOT max 13238).",
        )
    if key == 99:
        return (
            "tbw_fallback",
            "TBW descriptor key=99 (0x63 fallback/invalid-gear sentinel); "
            "raw Q14 throttle target.",
        )
    gear, mode = divmod(key, 10)
    mlabel = TBW_MODE_LABELS[mode]
    return (
        f"tbw_g{gear}_m{mode}",
        f"TBW descriptor key={key} (Gear {gear}, mode {mode} = {mlabel}); "
        "raw Q14 throttle target (stock WOT max 13238).",
    )


def _tbw_map_addr_for_key(tbw_base: int, key: int) -> int:
    """Contiguous 20-map layout: [0]=k0, [1]=k99, [2..19]=k10..k62."""
    stride = RPM_COUNT * TBW_AXIS_COUNT * 2  # 2030 = 0x7EE
    if key == 0:
        return tbw_base
    if key == 99:
        return tbw_base + stride
    gear, mode = divmod(key, 10)
    return tbw_base + (2 + (gear - 1) * 3 + mode) * stride


def _build_gen1_profile(
    *,
    part_number: str,
    sw_id: str,
    model: str,
    region: str,
    shift_lo: int,
    shift_hi: int,
    refs: dict[str, int],
    reference_sha256: str,
    reference_md5: str,
    reference_checksum: int,
) -> CalibrationProfile:
    """Construct N01 (K64A208) or N04 (K64A209) from N04 offsets minus shift."""
    def lo(a: int) -> int:
        return a - shift_lo

    def hi(a: int) -> int:
        return a - shift_hi

    f_map_c1, f_map_c2 = lo(0x4129A), lo(0x41970)
    f_tps_c1, f_tps_c2 = lo(0x42DF2), lo(0x434C8)
    ign_bases = [hi(0x45E5C), hi(0x479B4), hi(0x4950C), hi(0x4B064)]
    ign_gear_base = hi(0x4DA5C)
    tbw_base = hi(0x50D30)
    # Exact verified TBW descriptor bases: N04=0x405FC, N01=0x40420 (delta 0x1DC).
    tbw_desc = lo(0x405FC)

    f_map_ptrs = lo(0x3D530)
    f_tps_ptrs = lo(0x3D540)
    ign_ptr_bases = [lo(0x3D720), lo(0x3D730), lo(0x3D740), lo(0x3D750)]
    ign_gear_ptrs = lo(0x3D780)

    ptr_tables = (
        PtrTableCheck("fuel_map_ptrs", f_map_ptrs, refs["fuel_map_ptrs"], (f_map_c1, f_map_c2)),
        PtrTableCheck("fuel_tps_ptrs", f_tps_ptrs, refs["fuel_tps_ptrs"], (f_tps_c1, f_tps_c2)),
        *(
            PtrTableCheck(
                f"ign_bank{i}_ptrs",
                ign_ptr_bases[i - 1],
                refs[f"ign{i}"],
                (ign_bases[i - 1], ign_bases[i - 1] + 0x6D6),
            )
            for i in range(1, 5)
        ),
        PtrTableCheck(
            "ign_gear_limit_ptrs",
            ign_gear_ptrs,
            refs["ign_gear_ptrs"],
            tuple(ign_gear_base + g * 70 for g in range(6)),
        ),
    )

    maps: list[MapSpec] = [
        MapSpec(
            "fuel_map_cyl1", "fuel", f_map_c1, RPM_COUNT, MAP_COUNT, 2, "map", "rpm", "raw",
            ptr_slot=f_map_ptrs,
            note="Primary speed-density (MAP x RPM) fuel map, cylinder 1 (raw u16be).",
        ),
        MapSpec(
            "fuel_map_cyl2", "fuel", f_map_c2, RPM_COUNT, MAP_COUNT, 2, "map", "rpm", "raw",
            ptr_slot=f_map_ptrs + 4,
            note="Primary speed-density (MAP x RPM) fuel map, cylinder 2 (raw u16be).",
        ),
        MapSpec(
            "fuel_tps_cyl1", "fuel", f_tps_c1, RPM_COUNT, TPS_COUNT, 2, "tps", "rpm", "raw",
            ptr_slot=f_tps_ptrs,
            note="Primary alpha-N (TPS x RPM) fuel map, cylinder 1 (raw u16be).",
        ),
        MapSpec(
            "fuel_tps_cyl2", "fuel", f_tps_c2, RPM_COUNT, TPS_COUNT, 2, "tps", "rpm", "raw",
            ptr_slot=f_tps_ptrs + 4,
            note="Primary alpha-N (TPS x RPM) fuel map, cylinder 2 (raw u16be).",
        ),
        MapSpec(
            "fuel_aux_tps", "fuel_aux", hi(0x50100), RPM_COUNT, TPS_COUNT, 2, "tps", "rpm", "raw",
            code_refs=(refs["fuel_aux"],),
            note=(
                "Auxiliary TPS x RPM fuel table (raw u16be; all-zero in stock N01, "
                "populated in stock N04)."
            ),
        ),
    ]
    for i, base in enumerate(ign_bases, 1):
        reach = (
            "Active bank (neutral/unknown gear)."
            if i == 1
            else "Active bank (gears 1-6)."
            if i == 2
            else "Gear-threshold bank (unreachable at stock 7/7 threshold bytes; raw u16be)."
        )
        for cyl in (1, 2):
            maps.append(
                MapSpec(
                    f"ign_bank{i}_cyl{cyl}",
                    "ign",
                    base + (cyl - 1) * 0x6D6,
                    RPM_COUNT,
                    TPS_COUNT,
                    2,
                    "tps",
                    "rpm",
                    "raw",
                    ptr_slot=ign_ptr_bases[i - 1] + (cyl - 1) * 4,
                    note=f"Main ignition bank {i}, cyl {cyl} (unsigned raw u16be, clamped 0..1024). {reach}",
                )
            )
    maps.extend([
        MapSpec(
            "ign_alt_cyl1", "ign", hi(0x4E84C), RPM_COUNT, TPS_COUNT, 2, "tps", "rpm", "raw",
            code_refs=(refs["ign_alt_c1"],),
            note="Alternate direct-pointer ignition map, cyl 1 (raw u16be, clamped 0..1024).",
        ),
        MapSpec(
            "ign_alt_cyl2", "ign", hi(0x4EF22), RPM_COUNT, TPS_COUNT, 2, "tps", "rpm", "raw",
            code_refs=(refs["ign_alt_c2"],),
            note="Alternate direct-pointer ignition map, cyl 2 (raw u16be, clamped 0..1024).",
        ),
    ])
    for g in range(1, 7):
        maps.append(
            MapSpec(
                f"ign_gear_limit_g{g}",
                "ign_gear_limit",
                ign_gear_base + (g - 1) * 70,
                RPM_COUNT,
                1,
                2,
                None,
                "rpm",
                "raw",
                ptr_slot=ign_gear_ptrs + (g - 1) * 4,
                note=f"Per-gear ignition advance/torque limit curve, gear {g} (35-pt RPM, raw u16be).",
            )
        )
    maps.append(
        MapSpec(
            "soi_table", "soi", hi(0x4FF50), SOI_ROWS, SOI_COLS, 1, None, None, "raw",
            code_refs=(refs["soi"],),
            note=(
                "Start-of-injection 10x5 discrete u8 table (indexed by adjacent RPM/TPS "
                "hysteresis threshold pairs ending right before this table)."
            ),
        )
    )
    for idx, key in enumerate(TBW_EXPECTED_KEYS):
        tname, tnote = _tbw_name_and_note(key)
        maps.append(
            MapSpec(
                tname,
                "tbw",
                _tbw_map_addr_for_key(tbw_base, key),
                RPM_COUNT,
                TBW_AXIS_COUNT,
                2,
                "tbw",
                "rpm",
                "raw",
                ptr_slot=tbw_desc + idx * TBW_DESC_STRIDE + 4,
                tbw_key=key,
                note=tnote,
            )
        )
    maps.extend([
        MapSpec(
            "rev_limit_1a", "rev_limit_scalar", hi(0x44DD8), 1, 1, 2, None, None, "RPM",
            code_refs=(refs["rl1a"],),
            note="Primary rev-limit threshold scalar 1a (stock 14000 RPM).",
        ),
        MapSpec(
            "rev_limit_1b", "rev_limit_scalar", hi(0x44DDA), 1, 1, 2, None, None, "RPM",
            code_refs=(refs["rl1b"],),
            note="Primary rev-limit threshold scalar 1b (stock 14000 RPM).",
        ),
        MapSpec(
            "rev_limit_1c", "rev_limit_scalar", hi(0x44DDC), 1, 1, 2, None, None, "RPM",
            code_refs=(refs["rl1c"],),
            note="Primary rev-limit threshold scalar 1c (stock 14000 RPM).",
        ),
        MapSpec(
            "rev_limit_2", "rev_limit_pair", hi(0x452A4), 1, 2, 2, None, None, "RPM",
            code_refs=(refs["rl2_lo"], refs["rl2_hi"]),
            note="Rev-limiter 2 (resume, cut) hysteresis pair (stock 13900/14000 RPM).",
        ),
        MapSpec(
            "rev_limit_3", "rev_limit_pair", hi(0x455F2), 1, 2, 2, None, None, "RPM",
            code_refs=(refs["rl3_lo"], refs["rl3_hi"]),
            note="Rev-limiter 3 (resume, cut) hysteresis pair (stock 13800/14000 RPM).",
        ),
        MapSpec(
            "rev_limit_4", "rev_limit_pair", hi(0x455FC), 1, 2, 2, None, None, "RPM",
            code_refs=(refs["rl4_lo"], refs["rl4_hi"]),
            note="Rev-limiter 4 (resume, cut) hysteresis pair (stock 13800/14000 RPM).",
        ),
        MapSpec(
            "rev_limit_5", "rev_limit_pair", hi(0x45944), 1, 2, 2, None, None, "RPM",
            code_refs=(refs["rl5_lo"], refs["rl5_hi"]),
            note="Rev-limiter 5 (resume, cut) hysteresis pair (stock 14000/14200 RPM).",
        ),
        MapSpec(
            "rev_limit_5_aux", "rev_limit_scalar", hi(0x4594C), 1, 1, 2, None, None, "RPM",
            code_refs=(refs["rl5c"],),
            note="Companion rev-limiter 5 single threshold (stock 14000 RPM).",
        ),
        MapSpec(
            "speed_limit_hyst", "speed_limit_pair", hi(0x5D92C), 1, 2, 2, None, None, "raw",
            code_refs=(refs["spd_lo"], refs["spd_hi"]),
            note="Speed limiter (resume, cut) hysteresis pair (raw u16be; stock 16320/16420).",
        ),
        MapSpec(
            "speed_limit_ceiling", "speed_limit_scalar", hi(0x5D928), 1, 1, 2, None, None, "raw",
            code_refs=(refs["spd_ceil"],),
            note="Speed limiter soft-limit ceiling scalar (raw u16be; stock 16930).",
        ),
    ])

    return CalibrationProfile(
        ecu_id=part_number,
        part_number=part_number,
        sw_id=sw_id,
        sw_id_raw=sw_id.encode("ascii") + b"\x00",
        model=model,
        years="2017-2019",
        mcu="Renesas SH7058 / SH-2A (1 MiB, half-populated)",
        region=region,
        half_populated=True,
        tail_base=0x7FF00,
        checksum_offset=0x7FFF8,
        checksum_layout="half-tail-end-8-aaaa",
        expected_manual_reset_pc=0x00008B88,
        mikrth_offset=hi(0x4F90C),
        bypass_offset=hi(0x500E7),
        bypass_code_ref=0x08E74,
        tps_address=lo(0x411F0),
        tps_code_ref=0x0C868,
        map_address=lo(0x41222),
        map_code_ref=0x0C87A,
        rpm_address=lo(0x41254),
        rpm_code_ref=0x0C854,
        tbw_axis_address=hi(0x50CF6),
        tbw_axis_code_ref=refs["tbw_ax"],
        tbw_desc_offset=tbw_desc,
        tbw_desc_code_ref=refs["tbw_desc"],
        tbw_key_table_offset=hi(0x5ABC8),
        tbw_key_table_code_ref=refs["tbw_keys"],
        ptr_tables=ptr_tables,
        maps=tuple(maps),
        reference_sha256=reference_sha256,
        reference_md5=reference_md5,
        reference_checksum=reference_checksum,
        csum_loop_note=(
            "boot [0x00000,0x08000) @0x0127C..0x013BC (no bypass, halt 0xC301); "
            f"app [0x08000,0x100000) @0x08D50..0x08EA0 (bypass bit 7 @0x{hi(0x500E7):05X}); "
            "compensating byte @0x7FFF8, [0x80000,0x100000) all 0xFF."
        ),
    )


def _build_nd1_profile() -> CalibrationProfile:
    """Construct 38770-K64-ND1 (K64J108, 2020-2022 SP QS, full 1 MiB)."""
    f_map_c1, f_map_c2 = 0x5002A, 0x50700
    f_tps_c1, f_tps_c2 = 0x51B82, 0x52258
    ign_bases = [0x55CE0, 0x57838, 0x59390, 0x5AEE8, 0x5CA40]
    ign_ptr_refs = [0x13970, 0x138FE, 0x139AC, 0x13992, 0x138C4]
    ign_gear_base = 0x5F3E0
    tbw_base = 0x71564
    tbw_desc = 0x4F2E4

    f_map_ptrs, f_tps_ptrs = 0x4BC14, 0x4BC24
    ign_ptr_base = 0x4BE14
    ign_gear_ptrs = 0x4BE84

    ptr_tables = (
        PtrTableCheck("fuel_map_ptrs", f_map_ptrs, 0x0CF92, (f_map_c1, f_map_c2)),
        PtrTableCheck("fuel_tps_ptrs", f_tps_ptrs, 0x0CF98, (f_tps_c1, f_tps_c2)),
        *(
            PtrTableCheck(
                f"ign_bank{i}_ptrs",
                ign_ptr_base + (i - 1) * 0x10,
                ign_ptr_refs[i - 1],
                (ign_bases[i - 1], ign_bases[i - 1] + 0x6D6),
            )
            for i in range(1, 6)
        ),
        PtrTableCheck(
            "ign_gear_limit_ptrs",
            ign_gear_ptrs,
            0x14CD6,
            tuple(ign_gear_base + g * 70 for g in range(6)),
        ),
    )

    maps: list[MapSpec] = [
        MapSpec(
            "fuel_map_cyl1", "fuel", f_map_c1, RPM_COUNT, MAP_COUNT, 2, "map", "rpm", "raw",
            ptr_slot=f_map_ptrs,
            note="Primary speed-density (MAP x RPM) fuel map, cylinder 1 (raw u16be).",
        ),
        MapSpec(
            "fuel_map_cyl2", "fuel", f_map_c2, RPM_COUNT, MAP_COUNT, 2, "map", "rpm", "raw",
            ptr_slot=f_map_ptrs + 4,
            note="Primary speed-density (MAP x RPM) fuel map, cylinder 2 (raw u16be).",
        ),
        MapSpec(
            "fuel_tps_cyl1", "fuel", f_tps_c1, RPM_COUNT, TPS_COUNT, 2, "tps", "rpm", "raw",
            ptr_slot=f_tps_ptrs,
            note="Primary alpha-N (TPS x RPM) fuel map, cylinder 1 (raw u16be).",
        ),
        MapSpec(
            "fuel_tps_cyl2", "fuel", f_tps_c2, RPM_COUNT, TPS_COUNT, 2, "tps", "rpm", "raw",
            ptr_slot=f_tps_ptrs + 4,
            note="Primary alpha-N (TPS x RPM) fuel map, cylinder 2 (raw u16be).",
        ),
        MapSpec(
            "fuel_aux_tps", "fuel_aux", 0x6FD10, RPM_COUNT, TPS_COUNT, 2, "tps", "rpm", "raw",
            code_refs=(0x385C0,),
            note="Auxiliary TPS x RPM fuel table (raw u16be).",
        ),
    ]
    for i, base in enumerate(ign_bases, 1):
        reach = (
            "Active bank (neutral/unknown gear)."
            if i == 1
            else "Active bank (gears 1-6)."
            if i == 2
            else "Gear-threshold bank (unreachable at stock 7/7 threshold bytes; raw u16be)."
            if i in (3, 4)
            else "5th pointer-table ignition bank (selected @0x138C4; raw u16be)."
        )
        for cyl in (1, 2):
            maps.append(
                MapSpec(
                    f"ign_bank{i}_cyl{cyl}",
                    "ign",
                    base + (cyl - 1) * 0x6D6,
                    RPM_COUNT,
                    TPS_COUNT,
                    2,
                    "tps",
                    "rpm",
                    "raw",
                    ptr_slot=ign_ptr_base + (i - 1) * 0x10 + (cyl - 1) * 4,
                    note=f"Main ignition bank {i}, cyl {cyl} (unsigned raw u16be, clamped 0..1024). {reach}",
                )
            )
    for g in range(1, 7):
        maps.append(
            MapSpec(
                f"ign_gear_limit_g{g}",
                "ign_gear_limit",
                ign_gear_base + (g - 1) * 70,
                RPM_COUNT,
                1,
                2,
                None,
                "rpm",
                "raw",
                ptr_slot=ign_gear_ptrs + (g - 1) * 4,
                note=f"Per-gear ignition advance/torque limit curve, gear {g} (35-pt RPM, raw u16be).",
            )
        )
    maps.append(
        MapSpec(
            "soi_table", "soi", 0x6FA08, SOI_ROWS, SOI_COLS, 1, None, None, "raw",
            code_refs=(0x35D8C,),
            note=(
                "Start-of-injection 10x5 discrete u8 table (the adjacent 0x6F9F4 pair "
                "11900/12000 is its top RPM hysteresis band, not a rev limiter)."
            ),
        )
    )
    for idx, key in enumerate(TBW_EXPECTED_KEYS):
        tname, tnote = _tbw_name_and_note(key)
        maps.append(
            MapSpec(
                tname,
                "tbw",
                _tbw_map_addr_for_key(tbw_base, key),
                RPM_COUNT,
                TBW_AXIS_COUNT,
                2,
                "tbw",
                "rpm",
                "raw",
                ptr_slot=tbw_desc + idx * TBW_DESC_STRIDE + 4,
                tbw_key=key,
                note=tnote,
            )
        )
    maps.extend([
        MapSpec(
            "rev_limit_1a", "rev_limit_scalar", 0x53B98, 1, 1, 2, None, None, "RPM",
            code_refs=(0x0EB60,),
            note="Primary rev-limit threshold scalar 1a (stock 14000 RPM).",
        ),
        MapSpec(
            "rev_limit_1b", "rev_limit_scalar", 0x53B9A, 1, 1, 2, None, None, "RPM",
            code_refs=(0x0EE92,),
            note="Primary rev-limit threshold scalar 1b (stock 14000 RPM).",
        ),
        MapSpec(
            "rev_limit_1c", "rev_limit_scalar", 0x53B9C, 1, 1, 2, None, None, "RPM",
            code_refs=(0x0F228,),
            note="Primary rev-limit threshold scalar 1c (stock 14000 RPM).",
        ),
        MapSpec(
            "rev_limit_2", "rev_limit_pair", 0x54064, 1, 2, 2, None, None, "RPM",
            code_refs=(0x0F938, 0x0F940),
            note="Rev-limiter 2 (resume, cut) hysteresis pair (stock 13900/14000 RPM).",
        ),
        MapSpec(
            "rev_limit_3", "rev_limit_pair", 0x543B2, 1, 2, 2, None, None, "RPM",
            code_refs=(0x0FB8E, 0x0FB76),
            note="Rev-limiter 3 (resume, cut) hysteresis pair (stock 13800/14000 RPM).",
        ),
        MapSpec(
            "rev_limit_4", "rev_limit_pair", 0x543BC, 1, 2, 2, None, None, "RPM",
            code_refs=(0x0FD64, 0x0FD66),
            note="Rev-limiter 4 (resume, cut) hysteresis pair (stock 13800/14000 RPM).",
        ),
        MapSpec(
            "rev_limit_5", "rev_limit_pair", 0x54704, 1, 2, 2, None, None, "RPM",
            code_refs=(0x10A72, 0x10A74),
            note="Rev-limiter 5 (resume, cut) hysteresis pair (stock 14000/14200 RPM; recovered from SH-2 code).",
        ),
        MapSpec(
            "rev_limit_5_aux", "rev_limit_scalar", 0x5471A, 1, 1, 2, None, None, "RPM",
            code_refs=(0x10CCA,),
            note="Companion rev-limiter 5 single threshold (stock 14000 RPM).",
        ),
        MapSpec(
            "speed_limit_1_hyst", "speed_limit_pair", 0x81040, 1, 2, 2, None, None, "raw",
            code_refs=(0x46710, 0x4670E),
            note="Speed-limiter profile 1 (resume, cut) hysteresis pair (raw u16be; stock 20736/20864; @0x466F2).",
        ),
        MapSpec(
            "speed_limit_1_ceiling", "speed_limit_scalar", 0x8103C, 1, 1, 2, None, None, "raw",
            code_refs=(0x46704,),
            note="Speed-limiter profile 1 ceiling scalar (raw u16be; stock 22080).",
        ),
        MapSpec(
            "speed_limit_2_hyst", "speed_limit_pair", 0x81054, 1, 2, 2, None, None, "raw",
            code_refs=(0x4676E, 0x4676C),
            note="Speed-limiter profile 2 (resume, cut) hysteresis pair (raw u16be; stock 20736/20864; @0x466F8).",
        ),
        MapSpec(
            "speed_limit_2_ceiling", "speed_limit_scalar", 0x81050, 1, 1, 2, None, None, "raw",
            code_refs=(0x46766,),
            note="Speed-limiter profile 2 ceiling scalar (raw u16be; stock 21760).",
        ),
    ])

    return CalibrationProfile(
        ecu_id="38770-K64-ND1",
        part_number="38770-K64-ND1",
        sw_id="K64J108",
        sw_id_raw=b"K64J108 ",
        model="Honda CBR250RR SP Quick Shifter (MC51 Gen 2)",
        years="2020-2022",
        mcu="Renesas SH7058 / SH-2A (1 MiB, full)",
        region="ID",
        half_populated=False,
        tail_base=0xFFF00,
        checksum_offset=0xFFFF8,
        checksum_layout="tail-end-8-aaaa",
        expected_manual_reset_pc=0x00008C74,
        mikrth_offset=0x61590,
        bypass_offset=0x6FC0B,
        bypass_code_ref=0x08F60,
        tps_address=0x4FF80,
        tps_code_ref=0x0CF4C,
        map_address=0x4FFB2,
        map_code_ref=0x0CF5E,
        rpm_address=0x4FFE4,
        rpm_code_ref=0x0CF38,
        tbw_axis_address=0x71516,
        tbw_axis_code_ref=0x45D54,
        tbw_desc_offset=tbw_desc,
        tbw_desc_code_ref=0x0E85E,
        tbw_key_table_offset=0x7E64C,
        tbw_key_table_code_ref=0x45E94,
        ptr_tables=ptr_tables,
        maps=tuple(maps),
        reference_sha256="8bed3923cc0327fbcff2bc14d6bcb759758b610cdc8375e3d58265151a197073",
        reference_md5="5c616504f3b6306adff2ad04a17ab68c",
        reference_checksum=0x6F,
        csum_loop_note=(
            "boot [0x00000,0x08000) @0x0127C..0x013BC (no bypass, halt 0xC301); "
            "app [0x08000,0x100000) @0x08E3C..0x08F8C (bypass bit 7 @0x6FC0B); "
            "compensating byte @0xFFFF8 (active calibration/data spans 0x80F00..0x86200)."
        ),
    )


PROFILES: dict[str, CalibrationProfile] = {
    "38770-K64-N01": _build_gen1_profile(
        part_number="38770-K64-N01",
        sw_id="K64A208",
        model="Honda CBR250RR (MC51 Gen 1, Thailand)",
        region="TH",
        shift_lo=0x1DC,
        shift_hi=0x1FC,
        refs={
            "fuel_map_ptrs": 0x0C8AE,
            "fuel_tps_ptrs": 0x0C8B4,
            "ign1": 0x12190,
            "ign2": 0x12180,
            "ign3": 0x12178,
            "ign4": 0x1215E,
            "ign_gear_ptrs": 0x1351C,
            "ign_alt_c1": 0x14B54,
            "ign_alt_c2": 0x1497A,
            "soi": 0x2D818,
            "fuel_aux": 0x2EF64,
            "tbw_ax": 0x0DF5E,
            "tbw_desc": 0x0DF78,
            "tbw_keys": 0x38B08,
            "rl1a": 0x0E29E,
            "rl1b": 0x0E5CE,
            "rl1c": 0x0E964,
            "rl2_lo": 0x0EFE8,
            "rl2_hi": 0x0EFF0,
            "rl3_lo": 0x0F23E,
            "rl3_hi": 0x0F226,
            "rl4_lo": 0x0F414,
            "rl4_hi": 0x0F416,
            "rl5_lo": 0x10116,
            "rl5_hi": 0x10118,
            "rl5c": 0x10336,
            "spd_ceil": 0x38F62,
            "spd_lo": 0x38DE6,
            "spd_hi": 0x38DEA,
        },
        reference_sha256="16a672a9501b56d7ecc2f63e8116c9bd2ae59ebc2655f9b8fb0bfd60ebead3c4",
        reference_md5="e0c12d43c50c7c285df0307bef13f4b5",
        reference_checksum=0x7B,
    ),
    "38770-K64-N04": _build_gen1_profile(
        part_number="38770-K64-N04",
        sw_id="K64A209",
        model="Honda CBR250RR (MC51 Gen 1, Indonesia)",
        region="ID",
        shift_lo=0,
        shift_hi=0,
        refs={
            "fuel_map_ptrs": 0x0C8AE,
            "fuel_tps_ptrs": 0x0C8B4,
            "ign1": 0x1232C,
            "ign2": 0x1231C,
            "ign3": 0x12314,
            "ign4": 0x122FA,
            "ign_gear_ptrs": 0x136B8,
            "ign_alt_c1": 0x14CF0,
            "ign_alt_c2": 0x14B16,
            "soi": 0x2D9CC,
            "fuel_aux": 0x2F12C,
            "tbw_ax": 0x0E0DE,
            "tbw_desc": 0x0E0F8,
            "tbw_keys": 0x38CE4,
            "rl1a": 0x0E41E,
            "rl1b": 0x0E74E,
            "rl1c": 0x0EAE4,
            "rl2_lo": 0x0F168,
            "rl2_hi": 0x0F170,
            "rl3_lo": 0x0F3BE,
            "rl3_hi": 0x0F3A6,
            "rl4_lo": 0x0F594,
            "rl4_hi": 0x0F596,
            "rl5_lo": 0x10296,
            "rl5_hi": 0x10298,
            "rl5c": 0x104B6,
            "spd_ceil": 0x3913E,
            "spd_lo": 0x38FC2,
            "spd_hi": 0x38FC6,
        },
        reference_sha256="09f473cea0d3da748de995869d412b6cf6ff81a1406838483303b3b9b9089be7",
        reference_md5="c069d5b2d1476a728ba14a43ef73dc7a",
        reference_checksum=0xC2,
    ),
    "38770-K64-ND1": _build_nd1_profile(),
}

_BY_SW_ID: dict[bytes, CalibrationProfile] = {p.sw_id_raw: p for p in PROFILES.values()}


def _decode_sh2_movl(data: bytes, pc: int) -> int | None:
    """Decode SH-2 ``mov.l @(disp*4, PC), rN`` (``0xDnnn``) and return the literal u32be."""
    if pc < 0 or pc + 2 > len(data) or (pc & 1):
        return None
    w = (data[pc] << 8) | data[pc + 1]
    if (w & 0xF000) != 0xD000:
        return None
    lit = ((pc + 4) & ~3) + (w & 0xFF) * 4
    if lit + 4 > len(data):
        return None
    return struct.unpack_from(">I", data, lit)[0]


def _check_monotonic_u16(data: bytes, off: int, count: int, label: str, errors: list[str]) -> None:
    vals = struct.unpack_from(f">{count}H", data, off)
    if vals[-1] <= vals[0]:
        errors.append(f"{label} axis @0x{off:05X} has zero/negative span ({vals[0]}..{vals[-1]})")
        return
    for i in range(count - 1):
        if vals[i] > vals[i + 1]:
            errors.append(
                f"{label} axis @0x{off:05X} not monotonic at [{i}]: {vals[i]} > {vals[i + 1]}"
            )
            return


def _match_profile(data: bytes) -> tuple[CalibrationProfile | None, str | None]:
    """Identify a K64 profile from the 8-byte tail software ID."""
    for prof in PROFILES.values():
        if data[prof.id_offset : prof.id_offset + 8] == prof.sw_id_raw:
            return prof, prof.sw_id
    # Extract printable K64* ID (e.g. K64FR04) for diagnostics only.
    for tail_base in (0x7FF00, 0xFFF00):
        raw_id = data[tail_base + 0x5C : tail_base + 0x64]
        if raw_id.startswith(b"K64") and all(
            b in (0x00, 0x20) or 0x30 <= b <= 0x39 or 0x41 <= b <= 0x5A for b in raw_id
        ):
            return None, raw_id.rstrip(b"\x00 ").decode("ascii")
    return None, None


def verify_image(raw: bytes | bytearray | memoryview) -> VerificationReport:
    """Verify envelope, boot/app sums, bypass flag, SH-2A xrefs, and pointer tables."""
    data = bytes(raw)
    sha = hashlib.sha256(data).hexdigest()

    if sha in REFUSED_EXTERNAL_DUMPS:
        reason = REFUSED_EXTERNAL_DUMPS[sha]
        return VerificationReport(
            ok=False, layout_ok=False, checksum_ok=False, boot_ok=False, app_ok=False,
            bypass_ok=False, repairable=False, editable=False, size=len(data), sha256=sha,
            ecu_id=None, sw_id="K64FR04", checksum_offset=None, checksum_layout=None,
            stored_checksum=None, boot_sum=None, app_sum=None, profile=None,
            errors=(reason,), blocked_reason=reason,
        )

    if len(data) != FLASH_SIZE:
        reason = f"expected exact 1 MiB (0x{FLASH_SIZE:X}) SH7058 flash image, got {len(data)} bytes"
        return VerificationReport(
            ok=False, layout_ok=False, checksum_ok=False, boot_ok=False, app_ok=False,
            bypass_ok=False, repairable=False, editable=False, size=len(data), sha256=sha,
            ecu_id=None, sw_id=None, checksum_offset=None, checksum_layout=None,
            stored_checksum=None, boot_sum=None, app_sum=None, profile=None,
            errors=(reason,), blocked_reason=reason,
        )

    errors: list[str] = []
    boot_sum = sum(data[:BOOT_END]) & 0xFF
    app_sum = sum(data[BOOT_END:]) & 0xFF
    boot_ok = boot_sum == 0
    app_ok = app_sum == 0

    pc, sp, mpc, msp = struct.unpack_from(">4I", data, 0)
    if pc != EXPECTED_RESET_PC or sp != EXPECTED_RESET_SP or msp != EXPECTED_RESET_SP:
        errors.append(
            f"unexpected SH-2 reset vectors: PC=0x{pc:08X} SP=0x{sp:08X} mSP=0x{msp:08X}"
        )

    prof, sw_id = _match_profile(data)
    if prof is None:
        reason = (
            f"unsupported or unregistered Honda Keihin K64 software ID {sw_id!r} "
            "(supported: K64A208 / N01, K64A209 / N04, K64J108 / ND1)"
        )
        errors.append(reason)
        return VerificationReport(
            ok=False, layout_ok=False, checksum_ok=False, boot_ok=boot_ok, app_ok=app_ok,
            bypass_ok=False, repairable=False, editable=False, size=len(data), sha256=sha,
            ecu_id=None, sw_id=sw_id, checksum_offset=None, checksum_layout=None,
            stored_checksum=None, boot_sum=boot_sum, app_sum=app_sum, profile=None,
            errors=tuple(errors), blocked_reason=reason,
        )

    if mpc != prof.expected_manual_reset_pc:
        errors.append(
            f"manual reset PC 0x{mpc:08X} != expected 0x{prof.expected_manual_reset_pc:08X}"
        )
    if data[prof.tail_header_offset : prof.tail_header_offset + 12] != TAIL_HEADER_MAGIC:
        errors.append(f"tail header magic mismatch at 0x{prof.tail_header_offset:05X}")
    if data[prof.checksum_offset + 1 : prof.checksum_offset + 8] != TAIL_SUFFIX:
        errors.append(
            f"tail suffix mismatch at 0x{prof.checksum_offset + 1:05X} "
            f"(expected {TAIL_SUFFIX.hex()})"
        )
    if prof.half_populated and any(b != 0xFF for b in data[HALF_SIZE:]):
        errors.append("upper 512 KiB [0x80000, 0x100000) must be all 0xFF for half-1 MiB K64")
    if data[prof.mikrth_offset : prof.mikrth_offset + 6] != b"MIKRTH":
        errors.append(f"missing MIKRTH marker at 0x{prof.mikrth_offset:05X}")

    bypass_byte = data[prof.bypass_offset]
    bypass_ok = (bypass_byte & BYPASS_BIT_MASK) == 0
    if not bypass_ok:
        errors.append(
            f"checksum bypass bit 7 is set at 0x{prof.bypass_offset:05X} (0x{bypass_byte:02X}); refused"
        )

    if not boot_ok:
        errors.append(
            f"bootloader byte sum [0x00000, 0x08000) mod 256 is 0x{boot_sum:02X} != 0 "
            "(bootloader is read-only; repair refused)"
        )

    # Cross-check with the shared honda_keihin verifier.
    hk = _cs.verify_honda_keihin(data)
    envelope_ok = bool(
        hk is not None
        and hk["checksum_offset"] == prof.checksum_offset
        and hk["checksum_layout"] == prof.checksum_layout
    )
    if not envelope_ok:
        errors.append(
            f"honda_keihin verifier did not resolve {prof.checksum_layout} at "
            f"0x{prof.checksum_offset:05X}"
        )

    # Check SH-2 mov.l literal-pool xrefs for bypass byte, shared axes, and TBW tables.
    movl_checks = [
        ("bypass_flag", prof.bypass_code_ref, prof.bypass_offset),
        ("tps_axis", prof.tps_code_ref, prof.tps_address),
        ("map_axis", prof.map_code_ref, prof.map_address),
        ("rpm_axis", prof.rpm_code_ref, prof.rpm_address),
        ("tbw_axis", prof.tbw_axis_code_ref, prof.tbw_axis_address),
        ("tbw_desc", prof.tbw_desc_code_ref, prof.tbw_desc_offset),
        ("tbw_key_table", prof.tbw_key_table_code_ref, prof.tbw_key_table_offset),
    ]
    for label, ref_pc, expected in movl_checks:
        got = _decode_sh2_movl(data, ref_pc)
        if got != expected:
            errors.append(
                f"SH-2 mov.l xref {label} @0x{ref_pc:05X} resolved to "
                f"{'None' if got is None else f'0x{got:08X}'}, expected 0x{expected:08X}"
            )

    # Verify ROM pointer tables (base mov.l + every slot).
    for pt in prof.ptr_tables:
        got_base = _decode_sh2_movl(data, pt.code_ref)
        if got_base != pt.base:
            errors.append(
                f"SH-2 mov.l xref {pt.label} @0x{pt.code_ref:05X} resolved to "
                f"{'None' if got_base is None else f'0x{got_base:08X}'}, expected 0x{pt.base:08X}"
            )
        for idx, exp_ptr in enumerate(pt.entries):
            slot = pt.base + idx * 4
            got_ptr = struct.unpack_from(">I", data, slot)[0]
            if got_ptr != exp_ptr:
                errors.append(
                    f"{pt.label}[{idx}] @0x{slot:05X} = 0x{got_ptr:08X}, expected 0x{exp_ptr:08X}"
                )

    # Verify 20-entry 12-byte TBW descriptor table and 21-byte gear*3+mode key table.
    tbw_base = next(m.z_address for m in prof.maps if m.tbw_key == 0)
    for idx, key in enumerate(TBW_EXPECTED_KEYS):
        entry_off = prof.tbw_desc_offset + idx * TBW_DESC_STRIDE
        key_word, map_ptr = struct.unpack_from(">II", data, entry_off)
        exp_ptr = _tbw_map_addr_for_key(tbw_base, key)
        if (key_word >> 24) != key or map_ptr != exp_ptr:
            errors.append(
                f"TBW desc[{idx}] @0x{entry_off:05X}: key={key_word >> 24} "
                f"ptr=0x{map_ptr:08X}, expected key={key} ptr=0x{exp_ptr:08X}"
            )
    if (
        data[prof.tbw_key_table_offset : prof.tbw_key_table_offset + len(TBW_KEY_TABLE_EXPECTED)]
        != TBW_KEY_TABLE_EXPECTED
    ):
        errors.append(f"TBW gear/mode key table mismatch at 0x{prof.tbw_key_table_offset:05X}")

    # Verify direct mov.l code refs on direct maps and scalars.
    for spec in prof.maps:
        for i, ref_pc in enumerate(spec.code_refs):
            exp_addr = spec.z_address + i * 2
            got = _decode_sh2_movl(data, ref_pc)
            if got != exp_addr:
                errors.append(
                    f"SH-2 mov.l xref {spec.name}[{i}] @0x{ref_pc:05X} resolved to "
                    f"{'None' if got is None else f'0x{got:08X}'}, expected 0x{exp_addr:08X}"
                )

    # Verify axis monotonicity and non-zero span.
    _check_monotonic_u16(data, prof.tps_address, TPS_COUNT, "TPS", errors)
    _check_monotonic_u16(data, prof.map_address, MAP_COUNT, "MAP", errors)
    _check_monotonic_u16(data, prof.rpm_address, RPM_COUNT, "RPM", errors)
    _check_monotonic_u16(data, prof.tbw_axis_address, TBW_AXIS_COUNT, "TBW", errors)

    layout_ok = not errors
    checksum_ok = bool(boot_ok and app_ok and envelope_ok and hk is not None and hk["ok"])
    if not app_ok:
        errors.append(
            f"application byte sum [0x08000, 0x100000) mod 256 is 0x{app_sum:02X} != 0"
        )
    repairable = bool(boot_ok and bypass_ok and envelope_ok and layout_ok)
    editable = repairable
    ok = bool(layout_ok and checksum_ok and bypass_ok)
    blocked = "; ".join(errors[:4]) if errors else None

    return VerificationReport(
        ok=ok,
        layout_ok=layout_ok,
        checksum_ok=checksum_ok,
        boot_ok=boot_ok,
        app_ok=app_ok,
        bypass_ok=bypass_ok,
        repairable=repairable,
        editable=editable,
        size=len(data),
        sha256=sha,
        ecu_id=prof.ecu_id,
        sw_id=prof.sw_id,
        checksum_offset=prof.checksum_offset,
        checksum_layout=prof.checksum_layout,
        stored_checksum=data[prof.checksum_offset],
        boot_sum=boot_sum,
        app_sum=app_sum,
        profile=prof,
        errors=tuple(errors),
        blocked_reason=blocked,
    )


def _read_elem(buf: bytes | bytearray, off: int, elem_bytes: int) -> int:
    return buf[off] if elem_bytes == 1 else struct.unpack_from(">H", buf, off)[0]


def _write_elem(buf: bytearray, off: int, elem_bytes: int, val: int) -> None:
    if elem_bytes == 1:
        buf[off] = val
    else:
        struct.pack_into(">H", buf, off, val)


def _axis_info(prof: CalibrationProfile, kind: str | None) -> tuple[int, int, str] | None:
    if kind == "tps":
        return prof.tps_address, TPS_COUNT, "raw"
    if kind == "map":
        return prof.map_address, MAP_COUNT, "raw"
    if kind == "rpm":
        return prof.rpm_address, RPM_COUNT, "RPM"
    if kind == "tbw":
        return prof.tbw_axis_address, TBW_AXIS_COUNT, "raw"
    return None


def _summarize_map(
    data: bytes, prof: CalibrationProfile, spec: MapSpec, *, include_grid: bool
) -> dict[str, Any]:
    raw_vals = [
        _read_elem(data, spec.z_address + i * spec.elem_bytes, spec.elem_bytes)
        for i in range(spec.cells)
    ]
    x_info = _axis_info(prof, spec.x_kind)
    y_info = _axis_info(prof, spec.y_kind)
    entry: dict[str, Any] = {
        "name": spec.name,
        "category": spec.category,
        "z_offset": f"0x{spec.z_address:05X}",
        "rows": spec.rows,
        "cols": spec.cols,
        "elem_bytes": spec.elem_bytes,
        "endian": "big",
        "signed": False,
        "x_axis": spec.x_kind,
        "x_offset": f"0x{x_info[0]:05X}" if x_info else None,
        "x_unit": x_info[2] if x_info else None,
        "y_axis": spec.y_kind,
        "y_offset": f"0x{y_info[0]:05X}" if y_info else None,
        "y_unit": y_info[2] if y_info else None,
        "z_unit": spec.z_unit,
        "raw_range": [min(raw_vals), max(raw_vals)],
        "tbw_key": spec.tbw_key,
        "note": spec.note,
    }
    if spec.category in PAIR_CATEGORIES:
        entry["values"] = raw_vals
    elif spec.category in SCALAR_CATEGORIES:
        entry["value"] = raw_vals[0]
    if include_grid:
        entry["grid"] = [
            raw_vals[r * spec.cols : (r + 1) * spec.cols] for r in range(spec.rows)
        ]
        if x_info:
            entry["x_values"] = list(struct.unpack_from(f">{x_info[1]}H", data, x_info[0]))
        if y_info:
            entry["y_values"] = list(struct.unpack_from(f">{y_info[1]}H", data, y_info[0]))
    return entry


def inspect_image(
    raw: bytes | bytearray | memoryview,
    path: str | None = None,
    *,
    map_name: str | None = None,
) -> dict[str, Any]:
    """Return read-only inspection metadata and optional full grid for one map."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None:
        raise HondaKeihinK64Error(rep.blocked_reason or "unrecognised Honda Keihin K64 image")
    prof = rep.profile
    if map_name is not None and map_name not in prof.map_by_name:
        raise HondaKeihinK64Error(
            f"unknown map {map_name!r} for {prof.ecu_id}; "
            f"expected one of {sorted(prof.map_by_name)}"
        )

    maps_out = [
        _summarize_map(data, prof, m, include_grid=(map_name == m.name))
        for m in prof.maps
        if map_name is None or m.name == map_name
    ]
    return {
        "writes_file": False,
        "path": path,
        "verification": rep.as_dict(),
        "profile": {
            "ecu_id": prof.ecu_id,
            "part_number": prof.part_number,
            "sw_id": prof.sw_id,
            "model": prof.model,
            "years": prof.years,
            "mcu": prof.mcu,
            "region": prof.region,
            "half_populated": prof.half_populated,
            "reference_sha256": prof.reference_sha256,
            "matches_reference_sha256": rep.sha256 == prof.reference_sha256,
            "csum_loop_note": prof.csum_loop_note,
        },
        "axes": {
            "tps": {
                "offset": f"0x{prof.tps_address:05X}",
                "count": TPS_COUNT,
                "unit": "raw",
                "values": list(struct.unpack_from(f">{TPS_COUNT}H", data, prof.tps_address)),
            },
            "map": {
                "offset": f"0x{prof.map_address:05X}",
                "count": MAP_COUNT,
                "unit": "raw",
                "values": list(struct.unpack_from(f">{MAP_COUNT}H", data, prof.map_address)),
            },
            "rpm": {
                "offset": f"0x{prof.rpm_address:05X}",
                "count": RPM_COUNT,
                "unit": "RPM",
                "values": list(struct.unpack_from(f">{RPM_COUNT}H", data, prof.rpm_address)),
            },
            "tbw": {
                "offset": f"0x{prof.tbw_axis_address:05X}",
                "count": TBW_AXIS_COUNT,
                "unit": "raw",
                "values": list(
                    struct.unpack_from(f">{TBW_AXIS_COUNT}H", data, prof.tbw_axis_address)
                ),
            },
        },
        "maps": maps_out,
        "flash_ready": False,
        "hardware_tested": False,
        "upstream_source": UPSTREAM_SOURCE,
    }


def _require_int(val: Any, label: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise HondaKeihinK64Error(f"{label} must be an integer")
    return val


def _require_num(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise HondaKeihinK64Error(f"{label} must be a finite number")
    return float(val)


def _round_half_away(x: float) -> int:
    return int(math.floor(x + 0.5)) if x >= 0 else int(math.ceil(x - 0.5))


def _max_raw_for(spec: MapSpec) -> int:
    if spec.category in ("ign", "ign_gear_limit"):
        return IGN_MAX_RAW
    if spec.category == "tbw":
        return TBW_MAX_RAW
    return (1 << (spec.elem_bytes * 8)) - 1


def apply_edits(
    raw: bytes | bytearray | memoryview,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    allow_checksum_repair: bool = False,
) -> BuildResult:
    """Apply bounded calibration edits and update the single Honda Keihin checksum byte."""
    if not isinstance(edits, list):
        raise HondaKeihinK64Error("edits must be a JSON list")
    data = bytes(raw)
    src_sha = hashlib.sha256(data).hexdigest()
    if expected_source_sha256 is not None:
        if not isinstance(expected_source_sha256, str) or src_sha != expected_source_sha256.strip():
            raise HondaKeihinK64Error(
                f"source SHA-256 mismatch: expected {expected_source_sha256!r}, got {src_sha}"
            )

    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok or not rep.repairable:
        raise HondaKeihinK64Error(rep.blocked_reason or "image cannot be verified or edited")
    if not rep.checksum_ok and not allow_checksum_repair:
        raise HondaKeihinK64Error(
            "source checksum is invalid; pass allow_checksum_repair=true to repair it"
        )

    prof = rep.profile
    by_name = prof.map_by_name
    out = bytearray(data)
    touched: set[int] = set()
    changed_cells = 0
    applied: list[dict[str, Any]] = []

    def _claim(off: int, length: int, label: str) -> None:
        if off < BOOT_END:
            raise HondaKeihinK64Error(f"refusing to write inside bootloader at 0x{off:05X}")
        span = set(range(off, off + length))
        if span & touched:
            raise HondaKeihinK64Error(f"overlapping edit touching {label} at 0x{off:05X}")
        touched.update(span)

    for idx, ed in enumerate(edits):
        if not isinstance(ed, dict):
            raise HondaKeihinK64Error(f"edit[{idx}] must be a JSON object")
        kind = ed.get("kind")
        mname = ed.get("map")
        if not isinstance(mname, str) or mname not in by_name:
            raise HondaKeihinK64Error(f"edit[{idx}] unknown map {mname!r} for {prof.ecu_id}")
        spec = by_name[mname]

        if kind == "cell":
            extra = set(ed) - {"kind", "map", "row", "col", "raw"}
            if extra:
                raise HondaKeihinK64Error(f"edit[{idx}] unknown cell fields: {sorted(extra)}")
            if spec.category not in MAP_CATEGORIES:
                raise HondaKeihinK64Error(
                    f"edit[{idx}] use rev_limit/speed_limit/scalar kind for {spec.category!r}"
                )
            row = _require_int(ed.get("row"), f"edit[{idx}].row")
            col = _require_int(ed.get("col"), f"edit[{idx}].col")
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            if not (0 <= row < spec.rows and 0 <= col < spec.cols):
                raise HondaKeihinK64Error(
                    f"edit[{idx}] ({row},{col}) outside {spec.rows}x{spec.cols}"
                )
            hi = _max_raw_for(spec)
            if not (0 <= new_raw <= hi):
                raise HondaKeihinK64Error(f"edit[{idx}].raw {new_raw} outside 0..{hi}")
            off = spec.z_address + (row * spec.cols + col) * spec.elem_bytes
            old_raw = _read_elem(out, off, spec.elem_bytes)
            if spec.category in ("ign", "ign_gear_limit"):
                if abs(new_raw - old_raw) > IGN_DELTA_MAX:
                    raise HondaKeihinK64Error(
                        f"edit[{idx}] ignition delta {new_raw - old_raw:+d} exceeds +-{IGN_DELTA_MAX}"
                    )
            elif spec.category == "soi":
                if abs(new_raw - old_raw) > SOI_DELTA_MAX:
                    raise HondaKeihinK64Error(
                        f"edit[{idx}] SOI delta {new_raw - old_raw:+d} exceeds +-{SOI_DELTA_MAX}"
                    )
            else:
                margin = max(
                    int(math.ceil(abs(old_raw) * SCALE_PCT_MAX / 100.0)),
                    CELL_SMALL_ABS_MARGIN,
                )
                if abs(new_raw - old_raw) > margin:
                    raise HondaKeihinK64Error(
                        f"edit[{idx}] delta {new_raw - old_raw:+d} exceeds +-{margin} "
                        f"(+-{SCALE_PCT_MAX:.0f}% / min +-{CELL_SMALL_ABS_MARGIN})"
                    )
            _claim(off, spec.elem_bytes, f"{spec.name}[{row},{col}]")
            if new_raw != old_raw:
                _write_elem(out, off, spec.elem_bytes, new_raw)
                changed_cells += 1
            applied.append({
                "kind": "cell", "map": spec.name, "row": row, "col": col,
                "before": old_raw, "after": new_raw,
            })

        elif kind == "scale":
            extra = set(ed) - {"kind", "map", "pct"}
            if extra:
                raise HondaKeihinK64Error(f"edit[{idx}] unknown scale fields: {sorted(extra)}")
            if spec.category not in SCALE_CATEGORIES:
                raise HondaKeihinK64Error(
                    f"edit[{idx}] kind='scale' is not allowed on {spec.category!r} maps"
                )
            pct = _require_num(ed.get("pct"), f"edit[{idx}].pct")
            if not (-SCALE_PCT_MAX <= pct <= SCALE_PCT_MAX):
                raise HondaKeihinK64Error(
                    f"edit[{idx}].pct {pct} outside +-{SCALE_PCT_MAX:.0f}%"
                )
            _claim(spec.z_address, spec.byte_size, spec.name)
            factor = 1.0 + pct / 100.0
            hi = _max_raw_for(spec)
            delta_cnt = 0
            for i in range(spec.cells):
                off = spec.z_address + i * spec.elem_bytes
                old_raw = _read_elem(out, off, spec.elem_bytes)
                new_raw = max(0, min(hi, _round_half_away(old_raw * factor)))
                if new_raw != old_raw:
                    _write_elem(out, off, spec.elem_bytes, new_raw)
                    changed_cells += 1
                    delta_cnt += 1
            applied.append({"kind": "scale", "map": spec.name, "pct": pct, "changed_cells": delta_cnt})

        elif kind == "offset":
            extra = set(ed) - {"kind", "map", "delta_raw"}
            if extra:
                raise HondaKeihinK64Error(f"edit[{idx}] unknown offset fields: {sorted(extra)}")
            if spec.category not in OFFSET_CATEGORIES:
                raise HondaKeihinK64Error(
                    f"edit[{idx}] kind='offset' is allowed on ignition/SOI maps only"
                )
            delta = _require_int(ed.get("delta_raw"), f"edit[{idx}].delta_raw")
            lim = SOI_DELTA_MAX if spec.category == "soi" else IGN_DELTA_MAX
            if not (-lim <= delta <= lim):
                raise HondaKeihinK64Error(f"edit[{idx}].delta_raw {delta} exceeds +-{lim}")
            _claim(spec.z_address, spec.byte_size, spec.name)
            hi = _max_raw_for(spec)
            delta_cnt = 0
            for i in range(spec.cells):
                off = spec.z_address + i * spec.elem_bytes
                old_raw = _read_elem(out, off, spec.elem_bytes)
                new_raw = max(0, min(hi, old_raw + delta))
                if new_raw != old_raw:
                    _write_elem(out, off, spec.elem_bytes, new_raw)
                    changed_cells += 1
                    delta_cnt += 1
            applied.append({
                "kind": "offset", "map": spec.name, "delta_raw": delta, "changed_cells": delta_cnt,
            })

        elif kind == "rev_limit":
            extra = set(ed) - {"kind", "map", "resume_rpm", "cut_rpm"}
            if extra:
                raise HondaKeihinK64Error(f"edit[{idx}] unknown rev_limit fields: {sorted(extra)}")
            if spec.category != "rev_limit_pair":
                raise HondaKeihinK64Error(
                    f"edit[{idx}] kind='rev_limit' requires a rev_limit_pair map, got {spec.name!r}"
                )
            res_rpm = _require_int(ed.get("resume_rpm"), f"edit[{idx}].resume_rpm")
            cut_rpm = _require_int(ed.get("cut_rpm"), f"edit[{idx}].cut_rpm")
            if not (REV_LIMIT_MIN_RPM <= res_rpm < cut_rpm <= REV_LIMIT_MAX_RPM):
                raise HondaKeihinK64Error(
                    f"edit[{idx}] rev_limit ({res_rpm}, {cut_rpm}) must satisfy "
                    f"{REV_LIMIT_MIN_RPM} <= resume < cut <= {REV_LIMIT_MAX_RPM}"
                )
            if cut_rpm - res_rpm < REV_LIMIT_MIN_HYST_RPM:
                raise HondaKeihinK64Error(
                    f"edit[{idx}] hysteresis {cut_rpm - res_rpm} RPM < {REV_LIMIT_MIN_HYST_RPM} RPM"
                )
            old_res, old_cut = struct.unpack_from(">HH", out, spec.z_address)
            if (
                abs(res_rpm - old_res) > REV_LIMIT_DELTA_MAX_RPM
                or abs(cut_rpm - old_cut) > REV_LIMIT_DELTA_MAX_RPM
            ):
                raise HondaKeihinK64Error(
                    f"edit[{idx}] rev_limit step exceeds +-{REV_LIMIT_DELTA_MAX_RPM} RPM "
                    f"(current {old_res}/{old_cut})"
                )
            _claim(spec.z_address, 4, spec.name)
            if res_rpm != old_res:
                struct.pack_into(">H", out, spec.z_address, res_rpm)
                changed_cells += 1
            if cut_rpm != old_cut:
                struct.pack_into(">H", out, spec.z_address + 2, cut_rpm)
                changed_cells += 1
            applied.append({
                "kind": "rev_limit", "map": spec.name,
                "before": [old_res, old_cut], "after": [res_rpm, cut_rpm],
            })

        elif kind == "speed_limit":
            extra = set(ed) - {"kind", "map", "resume_raw", "cut_raw"}
            if extra:
                raise HondaKeihinK64Error(f"edit[{idx}] unknown speed_limit fields: {sorted(extra)}")
            if spec.category != "speed_limit_pair":
                raise HondaKeihinK64Error(
                    f"edit[{idx}] kind='speed_limit' requires a speed_limit_pair map, got {spec.name!r}"
                )
            res_raw = _require_int(ed.get("resume_raw"), f"edit[{idx}].resume_raw")
            cut_raw = _require_int(ed.get("cut_raw"), f"edit[{idx}].cut_raw")
            if not (SPEED_LIMIT_MIN_RAW <= res_raw < cut_raw <= SPEED_LIMIT_MAX_RAW):
                raise HondaKeihinK64Error(
                    f"edit[{idx}] speed_limit ({res_raw}, {cut_raw}) must satisfy "
                    f"{SPEED_LIMIT_MIN_RAW} <= resume < cut <= {SPEED_LIMIT_MAX_RAW}"
                )
            if cut_raw - res_raw < SPEED_LIMIT_MIN_HYST_RAW:
                raise HondaKeihinK64Error(
                    f"edit[{idx}] speed hysteresis {cut_raw - res_raw} < {SPEED_LIMIT_MIN_HYST_RAW}"
                )
            old_res, old_cut = struct.unpack_from(">HH", out, spec.z_address)
            if (
                abs(res_raw - old_res) > SPEED_LIMIT_DELTA_MAX_RAW
                or abs(cut_raw - old_cut) > SPEED_LIMIT_DELTA_MAX_RAW
            ):
                raise HondaKeihinK64Error(
                    f"edit[{idx}] speed_limit step exceeds +-{SPEED_LIMIT_DELTA_MAX_RAW} "
                    f"(current {old_res}/{old_cut})"
                )
            _claim(spec.z_address, 4, spec.name)
            if res_raw != old_res:
                struct.pack_into(">H", out, spec.z_address, res_raw)
                changed_cells += 1
            if cut_raw != old_cut:
                struct.pack_into(">H", out, spec.z_address + 2, cut_raw)
                changed_cells += 1
            applied.append({
                "kind": "speed_limit", "map": spec.name,
                "before": [old_res, old_cut], "after": [res_raw, cut_raw],
            })

        elif kind == "scalar":
            extra = set(ed) - {"kind", "map", "raw"}
            if extra:
                raise HondaKeihinK64Error(f"edit[{idx}] unknown scalar fields: {sorted(extra)}")
            if spec.category not in SCALAR_CATEGORIES:
                raise HondaKeihinK64Error(
                    f"edit[{idx}] kind='scalar' requires a single-scalar map, got {spec.name!r}"
                )
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            old_raw = _read_elem(out, spec.z_address, 2)
            if spec.category == "rev_limit_scalar":
                if not (REV_LIMIT_MIN_RPM <= new_raw <= REV_LIMIT_MAX_RPM):
                    raise HondaKeihinK64Error(
                        f"edit[{idx}].raw {new_raw} outside {REV_LIMIT_MIN_RPM}..{REV_LIMIT_MAX_RPM}"
                    )
                if abs(new_raw - old_raw) > REV_LIMIT_DELTA_MAX_RPM:
                    raise HondaKeihinK64Error(
                        f"edit[{idx}] step exceeds +-{REV_LIMIT_DELTA_MAX_RPM} RPM (current {old_raw})"
                    )
            else:
                if not (SPEED_LIMIT_MIN_RAW <= new_raw <= SPEED_LIMIT_MAX_RAW):
                    raise HondaKeihinK64Error(
                        f"edit[{idx}].raw {new_raw} outside {SPEED_LIMIT_MIN_RAW}..{SPEED_LIMIT_MAX_RAW}"
                    )
                if abs(new_raw - old_raw) > SPEED_LIMIT_DELTA_MAX_RAW:
                    raise HondaKeihinK64Error(
                        f"edit[{idx}] step exceeds +-{SPEED_LIMIT_DELTA_MAX_RAW} (current {old_raw})"
                    )
            _claim(spec.z_address, 2, spec.name)
            if new_raw != old_raw:
                struct.pack_into(">H", out, spec.z_address, new_raw)
                changed_cells += 1
            applied.append({
                "kind": "scalar", "map": spec.name, "before": old_raw, "after": new_raw,
            })

        else:
            raise HondaKeihinK64Error(
                f"edit[{idx}] unsupported kind {kind!r}; expected "
                "'cell', 'scale', 'offset', 'rev_limit', 'speed_limit', or 'scalar'"
            )

    repaired = _cs.repair_honda_keihin(bytes(out))
    # Paranoid invariants: bootloader untouched, bypass bit untouched, upper half untouched,
    # and only claimed bytes + checksum byte changed.
    if repaired[:BOOT_END] != data[:BOOT_END]:
        raise HondaKeihinK64Error("internal guard: bootloader region changed")
    if repaired[prof.bypass_offset] != data[prof.bypass_offset]:
        raise HondaKeihinK64Error("internal guard: bypass flag byte changed")
    if prof.half_populated and any(b != 0xFF for b in repaired[HALF_SIZE:]):
        raise HondaKeihinK64Error("internal guard: upper 512 KiB modified on half-1 MiB image")
    allowed = touched | {prof.checksum_offset}
    changed_bytes = 0
    for i in range(FLASH_SIZE):
        if repaired[i] != data[i]:
            if i not in allowed:
                raise HondaKeihinK64Error(f"internal guard: unexpected byte change at 0x{i:05X}")
            changed_bytes += 1

    post = verify_image(repaired)
    if not post.ok:
        raise HondaKeihinK64Error(
            f"post-repair verification failed: {post.blocked_reason or 'unknown error'}"
        )

    out_sha = hashlib.sha256(repaired).hexdigest()
    return BuildResult(
        output_bytes=repaired,
        source_sha256=src_sha,
        output_sha256=out_sha,
        ecu_id=prof.ecu_id,
        sw_id=prof.sw_id,
        part_number=prof.part_number,
        model=prof.model,
        checksum_offset=prof.checksum_offset,
        checksum_before=data[prof.checksum_offset],
        checksum_after=repaired[prof.checksum_offset],
        changed_cells=changed_cells,
        changed_bytes=changed_bytes,
        byte_identical_to_source=(changed_bytes == 0),
        applied_edits=tuple(applied),
    )


def export_xdf(
    raw: bytes | bytearray | memoryview,
    *,
    title: str | None = None,
) -> str:
    """Export a clean-room TunerPro 1.60 XDF for a verified K64 image."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaKeihinK64Error(rep.blocked_reason or "cannot export XDF for unverified image")
    prof = rep.profile
    def_title = title or f"{prof.model} — {prof.part_number} ({prof.sw_id})"
    lines = [
        "<!-- Clean-room GuzziOnBoard export; addresses verified against SH-2A machine code. -->",
        '<XDFFORMAT version="1.60">',
        "  <XDFHEADER>",
        "    <flags>0x1</flags>",
        "    <fileversion>1.0</fileversion>",
        f"    <deftitle>{_xml_escape(def_title)}</deftitle>",
        (
            "    <description>"
            f"{_xml_escape(prof.mcu + '; ' + prof.csum_loop_note + ' Offline only (hardware_tested=false).')}"
            "</description>"
        ),
        "    <author>GuzziOnBoard</author>",
        "    <baseoffset offset=\"0\" subtract=\"0\" />",
        (
            '    <DEFAULTS datasizeinbits="16" sigdigits="0" outputtype="1" '
            'signed="0" lsbfirst="0" float="0" />'
        ),
        (
            f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{FLASH_SIZE:X}" '
            'regionflags="0x0" name="Flash" desc="SH7058 1 MiB flash" />'
        ),
        "  </XDFHEADER>",
    ]

    uid = 1
    for spec in prof.maps:
        if spec.category in SCALAR_CATEGORIES:
            lines.extend([
                f'  <XDFCONSTANT uniqueid="0x{uid:X}">',
                f"    <title>{_xml_escape(spec.name)}</title>",
                f"    <description>{_xml_escape(spec.note)}</description>",
                (
                    f'    <EMBEDDEDDATA mmedaddress="0x{spec.z_address:X}" '
                    f'mmedelementsizebits="{spec.elem_bytes * 8}" '
                    'mmedtypeflags="0x00" mmedmajorstridebits="0" mmedminorstridebits="0" />'
                ),
                f"    <units>{_xml_escape(spec.z_unit)}</units>",
                "    <outputtype>1</outputtype>",
                "    <decimalpl>0</decimalpl>",
                '    <MATH equation="X"><VAR id="X" /></MATH>',
                "  </XDFCONSTANT>",
            ])
            uid += 1
            continue

        x_info = _axis_info(prof, spec.x_kind)
        y_info = _axis_info(prof, spec.y_kind)
        lines.extend([
            f'  <XDFTABLE uniqueid="0x{uid:X}" flags="0x0">',
            f"    <title>{_xml_escape(spec.name)}</title>",
            f"    <description>{_xml_escape(spec.note)}</description>",
            '    <XDFAXIS id="x" uniqueid="0x0">',
            (
                f'      <EMBEDDEDDATA mmedaddress="0x{x_info[0]:X}" '
                f'mmedelementsizebits="16" mmedcolcount="{spec.cols}" '
                'mmedtypeflags="0x00" mmedmajorstridebits="16" mmedminorstridebits="0" />'
                if x_info
                else f'      <EMBEDDEDDATA mmedelementsizebits="16" mmedcolcount="{spec.cols}" '
                'mmedmajorstridebits="0" mmedminorstridebits="0" />'
            ),
            f"      <indexcount>{spec.cols}</indexcount>",
            f"      <units>{_xml_escape(x_info[2] if x_info else 'idx')}</units>",
            '      <datatype>0</datatype><unittype>0</unittype><DALINK index="0" />',
            '      <MATH equation="X"><VAR id="X" /></MATH>',
        ])
        if not x_info:
            for c_idx in range(spec.cols):
                lbl = (
                    ("resume", "cut")[c_idx]
                    if spec.category in PAIR_CATEGORIES
                    else str(c_idx)
                )
                lines.append(f'      <LABEL index="{c_idx}" value="{lbl}" />')
        lines.extend([
            "    </XDFAXIS>",
            '    <XDFAXIS id="y" uniqueid="0x0">',
            (
                f'      <EMBEDDEDDATA mmedaddress="0x{y_info[0]:X}" '
                f'mmedelementsizebits="16" mmedrowcount="{spec.rows}" '
                'mmedtypeflags="0x00" mmedmajorstridebits="16" mmedminorstridebits="0" />'
                if y_info
                else f'      <EMBEDDEDDATA mmedelementsizebits="16" mmedrowcount="{spec.rows}" '
                'mmedmajorstridebits="0" mmedminorstridebits="0" />'
            ),
            f"      <indexcount>{spec.rows}</indexcount>",
            f"      <units>{_xml_escape(y_info[2] if y_info else 'idx')}</units>",
            '      <datatype>0</datatype><unittype>0</unittype><DALINK index="0" />',
            '      <MATH equation="X"><VAR id="X" /></MATH>',
        ])
        if not y_info:
            for r_idx in range(spec.rows):
                lines.append(f'      <LABEL index="{r_idx}" value="{r_idx}" />')
        lines.extend([
            "    </XDFAXIS>",
            '    <XDFAXIS id="z">',
            (
                f'      <EMBEDDEDDATA mmedaddress="0x{spec.z_address:X}" '
                f'mmedelementsizebits="{spec.elem_bytes * 8}" '
                f'mmedrowcount="{spec.rows}" mmedcolcount="{spec.cols}" '
                'mmedtypeflags="0x00" mmedmajorstridebits="0" mmedminorstridebits="0" />'
            ),
            "      <decimalpl>0</decimalpl><min>0</min>"
            f"<max>{_max_raw_for(spec)}</max><outputtype>1</outputtype>",
            f"      <units>{_xml_escape(spec.z_unit)}</units>",
            '      <MATH equation="X"><VAR id="X" /></MATH>',
            "    </XDFAXIS>",
            "  </XDFTABLE>",
        ])
        uid += 1

    lines.append("</XDFFORMAT>")
    return "\n".join(lines) + "\n"


def format_report(report: dict[str, Any]) -> str:
    """Render a compact human-readable inspection summary."""
    v = report["verification"]
    p = report["profile"]
    lines = [
        f"Honda Keihin K64: {p['part_number']} ({p['sw_id']}) — {p['model']}",
        f"  MCU:      {p['mcu']}",
        f"  SHA-256:  {v['sha256']} ({'matches stock pin' if p['matches_reference_sha256'] else 'differs from stock pin'})",
        f"  Checksum: {v['checksum_layout']} @{v['checksum_offset']} = {v['stored_checksum']} "
        f"(boot_ok={v['boot_ok']}, app_ok={v['app_ok']}, bypass_ok={v['bypass_ok']}, ok={v['ok']})",
        f"  Maps:     {len(report['maps'])} entries (offline only; flash_ready=False, hardware_tested=False)",
    ]
    if v["blocked_reason"]:
        lines.append(f"  Blocked:  {v['blocked_reason']}")
    for m in report["maps"]:
        shape = f"{m['rows']}x{m['cols']}"
        lines.append(
            f"    {m['z_offset']}  {shape:>5s}  u{m['elem_bytes'] * 8:<2d}be  "
            f"{m['name']:<24s}  {m['raw_range'][0]}..{m['raw_range'][1]} {m['z_unit']}"
        )
    return "\n".join(lines)
