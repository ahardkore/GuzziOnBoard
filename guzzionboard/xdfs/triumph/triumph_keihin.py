#!/usr/bin/env python3
"""Triumph Keihin (TuneECU .hex) offline codec, checksums, and calibration editor.

Offline, stdlib-only module covering the TuneECU 2.5.x `.hex` container for
Triumph Keihin ECUs (header type ``103``):

* CBC-like XOR container obfuscation (``decrypt`` / ``encrypt``).
* Header, ``u16le`` description-length, ``b"nfo"`` block-table parsing, and
  ``0xFF``-filled scatter into the ECU's 1 MiB address space (fixing the
  earlier reader's ``30 + desc_len + 4`` offset shift).
* Four-point integrity verification (plus secondary ``ValidMod`` checksum where
  declared) and opt-in calibration checksum repair for the 543 admitted map IDs
  (of 545 in ``OpenShimFTDI@998e2f01`` ``2.5.8/TuneLibrary/Tune.cs``) across 22
  ``eAddr`` rows (``EDITABLE_EADDR_ROWS``: rows 16–28, 30, and 32–39; covering
  both ``0x30000..0x40000`` and ``0x50000..0x60000`` calibration windows;
  excluding ``20256Map`` ``0x02561954`` and race-kit ``eAddr[29]`` ``typT=62``):
  1. Secondary ``ValidMod`` checksum (``CHKMAP`` classes 1, 3, 4, 5 indirect
     pointer pairs; classes 8–12 range sums) updated before the calibration sum.
  2. Calibration footer BE16 word sum at ``cal_end - 2`` (``0x3FFFE`` or
     ``0x5FFFE``) plus ``0xAAAA`` marker at ``cal_end - 4``.
  3. Header calibration BE16 word sum at ``header[14:16]``.
  4. Firmware BE16 word sum at ``cal_base - 2`` (``0x2FFFE`` or ``0x4FFFE``),
     ``0xAAAA`` marker, and ``header[22:24]`` (verified only; never silently
     repaired).
  5. Dual ``u32le`` trailing byte sums (``cal_base`` split as seen in bundled
     ``20207Map.hex``, or ``cal_end`` split as emitted by TuneECU 2.5.5
     ``encodeHex``).
* Strictly offline table/scalar editing (``apply_edits``) and TunerPro 1.60
  64 KiB calibration XDF export (``export_calibration_xdf``).

Provenance
----------
* Format and table-metadata constants transcribed (clean-room) from
  ``AGroupOfBears/OpenShimFTDI`` commit
  ``998e2f01874f147b0829d4fdfb1481591c644255`` (``GPL-3.0``):
  ``TuneLibrary/Tune.cs``, ``TuneECU/IMap.cs``, ``TuneECU/ISOMain.cs``, and
  ``docs/DAYTONA_TYPE7_PARAMETERS.md``.
* Live binary regression pinned against bundled ``20207Map.hex``
  (Daytona 675 VIN 294378-323544, ``eAddr[25]``, ``typT=40``, SHA-256
  ``33617bfe541972d40cbf10700c54cd9ed7d4e3179f10b3e7e37156fd10b301cf``).
* Does **not** open any hardware transport or claim ECU write/flash
  validation (``gob_hardware_tested = False``). Everything outside the verified
  envelope is listed in ``NOT_CLAIMED`` and refused rather than guessed.
"""
from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass, field
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

# --- provenance & limits ------------------------------------------------

UPSTREAM_SOURCE = (
    "https://github.com/AGroupOfBears/OpenShimFTDI/"
    "tree/998e2f01874f147b0829d4fdfb1481591c644255"
)
UPSTREAM_COMMIT = "998e2f01874f147b0829d4fdfb1481591c644255"
UPSTREAM_LICENSE = "GPL-3.0"
BUNDLED_BINARY_NAME = "20207Map.hex"
BUNDLED_BINARY_SHA256 = (
    "33617bfe541972d40cbf10700c54cd9ed7d4e3179f10b3e7e37156fd10b301cf"
)

MAX_FILE_BYTES = 8 * 1024 * 1024
MEMORY_SIZE = 0x100000
HEADER_SIZE = 28
TRIM_TABLE_MIN_BYTES = 12292
MARKER_BYTES = b"\xaa\xaa"
EXCLUDED_IDENT_20256 = 0x02561954

HDR_NAMES = {
    97: "KTM Keihin",
    100: "Triumph Sagem (MC1000/MC2000)",
    103: "Triumph Keihin",
    104: "Walbro",
    109: "Triumph Sagem (later CAN family)",
}

# --- container constants ------------------------------------------------

BLOCK_MAGIC = 0x18041360   # (u32le(img[0:4]) & 0xFFFFFFF0) == this
MPOS = 20                  # TPS / MAP axis column count
FREV = 32                  # RPM / iRPM axis row count
IADDR = 40                 # eAddr row width
TABLE_BYTES = FREV * MPOS * 2

# Calibration-relative offsets for EDITABLE_EADDR_ROWS (cal_base = 0x50000).
# Identical across eAddr rows 17, 19, 23, 25, 26, and 28 (165 map IDs).
CAL_BASE_STANDARD = 0x50000
CAL_END_STANDARD = 0x60000
OFF_CAL_MAP_AXIS = 0x5500   # 20 x u16be, hPa (0..1013 on 20207)
OFF_CAL_TPS_AXIS = 0x5528   # 20 x u16be, 0.1% throttle (0..1000)
OFF_CAL_RPM_AXIS = 0x5550   # 32 x u16be, RPM (0..14000 on 20207)
OFF_CAL_IRPM_AXIS = 0x8790  # 32 x u16be, ignition RPM axis

# Offsets relative to the TPS axis (kept for signature-scan fallback).
OFF_RPM = 40
OFF_FUEL = OFF_RPM + 64
OFF_FUEL_COPY = 0x500
N_FUEL_COPIES = 3
OFF_SET_B = 0x1468
OFF_IGNITION = 0x32A8

IGNITION_SLOTS = ("I1", "I2", "I3", "I4")

# All 22 admitted Triumph Keihin eAddr rows (543 map IDs excluding 20256Map;
# 165 valid_mod=0 in 0x50000..0x60000, 51 valid_mod=0 in 0x30000..0x40000,
# and 327 valid_mod!=0 in 0x50000..0x60000). Row 29 (typT=62, 1 race-kit ID
# with 8 Dry/Wet rotated ignition tables) is intentionally excluded.
EDITABLE_EADDR_ROWS = frozenset({
    16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26,
    27, 28, 30, 32, 33, 34, 35, 36, 37, 38, 39,
})
# Only eAddr[25] has a real binary bundled in this repository (20207Map.hex).
# All other 21 rows are source-derived from OpenShimFTDI@998e2f01 and verified
# synthetically only.
BUNDLED_BINARY_VERIFIED_EADDR_ROWS = frozenset({25})
# Rows whose ignition tables represent gear-selected advance (1st/2nd/3-6th/N)
# rather than per-cylinder I1/I2/I3/I (N), per tvMap_Define in Tune.cs.
GEAR_IGNITION_EADDR_ROWS = frozenset({23, 24, 25, 26, 27, 28})
ADMITTED_CAL_WINDOWS = frozenset({(0x30000, 0x40000), (0x50000, 0x60000)})

# Secondary checksum table Tune.chkMap (12 x 16 u16) from OpenShimFTDI@998e2f01.
# Indexed by (valid_mod - 1). Rows 0..4 (valid_mod 1..5) sum zero-terminated
# BE16 word-offset lists and write hi/lo bytes via 2-byte indirect offsets at
# cal_base + row[1] + 2*group added to cal_base + row[0]. Rows 5..6 are unused
# (all zero). Rows 7..11 (valid_mod 8..12, row[0] == 0x8000) sum BE16 words
# across [start, end) ranges until sentinel 0x8000 and write hi/lo bytes to
# cal_base + row[9] and cal_base + row[10].
CHKMAP: tuple[tuple[int, ...], ...] = (
    (0x364C, 0x368C, 0x069E, 0x06A0, 0x8E84, 0x8F74, 0x8DAC, 0x9004, 0x0000, 0x06A2, 0x06A4, 0x6A52, 0x6A6C, 0x6CD4, 0x6D16, 0x0000),
    (0x3435, 0x3475, 0x0624, 0x0626, 0x8E84, 0x8F74, 0x8DAC, 0x9004, 0x0000, 0x0628, 0x062A, 0x6A52, 0x6A6C, 0x6CD4, 0x6D16, 0x0000),
    (0x365C, 0x369C, 0x07B4, 0x07B6, 0x277C, 0x277E, 0x8DAC, 0x9004, 0x0000, 0x07B8, 0x07BA, 0x6A52, 0x6A6C, 0x6CD4, 0x6D16, 0x0000),
    (0x3652, 0x3692, 0x076E, 0x0770, 0x26D0, 0x26D2, 0x8DAC, 0x9004, 0x0000, 0x0772, 0x0774, 0x6A52, 0x6A6C, 0x6CD4, 0x6D16, 0x0000),
    (0x368C, 0x36CC, 0x089C, 0x089E, 0x8E84, 0x8F74, 0x8DAC, 0x9004, 0x0000, 0x08A0, 0x08A2, 0x6A52, 0x6A6C, 0x6CD4, 0x6D16, 0x0000),
    (0x0000,) * 16,
    (0x0000,) * 16,
    (0x8000, 0x0010, 0x12E0, 0x2010, 0x3690, 0x36F0, 0xD550, 0x8000, 0x0000, 0x36AE, 0x36D5, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000),
    (0x8000, 0x0020, 0x10C0, 0x20C0, 0x36D0, 0x3730, 0xD2D0, 0x8000, 0x0000, 0x36EA, 0x3711, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000),
    (0x8000, 0x0120, 0x1110, 0x2020, 0x3420, 0x3730, 0x8C90, 0x8000, 0x0000, 0x3696, 0x36AF, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000),
    (0x8000, 0x0140, 0x36F0, 0x3730, 0x8410, 0x8430, 0xD950, 0x8000, 0x0000, 0x3701, 0x371C, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000),
    (0x8000, 0x0140, 0x3700, 0x3740, 0x8410, 0x8430, 0xD950, 0x8000, 0x0000, 0x3707, 0x3722, 0x0000, 0x0000, 0x0000, 0x0000, 0x0000),
)
VALID_MOD_CLASSES = frozenset({1, 2, 3, 4, 5, 8, 9, 10, 11, 12})

_TableSpec = tuple[str, int, bool, float, str, str, str, str, str]
_RowLayout = tuple[tuple[int, int, int, int], tuple[_TableSpec, ...]]


def _make_table_specs(
    f_offs: tuple[int, ...],
    l_offs: tuple[int, ...],
    i_offs: tuple[int, int, int, int],
    afr_off: int,
) -> tuple[_TableSpec, ...]:
    specs: list[_TableSpec] = []
    for idx, off in enumerate(f_offs, 1):
        extra = f" (previously labelled F1.{idx - 1})" if idx in (2, 3) else ""
        specs.append((
            f"F{idx}", off, False, 1.0, "raw", "TPS", "RPM", "Fuel (TPS)",
            f"Cylinder {idx} TPS-indexed fuel table (unscaled u16be; TuneECU fString '0'{extra}).",
        ))
    for idx, off in enumerate(l_offs, 1):
        specs.append((
            f"L{idx}", off, False, 1.0, "raw", "MAP", "RPM", "Fuel (MAP)",
            f"Cylinder {idx} MAP-indexed low-throttle fuel table (unscaled u16be).",
        ))
    for idx, off in enumerate(i_offs, 1):
        desc = (
            "Neutral ignition advance table (signed i16be, raw / 10.0 deg BTDC; TPS-indexed)."
            if idx == 4
            else f"Ignition advance table {idx} (signed i16be, raw / 10.0 deg BTDC)."
        )
        specs.append((f"I{idx}", off, True, 0.1, "deg", "TPS", "iRPM", "Ignition", desc))
    specs.append((
        "AFR", afr_off, False, 0.01, "AFR", "TPS", "RPM", "Air/Fuel",
        "Target air/fuel ratio table (u16be, raw / 100.0 AFR).",
    ))
    return tuple(specs)


_STANDARD_TABLE_SPECS: tuple[_TableSpec, ...] = _make_table_specs(
    (0x5590, 0x5A90, 0x5F90),
    (0x6990, 0x6E90, 0x7390),
    (0x87D0, 0x8CD0, 0x91D0, 0x96D0),
    0xAFD0,
)
_STD_AXES = (0x5500, 0x5528, 0x5550, 0x8790)
_SHIFT_AXES = (0x5500, 0x5528, 0x5550, 0x8C90)
_EARLY_AXES_16 = (0x8004, 0x802C, 0x8054, 0xAD94)
_EARLY_AXES_35 = (0x8004, 0x802C, 0x8054, 0xA894)

_LAYOUT_STD_3CYL: _RowLayout = (_STD_AXES, _STANDARD_TABLE_SPECS)
_LAYOUT_STD_2CYL: _RowLayout = (
    _STD_AXES,
    _make_table_specs((0x5590, 0x5A90), (0x6990, 0x6E90), (0x87D0, 0x8CD0, 0x91D0, 0x96D0), 0xAFD0),
)
_LAYOUT_SHIFT_3CYL: _RowLayout = (
    _SHIFT_AXES,
    _make_table_specs((0x5590, 0x5A90, 0x5F90), (0x6990, 0x6E90, 0x7390), (0x8CD0, 0x91D0, 0x96D0, 0x9BD0), 0xB4D0),
)
_LAYOUT_SHIFT_2CYL: _RowLayout = (
    _SHIFT_AXES,
    _make_table_specs((0x5590, 0x5A90), (0x6990, 0x6E90), (0x8CD0, 0x91D0, 0x96D0, 0x9BD0), 0xB4D0),
)
_LAYOUT_EARLY_3CYL_16: _RowLayout = (
    _EARLY_AXES_16,
    _make_table_specs((0x8094, 0x8594, 0x8A94), (0x9494, 0x9994, 0x9E94), (0xB2D4, 0xB7D4, 0xBCD4, 0xADD4), 0xC1D4),
)
_LAYOUT_EARLY_4CYL: _RowLayout = (
    _EARLY_AXES_35,
    _make_table_specs(
        (0x8094, 0x8594, 0x8A94, 0x8F94),
        (0x9494, 0x9994, 0x9E94, 0xA394),
        (0xADD4, 0xB2D4, 0xB7D4, 0xA8D4),
        0xBCD4,
    ),
)
_LAYOUT_EARLY_3CYL_R3: _RowLayout = (
    _EARLY_AXES_35,
    _make_table_specs((0x8094, 0x8594, 0x8A94), (0x9494, 0x9994, 0x9E94), (0xADD4, 0xB2D4, 0xB7D4, 0xA8D4), 0xBCD4),
)

_EADDR_LAYOUTS: dict[int, _RowLayout] = {
    16: _LAYOUT_EARLY_3CYL_16,
    17: _LAYOUT_STD_3CYL,
    18: _LAYOUT_STD_3CYL,
    19: _LAYOUT_STD_3CYL,
    20: _LAYOUT_SHIFT_3CYL,
    21: _LAYOUT_SHIFT_3CYL,
    22: _LAYOUT_SHIFT_3CYL,
    23: _LAYOUT_STD_3CYL,
    24: _LAYOUT_STD_3CYL,
    25: _LAYOUT_STD_3CYL,
    26: _LAYOUT_STD_3CYL,
    27: _LAYOUT_STD_3CYL,
    28: _LAYOUT_STD_3CYL,
    30: _LAYOUT_SHIFT_3CYL,
    32: _LAYOUT_STD_2CYL,
    33: _LAYOUT_SHIFT_2CYL,
    34: _LAYOUT_SHIFT_2CYL,
    35: _LAYOUT_EARLY_4CYL,
    36: _LAYOUT_EARLY_4CYL,
    37: _LAYOUT_EARLY_3CYL_R3,
    38: _LAYOUT_EARLY_3CYL_R3,
    39: _LAYOUT_STD_3CYL,
}

# --- embedded format tables --------------------------------------------
#
# Transcribed from TuneLibrary/Tune.cs (AGroupOfBears/OpenShimFTDI@998e2f01).

