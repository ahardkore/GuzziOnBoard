"""KTM Keihin (TuneECU .hex) offline codec, checksums, and calibration editor.

Offline, stdlib-only module covering the TuneECU 2.5.x ``.hex`` container for
KTM / Husqvarna Keihin ECUs (header type ``97`` / ``0x61``, 37 ``mType`` IDs
across 12 ``eAddr`` rows and 13 ``eBloc`` layouts, all ``valid_mod == 0``):

* Reuses the CBC-like XOR obfuscation (``decrypt`` / ``encrypt``), container
  header/``b"nfo"``/block-table parser (``parse_container``), BE16 word sum,
  and dual ``u32le`` trailer-sum helpers from
  :mod:`guzzionboard.xdfs.triumph.triumph_keihin` (already cross-verified
  against bundled Triumph ``20207Map.hex``).
* Covers both 64 KiB (``0x30000..0x40000``, 11 ``eAddr`` rows: LC8 990
  Adventure/Super Duke/SM/RC8, LC4 690 FI & EP, and ``typT=140`` ``0x63*``
  ``HV16``) and 128 KiB (``0x60000..0x80000``, ``eAddr[45]`` / ``typT=92``:
  2011–2012 1190 RC8 R) calibration windows.
* Preserves ``header[4:20]`` verbatim (the 16-byte ASCII KTM map identifier;
  TuneECU ``encodeHex`` only writes a calibration checksum into
  ``header[14:16]`` when ``TypTable < 80``).
* Verifies and optionally repairs the calibration footer BE16 word sum at
  ``cal_end - 2`` (``0x3FFFE`` or ``0x7FFFE``, per ``IMap.MapChecksum`` /
  ``IMap.MakeMemoryFlash`` / ``ISOMain.saveBinMenuItem_Click``) and the dual
  ``u32le`` trailing byte sums (accepting either ``cal_base`` or ``cal_end``
  split mode). Never modifies firmware bytes below ``cal_base`` or
  ``header[22:24]``.
* Exposes pure calibration maps only (fuel ``F*``, low-load MAP ``L*``,
  ignition ``I*`` / ``I*_LOF``, ride-by-wire ``EP_*``, secondary throttle
  ``second_throttle`` including the 4-copy mirrored 8-bit layout on
  ``eAddr[45]``) plus the ``rev_limit`` scalar (multi-slot delta shift per
  ``IMap.ApplyParams``). **No** O2-sensor, SAI, purge-valve, exhaust-valve,
  or other emissions-device disable switches are exposed as editable targets.

Provenance & evidence limits
----------------------------
* Clean-room transcription from ``AGroupOfBears/OpenShimFTDI`` commit
  ``998e2f01874f147b0829d4fdfb1481591c644255`` (``GPL-3.0``):
  ``reference/tuneecu-windows/2.5.8/TuneLibrary/Tune.cs`` (``mType``,
  ``eAddr``, ``eBloc``, ``kRevMax``, ``mKTMmodel``, ``tvMap_Define``),
  ``reference/tuneecu-windows/2.5.8/TuneECU/ISOMain.cs`` (``ReadFile``,
  ``saveBinMenuItem_Click``, ``MapSelected``, ``ptrMap``),
  ``reference/tuneecu-windows/2.5.8/TuneECU/ISORead.cs`` (KTM ``csMap``), and
  ``Deps/TuneECU v2.5.5/.../IMap.cs`` (``encodeHex``, ``MakeMemoryMap``,
  ``SetKeihinTable``, ``MakeMemoryFlash``, ``ApplyParams``, ``MapChecksum``,
  ``SetGridTable``, ``SaveModMap``, ``GetRpmMax``).
* **No real KTM ``.hex`` binary is bundled or verified here**
  (``live_binary_verified = False``). Only the shared TuneECU container codec
  and BE16 checksum math were cross-checked on bundled Triumph ``20207Map.hex``.
  Every KTM-specific ``eAddr``/``eBloc``/``mType`` entry is verified against
  synthetic round-trip fixtures only.
* Offline only (``hardware_tested = False``); never opens any FTDI/serial/CAN
  transport and does not import flashing or K-Line protocol code.
"""
from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass, field
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

from .xdfs.triumph import triumph_keihin as tk

# --- provenance & limits ------------------------------------------------

UPSTREAM_SOURCE = tk.UPSTREAM_SOURCE
UPSTREAM_COMMIT = tk.UPSTREAM_COMMIT
UPSTREAM_LICENSE = tk.UPSTREAM_LICENSE
HDR_TYPE_KTM = 97
LIVE_BINARY_VERIFIED = False

MPOS = tk.MPOS  # 20 TPS / MAP columns
FREV = tk.FREV  # 32 RPM / iRPM rows
CELLS_PER_TABLE = FREV * MPOS  # 640

NOT_CLAIMED: tuple[str, ...] = (
    "No real KTM TuneECU .hex binary is bundled in this repository; all 37 IDs "
    "are derived from OpenShimFTDI@998e2f01 source and tested on synthetic images.",
    "Triumph Keihin (hdr[0]=103) is handled by guzzionboard.xdfs.triumph.triumph_keihin.",
    "Sagem MC1000/MC2000 (hdr[0]=100/109) and Walbro (hdr[0]=104) are refused.",
    "KTM Bosch ME17.9.21 (790/890), Continental M3C (250/300 TPI — see m3c-tpi), "
    "Keihin 1290 / newer encrypted TuneECU .hex files, and KMSK16 live dumps are "
    "outside this module.",
    "Emissions/device switches (eAddr[33..38]: O2 sensor, SAI, purge, EPC, etc.) "
    "are not exposed for editing.",
    "F/L switch curve (eAddr[29]) and temperature/idle curve (eAddr[5]) are not "
    "exposed for editing in this release.",
    "Non-zero embedded trim suffixes (>= 12,292 bytes) are refused so TuneECU "
    "trim tables are never silently dropped.",
    "No hardware flashing or K-Line transport is provided (hardware_tested=False).",
)

# --- upstream tables (OpenShimFTDI@998e2f01 Tune258.cs) -----------------

# ident (u32be(header[20:24])) -> (eaddr_row, ebloc_row, typ_t, map_id)
KTM_MTYPE: dict[int, tuple[int, int, int, int]] = {
    0x0544ACB9: (40, 42, 81, 0x610100),
    0x0644ACB9: (40, 42, 81, 0x610100),
    0x0530A120: (41, 43, 82, 0x610000),
    0x07534509: (42, 44, 83, 0x610100),
    0x07357802: (43, 44, 84, 0x610100),
    0x07300780: (44, 45, 88, 0x610100),
    0x08300780: (44, 45, 88, 0x610200),
    0x09300780: (44, 45, 88, 0x610200),
    0x0830CAC5: (44, 45, 88, 0x610200),
    0x0930CAC5: (44, 45, 88, 0x610200),
    0x09320780: (44, 45, 88, 0x610200),
    0x10300780: (44, 45, 88, 0x610200),
    0x11300780: (44, 45, 88, 0x610200),
    0x11320780: (44, 45, 88, 0x610200),
    0x1130EAAB: (45, 46, 92, 0x610300),
    0x1133EAAB: (45, 46, 92, 0x610300),
    0x07300B7C: (46, 47, 112, 0x750000),
    0x083057CE: (47, 48, 120, 0x750000),
    0x083257CE: (47, 48, 120, 0x750000),
    0x0832E37D: (48, 49, 122, 0x750000),
    0x08315259: (48, 49, 122, 0x750000),
    0x10305259: (48, 49, 122, 0x750000),
    0x10306EDE: (48, 49, 122, 0x750000),
    0x1132E37D: (48, 49, 122, 0x750000),
    0x1232E37D: (48, 49, 122, 0x750000),
    0x07307A2B: (49, 50, 1025, 0x750001),
    0x0830292D: (50, 51, 1026, 0x750001),
    0x0832292D: (50, 51, 1026, 0x750001),
    0x083274FF: (50, 52, 1026, 0x750001),
    0x08318A0C: (50, 53, 1026, 0x750001),
    0x08328A0C: (50, 53, 1026, 0x750001),
    0x10308A0C: (50, 53, 1026, 0x750001),
    0x11328A0C: (50, 53, 1026, 0x750001),
    0x12328A0C: (50, 53, 1026, 0x750001),
    0x113070DE: (52, 55, 140, 0x631011),
    0x103170DE: (52, 55, 140, 0x633001),
    0x10305AB6: (52, 55, 140, 0x632001),
}

