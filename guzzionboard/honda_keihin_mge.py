"""Clean-room offline verifier, editor, and XDF exporter for Honda Keihin VFR1200F SC63 (``MGE``).

Covers all three 1 MiB Renesas SH7058 / SH-2 VFR1200F SC63 stock calibrations
pinned in ``guzzionboard/catalog/honda_keihin_corpus.json`` (no firmware images
are bundled; offline-only; ``hardware_tested = False``; ``flash_ready = False``):

* ``38770-MGE-701`` — ``MGEA30J\\0``, ECMID ``0100AA0601``, JP 2010–2011 (51 entries)
* ``38770-MGE-773`` — ``MGEA30H\\0``, ECMID ``0100AA0501``, NA/EU 2010–2011 (51 entries)
* ``38770-MGE-D41`` — ``MGHF503\\0``, ECMID ``4801011901``, DE 2013–2016 (51 entries)

Envelope and checksum contract (verified by SH-2 disassembly):

* Half-populated 1 MiB flash: active bytes occupy ``[0x00000, 0x80000)`` and the
  upper 512 KiB ``[0x80000, 0x100000)`` must be erased ``0xFF``.
* Bootloader ``[0x00000, 0x08000)`` is summed independently
  (``sum(bytes[0:0x8000]) & 0xFF == 0``; ``0x11F4`` on 701/773 with pad at
  ``0x412C``; ``0x127C`` on D41 with pad at ``0x5244``) and halts with
  ``0xC301`` if non-zero (hardcoded ``mov #0, r0`` — no bypass bit). Strictly
  read-only; repair is refused if non-zero.
* Application ``[0x08000, 0x100000)`` is summed independently
  (``sum(bytes[0x8000:]) & 0xFF == 0``; ``0x8C9C`` on 701/773, ``0x8D6C`` on
  D41) and halts with ``0xC300`` unless bypass bit 7 (``0x80``) is set at
  ``bypass_offset`` (``0x36B7B`` / ``0x36B53`` / ``0x3A55F``). Images with bit 7
  set are refused and the bypass byte is never exposed.
* Single-byte repair at ``0x7FFF8`` (layout ``half-tail-end-8-aaaa``) delegates
  to :func:`guzzionboard.ecu_image_checksums.repair_honda_keihin` only after
  confirming the bootloader sum, upper ``0xFF`` half, and bypass bit are clean.

Exclusions:

* Bootloader ``[0x00000, 0x08000)``, upper padding ``[0x80000, 0x100000)``,
  tail header/SW-ID/checksum, ECMID, checksum-bypass flag, and the three
  ignition bank-selector thresholds (verified read-only).
* Trailing ``u16be 0x0000`` sentinel terminators at ``+72`` of each
  ``etv_rpm_limit_*`` pair table (required by the ``0x1FEFE`` lookup loop).
* Unverified ``Unknown #2`` 20x8 table group (``0x36572``/``0x3654A``/``0x39F56``), ECGV exhaust-valve
  tables, emissions (PAIR/O2) or immobilizer switches, and unverified fan/code
  bytes.
"""
from __future__ import annotations

import hashlib
import math
import struct
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

from . import ecu_image_checksums as _cs

FLASH_SIZE = 0x100000
ACTIVE_END = 0x80000
BOOT_END = 0x8000
RESET_PC = 0x1000
RESET_SP = 0xFFFF1000

TAIL_HDR_OFFSET = 0x7FF50
TAIL_HDR = bytes.fromhex("00000000000001bd00ffffff")
SW_ID_OFFSET = 0x7FF5C
CHECKSUM_OFFSET = 0x7FFF8
TAIL_SUFFIX_OFFSET = 0x7FFF9
TAIL_SUFFIX = bytes.fromhex("ffffffaaaaaaaa")
CHECKSUM_LAYOUT = "half-tail-end-8-aaaa"
MIKRTH_MARKER = b"MIKRTH"
BYPASS_BIT_MASK = 0x80
BYPASS_MAGIC = b"\x46\xa5"

UPSTREAM_SOURCE = (
    "https://github.com/AlexKovalevich/HondaECU/tree/"
    "db0a6cb8e516aac2406a231380c93e258c722b7c (GPL-3.0; no binaries bundled; "
    "clean-room SH-2 disassembly)"
)

FUEL_STRIDE = 38 * 25 * 2  # 0x76C (1900 B)
IGN_STRIDE = 38 * 25       # 0x3B6 (950 B)
IGN_CEIL_STRIDE = 38       # 0x26 (38 B)
TBW_STRIDE = 18 * 29 * 2   # 0x414 (1044 B)
ETV_LIM_STRIDE = 18 * 4 + 2  # 0x4A (74 B: 18 (rpm, val) pairs + u16be 0x0000 terminator)
ETV_LIM_DATA_BYTES = 18 * 4  # 72 B (excludes trailing 0x0000 sentinel)

# Bounded edit limits
SCALE_PCT_MAX = 15.0
CELL_SMALL_ABS_MARGIN = 20
IGN_MAX_RAW = 0xFF
IGN_DELTA_MAX = 12
TBW_MAX_RAW = 16384
ETV_RPM_MIN = 1
ETV_RPM_MAX = 14000
ETV_RPM_DELTA_MAX = 2000

REV_LIMIT_MIN_RPM = 6000
REV_LIMIT_MAX_RPM = 12500
REV_LIMIT_MIN_HYST_RPM = 50
REV_LIMIT_DELTA_MAX_RPM = 1500
REV_IGN_OFFSET_MIN_RPM = 100
REV_IGN_OFFSET_MAX_RPM = 4000
REV_IGN_OFFSET_DELTA_MAX_RPM = 1000

SPEED_SCALE = 128.0
SPEED_LIMIT_MIN_RAW = 12800       # 100.0 km/h
SPEED_LIMIT_MAX_RAW = 40960       # 320.0 km/h
SPEED_LIMIT_MIN_HYST_RAW = 64     # 0.5 km/h (matches stock 31744 - 31680)
SPEED_LIMIT_DELTA_MAX_RAW = 10240  # 80.0 km/h

MAP_CATEGORIES = frozenset({
    "fuel_map",
    "fuel_tps",
    "ign",
    "ign_fallback",
    "ign_ceil",
    "tbw",
    "etv_rpm_limit",
})
SCALE_CATEGORIES = frozenset({"fuel_map", "fuel_tps", "tbw"})
OFFSET_CATEGORIES = frozenset({"ign", "ign_fallback", "ign_ceil"})
PAIR_CATEGORIES = frozenset({"rev_limit_pair", "speed_limit_pair"})
SCALAR_CATEGORIES = frozenset({"rev_limit_scalar", "rev_limit_offset", "speed_limit_scalar"})


class HondaKeihinMgeError(ValueError):
    """Raised when a Honda Keihin MGE image or edit specification is invalid."""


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
    note: str = ""

    @property
    def cells(self) -> int:
        return self.rows * self.cols

    @property
    def byte_size(self) -> int:
        return self.cells * self.elem_bytes


