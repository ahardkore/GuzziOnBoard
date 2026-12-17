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
    ``SUM1.0``'s arithmetic is no longer an open question: the stock
    ``TPChecksumPlugin.dll`` shipped inside the 6.0.540 setups was extracted and
    read, and ``calculate_sum10``/``verify_sum10`` now implement what its
    ``MMCSCalculateChecksum`` actually does - a word sum over the whole declared
    range (the stored field is *not* excluded), with byte order taken from the
    caller's flag bit. The ``TPCreatePlugin``/``TPReleasePlugin`` factory pair is
    also settled: both names are resolved by ``GetProcAddress`` in
    ``TunerPro.exe`` itself. What remains unconfirmed is the meaning of the
    ``<XDFTABLE flags>`` bits and which XDF attribute feeds the checksum byte
    order, and the code says so rather than guessing.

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
from typing import Any, Literal

#: PE32 keeps its data directories 96 bytes into the optional header; PE32+
#: keeps them at 112, because its base-of-data and image-base fields are wider.
#: Reading the PE32 offset out of a PE32+ image does not fail loudly - it
#: usually yields a zero or plausible-looking export RVA, i.e. wrong facts.
PE32_MAGIC = 0x10B
PE32_PLUS_MAGIC = 0x20B
PE32_DATA_DIR_OFFSET = 96

SECTION_HEADER_SIZE = 40

#: Where the XDF engine lives, and the limits it enforces. Read out of the
#: 6.0.540 payloads: the *reader* is ``XDFEditor.dll`` (every element name and
#: the ``MMXDF*`` RTTI class names are in it), while the save paths that
#: serialise an object back to XML sit in ``TunerPro.exe`` and in the DLL both.
#: The version rule at 0x100a4800 in the DLL is the one that matters to a
#: definition author: the root tag must be ``XDFFORMAT``, ``version`` is parsed
#: as a float into document+0x38, and anything above the constant at
#: 0x100c7db8 (1.9f) fails the load with 0x80004005 and
#: "XDF was created with newer version of the software." (0x100c5994).
#: 1.9 itself is accepted and sets document+0x34 = 1.
XDF_FORMAT_VERSION_LIMIT = 1.9
XDF_VERSION_GATE = {
    "site": 0x100A4800,
    "root_tag": "XDFFORMAT",
    "version_attribute": 0x100C5984,
    "version_field": 0x38,
    "limit_constant": 0x100C7DB8,
    "accepted_flag_field": 0x34,
    "rejection_hresult": 0x80004005,
    "rejection_message": 0x100C5994,
}

#: The only places the reader branches on the file's version, as far as the
#: image shows: all of them are *legacy* fixups for old files, none adds a
#: field for newer ones. Constants live in the float pool at 0x100c7d30+.
XDF_VERSION_BRANCHES = (
    (0x10049E61, 1.5, "legacy"),
    (0x1006B438, 1.5, "legacy"),
    (0x100A368A, 1.6, "legacy"),
    (0x100A0D0E, 1.2, "legacy"),
    (0x100A0FA9, 1.2, "legacy"),
    (0x100A1FA6, 1.2, "legacy"),
    (0x100A2BAE, 1.2, "legacy"),
)

