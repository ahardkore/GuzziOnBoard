"""Offline Honda Keihin CBR1000RR Fireblade SC77 (``38770-MKF*``, SH7058, 1 MiB) editor.

Clean-room, stdlib-only verifier, inspector, bounded calibration editor, and
TunerPro 1.60 XDF exporter for 1 MiB (``0x100000``) big-endian Renesas
SH7058 / SH-2 flash readouts of the Honda CBR1000RR Fireblade (SC77, 2017-2019).

Supported verified calibrations (keyed by ``(sw_id, ecm_id)``; zero binaries or
upstream XDFs bundled):
  * ``38770-MKF-D43`` (``MKFA20A\\0`` at ``0xFFF5C``, ECMID ``0102490101`` at
    ``0x7C745``, 143 editable entries).
  * ``38770-MKF-L13`` (``MKFA20A\\0`` at ``0xFFF5C``, ECMID ``0102480501`` at
    ``0x7C745``, byte-identical code ``[0x00000, 0x5BD28)`` to ``D43``, 143
    editable entries). Note: matches ``HONDA_SOURCE_CONFLICTS`` in
    :mod:`guzzionboard.protocol.honda_cbr600rr` — the corpus-named
    ``38770-MKF-L13.bin`` carries ECMID ``0102480501`` (associated with
    ``38770-MKF-L02`` in external tables) rather than ``0102490501``.
  * ``38770-MKFA-D72`` (``MKFA209\\0`` at ``0xFFF5C``, ECMID ``0102850111`` at
    ``0x7C749``, uniform ``+4`` data shift vs ``D43``, 143 editable entries;
    SHA-256 matches ``guzzionboard/catalog/honda_keihin_corpus.json``).
  * ``38770-MKF-TK2`` (``MKFG104 `` at ``0xFFF5C``, ECMID ``0103380D01`` at
    ``0x83AB9``, restricted-rev/torque 2019 build with 12,900/13,000 RPM main
    limiters and a 7-entry per-gear ignition-ceiling fallback table, 149
    editable entries).

Checksum architecture (verified directly in SH-2 machine code across all 4 bins):
  * Bootloader (``0x0127C..0x013BC``): sums ``[0x00000, 0x08000)`` mod 256 and
    halts with ``0xC301`` if non-zero (no bypass bit). Strictly read-only; repair
    is refused if the bootloader byte sum is non-zero.
  * Application (``0x08E14..0x08F64``): sums ``[0x08000, 0x100000)`` mod 256 and
    halts with ``0xC300`` unless bit 7 (``0x80``) of the calibration flag byte
    (referenced at ``0x08F38``, literal ``0x08F54``; stock value ``0x7D``) is set.
    This module requires bit 7 == 0 and never exposes or modifies that byte.
  * Repair delegates the single-byte rewrite at ``0xFFFF8`` (layout
    ``tail-end-8-aaaa``) to
    :func:`guzzionboard.ecu_image_checksums.repair_honda_keihin` only after
    verifying the bootloader sum, envelope, and bypass bit.

Clean-room provenance & exclusions:
  * External stock dumps are pinned by SHA-256 against the MIT mirror
    ``kaivyy/ApexECUVault`` commit ``9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b``
    (``01_MOTORCYCLES/HONDA/CBR_SPORT/CBR1000RR_FIREBLADE/38770-MKF-*.bin``).
    No public SC77 XDF was used (the ~16.7 KiB ``HONDA_38770-MKF*.xdf`` entries
    in that mirror are generic 0x84 templates). Every axis, ROM pointer table,
    direct map, and scalar is verified directly from SH-2
    ``mov.l @(disp*4, PC), rN`` instructions and pointer-table slots at load time.
  * Unreachable ``eb4``/``eb5`` slots (indices 18..29 of each 30-entry Power-mode
    pointer table) are verified unreachable via the ``EB`` bounds bytes ``[1, 3]``
    and excluded. Checksum-bypass flag, ECMID bytes, bootloader flash, emissions
    (PAIR/O2) or immobilizer switches, and unverified speed/fan thresholds are
    excluded.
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
UPSTREAM_LICENSE_NOTE = (
    "MIT mirror (ApexECUVault); clean-room SH-2 disassembly (no public XDF used; "
    "no proprietary binaries or K-Line/CAN flash routines bundled)"
)

FLASH_SIZE = 0x100000  # 1,048,576 bytes (SH7058 / SH-2)
BOOT_END = 0x8000      # 32,768 bytes (read-only bootloader)

EXPECTED_RESET_PC = 0x00001000
EXPECTED_RESET_SP = 0xFFFF1000
EXPECTED_MANUAL_RESET_PC = 0x00008C34

BOOT_LOOP_PC = 0x0127C
BOOT_LOOP_PREFIX = bytes.fromhex("d043d144d3426406")
BOOT_FAULT_LIT = 0x013B4
BOOT_FAULT_CODE = 0xC301

APP_LOOP_PC = 0x08E14
APP_LOOP_PREFIX = bytes.fromhex("d043d144d3446406")
APP_BYPASS_PC = 0x08F38
APP_BYPASS_PREFIX = bytes.fromhex("d0066000d10620188b10")
APP_MASK_PC = 0x08F3C
APP_FAULT_LIT = 0x08F5C
APP_FAULT_CODE = 0xC300
BYPASS_BIT_MASK = 0x80

TAIL_HEADER_OFFSET = 0xFFF50
TAIL_HEADER_MAGIC = bytes.fromhex("000000000000010000bd00ff")
SW_ID_OFFSET = 0xFFF5C
CHECKSUM_OFFSET = 0xFFFF8
TAIL_SUFFIX = bytes.fromhex("ffffffaaaaaaaa")
CHECKSUM_LAYOUT = "tail-end-8-aaaa"
ECMID_REL_OFFSET = 0x0E
ECMID_SUFFIX = bytes.fromhex("0020202020")

# Verified mode bounds at the 5-mode TBW selector (P in [1, 5], EB in [1, 3]).
EXPECTED_POWER_MIN = 1
EXPECTED_POWER_MAX = 5
EXPECTED_EB_MIN = 1
EXPECTED_EB_MAX = 3

# Firmware-verified ignition clamp [0, 1023] (0x14E46, 0x161BE, 0x2E18A on D43).
IGN_MAX_RAW = 1023
# Rider torque-demand / torque-ceiling raw u16be cap (stock P1 max 13469, ceiling 13669).
TORQUE_MAX_RAW = 16384

# Conservative offline edit bounds (never widens beyond storage width).
SCALE_PCT_MAX = 25.0
CELL_SMALL_ABS_MARGIN = 64
IGN_DELTA_MAX = 96

REV_LIMIT_MIN_RPM = 6000
REV_LIMIT_MAX_RPM = 15500
REV_LIMIT_DELTA_MAX_RPM = 1500
REV_LIMIT_MIN_HYST_RPM = 50

REV_IGN_OFFSET_MIN_RPM = 0
REV_IGN_OFFSET_MAX_RPM = 1500
REV_IGN_OFFSET_DELTA_MAX_RPM = 500

MAP_STRIDE_38X25 = 38 * 25 * 2  # 1900 = 0x76C
MAP_STRIDE_38X1 = 38 * 2        # 76 = 0x4C
MAP_STRIDE_18X29 = 18 * 29 * 2  # 1044 = 0x414
GEAR_SLOTS = ("n", "g1", "g2", "g3", "g4", "g5", "g6")

MAP_CATEGORIES = frozenset({
    "fuel", "ign", "ign_gear_limit", "ign_ceil", "tbw_torque", "torque_limit",
})
SCALE_CATEGORIES = frozenset({"fuel", "tbw_torque", "torque_limit"})
OFFSET_CATEGORIES = frozenset({"ign", "ign_gear_limit", "ign_ceil"})
PAIR_CATEGORIES = frozenset({"rev_limit_pair"})
SCALAR_CATEGORIES = frozenset({"rev_limit_scalar", "rev_limit_offset"})


class HondaKeihinMkfError(ValueError):
    """Raised when an MKF image, verification gate, or edit is invalid."""


@dataclass(frozen=True)
class AxisSpec:
    name: str
    address: int
    count: int
    elem_bytes: int
    unit: str
    code_ref: int


@dataclass(frozen=True)
class MapSpec:
    name: str
    category: str
    z_address: int
    rows: int
    cols: int
    elem_bytes: int
    x_axis: str | None
    y_axis: str | None
    z_unit: str
    code_refs: tuple[int, ...] = ()
    ptr_slot: int | None = None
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
class ByteRefCheck:
    label: str
    address: int
    code_ref: int
    expected: int | None = None


@dataclass(frozen=True)
class CalibrationProfile:
    ecu_id: str
    part_number: str
    sw_id: str
    sw_id_raw: bytes
    ecm_id: str
    ecm_id_raw: bytes
    ecm_id_note: str
    source_conflict: bool
    model: str
    years: str
    mcu: str
    region: str
    mikrth_offset: int
    bypass_offset: int
    sw_id_code_ref: int
    ign_thresh_offset: int
    byte_refs: tuple[ByteRefCheck, ...]
    axes: tuple[AxisSpec, ...]
    ptr_tables: tuple[PtrTableCheck, ...]
    maps: tuple[MapSpec, ...]
    reference_sha256: str
    reference_md5: str
    reference_checksum: int
    csum_loop_note: str

    @property
    def ecm_id_offset(self) -> int:
        return self.bypass_offset + ECMID_REL_OFFSET

    @property
    def map_by_name(self) -> dict[str, MapSpec]:
        return {m.name: m for m in self.maps}

    @property
    def axis_by_name(self) -> dict[str, AxisSpec]:
        return {a.name: a for a in self.axes}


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
    ecm_id: str | None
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
            "ecm_id": self.ecm_id,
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
    ecm_id: str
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
            "ecm_id": self.ecm_id,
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


def _build_profile(
    *,
    part_number: str,
    sw_id_raw: bytes,
    ecm_id_hex: str,
    ecm_id_note: str,
    source_conflict: bool,
    model: str,
    years: str,
    region: str,
    data: dict[str, int],
    refs: dict[str, int],
    ign_bank_notes: tuple[str, str, str],
    rev_stock_note: str,
    reference_sha256: str,
    reference_md5: str,
    reference_checksum: int,
    ic_fb_is_ptr_table: bool = False,
) -> CalibrationProfile:
    """Build a verified SC77 MKF calibration profile from SH-2-verified offsets and PCs."""
    axes = (
        AxisSpec("rpm_38", data["rpm_38"], 38, 2, "RPM", refs["rpm_38"]),
        AxisSpec("tps_25", data["tps_25"], 25, 2, "raw", refs["tps_25"]),
        AxisSpec("map_25", data["map_25"], 25, 1, "raw", refs["map_25"]),
        AxisSpec("ic_rpm_38", data["ic_rpm_38"], 38, 2, "RPM", refs["ic_rpm_38"]),
        AxisSpec("ic_tps_25", data["ic_tps_25"], 25, 2, "raw", refs["ic_tps_25"]),
        AxisSpec("tbw_rpm_18", data["tbw_rpm_18"], 18, 2, "RPM", refs["tbw_rpm_18"]),
        AxisSpec("tbw_aps_29", data["tbw_aps_29"], 29, 2, "raw", refs["tbw_aps_29"]),
        AxisSpec("tl_rpm_38", data["tl_rpm_38"], 38, 2, "RPM", refs["tl_rpm_38"]),
        AxisSpec("tl_x_25", data["tl_x_25"], 25, 2, "raw", refs["tl_x_25"]),
    )

    byte_refs = (
        ByteRefCheck("power_min", data["p_min"], refs["p_min"], EXPECTED_POWER_MIN),
        ByteRefCheck("power_max", data["p_max"], refs["p_max"], EXPECTED_POWER_MAX),
        ByteRefCheck("eb_min", data["eb_min"], refs["eb_min"], EXPECTED_EB_MIN),
        ByteRefCheck("eb_max", data["eb_max"], refs["eb_max"], EXPECTED_EB_MAX),
        ByteRefCheck("ign_thresh_0", data["ign_thresh"], refs["ign_thresh_0"]),
        ByteRefCheck("ign_thresh_1", data["ign_thresh"] + 1, refs["ign_thresh_1"]),
        ByteRefCheck("ign_thresh_2", data["ign_thresh"] + 2, refs["ign_thresh_2"]),
        ByteRefCheck("ign_thresh_3", data["ign_thresh"] + 3, refs["ign_thresh_3"]),
    )

    ptr_tables: list[PtrTableCheck] = []
    maps: list[MapSpec] = []

    # 1. Primary Fuel (4 speed-density MAP x RPM + 4 alpha-N TPS x RPM)
    for cyl in range(1, 5):
        addr = data["fuel_map_base"] + (cyl - 1) * MAP_STRIDE_38X25
        maps.append(MapSpec(
            f"fuel_map_cyl{cyl}", "fuel", addr, 38, 25, 2, "map_25", "rpm_38", "raw",
            code_refs=(refs[f"fuel_map_cyl{cyl}"],),
            note=(
                f"Primary speed-density fuel map, cylinder {cyl} "
                "(25-pt u8 MAP x 38-pt u16be RPM; raw u16be)."
            ),
        ))
    for cyl in range(1, 5):
        addr = data["fuel_tps_base"] + (cyl - 1) * MAP_STRIDE_38X25
        maps.append(MapSpec(
            f"fuel_tps_cyl{cyl}", "fuel", addr, 38, 25, 2, "tps_25", "rpm_38", "raw",
            code_refs=(refs[f"fuel_tps_cyl{cyl}"],),
            note=(
                f"Primary alpha-N fuel map, cylinder {cyl} "
                "(25-pt u16be TPS x 38-pt u16be RPM; raw u16be)."
            ),
        ))

    # 2. Main Ignition (3 banks x 4 cylinders + 2 single alt maps + 1D fallback curve)
    for bank in range(1, 4):
        pbase = data[f"ign_b{bank}_ptr"]
        bbase = data["ign_base"] + (bank - 1) * 4 * MAP_STRIDE_38X25
        entries = tuple(bbase + (cyl - 1) * MAP_STRIDE_38X25 for cyl in range(1, 5))
        ptr_tables.append(PtrTableCheck(f"ign_bank{bank}_ptrs", pbase, refs[f"ign_b{bank}"], entries))
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"ign_bank{bank}_cyl{cyl}", "ign", entries[cyl - 1], 38, 25, 2,
                "tps_25", "rpm_38", "raw",
                ptr_slot=pbase + (cyl - 1) * 4,
                note=(
                    f"Main ignition bank {bank}, cyl {cyl} (raw u16be, clamped 0..1023). "
                    f"{ign_bank_notes[bank - 1]}"
                ),
            ))
    maps.extend([
        MapSpec(
            "ign_alt_1", "ign", data["ign_alt_1"], 38, 25, 2, "tps_25", "rpm_38", "raw",
            code_refs=(refs["ign_alt_1"],),
            note="Alternate direct-pointer ignition map 1 (raw u16be, clamped 0..1023).",
        ),
        MapSpec(
            "ign_alt_2", "ign", data["ign_alt_2"], 38, 25, 2, "tps_25", "rpm_38", "raw",
            code_refs=(refs["ign_alt_2"],),
            note="Alternate direct-pointer ignition map 2 (raw u16be, clamped 0..1023).",
        ),
        MapSpec(
            "ign_fallback_1d", "ign", data["ign_fb_1d"], 38, 1, 2, None, "rpm_38", "raw",
            code_refs=(refs["ign_fb_1d"],),
            note="Fallback 1D RPM ignition curve (38-pt u16be, clamped 0..1023).",
        ),
    ])

    # 3. Per-gear 1D ignition limit curves (N + G1..G6)
    igl_entries = tuple(data["igl_base"] + i * MAP_STRIDE_38X1 for i in range(7))
    ptr_tables.append(PtrTableCheck("ign_gear_limit_ptrs", data["igl_ptr"], refs["igl"], igl_entries))
    for i, slot in enumerate(GEAR_SLOTS):
        label = "neutral" if i == 0 else f"gear {i}"
        maps.append(MapSpec(
            f"ign_gear_limit_{slot}", "ign_gear_limit", igl_entries[i], 38, 1, 2,
            None, "rpm_38", "raw",
            ptr_slot=data["igl_ptr"] + i * 4,
            note=f"Per-gear 1D ignition limit curve, {label} (38-pt RPM, raw u16be, clamped 0..1023).",
        ))

    # 4. Per-gear 3D ignition advance ceilings (N + G1..G6 + fallback)
    ic_entries = tuple(data["ic_base"] + i * MAP_STRIDE_38X25 for i in range(7))
    ptr_tables.append(PtrTableCheck("ign_ceil_ptrs", data["ic_ptr"], refs["ic"], ic_entries))
    for i, slot in enumerate(GEAR_SLOTS):
        label = "neutral" if i == 0 else f"gear {i}"
        maps.append(MapSpec(
            f"ign_ceil_{slot}", "ign_ceil", ic_entries[i], 38, 25, 2,
            "ic_tps_25", "ic_rpm_38", "raw",
            ptr_slot=data["ic_ptr"] + i * 4,
            note=(
                f"Per-gear 3D ignition advance ceiling, {label} "
                "(min-clamped against active ignition, raw u16be, clamped 0..1023)."
            ),
        ))
    if ic_fb_is_ptr_table:
        ic_fb_entries = tuple(data["ic_fb_base"] + i * MAP_STRIDE_38X25 for i in range(7))
        ptr_tables.append(PtrTableCheck(
            "ign_ceil_fallback_ptrs", data["ic_fb_ptr"], refs["ic_fb"], ic_fb_entries,
        ))
        for i, slot in enumerate(GEAR_SLOTS):
            label = "neutral" if i == 0 else f"gear {i}"
            maps.append(MapSpec(
                f"ign_ceil_fallback_{slot}", "ign_ceil", ic_fb_entries[i], 38, 25, 2,
                "ic_tps_25", "ic_rpm_38", "raw",
                ptr_slot=data["ic_fb_ptr"] + i * 4,
                note=(
                    f"Per-gear 3D ignition ceiling fallback, {label} "
                    "(raw u16be, clamped 0..1023)."
                ),
            ))
    else:
        maps.append(MapSpec(
            "ign_ceil_fallback", "ign_ceil", data["ic_fb_base"], 38, 25, 2,
            "ic_tps_25", "ic_rpm_38", "raw",
            code_refs=(refs["ic_fb"],),
            note="Fallback 3D ignition advance ceiling (raw u16be, clamped 0..1023).",
        ))

    # 5. TBW rider torque-demand (5 Power modes x 3 active EB levels x 6 gears + N + fallback)
    for pmode in range(1, 6):
        pptr = data[f"tbw_p{pmode}_ptr"]
        pbase = data["tbw_base"] + (pmode - 1) * 30 * MAP_STRIDE_18X29
        # Verify all 30 contiguous slots (5 sub-levels x 6 gears); expose only active eb1..eb3.
        all_entries = tuple(pbase + slot * MAP_STRIDE_18X29 for slot in range(30))
        ptr_tables.append(PtrTableCheck(
            f"tbw_torque_p{pmode}_ptrs", pptr, refs[f"tbw_p{pmode}"], all_entries,
        ))
        for eb in range(1, 4):
            for gear in range(1, 7):
                tbl_idx = (eb - 1) * 6 + (gear - 1)
                maps.append(MapSpec(
                    f"tbw_torque_p{pmode}_eb{eb}_g{gear}", "tbw_torque",
                    all_entries[tbl_idx], 18, 29, 2, "tbw_aps_29", "tbw_rpm_18", "raw",
                    ptr_slot=pptr + tbl_idx * 4,
                    note=(
                        f"Rider torque-demand TBW map: Power {pmode}, EB {eb}, gear {gear} "
                        "(29-pt APS x 18-pt RPM; raw u16be, ~raw/128 Nm scale; "
                        "slots eb4..eb5 unreachable at stock EB max=3 and excluded)."
                    ),
                ))
    maps.extend([
        MapSpec(
            "tbw_torque_neutral", "tbw_torque", data["tbw_neutral"], 18, 29, 2,
            "tbw_aps_29", "tbw_rpm_18", "raw",
            code_refs=(refs["tbw_neutral"],),
            note="Rider torque-demand TBW map for Neutral (gear == 0; raw u16be).",
        ),
        MapSpec(
            "tbw_torque_fallback", "tbw_torque", data["tbw_fallback"], 18, 29, 2,
            "tbw_aps_29", "tbw_rpm_18", "raw",
            code_refs=(refs["tbw_fallback"],),
            note=(
                "Rider torque-demand TBW fallback map (selected on fault or out-of-range "
                "Power/EB/gear selector; raw u16be)."
            ),
        ),
    ])

    # 6. Per-gear torque-demand ceiling (min-clamped against rider torque demand)
    tl_entries = tuple(data["tl_base"] + i * MAP_STRIDE_38X25 for i in range(7))
    ptr_tables.append(PtrTableCheck("torque_limit_ptrs", data["tl_ptr"], refs["tl"], tl_entries))
    for i, slot in enumerate(GEAR_SLOTS):
        label = "neutral" if i == 0 else f"gear {i}"
        maps.append(MapSpec(
            f"torque_limit_{slot}", "torque_limit", tl_entries[i], 38, 25, 2,
            "tl_x_25", "tl_rpm_38", "raw",
            ptr_slot=data["tl_ptr"] + i * 4,
            note=(
                f"Per-gear torque-demand ceiling, {label} "
                "(25-pt u16be load/torque x 38-pt RPM; min-clamped against TBW request)."
            ),
        ))

    # 7. Rev limiters (3 scalar guards + 2 hysteresis pairs + ignition-cut offset)
    maps.extend([
        MapSpec(
            "rev_limit_1a", "rev_limit_scalar", data["rev1a"], 1, 1, 2, None, None, "RPM",
            code_refs=(refs["rev1a"],),
            note="Rev-limit threshold scalar 1a (cmp/hi guard; stock 13800 RPM).",
        ),
        MapSpec(
            "rev_limit_1b", "rev_limit_scalar", data["rev1a"] + 2, 1, 1, 2, None, None, "RPM",
            code_refs=(refs["rev1b"],),
            note="Rev-limit threshold scalar 1b (cmp/hi guard; stock 13800 RPM).",
        ),
        MapSpec(
            "rev_limit_1c", "rev_limit_scalar", data["rev1a"] + 4, 1, 1, 2, None, None, "RPM",
            code_refs=(refs["rev1c"],),
            note="Rev-limit threshold scalar 1c (cmp/hi guard; stock 13800 RPM).",
        ),
        MapSpec(
            "rev_limit_fuel", "rev_limit_pair", data["rev_fuel"], 1, 2, 2, None, None, "RPM",
            code_refs=(refs["rev_fuel_lo"], refs["rev_fuel_hi"]),
            note=f"Main fuel-cut rev limiter (resume, cut) hysteresis pair ({rev_stock_note}).",
        ),
        MapSpec(
            "rev_limit_cyl", "rev_limit_pair", data["rev_cyl"], 1, 2, 2, None, None, "RPM",
            code_refs=(refs["rev_cyl_lo"], refs["rev_cyl_hi"]),
            note=f"Per-cylinder fuel-cut rev limiter (resume, cut) pair ({rev_stock_note}).",
        ),
        MapSpec(
            "rev_limit_ign_offset", "rev_limit_offset", data["rev_ign_off"], 1, 1, 2,
            None, None, "RPM",
            code_refs=(refs["rev_ign_off"],),
            note=(
                "Ignition-cut rev-limiter offset added to rev_limit_fuel (stock +500 RPM; "
                "compared against instantaneous crank RPM)."
            ),
        ),
    ])

    sw_id = sw_id_raw.rstrip(b"\x00 ").decode("ascii")
    return CalibrationProfile(
        ecu_id=part_number,
        part_number=part_number,
        sw_id=sw_id,
        sw_id_raw=sw_id_raw,
        ecm_id=ecm_id_hex.lower(),
        ecm_id_raw=bytes.fromhex(ecm_id_hex),
        ecm_id_note=ecm_id_note,
        source_conflict=source_conflict,
        model=model,
        years=years,
        mcu="Renesas SH7058 / SH-2 (1 MiB, big-endian)",
        region=region,
        mikrth_offset=data["mikrth"],
        bypass_offset=data["bypass"],
        sw_id_code_ref=refs["sw_id"],
        ign_thresh_offset=data["ign_thresh"],
        byte_refs=byte_refs,
        axes=axes,
        ptr_tables=tuple(ptr_tables),
        maps=tuple(maps),
        reference_sha256=reference_sha256,
        reference_md5=reference_md5,
        reference_checksum=reference_checksum,
        csum_loop_note=(
            "Boot sum [0x00000,0x08000) mod 256 == 0 (0x0127C, halt 0xC301, read-only); "
            f"app sum [0x08000,0x100000) mod 256 == 0 (0x08E14, halt 0xC300, bypass "
            f"0x{data['bypass']:05X} bit 7 == 0); compensating byte at 0xFFFF8."
        ),
    )


_D43_DATA: dict[str, int] = {
    "mikrth": 0x70EC0,
    "bypass": 0x7C737,
    "tps_25": 0x5BE94,
    "map_25": 0x5BEC6,
    "rpm_38": 0x5BEE0,
    "fuel_map_base": 0x5BF2C,
    "fuel_tps_base": 0x5DCDC,
    "ign_thresh": 0x63C7C,
    "ign_fb_1d": 0x63C82,
    "ign_alt_1": 0x63CCE,
    "ign_alt_2": 0x6443A,
    "ign_b1_ptr": 0x57278,
    "ign_b2_ptr": 0x57288,
    "ign_b3_ptr": 0x57298,
    "ign_base": 0x64BA6,
    "igl_ptr": 0x5725C,
    "igl_base": 0x639FA,
    "ic_tps_25": 0x76840,
    "ic_rpm_38": 0x76872,
    "ic_ptr": 0x59798,
    "ic_base": 0x72CE0,
    "ic_fb_base": 0x760D4,
    "p_max": 0x7DE70,
    "p_min": 0x7DE71,
    "eb_max": 0x7DE74,
    "eb_min": 0x7DE75,
    "tbw_rpm_18": 0x8AF26,
    "tbw_aps_29": 0x8AF4A,
    "tbw_p1_ptr": 0x5B3C8,
    "tbw_p2_ptr": 0x5B440,
    "tbw_p3_ptr": 0x5B4B8,
    "tbw_p4_ptr": 0x5B530,
    "tbw_p5_ptr": 0x5B5A8,
    "tbw_base": 0x8AF84,
    "tbw_fallback": 0xB133C,
    "tbw_neutral": 0xB1750,
    "tl_rpm_38": 0xB1C44,
    "tl_x_25": 0xB1C90,
    "tl_ptr": 0x5B620,
    "tl_base": 0xB1CC2,
    "rev1a": 0x5FEF8,
    "rev_fuel": 0x5BD90,
    "rev_cyl": 0x60DC6,
    "rev_ign_off": 0x6A4C4,
}

_D43_REFS: dict[str, int] = {
    "sw_id": 0x2B3F4,
    "rpm_38": 0x0DB12,
    "tps_25": 0x0DB2E,
    "map_25": 0x0DB52,
    "fuel_tps_cyl1": 0x0DA04,
    "fuel_tps_cyl2": 0x0DA26,
    "fuel_tps_cyl3": 0x0DA42,
    "fuel_tps_cyl4": 0x0DA5E,
    "fuel_map_cyl1": 0x0DA7A,
    "fuel_map_cyl2": 0x0DA9C,
    "fuel_map_cyl3": 0x0DABA,
    "fuel_map_cyl4": 0x0DAD8,
    "ign_thresh_0": 0x16B26,
    "ign_thresh_1": 0x16B3A,
    "ign_thresh_2": 0x16B44,
    "ign_thresh_3": 0x16A82,
    "ign_fb_1d": 0x16BAC,
    "ign_alt_1": 0x16B20,
    "ign_alt_2": 0x16A96,
    "ign_b1": 0x16B5E,
    "ign_b2": 0x16B56,
    "ign_b3": 0x16B6E,
    "igl": 0x1618C,
    "ic_rpm_38": 0x2DEA6,
    "ic_tps_25": 0x2DEBA,
    "ic": 0x2E0B2,
    "ic_fb": 0x2DF9A,
    "p_min": 0x500D2,
    "p_max": 0x500E0,
    "eb_min": 0x500EE,
    "eb_max": 0x500FC,
    "tbw_rpm_18": 0x50094,
    "tbw_aps_29": 0x500AC,
    "tbw_p1": 0x501E0,
    "tbw_p2": 0x50190,
    "tbw_p3": 0x501A4,
    "tbw_p4": 0x501B8,
    "tbw_p5": 0x501CC,
    "tbw_neutral": 0x501EC,
    "tbw_fallback": 0x5023E,
    "tl_rpm_38": 0x513BE,
    "tl_x_25": 0x513A6,
    "tl": 0x513DA,
    "rev1a": 0x0F078,
    "rev1b": 0x0F3AA,
    "rev1c": 0x0F744,
    "rev_fuel_lo": 0x0D2E2,
    "rev_fuel_hi": 0x0D2E4,
    "rev_cyl_lo": 0x0FF0C,
    "rev_cyl_hi": 0x0FF0E,
    "rev_ign_off": 0x16E36,
}

_D72_DATA: dict[str, int] = {k: v + 4 for k, v in _D43_DATA.items()}
_D72_REFS: dict[str, int] = {
    **_D43_REFS,
    "sw_id": 0x2B3DC,
    "ic_rpm_38": 0x2DE8E,
    "ic_tps_25": 0x2DEA2,
    "ic": 0x2E09A,
    "ic_fb": 0x2DF82,
    "p_min": 0x500D6,
    "p_max": 0x500E4,
    "eb_min": 0x500F2,
    "eb_max": 0x50100,
    "tbw_rpm_18": 0x50098,
    "tbw_aps_29": 0x500B0,
    "tbw_p1": 0x501E4,
    "tbw_p2": 0x50194,
    "tbw_p3": 0x501A8,
    "tbw_p4": 0x501BC,
    "tbw_p5": 0x501D0,
    "tbw_neutral": 0x501F0,
    "tbw_fallback": 0x50242,
    "tl_rpm_38": 0x513C2,
    "tl_x_25": 0x513AA,
    "tl": 0x513DE,
}

_TK2_DATA: dict[str, int] = {
    "mikrth": 0x754D8,
    "bypass": 0x83AAB,
    "tps_25": 0x5EF7C,
    "map_25": 0x5EFAE,
    "rpm_38": 0x5EFC8,
    "fuel_map_base": 0x5F014,
    "fuel_tps_base": 0x60DC4,
    "ign_thresh": 0x670F0,
    "ign_fb_1d": 0x670F6,
    "ign_alt_1": 0x67142,
    "ign_alt_2": 0x678AE,
    "ign_b1_ptr": 0x5A08C,
    "ign_b2_ptr": 0x5A09C,
    "ign_b3_ptr": 0x5A0AC,
    "ign_base": 0x6801A,
    "igl_ptr": 0x5A070,
    "igl_base": 0x66E6E,
    "ic_tps_25": 0x7DBA4,
    "ic_rpm_38": 0x7DBD6,
    "ic_ptr": 0x5C5CC,
    "ic_base": 0x773BC,
    "ic_fb_ptr": 0x5C5E8,
    "ic_fb_base": 0x7A7B0,
    "p_max": 0x85485,
    "p_min": 0x85486,
    "eb_max": 0x85489,
    "eb_min": 0x8548A,
    "tbw_rpm_18": 0x92B1A,
    "tbw_aps_29": 0x92B3E,
    "tbw_p1_ptr": 0x5E2A0,
    "tbw_p2_ptr": 0x5E318,
    "tbw_p3_ptr": 0x5E390,
    "tbw_p4_ptr": 0x5E408,
    "tbw_p5_ptr": 0x5E480,
    "tbw_base": 0x92B78,
    "tbw_fallback": 0xB8F30,
    "tbw_neutral": 0xB9344,
    "tl_rpm_38": 0xB9838,
    "tl_x_25": 0xB9884,
    "tl_ptr": 0x5E4F8,
    "tl_base": 0xB98B6,
    "rev1a": 0x62FE0,
    "rev_fuel": 0x5EE78,
    "rev_cyl": 0x63EAE,
    "rev_ign_off": 0x6D938,
}

_TK2_REFS: dict[str, int] = {
    "sw_id": 0x2CE2C,
    "rpm_38": 0x0E4FA,
    "tps_25": 0x0E516,
    "map_25": 0x0E53A,
    "fuel_tps_cyl1": 0x0E3EC,
    "fuel_tps_cyl2": 0x0E40E,
    "fuel_tps_cyl3": 0x0E42A,
    "fuel_tps_cyl4": 0x0E446,
    "fuel_map_cyl1": 0x0E462,
    "fuel_map_cyl2": 0x0E484,
    "fuel_map_cyl3": 0x0E4A2,
    "fuel_map_cyl4": 0x0E4C0,
    "ign_thresh_0": 0x17BC6,
    "ign_thresh_1": 0x17BDA,
    "ign_thresh_2": 0x17BE4,
    "ign_thresh_3": 0x17B22,
    "ign_fb_1d": 0x17C4C,
    "ign_alt_1": 0x17BC0,
    "ign_alt_2": 0x17B36,
    "ign_b1": 0x17BFE,
    "ign_b2": 0x17BF6,
    "ign_b3": 0x17C0E,
    "igl": 0x1722C,
    "ic_rpm_38": 0x2F9EA,
    "ic_tps_25": 0x2F9FE,
    "ic": 0x2FC9C,
    "ic_fb": 0x2FAD2,
    "p_min": 0x52C76,
    "p_max": 0x52C84,
    "eb_min": 0x52C92,
    "eb_max": 0x52CA0,
    "tbw_rpm_18": 0x52C38,
    "tbw_aps_29": 0x52C50,
    "tbw_p1": 0x52D84,
    "tbw_p2": 0x52D34,
    "tbw_p3": 0x52D48,
    "tbw_p4": 0x52D5C,
    "tbw_p5": 0x52D70,
    "tbw_neutral": 0x52D90,
    "tbw_fallback": 0x52DE2,
    "tl_rpm_38": 0x53F7E,
    "tl_x_25": 0x53F66,
    "tl": 0x53F9A,
    "rev1a": 0x0FA80,
    "rev1b": 0x0FDB2,
    "rev1c": 0x1014C,
    "rev_fuel_lo": 0x0DCE2,
    "rev_fuel_hi": 0x0DCE4,
    "rev_cyl_lo": 0x10914,
    "rev_cyl_hi": 0x10916,
    "rev_ign_off": 0x17ED6,
}

PROFILES: tuple[CalibrationProfile, ...] = (
    _build_profile(
        part_number="38770-MKF-D43",
        sw_id_raw=b"MKFA20A\x00",
        ecm_id_hex="0102490101",
        ecm_id_note="Matches protocol/honda_cbr600rr.py ECMID table for 38770-MKF-D43.",
        source_conflict=False,
        model="Honda CBR1000RR Fireblade (SC77)",
        years="2017-2019",
        region="EU (ED)",
        data=_D43_DATA,
        refs=_D43_REFS,
        ign_bank_notes=(
            "Active at stock thresholds [255,255,2,0] for gear < 2 (N/G1).",
            "Active at stock thresholds [255,255,2,0] for gear >= 2 (G2..G6).",
            "Unreachable at stock thresholds [255,255,2,0] (requires gear >= 255).",
        ),
        rev_stock_note="stock 13700/13800 RPM",
        reference_sha256="abf8ae5762561da47370b4c33f85f0aa9b9c2d986f9afff7c603e8774b87a72c",
        reference_md5="89535f291af29628a042399cf16fc71b",
        reference_checksum=0x62,
    ),
    _build_profile(
        part_number="38770-MKF-L13",
        sw_id_raw=b"MKFA20A\x00",
        ecm_id_hex="0102480501",
        ecm_id_note=(
            "Source conflict (matches HONDA_SOURCE_CONFLICTS in protocol/honda_cbr600rr.py): "
            "the corpus-named 38770-MKF-L13.bin contains ECMID 0102480501 (listed as "
            "38770-MKF-L02 in external ID tables) rather than 0102490501. Shares identical "
            "code [0x00000, 0x5BD28) with 38770-MKF-D43."
        ),
        source_conflict=True,
        model="Honda CBR1000RR Fireblade (SC77)",
        years="2017-2019",
        region="US (AC; see ECMID note)",
        data=_D43_DATA,
        refs=_D43_REFS,
        ign_bank_notes=(
            "Active at stock thresholds [255,255,2,0] for gear < 2 (N/G1).",
            "Active at stock thresholds [255,255,2,0] for gear >= 2 (G2..G6).",
            "Unreachable at stock thresholds [255,255,2,0] (requires gear >= 255).",
        ),
        rev_stock_note="stock 13700/13800 RPM",
        reference_sha256="f9b0708f2580f202b9fe91fb79ea751c478b5cacb092a8e2cc20df126d6c168c",
        reference_md5="7804b6309b93a05c294b8639a826f2d2",
        reference_checksum=0x7E,
    ),
    _build_profile(
        part_number="38770-MKFA-D72",
        sw_id_raw=b"MKFA209\x00",
        ecm_id_hex="0102850111",
        ecm_id_note=(
            "Matches honda_keihin_corpus.json entry 38770-MKFA-D72 (mirrored as "
            "38770-MKF-D72.bin in ApexECUVault with identical SHA-256). Uniform +4 "
            "data shift vs MKFA20A."
        ),
        source_conflict=False,
        model="Honda CBR1000RR Fireblade SP / ABS (SC77)",
        years="2017-2018",
        region="EU (ED, MKFA-D72)",
        data=_D72_DATA,
        refs=_D72_REFS,
        ign_bank_notes=(
            "Active at stock thresholds [63,4,2,0] for gear < 2 (N/G1).",
            "Active at stock thresholds [63,4,2,0] for gear 2..3.",
            "Active at stock thresholds [63,4,2,0] for gear >= 4 (G4..G6).",
        ),
        rev_stock_note="stock 13700/13800 RPM",
        reference_sha256="6a30cf53047eb20c5f31579a7724086dcc546614fdae595173a9630c4186a865",
        reference_md5="536b4699bc61adc10a0210da4bf0b9c6",
        reference_checksum=0xE9,
    ),
    _build_profile(
        part_number="38770-MKF-TK2",
        sw_id_raw=b"MKFG104 ",
        ecm_id_hex="0103380d01",
        ecm_id_note=(
            "Matches 38770-MKF-TK2 (MKFG104, 2019 TH). Restricted-rev/torque build: "
            "12,900/13,000 RPM main limiters, tbw_rpm_18 capped at 11,000 RPM, and a "
            "7-entry per-gear ignition-ceiling fallback table (0x5C5E8)."
        ),
        source_conflict=False,
        model="Honda CBR1000RR Fireblade (SC77)",
        years="2019",
        region="TH",
        data=_TK2_DATA,
        refs=_TK2_REFS,
        ign_bank_notes=(
            "Active at stock thresholds [63,255,255,0] for all gears (N, G1..G6).",
            "Unreachable at stock thresholds [63,255,255,0] (requires gear >= 255).",
            "Unreachable at stock thresholds [63,255,255,0] (requires gear >= 255).",
        ),
        rev_stock_note="stock 12900/13000 RPM",
        reference_sha256="4545811c348e63b95f6c85f112a7d467f9d0ef71e071ba05195475289334c0e5",
        reference_md5="675d888b2463aac8d7b30ff045adab4f",
        reference_checksum=0x15,
        ic_fb_is_ptr_table=True,
    ),
)

PROFILE_BY_ID: dict[str, CalibrationProfile] = {p.ecu_id: p for p in PROFILES}


def _decode_sh2_movl(data: bytes, pc: int) -> int | None:
    """Decode an SH-2 ``mov.l @(disp*4, PC), rN`` literal load (0xDnnn)."""
    if pc < 0 or pc + 2 > len(data) or (pc & 1):
        return None
    word = (data[pc] << 8) | data[pc + 1]
    if (word & 0xF000) != 0xD000:
        return None
    lit = ((pc + 4) & ~3) + (word & 0xFF) * 4
    if lit + 4 > len(data):
        return None
    return struct.unpack_from(">I", data, lit)[0]


def _check_monotonic_axis(data: bytes, ax: AxisSpec, errors: list[str]) -> None:
    end = ax.address + ax.count * ax.elem_bytes
    if ax.address < BOOT_END or end > FLASH_SIZE:
        errors.append(f"axis {ax.name} @0x{ax.address:05X} out of flash bounds")
        return
    fmt = f">{ax.count}{'B' if ax.elem_bytes == 1 else 'H'}"
    vals = struct.unpack_from(fmt, data, ax.address)
    for i in range(ax.count - 1):
        if vals[i] >= vals[i + 1]:
            errors.append(
                f"axis {ax.name} @0x{ax.address:05X} not strictly increasing at [{i}] "
                f"({vals[i]} >= {vals[i + 1]})"
            )
            return


def _match_profile(data: bytes) -> tuple[CalibrationProfile | None, str | None, str | None]:
    """Identify calibration by ``(sw_id_raw, ecm_id_raw)`` at verified offsets."""
    if len(data) != FLASH_SIZE:
        return None, None, None
    raw_sw = data[SW_ID_OFFSET : SW_ID_OFFSET + 8]
    sw_text = raw_sw.rstrip(b"\x00 ").decode("ascii", errors="replace") or None
    candidates = [p for p in PROFILES if p.sw_id_raw == raw_sw]
    if not candidates:
        return None, sw_text, None
    # Each SW ID group has one unique bypass/ECMID offset.
    ecm_off = candidates[0].ecm_id_offset
    raw_ecm = data[ecm_off : ecm_off + 5]
    ecm_hex = raw_ecm.hex()
    for prof in candidates:
        if prof.ecm_id_raw == raw_ecm:
            return prof, prof.sw_id, prof.ecm_id
    return None, sw_text, ecm_hex


def verify_image(raw: bytes | bytearray | memoryview) -> VerificationReport:
    """Verify envelope, boot/app checksums, bypass bit, ECMID, and SH-2 xrefs."""
    data = bytes(raw)
    size = len(data)
    sha256 = hashlib.sha256(data).hexdigest()

    if size != FLASH_SIZE:
        msg = f"expected exact 1 MiB ({FLASH_SIZE} bytes) SH7058 dump, got {size}"
        return VerificationReport(
            ok=False, layout_ok=False, checksum_ok=False, boot_ok=False, app_ok=False,
            bypass_ok=False, repairable=False, editable=False, size=size, sha256=sha256,
            ecu_id=None, sw_id=None, ecm_id=None, checksum_offset=None, checksum_layout=None,
            stored_checksum=None, boot_sum=None, app_sum=None, profile=None,
            errors=(msg,), blocked_reason=msg,
        )

    prof, sw_id, ecm_id = _match_profile(data)
    if prof is None:
        if sw_id and ecm_id:
            msg = (
                f"recognized MKF SW ID {sw_id!r} but unsupported ECMID {ecm_id} "
                f"(verified: {', '.join(f'{p.part_number}:{p.ecm_id}' for p in PROFILES)})"
            )
        else:
            msg = f"unrecognized Honda Keihin MKF SW ID at 0x{SW_ID_OFFSET:05X}: {sw_id!r}"
        return VerificationReport(
            ok=False, layout_ok=False, checksum_ok=False, boot_ok=False, app_ok=False,
            bypass_ok=False, repairable=False, editable=False, size=size, sha256=sha256,
            ecu_id=None, sw_id=sw_id, ecm_id=ecm_id, checksum_offset=CHECKSUM_OFFSET,
            checksum_layout=None, stored_checksum=data[CHECKSUM_OFFSET],
            boot_sum=sum(data[:BOOT_END]) & 0xFF, app_sum=sum(data[BOOT_END:]) & 0xFF,
            profile=None, errors=(msg,), blocked_reason=msg,
        )

    errors: list[str] = []

    # 1. Reset vectors
    vecs = struct.unpack_from(">4I", data, 0)
    expected_vecs = (
        EXPECTED_RESET_PC,
        EXPECTED_RESET_SP,
        EXPECTED_MANUAL_RESET_PC,
        EXPECTED_RESET_SP,
    )
    if vecs != expected_vecs:
        errors.append(
            f"reset vectors {[hex(v) for v in vecs]} != {[hex(v) for v in expected_vecs]}"
        )

    # 2. Envelope markers & ECMID suffix
    if data[TAIL_HEADER_OFFSET : TAIL_HEADER_OFFSET + 12] != TAIL_HEADER_MAGIC:
        errors.append(f"tail header magic mismatch at 0x{TAIL_HEADER_OFFSET:05X}")
    if data[CHECKSUM_OFFSET + 1 : FLASH_SIZE] != TAIL_SUFFIX:
        errors.append(f"tail suffix mismatch at 0x{CHECKSUM_OFFSET + 1:05X}")
    if data[prof.mikrth_offset : prof.mikrth_offset + 6] != b"MIKRTH":
        errors.append(f"missing MIKRTH marker at 0x{prof.mikrth_offset:05X}")
    if data[prof.ecm_id_offset + 5 : prof.ecm_id_offset + 10] != ECMID_SUFFIX:
        errors.append(f"ECMID suffix mismatch at 0x{prof.ecm_id_offset + 5:05X}")

    # 3. Bootloader & application checksum loop code signatures
    if data[BOOT_LOOP_PC : BOOT_LOOP_PC + len(BOOT_LOOP_PREFIX)] != BOOT_LOOP_PREFIX:
        errors.append(f"bootloader checksum loop prefix mismatch at 0x{BOOT_LOOP_PC:05X}")
    if _decode_sh2_movl(data, BOOT_LOOP_PC) != 0x0:
        errors.append(f"bootloader loop start literal != 0 at 0x{BOOT_LOOP_PC:05X}")
    if _decode_sh2_movl(data, BOOT_LOOP_PC + 2) != BOOT_END:
        errors.append(f"bootloader loop end literal != 0x{BOOT_END:X} at 0x{BOOT_LOOP_PC + 2:05X}")
    if struct.unpack_from(">I", data, BOOT_FAULT_LIT)[0] != BOOT_FAULT_CODE:
        errors.append(f"bootloader fault code mismatch at 0x{BOOT_FAULT_LIT:05X}")

    if data[APP_LOOP_PC : APP_LOOP_PC + len(APP_LOOP_PREFIX)] != APP_LOOP_PREFIX:
        errors.append(f"application checksum loop prefix mismatch at 0x{APP_LOOP_PC:05X}")
    if _decode_sh2_movl(data, APP_LOOP_PC) != BOOT_END:
        errors.append(f"application loop start literal != 0x{BOOT_END:X} at 0x{APP_LOOP_PC:05X}")
    if _decode_sh2_movl(data, APP_LOOP_PC + 2) != FLASH_SIZE:
        errors.append(
            f"application loop end literal != 0x{FLASH_SIZE:X} at 0x{APP_LOOP_PC + 2:05X}"
        )
    if data[APP_BYPASS_PC : APP_BYPASS_PC + len(APP_BYPASS_PREFIX)] != APP_BYPASS_PREFIX:
        errors.append(f"application bypass check opcode mismatch at 0x{APP_BYPASS_PC:05X}")
    if _decode_sh2_movl(data, APP_BYPASS_PC) != prof.bypass_offset:
        errors.append(
            f"bypass mov.l @0x{APP_BYPASS_PC:05X} != expected 0x{prof.bypass_offset:05X}"
        )
    if _decode_sh2_movl(data, APP_MASK_PC) != BYPASS_BIT_MASK:
        errors.append(f"bypass mask mov.l @0x{APP_MASK_PC:05X} != 0x{BYPASS_BIT_MASK:02X}")
    if struct.unpack_from(">I", data, APP_FAULT_LIT)[0] != APP_FAULT_CODE:
        errors.append(f"application fault code mismatch at 0x{APP_FAULT_LIT:05X}")

    # 4. SW ID, selector bounds, and ignition threshold mov.l references
    if _decode_sh2_movl(data, prof.sw_id_code_ref) != SW_ID_OFFSET:
        errors.append(f"sw_id mov.l @0x{prof.sw_id_code_ref:05X} != 0x{SW_ID_OFFSET:05X}")
    for bref in prof.byte_refs:
        got = _decode_sh2_movl(data, bref.code_ref)
        if got != bref.address:
            errors.append(
                f"{bref.label} mov.l @0x{bref.code_ref:05X} == "
                f"{hex(got) if got is not None else None} != 0x{bref.address:05X}"
            )
        elif bref.expected is not None and data[bref.address] != bref.expected:
            errors.append(
                f"{bref.label} @0x{bref.address:05X} == {data[bref.address]} != {bref.expected}"
            )

    # 5. Axes: mov.l xref + strictly monotonic
    for ax in prof.axes:
        got = _decode_sh2_movl(data, ax.code_ref)
        if got != ax.address:
            errors.append(
                f"axis {ax.name} mov.l @0x{ax.code_ref:05X} != 0x{ax.address:05X}"
            )
        else:
            _check_monotonic_axis(data, ax, errors)

    # 6. ROM pointer tables: mov.l xref + every expected slot
    for pt in prof.ptr_tables:
        got = _decode_sh2_movl(data, pt.code_ref)
        if got != pt.base:
            errors.append(
                f"ptr table {pt.label} mov.l @0x{pt.code_ref:05X} != 0x{pt.base:05X}"
            )
            continue
        actual = struct.unpack_from(f">{len(pt.entries)}I", data, pt.base)
        for i, (exp_ptr, got_ptr) in enumerate(zip(pt.entries, actual)):
            if got_ptr != exp_ptr:
                errors.append(
                    f"ptr table {pt.label}[{i}] @0x{pt.base + i * 4:05X} == "
                    f"0x{got_ptr:08X} != 0x{exp_ptr:08X}"
                )
                break

    # 7. Direct map/scalar mov.l refs & non-overlapping calibration spans
    spans: list[tuple[int, int, str]] = []
    for spec in prof.maps:
        if spec.z_address < BOOT_END or spec.z_address + spec.byte_size > TAIL_HEADER_OFFSET:
            errors.append(f"map {spec.name} @0x{spec.z_address:05X} outside calibration region")
        spans.append((spec.z_address, spec.z_address + spec.byte_size, spec.name))
        for i, ref_pc in enumerate(spec.code_refs):
            exp = spec.z_address + i * spec.elem_bytes
            got = _decode_sh2_movl(data, ref_pc)
            if got != exp:
                errors.append(
                    f"map {spec.name} mov.l @0x{ref_pc:05X} != 0x{exp:05X}"
                )
        if spec.ptr_slot is not None:
            got_ptr = struct.unpack_from(">I", data, spec.ptr_slot)[0]
            if got_ptr != spec.z_address:
                errors.append(
                    f"map {spec.name} ptr_slot @0x{spec.ptr_slot:05X} != 0x{spec.z_address:05X}"
                )
    spans.sort()
    for i in range(len(spans) - 1):
        if spans[i][1] > spans[i + 1][0]:
            errors.append(f"overlapping map spans: {spans[i][2]} and {spans[i + 1][2]}")
            break

    layout_ok = not errors

    # 8. Bypass bit & independent boot/app checksums
    bypass_val = data[prof.bypass_offset]
    bypass_ok = (bypass_val & BYPASS_BIT_MASK) == 0
    if not bypass_ok:
        errors.append(
            f"checksum bypass bit 7 is set at 0x{prof.bypass_offset:05X} (0x{bypass_val:02X}); "
            "refusing image"
        )

    boot_sum = sum(data[:BOOT_END]) & 0xFF
    app_sum = sum(data[BOOT_END:]) & 0xFF
    boot_ok = boot_sum == 0
    app_ok = app_sum == 0
    if not boot_ok:
        errors.append(
            f"bootloader byte sum [0x00000, 0x08000) mod 256 is 0x{boot_sum:02X} != 0 "
            "(read-only; repair refused)"
        )
    if not app_ok:
        errors.append(
            f"application byte sum [0x08000, 0x100000) mod 256 is 0x{app_sum:02X} != 0"
        )

    cs_rep = _cs.verify_honda_keihin(data)
    cs_ok = bool(cs_rep and cs_rep.get("ok"))
    cs_layout = cs_rep.get("checksum_layout") if cs_rep else None
    if cs_layout != CHECKSUM_LAYOUT:
        errors.append(f"unexpected honda_keihin checksum layout {cs_layout!r}")
        layout_ok = False
    checksum_ok = boot_ok and app_ok and cs_ok

    repairable = layout_ok and boot_ok and bypass_ok
    ok = repairable and checksum_ok
    editable = ok
    blocked_reason = "; ".join(errors) if errors else None

    return VerificationReport(
        ok=ok, layout_ok=layout_ok, checksum_ok=checksum_ok, boot_ok=boot_ok,
        app_ok=app_ok, bypass_ok=bypass_ok, repairable=repairable, editable=editable,
        size=size, sha256=sha256, ecu_id=prof.ecu_id, sw_id=prof.sw_id,
        ecm_id=prof.ecm_id, checksum_offset=CHECKSUM_OFFSET,
        checksum_layout=cs_layout or CHECKSUM_LAYOUT,
        stored_checksum=data[CHECKSUM_OFFSET], boot_sum=boot_sum, app_sum=app_sum,
        profile=prof, errors=tuple(errors), blocked_reason=blocked_reason,
    )


def _read_elem(buf: bytes | bytearray, off: int, elem_bytes: int) -> int:
    return buf[off] if elem_bytes == 1 else (buf[off] << 8) | buf[off + 1]


def _write_elem(buf: bytearray, off: int, elem_bytes: int, val: int) -> None:
    if elem_bytes == 1:
        buf[off] = val
    else:
        struct.pack_into(">H", buf, off, val)


def _read_axis(data: bytes, ax: AxisSpec) -> list[int]:
    fmt = f">{ax.count}{'B' if ax.elem_bytes == 1 else 'H'}"
    return list(struct.unpack_from(fmt, data, ax.address))


def _summarize_map(
    data: bytes,
    prof: CalibrationProfile,
    spec: MapSpec,
    *,
    include_grid: bool = False,
) -> dict[str, Any]:
    fmt = f">{spec.cells}{'B' if spec.elem_bytes == 1 else 'H'}"
    vals = struct.unpack_from(fmt, data, spec.z_address)
    entry: dict[str, Any] = {
        "name": spec.name,
        "category": spec.category,
        "z_offset": f"0x{spec.z_address:05X}",
        "rows": spec.rows,
        "cols": spec.cols,
        "elem_bytes": spec.elem_bytes,
        "x_axis": spec.x_axis,
        "y_axis": spec.y_axis,
        "z_unit": spec.z_unit,
        "raw_range": [min(vals), max(vals)],
        "note": spec.note,
    }
    if spec.category in PAIR_CATEGORIES:
        entry["resume_raw"] = vals[0]
        entry["cut_raw"] = vals[1]
    elif spec.category in SCALAR_CATEGORIES:
        entry["value_raw"] = vals[0]
    if include_grid:
        ax_map = prof.axis_by_name
        entry["grid"] = [
            list(vals[r * spec.cols : (r + 1) * spec.cols]) for r in range(spec.rows)
        ]
        if spec.x_axis:
            entry["x_values"] = _read_axis(data, ax_map[spec.x_axis])
        if spec.y_axis:
            entry["y_values"] = _read_axis(data, ax_map[spec.y_axis])
    return entry


def inspect_image(
    raw: bytes | bytearray | memoryview,
    path: str,
    *,
    map_name: str | None = None,
) -> dict[str, Any]:
    """Read-only inspection of a verified Honda Keihin MKF 1 MiB image."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaKeihinMkfError(rep.blocked_reason or "cannot inspect unverified MKF image")
    prof = rep.profile
    if map_name is not None and map_name not in prof.map_by_name:
        raise HondaKeihinMkfError(f"unknown map {map_name!r} for {prof.ecu_id}")

    by_ref = {b.label: data[b.address] for b in prof.byte_refs}
    thresh = list(data[prof.ign_thresh_offset : prof.ign_thresh_offset + 4])
    axes_out = {
        ax.name: {
            "offset": f"0x{ax.address:05X}",
            "count": ax.count,
            "elem_bytes": ax.elem_bytes,
            "unit": ax.unit,
            "values": _read_axis(data, ax),
        }
        for ax in prof.axes
    }
    maps_out = [
        _summarize_map(data, prof, spec, include_grid=(spec.name == map_name))
        for spec in prof.maps
    ]
    return {
        "writes_file": False,
        "path": path,
        "verification": rep.as_dict(),
        "profile": {
            "ecu_id": prof.ecu_id,
            "part_number": prof.part_number,
            "sw_id": prof.sw_id,
            "ecm_id": prof.ecm_id,
            "ecm_id_offset": f"0x{prof.ecm_id_offset:05X}",
            "ecm_id_note": prof.ecm_id_note,
            "source_conflict": prof.source_conflict,
            "model": prof.model,
            "years": prof.years,
            "mcu": prof.mcu,
            "region": prof.region,
            "mikrth_offset": f"0x{prof.mikrth_offset:05X}",
            "bypass_offset": f"0x{prof.bypass_offset:05X}",
            "ign_bank_thresholds_offset": f"0x{prof.ign_thresh_offset:05X}",
            "ign_bank_thresholds": thresh,
            "mode_bounds": {
                "power_min": by_ref["power_min"],
                "power_max": by_ref["power_max"],
                "eb_min": by_ref["eb_min"],
                "eb_max": by_ref["eb_max"],
            },
            "reference_sha256": prof.reference_sha256,
            "reference_md5": prof.reference_md5,
            "matches_reference_sha256": rep.sha256 == prof.reference_sha256,
            "csum_loop_note": prof.csum_loop_note,
        },
        "axes": axes_out,
        "maps": maps_out,
        "selected_map": map_name,
        "flash_ready": False,
        "hardware_tested": False,
        "upstream_source": UPSTREAM_SOURCE,
    }