@dataclass(frozen=True)
class PtrTableSpec:
    label: str
    address: int
    expected: tuple[int, ...]


@dataclass(frozen=True)
class CalibrationProfile:
    ecu_id: str
    part_number: str
    sw_id: str
    sw_id_raw: bytes
    ecm_id: str
    ecm_id_raw: bytes
    ecm_id_suffix: bytes
    model: str
    years: str
    mcu: str
    region: str
    app_reset_pc: int
    mikrth_offset: int
    boot_loop_pc: int
    boot_pad_offset: int
    boot_halt_pc: int
    app_loop_pc: int
    app_bypass_pc: int
    bypass_offset: int
    ign_thresh_offset: int
    ign_thresh_expected: tuple[int, int, int]
    etv_lim_base: int
    axes: tuple[AxisSpec, ...]
    maps: tuple[MapSpec, ...]
    xrefs: tuple[tuple[int, int], ...]
    ptr_tables: tuple[PtrTableSpec, ...]
    reference_sha256: str
    reference_md5: str
    csum_loop_note: str

    @property
    def ecm_id_offset(self) -> int:
        return self.bypass_offset + 4

    @property
    def axis_by_name(self) -> dict[str, AxisSpec]:
        return {a.name: a for a in self.axes}

    @property
    def map_by_name(self) -> dict[str, MapSpec]:
        return {m.name: m for m in self.maps}


