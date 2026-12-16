"""Offline Delphi MT05.2 (Infineon XC164CS, 256 KiB) verifier, editor and XDF exporter.

Clean-room derivation from the disassembly and memory-map analysis in
``Njavris/m05.2`` (pinned at ``e71e243273d5fd626ee296b88c390da58472556c``, MIT
License for original analysis/docs/tools; ``NOTICE`` excludes vendor firmware
dumps, calibration data, Ghidra decompiler output, and derived tables). No
vendor firmware bytes, calibration payloads, decompiler output, seed/key
unlock routines, or K-Line/CAN transports are included here.

Checksum algorithm (``checksum16_be`` at physical ``0xC0037E``, called by
``boot_main`` at ``0xC00200`` and ``cal_checksum`` at ``0xC11B9A``; file offset
``= physical - 0xC00000``):

* Sum big-endian 16-bit words (``>H``) modulo ``2**16`` over ``[start, end)``.
* Store the resulting 16-bit value **little-endian** (``<H``):

  - ``boot``:        ``[0x00000, 0x01FFE)`` -> LE16 at ``0x01FFE`` (arg ``0xC01FFD``)
  - ``calibration``: ``[0x05000, 0x0AFFE)`` -> LE16 at ``0x0AFFE`` (arg ``0xC0AFFD``)
  - ``application``: ``[0x0B000, 0x3FFFC)`` -> LE16 at ``0x3FFFE`` (arg ``0xC3FFFB``)

* The LE16 word at ``0x3FFFC`` is the application-valid magic word, **excluded**
  from the application checksum (upstream ``tools/ecu_tool/src/main.c:208``
  erroneously passes length ``0x34FFE`` instead of ``0x34FFC``). When it equals
  ``0xAA00``, ``boot_main`` bypasses boot and application checksum checks; this
  module always evaluates the stored sums verbatim and refuses to repair or edit
  an image carrying the ``0xAA00`` bypass magic.

* Unchecked regions preserved byte-for-byte: ``0x02000..0x04000`` (secondary
  boot/reserved) and ``0x04000..0x05000`` (adaptation log ``0x04000..0x04D00``
  plus tail).

Scope boundaries:
* Checksum verification works on any 256 KiB image matching the XC164CS
  128-slot ``JMPS`` (``0xFA``) vector table and ``0x10000`` application
  trampoline. Repair updates **only** the calibration checksum (``0x0AFFE``)
  and refuses if ``boot`` or ``application`` is invalid or ``0xAA00`` is set.
* Table inspection, bounded editing, and TunerPro 1.60 XDF export are strictly
  gated to verified firmware profiles with matching self-describing table
  headers (currently ``ht007r1504`` / ``D000101`` / ``28097344``, Mash Black
  Seven 125 Euro 4 2018: 10 tables — 1× 9×9 candidate VE/load map and 9
  provisional 1D curves). All other 256 KiB MT05.2 builds are checksum-only.
* 128 KiB Delphi MT05 (``XC164CM``), Delphi MT05.3 (CAN, ``SPC5634``/``SPC572L``),
  and Harley-Davidson Delphi CAN ECUs (``MC9S12XEP768``, often mislabelled
  "MT05") are refused.
"""
from __future__ import annotations

import hashlib
import math
import struct
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

UPSTREAM_REF = "e71e243273d5fd626ee296b88c390da58472556c"
UPSTREAM_SOURCE = f"https://github.com/Njavris/m05.2/tree/{UPSTREAM_REF}"
UPSTREAM_LICENSE = (
    "MIT (original analysis/docs/tools; NOTICE excludes vendor dumps and derived data)"
)

PHYS_BASE = 0xC00000
FLASH_SIZE = 0x40000  # 262,144 bytes (XC164CS-32)
MT05_128K_SIZE = 0x20000  # 131,072 bytes (XC164CM-16; not claimed)

VECTOR_TABLE_SLOTS = 128
VECTOR_SLOT_SIZE = 4
VECTOR_TABLE_SIZE = VECTOR_TABLE_SLOTS * VECTOR_SLOT_SIZE  # 0x200
C166_JMPS_OPCODE = 0xFA
APP_ENTRY_OFFSET = 0x10000  # 0xC10000

BOOT_START = 0x00000
BOOT_END = 0x01FFE
BOOT_CSUM_OFFSET = 0x01FFE

BOOT_EXT_START = 0x02000
BOOT_EXT_END = 0x04000

ADAPT_START = 0x04000
ADAPT_END = 0x04D00
CONFIG_TAIL_START = 0x04D00
CONFIG_TAIL_END = 0x05000

CAL_START = 0x05000
CAL_END = 0x0AFFE
CAL_CSUM_OFFSET = 0x0AFFE

APP_START = 0x0B000
APP_END = 0x3FFFC  # 0x34FFC bytes; excludes 2-byte magic at 0x3FFFC
APP_MAGIC_OFFSET = 0x3FFFC
APP_MAGIC_BYPASS = 0xAA00
APP_CSUM_OFFSET = 0x3FFFE

CAL_ID_OFFSET = 0x05000
CAL_ID_LEN = 8
FOOTER_HDR_OFFSET = 0x3FFE0
FOOTER_HDR_LEN = 6
SW_ID_OFFSET = 0x3FFE6
SW_ID_LEN = 14
HW_ID_OFFSET = 0x3FFF4
HW_ID_LEN = 8

# Conservative raw-unit offline edit bounds (never widens beyond storage width).
SCALE_PCT_MAX = 25.0
OFFSET_RAW_MAX_U8 = 64
OFFSET_RAW_MAX_U16 = 4096

# Real upstream read-dump SHA-256 digests and expected (boot, cal, app) LE16
# checksums verified against Njavris/m05.2@e71e2432 (no binaries bundled).
VERIFIED_UPSTREAM_DUMPS: dict[str, dict[str, Any]] = {
    "e413f54ffa1c2c53cedaa603dd9d572e4b5485310d83ab477332efbd933a37d2": {
        "files": ("dumps/mash_dump.bin", "dumps/mash_dump_1.bin"),
        "checksums": (0xEE88, 0x8D79, 0x25C2),
    },
    "b67c1d01e07ed8b063c24dcc70a5ca442f1243431846ba1e33b3f7da48356eaf": {
        "files": ("dumps/mash_dump_05_0_2.bin",),
        "checksums": (0xEE88, 0x8D79, 0x25C2),
    },
    "67eb490fed7dcdf20f1f8abe9a0baca5e582d74641cba649ac4e5783ac8b4295": {
        "files": ("dumps/mash_dump_05_2_2.bin",),
        "checksums": (0xEE88, 0x8D79, 0x25C2),
    },
}

