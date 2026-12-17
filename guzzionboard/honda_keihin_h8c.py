"""Clean-room offline editor for Honda Keihin H8C (H8/300H, 56 KiB) ECUs.

Covers 7 verified external 56 KiB (``0xE000``) big-endian **Renesas H8/300H**
("Keihin H8C") stock readouts across 2 firmware layouts and 6 SW-IDs:

* ``h8c_56k`` (5 bins, 4 SW-IDs, active 56 KiB, independent 4 KiB bootloader
  ``[0x0000, 0x1000)`` with ``sum8 == 0``, bypass ``@0x0FFE == 0``, pad
  ``@0x0FFF = 0x51``, app checksum ``@0xDFEF`` / SW-ID ``@0xDFF0``):
  ``KPPS101 `` (``38770-KPP-602``, ``38770-KPP-N02``, CBR150R),
  ``KPPP206 `` (``38770-KPP-T03``, CBR150R),
  ``KYJA203 `` (``38770-KYJ-922``, CBR250R MC41), and
  ``KYTA101 `` (``38770-KYT-901``, Scoopy i 110).
* ``h8c_32k_in_56k`` (2 bins, 2 SW-IDs, active 32 KiB ``[0x0000, 0x8000)``,
  independent 2 KiB bootloader ``[0x0000, 0x0800)`` with ``sum8 == 0``,
  bypass ``@0x07FE == 0``, app checksum ``@0x7FEF`` / SW-ID ``@0x7FF0``):
  ``KYLG102 `` (``38770-KYL-T01``, Wave 125i AFS125, pad ``@0x07FF = 0x11``,
  ``@0x07FD = 0x00``, upper ``[0x8000, 0xE000)`` erased ``0xFF``) and
  ``KWWA101 `` (``38770-KWW-601``, Wave 110i S3, pad ``@0x07FF = 0x13``,
  ``@0x07FD = 0xFF``, ``[0x8000, 0xD400)`` erased ``0xFF``, plus resident
  read-only 3 KiB flash-loader stub ``[0xD400, 0xE000)`` with independent
  ``sum8 == 0`` verified by ``jsr @0x01EC`` at boot ``0x016C..0x0180``).

Note: :mod:`guzzionboard.ecu_image_checksums` names these two checksum layouts
``m16c-cal-tail-0xdfef`` and ``m16c-cal-tail-0x7fef`` for historical reasons;
the actual MCU reset vector (``0x0082``) and instruction stream are big-endian
Renesas H8/300H (Keihin H8C), not M16C.

Offline only (``flash_ready = false``, ``hardware_tested = false``). No
proprietary binaries or XDFs are bundled; users supply their own raw 56 KiB
``.bin`` readout.
"""
from __future__ import annotations

import hashlib
import math
import struct
from dataclasses import dataclass, field
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from . import ecu_image_checksums as eic

FLASH_SIZE = 57344  # 56 KiB (0xE000)
TAIL_SUFFIX = bytes.fromhex("0000ffffffffaaaa")
MCU = "Renesas H8/300H (Keihin H8C, 56 KiB / 32 KiB-in-56 KiB flash, big-endian)"
RPM_Q16_SCALE = 18000.0 / 65536.0

UPSTREAM_SOURCES: tuple[str, ...] = (
    "AlexKovalevich/HondaECU@db0a6cb8e516aac2406a231380c93e258c722b7c (GPL-3.0)",
    "kaivyy/ApexECUVault@9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b (MIT)",
    "aeaphichart/HondaECU-1@b59ae98baf092def23d7c34d5ef5f43bd6aba952 (GPL-3.0)",
    "sirisakboy/file@185ce1830d3e48999bb71e2596a7a4661d9fef65 (no license declared; "
    "38770-KWW-601 KWWA101 verified externally under standing research policy, none bundled)",
)
UPSTREAM_SOURCE = "; ".join(UPSTREAM_SOURCES) + "; no binaries bundled; clean-room H8/300H"

SCALE_PCT_MAX = 15.0
CELL_SMALL_ABS_MARGIN = 20
FUEL_U16_MAX_RAW = 65535
IGN_U8_DELTA_MAX = 12
IGN_U8_MAX_RAW = 255
REV_MIN_RPM = 5000
REV_MAX_RPM = 14500
REV_DELTA_MAX_RPM = 1200
REV_MIN_HYST_RPM = 50

SCALE_CATEGORIES = frozenset({"fuel_map", "fuel_tps"})
OFFSET_CATEGORIES = frozenset({"ign"})
PAIR_CATEGORIES = frozenset({"rev_limit_main"})


class HondaKeihinH8cError(ValueError):
    """Raised when an H8C image, layout check, or edit request is invalid."""


def _rpm_to_q16(rpm: int) -> int:
    return max(0, min(65535, int(round(rpm * 65536.0 / 18000.0))))


def _q16_to_rpm(raw: int) -> float:
    return round(raw * RPM_Q16_SCALE, 1)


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
    xref: str

    @property
    def cells(self) -> int:
        return self.rows * self.cols

    @property
    def byte_size(self) -> int:
        return self.cells * self.elem_bytes