EBLOC = (
    (0x6000, 0x217, 0x6218, 0x6F2, 0x8000, 0x22BA, 0x10002, 0xA7F0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0xA22, 0x8000, 0x2C9C, 0x10002, 0xBFE6, 0x1C000, 0x30C, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x120, 0x6124, 0x762, 0x6888, 0x200, 0x8000, 0x2F76, 0x10040, 0xD450, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x120, 0x6124, 0x762, 0x6888, 0x200, 0x8000, 0x3C24, 0x10040, 0xDE10, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0xA8E, 0x8000, 0x2C6C, 0x10040, 0xCC6C, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0xAEC, 0x8000, 0x3D32, 0x10040, 0xE158, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0xABA, 0x8000, 0x3F1E, 0x10040, 0xE1C6, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0xABC, 0x8000, 0x3A6A, 0x10040, 0xE54A, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0xABC, 0x8000, 0x3A6E, 0x10040, 0xE5AE, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0xABC, 0x8000, 0x3AB4, 0x10040, 0xEAB4, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0xABC, 0x8000, 0x3D32, 0x10040, 0xEACA, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x0, 0x8000, 0x0, 0x10040, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0xAEC, 0x8000, 0x3F1E, 0x10040, 0xE19E, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x0, 0x8000, 0x0, 0x10040, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x0, 0x8000, 0x0, 0x10040, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x0, 0x8000, 0x0, 0x10040, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x28240, 0x2FFE0, 0x20, 0x30000, 0x720, 0x31000, 0x160, 0x32000, 0x5C0, 0x33000, 0x5E0, 0x38000, 0x5FE0, 0x3FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x3AA60, 0x4FFE0, 0x20, 0x50000, 0x9E0, 0x51000, 0x160, 0x52000, 0x740, 0x53000, 0x820, 0x55000, 0x7DE0, 0x5FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x3A180, 0x4FFE0, 0x20, 0x50000, 0x9E0, 0x51000, 0x160, 0x52000, 0x6E0, 0x53000, 0x820, 0x55000, 0x7DE0, 0x5FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x3A1C0, 0x4FFE0, 0x20, 0x50000, 0x9E0, 0x51000, 0x160, 0x52000, 0x6E0, 0x53000, 0x820, 0x55000, 0x7DE0, 0x5FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x39CA0, 0x4FFE0, 0x20, 0x50000, 0x9E0, 0x51000, 0x160, 0x52000, 0x6E0, 0x53000, 0x820, 0x55000, 0x7DE0, 0x5FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x426A0, 0x4FFE0, 0x20, 0x50000, 0xB80, 0x51000, 0x1A0, 0x52000, 0x8C0, 0x53000, 0x880, 0x55000, 0x8560, 0x5FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x48360, 0x4FFE0, 0x20, 0x50000, 0xD40, 0x51000, 0x1A0, 0x52000, 0xA20, 0x53000, 0x920, 0x55000, 0x8560, 0x5FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x482C0, 0x4FFE0, 0x20, 0x50000, 0xD40, 0x51000, 0x1A0, 0x52000, 0xA20, 0x53000, 0x920, 0x55000, 0x8560, 0x5FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x3B9C0, 0x4FFE0, 0x20, 0x50000, 0xAC0, 0x51000, 0x160, 0x52000, 0x720, 0x53000, 0x820, 0x55000, 0x8060, 0x5FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x3E540, 0x4FFE0, 0x20, 0x50000, 0xB60, 0x51000, 0x1A0, 0x52000, 0x880, 0x53000, 0x840, 0x55000, 0x8060, 0x5FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x34DE0, 0x4FFE0, 0x20, 0x50000, 0x920, 0x51000, 0x160, 0x52000, 0x6A0, 0x53000, 0x600, 0x55000, 0x7DE0, 0x5FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x3A0C0, 0x4FFE0, 0x20, 0x50000, 0x9C0, 0x51000, 0x160, 0x52000, 0x6E0, 0x53000, 0x820, 0x55000, 0x7DE0, 0x5FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x3E540, 0x4FFE0, 0x20, 0x50000, 0xB60, 0x51000, 0x1A0, 0x52000, 0x880, 0x53000, 0x840, 0x55000, 0x8060, 0x5FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x3A700, 0x4FFE0, 0x20, 0x50000, 0x9A0, 0x51000, 0x160, 0x52000, 0x6E0, 0x53000, 0x820, 0x55000, 0x2DA0, 0x58280, 0x4B60, 0x5FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x3F740, 0x4FFE0, 0x20, 0x50000, 0xC20, 0x51000, 0x1A0, 0x52000, 0xA40, 0x53000, 0x840, 0x55000, 0x8060, 0x5FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x482E0, 0x4FFE0, 0x20, 0x50000, 0xD40, 0x51000, 0x1A0, 0x52000, 0xA20, 0x53000, 0x920, 0x55000, 0x8560, 0x5FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x483C0, 0x4FFE0, 0x20, 0x50000, 0xD40, 0x51000, 0x1A0, 0x52000, 0xA20, 0x53000, 0x920, 0x55000, 0x8560, 0x5FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x3F3A0, 0x4FFE0, 0x20, 0x50000, 0xC80, 0x51000, 0x1E0, 0x52000, 0x720, 0x53000, 0x860, 0x55000, 0x8060, 0x5FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x44E00, 0x4FFE0, 0x20, 0x50000, 0xDC0, 0x51000, 0x2E0, 0x52000, 0x8C0, 0x53000, 0x8E0, 0x55000, 0x8560, 0x5FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x44900, 0x4FFE0, 0x20, 0x50000, 0xDC0, 0x51000, 0x2E0, 0x52000, 0x8C0, 0x53000, 0x8A0, 0x55000, 0x8560, 0x5FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x22160, 0x2FFE0, 0x20, 0x30000, 0x5E0, 0x31000, 0x140, 0x32000, 0x500, 0x33000, 0x5A0, 0x38000, 0x41E0, 0x3FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x256C0, 0x2FFE0, 0x20, 0x30000, 0x680, 0x31000, 0x160, 0x32000, 0x5A0, 0x33000, 0x5A0, 0x38000, 0x5AE0, 0x3FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x26060, 0x2FFE0, 0x20, 0x30000, 0x6A0, 0x31000, 0x160, 0x32000, 0x5C0, 0x33000, 0x5A0, 0x38000, 0x5AE0, 0x3FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x25E60, 0x2FFE0, 0x20, 0x30000, 0x6A0, 0x31000, 0x160, 0x32000, 0x5A0, 0x33000, 0x5A0, 0x38000, 0x5AE0, 0x3FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x3CB20, 0x4FFE0, 0x20, 0x50000, 0xAE0, 0x51000, 0x160, 0x52000, 0x7C0, 0x53000, 0x820, 0x55000, 0x8060, 0x5FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x48380, 0x4FFE0, 0x20, 0x50000, 0xD40, 0x51000, 0x1A0, 0x52000, 0xA20, 0x53000, 0x920, 0x55000, 0x8560, 0x5FFE0, 0x20, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x27600, 0x2FF80, 0x80, 0x30000, 0x800, 0x31000, 0x180, 0x32000, 0x400, 0x33000, 0x580, 0x38000, 0x5200, 0x3FF80, 0x80, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x25D00, 0x2FF80, 0x80, 0x30000, 0x700, 0x31000, 0x180, 0x32000, 0x400, 0x33000, 0x580, 0x38000, 0x4D00, 0x3FF80, 0x80, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x28800, 0x2FF80, 0x80, 0x30000, 0xA00, 0x31000, 0x180, 0x32000, 0x400, 0x33000, 0x580, 0x38000, 0x5A00, 0x3FF80, 0x80, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x28500, 0x2FF80, 0x80, 0x30000, 0xA80, 0x31000, 0x180, 0x32000, 0x480, 0x33000, 0x1500, 0x38000, 0x5F00, 0x3FF80, 0x80, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x3A280, 0x5FF80, 0x80, 0x60000, 0xD80, 0x61000, 0x180, 0x62000, 0x500, 0x63000, 0x2E80, 0x68000, 0x17700, 0x7FF80, 0x80, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x1E980, 0x2FF80, 0x80, 0x30000, 0x800, 0x31000, 0x200, 0x32000, 0x100, 0x33000, 0x500, 0x38000, 0x4F80, 0x3FF80, 0x80, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x21980, 0x2FF80, 0x80, 0x30000, 0xB00, 0x31000, 0x200, 0x32000, 0x180, 0x33000, 0x500, 0x38000, 0x6D80, 0x3FF80, 0x80, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0x22400, 0x2FF80, 0x80, 0x30000, 0xC80, 0x31000, 0x200, 0x32000, 0x280, 0x33000, 0x500, 0x38000, 0x6D80, 0x3FF80, 0x80, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0xF480, 0x2FF80, 0x80, 0x30000, 0x200, 0x33000, 0x280, 0x38000, 0xA80, 0x3FF80, 0x80, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0xFA00, 0x2FF80, 0x80, 0x30000, 0x280, 0x33000, 0x280, 0x38000, 0x1480, 0x3FF80, 0x80, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0xFE80, 0x2FF80, 0x80, 0x30000, 0x280, 0x33000, 0x280, 0x38000, 0x1480, 0x3FF80, 0x80, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x6000, 0xFF00, 0x2FF80, 0x80, 0x30000, 0x280, 0x33000, 0x280, 0x38000, 0x1480, 0x3FF80, 0x80, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x0, 0x160, 0x200, 0xAA00, 0x19900, 0x1E60, 0x1B900, 0x10C0, 0x1CA60, 0x1FA0, 0x1EB80, 0x10E0, 0x1FD00, 0x120, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x0, 0x160, 0x200, 0xBEC0, 0x19900, 0x1E60, 0x1B900, 0x10C0, 0x1CA60, 0x1FA0, 0x1EB80, 0x10E0, 0x1FD00, 0x120, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x0, 0x160, 0x200, 0xC020, 0x19900, 0x1E60, 0x1B900, 0x10C0, 0x1CA60, 0x1FA0, 0x1EB80, 0x10E0, 0x1FD00, 0x120, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x0, 0x160, 0x200, 0xC0A0, 0x19900, 0x1E60, 0x1B900, 0x10C0, 0x1CA60, 0x1FA0, 0x1EB80, 0x10E0, 0x1FD00, 0x120, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x0, 0x160, 0x200, 0xCCA0, 0x18900, 0x2060, 0x1AB00, 0x11C0, 0x1BD60, 0x21A0, 0x1E080, 0x11E0, 0x1F300, 0x140, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
    (0x0, 0x160, 0x200, 0xD0E0, 0x18900, 0x33C0, 0x1BD60, 0x3500, 0x1F300, 0x140, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0),
)

# map id -> EBLOC row index (Tune.mType[r*8], Tune.mType[r*8+2])
MTYPE_TBLK = {
    0x0000A734: 54, 0x0001ACDB: 29, 0x0001CC74: 59, 0x0002CC74: 59,
    0x0005EC9D: 30, 0x000FBB88: 55, 0x000FBCE8: 56, 0x0011BCE8: 56,
    0x0014BD7E: 57, 0x0015BD7E: 57, 0x002445AD: 36, 0x002545AE: 36,
    0x002645AF: 36, 0x002745B0: 36, 0x002845B1: 36, 0x002945B2: 36,
    0x003045B9: 36, 0x003145BA: 36, 0x003245BB: 36, 0x0032C84C: 58,
    0x003345BC: 36, 0x003445BD: 36, 0x0034C84C: 58, 0x003545BE: 36,
    0x005001C7: 39, 0x005745E0: 36, 0x005845E1: 36, 0x005945E2: 36,
    0x006045E9: 36, 0x006145EA: 36, 0x006245EB: 36, 0x00633C8D: 37,
    0x00643C8E: 37, 0x0064C84C: 58, 0x00653C8F: 37, 0x00663C90: 37,
    0x00673C91: 37, 0x00683C92: 37, 0x007140C9: 4, 0x007240C9: 4,
    0x007340C9: 4, 0x007540C9: 4, 0x007640C9: 4, 0x007740C9: 4,
    0x007840C9: 4, 0x0084BB5A: 5, 0x008620D0: 16, 0x0088BB00: 2,
    0x0089BB00: 2, 0x0090C385: 3, 0x0091C385: 3, 0x0093C185: 5,
    0x00C8CC74: 59, 0x00FACC74: 59, 0x0100214A: 16, 0x0101214B: 16,
    0x0104214E: 16, 0x0105214F: 16, 0x01062150: 16, 0x01072151: 16,
    0x01086794: 26, 0x01087AB7: 9, 0x01088FA2: 10, 0x01096795: 26,
    0x01097AB7: 9, 0x01098FA2: 10, 0x0110679C: 26, 0x0111DFD0: 20,
    0x01158FA2: 10, 0x012040C9: 4, 0x012140C9: 4, 0x0123B517: 18,
    0x012440C9: 4, 0x012540C9: 4, 0x012640C9: 4, 0x013567C1: 26,
    0x013667C2: 26, 0x013767C3: 26, 0x014502BC: 39, 0x015040C9: 4,
    0x0152C185: 5, 0x0152E240: 27, 0x0153C185: 5, 0x0153E241: 27,
    0x0154C185: 5, 0x0154E242: 27, 0x0155C185: 5, 0x0155E243: 27,
    0x0156C185: 5, 0x0156E244: 27, 0x0157B54B: 18, 0x0157C185: 5,
    0x0158C185: 5, 0x0159C185: 5, 0x016399F7: 17, 0x016499F8: 17,
    0x0164E211: 6, 0x016599F9: 17, 0x0165E211: 6, 0x016699FA: 17,
    0x0166E211: 6, 0x016799FB: 17, 0x0167E211: 6, 0x016899FC: 17,
    0x0168C185: 5, 0x0169A864: 19, 0x0169C185: 5, 0x0170C185: 5,
    0x01719A05: 17, 0x0171C185: 5, 0x017240C9: 4, 0x01729A06: 17,
    0x017340C9: 4, 0x017440C9: 4, 0x017540C9: 4, 0x01759A09: 17,
    0x017640C9: 4, 0x01769A0A: 17, 0x017740C9: 4, 0x0178C185: 5,
    0x01799A0D: 17, 0x0179C185: 5, 0x01809A14: 17, 0x0180C185: 5,
    0x0181C185: 5, 0x0183CA80: 33, 0x0184CA81: 33, 0x0185CA82: 33,
    0x0186CA83: 33, 0x0187CA84: 33, 0x0188CA85: 33, 0x0191CA8E: 33,
    0x0192CA8F: 33, 0x0193CA90: 33, 0x0194CA91: 33, 0x0195CA92: 33,
    0x0196CA93: 33, 0x0197D2B4: 24, 0x0198D2B5: 24, 0x0199D2B6: 24,
    0x0200D31D: 24, 0x0201D31E: 24, 0x0202D31F: 24, 0x0203688F: 26,
    0x0203B882: 7, 0x02046890: 26, 0x02056891: 26, 0x02066892: 26,
    0x02076893: 26, 0x02086894: 26, 0x0209A904: 19, 0x0210A90B: 19,
    0x0211B605: 18, 0x0212B606: 18, 0x0213225D: 16, 0x0214225E: 16,
    0x02159BDC: 38, 0x02169BDD: 38, 0x02179BDE: 38, 0x02189BDF: 38,
    0x02199BE0: 38, 0x02209BE7: 38, 0x02219BE8: 38, 0x02229BE9: 38,
    0x02239BEA: 38, 0x02249BEB: 38, 0x02259BEC: 38, 0x02269BED: 38,
    0x02279BEE: 38, 0x02289BEF: 38, 0x0229CB26: 33, 0x0230CB2D: 33,
    0x0231CB2E: 33, 0x0232CB2F: 33, 0x02331931: 40, 0x02341932: 40,
    0x02351933: 40, 0x02361934: 40, 0x02371935: 40, 0x0238A933: 19,
    0x0240A93B: 19, 0x0242A93D: 19, 0x0244E103: 20, 0x0246E105: 20,
    0x0247E106: 20, 0x0248E107: 20, 0x0250E10F: 20, 0x0251E110: 20,
    0x0252B646: 18, 0x0254B648: 18, 0x0255B649: 18, 0x02561954: 40,
    0x0261D37E: 24, 0x0262CB5F: 33, 0x0263CB60: 33, 0x0264CB61: 33,
    0x0265CB62: 33, 0x0266CB63: 33, 0x0267CB64: 33, 0x0268CB65: 33,
    0x0269CB66: 33, 0x0270CB6D: 33, 0x0271CB6E: 33, 0x027222BC: 16,
    0x027322BD: 16, 0x0274A96F: 19, 0x0275A970: 19, 0x0276A971: 19,
    0x0277E136: 20, 0x0278E137: 20, 0x0279B66D: 18, 0x02809A65: 28,
    0x02819A66: 28, 0x02829A67: 28, 0x02839A68: 28, 0x02849A69: 28,
    0x02859A6A: 28, 0x02879B1B: 17, 0x02889B1C: 17, 0x02899B1D: 17,
    0x02909B24: 17, 0x02919B25: 17, 0x02929B26: 17, 0x02933AA4: 25,
    0x02943AA5: 25, 0x02953AA6: 25, 0x02963AA7: 25, 0x03023B13: 25,
    0x03039FA0: 35, 0x03049FA1: 35, 0x03059FA2: 35, 0x03069FA3: 35,
    0x03079FA4: 35, 0x03089FA5: 35, 0x03099FA6: 35, 0x03109FAD: 35,
    0x03119AF6: 28, 0x03129AF7: 28, 0x0313CC10: 33, 0x0314CC11: 33,
    0x0315CC12: 33, 0x0316CC13: 33, 0x0317B882: 7, 0x0317CC14: 33,
    0x0318CC15: 33, 0x0319CC16: 33, 0x0320CC1D: 33, 0x0321CC1E: 33,
    0x0322CC1F: 33, 0x0323CC20: 33, 0x0324CC21: 33, 0x0325CC22: 33,
    0x0326CC23: 33, 0x0327CC24: 33, 0x0328CC25: 33, 0x0329B590: 8,
    0x0329B882: 7, 0x0329CC26: 33, 0x0330CC2D: 33, 0x0331CC2E: 33,
    0x0332CC2F: 33, 0x0333CC30: 33, 0x0334CC31: 33, 0x0335CC32: 33,
    0x0336CC33: 33, 0x0337CC34: 33, 0x0338CC35: 33, 0x0339D865: 34,
    0x0340D86C: 34, 0x0341D86D: 34, 0x0342D86E: 34, 0x0343D86F: 34,
    0x0344D870: 34, 0x0345D871: 34, 0x0346D872: 34, 0x0347D873: 34,
    0x0348D874: 34, 0x0349D875: 34, 0x0350D87C: 34, 0x0351D87D: 34,
    0x03521A50: 40, 0x03531A51: 40, 0x03541A52: 40, 0x03551A53: 40,
    0x03569FF3: 35, 0x03579FF4: 35, 0x03589FF5: 35, 0x03599FF6: 35,
    0x03609FFD: 35, 0x03619FFE: 35, 0x03629FFF: 35, 0x0363A000: 35,
    0x03641A62: 40, 0x03651A63: 40, 0x03661A64: 40, 0x03671A65: 40,
    0x03681A66: 40, 0x0369D895: 34, 0x0370D89C: 34, 0x0371D89D: 34,
    0x0372D89E: 34, 0x0373D89F: 34, 0x03743B85: 25, 0x03759C09: 17,
    0x03769C0A: 17, 0x03779C0B: 17, 0x03789C0C: 17, 0x03799C0D: 17,
    0x03809C14: 17, 0x0381AA7C: 19, 0x0382AA7D: 19, 0x0383E242: 20,
    0x0384E243: 20, 0x0385AA80: 19, 0x0386AA81: 19, 0x0387E246: 20,
    0x0388E247: 20, 0x0389E248: 20, 0x0390E24F: 20, 0x0391E250: 20,
    0x0392E251: 20, 0x0393D4B0: 24, 0x0394D4B1: 24, 0x0395D4B2: 24,
    0x0396D4B3: 24, 0x0397D4B4: 24, 0x0398D4B5: 24, 0x03996A25: 26,
    0x04006A8C: 26, 0x04016A8D: 26, 0x04026A8E: 26, 0x04036A8F: 26,
    0x04046A90: 26, 0x0405AB00: 19, 0x0406B7FA: 18, 0x04079C9B: 17,
    0x04089C9C: 17, 0x04099C9D: 17, 0x04109CA4: 17, 0x04119CA5: 17,
    0x04129CA6: 17, 0x0412B590: 8, 0x0412B882: 7, 0x04139CA7: 17,
    0x04149CA8: 17, 0x04159CA9: 17, 0x04169CAA: 17, 0x04176AA3: 26,
    0x04186AA4: 26, 0x0419E507: 27, 0x0420E50E: 27, 0x0421E50F: 27,
    0x0422E510: 27, 0x0423E511: 27, 0x04243C35: 25, 0x04253C36: 25,
    0x04267E51: 21, 0x04277E52: 21, 0x04287E53: 21, 0x04288FA2: 10,
    0x04297E54: 21, 0x04298FA2: 10, 0x04307E5B: 21, 0x04319CC5: 17,
    0x04329CC6: 17, 0x04339CC7: 17, 0x04349CC8: 17, 0x04359CC9: 17,
    0x04369CCA: 17, 0x0437D963: 34, 0x0438D964: 34, 0x0439D965: 34,
    0x0440D96C: 34, 0x0441D96D: 34, 0x0442D96E: 34, 0x0443D96F: 34,
    0x0444D970: 34, 0x0445D971: 34, 0x0446D972: 34, 0x0447D973: 34,
    0x0448D974: 34, 0x0449D975: 34, 0x0450D97C: 34, 0x0451D97D: 34,
    0x0452D97E: 34, 0x0453D97F: 34, 0x0454D980: 34, 0x0455D981: 34,
    0x0456D982: 34, 0x0457A7A1: 22, 0x0458A7A2: 22, 0x0459A7A3: 22,
    0x0460A7AA: 22, 0x0461A7AB: 22, 0x0462A7AC: 22, 0x0463A7AD: 22,
    0x0465A3FA: 23, 0x0466A3FB: 23, 0x0468A3FD: 23, 0x0471A406: 23,
    0x0472A407: 23, 0x0473A408: 23, 0x0475A40A: 23, 0x0476A40B: 23,
    0x0477A40C: 23, 0x0478A40D: 23, 0x0479A40E: 23, 0x0480A415: 23,
    0x0481A416: 23, 0x0482A417: 23, 0x0483A418: 23, 0x0484A419: 23,
    0x0485A41A: 23, 0x0486A41B: 23, 0x0487A41C: 23, 0x0488A41D: 23,
    0x0489A41E: 23, 0x0490A425: 23, 0x0491A426: 23, 0x0492A427: 23,
    0x04939C72: 31, 0x04949C73: 31, 0x04959C74: 31, 0x04969C75: 31,
    0x0497D9C3: 34, 0x0498D9C4: 34, 0x0499D9C5: 34, 0x0500DA2C: 34,
    0x0501DA2D: 34, 0x0502DA2E: 34, 0x0503DA2F: 34, 0x0504DA30: 34,
    0x0505DA31: 34, 0x0506DA32: 34, 0x0507DA33: 34, 0x0508DA34: 34,
    0x0509DA35: 34, 0x0510DA3C: 34, 0x0511DA3D: 34, 0x0512DA3E: 34,
    0x0513DA3F: 34, 0x0514DA40: 34, 0x0515DA41: 34, 0x0516DA42: 34,
    0x05179CF6: 31, 0x05189CF7: 31, 0x05199CF8: 31, 0x05209CFF: 31,
    0x05219D00: 31, 0x05229D01: 31, 0x05239D02: 31, 0x05249D03: 31,
    0x05259D04: 31, 0x0526B91A: 18, 0x0527B91B: 18, 0x0528B91C: 18,
    0x0529E3E8: 20, 0x0530A120: 43, 0x0530E3EF: 20, 0x0531B925: 18,
    0x0532E3F1: 20, 0x0533E3F2: 20, 0x0534AC2F: 19, 0x0535AC30: 19,
    0x0536AC31: 19, 0x0537AC32: 19, 0x0538AC33: 19, 0x0539AC34: 19,
    0x0540AC3B: 19, 0x0541AC3C: 19, 0x05429DD6: 17, 0x05439DD7: 17,
    0x05449DD8: 17, 0x0544ACB9: 42, 0x05459DD9: 17, 0x05469DDA: 17,
    0x05479DDB: 17, 0x05489DDC: 17, 0x05499DDD: 17, 0x05509DE4: 17,
    0x05519DE5: 17, 0x05529DE6: 17, 0x05539DE7: 17, 0x0554B948: 18,
    0x0555B949: 18, 0x0556E415: 20, 0x0557E416: 20, 0x0558E417: 20,
    0x0559E418: 20, 0x05609DF4: 17, 0x05619DF5: 17, 0x05629DF6: 17,
    0x05639DF7: 17, 0x05649DF8: 17, 0x05659DF9: 17, 0x05669DFA: 17,
    0x05679DFB: 17, 0x05689DFC: 17, 0x05699DFD: 17, 0x05709E04: 17,
    0x05719E05: 17, 0x0572D68F: 24, 0x0573D690: 24, 0x0574D691: 24,
    0x05756C01: 26, 0x05786C04: 26, 0x05806C0C: 26, 0x0583E671: 27,
    0x0586E674: 27, 0x05883D99: 25, 0x05893D9A: 25, 0x05903DA1: 25,
    0x05913DA2: 25, 0x05923DA3: 25, 0x05939D78: 28, 0x05949D79: 28,
    0x05959D7A: 28, 0x05969D7B: 28, 0x05979D7C: 28, 0x05989D7D: 28,
    0x05991C97: 40, 0x0600A595: 23, 0x0601A596: 23, 0x0602A597: 23,
    0x0603A598: 23, 0x0604A599: 23, 0x0605A59A: 23, 0x0606A59B: 23,
    0x0607A59C: 23, 0x0608A59D: 23, 0x06098034: 21, 0x0610803B: 21,
    0x0611803C: 21, 0x0612803D: 21, 0x0613803E: 21, 0x06149EA8: 17,
    0x06159EA9: 17, 0x06169EAA: 17, 0x06179EAB: 17, 0x06189EAC: 17,
    0x06199EAD: 17, 0x06209EB4: 17, 0x06219EB5: 17, 0x06229EB6: 17,
    0x06239EB7: 17, 0x06249EB8: 17, 0x06259EB9: 17, 0x06269E05: 31,
    0x06279E06: 31, 0x06289E07: 31, 0x06299E08: 31, 0x06309E0F: 31,
    0x06319E10: 31, 0x06329270: 41, 0x06339271: 41, 0x06349272: 41,
    0x06359273: 41, 0x06369274: 41, 0x06379275: 41, 0x0644ACB9: 42,
    0x0650928E: 41, 0x0651928F: 41, 0x06529290: 41, 0x06539291: 41,
    0x06549292: 41, 0x06559293: 41, 0x06569E35: 31, 0x06579E36: 31,
    0x06589E37: 31, 0x06599E38: 31, 0x0660DB8C: 34, 0x06851D83: 40,
    0x06861D84: 40, 0x06871D85: 40, 0x06881D86: 40, 0x07129EF1: 31,
    0x07139EF2: 31, 0x07149EF3: 31, 0x0714B590: 8, 0x07159EF4: 31,
    0x07169EF5: 31, 0x07300B7C: 47, 0x07307A2B: 50, 0x0731DC5D: 34,
    0x0732DC5E: 34, 0x07357802: 44, 0x0740DC6C: 34, 0x0741DC6D: 34,
    0x0742DC6E: 34, 0x0743DC6F: 34, 0x0744DC70: 34, 0x07534509: 44,
    0x076693A4: 41, 0x076793A5: 41, 0x076893A6: 41, 0x076993A7: 41,
    0x077093AE: 41, 0x077193AF: 41, 0x07721E70: 40, 0x07731E71: 40,
    0x07741E72: 40, 0x07751E73: 40, 0x07761E74: 40, 0x0777A414: 35,
    0x0782DCAE: 34, 0x0783DCAF: 34, 0x07909F6F: 31, 0x08059443: 41,
    0x08069444: 41, 0x0806B590: 8, 0x0807DD33: 34, 0x08300780: 45,
    0x0830292D: 51, 0x083057CE: 48, 0x0830CAC5: 45, 0x08315259: 49,
    0x08318A0C: 53, 0x0832292D: 51, 0x083257CE: 48, 0x083274FF: 52,
    0x08328A0C: 53, 0x0832A011: 31, 0x0832E37D: 49, 0x0833A012: 31,
    0x0915DE41: 34, 0x0916DE42: 34, 0x0917DE43: 34, 0x09188FA2: 10,
    0x0918B590: 8, 0x0918DE44: 34, 0x09300780: 45, 0x0930CAC5: 45,
    0x09320780: 45, 0x10300780: 45, 0x10305259: 49, 0x10306EDE: 49,
    0x10308A0C: 53, 0x1062E5FC: 32, 0x1063E5FD: 32, 0x1064E5FE: 32,
    0x1065E5FF: 32, 0x1066E600: 32, 0x1067E601: 32, 0x1068E602: 32,
    0x1069E603: 32, 0x11237AB7: 9,
    0x11238FA2: 10, 0x11300780: 45, 0x1130EAAB: 46, 0x11320780: 45,
    0x11328A0C: 53, 0x1132E37D: 49, 0x1133EAAB: 46, 0x12328A0C: 53,
    0x1232E37D: 49, 0x277BCC74: 59, 0x277CCC74: 59, 0x277DCC74: 59,
    0x27D9CC74: 59, 0x27DFCC74: 59, 0x27E2CC74: 59, 0x283DCC74: 59,
    0x2844CC74: 59, 0x2905CC74: 59, 0x4E8CCC74: 59, 0x4EF0CC74: 59,
    0x60072FA3: 12, 0x60112FA3: 12, 0x60122FA3: 12, 0x60152FA3: 12,
    0x60162FA3: 12, 0x60202FA3: 12, 0x60272FA3: 12, 0x60302FA3: 12,
    0x60332FA3: 12, 0x60342FA3: 12, 0x61032FA3: 12, 0x61052FA3: 12,
    0x985248CF: 0, 0x985348CF: 0, 0x985448CF: 0, 0x985548CF: 0,
    0x985648CF: 0, 0x985748CF: 0, 0x985848CF: 0, 0x985948CF: 0,
    0x986048CF: 0, 0x986148CF: 0, 0x986248CF: 0, 0x986348CF: 0,
    0x9888087D: 1, 0x9889087D: 1, 0x9890087D: 1, 0x9891087D: 1,
    0x9892087D: 1, 0x9893087D: 1, 0x9894087D: 1, 0x9895087D: 1,
    0x9896087D: 1, 0x9897087D: 1, 0x9898087D: 1, 0x9899087D: 1,
    0x9CA5CC74: 59, 0x9CABCC74: 59, 0x9D10CC74: 59, 0x9D11CC74: 59,
    0x9D12CC74: 59, 0x9D75CC74: 59, 0xEACCCC74: 59, 0xEB30CC74: 59,
}

RWHEEL = (
    0, 2566, 2431, 2503, 3037, 2627, 2263, 3724,
    2550, 3912, 2267, 3635, 3117, 3328, 2488, 2596,
    2537, 2347, 2655, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0,
)

# Per-eAddr-row Keihin metadata (16 <= typT < 80) from OpenShimFTDI@998e2f01 Tune.cs:
#   row -> (cal_base, cal_end, valid_mod, rev_off, spd_off, fan_off)
# All 22 rows in EDITABLE_EADDR_ROWS (16..28, 30, 32..39) are admitted for
# offline editing and checksum repair (excluding 20256Map 0x02561954 and
# eAddr[29] race-kit row); only eAddr[25] is verified on a bundled binary.
EADDR_SPECS: dict[int, tuple[int, int, int, int, int, int]] = {
    16: (0x30000, 0x40000, 0, 0x0590, 0x335E, 0x2266),
    17: (0x50000, 0x60000, 0, 0x069E, 0x357A, 0x22F4),
    18: (0x50000, 0x60000, 1, 0x0696, 0x357A, 0x22A0),
    19: (0x50000, 0x60000, 0, 0x0696, 0x357A, 0x22A0),
    20: (0x50000, 0x60000, 10, 0x07D0, 0x3596, 0x234A),
    21: (0x50000, 0x60000, 11, 0x08B8, 0x35EA, 0x234E),
    22: (0x50000, 0x60000, 11, 0x08B8, 0x35EA, 0x234E),
    23: (0x50000, 0x60000, 0, 0x0752, 0x357E, 0x22A0),
    24: (0x50000, 0x60000, 3, 0x07AC, 0x357E, 0x232E),
    25: (0x50000, 0x60000, 0, 0x061C, 0x33A2, 0x226E),
    26: (0x50000, 0x60000, 0, 0x068E, 0x357A, 0x22A0),
    27: (0x50000, 0x60000, 3, 0x07AC, 0x357E, 0x232E),
    28: (0x50000, 0x60000, 0, 0x066A, 0x357A, 0x22A0),
    29: (0x50000, 0x60000, 0, 0x0876, 0x357E, 0x232E),
    30: (0x50000, 0x60000, 12, 0x08B8, 0x35EA, 0x234E),
    32: (0x50000, 0x60000, 5, 0x0894, 0x0000, 0x22A0),
    33: (0x50000, 0x60000, 9, 0x08FA, 0x35E2, 0x233C),
    34: (0x50000, 0x60000, 8, 0x08F8, 0x35A6, 0x233C),
    35: (0x30000, 0x40000, 0, 0x04EA, 0x333C, 0x2224),
    36: (0x30000, 0x40000, 0, 0x055C, 0x334A, 0x2240),
    37: (0x30000, 0x40000, 0, 0x0570, 0x334C, 0x2240),
    38: (0x30000, 0x40000, 0, 0x0570, 0x334C, 0x2240),
    39: (0x50000, 0x60000, 4, 0x0766, 0x357E, 0x232E),
}

# Map identifier (BE32 header[20:24]) grouped by (eaddr_row, typ_t) for all 545
# Triumph Keihin (hdr[0]=103, 16 <= typT < 80) entries in OpenShimFTDI@998e2f01
# 2.5.8/TuneLibrary/Tune.cs (531 in 2.5.5 plus 14 added in 2.5.8).
_KEIHIN_IDENT_GROUPS: tuple[tuple[int, int, tuple[int, ...]], ...] = (
    (16, 16, (
        0x008620D0, 0x0100214A, 0x0101214B, 0x0104214E, 0x0105214F, 0x01062150,
        0x01072151, 0x0213225D, 0x0214225E, 0x027222BC, 0x027322BD,
    )),
    (17, 17, (
        0x01719A05, 0x01729A06, 0x01759A09, 0x01769A0A, 0x01799A0D, 0x01809A14,
        0x04139CA7, 0x04149CA8, 0x04159CA9, 0x04169CAA, 0x04319CC5, 0x04329CC6,
        0x04339CC7, 0x04349CC8, 0x04359CC9, 0x04369CCA, 0x05609DF4, 0x05619DF5,
        0x05629DF6, 0x05639DF7, 0x05649DF8, 0x05659DF9, 0x05669DFA, 0x05679DFB,
        0x05689DFC, 0x05699DFD, 0x05709E04, 0x05719E05,
    )),
    (17, 20, (
        0x016399F7, 0x016499F8, 0x016599F9, 0x016699FA, 0x016799FB, 0x016899FC,
        0x02879B1B, 0x02889B1C, 0x02899B1D, 0x02909B24, 0x02919B25, 0x02929B26,
        0x03759C09, 0x03769C0A, 0x03779C0B, 0x03789C0C, 0x03799C0D, 0x03809C14,
        0x04079C9B, 0x04089C9C, 0x04099C9D, 0x04109CA4, 0x04119CA5, 0x04129CA6,
        0x05429DD6, 0x05439DD7, 0x05449DD8, 0x05459DD9, 0x05469DDA, 0x05479DDB,
        0x05489DDC, 0x05499DDD, 0x05509DE4, 0x05519DE5, 0x05529DE6, 0x05539DE7,
        0x06149EA8, 0x06159EA9, 0x06169EAA, 0x06179EAB, 0x06189EAC, 0x06199EAD,
        0x06209EB4, 0x06219EB5, 0x06229EB6, 0x06239EB7, 0x06249EB8, 0x06259EB9,
    )),
    (18, 18, (
        0x0111DFD0, 0x0123B517, 0x0157B54B, 0x0169A864, 0x0209A904, 0x0210A90B,
        0x0238A933, 0x0240A93B, 0x0242A93D, 0x0274A96F, 0x0275A970, 0x0276A971,
        0x0381AA7C, 0x0382AA7D, 0x0385AA80, 0x0386AA81, 0x0405AB00, 0x0534AC2F,
        0x0535AC30, 0x0536AC31, 0x0537AC32, 0x0538AC33, 0x0539AC34, 0x0540AC3B,
        0x0541AC3C,
    )),
    (19, 19, (
        0x0211B605, 0x0212B606, 0x0244E103, 0x0246E105, 0x0247E106, 0x0248E107,
        0x0250E10F, 0x0251E110, 0x0252B646, 0x0254B648, 0x0255B649, 0x0277E136,
        0x0278E137, 0x0279B66D, 0x0383E242, 0x0384E243, 0x0387E246, 0x0388E247,
        0x0389E248, 0x0390E24F, 0x0391E250, 0x0392E251, 0x0406B7FA, 0x0526B91A,
        0x0527B91B, 0x0528B91C, 0x0529E3E8, 0x0530E3EF, 0x0531B925, 0x0532E3F1,
        0x0533E3F2, 0x0554B948, 0x0555B949, 0x0556E415, 0x0557E416, 0x0558E417,
        0x0559E418,
    )),
    (20, 22, (
        0x04267E51, 0x04277E52, 0x04287E53, 0x04297E54, 0x04307E5B, 0x06098034,
        0x0610803B, 0x0611803C, 0x0612803D, 0x0613803E,
    )),
    (21, 24, (
        0x0457A7A1, 0x0458A7A2, 0x0459A7A3, 0x0460A7AA, 0x0461A7AB, 0x0462A7AC,
        0x0463A7AD, 0x0465A3FA, 0x0466A3FB, 0x0468A3FD, 0x0471A406, 0x0472A407,
        0x0473A408, 0x0475A40A, 0x0476A40B, 0x0483A418, 0x0484A419, 0x0485A41A,
        0x0486A41B, 0x0487A41C, 0x0488A41D, 0x0489A41E, 0x0490A425, 0x0491A426,
        0x0492A427, 0x05179CF6, 0x05189CF7, 0x05199CF8, 0x05209CFF, 0x05219D00,
        0x05229D01, 0x05239D02, 0x05249D03, 0x05259D04, 0x0600A595, 0x0601A596,
        0x0602A597, 0x0603A598, 0x0604A599, 0x0605A59A, 0x0606A59B, 0x0607A59C,
        0x0608A59D, 0x06569E35, 0x06579E36, 0x06589E37, 0x06599E38, 0x07129EF1,
        0x07139EF2, 0x07149EF3, 0x07159EF4, 0x07169EF5, 0x07909F6F, 0x0832A011,
        0x0833A012,
    )),
    (22, 28, (
        0x0477A40C, 0x0478A40D, 0x0479A40E, 0x0480A415, 0x0481A416, 0x0482A417,
        0x04939C72, 0x04949C73, 0x04959C74, 0x04969C75, 0x06269E05, 0x06279E06,
        0x06289E07, 0x06299E08, 0x06309E0F, 0x06319E10,
    )),
    (23, 32, (
        0x0197D2B4, 0x0198D2B5, 0x0199D2B6, 0x0200D31D, 0x0201D31E, 0x0202D31F,
        0x0261D37E, 0x0393D4B0, 0x0394D4B1, 0x0395D4B2, 0x0396D4B3, 0x0397D4B4,
        0x0398D4B5, 0x0572D68F, 0x0573D690, 0x0574D691,
    )),
    (24, 33, (
        0x02933AA4, 0x02943AA5, 0x02953AA6, 0x02963AA7, 0x03023B13, 0x03743B85,
        0x04243C35, 0x04253C36, 0x05883D99, 0x05893D9A, 0x05903DA1, 0x05913DA2,
        0x05923DA3,
    )),
    (25, 40, (
        0x01086794, 0x01096795, 0x0110679C, 0x013567C1, 0x013667C2, 0x013767C3,
        0x0203688F, 0x02046890, 0x02056891, 0x02066892, 0x02076893, 0x02086894,
        0x03996A25, 0x04006A8C, 0x04016A8D, 0x04026A8E, 0x04036A8F, 0x04046A90,
        0x04176AA3, 0x04186AA4, 0x05756C01, 0x05786C04, 0x05806C0C,
    )),
    (26, 41, (
        0x0152E240, 0x0153E241, 0x0154E242, 0x0155E243, 0x0156E244, 0x0419E507,
        0x0420E50E, 0x0421E50F, 0x0422E510, 0x0423E511, 0x0583E671, 0x0586E674,
    )),
    (27, 42, (
        0x02809A65, 0x02819A66, 0x02829A67, 0x02839A68, 0x02849A69, 0x02859A6A,
        0x03119AF6, 0x03129AF7, 0x05939D78, 0x05949D79, 0x05959D7A, 0x05969D7B,
        0x05979D7C, 0x05989D7D,
    )),
    (28, 48, (
        0x0001ACDB,
    )),
    (29, 62, (
        0x0005EC9D,
    )),
    (30, 29, (
        0x06329270, 0x06339271, 0x06349272, 0x06359273, 0x06369274, 0x06379275,
        0x0650928E, 0x0651928F, 0x06529290, 0x06539291, 0x06549292, 0x06559293,
        0x076693A4, 0x076793A5, 0x076893A6, 0x076993A7, 0x077093AE, 0x077193AF,
        0x08059443, 0x08069444, 0x1062E5FC, 0x1063E5FD, 0x1064E5FE, 0x1065E5FF,
        0x1066E600, 0x1067E601, 0x1068E602, 0x1069E603,
    )),
    (32, 72, (
        0x0183CA80, 0x0184CA81, 0x0185CA82, 0x0186CA83, 0x0193CA90, 0x0194CA91,
        0x0195CA92, 0x0196CA93, 0x0270CB6D, 0x0271CB6E, 0x0321CC1E, 0x0322CC1F,
        0x0327CC24, 0x0328CC25, 0x0329CC26, 0x0330CC2D, 0x0335CC32, 0x0336CC33,
        0x0337CC34, 0x0338CC35,
    )),
    (32, 73, (
        0x0187CA84, 0x0188CA85, 0x0191CA8E, 0x0192CA8F, 0x0229CB26, 0x0230CB2D,
        0x0231CB2E, 0x0232CB2F, 0x0262CB5F, 0x0263CB60, 0x0264CB61, 0x0265CB62,
        0x0266CB63, 0x0267CB64, 0x0268CB65, 0x0269CB66, 0x0313CC10, 0x0314CC11,
        0x0315CC12, 0x0316CC13, 0x0317CC14, 0x0318CC15, 0x0319CC16, 0x0320CC1D,
        0x0323CC20, 0x0324CC21, 0x0325CC22, 0x0326CC23, 0x0331CC2E, 0x0332CC2F,
        0x0333CC30, 0x0334CC31,
    )),
    (33, 74, (
        0x0339D865, 0x0340D86C, 0x0349D875, 0x0350D87C, 0x0351D87D, 0x0373D89F,
        0x0441D96D, 0x0442D96E, 0x0443D96F, 0x0452D97E, 0x0453D97F, 0x0454D980,
        0x0455D981, 0x0456D982, 0x0501DA2D, 0x0502DA2E, 0x0503DA2F, 0x0512DA3E,
        0x0513DA3F, 0x0514DA40, 0x0515DA41, 0x0516DA42, 0x0741DC6D, 0x0742DC6E,
        0x0807DD33,
    )),
    (33, 75, (
        0x0341D86D, 0x0342D86E, 0x0343D86F, 0x0344D870, 0x0345D871, 0x0346D872,
        0x0347D873, 0x0348D874, 0x0369D895, 0x0370D89C, 0x0371D89D, 0x0372D89E,
        0x0437D963, 0x0438D964, 0x0439D965, 0x0440D96C, 0x0444D970, 0x0445D971,
        0x0446D972, 0x0447D973, 0x0448D974, 0x0449D975, 0x0450D97C, 0x0451D97D,
        0x0497D9C3, 0x0498D9C4, 0x0499D9C5, 0x0500DA2C, 0x0504DA30, 0x0505DA31,
        0x0506DA32, 0x0507DA33, 0x0508DA34, 0x0509DA35, 0x0510DA3C, 0x0511DA3D,
        0x0660DB8C, 0x0731DC5D, 0x0732DC5E, 0x0740DC6C, 0x0743DC6F, 0x0744DC70,
        0x0782DCAE, 0x0783DCAF, 0x0915DE41, 0x0916DE42, 0x0917DE43, 0x0918DE44,
    )),
    (34, 78, (
        0x03039FA0, 0x03049FA1, 0x03059FA2, 0x03069FA3, 0x03079FA4, 0x03089FA5,
        0x03099FA6, 0x03109FAD, 0x03569FF3, 0x03579FF4, 0x03589FF5, 0x03599FF6,
        0x03609FFD, 0x03619FFE, 0x03629FFF, 0x0363A000, 0x0777A414,
    )),
    (35, 70, (
        0x002445AD, 0x002545AE, 0x002645AF, 0x002745B0, 0x002845B1, 0x002945B2,
        0x003045B9, 0x003145BA, 0x003245BB, 0x003345BC, 0x003445BD, 0x003545BE,
        0x005745E0, 0x005845E1, 0x005945E2, 0x006045E9, 0x006145EA, 0x006245EB,
    )),
    (36, 71, (
        0x00633C8D, 0x00643C8E, 0x00653C8F, 0x00663C90, 0x00673C91, 0x00683C92,
    )),
    (37, 64, (
        0x02159BDC, 0x02169BDD, 0x02179BDE, 0x02189BDF, 0x02199BE0, 0x02209BE7,
        0x02219BE8, 0x02229BE9, 0x02239BEA, 0x02249BEB, 0x02259BEC, 0x02269BED,
        0x02279BEE, 0x02289BEF,
    )),
    (38, 65, (
        0x005001C7, 0x014502BC,
    )),
    (39, 66, (
        0x02331931, 0x02341932, 0x02351933, 0x02361934, 0x02371935, 0x02561954,
        0x03521A50, 0x03531A51, 0x03541A52, 0x03551A53, 0x03641A62, 0x03651A63,
        0x03661A64, 0x03671A65, 0x03681A66, 0x05991C97, 0x06851D83, 0x06861D84,
        0x06871D85, 0x06881D86, 0x07721E70, 0x07731E71, 0x07741E72, 0x07751E73,
        0x07761E74,
    )),
)
MTYPE_KEIHIN_META: dict[int, tuple[int, int]] = {
    ident: (er, typt) for er, typt, ids in _KEIHIN_IDENT_GROUPS for ident in ids
}


# --- container obfuscation ----------------------------------------------


def _check_buffer_bounds(raw: bytes, *, min_len: int = 4) -> None:
    if not isinstance(raw, (bytes, bytearray, memoryview)):
        raise ValueError("input must be bytes-like")
    if len(raw) < min_len:
        raise ValueError(f"image too short ({len(raw)} bytes; minimum {min_len})")
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError(
            f"image exceeds {MAX_FILE_BYTES} byte limit ({len(raw)} bytes)"
        )


def decrypt(raw: bytes) -> bytes:
    """Decode TuneECU CBC-like XOR container obfuscation (not self-inverse).

    ``plain[i] = raw[i] ^ prev ^ key[(i - 4) % 4]``, ``prev = raw[i]``,
    with ``key = (u32le(raw[0:4]) | 0x80808080)``.
    """
    _check_buffer_bounds(raw, min_len=4)
    seed = struct.unpack_from("<I", raw, 0)[0] | 0x80808080
    key = seed.to_bytes(4, "little")
    out = bytearray(len(raw))
    out[:4] = raw[:4]
    prev = 0
    k0, k1, k2, k3 = key
    for i in range(4, len(raw)):
        c = raw[i]
        kv = (k0, k1, k2, k3)[(i - 4) & 3]
        out[i] = c ^ prev ^ kv
        prev = c
    return bytes(out)


def encrypt(plain: bytes) -> bytes:
    """Encode a plaintext TuneECU container (exact inverse of ``decrypt``).

    ``cipher[i] = plain[i] ^ prev ^ key[(i - 4) % 4]``, ``prev = cipher[i]``.
    """
    _check_buffer_bounds(plain, min_len=4)
    seed = struct.unpack_from("<I", plain, 0)[0] | 0x80808080
    key = seed.to_bytes(4, "little")
    out = bytearray(len(plain))
    out[:4] = plain[:4]
    prev = 0
    k0, k1, k2, k3 = key
    for i in range(4, len(plain)):
        kv = (k0, k1, k2, k3)[(i - 4) & 3]
        c = plain[i] ^ prev ^ kv
        out[i] = c
        prev = c
    return bytes(out)


def block_pairs(row: tuple[int, ...]) -> list[tuple[int, int]]:
    """Return non-empty ``(address, length)`` pairs from one ``EBLOC`` row."""
    pairs: list[tuple[int, int]] = []
    for i in range(0, len(row), 2):
        if row[i + 1] == 0:
            break
        pairs.append((row[i], row[i + 1]))
    return pairs


def _u16be_sum(buf: bytes | bytearray | memoryview, start: int, end: int) -> int:
    if start < 0 or end > len(buf) or end <= start or (end - start) & 1:
        raise ValueError(
            f"invalid BE16 checksum range 0x{start:X}..0x{end:X}"
        )
    count = (end - start) // 2
    return sum(struct.unpack_from(f">{count}H", buf, start)) & 0xFFFF


def be16(buf: bytes | bytearray | memoryview, off: int, n: int) -> list[int]:
    """Read ``n`` unsigned 16-bit big-endian integers starting at ``off``."""
    return list(struct.unpack_from(f">{n}H", buf, off))


def be16s(buf: bytes | bytearray | memoryview, off: int, n: int) -> list[int]:
    """Read ``n`` signed 16-bit big-endian integers starting at ``off``."""
    return list(struct.unpack_from(f">{n}h", buf, off))


# --- dataclasses --------------------------------------------------------


@dataclass
class Container:
    """Parsed plaintext TuneECU ``.hex`` container and 1 MiB scattered map."""

    size: int
    raw_sha256: str
    plaintext: bytes
    header: bytes
    hdr_type: int
    hdr_family: str
    description_bytes: bytes
    description: str
    nfo_offset: int
    data_offset: int
    data_end: int
    blocks: tuple[tuple[int, int], ...]
    block_file_offsets: tuple[tuple[int, int, int], ...]
    trailer_offset: int | None
    trailer_sums: tuple[int, int] | None
    trailing_suffix: bytes
    has_nonzero_trim_table: bool
    ident: int
    map_number: str
    fw_number: str | None
    wheel_ref: int
    eaddr_row: int | None
    typ_t: int | None
    ebloc_row: int | None
    ebloc_matches: bool | None
    memo: bytes

    def file_offset_for(self, addr: int, length: int) -> int | None:
        """Return plaintext file offset if ``[addr, addr+length)`` lies inside one block."""
        if length < 0:
            return None
        end = addr + length
        for b_addr, b_len, f_off in self.block_file_offsets:
            if b_addr <= addr and end <= b_addr + b_len:
                return f_off + (addr - b_addr)
        return None


@dataclass(frozen=True)
class ChecksumReport:
    """Four-point integrity report for a Triumph Keihin TuneECU ``.hex`` file."""

    ok: bool
    repair_supported: bool
    repair_blocked_reason: str
    hdr_type: int
    ident: int
    map_number: str
    eaddr_row: int | None
    typ_t: int | None
    valid_mod: int | None
    cal_base: int | None
    cal_end: int | None
    cal_computed: int | None
    cal_footer_stored: int | None
    cal_marker: str | None
    header_cal_stored: int | None
    footer_cal_ok: bool | None
    header_cal_ok: bool | None
    fw_start: int | None
    fw_computed: int | None
    fw_footer_stored: int | None
    fw_marker: str | None
    header_fw_stored: int | None
    fw_ok: bool | None
    trailer_split: str
    trailer_stored: tuple[int, int] | None
    trailer_expected_cal_base: tuple[int, int] | None
    trailer_expected_cal_end: tuple[int, int] | None
    trailer_ok: bool | None
    plaintext_checksum_spans: tuple[tuple[int, int], ...]
    bundled_binary_verified: bool
    hardware_tested: bool = False
    valid_mod_ok: bool | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "repair_supported": self.repair_supported,
            "repair_blocked_reason": self.repair_blocked_reason,
            "hdr_type": self.hdr_type,
            "ident": f"0x{self.ident:08X}",
            "map_number": self.map_number,
            "eaddr_row": self.eaddr_row,
            "typ_t": self.typ_t,
            "valid_mod": self.valid_mod,
            "cal_region": (
                f"0x{self.cal_base:05X}..0x{self.cal_end:05X}"
                if self.cal_base is not None and self.cal_end is not None
                else None
            ),
            "cal_computed": f"0x{self.cal_computed:04X}" if self.cal_computed is not None else None,
            "valid_mod_ok": self.valid_mod_ok,
            "cal_footer_stored": (
                f"0x{self.cal_footer_stored:04X}" if self.cal_footer_stored is not None else None
            ),
            "cal_marker": self.cal_marker,
            "header_cal_stored": (
                f"0x{self.header_cal_stored:04X}" if self.header_cal_stored is not None else None
            ),
            "footer_cal_ok": self.footer_cal_ok,
            "header_cal_ok": self.header_cal_ok,
            "fw_start": f"0x{self.fw_start:05X}" if self.fw_start is not None else None,
            "fw_computed": f"0x{self.fw_computed:04X}" if self.fw_computed is not None else None,
            "fw_footer_stored": (
                f"0x{self.fw_footer_stored:04X}" if self.fw_footer_stored is not None else None
            ),
            "fw_marker": self.fw_marker,
            "header_fw_stored": (
                f"0x{self.header_fw_stored:04X}" if self.header_fw_stored is not None else None
            ),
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
            "bundled_binary_verified": self.bundled_binary_verified,
            "hardware_tested": self.hardware_tested,
        }


