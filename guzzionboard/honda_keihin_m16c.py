"""Clean-room offline editor for Honda Keihin M16C/R8C (48/64/96 KiB) ECUs.

Covers **30 verified external** little-endian **Renesas M16C/R8C** stock
readouts across **15 SW-IDs** and **3 flash sizes**:

* **48 KiB (49,152 B, base ``+0x4000``, hdr/cs ``@0x7600``, 9 bins):**
  ``KWWM30B`` (``38770-KVB-S53``), ``KWWM30D`` (``KZV-T03``, ``KYZ-T03``,
  ``KWW-643``), ``KWWM404`` (``K26-911``, ``K26-931``, ``K16-901``, ``K16-H01``,
  ``KZL-C03``). Independent read-only 8 KiB bootloader ``[0xA000, 0xC000)``
  (CPU ``0x0E000..0x0FFFF``) with ``sum8 == 0`` and boot bypass ``@0xBFD6 == 0``.
* **64 KiB (65,536 B, base ``+0x8000``, hdr/cs ``@0x0000``, 17 bins):**
  ``K03S10A`` (``K16-B61``, ``K03-H01``, ``K20-T01``, ``KYZ-T41``, ``KZV-A61``),
  ``K03S203`` (``K26-B13``, ``K73-T32``, ``K26-B02``), ``K03S301``
  (``K26-C31``, ``K58-T81``), ``K1MA101`` (``K1M-T01``), ``K28J103``
  (``KYK-D12``), ``K45N101`` (``K45-TA1``), ``K58M101`` (``K58M-TC1-TH``,
  ``K58-TC2``), ``K73K101`` (``K73-T61``), ``K76L102`` (``K76-T62``).
  Independent read-only 8 KiB bootloader ``[0x6000, 0x8000)`` (CPU
  ``0x0E000..0x0FFFF``) with ``sum8 == 0`` and boot bypass ``@0x7FD6 == 0``.
* **96 KiB (98,304 B, base ``+0x8000``, hdr/cs ``@0x0000``, 4 bins):**
  ``K0FA103`` (``K0F-A01``, ``K0F-T01``), ``K26P102`` (``K26-G01``),
  ``K94A102`` (``K94-T02``). Same independent read-only 8 KiB bootloader
  ``[0x6000, 0x8000)`` with ``sum8 == 0`` and boot bypass ``@0x7FD6 == 0``.

Every exposed 2D table is anchored by its exact 8-byte M16C/R8C 20-bit load
instruction ``eb 4f <lo16> eb 5f <hi16>``. Non-contiguous inline rev limiters
(``75 c1 <u16le> 7e bf <bit16> (6c|68) 05 75 c1 <u16le>``) are opcode-verified
before any immediate is edited and exported as separate ``XDFCONSTANT`` entries
so the intervening ``7e bf`` opcode is never overwritten.

Coexists with the untouched SHA-256-pinned :mod:`guzzionboard.honda_keihin_offline`
wrapper (which covers 6 of these 30 files via bundled XDFs). Offline only
(``flash_ready = false``, ``hardware_tested = false``). No binaries bundled.
"""
from __future__ import annotations

import hashlib
import math
import struct
from dataclasses import dataclass, field
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from . import ecu_image_checksums as eic

VALID_SIZES = frozenset({49152, 65536, 98304})
BOOT_CSUM_OPCODE = bytes.fromhex("a200e0aa000075c20020")
MCU = "Renesas M16C/R8C (48/64/96 KiB flash, little-endian)"
RPM_Q16_SCALE = 18000.0 / 65536.0
ROWS = 29

UPSTREAM_SOURCES: tuple[str, ...] = (
    "AlexKovalevich/HondaECU@db0a6cb8e516aac2406a231380c93e258c722b7c (GPL-3.0)",
    "kaivyy/ApexECUVault@9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b (MIT)",
    "aeaphichart/HondaECU-1@b59ae98baf092def23d7c34d5ef5f43bd6aba952 (GPL-3.0)",
    "sirisakboy/file@185ce1830d3e48999bb71e2596a7a4661d9fef65 (no license declared; "
    "8 additional 64 KiB bins verified externally under standing research policy, none bundled)",
)
UPSTREAM_SOURCE = "; ".join(UPSTREAM_SOURCES) + "; no binaries bundled; clean-room M16C/R8C"

SCALE_PCT_MAX = 15.0
CELL_SMALL_ABS_MARGIN = 20
FUEL_U16_MAX_RAW = 65535
IGN_U8_DELTA_MAX = 12
IGN_U8_MAX_RAW = 255
REV_MIN_RPM = 5000
REV_MAX_RPM = 14000
REV_DELTA_MAX_RPM = 1500
REV_MIN_HYST_RPM = 50
DISABLED_RAW_THRESHOLD = 65000

SCALE_CATEGORIES = frozenset({"fuel_map", "fuel_tps"})
OFFSET_CATEGORIES = frozenset({"ign"})
INLINE_REV_CATEGORIES = frozenset({"rev_limit_ign", "rev_limit_fuel", "rev_limit_aux"})


class HondaKeihinM16cError(ValueError):
    """Raised when an M16C/R8C image, layout check, or edit request is invalid."""


def _rpm_to_raw(rpm: int, q16: bool) -> int:
    if q16:
        return max(0, min(65535, int(round(rpm * 65536.0 / 18000.0))))
    return max(0, min(65535, rpm))


def _raw_to_rpm(raw: int, q16: bool) -> float:
    return round(raw * RPM_Q16_SCALE, 1) if q16 else float(raw)


@dataclass(frozen=True)
class AxisSpec:
    name: str
    address: int
    count: int
    elem_bytes: int
    unit: str
    xref: int
    strict: bool = True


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
    xref: int
    note: str
    # For non-contiguous inline rev limiters (`75 c1 <v0> 7e bf <b16> <jcc> 05 75 c1 <v1>`):
    second_address: int | None = None
    first_is_cut: bool = False
    jcc_byte: int = 0x68

    @property
    def cells(self) -> int:
        return self.rows * self.cols

    @property
    def byte_size(self) -> int:
        return self.cells * self.elem_bytes


@dataclass(frozen=True)
class RevisionSpec:
    code_rev: str
    flash_size: int
    cpu_base: int
    hdr_offset: int
    sw_id_raw: bytes
    boot_start: int
    boot_end: int
    boot_bypass_offset: int
    boot_csum_xref: int
    checksum_offset: int
    checksum_layout: str
    cols: int
    rpm_q16: bool
    has_map: bool
    axes: tuple[AxisSpec, ...]
    maps: tuple[MapSpec, ...]
    axis_by_name: dict[str, AxisSpec] = field(init=False, repr=False)
    map_by_name: dict[str, MapSpec] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "axis_by_name", {a.name: a for a in self.axes})
        object.__setattr__(self, "map_by_name", {m.name: m for m in self.maps})

    @property
    def sw_id(self) -> str:
        return self.sw_id_raw.decode("ascii").rstrip(" \x00")

    def expected_eb4f(self, file_off: int) -> bytes:
        cpu = file_off + self.cpu_base
        return b"\xeb\x4f" + struct.pack("<H", cpu & 0xFFFF) + b"\xeb\x5f" + struct.pack("<H", cpu >> 16)