def _build_profile(
    *,
    ecu_id: str,
    part_number: str,
    sw_id: str,
    ecm_id: str,
    ecm_id_suffix_hex: str,
    model: str,
    years: str,
    region: str,
    app_reset_pc: int,
    mikrth_offset: int,
    boot_loop_pc: int,
    boot_pad_offset: int,
    boot_halt_pc: int,
    app_loop_pc: int,
    app_bypass_pc: int,
    bypass_offset: int,
    ign_thresh_offset: int,
    ign_thresh_expected: tuple[int, int, int],
    tps_25: int,
    map_25: int,
    rpm_38: int,
    tbw_rpm_18: int,
    tbw_aps_29: int,
    fuel_map: int,
    fuel_tps: int,
    ign_fb: int,
    ign_n: int,
    ign_b1: int,
    ign_b2: int,
    ign_b3: int,
    ign_b1_ptr: int,
    ign_b2_ptr: int,
    ign_b3_ptr: int,
    ign_ceil: int,
    ign_ceil_ptr: int,
    tbw_base: int,
    etv_lim_base: int,
    rev_fuel: int,
    rev_g1: int,
    rev_g2: int,
    rev_ign_off: int,
    spd_tgt: int,
    spd_en: int,
    xrefs: tuple[tuple[int, int], ...],
    reference_sha256: str,
    reference_md5: str,
    rev_note: str,
    spd_note: str,
) -> CalibrationProfile:
    axes = (
        AxisSpec("tps_25", tps_25, 25, 2, "raw"),
        AxisSpec("map_25", map_25, 25, 1, "raw"),
        AxisSpec("rpm_38", rpm_38, 38, 2, "RPM"),
        AxisSpec("tbw_rpm_18", tbw_rpm_18, 18, 2, "RPM"),
        AxisSpec("tbw_aps_29", tbw_aps_29, 29, 2, "raw"),
    )

    maps: list[MapSpec] = []
    # 1. Fuel MAP (4 x 38x25 u16be, X=map_25 u8, Y=rpm_38 u16be)
    for cyl in range(1, 5):
        maps.append(MapSpec(
            f"fuel_map_cyl{cyl}", "fuel_map", fuel_map + (cyl - 1) * FUEL_STRIDE,
            38, 25, 2, "map_25", "rpm_38", "raw",
            f"MAP-indexed base fuel table, cylinder {cyl} (X=u8 map_25, Y=rpm_38).",
        ))
    # 2. Fuel TPS (4 x 38x25 u16be, X=tps_25 u16be, Y=rpm_38 u16be)
    for cyl in range(1, 5):
        maps.append(MapSpec(
            f"fuel_tps_cyl{cyl}", "fuel_tps", fuel_tps + (cyl - 1) * FUEL_STRIDE,
            38, 25, 2, "tps_25", "rpm_38", "raw",
            f"TPS-indexed base fuel table, cylinder {cyl} (X=u16be tps_25, Y=rpm_38).",
        ))
    # 3. Ignition base (3 gear banks x 4 cyl = 12, 38x25 u8, X=tps_25 u16be, Y=rpm_38 u16be)
    t_hi, t_b3, t_b2 = ign_thresh_expected
    bank_defs = (
        ("bank1", ign_b1, f"gear < {t_b2} (1st gear when in-gear)"),
        ("bank2", ign_b2, f"{t_b2} <= gear < {t_b3} (2nd gear)"),
        (
            "bank3",
            ign_b3,
            f"gear >= {t_b3} (3rd–6th gear)"
            + (f" or temp byte > {t_hi}" if t_hi < 255 else ""),
        ),
    )
    for bname, bbase, bdesc in bank_defs:
        for cyl in range(1, 5):
            maps.append(MapSpec(
                f"ign_{bname}_cyl{cyl}", "ign", bbase + (cyl - 1) * IGN_STRIDE,
                38, 25, 1, "tps_25", "rpm_38", "raw",
                f"Base ignition advance {bname} ({bdesc}), cylinder {cyl} (u8, X=tps_25).",
            ))
    # 4. Ignition neutral (1 x 38x25 u8) & fallback 1D (1 x 38x1 u8)
    maps.append(MapSpec(
        "ign_neutral", "ign", ign_n, 38, 25, 1, "tps_25", "rpm_38", "raw",
        "Neutral/clutch-flag ignition advance table (38x25 u8, X=tps_25).",
    ))
    maps.append(MapSpec(
        "ign_fallback", "ign_fallback", ign_fb, 38, 1, 1, None, "rpm_38", "raw",
        "1D fallback ignition advance curve when gear==99 or sensor fault (38x1 u8).",
    ))
    # 5. Per-gear ignition advance ceiling (7 x 38x1 u8; min(ign_adv, curve) at runtime)
    for g in range(7):
        glabel = "neutral" if g == 0 else f"g{g}"
        maps.append(MapSpec(
            f"ign_ceil_{glabel}", "ign_ceil", ign_ceil + g * IGN_CEIL_STRIDE,
            38, 1, 1, None, "rpm_38", "raw",
            f"Per-gear ignition advance ceiling ({glabel}, slot {g} of 7; 38x1 u8).",
        ))
    # 6. TBW / ETV target maps (8 x 18x29 u16be; SH-2-verified selector roles)
    tbw_slots = (
        ("tbw_g1", 1, "TBW target map, 1st gear."),
        ("tbw_g2", 2, "TBW target map, 2nd gear."),
        ("tbw_g3", 3, "TBW target map, 3rd gear."),
        ("tbw_g4", 4, "TBW target map, 4th gear."),
        ("tbw_g5", 5, "TBW target map, 5th gear."),
        ("tbw_g6", 6, "TBW target map, 6th gear."),
        ("tbw_neutral", 7, "TBW target map, neutral (gear==0) or neutral/clutch flag active."),
        ("tbw_fallback", 0, "TBW target map, fallback/fault (gear==99, >6, or fault flag)."),
    )
    for tname, slot_idx, tnote in tbw_slots:
        maps.append(MapSpec(
            tname, "tbw", tbw_base + slot_idx * TBW_STRIDE,
            18, 29, 2, "tbw_aps_29", "tbw_rpm_18", "raw", tnote,
        ))
    # 7. Per-gear ETV/RPM ceiling pair tables (8 x 18x2 u16be; +72 u16be 0x0000 sentinel excluded)
    etv_slots = (
        ("etv_rpm_limit_neutral", 0, "neutral (gear==0)"),
        ("etv_rpm_limit_g1", 1, "1st gear"),
        ("etv_rpm_limit_g2", 2, "2nd gear"),
        ("etv_rpm_limit_g3", 3, "3rd gear"),
        ("etv_rpm_limit_g4", 4, "4th gear"),
        ("etv_rpm_limit_g5", 5, "5th gear"),
        ("etv_rpm_limit_g6", 6, "6th gear"),
        ("etv_rpm_limit_fallback", 7, "fallback/fault (gear > 6 or 99)"),
    )
    for ename, slot_idx, edesc in etv_slots:
        maps.append(MapSpec(
            ename, "etv_rpm_limit", etv_lim_base + slot_idx * ETV_LIM_STRIDE,
            18, 2, 2, None, None, "raw",
            f"18 descending (rpm, limit_raw) pairs for {edesc}; trailing 0x0000 sentinel preserved.",
        ))
    # 8. Rev limiters (1 hysteresis pair + 2 scalar guards + 1 ign-cut offset)
    maps.extend((
        MapSpec(
            "rev_limit_fuel", "rev_limit_pair", rev_fuel, 1, 2, 2, None, None, "RPM",
            f"Main fuel-cut rev limiter (resume, cut) hysteresis pair ({rev_note}).",
        ),
        MapSpec(
            "rev_limit_guard_1", "rev_limit_scalar", rev_g1, 1, 1, 2, None, None, "RPM",
            f"Companion rev-limiter scalar guard 1 ({rev_note}).",
        ),
        MapSpec(
            "rev_limit_guard_2", "rev_limit_scalar", rev_g2, 1, 1, 2, None, None, "RPM",
            f"Companion rev-limiter scalar guard 2 ({rev_note}).",
        ),
        MapSpec(
            "rev_limit_ign_offset", "rev_limit_offset", rev_ign_off, 1, 1, 2, None, None, "RPM",
            "Offset added to rev_limit_fuel (resume, cut) for secondary ignition-cut (stock 2000).",
        ),
    ))
    # 9. Speed limiter (1 PID target scalar + 1 enable/disable hysteresis pair; raw = km/h * 128)
    maps.extend((
        MapSpec(
            "speed_limit_target", "speed_limit_scalar", spd_tgt, 1, 1, 2, None, None,
            "raw (1/128 km/h)",
            f"Vehicle speed limiter target (raw / 128 = km/h; {spd_note}).",
        ),
        MapSpec(
            "speed_limit_enable", "speed_limit_pair", spd_en, 1, 2, 2, None, None,
            "raw (1/128 km/h)",
            f"Vehicle speed limiter (disable, enable) hysteresis pair ({spd_note}).",
        ),
    ))

    ptr_tables = (
        PtrTableSpec("ign_b1", ign_b1_ptr, tuple(ign_b1 + i * IGN_STRIDE for i in range(4))),
        PtrTableSpec("ign_b2", ign_b2_ptr, tuple(ign_b2 + i * IGN_STRIDE for i in range(4))),
        PtrTableSpec("ign_b3", ign_b3_ptr, tuple(ign_b3 + i * IGN_STRIDE for i in range(4))),
        PtrTableSpec("ign_ceil", ign_ceil_ptr, tuple(ign_ceil + i * IGN_CEIL_STRIDE for i in range(7))),
    )
    sw_raw = (sw_id + "\x00").encode("ascii")
    assert len(sw_raw) == 8
    ecm_raw = bytes.fromhex(ecm_id)
    assert len(ecm_raw) == 5
    csum_note = (
        f"Boot sum [0x0,0x8000) @0x{boot_loop_pc:04X} (pad @0x{boot_pad_offset:04X}, "
        f"halt 0xC301 -> 0x{boot_halt_pc:04X}, no bypass); app sum [0x8000,0x100000) "
        f"@0x{app_loop_pc:04X} (bypass bit 7 @0x{bypass_offset:05X}, halt 0xC300); "
        "single-byte repair @0x7FFF8 (half-tail-end-8-aaaa)."
    )
    return CalibrationProfile(
        ecu_id=ecu_id,
        part_number=part_number,
        sw_id=sw_id,
        sw_id_raw=sw_raw,
        ecm_id=ecm_id,
        ecm_id_raw=ecm_raw,
        ecm_id_suffix=bytes.fromhex(ecm_id_suffix_hex),
        model=model,
        years=years,
        mcu="Renesas SH7058 / SH-2 (1 MiB, half-populated 512 KiB)",
        region=region,
        app_reset_pc=app_reset_pc,
        mikrth_offset=mikrth_offset,
        boot_loop_pc=boot_loop_pc,
        boot_pad_offset=boot_pad_offset,
        boot_halt_pc=boot_halt_pc,
        app_loop_pc=app_loop_pc,
        app_bypass_pc=app_bypass_pc,
        bypass_offset=bypass_offset,
        ign_thresh_offset=ign_thresh_offset,
        ign_thresh_expected=ign_thresh_expected,
        etv_lim_base=etv_lim_base,
        axes=axes,
        maps=tuple(maps),
        xrefs=xrefs,
        ptr_tables=ptr_tables,
        reference_sha256=reference_sha256,
        reference_md5=reference_md5,
        csum_loop_note=csum_note,
    )