NOT_CLAIMED: dict[str, str] = {
    "128 KiB Delphi MT05 (XC164CM-16)": (
        "Refused; only 256 KiB XC164CS MT05.2 layout and checksum ranges are "
        "verified here. 128 KiB slot offsets are not confirmed on a real dump."
    ),
    "Delphi MT05.3 (CAN, SPC5634/SPC572L)": (
        "Different MCU family and CAN-only architecture; refused."
    ),
    "Harley-Davidson Delphi CAN (MC9S12XEP768)": (
        "Sometimes informally called 'MT05', but uses a different MCU, firmware, "
        "and wiring (see docs/HARLEY_TUNING.md); refused."
    ),
    "Unmapped 256 KiB MT05.2 firmware builds": (
        "Checksum inspection and calibration-block checksum repair work on any "
        "256 KiB XC164CS MT05.2 image matching the vector/trampoline gate, but "
        "table editing and XDF export are refused unless the exact software, "
        "calibration, and hardware IDs match a verified profile and all table "
        "headers validate."
    ),
    "Table semantics, axes, and units": (
        "For ht007r1504/D000101, only ve_load_map (0x0794A, 9x9 u8) is "
        "identified as a candidate VE/load surface (calc_load @0xC1FD9C); the "
        "other 9 curves are provisional and edited strictly as raw counts. "
        "Exact table-to-axis descriptor bindings and engineering units remain "
        "unconfirmed, so exported XDF axes are plain 0-based indices."
    ),
    "Boot/application code checksum re-signing": (
        "repair_checksums and build only update the calibration checksum at "
        "0x0AFFE. If boot (0x01FFE) or application (0x3FFFE) fails verification, "
        "repair and editing are refused rather than certifying altered code."
    ),
    "Application bypass magic (0x3FFFC == 0xAA00)": (
        "Reported explicitly and never written. When set, boot_main skips boot "
        "and app checks, so repair and editing are refused. Note: 0x3FFFC is "
        "excluded from the app checksum (fixing upstream ecu_tool main.c:208, "
        "which passed length 0x34FFE instead of 0x34FFC)."
    ),
    "Adaptation log & secondary boot": (
        "0x02000..0x04000 and 0x04000..0x05000 (adaptation log 0x04000..0x04D00) "
        "lie outside all three checksums and are preserved byte-for-byte."
    ),
    "Security access / flashing / transport": (
        "No K-Line (ISO 14230) or CAN (ISO 15765) transport, no 0x27 seed/key "
        "implementation (fixed 0x1234->0x8474 is cited in docs only), and no "
        "emissions-device or immobilizer edits."
    ),
    "Hardware / flash round-trip validation": (
        "Derived from static disassembly and 4 real read dumps (unflashed). "
        "Upstream ecu_tool marks calibration writing experimental; "
        "hardware_tested is False."
    ),
}


@dataclass(frozen=True)
class TableSpec:
    name: str
    header_offset: int
    kind: str  # "tbl8", "tbl16", "tbl2d"
    rows: int
    cols: int
    shift: int | None
    elem_bytes: int
    caller: str
    confidence: str  # "candidate" or "provisional"
    note: str

    @property
    def header_size(self) -> int:
        return 3 if self.kind == "tbl2d" else 2

    @property
    def data_offset(self) -> int:
        return self.header_offset + self.header_size

    @property
    def byte_size(self) -> int:
        return self.rows * self.cols * self.elem_bytes

    @property
    def end_offset(self) -> int:
        return self.data_offset + self.byte_size

    @property
    def raw_max(self) -> int:
        return (1 << (self.elem_bytes * 8)) - 1

    @property
    def expected_header(self) -> bytes:
        if self.kind == "tbl8":
            assert self.shift is not None
            return bytes((self.cols, self.shift))
        if self.kind == "tbl16":
            return struct.pack("<H", self.cols)
        if self.kind == "tbl2d":
            assert self.shift is not None
            return bytes((self.cols, self.rows, self.shift))
        raise ValueError(f"unsupported table kind {self.kind!r}")


@dataclass(frozen=True)
class AxisDescriptorRef:
    offset: int
    expected_count: int
    note: str


@dataclass(frozen=True)
class ProfileSpec:
    key: str
    sw_id: str
    cal_id: str
    hw_id: str
    label: str
    evidence: str
    tables: tuple[TableSpec, ...]
    axis_refs: tuple[AxisDescriptorRef, ...]

    def table_map(self) -> dict[str, TableSpec]:
        return {t.name: t for t in self.tables}