# ebloc_row -> tuple of (ecu_addr, byte_len) pairs
KTM_EBLOC: dict[int, tuple[tuple[int, int], ...]] = {
    42: (
        (0x6000, 0x27600), (0x2FF80, 0x80), (0x30000, 0x800), (0x31000, 0x180),
        (0x32000, 0x400), (0x33000, 0x580), (0x38000, 0x5200), (0x3FF80, 0x80),
    ),
    43: (
        (0x6000, 0x25D00), (0x2FF80, 0x80), (0x30000, 0x700), (0x31000, 0x180),
        (0x32000, 0x400), (0x33000, 0x580), (0x38000, 0x4D00), (0x3FF80, 0x80),
    ),
    44: (
        (0x6000, 0x28800), (0x2FF80, 0x80), (0x30000, 0xA00), (0x31000, 0x180),
        (0x32000, 0x400), (0x33000, 0x580), (0x38000, 0x5A00), (0x3FF80, 0x80),
    ),
    45: (
        (0x6000, 0x28500), (0x2FF80, 0x80), (0x30000, 0xA80), (0x31000, 0x180),
        (0x32000, 0x480), (0x33000, 0x1500), (0x38000, 0x5F00), (0x3FF80, 0x80),
    ),
    46: (
        (0x6000, 0x3A280), (0x5FF80, 0x80), (0x60000, 0xD80), (0x61000, 0x180),
        (0x62000, 0x500), (0x63000, 0x2E80), (0x68000, 0x17700), (0x7FF80, 0x80),
    ),
    47: (
        (0x6000, 0x1E980), (0x2FF80, 0x80), (0x30000, 0x800), (0x31000, 0x200),
        (0x32000, 0x100), (0x33000, 0x500), (0x38000, 0x4F80), (0x3FF80, 0x80),
    ),
    48: (
        (0x6000, 0x21980), (0x2FF80, 0x80), (0x30000, 0xB00), (0x31000, 0x200),
        (0x32000, 0x180), (0x33000, 0x500), (0x38000, 0x6D80), (0x3FF80, 0x80),
    ),
    49: (
        (0x6000, 0x22400), (0x2FF80, 0x80), (0x30000, 0xC80), (0x31000, 0x200),
        (0x32000, 0x280), (0x33000, 0x500), (0x38000, 0x6D80), (0x3FF80, 0x80),
    ),
    50: (
        (0x6000, 0xF480), (0x2FF80, 0x80), (0x30000, 0x200), (0x33000, 0x280),
        (0x38000, 0xA80), (0x3FF80, 0x80),
    ),
    51: (
        (0x6000, 0xFA00), (0x2FF80, 0x80), (0x30000, 0x280), (0x33000, 0x280),
        (0x38000, 0x1480), (0x3FF80, 0x80),
    ),
    52: (
        (0x6000, 0xFE80), (0x2FF80, 0x80), (0x30000, 0x280), (0x33000, 0x280),
        (0x38000, 0x1480), (0x3FF80, 0x80),
    ),
    53: (
        (0x6000, 0xFF00), (0x2FF80, 0x80), (0x30000, 0x280), (0x33000, 0x280),
        (0x38000, 0x1480), (0x3FF80, 0x80),
    ),
    55: (
        (0x6000, 0x23280), (0x2FF80, 0x80), (0x30000, 0x800), (0x31000, 0x180),
        (0x32000, 0x200), (0x33000, 0x500), (0x38000, 0x5F00), (0x3FF80, 0x80),
    ),
}

# Tune.kRevMax + Tune.mKTMmodel (GetRpmMax advisory ceiling, RPM)
K_REV_MAX: tuple[int, ...] = (
    65535, 9900, 10000, 10300, 11000, 10800, 11300, 8800, 11500, 12000
)
KTM_MODEL_REV_INDEX: tuple[tuple[str, int], ...] = (
    ("990 Adventure R", 1),
    ("990 Adventure", 1),
    ("990 Supermoto", 2),
    ("990 Super Duke R", 4),
    ("990 Super Duke", 3),
    ("1190 RC8R", 8),
    ("1190 RC8 R", 6),
    ("1190 RC8", 6),
    ("690 Supermoto", 7),
    ("690 Duke R", 7),
    ("690 Duke", 7),
    ("690 Enduro R", 7),
    ("690 Enduro", 7),
    ("690 SMC/Enduro", 7),
    ("690 SMC", 7),
    ("HV16", 4),
)

REV_LIMIT_MIN_RPM = 3000
REV_LIMIT_MAX_RPM = 15000
REV_LIMIT_ACTIVE_FLOOR = 4096  # IMap.ApplyParams line 1392


@dataclass(frozen=True)
class TableSpec:
    name: str
    label: str
    rel_off: int
    x_axis: str
    y_axis: str
    unit: str
    scale: float
    equation: str
    decimals: int
    signed: bool = False
    elem_bytes: int = 2
    mirror_copies: int = 1


@dataclass(frozen=True)
class LayoutSpec:
    eaddr_row: int
    family: str
    ecu_role: str  # "FI" or "EP"
    cal_base: int
    cal_end: int
    rpm_off: int
    tps_off: int
    irpm_off: int | None
    map_off: int | None
    rev_off: int | None
    model_str_off: int | None
    tables: tuple[TableSpec, ...]


def _fuel_tbl(name: str, label: str, off: int) -> TableSpec:
    return TableSpec(name, label, off, "TPS", "RPM", "raw", 1.0, "X", 0)


def _load_tbl(name: str, label: str, off: int) -> TableSpec:
    return TableSpec(name, label, off, "MAP", "RPM", "raw", 1.0, "X", 0)


def _ign_tbl(name: str, label: str, off: int) -> TableSpec:
    return TableSpec(
        name, label, off, "TPS", "iRPM", "deg", 0.1, "X/10", 1, signed=True
    )


def _ep_tbl(name: str, label: str, off: int) -> TableSpec:
    return TableSpec(name, label, off, "TPS", "RPM", "%", 1.0 / 8.55, "X/8.55", 1)


def _lc8_tables(
    *, i_base: int, st_off: int
) -> tuple[TableSpec, ...]:
    # Shared by eAddr rows 40..43 (i_base=0xA93C) and 44 (i_base=0xAE3C)
    return (
        _fuel_tbl("F1", "Fuel Cyl 1 (F1)", 0x9494),
        _fuel_tbl("F2", "Fuel Cyl 2 (F2)", 0x9994),
        _load_tbl("L1", "MAP Fuel Cyl 1 (L1)", 0x8094),
        _load_tbl("L2", "MAP Fuel Cyl 2 (L2)", 0x8594),
        _ign_tbl("I1", "Ignition Cyl 1 (I1)", i_base),
        _ign_tbl("I2", "Ignition Cyl 2 (I2)", i_base + 0x500),
        _ign_tbl("I1_LOF", "Ignition Cyl 1 Low-Octane (I1 LOF)", i_base + 0xA00),
        _ign_tbl("I2_LOF", "Ignition Cyl 2 Low-Octane (I2 LOF)", i_base + 0xF00),
        TableSpec(
            "second_throttle",
            "Second Throttle",
            st_off,
            "TPS",
            "RPM",
            "%",
            1.0 / 2.56,
            "X/2.56",
            1,
        ),
    )


_LC4_2008_TABLES: tuple[TableSpec, ...] = (
    _fuel_tbl("F3_standard", "Fuel F3 (Standard)", 0x8A94),
    _fuel_tbl("F2_performance", "Fuel F2 (Performance)", 0xAD94),
    _fuel_tbl("F1_soft", "Fuel F1 (Soft)", 0xA394),
    _load_tbl("L3", "MAP Fuel L3 (Standard)", 0x8094),
    _load_tbl("L2", "MAP Fuel L2 (Performance)", 0xA894),
    _load_tbl("L1", "MAP Fuel L1 (Soft)", 0x9E94),
    _ign_tbl("I3", "Ignition I3 (Standard)", 0xC73C),
    _ign_tbl("I2", "Ignition I2 (Performance)", 0xE53C),
    _ign_tbl("I1", "Ignition I1 (Soft)", 0xE03C),
    _ign_tbl("I_LOF", "Ignition Low-Octane (I LOF)", 0xCC3C),
)