#: ``<EMBEDDEDDATA>`` exactly as 6.0.540 writes it, in emission order, from
#: ``TunerPro.exe`` 0x57d990 (and mirrored in ``XDFEditor.dll`` 0x10094e60).
#: ``source`` is the offset in the writer's own object, ``format`` the printf
#: that renders the value, and ``omit_when`` the condition under which the
#: attribute is left out entirely - which is why the library's items carry so
#: few of these attributes. Note what this means for ``mmedtypeflags``: it is
#: the object's stored dword formatted ``0x%.2X``, never a mask the writer
#: assembles, so TunerPro cannot invent a float bit that the file did not
#: already carry.
XDF_EMBEDDED_DATA_FIELDS = (
    {"attribute": "mmedtypeflags", "source": 0x00, "format": "0x%.2X", "omit_when": "zero"},
    {"attribute": "mmedaddress", "source": 0x04, "format": "0x%.2X", "omit_when": "zero"},
    {"attribute": "mmedelementsizebits", "source": 0x08, "format": "int", "omit_when": None},
    {"attribute": "mmedstartbit", "source": 0x0C, "format": "int", "omit_when": "zero"},
    {"attribute": "mmedrowcount", "source": 0x10, "format": "int", "omit_when": "zero"},
    {"attribute": "mmedcolcount", "source": 0x14, "format": "int", "omit_when": "one"},
    {"attribute": "mmedmajorstridebits", "source": 0x18, "format": "int", "omit_when": None},
    {"attribute": "mmedminorstridebits", "source": 0x1C, "format": "int", "omit_when": None},
)

#: The reader's own attribute plumbing, from ``XDFEditor.dll``. The narrow name
#: strings in either binary belong to writers; the reader compares **wide**
#: copies (``mmedaddress`` 0x100c5a8c, ``mmedtypeflags`` 0x100c5a10,
#: ``calculationmethod`` 0x100c604c, ``storeaddress`` 0x100c6030, ``embedinfo``
#: 0x100c667c) through ``0x100a4d40`` - a linear scan of the parsed attribute
#: map at document+0x954..0x958 using the wide ``strcmp`` at ``[0x100b1594]``.
#: ``0x100a4c80`` is the "does this attribute exist" test, ``0x10030000`` the
#: hex/decimal parser behind it, and ``[0x100b1464]`` is ``atof``.
XDF_READER = {
    "embeddeddata": 0x100A4460,
    "checksum": 0x100A2D00,
    "attribute_getter": 0x100A4D40,
    "attribute_test": 0x100A4C80,
    "attribute_map": (0x954, 0x958),
    "wide_compare": 0x100B1594,
    "number_parse": 0x10030000,
    "float_parse": 0x100B1464,
}

#: Where the reader puts each ``EMBEDDEDDATA`` attribute on the item object
#: (``0x100a4460``). Absence is not an error: the getter fails, the store is
#: skipped, and the field keeps whatever the item's constructor left there
#: (0x100a449b-0x100a44d0). That is the reader half of the "no mmedaddress"
#: question - TunerPro does not refuse such an item, and it does not invent a
#: value at parse time either.
XDF_EMBEDDED_DATA_READER_FIELDS = {
    "mmedtypeflags": 0x00,
    "mmedaddress": 0x04,
    "mmedelementsizebits": 0x08,
}

#: ``<XDFCHECKSUM>`` attributes to the offsets the reader stores them at
#: (``0x100a2dc2`` onward, ``edi`` = the checksum object). ``calculationmethod``
#: is stored verbatim at +0x460 - there is no range check in the reader, and the
#: same offset is what the writer formats back out, so the two binaries agree on
#: the object layout. Rejection of an unsupported value happens in the plug-in
#: (``0x80070585`` above 2 in the stock one), not here.
XDF_CHECKSUM_READER_FIELDS = {
    "storeaddress": 0x454,
    "calculationmethod": 0x460,
    "storesizebits": 0x45C,
    "region_guid": 0x234,
    "pluginmoduleid": 0x244,
}

#: ``embedinfo`` lands in fields of its own (+0x5EC type, +0x5F4 value) keyed by
#: which axis carries it ('x' = 0x78, 'y' = 0x79, at 0x100a18a4-0x100a18d9), so
#: parsing keeps an axis' own ``EMBEDDEDDATA`` and its legend link side by side.
#: Which of the two the display or the maths prefers is decided later, outside
#: this path - the divergence GuzziOnBoard documents is still not settled.
XDF_EMBEDINFO_FIELDS = {"type": 0x5EC, "value": 0x5F4, "axis_x": 0x78, "axis_y": 0x79}

