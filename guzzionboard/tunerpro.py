"""Static inspection of TunerPro checksum plug-in DLLs and .adx definitions.

Nothing here loads a DLL, imports one, or talks to TunerPro or an ECU. The PE
export table is read as data and .adx XML is parsed as data.

What is confirmed, and against what
    Every MTX plug-in in the vendored ``MTX-TPPlugins_Pack_u1J2.zip`` (11 DLLs)
    presents the same four exports - ``MMCSCalculateChecksum``,
    ``MMCSGetChecksumInfo``, ``MMCSGetChecksumPluginInfo`` and
    ``MMCSGetLastErrorMessage`` - under the internal name
    ``TPChecksumPlugin.dll``. ``inspect_pe_exports`` reads all eleven correctly,
    cross-checked against ``objdump -p`` (four export-address-table entries) and
    ``strings`` (the same four names). ``tests/test_tunerpro_plugins.py`` pins
    that against the pack when the pack is present, and against a synthetic PE
    when it is not.

What is not confirmed
    ``has_tp_factory_abi`` looks for ``TPCreatePlugin`` / ``TPReleasePlugin``,
    which no plug-in in the vendored pack exports, so that ABI is asserted
    without an in-tree example. ``has_mmcs_abi`` requires only the first three
    MMCS names: ``MMCSGetLastErrorMessage`` is present in all eleven but is not
    required, so a plug-in lacking it still counts as MMCS. Both sets are the
    patch author's, not something this module derived.

Validation status (project owner's policy, 2026-12-04)
    The MMCS ABI contract, the eleven-plugin census and the ``XDFTABLE flags``
    round-trip no-op are verified against TunerPro's own shipped plug-in
    binaries and executables — the artifacts TunerPro itself loads and
    field-uses — cross-checked with ``objdump``/``strings`` and pinned by
    ``tests/test_tunerpro_plugins.py`` against the vendored pack. Per the
    owner's policy, data verified in the source application counts as
    validated, so those findings are considered validated (see ``VALIDATION``).
    The policy does not manufacture evidence for what was never recovered:
    ``SUM1.0``'s stored-field exclusion and byte order, the ``TPCreatePlugin``
    factory ABI (no in-tree example) and the meaning of the ``flags`` bits
    remain unconfirmed, and ``calculate_sum10`` still implements only the
    accumulate step.

Only 32-bit PE32 export directories are parsed. A PE32+ image is refused by
name rather than read at the PE32 data-directory offset, because an inspection
function that quietly reports the wrong exports is worse than one that says it
cannot read the file.
"""
from __future__ import annotations

import re
import struct
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

#: PE32 keeps its data directories 96 bytes into the optional header; PE32+
#: keeps them at 112, because its base-of-data and image-base fields are wider.
#: Reading the PE32 offset out of a PE32+ image does not fail loudly - it
#: usually yields a zero or plausible-looking export RVA, i.e. wrong facts.
PE32_MAGIC = 0x10B
PE32_PLUS_MAGIC = 0x20B
PE32_DATA_DIR_OFFSET = 96

SECTION_HEADER_SIZE = 40

#: Validation basis for the TunerPro reverse-engineering findings (project
#: owner's policy, 2026-12-04). The MMCS ABI contract, the eleven-plugin
#: census and the XDFTABLE flags round-trip no-op were read directly out of
#: TunerPro's own shipped plug-in DLLs and executables — the artifacts
#: TunerPro itself loads and field-uses — cross-checked with objdump/strings
#: and pinned by tests/test_tunerpro_plugins.py against the vendored pack.
#: That cross-verification against the source application counts as
#: validation. It covers the inspected ABI contract only: SUM1.0's
#: stored-field exclusion and byte order, the TPCreatePlugin factory ABI and
#: the meaning of the flags bits were never recovered and stay unconfirmed.
#: The inspection functions themselves are generic PE32/ADX parsers; this
#: status describes the documented findings, not every file they are pointed
#: at (a synthetic PE carries no validated identity).
VALIDATION = (
    "validated against TunerPro's own shipped plug-in binaries and executables "
    "(the ABI TunerPro itself loads and field-uses), cross-checked with "
    "objdump/strings and pinned by tests against the vendored pack; covers the "
    "inspected ABI contract, not SUM1.0's stored-field/byte-order behaviour"
)


@dataclass(frozen=True)
class TunerProPluginInfo:
    path: str
    exports: tuple[str, ...]
    has_mmcs_abi: bool
    has_tp_factory_abi: bool


