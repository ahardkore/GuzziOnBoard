#!/usr/bin/env python3
"""Extract an Inno Setup 5 single-file installer without running it.

This is the small, standard-library-only companion to the Inno Setup 7 reader
in ``extract_inno7_installer.py``.  It is deliberately limited to the format
used by the two legacy installers shipped with this repository: 32-bit Inno
Setup 5 single-file, non-encrypted installers with LZMA setup blocks and
method-dispatched file chunks.

The format details are taken from the Inno Setup 5.4.3/5.5.6 source records:

* a setup block is ``CRC32 + uint32 StoredSize + bool Compressed``;
* each block payload is a sequence of ``CRC32 + up to 4096 bytes`` chunks;
* compressed setup blocks contain the five-byte LZMA1 properties prefix;
* the first setup block contains the serialized setup header and entry tables;
* the following setup block contains 74-byte file-location records;
* file data is stored earlier in the single-file executable as ``zlb\x1a``
  followed by independent zlib, bzip2, LZMA1, or LZMA2 streams.

The script verifies each extracted file against the SHA-1 recorded by the
installer.  It never executes an installer and makes no network requests.
"""

from __future__ import annotations

import bz2
import hashlib
import json
import lzma
import re
import struct
import sys
import zlib
from pathlib import Path

SETUP_SIGNATURE = b"Inno Setup Setup Data ("
ZLIB_ID = b"zlb\x1a"
BLOCK_DATA = 4096
LOCATION_SIZE = 74


class Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def _need(self, count: int) -> None:
        if count < 0 or self.pos + count > len(self.data):
            raise ValueError(
                f"truncated setup data at 0x{self.pos:x}: "
                f"need {count} bytes, have {len(self.data) - self.pos}"
            )

    def raw(self, count: int) -> bytes:
        self._need(count)
        result = self.data[self.pos : self.pos + count]
        self.pos += count
        return result

    def u8(self) -> int:
        return self.raw(1)[0]

    def i16(self) -> int:
        return struct.unpack("<h", self.raw(2))[0]

    def u16(self) -> int:
        return struct.unpack("<H", self.raw(2))[0]

    def i32(self) -> int:
        return struct.unpack("<i", self.raw(4))[0]

    def u32(self) -> int:
        return struct.unpack("<I", self.raw(4))[0]

    def i64(self) -> int:
        return struct.unpack("<q", self.raw(8))[0]

    def string(self, unicode: bool = False) -> str:
        length = self.i32()
        if length < 0:
            raise ValueError(f"negative string length {length} at 0x{self.pos - 4:x}")
        raw = self.raw(length)
        if unicode:
            return raw.decode("utf-16le", "replace")
        return raw.decode("cp1252", "replace")

    def ansi_string(self) -> str:
        return self.string(False)

    def version(self) -> tuple[int, int, int]:
        return self.u32(), self.u32(), self.u16()


# The serialized record writes pointer-sized string fields as lengths and data,
# then writes the non-string tail of the packed Delphi record.  The installers
# here are 32-bit builds, so every String/AnsiString placeholder is four bytes.
def record(reader: Reader, strings: int, ansi_strings: int, fixed_size: int,
           unicode: bool) -> tuple[list[str], bytes]:
    values = [reader.string(unicode) for _ in range(strings)]
    values.extend(reader.ansi_string() for _ in range(ansi_strings))
    fixed = reader.raw(fixed_size)
    return values, fixed