#: ``<XDFCHECKSUM>`` as 6.0.540 writes it (``TunerPro.exe`` 0x5b59e0): the
#: element, a child ``REGION``, then these attributes in this order. ``flags``
#: is rendered ``0x%X`` of the object's stored dword; the numeric fields are
#: decimal.
XDF_CHECKSUM_ATTRIBUTES = (
    "flags", "REGION", "filename", "pluginmoduleid", "dataend", "datastart",
    "storesizebits", "datasizebits", "calculationmethod", "storeaddress",
)

#: Validation basis for the TunerPro reverse-engineering findings (project
#: owner's policy, 2026-12-04). The MMCS ABI contract, the eleven-plugin
#: census and the XDFTABLE flags round-trip no-op were read directly out of
#: TunerPro's own shipped plug-in DLLs and executables — the artifacts
#: TunerPro itself loads and field-uses — cross-checked with objdump/strings
#: and pinned by tests/test_tunerpro_plugins.py against the vendored pack.
#: That cross-verification against the source application counts as
#: validation. It covers the inspected ABI contract and, since the 6.0.540
#: setups were unpacked, SUM1.0's arithmetic: the stored field is summed with
#: the rest of the range rather than excluded, and the byte order comes from a
#: caller flag bit - both read from the stock TPChecksumPlugin.dll itself. The
#: TPCreatePlugin factory pair is likewise settled from the host. What stays
#: unconfirmed is which XDF construct supplies that flag (the element has no
#: endianness attribute) and the meaning of any other flags bit.
#: The inspection functions themselves are generic PE32/ADX parsers; this
#: status describes the documented findings, not every file they are pointed
#: at (a synthetic PE carries no validated identity).
VALIDATION = (
    "validated against TunerPro's own shipped plug-in binaries and executables "
    "(the ABI TunerPro itself loads and field-uses), cross-checked with "
    "objdump/strings and pinned by tests against the vendored pack; the SUM1.0 "
    "arithmetic is read from the stock TPChecksumPlugin.dll inside the 6.0.540 "
    "setups, whose payload files this repository extracts and SHA-256-verifies"
)

#: ``MMCSGetChecksumPluginInfo``: the 0x2C4 struct the host asks a candidate for
#: and matches a definition against. Read from the stock plug-in at 0x10001010
#: and from the host's comparison loop at 0x5068b4-0x5068d2. The loop sets
#: ``esi = 0xC`` and compares dwords while ``esi`` stays non-negative - four
#: comparisons from ``+8`` - so the identity test is the whole 16-byte GUID, not
#: twelve dwords as an earlier note had it.
TP_CHECKSUM_PLUGIN_INFO = {
    "struct_size": 0x2C4,
    "size_field": 0x00,
    "interface_version_field": 0x04,
    "interface_version": 1,
    "guid_field": 0x08,
    "guid_length": 16,
    "calculator_count_field": 0x18,
    "host_match_site": 0x5068B4,
    "host_match_dwords": 4,
}

#: ``MMCSGetChecksumInfo``: the 0x24C struct that describes one calculator. It
#: is text plus a type id - no verdict lives here; "ok" comes from the stored
#: field comparison in ``MMCSCalculateChecksum``.
#: The fifth export, ``MMMH``, is the plug-in's handshake with the host, and the
#: host calls it before any checksum is computed. ``TunerPro.exe`` has a thunk at
#: ``0x506970`` that reads the slot at ``+0x4E0``, skips the call when the
#: pointer is still null, and otherwise does ``push 0 / push arg / push 0x1388 /
#: call eax`` — i.e. ``MMMH(0x1388, host_services, 0)``. The plug-in side
#: (``0x10001580``) checks the first argument against ``0x1388``, stores the
#: pointer at ``0x10007450`` and, when it is non-null, calls its first function
#: with a ``0x1C``-byte descriptor. ``MMCSCalculateChecksum`` then refuses with
#: ``0x80004001`` (E_NOTIMPL) at ``0x10001420`` while that pointer is null, so a
#: host that never handshakes gets no checksum at all — a failure mode worth
#: modelling rather than assuming away.
TP_PLUGIN_HANDSHAKE = {
    "export": "MMMH",
    "export_slot": 0x4E0,
    "plugin_entry": 0x10001580,
    "reason": 0x1388,
    "host_thunk": 0x506970,
    "host_services_global": 0x10007450,
    "descriptor_size": 0x1C,
    "calculate_guard_site": 0x10001420,
    "calculate_guard_error": 0x80004001,
}

