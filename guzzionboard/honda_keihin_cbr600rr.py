"""Clean-room offline verifier, editor, and XDF exporter for Honda Keihin CBR600RR.

Covers 9 verified 256 KiB big-endian Renesas M32R stock calibrations across
five firmware layouts spanning PC37 (``38770-MEE-*``, 2003–2006) and PC40
(``38770-MFJ-*`` / ``38770-MJC-*`` / HRC ``38770-N1A-D11``, 2007–2017). No
firmware images are bundled; offline-only (``hardware_tested = False``;
``flash_ready = False``):

* ``mee_0304`` (2003–2004 PC37a, 2 IDs; 64 entries — ``MS0`` + ``MS1``):
  ``MEEA60C`` (``38770-MEE-612``, ``38770-MEE-622``). ``35x25`` tables; single
  TPS fuel bank; ``u16be`` injector staging clamped ``0..256`` (``@0x0EFA0``);
  2 ignition gear banks per cylinder (``G1–G2`` / ``G3–G6``, threshold ``3``
  ``@0x2CC26``/``0x392A2``); 4 per-cylinder 1D RPM fallbacks; direct
  ignition-cut hysteresis pair (``15900/16000`` RPM ``@0x225A2``/``0x23F7A``);
  and separate top-speed arm/cut slot-6/7 tables (``0x21F98`` / ``0x21F78``).
  Note: SW-ID sits at ``0x3FFC2`` (pre-SW ``0x3FFC0``), checksum byte is at
  ``0x3FFE0`` (``tail-end-32-ff``), and checksum-bypass bit 7 sits at
  **``0x21004``** (not ``0x3FF44``).
* ``mee_0506`` (2005–2006 PC37b, 1 ID; 68 entries — ``MS0`` + ``MS1``):
  ``MEEG10B`` (``38770-MEE-F02``). ``35x25`` tables; **two** switched TPS fuel
  banks per map set (``bank1`` when ``r12+0xC3C3 != 0``, ``bank0`` when ``0``;
  ``r12+0xC3C3`` tracks GPIO output ``0x800703`` bit 4 ``@0x1AD64``); ``u16be``
  injector staging clamped ``0..256`` (``@0x10BA4``); 2 ignition gear banks per
  cylinder (``G1–G3`` / ``G4–G6``, threshold ``4`` ``@0x375AE``/``0x3FD2A``);
  4 per-cylinder 1D RPM fallbacks; ``rev_limit_ign_offset`` (``500`` RPM);
  and direct top-speed slot-6/7 cuts (``0x240CA``). Shares a byte-identical
  16 KiB bootloader with 2004–2005 CBR1000RR SC57 (``mel_0405``, unified sum,
  stock ``[0, 0x4000)`` sum ``0xD4``, ``tail-end-4-ff`` ``@0x3FFFC``).
* ``mfj`` (2007–2012 PC40a, 3 IDs; 62 entries — ``MS0`` + ``MS1``):
  ``MFJA40A`` (``38770-MFJ-A02``, ``38770-MFJ-D04``, ``38770-MFJ-F03``).
  ``38x25`` tables; single TPS fuel bank; ``u8`` injector staging (``0..255``);
  3 ignition gear/TPS banks per cylinder (``G5–G6`` or ``TPS > 110`` /
  ``G3–G4`` / ``G1–G2``, thresholds ``(5, 3, 110)`` ``@0x36C51..0x36C53``);
  shared 1D RPM fallback; ``rev_limit_ign_offset`` (``500`` RPM); and
  independent ``[0, 0x4000)`` bootloader zero-sum (``@0x01198``) with
  ``10 x 0x6000`` app sum (``@0x011DC``), ``tail-end-8-aaaa`` ``@0x3FFF8``.
* ``mjc`` (2013–2017 PC40b, 2 IDs; 43 entries — ``MS0`` + ``MS1`` fuel/staging/
  main-rev + shared ``u16be`` ignition & guards/aux-rev/top-speed):
  ``MJCA101`` (``38770-MJC-A01``, ``38770-MJC-D01``). ``38x25`` tables; shared
  ``u16be`` ignition clamped ``0..1024`` (``@0x1213C``) at ``0x31D3E`` with
  thresholds ``(5, 3, 110)`` ``@0x38211..0x38213``; auxiliary/top-speed handler
  ``@0x25D54`` (``rev_limit_aux_cut`` ``@0x28806``, ``speed_limit_enable``
  ``@0x28814``, ``top_speed_rpm`` slot 6/7 ``@0x28822``/``0x28824``); reset
  word ``0xFF000048``; independent ``[0, 0x6000)`` bootloader zero-sum
  (``@0x011B8``) with ``4 x 0xE800`` app sum (``@0x011FC``), ``tail-end-8-ff``
  ``@0x3FFF8``, ``pre_sw = 0000`` ``@0x3FFDC``. The ``MS0/MS1`` GPIO check
  ``@0x07E4C`` (and ``@0x07F70``) writes ``0`` on **both** branches, so stock
  firmware never selects ``MS1`` (which carries an un-localized ``800..18000``
  RPM factory slot with ``16000/16032`` rev limit and ``2000`` ign offset,
  byte-identical across ``A01`` and ``D01``).

* ``n1a`` (PC40 HRC Racing FIM kit ECU, 1 ID; 37 entries — ``MS0`` + ``MS1``
  fuel/staging/main-rev + shared ``u16be`` ignition, fallback & 2 rev guards):
  ``MJCA304`` (``38770-N1A-D11``, ECMID ``0101420171``). Same ``38x25`` layout
  family, reset word ``0xFF000048``, ``[0, 0x6000)`` bootloader zero-sum
  (``@0x011B8``), ``4 x 0xE800`` app sum (``@0x011FC``), and ``tail-end-8-ff``
  ``@0x3FFF8`` as ``mjc``, with HRC calibration: omits ``ign_neutral`` (shifting
  ``MS1`` fuel delta to ``0x0BD58``), raises ``MS0`` rev limiter to
  ``15900/16000`` RPM (``+100`` RPM ign offset), shifts ignition thresholds to
  ``(4, 2, 255)`` ``@0x37AA5..0x37AA7`` (``G4–G6`` / ``G2–G3`` / ``G1``;
  ``u8 TPS > 255`` never triggers; clamped ``0..1024`` ``@0x12250``), keeps 2
  companion RPM guards (``15850`` ``@0x2AF44``/``0x2AF46``; ``0x2AF48 = 2`` is
  excluded), and omits the street top-speed limiter. Note: upstream
  ``ApexECUVault`` stores the file under ``CBR1000RR_FIREBLADE/``, and the
  ``MS0/MS1`` check ``@0x07E40..0x07F2C`` writes ``0`` on every path (so stock
  firmware stays on ``MS0``).

Single-byte checksum repair delegates to
:func:`guzzionboard.ecu_image_checksums.repair_honda_keihin` only after
confirming layout, bootloader byte sum, and bypass bit 7 == 0. Excludes the
bootloader, pointer tables, tail header/SW-ID/checksum, ``MIKRTH``/ECMID,
bypass flag (``0x21004`` or ``0x3FF44``), ignition bank-selector thresholds,
``mee_0304`` aux curves ``p12..p14``/``p29``, ``mee_0506`` unused ``0xFF``
pairs ``p28..p31`` and aux ``p16..p18``/``p37..p39``, ``mfj``/``mjc`` HESD
steering-damper maps ``p00..p02`` and ``mfj`` ``p32``, 16-bit fuel-cut skip
bitmasks (``0xBEBE``), and emissions/exhaust-valve/immobilizer (``0x3FF41``)
flags.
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
BYPASS_BIT_MASK = 0x80
SW_ID_OFF_LEGACY = 0x3FFC2
SW_ID_OFF_STD = 0x3FFDE
MIKRTH_MARKER = b"MIKRTH"
ECMID_SUFFIX = b"\x00      "

TAIL_SUFFIX_MEE_0304 = b"\xff" * 31
TAIL_SUFFIX_MEE_0506 = b"\xff" * 3
TAIL_SUFFIX_MFJ = bytes.fromhex("ffffffaaaaaaaa")
TAIL_SUFFIX_MJC = b"\xff" * 7

UPSTREAM_SOURCES = (
    "https://github.com/AlexKovalevich/HondaECU/tree/"
    "db0a6cb8e516aac2406a231380c93e258c722b7c (GPL-3.0; 4 bins: "
    "MFJ-A02/D04/F03, MJC-D01; none bundled)",
    "https://github.com/kaivyy/ApexECUVault/tree/"
    "9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b (MIT; all 9 bins: "
    "MEE-612/622/F02, MFJ-A02/D04/F03, MJC-A01/D01, N1A-D11; none bundled)",
)
UPSTREAM_SOURCE = (
    "HondaECU@db0a6cb8 (GPL-3.0, 4 PC40 bins) + ApexECUVault@9fb8f2f5 "
    "(MIT, 3 PC37 + 6 PC40/HRC bins; 4/4 overlap byte-identical); "
    "no binaries bundled; clean-room M32R disassembly"
)

COLS = 25
ROWS_PC37 = 35
ROWS_PC40 = 38
FUEL_STRIDE_PC37 = ROWS_PC37 * COLS * 2  # 0x6D6 (1750 B)
IGN8_STRIDE_PC37 = ROWS_PC37 * COLS      # 0x36B (875 B)
FUEL_STRIDE_PC40 = ROWS_PC40 * COLS * 2  # 0x76C (1900 B)
IGN8_STRIDE_PC40 = ROWS_PC40 * COLS      # 0x3B6 (950 B)
IGN16_STRIDE_PC40 = ROWS_PC40 * COLS * 2  # 0x76C (1900 B)

MEE0304_MS1_DELTA = 0x0C67C
MEE0506_MS1_DELTA = 0x0877C
MFJ_MS1_DELTA = 0x081AC
MJC_FUEL_MS1_DELTA = 0x0C4C4
N1A_FUEL_MS1_DELTA = 0x0BD58
MJC_STG_MS1_DELTA = 0x063C0

DISABLED_U16 = 0xFFFF

# Bounded edit limits (sized for 15,300-16,000 RPM CBR600RR stock redlines)
SCALE_PCT_MAX = 15.0
CELL_SMALL_ABS_MARGIN = 20
STAGING_U16_MAX_RAW = 256          # M32R clamp <= 0x0100 (@0x0EFA0 / @0x10BA4)
STAGING_U8_MAX_RAW = 0xFF          # u8 staging on MFJ / MJC
IGN8_MAX_RAW = 0xFF
IGN8_DELTA_MAX = 12
IGN16_MAX_RAW = 1024               # M32R clamp <= 0x0400 (@0x1213C on MJC)
IGN16_DELTA_MAX = 48

REV_MAIN_MIN_RPM = 6000
REV_MAIN_MAX_RPM = 17500
REV_MAIN_MS1_MAX_RPM = 18500       # MJC MS1 RPM axis runs to 18000 (stock 16000/16032)
REV_MAIN_MIN_HYST_RPM = 50
REV_MAIN_MS1_MIN_HYST_RPM = 16     # stock MJC MS1 is 16000/16032 (32 RPM)
REV_MAIN_DELTA_MAX_RPM = 1500
REV_MAIN_MS1_DELTA_MAX_RPM = 3000

REV_IGN_OFFSET_MIN_RPM = 100
REV_IGN_OFFSET_MAX_RPM = 4000
REV_IGN_OFFSET_DELTA_MAX_RPM = 1000
REV_IGN_OFFSET_MS1_DELTA_MAX_RPM = 2000

TOP_SPEED_RPM_MIN = 6000
TOP_SPEED_RPM_MAX = 19000          # MEE-612 MS0 stock slot 6/7 is 18000 RPM
TOP_SPEED_RPM_DELTA_MAX = 3000

SPEED_SCALE = 16.0
SPEED_LIMIT_MIN_RAW = 1600         # 100.0 km/h
SPEED_LIMIT_MAX_RAW = 6400         # 400.0 km/h
SPEED_LIMIT_DELTA_MAX_RAW = 2048   # 128.0 km/h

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


class HondaKeihinCbr600rrError(ValueError):
    """Raised when a CBR600RR image, edit request, or safety invariant fails."""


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
    reset_vec0: int
    boot_end: int
    independent_boot_sum: bool
    expected_boot_sum: int
    bypass_offset: int
    ptr_table_offset: int
    pre_sw_offset: int
    pre_sw_zero: bool
    sw_id_offset: int
    post_sw_pad_offset: int
    checksum_offset: int
    checksum_layout: str
    tail_suffix: bytes
    mikrth_offset: int
    ecm_id_offset: int
    ign_thresh_offset: int
    ign_thresh_ms1_offset: int | None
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
    chassis: str
    model: str
    years: str
    region: str
    source_repo: str
    revision: CodeRevision
    ign_thresh_expected: tuple[int, ...]
    ign_thresh_ms1_expected: tuple[int, ...] | None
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


def _build_mee0304_maps() -> tuple[MapSpec, ...]:
    maps: list[MapSpec] = []
    for ms_idx, ms in enumerate(("ms0", "ms1")):
        d = MEE0304_MS1_DELTA if ms_idx == 1 else 0
        sd = 0x19E0 if ms_idx == 1 else 0
        tag = f"PC37a {ms.upper()}"
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"fuel_map_cyl{cyl}_{ms}", "fuel_map",
                0x26EFC + (cyl - 1) * FUEL_STRIDE_PC37 + d, ROWS_PC37, COLS, 2,
                f"map_25_{ms}", f"rpm_35_{ms}", "raw_u16be",
                f"{tag} cylinder {cyl} MAP-indexed base fuel (RPM x u8 MAP).", ms,
            ))
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"fuel_tps_cyl{cyl}_{ms}", "fuel_tps",
                0x28A54 + (cyl - 1) * FUEL_STRIDE_PC37 + d, ROWS_PC37, COLS, 2,
                f"tps_25_{ms}", f"rpm_35_{ms}", "raw_u16be",
                f"{tag} cylinder {cyl} TPS-indexed base fuel (RPM x u16be TPS).", ms,
            ))
        maps.append(MapSpec(
            f"injector_balance_{ms}", "injector_balance",
            0x2A5AC + d, ROWS_PC37, COLS, 2,
            f"tps_25_{ms}", f"rpm_35_{ms}", "raw_u16be",
            f"{tag} secondary/primary injector staging ratio (RPM x u16be TPS; "
            "clamped 0..256 @0x0EFA0).", ms,
        ))
        bank_labels = (
            ("bank_hi", "high-gear bank (gear >= 3, G3-G6)"),
            ("bank_lo", "low-gear bank (gear < 3, G1-G2)"),
        )
        for cyl in range(1, 5):
            for b_idx, (b_name, b_desc) in enumerate(bank_labels):
                slot = (cyl - 1) * 2 + b_idx
                maps.append(MapSpec(
                    f"ign_cyl{cyl}_{b_name}_{ms}", "ign",
                    0x2ACD7 + slot * IGN8_STRIDE_PC37 + d, ROWS_PC37, COLS, 1,
                    f"tps_25_{ms}", f"rpm_35_{ms}", "raw_u8",
                    f"{tag} cylinder {cyl} ignition {b_desc} (RPM x u16be TPS).", ms,
                ))
        maps.append(MapSpec(
            f"ign_neutral_{ms}", "ign",
            0x2C82F + d, ROWS_PC37, COLS, 1,
            f"tps_25_{ms}", f"rpm_35_{ms}", "raw_u8",
            f"{tag} neutral-gear ignition advance (RPM x u16be TPS).", ms,
        ))
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"ign_fallback_cyl{cyl}_{ms}", "ign_fallback",
                0x2CB9A + (cyl - 1) * ROWS_PC37 + d, ROWS_PC37, 1, 1,
                None, f"rpm_35_{ms}", "raw_u8",
                f"{tag} cylinder {cyl} 1D RPM ignition fallback curve.", ms,
            ))
        maps.append(MapSpec(
            f"rev_limit_main_{ms}", "rev_limit_pair",
            0x21F68 + sd, 1, 2, 2, None, None, "rpm",
            f"{tag} main fuel-cut rev limiter pair (resume, cut) RPM (@0x0D968/@0x0D97C).", ms,
        ))
        maps.append(MapSpec(
            f"rev_limit_ign_cut_{ms}", "rev_limit_pair",
            0x225A2 if ms_idx == 0 else 0x23F7A, 1, 2, 2, None, None, "rpm",
            f"{tag} direct ignition-cut RPM hysteresis pair (resume, cut) "
            "(@0x10370/@0x10384 -> r12+0xC689; stock 15900/16000 RPM).", ms,
        ))
        for g_idx in range(1, 4):
            maps.append(MapSpec(
                f"rev_limit_guard{g_idx}_{ms}", "rev_limit_scalar",
                0x220DE + (g_idx - 1) * 2 + sd, 1, 1, 2, None, None, "rpm",
                f"{tag} companion fuel-path RPM ceiling guard #{g_idx} (stock 15600 RPM).", ms,
            ))
        maps.append(MapSpec(
            f"speed_limit_enable_{ms}", "speed_limit_scalar",
            0x21F6C + sd, 1, 1, 2, None, None, "raw_u16be (km/h * 16)",
            f"{tag} top-speed gate in 1/16 km/h (@0x0D9F4; stock 4400=275.0 km/h); "
            "0xFFFF disables slot-6 top-speed selection.", ms,
        ))
        maps.append(MapSpec(
            f"top_speed_rpm_arm_{ms}", "top_speed_rpm_scalar",
            0x21FA4 + sd, 1, 1, 2, None, None, "rpm",
            f"{tag} slot-6 top-speed RPM arm/resume threshold (@0x0DAD8; stock 14800 RPM); "
            "0xFFFF disables.", ms,
        ))
        maps.append(MapSpec(
            f"top_speed_rpm_arm_vss_fault_{ms}", "top_speed_rpm_scalar",
            0x21FA6 + sd, 1, 1, 2, None, None, "rpm",
            f"{tag} slot-7 (VSS-fault) top-speed RPM arm/resume threshold (@0x0DAD8; "
            "stock 14800 RPM); 0xFFFF disables.", ms,
        ))
        maps.append(MapSpec(
            f"top_speed_rpm_cut_{ms}", "top_speed_rpm_scalar",
            0x21F84 + sd, 1, 1, 2, None, None, "rpm",
            f"{tag} slot-6 top-speed RPM fuel cut (@0x0DB20; stock 18000 on MEE-612 MS0, "
            "15100 on MEE-612 MS1 and MEE-622); 0xFFFF disables.", ms,
        ))
        maps.append(MapSpec(
            f"top_speed_rpm_vss_fault_{ms}", "top_speed_rpm_scalar",
            0x21F86 + sd, 1, 1, 2, None, None, "rpm",
            f"{tag} slot-7 (VSS-fault) top-speed RPM fuel cut (@0x0DB20; stock 18000 on "
            "MEE-612 MS0, 15100 on MEE-612 MS1 and MEE-622); 0xFFFF disables.", ms,
        ))
    return tuple(maps)


def _build_mee0506_maps() -> tuple[MapSpec, ...]:
    maps: list[MapSpec] = []
    for ms_idx, ms in enumerate(("ms0", "ms1")):
        d = MEE0506_MS1_DELTA if ms_idx == 1 else 0
        sd = 0x1190 if ms_idx == 1 else 0
        tag = f"PC37b {ms.upper()}"
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"fuel_map_cyl{cyl}_{ms}", "fuel_map",
                0x2EF80 + (cyl - 1) * FUEL_STRIDE_PC37 + d, ROWS_PC37, COLS, 2,
                f"map_25_{ms}", f"rpm_35_{ms}", "raw_u16be",
                f"{tag} cylinder {cyl} MAP-indexed base fuel (RPM x u8 MAP).", ms,
            ))
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"fuel_tps_bank1_cyl{cyl}_{ms}", "fuel_tps",
                0x30AD8 + (cyl - 1) * FUEL_STRIDE_PC37 + d, ROWS_PC37, COLS, 2,
                f"tps_25_{ms}", f"rpm_35_{ms}", "raw_u16be",
                f"{tag} cylinder {cyl} TPS-indexed fuel bank 1 "
                "(active when r12+0xC3C3 != 0, linked with GPIO 0x800703 bit 4 @0x1AD64).", ms,
            ))
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"fuel_tps_bank0_cyl{cyl}_{ms}", "fuel_tps",
                0x32630 + (cyl - 1) * FUEL_STRIDE_PC37 + d, ROWS_PC37, COLS, 2,
                f"tps_25_{ms}", f"rpm_35_{ms}", "raw_u16be",
                f"{tag} cylinder {cyl} TPS-indexed fuel bank 0 "
                "(active when r12+0xC3C3 == 0).", ms,
            ))
        maps.append(MapSpec(
            f"injector_balance_{ms}", "injector_balance",
            0x34188 + d, ROWS_PC37, COLS, 2,
            f"tps_25_{ms}", f"rpm_35_{ms}", "raw_u16be",
            f"{tag} secondary/primary injector staging ratio (RPM x u16be TPS; "
            "clamped 0..256 @0x10BA4).", ms,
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
                    0x348B3 + slot * IGN8_STRIDE_PC37 + d, ROWS_PC37, COLS, 1,
                    f"tps_25_{ms}", f"rpm_35_{ms}", "raw_u8",
                    f"{tag} cylinder {cyl} ignition {b_desc} (RPM x u16be TPS).", ms,
                ))
        maps.append(MapSpec(
            f"ign_neutral_{ms}", "ign",
            0x3640B + d, ROWS_PC37, COLS, 1,
            f"tps_25_{ms}", f"rpm_35_{ms}", "raw_u8",
            f"{tag} neutral-gear ignition advance (RPM x u16be TPS).", ms,
        ))
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"ign_fallback_cyl{cyl}_{ms}", "ign_fallback",
                0x37522 + (cyl - 1) * ROWS_PC37 + d, ROWS_PC37, 1, 1,
                None, f"rpm_35_{ms}", "raw_u8",
                f"{tag} cylinder {cyl} 1D RPM ignition fallback curve.", ms,
            ))
        maps.append(MapSpec(
            f"rev_limit_main_{ms}", "rev_limit_pair",
            0x240BA + sd, 1, 2, 2, None, None, "rpm",
            f"{tag} main fuel-cut rev limiter pair (resume, cut) RPM (@0x0F5AC/@0x0F5C0); "
            "also base for ignition cut (@0x12F20).", ms,
        ))
        maps.append(MapSpec(
            f"rev_limit_ign_offset_{ms}", "rev_limit_offset",
            0x24866 + sd, 1, 1, 2, None, None, "rpm",
            f"{tag} RPM offset added to main rev limiter for ignition cut "
            "(stock 500 RPM, @0x12F28).", ms,
        ))
        for g_idx in range(1, 4):
            maps.append(MapSpec(
                f"rev_limit_guard{g_idx}_{ms}", "rev_limit_scalar",
                0x24202 + (g_idx - 1) * 2 + sd, 1, 1, 2, None, None, "rpm",
                f"{tag} companion fuel-path RPM ceiling guard #{g_idx} (stock 15300 RPM).", ms,
            ))
        maps.append(MapSpec(
            f"speed_limit_enable_{ms}", "speed_limit_scalar",
            0x240BE + sd, 1, 1, 2, None, None, "raw_u16be (km/h * 16)",
            f"{tag} top-speed gate in 1/16 km/h (@0x0F638; stock 4400=275.0 km/h); "
            "0xFFFF disables slot-6 top-speed selection.", ms,
        ))
        maps.append(MapSpec(
            f"top_speed_rpm_cut_{ms}", "top_speed_rpm_scalar",
            0x240D6 + sd, 1, 1, 2, None, None, "rpm",
            f"{tag} slot-6 top-speed RPM fuel cut (@0x0F71C; stock 15100 RPM); "
            "0xFFFF disables.", ms,
        ))
        maps.append(MapSpec(
            f"top_speed_rpm_vss_fault_{ms}", "top_speed_rpm_scalar",
            0x240D8 + sd, 1, 1, 2, None, None, "rpm",
            f"{tag} slot-7 (VSS-fault) top-speed RPM fuel cut (@0x0F71C; stock 15100 RPM); "
            "0xFFFF disables.", ms,
        ))
    return tuple(maps)


def _build_mfj_maps() -> tuple[MapSpec, ...]:
    maps: list[MapSpec] = []
    for ms_idx, ms in enumerate(("ms0", "ms1")):
        d = MFJ_MS1_DELTA if ms_idx == 1 else 0
        sd = 0x0EB0 if ms_idx == 1 else 0
        tag = f"PC40a {ms.upper()}"
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"fuel_map_cyl{cyl}_{ms}", "fuel_map",
                0x2FCBE + (cyl - 1) * FUEL_STRIDE_PC40 + d, ROWS_PC40, COLS, 2,
                f"map_25_{ms}", f"rpm_38_{ms}", "raw_u16be",
                f"{tag} cylinder {cyl} MAP-indexed base fuel (RPM x u8 MAP).", ms,
            ))
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"fuel_tps_cyl{cyl}_{ms}", "fuel_tps",
                0x31A6E + (cyl - 1) * FUEL_STRIDE_PC40 + d, ROWS_PC40, COLS, 2,
                f"tps_25_{ms}", f"rpm_38_{ms}", "raw_u16be",
                f"{tag} cylinder {cyl} TPS-indexed base fuel (RPM x u16be TPS).", ms,
            ))
        maps.append(MapSpec(
            f"injector_balance_{ms}", "injector_balance",
            0x33837 + d, ROWS_PC40, COLS, 1,
            f"tps_25_{ms}", f"rpm_38_{ms}", "raw_u8",
            f"{tag} secondary/primary injector staging ratio (RPM x u16be TPS, u8 0..255).", ms,
        ))
        bank_labels = (
            ("bank_hi", "high-gear/high-TPS bank (gear >= 5 or u8 TPS > 110, G5-G6)"),
            ("bank_mid", "mid-gear bank (3 <= gear < 5, G3-G4)"),
            ("bank_lo", "low-gear bank (gear < 3, G1-G2)"),
        )
        for cyl in range(1, 5):
            for b_idx, (b_name, b_desc) in enumerate(bank_labels):
                slot = (cyl - 1) * 3 + b_idx
                maps.append(MapSpec(
                    f"ign_cyl{cyl}_{b_name}_{ms}", "ign",
                    0x33BED + slot * IGN8_STRIDE_PC40 + d, ROWS_PC40, COLS, 1,
                    f"tps_25_{ms}", f"rpm_38_{ms}", "raw_u8",
                    f"{tag} cylinder {cyl} ignition {b_desc} (RPM x u16be TPS).", ms,
                ))
        maps.append(MapSpec(
            f"ign_neutral_{ms}", "ign",
            0x36875 + d, ROWS_PC40, COLS, 1,
            f"tps_25_{ms}", f"rpm_38_{ms}", "raw_u8",
            f"{tag} neutral-gear ignition advance (RPM x u16be TPS).", ms,
        ))
        maps.append(MapSpec(
            f"ign_fallback_{ms}", "ign_fallback",
            0x36C2B + d, ROWS_PC40, 1, 1,
            None, f"rpm_38_{ms}", "raw_u8",
            f"{tag} shared 1D RPM ignition fallback curve.", ms,
        ))
        maps.append(MapSpec(
            f"rev_limit_main_{ms}", "rev_limit_pair",
            0x28186 + sd, 1, 2, 2, None, None, "rpm",
            f"{tag} main fuel-cut rev limiter pair (resume, cut) RPM (@0x0F034/@0x0F048); "
            "also base for ignition cut (@0x12110).", ms,
        ))
        maps.append(MapSpec(
            f"rev_limit_ign_offset_{ms}", "rev_limit_offset",
            0x28950 + sd, 1, 1, 2, None, None, "rpm",
            f"{tag} RPM offset added to main rev limiter for ignition cut "
            "(stock 500 RPM, @0x12118).", ms,
        ))
        for g_idx in range(1, 4):
            maps.append(MapSpec(
                f"rev_limit_guard{g_idx}_{ms}", "rev_limit_scalar",
                0x281D6 + (g_idx - 1) * 2 + sd, 1, 1, 2, None, None, "rpm",
                f"{tag} companion fuel-path RPM ceiling guard #{g_idx} (stock 15300 RPM).", ms,
            ))
        maps.append(MapSpec(
            f"speed_limit_enable_{ms}", "speed_limit_scalar",
            0x2818A + sd, 1, 1, 2, None, None, "raw_u16be (km/h * 16)",
            f"{tag} top-speed gate in 1/16 km/h (@0x0F0C0; stock 4304=269.0 US or "
            "4400=275.0 km/h EU/FR); 0xFFFF disables slot-6 top-speed selection.", ms,
        ))
        maps.append(MapSpec(
            f"top_speed_rpm_cut_{ms}", "top_speed_rpm_scalar",
            0x281A2 + sd, 1, 1, 2, None, None, "rpm",
            f"{tag} slot-6 top-speed RPM fuel cut (@0x0F1A4; stock 15100 RPM); "
            "0xFFFF disables.", ms,
        ))
        maps.append(MapSpec(
            f"top_speed_rpm_vss_fault_{ms}", "top_speed_rpm_scalar",
            0x281A4 + sd, 1, 1, 2, None, None, "rpm",
            f"{tag} slot-7 (VSS-fault) top-speed RPM fuel cut (@0x0F1A4; stock 15100 RPM); "
            "0xFFFF disables.", ms,
        ))
    return tuple(maps)


def _build_mjc_maps() -> tuple[MapSpec, ...]:
    maps: list[MapSpec] = []
    for ms_idx, ms in enumerate(("ms0", "ms1")):
        fd = MJC_FUEL_MS1_DELTA if ms_idx == 1 else 0
        sd_stg = MJC_STG_MS1_DELTA if ms_idx == 1 else 0
        tag = f"PC40b {ms.upper()}"
        unreach = " (MS1 is unselected in stock firmware; @0x07E58 writes 0)" if ms_idx == 1 else ""
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"fuel_map_cyl{cyl}_{ms}", "fuel_map",
                0x2E1DE + (cyl - 1) * FUEL_STRIDE_PC40 + fd, ROWS_PC40, COLS, 2,
                f"map_25_{ms}", f"rpm_38_{ms}", "raw_u16be",
                f"{tag} cylinder {cyl} MAP-indexed base fuel (RPM x u8 MAP){unreach}.", ms,
            ))
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"fuel_tps_cyl{cyl}_{ms}", "fuel_tps",
                0x2FF8E + (cyl - 1) * FUEL_STRIDE_PC40 + fd, ROWS_PC40, COLS, 2,
                f"tps_25_{ms}", f"rpm_38_{ms}", "raw_u16be",
                f"{tag} cylinder {cyl} TPS-indexed base fuel (RPM x u16be TPS){unreach}.", ms,
            ))
        maps.append(MapSpec(
            f"injector_balance_{ms}", "injector_balance",
            0x37E5B + sd_stg, ROWS_PC40, COLS, 1,
            f"tps_25_{ms}", f"rpm_38_{ms}", "raw_u8",
            f"{tag} secondary/primary injector staging ratio (u8 0..255){unreach}.", ms,
        ))
        maps.append(MapSpec(
            f"rev_limit_main_{ms}", "rev_limit_pair",
            0x29180 if ms_idx == 0 else 0x29E84, 1, 2, 2, None, None, "rpm",
            f"{tag} main fuel-cut rev limiter pair (resume, cut) RPM (@0x0F59C/@0x0F5B0); "
            f"also base for ignition cut (@0x11D0C){unreach}.", ms,
        ))
        maps.append(MapSpec(
            f"rev_limit_ign_offset_{ms}", "rev_limit_offset",
            0x298C4 if ms_idx == 0 else 0x2A09A, 1, 1, 2, None, None, "rpm",
            f"{tag} RPM offset added to main rev limiter for ignition cut "
            f"(stock {'500' if ms_idx == 0 else '2000'} RPM, @0x11D14){unreach}.", ms,
        ))
    bank_labels = (
        ("bank_hi", "high-gear/high-TPS bank (gear >= 5 or u8 TPS > 110, G5-G6)"),
        ("bank_mid", "mid-gear bank (3 <= gear < 5, G3-G4)"),
        ("bank_lo", "low-gear bank (gear < 3, G1-G2)"),
    )
    for cyl in range(1, 5):
        for b_idx, (b_name, b_desc) in enumerate(bank_labels):
            slot = (cyl - 1) * 3 + b_idx
            maps.append(MapSpec(
                f"ign_cyl{cyl}_{b_name}", "ign",
                0x31D3E + slot * IGN16_STRIDE_PC40, ROWS_PC40, COLS, 2,
                "tps_25_ms0", "rpm_38_ms0", "raw_u16be",
                f"PC40b shared cylinder {cyl} ignition {b_desc} (RPM x u16be TPS; "
                "clamped 0..1024 @0x1213C).", "shared",
            ))
    maps.append(MapSpec(
        "ign_neutral", "ign",
        0x3764E, ROWS_PC40, COLS, 2,
        "tps_25_ms0", "rpm_38_ms0", "raw_u16be",
        "PC40b shared neutral-gear ignition advance (clamped 0..1024 @0x1213C).", "shared",
    ))
    maps.append(MapSpec(
        "ign_fallback", "ign_fallback",
        0x37DBA, ROWS_PC40, 1, 2,
        None, "rpm_38_ms0", "raw_u16be",
        "PC40b shared 1D RPM ignition fallback curve (clamped 0..1024 @0x1213C).", "shared",
    ))
    for g_idx in range(1, 4):
        maps.append(MapSpec(
            f"rev_limit_guard{g_idx}", "rev_limit_scalar",
            0x291A4 + (g_idx - 1) * 2, 1, 1, 2, None, None, "rpm",
            f"PC40b shared companion fuel-path RPM ceiling guard #{g_idx} (stock 15300 RPM).",
            "shared",
        ))
    maps.append(MapSpec(
        "rev_limit_aux_cut", "rev_limit_pair",
        0x28806, 1, 2, 2, None, None, "rpm",
        "PC40b shared auxiliary/top-speed rev hysteresis pair (resume, cut) RPM "
        "(@0x25D54/@0x25D64 -> r12+0xCB18; stock 15300/15500 RPM).", "shared",
    ))
    maps.append(MapSpec(
        "speed_limit_enable", "speed_limit_scalar",
        0x28814, 1, 1, 2, None, None, "raw_u16be (km/h * 16)",
        "PC40b shared top-speed gate in 1/16 km/h (@0x25E84; stock 4304=269.0 US or "
        "4400=275.0 km/h EU); 0xFFFF disables slot-6 top-speed selection.", "shared",
    ))
    maps.append(MapSpec(
        "top_speed_rpm_cut", "top_speed_rpm_scalar",
        0x28822, 1, 1, 2, None, None, "rpm",
        "PC40b shared slot-6 top-speed RPM fuel cut (@0x25F38 -> r12+0xC76B @0x0F5F8; "
        "stock 15100 RPM); 0xFFFF disables.", "shared",
    ))
    maps.append(MapSpec(
        "top_speed_rpm_vss_fault", "top_speed_rpm_scalar",
        0x28824, 1, 1, 2, None, None, "rpm",
        "PC40b shared slot-7 (VSS-fault) top-speed RPM fuel cut (@0x25F38; "
        "stock 15100 RPM); 0xFFFF disables.", "shared",
    ))
    return tuple(maps)


def _build_n1a_maps() -> tuple[MapSpec, ...]:
    maps: list[MapSpec] = []
    for ms_idx, ms in enumerate(("ms0", "ms1")):
        fd = N1A_FUEL_MS1_DELTA if ms_idx == 1 else 0
        sd_stg = MJC_STG_MS1_DELTA if ms_idx == 1 else 0
        tag = f"PC40 HRC {ms.upper()}"
        unreach = " (MS1 is unselected in stock firmware; @0x07E4C..0x07F14 writes 0)" if ms_idx == 1 else ""
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"fuel_map_cyl{cyl}_{ms}", "fuel_map",
                0x2E1DE + (cyl - 1) * FUEL_STRIDE_PC40 + fd, ROWS_PC40, COLS, 2,
                f"map_25_{ms}", f"rpm_38_{ms}", "raw_u16be",
                f"{tag} cylinder {cyl} MAP-indexed base fuel (RPM x u8 MAP){unreach}.", ms,
            ))
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"fuel_tps_cyl{cyl}_{ms}", "fuel_tps",
                0x2FF8E + (cyl - 1) * FUEL_STRIDE_PC40 + fd, ROWS_PC40, COLS, 2,
                f"tps_25_{ms}", f"rpm_38_{ms}", "raw_u16be",
                f"{tag} cylinder {cyl} TPS-indexed base fuel (RPM x u16be TPS){unreach}.", ms,
            ))
        maps.append(MapSpec(
            f"injector_balance_{ms}", "injector_balance",
            0x376EF + sd_stg, ROWS_PC40, COLS, 1,
            f"tps_25_{ms}", f"rpm_38_{ms}", "raw_u8",
            f"{tag} secondary/primary injector staging ratio (u8 0..255){unreach}.", ms,
        ))
        maps.append(MapSpec(
            f"rev_limit_main_{ms}", "rev_limit_pair",
            0x2AF20 if ms_idx == 0 else 0x2BC24, 1, 2, 2, None, None, "rpm",
            f"{tag} main fuel-cut rev limiter pair (resume, cut) RPM (@0x0F494/@0x0F4A8); "
            f"also base for ignition cut (@0x11E4C){unreach}.", ms,
        ))
        maps.append(MapSpec(
            f"rev_limit_ign_offset_{ms}", "rev_limit_offset",
            0x2B664 if ms_idx == 0 else 0x2BE3A, 1, 1, 2, None, None, "rpm",
            f"{tag} RPM offset added to main rev limiter for ignition cut "
            f"(stock {'100' if ms_idx == 0 else '2000'} RPM, @0x11E54){unreach}.", ms,
        ))
    bank_labels = (
        ("bank_hi", "high-gear bank (gear >= 4, G4-G6; u8 TPS > 255 never triggers)"),
        ("bank_mid", "mid-gear bank (2 <= gear < 4, G2-G3)"),
        ("bank_lo", "low-gear bank (gear < 2, G1)"),
    )
    for cyl in range(1, 5):
        for b_idx, (b_name, b_desc) in enumerate(bank_labels):
            slot = (cyl - 1) * 3 + b_idx
            maps.append(MapSpec(
                f"ign_cyl{cyl}_{b_name}", "ign",
                0x31D3E + slot * IGN16_STRIDE_PC40, ROWS_PC40, COLS, 2,
                "tps_25_ms0", "rpm_38_ms0", "raw_u16be",
                f"PC40 HRC shared cylinder {cyl} ignition {b_desc} (RPM x u16be TPS; "
                "clamped 0..1024 @0x12250).", "shared",
            ))
    maps.append(MapSpec(
        "ign_fallback", "ign_fallback",
        0x3764E, ROWS_PC40, 1, 2,
        None, "rpm_38_ms0", "raw_u16be",
        "PC40 HRC shared 1D RPM ignition fallback curve (clamped 0..1024 @0x12250; "
        "HRC omits ign_neutral).", "shared",
    ))
    for g_idx in range(1, 3):
        maps.append(MapSpec(
            f"rev_limit_guard{g_idx}", "rev_limit_scalar",
            0x2AF44 + (g_idx - 1) * 2, 1, 1, 2, None, None, "rpm",
            f"PC40 HRC shared companion fuel-path RPM ceiling guard #{g_idx} "
            "(stock 15850 RPM; 0x2AF48=2 is not a guard and is excluded).",
            "shared",
        ))
    return tuple(maps)


_REV_MEE_0304 = CodeRevision(
    code_rev="mee_0304",
    mcu="Renesas M32R 256 KiB big-endian",
    reset_vec0=0xFF000044,
    boot_end=0x4000,
    independent_boot_sum=False,
    expected_boot_sum=0x5E,
    bypass_offset=0x21004,
    ptr_table_offset=0x3F300,
    pre_sw_offset=0x3FFC0,
    pre_sw_zero=False,
    sw_id_offset=SW_ID_OFF_LEGACY,
    post_sw_pad_offset=0x3FFCA,
    checksum_offset=0x3FFE0,
    checksum_layout="tail-end-32-ff",
    tail_suffix=TAIL_SUFFIX_MEE_0304,
    mikrth_offset=0x21E01,
    ecm_id_offset=0x21E2D,
    ign_thresh_offset=0x2CC26,
    ign_thresh_ms1_offset=0x392A2,
    ign_thresh_len=1,
    map_sets=("ms0", "ms1"),
    map_switch_note=(
        "GPIO 0x800700 bit 4 (@0x05BA4, sll #27) selects MS1 when low, writing r12+0xC4DA "
        "(@0x05BC8/@0x05BD8)."
    ),
    csum_loop_note=(
        "Unified 8x0x8000 byte sum over [0, 0x40000) @0x01580 == 0 (halt 0xC300 -> 0x805ECE; "
        "bypass bit 7 @0x21004 == 0); runtime scrubber halt 0xC400; stock [0, 0x4000) sum 0x5E "
        "enforced read-only."
    ),
    xrefs=(
        (0x015C0, 0x021004),
        (0x05BA4, 0x800700),
        (0x0C418, 0x03F338),
        (0x0C4F4, 0x03F318),
        (0x0D968, 0x025698),
        (0x0D97C, 0x025690),
        (0x0D9F4, 0x0256A0),
        (0x0DAD8, 0x0256E0),
        (0x0DB20, 0x0256D0),
        (0x0EF80, 0x03F358),
        (0x10370, 0x025F90),
        (0x10384, 0x025F98),
        (0x10750, 0x03F3B8),
        (0x1078C, 0x03F3E0),
    ),
    code_words=(
        (0x01580, 0xE0000000),
        (0x01584, 0xE1008000),
        (0x01588, 0x62086300),
        (0x015C8, 0x82C20080),
        (0x015D0, 0xE200C300),
        (0x0EFA0, 0x80500101),
    ),
    ptr_tables=(
        PtrTableSpec("mee_0304_maps_ms0_ms1", 0x3F300, _pair_seq((
            0x26E84, 0x2AC9A, 0x26EB6, 0x26EFC, 0x275D2, 0x27CA8, 0x2837E, 0x28A54,
            0x2912A, 0x29800, 0x29ED6, 0x2A5AC, 0x2AC82, 0x2AC8E, 0x2ACB3, 0x2ACD7,
            0x2B042, 0x2B3AD, 0x2B718, 0x2BA83, 0x2BDEE, 0x2C159, 0x2C4C4, 0x2C82F,
            0x2CB9A, 0x2CBBD, 0x2CBE0, 0x2CC03, 0x2CC26, 0x2CC27,
        ), MEE0304_MS1_DELTA)),
        PtrTableSpec("mee_0304_rev_speed_ptrs", 0x25690, (
            0x21F68, 0x23948, 0x21F6A, 0x2394A, 0x21F6C, 0x2394C,
        )),
        PtrTableSpec("mee_0304_top_speed_cut_ptr", 0x256D0, (0x21F78, 0x23958)),
        PtrTableSpec("mee_0304_top_speed_arm_ptr", 0x256E0, (0x21F98, 0x23978)),
        PtrTableSpec("mee_0304_rev_guard_ptrs", 0x258D8, (
            0x220DE, 0x23ABE, 0x220E0, 0x23AC0, 0x220E2, 0x23AC2,
        )),
        PtrTableSpec("mee_0304_rev_ign_cut_ptrs", 0x25F90, (
            0x225A2, 0x23F7A, 0x225A4, 0x23F7C,
        )),
    ),
    axes=(
        AxisSpec("tps_25_ms0", 0x26E84, COLS, 2, "raw_u16be"),
        AxisSpec("map_25_ms0", 0x2AC9A, COLS, 1, "raw_u8"),
        AxisSpec("rpm_35_ms0", 0x26EB6, ROWS_PC37, 2, "rpm"),
        AxisSpec("tps_25_ms1", 0x33500, COLS, 2, "raw_u16be"),
        AxisSpec("map_25_ms1", 0x37316, COLS, 1, "raw_u8"),
        AxisSpec("rpm_35_ms1", 0x33532, ROWS_PC37, 2, "rpm"),
    ),
    maps=_build_mee0304_maps(),
)

_REV_MEE_0506 = CodeRevision(
    code_rev="mee_0506",
    mcu="Renesas M32R 256 KiB big-endian",
    reset_vec0=0xFF000044,
    boot_end=0x4000,
    independent_boot_sum=False,
    expected_boot_sum=0xD4,
    bypass_offset=0x3FF44,
    ptr_table_offset=0x3FE00,
    pre_sw_offset=0x3FFDC,
    pre_sw_zero=False,
    sw_id_offset=SW_ID_OFF_STD,
    post_sw_pad_offset=0x3FFE6,
    checksum_offset=0x3FFFC,
    checksum_layout="tail-end-4-ff",
    tail_suffix=TAIL_SUFFIX_MEE_0506,
    mikrth_offset=0x23D95,
    ecm_id_offset=0x23DC1,
    ign_thresh_offset=0x375AE,
    ign_thresh_ms1_offset=0x3FD2A,
    ign_thresh_len=1,
    map_sets=("ms0", "ms1"),
    map_switch_note=(
        "GPIO 0x800700 bit 4 (@0x05D2C, sll #27) selects MS1 when low, writing r12+0xC4DC "
        "(@0x05D50/@0x05D60)."
    ),
    csum_loop_note=(
        "Byte-identical 16 KiB bootloader to SC57 mel_0405 (SHA-256 76dd42ac...); unified "
        "8x0x8000 sum over [0, 0x40000) @0x01654 == 0 (halt 0xC300; bypass bit 7 @0x3FF44 == 0); "
        "stock [0, 0x4000) sum 0xD4 enforced read-only."
    ),
    xrefs=(
        (0x01694, 0x03FF44),
        (0x05D2C, 0x800700),
        (0x0DF74, 0x03FE38),
        (0x0E074, 0x03FE58),
        (0x0F5AC, 0x026850),
        (0x0F5C0, 0x026848),
        (0x0F638, 0x026858),
        (0x0F71C, 0x026888),
        (0x10B84, 0x03FE78),
        (0x12F20, 0x026850),
        (0x12F28, 0x027348),
        (0x132D0, 0x03FED8),
        (0x1330C, 0x03FF20),
    ),
    code_words=(
        (0x01654, 0xE0000000),
        (0x10BA4, 0x80500101),
    ),
    ptr_tables=(
        PtrTableSpec(
            "mee_0506_maps_ms0_ms1",
            0x3FE00,
            _pair_seq((
                0x2EF08, 0x34876, 0x2EF3A, 0x2EF80, 0x2F656, 0x2FD2C, 0x30402, 0x30AD8,
                0x311AE, 0x31884, 0x31F5A, 0x32630, 0x32D06, 0x333DC, 0x33AB2, 0x34188,
                0x3485E, 0x3486A, 0x3488F, 0x348B3, 0x34C1E, 0x34F89, 0x352F4, 0x3565F,
                0x359CA, 0x35D35, 0x360A0, 0x3640B, 0x36776, 0x36AE1, 0x36E4C, 0x371B7,
                0x37522, 0x37545, 0x37568, 0x3758B, 0x375AE, 0x375AF,
            ), MEE0506_MS1_DELTA) + (0x24CBC, 0x25E46, 0x375D3, 0x3FD4F),
        ),
        PtrTableSpec("mee_0506_rev_speed_ptrs", 0x26848, (
            0x240BA, 0x2524A, 0x240BC, 0x2524C, 0x240BE, 0x2524E,
        )),
        PtrTableSpec("mee_0506_top_speed_cut_ptr", 0x26888, (0x240CA, 0x2525A)),
        PtrTableSpec("mee_0506_rev_guard_ptrs", 0x26A80, (
            0x24202, 0x25392, 0x24204, 0x25394, 0x24206, 0x25396,
        )),
        PtrTableSpec("mee_0506_rev_ign_off_ptr", 0x27348, (0x24866, 0x259F6)),
    ),
    axes=(
        AxisSpec("tps_25_ms0", 0x2EF08, COLS, 2, "raw_u16be"),
        AxisSpec("map_25_ms0", 0x34876, COLS, 1, "raw_u8"),
        AxisSpec("rpm_35_ms0", 0x2EF3A, ROWS_PC37, 2, "rpm"),
        AxisSpec("tps_25_ms1", 0x37684, COLS, 2, "raw_u16be"),
        AxisSpec("map_25_ms1", 0x3CFF2, COLS, 1, "raw_u8"),
        AxisSpec("rpm_35_ms1", 0x376B6, ROWS_PC37, 2, "rpm"),
    ),
    maps=_build_mee0506_maps(),
)

_REV_MFJ = CodeRevision(
    code_rev="mfj",
    mcu="Renesas M32R 256 KiB big-endian",
    reset_vec0=0xFF000044,
    boot_end=0x4000,
    independent_boot_sum=True,
    expected_boot_sum=0x00,
    bypass_offset=0x3FF44,
    ptr_table_offset=0x3FE38,
    pre_sw_offset=0x3FFDC,
    pre_sw_zero=False,
    sw_id_offset=SW_ID_OFF_STD,
    post_sw_pad_offset=0x3FFE6,
    checksum_offset=0x3FFF8,
    checksum_layout="tail-end-8-aaaa",
    tail_suffix=TAIL_SUFFIX_MFJ,
    mikrth_offset=0x28089,
    ecm_id_offset=0x280B5,
    ign_thresh_offset=0x36C51,
    ign_thresh_ms1_offset=0x3EDFD,
    ign_thresh_len=3,
    map_sets=("ms0", "ms1"),
    map_switch_note=(
        "GPIO 0x800700 bit 4 (@0x05E54, sll #27) selects MS1 when low, writing r12+0xC3A2 "
        "(@0x05E78/@0x05E88)."
    ),
    csum_loop_note=(
        "Independent [0, 0x4000) bootloader sum @0x01198 == 0 (unconditional halt 0xC300 -> "
        "0x807F96, no bypass); application 10x0x6000 sum over [0x4000, 0x40000) @0x011DC == 0 "
        "(bypass bit 7 @0x3FF44 == 0)."
    ),
    xrefs=(
        (0x0121C, 0x03FF44),
        (0x05E54, 0x800700),
        (0x0DD24, 0x03FE88),
        (0x0DDDC, 0x03FE68),
        (0x0F034, 0x02A334),
        (0x0F048, 0x02A32C),
        (0x0F0C0, 0x02A33C),
        (0x0F1A4, 0x02A36C),
        (0x0F7C8, 0x03FEA8),
        (0x12110, 0x02A334),
        (0x12118, 0x02AA84),
        (0x1246C, 0x03FF18),
        (0x124B0, 0x03FF10),
        (0x124EC, 0x03FF28),
        (0x12508, 0x03FF20),
        (0x12524, 0x03FF30),
    ),
    code_words=(
        (0x01198, 0xE0000000),
        (0x0119C, 0xE1004000),
        (0x011DC, 0xE0004000),
        (0x011E0, 0xE1006000),
        (0x011E4, 0x620A6300),
        (0x01224, 0x82C20080),
    ),
    ptr_tables=(
        PtrTableSpec("mfj_maps_ms0_ms1", 0x3FE38, _pair_seq((
            0x2FAE0, 0x2FAFE, 0x2FB12, 0x2FC40, 0x3381E, 0x2FC72, 0x2FCBE, 0x3042A,
            0x30B96, 0x31302, 0x31A6E, 0x321DA, 0x32946, 0x330B2, 0x33837, 0x33BED,
            0x33FA3, 0x34359, 0x3470F, 0x34AC5, 0x34E7B, 0x35231, 0x355E7, 0x3599D,
            0x35D53, 0x36109, 0x364BF, 0x36875, 0x36C2B, 0x36C51, 0x36C53, 0x36C52,
            0x36C54,
        ), MFJ_MS1_DELTA)),
        PtrTableSpec("mfj_rev_speed_ptrs", 0x2A32C, (
            0x28186, 0x29036, 0x28188, 0x29038, 0x2818A, 0x2903A,
        )),
        PtrTableSpec("mfj_top_speed_cut_ptr", 0x2A36C, (0x28196, 0x29046)),
        PtrTableSpec("mfj_rev_guard_ptrs", 0x2A3DC, (
            0x281D6, 0x29086, 0x281D8, 0x29088, 0x281DA, 0x2908A,
        )),
        PtrTableSpec("mfj_rev_ign_off_ptr", 0x2AA84, (0x28950, 0x29800)),
    ),
    axes=(
        AxisSpec("tps_25_ms0", 0x2FC40, COLS, 2, "raw_u16be"),
        AxisSpec("map_25_ms0", 0x3381E, COLS, 1, "raw_u8"),
        AxisSpec("rpm_38_ms0", 0x2FC72, ROWS_PC40, 2, "rpm"),
        AxisSpec("tps_25_ms1", 0x37DEC, COLS, 2, "raw_u16be"),
        AxisSpec("map_25_ms1", 0x3B9CA, COLS, 1, "raw_u8"),
        AxisSpec("rpm_38_ms1", 0x37E1E, ROWS_PC40, 2, "rpm"),
    ),
    maps=_build_mfj_maps(),
)

_REV_MJC = CodeRevision(
    code_rev="mjc",
    mcu="Renesas M32R 256 KiB big-endian",
    reset_vec0=0xFF000048,
    boot_end=0x6000,
    independent_boot_sum=True,
    expected_boot_sum=0x00,
    bypass_offset=0x3FF44,
    ptr_table_offset=0x3EAD4,
    pre_sw_offset=0x3FFDC,
    pre_sw_zero=True,
    sw_id_offset=SW_ID_OFF_STD,
    post_sw_pad_offset=0x3FFE6,
    checksum_offset=0x3FFF8,
    checksum_layout="tail-end-8-ff",
    tail_suffix=TAIL_SUFFIX_MJC,
    mikrth_offset=0x290AA,
    ecm_id_offset=0x290D6,
    ign_thresh_offset=0x38211,
    ign_thresh_ms1_offset=None,
    ign_thresh_len=3,
    map_sets=("ms0", "ms1", "shared"),
    map_switch_note=(
        "GPIO 0x800700 bit 4 (@0x07E4C) is hard-coded to write 0 to r12+0xC33F on both branches "
        "(@0x07E58/@0x07E78: ldi r0, #0) and @0x07F64 also writes 0; stock firmware never "
        "selects MS1. Ignition, guards, aux rev cut, and top-speed entries are shared."
    ),
    csum_loop_note=(
        "Independent [0, 0x6000) bootloader sum @0x011B8 == 0 (unconditional halt 0xC300 -> "
        "0x807F96, no bypass); application 4x0xE800 sum over [0x6000, 0x40000) @0x011FC == 0 "
        "(bypass bit 7 @0x3FF44 == 0)."
    ),
    xrefs=(
        (0x0123C, 0x03FF44),
        (0x07E4C, 0x800700),
        (0x0EC18, 0x0291A4),
        (0x0EE68, 0x0291A6),
        (0x0F174, 0x0291A8),
        (0x0F59C, 0x02A8BC),
        (0x0F5B0, 0x02A8B4),
        (0x0FAB8, 0x03EB44),
        (0x11D0C, 0x02A8BC),
        (0x11D14, 0x02ABE4),
        (0x11F40, 0x031D3E),
        (0x11F44, 0x0324AA),
        (0x11F48, 0x032C16),
        (0x11FF0, 0x037DBA),
        (0x12028, 0x03764E),
        (0x12054, 0x038213),
        (0x12064, 0x038211),
        (0x12074, 0x038212),
        (0x25D58, 0x028808),
        (0x25D64, 0x028806),
        (0x25E84, 0x028814),
        (0x25F38, 0x028816),
    ),
    code_words=(
        (0x011B8, 0xE0000000),
        (0x011BC, 0xE1006000),
        (0x011FC, 0xE0006000),
        (0x01200, 0xE100E800),
        (0x01204, 0x62046300),
        (0x07E58, 0x6000F000),
        (0x1213C, 0x96F00400),
    ),
    ptr_tables=(
        PtrTableSpec(
            "mjc_maps_ms0_ms1",
            0x3EAD4,
            _pair_seq((0x2E000, 0x2E01E, 0x2E032, 0x2E160), MJC_FUEL_MS1_DELTA)
            + (0x37E42, 0x3E202)
            + _pair_seq((
                0x2E192, 0x2E1DE, 0x2E94A, 0x2F0B6, 0x2F822,
                0x2FF8E, 0x306FA, 0x30E66, 0x315D2,
            ), MJC_FUEL_MS1_DELTA)
            + (0x37E5B, 0x3E21B),
        ),
        PtrTableSpec("mjc_rev_main_ptrs", 0x2A8B4, (
            0x29180, 0x29E84, 0x29182, 0x29E86,
        )),
        PtrTableSpec("mjc_rev_ign_off_ptr", 0x2ABE4, (0x298C4, 0x2A09A)),
    ),
    axes=(
        AxisSpec("tps_25_ms0", 0x2E160, COLS, 2, "raw_u16be"),
        AxisSpec("map_25_ms0", 0x37E42, COLS, 1, "raw_u8"),
        AxisSpec("rpm_38_ms0", 0x2E192, ROWS_PC40, 2, "rpm"),
        AxisSpec("tps_25_ms1", 0x3A624, COLS, 2, "raw_u16be"),
        AxisSpec("map_25_ms1", 0x3E202, COLS, 1, "raw_u8"),
        AxisSpec("rpm_38_ms1", 0x3A656, ROWS_PC40, 2, "rpm"),
    ),
    maps=_build_mjc_maps(),
)

_REV_N1A = CodeRevision(
    code_rev="n1a",
    mcu="Renesas M32R 256 KiB big-endian",
    reset_vec0=0xFF000048,
    boot_end=0x6000,
    independent_boot_sum=True,
    expected_boot_sum=0x00,
    bypass_offset=0x3FF44,
    ptr_table_offset=0x3E368,
    pre_sw_offset=0x3FFDC,
    pre_sw_zero=True,
    sw_id_offset=SW_ID_OFF_STD,
    post_sw_pad_offset=0x3FFE6,
    checksum_offset=0x3FFF8,
    checksum_layout="tail-end-8-ff",
    tail_suffix=TAIL_SUFFIX_MJC,
    mikrth_offset=0x2AE4A,
    ecm_id_offset=0x2AE76,
    ign_thresh_offset=0x37AA5,
    ign_thresh_ms1_offset=None,
    ign_thresh_len=3,
    map_sets=("ms0", "ms1", "shared"),
    map_switch_note=(
        "GPIO 0x800700 bit 4 (@0x07E40) writes 0 to r12+0xC33F on all 3 direct stb sites "
        "(@0x07E64, @0x07E74, @0x07F14; debounce @0x07F24/@0x07F2C both jump to @0x07F08); "
        "stock HRC firmware stays on MS0. Ignition and 2 RPM guards are shared."
    ),
    csum_loop_note=(
        "Independent [0, 0x6000) bootloader sum @0x011B8 == 0 (unconditional halt 0xC300 -> "
        "0x009E0, pad @0x05FF8=0x1D, no bypass); application 4x0xE800 sum over "
        "[0x6000, 0x40000) @0x011FC == 0 (bypass bit 7 @0x3FF44 == 0, stock 0x21); periodic "
        "scrubber @0x01278 (0x200 B/tick, fault 0xC400)."
    ),
    xrefs=(
        (0x0123C, 0x03FF44),
        (0x07E40, 0x800700),
        (0x0C4F0, 0x03E368),
        (0x0DE04, 0x03E390),
        (0x0DE34, 0x03E380),
        (0x0DE68, 0x03E388),
        (0x0E4E0, 0x03E3B8),
        (0x0E5B0, 0x03E398),
        (0x0EB10, 0x02AF44),
        (0x0ED60, 0x02AF46),
        (0x0F494, 0x02C65C),
        (0x0F4A8, 0x02C654),
        (0x0F968, 0x03E3D8),
        (0x11E4C, 0x02C65C),
        (0x11E54, 0x02C984),
        (0x12080, 0x031D3E),
        (0x12084, 0x0324AA),
        (0x12088, 0x032C16),
        (0x120DC, 0x02E192),
        (0x120F8, 0x02E160),
        (0x1212C, 0x03764E),
        (0x12150, 0x037AA7),
        (0x12160, 0x037AA5),
        (0x12170, 0x037AA6),
    ),
    code_words=(
        (0x011B8, 0xE0000000),
        (0x011BC, 0xE1006000),
        (0x011FC, 0xE0006000),
        (0x01200, 0xE100E800),
        (0x01204, 0x62046300),
        (0x07E4C, 0x6000F000),
        (0x07E64, 0xA00CC33F),
        (0x07F14, 0xA00CC33F),
        (0x12250, 0x96F00400),
    ),
    ptr_tables=(
        PtrTableSpec(
            "n1a_maps_ms0_ms1",
            0x3E368,
            _pair_seq((0x2E000, 0x2E01E, 0x2E032, 0x2E160), N1A_FUEL_MS1_DELTA)
            + (0x376D6, 0x3DA96)
            + _pair_seq((
                0x2E192, 0x2E1DE, 0x2E94A, 0x2F0B6, 0x2F822,
                0x2FF8E, 0x306FA, 0x30E66, 0x315D2,
            ), N1A_FUEL_MS1_DELTA)
            + (0x376EF, 0x3DAAF),
        ),
        PtrTableSpec("n1a_rev_main_ptrs", 0x2C654, (
            0x2AF20, 0x2BC24, 0x2AF22, 0x2BC26,
        )),
        PtrTableSpec("n1a_rev_ign_off_ptr", 0x2C984, (0x2B664, 0x2BE3A)),
    ),
    axes=(
        AxisSpec("tps_25_ms0", 0x2E160, COLS, 2, "raw_u16be"),
        AxisSpec("map_25_ms0", 0x376D6, COLS, 1, "raw_u8"),
        AxisSpec("rpm_38_ms0", 0x2E192, ROWS_PC40, 2, "rpm"),
        AxisSpec("tps_25_ms1", 0x39EB8, COLS, 2, "raw_u16be"),
        AxisSpec("map_25_ms1", 0x3DA96, COLS, 1, "raw_u8"),
        AxisSpec("rpm_38_ms1", 0x39EEA, ROWS_PC40, 2, "rpm"),
    ),
    maps=_build_n1a_maps(),
)


def _assert_revision_disjoint(rev: CodeRevision) -> None:
    seen: set[int] = set()
    protected = (
        set(range(0, rev.boot_end))
        | set(range(rev.mikrth_offset, rev.mikrth_offset + 6))
        | set(range(rev.ecm_id_offset, rev.ecm_id_offset + 12))
        | set(range(rev.ign_thresh_offset, rev.ign_thresh_offset + rev.ign_thresh_len))
        | {rev.bypass_offset, rev.pre_sw_offset, rev.pre_sw_offset + 1}
        | set(range(rev.ptr_table_offset, FLASH_SIZE))
    )
    if rev.ign_thresh_ms1_offset is not None:
        protected |= set(
            range(rev.ign_thresh_ms1_offset, rev.ign_thresh_ms1_offset + rev.ign_thresh_len)
        )
    for pt in rev.ptr_tables:
        protected |= set(range(pt.address, pt.address + len(pt.expected) * 4))
    for spec in rev.maps:
        span = set(range(spec.z_address, spec.z_address + spec.byte_size))
        assert not (span & seen), f"{rev.code_rev}: overlapping map {spec.name}"
        assert not (span & protected), f"{rev.code_rev}: {spec.name} hits protected byte"
        seen |= span


for _rev in (_REV_MEE_0304, _REV_MEE_0506, _REV_MFJ, _REV_MJC, _REV_N1A):
    _assert_revision_disjoint(_rev)

assert len(_REV_MEE_0304.maps) == 64
assert len(_REV_MEE_0506.maps) == 68
assert len(_REV_MFJ.maps) == 62
assert len(_REV_MJC.maps) == 43
assert len(_REV_N1A.maps) == 37

_REV_BY_SW_STD: dict[bytes, CodeRevision] = {
    b"MEEG10B ": _REV_MEE_0506,
    b"MFJA40A ": _REV_MFJ,
    b"MJCA101 ": _REV_MJC,
    b"MJCA304 ": _REV_N1A,
}
_REV_BY_SW_LEGACY: dict[bytes, CodeRevision] = {
    b"MEEA60C ": _REV_MEE_0304,
}


def _mk(
    part: str,
    sw: str,
    ecm_hex: str,
    chassis: str,
    years: str,
    region: str,
    source_repo: str,
    rev: CodeRevision,
    ign_thr: tuple[int, ...],
    ign_thr_ms1: tuple[int, ...] | None,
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
        chassis=chassis,
        model=f"Honda CBR600RR {chassis} ({part})",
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
    # mee_0304 (2003-2004 PC37a, 2 IDs)
    _mk("38770-MEE-612", "MEEA60C ", "0100020202", "PC37", "2003-2004",
        "Market 02 (E/UK)", _A, _REV_MEE_0304, (3,), (3,),
        "Stock MS1 matches 38770-MEE-622 MS1 byte-for-byte (9,107 diffs vs MS0); "
        "MS0 sets slot-6/7 top-speed cut to 18,000 RPM while MS1 sets 15,100 RPM.",
        "eaec2bdfe59ac639851a6fe521d444a78ee7657670ec09c11f5ae2213603ab16",
        "aecce9ae133d3dfd3bda9205f09f05ea"),
    _mk("38770-MEE-622", "MEEA60C ", "0100020302", "PC37", "2003-2004",
        "Market 03 (FR)", _A, _REV_MEE_0304, (3,), (3,),
        "Stock MS1 matches 38770-MEE-612 MS1 byte-for-byte (6,255 diffs vs MS0); "
        "MS0/MS1 both set slot-6/7 top-speed cut to 15,100 RPM.",
        "bfa12157c7cc3e08591c3a834e3ce74625128c31eec8a400f3818ed91fad6a6e",
        "2742e3c741f55c578b81fea8c6fc6a6d"),
    # mee_0506 (2005-2006 PC37b, 1 ID)
    _mk("38770-MEE-F02", "MEEG10B ", "01001b0301", "PC37", "2005-2006",
        "Market 03 (FR)", _A, _REV_MEE_0506, (4,), (4,),
        "Stock MS1 differs from MS0 in 6,123 bytes (distinct secondary map set); "
        "both map sets carry dual switched TPS fuel banks and 15,100 RPM slot-6/7 cut.",
        "3f3fc3e936396b841a7caf160bb9f80d74938d54de53480980614e00c38d8488",
        "cc6fdd6e9d2035cfb7af143e3642814b"),
    # mfj (2007-2012 PC40a, 3 IDs)
    _mk("38770-MFJ-A02", "MFJA40A ", "0100330401", "PC40", "2007-2012",
        "Market 04 (US/A, 269.0 km/h gate)", _H, _REV_MFJ, (5, 3, 110), (5, 3, 110),
        "Stock MS1 is byte-identical to MS0.",
        "fed5b032b970be05556a94f3edea9ffd3679f47391830b98e23727c807c4b4ee",
        "b061d41db86aec0e346967361250b344"),
    _mk("38770-MFJ-D04", "MFJA40A ", "0100330103", "PC40", "2007-2012",
        "Market 01 (EU/ED, 275.0 km/h gate)", _H, _REV_MFJ, (5, 3, 110), (5, 3, 110),
        "Stock MS1 is byte-identical to MS0.",
        "a3e31da29608b87285297d6f10d2fb97db1bd635efb786a07b51badbd3a0e4ae",
        "9743fe4c0ffa263869cc6c405394ac0c"),
    _mk("38770-MFJ-F03", "MFJA40A ", "0100330302", "PC40", "2007-2012",
        "Market 03 (FR, 275.0 km/h gate)", _H, _REV_MFJ, (5, 3, 110), (5, 3, 110),
        "Stock MS1 is a byte-identical cross-copy of 38770-MFJ-D04 MS0 (3,099 diffs vs MS0).",
        "1754cb5f2663fa72ffd26c33caef95bb372b993abfd44fbe2b67d5d54dcca1b1",
        "5de5263aa9d7767f26945e9cf85c272c"),
    # mjc (2013-2017 PC40b, 2 IDs)
    _mk("38770-MJC-A01", "MJCA101 ", "0101420401", "PC40", "2013-2017",
        "Market 04 (US/A, 269.0 km/h gate)", _A, _REV_MJC, (5, 3, 110), None,
        "Un-localized factory MS1 fuel/staging/rev slot (800..18000 RPM, 16000/16032 rev, "
        "+2000 ign offset), byte-identical to MJC-D01 MS1 and unselected by stock firmware "
        "(@0x07E58 writes 0); ignition and limiters are shared.",
        "869042be4cf3cdb8dc674a163128515808b4a0fd807d7116e4160a94be9a93ee",
        "4a3c7f75593a162aaf1adce606590e63"),
    _mk("38770-MJC-D01", "MJCA101 ", "0101420101", "PC40", "2013-2017",
        "Market 01 (EU/ED, 275.0 km/h gate)", _H, _REV_MJC, (5, 3, 110), None,
        "Un-localized factory MS1 fuel/staging/rev slot (800..18000 RPM, 16000/16032 rev, "
        "+2000 ign offset), byte-identical to MJC-A01 MS1 and unselected by stock firmware "
        "(@0x07E58 writes 0); ignition and limiters are shared.",
        "614e8be9b6b88e4b93b57717429c4bad1f69b6c0e4012dbdb1408e15fe701ad6",
        "210ae00bd01f4dc1de3aa09264886d6e"),
    # n1a (PC40 HRC Racing FIM kit ECU, 1 ID)
    _mk("38770-N1A-D11", "MJCA304 ", "0101420171", "PC40 HRC", "2009-2017",
        "HRC Racing (FIM, no top-speed gate; blob f2a5543a)", _A, _REV_N1A, (4, 2, 255), None,
        "Distinct MS1 fuel/staging/rev slot (800..18000 RPM, 16000/16032 rev, +2000 ign "
        "offset), unselected by stock firmware (@0x07E4C..0x07F14 writes 0 on all paths); "
        "ignition and 2 rev guards (15850 RPM) are shared; ign_neutral omitted.",
        "9bd16b6ec215fabfcaf1c88f9f66db71f27f3f27eefe2f6c764e1662d9a4f76a",
        "68f033b3e7f5f5aa05fce050446d095e"),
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
    """Verify a 256 KiB Honda Keihin CBR600RR (``MEE``/``MFJ``/``MJC``) M32R image."""
    data = bytes(raw)
    size = len(data)
    sha256 = hashlib.sha256(data).hexdigest()

    if size != FLASH_SIZE:
        return _fail_early(
            size, sha256, f"expected {FLASH_SIZE} bytes (256 KiB), got {size}"
        )

    sw_std = data[SW_ID_OFF_STD : SW_ID_OFF_STD + 8]
    sw_leg = data[SW_ID_OFF_LEGACY : SW_ID_OFF_LEGACY + 8]
    rev = _REV_BY_SW_STD.get(sw_std)
    if rev is not None:
        sw_raw = sw_std
    else:
        rev = _REV_BY_SW_LEGACY.get(sw_leg)
        sw_raw = sw_leg if rev is not None else sw_std
    sw_text = sw_raw.rstrip(b" ").decode("ascii", errors="replace")
    if rev is None:
        return _fail_early(
            size, sha256,
            f"unsupported CBR600RR SW ID (0x3FFDE={sw_std!r}, 0x3FFC2={sw_leg!r})",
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

    pad_len = cs_off - rev.post_sw_pad_offset
    if data[rev.post_sw_pad_offset : cs_off] != b"\xff" * pad_len:
        return _fail_early(
            size, sha256,
            f"missing {pad_len}-byte 0xFF pad at 0x{rev.post_sw_pad_offset:05X}..0x{cs_off:05X}",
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

    prof = _BY_KEY.get((sw_raw, ecm_raw))
    if prof is None:
        return _fail_early(
            size, sha256,
            f"unsupported CBR600RR ECMID {ecm_hex} at 0x{rev.ecm_id_offset:05X} for SW {sw_text!r}",
            **early_kw,
        )

    errors: list[str] = []

    vec0 = struct.unpack_from(">I", data, 0)[0]
    if vec0 != rev.reset_vec0:
        errors.append(f"reset word 0x{vec0:08X} != 0x{rev.reset_vec0:08X}")

    if data[rev.mikrth_offset : rev.mikrth_offset + 6] != MIKRTH_MARKER:
        errors.append(f"missing MIKRTH marker at 0x{rev.mikrth_offset:05X}")
    if data[rev.ecm_id_offset + 5 : rev.ecm_id_offset + 12] != ECMID_SUFFIX:
        errors.append(f"unexpected ECMID suffix at 0x{rev.ecm_id_offset + 5:05X}")

    expected_pre_sw = b"\x00\x00" if rev.pre_sw_zero else prof.ecm_id_raw[3:5]
    got_pre_sw = data[rev.pre_sw_offset : rev.pre_sw_offset + 2]
    if got_pre_sw != expected_pre_sw:
        errors.append(
            f"pre-SW bytes {got_pre_sw.hex().upper()} at 0x{rev.pre_sw_offset:05X} "
            f"!= {expected_pre_sw.hex().upper()}"
        )

    for pc, target in rev.xrefs:
        if not _check_ld24(data, pc, target):
            errors.append(f"M32R ld24 xref mismatch at 0x{pc:05X} -> 0x{target:06X}")

    for off, expected_word in rev.code_words:
        got_word = struct.unpack_from(">I", data, off)[0]
        if got_word != expected_word:
            errors.append(
                f"code word 0x{got_word:08X} at 0x{off:05X} != 0x{expected_word:08X}"
            )

    for pt in rev.ptr_tables:
        got = struct.unpack_from(f">{len(pt.expected)}I", data, pt.address)
        if got != pt.expected:
            errors.append(f"pointer table {pt.label!r} mismatch at 0x{pt.address:05X}")

    got_thr = tuple(data[rev.ign_thresh_offset : rev.ign_thresh_offset + rev.ign_thresh_len])
    if got_thr != prof.ign_thresh_expected:
        errors.append(
            f"ign bank thresholds {list(got_thr)} at 0x{rev.ign_thresh_offset:05X} "
            f"!= {list(prof.ign_thresh_expected)}"
        )
    if rev.ign_thresh_ms1_offset is not None and prof.ign_thresh_ms1_expected is not None:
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

    bypass_val = data[rev.bypass_offset]
    bypass_ok = (bypass_val & BYPASS_BIT_MASK) == 0
    if not bypass_ok:
        errors.append(
            f"checksum bypass bit 7 is set at 0x{rev.bypass_offset:05X} (0x{bypass_val:02X}); "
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
        return STAGING_U8_MAX_RAW if spec.elem_bytes == 1 else STAGING_U16_MAX_RAW
    if spec.category in OFFSET_CATEGORIES:
        return IGN8_MAX_RAW if spec.elem_bytes == 1 else IGN16_MAX_RAW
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
    """Read-only inspection of a verified Honda Keihin CBR600RR 256 KiB image."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaKeihinCbr600rrError(
            rep.blocked_reason or "cannot inspect unverified CBR600RR image"
        )
    prof = rep.profile
    rev = prof.revision
    if map_name is not None and map_name not in prof.map_by_name:
        raise HondaKeihinCbr600rrError(f"unknown map {map_name!r} for {prof.ecu_id}")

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
        "sw_id_offset": f"0x{rev.sw_id_offset:05X}",
        "ecm_id": prof.ecm_id,
        "ecm_id_offset": f"0x{rev.ecm_id_offset:05X}",
        "code_rev": rev.code_rev,
        "chassis": prof.chassis,
        "model": prof.model,
        "years": prof.years,
        "mcu": rev.mcu,
        "region": prof.region,
        "source_repo": prof.source_repo,
        "boot_end": f"0x{rev.boot_end:05X}",
        "independent_boot_sum": rev.independent_boot_sum,
        "mikrth_offset": f"0x{rev.mikrth_offset:05X}",
        "bypass_offset": f"0x{rev.bypass_offset:05X}",
        "ign_bank_thresholds_offset": f"0x{rev.ign_thresh_offset:05X}",
        "ign_bank_thresholds": list(prof.ign_thresh_expected),
        "ign_bank_thresholds_ms1_offset": f"0x{rev.ign_thresh_ms1_offset:05X}"
        if rev.ign_thresh_ms1_offset is not None
        else None,
        "ign_bank_thresholds_ms1": list(prof.ign_thresh_ms1_expected)
        if prof.ign_thresh_ms1_expected is not None
        else None,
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
        raise HondaKeihinCbr600rrError(f"{label} must be an integer")
    return val


