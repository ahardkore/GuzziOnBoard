"""Clean-room offline verifier, inspector, and bounded editor for Yamaha Denso RH850 images.

Targets the 1 MiB (``0x100000``) padded code-flash readouts of the Yamaha Aerox
155 VVA Connected (``BBP-H594A-01`` STD / ``BBP-H594A-11`` ABS, Denso RH850
running ``PBL_RH_TMC_010B_S Ver1.40r2``, 768 KiB active code flash
``0x00000..0xBFFFF`` plus 256 KiB erased ``0xFF`` tail ``0xC0000..0x100000``).

Checksums (``yamaha_denso_rh850``)
----------------------------------
Unlike ``yamaha_mt`` (whole-image BE16 word sum at ``end - 8`` with an 8-char
``Y``-terminated trailer ID), this ECU uses a **big-endian 32-bit word sum**
modulo ``2**32`` guided by the self-describing header at ``0xBF080``:

1. **Primary bootloader (``[0x00000, 0x10000)``, read-only):**
   ``sum32be(buf[0x00000:0x10000]) == 0x00000000`` (compensating BE32 word at
   ``0x0FFFC``, ``0x3B62D811`` in both observed dumps). This tool **never**
   modifies the bootloader region and refuses to repair ``0xBFBFC`` if the
   bootloader sum is non-zero (so a corrupted bootloader cannot be silently
   masked).
2. **Application and full active ROM (``[0x10000, 0xBFE00)`` and
   ``[0x00000, 0xBFE00)``):**
   ``sum32be(buf[0x00000:0xBFE00]) == 0x5AA55AA5`` (compensating BE32 word at
   ``0xBFBFC``, ``0x90A34F23`` in ``BBP-H594A-01`` and ``0x1C413EFC`` in
   ``BBP-H594A-11``). Because the PBL sums to zero, the app/calibration range
   ``[0x10000, 0xBFE00)`` independently sums to ``0x5AA55AA5`` as well.

Machine-code provenance (direct RH850 inspection of ``BBP-H594A-01``/``-11``):

* ``0x52BE0`` (called from ``0x5D276``) sums ``u32be`` words from ``0x00000000``
  through ``0x000BFDFF`` inclusive in an unrolled 16-byte loop using ``bsw``
  (``0x52BEE``, ``0x52BF6``, ``0x52BFE``, ``0x52C06`` — the only four ``bsw``
  instructions in the firmware). ``0x5D27A`` compares the result to
  ``0x5AA55AA5`` and writes the equality flag (``setf z``) to RAM
  ``0xFEDFBAF9``.
* ``0x45A8E`` / ``0x46532`` runs an incremental 4-byte-per-tick version over the
  same ``[0x00000000, 0x000BFDFF]`` range via ``0x15310`` (byte-wise ``u32be``
  load).
* PBL routine ``0x0531E`` (with helper ``0x0530A``) gates app execution on the
  three little-endian magic words ``0xBF9F8 == 0x5AA5A55A``,
  ``0xBF9FC == 0xA55A5AA5``, and ``0xBFE00 == 0x5AA5A55A``, plus the entry
  pointer ``u32le(0xBFDE0)`` falling word-aligned inside
  ``[0x10000, 0xC0000)`` with ``u32le([0xBFDE0]) != 0xFFFFFFFF``.

Inline 3D calibration maps
--------------------------
Calibration tables in ``[0xA7000, 0xBB030)`` are self-describing 4-byte-aligned
inline blocks: ``[u16le nx][nx * u16le x][u16le ny][ny * u16le y][z...]``.
Ten candidate 3D maps (8 core fuel/ignition + 2 pressure) are exposed for
bounded editing after runtime validation of their header counts, monotonic axes,
and non-overlapping spans. Note that direct inspection caught three flaws in the
older recovered community XDF (``yamaha_aerox155_bbp_h594a_v0.1.xdf``):
``ignition_timing_2`` is signed ``i16le`` (50 negative cells down to ``-30`` =
``-3.0`` deg, not unsigned ``u16le``), the two ``Fuel :: TPS`` / ``IAP`` map
axis unit labels were swapped relative to their actual ``[1600..12000]`` vs
``[0..850]`` breakpoints, and the ``Lambda`` tables at ``0xAE44C``/``0xAE570``
are ``15x15`` (not ``14x16``). Those unlabeled/O2/lambda tables and the
unverified scalar ``Limiter 3``/``4``/``SVL`` entries are deliberately excluded
from editing (only core fuel, ignition, and pressure maps are editable; all
detected inline 3D headers are reported read-only).

Offline only (``flash_ready=False``, ``hardware_tested=False``). Never opens any
CAN, UDS, K-Line, or serial transport. No firmware binaries are bundled.
"""
from __future__ import annotations

import hashlib
import math
import struct
from dataclasses import dataclass
from typing import Any

FLASH_SIZE = 0x100000  # 1 MiB padded dump (768 KiB active + 256 KiB 0xFF tail)
ACTIVE_FLASH_SIZE = 0xC0000  # 768 KiB active code flash (0x00000..0xBFFFF)
PBL_START = 0x00000
PBL_END = 0x10000
PBL_CHECKSUM_OFFSET = 0x0FFFC
PBL_TARGET = 0x00000000

PBL_BANNER_OFFSET = 0x00030
PBL_BANNER_PREFIX = b"PBL_RH_TMC_"
PBL_VENDOR_OFFSET = 0x0FF80
PBL_VENDOR_MAGIC = b"DEN\x00"

SW_ID_OFFSET = 0xBF080
SW_ID_LEN = 8
HEADER_WORDS_OFFSET = 0xBF088
HEADER_WORDS_COUNT = 6
EXPECTED_HEADER_WORDS = (
    0x00010000,  # app_start
    0x000BEFFC,
    0x000BEFFF,
    0x000BFEFF,
    0x000BFBFC,  # app checksum compensation word (BE32)
    0x000BFDFF,  # checksummed end address (inclusive)
)
HEADER_TAG_OFFSET = 0xBF0A0
HEADER_TAG_EXPECTED = b"00"

BOOT_STAMP_0_OFFSET = 0xBF9F8
BOOT_STAMP_0_VALUE = 0x5AA5A55A
BOOT_STAMP_1_OFFSET = 0xBF9FC
BOOT_STAMP_1_VALUE = 0xA55A5AA5
BOOT_STAMP_2_OFFSET = 0xBFE00
BOOT_STAMP_2_VALUE = 0x5AA5A55A
TAIL_FLAG_OFFSET = 0xBFF00
TAIL_FLAG_VALUE = 0x00000001

HW_ID_OFFSET = 0xBFB10
HW_ID_LEN = 4
VARIANT_BYTES_OFFSET = 0xBFB0C
BUILD_STR_OFFSET = 0xA7800
BUILD_STR_LEN = 32
ENTRY_PTR_OFFSET = 0xBFDE0

APP_START = 0x10000
APP_SUM_END_INCL = 0xBFDFF
APP_SUM_END = APP_SUM_END_INCL + 1  # 0xBFE00
APP_CHECKSUM_OFFSET = 0xBFBFC
APP_TARGET = 0x5AA55AA5

CHECKSUM_SPANS: tuple[tuple[int, int], ...] = ((APP_CHECKSUM_OFFSET, 4),)
CAL_SCAN_START = 0xA7000
CAL_SCAN_END = 0xBB030

SCALE_PCT_MAX = 15.0
CELL_SMALL_ABS_MARGIN = 5
IGN_DELTA_MAX = 50  # +-5.0 deg in 0.1 deg raw units

