"""Clean-room offline verifier, editor, and XDF exporter for Honda Keihin CB500/CBR500.

Covers 9 verified 256 KiB big-endian Freescale/ST MPC560x/SPC560x PowerPC VLE
stock calibrations across three firmware layouts spanning CB500F / CB500X /
CBR500R (``38770-MGZ-*``, 2013–2015/2016) and ``38770-MJW-*`` (2016–2018). No
firmware images are bundled; offline-only (``hardware_tested = False``;
``flash_ready = False``):

* ``mgz`` (2013–2016 PC44/PC45/PC46, 4 IDs; 21 entries):
  ``MGZA401`` (``@0x32D80``; ``38770-MGZ-A03``, ``C02``, ``C03``, ``D02``).
  ``tps_25`` runs ``0..743``, ``map_25`` ``118..594``, ``rpm_35`` ``800..9300``.
  ``rev_limit_main`` is ``8900/9100`` RPM (``@0x2BFA2``), ``rev_limit_neutral``
  is ``8000/8500`` RPM (``@0x2BF7A``, gated on ``gear == 0`` at ``0x400006D3``),
  and ``rev_limit_ign_offset`` is ``500`` RPM (``@0x31F5C`` -> ``9400/9600``
  hard spark cut). Ignition bank thresholds at ``0x2C2E0..0x2C2E1`` are
  ``(4, 1)`` (``bank_lo``/``mid``/``hi`` are byte-identical per cylinder in
  stock). The 6 per-gear 1D ignition ceiling curves at ``0x31C68`` use exit
  offsets ``[6]*6`` (``@0x31C80``); ``MGZ-D02`` carries distinct curves in
  gears 2 and 3 (gears 1/4/5/6 equal), while ``A03``/``C02``/``C03`` are equal
  across all 6 gears.
* ``mjw_r1`` (2016–2018 PC44/PC45/PC46/PC57–PC59 early rev, 3 IDs; 21 entries):
  ``MJWA20B`` (``@0x3F6E0``; ``38770-MJW-D51``, ``D91``, ``T11``). ``tps_25``
  runs ``0..743``, ``map_25`` ``118..594``, ``rpm_35`` ``800..9300``.
  ``rev_limit_main`` is ``8900/9100`` (``@0x35FFA``), ``rev_limit_neutral`` is
  ``8000/8500`` (``@0x35FD2``), and ``rev_limit_ign_offset`` is ``500``
  (``@0x3C154``). Ignition bank thresholds at ``0x36528..0x36529`` are
  ``(1, 1)``; all 3 banks are byte-identical per cylinder in stock. On
  ``MJW-T11``, gears 2 and 3 carry distinct ignition ceiling curves (``181..381``
  on ``D51``/``D91``; ``199..428`` on ``T11``). Note: addresses are shifted by
  ``-0x384`` (fuel) / ``-0x390`` (ign) / ``-0x20`` (ECMID) relative to the
  bundled ``38770-MJW.xdf`` (which matches ``MJWA301`` only).
* ``mjw_r2`` (2017–2018 PC57–PC59 later rev, 2 IDs; 21 entries):
  ``MJWA301`` (``@0x3FA70``; ``38770-MJW-AQ1``, ``DR1``). ``tps_25`` runs
  ``2..822``, ``map_25`` ``118..594``, ``rpm_35`` ``800..9300``.
  ``rev_limit_main`` is ``8900/9100`` (``@0x3638A``), ``rev_limit_neutral`` is
  ``8000/8500`` (``@0x36362``), and ``rev_limit_ign_offset`` is ``500``
  (``@0x3C4E4``). Ignition bank thresholds at ``0x368B8..0x368B9`` are
  ``(1, 1)``; all 3 banks are byte-identical per cylinder in stock and all 6
  per-gear ignition ceilings (``181..381``) are equal in stock.

Although the ROM pointer tables keep Keihin's 4-cylinder template (8 fuel
slots, 12 ignition slots), the CB500 is a parallel twin and the fuel lookup
loop explicitly bounds ``r31 < 2`` (``se_cmpi r31, 2; se_blt`` at ``0x1B1E4``
and ``0x1B22E`` on ``mgz``). Unused cylinder 3/4 slots (``fuel[2,3,6,7]`` and
``ign[2,3,6,7,10,11]``) are kept strictly read-only. Active ignition slots
``[0,1]`` (``bank_lo``), ``[4,5]`` (``bank_mid``), and ``[8,9]`` (``bank_hi``)
are indexed ``ptr_base + bank*0x10 + cyl*4`` and clamped to ``<= 1024`` at
runtime (all 9 stock bins peak at ``996..998``).

All three layouts use a single-byte modulo-256 sum at ``0x3FFF8``
(``tail-end-8-ff``) with an independent read-only 32 KiB bootloader zero-sum
(``[0x00000, 0x08000)``; ``mjw_r1`` and ``mjw_r2`` share a byte-identical
bootloader). Single-byte checksum repair delegates to
:func:`guzzionboard.ecu_image_checksums.repair_honda_keihin` only after
confirming layout, bootloader byte sum == 0, boot bypass byte == 0, and app
bypass bit 7 == 0.

Excludes the bootloader, code/INTC vectors, ROM pointer tables, axes, trailing
``0x0000`` 4-byte alignment pads, dead cylinder 3/4 stub slots, SW ID / 18-byte
``0x3FFD0`` footer / checksum byte, ``MIKRTH`` marker, ECMID, boot/app bypass
bytes (note: ``38770-MJW.xdf``'s ``!!Mystery!!`` table at ``0x18BB0..0x18BB6``
overlaps the ``mjw_r2`` app bypass byte ``0x18BB3``), ignition bank-selector
thresholds, the auxiliary RPM window pair ``(8700/8900`` or ``8400/8600)``
paired with ``1700/1900`` gating RAM ``0x40000190``, the factory-disabled
3-state VSS limiter, unverified ``Idle Trim`` / ``Limiter Trim`` / ``Unk1*``
tables, and all emissions/O2/PAIR/EVAP and immobilizer flags.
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
BOOT_END = 0x08000
RCHW_WORD = 0x005A005A
ENTRY_WORD = 0x00001558
APP_BYPASS_BIT_MASK = 0x80
CHECKSUM_LAYOUT = "tail-end-8-ff"

MIKRTH_MARKER = b"MIKRTH"
ECMID_SUFFIX = b"\x00      "
TAIL_FOOTER = bytes.fromhex("57c3f880e4f720eaf140defd0d08e8f303e8")
TAIL_SUFFIX = b"\xff" * 7
TAIL_FOOTER_OFFSET = 0x3FFD0
TAIL_FOOTER_PAD_LEN = 22  # 0x3FFE2 .. 0x3FFF8
CHECKSUM_OFFSET = 0x3FFF8
PRE_SW_ZEROS = b"\x00" * 8

UPSTREAM_SOURCES = (
    "https://github.com/AlexKovalevich/HondaECU/tree/"
    "db0a6cb8e516aac2406a231380c93e258c722b7c (GPL-3.0; 7 bins: "
    "MGZ-A03/C02/C03/D02, MJW-AQ1/D51/D91; none bundled)",
    "https://github.com/kaivyy/ApexECUVault/tree/"
    "9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b (MIT; all 9 bins: "
    "MGZ-A03/C02/C03/D02, MJW-AQ1/D51/D91/DR1/T11; none bundled)",
)
UPSTREAM_SOURCE = (
    "HondaECU@db0a6cb8 (GPL-3.0, 7 bins) + ApexECUVault@9fb8f2f5 "
    "(MIT, all 9 bins; 7/7 overlap byte-identical); no binaries bundled; "
    "clean-room MPC560x PowerPC VLE disassembly"
)

ROWS = 35
COLS = 25
MAP_2D_BYTES = ROWS * COLS * 2     # 0x6D6 (1750 B)
MAP_2D_STRIDE = 0x6D8              # + 0x0000 4-byte alignment pad
MAP_1D_BYTES = ROWS * 2            # 0x046 (70 B)
MAP_1D_STRIDE = 0x048              # + 0x0000 4-byte alignment pad

# Bounded edit limits (471 cc parallel twin; stock redline 9100 RPM, rpm_35 to 9300)
SCALE_PCT_MAX = 15.0
CELL_SMALL_ABS_MARGIN = 20
FUEL_U16_MAX_RAW = 0xFFFF
# All 9 stock CB500 bins peak at 996..998 (below runtime clamp 1024).
IGN_RUNTIME_CLAMP_RAW = 1024
IGN_MAX_RAW = 1024
IGN_DELTA_MAX = 48

REV_MAIN_MIN_RPM = 5000
REV_MAIN_MAX_RPM = 11500
REV_NEUTRAL_MIN_RPM = 3000
REV_NEUTRAL_MAX_RPM = 11500
REV_PAIR_MIN_HYST_RPM = 50
REV_PAIR_DELTA_MAX_RPM = 1500

REV_IGN_OFFSET_MIN_RPM = 100
REV_IGN_OFFSET_MAX_RPM = 2000
REV_IGN_OFFSET_DELTA_MAX_RPM = 1000

MAP_CATEGORIES = frozenset({"fuel_map", "fuel_tps", "ign", "ign_fallback", "ign_ceiling"})
SCALE_CATEGORIES = frozenset({"fuel_map", "fuel_tps"})
OFFSET_CATEGORIES = frozenset({"ign", "ign_fallback", "ign_ceiling"})
PAIR_CATEGORIES = frozenset({"rev_limit_main", "rev_limit_neutral"})
SCALAR_CATEGORIES = frozenset({"rev_limit_offset"})


class HondaKeihinCb500Error(ValueError):
    """Raised when a CB500/CBR500 image, edit request, or safety invariant fails."""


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
    rev_neutral_addr: int,
    rev_main_addr: int,
    rev_ign_off_addr: int,
    clamp_note: str,
    neutral_flag_ram: str,
    ceil_note: str,
) -> tuple[MapSpec, ...]:
    maps: list[MapSpec] = []
    # Parallel twin: fuel loop bounds r31 < 2; slots 2, 3, 6, 7 are unreachable dead stubs.
    for cyl in (1, 2):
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
                    f"(fuel_ptr slot {cyl - 1}; u16be, 0x0000 trailing pad untouched)."
                ),
                has_trailing_pad=True,
            )
        )
    for cyl in (1, 2):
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
                    f"(fuel_ptr slot {3 + cyl}; u16be, 0x0000 trailing pad untouched)."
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
                "1D RPM fallback ignition curve used when gear == 0 "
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
                f"2D alternate/neutral ignition map selected when gear == 7 or switch flag "
                f"{neutral_flag_ram} != 0 before gear-bank selection; {clamp_note}"
            ),
            has_trailing_pad=True,
        )
    )
    # Active slots are [0,1] (bank_lo), [4,5] (bank_mid), [8,9] (bank_hi); slots 2,3,6,7,10,11
    # are unreachable cylinder 3/4 stubs. Note: bundled 38770-{MGZ,MJW}.xdf transpose (bank, cyl).
    bank_labels = (
        ("lo", 0, "low gear bank (gear < thr[1], ign_ptr slots 0..1)"),
        ("mid", 4, "mid gear bank (thr[1] <= gear < thr[0], ign_ptr slots 4..5)"),
        ("hi", 8, "high gear bank (gear >= thr[0], ign_ptr slots 8..9)"),
    )
    for bname, slot0, bdesc in bank_labels:
        for cyl in (1, 2):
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
                note=f"Gear {gear} 1D RPM ignition advance ceiling curve; {ceil_note}",
                has_trailing_pad=True,
            )
        )
    maps.append(
        MapSpec(
            name="rev_limit_neutral",
            category="rev_limit_neutral",
            z_address=rev_neutral_addr,
            rows=1,
            cols=2,
            elem_bytes=2,
            x_axis=None,
            y_axis=None,
            z_unit="RPM",
            note=(
                "Neutral/stationary fuel-cut rev-limiter hysteresis pair [resume, cut] in RPM "
                "(stock 8000/8500 RPM; gated on gear == 0, OR'd into master fuel cut)."
            ),
            has_trailing_pad=False,
        )
    )
    maps.append(
        MapSpec(
            name="rev_limit_main",
            category="rev_limit_main",
            z_address=rev_main_addr,
            rows=1,
            cols=2,
            elem_bytes=2,
            x_axis=None,
            y_axis=None,
            z_unit="RPM",
            note=(
                "Main in-gear fuel-cut rev-limiter hysteresis pair [resume, cut] in RPM "
                "(stock 8900/9100 RPM); feeds master fuel cut and is also the base for "
                "rev_limit_ign_offset."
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
                "(saturating u16; stock +500 RPM -> 9400/9600 RPM hard spark cut)."
            ),
            has_trailing_pad=False,
        )
    )
    return tuple(maps)


def _stride_ptrs(base: int, count: int, stride: int) -> tuple[int, ...]:
    return tuple(base + i * stride for i in range(count))


_MCU = "Freescale/ST MPC560x/SPC560x PowerPC VLE (256 KiB flash, big-endian)"

_REV_MGZ = CodeRevision(
    code_rev="mgz",
    mcu=_MCU,
    sw_id_offset=0x32D80,
    boot_bypass_offset=0x07E42,
    boot_pad_offset=0x07E43,
    app_bypass_offset=0x17FC3,
    mikrth_offset=0x183E8,
    ecm_id_offset=0x17FC7,
    ign_thresh_offset=0x2C2E0,
    ign_ceiling_offsets_addr=0x31C80,
    ign_ceiling_offsets_expected=(6, 6, 6, 6, 6, 6),
    ign_clamp_fn="0x17984",
    csum_loop_note=(
        "Independent read-only boot sum @0x01DA4 [0x00000,0x08000)==0 (bypass @0x07E42 != 0), "
        "startup app sum @0x17A98 [0x08000,0x40000)==0 (7x0x8000, bypass bit 7 @0x17FC3), "
        "periodic sum (wrap 0x40000 @0x27BF8, fault 0xC300 @0x27C20), boot fault @0x01ED8; "
        "checksum byte @0x3FFF8 (tail-end-8-ff); boot copy 0x3FFD0->0x40005700 @0x01B46."
    ),
    ign_bank_note=(
        "Thresholds (thr[0]=4, thr[1]=1) @0x2C2E0: gear 1-3 select bank_mid (slots 4..5), "
        "gear 4-6 select bank_hi (slots 8..9), bank_lo (slots 0..1) unused for gear >= 1; "
        "all 3 banks are byte-identical per cylinder in stock across all 4 MGZ bins "
        "(cyl 1 = slots 0/4/8, cyl 2 = slots 1/5/9)."
    ),
    code_words=(
        (0x00000, RCHW_WORD),   # RCHW boot header
        (0x00004, ENTRY_WORD),  # reset entry 0x1558
        (0x01B6A, 0x7800023B),  # e_bl 0x01da4 (boot checksum)
        (0x01B7E, 0x780067E7),  # e_bl 0x08364 (app entry)
        (0x01E48, 0x318C7E42),  # e_lbz r12, 0x7e42(r12) (boot bypass)
        (0x01E52, 0x70780300),  # e_li r3, 0xc300
        (0x08380, 0x7800F719),  # e_bl 0x17a98 (app startup checksum)
        (0x17B30, 0x318C7FC3),  # e_lbz r12, 0x7fc3(r12) (app bypass @0x17fc3)
        (0x17B3A, 0x70780300),  # e_li r3, 0xc300
        (0x1B112, 0x1C63876C),  # e_add16i r3, r3, -0x7894 -> rpm_35 @0x2876c
        (0x1B138, 0x1C638704),  # e_add16i r3, r3, -0x78fc -> tps_25 @0x28704
        (0x1B170, 0x1C638738),  # e_add16i r3, r3, -0x78c8 -> map_25 @0x28738
        (0x1B1FA, 0x1D4786E4),  # e_add16i r10, r7, -0x791c -> fuel_ptr @0x286e4
        (0x1BE92, 0x58C6BF7A),  # e_lhz r6, -0x4086(r6) -> rev_limit_neutral resume @0x2bf7a
        (0x1BEAC, 0x5908BF7C),  # e_lhz r8, -0x4084(r8) -> rev_limit_neutral cut @0x2bf7c
        (0x1C144, 0x58A5BFA2),  # e_lhz r5, -0x405e(r5) -> rev_limit_main resume @0x2bfa2
        (0x1C148, 0x58C6BFA4),  # e_lhz r6, -0x405c(r6) -> rev_limit_main cut @0x2bfa4
        (0x1E7D2, 0x1C63C314),  # e_add16i r3, r3, -0x3cec -> ign_fallback @0x2c314
        (0x1E810, 0x1C63C35C),  # e_add16i r3, r3, -0x3ca4 -> ign_neutral @0x2c35c
        (0x1E83E, 0x3129C2E0),  # e_lbz r9, -0x3d20(r9) -> ign_thr[0] @0x2c2e0
        (0x1E8B8, 0x1D6CC2E4),  # e_add16i r11, r12, -0x3d1c -> ign_ptr @0x2c2e4
        (0x1E9BC, 0x1D251C68),  # e_add16i r9, r5, 0x1c68 -> ign_ceiling_ptr @0x31c68
        (0x1EEAE, 0x581F1F5C),  # e_lhz r0, 0x1f5c(r31) -> rev_limit_ign_offset @0x31f5c
        (0x27BF8, 0x1887AA04),  # e_cmpli r7, 0x40000 (periodic wrap)
    ),
    ptr_tables=(
        PtrTableSpec("fuel_ptr", 0x286E4, _stride_ptrs(0x287B4, 8, MAP_2D_STRIDE)),
        PtrTableSpec("ign_ptr", 0x2C2E4, _stride_ptrs(0x2CA34, 12, MAP_2D_STRIDE)),
        PtrTableSpec("ign_ceiling_ptr", 0x31C68, _stride_ptrs(0x31CA4, 6, MAP_1D_STRIDE)),
    ),
    axes=(
        AxisSpec("tps_25", 0x28704, COLS, 2, "raw"),
        AxisSpec("map_25", 0x28738, COLS, 2, "raw"),
        AxisSpec("rpm_35", 0x2876C, ROWS, 2, "RPM"),
    ),
    maps=_build_layout_tables(
        fuel_base=0x287B4,
        ign_fb_addr=0x2C314,
        ign_nt_addr=0x2C35C,
        ign_base=0x2CA34,
        ceil_base=0x31CA4,
        rev_neutral_addr=0x2BF7A,
        rev_main_addr=0x2BFA2,
        rev_ign_off_addr=0x31F5C,
        clamp_note=(
            "runtime output clamped <= 1024 @0x17984 (stock max 996); "
            "u16be, 0x0000 trailing pad untouched."
        ),
        neutral_flag_ram="0x40000794",
        ceil_note=(
            "stock exit offsets [6]*6 @0x31C80; MGZ-D02 has distinct curves in gears 2 and 3 "
            "(199..427); u16be, 0x0000 pad untouched."
        ),
    ),
)

_REV_MJW_R1 = CodeRevision(
    code_rev="mjw_r1",
    mcu=_MCU,
    sw_id_offset=0x3F6E0,
    boot_bypass_offset=0x07EB2,
    boot_pad_offset=0x07EB3,
    app_bypass_offset=0x18B93,
    mikrth_offset=0x18F8C,
    ecm_id_offset=0x18B97,
    ign_thresh_offset=0x36528,
    ign_ceiling_offsets_addr=0x3BEC8,
    ign_ceiling_offsets_expected=(6, 6, 6, 6, 6, 6),
    ign_clamp_fn="0x185CA",
    csum_loop_note=(
        "Independent read-only boot sum @0x01DA6 [0x00000,0x08000)==0 (bypass @0x07EB2 != 0; "
        "bootloader shared byte-for-byte with mjw_r2), startup app sum @0x186DE "
        "[0x08000,0x40000)==0 (7x0x8000, bypass bit 7 @0x18B93), periodic sum "
        "(wrap 0x40000 @0x312C2, fault 0xC300 @0x312F8), boot fault @0x01EDA; "
        "checksum byte @0x3FFF8 (tail-end-8-ff)."
    ),
    ign_bank_note=(
        "Thresholds (thr[0]=1, thr[1]=1) @0x36528: gear >= 1 selects bank_hi (slots 8..9); "
        "all 3 banks are byte-identical per cylinder in stock across all 3 MJWA20B bins."
    ),
    code_words=(
        (0x00000, RCHW_WORD),   # RCHW boot header
        (0x00004, ENTRY_WORD),  # reset entry 0x1558
        (0x01B6A, 0x7800023D),  # e_bl 0x01da6 (boot checksum)
        (0x01B7E, 0x780067E7),  # e_bl 0x08364 (app entry)
        (0x01E4A, 0x318C7EB2),  # e_lbz r12, 0x7eb2(r12) (boot bypass)
        (0x01E54, 0x70780300),  # e_li r3, 0xc300
        (0x08380, 0x7801035F),  # e_bl 0x186de (app startup checksum)
        (0x18776, 0x318C8B93),  # e_lbz r12, -0x746d(r12) (app bypass @0x18b93)
        (0x18780, 0x70780300),  # e_li r3, 0xc300
        (0x1CAFE, 0x1C6327BC),  # e_add16i r3, r3, 0x27bc -> rpm_35 @0x327bc
        (0x1CB24, 0x1C632754),  # e_add16i r3, r3, 0x2754 -> tps_25 @0x32754
        (0x1CB5C, 0x1C632788),  # e_add16i r3, r3, 0x2788 -> map_25 @0x32788
        (0x1CBE6, 0x1D472734),  # e_add16i r10, r7, 0x2734 -> fuel_ptr @0x32734
        (0x1D8FE, 0x58C65FD2),  # e_lhz r6, 0x5fd2(r6) -> rev_limit_neutral resume @0x35fd2
        (0x1D918, 0x59085FD4),  # e_lhz r8, 0x5fd4(r8) -> rev_limit_neutral cut @0x35fd4
        (0x1DBB0, 0x58A55FFA),  # e_lhz r5, 0x5ffa(r5) -> rev_limit_main resume @0x35ffa
        (0x1DBB4, 0x58C65FFC),  # e_lhz r6, 0x5ffc(r6) -> rev_limit_main cut @0x35ffc
        (0x20266, 0x1C63655C),  # e_add16i r3, r3, 0x655c -> ign_fallback @0x3655c
        (0x202A4, 0x1C6365A4),  # e_add16i r3, r3, 0x65a4 -> ign_neutral @0x365a4
        (0x202D2, 0x31296528),  # e_lbz r9, 0x6528(r9) -> ign_thr[0] @0x36528
        (0x2034C, 0x1D6C652C),  # e_add16i r11, r12, 0x652c -> ign_ptr @0x3652c
        (0x20450, 0x1D25BEB0),  # e_add16i r9, r5, -0x4150 -> ign_ceiling_ptr @0x3beb0
        (0x20824, 0x581FC154),  # e_lhz r0, -0x3eac(r31) -> rev_limit_ign_offset @0x3c154
        (0x312C2, 0x188CAA04),  # e_cmpli r12, 0x40000 (periodic wrap)
    ),
    ptr_tables=(
        PtrTableSpec("fuel_ptr", 0x32734, _stride_ptrs(0x32804, 8, MAP_2D_STRIDE)),
        PtrTableSpec("ign_ptr", 0x3652C, _stride_ptrs(0x36C7C, 12, MAP_2D_STRIDE)),
        PtrTableSpec("ign_ceiling_ptr", 0x3BEB0, _stride_ptrs(0x3BEEC, 6, MAP_1D_STRIDE)),
    ),
    axes=(
        AxisSpec("tps_25", 0x32754, COLS, 2, "raw"),
        AxisSpec("map_25", 0x32788, COLS, 2, "raw"),
        AxisSpec("rpm_35", 0x327BC, ROWS, 2, "RPM"),
    ),
    maps=_build_layout_tables(
        fuel_base=0x32804,
        ign_fb_addr=0x3655C,
        ign_nt_addr=0x365A4,
        ign_base=0x36C7C,
        ceil_base=0x3BEEC,
        rev_neutral_addr=0x35FD2,
        rev_main_addr=0x35FFA,
        rev_ign_off_addr=0x3C154,
        clamp_note=(
            "runtime output clamped <= 1024 @0x185CA (stock max 996 on D51/D91, 998 on T11); "
            "u16be, 0x0000 trailing pad untouched."
        ),
        neutral_flag_ram="0x400008A0",
        ceil_note=(
            "stock exit offsets [6]*6 @0x3BEC8; MJW-T11 has distinct curves in gears 2 and 3 "
            "(199..428 vs 181..381 equal on D51/D91); u16be, 0x0000 pad untouched."
        ),
    ),
)

_REV_MJW_R2 = CodeRevision(
    code_rev="mjw_r2",
    mcu=_MCU,
    sw_id_offset=0x3FA70,
    boot_bypass_offset=0x07EB2,
    boot_pad_offset=0x07EB3,
    app_bypass_offset=0x18BB3,
    mikrth_offset=0x18FAC,
    ecm_id_offset=0x18BB7,
    ign_thresh_offset=0x368B8,
    ign_ceiling_offsets_addr=0x3C258,
    ign_ceiling_offsets_expected=(6, 6, 6, 6, 6, 6),
    ign_clamp_fn="0x185EA",
    csum_loop_note=(
        "Independent read-only boot sum @0x01DA6 [0x00000,0x08000)==0 (bypass @0x07EB2 != 0; "
        "bootloader shared byte-for-byte with mjw_r1), startup app sum @0x186FE "
        "[0x08000,0x40000)==0 (7x0x8000, bypass bit 7 @0x18BB3 — overlapped by bundled "
        "38770-MJW.xdf !!Mystery!! @0x18BB0), periodic sum (wrap 0x40000 @0x31640, "
        "fault 0xC300 @0x31676), boot fault @0x01EDA; checksum byte @0x3FFF8 (tail-end-8-ff)."
    ),
    ign_bank_note=(
        "Thresholds (thr[0]=1, thr[1]=1) @0x368B8: gear >= 1 selects bank_hi (slots 8..9); "
        "all 3 banks are byte-identical per cylinder in stock across both MJWA301 bins."
    ),
    code_words=(
        (0x00000, RCHW_WORD),   # RCHW boot header
        (0x00004, ENTRY_WORD),  # reset entry 0x1558
        (0x01B6A, 0x7800023D),  # e_bl 0x01da6 (boot checksum)
        (0x01B7E, 0x780067E7),  # e_bl 0x08364 (app entry)
        (0x01E4A, 0x318C7EB2),  # e_lbz r12, 0x7eb2(r12) (boot bypass)
        (0x01E54, 0x70780300),  # e_li r3, 0xc300
        (0x08380, 0x7801037F),  # e_bl 0x186fe (app startup checksum)
        (0x18796, 0x318C8BB3),  # e_lbz r12, -0x744d(r12) (app bypass @0x18bb3)
        (0x187A0, 0x70780300),  # e_li r3, 0xc300
        (0x1CC8A, 0x1C632B40),  # e_add16i r3, r3, 0x2b40 -> rpm_35 @0x32b40
        (0x1CCB0, 0x1C632AD8),  # e_add16i r3, r3, 0x2ad8 -> tps_25 @0x32ad8
        (0x1CCE8, 0x1C632B0C),  # e_add16i r3, r3, 0x2b0c -> map_25 @0x32b0c
        (0x1CD72, 0x1D472AB8),  # e_add16i r10, r7, 0x2ab8 -> fuel_ptr @0x32ab8
        (0x1DC94, 0x58C66362),  # e_lhz r6, 0x6362(r6) -> rev_limit_neutral resume @0x36362
        (0x1DCAE, 0x59086364),  # e_lhz r8, 0x6364(r8) -> rev_limit_neutral cut @0x36364
        (0x1DF46, 0x58A5638A),  # e_lhz r5, 0x638a(r5) -> rev_limit_main resume @0x3638a
        (0x1DF4A, 0x58C6638C),  # e_lhz r6, 0x638c(r6) -> rev_limit_main cut @0x3638c
        (0x205FC, 0x1C6368EC),  # e_add16i r3, r3, 0x68ec -> ign_fallback @0x368ec
        (0x2063A, 0x1C636934),  # e_add16i r3, r3, 0x6934 -> ign_neutral @0x36934
        (0x20668, 0x312968B8),  # e_lbz r9, 0x68b8(r9) -> ign_thr[0] @0x368b8
        (0x206E2, 0x1D6C68BC),  # e_add16i r11, r12, 0x68bc -> ign_ptr @0x368bc
        (0x207E6, 0x1D25C240),  # e_add16i r9, r5, -0x3dc0 -> ign_ceiling_ptr @0x3c240
        (0x20BBA, 0x581FC4E4),  # e_lhz r0, -0x3b1c(r31) -> rev_limit_ign_offset @0x3c4e4
        (0x31640, 0x188CAA04),  # e_cmpli r12, 0x40000 (periodic wrap)
    ),
    ptr_tables=(
        PtrTableSpec("fuel_ptr", 0x32AB8, _stride_ptrs(0x32B88, 8, MAP_2D_STRIDE)),
        PtrTableSpec("ign_ptr", 0x368BC, _stride_ptrs(0x3700C, 12, MAP_2D_STRIDE)),
        PtrTableSpec("ign_ceiling_ptr", 0x3C240, _stride_ptrs(0x3C27C, 6, MAP_1D_STRIDE)),
    ),
    axes=(
        AxisSpec("tps_25", 0x32AD8, COLS, 2, "raw"),
        AxisSpec("map_25", 0x32B0C, COLS, 2, "raw"),
        AxisSpec("rpm_35", 0x32B40, ROWS, 2, "RPM"),
    ),
    maps=_build_layout_tables(
        fuel_base=0x32B88,
        ign_fb_addr=0x368EC,
        ign_nt_addr=0x36934,
        ign_base=0x3700C,
        ceil_base=0x3C27C,
        rev_neutral_addr=0x36362,
        rev_main_addr=0x3638A,
        rev_ign_off_addr=0x3C4E4,
        clamp_note=(
            "runtime output clamped <= 1024 @0x185EA (stock max 998); "
            "u16be, 0x0000 trailing pad untouched."
        ),
        neutral_flag_ram="0x400008B4",
        ceil_note=(
            "stock exit offsets [6]*6 @0x3C258; all 6 gear curves are equal in stock "
            "(181..381); u16be, 0x0000 pad untouched."
        ),
    ),
)

REVISIONS: tuple[CodeRevision, ...] = (_REV_MGZ, _REV_MJW_R1, _REV_MJW_R2)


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


_BOTH_SRC = "HondaECU@db0a6cb8 (GPL-3.0) + ApexECUVault@9fb8f2f5 (MIT)"
_APEX_SRC = "ApexECUVault@9fb8f2f5 (MIT)"

PROFILES: tuple[CalibrationProfile, ...] = (
    _prof(
        part_number="38770-MGZ-A03",
        sw_id="MGZA401",
        ecm_id="0101250501",
        chassis="PC44/PC45",
        model="CBR500R / CB500F",
        years="2013-2016",
        region="Market 05 (US/49-state)",
        source_repo=_BOTH_SRC,
        revision=_REV_MGZ,
        ign_thresh_expected=(4, 1),
        reference_sha256="4b402f033a03fa3898d3bd016ae73209884e32706a98ca646f78b29b526d3259",
        reference_md5="f6a6d9cebc04702d2b2b6ea9e79285fb",
    ),
    _prof(
        part_number="38770-MGZ-C02",
        sw_id="MGZA401",
        ecm_id="0101250B01",
        chassis="PC44/PC45",
        model="CBR500R / CB500F",
        years="2013-2016",
        region="Market 0B (CA)",
        source_repo=_BOTH_SRC,
        revision=_REV_MGZ,
        ign_thresh_expected=(4, 1),
        reference_sha256="1ad466c36c86bdeaecfe27a1208e530eaff21fe526c82df3452803f0919540f6",
        reference_md5="40e29ed018bf30a2f0d4c67a6111cbd4",
    ),
    _prof(
        part_number="38770-MGZ-C03",
        sw_id="MGZA401",
        ecm_id="0101250B02",
        chassis="PC44/PC45",
        model="CBR500R / CB500F",
        years="2013-2016",
        region="Market 0B (CA, rev 02)",
        source_repo=_BOTH_SRC,
        revision=_REV_MGZ,
        ign_thresh_expected=(4, 1),
        reference_sha256="3fa40772d5134eff4269e65e3de6707707eaaa49b00d0efa2a91ecc8e1266f7d",
        reference_md5="f6ecaefc0067babc704fa442e54d7184",
    ),
    _prof(
        part_number="38770-MGZ-D02",
        sw_id="MGZA401",
        ecm_id="0101250101",
        chassis="PC44/PC45",
        model="CBR500R / CB500F",
        years="2013-2016",
        region="Market 01 (EU/ED; fuel max 8093, distinct gear 2-3 ign ceilings)",
        source_repo=_BOTH_SRC,
        revision=_REV_MGZ,
        ign_thresh_expected=(4, 1),
        reference_sha256="07543d911df4c73722d546828db992315287d7bc535a31f334a780bdd27d73ea",
        reference_md5="541fbc35987007aa9834cd070d71cab6",
    ),
    _prof(
        part_number="38770-MJW-D51",
        sw_id="MJWA20B",
        ecm_id="0101F20101",
        chassis="PC44/PC45",
        model="CB500F / CBR500R",
        years="2016-2017",
        region="Market 01 (EU/ED; MJWA20B, fuel max 8093)",
        source_repo=_BOTH_SRC,
        revision=_REV_MJW_R1,
        ign_thresh_expected=(1, 1),
        reference_sha256="a0263a9d2e9e125cce4945c027edb2210658a10ba68d680fb4a0e41252560e53",
        reference_md5="ecdc4c26bf7b131c79ab4cd85625d50d",
    ),
    _prof(
        part_number="38770-MJW-D91",
        sw_id="MJWA20B",
        ecm_id="0101DE0101",
        chassis="PC46",
        model="CB500X",
        years="2016-2017",
        region="Market 01 (EU/ED; MJWA20B, fuel max 8093)",
        source_repo=_BOTH_SRC,
        revision=_REV_MJW_R1,
        ign_thresh_expected=(1, 1),
        reference_sha256="14a40c3bdf5a2e2bf3b9033665266ae32fc49ac56124685541019981d673049b",
        reference_md5="491589af89001258567d82d30341f4b5",
    ),
    _prof(
        part_number="38770-MJW-T11",
        sw_id="MJWA20B",
        ecm_id="0101DD0D01",
        chassis="PC44/PC57",
        model="CBR500R",
        years="2016-2017",
        region="Market 0D (TH; MJWA20B, fuel max 8487, distinct gear 2-3 ign ceilings)",
        source_repo=_APEX_SRC,
        revision=_REV_MJW_R1,
        ign_thresh_expected=(1, 1),
        reference_sha256="1cb277eb0a3dbae7cc907de92480f31c1e7cea4c1210dc68c2a449cf7c9a3a5d",
        reference_md5="16d661c881f6d4694eedb0aab93cfab3",
    ),
    _prof(
        part_number="38770-MJW-AQ1",
        sw_id="MJWA301",
        ecm_id="0102F20511",
        chassis="PC57/PC58/PC59",
        model="CBR500R / CB500F / CB500X",
        years="2017-2018",
        region="Market 05 (US; MJWA301, tps_25 2..822)",
        source_repo=_BOTH_SRC,
        revision=_REV_MJW_R2,
        ign_thresh_expected=(1, 1),
        reference_sha256="03528147cc0454667b007824e1da464f3d1ef65cf212d07abc8650109bd36dd8",
        reference_md5="5b69fdd34ab97f0546e87b12a2613242",
    ),
    _prof(
        part_number="38770-MJW-DR1",
        sw_id="MJWA301",
        ecm_id="0102F20111",
        chassis="PC57/PC58/PC59",
        model="CBR500R / CB500F / CB500X",
        years="2017-2018",
        region="Market 01 (EU/ED; MJWA301, tps_25 2..822)",
        source_repo=_APEX_SRC,
        revision=_REV_MJW_R2,
        ign_thresh_expected=(1, 1),
        reference_sha256="d10daaa3ff2baeb9d5fc4ef899d098f4a9b7c3d8e0a8dbc57e2c710859c412cd",
        reference_md5="1827b58adfcdb7cf7fb89a4b07ebae41",
    ),
)

_REV_BY_SW: dict[bytes, CodeRevision] = {p.sw_id_raw: p.revision for p in PROFILES}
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
    return list(struct.unpack_from(f">{ax.count}H", data, ax.address))


def _match_revision(data: bytes) -> tuple[CodeRevision | None, bytes]:
    last_sw = b""
    for cand in REVISIONS:
        sw_raw = data[cand.sw_id_offset : cand.sw_id_offset + 8]
        last_sw = sw_raw
        if _REV_BY_SW.get(sw_raw) is cand:
            return cand, sw_raw
    return None, last_sw


def verify_image(raw: bytes | bytearray | memoryview) -> VerificationReport:
    """Verify a 256 KiB Honda Keihin CB500/CBR500 MPC560x VLE image."""
    data = bytes(raw)
    size = len(data)
    sha256 = hashlib.sha256(data).hexdigest()

    if size != FLASH_SIZE:
        return _fail_early(size, sha256, f"expected {FLASH_SIZE} (256 KiB) bytes, got {size}")

    boot_sum = sum(data[:BOOT_END]) & 0xFF
    app_sum = sum(data[BOOT_END:]) & 0xFF
    full_sum = (boot_sum + app_sum) & 0xFF
    stored = data[CHECKSUM_OFFSET]

    rev, sw_raw = _match_revision(data)
    sw_text = sw_raw.rstrip(b"\x00 ").decode("ascii", errors="replace")
    if rev is None:
        return _fail_early(
            size,
            sha256,
            f"unsupported CB500/CBR500 SW ID ({sw_raw!r})",
            sw_id=sw_text,
            checksum_offset=CHECKSUM_OFFSET,
            stored=stored,
            boot_sum=boot_sum,
            app_sum=app_sum,
            full_sum=full_sum,
        )

    early_kw: dict[str, Any] = {
        "sw_id": sw_text,
        "code_rev": rev.code_rev,
        "checksum_offset": CHECKSUM_OFFSET,
        "stored": stored,
        "boot_sum": boot_sum,
        "app_sum": app_sum,
        "full_sum": full_sum,
    }

    if data[TAIL_FOOTER_OFFSET : TAIL_FOOTER_OFFSET + len(TAIL_FOOTER)] != TAIL_FOOTER:
        return _fail_early(
            size,
            sha256,
            f"missing 18-byte MPC560x tail footer at 0x{TAIL_FOOTER_OFFSET:05X}",
            **early_kw,
        )
    if (
        data[TAIL_FOOTER_OFFSET + len(TAIL_FOOTER) : CHECKSUM_OFFSET]
        != b"\xff" * TAIL_FOOTER_PAD_LEN
    ):
        return _fail_early(
            size,
            sha256,
            f"missing {TAIL_FOOTER_PAD_LEN}-byte 0xFF pad before 0x{CHECKSUM_OFFSET:05X}",
            **early_kw,
        )
    if data[CHECKSUM_OFFSET + 1 : size] != TAIL_SUFFIX:
        return _fail_early(
            size,
            sha256,
            f"tail suffix at 0x{CHECKSUM_OFFSET + 1:05X} does not match {CHECKSUM_LAYOUT}",
            **early_kw,
        )

    ecm_raw = data[rev.ecm_id_offset : rev.ecm_id_offset + 5]
    ecm_hex = ecm_raw.hex().upper()
    early_kw["ecm_id"] = ecm_hex

    prof = _BY_KEY.get((sw_raw, ecm_raw))
    if prof is None:
        return _fail_early(
            size,
            sha256,
            f"unsupported CB500/CBR500 ECMID {ecm_hex} at 0x{rev.ecm_id_offset:05X} "
            f"for SW {sw_text!r}",
            **early_kw,
        )

    errors: list[str] = []

    if data[rev.mikrth_offset : rev.mikrth_offset + 6] != MIKRTH_MARKER:
        errors.append(f"missing MIKRTH marker at 0x{rev.mikrth_offset:05X}")
    if data[rev.ecm_id_offset + 5 : rev.ecm_id_offset + 12] != ECMID_SUFFIX:
        errors.append(f"unexpected ECMID suffix at 0x{rev.ecm_id_offset + 5:05X}")
    if data[rev.sw_id_offset - 8 : rev.sw_id_offset] != PRE_SW_ZEROS:
        errors.append(f"expected 8 zero bytes before SW ID at 0x{rev.sw_id_offset - 8:05X}")

    post_sw_start = rev.sw_id_offset + 8
    if data[post_sw_start:TAIL_FOOTER_OFFSET] != b"\xff" * (TAIL_FOOTER_OFFSET - post_sw_start):
        errors.append(
            f"non-0xFF byte in erased tail gap 0x{post_sw_start:05X}..0x{TAIL_FOOTER_OFFSET:05X}"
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


def _read_u16(buf: bytes | bytearray, off: int) -> int:
    return (buf[off] << 8) | buf[off + 1]


def _max_raw_for(spec: MapSpec) -> int:
    if spec.category in SCALE_CATEGORIES:
        return FUEL_U16_MAX_RAW
    if spec.category in OFFSET_CATEGORIES:
        return IGN_MAX_RAW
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
    elif spec.category in PAIR_CATEGORIES:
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
    """Read-only inspection of a verified Honda Keihin CB500/CBR500 image."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaKeihinCb500Error(
            rep.blocked_reason or "cannot inspect unverified CB500/CBR500 image"
        )
    prof = rep.profile
    rev = prof.revision
    if map_name is not None and map_name not in prof.map_by_name:
        raise HondaKeihinCb500Error(f"unknown map {map_name!r} for {prof.ecu_id}")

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
        "flash_size": FLASH_SIZE,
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
        raise HondaKeihinCb500Error(f"{label} must be an integer")
    return val


