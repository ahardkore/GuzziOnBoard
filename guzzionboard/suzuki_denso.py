"""Suzuki 1 MiB Denso M32R (Hayabusa Gen 2 / B-King / GSX-R) offline tuning.

Offline, stdlib-only inspector, checksum verifier/repairer, descriptor-backed
calibration editor, and TunerPro 1.60 XDF exporter for 1 MiB (``0x100000``)
Renesas M32R Suzuki Denso P-Flash ``.bin`` dumps:

* **GSX1300R Hayabusa Gen 2** (2008–2012+ ``32920-15H*``: ``DJ18SE11`` verified
  against bundled ``docs/STOCK ECU OPEN.bin`` and ``docs/Boost map ON Legacy.bin``
  plus upstream stock ``K8.bin``; ``DJ18SE00/10/20/55`` upstream source-only).
* **GSX1300BK B-King** (``32920-23H*``: ``DJ47SE01``, ``DJ47SE10``, ``DJ47SE20``).
* **GSX-R1000 K7–L1** (``32920-21H*`` / ``47H*``: ``DJ0DSE04``, ``DJ0DSE11``,
  ``DJ0HSE01``, ``DJ0HSE50``, ``DJ0HSE51``, ``DJ0HSE70``, ``DJB5SE01``,
  ``DJB5SE10``).
* **GSX-R750 K8–L1+** (``32920-38H0*`` / ``15J*``: ``DJ64SE01``, ``DJ65SE00``,
  ``DJF4SE00``, ``DJF4SE10``).
* **GSX-R600 K8–L1+** (``32920-37H*`` / ``14J*``: ``DJ55SE00``, ``DJ55SE10``,
  ``DJE4SE01``, ``DJE4SE10``).

Map boundaries and axes are **not** hardcoded guesses: each profile supplies the
big-endian pointer-table base addresses for fuel, ignition, STP, STP fuel, and
injector balance, and every descriptor is read and validated at runtime through
:mod:`guzzionboard.denso_lookup` (checking 3-D descriptor shape, bit width,
in-bounds pointers, non-overlapping data spans, and monotonic axes — decreasing
for IAP vacuum, increasing for TPS and RPM).

Checksum
--------
Whole-image 16-bit big-endian word sum across ``0x00000..0xFFFFF`` equals
``0x5AA5`` mod ``0x10000``, with the compensating ``u16be`` word at ``0xFFFF8``
(immediately following the 8-byte ASCII ECU ID at ``0xFFFF0..0xFFFF7`` and
preceding six ``0xFF`` bytes at ``0xFFFFA..0xFFFFF``). Matches the M32R
bootloader checksum check (command ``0xE1 00 00 FF 0F`` -> ``0x5AA5``).

Provenance & boundaries
-----------------------
* Derived clean-room from ``mkorkalo/BusaECUeditor`` commit
  ``0a6088e128c1887bb014619a1179b83d26cd3e61`` (``GPL-3.0-or-later``; see
  ``BusaECUeditor/Backup/gpl.txt`` and per-file GPL-3.0-or-later headers).
* Zero FTDI/D2XX flashing code, zero binary firmware dumps, and zero binary code
  patches (e.g. ``boostfuel.bin`` / ``shiftergen2.bin``) are copied.
* No emission-bypass opcode patches (e.g. ``0x51794``, ``0x4068``, ``0x4760``)
  are exposed. Offline only (``flash_ready = False``, ``hardware_tested = False``).
"""
from __future__ import annotations

import hashlib
import math
import struct
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

from . import denso_lookup as _dl

UPSTREAM_SOURCE = (
    "https://github.com/mkorkalo/BusaECUeditor/"
    "tree/0a6088e128c1887bb014619a1179b83d26cd3e61"
)
UPSTREAM_COMMIT = "0a6088e128c1887bb014619a1179b83d26cd3e61"
UPSTREAM_LICENSE = "GPL-3.0-or-later"

FLASH_SIZE = 0x100000
ECU_ID_OFFSET = 0xFFFF0
ECU_ID_LEN = 8
CHECKSUM_OFFSET = 0xFFFF8
TAIL_FF_OFFSET = 0xFFFFA
TAIL_FF_LEN = 6
CHECKSUM_TARGET = 0x5AA5

BUNDLED_STOCK_SHA256 = (
    "c79db2a9adb50ccee224559d087fca3645bf62c59ef838524ecb69937fd1cf67"
)
UPSTREAM_K8_SHA256 = (
    "11d3e9d0e5a900c3903287a3580b54ade57d27f21e783c156e642c2ef6721189"
)

# Hayabusa Gen 2 RPM timer scaling: 3,840,000,000 / 256 = 15,000,000.
RPM_LIMIT_NUMERATOR = 15_000_000

# Group counts & strides (each pointer slot is 4-byte u32be).
FUEL_SLOTS = 24     # 4 cylinders x 2 map-switch x 3 ABC modes
IGN_SLOTS = 24      # 4 cylinders x 2 map-switch x 3 ABC modes
STP_SLOTS = 42      # 7 gears (0..6) x 2 map-switch x 3 ABC modes
INJ_BAL_SLOTS = 6   # 2 map-switch x 3 ABC modes
MODE_NAMES = ("a", "b", "c")


@dataclass(frozen=True)
class EcuProfile:
    ecu_id: str
    family: str
    model: str
    part_hint: str
    fuel_first: int       # +0 IAP gear, +96 IAP neut, +192 TPS gear, +288 TPS neut
    ign_first: int        # ign_groups contiguous blocks of 24 pointers (96 B each)
    ign_groups: int
    stp_first: int | None
    stp_fuel_first: int | None
    inj_bal_first: int
    evidence: str         # "bundled-binary" | "upstream-binary-checked" | "upstream-source-only"
    upstream_sum_ok: bool | None
    scalar_group: str = ""

    @property
    def scalars(self) -> dict[str, "ScalarSpec"]:
        return _SCALAR_GROUPS.get(self.scalar_group, {})

    @property
    def scalar_constraints(self) -> tuple[tuple[str, str, bool], ...]:
        return _SCALAR_CONSTRAINTS.get(self.scalar_group, ())


def _g2(ecu_id: str, model: str, part: str, evidence: str, sum_ok: bool | None) -> EcuProfile:
    return EcuProfile(
        ecu_id=ecu_id, family="hayabusa_gen2", model=model, part_hint=part,
        fuel_first=0x52244, ign_first=0x51D94, ign_groups=4,
        stp_first=0x517B8, stp_fuel_first=0x523E4, inj_bal_first=0x5222C,
        evidence=evidence, upstream_sum_ok=sum_ok, scalar_group="gen2",
    )


def _bking(ecu_id: str, model: str, part: str, sum_ok: bool) -> EcuProfile:
    return EcuProfile(
        ecu_id=ecu_id, family="bking", model=model, part_hint=part,
        fuel_first=0x54DF4, ign_first=0x549F4, ign_groups=3,
        stp_first=0x542C8, stp_fuel_first=0x54F74, inj_bal_first=0x54DDC,
        evidence="upstream-binary-checked", upstream_sum_ok=sum_ok, scalar_group="bking",
    )