UPSTREAM_SOURCE = (
    "https://github.com/kaivyy/ApexECUVault/tree/"
    "9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b"
)
UPSTREAM_LICENSE = "MIT (mirror; original dump provenance: AutotronicCommunity/YAMAHA-AEROX-XDF--BIN@e2a30fc3, no license declared)"

NOT_CLAIMED: dict[str, str] = {
    "hardware_tested": "false - verified offline against 2 real external 1 MiB reads and RH850 disassembly; never flashed to a live ECU",
    "flash_transport": "none - offline inspection, checksum verification/repair, bounded editing, and XDF export only",
    "trimmed_768k_dumps": "refused - only observed 1 MiB (0x100000) padded reads with all-0xFF [0xC0000..0x100000) tail are accepted",
    "other_yamaha_models": "refused - only BBP-H594A-01 (3X30Y051) and BBP-H594A-11 (3X30Y061) are registered",
    "bootloader_repair": "refused - [0x00000..0x10000) is read-only; non-zero PBL sum blocks repair of 0xBFBFC",
    "unmodified_code_region": "code flash [0x10000..0x7DD77] was identical between -01 and -11; only calibration and header bytes differed (23 bytes total)",
    "o2_lambda_scalars": "excluded - unverified O2/lambda/AFR-index tables and scalar limiter guesses are not editable here",
}

_BLANK_TAIL = b"\xFF" * (FLASH_SIZE - ACTIVE_FLASH_SIZE)


class YamahaDensoRh850Error(ValueError):
    """Raised when a Yamaha Denso RH850 image or edit request fails validation."""


@dataclass(frozen=True)
class CalibrationProfile:
    ecu_id: str
    hw_id: str
    part_number: str
    model: str
    years: str
    build_prefix: str
    reference_sha256: str
    reference_md5: str
    reference_checksum: int


@dataclass(frozen=True)
class MapSpec:
    name: str
    category: str  # "fuel" | "fuel_corr" | "ign" | "pressure"
    header_offset: int
    rows: int
    cols: int
    elem_bytes: int  # 1 or 2
    signed: bool
    x_unit: str
    x_scale: float
    x_eq: str
    x_dec: int
    y_unit: str
    z_unit: str
    z_scale: float
    z_eq: str
    z_dec: int
    compact: bool
    note: str

    @property
    def x_address(self) -> int:
        return self.header_offset + 2

    @property
    def y_header_address(self) -> int:
        return self.x_address + self.cols * 2

    @property
    def y_address(self) -> int:
        return self.y_header_address + 2

    @property
    def z_address(self) -> int:
        return self.y_address + self.rows * 2

    @property
    def cells(self) -> int:
        return self.rows * self.cols

    @property
    def byte_size(self) -> int:
        return self.cells * self.elem_bytes

    @property
    def end_address(self) -> int:
        return self.z_address + self.byte_size


PROFILES: dict[str, CalibrationProfile] = {
    "3X30Y051": CalibrationProfile(
        ecu_id="3X30Y051",
        hw_id="BBP1",
        part_number="BBP-H594A-01",
        model="Yamaha Aerox 155 VVA Connected STD",
        years="2020-2024",
        build_prefix="X30STD-",
        reference_sha256="cac271d6b1c33c1f21ae28f4c420b814a0c3b0d99e1781fbe2e25dfbc949a57c",
        reference_md5="6c914cceec621a8c3ac232b9a0efa1b8",
        reference_checksum=0x90A34F23,
    ),
    "3X30Y061": CalibrationProfile(
        ecu_id="3X30Y061",
        hw_id="BBP2",
        part_number="BBP-H594A-11",
        model="Yamaha Aerox 155 VVA Connected ABS",
        years="2021-2024",
        build_prefix="X30ABS-",
        reference_sha256="ea391447ed21cef8c3de511477b4cf868647056360047bf9e320eb4d7258604d",
        reference_md5="f12768cffd6016308bca2e3dfa350a3f",
        reference_checksum=0x1C413EFC,
    ),
}


# 10 candidate inline 3D maps verified identical in both BBP-H594A-01 and -11,
# with self-describing [u16le nx][x*u16le][u16le ny][y*u16le][z] headers.
MAP_SPECS: dict[str, MapSpec] = {
    spec.name: spec
    for spec in (
        MapSpec(
            name="fuel_correction_1",
            category="fuel_corr",
            header_offset=0xA92B0,
            rows=31,
            cols=26,
            elem_bytes=2,
            signed=False,
            x_unit="TPS %",
            x_scale=0.1,
            x_eq="X/10",
            x_dec=1,
            y_unit="RPM",
            z_unit="raw (10000~1.00)",
            z_scale=0.01,
            z_eq="X/100",
            z_dec=2,
            compact=True,
            note="Candidate fuel correction map 1 (raw u16le; 10000 = 100.00%).",
        ),
        MapSpec(
            name="fuel_correction_2",
            category="fuel_corr",
            header_offset=0xA9A98,
            rows=31,
            cols=26,
            elem_bytes=2,
            signed=False,
            x_unit="TPS %",
            x_scale=0.1,
            x_eq="X/10",
            x_dec=1,
            y_unit="RPM",
            z_unit="raw (10000~1.00)",
            z_scale=0.01,
            z_eq="X/100",
            z_dec=2,
            compact=True,
            note="Candidate fuel correction map 2 (raw u16le; 10000 = 100.00%).",
        ),
        MapSpec(
            name="pressure_1",
            category="pressure",
            header_offset=0xAA5A4,
            rows=15,
            cols=15,
            elem_bytes=1,
            signed=False,
            x_unit="TPS %",
            x_scale=0.1,
            x_eq="X/10",
            x_dec=1,
            y_unit="RPM",
            z_unit="raw",
            z_scale=1.0,
            z_eq="X",
            z_dec=0,
            compact=False,
            note="Candidate pressure/load map 1 (raw u8 3..12 in stock).",
        ),
        MapSpec(
            name="pressure_2",
            category="pressure",
            header_offset=0xAA6C8,
            rows=15,
            cols=15,
            elem_bytes=1,
            signed=False,
            x_unit="TPS %",
            x_scale=0.1,
            x_eq="X/10",
            x_dec=1,
            y_unit="RPM",
            z_unit="raw",
            z_scale=1.0,
            z_eq="X",
            z_dec=0,
            compact=False,
            note="Candidate pressure/load map 2 (raw u8 3..18 in stock).",
        ),
        MapSpec(
            name="fuel_iap_1",
            category="fuel",
            header_offset=0xAA7EC,
            rows=31,
            cols=30,
            elem_bytes=2,
            signed=False,
            x_unit="MAP kPa",
            x_scale=0.01,
            x_eq="X/100",
            x_dec=1,
            y_unit="RPM",
            z_unit="raw",
            z_scale=1.0,
            z_eq="X",
            z_dec=0,
            compact=True,
            note="Candidate IAP/MAP main fuel map 1 (X axis 1600..12000; corrects swapped unit in older recovered XDF).",
        ),
        MapSpec(
            name="fuel_tps_1",
            category="fuel",
            header_offset=0xAAFB0,
            rows=31,
            cols=30,
            elem_bytes=2,
            signed=False,
            x_unit="TPS %",
            x_scale=0.1,
            x_eq="X/10",
            x_dec=1,
            y_unit="RPM",
            z_unit="raw",
            z_scale=1.0,
            z_eq="X",
            z_dec=0,
            compact=True,
            note="Candidate TPS main fuel map 1 (X axis 0..850; corrects swapped unit in older recovered XDF).",
        ),
        MapSpec(
            name="fuel_tps_2",
            category="fuel",
            header_offset=0xAB774,
            rows=31,
            cols=30,
            elem_bytes=2,
            signed=False,
            x_unit="TPS %",
            x_scale=0.1,
            x_eq="X/10",
            x_dec=1,
            y_unit="RPM",
            z_unit="raw",
            z_scale=1.0,
            z_eq="X",
            z_dec=0,
            compact=True,
            note="Candidate TPS main fuel map 2 (X axis 0..850).",
        ),
        MapSpec(
            name="fuel_iap_2",
            category="fuel",
            header_offset=0xABF38,
            rows=31,
            cols=30,
            elem_bytes=2,
            signed=False,
            x_unit="MAP kPa",
            x_scale=0.01,
            x_eq="X/100",
            x_dec=1,
            y_unit="RPM",
            z_unit="raw",
            z_scale=1.0,
            z_eq="X",
            z_dec=0,
            compact=True,
            note="Candidate IAP/MAP main fuel map 2 (X axis 1600..12000).",
        ),
        MapSpec(
            name="ignition_timing_1",
            category="ign",
            header_offset=0xAEA00,
            rows=31,
            cols=26,
            elem_bytes=2,
            signed=True,
            x_unit="TPS %",
            x_scale=0.1,
            x_eq="X/10",
            x_dec=1,
            y_unit="RPM",
            z_unit="deg BTDC",
            z_scale=0.1,
            z_eq="X/10",
            z_dec=1,
            compact=True,
            note="Candidate ignition timing map 1 (signed i16le, 0.1 deg BTDC; stock 0.0..62.0 deg).",
        ),
        MapSpec(
            name="ignition_timing_2",
            category="ign",
            header_offset=0xAF0C4,
            rows=31,
            cols=26,
            elem_bytes=2,
            signed=True,
            x_unit="TPS %",
            x_scale=0.1,
            x_eq="X/10",
            x_dec=1,
            y_unit="RPM",
            z_unit="deg BTDC",
            z_scale=0.1,
            z_eq="X/10",
            z_dec=1,
            compact=True,
            note="Candidate ignition timing map 2 (signed i16le, 0.1 deg BTDC; stock -3.0..60.0 deg — fixes unsigned bug in older recovered XDF).",
        ),
    )
}