LAYOUTS: dict[int, LayoutSpec] = {
    40: LayoutSpec(
        40, "KTM LC8 990 (eAddr[40], 2005-2006)", "FI", 0x30000, 0x40000,
        0x8054, 0xA8D4, 0xA894, 0x8004, 0xC0, 0x3486,
        _lc8_tables(i_base=0xA93C, st_off=0xCCA4),
    ),
    41: LayoutSpec(
        41, "KTM LC8 990 (eAddr[41], 2005)", "FI", 0x30000, 0x40000,
        0x8054, 0xA8D4, 0xA894, 0x8004, 0xBE, 0x3486,
        _lc8_tables(i_base=0xA93C, st_off=0xC7A4),
    ),
    42: LayoutSpec(
        42, "KTM LC8 990 (eAddr[42], 2007)", "FI", 0x30000, 0x40000,
        0x8054, 0xA8D4, 0xA894, 0x8004, 0xC0, 0x3486,
        _lc8_tables(i_base=0xA93C, st_off=0xCCA4),
    ),
    43: LayoutSpec(
        43, "KTM LC8 990 (eAddr[43], 2007)", "FI", 0x30000, 0x40000,
        0x8054, 0xA8D4, 0xA894, 0x8004, 0xC0, 0x3486,
        _lc8_tables(i_base=0xA93C, st_off=0xCCA4),
    ),
    44: LayoutSpec(
        44, "KTM LC8 990 / 1190 RC8 (eAddr[44], 2007-2011)", "FI", 0x30000, 0x40000,
        0x8054, 0xADD4, 0xAD94, 0x8004, 0x7E, 0x4283,
        _lc8_tables(i_base=0xAE3C, st_off=0xD1A4),
    ),
    45: LayoutSpec(
        45, "KTM LC8 1190 RC8 R (eAddr[45], 2011+)", "FI", 0x60000, 0x80000,
        0x8054, 0x802C, 0x12094, 0x8004, 0xC0, 0x4E64,
        (
            _fuel_tbl("F1", "Fuel Cyl 1 (F1)", 0xD094),
            _fuel_tbl("F2", "Fuel Cyl 2 (F2)", 0xD594),
            _load_tbl("L1", "MAP Fuel Cyl 1 (L1)", 0x8094),
            _load_tbl("L2", "MAP Fuel Cyl 2 (L2)", 0x8594),
            _ign_tbl("I1", "Ignition Cyl 1 (I1)", 0x1213C),
            _ign_tbl("I2", "Ignition Cyl 2 (I2)", 0x1263C),
            TableSpec(
                "second_throttle",
                "Second Throttle (4x mirrored u8)",
                0x1E574,
                "TPS",
                "RPM",
                "%",
                1.0 / 2.55,
                "X/2.55",
                1,
                elem_bytes=1,
                mirror_copies=4,
            ),
        ),
    ),
    46: LayoutSpec(
        46, "KTM LC4 690 FI (eAddr[46], 2007)", "FI", 0x30000, 0x40000,
        0x8054, 0xA8D4, 0xA894, 0x8004, 0x7E, 0x33FD,
        (
            _fuel_tbl("F", "Fuel (F)", 0x9494),
            _load_tbl("L", "MAP Fuel (L)", 0x8094),
            _ign_tbl("I", "Ignition (I)", 0xA93C),
            _ign_tbl("I_LOF", "Ignition Low-Octane (I LOF)", 0xB33C),
        ),
    ),
    47: LayoutSpec(
        47, "KTM LC4 690 FI (eAddr[47], 2008)", "FI", 0x30000, 0x40000,
        0x8054, 0xC6D4, 0xC694, 0x8004, 0x7E, 0x3414,
        _LC4_2008_TABLES,
    ),
    48: LayoutSpec(
        48, "KTM LC4 690 FI (eAddr[48], 2008-2012)", "FI", 0x30000, 0x40000,
        0x8054, 0xC6D4, 0xC694, 0x8004, 0x7E, 0x341B,
        _LC4_2008_TABLES,
    ),
    49: LayoutSpec(
        49, "KTM LC4 690 EP (eAddr[49], 2007)", "EP", 0x30000, 0x40000,
        0x802C, 0x8004, None, None, None, None,
        (
            _ep_tbl("EP_standard", "Throttle-by-Wire Standard", 0x806C),
            _ep_tbl("EP_neutral", "Throttle-by-Wire Neutral", 0x856C),
        ),
    ),
    50: LayoutSpec(
        50, "KTM LC4 690 EP (eAddr[50], 2008-2012)", "EP", 0x30000, 0x40000,
        0x802C, 0x8004, None, None, None, None,
        (
            _ep_tbl("EP_standard", "Throttle-by-Wire Standard", 0x806C),
            _ep_tbl("EP_performance", "Throttle-by-Wire Performance", 0x856C),
            _ep_tbl("EP_soft", "Throttle-by-Wire Soft", 0x8A6C),
            _ep_tbl("EP_neutral", "Throttle-by-Wire Neutral", 0x8F6C),
        ),
    ),
    52: LayoutSpec(
        52, "KTM / Husqvarna HV16 (eAddr[52], typT=140)", "FI", 0x30000, 0x40000,
        0x8054, 0xA8D4, 0xA894, 0x8004, 0x7C, 0x341D,
        (
            _fuel_tbl("F", "Fuel (F)", 0x9494),
            _load_tbl("L", "MAP Fuel (L)", 0x8094),
            _ign_tbl("I", "Ignition (I)", 0xA93C),
        ),
    ),
}


def rev_limit_slot_count(typ_t: int) -> int:
    """Return consecutive ``u16be`` rev-limit slot count per ``IMap.ApplyParams``."""
    if (typ_t & 0xFFFC) == 92:
        return 4
    if (typ_t & 0xFF50) == 80 or (typ_t & 0xFFF0) == 1024:
        return 2
    return 8


def _read_model_string(memo: bytes, layout: LayoutSpec) -> str:
    if layout.model_str_off is None:
        return ""
    start = layout.cal_base + layout.model_str_off
    chunk = memo[start : start + 16].split(b"\x00", 1)[0]
    if all(b == 0xFF for b in chunk):
        return ""
    return chunk.decode("ascii", errors="replace").strip()


def _advisory_rpm_max(model_text: str) -> int | None:
    if not model_text:
        return None
    for prefix, idx in KTM_MODEL_REV_INDEX:
        if prefix.startswith(model_text) or model_text.startswith(prefix):
            return K_REV_MAX[idx]
    return None


def _is_ktm_candidate(raw: bytes | bytearray | memoryview) -> bool:
    if len(raw) < tk.HEADER_SIZE + 6:
        return False
    magic = int.from_bytes(raw[:4], "little")
    return (magic & 0xFFFFFFF0) == tk.BLOCK_MAGIC and raw[0] == HDR_TYPE_KTM


# --- checksum verification & repair -------------------------------------


@dataclass(frozen=True)
class ChecksumReport:
    ok: bool
    repair_supported: bool
    repair_blocked_reason: str
    hdr_type: int
    ident: int
    map_id: str
    eaddr_row: int | None
    ebloc_row: int | None
    typ_t: int | None
    family: str | None
    ecu_role: str | None
    cal_base: int | None
    cal_end: int | None
    cal_computed: int | None
    cal_footer_stored: int | None
    cal_marker: str | None
    footer_cal_ok: bool | None
    fw_start: int | None
    fw_computed: int | None
    fw_footer_stored: int | None
    fw_marker: str | None
    header_fw_stored: int | None
    fw_header_matches_footer: bool | None
    fw_block_sum_ok: bool | None
    fw_ok: bool | None
    trailer_split: str
    trailer_stored: tuple[int, int] | None
    trailer_expected_cal_base: tuple[int, int] | None
    trailer_expected_cal_end: tuple[int, int] | None
    trailer_ok: bool | None
    plaintext_checksum_spans: tuple[tuple[int, int], ...]
    raw_sha256: str
    size: int
    valid_mod: int = 0
    live_binary_verified: bool = LIVE_BINARY_VERIFIED

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "repair_supported": self.repair_supported,
            "repair_blocked_reason": self.repair_blocked_reason,
            "hdr_type": self.hdr_type,
            "ident": f"0x{self.ident:08X}",
            "map_id": self.map_id,
            "eaddr_row": self.eaddr_row,
            "ebloc_row": self.ebloc_row,
            "typ_t": self.typ_t,
            "family": self.family,
            "ecu_role": self.ecu_role,
            "valid_mod": self.valid_mod,
            "live_binary_verified": self.live_binary_verified,
            "cal_region": (
                f"0x{self.cal_base:05X}..0x{self.cal_end:05X}"
                if self.cal_base is not None and self.cal_end is not None
                else None
            ),
            "cal_computed": (
                f"0x{self.cal_computed:04X}" if self.cal_computed is not None else None
            ),
            "cal_footer_stored": (
                f"0x{self.cal_footer_stored:04X}"
                if self.cal_footer_stored is not None
                else None
            ),
            "cal_marker": self.cal_marker,
            "footer_cal_ok": self.footer_cal_ok,
            "header_cal_written": False,
            "fw_start": f"0x{self.fw_start:05X}" if self.fw_start is not None else None,
            "fw_computed": (
                f"0x{self.fw_computed:04X}" if self.fw_computed is not None else None
            ),
            "fw_footer_stored": (
                f"0x{self.fw_footer_stored:04X}"
                if self.fw_footer_stored is not None
                else None
            ),
            "fw_marker": self.fw_marker,
            "header_fw_stored": (
                f"0x{self.header_fw_stored:04X}"
                if self.header_fw_stored is not None
                else None
            ),
            "fw_header_matches_footer": self.fw_header_matches_footer,
            "fw_block_sum_ok": self.fw_block_sum_ok,
            "fw_ok": self.fw_ok,
            "trailer_split": self.trailer_split,
            "trailer_stored": (
                [f"0x{self.trailer_stored[0]:08X}", f"0x{self.trailer_stored[1]:08X}"]
                if self.trailer_stored is not None
                else None
            ),
            "trailer_expected_cal_base": (
                [
                    f"0x{self.trailer_expected_cal_base[0]:08X}",
                    f"0x{self.trailer_expected_cal_base[1]:08X}",
                ]
                if self.trailer_expected_cal_base is not None
                else None
            ),
            "trailer_expected_cal_end": (
                [
                    f"0x{self.trailer_expected_cal_end[0]:08X}",
                    f"0x{self.trailer_expected_cal_end[1]:08X}",
                ]
                if self.trailer_expected_cal_end is not None
                else None
            ),
            "trailer_ok": self.trailer_ok,
            "plaintext_checksum_spans": [list(s) for s in self.plaintext_checksum_spans],
            "raw_sha256": self.raw_sha256,
            "size": self.size,
        }