PROFILES: dict[str, CalibrationProfile] = {
    "38770-MGE-701": _build_profile(
        ecu_id="38770-MGE-701",
        part_number="38770-MGE-701",
        sw_id="MGEA30J",
        ecm_id="0100AA0601",
        ecm_id_suffix_hex="0020202020",
        model="Honda VFR1200F SC63",
        years="2010-2011",
        region="JP",
        app_reset_pc=0x8AE0,
        mikrth_offset=0x36AC4,
        boot_loop_pc=0x11F4,
        boot_pad_offset=0x412C,
        boot_halt_pc=0x136C,
        app_loop_pc=0x8C9C,
        app_bypass_pc=0x8DC0,
        bypass_offset=0x36B7B,
        ign_thresh_offset=0x32270,
        ign_thresh_expected=(1, 3, 2),
        tps_25=0x2D998,
        map_25=0x2D9CA,
        rpm_38=0x2D9E4,
        tbw_rpm_18=0x37326,
        tbw_aps_29=0x3734A,
        fuel_map=0x2DA30,
        fuel_tps=0x2F7E0,
        ign_fb=0x32273,
        ign_n=0x32299,
        ign_b1=0x3264F,
        ign_b2=0x33527,
        ign_b3=0x343FF,
        ign_b1_ptr=0x2CC00,
        ign_b2_ptr=0x2CC10,
        ign_b3_ptr=0x2CC20,
        ign_ceil=0x3544A,
        ign_ceil_ptr=0x2CC30,
        tbw_base=0x37384,
        etv_lim_base=0x318A8,
        rev_fuel=0x32168,
        rev_g1=0x3189C,
        rev_g2=0x3189E,
        rev_ign_off=0x35570,
        spd_tgt=0x39490,
        spd_en=0x39494,
        xrefs=(
            (0x0BC76, 0x2D998), (0x0BC92, 0x2D9CA), (0x0BC5A, 0x2D9E4),
            (0x2A5DC, 0x37326), (0x2A5F4, 0x3734A),
            (0x0BBCC, 0x2DA30), (0x0BB58, 0x2F7E0),
            (0x105DC, 0x32270), (0x10656, 0x32273), (0x105CA, 0x32299),
            (0x10622, 0x2CC00), (0x1060C, 0x2CC10), (0x10640, 0x2CC20),
            (0x11510, 0x2CC30),
            (0x2A688, 0x37384), (0x2A64A, 0x37798), (0x2A682, 0x39010),
            (0x0D0A6, 0x318A8), (0x0D0D0, 0x31AAE),
            (0x0F8F2, 0x32168), (0x0D42C, 0x3189C), (0x0D8EC, 0x3189E), (0x116CE, 0x35570),
            (0x2AA78, 0x39490), (0x2A904, 0x39494), (0x2A906, 0x39496),
        ),
        reference_sha256="71703c16a73b3297edaee02ebc8c7440736d059c72d85246f87ea9caf1ec7dd1",
        reference_md5="79a5f0a99def25ef864df3369bab942f",
        rev_note="stock JP 9400/9500 RPM",
        spd_note="stock JP target 23424 = 183.0 km/h, hyst 22784/22912 = 178.0/179.0 km/h",
    ),
    "38770-MGE-773": _build_profile(
        ecu_id="38770-MGE-773",
        part_number="38770-MGE-773",
        sw_id="MGEA30H",
        ecm_id="0100AA0501",
        ecm_id_suffix_hex="0020202020",
        model="Honda VFR1200F SC63",
        years="2010-2011",
        region="NA/EU",
        app_reset_pc=0x8AE0,
        mikrth_offset=0x36A9C,
        boot_loop_pc=0x11F4,
        boot_pad_offset=0x412C,
        boot_halt_pc=0x136C,
        app_loop_pc=0x8C9C,
        app_bypass_pc=0x8DC0,
        bypass_offset=0x36B53,
        ign_thresh_offset=0x32248,
        ign_thresh_expected=(1, 3, 2),
        tps_25=0x2D988,
        map_25=0x2D9BA,
        rpm_38=0x2D9D4,
        tbw_rpm_18=0x372FE,
        tbw_aps_29=0x37322,
        fuel_map=0x2DA20,
        fuel_tps=0x2F7D0,
        ign_fb=0x3224B,
        ign_n=0x32271,
        ign_b1=0x32627,
        ign_b2=0x334FF,
        ign_b3=0x343D7,
        ign_b1_ptr=0x2CBF0,
        ign_b2_ptr=0x2CC00,
        ign_b3_ptr=0x2CC10,
        ign_ceil=0x35422,
        ign_ceil_ptr=0x2CC20,
        tbw_base=0x3735C,
        etv_lim_base=0x31898,
        rev_fuel=0x32140,
        rev_g1=0x3188C,
        rev_g2=0x3188E,
        rev_ign_off=0x35548,
        spd_tgt=0x39468,
        spd_en=0x3946C,
        xrefs=(
            (0x0BC76, 0x2D988), (0x0BC92, 0x2D9BA), (0x0BC5A, 0x2D9D4),
            (0x2A5CC, 0x372FE), (0x2A5E4, 0x37322),
            (0x0BBCC, 0x2DA20), (0x0BB58, 0x2F7D0),
            (0x105CC, 0x32248), (0x10646, 0x3224B), (0x105BA, 0x32271),
            (0x10612, 0x2CBF0), (0x105FC, 0x2CC00), (0x10630, 0x2CC10),
            (0x11500, 0x2CC20),
            (0x2A678, 0x3735C), (0x2A63A, 0x37770), (0x2A672, 0x38FE8),
            (0x0D0A6, 0x31898), (0x0D0D0, 0x31A9E),
            (0x0F8E2, 0x32140), (0x0D42C, 0x3188C), (0x0D8EC, 0x3188E), (0x116BE, 0x35548),
            (0x2AA68, 0x39468), (0x2A8F4, 0x3946C), (0x2A8F6, 0x3946E),
        ),
        reference_sha256="a584b2eb07a59adfafe2de1e132bb8aeae2cf52a48c938f92fcb4d8547eeccf9",
        reference_md5="f48a0b619ff0761e47fe616cd69e0571",
        rev_note="stock NA/EU 10600/10700 RPM",
        spd_note="stock NA/EU target 32384 = 253.0 km/h, hyst 31680/31744 = 247.5/248.0 km/h",
    ),
    "38770-MGE-D41": _build_profile(
        ecu_id="38770-MGE-D41",
        part_number="38770-MGE-D41",
        sw_id="MGHF503",
        ecm_id="4801011901",
        ecm_id_suffix_hex="0100202020",
        model="Honda VFR1200F SC63",
        years="2013-2016",
        region="DE/EU",
        app_reset_pc=0x8BB0,
        mikrth_offset=0x3A4A8,
        boot_loop_pc=0x127C,
        boot_pad_offset=0x5244,
        boot_halt_pc=0x13F4,
        app_loop_pc=0x8D6C,
        app_bypass_pc=0x8E90,
        bypass_offset=0x3A55F,
        ign_thresh_offset=0x35568,
        ign_thresh_expected=(255, 3, 2),
        tps_25=0x30BD0,
        map_25=0x30C02,
        rpm_38=0x30C1C,
        tbw_rpm_18=0x3AD86,
        tbw_aps_29=0x3ADAA,
        fuel_map=0x30C68,
        fuel_tps=0x32A18,
        ign_fb=0x3556B,
        ign_n=0x35591,
        ign_b1=0x35947,
        ign_b2=0x3681F,
        ign_b3=0x376F7,
        ign_b1_ptr=0x2FDB4,
        ign_b2_ptr=0x2FDC4,
        ign_b3_ptr=0x2FDD4,
        ign_ceil=0x38726,
        ign_ceil_ptr=0x2FDE4,
        tbw_base=0x3ADE4,
        etv_lim_base=0x34A8A,
        rev_fuel=0x35310,
        rev_g1=0x34A80,
        rev_g2=0x34A82,
        rev_ign_off=0x3884C,
        spd_tgt=0x3CEF0,
        spd_en=0x3CEF4,
        xrefs=(
            (0x0BDB2, 0x30BD0), (0x0BDD6, 0x30C02), (0x0BD96, 0x30C1C),
            (0x2C088, 0x3AD86), (0x2C0A0, 0x3ADAA),
            (0x0BCFE, 0x30C68), (0x0BC88, 0x32A18),
            (0x104FC, 0x35568), (0x10576, 0x3556B), (0x104EA, 0x35591),
            (0x10542, 0x2FDB4), (0x1052C, 0x2FDC4), (0x10560, 0x2FDD4),
            (0x11354, 0x2FDE4),
            (0x2C134, 0x3ADE4), (0x2C0F6, 0x3B1F8), (0x2C12E, 0x3CA70),
            (0x0D10E, 0x34A8A), (0x0D138, 0x34C90),
            (0x0F26E, 0x35310), (0x0D494, 0x34A80), (0x0D954, 0x34A82), (0x11512, 0x3884C),
            (0x2C4F0, 0x3CEF0), (0x2C37C, 0x3CEF4), (0x2C37E, 0x3CEF6),
        ),
        reference_sha256="f01c2e102094a6ffe3b79e6660aeac89eb2ff8ebd3219f911173e22fe7f6de80",
        reference_md5="39aa776cfad383ed4b67fa2ef0ceebf9",
        rev_note="stock DE/EU 10600/10700 RPM",
        spd_note="stock DE/EU target 32384 = 253.0 km/h, hyst 31680/31744 = 247.5/248.0 km/h",
    ),
}

