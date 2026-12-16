"""Offline Suzuki 256 KiB Denso SuperH (SH7052/SH7055) ``.bin`` support.

Clean-room reader, verifier, bounded map/scalar editor, and TunerPro 1.60 XDF
exporter for 256 KiB (``0x40000``) big-endian Renesas SuperH Denso P-Flash
dumps used on the Suzuki GSX1300R Hayabusa Gen 1 (2002-2007, 32-bit ECU) and
GSX-R1000 K5/K6 (2005-2006, ``32920-41G00`` / ``D47ASE02``).

Identity & layout
-----------------
Every supported 256 KiB image ends with::

    0x3FFF0..0x3FFF7  8-byte printable ASCII ECU ID (e.g. BB34BB51, BB34BB35, D47ASE02)
    0x3FFF8..0x3FFF9  u16be compensating checksum word
    0x3FFFA..0x3FFFF  six 0xFF filler bytes

Checksum (``suzuki_denso_sh``)
------------------------------
The whole-image unsigned big-endian 16-bit word sum over ``0x00000..0x3FFFF``
(including the compensating word at ``0x3FFF8``) equals ``0x5AA5`` modulo
``0x10000``.  Note that upstream ``BusaECUeditor`` omits Gen 1 checksum
verification/update (its Gen 1 export writes raw 262,144 bytes for Renesas FDT
without touching ``0x3FFF8``).  We verified the ``0x5AA5`` check directly in
the SH-2 ROM machine code (``0x66EE..0x674E`` in ``BB34BB51``/``BB34BB35``,
summing ``[0x00000, 0x28000)`` and ``[0x28000, 0x40000)`` into one 16-bit
accumulator; ``0x63E0..0x6440`` in ``D47ASE02``, summing ``[0x00000, 0x2C000)``
and ``[0x2C000, 0x40000)``) and across all three real factory dumps.

Descriptor-backed Gen 1 map table (upstream bug avoided)
--------------------------------------------------------
Hayabusa Gen 1 stores 20-byte :mod:`guzzionboard.denso_lookup` 3-D descriptors
contiguously inside the ``0x28000`` lookup table:

* 32 fuel maps at ``0x28304..0x28583`` (``kind=0x2A``, ``u16be`` X/Y/Z):
  Map A and Map B, each 4 cylinders x {IAP 21x43, TPS 23x43, idle-IAP 15x8,
  idle-TPS 13x8}.
* 16 ignition maps at ``0x28818..0x28957`` (``kind=0x29``, ``u16be`` X/Y,
  ``u8`` Z): Map A and Map B, each 4 gear groups (1, 2, 3-4, 5-6) x pair (a, b),
  23x36.
* 1 ignition coil dwell map at ``0x28980`` (``kind=0x25``, ``u8`` battery-raw
  X, ``u16be`` RPM Y, ``u8`` raw dwell Z, 9x18, ``z=0x3686E``).

Reading addresses directly from the ROM descriptors avoids an upstream
``BusaECUeditor`` ``G1/Fuelmap.vb:454`` address bug that hardcoded
``idle_MapAddr1 = &H2DA6C`` instead of the real ``desc@0x283F4`` data address
``0x2DAC6`` (``0x5A`` bytes early, overlapping ``fuel_iap_idle_a_cyl4`` and
both axes of ``fuel_tps_idle_a_cyl1``), as well as the ``RowCount = 42`` UI
clamp on 43-row fuel maps.

Provenance & boundaries
-----------------------
* Derived clean-room from ``mkorkalo/BusaECUeditor`` commit
  ``0a6088e128c1887bb014619a1179b83d26cd3e61`` (``GPL-3.0-or-later``).
* ``D47ASE02`` (``32920-41G00``, GSX-R1000 K5/K6) is verified against the pinned
  public reference dump in ``tests/test_denso_lookup.py`` (SHA-256
  ``266a52a9896cf7344a3c413cf157294d5b240e8ee6380967f090cf2fd1a2480a``) and
  exposes 61 SH-2-verified descriptors plus 10 pure calibration scalars (see
  ``docs/SUZUKI_DENSO_SH.md``).
* Zero firmware binaries, zero Renesas FDT/FTDI/serial flashing code, zero
  binary code patches (e.g. ``G1BusaShifter2.bin``), and zero opcode/bypass
  patches (e.g. ``0x7650``, ``0x8846``, ``0xE95A``, ``0x10A4A``, ``0x10A8F``,
  ``0x28BD4``, ``0xDA42``, ``0xDAAA``) are bundled or applied.
* Offline only (``flash_ready = False``, ``hardware_tested = False``).
"""
from __future__ import annotations

import hashlib
import math
import struct
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

from . import denso_lookup as _dl
from .suzuki_denso import (
    RPM_LIMIT_NUMERATOR,
    UPSTREAM_COMMIT,
    UPSTREAM_LICENSE,
    UPSTREAM_SOURCE,
    _xdf_axis_xml,
)

FLASH_SIZE = 0x40000
ECU_ID_OFFSET = 0x3FFF0
ECU_ID_LEN = 8
CHECKSUM_OFFSET = 0x3FFF8
TAIL_FF_OFFSET = 0x3FFFA
TAIL_FF_LEN = 6
CHECKSUM_TARGET = 0x5AA5
DESC_STRIDE_3D = _dl.SIZE_3D  # 20 bytes

UPSTREAM_EU_SHA256 = (
    "295e56a3e724d029c768c260f81f87ef6109991e438a21d240de7178df5c315e"
)
UPSTREAM_US_SHA256 = (
    "b3fd1e6b2adbf6f9af7db528995016c563063e3a697b4609948b1c873dc022f9"
)
REF_41G00_SHA256 = (
    "266a52a9896cf7344a3c413cf157294d5b240e8ee6380967f090cf2fd1a2480a"
)
STOCK_G1_CODE_SHA256_PREFIX = "27947a0d30b7e64c"
STOCK_41G00_CODE_SHA256_PREFIX = "63f5530c5a9659af"