@dataclass(frozen=True)
class ChecksumAbiInfo:
    """Everything ``MMCSGetChecksumPluginInfo`` would answer, read as data.

    The identity block, calculator-mode strings, debug-log format and ABI
    constants below are what the eleven vendored MTX plug-ins carry in their
    ``.rdata``/``.text`` sections. Nothing here loads the DLL or calls the
    ABI; the same facts a host would receive at runtime are recovered from
    the file bytes instead. Fields are ``None``/empty when the file does not
    carry them — a synthetic PE yields an empty identity, never invented
    values.
    """

    path: str
    exports: tuple[str, ...]
    has_mmcs_abi: bool
    internal_name: str | None
    guid: str | None
    version: str | None
    company: str | None
    name: str | None
    description: str | None
    modes: tuple[tuple[str, str], ...]          # (title, description)
    error_codes: tuple[int, ...]                # WIN32-facility HRESULTs seen in .text
    struct_sizes: tuple[int, ...]               # size dwords checked beside those HRESULTs
    log_path: str | None
    log_header: str | None
    log_rows: tuple[str, ...]

    def mode_titles(self) -> tuple[str, ...]:
        return tuple(title for title, _ in self.modes)


# Anchors pinned against the vendored MTX pack: the identity block runs
# version, company, name, description; the mode block runs from the first
# mode title to the first status message a host would show.
_STATUS_ANCHOR = "File data not valid"
_MODE_TITLE = re.compile(r"^[A-Z][^.\n]{2,60}$")   # titles do not end in a period
_GUID = re.compile(
    r"^[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-"
    r"[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}$"
)
_VERSION = re.compile(r"^\d+\.\d+\.\d+$")
_HRESULT_FACILITY = 0x80070000  # WIN32 facility; the ABI returns these
_SIZE_MIN, _SIZE_MAX = 0x100, 0x1000


def _ascii_strings(data: bytes, minimum: int = 4) -> list[tuple[int, str]]:
    """(file offset, text) for every printable ASCII run of ``minimum``+ bytes."""
    found: list[tuple[int, str]] = []
    start = None
    for index, byte in enumerate(data):
        printable = 0x20 <= byte < 0x7F
        if printable and start is None:
            start = index
        elif not printable and start is not None:
            if index - start >= minimum:
                found.append((start, data[start:index].decode("ascii")))
            start = None
    if start is not None and len(data) - start >= minimum:
        found.append((start, data[start:].decode("ascii")))
    return found


def _pe_sections(data: bytes, p: Path) -> list[tuple[int, int, int, int]]:
    """(virtual address, virtual size, raw offset, raw size) for each section."""
    if data[:2] != b"MZ":
        raise ValueError(f"{p} is not a PE executable")
    pe = _read("<I", data, 0x3C, "DOS header's PE offset", p)[0]
    if pe < 0 or data[pe : pe + 4] != b"PE\x00\x00":
        raise ValueError(f"{p} has invalid PE signature")
    opt_off = pe + 24
    num_sec = _read("<H", data, pe + 6, "section count", p)[0]
    opt_size = _read("<H", data, pe + 20, "optional-header size", p)[0]
    magic = _read("<H", data, opt_off, "optional-header magic", p)[0]
    if magic != PE32_MAGIC:
        raise ValueError(
            f"{p} is not a PE32 image (optional-header magic {magic:#06x}); "
            "the checksum ABI constants are only read from 32-bit plug-ins"
        )
    sec_off = opt_off + opt_size
    sections = []
    for i in range(num_sec):
        at = sec_off + i * SECTION_HEADER_SIZE
        vsize, vaddr, rsize, raddr = _read(
            "<IIII", data, at + 8, f"section {i} header", p
        )
        sections.append((vaddr, vsize, raddr, rsize))
    return sections