PROFILES: dict[str, EcuProfile] = {p.ecu_id: p for p in (
    # Hayabusa Gen 2 (GSX1300R 2008-2012+)
    _g2("DJ18SE11", "GSX1300R Hayabusa Gen 2 (US)", "32920-15H1*", "bundled-binary", True),
    _g2("DJ18SE10", "GSX1300R Hayabusa Gen 2 (US)", "32920-15H10", "upstream-source-only", None),
    _g2("DJ18SE00", "GSX1300R Hayabusa Gen 2 (EU)", "32920-15H00", "upstream-source-only", None),
    _g2("DJ18SE20", "GSX1300R Hayabusa Gen 2 (CA)", "32920-15H20", "upstream-source-only", None),
    _g2("DJ18SE55", "GSX1300R Hayabusa Gen 2 (Generic)", "32920-15H00", "upstream-source-only", None),
    # B-King (GSX1300BK)
    _bking("DJ47SE01", "GSX1300BK B-King (EU/AU)", "32920-23H0*", True),
    _bking("DJ47SE10", "GSX1300BK B-King (US/CA)", "32920-23H1*", False),
    _bking("DJ47SE20", "GSX1300BK B-King (CA)", "32920-23H2*", True),
    # GSX-R1000 K7-L1
    EcuProfile("DJ0DSE04", "gsxr1000", "GSX-R1000 K7 (EU)", "32920-21H0*",
               0x59984, 0x5956C, 4, 0x58F80, 0x59B04, 0x5996C, "upstream-binary-checked", True,
               "gsxr1000_k7"),
    EcuProfile("DJ0DSE11", "gsxr1000", "GSX-R1000 K7 (US)", "32920-21H1*",
               0x59984, 0x5956C, 4, 0x58F80, 0x59B04, 0x5996C, "upstream-binary-checked", True,
               "gsxr1000_k7"),
    EcuProfile("DJ0HSE51", "gsxr1000", "GSX-R1000 K7-K8 (EU)", "32920-21H5*",
               0x5A7F0, 0x5A3D8, 4, 0x59DD0, 0x5A970, 0x5A7D8, "upstream-binary-checked", True,
               "gsxr1000_k8"),
    EcuProfile("DJ0HSE70", "gsxr1000", "GSX-R1000 K7-K8 (21H7)", "32920-21H7*",
               0x5A7F0, 0x5A3D8, 4, 0x59DD0, 0x5A970, 0x5A7D8, "upstream-binary-checked", True,
               "gsxr1000_k8"),
    EcuProfile("DJ0HSE50", "gsxr1000", "GSX-R1000 K7-K8 (21H6)", "32920-21H6*",
               0x5A7F0, 0x5A3D8, 4, 0x59DD0, 0x5A970, 0x5A7D8, "upstream-binary-checked", False,
               "gsxr1000_k8"),
    EcuProfile("DJ0HSE01", "gsxr1000", "GSX-R1000 K7-K8 (21H6)", "32920-21H6*",
               0x5A7F0, 0x5A3D8, 4, 0x59DD0, 0x5A970, 0x5A7D8, "upstream-binary-checked", False,
               "gsxr1000_k8"),
    EcuProfile("DJB5SE01", "gsxr1000", "GSX-R1000 K9-L1 (EU)", "32920-47H0*",
               0x5CFE8, 0x5CB70, 4, 0x5C450, 0x5D168, 0x5CFD0, "upstream-binary-checked", True,
               "gsxr1000_k9"),
    EcuProfile("DJB5SE10", "gsxr1000", "GSX-R1000 K9-L1 (US)", "32920-47H1*",
               0x5CFE8, 0x5CB70, 4, 0x5C450, 0x5D168, 0x5CFD0, "upstream-binary-checked", True,
               "gsxr1000_k9"),
    # GSX-R750 K8-L1+ (STP 42-slot 6x25 tables recovered via M32R ld24 xrefs matching DJB5SE01;
    # upstream BusaECUeditor main.vb left gixxer_STP_map_first_table* = 0).
    EcuProfile("DJ64SE01", "gsxr750", "GSX-R750 K8-L0 (EU)", "32920-38H0*",
               0x5AC54, 0x5A7F4, 4, 0x5A164, 0x5ADD4, 0x5AC3C, "upstream-binary-checked", True,
               "gsxr750_k8"),
    # DJ65SE00 shifts all five DJ64SE01 pointer bases by +0x14 (verified by M32R
    # ld24 instructions on G750K9.bin: 0x17738 -> 0x05A178 stp, 0x389C4 -> 0x05A808
    # ign, 0x3DDCC -> 0x05AC50 inj_bal, 0x48588 -> 0x05AC68 fuel, 0x42014 -> 0x05ADE8
    # stp_fuel). Upstream BusaECUeditor main.vb:3820 updated fuel_first to 0x5AC68
    # but left ign_first at stale 0x5A7F4 (and stp/inj_bal = 0).
    EcuProfile("DJ65SE00", "gsxr750", "GSX-R750 K9-L0 (EU)", "32920-38H00",
               0x5AC68, 0x5A808, 4, 0x5A178, 0x5ADE8, 0x5AC50, "upstream-binary-checked", True,
               "gsxr750_k8"),
    EcuProfile("DJF4SE00", "gsxr750", "GSX-R750 L1+ (EU)", "32920-15J0*",
               0x6026C, 0x5FAAC, 3, 0x5F284, 0x603EC, 0x60254, "upstream-binary-checked", True,
               "gsxr750_l1"),
    EcuProfile("DJF4SE10", "gsxr750", "GSX-R750 L1+ (US)", "32920-15J1*",
               0x6026C, 0x5FAAC, 3, 0x5F284, 0x603EC, 0x60254, "upstream-binary-checked", True,
               "gsxr750_l1"),
    # GSX-R600 K8-L1+
    EcuProfile("DJ55SE00", "gsxr600", "GSX-R600 K8-L0 (EU)", "32920-37H0*",
               0x5AC54, 0x5A854, 3, 0x5A164, 0x5ADD4, 0x5AC3C, "upstream-binary-checked", True,
               "gsxr600_k8"),
    EcuProfile("DJ55SE10", "gsxr600", "GSX-R600 K8-L0 (US)", "32920-37H1*",
               0x5AC54, 0x5A854, 3, 0x5A164, 0x5ADD4, 0x5AC3C, "upstream-binary-checked", True,
               "gsxr600_k8"),
    EcuProfile("DJE4SE01", "gsxr600", "GSX-R600 L1+ (EU)", "32920-14J0*",
               0x6026C, 0x5FA4C, 4, 0x5F284, 0x603EC, 0x60254, "upstream-binary-checked", True,
               "gsxr600_l1"),
    EcuProfile("DJE4SE10", "gsxr600", "GSX-R600 L1+ (US)", "32920-14J1*",
               0x6026C, 0x5FA4C, 4, 0x5F284, 0x603EC, 0x60254, "upstream-binary-checked", True,
               "gsxr600_l1"),
)}

# DJ65SE10 / DJ64SE00 remain checksum-only: neither has an upstream sample binary.
CHECKSUM_KNOWN_IDS: frozenset[str] = frozenset(PROFILES) | frozenset({
    "DJ65SE10", "DJ64SE00",
})


@dataclass(frozen=True)
class ScalarSpec:
    name: str
    offset: int
    elem_bytes: int
    kind: str  # "rpm_inv" | "enum"
    allowed: tuple[int, ...] | None = None
    min_raw: int | None = None
    max_raw: int | None = None
    labels: dict[int, str] | None = None
    note: str = ""


# Pure calibration scalars for Hayabusa Gen 2 (DJ18SE*) verified against
# docs/STOCK ECU OPEN.bin. No code/opcode patches are included.
GEN2_SCALARS: dict[str, ScalarSpec] = {s.name: s for s in (
    ScalarSpec("fuel_rpm_cut_0", 0x739E6, 2, "rpm_inv", min_raw=0x04A0, max_raw=0x0650,
               note="Primary fuel limiter stage 0 (stock 0x0554 ~ 10997 RPM)."),
    ScalarSpec("fuel_rpm_cut_1", 0x739E8, 2, "rpm_inv", min_raw=0x04A0, max_raw=0x0650,
               note="Primary fuel limiter stage 1 (stock 0x0547 ~ 11103 RPM)."),
    ScalarSpec("fuel_rpm_cut_2", 0x739EA, 2, "rpm_inv", min_raw=0x04A0, max_raw=0x0650,
               note="Primary fuel limiter stage 2 (stock 0x053B ~ 11202 RPM)."),
    ScalarSpec("fuel_rpm_cut_3", 0x739EC, 2, "rpm_inv", min_raw=0x04A0, max_raw=0x0650,
               note="Primary fuel limiter stage 3 (stock 0x052F ~ 11304 RPM)."),
    ScalarSpec("ign_rpm_cut_0", 0x72A68, 2, "rpm_inv", min_raw=0x0480, max_raw=0x0650,
               note="Ignition RPM limiter stage 0 (stock 0x051E ~ 11450 RPM)."),
    ScalarSpec("ign_rpm_cut_1", 0x72A6A, 2, "rpm_inv", min_raw=0x0480, max_raw=0x0650,
               note="Ignition RPM limiter stage 1 (stock 0x050D ~ 11601 RPM)."),
    ScalarSpec("abc_mode_selectable", 0x72558, 1, "enum", allowed=(0x00, 0xFF),
               labels={0xFF: "selectable (A/B/C)", 0x00: "fixed to A"},
               note="S-DMS mode selector enable flag (0xFF stock selectable)."),
    ScalarSpec("warmup_thermostat", 0x72531, 1, "enum", allowed=(0x8F, 0xC8),
               labels={0xC8: "95C thermostat", 0x8F: "60C thermostat"},
               note="Warmup calibration thermostat threshold byte (0xC8 stock)."),
    ScalarSpec("fuel_gear_limiter", 0x73B4A, 1, "enum", allowed=(0x00, 0x80),
               labels={0x80: "enabled", 0x00: "disabled"},
               note="Fuel limiter by gear enable flag (0x80 stock)."),
    ScalarSpec("fuel_gear_softcut", 0x73B4B, 1, "enum", allowed=(0x00, 0x80),
               labels={0x80: "enabled", 0x00: "disabled"},
               note="Fuel limiter by gear soft-cut flag (0x80 stock)."),
    ScalarSpec("fuel_cut_mode", 0x73B43, 1, "enum", allowed=(0x80, 0xFF),
               labels={0x80: "soft+hard", 0xFF: "hard-cut"},
               note="Fuel RPM limiter cut style flag (0x80 stock)."),
    ScalarSpec("injector_scale", 0x73AE0, 1, "enum", allowed=(0x10, 0x20, 0x30, 0x60, 0x80),
               labels={0x80: "stock", 0x60: "300cc", 0x30: "400cc", 0x20: "500cc", 0x10: "600cc"},
               note="Global injector scaling enum from K8Advsettings (0x80 stock)."),
)}