def _require_num(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise HondaKeihinCb500Error(f"{label} must be a finite number")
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
        raise HondaKeihinCb500Error("edits must be a JSON list")
    data = bytes(raw)
    src_sha = hashlib.sha256(data).hexdigest()
    if expected_source_sha256 is not None:
        if not isinstance(expected_source_sha256, str) or src_sha != expected_source_sha256.strip():
            raise HondaKeihinCb500Error(
                f"source SHA-256 mismatch: expected {expected_source_sha256!r}, got {src_sha}"
            )

    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok or not rep.repairable:
        raise HondaKeihinCb500Error(rep.blocked_reason or "image cannot be verified or edited")
    if not rep.checksum_ok and not allow_checksum_repair:
        raise HondaKeihinCb500Error(
            "source checksum is invalid; pass allow_checksum_repair=true to repair it"
        )

    prof = rep.profile
    rev = prof.revision
    by_name = prof.map_by_name
    out = bytearray(data)
    touched: set[int] = set()
    changed_cells = 0
    applied: list[dict[str, Any]] = []

    def _claim(off: int, length: int, label: str) -> None:
        if off < BOOT_END or off + length > rev.sw_id_offset - 8:
            raise HondaKeihinCb500Error(
                f"refusing to write outside editable calibration region at 0x{off:05X}"
            )
        span = set(range(off, off + length))
        if span & touched:
            raise HondaKeihinCb500Error(f"overlapping edit touching {label} at 0x{off:05X}")
        touched.update(span)

    for idx, ed in enumerate(edits):
        if not isinstance(ed, dict):
            raise HondaKeihinCb500Error(f"edit[{idx}] must be a JSON object")
        kind = ed.get("kind")
        mname = ed.get("map")
        if not isinstance(mname, str) or mname not in by_name:
            raise HondaKeihinCb500Error(f"edit[{idx}] unknown map {mname!r} for {prof.ecu_id}")
        spec = by_name[mname]

        if kind == "cell":
            extra = set(ed) - {"kind", "map", "row", "col", "raw"}
            if extra:
                raise HondaKeihinCb500Error(f"edit[{idx}] unknown cell fields: {sorted(extra)}")
            if spec.category not in MAP_CATEGORIES:
                raise HondaKeihinCb500Error(
                    f"edit[{idx}] use rev_limit/scalar kind for {spec.category!r}"
                )
            row = _require_int(ed.get("row"), f"edit[{idx}].row")
            col = _require_int(ed.get("col"), f"edit[{idx}].col")
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            if not (0 <= row < spec.rows and 0 <= col < spec.cols):
                raise HondaKeihinCb500Error(
                    f"edit[{idx}] ({row},{col}) outside {spec.rows}x{spec.cols}"
                )
            off = spec.z_address + (row * spec.cols + col) * 2
            old_raw = _read_u16(out, off)
            hi = _max_raw_for(spec)
            if not (0 <= new_raw <= hi):
                raise HondaKeihinCb500Error(f"edit[{idx}].raw {new_raw} outside 0..{hi}")
            if spec.category in OFFSET_CATEGORIES:
                if abs(new_raw - old_raw) > IGN_DELTA_MAX:
                    raise HondaKeihinCb500Error(
                        f"edit[{idx}] ignition delta {new_raw - old_raw:+d} "
                        f"exceeds +-{IGN_DELTA_MAX}"
                    )
            else:
                margin = max(
                    int(math.ceil(abs(old_raw) * SCALE_PCT_MAX / 100.0)),
                    CELL_SMALL_ABS_MARGIN,
                )
                if abs(new_raw - old_raw) > margin:
                    raise HondaKeihinCb500Error(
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
                raise HondaKeihinCb500Error(f"edit[{idx}] unknown scale fields: {sorted(extra)}")
            if spec.category not in SCALE_CATEGORIES:
                raise HondaKeihinCb500Error(
                    f"edit[{idx}] kind='scale' is not allowed on {spec.category!r} maps"
                )
            pct = _require_num(ed.get("pct"), f"edit[{idx}].pct")
            if not (-SCALE_PCT_MAX <= pct <= SCALE_PCT_MAX):
                raise HondaKeihinCb500Error(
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
                raise HondaKeihinCb500Error(f"edit[{idx}] unknown offset fields: {sorted(extra)}")
            if spec.category not in OFFSET_CATEGORIES:
                raise HondaKeihinCb500Error(
                    f"edit[{idx}] kind='offset' is allowed on ignition maps only"
                )
            delta = _require_int(ed.get("delta_raw"), f"edit[{idx}].delta_raw")
            if not (-IGN_DELTA_MAX <= delta <= IGN_DELTA_MAX):
                raise HondaKeihinCb500Error(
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
                raise HondaKeihinCb500Error(
                    f"edit[{idx}] unknown rev_limit fields: {sorted(extra)}"
                )
            if spec.category not in PAIR_CATEGORIES:
                raise HondaKeihinCb500Error(
                    f"edit[{idx}] kind='rev_limit' requires a rev-limit pair, got {spec.name!r}"
                )
            lo_rpm = REV_NEUTRAL_MIN_RPM if spec.category == "rev_limit_neutral" else (
                REV_MAIN_MIN_RPM
            )
            hi_rpm = REV_NEUTRAL_MAX_RPM if spec.category == "rev_limit_neutral" else (
                REV_MAIN_MAX_RPM
            )
            resume = _require_int(ed.get("resume_rpm"), f"edit[{idx}].resume_rpm")
            cut = _require_int(ed.get("cut_rpm"), f"edit[{idx}].cut_rpm")
            old_res, old_cut = struct.unpack_from(">HH", out, spec.z_address)
            if not (lo_rpm <= resume <= hi_rpm):
                raise HondaKeihinCb500Error(
                    f"edit[{idx}].resume_rpm {resume} outside {lo_rpm}..{hi_rpm}"
                )
            if not (lo_rpm <= cut <= hi_rpm):
                raise HondaKeihinCb500Error(
                    f"edit[{idx}].cut_rpm {cut} outside {lo_rpm}..{hi_rpm}"
                )
            if cut - resume < REV_PAIR_MIN_HYST_RPM:
                raise HondaKeihinCb500Error(
                    f"edit[{idx}] cut_rpm - resume_rpm must be >= {REV_PAIR_MIN_HYST_RPM}"
                )
            if (
                abs(resume - old_res) > REV_PAIR_DELTA_MAX_RPM
                or abs(cut - old_cut) > REV_PAIR_DELTA_MAX_RPM
            ):
                raise HondaKeihinCb500Error(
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
                raise HondaKeihinCb500Error(f"edit[{idx}] unknown scalar fields: {sorted(extra)}")
            if spec.category not in SCALAR_CATEGORIES:
                raise HondaKeihinCb500Error(
                    f"edit[{idx}] kind='scalar' is only for scalar limiter entries"
                )
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            old_raw = _read_u16(out, spec.z_address)
            if not (REV_IGN_OFFSET_MIN_RPM <= new_raw <= REV_IGN_OFFSET_MAX_RPM):
                raise HondaKeihinCb500Error(
                    f"edit[{idx}].raw {new_raw} outside "
                    f"{REV_IGN_OFFSET_MIN_RPM}..{REV_IGN_OFFSET_MAX_RPM}"
                )
            if abs(new_raw - old_raw) > REV_IGN_OFFSET_DELTA_MAX_RPM:
                raise HondaKeihinCb500Error(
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
            raise HondaKeihinCb500Error(
                f"edit[{idx}] unsupported kind {kind!r}; expected "
                "'cell', 'scale', 'offset', 'rev_limit', or 'scalar'"
            )

    repaired = _cs.repair_honda_keihin(bytes(out))
    if repaired[:BOOT_END] != data[:BOOT_END]:
        raise HondaKeihinCb500Error("internal guard: bootloader region changed")
    if repaired[rev.app_bypass_offset] != data[rev.app_bypass_offset]:
        raise HondaKeihinCb500Error("internal guard: app bypass flag byte changed")
    if (
        repaired[rev.ecm_id_offset : rev.ecm_id_offset + 5]
        != data[rev.ecm_id_offset : rev.ecm_id_offset + 5]
    ):
        raise HondaKeihinCb500Error("internal guard: ECMID bytes changed")
    allowed = touched | {CHECKSUM_OFFSET}
    changed_bytes = 0
    for i in range(FLASH_SIZE):
        if repaired[i] != data[i]:
            if i not in allowed:
                raise HondaKeihinCb500Error(
                    f"internal guard: unexpected byte change at 0x{i:05X}"
                )
            changed_bytes += 1

    post = verify_image(repaired)
    if not post.ok:
        raise HondaKeihinCb500Error(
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
    """Export a clean-room TunerPro 1.60 XDF for a verified CB500/CBR500 image."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaKeihinCb500Error(
            rep.blocked_reason or "cannot export XDF for unverified image"
        )
    prof = rep.profile
    rev = prof.revision
    ax_map = prof.axis_by_name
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
            f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{FLASH_SIZE:X}" '
            'regionflags="0x0" name="Flash" desc="MPC560x/SPC560x 256 KiB flash" />'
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
        f"Honda Keihin CB500/CBR500: {p['part_number']} ({p['sw_id']} @{p['sw_id_offset']}, "
        f"ECMID {p['ecm_id']}, {p['code_rev']}, 256 KiB) — {p['model']}",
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