def _abi_constants(text: bytes) -> tuple[tuple[int, ...], tuple[int, ...]]:
    """HRESULTs used by the ABI, plus struct sizes checked beside them.

    ``MMCSCalculateChecksum`` pre-checks the caller's struct-size dword and
    fails with ``0x80070666`` when it does not match, so each size constant
    (708/588 in the vendored pack) sits inside a ``cmp r/m32, imm32``
    (opcode ``0x81`` with the /7 group) a few bytes before the failing
    ``mov`` that loads that code. HRESULTs are ``HRESULT_FROM_WIN32``
    values — facility word ``0x0007`` with a plausible WIN32 code — which
    keeps random instruction bytes that merely look like ``0x8007xxxx``
    out of the report. Both are read as little-endian dwords out of the
    executable section: no disassembly, no emulation, just the immediates
    the compiler emitted.
    """
    codes: set[int] = set()
    sizes: set[int] = set()
    size_check = b"\x66\x06\x07\x80"      # imm32 of mov eax/edi, 0x80070666
    for index in range(0, max(0, len(text) - 3)):
        value = struct.unpack_from("<I", text, index)[0]
        if value & 0xFFFF0000 == _HRESULT_FACILITY and value & 0x80000000 \
                and value & 0xFFFF <= 0x4000:
            codes.add(value)
    start = 0
    while True:
        at = text.find(size_check, start)
        if at < 0:
            break
        start = at + 1
        # Walk back to the nearest cmp r/m32, imm32 that feeds this mov.
        for back in range(max(0, at - 16), at):
            if text[back] != 0x81 or back + 6 > len(text):
                continue
            modrm = text[back + 1]
            if modrm & 0x38 != 0x38:       # not the /7 (CMP) group
                continue
            imm_at = back + 2 + (1 if modrm & 0xC0 == 0 and modrm & 7 == 4 else 0)
            if imm_at + 4 > len(text):
                continue
            candidate = struct.unpack_from("<I", text, imm_at)[0]
            if _SIZE_MIN <= candidate <= _SIZE_MAX:
                sizes.add(candidate)
                break
    return tuple(sorted(codes)), tuple(sorted(sizes))


def inspect_checksum_abi(path: str | Path) -> ChecksumAbiInfo:
    """Read a plug-in's checksum-ABI facts from a PE32 file, as data.

    Recovers what a host would learn from ``MMCSGetChecksumPluginInfo`` and
    ``MMCSGetChecksumInfo`` — internal name, GUID, version, identity block,
    the four calculator-mode titles/descriptions, the debug-log path and
    row templates, the WIN32-facility HRESULTs and the struct sizes they
    guard — plus the export table. Refusals are the same as
    ``inspect_pe_exports`` for anything that is not a readable PE32.
    """
    p = Path(path)
    return inspect_checksum_abi_bytes(p.read_bytes(), name=str(p))


def inspect_checksum_abi_bytes(data: bytes, *, name: str = "uploaded.dll") -> ChecksumAbiInfo:
    """Inspect caller-supplied bytes as data; never load or execute the DLL."""
    p = Path(name)
    base = inspect_pe_exports_bytes(data, name=name)
    sections = _pe_sections(data, p)
    strings = _ascii_strings(data)

    internal_name = next(
        (text for _, text in strings if text == "TPChecksumPlugin.dll"), None
    )
    guid = next((text for _, text in strings if _GUID.fullmatch(text)), None)

    # Identity: version, company, name, description in file order after the
    # GUID; every vendored plug-in writes the block that way.
    identity: list[str | None] = [None, None, None, None]
    if guid is not None:
        order = [index for index, (_, text) in enumerate(strings)
                 if text == guid]
        if order:
            after = strings[order[0] + 1:]
            version_index = next(
                (i for i, (_, text) in enumerate(after) if _VERSION.fullmatch(text)),
                None,
            )
            if version_index is not None:
                block = [text for _, text in after[version_index:version_index + 4]]
                identity = (block + [None] * 4)[:4]
    version, company, name, description = identity

    # Modes: titles do not end in a period, their descriptions do; the block
    # ends at the first status message a host would surface.
    modes: list[tuple[str, str]] = []
    if description is not None:
        start = next(
            (i for i, (_, text) in enumerate(strings) if text == description),
            None,
        )
        if start is not None:
            block = []
            for _, text in strings[start + 1:]:
                if text == _STATUS_ANCHOR:
                    break
                block.append(text)
            pending_title: str | None = None
            for text in block:
                if _MODE_TITLE.fullmatch(text) and not text.endswith("."):
                    if pending_title is not None:
                        modes.append((pending_title, ""))
                    pending_title = text
                elif pending_title is not None:
                    modes.append((pending_title, text))
                    pending_title = None
            if pending_title is not None:
                modes.append((pending_title, ""))

    # Debug log: the path and every row template between the ruled borders.
    log_path = next(
        (text for _, text in strings if text.lower().endswith("checksum.log")),
        None,
    )
    log_header = next(
        (text for _, text in strings if text.startswith("| ## |")), None
    )
    log_rows: tuple[str, ...] = ()
    if log_header is not None:
        start = next(
            i for i, (_, text) in enumerate(strings) if text == log_header
        )
        rows = []
        for _, text in strings[start + 1 :]:
            if text.startswith("+---"):
                continue        # ruled border between header and rows
            if text.startswith("| "):
                rows.append(text)
                continue
            if rows:
                break           # first non-row string ends the table
        log_rows = tuple(rows)

    # ABI constants live in the executable section only: the section whose
    # raw bytes open with a stack-frame prologue or already contain a
    # WIN32-facility HRESULT. A synthetic PE has neither, so it yields
    # empty constants instead of scanning its export table for patterns.
    text_bytes = b""
    for vaddr, vsize, raddr, rsize in sections:
        if not rsize:
            continue
        candidate = data[raddr : raddr + rsize]
        if b"\x55\x8B\xEC" in candidate[:0x200] or _has_hresult(candidate):
            text_bytes = candidate
            break
    error_codes, struct_sizes = _abi_constants(text_bytes) if text_bytes else ((), ())

    return ChecksumAbiInfo(
        path=str(p),
        exports=base.exports,
        has_mmcs_abi=base.has_mmcs_abi,
        internal_name=internal_name,
        guid=guid,
        version=version,
        company=company,
        name=name,
        description=description,
        modes=tuple(modes),
        error_codes=error_codes,
        struct_sizes=struct_sizes,
        log_path=log_path,
        log_header=log_header,
        log_rows=log_rows,
    )