TP_CHECKSUM_INFO_FIELDS = {
    "size_field": 0x00,
    "name": 0x04,
    "name_max": 0x32,
    "description": 0x36,
    "description_max": 0x200,
    "type_id": 0x236,
    "type_id_max": 0x0F,
    "cleared": 0x248,
}

#: The stock checksum plug-in's mode table, in ``calculationmethod`` order: the
#: index the host puts in ``MMCSCalculateChecksum``'s struct at +0x04, the title
#: the same DLL returns from ``MMCSGetChecksumInfo`` (VA 0x10005324/0x100053b0/
#: 0x10005440 in the file inside SetupTunerProRT_v6_0_540.exe) and the transform
#: it applies to the accumulator afterwards (0x1000148b ``not``, 0x100014d6
#: ``not``+``inc``).
TP_CHECKSUM_MODES = (
    (0, "SUM1.0", "sum"),
    (1, "TWOSCOMP1.0", "twos"),
    (2, "ONESCOMP1.0", "ones"),
)

#: Struct sizes the two sides pre-check, with the VA that checks each. The host
#: writes the size itself before calling: 0x38 at 0x50629b (calculate), 0x2C4 at
#: 0x5062c1 (plugin info) and 0x24c at the ``MMCSGetChecksumInfo`` wrapper. A
#: plug-in answers 0x80070666 when the number it finds is not its own.
TP_CHECKSUM_STRUCT_SIZE = 0x38
TP_CHECKSUM_INFO_STRUCT_SIZE = 0x24C
TP_CHECKSUM_PLUGIN_INFO_STRUCT_SIZE = 0x2C4

#: Fields of the 0x38-byte ``MMCSCalculateChecksum`` struct, by the offsets the
#: stock DLL actually reads (0x10001688-0x10001694, 0x10001825-0x1000182a).
TP_CHECKSUM_STRUCT_FIELDS = {
    0x00: "struct_size (must be 0x38)",
    0x04: "checksum_index",
    0x08: "bin_data (pointer)",
    0x0C: "bin_size",
    0x10: "data_start",
    0x14: "data_end",
    0x1C: "store_address",
    0x20: "store_size_bits",
    0x24: "store_flags",
    0x28: "calc_size_bits",
    0x2C: "calc_flags",
}

#: HRESULTs the stock DLL returns, read at the VA noted.
TP_CHECKSUM_HRESULTS = {
    0x80070057: "invalid argument (0x100013b4, 0x1000151a, 0x100018d0)",
    0x80070666: "struct size mismatch (0x100013d0)",
    0x80070585: "invalid checksum index (0x10001454)",
    0x800701E7: "range or store address beyond the bin (0x100016aa, 0x10001874)",
    0x80004001: "no bin loaded (0x1000142a)",
}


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
    version, company, plugin_name, description = identity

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
        name=plugin_name,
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


@dataclass(frozen=True)
class Sum10Check:
    """One SUM1.0-family verdict against the stored field a definition declares."""

    computed: int
    stored: int | None
    ok: bool | None
    store_in_range: bool
    note: str


