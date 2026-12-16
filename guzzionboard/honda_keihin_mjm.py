"""Clean-room offline verifier, editor, and XDF exporter for Honda Keihin VFR800F RC79.

Covers the verified 512 KiB big-endian Freescale/ST MPC560x/SPC560x PowerPC VLE
stock calibration ``38770-MJM-D14`` (``MJMA307\\x00``, ECMID ``01017A0103``,
Honda VFR800F RC79, 2014–2020, 782 cc V4 Hyper VTEC). No firmware images are
bundled; offline-only (``hardware_tested = False``; ``flash_ready = False``):

* ``38770-MJM-D14`` (``MJMA307\\x00`` ``@0x4DE28``, ``MIKRTH`` ``@0x1487C``,
  ECMID ``01017A0103`` ``@0x14863`` + ``00`` + six spaces, stock checksum
  ``0x25`` ``@0x7FFF8``, ``tail-end-8-ff``). Sourced from GPL-3.0-or-later
  ``sylwek1234/Honda-Diagnostic-Tool@84e4d3488c99ad6eafc38ad9f40f919a088f6ed7``
  (``roms/honda_keihin_spc560_01017A0103_MJMA307_4839ee08.bin``, Git blob
  ``a543bf4db9e54b56e33144244b518d093443e675``; SHA-256
  ``539f3af6c7424c05284c93e3d25babca67f3697b5894164a8863fca41f09db6c``; none
  bundled). Part number ``38770-MJM-D14`` is confirmed in upstream issue #1.

The calibration uses 25-column ``tps_25`` (``0..778`` ``@0x35130``) and
``map_25`` (``96..594`` ``@0x35164``) axes, a 35-row ``rpm_35`` (``700..12300``
RPM ``@0x35198``) axis, trailing ``0x0000`` 4-byte alignment pads on every axis
and table, and the shared Keihin 18-byte footer
``57c3f880e4f720eaf140defd0d08e8f303e8`` at ``0x7FFD0`` (the bootloader at
``@0x01B46`` copies ``0x2C`` bytes from ``0x7FFD0`` into RAM ``0x40005700``).
Exposes **50 entries** (all ``u16be``):

* 16 fuel maps (``35x25 u16be``, stride ``0x6D8``, ptr table ``@0x350F0``):
  ``fuel_map_2v_cyl1..4`` (``0x351E0..0x36668``), ``fuel_map_4v_cyl1..4``
  (``0x36D40..0x381C8``), ``fuel_tps_2v_cyl1..4`` (``0x388A0..0x39D28``), and
  ``fuel_tps_4v_cyl1..4`` (``0x3A400..0x3B888``). Dispatch at ``@0x1A166`` uses
  ``0x40000030`` for MAP vs TPS and ``0x40000031`` for 2-valve vs 4-valve VTEC
  (at 10,000 RPM WOT the ``4v`` sub-bank is ~40% richer: e.g. 5364–6367 vs
  3971–4269 raw; identical at 2,250 RPM mid-load).
* 1 ``ign_fallback`` 1D curve (``35x1 u16be`` ``@0x3DE34``, ``203..544``).
* 1 ``ign_neutral`` 2D map (``35x25 u16be`` ``@0x3DE7C``, ``203..970``).
* 24 2D ignition maps (``35x25 u16be``, stride ``0x6D8``, ptr table
  ``@0x3DDD4``, ``0x3E554..0x482BC``, runtime-clamped ``<= 1024`` by
  ``@0x34124``): ``ign_bank{0,1,2}_{2v,4v}_cyl1..4``. Dispatch at
  ``@0x20478..0x205E0`` compares gear (``*(u8*)0x40000552``) against
  ``*(u8*)0x3DDCF = 7`` (``bank2``) and ``*(u8*)0x3DDCE = 7`` (``bank1``),
  falling through to ``bank0`` for all 6-speed gears ``1..6``; in stock,
  ``bank1`` and ``bank2`` are byte-identical copies of ``bank0`` (while ``2v``
  and ``4v`` differ).
* 6 per-gear 1D ignition ceiling curves ``ign_ceiling_gear1..6`` (``35x1 u16be``,
  stride ``0x48``, ``0x49704..0x4986C``; ptr table ``@0x496C8``; ``216..598``,
  distinct from ``ign_fallback``; read-only exit steps ``[4]*6`` ``u16be`` at
  ``0x496E0`` and header bytes at ``0x496B8..0x496C7``).
* ``rev_limit_main`` (``1x2 u16be`` ``@0x3CB6C``, ``12100/12300`` RPM via
  hysteresis helper ``@0x34778`` at ``@0x1D332``).
* ``rev_limit_ign_offset`` (``1x1 u16be`` ``@0x498B6``, ``+800`` RPM added to
  ``rev_limit_main`` via saturating helper at ``@0x220BC`` -> ``12900/13100``
  RPM hard spark cut).

Checksum verification uses an independent read-only 32 KiB bootloader zero-sum
``[0x00000, 0x08000)`` (``@0x01DCE`` called ``@0x01B6A``, ``0x800 x 16`` B,
boot bypass byte ``@0x07EE6 == 0x00``, boot pad byte ``@0x07EE7 = 0x88``, fault
``0xC300`` to ``@0x01F02``), startup app zero-sum ``[0x08000, 0x80000)``
(``@0x34B78`` called ``@0x08384``, ``15 x 0x800 x 16 = 0x78000`` B, app bypass
bit 7 ``@0x14860 == 0`` (stock ``0x55``), fault ``0xC300``), and periodic
scrubber ``@0x34C30`` (``0x200`` B/tick wrapping ``0x80000``, fault ``0xC300``).
Single-byte repair at ``0x7FFF8`` (``tail-end-8-ff``) delegates to
:func:`guzzionboard.ecu_image_checksums.repair_honda_keihin` only after
confirming layout, boot sum == ``0``, boot bypass byte == ``0``, and app bypass
bit 7 == ``0``.

Excludes the 32 KiB bootloader, code/INTC vectors, ROM pointer tables, axes,
trailing ``0x0000`` 4-byte alignment pads, ``MIKRTH``/ECMID/flag block
``0x1485C..0x14883`` (including app bypass ``0x14860 = 0x55``), ignition bank
thresholds ``0x3DDCE..0x3DDD1``, ceiling header/exit steps ``0x496B8..0x496EB``,
the secondary closed-loop RPM window ``1450/1550``..``11000/11500``
(``@0x3CABC..0x3CAC3``, ``@0x1C9D8``/``@0x1C9FE``), VTEC engagement tables, the
erased gap ``0x4DE30..0x7FFC7``, SW ID / ``0x7FFD0`` footer / checksum byte,
and all emissions/immobilizer flags.
"""
from __future__ import annotations