@dataclass(frozen=True)
class ScalarParam:
    """One 16-bit big-endian calibration scalar."""

    name: str
    label: str
    offset: int
    raw: int
    display_value: float | None
    unit: str
    verified_on_bundled_binary: bool
    note: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "label": self.label,
            "offset": f"0x{self.offset:05X}",
            "raw": self.raw,
            "display_value": self.display_value,
            "unit": self.unit,
            "verified_on_bundled_binary": self.verified_on_bundled_binary,
            "note": self.note,
        }


@dataclass
class Table:
    """One decoded 2D calibration table (32 x 20)."""

    name: str
    offset: int
    grid: list[list[int]]
    verified: bool
    note: str = ""
    display_label: str = ""
    signed: bool = False
    scale: float = 1.0
    unit: str = "raw"
    x_axis_name: str = "TPS"
    y_axis_name: str = "RPM"
    category: str = ""
    editable: bool = False

    def __post_init__(self) -> None:
        if not self.display_label:
            self.display_label = self.name

    @property
    def value_range(self) -> tuple[int, int]:
        flat = [v for row in self.grid for v in row]
        return (min(flat), max(flat))

    def scaled_grid(self) -> list[list[float]]:
        if self.scale == 1.0:
            return [[float(v) for v in row] for row in self.grid]
        digits = 1 if self.scale >= 0.1 else 2
        return [[round(v * self.scale, digits) for v in row] for row in self.grid]

    def monotone_rows(self) -> int:
        return sum(1 for row in self.grid if row == sorted(row))

    def summary_dict(self, *, include_grid: bool = False) -> dict[str, Any]:
        lo, hi = self.value_range
        out: dict[str, Any] = {
            "name": self.name,
            "display_label": self.display_label,
            "offset": f"0x{self.offset:05X}",
            "rows": len(self.grid),
            "cols": len(self.grid[0]) if self.grid else 0,
            "signed": self.signed,
            "scale": self.scale,
            "unit": self.unit,
            "x_axis": self.x_axis_name,
            "y_axis": self.y_axis_name,
            "category": self.category,
            "raw_range": [lo, hi],
            "scaled_range": (
                [round(lo * self.scale, 2), round(hi * self.scale, 2)]
                if self.scale != 1.0
                else [lo, hi]
            ),
            "verified": self.verified,
            "editable": self.editable,
            "note": self.note,
        }
        if include_grid:
            out["grid"] = self.grid
            out["scaled_grid"] = self.scaled_grid()
        return out