def sum32be(data: bytes | bytearray | memoryview, start: int, end: int) -> int:
    """Return the modulo-2**32 sum of big-endian 32-bit words in ``[start, end)``."""
    length = end - start
    if length < 0 or length % 4 != 0:
        raise ValueError(f"sum32be range [0x{start:X}, 0x{end:X}) is not 4-byte aligned")
    count = length // 4
    if count == 0:
        return 0
    return sum(struct.unpack_from(f">{count}I", data, start)) & 0xFFFFFFFF


def _read_cstr(data: bytes | bytearray | memoryview, offset: int, max_len: int) -> str:
    raw = bytes(data[offset : offset + max_len])
    cut = raw.split(b"\x00", 1)[0].rstrip(b"\xFF")
    try:
        text = cut.decode("ascii")
    except UnicodeDecodeError:
        return ""
    return text if all(0x20 <= ord(ch) <= 0x7E for ch in text) else ""


def _read_elem(data: bytes | bytearray | memoryview, offset: int, elem_bytes: int, signed: bool) -> int:
    if elem_bytes == 1:
        val = data[offset]
        return val - 256 if signed and val >= 128 else val
    fmt = "<h" if signed else "<H"
    return struct.unpack_from(fmt, data, offset)[0]


def _write_elem(buf: bytearray, offset: int, elem_bytes: int, signed: bool, value: int) -> None:
    if elem_bytes == 1:
        buf[offset] = value & 0xFF
        return
    fmt = "<h" if signed else "<H"
    struct.pack_into(fmt, buf, offset, value)


def _elem_bounds(elem_bytes: int, signed: bool) -> tuple[int, int]:
    if elem_bytes == 1:
        return (-128, 127) if signed else (0, 255)
    return (-32768, 32767) if signed else (0, 65535)


