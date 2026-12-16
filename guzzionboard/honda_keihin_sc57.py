"""Clean-room offline verifier, editor, and XDF exporter for Honda Keihin CBR1000RR SC57 (``MEL``).

Covers 9 verified 256 KiB big-endian Renesas M32R stock calibrations across
two firmware layouts (no firmware images are bundled; offline-only;
``hardware_tested = False``; ``flash_ready = False``):

* ``mel_0405`` (2004–2005 SC57a, 5 IDs; 70 entries — ``MS0`` + ``MS1``):
  ``MELA50P`` (``38770-MEL-613/643/672/772``) and ``MELF101`` (``38770-MEL-D01``).
  Includes two switched TPS fuel banks per map set (``bank1`` when
  ``r12+0xC3D1 != 0``, ``bank0`` when ``0``; ``r12+0xC3D1`` tracks GPIO output
  ``0x800703`` bit 4 at ``@0x1A968``), 2 gear-based ignition banks per cylinder
  (``G1–G3`` / ``G4–G6``, threshold ``4``), and 4 per-cylinder 1D RPM ignition
  fallback curves.
* ``mel_0607`` (2006–2007 SC57b, 4 IDs; 62 entries — ``MS0`` + ``MS1``):
  ``MELG305`` (``38770-MEL-A22/D21/F21/L22``). Includes 1 TPS fuel bank per map
  set, 3 gear-based ignition banks per cylinder (thresholds ``(thr_lo, thr_hi)``
  at ``0x38475..0x38476`` / ``0x3FD7D..0x3FD7E``: ``A22`` ``(2,4)``, ``D21`` and
  ``F21`` ``(3,5)``, ``L22`` ``MS0=(2,5)`` / ``MS1=(2,4)``), and 1 shared 1D RPM
  ignition fallback curve.

Refused dump:

* ``38770-MEL-A21`` (``MELG305 ``, ECMID ``01002B0401``) — the sole published
  external dump (SHA-256 ``e2e19d25...``, byte-identical in ``HondaECU`` and
  ``ApexECUVault``) has 8 spurious ``+0x80`` (bit-7) flips across executable
  code and constant data (2 in bootloader ``[0, 0x4000)`` at ``0x03451`` and
  ``0x03455``; 6 in application code/data at ``0x082FC``, ``0x082FE``,
  ``0x172A8``, ``0x1BF00``, ``0x22720``, and ``0x22722``). Because the counts
  are even (``+0x100`` and ``+0x300``), both modulo-256 checksums pass by
  coincidence despite corrupted M32R instructions. ``38770-MEL-A21`` is
  explicitly refused, and ``mel_0607`` also checks those 6 clean 32-bit words.

Envelope and checksum contract (verified by M32R disassembly):

* Raw 256 KiB (``0x40000`` bytes) big-endian flash; reset word ``0xFF000044``
  (``bra.l 0x110``) at ``0x00000``; pre-SW bytes equal to ``ecm_id[3:5]`` at
  ``0x3FFDC``; space-padded 8-byte SW-ID at ``0x3FFDE``; ``0xFF`` padding from
  ``0x3FFE6`` up to the checksum byte.
* ``mel_0405`` (``tail-end-4-ff``, checksum byte at ``0x3FFFC``, suffix
  ``FFFFFF``): startup ``@0x01654`` sums the entire image as ``8 x 0x8000 =
  [0, 0x40000)`` with **no** separate bootloader-only sum (stock
  ``sum([0, 0x4000)) & 0xFF == 0xD4``, ``sum([0x4000, 0x40000)) & 0xFF ==
  0x2C``), faulting ``0xC300`` to ``0x807F96`` when non-zero and
  ``0x3FF44 & 0x80 == 0``; the runtime scrubber ``@0x016D0`` sweeps
  ``[0, 0x40000)`` in ``0x200``-byte steps (fault ``0xC400``). This module keeps
  ``[0, 0x4000)`` strictly read-only and refuses repair if its byte sum
  differs from ``0xD4``.
* ``mel_0607`` (``tail-end-8-aaaa``, checksum byte at ``0x3FFF8``, suffix
  ``FFFFFFAAAAAAAA``): bootloader ``[0, 0x4000)`` is summed independently
  ``@0x016C0`` (``sum & 0xFF == 0``, unconditional halt ``0xC300``, no bypass);
  application ``[0x4000, 0x40000)`` is summed ``@0x01704`` as ``10 x 0x6000``
  and swept by the runtime scrubber ``@0x01780`` in ``0x200``-byte steps (fault
  ``0xC400``), bypassed only when ``0x3FF44 & 0x80 != 0``. Images with bit 7 set
  at ``0x3FF44`` are refused and ``0x3FF44`` is never exposed.
* Single-byte repair at ``0x3FFFC`` (``mel_0405``) or ``0x3FFF8`` (``mel_0607``)
  delegates to :func:`guzzionboard.ecu_image_checksums.repair_honda_keihin` only
  after confirming layout, bootloader byte sum, and bypass bit are clean.

Exclusions:

* Bootloader ``[0, 0x4000)``, ``0x3FE30..0x3FF40`` and calibration pointer
  tables, tail header/SW-ID/checksum, ``MIKRTH``/ECMID, ``0x3FF44`` bypass flag,
  ignition bank-selector thresholds, unused ``0xFF``-filled pairs 25..28,
  ``mel_0607`` pair 32/33 (``35x5`` correction clamped ``<= 128``), HESD
  steering-damper maps, the 16-bit per-gear fuel-cut skip bitmasks, the RPM-vs-
  TPS pair curves at ``0x236CA``/``0x236EC`` (mislabeled as idle in
  ``38770-MEL.xdf``), and emissions (PAIR/O2), exhaust-valve, or immobilizer
  (``0x3FF41``) flags.
"""
from __future__ import annotations

import hashlib
import math
import struct
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

from . import ecu_image_checksums as _cs

FLASH_SIZE = 0x40000
BOOT_END = 0x4000
RESET_VEC0 = 0xFF000044
PTR_TABLE_OFFSET = 0x3FE30
BYPASS_OFFSET = 0x3FF44
BYPASS_BIT_MASK = 0x80
PRE_SW_OFFSET = 0x3FFDC
SW_ID_OFFSET = 0x3FFDE
POST_SW_PAD_OFFSET = 0x3FFE6
MIKRTH_MARKER = b"MIKRTH"
ECMID_SUFFIX = b"\x00      "

TAIL_SUFFIX_0405 = b"\xff" * 3
TAIL_SUFFIX_0607 = bytes.fromhex("ffffffaaaaaaaa")

UPSTREAM_SOURCES = (
    "https://github.com/AlexKovalevich/HondaECU/tree/"
    "db0a6cb8e516aac2406a231380c93e258c722b7c (GPL-3.0; 3 clean 06-07 bins + "
    "1 corrupted A21 refused; none bundled)",
    "https://github.com/kaivyy/ApexECUVault/tree/"
    "9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b (MIT; 5 clean 04-05 + 4 clean 06-07 "
    "bins + 1 corrupted A21 refused; none bundled)",
)
UPSTREAM_SOURCE = (
    "HondaECU@db0a6cb8 (GPL-3.0, 3 clean 06-07 bins) + ApexECUVault@9fb8f2f5 "
    "(MIT, 5 clean 04-05 + 4 clean 06-07 bins; A21 corrupted dump refused); "
    "no binaries bundled; clean-room M32R disassembly"
)

ROWS = 35
COLS = 25
FUEL_STRIDE = ROWS * COLS * 2  # 0x6D6 (1750 B)
IGN8_STRIDE = ROWS * COLS      # 0x36B (875 B)
MEL0405_MS1_DELTA = 0x866C
MEL0607_MS1_DELTA = 0x7908

DISABLED_U16 = 0xFFFF

# Bounded edit limits
SCALE_PCT_MAX = 15.0
CELL_SMALL_ABS_MARGIN = 20
STAGING_MAX_RAW = 256          # matches M32R clamp <= 0x0100 (@0x10BF0 / @0x10AA4)
IGN8_MAX_RAW = 0xFF
IGN8_DELTA_MAX = 12

REV_MAIN_MIN_RPM = 6000
REV_MAIN_MAX_RPM = 15500
REV_MAIN_MIN_HYST_RPM = 50
REV_MAIN_DELTA_MAX_RPM = 1500

REV_IGN_OFFSET_MIN_RPM = 100
REV_IGN_OFFSET_MAX_RPM = 4000
REV_IGN_OFFSET_DELTA_MAX_RPM = 1000

SPEED_SCALE = 16.0
SPEED_LIMIT_MIN_RAW = 1600        # 100.0 km/h
SPEED_LIMIT_MAX_RAW = 6400        # 400.0 km/h
SPEED_LIMIT_DELTA_MAX_RAW = 2048  # 128.0 km/h

MAP_CATEGORIES = frozenset({"fuel_map", "fuel_tps", "injector_balance", "ign", "ign_fallback"})
SCALE_CATEGORIES = frozenset({"fuel_map", "fuel_tps", "injector_balance"})
OFFSET_CATEGORIES = frozenset({"ign", "ign_fallback"})
SCALAR_CATEGORIES = frozenset({
    "rev_limit_offset",
    "rev_limit_scalar",
    "top_speed_rpm_scalar",
    "speed_limit_scalar",
})
DISABLEABLE_SCALAR_CATEGORIES = frozenset({"top_speed_rpm_scalar", "speed_limit_scalar"})