def _has_hresult(chunk: bytes) -> bool:
    for index in range(0, max(0, len(chunk) - 3)):
        value = struct.unpack_from("<I", chunk, index)[0]
        if value & 0xFFFF0000 == _HRESULT_FACILITY and value & 0x80000000:
            return True
    return False


def _read(fmt: str, data: bytes, offset: int, what: str, path: Path) -> tuple:
    """Unpack ``fmt`` at ``offset``, or name the field that ran off the file.

    ``struct.unpack_from`` reports a buffer size and an offset. That is a
    correct traceback and a useless message, so every read goes through here.
    """
    size = struct.calcsize(fmt)
    if offset < 0 or offset + size > len(data):
        raise ValueError(
            f"{path} is truncated or malformed: reading the {what} at "
            f"{offset:#x} needs {size} bytes, but the file is {len(data):#x} long"
        )
    return struct.unpack_from(fmt, data, offset)


def inspect_pe_exports(path: str | Path) -> TunerProPluginInfo:
    """Read PE32 export names from a TunerPro DLL without loading it.

    Raises ``ValueError`` naming the file and the offending field for anything
    it will not guess about: a non-PE file, a bad PE signature, a PE32+ image,
    an unknown optional-header magic, a truncated header, or an export name that
    is never NUL-terminated. A plug-in with no export directory is not an error;
    it returns empty ``exports`` and both ABI flags false.
    """
    p = Path(path)
    return inspect_pe_exports_bytes(p.read_bytes(), name=str(p))