def _parse_ktm(raw: bytes | bytearray | memoryview) -> tk.Container:
    c = tk.parse_container(bytes(raw))
    if c.hdr_type != HDR_TYPE_KTM:
        raise ValueError(
            f"expected KTM Keihin header type {HDR_TYPE_KTM}, got {c.hdr_type} "
            f"({c.hdr_family})"
        )
    return c


def verify_checksums(raw_or_container: bytes | tk.Container) -> ChecksumReport:
    """Verify calibration footer, firmware header/footer, and trailer sums."""
    c = (
        raw_or_container
        if isinstance(raw_or_container, tk.Container)
        else tk.parse_container(bytes(raw_or_container))
    )
    meta = KTM_MTYPE.get(c.ident) if c.hdr_type == HDR_TYPE_KTM else None
    eaddr_row = meta[0] if meta is not None else None
    ebloc_row = meta[1] if meta is not None else None
    typ_t = meta[2] if meta is not None else None
    layout = LAYOUTS.get(eaddr_row) if eaddr_row is not None else None
    expected_blocks = KTM_EBLOC.get(ebloc_row) if ebloc_row is not None else None

    cal_base = layout.cal_base if layout is not None else None
    cal_end = layout.cal_end if layout is not None else None

    cal_computed: int | None = None
    cal_footer_stored: int | None = None
    cal_marker: str | None = None
    footer_cal_ok: bool | None = None
    cal_footer_file_off: int | None = None

    fw_start: int | None = None
    fw_computed: int | None = None
    fw_footer_stored: int | None = None
    fw_marker: str | None = None
    header_fw_stored = (
        struct.unpack_from(">H", c.header, 22)[0]
        if c.hdr_type == HDR_TYPE_KTM
        else None
    )
    fw_header_matches_footer: bool | None = None
    fw_block_sum_ok: bool | None = None
    fw_ok: bool | None = None

    trailer_split = "absent" if c.trailer_sums is None else "unverified"
    exp_base: tuple[int, int] | None = None
    exp_end: tuple[int, int] | None = None
    trailer_ok: bool | None = None

    if cal_base is not None and cal_end is not None and c.hdr_type == HDR_TYPE_KTM:
        cal_computed = tk._u16be_sum(c.memo, cal_base, cal_end - 2)
        cal_footer_file_off = c.file_offset_for(cal_end - 2, 2)
        if cal_footer_file_off is not None:
            cal_footer_stored = struct.unpack_from(">H", c.memo, cal_end - 2)[0]
            if c.file_offset_for(cal_end - 4, 2) is not None:
                cal_marker = c.memo[cal_end - 4 : cal_end - 2].hex()
            footer_cal_ok = cal_footer_stored == cal_computed
        else:
            footer_cal_ok = False

        fw_blocks = [(a, ln) for a, ln in c.blocks if a < cal_base]
        if fw_blocks:
            fw_start = min(a for a, _ in fw_blocks)
            if fw_start & 1 == 0 and c.file_offset_for(cal_base - 2, 2) is not None:
                fw_computed = tk._u16be_sum(c.memo, fw_start, cal_base - 2)
                fw_footer_stored = struct.unpack_from(">H", c.memo, cal_base - 2)[0]
                if c.file_offset_for(cal_base - 4, 2) is not None:
                    fw_marker = c.memo[cal_base - 4 : cal_base - 2].hex()
                fw_header_matches_footer = header_fw_stored == fw_footer_stored
                fw_block_sum_ok = fw_computed == fw_footer_stored
                fw_ok = bool(fw_header_matches_footer and fw_block_sum_ok)
            else:
                fw_ok = False

        exp_base, exp_end = tk._trailer_sums_for_memo(c.memo, c.blocks, cal_base, cal_end)
        if c.trailer_sums is None:
            trailer_split = "absent"
            trailer_ok = False
        elif c.trailer_sums == exp_end:
            trailer_split = "cal_end"
            trailer_ok = True
        elif c.trailer_sums == exp_base:
            trailer_split = "cal_base"
            trailer_ok = True
        else:
            trailer_split = "mismatch"
            trailer_ok = False

    reason = ""
    if c.hdr_type != HDR_TYPE_KTM:
        reason = (
            f"only KTM Keihin header type {HDR_TYPE_KTM} is supported "
            f"(got {c.hdr_type}: {c.hdr_family})"
        )
    elif meta is None or layout is None or expected_blocks is None:
        reason = f"unknown KTM Keihin map identifier 0x{c.ident:08X}"
    elif c.blocks != expected_blocks:
        reason = (
            f"embedded block table does not match expected eBloc[{ebloc_row}] "
            f"layout for ident 0x{c.ident:08X}"
        )
    elif cal_footer_file_off is None:
        reason = f"calibration footer at 0x{cal_end - 2:05X} is not covered by a block"  # type: ignore[operator]
    elif c.trailer_offset is None:
        reason = "trailing 8-byte checksum trailer is absent"
    elif c.has_nonzero_trim_table:
        reason = (
            "container carries a non-zero embedded trim payload (>=12,292 bytes); "
            "refused to avoid silently discarding trims"
        )

    repair_supported = reason == ""
    spans: list[tuple[int, int]] = []
    if repair_supported and cal_footer_file_off is not None and c.trailer_offset is not None:
        spans.append((cal_footer_file_off, 2))
        spans.append((c.trailer_offset, 8))

    ok = bool(
        repair_supported
        and footer_cal_ok is True
        and fw_ok is not False
        and trailer_ok is True
    )
    return ChecksumReport(
        ok=ok,
        repair_supported=repair_supported,
        repair_blocked_reason=reason,
        hdr_type=c.hdr_type,
        ident=c.ident,
        map_id=c.map_number,
        eaddr_row=eaddr_row,
        ebloc_row=ebloc_row,
        typ_t=typ_t,
        family=layout.family if layout is not None else None,
        ecu_role=layout.ecu_role if layout is not None else None,
        cal_base=cal_base,
        cal_end=cal_end,
        cal_computed=cal_computed,
        cal_footer_stored=cal_footer_stored,
        cal_marker=cal_marker,
        footer_cal_ok=footer_cal_ok,
        fw_start=fw_start,
        fw_computed=fw_computed,
        fw_footer_stored=fw_footer_stored,
        fw_marker=fw_marker,
        header_fw_stored=header_fw_stored,
        fw_header_matches_footer=fw_header_matches_footer,
        fw_block_sum_ok=fw_block_sum_ok,
        fw_ok=fw_ok,
        trailer_split=trailer_split,
        trailer_stored=c.trailer_sums,
        trailer_expected_cal_base=exp_base,
        trailer_expected_cal_end=exp_end,
        trailer_ok=trailer_ok,
        plaintext_checksum_spans=tuple(spans),
        raw_sha256=c.raw_sha256,
        size=c.size,
    )


def _choose_split_mode(rep: ChecksumReport, requested: str | None) -> str:
    if requested is not None:
        if requested not in ("cal_base", "cal_end"):
            raise ValueError(f"invalid trailer split mode {requested!r}")
        return requested
    if rep.trailer_split in ("cal_base", "cal_end"):
        return rep.trailer_split
    # Default to TuneECU encodeHex (IMap.cs:233) cal_end split when trailer is stale.
    return "cal_end"