@dataclass(frozen=True)
class ReferenceProfile:
    ecu_id: str
    part_number: str
    sw_id: str
    flash_kb: int
    model: str
    years: str
    displacement: str
    source_repo: str
    reference_sha256: str
    reference_md5: str
    stock_rev_rpm: tuple[int, int]


def _build_rev(
    sw_raw: bytes,
    flash_size: int,
    ax_rel: int,
    cols: int,
    has_map: bool,
    rpm_q16: bool,
    boot_cs: int,
    xrefs: dict[str, int],
    rev_ign: int,
    rev_fuel: int,
    *,
    rev_fuel_aux: int | None = None,
    tps_strict: bool = True,
) -> RevisionSpec:
    is_48 = flash_size == 49152
    cpu_base = 0x4000 if is_48 else 0x8000
    hdr = 0x7600 if is_48 else 0x0000
    boot_start = 0xA000 if is_48 else 0x6000
    cs_layout = "m16c-cal-header-0x7600" if is_48 else "m16c-cal-header-0x0000"

    rpm_o = hdr + ax_rel
    tps_o = rpm_o + ROWS * 2
    axes = [
        AxisSpec("rpm_29", rpm_o, ROWS, 2, "RPM", xrefs["rpm"], True),
        AxisSpec(f"tps_{cols}", tps_o, cols, 2, "%", xrefs["tps"], tps_strict),
    ]
    cur = tps_o + cols * 2
    if has_map:
        axes.append(AxisSpec(f"map_{cols}", cur, cols, 1, "raw", xrefs["map"], True))
        cur += cols

    u16_sz = ROWS * cols * 2
    u8_sz = ROWS * cols
    f1_name = "fuel_map" if has_map else "fuel_fast_idle"
    f1_cat = "fuel_map" if has_map else "fuel_tps"
    f1_x = f"map_{cols}" if has_map else f"tps_{cols}"
    maps: list[MapSpec] = [
        MapSpec(
            f1_name, f1_cat, cur, ROWS, cols, 2, f1_x, "rpm_29", "ms", xrefs["f1"],
            f"29x{cols} u16le primary {'MAP' if has_map else 'fast-idle TPS'} fuel (X/1000 ms).",
        ),
        MapSpec(
            "fuel_tps", "fuel_tps", cur + u16_sz, ROWS, cols, 2, f"tps_{cols}", "rpm_29", "ms",
            xrefs["f2"], f"29x{cols} u16le main TPS fuel (X/1000 ms).",
        ),
    ]
    cur += 2 * u16_sz
    ign_keys = [k for k in ("i1", "i2", "i3", "i4", "i5") if k in xrefs]
    if len(ign_keys) == 2:
        ign_names = ["ign_main", "ign_neutral"]
    elif len(ign_keys) == 3:
        ign_names = ["ign_main", "ign_neutral", "ign_tps_fail"]
    else:
        ign_names = ["ign_1", "ign_2", "ign_3", "ign_4", "ign_tps_fail"]
    for k, nm in zip(ign_keys, ign_names):
        maps.append(MapSpec(
            nm, "ign", cur, ROWS, cols, 1, f"tps_{cols}", "rpm_29", "deg", xrefs[k],
            f"29x{cols} u8 ignition timing (X*0.3572-15.72 deg, matching bundled M16C XDFs).",
        ))
        cur += u8_sz
    if "ftf" in xrefs:
        maps.append(MapSpec(
            "fuel_tps_fail", "fuel_tps", cur, ROWS, cols, 2, f"tps_{cols}", "rpm_29", "ms",
            xrefs["ftf"], f"29x{cols} u16le TPS-fail fallback fuel (X/1000 ms).",
        ))
    unit_note = "Q16 RPM (X*18000/65536)" if rpm_q16 else "direct RPM"
    maps.append(MapSpec(
        "rev_limit_ign", "rev_limit_ign", rev_ign, 1, 2, 2, None, None, "RPM", rev_ign - 2,
        f"Inline ignition rev limiter: cut @+0, resume @+10 (75c1/7ebf/6c0575c1, {unit_note}).",
        second_address=rev_ign + 10, first_is_cut=True, jcc_byte=0x6C,
    ))
    maps.append(MapSpec(
        "rev_limit_fuel", "rev_limit_fuel", rev_fuel, 1, 2, 2, None, None, "RPM", rev_fuel - 2,
        f"Inline fuel rev limiter: resume @+0, cut @+10 (75c1/7ebf/680575c1, {unit_note}).",
        second_address=rev_fuel + 10, first_is_cut=False, jcc_byte=0x68,
    ))
    if rev_fuel_aux is not None:
        maps.append(MapSpec(
            "rev_limit_fuel_aux", "rev_limit_aux", rev_fuel_aux, 1, 2, 2, None, None, "RPM",
            rev_fuel_aux - 2,
            f"Auxiliary inline fuel rev limiter (75c1/7ebf/680575c1, {unit_note}; "
            "disabled when stock >= 65000, active on 38770-K26-911).",
            second_address=rev_fuel_aux + 10, first_is_cut=False, jcc_byte=0x68,
        ))
    sw = sw_raw.decode("ascii").strip().lower()
    return RevisionSpec(
        sw, flash_size, cpu_base, hdr, sw_raw, boot_start, boot_start + 0x2000,
        boot_start + 0x1FD6, boot_cs, hdr, cs_layout, cols, rpm_q16, has_map,
        tuple(axes), tuple(maps),
    )