def _build_limiter_scalars(
    *,
    fuel: int,
    ign: int,
    cut: int,
    gear: int,
    gsoft: int,
    fuel_bounds: tuple[int, int],
    ign_bounds: tuple[int, int],
) -> dict[str, ScalarSpec]:
    """Build the 13 M32R-ld24-verified RPM-limiter scalars for a B-King / GSX-R profile.

    Excludes global limiter enable (``cut + 2 = 0xFF``), limp-mode/secondary fuel
    thresholds (``fuel + 16..``), clutch ignition thresholds (``ign + 4..``), and
    all emission/sensor toggles or opcode patches. ``fuel_cut_mode`` writes 1 byte
    only so the adjacent ``0x12`` byte (referenced by 6+ M32R ``ld24`` sites) stays
    intact.
    """
    f_lo, f_hi = fuel_bounds
    i_lo, i_hi = ign_bounds
    specs = (
        ScalarSpec("fuel_rpm_cut_0", fuel + 0, 2, "rpm_inv", min_raw=f_lo, max_raw=f_hi,
                   note="Mode 1 soft-cut OFF crank period (15e6/raw; larger raw = lower RPM)."),
        ScalarSpec("fuel_rpm_cut_1", fuel + 2, 2, "rpm_inv", min_raw=f_lo, max_raw=f_hi,
                   note="Mode 1 soft-cut ON crank period (15e6/raw)."),
        ScalarSpec("fuel_rpm_cut_2", fuel + 4, 2, "rpm_inv", min_raw=f_lo, max_raw=f_hi,
                   note="Mode 1 hard-cut OFF crank period (15e6/raw)."),
        ScalarSpec("fuel_rpm_cut_3", fuel + 6, 2, "rpm_inv", min_raw=f_lo, max_raw=f_hi,
                   note="Mode 1 hard-cut ON crank period (15e6/raw)."),
        ScalarSpec("fuel_rpm_cut_4", fuel + 8, 2, "rpm_inv", min_raw=f_lo, max_raw=f_hi,
                   note="Mode 2 hard-only OFF crank period (15e6/raw)."),
        ScalarSpec("fuel_rpm_cut_5", fuel + 10, 2, "rpm_inv", min_raw=f_lo, max_raw=f_hi,
                   note="Mode 2 hard-only ON crank period (15e6/raw)."),
        ScalarSpec("fuel_rpm_cut_neutral_off", fuel + 12, 2, "rpm_inv", min_raw=f_lo, max_raw=f_hi,
                   note="Mode 3 neutral/GPS-fault/clutch-in OFF crank period (15e6/raw)."),
        ScalarSpec("fuel_rpm_cut_neutral_on", fuel + 14, 2, "rpm_inv", min_raw=f_lo, max_raw=f_hi,
                   note="Mode 3 neutral/GPS-fault/clutch-in ON crank period (15e6/raw)."),
        ScalarSpec("ign_rpm_cut_0", ign + 0, 2, "rpm_inv", min_raw=i_lo, max_raw=i_hi,
                   note="Ignition RPM limiter normal OFF crank period (15e6/raw)."),
        ScalarSpec("ign_rpm_cut_1", ign + 2, 2, "rpm_inv", min_raw=i_lo, max_raw=i_hi,
                   note="Ignition RPM limiter normal ON crank period (15e6/raw)."),
        ScalarSpec("fuel_cut_mode", cut, 1, "enum", allowed=(0x80, 0xFF),
                   labels={0x80: "soft+hard", 0xFF: "hard-cut"},
                   note="Fuel RPM limiter cut style byte (0x80 stock; 1 byte only, preserving 0x12)."),
        ScalarSpec("fuel_gear_limiter", gear, 1, "enum", allowed=(0x00, 0x80),
                   labels={0x80: "enabled", 0x00: "disabled"},
                   note="Fuel limiter by gear enable flag (M32R ld24 verified)."),
        ScalarSpec("fuel_gear_softcut", gsoft, 1, "enum", allowed=(0x00, 0x80),
                   labels={0x80: "enabled", 0x00: "disabled"},
                   note="Fuel limiter by gear soft-cut flag (ld24 +0x88 past fuel_gear_limiter)."),
    )
    return {s.name: s for s in specs}


# Verified via M32R ld24 xrefs and unique seth+or3 0xE4E1C000 (15_000_000 << 8)
# across all 21 real upstream dumps (19 ECU IDs; none bundled).
_SCALAR_GROUPS: dict[str, dict[str, ScalarSpec]] = {
    "gen2": GEN2_SCALARS,
    "bking": _build_limiter_scalars(
        fuel=0x74A7A, ign=0x74358, cut=0x74BC6, gear=0x74BC9, gsoft=0x74BCA,
        fuel_bounds=(1100, 1700), ign_bounds=(1050, 1700),
    ),
    "gsxr1000_k7": _build_limiter_scalars(
        fuel=0x61356, ign=0x60B14, cut=0x6149E, gear=0x614A1, gsoft=0x614A2,
        fuel_bounds=(950, 1450), ign_bounds=(900, 1450),
    ),
    "gsxr1000_k8": _build_limiter_scalars(
        fuel=0x61372, ign=0x60B2C, cut=0x614BE, gear=0x614C1, gsoft=0x614C2,
        fuel_bounds=(950, 1450), ign_bounds=(900, 1450),
    ),
    "gsxr1000_k9": _build_limiter_scalars(
        fuel=0x74DDE, ign=0x74344, cut=0x74F38, gear=0x74F3B, gsoft=0x74F3C,
        fuel_bounds=(950, 1450), ign_bounds=(900, 1450),
    ),
    "gsxr750_k8": _build_limiter_scalars(
        fuel=0x74A92, ign=0x74374, cut=0x74BE4, gear=0x74BE7, gsoft=0x74BE8,
        fuel_bounds=(880, 1450), ign_bounds=(850, 1450),
    ),
    "gsxr750_l1": _build_limiter_scalars(
        fuel=0x78EA2, ign=0x7434C, cut=0x790C5, gear=0x790C8, gsoft=0x790C9,
        fuel_bounds=(880, 1450), ign_bounds=(850, 1450),
    ),
    "gsxr600_k8": _build_limiter_scalars(
        fuel=0x74A92, ign=0x74374, cut=0x74BE4, gear=0x74BE7, gsoft=0x74BE8,
        fuel_bounds=(830, 1400), ign_bounds=(800, 1400),
    ),
    "gsxr600_l1": _build_limiter_scalars(
        fuel=0x78EA2, ign=0x7434C, cut=0x790C5, gear=0x790C8, gsoft=0x790C9,
        fuel_bounds=(830, 1400), ign_bounds=(800, 1400),
    ),
}