def decode_setup_block(data: bytes, offset: int) -> tuple[bytes, int, dict[str, int]]:
    if offset + 9 > len(data):
        raise ValueError(f"truncated setup block at 0x{offset:x}")
    expected_crc = struct.unpack_from("<I", data, offset)[0]
    stored_size = struct.unpack_from("<I", data, offset + 4)[0]
    compressed = data[offset + 8]
    header = data[offset + 4 : offset + 9]
    actual_crc = zlib.crc32(header) & 0xFFFFFFFF
    if actual_crc != expected_crc:
        raise ValueError(
            f"setup block header CRC mismatch at 0x{offset:x}: "
            f"{actual_crc:#x} != {expected_crc:#x}"
        )
    body_start = offset + 9
    body_end = body_start + stored_size
    if body_end > len(data):
        raise ValueError(f"truncated setup block body at 0x{offset:x}")

    body = data[body_start:body_end]
    parts: list[bytes] = []
    pos = 0
    while pos < len(body):
        if pos + 4 > len(body):
            raise ValueError(f"trailing setup block bytes at 0x{offset + 9 + pos:x}")
        expected = struct.unpack_from("<I", body, pos)[0]
        chunk = body[pos + 4 : min(pos + 4 + BLOCK_DATA, len(body))]
        actual = zlib.crc32(chunk) & 0xFFFFFFFF
        if actual != expected:
            raise ValueError(
                f"setup block chunk CRC mismatch at 0x{offset + 9 + pos:x}: "
                f"{actual:#x} != {expected:#x}"
            )
        parts.append(chunk)
        pos += 4 + len(chunk)

    raw = b"".join(parts)
    if compressed:
        if len(raw) < 5:
            raise ValueError("compressed setup block has no LZMA properties")
        properties = raw[0]
        dictionary_size = struct.unpack_from("<I", raw, 1)[0]
        lc = properties % 9
        rest = properties // 9
        lp = rest % 5
        pb = rest // 5
        decoder = lzma.LZMADecompressor(
            format=lzma.FORMAT_RAW,
            filters=[
                {
                    "id": lzma.FILTER_LZMA1,
                    "dict_size": dictionary_size,
                    "lc": lc,
                    "lp": lp,
                    "pb": pb,
                }
            ],
        )
        raw = decoder.decompress(raw[5:])
        if not decoder.eof:
            raise ValueError(f"unterminated LZMA setup block at 0x{offset:x}")

    return raw, body_end, {"stored_size": stored_size, "compressed": compressed}


def version_from_signature(signature: str) -> tuple[int, int, int]:
    match = re.search(r"\((\d+)\.(\d+)(?:\.(\d+))?", signature)
    if not match:
        raise ValueError(f"unrecognized Inno Setup signature: {signature!r}")
    return tuple(int(x or 0) for x in match.groups())  # type: ignore[return-value]


def parse_header(reader: Reader, signature: str, unicode: bool) -> dict[str, object]:
    major, minor, patch = version_from_signature(signature)
    # CloseApplicationsFilter and SetupMutex were added after the 5.4.x
    # record.  UninstallDisplaySize was widened from Cardinal to Int64 at the
    # same format transition.
    modern = (major, minor, patch) >= (5, 5, 0)
    string_names = [
        "AppName",
        "AppVerName",
        "AppId",
        "AppCopyright",
        "AppPublisher",
        "AppPublisherURL",
        "AppSupportPhone",
        "AppSupportURL",
        "AppUpdatesURL",
        "AppVersion",
        "DefaultDirName",
        "DefaultGroupName",
        "BaseFilename",
        "UninstallFilesDir",
        "UninstallDisplayName",
        "UninstallDisplayIcon",
        "AppMutex",
        "DefaultUserInfoName",
        "DefaultUserInfoOrg",
        "DefaultUserInfoSerial",
        "AppReadmeFile",
        "AppContact",
        "AppComments",
        "AppModifyPath",
        "CreateUninstallRegKey",
        "Uninstallable",
    ]
    if modern:
        string_names.extend(["CloseApplicationsFilter", "SetupMutex"])

    header: dict[str, object] = {}
    for name in string_names:
        header[name] = reader.string(unicode)
    for name in ("LicenseText", "InfoBeforeText", "InfoAfterText", "CompiledCodeText"):
        header[name] = reader.ansi_string()
    if not unicode:
        # {$IFNDEF UNICODE} LeadBytes: set of AnsiChar; (256 bits)
        header["LeadBytes"] = reader.raw(32).hex()

    count_names = [
        "NumLanguageEntries",
        "NumCustomMessageEntries",
        "NumPermissionEntries",
        "NumTypeEntries",
        "NumComponentEntries",
        "NumTaskEntries",
        "NumDirEntries",
        "NumFileEntries",
        "NumFileLocationEntries",
        "NumIconEntries",
        "NumIniEntries",
        "NumRegistryEntries",
        "NumInstallDeleteEntries",
        "NumUninstallDeleteEntries",
        "NumRunEntries",
        "NumUninstallRunEntries",
    ]
    for name in count_names:
        header[name] = reader.i32()

    header["MinVersion"] = reader.version()
    header["OnlyBelowVersion"] = reader.version()
    header["BackColor"] = reader.i32()
    header["BackColor2"] = reader.i32()
    header["WizardImageBackColor"] = reader.i32()
    header["PasswordHash"] = reader.raw(20).hex()
    header["PasswordSalt"] = reader.raw(8).hex()
    header["ExtraDiskSpaceRequired"] = reader.i64()
    header["SlicesPerDisk"] = reader.i32()
    for name in (
        "UninstallLogMode",
        "DirExistsWarning",
        "PrivilegesRequired",
        "ShowLanguageDialog",
        "LanguageDetectionMethod",
        "CompressMethod",
    ):
        header[name] = reader.u8()
    # TSetupProcessorArchitectures is a set of four enum values: one byte each.
    header["ArchitecturesAllowed"] = reader.u8()
    header["ArchitecturesInstallIn64BitMode"] = reader.u8()
    header["DisableDirPage"] = reader.u8()
    header["DisableProgramGroupPage"] = reader.u8()
    if modern:
        header["UninstallDisplaySize"] = reader.i64()
    else:
        header["UninstallDisplaySize"] = reader.u32()
    # TSetupHeaderOption has 43--46 members in the Inno 5 revisions here;
    # Delphi stores that packed set in six bytes (not an 8-byte integer).
    header["Options"] = reader.raw(6).hex()
    return header


