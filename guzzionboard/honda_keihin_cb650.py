"""Clean-room offline verifier, editor, and XDF exporter for Honda Keihin CB650/CBR650.

Covers 7 verified big-endian Freescale/ST MPC560x/SPC560x PowerPC VLE stock
calibrations across three firmware layouts spanning CB650F/CBR650F
(``38770-MJE-*``, 2014–2018) and CB650R/CBR650R (``38770-MKN-*``, 2019–2020).
No firmware images are bundled; offline-only (``hardware_tested = False``;
``flash_ready = False``):

* ``mje_256`` (2014–2016 CB650F/CBR650F, 256 KiB, 5 IDs; 30 entries):
  ``MJEA204`` (``38770-MJE-D41``, ``G12``, ``G52``, ``T15``, ``T52``).
  ``G12`` and ``G52`` (Market ``12``) are reduced-fuel calibrations (fuel
  peaks ``6502..6797`` vs ``8554..8641`` on ``D41`` and ``8554..8966`` on
  ``T15``/``T52``). ``rev_limit_main`` is ``11900/12000`` RPM (``@0x2CB2C``)
  with ``rev_limit_ign_offset = 500`` RPM (``@0x30EC4`` -> ``12400/12500``
  hard spark cut). Ignition bank thresholds at ``0x3105C..0x3105D`` are
  ``(1, 1)`` (all three 4-cylinder banks are byte-identical in stock); the 6
  per-gear 1D ignition ceiling curves at ``0x36A14`` carry distinct retarded
  curves in gears 2 and 3 (exit hysteresis offsets ``[4, 4, 4, 4, 4, 4]``
  at ``0x36A2C``).
* ``mje_512`` (2017–2018 CB650F/CBR650F, 512 KiB, 1 ID; 30 entries):
  ``MJEL107`` (``38770-MJE-TB1``). ``rev_limit_main`` is ``11900/12000`` RPM
  (``@0x39280``) with ``rev_limit_ign_offset = 500`` RPM (``@0x3D850``).
  Ignition bank thresholds at ``0x3DB50..0x3DB51`` are ``(3, 3)`` — bank 0
  (``[0..3]``, gears 1–2) differs from banks 1–2 (``[4..11]``, gears 3–6,
  which are byte-identical in stock). All 6 per-gear 1D ignition ceiling
  curves at ``0x434D4`` are identical in stock (exit offsets ``[1024]*6`` at
  ``0x434EC``).
* ``mkn_512`` (2019–2020 CB650R/CBR650R, 512 KiB, 1 ID; 30 entries):
  ``MKNA20B`` (``38770-MKN-T11``). ``rpm_35`` runs to ``13000`` RPM (vs
  ``12000`` on ``MJE``) and ``tps_25`` runs to ``823`` (vs ``768``).
  ``rev_limit_main`` is ``12900/13000`` RPM (``@0x42A24``) with
  ``rev_limit_ign_offset = 500`` RPM (``@0x47964`` -> ``13400/13500``).
  Ignition bank thresholds at ``0x47C6C..0x47C6D`` are ``(7, 7)`` (all three
  banks are byte-identical in stock). All 6 per-gear 1D ignition ceiling
  curves at ``0x4D5F0`` are identical in stock (exit offsets ``[1024]*6`` at
  ``0x4D608``).

All three layouts use a single-byte modulo-256 sum at ``end - 8``
(``tail-end-8-ff``: ``0x3FFF8`` or ``0x7FFF8``) with an independent read-only
32 KiB bootloader zero-sum (``[0x00000, 0x08000)``), verified by three
unrolled 16-byte loops (boot, app startup over ``[0x08000, size)``, and
periodic 512 B/tick over ``[0x00000, size)``, all faulting ``0xC300``). Boot
code at ``0x01B46`` copies 44 bytes from ``end - 0x30`` to ``0x40005700``,
which is overwritten by CFlash driver initialization (``0xC3F88000``) and has
zero references to ``0x40005728`` (the checksum byte's copy). Single-byte
checksum repair delegates to
:func:`guzzionboard.ecu_image_checksums.repair_honda_keihin` only after
confirming layout, bootloader byte sum == 0, boot bypass byte == 0, and app
bypass bit 7 == 0.

Excludes the bootloader, code/INTC vectors, ROM pointer tables, axes, trailing
``0x0000`` 4-byte alignment pads, SW ID / 18-byte ``0xFFD0`` footer / checksum
byte, ``MIKRTH`` / ``tasiro`` markers, ECMID, boot/app bypass bytes, ignition
bank-selector thresholds, the factory-disabled 3-state VSS speed limiter
``(65533, 65534, 65535)``, the MAP-mode transient fuel-trim RPM cutoff
(``0x158B0`` / ``0x15484`` / ``0x15508``), the ``MKN-T11`` 14-table ``38x25``
HSTC torque-control block (``@0x4D88C``), and all emissions/O2/PAIR/EVAP and
immobilizer flags.
"""
from __future__ import annotations

import hashlib
import math
import struct
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

from . import ecu_image_checksums as _cs

FLASH_SIZE_256 = 0x40000
FLASH_SIZE_512 = 0x80000
SUPPORTED_SIZES = frozenset({FLASH_SIZE_256, FLASH_SIZE_512})
BOOT_END = 0x08000
RCHW_WORD = 0x005A005A
ENTRY_WORD = 0x00001558
APP_BYPASS_BIT_MASK = 0x80
CHECKSUM_LAYOUT = "tail-end-8-ff"

MIKRTH_MARKER = b"MIKRTH"
ECMID_SUFFIX = b"\x00      "
TAIL_FOOTER = bytes.fromhex("57c3f880e4f720eaf140defd0d08e8f303e8")
TAIL_SUFFIX = b"\xff" * 7
TAIL_FOOTER_PAD_LEN = 22  # end-0x1E .. end-0x08 (0x16 bytes of 0xFF)
TAIL_FOOTER_REL = 0x30    # end-0x30 (0x3FFD0 / 0x7FFD0)
CHECKSUM_REL = 0x08       # end-0x08 (0x3FFF8 / 0x7FFF8)
PRE_SW_ZEROS = b"\x00" * 8

UPSTREAM_SOURCES = (
    "https://github.com/AlexKovalevich/HondaECU/tree/"
    "db0a6cb8e516aac2406a231380c93e258c722b7c (GPL-3.0; 3 bins: "
    "MJE-D41/G12/T15; none bundled)",
    "https://github.com/kaivyy/ApexECUVault/tree/"
    "9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b (MIT; all 7 bins: "
    "MJE-D41/G12/G52/T15/T52/TB1, MKN-T11; none bundled)",
)
UPSTREAM_SOURCE = (
    "HondaECU@db0a6cb8 (GPL-3.0, 3 MJE-256 bins) + ApexECUVault@9fb8f2f5 "
    "(MIT, 5 MJE-256 + 1 MJE-512 + 1 MKN-512 bins; 3/3 overlap byte-identical); "
    "no binaries bundled; clean-room MPC560x PowerPC VLE disassembly"
)

ROWS = 35
COLS = 25
MAP_2D_BYTES = ROWS * COLS * 2     # 0x6D6 (1750 B)
MAP_2D_STRIDE = 0x6D8              # + 0x0000 4-byte alignment pad
MAP_1D_BYTES = ROWS * 2            # 0x046 (70 B)
MAP_1D_STRIDE = 0x048              # + 0x0000 4-byte alignment pad

# Bounded edit limits
SCALE_PCT_MAX = 15.0
CELL_SMALL_ABS_MARGIN = 20
FUEL_U16_MAX_RAW = 0xFFFF
# 2D ignition lookups clamp interpolated output to min(val, 1024) at runtime
# (0x2BC46 / 0x37F12 / 0x415AE), while stock MJE-256/MJE-512 hold up to 1030 in
# 3-5 closed-throttle high-RPM cells per cylinder. Allow 0..1088 so stock 1030
# cells are never rejected or silently altered on zero-delta / small edits.
IGN_RUNTIME_CLAMP_RAW = 1024
IGN_2D_MAX_RAW = 1088
IGN_1D_MAX_RAW = 1024
IGN_DELTA_MAX = 48