@dataclass
class Image:
    """Decoded Triumph Keihin TuneECU ``.hex`` calibration image."""

    path: str
    size: int
    raw_sha256: str
    hdr_type: int
    hdr_family: str
    ident: int
    map_number: str
    fw_number: str | None
    description: str
    wheel_ref: int
    eaddr_row: int | None
    typ_t: int | None
    valid_mod: int | None
    cal_base: int | None
    cal_end: int | None
    blocks: tuple[tuple[int, int], ...]
    map_axis: list[int]
    tps_axis: int
    rpm_axis: int
    irpm_axis: list[int]
    throttle: list[int]
    rpm: list[int]
    tables: dict[str, Table] = field(default_factory=dict)
    scalars: dict[str, ScalarParam] = field(default_factory=dict)
    checksums: ChecksumReport | None = None
    edit_supported: bool = False
    edit_blocked_reason: str = ""
    bundled_binary_verified: bool = False
    has_nonzero_trim_table: bool = False
    hardware_tested: bool = False

    def as_dict(self, *, table: str | None = None) -> dict[str, Any]:
        if table is not None and table not in self.tables:
            known = ", ".join(sorted(self.tables))
            raise ValueError(f"unknown table {table!r}; available: {known}")
        return {
            "path": self.path,
            "size": self.size,
            "sha256": self.raw_sha256,
            "hdr_type": self.hdr_type,
            "hdr_family": self.hdr_family,
            "ident": f"0x{self.ident:08X}",
            "map_number": self.map_number,
            "fw_number": self.fw_number,
            "description": self.description,
            "wheel_ref": self.wheel_ref,
            "eaddr_row": self.eaddr_row,
            "typ_t": self.typ_t,
            "valid_mod": self.valid_mod,
            "cal_region": (
                f"0x{self.cal_base:05X}..0x{self.cal_end:05X}"
                if self.cal_base is not None and self.cal_end is not None
                else None
            ),
            "blocks": [
                {"address": f"0x{a:05X}", "length": f"0x{ln:X}", "bytes": ln}
                for a, ln in self.blocks
            ],
            "axes": {
                "MAP": {"offset": f"0x{self.cal_base + OFF_CAL_MAP_AXIS:05X}"
                        if self.cal_base is not None else None,
                        "unit": "hPa", "values": self.map_axis},
                "TPS": {"offset": f"0x{self.tps_axis:05X}",
                        "unit": "0.1%", "values": self.throttle},
                "RPM": {"offset": f"0x{self.rpm_axis:05X}",
                        "unit": "RPM", "values": self.rpm},
                "iRPM": {"offset": f"0x{self.cal_base + OFF_CAL_IRPM_AXIS:05X}"
                         if self.cal_base is not None else None,
                         "unit": "RPM", "values": self.irpm_axis},
            },
            "tables": {
                name: tbl.summary_dict(include_grid=(table == name))
                for name, tbl in self.tables.items()
            },
            "scalars": {name: sc.as_dict() for name, sc in self.scalars.items()},
            "checksums": self.checksums.as_dict() if self.checksums is not None else None,
            "edit_supported": self.edit_supported,
            "edit_blocked_reason": self.edit_blocked_reason,
            "bundled_binary_verified": self.bundled_binary_verified,
            "has_nonzero_trim_table": self.has_nonzero_trim_table,
            "flash_ready": False,
            "hardware_tested": self.hardware_tested,
            "not_claimed": dict(NOT_CLAIMED),
        }