def parse_fixed_entries(reader: Reader, header: dict[str, object], unicode: bool) -> list[dict[str, object]]:
    """Consume setup-0 records and return the file entries we need."""

    def count(name: str) -> int:
        value = int(header[name])
        if value < 0 or value > 100000:
            raise ValueError(f"implausible {name}: {value}")
        return value

    # The fixed tails below are the packed 32-bit Delphi records from
    # Projects/Struct.pas.  The first pass consumes every record in the order
    # used by Main.pas; file entries retain their location index and names.
    for _ in range(count("NumLanguageEntries")):
        # LanguageID, LanguageCodePage, four font sizes, RightToLeft.
        record(reader, 6, 4, 25, unicode)
    for _ in range(count("NumCustomMessageEntries")):
        record(reader, 2, 0, 4, unicode)
    for _ in range(count("NumPermissionEntries")):
        record(reader, 0, 1, 0, unicode)
    for _ in range(count("NumTypeEntries")):
        record(reader, 4, 0, 30, unicode)
    for _ in range(count("NumComponentEntries")):
        record(reader, 5, 0, 42, unicode)
    for _ in range(count("NumTaskEntries")):
        record(reader, 6, 0, 26, unicode)
    for _ in range(count("NumDirEntries")):
        record(reader, 7, 0, 27, unicode)

    files: list[dict[str, object]] = []
    for index in range(count("NumFileEntries")):
        values, fixed = record(reader, 10, 0, 43, unicode)
        # MinVersion (10), OnlyBelowVersion (10), LocationEntry (4), ...
        location_entry = struct.unpack_from("<i", fixed, 20)[0]
        files.append(
            {
                "index": index,
                "source": values[0],
                "dest": values[1],
                "location_entry": location_entry,
                "fixed_hex": fixed.hex(),
            }
        )

    for _ in range(count("NumIconEntries")):
        record(reader, 13, 0, 32, unicode)
    for _ in range(count("NumIniEntries")):
        record(reader, 10, 0, 21, unicode)
    for _ in range(count("NumRegistryEntries")):
        record(reader, 9, 0, 29, unicode)
    for _ in range(count("NumInstallDeleteEntries")):
        record(reader, 7, 0, 21, unicode)
    for _ in range(count("NumUninstallDeleteEntries")):
        record(reader, 7, 0, 21, unicode)
    for _ in range(count("NumRunEntries")):
        record(reader, 13, 0, 27, unicode)
    for _ in range(count("NumUninstallRunEntries")):
        record(reader, 13, 0, 27, unicode)

    # Two serialized bitmap streams follow the records.  LZMA-compressed setup
    # data uses a signed 32-bit stream length.
    for image_name in ("WizardImage", "WizardSmallImage"):
        length = reader.i32()
        if length < 0:
            raise ValueError(f"negative {image_name} length: {length}")
        header[image_name + "Size"] = length
        reader.raw(length)

    compression = int(header["CompressMethod"])
    if compression in (1, 2):
        length = reader.i32()
        if length < 0:
            raise ValueError("negative decompressor DLL length")
        header["DecompressorDLLSize"] = length
        reader.raw(length)

    # The encryption option is bit 37 in the 5.x TSetupHeaderOption enum.  It
    # is not present in the installers used for this investigation, but consume
    # its serialized DLL if encountered rather than silently mis-parsing it.
    options = bytes.fromhex(str(header["Options"]))
    options_value = int.from_bytes(options, "little")
    if options_value & (1 << 37):
        length = reader.i32()
        if length < 0:
            raise ValueError("negative decryption DLL length")
        header["DecryptionDLLSize"] = length
        reader.raw(length)

    return files