def _is_monotonic_axis(vals: tuple[int, ...]) -> bool:
    if len(vals) < 3 or vals[0] == vals[-1] or vals[-1] >= 0xF000:
        return False
    if any(vals[i] > vals[i + 1] for i in range(len(vals) - 1)):
        return False
    inc = sum(1 for i in range(len(vals) - 1) if vals[i] < vals[i + 1])
    return inc >= max(2, len(vals) // 2)


def _round_half_away(value: float) -> int:
    return int(math.floor(value + 0.5)) if value >= 0 else int(math.ceil(value - 0.5))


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


def _xml_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def extract_sw_id(data: bytes | bytearray | memoryview) -> str | None:
    if len(data) < SW_ID_OFFSET + SW_ID_LEN:
        return None
    raw = bytes(data[SW_ID_OFFSET : SW_ID_OFFSET + SW_ID_LEN])
    try:
        text = raw.decode("ascii")
    except UnicodeDecodeError:
        return None
    return text if text.isalnum() else None


def checksum_record(raw: bytes | bytearray | memoryview) -> dict[str, Any] | None:
    """Inspect a candidate 1 MiB Yamaha Denso RH850 dump for ``ecu_image_checksums``.

    Returns ``None`` when the image does not positively match a registered
    ``PBL_RH_TMC_`` Aerox 155 calibration (wrong size, non-blank upper 256 KiB
    tail, missing ``PBL_RH_TMC_``/``DEN\\x00`` markers, or unknown SW ID).
    """
    mv = memoryview(raw)
    if len(mv) != FLASH_SIZE:
        return None
    if mv[ACTIVE_FLASH_SIZE:FLASH_SIZE].tobytes() != _BLANK_TAIL:
        return None
    if mv[PBL_BANNER_OFFSET : PBL_BANNER_OFFSET + len(PBL_BANNER_PREFIX)].tobytes() != PBL_BANNER_PREFIX:
        return None
    if mv[PBL_VENDOR_OFFSET : PBL_VENDOR_OFFSET + len(PBL_VENDOR_MAGIC)].tobytes() != PBL_VENDOR_MAGIC:
        return None
    sw_id = extract_sw_id(mv)
    if sw_id is None or sw_id not in PROFILES:
        return None

    prof = PROFILES[sw_id]
    hw_id = _read_cstr(mv, HW_ID_OFFSET, HW_ID_LEN + 2)
    hw_id_ok = hw_id == prof.hw_id

    header_words = struct.unpack_from(f"<{HEADER_WORDS_COUNT}I", mv, HEADER_WORDS_OFFSET)
    header_tag = mv[HEADER_TAG_OFFSET : HEADER_TAG_OFFSET + 2].tobytes()
    header_ok = header_words == EXPECTED_HEADER_WORDS and header_tag == HEADER_TAG_EXPECTED

    stamp0 = struct.unpack_from("<I", mv, BOOT_STAMP_0_OFFSET)[0]
    stamp1 = struct.unpack_from("<I", mv, BOOT_STAMP_1_OFFSET)[0]
    stamp2 = struct.unpack_from("<I", mv, BOOT_STAMP_2_OFFSET)[0]
    tail_flag = struct.unpack_from("<I", mv, TAIL_FLAG_OFFSET)[0]
    boot_stamps_ok = (
        stamp0 == BOOT_STAMP_0_VALUE
        and stamp1 == BOOT_STAMP_1_VALUE
        and stamp2 == BOOT_STAMP_2_VALUE
        and tail_flag == TAIL_FLAG_VALUE
    )

    entry_ptr = struct.unpack_from("<I", mv, ENTRY_PTR_OFFSET)[0]
    entry_word = (
        struct.unpack_from("<I", mv, entry_ptr)[0]
        if APP_START <= entry_ptr <= ACTIVE_FLASH_SIZE - 4 and entry_ptr % 4 == 0
        else 0xFFFFFFFF
    )
    entry_ok = (
        APP_START <= entry_ptr < ACTIVE_FLASH_SIZE
        and entry_ptr % 4 == 0
        and entry_word != 0xFFFFFFFF
    )

    pbl_stored = struct.unpack_from(">I", mv, PBL_CHECKSUM_OFFSET)[0]
    pbl_sum = sum32be(mv, PBL_START, PBL_END)
    pbl_expected = (PBL_TARGET - ((pbl_sum - pbl_stored) & 0xFFFFFFFF)) & 0xFFFFFFFF
    pbl_ok = pbl_sum == PBL_TARGET

    app_stored = struct.unpack_from(">I", mv, APP_CHECKSUM_OFFSET)[0]
    app_sum = sum32be(mv, APP_START, APP_SUM_END)
    app_expected = (APP_TARGET - ((app_sum - app_stored) & 0xFFFFFFFF)) & 0xFFFFFFFF
    full_sum = (pbl_sum + app_sum) & 0xFFFFFFFF
    app_ok = app_sum == APP_TARGET
    full_ok = full_sum == APP_TARGET

    repairable = bool(pbl_ok and header_ok and boot_stamps_ok and entry_ok and hw_id_ok)
    ok = bool(repairable and app_ok and full_ok)

    reasons: list[str] = []
    if not hw_id_ok:
        reasons.append(f"HW ID at 0x{HW_ID_OFFSET:05X} is {hw_id!r}, expected {prof.hw_id!r}")
    if not header_ok:
        reasons.append(f"header at 0x{HEADER_WORDS_OFFSET:05X} does not match expected layout")
    if not boot_stamps_ok:
        reasons.append("PBL boot-validity stamps (0xBF9F8/0xBF9FC/0xBFE00/0xBFF00) mismatch")
    if not entry_ok:
        reasons.append(f"entry pointer 0x{entry_ptr:08X} at 0x{ENTRY_PTR_OFFSET:05X} is invalid or erased")
    if not pbl_ok:
        reasons.append(
            f"read-only PBL [0x{PBL_START:05X}, 0x{PBL_END:05X}) sum32be is 0x{pbl_sum:08X}, "
            "expected 0x00000000"
        )
    if not app_ok:
        reasons.append(
            f"app [0x{APP_START:05X}, 0x{APP_SUM_END:05X}) sum32be is 0x{app_sum:08X}, "
            f"expected 0x{APP_TARGET:08X} (0x{APP_CHECKSUM_OFFSET:05X}: "
            f"0x{app_stored:08X} -> 0x{app_expected:08X})"
        )

    return {
        "algorithm": "yamaha_denso_rh850",
        "ecu_id": sw_id,
        "hw_id": hw_id,
        "part_number": prof.part_number,
        "model": prof.model,
        "pbl_banner": _read_cstr(mv, PBL_BANNER_OFFSET, 32),
        "checksum_offset": APP_CHECKSUM_OFFSET,
        "checksum_spans": [[s, ln] for s, ln in CHECKSUM_SPANS],
        "stored": app_stored,
        "computed": app_expected,
        "target": APP_TARGET,
        "app_sum32be": app_sum,
        "app_ok": app_ok,
        "full_sum32be": full_sum,
        "full_ok": full_ok,
        "pbl_checksum_offset": PBL_CHECKSUM_OFFSET,
        "pbl_stored": pbl_stored,
        "pbl_computed": pbl_expected,
        "pbl_sum32be": pbl_sum,
        "pbl_ok": pbl_ok,
        "header_words": list(header_words),
        "header_ok": header_ok,
        "boot_stamps": {
            "0xBF9F8": stamp0,
            "0xBF9FC": stamp1,
            "0xBFE00": stamp2,
            "0xBFF00": tail_flag,
        },
        "boot_stamps_ok": boot_stamps_ok,
        "entry_point": entry_ptr,
        "entry_ok": entry_ok,
        "hw_id_ok": hw_id_ok,
        "tail_blank_ff": True,
        "repairable": repairable,
        "reasons": reasons,
        "ok": ok,
    }


def repair_checksum(raw: bytes | bytearray | memoryview) -> bytes:
    """Recompute the 4-byte BE32 word at ``0xBFBFC`` so ``sum32be == 0x5AA55AA5``.

    Refuses unrecognised images and images whose read-only PBL
    (``[0x00000, 0x10000)``), HW ID, self-describing header, boot stamps, or
    entry pointer are invalid. Never modifies any byte outside ``0xBFBFC..0xBFBFF``.
    """
    data = bytes(raw)
    rec = checksum_record(data)
    if rec is None:
        raise YamahaDensoRh850Error(
            "image is not a recognised 1 MiB Yamaha Denso RH850 (BBP-H594A) readout"
        )
    if not rec["repairable"]:
        detail = "; ".join(rec["reasons"]) or "structural/PBL gate failed"
        raise YamahaDensoRh850Error(
            f"refusing to repair {rec['ecu_id']} without touching read-only PBL/header: {detail}"
        )
    if rec["ok"]:
        return data
    out = bytearray(data)
    struct.pack_into(">I", out, APP_CHECKSUM_OFFSET, rec["computed"])
    after = checksum_record(out)
    if after is None or not after["ok"]:
        raise YamahaDensoRh850Error("post-repair verification failed unexpectedly")
    return bytes(out)


def scan_inline_3d_maps(
    data: bytes | bytearray | memoryview,
    *,
    start: int = CAL_SCAN_START,
    end: int = CAL_SCAN_END,
) -> list[dict[str, Any]]:
    """Scan ``[start, end)`` for 2-byte-aligned inline ``[nx, x[], ny, y[], z...]`` headers.

    Returns read-only structural metadata without guessing cell width or
    physical meaning for unlabeled tables (and records ``aligned_4``).
    """
    if len(data) < end or start < 0 or end <= start:
        return []
    hits: list[dict[str, Any]] = []
    off = (start + 1) & ~1
    while off + 16 < end:
        nx = struct.unpack_from("<H", data, off)[0]
        if 4 <= nx <= 64 and off + 2 + nx * 2 + 2 < end:
            xs = struct.unpack_from(f"<{nx}H", data, off + 2)
            if _is_monotonic_axis(xs):
                y_hdr = off + 2 + nx * 2
                ny = struct.unpack_from("<H", data, y_hdr)[0]
                if 4 <= ny <= 64 and y_hdr + 2 + ny * 2 < end:
                    ys = struct.unpack_from(f"<{ny}H", data, y_hdr + 2)
                    if _is_monotonic_axis(ys):
                        z_off = y_hdr + 2 + ny * 2
                        hits.append({
                            "header_offset": f"0x{off:05X}",
                            "z_offset": f"0x{z_off:05X}",
                            "rows": ny,
                            "cols": nx,
                            "aligned_4": (off % 4 == 0),
                            "x_raw_range": [xs[0], xs[-1]],
                            "y_raw_range": [ys[0], ys[-1]],
                        })
                        off = z_off + 2
                        continue
        off += 2
    return hits


def _validate_map_spec(
    data: bytes | bytearray | memoryview,
    spec: MapSpec,
) -> tuple[tuple[int, ...], tuple[int, ...], str | None]:
    if spec.end_address > ACTIVE_FLASH_SIZE:
        return (), (), f"{spec.name} exceeds active 768 KiB flash"
    rx = struct.unpack_from("<H", data, spec.header_offset)[0]
    if rx != spec.cols:
        return (), (), f"{spec.name} nx at 0x{spec.header_offset:05X} is {rx}, expected {spec.cols}"
    xs = struct.unpack_from(f"<{spec.cols}H", data, spec.x_address)
    if not _is_monotonic_axis(xs):
        return (), (), f"{spec.name} X axis is not monotonic"
    ry = struct.unpack_from("<H", data, spec.y_header_address)[0]
    if ry != spec.rows:
        return (), (), f"{spec.name} ny at 0x{spec.y_header_address:05X} is {ry}, expected {spec.rows}"
    ys = struct.unpack_from(f"<{spec.rows}H", data, spec.y_address)
    if not _is_monotonic_axis(ys):
        return (), (), f"{spec.name} Y axis is not monotonic"
    return xs, ys, None


def _validate_all_maps(
    data: bytes | bytearray | memoryview,
) -> tuple[dict[str, tuple[MapSpec, tuple[int, ...], tuple[int, ...]]], list[str]]:
    resolved: dict[str, tuple[MapSpec, tuple[int, ...], tuple[int, ...]]] = {}
    errors: list[str] = []
    spans: list[tuple[int, int, str]] = []
    for name, spec in MAP_SPECS.items():
        xs, ys, err = _validate_map_spec(data, spec)
        if err is not None:
            errors.append(err)
            continue
        resolved[name] = (spec, xs, ys)
        spans.append((spec.header_offset, spec.end_address, name))
    spans.sort()
    for (s0, e0, n0), (s1, _e1, n1) in zip(spans, spans[1:]):
        if s1 < e0:
            errors.append(f"overlapping map spans: {n0} ends 0x{e0:05X}, {n1} starts 0x{s1:05X}")
    return resolved, errors


def _format_checksum_dict(rec: dict[str, Any]) -> dict[str, Any]:
    return {
        "algorithm": "yamaha_denso_rh850",
        "pbl": {
            "range": f"0x{PBL_START:05X}..0x{PBL_END - 1:05X}",
            "offset": f"0x{PBL_CHECKSUM_OFFSET:05X}",
            "stored": f"0x{rec['pbl_stored']:08X}",
            "computed": f"0x{rec['pbl_computed']:08X}",
            "sum32be": f"0x{rec['pbl_sum32be']:08X}",
            "target": f"0x{PBL_TARGET:08X}",
            "read_only": True,
            "ok": bool(rec["pbl_ok"]),
        },
        "app": {
            "range": f"0x{APP_START:05X}..0x{APP_SUM_END_INCL:05X}",
            "offset": f"0x{APP_CHECKSUM_OFFSET:05X}",
            "stored": f"0x{rec['stored']:08X}",
            "computed": f"0x{rec['computed']:08X}",
            "sum32be": f"0x{rec['app_sum32be']:08X}",
            "target": f"0x{APP_TARGET:08X}",
            "ok": bool(rec["app_ok"]),
        },
        "full_active": {
            "range": f"0x{PBL_START:05X}..0x{APP_SUM_END_INCL:05X}",
            "sum32be": f"0x{rec['full_sum32be']:08X}",
            "target": f"0x{APP_TARGET:08X}",
            "ecu_routine": "0x52BE0 (called from 0x5D276) and incremental 0x45A8E/0x46532",
            "ok": bool(rec["full_ok"]),
        },
        "boot_stamps": {
            k: f"0x{v:08X}" for k, v in rec["boot_stamps"].items()
        },
        "boot_stamps_ok": bool(rec["boot_stamps_ok"]),
        "header_ok": bool(rec["header_ok"]),
        "entry_point": f"0x{rec['entry_point']:08X}",
        "entry_ok": bool(rec["entry_ok"]),
        "hw_id_ok": bool(rec["hw_id_ok"]),
        "tail_blank_ff": bool(rec["tail_blank_ff"]),
        "repairable": bool(rec["repairable"]),
        "ok": bool(rec["ok"]),
    }


@dataclass(frozen=True)
class VerificationReport:
    ok: bool
    layout_ok: bool
    checksum_ok: bool
    repairable: bool
    size: int
    sha256: str
    ecu_id: str | None
    hw_id: str | None
    build_string: str | None
    variant_bytes: str | None
    pbl_banner: str | None
    profile: CalibrationProfile | None
    checksum: dict[str, Any] | None
    map_errors: tuple[str, ...]
    blocked_reason: str | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "layout_ok": self.layout_ok,
            "checksum_ok": self.checksum_ok,
            "repairable": self.repairable,
            "size": self.size,
            "sha256": self.sha256,
            "ecu_id": self.ecu_id,
            "hw_id": self.hw_id,
            "part_number": self.profile.part_number if self.profile else None,
            "model": self.profile.model if self.profile else None,
            "years": self.profile.years if self.profile else None,
            "build_string": self.build_string,
            "variant_bytes": self.variant_bytes,
            "pbl_banner": self.pbl_banner,
            "matches_reference_sha256": bool(
                self.profile and self.sha256 == self.profile.reference_sha256
            ),
            "checksum": self.checksum,
            "map_errors": list(self.map_errors),
            "blocked_reason": self.blocked_reason,
            "flash_ready": False,
            "hardware_tested": False,
        }