import hashlib
import math
import struct
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

from . import ecu_image_checksums as _cs

FLASH_SIZE = 0x80000
BOOT_END = 0x08000
BOOT_BYPASS_OFFSET = 0x07EE6
BOOT_CSUM_OFFSET = 0x07EE7
BOOT_PAD_START = 0x07EE8

APP_HEADER_OFFSET = 0x1485C
APP_HEADER_LEN = 40
APP_HEADER_EXPECTED = bytes.fromhex(
    "ebab652055a13a01017a010300202020202020007907287bffff0000000000004d494b525448aaf6"
)
APP_BYPASS_OFFSET = 0x14860
APP_BYPASS_BIT_MASK = 0x80
ECM_ID_OFFSET = 0x14863
ECM_ID_RAW = bytes.fromhex("01017a0103")
MIKRTH_OFFSET = 0x1487C

PRE_SW_OFFSET = 0x4DE10
PRE_SW_EXPECTED = bytes.fromhex("000000000000ffff" + "00" * 16)
SW_ID_OFFSET = 0x4DE28
SW_ID_RAW = b"MJMA307\x00"
POST_SW_FF_START = 0x4DE30

TAIL_FOOTER_OFFSET = 0x7FFD0
TAIL_FOOTER = bytes.fromhex("57c3f880e4f720eaf140defd0d08e8f303e8")
TAIL_FOOTER_PAD_LEN = 22  # 0x7FFE2 .. 0x7FFF8
CHECKSUM_OFFSET = 0x7FFF8
CHECKSUM_LAYOUT = "tail-end-8-ff"
TAIL_SUFFIX = b"\xff" * 7  # 0x7FFF9 .. 0x80000

IGN_THRESH_OFFSET = 0x3DDCC
IGN_THRESH_EXPECTED = bytes.fromhex("0038070732320000")
IGN_CEIL_HDR_OFFSET = 0x496B8
IGN_CEIL_HDR_EXPECTED = bytes.fromhex("80808080808000000101010101010000")
IGN_CEIL_STEPS_OFFSET = 0x496E0
IGN_CEIL_STEPS_EXPECTED: tuple[int, ...] = (4, 4, 4, 4, 4, 4)

ROWS = 35
COLS = 25
MAP_2D_BYTES = ROWS * COLS * 2  # 0x6D6 (1750 B)
MAP_2D_STRIDE = 0x6D8           # + 0x0000 4-byte alignment pad
MAP_1D_BYTES = ROWS * 2         # 0x046 (70 B)
MAP_1D_STRIDE = 0x048           # + 0x0000 4-byte alignment pad

UPSTREAM_SOURCES = (
    "https://github.com/sylwek1234/Honda-Diagnostic-Tool/tree/"
    "84e4d3488c99ad6eafc38ad9f40f919a088f6ed7 (GPL-3.0-or-later; "
    "roms/honda_keihin_spc560_01017A0103_MJMA307_4839ee08.bin; blob "
    "a543bf4db9e54b56e33144244b518d093443e675; none bundled)",
)
UPSTREAM_SOURCE = (
    "sylwek1234/Honda-Diagnostic-Tool@84e4d348 (GPL-3.0-or-later, 38770-MJM-D14 / "
    "MJMA307, blob a543bf4d); no binaries bundled; clean-room MPC560x PowerPC VLE "
    "disassembly"
)

# Bounded edit limits (782 cc V4 VTEC; stock redline 12,300 RPM)
SCALE_PCT_MAX = 15.0
CELL_SMALL_ABS_MARGIN = 20
FUEL_U16_MAX_RAW = 0xFFFF
IGN_RUNTIME_CLAMP_RAW = 1024
IGN_MAX_RAW = 1024
IGN_DELTA_MAX = 48

REV_MAIN_MIN_RPM = 6000
REV_MAIN_MAX_RPM = 13500
REV_PAIR_MIN_HYST_RPM = 50
REV_PAIR_DELTA_MAX_RPM = 1200

REV_IGN_OFFSET_MIN_RPM = 100
REV_IGN_OFFSET_MAX_RPM = 2000
REV_IGN_OFFSET_DELTA_MAX_RPM = 800

MAP_CATEGORIES = frozenset({"fuel_map", "fuel_tps", "ign", "ign_fallback", "ign_ceiling"})
SCALE_CATEGORIES = frozenset({"fuel_map", "fuel_tps"})
OFFSET_CATEGORIES = frozenset({"ign", "ign_fallback", "ign_ceiling"})
PAIR_CATEGORIES = frozenset({"rev_limit_main"})
SCALAR_CATEGORIES = frozenset({"rev_limit_offset"})