_BY_SW_ID: dict[bytes, CalibrationProfile] = {p.sw_id_raw: p for p in PROFILES.values()}
_FF_HALF = b"\xff" * (FLASH_SIZE - ACTIVE_END)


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
            "checksum_offset": f"0x{self.checksum_offset:05X}"
            if self.checksum_offset is not None
            else None,
            "checksum_layout": self.checksum_layout,
            "stored_checksum": f"0x{self.stored_checksum:02X}"
            if self.stored_checksum is not None
            else None,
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
            "part_number": self.part_number,
            "sw_id": self.sw_id,
            "ecm_id": self.ecm_id,
            "model": self.model,
            "source_sha256": self.source_sha256,
            "output_sha256": self.output_sha256,
            "checksum_offset": f"0x{self.checksum_offset:05X}",
            "checksum_layout": CHECKSUM_LAYOUT,
            "checksum_before": f"0x{self.checksum_before:02X}",
            "checksum_after": f"0x{self.checksum_after:02X}",
            "changed_cells": self.changed_cells,
            "changed_bytes": self.changed_bytes,
            "byte_identical_to_source": self.byte_identical_to_source,
            "applied_edits": list(self.applied_edits),
            "flash_ready": False,
            "hardware_tested": False,
        }


def _check_movl_xref(data: bytes, pc: int, target: int) -> bool:
    if pc < 0 or pc + 2 > ACTIVE_END or (pc & 1):
        return False
    if (data[pc] & 0xF0) != 0xD0:
        return False
    lit = ((pc + 4) & ~3) + data[pc + 1] * 4
    if lit + 4 > ACTIVE_END:
        return False
    return struct.unpack_from(">I", data, lit)[0] == target


def _fail_early(
    size: int,
    sha256: str,
    msg: str,
    *,
    sw_id: str | None = None,
    stored: int | None = None,
) -> VerificationReport:
    return VerificationReport(
        ok=False, layout_ok=False, checksum_ok=False, boot_ok=False,
        app_ok=False, bypass_ok=False, repairable=False, editable=False,
        size=size, sha256=sha256, ecu_id=None, sw_id=sw_id, ecm_id=None,
        checksum_offset=CHECKSUM_OFFSET if stored is not None else None,
        checksum_layout=None, stored_checksum=stored, boot_sum=None, app_sum=None,
        profile=None, errors=(msg,), blocked_reason=msg,
    )