_HT007R1504_TABLES: tuple[TableSpec, ...] = (
    TableSpec(
        name="calc_limit2_a",
        header_offset=0x0784C,
        kind="tbl8",
        rows=1,
        cols=17,
        shift=1,
        elem_bytes=1,
        caller="calc_limit2 @0xC201AE",
        confidence="provisional",
        note="17-point u8 curve (shift=1); raw counts only, axis/units unconfirmed.",
    ),
    TableSpec(
        name="calc_limit2_b",
        header_offset=0x07860,
        kind="tbl8",
        rows=1,
        cols=17,
        shift=1,
        elem_bytes=1,
        caller="calc_limit2 @0xC201AE",
        confidence="provisional",
        note="17-point u8 curve (shift=1); raw counts only, axis/units unconfirmed.",
    ),
    TableSpec(
        name="calc_limit3_a",
        header_offset=0x07874,
        kind="tbl8",
        rows=1,
        cols=17,
        shift=1,
        elem_bytes=1,
        caller="calc_limit3 @0xC202EE",
        confidence="provisional",
        note="17-point u8 curve (shift=1); raw counts only, axis/units unconfirmed.",
    ),
    TableSpec(
        name="calc_limit3_b",
        header_offset=0x078D8,
        kind="tbl8",
        rows=1,
        cols=6,
        shift=0,
        elem_bytes=1,
        caller="calc_limit3 @0xC202EE",
        confidence="provisional",
        note="6-point u8 curve (shift=0); raw counts only, axis/units unconfirmed.",
    ),
    TableSpec(
        name="calc_limit3_c",
        header_offset=0x078E2,
        kind="tbl8",
        rows=1,
        cols=17,
        shift=0,
        elem_bytes=1,
        caller="calc_limit3 @0xC202EE",
        confidence="provisional",
        note="17-point u8 curve (shift=0); raw counts only, axis/units unconfirmed.",
    ),
    TableSpec(
        name="calc_limit_shared",
        header_offset=0x07912,
        kind="tbl16",
        rows=1,
        cols=17,
        shift=None,
        elem_bytes=2,
        caller="calc_limit1/2/3 @0xC200AA/0xC201AE/0xC202EE",
        confidence="provisional",
        note="17-point unsigned LE16 curve shared by calc_limit1/2/3; raw counts only, axis/units unconfirmed.",
    ),
    TableSpec(
        name="ve_load_map",
        header_offset=0x0794A,
        kind="tbl2d",
        rows=9,
        cols=9,
        shift=1,
        elem_bytes=1,
        caller="calc_load @0xC1FD9C",
        confidence="candidate",
        note=(
            "9x9 u8 candidate VE/load map (header [cols=9, rows=9, shift=1]); "
            "live 21 01 FVE1 uses 100/256 %/count, but exact scaling and axis "
            "descriptor bindings remain unconfirmed so cells edit as raw counts."
        ),
    ),
    TableSpec(
        name="calc_load_a",
        header_offset=0x0799E,
        kind="tbl8",
        rows=1,
        cols=9,
        shift=0,
        elem_bytes=1,
        caller="calc_load @0xC1FD9C",
        confidence="provisional",
        note="9-point u8 curve (shift=0); raw counts only, axis/units unconfirmed.",
    ),
    TableSpec(
        name="calc_load_b",
        header_offset=0x079AA,
        kind="tbl8",
        rows=1,
        cols=9,
        shift=0,
        elem_bytes=1,
        caller="calc_load @0xC1FD9C",
        confidence="provisional",
        note="9-point u8 curve (shift=0); raw counts only, axis/units unconfirmed.",
    ),
    TableSpec(
        name="calc_load_c",
        header_offset=0x079B6,
        kind="tbl8",
        rows=1,
        cols=17,
        shift=0,
        elem_bytes=1,
        caller="calc_load @0xC1FD9C",
        confidence="provisional",
        note="17-point u8 curve (shift=0); raw counts only, axis/units unconfirmed.",
    ),
)

_HT007R1504_AXIS_REFS: tuple[AxisDescriptorRef, ...] = (
    AxisDescriptorRef(0x0B50A, 6, "DPP1-mapped app-flash descriptor (count, min, max u16 LE); binding unconfirmed"),
    AxisDescriptorRef(0x0B510, 17, "DPP1-mapped app-flash descriptor (count, min, max u16 LE); binding unconfirmed"),
    AxisDescriptorRef(0x0B552, 17, "DPP1-mapped app-flash descriptor (count, min, max u16 LE; min may be signed); binding unconfirmed"),
    AxisDescriptorRef(0x0B55E, 9, "DPP1-mapped app-flash descriptor (count, min, max u16 LE); binding unconfirmed"),
    AxisDescriptorRef(0x0B564, 9, "DPP1-mapped app-flash descriptor (count, min, max u16 LE); binding unconfirmed"),
)

VERIFIED_PROFILES: dict[tuple[str, str, str], ProfileSpec] = {
    ("ht007r1504", "D000101", "28097344"): ProfileSpec(
        key="mash_black_seven_125_ht007r1504",
        sw_id="ht007r1504",
        cal_id="D000101",
        hw_id="28097344",
        label="Mash Black Seven 125 Euro 4 (2018)",
        evidence="disassembly + 4 real read dumps (unflashed)",
        tables=_HT007R1504_TABLES,
        axis_refs=_HT007R1504_AXIS_REFS,
    ),
}


def checksum16_be(data: bytes | bytearray | memoryview, start: int, end: int) -> int:
    """Return ``checksum16_be`` (``0xC0037E``): sum of BE16 words over ``[start, end)`` mod 2^16."""
    if start < 0 or end < start or end > len(data) or (end - start) % 2 != 0:
        raise ValueError(
            f"invalid checksum range [0x{start:X}, 0x{end:X}) for length {len(data)}"
        )
    count = (end - start) // 2
    if count == 0:
        return 0
    return sum(struct.unpack_from(f">{count}H", data, start)) & 0xFFFF


def is_candidate(raw: bytes | bytearray | memoryview) -> bool:
    """Strict structural check for a 256 KiB Infineon XC164CS Delphi MT05.2 flash dump."""
    if len(raw) != FLASH_SIZE:
        return False
    # Every slot of the 128-entry default C166SV2 vector table must be JMPS (0xFA).
    for off in range(0, VECTOR_TABLE_SIZE, VECTOR_SLOT_SIZE):
        if raw[off] != C166_JMPS_OPCODE:
            return False
        seg = raw[off + 1]
        lo = raw[off + 2]
        hi = raw[off + 3]
        if seg == 0 and lo == 0 and hi == 0:
            continue
        if not (0xC0 <= seg <= 0xC3) or (lo & 1):
            return False
    # Reset vector (slot 0) must target an even address inside boot code (0xC0:0x0200..0x1FFC).
    reset_seg = raw[1]
    reset_off = raw[2] | (raw[3] << 8)
    if reset_seg != 0xC0 or not (VECTOR_TABLE_SIZE <= reset_off < BOOT_END) or (reset_off & 1):
        return False
    # Application handoff trampoline at 0xC10000 (file 0x10000) must be JMPS into 0xC1..0xC3.
    app_op = raw[APP_ENTRY_OFFSET]
    app_seg = raw[APP_ENTRY_OFFSET + 1]
    app_lo = raw[APP_ENTRY_OFFSET + 2]
    if app_op != C166_JMPS_OPCODE or not (0xC1 <= app_seg <= 0xC3) or (app_lo & 1):
        return False
    return True


def _clean_ascii(chunk: bytes) -> str:
    trimmed = chunk.rstrip(b"\x00 ")
    if not trimmed:
        return ""
    if not all(0x20 <= b <= 0x7E for b in trimmed):
        return ""
    return trimmed.decode("ascii")