def verify_image(raw: bytes | bytearray | memoryview) -> VerificationReport:
    """Run full structural, checksum, and inline-map header checks on a candidate image."""
    data = bytes(raw)
    sha = hashlib.sha256(data).hexdigest()
    size = len(data)
    if size != FLASH_SIZE:
        hint = " (768 KiB trimmed reads are not accepted; expected 1 MiB padded dump)" if size == ACTIVE_FLASH_SIZE else ""
        return VerificationReport(
            ok=False, layout_ok=False, checksum_ok=False, repairable=False,
            size=size, sha256=sha, ecu_id=None, hw_id=None, build_string=None,
            variant_bytes=None, pbl_banner=None, profile=None, checksum=None,
            map_errors=(), blocked_reason=f"expected {FLASH_SIZE} bytes (1 MiB), got {size}{hint}",
        )
    if data[ACTIVE_FLASH_SIZE:] != _BLANK_TAIL:
        return VerificationReport(
            ok=False, layout_ok=False, checksum_ok=False, repairable=False,
            size=size, sha256=sha, ecu_id=extract_sw_id(data), hw_id=None,
            build_string=None, variant_bytes=None,
            pbl_banner=_read_cstr(data, PBL_BANNER_OFFSET, 32) or None,
            profile=None, checksum=None, map_errors=(),
            blocked_reason="upper 256 KiB tail [0xC0000, 0x100000) is not blank 0xFF",
        )
    pbl_banner = _read_cstr(data, PBL_BANNER_OFFSET, 32) or None
    if not data[PBL_BANNER_OFFSET:].startswith(PBL_BANNER_PREFIX) or data[PBL_VENDOR_OFFSET : PBL_VENDOR_OFFSET + 4] != PBL_VENDOR_MAGIC:
        return VerificationReport(
            ok=False, layout_ok=False, checksum_ok=False, repairable=False,
            size=size, sha256=sha, ecu_id=extract_sw_id(data), hw_id=None,
            build_string=None, variant_bytes=None, pbl_banner=pbl_banner,
            profile=None, checksum=None, map_errors=(),
            blocked_reason="missing PBL_RH_TMC_ banner (0x00030) or DEN\\x00 marker (0x0FF80)",
        )
    sw_id = extract_sw_id(data)
    if sw_id not in PROFILES:
        return VerificationReport(
            ok=False, layout_ok=False, checksum_ok=False, repairable=False,
            size=size, sha256=sha, ecu_id=sw_id,
            hw_id=_read_cstr(data, HW_ID_OFFSET, HW_ID_LEN + 2) or None,
            build_string=_read_cstr(data, BUILD_STR_OFFSET, BUILD_STR_LEN) or None,
            variant_bytes=data[VARIANT_BYTES_OFFSET : VARIANT_BYTES_OFFSET + 4].hex(),
            pbl_banner=pbl_banner, profile=None, checksum=None, map_errors=(),
            blocked_reason=f"unregistered SW ID {sw_id!r} at 0x{SW_ID_OFFSET:05X}",
        )

    rec = checksum_record(data)
    assert rec is not None
    prof = PROFILES[sw_id]
    _, map_errors = _validate_all_maps(data)
    layout_ok = bool(rec["repairable"] and not map_errors)
    checksum_ok = bool(rec["ok"])
    ok = bool(layout_ok and checksum_ok)
    reasons = list(rec["reasons"]) + list(map_errors)
    blocked = "; ".join(reasons) if reasons else None
    return VerificationReport(
        ok=ok,
        layout_ok=layout_ok,
        checksum_ok=checksum_ok,
        repairable=bool(rec["repairable"]),
        size=size,
        sha256=sha,
        ecu_id=sw_id,
        hw_id=rec["hw_id"],
        build_string=_read_cstr(data, BUILD_STR_OFFSET, BUILD_STR_LEN) or None,
        variant_bytes=data[VARIANT_BYTES_OFFSET : VARIANT_BYTES_OFFSET + 4].hex(),
        pbl_banner=pbl_banner,
        profile=prof,
        checksum=_format_checksum_dict(rec),
        map_errors=tuple(map_errors),
        blocked_reason=blocked,
    )