def _assemble_and_repair(
    c: tk.Container,
    memo: bytearray,
    *,
    cal_base: int,
    cal_end: int,
    split_mode: str,
) -> bytes:
    """Recompute cal_end - 2 BE16 sum and dual u32le trailer, preserving header[4:20]."""
    new_cal_cs = tk._u16be_sum(memo, cal_base, cal_end - 2)
    struct.pack_into(">H", memo, cal_end - 2, new_cal_cs)

    parts = [
        c.header,  # Preserved verbatim: header[4:20] is ASCII map ID (IMap.cs:296).
        struct.pack("<H", len(c.description_bytes)),
        c.description_bytes,
        b"nfo",
        bytes((len(c.blocks),)),
    ]
    for addr, length in c.blocks:
        parts.append(struct.pack("<II", addr, length))
    for addr, length in c.blocks:
        parts.append(bytes(memo[addr : addr + length]))

    exp_base, exp_end = tk._trailer_sums_for_memo(memo, c.blocks, cal_base, cal_end)
    sums = exp_base if split_mode == "cal_base" else exp_end
    parts.append(struct.pack("<II", sums[0], sums[1]))
    parts.append(c.trailing_suffix)

    plain = b"".join(parts)
    if len(plain) != len(c.plaintext):
        raise ValueError("internal length mismatch during KTM container reassembly")
    return tk.encrypt(plain)


def repair_checksums(raw: bytes, *, split_mode: str | None = None) -> bytes:
    """Recompute calibration footer (``cal_end - 2``) and trailer byte sums.

    Never modifies firmware bytes, ``header[0:28]``, tables, axes, or trailing
    suffix bytes. Refuses when firmware verification fails.
    """
    raw_bytes = bytes(raw)
    c = _parse_ktm(raw_bytes)
    rep = verify_checksums(c)
    if not rep.repair_supported or rep.cal_base is None or rep.cal_end is None:
        raise ValueError(f"repair refused: {rep.repair_blocked_reason}")
    if rep.fw_ok is False:
        raise ValueError(
            "repair refused: firmware checksum mismatch below calibration window "
            f"(stored={rep.fw_footer_stored:#06x}, header={rep.header_fw_stored:#06x}, "
            f"computed={rep.fw_computed:#06x})"
            if rep.fw_footer_stored is not None
            and rep.header_fw_stored is not None
            and rep.fw_computed is not None
            else "repair refused: firmware footer below calibration window is invalid"
        )
    if rep.ok and (split_mode is None or split_mode == rep.trailer_split):
        return raw_bytes
    mode = _choose_split_mode(rep, split_mode)
    return _assemble_and_repair(
        c, bytearray(c.memo), cal_base=rep.cal_base, cal_end=rep.cal_end, split_mode=mode
    )


def checksum_record(img: bytes | bytearray | memoryview) -> list[dict[str, Any]]:
    """Registry adapter for :mod:`guzzionboard.ecu_image_checksums`."""
    if not _is_ktm_candidate(img):
        return []
    try:
        rep = verify_checksums(bytes(img))
    except ValueError:
        return []
    rec = rep.as_dict()
    rec["checksum_offset"] = (
        rep.plaintext_checksum_spans[0][0] if rep.plaintext_checksum_spans else 0
    )
    return [rec]


def repair_checksum_safe(img: bytes | bytearray | memoryview) -> bytes:
    """Registry adapter for :mod:`guzzionboard.ecu_image_checksums`."""
    raw = bytes(img)
    if not _is_ktm_candidate(raw):
        return raw
    try:
        return repair_checksums(raw)
    except ValueError:
        return raw


# --- tables, scalars & inspection ---------------------------------------


@dataclass(frozen=True)
class Table:
    spec: TableSpec
    offset: int  # absolute ECU address
    grid: list[list[int]]
    mirrors_match: bool = True

    @property
    def raw_bounds(self) -> tuple[int, int]:
        if self.spec.elem_bytes == 1:
            return (0, 255)
        return (-32768, 32767) if self.spec.signed else (0, 65535)

    def summary_dict(self, *, include_grid: bool = False) -> dict[str, Any]:
        flat = [v for row in self.grid for v in row]
        d: dict[str, Any] = {
            "name": self.spec.name,
            "label": self.spec.label,
            "offset": f"0x{self.offset:05X}",
            "rel_offset": f"0x{self.spec.rel_off:05X}",
            "rows": len(self.grid),
            "cols": len(self.grid[0]) if self.grid else 0,
            "x_axis": self.spec.x_axis,
            "y_axis": self.spec.y_axis,
            "unit": self.spec.unit,
            "scale": self.spec.scale,
            "signed": self.spec.signed,
            "elem_bytes": self.spec.elem_bytes,
            "mirror_copies": self.spec.mirror_copies,
            "mirrors_match": self.mirrors_match,
            "raw_min": min(flat),
            "raw_max": max(flat),
            "editable": self.mirrors_match,
        }
        if include_grid:
            d["grid"] = [list(r) for r in self.grid]
        return d


@dataclass(frozen=True)
class RevLimitScalar:
    offset: int  # absolute ECU address
    rel_offset: int
    raw: int
    slot_values: tuple[int, ...]
    slot_count: int
    advisory_max_rpm: int | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": "rev_limit",
            "label": "Rev limit (RPM)",
            "offset": f"0x{self.offset:05X}",
            "rel_offset": f"0x{self.rel_offset:04X}",
            "raw": self.raw,
            "unit": "RPM",
            "slot_count": self.slot_count,
            "slot_values": list(self.slot_values),
            "advisory_max_rpm": self.advisory_max_rpm,
            "bounds": [REV_LIMIT_MIN_RPM, REV_LIMIT_MAX_RPM],
            "editable": self.raw > REV_LIMIT_ACTIVE_FLOOR,
        }


@dataclass(frozen=True)
class Image:
    path: str
    container: tk.Container
    checksums: ChecksumReport
    layout: LayoutSpec | None
    map_id_code: int | None
    model_string: str
    axes: dict[str, list[int]] = field(default_factory=dict)
    tables: dict[str, Table] = field(default_factory=dict)
    rev_limit: RevLimitScalar | None = None

    def as_dict(self, *, map_name: str | None = None) -> dict[str, Any]:
        if map_name is not None and map_name not in self.tables:
            raise ValueError(
                f"unknown map {map_name!r}; available: {sorted(self.tables)}"
            )
        return {
            "writes_file": False,
            "path": self.path,
            "size": self.container.size,
            "raw_sha256": self.container.raw_sha256,
            "hdr_type": self.container.hdr_type,
            "ident": f"0x{self.container.ident:08X}",
            "map_id": self.container.map_number,
            "map_id_code": (
                f"0x{self.map_id_code:06X}" if self.map_id_code is not None else None
            ),
            "description": self.container.description,
            "model_string": self.model_string,
            "eaddr_row": self.checksums.eaddr_row,
            "ebloc_row": self.checksums.ebloc_row,
            "typ_t": self.checksums.typ_t,
            "family": self.checksums.family,
            "ecu_role": self.checksums.ecu_role,
            "cal_region": self.checksums.as_dict()["cal_region"],
            "block_count": len(self.container.blocks),
            "has_nonzero_trim_table": self.container.has_nonzero_trim_table,
            "trailing_suffix_bytes": len(self.container.trailing_suffix),
            "checksums": self.checksums.as_dict(),
            "axes": {k: list(v) for k, v in self.axes.items()},
            "tables": {
                k: t.summary_dict(include_grid=(map_name == k))
                for k, t in self.tables.items()
            },
            "scalars": (
                {"rev_limit": self.rev_limit.as_dict()}
                if self.rev_limit is not None
                else {}
            ),
            "flash_ready": False,
            "hardware_tested": False,
            "live_binary_verified": LIVE_BINARY_VERIFIED,
            "upstream_source": UPSTREAM_SOURCE,
            "not_claimed": list(NOT_CLAIMED),
        }


def _read_table(memo: bytes, layout: LayoutSpec, spec: TableSpec) -> Table:
    abs_off = layout.cal_base + spec.rel_off
    copy_bytes = CELLS_PER_TABLE * spec.elem_bytes
    if spec.elem_bytes == 1:
        vals = list(memo[abs_off : abs_off + CELLS_PER_TABLE])
    elif spec.signed:
        vals = tk.be16s(memo, abs_off, CELLS_PER_TABLE)
    else:
        vals = tk.be16(memo, abs_off, CELLS_PER_TABLE)
    grid = [vals[r * MPOS : (r + 1) * MPOS] for r in range(FREV)]
    primary = memo[abs_off : abs_off + copy_bytes]
    mirrors_match = all(
        memo[abs_off + k * copy_bytes : abs_off + (k + 1) * copy_bytes] == primary
        for k in range(1, spec.mirror_copies)
    )
    return Table(spec=spec, offset=abs_off, grid=grid, mirrors_match=mirrors_match)


