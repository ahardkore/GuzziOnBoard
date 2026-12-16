"""Clean-room offline verifier, editor, and XDF exporter for Honda Keihin CBR1000RR SC59 (``MFL`` / ``MGP``).

Covers 23 verified 256 KiB big-endian Renesas M32R stock calibrations across
four firmware layouts (no firmware images are bundled; offline-only;
``hardware_tested = False``; ``flash_ready = False``):

* ``mfl_r1`` (2008–2011 export, 13 IDs; 60 entries — ``MS0`` + ``MS1``):
  ``MFLA408`` (``38770-MFL-622/644/671/773``), ``MFLF101``
  (``691/741/761/861/871``), ``MFLG101`` (``A21/D21/F21/L21``).
* ``mfl_r2`` (2008–2011 JP, 3 IDs; 60 entries — ``MS0`` + ``MS1``):
  ``MFLA40C`` (``38770-MFL-702``), ``MFLF102`` (``J41``), ``MFLG102`` (``J21``).
* ``mgp_r1`` (2012–2013, 4 IDs; 41 entries — ``MS0`` + ``MS1`` fuel/staging/rev,
  shared ``u16be`` ignition): ``MGPA107`` (``38770-MGP-A01/D01/F01/L01``).
* ``mgp_r2`` (2014–2016, 3 IDs; 30 entries — single map set, ``u16be`` MAP axis
  and ``u16be`` ignition): ``MGPG102`` (``38770-MGP-A92/D62/F63``).

Refused dump:

* ``38770-MFL-631`` (``MFLA408 ``, ECMID ``01005E0801``) — the only published
  external dump is corrupted (duplicated 8-byte packet at ``0x1C6C0``/``0x1C6C8``,
  application byte sum ``0xF0``) and is explicitly rejected.

Envelope and checksum contract (verified by M32R disassembly):

* Raw 256 KiB (``0x40000`` bytes) big-endian flash; reset word ``0xFF000048``
  (``bra.l 0x120``) at ``0x00000``; space-padded 8-byte SW-ID at ``0x3FFDE``;
  ``0xFF * 8`` at ``0x3FFF0``; single-byte checksum at ``0x3FFF8``; 7-byte
  suffix ``FFFFFFAAAAAAAA`` on ``MFL`` (``tail-end-8-aaaa``) or ``FF * 7`` on
  ``MGP`` (``tail-end-8-ff``).
* ``MFL`` bootloader ``[0x00000, 0x04000)`` (16 KiB) and ``MGP`` bootloader
  ``[0x00000, 0x06000)`` (24 KiB, with family prefix at ``0x5FF0``) are summed
  independently (``sum & 0xFF == 0``; ``0x1198`` / ``0x11B8``) with no bypass
  bit (fault ``0xC300`` to ``0x807F96``). Strictly read-only; repair is refused
  if non-zero.
* Application ``[boot_end, 0x40000)`` is summed in blocks (``10 x 0x6000`` on
  ``MFL``, ``4 x 0xE800`` on ``MGP``) and the runtime scrubber sweeps
  ``[0, 0x40000)`` in ``0x200``-byte steps (fault ``0xC400``). Both are bypassed
  only when bit 7 (``0x80``) is set at ``0x3FF44``; images with bit 7 set are
  refused and ``0x3FF44`` is never exposed.
* Single-byte repair at ``0x3FFF8`` delegates to
  :func:`guzzionboard.ecu_image_checksums.repair_honda_keihin` only after
  confirming the bootloader sum and bypass bit are clean.

Exclusions:

* Bootloader, tail header/SW-ID/checksum, ``MIKRTH``/ECMID, ``0x3FF44`` bypass
  flag, ignition bank-selector thresholds (and ``MGP-rev2`` ``0x37E38`` TPS
  override), HESD steering-damper maps, the ``0x33174``/``0x37E06`` 5-column
  correction tables, the auxiliary RPM pair (``0x284EA``/``0x288BA``/``0x28666``/
  ``0x257CE``) whose downstream flag is unverified, ``MGP-rev2`` blank
  placeholder tables at ``0x38230``/``0x38730``, idle ECT pair curves, and
  emissions (PAIR/O2), exhaust-valve, or immobilizer flags.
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
RESET_VEC0 = 0xFF000048
BYPASS_OFFSET = 0x3FF44
BYPASS_BIT_MASK = 0x80
PRE_SW_OFFSET = 0x3FFDC
SW_ID_OFFSET = 0x3FFDE
TAIL_PREFIX_OFFSET = 0x3FFF0
TAIL_PREFIX = b"\xff" * 8
CHECKSUM_OFFSET = 0x3FFF8
TAIL_SUFFIX_OFFSET = 0x3FFF9
TAIL_SUFFIX_MFL = bytes.fromhex("ffffffaaaaaaaa")
TAIL_SUFFIX_MGP = b"\xff" * 7
MIKRTH_MARKER = b"MIKRTH"
ECMID_SUFFIX = b"\x00      "

UPSTREAM_SOURCES = (
    "https://github.com/AlexKovalevich/HondaECU/tree/"
    "db0a6cb8e516aac2406a231380c93e258c722b7c (GPL-3.0; 15 stock bins; none bundled)",
    "https://github.com/kaivyy/ApexECUVault/tree/"
    "9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b (MIT; 8 valid stock bins + "
    "1 corrupted MFL-631 refused; none bundled)",
)
UPSTREAM_SOURCE = (
    "HondaECU@db0a6cb8 (GPL-3.0, 15 bins) + ApexECUVault@9fb8f2f5 (MIT, 8 bins; "
    "MFL-631 corrupted dump refused); no binaries bundled; clean-room M32R disassembly"
)

FUEL_STRIDE = 38 * 25 * 2  # 0x76C (1900 B)
IGN8_STRIDE = 38 * 25      # 0x3B6 (950 B)
IGN16_STRIDE = 38 * 25 * 2  # 0x76C (1900 B)
MFL_MS1_DELTA = 0x856C
MGP1_MS1_DELTA = 0xC4C4
MGP1_MS1_AUX_DELTA = 0x63C0

DISABLED_U16 = 0xFFFF

# Bounded edit limits
SCALE_PCT_MAX = 15.0
CELL_SMALL_ABS_MARGIN = 20
IGN8_MAX_RAW = 0xFF
IGN8_DELTA_MAX = 12
IGN16_MAX_RAW = 1024       # matches MGP 0x11F2C clamp (0x0400)
IGN16_DELTA_MAX = 48

REV_MAIN_MIN_RPM = 6000
REV_MAIN_MAX_RPM = 15500
REV_MAIN_MS1_MAX_RPM = 17000
REV_MAIN_MIN_HYST_RPM = 50
REV_MAIN_MS1_MIN_HYST_RPM = 16  # stock MGP-rev1 MS1 is 16000/16032 (32 RPM)
REV_MAIN_DELTA_MAX_RPM = 1500
REV_MAIN_MS1_DELTA_MAX_RPM = 3000

REV_NEUTRAL_MIN_RPM = 5000
REV_NEUTRAL_MAX_RPM = 15500
REV_NEUTRAL_DELTA_MAX_RPM = 1500

REV_IGN_OFFSET_MIN_RPM = 100
REV_IGN_OFFSET_MAX_RPM = 4000
REV_IGN_OFFSET_DELTA_MAX_RPM = 1000

SPEED_SCALE = 16.0
SPEED_LIMIT_MIN_RAW = 1600       # 100.0 km/h
SPEED_LIMIT_MAX_RAW = 6400       # 400.0 km/h
SPEED_LIMIT_DELTA_MAX_RAW = 2048  # 128.0 km/h (allows JP 172..179 -> 295 km/h)

MAP_CATEGORIES = frozenset({"fuel_map", "fuel_tps", "injector_balance", "ign", "ign_fallback"})
SCALE_CATEGORIES = frozenset({"fuel_map", "fuel_tps", "injector_balance"})
OFFSET_CATEGORIES = frozenset({"ign", "ign_fallback"})
REV_PAIR_CATEGORIES = frozenset({"rev_limit_pair", "rev_limit_ms1_pair", "rev_limit_neutral_pair"})
SCALAR_CATEGORIES = frozenset({"rev_limit_offset", "rev_limit_scalar"})

REFUSED_ECM_IDS: dict[bytes, str] = {
    bytes.fromhex("01005e0801"): (
        "38770-MFL-631 (ECMID 01005E0801) is refused: the only published external dump "
        "is corrupted (duplicated 8-byte packet at 0x1C6C0/0x1C6C8, app sum 0xF0)"
    ),
}


class HondaKeihinSc59Error(ValueError):
    """Raised when an SC59 image, edit request, or safety invariant fails."""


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
    boot_prefix_offset: int | None
    boot_prefix: bytes
    checksum_layout: str
    tail_suffix: bytes
    mikrth_offset: int
    ecm_id_offset: int
    pre_sw_is_ecmid_tail: bool
    ign_thresh_offset: int
    ign_thresh_len: int
    ign_thresh_mirror_offset: int | None
    ign_override_u16_offset: int | None
    map_sets: tuple[str, ...]
    map_switch_note: str
    csum_loop_note: str
    ms1_note: str | None
    xrefs: tuple[tuple[int, int], ...]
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
    ign_override_expected: int | None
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
            "code_rev": self.code_rev,
            "checksum_offset": f"0x{self.checksum_offset:05X}"
            if self.checksum_offset is not None
            else None,
            "checksum_layout": self.checksum_layout,
            "stored_checksum": f"0x{self.stored_checksum:02X}"
            if self.stored_checksum is not None
            else None,
            "boot_end": f"0x{self.boot_end:05X}" if self.boot_end is not None else None,
            "boot_sum": f"0x{self.boot_sum:02X}" if self.boot_sum is not None else None,
            "app_sum": f"0x{self.app_sum:02X}" if self.app_sum is not None else None,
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


def _build_mfl_maps(
    rev_main: tuple[int, int],
    rev_ign_off: tuple[int, int],
    rev_guard: tuple[int, int],
    speed: tuple[int, int],
    rev_neutral: tuple[int, int],
) -> tuple[MapSpec, ...]:
    maps: list[MapSpec] = []
    for ms_idx, ms in enumerate(("ms0", "ms1")):
        delta = MFL_MS1_DELTA if ms_idx == 1 else 0
        tps_ax = f"tps_25_{ms}"
        map_ax = f"map_25_{ms}"
        rpm_ax = f"rpm_38_{ms}"
        tag = f"MFL {ms.upper()}"
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"fuel_map_cyl{cyl}_{ms}", "fuel_map",
                0x2C1DE + (cyl - 1) * FUEL_STRIDE + delta, 38, 25, 2,
                map_ax, rpm_ax, "raw_u16be",
                f"{tag} cylinder {cyl} MAP-indexed base fuel (RPM x u8 MAP).", ms,
            ))
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"fuel_tps_cyl{cyl}_{ms}", "fuel_tps",
                0x2DF8E + (cyl - 1) * FUEL_STRIDE + delta, 38, 25, 2,
                tps_ax, rpm_ax, "raw_u16be",
                f"{tag} cylinder {cyl} TPS-indexed base fuel (RPM x u16be TPS).", ms,
            ))
        maps.append(MapSpec(
            f"injector_balance_{ms}", "injector_balance",
            0x2FD57 + delta, 38, 25, 1,
            tps_ax, rpm_ax, "raw_u8",
            f"{tag} secondary/primary injector staging ratio (RPM x u16be TPS; "
            "clamped 0..256).", ms,
        ))
        bank_labels = (
            ("bank_hi", "high-gear bank (override or gear >= thr_hi)"),
            ("bank_mid", "mid-gear bank (thr_lo <= gear < thr_hi)"),
            ("bank_lo", "low-gear bank (gear < thr_lo)"),
        )
        for cyl in range(1, 5):
            for b_idx, (b_name, b_desc) in enumerate(bank_labels):
                slot = (cyl - 1) * 3 + b_idx
                maps.append(MapSpec(
                    f"ign_cyl{cyl}_{b_name}_{ms}", "ign",
                    0x3010D + slot * IGN8_STRIDE + delta, 38, 25, 1,
                    tps_ax, rpm_ax, "raw_u8",
                    f"{tag} cylinder {cyl} ignition advance {b_desc}.", ms,
                ))
        maps.append(MapSpec(
            f"ign_neutral_{ms}", "ign",
            0x32D95 + delta, 38, 25, 1,
            tps_ax, rpm_ax, "raw_u8",
            f"{tag} neutral-gear ignition advance (RPM x u16be TPS).", ms,
        ))
        maps.append(MapSpec(
            f"ign_fallback_{ms}", "ign_fallback",
            0x3314B + delta, 38, 1, 1,
            None, rpm_ax, "raw_u8",
            f"{tag} 1D RPM fallback/crank ignition advance.", ms,
        ))
        maps.append(MapSpec(
            f"rev_limit_main_{ms}", "rev_limit_pair",
            rev_main[ms_idx], 1, 2, 2,
            None, None, "rpm",
            f"{tag} main fuel-cut rev limiter pair (resume, cut) RPM; also base for ign cut.",
            ms,
        ))
        maps.append(MapSpec(
            f"rev_limit_ign_offset_{ms}", "rev_limit_offset",
            rev_ign_off[ms_idx], 1, 1, 2,
            None, None, "rpm",
            f"{tag} RPM offset added to main rev limiter for ignition cut (stock 500).", ms,
        ))
        maps.append(MapSpec(
            f"rev_limit_neutral_{ms}", "rev_limit_neutral_pair",
            rev_neutral[ms_idx], 1, 2, 2,
            None, None, "rpm",
            f"{tag} gear-0/neutral rev limiter pair (resume, cut) RPM; 0xFFFF disables.", ms,
        ))
        for g_idx in range(1, 4):
            maps.append(MapSpec(
                f"rev_limit_guard{g_idx}_{ms}", "rev_limit_scalar",
                rev_guard[ms_idx] + (g_idx - 1) * 2, 1, 1, 2,
                None, None, "rpm",
                f"{tag} companion fuel-path RPM ceiling guard #{g_idx}.", ms,
            ))
        maps.append(MapSpec(
            f"speed_limit_{ms}", "speed_limit_triple",
            speed[ms_idx], 1, 3, 2,
            None, None, "raw_u16be (km/h * 16)",
            f"{tag} speed-limiter triple (release, enter, high) in 1/16 km/h; "
            "0xFFFF disables.", ms,
        ))
    return tuple(maps)


_MFL_PTR_BASES = (
    0x2C160, 0x2FD3E, 0x2C192,
    0x2C1DE, 0x2C94A, 0x2D0B6, 0x2D822,
    0x2DF8E, 0x2E6FA, 0x2EE66, 0x2F5D2,
    0x2FD57,
    0x3010D, 0x304C3, 0x30879, 0x30C2F, 0x30FE5, 0x3139B,
    0x31751, 0x31B07, 0x31EBD, 0x32273, 0x32629, 0x329DF,
    0x32D95, 0x3314B, 0x33171, 0x33173, 0x33172,
)
_MFL_AXES = (
    AxisSpec("tps_25_ms0", 0x2C160, 25, 2, "raw_u16be"),
    AxisSpec("map_25_ms0", 0x2FD3E, 25, 1, "raw_u8"),
    AxisSpec("rpm_38_ms0", 0x2C192, 38, 2, "rpm"),
    AxisSpec("tps_25_ms1", 0x2C160 + MFL_MS1_DELTA, 25, 2, "raw_u16be"),
    AxisSpec("map_25_ms1", 0x2FD3E + MFL_MS1_DELTA, 25, 1, "raw_u8"),
    AxisSpec("rpm_38_ms1", 0x2C192 + MFL_MS1_DELTA, 38, 2, "rpm"),
)
_MFL_CSUM_XREFS = (
    (0x0119C, 0x004000),
    (0x011C8, 0x00C300),
    (0x011CC, 0x807F96),
    (0x011DC, 0x004000),
    (0x0121C, BYPASS_OFFSET),
    (0x0122C, 0x00C300),
    (0x01244, FLASH_SIZE),
    (0x01280, FLASH_SIZE),
    (0x012A4, BYPASS_OFFSET),
    (0x012B4, 0x00C400),
)
_MFL_COMMON_PTR_TABLE = PtrTableSpec(
    "mfl_maps_ms0_ms1", 0x3CAF0, _pair_seq(_MFL_PTR_BASES, MFL_MS1_DELTA)
)

_REV_MFL_R1 = CodeRevision(
    code_rev="mfl_r1",
    mcu="Renesas M32R (256 KiB big-endian, 16 KiB boot)",
    boot_end=0x4000,
    boot_prefix_offset=None,
    boot_prefix=b"",
    checksum_layout="tail-end-8-aaaa",
    tail_suffix=TAIL_SUFFIX_MFL,
    mikrth_offset=0x287DE,
    ecm_id_offset=0x2880A,
    pre_sw_is_ecmid_tail=True,
    ign_thresh_offset=0x33171,
    ign_thresh_len=3,
    ign_thresh_mirror_offset=0x33171 + MFL_MS1_DELTA,
    ign_override_u16_offset=None,
    map_sets=("ms0", "ms1"),
    map_switch_note=(
        "Selector r12+0xC38A reads GPIO 0x800700 bit 4 active-low (3-sample debounced); "
        "all 13 verified stock mfl_r1 dumps carry byte-identical MS0 and MS1 tables."
    ),
    csum_loop_note=(
        "boot [0x0,0x4000) @0x1198 (halt 0xC300, no bypass); app [0x4000,0x40000) "
        "@0x11DC (10x0x6000) and scrubber @0x1258 (halt 0xC400, bypass 0x3FF44&0x80)."
    ),
    ms1_note=None,
    xrefs=_MFL_CSUM_XREFS + (
        (0x0D7A0, 0x3CAF0), (0x0D7D0, 0x3CAF8), (0x0D740, 0x3CB00),
        (0x0DF9C, 0x3CB08), (0x0DEE4, 0x3CB28), (0x0F970, 0x3CB48),
        (0x1218C, 0x3CB50), (0x122F4, 0x3CBB0), (0x122B0, 0x3CBB8),
        (0x1234C, 0x3CBC0), (0x12330, 0x3CBC8), (0x12368, 0x3CBD0),
        (0x11B7C, 0x26ED0), (0x11B58, 0x26ED8), (0x11BA0, 0x26EE0),
        (0x11AE4, 0x26EF0), (0x11B08, 0x26EF8),
        (0x0F208, 0x2AAD4), (0x11F70, 0x2AAD4), (0x0F1F4, 0x2AADC),
        (0x11F58, 0x2B1EC),
        (0x0E5B4, 0x2AB84), (0x0E880, 0x2AB8C), (0x0ECB8, 0x2AB94),
        (0x1EFAC, 0x287DE), (0x07B54, 0x2880A),
    ),
    ptr_tables=(
        _MFL_COMMON_PTR_TABLE,
        PtrTableSpec("mfl_r1_speed_ptrs", 0x26ED0, (
            0x26F80, 0x26F8A, 0x26F82, 0x26F8C, 0x26F84, 0x26F8E,
        )),
        PtrTableSpec("mfl_r1_rev_neutral_ptrs", 0x26EF0, (
            0x26F86, 0x26F90, 0x26F88, 0x26F92,
        )),
        PtrTableSpec("mfl_r1_rev_main_ptrs", 0x2AAD4, (
            0x288B0, 0x297E8, 0x288B2, 0x297EA,
        )),
        PtrTableSpec("mfl_r1_rev_ign_off_ptrs", 0x2B1EC, (0x29052, 0x29F8A)),
        PtrTableSpec("mfl_r1_rev_guard_ptrs", 0x2AB84, (
            0x28900, 0x29838, 0x28902, 0x2983A, 0x28904, 0x2983C,
        )),
    ),
    axes=_MFL_AXES,
    maps=_build_mfl_maps(
        rev_main=(0x288B0, 0x297E8),
        rev_ign_off=(0x29052, 0x29F8A),
        rev_guard=(0x28900, 0x29838),
        speed=(0x26F80, 0x26F8A),
        rev_neutral=(0x26F86, 0x26F90),
    ),
)

_REV_MFL_R2 = CodeRevision(
    code_rev="mfl_r2",
    mcu="Renesas M32R (256 KiB big-endian, 16 KiB boot)",
    boot_end=0x4000,
    boot_prefix_offset=None,
    boot_prefix=b"",
    checksum_layout="tail-end-8-aaaa",
    tail_suffix=TAIL_SUFFIX_MFL,
    mikrth_offset=0x28BAE,
    ecm_id_offset=0x28BDA,
    pre_sw_is_ecmid_tail=True,
    ign_thresh_offset=0x33171,
    ign_thresh_len=3,
    ign_thresh_mirror_offset=0x33171 + MFL_MS1_DELTA,
    ign_override_u16_offset=None,
    map_sets=("ms0", "ms1"),
    map_switch_note=(
        "Selector r12+0xC38A reads GPIO 0x800700 bit 4 active-low (3-sample debounced); "
        "all 3 verified stock mfl_r2 JP dumps carry byte-identical MS0 and MS1 tables."
    ),
    csum_loop_note=(
        "boot [0x0,0x4000) @0x1198 (halt 0xC300, no bypass); app [0x4000,0x40000) "
        "@0x11DC (10x0x6000) and scrubber @0x1258 (halt 0xC400, bypass 0x3FF44&0x80)."
    ),
    ms1_note=None,
    xrefs=_MFL_CSUM_XREFS + (
        (0x0D7A0, 0x3CAF0), (0x0D7D0, 0x3CAF8), (0x0D740, 0x3CB00),
        (0x0DF9C, 0x3CB08), (0x0DEE4, 0x3CB28), (0x0F970, 0x3CB48),
        (0x1249C, 0x3CB50), (0x12604, 0x3CBB0), (0x125C0, 0x3CBB8),
        (0x1265C, 0x3CBC0), (0x12640, 0x3CBC8), (0x12678, 0x3CBD0),
        (0x11BB8, 0x271B4), (0x11B94, 0x271BC), (0x11BDC, 0x271C4),
        (0x11B20, 0x271D4), (0x11B44, 0x271DC),
        (0x0F208, 0x2AE4C), (0x12280, 0x2AE4C), (0x0F1F4, 0x2AE54),
        (0x12268, 0x2B564),
        (0x0E5B4, 0x2AEFC), (0x0E880, 0x2AF04), (0x0ECB8, 0x2AF0C),
        (0x1F0CC, 0x28BAE), (0x07B54, 0x28BDA),
    ),
    ptr_tables=(
        _MFL_COMMON_PTR_TABLE,
        PtrTableSpec("mfl_r2_speed_ptrs", 0x271B4, (
            0x272C0, 0x272CA, 0x272C2, 0x272CC, 0x272C4, 0x272CE,
        )),
        PtrTableSpec("mfl_r2_rev_neutral_ptrs", 0x271D4, (
            0x272C6, 0x272D0, 0x272C8, 0x272D2,
        )),
        PtrTableSpec("mfl_r2_rev_main_ptrs", 0x2AE4C, (
            0x28C80, 0x29B8C, 0x28C82, 0x29B8E,
        )),
        PtrTableSpec("mfl_r2_rev_ign_off_ptrs", 0x2B564, (0x29422, 0x2A32E)),
        PtrTableSpec("mfl_r2_rev_guard_ptrs", 0x2AEFC, (
            0x28CD0, 0x29BDC, 0x28CD2, 0x29BDE, 0x28CD4, 0x29BE0,
        )),
    ),
    axes=_MFL_AXES,
    maps=_build_mfl_maps(
        rev_main=(0x28C80, 0x29B8C),
        rev_ign_off=(0x29422, 0x2A32E),
        rev_guard=(0x28CD0, 0x29BDC),
        speed=(0x272C0, 0x272CA),
        rev_neutral=(0x272C6, 0x272D0),
    ),
)

_MGP_CSUM_XREFS = (
    (0x011BC, 0x006000),
    (0x011E8, 0x00C300),
    (0x011EC, 0x807F96),
    (0x011FC, 0x006000),
    (0x0123C, BYPASS_OFFSET),
    (0x0124C, 0x00C300),
    (0x01264, FLASH_SIZE),
    (0x012A0, FLASH_SIZE),
    (0x012C4, BYPASS_OFFSET),
    (0x012D4, 0x00C400),
)


def _build_mgp_r1_maps() -> tuple[MapSpec, ...]:
    maps: list[MapSpec] = []
    for ms_idx, ms in enumerate(("ms0", "ms1")):
        delta = MGP1_MS1_DELTA if ms_idx == 1 else 0
        aux_delta = MGP1_MS1_AUX_DELTA if ms_idx == 1 else 0
        tag = f"MGP-rev1 {ms.upper()}"
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"fuel_map_cyl{cyl}_{ms}", "fuel_map",
                0x2E1DE + (cyl - 1) * FUEL_STRIDE + delta, 38, 25, 2,
                f"map_25_{ms}", f"rpm_38_{ms}", "raw_u16be",
                f"{tag} cylinder {cyl} MAP-indexed base fuel (RPM x u8 MAP; "
                "fixes swapped TPS axis in CBR1000RR_2012_US.xdf).", ms,
            ))
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"fuel_tps_cyl{cyl}_{ms}", "fuel_tps",
                0x2FF8E + (cyl - 1) * FUEL_STRIDE + delta, 38, 25, 2,
                f"tps_25_{ms}", f"rpm_38_{ms}", "raw_u16be",
                f"{tag} cylinder {cyl} TPS-indexed base fuel (RPM x u16be TPS).", ms,
            ))
        maps.append(MapSpec(
            f"injector_balance_{ms}", "injector_balance",
            0x37E5B + aux_delta, 38, 25, 1,
            f"tps_25_{ms}", f"rpm_38_{ms}", "raw_u8",
            f"{tag} injector staging ratio (RPM x u16be TPS; clamped 0..256; "
            "fixes swapped MAP axis in CBR1000RR_2012_US.xdf).", ms,
        ))
    bank_labels = (
        ("bank_hi", "high-gear bank (override or gear >= thr_hi [G5-G6 stock])"),
        ("bank_mid", "mid-gear bank (thr_lo <= gear < thr_hi [G3-G4 stock])"),
        ("bank_lo", "low-gear bank (gear < thr_lo [G1-G2 stock])"),
    )
    for cyl in range(1, 5):
        for b_idx, (b_name, b_desc) in enumerate(bank_labels):
            slot = (cyl - 1) * 3 + b_idx
            maps.append(MapSpec(
                f"ign_cyl{cyl}_{b_name}", "ign",
                0x31D3E + slot * IGN16_STRIDE, 38, 25, 2,
                "tps_25_ms0", "rpm_38_ms0", "raw_u16be",
                f"Shared u16be cylinder {cyl} ignition {b_desc} (clamped 0..1024; "
                "no MS1 copy; fixes MS0/MS1 Gear1..6 mislabeling in CBR1000RR_2012_US.xdf).",
                "shared",
            ))
    maps.append(MapSpec(
        "ign_neutral", "ign",
        0x3764E, 38, 25, 2, "tps_25_ms0", "rpm_38_ms0", "raw_u16be",
        "Shared u16be neutral-gear ignition advance (clamped 0..1024).", "shared",
    ))
    maps.append(MapSpec(
        "ign_fallback", "ign_fallback",
        0x37DBA, 38, 1, 2, None, "rpm_38_ms0", "raw_u16be",
        "Shared u16be 1D RPM fallback/crank ignition advance (clamped 0..1024).", "shared",
    ))
    maps.append(MapSpec(
        "rev_limit_main_ms0", "rev_limit_pair",
        0x29130, 1, 2, 2, None, None, "rpm",
        "MS0 main fuel-cut rev limiter pair (resume, cut) RPM; also base for ign cut.", "ms0",
    ))
    maps.append(MapSpec(
        "rev_limit_main_ms1", "rev_limit_ms1_pair",
        0x29EB8, 1, 2, 2, None, None, "rpm",
        "MS1 factory/HRC slot main fuel-cut rev limiter pair (stock 16000/16032 RPM).", "ms1",
    ))
    maps.append(MapSpec(
        "rev_limit_ign_offset_ms0", "rev_limit_offset",
        0x29874, 1, 1, 2, None, None, "rpm",
        "MS0 RPM offset added to main rev limiter for ignition cut (stock 500).", "ms0",
    ))
    maps.append(MapSpec(
        "rev_limit_ign_offset_ms1", "rev_limit_offset",
        0x2A0CE, 1, 1, 2, None, None, "rpm",
        "MS1 RPM offset added to main rev limiter for ignition cut (stock 2000).", "ms1",
    ))
    maps.append(MapSpec(
        "rev_limit_neutral", "rev_limit_neutral_pair",
        0x27786, 1, 2, 2, None, None, "rpm",
        "Gear-0/neutral rev limiter pair (resume, cut) RPM; 0xFFFF disables.", "shared",
    ))
    for g_idx in range(1, 4):
        maps.append(MapSpec(
            f"rev_limit_guard{g_idx}", "rev_limit_scalar",
            0x29154 + (g_idx - 1) * 2, 1, 1, 2, None, None, "rpm",
            f"Companion fuel-path RPM ceiling guard #{g_idx}.", "shared",
        ))
    maps.append(MapSpec(
        "speed_limit", "speed_limit_triple",
        0x27780, 1, 3, 2, None, None, "raw_u16be (km/h * 16)",
        "Speed-limiter triple (release, enter, high) in 1/16 km/h; 0xFFFF disables.",
        "shared",
    ))
    return tuple(maps)


_REV_MGP_R1 = CodeRevision(
    code_rev="mgp_r1",
    mcu="Renesas M32R (256 KiB big-endian, 24 KiB boot)",
    boot_end=0x6000,
    boot_prefix_offset=0x5FF0,
    boot_prefix=bytes.fromhex("0100f30000"),
    checksum_layout="tail-end-8-ff",
    tail_suffix=TAIL_SUFFIX_MGP,
    mikrth_offset=0x2905D,
    ecm_id_offset=0x29089,
    pre_sw_is_ecmid_tail=False,
    ign_thresh_offset=0x38211,
    ign_thresh_len=3,
    ign_thresh_mirror_offset=None,
    ign_override_u16_offset=None,
    map_sets=("ms0", "ms1"),
    map_switch_note=(
        "Selector r12+0xC2E7 reads GPIO 0x800700 bit 4 active-low (3-sample debounced) "
        "for fuel, staging, and main rev-limit/ign-offset; ignition is shared."
    ),
    csum_loop_note=(
        "boot [0x0,0x6000) @0x11B8 (halt 0xC300, no bypass); app [0x6000,0x40000) "
        "@0x11FC (4x0xE800) and scrubber @0x1278 (halt 0xC400, bypass 0x3FF44&0x80)."
    ),
    ms1_note=(
        "On all 4 verified stock mgp_r1 dumps, MS1 is an un-localized factory "
        "800..18,000 RPM slot (byte-identical across A01/D01/F01/L01) with stock "
        "16,000/16,032 RPM main rev limit and +2,000 RPM ignition-cut offset."
    ),
    xrefs=_MGP_CSUM_XREFS + (
        (0x0DD84, 0x3EAEC), (0x0DDB8, 0x3EAF4), (0x0DD54, 0x3EAFC),
        (0x0E4D4, 0x3EB04), (0x0E424, 0x3EB24), (0x0F8A8, 0x3EB44),
        (0x11D30, 0x31D3E), (0x11E18, 0x3764E), (0x11DE0, 0x37DBA),
        (0x11E54, 0x38211), (0x11E64, 0x38212), (0x11E44, 0x38213),
        (0x1139C, 0x27780), (0x11380, 0x27782), (0x113B8, 0x27784),
        (0x11324, 0x27786), (0x11340, 0x27788),
        (0x0F3B4, 0x2AA28), (0x11B1C, 0x2AA28), (0x0F3A0, 0x2AA30),
        (0x11B04, 0x2AD58),
        (0x0EA1C, 0x29154), (0x0EC6C, 0x29156), (0x0EF78, 0x29158),
        (0x1E6FC, 0x2905D), (0x095F0, 0x29089),
    ),
    ptr_tables=(
        PtrTableSpec("mgp_r1_maps_ms0_ms1", 0x3EAEC, (
            0x2E160, 0x3A624, 0x37E42, 0x3E202, 0x2E192, 0x3A656,
            0x2E1DE, 0x3A6A2, 0x2E94A, 0x3AE0E, 0x2F0B6, 0x3B57A, 0x2F822, 0x3BCE6,
            0x2FF8E, 0x3C452, 0x306FA, 0x3CBBE, 0x30E66, 0x3D32A, 0x315D2, 0x3DA96,
            0x37E5B, 0x3E21B,
        )),
        PtrTableSpec("mgp_r1_rev_main_ptrs", 0x2AA28, (
            0x29130, 0x29EB8, 0x29132, 0x29EBA,
        )),
        PtrTableSpec("mgp_r1_rev_ign_off_ptrs", 0x2AD58, (0x29874, 0x2A0CE)),
    ),
    axes=(
        AxisSpec("tps_25_ms0", 0x2E160, 25, 2, "raw_u16be"),
        AxisSpec("map_25_ms0", 0x37E42, 25, 1, "raw_u8"),
        AxisSpec("rpm_38_ms0", 0x2E192, 38, 2, "rpm"),
        AxisSpec("tps_25_ms1", 0x3A624, 25, 2, "raw_u16be"),
        AxisSpec("map_25_ms1", 0x3E202, 25, 1, "raw_u8"),
        AxisSpec("rpm_38_ms1", 0x3A656, 38, 2, "rpm"),
    ),
    maps=_build_mgp_r1_maps(),
)


def _build_mgp_r2_maps() -> tuple[MapSpec, ...]:
    maps: list[MapSpec] = []
    for cyl in range(1, 5):
        maps.append(MapSpec(
            f"fuel_map_cyl{cyl}", "fuel_map",
            0x2E210 + (cyl - 1) * FUEL_STRIDE, 38, 25, 2,
            "map_25", "rpm_38", "raw_u16be",
            f"Cylinder {cyl} MAP-indexed base fuel (RPM x u16be MAP).",
        ))
    for cyl in range(1, 5):
        maps.append(MapSpec(
            f"fuel_tps_cyl{cyl}", "fuel_tps",
            0x2FFC0 + (cyl - 1) * FUEL_STRIDE, 38, 25, 2,
            "tps_25", "rpm_38", "raw_u16be",
            f"Cylinder {cyl} TPS-indexed base fuel (RPM x u16be TPS).",
        ))
    maps.append(MapSpec(
        "injector_balance", "injector_balance",
        0x37E76, 38, 25, 1, "tps_25", "rpm_38", "raw_u8",
        "Secondary/primary injector staging ratio (RPM x u16be TPS; clamped 0..256).",
    ))
    bank_labels = (
        ("bank_hi", "high-gear bank (TPS > 0x37E38 override or gear >= thr_hi)"),
        ("bank_mid", "mid-gear bank (thr_lo <= gear < thr_hi)"),
        ("bank_lo", "low-gear bank (gear < thr_lo)"),
    )
    for cyl in range(1, 5):
        for b_idx, (b_name, b_desc) in enumerate(bank_labels):
            slot = (cyl - 1) * 3 + b_idx
            maps.append(MapSpec(
                f"ign_cyl{cyl}_{b_name}", "ign",
                0x31D70 + slot * IGN16_STRIDE, 38, 25, 2,
                "tps_25", "rpm_38", "raw_u16be",
                f"u16be cylinder {cyl} ignition {b_desc} (clamped 0..1024).",
            ))
    maps.append(MapSpec(
        "ign_neutral", "ign",
        0x37680, 38, 25, 2, "tps_25", "rpm_38", "raw_u16be",
        "u16be neutral-gear ignition advance (clamped 0..1024).",
    ))
    maps.append(MapSpec(
        "ign_fallback", "ign_fallback",
        0x37DEC, 38, 1, 2, None, "rpm_38", "raw_u16be",
        "u16be 1D RPM fallback/crank ignition advance (clamped 0..1024).",
    ))
    maps.append(MapSpec(
        "rev_limit_main", "rev_limit_pair",
        0x263CE, 1, 2, 2, None, None, "rpm",
        "Main fuel-cut rev limiter pair (resume, cut) RPM; also base for ign cut.",
    ))
    maps.append(MapSpec(
        "rev_limit_ign_offset", "rev_limit_offset",
        0x26B72, 1, 1, 2, None, None, "rpm",
        "RPM offset added to main rev limiter for ignition cut (stock 500).",
    ))
    maps.append(MapSpec(
        "rev_limit_neutral", "rev_limit_neutral_pair",
        0x24D32, 1, 2, 2, None, None, "rpm",
        "Gear-0/neutral rev limiter pair (resume, cut) RPM; 0xFFFF disables.",
    ))
    for g_idx in range(1, 4):
        maps.append(MapSpec(
            f"rev_limit_guard{g_idx}", "rev_limit_scalar",
            0x263F2 + (g_idx - 1) * 2, 1, 1, 2, None, None, "rpm",
            f"Companion fuel-path RPM ceiling guard #{g_idx}.",
        ))
    maps.append(MapSpec(
        "speed_limit", "speed_limit_triple",
        0x24D2C, 1, 3, 2, None, None, "raw_u16be (km/h * 16)",
        "Speed-limiter triple (release, enter, high) in 1/16 km/h; 0xFFFF disables.",
    ))
    return tuple(maps)


_REV_MGP_R2 = CodeRevision(
    code_rev="mgp_r2",
    mcu="Renesas M32R (256 KiB big-endian, 24 KiB boot)",
    boot_end=0x6000,
    boot_prefix_offset=0x5FF0,
    boot_prefix=bytes.fromhex("0101830000"),
    checksum_layout="tail-end-8-ff",
    tail_suffix=TAIL_SUFFIX_MGP,
    mikrth_offset=0x261E9,
    ecm_id_offset=0x26215,
    pre_sw_is_ecmid_tail=False,
    ign_thresh_offset=0x3822C,
    ign_thresh_len=2,
    ign_thresh_mirror_offset=None,
    ign_override_u16_offset=0x37E38,
    map_sets=("ms0",),
    map_switch_note="Single map set; all tables addressed directly via M32R ld24.",
    csum_loop_note=(
        "boot [0x0,0x6000) @0x11B8 (halt 0xC300, no bypass); app [0x6000,0x40000) "
        "@0x11FC (4x0xE800) and scrubber @0x1278 (halt 0xC400, bypass 0x3FF44&0x80)."
    ),
    ms1_note=None,
    xrefs=_MGP_CSUM_XREFS + (
        (0x0D610, 0x2E160), (0x0D634, 0x2E192), (0x0D5EC, 0x2E1C4),
        (0x0DC9C, 0x2E210), (0x0DCC0, 0x2E97C), (0x0DCE4, 0x2F0E8), (0x0DD08, 0x2F854),
        (0x0DC10, 0x2FFC0), (0x0DC30, 0x3072C), (0x0DC50, 0x30E98), (0x0DC70, 0x31604),
        (0x0EFF4, 0x37E76),
        (0x10DFC, 0x31D70), (0x10EE4, 0x37680), (0x10EAC, 0x37DEC),
        (0x10F10, 0x37E38), (0x10F20, 0x3822C), (0x10F30, 0x3822D),
        (0x10688, 0x24D2C), (0x1066C, 0x24D2E), (0x106A4, 0x24D30),
        (0x10610, 0x24D32), (0x1062C, 0x24D34),
        (0x0EB4C, 0x263CE), (0x10C68, 0x263CE), (0x0EB40, 0x263D0),
        (0x10C60, 0x26B72),
        (0x0E1C4, 0x263F2), (0x0E414, 0x263F4), (0x0E720, 0x263F6),
        (0x1CB6C, 0x261E9), (0x091CC, 0x26215),
    ),
    ptr_tables=(),
    axes=(
        AxisSpec("tps_25", 0x2E160, 25, 2, "raw_u16be"),
        AxisSpec("map_25", 0x2E192, 25, 2, "raw_u16be"),
        AxisSpec("rpm_38", 0x2E1C4, 38, 2, "rpm"),
    ),
    maps=_build_mgp_r2_maps(),
)


def _assert_revision_disjoint(rev: CodeRevision) -> None:
    seen: set[int] = set()
    protected = (
        set(range(0, rev.boot_end))
        | set(range(rev.mikrth_offset, rev.mikrth_offset + 6))
        | set(range(rev.ecm_id_offset, rev.ecm_id_offset + 12))
        | set(range(rev.ign_thresh_offset, rev.ign_thresh_offset + rev.ign_thresh_len))
        | {BYPASS_OFFSET, PRE_SW_OFFSET, PRE_SW_OFFSET + 1}
        | set(range(SW_ID_OFFSET, SW_ID_OFFSET + 8))
        | set(range(TAIL_PREFIX_OFFSET, FLASH_SIZE))
    )
    if rev.ign_thresh_mirror_offset is not None:
        protected |= set(range(
            rev.ign_thresh_mirror_offset, rev.ign_thresh_mirror_offset + rev.ign_thresh_len
        ))
    if rev.ign_override_u16_offset is not None:
        protected |= {rev.ign_override_u16_offset, rev.ign_override_u16_offset + 1}
    for spec in rev.maps:
        span = set(range(spec.z_address, spec.z_address + spec.byte_size))
        assert not (span & seen), f"{rev.code_rev}: overlapping map {spec.name}"
        assert not (span & protected), f"{rev.code_rev}: {spec.name} hits protected byte"
        seen |= span


for _rev in (_REV_MFL_R1, _REV_MFL_R2, _REV_MGP_R1, _REV_MGP_R2):
    _assert_revision_disjoint(_rev)

_REV_BY_SW_ID: dict[bytes, CodeRevision] = {
    b"MFLA408 ": _REV_MFL_R1,
    b"MFLF101 ": _REV_MFL_R1,
    b"MFLG101 ": _REV_MFL_R1,
    b"MFLA40C ": _REV_MFL_R2,
    b"MFLF102 ": _REV_MFL_R2,
    b"MFLG102 ": _REV_MFL_R2,
    b"MGPA107 ": _REV_MGP_R1,
    b"MGPG102 ": _REV_MGP_R2,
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
    sha256: str,
    md5: str,
    ign_ovr: int | None = None,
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
        model=f"Honda CBR1000RR Fireblade SC59 ({part})",
        years=years,
        region=region,
        source_repo=source_repo,
        revision=rev,
        ign_thresh_expected=ign_thr,
        ign_override_expected=ign_ovr,
        reference_sha256=sha256,
        reference_md5=md5,
        axis_by_name={ax.name: ax for ax in rev.axes},
        map_by_name={m.name: m for m in rev.maps},
    )


_H = "HondaECU@db0a6cb8 (GPL-3.0)"
_A = "ApexECUVault@9fb8f2f5 (MIT)"

PROFILES: tuple[CalibrationProfile, ...] = (
    # MFL-rev1 (2008-2011 export, 13 IDs)
    _mk("38770-MFL-622", "MFLA408 ", "01005e0301", "2008-2011", "Market 03 (FR, 12,300 RPM)", _H,
        _REV_MFL_R1, (4, 3, 63),
        "292ea9dcc4da8491a87be95e54899d464a2e9692d411832731ba57ec7c54070a",
        "a469edb62eb524a0748be7aceaddacb7"),
    _mk("38770-MFL-644", "MFLA408 ", "01005e0103", "2008-2011", "Market 01 (EU/ED)", _H,
        _REV_MFL_R1, (4, 3, 63),
        "69682162f974c6e90ecd44242277a08f22e64587748e0559fe8cb07c522b2078",
        "6dcb21f697b1a7da5b0884571536b4f6"),
    _mk("38770-MFL-671", "MFLA408 ", "01005e0401", "2008-2011", "Market 04 (US/A)", _H,
        _REV_MFL_R1, (4, 3, 63),
        "afc08178db9ff56a839d6e3502a4ad1ce337f337d2f236e6a276802afbafc72d",
        "f74c4d596481a581dcd23ac3d63f846f"),
    _mk("38770-MFL-773", "MFLA408 ", "01005e0503", "2008-2011", "Market 05 (CA/L)", _H,
        _REV_MFL_R1, (4, 3, 63),
        "885d97266db1bd032c6491ea5f8b8ec1a388376c27fa72f7c3000aa61653105d",
        "9f540444500d7f3da0c0384d10c461a6"),
    _mk("38770-MFL-691", "MFLF101 ", "0100b00401", "2008-2011", "Market 04 (US/A)", _A,
        _REV_MFL_R1, (4, 3, 63),
        "625e86a5317aad0eb78da58b4d740e083ba07cf23f0692ad4dfa5171e207dd1f",
        "d917325508447d48aa38cef35c409bc5"),
    _mk("38770-MFL-741", "MFLF101 ", "0100b00301", "2008-2011", "Market 03 (FR, 12,300 RPM)", _H,
        _REV_MFL_R1, (4, 3, 63),
        "98733acdd24104164618b5f8668034953e2905b8ffd49943f2fa71bc706305f6",
        "0f44e20d7dea5c95157cf41c5ebc6be0"),
    _mk("38770-MFL-761", "MFLF101 ", "0100b00102", "2008-2011", "Market 01 (EU/ED)", _H,
        _REV_MFL_R1, (4, 3, 63),
        "2aad1a7049526c24ca0745d48d26eba2b3f03d9cceec25faed19498adbff2214",
        "9d08caf02fdead1e4647c3d0e73f9065"),
    _mk("38770-MFL-861", "MFLF101 ", "0100b00501", "2008-2011", "Market 05 (CA/L)", _A,
        _REV_MFL_R1, (4, 3, 63),
        "10943b19e7956eb73381958d9af4d62b8fcad8f22ce600a9c4a3d9be38ea0a24",
        "8eb7c11f6cce6e4844896ecd56630ed6"),
    _mk("38770-MFL-871", "MFLF101 ", "0100b00801", "2008-2011", "Market 08", _A,
        _REV_MFL_R1, (4, 3, 63),
        "28e54aa1e436bb350d059ae4e1a953d662e8a0e48a04b5a8f187107beb7ecc22",
        "b35a7c1edcf9c7d31c43a4545a4ad4f5"),
    _mk("38770-MFL-A21", "MFLG101 ", "0100b70401", "2008-2011", "US (Market 04)", _H,
        _REV_MFL_R1, (4, 3, 63),
        "8c455829548a7b181b1eb4d6efbbfbbcc76a6bcc7f9d2c62f750b9e874a88254",
        "566e5379f862e29064a7b6a61059ee73"),
    _mk("38770-MFL-D21", "MFLG101 ", "0100b70101", "2008-2011", "EU/ED (Market 01)", _H,
        _REV_MFL_R1, (4, 3, 63),
        "951109e963a3e1c0aa253d529b5c2a4abbff058f91b6ed6deadeb204f453713f",
        "52dd1534dfe38eb2fddfe319b716c02c"),
    _mk("38770-MFL-F21", "MFLG101 ", "0100b70301", "2008-2011", "FR (Market 03, 12,300 RPM)", _H,
        _REV_MFL_R1, (4, 3, 63),
        "2af514b7905bcb7936713e4c63f6b70acc3a4c2d103e9d20421c1a5440bf800d",
        "6ff2f8e2122134d6fdc0706730e821c9"),
    _mk("38770-MFL-L21", "MFLG101 ", "0100b70501", "2008-2011", "CA (Market 05)", _A,
        _REV_MFL_R1, (4, 3, 63),
        "e274c20a0ddb76cd17c7bd77db64008f1d297c5f358fb32bacfc68a9ccc12a64",
        "cd5381d89fc000b0dd9c6d640a1eb754"),
    # MFL-rev2 (2008-2011 JP, 3 IDs)
    _mk("38770-MFL-702", "MFLA40C ", "01005e0601", "2008-2011", "JP (Market 06)", _A,
        _REV_MFL_R2, (4, 2, 255),
        "20c998d18231bafea68db321fb48b0aaf01af133267c5a000254e1576fec3aee",
        "a9649caa83ed794ebe36a020fdc8178f"),
    _mk("38770-MFL-J21", "MFLG102 ", "0100b70601", "2008-2011", "JP (Market 06)", _A,
        _REV_MFL_R2, (4, 2, 255),
        "6ece338d66e192fe888e4f04d87de1ea189bc5eb483945ca72d63f5bd2a73052",
        "fc496239d752f563f05fe6756a02baf6"),
    _mk("38770-MFL-J41", "MFLF102 ", "0100b00601", "2008-2011", "JP (Market 06)", _A,
        _REV_MFL_R2, (4, 2, 255),
        "ccd2b1b7bf39bf4c7f1cf699460a2cec8dbf54964579aaaf7543683bf54b5668",
        "06e127927748cdd87b21c6f78d6e4357"),
    # MGP-rev1 (2012-2013, 4 IDs)
    _mk("38770-MGP-A01", "MGPA107 ", "0100f30401", "2012-2013", "US (Market 04)", _H,
        _REV_MGP_R1, (5, 3, 63),
        "c0fb37e60fbf38a8479166a5ef9ca0fdcc8b4f7c37de97f9dadaab1db0da0764",
        "f413f5bbb98943759172be4515d58a82"),
    _mk("38770-MGP-D01", "MGPA107 ", "0100f30101", "2012-2013", "EU/ED (Market 01)", _H,
        _REV_MGP_R1, (5, 3, 63),
        "48975f592057e1add33e7436771c345d3211e70be2f963c63be30dac0e3fc332",
        "1f8694a9815a91e797da6a4013228cdb"),
    _mk("38770-MGP-F01", "MGPA107 ", "0100f30301", "2012-2013", "FR (Market 03, 12,300 RPM)", _H,
        _REV_MGP_R1, (5, 3, 63),
        "3d8581a74f609b449ba15928b37ac5f44a6f138cafd9ff7e5ce89b5c8cd24a6a",
        "6ba0940cda716cccedcf902a6a0b2f8a"),
    _mk("38770-MGP-L01", "MGPA107 ", "0100f30501", "2012-2013", "CA (Market 05)", _A,
        _REV_MGP_R1, (5, 3, 63),
        "a30348a3aaa1e136173dce12cb868909913e60b488092bdb5f6640b02e0ec35b",
        "77e7b178138477fca47d8ecbf02be622"),
    # MGP-rev2 (2014-2016, 3 IDs)
    _mk("38770-MGP-A92", "MGPG102 ", "0101830401", "2014-2016", "US (Market 04)", _H,
        _REV_MGP_R2, (3, 2),
        "c4b009ec8dbd44565f0738c3e0a8acc2df4113fd698d52857a3d89f980a265e4",
        "328482096806497eecc516783ee3dbe8", ign_ovr=252),
    _mk("38770-MGP-D62", "MGPG102 ", "0101830101", "2014-2016", "EU/ED (Market 01)", _H,
        _REV_MGP_R2, (4, 3),
        "37afc2464d5be612f8320d0660e342215d090068df61ce1d6e3ff2584081f6e9",
        "dea0de53cd2a0e7f5acb9b0c20b51ee3", ign_ovr=252),
    _mk("38770-MGP-F63", "MGPG102 ", "0101830302", "2014-2016", "FR (Market 03, 12,300 RPM)", _H,
        _REV_MGP_R2, (4, 3),
        "55453a3bec9f7664a90dac3695ab06d73f635b24f4501d0f4c172969aee685ea",
        "f79fb005310ce70f0f8dd77cc02f5568", ign_ovr=252),
)

_BY_KEY: dict[tuple[bytes, bytes], CalibrationProfile] = {
    (p.sw_id_raw, p.ecm_id_raw): p for p in PROFILES
}
assert len(_BY_KEY) == len(PROFILES) == 23
assert len({p.ecu_id for p in PROFILES}) == 23
assert len({p.ecm_id_raw for p in PROFILES}) == 23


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
    stored: int | None = None,
    boot_end: int | None = None,
    boot_sum: int | None = None,
    app_sum: int | None = None,
) -> VerificationReport:
    return VerificationReport(
        ok=False, layout_ok=False, checksum_ok=False, boot_ok=False,
        app_ok=False, bypass_ok=False, repairable=False, editable=False,
        size=size, sha256=sha256, ecu_id=None, sw_id=sw_id, ecm_id=ecm_id,
        code_rev=code_rev,
        checksum_offset=CHECKSUM_OFFSET if stored is not None else None,
        checksum_layout=None, stored_checksum=stored, boot_end=boot_end,
        boot_sum=boot_sum, app_sum=app_sum, profile=None,
        errors=(msg,), blocked_reason=msg,
    )


def _read_axis(data: bytes, ax: AxisSpec) -> list[int]:
    fmt = f">{ax.count}{'B' if ax.elem_bytes == 1 else 'H'}"
    return list(struct.unpack_from(fmt, data, ax.address))


def verify_image(raw: bytes | bytearray | memoryview) -> VerificationReport:
    """Verify a 256 KiB Honda Keihin CBR1000RR SC59 (``MFL`` / ``MGP``) M32R image."""
    data = bytes(raw)
    size = len(data)
    sha256 = hashlib.sha256(data).hexdigest()

    if size != FLASH_SIZE:
        return _fail_early(
            size, sha256, f"expected {FLASH_SIZE} bytes (256 KiB), got {size}"
        )

    stored = data[CHECKSUM_OFFSET]
    if data[TAIL_PREFIX_OFFSET : TAIL_PREFIX_OFFSET + 8] != TAIL_PREFIX:
        return _fail_early(size, sha256, "missing 8-byte 0xFF tail prefix at 0x3FFF0", stored=stored)

    sw_raw = data[SW_ID_OFFSET : SW_ID_OFFSET + 8]
    sw_text = sw_raw.rstrip(b" ").decode("ascii", errors="replace")
    rev = _REV_BY_SW_ID.get(sw_raw)
    if rev is None:
        return _fail_early(
            size, sha256, f"unsupported SC59 SW ID {sw_raw!r} at 0x3FFDE",
            sw_id=sw_text, stored=stored,
        )

    boot_sum = sum(data[: rev.boot_end]) & 0xFF
    app_sum = sum(data[rev.boot_end :]) & 0xFF

    if data[TAIL_SUFFIX_OFFSET : TAIL_SUFFIX_OFFSET + 7] != rev.tail_suffix:
        return _fail_early(
            size, sha256,
            f"tail suffix at 0x3FFF9 does not match {rev.checksum_layout}",
            sw_id=sw_text, code_rev=rev.code_rev, stored=stored,
            boot_end=rev.boot_end, boot_sum=boot_sum, app_sum=app_sum,
        )

    ecm_raw = data[rev.ecm_id_offset : rev.ecm_id_offset + 5]
    ecm_hex = ecm_raw.hex().upper()
    refused_msg = REFUSED_ECM_IDS.get(ecm_raw)
    if refused_msg is not None:
        return _fail_early(
            size, sha256, refused_msg,
            sw_id=sw_text, ecm_id=ecm_hex, code_rev=rev.code_rev, stored=stored,
            boot_end=rev.boot_end, boot_sum=boot_sum, app_sum=app_sum,
        )

    prof = _BY_KEY.get((sw_raw, ecm_raw))
    if prof is None:
        return _fail_early(
            size, sha256,
            f"unsupported SC59 ECMID {ecm_hex} at 0x{rev.ecm_id_offset:05X} for SW {sw_text!r}",
            sw_id=sw_text, ecm_id=ecm_hex, code_rev=rev.code_rev, stored=stored,
            boot_end=rev.boot_end, boot_sum=boot_sum, app_sum=app_sum,
        )

    errors: list[str] = []

    vec0 = struct.unpack_from(">I", data, 0)[0]
    if vec0 != RESET_VEC0:
        errors.append(f"reset word 0x{vec0:08X} != 0x{RESET_VEC0:08X}")

    if rev.boot_prefix_offset is not None:
        got_bp = data[rev.boot_prefix_offset : rev.boot_prefix_offset + len(rev.boot_prefix)]
        if got_bp != rev.boot_prefix:
            errors.append(
                f"boot family prefix {got_bp.hex().upper()} at 0x{rev.boot_prefix_offset:04X} "
                f"!= {rev.boot_prefix.hex().upper()}"
            )

    if data[rev.mikrth_offset : rev.mikrth_offset + 6] != MIKRTH_MARKER:
        errors.append(f"missing MIKRTH marker at 0x{rev.mikrth_offset:05X}")
    if data[rev.ecm_id_offset + 5 : rev.ecm_id_offset + 12] != ECMID_SUFFIX:
        errors.append(f"unexpected ECMID suffix at 0x{rev.ecm_id_offset + 5:05X}")

    expected_pre_sw = prof.ecm_id_raw[3:5] if rev.pre_sw_is_ecmid_tail else b"\x00\x00"
    got_pre_sw = data[PRE_SW_OFFSET : PRE_SW_OFFSET + 2]
    if got_pre_sw != expected_pre_sw:
        errors.append(
            f"pre-SW bytes {got_pre_sw.hex().upper()} at 0x{PRE_SW_OFFSET:05X} "
            f"!= {expected_pre_sw.hex().upper()}"
        )

    for pc, target in rev.xrefs:
        if not _check_ld24(data, pc, target):
            errors.append(f"M32R ld24 xref mismatch at 0x{pc:05X} -> 0x{target:06X}")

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
    if rev.ign_thresh_mirror_offset is not None:
        got_mthr = tuple(
            data[rev.ign_thresh_mirror_offset : rev.ign_thresh_mirror_offset + rev.ign_thresh_len]
        )
        if got_mthr != prof.ign_thresh_expected:
            errors.append(
                f"MS1 ign bank thresholds {list(got_mthr)} at "
                f"0x{rev.ign_thresh_mirror_offset:05X} != {list(prof.ign_thresh_expected)}"
            )
    if rev.ign_override_u16_offset is not None and prof.ign_override_expected is not None:
        got_ovr = struct.unpack_from(">H", data, rev.ign_override_u16_offset)[0]
        if got_ovr != prof.ign_override_expected:
            errors.append(
                f"ign TPS override {got_ovr} at 0x{rev.ign_override_u16_offset:05X} "
                f"!= {prof.ign_override_expected}"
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

    boot_ok = boot_sum == 0
    app_ok = app_sum == 0
    if not boot_ok:
        errors.append(
            f"bootloader byte sum [0x00000, 0x{rev.boot_end:05X}) mod 256 is "
            f"0x{boot_sum:02X} != 0 (read-only; repair refused)"
        )
    if not app_ok:
        errors.append(
            f"application byte sum [0x{rev.boot_end:05X}, 0x40000) mod 256 is "
            f"0x{app_sum:02X} != 0"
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
        checksum_offset=CHECKSUM_OFFSET,
        checksum_layout=cs_layout or rev.checksum_layout,
        stored_checksum=stored, boot_end=rev.boot_end,
        boot_sum=boot_sum, app_sum=app_sum, profile=prof,
        errors=tuple(errors), blocked_reason=blocked_reason,
    )


def _read_elem(buf: bytes | bytearray, off: int, elem_bytes: int) -> int:
    return buf[off] if elem_bytes == 1 else (buf[off] << 8) | buf[off + 1]


def _write_elem(buf: bytearray, off: int, elem_bytes: int, val: int) -> None:
    if elem_bytes == 1:
        buf[off] = val
    else:
        struct.pack_into(">H", buf, off, val)


def _max_raw_for(spec: MapSpec) -> int:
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
    if spec.category in REV_PAIR_CATEGORIES:
        entry["resume_raw"] = vals[0]
        entry["cut_raw"] = vals[1]
        if spec.category == "rev_limit_neutral_pair":
            entry["disabled"] = vals == (DISABLED_U16, DISABLED_U16)
    elif spec.category == "speed_limit_triple":
        entry["release_raw"] = vals[0]
        entry["enter_raw"] = vals[1]
        entry["high_raw"] = vals[2]
        disabled = vals == (DISABLED_U16, DISABLED_U16, DISABLED_U16)
        entry["disabled"] = disabled
        entry["release_kmh"] = None if disabled else round(vals[0] / SPEED_SCALE, 4)
        entry["enter_kmh"] = None if disabled else round(vals[1] / SPEED_SCALE, 4)
        entry["high_kmh"] = None if disabled else round(vals[2] / SPEED_SCALE, 4)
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
    """Read-only inspection of a verified Honda Keihin SC59 256 KiB image."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaKeihinSc59Error(rep.blocked_reason or "cannot inspect unverified SC59 image")
    prof = rep.profile
    rev = prof.revision
    if map_name is not None and map_name not in prof.map_by_name:
        raise HondaKeihinSc59Error(f"unknown map {map_name!r} for {prof.ecu_id}")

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
        "mikrth_offset": f"0x{rev.mikrth_offset:05X}",
        "bypass_offset": f"0x{BYPASS_OFFSET:05X}",
        "ign_bank_thresholds_offset": f"0x{rev.ign_thresh_offset:05X}",
        "ign_bank_thresholds": list(prof.ign_thresh_expected),
        "map_sets": list(rev.map_sets),
        "map_switch_note": rev.map_switch_note,
        "reference_sha256": prof.reference_sha256,
        "reference_md5": prof.reference_md5,
        "matches_reference_sha256": rep.sha256 == prof.reference_sha256,
        "csum_loop_note": rev.csum_loop_note,
    }
    if rev.ign_override_u16_offset is not None and prof.ign_override_expected is not None:
        prof_info["ign_tps_override_offset"] = f"0x{rev.ign_override_u16_offset:05X}"
        prof_info["ign_tps_override"] = prof.ign_override_expected
    if rev.ms1_note is not None:
        prof_info["ms1_note"] = rev.ms1_note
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
        raise HondaKeihinSc59Error(f"{label} must be an integer")
    return val