REVISIONS: tuple[RevisionSpec, ...] = (
    _build_rev(
        b"KWWM30B ", 49152, 0x10, 25, False, True, 0xA3BB,
        {"rpm": 0x0CEC, "tps": 0x0D29, "f1": 0x1ACE, "f2": 0x1A77, "i1": 0x0DBF, "i2": 0x0DCD},
        0x0D80, 0x2017,
    ),
    _build_rev(
        b"KWWM30D ", 49152, 0x10, 25, False, True, 0xA3BB,
        {"rpm": 0x0CEC, "tps": 0x0D29, "f1": 0x1ACE, "f2": 0x1A77, "i1": 0x0DBF, "i2": 0x0DCD},
        0x0D80, 0x2017,
    ),
    _build_rev(
        b"KWWM404 ", 49152, 0x10, 25, False, True, 0xA3BB,
        {"rpm": 0x0CEC, "tps": 0x0D29, "f1": 0x1BA8, "f2": 0x1B51, "i1": 0x0DBF, "i2": 0x0DCD},
        0x0D80, 0x20F1, rev_fuel_aux=0x54E5,
    ),
    _build_rev(
        b"K03S10A ", 65536, 0x10, 25, False, True, 0x640E,
        {"rpm": 0x95EE, "tps": 0x962B, "f1": 0xA59C, "f2": 0xA545, "i1": 0x96C1, "i2": 0x96CF},
        0x9682, 0xAC93,
    ),
    _build_rev(
        b"K03S203 ", 65536, 0x10, 25, False, True, 0x640E,
        {"rpm": 0x9662, "tps": 0x969F, "f1": 0xA607, "f2": 0xA5B0, "i1": 0x9735, "i2": 0x9743},
        0x96F6, 0xAD2A,
    ),
    _build_rev(
        b"K03S301 ", 65536, 0x10, 25, False, True, 0x640E,
        {"rpm": 0x9662, "tps": 0x969F, "f1": 0xA651, "f2": 0xA5FA,
         "i1": 0x9735, "i2": 0x9743, "i3": 0x9E65},
        0x96F6, 0xAD74,
    ),
    _build_rev(
        b"K1MA101 ", 65536, 0x10, 29, False, True, 0x640E,
        {"rpm": 0x96BA, "tps": 0x96F7, "f1": 0xA6DA, "f2": 0xA683,
         "i1": 0x978D, "i2": 0x979B, "i3": 0x9EBD},
        0x974E, 0xADFD, tps_strict=False,
    ),
    _build_rev(
        b"K28J103 ", 65536, 0x11, 29, True, False, 0x640E,
        {"rpm": 0x96EA, "tps": 0x9727, "map": 0xA585, "f1": 0xAA71, "f2": 0xAA87,
         "i1": 0x97D8, "i2": 0x9804, "i3": 0x97F7, "i4": 0x97ED, "i5": 0x9FDF},
        0x9784, 0xB2AD,
    ),
    _build_rev(
        b"K45N101 ", 65536, 0x11, 29, True, False, 0x640E,
        {"rpm": 0x9748, "tps": 0x9768, "map": 0xAAA0, "f1": 0xAFC0, "f2": 0xAFD6,
         "i1": 0x97FC, "i2": 0x9828, "i3": 0x981B, "i4": 0x9811, "i5": 0xA08E},
        0x97A8, 0xB7C2,
    ),
    _build_rev(
        b"K58M101 ", 65536, 0x10, 29, False, True, 0x640E,
        {"rpm": 0x9650, "tps": 0x968D, "f1": 0xA648, "f2": 0xA5F1,
         "i1": 0x9723, "i2": 0x9731, "i3": 0x9E53},
        0x96E4, 0xAD6B,
    ),
    _build_rev(
        b"K73K101 ", 65536, 0x10, 29, False, True, 0x640E,
        {"rpm": 0x9650, "tps": 0x968D, "f1": 0xA648, "f2": 0xA5F1,
         "i1": 0x9723, "i2": 0x9731, "i3": 0x9E53},
        0x96E4, 0xAD6B,
    ),
    _build_rev(
        b"K76L102 ", 65536, 0x10, 25, False, True, 0x640E,
        {"rpm": 0x9650, "tps": 0x968D, "f1": 0xA63F, "f2": 0xA5E8,
         "i1": 0x9723, "i2": 0x9731, "i3": 0x9E53},
        0x96E4, 0xAD62,
    ),
    _build_rev(
        b"K0FA103 ", 98304, 0x11, 29, False, True, 0x63D0,
        {"rpm": 0x9EE6, "tps": 0x9F23, "f1": 0xAFD3, "f2": 0xAF7C,
         "i1": 0x9FB9, "i2": 0x9FC7, "i3": 0xA6E9, "ftf": 0x1142F},
        0x9F7A, 0xB6F6,
    ),
    _build_rev(
        b"K26P102 ", 98304, 0x11, 25, False, True, 0x63D0,
        {"rpm": 0xA739, "tps": 0xA776, "f1": 0xB84C, "f2": 0xB7F5,
         "i1": 0xA80C, "i2": 0xA81A, "i3": 0xAF3C, "ftf": 0x11FBF},
        0xA7CD, 0xBF6F,
    ),
    _build_rev(
        b"K94A102 ", 98304, 0x12, 29, True, False, 0x640E,
        {"rpm": 0xA47B, "tps": 0xA49B, "map": 0xB7E5, "f1": 0xBD05, "f2": 0xBD1B,
         "i1": 0xA52F, "i2": 0xA55B, "i3": 0xA54E, "i4": 0xA544, "i5": 0xADC1, "ftf": 0x1250C},
        0xA4DB, 0xC4FC,
    ),
)

_REV_BY_KEY = {(r.flash_size, r.sw_id_raw): r for r in REVISIONS}

