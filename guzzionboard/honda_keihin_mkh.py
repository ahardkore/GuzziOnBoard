"""Clean-room offline verifier, editor, and XDF exporter for Honda Keihin X-ADV 750.

Covers the verified 512 KiB big-endian Freescale/ST MPC560x/SPC560x PowerPC VLE
stock calibration ``38770-MKH-D42`` (``MKHF204\\x00``, Honda X-ADV 750 RC95
35 kW / 48 HP, 2018–2019, 745 cc parallel twin DCT). No firmware images are
bundled; offline-only (``hardware_tested = False``; ``flash_ready = False``):

* ``38770-MKH-D42`` (``MKHF204\\x00`` ``@0x776C4``, ``pre_sw = 030303030301FFFF``
  ``@0x776BC``, stock checksum ``0xB1`` ``@0x7FFF8``). Byte-identical across
  ``kaivyy/ApexECUVault@9fb8f2f5`` (MIT), ``AlexKovalevich/HondaECU@db0a6cb8``
  (GPL-3.0), ``aeaphichart/HondaECU-1@b59ae98b`` (GPL-3.0), and the repository's
  ``honda_keihin_corpus.json`` pin. Note: the upstream file named
  ``38770-MKH-D22.bin`` in ``ApexECUVault`` and ``aeaphichart/HondaECU-1`` is
  byte-identical to ``38770-MKH-D42.bin``; this module keys on the pinned corpus
  part number ``38770-MKH-D42``. Upstream directories are labeled
  ``ADV750_MKH_2017-2018``, while ``38770-MKH-D42`` is the 2018–2019 35 kW
  (7500 RPM redline) calibration. Unlike ``CB500``/``CB650``, no ``MIKRTH``
  marker or 5-byte ASCII-padded ECMID string is stored in flash.

The 512 KiB parallel-twin calibration shares the ``CB500`` MPC560x architecture:
25-column ``tps_25`` (``0..795``) and ``map_25`` (``96..594``) axes, 35-row
``rpm_35`` (``600..7500`` RPM) axis, trailing ``0x0000`` 4-byte alignment pads
on every axis and map, and the identical 18-byte footer
``57c3f880e4f720eaf140defd0d08e8f303e8`` at ``0x7FFD0``. Exposes **21 active
entries** (all ``u16be``):

* 4 fuel maps (``35x25 u16be``, stride ``0x6D8``): ``fuel_map_cyl1``
  (``0x6D2F0``, ``339..9600``), ``fuel_map_cyl2`` (``0x6D9C8``, ``338..10090``),
  ``fuel_tps_cyl1`` (``0x6E0A0``, ``385..9600``), ``fuel_tps_cyl2``
  (``0x6E778``, ``383..10090``). Fuel loop at ``0x446FA..0x4477E`` explicitly
  bounds ``r31 < 2`` (``se_cmpi r31, 2`` at ``0x44750``).
* 1 ``ign_fallback`` 1D curve (``35x1 u16be`` ``@0x706AC``, ``116..441``, used
  when ``0x400005D9 != 0`` or ``gear == 0`` at ``0x4BCC4..0x4BCEE``).
* 8 2D ignition maps (``35x25 u16be``, stride ``0x6D8``, runtime-clamped
  ``<= 1024`` by ``@0x15E64``): ``ign_aux_cyl1..2`` (``0x706F4``/``0x70DCC``,
  selected when ``gear == 7`` or ``*(s8*)0x40000070 != 0`` at ``0x4BD06``,
  differs from ``bank_lo/mid/hi`` in 64 cells per cylinder in columns 0..1),
  ``ign_bank_lo_cyl1..2`` (``0x714A4``/``0x71B7C``), ``ign_bank_mid_cyl1..2``
  (``0x72254``/``0x7292C``), and ``ign_bank_hi_cyl1..2``
  (``0x73004``/``0x736DC``). Bank thresholds at ``0x706A8..0x706A9`` are
  ``(thr_hi=1, thr_lo=1)``; in stock, ``bank_lo == bank_mid == bank_hi`` per
  cylinder (``cyl1`` ``116..751``, ``cyl2`` ``116..759``).
* 6 per-gear 1D ignition ceiling curves ``ign_ceiling_gear1..6`` (``35x1 u16be``,
  stride ``0x48``, ``0x73FE8..0x74150``; ptr table ``@0x73FAC``; all 6 equal
  ``ign_fallback`` ``116..441`` in stock; read-only timer bytes ``[255]*6`` at
  ``0x73FA4`` and exit ramp steps ``[1024]*6`` ``u16be`` at ``0x73FC4``).
* ``rev_limit_main`` (``1x2 u16be`` ``@0x6FA1C``, ``7300/7500`` RPM via
  hysteresis helper ``@0x15EFC`` at ``0x475A2..0x475F2``).
* ``rev_limit_ign_offset`` (``1x1 u16be`` ``@0x7419A``, ``+2000`` RPM added to
  ``rev_limit_main`` via saturating helper ``@0x15E40`` at ``0x4D426..0x4D498``
  -> ``9300/9500`` RPM hard spark cut).

Checksum verification uses an independent read-only 32 KiB bootloader zero-sum
``[0x00000, 0x08000)`` (``@0x017BC``, ``0x800 x 16`` B, boot bypass byte
``@0x07C42 == 0x00``, boot pad byte ``@0x07C43 = 0xF2``, fault ``0xC300`` to
``@0x018F0``) and startup app zero-sum ``[0x08000, 0x80000)`` (``@0x15F78``,
called ``@0x0838A``, ``15 x 0x800 x 16 = 0x78000`` B, app bypass bit 7
``@0x16954`` ``== 0``, fault ``0xC300`` to ``@0x018F0``; also checked at
``@0x63A0E``). Single-byte repair at ``0x7FFF8`` (``tail-end-8-ff``) delegates
to :func:`guzzionboard.ecu_image_checksums.repair_honda_keihin` only after
confirming layout, boot sum == ``0``, boot bypass byte == ``0``, and app bypass
bit 7 == ``0``.

Excludes the 32 KiB bootloader, code/INTC vectors, ROM pointer tables, axes,
trailing ``0x0000`` 4-byte alignment pads, config/flag bytes
``0x16950..0x16957`` (including app bypass ``0x16954 = 0x31``), ignition bank
thresholds ``0x706A8..0x706A9``, ceiling timer bytes ``0x73FA4..0x73FA9`` and
exit steps ``0x73FC4..0x73FCF``, the disabled neutral/aux limiters
``0x6FA20..0x6FA27`` (``65534/65535/65535/65534``), auxiliary RPM window
``6200/6400`` ``@0x6F6D4``, the unverified ``35x25`` table ``0x75124``
(``610..16748``, ``@0x588C2``), DCT/shift tables, the ``0x7FF00..0x7FFC7``
pointer block, SW ID / ``0x7FFD0`` footer / checksum byte, and all
emissions/immobilizer flags.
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
BOOT_BYPASS_OFFSET = 0x07C42
BOOT_CSUM_OFFSET = 0x07C43
BOOT_PAD_START = 0x07C44

APP_FLAGS_OFFSET = 0x16950
APP_FLAGS_LEN = 8
APP_FLAGS_EXPECTED = bytes.fromhex("432dff8031e0de11")
APP_BYPASS_OFFSET = 0x16954
APP_BYPASS_BIT_MASK = 0x80

PRE_SW_ZEROS_OFFSET = 0x776B0
PRE_SW_ZEROS_LEN = 12
PRE_SW_OFFSET = 0x776BC
PRE_SW_EXPECTED = bytes.fromhex("030303030301ffff")
SW_ID_OFFSET = 0x776C4
SW_ID_RAW = b"MKHF204\x00"
POST_SW_PAD_END = 0x77700

PRE_FOOTER_PAD_OFFSET = 0x7FFC8
PRE_FOOTER_PAD_LEN = 8
TAIL_FOOTER_OFFSET = 0x7FFD0
TAIL_FOOTER = bytes.fromhex("57c3f880e4f720eaf140defd0d08e8f303e8")
TAIL_FOOTER_PAD_LEN = 22  # 0x7FFE2 .. 0x7FFF8
CHECKSUM_OFFSET = 0x7FFF8
CHECKSUM_LAYOUT = "tail-end-8-ff"
TAIL_SUFFIX = b"\xff" * 7  # 0x7FFF9 .. 0x80000

IGN_THRESH_OFFSET = 0x706A8
IGN_THRESH_EXPECTED = bytes.fromhex("01010000")
IGN_CEIL_TIMERS_OFFSET = 0x73FA4
IGN_CEIL_TIMERS_EXPECTED = bytes.fromhex("ffffffffffff0000")
IGN_CEIL_STEPS_OFFSET = 0x73FC4
IGN_CEIL_STEPS_EXPECTED: tuple[int, ...] = (1024, 1024, 1024, 1024, 1024, 1024)

ROWS = 35
COLS = 25
MAP_2D_BYTES = ROWS * COLS * 2  # 0x6D6 (1750 B)
MAP_2D_STRIDE = 0x6D8           # + 0x0000 4-byte alignment pad
MAP_1D_BYTES = ROWS * 2         # 0x046 (70 B)
MAP_1D_STRIDE = 0x048           # + 0x0000 4-byte alignment pad

UPSTREAM_SOURCES = (
    "https://github.com/kaivyy/ApexECUVault/tree/"
    "9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b (MIT; 38770-MKH-D42; none bundled)",
    "https://github.com/AlexKovalevich/HondaECU/tree/"
    "db0a6cb8e516aac2406a231380c93e258c722b7c (GPL-3.0; 38770-MKH-D42; none bundled)",
    "https://github.com/aeaphichart/HondaECU-1/tree/"
    "b59ae98baf092def23d7c34d5ef5f43bd6aba952 (GPL-3.0; 38770-MKH-D42; none bundled)",
)
UPSTREAM_SOURCE = (
    "ApexECUVault@9fb8f2f5 (MIT) + HondaECU@db0a6cb8 (GPL-3.0) + "
    "aeaphichart/HondaECU-1@b59ae98b (GPL-3.0) (3/3 byte-identical 38770-MKH-D42; "
    "upstream MKH-D22.bin is also byte-identical); no binaries bundled; "
    "clean-room MPC560x PowerPC VLE disassembly"
)

# Bounded edit limits (745 cc parallel twin DCT; stock redline 7500 RPM)
SCALE_PCT_MAX = 15.0
CELL_SMALL_ABS_MARGIN = 20
FUEL_U16_MAX_RAW = 0xFFFF
IGN_RUNTIME_CLAMP_RAW = 1024
IGN_MAX_RAW = 1024
IGN_DELTA_MAX = 48

REV_MAIN_MIN_RPM = 4000
REV_MAIN_MAX_RPM = 9000
REV_PAIR_MIN_HYST_RPM = 50
REV_PAIR_DELTA_MAX_RPM = 1000

REV_IGN_OFFSET_MIN_RPM = 100
REV_IGN_OFFSET_MAX_RPM = 2500
REV_IGN_OFFSET_DELTA_MAX_RPM = 1000

MAP_CATEGORIES = frozenset({"fuel_map", "fuel_tps", "ign", "ign_fallback", "ign_ceiling"})
SCALE_CATEGORIES = frozenset({"fuel_map", "fuel_tps"})
OFFSET_CATEGORIES = frozenset({"ign", "ign_fallback", "ign_ceiling"})
PAIR_CATEGORIES = frozenset({"rev_limit_main"})
SCALAR_CATEGORIES = frozenset({"rev_limit_offset"})

MCU = "Freescale/ST MPC560x/SPC560x PowerPC VLE (512 KiB flash, big-endian)"
CSUM_LOOP_NOTE = (
    "Independent read-only boot sum @0x017BC [0x00000,0x08000)==0 (0x800x16 B, boot "
    "bypass @0x07C42==0, pad @0x07C43=0xF2, fault 0xC300 -> @0x018F0); startup app "
    "sum @0x15F78 [0x08000,0x80000)==0 (called @0x0838A, 15x0x800x16 B, app bypass "
    "bit 7 @0x16954==0, fault 0xC300 -> @0x018F0; bypass also checked @0x63A0E); "
    "reflash full-image verify @0x0502E; checksum @0x7FFF8 (tail-end-8-ff)."
)
IGN_BANK_NOTE = (
    "RAM 0x400005D9 != 0 or gear == 0 selects ign_fallback (@0x706AC); gear == 7 or "
    "*(s8*)0x40000070 != 0 selects ign_aux_cyl1..2 (@0x706F4/@0x70DCC, differs in "
    "64 cells/cyl in cols 0..1); otherwise thresholds (thr_hi=1, thr_lo=1) "
    "@0x706A8..0x706A9 select bank_hi (gear >= 1), bank_mid (gear >= 1), or bank_lo "
    "(gear < 1). Stock bank_lo == bank_mid == bank_hi per cylinder. Runtime clamp "
    "<= 1024 @0x15E64."
)
IGN_CEIL_NOTE = (
    "6 per-gear 35x1 u16be curves (@0x73FE8..0x74150, ptr table @0x73FAC, lookup "
    "@0x4D264). All 6 equal ign_fallback (116..441) in stock. Read-only countdown "
    "timers [255]*6 @0x73FA4 and exit ramp steps [1024]*6 u16be @0x73FC4."
)

# 35 disjoint 32-bit big-endian MPC560x VLE word anchors (even-aligned).
CODE_WORDS: tuple[tuple[int, int], ...] = (
    (0x00000, 0x005A005A),
    (0x00004, 0x00000008),
    (0x017BC, 0x182106D8),
    (0x0184E, 0x1808A908),
    (0x01860, 0x318C7C42),
    (0x0186A, 0x70780300),
    (0x08368, 0xD1011821),
    (0x15E64, 0x0C43E402),
    (0x15F78, 0x182106D0),
    (0x15FF0, 0x1800A908),
    (0x16004, 0x2AFCE4C3),
    (0x16010, 0x318C6954),
    (0x1601A, 0x70780300),
    (0x4467E, 0x1C63D2A8),
    (0x446A4, 0x1C63D240),
    (0x446DC, 0x1C63D274),
    (0x4471E, 0x1C09D238),
    (0x44750, 0x2A2FE4E4),
    (0x44766, 0x1D47D230),
    (0x475C4, 0x58A5FA1C),
    (0x4BC62, 0x1C63D2A8),
    (0x4BC8A, 0x1C63D240),
    (0x4BCE8, 0x1C6306AC),
    (0x4BD22, 0x1CC80688),
    (0x4BD5E, 0x312906A8),
    (0x4BD78, 0x1D4C06A0),
    (0x4BDA6, 0x314A06A9),
    (0x4BDB0, 0x1D6C0698),
    (0x4BDDA, 0x1C0C0690),
    (0x4D264, 0x1D253FAC),
    (0x4D342, 0x1D873FC4),
    (0x4D43A, 0x5863FA1C),
    (0x4D43E, 0x581F419A),
    (0x4D44C, 0x598CFA1E),
    (0x4D450, 0x581F419A),
)


class HondaKeihinMkhError(ValueError):
    """Raised when an X-ADV 750 MKH image, edit request, or safety invariant fails."""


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
    ecm_id: str | None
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
    AxisSpec("tps_25", 0x6D240, COLS, 2, "raw", 0x6D272),
    AxisSpec("map_25", 0x6D274, COLS, 2, "raw", 0x6D2A6),
    AxisSpec("rpm_35", 0x6D2A8, ROWS, 2, "RPM", 0x6D2EE),
)

PTR_TABLES: tuple[PtrTableSpec, ...] = (
    PtrTableSpec("fuel_ptrs", 0x6D230, (0x6D2F0, 0x6D9C8, 0x6E0A0, 0x6E778)),
    PtrTableSpec(
        "ign_ptrs",
        0x70688,
        (0x706F4, 0x70DCC, 0x714A4, 0x71B7C, 0x72254, 0x7292C, 0x73004, 0x736DC),
    ),
    PtrTableSpec(
        "ign_ceiling_ptrs",
        0x73FAC,
        (0x73FE8, 0x74030, 0x74078, 0x740C0, 0x74108, 0x74150),
    ),
)

MAPS: tuple[MapSpec, ...] = (
    MapSpec(
        name="fuel_map_cyl1",
        category="fuel_map",
        z_address=0x6D2F0,
        rows=ROWS,
        cols=COLS,
        elem_bytes=2,
        x_axis="map_25",
        y_axis="rpm_35",
        z_unit="raw",
        note=(
            "Cylinder 1 speed-density fuel map (MAP x RPM, 35x25 u16be + 0x0000 pad); "
            "ptr @0x6D230, lookup @0x6328A when RAM 0x400000E8 == 0."
        ),
        has_trailing_pad=True,
    ),
    MapSpec(
        name="fuel_map_cyl2",
        category="fuel_map",
        z_address=0x6D9C8,
        rows=ROWS,
        cols=COLS,
        elem_bytes=2,
        x_axis="map_25",
        y_axis="rpm_35",
        z_unit="raw",
        note=(
            "Cylinder 2 speed-density fuel map (MAP x RPM, 35x25 u16be + 0x0000 pad); "
            "ptr @0x6D234, lookup @0x6328A when RAM 0x400000E8 == 0."
        ),
        has_trailing_pad=True,
    ),
    MapSpec(
        name="fuel_tps_cyl1",
        category="fuel_tps",
        z_address=0x6E0A0,
        rows=ROWS,
        cols=COLS,
        elem_bytes=2,
        x_axis="tps_25",
        y_axis="rpm_35",
        z_unit="raw",
        note=(
            "Cylinder 1 alpha-N fuel map (TPS x RPM, 35x25 u16be + 0x0000 pad); "
            "ptr @0x6D238, lookup @0x6328A when RAM 0x400000E8 != 0."
        ),
        has_trailing_pad=True,
    ),
    MapSpec(
        name="fuel_tps_cyl2",
        category="fuel_tps",
        z_address=0x6E778,
        rows=ROWS,
        cols=COLS,
        elem_bytes=2,
        x_axis="tps_25",
        y_axis="rpm_35",
        z_unit="raw",
        note=(
            "Cylinder 2 alpha-N fuel map (TPS x RPM, 35x25 u16be + 0x0000 pad); "
            "ptr @0x6D23C, lookup @0x6328A when RAM 0x400000E8 != 0."
        ),
        has_trailing_pad=True,
    ),
    MapSpec(
        name="ign_fallback",
        category="ign_fallback",
        z_address=0x706AC,
        rows=ROWS,
        cols=1,
        elem_bytes=2,
        x_axis=None,
        y_axis="rpm_35",
        z_unit="raw",
        note=(
            "1D fallback ignition curve (35x1 u16be + 0x0000 pad); lookup @0x6309A "
            "when RAM 0x400005D9 != 0 or gear == 0 (@0x4BCC4..0x4BCEE)."
        ),
        has_trailing_pad=True,
    ),
    MapSpec(
        name="ign_aux_cyl1",
        category="ign",
        z_address=0x706F4,
        rows=ROWS,
        cols=COLS,
        elem_bytes=2,
        x_axis="tps_25",
        y_axis="rpm_35",
        z_unit="raw",
        note=(
            "Cylinder 1 aux ignition map (35x25 u16be + 0x0000 pad); ptr @0x70688, "
            "selected when gear == 7 or *(s8*)0x40000070 != 0 (@0x4BD06); clamped "
            "<= 1024 @0x15E64. Differs from bank_lo/mid/hi in 64 cells (cols 0..1)."
        ),
        has_trailing_pad=True,
    ),
    MapSpec(
        name="ign_aux_cyl2",
        category="ign",
        z_address=0x70DCC,
        rows=ROWS,
        cols=COLS,
        elem_bytes=2,
        x_axis="tps_25",
        y_axis="rpm_35",
        z_unit="raw",
        note=(
            "Cylinder 2 aux ignition map (35x25 u16be + 0x0000 pad); ptr @0x7068C, "
            "selected when gear == 7 or *(s8*)0x40000070 != 0 (@0x4BD06); clamped "
            "<= 1024 @0x15E64. Differs from bank_lo/mid/hi in 64 cells (cols 0..1)."
        ),
        has_trailing_pad=True,
    ),
    MapSpec(
        name="ign_bank_lo_cyl1",
        category="ign",
        z_address=0x714A4,
        rows=ROWS,
        cols=COLS,
        elem_bytes=2,
        x_axis="tps_25",
        y_axis="rpm_35",
        z_unit="raw",
        note=(
            "Cylinder 1 bank_lo ignition map (35x25 u16be + 0x0000 pad); ptr @0x70690, "
            "gear < thr_lo (@0x706A9 = 1); clamped <= 1024 @0x15E64. Equal to mid/hi stock."
        ),
        has_trailing_pad=True,
    ),
    MapSpec(
        name="ign_bank_lo_cyl2",
        category="ign",
        z_address=0x71B7C,
        rows=ROWS,
        cols=COLS,
        elem_bytes=2,
        x_axis="tps_25",
        y_axis="rpm_35",
        z_unit="raw",
        note=(
            "Cylinder 2 bank_lo ignition map (35x25 u16be + 0x0000 pad); ptr @0x70694, "
            "gear < thr_lo (@0x706A9 = 1); clamped <= 1024 @0x15E64. Equal to mid/hi stock."
        ),
        has_trailing_pad=True,
    ),
    MapSpec(
        name="ign_bank_mid_cyl1",
        category="ign",
        z_address=0x72254,
        rows=ROWS,
        cols=COLS,
        elem_bytes=2,
        x_axis="tps_25",
        y_axis="rpm_35",
        z_unit="raw",
        note=(
            "Cylinder 1 bank_mid ignition map (35x25 u16be + 0x0000 pad); ptr @0x70698, "
            "gear >= thr_lo and < thr_hi (@0x706A8..0x706A9 = 1,1); clamped <= 1024."
        ),
        has_trailing_pad=True,
    ),
    MapSpec(
        name="ign_bank_mid_cyl2",
        category="ign",
        z_address=0x7292C,
        rows=ROWS,
        cols=COLS,
        elem_bytes=2,
        x_axis="tps_25",
        y_axis="rpm_35",
        z_unit="raw",
        note=(
            "Cylinder 2 bank_mid ignition map (35x25 u16be + 0x0000 pad); ptr @0x7069C, "
            "gear >= thr_lo and < thr_hi (@0x706A8..0x706A9 = 1,1); clamped <= 1024."
        ),
        has_trailing_pad=True,
    ),
    MapSpec(
        name="ign_bank_hi_cyl1",
        category="ign",
        z_address=0x73004,
        rows=ROWS,
        cols=COLS,
        elem_bytes=2,
        x_axis="tps_25",
        y_axis="rpm_35",
        z_unit="raw",
        note=(
            "Cylinder 1 bank_hi ignition map (35x25 u16be + 0x0000 pad); ptr @0x706A0, "
            "gear >= thr_hi (@0x706A8 = 1); clamped <= 1024 @0x15E64. Active gears 1..6."
        ),
        has_trailing_pad=True,
    ),
    MapSpec(
        name="ign_bank_hi_cyl2",
        category="ign",
        z_address=0x736DC,
        rows=ROWS,
        cols=COLS,
        elem_bytes=2,
        x_axis="tps_25",
        y_axis="rpm_35",
        z_unit="raw",
        note=(
            "Cylinder 2 bank_hi ignition map (35x25 u16be + 0x0000 pad); ptr @0x706A4, "
            "gear >= thr_hi (@0x706A8 = 1); clamped <= 1024 @0x15E64. Active gears 1..6."
        ),
        has_trailing_pad=True,
    ),
    *(
        MapSpec(
            name=f"ign_ceiling_gear{g}",
            category="ign_ceiling",
            z_address=0x73FE8 + (g - 1) * MAP_1D_STRIDE,
            rows=ROWS,
            cols=1,
            elem_bytes=2,
            x_axis=None,
            y_axis="rpm_35",
            z_unit="raw",
            note=(
                f"Gear {g} 1D ignition ceiling curve (35x1 u16be + 0x0000 pad); "
                f"ptr @0x{0x73FAC + (g - 1) * 4:05X}, lookup @0x4D264. Stock equals "
                "ign_fallback (116..441); exit step 1024 @0x73FC4, timer 255 @0x73FA4."
            ),
            has_trailing_pad=True,
        )
        for g in range(1, 7)
    ),
    MapSpec(
        name="rev_limit_main",
        category="rev_limit_main",
        z_address=0x6FA1C,
        rows=1,
        cols=2,
        elem_bytes=2,
        x_axis=None,
        y_axis=None,
        z_unit="RPM",
        note=(
            "Main fuel-cut rev limiter [resume_rpm, cut_rpm] (stock 7300/7500 RPM); "
            "hysteresis @0x15EFC called at @0x475CE -> RAM 0x40000225/0x40000224."
        ),
        has_trailing_pad=False,
    ),
    MapSpec(
        name="rev_limit_ign_offset",
        category="rev_limit_offset",
        z_address=0x7419A,
        rows=1,
        cols=1,
        elem_bytes=2,
        x_axis=None,
        y_axis=None,
        z_unit="RPM",
        note=(
            "Spark-cut RPM offset added to rev_limit_main via saturating helper "
            "@0x15E40 at @0x4D426..0x4D498 (stock +2000 RPM -> 9300/9500 hard cut)."
        ),
        has_trailing_pad=False,
    ),
)

_AXIS_BY_NAME: dict[str, AxisSpec] = {a.name: a for a in AXES}
_MAP_BY_NAME: dict[str, MapSpec] = {m.name: m for m in MAPS}

PROFILES: tuple[CalibrationProfile, ...] = (
    CalibrationProfile(
        ecu_id="38770-MKH-D42",
        part_number="38770-MKH-D42",
        sw_id="MKHF204",
        sw_id_raw=SW_ID_RAW,
        pre_sw_raw=PRE_SW_EXPECTED,
        chassis="RC95",
        model="Honda X-ADV 750 35 kW (ADV750K)",
        years="2018-2019",
        region="EU/ED (35 kW / 48 HP A2 DCT)",
        source_repo="ApexECUVault@9fb8f2f5 + HondaECU@db0a6cb8 + HondaECU-1@b59ae98b",
        reference_sha256="1af2d059369fc30d94f5d75956473480e063052028b137d55dba294817e2ac28",
        reference_md5="8601ef381db3cf63228c81556f68ee0b",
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
        ecm_id=None,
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
    """Verify a 512 KiB Honda Keihin X-ADV 750 RC95 MPC560x VLE image."""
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
    early_kw: dict[str, Any] = {
        "sw_id": sw_text,
        "checksum_offset": CHECKSUM_OFFSET,
        "stored": stored,
        "boot_sum": boot_sum,
        "app_sum": app_sum,
        "full_sum": full_sum,
    }
    prof = _BY_SW.get(sw_raw)
    if prof is None:
        return _fail_early(size, sha256, f"unsupported MKH SW ID ({sw_raw!r})", **early_kw)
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
    if data[APP_FLAGS_OFFSET : APP_FLAGS_OFFSET + APP_FLAGS_LEN] != APP_FLAGS_EXPECTED:
        errors.append(
            f"unexpected read-only app config/flag bytes at 0x{APP_FLAGS_OFFSET:05X} "
            f"({data[APP_FLAGS_OFFSET : APP_FLAGS_OFFSET + APP_FLAGS_LEN].hex().upper()})"
        )
    if data[PRE_SW_ZEROS_OFFSET : PRE_SW_ZEROS_OFFSET + PRE_SW_ZEROS_LEN] != b"\x00" * (
        PRE_SW_ZEROS_LEN
    ):
        errors.append(f"unexpected pre-SW zero padding at 0x{PRE_SW_ZEROS_OFFSET:05X}")
    if data[PRE_SW_OFFSET : PRE_SW_OFFSET + len(PRE_SW_EXPECTED)] != prof.pre_sw_raw:
        errors.append(f"unexpected pre-SW header bytes at 0x{PRE_SW_OFFSET:05X}")
    if data[SW_ID_OFFSET + 8 : POST_SW_PAD_END] != b"\xff" * (
        POST_SW_PAD_END - (SW_ID_OFFSET + 8)
    ):
        errors.append(f"missing 0xFF pad at 0x{SW_ID_OFFSET + 8:05X}..0x{POST_SW_PAD_END:05X}")
    if data[PRE_FOOTER_PAD_OFFSET : PRE_FOOTER_PAD_OFFSET + PRE_FOOTER_PAD_LEN] != b"\xff" * (
        PRE_FOOTER_PAD_LEN
    ):
        errors.append(f"missing 8-byte 0xFF pad at 0x{PRE_FOOTER_PAD_OFFSET:05X}")
    if data[TAIL_FOOTER_OFFSET : TAIL_FOOTER_OFFSET + len(TAIL_FOOTER)] != TAIL_FOOTER:
        errors.append(f"unexpected 18-byte tail footer at 0x{TAIL_FOOTER_OFFSET:05X}")
    if data[TAIL_FOOTER_OFFSET + len(TAIL_FOOTER) : CHECKSUM_OFFSET] != (
        b"\xff" * TAIL_FOOTER_PAD_LEN
    ):
        errors.append(
            f"missing {TAIL_FOOTER_PAD_LEN}-byte 0xFF pad before 0x{CHECKSUM_OFFSET:05X}"
        )
    if data[IGN_THRESH_OFFSET : IGN_THRESH_OFFSET + 4] != IGN_THRESH_EXPECTED:
        errors.append(f"unexpected ign bank thresholds/pad at 0x{IGN_THRESH_OFFSET:05X}")
    if data[IGN_CEIL_TIMERS_OFFSET : IGN_CEIL_TIMERS_OFFSET + 8] != IGN_CEIL_TIMERS_EXPECTED:
        errors.append(f"unexpected ign ceiling timers/pad at 0x{IGN_CEIL_TIMERS_OFFSET:05X}")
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
        ecm_id=None,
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
    """Read-only inspection of a verified Honda Keihin X-ADV 750 RC95 image."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaKeihinMkhError(
            rep.blocked_reason or "cannot inspect unverified X-ADV 750 MKH image"
        )
    prof = rep.profile
    if map_name is not None and map_name not in prof.map_by_name:
        raise HondaKeihinMkhError(f"unknown map {map_name!r} for {prof.ecu_id}")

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
        "pre_sw": prof.pre_sw_raw.hex().upper(),
        "ecm_id": None,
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
        "ign_bank_thresholds_offset": f"0x{IGN_THRESH_OFFSET:05X}",
        "ign_bank_thresholds": [IGN_THRESH_EXPECTED[0], IGN_THRESH_EXPECTED[1]],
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
        raise HondaKeihinMkhError(f"{label} must be an integer")
    return val