MCU = "Freescale/ST MPC560x/SPC560x PowerPC VLE (512 KiB flash, big-endian)"
CSUM_LOOP_NOTE = (
    "Independent read-only boot sum @0x01DCE [0x00000,0x08000)==0 (called @0x01B6A, "
    "0x800x16 B, boot bypass @0x07EE6==0, pad @0x07EE7=0x88, fault 0xC300 -> @0x01F02); "
    "startup app sum @0x34B78 [0x08000,0x80000)==0 (called @0x08384, 15x0x800x16 B, "
    "app bypass bit 7 @0x14860==0, stock 0x55, fault 0xC300); periodic scrubber "
    "@0x34C30 (0x200 B/tick to 0x80000, bypass RAM *(s8*)0x400005FF, fault 0xC300); "
    "checksum @0x7FFF8 (tail-end-8-ff)."
)
IGN_BANK_NOTE = (
    "RAM 0x40000491 != 0 or gear == 0 selects ign_fallback (@0x3DE34) / ign_neutral "
    "(@0x3DE7C); otherwise gear *(u8*)0x40000552 is compared against *(u8*)0x3DDCF=7 "
    "(bank2) and *(u8*)0x3DDCE=7 (bank1), falling through to bank0 for 6-speed gears "
    "1..6. Each bank holds 4 x 2-valve (0x3DDD4/DDF4/DE14) + 4 x 4-valve VTEC "
    "(0x3DDE4/DE04/DE24) maps, runtime-clamped <= 1024 @0x34124. Stock bank1 == bank2 "
    "== bank0; 2v != 4v."
)
IGN_CEIL_NOTE = (
    "6 per-gear 35x1 u16be curves (@0x49704..0x4986C, ptr table @0x496C8, lookup "
    "@0x21E5C; stock 216..598, distinct from ign_fallback 203..544). Read-only header "
    "@0x496B8..0x496C7 and exit ramp steps [4]*6 u16be @0x496E0."
)

# 36 disjoint 32-bit big-endian MPC560x VLE word anchors (even-aligned).
CODE_WORDS: tuple[tuple[int, int], ...] = (
    (0x00000, 0x005A005A),
    (0x00004, 0x00001558),
    (0x01B6A, 0x78000265),
    (0x01B82, 0x780067E3),
    (0x01DCE, 0x182106D8),
    (0x01E60, 0x1808A908),
    (0x01E72, 0x318C7EE6),
    (0x01E7C, 0x70780300),
    (0x08000, 0x00001C48),
    (0x08384, 0x7802C7F5),
    (0x1A18C, 0xE64D2A0F),
    (0x1A196, 0x1CEB5110),
    (0x1A1E0, 0x1D0C5120),
    (0x1A22E, 0x1D2550F0),
    (0x1A27A, 0x1C065100),
    (0x1D332, 0x58A5CB6C),
    (0x1D336, 0x58C6CB6E),
    (0x202B4, 0x1C635198),
    (0x202E8, 0x1C635130),
    (0x2033C, 0x1C63DE34),
    (0x203DA, 0x1C63DE7C),
    (0x20480, 0x3129DDCF),
    (0x20496, 0x1C0BDE14),
    (0x20508, 0x318CDDCE),
    (0x20512, 0x1C0BDDF4),
    (0x20582, 0x1D4BDDD4),
    (0x205B4, 0x1C0CDDE4),
    (0x21E5C, 0x1D2596C8),
    (0x220BC, 0x5863CB6C),
    (0x220C0, 0x581F98B6),
    (0x220CE, 0x598CCB6E),
    (0x34B78, 0x182106D0),
    (0x34BF0, 0x1800A908),
    (0x34C10, 0x318C4860),
    (0x34C1A, 0x70780300),
    (0x34C8C, 0x70780300),
)


class HondaKeihinMjmError(ValueError):
    """Raised when a VFR800F RC79 MJM image, edit request, or safety invariant fails."""


@dataclass(frozen=True)
class AxisSpec:
    name: str
    address: int
    count: int
    elem_bytes: int
    unit: str
    pad_offset: int


@dataclass(frozen=True)
class PtrTableSpec:
    label: str
    address: int
    expected: tuple[int, ...]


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


AXES: tuple[AxisSpec, ...] = (
    AxisSpec("tps_25", 0x35130, COLS, 2, "raw", 0x35162),
    AxisSpec("map_25", 0x35164, COLS, 2, "raw", 0x35196),
    AxisSpec("rpm_35", 0x35198, ROWS, 2, "RPM", 0x351DE),
)

PTR_TABLES: tuple[PtrTableSpec, ...] = (
    PtrTableSpec(
        "fuel_ptrs",
        0x350F0,
        tuple(0x351E0 + k * MAP_2D_STRIDE for k in range(16)),
    ),
    PtrTableSpec(
        "ign_ptrs",
        0x3DDD4,
        tuple(0x3E554 + k * MAP_2D_STRIDE for k in range(24)),
    ),
    PtrTableSpec(
        "ign_ceiling_ptrs",
        0x496C8,
        tuple(0x49704 + k * MAP_1D_STRIDE for k in range(6)),
    ),
)