def read_image(raw: bytes, path: str = "<bytes>") -> Image:
    """Decode and inspect a KTM Keihin TuneECU ``.hex`` container."""
    c = _parse_ktm(raw)
    rep = verify_checksums(c)
    meta = KTM_MTYPE.get(c.ident)
    layout = LAYOUTS.get(meta[0]) if meta is not None else None
    map_id_code = meta[3] if meta is not None else None

    if layout is None or meta is None or not rep.repair_supported:
        return Image(
            path=path,
            container=c,
            checksums=rep,
            layout=layout,
            map_id_code=map_id_code,
            model_string="",
        )

    typ_t = meta[2]
    axes: dict[str, list[int]] = {
        "RPM": tk.be16(c.memo, layout.cal_base + layout.rpm_off, FREV),
        "TPS": tk.be16(c.memo, layout.cal_base + layout.tps_off, MPOS),
    }
    if layout.irpm_off is not None:
        axes["iRPM"] = tk.be16(c.memo, layout.cal_base + layout.irpm_off, FREV)
    if layout.map_off is not None:
        axes["MAP"] = tk.be16(c.memo, layout.cal_base + layout.map_off, MPOS)

    tables = {spec.name: _read_table(c.memo, layout, spec) for spec in layout.tables}
    model_str = _read_model_string(c.memo, layout)

    rev_scalar: RevLimitScalar | None = None
    if layout.rev_off is not None:
        slots = rev_limit_slot_count(typ_t)
        abs_rev = layout.cal_base + layout.rev_off
        vals = tuple(tk.be16(c.memo, abs_rev, slots))
        rev_scalar = RevLimitScalar(
            offset=abs_rev,
            rel_offset=layout.rev_off,
            raw=vals[0],
            slot_values=vals,
            slot_count=slots,
            advisory_max_rpm=_advisory_rpm_max(model_str),
        )

    return Image(
        path=path,
        container=c,
        checksums=rep,
        layout=layout,
        map_id_code=map_id_code,
        model_string=model_str,
        axes=axes,
        tables=tables,
        rev_limit=rev_scalar,
    )


# --- bounded offline editing --------------------------------------------


@dataclass(frozen=True)
class BuildResult:
    source_sha256: str
    output_sha256: str
    output_bytes: bytes
    byte_identical_to_source: bool
    ident: int
    map_id: str
    eaddr_row: int
    typ_t: int
    family: str
    changes: list[dict[str, Any]]
    changed_plaintext_byte_count: int
    checksums_before: ChecksumReport
    checksums_after: ChecksumReport
    split_mode: str

    def metadata_dict(self) -> dict[str, Any]:
        return {
            "source_sha256": self.source_sha256,
            "output_sha256": self.output_sha256,
            "output_size": len(self.output_bytes),
            "byte_identical_to_source": self.byte_identical_to_source,
            "ident": f"0x{self.ident:08X}",
            "map_id": self.map_id,
            "eaddr_row": self.eaddr_row,
            "typ_t": self.typ_t,
            "family": self.family,
            "change_count": len(self.changes),
            "changes": list(self.changes),
            "changed_plaintext_byte_count": self.changed_plaintext_byte_count,
            "split_mode": self.split_mode,
            "checksums_before": self.checksums_before.as_dict(),
            "checksums_after": self.checksums_after.as_dict(),
            "flash_ready": False,
            "hardware_tested": False,
            "live_binary_verified": LIVE_BINARY_VERIFIED,
            "upstream_source": UPSTREAM_SOURCE,
        }


def apply_edits(
    raw: bytes,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    allow_checksum_repair: bool = False,
) -> BuildResult:
    """Apply validated raw-integer table/scalar edits and rebuild checksums.

    Does not touch firmware bytes, ``header[0:28]``, axes, emissions-device
    switches, or any unedited calibration cell. An empty edit list on an
    already-valid container returns bytes identical to ``raw``. Passing
    ``allow_checksum_repair=True`` permits updating a stale ``cal_end - 2``
    footer and trailer (as emitted by TuneECU ``encodeHex`` before flashing)
    provided firmware verification passes.
    """
    raw_bytes = bytes(raw)
    source_sha = hashlib.sha256(raw_bytes).hexdigest()
    if expected_source_sha256 is not None:
        exp = str(expected_source_sha256).strip()
        if exp != source_sha:
            raise ValueError(
                f"source SHA-256 mismatch: expected {exp}, got {source_sha}"
            )
    if not isinstance(edits, list):
        raise ValueError("edits must be a list of edit objects")
    if not isinstance(allow_checksum_repair, bool):
        raise ValueError("allow_checksum_repair must be a boolean")

    img = read_image(raw_bytes)
    c = img.container
    cs_before = img.checksums
    if not cs_before.repair_supported or img.layout is None:
        raise ValueError(f"edit refused: {cs_before.repair_blocked_reason}")
    if cs_before.fw_ok is False:
        raise ValueError(
            "edit refused: firmware checksum below calibration window is invalid"
        )
    if not cs_before.ok and not allow_checksum_repair:
        raise ValueError(
            "edit refused: source file fails calibration/trailer checksum verification; "
            "pass allow_checksum_repair=True to repair stale calibration/trailer sums"
        )
    layout = img.layout
    assert cs_before.typ_t is not None and cs_before.eaddr_row is not None

    memo = bytearray(c.memo)
    seen_targets: set[tuple[Any, ...]] = set()
    allowed_plain_bytes: set[int] = set()
    for span_start, span_len in cs_before.plaintext_checksum_spans:
        allowed_plain_bytes.update(range(span_start, span_start + span_len))
    changes: list[dict[str, Any]] = []

    for idx, item in enumerate(edits):
        if not isinstance(item, dict):
            raise ValueError(f"edits[{idx}] must be an object")
        kind = item.get("kind")
        if kind == "table":
            if set(item.keys()) != {"kind", "name", "row", "col", "raw"}:
                raise ValueError(
                    f"edits[{idx}] table edit must have exact keys "
                    "kind, name, row, col, raw"
                )
            name = item["name"]
            if not isinstance(name, str) or name not in img.tables:
                raise ValueError(f"edits[{idx}] unknown table {name!r}")
            tbl = img.tables[name]
            if not tbl.mirrors_match:
                raise ValueError(
                    f"edits[{idx}] table {name!r} mirrored copies diverge; refusing edit"
                )
            row = tk._require_strict_int(item["row"], f"edits[{idx}].row")
            col = tk._require_strict_int(item["col"], f"edits[{idx}].col")
            new_raw = tk._require_strict_int(item["raw"], f"edits[{idx}].raw")
            if not (0 <= row < FREV and 0 <= col < MPOS):
                raise ValueError(
                    f"edits[{idx}] coordinate ({row}, {col}) out of range "
                    f"(0..{FREV - 1}, 0..{MPOS - 1})"
                )
            lo, hi = tbl.raw_bounds
            if not (lo <= new_raw <= hi):
                raise ValueError(
                    f"edits[{idx}] raw value {new_raw} out of range [{lo}, {hi}] for {name}"
                )
            target: tuple[Any, ...] = ("table", name, row, col)
            if target in seen_targets:
                raise ValueError(f"edits[{idx}] duplicate target {name}[{row}][{col}]")
            seen_targets.add(target)

            old_raw = tbl.grid[row][col]
            cell_off = (row * MPOS + col) * tbl.spec.elem_bytes
            copy_bytes = CELLS_PER_TABLE * tbl.spec.elem_bytes
            ecu_offsets: list[int] = []
            for k in range(tbl.spec.mirror_copies):
                ecu_off = tbl.offset + k * copy_bytes + cell_off
                if not (layout.cal_base <= ecu_off and ecu_off + tbl.spec.elem_bytes <= layout.cal_end - 2):
                    raise ValueError(f"edits[{idx}] target falls outside editable calibration window")
                f_off = c.file_offset_for(ecu_off, tbl.spec.elem_bytes)
                if f_off is None:
                    raise ValueError(f"edits[{idx}] target 0x{ecu_off:05X} not backed by a block")
                if new_raw != old_raw:
                    if tbl.spec.elem_bytes == 1:
                        memo[ecu_off] = new_raw
                    else:
                        fmt = ">h" if tbl.spec.signed else ">H"
                        struct.pack_into(fmt, memo, ecu_off, new_raw)
                    allowed_plain_bytes.update(range(f_off, f_off + tbl.spec.elem_bytes))
                ecu_offsets.append(ecu_off)
            if new_raw != old_raw:
                changes.append(
                    {
                        "kind": "table",
                        "name": name,
                        "row": row,
                        "col": col,
                        "old_raw": old_raw,
                        "new_raw": new_raw,
                        "ecu_offsets": [f"0x{o:05X}" for o in ecu_offsets],
                    }
                )
        elif kind == "scalar":
            if set(item.keys()) != {"kind", "name", "raw"}:
                raise ValueError(
                    f"edits[{idx}] scalar edit must have exact keys kind, name, raw"
                )
            name = item["name"]
            if name != "rev_limit" or img.rev_limit is None:
                raise ValueError(f"edits[{idx}] unknown or unavailable scalar {name!r}")
            new_raw = tk._require_strict_int(item["raw"], f"edits[{idx}].raw")
            if not (REV_LIMIT_MIN_RPM <= new_raw <= REV_LIMIT_MAX_RPM):
                raise ValueError(
                    f"edits[{idx}] rev_limit {new_raw} outside safe bounds "
                    f"[{REV_LIMIT_MIN_RPM}, {REV_LIMIT_MAX_RPM}]"
                )
            sc = img.rev_limit
            if sc.raw <= REV_LIMIT_ACTIVE_FLOOR:
                raise ValueError(
                    f"edits[{idx}] rev_limit base slot {sc.raw} is <= "
                    f"{REV_LIMIT_ACTIVE_FLOOR}; refusing to shift"
                )
            starget: tuple[Any, ...] = ("scalar", name)
            if starget in seen_targets:
                raise ValueError(f"edits[{idx}] duplicate target scalar {name!r}")
            seen_targets.add(starget)

            delta = new_raw - sc.raw
            updated_slots: list[dict[str, Any]] = []
            for s_idx, cur in enumerate(sc.slot_values):
                if cur <= REV_LIMIT_ACTIVE_FLOOR:
                    continue
                nxt = cur + delta
                if not (0 <= nxt <= 65535):
                    raise ValueError(
                        f"edits[{idx}] rev_limit slot {s_idx} overflows u16 ({nxt})"
                    )
                ecu_off = sc.offset + s_idx * 2
                f_off = c.file_offset_for(ecu_off, 2)
                if f_off is None:
                    raise ValueError(f"edits[{idx}] rev_limit slot 0x{ecu_off:05X} unbacked")
                if delta != 0:
                    struct.pack_into(">H", memo, ecu_off, nxt)
                    allowed_plain_bytes.update((f_off, f_off + 1))
                updated_slots.append(
                    {"slot": s_idx, "offset": f"0x{ecu_off:05X}", "old": cur, "new": nxt}
                )
            if delta != 0:
                changes.append(
                    {
                        "kind": "scalar",
                        "name": "rev_limit",
                        "old_raw": sc.raw,
                        "new_raw": new_raw,
                        "delta": delta,
                        "slots": updated_slots,
                    }
                )
        else:
            raise ValueError(
                f"edits[{idx}] unsupported edit kind {kind!r}; expected 'table' or 'scalar'"
            )

    split_mode = _choose_split_mode(cs_before, None)
    if not changes and cs_before.ok:
        out_bytes = raw_bytes
    else:
        out_bytes = _assemble_and_repair(
            c,
            memo,
            cal_base=layout.cal_base,
            cal_end=layout.cal_end,
            split_mode=split_mode,
        )

    out_plain = tk.decrypt(out_bytes)
    changed_indices = [
        i for i, (a, b) in enumerate(zip(c.plaintext, out_plain)) if a != b
    ]
    unexpected = [i for i in changed_indices if i not in allowed_plain_bytes]
    if unexpected:
        raise ValueError(
            f"internal guard: unexpected plaintext byte change at 0x{unexpected[0]:X}"
        )
    if out_plain[: tk.HEADER_SIZE] != c.header:
        raise ValueError("internal guard: 28-byte KTM header was unexpectedly modified")

    cs_after = verify_checksums(out_bytes)
    if not cs_after.ok:
        raise ValueError("internal guard: rebuilt container failed checksum verification")

    out_sha = hashlib.sha256(out_bytes).hexdigest()
    return BuildResult(
        source_sha256=source_sha,
        output_sha256=out_sha,
        output_bytes=out_bytes,
        byte_identical_to_source=(out_bytes == raw_bytes),
        ident=c.ident,
        map_id=c.map_number,
        eaddr_row=cs_before.eaddr_row,
        typ_t=cs_before.typ_t,
        family=layout.family,
        changes=changes,
        changed_plaintext_byte_count=len(changed_indices),
        checksums_before=cs_before,
        checksums_after=cs_after,
        split_mode=split_mode,
    )