# IgnitionMap_Load (G1/Ignitionmap.vb:52-54): _ignDiv = 256, _ignMul = 66, _ignSub = 0.
IGN_NUMERATOR = 66.0
IGN_DENOMINATOR = 256.0
IGN_RAW_DELTA_MAX = 39  # +/- 10.05 deg at 66/256 deg/raw

SCALE_PCT_BOUNDS: dict[str, tuple[float, float]] = {
    "fuel_iap": (-30.0, 50.0),
    "fuel_tps": (-30.0, 50.0),
    "fuel_iap_idle": (-30.0, 50.0),
    "fuel_tps_idle": (-30.0, 50.0),
    "ign_dwell": (-20.0, 20.0),
}


@dataclass(frozen=True)
class EcuProfile:
    ecu_id: str
    family: str
    model: str
    part_hint: str
    lookup_table_offset: int
    fuel_desc_start: int
    ign_desc_start: int
    dwell_desc_offset: int
    evidence: str
    fuel_rows: int = 43
    ign_layout: str = "g1_pair"  # "g1_pair" (16 maps) | "k5_4cyl" (28 maps)
    ign_raw_only: bool = False
    mcu: str = "SH7052"
    fuel_cut_mode_offset: int = 0x29586
    stock_code_sha256_prefix: str = STOCK_G1_CODE_SHA256_PREFIX

    @property
    def scalars(self) -> dict[str, "ScalarSpec"]:
        return _FAMILY_SCALARS[self.family]

    @property
    def scalar_constraints(self) -> tuple[tuple[str, str, bool], ...]:
        return _FAMILY_SCALAR_CONSTRAINTS.get(self.family, ())


PROFILES: dict[str, EcuProfile] = {p.ecu_id: p for p in (
    EcuProfile(
        "BB34BB51", "hayabusa_gen1", "GSX1300R Hayabusa Gen 1 2002-2007 (EU)",
        "32920-24FG0", 0x28000, 0x28304, 0x28818, 0x28980, "upstream-binary-checked",
    ),
    EcuProfile(
        "BB34BB35", "hayabusa_gen1", "GSX1300R Hayabusa Gen 1 2002-2007 (US)",
        "32920-24FK0", 0x28000, 0x28304, 0x28818, 0x28980, "upstream-binary-checked",
    ),
    EcuProfile(
        "D47ASE02", "gsxr1000_k5", "GSX-R1000 K5/K6 2005-2006",
        "32920-41G00", 0x2C000, 0x2C788, 0x2C1C0, 0x2C418, "sh2-disasm+real-bin",
        fuel_rows=46, ign_layout="k5_4cyl", ign_raw_only=True, mcu="SH7055",
        fuel_cut_mode_offset=0x3E40C,
        stock_code_sha256_prefix=STOCK_41G00_CODE_SHA256_PREFIX,
    ),
)}

CHECKSUM_ONLY_MODELS: dict[str, str] = {}
CHECKSUM_KNOWN_IDS: frozenset[str] = frozenset(PROFILES) | frozenset(CHECKSUM_ONLY_MODELS)


@dataclass(frozen=True)
class ScalarSpec:
    name: str
    offset: int
    elem_bytes: int
    kind: str  # "rpm_inv" | "enum" | "tps_byte" | "temp_f_to_c" | "rpm_x100"
    allowed: tuple[int, ...] | None = None
    min_raw: int | None = None
    max_raw: int | None = None
    labels: dict[int, str] | None = None
    note: str = ""