REFUSED_A21_SHA256 = "e2e19d2538703c2a5a4686eccfa40375c2a17219f8a99baf8be8e39557a494f5"
REFUSED_ECM_IDS: dict[bytes, str] = {
    bytes.fromhex("01002b0401"): (
        "38770-MEL-A21 (ECMID 01002B0401) is refused: the only published external dump "
        f"(SHA-256 {REFUSED_A21_SHA256}) has 8 spurious +0x80 (bit-7) corruptions "
        "(0x03451, 0x03455 in boot; 0x082FC, 0x082FE, 0x172A8, 0x1BF00, 0x22720, "
        "0x22722 in app) that pass both mod-256 checksums by coincidence; use a clean "
        "38770-MEL-A22 dump or verify an independent uncorrupted readout first"
    ),
}


class HondaKeihinSc57Error(ValueError):
    """Raised when an SC57 image, edit request, or safety invariant fails."""


@dataclass(frozen=True)
class AxisSpec:
    name: str
    address: int
    count: int
    elem_bytes: int
    unit: str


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
    note: str
    map_set: str = "ms0"

    @property
    def cells(self) -> int:
        return self.rows * self.cols

    @property
    def byte_size(self) -> int:
        return self.rows * self.cols * self.elem_bytes


@dataclass(frozen=True)
class PtrTableSpec:
    label: str
    address: int
    expected: tuple[int, ...]


@dataclass(frozen=True)
class CodeRevision:
    code_rev: str
    mcu: str
    boot_end: int
    independent_boot_sum: bool
    expected_boot_sum: int
    checksum_offset: int
    checksum_layout: str
    tail_suffix: bytes
    mikrth_offset: int
    ecm_id_offset: int
    ign_thresh_offset: int
    ign_thresh_ms1_offset: int
    ign_thresh_len: int
    map_sets: tuple[str, ...]
    map_switch_note: str
    csum_loop_note: str
    xrefs: tuple[tuple[int, int], ...]
    code_words: tuple[tuple[int, int], ...]
    ptr_tables: tuple[PtrTableSpec, ...]
    axes: tuple[AxisSpec, ...]
    maps: tuple[MapSpec, ...]


@dataclass(frozen=True)
class CalibrationProfile:
    ecu_id: str
    part_number: str
    sw_id: str
    sw_id_raw: bytes
    ecm_id: str
    ecm_id_raw: bytes
    model: str
    years: str
    region: str
    source_repo: str
    revision: CodeRevision
    ign_thresh_expected: tuple[int, ...]
    ign_thresh_ms1_expected: tuple[int, ...]
    ms1_note: str
    reference_sha256: str
    reference_md5: str
    axis_by_name: dict[str, AxisSpec]
    map_by_name: dict[str, MapSpec]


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
    code_rev: str | None
    checksum_offset: int | None
    checksum_layout: str | None
    stored_checksum: int | None
    boot_end: int | None
    independent_boot_sum: bool | None
    expected_boot_sum: int | None
    boot_sum: int | None
    app_sum: int | None
    full_sum: int | None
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
            "code_rev": self.code_rev,
            "checksum_offset": f"0x{self.checksum_offset:05X}"
            if self.checksum_offset is not None
            else None,
            "checksum_layout": self.checksum_layout,
            "stored_checksum": f"0x{self.stored_checksum:02X}"
            if self.stored_checksum is not None
            else None,
            "boot_end": f"0x{self.boot_end:05X}" if self.boot_end is not None else None,
            "independent_boot_sum": self.independent_boot_sum,
            "expected_boot_sum": f"0x{self.expected_boot_sum:02X}"
            if self.expected_boot_sum is not None
            else None,
            "boot_sum": f"0x{self.boot_sum:02X}" if self.boot_sum is not None else None,
            "app_sum": f"0x{self.app_sum:02X}" if self.app_sum is not None else None,
            "full_sum": f"0x{self.full_sum:02X}" if self.full_sum is not None else None,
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
    code_rev: str
    part_number: str
    model: str
    checksum_offset: int
    checksum_layout: str
    checksum_before: int
    checksum_after: int
    changed_cells: int
    changed_bytes: int
    byte_identical_to_source: bool
    applied_edits: tuple[dict[str, Any], ...]

    def metadata_dict(self) -> dict[str, Any]:
        return {
            "ecu_id": self.ecu_id,
            "part_number": self.part_number,
            "sw_id": self.sw_id,
            "ecm_id": self.ecm_id,
            "code_rev": self.code_rev,
            "model": self.model,
            "source_sha256": self.source_sha256,
            "output_sha256": self.output_sha256,
            "checksum_offset": f"0x{self.checksum_offset:05X}",
            "checksum_layout": self.checksum_layout,
            "checksum_before": f"0x{self.checksum_before:02X}",
            "checksum_after": f"0x{self.checksum_after:02X}",
            "changed_cells": self.changed_cells,
            "changed_bytes": self.changed_bytes,
            "byte_identical_to_source": self.byte_identical_to_source,
            "applied_edits": list(self.applied_edits),
            "flash_ready": False,
            "hardware_tested": False,
        }


def _pair_seq(bases: tuple[int, ...], delta: int) -> tuple[int, ...]:
    out: list[int] = []
    for base in bases:
        out.extend((base, base + delta))
    return tuple(out)


def _build_mel0405_maps() -> tuple[MapSpec, ...]:
    maps: list[MapSpec] = []
    for ms_idx, ms in enumerate(("ms0", "ms1")):
        d = MEL0405_MS1_DELTA if ms_idx == 1 else 0
        sd = 0x1188 if ms_idx == 1 else 0
        tag = f"SC57a {ms.upper()}"
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"fuel_map_cyl{cyl}_{ms}", "fuel_map",
                0x2F1D0 + (cyl - 1) * FUEL_STRIDE + d, ROWS, COLS, 2,
                f"map_25_{ms}", f"rpm_35_{ms}", "raw_u16be",
                f"{tag} cylinder {cyl} MAP-indexed base fuel (RPM x u8 MAP).", ms,
            ))
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"fuel_tps_bank1_cyl{cyl}_{ms}", "fuel_tps",
                0x30D28 + (cyl - 1) * FUEL_STRIDE + d, ROWS, COLS, 2,
                f"tps_25_{ms}", f"rpm_35_{ms}", "raw_u16be",
                f"{tag} cylinder {cyl} TPS-indexed fuel bank 1 "
                "(active when r12+0xC3D1 != 0, linked with GPIO 0x800703 bit 4 @0x1A968).", ms,
            ))
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"fuel_tps_bank0_cyl{cyl}_{ms}", "fuel_tps",
                0x32880 + (cyl - 1) * FUEL_STRIDE + d, ROWS, COLS, 2,
                f"tps_25_{ms}", f"rpm_35_{ms}", "raw_u16be",
                f"{tag} cylinder {cyl} TPS-indexed fuel bank 0 "
                "(active when r12+0xC3D1 == 0).", ms,
            ))
        maps.append(MapSpec(
            f"injector_balance_{ms}", "injector_balance",
            0x343D8 + d, ROWS, COLS, 2,
            f"tps_25_{ms}", f"rpm_35_{ms}", "raw_u16be",
            f"{tag} secondary/primary injector staging ratio (RPM x u16be TPS; "
            "clamped 0..256 @0x10BF0).", ms,
        ))
        bank_labels = (
            ("bank_hi", "high-gear bank (gear >= 4, G4-G6)"),
            ("bank_lo", "low-gear bank (gear < 4, G1-G3)"),
        )
        for cyl in range(1, 5):
            for b_idx, (b_name, b_desc) in enumerate(bank_labels):
                slot = (cyl - 1) * 2 + b_idx
                maps.append(MapSpec(
                    f"ign_cyl{cyl}_{b_name}_{ms}", "ign",
                    0x34AC7 + slot * IGN8_STRIDE + d, ROWS, COLS, 1,
                    f"tps_25_{ms}", f"rpm_35_{ms}", "raw_u8",
                    f"{tag} cylinder {cyl} ignition {b_desc} (RPM x u16be TPS).", ms,
                ))
        maps.append(MapSpec(
            f"ign_neutral_{ms}", "ign",
            0x3661F + d, ROWS, COLS, 1,
            f"tps_25_{ms}", f"rpm_35_{ms}", "raw_u8",
            f"{tag} neutral-gear ignition advance (RPM x u16be TPS).", ms,
        ))
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"ign_fallback_cyl{cyl}_{ms}", "ign_fallback",
                0x37736 + (cyl - 1) * ROWS + d, ROWS, 1, 1,
                None, f"rpm_35_{ms}", "raw_u8",
                f"{tag} cylinder {cyl} 1D RPM ignition fallback curve.", ms,
            ))
        maps.append(MapSpec(
            f"rev_limit_main_{ms}", "rev_limit_pair",
            0x237B2 + sd, 1, 2, 2, None, None, "rpm",
            f"{tag} main fuel-cut rev limiter pair (resume, cut) RPM (@0x0F6B0); "
            "also base for ignition cut (@0x12AD4).", ms,
        ))
        maps.append(MapSpec(
            f"rev_limit_ign_offset_{ms}", "rev_limit_offset",
            0x23F46 + sd, 1, 1, 2, None, None, "rpm",
            f"{tag} RPM offset added to main rev limiter for ignition cut "
            "(stock 2000 RPM, @0x12AE8).", ms,
        ))
        for g_idx in range(1, 4):
            maps.append(MapSpec(
                f"rev_limit_guard{g_idx}_{ms}", "rev_limit_scalar",
                0x238F8 + (g_idx - 1) * 2 + sd, 1, 1, 2, None, None, "rpm",
                f"{tag} companion fuel-path RPM ceiling guard #{g_idx}.", ms,
            ))
        maps.append(MapSpec(
            f"speed_limit_enable_{ms}", "speed_limit_scalar",
            0x237B6 + sd, 1, 1, 2, None, None, "raw_u16be (km/h * 16)",
            f"{tag} top-speed gate in 1/16 km/h (@0x0F748; stock 4592=287.0 or "
            "4528=283.0 km/h); 0xFFFF disables slot-6 top-speed selection.", ms,
        ))
        maps.append(MapSpec(
            f"top_speed_rpm_start_{ms}", "top_speed_rpm_scalar",
            0x237E4 + sd, 1, 1, 2, None, None, "rpm",
            f"{tag} slot-6 top-speed RPM cut ramp start (@0x0F95C; stock 11850 RPM); "
            "0xFFFF disables.", ms,
        ))
        maps.append(MapSpec(
            f"top_speed_rpm_floor_{ms}", "top_speed_rpm_scalar",
            0x237E6 + sd, 1, 1, 2, None, None, "rpm",
            f"{tag} slot-6 top-speed RPM cut ramp floor (@0x0F918; stock 11650 RPM); "
            "0xFFFF disables.", ms,
        ))
        maps.append(MapSpec(
            f"top_speed_rpm_vss_fault_{ms}", "top_speed_rpm_scalar",
            0x237D0 + sd, 1, 1, 2, None, None, "rpm",
            f"{tag} slot-7 (VSS-fault) top-speed RPM cut (@0x0FA20; stock 11650 RPM); "
            "0xFFFF disables.", ms,
        ))
    return tuple(maps)