@dataclass(frozen=True)
class RevisionSpec:
    code_rev: str
    layout_family: str
    sw_id_raw: bytes
    boot_end: int
    boot_bypass_offset: int
    boot_csum_offset: int
    active_end: int
    checksum_offset: int
    checksum_layout: str
    unused_ff_span: tuple[int, int] | None
    axes: tuple[AxisSpec, ...]
    maps: tuple[MapSpec, ...]
    code_words: tuple[tuple[int, int], ...]
    csum_note: str
    aux_boot_flag_offset: int | None = None
    aux_boot_span: tuple[int, int] | None = None
    axis_by_name: dict[str, AxisSpec] = field(init=False, repr=False)
    map_by_name: dict[str, MapSpec] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "axis_by_name", {a.name: a for a in self.axes})
        object.__setattr__(self, "map_by_name", {m.name: m for m in self.maps})

    @property
    def sw_id(self) -> str:
        return self.sw_id_raw.decode("ascii").rstrip(" \x00")


@dataclass(frozen=True)
class ReferenceProfile:
    ecu_id: str
    part_number: str
    sw_id: str
    model: str
    years: str
    displacement: str
    ecm_id: str | None
    source_repo: str
    reference_sha256: str
    reference_md5: str
    stock_checksum: int
    stock_rev_rpm: tuple[int, int]


def _axes_56k() -> tuple[AxisSpec, ...]:
    return (
        AxisSpec("rpm_29", 0xA004, 29, 2, "RPM"),
        AxisSpec("tps_22", 0xA03E, 22, 2, "%"),
        AxisSpec("map_22", 0xA06A, 22, 1, "raw"),
    )


def _maps_56k(*, ign_alt_xref: str | None) -> tuple[MapSpec, ...]:
    items = [
        MapSpec(
            "fuel_map", "fuel_map", 0xA080, 29, 22, 2, "map_22", "rpm_29", "ms",
            "MAP/IAP speed-density base fuel table (29x22 u16be, X/1000 ms).", "0xA080",
        ),
        MapSpec(
            "fuel_tps", "fuel_tps", 0xA57C, 29, 22, 2, "tps_22", "rpm_29", "ms",
            "TPS alpha-N base fuel table (29x22 u16be, X/1000 ms).", "0xA57C",
        ),
        MapSpec(
            "ign_main", "ign", 0xAA78, 29, 22, 1, "tps_22", "rpm_29", "raw",
            "Main ignition timing map (29x22 u8, raw ECU counts; exact crank-angle offset varies).",
            "0xAA78",
        ),
    ]
    if ign_alt_xref is not None:
        items.append(
            MapSpec(
                "ign_alt", "ign", 0xACF6, 29, 22, 1, "tps_22", "rpm_29", "raw",
                "Secondary/neutral ignition timing map (29x22 u8, raw ECU counts).", ign_alt_xref,
            )
        )
    items.append(
        MapSpec(
            "rev_limit_main", "rev_limit_main", 0xB582, 1, 2, 2, None, None, "RPM",
            "Main fuel+spark rev limiter [resume, cut] in Q16 RPM (X * 18000 / 65536).", "0xB582",
        )
    )
    return tuple(items)


def _axes_32k() -> tuple[AxisSpec, ...]:
    return (
        AxisSpec("rpm_26", 0x6504, 26, 2, "RPM"),
        AxisSpec("tps_18", 0x6538, 18, 2, "%"),
        AxisSpec("map_18", 0x655C, 18, 1, "raw"),
    )


def _maps_32k() -> tuple[MapSpec, ...]:
    return (
        MapSpec(
            "fuel_map", "fuel_map", 0x656E, 26, 18, 2, "map_18", "rpm_26", "ms",
            "MAP/IAP speed-density base fuel table (26x18 u16be, X/1000 ms).", "0x2EDE",
        ),
        MapSpec(
            "fuel_tps", "fuel_tps", 0x6916, 26, 18, 2, "tps_18", "rpm_26", "ms",
            "TPS alpha-N base fuel table (26x18 u16be, X/1000 ms).", "0x2EF6",
        ),
        MapSpec(
            "ign_main", "ign", 0x6CBE, 26, 18, 1, "tps_18", "rpm_26", "raw",
            "Main ignition timing map (26x18 u8, raw ECU counts).", "0x3E5E",
        ),
        MapSpec(
            "ign_alt", "ign", 0x6E92, 26, 18, 1, "tps_18", "rpm_26", "raw",
            "Secondary/neutral ignition timing map (26x18 u8, raw ECU counts).", "0x3E68",
        ),
        MapSpec(
            "rev_limit_main", "rev_limit_main", 0x7166, 1, 2, 2, None, None, "RPM",
            "Main fuel+spark rev limiter [resume, cut] in Q16 RPM (X * 18000 / 65536).",
            "0x34D0/0x3E16",
        ),
    )