_RP = ReferenceProfile
_APEX = "ApexECUVault@9fb8f2f5 (MIT)"
_HECU = "HondaECU@db0a6cb8 (GPL-3.0)"
_SIRI = "sirisakboy/file@185ce183 (unlicensed; none bundled)"
PROFILES: tuple[ReferenceProfile, ...] = (
    # 48 KiB (9)
    _RP("38770-KVB-S53", "38770-KVB-S53", "KWWM30B", 48, "Honda Click / Vario 110", "2011-2013",
        "108", _APEX, "5025a42570532cbd0f6267e37495a23e114b2d30f19874655888f31c0258516c",
        "47995583b4f9ea7c6d5c8052a8839c9e", (9350, 9550)),
    _RP("38770-KZV-T03", "38770-KZV-T03", "KWWM30D", 48, "Honda Super Cub 110", "2013-2016",
        "109", _APEX, "9c5f630ff628314554647966d04a86cb735d7d155124a34691deb04adbce8ce4",
        "dfb8614f4c3f2b499816ec7fbd0ffa18", (9800, 10000)),
    _RP("38770-KYZ-T03", "38770-KYZ-T03", "KWWM30D", 48, "Honda Supra X 125", "2012-2015",
        "125", _APEX, "78aa2272448caca4dd9245e32e747f342f16a048b8a3a172e000ec0104db9055",
        "8a26ef3852ab48cbc5173a4bc7f3429e", (9100, 9300)),
    _RP("38770-KWW-643", "38770-KWW-643", "KWWM30D", 48, "Honda Wave 110i / Revo", "2012-2014",
        "109", _APEX, "85ea6e34a06f9d6f7bb65c05ada695bc0f94f44e343ce2833f765714cdd65133",
        "46db456c64520cbe0ea2c11d8d125b4b", (9800, 10000)),
    _RP("38770-K26-911", "38770-K26-911", "KWWM404", 48, "Honda MSX125 / Grom", "2013-2015",
        "125", _HECU, "0f63297e3dce62ae9ce8aaec0652a03c0df77963d71720db5f573ea185329fa3",
        "eca31aa92cd73763dd6500174de10e0c", (9050, 9250)),
    _RP("38770-K26-931", "38770-K26-931", "KWWM404", 48, "Honda MSX125 / Grom", "2013-2015",
        "125", _HECU, "1389e3c467bd2c0644d2a39f56198b3a4f3c155a04e202a1f4f08b9895e27f09",
        "cf324b8b009cf0f527ef34d8d6ba5021", (9050, 9250)),
    _RP("38770-K16-901", "38770-K16-901", "KWWM404", 48, "Honda Scoopy i 110", "2013-2014",
        "108", _APEX, "b97ce839788e262385c708719e22878713a331691850ddb654e0e0d7c01f76fb",
        "762b842e5f4105bea1461f27c80b1c4c", (9300, 9400)),
    _RP("38770-K16-H01", "38770-K16-H01", "KWWM404", 48, "Honda Scoopy i 110", "2014-2015",
        "108", _APEX, "8dab65b12834ef2d9f9a2270a272629f1465ffb2c4e0893abeffd61b1b7175de",
        "20bff8176d6dd0a0453ce5b6abbabc1b", (9300, 9400)),
    _RP("38770-KZL-C03", "38770-KZL-C03", "KWWM404", 48, "Honda Spacy / BeAT FI", "2012-2014",
        "108", _APEX, "d7d31f6c005225f03ba466290e3b24f3081cba2631c6df17cdea8335cb1f808d",
        "980c96240d2d64e53371285cc772ae46", (9300, 9400)),
    # 64 KiB (17)
    _RP("38770-K16-B61", "38770-K16-B61", "K03S10A", 64, "Honda Scoopy i 110", "2015-2016",
        "108", _APEX, "1d3a8113686c857087f203f89c9e7abfa544e70179180205d3cbabf6071cb4b7",
        "54c5c6bd2951704720af9a8eedc84fd4", (9300, 9400)),
    _RP("38770-K03-H01", "38770-K03-H01", "K03S10A", 64, "Honda Wave 110i / Revo", "2014-2017",
        "109", _APEX, "20df7afdda63bc33424a3c604f3998466a7513686e5ea6fe89b0e298e696b235",
        "98800e165fe238eb602fe06612315f32", (9600, 9800)),
    _RP("38770-K20-T01", "38770-K20-T01", "K03S10A", 64, "Honda Zoomer-X / BeAT", "2015-2016",
        "108", _APEX, "cb1a9282282d99aebbdc8e05a81c51b666301b550eb90c4073c1b821eb8cd9f6",
        "e7d8baa1fc333dcd47bd6d8cce2a0ea1", (9300, 9400)),
    _RP("38770-KYZ-T41", "38770-KYZ-T41", "K03S10A", 64, "Honda Wave 125i / Supra X 125",
        "2014-2017", "125", _SIRI,
        "c9f05d1f278ebee55b3599b1e1969b4c82d7c4160dcad85f8e12c648296e955d",
        "8b0f04fbb5d4908cd74432ca2d154d0b", (9100, 9300)),
    _RP("38770-KZV-A61", "38770-KZV-A61", "K03S10A", 64, "Honda Super Cub 110", "2016-2017",
        "109", _SIRI, "4050e2fa2e570e27af333ee93a725e265e5739eec3a2d08791648ab0e40dc7f6",
        "3c32f80055f6e40170e0134ea1daee6a", (9800, 10000)),
    _RP("38770-K26-B13", "38770-K26-B13", "K03S203", 64, "Honda MSX125 / Grom SF", "2016-2018",
        "125", _HECU, "d69d831fb94abd47cbaa0bbc9697b3cbc1e708b3d5a416fe2d55d52017a676dd",
        "3ce4aee4afaddf4d8ca3f194b13fc168", (9050, 9250)),
    _RP("38770-K73-T32", "38770-K73-T32", "K03S203", 64, "Honda Wave 125i / Supra X 125",
        "2016-2018", "125", _APEX,
        "89e0eeb8888ddea450b54a6ab4932ce35f2807229e03526b65ff1cd890a90aee",
        "d6828dbad35fdbd830fdcc3b63808201", (9100, 9300)),
    _RP("38770-K26-B02", "38770-K26-B02", "K03S203", 64, "Honda MSX125 / Grom SF", "2017-2018",
        "125", _SIRI, "9ef359abdfac83d2f2b0bbfe285d745167ffda54c1e4952cf81ab123aaf37b88",
        "d20caf37c1d581d44cfaec4a34d4cc7c", (9050, 9250)),
    _RP("38770-K26-C31", "38770-K26-C31", "K03S301", 64, "Honda MSX125 / Grom SF", "2018-2020",
        "125", _HECU, "0cdf761a4cf26ef16050f4650cf668b59b5c826fccc8878ea3287e776310530b",
        "4ebb017f7ca9287ae5c54db3a8704106", (9050, 9250)),
    _RP("38770-K58-T81", "38770-K58-T81", "K03S301", 64, "Honda Wave 110i", "2017-2018",
        "109", _SIRI, "23ba20913517b2ff39a42eb2f8bcc102529c05c05a3c423a80b69f6c91306669",
        "567a9374cf4220ec06337c34111d7438", (9600, 9800)),
    _RP("38770-K1M-T01", "38770-K1M-T01", "K1MA101", 64, "Honda Super Cub 110 (TH)", "2021-2022",
        "109", _APEX, "19b1ec280f24da7264c6a64770e18f42e9c3ed111af027266cf4101f15ea5c3f",
        "d7127626ab25d97c258b52ce9d61e379", (9000, 9200)),
    _RP("38770-KYK-D12", "38770-KYK-D12", "K28J103", 64, "Honda CRF110F", "2019-2024",
        "109", _HECU, "33a0ab747586c873d4e126bd3491410c4a236da589cdeb4b314e95680f565f58",
        "f9e963fd1886a39d46f9a8a708b7d320", (9600, 9800)),
    _RP("38770-K45-TA1", "38770-K45-TA1", "K45N101", 64, "Honda CBR150R (K45)", "2014-2016",
        "149", _APEX, "5d2868abc95f1474176c17c088ac8caddb6ecdb117179bd3ba9c2e742f88f554",
        "ec461f79908d3b2e30861463109fa3ec", (10700, 10900)),
    _RP("38770-K58M-TC1-TH", "38770-K58M-TC1-TH", "K58M101", 64, "Honda Wave 110i LED",
        "2019-2020", "109", _SIRI,
        "8eaaef4d4d296f9950dc1b8779f2f37747c63f2949084d8ffb083512a3ba417c",
        "2eb2e660653dfd592fd76330e8a4aa94", (9600, 9800)),
    _RP("38770-K58-TC2", "38770-K58-TC2", "K58M101", 64, "Honda Wave 110i LED", "2019-2020",
        "109", _SIRI, "14f2babd7e0f6362301b81b7e8af703144ed95e78d69ab67c6f8dc637dbbd1ee",
        "dbb409d6f9d0b52ac0cebf6f01a0d267", (9600, 9800)),
    _RP("38770-K73-T61", "38770-K73-T61", "K73K101", 64, "Honda Wave 125i LED", "2018-2020",
        "125", _SIRI, "e4dac49467196c7bfd25c87f8e8ff41ca8e3f722220cb97dbf1bc9017b61b911",
        "c152755c8e06cf92439030ce889ab30f1", (9100, 9300)),
    _RP("38770-K76-T62", "38770-K76-T62", "K76L102", 64, "Honda Super Cub 110i / Dream",
        "2018-2019", "109", _SIRI,
        "e2eb485ae2a790bb72fb123ceda6dfc3a0138eaaf9f744fb93e095b89619d991",
        "ae399b27e2cfdf13d52da7fabf9a7ba6", (9600, 9800)),
    # 96 KiB (4)
    _RP("38770-K0F-A01", "38770-K0F-A01", "K0FA103", 96, "Honda Monkey 125 (Z125M)", "2018-2021",
        "125", _HECU, "71f3c6eef4229fe0eed69434dacf8082dacf5865b71249f514c6c01d52941def",
        "b1b2d8fbdb85538f1b764e9059f0def5", (9050, 9250)),
    _RP("38770-K0F-T01", "38770-K0F-T01", "K0FA103", 96, "Honda Monkey 125 (Z125M)", "2018-2021",
        "125", _APEX, "869da80cd7bcc4baaa3a23b53bdeceda589fc45f803697356d19695d6556bac1",
        "832da9a1bbaa020173dc66bc402b1b17", (9050, 9250)),
    _RP("38770-K26-G01", "38770-K26-G01", "K26P102", 96, "Honda MSX125 / Grom (JC92)", "2021-2024",
        "124", _APEX, "9dcf36f234d507d9cdf6dc3293c3aebbf8ebaccb47aebbb90c3f346a76e765ae",
        "483437f2b5eea4afad8e424cd0713bc1", (8950, 9150)),
    _RP("38770-K94-T02", "38770-K94-T02", "K94A102", 96, "Honda CB150R ExMotion", "2017-2020",
        "149", _APEX, "47ec619dc1fdb8aaf87c47c7c7d992be539d7d69a2ef735df131df50cad9c774",
        "818b5d1758d0f82d086a7f1f75e7b506", (10500, 10600)),
)
_PROF_BY_SHA = {p.reference_sha256: p for p in PROFILES}
_PROFS_BY_SW: dict[str, tuple[ReferenceProfile, ...]] = {}
for _p in PROFILES:
    _PROFS_BY_SW[_p.sw_id] = _PROFS_BY_SW.get(_p.sw_id, ()) + (_p,)