def _build_maps() -> tuple[MapSpec, ...]:
    maps: list[MapSpec] = []
    fuel_groups = (
        ("fuel_map", "map", "2v", "map_25", "MAP speed-density, 2-valve (0x40000031 == 0)", 0),
        ("fuel_map", "map", "4v", "map_25", "MAP speed-density, 4-valve VTEC (0x40000031 != 0)", 4),
        ("fuel_tps", "tps", "2v", "tps_25", "TPS alpha-N, 2-valve (0x40000031 == 0)", 8),
        ("fuel_tps", "tps", "4v", "tps_25", "TPS alpha-N, 4-valve VTEC (0x40000031 != 0)", 12),
    )
    for cat, mode, vtec, x_ax, desc, base_idx in fuel_groups:
        for cyl in range(1, 5):
            idx = base_idx + (cyl - 1)
            maps.append(MapSpec(
                name=f"fuel_{mode}_{vtec}_cyl{cyl}",
                category=cat,
                z_address=0x351E0 + idx * MAP_2D_STRIDE,
                rows=ROWS,
                cols=COLS,
                elem_bytes=2,
                x_axis=x_ax,
                y_axis="rpm_35",
                z_unit="raw",
                note=(
                    f"Cylinder {cyl} {desc} fuel map (35x25 u16be + 0x0000 pad); "
                    f"ptr @0x{0x350F0 + idx * 4:05X}, dispatch @0x1A166."
                ),
                has_trailing_pad=True,
            ))

    maps.append(MapSpec(
        name="ign_fallback",
        category="ign_fallback",
        z_address=0x3DE34,
        rows=ROWS,
        cols=1,
        elem_bytes=2,
        x_axis=None,
        y_axis="rpm_35",
        z_unit="raw",
        note=(
            "1D fallback ignition curve (35x1 u16be + 0x0000 pad, stock 203..544); "
            "selected when RAM 0x40000491 != 0 or gear == 0 (@0x20318..0x2033C)."
        ),
        has_trailing_pad=True,
    ))
    maps.append(MapSpec(
        name="ign_neutral",
        category="ign",
        z_address=0x3DE7C,
        rows=ROWS,
        cols=COLS,
        elem_bytes=2,
        x_axis="tps_25",
        y_axis="rpm_35",
        z_unit="raw",
        note=(
            "Neutral/aux 2D ignition map (35x25 u16be + 0x0000 pad, stock 203..970); "
            "ref @0x203DA, clamped <= 1024 @0x34124."
        ),
        has_trailing_pad=True,
    ))

    bank_descs = (
        (0, "active gears 1..6 (gear <= 7)"),
        (1, "gear > *(u8*)0x3DDCE=7 (unselected on stock 6-speed; equals bank0 stock)"),
        (2, "gear > *(u8*)0x3DDCF=7 (unselected on stock 6-speed; equals bank0 stock)"),
    )
    for bank, b_desc in bank_descs:
        for v_idx, (vtec, v_desc) in enumerate((("2v", "2-valve"), ("4v", "4-valve VTEC"))):
            for cyl in range(1, 5):
                idx = bank * 8 + v_idx * 4 + (cyl - 1)
                maps.append(MapSpec(
                    name=f"ign_bank{bank}_{vtec}_cyl{cyl}",
                    category="ign",
                    z_address=0x3E554 + idx * MAP_2D_STRIDE,
                    rows=ROWS,
                    cols=COLS,
                    elem_bytes=2,
                    x_axis="tps_25",
                    y_axis="rpm_35",
                    z_unit="raw",
                    note=(
                        f"Bank {bank} {v_desc} cylinder {cyl} ignition map (35x25 u16be + "
                        f"0x0000 pad); ptr @0x{0x3DDD4 + idx * 4:05X}; {b_desc}; clamped "
                        "<= 1024 @0x34124."
                    ),
                    has_trailing_pad=True,
                ))

    for g in range(1, 7):
        maps.append(MapSpec(
            name=f"ign_ceiling_gear{g}",
            category="ign_ceiling",
            z_address=0x49704 + (g - 1) * MAP_1D_STRIDE,
            rows=ROWS,
            cols=1,
            elem_bytes=2,
            x_axis=None,
            y_axis="rpm_35",
            z_unit="raw",
            note=(
                f"Gear {g} 1D ignition ceiling curve (35x1 u16be + 0x0000 pad, stock "
                f"216..598); ptr @0x{0x496C8 + (g - 1) * 4:05X}, lookup @0x21E5C; "
                "exit ramp step 4 @0x496E0."
            ),
            has_trailing_pad=True,
        ))

    maps.append(MapSpec(
        name="rev_limit_main",
        category="rev_limit_main",
        z_address=0x3CB6C,
        rows=1,
        cols=2,
        elem_bytes=2,
        x_axis=None,
        y_axis=None,
        z_unit="RPM",
        note=(
            "Main fuel-cut rev limiter [resume_rpm, cut_rpm] (stock 12100/12300 RPM); "
            "hysteresis @0x34778 called at @0x1D33C (loads @0x1D332/@0x1D336)."
        ),
        has_trailing_pad=False,
    ))
    maps.append(MapSpec(
        name="rev_limit_ign_offset",
        category="rev_limit_offset",
        z_address=0x498B6,
        rows=1,
        cols=1,
        elem_bytes=2,
        x_axis=None,
        y_axis=None,
        z_unit="RPM",
        note=(
            "Spark-cut RPM offset added to rev_limit_main at @0x220BC..0x220CE "
            "(stock +800 RPM -> 12900/13100 RPM hard cut)."
        ),
        has_trailing_pad=False,
    ))
    return tuple(maps)


MAPS: tuple[MapSpec, ...] = _build_maps()
assert len(MAPS) == 50


def _assert_layout_disjoint() -> None:
    seen: set[int] = set()
    protected = (
        set(range(0, BOOT_END))
        | set(range(APP_HEADER_OFFSET, APP_HEADER_OFFSET + APP_HEADER_LEN))
        | set(range(IGN_THRESH_OFFSET, IGN_THRESH_OFFSET + len(IGN_THRESH_EXPECTED)))
        | set(range(IGN_CEIL_HDR_OFFSET, IGN_CEIL_HDR_OFFSET + len(IGN_CEIL_HDR_EXPECTED)))
        | set(range(IGN_CEIL_STEPS_OFFSET, IGN_CEIL_STEPS_OFFSET + 12))
        | set(range(PRE_SW_OFFSET, FLASH_SIZE))
    )
    for pt in PTR_TABLES:
        protected |= set(range(pt.address, pt.address + len(pt.expected) * 4))
    for ax in AXES:
        protected |= set(range(ax.address, ax.address + ax.count * ax.elem_bytes + 2))
    for spec in MAPS:
        span = set(range(spec.z_address, spec.z_address + spec.byte_size))
        assert not (span & seen), f"overlapping map {spec.name}"
        assert not (span & protected), f"{spec.name} hits protected byte"
        seen |= span
        if spec.has_trailing_pad:
            pad_span = {spec.z_address + spec.byte_size, spec.z_address + spec.byte_size + 1}
            assert not (pad_span & seen), f"{spec.name} pad overlaps map"