def parse_locations(raw: bytes, count: int) -> list[dict[str, object]]:
    expected = count * LOCATION_SIZE
    if len(raw) != expected:
        raise ValueError(
            f"file-location block size mismatch: {len(raw)} bytes for "
            f"{count} records ({expected} expected)"
        )
    locations = []
    for index in range(count):
        entry = raw[index * LOCATION_SIZE : (index + 1) * LOCATION_SIZE]
        first, last, start = struct.unpack_from("<iiI", entry, 0)
        suboffset, original, compressed = struct.unpack_from("<QQQ", entry, 12)
        sha1 = entry[36:56]
        timestamp = entry[56:64]
        version_ms, version_ls = struct.unpack_from("<II", entry, 64)
        flags = struct.unpack_from("<H", entry, 72)[0]
        locations.append(
            {
                "index": index,
                "first_slice": first,
                "last_slice": last,
                "start_offset": start,
                "chunk_suboffset": suboffset,
                "original_size": original,
                "chunk_compressed_size": compressed,
                "sha1": sha1.hex(),
                "timestamp": timestamp.hex(),
                "file_version_ms": version_ms,
                "file_version_ls": version_ls,
                "flags": flags,
            }
        )
    return locations


def decode_call_instructions(data: bytes) -> bytes:
    """Reverse Inno Setup's 24-bit absolute CALL/JMP transform."""

    def decode_block(block: bytes, address_offset: int) -> bytes:
        result = bytearray(block)
        size = len(result) - 4
        pos = 0
        while pos < size:
            if result[pos] in (0xE8, 0xE9):
                pos += 1
                if result[pos + 3] in (0x00, 0xFF):
                    address = (address_offset + pos + 4) & 0xFFFFFF
                    relative = (
                        result[pos]
                        | (result[pos + 1] << 8)
                        | (result[pos + 2] << 16)
                    )
                    relative = (relative - address) & 0xFFFFFFFF
                    if relative & 0x800000:
                        result[pos + 3] ^= 0xFF
                    result[pos] = relative & 0xFF
                    result[pos + 1] = (relative >> 8) & 0xFF
                    result[pos + 2] = (relative >> 16) & 0xFF
                pos += 4
            else:
                pos += 1
        return bytes(result)

    output = bytearray()
    for offset in range(0, len(data), 65536):
        output.extend(decode_block(data[offset : offset + 65536], offset))
    return bytes(output)