# --- XDF export & formatting --------------------------------------------


def export_calibration_xdf(
    raw: bytes, *, title: str | None = None
) -> tuple[str, bytes]:
    """Export the calibration window ``.bin`` (64 or 128 KiB) and TunerPro 1.60 ``.xdf``."""
    img = read_image(raw)
    c = img.container
    cs = img.checksums
    if not cs.repair_supported or img.layout is None:
        raise ValueError(f"XDF export refused: {cs.repair_blocked_reason}")
    layout = img.layout
    cal_bytes = bytes(c.memo[layout.cal_base : layout.cal_end])

    hdr_title = title or (
        f"KTM Keihin {c.map_number or f'0x{c.ident:08X}'} "
        f"(eAddr[{layout.eaddr_row}], typT={cs.typ_t})"
    )
    desc = (
        f"Generated offline from KTM Keihin TuneECU .hex ident 0x{c.ident:08X} "
        f"(SHA-256 {c.raw_sha256[:16]}). Calibration window "
        f"0x{layout.cal_base:05X}..0x{layout.cal_end:05X} ({len(cal_bytes)} bytes, "
        f"0xFF-filled gaps). Source: {UPSTREAM_SOURCE} ({UPSTREAM_LICENSE}). "
        "Offline only; hardware_tested=false; live_binary_verified=false."
    )

    axis_defs: dict[str, tuple[int, int, str, str, int, bool]] = {
        "TPS": (layout.tps_off, MPOS, "%", "X/10", 1, False),
        "RPM": (layout.rpm_off, FREV, "RPM", "X", 0, True),
    }
    if layout.map_off is not None:
        axis_defs["MAP"] = (layout.map_off, MPOS, "hPa", "X", 0, False)
    if layout.irpm_off is not None:
        axis_defs["iRPM"] = (layout.irpm_off, FREV, "RPM", "X", 0, True)

    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<XDFFORMAT version="1.60">',
        "  <XDFHEADER>",
        "    <flags>0x1</flags>",
        "    <fileversion>1.0</fileversion>",
        f"    <deftitle>{_xml_escape(hdr_title)}</deftitle>",
        f"    <description>{_xml_escape(desc)}</description>",
        "    <author>GuzziOnBoard (from OpenShimFTDI@998e2f01)</author>",
        '    <BASEOFFSET offset="0" subtract="0" />',
        '    <DEFAULTS datasizeinbits="16" sigdigits="2" outputtype="1" '
        'signed="0" lsbfirst="0" float="0" />',
        f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{len(cal_bytes):X}" '
        'regioncolor="0x0" regionflags="0x0" name="Calibration" '
        f'desc="0x{layout.cal_base:05X}..0x{layout.cal_end:05X}" />',
        "  </XDFHEADER>",
    ]

    uid = 0x100
    for tbl in img.tables.values():
        uid += 1
        sp = tbl.spec
        flags = "0x1" if sp.signed else "0x0"
        bits = sp.elem_bytes * 8
        t_desc = (
            f"{sp.label} at ECU 0x{tbl.offset:05X} (cal+0x{sp.rel_off:05X})."
            + (
                f" Mirrored {sp.mirror_copies}x contiguously every "
                f"{CELLS_PER_TABLE * sp.elem_bytes} bytes; edit via ktm-hex build."
                if sp.mirror_copies > 1
                else ""
            )
        )
        x_off, x_cnt, x_unit, x_eq, x_dec, x_row = axis_defs[sp.x_axis]
        y_off, y_cnt, y_unit, y_eq, y_dec, y_row = axis_defs[sp.y_axis]
        lines.extend(
            (
                f'  <XDFTABLE uniqueid="0x{uid:X}" flags="0x0">',
                f"    <title>{_xml_escape(sp.label)}</title>",
                f"    <description>{_xml_escape(t_desc)}</description>",
                tk._xdf_axis_xml("x", x_off, x_cnt, x_unit, x_eq, x_dec, is_row=x_row),
                tk._xdf_axis_xml("y", y_off, y_cnt, y_unit, y_eq, y_dec, is_row=y_row),
                '    <XDFAXIS id="z">',
                f'      <EMBEDDEDDATA mmedtypeflags="{flags}" '
                f'mmedaddress="0x{sp.rel_off:X}" mmedelementsizebits="{bits}" '
                f'mmedrowcount="{FREV}" mmedcolcount="{MPOS}" '
                f'mmedmajorstridebits="{bits}" mmedminorstridebits="0" />',
                f"      <units>{_xml_escape(sp.unit)}</units>",
                f"      <decimalpl>{sp.decimals}</decimalpl>",
                f'      <MATH equation="{_xml_escape(sp.equation)}">',
                '        <VAR id="X" />',
                "      </MATH>",
                "    </XDFAXIS>",
                "  </XDFTABLE>",
            )
        )

    if img.rev_limit is not None:
        uid += 1
        sc = img.rev_limit
        lines.extend(
            (
                f'  <XDFCONSTANT uniqueid="0x{uid:X}">',
                "    <title>Rev limit (RPM, primary slot)</title>",
                "    <description>"
                f"Primary slot at ECU 0x{sc.offset:05X} (cal+0x{sc.rel_offset:04X}). "
                f"KTM typT={cs.typ_t} shifts {sc.slot_count} consecutive u16be slots "
                "where > 4096 by the same delta; edit via ktm-hex build."
                "</description>",
                '    <EMBEDDEDDATA mmedtypeflags="0x0" '
                f'mmedaddress="0x{sc.rel_offset:X}" mmedelementsizebits="16" />',
                "    <units>RPM</units>",
                "    <decimalpl>0</decimalpl>",
                '    <MATH equation="X"><VAR id="X" /></MATH>',
                "  </XDFCONSTANT>",
            )
        )

    lines.append("</XDFFORMAT>")
    return "\n".join(lines) + "\n", cal_bytes