def _build_mel0607_maps() -> tuple[MapSpec, ...]:
    maps: list[MapSpec] = []
    for ms_idx, ms in enumerate(("ms0", "ms1")):
        d = MEL0607_MS1_DELTA if ms_idx == 1 else 0
        sd = 0x128C if ms_idx == 1 else 0
        tag = f"SC57b {ms.upper()}"
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"fuel_map_cyl{cyl}_{ms}", "fuel_map",
                0x30C98 + (cyl - 1) * FUEL_STRIDE + d, ROWS, COLS, 2,
                f"map_25_{ms}", f"rpm_35_{ms}", "raw_u16be",
                f"{tag} cylinder {cyl} MAP-indexed base fuel (RPM x u8 MAP; "
                "fixes swapped TPS axis link in 38770-MEL.xdf).", ms,
            ))
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"fuel_tps_cyl{cyl}_{ms}", "fuel_tps",
                0x327F0 + (cyl - 1) * FUEL_STRIDE + d, ROWS, COLS, 2,
                f"tps_25_{ms}", f"rpm_35_{ms}", "raw_u16be",
                f"{tag} cylinder {cyl} TPS-indexed base fuel (RPM x u16be TPS).", ms,
            ))
        maps.append(MapSpec(
            f"injector_balance_{ms}", "injector_balance",
            0x34348 + d, ROWS, COLS, 2,
            f"tps_25_{ms}", f"rpm_35_{ms}", "raw_u16be",
            f"{tag} secondary/primary injector staging ratio (RPM x u16be TPS; "
            "clamped 0..256 @0x10AA4; fixes duplicate title in 38770-MEL.xdf).", ms,
        ))
        bank_labels = (
            ("bank_hi", "high-gear bank (gear >= thr_hi)"),
            ("bank_mid", "mid-gear bank (thr_lo <= gear < thr_hi)"),
            ("bank_lo", "low-gear bank (gear < thr_lo)"),
        )
        for cyl in range(1, 5):
            for b_idx, (b_name, b_desc) in enumerate(bank_labels):
                slot = (cyl - 1) * 3 + b_idx
                maps.append(MapSpec(
                    f"ign_cyl{cyl}_{b_name}_{ms}", "ign",
                    0x34A37 + slot * IGN8_STRIDE + d, ROWS, COLS, 1,
                    f"tps_25_{ms}", f"rpm_35_{ms}", "raw_u8",
                    f"{tag} cylinder {cyl} ignition {b_desc} (RPM x u16be TPS; "
                    "fixes swapped MAP axis link and hardcoded gear labels in 38770-MEL.xdf).", ms,
                ))
        maps.append(MapSpec(
            f"ign_neutral_{ms}", "ign",
            0x3733B + d, ROWS, COLS, 1,
            f"tps_25_{ms}", f"rpm_35_{ms}", "raw_u8",
            f"{tag} neutral-gear ignition advance (RPM x u16be TPS; "
            "fixes swapped MAP axis link in 38770-MEL.xdf).", ms,
        ))
        maps.append(MapSpec(
            f"ign_fallback_{ms}", "ign_fallback",
            0x38452 + d, ROWS, 1, 1,
            None, f"rpm_35_{ms}", "raw_u8",
            f"{tag} shared 1D RPM ignition fallback curve (omitted from 38770-MEL.xdf).", ms,
        ))
        maps.append(MapSpec(
            f"rev_limit_main_{ms}", "rev_limit_pair",
            0x23678 + sd, 1, 2, 2, None, None, "rpm",
            f"{tag} main fuel-cut rev limiter pair (resume, cut) RPM (@0x0F82C); "
            "also base for ignition cut (@0x1280C).", ms,
        ))
        maps.append(MapSpec(
            f"rev_limit_ign_offset_{ms}", "rev_limit_offset",
            0x23F38 + sd, 1, 1, 2, None, None, "rpm",
            f"{tag} RPM offset added to main rev limiter for ignition cut "
            "(stock 1500 RPM, @0x12820; omitted from 38770-MEL.xdf).", ms,
        ))
        for g_idx in range(1, 4):
            maps.append(MapSpec(
                f"rev_limit_guard{g_idx}_{ms}", "rev_limit_scalar",
                0x2378A + (g_idx - 1) * 2 + sd, 1, 1, 2, None, None, "rpm",
                f"{tag} companion fuel-path RPM ceiling guard #{g_idx}.", ms,
            ))
        maps.append(MapSpec(
            f"speed_limit_enable_{ms}", "speed_limit_scalar",
            0x2367C + sd, 1, 1, 2, None, None, "raw_u16be (km/h * 16)",
            f"{tag} top-speed gate in 1/16 km/h (@0x0F8C4; stock 4592=287.0 km/h, "
            "0xFFFF disabled on F21 MS0); 0xFFFF disables slot-6 top-speed selection.", ms,
        ))
        maps.append(MapSpec(
            f"top_speed_rpm_cut_{ms}", "top_speed_rpm_scalar",
            0x23694 + sd, 1, 1, 2, None, None, "rpm",
            f"{tag} slot-6 top-speed RPM cut (@0x0F9A8[6]; stock 12200 RPM, "
            "0xFFFF disabled on F21 MS0); 0xFFFF disables.", ms,
        ))
        maps.append(MapSpec(
            f"top_speed_rpm_vss_fault_{ms}", "top_speed_rpm_scalar",
            0x23696 + sd, 1, 1, 2, None, None, "rpm",
            f"{tag} slot-7 (VSS-fault) top-speed RPM cut (@0x0F9A8[7]; stock 12200 RPM, "
            "0xFFFF disabled on F21 MS0); 0xFFFF disables.", ms,
        ))
    return tuple(maps)


_MEL0405_PTR_BASES = (
    0x2F158, 0x34AAE, 0x2F18A,
    0x2F1D0, 0x2F8A6, 0x2FF7C, 0x30652,
    0x30D28, 0x313FE, 0x31AD4, 0x321AA,
    0x32880, 0x32F56, 0x3362C, 0x33D02,
    0x343D8,
    0x34AC7, 0x34E32, 0x3519D, 0x35508, 0x35873, 0x35BDE, 0x35F49, 0x362B4,
    0x3661F,
    0x3698A, 0x36CF5, 0x37060, 0x373CB,
    0x37736, 0x37759, 0x3777C, 0x3779F,
    0x377C2,
)

