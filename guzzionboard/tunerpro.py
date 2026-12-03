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

Only 32-bit PE32 export directories are parsed. A PE32+ image is refused by
name rather than read at the PE32 data-directory offset, because an inspection
function that quietly reports the wrong exports is worse than one that says it
cannot read the file.
"""
from __future__ import annotations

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


@dataclass(frozen=True)
class TunerProPluginInfo:
    path: str
    exports: tuple[str, ...]
    has_mmcs_abi: bool
    has_tp_factory_abi: bool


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
    data = p.read_bytes()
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


def parse_adx_summary(xml_text: str) -> dict[str, Any]:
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