def format_report(info: dict[str, Any]) -> str:
    """Format an inspection dictionary for ``--text`` CLI output."""
    cs = info["checksums"]
    lines = [
        f"KTM Keihin TuneECU .hex: {info['path']} ({info['size']} bytes)",
        f"  SHA-256:    {info['raw_sha256']}",
        f"  Map ID:     {info['map_id'] or '<empty>'}  ident={info['ident']}  "
        f"eAddr={info['eaddr_row']}  typT={info['typ_t']}  role={info['ecu_role']}",
        f"  Family:     {info['family'] or 'unknown'}",
        f"  Model str:  {info['model_string'] or '<none>'}",
        f"  Cal region: {info['cal_region']}  blocks={info['block_count']}",
        f"  Checksums:  ok={cs['ok']}  footer_cal_ok={cs['footer_cal_ok']}  "
        f"fw_ok={cs['fw_ok']}  trailer={cs['trailer_split']} (ok={cs['trailer_ok']})",
    ]
    if cs["repair_blocked_reason"]:
        lines.append(f"  Blocked:    {cs['repair_blocked_reason']}")
    if info["scalars"].get("rev_limit"):
        rl = info["scalars"]["rev_limit"]
        lines.append(
            f"  Rev limit:  {rl['raw']} RPM (slots={rl['slot_values']}, "
            f"advisory_max={rl['advisory_max_rpm']})"
        )
    if info["tables"]:
        lines.append(f"  Tables ({len(info['tables'])}):")
        for name, t in info["tables"].items():
            lines.append(
                f"    {name:<16} {t['offset']}  {t['rows']}x{t['cols']} "
                f"{t['y_axis']}x{t['x_axis']}  raw=[{t['raw_min']}, {t['raw_max']}]"
                + (" (MIRROR MISMATCH)" if not t["mirrors_match"] else "")
            )
    lines.append("  Status:     offline-only, hardware_tested=false, live_binary_verified=false")
    return "\n".join(lines)


def build_synthetic_hex(
    ident: int,
    *,
    map_id: str = "KM610EU050E001FI",
    description: str = "Synthetic KTM Keihin fixture",
    rev_limit_rpm: int = 9500,
    model_string: str = "990 Super Duke",
    split_mode: str = "cal_end",
    fill_tables: bool = True,
) -> bytes:
    """Build a checksum-valid synthetic KTM Keihin ``.hex`` for tests/demos."""
    if ident not in KTM_MTYPE:
        raise ValueError(f"unknown KTM ident 0x{ident:08X}")
    eaddr_row, ebloc_row, typ_t, _ = KTM_MTYPE[ident]
    layout = LAYOUTS[eaddr_row]
    blocks = KTM_EBLOC[ebloc_row]

    memo = bytearray(b"\xff" * tk.MEMORY_SIZE)
    for addr, length in blocks:
        memo[addr : addr + length] = b"\x00" * length

    # Monotonic axes
    for i in range(FREV):
        rpm = i * 400
        struct.pack_into(">H", memo, layout.cal_base + layout.rpm_off + i * 2, rpm)
        if layout.irpm_off is not None:
            struct.pack_into(">H", memo, layout.cal_base + layout.irpm_off + i * 2, rpm)
    for i in range(MPOS):
        struct.pack_into(">H", memo, layout.cal_base + layout.tps_off + i * 2, i * 50)
        if layout.map_off is not None:
            struct.pack_into(
                ">H", memo, layout.cal_base + layout.map_off + i * 2, 200 + i * 42
            )

    if fill_tables:
        for t_idx, sp in enumerate(layout.tables):
            abs_off = layout.cal_base + sp.rel_off
            copy_bytes = CELLS_PER_TABLE * sp.elem_bytes
            for cell in range(CELLS_PER_TABLE):
                if sp.elem_bytes == 1:
                    val = (cell + t_idx * 7) % 200
                    memo[abs_off + cell] = val
                elif sp.signed:
                    val = ((cell % 40) - 10) * 5
                    struct.pack_into(">h", memo, abs_off + cell * 2, val)
                else:
                    val = 100 + t_idx * 10 + cell
                    struct.pack_into(">H", memo, abs_off + cell * 2, val)
            primary = bytes(memo[abs_off : abs_off + copy_bytes])
            for k in range(1, sp.mirror_copies):
                memo[abs_off + k * copy_bytes : abs_off + (k + 1) * copy_bytes] = primary

    if layout.rev_off is not None:
        for s in range(rev_limit_slot_count(typ_t)):
            struct.pack_into(
                ">H", memo, layout.cal_base + layout.rev_off + s * 2, rev_limit_rpm + s * 50
            )
    if layout.model_str_off is not None and model_string:
        enc = model_string.encode("ascii")[:15]
        start = layout.cal_base + layout.model_str_off
        memo[start : start + len(enc)] = enc

    # Firmware footer checksum & marker (matches header[22:24] = ident & 0xFFFF)
    fw_start = min(a for a, _ in blocks if a < layout.cal_base)
    memo[layout.cal_base - 4 : layout.cal_base - 2] = tk.MARKER_BYTES
    memo[layout.cal_end - 4 : layout.cal_end - 2] = tk.MARKER_BYTES
    target_fw_cs = ident & 0xFFFF
    cur_fw_cs = tk._u16be_sum(memo, fw_start, layout.cal_base - 4)
    # Place compensating u16be word at fw_start so fw_sum == ident & 0xFFFF
    cur_with_marker = (cur_fw_cs + 0xAAAA) & 0xFFFF
    comp = (target_fw_cs - cur_with_marker) & 0xFFFF
    struct.pack_into(">H", memo, fw_start, comp)
    struct.pack_into(">H", memo, layout.cal_base - 2, target_fw_cs)

    cal_cs = tk._u16be_sum(memo, layout.cal_base, layout.cal_end - 2)
    struct.pack_into(">H", memo, layout.cal_end - 2, cal_cs)

    header = bytearray(tk.HEADER_SIZE)
    struct.pack_into("<I", header, 0, tk.BLOCK_MAGIC + 1)
    id_bytes = map_id.encode("ascii")[:16]
    header[4 : 4 + len(id_bytes)] = id_bytes
    struct.pack_into(">I", header, 20, ident)
    desc_bytes = description.encode("ascii")

    parts = [
        bytes(header),
        struct.pack("<H", len(desc_bytes)),
        desc_bytes,
        b"nfo",
        bytes((len(blocks),)),
    ]
    for addr, length in blocks:
        parts.append(struct.pack("<II", addr, length))
    for addr, length in blocks:
        parts.append(bytes(memo[addr : addr + length]))
    exp_base, exp_end = tk._trailer_sums_for_memo(
        memo, blocks, layout.cal_base, layout.cal_end
    )
    sums = exp_base if split_mode == "cal_base" else exp_end
    parts.append(struct.pack("<II", sums[0], sums[1]))
    return tk.encrypt(b"".join(parts))