def _decompress_file_chunk(
    compressed: bytes, compression_method: int, position: int
) -> bytes:
    """Decode one payload after its four-byte Inno chunk marker."""
    if compression_method == 0:
        return compressed
    if compression_method == 1:
        decoder = zlib.decompressobj(15)
        output = decoder.decompress(compressed)
    elif compression_method == 2:
        decoder = bz2.BZ2Decompressor()
        output = decoder.decompress(compressed)
    elif compression_method == 3:
        if len(compressed) < 5:
            raise ValueError(f"truncated LZMA1 stream at 0x{position:x}")
        properties = compressed[0]
        if properties >= 225:
            raise ValueError(f"invalid LZMA1 properties {properties:#x}")
        dictionary_size = struct.unpack_from("<I", compressed, 1)[0]
        lc = properties % 9
        rest = properties // 9
        lp = rest % 5
        pb = rest // 5
        decoder = lzma.LZMADecompressor(
            format=lzma.FORMAT_RAW,
            filters=[
                {
                    "id": lzma.FILTER_LZMA1,
                    "dict_size": dictionary_size,
                    "lc": lc,
                    "lp": lp,
                    "pb": pb,
                }
            ],
        )
        output = decoder.decompress(compressed[5:])
    elif compression_method == 4:
        if not compressed:
            raise ValueError(f"truncated LZMA2 stream at 0x{position:x}")
        property_byte = compressed[0]
        if property_byte >= 40:
            raise ValueError(f"invalid LZMA2 dictionary property {property_byte:#x}")
        dictionary_size = (2 | (property_byte & 1)) << (property_byte // 2 + 11)
        decoder = lzma.LZMADecompressor(
            format=lzma.FORMAT_RAW,
            filters=[{"id": lzma.FILTER_LZMA2, "dict_size": dictionary_size}],
        )
        output = decoder.decompress(compressed[1:])
    else:
        raise ValueError(f"unsupported Inno Setup compression method {compression_method}")

    if not decoder.eof:
        raise ValueError(f"unterminated file stream at 0x{position:x}")
    # Inno's bzip2 and LZMA writers can leave a short compressor trailer in
    # the location-sized range after the decoder reaches EOF.  The next
    # location record, rather than a guessed marker inside compressed bytes,
    # defines the boundary, so it is safe to ignore decoder.unused_data here.
    return output


def read_file_chunks(
    data: bytes, compression_method: int, locations: list[dict[str, object]]
) -> tuple[int, dict[int, bytes]]:
    """Read location-sized streams following each ``zlb`` chunk marker.

    Inno Setup keeps the historical ``zlb`` marker for every compressor.  The
    location records provide the authoritative start offset and compressed
    size; relying on a blind search for the next marker can mistake a marker
    in compressed bytes for a chunk boundary.  Method 1 is zlib, method 2 is
    bzip2, method 3 is raw LZMA1 with a five-byte properties prefix, and method
    4 is raw LZMA2 with a one-byte dictionary property.  Rexxer uses method 4;
    EcmSpy uses method 2.
    """
    base = data.find(ZLIB_ID)
    if base < 0:
        raise ValueError("no zlb\\x1a file-data chunk found")

    ranges: dict[int, int] = {}
    for location in locations:
        start = int(location["start_offset"])
        size = int(location["chunk_compressed_size"])
        if start < 0 or size < 0:
            raise ValueError(f"invalid file chunk range: start={start}, size={size}")
        previous = ranges.setdefault(start, size)
        if previous != size:
            raise ValueError(f"conflicting sizes for file chunk offset {start:#x}")

    chunks: dict[int, bytes] = {}
    for start, compressed_size in sorted(ranges.items()):
        position = base + start
        if data[position : position + 4] != ZLIB_ID:
            raise ValueError(f"invalid file chunk marker at 0x{position:x}")
        stream_start = position + 4
        stream_end = stream_start + compressed_size
        if stream_end > len(data):
            raise ValueError(f"truncated file chunk at 0x{position:x}")
        compressed = data[stream_start:stream_end]
        chunks[start] = _decompress_file_chunk(compressed, compression_method, position)
    return base, chunks


def safe_output_name(index: int, destination: str) -> str:
    normalized = destination.replace("\\", "/")
    basename = normalized.rsplit("/", 1)[-1] or f"file-{index}"
    basename = basename.replace("..", "_")
    basename = re.sub(r"[^A-Za-z0-9._+()@=-]+", "_", basename)
    return f"{index:03d}-{basename}"


def extract(installer: str, output: str) -> dict[str, object]:
    installer_path = Path(installer)
    data = installer_path.read_bytes()
    setup_offset = data.rfind(SETUP_SIGNATURE)
    if setup_offset < 0:
        raise ValueError("no embedded Inno Setup 5 setup-data signature")
    signature_bytes = data[setup_offset : setup_offset + 64]
    signature = signature_bytes.split(b"\0", 1)[0].decode("ascii", "replace")
    if not signature.startswith("Inno Setup Setup Data (5."):
        raise ValueError(f"not an Inno Setup 5 signature: {signature!r}")
    unicode = signature.endswith(" (u)")

    setup0, after0, block0_info = decode_setup_block(data, setup_offset + 64)
    reader = Reader(setup0)
    header = parse_header(reader, signature, unicode)
    files = parse_fixed_entries(reader, header, unicode)
    if reader.pos != len(setup0):
        raise ValueError(
            f"setup-0 not fully consumed: 0x{reader.pos:x} of 0x{len(setup0):x}; "
            "the installer may use a newer Inno Setup 5 record layout"
        )

    location_raw, after1, block1_info = decode_setup_block(data, after0)
    locations = parse_locations(location_raw, int(header["NumFileLocationEntries"]))
    chunk_base, chunks = read_file_chunks(
        data, int(header["CompressMethod"]), locations
    )
    ordered_offsets = sorted(chunks)
    chunk_index = {offset: i for i, offset in enumerate(ordered_offsets)}

    output_path = Path(output)
    output_path.mkdir(parents=True, exist_ok=True)
    manifest: list[dict[str, object]] = []
    for file_entry in files:
        index = int(file_entry["index"])
        location_index = int(file_entry["location_entry"])
        item: dict[str, object] = dict(file_entry)
        if location_index < 0:
            item["note"] = "no stored data"
            manifest.append(item)
            continue
        if location_index >= len(locations):
            raise ValueError(f"file entry {index} has invalid location {location_index}")
        location = locations[location_index]
        start_offset = int(location["start_offset"])
        if start_offset not in chunk_index:
            raise ValueError(
                f"file entry {index} points to missing chunk offset {start_offset:#x}"
            )
        remaining = int(location["original_size"])
        suboffset = int(location["chunk_suboffset"])
        position = chunk_index[start_offset]
        raw_file = bytearray()
        while remaining:
            if position >= len(ordered_offsets):
                raise ValueError(f"file entry {index} runs past available chunks")
            chunk = chunks[ordered_offsets[position]]
            part = chunk[suboffset : suboffset + remaining]
            if not part:
                raise ValueError(f"file entry {index} has an empty chunk segment")
            raw_file.extend(part)
            remaining -= len(part)
            position += 1
            suboffset = 0
        file_data = bytes(raw_file)
        flags = int(location["flags"])
        if flags & (1 << 4):
            file_data = decode_call_instructions(file_data)
        digest = hashlib.sha1(file_data).hexdigest()
        expected = str(location["sha1"])
        sha_ok = digest == expected
        name = safe_output_name(index, str(file_entry["dest"]))
        (output_path / name).write_bytes(file_data)
        item.update(
            {
                "file": name,
                "size": len(file_data),
                "sha1": digest,
                "sha1_expected": expected,
                "sha_ok": sha_ok,
                "call_instruction_optimized": bool(flags & (1 << 4)),
                "location": location,
            }
        )
        manifest.append(item)

    metadata: dict[str, object] = {
        "installer": str(installer_path.resolve()),
        "installer_sha256": hashlib.sha256(data).hexdigest(),
        "setup_data_signature": signature,
        "setup_data_offset": setup_offset,
        "setup0_block": block0_info,
        "location_block": block1_info,
        "location_block_end": after1,
        "file_data_base": chunk_base,
        "file_data_chunks": len(chunks),
        "header": header,
        "files": files,
        "locations": locations,
        "manifest": manifest,
        "all_sha1_ok": all(
            item.get("sha_ok") is not False for item in manifest if "sha_ok" in item
        ),
    }
    (output_path / "_installer.json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True), encoding="utf-8"
    )
    bad = [item["dest"] for item in manifest if item.get("sha_ok") is False]
    verified = sum(1 for item in manifest if item.get("sha_ok") is True)
    print(
        f"{signature}: {len(manifest)} file entries, {len(chunks)} chunks, "
        f"{verified} SHA-1 verified, {len(bad)} unverified"
    )
    for name in bad:
        print("  UNVERIFIED", name)
    return metadata


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("usage: extract_inno5_installer.py SETUP.EXE OUTDIR")
        return 2
    metadata = extract(argv[1], argv[2] if len(argv) > 2 else "extracted")
    return 0 if metadata["all_sha1_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