_CSUM_56K = (
    "Independent read-only 4 KiB boot sum [0x0000,0x1000)==0 (bsr 0x01C4 from 0x015C, "
    "boot bypass @0x0FFE==0, pad @0x0FFF=0x51, fault 0xC300 -> 0x0046); app checks "
    "0xDFFE==0xAAAA and periodic sum8 [0x1000,0xE000)==0 (pad @0xDFEF, fault 0xC300)."
)
_CSUM_32K = (
    "Independent read-only 2 KiB boot sum [0x0000,0x0800)==0 (bsr 0x01EC from 0x015C, "
    "boot bypass @0x07FE==0, pad @0x07FF=0x11, fault 0xC300); active app [0x0800,0x8000)==0 "
    "(pad @0x7FEF, 0x7FFE==0xAAAA, periodic fault 0xC300 @0x481C); [0x8000,0xE000) erased 0xFF."
)

_KPPS_CW: tuple[tuple[int, int], ...] = (
    (0x0082, 0x7A070000), (0x015C, 0x79060000), (0x01E8, 0x7900C300),
    (0x3934, 0x7905A004), (0x39F8, 0x7905A03E), (0x3A78, 0x7905A06A),
    (0x3D8A, 0x7906A080), (0x3DA2, 0x7906A57C),
    (0x42FA, 0x6B01B582), (0x4308, 0x6B01B584),
    (0x4DDA, 0x7905AA78), (0x4DE4, 0x7905ACF6), (0x5E9E, 0x7900C300),
)

REVISIONS: tuple[RevisionSpec, ...] = (
    RevisionSpec(
        "kpps101", "h8c_56k", b"KPPS101 ", 0x1000, 0x0FFE, 0x0FFF, 0xE000, 0xDFEF,
        "m16c-cal-tail-0xdfef", (0xAF74, 0xB1F2), _axes_56k(), _maps_56k(ign_alt_xref="0x4DE4"),
        _KPPS_CW, _CSUM_56K,
    ),
    RevisionSpec(
        "kppp206", "h8c_56k", b"KPPP206 ", 0x1000, 0x0FFE, 0x0FFF, 0xE000, 0xDFEF,
        "m16c-cal-tail-0xdfef", (0xAF74, 0xB1F2), _axes_56k(), _maps_56k(ign_alt_xref="0x4DE4"),
        _KPPS_CW, _CSUM_56K,
    ),
    RevisionSpec(
        "kyja203", "h8c_56k", b"KYJA203 ", 0x1000, 0x0FFE, 0x0FFF, 0xE000, 0xDFEF,
        "m16c-cal-tail-0xdfef", (0xAF74, 0xB1F2), _axes_56k(), _maps_56k(ign_alt_xref="0x4F62"),
        (
            (0x0082, 0x7A070000), (0x015C, 0x79060000), (0x01E8, 0x7900C300),
            (0x3948, 0x7905A004), (0x3A0C, 0x7905A03E), (0x3A8C, 0x7905A06A),
            (0x3D9E, 0x7906A080), (0x3DB6, 0x7906A57C),
            (0x4382, 0x6B01B582), (0x4390, 0x6B01B584),
            (0x4F58, 0x7905AA78), (0x4F62, 0x7905ACF6), (0x603A, 0x7900C300),
        ),
        _CSUM_56K,
    ),
    RevisionSpec(
        "kyta101", "h8c_56k", b"KYTA101 ", 0x1000, 0x0FFE, 0x0FFF, 0xE000, 0xDFEF,
        "m16c-cal-tail-0xdfef", (0xAF74, 0xB1F2), _axes_56k(), _maps_56k(ign_alt_xref=None),
        (
            (0x0082, 0x7A070000), (0x015C, 0x79060000), (0x01E8, 0x7900C300),
            (0x35F2, 0x7905A004), (0x3748, 0x7905A03E), (0x37CE, 0x7905A06A),
            (0x3A0A, 0x7906A080), (0x3A22, 0x7906A57C),
            (0x3EE4, 0x6B01B582), (0x3EF2, 0x6B01B584),
            (0x4A9E, 0x7905AA78), (0x5BDC, 0x7900C300),
        ),
        _CSUM_56K,
    ),
    RevisionSpec(
        "kylg102", "h8c_32k_in_56k", b"KYLG102 ", 0x0800, 0x07FE, 0x07FF, 0x8000, 0x7FEF,
        "m16c-cal-tail-0x7fef", None, _axes_32k(), _maps_32k(),
        (
            (0x0082, 0x7A070000), (0x015C, 0x79060000), (0x0210, 0x7900C300),
            (0x2A88, 0x79056504), (0x2BDE, 0x79056538), (0x2C5C, 0x7905655C),
            (0x2EDE, 0x7906656E), (0x2EF6, 0x79066916),
            (0x34D0, 0x6B017166), (0x34DE, 0x6B017168),
            (0x3E5E, 0x79056CBE), (0x3E68, 0x79056E92), (0x481C, 0x7900C300),
        ),
        _CSUM_32K,
    ),
    RevisionSpec(
        "kwwa101", "h8c_32k_in_56k", b"KWWA101 ", 0x0800, 0x07FE, 0x07FF, 0x8000, 0x7FEF,
        "m16c-cal-tail-0x7fef", None, _axes_32k(), _maps_32k(),
        (
            (0x0082, 0x7A070000), (0x015C, 0x79060000), (0x016C, 0x6A0807FD),
            (0x0174, 0x7906D400), (0x0178, 0x7905E000), (0x0180, 0x5E0001EC),
            (0x0210, 0x7900C300),
            (0x2A88, 0x79056504), (0x2BDE, 0x79056538), (0x2C5C, 0x7905655C),
            (0x2EDE, 0x7906656E), (0x2EF6, 0x79066916),
            (0x34D0, 0x6B017166), (0x34DE, 0x6B017168),
            (0x3E5E, 0x79056CBE), (0x3E68, 0x79056E92), (0x481C, 0x7900C300),
        ),
        _CSUM_32K
        + " KWWA101 also carries a resident read-only 3 KiB K-Line flash loader at "
        "[0xD400,0xE000) (entry 0x00DAD4, pad @0xDFFF=0xDF), enabled by @0x07FD==0xFF "
        "and independently checked by jsr @0x01EC at boot 0x016C..0x0180; "
        "[0x8000,0xD400) is erased 0xFF.",
        aux_boot_flag_offset=0x07FD,
        aux_boot_span=(0xD400, 0xE000),
    ),
)