def verify_image(raw: bytes | bytearray | memoryview) -> VerificationReport:
    """Verify a 1 MiB half-populated Honda Keihin VFR1200F SC63 (MGE) image."""
    data = bytes(raw)
    size = len(data)
    sha256 = hashlib.sha256(data).hexdigest()

    if size != FLASH_SIZE:
        return _fail_early(
            size, sha256, f"expected {FLASH_SIZE} bytes (1 MiB), got {size}"
        )

    stored = data[CHECKSUM_OFFSET]
    if data[TAIL_HDR_OFFSET : TAIL_HDR_OFFSET + len(TAIL_HDR)] != TAIL_HDR:
        return _fail_early(size, sha256, "missing MGE tail header at 0x7FF50", stored=stored)
    if data[TAIL_SUFFIX_OFFSET : TAIL_SUFFIX_OFFSET + len(TAIL_SUFFIX)] != TAIL_SUFFIX:
        return _fail_early(
            size, sha256, "missing FFFFFFAAAAAAAA tail suffix at 0x7FFF9", stored=stored
        )

    sw_raw = data[SW_ID_OFFSET : SW_ID_OFFSET + 8]
    sw_text = sw_raw.rstrip(b"\x00").decode("ascii", errors="replace")
    prof = _BY_SW_ID.get(sw_raw)
    if prof is None:
        return _fail_early(
            size, sha256, f"unsupported MGE SW ID {sw_raw!r} at 0x7FF5C",
            sw_id=sw_text, stored=stored,
        )

    errors: list[str] = []

    # 1. Upper 512 KiB must be erased 0xFF
    if data[ACTIVE_END:] != _FF_HALF:
        errors.append("upper 512 KiB [0x80000, 0x100000) is not erased 0xFF")

    # 2. Reset vectors & MIKRTH marker
    vecs = struct.unpack_from(">4I", data, 0)
    expected_vecs = (RESET_PC, RESET_SP, prof.app_reset_pc, RESET_SP)
    if vecs != expected_vecs:
        errors.append(
            f"reset vectors {[hex(v) for v in vecs]} != {[hex(v) for v in expected_vecs]}"
        )
    if data[prof.mikrth_offset : prof.mikrth_offset + 6] != MIKRTH_MARKER:
        errors.append(f"missing MIKRTH marker at 0x{prof.mikrth_offset:05X}")

    # 3. Bypass magic, ECMID, and 5-byte ECMID suffix
    if data[prof.bypass_offset + 2 : prof.bypass_offset + 4] != BYPASS_MAGIC:
        errors.append(f"missing 0x46A5 header magic at 0x{prof.bypass_offset + 2:05X}")
    ecm_got = data[prof.ecm_id_offset : prof.ecm_id_offset + 5]
    if ecm_got != prof.ecm_id_raw:
        errors.append(
            f"ECMID {ecm_got.hex().upper()} at 0x{prof.ecm_id_offset:05X} != {prof.ecm_id}"
        )
    sfx_off = prof.ecm_id_offset + 5
    if data[sfx_off : sfx_off + 5] != prof.ecm_id_suffix:
        errors.append(f"unexpected ECMID suffix at 0x{sfx_off:05X}")

    # 4. Boot and app checksum loop literals & bypass mov.l
    if struct.unpack_from(">2I", data, prof.boot_loop_pc + 0x110) != (0, BOOT_END):
        errors.append(f"boot checksum loop bounds mismatch near 0x{prof.boot_loop_pc:04X}")
    if struct.unpack_from(">I", data, prof.boot_loop_pc + 0x138)[0] != 0xC301:
        errors.append(f"boot checksum fault literal 0xC301 missing near 0x{prof.boot_loop_pc:04X}")
    if struct.unpack_from(">2I", data, prof.app_loop_pc + 0x110) != (BOOT_END, FLASH_SIZE):
        errors.append(f"app checksum loop bounds mismatch near 0x{prof.app_loop_pc:04X}")
    if struct.unpack_from(">I", data, prof.app_loop_pc + 0x148)[0] != 0xC300:
        errors.append(f"app checksum fault literal 0xC300 missing near 0x{prof.app_loop_pc:04X}")
    if not _check_movl_xref(data, prof.app_bypass_pc, prof.bypass_offset):
        errors.append(
            f"app checksum bypass xref mismatch at 0x{prof.app_bypass_pc:04X} -> "
            f"0x{prof.bypass_offset:05X}"
        )

    # 5. SH-2 mov.l xrefs and ROM pointer tables
    for pc, target in prof.xrefs:
        if not _check_movl_xref(data, pc, target):
            errors.append(f"SH-2 mov.l xref mismatch at 0x{pc:05X} -> 0x{target:05X}")
    for pt in prof.ptr_tables:
        got = struct.unpack_from(f">{len(pt.expected)}I", data, pt.address)
        if got != pt.expected:
            errors.append(f"pointer table {pt.label!r} mismatch at 0x{pt.address:05X}")

    # 6. Ignition bank-selector thresholds (read-only)
    got_thr = tuple(data[prof.ign_thresh_offset : prof.ign_thresh_offset + 3])
    if got_thr != prof.ign_thresh_expected:
        errors.append(
            f"ign bank thresholds {list(got_thr)} at 0x{prof.ign_thresh_offset:05X} "
            f"!= {list(prof.ign_thresh_expected)}"
        )

    # 7. Five strictly increasing axes (+ zero pad byte after u8 map_25)
    for ax in prof.axes:
        vals = _read_axis(data, ax)
        if not all(vals[i] < vals[i + 1] for i in range(ax.count - 1)):
            errors.append(f"axis {ax.name!r} at 0x{ax.address:05X} is not strictly increasing")
        if ax.name == "map_25" and data[ax.address + ax.count] != 0:
            errors.append(f"non-zero pad byte after map_25 at 0x{ax.address + ax.count:05X}")

    # 8. Eight ETV/RPM pair tables: strictly descending positive RPMs + 0x0000 sentinel
    for slot_idx in range(8):
        off = prof.etv_lim_base + slot_idx * ETV_LIM_STRIDE
        rpms = struct.unpack_from(">36H", data, off)[::2]
        if not all(rpms[j] > rpms[j + 1] > 0 for j in range(17)):
            errors.append(
                f"etv_rpm_limit slot {slot_idx} at 0x{off:05X} RPM column is not "
                "strictly descending and positive"
            )
        term = struct.unpack_from(">H", data, off + ETV_LIM_DATA_BYTES)[0]
        if term != 0:
            errors.append(
                f"etv_rpm_limit slot {slot_idx} missing 0x0000 sentinel at "
                f"0x{off + ETV_LIM_DATA_BYTES:05X} (got 0x{term:04X})"
            )

    layout_ok = not errors

    # 9. Bypass bit 7 & independent boot/app checksums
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
    blocked_reason = "; ".join(errors) if errors else None

    return VerificationReport(
        ok=ok, layout_ok=layout_ok, checksum_ok=checksum_ok, boot_ok=boot_ok,
        app_ok=app_ok, bypass_ok=bypass_ok, repairable=repairable, editable=ok,
        size=size, sha256=sha256, ecu_id=prof.ecu_id, sw_id=prof.sw_id,
        ecm_id=prof.ecm_id, checksum_offset=CHECKSUM_OFFSET,
        checksum_layout=cs_layout or CHECKSUM_LAYOUT,
        stored_checksum=stored, boot_sum=boot_sum, app_sum=app_sum,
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
    if spec.category == "rev_limit_pair":
        entry["resume_raw"] = vals[0]
        entry["cut_raw"] = vals[1]
    elif spec.category == "speed_limit_pair":
        entry["disable_raw"] = vals[0]
        entry["enable_raw"] = vals[1]
        entry["disable_kmh"] = round(vals[0] / SPEED_SCALE, 4)
        entry["enable_kmh"] = round(vals[1] / SPEED_SCALE, 4)
    elif spec.category == "speed_limit_scalar":
        entry["value_raw"] = vals[0]
        entry["value_kmh"] = round(vals[0] / SPEED_SCALE, 4)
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
    """Read-only inspection of a verified Honda Keihin MGE 1 MiB image."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaKeihinMgeError(rep.blocked_reason or "cannot inspect unverified MGE image")
    prof = rep.profile
    if map_name is not None and map_name not in prof.map_by_name:
        raise HondaKeihinMgeError(f"unknown map {map_name!r} for {prof.ecu_id}")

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
            "model": prof.model,
            "years": prof.years,
            "mcu": prof.mcu,
            "region": prof.region,
            "mikrth_offset": f"0x{prof.mikrth_offset:05X}",
            "bypass_offset": f"0x{prof.bypass_offset:05X}",
            "ign_bank_thresholds_offset": f"0x{prof.ign_thresh_offset:05X}",
            "ign_bank_thresholds": list(prof.ign_thresh_expected),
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
        raise HondaKeihinMgeError(f"{label} must be an integer")
    return val


def _require_num(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise HondaKeihinMgeError(f"{label} must be a finite number")
    return float(val)


def _round_half_away(x: float) -> int:
    return int(math.floor(x + 0.5)) if x >= 0 else -int(math.floor(-x + 0.5))


def _max_raw_for(spec: MapSpec) -> int:
    if spec.category in OFFSET_CATEGORIES:
        return IGN_MAX_RAW
    if spec.category in ("tbw", "etv_rpm_limit"):
        return TBW_MAX_RAW
    return 0xFF if spec.elem_bytes == 1 else 0xFFFF


def apply_edits(
    raw: bytes | bytearray | memoryview,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    allow_checksum_repair: bool = False,
) -> BuildResult:
    """Apply bounded calibration edits and update the single checksum byte at ``0x7FFF8``."""
    if not isinstance(edits, list):
        raise HondaKeihinMgeError("edits must be a JSON list")
    data = bytes(raw)
    src_sha = hashlib.sha256(data).hexdigest()
    if expected_source_sha256 is not None:
        if not isinstance(expected_source_sha256, str) or src_sha != expected_source_sha256.strip():
            raise HondaKeihinMgeError(
                f"source SHA-256 mismatch: expected {expected_source_sha256!r}, got {src_sha}"
            )

    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok or not rep.repairable:
        raise HondaKeihinMgeError(rep.blocked_reason or "image cannot be verified or edited")
    if not rep.checksum_ok and not allow_checksum_repair:
        raise HondaKeihinMgeError(
            "source checksum is invalid; pass allow_checksum_repair=true to repair it"
        )

    prof = rep.profile
    by_name = prof.map_by_name
    out = bytearray(data)
    touched: set[int] = set()
    touched_etv_maps: set[str] = set()
    changed_cells = 0
    applied: list[dict[str, Any]] = []

    def _claim(off: int, length: int, label: str) -> None:
        if off < BOOT_END or off + length > CHECKSUM_OFFSET:
            raise HondaKeihinMgeError(
                f"refusing to write outside editable app region at 0x{off:05X}"
            )
        if off <= prof.bypass_offset < off + length:
            raise HondaKeihinMgeError("refusing to touch checksum bypass flag byte")
        span = set(range(off, off + length))
        if span & touched:
            raise HondaKeihinMgeError(f"overlapping edit touching {label} at 0x{off:05X}")
        touched.update(span)

    for idx, ed in enumerate(edits):
        if not isinstance(ed, dict):
            raise HondaKeihinMgeError(f"edit[{idx}] must be a JSON object")
        kind = ed.get("kind")
        mname = ed.get("map")
        if not isinstance(mname, str) or mname not in by_name:
            raise HondaKeihinMgeError(f"edit[{idx}] unknown map {mname!r} for {prof.ecu_id}")
        spec = by_name[mname]

        if kind == "cell":
            extra = set(ed) - {"kind", "map", "row", "col", "raw"}
            if extra:
                raise HondaKeihinMgeError(f"edit[{idx}] unknown cell fields: {sorted(extra)}")
            if spec.category not in MAP_CATEGORIES:
                raise HondaKeihinMgeError(
                    f"edit[{idx}] use rev_limit/speed_limit/scalar kind for {spec.category!r}"
                )
            row = _require_int(ed.get("row"), f"edit[{idx}].row")
            col = _require_int(ed.get("col"), f"edit[{idx}].col")
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            if not (0 <= row < spec.rows and 0 <= col < spec.cols):
                raise HondaKeihinMgeError(
                    f"edit[{idx}] ({row},{col}) outside {spec.rows}x{spec.cols}"
                )
            off = spec.z_address + (row * spec.cols + col) * spec.elem_bytes
            old_raw = _read_elem(out, off, spec.elem_bytes)

            if spec.category == "etv_rpm_limit" and col == 0:
                if not (ETV_RPM_MIN <= new_raw <= ETV_RPM_MAX):
                    raise HondaKeihinMgeError(
                        f"edit[{idx}].raw {new_raw} outside {ETV_RPM_MIN}..{ETV_RPM_MAX} RPM"
                    )
                if abs(new_raw - old_raw) > ETV_RPM_DELTA_MAX:
                    raise HondaKeihinMgeError(
                        f"edit[{idx}] RPM step {new_raw - old_raw:+d} exceeds "
                        f"+-{ETV_RPM_DELTA_MAX} RPM"
                    )
                touched_etv_maps.add(spec.name)
            elif spec.category in OFFSET_CATEGORIES:
                if not (0 <= new_raw <= IGN_MAX_RAW):
                    raise HondaKeihinMgeError(f"edit[{idx}].raw {new_raw} outside 0..{IGN_MAX_RAW}")
                if abs(new_raw - old_raw) > IGN_DELTA_MAX:
                    raise HondaKeihinMgeError(
                        f"edit[{idx}] ignition delta {new_raw - old_raw:+d} exceeds "
                        f"+-{IGN_DELTA_MAX}"
                    )
            else:
                hi = _max_raw_for(spec)
                if not (0 <= new_raw <= hi):
                    raise HondaKeihinMgeError(f"edit[{idx}].raw {new_raw} outside 0..{hi}")
                margin = max(
                    int(math.ceil(abs(old_raw) * SCALE_PCT_MAX / 100.0)),
                    CELL_SMALL_ABS_MARGIN,
                )
                if abs(new_raw - old_raw) > margin:
                    raise HondaKeihinMgeError(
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
                raise HondaKeihinMgeError(f"edit[{idx}] unknown scale fields: {sorted(extra)}")
            if spec.category not in SCALE_CATEGORIES:
                raise HondaKeihinMgeError(
                    f"edit[{idx}] kind='scale' is not allowed on {spec.category!r} maps"
                )
            pct = _require_num(ed.get("pct"), f"edit[{idx}].pct")
            if not (-SCALE_PCT_MAX <= pct <= SCALE_PCT_MAX):
                raise HondaKeihinMgeError(f"edit[{idx}].pct {pct} outside +-{SCALE_PCT_MAX:.0f}%")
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
                raise HondaKeihinMgeError(f"edit[{idx}] unknown offset fields: {sorted(extra)}")
            if spec.category not in OFFSET_CATEGORIES:
                raise HondaKeihinMgeError(
                    f"edit[{idx}] kind='offset' is allowed on ignition maps only"
                )
            delta = _require_int(ed.get("delta_raw"), f"edit[{idx}].delta_raw")
            if not (-IGN_DELTA_MAX <= delta <= IGN_DELTA_MAX):
                raise HondaKeihinMgeError(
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
                raise HondaKeihinMgeError(f"edit[{idx}] unknown rev_limit fields: {sorted(extra)}")
            if spec.category != "rev_limit_pair":
                raise HondaKeihinMgeError(
                    f"edit[{idx}] kind='rev_limit' requires rev_limit_pair, got {spec.name!r}"
                )
            resume = _require_int(ed.get("resume_rpm"), f"edit[{idx}].resume_rpm")
            cut = _require_int(ed.get("cut_rpm"), f"edit[{idx}].cut_rpm")
            if not (REV_LIMIT_MIN_RPM <= resume <= REV_LIMIT_MAX_RPM):
                raise HondaKeihinMgeError(
                    f"edit[{idx}].resume_rpm {resume} outside "
                    f"{REV_LIMIT_MIN_RPM}..{REV_LIMIT_MAX_RPM}"
                )
            if not (REV_LIMIT_MIN_RPM <= cut <= REV_LIMIT_MAX_RPM):
                raise HondaKeihinMgeError(
                    f"edit[{idx}].cut_rpm {cut} outside {REV_LIMIT_MIN_RPM}..{REV_LIMIT_MAX_RPM}"
                )
            if cut - resume < REV_LIMIT_MIN_HYST_RPM:
                raise HondaKeihinMgeError(
                    f"edit[{idx}] cut_rpm - resume_rpm must be >= {REV_LIMIT_MIN_HYST_RPM}"
                )
            old_res, old_cut = struct.unpack_from(">HH", out, spec.z_address)
            if (
                abs(resume - old_res) > REV_LIMIT_DELTA_MAX_RPM
                or abs(cut - old_cut) > REV_LIMIT_DELTA_MAX_RPM
            ):
                raise HondaKeihinMgeError(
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

        elif kind == "speed_limit":
            extra = set(ed) - {"kind", "map", "disable_raw", "enable_raw"}
            if extra:
                raise HondaKeihinMgeError(
                    f"edit[{idx}] unknown speed_limit fields: {sorted(extra)}"
                )
            if spec.category != "speed_limit_pair":
                raise HondaKeihinMgeError(
                    f"edit[{idx}] kind='speed_limit' requires speed_limit_pair, got {spec.name!r}"
                )
            dis = _require_int(ed.get("disable_raw"), f"edit[{idx}].disable_raw")
            en = _require_int(ed.get("enable_raw"), f"edit[{idx}].enable_raw")
            if not (SPEED_LIMIT_MIN_RAW <= dis <= SPEED_LIMIT_MAX_RAW):
                raise HondaKeihinMgeError(
                    f"edit[{idx}].disable_raw {dis} outside "
                    f"{SPEED_LIMIT_MIN_RAW}..{SPEED_LIMIT_MAX_RAW}"
                )
            if not (SPEED_LIMIT_MIN_RAW <= en <= SPEED_LIMIT_MAX_RAW):
                raise HondaKeihinMgeError(
                    f"edit[{idx}].enable_raw {en} outside "
                    f"{SPEED_LIMIT_MIN_RAW}..{SPEED_LIMIT_MAX_RAW}"
                )
            if en - dis < SPEED_LIMIT_MIN_HYST_RAW:
                raise HondaKeihinMgeError(
                    f"edit[{idx}] enable_raw - disable_raw must be >= {SPEED_LIMIT_MIN_HYST_RAW}"
                )
            old_dis, old_en = struct.unpack_from(">HH", out, spec.z_address)
            if (
                abs(dis - old_dis) > SPEED_LIMIT_DELTA_MAX_RAW
                or abs(en - old_en) > SPEED_LIMIT_DELTA_MAX_RAW
            ):
                raise HondaKeihinMgeError(
                    f"edit[{idx}] speed-limit step exceeds +-{SPEED_LIMIT_DELTA_MAX_RAW} "
                    f"(current {old_dis}/{old_en})"
                )
            _claim(spec.z_address, 4, spec.name)
            if dis != old_dis:
                struct.pack_into(">H", out, spec.z_address, dis)
                changed_cells += 1
            if en != old_en:
                struct.pack_into(">H", out, spec.z_address + 2, en)
                changed_cells += 1
            applied.append({
                "kind": "speed_limit", "map": spec.name,
                "before": [old_dis, old_en], "after": [dis, en],
            })

        elif kind == "scalar":
            extra = set(ed) - {"kind", "map", "raw"}
            if extra:
                raise HondaKeihinMgeError(f"edit[{idx}] unknown scalar fields: {sorted(extra)}")
            if spec.category not in SCALAR_CATEGORIES:
                raise HondaKeihinMgeError(
                    f"edit[{idx}] kind='scalar' is only for scalar rev/speed entries"
                )
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            old_raw = struct.unpack_from(">H", out, spec.z_address)[0]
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
                lo, hi, step = REV_LIMIT_MIN_RPM, REV_LIMIT_MAX_RPM, REV_LIMIT_DELTA_MAX_RPM
            if not (lo <= new_raw <= hi):
                raise HondaKeihinMgeError(f"edit[{idx}].raw {new_raw} outside {lo}..{hi}")
            if abs(new_raw - old_raw) > step:
                raise HondaKeihinMgeError(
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
            raise HondaKeihinMgeError(
                f"edit[{idx}] unsupported kind {kind!r}; expected "
                "'cell', 'scale', 'offset', 'rev_limit', 'speed_limit', or 'scalar'"
            )

    for ename in sorted(touched_etv_maps):
        espec = by_name[ename]
        rpms = struct.unpack_from(">36H", out, espec.z_address)[::2]
        if not all(rpms[j] > rpms[j + 1] > 0 for j in range(17)):
            raise HondaKeihinMgeError(
                f"{ename} RPM column must remain strictly descending and positive"
            )

    repaired = _cs.repair_honda_keihin(bytes(out))
    if repaired[:BOOT_END] != data[:BOOT_END]:
        raise HondaKeihinMgeError("internal guard: bootloader region changed")
    if repaired[ACTIVE_END:] != data[ACTIVE_END:]:
        raise HondaKeihinMgeError("internal guard: upper 512 KiB padding changed")
    if repaired[prof.bypass_offset] != data[prof.bypass_offset]:
        raise HondaKeihinMgeError("internal guard: bypass flag byte changed")
    if (
        repaired[prof.ecm_id_offset : prof.ecm_id_offset + 5]
        != data[prof.ecm_id_offset : prof.ecm_id_offset + 5]
    ):
        raise HondaKeihinMgeError("internal guard: ECMID bytes changed")
    allowed = touched | {CHECKSUM_OFFSET}
    changed_bytes = 0
    for i in range(FLASH_SIZE):
        if repaired[i] != data[i]:
            if i not in allowed:
                raise HondaKeihinMgeError(f"internal guard: unexpected byte change at 0x{i:05X}")
            changed_bytes += 1

    post = verify_image(repaired)
    if not post.ok:
        raise HondaKeihinMgeError(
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


def _col_labels(spec: MapSpec) -> tuple[str, ...]:
    if spec.category == "rev_limit_pair":
        return ("resume", "cut")
    if spec.category == "speed_limit_pair":
        return ("disable_raw", "enable_raw")
    if spec.category == "etv_rpm_limit":
        return ("rpm", "limit_raw")
    return tuple(str(i) for i in range(spec.cols))


def export_xdf(
    raw: bytes | bytearray | memoryview,
    *,
    title: str | None = None,
) -> str:
    """Export a clean-room TunerPro 1.60 XDF for a verified MGE image."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise HondaKeihinMgeError(rep.blocked_reason or "cannot export XDF for unverified image")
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
            'regionflags="0x0" name="Flash" desc="SH7058 1 MiB flash (upper 512 KiB 0xFF)" />'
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
        f"Honda Keihin MGE: {p['part_number']} ({p['sw_id']}, ECMID {p['ecm_id']}) — {p['model']}",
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
    if v["blocked_reason"]:
        lines.append(f"  Blocked:  {v['blocked_reason']}")
    for m in report["maps"]:
        shape = f"{m['rows']}x{m['cols']}"
        width = f"u{m['elem_bytes'] * 8}" + ("be" if m["elem_bytes"] == 2 else "  ")
        lines.append(
            f"    {m['z_offset']}  {shape:>5s}  {width}  "
            f"{m['name']:<24s}  {m['raw_range'][0]}..{m['raw_range'][1]} {m['z_unit']}"
        )
    return "\n".join(lines)