_assert_layout_disjoint()

_AXIS_BY_NAME: dict[str, AxisSpec] = {a.name: a for a in AXES}
_MAP_BY_NAME: dict[str, MapSpec] = {m.name: m for m in MAPS}

PROFILES: tuple[CalibrationProfile, ...] = (
    CalibrationProfile(
        ecu_id="38770-MJM-D14",
        part_number="38770-MJM-D14",
        sw_id="MJMA307",
        sw_id_raw=SW_ID_RAW,
        ecm_id="01017A0103",
        ecm_id_raw=ECM_ID_RAW,
        chassis="RC79",
        model="Honda VFR800F",
        years="2014-2020",
        region="EU/ED",
        source_repo="sylwek1234/Honda-Diagnostic-Tool@84e4d348 (GPL-3.0-or-later)",
        reference_sha256="539f3af6c7424c05284c93e3d25babca67f3697b5894164a8863fca41f09db6c",
        reference_md5="4839ee08ac6e06d80bf9e21ae0b7a2e1",
        axis_by_name=_AXIS_BY_NAME,
        map_by_name=_MAP_BY_NAME,
    ),
)

_BY_SW: dict[bytes, CalibrationProfile] = {p.sw_id_raw: p for p in PROFILES}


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
    return list(struct.unpack_from(f">{ax.count}H", data, ax.address))