_REV_MEL_0405 = CodeRevision(
    code_rev="mel_0405",
    mcu="Renesas M32R (256 KiB big-endian, unified sum, 16 KiB read-only boot)",
    boot_end=BOOT_END,
    independent_boot_sum=False,
    expected_boot_sum=0xD4,
    checksum_offset=0x3FFFC,
    checksum_layout="tail-end-4-ff",
    tail_suffix=TAIL_SUFFIX_0405,
    mikrth_offset=0x2348B,
    ecm_id_offset=0x234B7,
    ign_thresh_offset=0x377C2,
    ign_thresh_ms1_offset=0x3FE2E,
    ign_thresh_len=1,
    map_sets=("ms0", "ms1"),
    map_switch_note=(
        "Selector r12+0xC4FF reads GPIO 0x800700 bit 4 active-low (@0x05E78; "
        "high=0 MS0, low=1 MS1). On 643/672/D01, MS1 equals MS0; on 613, MS1 "
        "matches 643 MS0; on 772, MS1 matches 672 MS0."
    ),
    csum_loop_note=(
        "No independent boot sum; startup @0x01654 sums 8x0x8000 = [0,0x40000) "
        "(fault 0xC300, bypass 0x3FF44&0x80) and scrubber @0x016D0 sweeps "
        "[0,0x40000) in 0x200 steps (fault 0xC400). Stock [0,0x4000) sums to "
        "0xD4 and is enforced read-only."
    ),
    xrefs=(
        (0x01658, 0x008000), (0x0166C, 0x008000), (0x01694, BYPASS_OFFSET),
        (0x016A4, 0x00C300), (0x016A8, 0x807F96), (0x016BC, FLASH_SIZE),
        (0x016F8, FLASH_SIZE), (0x0171C, BYPASS_OFFSET), (0x0172C, 0x00C400),
        (0x0D804, 0x03FE40), (0x0D834, 0x03FE30), (0x0D894, 0x03FE38),
        (0x0E084, 0x03FE68), (0x0E184, 0x03FE88), (0x0E284, 0x03FE48),
        (0x10BD0, 0x03FEA8), (0x12D18, 0x03FEB0), (0x12D30, 0x03FF18),
        (0x12DE8, 0x03FE40), (0x12E0C, 0x03FE30), (0x12E90, 0x03FEF0),
        (0x12ECC, 0x03FF38),
        (0x0F6D0, 0x025F14), (0x12B00, 0x025F14),
        (0x0F6BC, 0x025F1C), (0x12AE0, 0x025F1C),
        (0x0F748, 0x025F54), (0x0FA20, 0x025F84),
        (0x0F95C, 0x025F2C), (0x0F918, 0x025F34),
        (0x0EAC0, 0x026154), (0x0ECA8, 0x02615C), (0x0EF0C, 0x026164),
        (0x12AE8, 0x02699C),
        (0x1F8EC, 0x02348B), (0x07E30, 0x0234B7),
    ),
    code_words=(),
    ptr_tables=(
        PtrTableSpec(
            "mel_0405_maps_ms0_ms1",
            PTR_TABLE_OFFSET,
            _pair_seq(_MEL0405_PTR_BASES, MEL0405_MS1_DELTA),
        ),
        PtrTableSpec("mel_0405_rev_main_ptrs", 0x25F14, (
            0x237B2, 0x2493A, 0x237B4, 0x2493C,
        )),
        PtrTableSpec("mel_0405_top_speed_ramp_ptrs", 0x25F2C, (
            0x237E4, 0x2496C, 0x237E6, 0x2496E,
        )),
        PtrTableSpec("mel_0405_speed_gate_ptrs", 0x25F54, (0x237B6, 0x2493E)),
        PtrTableSpec("mel_0405_gear_rpm_tbl_ptrs", 0x25F84, (0x237C2, 0x2494A)),
        PtrTableSpec("mel_0405_rev_guard_ptrs", 0x26154, (
            0x238F8, 0x24A80, 0x238FA, 0x24A82, 0x238FC, 0x24A84,
        )),
        PtrTableSpec("mel_0405_rev_ign_off_ptrs", 0x2699C, (0x23F46, 0x250CE)),
    ),
    axes=(
        AxisSpec("tps_25_ms0", 0x2F158, 25, 2, "raw_u16be"),
        AxisSpec("map_25_ms0", 0x34AAE, 25, 1, "raw_u8"),
        AxisSpec("rpm_35_ms0", 0x2F18A, 35, 2, "rpm"),
        AxisSpec("tps_25_ms1", 0x377C4, 25, 2, "raw_u16be"),
        AxisSpec("map_25_ms1", 0x3D11A, 25, 1, "raw_u8"),
        AxisSpec("rpm_35_ms1", 0x377F6, 35, 2, "rpm"),
    ),
    maps=_build_mel0405_maps(),
)

_MEL0607_PTR_PREFIX = (
    0x30C20, 0x34A1E, 0x30C52,
    0x30C98, 0x3136E, 0x31A44, 0x3211A,
    0x327F0, 0x32EC6, 0x3359C, 0x33C72,
    0x34348,
    0x34A37, 0x34DA2, 0x3510D, 0x35478, 0x357E3, 0x35B4E,
    0x35EB9, 0x36224, 0x3658F, 0x368FA, 0x36C65, 0x36FD0,
    0x3733B,
    0x376A6, 0x37A11, 0x37D7C, 0x380E7,
    0x38452, 0x38475, 0x38476,
)

_REV_MEL_0607 = CodeRevision(
    code_rev="mel_0607",
    mcu="Renesas M32R (256 KiB big-endian, independent 16 KiB boot)",
    boot_end=BOOT_END,
    independent_boot_sum=True,
    expected_boot_sum=0x00,
    checksum_offset=0x3FFF8,
    checksum_layout="tail-end-8-aaaa",
    tail_suffix=TAIL_SUFFIX_0607,
    mikrth_offset=0x23355,
    ecm_id_offset=0x23381,
    ign_thresh_offset=0x38475,
    ign_thresh_ms1_offset=0x3FD7D,
    ign_thresh_len=2,
    map_sets=("ms0", "ms1"),
    map_switch_note=(
        "Selector r12+0xC421 reads GPIO 0x800700 bit 4 active-low (@0x05D28; "
        "high=0 MS0, low=1 MS1). On A22/D21, MS1 equals MS0; on F21, MS1 "
        "matches D21 MS0; on L22, MS1 matches A22 MS0 (including ign thresholds "
        "(2,4) vs MS0 (2,5))."
    ),
    csum_loop_note=(
        "boot [0,0x4000) @0x016C0 (sum==0, unconditional halt 0xC300, no bypass); "
        "app [0x4000,0x40000) @0x01704 (10x0x6000) and scrubber @0x01780 "
        "(0x200 steps, fault 0xC400, bypass 0x3FF44&0x80)."
    ),
    xrefs=(
        (0x016C4, 0x004000), (0x016F0, 0x00C300), (0x016F4, 0x807F96),
        (0x01704, 0x004000), (0x01708, 0x006000), (0x01744, BYPASS_OFFSET),
        (0x01754, 0x00C300), (0x0176C, FLASH_SIZE),
        (0x017A8, FLASH_SIZE), (0x017CC, BYPASS_OFFSET), (0x017DC, 0x00C400),
        (0x0D730, 0x03FE40), (0x0D760, 0x03FE30), (0x0D7C0, 0x03FE38),
        (0x0DF50, 0x03FE68), (0x0E008, 0x03FE48), (0x10A84, 0x03FE88),
        (0x12A50, 0x03FE90), (0x12B20, 0x03FE40), (0x12B44, 0x03FE30),
        (0x12B84, 0x03FF18), (0x12BC8, 0x03FEF0), (0x12C04, 0x03FF20),
        (0x12C4C, 0x03FF28),
        (0x0F84C, 0x025FF4), (0x12838, 0x025FF4),
        (0x0F838, 0x025FFC), (0x12818, 0x025FFC),
        (0x0F8C4, 0x026004), (0x0F9A8, 0x026034),
        (0x0E838, 0x0261E4), (0x0EB14, 0x0261EC), (0x0EF08, 0x0261F4),
        (0x12820, 0x026AC4),
        (0x1F048, 0x023355), (0x07C8C, 0x023381),
    ),
    # Clean 32-bit words at the 6 sites hit by +0x80 bit-7 flips in corrupted A21.
    code_words=(
        (0x03450, 0x42012001),
        (0x03454, 0x80420100),
        (0x082FC, 0x504200AB),
        (0x172A8, 0x7CEFF000),
        (0x1BF00, 0x7EBDF000),
        (0x22720, 0x06000C12),
    ),
    ptr_tables=(
        PtrTableSpec(
            "mel_0607_maps_ms0_ms1",
            PTR_TABLE_OFFSET,
            _pair_seq(_MEL0607_PTR_PREFIX, MEL0607_MS1_DELTA)
            + (0x24375, 0x255FB, 0x38477, 0x3FD7F),
        ),
        PtrTableSpec("mel_0607_rev_main_ptrs", 0x25FF4, (
            0x23678, 0x24904, 0x2367A, 0x24906,
        )),
        PtrTableSpec("mel_0607_speed_gate_ptrs", 0x26004, (0x2367C, 0x24908)),
        PtrTableSpec("mel_0607_gear_rpm_tbl_ptrs", 0x26034, (0x23688, 0x24914)),
        PtrTableSpec("mel_0607_rev_guard_ptrs", 0x261E4, (
            0x2378A, 0x24A16, 0x2378C, 0x24A18, 0x2378E, 0x24A1A,
        )),
        PtrTableSpec("mel_0607_rev_ign_off_ptrs", 0x26AC4, (0x23F38, 0x251C4)),
    ),
    axes=(
        AxisSpec("tps_25_ms0", 0x30C20, 25, 2, "raw_u16be"),
        AxisSpec("map_25_ms0", 0x34A1E, 25, 1, "raw_u8"),
        AxisSpec("rpm_35_ms0", 0x30C52, 35, 2, "rpm"),
        AxisSpec("tps_25_ms1", 0x38528, 25, 2, "raw_u16be"),
        AxisSpec("map_25_ms1", 0x3C326, 25, 1, "raw_u8"),
        AxisSpec("rpm_35_ms1", 0x3855A, 35, 2, "rpm"),
    ),
    maps=_build_mel0607_maps(),
)