REV_MAIN_MIN_RPM = 6000
REV_MAIN_MAX_RPM = 15000
REV_MAIN_MIN_HYST_RPM = 50
REV_MAIN_DELTA_MAX_RPM = 1500

REV_IGN_OFFSET_MIN_RPM = 100
REV_IGN_OFFSET_MAX_RPM = 2000
REV_IGN_OFFSET_DELTA_MAX_RPM = 1000

MAP_CATEGORIES = frozenset({"fuel_map", "fuel_tps", "ign", "ign_fallback", "ign_ceiling"})
SCALE_CATEGORIES = frozenset({"fuel_map", "fuel_tps"})
OFFSET_CATEGORIES = frozenset({"ign", "ign_fallback", "ign_ceiling"})
SCALAR_CATEGORIES = frozenset({"rev_limit_offset"})


class HondaKeihinCb650Error(ValueError):
    """Raised when a CB650/CBR650 image, edit request, or safety invariant fails."""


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
    has_trailing_pad: bool = False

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
    flash_size: int
    sw_id_offset: int
    boot_bypass_offset: int
    boot_pad_offset: int
    app_bypass_offset: int
    mikrth_offset: int
    ecm_id_offset: int
    ign_thresh_offset: int
    ign_ceiling_offsets_addr: int
    ign_ceiling_offsets_expected: tuple[int, ...]
    ign_clamp_fn: str
    csum_loop_note: str
    ign_bank_note: str
    code_words: tuple[tuple[int, int], ...]
    ptr_tables: tuple[PtrTableSpec, ...]
    axes: tuple[AxisSpec, ...]
    maps: tuple[MapSpec, ...]

    @property
    def footer_offset(self) -> int:
        return self.flash_size - TAIL_FOOTER_REL

    @property
    def checksum_offset(self) -> int:
        return self.flash_size - CHECKSUM_REL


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
    ign_thresh_expected: tuple[int, int]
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
            "code_rev": self.code_rev,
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
    code_rev: str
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
            "code_rev": self.code_rev,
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


def _build_layout_tables(
    *,
    fuel_base: int,
    ign_fb_addr: int,
    ign_nt_addr: int,
    ign_base: int,
    ceil_base: int,
    rev_main_addr: int,
    rev_ign_off_addr: int,
    clamp_note: str,
    neutral_flag_ram: str,
    ceil_note: str,
    rpm_max_label: int,
) -> tuple[MapSpec, ...]:
    maps: list[MapSpec] = []
    for cyl in range(1, 5):
        maps.append(
            MapSpec(
                name=f"fuel_map_cyl{cyl}",
                category="fuel_map",
                z_address=fuel_base + (cyl - 1) * MAP_2D_STRIDE,
                rows=ROWS,
                cols=COLS,
                elem_bytes=2,
                x_axis="map_25",
                y_axis="rpm_35",
                z_unit="raw",
                note=(
                    f"Cylinder {cyl} speed-density (MAP x RPM) fuel table "
                    "(selected when fuel-mode byte == 0; u16be, 0x0000 trailing pad untouched)."
                ),
                has_trailing_pad=True,
            )
        )
    for cyl in range(1, 5):
        maps.append(
            MapSpec(
                name=f"fuel_tps_cyl{cyl}",
                category="fuel_tps",
                z_address=fuel_base + (3 + cyl) * MAP_2D_STRIDE,
                rows=ROWS,
                cols=COLS,
                elem_bytes=2,
                x_axis="tps_25",
                y_axis="rpm_35",
                z_unit="raw",
                note=(
                    f"Cylinder {cyl} alpha-N (TPS x RPM) fuel table "
                    "(selected when fuel-mode byte != 0; u16be, 0x0000 trailing pad untouched)."
                ),
                has_trailing_pad=True,
            )
        )
    maps.append(
        MapSpec(
            name="ign_fallback",
            category="ign_fallback",
            z_address=ign_fb_addr,
            rows=ROWS,
            cols=1,
            elem_bytes=2,
            x_axis=None,
            y_axis="rpm_35",
            z_unit="raw",
            note=(
                "1D RPM fallback ignition curve used when gear == 0 or TPS fault flag is set "
                "(u16be, 0x0000 trailing pad untouched)."
            ),
            has_trailing_pad=True,
        )
    )
    maps.append(
        MapSpec(
            name="ign_neutral",
            category="ign",
            z_address=ign_nt_addr,
            rows=ROWS,
            cols=COLS,
            elem_bytes=2,
            x_axis="tps_25",
            y_axis="rpm_35",
            z_unit="raw",
            note=(
                f"2D alternate/neutral ignition map selected when ADC-debounced switch flag "
                f"{neutral_flag_ram} != 0 (< 393/1023 on ADC channel) before gear-bank selection; "
                f"{clamp_note}"
            ),
            has_trailing_pad=True,
        )
    )
    bank_labels = (
        ("lo", 0, "low gear bank (gear < thr[1], ptr slots 0..3)"),
        ("mid", 4, "mid gear bank (thr[1] <= gear < thr[0], ptr slots 4..7)"),
        ("hi", 8, "high gear bank (gear >= thr[0], ptr slots 8..11)"),
    )
    for bname, slot0, bdesc in bank_labels:
        for cyl in range(1, 5):
            maps.append(
                MapSpec(
                    name=f"ign_cyl{cyl}_bank_{bname}",
                    category="ign",
                    z_address=ign_base + (slot0 + cyl - 1) * MAP_2D_STRIDE,
                    rows=ROWS,
                    cols=COLS,
                    elem_bytes=2,
                    x_axis="tps_25",
                    y_axis="rpm_35",
                    z_unit="raw",
                    note=f"Cylinder {cyl} 2D ignition map, {bdesc}; {clamp_note}",
                    has_trailing_pad=True,
                )
            )
    for gear in range(1, 7):
        maps.append(
            MapSpec(
                name=f"ign_ceiling_gear{gear}",
                category="ign_ceiling",
                z_address=ceil_base + (gear - 1) * MAP_1D_STRIDE,
                rows=ROWS,
                cols=1,
                elem_bytes=2,
                x_axis=None,
                y_axis="rpm_35",
                z_unit="raw",
                note=(
                    f"Gear {gear} 1D RPM ignition advance ceiling curve (clamped 0..1024 with "
                    f"correction offset); {ceil_note}"
                ),
                has_trailing_pad=True,
            )
        )
    maps.append(
        MapSpec(
            name="rev_limit_main",
            category="rev_limit_pair",
            z_address=rev_main_addr,
            rows=1,
            cols=2,
            elem_bytes=2,
            x_axis=None,
            y_axis=None,
            z_unit="RPM",
            note=(
                f"Main fuel-cut rev-limiter hysteresis pair [resume, cut] in direct RPM "
                f"(stock {rpm_max_label - 100}/{rpm_max_label} RPM); feeds master fuel-cut flag "
                "and is also the base for rev_limit_ign_offset."
            ),
            has_trailing_pad=False,
        )
    )
    maps.append(
        MapSpec(
            name="rev_limit_ign_offset",
            category="rev_limit_offset",
            z_address=rev_ign_off_addr,
            rows=1,
            cols=1,
            elem_bytes=2,
            x_axis=None,
            y_axis=None,
            z_unit="RPM",
            note=(
                "Ignition-cut rev-limiter offset added to both rev_limit_main[resume, cut] "
                f"(saturating u16; stock +500 RPM -> {rpm_max_label + 400}/{rpm_max_label + 500} "
                "RPM hard spark cut)."
            ),
            has_trailing_pad=False,
        )
    )
    return tuple(maps)


def _stride_ptrs(base: int, count: int, stride: int) -> tuple[int, ...]:
    return tuple(base + i * stride for i in range(count))