def extract_metadata(data: bytes) -> dict[str, Any]:
    reset_off = struct.unpack_from("<H", data, 2)[0]
    app_seg = data[APP_ENTRY_OFFSET + 1]
    app_off = struct.unpack_from("<H", data, APP_ENTRY_OFFSET + 2)[0]
    active_vectors = sum(
        1
        for off in range(0, VECTOR_TABLE_SIZE, VECTOR_SLOT_SIZE)
        if data[off + 1 : off + 4] != b"\x00\x00\x00"
    )
    app_magic = struct.unpack_from("<H", data, APP_MAGIC_OFFSET)[0]
    return {
        "cal_id": _clean_ascii(data[CAL_ID_OFFSET : CAL_ID_OFFSET + CAL_ID_LEN]),
        "sw_id": _clean_ascii(data[SW_ID_OFFSET : SW_ID_OFFSET + SW_ID_LEN]),
        "hw_id": _clean_ascii(data[HW_ID_OFFSET : HW_ID_OFFSET + HW_ID_LEN]),
        "footer_header_hex": data[FOOTER_HDR_OFFSET : FOOTER_HDR_OFFSET + FOOTER_HDR_LEN].hex(),
        "reset_vector": f"0xC0:{reset_off:04X}",
        "app_entry_vector": f"0x{app_seg:02X}:{app_off:04X}",
        "active_vectors": active_vectors,
        "app_magic": app_magic,
        "app_magic_hex": f"0x{app_magic:04X}",
        "magic_bypass": app_magic == APP_MAGIC_BYPASS,
    }


def checksum_records(raw: bytes | bytearray | memoryview) -> list[dict[str, Any]]:
    """Return ``ecu_image_checksums`` verifier records, or ``[]`` if not an MT05.2 dump."""
    if not is_candidate(raw):
        return []
    app_magic = struct.unpack_from("<H", raw, APP_MAGIC_OFFSET)[0]
    specs = (
        ("boot", BOOT_START, BOOT_END, BOOT_CSUM_OFFSET),
        ("calibration", CAL_START, CAL_END, CAL_CSUM_OFFSET),
        ("application", APP_START, APP_END, APP_CSUM_OFFSET),
    )
    records: list[dict[str, Any]] = []
    for block, start, end, csum_off in specs:
        stored = struct.unpack_from("<H", raw, csum_off)[0]
        computed = checksum16_be(raw, start, end)
        rec: dict[str, Any] = {
            "algorithm": "delphi_mt05_2",
            "block": block,
            "start": start,
            "end": end,
            "checksum_offset": csum_off,
            "stored": stored,
            "computed": computed,
            "ok": stored == computed,
        }
        if block == "application":
            rec["magic_offset"] = APP_MAGIC_OFFSET
            rec["magic"] = app_magic
            rec["magic_bypass"] = app_magic == APP_MAGIC_BYPASS
        records.append(rec)
    return records


def repair_checksums(raw: bytes | bytearray | memoryview) -> bytes:
    """Recompute and write **only** the calibration LE16 checksum at ``0x0AFFE``.

    Refuses non-candidate images, images with the ``0xAA00`` bypass magic set
    at ``0x3FFFC``, and images whose ``boot`` or ``application`` checksum does
    not match (never silently certifies altered firmware code).
    """
    data = bytes(raw)
    recs = checksum_records(data)
    if not recs:
        raise ValueError("image does not match the 256 KiB Delphi MT05.2 XC164CS structure")
    boot_rec, _, app_rec = recs
    if app_rec["magic_bypass"]:
        raise ValueError(
            f"refusing repair: application bypass magic 0x{APP_MAGIC_BYPASS:04X} "
            f"is set at 0x{APP_MAGIC_OFFSET:05X}"
        )
    if not boot_rec["ok"]:
        raise ValueError(
            f"refusing repair: boot checksum mismatch at 0x{BOOT_CSUM_OFFSET:05X} "
            f"(stored 0x{boot_rec['stored']:04X}, computed 0x{boot_rec['computed']:04X}); "
            "boot code is never re-signed"
        )
    if not app_rec["ok"]:
        raise ValueError(
            f"refusing repair: application checksum mismatch at 0x{APP_CSUM_OFFSET:05X} "
            f"(stored 0x{app_rec['stored']:04X}, computed 0x{app_rec['computed']:04X}); "
            "application code is never re-signed"
        )
    out = bytearray(data)
    new_cal = checksum16_be(out, CAL_START, CAL_END)
    struct.pack_into("<H", out, CAL_CSUM_OFFSET, new_cal)
    return bytes(out)


def repair_checksum_safe(raw: bytes | bytearray | memoryview) -> bytes:
    """``ecu_image_checksums.REPAIRERS`` adapter: returns input unchanged on refusal."""
    data = bytes(raw)
    try:
        return repair_checksums(data)
    except ValueError:
        return data


def _validate_table_headers(data: bytes, profile: ProfileSpec) -> tuple[bool, list[str]]:
    errors: list[str] = []
    for spec in profile.tables:
        if spec.header_offset < CAL_START + CAL_ID_LEN or spec.end_offset > CAL_END:
            errors.append(f"{spec.name}: outside calibration window")
            continue
        actual = data[spec.header_offset : spec.header_offset + spec.header_size]
        expected = spec.expected_header
        if actual != expected:
            errors.append(
                f"{spec.name} @0x{spec.header_offset:05X}: header {actual.hex()} != {expected.hex()}"
            )
    return not errors, errors


@dataclass(frozen=True)
class BlockCheck:
    block: str
    start: int
    end: int
    checksum_offset: int
    stored: int
    computed: int
    ok: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "block": self.block,
            "start": f"0x{self.start:05X}",
            "end": f"0x{self.end:05X}",
            "length": self.end - self.start,
            "checksum_offset": f"0x{self.checksum_offset:05X}",
            "stored": f"0x{self.stored:04X}",
            "computed": f"0x{self.computed:04X}",
            "ok": self.ok,
        }


@dataclass(frozen=True)
class VerifyReport:
    size: int
    sha256: str
    candidate: bool
    ok: bool
    checksums_ok: bool
    layout_ok: bool
    headers_ok: bool
    editable: bool
    magic_bypass: bool
    metadata: dict[str, Any] | None
    boot: BlockCheck | None
    calibration: BlockCheck | None
    application: BlockCheck | None
    profile: ProfileSpec | None
    header_errors: tuple[str, ...]
    upstream_dump_files: tuple[str, ...] | None
    adaptation: dict[str, Any] | None
    boot_ext_sha256: str | None
    blocked_reason: str | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "size": self.size,
            "expected_size": FLASH_SIZE,
            "sha256": self.sha256,
            "candidate": self.candidate,
            "ok": self.ok,
            "checksums_ok": self.checksums_ok,
            "layout_ok": self.layout_ok,
            "headers_ok": self.headers_ok,
            "editable": self.editable,
            "magic_bypass": self.magic_bypass,
            "metadata": self.metadata,
            "checksums": (
                {
                    "boot": self.boot.as_dict(),
                    "calibration": self.calibration.as_dict(),
                    "application": self.application.as_dict(),
                }
                if self.boot and self.calibration and self.application
                else None
            ),
            "profile": (
                {
                    "key": self.profile.key,
                    "label": self.profile.label,
                    "sw_id": self.profile.sw_id,
                    "cal_id": self.profile.cal_id,
                    "hw_id": self.profile.hw_id,
                    "evidence": self.profile.evidence,
                    "table_count": len(self.profile.tables),
                }
                if self.profile is not None
                else None
            ),
            "header_errors": list(self.header_errors),
            "upstream_dump_match": list(self.upstream_dump_files) if self.upstream_dump_files else None,
            "adaptation": self.adaptation,
            "boot_ext_sha256": self.boot_ext_sha256,
            "blocked_reason": self.blocked_reason,
            "algorithm": "delphi_mt05_2",
            "flash_ready": False,
            "hardware_tested": False,
        }