@dataclass(frozen=True)
class VerificationReport:
    ok: bool
    editable: bool
    repairable: bool
    layout_ok: bool
    boot_ok: bool
    app_ok: bool
    bypass_ok: bool
    size: int
    sha256: str
    ecu_id: str | None
    part_numbers: tuple[str, ...]
    sw_id: str | None
    code_rev: str | None
    checksum_layout: str | None
    checksum_offset: int | None
    checksum_byte: int | None
    boot_sum: int | None
    app_sum: int | None
    errors: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok, "editable": self.editable, "repairable": self.repairable,
            "layout_ok": self.layout_ok, "boot_ok": self.boot_ok, "app_ok": self.app_ok,
            "bypass_ok": self.bypass_ok, "size": self.size, "sha256": self.sha256,
            "ecu_id": self.ecu_id, "part_numbers": list(self.part_numbers),
            "sw_id": self.sw_id, "code_rev": self.code_rev,
            "checksum_layout": self.checksum_layout, "checksum_offset": self.checksum_offset,
            "checksum_byte": self.checksum_byte, "boot_sum": self.boot_sum,
            "app_sum": self.app_sum, "errors": list(self.errors),
        }


@dataclass(frozen=True)
class EditResult:
    output_bytes: bytes
    source_sha256: str
    output_sha256: str
    ecu_id: str
    sw_id: str
    code_rev: str
    checksum_layout: str
    checksum_offset: int
    old_checksum: int
    new_checksum: int
    changed_bytes: int
    applied_edits: tuple[dict[str, Any], ...]

    def metadata_dict(self) -> dict[str, Any]:
        return {
            "source_sha256": self.source_sha256, "output_sha256": self.output_sha256,
            "ecu_id": self.ecu_id, "sw_id": self.sw_id, "code_rev": self.code_rev,
            "checksum_layout": self.checksum_layout, "checksum_offset": self.checksum_offset,
            "old_checksum": self.old_checksum, "new_checksum": self.new_checksum,
            "changed_bytes": self.changed_bytes, "applied_edits": list(self.applied_edits),
            "flash_ready": False, "hardware_tested": False,
        }


def _match_revision(data: bytes) -> RevisionSpec | None:
    if len(data) not in VALID_SIZES:
        return None
    hdr = 0x7600 if len(data) == 49152 else 0x0000
    return _REV_BY_KEY.get((len(data), data[hdr + 1 : hdr + 9]))


def _read_axis(data: bytes, ax: AxisSpec) -> tuple[int, ...]:
    fmt = f"<{ax.count}{'B' if ax.elem_bytes == 1 else 'H'}"
    return struct.unpack_from(fmt, data, ax.address)


def _check_inline_rev_opcodes(data: bytes, spec: MapSpec) -> bool:
    o = spec.z_address
    return (
        data[o - 2 : o] == b"\x75\xc1"
        and data[o + 2 : o + 4] == b"\x7e\xbf"
        and data[o + 6 : o + 10] == bytes([spec.jcc_byte, 0x05, 0x75, 0xC1])
    )


def _read_inline_rev(data: bytes | bytearray, spec: MapSpec) -> tuple[int, int]:
    """Return ``(resume_raw, cut_raw)``."""
    assert spec.second_address is not None
    v0 = struct.unpack_from("<H", data, spec.z_address)[0]
    v1 = struct.unpack_from("<H", data, spec.second_address)[0]
    return (v1, v0) if spec.first_is_cut else (v0, v1)


def _write_inline_rev(buf: bytearray, spec: MapSpec, res_raw: int, cut_raw: int) -> None:
    assert spec.second_address is not None
    if spec.first_is_cut:
        struct.pack_into("<H", buf, spec.z_address, cut_raw)
        struct.pack_into("<H", buf, spec.second_address, res_raw)
    else:
        struct.pack_into("<H", buf, spec.z_address, res_raw)
        struct.pack_into("<H", buf, spec.second_address, cut_raw)