_REV_MJE_256 = CodeRevision(
    code_rev="mje_256",
    mcu="Freescale/ST MPC560x/SPC560x PowerPC VLE (256 KiB flash, 24 KiB SRAM, big-endian)",
    flash_size=FLASH_SIZE_256,
    sw_id_offset=0x37B98,
    boot_bypass_offset=0x07E9E,
    boot_pad_offset=0x07E9F,
    app_bypass_offset=0x15F70,
    mikrth_offset=0x16004,
    ecm_id_offset=0x15F72,
    ign_thresh_offset=0x3105C,
    ign_ceiling_offsets_addr=0x36A2C,
    ign_ceiling_offsets_expected=(4, 4, 4, 4, 4, 4),
    ign_clamp_fn="0x2BC46",
    csum_loop_note=(
        "Independent read-only boot sum @0x01DCE [0x00000,0x08000)==0 (bypass @0x07E9E != 0), "
        "startup app sum @0x2C69A [0x08000,0x40000)==0 (7x0x8000, bypass bit 7 @0x15F70), "
        "periodic sum @0x2C752 (0x200/tick wrap 0x40000), fault 0xC300 @0x01F02; "
        "checksum byte @0x3FFF8 (tail-end-8-ff); boot copy 0x3FFD0->0x40005700 (0x2C B) "
        "overwritten by CFlash init @0x03346 with 0 refs to 0x40005728."
    ),
    ign_bank_note=(
        "Thresholds (thr[0]=1, thr[1]=1) @0x3105C: gear >= 1 selects bank_hi (slots 8..11); "
        "all 3 banks are byte-identical in stock across all 5 MJE-256 bins (cyls 1..4 differ)."
    ),
    code_words=(
        (0x00000, RCHW_WORD),   # RCHW boot header
        (0x00004, ENTRY_WORD),  # reset entry 0x1558
        (0x01B6A, 0x78000265),  # e_bl 0x01dce (boot checksum)
        (0x01B82, 0x780067E3),  # e_bl 0x08364 (app entry)
        (0x01E72, 0x318C7E9E),  # e_lbz r12, 0x7e9e(r12) (boot bypass)
        (0x01E7C, 0x70780300),  # e_li r3, 0xc300
        (0x08384, 0x78024317),  # e_bl 0x2c69a (app startup checksum)
        (0x1A416, 0x58A5CB2C),  # e_lhz r5, -0x34d4(r5) -> rev_limit_main resume @0x2cb2c
        (0x1A41A, 0x58C6CB2E),  # e_lhz r6, -0x34d2(r6) -> rev_limit_main cut @0x2cb2e
        (0x1E152, 0x1C63D708),  # e_add16i r3, r3, -0x28f8 -> rpm_35 @0x2d708
        (0x1E178, 0x1C63D6A0),  # e_add16i r3, r3, -0x2960 -> tps_25 @0x2d6a0
        (0x1E1B0, 0x1C63D6D4),  # e_add16i r3, r3, -0x292c -> map_25 @0x2d6d4
        (0x1E23A, 0x1D47D680),  # e_add16i r10, r7, -0x2980 -> fuel_ptr @0x2d680
        (0x1E69C, 0x581F0EC4),  # e_lhz r0, 0xec4(r31) -> rev_limit_ign_offset @0x30ec4
        (0x1F46E, 0x1C631090),  # e_add16i r3, r3, 0x1090 -> ign_fallback @0x31090
        (0x1F4AA, 0x1C6310D8),  # e_add16i r3, r3, 0x10d8 -> ign_neutral @0x310d8
        (0x1F4D8, 0x3129105C),  # e_lbz r9, 0x105c(r9) -> ign_thr[0] @0x3105c
        (0x1F756, 0x1C081060),  # e_add16i r0, r8, 0x1060 -> ign_ptr @0x31060
        (0x201C0, 0x1CC96A14),  # e_add16i r6, r9, 0x6a14 -> ign_ceiling_ptr @0x36a14
        (0x2C732, 0x318C5F70),  # e_lbz r12, 0x5f70(r12) (app bypass @0x15f70)
        (0x2C73C, 0x70780300),  # e_li r3, 0xc300
        (0x2C786, 0x1887AA04),  # e_cmpli r7, 0x40000 (periodic wrap)
    ),
    ptr_tables=(
        PtrTableSpec("fuel_ptr", 0x2D680, _stride_ptrs(0x2D750, 8, MAP_2D_STRIDE)),
        PtrTableSpec("ign_ptr", 0x31060, _stride_ptrs(0x317B0, 12, MAP_2D_STRIDE)),
        PtrTableSpec("ign_ceiling_ptr", 0x36A14, _stride_ptrs(0x36A50, 6, MAP_1D_STRIDE)),
    ),
    axes=(
        AxisSpec("tps_25", 0x2D6A0, COLS, 2, "raw"),
        AxisSpec("map_25", 0x2D6D4, COLS, 2, "raw"),
        AxisSpec("rpm_35", 0x2D708, ROWS, 2, "RPM"),
    ),
    maps=_build_layout_tables(
        fuel_base=0x2D750,
        ign_fb_addr=0x31090,
        ign_nt_addr=0x310D8,
        ign_base=0x317B0,
        ceil_base=0x36A50,
        rev_main_addr=0x2CB2C,
        rev_ign_off_addr=0x30EC4,
        clamp_note=(
            "runtime output clamped <= 1024 @0x2BC46 (stock holds up to 1030 in 3 closed-TPS "
            "high-RPM cells/cyl); u16be, 0x0000 trailing pad untouched."
        ),
        neutral_flag_ram="0x400006F2",
        ceil_note=(
            "stock exit offsets [4]*6 @0x36A2C; gears 2 and 3 carry distinct retarded dips "
            "(gears 1/4/5/6 equal in stock); u16be, 0x0000 pad untouched."
        ),
        rpm_max_label=12000,
    ),
)