def _assert_revision_disjoint(rev: CodeRevision) -> None:
    seen: set[int] = set()
    protected = (
        set(range(0, rev.boot_end))
        | set(range(rev.mikrth_offset, rev.mikrth_offset + 6))
        | set(range(rev.ecm_id_offset, rev.ecm_id_offset + 12))
        | set(range(rev.ign_thresh_offset, rev.ign_thresh_offset + rev.ign_thresh_len))
        | set(range(rev.ign_thresh_ms1_offset, rev.ign_thresh_ms1_offset + rev.ign_thresh_len))
        | {BYPASS_OFFSET, PRE_SW_OFFSET, PRE_SW_OFFSET + 1}
        | set(range(SW_ID_OFFSET, FLASH_SIZE))
    )
    for pt in rev.ptr_tables:
        protected |= set(range(pt.address, pt.address + len(pt.expected) * 4))
    for spec in rev.maps:
        span = set(range(spec.z_address, spec.z_address + spec.byte_size))
        assert not (span & seen), f"{rev.code_rev}: overlapping map {spec.name}"
        assert not (span & protected), f"{rev.code_rev}: {spec.name} hits protected byte"
        seen |= span


for _rev in (_REV_MEL_0405, _REV_MEL_0607):
    _assert_revision_disjoint(_rev)

assert len(_REV_MEL_0405.maps) == 70
assert len(_REV_MEL_0607.maps) == 62

_REV_BY_SW_ID: dict[bytes, CodeRevision] = {
    b"MELA50P ": _REV_MEL_0405,
    b"MELF101 ": _REV_MEL_0405,
    b"MELG305 ": _REV_MEL_0607,
}


def _mk(
    part: str,
    sw: str,
    ecm_hex: str,
    years: str,
    region: str,
    source_repo: str,
    rev: CodeRevision,
    ign_thr: tuple[int, ...],
    ign_thr_ms1: tuple[int, ...],
    ms1_note: str,
    sha256: str,
    md5: str,
) -> CalibrationProfile:
    sw_raw = sw.encode("ascii")
    assert len(sw_raw) == 8
    ecm_raw = bytes.fromhex(ecm_hex)
    assert len(ecm_raw) == 5
    return CalibrationProfile(
        ecu_id=part.lower(),
        part_number=part,
        sw_id=sw.rstrip(" "),
        sw_id_raw=sw_raw,
        ecm_id=ecm_hex.upper(),
        ecm_id_raw=ecm_raw,
        model=f"Honda CBR1000RR Fireblade SC57 ({part})",
        years=years,
        region=region,
        source_repo=source_repo,
        revision=rev,
        ign_thresh_expected=ign_thr,
        ign_thresh_ms1_expected=ign_thr_ms1,
        ms1_note=ms1_note,
        reference_sha256=sha256,
        reference_md5=md5,
        axis_by_name={ax.name: ax for ax in rev.axes},
        map_by_name={m.name: m for m in rev.maps},
    )


_H = "HondaECU@db0a6cb8 (GPL-3.0)"
_A = "ApexECUVault@9fb8f2f5 (MIT)"

PROFILES: tuple[CalibrationProfile, ...] = (
    # mel_0405 (2004-2005 SC57a, 5 IDs)
    _mk("38770-MEL-613", "MELA50P ", "01000f0202", "2004-2005", "Market 02 (E/UK)", _A,
        _REV_MEL_0405, (4,), (4,),
        "Stock MS1 is a byte-identical cross-copy of 38770-MEL-643 MS0 (16,027 diffs vs MS0).",
        "67305fa9ea9c671acea73a0c48ee0d4484d71147df2ac2fbc34df29b8d0b2579",
        "a3547c584cc4e065b70ce8c98256510a"),
    _mk("38770-MEL-643", "MELA50P ", "01000f0102", "2004-2005", "Market 01 (EU/ED)", _A,
        _REV_MEL_0405, (4,), (4,),
        "Stock MS1 is byte-identical to MS0.",
        "e7e97cb4b7104a9f868d597d57c560e77ae53e61f51eb44fe4c079aacb8f5f20",
        "31bfcee982044e15831cfcdb5ce2a5fc"),
    _mk("38770-MEL-672", "MELA50P ", "01000f0401", "2004-2005", "Market 04 (US/A, 12,350 RPM)", _A,
        _REV_MEL_0405, (4,), (4,),
        "Stock MS1 is byte-identical to MS0.",
        "053ddfec6564c3a91892eff8a2428d76abf11cefdb764eecb70a120b4717c28d",
        "216ca37427461715240efac4ae495c6e"),
    _mk("38770-MEL-772", "MELA50P ", "01000f0501", "2004-2005", "Market 05 (CA/L, 12,350 RPM)", _A,
        _REV_MEL_0405, (4,), (4,),
        "Stock MS1 is a byte-identical cross-copy of 38770-MEL-672 MS0 (15,934 diffs vs MS0).",
        "ec9ccfb1971c0f3bc374d1179d2585288a06c292c9c0bc3c9fb9cf22fb4d7478",
        "afe0a882abb63e22a6c1f66ecc3a00e3"),
    _mk("38770-MEL-D01", "MELF101 ", "01001a0101", "2004-2005", "Market 01 (EU/ED)", _A,
        _REV_MEL_0405, (4,), (4,),
        "Stock MS1 is byte-identical to MS0.",
        "98a8b5911edd4126335d9c5e3b7d54b1a724987d4bb478e6edda0d886cf07bc0",
        "5317f766f02332817a51adac55950d7e"),
    # mel_0607 (2006-2007 SC57b, 4 clean IDs; A21 refused)
    _mk("38770-MEL-A22", "MELG305 ", "01002b0402", "2006-2007", "Market 04 (US/A)", _H,
        _REV_MEL_0607, (2, 4), (2, 4),
        "Stock MS1 is byte-identical to MS0 (ign thresholds (2,4): G1 / G2-G3 / G4-G6).",
        "d1edd38e143fccb6b48076c1b4570774b44cd2d732eefaf0e2a3de0675cb0b7b",
        "9a4aefc92652927b5de9de4a73dc6d71"),
    _mk("38770-MEL-D21", "MELG305 ", "01002b0101", "2006-2007", "Market 01 (EU/ED)", _H,
        _REV_MEL_0607, (3, 5), (3, 5),
        "Stock MS1 is byte-identical to MS0 (ign thresholds (3,5): G1-G2 / G3-G4 / G5-G6).",
        "78d71007c90e66e38293afba3cae4ce07464d5b3e7baea152bb881a9e5cd3611",
        "3b5a0171e7a88090ec4465ec28426bad"),
    _mk("38770-MEL-F21", "MELG305 ", "01002b0301", "2006-2007",
        "Market 03 (FR, 12,150 RPM MS0)", _H,
        _REV_MEL_0607, (3, 5), (3, 5),
        "Stock MS1 is a byte-identical cross-copy of 38770-MEL-D21 MS0 (9,240 diffs vs MS0); "
        "MS0 disables the top-speed gate and slot-6/7 RPM cuts (0xFFFF).",
        "304d2bd9631c4da27af028b49bcc51a648a9b44a5a53cce850a6d101114e8c1f",
        "105661b8aebe610ea9789a1880c41daa"),
    _mk("38770-MEL-L22", "MELG305 ", "01002b0502", "2006-2007", "Market 05 (CA/L)", _A,
        _REV_MEL_0607, (2, 5), (2, 4),
        "Stock MS1 is a byte-identical cross-copy of 38770-MEL-A22 MS0 (17,808 diffs vs MS0); "
        "MS0 ign thresholds are (2,5) (G1 / G2-G4 / G5-G6) while MS1 is (2,4) (G1 / G2-G3 / G4-G6).",
        "060310a2243a27886ca921795969591f99ebd6edb17308a0a7f7644cae8bbafa",
        "822879077bf8bf50c3abef2a8674b2f8"),
)

_BY_KEY: dict[tuple[bytes, bytes], CalibrationProfile] = {
    (p.sw_id_raw, p.ecm_id_raw): p for p in PROFILES
}
assert len(_BY_KEY) == len(PROFILES) == 9
assert len({p.ecu_id for p in PROFILES}) == 9
assert len({p.ecm_id_raw for p in PROFILES}) == 9


def _check_ld24(data: bytes, pc: int, target: int) -> bool:
    if pc < 0 or pc + 4 > FLASH_SIZE or (pc & 3):
        return False
    w = struct.unpack_from(">I", data, pc)[0]
    return (w >> 28) == 0xE and (w & 0xFFFFFF) == target


def _fail_early(
    size: int,
    sha256: str,
    msg: str,
    *,
    sw_id: str | None = None,
    ecm_id: str | None = None,
    code_rev: str | None = None,
    checksum_offset: int | None = None,
    stored: int | None = None,
    boot_end: int | None = None,
    independent_boot_sum: bool | None = None,
    expected_boot_sum: int | None = None,
    boot_sum: int | None = None,
    app_sum: int | None = None,
    full_sum: int | None = None,
) -> VerificationReport:
    return VerificationReport(
        ok=False, layout_ok=False, checksum_ok=False, boot_ok=False,
        app_ok=False, bypass_ok=False, repairable=False, editable=False,
        size=size, sha256=sha256, ecu_id=None, sw_id=sw_id, ecm_id=ecm_id,
        code_rev=code_rev, checksum_offset=checksum_offset,
        checksum_layout=None, stored_checksum=stored, boot_end=boot_end,
        independent_boot_sum=independent_boot_sum,
        expected_boot_sum=expected_boot_sum,
        boot_sum=boot_sum, app_sum=app_sum, full_sum=full_sum,
        profile=None, errors=(msg,), blocked_reason=msg,
    )