def verify_image(raw: bytes | bytearray | memoryview) -> VerificationReport:
    """Verify a 512 KiB Honda Keihin VFR800F RC79 MPC560x VLE image."""
    data = bytes(raw)
    size = len(data)
    sha256 = hashlib.sha256(data).hexdigest()

    if size != FLASH_SIZE:
        return _fail_early(size, sha256, f"expected {FLASH_SIZE} (512 KiB) bytes, got {size}")

    boot_sum = sum(data[:BOOT_END]) & 0xFF
    app_sum = sum(data[BOOT_END:]) & 0xFF
    full_sum = (boot_sum + app_sum) & 0xFF
    stored = data[CHECKSUM_OFFSET]

    sw_raw = data[SW_ID_OFFSET : SW_ID_OFFSET + 8]
    sw_text = sw_raw.rstrip(b"\x00 ").decode("ascii", errors="replace")
    ecm_raw = data[ECM_ID_OFFSET : ECM_ID_OFFSET + 5]
    ecm_hex = ecm_raw.hex().upper()
    early_kw: dict[str, Any] = {
        "sw_id": sw_text,
        "ecm_id": ecm_hex,
        "checksum_offset": CHECKSUM_OFFSET,
        "stored": stored,
        "boot_sum": boot_sum,
        "app_sum": app_sum,
        "full_sum": full_sum,
    }
    prof = _BY_SW.get(sw_raw)
    if prof is None:
        return _fail_early(size, sha256, f"unsupported MJM SW ID ({sw_raw!r})", **early_kw)
    if ecm_raw != prof.ecm_id_raw:
        return _fail_early(
            size,
            sha256,
            f"unsupported MJM ECMID {ecm_hex} at 0x{ECM_ID_OFFSET:05X}",
            **early_kw,
        )
    if data[CHECKSUM_OFFSET + 1 : size] != TAIL_SUFFIX:
        return _fail_early(
            size,
            sha256,
            f"tail suffix at 0x{CHECKSUM_OFFSET + 1:05X} does not match {CHECKSUM_LAYOUT}",
            **early_kw,
        )

    errors: list[str] = []

    if data[BOOT_PAD_START:BOOT_END] != b"\xff" * (BOOT_END - BOOT_PAD_START):
        errors.append(f"expected erased 0xFF boot tail 0x{BOOT_PAD_START:05X}..0x{BOOT_END:05X}")
    if data[APP_HEADER_OFFSET : APP_HEADER_OFFSET + APP_HEADER_LEN] != APP_HEADER_EXPECTED:
        errors.append(
            f"unexpected read-only app header/MIKRTH/ECMID bytes at 0x{APP_HEADER_OFFSET:05X}"
        )
    if data[PRE_SW_OFFSET : PRE_SW_OFFSET + len(PRE_SW_EXPECTED)] != PRE_SW_EXPECTED:
        errors.append(f"unexpected pre-SW header bytes at 0x{PRE_SW_OFFSET:05X}")
    if data[POST_SW_FF_START:TAIL_FOOTER_OFFSET] != b"\xff" * (
        TAIL_FOOTER_OFFSET - POST_SW_FF_START
    ):
        errors.append(
            f"expected erased 0xFF region 0x{POST_SW_FF_START:05X}..0x{TAIL_FOOTER_OFFSET:05X}"
        )
    if data[TAIL_FOOTER_OFFSET : TAIL_FOOTER_OFFSET + len(TAIL_FOOTER)] != TAIL_FOOTER:
        errors.append(f"unexpected 18-byte tail footer at 0x{TAIL_FOOTER_OFFSET:05X}")
    if data[TAIL_FOOTER_OFFSET + len(TAIL_FOOTER) : CHECKSUM_OFFSET] != (
        b"\xff" * TAIL_FOOTER_PAD_LEN
    ):
        errors.append(
            f"missing {TAIL_FOOTER_PAD_LEN}-byte 0xFF pad before 0x{CHECKSUM_OFFSET:05X}"
        )
    if data[IGN_THRESH_OFFSET : IGN_THRESH_OFFSET + len(IGN_THRESH_EXPECTED)] != (
        IGN_THRESH_EXPECTED
    ):
        errors.append(f"unexpected ign bank thresholds/pad at 0x{IGN_THRESH_OFFSET:05X}")
    if data[IGN_CEIL_HDR_OFFSET : IGN_CEIL_HDR_OFFSET + len(IGN_CEIL_HDR_EXPECTED)] != (
        IGN_CEIL_HDR_EXPECTED
    ):
        errors.append(f"unexpected ign ceiling header at 0x{IGN_CEIL_HDR_OFFSET:05X}")
    got_steps = struct.unpack_from(">6H", data, IGN_CEIL_STEPS_OFFSET)
    if got_steps != IGN_CEIL_STEPS_EXPECTED:
        errors.append(
            f"unexpected ign ceiling exit steps {list(got_steps)} at "
            f"0x{IGN_CEIL_STEPS_OFFSET:05X}"
        )

    for off, expected_word in CODE_WORDS:
        got_word = struct.unpack_from(">I", data, off)[0]
        if got_word != expected_word:
            errors.append(
                f"code word 0x{got_word:08X} at 0x{off:05X} != 0x{expected_word:08X}"
            )

    for pt in PTR_TABLES:
        got = struct.unpack_from(f">{len(pt.expected)}I", data, pt.address)
        if got != pt.expected:
            errors.append(f"pointer table {pt.label!r} mismatch at 0x{pt.address:05X}")

    for ax in AXES:
        vals = _read_axis(data, ax)
        if not all(vals[i] < vals[i + 1] for i in range(ax.count - 1)):
            errors.append(f"axis {ax.name!r} at 0x{ax.address:05X} is not strictly increasing")
        if struct.unpack_from(">H", data, ax.pad_offset)[0] != 0:
            errors.append(f"non-zero axis alignment pad at 0x{ax.pad_offset:05X}")

    for spec in MAPS:
        if spec.has_trailing_pad:
            pad_off = spec.z_address + spec.byte_size
            if struct.unpack_from(">H", data, pad_off)[0] != 0:
                errors.append(
                    f"non-zero trailing pad after {spec.name!r} at 0x{pad_off:05X}"
                )

    layout_ok = not errors

    boot_bypass = data[BOOT_BYPASS_OFFSET]
    app_bypass = data[APP_BYPASS_OFFSET]
    bypass_ok = (boot_bypass == 0) and ((app_bypass & APP_BYPASS_BIT_MASK) == 0)
    if boot_bypass != 0:
        errors.append(
            f"boot checksum bypass byte at 0x{BOOT_BYPASS_OFFSET:05X} is "
            f"0x{boot_bypass:02X} != 0; refusing image"
        )
    if (app_bypass & APP_BYPASS_BIT_MASK) != 0:
        errors.append(
            f"app checksum bypass bit 7 is set at 0x{APP_BYPASS_OFFSET:05X} "
            f"(0x{app_bypass:02X}); refusing image"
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


def _read_u16(buf: bytes | bytearray, off: int) -> int:
    return (buf[off] << 8) | buf[off + 1]


def _write_u16(buf: bytearray, off: int, val: int) -> None:
    struct.pack_into(">H", buf, off, val)


def _max_raw_for(spec: MapSpec) -> int:
    return IGN_MAX_RAW if spec.category in OFFSET_CATEGORIES else FUEL_U16_MAX_RAW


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
    """Read-only inspection of a verified Honda Keihin VFR800F RC79 image."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaKeihinMjmError(
            rep.blocked_reason or "cannot inspect unverified VFR800F MJM image"
        )
    prof = rep.profile
    if map_name is not None and map_name not in prof.map_by_name:
        raise HondaKeihinMjmError(f"unknown map {map_name!r} for {prof.ecu_id}")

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
        "mikrth_offset": f"0x{MIKRTH_OFFSET:05X}",
        "flash_size": FLASH_SIZE,
        "chassis": prof.chassis,
        "model": prof.model,
        "years": prof.years,
        "mcu": MCU,
        "region": prof.region,
        "source_repo": prof.source_repo,
        "boot_end": f"0x{BOOT_END:05X}",
        "boot_bypass_offset": f"0x{BOOT_BYPASS_OFFSET:05X}",
        "app_bypass_offset": f"0x{APP_BYPASS_OFFSET:05X}",
        "ign_bank_thresholds_offset": f"0x{IGN_THRESH_OFFSET + 2:05X}",
        "ign_bank_thresholds": [IGN_THRESH_EXPECTED[2], IGN_THRESH_EXPECTED[3]],
        "ign_bank_note": IGN_BANK_NOTE,
        "ign_ceiling_note": IGN_CEIL_NOTE,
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
        raise HondaKeihinMjmError(f"{label} must be an integer")
    return val


def _require_num(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise HondaKeihinMjmError(f"{label} must be a finite number")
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
        raise HondaKeihinMjmError("edits must be a JSON list")
    data = bytes(raw)
    src_sha = hashlib.sha256(data).hexdigest()
    if expected_source_sha256 is not None:
        if not isinstance(expected_source_sha256, str) or src_sha != expected_source_sha256.strip():
            raise HondaKeihinMjmError(
                f"source SHA-256 mismatch: expected {expected_source_sha256!r}, got {src_sha}"
            )

    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok or not rep.repairable:
        raise HondaKeihinMjmError(rep.blocked_reason or "image cannot be verified or edited")
    if not rep.checksum_ok and not allow_checksum_repair:
        raise HondaKeihinMjmError(
            "source checksum is invalid; pass allow_checksum_repair=true to repair it"
        )

    prof = rep.profile
    by_name = prof.map_by_name
    out = bytearray(data)
    touched: set[int] = set()
    changed_cells = 0
    applied: list[dict[str, Any]] = []

    def _claim(off: int, length: int, label: str) -> None:
        if off < 0x351E0 or off + length > 0x498B8:
            raise HondaKeihinMjmError(
                f"refusing to write outside editable calibration region at 0x{off:05X}"
            )
        span = set(range(off, off + length))
        if span & touched:
            raise HondaKeihinMjmError(f"overlapping edit touching {label} at 0x{off:05X}")
        touched.update(span)

    for idx, ed in enumerate(edits):
        if not isinstance(ed, dict):
            raise HondaKeihinMjmError(f"edit[{idx}] must be a JSON object")
        kind = ed.get("kind")
        mname = ed.get("map")
        if not isinstance(mname, str) or mname not in by_name:
            raise HondaKeihinMjmError(f"edit[{idx}] unknown map {mname!r} for {prof.ecu_id}")
        spec = by_name[mname]

        if kind == "cell":
            extra = set(ed) - {"kind", "map", "row", "col", "raw"}
            if extra:
                raise HondaKeihinMjmError(f"edit[{idx}] unknown cell fields: {sorted(extra)}")
            if spec.category not in MAP_CATEGORIES:
                raise HondaKeihinMjmError(
                    f"edit[{idx}] use rev_limit/scalar kind for {spec.category!r}"
                )
            row = _require_int(ed.get("row"), f"edit[{idx}].row")
            col = _require_int(ed.get("col"), f"edit[{idx}].col")
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            if not (0 <= row < spec.rows and 0 <= col < spec.cols):
                raise HondaKeihinMjmError(
                    f"edit[{idx}] ({row},{col}) outside {spec.rows}x{spec.cols}"
                )
            off = spec.z_address + (row * spec.cols + col) * 2
            old_raw = _read_u16(out, off)
            hi = _max_raw_for(spec)
            if not (0 <= new_raw <= hi):
                raise HondaKeihinMjmError(f"edit[{idx}].raw {new_raw} outside 0..{hi}")
            if spec.category in OFFSET_CATEGORIES:
                if abs(new_raw - old_raw) > IGN_DELTA_MAX:
                    raise HondaKeihinMjmError(
                        f"edit[{idx}] ignition delta {new_raw - old_raw:+d} "
                        f"exceeds +-{IGN_DELTA_MAX}"
                    )
            else:
                margin = max(
                    int(math.ceil(abs(old_raw) * SCALE_PCT_MAX / 100.0)),
                    CELL_SMALL_ABS_MARGIN,
                )
                if abs(new_raw - old_raw) > margin:
                    raise HondaKeihinMjmError(
                        f"edit[{idx}] delta {new_raw - old_raw:+d} exceeds +-{margin} "
                        f"(+-{SCALE_PCT_MAX:.0f}% / min +-{CELL_SMALL_ABS_MARGIN})"
                    )
            _claim(off, 2, f"{spec.name}[{row},{col}]")
            if new_raw != old_raw:
                _write_u16(out, off, new_raw)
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
                raise HondaKeihinMjmError(f"edit[{idx}] unknown scale fields: {sorted(extra)}")
            if spec.category not in SCALE_CATEGORIES:
                raise HondaKeihinMjmError(
                    f"edit[{idx}] kind='scale' is not allowed on {spec.category!r} maps"
                )
            pct = _require_num(ed.get("pct"), f"edit[{idx}].pct")
            if not (-SCALE_PCT_MAX <= pct <= SCALE_PCT_MAX):
                raise HondaKeihinMjmError(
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
                    _write_u16(out, off, new_raw)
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
                raise HondaKeihinMjmError(f"edit[{idx}] unknown offset fields: {sorted(extra)}")
            if spec.category not in OFFSET_CATEGORIES:
                raise HondaKeihinMjmError(
                    f"edit[{idx}] kind='offset' is allowed on ignition maps only"
                )
            delta = _require_int(ed.get("delta_raw"), f"edit[{idx}].delta_raw")
            if not (-IGN_DELTA_MAX <= delta <= IGN_DELTA_MAX):
                raise HondaKeihinMjmError(
                    f"edit[{idx}].delta_raw {delta} exceeds +-{IGN_DELTA_MAX}"
                )
            _claim(spec.z_address, spec.byte_size, spec.name)
            delta_cnt = 0
            for i in range(spec.cells):
                off = spec.z_address + i * 2
                old_raw = _read_u16(out, off)
                new_raw = max(0, min(IGN_MAX_RAW, old_raw + delta))
                if new_raw != old_raw:
                    _write_u16(out, off, new_raw)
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
                raise HondaKeihinMjmError(
                    f"edit[{idx}] unknown rev_limit fields: {sorted(extra)}"
                )
            if spec.category not in PAIR_CATEGORIES:
                raise HondaKeihinMjmError(
                    f"edit[{idx}] kind='rev_limit' requires a rev-limit pair, got {spec.name!r}"
                )
            resume = _require_int(ed.get("resume_rpm"), f"edit[{idx}].resume_rpm")
            cut = _require_int(ed.get("cut_rpm"), f"edit[{idx}].cut_rpm")
            old_res, old_cut = struct.unpack_from(">HH", out, spec.z_address)
            if not (REV_MAIN_MIN_RPM <= resume <= REV_MAIN_MAX_RPM):
                raise HondaKeihinMjmError(
                    f"edit[{idx}].resume_rpm {resume} outside "
                    f"{REV_MAIN_MIN_RPM}..{REV_MAIN_MAX_RPM}"
                )
            if not (REV_MAIN_MIN_RPM <= cut <= REV_MAIN_MAX_RPM):
                raise HondaKeihinMjmError(
                    f"edit[{idx}].cut_rpm {cut} outside {REV_MAIN_MIN_RPM}..{REV_MAIN_MAX_RPM}"
                )
            if cut - resume < REV_PAIR_MIN_HYST_RPM:
                raise HondaKeihinMjmError(
                    f"edit[{idx}] cut_rpm - resume_rpm must be >= {REV_PAIR_MIN_HYST_RPM}"
                )
            if (
                abs(resume - old_res) > REV_PAIR_DELTA_MAX_RPM
                or abs(cut - old_cut) > REV_PAIR_DELTA_MAX_RPM
            ):
                raise HondaKeihinMjmError(
                    f"edit[{idx}] rev-limit step exceeds +-{REV_PAIR_DELTA_MAX_RPM} RPM "
                    f"(current {old_res}/{old_cut})"
                )
            _claim(spec.z_address, 4, spec.name)
            if resume != old_res:
                _write_u16(out, spec.z_address, resume)
                changed_cells += 1
            if cut != old_cut:
                _write_u16(out, spec.z_address + 2, cut)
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
                raise HondaKeihinMjmError(f"edit[{idx}] unknown scalar fields: {sorted(extra)}")
            if spec.category not in SCALAR_CATEGORIES:
                raise HondaKeihinMjmError(
                    f"edit[{idx}] kind='scalar' is only for scalar limiter entries"
                )
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            old_raw = _read_u16(out, spec.z_address)
            if not (REV_IGN_OFFSET_MIN_RPM <= new_raw <= REV_IGN_OFFSET_MAX_RPM):
                raise HondaKeihinMjmError(
                    f"edit[{idx}].raw {new_raw} outside "
                    f"{REV_IGN_OFFSET_MIN_RPM}..{REV_IGN_OFFSET_MAX_RPM}"
                )
            if abs(new_raw - old_raw) > REV_IGN_OFFSET_DELTA_MAX_RPM:
                raise HondaKeihinMjmError(
                    f"edit[{idx}] scalar step exceeds +-{REV_IGN_OFFSET_DELTA_MAX_RPM} RPM "
                    f"(current {old_raw})"
                )
            _claim(spec.z_address, 2, spec.name)
            if new_raw != old_raw:
                _write_u16(out, spec.z_address, new_raw)
                changed_cells += 1
            applied.append({
                "kind": "scalar",
                "map": spec.name,
                "before": old_raw,
                "after": new_raw,
            })

        else:
            raise HondaKeihinMjmError(
                f"edit[{idx}] unsupported kind {kind!r}; expected "
                "'cell', 'scale', 'offset', 'rev_limit', or 'scalar'"
            )

    repaired = _cs.repair_honda_keihin(bytes(out))
    if repaired[:BOOT_END] != data[:BOOT_END]:
        raise HondaKeihinMjmError("internal guard: bootloader region changed")
    if (
        repaired[APP_HEADER_OFFSET : APP_HEADER_OFFSET + APP_HEADER_LEN]
        != data[APP_HEADER_OFFSET : APP_HEADER_OFFSET + APP_HEADER_LEN]
    ):
        raise HondaKeihinMjmError("internal guard: app header/MIKRTH/ECMID bytes changed")
    allowed = touched | {CHECKSUM_OFFSET}
    changed_bytes = 0
    for i in range(FLASH_SIZE):
        if repaired[i] != data[i]:
            if i not in allowed:
                raise HondaKeihinMjmError(
                    f"internal guard: unexpected byte change at 0x{i:05X}"
                )
            changed_bytes += 1

    post = verify_image(repaired)
    if not post.ok:
        raise HondaKeihinMjmError(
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
    """Export a clean-room TunerPro 1.60 XDF for a verified VFR800F RC79 image."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaKeihinMjmError(
            rep.blocked_reason or "cannot export XDF for unverified image"
        )
    prof = rep.profile
    ax_map = prof.axis_by_name
    def_title = title or f"{prof.model} {prof.chassis} ({prof.part_number}) — {prof.sw_id}"
    desc = f"{MCU}; {CSUM_LOOP_NOTE} Offline only (hardware_tested=false)."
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
            'regionflags="0x0" name="Flash" desc="MPC560x PowerPC VLE 512 KiB flash" />'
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
        f"Honda Keihin VFR800F RC79: {p['part_number']} ({p['sw_id']} @{p['sw_id_offset']}, "
        f"ECMID {p['ecm_id']}, 512 KiB) — {p['model']}",
        f"  MCU:      {p['mcu']}",
        f"  Region:   {p['region']} ({p['years']}) [{p['source_repo']}]",
        f"  SHA-256:  {v['sha256']} "
        f"({'matches stock pin' if p['matches_reference_sha256'] else 'differs from stock pin'})",
        f"  Checksum: {v['checksum_layout']} @{v['checksum_offset']} = {v['stored_checksum']} "
        f"(boot={v['boot_sum']}, app={v['app_sum']}, full={v['full_sum']}, "
        f"bypass={'ok' if v['bypass_ok'] else 'SET'}, ok={v['ok']})",
        f"  Ign thr:  {p['ign_bank_thresholds']} @{p['ign_bank_thresholds_offset']}",
        f"  Maps:     {len(report['maps'])} entries "
        "(offline only; flash_ready=False, hardware_tested=False)",
    ]
    if v["blocked_reason"]:
        lines.append(f"  Blocked:  {v['blocked_reason']}")
    for m in report["maps"]:
        shape = f"{m['rows']}x{m['cols']}"
        lines.append(
            f"    {m['z_offset']}  {shape:>5s}  u16be  "
            f"{m['name']:<24s}  {m['raw_range'][0]}..{m['raw_range'][1]} {m['z_unit']}"
        )
    return "\n".join(lines)