_LIMITER_CONSTRAINTS_COMMON: tuple[tuple[str, str, bool], ...] = (
    ("fuel_rpm_cut_0", "fuel_rpm_cut_1", True),
    ("fuel_rpm_cut_1", "fuel_rpm_cut_2", False),
    ("fuel_rpm_cut_2", "fuel_rpm_cut_3", True),
    ("ign_rpm_cut_0", "ign_rpm_cut_1", True),
)
_LIMITER_CONSTRAINTS_FULL: tuple[tuple[str, str, bool], ...] = (
    *_LIMITER_CONSTRAINTS_COMMON,
    ("fuel_rpm_cut_4", "fuel_rpm_cut_5", True),
    ("fuel_rpm_cut_neutral_off", "fuel_rpm_cut_neutral_on", True),
)
_SCALAR_CONSTRAINTS: dict[str, tuple[tuple[str, str, bool], ...]] = {
    "gen2": _LIMITER_CONSTRAINTS_COMMON,
    **{k: _LIMITER_CONSTRAINTS_FULL for k in _SCALAR_GROUPS if k != "gen2"},
}

# Edit safety bounds (reject out-of-range rather than silently clamping).
SCALE_PCT_BOUNDS: dict[str, tuple[float, float]] = {
    "fuel_iap": (-30.0, 50.0),
    "fuel_tps": (-30.0, 50.0),
    "stp_open": (-50.0, 100.0),
    "stp_fuel": (-50.0, 100.0),
    "inj_bal": (-50.0, 100.0),
}
IGN_RAW_DELTA_MAX = 25  # +/- 10.0 deg at 0.4 deg/raw

NOT_CLAIMED: dict[str, str] = {
    "ECU flashing / FTDI transport": (
        "Offline only. No FTDI/D2XX or Renesas M32R boot transport is opened, "
        "and no physical Suzuki ECU has been flashed (hardware_tested=false)."
    ),
    "bundled binary scope": (
        "Only Hayabusa Gen 2 DJ18SE11 has real binaries bundled in this repository "
        "(docs/STOCK ECU OPEN.bin and docs/Boost map ON Legacy.bin). The other 19 "
        "upstream-binary-checked IDs were verified against mkorkalo/BusaECUeditor "
        "samples (not redistributed here); DJ18SE00/10/20/55 are source-only and "
        "still guarded by full runtime descriptor validation."
    ),
    "no opcode or binary patch injection": (
        "BusaECUeditor binary add-ons (boostfuel.bin, shiftergen2.bin, etc.), "
        "emission/sensor opcode patches (0x51794, 0x4068, 0x4760, 0x220C4 ABC patch), "
        "emission toggles (O2, PAIR, EVAP, EXC), global limiter enables (cut+2=0xFF), "
        "limp-mode/secondary fuel thresholds, clutch ignition thresholds, GSX-R fan "
        "bytes (upstream GixxerAdvSettings.vb:643 also contains a 0xB9 typo), and the "
        "18 trailing 6x25 descriptors after stp_first+0xA8 are not bundled or applied. "
        "Editing touches only descriptor-declared maps, profile-scoped pure scalars "
        "(12 on Gen 2; 13 M32R-verified limiter scalars on B-King / GSX-R), and the "
        "0xFFFF8 checksum word."
    ),
    "excluded IDs / Gen 1 / Gen 3": (
        "DJ65SE10 and DJ64SE00 (no upstream sample binary; checksum-only), "
        "256 KiB Gen 1 Hayabusa (BB34BB* — handled separately by suzuki-denso-sh / "
        "guzzionboard.suzuki_denso_sh), and 2 MiB Gen 3 Hayabusa / GSX-R1000 M7 "
        "(RH850 — handled separately by suzuki-denso-rh850 / "
        "guzzionboard.suzuki_denso_rh850) are refused."
    ),
}


# --- checksum & identity helpers ----------------------------------------


def extract_ecu_id(raw: bytes | bytearray | memoryview) -> str:
    if len(raw) != FLASH_SIZE:
        return ""
    if bytes(raw[TAIL_FF_OFFSET : TAIL_FF_OFFSET + TAIL_FF_LEN]) != b"\xFF" * TAIL_FF_LEN:
        return ""
    chunk = bytes(raw[ECU_ID_OFFSET : ECU_ID_OFFSET + ECU_ID_LEN])
    if not all(0x21 <= b <= 0x7E for b in chunk):
        return ""
    return chunk.decode("ascii")


def is_candidate(raw: bytes | bytearray | memoryview) -> bool:
    if len(raw) != FLASH_SIZE:
        return False
    eid = extract_ecu_id(raw)
    if eid not in CHECKSUM_KNOWN_IDS:
        return False
    # Reject completely blank images filled solely with 0x00 or 0xFF.
    head = bytes(raw[:0x100])
    return len(set(head)) > 1


def checksum_record(raw: bytes | bytearray | memoryview) -> dict[str, Any] | None:
    """Compute the Suzuki 1 MiB Denso M32R 0xFFFF8 sum-to-0x5AA5 record."""
    if not is_candidate(raw):
        return None
    buf = bytes(raw)
    eid = extract_ecu_id(buf)
    stored = struct.unpack_from(">H", buf, CHECKSUM_OFFSET)[0]
    total = sum(struct.unpack(f">{FLASH_SIZE // 2}H", buf)) & 0xFFFF
    body_sum = (total - stored) & 0xFFFF
    expected = (CHECKSUM_TARGET - body_sum) & 0xFFFF
    prof = PROFILES.get(eid)
    return {
        "algorithm": "suzuki_denso_m32r",
        "ecu_id": eid,
        "model": prof.model if prof else f"Suzuki Denso M32R ({eid})",
        "checksum_offset": CHECKSUM_OFFSET,
        "stored": stored,
        "computed": expected,
        "sum16": total,
        "target": CHECKSUM_TARGET,
        "ok": total == CHECKSUM_TARGET,
    }


def repair_checksum(raw: bytes | bytearray | memoryview) -> bytes:
    """Return a copy with ``0xFFFF8`` set so the whole-image BE16 sum is ``0x5AA5``."""
    buf = bytes(raw)
    rec = checksum_record(buf)
    if rec is None or rec["ok"]:
        return buf
    out = bytearray(buf)
    struct.pack_into(">H", out, CHECKSUM_OFFSET, int(rec["computed"]))
    return bytes(out)


# --- descriptor resolution ----------------------------------------------


@dataclass(frozen=True)
class ResolvedMap:
    name: str
    category: str   # fuel_iap | fuel_tps | ign | stp_open | stp_fuel | inj_bal
    ptr_offset: int
    desc_offset: int
    z_offset: int
    x_offset: int
    y_offset: int
    rows: int
    cols: int
    elem_bytes: int
    x_bits: int
    y_bits: int
    z_unit: str
    x_unit: str
    y_unit: str
    x_decreasing: bool
    compact: bool

    @property
    def byte_size(self) -> int:
        return self.rows * self.cols * self.elem_bytes

    @property
    def raw_max(self) -> int:
        return 255 if self.elem_bytes == 1 else 65535