# Pure calibration scalars for Hayabusa Gen 1 (BB34BB51 / BB34BB35), all inside
# 0x28000..0x3FFEF and verified disjoint from all 140 Denso descriptors.
# Excludes all code-region (<0x28000) patches, emission/sensor/antitheft toggles,
# gearing/speed-limiter removal tables, and 0x32A3F (which is cell [6] of the
# 1x7 2-D descriptor at 0x28708, z=0x32A39).
GEN1_SCALARS: dict[str, ScalarSpec] = {s.name: s for s in (
    ScalarSpec("fuel_rpm_cut_0", 0x29576, 2, "rpm_inv", min_raw=1200, max_raw=1600,
               note="Primary fuel limiter stage 0 (15e6/raw; stock 1389 ~ 10799 RPM)."),
    ScalarSpec("fuel_rpm_cut_1", 0x29578, 2, "rpm_inv", min_raw=1200, max_raw=1600,
               note="Primary fuel limiter stage 1 (15e6/raw; stock 1376 ~ 10901 RPM)."),
    ScalarSpec("fuel_rpm_cut_2", 0x2957A, 2, "rpm_inv", min_raw=1200, max_raw=1600,
               note="Primary fuel limiter stage 2 (15e6/raw; stock 1363 ~ 11005 RPM)."),
    ScalarSpec("fuel_rpm_cut_3", 0x2957C, 2, "rpm_inv", min_raw=1200, max_raw=1600,
               note="Primary fuel limiter stage 3 (15e6/raw; stock 1351 ~ 11103 RPM)."),
    ScalarSpec("fuel_rpm_cut_4", 0x2957E, 2, "rpm_inv", min_raw=1200, max_raw=1600,
               note="Primary fuel limiter stage 4 (15e6/raw; stock 1402 ~ 10699 RPM)."),
    ScalarSpec("fuel_rpm_cut_5", 0x29580, 2, "rpm_inv", min_raw=1200, max_raw=1600,
               note="Primary fuel limiter stage 5 (15e6/raw; stock 1389 ~ 10799 RPM)."),
    ScalarSpec("fuel_cut_mode", 0x29586, 1, "enum", allowed=(0x80, 0xFF),
               labels={0x80: "soft+hard", 0xFF: "hard-cut"},
               note=(
                   "Fuel RPM limiter cut style byte (0x80 stock). Touches 1 byte only so "
                   "adjacent 0x29587 (stock 0x12) is preserved (upstream Limiters.vb:164 "
                   "wrote a 16-bit word 0x0080/0x00FF across both bytes)."
               )),
    ScalarSpec("iap_tps_switch_tps", 0x294FC, 1, "tps_byte", min_raw=55, max_raw=180,
               note="IAP-to-TPS fuel map switching TPS threshold (stock 73 ~ 11.2% TPS)."),
    ScalarSpec("clt_min", 0x295DF, 1, "temp_f_to_c", min_raw=100, max_raw=230,
               note="Minimum coolant temperature threshold (stock 176 ~ 80.0 C)."),
    ScalarSpec("solenoid_on_low", 0x32C78, 1, "rpm_x100", min_raw=1, max_raw=100,
               note="Airbox/auxiliary solenoid on-low RPM (raw*100; stock 5 = 500 RPM)."),
    ScalarSpec("solenoid_on_high", 0x32C79, 1, "rpm_x100", min_raw=1, max_raw=100,
               note="Airbox/auxiliary solenoid on-high RPM (raw*100; stock 8 = 800 RPM)."),
    ScalarSpec("solenoid_off_low", 0x32C7A, 1, "rpm_x100", min_raw=1, max_raw=100,
               note="Airbox/auxiliary solenoid off-low RPM (raw*100; stock 22 = 2200 RPM)."),
    ScalarSpec("solenoid_off_high", 0x32C7B, 1, "rpm_x100", min_raw=1, max_raw=100,
               note="Airbox/auxiliary solenoid off-high RPM (raw*100; stock 25 = 2500 RPM)."),
    ScalarSpec("clutch_use_neutral_map", 0x2940C, 1, "enum", allowed=(0x00, 0x01),
               labels={0x01: "neutral maps when clutch pulled", 0x00: "gear maps when clutch pulled"},
               note="Clutch-lever map selection flag from G1/Advsettings.vb:536 (0x01 stock)."),
)}

# Pure calibration scalars for GSX-R1000 K5/K6 (D47ASE02, 32920-41G00), all inside
# 0x2C000..0x3FFEF, verified disjoint from all 145 Denso descriptors and traced in
# SH-2 ROM code (0x13CE4..0x13E98 limiter state machine; 0x0C640 numerator
# 0xE4E1C000 = 15_000_000 << 8; 0x10D0E..0x119CE ignition selectors).
# Excludes 0x3E40E (global limiter enable 0xFF), 0x3E410.. (gear/speed/ign limiter
# words), 0x2CF5D (map A/B override), 0x33D42 (single-cyl/fixed test mode), and
# 0x33D48..0x33D4D (gear-to-ignition-group selectors).
GSXR1000_K5_SCALARS: dict[str, ScalarSpec] = {s.name: s for s in (
    ScalarSpec("fuel_rpm_cut_0", 0x3E3FC, 2, "rpm_inv", min_raw=950, max_raw=1400,
               note="Mode 1 soft-cut OFF crank period (15e6/raw; stock 1134 ~ 13228 RPM)."),
    ScalarSpec("fuel_rpm_cut_1", 0x3E3FE, 2, "rpm_inv", min_raw=950, max_raw=1400,
               note="Mode 1 soft-cut ON crank period (15e6/raw; stock 1132 ~ 13251 RPM)."),
    ScalarSpec("fuel_rpm_cut_2", 0x3E400, 2, "rpm_inv", min_raw=950, max_raw=1400,
               note="Mode 1 hard-cut OFF crank period (15e6/raw; stock 1130 ~ 13274 RPM)."),
    ScalarSpec("fuel_rpm_cut_3", 0x3E402, 2, "rpm_inv", min_raw=950, max_raw=1400,
               note="Mode 1 hard-cut ON crank period (15e6/raw; stock 1128 ~ 13298 RPM)."),
    ScalarSpec("fuel_rpm_cut_4", 0x3E404, 2, "rpm_inv", min_raw=950, max_raw=1400,
               note="Mode 2 hard-only OFF crank period (15e6/raw; stock 1132 ~ 13251 RPM)."),
    ScalarSpec("fuel_rpm_cut_5", 0x3E406, 2, "rpm_inv", min_raw=950, max_raw=1400,
               note="Mode 2 hard-only ON crank period (15e6/raw; stock 1128 ~ 13298 RPM)."),
    ScalarSpec("fuel_rpm_cut_neutral_off", 0x3E408, 2, "rpm_inv", min_raw=950, max_raw=1400,
               note="Mode 3 (neutral/GPS fault/clutch-in) hard-cut OFF (stock 1167 ~ 12853 RPM)."),
    ScalarSpec("fuel_rpm_cut_neutral_on", 0x3E40A, 2, "rpm_inv", min_raw=950, max_raw=1400,
               note="Mode 3 (neutral/GPS fault/clutch-in) hard-cut ON (stock 1163 ~ 12898 RPM)."),
    ScalarSpec("fuel_cut_mode", 0x3E40C, 1, "enum", allowed=(0x80, 0xFF),
               labels={0x80: "soft+hard", 0xFF: "hard-cut"},
               note=(
                   "Fuel RPM limiter cut style byte (0x13D2A cmp/eq #0x80 -> mode 1, else "
                   "mode 2; 0x80 stock). Touches 1 byte only so adjacent 0x3E40D (stock "
                   "0x12, read by 7 separate SH-2 sites) is preserved."
               )),
    ScalarSpec("clutch_use_neutral_map", 0x33D47, 1, "enum", allowed=(0x00, 0x01),
               labels={0x01: "neutral maps when clutch pulled", 0x00: "gear maps when clutch pulled"},
               note="Clutch-lever ignition map selection flag (0x01 stock; SH-2 0x10D0E..0x119CE)."),
)}