def _require_int(val: Any, label: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise HondaKeihinMkfError(f"{label} must be an integer")
    return val


def _require_num(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise HondaKeihinMkfError(f"{label} must be a finite number")
    return float(val)


def _round_half_away(x: float) -> int:
    return int(math.floor(x + 0.5)) if x >= 0 else -int(math.floor(-x + 0.5))


def _max_raw_for(spec: MapSpec) -> int:
    if spec.category in OFFSET_CATEGORIES:
        return IGN_MAX_RAW
    if spec.category in ("tbw_torque", "torque_limit"):
        return TORQUE_MAX_RAW
    return 0xFF if spec.elem_bytes == 1 else 0xFFFF


def apply_edits(
    raw: bytes | bytearray | memoryview,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    allow_checksum_repair: bool = False,
) -> BuildResult:
    """Apply bounded calibration edits and update the single checksum byte at ``0xFFFF8``."""
    if not isinstance(edits, list):
        raise HondaKeihinMkfError("edits must be a JSON list")
    data = bytes(raw)
    src_sha = hashlib.sha256(data).hexdigest()
    if expected_source_sha256 is not None:
        if not isinstance(expected_source_sha256, str) or src_sha != expected_source_sha256.strip():
            raise HondaKeihinMkfError(
                f"source SHA-256 mismatch: expected {expected_source_sha256!r}, got {src_sha}"
            )

    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok or not rep.repairable:
        raise HondaKeihinMkfError(rep.blocked_reason or "image cannot be verified or edited")
    if not rep.checksum_ok and not allow_checksum_repair:
        raise HondaKeihinMkfError(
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
            raise HondaKeihinMkfError(f"refusing to write inside bootloader at 0x{off:05X}")
        if off <= prof.bypass_offset < off + length:
            raise HondaKeihinMkfError("refusing to touch checksum bypass flag byte")
        span = set(range(off, off + length))
        if span & touched:
            raise HondaKeihinMkfError(f"overlapping edit touching {label} at 0x{off:05X}")
        touched.update(span)

    for idx, ed in enumerate(edits):
        if not isinstance(ed, dict):
            raise HondaKeihinMkfError(f"edit[{idx}] must be a JSON object")
        kind = ed.get("kind")
        mname = ed.get("map")
        if not isinstance(mname, str) or mname not in by_name:
            raise HondaKeihinMkfError(f"edit[{idx}] unknown map {mname!r} for {prof.ecu_id}")
        spec = by_name[mname]

        if kind == "cell":
            extra = set(ed) - {"kind", "map", "row", "col", "raw"}
            if extra:
                raise HondaKeihinMkfError(f"edit[{idx}] unknown cell fields: {sorted(extra)}")
            if spec.category not in MAP_CATEGORIES:
                raise HondaKeihinMkfError(
                    f"edit[{idx}] use rev_limit/scalar kind for {spec.category!r}"
                )
            row = _require_int(ed.get("row"), f"edit[{idx}].row")
            col = _require_int(ed.get("col"), f"edit[{idx}].col")
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            if not (0 <= row < spec.rows and 0 <= col < spec.cols):
                raise HondaKeihinMkfError(
                    f"edit[{idx}] ({row},{col}) outside {spec.rows}x{spec.cols}"
                )
            hi = _max_raw_for(spec)
            if not (0 <= new_raw <= hi):
                raise HondaKeihinMkfError(f"edit[{idx}].raw {new_raw} outside 0..{hi}")
            off = spec.z_address + (row * spec.cols + col) * spec.elem_bytes
            old_raw = _read_elem(out, off, spec.elem_bytes)
            if spec.category in OFFSET_CATEGORIES:
                if abs(new_raw - old_raw) > IGN_DELTA_MAX:
                    raise HondaKeihinMkfError(
                        f"edit[{idx}] ignition delta {new_raw - old_raw:+d} exceeds "
                        f"+-{IGN_DELTA_MAX}"
                    )
            else:
                margin = max(
                    int(math.ceil(abs(old_raw) * SCALE_PCT_MAX / 100.0)),
                    CELL_SMALL_ABS_MARGIN,
                )
                if abs(new_raw - old_raw) > margin:
                    raise HondaKeihinMkfError(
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
                raise HondaKeihinMkfError(f"edit[{idx}] unknown scale fields: {sorted(extra)}")
            if spec.category not in SCALE_CATEGORIES:
                raise HondaKeihinMkfError(
                    f"edit[{idx}] kind='scale' is not allowed on {spec.category!r} maps"
                )
            pct = _require_num(ed.get("pct"), f"edit[{idx}].pct")
            if not (-SCALE_PCT_MAX <= pct <= SCALE_PCT_MAX):
                raise HondaKeihinMkfError(f"edit[{idx}].pct {pct} outside +-{SCALE_PCT_MAX:.0f}%")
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
            applied.append({
                "kind": "scale", "map": spec.name, "pct": pct, "changed_cells": delta_cnt,
            })

        elif kind == "offset":
            extra = set(ed) - {"kind", "map", "delta_raw"}
            if extra:
                raise HondaKeihinMkfError(f"edit[{idx}] unknown offset fields: {sorted(extra)}")
            if spec.category not in OFFSET_CATEGORIES:
                raise HondaKeihinMkfError(
                    f"edit[{idx}] kind='offset' is allowed on ignition maps only"
                )
            delta = _require_int(ed.get("delta_raw"), f"edit[{idx}].delta_raw")
            if not (-IGN_DELTA_MAX <= delta <= IGN_DELTA_MAX):
                raise HondaKeihinMkfError(
                    f"edit[{idx}].delta_raw {delta} exceeds +-{IGN_DELTA_MAX}"
                )
            _claim(spec.z_address, spec.byte_size, spec.name)
            delta_cnt = 0
            for i in range(spec.cells):
                off = spec.z_address + i * spec.elem_bytes
                old_raw = _read_elem(out, off, spec.elem_bytes)
                new_raw = max(0, min(IGN_MAX_RAW, old_raw + delta))
                if new_raw != old_raw:
                    _write_elem(out, off, spec.elem_bytes, new_raw)
                    changed_cells += 1
                    delta_cnt += 1
            applied.append({
                "kind": "offset", "map": spec.name, "delta_raw": delta,
                "changed_cells": delta_cnt,
            })

        elif kind == "rev_limit":
            extra = set(ed) - {"kind", "map", "resume_rpm", "cut_rpm"}
            if extra:
                raise HondaKeihinMkfError(f"edit[{idx}] unknown rev_limit fields: {sorted(extra)}")
            if spec.category != "rev_limit_pair":
                raise HondaKeihinMkfError(
                    f"edit[{idx}] kind='rev_limit' requires a rev_limit_pair, got {spec.name!r}"
                )
            resume = _require_int(ed.get("resume_rpm"), f"edit[{idx}].resume_rpm")
            cut = _require_int(ed.get("cut_rpm"), f"edit[{idx}].cut_rpm")
            if not (REV_LIMIT_MIN_RPM <= resume <= REV_LIMIT_MAX_RPM):
                raise HondaKeihinMkfError(
                    f"edit[{idx}].resume_rpm {resume} outside "
                    f"{REV_LIMIT_MIN_RPM}..{REV_LIMIT_MAX_RPM}"
                )
            if not (REV_LIMIT_MIN_RPM <= cut <= REV_LIMIT_MAX_RPM):
                raise HondaKeihinMkfError(
                    f"edit[{idx}].cut_rpm {cut} outside {REV_LIMIT_MIN_RPM}..{REV_LIMIT_MAX_RPM}"
                )
            if cut - resume < REV_LIMIT_MIN_HYST_RPM:
                raise HondaKeihinMkfError(
                    f"edit[{idx}] cut_rpm - resume_rpm must be >= {REV_LIMIT_MIN_HYST_RPM}"
                )
            old_res, old_cut = struct.unpack_from(">HH", out, spec.z_address)
            if (
                abs(resume - old_res) > REV_LIMIT_DELTA_MAX_RPM
                or abs(cut - old_cut) > REV_LIMIT_DELTA_MAX_RPM
            ):
                raise HondaKeihinMkfError(
                    f"edit[{idx}] rev-limit step exceeds +-{REV_LIMIT_DELTA_MAX_RPM} RPM "
                    f"(current {old_res}/{old_cut})"
                )
            _claim(spec.z_address, 4, spec.name)
            if resume != old_res:
                struct.pack_into(">H", out, spec.z_address, resume)
                changed_cells += 1
            if cut != old_cut:
                struct.pack_into(">H", out, spec.z_address + 2, cut)
                changed_cells += 1
            applied.append({
                "kind": "rev_limit", "map": spec.name,
                "before": [old_res, old_cut], "after": [resume, cut],
            })

        elif kind == "scalar":
            extra = set(ed) - {"kind", "map", "raw"}
            if extra:
                raise HondaKeihinMkfError(f"edit[{idx}] unknown scalar fields: {sorted(extra)}")
            if spec.category not in SCALAR_CATEGORIES:
                raise HondaKeihinMkfError(
                    f"edit[{idx}] kind='scalar' is only for scalar rev-limit entries"
                )
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            old_raw = struct.unpack_from(">H", out, spec.z_address)[0]
            if spec.category == "rev_limit_offset":
                lo, hi, step = (
                    REV_IGN_OFFSET_MIN_RPM,
                    REV_IGN_OFFSET_MAX_RPM,
                    REV_IGN_OFFSET_DELTA_MAX_RPM,
                )
            else:
                lo, hi, step = REV_LIMIT_MIN_RPM, REV_LIMIT_MAX_RPM, REV_LIMIT_DELTA_MAX_RPM
            if not (lo <= new_raw <= hi):
                raise HondaKeihinMkfError(f"edit[{idx}].raw {new_raw} outside {lo}..{hi}")
            if abs(new_raw - old_raw) > step:
                raise HondaKeihinMkfError(
                    f"edit[{idx}] scalar step exceeds +-{step} RPM (current {old_raw})"
                )
            _claim(spec.z_address, 2, spec.name)
            if new_raw != old_raw:
                struct.pack_into(">H", out, spec.z_address, new_raw)
                changed_cells += 1
            applied.append({
                "kind": "scalar", "map": spec.name, "before": old_raw, "after": new_raw,
            })

        else:
            raise HondaKeihinMkfError(
                f"edit[{idx}] unsupported kind {kind!r}; expected "
                "'cell', 'scale', 'offset', 'rev_limit', or 'scalar'"
            )

    repaired = _cs.repair_honda_keihin(bytes(out))
    if repaired[:BOOT_END] != data[:BOOT_END]:
        raise HondaKeihinMkfError("internal guard: bootloader region changed")
    if repaired[prof.bypass_offset] != data[prof.bypass_offset]:
        raise HondaKeihinMkfError("internal guard: bypass flag byte changed")
    if (
        repaired[prof.ecm_id_offset : prof.ecm_id_offset + 5]
        != data[prof.ecm_id_offset : prof.ecm_id_offset + 5]
    ):
        raise HondaKeihinMkfError("internal guard: ECMID bytes changed")
    allowed = touched | {CHECKSUM_OFFSET}
    changed_bytes = 0
    for i in range(FLASH_SIZE):
        if repaired[i] != data[i]:
            if i not in allowed:
                raise HondaKeihinMkfError(f"internal guard: unexpected byte change at 0x{i:05X}")
            changed_bytes += 1

    post = verify_image(repaired)
    if not post.ok:
        raise HondaKeihinMkfError(
            f"post-repair verification failed: {post.blocked_reason or 'unknown error'}"
        )

    out_sha = hashlib.sha256(repaired).hexdigest()
    return BuildResult(
        output_bytes=repaired,
        source_sha256=src_sha,
        output_sha256=out_sha,
        ecu_id=prof.ecu_id,
        sw_id=prof.sw_id,
        ecm_id=prof.ecm_id,
        part_number=prof.part_number,
        model=prof.model,
        checksum_offset=CHECKSUM_OFFSET,
        checksum_before=data[CHECKSUM_OFFSET],
        checksum_after=repaired[CHECKSUM_OFFSET],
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
    """Export a clean-room TunerPro 1.60 XDF for a verified MKF image."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaKeihinMkfError(rep.blocked_reason or "cannot export XDF for unverified image")
    prof = rep.profile
    ax_map = prof.axis_by_name
    def_title = title or f"{prof.model} — {prof.part_number} ({prof.sw_id}, ECMID {prof.ecm_id})"
    lines = [
        "<!-- Clean-room GuzziOnBoard export; addresses verified against SH-2 machine code. -->",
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
        '    <baseoffset offset="0" subtract="0" />',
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

        x_ax = ax_map[spec.x_axis] if spec.x_axis else None
        y_ax = ax_map[spec.y_axis] if spec.y_axis else None
        lines.extend([
            f'  <XDFTABLE uniqueid="0x{uid:X}" flags="0x0">',
            f"    <title>{_xml_escape(spec.name)}</title>",
            f"    <description>{_xml_escape(spec.note)}</description>",
            '    <XDFAXIS id="x" uniqueid="0x0">',
            (
                f'      <EMBEDDEDDATA mmedaddress="0x{x_ax.address:X}" '
                f'mmedelementsizebits="{x_ax.elem_bytes * 8}" mmedcolcount="{spec.cols}" '
                f'mmedtypeflags="0x00" mmedmajorstridebits="{x_ax.elem_bytes * 8}" '
                'mmedminorstridebits="0" />'
                if x_ax
                else f'      <EMBEDDEDDATA mmedelementsizebits="16" mmedcolcount="{spec.cols}" '
                'mmedmajorstridebits="0" mmedminorstridebits="0" />'
            ),
            f"      <indexcount>{spec.cols}</indexcount>",
            f"      <units>{_xml_escape(x_ax.unit if x_ax else 'idx')}</units>",
            '      <datatype>0</datatype><unittype>0</unittype><DALINK index="0" />',
            '      <MATH equation="X"><VAR id="X" /></MATH>',
        ])
        if not x_ax:
            for c_idx in range(spec.cols):
                lbl = ("resume", "cut")[c_idx] if spec.category in PAIR_CATEGORIES else str(c_idx)
                lines.append(f'      <LABEL index="{c_idx}" value="{lbl}" />')
        lines.extend([
            "    </XDFAXIS>",
            '    <XDFAXIS id="y" uniqueid="0x0">',
            (
                f'      <EMBEDDEDDATA mmedaddress="0x{y_ax.address:X}" '
                f'mmedelementsizebits="{y_ax.elem_bytes * 8}" mmedrowcount="{spec.rows}" '
                f'mmedtypeflags="0x00" mmedmajorstridebits="{y_ax.elem_bytes * 8}" '
                'mmedminorstridebits="0" />'
                if y_ax
                else f'      <EMBEDDEDDATA mmedelementsizebits="16" mmedrowcount="{spec.rows}" '
                'mmedmajorstridebits="0" mmedminorstridebits="0" />'
            ),
            f"      <indexcount>{spec.rows}</indexcount>",
            f"      <units>{_xml_escape(y_ax.unit if y_ax else 'idx')}</units>",
            '      <datatype>0</datatype><unittype>0</unittype><DALINK index="0" />',
            '      <MATH equation="X"><VAR id="X" /></MATH>',
        ])
        if not y_ax:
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
            f"      <decimalpl>0</decimalpl><min>0</min><max>{_max_raw_for(spec)}</max>"
            "<outputtype>1</outputtype>",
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
        f"Honda Keihin MKF: {p['part_number']} ({p['sw_id']}, ECMID {p['ecm_id']}) — {p['model']}",
        f"  MCU:      {p['mcu']}",
        f"  Region:   {p['region']} ({p['years']})",
        f"  SHA-256:  {v['sha256']} "
        f"({'matches stock pin' if p['matches_reference_sha256'] else 'differs from stock pin'})",
        f"  Checksum: {v['checksum_layout']} @{v['checksum_offset']} = {v['stored_checksum']} "
        f"(boot_ok={v['boot_ok']}, app_ok={v['app_ok']}, bypass_ok={v['bypass_ok']}, ok={v['ok']})",
        f"  Ign thr:  {p['ign_bank_thresholds']} @{p['ign_bank_thresholds_offset']}",
        f"  Maps:     {len(report['maps'])} entries "
        "(offline only; flash_ready=False, hardware_tested=False)",
    ]
    if p["source_conflict"]:
        lines.append(f"  Note:     {p['ecm_id_note']}")
    if v["blocked_reason"]:
        lines.append(f"  Blocked:  {v['blocked_reason']}")
    for m in report["maps"]:
        shape = f"{m['rows']}x{m['cols']}"
        lines.append(
            f"    {m['z_offset']}  {shape:>5s}  u{m['elem_bytes'] * 8:<2d}be  "
            f"{m['name']:<26s}  {m['raw_range'][0]}..{m['raw_range'][1]} {m['z_unit']}"
        )
    return "\n".join(lines)