def verify_image(data: bytes) -> VerificationReport:
    sha = hashlib.sha256(data).hexdigest()
    if len(data) not in VALID_SIZES:
        return VerificationReport(
            False, False, False, False, False, False, False, len(data), sha,
            None, (), None, None, None, None, None, None, None,
            (f"expected 48/64/96 KiB M16C image, got {len(data)} bytes",),
        )
    rev = _match_revision(data)
    if rev is None:
        return VerificationReport(
            False, False, False, False, False, False, False, len(data), sha,
            None, (), None, None, None, None, None, None, None,
            ("unrecognized Honda Keihin M16C/R8C SW-ID",),
        )
    errors: list[str] = []
    if data[rev.boot_csum_xref : rev.boot_csum_xref + len(BOOT_CSUM_OPCODE)] != BOOT_CSUM_OPCODE:
        errors.append(f"boot checksum opcode anchor mismatch @0x{rev.boot_csum_xref:04X}")
    for ax in rev.axes:
        pat = rev.expected_eb4f(ax.address)
        if data[ax.xref : ax.xref + 8] != pat:
            errors.append(f"axis {ax.name} eb4f xref mismatch @0x{ax.xref:04X}")
            break
    if not errors:
        for spec in rev.maps:
            if spec.category in INLINE_REV_CATEGORIES:
                if not _check_inline_rev_opcodes(data, spec):
                    errors.append(f"inline rev opcode mismatch for {spec.name} @0x{spec.z_address:04X}")
                    break
            else:
                pat = rev.expected_eb4f(spec.z_address)
                if data[spec.xref : spec.xref + 8] != pat:
                    errors.append(f"map {spec.name} eb4f xref mismatch @0x{spec.xref:04X}")
                    break
    for ax in rev.axes:
        vals = _read_axis(data, ax)
        ok_mono = (
            all(vals[i] < vals[i + 1] for i in range(len(vals) - 1))
            if ax.strict
            else (all(vals[i] <= vals[i + 1] for i in range(len(vals) - 1)) and vals[0] < vals[-1])
        )
        if not ok_mono:
            errors.append(f"axis {ax.name} @0x{ax.address:04X} fails monotonicity")
    layout_ok = not errors
    bypass_ok = data[rev.boot_bypass_offset] == 0x00
    if not bypass_ok:
        errors.append(
            f"boot checksum-bypass byte @0x{rev.boot_bypass_offset:04X} is "
            f"0x{data[rev.boot_bypass_offset]:02X} (must be 0x00)"
        )
    boot_sum = sum(data[rev.boot_start : rev.boot_end]) & 0xFF
    boot_ok = boot_sum == 0
    if not boot_ok:
        errors.append(
            f"bootloader [0x{rev.boot_start:04X},0x{rev.boot_end:04X}) sum8 is "
            f"0x{boot_sum:02X} != 0x00"
        )
    app_sum = (sum(data) - boot_sum) & 0xFF
    eic_res = eic.verify_honda_keihin(data)
    eic_layout = eic_res.get("checksum_layout") if isinstance(eic_res, dict) else None
    if eic_layout != rev.checksum_layout:
        layout_ok = False
        errors.append(
            f"checksum layout mismatch: {eic_layout!r} (expected {rev.checksum_layout!r})"
        )
    app_ok = (
        app_sum == 0
        and isinstance(eic_res, dict)
        and bool(eic_res.get("ok"))
        and eic_layout == rev.checksum_layout
    )
    if not app_ok:
        errors.append(f"app sum8 is 0x{app_sum:02X} (expected 0x00)")

    exact = _PROF_BY_SHA.get(sha)
    pns = tuple(p.part_number for p in _PROFS_BY_SW.get(rev.sw_id, ()))
    ecu_id = exact.ecu_id if exact is not None else (pns[0] if len(pns) == 1 else rev.sw_id)
    repairable = layout_ok and boot_ok and bypass_ok
    editable = repairable and app_ok
    return VerificationReport(
        editable, editable, repairable, layout_ok, boot_ok, app_ok, bypass_ok,
        len(data), sha, ecu_id, pns, rev.sw_id, rev.code_rev,
        rev.checksum_layout, rev.checksum_offset, data[rev.checksum_offset],
        boot_sum, app_sum, tuple(errors),
    )


def inspect_image(
    data: bytes, path: str, *, map_name: str | None = None
) -> dict[str, Any]:
    rep = verify_image(data)
    if not rep.layout_ok or rep.sw_id is None:
        raise HondaKeihinM16cError("; ".join(rep.errors))
    rev = _match_revision(data)
    assert rev is not None
    if map_name is not None and map_name not in rev.map_by_name:
        raise HondaKeihinM16cError(f"unknown map {map_name!r} for {rev.sw_id}")
    axes_out = []
    for ax in rev.axes:
        raw_vals = list(_read_axis(data, ax))
        disp = (
            [_raw_to_rpm(v, rev.rpm_q16) for v in raw_vals]
            if ax.unit == "RPM"
            else ([round(v * 0.0976, 2) for v in raw_vals] if ax.unit == "%" else raw_vals)
        )
        axes_out.append({
            "name": ax.name, "address": ax.address, "count": ax.count,
            "elem_bytes": ax.elem_bytes, "unit": ax.unit, "raw": raw_vals, "values": disp,
        })
    maps_out = []
    for spec in rev.maps:
        if spec.category in INLINE_REV_CATEGORIES:
            r_raw, c_raw = _read_inline_rev(data, spec)
            disabled = r_raw >= DISABLED_RAW_THRESHOLD or c_raw >= DISABLED_RAW_THRESHOLD
            maps_out.append({
                "name": spec.name, "category": spec.category, "address": spec.z_address,
                "second_address": spec.second_address, "first_is_cut": spec.first_is_cut,
                "rows": 1, "cols": 2, "elem_bytes": 2, "unit": "RPM",
                "resume_raw": r_raw, "cut_raw": c_raw,
                "resume_rpm": None if disabled else _raw_to_rpm(r_raw, rev.rpm_q16),
                "cut_rpm": None if disabled else _raw_to_rpm(c_raw, rev.rpm_q16),
                "disabled": disabled, "raw_range": [min(r_raw, c_raw), max(r_raw, c_raw)],
                "xref": hex(spec.xref), "note": spec.note,
            })
            continue
        fmt = f"<{spec.cells}{'B' if spec.elem_bytes == 1 else 'H'}"
        vals = struct.unpack_from(fmt, data, spec.z_address)
        entry: dict[str, Any] = {
            "name": spec.name, "category": spec.category, "address": spec.z_address,
            "rows": spec.rows, "cols": spec.cols, "elem_bytes": spec.elem_bytes,
            "x_axis": spec.x_axis, "y_axis": spec.y_axis, "unit": spec.z_unit,
            "raw_range": [min(vals), max(vals)], "xref": hex(spec.xref), "note": spec.note,
        }
        if map_name == spec.name:
            entry["grid"] = [
                list(vals[r * spec.cols : (r + 1) * spec.cols]) for r in range(spec.rows)
            ]
        maps_out.append(entry)
    return {
        "writes_file": False, "path": path, "mcu": MCU, "rpm_q16": rev.rpm_q16,
        "verification": rep.as_dict(), "axes": axes_out, "maps": maps_out,
        "flash_ready": False, "hardware_tested": False, "upstream_source": UPSTREAM_SOURCE,
    }


def format_report(info: dict[str, Any]) -> str:
    v = info["verification"]
    lines = [
        f"Honda Keihin M16C/R8C ({v['ecu_id']}, SW {v['sw_id']}, {v['size']//1024} KiB)",
        f"  path: {info['path']}  sha256: {v['sha256']}",
        f"  ok={v['ok']} boot_ok={v['boot_ok']} app_ok={v['app_ok']} bypass_ok={v['bypass_ok']} "
        f"cs@0x{v['checksum_offset']:04X}=0x{v['checksum_byte']:02X} ({v['checksum_layout']})",
        f"  parts: {', '.join(v['part_numbers'])}",
    ]
    for m in info["maps"]:
        if m["category"] in INLINE_REV_CATEGORIES:
            st = "DISABLED" if m["disabled"] else f"{m['resume_rpm']}/{m['cut_rpm']} RPM"
            lines.append(
                f"  - {m['name']:18s} @0x{m['address']:04X}/0x{m['second_address']:04X} inline {st}"
            )
        else:
            lines.append(
                f"  - {m['name']:18s} @0x{m['address']:04X} {m['rows']}x{m['cols']} "
                f"u{m['elem_bytes']*8}le raw={m['raw_range'][0]}..{m['raw_range'][1]}"
            )
    return "\n".join(lines)