def _display_val(raw: int, scale: float, dec: int) -> float | int:
    if scale == 1.0:
        return raw
    return round(raw * scale, dec)


def inspect_image(
    raw: bytes | bytearray | memoryview,
    path: str = "<memory>",
    *,
    map_name: str | None = None,
) -> dict[str, Any]:
    """Return a read-only inspection dictionary for a 1 MiB Yamaha Denso RH850 dump."""
    data = bytes(raw)
    rep = verify_image(data)
    maps_out: dict[str, Any] = {}
    inline_summary: dict[str, Any] | None = None

    if rep.profile is not None and len(data) == FLASH_SIZE:
        resolved, _ = _validate_all_maps(data)
        if map_name is not None and map_name not in resolved:
            raise YamahaDensoRh850Error(
                f"unknown or invalid map {map_name!r}; available: {sorted(resolved)}"
            )
        for name, (spec, xs, ys) in resolved.items():
            grid = [
                [
                    _read_elem(
                        data,
                        spec.z_address + (r * spec.cols + c) * spec.elem_bytes,
                        spec.elem_bytes,
                        spec.signed,
                    )
                    for c in range(spec.cols)
                ]
                for r in range(spec.rows)
            ]
            flat = [v for row in grid for v in row]
            item: dict[str, Any] = {
                "category": spec.category,
                "header_offset": f"0x{spec.header_offset:05X}",
                "x_offset": f"0x{spec.x_address:05X}",
                "y_offset": f"0x{spec.y_address:05X}",
                "z_offset": f"0x{spec.z_address:05X}",
                "rows": spec.rows,
                "cols": spec.cols,
                "elem_bytes": spec.elem_bytes,
                "signed": spec.signed,
                "x_unit": spec.x_unit,
                "y_unit": spec.y_unit,
                "z_unit": spec.z_unit,
                "x_raw_range": [xs[0], xs[-1]],
                "y_raw_range": [ys[0], ys[-1]],
                "raw_range": [min(flat), max(flat)],
                "display_range": [
                    _display_val(min(flat), spec.z_scale, spec.z_dec),
                    _display_val(max(flat), spec.z_scale, spec.z_dec),
                ],
                "compact": spec.compact,
                "note": spec.note,
            }
            if map_name == name:
                item["x_axis"] = [_display_val(v, spec.x_scale, spec.x_dec) for v in xs]
                item["y_axis"] = list(ys)
                item["raw_grid"] = grid
                item["display_grid"] = [
                    [_display_val(v, spec.z_scale, spec.z_dec) for v in row] for row in grid
                ]
            maps_out[name] = item

        scanned = scan_inline_3d_maps(data)
        inline_summary = {
            "scan_range": f"0x{CAL_SCAN_START:05X}..0x{CAL_SCAN_END:05X}",
            "total_headers": len(scanned),
            "aligned_4_headers": sum(1 for h in scanned if h["aligned_4"]),
            "named_editable": len(maps_out),
            "unlabeled_count": max(0, len(scanned) - len(maps_out)),
            "headers": scanned,
        }

    return {
        "writes_file": False,
        "path": path,
        "verification": rep.as_dict(),
        "map_count": len(maps_out),
        "maps": maps_out,
        "inline_3d_summary": inline_summary,
        "flash_ready": False,
        "hardware_tested": False,
        "upstream_source": UPSTREAM_SOURCE,
        "upstream_license": UPSTREAM_LICENSE,
        "not_claimed": dict(NOT_CLAIMED),
    }


@dataclass(frozen=True)
class BuildResult:
    source_sha256: str
    output_sha256: str
    output_bytes: bytes
    ecu_id: str
    hw_id: str
    part_number: str
    model: str
    changed_bytes: int
    changed_cells: int
    checksum_before: str
    checksum_after: str
    checksum_updated: bool
    pbl_preserved: bool
    tail_preserved: bool
    byte_identical_to_source: bool
    flash_ready: bool = False
    hardware_tested: bool = False

    def metadata_dict(self) -> dict[str, Any]:
        return {
            "source_sha256": self.source_sha256,
            "output_sha256": self.output_sha256,
            "ecu_id": self.ecu_id,
            "hw_id": self.hw_id,
            "part_number": self.part_number,
            "model": self.model,
            "changed_bytes": self.changed_bytes,
            "changed_cells": self.changed_cells,
            "checksum_offset": f"0x{APP_CHECKSUM_OFFSET:05X}",
            "checksum_before": self.checksum_before,
            "checksum_after": self.checksum_after,
            "checksum_updated": self.checksum_updated,
            "pbl_preserved": self.pbl_preserved,
            "tail_preserved": self.tail_preserved,
            "byte_identical_to_source": self.byte_identical_to_source,
            "flash_ready": self.flash_ready,
            "hardware_tested": self.hardware_tested,
        }