_REV_BY_SW = {r.sw_id_raw: r for r in REVISIONS}

PROFILES: tuple[ReferenceProfile, ...] = (
    ReferenceProfile(
        "38770-KPP-602", "38770-KPP-602", "KPPS101", "Honda CBR150R", "2011-2013", "149",
        None, "HondaECU@db0a6cb8 (GPL-3.0)",
        "093ffd88372150f7e728c15bc60b64df8f6623389f956690b0799f9bbd0de889",
        "1353ef8c9d307d5d505ce52cdc96f419", 0xF3, (11300, 11500),
    ),
    ReferenceProfile(
        "38770-KPP-N02", "38770-KPP-N02", "KPPS101", "Honda CBR150R", "2011-2013", "149",
        None, "HondaECU@db0a6cb8 (GPL-3.0)",
        "6608c3ba2af7cf8a82fe11799233d1c4d31c2ddeea907f7f9ef9ce49b26dc3a7",
        "4e0df92ab66f570fdfb94835d6c81494", 0xFD, (11300, 11500),
    ),
    ReferenceProfile(
        "38770-KPP-T03", "38770-KPP-T03", "KPPP206", "Honda CBR150R", "2011-2014", "149",
        None, "HondaECU@db0a6cb8 (GPL-3.0)",
        "b5629a26870fd7f29084fff7cd6140e1cb31016adeeed8339367fa83c157a284",
        "14abcbc6aafdd507d209d7e9975271e6", 0x03, (11300, 11500),
    ),
    ReferenceProfile(
        "38770-KYJ-922", "38770-KYJ-922", "KYJA203", "Honda CBR250R (MC41)", "2011-2013", "249",
        None, "HondaECU@db0a6cb8 (GPL-3.0)",
        "dcf710d07cf9f8bb4c4c900d502b20fc615583dd610d5fe53ed44a428e1c0224",
        "b9a77380a4a987b72f3d9eceabc5c0e4", 0xEE, (10300, 10500),
    ),
    ReferenceProfile(
        "38770-KYT-901", "38770-KYT-901", "KYTA101", "Honda Scoopy i 110 (ACD110)", "2011-2012",
        "108", None, "ApexECUVault@9fb8f2f5 (MIT)",
        "f1b5a06431ec6b3b68f1443e6c27a25ba5fbd82af08a1a8bbecc79e59af25812",
        "2c4b1f41ef4bb9d110cc2feaa8a6f744", 0x5B, (9550, 9650),
    ),
    ReferenceProfile(
        "38770-KYL-T01", "38770-KYL-T01", "KYLG102", "Honda Wave 125i (AFS125)", "2010-2011",
        "125", None, "ApexECUVault@9fb8f2f5 (MIT)",
        "6fd4a88678f38348d7494be04ab3ae122b3ae4df2e6fb65c5fde4a1ec79a384f",
        "49083bb3b77b24bf3315f20210305ef9", 0xB6, (9600, 9800),
    ),
    ReferenceProfile(
        "38770-KWW-601", "38770-KWW-601", "KWWA101", "Honda Wave 110i S3 (AFS110)", "2009-2010",
        "109", None, "sirisakboy/file@185ce183 (unlicensed; none bundled)",
        "4fdd8c34ccd9ebef73f38228f56c3dd9886635f4b6963bd908b53906cf090d50",
        "dc6c0978a22b3e31406b50b94140619e", 0xE3, (9800, 10000),
    ),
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
            "ok": self.ok,
            "editable": self.editable,
            "repairable": self.repairable,
            "layout_ok": self.layout_ok,
            "boot_ok": self.boot_ok,
            "app_ok": self.app_ok,
            "bypass_ok": self.bypass_ok,
            "size": self.size,
            "sha256": self.sha256,
            "ecu_id": self.ecu_id,
            "part_numbers": list(self.part_numbers),
            "sw_id": self.sw_id,
            "code_rev": self.code_rev,
            "checksum_layout": self.checksum_layout,
            "checksum_offset": self.checksum_offset,
            "checksum_byte": self.checksum_byte,
            "boot_sum": self.boot_sum,
            "app_sum": self.app_sum,
            "errors": list(self.errors),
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
            "source_sha256": self.source_sha256,
            "output_sha256": self.output_sha256,
            "ecu_id": self.ecu_id,
            "sw_id": self.sw_id,
            "code_rev": self.code_rev,
            "checksum_layout": self.checksum_layout,
            "checksum_offset": self.checksum_offset,
            "old_checksum": self.old_checksum,
            "new_checksum": self.new_checksum,
            "changed_bytes": self.changed_bytes,
            "applied_edits": list(self.applied_edits),
            "flash_ready": False,
            "hardware_tested": False,
        }