def _sum10_accumulate(
    image: bytes, start: int, end: int, size_bits: int, little_endian: bool
) -> int:
    """The stock plug-in's accumulate loop, transcribed from 0x10001660.

    The loop reads ``(size_bits + 7) >> 3`` bytes per step and advances by
    ``size_bits >> 3``, so for every whole-byte width the two agree. The read is
    skipped when ``offset + step - 1`` is not below the range limit
    (0x10001790-0x1000179f: ``cmp esi, 4`` / ``ja``, then
    ``lea eax, [esi - 1]`` / ``add eax, edi`` / ``cmp eax, ecx`` / ``jae``), and
    a skipped step still adds the cleared accumulator word - i.e. contributes
    zero. The total wraps in 32 bits.
    """
    step = (size_bits + 7) // 8
    stride = size_bits // 8
    if step > 4:
        raise ValueError("size_bits must describe a field of at most 32 bits")
    order: Literal["little", "big"] = "little" if little_endian else "big"
    total = 0
    offset = start
    while offset <= end:
        if offset + step <= end + 1:
            total = (total + int.from_bytes(image[offset : offset + step], order)) & 0xFFFFFFFF
        offset += stride
    return total


def calculate_sum10(
    image: bytes,
    start: int,
    end: int,
    size_bits: int = 16,
    *,
    little_endian: bool = False,
    mode: str = "sum",
) -> int:
    """TunerPro's SUM1.0 accumulator over ``image[start:end + 1]``, as shipped.

    Read from ``TPChecksumPlugin.dll`` inside ``SetupTunerProRT_v6_0_540.exe``
    (payload SHA-256 ``d70a469280c29413259d634fb1bdb90e9e3167a3c6730fd0312f02e3fa5f03de``,
    ``MMCSCalculateChecksum`` at 0x100013a0,
    accumulate loop at 0x10001660). The rules it establishes, all of which this
    function now applies:

    - **The stored field is not excluded.** The loop walks the whole declared
      range; nothing clears or skips the bytes at ``store_address`` even when
      they fall inside it (which, for the one definition in the library that
      declares a checksum, they do: data 0..0x3FFFF with the field at 0x3FFF8).
      That was the open question in ``docs/TUNERPRO_GAPS.md``, and the answer is
      the less convenient one.
    - **Word width and stride are both ``size_bits``.** ``(size_bits + 7) >> 3``
      bytes are read per step, but the cursor advances by ``size_bits >> 3``, so
      for every whole-byte width the two agree; a ragged tail adds nothing.
    - **Byte order is a caller flag, not a property of the file.** ``0x100017b3``
      tests bit 1 of the struct's flags word: set means the bytes are read
      little-endian, clear means they are byte-swapped before being added. It is
      the same bit the store side tests at ``0x1000188f``/``0x100018a3``.
    - ``mode`` selects the transform applied to the finished accumulator:
      ``sum`` (SUM1.0, index 0 -> 0x100014f1), ``twos`` (TWOSCOMP1.0, index 1
      -> 0x100014bb, ``not`` then ``inc`` at 0x100014dc-0x100014e1) or ``ones``
      (ONESCOMP1.0, index 2 -> 0x1000148b, ``not`` alone at 0x100014a6).

    Raises ``ValueError`` for a region or width the plug-in would reject rather
    than returning a number that looks computed. The plug-in's own guards are
    the ``0x800701E7`` return when the byte limit runs past the bin and the
    ``0x80070057`` return for a width below 8; both are visible in the
    ``MMCSCalculateChecksum`` prologue at 0x100013a0.
    """
    if size_bits < 8 or size_bits % 8 != 0:
        raise ValueError("size_bits must be a positive multiple of 8")
    if mode not in {name for _, _, name in TP_CHECKSUM_MODES}:
        raise ValueError(f"unknown checksum mode {mode!r}")
    if start < 0 or start > end or end >= len(image):
        raise ValueError(
            f"checksum data region {start:#x}..{end:#x} is out of bounds for a "
            f"{len(image):#x}-byte image"
        )
    total = _sum10_accumulate(image, start, end, size_bits, little_endian)
    # The dispatcher at 0x10001434 branches on the calculator index at struct+4
    # and each branch transforms the same accumulator:
    #   index 1 (TWOSCOMP1.0) -> 0x100014bb, `not eax` (0x100014dc) then
    #     `inc eax` (0x100014e0), so two's complement is ``~total + 1``;
    #   index 2 (ONESCOMP1.0) -> 0x1000148b, `not dword ptr [ebp-4]`
    #     (0x100014a6), so one's complement is ``~total``.
    # Earlier revisions had these two swapped, which is why the mapping is
    # spelled out with its VAs here.
    if mode == "twos":
        total = ((~total) + 1) & 0xFFFFFFFF
    elif mode == "ones":
        total = (~total) & 0xFFFFFFFF
    return total