def _require_num(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise HondaKeihinMkhError(f"{label} must be a finite number")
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
        raise HondaKeihinMkhError("edits must be a JSON list")
    data = bytes(raw)
    src_sha = hashlib.sha256(data).hexdigest()
    if expected_source_sha256 is not None:
        if not isinstance(expected_source_sha256, str) or src_sha != expected_source_sha256.strip():
            raise HondaKeihinMkhError(
                f"source SHA-256 mismatch: expected {expected_source_sha256!r}, got {src_sha}"
            )

    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok or not rep.repairable:
        raise HondaKeihinMkhError(rep.blocked_reason or "image cannot be verified or edited")
    if not rep.checksum_ok and not allow_checksum_repair:
        raise HondaKeihinMkhError(
            "source checksum is invalid; pass allow_checksum_repair=true to repair it"
        )

    prof = rep.profile
    by_name = prof.map_by_name
    out = bytearray(data)
    touched: set[int] = set()
    changed_cells = 0
    applied: list[dict[str, Any]] = []

    def _claim(off: int, length: int, label: str) -> None:
        if off < 0x6D2F0 or off + length > 0x7419C:
            raise HondaKeihinMkhError(
                f"refusing to write outside editable calibration region at 0x{off:05X}"
            )
        span = set(range(off, off + length))
        if span & touched:
            raise HondaKeihinMkhError(f"overlapping edit touching {label} at 0x{off:05X}")
        touched.update(span)

    for idx, ed in enumerate(edits):
        if not isinstance(ed, dict):
            raise HondaKeihinMkhError(f"edit[{idx}] must be a JSON object")
        kind = ed.get("kind")
        mname = ed.get("map")
        if not isinstance(mname, str) or mname not in by_name:
            raise HondaKeihinMkhError(f"edit[{idx}] unknown map {mname!r} for {prof.ecu_id}")
        spec = by_name[mname]

        if kind == "cell":
            extra = set(ed) - {"kind", "map", "row", "col", "raw"}
            if extra:
                raise HondaKeihinMkhError(f"edit[{idx}] unknown cell fields: {sorted(extra)}")
            if spec.category not in MAP_CATEGORIES:
                raise HondaKeihinMkhError(
                    f"edit[{idx}] use rev_limit/scalar kind for {spec.category!r}"
                )
            row = _require_int(ed.get("row"), f"edit[{idx}].row")
            col = _require_int(ed.get("col"), f"edit[{idx}].col")
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            if not (0 <= row < spec.rows and 0 <= col < spec.cols):
                raise HondaKeihinMkhError(
                    f"edit[{idx}] ({row},{col}) outside {spec.rows}x{spec.cols}"
                )
            off = spec.z_address + (row * spec.cols + col) * 2
            old_raw = _read_u16(out, off)
            hi = _max_raw_for(spec)
            if not (0 <= new_raw <= hi):
                raise HondaKeihinMkhError(f"edit[{idx}].raw {new_raw} outside 0..{hi}")
            if spec.category in OFFSET_CATEGORIES:
                if abs(new_raw - old_raw) > IGN_DELTA_MAX:
                    raise HondaKeihinMkhError(
                        f"edit[{idx}] ignition delta {new_raw - old_raw:+d} "
                        f"exceeds +-{IGN_DELTA_MAX}"
                    )
            else:
                margin = max(
                    int(math.ceil(abs(old_raw) * SCALE_PCT_MAX / 100.0)),
                    CELL_SMALL_ABS_MARGIN,
                )
                if abs(new_raw - old_raw) > margin:
                    raise HondaKeihinMkhError(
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
                raise HondaKeihinMkhError(f"edit[{idx}] unknown scale fields: {sorted(extra)}")
            if spec.category not in SCALE_CATEGORIES:
                raise HondaKeihinMkhError(
                    f"edit[{idx}] kind='scale' is not allowed on {spec.category!r} maps"
                )
            pct = _require_num(ed.get("pct"), f"edit[{idx}].pct")
            if not (-SCALE_PCT_MAX <= pct <= SCALE_PCT_MAX):
                raise HondaKeihinMkhError(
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
                raise HondaKeihinMkhError(f"edit[{idx}] unknown offset fields: {sorted(extra)}")
            if spec.category not in OFFSET_CATEGORIES:
                raise HondaKeihinMkhError(
                    f"edit[{idx}] kind='offset' is allowed on ignition maps only"
                )
            delta = _require_int(ed.get("delta_raw"), f"edit[{idx}].delta_raw")
            if not (-IGN_DELTA_MAX <= delta <= IGN_DELTA_MAX):
                raise HondaKeihinMkhError(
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
                raise HondaKeihinMkhError(
                    f"edit[{idx}] unknown rev_limit fields: {sorted(extra)}"
                )
            if spec.category not in PAIR_CATEGORIES:
                raise HondaKeihinMkhError(
                    f"edit[{idx}] kind='rev_limit' requires a rev-limit pair, got {spec.name!r}"
                )
            resume = _require_int(ed.get("resume_rpm"), f"edit[{idx}].resume_rpm")
            cut = _require_int(ed.get("cut_rpm"), f"edit[{idx}].cut_rpm")
            old_res, old_cut = struct.unpack_from(">HH", out, spec.z_address)
            if not (REV_MAIN_MIN_RPM <= resume <= REV_MAIN_MAX_RPM):
                raise HondaKeihinMkhError(
                    f"edit[{idx}].resume_rpm {resume} outside "
                    f"{REV_MAIN_MIN_RPM}..{REV_MAIN_MAX_RPM}"
                )
            if not (REV_MAIN_MIN_RPM <= cut <= REV_MAIN_MAX_RPM):
                raise HondaKeihinMkhError(
                    f"edit[{idx}].cut_rpm {cut} outside {REV_MAIN_MIN_RPM}..{REV_MAIN_MAX_RPM}"
                )
            if cut - resume < REV_PAIR_MIN_HYST_RPM:
                raise HondaKeihinMkhError(
                    f"edit[{idx}] cut_rpm - resume_rpm must be >= {REV_PAIR_MIN_HYST_RPM}"
                )
            if (
                abs(resume - old_res) > REV_PAIR_DELTA_MAX_RPM
                or abs(cut - old_cut) > REV_PAIR_DELTA_MAX_RPM
            ):
                raise HondaKeihinMkhError(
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
                raise HondaKeihinMkhError(f"edit[{idx}] unknown scalar fields: {sorted(extra)}")
            if spec.category not in SCALAR_CATEGORIES:
                raise HondaKeihinMkhError(
                    f"edit[{idx}] kind='scalar' is only for scalar limiter entries"
                )
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            old_raw = _read_u16(out, spec.z_address)
            if not (REV_IGN_OFFSET_MIN_RPM <= new_raw <= REV_IGN_OFFSET_MAX_RPM):
                raise HondaKeihinMkhError(
                    f"edit[{idx}].raw {new_raw} outside "
                    f"{REV_IGN_OFFSET_MIN_RPM}..{REV_IGN_OFFSET_MAX_RPM}"
                )
            if abs(new_raw - old_raw) > REV_IGN_OFFSET_DELTA_MAX_RPM:
                raise HondaKeihinMkhError(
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
            raise HondaKeihinMkhError(
                f"edit[{idx}] unsupported kind {kind!r}; expected "
                "'cell', 'scale', 'offset', 'rev_limit', or 'scalar'"
            )

    repaired = _cs.repair_honda_keihin(bytes(out))
    if repaired[:BOOT_END] != data[:BOOT_END]:
        raise HondaKeihinMkhError("internal guard: bootloader region changed")
    if (
        repaired[APP_FLAGS_OFFSET : APP_FLAGS_OFFSET + APP_FLAGS_LEN]
        != data[APP_FLAGS_OFFSET : APP_FLAGS_OFFSET + APP_FLAGS_LEN]
    ):
        raise HondaKeihinMkhError("internal guard: app config/flag bytes changed")
    allowed = touched | {CHECKSUM_OFFSET}
    changed_bytes = 0
    for i in range(FLASH_SIZE):
        if repaired[i] != data[i]:
            if i not in allowed:
                raise HondaKeihinMkhError(
                    f"internal guard: unexpected byte change at 0x{i:05X}"
                )
            changed_bytes += 1

    post = verify_image(repaired)
    if not post.ok:
        raise HondaKeihinMkhError(
            f"post-repair verification failed: {post.blocked_reason or 'unknown error'}"
        )

    return BuildResult(
        output_bytes=repaired,
        source_sha256=src_sha,
        output_sha256=hashlib.sha256(repaired).hexdigest(),
        ecu_id=prof.ecu_id,
        sw_id=prof.sw_id,
        ecm_id=None,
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
    """Export a clean-room TunerPro 1.60 XDF for a verified X-ADV 750 RC95 image."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaKeihinMkhError(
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
        f"Honda Keihin X-ADV 750 RC95: {p['part_number']} ({p['sw_id']} @{p['sw_id_offset']}, "
        f"512 KiB) — {p['model']}",
        f"  MCU:      {p['mcu']}",
        f"  Region:   {p['region']} ({p['years']}) [{p['source_repo']}]",
        f"  SHA-256:  {v['sha256']} "
        f"({'matches stock pin' if p['matches_reference_sha256'] else 'differs from stock pin'})",
        f"  Checksum: {v['checksum_layout']} @{v['checksum_offset']} = {v['stored_checksum']} "
        f"(boot={v['boot_sum']}, app={v['app_sum']}, full={v['full_sum']}, "
        f"bypass={'ok' if v['bypass_ok'] else 'SET'}, ok={v['ok']})",
        f"  Ign thr:  {p['ign_bank_thresholds']} @{p['ign_bank_thresholds_offset']}",
        f"  Maps:     {len(report['maps'])} active entries "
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