def inspect_pe_exports_bytes(data: bytes, *, name: str = "uploaded.dll") -> TunerProPluginInfo:
    """Parse an in-memory PE32 export table without accessing the filesystem."""
    p = Path(name)
    if data[:2] != b"MZ":
        raise ValueError(f"{p} is not a PE executable")
    pe = _read("<I", data, 0x3C, "DOS header's PE offset", p)[0]
    if pe < 0 or data[pe : pe + 4] != b"PE\x00\x00":
        raise ValueError(f"{p} has invalid PE signature")

    opt_off = pe + 24
    num_sec = _read("<H", data, pe + 6, "section count", p)[0]
    opt_size = _read("<H", data, pe + 20, "optional-header size", p)[0]
    magic = _read("<H", data, opt_off, "optional-header magic", p)[0]
    if magic == PE32_PLUS_MAGIC:
        raise ValueError(
            f"{p} is a PE32+ (64-bit) image; TunerPro plug-ins are 32-bit PE32 "
            "and this reader only parses PE32 export directories"
        )
    if magic != PE32_MAGIC:
        raise ValueError(
            f"{p} has unknown optional-header magic {magic:#06x}; "
            f"expected PE32 {PE32_MAGIC:#06x}"
        )

    sec_off = opt_off + opt_size
    exp_rva = _read("<I", data, opt_off + PE32_DATA_DIR_OFFSET, "export directory RVA", p)[0]

    exports: list[str] = []
    if exp_rva:
        sections = []
        for i in range(num_sec):
            at = sec_off + i * SECTION_HEADER_SIZE
            vsize, vaddr, rsize, raddr = _read(
                "<IIII", data, at + 8, f"section {i} header", p
            )
            sections.append((vaddr, vsize, raddr, rsize))

        def rva_to_off(rva: int) -> int | None:
            for va, vs, ra, rs in sections:
                if va <= rva < va + max(vs, rs):
                    return ra + (rva - va)
            return None

        eo = rva_to_off(exp_rva)
        if eo is None:
            raise ValueError(
                f"{p} declares an export directory at RVA {exp_rva:#x}, which no "
                "section covers"
            )
        num_names = _read("<I", data, eo + 24, "export name count", p)[0]
        names_rva = _read("<I", data, eo + 32, "export name-pointer RVA", p)[0]
        no = rva_to_off(names_rva)
        if no is None:
            raise ValueError(
                f"{p} declares its export name pointers at RVA {names_rva:#x}, "
                "which no section covers"
            )
        for i in range(num_names):
            nr = _read("<I", data, no + i * 4, f"export name pointer {i}", p)[0]
            noff = rva_to_off(nr)
            if noff is None:
                raise ValueError(
                    f"{p} points export name {i} at RVA {nr:#x}, which no "
                    "section covers"
                )
            end = data.find(b"\x00", noff)
            if end < 0:
                raise ValueError(
                    f"{p} is truncated: the export name at file offset "
                    f"{noff:#x} is never NUL-terminated"
                )
            exports.append(data[noff:end].decode("latin1", "replace"))

    exp_set = set(exports)
    mmcs = {
        "MMCSGetChecksumPluginInfo",
        "MMCSGetChecksumInfo",
        "MMCSCalculateChecksum",
    }.issubset(exp_set)
    tp_factory = {"TPCreatePlugin", "TPReleasePlugin"}.issubset(exp_set)
    return TunerProPluginInfo(
        path=str(p),
        exports=tuple(exports),
        has_mmcs_abi=mmcs,
        has_tp_factory_abi=tp_factory,
    )


def calculate_sum10(image: bytes, start: int, end: int, size_bits: int = 16) -> int:
    """Sum the bytes of ``image[start:end + 1]`` and mask to ``size_bits``.

    This is only the accumulate step of a TunerPro-style SUM checksum. It does
    **not** read, exclude or write a stored checksum field, and it does not apply
    a byte order, because neither behaviour could be confirmed:

    - Whether the stored field is excluded from its own sum is the detail that
      decides if a computed value matches anything. ``ecu_image_checksums``
      answers it for IAW 7SM from the writer's own disassembly, which zeroes
      ``0x8FF9A``/``0x8FF9C`` before accumulating, and
      ``tests/test_marelli_checksums.py`` pins it. No equivalent reference was
      available for TunerPro's SUM1.0 calculator, so this function does not
      guess. A sum that silently includes its own stored field is wrong for
      every region that contains it, and the caller cannot tell from the result.
    - ``docs/TUNERPRO_GAPS.md`` names the model to read first: checksum type,
      storage address, range and byte order. Range and width are implemented
      here. Storage address and byte order are not.

    An earlier revision of this function accepted ``store_addr`` and
    ``little_endian``, validated both, and then ignored both - which read as a
    complete checksum and behaved as a partial one. Callers that need a stored
    field compared or repaired should implement it against a reference.
    """
    if size_bits < 8 or size_bits % 8 != 0:
        raise ValueError("size_bits must be a positive multiple of 8")
    if start < 0 or start > end or end >= len(image):
        raise ValueError(
            f"checksum data region {start:#x}..{end:#x} is out of bounds for a "
            f"{len(image):#x}-byte image"
        )
    return sum(image[start : end + 1]) & ((1 << size_bits) - 1)


def parse_adx_summary(xml_text: str | bytes) -> dict[str, Any]:
    """Parse a TunerPro .adx acquisition definition into header & commands."""
    root = ET.fromstring(xml_text)
    if root.tag != "ADXFORMAT":
        raise ValueError(f"unexpected root tag {root.tag!r}")
    header: dict[str, str] = {}
    hdr = root.find("ADXHEADER")
    if hdr is not None:
        for child in hdr:
            if child.text and child.text.strip():
                header[child.tag] = child.text.strip()
    commands = []
    for cmd in root.findall(".//ADXCSENDCOMMAND"):
        commands.append(
            {
                "title": cmd.attrib.get("title", ""),
                "bytestring": cmd.findtext("bytestring", "").strip(),
            }
        )
    return {
        "version": root.attrib.get("version", ""),
        "header": header,
        "commands": commands,
    }