def _iter_profile_slots(prof: EcuProfile) -> list[tuple[str, str, int, int, bool, bool]]:
    """Return ``(name, category, ptr_offset, exp_z_bits, x_decreasing, compact)``."""
    slots: list[tuple[str, str, int, int, bool, bool]] = []
    fuel_blocks = (
        ("fuel_iap_gear", "fuel_iap", prof.fuel_first, True, True),
        ("fuel_iap_neut", "fuel_iap", prof.fuel_first + 96, True, False),
        ("fuel_tps_gear", "fuel_tps", prof.fuel_first + 192, False, True),
        ("fuel_tps_neut", "fuel_tps", prof.fuel_first + 288, False, False),
    )
    for prefix, cat, base, x_dec, want_compact in fuel_blocks:
        for cyl in range(4):
            for ms in range(2):
                for mode in range(3):
                    idx = cyl * 6 + ms * 3 + mode
                    name = f"{prefix}_c{cyl + 1}_ms{ms}_{MODE_NAMES[mode]}"
                    slots.append((name, cat, base + idx * 4, 16, x_dec,
                                  want_compact and ms == 0 and mode == 0))
    for grp in range(prof.ign_groups):
        base = prof.ign_first + grp * 96
        for cyl in range(4):
            for ms in range(2):
                for mode in range(3):
                    idx = cyl * 6 + ms * 3 + mode
                    name = f"ign_g{grp}_c{cyl + 1}_ms{ms}_{MODE_NAMES[mode]}"
                    slots.append((name, "ign", base + idx * 4, 8, False,
                                  cyl == 0 and ms == 0 and mode == 0))
    if prof.stp_first is not None:
        for gear in range(7):
            for ms in range(2):
                for mode in range(3):
                    idx = gear * 6 + ms * 3 + mode
                    name = f"stp_open_g{gear}_ms{ms}_{MODE_NAMES[mode]}"
                    slots.append((name, "stp_open", prof.stp_first + idx * 4, 8, False,
                                  ms == 0 and mode == 0))
    if prof.stp_fuel_first is not None:
        for gear in range(7):
            for ms in range(2):
                for mode in range(3):
                    idx = gear * 6 + ms * 3 + mode
                    name = f"stp_fuel_g{gear}_ms{ms}_{MODE_NAMES[mode]}"
                    slots.append((name, "stp_fuel", prof.stp_fuel_first + idx * 4, 8, False,
                                  gear == 0 and ms == 0 and mode == 0))
    for ms in range(2):
        for mode in range(3):
            idx = ms * 3 + mode
            name = f"inj_bal_ms{ms}_{MODE_NAMES[mode]}"
            slots.append((name, "inj_bal", prof.inj_bal_first + idx * 4, 16, False,
                          ms == 0 and mode == 0))
    return slots


def _units_for(cat: str) -> tuple[str, str, str]:
    if cat == "fuel_iap":
        return ("pw/24", "IAP", "RPM")
    if cat == "fuel_tps":
        return ("pw/24", "TPS%", "RPM")
    if cat == "ign":
        return ("deg", "TPS%", "RPM")
    if cat in ("stp_open", "stp_fuel"):
        return ("%", "TPS%", "RPM")
    return ("%", "TPS%", "RPM")


def _resolve_maps(
    data: bytes, prof: EcuProfile
) -> tuple[dict[str, ResolvedMap], dict[int, list[str]], str]:
    """Resolve and validate every pointer-table descriptor for ``prof``."""
    resolved: dict[str, ResolvedMap] = {}
    by_z: dict[int, list[str]] = {}
    z_spans: dict[int, int] = {}

    for name, cat, ptr_off, exp_bits, x_dec, compact in _iter_profile_slots(prof):
        if ptr_off + 4 > FLASH_SIZE:
            return {}, {}, f"pointer offset 0x{ptr_off:05X} out of range for {name}"
        desc_off = struct.unpack_from(">I", data, ptr_off)[0]
        if desc_off + _dl.SIZE_3D > FLASH_SIZE:
            return {}, {}, f"descriptor 0x{desc_off:X} out of range for {name}"
        try:
            entry = _dl.read_entry(data, desc_off)
        except (_dl.DensoLayoutError, ValueError) as exc:
            return {}, {}, f"invalid descriptor at 0x{desc_off:05X} for {name}: {exc}"
        if not entry.is_3d or entry.y_address is None or entry.y_bits is None:
            return {}, {}, f"descriptor for {name} at 0x{desc_off:05X} is not 3-D"
        if entry.z_bits != exp_bits:
            return {}, {}, (
                f"descriptor for {name} has {entry.z_bits}-bit cells (expected {exp_bits})"
            )
        ax = _dl.read_axis(data, entry, "x")
        ay = _dl.read_axis(data, entry, "y")
        if x_dec:
            ok_x = all(ax[i] >= ax[i + 1] for i in range(len(ax) - 1)) and ax[0] > ax[-1]
        else:
            ok_x = all(ax[i] <= ax[i + 1] for i in range(len(ax) - 1)) and ax[-1] > ax[0]
        ok_y = all(ay[i] <= ay[i + 1] for i in range(len(ay) - 1)) and ay[-1] > ay[0]
        if not ok_x or not ok_y:
            return {}, {}, f"non-monotonic axis on {name} (descriptor 0x{desc_off:05X})"

        elem_bytes = entry.z_bits // 8
        byte_sz = entry.rows * entry.cols * elem_bytes
        if entry.z_address < 0x10000 or entry.z_address + byte_sz > ECU_ID_OFFSET:
            return {}, {}, f"map data 0x{entry.z_address:05X} for {name} outside calibration area"
        prev_sz = z_spans.get(entry.z_address)
        if prev_sz is not None and prev_sz != byte_sz:
            return {}, {}, f"conflicting sizes at shared z_address 0x{entry.z_address:05X}"
        z_spans[entry.z_address] = byte_sz
        zu, xu, yu = _units_for(cat)
        resolved[name] = ResolvedMap(
            name=name, category=cat, ptr_offset=ptr_off, desc_offset=desc_off,
            z_offset=entry.z_address, x_offset=entry.x_address, y_offset=entry.y_address,
            rows=entry.rows, cols=entry.cols, elem_bytes=elem_bytes,
            x_bits=entry.x_bits, y_bits=entry.y_bits,
            z_unit=zu, x_unit=xu, y_unit=yu, x_decreasing=x_dec, compact=compact,
        )
        by_z.setdefault(entry.z_address, []).append(name)

    spans = sorted((addr, addr + sz) for addr, sz in z_spans.items())
    for (a0, a1), (b0, _) in zip(spans, spans[1:]):
        if a1 > b0:
            return {}, {}, f"overlapping unique maps at 0x{a0:05X}..0x{a1:05X} and 0x{b0:05X}"
    for sp in prof.scalars.values():
        s0, s1 = sp.offset, sp.offset + sp.elem_bytes
        for a0, a1 in spans:
            if not (s1 <= a0 or s0 >= a1):
                return {}, {}, f"scalar {sp.name} at 0x{s0:05X} overlaps map span 0x{a0:05X}..0x{a1:05X}"
    return resolved, by_z, ""


# --- display conversions ------------------------------------------------


def _round_half_away(x: float) -> int:
    return int(math.floor(x + 0.5)) if x >= 0.0 else -int(math.floor(-x + 0.5))


def _read_elem(buf: bytes | bytearray, off: int, elem_bytes: int) -> int:
    return buf[off] if elem_bytes == 1 else (buf[off] << 8) | buf[off + 1]


def raw_to_display(cat: str, raw_val: int) -> float:
    if cat in ("fuel_iap", "fuel_tps"):
        return round(raw_val / 24.0, 2)
    if cat == "ign":
        return round(raw_val * 0.4 - 12.5, 2)
    if cat == "stp_open":
        return round(raw_val * 100.0 / 255.0, 2)
    if cat == "stp_fuel":
        return round(raw_val * 100.0 / 128.0, 2)
    return round(raw_val * 100.0 / 32768.0, 2)


def _axis_x_display(cat: str, raw_val: int) -> float:
    if cat == "fuel_iap":
        return round(raw_val / 450.0, 2)
    pct = ((raw_val - 0x3700) / (0xFFFF - 0x3700)) * 125.0
    return round(min(100.0, pct), 1)


def _axis_y_display(raw_val: int) -> float:
    return round(raw_val / 2.56, 0)


def _gen2_diagnostics(data: bytes) -> dict[str, Any]:
    tos_bug = data[0x04069] == 0x9A and data[0x04761] == 0x9A
    boost_patch = any(b != 0xFF for b in data[0x55800:0x55F70])
    out: dict[str, Any] = {
        "k8_advsettings_tos_bug_bytes": tos_bug,
        "boostfuel_patch_region_populated": boost_patch,
        "part_string_0x7d0f6": data[0x7D0F6:0x7D112].split(b"\x00", 1)[0].decode("ascii", "replace"),
    }
    if tos_bug:
        fixed = bytearray(data)
        fixed[0x04069] = 0x80
        fixed[0x04761] = 0x80
        s = sum(struct.unpack(f">{FLASH_SIZE // 2}H", fixed)) & 0xFFFF
        out["sum16_if_tos_bytes_0x80"] = f"0x{s:04X}"
    return out


# --- verification & inspection ------------------------------------------