def _read_axis(data: bytes, ax: AxisSpec) -> list[int]:
    fmt = f">{ax.count}{'B' if ax.elem_bytes == 1 else 'H'}"
    return list(struct.unpack_from(fmt, data, ax.address))


def verify_image(raw: bytes | bytearray | memoryview) -> VerificationReport:
    """Verify a 256 KiB Honda Keihin CBR1000RR SC57 (``MEL``) M32R image."""
    data = bytes(raw)
    size = len(data)
    sha256 = hashlib.sha256(data).hexdigest()

    if size != FLASH_SIZE:
        return _fail_early(
            size, sha256, f"expected {FLASH_SIZE} bytes (256 KiB), got {size}"
        )

    sw_raw = data[SW_ID_OFFSET : SW_ID_OFFSET + 8]
    sw_text = sw_raw.rstrip(b" ").decode("ascii", errors="replace")
    rev = _REV_BY_SW_ID.get(sw_raw)
    if rev is None:
        return _fail_early(
            size, sha256, f"unsupported SC57 SW ID {sw_raw!r} at 0x3FFDE",
            sw_id=sw_text,
        )

    cs_off = rev.checksum_offset
    stored = data[cs_off]
    boot_sum = sum(data[: rev.boot_end]) & 0xFF
    app_sum = sum(data[rev.boot_end :]) & 0xFF
    full_sum = (boot_sum + app_sum) & 0xFF

    early_kw: dict[str, Any] = {
        "sw_id": sw_text,
        "code_rev": rev.code_rev,
        "checksum_offset": cs_off,
        "stored": stored,
        "boot_end": rev.boot_end,
        "independent_boot_sum": rev.independent_boot_sum,
        "expected_boot_sum": rev.expected_boot_sum,
        "boot_sum": boot_sum,
        "app_sum": app_sum,
        "full_sum": full_sum,
    }

    pad_len = cs_off - POST_SW_PAD_OFFSET
    if data[POST_SW_PAD_OFFSET:cs_off] != b"\xff" * pad_len:
        return _fail_early(
            size, sha256,
            f"missing {pad_len}-byte 0xFF pad at 0x{POST_SW_PAD_OFFSET:05X}..0x{cs_off:05X}",
            **early_kw,
        )

    if data[cs_off + 1 : FLASH_SIZE] != rev.tail_suffix:
        return _fail_early(
            size, sha256,
            f"tail suffix at 0x{cs_off + 1:05X} does not match {rev.checksum_layout}",
            **early_kw,
        )

    ecm_raw = data[rev.ecm_id_offset : rev.ecm_id_offset + 5]
    ecm_hex = ecm_raw.hex().upper()
    early_kw["ecm_id"] = ecm_hex
    refused_msg = REFUSED_ECM_IDS.get(ecm_raw)
    if refused_msg is not None:
        return _fail_early(size, sha256, refused_msg, **early_kw)

    prof = _BY_KEY.get((sw_raw, ecm_raw))
    if prof is None:
        return _fail_early(
            size, sha256,
            f"unsupported SC57 ECMID {ecm_hex} at 0x{rev.ecm_id_offset:05X} for SW {sw_text!r}",
            **early_kw,
        )

    errors: list[str] = []

    vec0 = struct.unpack_from(">I", data, 0)[0]
    if vec0 != RESET_VEC0:
        errors.append(f"reset word 0x{vec0:08X} != 0x{RESET_VEC0:08X}")

    if data[rev.mikrth_offset : rev.mikrth_offset + 6] != MIKRTH_MARKER:
        errors.append(f"missing MIKRTH marker at 0x{rev.mikrth_offset:05X}")
    if data[rev.ecm_id_offset + 5 : rev.ecm_id_offset + 12] != ECMID_SUFFIX:
        errors.append(f"unexpected ECMID suffix at 0x{rev.ecm_id_offset + 5:05X}")

    expected_pre_sw = prof.ecm_id_raw[3:5]
    got_pre_sw = data[PRE_SW_OFFSET : PRE_SW_OFFSET + 2]
    if got_pre_sw != expected_pre_sw:
        errors.append(
            f"pre-SW bytes {got_pre_sw.hex().upper()} at 0x{PRE_SW_OFFSET:05X} "
            f"!= {expected_pre_sw.hex().upper()}"
        )

    for pc, target in rev.xrefs:
        if not _check_ld24(data, pc, target):
            errors.append(f"M32R ld24 xref mismatch at 0x{pc:05X} -> 0x{target:06X}")

    for off, expected_word in rev.code_words:
        got_word = struct.unpack_from(">I", data, off)[0]
        if got_word != expected_word:
            errors.append(
                f"code/data word 0x{got_word:08X} at 0x{off:05X} != 0x{expected_word:08X} "
                "(possible bit-flip corruption)"
            )

    for pt in rev.ptr_tables:
        got = struct.unpack_from(f">{len(pt.expected)}I", data, pt.address)
        if got != pt.expected:
            errors.append(f"pointer table {pt.label!r} mismatch at 0x{pt.address:05X}")

    got_thr = tuple(data[rev.ign_thresh_offset : rev.ign_thresh_offset + rev.ign_thresh_len])
    if got_thr != prof.ign_thresh_expected:
        errors.append(
            f"MS0 ign bank thresholds {list(got_thr)} at 0x{rev.ign_thresh_offset:05X} "
            f"!= {list(prof.ign_thresh_expected)}"
        )
    got_mthr = tuple(
        data[rev.ign_thresh_ms1_offset : rev.ign_thresh_ms1_offset + rev.ign_thresh_len]
    )
    if got_mthr != prof.ign_thresh_ms1_expected:
        errors.append(
            f"MS1 ign bank thresholds {list(got_mthr)} at 0x{rev.ign_thresh_ms1_offset:05X} "
            f"!= {list(prof.ign_thresh_ms1_expected)}"
        )

    for ax in rev.axes:
        vals = _read_axis(data, ax)
        if not all(vals[i] < vals[i + 1] for i in range(ax.count - 1)):
            errors.append(f"axis {ax.name!r} at 0x{ax.address:05X} is not strictly increasing")

    layout_ok = not errors

    bypass_val = data[BYPASS_OFFSET]
    bypass_ok = (bypass_val & BYPASS_BIT_MASK) == 0
    if not bypass_ok:
        errors.append(
            f"checksum bypass bit 7 is set at 0x{BYPASS_OFFSET:05X} (0x{bypass_val:02X}); "
            "refusing image"
        )

    boot_ok = boot_sum == rev.expected_boot_sum
    if not boot_ok:
        errors.append(
            f"bootloader byte sum [0x00000, 0x{rev.boot_end:05X}) mod 256 is "
            f"0x{boot_sum:02X} != expected 0x{rev.expected_boot_sum:02X} "
            "(read-only; repair refused)"
        )

    if rev.independent_boot_sum:
        app_ok = app_sum == 0
        if not app_ok:
            errors.append(
                f"application byte sum [0x{rev.boot_end:05X}, 0x40000) mod 256 is "
                f"0x{app_sum:02X} != 0"
            )
    else:
        app_ok = full_sum == 0
        if not app_ok:
            errors.append(
                f"full-image byte sum [0x00000, 0x40000) mod 256 is 0x{full_sum:02X} != 0"
            )

    cs_rep = _cs.verify_honda_keihin(data)
    cs_ok = bool(cs_rep and cs_rep.get("ok"))
    cs_layout = cs_rep.get("checksum_layout") if cs_rep else None
    if cs_layout != rev.checksum_layout:
        errors.append(
            f"unexpected honda_keihin checksum layout {cs_layout!r} "
            f"(expected {rev.checksum_layout!r})"
        )
        layout_ok = False
    checksum_ok = boot_ok and app_ok and cs_ok

    repairable = layout_ok and boot_ok and bypass_ok
    ok = repairable and checksum_ok
    blocked_reason = "; ".join(errors) if errors else None

    return VerificationReport(
        ok=ok, layout_ok=layout_ok, checksum_ok=checksum_ok, boot_ok=boot_ok,
        app_ok=app_ok, bypass_ok=bypass_ok, repairable=repairable, editable=ok,
        size=size, sha256=sha256, ecu_id=prof.ecu_id, sw_id=prof.sw_id,
        ecm_id=prof.ecm_id, code_rev=rev.code_rev,
        checksum_offset=cs_off,
        checksum_layout=cs_layout or rev.checksum_layout,
        stored_checksum=stored, boot_end=rev.boot_end,
        independent_boot_sum=rev.independent_boot_sum,
        expected_boot_sum=rev.expected_boot_sum,
        boot_sum=boot_sum, app_sum=app_sum, full_sum=full_sum,
        profile=prof, errors=tuple(errors), blocked_reason=blocked_reason,
    )


def _read_elem(buf: bytes | bytearray, off: int, elem_bytes: int) -> int:
    return buf[off] if elem_bytes == 1 else (buf[off] << 8) | buf[off + 1]


def _write_elem(buf: bytearray, off: int, elem_bytes: int, val: int) -> None:
    if elem_bytes == 1:
        buf[off] = val
    else:
        struct.pack_into(">H", buf, off, val)