_REV_MJE_512 = CodeRevision(
    code_rev="mje_512",
    mcu="Freescale/ST MPC560x/SPC560x PowerPC VLE (512 KiB flash, 32 KiB SRAM, big-endian)",
    flash_size=FLASH_SIZE_512,
    sw_id_offset=0x46F78,
    boot_bypass_offset=0x07F72,
    boot_pad_offset=0x07F73,
    app_bypass_offset=0x158C4,
    mikrth_offset=0x15AF4,
    ecm_id_offset=0x158C7,
    ign_thresh_offset=0x3DB50,
    ign_ceiling_offsets_addr=0x434EC,
    ign_ceiling_offsets_expected=(1024, 1024, 1024, 1024, 1024, 1024),
    ign_clamp_fn="0x37F12",
    csum_loop_note=(
        "Independent read-only boot sum @0x01E52 [0x00000,0x08000)==0 (bypass @0x07F72 != 0), "
        "startup app sum @0x38AA6 [0x08000,0x80000)==0 (15x0x8000, bypass bit 7 @0x158C4), "
        "periodic sum @0x38B5E (0x200/tick wrap 0x80000; diag-gated u16 sum/u8 XOR never fault), "
        "fault 0xC300 @0x01F86; checksum byte @0x7FFF8 (tail-end-8-ff); boot copy "
        "0x7FFD0->0x40005700 (0x2C B) has 0 refs to 0x40005728."
    ),
    ign_bank_note=(
        "Thresholds (thr[0]=3, thr[1]=3) @0x3DB50: gears 1-2 select bank_lo (slots 0..3) and "
        "gears 3-6 select bank_hi (slots 8..11); bank_lo differs from bank_mid/bank_hi in stock "
        "(bank_mid == bank_hi)."
    ),
    code_words=(
        (0x00000, RCHW_WORD),   # RCHW boot header
        (0x00004, ENTRY_WORD),  # reset entry 0x1558
        (0x01B6A, 0x780002E9),  # e_bl 0x01e52 (boot checksum)
        (0x01B82, 0x780067E3),  # e_bl 0x08364 (app entry)
        (0x01EF6, 0x318C7F72),  # e_lbz r12, 0x7f72(r12) (boot bypass)
        (0x01F00, 0x70780300),  # e_li r3, 0xc300
        (0x08384, 0x78030723),  # e_bl 0x38aa6 (app startup checksum)
        (0x1A9B8, 0x58A59280),  # e_lhz r5, -0x6d80(r5) -> rev_limit_main resume @0x39280
        (0x1A9BC, 0x58C69282),  # e_lhz r6, -0x6d7e(r6) -> rev_limit_main cut @0x39282
        (0x1EC5A, 0x1C639EA4),  # e_add16i r3, r3, -0x615c -> rpm_35 @0x39ea4
        (0x1EC80, 0x1C639E3C),  # e_add16i r3, r3, -0x61c4 -> tps_25 @0x39e3c
        (0x1ECB8, 0x1C639E70),  # e_add16i r3, r3, -0x6190 -> map_25 @0x39e70
        (0x1ED42, 0x1D479E1C),  # e_add16i r10, r7, -0x61e4 -> fuel_ptr @0x39e1c
        (0x2079E, 0x581FD850),  # e_lhz r0, -0x27b0(r31) -> rev_limit_ign_offset @0x3d850
        (0x21346, 0x1C63DB84),  # e_add16i r3, r3, -0x247c -> ign_fallback @0x3db84
        (0x21382, 0x1C63DBCC),  # e_add16i r3, r3, -0x2434 -> ign_neutral @0x3dbcc
        (0x213B0, 0x3129DB50),  # e_lbz r9, -0x24b0(r9) -> ign_thr[0] @0x3db50
        (0x2162E, 0x1C08DB54),  # e_add16i r0, r8, -0x24ac -> ign_ptr @0x3db54
        (0x2185C, 0x1CC934D4),  # e_add16i r6, r9, 0x34d4 -> ign_ceiling_ptr @0x434d4
        (0x38B3E, 0x318C58C4),  # e_lbz r12, 0x58c4(r12) (app bypass @0x158c4)
        (0x38B48, 0x70780300),  # e_li r3, 0xc300
        (0x38C0C, 0x188CAA08),  # e_cmpli r12, 0x80000 (periodic wrap)
    ),
    ptr_tables=(
        PtrTableSpec("fuel_ptr", 0x39E1C, _stride_ptrs(0x39EEC, 8, MAP_2D_STRIDE)),
        PtrTableSpec("ign_ptr", 0x3DB54, _stride_ptrs(0x3E2A4, 12, MAP_2D_STRIDE)),
        PtrTableSpec("ign_ceiling_ptr", 0x434D4, _stride_ptrs(0x43510, 6, MAP_1D_STRIDE)),
    ),
    axes=(
        AxisSpec("tps_25", 0x39E3C, COLS, 2, "raw"),
        AxisSpec("map_25", 0x39E70, COLS, 2, "raw"),
        AxisSpec("rpm_35", 0x39EA4, ROWS, 2, "RPM"),
    ),
    maps=_build_layout_tables(
        fuel_base=0x39EEC,
        ign_fb_addr=0x3DB84,
        ign_nt_addr=0x3DBCC,
        ign_base=0x3E2A4,
        ceil_base=0x43510,
        rev_main_addr=0x39280,
        rev_ign_off_addr=0x3D850,
        clamp_note=(
            "runtime output clamped <= 1024 @0x37F12 (stock holds up to 1030 in 5 closed-TPS "
            "high-RPM cells/cyl); u16be, 0x0000 trailing pad untouched."
        ),
        neutral_flag_ram="0x40000838",
        ceil_note=(
            "stock exit offsets [1024]*6 @0x434EC; all 6 gear curves are identical in stock "
            "(144..494); u16be, 0x0000 pad untouched."
        ),
        rpm_max_label=12000,
    ),
)

_REV_MKN_512 = CodeRevision(
    code_rev="mkn_512",
    mcu="Freescale/ST MPC560x/SPC560x PowerPC VLE (512 KiB flash, 32 KiB SRAM, big-endian)",
    flash_size=FLASH_SIZE_512,
    sw_id_offset=0x59B8C,
    boot_bypass_offset=0x07F86,
    boot_pad_offset=0x07F87,
    app_bypass_offset=0x15968,
    mikrth_offset=0x15B80,
    ecm_id_offset=0x1596C,
    ign_thresh_offset=0x47C6C,
    ign_ceiling_offsets_addr=0x4D608,
    ign_ceiling_offsets_expected=(1024, 1024, 1024, 1024, 1024, 1024),
    ign_clamp_fn="0x415AE",
    csum_loop_note=(
        "Independent read-only boot sum @0x01E52 [0x00000,0x08000)==0 (bypass @0x07F86 != 0), "
        "startup app sum @0x42142 [0x08000,0x80000)==0 (15x0x8000, bypass bit 7 @0x15968), "
        "periodic sum (0x200/tick wrap 0x80000 @0x422A8; diag-gated u16 sum/u8 XOR never fault), "
        "fault 0xC300 @0x01F86; checksum byte @0x7FFF8 (tail-end-8-ff); boot copy "
        "0x7FFD0->0x40005700 (0x2C B) has 0 refs to 0x40005728."
    ),
    ign_bank_note=(
        "Thresholds (thr[0]=7, thr[1]=7) @0x47C6C: gears 1-6 select bank_lo (slots 0..3); "
        "all 3 banks are byte-identical in stock (cyls 1..4 differ)."
    ),
    code_words=(
        (0x00000, RCHW_WORD),   # RCHW boot header
        (0x00004, ENTRY_WORD),  # reset entry 0x1558
        (0x01B6A, 0x780002E9),  # e_bl 0x01e52 (boot checksum)
        (0x01B82, 0x780067E3),  # e_bl 0x08364 (app entry)
        (0x01EF6, 0x318C7F86),  # e_lbz r12, 0x7f86(r12) (boot bypass)
        (0x01F00, 0x70780300),  # e_li r3, 0xc300
        (0x08384, 0x78039DBF),  # e_bl 0x42142 (app startup checksum)
        (0x1AF00, 0x58A52A24),  # e_lhz r5, 0x2a24(r5) -> rev_limit_main resume @0x42a24
        (0x1AF04, 0x58C62A26),  # e_lhz r6, 0x2a26(r6) -> rev_limit_main cut @0x42a26
        (0x201DC, 0x1C633DF8),  # e_add16i r3, r3, 0x3df8 -> rpm_35 @0x43df8
        (0x20202, 0x1C633D90),  # e_add16i r3, r3, 0x3d90 -> tps_25 @0x43d90
        (0x2023A, 0x1C633DC4),  # e_add16i r3, r3, 0x3dc4 -> map_25 @0x43dc4
        (0x202C4, 0x1D473D70),  # e_add16i r10, r7, 0x3d70 -> fuel_ptr @0x43d70
        (0x22E2A, 0x581F7964),  # e_lhz r0, 0x7964(r31) -> rev_limit_ign_offset @0x47964
        (0x23B04, 0x1C637CA0),  # e_add16i r3, r3, 0x7ca0 -> ign_fallback @0x47ca0
        (0x23B40, 0x1C637CE8),  # e_add16i r3, r3, 0x7ce8 -> ign_neutral @0x47ce8
        (0x23B6E, 0x31087C6C),  # e_lbz r8, 0x7c6c(r8) -> ign_thr[0] @0x47c6c
        (0x23DEE, 0x1D2C7C70),  # e_add16i r9, r12, 0x7c70 -> ign_ptr @0x47c70
        (0x2401C, 0x1CC9D5F0),  # e_add16i r6, r9, -0x2a10 -> ign_ceiling_ptr @0x4d5f0
        (0x421DA, 0x318C5968),  # e_lbz r12, 0x5968(r12) (app bypass @0x15968)
        (0x421E4, 0x70780300),  # e_li r3, 0xc300
        (0x422A8, 0x188CAA08),  # e_cmpli r12, 0x80000 (periodic wrap)
    ),
    ptr_tables=(
        PtrTableSpec("fuel_ptr", 0x43D70, _stride_ptrs(0x43E40, 8, MAP_2D_STRIDE)),
        PtrTableSpec("ign_ptr", 0x47C70, _stride_ptrs(0x483C0, 12, MAP_2D_STRIDE)),
        PtrTableSpec("ign_ceiling_ptr", 0x4D5F0, _stride_ptrs(0x4D62C, 6, MAP_1D_STRIDE)),
    ),
    axes=(
        AxisSpec("tps_25", 0x43D90, COLS, 2, "raw"),
        AxisSpec("map_25", 0x43DC4, COLS, 2, "raw"),
        AxisSpec("rpm_35", 0x43DF8, ROWS, 2, "RPM"),
    ),
    maps=_build_layout_tables(
        fuel_base=0x43E40,
        ign_fb_addr=0x47CA0,
        ign_nt_addr=0x47CE8,
        ign_base=0x483C0,
        ceil_base=0x4D62C,
        rev_main_addr=0x42A24,
        rev_ign_off_addr=0x47964,
        clamp_note=(
            "runtime output clamped <= 1024 @0x415AE (stock max 882); "
            "u16be, 0x0000 trailing pad untouched."
        ),
        neutral_flag_ram="0x4000093C",
        ceil_note=(
            "stock exit offsets [1024]*6 @0x4D608; all 6 gear curves are identical in stock "
            "(108..497); u16be, 0x0000 pad untouched."
        ),
        rpm_max_label=13000,
    ),
)