@dataclass(frozen=True)
class VerifyReport:
    ok: bool
    layout_ok: bool
    editable: bool
    blocked_reason: str
    size: int
    sha256: str
    ecu_id: str
    profile: EcuProfile | None
    checksum: dict[str, Any] | None
    map_slots: int
    unique_maps: int
    hardware_tested: bool = False

    def as_dict(self) -> dict[str, Any]:
        cs_out = None
        if self.checksum is not None:
            cs_out = {
                "algorithm": "suzuki_denso_m32r",
                "checksum_offset": f"0x{CHECKSUM_OFFSET:05X}",
                "stored": f"0x{self.checksum['stored']:04X}",
                "computed": f"0x{self.checksum['computed']:04X}",
                "sum16": f"0x{self.checksum['sum16']:04X}",
                "target": f"0x{CHECKSUM_TARGET:04X}",
                "ok": bool(self.checksum["ok"]),
            }
        return {
            "ok": self.ok,
            "layout_ok": self.layout_ok,
            "editable": self.editable,
            "blocked_reason": self.blocked_reason,
            "size": self.size,
            "expected_size": FLASH_SIZE,
            "sha256": self.sha256,
            "ecu_id": self.ecu_id,
            "family": self.profile.family if self.profile else None,
            "model": self.profile.model if self.profile else None,
            "part_hint": self.profile.part_hint if self.profile else None,
            "evidence": self.profile.evidence if self.profile else None,
            "checksum": cs_out,
            "map_slots": self.map_slots,
            "unique_maps": self.unique_maps,
            "flash_ready": False,
            "hardware_tested": self.hardware_tested,
        }


def verify_image(raw: bytes) -> VerifyReport:
    """Validate size, known ECU ID, ``0x5AA5`` checksum, and all descriptors."""
    data = bytes(raw)
    sha = hashlib.sha256(data).hexdigest()
    size = len(data)
    if size != FLASH_SIZE:
        return VerifyReport(
            False, False, False, f"expected exact 1,048,576-byte image (got {size} bytes)",
            size, sha, "", None, None, 0, 0,
        )
    eid = extract_ecu_id(data)
    if not eid:
        return VerifyReport(
            False, False, False,
            "missing 8-byte ASCII ECU ID at 0xFFFF0..0xFFFF7 or 6 trailing 0xFF bytes",
            size, sha, "", None, None, 0, 0,
        )
    cs_rec = checksum_record(data)
    if cs_rec is None:
        return VerifyReport(
            False, False, False,
            f"ECU ID {eid!r} is not in the supported Suzuki Denso M32R list (or image is blank)",
            size, sha, eid, None, None, 0, 0,
        )
    prof = PROFILES.get(eid)
    if prof is None:
        return VerifyReport(
            False, False, False,
            f"ECU ID {eid!r} supports checksum verification only (map layout not verified)",
            size, sha, eid, None, cs_rec, 0, 0,
        )
    resolved, by_z, err = _resolve_maps(data, prof)
    if err:
        return VerifyReport(
            False, False, False, err, size, sha, eid, prof, cs_rec, 0, 0,
        )
    cs_ok = bool(cs_rec["ok"])
    reason = (
        ""
        if cs_ok
        else (
            f"checksum mismatch at 0xFFFF8: stored 0x{cs_rec['stored']:04X}, "
            f"expected 0x{cs_rec['computed']:04X} (sum16=0x{cs_rec['sum16']:04X}, target 0x5AA5)"
        )
    )
    return VerifyReport(
        ok=cs_ok, layout_ok=True, editable=cs_ok, blocked_reason=reason,
        size=size, sha256=sha, ecu_id=eid, profile=prof, checksum=cs_rec,
        map_slots=len(resolved), unique_maps=len(by_z),
    )