def _match_revision(data: bytes) -> RevisionSpec | None:
    if len(data) != FLASH_SIZE:
        return None
    for cs_off in (0xDFEF, 0x7FEF):
        sw_raw = data[cs_off + 1 : cs_off + 9]
        rev = _REV_BY_SW.get(sw_raw)
        if rev is not None and rev.checksum_offset == cs_off:
            return rev
    return None


def _read_axis(data: bytes, ax: AxisSpec) -> tuple[int, ...]:
    fmt = f">{ax.count}{'B' if ax.elem_bytes == 1 else 'H'}"
    return struct.unpack_from(fmt, data, ax.address)


def verify_image(data: bytes) -> VerificationReport:
    sha = hashlib.sha256(data).hexdigest()
    if len(data) != FLASH_SIZE:
        return VerificationReport(
            False, False, False, False, False, False, False, len(data), sha,
            None, (), None, None, None, None, None, None, None,
            (f"expected {FLASH_SIZE} bytes (56 KiB H8C), got {len(data)}",),
        )
    rev = _match_revision(data)
    if rev is None:
        return VerificationReport(
            False, False, False, False, False, False, False, len(data), sha,
            None, (), None, None, None, None, None, None, None,
            ("unrecognized Honda Keihin H8C SW-ID at 0xDFF0 / 0x7FF0",),
        )
    errors: list[str] = []
    tail = data[rev.checksum_offset + 9 : rev.active_end]
    if tail != TAIL_SUFFIX:
        errors.append(f"tail suffix mismatch at 0x{rev.checksum_offset + 9:04X}")
    if rev.active_end < FLASH_SIZE:
        erased_end = rev.aux_boot_span[0] if rev.aux_boot_span is not None else FLASH_SIZE
        if any(b != 0xFF for b in data[rev.active_end:erased_end]):
            errors.append(
                f"non-0xFF bytes in erased padding [0x{rev.active_end:04X},0x{erased_end:04X})"
            )
    if rev.aux_boot_flag_offset is not None and data[rev.aux_boot_flag_offset] != 0xFF:
        errors.append(
            f"aux loader flag @0x{rev.aux_boot_flag_offset:04X} is "
            f"0x{data[rev.aux_boot_flag_offset]:02X} (expected 0xFF)"
        )
    if rev.unused_ff_span is not None:
        lo, hi = rev.unused_ff_span
        if any(b != 0xFF for b in data[lo:hi]):
            errors.append(f"non-0xFF bytes in unused map slot [0x{lo:04X},0x{hi:04X})")
    for off, word in rev.code_words:
        got = struct.unpack_from(">I", data, off)[0]
        if got != word:
            errors.append(f"H8/300H anchor mismatch @0x{off:04X}: got 0x{got:08X} != 0x{word:08X}")
            break
    for ax in rev.axes:
        vals = _read_axis(data, ax)
        if not all(vals[i] < vals[i + 1] for i in range(len(vals) - 1)):
            errors.append(f"axis {ax.name} @0x{ax.address:04X} is not strictly increasing")
    layout_ok = not errors
    bypass_ok = data[rev.boot_bypass_offset] == 0x00
    if not bypass_ok:
        errors.append(
            f"boot checksum-bypass byte @0x{rev.boot_bypass_offset:04X} is "
            f"0x{data[rev.boot_bypass_offset]:02X} (must be 0x00)"
        )
    boot_sum = sum(data[: rev.boot_end]) & 0xFF
    boot_ok = boot_sum == 0
    if not boot_ok:
        errors.append(f"bootloader [0x0,0x{rev.boot_end:04X}) sum8 is 0x{boot_sum:02X} != 0x00")
    if rev.aux_boot_span is not None:
        aux_lo, aux_hi = rev.aux_boot_span
        aux_sum = sum(data[aux_lo:aux_hi]) & 0xFF
        if aux_sum != 0:
            boot_ok = False
            errors.append(
                f"aux flash loader [0x{aux_lo:04X},0x{aux_hi:04X}) sum8 is "
                f"0x{aux_sum:02X} != 0x00 (read-only; refusing repair)"
            )
    app_sum = sum(data[rev.boot_end : rev.active_end]) & 0xFF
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
        errors.append(f"app [0x{rev.boot_end:04X},0x{rev.active_end:04X}) sum8 is 0x{app_sum:02X}")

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
        raise HondaKeihinH8cError("; ".join(rep.errors))
    rev = _match_revision(data)
    assert rev is not None
    if map_name is not None and map_name not in rev.map_by_name:
        raise HondaKeihinH8cError(f"unknown map {map_name!r} for {rev.sw_id}")
    axes_out = []
    for ax in rev.axes:
        raw_vals = list(_read_axis(data, ax))
        disp = (
            [_q16_to_rpm(v) for v in raw_vals]
            if ax.unit == "RPM"
            else ([round(v * 100.0 / 1023.0, 2) for v in raw_vals] if ax.unit == "%" else raw_vals)
        )
        axes_out.append({
            "name": ax.name, "address": ax.address, "count": ax.count,
            "elem_bytes": ax.elem_bytes, "unit": ax.unit, "raw": raw_vals, "values": disp,
        })
    maps_out = []
    for spec in rev.maps:
        fmt = f">{spec.cells}{'B' if spec.elem_bytes == 1 else 'H'}"
        vals = struct.unpack_from(fmt, data, spec.z_address)
        entry: dict[str, Any] = {
            "name": spec.name, "category": spec.category, "address": spec.z_address,
            "rows": spec.rows, "cols": spec.cols, "elem_bytes": spec.elem_bytes,
            "x_axis": spec.x_axis, "y_axis": spec.y_axis, "unit": spec.z_unit,
            "raw_range": [min(vals), max(vals)], "xref": spec.xref, "note": spec.note,
        }
        if spec.category in PAIR_CATEGORIES:
            entry["resume_raw"] = vals[0]
            entry["cut_raw"] = vals[1]
            entry["resume_rpm"] = _q16_to_rpm(vals[0])
            entry["cut_rpm"] = _q16_to_rpm(vals[1])
        if map_name == spec.name:
            entry["grid"] = [
                list(vals[r * spec.cols : (r + 1) * spec.cols]) for r in range(spec.rows)
            ]
        maps_out.append(entry)
    return {
        "writes_file": False, "path": path, "mcu": MCU,
        "layout_family": rev.layout_family, "csum_note": rev.csum_note,
        "verification": rep.as_dict(), "axes": axes_out, "maps": maps_out,
        "flash_ready": False, "hardware_tested": False, "upstream_source": UPSTREAM_SOURCE,
    }