def verify_image(raw: bytes | bytearray | memoryview) -> VerifyReport:
    """Inspect structural identity, 3-block checksums, bypass magic, and profile headers."""
    data = bytes(raw)
    sha = hashlib.sha256(data).hexdigest()
    dump_info = VERIFIED_UPSTREAM_DUMPS.get(sha)
    dump_files = tuple(dump_info["files"]) if dump_info else None

    if len(data) != FLASH_SIZE:
        extra = " (128 KiB XC164CM MT05 is not supported)" if len(data) == MT05_128K_SIZE else ""
        return VerifyReport(
            size=len(data),
            sha256=sha,
            candidate=False,
            ok=False,
            checksums_ok=False,
            layout_ok=False,
            headers_ok=False,
            editable=False,
            magic_bypass=False,
            metadata=None,
            boot=None,
            calibration=None,
            application=None,
            profile=None,
            header_errors=(),
            upstream_dump_files=dump_files,
            adaptation=None,
            boot_ext_sha256=None,
            blocked_reason=f"wrong size {len(data)} bytes (expected {FLASH_SIZE}){extra}",
        )

    if not is_candidate(data):
        return VerifyReport(
            size=len(data),
            sha256=sha,
            candidate=False,
            ok=False,
            checksums_ok=False,
            layout_ok=False,
            headers_ok=False,
            editable=False,
            magic_bypass=False,
            metadata=None,
            boot=None,
            calibration=None,
            application=None,
            profile=None,
            header_errors=(),
            upstream_dump_files=dump_files,
            adaptation=None,
            boot_ext_sha256=None,
            blocked_reason=(
                "not a Delphi MT05.2 XC164CS 256 KiB image "
                "(requires 128 JMPS 0xFA vector slots, 0xC0 reset vector, "
                "and 0xC1..0xC3 JMPS trampoline at 0x10000)"
            ),
        )

    meta = extract_metadata(data)
    recs = checksum_records(data)
    boot_r, cal_r, app_r = recs
    boot = BlockCheck("boot", BOOT_START, BOOT_END, BOOT_CSUM_OFFSET, boot_r["stored"], boot_r["computed"], boot_r["ok"])
    cal = BlockCheck("calibration", CAL_START, CAL_END, CAL_CSUM_OFFSET, cal_r["stored"], cal_r["computed"], cal_r["ok"])
    app = BlockCheck("application", APP_START, APP_END, APP_CSUM_OFFSET, app_r["stored"], app_r["computed"], app_r["ok"])

    adapt_slice = data[ADAPT_START:ADAPT_END]
    adaptation = {
        "start": f"0x{ADAPT_START:05X}",
        "end": f"0x{ADAPT_END:05X}",
        "size": len(adapt_slice),
        "sha256": hashlib.sha256(adapt_slice).hexdigest(),
        "non_zero_bytes": sum(1 for b in adapt_slice if b != 0),
        "non_ff_bytes": sum(1 for b in adapt_slice if b != 0xFF),
        "note": "Unchecked adaptation log; preserved byte-for-byte on edit and checksum repair.",
    }
    boot_ext_sha = hashlib.sha256(data[BOOT_EXT_START:BOOT_EXT_END]).hexdigest()

    profile = VERIFIED_PROFILES.get((meta["sw_id"], meta["cal_id"], meta["hw_id"]))
    if profile is not None:
        headers_ok, hdr_errs = _validate_table_headers(data, profile)
    else:
        headers_ok, hdr_errs = False, []

    magic_bypass = bool(meta["magic_bypass"])
    checksums_ok = boot.ok and cal.ok and app.ok
    ok = checksums_ok and not magic_bypass
    layout_ok = profile is not None and headers_ok
    editable = layout_ok and boot.ok and app.ok and not magic_bypass

    blocked: str | None = None
    if magic_bypass:
        blocked = (
            f"application bypass magic 0x{APP_MAGIC_BYPASS:04X} is set at "
            f"0x{APP_MAGIC_OFFSET:05X}; repair and editing refused"
        )
    elif not boot.ok:
        blocked = (
            f"boot checksum mismatch at 0x{BOOT_CSUM_OFFSET:05X} "
            f"(stored 0x{boot.stored:04X}, computed 0x{boot.computed:04X})"
        )
    elif not app.ok:
        blocked = (
            f"application checksum mismatch at 0x{APP_CSUM_OFFSET:05X} "
            f"(stored 0x{app.stored:04X}, computed 0x{app.computed:04X})"
        )
    elif profile is None:
        blocked = (
            f"unmapped MT05.2 firmware (sw={meta['sw_id']!r}, cal={meta['cal_id']!r}, "
            f"hw={meta['hw_id']!r}) — checksum verify/repair only, table editing refused"
        )
    elif not headers_ok:
        blocked = f"table header mismatch: {'; '.join(hdr_errs)}"
    elif not cal.ok:
        blocked = (
            f"calibration checksum mismatch at 0x{CAL_CSUM_OFFSET:05X} "
            f"(stored 0x{cal.stored:04X}, computed 0x{cal.computed:04X}); "
            "pass allow_checksum_repair=true to edit and recompute"
        )

    return VerifyReport(
        size=len(data),
        sha256=sha,
        candidate=True,
        ok=ok,
        checksums_ok=checksums_ok,
        layout_ok=layout_ok,
        headers_ok=headers_ok,
        editable=editable,
        magic_bypass=magic_bypass,
        metadata=meta,
        boot=boot,
        calibration=cal,
        application=app,
        profile=profile,
        header_errors=tuple(hdr_errs),
        upstream_dump_files=dump_files,
        adaptation=adaptation,
        boot_ext_sha256=boot_ext_sha,
        blocked_reason=blocked,
    )