REVISIONS: tuple[CodeRevision, ...] = (_REV_MJE_256, _REV_MJE_512, _REV_MKN_512)
_REVS_BY_SIZE: dict[int, tuple[CodeRevision, ...]] = {
    FLASH_SIZE_256: (_REV_MJE_256,),
    FLASH_SIZE_512: (_REV_MJE_512, _REV_MKN_512),
}


def _prof(
    *,
    part_number: str,
    sw_id: str,
    ecm_id: str,
    chassis: str,
    model: str,
    years: str,
    region: str,
    source_repo: str,
    revision: CodeRevision,
    ign_thresh_expected: tuple[int, int],
    reference_sha256: str,
    reference_md5: str,
) -> CalibrationProfile:
    sw_raw = sw_id.encode("ascii") + b"\x00"
    assert len(sw_raw) == 8
    return CalibrationProfile(
        ecu_id=part_number,
        part_number=part_number,
        sw_id=sw_id,
        sw_id_raw=sw_raw,
        ecm_id=ecm_id,
        ecm_id_raw=bytes.fromhex(ecm_id),
        chassis=chassis,
        model=model,
        years=years,
        region=region,
        source_repo=source_repo,
        revision=revision,
        ign_thresh_expected=ign_thresh_expected,
        reference_sha256=reference_sha256,
        reference_md5=reference_md5,
        axis_by_name={ax.name: ax for ax in revision.axes},
        map_by_name={m.name: m for m in revision.maps},
    )


PROFILES: tuple[CalibrationProfile, ...] = (
    _prof(
        part_number="38770-MJE-D41",
        sw_id="MJEA204",
        ecm_id="01019C0101",
        chassis="RC75",
        model="CB650F",
        years="2014-2016",
        region="Market 01 (EU/ED, full power)",
        source_repo="HondaECU@db0a6cb8 (GPL-3.0) + ApexECUVault@9fb8f2f5 (MIT)",
        revision=_REV_MJE_256,
        ign_thresh_expected=(1, 1),
        reference_sha256="a7d07bb3c1a6b695c12174aaad33c436eada0cc8b91195af9736809dd04151e4",
        reference_md5="84cf7c724b83757fbd3fb12be6b7faae",
    ),
    _prof(
        part_number="38770-MJE-G12",
        sw_id="MJEA204",
        ecm_id="01014E1201",
        chassis="RC74",
        model="CBR650F",
        years="2014-2016",
        region="Market 12 (EU reduced-fuel 35 kW variant; fuel peaks 6502-6797)",
        source_repo="HondaECU@db0a6cb8 (GPL-3.0) + ApexECUVault@9fb8f2f5 (MIT)",
        revision=_REV_MJE_256,
        ign_thresh_expected=(1, 1),
        reference_sha256="1b732639027982bd90f28a1b1b43368ffbabc033328656ca468e0b9b7e4f2dc8",
        reference_md5="134539e2a7a9431f9da839c867813927",
    ),
    _prof(
        part_number="38770-MJE-G52",
        sw_id="MJEA204",
        ecm_id="01019C1201",
        chassis="RC75",
        model="CB650F",
        years="2014-2016",
        region="Market 12 (EU reduced-fuel 35 kW variant; fuel peaks 6502-6797)",
        source_repo="ApexECUVault@9fb8f2f5 (MIT)",
        revision=_REV_MJE_256,
        ign_thresh_expected=(1, 1),
        reference_sha256="93457c1dfd0a78aa14a04c009f5481adbc252e972edd9f86517851a24e563282",
        reference_md5="5344ca8a3b30e0e4fc133a43aaebf86a",
    ),
    _prof(
        part_number="38770-MJE-T15",
        sw_id="MJEA204",
        ecm_id="01014E0D03",
        chassis="RC74",
        model="CBR650F",
        years="2014-2016",
        region="Market 0D (TH)",
        source_repo="HondaECU@db0a6cb8 (GPL-3.0) + ApexECUVault@9fb8f2f5 (MIT)",
        revision=_REV_MJE_256,
        ign_thresh_expected=(1, 1),
        reference_sha256="fc28d99beb02f8eb8b3501efa5be7d4cf44642fcdd0fff489991aeaace7c2f2a",
        reference_md5="b8b7ea9f06c042b114f7b1416ae33491",
    ),
    _prof(
        part_number="38770-MJE-T52",
        sw_id="MJEA204",
        ecm_id="01019C0D02",
        chassis="RC75",
        model="CB650F",
        years="2014-2016",
        region="Market 0D (TH)",
        source_repo="ApexECUVault@9fb8f2f5 (MIT)",
        revision=_REV_MJE_256,
        ign_thresh_expected=(1, 1),
        reference_sha256="5112efa4cc964cbdb11b08e1a9fada0839588596e4d107c9aa1b8eb1d710b92a",
        reference_md5="98f800be75979405097f194065fa29e3",
    ),
    _prof(
        part_number="38770-MJE-TB1",
        sw_id="MJEL107",
        ecm_id="01027D0D01",
        chassis="RC74/RC75",
        model="CBR650F / CB650F",
        years="2017-2018",
        region="Market 0D (TH)",
        source_repo="ApexECUVault@9fb8f2f5 (MIT)",
        revision=_REV_MJE_512,
        ign_thresh_expected=(3, 3),
        reference_sha256="f65dd46814ed182b09936a67df60301fcc0e2af360efc82eb7a795424fb7651b",
        reference_md5="36cd9fd8f1fb3fe63e9912efc0c7d014",
    ),
    _prof(
        part_number="38770-MKN-T11",
        sw_id="MKNA20B",
        ecm_id="01031A0D01",
        chassis="RH01/RH02",
        model="CBR650R / CB650R",
        years="2019-2020",
        region="Market 0D (TH)",
        source_repo="ApexECUVault@9fb8f2f5 (MIT)",
        revision=_REV_MKN_512,
        ign_thresh_expected=(7, 7),
        reference_sha256="39a0c29c6e4e87416b8dbce7e05c737a8de48adeb1fc7b8208e24fab01785be4",
        reference_md5="5b334c438531a34622ac7d2635d96e33",
    ),
)