def apply_edits(
    data: bytes,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    allow_checksum_repair: bool = False,
) -> EditResult:
    if not isinstance(edits, list):
        raise HondaKeihinM16cError("edits must be a list")
    rep = verify_image(data)
    if expected_source_sha256 is not None and rep.sha256 != expected_source_sha256.lower():
        raise HondaKeihinM16cError(
            f"source SHA-256 mismatch: expected {expected_source_sha256}, got {rep.sha256}"
        )
    if not rep.repairable:
        raise HondaKeihinM16cError("image is not repairable: " + "; ".join(rep.errors))
    if not rep.app_ok and not allow_checksum_repair:
        raise HondaKeihinM16cError(
            "image app checksum is invalid; pass allow_checksum_repair=True to repair"
        )
    rev = _match_revision(data)
    assert rev is not None and rep.ecu_id is not None and rep.sw_id is not None and rep.code_rev

    buf = bytearray(data)
    applied: list[dict[str, Any]] = []
    touched_maps: set[str] = set()
    touched_cells: set[tuple[str, int, int]] = set()

    for idx, edit in enumerate(edits):
        if not isinstance(edit, dict):
            raise HondaKeihinM16cError(f"edit[{idx}] must be an object")
        kind = edit.get("kind")
        mname = edit.get("map")
        if not isinstance(mname, str) or mname not in rev.map_by_name:
            raise HondaKeihinM16cError(f"edit[{idx}]: unknown map {mname!r}")
        spec = rev.map_by_name[mname]
        if kind == "scale":
            if spec.category not in SCALE_CATEGORIES:
                raise HondaKeihinM16cError(f"scale not permitted on {mname}")
            if mname in touched_maps or any(c[0] == mname for c in touched_cells):
                raise HondaKeihinM16cError(f"conflicting edits on {mname}")
            pct = edit.get("pct")
            if isinstance(pct, bool) or not isinstance(pct, (int, float)) or not math.isfinite(pct):
                raise HondaKeihinM16cError(f"edit[{idx}]: invalid pct")
            if abs(pct) > SCALE_PCT_MAX:
                raise HondaKeihinM16cError(f"edit[{idx}]: pct {pct} exceeds +-{SCALE_PCT_MAX}%")
            factor = 1.0 + pct / 100.0
            for c in range(spec.cells):
                o = spec.z_address + c * 2
                old = struct.unpack_from("<H", buf, o)[0]
                struct.pack_into("<H", buf, o, max(0, min(FUEL_U16_MAX_RAW, int(round(old * factor)))))
            touched_maps.add(mname)
            applied.append({"kind": "scale", "map": mname, "pct": float(pct)})
        elif kind == "offset":
            if spec.category not in OFFSET_CATEGORIES:
                raise HondaKeihinM16cError(f"offset not permitted on {mname}")
            if mname in touched_maps or any(c[0] == mname for c in touched_cells):
                raise HondaKeihinM16cError(f"conflicting edits on {mname}")
            delta = edit.get("delta_raw")
            if isinstance(delta, bool) or not isinstance(delta, int):
                raise HondaKeihinM16cError(f"edit[{idx}]: delta_raw must be int")
            if abs(delta) > IGN_U8_DELTA_MAX:
                raise HondaKeihinM16cError(
                    f"edit[{idx}]: delta_raw {delta} exceeds +-{IGN_U8_DELTA_MAX}"
                )
            for c in range(spec.cells):
                o = spec.z_address + c
                buf[o] = max(0, min(IGN_U8_MAX_RAW, buf[o] + delta))
            touched_maps.add(mname)
            applied.append({"kind": "offset", "map": mname, "delta_raw": delta})
        elif kind == "cell":
            if spec.category not in (SCALE_CATEGORIES | OFFSET_CATEGORIES):
                raise HondaKeihinM16cError(f"cell edit not permitted on {mname}")
            if mname in touched_maps:
                raise HondaKeihinM16cError(f"conflicting edits on {mname}")
            row, col, raw_v = edit.get("row"), edit.get("col"), edit.get("raw")
            if any(isinstance(x, bool) or not isinstance(x, int) for x in (row, col, raw_v)):
                raise HondaKeihinM16cError(f"edit[{idx}]: row/col/raw must be ints")
            assert isinstance(row, int) and isinstance(col, int) and isinstance(raw_v, int)
            if not (0 <= row < spec.rows and 0 <= col < spec.cols):
                raise HondaKeihinM16cError(f"edit[{idx}]: cell ({row},{col}) out of bounds")
            if (mname, row, col) in touched_cells:
                raise HondaKeihinM16cError(f"edit[{idx}]: duplicate cell ({row},{col})")
            o = spec.z_address + (row * spec.cols + col) * spec.elem_bytes
            old = buf[o] if spec.elem_bytes == 1 else struct.unpack_from("<H", buf, o)[0]
            if spec.category in SCALE_CATEGORIES:
                margin = max(CELL_SMALL_ABS_MARGIN, int(math.ceil(old * SCALE_PCT_MAX / 100.0)))
                if not (0 <= raw_v <= FUEL_U16_MAX_RAW) or abs(raw_v - old) > margin:
                    raise HondaKeihinM16cError(
                        f"edit[{idx}]: fuel raw {raw_v} outside {old}+-{margin}"
                    )
                struct.pack_into("<H", buf, o, raw_v)
            else:
                if not (0 <= raw_v <= IGN_U8_MAX_RAW) or abs(raw_v - old) > IGN_U8_DELTA_MAX:
                    raise HondaKeihinM16cError(
                        f"edit[{idx}]: ign raw {raw_v} outside {old}+-{IGN_U8_DELTA_MAX}"
                    )
                buf[o] = raw_v
            touched_cells.add((mname, row, col))
            applied.append({"kind": "cell", "map": mname, "row": row, "col": col, "raw": raw_v})
        elif kind == "rev_limit":
            if spec.category not in INLINE_REV_CATEGORIES:
                raise HondaKeihinM16cError(f"rev_limit not permitted on {mname}")
            if mname in touched_maps:
                raise HondaKeihinM16cError(f"conflicting edits on {mname}")
            old_r, old_c = _read_inline_rev(buf, spec)
            if spec.category == "rev_limit_aux" and (
                old_r >= DISABLED_RAW_THRESHOLD or old_c >= DISABLED_RAW_THRESHOLD
            ):
                raise HondaKeihinM16cError(f"{mname} is disabled in stock calibration")
            res_rpm, cut_rpm = edit.get("resume_rpm"), edit.get("cut_rpm")
            if any(isinstance(x, bool) or not isinstance(x, int) for x in (res_rpm, cut_rpm)):
                raise HondaKeihinM16cError(f"edit[{idx}]: resume_rpm/cut_rpm must be ints")
            assert isinstance(res_rpm, int) and isinstance(cut_rpm, int)
            if not (REV_MIN_RPM <= res_rpm < cut_rpm <= REV_MAX_RPM):
                raise HondaKeihinM16cError(
                    f"edit[{idx}]: rev_limit {res_rpm}/{cut_rpm} outside {REV_MIN_RPM}..{REV_MAX_RPM}"
                )
            if cut_rpm - res_rpm < REV_MIN_HYST_RPM:
                raise HondaKeihinM16cError(
                    f"edit[{idx}]: hysteresis {cut_rpm - res_rpm} < {REV_MIN_HYST_RPM} RPM"
                )
            old_r_rpm = _raw_to_rpm(old_r, rev.rpm_q16)
            old_c_rpm = _raw_to_rpm(old_c, rev.rpm_q16)
            if abs(res_rpm - old_r_rpm) > REV_DELTA_MAX_RPM or abs(cut_rpm - old_c_rpm) > REV_DELTA_MAX_RPM:
                raise HondaKeihinM16cError(
                    f"edit[{idx}]: rev_limit delta exceeds +-{REV_DELTA_MAX_RPM} RPM"
                )
            nr, nc = _rpm_to_raw(res_rpm, rev.rpm_q16), _rpm_to_raw(cut_rpm, rev.rpm_q16)
            _write_inline_rev(buf, spec, nr, nc)
            touched_maps.add(mname)
            applied.append({
                "kind": "rev_limit", "map": mname,
                "resume_rpm": res_rpm, "cut_rpm": cut_rpm, "resume_raw": nr, "cut_raw": nc,
            })
        else:
            raise HondaKeihinM16cError(f"edit[{idx}]: unsupported kind {kind!r}")

    out = data if (bytes(buf) == data and rep.app_ok) else eic.repair_honda_keihin(bytes(buf))
    if out[rev.boot_start : rev.boot_end] != data[rev.boot_start : rev.boot_end]:
        raise HondaKeihinM16cError("internal guard: bootloader bytes changed")
    if not verify_image(out).ok:
        raise HondaKeihinM16cError("internal guard: repaired output failed verification")

    changed = sum(1 for a, b in zip(data, out) if a != b)
    return EditResult(
        out, rep.sha256, hashlib.sha256(out).hexdigest(), rep.ecu_id, rep.sw_id, rev.code_rev,
        rev.checksum_layout, rev.checksum_offset, data[rev.checksum_offset],
        out[rev.checksum_offset], changed, tuple(applied),
    )