def _read_cell(buf: bytes | bytearray, off: int, elem_bytes: int) -> int:
    if elem_bytes == 1:
        return buf[off]
    return int(struct.unpack_from("<H", buf, off)[0])


def _read_table_grid(data: bytes, spec: TableSpec) -> list[list[int]]:
    grid: list[list[int]] = []
    for r in range(spec.rows):
        row_vals = [
            _read_cell(data, spec.data_offset + (r * spec.cols + c) * spec.elem_bytes, spec.elem_bytes)
            for c in range(spec.cols)
        ]
        grid.append(row_vals)
    return grid


def inspect_image(raw: bytes | bytearray | memoryview, path: str, *, map_name: str | None = None) -> dict[str, Any]:
    """Read-only inspection of a 256 KiB Delphi MT05.2 flash dump."""
    data = bytes(raw)
    rep = verify_image(data)
    if not rep.candidate:
        raise ValueError(rep.blocked_reason or "not a Delphi MT05.2 256 KiB image")

    tables_out: list[dict[str, Any]] = []
    selected: dict[str, Any] | None = None
    axis_refs_out: list[dict[str, Any]] = []

    if rep.profile is not None and rep.headers_ok:
        for spec in rep.profile.tables:
            grid = _read_table_grid(data, spec)
            flat = [v for row in grid for v in row]
            entry: dict[str, Any] = {
                "name": spec.name,
                "kind": spec.kind,
                "header_offset": f"0x{spec.header_offset:05X}",
                "data_offset": f"0x{spec.data_offset:05X}",
                "byte_size": spec.byte_size,
                "rows": spec.rows,
                "cols": spec.cols,
                "elem_bytes": spec.elem_bytes,
                "shift": spec.shift,
                "unit": "raw",
                "caller": spec.caller,
                "confidence": spec.confidence,
                "min_raw": min(flat),
                "max_raw": max(flat),
                "note": spec.note,
            }
            tables_out.append(entry)
            if map_name is not None and spec.name == map_name:
                selected = dict(entry)
                selected["raw"] = grid
                selected["row_labels"] = list(range(spec.rows))
                selected["col_labels"] = list(range(spec.cols))
        if map_name is not None and selected is None:
            names = ", ".join(t.name for t in rep.profile.tables)
            raise ValueError(f"unknown map {map_name!r}; expected one of: {names}")

        for ref in rep.profile.axis_refs:
            cnt, lo, hi = struct.unpack_from("<3H", data, ref.offset)
            axis_refs_out.append({
                "offset": f"0x{ref.offset:05X}",
                "physical": f"0x{PHYS_BASE + ref.offset:06X}",
                "count": cnt,
                "expected_count": ref.expected_count,
                "min_u16": lo,
                "min_i16": struct.unpack_from("<h", data, ref.offset + 2)[0],
                "max_u16": hi,
                "max_i16": struct.unpack_from("<h", data, ref.offset + 4)[0],
                "note": ref.note,
            })
    elif map_name is not None:
        raise ValueError(
            f"cannot read map {map_name!r}: {rep.blocked_reason or 'no verified profile matched'}"
        )

    return {
        "writes_file": False,
        "path": path,
        "verification": rep.as_dict(),
        "regions": [
            {"name": "boot", "start": "0x00000", "end": "0x01FFE", "checksum_offset": "0x01FFE", "checksummed": True},
            {"name": "boot_ext", "start": "0x02000", "end": "0x04000", "checksum_offset": None, "checksummed": False},
            {"name": "adaptation_log", "start": "0x04000", "end": "0x04D00", "checksum_offset": None, "checksummed": False},
            {"name": "config_tail", "start": "0x04D00", "end": "0x05000", "checksum_offset": None, "checksummed": False},
            {"name": "calibration", "start": "0x05000", "end": "0x0AFFE", "checksum_offset": "0x0AFFE", "checksummed": True},
            {"name": "application", "start": "0x0B000", "end": "0x3FFFC", "checksum_offset": "0x3FFFE", "checksummed": True},
            {"name": "app_magic", "start": "0x3FFFC", "end": "0x3FFFE", "checksum_offset": None, "checksummed": False},
        ],
        "maps": tables_out,
        "selected_map": selected,
        "axis_descriptor_refs": axis_refs_out,
        "not_claimed": NOT_CLAIMED,
        "flash_ready": False,
        "hardware_tested": False,
        "upstream_source": UPSTREAM_SOURCE,
    }


def _require_int(val: Any, label: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"{label} must be an integer")
    return val