def _require_num(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise HondaKeihinSc59Error(f"{label} must be a finite number")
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
    """Apply bounded calibration edits and update the single checksum byte at ``0x3FFF8``."""
    if not isinstance(edits, list):
        raise HondaKeihinSc59Error("edits must be a JSON list")
    data = bytes(raw)
    src_sha = hashlib.sha256(data).hexdigest()
    if expected_source_sha256 is not None:
        if not isinstance(expected_source_sha256, str) or src_sha != expected_source_sha256.strip():
            raise HondaKeihinSc59Error(
                f"source SHA-256 mismatch: expected {expected_source_sha256!r}, got {src_sha}"
            )

    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok or not rep.repairable:
        raise HondaKeihinSc59Error(rep.blocked_reason or "image cannot be verified or edited")
    if not rep.checksum_ok and not allow_checksum_repair:
        raise HondaKeihinSc59Error(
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
        if off < rev.boot_end or off + length > CHECKSUM_OFFSET:
            raise HondaKeihinSc59Error(
                f"refusing to write outside editable app region at 0x{off:05X}"
            )
        if off <= BYPASS_OFFSET < off + length:
            raise HondaKeihinSc59Error("refusing to touch checksum bypass flag byte")
        span = set(range(off, off + length))
        if span & touched:
            raise HondaKeihinSc59Error(f"overlapping edit touching {label} at 0x{off:05X}")
        touched.update(span)

    for idx, ed in enumerate(edits):
        if not isinstance(ed, dict):
            raise HondaKeihinSc59Error(f"edit[{idx}] must be a JSON object")
        kind = ed.get("kind")
        mname = ed.get("map")
        if not isinstance(mname, str) or mname not in by_name:
            raise HondaKeihinSc59Error(f"edit[{idx}] unknown map {mname!r} for {prof.ecu_id}")
        spec = by_name[mname]

        if kind == "cell":
            extra = set(ed) - {"kind", "map", "row", "col", "raw"}
            if extra:
                raise HondaKeihinSc59Error(f"edit[{idx}] unknown cell fields: {sorted(extra)}")
            if spec.category not in MAP_CATEGORIES:
                raise HondaKeihinSc59Error(
                    f"edit[{idx}] use rev_limit/speed_limit/scalar kind for {spec.category!r}"
                )
            row = _require_int(ed.get("row"), f"edit[{idx}].row")
            col = _require_int(ed.get("col"), f"edit[{idx}].col")
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            if not (0 <= row < spec.rows and 0 <= col < spec.cols):
                raise HondaKeihinSc59Error(
                    f"edit[{idx}] ({row},{col}) outside {spec.rows}x{spec.cols}"
                )
            off = spec.z_address + (row * spec.cols + col) * spec.elem_bytes
            old_raw = _read_elem(out, off, spec.elem_bytes)
            hi = _max_raw_for(spec)
            if not (0 <= new_raw <= hi):
                raise HondaKeihinSc59Error(f"edit[{idx}].raw {new_raw} outside 0..{hi}")
            if spec.category in OFFSET_CATEGORIES:
                dmax = IGN8_DELTA_MAX if spec.elem_bytes == 1 else IGN16_DELTA_MAX
                if abs(new_raw - old_raw) > dmax:
                    raise HondaKeihinSc59Error(
                        f"edit[{idx}] ignition delta {new_raw - old_raw:+d} exceeds +-{dmax}"
                    )
            else:
                margin = max(
                    int(math.ceil(abs(old_raw) * SCALE_PCT_MAX / 100.0)),
                    CELL_SMALL_ABS_MARGIN,
                )
                if abs(new_raw - old_raw) > margin:
                    raise HondaKeihinSc59Error(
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
                raise HondaKeihinSc59Error(f"edit[{idx}] unknown scale fields: {sorted(extra)}")
            if spec.category not in SCALE_CATEGORIES:
                raise HondaKeihinSc59Error(
                    f"edit[{idx}] kind='scale' is not allowed on {spec.category!r} maps"
                )
            pct = _require_num(ed.get("pct"), f"edit[{idx}].pct")
            if not (-SCALE_PCT_MAX <= pct <= SCALE_PCT_MAX):
                raise HondaKeihinSc59Error(f"edit[{idx}].pct {pct} outside +-{SCALE_PCT_MAX:.0f}%")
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
                raise HondaKeihinSc59Error(f"edit[{idx}] unknown offset fields: {sorted(extra)}")
            if spec.category not in OFFSET_CATEGORIES:
                raise HondaKeihinSc59Error(
                    f"edit[{idx}] kind='offset' is allowed on ignition maps only"
                )
            delta = _require_int(ed.get("delta_raw"), f"edit[{idx}].delta_raw")
            dmax = IGN8_DELTA_MAX if spec.elem_bytes == 1 else IGN16_DELTA_MAX
            hi = _max_raw_for(spec)
            if not (-dmax <= delta <= dmax):
                raise HondaKeihinSc59Error(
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
                raise HondaKeihinSc59Error(
                    f"edit[{idx}] unknown rev_limit fields: {sorted(extra)}"
                )
            if spec.category not in REV_PAIR_CATEGORIES:
                raise HondaKeihinSc59Error(
                    f"edit[{idx}] kind='rev_limit' requires a rev-limit pair, got {spec.name!r}"
                )
            resume = _require_int(ed.get("resume_rpm"), f"edit[{idx}].resume_rpm")
            cut = _require_int(ed.get("cut_rpm"), f"edit[{idx}].cut_rpm")
            old_res, old_cut = struct.unpack_from(">HH", out, spec.z_address)
            if spec.category == "rev_limit_neutral_pair" and (resume, cut) == (
                DISABLED_U16,
                DISABLED_U16,
            ):
                pass
            else:
                if spec.category == "rev_limit_ms1_pair":
                    lo, hi = REV_MAIN_MIN_RPM, REV_MAIN_MS1_MAX_RPM
                    hyst, step = REV_MAIN_MS1_MIN_HYST_RPM, REV_MAIN_MS1_DELTA_MAX_RPM
                elif spec.category == "rev_limit_neutral_pair":
                    lo, hi = REV_NEUTRAL_MIN_RPM, REV_NEUTRAL_MAX_RPM
                    hyst, step = 0, REV_NEUTRAL_DELTA_MAX_RPM
                else:
                    lo, hi = REV_MAIN_MIN_RPM, REV_MAIN_MAX_RPM
                    hyst, step = REV_MAIN_MIN_HYST_RPM, REV_MAIN_DELTA_MAX_RPM
                if not (lo <= resume <= hi):
                    raise HondaKeihinSc59Error(
                        f"edit[{idx}].resume_rpm {resume} outside {lo}..{hi}"
                    )
                if not (lo <= cut <= hi):
                    raise HondaKeihinSc59Error(f"edit[{idx}].cut_rpm {cut} outside {lo}..{hi}")
                if cut - resume < hyst:
                    raise HondaKeihinSc59Error(
                        f"edit[{idx}] cut_rpm - resume_rpm must be >= {hyst}"
                    )
                was_disabled = (
                    spec.category == "rev_limit_neutral_pair"
                    and (old_res, old_cut) == (DISABLED_U16, DISABLED_U16)
                )
                if not was_disabled and (
                    abs(resume - old_res) > step or abs(cut - old_cut) > step
                ):
                    raise HondaKeihinSc59Error(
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

        elif kind == "speed_limit":
            extra = set(ed) - {"kind", "map", "release_raw", "enter_raw", "high_raw"}
            if extra:
                raise HondaKeihinSc59Error(
                    f"edit[{idx}] unknown speed_limit fields: {sorted(extra)}"
                )
            if spec.category != "speed_limit_triple":
                raise HondaKeihinSc59Error(
                    f"edit[{idx}] kind='speed_limit' requires speed_limit_triple, "
                    f"got {spec.name!r}"
                )
            rel = _require_int(ed.get("release_raw"), f"edit[{idx}].release_raw")
            ent = _require_int(ed.get("enter_raw"), f"edit[{idx}].enter_raw")
            high = _require_int(ed.get("high_raw"), f"edit[{idx}].high_raw")
            old_vals = struct.unpack_from(">3H", out, spec.z_address)
            new_vals = (rel, ent, high)
            if new_vals == (DISABLED_U16, DISABLED_U16, DISABLED_U16):
                pass
            else:
                for lbl, val in (("release_raw", rel), ("enter_raw", ent), ("high_raw", high)):
                    if not (SPEED_LIMIT_MIN_RAW <= val <= SPEED_LIMIT_MAX_RAW):
                        raise HondaKeihinSc59Error(
                            f"edit[{idx}].{lbl} {val} outside "
                            f"{SPEED_LIMIT_MIN_RAW}..{SPEED_LIMIT_MAX_RAW}"
                        )
                if not (rel <= ent <= high):
                    raise HondaKeihinSc59Error(
                        f"edit[{idx}] requires release_raw <= enter_raw <= high_raw"
                    )
                was_disabled = old_vals == (DISABLED_U16, DISABLED_U16, DISABLED_U16)
                if not was_disabled and any(
                    abs(n - o) > SPEED_LIMIT_DELTA_MAX_RAW for n, o in zip(new_vals, old_vals)
                ):
                    raise HondaKeihinSc59Error(
                        f"edit[{idx}] speed-limit step exceeds +-{SPEED_LIMIT_DELTA_MAX_RAW} "
                        f"(current {list(old_vals)})"
                    )
            _claim(spec.z_address, 6, spec.name)
            for k, (o, n) in enumerate(zip(old_vals, new_vals)):
                if n != o:
                    struct.pack_into(">H", out, spec.z_address + k * 2, n)
                    changed_cells += 1
            applied.append({
                "kind": "speed_limit", "map": spec.name,
                "before": list(old_vals), "after": list(new_vals),
            })

        elif kind == "scalar":
            extra = set(ed) - {"kind", "map", "raw"}
            if extra:
                raise HondaKeihinSc59Error(f"edit[{idx}] unknown scalar fields: {sorted(extra)}")
            if spec.category not in SCALAR_CATEGORIES:
                raise HondaKeihinSc59Error(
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
                lo, hi, step = REV_MAIN_MIN_RPM, REV_MAIN_MAX_RPM, REV_MAIN_DELTA_MAX_RPM
            if not (lo <= new_raw <= hi):
                raise HondaKeihinSc59Error(f"edit[{idx}].raw {new_raw} outside {lo}..{hi}")
            if abs(new_raw - old_raw) > step:
                raise HondaKeihinSc59Error(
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
            raise HondaKeihinSc59Error(
                f"edit[{idx}] unsupported kind {kind!r}; expected "
                "'cell', 'scale', 'offset', 'rev_limit', 'speed_limit', or 'scalar'"
            )

    repaired = _cs.repair_honda_keihin(bytes(out))
    if repaired[: rev.boot_end] != data[: rev.boot_end]:
        raise HondaKeihinSc59Error("internal guard: bootloader region changed")
    if repaired[BYPASS_OFFSET] != data[BYPASS_OFFSET]:
        raise HondaKeihinSc59Error("internal guard: bypass flag byte changed")
    if (
        repaired[rev.ecm_id_offset : rev.ecm_id_offset + 5]
        != data[rev.ecm_id_offset : rev.ecm_id_offset + 5]
    ):
        raise HondaKeihinSc59Error("internal guard: ECMID bytes changed")
    allowed = touched | {CHECKSUM_OFFSET}
    changed_bytes = 0
    for i in range(FLASH_SIZE):
        if repaired[i] != data[i]:
            if i not in allowed:
                raise HondaKeihinSc59Error(f"internal guard: unexpected byte change at 0x{i:05X}")
            changed_bytes += 1

    post = verify_image(repaired)
    if not post.ok:
        raise HondaKeihinSc59Error(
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
        checksum_offset=CHECKSUM_OFFSET,
        checksum_layout=rev.checksum_layout,
        checksum_before=data[CHECKSUM_OFFSET],
        checksum_after=repaired[CHECKSUM_OFFSET],
        changed_cells=changed_cells,
        changed_bytes=changed_bytes,
        byte_identical_to_source=(changed_bytes == 0),
        applied_edits=tuple(applied),
    )


def _col_labels(spec: MapSpec) -> tuple[str, ...]:
    if spec.category in REV_PAIR_CATEGORIES:
        return ("resume", "cut")
    if spec.category == "speed_limit_triple":
        return ("release_raw", "enter_raw", "high_raw")
    return tuple(str(i) for i in range(spec.cols))


def export_xdf(
    raw: bytes | bytearray | memoryview,
    *,
    title: str | None = None,
) -> str:
    """Export a clean-room TunerPro 1.60 XDF for a verified SC59 image."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaKeihinSc59Error(rep.blocked_reason or "cannot export XDF for unverified image")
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
        f"Honda Keihin SC59: {p['part_number']} ({p['sw_id']}, ECMID {p['ecm_id']}, "
        f"{p['code_rev']}) — {p['model']}",
        f"  MCU:      {p['mcu']}",
        f"  Region:   {p['region']} ({p['years']}) [{p['source_repo']}]",
        f"  SHA-256:  {v['sha256']} "
        f"({'matches stock pin' if p['matches_reference_sha256'] else 'differs from stock pin'})",
        f"  Checksum: {v['checksum_layout']} @{v['checksum_offset']} = {v['stored_checksum']} "
        f"(boot_end={v['boot_end']}, boot_ok={v['boot_ok']}, app_ok={v['app_ok']}, "
        f"bypass_ok={v['bypass_ok']}, ok={v['ok']})",
        f"  Ign thr:  {p['ign_bank_thresholds']} @{p['ign_bank_thresholds_offset']}",
        f"  Map sets: {', '.join(p['map_sets'])}",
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
            f"{m['name']:<26s}  {m['raw_range'][0]}..{m['raw_range'][1]} {m['z_unit']}"
        )
    return "\n".join(lines)