_FAMILY_SCALARS: dict[str, dict[str, ScalarSpec]] = {
    "hayabusa_gen1": GEN1_SCALARS,
    "gsxr1000_k5": GSXR1000_K5_SCALARS,
}

# (higher_raw, lower_raw, strict): inverse-RPM crank period ordering (larger raw = lower RPM).
_FAMILY_SCALAR_CONSTRAINTS: dict[str, tuple[tuple[str, str, bool], ...]] = {
    "gsxr1000_k5": (
        ("fuel_rpm_cut_0", "fuel_rpm_cut_1", True),
        ("fuel_rpm_cut_1", "fuel_rpm_cut_2", False),
        ("fuel_rpm_cut_2", "fuel_rpm_cut_3", True),
        ("fuel_rpm_cut_4", "fuel_rpm_cut_5", True),
        ("fuel_rpm_cut_neutral_off", "fuel_rpm_cut_neutral_on", True),
    ),
}

NOT_CLAIMED: dict[str, str] = {
    "ECU flashing / Renesas FDT transport": (
        "Offline only. No Renesas FDT, FTDI/D2XX, serial, or K-line boot transport is "
        "opened, and no physical Suzuki ECU has been flashed (hardware_tested=false)."
    ),
    "no bundled firmware binaries": (
        "Zero real 256 KiB Suzuki Denso SH binaries are redistributed in this repository. "
        "BB34BB51 and BB34BB35 were checked against mkorkalo/BusaECUeditor@0a6088e1; "
        "D47ASE02 was checked against the pinned 32920-41G00.bin reference digest in "
        "tests/test_denso_lookup.py. Unit tests run on synthetic fixtures."
    ),
    "D47ASE02 (32920-41G00) unverified tables & scaling": (
        "D47ASE02 exposes 61 SH-2-xref-verified descriptors (32 fuel, 28 ignition, 1 dwell) "
        "and 10 pure calibration scalars inside [0x2C000, 0x3FFF0). Ignition Z values remain "
        "raw u8 counts (not converted to deg BTDC; stock range 46..250 vs Gen 1 35..136). "
        "Unlabeled 3-D descriptors (0x2C74C, 0x2C760, 0x2C774, 0x2CA08), global limiter "
        "enable 0x3E40E, gear/speed/ignition limiter words 0x3E410.., map-bank override "
        "0x2CF5D, ignition mode byte 0x33D42, and gear-group bytes 0x33D48..0x33D4D remain "
        "excluded."
    ),
    "no opcode or binary patch injection": (
        "Binary code patches (G1BusaShifter2.bin), code-region (<0x28000) opcode edits "
        "(0x7650 antitheft, 0x8846 IAP range, 0xE95A, 0x10A4A/0x10A8F solenoid TPS, "
        "0xDA42/0xDAAA injector immediates), IAT disable (0x28BD4), and gear/top-speed "
        "limiter tables (0x29588..0x295B7) are not bundled or applied."
    ),
    "16-bit 1999-2001 Gen 1 & other sizes": (
        "1999-2001 16-bit Hayabusa ECUs, 1 MiB M32R ECUs (use suzuki-denso), and "
        "2 MiB RH850 ECUs (32920-10L* / 32990-48L*, use suzuki-denso-rh850) are "
        "refused by this module."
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
    return len(set(bytes(raw[:0x100]))) > 1


def checksum_record(raw: bytes | bytearray | memoryview) -> dict[str, Any] | None:
    """Compute the Suzuki 256 KiB Denso SH ``0x3FFF8`` sum-to-``0x5AA5`` record."""
    if not is_candidate(raw):
        return None
    buf = bytes(raw)
    eid = extract_ecu_id(buf)
    stored = struct.unpack_from(">H", buf, CHECKSUM_OFFSET)[0]
    total = sum(struct.unpack(f">{FLASH_SIZE // 2}H", buf)) & 0xFFFF
    body_sum = (total - stored) & 0xFFFF
    expected = (CHECKSUM_TARGET - body_sum) & 0xFFFF
    prof = PROFILES.get(eid)
    model = prof.model if prof else CHECKSUM_ONLY_MODELS[eid]
    return {
        "algorithm": "suzuki_denso_sh",
        "ecu_id": eid,
        "model": model,
        "checksum_offset": CHECKSUM_OFFSET,
        "stored": stored,
        "computed": expected,
        "sum16": total,
        "target": CHECKSUM_TARGET,
        "ok": total == CHECKSUM_TARGET,
    }


def repair_checksum(raw: bytes | bytearray | memoryview) -> bytes:
    """Return a copy with ``0x3FFF8`` set so the whole-image BE16 sum is ``0x5AA5``."""
    buf = bytes(raw)
    rec = checksum_record(buf)
    if rec is None or rec["ok"]:
        return buf
    out = bytearray(buf)
    struct.pack_into(">H", out, CHECKSUM_OFFSET, int(rec["computed"]))
    return bytes(out)


# --- descriptor resolution & scaling ------------------------------------


def _read_elem(data: bytes | bytearray, off: int, elem_bytes: int) -> int:
    if elem_bytes == 1:
        return data[off]
    return int(struct.unpack_from(">H", data, off)[0])


def _round_half_away(value: float) -> int:
    if value >= 0.0:
        return int(math.floor(value + 0.5))
    return int(math.ceil(value - 0.5))


def _tps_byte_pct(raw_byte: int) -> float:
    return round(min(100.0, max(0.0, ((raw_byte - 55.0) / 201.0) * 125.0)), 1)


def raw_to_display(category: str, raw: int, *, ign_raw_only: bool = False) -> float:
    if category == "ign":
        if ign_raw_only:
            return float(raw)
        return round(raw * IGN_NUMERATOR / IGN_DENOMINATOR, 2)
    if category == "ign_dwell":
        return float(raw)
    return round(raw / 24.0, 2)


def _axis_x_display(category: str, x_decreasing: bool, raw: int) -> float:
    if category == "ign_dwell":
        return float(raw)
    if x_decreasing:
        return round(raw / 256.0, 1)
    return _tps_byte_pct(raw >> 8)


def _axis_y_display(raw: int) -> float:
    return round(raw / 2.56, 0)


@dataclass(frozen=True)
class ResolvedMap:
    name: str
    category: str  # fuel_iap | fuel_tps | fuel_iap_idle | fuel_tps_idle | ign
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


def _iter_profile_slots(
    prof: EcuProfile,
) -> list[tuple[str, str, int, int, int, int, bool, bool]]:
    """Return ``(name, category, desc_off, exp_kind, exp_cols, exp_rows, x_dec, compact)``."""
    slots: list[tuple[str, str, int, int, int, int, bool, bool]] = []
    f_idx = 0
    for bank, is_compact in (("a", True), ("b", False)):
        for cat, cols, rows, x_dec in (
            ("fuel_iap", 21, prof.fuel_rows, True),
            ("fuel_tps", 23, prof.fuel_rows, False),
            ("fuel_iap_idle", 15, 8, True),
            ("fuel_tps_idle", 13, 8, False),
        ):
            for cyl in range(1, 5):
                slots.append((
                    f"{cat}_{bank}_cyl{cyl}",
                    cat,
                    prof.fuel_desc_start + f_idx * DESC_STRIDE_3D,
                    0x2A,
                    cols,
                    rows,
                    x_dec,
                    is_compact,
                ))
                f_idx += 1

    i_idx = 0
    if prof.ign_layout == "k5_4cyl":
        ign_suffixes = (
            "n_cyl14", "n_cyl23",
            *(f"{gear}_cyl{cyl}" for gear in ("g12", "g34", "g56") for cyl in range(1, 5)),
        )
    else:
        ign_suffixes = tuple(
            f"{gear}_{pair}" for gear in ("g1", "g2", "g34", "g56") for pair in ("a", "b")
        )
    for bank, is_compact in (("a", True), ("b", False)):
        for suffix in ign_suffixes:
            slots.append((
                f"ign_{bank}_{suffix}",
                "ign",
                prof.ign_desc_start + i_idx * DESC_STRIDE_3D,
                0x29,
                23,
                36,
                False,
                is_compact,
            ))
            i_idx += 1

    # Ignition coil dwell (G1/Advsettings.vb:104, 498-520): asymmetric kind=0x25
    # (8-bit battery-voltage X x 16-bit RPM Y, u8 raw dwell Z; stock z+27 == 101).
    slots.append((
        "ign_dwell",
        "ign_dwell",
        prof.dwell_desc_offset,
        0x25,
        9,
        18,
        False,
        True,
    ))
    return slots


def _axis_monotonic(vals: list[int], *, decreasing: bool) -> bool:
    if len(vals) < 2:
        return True
    if decreasing:
        return all(vals[i] >= vals[i + 1] for i in range(len(vals) - 1)) and vals[0] > vals[-1]
    return all(vals[i] <= vals[i + 1] for i in range(len(vals) - 1)) and vals[0] < vals[-1]


def _resolve_maps(
    data: bytes, prof: EcuProfile
) -> tuple[dict[str, ResolvedMap], str]:
    resolved: dict[str, ResolvedMap] = {}
    used_spans: list[tuple[int, int, str]] = []
    cal_lo = prof.lookup_table_offset
    cal_hi = ECU_ID_OFFSET

    for name, cat, desc_off, exp_kind, exp_cols, exp_rows, x_dec, compact in _iter_profile_slots(prof):
        try:
            entry = _dl.read_entry(data, desc_off)
        except _dl.DensoLayoutError as exc:
            return {}, f"invalid descriptor for {name} at 0x{desc_off:05X}: {exc}"
        if not entry.is_3d or entry.y_address is None or entry.y_bits is None:
            return {}, f"{name} descriptor at 0x{desc_off:05X} is not 3-D"
        if entry.kind != exp_kind:
            return {}, (
                f"{name} descriptor at 0x{desc_off:05X} kind 0x{entry.kind:02X} "
                f"!= expected 0x{exp_kind:02X}"
            )
        if (entry.cols, entry.rows) != (exp_cols, exp_rows):
            return {}, (
                f"{name} descriptor at 0x{desc_off:05X} shape {entry.cols}x{entry.rows} "
                f"!= expected {exp_cols}x{exp_rows}"
            )
        elem_bytes = entry.z_bits // 8
        z_end = entry.z_address + entry.rows * entry.cols * elem_bytes
        x_end = entry.x_address + entry.cols * (entry.x_bits // 8)
        y_end = entry.y_address + entry.rows * (entry.y_bits // 8)
        for label, lo, hi in (("x", entry.x_address, x_end), ("y", entry.y_address, y_end), ("z", entry.z_address, z_end)):
            if lo < cal_lo or hi > cal_hi:
                return {}, (
                    f"{name} {label} span [0x{lo:05X}, 0x{hi:05X}) falls outside "
                    f"calibration region [0x{cal_lo:05X}, 0x{cal_hi:05X})"
                )
        for lo, hi, other in used_spans:
            if not (z_end <= lo or entry.z_address >= hi):
                return {}, (
                    f"{name} z span [0x{entry.z_address:05X}, 0x{z_end:05X}) "
                    f"overlaps {other} [0x{lo:05X}, 0x{hi:05X})"
                )
        for sp in prof.scalars.values():
            sp_hi = sp.offset + sp.elem_bytes
            if not (z_end <= sp.offset or entry.z_address >= sp_hi):
                return {}, f"{name} z span overlaps scalar {sp.name} at 0x{sp.offset:05X}"
        x_vals = [
            _read_elem(data, entry.x_address + i * (entry.x_bits // 8), entry.x_bits // 8)
            for i in range(entry.cols)
        ]
        y_vals = [
            _read_elem(data, entry.y_address + i * (entry.y_bits // 8), entry.y_bits // 8)
            for i in range(entry.rows)
        ]
        if not _axis_monotonic(x_vals, decreasing=x_dec):
            direction = "decreasing" if x_dec else "increasing"
            return {}, f"{name} x-axis at 0x{entry.x_address:05X} is not monotonic {direction}"
        if not _axis_monotonic(y_vals, decreasing=False):
            return {}, f"{name} y-axis at 0x{entry.y_address:05X} is not monotonic increasing"

        used_spans.append((entry.z_address, z_end, name))
        resolved[name] = ResolvedMap(
            name=name,
            category=cat,
            desc_offset=desc_off,
            z_offset=entry.z_address,
            x_offset=entry.x_address,
            y_offset=entry.y_address,
            rows=entry.rows,
            cols=entry.cols,
            elem_bytes=elem_bytes,
            x_bits=entry.x_bits,
            y_bits=entry.y_bits,
            z_unit=(
                "raw" if (cat == "ign_dwell" or (cat == "ign" and prof.ign_raw_only))
                else ("deg BTDC" if cat == "ign" else "raw/24")
            ),
            x_unit="battery raw" if cat == "ign_dwell" else ("IAP raw/256" if x_dec else "TPS %"),
            y_unit="RPM",
            x_decreasing=x_dec,
            compact=compact,
        )
    return resolved, ""


def _profile_diagnostics(
    data: bytes, prof: EcuProfile, resolved: dict[str, ResolvedMap]
) -> dict[str, Any]:
    code_prefix = hashlib.sha256(data[: prof.lookup_table_offset]).hexdigest()[:16]
    m_off = prof.fuel_cut_mode_offset
    b_mode = data[m_off]
    b_adj = data[m_off + 1]
    pair_diffs = 0
    for name, rm_a in resolved.items():
        if "_a_" in name:
            rm_b = resolved.get(name.replace("_a_", "_b_", 1))
            if rm_b is not None:
                za = data[rm_a.z_offset : rm_a.z_offset + rm_a.byte_size]
                zb = data[rm_b.z_offset : rm_b.z_offset + rm_b.byte_size]
                if za != zb:
                    pair_diffs += 1
    if prof.family == "gsxr1000_k5":
        return {
            "code_sha256_prefix": code_prefix,
            "matches_stock_code": code_prefix == prof.stock_code_sha256_prefix,
            "fuel_cut_mode_word_0x3E40C": f"0x{b_mode:02X}{b_adj:02X}",
            "fuel_cut_mode_adjacent_byte_0x12": b_adj == 0x12,
            "map_ab_mode_0x2CF5D": f"0x{data[0x2CF5D]:02X}",
            "ign_gear_groups_0x33D48": list(data[0x33D48:0x33D4E]),
            "map_a_vs_b_differing_tables": pair_diffs,
        }
    word_bug = b_mode == 0x00 and b_adj in (0x80, 0xFF)
    idle_tps_a1 = resolved.get("fuel_tps_idle_a_cyl1")
    return {
        "code_sha256_prefix": code_prefix,
        "matches_stock_g1_code": code_prefix == prof.stock_code_sha256_prefix,
        "fuel_cut_mode_word_0x29586": f"0x{b_mode:02X}{b_adj:02X}",
        "limiters_vb_word_write_detected": word_bug,
        "fuel_tps_idle_a_cyl1_z_offset": f"0x{idle_tps_a1.z_offset:05X}" if idle_tps_a1 else None,
        "map_a_vs_b_differing_tables": pair_diffs,
    }


def _descriptor_summary(data: bytes) -> dict[str, Any] | None:
    try:
        desc = _dl.describe(data)
    except _dl.DensoLayoutError:
        return None
    return {
        "lookup_table_offset": f"0x{desc['lookup_table_offset']:05X}",
        "descriptors": desc["descriptors"],
        "maps_3d": desc["maps_3d"],
        "maps_2d": desc["maps_2d"],
        "overlapping_data": desc["data_regions_overlap"],
    }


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
    map_count: int
    hardware_tested: bool = False

    def as_dict(self) -> dict[str, Any]:
        cs_out = None
        if self.checksum is not None:
            cs_out = {
                "algorithm": "suzuki_denso_sh",
                "checksum_offset": f"0x{CHECKSUM_OFFSET:05X}",
                "stored": f"0x{self.checksum['stored']:04X}",
                "computed": f"0x{self.checksum['computed']:04X}",
                "sum16": f"0x{self.checksum['sum16']:04X}",
                "target": f"0x{CHECKSUM_TARGET:04X}",
                "ok": bool(self.checksum["ok"]),
            }
        model = (
            self.profile.model
            if self.profile is not None
            else CHECKSUM_ONLY_MODELS.get(self.ecu_id)
        )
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
            "model": model,
            "part_hint": self.profile.part_hint if self.profile else None,
            "evidence": self.profile.evidence if self.profile else (
                "checksum-only" if self.ecu_id in CHECKSUM_ONLY_MODELS else None
            ),
            "checksum": cs_out,
            "map_count": self.map_count,
            "flash_ready": False,
            "hardware_tested": self.hardware_tested,
        }


def verify_image(raw: bytes) -> VerifyReport:
    """Validate size, known ECU ID, ``0x5AA5`` checksum, and profile descriptors."""
    data = bytes(raw)
    sha = hashlib.sha256(data).hexdigest()
    size = len(data)
    if size != FLASH_SIZE:
        return VerifyReport(
            False, False, False,
            f"expected exact 262,144-byte image (got {size} bytes)",
            size, sha, "", None, None, 0,
        )
    eid = extract_ecu_id(data)
    if not eid:
        return VerifyReport(
            False, False, False,
            "missing 8-byte ASCII ECU ID at 0x3FFF0..0x3FFF7 or 6 trailing 0xFF bytes",
            size, sha, "", None, None, 0,
        )
    cs_rec = checksum_record(data)
    if cs_rec is None:
        return VerifyReport(
            False, False, False,
            f"ECU ID {eid!r} is not in the supported Suzuki Denso SH list (or image is blank)",
            size, sha, eid, None, None, 0,
        )
    prof = PROFILES.get(eid)
    if prof is None:
        return VerifyReport(
            False, False, False,
            f"ECU ID {eid!r} supports checksum verification only (map layout not verified)",
            size, sha, eid, None, cs_rec, 0,
        )
    resolved, err = _resolve_maps(data, prof)
    if err:
        return VerifyReport(False, False, False, err, size, sha, eid, prof, cs_rec, 0)
    cs_ok = bool(cs_rec["ok"])
    reason = (
        ""
        if cs_ok
        else (
            f"checksum mismatch at 0x3FFF8: stored 0x{cs_rec['stored']:04X}, "
            f"expected 0x{cs_rec['computed']:04X} (sum16=0x{cs_rec['sum16']:04X}, target 0x5AA5)"
        )
    )
    return VerifyReport(
        ok=cs_ok, layout_ok=True, editable=cs_ok, blocked_reason=reason,
        size=size, sha256=sha, ecu_id=eid, profile=prof, checksum=cs_rec,
        map_count=len(resolved),
    )


def inspect_image(
    raw: bytes, path: str = "<bytes>", *, map_name: str | None = None
) -> dict[str, Any]:
    """Read-only inspection of a Suzuki 256 KiB Denso SH image."""
    data = bytes(raw)
    rep = verify_image(data)
    maps_out: dict[str, Any] = {}
    scalars_out: dict[str, Any] = {}
    diags: dict[str, Any] | None = None
    desc_summary: dict[str, Any] | None = None

    if rep.profile is not None and rep.layout_ok:
        resolved, _ = _resolve_maps(data, rep.profile)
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
                "display_range": [
                    raw_to_display(rm.category, min(flat), ign_raw_only=rep.profile.ign_raw_only),
                    raw_to_display(rm.category, max(flat), ign_raw_only=rep.profile.ign_raw_only),
                ],
                "compact": rm.compact,
            }
            if map_name == name:
                x_raw = [
                    _read_elem(data, rm.x_offset + i * (rm.x_bits // 8), rm.x_bits // 8)
                    for i in range(rm.cols)
                ]
                y_raw = [
                    _read_elem(data, rm.y_offset + i * (rm.y_bits // 8), rm.y_bits // 8)
                    for i in range(rm.rows)
                ]
                entry["x_axis"] = [_axis_x_display(rm.category, rm.x_decreasing, v) for v in x_raw]
                entry["y_axis"] = [_axis_y_display(v) for v in y_raw]
                entry["raw_grid"] = raw_grid
                entry["display_grid"] = [
                    [raw_to_display(rm.category, v, ign_raw_only=rep.profile.ign_raw_only) for v in row]
                    for row in raw_grid
                ]
            maps_out[name] = entry

        diags = _profile_diagnostics(data, rep.profile, resolved)
        for sname, sp in rep.profile.scalars.items():
            rv = _read_elem(data, sp.offset, sp.elem_bytes)
            s_entry: dict[str, Any] = {
                "offset": f"0x{sp.offset:05X}",
                "elem_bytes": sp.elem_bytes,
                "raw": rv,
                "raw_hex": f"0x{rv:0{sp.elem_bytes * 2}X}",
                "note": sp.note,
            }
            if sp.kind == "rpm_inv" and rv > 0:
                s_entry["rpm"] = round(RPM_LIMIT_NUMERATOR / rv, 1)
            elif sp.kind == "tps_byte":
                s_entry["tps_pct"] = _tps_byte_pct(rv)
            elif sp.kind == "temp_f_to_c":
                s_entry["temp_c"] = round((rv - 32.0) / 1.8, 1)
            elif sp.kind == "rpm_x100":
                s_entry["rpm"] = rv * 100
            elif sp.labels is not None:
                s_entry["label"] = sp.labels.get(rv, "custom")
            scalars_out[sname] = s_entry
    elif rep.ecu_id in CHECKSUM_ONLY_MODELS and len(data) == FLASH_SIZE:
        desc_summary = _descriptor_summary(data)

    return {
        "writes_file": False,
        "path": path,
        "verification": rep.as_dict(),
        "diagnostics": diags,
        "descriptor_summary": desc_summary,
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
        }


def apply_edits(
    raw: bytes,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    allow_checksum_repair: bool = False,
) -> BuildResult:
    """Apply bounded edits to a validated Suzuki 256 KiB Denso SH image."""
    data = bytes(raw)
    src_sha = hashlib.sha256(data).hexdigest()
    if expected_source_sha256 is not None and src_sha != expected_source_sha256.strip():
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
            "(pass allow_checksum_repair=True to explicitly repair a stale 0x3FFF8 checksum)"
        )
    prof = rep.profile
    resolved, _ = _resolve_maps(data, prof)
    out = bytearray(data)
    touched_bytes: set[int] = set()
    changed_cells = 0
    changed_scalars = 0

    def _write_unit(off: int, elem_bytes: int, new_raw: int, label: str) -> bool:
        span = set(range(off, off + elem_bytes))
        overlap = span & touched_bytes
        if overlap:
            raise ValueError(f"conflicting edit overlapping byte 0x{min(overlap):05X} ({label})")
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
            sname = item["name"]
            if not isinstance(sname, str) or sname not in prof.scalars:
                raise ValueError(f"edits[{idx}] unknown scalar {sname!r} for {prof.ecu_id}")
            sp = prof.scalars[sname]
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
        for hi_name, lo_name, strict in prof.scalar_constraints:
            sp_hi = prof.scalars[hi_name]
            sp_lo = prof.scalars[lo_name]
            span = set(range(sp_hi.offset, sp_hi.offset + sp_hi.elem_bytes)) | set(
                range(sp_lo.offset, sp_lo.offset + sp_lo.elem_bytes)
            )
            if not (span & touched_bytes):
                continue
            v_hi = _read_elem(out, sp_hi.offset, sp_hi.elem_bytes)
            v_lo = _read_elem(out, sp_lo.offset, sp_lo.elem_bytes)
            ok_ord = (v_hi > v_lo) if strict else (v_hi >= v_lo)
            if not ok_ord:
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


def export_xdf(raw: bytes, *, title: str | None = None, all_maps: bool = False) -> str:
    """Emit a TunerPro 1.60 XDF from validated runtime descriptors of a 256 KiB image."""
    data = bytes(raw)
    rep = verify_image(data)
    if not rep.layout_ok or rep.profile is None:
        raise ValueError(f"XDF export refused: {rep.blocked_reason}")
    prof = rep.profile
    resolved, _ = _resolve_maps(data, prof)
    hdr_title = title or f"Suzuki Denso SH {prof.ecu_id} - {prof.model}"
    if prof.family == "gsxr1000_k5":
        src_note = f"SH-2 ROM disassembly of {prof.part_hint} (AGPL-3.0)."
        author = f"GuzziOnBoard (SH-2 ROM disassembly of {prof.part_hint})"
    else:
        src_note = f"Source: {UPSTREAM_SOURCE} ({UPSTREAM_LICENSE})."
        author = f"GuzziOnBoard (from BusaECUeditor@{UPSTREAM_COMMIT[:8]}, {UPSTREAM_LICENSE})"
    desc = (
        f"Generated offline from validated Denso descriptors for {prof.ecu_id} "
        f"({prof.model}, {prof.part_hint}, SHA-256 {rep.sha256[:16]}). "
        "Repair 0x3FFF8 BE16 checksum (sum16 == 0x5AA5, suzuki_denso_sh) after editing. "
        f"Offline only; hardware_tested=false. {src_note}"
    )
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<XDFFORMAT version="1.60">',
        "  <XDFHEADER>",
        "    <flags>0x1</flags>",
        "    <fileversion>1.0</fileversion>",
        f"    <deftitle>{_xml_escape(hdr_title)}</deftitle>",
        f"    <description>{_xml_escape(desc)}</description>",
        f"    <author>{_xml_escape(author)}</author>",
        '    <BASEOFFSET offset="0" subtract="0" />',
        '    <DEFAULTS datasizeinbits="8" sigdigits="2" outputtype="1" '
        'signed="0" lsbfirst="0" float="0" />',
        f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{FLASH_SIZE:X}" '
        f'regioncolor="0x0" regionflags="0x0" name="P-Flash" desc="Renesas {prof.mcu} 256 KiB" />',
        "  </XDFHEADER>",
    ]
    uid = 0x500
    for rm in resolved.values():
        if not all_maps and not rm.compact:
            continue
        uid += 1
        z_eq, z_dec = (
            ("X", 0) if rm.z_unit == "raw"
            else ("X*66/256", 2) if rm.category == "ign"
            else ("X/24", 2)
        )
        x_eq = (
            "X" if rm.category == "ign_dwell"
            else "X/256" if rm.x_decreasing
            else "(X/256-55)*125/201"
        )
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
        f"  layout_ok={v['layout_ok']}  maps={v['map_count']}  editable={v['editable']}",
    ]
    if cs:
        lines.append(
            f"  checksum @0x3FFF8={cs['stored']} expected={cs['computed']} "
            f"sum16={cs['sum16']} (target {cs['target']}, ok={cs['ok']})"
        )
    if v["blocked_reason"]:
        lines.append(f"  blocked: {v['blocked_reason']}")
    diags = info.get("diagnostics")
    if diags:
        if "fuel_cut_mode_word_0x3E40C" in diags:
            lines.append(
                f"  code_sha256={diags['code_sha256_prefix']} "
                f"(stock={diags['matches_stock_code']})  "
                f"word_0x3E40C={diags['fuel_cut_mode_word_0x3E40C']} "
                f"(adj_0x12={diags['fuel_cut_mode_adjacent_byte_0x12']})  "
                f"map_ab_mode={diags['map_ab_mode_0x2CF5D']}  "
                f"map_a_vs_b_diffs={diags['map_a_vs_b_differing_tables']}"
            )
        else:
            lines.append(
                f"  code_sha256={diags['code_sha256_prefix']} "
                f"(stock={diags['matches_stock_g1_code']})  "
                f"word_0x29586={diags['fuel_cut_mode_word_0x29586']} "
                f"(limiters_vb_bug={diags['limiters_vb_word_write_detected']})  "
                f"map_a_vs_b_diffs={diags['map_a_vs_b_differing_tables']}"
            )
    ds = info.get("descriptor_summary")
    if ds:
        lines.append(
            f"  descriptors @{ds['lookup_table_offset']}: {ds['descriptors']} "
            f"({ds['maps_3d']} 3-D, {ds['maps_2d']} 2-D, overlap={ds['overlapping_data']})"
        )
    lines.append("  hardware_tested=False  flash_ready=False")
    return "\n".join(lines)