def inspect_image(
    raw: bytes, path: str = "<bytes>", *, map_name: str | None = None
) -> dict[str, Any]:
    """Read-only inspection of a Suzuki 1 MiB Denso M32R image."""
    data = bytes(raw)
    rep = verify_image(data)
    maps_out: dict[str, Any] = {}
    scalars_out: dict[str, Any] = {}
    diags: dict[str, Any] | None = None

    if rep.profile is not None and rep.layout_ok:
        resolved, by_z, _ = _resolve_maps(data, rep.profile)
        if map_name is not None and map_name not in resolved:
            raise ValueError(f"unknown map {map_name!r} for {rep.ecu_id}")
        for name, rm in resolved.items():
            raw_grid = [
                [
                    _read_elem(data, rm.z_offset + (r * rm.cols + c) * rm.elem_bytes, rm.elem_bytes)
                    for c in range(rm.cols)
                ]
                for r in range(rm.rows)
            ]
            flat = [v for row in raw_grid for v in row]
            aliases = [a for a in by_z[rm.z_offset] if a != name]
            entry: dict[str, Any] = {
                "name": rm.name,
                "category": rm.category,
                "desc_offset": f"0x{rm.desc_offset:05X}",
                "z_offset": f"0x{rm.z_offset:05X}",
                "rows": rm.rows,
                "cols": rm.cols,
                "elem_bytes": rm.elem_bytes,
                "unit": rm.z_unit,
                "raw_range": [min(flat), max(flat)],
                "display_range": [raw_to_display(rm.category, min(flat)),
                                  raw_to_display(rm.category, max(flat))],
                "compact": rm.compact,
            }
            if aliases:
                entry["shared_aliases"] = aliases
            if map_name == name:
                x_raw = [_read_elem(data, rm.x_offset + i * (rm.x_bits // 8), rm.x_bits // 8)
                         for i in range(rm.cols)]
                y_raw = [_read_elem(data, rm.y_offset + i * (rm.y_bits // 8), rm.y_bits // 8)
                         for i in range(rm.rows)]
                entry["x_axis"] = [_axis_x_display(rm.category, v) for v in x_raw]
                entry["y_axis"] = [_axis_y_display(v) for v in y_raw]
                entry["raw_grid"] = raw_grid
                entry["display_grid"] = [
                    [raw_to_display(rm.category, v) for v in row] for row in raw_grid
                ]
            maps_out[name] = entry

        if rep.profile.family == "hayabusa_gen2":
            diags = _gen2_diagnostics(data)
        for sname, sp in rep.profile.scalars.items():
            rv = _read_elem(data, sp.offset, sp.elem_bytes)
            s_entry: dict[str, Any] = {
                "offset": f"0x{sp.offset:05X}",
                "raw": rv,
                "raw_hex": f"0x{rv:0{sp.elem_bytes * 2}X}",
                "note": sp.note,
            }
            if sp.kind == "rpm_inv" and rv > 0:
                s_entry["rpm"] = round(RPM_LIMIT_NUMERATOR / rv, 1)
            elif sp.labels is not None:
                s_entry["label"] = sp.labels.get(rv, "custom")
            scalars_out[sname] = s_entry

    return {
        "writes_file": False,
        "path": path,
        "verification": rep.as_dict(),
        "diagnostics": diags,
        "scalars": scalars_out,
        "map_count": len(maps_out),
        "maps": maps_out,
        "flash_ready": False,
        "hardware_tested": False,
        "upstream_source": UPSTREAM_SOURCE,
        "upstream_license": UPSTREAM_LICENSE,
        "not_claimed": dict(NOT_CLAIMED),
    }


# --- offline editing ----------------------------------------------------


def _require_int(val: Any, label: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"{label} must be an integer (got {type(val).__name__})")
    return val


def _require_num(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{label} must be a number (got {type(val).__name__})")
    fv = float(val)
    if not math.isfinite(fv):
        raise ValueError(f"{label} must be finite")
    return fv


@dataclass(frozen=True)
class BuildResult:
    source_sha256: str
    output_sha256: str
    output_bytes: bytes
    ecu_id: str
    model: str
    changed_bytes: int
    changed_cells: int
    changed_scalars: int
    checksum_before: str
    checksum_after: str
    checksum_updated: bool
    byte_identical_to_source: bool
    flash_ready: bool = False
    hardware_tested: bool = False

    def metadata_dict(self) -> dict[str, Any]:
        return {
            "source_sha256": self.source_sha256,
            "output_sha256": self.output_sha256,
            "output_size": len(self.output_bytes),
            "ecu_id": self.ecu_id,
            "model": self.model,
            "changed_bytes": self.changed_bytes,
            "changed_cells": self.changed_cells,
            "changed_scalars": self.changed_scalars,
            "checksum_before": self.checksum_before,
            "checksum_after": self.checksum_after,
            "checksum_updated": self.checksum_updated,
            "byte_identical_to_source": self.byte_identical_to_source,
            "flash_ready": self.flash_ready,
            "hardware_tested": self.hardware_tested,
            "upstream_source": UPSTREAM_SOURCE,
            "upstream_license": UPSTREAM_LICENSE,
        }


def apply_edits(
    raw: bytes,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    allow_checksum_repair: bool = False,
) -> BuildResult:
    """Apply bounded ``cell``, ``scale``, ``offset``, or ``scalar`` edits and repair ``0xFFFF8``."""
    data = bytes(raw)
    src_sha = hashlib.sha256(data).hexdigest()
    if expected_source_sha256 is not None and str(expected_source_sha256).strip() != src_sha:
        raise ValueError(
            f"source SHA-256 mismatch: expected {expected_source_sha256}, got {src_sha}"
        )
    if not isinstance(edits, list):
        raise ValueError("edits must be a list of edit objects")

    rep = verify_image(data)
    if not rep.layout_ok or rep.profile is None or rep.checksum is None:
        raise ValueError(f"edit refused: {rep.blocked_reason}")
    if not rep.ok and not allow_checksum_repair:
        raise ValueError(
            f"edit refused: {rep.blocked_reason} "
            "(pass allow_checksum_repair=True to explicitly repair a stale 0xFFFF8 checksum)"
        )
    prof = rep.profile
    resolved, _, _ = _resolve_maps(data, prof)
    out = bytearray(data)
    touched_bytes: set[int] = set()
    changed_cells = 0
    changed_scalars = 0

    def _write_unit(off: int, elem_bytes: int, new_raw: int, label: str) -> bool:
        span = set(range(off, off + elem_bytes))
        if span & touched_bytes:
            raise ValueError(f"conflicting edit overlapping byte 0x{min(span & touched_bytes):05X} ({label})")
        touched_bytes.update(span)
        old_raw = _read_elem(out, off, elem_bytes)
        if new_raw == old_raw:
            return False
        if elem_bytes == 1:
            out[off] = new_raw
        else:
            struct.pack_into(">H", out, off, new_raw)
        return True

    for idx, item in enumerate(edits):
        if not isinstance(item, dict):
            raise ValueError(f"edits[{idx}] must be an object")
        kind = item.get("kind")
        if kind == "cell":
            if set(item) != {"kind", "map", "row", "col", "raw"}:
                raise ValueError(f"edits[{idx}] cell must have keys kind, map, row, col, raw")
            mname = item["map"]
            if not isinstance(mname, str) or mname not in resolved:
                raise ValueError(f"edits[{idx}] unknown map {mname!r}")
            rm = resolved[mname]
            r = _require_int(item["row"], f"edits[{idx}].row")
            c = _require_int(item["col"], f"edits[{idx}].col")
            nv = _require_int(item["raw"], f"edits[{idx}].raw")
            if not (0 <= r < rm.rows and 0 <= c < rm.cols):
                raise ValueError(f"edits[{idx}] ({r}, {c}) out of range for {mname}")
            if not (0 <= nv <= rm.raw_max):
                raise ValueError(f"edits[{idx}] raw {nv} out of range [0, {rm.raw_max}]")
            off = rm.z_offset + (r * rm.cols + c) * rm.elem_bytes
            old = _read_elem(data, off, rm.elem_bytes)
            if rm.category == "ign" and abs(nv - old) > IGN_RAW_DELTA_MAX:
                raise ValueError(
                    f"edits[{idx}] ignition delta {nv - old:+d} raw exceeds +/-{IGN_RAW_DELTA_MAX}"
                )
            if _write_unit(off, rm.elem_bytes, nv, mname):
                changed_cells += 1

        elif kind == "scale":
            if set(item) != {"kind", "map", "pct"}:
                raise ValueError(f"edits[{idx}] scale must have keys kind, map, pct")
            mname = item["map"]
            if not isinstance(mname, str) or mname not in resolved:
                raise ValueError(f"edits[{idx}] unknown map {mname!r}")
            rm = resolved[mname]
            if rm.category == "ign":
                raise ValueError(f"edits[{idx}] use kind='offset' for ignition map {mname!r}")
            pct = _require_num(item["pct"], f"edits[{idx}].pct")
            lo, hi = SCALE_PCT_BOUNDS[rm.category]
            if not (lo <= pct <= hi):
                raise ValueError(
                    f"edits[{idx}] scale {pct}% outside [{lo}, {hi}]% for {rm.category}"
                )
            for r in range(rm.rows):
                for c in range(rm.cols):
                    off = rm.z_offset + (r * rm.cols + c) * rm.elem_bytes
                    old = _read_elem(data, off, rm.elem_bytes)
                    nv = max(0, min(rm.raw_max, _round_half_away(old * (1.0 + pct / 100.0))))
                    if _write_unit(off, rm.elem_bytes, nv, mname):
                        changed_cells += 1

        elif kind == "offset":
            if set(item) != {"kind", "map", "delta_raw"}:
                raise ValueError(f"edits[{idx}] offset must have keys kind, map, delta_raw")
            mname = item["map"]
            if not isinstance(mname, str) or mname not in resolved:
                raise ValueError(f"edits[{idx}] unknown map {mname!r}")
            rm = resolved[mname]
            if rm.category != "ign":
                raise ValueError(f"edits[{idx}] offset edit is for ignition maps only")
            delta = _require_int(item["delta_raw"], f"edits[{idx}].delta_raw")
            if abs(delta) > IGN_RAW_DELTA_MAX:
                raise ValueError(
                    f"edits[{idx}] delta_raw {delta:+d} exceeds +/-{IGN_RAW_DELTA_MAX}"
                )
            for r in range(rm.rows):
                for c in range(rm.cols):
                    off = rm.z_offset + (r * rm.cols + c) * rm.elem_bytes
                    old = _read_elem(data, off, rm.elem_bytes)
                    nv = max(0, min(rm.raw_max, old + delta))
                    if _write_unit(off, rm.elem_bytes, nv, mname):
                        changed_cells += 1

        elif kind == "scalar":
            if set(item) != {"kind", "name", "raw"}:
                raise ValueError(f"edits[{idx}] scalar must have keys kind, name, raw")
            prof_scalars = prof.scalars
            if not prof_scalars:
                raise ValueError(f"edits[{idx}] scalar edits are not supported on {prof.ecu_id}")
            sname = item["name"]
            if not isinstance(sname, str) or sname not in prof_scalars:
                raise ValueError(f"edits[{idx}] unknown scalar {sname!r} for {prof.ecu_id}")
            sp = prof_scalars[sname]
            nv = _require_int(item["raw"], f"edits[{idx}].raw")
            if sp.allowed is not None and nv not in sp.allowed:
                raise ValueError(f"edits[{idx}] {sname} raw 0x{nv:X} not in allowed {sp.allowed}")
            if sp.min_raw is not None and sp.max_raw is not None and not (sp.min_raw <= nv <= sp.max_raw):
                raise ValueError(
                    f"edits[{idx}] {sname} raw 0x{nv:X} outside [0x{sp.min_raw:X}, 0x{sp.max_raw:X}]"
                )
            if _write_unit(sp.offset, sp.elem_bytes, nv, sname):
                changed_scalars += 1
        else:
            raise ValueError(
                f"edits[{idx}] unsupported kind {kind!r}; expected cell, scale, offset, or scalar"
            )

    if prof.scalar_constraints and touched_bytes:
        prof_scalars = prof.scalars
        for hi_name, lo_name, strict in prof.scalar_constraints:
            sp_hi = prof_scalars[hi_name]
            sp_lo = prof_scalars[lo_name]
            span = set(range(sp_hi.offset, sp_hi.offset + sp_hi.elem_bytes)) | set(
                range(sp_lo.offset, sp_lo.offset + sp_lo.elem_bytes)
            )
            if not (span & touched_bytes):
                continue
            v_hi = _read_elem(out, sp_hi.offset, sp_hi.elem_bytes)
            v_lo = _read_elem(out, sp_lo.offset, sp_lo.elem_bytes)
            if not ((v_hi > v_lo) if strict else (v_hi >= v_lo)):
                op = ">" if strict else ">="
                raise ValueError(
                    f"scalar ordering violated: {hi_name} ({v_hi}) must be {op} {lo_name} ({v_lo}) "
                    "(inverse-RPM crank period: larger raw = lower RPM)"
                )

    repaired = repair_checksum(bytes(out))
    allowed = touched_bytes | {CHECKSUM_OFFSET, CHECKSUM_OFFSET + 1}
    diff_offsets = [i for i, (a, b) in enumerate(zip(data, repaired, strict=True)) if a != b]
    unexpected = [i for i in diff_offsets if i not in allowed]
    if unexpected:
        raise ValueError(f"internal guard: unexpected byte change at 0x{unexpected[0]:05X}")
    if repaired == data and not rep.ok:
        raise ValueError("internal guard: checksum repair failed")

    after = verify_image(repaired)
    if not after.ok or after.checksum is None:
        raise ValueError(f"internal guard: repaired image failed verify ({after.blocked_reason})")

    cs_before = f"0x{rep.checksum['stored']:04X}"
    cs_after = f"0x{after.checksum['stored']:04X}"
    return BuildResult(
        source_sha256=src_sha,
        output_sha256=hashlib.sha256(repaired).hexdigest(),
        output_bytes=repaired,
        ecu_id=prof.ecu_id,
        model=prof.model,
        changed_bytes=len(diff_offsets),
        changed_cells=changed_cells,
        changed_scalars=changed_scalars,
        checksum_before=cs_before,
        checksum_after=cs_after,
        checksum_updated=cs_before != cs_after,
        byte_identical_to_source=repaired == data,
    )


# --- TunerPro 1.60 XDF export -------------------------------------------


def _xdf_axis_xml(
    axis_id: str, off: int, count: int, bits: int, unit: str, eq: str, dec: int, *, is_row: bool
) -> str:
    dims = f'mmedrowcount="{count}" mmedcolcount="1"' if is_row else f'mmedrowcount="1" mmedcolcount="{count}"'
    return "\n".join((
        f'    <XDFAXIS id="{axis_id}" uniqueid="0x0">',
        f'      <EMBEDDEDDATA mmedtypeflags="0x0" mmedaddress="0x{off:X}" '
        f'mmedelementsizebits="{bits}" {dims} mmedmajorstridebits="{bits}" '
        'mmedminorstridebits="0" />',
        f"      <units>{_xml_escape(unit)}</units>",
        f"      <indexcount>{count}</indexcount>",
        f"      <decimalpl>{dec}</decimalpl>",
        '      <embedinfo type="1" />',
        f'      <MATH equation="{_xml_escape(eq)}"><VAR id="X" /></MATH>',
        "    </XDFAXIS>",
    ))


def export_xdf(raw: bytes, *, title: str | None = None, all_maps: bool = False) -> str:
    """Emit a TunerPro 1.60 XDF from validated runtime descriptors of a 1 MiB image."""
    data = bytes(raw)
    rep = verify_image(data)
    if not rep.layout_ok or rep.profile is None:
        raise ValueError(f"XDF export refused: {rep.blocked_reason}")
    prof = rep.profile
    resolved, _, _ = _resolve_maps(data, prof)
    hdr_title = title or f"Suzuki Denso M32R {prof.ecu_id} - {prof.model}"
    desc = (
        f"Generated offline from validated Denso descriptors for {prof.ecu_id} "
        f"({prof.model}, {prof.part_hint}, SHA-256 {rep.sha256[:16]}). "
        "Repair 0xFFFF8 BE16 checksum (sum16 == 0x5AA5, suzuki_denso_m32r) after editing. "
        f"Offline only; hardware_tested=false. Source: {UPSTREAM_SOURCE} ({UPSTREAM_LICENSE})."
    )
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<XDFFORMAT version="1.60">',
        "  <XDFHEADER>",
        "    <flags>0x1</flags>",
        "    <fileversion>1.0</fileversion>",
        f"    <deftitle>{_xml_escape(hdr_title)}</deftitle>",
        f"    <description>{_xml_escape(desc)}</description>",
        "    <author>GuzziOnBoard (from BusaECUeditor@0a6088e1, GPL-3.0-or-later)</author>",
        '    <BASEOFFSET offset="0" subtract="0" />',
        '    <DEFAULTS datasizeinbits="8" sigdigits="2" outputtype="1" '
        'signed="0" lsbfirst="0" float="0" />',
        f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{FLASH_SIZE:X}" '
        'regioncolor="0x0" regionflags="0x0" name="P-Flash" desc="Renesas M32R 1 MiB" />',
        "  </XDFHEADER>",
    ]
    z_eq_map = {
        "fuel_iap": ("X/24", 2),
        "fuel_tps": ("X/24", 2),
        "ign": ("X*0.4-12.5", 2),
        "stp_open": ("X*100/255", 1),
        "stp_fuel": ("X*100/128", 1),
        "inj_bal": ("X*100/32768", 1),
    }
    seen_z: set[int] = set()
    uid = 0x300
    for rm in resolved.values():
        if not all_maps and not rm.compact:
            continue
        if rm.z_offset in seen_z:
            continue
        seen_z.add(rm.z_offset)
        uid += 1
        z_eq, z_dec = z_eq_map[rm.category]
        x_eq = "X/450" if rm.x_decreasing else "(X-14080)*125/51455"
        bits = rm.elem_bytes * 8
        stride = rm.cols * bits
        lines.extend((
            f'  <XDFTABLE uniqueid="0x{uid:X}" flags="0x0">',
            f"    <title>{_xml_escape(rm.name)}</title>",
            f"    <description>desc 0x{rm.desc_offset:05X}, data 0x{rm.z_offset:05X}</description>",
            _xdf_axis_xml("x", rm.x_offset, rm.cols, rm.x_bits, rm.x_unit, x_eq, 1, is_row=False),
            _xdf_axis_xml("y", rm.y_offset, rm.rows, rm.y_bits, rm.y_unit, "X/2.56", 0, is_row=True),
            '    <XDFAXIS id="z">',
            f'      <EMBEDDEDDATA mmedtypeflags="0x0" mmedaddress="0x{rm.z_offset:X}" '
            f'mmedelementsizebits="{bits}" mmedrowcount="{rm.rows}" '
            f'mmedcolcount="{rm.cols}" mmedmajorstridebits="{stride}" mmedminorstridebits="0" />',
            f"      <units>{_xml_escape(rm.z_unit)}</units>",
            f"      <decimalpl>{z_dec}</decimalpl>",
            "      <outputtype>1</outputtype>",
            f'      <MATH equation="{z_eq}"><VAR id="X" /></MATH>',
            "    </XDFAXIS>",
            "  </XDFTABLE>",
        ))
    lines.append("</XDFFORMAT>")
    return "\n".join(lines) + "\n"


def format_report(info: dict[str, Any]) -> str:
    v = info["verification"]
    cs = v.get("checksum") or {}
    lines = [
        f"{info['path']}  ({v['size']} bytes, sha256 {v['sha256'][:16]})",
        f"  ecu_id={v['ecu_id'] or '-'}  model={v['model'] or '-'}  "
        f"part={v['part_hint'] or '-'}  evidence={v['evidence'] or '-'}",
        f"  layout_ok={v['layout_ok']}  maps={v['map_slots']} slots ({v['unique_maps']} unique)  "
        f"editable={v['editable']}",
    ]
    if cs:
        lines.append(
            f"  checksum @0xFFFF8={cs['stored']} expected={cs['computed']} "
            f"sum16={cs['sum16']} (target {cs['target']}, ok={cs['ok']})"
        )
    if v["blocked_reason"]:
        lines.append(f"  blocked: {v['blocked_reason']}")
    diags = info.get("diagnostics")
    if diags:
        lines.append(
            f"  part_string={diags['part_string_0x7d0f6']!r}  "
            f"k8_tos_bug={diags['k8_advsettings_tos_bug_bytes']}  "
            f"boostfuel_patch={diags['boostfuel_patch_region_populated']}"
        )
    lines.append("  hardware_tested=False  flash_ready=False")
    return "\n".join(lines)