def apply_edits(
    raw: bytes | bytearray | memoryview,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    allow_checksum_repair: bool = False,
) -> BuildResult:
    """Apply bounded map edits and recompute the 4-byte ``0xBFBFC`` checksum."""
    if not isinstance(edits, list):
        raise ValueError("edits must be a JSON list of edit objects")
    data = bytes(raw)
    src_sha = hashlib.sha256(data).hexdigest()
    if expected_source_sha256 is not None:
        if not isinstance(expected_source_sha256, str) or src_sha != expected_source_sha256.strip():
            raise ValueError(
                f"source SHA-256 mismatch: expected {expected_source_sha256!r}, got {src_sha}"
            )

    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise YamahaDensoRh850Error(f"edit refused: {rep.blocked_reason}")
    if not rep.checksum_ok and not allow_checksum_repair:
        raise YamahaDensoRh850Error(
            f"source checksum is invalid ({rep.blocked_reason}); "
            "pass allow_checksum_repair=True to explicitly repair 0xBFBFC"
        )

    before_rec = checksum_record(data)
    assert before_rec is not None
    cs_before = f"0x{before_rec['stored']:08X}"

    resolved, _ = _validate_all_maps(data)
    out = bytearray(data)
    touched: set[int] = set()
    changed_cells = 0

    def _claim(off: int, length: int, label: str) -> None:
        span = set(range(off, off + length))
        if span & touched:
            raise ValueError(f"overlapping edit touching {label} at 0x{off:05X}")
        touched.update(span)

    for idx, ed in enumerate(edits):
        if not isinstance(ed, dict):
            raise ValueError(f"edit[{idx}] must be a JSON object")
        kind = ed.get("kind")
        if kind == "cell":
            extra = set(ed) - {"kind", "map", "row", "col", "raw"}
            if extra:
                raise ValueError(f"edit[{idx}] unknown cell fields: {sorted(extra)}")
            entry = resolved.get(ed.get("map"))  # type: ignore[arg-type]
            if entry is None:
                raise ValueError(f"edit[{idx}] unknown map {ed.get('map')!r}")
            spec = entry[0]
            row = _require_int(ed.get("row"), f"edit[{idx}].row")
            col = _require_int(ed.get("col"), f"edit[{idx}].col")
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            if not (0 <= row < spec.rows and 0 <= col < spec.cols):
                raise ValueError(f"edit[{idx}] ({row},{col}) outside {spec.rows}x{spec.cols}")
            lo, hi = _elem_bounds(spec.elem_bytes, spec.signed)
            if not (lo <= new_raw <= hi):
                raise ValueError(f"edit[{idx}].raw {new_raw} outside {lo}..{hi}")
            off = spec.z_address + (row * spec.cols + col) * spec.elem_bytes
            old_raw = _read_elem(out, off, spec.elem_bytes, spec.signed)
            if spec.category == "ign":
                if abs(new_raw - old_raw) > IGN_DELTA_MAX:
                    raise ValueError(
                        f"edit[{idx}] ignition delta {new_raw - old_raw:+d} exceeds +-{IGN_DELTA_MAX}"
                    )
            else:
                margin = max(int(math.ceil(abs(old_raw) * SCALE_PCT_MAX / 100.0)), CELL_SMALL_ABS_MARGIN)
                if abs(new_raw - old_raw) > margin:
                    raise ValueError(
                        f"edit[{idx}] delta {new_raw - old_raw:+d} exceeds +-{margin} "
                        f"(+-{SCALE_PCT_MAX:.0f}% / min +-{CELL_SMALL_ABS_MARGIN})"
                    )
            _claim(off, spec.elem_bytes, f"{spec.name}[{row},{col}]")
            if new_raw != old_raw:
                _write_elem(out, off, spec.elem_bytes, spec.signed, new_raw)
                changed_cells += 1

        elif kind == "scale":
            extra = set(ed) - {"kind", "map", "pct"}
            if extra:
                raise ValueError(f"edit[{idx}] unknown scale fields: {sorted(extra)}")
            entry = resolved.get(ed.get("map"))  # type: ignore[arg-type]
            if entry is None:
                raise ValueError(f"edit[{idx}] unknown map {ed.get('map')!r}")
            spec = entry[0]
            if spec.category == "ign":
                raise ValueError(f"edit[{idx}] use kind='offset' on ignition maps, not 'scale'")
            pct = _require_num(ed.get("pct"), f"edit[{idx}].pct")
            if not (-SCALE_PCT_MAX <= pct <= SCALE_PCT_MAX):
                raise ValueError(f"edit[{idx}].pct {pct} outside +-{SCALE_PCT_MAX:.0f}%")
            _claim(spec.z_address, spec.byte_size, spec.name)
            factor = 1.0 + pct / 100.0
            lo, hi = _elem_bounds(spec.elem_bytes, spec.signed)
            for i in range(spec.cells):
                off = spec.z_address + i * spec.elem_bytes
                old_raw = _read_elem(out, off, spec.elem_bytes, spec.signed)
                new_raw = max(lo, min(hi, _round_half_away(old_raw * factor)))
                if new_raw != old_raw:
                    _write_elem(out, off, spec.elem_bytes, spec.signed, new_raw)
                    changed_cells += 1

        elif kind == "offset":
            extra = set(ed) - {"kind", "map", "delta_raw"}
            if extra:
                raise ValueError(f"edit[{idx}] unknown offset fields: {sorted(extra)}")
            entry = resolved.get(ed.get("map"))  # type: ignore[arg-type]
            if entry is None:
                raise ValueError(f"edit[{idx}] unknown map {ed.get('map')!r}")
            spec = entry[0]
            if spec.category != "ign":
                raise ValueError(f"edit[{idx}] kind='offset' is allowed on ignition maps only")
            delta = _require_int(ed.get("delta_raw"), f"edit[{idx}].delta_raw")
            if not (-IGN_DELTA_MAX <= delta <= IGN_DELTA_MAX):
                raise ValueError(f"edit[{idx}].delta_raw {delta} exceeds +-{IGN_DELTA_MAX}")
            _claim(spec.z_address, spec.byte_size, spec.name)
            lo, hi = _elem_bounds(spec.elem_bytes, spec.signed)
            for i in range(spec.cells):
                off = spec.z_address + i * spec.elem_bytes
                old_raw = _read_elem(out, off, spec.elem_bytes, spec.signed)
                new_raw = max(lo, min(hi, old_raw + delta))
                if new_raw != old_raw:
                    _write_elem(out, off, spec.elem_bytes, spec.signed, new_raw)
                    changed_cells += 1

        else:
            raise ValueError(
                f"edit[{idx}] unsupported kind {kind!r}; expected 'cell', 'scale', or 'offset'"
            )

    repaired = repair_checksum(out)
    after_rec = checksum_record(repaired)
    assert after_rec is not None
    cs_after = f"0x{after_rec['stored']:08X}"

    pbl_preserved = repaired[PBL_START:PBL_END] == data[PBL_START:PBL_END]
    tail_preserved = repaired[ACTIVE_FLASH_SIZE:] == data[ACTIVE_FLASH_SIZE:]
    if not pbl_preserved or not tail_preserved:
        raise YamahaDensoRh850Error("internal invariant violation: PBL or blank tail altered")

    changed_bytes = sum(1 for a, b in zip(data, repaired) if a != b)
    out_sha = hashlib.sha256(repaired).hexdigest()
    prof = rep.profile
    return BuildResult(
        source_sha256=src_sha,
        output_sha256=out_sha,
        output_bytes=repaired,
        ecu_id=prof.ecu_id,
        hw_id=prof.hw_id,
        part_number=prof.part_number,
        model=prof.model,
        changed_bytes=changed_bytes,
        changed_cells=changed_cells,
        checksum_before=cs_before,
        checksum_after=cs_after,
        checksum_updated=(cs_after != cs_before),
        pbl_preserved=pbl_preserved,
        tail_preserved=tail_preserved,
        byte_identical_to_source=(repaired == data),
    )


