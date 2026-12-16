"""Sagem MC1000 / MC2000 (TuneECU .hex) offline codec, checksums, and editor.

Offline, stdlib-only module covering the TuneECU 2.5.x ``.hex`` container for
Sagem MC1000 / MC2000 ECUs (header type ``100`` / ``0x64``, 100 ``mType`` IDs
across 13 ``eAddr`` rows ``0..12`` and 12 ``eBloc`` layouts ``0..10, 12``, all
``valid_mod == 0``):

* **Triumph triples (61 IDs):** ``eAddr[0, 1, 4, 5]`` (``typT = 1, 2, 5, 6`` —
  T509/T595, Daytona 955i, Speed Triple 955i, Sprint ST/RS 955i, Tiger 885i/955i).
* **Triumph fours (8 IDs):** ``eAddr[2, 3, 6]`` (``typT = 3, 4, 7`` — TT600,
  Speed Four / Daytona 600).
* **Aprilia V-twins (19 IDs):** ``eAddr[7..11]`` (``typT = 8..12`` — ETV1000
  Caponord, RST1000 Futura).
* **Benelli triples (12 IDs):** ``eAddr[12]`` (``typT = 14`` — Tornado Tre 900).

Format & checksum summary
-------------------------
* Reuses the CBC-like XOR obfuscation (``decrypt`` / ``encrypt``) and dual
  ``u32le`` trailer-sum helper from
  :mod:`guzzionboard.xdfs.triumph.triumph_keihin` (without altering that
  module).
* Calibration window is ``0x08000..0x10000`` (32 KiB, ``eAddr[0] == 0x10008``).
  Unlike Keihin maps, Sagem 2D tables are stored **column-major** (``col``
  outer, ``row`` inner) and multi-byte words are **little-endian**.
* Each ``mType`` entry carries a 32-bit checksum seed ``p6`` stored in
  ``header[24:28]`` (little-endian, per ``IMap.identifyMap:175``):
  * ``seed_cal = p6 & 0xFFFF`` (``u16le(header[24:26])``) yields the BE16
    calibration complement checksum at ``header[14:16]``:
    ``(seed_cal - sum(bytes in 0x08000..0x0FFFF)) & 0xFFFF``
    (``IMap.encodeHex:294``).
  * ``seed_low = (p6 >> 16) & 0xFFFF`` (``u16le(header[26:28])``) yields the
    same value against all blocks ``< 0x10000`` (``IMap.MapChecksum:1810``),
    so the ``0x6000..0x7FFF`` low-firmware byte sum is cross-checked against
    ``(seed_low - seed_cal) & 0xFFFF``.
  * The 8-byte trailer stores dual ``u32le`` payload byte sums (``cal_end``
    split ``< 0x10000`` / ``>= 0x10000`` per ``IMap.encodeHex:278–289``, or
    ``cal_base`` split ``< 0x08000`` / ``>= 0x08000``).
* Exposes pure calibration maps only (``F`` or ``F1``/``F2``, ``I``,
  ``I_limit``, ``I_min``, ``I_idle``, ``I_idle_n``, ``AF1``, ``AF2``, ``idle``,
  ``warmup``) plus ``rev_limit`` (4-slot LE16 delta shift) and ``fan_temp``
  (2- or 3-byte Celsius delta shift). **No** O2-sensor / SAI device switches
  (``eAddr[33..34]``) are exposed for editing.

Provenance & evidence limits
----------------------------
* Clean-room transcription from ``AGroupOfBears/OpenShimFTDI`` commit
  ``998e2f01874f147b0829d4fdfb1481591c644255`` (``GPL-3.0``):
  ``reference/tuneecu-windows/2.5.8/TuneLibrary/Tune.cs``, ``ISOMain.cs``,
  ``ISORead.cs``, and ``Deps/TuneECU v2.5.5/.../IMap.cs``.
* **No real Sagem ``.hex`` binary is bundled or verified here**
  (``live_binary_verified = False``). Only the shared TuneECU XOR/CBC codec
  and ``b"nfo"`` framing were cross-checked on bundled Triumph ``20207Map.hex``.
  All 100 Sagem ``mType`` IDs are verified on synthetic round-trip fixtures.
* Offline only (``hardware_tested = False``); never opens any FTDI/serial/CAN
  transport and does not import K-Line flashing or Sagem security-key code.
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
HDR_TYPE_SAGEM = 100
LIVE_BINARY_VERIFIED = False

CAL_BASE = 0x08000
CAL_END = 0x10000
CAL_SIZE = CAL_END - CAL_BASE  # 0x8000 (32 KiB)
MPOS = 16  # TPS / Load column count
IREV = 16  # Ignition RPM row count

REV_LIMIT_MIN_RPM = 3000
REV_LIMIT_MAX_RPM = 16000
FAN_TEMP_MIN_C = 50
FAN_TEMP_MAX_C = 125

NOT_CLAIMED: tuple[str, ...] = (
    "No real Sagem MC1000/MC2000 TuneECU .hex binary is bundled in this repository; "
    "all 100 mType IDs are derived from OpenShimFTDI@998e2f01 source and verified on "
    "synthetic round-trip fixtures only.",
    "Triumph Keihin (hdr[0]=103) is handled by triumph-hex; KTM Keihin (hdr[0]=97) "
    "is handled by ktm-hex.",
    "Walbro (hdr[0]=104) and hdr[0]=109 containers are refused.",
    "Emissions/device switches (eAddr[33..34]: O2 sensor, SAI) and speedometer/idle "
    "trim scalars (eAddr[3], eAddr[7]) are not exposed for editing.",
    "Non-zero embedded trim suffixes (>= 12,292 bytes) are refused so TuneECU trim "
    "tables are never silently dropped.",
    "Header date bytes header[8:11] and header[16:19] are preserved verbatim rather "
    "than reset to 0xD0D0D0; only header[14:16] and the 8-byte trailer are updated.",
    "No hardware flashing, K-Line transport, or Sagem seed/key code is provided "
    "(hardware_tested=False).",
)

# --- upstream tables (OpenShimFTDI@998e2f01 Tune258.cs & IMap.cs) -------

# (eaddr_row, ebloc_row, typ_t, p6_seed) -> tuple of ident (u32be(header[20:24]))
_SAGEM_MTYPE_GROUPS: dict[tuple[int, int, int, int], tuple[int, ...]] = {
    (0, 0, 1, 0xB81FD745): (
        0x985248CF, 0x985348CF, 0x985448CF, 0x985548CF, 0x985648CF, 0x985748CF,
        0x985848CF, 0x985948CF, 0x986048CF, 0x986148CF, 0x986248CF, 0x986348CF,
    ),
    (1, 1, 2, 0xE68DAF63): (
        0x9888087D, 0x9889087D, 0x9890087D, 0x9891087D, 0x9892087D, 0x9893087D,
        0x9894087D, 0x9895087D, 0x9896087D, 0x9897087D, 0x9898087D, 0x9899087D,
    ),
    (2, 2, 3, 0x0939C649): (0x0088BB00, 0x0089BB00),
    (3, 3, 4, 0x9BA4659D): (0x0090C385, 0x0091C385),
    (4, 4, 5, 0x1D11BF53): (
        0x007140C9, 0x007240C9, 0x007340C9, 0x007540C9, 0x007640C9, 0x007740C9,
        0x007840C9, 0x012040C9, 0x012140C9, 0x012440C9, 0x012540C9, 0x012640C9,
        0x015040C9, 0x017240C9, 0x017340C9, 0x017440C9, 0x017540C9, 0x017640C9,
        0x017740C9,
    ),
    (5, 5, 6, 0xF442748D): (
        0x0084BB5A, 0x0093C185, 0x0152C185, 0x0153C185, 0x0154C185, 0x0155C185,
        0x0156C185, 0x0157C185, 0x0158C185, 0x0159C185, 0x0168C185, 0x0169C185,
        0x0170C185, 0x0171C185, 0x0178C185, 0x0179C185, 0x0180C185, 0x0181C185,
    ),
    (6, 6, 7, 0x97DE5EA1): (0x0164E211, 0x0165E211, 0x0166E211, 0x0167E211),
    (7, 7, 8, 0x096B748D): (0x0203B882, 0x0412B882),
    (8, 7, 9, 0x096B748D): (0x0317B882, 0x0329B882),
    (9, 8, 10, 0xE1E1748D): (0x0329B590,),
    (10, 9, 11, 0x2F1D748D): (0x01087AB7, 0x01097AB7, 0x11237AB7),
    (10, 10, 11, 0x9639748D): (
        0x01088FA2, 0x01098FA2, 0x01158FA2, 0x04288FA2, 0x04298FA2, 0x11238FA2,
        0x09188FA2,
    ),
    (11, 8, 12, 0xE1E1748D): (0x0806B590, 0x0918B590, 0x0412B590, 0x0714B590),
    (12, 12, 14, 0xA5BB5EA1): (
        0x60072FA3, 0x60112FA3, 0x60122FA3, 0x60152FA3, 0x60162FA3, 0x60202FA3,
        0x60272FA3, 0x60302FA3, 0x60332FA3, 0x60342FA3, 0x61032FA3, 0x61052FA3,
    ),
}

# ident -> (eaddr_row, ebloc_row, typ_t, p6_seed)
SAGEM_MTYPE: dict[int, tuple[int, int, int, int]] = {
    ident: meta
    for meta, idents in _SAGEM_MTYPE_GROUPS.items()
    for ident in idents
}

SAGEM_EBLOC: dict[int, tuple[tuple[int, int], ...]] = {
    0: ((0x6000, 0x217), (0x6218, 0x6F2), (0x8000, 0x22BA), (0x10002, 0xA7F0)),
    1: ((0x6000, 0xA22), (0x8000, 0x2C9C), (0x10002, 0xBFE6), (0x1C000, 0x30C)),
    2: ((0x6000, 0x120), (0x6124, 0x762), (0x6888, 0x200), (0x8000, 0x2F76), (0x10040, 0xD450)),
    3: ((0x6000, 0x120), (0x6124, 0x762), (0x6888, 0x200), (0x8000, 0x3C24), (0x10040, 0xDE10)),
    4: ((0x6000, 0xA8E), (0x8000, 0x2C6C), (0x10040, 0xCC6C)),
    5: ((0x6000, 0xAEC), (0x8000, 0x3D32), (0x10040, 0xE158)),
    6: ((0x6000, 0xABA), (0x8000, 0x3F1E), (0x10040, 0xE1C6)),
    7: ((0x6000, 0xABC), (0x8000, 0x3A6A), (0x10040, 0xE54A)),
    8: ((0x6000, 0xABC), (0x8000, 0x3A6E), (0x10040, 0xE5AE)),
    9: ((0x6000, 0xABC), (0x8000, 0x3AB4), (0x10040, 0xEAB4)),
    10: ((0x6000, 0xABC), (0x8000, 0x3D32), (0x10040, 0xEACA)),
    12: ((0x6000, 0xAEC), (0x8000, 0x3F1E), (0x10040, 0xE19E)),
}

# Tune.sagemID (103 pairs): header[11..13] 24-bit raw ID -> hex display map number
SAGEM_ID_MAP: dict[int, int] = {
    0x300008: 0x9852, 0x300009: 0x9853, 0x300010: 0x9854, 0x300011: 0x9855, 0x300012: 0x9856,
    0x300013: 0x9857, 0x300014: 0x9858, 0x300015: 0x9859, 0x300016: 0x9860, 0x300017: 0x9861,
    0x300018: 0x9862, 0x300019: 0x9863, 0x300056: 0x9888, 0x300057: 0x9889, 0x300058: 0x9890,
    0x300059: 0x9891, 0x300060: 0x9892, 0x300061: 0x9893, 0x300142: 0x9894, 0x300143: 0x9895,
    0x300144: 0x9896, 0x300145: 0x9897, 0x300146: 0x9898, 0x300147: 0x9899, 0x310109: 0x10071,
    0x310110: 0x10072, 0x310111: 0x10073, 0x310112: 0x10074, 0x310113: 0x10075, 0x310114: 0x10076,
    0x310115: 0x10077, 0x310116: 0x10078, 0x310117: 0x10079, 0x310118: 0x10080, 0x310119: 0x10081,
    0x310120: 0x10082, 0x310121: 0x10083, 0x310122: 0x10084, 0x310123: 0x10085, 0x310124: 0x10086,
    0x310125: 0x10087, 0x310131: 0x10094, 0x310132: 0x10095, 0x310133: 0x10096, 0x310159: 0x10117,
    0x310160: 0x10118, 0x310161: 0x10119, 0x310162: 0x10120, 0x310163: 0x10121, 0x310166: 0x10124,
    0x310167: 0x10125, 0x310168: 0x10126, 0x310169: 0x10127, 0x310170: 0x10128, 0x310171: 0x10129,
    0x310152: 0x10130, 0x310153: 0x10131, 0x310250: 0x10150, 0x310252: 0x10152, 0x310253: 0x10153,
    0x310254: 0x10154, 0x310255: 0x10155, 0x310256: 0x10156, 0x310257: 0x10157, 0x310258: 0x10158,
    0x310259: 0x10159, 0x310260: 0x10160, 0x310261: 0x10161, 0x310262: 0x10162, 0x310263: 0x10163,
    0x310264: 0x10168, 0x310265: 0x10169, 0x310266: 0x10170, 0x310267: 0x10171, 0x310268: 0x10172,
    0x310269: 0x10173, 0x310270: 0x10174, 0x310271: 0x10175, 0x310272: 0x10176, 0x310273: 0x10177,
    0x310274: 0x10178, 0x310275: 0x10179, 0x310276: 0x10180, 0x310277: 0x10181, 0x410126: 0x10088,
    0x410127: 0x10089, 0x410128: 0x10090, 0x410129: 0x10091, 0x410166: 0x10164, 0x410167: 0x10166,
    0x410168: 0x10167, 0x410169: 0x10165, 0x020612: 0x6007, 0x021105: 0x6011, 0x021113: 0x6012,
    0x191202: 0x6016, 0x030201: 0x6020, 0x120603: 0x6027, 0x030912: 0x6030, 0x110903: 0x6033,
    0x170204: 0x6034, 0x201103: 0x6103, 0x130104: 0x6105,
}

# Fixed axes from IMap.cs (sLoad, sThrottle, sTemp)
S_LOAD: tuple[tuple[int, ...], ...] = (
    (0, 9, 12, 15, 18, 22, 27, 32, 41, 49, 58, 66, 76, 87, 97, 100),
    (0, 10, 19, 22, 29, 33, 37, 42, 49, 55, 62, 71, 80, 91, 98, 100),
    (0, 18, 20, 22, 24, 27, 30, 33, 37, 41, 44, 48, 55, 60, 67, 80),
)

S_THROTTLE: tuple[tuple[int, ...], ...] = (
    (0, 10, 20, 30, 40, 50, 60, 90, 130, 160, 190, 230, 290, 430, 720, 1000),
    (0, 10, 30, 50, 60, 70, 100, 140, 210, 280, 390, 480, 560, 700, 830, 1000),
    (0, 10, 20, 40, 50, 70, 90, 120, 140, 180, 220, 270, 370, 500, 750, 1000),
    (0, 10, 20, 40, 50, 70, 90, 120, 140, 180, 220, 270, 370, 500, 750, 1000),
    (0, 10, 30, 50, 60, 70, 100, 130, 190, 250, 360, 440, 520, 640, 770, 1000),
    (0, 10, 30, 40, 50, 60, 70, 90, 120, 180, 230, 340, 410, 600, 700, 1000),
    (0, 10, 20, 40, 50, 70, 90, 120, 140, 180, 220, 270, 370, 500, 750, 1000),
    (0, 10, 20, 40, 60, 100, 160, 220, 290, 390, 490, 620, 730, 820, 920, 1000),
    (0, 10, 30, 50, 60, 70, 100, 130, 210, 280, 400, 490, 570, 710, 840, 1000),
    (0, 10, 30, 50, 60, 70, 100, 130, 210, 280, 400, 490, 570, 710, 840, 1000),
    (0, 10, 30, 50, 60, 70, 100, 130, 210, 280, 400, 490, 570, 710, 840, 1000),
    (0, 10, 20, 40, 60, 100, 160, 220, 290, 390, 490, 620, 730, 820, 920, 1000),
    (0, 40, 70, 100, 110, 120, 150, 190, 240, 310, 390, 470, 530, 630, 770, 1000),
)

S_TEMP: tuple[int, ...] = (
    -10, -4, 4, 14, 24, 34, 44, 54, 64, 74, 84, 90, 94, 99, 109, 130
)


@dataclass(frozen=True)
class TableSpec:
    name: str
    label: str
    addr: int  # absolute ECU address (0x08000..0x0FFFF)
    rows: int
    cols: int
    x_axis: str
    y_axis: str | None
    unit: str
    equation: str
    decimals: int
    elem_bytes: int = 2
    signed: bool = False
    column_major: bool = False


@dataclass(frozen=True)
class LayoutSpec:
    eaddr_row: int
    typ_t: int
    make: str
    family: str
    frev: int
    rpm_addr: int
    rpm_div: int
    irpm_addr: int
    rev_addr: int
    fan_addr: int
    rpm_cap_hint: int  # eAddr[2] (0 if dynamic)
    tables: tuple[TableSpec, ...]


def _is_triple_ign(typ_t: int) -> bool:
    return (typ_t < 7 and typ_t not in (3, 4)) or typ_t == 14


def _make_tables(
    typ_t: int,
    frev: int,
    *,
    f1: int = 0,
    f2: int = 0,
    ign: int = 0,
    i_lim: int = 0,
    i_min: int = 0,
    i_idle: int = 0,
    i_idle_n: int = 0,
    af1: int = 0,
    af2: int = 0,
    idle: int = 0,
    warmup: int = 0,
) -> tuple[TableSpec, ...]:
    out: list[TableSpec] = []
    f_eq = "(X-20000)/10" if typ_t > 1 else "X/10"
    if f1:
        out.append(TableSpec("F1", "Fuel Cyl 1 (F1)", f1, frev, MPOS, "TPS", "RPM", "ms/10", f_eq, 1, 2, False, True))
        out.append(TableSpec("F2", "Fuel Cyl 2 (F2)", f2, frev, MPOS, "TPS", "RPM", "ms/10", f_eq, 1, 2, False, True))
    else:
        out.append(TableSpec("F", "Fuel (F)", f2, frev, MPOS, "TPS", "RPM", "ms/10", f_eq, 1, 2, False, True))

    ign_eq = "(X-32)*0.9375" if _is_triple_ign(typ_t) else "(X-48)*0.625"
    out.append(TableSpec("I", "Ignition (I)", ign, IREV, MPOS, "Load", "iRPM", "deg", ign_eq, 2, 1, False, True))
    if i_lim:
        out.append(TableSpec("I_limit", "Ignition Limit (I Limit)", i_lim, IREV, MPOS, "Load", "iRPM", "deg", ign_eq, 2, 1, False, True))
    if i_min:
        out.append(TableSpec("I_min", "Ignition Min (I Min)", i_min, IREV, MPOS, "Load", "iRPM", "deg", ign_eq, 2, 1, False, True))
    if i_idle:
        out.append(TableSpec("I_idle", "Ignition Idle (I Idle)", i_idle, 1, IREV, "Temp", None, "deg", ign_eq, 2, 1, False, False))
    if i_idle_n:
        out.append(TableSpec("I_idle_n", "Ignition Idle Neutral", i_idle_n, 1, IREV, "Temp", None, "deg", ign_eq, 2, 1, False, False))
    if af1:
        out.append(TableSpec("AF1", "Air/Fuel 1 (AF/1)", af1, IREV, MPOS, "Load", "iRPM", "AFR", "X*0.05", 2, 2, True, True))
    if af2:
        out.append(TableSpec("AF2", "Air/Fuel 2 (AF/2)", af2, 1, IREV, "iRPM", None, "AFR", "X*0.05", 2, 2, True, False))
    if idle:
        out.append(TableSpec("idle", "Idle Target (RPM)", idle, 1, IREV, "Temp", None, "RPM", "X", 0, 2, True, False))
    if warmup:
        out.append(TableSpec("warmup", "Warmup Enrichment", warmup, 1, IREV, "Temp", None, "raw", "X*0.05", 2, 2, True, False))
    return tuple(out)


LAYOUTS: dict[int, LayoutSpec] = {
    0: LayoutSpec(0, 1, "Triumph", "Triumph Sagem MC1000/MC2000 Triple (T509/T595, eAddr[0])", 16, 0xA04E, 4, 0xA04E, 0x8BE6, 0x9685, 0,
                  _make_tables(1, 16, f2=0x88A6, ign=0x9AF6, i_lim=0x9688, i_idle=0x98BC, i_idle_n=0x98CC, af1=0x8546, af2=0x8306, idle=0x981A, warmup=0x8BBE)),
    1: LayoutSpec(1, 2, "Triumph", "Triumph Sagem MC1000/MC2000 Triple (eAddr[1])", 24, 0x900C, 1, 0xA9CE, 0x948A, 0x9FDD, 0,
                  _make_tables(2, 24, f2=0x8D0C, ign=0xA450, i_lim=0x9FE0, af1=0x905C, af2=0x903C, idle=0xA174, warmup=0x9462)),
    2: LayoutSpec(2, 3, "Triumph", "Triumph Sagem MC1000 Four (TT600 early, eAddr[2])", 24, 0x93C8, 1, 0x941E, 0x9504, 0xA05D, 0x35E8,
                  _make_tables(3, 24, f2=0x85A8, ign=0xA4D2, i_idle=0xA0E2, i_idle_n=0xA0D2, af1=0x8388, af2=0x93A8, idle=0xA4B2, warmup=0x94DE)),
    3: LayoutSpec(3, 4, "Triumph", "Triumph Sagem MC1000 Four (TT600 late, eAddr[3])", 24, 0x9ABE, 1, 0xB9C4, 0xA1B2, 0xAD0B, 0x35E8,
                  _make_tables(4, 24, f2=0x86BE, ign=0xB180, i_lim=0xADA0, i_idle=0xAD90, i_idle_n=0xAD80, af1=0x827C, af2=0x867C, idle=0xB160, warmup=0xA18C)),
    4: LayoutSpec(4, 5, "Triumph", "Triumph Sagem MC1000 Triple (955i, eAddr[4])", 24, 0x93C8, 1, 0xAA10, 0x9504, 0xA05D, 0,
                  _make_tables(5, 24, f2=0x84A8, ign=0xA4D2, i_lim=0xA192, af1=0x8288, af2=0x8488, idle=0xA0F2, warmup=0x94DE)),
    5: LayoutSpec(5, 6, "Triumph", "Triumph Sagem MC1000 Triple (955i O2, eAddr[5])", 24, 0x9ACA, 1, 0xBAD2, 0x9F5E, 0xAAB7, 0,
                  _make_tables(6, 24, f2=0x86CA, ign=0xB362, i_lim=0xAB82, i_min=0xAC82, af1=0x8286, af2=0x8686, idle=0xAF22, warmup=0xB93E)),
    6: LayoutSpec(6, 7, "Triumph", "Triumph Sagem MC1000 Four (Speed Four, eAddr[6])", 24, 0x9ACA, 1, 0xBCB8, 0xA13E, 0xAC97, 0x35E8,
                  _make_tables(7, 24, f2=0x86CA, ign=0xB542, i_lim=0xAD62, i_idle=0xAD0A, af1=0x8286, af2=0x8686, idle=0xB102, warmup=0xBB1E)),
    7: LayoutSpec(7, 8, "Aprilia", "Aprilia Sagem MC1000 (ETV1000/RST1000, eAddr[7])", 24, 0x94EE, 1, 0xB806, 0x9FF8, 0xAB51, 0,
                  _make_tables(8, 24, f1=0x80EE, f2=0x83EE, ign=0xAFC6, i_lim=0xABE6, af1=0x98C4, idle=0xAFA6, warmup=0x9FD2)),
    8: LayoutSpec(8, 9, "Aprilia", "Aprilia Sagem MC1000 (ETV1000/RST1000, eAddr[8])", 24, 0x94EE, 1, 0xB806, 0x9FF8, 0xAB51, 0,
                  _make_tables(9, 24, f1=0x80EE, f2=0x83EE, ign=0xAFC6, i_lim=0xACE6, af1=0x98C4, idle=0xAFA6, warmup=0x9FD2)),
    9: LayoutSpec(9, 10, "Aprilia", "Aprilia Sagem MC1000 (ETV1000/RST1000, eAddr[9])", 24, 0x94EE, 1, 0xB808, 0x9FF8, 0xAB51, 0,
                  _make_tables(10, 24, f1=0x80EE, f2=0x83EE, ign=0xAFC6, i_lim=0xACE6, af1=0x98C4, idle=0xAFA6, warmup=0x9FD2)),
    10: LayoutSpec(10, 11, "Aprilia", "Aprilia Sagem MC1000 (ETV1000/RST1000, eAddr[10])", 24, 0x94EE, 1, 0xB84E, 0x9FF8, 0xAB51, 0,
                   _make_tables(11, 24, f1=0x80EE, f2=0x83EE, ign=0xAFC6, i_lim=0xACE6, af1=0x98C4, idle=0xAFA6, warmup=0x9FD2)),
    11: LayoutSpec(11, 12, "Aprilia", "Aprilia Sagem MC1000 (ETV1000/RST1000, eAddr[11])", 24, 0x94EE, 1, 0xB808, 0x9FF8, 0xAB51, 0,
                   _make_tables(12, 24, f1=0x80EE, f2=0x83EE, ign=0xAFC6, i_lim=0xABE6, af1=0x98C4, idle=0xAFA6, warmup=0x9FD2)),
    12: LayoutSpec(12, 14, "Benelli", "Benelli Sagem MC1000 (Tornado Tre 900, eAddr[12])", 24, 0x9ACA, 1, 0xBAD4, 0x9F5E, 0xAAB7, 0x30D4,
                   _make_tables(14, 24, f2=0x86CA, ign=0xB362, i_lim=0xAB82, i_min=0xAC82, af1=0x8286, af2=0x8686, idle=0xAF22, warmup=0xB93E)),
}


def _load_axis(eaddr_row: int) -> tuple[int, ...]:
    if eaddr_row == 12:
        return S_LOAD[2]
    if eaddr_row in (2, 3, 6):
        return S_LOAD[1]
    return S_LOAD[0]


def _rev_slot_offsets(rev_addr: int, typ_t: int) -> tuple[int, int, int, int]:
    stride = 2 if typ_t < 3 else 1
    return tuple(rev_addr + (stride - 1) * 4 - i * stride * 2 for i in range(4))  # type: ignore[return-value]


def _fan_slot_offsets(fan_addr: int, typ_t: int) -> tuple[int, ...]:
    if typ_t >= 8:
        return (fan_addr, fan_addr - 1, fan_addr + 1)
    return (fan_addr, fan_addr - 1)


def _fan_raw_to_c(raw: int, typ_t: int) -> int:
    if typ_t < 2:
        return int(round((raw - 55) * 0.7))
    return int(round((raw - 50) * 0.8))


def _fan_c_to_raw(temp_c: int, typ_t: int) -> int:
    if typ_t < 2:
        return int(round(temp_c / 0.7 + 55.0))
    return int(round(temp_c / 0.8 + 50.0))


def _is_sagem_candidate(raw: bytes | bytearray | memoryview) -> bool:
    if len(raw) < tk.HEADER_SIZE + 6:
        return False
    magic = int.from_bytes(raw[:4], "little")
    return (magic & 0xFFFFFFF0) == tk.BLOCK_MAGIC and raw[0] == HDR_TYPE_SAGEM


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
    map_number: str
    memo: bytes

    def file_offset_for(self, ecu_addr: int, length: int = 1) -> int | None:
        end = ecu_addr + length
        for addr, blen, f_off in self.block_file_offsets:
            if addr <= ecu_addr and end <= addr + blen:
                return f_off + (ecu_addr - addr)
        return None


def parse_container(raw: bytes) -> Container:
    """Decrypt, validate framing, and scatter a Sagem TuneECU ``.hex`` container."""
    tk._check_buffer_bounds(raw, min_len=tk.HEADER_SIZE + 6)
    raw_bytes = bytes(raw)
    img = tk.decrypt(raw_bytes)
    magic = struct.unpack_from("<I", img, 0)[0]
    if (magic & 0xFFFFFFF0) != tk.BLOCK_MAGIC:
        raise ValueError(f"not a TuneECU .hex container (decoded magic 0x{magic:08X})")
    hdr_type = img[0]
    if hdr_type != HDR_TYPE_SAGEM:
        raise ValueError(
            f"expected Sagem TuneECU header type {HDR_TYPE_SAGEM}, got {hdr_type}"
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
    meta = SAGEM_MTYPE.get(ident)
    typ_t = meta[2] if meta is not None else -1
    raw24 = (header[11] << 16) | (header[12] << 8) | header[13]
    if 8 <= typ_t <= 12:
        map_number = f"{raw24:06x}"
    else:
        mapped = SAGEM_ID_MAP.get(raw24, 0)
        if mapped:
            map_number = f"{mapped:x}"
        else:
            map_number = f"{(header[19] << 16) | (header[20] << 8) | header[21]:x}"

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
        map_number=map_number,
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
    map_number: str
    eaddr_row: int | None
    ebloc_row: int | None
    typ_t: int | None
    make: str | None
    family: str | None
    p6_expected: int | None
    header_seed_stored: int | None
    header_seed_ok: bool | None
    fw_lo_sum16: int | None
    fw_lo_expected16: int | None
    fw_lo_ok: bool | None
    cal_sum32: int | None
    cal_computed: int | None
    header_cal_stored: int | None
    header_cal_ok: bool | None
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
            "map_number": self.map_number,
            "eaddr_row": self.eaddr_row,
            "ebloc_row": self.ebloc_row,
            "typ_t": self.typ_t,
            "make": self.make,
            "family": self.family,
            "valid_mod": self.valid_mod,
            "live_binary_verified": self.live_binary_verified,
            "cal_region": f"0x{CAL_BASE:05X}..0x{CAL_END:05X}",
            "p6_expected": f"0x{self.p6_expected:08X}" if self.p6_expected is not None else None,
            "header_seed_stored": (
                f"0x{self.header_seed_stored:08X}" if self.header_seed_stored is not None else None
            ),
            "header_seed_ok": self.header_seed_ok,
            "fw_lo_sum16": f"0x{self.fw_lo_sum16:04X}" if self.fw_lo_sum16 is not None else None,
            "fw_lo_expected16": (
                f"0x{self.fw_lo_expected16:04X}" if self.fw_lo_expected16 is not None else None
            ),
            "fw_lo_ok": self.fw_lo_ok,
            "cal_sum32": f"0x{self.cal_sum32:08X}" if self.cal_sum32 is not None else None,
            "cal_computed": f"0x{self.cal_computed:04X}" if self.cal_computed is not None else None,
            "header_cal_stored": (
                f"0x{self.header_cal_stored:04X}" if self.header_cal_stored is not None else None
            ),
            "header_cal_ok": self.header_cal_ok,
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


def _block_byte_sums(
    memo: bytes | bytearray, blocks: tuple[tuple[int, int], ...]
) -> tuple[int, int, int]:
    fw_lo = 0
    cal = 0
    fw_hi = 0
    for addr, length in blocks:
        s = sum(memo[addr : addr + length])
        if addr < CAL_BASE:
            fw_lo += s
        elif addr < CAL_END:
            cal += s
        else:
            fw_hi += s
    return fw_lo, cal, fw_hi


def verify_checksums(raw_or_container: bytes | Container) -> ChecksumReport:
    """Verify seed word, low-firmware byte sum, header[14:16], and trailer sums."""
    c = (
        raw_or_container
        if isinstance(raw_or_container, Container)
        else parse_container(bytes(raw_or_container))
    )
    meta = SAGEM_MTYPE.get(c.ident)
    eaddr_row = meta[0] if meta is not None else None
    ebloc_row = meta[1] if meta is not None else None
    typ_t = meta[2] if meta is not None else None
    p6_expected = meta[3] if meta is not None else None
    layout = LAYOUTS.get(eaddr_row) if eaddr_row is not None else None
    expected_blocks = SAGEM_EBLOC.get(ebloc_row) if ebloc_row is not None else None

    header_seed_stored = struct.unpack_from("<I", c.header, 24)[0]
    header_cal_stored = struct.unpack_from(">H", c.header, 14)[0]

    header_seed_ok: bool | None = None
    fw_lo_sum16: int | None = None
    fw_lo_expected16: int | None = None
    fw_lo_ok: bool | None = None
    cal_sum32: int | None = None
    cal_computed: int | None = None
    header_cal_ok: bool | None = None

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

    if p6_expected is not None:
        seed_cal = p6_expected & 0xFFFF
        seed_low = (p6_expected >> 16) & 0xFFFF
        header_seed_ok = header_seed_stored == p6_expected
        fw_lo, cal, _fw_hi = _block_byte_sums(c.memo, c.blocks)
        fw_lo_sum16 = fw_lo & 0xFFFF
        fw_lo_expected16 = (seed_low - seed_cal) & 0xFFFF
        fw_lo_ok = fw_lo_sum16 == fw_lo_expected16
        cal_sum32 = cal & 0xFFFFFFFF
        cal_computed = (seed_cal - cal) & 0xFFFF
        header_cal_ok = header_cal_stored == cal_computed

    reason = ""
    if meta is None or layout is None or expected_blocks is None:
        reason = f"unknown Sagem map identifier 0x{c.ident:08X}"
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
    elif header_seed_ok is False:
        reason = (
            f"header[24:28] seed 0x{header_seed_stored:08X} does not match "
            f"expected mType seed 0x{p6_expected:08X}"
        )

    repair_supported = reason == ""
    spans: tuple[tuple[int, int], ...] = (
        ((14, 2), (c.trailer_offset, 8))
        if repair_supported and c.trailer_offset is not None
        else ()
    )
    ok = bool(
        repair_supported
        and header_seed_ok is True
        and fw_lo_ok is True
        and header_cal_ok is True
        and trailer_ok is True
    )
    return ChecksumReport(
        ok=ok,
        repair_supported=repair_supported,
        repair_blocked_reason=reason,
        hdr_type=c.hdr_type,
        ident=c.ident,
        map_number=c.map_number,
        eaddr_row=eaddr_row,
        ebloc_row=ebloc_row,
        typ_t=typ_t,
        make=layout.make if layout is not None else None,
        family=layout.family if layout is not None else None,
        p6_expected=p6_expected,
        header_seed_stored=header_seed_stored,
        header_seed_ok=header_seed_ok,
        fw_lo_sum16=fw_lo_sum16,
        fw_lo_expected16=fw_lo_expected16,
        fw_lo_ok=fw_lo_ok,
        cal_sum32=cal_sum32,
        cal_computed=cal_computed,
        header_cal_stored=header_cal_stored,
        header_cal_ok=header_cal_ok,
        trailer_split=trailer_split,
        trailer_stored=c.trailer_sums,
        trailer_expected_cal_base=exp_base,
        trailer_expected_cal_end=exp_end,
        trailer_ok=trailer_ok,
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
    c: Container, memo: bytearray, *, p6_seed: int, split_mode: str
) -> bytes:
    _fw_lo, cal, _fw_hi = _block_byte_sums(memo, c.blocks)
    seed_cal = p6_seed & 0xFFFF
    new_cal_cs = (seed_cal - cal) & 0xFFFF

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

    exp_base, exp_end = tk._trailer_sums_for_memo(memo, c.blocks, CAL_BASE, CAL_END)
    sums = exp_base if split_mode == "cal_base" else exp_end
    parts.append(struct.pack("<II", sums[0], sums[1]))
    parts.append(c.trailing_suffix)

    plain = b"".join(parts)
    if len(plain) != len(c.plaintext):
        raise ValueError("internal length mismatch during Sagem container reassembly")
    return tk.encrypt(plain)


def repair_checksums(raw: bytes, *, split_mode: str | None = None) -> bytes:
    """Recompute ``header[14:16]`` and dual ``u32le`` trailer byte sums."""
    raw_bytes = bytes(raw)
    c = parse_container(raw_bytes)
    rep = verify_checksums(c)
    if not rep.repair_supported or rep.p6_expected is None:
        raise ValueError(f"repair refused: {rep.repair_blocked_reason}")
    if rep.fw_lo_ok is False:
        raise ValueError(
            "repair refused: low-firmware (0x6000..0x7FFF) byte sum mismatch "
            f"(got 0x{rep.fw_lo_sum16:04X}, expected 0x{rep.fw_lo_expected16:04X})"
            if rep.fw_lo_sum16 is not None and rep.fw_lo_expected16 is not None
            else "repair refused: low-firmware byte sum mismatch"
        )
    if rep.ok and (split_mode is None or split_mode == rep.trailer_split):
        return raw_bytes
    mode = _choose_split_mode(rep, split_mode)
    return _assemble_and_repair(
        c, bytearray(c.memo), p6_seed=rep.p6_expected, split_mode=mode
    )


def checksum_record(img: bytes | bytearray | memoryview) -> list[dict[str, Any]]:
    """Registry adapter for :mod:`guzzionboard.ecu_image_checksums`."""
    if not _is_sagem_candidate(img):
        return []
    try:
        rep = verify_checksums(bytes(img))
    except ValueError:
        return []
    rec = rep.as_dict()
    rec["checksum_offset"] = 14
    return [rec]


def repair_checksum_safe(img: bytes | bytearray | memoryview) -> bytes:
    """Registry adapter for :mod:`guzzionboard.ecu_image_checksums`."""
    raw = bytes(img)
    if not _is_sagem_candidate(raw):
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
        if self.spec.elem_bytes == 1:
            return (0, 255)
        return (-32768, 32767) if self.spec.signed else (0, 65535)

    def summary_dict(self, *, include_grid: bool = False) -> dict[str, Any]:
        flat = [v for row in self.grid for v in row]
        sp = self.spec
        d: dict[str, Any] = {
            "name": sp.name,
            "label": sp.label,
            "offset": f"0x{sp.addr:05X}",
            "rel_offset": f"0x{sp.addr - CAL_BASE:04X}",
            "rows": sp.rows,
            "cols": sp.cols,
            "x_axis": sp.x_axis,
            "y_axis": sp.y_axis,
            "unit": sp.unit,
            "equation": sp.equation,
            "elem_bytes": sp.elem_bytes,
            "signed": sp.signed,
            "column_major": sp.column_major,
            "raw_min": min(flat),
            "raw_max": max(flat),
            "editable": True,
        }
        if include_grid:
            d["grid"] = [list(r) for r in self.grid]
        return d


def _cell_ecu_offset(spec: TableSpec, row: int, col: int) -> int:
    if spec.column_major and spec.cols > 1:
        return spec.addr + (col * spec.rows + row) * spec.elem_bytes
    return spec.addr + (row * spec.cols + col) * spec.elem_bytes


def _read_table(memo: bytes, spec: TableSpec) -> Table:
    grid: list[list[int]] = []
    for r in range(spec.rows):
        row_vals: list[int] = []
        for c in range(spec.cols):
            off = _cell_ecu_offset(spec, r, c)
            if spec.elem_bytes == 1:
                row_vals.append(memo[off])
            elif spec.signed:
                row_vals.append(struct.unpack_from("<h", memo, off)[0])
            else:
                row_vals.append(struct.unpack_from("<H", memo, off)[0])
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
            "map_number": self.container.map_number,
            "description": self.container.description,
            "eaddr_row": self.checksums.eaddr_row,
            "ebloc_row": self.checksums.ebloc_row,
            "typ_t": self.checksums.typ_t,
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


def read_image(raw: bytes, path: str = "<bytes>") -> Image:
    """Decode and inspect a Sagem MC1000/MC2000 TuneECU ``.hex`` container."""
    c = parse_container(raw)
    rep = verify_checksums(c)
    meta = SAGEM_MTYPE.get(c.ident)
    layout = LAYOUTS.get(meta[0]) if meta is not None else None
    if layout is None or meta is None or not rep.repair_supported:
        return Image(path=path, container=c, checksums=rep, layout=layout)

    rpm_raw = list(struct.unpack_from(f"<{layout.frev}H", c.memo, layout.rpm_addr))
    rpm_vals = [v // layout.rpm_div for v in rpm_raw]
    irpm_raw = list(struct.unpack_from(f"<{IREV}H", c.memo, layout.irpm_addr))
    irpm_vals = [v // 4 for v in irpm_raw]

    axes: dict[str, list[int]] = {
        "RPM": rpm_vals,
        "iRPM": irpm_vals,
        "TPS": list(S_THROTTLE[layout.eaddr_row]),
        "Load": list(_load_axis(layout.eaddr_row)),
        "Temp": list(S_TEMP),
    }
    tables = {sp.name: _read_table(c.memo, sp) for sp in layout.tables}

    rev_offs = _rev_slot_offsets(layout.rev_addr, layout.typ_t)
    rev_vals = [struct.unpack_from("<h", c.memo, o)[0] for o in rev_offs]
    rev_primary = struct.unpack_from("<h", c.memo, layout.rev_addr)[0]
    dyn_cap = int(round(rpm_vals[-1] * 1.06 / 200.0)) * 200 if rpm_vals else 0
    advisory_cap = max(layout.rpm_cap_hint, dyn_cap) if layout.rpm_cap_hint else dyn_cap

    fan_offs = _fan_slot_offsets(layout.fan_addr, layout.typ_t)
    fan_raws = [c.memo[o] for o in fan_offs]
    fan_c = _fan_raw_to_c(c.memo[layout.fan_addr], layout.typ_t)

    scalars: dict[str, dict[str, Any]] = {
        "rev_limit": {
            "name": "rev_limit",
            "label": "Rev limit (RPM)",
            "offset": f"0x{layout.rev_addr:05X}",
            "raw": rev_primary,
            "unit": "RPM",
            "slot_offsets": [f"0x{o:05X}" for o in rev_offs],
            "slot_values": rev_vals,
            "advisory_max_rpm": advisory_cap or None,
            "bounds": [REV_LIMIT_MIN_RPM, REV_LIMIT_MAX_RPM],
            "editable": True,
        },
        "fan_temp": {
            "name": "fan_temp",
            "label": "Cooling fan on-temperature (degC)",
            "offset": f"0x{layout.fan_addr:05X}",
            "raw": fan_c,
            "unit": "degC",
            "slot_offsets": [f"0x{o:05X}" for o in fan_offs],
            "slot_raw_bytes": fan_raws,
            "bounds": [FAN_TEMP_MIN_C, FAN_TEMP_MAX_C],
            "editable": True,
        },
    }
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
    map_number: str
    eaddr_row: int
    typ_t: int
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
            "map_number": self.map_number,
            "eaddr_row": self.eaddr_row,
            "typ_t": self.typ_t,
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
    """Apply validated table/scalar edits and rebuild ``header[14:16]`` + trailer."""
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
    if not cs_before.repair_supported or img.layout is None or cs_before.p6_expected is None:
        raise ValueError(f"edit refused: {cs_before.repair_blocked_reason}")
    if cs_before.fw_lo_ok is False:
        raise ValueError(
            "edit refused: low-firmware (0x6000..0x7FFF) byte sum mismatch"
        )
    if not cs_before.ok and not allow_checksum_repair:
        raise ValueError(
            "edit refused: source file fails calibration/trailer checksum verification; "
            "pass allow_checksum_repair=True to repair header[14:16] and trailer"
        )
    layout = img.layout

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
                    struct.pack_into("<h" if sp.signed else "<H", memo, ecu_off, new_raw)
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
            if name not in ("rev_limit", "fan_temp"):
                raise ValueError(f"edits[{idx}] unknown scalar {name!r}")
            new_val = tk._require_strict_int(item["raw"], f"edits[{idx}].raw")
            starget: tuple[Any, ...] = ("scalar", name)
            if starget in seen_targets:
                raise ValueError(f"edits[{idx}] duplicate target scalar {name!r}")
            seen_targets.add(starget)

            if name == "rev_limit":
                if not (REV_LIMIT_MIN_RPM <= new_val <= REV_LIMIT_MAX_RPM):
                    raise ValueError(
                        f"edits[{idx}] rev_limit {new_val} outside "
                        f"[{REV_LIMIT_MIN_RPM}, {REV_LIMIT_MAX_RPM}]"
                    )
                old_primary = struct.unpack_from("<h", memo, layout.rev_addr)[0]
                delta = new_val - old_primary
                if delta != 0:
                    offs = _rev_slot_offsets(layout.rev_addr, layout.typ_t)
                    slots_meta: list[dict[str, Any]] = []
                    for o in offs:
                        cur = struct.unpack_from("<h", memo, o)[0]
                        nxt = cur + delta
                        if not (-32768 <= nxt <= 32767):
                            raise ValueError(f"edits[{idx}] rev_limit slot overflows i16")
                        f_off = c.file_offset_for(o, 2)
                        if f_off is None:
                            raise ValueError(f"edits[{idx}] rev_limit 0x{o:05X} unbacked")
                        struct.pack_into("<h", memo, o, nxt)
                        allowed_plain_bytes.update((f_off, f_off + 1))
                        slots_meta.append({"offset": f"0x{o:05X}", "old": cur, "new": nxt})
                    changes.append(
                        {
                            "kind": "scalar",
                            "name": "rev_limit",
                            "old_raw": old_primary,
                            "new_raw": new_val,
                            "delta": delta,
                            "slots": slots_meta,
                        }
                    )
            else:
                if not (FAN_TEMP_MIN_C <= new_val <= FAN_TEMP_MAX_C):
                    raise ValueError(
                        f"edits[{idx}] fan_temp {new_val} outside "
                        f"[{FAN_TEMP_MIN_C}, {FAN_TEMP_MAX_C}]"
                    )
                old_c = _fan_raw_to_c(memo[layout.fan_addr], layout.typ_t)
                delta_c = new_val - old_c
                if delta_c != 0:
                    offs_f = _fan_slot_offsets(layout.fan_addr, layout.typ_t)
                    planned_f: list[tuple[int, int, int]] = []
                    for o in offs_f:
                        cur_b = memo[o]
                        cur_c = _fan_raw_to_c(cur_b, layout.typ_t)
                        nxt_b = _fan_c_to_raw(cur_c + delta_c, layout.typ_t)
                        if not (0 <= nxt_b <= 255):
                            raise ValueError(
                                f"edits[{idx}] fan_temp byte at 0x{o:05X} overflows u8 ({nxt_b})"
                            )
                        planned_f.append((o, cur_b, nxt_b))
                    slots_f: list[dict[str, Any]] = []
                    for o, cur_b, nxt_b in planned_f:
                        f_off = c.file_offset_for(o, 1)
                        if f_off is None:
                            raise ValueError(f"edits[{idx}] fan_temp 0x{o:05X} unbacked")
                        memo[o] = nxt_b
                        allowed_plain_bytes.add(f_off)
                        slots_f.append({"offset": f"0x{o:05X}", "old_byte": cur_b, "new_byte": nxt_b})
                    changes.append(
                        {
                            "kind": "scalar",
                            "name": "fan_temp",
                            "old_raw": old_c,
                            "new_raw": new_val,
                            "delta_c": delta_c,
                            "slots": slots_f,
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
            c, memo, p6_seed=cs_before.p6_expected, split_mode=split_mode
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
    if out_plain[:14] != c.header[:14] or out_plain[16:28] != c.header[16:28]:
        raise ValueError("internal guard: non-checksum header bytes were modified")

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
        map_number=c.map_number,
        eaddr_row=layout.eaddr_row,
        typ_t=layout.typ_t,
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


def _embedded_le_axis_xml(
    axis_id: str, rel_off: int, count: int, unit: str, eq: str, *, is_row: bool
) -> str:
    dims = f'mmedrowcount="{count}" mmedcolcount="1"' if is_row else f'mmedrowcount="1" mmedcolcount="{count}"'
    return "\n".join(
        (
            f'    <XDFAXIS id="{axis_id}" uniqueid="0x0">',
            f'      <EMBEDDEDDATA mmedtypeflags="0x2" mmedaddress="0x{rel_off:X}" '
            f'mmedelementsizebits="16" {dims} mmedmajorstridebits="16" '
            'mmedminorstridebits="0" />',
            f"      <units>{_xml_escape(unit)}</units>",
            f"      <indexcount>{count}</indexcount>",
            "      <decimalpl>0</decimalpl>",
            '      <embedinfo type="1" />',
            f'      <MATH equation="{_xml_escape(eq)}"><VAR id="X" /></MATH>',
            "    </XDFAXIS>",
        )
    )


def export_calibration_xdf(
    raw: bytes, *, title: str | None = None
) -> tuple[str, bytes]:
    """Export the 32 KiB calibration ``.bin`` (``0x08000..0x10000``) and TunerPro 1.60 ``.xdf``."""
    img = read_image(raw)
    c = img.container
    cs = img.checksums
    if not cs.repair_supported or img.layout is None:
        raise ValueError(f"XDF export refused: {cs.repair_blocked_reason}")
    layout = img.layout
    cal_bytes = bytes(c.memo[CAL_BASE:CAL_END])

    hdr_title = title or (
        f"Sagem MC1000/MC2000 {layout.make} {c.map_number} "
        f"(eAddr[{layout.eaddr_row}], typT={layout.typ_t})"
    )
    desc = (
        f"Generated offline from Sagem TuneECU .hex ident 0x{c.ident:08X} "
        f"(SHA-256 {c.raw_sha256[:16]}). Calibration window "
        f"0x{CAL_BASE:05X}..0x{CAL_END:05X} (32 KiB, 0xFF-filled gaps). "
        "2D maps are column-major (mmedtypeflags bit 0x4) and 16-bit values are "
        f"little-endian (bit 0x2). Source: {UPSTREAM_SOURCE} ({UPSTREAM_LICENSE}). "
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
        'signed="0" lsbfirst="1" float="0" />',
        f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{CAL_SIZE:X}" '
        'regioncolor="0x0" regionflags="0x0" name="Calibration" '
        f'desc="0x{CAL_BASE:05X}..0x{CAL_END:05X}" />',
        "  </XDFHEADER>",
    ]

    def _axis_block(axis_id: str, axis_name: str, *, is_row: bool) -> str:
        if axis_name == "RPM":
            eq = "X/4" if layout.rpm_div == 4 else "X"
            return _embedded_le_axis_xml(axis_id, layout.rpm_addr - CAL_BASE, layout.frev, "RPM", eq, is_row=is_row)
        if axis_name == "iRPM":
            return _embedded_le_axis_xml(axis_id, layout.irpm_addr - CAL_BASE, IREV, "RPM", "X/4", is_row=is_row)
        if axis_name == "TPS":
            return _label_axis_xml(axis_id, list(S_THROTTLE[layout.eaddr_row]), "%", scale=0.1)
        if axis_name == "Load":
            return _label_axis_xml(axis_id, list(_load_axis(layout.eaddr_row)), "%")
        return _label_axis_xml(axis_id, list(S_TEMP), "degC")

    uid = 0x100
    for tbl in img.tables.values():
        uid += 1
        sp = tbl.spec
        rel_off = sp.addr - CAL_BASE
        bits = sp.elem_bytes * 8
        flags = 0
        if sp.signed:
            flags |= 0x1
        if sp.elem_bytes > 1:
            flags |= 0x2
        if sp.column_major and sp.cols > 1:
            flags |= 0x4
            major_stride = 0
        else:
            major_stride = bits
        y_xml = (
            _axis_block("y", sp.y_axis, is_row=True)
            if sp.y_axis is not None
            else '    <XDFAXIS id="y" uniqueid="0x0"><indexcount>1</indexcount></XDFAXIS>'
        )
        lines.extend(
            (
                f'  <XDFTABLE uniqueid="0x{uid:X}" flags="0x0">',
                f"    <title>{_xml_escape(sp.label)}</title>",
                f"    <description>{_xml_escape(sp.label)} at ECU 0x{sp.addr:05X} (cal+0x{rel_off:04X}).</description>",
                _axis_block("x", sp.x_axis, is_row=False),
                y_xml,
                '    <XDFAXIS id="z">',
                f'      <EMBEDDEDDATA mmedtypeflags="0x{flags:X}" '
                f'mmedaddress="0x{rel_off:X}" mmedelementsizebits="{bits}" '
                f'mmedrowcount="{sp.rows}" mmedcolcount="{sp.cols}" '
                f'mmedmajorstridebits="{major_stride}" mmedminorstridebits="0" />',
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
        f"Sagem MC1000/MC2000 TuneECU .hex: {info['path']} ({info['size']} bytes)",
        f"  SHA-256:    {info['raw_sha256']}",
        f"  Map:        {info['map_number']}  ident={info['ident']}  make={info['make'] or 'unknown'}  "
        f"eAddr={info['eaddr_row']}  typT={info['typ_t']}",
        f"  Family:     {info['family'] or 'unknown'}",
        f"  Checksums:  ok={cs['ok']}  seed_ok={cs['header_seed_ok']}  "
        f"fw_lo_ok={cs['fw_lo_ok']}  header_cal_ok={cs['header_cal_ok']}  "
        f"trailer={cs['trailer_split']} (ok={cs['trailer_ok']})",
    ]
    if cs["repair_blocked_reason"]:
        lines.append(f"  Blocked:    {cs['repair_blocked_reason']}")
    if info["scalars"]:
        rl = info["scalars"]["rev_limit"]
        ft = info["scalars"]["fan_temp"]
        lines.append(f"  Rev limit:  {rl['raw']} RPM (slots={rl['slot_values']})")
        lines.append(f"  Fan temp:   {ft['raw']} degC (raw={ft['slot_raw_bytes']})")
    if info["tables"]:
        lines.append(f"  Tables ({len(info['tables'])}):")
        for name, t in info["tables"].items():
            shape = f"{t['rows']}x{t['cols']}"
            lines.append(
                f"    {name:<10} {t['offset']}  {shape:<6} raw=[{t['raw_min']}, {t['raw_max']}]"
            )
    lines.append("  Status:     offline-only, hardware_tested=false, live_binary_verified=false")
    return "\n".join(lines)


def build_synthetic_hex(
    ident: int,
    *,
    header_raw24: int = 0x050918,
    header_b19: int = 0x01,
    description: str = "Synthetic Sagem MC1000/MC2000 fixture",
    rev_limit_rpm: int = 9800,
    fan_temp_c: int = 100,
    split_mode: str = "cal_end",
) -> bytes:
    """Build a checksum-valid synthetic Sagem TuneECU ``.hex`` for tests."""
    if ident not in SAGEM_MTYPE:
        raise ValueError(f"unknown Sagem ident 0x{ident:08X}")
    eaddr_row, ebloc_row, typ_t, p6_seed = SAGEM_MTYPE[ident]
    layout = LAYOUTS[eaddr_row]
    blocks = SAGEM_EBLOC[ebloc_row]

    memo = bytearray(b"\xff" * tk.MEMORY_SIZE)
    for addr, length in blocks:
        memo[addr : addr + length] = b"\x00" * length

    # Populate axes
    for i in range(layout.frev):
        struct.pack_into("<H", memo, layout.rpm_addr + i * 2, (i * 500) * layout.rpm_div)
    if layout.irpm_addr != layout.rpm_addr:
        for i in range(IREV):
            struct.pack_into("<H", memo, layout.irpm_addr + i * 2, (i * 750) * 4)

    # Populate tables with distinct synthetic patterns (column-major where applicable)
    for t_idx, sp in enumerate(layout.tables):
        for r in range(sp.rows):
            for c in range(sp.cols):
                off = _cell_ecu_offset(sp, r, c)
                if sp.elem_bytes == 1:
                    memo[off] = (32 + r * 3 + c + t_idx) & 0xFF
                elif sp.signed:
                    struct.pack_into("<h", memo, off, 200 + r * 10 + c - t_idx * 5)
                else:
                    base = 20000 if typ_t > 1 else 0
                    struct.pack_into("<H", memo, off, base + 50 + r * 20 + c * 3 + t_idx)

    # Populate rev_limit & fan_temp
    for i, o in enumerate(_rev_slot_offsets(layout.rev_addr, typ_t)):
        struct.pack_into("<h", memo, o, rev_limit_rpm + i * 50)
    struct.pack_into("<h", memo, layout.rev_addr, rev_limit_rpm)
    base_fan_b = _fan_c_to_raw(fan_temp_c, typ_t)
    memo[layout.fan_addr] = base_fan_b
    memo[layout.fan_addr - 1] = max(0, base_fan_b - 6)
    if typ_t >= 8:
        memo[layout.fan_addr + 1] = min(255, base_fan_b + 6)

    # Set low-firmware (< 0x8000) bytes so sum_fw_lo & 0xFFFF == (seed_low - seed_cal) & 0xFFFF
    seed_cal = p6_seed & 0xFFFF
    seed_low = (p6_seed >> 16) & 0xFFFF
    target_fw_lo = (seed_low - seed_cal) & 0xFFFF
    first_addr, first_len = blocks[0]
    q, rem_b = divmod(target_fw_lo, 255)
    assert q + (1 if rem_b else 0) <= first_len
    memo[first_addr : first_addr + q] = b"\xff" * q
    if rem_b:
        memo[first_addr + q] = rem_b

    _fw_lo, cal, _fw_hi = _block_byte_sums(memo, blocks)
    cal_cs = (seed_cal - cal) & 0xFFFF

    header = bytearray(tk.HEADER_SIZE)
    struct.pack_into("<I", header, 0, tk.BLOCK_MAGIC + 4)
    header[11] = (header_raw24 >> 16) & 0xFF
    header[12] = (header_raw24 >> 8) & 0xFF
    header[13] = header_raw24 & 0xFF
    struct.pack_into(">H", header, 14, cal_cs)
    header[19] = header_b19 & 0xFF
    struct.pack_into(">I", header, 20, ident)
    struct.pack_into("<I", header, 24, p6_seed)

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
    return tk.encrypt(b"".join(parts))