def verify_sum10(
    image: bytes,
    *,
    data_start: int,
    data_end: int,
    data_size_bits: int = 16,
    store_address: int,
    store_size_bits: int = 16,
    little_endian: bool = False,
    mode: str = "sum",
) -> Sum10Check:
    """Compute SUM1.0 and compare it with the field the definition stores.

    The store half is transcribed from 0x10001800: the accumulator is truncated
    to ``store_size_bits`` (``movzx eax, dx`` at 0x10001809), written at
    ``store_address`` in the caller's byte order (0x1000188f and 0x100018a3 test
    bit 1 of the struct's store flags), and only for widths 8, 16 and 32 - any
    other width returns ``S_OK`` **without writing anything**
    (0x1000188a ``cmp edi, 0x20`` / ``jne 0x100018c7``), which is why ``ok`` is
    ``None`` there instead of a silent pass. ``0x800701E7`` guards
    ``store_address + store_size_bits/8`` against the image end (0x10001832).

    ``store_in_range`` reports whether the field lies inside the summed range.
    For the stock calculator it does not change the sum - the bytes are summed
    with or without it - but a caller comparing against a definition should know
    which situation it is in.
    """
    if store_size_bits not in (8, 16, 32):
        computed = calculate_sum10(
            image, data_start, data_end, data_size_bits,
            little_endian=little_endian, mode=mode,
        )
        return Sum10Check(
            computed=computed,
            stored=None,
            ok=None,
            store_in_range=data_start <= store_address <= data_end,
            note=(
                f"the plug-in stores only 8/16/32-bit fields; a "
                f"{store_size_bits}-bit store returns S_OK and writes nothing "
                f"(0x1000188a-0x100018c7)"
            ),
        )
    width = store_size_bits // 8
    if store_address < 0 or store_address + width > len(image):
        raise ValueError(
            f"store address {store_address:#x} (+{width} bytes) is beyond the "
            f"{len(image):#x}-byte image; the plug-in returns 0x800701E7"
        )
    computed = calculate_sum10(
        image, data_start, data_end, data_size_bits,
        little_endian=little_endian, mode=mode,
    )
    order: Literal["little", "big"] = "little" if little_endian else "big"
    stored = int.from_bytes(image[store_address : store_address + width], order)
    mask = (1 << store_size_bits) - 1
    return Sum10Check(
        computed=computed,
        stored=stored,
        ok=(computed & mask) == stored,
        store_in_range=data_start <= store_address <= data_end,
        note="stored field is summed as part of the range when it lies inside it",
    )


def xdf_version_supported(version: float) -> bool:
    """Whether 6.0.540's XDF editor would load a definition at ``version``.

    The rule is ``<=``, not ``<``: the comparison at 0x100a4883 is
    ``comiss xmm0, [0x100c7db8]`` followed by ``jbe`` to the accept path, with
    1.9f in the constant, so a definition that declares exactly ``1.90`` loads
    and one that declares more is refused with the "newer version of the
    software" error. Values are compared as floats because that is how the
    reader gets them - ``atof`` on the attribute text, stored at document+0x38.
    """
    return float(version) <= XDF_FORMAT_VERSION_LIMIT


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