@dataclass(frozen=True)
class EditChange:
    """One applied 16-bit calibration cell or scalar change."""

    kind: str
    name: str
    row: int | None
    col: int | None
    offset: int
    file_offset: int
    old_raw: int
    new_raw: int

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "kind": self.kind,
            "name": self.name,
            "offset": f"0x{self.offset:05X}",
            "plaintext_file_offset": f"0x{self.file_offset:05X}",
            "old_raw": self.old_raw,
            "new_raw": self.new_raw,
        }
        if self.kind == "table":
            out["row"] = self.row
            out["col"] = self.col
        return out


@dataclass(frozen=True)
class BuildResult:
    """Result of applying offline calibration edits to a TuneECU ``.hex`` file."""

    source_sha256: str
    output_sha256: str
    output_bytes: bytes
    map_number: str
    ident: int
    eaddr_row: int
    typ_t: int
    changes: tuple[EditChange, ...]
    checksums_before: ChecksumReport
    checksums_after: ChecksumReport
    byte_identical_to_source: bool
    bundled_binary_verified: bool
    flash_ready: bool = False
    hardware_tested: bool = False

    def metadata_dict(self) -> dict[str, Any]:
        return {
            "source_sha256": self.source_sha256,
            "output_sha256": self.output_sha256,
            "output_size": len(self.output_bytes),
            "map_number": self.map_number,
            "ident": f"0x{self.ident:08X}",
            "eaddr_row": self.eaddr_row,
            "typ_t": self.typ_t,
            "change_count": len(self.changes),
            "changes": [c.as_dict() for c in self.changes],
            "checksums_before": self.checksums_before.as_dict(),
            "checksums_after": self.checksums_after.as_dict(),
            "byte_identical_to_source": self.byte_identical_to_source,
            "bundled_binary_verified": self.bundled_binary_verified,
            "flash_ready": self.flash_ready,
            "hardware_tested": self.hardware_tested,
            "upstream_source": UPSTREAM_SOURCE,
            "upstream_license": UPSTREAM_LICENSE,
        }


# --- container parsing & scattering -------------------------------------


def scatter(img: bytes, ebloc_row: tuple[int, ...] | None = None) -> bytes:
    """Place a decrypted TuneECU container into a 1 MiB ``0xFF``-filled image.

    Reads the ``u16le`` description length and ``b"nfo"`` block table when
    present (fixing the earlier ``30 + desc_len + 4`` alignment shift).
    """
    memo = bytearray(b"\xff" * MEMORY_SIZE)
    if len(img) >= HEADER_SIZE + 6:
        desc_len = struct.unpack_from("<H", img, HEADER_SIZE)[0]
        nfo_off = HEADER_SIZE + 2 + desc_len
        if nfo_off + 4 <= len(img) and img[nfo_off : nfo_off + 3] == b"nfo":
            count = img[nfo_off + 3]
            pairs_off = nfo_off + 4
            data_off = pairs_off + count * 8
            if count > 0 and data_off <= len(img):
                cur = data_off
                for i in range(count):
                    addr, length = struct.unpack_from("<II", img, pairs_off + i * 8)
                    if cur + length > len(img) or addr + length > MEMORY_SIZE:
                        raise ValueError("TuneECU block overflows image or address space")
                    memo[addr : addr + length] = img[cur : cur + length]
                    cur += length
                return bytes(memo)
    if ebloc_row is None:
        raise ValueError("missing TuneECU 'nfo' block table and no fallback EBLOC row")
    pairs = block_pairs(ebloc_row)
    pos = len(pairs) * 8 + 30
    for addr, length in pairs:
        if pos + length > len(img) or addr + length > MEMORY_SIZE:
            raise ValueError("TuneECU fallback block overflows image or address space")
        memo[addr : addr + length] = img[pos : pos + length]
        pos += length
    return bytes(memo)