def _require_num(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
        raise ValueError(f"{label} must be a finite number")
    return float(val)


def _round_half_away(x: float) -> int:
    return math.floor(x + 0.5) if x >= 0.0 else math.ceil(x - 0.5)


@dataclass(frozen=True)
class BuildResult:
    source_sha256: str
    output_sha256: str
    output_bytes: bytes
    profile_key: str
    sw_id: str
    cal_id: str
    hw_id: str
    changed_bytes: int
    changed_cells: int
    clamped_cells: int
    cal_checksum_before: str
    cal_checksum_after: str
    cal_checksum_updated: bool
    adaptation_sha256: str
    byte_identical_to_source: bool

    def metadata_dict(self) -> dict[str, Any]:
        return {
            "source_sha256": self.source_sha256,
            "output_sha256": self.output_sha256,
            "profile_key": self.profile_key,
            "sw_id": self.sw_id,
            "cal_id": self.cal_id,
            "hw_id": self.hw_id,
            "changed_bytes": self.changed_bytes,
            "changed_cells": self.changed_cells,
            "clamped_cells": self.clamped_cells,
            "cal_checksum_before": self.cal_checksum_before,
            "cal_checksum_after": self.cal_checksum_after,
            "cal_checksum_updated": self.cal_checksum_updated,
            "adaptation_sha256": self.adaptation_sha256,
            "byte_identical_to_source": self.byte_identical_to_source,
            "algorithm": "delphi_mt05_2",
            "flash_ready": False,
            "hardware_tested": False,
            "upstream_source": UPSTREAM_SOURCE,
        }


def apply_edits(
    raw: bytes | bytearray | memoryview,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    allow_checksum_repair: bool = False,
) -> BuildResult:
    """Apply bounded raw edits to a verified MT05.2 profile and update ``0x0AFFE``."""
    data = bytes(raw)
    rep = verify_image(data)
    if expected_source_sha256 is not None:
        if not isinstance(expected_source_sha256, str) or not expected_source_sha256.strip():
            raise ValueError("expected_source_sha256 must be a non-empty string or null")
        exp = expected_source_sha256.strip().lower()
        if rep.sha256 != exp:
            raise ValueError(f"source SHA-256 mismatch: expected {exp}, got {rep.sha256}")
    if not rep.editable or rep.profile is None or rep.calibration is None or rep.adaptation is None:
        raise ValueError(f"edit refused: {rep.blocked_reason}")
    if not rep.calibration.ok and not allow_checksum_repair:
        raise ValueError(f"edit refused: {rep.blocked_reason}")
    if not isinstance(edits, list):
        raise ValueError("edits must be a JSON list")

    table_by_name = rep.profile.table_map()
    out = bytearray(data)
    touched_bytes: set[int] = set()
    changed_cells = 0
    clamped_cells = 0

    def _write_cell(off: int, elem_bytes: int, new_val: int, label: str) -> bool:
        for b_off in range(off, off + elem_bytes):
            if b_off in touched_bytes:
                raise ValueError(f"overlapping edit at byte 0x{b_off:05X} ({label})")
        for b_off in range(off, off + elem_bytes):
            touched_bytes.add(b_off)
        old_val = _read_cell(data, off, elem_bytes)
        if elem_bytes == 1:
            out[off] = new_val
        else:
            struct.pack_into("<H", out, off, new_val)
        return new_val != old_val

    for idx, item in enumerate(edits):
        if not isinstance(item, dict):
            raise ValueError(f"edits[{idx}] must be an object")
        kind = item.get("kind")
        if kind == "cell":
            if set(item) != {"kind", "map", "row", "col", "raw"}:
                raise ValueError(f"edits[{idx}] cell must have keys kind, map, row, col, raw")
            mname = item["map"]
            if not isinstance(mname, str) or mname not in table_by_name:
                raise ValueError(f"edits[{idx}] unknown map {mname!r}")
            spec = table_by_name[mname]
            row = _require_int(item["row"], f"edits[{idx}].row")
            col = _require_int(item["col"], f"edits[{idx}].col")
            if not (0 <= row < spec.rows) or not (0 <= col < spec.cols):
                raise ValueError(
                    f"edits[{idx}] ({row}, {col}) out of bounds for {mname} ({spec.rows}x{spec.cols})"
                )
            nv = _require_int(item["raw"], f"edits[{idx}].raw")
            if not (0 <= nv <= spec.raw_max):
                raise ValueError(
                    f"edits[{idx}] raw {nv} outside [0, {spec.raw_max}] for {mname}"
                )
            off = spec.data_offset + (row * spec.cols + col) * spec.elem_bytes
            if _write_cell(off, spec.elem_bytes, nv, mname):
                changed_cells += 1

        elif kind == "scale":
            if set(item) != {"kind", "map", "percent"}:
                raise ValueError(f"edits[{idx}] scale must have keys kind, map, percent")
            mname = item["map"]
            if not isinstance(mname, str) or mname not in table_by_name:
                raise ValueError(f"edits[{idx}] unknown map {mname!r}")
            spec = table_by_name[mname]
            pct = _require_num(item["percent"], f"edits[{idx}].percent")
            if abs(pct) > SCALE_PCT_MAX:
                raise ValueError(
                    f"edits[{idx}] percent {pct:+.2f} exceeds +/-{SCALE_PCT_MAX:.1f}%"
                )
            for r in range(spec.rows):
                for c in range(spec.cols):
                    off = spec.data_offset + (r * spec.cols + c) * spec.elem_bytes
                    old = _read_cell(data, off, spec.elem_bytes)
                    wanted = _round_half_away(old * (1.0 + pct / 100.0))
                    nv = max(0, min(spec.raw_max, wanted))
                    if nv != wanted:
                        clamped_cells += 1
                    if _write_cell(off, spec.elem_bytes, nv, mname):
                        changed_cells += 1

        elif kind == "offset":
            if set(item) != {"kind", "map", "delta_raw"}:
                raise ValueError(f"edits[{idx}] offset must have keys kind, map, delta_raw")
            mname = item["map"]
            if not isinstance(mname, str) or mname not in table_by_name:
                raise ValueError(f"edits[{idx}] unknown map {mname!r}")
            spec = table_by_name[mname]
            delta = _require_int(item["delta_raw"], f"edits[{idx}].delta_raw")
            limit = OFFSET_RAW_MAX_U8 if spec.elem_bytes == 1 else OFFSET_RAW_MAX_U16
            if abs(delta) > limit:
                raise ValueError(
                    f"edits[{idx}] delta_raw {delta:+d} exceeds +/-{limit} for {mname}"
                )
            for r in range(spec.rows):
                for c in range(spec.cols):
                    off = spec.data_offset + (r * spec.cols + c) * spec.elem_bytes
                    old = _read_cell(data, off, spec.elem_bytes)
                    wanted = old + delta
                    nv = max(0, min(spec.raw_max, wanted))
                    if nv != wanted:
                        clamped_cells += 1
                    if _write_cell(off, spec.elem_bytes, nv, mname):
                        changed_cells += 1
        else:
            raise ValueError(
                f"edits[{idx}] unsupported kind {kind!r}; expected cell, scale, or offset"
            )

    repaired = repair_checksums(out)
    allowed = touched_bytes | {CAL_CSUM_OFFSET, CAL_CSUM_OFFSET + 1}
    diff_offsets = [i for i, (a, b) in enumerate(zip(data, repaired, strict=True)) if a != b]
    unexpected = [i for i in diff_offsets if i not in allowed]
    if unexpected:
        raise ValueError(f"internal guard: unexpected byte change at 0x{unexpected[0]:05X}")

    after = verify_image(repaired)
    if not after.ok or after.calibration is None or after.adaptation is None:
        raise ValueError(f"internal guard: repaired image failed verify ({after.blocked_reason})")

    cs_before = f"0x{rep.calibration.stored:04X}"
    cs_after = f"0x{after.calibration.stored:04X}"
    return BuildResult(
        source_sha256=rep.sha256,
        output_sha256=hashlib.sha256(repaired).hexdigest(),
        output_bytes=repaired,
        profile_key=rep.profile.key,
        sw_id=rep.profile.sw_id,
        cal_id=rep.profile.cal_id,
        hw_id=rep.profile.hw_id,
        changed_bytes=len(diff_offsets),
        changed_cells=changed_cells,
        clamped_cells=clamped_cells,
        cal_checksum_before=cs_before,
        cal_checksum_after=cs_after,
        cal_checksum_updated=cs_before != cs_after,
        adaptation_sha256=after.adaptation["sha256"],
        byte_identical_to_source=repaired == data,
    )


def _xdf_index_axis_xml(axis_id: str, count: int) -> str:
    lines = [
        f'    <XDFAXIS id="{axis_id}" uniqueid="0x0">',
        "      <units>index</units>",
        f"      <indexcount>{count}</indexcount>",
        "      <decimalpl>0</decimalpl>",
        "      <outputtype>2</outputtype>",
    ]
    for i in range(count):
        lines.append(f'      <LABEL index="{i}" value="{i}" />')
    lines.append('      <MATH equation="X"><VAR id="X" /></MATH>')
    lines.append("    </XDFAXIS>")
    return "\n".join(lines)


def export_xdf(raw: bytes | bytearray | memoryview, *, title: str | None = None) -> str:
    """Emit a TunerPro 1.60 XDF for a verified Delphi MT05.2 profile."""
    data = bytes(raw)
    rep = verify_image(data)
    if not rep.layout_ok or rep.profile is None:
        raise ValueError(f"XDF export refused: {rep.blocked_reason}")
    prof = rep.profile
    hdr_title = title or f"Delphi MT05.2 {prof.sw_id} / {prof.cal_id} - {prof.label}"
    desc = (
        f"Generated offline for {prof.label} (sw={prof.sw_id}, cal={prof.cal_id}, "
        f"hw={prof.hw_id}, SHA-256 {rep.sha256[:16]}). "
        "Repair calibration LE16 BE16-word-sum at 0x0AFFE (over 0x05000..0x0AFFE, "
        "delphi_mt05_2) after editing. Never modify table header bytes, adaptation "
        "log 0x04000..0x04D00, or 0x3FFFC magic. Axes are 0-based indices because "
        "exact breakpoint bindings are unconfirmed. "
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
        f"    <author>GuzziOnBoard (from Njavris/m05.2@{UPSTREAM_REF[:8]}, MIT analysis)</author>",
        '    <BASEOFFSET offset="0" subtract="0" />',
        '    <DEFAULTS datasizeinbits="8" sigdigits="2" outputtype="2" '
        'signed="0" lsbfirst="1" float="0" />',
        f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{FLASH_SIZE:X}" '
        'regioncolor="0x0" regionflags="0x0" name="XC164CS Flash" desc="Delphi MT05.2 256 KiB" />',
        "  </XDFHEADER>",
    ]
    uid = 0x500
    for spec in prof.tables:
        uid += 1
        bits = spec.elem_bytes * 8
        flags = "0x2" if spec.elem_bytes == 2 else "0x0"
        stride = bits if spec.rows == 1 else spec.cols * bits
        tdesc = (
            f"[{spec.confidence}] {spec.kind} header 0x{spec.header_offset:05X}, "
            f"data 0x{spec.data_offset:05X}, caller {spec.caller}. {spec.note}"
        )
        lines.extend((
            f'  <XDFTABLE uniqueid="0x{uid:X}" flags="0x0">',
            f"    <title>{_xml_escape(spec.name)}</title>",
            f"    <description>{_xml_escape(tdesc)}</description>",
            _xdf_index_axis_xml("x", spec.cols),
            _xdf_index_axis_xml("y", spec.rows),
            '    <XDFAXIS id="z">',
            f'      <EMBEDDEDDATA mmedtypeflags="{flags}" mmedaddress="0x{spec.data_offset:X}" '
            f'mmedelementsizebits="{bits}" mmedrowcount="{spec.rows}" '
            f'mmedcolcount="{spec.cols}" mmedmajorstridebits="{stride}" mmedminorstridebits="0" />',
            "      <units>raw</units>",
            "      <decimalpl>0</decimalpl>",
            "      <outputtype>2</outputtype>",
            '      <MATH equation="X"><VAR id="X" /></MATH>',
            "    </XDFAXIS>",
            "  </XDFTABLE>",
        ))
    lines.append("</XDFFORMAT>")
    return "\n".join(lines) + "\n"


def format_report(info: dict[str, Any]) -> str:
    """Format a human-readable summary for ``delphi-mt05 inspect --text``."""
    ver = info["verification"]
    meta = ver["metadata"]
    cs = ver["checksums"]
    lines = [
        f"File: {info['path']} ({ver['size']} bytes, SHA-256 {ver['sha256']})",
        f"IDs:  sw={meta['sw_id']!r}  cal={meta['cal_id']!r}  hw={meta['hw_id']!r}  "
        f"footer_hdr={meta['footer_header_hex']}",
        f"Vectors: reset={meta['reset_vector']}  app={meta['app_entry_vector']}  "
        f"active={meta['active_vectors']}/{VECTOR_TABLE_SLOTS}",
        f"App magic @0x3FFFC: {meta['app_magic_hex']} "
        f"({'BYPASS - REFUSED' if meta['magic_bypass'] else 'normal'})",
        "Checksums (BE16 word sum, LE16 stored):",
    ]
    for name in ("boot", "calibration", "application"):
        blk = cs[name]
        status = "OK" if blk["ok"] else "MISMATCH"
        lines.append(
            f"  {name:<11} {blk['start']}..{blk['end']} -> @{blk['checksum_offset']} "
            f"stored={blk['stored']} computed={blk['computed']} [{status}]"
        )
    adapt = ver["adaptation"]
    lines.append(
        f"Adaptation log {adapt['start']}..{adapt['end']}: "
        f"{adapt['non_zero_bytes']} non-zero bytes, SHA-256 {adapt['sha256'][:16]}"
    )
    if ver.get("upstream_dump_match"):
        lines.append(f"Upstream dump match: {', '.join(ver['upstream_dump_match'])}")
    prof = ver.get("profile")
    if prof:
        lines.append(
            f"Profile: {prof['label']} ({prof['key']}, {prof['table_count']} tables, "
            f"headers_ok={ver['headers_ok']}, editable={ver['editable']})"
        )
        for m in info["maps"]:
            lines.append(
                f"  - {m['name']:<18} {m['kind']:<5} {m['rows']}x{m['cols']:<2} "
                f"data={m['data_offset']} raw=[{m['min_raw']}..{m['max_raw']}] "
                f"({m['confidence']})"
            )
    else:
        lines.append("Profile: unmapped (checksum verify/repair only)")
    if ver.get("blocked_reason"):
        lines.append(f"Note: {ver['blocked_reason']}")
    lines.append("Status: offline only, flash_ready=False, hardware_tested=False")
    return "\n".join(lines)