def _max_raw_for(spec: MapSpec) -> int:
    if spec.category == "injector_balance":
        return STAGING_MAX_RAW
    if spec.category in OFFSET_CATEGORIES:
        return IGN8_MAX_RAW
    return 0xFF if spec.elem_bytes == 1 else 0xFFFF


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
        "map_set": spec.map_set,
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
    if spec.category == "rev_limit_pair":
        entry["resume_raw"] = vals[0]
        entry["cut_raw"] = vals[1]
    elif spec.category in SCALAR_CATEGORIES:
        entry["value_raw"] = vals[0]
        if spec.category in DISABLEABLE_SCALAR_CATEGORIES:
            disabled = vals[0] == DISABLED_U16
            entry["disabled"] = disabled
            if spec.category == "speed_limit_scalar":
                entry["value_kmh"] = None if disabled else round(vals[0] / SPEED_SCALE, 4)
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
    """Read-only inspection of a verified Honda Keihin SC57 256 KiB image."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaKeihinSc57Error(rep.blocked_reason or "cannot inspect unverified SC57 image")
    prof = rep.profile
    rev = prof.revision
    if map_name is not None and map_name not in prof.map_by_name:
        raise HondaKeihinSc57Error(f"unknown map {map_name!r} for {prof.ecu_id}")

    axes_out = {
        ax.name: {
            "offset": f"0x{ax.address:05X}",
            "count": ax.count,
            "elem_bytes": ax.elem_bytes,
            "unit": ax.unit,
            "values": _read_axis(data, ax),
        }
        for ax in rev.axes
    }
    maps_out = [
        _summarize_map(data, prof, spec, include_grid=(spec.name == map_name))
        for spec in rev.maps
    ]
    prof_info: dict[str, Any] = {
        "ecu_id": prof.ecu_id,
        "part_number": prof.part_number,
        "sw_id": prof.sw_id,
        "ecm_id": prof.ecm_id,
        "ecm_id_offset": f"0x{rev.ecm_id_offset:05X}",
        "code_rev": rev.code_rev,
        "model": prof.model,
        "years": prof.years,
        "mcu": rev.mcu,
        "region": prof.region,
        "source_repo": prof.source_repo,
        "boot_end": f"0x{rev.boot_end:05X}",
        "independent_boot_sum": rev.independent_boot_sum,
        "mikrth_offset": f"0x{rev.mikrth_offset:05X}",
        "bypass_offset": f"0x{BYPASS_OFFSET:05X}",
        "ign_bank_thresholds_offset": f"0x{rev.ign_thresh_offset:05X}",
        "ign_bank_thresholds": list(prof.ign_thresh_expected),
        "ign_bank_thresholds_ms1_offset": f"0x{rev.ign_thresh_ms1_offset:05X}",
        "ign_bank_thresholds_ms1": list(prof.ign_thresh_ms1_expected),
        "map_sets": list(rev.map_sets),
        "map_switch_note": rev.map_switch_note,
        "ms1_note": prof.ms1_note,
        "reference_sha256": prof.reference_sha256,
        "reference_md5": prof.reference_md5,
        "matches_reference_sha256": rep.sha256 == prof.reference_sha256,
        "csum_loop_note": rev.csum_loop_note,
    }
    return {
        "writes_file": False,
        "path": path,
        "verification": rep.as_dict(),
        "profile": prof_info,
        "axes": axes_out,
        "maps": maps_out,
        "selected_map": map_name,
        "flash_ready": False,
        "hardware_tested": False,
        "upstream_source": UPSTREAM_SOURCE,
    }


def _require_int(val: Any, label: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise HondaKeihinSc57Error(f"{label} must be an integer")
    return val


def _require_num(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise HondaKeihinSc57Error(f"{label} must be a finite number")
    return float(val)


def _round_half_away(x: float) -> int:
    return int(math.floor(x + 0.5)) if x >= 0 else -int(math.floor(-x + 0.5))


def apply_edits(
    raw: bytes | bytearray | memoryview,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    allow_checksum_repair: bool = False,
) -> BuildResult:
    """Apply bounded calibration edits and update the single checksum byte."""
    if not isinstance(edits, list):
        raise HondaKeihinSc57Error("edits must be a JSON list")
    data = bytes(raw)
    src_sha = hashlib.sha256(data).hexdigest()
    if expected_source_sha256 is not None:
        if not isinstance(expected_source_sha256, str) or src_sha != expected_source_sha256.strip():
            raise HondaKeihinSc57Error(
                f"source SHA-256 mismatch: expected {expected_source_sha256!r}, got {src_sha}"
            )

    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok or not rep.repairable:
        raise HondaKeihinSc57Error(rep.blocked_reason or "image cannot be verified or edited")
    if not rep.checksum_ok and not allow_checksum_repair:
        raise HondaKeihinSc57Error(
            "source checksum is invalid; pass allow_checksum_repair=true to repair it"
        )

    prof = rep.profile
    rev = prof.revision
    cs_off = rev.checksum_offset
    by_name = prof.map_by_name
    out = bytearray(data)
    touched: set[int] = set()
    changed_cells = 0
    applied: list[dict[str, Any]] = []

    def _claim(off: int, length: int, label: str) -> None:
        if off < rev.boot_end or off + length > PTR_TABLE_OFFSET:
            raise HondaKeihinSc57Error(
                f"refusing to write outside editable app region at 0x{off:05X}"
            )
        span = set(range(off, off + length))
        if span & touched:
            raise HondaKeihinSc57Error(f"overlapping edit touching {label} at 0x{off:05X}")
        touched.update(span)

    for idx, ed in enumerate(edits):
        if not isinstance(ed, dict):
            raise HondaKeihinSc57Error(f"edit[{idx}] must be a JSON object")
        kind = ed.get("kind")
        mname = ed.get("map")
        if not isinstance(mname, str) or mname not in by_name:
            raise HondaKeihinSc57Error(f"edit[{idx}] unknown map {mname!r} for {prof.ecu_id}")
        spec = by_name[mname]

        if kind == "cell":
            extra = set(ed) - {"kind", "map", "row", "col", "raw"}
            if extra:
                raise HondaKeihinSc57Error(f"edit[{idx}] unknown cell fields: {sorted(extra)}")
            if spec.category not in MAP_CATEGORIES:
                raise HondaKeihinSc57Error(
                    f"edit[{idx}] use rev_limit/scalar kind for {spec.category!r}"
                )
            row = _require_int(ed.get("row"), f"edit[{idx}].row")
            col = _require_int(ed.get("col"), f"edit[{idx}].col")
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            if not (0 <= row < spec.rows and 0 <= col < spec.cols):
                raise HondaKeihinSc57Error(
                    f"edit[{idx}] ({row},{col}) outside {spec.rows}x{spec.cols}"
                )
            off = spec.z_address + (row * spec.cols + col) * spec.elem_bytes
            old_raw = _read_elem(out, off, spec.elem_bytes)
            hi = _max_raw_for(spec)
            if not (0 <= new_raw <= hi):
                raise HondaKeihinSc57Error(f"edit[{idx}].raw {new_raw} outside 0..{hi}")
            if spec.category in OFFSET_CATEGORIES:
                if abs(new_raw - old_raw) > IGN8_DELTA_MAX:
                    raise HondaKeihinSc57Error(
                        f"edit[{idx}] ignition delta {new_raw - old_raw:+d} "
                        f"exceeds +-{IGN8_DELTA_MAX}"
                    )
            else:
                margin = max(
                    int(math.ceil(abs(old_raw) * SCALE_PCT_MAX / 100.0)),
                    CELL_SMALL_ABS_MARGIN,
                )
                if abs(new_raw - old_raw) > margin:
                    raise HondaKeihinSc57Error(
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
                raise HondaKeihinSc57Error(f"edit[{idx}] unknown scale fields: {sorted(extra)}")
            if spec.category not in SCALE_CATEGORIES:
                raise HondaKeihinSc57Error(
                    f"edit[{idx}] kind='scale' is not allowed on {spec.category!r} maps"
                )
            pct = _require_num(ed.get("pct"), f"edit[{idx}].pct")
            if not (-SCALE_PCT_MAX <= pct <= SCALE_PCT_MAX):
                raise HondaKeihinSc57Error(f"edit[{idx}].pct {pct} outside +-{SCALE_PCT_MAX:.0f}%")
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
                raise HondaKeihinSc57Error(f"edit[{idx}] unknown offset fields: {sorted(extra)}")
            if spec.category not in OFFSET_CATEGORIES:
                raise HondaKeihinSc57Error(
                    f"edit[{idx}] kind='offset' is allowed on ignition maps only"
                )
            delta = _require_int(ed.get("delta_raw"), f"edit[{idx}].delta_raw")
            if not (-IGN8_DELTA_MAX <= delta <= IGN8_DELTA_MAX):
                raise HondaKeihinSc57Error(
                    f"edit[{idx}].delta_raw {delta} exceeds +-{IGN8_DELTA_MAX}"
                )
            _claim(spec.z_address, spec.byte_size, spec.name)
            delta_cnt = 0
            for i in range(spec.cells):
                off = spec.z_address + i
                old_raw = out[off]
                new_raw = max(0, min(IGN8_MAX_RAW, old_raw + delta))
                if new_raw != old_raw:
                    out[off] = new_raw
                    changed_cells += 1
                    delta_cnt += 1
            applied.append({
                "kind": "offset", "map": spec.name, "delta_raw": delta,
                "changed_cells": delta_cnt,
            })

        elif kind == "rev_limit":
            extra = set(ed) - {"kind", "map", "resume_rpm", "cut_rpm"}
            if extra:
                raise HondaKeihinSc57Error(
                    f"edit[{idx}] unknown rev_limit fields: {sorted(extra)}"
                )
            if spec.category != "rev_limit_pair":
                raise HondaKeihinSc57Error(
                    f"edit[{idx}] kind='rev_limit' requires a rev-limit pair, got {spec.name!r}"
                )
            resume = _require_int(ed.get("resume_rpm"), f"edit[{idx}].resume_rpm")
            cut = _require_int(ed.get("cut_rpm"), f"edit[{idx}].cut_rpm")
            old_res, old_cut = struct.unpack_from(">HH", out, spec.z_address)
            if not (REV_MAIN_MIN_RPM <= resume <= REV_MAIN_MAX_RPM):
                raise HondaKeihinSc57Error(
                    f"edit[{idx}].resume_rpm {resume} outside "
                    f"{REV_MAIN_MIN_RPM}..{REV_MAIN_MAX_RPM}"
                )
            if not (REV_MAIN_MIN_RPM <= cut <= REV_MAIN_MAX_RPM):
                raise HondaKeihinSc57Error(
                    f"edit[{idx}].cut_rpm {cut} outside {REV_MAIN_MIN_RPM}..{REV_MAIN_MAX_RPM}"
                )
            if cut - resume < REV_MAIN_MIN_HYST_RPM:
                raise HondaKeihinSc57Error(
                    f"edit[{idx}] cut_rpm - resume_rpm must be >= {REV_MAIN_MIN_HYST_RPM}"
                )
            if (
                abs(resume - old_res) > REV_MAIN_DELTA_MAX_RPM
                or abs(cut - old_cut) > REV_MAIN_DELTA_MAX_RPM
            ):
                raise HondaKeihinSc57Error(
                    f"edit[{idx}] rev-limit step exceeds +-{REV_MAIN_DELTA_MAX_RPM} RPM "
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
                raise HondaKeihinSc57Error(f"edit[{idx}] unknown scalar fields: {sorted(extra)}")
            if spec.category not in SCALAR_CATEGORIES:
                raise HondaKeihinSc57Error(
                    f"edit[{idx}] kind='scalar' is only for scalar limiter entries"
                )
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            old_raw = struct.unpack_from(">H", out, spec.z_address)[0]
            disableable = spec.category in DISABLEABLE_SCALAR_CATEGORIES
            if disableable and new_raw == DISABLED_U16:
                pass
            else:
                if spec.category == "rev_limit_offset":
                    lo, hi, step = (
                        REV_IGN_OFFSET_MIN_RPM,
                        REV_IGN_OFFSET_MAX_RPM,
                        REV_IGN_OFFSET_DELTA_MAX_RPM,
                    )
                elif spec.category == "speed_limit_scalar":
                    lo, hi, step = (
                        SPEED_LIMIT_MIN_RAW,
                        SPEED_LIMIT_MAX_RAW,
                        SPEED_LIMIT_DELTA_MAX_RAW,
                    )
                else:
                    lo, hi, step = REV_MAIN_MIN_RPM, REV_MAIN_MAX_RPM, REV_MAIN_DELTA_MAX_RPM
                if not (lo <= new_raw <= hi):
                    raise HondaKeihinSc57Error(f"edit[{idx}].raw {new_raw} outside {lo}..{hi}")
                if not (disableable and old_raw == DISABLED_U16) and abs(new_raw - old_raw) > step:
                    raise HondaKeihinSc57Error(
                        f"edit[{idx}] scalar step exceeds +-{step} (current {old_raw})"
                    )
            _claim(spec.z_address, 2, spec.name)
            if new_raw != old_raw:
                struct.pack_into(">H", out, spec.z_address, new_raw)
                changed_cells += 1
            applied.append({
                "kind": "scalar", "map": spec.name, "before": old_raw, "after": new_raw,
            })

        else:
            raise HondaKeihinSc57Error(
                f"edit[{idx}] unsupported kind {kind!r}; expected "
                "'cell', 'scale', 'offset', 'rev_limit', or 'scalar'"
            )

    repaired = _cs.repair_honda_keihin(bytes(out))
    if repaired[: rev.boot_end] != data[: rev.boot_end]:
        raise HondaKeihinSc57Error("internal guard: bootloader region changed")
    if repaired[BYPASS_OFFSET] != data[BYPASS_OFFSET]:
        raise HondaKeihinSc57Error("internal guard: bypass flag byte changed")
    if (
        repaired[rev.ecm_id_offset : rev.ecm_id_offset + 5]
        != data[rev.ecm_id_offset : rev.ecm_id_offset + 5]
    ):
        raise HondaKeihinSc57Error("internal guard: ECMID bytes changed")
    allowed = touched | {cs_off}
    changed_bytes = 0
    for i in range(FLASH_SIZE):
        if repaired[i] != data[i]:
            if i not in allowed:
                raise HondaKeihinSc57Error(f"internal guard: unexpected byte change at 0x{i:05X}")
            changed_bytes += 1

    post = verify_image(repaired)
    if not post.ok:
        raise HondaKeihinSc57Error(
            f"post-repair verification failed: {post.blocked_reason or 'unknown error'}"
        )

    return BuildResult(
        output_bytes=repaired,
        source_sha256=src_sha,
        output_sha256=hashlib.sha256(repaired).hexdigest(),
        ecu_id=prof.ecu_id,
        sw_id=prof.sw_id,
        ecm_id=prof.ecm_id,
        code_rev=rev.code_rev,
        part_number=prof.part_number,
        model=prof.model,
        checksum_offset=cs_off,
        checksum_layout=rev.checksum_layout,
        checksum_before=data[cs_off],
        checksum_after=repaired[cs_off],
        changed_cells=changed_cells,
        changed_bytes=changed_bytes,
        byte_identical_to_source=(changed_bytes == 0),
        applied_edits=tuple(applied),
    )


def _col_labels(spec: MapSpec) -> tuple[str, ...]:
    if spec.category == "rev_limit_pair":
        return ("resume", "cut")
    return tuple(str(i) for i in range(spec.cols))


def export_xdf(
    raw: bytes | bytearray | memoryview,
    *,
    title: str | None = None,
) -> str:
    """Export a clean-room TunerPro 1.60 XDF for a verified SC57 image."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaKeihinSc57Error(rep.blocked_reason or "cannot export XDF for unverified image")
    prof = rep.profile
    rev = prof.revision
    ax_map = prof.axis_by_name
    def_title = (
        title
        or f"{prof.model} — {prof.sw_id} / ECMID {prof.ecm_id} ({rev.code_rev})"
    )
    desc = f"{rev.mcu}; {rev.csum_loop_note} Offline only (hardware_tested=false)."
    lines = [
        "<!-- Clean-room GuzziOnBoard export; addresses verified against M32R machine code. -->",
        '<XDFFORMAT version="1.60">',
        "  <XDFHEADER>",
        "    <flags>0x1</flags>",
        "    <fileversion>1.0</fileversion>",
        f"    <deftitle>{_xml_escape(def_title)}</deftitle>",
        f"    <description>{_xml_escape(desc)}</description>",
        "    <author>GuzziOnBoard</author>",
        '    <baseoffset offset="0" subtract="0" />',
        (
            '    <DEFAULTS datasizeinbits="16" sigdigits="0" outputtype="1" '
            'signed="0" lsbfirst="0" float="0" />'
        ),
        (
            f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{FLASH_SIZE:X}" '
            'regionflags="0x0" name="Flash" desc="Renesas M32R 256 KiB flash" />'
        ),
        "  </XDFHEADER>",
    ]

    uid = 1
    for spec in rev.maps:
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
            for c_idx, lbl in enumerate(_col_labels(spec)):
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
        f"Honda Keihin SC57: {p['part_number']} ({p['sw_id']}, ECMID {p['ecm_id']}, "
        f"{p['code_rev']}) — {p['model']}",
        f"  MCU:      {p['mcu']}",
        f"  Region:   {p['region']} ({p['years']}) [{p['source_repo']}]",
        f"  SHA-256:  {v['sha256']} "
        f"({'matches stock pin' if p['matches_reference_sha256'] else 'differs from stock pin'})",
        f"  Checksum: {v['checksum_layout']} @{v['checksum_offset']} = {v['stored_checksum']} "
        f"(boot_sum={v['boot_sum']}/{v['expected_boot_sum']}, full_sum={v['full_sum']}, "
        f"indep_boot={v['independent_boot_sum']}, bypass_ok={v['bypass_ok']}, ok={v['ok']})",
        f"  Ign thr:  MS0={p['ign_bank_thresholds']} @{p['ign_bank_thresholds_offset']}, "
        f"MS1={p['ign_bank_thresholds_ms1']} @{p['ign_bank_thresholds_ms1_offset']}",
        f"  Map sets: {', '.join(p['map_sets'])} ({p['ms1_note']})",
        f"  Maps:     {len(report['maps'])} entries "
        "(offline only; flash_ready=False, hardware_tested=False)",
    ]
    if v["blocked_reason"]:
        lines.append(f"  Blocked:  {v['blocked_reason']}")
    for m in report["maps"]:
        shape = f"{m['rows']}x{m['cols']}"
        width = f"u{m['elem_bytes'] * 8}" + ("be" if m["elem_bytes"] == 2 else "  ")
        lines.append(
            f"    {m['z_offset']}  {shape:>5s}  {width}  "
            f"{m['name']:<28s}  {m['raw_range'][0]}..{m['raw_range'][1]} {m['z_unit']}"
        )
    return "\n".join(lines)