def parse_container(raw: bytes) -> Container:
    """Decrypt, validate, and scatter a TuneECU ``.hex`` container."""
    _check_buffer_bounds(raw, min_len=HEADER_SIZE + 6)
    raw_bytes = bytes(raw)
    img = decrypt(raw_bytes)
    magic = struct.unpack_from("<I", img, 0)[0]
    if (magic & 0xFFFFFFF0) != BLOCK_MAGIC:
        raise ValueError(
            f"not a TuneECU .hex container (decoded magic 0x{magic:08X})"
        )
    hdr_type = img[0]
    hdr_family = HDR_NAMES.get(hdr_type, f"unknown header type {hdr_type}")
    if hdr_type not in (97, 103):
        raise ValueError(
            f"unsupported TuneECU family: hdr[0]={hdr_type} ({hdr_family}); "
            "only Keihin containers (103 Triumph, 97 KTM) are parsed"
        )
    header = img[:HEADER_SIZE]
    desc_len = struct.unpack_from("<H", img, HEADER_SIZE)[0]
    nfo_off = HEADER_SIZE + 2 + desc_len
    if nfo_off + 4 > len(img):
        raise ValueError("truncated TuneECU description header")
    description_bytes = img[HEADER_SIZE + 2 : nfo_off]
    if img[nfo_off : nfo_off + 3] != b"nfo":
        raise ValueError(
            f"expected b'nfo' marker at offset 0x{nfo_off:X}, "
            f"found {img[nfo_off : nfo_off + 3]!r}"
        )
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
        if addr + length > MEMORY_SIZE:
            raise ValueError(
                f"TuneECU block {i} (0x{addr:X}+0x{length:X}) exceeds 1 MiB address space"
            )
        if cur + length > len(img):
            raise ValueError(
                f"TuneECU block {i} (0x{addr:X}+0x{length:X}) extends past end of file"
            )
        blocks.append((addr, length))
        block_file_offsets.append((addr, length, cur))
        cur += length

    # Reject overlapping ECU address ranges.
    prev_end = -1
    for addr, length in sorted(blocks):
        if addr < prev_end:
            raise ValueError(f"overlapping TuneECU blocks near 0x{addr:X}")
        prev_end = addr + length

    data_end = cur
    rem = len(img) - data_end
    if rem == 0:
        trailer_offset = None
        trailer_sums = None
        trailing_suffix = b""
    elif rem >= 8:
        trailer_offset = data_end
        trailer_sums = struct.unpack_from("<II", img, data_end)
        trailing_suffix = img[data_end + 8 :]
    else:
        raise ValueError(
            f"truncated TuneECU trailer checksum ({rem} trailing bytes; expected 8)"
        )

    memo = bytearray(b"\xff" * MEMORY_SIZE)
    for addr, length, f_off in block_file_offsets:
        memo[addr : addr + length] = img[f_off : f_off + length]

    ident = struct.unpack_from(">I", header, 20)[0]
    if hdr_type == 103:
        map_number = f"{(header[19] << 16) | (header[12] << 8) | header[13]:x}"
        fw_number: str | None = (
            f"{(header[19] << 16) | (header[20] << 8) | header[21]:x}"
        )
    else:
        map_number = header[4:20].split(b"\x00", 1)[0].decode("ascii", errors="replace")
        fw_number = None

    wheel_ref = header[27]
    meta = MTYPE_KEIHIN_META.get(ident) if hdr_type == 103 else None
    eaddr_row = meta[0] if meta is not None else None
    typ_t = meta[1] if meta is not None else None
    ebloc_row = MTYPE_TBLK.get(ident)
    ebloc_matches: bool | None = None
    if ebloc_row is not None and 0 <= ebloc_row < len(EBLOC):
        ebloc_matches = blocks == block_pairs(EBLOC[ebloc_row])

    has_nonzero_trim = len(trailing_suffix) >= TRIM_TABLE_MIN_BYTES and any(
        trailing_suffix
    )

    return Container(
        size=len(raw_bytes),
        raw_sha256=hashlib.sha256(raw_bytes).hexdigest(),
        plaintext=img,
        header=header,
        hdr_type=hdr_type,
        hdr_family=hdr_family,
        description_bytes=description_bytes,
        description=description_bytes.decode("ascii", errors="replace"),
        nfo_offset=nfo_off,
        data_offset=data_off,
        data_end=data_end,
        blocks=tuple(blocks),
        block_file_offsets=tuple(block_file_offsets),
        trailer_offset=trailer_offset,
        trailer_sums=trailer_sums,
        trailing_suffix=trailing_suffix,
        has_nonzero_trim_table=has_nonzero_trim,
        ident=ident,
        map_number=map_number,
        fw_number=fw_number,
        wheel_ref=wheel_ref,
        eaddr_row=eaddr_row,
        typ_t=typ_t,
        ebloc_row=ebloc_row,
        ebloc_matches=ebloc_matches,
        memo=bytes(memo),
    )


# --- checksums ----------------------------------------------------------


def _evaluate_valid_mod(
    c: Container,
    memo: bytes | bytearray | memoryview,
    cal_base: int,
    cal_end: int,
    valid_mod: int,
) -> tuple[bool | None, list[tuple[int, int]], list[tuple[int, int]], str]:
    """Evaluate TuneECU ``IMap.ValidMod`` secondary checksum bytes.

    Returns ``(ok, updates, file_spans, error)`` where ``updates`` are
    ``(ecu_addr, expected_byte)`` pairs and ``file_spans`` are their
    corresponding ``(plaintext_offset, 1)`` spans. Any out-of-bounds,
    uncovered, or colliding target returns a non-empty ``error`` so callers
    refuse repair rather than overwriting arbitrary calibration data.
    """
    if valid_mod == 0:
        return None, [], [], ""
    if valid_mod not in VALID_MOD_CLASSES:
        return False, [], [], f"unsupported ValidMod class {valid_mod}"

    row = CHKMAP[valid_mod - 1]
    cal_size = cal_end - cal_base
    if row[0] != 0x8000:
        out_base = row[0]
        ptr_base = row[1]
        groups: list[list[int]] = []
        i = 2
        while i < 16:
            grp: list[int] = []
            while i < 16 and row[i] > 0:
                grp.append(row[i])
                i += 1
            groups.append(grp)
            i += 1

        ptr_len = len(groups) * 2
        if ptr_base + ptr_len > cal_size - 4 or c.file_offset_for(cal_base + ptr_base, ptr_len) is None:
            return False, [], [], f"pointer table at 0x{cal_base + ptr_base:05X} is uncovered"

        protected: set[int] = set(range(cal_base + ptr_base, cal_base + ptr_base + ptr_len))
        for grp in groups:
            for w_off in grp:
                if w_off + 2 > cal_size - 4:
                    return False, [], [], f"word offset 0x{w_off:04X} exceeds calibration window"
                protected.update((cal_base + w_off, cal_base + w_off + 1))

        updates: list[tuple[int, int]] = []
        file_spans: list[tuple[int, int]] = []
        seen_targets: set[int] = set()
        for g_idx, grp in enumerate(groups):
            total = 0
            for w_off in grp:
                addr = cal_base + w_off
                total += (memo[addr] << 8) + memo[addr + 1]
            p_hi = memo[cal_base + ptr_base + g_idx * 2]
            p_lo = memo[cal_base + ptr_base + g_idx * 2 + 1]
            for rel_off, val in ((out_base + p_hi, (total >> 8) & 0xFF), (out_base + p_lo, total & 0xFF)):
                if not (0 <= rel_off < cal_size - 4):
                    return False, [], [], f"target 0x{cal_base + rel_off:05X} outside calibration window"
                ecu_addr = cal_base + rel_off
                if ecu_addr in seen_targets:
                    return False, [], [], f"colliding target 0x{ecu_addr:05X}"
                if ecu_addr in protected:
                    return False, [], [], f"target 0x{ecu_addr:05X} overlaps pointer or summed word"
                f_off = c.file_offset_for(ecu_addr, 1)
                if f_off is None:
                    return False, [], [], f"target 0x{ecu_addr:05X} is not covered by a block"
                seen_targets.add(ecu_addr)
                updates.append((ecu_addr, val))
                file_spans.append((f_off, 1))
        ok = all(memo[addr] == val for addr, val in updates)
        file_spans.sort()
        return ok, updates, file_spans, ""

    # Range-sum mode (row[0] == 0x8000): pairs of [start, end) terminated by 0x8000.
    i = 1
    ranges: list[tuple[int, int]] = []
    while i + 1 < 16 and row[i] != 0x8000:
        start, end = row[i], row[i + 1]
        if start >= end or (end - start) & 1 or end > cal_size:
            return False, [], [], f"invalid range 0x{start:04X}..0x{end:04X}"
        ranges.append((start, end))
        i += 2
    if i + 3 >= 16:
        return False, [], [], "malformed CHKMAP range-sum terminator"
    hi_rel = row[i + 2]
    lo_rel = row[i + 3]
    if hi_rel == lo_rel or not (0 <= hi_rel < cal_size - 4) or not (0 <= lo_rel < cal_size - 4):
        return False, [], [], f"invalid target pair (0x{hi_rel:04X}, 0x{lo_rel:04X})"
    for rel_off in (hi_rel, lo_rel):
        if any(start <= rel_off < end for start, end in ranges):
            return False, [], [], f"target 0x{cal_base + rel_off:05X} falls inside summed range"
    hi_foff = c.file_offset_for(cal_base + hi_rel, 1)
    lo_foff = c.file_offset_for(cal_base + lo_rel, 1)
    if hi_foff is None or lo_foff is None:
        return False, [], [], "range-sum target byte is not covered by a block"

    total = 0
    for start, end in ranges:
        total += _u16be_sum(memo, cal_base + start, cal_base + end)
    updates = [
        (cal_base + hi_rel, (total >> 8) & 0xFF),
        (cal_base + lo_rel, total & 0xFF),
    ]
    file_spans = sorted(((hi_foff, 1), (lo_foff, 1)))
    ok = all(memo[addr] == val for addr, val in updates)
    return ok, updates, file_spans, ""


def _trailer_sums_for_memo(
    memo: bytes | bytearray | memoryview,
    blocks: tuple[tuple[int, int], ...],
    cal_base: int,
    cal_end: int,
) -> tuple[tuple[int, int], tuple[int, int]]:
    fw_sum = 0
    cal_sum = 0
    below_end = 0
    above_end = 0
    for addr, length in blocks:
        s = sum(memo[addr : addr + length])
        if addr < cal_base:
            fw_sum = (fw_sum + s) & 0xFFFFFFFF
        else:
            cal_sum = (cal_sum + s) & 0xFFFFFFFF
        if addr < cal_end:
            below_end = (below_end + s) & 0xFFFFFFFF
        else:
            above_end = (above_end + s) & 0xFFFFFFFF
    return (fw_sum, cal_sum), (below_end, above_end)


def verify_checksums(raw_or_container: bytes | Container) -> ChecksumReport:
    """Verify calibration, header, firmware, and trailer checksums."""
    c = (
        raw_or_container
        if isinstance(raw_or_container, Container)
        else parse_container(raw_or_container)
    )
    spec = EADDR_SPECS.get(c.eaddr_row) if c.eaddr_row is not None else None
    cal_base = spec[0] if spec is not None else None
    cal_end = spec[1] if spec is not None else None
    valid_mod = spec[2] if spec is not None else None
    bundled_verified = c.eaddr_row in BUNDLED_BINARY_VERIFIED_EADDR_ROWS

    cal_computed: int | None = None
    cal_footer_stored: int | None = None
    cal_marker: str | None = None
    header_cal_stored = struct.unpack_from(">H", c.header, 14)[0] if c.hdr_type == 103 else None
    footer_cal_ok: bool | None = None
    header_cal_ok: bool | None = None
    cal_footer_file_off: int | None = None

    fw_start: int | None = None
    fw_computed: int | None = None
    fw_footer_stored: int | None = None
    fw_marker: str | None = None
    header_fw_stored = struct.unpack_from(">H", c.header, 22)[0] if c.hdr_type == 103 else None
    fw_ok: bool | None = None

    trailer_split = "absent" if c.trailer_sums is None else "unverified"
    exp_cal_base: tuple[int, int] | None = None
    exp_cal_end: tuple[int, int] | None = None
    trailer_ok: bool | None = None

    if cal_base is not None and cal_end is not None and c.hdr_type == 103:
        cal_computed = _u16be_sum(c.memo, cal_base, cal_end - 2)
        header_cal_ok = header_cal_stored == cal_computed
        cal_marker_off = c.file_offset_for(cal_end - 4, 4)
        if cal_marker_off is not None:
            cal_footer_file_off = cal_marker_off + 2
            cal_marker = c.memo[cal_end - 4 : cal_end - 2].hex()
            cal_footer_stored = struct.unpack_from(">H", c.memo, cal_end - 2)[0]
            footer_cal_ok = (
                c.memo[cal_end - 4 : cal_end - 2] == MARKER_BYTES
                and cal_footer_stored == cal_computed
            )
        else:
            footer_cal_ok = False

        fw_blocks = [(a, ln) for a, ln in c.blocks if a < cal_base]
        if fw_blocks:
            fw_start = min(a for a, _ in fw_blocks)
            fw_marker_off = c.file_offset_for(cal_base - 4, 4)
            if fw_start & 1 == 0 and fw_marker_off is not None:
                fw_computed = _u16be_sum(c.memo, fw_start, cal_base - 2)
                fw_marker = c.memo[cal_base - 4 : cal_base - 2].hex()
                fw_footer_stored = struct.unpack_from(">H", c.memo, cal_base - 2)[0]
                fw_ok = (
                    c.memo[cal_base - 4 : cal_base - 2] == MARKER_BYTES
                    and fw_footer_stored == fw_computed
                    and header_fw_stored == fw_computed
                )
            else:
                fw_ok = False

        exp_cal_base, exp_cal_end = _trailer_sums_for_memo(
            c.memo, c.blocks, cal_base, cal_end
        )
        if c.trailer_sums is None:
            trailer_split = "absent"
            trailer_ok = False
        elif c.trailer_sums == exp_cal_base:
            trailer_split = "cal_base"
            trailer_ok = True
        elif c.trailer_sums == exp_cal_end:
            trailer_split = "cal_end"
            trailer_ok = True
        else:
            trailer_split = "mismatch"
            trailer_ok = False

    reason = ""
    if c.hdr_type != 103:
        reason = (
            f"only Triumph Keihin header type 103 is supported for checksum repair "
            f"(got {c.hdr_type}: {c.hdr_family})"
        )
    elif c.ident == EXCLUDED_IDENT_20256:
        reason = "20256Map (ident 0x02561954, typT=66, valid_mod=4) is excluded"
    elif c.eaddr_row is None or spec is None:
        reason = f"unknown Triumph Keihin map identifier 0x{c.ident:08X}"
    elif c.eaddr_row not in EDITABLE_EADDR_ROWS:
        reason = (
            f"eAddr row {c.eaddr_row} (typT {c.typ_t}) uses a non-uniform layout "
            "and is not admitted for offline editing"
        )
    elif (cal_base, cal_end) not in ADMITTED_CAL_WINDOWS:
        reason = (
            f"calibration window 0x{cal_base:05X}..0x{cal_end:05X} "
            f"(eAddr row {c.eaddr_row}) is not supported"
        )
    elif valid_mod not in (0, *VALID_MOD_CLASSES):
        reason = (
            f"unsupported ValidMod secondary checksum class {valid_mod} "
            f"(eAddr row {c.eaddr_row}, typT {c.typ_t})"
        )
    elif c.ebloc_matches is False:
        reason = (
            "embedded block table does not match expected EBLOC layout for this map ID"
        )
    elif cal_footer_file_off is None or cal_marker != "aaaa":
        assert cal_end is not None
        reason = (
            f"calibration footer or 0xAAAA marker at "
            f"0x{cal_end - 4:05X}..0x{cal_end - 1:05X} is missing"
        )
    elif c.trailer_offset is None:
        reason = "trailing 8-byte checksum trailer is absent"
    elif c.has_nonzero_trim_table:
        reason = (
            "container carries a non-zero embedded trim payload (>=12,292 bytes); "
            "refused to avoid silently discarding trims"
        )

    valid_mod_ok: bool | None = None
    vm_spans: list[tuple[int, int]] = []
    if (
        reason == ""
        and valid_mod
        and cal_base is not None
        and cal_end is not None
    ):
        valid_mod_ok, _, vm_spans, vm_error = _evaluate_valid_mod(
            c, c.memo, cal_base, cal_end, valid_mod
        )
        if vm_error:
            reason = f"ValidMod class {valid_mod} error: {vm_error}"

    repair_supported = reason == ""
    spans: list[tuple[int, int]] = []
    if repair_supported and cal_footer_file_off is not None:
        spans.append((14, 2))
        spans.extend(vm_spans)
        spans.append((cal_footer_file_off, 2))
        if c.trailer_offset is not None:
            spans.append((c.trailer_offset, 8))

    ok = bool(
        repair_supported
        and valid_mod_ok is not False
        and footer_cal_ok is True
        and header_cal_ok is True
        and fw_ok is not False
        and trailer_ok is True
    )
    return ChecksumReport(
        ok=ok,
        repair_supported=repair_supported,
        repair_blocked_reason=reason,
        hdr_type=c.hdr_type,
        ident=c.ident,
        map_number=c.map_number,
        eaddr_row=c.eaddr_row,
        typ_t=c.typ_t,
        valid_mod=valid_mod,
        cal_base=cal_base,
        cal_end=cal_end,
        cal_computed=cal_computed,
        cal_footer_stored=cal_footer_stored,
        cal_marker=cal_marker,
        header_cal_stored=header_cal_stored,
        footer_cal_ok=footer_cal_ok,
        header_cal_ok=header_cal_ok,
        fw_start=fw_start,
        fw_computed=fw_computed,
        fw_footer_stored=fw_footer_stored,
        fw_marker=fw_marker,
        header_fw_stored=header_fw_stored,
        fw_ok=fw_ok,
        trailer_split=trailer_split,
        trailer_stored=c.trailer_sums,
        trailer_expected_cal_base=exp_cal_base,
        trailer_expected_cal_end=exp_cal_end,
        trailer_ok=trailer_ok,
        plaintext_checksum_spans=tuple(spans),
        bundled_binary_verified=bundled_verified,
        valid_mod_ok=valid_mod_ok,
    )