def format_report(info: dict[str, Any]) -> str:
    v = info["verification"]
    lines = [
        f"Honda Keihin H8C ({v['ecu_id']}, SW {v['sw_id']}, layout {info['layout_family']})",
        f"  path: {info['path']}  size: {v['size']} B  sha256: {v['sha256']}",
        f"  ok={v['ok']} boot_ok={v['boot_ok']} app_ok={v['app_ok']} bypass_ok={v['bypass_ok']} "
        f"cs@0x{v['checksum_offset']:04X}=0x{v['checksum_byte']:02X} ({v['checksum_layout']})",
        f"  parts: {', '.join(v['part_numbers'])}",
    ]
    for m in info["maps"]:
        extra = (
            f" [{m['resume_rpm']}/{m['cut_rpm']} RPM]"
            if m["category"] in PAIR_CATEGORIES
            else ""
        )
        lines.append(
            f"  - {m['name']:16s} @0x{m['address']:04X} {m['rows']}x{m['cols']} "
            f"u{m['elem_bytes']*8}be raw={m['raw_range'][0]}..{m['raw_range'][1]}{extra}"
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
        raise HondaKeihinH8cError("edits must be a list")
    rep = verify_image(data)
    if expected_source_sha256 is not None and rep.sha256 != expected_source_sha256.lower():
        raise HondaKeihinH8cError(
            f"source SHA-256 mismatch: expected {expected_source_sha256}, got {rep.sha256}"
        )
    if not rep.repairable:
        raise HondaKeihinH8cError("image is not repairable: " + "; ".join(rep.errors))
    if not rep.app_ok and not allow_checksum_repair:
        raise HondaKeihinH8cError(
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
            raise HondaKeihinH8cError(f"edit[{idx}] must be an object")
        kind = edit.get("kind")
        mname = edit.get("map")
        if not isinstance(mname, str) or mname not in rev.map_by_name:
            raise HondaKeihinH8cError(f"edit[{idx}]: unknown map {mname!r}")
        spec = rev.map_by_name[mname]
        if kind == "scale":
            if spec.category not in SCALE_CATEGORIES:
                raise HondaKeihinH8cError(f"scale not permitted on {mname}")
            if mname in touched_maps or any(c[0] == mname for c in touched_cells):
                raise HondaKeihinH8cError(f"conflicting edits on {mname}")
            pct = edit.get("pct")
            if isinstance(pct, bool) or not isinstance(pct, (int, float)) or not math.isfinite(pct):
                raise HondaKeihinH8cError(f"edit[{idx}]: invalid pct")
            if abs(pct) > SCALE_PCT_MAX:
                raise HondaKeihinH8cError(f"edit[{idx}]: pct {pct} exceeds +-{SCALE_PCT_MAX}%")
            factor = 1.0 + pct / 100.0
            for c in range(spec.cells):
                o = spec.z_address + c * 2
                old = struct.unpack_from(">H", buf, o)[0]
                new = max(0, min(FUEL_U16_MAX_RAW, int(round(old * factor))))
                struct.pack_into(">H", buf, o, new)
            touched_maps.add(mname)
            applied.append({"kind": "scale", "map": mname, "pct": float(pct)})
        elif kind == "offset":
            if spec.category not in OFFSET_CATEGORIES:
                raise HondaKeihinH8cError(f"offset not permitted on {mname}")
            if mname in touched_maps or any(c[0] == mname for c in touched_cells):
                raise HondaKeihinH8cError(f"conflicting edits on {mname}")
            delta = edit.get("delta_raw")
            if isinstance(delta, bool) or not isinstance(delta, int):
                raise HondaKeihinH8cError(f"edit[{idx}]: delta_raw must be int")
            if abs(delta) > IGN_U8_DELTA_MAX:
                raise HondaKeihinH8cError(
                    f"edit[{idx}]: delta_raw {delta} exceeds +-{IGN_U8_DELTA_MAX}"
                )
            for c in range(spec.cells):
                o = spec.z_address + c
                buf[o] = max(0, min(IGN_U8_MAX_RAW, buf[o] + delta))
            touched_maps.add(mname)
            applied.append({"kind": "offset", "map": mname, "delta_raw": delta})
        elif kind == "cell":
            if spec.category not in (SCALE_CATEGORIES | OFFSET_CATEGORIES):
                raise HondaKeihinH8cError(f"cell edit not permitted on {mname}")
            if mname in touched_maps:
                raise HondaKeihinH8cError(f"conflicting edits on {mname}")
            row, col, raw_v = edit.get("row"), edit.get("col"), edit.get("raw")
            if any(isinstance(x, bool) or not isinstance(x, int) for x in (row, col, raw_v)):
                raise HondaKeihinH8cError(f"edit[{idx}]: row/col/raw must be ints")
            assert isinstance(row, int) and isinstance(col, int) and isinstance(raw_v, int)
            if not (0 <= row < spec.rows and 0 <= col < spec.cols):
                raise HondaKeihinH8cError(f"edit[{idx}]: cell ({row},{col}) out of bounds")
            if (mname, row, col) in touched_cells:
                raise HondaKeihinH8cError(f"edit[{idx}]: duplicate cell ({row},{col})")
            o = spec.z_address + (row * spec.cols + col) * spec.elem_bytes
            old = buf[o] if spec.elem_bytes == 1 else struct.unpack_from(">H", buf, o)[0]
            if spec.category in SCALE_CATEGORIES:
                margin = max(CELL_SMALL_ABS_MARGIN, int(math.ceil(old * SCALE_PCT_MAX / 100.0)))
                if not (0 <= raw_v <= FUEL_U16_MAX_RAW) or abs(raw_v - old) > margin:
                    raise HondaKeihinH8cError(
                        f"edit[{idx}]: fuel raw {raw_v} outside {old}+-{margin}"
                    )
                struct.pack_into(">H", buf, o, raw_v)
            else:
                if not (0 <= raw_v <= IGN_U8_MAX_RAW) or abs(raw_v - old) > IGN_U8_DELTA_MAX:
                    raise HondaKeihinH8cError(
                        f"edit[{idx}]: ign raw {raw_v} outside {old}+-{IGN_U8_DELTA_MAX}"
                    )
                buf[o] = raw_v
            touched_cells.add((mname, row, col))
            applied.append({"kind": "cell", "map": mname, "row": row, "col": col, "raw": raw_v})
        elif kind == "rev_limit":
            if spec.category not in PAIR_CATEGORIES:
                raise HondaKeihinH8cError(f"rev_limit not permitted on {mname}")
            if mname in touched_maps:
                raise HondaKeihinH8cError(f"conflicting edits on {mname}")
            res_rpm, cut_rpm = edit.get("resume_rpm"), edit.get("cut_rpm")
            if any(isinstance(x, bool) or not isinstance(x, int) for x in (res_rpm, cut_rpm)):
                raise HondaKeihinH8cError(f"edit[{idx}]: resume_rpm/cut_rpm must be ints")
            assert isinstance(res_rpm, int) and isinstance(cut_rpm, int)
            if not (REV_MIN_RPM <= res_rpm < cut_rpm <= REV_MAX_RPM):
                raise HondaKeihinH8cError(
                    f"edit[{idx}]: rev_limit {res_rpm}/{cut_rpm} outside {REV_MIN_RPM}..{REV_MAX_RPM}"
                )
            if cut_rpm - res_rpm < REV_MIN_HYST_RPM:
                raise HondaKeihinH8cError(
                    f"edit[{idx}]: hysteresis {cut_rpm - res_rpm} < {REV_MIN_HYST_RPM} RPM"
                )
            old_r, old_c = struct.unpack_from(">HH", buf, spec.z_address)
            if (
                abs(res_rpm - old_r * RPM_Q16_SCALE) > REV_DELTA_MAX_RPM
                or abs(cut_rpm - old_c * RPM_Q16_SCALE) > REV_DELTA_MAX_RPM
            ):
                raise HondaKeihinH8cError(
                    f"edit[{idx}]: rev_limit delta exceeds +-{REV_DELTA_MAX_RPM} RPM"
                )
            nr, nc = _rpm_to_q16(res_rpm), _rpm_to_q16(cut_rpm)
            struct.pack_into(">HH", buf, spec.z_address, nr, nc)
            touched_maps.add(mname)
            applied.append({
                "kind": "rev_limit", "map": mname,
                "resume_rpm": res_rpm, "cut_rpm": cut_rpm, "resume_raw": nr, "cut_raw": nc,
            })
        else:
            raise HondaKeihinH8cError(f"edit[{idx}]: unsupported kind {kind!r}")

    if bytes(buf) == data and rep.app_ok:
        out = data
    else:
        out = eic.repair_honda_keihin(bytes(buf))
    if out[: rev.boot_end] != data[: rev.boot_end]:
        raise HondaKeihinH8cError("internal guard: bootloader bytes changed")
    if rev.active_end < FLASH_SIZE and out[rev.active_end:] != data[rev.active_end:]:
        raise HondaKeihinH8cError("internal guard: erased padding changed")
    if not verify_image(out).ok:
        raise HondaKeihinH8cError("internal guard: repaired output failed verification")

    changed = sum(1 for a, b in zip(data, out) if a != b)
    return EditResult(
        out, rep.sha256, hashlib.sha256(out).hexdigest(), rep.ecu_id, rep.sw_id, rev.code_rev,
        rev.checksum_layout, rev.checksum_offset, data[rev.checksum_offset],
        out[rev.checksum_offset], changed, tuple(applied),
    )


def export_xdf(data: bytes, *, title: str | None = None) -> str:
    rep = verify_image(data)
    if not rep.layout_ok:
        raise HondaKeihinH8cError("; ".join(rep.errors))
    rev = _match_revision(data)
    assert rev is not None
    deftitle = title or f"Honda Keihin H8C {rep.ecu_id} ({rev.sw_id})"
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<XDFFORMAT version="1.60">',
        "  <XDFHEADER>",
        f"    <deftitle>{xml_escape(deftitle)}</deftitle>",
        "    <description>Clean-room H8/300H definition (offline only; "
        "hardware_tested=false). Repair byte-sum checksum via GuzziOnBoard.</description>",
        "    <BASEOFFSET offset=\"0\" subtract=\"0\" />",
        "    <DEFAULTS datasizeinbits=\"16\" sigdigits=\"2\" outputtype=\"1\" "
        "signed=\"0\" lsbfirst=\"0\" float=\"0\" />",
        f"    <REGION type=\"0xFFFFFFFF\" startaddress=\"0x0\" size=\"0x{FLASH_SIZE:X}\" "
        "regionflags=\"0x0\" name=\"Binary File\" desc=\"56 KiB H8C readout\" />",
        "  </XDFHEADER>",
    ]
    for idx, spec in enumerate(rev.maps, start=1):
        if spec.category in PAIR_CATEGORIES:
            for sub, lbl in ((0, "resume"), (2, "cut")):
                lines.extend([
                    f'  <XDFCONSTANT uniqueid="0x{0x2000 + sub:X}">',
                    f"    <title>{spec.name}_{lbl}</title>",
                    f'    <EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x{spec.z_address + sub:X}" '
                    'mmedelementsizebits="16" mmedmajorstridebits="0" mmedminorstridebits="0" />',
                    "    <units>RPM</units>",
                    '    <MATH equation="X*18000/65536"><VAR id="X" /></MATH>',
                    "  </XDFCONSTANT>",
                ])
            continue
        assert spec.x_axis is not None and spec.y_axis is not None
        xax = rev.axis_by_name[spec.x_axis]
        yax = rev.axis_by_name[spec.y_axis]
        x_eq = "X*100/1023" if xax.unit == "%" else "X"
        z_eq = "X/1000" if spec.category in SCALE_CATEGORIES else "X"
        z_bits = spec.elem_bytes * 8
        lines.extend([
            f'  <XDFTABLE uniqueid="0x{0x1000 + idx:X}">',
            f"    <title>{spec.name}</title>",
            f"    <description>{xml_escape(spec.note)}</description>",
            '    <XDFAXIS id="x" uniqueid="0x0">',
            f'      <EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x{xax.address:X}" '
            f'mmedelementsizebits="{xax.elem_bytes * 8}" mmedcolcount="{xax.count}" '
            f'mmedmajorstridebits="0" mmedminorstridebits="0" />',
            f"      <indexcount>{xax.count}</indexcount>",
            f"      <units>{xax.unit}</units>",
            f'      <MATH equation="{x_eq}"><VAR id="X" /></MATH>',
            "    </XDFAXIS>",
            '    <XDFAXIS id="y" uniqueid="0x0">',
            f'      <EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x{yax.address:X}" '
            f'mmedelementsizebits="{yax.elem_bytes * 8}" mmedrowcount="{yax.count}" '
            f'mmedmajorstridebits="0" mmedminorstridebits="0" />',
            f"      <indexcount>{yax.count}</indexcount>",
            f"      <units>{yax.unit}</units>",
            '      <MATH equation="X*18000/65536"><VAR id="X" /></MATH>',
            "    </XDFAXIS>",
            '    <XDFAXIS id="z">',
            f'      <EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x{spec.z_address:X}" '
            f'mmedelementsizebits="{z_bits}" mmedrowcount="{spec.rows}" '
            f'mmedcolcount="{spec.cols}" mmedmajorstridebits="0" mmedminorstridebits="0" />',
            f"      <units>{spec.z_unit}</units>",
            f'      <MATH equation="{z_eq}"><VAR id="X" /></MATH>',
            "    </XDFAXIS>",
            "  </XDFTABLE>",
        ])
    lines.append("</XDFFORMAT>\n")
    return "\n".join(lines)