_REV_BY_SW: dict[tuple[int, bytes], CodeRevision] = {
    (p.revision.flash_size, p.sw_id_raw): p.revision for p in PROFILES
}
_BY_KEY: dict[tuple[int, bytes, bytes], CalibrationProfile] = {
    (p.revision.flash_size, p.sw_id_raw, p.ecm_id_raw): p for p in PROFILES
}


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
        code_rev=code_rev,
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


def _match_revision(data: bytes) -> tuple[CodeRevision | None, bytes]:
    size = len(data)
    last_sw = b""
    for cand in _REVS_BY_SIZE.get(size, ()):
        sw_raw = data[cand.sw_id_offset : cand.sw_id_offset + 8]
        last_sw = sw_raw
        if _REV_BY_SW.get((size, sw_raw)) is cand:
            return cand, sw_raw
    return None, last_sw


def verify_image(raw: bytes | bytearray | memoryview) -> VerificationReport:
    """Verify a 256/512 KiB Honda Keihin CB650/CBR650 MPC560x VLE image."""
    data = bytes(raw)
    size = len(data)
    sha256 = hashlib.sha256(data).hexdigest()

    if size not in SUPPORTED_SIZES:
        return _fail_early(
            size,
            sha256,
            f"expected {FLASH_SIZE_256} (256 KiB) or {FLASH_SIZE_512} (512 KiB) bytes, got {size}",
        )

    boot_sum = sum(data[:BOOT_END]) & 0xFF
    app_sum = sum(data[BOOT_END:]) & 0xFF
    full_sum = (boot_sum + app_sum) & 0xFF
    cs_off = size - CHECKSUM_REL
    stored = data[cs_off]

    rev, sw_raw = _match_revision(data)
    sw_text = sw_raw.rstrip(b"\x00 ").decode("ascii", errors="replace")
    if rev is None:
        return _fail_early(
            size,
            sha256,
            f"unsupported CB650/CBR650 SW ID for {size}-byte image ({sw_raw!r})",
            sw_id=sw_text,
            checksum_offset=cs_off,
            stored=stored,
            boot_sum=boot_sum,
            app_sum=app_sum,
            full_sum=full_sum,
        )

    early_kw: dict[str, Any] = {
        "sw_id": sw_text,
        "code_rev": rev.code_rev,
        "checksum_offset": cs_off,
        "stored": stored,
        "boot_sum": boot_sum,
        "app_sum": app_sum,
        "full_sum": full_sum,
    }

    footer_off = rev.footer_offset
    if data[footer_off : footer_off + len(TAIL_FOOTER)] != TAIL_FOOTER:
        return _fail_early(
            size,
            sha256,
            f"missing 18-byte MPC560x tail footer at 0x{footer_off:05X}",
            **early_kw,
        )
    if data[footer_off + len(TAIL_FOOTER) : cs_off] != b"\xff" * TAIL_FOOTER_PAD_LEN:
        return _fail_early(
            size,
            sha256,
            f"missing {TAIL_FOOTER_PAD_LEN}-byte 0xFF pad at "
            f"0x{footer_off + len(TAIL_FOOTER):05X}..0x{cs_off:05X}",
            **early_kw,
        )
    if data[cs_off + 1 : size] != TAIL_SUFFIX:
        return _fail_early(
            size,
            sha256,
            f"tail suffix at 0x{cs_off + 1:05X} does not match {CHECKSUM_LAYOUT}",
            **early_kw,
        )

    ecm_raw = data[rev.ecm_id_offset : rev.ecm_id_offset + 5]
    ecm_hex = ecm_raw.hex().upper()
    early_kw["ecm_id"] = ecm_hex

    prof = _BY_KEY.get((size, sw_raw, ecm_raw))
    if prof is None:
        return _fail_early(
            size,
            sha256,
            f"unsupported CB650/CBR650 ECMID {ecm_hex} at 0x{rev.ecm_id_offset:05X} "
            f"for SW {sw_text!r}",
            **early_kw,
        )

    errors: list[str] = []

    if data[rev.mikrth_offset : rev.mikrth_offset + 6] != MIKRTH_MARKER:
        errors.append(f"missing MIKRTH marker at 0x{rev.mikrth_offset:05X}")
    if data[rev.ecm_id_offset + 5 : rev.ecm_id_offset + 12] != ECMID_SUFFIX:
        errors.append(f"unexpected ECMID suffix at 0x{rev.ecm_id_offset + 5:05X}")

    pre_sw = data[rev.sw_id_offset - 8 : rev.sw_id_offset]
    if pre_sw != PRE_SW_ZEROS:
        errors.append(f"expected 8 zero bytes before SW ID at 0x{rev.sw_id_offset - 8:05X}")

    post_sw_start = rev.sw_id_offset + 8
    post_sw_len = footer_off - post_sw_start
    if data[post_sw_start:footer_off] != b"\xff" * post_sw_len:
        errors.append(
            f"non-0xFF byte in erased tail gap 0x{post_sw_start:05X}..0x{footer_off:05X}"
        )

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

    got_thr = (data[rev.ign_thresh_offset], data[rev.ign_thresh_offset + 1])
    if got_thr != prof.ign_thresh_expected:
        errors.append(
            f"ign bank thresholds {list(got_thr)} at 0x{rev.ign_thresh_offset:05X} "
            f"!= {list(prof.ign_thresh_expected)}"
        )

    got_coffs = struct.unpack_from(">6H", data, rev.ign_ceiling_offsets_addr)
    if got_coffs != rev.ign_ceiling_offsets_expected:
        errors.append(
            f"ign ceiling offsets {list(got_coffs)} at 0x{rev.ign_ceiling_offsets_addr:05X} "
            f"!= {list(rev.ign_ceiling_offsets_expected)}"
        )

    for ax in rev.axes:
        vals = _read_axis(data, ax)
        if not all(vals[i] < vals[i + 1] for i in range(ax.count - 1)):
            errors.append(f"axis {ax.name!r} at 0x{ax.address:05X} is not strictly increasing")
        pad_off = ax.address + ax.count * ax.elem_bytes
        if data[pad_off : pad_off + 2] != b"\x00\x00":
            errors.append(f"axis {ax.name!r} trailing pad at 0x{pad_off:05X} != 0x0000")

    for spec in rev.maps:
        if spec.has_trailing_pad:
            pad_off = spec.z_address + spec.byte_size
            if data[pad_off : pad_off + 2] != b"\x00\x00":
                errors.append(f"map {spec.name!r} trailing pad at 0x{pad_off:05X} != 0x0000")

    layout_ok = not errors

    boot_bypass_val = data[rev.boot_bypass_offset]
    app_bypass_val = data[rev.app_bypass_offset]
    boot_bypass_ok = boot_bypass_val == 0x00
    app_bypass_ok = (app_bypass_val & APP_BYPASS_BIT_MASK) == 0
    if not boot_bypass_ok:
        errors.append(
            f"boot checksum bypass byte is non-zero at 0x{rev.boot_bypass_offset:05X} "
            f"(0x{boot_bypass_val:02X}); refusing image"
        )
    if not app_bypass_ok:
        errors.append(
            f"app checksum bypass bit 7 is set at 0x{rev.app_bypass_offset:05X} "
            f"(0x{app_bypass_val:02X}); refusing image"
        )
    bypass_ok = boot_bypass_ok and app_bypass_ok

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
        code_rev=rev.code_rev,
        checksum_offset=cs_off,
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


def _read_u16(buf: bytes | bytearray, off: int) -> int:
    return (buf[off] << 8) | buf[off + 1]


def _max_raw_for(spec: MapSpec) -> int:
    if spec.category in SCALE_CATEGORIES:
        return FUEL_U16_MAX_RAW
    if spec.category == "ign":
        return IGN_2D_MAX_RAW
    if spec.category in ("ign_fallback", "ign_ceiling"):
        return IGN_1D_MAX_RAW
    return 0xFFFF