def _assemble_and_repair(
    c: Container,
    memo: bytearray,
    *,
    cal_base: int,
    cal_end: int,
    split_mode: str,
    valid_mod: int = 0,
) -> bytes:
    if split_mode not in ("cal_base", "cal_end"):
        raise ValueError(f"invalid trailer split mode {split_mode!r}")
    if valid_mod:
        _, updates, _, vm_error = _evaluate_valid_mod(
            c, memo, cal_base, cal_end, valid_mod
        )
        if vm_error:
            raise ValueError(f"ValidMod class {valid_mod} error: {vm_error}")
        for ecu_addr, val in updates:
            memo[ecu_addr] = val
    new_cal_cs = _u16be_sum(memo, cal_base, cal_end - 2)
    struct.pack_into(">H", memo, cal_end - 2, new_cal_cs)
    header = bytearray(c.header)
    struct.pack_into(">H", header, 14, new_cal_cs)

    parts = [
        bytes(header),
        struct.pack("<H", len(c.description_bytes)),
        c.description_bytes,
        b"nfo",
        bytes((len(c.blocks),)),
    ]
    for addr, length in c.blocks:
        parts.append(struct.pack("<II", addr, length))
    for addr, length in c.blocks:
        parts.append(bytes(memo[addr : addr + length]))

    exp_base, exp_end = _trailer_sums_for_memo(memo, c.blocks, cal_base, cal_end)
    sums = exp_base if split_mode == "cal_base" else exp_end
    parts.append(struct.pack("<II", sums[0], sums[1]))
    parts.append(c.trailing_suffix)

    plain = b"".join(parts)
    if len(plain) != len(c.plaintext):
        raise ValueError("internal length mismatch during container reassembly")
    return encrypt(plain)


def repair_checksums(raw: bytes, *, split_mode: str | None = None) -> bytes:
    """Recompute calibration footer, header[14:16], and trailer checksums.

    Never modifies firmware bytes, axes, tables, or trailing suffix bytes.
    Refuses if firmware checksums are invalid or if the trailer split mode
    cannot be preserved or inferred unambiguously.
    """
    c = parse_container(raw)
    report = verify_checksums(c)
    if not report.repair_supported:
        raise ValueError(f"checksum repair refused: {report.repair_blocked_reason}")
    if report.fw_ok is False:
        raise ValueError(
            "checksum repair refused: firmware checksum or 0xAAAA marker is invalid; "
            "firmware bytes are never silently repaired"
        )
    assert report.cal_base is not None and report.cal_end is not None

    if split_mode is not None:
        if split_mode not in ("cal_base", "cal_end"):
            raise ValueError("split_mode must be 'cal_base' or 'cal_end'")
        chosen = split_mode
    elif report.trailer_split in ("cal_base", "cal_end"):
        chosen = report.trailer_split
    else:
        assert c.trailer_sums is not None
        assert report.trailer_expected_cal_base is not None
        fw_sum = report.trailer_expected_cal_base[0]
        has_above_end = any(a >= report.cal_end for a, _ in c.blocks)
        if c.trailer_sums[0] == fw_sum and (c.trailer_sums[1] != 0 or fw_sum == 0):
            chosen = "cal_base"
        elif c.trailer_sums[1] == 0 and not has_above_end and c.trailer_sums[0] != fw_sum:
            chosen = "cal_end"
        else:
            raise ValueError(
                "checksum repair refused: cannot unambiguously infer trailer split "
                "('cal_base' vs 'cal_end') from corrupted trailer"
            )

    if report.ok and chosen == report.trailer_split:
        return bytes(raw)

    out = _assemble_and_repair(
        c,
        bytearray(c.memo),
        cal_base=report.cal_base,
        cal_end=report.cal_end,
        split_mode=chosen,
        valid_mod=report.valid_mod or 0,
    )
    after = verify_checksums(out)
    if not after.ok:
        raise ValueError("repaired container failed post-repair verification")
    return out


# --- axis discovery (fallback for unmapped / non-editable images) -------


def find_throttle_axis(memo: bytes) -> int:
    """Locate the 20-entry monotonically increasing throttle axis ending at 1000."""
    hits: list[int] = []
    limit = len(memo) - MPOS * 2
    for off in range(0, limit, 2):
        vals = be16(memo, off, MPOS)
        if vals[0] == 0 and vals[-1] == 1000 and vals == sorted(vals) and vals[1] > 0:
            hits.append(off)
    if len(hits) != 1:
        raise ValueError(f"expected 1 throttle axis, found {len(hits)}")
    return hits[0]


def find_rpm_axis(memo: bytes, tps_off: int) -> tuple[int, list[int]]:
    """Read the 32-entry RPM axis immediately following the TPS axis."""
    rpm_off = tps_off + OFF_RPM
    vals = be16(memo, rpm_off, FREV)
    if vals != sorted(vals) or not (5000 <= vals[-1] <= 20000):
        raise ValueError(f"RPM axis at 0x{rpm_off:X} failed sanity check")
    return rpm_off, vals


def _read_grid(
    memo: bytes, off: int, *, signed: bool = False
) -> list[list[int]]:
    reader = be16s if signed else be16
    return [reader(memo, off + r * MPOS * 2, MPOS) for r in range(FREV)]


def _ignition_display_label(name: str, eaddr_row: int) -> str:
    if name == "I4":
        return "I (N)"
    if eaddr_row in GEAR_IGNITION_EADDR_ROWS:
        return {"I1": "I (1st)", "I2": "I (2nd)", "I3": "I (3-6th)"}.get(name, name)
    return name


def _build_scalars(c: Container, eaddr_row: int) -> dict[str, ScalarParam]:
    cal_base, _, _, rev_off, spd_off, fan_off = EADDR_SPECS[eaddr_row]
    verified = eaddr_row in BUNDLED_BINARY_VERIFIED_EADDR_ROWS
    provenance_note = (
        "Verified against bundled 20207Map.hex and DAYTONA_TYPE7_PARAMETERS.md."
        if verified
        else (
            f"Address transcribed from OpenShimFTDI@998e2f01 Tune.cs eAddr[{eaddr_row}]; "
            "no bundled binary verification yet."
        )
    )
    scalars: dict[str, ScalarParam] = {}

    rev_addr = cal_base + rev_off
    if c.file_offset_for(rev_addr, 2) is not None:
        raw = struct.unpack_from(">H", c.memo, rev_addr)[0]
        scalars["rev_limit"] = ScalarParam(
            name="rev_limit",
            label="Rev Limit",
            offset=rev_addr,
            raw=raw,
            display_value=float(raw),
            unit="RPM",
            verified_on_bundled_binary=verified,
            note=f"Unsigned u16be RPM cut. {provenance_note}",
        )

    fan_addr = cal_base + fan_off
    if c.file_offset_for(fan_addr, 2) is not None:
        raw = struct.unpack_from(">H", c.memo, fan_addr)[0]
        scalars["thermo_fan"] = ScalarParam(
            name="thermo_fan",
            label="Thermo Fan",
            offset=fan_addr,
            raw=raw,
            display_value=round(raw / 10.0, 1),
            unit="degC",
            verified_on_bundled_binary=verified,
            note=f"Unsigned u16be temperature (raw / 10.0 degC). {provenance_note}",
        )

    spd_addr = cal_base + spd_off
    if spd_off != 0 and c.file_offset_for(spd_addr, 2) is not None:
        raw = struct.unpack_from(">H", c.memo, spd_addr)[0]
        ref = RWHEEL[c.wheel_ref] if 0 <= c.wheel_ref < len(RWHEEL) else 0
        pct = round((ref / raw - 1.0) * 100.0, 2) if (ref > 0 and raw > 0) else None
        scalars["speedo_adjust"] = ScalarParam(
            name="speedo_adjust",
            label="Speedo Adjust",
            offset=spd_addr,
            raw=raw,
            display_value=pct,
            unit="%",
            verified_on_bundled_binary=verified,
            note=(
                f"Unsigned u16be speedometer pulse ratio (wheel_ref={c.wheel_ref}, "
                f"rWheel={ref}). {provenance_note}"
            ),
        )
    return scalars


def read_image(raw: bytes, path: str = "<bytes>") -> Image:
    """Parse and decode a Triumph (or KTM) Keihin TuneECU ``.hex`` file."""
    c = parse_container(raw)
    if c.ident == EXCLUDED_IDENT_20256:
        raise ValueError(
            "20256Map (ident 0x02561954, typT=66, valid_mod=4) is excluded from this reader"
        )
    cs = verify_checksums(c)
    spec = EADDR_SPECS.get(c.eaddr_row) if c.eaddr_row is not None else None
    cal_base = spec[0] if spec is not None else None
    cal_end = spec[1] if spec is not None else None
    valid_mod = spec[2] if spec is not None else None
    bundled_verified = c.eaddr_row in BUNDLED_BINARY_VERIFIED_EADDR_ROWS

    tables: dict[str, Table] = {}
    scalars: dict[str, ScalarParam] = {}
    map_axis: list[int] = []
    irpm_axis: list[int] = []

    if (
        c.hdr_type == 103
        and c.eaddr_row is not None
        and c.eaddr_row in EDITABLE_EADDR_ROWS
        and cal_base is not None
        and c.eaddr_row in _EADDR_LAYOUTS
    ):
        (rel_map, rel_tps, rel_rpm, rel_irpm), table_specs = _EADDR_LAYOUTS[c.eaddr_row]
        map_off = cal_base + rel_map
        tps_off = cal_base + rel_tps
        rpm_off = cal_base + rel_rpm
        irpm_off = cal_base + rel_irpm
        map_axis = be16(c.memo, map_off, MPOS)
        throttle = be16(c.memo, tps_off, MPOS)
        rpm = be16(c.memo, rpm_off, FREV)
        irpm_axis = be16(c.memo, irpm_off, FREV)
        if throttle[0] != 0 or throttle[-1] != 1000 or throttle != sorted(throttle):
            raise ValueError(
                f"TPS axis at 0x{tps_off:05X} failed validation (expected 0..1000)"
            )
        if rpm != sorted(rpm) or not (5000 <= rpm[-1] <= 20000):
            raise ValueError(f"RPM axis at 0x{rpm_off:05X} failed validation")

        for (
            name,
            rel_off,
            signed,
            scale,
            unit,
            x_axis,
            y_axis,
            category,
            note,
        ) in table_specs:
            addr = cal_base + rel_off
            if c.file_offset_for(addr, TABLE_BYTES) is None:
                continue
            grid = _read_grid(c.memo, addr, signed=signed)
            display_label = (
                _ignition_display_label(name, c.eaddr_row)
                if name in IGNITION_SLOTS
                else name
            )
            tables[name] = Table(
                name=name,
                offset=addr,
                grid=grid,
                verified=bundled_verified,
                note=note,
                display_label=display_label,
                signed=signed,
                scale=scale,
                unit=unit,
                x_axis_name=x_axis,
                y_axis_name=y_axis,
                category=category,
                editable=cs.repair_supported,
            )
        scalars = _build_scalars(c, c.eaddr_row)
    else:
        # Read-only structural fallback for KTM or non-editable Triumph maps.
        tps_off = find_throttle_axis(c.memo)
        throttle = be16(c.memo, tps_off, MPOS)
        rpm_off, rpm = find_rpm_axis(c.memo, tps_off)
        for idx, name in enumerate(("F1", "F2", "F3")):
            addr = tps_off + OFF_FUEL + idx * OFF_FUEL_COPY
            if c.file_offset_for(addr, TABLE_BYTES) is None:
                break
            tables[name] = Table(
                name=name,
                offset=addr,
                grid=_read_grid(c.memo, addr, signed=False),
                verified=False,
                note="Read-only structural decode; editing is refused for this map family.",
                category="Fuel (TPS)",
                editable=False,
            )
        for idx, name in enumerate(IGNITION_SLOTS):
            addr = tps_off + OFF_IGNITION + idx * TABLE_BYTES
            if c.file_offset_for(addr, TABLE_BYTES) is None:
                break
            tables[name] = Table(
                name=name,
                offset=addr,
                grid=_read_grid(c.memo, addr, signed=True),
                verified=False,
                scale=0.1,
                unit="deg",
                note="Read-only structural decode; editing is refused for this map family.",
                category="Ignition",
                editable=False,
            )

    edit_supported = bool(cs.repair_supported and cs.ok)
    if not cs.repair_supported:
        edit_reason = cs.repair_blocked_reason
    elif not cs.ok:
        edit_reason = "source file fails checksum verification; verify/repair before editing"
    else:
        edit_reason = ""

    return Image(
        path=path,
        size=c.size,
        raw_sha256=c.raw_sha256,
        hdr_type=c.hdr_type,
        hdr_family=c.hdr_family,
        ident=c.ident,
        map_number=c.map_number,
        fw_number=c.fw_number,
        description=c.description,
        wheel_ref=c.wheel_ref,
        eaddr_row=c.eaddr_row,
        typ_t=c.typ_t,
        valid_mod=valid_mod,
        cal_base=cal_base,
        cal_end=cal_end,
        blocks=c.blocks,
        map_axis=map_axis,
        tps_axis=tps_off,
        rpm_axis=rpm_off,
        irpm_axis=irpm_axis,
        throttle=throttle,
        rpm=rpm,
        tables=tables,
        scalars=scalars,
        checksums=cs,
        edit_supported=edit_supported,
        edit_blocked_reason=edit_reason,
        bundled_binary_verified=bundled_verified,
        has_nonzero_trim_table=c.has_nonzero_trim_table,
    )


# --- offline editing ----------------------------------------------------