def export_xdf(data: bytes, *, title: str | None = None) -> str:
    rep = verify_image(data)
    if not rep.layout_ok:
        raise HondaKeihinM16cError("; ".join(rep.errors))
    rev = _match_revision(data)
    assert rev is not None
    rpm_eq = "X*18000/65536" if rev.rpm_q16 else "X"
    deftitle = title or f"Honda Keihin M16C {rep.ecu_id} ({rev.sw_id})"
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<XDFFORMAT version="1.60">',
        "  <XDFHEADER>",
        f"    <deftitle>{xml_escape(deftitle)}</deftitle>",
        "    <description>Clean-room M16C/R8C definition (offline only; "
        "hardware_tested=false). Repair byte-sum checksum via GuzziOnBoard.</description>",
        '    <BASEOFFSET offset="0" subtract="0" />',
        '    <DEFAULTS datasizeinbits="16" sigdigits="2" outputtype="1" '
        'signed="0" lsbfirst="1" float="0" />',
        f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{rev.flash_size:X}" '
        f'regionflags="0x0" name="Binary File" desc="{rev.flash_size//1024} KiB M16C readout" />',
        "  </XDFHEADER>",
    ]
    cid = 0x2000
    for idx, spec in enumerate(rev.maps, start=1):
        if spec.category in INLINE_REV_CATEGORIES:
            r_raw, c_raw = _read_inline_rev(data, spec)
            if spec.category == "rev_limit_aux" and (
                r_raw >= DISABLED_RAW_THRESHOLD or c_raw >= DISABLED_RAW_THRESHOLD
            ):
                continue
            assert spec.second_address is not None
            pairs = (
                ((spec.z_address, "cut"), (spec.second_address, "resume"))
                if spec.first_is_cut
                else ((spec.z_address, "resume"), (spec.second_address, "cut"))
            )
            for addr, lbl in pairs:
                cid += 1
                lines.extend([
                    f'  <XDFCONSTANT uniqueid="0x{cid:X}">',
                    f"    <title>{spec.name}_{lbl}</title>",
                    f'    <EMBEDDEDDATA mmedtypeflags="0x02" mmedaddress="0x{addr:X}" '
                    'mmedelementsizebits="16" mmedmajorstridebits="0" mmedminorstridebits="0" />',
                    "    <units>RPM</units>",
                    f'    <MATH equation="{rpm_eq}"><VAR id="X" /></MATH>',
                    "  </XDFCONSTANT>",
                ])
            continue
        assert spec.x_axis is not None and spec.y_axis is not None
        xax = rev.axis_by_name[spec.x_axis]
        yax = rev.axis_by_name[spec.y_axis]
        x_eq = "X*0.0976" if xax.unit == "%" else "X"
        x_tf = 'mmedtypeflags="0x02" ' if xax.elem_bytes == 2 else ""
        z_eq = "X/1000" if spec.category in SCALE_CATEGORIES else "X*0.3572-15.72"
        z_tf = 'mmedtypeflags="0x02" ' if spec.elem_bytes == 2 else ""
        lines.extend([
            f'  <XDFTABLE uniqueid="0x{0x1000 + idx:X}">',
            f"    <title>{spec.name}</title>",
            f"    <description>{xml_escape(spec.note)}</description>",
            '    <XDFAXIS id="x" uniqueid="0x0">',
            f'      <EMBEDDEDDATA {x_tf}mmedaddress="0x{xax.address:X}" '
            f'mmedelementsizebits="{xax.elem_bytes * 8}" mmedcolcount="{xax.count}" '
            f'mmedmajorstridebits="0" mmedminorstridebits="0" />',
            f"      <indexcount>{xax.count}</indexcount>",
            f"      <units>{xax.unit}</units>",
            f'      <MATH equation="{x_eq}"><VAR id="X" /></MATH>',
            "    </XDFAXIS>",
            '    <XDFAXIS id="y" uniqueid="0x0">',
            f'      <EMBEDDEDDATA mmedtypeflags="0x02" mmedaddress="0x{yax.address:X}" '
            f'mmedelementsizebits="16" mmedrowcount="{yax.count}" '
            f'mmedmajorstridebits="0" mmedminorstridebits="0" />',
            f"      <indexcount>{yax.count}</indexcount>",
            "      <units>RPM</units>",
            f'      <MATH equation="{rpm_eq}"><VAR id="X" /></MATH>',
            "    </XDFAXIS>",
            '    <XDFAXIS id="z">',
            f'      <EMBEDDEDDATA {z_tf}mmedaddress="0x{spec.z_address:X}" '
            f'mmedelementsizebits="{spec.elem_bytes * 8}" mmedrowcount="{spec.rows}" '
            f'mmedcolcount="{spec.cols}" mmedmajorstridebits="0" mmedminorstridebits="0" />',
            f"      <units>{spec.z_unit}</units>",
            f'      <MATH equation="{z_eq}"><VAR id="X" /></MATH>',
            "    </XDFAXIS>",
            "  </XDFTABLE>",
        ])
    lines.append("</XDFFORMAT>\n")
    return "\n".join(lines)