def _xdf_axis_xml(
    axis_id: str,
    addr: int,
    count: int,
    unit: str,
    equation: str,
    dec: int,
) -> str:
    return "\n".join((
        f'    <XDFAXIS id="{axis_id}" uniqueid="0x0">',
        f'      <EMBEDDEDDATA mmedtypeflags="0x02" mmedaddress="0x{addr:X}" '
        f'mmedelementsizebits="16" mmedcolcount="{count}" '
        'mmedmajorstridebits="0" mmedminorstridebits="0" />',
        f"      <indexcount>{count}</indexcount>",
        f"      <units>{_xml_escape(unit)}</units>",
        f"      <decimalpl>{dec}</decimalpl>",
        "      <outputtype>1</outputtype>",
        f'      <MATH equation="{equation}"><VAR id="X" /></MATH>',
        "    </XDFAXIS>",
    ))


def export_xdf(raw: bytes | bytearray | memoryview, *, title: str | None = None, all_maps: bool = False) -> str:
    """Emit a TunerPro 1.60 ``.xdf`` from runtime-validated inline 3D headers."""
    data = bytes(raw)
    rep = verify_image(data)
    if rep.profile is None or not rep.layout_ok:
        raise YamahaDensoRh850Error(f"XDF export refused: {rep.blocked_reason}")
    prof = rep.profile
    hdr_title = title or f"Yamaha Denso RH850 {prof.ecu_id} ({prof.part_number}) - {prof.model}"
    desc = (
        f"Generated offline from runtime-validated inline 3D headers for {prof.ecu_id} "
        f"({prof.part_number}, HW {prof.hw_id}, SHA-256 {rep.sha256[:16]}). "
        "Repair 0xBFBFC (BE32 sum32be[0x00000..0xBFE00) == 0x5AA55AA5) via "
        "yamaha_denso_rh850 after editing; leave PBL [0x00000..0x10000) and "
        "boot stamps (0xBF9F8/0xBF9FC/0xBFE00) untouched. ignition_timing_1/2 are "
        "signed i16le (mmedtypeflags=0x03). Offline only; hardware_tested=false."
    )
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<XDFFORMAT version="1.60">',
        "  <XDFHEADER>",
        "    <flags>0x1</flags>",
        "    <fileversion>1.0</fileversion>",
        f"    <deftitle>{_xml_escape(hdr_title)}</deftitle>",
        f"    <description>{_xml_escape(desc)}</description>",
        "    <author>GuzziOnBoard (clean-room inline RH850 header export)</author>",
        '    <BASEOFFSET offset="0" subtract="0" />',
        '    <DEFAULTS datasizeinbits="16" sigdigits="2" outputtype="1" '
        'signed="0" lsbfirst="1" float="0" />',
        f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{FLASH_SIZE:X}" '
        'regioncolor="0x0" regionflags="0x0" name="P-Flash" '
        'desc="Yamaha Denso RH850 1 MiB padded (768 KiB active)" />',
        "  </XDFHEADER>",
    ]
    uid = 0x800
    for spec in MAP_SPECS.values():
        if not all_maps and not spec.compact:
            continue
        uid += 1
        bits = spec.elem_bytes * 8
        stride = spec.cols * bits
        tflags = "0x03" if (spec.elem_bytes > 1 and spec.signed) else ("0x02" if spec.elem_bytes > 1 else ("0x01" if spec.signed else "0x00"))
        lines.extend((
            f'  <XDFTABLE uniqueid="0x{uid:X}" flags="0x0">',
            f"    <title>{_xml_escape(spec.name)}</title>",
            f"    <description>{_xml_escape(spec.note)} (hdr 0x{spec.header_offset:05X})</description>",
            _xdf_axis_xml("x", spec.x_address, spec.cols, spec.x_unit, spec.x_eq, spec.x_dec),
            _xdf_axis_xml("y", spec.y_address, spec.rows, spec.y_unit, "X", 0),
            '    <XDFAXIS id="z">',
            f'      <EMBEDDEDDATA mmedtypeflags="{tflags}" mmedaddress="0x{spec.z_address:X}" '
            f'mmedelementsizebits="{bits}" mmedrowcount="{spec.rows}" '
            f'mmedcolcount="{spec.cols}" mmedmajorstridebits="{stride}" mmedminorstridebits="0" />',
            f"      <units>{_xml_escape(spec.z_unit)}</units>",
            f"      <decimalpl>{spec.z_dec}</decimalpl>",
            "      <outputtype>1</outputtype>",
            f'      <MATH equation="{spec.z_eq}"><VAR id="X" /></MATH>',
            "    </XDFAXIS>",
            "  </XDFTABLE>",
        ))
    lines.append("</XDFFORMAT>")
    return "\n".join(lines) + "\n"


def format_report(info: dict[str, Any]) -> str:
    """Format an ``inspect_image`` payload as concise plain text."""
    v = info["verification"]
    lines = [
        f"File: {info.get('path', '<memory>')} ({v['size']} bytes, sha256={v['sha256'][:16]}...)",
        f"ECU: {v.get('ecu_id') or '?'} / HW {v.get('hw_id') or '?'} / {v.get('part_number') or '?'} — {v.get('model') or 'unrecognised'}",
        f"PBL: {v.get('pbl_banner') or '?'}  Build: {v.get('build_string') or '?'}",
        f"Status: ok={v['ok']} layout_ok={v['layout_ok']} checksum_ok={v['checksum_ok']} repairable={v['repairable']}",
    ]
    cs = v.get("checksum")
    if cs:
        lines.append(
            f"  PBL  [0x00000..0x0FFFF] @0x0FFFC={cs['pbl']['stored']} sum32be={cs['pbl']['sum32be']} ok={cs['pbl']['ok']} (read-only)"
        )
        lines.append(
            f"  APP  [0x10000..0xBFDFF] @0xBFBFC={cs['app']['stored']} expected={cs['app']['computed']} sum32be={cs['app']['sum32be']} ok={cs['app']['ok']}"
        )
        lines.append(
            f"  FULL [0x00000..0xBFDFF] sum32be={cs['full_active']['sum32be']} target=0x5AA55AA5 ok={cs['full_active']['ok']}"
        )
        lines.append(
            f"  Boot stamps ok={cs['boot_stamps_ok']}  Header ok={cs['header_ok']}  Entry={cs['entry_point']} ok={cs['entry_ok']}"
        )
    if v.get("blocked_reason"):
        lines.append(f"Blocked: {v['blocked_reason']}")
    summ = info.get("inline_3d_summary")
    if summ:
        lines.append(
            f"Inline 3D maps in {summ['scan_range']}: {summ['total_headers']} total "
            f"({summ['aligned_4_headers']} 4-byte aligned, {summ['named_editable']} named editable, "
            f"{summ['unlabeled_count']} unlabeled)"
        )
    if info.get("maps"):
        lines.append("Named candidate maps:")
        for name, m in info["maps"].items():
            kind = f"{'i' if m['signed'] else 'u'}{m['elem_bytes'] * 8}"
            lines.append(
                f"  {name:18s} {m['z_offset']} {m['rows']:2d}x{m['cols']:2d} {kind:3s} "
                f"raw={m['raw_range']} disp={m['display_range']} {m['z_unit']}"
            )
    lines.append("Offline only (flash_ready=false, hardware_tested=false).")
    return "\n".join(lines)
