"""Clean-room offline verifier, editor, and XDF exporter for Honda Keihin CB1000R SC60.

Covers 2 verified 256 KiB big-endian Renesas M32R stock calibrations for the
CB1000R SC60 (``38770-MFN-D01`` and ``38770-MFN-F01``, ``MFNA108``, 2008–2016).
No firmware images are bundled; offline-only (``hardware_tested = False``;
``flash_ready = False``):

* ``38770-MFN-D01`` (ECMID ``01006A0101`` ``@0x21C92``, ``pre_sw = 0101``
  ``@0x3FFDC``, Market ``01`` EU/ED full power; stock checksum ``0x55``).
* ``38770-MFN-F01`` (ECMID ``01006A0301`` ``@0x21C92``, ``pre_sw = 0301``
  ``@0x3FFDC``, Market ``03`` FR 78 kW / 106 ch restricted; stock checksum
  ``0x85``). Differs from ``D01`` in 3,962 bytes across ``MS0`` calibration,
  ECMID, ``pre_sw``, and checksum byte; bootloader, code, pointer tables,
  axes, and the entire ``MS1`` block are byte-identical to ``D01``.

Like ``mjc`` (CBR600RR PC40b), the ``MFNA108`` firmware stores dual-map-set
``(MS0, MS1)`` pointer pairs (map delta ``+0x6484`` from ``0x2E2E0`` to
``0x34764``; scalar delta ``+0xBB4`` in ``0x22000..0x22B00``), but every write
to the map-set selector byte ``@(0xC2DA, r12)`` (``r12 = 0x808000``) stores
``0`` (``0x05958``, ``0x05968``, and ``0x05AAC``; even the debounce exit at
``0x05AB4..0x05ACC`` branches back to ``0x05AA0``). ``MS1`` holds a vestigial
unlocalized factory template (identical between ``D01`` and ``F01``, with
``16000/16032`` RPM main rev limit, ``3300/3500`` RPM neutral rev limit,
``2000`` RPM ign offset, and equal ``6313`` fuel peaks across all 4 cylinders)
and is **provably unreachable** in stock code. Only the **25 active ``MS0``**
entries are exposed; ``MS1`` is kept strictly read-only.

The 12 ``35x25 u8`` ignition maps are indexed via pointer pairs
``0x3AC40..0x3AC98`` in ``[cyl][bank]`` order with ``bank = (hi, mid, lo)``
(verified at ``0x0EC48..0x0EF64``; thresholds ``(5, 3)`` ``@0x346B3..0x346B4``:
``hi`` = gears 5–6, ``mid`` = gears 3–4, ``lo`` = gears 1–2; in stock,
``hi == mid`` per cylinder while ``lo`` differs). Ignition output is clamped
to ``0..255`` by ``@0x09958``.

Checksum verification uses an independent read-only 16 KiB bootloader zero-sum
``[0x00000, 0x04000)`` (``@0x01188``, no bypass, fault ``0xC300``), startup app
sum ``[0x04000, 0x40000)`` (``10 x 0x6000``, ``@0x011CC``, bypass bit 7
``@0x3FF44``, fault ``0xC300``), and periodic ``0x200``-byte/tick sweep
wrapping at ``0x40000`` (``@0x01248``, bypass bit 7 ``@0x3FF44``, fault
``0xC400``). Single-byte checksum repair at ``0x3FFF8`` (``tail-end-8-aaaa``)
delegates to :func:`guzzionboard.ecu_image_checksums.repair_honda_keihin` only
after confirming layout, boot sum == 0, and bypass bit 7 == 0.

Excludes the 16 KiB bootloader, code, pointer tables, axes, the unreachable
``MS1`` block, the tail header/SW-ID/checksum, ``MIKRTH``/ECMID, the config
flag bytes ``0x3FF40..0x3FF45`` (including immobilizer ``0x3FF41 = 0x2B`` and
checksum bypass ``0x3FF44 = 0x31``), ignition bank-selector thresholds
``0x346B3..0x346B4``, the 5-column auxiliary table ``0x346B5`` (pair
``0x3ACC8``), the gear/VSS speed-cut block ``0x20A14..0x20A48``
(``@0x0E4B8..0x0E5F0``), the auxiliary RPM window ``10500/10600``
(``@0x2232A``), and all emissions/exhaust-valve/immobilizer flags.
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
BOOT_END = 0x04000
BYPASS_OFFSET = 0x3FF44
BYPASS_BIT_MASK = 0x80
IMMO_OFFSET = 0x3FF41
TAIL_FLAGS_OFFSET = 0x3FF40
TAIL_FLAGS_LEN = 6
TAIL_FLAGS_EXPECTED = bytes.fromhex("db2b1f403162")
TAIL_MASK_HEADER_OFFSET = 0x3FFD0
TAIL_MASK_HEADER = bytes.fromhex("000400080010002001000200")
PRE_SW_OFFSET = 0x3FFDC
SW_ID_OFFSET = 0x3FFDE
SW_ID_RAW = b"MFNA108 "
POST_SW_PAD_LEN = 18  # 0x3FFE6 .. 0x3FFF8
CHECKSUM_OFFSET = 0x3FFF8
CHECKSUM_LAYOUT = "tail-end-8-aaaa"
TAIL_SUFFIX = bytes.fromhex("ffffffaaaaaaaa")

MIKRTH_OFFSET = 0x21C66
MIKRTH_MARKER = b"MIKRTH"
ECM_ID_OFFSET = 0x21C92
ECMID_SUFFIX = b"\x00      "
IGN_THRESH_OFFSET = 0x346B3
IGN_THRESH_EXPECTED = (5, 3)

MS1_MAP_DELTA = 0x6484
ROWS = 35
COLS = 25
FUEL_STRIDE = ROWS * COLS * 2  # 0x6D6 (1750 B)
IGN_STRIDE = ROWS * COLS       # 0x36B (875 B)

UPSTREAM_SOURCES = (
    "https://github.com/AlexKovalevich/HondaECU/tree/"
    "db0a6cb8e516aac2406a231380c93e258c722b7c (GPL-3.0; 2 bins: "
    "MFN-D01, MFN-F01; none bundled)",
    "https://github.com/kaivyy/ApexECUVault/tree/"
    "9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b (MIT; 2 bins: "
    "MFN-D01, MFN-F01; none bundled)",
)
UPSTREAM_SOURCE = (
    "HondaECU@db0a6cb8 (GPL-3.0, 2 bins) + ApexECUVault@9fb8f2f5 "
    "(MIT, 2 bins; 2/2 overlap byte-identical); no binaries bundled; "
    "clean-room Renesas M32R disassembly"
)

# Bounded edit limits (998 cc inline-four; stock redline 10700 RPM, rpm_35 to 10700)
SCALE_PCT_MAX = 15.0
CELL_SMALL_ABS_MARGIN = 20
FUEL_U16_MAX_RAW = 0xFFFF
IGN_U8_MAX_RAW = 255
IGN_DELTA_MAX = 16

REV_MAIN_MIN_RPM = 6000
REV_MAIN_MAX_RPM = 13000
REV_NEUTRAL_MIN_RPM = 4000
REV_NEUTRAL_MAX_RPM = 13000
REV_PAIR_MIN_HYST_RPM = 50
REV_PAIR_DELTA_MAX_RPM = 1500

REV_IGN_OFFSET_MIN_RPM = 100
REV_IGN_OFFSET_MAX_RPM = 2000
REV_IGN_OFFSET_DELTA_MAX_RPM = 1000

MAP_CATEGORIES = frozenset({"fuel_map", "fuel_tps", "ign", "ign_fallback"})
SCALE_CATEGORIES = frozenset({"fuel_map", "fuel_tps"})
OFFSET_CATEGORIES = frozenset({"ign", "ign_fallback"})
PAIR_CATEGORIES = frozenset({"rev_limit_main", "rev_limit_neutral"})
SCALAR_CATEGORIES = frozenset({"rev_limit_offset"})

MCU = "Renesas M32R/E (256 KiB flash, big-endian)"
CSUM_LOOP_NOTE = (
    "Independent read-only boot sum @0x01188 [0x00000,0x04000)==0 (no bypass, fault 0xC300, "
    "called @0x0015C); startup app sum @0x011CC [0x04000,0x40000)==0 (10x0x6000, bypass bit 7 "
    "@0x3FF44, fault 0xC300, called @0x0016C); periodic 0x200 B/tick sweep @0x01248 wrapping "
    "0x40000 (bypass bit 7 @0x3FF44, fault 0xC400); checksum byte @0x3FFF8 (tail-end-8-aaaa)."
)
IGN_BANK_NOTE = (
    "Thresholds (thr_hi=5, thr_lo=3) @0x346B3..0x346B4: gear >= 5 selects bank_hi, "
    "gear >= 3 selects bank_mid, gear < 3 selects bank_lo; indexed [cyl][hi,mid,lo] via "
    "0x3AC40..0x3AC98 (verified @0x0EC48..0x0EF64). In stock, bank_hi == bank_mid per cylinder "
    "while bank_lo differs."
)


class HondaKeihinMfnError(ValueError):
    """Raised when a CB1000R SC60 MFN image, edit request, or safety invariant fails."""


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

    @property
    def cells(self) -> int:
        return self.rows * self.cols

    @property
    def byte_size(self) -> int:
        return self.rows * self.cols * self.elem_bytes


@dataclass(frozen=True)
class PtrPairSpec:
    label: str
    address: int
    ms0: int
    ms1: int


@dataclass(frozen=True)
class CalibrationProfile:
    ecu_id: str
    part_number: str
    sw_id: str
    sw_id_raw: bytes
    ecm_id: str
    ecm_id_raw: bytes
    pre_sw_raw: bytes
    chassis: str
    model: str
    years: str
    region: str
    source_repo: str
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
    checksum_offset: int | None
    checksum_layout: str | None
    stored_checksum: int | None
    boot_end: int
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
            "checksum_offset": f"0x{self.checksum_offset:05X}"
            if self.checksum_offset is not None
            else None,
            "checksum_layout": self.checksum_layout,
            "stored_checksum": f"0x{self.stored_checksum:02X}"
            if self.stored_checksum is not None
            else None,
            "boot_end": f"0x{self.boot_end:05X}",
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
    part_number: str
    model: str
    flash_size: int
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
            "model": self.model,
            "flash_size": self.flash_size,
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
            "upstream_source": UPSTREAM_SOURCE,
        }


CODE_WORDS: tuple[tuple[int, int], ...] = (
    (0x00000, 0xFF000044),  # bra.l 0x00110
    (0x00120, 0xEC808000),  # ld24 r12, #0x808000
    (0x0015C, 0xFE00040B),  # bl.l 0x01188 (boot checksum)
    (0x0016C, 0xFE000418),  # bl.l 0x011cc (app startup checksum)
    (0x01188, 0xE0000000),  # ld24 r0, #0x000000
    (0x0118C, 0xE1004000),  # ld24 r1, #0x004000
    (0x011B8, 0xE200C300),  # ld24 r2, #0x00c300
    (0x011CC, 0xE0004000),  # ld24 r0, #0x004000
    (0x011D0, 0xE1006000),  # ld24 r1, #0x006000
    (0x011D4, 0x620A6300),  # ldi r2, #10 -> ldi r3, #0
    (0x0120C, 0xE403FF44),  # ld24 r4, #0x03ff44 (app bypass)
    (0x0121C, 0xE200C300),  # ld24 r2, #0x00c300
    (0x01270, 0xE1040000),  # ld24 r1, #0x040000 (periodic wrap)
    (0x01294, 0xE403FF44),  # ld24 r4, #0x03ff44 (periodic bypass)
    (0x012A4, 0xE200C400),  # ld24 r2, #0x00c400
    (0x05958, 0xA00CC2DA),  # stb r0 (0), @(0xc2da, r12) (MS0 hardcoded)
    (0x05968, 0xA00CC2DA),  # stb r0 (0), @(0xc2da, r12)
    (0x05AAC, 0xA00CC2DA),  # stb r0 (0), @(0xc2da, r12)
    (0x0AA84, 0xE103ABF8),  # ld24 r1, #0x03abf8 (rpm_35)
    (0x0AAB4, 0xE103ABE8),  # ld24 r1, #0x03abe8 (tps_25)
    (0x0AAE8, 0xE803ABF0),  # ld24 r8, #0x03abf0 (map_25)
    (0x0B2B4, 0xE103AC20),  # ld24 r1, #0x03ac20 (fuel_tps_cyl1)
    (0x0B378, 0xE103AC00),  # ld24 r1, #0x03ac00 (fuel_map_cyl1)
    (0x0C5EC, 0xE20236E0),  # ld24 r2, #0x0236e0 (rev_limit_main cut)
    (0x0C600, 0xE10236D8),  # ld24 r1, #0x0236d8 (rev_limit_main resume)
    (0x0E464, 0xE2020904),  # ld24 r2, #0x020904 (rev_limit_neutral resume)
    (0x0E488, 0xE202090C),  # ld24 r2, #0x02090c (rev_limit_neutral cut)
    (0x0EA28, 0xE40236E0),  # ld24 r4, #0x0236e0 (rev_limit_main cut -> ign cut)
    (0x0EA30, 0xE0023EE0),  # ld24 r0, #0x023ee0 (rev_limit_ign_offset)
    (0x0EA48, 0xE30236D8),  # ld24 r3, #0x0236d8 (rev_limit_main resume -> ign cut)
    (0x0EC74, 0xE103AC40),  # ld24 r1, #0x03ac40 (ign_cyl1_bank_hi)
    (0x0ECA0, 0xE103AC88),  # ld24 r1, #0x03ac88 (ign_cyl4_bank_hi)
    (0x0ECD4, 0xE103AC58),  # ld24 r1, #0x03ac58 (ign_cyl2_bank_hi)
    (0x0ED00, 0xE103AC70),  # ld24 r1, #0x03ac70 (ign_cyl3_bank_hi)
    (0x0ED90, 0xE103ACA8),  # ld24 r1, #0x03aca8 (ign_fallback)
    (0x0EDEC, 0xE003ACA0),  # ld24 r0, #0x03aca0 (ign_neutral)
    (0x0EE34, 0xE003ACB0),  # ld24 r0, #0x03acb0 (ign_thr_hi)
    (0x0EE98, 0xE103ACB8),  # ld24 r1, #0x03acb8 (ign_thr_lo)
)

AXES: tuple[AxisSpec, ...] = (
    AxisSpec("tps_25", 0x2E2E0, COLS, 2, "raw"),
    AxisSpec("map_25", 0x31A08, COLS, 1, "raw"),
    AxisSpec("rpm_35", 0x2E312, ROWS, 2, "RPM"),
)


def _pair(label: str, addr: int, ms0: int, ms1: int | None = None) -> PtrPairSpec:
    return PtrPairSpec(label, addr, ms0, ms0 + MS1_MAP_DELTA if ms1 is None else ms1)


PTR_PAIRS: tuple[PtrPairSpec, ...] = (
    _pair("rev_limit_neutral_resume", 0x20904, 0x20A1A, 0x20A24),
    _pair("rev_limit_neutral_cut", 0x2090C, 0x20A1C, 0x20A26),
    _pair("rev_limit_main_resume", 0x236D8, 0x21DA8, 0x2295C),
    _pair("rev_limit_main_cut", 0x236E0, 0x21DAA, 0x2295E),
    _pair("rev_limit_ign_offset", 0x23EE0, 0x2240C, 0x22FC0),
    _pair("tps_25", 0x3ABE8, 0x2E2E0),
    _pair("map_25", 0x3ABF0, 0x31A08),
    _pair("rpm_35", 0x3ABF8, 0x2E312),
    *(
        _pair(f"fuel_map_cyl{i + 1}", 0x3AC00 + i * 8, 0x2E358 + i * FUEL_STRIDE)
        for i in range(4)
    ),
    *(
        _pair(f"fuel_tps_cyl{i + 1}", 0x3AC20 + i * 8, 0x2FEB0 + i * FUEL_STRIDE)
        for i in range(4)
    ),
    *(
        _pair(f"ign_slot{i}", 0x3AC40 + i * 8, 0x31A21 + i * IGN_STRIDE)
        for i in range(12)
    ),
    _pair("ign_neutral", 0x3ACA0, 0x34325),
    _pair("ign_fallback", 0x3ACA8, 0x34690),
    _pair("ign_thr_hi", 0x3ACB0, 0x346B3),
    _pair("ign_thr_lo", 0x3ACB8, 0x346B4),
)


def _build_maps() -> tuple[MapSpec, ...]:
    maps: list[MapSpec] = []
    for cyl in range(1, 5):
        maps.append(
            MapSpec(
                name=f"fuel_map_cyl{cyl}",
                category="fuel_map",
                z_address=0x2E358 + (cyl - 1) * FUEL_STRIDE,
                rows=ROWS,
                cols=COLS,
                elem_bytes=2,
                x_axis="map_25",
                y_axis="rpm_35",
                z_unit="raw",
                note=(
                    f"MS0 cylinder {cyl} speed-density (MAP x RPM) fuel table "
                    "(u16be; pair 0x3AC00..0x3AC18; MS1 unreachable and read-only)."
                ),
            )
        )
    for cyl in range(1, 5):
        maps.append(
            MapSpec(
                name=f"fuel_tps_cyl{cyl}",
                category="fuel_tps",
                z_address=0x2FEB0 + (cyl - 1) * FUEL_STRIDE,
                rows=ROWS,
                cols=COLS,
                elem_bytes=2,
                x_axis="tps_25",
                y_axis="rpm_35",
                z_unit="raw",
                note=(
                    f"MS0 cylinder {cyl} alpha-N (TPS x RPM) fuel table "
                    "(u16be; pair 0x3AC20..0x3AC38; MS1 unreachable and read-only)."
                ),
            )
        )
    bank_desc = (
        ("hi", "high gear bank (gear >= 5, gears 5-6)"),
        ("mid", "mid gear bank (3 <= gear < 5, gears 3-4)"),
        ("lo", "low gear bank (gear < 3, gears 1-2)"),
    )
    for cyl in range(1, 5):
        for b_idx, (bname, btext) in enumerate(bank_desc):
            slot = (cyl - 1) * 3 + b_idx
            maps.append(
                MapSpec(
                    name=f"ign_cyl{cyl}_bank_{bname}",
                    category="ign",
                    z_address=0x31A21 + slot * IGN_STRIDE,
                    rows=ROWS,
                    cols=COLS,
                    elem_bytes=1,
                    x_axis="tps_25",
                    y_axis="rpm_35",
                    z_unit="raw",
                    note=(
                        f"MS0 cylinder {cyl} 2D ignition map, {btext} "
                        f"(u8, pair 0x{0x3AC40 + slot * 8:05X}; clamped 0..255 @0x09958)."
                    ),
                )
            )
    maps.append(
        MapSpec(
            name="ign_neutral",
            category="ign",
            z_address=0x34325,
            rows=ROWS,
            cols=COLS,
            elem_bytes=1,
            x_axis="tps_25",
            y_axis="rpm_35",
            z_unit="raw",
            note=(
                "MS0 2D alternate/neutral ignition map selected when helper 0x05AF8 returns "
                "non-zero (@0x0EDD4, u8, pair 0x3ACA0; clamped 0..255 @0x09958)."
            ),
        )
    )
    maps.append(
        MapSpec(
            name="ign_fallback",
            category="ign_fallback",
            z_address=0x34690,
            rows=ROWS,
            cols=1,
            elem_bytes=1,
            x_axis=None,
            y_axis="rpm_35",
            z_unit="raw",
            note=(
                "MS0 1D RPM fallback ignition curve used when gear == 0 or TPS fault flag "
                "@(0xC278, r12) != 0 (@0x0ED80, u8, pair 0x3ACA8)."
            ),
        )
    )
    maps.append(
        MapSpec(
            name="rev_limit_neutral",
            category="rev_limit_neutral",
            z_address=0x20A1A,
            rows=1,
            cols=2,
            elem_bytes=2,
            x_axis=None,
            y_axis=None,
            z_unit="RPM",
            note=(
                "MS0 neutral/stationary fuel-cut hysteresis pair [resume, cut] in RPM "
                "(stock 9400/9700 RPM; pairs 0x20904/0x2090C; gated on gear == 0 @0x0E32C, "
                "OR'd into master fuel cut @(0xC613, r12))."
            ),
        )
    )
    maps.append(
        MapSpec(
            name="rev_limit_main",
            category="rev_limit_main",
            z_address=0x21DA8,
            rows=1,
            cols=2,
            elem_bytes=2,
            x_axis=None,
            y_axis=None,
            z_unit="RPM",
            note=(
                "MS0 main in-gear fuel-cut hysteresis pair [resume, cut] in RPM "
                "(stock 10600/10700 RPM; pairs 0x236D8/0x236E0; drives @(0xC55A, r12) -> "
                "master fuel cut @(0xC613, r12), and is base for rev_limit_ign_offset)."
            ),
        )
    )
    maps.append(
        MapSpec(
            name="rev_limit_ign_offset",
            category="rev_limit_offset",
            z_address=0x2240C,
            rows=1,
            cols=1,
            elem_bytes=2,
            x_axis=None,
            y_axis=None,
            z_unit="RPM",
            note=(
                "MS0 ignition-cut offset added to both rev_limit_main[resume, cut] "
                "(stock +1000 RPM -> 11600/11700 RPM hard spark cut; pair 0x23EE0 @0x0EA30)."
            ),
        )
    )
    return tuple(maps)


MAPS: tuple[MapSpec, ...] = _build_maps()
_AXIS_BY_NAME: dict[str, AxisSpec] = {ax.name: ax for ax in AXES}
_MAP_BY_NAME: dict[str, MapSpec] = {m.name: m for m in MAPS}


def _prof(
    *,
    part_number: str,
    ecm_id: str,
    region: str,
    reference_sha256: str,
    reference_md5: str,
) -> CalibrationProfile:
    ecm_raw = bytes.fromhex(ecm_id)
    return CalibrationProfile(
        ecu_id=part_number,
        part_number=part_number,
        sw_id="MFNA108",
        sw_id_raw=SW_ID_RAW,
        ecm_id=ecm_id,
        ecm_id_raw=ecm_raw,
        pre_sw_raw=ecm_raw[3:5],
        chassis="SC60",
        model="CB1000R",
        years="2008-2016",
        region=region,
        source_repo="HondaECU@db0a6cb8 (GPL-3.0) + ApexECUVault@9fb8f2f5 (MIT)",
        reference_sha256=reference_sha256,
        reference_md5=reference_md5,
        axis_by_name=_AXIS_BY_NAME,
        map_by_name=_MAP_BY_NAME,
    )


PROFILES: tuple[CalibrationProfile, ...] = (
    _prof(
        part_number="38770-MFN-D01",
        ecm_id="01006A0101",
        region="Market 01 (EU/ED, full power; fuel_map max 7879)",
        reference_sha256="0b9e643529f05cfb1e9b4eca62f0d663696e05fa6ca064d669e0487d6fc8a2ee",
        reference_md5="2901004ac436edfa688d8d9390004281",
    ),
    _prof(
        part_number="38770-MFN-F01",
        ecm_id="01006A0301",
        region="Market 03 (FR 78 kW / 106 ch restricted; fuel_map max 6865)",
        reference_sha256="2b083f55551aca668e55564af6ff2b40094fbcbd67eebefb106a8d0be36b1a6a",
        reference_md5="79c1fc40d1541cf9bdcd6c3911907655",
    ),
)

_BY_KEY: dict[tuple[bytes, bytes], CalibrationProfile] = {
    (p.sw_id_raw, p.ecm_id_raw): p for p in PROFILES
}


def _fail_early(
    size: int,
    sha256: str,
    msg: str,
    *,
    sw_id: str | None = None,
    ecm_id: str | None = None,
    checksum_offset: int | None = None,
    stored: int | None = None,
    boot_sum: int | None = None,
    app_sum: int | None = None,
    full_sum: int | None = None,
) -> VerificationReport:
    return VerificationReport(
        ok=False,
        layout_ok=False,
        checksum_ok=False,
        boot_ok=False,
        app_ok=False,
        bypass_ok=False,
        repairable=False,
        editable=False,
        size=size,
        sha256=sha256,
        ecu_id=None,
        sw_id=sw_id,
        ecm_id=ecm_id,
        checksum_offset=checksum_offset,
        checksum_layout=None,
        stored_checksum=stored,
        boot_end=BOOT_END,
        boot_sum=boot_sum,
        app_sum=app_sum,
        full_sum=full_sum,
        profile=None,
        errors=(msg,),
        blocked_reason=msg,
    )


def _read_axis(data: bytes, ax: AxisSpec) -> list[int]:
    fmt = f">{ax.count}{'B' if ax.elem_bytes == 1 else 'H'}"
    return list(struct.unpack_from(fmt, data, ax.address))


def verify_image(raw: bytes | bytearray | memoryview) -> VerificationReport:
    """Verify a 256 KiB Honda Keihin CB1000R SC60 M32R image."""
    data = bytes(raw)
    size = len(data)
    sha256 = hashlib.sha256(data).hexdigest()

    if size != FLASH_SIZE:
        return _fail_early(size, sha256, f"expected {FLASH_SIZE} (256 KiB) bytes, got {size}")

    boot_sum = sum(data[:BOOT_END]) & 0xFF
    app_sum = sum(data[BOOT_END:]) & 0xFF
    full_sum = (boot_sum + app_sum) & 0xFF
    stored = data[CHECKSUM_OFFSET]

    sw_raw = data[SW_ID_OFFSET : SW_ID_OFFSET + 8]
    sw_text = sw_raw.rstrip(b"\x00 ").decode("ascii", errors="replace")
    early_kw: dict[str, Any] = {
        "sw_id": sw_text,
        "checksum_offset": CHECKSUM_OFFSET,
        "stored": stored,
        "boot_sum": boot_sum,
        "app_sum": app_sum,
        "full_sum": full_sum,
    }
    if sw_raw != SW_ID_RAW:
        return _fail_early(size, sha256, f"unsupported MFN SW ID ({sw_raw!r})", **early_kw)
    if data[CHECKSUM_OFFSET + 1 : size] != TAIL_SUFFIX:
        return _fail_early(
            size,
            sha256,
            f"tail suffix at 0x{CHECKSUM_OFFSET + 1:05X} does not match {CHECKSUM_LAYOUT}",
            **early_kw,
        )

    ecm_raw = data[ECM_ID_OFFSET : ECM_ID_OFFSET + 5]
    ecm_hex = ecm_raw.hex().upper()
    early_kw["ecm_id"] = ecm_hex
    prof = _BY_KEY.get((sw_raw, ecm_raw))
    if prof is None:
        return _fail_early(
            size,
            sha256,
            f"unsupported CB1000R MFN ECMID {ecm_hex} at 0x{ECM_ID_OFFSET:05X}",
            **early_kw,
        )

    errors: list[str] = []

    if data[TAIL_MASK_HEADER_OFFSET : TAIL_MASK_HEADER_OFFSET + 12] != TAIL_MASK_HEADER:
        errors.append(f"unexpected tail bitmask header at 0x{TAIL_MASK_HEADER_OFFSET:05X}")
    if data[PRE_SW_OFFSET : PRE_SW_OFFSET + 2] != prof.pre_sw_raw:
        errors.append(
            f"pre-SW market bytes at 0x{PRE_SW_OFFSET:05X} "
            f"!= {prof.pre_sw_raw.hex().upper()}"
        )
    if data[SW_ID_OFFSET + 8 : CHECKSUM_OFFSET] != b"\xff" * POST_SW_PAD_LEN:
        errors.append(
            f"missing {POST_SW_PAD_LEN}-byte 0xFF pad at 0x{SW_ID_OFFSET + 8:05X}..0x3FFF8"
        )
    if data[TAIL_FLAGS_OFFSET : TAIL_FLAGS_OFFSET + TAIL_FLAGS_LEN] != TAIL_FLAGS_EXPECTED:
        errors.append(
            f"unexpected read-only config/flag bytes at 0x{TAIL_FLAGS_OFFSET:05X} "
            f"({data[TAIL_FLAGS_OFFSET : TAIL_FLAGS_OFFSET + TAIL_FLAGS_LEN].hex().upper()})"
        )
    if data[MIKRTH_OFFSET : MIKRTH_OFFSET + 6] != MIKRTH_MARKER:
        errors.append(f"missing MIKRTH marker at 0x{MIKRTH_OFFSET:05X}")
    if data[ECM_ID_OFFSET + 5 : ECM_ID_OFFSET + 12] != ECMID_SUFFIX:
        errors.append(f"unexpected ECMID suffix at 0x{ECM_ID_OFFSET + 5:05X}")

    for off, expected_word in CODE_WORDS:
        got_word = struct.unpack_from(">I", data, off)[0]
        if got_word != expected_word:
            errors.append(
                f"code word 0x{got_word:08X} at 0x{off:05X} != 0x{expected_word:08X}"
            )

    for pp in PTR_PAIRS:
        g0, g1 = struct.unpack_from(">II", data, pp.address)
        if (g0, g1) != (pp.ms0, pp.ms1):
            errors.append(
                f"pointer pair {pp.label!r} at 0x{pp.address:05X} is "
                f"(0x{g0:05X}, 0x{g1:05X}) != (0x{pp.ms0:05X}, 0x{pp.ms1:05X})"
            )

    got_thr = (data[IGN_THRESH_OFFSET], data[IGN_THRESH_OFFSET + 1])
    if got_thr != IGN_THRESH_EXPECTED:
        errors.append(
            f"ign bank thresholds {list(got_thr)} at 0x{IGN_THRESH_OFFSET:05X} "
            f"!= {list(IGN_THRESH_EXPECTED)}"
        )

    for ax in AXES:
        vals = _read_axis(data, ax)
        if not all(vals[i] < vals[i + 1] for i in range(ax.count - 1)):
            errors.append(f"axis {ax.name!r} at 0x{ax.address:05X} is not strictly increasing")

    layout_ok = not errors

    bypass_val = data[BYPASS_OFFSET]
    bypass_ok = (bypass_val & BYPASS_BIT_MASK) == 0
    if not bypass_ok:
        errors.append(
            f"checksum bypass bit 7 is set at 0x{BYPASS_OFFSET:05X} "
            f"(0x{bypass_val:02X}); refusing image"
        )

    boot_ok = boot_sum == 0
    if not boot_ok:
        errors.append(
            f"bootloader byte sum [0x00000, 0x{BOOT_END:05X}) mod 256 is "
            f"0x{boot_sum:02X} != 0 (read-only; repair refused)"
        )

    app_ok = app_sum == 0
    if not app_ok:
        errors.append(
            f"application byte sum [0x{BOOT_END:05X}, 0x{size:05X}) mod 256 is "
            f"0x{app_sum:02X} != 0"
        )

    cs_rep = _cs.verify_honda_keihin(data)
    cs_ok = bool(cs_rep and cs_rep.get("ok"))
    cs_layout = cs_rep.get("checksum_layout") if cs_rep else None
    if cs_layout != CHECKSUM_LAYOUT:
        errors.append(
            f"unexpected honda_keihin checksum layout {cs_layout!r} "
            f"(expected {CHECKSUM_LAYOUT!r})"
        )
        layout_ok = False
    checksum_ok = boot_ok and app_ok and cs_ok

    repairable = layout_ok and boot_ok and bypass_ok
    ok = repairable and checksum_ok
    blocked_reason = "; ".join(errors) if errors else None

    return VerificationReport(
        ok=ok,
        layout_ok=layout_ok,
        checksum_ok=checksum_ok,
        boot_ok=boot_ok,
        app_ok=app_ok,
        bypass_ok=bypass_ok,
        repairable=repairable,
        editable=ok,
        size=size,
        sha256=sha256,
        ecu_id=prof.ecu_id,
        sw_id=prof.sw_id,
        ecm_id=prof.ecm_id,
        checksum_offset=CHECKSUM_OFFSET,
        checksum_layout=cs_layout or CHECKSUM_LAYOUT,
        stored_checksum=stored,
        boot_end=BOOT_END,
        boot_sum=boot_sum,
        app_sum=app_sum,
        full_sum=full_sum,
        profile=prof,
        errors=tuple(errors),
        blocked_reason=blocked_reason,
    )


def _read_cell(buf: bytes | bytearray, off: int, elem_bytes: int) -> int:
    return buf[off] if elem_bytes == 1 else (buf[off] << 8) | buf[off + 1]


def _write_cell(buf: bytearray, off: int, elem_bytes: int, val: int) -> None:
    if elem_bytes == 1:
        buf[off] = val
    else:
        struct.pack_into(">H", buf, off, val)


def _max_raw_for(spec: MapSpec) -> int:
    return IGN_U8_MAX_RAW if spec.elem_bytes == 1 else FUEL_U16_MAX_RAW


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
    """Read-only inspection of a verified Honda Keihin CB1000R SC60 image."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaKeihinMfnError(
            rep.blocked_reason or "cannot inspect unverified CB1000R MFN image"
        )
    prof = rep.profile
    if map_name is not None and map_name not in prof.map_by_name:
        raise HondaKeihinMfnError(f"unknown map {map_name!r} for {prof.ecu_id}")

    axes_out = {
        ax.name: {
            "offset": f"0x{ax.address:05X}",
            "count": ax.count,
            "elem_bytes": ax.elem_bytes,
            "unit": ax.unit,
            "values": _read_axis(data, ax),
        }
        for ax in AXES
    }
    maps_out = [
        _summarize_map(data, prof, spec, include_grid=(spec.name == map_name))
        for spec in MAPS
    ]
    prof_info: dict[str, Any] = {
        "ecu_id": prof.ecu_id,
        "part_number": prof.part_number,
        "sw_id": prof.sw_id,
        "sw_id_offset": f"0x{SW_ID_OFFSET:05X}",
        "ecm_id": prof.ecm_id,
        "ecm_id_offset": f"0x{ECM_ID_OFFSET:05X}",
        "pre_sw": prof.pre_sw_raw.hex().upper(),
        "flash_size": FLASH_SIZE,
        "chassis": prof.chassis,
        "model": prof.model,
        "years": prof.years,
        "mcu": MCU,
        "region": prof.region,
        "source_repo": prof.source_repo,
        "boot_end": f"0x{BOOT_END:05X}",
        "bypass_offset": f"0x{BYPASS_OFFSET:05X}",
        "immo_offset": f"0x{IMMO_OFFSET:05X}",
        "mikrth_offset": f"0x{MIKRTH_OFFSET:05X}",
        "ign_bank_thresholds_offset": f"0x{IGN_THRESH_OFFSET:05X}",
        "ign_bank_thresholds": list(IGN_THRESH_EXPECTED),
        "ign_bank_note": IGN_BANK_NOTE,
        "active_map_set": "MS0 (MS1 unreachable; selector @(0xC2DA, r12) always written 0)",
        "reference_sha256": prof.reference_sha256,
        "reference_md5": prof.reference_md5,
        "matches_reference_sha256": rep.sha256 == prof.reference_sha256,
        "csum_loop_note": CSUM_LOOP_NOTE,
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
        raise HondaKeihinMfnError(f"{label} must be an integer")
    return val


def _require_num(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise HondaKeihinMfnError(f"{label} must be a finite number")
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
    """Apply bounded MS0 calibration edits and update the single checksum byte."""
    if not isinstance(edits, list):
        raise HondaKeihinMfnError("edits must be a JSON list")
    data = bytes(raw)
    src_sha = hashlib.sha256(data).hexdigest()
    if expected_source_sha256 is not None:
        if not isinstance(expected_source_sha256, str) or src_sha != expected_source_sha256.strip():
            raise HondaKeihinMfnError(
                f"source SHA-256 mismatch: expected {expected_source_sha256!r}, got {src_sha}"
            )

    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok or not rep.repairable:
        raise HondaKeihinMfnError(rep.blocked_reason or "image cannot be verified or edited")
    if not rep.checksum_ok and not allow_checksum_repair:
        raise HondaKeihinMfnError(
            "source checksum is invalid; pass allow_checksum_repair=true to repair it"
        )

    prof = rep.profile
    by_name = prof.map_by_name
    out = bytearray(data)
    touched: set[int] = set()
    changed_cells = 0
    applied: list[dict[str, Any]] = []

    def _claim(off: int, length: int, label: str) -> None:
        if off < BOOT_END or off + length > 0x34764:
            raise HondaKeihinMfnError(
                f"refusing to write outside editable MS0 calibration region at 0x{off:05X}"
            )
        span = set(range(off, off + length))
        if span & touched:
            raise HondaKeihinMfnError(f"overlapping edit touching {label} at 0x{off:05X}")
        touched.update(span)

    for idx, ed in enumerate(edits):
        if not isinstance(ed, dict):
            raise HondaKeihinMfnError(f"edit[{idx}] must be a JSON object")
        kind = ed.get("kind")
        mname = ed.get("map")
        if not isinstance(mname, str) or mname not in by_name:
            raise HondaKeihinMfnError(f"edit[{idx}] unknown map {mname!r} for {prof.ecu_id}")
        spec = by_name[mname]

        if kind == "cell":
            extra = set(ed) - {"kind", "map", "row", "col", "raw"}
            if extra:
                raise HondaKeihinMfnError(f"edit[{idx}] unknown cell fields: {sorted(extra)}")
            if spec.category not in MAP_CATEGORIES:
                raise HondaKeihinMfnError(
                    f"edit[{idx}] use rev_limit/scalar kind for {spec.category!r}"
                )
            row = _require_int(ed.get("row"), f"edit[{idx}].row")
            col = _require_int(ed.get("col"), f"edit[{idx}].col")
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            if not (0 <= row < spec.rows and 0 <= col < spec.cols):
                raise HondaKeihinMfnError(
                    f"edit[{idx}] ({row},{col}) outside {spec.rows}x{spec.cols}"
                )
            off = spec.z_address + (row * spec.cols + col) * spec.elem_bytes
            old_raw = _read_cell(out, off, spec.elem_bytes)
            hi = _max_raw_for(spec)
            if not (0 <= new_raw <= hi):
                raise HondaKeihinMfnError(f"edit[{idx}].raw {new_raw} outside 0..{hi}")
            if spec.category in OFFSET_CATEGORIES:
                if abs(new_raw - old_raw) > IGN_DELTA_MAX:
                    raise HondaKeihinMfnError(
                        f"edit[{idx}] ignition delta {new_raw - old_raw:+d} "
                        f"exceeds +-{IGN_DELTA_MAX}"
                    )
            else:
                margin = max(
                    int(math.ceil(abs(old_raw) * SCALE_PCT_MAX / 100.0)),
                    CELL_SMALL_ABS_MARGIN,
                )
                if abs(new_raw - old_raw) > margin:
                    raise HondaKeihinMfnError(
                        f"edit[{idx}] delta {new_raw - old_raw:+d} exceeds +-{margin} "
                        f"(+-{SCALE_PCT_MAX:.0f}% / min +-{CELL_SMALL_ABS_MARGIN})"
                    )
            _claim(off, spec.elem_bytes, f"{spec.name}[{row},{col}]")
            if new_raw != old_raw:
                _write_cell(out, off, spec.elem_bytes, new_raw)
                changed_cells += 1
            applied.append({
                "kind": "cell",
                "map": spec.name,
                "row": row,
                "col": col,
                "before": old_raw,
                "after": new_raw,
            })

        elif kind == "scale":
            extra = set(ed) - {"kind", "map", "pct"}
            if extra:
                raise HondaKeihinMfnError(f"edit[{idx}] unknown scale fields: {sorted(extra)}")
            if spec.category not in SCALE_CATEGORIES:
                raise HondaKeihinMfnError(
                    f"edit[{idx}] kind='scale' is not allowed on {spec.category!r} maps"
                )
            pct = _require_num(ed.get("pct"), f"edit[{idx}].pct")
            if not (-SCALE_PCT_MAX <= pct <= SCALE_PCT_MAX):
                raise HondaKeihinMfnError(
                    f"edit[{idx}].pct {pct} outside +-{SCALE_PCT_MAX:.0f}%"
                )
            _claim(spec.z_address, spec.byte_size, spec.name)
            factor = 1.0 + pct / 100.0
            delta_cnt = 0
            for i in range(spec.cells):
                off = spec.z_address + i * 2
                old_raw = _read_cell(out, off, 2)
                new_raw = max(0, min(FUEL_U16_MAX_RAW, _round_half_away(old_raw * factor)))
                if new_raw != old_raw:
                    _write_cell(out, off, 2, new_raw)
                    changed_cells += 1
                    delta_cnt += 1
            applied.append({
                "kind": "scale",
                "map": spec.name,
                "pct": pct,
                "changed_cells": delta_cnt,
            })

        elif kind == "offset":
            extra = set(ed) - {"kind", "map", "delta_raw"}
            if extra:
                raise HondaKeihinMfnError(f"edit[{idx}] unknown offset fields: {sorted(extra)}")
            if spec.category not in OFFSET_CATEGORIES:
                raise HondaKeihinMfnError(
                    f"edit[{idx}] kind='offset' is allowed on ignition maps only"
                )
            delta = _require_int(ed.get("delta_raw"), f"edit[{idx}].delta_raw")
            if not (-IGN_DELTA_MAX <= delta <= IGN_DELTA_MAX):
                raise HondaKeihinMfnError(
                    f"edit[{idx}].delta_raw {delta} exceeds +-{IGN_DELTA_MAX}"
                )
            _claim(spec.z_address, spec.byte_size, spec.name)
            delta_cnt = 0
            for i in range(spec.cells):
                off = spec.z_address + i
                old_raw = out[off]
                new_raw = max(0, min(IGN_U8_MAX_RAW, old_raw + delta))
                if new_raw != old_raw:
                    out[off] = new_raw
                    changed_cells += 1
                    delta_cnt += 1
            applied.append({
                "kind": "offset",
                "map": spec.name,
                "delta_raw": delta,
                "changed_cells": delta_cnt,
            })

        elif kind == "rev_limit":
            extra = set(ed) - {"kind", "map", "resume_rpm", "cut_rpm"}
            if extra:
                raise HondaKeihinMfnError(
                    f"edit[{idx}] unknown rev_limit fields: {sorted(extra)}"
                )
            if spec.category not in PAIR_CATEGORIES:
                raise HondaKeihinMfnError(
                    f"edit[{idx}] kind='rev_limit' requires a rev-limit pair, got {spec.name!r}"
                )
            lo_rpm = (
                REV_NEUTRAL_MIN_RPM
                if spec.category == "rev_limit_neutral"
                else REV_MAIN_MIN_RPM
            )
            hi_rpm = (
                REV_NEUTRAL_MAX_RPM
                if spec.category == "rev_limit_neutral"
                else REV_MAIN_MAX_RPM
            )
            resume = _require_int(ed.get("resume_rpm"), f"edit[{idx}].resume_rpm")
            cut = _require_int(ed.get("cut_rpm"), f"edit[{idx}].cut_rpm")
            old_res, old_cut = struct.unpack_from(">HH", out, spec.z_address)
            if not (lo_rpm <= resume <= hi_rpm):
                raise HondaKeihinMfnError(
                    f"edit[{idx}].resume_rpm {resume} outside {lo_rpm}..{hi_rpm}"
                )
            if not (lo_rpm <= cut <= hi_rpm):
                raise HondaKeihinMfnError(
                    f"edit[{idx}].cut_rpm {cut} outside {lo_rpm}..{hi_rpm}"
                )
            if cut - resume < REV_PAIR_MIN_HYST_RPM:
                raise HondaKeihinMfnError(
                    f"edit[{idx}] cut_rpm - resume_rpm must be >= {REV_PAIR_MIN_HYST_RPM}"
                )
            if (
                abs(resume - old_res) > REV_PAIR_DELTA_MAX_RPM
                or abs(cut - old_cut) > REV_PAIR_DELTA_MAX_RPM
            ):
                raise HondaKeihinMfnError(
                    f"edit[{idx}] rev-limit step exceeds +-{REV_PAIR_DELTA_MAX_RPM} RPM "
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
                "kind": "rev_limit",
                "map": spec.name,
                "before": [old_res, old_cut],
                "after": [resume, cut],
            })

        elif kind == "scalar":
            extra = set(ed) - {"kind", "map", "raw"}
            if extra:
                raise HondaKeihinMfnError(f"edit[{idx}] unknown scalar fields: {sorted(extra)}")
            if spec.category not in SCALAR_CATEGORIES:
                raise HondaKeihinMfnError(
                    f"edit[{idx}] kind='scalar' is only for scalar limiter entries"
                )
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            old_raw = _read_cell(out, spec.z_address, 2)
            if not (REV_IGN_OFFSET_MIN_RPM <= new_raw <= REV_IGN_OFFSET_MAX_RPM):
                raise HondaKeihinMfnError(
                    f"edit[{idx}].raw {new_raw} outside "
                    f"{REV_IGN_OFFSET_MIN_RPM}..{REV_IGN_OFFSET_MAX_RPM}"
                )
            if abs(new_raw - old_raw) > REV_IGN_OFFSET_DELTA_MAX_RPM:
                raise HondaKeihinMfnError(
                    f"edit[{idx}] scalar step exceeds +-{REV_IGN_OFFSET_DELTA_MAX_RPM} "
                    f"(current {old_raw})"
                )
            _claim(spec.z_address, 2, spec.name)
            if new_raw != old_raw:
                _write_cell(out, spec.z_address, 2, new_raw)
                changed_cells += 1
            applied.append({
                "kind": "scalar",
                "map": spec.name,
                "before": old_raw,
                "after": new_raw,
            })

        else:
            raise HondaKeihinMfnError(
                f"edit[{idx}] unsupported kind {kind!r}; expected "
                "'cell', 'scale', 'offset', 'rev_limit', or 'scalar'"
            )

    repaired = _cs.repair_honda_keihin(bytes(out))
    if repaired[:BOOT_END] != data[:BOOT_END]:
        raise HondaKeihinMfnError("internal guard: bootloader region changed")
    if repaired[0x34764:0x3ABE8] != data[0x34764:0x3ABE8]:
        raise HondaKeihinMfnError("internal guard: unreachable MS1 region changed")
    if (
        repaired[TAIL_FLAGS_OFFSET : TAIL_FLAGS_OFFSET + TAIL_FLAGS_LEN]
        != data[TAIL_FLAGS_OFFSET : TAIL_FLAGS_OFFSET + TAIL_FLAGS_LEN]
    ):
        raise HondaKeihinMfnError("internal guard: tail config/flag bytes changed")
    if (
        repaired[ECM_ID_OFFSET : ECM_ID_OFFSET + 5]
        != data[ECM_ID_OFFSET : ECM_ID_OFFSET + 5]
    ):
        raise HondaKeihinMfnError("internal guard: ECMID bytes changed")
    allowed = touched | {CHECKSUM_OFFSET}
    changed_bytes = 0
    for i in range(FLASH_SIZE):
        if repaired[i] != data[i]:
            if i not in allowed:
                raise HondaKeihinMfnError(
                    f"internal guard: unexpected byte change at 0x{i:05X}"
                )
            changed_bytes += 1

    post = verify_image(repaired)
    if not post.ok:
        raise HondaKeihinMfnError(
            f"post-repair verification failed: {post.blocked_reason or 'unknown error'}"
        )

    return BuildResult(
        output_bytes=repaired,
        source_sha256=src_sha,
        output_sha256=hashlib.sha256(repaired).hexdigest(),
        ecu_id=prof.ecu_id,
        sw_id=prof.sw_id,
        ecm_id=prof.ecm_id,
        part_number=prof.part_number,
        model=prof.model,
        flash_size=FLASH_SIZE,
        checksum_offset=CHECKSUM_OFFSET,
        checksum_layout=CHECKSUM_LAYOUT,
        checksum_before=data[CHECKSUM_OFFSET],
        checksum_after=repaired[CHECKSUM_OFFSET],
        changed_cells=changed_cells,
        changed_bytes=changed_bytes,
        byte_identical_to_source=(changed_bytes == 0),
        applied_edits=tuple(applied),
    )


def _col_labels(spec: MapSpec) -> tuple[str, ...]:
    if spec.category in PAIR_CATEGORIES:
        return ("resume", "cut")
    return tuple(str(i) for i in range(spec.cols))


def export_xdf(
    raw: bytes | bytearray | memoryview,
    *,
    title: str | None = None,
) -> str:
    """Export a clean-room TunerPro 1.60 XDF for a verified CB1000R SC60 image."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaKeihinMfnError(
            rep.blocked_reason or "cannot export XDF for unverified image"
        )
    prof = rep.profile
    ax_map = prof.axis_by_name
    def_title = (
        title
        or f"{prof.model} SC60 ({prof.part_number}) — {prof.sw_id} / ECMID {prof.ecm_id}"
    )
    desc = f"{MCU}; {CSUM_LOOP_NOTE} MS0 active only. Offline only (hardware_tested=false)."
    lines = [
        "<!-- Clean-room GuzziOnBoard export; addresses verified against M32R code. -->",
        '<XDFFORMAT version="1.60">',
        "  <XDFHEADER>",
        "    <flags>0x1</flags>",
        "    <fileversion>1.0</fileversion>",
        f"    <deftitle>{_xml_escape(def_title)}</deftitle>",
        f"    <description>{_xml_escape(desc)}</description>",
        "    <author>GuzziOnBoard</author>",
        '    <baseoffset offset="0" subtract="0" />',
        (
            '    <DEFAULTS datasizeinbits="8" sigdigits="0" outputtype="1" '
            'signed="0" lsbfirst="0" float="0" />'
        ),
        (
            f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{FLASH_SIZE:X}" '
            'regionflags="0x0" name="Flash" desc="Renesas M32R 256 KiB flash" />'
        ),
        "  </XDFHEADER>",
    ]

    uid = 1
    for spec in MAPS:
        z_bits = spec.elem_bytes * 8
        if spec.category in SCALAR_CATEGORIES:
            lines.extend([
                f'  <XDFCONSTANT uniqueid="0x{uid:X}">',
                f"    <title>{_xml_escape(spec.name)}</title>",
                f"    <description>{_xml_escape(spec.note)}</description>",
                (
                    f'    <EMBEDDEDDATA mmedaddress="0x{spec.z_address:X}" '
                    f'mmedelementsizebits="{z_bits}" mmedtypeflags="0x00" '
                    'mmedmajorstridebits="0" mmedminorstridebits="0" />'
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
                f'mmedelementsizebits="{z_bits}" mmedrowcount="{spec.rows}" '
                f'mmedcolcount="{spec.cols}" mmedtypeflags="0x00" '
                'mmedmajorstridebits="0" mmedminorstridebits="0" />'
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
        f"Honda Keihin CB1000R SC60: {p['part_number']} ({p['sw_id']} @{p['sw_id_offset']}, "
        f"ECMID {p['ecm_id']}, 256 KiB) — {p['model']}",
        f"  MCU:      {p['mcu']}",
        f"  Region:   {p['region']} ({p['years']}) [{p['source_repo']}]",
        f"  SHA-256:  {v['sha256']} "
        f"({'matches stock pin' if p['matches_reference_sha256'] else 'differs from stock pin'})",
        f"  Checksum: {v['checksum_layout']} @{v['checksum_offset']} = {v['stored_checksum']} "
        f"(boot_sum={v['boot_sum']}, app_sum={v['app_sum']}, full_sum={v['full_sum']}, "
        f"bypass@{p['bypass_offset']}={'ok' if v['bypass_ok'] else 'SET'}, ok={v['ok']})",
        f"  Map set:  {p['active_map_set']}",
        f"  Ign thr:  {p['ign_bank_thresholds']} @{p['ign_bank_thresholds_offset']}",
        f"  Maps:     {len(report['maps'])} entries "
        "(offline only; flash_ready=False, hardware_tested=False)",
    ]
    if v["blocked_reason"]:
        lines.append(f"  Blocked:  {v['blocked_reason']}")
    for m in report["maps"]:
        shape = f"{m['rows']}x{m['cols']}"
        dtype = "u8" if m["elem_bytes"] == 1 else "u16be"
        lines.append(
            f"    {m['z_offset']}  {shape:>5s}  {dtype:<5s}  "
            f"{m['name']:<26s}  {m['raw_range'][0]}..{m['raw_range'][1]} {m['z_unit']}"
        )
    return "\n".join(lines)