def _summarize_map(
    data: bytes,
    prof: CalibrationProfile,
    spec: MapSpec,
    *,
    include_grid: bool = False,
) -> dict[str, Any]:
    vals = struct.unpack_from(f">{spec.cells}H", data, spec.z_address)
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
    if spec.category == "ign":
        entry["runtime_clamp_max"] = IGN_RUNTIME_CLAMP_RAW
        entry["cells_above_runtime_clamp"] = sum(1 for v in vals if v > IGN_RUNTIME_CLAMP_RAW)
    elif spec.category == "rev_limit_pair":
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
    """Read-only inspection of a verified Honda Keihin CB650/CBR650 image."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaKeihinCb650Error(
            rep.blocked_reason or "cannot inspect unverified CB650/CBR650 image"
        )
    prof = rep.profile
    rev = prof.revision
    if map_name is not None and map_name not in prof.map_by_name:
        raise HondaKeihinCb650Error(f"unknown map {map_name!r} for {prof.ecu_id}")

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
        "flash_size": rev.flash_size,
        "chassis": prof.chassis,
        "model": prof.model,
        "years": prof.years,
        "mcu": rev.mcu,
        "region": prof.region,
        "source_repo": prof.source_repo,
        "boot_end": f"0x{BOOT_END:05X}",
        "boot_bypass_offset": f"0x{rev.boot_bypass_offset:05X}",
        "app_bypass_offset": f"0x{rev.app_bypass_offset:05X}",
        "mikrth_offset": f"0x{rev.mikrth_offset:05X}",
        "ign_bank_thresholds_offset": f"0x{rev.ign_thresh_offset:05X}",
        "ign_bank_thresholds": list(prof.ign_thresh_expected),
        "ign_bank_note": rev.ign_bank_note,
        "ign_ceiling_offsets_addr": f"0x{rev.ign_ceiling_offsets_addr:05X}",
        "ign_ceiling_offsets": list(rev.ign_ceiling_offsets_expected),
        "ign_clamp_fn": rev.ign_clamp_fn,
        "ign_runtime_clamp_max": IGN_RUNTIME_CLAMP_RAW,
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
        raise HondaKeihinCb650Error(f"{label} must be an integer")
    return val


def _require_num(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise HondaKeihinCb650Error(f"{label} must be a finite number")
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
        raise HondaKeihinCb650Error("edits must be a JSON list")
    data = bytes(raw)
    src_sha = hashlib.sha256(data).hexdigest()
    if expected_source_sha256 is not None:
        if not isinstance(expected_source_sha256, str) or src_sha != expected_source_sha256.strip():
            raise HondaKeihinCb650Error(
                f"source SHA-256 mismatch: expected {expected_source_sha256!r}, got {src_sha}"
            )

    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok or not rep.repairable:
        raise HondaKeihinCb650Error(rep.blocked_reason or "image cannot be verified or edited")
    if not rep.checksum_ok and not allow_checksum_repair:
        raise HondaKeihinCb650Error(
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
        if off < BOOT_END or off + length > rev.sw_id_offset - 8:
            raise HondaKeihinCb650Error(
                f"refusing to write outside editable calibration region at 0x{off:05X}"
            )
        span = set(range(off, off + length))
        if span & touched:
            raise HondaKeihinCb650Error(f"overlapping edit touching {label} at 0x{off:05X}")
        touched.update(span)

    for idx, ed in enumerate(edits):
        if not isinstance(ed, dict):
            raise HondaKeihinCb650Error(f"edit[{idx}] must be a JSON object")
        kind = ed.get("kind")
        mname = ed.get("map")
        if not isinstance(mname, str) or mname not in by_name:
            raise HondaKeihinCb650Error(f"edit[{idx}] unknown map {mname!r} for {prof.ecu_id}")
        spec = by_name[mname]

        if kind == "cell":
            extra = set(ed) - {"kind", "map", "row", "col", "raw"}
            if extra:
                raise HondaKeihinCb650Error(f"edit[{idx}] unknown cell fields: {sorted(extra)}")
            if spec.category not in MAP_CATEGORIES:
                raise HondaKeihinCb650Error(
                    f"edit[{idx}] use rev_limit/scalar kind for {spec.category!r}"
                )
            row = _require_int(ed.get("row"), f"edit[{idx}].row")
            col = _require_int(ed.get("col"), f"edit[{idx}].col")
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            if not (0 <= row < spec.rows and 0 <= col < spec.cols):
                raise HondaKeihinCb650Error(
                    f"edit[{idx}] ({row},{col}) outside {spec.rows}x{spec.cols}"
                )
            off = spec.z_address + (row * spec.cols + col) * 2
            old_raw = _read_u16(out, off)
            hi = _max_raw_for(spec)
            if not (0 <= new_raw <= hi):
                raise HondaKeihinCb650Error(f"edit[{idx}].raw {new_raw} outside 0..{hi}")
            if spec.category in OFFSET_CATEGORIES:
                if abs(new_raw - old_raw) > IGN_DELTA_MAX:
                    raise HondaKeihinCb650Error(
                        f"edit[{idx}] ignition delta {new_raw - old_raw:+d} "
                        f"exceeds +-{IGN_DELTA_MAX}"
                    )
            else:
                margin = max(
                    int(math.ceil(abs(old_raw) * SCALE_PCT_MAX / 100.0)),
                    CELL_SMALL_ABS_MARGIN,
                )
                if abs(new_raw - old_raw) > margin:
                    raise HondaKeihinCb650Error(
                        f"edit[{idx}] delta {new_raw - old_raw:+d} exceeds +-{margin} "
                        f"(+-{SCALE_PCT_MAX:.0f}% / min +-{CELL_SMALL_ABS_MARGIN})"
                    )
            _claim(off, 2, f"{spec.name}[{row},{col}]")
            if new_raw != old_raw:
                struct.pack_into(">H", out, off, new_raw)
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
                raise HondaKeihinCb650Error(f"edit[{idx}] unknown scale fields: {sorted(extra)}")
            if spec.category not in SCALE_CATEGORIES:
                raise HondaKeihinCb650Error(
                    f"edit[{idx}] kind='scale' is not allowed on {spec.category!r} maps"
                )
            pct = _require_num(ed.get("pct"), f"edit[{idx}].pct")
            if not (-SCALE_PCT_MAX <= pct <= SCALE_PCT_MAX):
                raise HondaKeihinCb650Error(
                    f"edit[{idx}].pct {pct} outside +-{SCALE_PCT_MAX:.0f}%"
                )
            _claim(spec.z_address, spec.byte_size, spec.name)
            factor = 1.0 + pct / 100.0
            delta_cnt = 0
            for i in range(spec.cells):
                off = spec.z_address + i * 2
                old_raw = _read_u16(out, off)
                new_raw = max(0, min(FUEL_U16_MAX_RAW, _round_half_away(old_raw * factor)))
                if new_raw != old_raw:
                    struct.pack_into(">H", out, off, new_raw)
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
                raise HondaKeihinCb650Error(f"edit[{idx}] unknown offset fields: {sorted(extra)}")
            if spec.category not in OFFSET_CATEGORIES:
                raise HondaKeihinCb650Error(
                    f"edit[{idx}] kind='offset' is allowed on ignition maps only"
                )
            delta = _require_int(ed.get("delta_raw"), f"edit[{idx}].delta_raw")
            if not (-IGN_DELTA_MAX <= delta <= IGN_DELTA_MAX):
                raise HondaKeihinCb650Error(
                    f"edit[{idx}].delta_raw {delta} exceeds +-{IGN_DELTA_MAX}"
                )
            hi = _max_raw_for(spec)
            _claim(spec.z_address, spec.byte_size, spec.name)
            delta_cnt = 0
            for i in range(spec.cells):
                off = spec.z_address + i * 2
                old_raw = _read_u16(out, off)
                new_raw = max(0, min(hi, old_raw + delta))
                if new_raw != old_raw:
                    struct.pack_into(">H", out, off, new_raw)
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
                raise HondaKeihinCb650Error(
                    f"edit[{idx}] unknown rev_limit fields: {sorted(extra)}"
                )
            if spec.category != "rev_limit_pair":
                raise HondaKeihinCb650Error(
                    f"edit[{idx}] kind='rev_limit' requires a rev-limit pair, got {spec.name!r}"
                )
            resume = _require_int(ed.get("resume_rpm"), f"edit[{idx}].resume_rpm")
            cut = _require_int(ed.get("cut_rpm"), f"edit[{idx}].cut_rpm")
            old_res, old_cut = struct.unpack_from(">HH", out, spec.z_address)
            if not (REV_MAIN_MIN_RPM <= resume <= REV_MAIN_MAX_RPM):
                raise HondaKeihinCb650Error(
                    f"edit[{idx}].resume_rpm {resume} outside "
                    f"{REV_MAIN_MIN_RPM}..{REV_MAIN_MAX_RPM}"
                )
            if not (REV_MAIN_MIN_RPM <= cut <= REV_MAIN_MAX_RPM):
                raise HondaKeihinCb650Error(
                    f"edit[{idx}].cut_rpm {cut} outside {REV_MAIN_MIN_RPM}..{REV_MAIN_MAX_RPM}"
                )
            if cut - resume < REV_MAIN_MIN_HYST_RPM:
                raise HondaKeihinCb650Error(
                    f"edit[{idx}] cut_rpm - resume_rpm must be >= {REV_MAIN_MIN_HYST_RPM}"
                )
            if (
                abs(resume - old_res) > REV_MAIN_DELTA_MAX_RPM
                or abs(cut - old_cut) > REV_MAIN_DELTA_MAX_RPM
            ):
                raise HondaKeihinCb650Error(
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
                "kind": "rev_limit",
                "map": spec.name,
                "before": [old_res, old_cut],
                "after": [resume, cut],
            })

        elif kind == "scalar":
            extra = set(ed) - {"kind", "map", "raw"}
            if extra:
                raise HondaKeihinCb650Error(f"edit[{idx}] unknown scalar fields: {sorted(extra)}")
            if spec.category not in SCALAR_CATEGORIES:
                raise HondaKeihinCb650Error(
                    f"edit[{idx}] kind='scalar' is only for scalar limiter entries"
                )
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            old_raw = _read_u16(out, spec.z_address)
            if not (REV_IGN_OFFSET_MIN_RPM <= new_raw <= REV_IGN_OFFSET_MAX_RPM):
                raise HondaKeihinCb650Error(
                    f"edit[{idx}].raw {new_raw} outside "
                    f"{REV_IGN_OFFSET_MIN_RPM}..{REV_IGN_OFFSET_MAX_RPM}"
                )
            if abs(new_raw - old_raw) > REV_IGN_OFFSET_DELTA_MAX_RPM:
                raise HondaKeihinCb650Error(
                    f"edit[{idx}] scalar step exceeds +-{REV_IGN_OFFSET_DELTA_MAX_RPM} "
                    f"(current {old_raw})"
                )
            _claim(spec.z_address, 2, spec.name)
            if new_raw != old_raw:
                struct.pack_into(">H", out, spec.z_address, new_raw)
                changed_cells += 1
            applied.append({
                "kind": "scalar",
                "map": spec.name,
                "before": old_raw,
                "after": new_raw,
            })

        else:
            raise HondaKeihinCb650Error(
                f"edit[{idx}] unsupported kind {kind!r}; expected "
                "'cell', 'scale', 'offset', 'rev_limit', or 'scalar'"
            )

    repaired = _cs.repair_honda_keihin(bytes(out))
    if repaired[:BOOT_END] != data[:BOOT_END]:
        raise HondaKeihinCb650Error("internal guard: bootloader region changed")
    if repaired[rev.app_bypass_offset] != data[rev.app_bypass_offset]:
        raise HondaKeihinCb650Error("internal guard: app bypass flag byte changed")
    if (
        repaired[rev.ecm_id_offset : rev.ecm_id_offset + 5]
        != data[rev.ecm_id_offset : rev.ecm_id_offset + 5]
    ):
        raise HondaKeihinCb650Error("internal guard: ECMID bytes changed")
    allowed = touched | {cs_off}
    changed_bytes = 0
    for i in range(rev.flash_size):
        if repaired[i] != data[i]:
            if i not in allowed:
                raise HondaKeihinCb650Error(
                    f"internal guard: unexpected byte change at 0x{i:05X}"
                )
            changed_bytes += 1

    post = verify_image(repaired)
    if not post.ok:
        raise HondaKeihinCb650Error(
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
        flash_size=rev.flash_size,
        checksum_offset=cs_off,
        checksum_layout=CHECKSUM_LAYOUT,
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
    """Export a clean-room TunerPro 1.60 XDF for a verified CB650/CBR650 image."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaKeihinCb650Error(
            rep.blocked_reason or "cannot export XDF for unverified image"
        )
    prof = rep.profile
    rev = prof.revision
    ax_map = prof.axis_by_name
    size_kib = rev.flash_size // 1024
    def_title = (
        title
        or f"{prof.model} ({prof.part_number}) — {prof.sw_id} / ECMID {prof.ecm_id} "
        f"({rev.code_rev})"
    )
    desc = f"{rev.mcu}; {rev.csum_loop_note} Offline only (hardware_tested=false)."
    lines = [
        "<!-- Clean-room GuzziOnBoard export; addresses verified against MPC560x VLE code. -->",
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
            f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{rev.flash_size:X}" '
            f'regionflags="0x0" name="Flash" desc="MPC560x/SPC560x {size_kib} KiB flash" />'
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
                    'mmedelementsizebits="16" mmedtypeflags="0x00" '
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
                f'mmedelementsizebits="16" mmedcolcount="{spec.cols}" '
                'mmedtypeflags="0x00" mmedmajorstridebits="16" mmedminorstridebits="0" />'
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
                f'mmedelementsizebits="16" mmedrowcount="{spec.rows}" '
                'mmedtypeflags="0x00" mmedmajorstridebits="16" mmedminorstridebits="0" />'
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
                f'mmedelementsizebits="16" mmedrowcount="{spec.rows}" mmedcolcount="{spec.cols}" '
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
        f"Honda Keihin CB650/CBR650: {p['part_number']} ({p['sw_id']} @{p['sw_id_offset']}, "
        f"ECMID {p['ecm_id']}, {p['code_rev']}, {p['flash_size'] // 1024} KiB) — {p['model']}",
        f"  MCU:      {p['mcu']}",
        f"  Region:   {p['region']} ({p['years']}) [{p['source_repo']}]",
        f"  SHA-256:  {v['sha256']} "
        f"({'matches stock pin' if p['matches_reference_sha256'] else 'differs from stock pin'})",
        f"  Checksum: {v['checksum_layout']} @{v['checksum_offset']} = {v['stored_checksum']} "
        f"(boot_sum={v['boot_sum']}, app_sum={v['app_sum']}, full_sum={v['full_sum']}, "
        f"boot_bypass@{p['boot_bypass_offset']}/app_bypass@{p['app_bypass_offset']}="
        f"{'ok' if v['bypass_ok'] else 'SET'}, ok={v['ok']})",
        f"  Ign thr:  {p['ign_bank_thresholds']} @{p['ign_bank_thresholds_offset']} "
        f"(clamp <= {p['ign_runtime_clamp_max']} @{p['ign_clamp_fn']})",
        f"  Maps:     {len(report['maps'])} entries "
        "(offline only; flash_ready=False, hardware_tested=False)",
    ]
    if v["blocked_reason"]:
        lines.append(f"  Blocked:  {v['blocked_reason']}")
    for m in report["maps"]:
        shape = f"{m['rows']}x{m['cols']}"
        lines.append(
            f"    {m['z_offset']}  {shape:>5s}  u16be  "
            f"{m['name']:<26s}  {m['raw_range'][0]}..{m['raw_range'][1]} {m['z_unit']}"
        )
    return "\n".join(lines)
