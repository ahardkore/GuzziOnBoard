"""Walbro ECUA-1 (Benelli, TuneECU .hex) offline codec, checksums, and editor.

Offline, stdlib-only module covering the TuneECU 2.5.x ``.hex`` container for
Benelli Walbro ECUA-1 ECUs (header type ``104`` / ``0x68``, 34 ``mType`` IDs
across 6 ``eAddr`` rows ``55..60`` and 7 ``eBloc`` layouts ``60..66``, all
``valid_mod == 0``):

* **Dual-map 1130 Euro 2 (10 IDs, ``p7 = 0x40``):** ``eAddr[55..59]``,
  ``typT = 2049, 2050, 2051, 2053`` — Tornado Tre 1130 (``A10101``,
  ``A10201``) and TnT 1130 (``TNT01AL`` .. ``TNTUSA01``).
* **Dual-map 1130 Euro 3 (16 IDs, ``p7 = 0x41``):** ``eAddr[60]``,
  ``typT = 2056, 2064`` — TnT 1130 and Tre-K 1130 (``TNT02``, ``TREK02``,
  ``TNT101`` .. ``TNT602``, ``TREK102`` .. ``TREK404``).
* **Dual-map TnT R160 (2 IDs, ``p7 = 0x42``):** ``eAddr[60]``,
  ``typT = 2064`` — ``TNTR102``, ``TNTR402``.
* **Single-map 899 (6 IDs, ``p7 = 0x43``):** ``eAddr[60]``,
  ``typT = 2058`` (``(typT & 0xA) == 10``, Map 0 only — no Map 1 nodes in
  ``Tune.tvMap_Define``) — TnT 899 and Tre-K 899 (``TNT9101`` .. ``TNT9403``,
  ``TREK9101`` .. ``TREK9401``).

Format & checksum summary
-------------------------
* Reuses the CBC-like XOR obfuscation (``decrypt`` / ``encrypt``),
  ``_u16be_sum``, and dual ``u32le`` trailer-sum helper from
  :mod:`guzzionboard.xdfs.triumph.triumph_keihin` (without altering that
  module).
* Calibration window is ``0x10000..0x20000`` (64 KiB, ``eAddr[0] == 0x20010``).
  Like Sagem, Walbro 2D tables (32 RPM rows x 16 TPS columns) are stored
  **column-major** (TPS column outer, RPM row inner); unlike Sagem, multi-byte
  words (fuel tables, RPM axis, rev limit, idle RPM) are **big-endian**.
* Because ``typT >= 80`` (``2049..2064``), ``IMap.encodeHex`` preserves
  ``header[0:28]`` verbatim (including the 16-byte ASCII map ID at
  ``header[4:20]``) and does **not** write ``header[14:16]``.
* **Stored container checksum (verified & repaired):** the 8-byte dual
  ``u32le`` trailer appended after the block payloads. ``IMap.encodeHex``
  splits at ``cal_end = 0x20000`` (all ``eBloc[60..66]`` blocks are below
  ``0x20000``, so ``(sum_all_bytes, 0)``). Legacy ``cal_base = 0x10000`` split
  ``(sum_fw_bytes, sum_cal_bytes)`` is also accepted and preserved on edit.
* **Synthesized flash calibration checksum (computed & reported, NOT stored in
  ``.hex``):** all ``eBloc[60..66]`` layouts terminate at ``0x1FE20`` or
  ``0x1F440`` and do not contain ``0x1FFFE``. During ``BuildRestoreMap`` /
  ``MakeMemRestore`` (``IMap.cs:709, 916-945``), TuneECU computes the BE16 word
  sum of ``0x10000..0x1FFFE`` (32,767 words, unmapped bytes ``0xFF``) and
  appends a synthesized 32-byte flash frame at ``0x1FFE0`` containing
  ``30 x 0xFF`` followed by that BE16 word at ``0x1FFFE``. This module reports
  the value before and after edits but cannot verify it against an on-disk
  field.
* Exposes pure calibration maps only: ``F0``, ``I0`` (and ``F1``, ``I1`` when
  ``has_map1`` is ``True``), plus ``rev_limit_0``, ``fan_temp_0``,
  ``idle_rpm_0`` (and ``*_1`` at ``+off_map`` when ``has_map1``). **No** O2
  sensor device switches (``eAddr[35..36]``) are exposed for editing.
* **Upstream discrepancy fixed:** ``IMap.cs:1427`` omits ``+ num`` (``offMap``)
  when reading the ``+1`` fan-off hysteresis byte while updating Map 1's thermo
  fan temperature. This module reads ``memo[fan_addr + 1]`` for the selected
  map so editing ``fan_temp_1`` preserves Map 1's own hysteresis.

Provenance & evidence limits
----------------------------
* Clean-room transcription from ``AGroupOfBears/OpenShimFTDI`` commit
  ``998e2f01874f147b0829d4fdfb1481591c644255`` (``GPL-3.0``):
  ``reference/tuneecu-windows/2.5.8/TuneLibrary/Tune.cs``,
  ``reference/tuneecu-windows/2.5.8/TuneECU/ISOMain.cs``, and
  ``Deps/TuneECU v2.5.5/.../IMap.cs``.
* **No real Walbro ``.hex`` binary is bundled or verified here**
  (``live_binary_verified = False``). Only the shared TuneECU XOR/CBC codec
  and ``b"nfo"`` framing were cross-checked on bundled Triumph ``20207Map.hex``.
  All 34 Walbro ``mType`` IDs are verified on synthetic round-trip fixtures.
* Offline only (``hardware_tested = False``); never opens any FTDI/serial/CAN
  transport and does not import K-Line flashing or security-key code.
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
HDR_TYPE_WALBRO = 104
LIVE_BINARY_VERIFIED = False

CAL_BASE = 0x10000
CAL_END = 0x20000
CAL_SIZE = CAL_END - CAL_BASE  # 0x10000 (64 KiB)
FLASH_FRAME_ADDR = 0x1FFE0
FLASH_CHECKSUM_ADDR = 0x1FFFE
FREV = 32  # RPM row count ((eAddr[10] >> 16) & 0xFE == 32 for all rows 55..60)
MPOS = 16  # TPS column count

REV_LIMIT_MIN_RPM = 4100  # IMap.cs:1388 skips slots <= 4096
REV_LIMIT_MAX_RPM = 16000
FAN_TEMP_MIN_C = 50
FAN_TEMP_MAX_C = 125
IDLE_RPM_MIN = 500
IDLE_RPM_MAX = 4000

NOT_CLAIMED: tuple[str, ...] = (
    "No real Benelli Walbro ECUA-1 TuneECU .hex binary is bundled in this "
    "repository; all 34 mType IDs are derived from OpenShimFTDI@998e2f01 source "
    "and verified on synthetic round-trip fixtures only.",
    "The Walbro flash calibration checksum (BE16 word sum of 0x10000..0x1FFFE) "
    "is NOT stored inside the .hex file; TuneECU synthesizes it into a 32-byte "
    "trailing flash frame at 0x1FFE0 (word at 0x1FFFE) during flashing. Only "
    "the 8-byte dual u32le container trailer is verified and repaired on disk.",
    "Triumph Keihin (hdr[0]=103), KTM Keihin (hdr[0]=97), and Sagem "
    "MC1000/MC2000 (hdr[0]=100) are handled by their respective modules.",
    "Container header type 109 and embedded non-zero trim suffixes "
    "(>=12,292 bytes) are refused.",
    "O2 sensor device switches (eAddr[35..36]) are not exposed for editing.",
    "Offline only (hardware_tested=false); no FTDI/K-Line flashing or seed/key "
    "code is included.",
)

# --- TuneLibrary 2.5.8 tables (OpenShimFTDI@998e2f01) -------------------

# Tune.kRevMax[10]
K_REV_MAX: tuple[int, ...] = (
    65535,
    9900,
    10000,
    10300,
    11000,
    10800,
    11300,
    8800,
    11500,
    12000,
)

# Tune.walbroID[52]
WALBRO_IDS: tuple[str, ...] = (
    "",
    "A10101",
    "A10201",
    "TNT01AL",
    "TNT05AN",
    "TNT02AR",
    "TNT03AR",
    "TNT01AS",
    "TNT01AU",
    "TNT01AUF",
    "TNTUSA01",
    "TNT02",
    "",
    "TREK02",
    "",
    "",
    "TNT101",
    "TNT103",
    "TNT201",
    "TNT202",
    "TNT402",
    "",
    "TNT601",
    "TNT602",
    "TNTR102",
    "TNTR402",
    "",
    "",
    "",
    "",
    "",
    "",
    "TREK102",
    "TREK103",
    "TREK105",
    "TREK401",
    "",
    "",
    "TREK404",
    "",
    "TNT9101",
    "TNT9402",
    "TNT9403",
    "",
    "",
    "",
    "",
    "",
    "TREK9101",
    "TREK9102",
    "TREK9401",
    "",
)

# Tune.mType[682..715]: ident (BE32 header[20:24]) ->
#   (eaddr_row, ebloc_row, model_code_p3, typ_t, p6, p7)
# All 34 entries have p5 == 0x100 and eAddr[39] == 0 (valid_mod == 0).
WALBRO_MTYPE: dict[int, tuple[int, int, int, int, int, int]] = {
    0x0032C84C: (59, 64, 0x4102, 2053, 0x0501, 0x40),  # A10101
    0x0034C84C: (59, 64, 0x4102, 2053, 0x0502, 0x40),  # A10201
    0x0000A734: (55, 60, 0x4002, 2049, 0x0303, 0x40),  # TNT01AL
    0x000FBB88: (56, 61, 0x4002, 2049, 0x0304, 0x40),  # TNT05AN
    0x000FBCE8: (57, 62, 0x4004, 2050, 0x0305, 0x40),  # TNT02AR
    0x0011BCE8: (57, 62, 0x4004, 2050, 0x0306, 0x40),  # TNT03AR
    0x0000BD8C: (58, 63, 0x4006, 2051, 0x0307, 0x40),  # TNT01AS
    0x0014BD7E: (58, 63, 0x4006, 2051, 0x0308, 0x40),  # TNT01AU
    0x0015BD7E: (58, 63, 0x4006, 2051, 0x0309, 0x40),  # TNT01AUF
    0x0064C84C: (59, 64, 0x4102, 2053, 0x030A, 0x40),  # TNTUSA01
    0x0001CC74: (60, 65, 0x4104, 2056, 0x030B, 0x41),  # TNT02
    0x0002CC74: (60, 65, 0x4104, 2056, 0x030B, 0x41),  # TNT02
    0x00C8CC74: (60, 65, 0x4104, 2056, 0x020D, 0x41),  # TREK02
    0x00FACC74: (60, 65, 0x4104, 2056, 0x020D, 0x41),  # TREK02
    0x277CCC74: (60, 65, 0x4104, 2056, 0x0310, 0x41),  # TNT101
    0x2844CC74: (60, 65, 0x4104, 2056, 0x0311, 0x41),  # TNT103
    0x4E8CCC74: (60, 65, 0x4104, 2056, 0x0312, 0x41),  # TNT201
    0x4EF0CC74: (60, 65, 0x4104, 2056, 0x0313, 0x41),  # TNT202
    0x9D10CC74: (60, 65, 0x4104, 2056, 0x0314, 0x41),  # TNT402
    0xEACCCC74: (60, 65, 0x4104, 2064, 0x0316, 0x41),  # TNT601
    0xEB30CC74: (60, 65, 0x4104, 2064, 0x0317, 0x41),  # TNT602
    0x27E2CC74: (60, 65, 0x4104, 2064, 0x0518, 0x42),  # TNTR102
    0x9D12CC74: (60, 65, 0x4104, 2064, 0x0519, 0x42),  # TNTR402
    0x27D9CC74: (60, 65, 0x4104, 2056, 0x0220, 0x41),  # TREK102
    0x283DCC74: (60, 65, 0x4104, 2056, 0x0221, 0x41),  # TREK103
    0x2905CC74: (60, 65, 0x4104, 2056, 0x0222, 0x41),  # TREK105
    0x9CA5CC74: (60, 65, 0x4104, 2056, 0x0223, 0x41),  # TREK401
    0x9DD1CCA2: (60, 66, 0x4107, 2056, 0x0226, 0x41),  # TREK404
    0x277DCC74: (60, 65, 0x4104, 2058, 0x0928, 0x43),  # TNT9101
    0x9D11CC74: (60, 65, 0x4104, 2058, 0x0929, 0x43),  # TNT9402
    0x9D75CC74: (60, 65, 0x4104, 2058, 0x092A, 0x43),  # TNT9403
    0x277BCC74: (60, 65, 0x4104, 2058, 0x0830, 0x43),  # TREK9101
    0x27DFCC74: (60, 65, 0x4104, 2058, 0x0831, 0x43),  # TREK9102
    0x9CABCC74: (60, 65, 0x4104, 2058, 0x0832, 0x43),  # TREK9401
}

# Tune.eBloc[60..66]
WALBRO_EBLOC: dict[int, tuple[tuple[int, int], ...]] = {
    60: (
        (0x0, 0x160),
        (0x200, 0xAA00),
        (0x19900, 0x1E60),
        (0x1B900, 0x10C0),
        (0x1CA60, 0x1FA0),
        (0x1EB80, 0x10E0),
        (0x1FD00, 0x120),
    ),
    61: (
        (0x0, 0x160),
        (0x200, 0xBEC0),
        (0x19900, 0x1E60),
        (0x1B900, 0x10C0),
        (0x1CA60, 0x1FA0),
        (0x1EB80, 0x10E0),
        (0x1FD00, 0x120),
    ),
    62: (
        (0x0, 0x160),
        (0x200, 0xC020),
        (0x19900, 0x1E60),
        (0x1B900, 0x10C0),
        (0x1CA60, 0x1FA0),
        (0x1EB80, 0x10E0),
        (0x1FD00, 0x120),
    ),
    63: (
        (0x0, 0x160),
        (0x200, 0xC0A0),
        (0x19900, 0x1E60),
        (0x1B900, 0x10C0),
        (0x1CA60, 0x1FA0),
        (0x1EB80, 0x10E0),
        (0x1FD00, 0x120),
    ),
    64: (
        (0x0, 0x160),
        (0x200, 0xCCA0),
        (0x18900, 0x2060),
        (0x1AB00, 0x11C0),
        (0x1BD60, 0x21A0),
        (0x1E080, 0x11E0),
        (0x1F300, 0x140),
    ),
    65: (
        (0x0, 0x160),
        (0x200, 0xD0E0),
        (0x18900, 0x33C0),
        (0x1BD60, 0x3500),
        (0x1F300, 0x140),
    ),
    66: (
        (0x0, 0x160),
        (0x200, 0xD100),
        (0x18900, 0x33C0),
        (0x1BD60, 0x3500),
        (0x1F300, 0x140),
    ),
}

# Tune.eAddr[55..60] calibration-relative offsets (all have eAddr[0] == 0x20010,
# eAddr[10] >> 16 == 0x20 -> 32 RPM rows, eAddr[39] == 0).
# Rows 55/56, 57/58 share calibration map offsets and differ only in eAddr[36]
# (unexposed O2 device switch) and eBloc; rows 59/60 differ in eAddr[2]
# (fallback rev_max) and eAddr[36].
_WALBRO_EADDR_FIELDS: dict[int, dict[str, int]] = {
    55: {
        "rev": 0xC854,
        "rev_max_fallback": 0x283C,
        "idle": 0xC870,
        "fan": 0xC876,
        "rpm": 0xBB60,
        "f0": 0x9900,
        "f1": 0xCB8C,
        "i0": 0xA500,
        "i1": 0xD78C,
        "tps": 0xBB00,
        "off_map": 0x328C,
    },
    56: {
        "rev": 0xC854,
        "rev_max_fallback": 0x283C,
        "idle": 0xC870,
        "fan": 0xC876,
        "rpm": 0xBB60,
        "f0": 0x9900,
        "f1": 0xCB8C,
        "i0": 0xA500,
        "i1": 0xD78C,
        "tps": 0xBB00,
        "off_map": 0x328C,
    },
    57: {
        "rev": 0xC854,
        "rev_max_fallback": 0x283C,
        "idle": 0xC870,
        "fan": 0xC876,
        "rpm": 0xBB60,
        "f0": 0x9900,
        "f1": 0xCB90,
        "i0": 0xA500,
        "i1": 0xD790,
        "tps": 0xBB00,
        "off_map": 0x3290,
    },
    58: {
        "rev": 0xC854,
        "rev_max_fallback": 0x283C,
        "idle": 0xC870,
        "fan": 0xC876,
        "rpm": 0xBB60,
        "f0": 0x9900,
        "f1": 0xCB90,
        "i0": 0xA500,
        "i1": 0xD790,
        "tps": 0xBB00,
        "off_map": 0x3290,
    },
    59: {
        "rev": 0xBB54,
        "rev_max_fallback": 0x2EE0,
        "idle": 0xBB70,
        "fan": 0xBB76,
        "rpm": 0xAD60,
        "f0": 0x8900,
        "f1": 0xBE9C,
        "i0": 0x9500,
        "i1": 0xCA9C,
        "tps": 0xAD00,
        "off_map": 0x359C,
    },
    60: {
        "rev": 0xBB54,
        "rev_max_fallback": 0x283C,
        "idle": 0xBB70,
        "fan": 0xBB76,
        "rpm": 0xAD60,
        "f0": 0x8900,
        "f1": 0xBE9C,
        "i0": 0x9500,
        "i1": 0xCA9C,
        "tps": 0xAD00,
        "off_map": 0x359C,
    },
}

_FAMILY_BY_P7: dict[int, str] = {
    0x40: "Benelli TnT 1130 / Tornado Tre 1130 (Euro 2, dual-map)",
    0x41: "Benelli TnT 1130 / Tre-K 1130 (Euro 3, dual-map)",
    0x42: "Benelli TnT R160 1130 (Euro 3, dual-map)",
    0x43: "Benelli TnT 899 / Tre-K 899 (single-map)",
}


def has_map1_for_typ(typ_t: int) -> bool:
    """Return True when ``Tune.tvMap_Define`` exposes Map 1 tables/scalars."""
    return (typ_t & 0xA) != 10


def _fuel_advisory_max(typ_t: int) -> int:
    if (typ_t & 0x10) == 0x10:
        return 11800
    if (typ_t & 0x08) == 0x08:
        return 9000
    return 4800


def _walbro_id_for_p6(p6: int) -> str:
    idx = p6 & 0xFF
    if 0 < idx < len(WALBRO_IDS) and WALBRO_IDS[idx]:
        return WALBRO_IDS[idx]
    return ""


def _advisory_rev_max(p6: int, fallback: int) -> int:
    idx = (p6 >> 8) & 0xFF
    if 0 < idx < len(K_REV_MAX):
        return K_REV_MAX[idx]
    return fallback


def _fan_raw_to_c(raw: int) -> int:
    return int(round(raw / 1.6 - 30.0))


def _fan_c_to_raw(temp_c: int) -> int:
    return int(round((temp_c + 30) * 1.6))


def _scale_tps_axis(raw_bytes: list[int]) -> list[int]:
    """Scale 16 raw TPS bytes to 0.1% integer steps per ``IMap.SetWalbroTable``."""
    last = raw_bytes[-1]
    if last == 0:
        return [0] * len(raw_bytes)
    denom = last / 1000.0
    return [int(round(v / denom)) for v in raw_bytes]


@dataclass(frozen=True)
class TableSpec:
    name: str
    label: str
    map_slot: int
    addr: int
    rows: int
    cols: int
    elem_bytes: int
    unit: str
    equation: str
    decimals: int
    advisory_min: float
    advisory_max: float


@dataclass(frozen=True)
class LayoutSpec:
    eaddr_row: int
    typ_t: int
    has_map1: bool
    make: str
    family: str
    rpm_addr: int
    tps_addr: int
    off_map: int
    rev_addr_0: int
    idle_addr_0: int
    fan_addr_0: int
    rev_addr_1: int | None
    idle_addr_1: int | None
    fan_addr_1: int | None
    rev_max_fallback: int
    tables: tuple[TableSpec, ...]


def _build_layout(eaddr_row: int, typ_t: int, p7: int) -> LayoutSpec:
    f = _WALBRO_EADDR_FIELDS[eaddr_row]
    dual = has_map1_for_typ(typ_t)
    fuel_max = float(_fuel_advisory_max(typ_t))
    tables: list[TableSpec] = [
        TableSpec(
            name="F0",
            label="F (Map 0)",
            map_slot=0,
            addr=CAL_BASE + f["f0"],
            rows=FREV,
            cols=MPOS,
            elem_bytes=2,
            unit="counts",
            equation="X",
            decimals=0,
            advisory_min=0.0,
            advisory_max=fuel_max,
        ),
        TableSpec(
            name="I0",
            label="I (Map 0)",
            map_slot=0,
            addr=CAL_BASE + f["i0"],
            rows=FREV,
            cols=MPOS,
            elem_bytes=1,
            unit="deg",
            equation="X*0.25-10",
            decimals=2,
            advisory_min=-8.0,
            advisory_max=60.0,
        ),
    ]
    if dual:
        tables.extend(
            (
                TableSpec(
                    name="F1",
                    label="F (Map 1)",
                    map_slot=1,
                    addr=CAL_BASE + f["f1"],
                    rows=FREV,
                    cols=MPOS,
                    elem_bytes=2,
                    unit="counts",
                    equation="X",
                    decimals=0,
                    advisory_min=0.0,
                    advisory_max=fuel_max,
                ),
                TableSpec(
                    name="I1",
                    label="I (Map 1)",
                    map_slot=1,
                    addr=CAL_BASE + f["i1"],
                    rows=FREV,
                    cols=MPOS,
                    elem_bytes=1,
                    unit="deg",
                    equation="X*0.25-10",
                    decimals=2,
                    advisory_min=-8.0,
                    advisory_max=60.0,
                ),
            )
        )
    off_map = f["off_map"]
    return LayoutSpec(
        eaddr_row=eaddr_row,
        typ_t=typ_t,
        has_map1=dual,
        make="Benelli",
        family=_FAMILY_BY_P7.get(p7, "Benelli Walbro ECUA-1"),
        rpm_addr=CAL_BASE + f["rpm"],
        tps_addr=CAL_BASE + f["tps"],
        off_map=off_map,
        rev_addr_0=CAL_BASE + f["rev"],
        idle_addr_0=CAL_BASE + f["idle"],
        fan_addr_0=CAL_BASE + f["fan"],
        rev_addr_1=CAL_BASE + f["rev"] + off_map if dual else None,
        idle_addr_1=CAL_BASE + f["idle"] + off_map if dual else None,
        fan_addr_1=CAL_BASE + f["fan"] + off_map if dual else None,
        rev_max_fallback=f["rev_max_fallback"],
        tables=tuple(tables),
    )


def _is_walbro_candidate(raw: bytes | bytearray | memoryview) -> bool:
    if len(raw) < tk.HEADER_SIZE + 6:
        return False
    magic = int.from_bytes(raw[:4], "little")
    return (magic & 0xFFFFFFF0) == tk.BLOCK_MAGIC and raw[0] == HDR_TYPE_WALBRO


# --- container parsing --------------------------------------------------


@dataclass(frozen=True)
class Container:
    size: int
    raw_sha256: str
    plaintext: bytes
    header: bytes
    hdr_type: int
    description_bytes: bytes
    description: str
    blocks: tuple[tuple[int, int], ...]
    block_file_offsets: tuple[tuple[int, int, int], ...]
    trailer_offset: int | None
    trailer_sums: tuple[int, int] | None
    trailing_suffix: bytes
    has_nonzero_trim_table: bool
    ident: int
    walbro_id: str
    map_id: str
    memo: bytes

    def file_offset_for(self, ecu_addr: int, length: int = 1) -> int | None:
        end = ecu_addr + length
        for addr, blen, f_off in self.block_file_offsets:
            if addr <= ecu_addr and end <= addr + blen:
                return f_off + (ecu_addr - addr)
        return None


def parse_container(raw: bytes) -> Container:
    """Decrypt, validate framing, and scatter a Walbro TuneECU ``.hex`` container."""
    tk._check_buffer_bounds(raw, min_len=tk.HEADER_SIZE + 6)
    raw_bytes = bytes(raw)
    img = tk.decrypt(raw_bytes)
    magic = struct.unpack_from("<I", img, 0)[0]
    if (magic & 0xFFFFFFF0) != tk.BLOCK_MAGIC:
        raise ValueError(f"not a TuneECU .hex container (decoded magic 0x{magic:08X})")
    hdr_type = img[0]
    if hdr_type != HDR_TYPE_WALBRO:
        raise ValueError(
            f"expected Walbro TuneECU header type {HDR_TYPE_WALBRO}, got {hdr_type}"
        )
    header = img[: tk.HEADER_SIZE]
    desc_len = struct.unpack_from("<H", img, tk.HEADER_SIZE)[0]
    nfo_off = tk.HEADER_SIZE + 2 + desc_len
    if nfo_off + 4 > len(img):
        raise ValueError("truncated TuneECU description header")
    desc_bytes = img[tk.HEADER_SIZE + 2 : nfo_off]
    if img[nfo_off : nfo_off + 3] != b"nfo":
        raise ValueError(f"expected b'nfo' marker at 0x{nfo_off:X}")
    block_count = img[nfo_off + 3]
    if block_count == 0:
        raise ValueError("TuneECU container declares zero blocks")
    pairs_off = nfo_off + 4
    data_off = pairs_off + block_count * 8
    if data_off > len(img):
        raise ValueError("truncated TuneECU block table")

    blocks: list[tuple[int, int]] = []
    block_file_offsets: list[tuple[int, int, int]] = []
    cur = data_off
    for i in range(block_count):
        addr, length = struct.unpack_from("<II", img, pairs_off + i * 8)
        if length == 0:
            raise ValueError(f"TuneECU block {i} has zero length")
        if addr + length > tk.MEMORY_SIZE:
            raise ValueError(f"TuneECU block {i} exceeds 1 MiB address space")
        if cur + length > len(img):
            raise ValueError(f"TuneECU block {i} extends past end of file")
        blocks.append((addr, length))
        block_file_offsets.append((addr, length, cur))
        cur += length

    prev_end = -1
    for addr, length in sorted(blocks):
        if addr < prev_end:
            raise ValueError(f"overlapping TuneECU blocks near 0x{addr:X}")
        prev_end = addr + length

    rem = len(img) - cur
    if rem == 0:
        trailer_offset = None
        trailer_sums = None
        trailing_suffix = b""
    elif rem >= 8:
        trailer_offset = cur
        trailer_sums = struct.unpack_from("<II", img, cur)
        trailing_suffix = img[cur + 8 :]
    else:
        raise ValueError(f"truncated TuneECU trailer ({rem} bytes; expected 8)")

    memo = bytearray(b"\xff" * tk.MEMORY_SIZE)
    for addr, length, f_off in block_file_offsets:
        memo[addr : addr + length] = img[f_off : f_off + length]

    ident = struct.unpack_from(">I", header, 20)[0]
    meta = WALBRO_MTYPE.get(ident)
    walbro_id = _walbro_id_for_p6(meta[4]) if meta is not None else ""
    hdr_ascii = header[4:20].decode("ascii", errors="replace").rstrip("\x00 ")
    map_id = hdr_ascii or walbro_id

    has_nonzero_trim = len(trailing_suffix) >= tk.TRIM_TABLE_MIN_BYTES and any(
        trailing_suffix
    )
    return Container(
        size=len(raw_bytes),
        raw_sha256=hashlib.sha256(raw_bytes).hexdigest(),
        plaintext=img,
        header=header,
        hdr_type=hdr_type,
        description_bytes=desc_bytes,
        description=desc_bytes.decode("ascii", errors="replace"),
        blocks=tuple(blocks),
        block_file_offsets=tuple(block_file_offsets),
        trailer_offset=trailer_offset,
        trailer_sums=trailer_sums,
        trailing_suffix=trailing_suffix,
        has_nonzero_trim_table=has_nonzero_trim,
        ident=ident,
        walbro_id=walbro_id,
        map_id=map_id,
        memo=bytes(memo),
    )


# --- checksums ----------------------------------------------------------


@dataclass(frozen=True)
class ChecksumReport:
    ok: bool
    repair_supported: bool
    repair_blocked_reason: str
    hdr_type: int
    ident: int
    walbro_id: str
    map_id: str
    eaddr_row: int | None
    ebloc_row: int | None
    model_code: int | None
    typ_t: int | None
    has_map1: bool | None
    make: str | None
    family: str | None
    trailer_split: str
    trailer_offset: int | None
    trailer_stored: tuple[int, int] | None
    trailer_expected_cal_base: tuple[int, int] | None
    trailer_expected_cal_end: tuple[int, int] | None
    trailer_ok: bool | None
    flash_cal_checksum: int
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
            "walbro_id": self.walbro_id,
            "map_id": self.map_id,
            "eaddr_row": self.eaddr_row,
            "ebloc_row": self.ebloc_row,
            "model_code": f"0x{self.model_code:04X}" if self.model_code is not None else None,
            "typ_t": self.typ_t,
            "has_map1": self.has_map1,
            "make": self.make,
            "family": self.family,
            "valid_mod": self.valid_mod,
            "live_binary_verified": self.live_binary_verified,
            "cal_region": f"0x{CAL_BASE:05X}..0x{CAL_END:05X}",
            "trailer_split": self.trailer_split,
            "trailer_offset": self.trailer_offset,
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
            "flash_cal_checksum": f"0x{self.flash_cal_checksum:04X}",
            "flash_cal_checksum_addr": f"0x{FLASH_CHECKSUM_ADDR:05X}",
            "flash_cal_frame_addr": f"0x{FLASH_FRAME_ADDR:05X}",
            "flash_cal_checksum_stored_in_hex": False,
            "plaintext_checksum_spans": [list(s) for s in self.plaintext_checksum_spans],
            "raw_sha256": self.raw_sha256,
            "size": self.size,
        }


def compute_flash_cal_checksum(memo: bytes | bytearray | memoryview) -> int:
    """Compute TuneECU ``MapChecksum(0x10000)`` (BE16 word sum, 0x10000..0x1FFFE)."""
    return tk._u16be_sum(memo, CAL_BASE, FLASH_CHECKSUM_ADDR)


def verify_checksums(raw_or_container: bytes | Container) -> ChecksumReport:
    """Verify the Walbro dual ``u32le`` trailer and report ``0x1FFFE`` flash sum."""
    c = (
        raw_or_container
        if isinstance(raw_or_container, Container)
        else parse_container(bytes(raw_or_container))
    )
    meta = WALBRO_MTYPE.get(c.ident)
    eaddr_row = meta[0] if meta is not None else None
    ebloc_row = meta[1] if meta is not None else None
    model_code = meta[2] if meta is not None else None
    typ_t = meta[3] if meta is not None else None
    p7 = meta[5] if meta is not None else None
    layout = (
        _build_layout(eaddr_row, typ_t, p7)
        if eaddr_row is not None and typ_t is not None and p7 is not None
        else None
    )
    expected_blocks = WALBRO_EBLOC.get(ebloc_row) if ebloc_row is not None else None

    exp_base, exp_end = tk._trailer_sums_for_memo(c.memo, c.blocks, CAL_BASE, CAL_END)
    if c.trailer_sums is None:
        trailer_split = "absent"
        trailer_ok: bool | None = False
    elif c.trailer_sums == exp_end:
        trailer_split = "cal_end"
        trailer_ok = True
    elif c.trailer_sums == exp_base:
        trailer_split = "cal_base"
        trailer_ok = True
    else:
        trailer_split = "mismatch"
        trailer_ok = False

    flash_cs = compute_flash_cal_checksum(c.memo)

    reason = ""
    if meta is None or layout is None or expected_blocks is None:
        reason = f"unknown Walbro map identifier 0x{c.ident:08X}"
    elif c.blocks != expected_blocks:
        reason = (
            f"embedded block table does not match expected eBloc[{ebloc_row}] "
            f"layout for ident 0x{c.ident:08X}"
        )
    elif c.trailer_offset is None:
        reason = "trailing 8-byte checksum trailer is absent"
    elif c.has_nonzero_trim_table:
        reason = (
            "container carries a non-zero embedded trim payload (>=12,292 bytes); "
            "refused to avoid silently discarding trims"
        )

    repair_supported = reason == ""
    spans: tuple[tuple[int, int], ...] = (
        ((c.trailer_offset, 8),)
        if repair_supported and c.trailer_offset is not None
        else ()
    )
    ok = bool(repair_supported and trailer_ok is True)
    return ChecksumReport(
        ok=ok,
        repair_supported=repair_supported,
        repair_blocked_reason=reason,
        hdr_type=c.hdr_type,
        ident=c.ident,
        walbro_id=c.walbro_id,
        map_id=c.map_id,
        eaddr_row=eaddr_row,
        ebloc_row=ebloc_row,
        model_code=model_code,
        typ_t=typ_t,
        has_map1=layout.has_map1 if layout is not None else None,
        make=layout.make if layout is not None else None,
        family=layout.family if layout is not None else None,
        trailer_split=trailer_split,
        trailer_offset=c.trailer_offset,
        trailer_stored=c.trailer_sums,
        trailer_expected_cal_base=exp_base,
        trailer_expected_cal_end=exp_end,
        trailer_ok=trailer_ok,
        flash_cal_checksum=flash_cs,
        plaintext_checksum_spans=spans,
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
    return "cal_end"


def _assemble_and_repair(
    c: Container, memo: bytearray, *, split_mode: str
) -> bytes:
    parts = [
        c.header,  # preserved verbatim (typT >= 80, IMap.encodeHex:297)
        struct.pack("<H", len(c.description_bytes)),
        c.description_bytes,
        b"nfo",
        bytes((len(c.blocks),)),
    ]
    for addr, length in c.blocks:
        parts.append(struct.pack("<II", addr, length))
    for addr, length in c.blocks:
        parts.append(bytes(memo[addr : addr + length]))

    exp_base, exp_end = tk._trailer_sums_for_memo(memo, c.blocks, CAL_BASE, CAL_END)
    sums = exp_base if split_mode == "cal_base" else exp_end
    parts.append(struct.pack("<II", sums[0], sums[1]))
    parts.append(c.trailing_suffix)

    plain = b"".join(parts)
    if len(plain) != len(c.plaintext):
        raise ValueError("internal length mismatch during Walbro container reassembly")
    return tk.encrypt(plain)


def repair_checksums(raw: bytes, *, split_mode: str | None = None) -> bytes:
    """Recompute the dual ``u32le`` trailer byte sums while preserving ``header[0:28]``."""
    raw_bytes = bytes(raw)
    c = parse_container(raw_bytes)
    rep = verify_checksums(c)
    if not rep.repair_supported:
        raise ValueError(f"repair refused: {rep.repair_blocked_reason}")
    if rep.ok and (split_mode is None or split_mode == rep.trailer_split):
        return raw_bytes
    mode = _choose_split_mode(rep, split_mode)
    return _assemble_and_repair(c, bytearray(c.memo), split_mode=mode)


def checksum_record(img: bytes | bytearray | memoryview) -> list[dict[str, Any]]:
    """Registry adapter for :mod:`guzzionboard.ecu_image_checksums`."""
    if not _is_walbro_candidate(img):
        return []
    try:
        rep = verify_checksums(bytes(img))
    except ValueError:
        return []
    rec = rep.as_dict()
    if rep.trailer_offset is not None:
        rec["checksum_offset"] = rep.trailer_offset
    return [rec]


def repair_checksum_safe(img: bytes | bytearray | memoryview) -> bytes:
    """Registry adapter for :mod:`guzzionboard.ecu_image_checksums`."""
    raw = bytes(img)
    if not _is_walbro_candidate(raw):
        return raw
    try:
        return repair_checksums(raw)
    except ValueError:
        return raw


# --- tables, scalars & inspection ---------------------------------------


@dataclass(frozen=True)
class Table:
    spec: TableSpec
    grid: list[list[int]]

    @property
    def raw_bounds(self) -> tuple[int, int]:
        return (0, 255) if self.spec.elem_bytes == 1 else (0, 65535)

    def summary_dict(self, *, include_grid: bool = False) -> dict[str, Any]:
        flat = [v for row in self.grid for v in row]
        sp = self.spec
        d: dict[str, Any] = {
            "name": sp.name,
            "label": sp.label,
            "map_slot": sp.map_slot,
            "offset": f"0x{sp.addr:05X}",
            "rel_offset": f"0x{sp.addr - CAL_BASE:04X}",
            "rows": sp.rows,
            "cols": sp.cols,
            "x_axis": "TPS",
            "y_axis": "RPM",
            "unit": sp.unit,
            "equation": sp.equation,
            "elem_bytes": sp.elem_bytes,
            "endian": "big",
            "signed": False,
            "column_major": True,
            "advisory_range": [sp.advisory_min, sp.advisory_max],
            "raw_min": min(flat),
            "raw_max": max(flat),
            "editable": True,
        }
        if include_grid:
            d["grid"] = [list(r) for r in self.grid]
        return d


def _cell_ecu_offset(spec: TableSpec, row: int, col: int) -> int:
    # Column-major: TPS column outer, RPM row inner (IMap.SetGridTable:2002,2047).
    return spec.addr + (col * spec.rows + row) * spec.elem_bytes


def _read_table(memo: bytes, spec: TableSpec) -> Table:
    grid: list[list[int]] = []
    for r in range(spec.rows):
        row_vals: list[int] = []
        for c in range(spec.cols):
            off = _cell_ecu_offset(spec, r, c)
            if spec.elem_bytes == 1:
                row_vals.append(memo[off])
            else:
                row_vals.append(struct.unpack_from(">H", memo, off)[0])
        grid.append(row_vals)
    return Table(spec=spec, grid=grid)


@dataclass(frozen=True)
class Image:
    path: str
    container: Container
    checksums: ChecksumReport
    layout: LayoutSpec | None
    axes: dict[str, list[int]] = field(default_factory=dict)
    tables: dict[str, Table] = field(default_factory=dict)
    scalars: dict[str, dict[str, Any]] = field(default_factory=dict)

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
            "walbro_id": self.container.walbro_id,
            "map_id": self.container.map_id,
            "description": self.container.description,
            "eaddr_row": self.checksums.eaddr_row,
            "ebloc_row": self.checksums.ebloc_row,
            "model_code": (
                f"0x{self.checksums.model_code:04X}"
                if self.checksums.model_code is not None
                else None
            ),
            "typ_t": self.checksums.typ_t,
            "has_map1": self.checksums.has_map1,
            "make": self.checksums.make,
            "family": self.checksums.family,
            "cal_region": f"0x{CAL_BASE:05X}..0x{CAL_END:05X}",
            "block_count": len(self.container.blocks),
            "has_nonzero_trim_table": self.container.has_nonzero_trim_table,
            "trailing_suffix_bytes": len(self.container.trailing_suffix),
            "checksums": self.checksums.as_dict(),
            "axes": {k: list(v) for k, v in self.axes.items()},
            "tables": {
                k: t.summary_dict(include_grid=(map_name == k))
                for k, t in self.tables.items()
            },
            "scalars": dict(self.scalars),
            "flash_ready": False,
            "hardware_tested": False,
            "live_binary_verified": LIVE_BINARY_VERIFIED,
            "upstream_source": UPSTREAM_SOURCE,
            "not_claimed": list(NOT_CLAIMED),
        }


def _read_slot_scalars(
    memo: bytes,
    *,
    slot: int,
    rev_addr: int,
    fan_addr: int,
    idle_addr: int,
    advisory_rev_max: int,
) -> dict[str, dict[str, Any]]:
    rev_val = struct.unpack_from(">H", memo, rev_addr)[0]
    fan_on_b = memo[fan_addr]
    fan_off_b = memo[fan_addr + 1]
    fan_on_c = _fan_raw_to_c(fan_on_b)
    idle_val = struct.unpack_from(">H", memo, idle_addr)[0]
    tag = f"Map {slot}"
    return {
        f"rev_limit_{slot}": {
            "name": f"rev_limit_{slot}",
            "label": f"Rev limit ({tag}, RPM)",
            "map_slot": slot,
            "offset": f"0x{rev_addr:05X}",
            "raw": rev_val,
            "unit": "RPM",
            "advisory_max_rpm": advisory_rev_max,
            "bounds": [REV_LIMIT_MIN_RPM, REV_LIMIT_MAX_RPM],
            "editable": True,
        },
        f"fan_temp_{slot}": {
            "name": f"fan_temp_{slot}",
            "label": f"Thermo fan on-temperature ({tag}, degC)",
            "map_slot": slot,
            "offset": f"0x{fan_addr:05X}",
            "raw": fan_on_c,
            "unit": "degC",
            "slot_offsets": [f"0x{fan_addr:05X}", f"0x{fan_addr + 1:05X}"],
            "slot_raw_bytes": [fan_on_b, fan_off_b],
            "bounds": [FAN_TEMP_MIN_C, FAN_TEMP_MAX_C],
            "editable": True,
        },
        f"idle_rpm_{slot}": {
            "name": f"idle_rpm_{slot}",
            "label": f"Idle target ({tag}, RPM)",
            "map_slot": slot,
            "offset": f"0x{idle_addr:05X}",
            "raw": idle_val,
            "unit": "RPM",
            "bounds": [IDLE_RPM_MIN, IDLE_RPM_MAX],
            "editable": True,
        },
    }


def read_image(raw: bytes, path: str = "<bytes>") -> Image:
    """Decode and inspect a Walbro ECUA-1 TuneECU ``.hex`` container."""
    c = parse_container(raw)
    rep = verify_checksums(c)
    meta = WALBRO_MTYPE.get(c.ident)
    layout = (
        _build_layout(meta[0], meta[3], meta[5]) if meta is not None else None
    )
    if layout is None or meta is None or not rep.repair_supported:
        return Image(path=path, container=c, checksums=rep, layout=layout)

    rpm_vals = list(struct.unpack_from(f">{FREV}H", c.memo, layout.rpm_addr))
    tps_raw = list(c.memo[layout.tps_addr : layout.tps_addr + MPOS])
    tps_tenth_pct = _scale_tps_axis(tps_raw)

    axes: dict[str, list[int]] = {
        "RPM": rpm_vals,
        "TPS_raw": tps_raw,
        "TPS_tenth_pct": tps_tenth_pct,
    }
    tables = {sp.name: _read_table(c.memo, sp) for sp in layout.tables}

    adv_rev = _advisory_rev_max(meta[4], layout.rev_max_fallback)
    scalars = _read_slot_scalars(
        c.memo,
        slot=0,
        rev_addr=layout.rev_addr_0,
        fan_addr=layout.fan_addr_0,
        idle_addr=layout.idle_addr_0,
        advisory_rev_max=adv_rev,
    )
    if (
        layout.has_map1
        and layout.rev_addr_1 is not None
        and layout.fan_addr_1 is not None
        and layout.idle_addr_1 is not None
    ):
        scalars.update(
            _read_slot_scalars(
                c.memo,
                slot=1,
                rev_addr=layout.rev_addr_1,
                fan_addr=layout.fan_addr_1,
                idle_addr=layout.idle_addr_1,
                advisory_rev_max=adv_rev,
            )
        )
    return Image(
        path=path,
        container=c,
        checksums=rep,
        layout=layout,
        axes=axes,
        tables=tables,
        scalars=scalars,
    )


# --- bounded offline editing --------------------------------------------


@dataclass(frozen=True)
class BuildResult:
    source_sha256: str
    output_sha256: str
    output_bytes: bytes
    byte_identical_to_source: bool
    ident: int
    walbro_id: str
    map_id: str
    eaddr_row: int
    typ_t: int
    has_map1: bool
    make: str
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
            "walbro_id": self.walbro_id,
            "map_id": self.map_id,
            "eaddr_row": self.eaddr_row,
            "typ_t": self.typ_t,
            "has_map1": self.has_map1,
            "make": self.make,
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
    """Apply validated table/scalar edits and rebuild the dual ``u32le`` trailer."""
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
    if not cs_before.ok and not allow_checksum_repair:
        raise ValueError(
            "edit refused: source file fails trailer checksum verification; "
            "pass allow_checksum_repair=True to repair the 8-byte trailer"
        )
    layout = img.layout

    memo = bytearray(c.memo)
    seen_targets: set[tuple[Any, ...]] = set()
    allowed_plain_bytes: set[int] = set()
    for span_start, span_len in cs_before.plaintext_checksum_spans:
        allowed_plain_bytes.update(range(span_start, span_start + span_len))
    changes: list[dict[str, Any]] = []

    scalar_addrs: dict[str, int] = {
        "rev_limit_0": layout.rev_addr_0,
        "fan_temp_0": layout.fan_addr_0,
        "idle_rpm_0": layout.idle_addr_0,
    }
    if (
        layout.has_map1
        and layout.rev_addr_1 is not None
        and layout.fan_addr_1 is not None
        and layout.idle_addr_1 is not None
    ):
        scalar_addrs["rev_limit_1"] = layout.rev_addr_1
        scalar_addrs["fan_temp_1"] = layout.fan_addr_1
        scalar_addrs["idle_rpm_1"] = layout.idle_addr_1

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
                raise ValueError(
                    f"edits[{idx}] unknown table {name!r}; "
                    f"available: {sorted(img.tables)}"
                )
            tbl = img.tables[name]
            sp = tbl.spec
            row = tk._require_strict_int(item["row"], f"edits[{idx}].row")
            col = tk._require_strict_int(item["col"], f"edits[{idx}].col")
            new_raw = tk._require_strict_int(item["raw"], f"edits[{idx}].raw")
            if not (0 <= row < sp.rows and 0 <= col < sp.cols):
                raise ValueError(
                    f"edits[{idx}] coordinate ({row}, {col}) out of range for {name}"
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
            ecu_off = _cell_ecu_offset(sp, row, col)
            if not (CAL_BASE <= ecu_off and ecu_off + sp.elem_bytes <= CAL_END):
                raise ValueError(f"edits[{idx}] target outside calibration window")
            f_off = c.file_offset_for(ecu_off, sp.elem_bytes)
            if f_off is None:
                raise ValueError(f"edits[{idx}] target 0x{ecu_off:05X} unbacked")
            if new_raw != old_raw:
                if sp.elem_bytes == 1:
                    memo[ecu_off] = new_raw
                else:
                    struct.pack_into(">H", memo, ecu_off, new_raw)
                allowed_plain_bytes.update(range(f_off, f_off + sp.elem_bytes))
                changes.append(
                    {
                        "kind": "table",
                        "name": name,
                        "row": row,
                        "col": col,
                        "old_raw": old_raw,
                        "new_raw": new_raw,
                        "ecu_offset": f"0x{ecu_off:05X}",
                    }
                )
        elif kind == "scalar":
            if set(item.keys()) != {"kind", "name", "raw"}:
                raise ValueError(
                    f"edits[{idx}] scalar edit must have exact keys kind, name, raw"
                )
            name = item["name"]
            if not isinstance(name, str) or name not in scalar_addrs:
                raise ValueError(
                    f"edits[{idx}] unknown scalar {name!r}; "
                    f"available: {sorted(scalar_addrs)}"
                )
            new_val = tk._require_strict_int(item["raw"], f"edits[{idx}].raw")
            starget: tuple[Any, ...] = ("scalar", name)
            if starget in seen_targets:
                raise ValueError(f"edits[{idx}] duplicate target scalar {name!r}")
            seen_targets.add(starget)
            addr = scalar_addrs[name]

            if name.startswith("rev_limit_"):
                if not (REV_LIMIT_MIN_RPM <= new_val <= REV_LIMIT_MAX_RPM):
                    raise ValueError(
                        f"edits[{idx}] {name} {new_val} outside "
                        f"[{REV_LIMIT_MIN_RPM}, {REV_LIMIT_MAX_RPM}]"
                    )
                old_val = struct.unpack_from(">H", memo, addr)[0]
                if old_val <= 4096:
                    raise ValueError(
                        f"edits[{idx}] refusing to edit {name} with current value "
                        f"{old_val} <= 4096 (matches IMap.cs:1388 guard)"
                    )
                if new_val != old_val:
                    f_off = c.file_offset_for(addr, 2)
                    if f_off is None:
                        raise ValueError(f"edits[{idx}] {name} 0x{addr:05X} unbacked")
                    struct.pack_into(">H", memo, addr, new_val)
                    allowed_plain_bytes.update((f_off, f_off + 1))
                    changes.append(
                        {
                            "kind": "scalar",
                            "name": name,
                            "old_raw": old_val,
                            "new_raw": new_val,
                            "ecu_offset": f"0x{addr:05X}",
                        }
                    )
            elif name.startswith("idle_rpm_"):
                if not (IDLE_RPM_MIN <= new_val <= IDLE_RPM_MAX):
                    raise ValueError(
                        f"edits[{idx}] {name} {new_val} outside "
                        f"[{IDLE_RPM_MIN}, {IDLE_RPM_MAX}]"
                    )
                old_val = struct.unpack_from(">H", memo, addr)[0]
                if new_val != old_val:
                    f_off = c.file_offset_for(addr, 2)
                    if f_off is None:
                        raise ValueError(f"edits[{idx}] {name} 0x{addr:05X} unbacked")
                    struct.pack_into(">H", memo, addr, new_val)
                    allowed_plain_bytes.update((f_off, f_off + 1))
                    changes.append(
                        {
                            "kind": "scalar",
                            "name": name,
                            "old_raw": old_val,
                            "new_raw": new_val,
                            "ecu_offset": f"0x{addr:05X}",
                        }
                    )
            else:
                if not (FAN_TEMP_MIN_C <= new_val <= FAN_TEMP_MAX_C):
                    raise ValueError(
                        f"edits[{idx}] {name} {new_val} outside "
                        f"[{FAN_TEMP_MIN_C}, {FAN_TEMP_MAX_C}]"
                    )
                old_on_b = memo[addr]
                old_off_b = memo[addr + 1]
                old_on_c = _fan_raw_to_c(old_on_b)
                delta_c = new_val - old_on_c
                if delta_c != 0:
                    new_on_b = _fan_c_to_raw(old_on_c + delta_c)
                    old_off_c = _fan_raw_to_c(old_off_b)
                    new_off_b = _fan_c_to_raw(old_off_c + delta_c)
                    if not (0 <= new_on_b <= 255 and 0 <= new_off_b <= 255):
                        raise ValueError(
                            f"edits[{idx}] {name} overflows u8 ({new_on_b}, {new_off_b})"
                        )
                    f_off = c.file_offset_for(addr, 2)
                    if f_off is None:
                        raise ValueError(f"edits[{idx}] {name} 0x{addr:05X} unbacked")
                    memo[addr] = new_on_b
                    memo[addr + 1] = new_off_b
                    allowed_plain_bytes.update((f_off, f_off + 1))
                    changes.append(
                        {
                            "kind": "scalar",
                            "name": name,
                            "old_raw": old_on_c,
                            "new_raw": new_val,
                            "delta_c": delta_c,
                            "slots": [
                                {
                                    "offset": f"0x{addr:05X}",
                                    "old_byte": old_on_b,
                                    "new_byte": new_on_b,
                                },
                                {
                                    "offset": f"0x{addr + 1:05X}",
                                    "old_byte": old_off_b,
                                    "new_byte": new_off_b,
                                },
                            ],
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
        out_bytes = _assemble_and_repair(c, memo, split_mode=split_mode)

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
        raise ValueError("internal guard: header bytes were modified")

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
        walbro_id=c.walbro_id,
        map_id=c.map_id,
        eaddr_row=layout.eaddr_row,
        typ_t=layout.typ_t,
        has_map1=layout.has_map1,
        make=layout.make,
        family=layout.family,
        changes=changes,
        changed_plaintext_byte_count=len(changed_indices),
        checksums_before=cs_before,
        checksums_after=cs_after,
        split_mode=split_mode,
    )


# --- XDF export & formatting --------------------------------------------


def _label_axis_xml(axis_id: str, values: list[int], unit: str, *, scale: float = 1.0) -> str:
    lines = [
        f'    <XDFAXIS id="{axis_id}" uniqueid="0x0">',
        f"      <units>{_xml_escape(unit)}</units>",
        f"      <indexcount>{len(values)}</indexcount>",
        '      <embedinfo type="2" />',
    ]
    for i, v in enumerate(values):
        txt = f"{v * scale:.1f}" if scale != 1.0 else str(v)
        lines.append(f'      <LABEL index="{i}" value="{txt}" />')
    lines.append("    </XDFAXIS>")
    return "\n".join(lines)


def _embedded_be_rpm_axis_xml(rel_off: int) -> str:
    return "\n".join(
        (
            '    <XDFAXIS id="y" uniqueid="0x0">',
            f'      <EMBEDDEDDATA mmedtypeflags="0x0" mmedaddress="0x{rel_off:X}" '
            f'mmedelementsizebits="16" mmedrowcount="{FREV}" mmedcolcount="1" '
            'mmedmajorstridebits="16" mmedminorstridebits="0" />',
            "      <units>RPM</units>",
            f"      <indexcount>{FREV}</indexcount>",
            "      <decimalpl>0</decimalpl>",
            '      <embedinfo type="1" />',
            '      <MATH equation="X"><VAR id="X" /></MATH>',
            "    </XDFAXIS>",
        )
    )


def export_calibration_xdf(
    raw: bytes, *, title: str | None = None
) -> tuple[str, bytes]:
    """Export the 64 KiB calibration ``.bin`` (``0x10000..0x20000``) and TunerPro 1.60 ``.xdf``."""
    img = read_image(raw)
    c = img.container
    cs = img.checksums
    if not cs.repair_supported or img.layout is None:
        raise ValueError(f"XDF export refused: {cs.repair_blocked_reason}")
    layout = img.layout
    cal_bytes = bytes(c.memo[CAL_BASE:CAL_END])

    label_id = c.walbro_id or c.map_id or f"0x{c.ident:08X}"
    hdr_title = title or (
        f"Walbro ECUA-1 {label_id} (eAddr[{layout.eaddr_row}], typT={layout.typ_t})"
    )
    desc = (
        f"Generated offline from Walbro ECUA-1 TuneECU .hex ident 0x{c.ident:08X} "
        f"(SHA-256 {c.raw_sha256[:16]}). Calibration window "
        f"0x{CAL_BASE:05X}..0x{CAL_END:05X} (64 KiB, 0xFF-filled gaps). "
        "2D maps (32 RPM x 16 TPS) are column-major (mmedtypeflags bit 0x4); "
        "16-bit values are big-endian. Synthesized flash calibration checksum "
        f"(BE16 word sum 0x10000..0x1FFFE): 0x{cs.flash_cal_checksum:04X} "
        "(written at 0x1FFFE by TuneECU during flashing, not stored in .hex). "
        f"Source: {UPSTREAM_SOURCE} ({UPSTREAM_LICENSE}). "
        "Offline only; hardware_tested=false; live_binary_verified=false."
    )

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
        f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{CAL_SIZE:X}" '
        'regioncolor="0x0" regionflags="0x0" name="Calibration" '
        f'desc="0x{CAL_BASE:05X}..0x{CAL_END:05X}" />',
        "  </XDFHEADER>",
    ]

    x_xml = _label_axis_xml("x", img.axes["TPS_tenth_pct"], "%", scale=0.1)
    y_xml = _embedded_be_rpm_axis_xml(layout.rpm_addr - CAL_BASE)

    uid = 0x100
    for tbl in img.tables.values():
        uid += 1
        sp = tbl.spec
        rel_off = sp.addr - CAL_BASE
        bits = sp.elem_bytes * 8
        lines.extend(
            (
                f'  <XDFTABLE uniqueid="0x{uid:X}" flags="0x0">',
                f"    <title>{_xml_escape(sp.label)}</title>",
                f"    <description>{_xml_escape(sp.label)} at ECU 0x{sp.addr:05X} "
                f"(cal+0x{rel_off:04X}).</description>",
                x_xml,
                y_xml,
                '    <XDFAXIS id="z">',
                f'      <EMBEDDEDDATA mmedtypeflags="0x4" '
                f'mmedaddress="0x{rel_off:X}" mmedelementsizebits="{bits}" '
                f'mmedrowcount="{sp.rows}" mmedcolcount="{sp.cols}" '
                'mmedmajorstridebits="0" mmedminorstridebits="0" />',
                f"      <units>{_xml_escape(sp.unit)}</units>",
                f"      <decimalpl>{sp.decimals}</decimalpl>",
                f'      <MATH equation="{_xml_escape(sp.equation)}"><VAR id="X" /></MATH>',
                "    </XDFAXIS>",
                "  </XDFTABLE>",
            )
        )

    lines.append("</XDFFORMAT>")
    return "\n".join(lines) + "\n", cal_bytes


def format_report(info: dict[str, Any]) -> str:
    """Format an inspection dictionary for ``--text`` CLI output."""
    cs = info["checksums"]
    lines = [
        f"Walbro ECUA-1 TuneECU .hex: {info['path']} ({info['size']} bytes)",
        f"  SHA-256:    {info['raw_sha256']}",
        f"  Map ID:     {info['map_id'] or '(none)'}  walbro_id={info['walbro_id'] or '(unknown)'}  "
        f"ident={info['ident']}  eAddr={info['eaddr_row']}  typT={info['typ_t']}  "
        f"dual_map={info['has_map1']}",
        f"  Family:     {info['family'] or 'unknown'}",
        f"  Checksums:  ok={cs['ok']}  trailer={cs['trailer_split']} (ok={cs['trailer_ok']})  "
        f"flash_cal_sum@0x1FFFE={cs['flash_cal_checksum']} (not stored in .hex)",
    ]
    if cs["repair_blocked_reason"]:
        lines.append(f"  Blocked:    {cs['repair_blocked_reason']}")
    if info["scalars"]:
        for key in (
            "rev_limit_0",
            "fan_temp_0",
            "idle_rpm_0",
            "rev_limit_1",
            "fan_temp_1",
            "idle_rpm_1",
        ):
            sc = info["scalars"].get(key)
            if sc is not None:
                lines.append(f"  {key:<12} {sc['raw']} {sc['unit']} @ {sc['offset']}")
    if info["tables"]:
        lines.append(f"  Tables ({len(info['tables'])}):")
        for name, t in info["tables"].items():
            shape = f"{t['rows']}x{t['cols']}"
            lines.append(
                f"    {name:<6} {t['offset']}  {shape:<6} {t['label']:<10} "
                f"raw=[{t['raw_min']}, {t['raw_max']}]"
            )
    lines.append("  Status:     offline-only, hardware_tested=false, live_binary_verified=false")
    return "\n".join(lines)


def build_synthetic_hex(
    ident: int,
    *,
    map_id: str | None = None,
    description: str = "Synthetic Walbro ECUA-1 fixture",
    rev_limit_0: int = 9800,
    rev_limit_1: int = 10200,
    fan_temp_0: int = 100,
    fan_temp_1: int = 102,
    fan_hyst_0_c: int = 5,
    fan_hyst_1_c: int = 8,
    idle_rpm_0: int = 1300,
    idle_rpm_1: int = 1400,
    split_mode: str = "cal_end",
    trailing_suffix: bytes = b"",
) -> bytes:
    """Build a checksum-valid synthetic Walbro ECUA-1 TuneECU ``.hex`` for tests."""
    if ident not in WALBRO_MTYPE:
        raise ValueError(f"unknown Walbro ident 0x{ident:08X}")
    if split_mode not in ("cal_end", "cal_base"):
        raise ValueError(f"invalid split_mode {split_mode!r}")
    eaddr_row, ebloc_row, _p3, typ_t, p6, p7 = WALBRO_MTYPE[ident]
    layout = _build_layout(eaddr_row, typ_t, p7)
    blocks = WALBRO_EBLOC[ebloc_row]
    wid = _walbro_id_for_p6(p6)

    memo = bytearray(b"\xff" * tk.MEMORY_SIZE)
    for addr, length in blocks:
        memo[addr : addr + length] = b"\x00" * length

    # Populate RPM (32 x BE16) and TPS (16 x u8) axes
    for i in range(FREV):
        struct.pack_into(">H", memo, layout.rpm_addr + i * 2, 800 + i * 350)
    for i in range(MPOS):
        memo[layout.tps_addr + i] = int(round(i * 200 / (MPOS - 1)))

    # Populate tables with distinct column-major synthetic values
    for t_idx, sp in enumerate(layout.tables):
        for r in range(sp.rows):
            for c in range(sp.cols):
                off = _cell_ecu_offset(sp, r, c)
                if sp.elem_bytes == 1:
                    memo[off] = (40 + r * 3 + c * 2 + t_idx) & 0xFF
                else:
                    struct.pack_into(">H", memo, off, 400 + r * 40 + c * 15 + t_idx * 7)

    # Populate Map 0 (and Map 1 if dual-map) scalars
    struct.pack_into(">H", memo, layout.rev_addr_0, rev_limit_0)
    struct.pack_into(">H", memo, layout.idle_addr_0, idle_rpm_0)
    memo[layout.fan_addr_0] = _fan_c_to_raw(fan_temp_0)
    memo[layout.fan_addr_0 + 1] = _fan_c_to_raw(fan_temp_0 - fan_hyst_0_c)

    if (
        layout.has_map1
        and layout.rev_addr_1 is not None
        and layout.idle_addr_1 is not None
        and layout.fan_addr_1 is not None
    ):
        struct.pack_into(">H", memo, layout.rev_addr_1, rev_limit_1)
        struct.pack_into(">H", memo, layout.idle_addr_1, idle_rpm_1)
        memo[layout.fan_addr_1] = _fan_c_to_raw(fan_temp_1)
        memo[layout.fan_addr_1 + 1] = _fan_c_to_raw(fan_temp_1 - fan_hyst_1_c)

    header = bytearray(tk.HEADER_SIZE)
    struct.pack_into("<I", header, 0, tk.BLOCK_MAGIC | (HDR_TYPE_WALBRO & 0xF))
    id_text = (map_id if map_id is not None else wid).encode("ascii")[:16]
    header[4 : 4 + len(id_text)] = id_text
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

    exp_base, exp_end = tk._trailer_sums_for_memo(memo, blocks, CAL_BASE, CAL_END)
    sums = exp_base if split_mode == "cal_base" else exp_end
    parts.append(struct.pack("<II", sums[0], sums[1]))
    parts.append(trailing_suffix)
    return tk.encrypt(b"".join(parts))