def _require_strict_int(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{label} must be an integer (got {type(value).__name__})")
    return value


def apply_edits(
    raw: bytes,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    allow_source_derived_scalars: bool = False,
) -> BuildResult:
    """Apply validated raw-integer table/scalar edits and rebuild checksums.

    Does not touch firmware bytes, axes, or any unedited calibration cell
    (including ``0x535B4``). An empty or no-op edit list returns bytes
    identical to ``raw``.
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

    c = parse_container(raw_bytes)
    img = read_image(raw_bytes)
    cs_before = img.checksums
    assert cs_before is not None
    if not cs_before.repair_supported:
        raise ValueError(f"edit refused: {cs_before.repair_blocked_reason}")
    if not cs_before.ok:
        raise ValueError(
            "edit refused: source file fails checksum verification; "
            "verify or repair it before applying edits"
        )
    assert c.eaddr_row is not None and c.typ_t is not None
    assert cs_before.cal_base is not None and cs_before.cal_end is not None
    cal_base = cs_before.cal_base
    cal_end = cs_before.cal_end

    checksum_byte_offsets: set[int] = set()
    for span_start, span_len in cs_before.plaintext_checksum_spans:
        checksum_byte_offsets.update(range(span_start, span_start + span_len))

    seen_targets: set[tuple[Any, ...]] = set()
    seen_ecu_bytes: set[int] = set()
    planned: list[tuple[EditChange, bool]] = []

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
            if not tbl.editable:
                raise ValueError(f"edits[{idx}] table {name!r} is not editable")
            row = _require_strict_int(item["row"], f"edits[{idx}].row")
            col = _require_strict_int(item["col"], f"edits[{idx}].col")
            new_raw = _require_strict_int(item["raw"], f"edits[{idx}].raw")
            if not (0 <= row < len(tbl.grid) and 0 <= col < len(tbl.grid[0])):
                raise ValueError(
                    f"edits[{idx}] coordinate ({row}, {col}) out of range for {name}"
                )
            lo, hi = (-32768, 32767) if tbl.signed else (0, 65535)
            if not (lo <= new_raw <= hi):
                raise ValueError(
                    f"edits[{idx}] raw value {new_raw} out of range [{lo}, {hi}] for {name}"
                )
            target: tuple[Any, ...] = ("table", name, row, col)
            if target in seen_targets:
                raise ValueError(f"edits[{idx}] duplicate target {name}[{row}][{col}]")
            seen_targets.add(target)
            ecu_off = tbl.offset + (row * len(tbl.grid[0]) + col) * 2
            old_raw = tbl.grid[row][col]
            signed = tbl.signed
        elif kind == "scalar":
            if set(item.keys()) != {"kind", "name", "raw"}:
                raise ValueError(
                    f"edits[{idx}] scalar edit must have exact keys kind, name, raw"
                )
            name = item["name"]
            if not isinstance(name, str) or name not in img.scalars:
                raise ValueError(f"edits[{idx}] unknown scalar {name!r}")
            sc = img.scalars[name]
            if not sc.verified_on_bundled_binary and not allow_source_derived_scalars:
                raise ValueError(
                    f"edits[{idx}] scalar {name!r} on eAddr row {c.eaddr_row} is "
                    "source-derived without a bundled binary; set "
                    "allow_source_derived_scalars=true after verifying on your file"
                )
            new_raw = _require_strict_int(item["raw"], f"edits[{idx}].raw")
            if not (0 <= new_raw <= 65535):
                raise ValueError(
                    f"edits[{idx}] raw value {new_raw} out of range [0, 65535] for {name}"
                )
            if name == "speedo_adjust" and new_raw == 0:
                raise ValueError(f"edits[{idx}] speedo_adjust raw must be >= 1")
            target = ("scalar", name)
            if target in seen_targets:
                raise ValueError(f"edits[{idx}] duplicate scalar target {name!r}")
            seen_targets.add(target)
            ecu_off = sc.offset
            old_raw = sc.raw
            row = None
            col = None
            signed = False
        else:
            raise ValueError(
                f"edits[{idx}] unsupported edit kind {kind!r}; expected 'table' or 'scalar'"
            )

        if not (cal_base <= ecu_off and ecu_off + 2 <= cal_end - 4):
            raise ValueError(
                f"edits[{idx}] address 0x{ecu_off:05X} falls outside editable calibration window"
            )
        f_off = c.file_offset_for(ecu_off, 2)
        if f_off is None:
            raise ValueError(
                f"edits[{idx}] address 0x{ecu_off:05X} is not covered by a container block"
            )
        if ecu_off in seen_ecu_bytes or (ecu_off + 1) in seen_ecu_bytes:
            raise ValueError(f"edits[{idx}] overlaps an earlier edit at 0x{ecu_off:05X}")
        if f_off in checksum_byte_offsets or (f_off + 1) in checksum_byte_offsets:
            raise ValueError(f"edits[{idx}] overlaps a checksum field")
        seen_ecu_bytes.update((ecu_off, ecu_off + 1))

        if new_raw != old_raw:
            planned.append(
                (
                    EditChange(
                        kind=kind,
                        name=name,
                        row=row,
                        col=col,
                        offset=ecu_off,
                        file_offset=f_off,
                        old_raw=old_raw,
                        new_raw=new_raw,
                    ),
                    signed,
                )
            )

    if not planned:
        return BuildResult(
            source_sha256=source_sha,
            output_sha256=source_sha,
            output_bytes=raw_bytes,
            map_number=c.map_number,
            ident=c.ident,
            eaddr_row=c.eaddr_row,
            typ_t=c.typ_t,
            changes=(),
            checksums_before=cs_before,
            checksums_after=cs_before,
            byte_identical_to_source=True,
            bundled_binary_verified=img.bundled_binary_verified,
        )

    memo = bytearray(c.memo)
    edited_file_bytes: set[int] = set()
    for ch, signed in planned:
        struct.pack_into(">h" if signed else ">H", memo, ch.offset, ch.new_raw)
        edited_file_bytes.update((ch.file_offset, ch.file_offset + 1))

    out_bytes = _assemble_and_repair(
        c,
        memo,
        cal_base=cal_base,
        cal_end=cal_end,
        split_mode=cs_before.trailer_split,
        valid_mod=cs_before.valid_mod or 0,
    )
    out_plain = decrypt(out_bytes)
    allowed = edited_file_bytes | checksum_byte_offsets
    unexpected = [
        i
        for i, (a, b) in enumerate(zip(c.plaintext, out_plain, strict=True))
        if a != b and i not in allowed
    ]
    if unexpected:
        raise ValueError(
            f"internal guard: unexpected plaintext byte change at 0x{unexpected[0]:X}"
        )
    cs_after = verify_checksums(out_bytes)
    if not cs_after.ok:
        raise ValueError("internal guard: edited container failed checksum verification")

    return BuildResult(
        source_sha256=source_sha,
        output_sha256=hashlib.sha256(out_bytes).hexdigest(),
        output_bytes=out_bytes,
        map_number=c.map_number,
        ident=c.ident,
        eaddr_row=c.eaddr_row,
        typ_t=c.typ_t,
        changes=tuple(ch for ch, _ in planned),
        checksums_before=cs_before,
        checksums_after=cs_after,
        byte_identical_to_source=False,
        bundled_binary_verified=img.bundled_binary_verified,
    )


# --- TunerPro 1.60 64 KiB calibration XDF export ------------------------


def _xdf_axis_xml(
    axis_id: str,
    rel_off: int,
    count: int,
    unit: str,
    equation: str,
    decimals: int,
    *,
    is_row: bool,
) -> str:
    dims = (
        f'mmedrowcount="{count}" mmedcolcount="1"'
        if is_row
        else f'mmedrowcount="1" mmedcolcount="{count}"'
    )
    return "\n".join(
        (
            f'    <XDFAXIS id="{axis_id}" uniqueid="0x0">',
            f'      <EMBEDDEDDATA mmedtypeflags="0x0" mmedaddress="0x{rel_off:X}" '
            f'mmedelementsizebits="16" {dims} mmedmajorstridebits="16" '
            'mmedminorstridebits="0" />',
            f"      <units>{_xml_escape(unit)}</units>",
            f"      <indexcount>{count}</indexcount>",
            f"      <decimalpl>{decimals}</decimalpl>",
            '      <embedinfo type="1" />',
            f'      <MATH equation="{_xml_escape(equation)}">',
            '        <VAR id="X" />',
            "      </MATH>",
            "    </XDFAXIS>",
        )
    )


def export_calibration_xdf(
    raw: bytes, *, title: str | None = None
) -> tuple[str, bytes]:
    """Export a 64 KiB calibration ``.bin`` and matching TunerPro 1.60 ``.xdf``.

    The exported ``.bin`` covers ``0x50000..0x60000`` with ``0xFF``-filled gaps
    (relative offset ``0x0000``). It is an offline inspection/definition pair;
    to rebuild a valid ``.hex`` container with updated checksums, apply edits
    through ``apply_edits()``.
    """
    c = parse_container(raw)
    img = read_image(raw)
    cs = img.checksums
    assert cs is not None
    if not cs.repair_supported or cs.cal_base is None or cs.cal_end is None:
        raise ValueError(
            f"XDF export refused: {cs.repair_blocked_reason or 'unsupported map'}"
        )
    cal_base = cs.cal_base
    cal_end = cs.cal_end
    cal_bytes = bytes(c.memo[cal_base:cal_end])

    hdr_title = title or (
        f"Triumph Keihin Map {c.map_number} (eAddr[{c.eaddr_row}], typT={c.typ_t})"
    )
    desc = (
        f"Generated offline from TuneECU .hex ident 0x{c.ident:08X} "
        f"(SHA-256 {c.raw_sha256[:16]}). Calibration window "
        f"0x{cal_base:05X}..0x{cal_end:05X} (0xFF-filled gaps). "
        f"Source: {UPSTREAM_SOURCE} ({UPSTREAM_LICENSE}). "
        "Offline only; hardware_tested=false."
    )

    assert c.eaddr_row is not None and c.eaddr_row in _EADDR_LAYOUTS
    (rel_map, rel_tps, rel_rpm, rel_irpm), _ = _EADDR_LAYOUTS[c.eaddr_row]
    axis_defs = {
        "MAP": (rel_map, MPOS, "hPa", "X", 0, False),
        "TPS": (rel_tps, MPOS, "%", "X/10", 1, False),
        "RPM": (rel_rpm, FREV, "RPM", "X", 0, True),
        "iRPM": (rel_irpm, FREV, "RPM", "X", 0, True),
    }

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
        f'desc="0x{cal_base:05X}..0x{cal_end:05X}" />',
        "  </XDFHEADER>",
    ]

    uid = 0x100
    for name, tbl in img.tables.items():
        uid += 1
        rel_off = tbl.offset - cal_base
        flags = "0x1" if tbl.signed else "0x0"
        if tbl.scale == 1.0:
            eq, dec = "X", 0
        elif tbl.scale == 0.1:
            eq, dec = "X/10", 1
        else:
            eq, dec = "X/100", 2
        x_spec = axis_defs[tbl.x_axis_name]
        y_spec = axis_defs[tbl.y_axis_name]
        label = (
            f"{name} - {tbl.display_label}"
            if tbl.display_label != name
            else name
        )
        lines.extend(
            (
                f'  <XDFTABLE uniqueid="0x{uid:X}" flags="0x0">',
                f"    <title>{_xml_escape(label)}</title>",
                f"    <description>{_xml_escape(tbl.note)}</description>",
                _xdf_axis_xml("x", *x_spec[:5], is_row=x_spec[5]),
                _xdf_axis_xml("y", *y_spec[:5], is_row=y_spec[5]),
                '    <XDFAXIS id="z">',
                f'      <EMBEDDEDDATA mmedtypeflags="{flags}" '
                f'mmedaddress="0x{rel_off:X}" mmedelementsizebits="16" '
                f'mmedrowcount="{FREV}" mmedcolcount="{MPOS}" '
                f'mmedmajorstridebits="{MPOS * 16}" mmedminorstridebits="0" />',
                f"      <units>{_xml_escape(tbl.unit)}</units>",
                f"      <decimalpl>{dec}</decimalpl>",
                '      <outputtype>1</outputtype>',
                f'      <MATH equation="{eq}">',
                '        <VAR id="X" />',
                "      </MATH>",
                "    </XDFAXIS>",
                "  </XDFTABLE>",
            )
        )

    for sc in img.scalars.values():
        uid += 1
        rel_off = sc.offset - cal_base
        if sc.name == "thermo_fan":
            eq, dec, unit = "X/10", 1, "degC"
        elif sc.name == "rev_limit":
            eq, dec, unit = "X", 0, "RPM"
        else:
            eq, dec, unit = "X", 0, "raw"
        lines.extend(
            (
                f'  <XDFCONSTANT uniqueid="0x{uid:X}">',
                f"    <title>{_xml_escape(sc.label)}</title>",
                f"    <description>{_xml_escape(sc.note)}</description>",
                f'    <EMBEDDEDDATA mmedtypeflags="0x0" mmedaddress="0x{rel_off:X}" '
                'mmedelementsizebits="16" />',
                f"    <units>{_xml_escape(unit)}</units>",
                f"    <decimalpl>{dec}</decimalpl>",
                f'    <MATH equation="{eq}">',
                '      <VAR id="X" />',
                "    </MATH>",
                "  </XDFCONSTANT>",
            )
        )

    lines.append("</XDFFORMAT>")
    return "\n".join(lines) + "\n", cal_bytes


# --- explicit non-claims ------------------------------------------------

NOT_CLAIMED: dict[str, str] = {
    "ECU physical acceptance / flashing": (
        "Offline only. No K-Line or CAN write transport is opened and no physical "
        "ECU has accepted a modified file (gob_hardware_tested=false)."
    ),
    "ValidMod != 0 maps": (
        "327 of 543 admitted hdr[0]=103 Triumph Keihin map IDs declare a non-zero "
        "ValidMod secondary checksum class (1, 3, 4, 5 indirect-pointer; 8..12 "
        "range-sum). Checksum verification and repair implement OpenShimFTDI@998e2f01 "
        "IMap.ValidMod + Tune.chkMap and are verified synthetically only — no real "
        "ValidMod != 0 binary is bundled in this repository (bundled_binary_verified=false)."
    ),
    "0x30000..0x40000 maps": (
        "51 of 543 admitted hdr[0]=103 Triumph Keihin map IDs (eAddr rows 16, "
        "35..38) use the 0x30000..0x40000 window. Verified synthetically only; "
        "no real 0x30000 binary is bundled (bundled_binary_verified=false)."
    ),
    "20256Map (typT=66)": (
        "ident 0x02561954 (eAddr[39], valid_mod=4) is excluded from decoding and editing."
    ),
    "31168Map / Sagem / Walbro": (
        "Only Keihin header types 103 (Triumph) and 97 (KTM) are parsed; Sagem "
        "(100, 109) and Walbro (104) containers are refused."
    ),
    "eAddr[29] (typT=62)": (
        "1 race-kit map ID with a shifted ignition layout is refused for editing."
    ),
    "KTM Keihin (hdr[0]=97)": (
        "Parsed structurally read-only where supported; refused for checksum repair "
        "and editing without a bundled real binary."
    ),
    "non-eAddr[25] scalar parameters": (
        "rev_limit, thermo_fan, and speedo_adjust are verified on real binaries for "
        "eAddr[25] (20207Map.hex, 20417Map.hex). On all other admitted eAddr rows "
        "(16..24, 26..28, 30, 32..39) their offsets are transcribed from "
        "OpenShimFTDI@998e2f01 Tune.cs without a bundled binary and require explicit "
        "opt-in (allow_source_derived_scalars=true). Scalar edits modify only the "
        "primary u16be word at eAddr[1]/eAddr[6]/eAddr[3], leaving trailing TuneECU "
        "ApplyParams companion words (8 words on 0x30000 / 10 on 0x50000 for "
        "rev_limit, 2 words for thermo_fan) untouched."
    ),
    "fuel table engineering unit": (
        "F1..F4 and L1..L4 are stored and displayed as unscaled unsigned u16be "
        "integers (TuneECU fString '0'); no ms/mg conversion factor is claimed. "
        "Note: F* maps to eAddr[15..18] and L* maps to eAddr[11..14] to preserve "
        "the repository's legacy OFF_FUEL/0x5590 naming convention (TuneECU's "
        "ISOMain displays eAddr[11..14] against the TPS axis and eAddr[15..18] "
        "against the MAP axis)."
    ),
    "untouched auxiliary tables": (
        "F-L switch, idle speed, second throttle, and device flags (including "
        "0x535B4) are not exposed for editing and are preserved verbatim."
    ),
    "embedded trim table (sTrim)": (
        "Non-zero trailing trim blocks (>=12,292 bytes) are not merged; editing "
        "and checksum repair are refused when present."
    ),
    "single bundled binary": (
        "Only 20207Map.hex (Daytona 675, eAddr[25], typT=40) is bundled in the "
        "repository for live checksum regression testing."
    ),
}


def format_report(img: Image) -> str:
    """Render a compact human-readable summary of a decoded image."""
    lines = [
        f"{img.path}  ({img.size} bytes, sha256 {img.raw_sha256[:16]})",
        f"  family={img.hdr_family} (hdr={img.hdr_type})  ident=0x{img.ident:08X}  "
        f"map={img.map_number}  fw={img.fw_number or '-'}",
        f"  eAddr={img.eaddr_row}  typT={img.typ_t}  valid_mod={img.valid_mod}  "
        f"edit_supported={img.edit_supported}",
        f"  description={img.description!r}",
    ]
    if img.checksums is not None:
        cs = img.checksums
        lines.append(
            f"  checksums: ok={cs.ok}  cal_footer={cs.footer_cal_ok}  "
            f"cal_header={cs.header_cal_ok}  fw={cs.fw_ok}  "
            f"trailer={cs.trailer_ok} ({cs.trailer_split})"
        )
    lines.append(
        f"  axes: TPS@0x{img.tps_axis:05X} ({img.throttle[0]}..{img.throttle[-1]})  "
        f"RPM@0x{img.rpm_axis:05X} ({img.rpm[0]}..{img.rpm[-1]})"
    )
    for name, tbl in img.tables.items():
        lo, hi = tbl.value_range
        lines.append(
            f"  {name:<4} ({tbl.display_label:<9}) @0x{tbl.offset:05X}  "
            f"{'i16' if tbl.signed else 'u16'}be  range={lo}..{hi}  "
            f"unit={tbl.unit}  editable={tbl.editable}"
        )
    for sc in img.scalars.values():
        lines.append(
            f"  {sc.name:<14} @0x{sc.offset:05X}  raw={sc.raw}  "
            f"val={sc.display_value} {sc.unit}  "
            f"bundled_verified={sc.verified_on_bundled_binary}"
        )
    lines.append("  hardware_tested=False  flash_ready=False")
    return "\n".join(lines)


if __name__ == "__main__":
    import sys

    for arg in sys.argv[1:]:
        with open(arg, "rb") as fh:
            data = fh.read()
        print(format_report(read_image(data, arg)))