def _require_num(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise HondaKeihinCbr600rrError(f"{label} must be a finite number")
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
        raise HondaKeihinCbr600rrError("edits must be a JSON list")
    data = bytes(raw)
    src_sha = hashlib.sha256(data).hexdigest()
    if expected_source_sha256 is not None:
        if not isinstance(expected_source_sha256, str) or src_sha != expected_source_sha256.strip():
            raise HondaKeihinCbr600rrError(
                f"source SHA-256 mismatch: expected {expected_source_sha256!r}, got {src_sha}"
            )

    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok or not rep.repairable:
        raise HondaKeihinCbr600rrError(rep.blocked_reason or "image cannot be verified or edited")
    if not rep.checksum_ok and not allow_checksum_repair:
        raise HondaKeihinCbr600rrError(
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
        if off < rev.boot_end or off + length > rev.ptr_table_offset:
            raise HondaKeihinCbr600rrError(
                f"refusing to write outside editable app region at 0x{off:05X}"
            )
        span = set(range(off, off + length))
        if span & touched:
            raise HondaKeihinCbr600rrError(f"overlapping edit touching {label} at 0x{off:05X}")
        touched.update(span)

    for idx, ed in enumerate(edits):
        if not isinstance(ed, dict):
            raise HondaKeihinCbr600rrError(f"edit[{idx}] must be a JSON object")
        kind = ed.get("kind")
        mname = ed.get("map")
        if not isinstance(mname, str) or mname not in by_name:
            raise HondaKeihinCbr600rrError(f"edit[{idx}] unknown map {mname!r} for {prof.ecu_id}")
        spec = by_name[mname]

        if kind == "cell":
            extra = set(ed) - {"kind", "map", "row", "col", "raw"}
            if extra:
                raise HondaKeihinCbr600rrError(f"edit[{idx}] unknown cell fields: {sorted(extra)}")
            if spec.category not in MAP_CATEGORIES:
                raise HondaKeihinCbr600rrError(
                    f"edit[{idx}] use rev_limit/scalar kind for {spec.category!r}"
                )
            row = _require_int(ed.get("row"), f"edit[{idx}].row")
            col = _require_int(ed.get("col"), f"edit[{idx}].col")
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            if not (0 <= row < spec.rows and 0 <= col < spec.cols):
                raise HondaKeihinCbr600rrError(
                    f"edit[{idx}] ({row},{col}) outside {spec.rows}x{spec.cols}"
                )
            off = spec.z_address + (row * spec.cols + col) * spec.elem_bytes
            old_raw = _read_elem(out, off, spec.elem_bytes)
            hi = _max_raw_for(spec)
            if not (0 <= new_raw <= hi):
                raise HondaKeihinCbr600rrError(f"edit[{idx}].raw {new_raw} outside 0..{hi}")
            if spec.category in OFFSET_CATEGORIES:
                dmax = IGN8_DELTA_MAX if spec.elem_bytes == 1 else IGN16_DELTA_MAX
                if abs(new_raw - old_raw) > dmax:
                    raise HondaKeihinCbr600rrError(
                        f"edit[{idx}] ignition delta {new_raw - old_raw:+d} exceeds +-{dmax}"
                    )
            else:
                margin = max(
                    int(math.ceil(abs(old_raw) * SCALE_PCT_MAX / 100.0)),
                    CELL_SMALL_ABS_MARGIN,
                )
                if abs(new_raw - old_raw) > margin:
                    raise HondaKeihinCbr600rrError(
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
                raise HondaKeihinCbr600rrError(f"edit[{idx}] unknown scale fields: {sorted(extra)}")
            if spec.category not in SCALE_CATEGORIES:
                raise HondaKeihinCbr600rrError(
                    f"edit[{idx}] kind='scale' is not allowed on {spec.category!r} maps"
                )
            pct = _require_num(ed.get("pct"), f"edit[{idx}].pct")
            if not (-SCALE_PCT_MAX <= pct <= SCALE_PCT_MAX):
                raise HondaKeihinCbr600rrError(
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
            applied.append({
                "kind": "scale", "map": spec.name, "pct": pct, "changed_cells": delta_cnt,
            })

        elif kind == "offset":
            extra = set(ed) - {"kind", "map", "delta_raw"}
            if extra:
                raise HondaKeihinCbr600rrError(
                    f"edit[{idx}] unknown offset fields: {sorted(extra)}"
                )
            if spec.category not in OFFSET_CATEGORIES:
                raise HondaKeihinCbr600rrError(
                    f"edit[{idx}] kind='offset' is allowed on ignition maps only"
                )
            delta = _require_int(ed.get("delta_raw"), f"edit[{idx}].delta_raw")
            dmax = IGN8_DELTA_MAX if spec.elem_bytes == 1 else IGN16_DELTA_MAX
            hi = IGN8_MAX_RAW if spec.elem_bytes == 1 else IGN16_MAX_RAW
            if not (-dmax <= delta <= dmax):
                raise HondaKeihinCbr600rrError(
                    f"edit[{idx}].delta_raw {delta} exceeds +-{dmax}"
                )
            _claim(spec.z_address, spec.byte_size, spec.name)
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
                "kind": "offset", "map": spec.name, "delta_raw": delta,
                "changed_cells": delta_cnt,
            })

        elif kind == "rev_limit":
            extra = set(ed) - {"kind", "map", "resume_rpm", "cut_rpm"}
            if extra:
                raise HondaKeihinCbr600rrError(
                    f"edit[{idx}] unknown rev_limit fields: {sorted(extra)}"
                )
            if spec.category != "rev_limit_pair":
                raise HondaKeihinCbr600rrError(
                    f"edit[{idx}] kind='rev_limit' requires a rev-limit pair, got {spec.name!r}"
                )
            resume = _require_int(ed.get("resume_rpm"), f"edit[{idx}].resume_rpm")
            cut = _require_int(ed.get("cut_rpm"), f"edit[{idx}].cut_rpm")
            old_res, old_cut = struct.unpack_from(">HH", out, spec.z_address)
            if spec.map_set == "ms1":
                hi, hyst, step = (
                    REV_MAIN_MS1_MAX_RPM,
                    REV_MAIN_MS1_MIN_HYST_RPM,
                    REV_MAIN_MS1_DELTA_MAX_RPM,
                )
            else:
                hi, hyst, step = REV_MAIN_MAX_RPM, REV_MAIN_MIN_HYST_RPM, REV_MAIN_DELTA_MAX_RPM
            if not (REV_MAIN_MIN_RPM <= resume <= hi):
                raise HondaKeihinCbr600rrError(
                    f"edit[{idx}].resume_rpm {resume} outside {REV_MAIN_MIN_RPM}..{hi}"
                )
            if not (REV_MAIN_MIN_RPM <= cut <= hi):
                raise HondaKeihinCbr600rrError(
                    f"edit[{idx}].cut_rpm {cut} outside {REV_MAIN_MIN_RPM}..{hi}"
                )
            if cut - resume < hyst:
                raise HondaKeihinCbr600rrError(
                    f"edit[{idx}] cut_rpm - resume_rpm must be >= {hyst}"
                )
            if abs(resume - old_res) > step or abs(cut - old_cut) > step:
                raise HondaKeihinCbr600rrError(
                    f"edit[{idx}] rev-limit step exceeds +-{step} RPM "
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
                raise HondaKeihinCbr600rrError(
                    f"edit[{idx}] unknown scalar fields: {sorted(extra)}"
                )
            if spec.category not in SCALAR_CATEGORIES:
                raise HondaKeihinCbr600rrError(
                    f"edit[{idx}] kind='scalar' is only for scalar limiter entries"
                )
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            old_raw = struct.unpack_from(">H", out, spec.z_address)[0]
            disableable = spec.category in DISABLEABLE_SCALAR_CATEGORIES
            if disableable and new_raw == DISABLED_U16:
                pass
            else:
                if spec.category == "rev_limit_offset":
                    lo, hi = REV_IGN_OFFSET_MIN_RPM, REV_IGN_OFFSET_MAX_RPM
                    step = (
                        REV_IGN_OFFSET_MS1_DELTA_MAX_RPM
                        if spec.map_set == "ms1"
                        else REV_IGN_OFFSET_DELTA_MAX_RPM
                    )
                elif spec.category == "speed_limit_scalar":
                    lo, hi, step = (
                        SPEED_LIMIT_MIN_RAW,
                        SPEED_LIMIT_MAX_RAW,
                        SPEED_LIMIT_DELTA_MAX_RAW,
                    )
                elif spec.category == "top_speed_rpm_scalar":
                    lo, hi, step = TOP_SPEED_RPM_MIN, TOP_SPEED_RPM_MAX, TOP_SPEED_RPM_DELTA_MAX
                else:
                    lo, hi, step = REV_MAIN_MIN_RPM, REV_MAIN_MAX_RPM, REV_MAIN_DELTA_MAX_RPM
                if not (lo <= new_raw <= hi):
                    raise HondaKeihinCbr600rrError(f"edit[{idx}].raw {new_raw} outside {lo}..{hi}")
                if not (disableable and old_raw == DISABLED_U16) and abs(new_raw - old_raw) > step:
                    raise HondaKeihinCbr600rrError(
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
            raise HondaKeihinCbr600rrError(
                f"edit[{idx}] unsupported kind {kind!r}; expected "
                "'cell', 'scale', 'offset', 'rev_limit', or 'scalar'"
            )

    repaired = _cs.repair_honda_keihin(bytes(out))
    if repaired[: rev.boot_end] != data[: rev.boot_end]:
        raise HondaKeihinCbr600rrError("internal guard: bootloader region changed")
    if repaired[rev.bypass_offset] != data[rev.bypass_offset]:
        raise HondaKeihinCbr600rrError("internal guard: bypass flag byte changed")
    if (
        repaired[rev.ecm_id_offset : rev.ecm_id_offset + 5]
        != data[rev.ecm_id_offset : rev.ecm_id_offset + 5]
    ):
        raise HondaKeihinCbr600rrError("internal guard: ECMID bytes changed")
    allowed = touched | {cs_off}
    changed_bytes = 0
    for i in range(FLASH_SIZE):
        if repaired[i] != data[i]:
            if i not in allowed:
                raise HondaKeihinCbr600rrError(
                    f"internal guard: unexpected byte change at 0x{i:05X}"
                )
            changed_bytes += 1

    post = verify_image(repaired)
    if not post.ok:
        raise HondaKeihinCbr600rrError(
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
    """Export a clean-room TunerPro 1.60 XDF for a verified CBR600RR image."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaKeihinCbr600rrError(
            rep.blocked_reason or "cannot export XDF for unverified image"
        )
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
    thr_ms1 = (
        f", MS1={p['ign_bank_thresholds_ms1']} @{p['ign_bank_thresholds_ms1_offset']}"
        if p["ign_bank_thresholds_ms1"] is not None
        else " (shared)"
    )
    lines = [
        f"Honda Keihin CBR600RR: {p['part_number']} ({p['sw_id']} @{p['sw_id_offset']}, "
        f"ECMID {p['ecm_id']}, {p['code_rev']}) — {p['model']}",
        f"  MCU:      {p['mcu']}",
        f"  Region:   {p['region']} ({p['years']}) [{p['source_repo']}]",
        f"  SHA-256:  {v['sha256']} "
        f"({'matches stock pin' if p['matches_reference_sha256'] else 'differs from stock pin'})",
        f"  Checksum: {v['checksum_layout']} @{v['checksum_offset']} = {v['stored_checksum']} "
        f"(boot_sum={v['boot_sum']}/{v['expected_boot_sum']}, full_sum={v['full_sum']}, "
        f"indep_boot={v['independent_boot_sum']}, bypass@{p['bypass_offset']}="
        f"{'ok' if v['bypass_ok'] else 'SET'}, ok={v['ok']})",
        f"  Ign thr:  {p['ign_bank_thresholds']} @{p['ign_bank_thresholds_offset']}{thr_ms1}",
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
            f"{m['name']:<32s}  {m['raw_range'][0]}..{m['raw_range'][1]} {m['z_unit']}"
        )
    return "\n".join(lines)
