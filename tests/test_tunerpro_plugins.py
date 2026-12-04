"""Tests for the TunerPro plug-in inspector, .adx reader and SUM accumulator.

Two grounds are used deliberately:

* A **synthetic PE** built here, which is the only way to reach the refusal
  paths - PE32+, a truncated header, an export RVA no section covers, a name
  that is never NUL-terminated. Real plug-ins do not exercise those.
* The **vendored MTX plug-in pack** at the repository root, which is the only
  evidence in-tree that the reader handles a real compiler's output. That test
  skips when the pack is absent, so the suite does not depend on a third-party
  archive staying in the repository.

``calculate_sum10`` is pinned to what it actually does - a masked byte-range sum
- including the fact that a stored checksum inside the region still contributes
to it. That is a documented limitation, not a behaviour to be discovered later
by someone comparing against a real ECU image.
"""
from __future__ import annotations

import inspect
import struct
import zipfile
from pathlib import Path

import pytest

from guzzionboard import tunerpro

ROOT = Path(__file__).resolve().parent.parent
PLUGIN_PACK = ROOT / "MTX-TPPlugins_Pack_u1J2.zip"

# What every DLL in the pack presents, in export-table order. Confirmed
# independently with `objdump -p` (four export-address-table entries) and
# `strings` (the same four names), internal name TPChecksumPlugin.dll.
MTX_EXPORTS = (
    "MMCSCalculateChecksum",
    "MMCSGetChecksumInfo",
    "MMCSGetChecksumPluginInfo",
    "MMCSGetLastErrorMessage",
)

DOS_SIZE = 0x40
SECTION_VA = 0x1000
SECTION_RAW = 0x200
OPT_SIZE_PE32 = 224
OPT_SIZE_PE32_PLUS = 240


def _strings_offset(count: int) -> int:
    """Where the export name bytes start inside the section payload."""
    return 40 + 4 * count + 2 * count + 4 * count


def build_pe(names, *, internal_name="TPChecksumPlugin.dll", pe32_plus=False,
             export_rva=None):
    """Build a minimal single-section PE whose export table lists `names`."""
    count = len(names)
    names_table = 40
    ordinal_table = names_table + 4 * count
    address_table = ordinal_table + 2 * count
    strings = _strings_offset(count)

    name_rvas = []
    blob = bytearray()
    for name in names:
        name_rvas.append(SECTION_VA + strings + len(blob))
        blob += name.encode("latin1") + b"\x00"
    internal_rva = SECTION_VA + strings + len(blob)
    blob += internal_name.encode("latin1") + b"\x00"

    payload = bytearray(strings + len(blob))
    struct.pack_into(
        "<IIHHIIIIIII", payload, 0,
        0,                                   # export flags
        0,                                   # timestamp
        0, 0,                                # major / minor version
        internal_rva,                        # internal name
        1,                                   # ordinal base
        count,                               # functions
        count,                               # name pointers
        SECTION_VA + address_table,
        SECTION_VA + names_table,
        SECTION_VA + ordinal_table,
    )
    payload[strings:strings + len(blob)] = blob
    for index, rva in enumerate(name_rvas):
        struct.pack_into("<I", payload, names_table + 4 * index, rva)
    for index in range(count):
        struct.pack_into("<H", payload, ordinal_table + 2 * index, index)
        struct.pack_into("<I", payload, address_table + 4 * index, SECTION_VA)

    opt_size = OPT_SIZE_PE32_PLUS if pe32_plus else OPT_SIZE_PE32
    dos = bytearray(DOS_SIZE)
    dos[0:2] = b"MZ"
    struct.pack_into("<I", dos, 0x3C, DOS_SIZE)

    coff = bytearray(20)
    struct.pack_into("<HHIIIHH", coff, 0, 0x14C, 1, 0, 0, 0, opt_size, 0x2102)

    opt = bytearray(opt_size)
    struct.pack_into("<H", opt, 0, tunerpro.PE32_PLUS_MAGIC if pe32_plus
                     else tunerpro.PE32_MAGIC)
    # A PE32+ image really does keep its export RVA at 112, so a reader that
    # wrongly used the PE32 offset would find zeros and report "no exports"
    # instead of failing. That silence is what the magic check exists to stop.
    struct.pack_into("<II", opt, 112 if pe32_plus else 96,
                     SECTION_VA if export_rva is None else export_rva,
                     len(payload))

    section = bytearray(40)
    section[0:8] = b".rdata\x00\x00"
    struct.pack_into("<IIII", section, 8, len(payload), SECTION_VA,
                     len(payload), SECTION_RAW)

    head = bytes(dos) + b"PE\x00\x00" + bytes(coff) + bytes(opt) + bytes(section)
    return head + b"\x00" * (SECTION_RAW - len(head)) + bytes(payload)


def inspect_bytes(data: bytes, tmp_path, name="plugin.dll"):
    target = tmp_path / name
    target.write_bytes(data)
    return tunerpro.inspect_pe_exports(target)


def inspect_abi_bytes(data: bytes, tmp_path, name="plugin.dll"):
    target = tmp_path / name
    target.write_bytes(data)
    return tunerpro.inspect_checksum_abi(target)


# --- the export table is read as data ---------------------------------------


def test_a_synthetic_pe32_yields_its_export_names_in_order(tmp_path):
    info = inspect_bytes(build_pe(["Alpha", "Beta", "Gamma"]), tmp_path)
    assert info.exports == ("Alpha", "Beta", "Gamma")
    assert info.has_mmcs_abi is False
    assert info.has_tp_factory_abi is False
    assert info.path.endswith("plugin.dll")


def test_the_mmcs_abi_needs_all_three_names_and_only_those_three(tmp_path):
    assert inspect_bytes(build_pe(list(MTX_EXPORTS)), tmp_path).has_mmcs_abi is True
    # MMCSGetLastErrorMessage is not part of the required set, so dropping it
    # still counts as MMCS. That is the author's rule, pinned as written.
    assert inspect_bytes(build_pe(list(MTX_EXPORTS[:3])), tmp_path).has_mmcs_abi is True
    partial = ["MMCSCalculateChecksum", "MMCSGetChecksumInfo"]
    assert inspect_bytes(build_pe(partial), tmp_path).has_mmcs_abi is False


def test_the_factory_abi_needs_both_factory_exports(tmp_path):
    both = ["TPCreatePlugin", "TPReleasePlugin"]
    assert inspect_bytes(build_pe(both), tmp_path).has_tp_factory_abi is True
    assert inspect_bytes(build_pe(["TPCreatePlugin"]), tmp_path).has_tp_factory_abi is False


def test_a_dll_with_no_export_directory_is_not_an_error(tmp_path):
    info = inspect_bytes(build_pe([], export_rva=0), tmp_path)
    assert info.exports == ()
    assert info.has_mmcs_abi is False


# --- refusals, which real plug-ins never reach ------------------------------


def test_a_non_pe_file_is_refused_by_name(tmp_path):
    with pytest.raises(ValueError, match="is not a PE executable"):
        inspect_bytes(b"not a PE at all", tmp_path)


def test_a_bad_pe_signature_is_refused(tmp_path):
    data = bytearray(build_pe(["Alpha"]))
    data[0x40:0x44] = b"XX\x00\x00"
    with pytest.raises(ValueError, match="invalid PE signature"):
        inspect_bytes(bytes(data), tmp_path)


def test_a_pe32_plus_image_is_refused_instead_of_misread(tmp_path):
    """The important one: 64-bit must not silently report zero exports."""
    good = inspect_bytes(build_pe(list(MTX_EXPORTS)), tmp_path)
    assert good.exports == MTX_EXPORTS
    with pytest.raises(ValueError, match="PE32\\+ \\(64-bit\\) image"):
        inspect_bytes(build_pe(list(MTX_EXPORTS), pe32_plus=True), tmp_path)


def test_an_unknown_optional_header_magic_is_refused(tmp_path):
    data = bytearray(build_pe(["Alpha"]))
    struct.pack_into("<H", data, 0x58, 0x0107)
    with pytest.raises(ValueError, match="unknown optional-header magic"):
        inspect_bytes(bytes(data), tmp_path)


def test_a_truncated_header_says_which_field_ran_off_the_end(tmp_path):
    full = build_pe(list(MTX_EXPORTS))
    with pytest.raises(ValueError, match=r"DOS header's PE offset"):
        inspect_bytes(full[:0x30], tmp_path)
    with pytest.raises(ValueError, match="optional-header size"):
        inspect_bytes(full[:0x50], tmp_path)


def test_an_export_rva_no_section_covers_is_refused(tmp_path):
    with pytest.raises(ValueError, match="which no section covers"):
        inspect_bytes(build_pe(["Alpha"], export_rva=0x9000), tmp_path)


def test_a_name_pointer_table_outside_every_section_is_refused(tmp_path):
    """The export directory itself is readable; where it points is not."""
    data = bytearray(build_pe(["Alpha"]))
    struct.pack_into("<I", data, SECTION_RAW + 32, 0x9000)  # AddressOfNames
    with pytest.raises(ValueError, match="export name pointers"):
        inspect_bytes(bytes(data), tmp_path)


def test_an_export_name_outside_every_section_is_refused(tmp_path):
    data = bytearray(build_pe(["Alpha"]))
    struct.pack_into("<I", data, SECTION_RAW + 40, 0x9000)  # first name pointer
    with pytest.raises(ValueError, match="points export name 0"):
        inspect_bytes(bytes(data), tmp_path)


def test_an_unterminated_export_name_is_refused_not_truncated(tmp_path):
    """Before the fix this silently dropped a byte via `data[noff:-1]`."""
    cut = SECTION_RAW + _strings_offset(1) + 3
    with pytest.raises(ValueError, match="never NUL-terminated"):
        inspect_bytes(build_pe(["Alpha"])[:cut], tmp_path)


# --- the vendored pack: a real compiler's output ----------------------------


needs_pack = pytest.mark.skipif(
    not PLUGIN_PACK.is_file(),
    reason=f"{PLUGIN_PACK.name} is not in the checkout",
)


@needs_pack
def test_the_vendored_pack_still_holds_eleven_plug_ins(tmp_path):
    with zipfile.ZipFile(PLUGIN_PACK) as pack:
        assert len([n for n in pack.namelist() if n.lower().endswith(".dll")]) == 11


@needs_pack
def test_every_vendored_plug_in_reads_as_the_same_four_mmcs_exports(tmp_path):
    with zipfile.ZipFile(PLUGIN_PACK) as pack:
        dlls = sorted(n for n in pack.namelist() if n.lower().endswith(".dll"))
        assert dlls, "the pack contained no DLLs"
        for entry in dlls:
            info = inspect_bytes(pack.read(entry), tmp_path, Path(entry).name)
            assert info.exports == MTX_EXPORTS, entry
            assert info.has_mmcs_abi is True, entry
            # No plug-in in the pack exports the factory pair, so that ABI stays
            # asserted without an in-tree example. Pinned so the claim is visible.
            assert info.has_tp_factory_abi is False, entry


def test_the_validation_status_names_the_basis_and_its_scope():
    # Owner's policy (2026-12-04): the ABI findings were read out of
    # TunerPro's own shipped binaries, so they are validated by that
    # cross-verification. The constant must name the basis AND keep the
    # boundary — it must not claim SUM1.0's stored-field behaviour, which
    # was never recovered.
    status = tunerpro.VALIDATION
    assert "TunerPro" in status and "shipped" in status
    assert "objdump" in status and "pinned by tests" in status
    assert "not SUM1.0" in status          # the unconfirmed part stays out


# --- calculate_sum10 does one thing and says so -----------------------------


def test_calculate_sum10_takes_no_storage_address_and_no_byte_order():
    """The narrowed signature is the point of this test."""
    assert list(inspect.signature(tunerpro.calculate_sum10).parameters) == [
        "image", "start", "end", "size_bits",
    ]


def test_calculate_sum10_masks_to_the_requested_width():
    assert tunerpro.calculate_sum10(bytes([1, 2, 3, 4]), 0, 3) == 10
    assert tunerpro.calculate_sum10(bytes([0xFF, 0x02, 0]), 0, 1) == 0x101
    assert tunerpro.calculate_sum10(bytes([0xFF, 0x02, 0]), 0, 1, size_bits=8) == 1


def test_calculate_sum10_sums_only_the_given_range():
    image = bytes([9, 9, 1, 2, 9, 9])
    assert tunerpro.calculate_sum10(image, 2, 3) == 3
    assert tunerpro.calculate_sum10(image, 0, 5) == 39


def test_calculate_sum10_rejects_an_impossible_region():
    with pytest.raises(ValueError, match="out of bounds"):
        tunerpro.calculate_sum10(bytes(4), 2, 1)
    with pytest.raises(ValueError, match="out of bounds"):
        tunerpro.calculate_sum10(bytes(4), 0, 4)
    with pytest.raises(ValueError, match="out of bounds"):
        tunerpro.calculate_sum10(bytes(4), -1, 2)
    with pytest.raises(ValueError, match="multiple of 8"):
        tunerpro.calculate_sum10(bytes(4), 0, 3, size_bits=12)


def test_a_stored_checksum_inside_the_region_still_contributes():
    """The documented limitation, pinned rather than left to be discovered.

    IAW 7SM zeroes its checksum words before accumulating, because the writer
    demonstrably does; nothing equivalent was confirmed for TunerPro's SUM1.0,
    so this accumulator deliberately does not exclude anything. A caller who
    needs that must implement it against a reference.
    """
    stored = bytearray(8)
    stored[4:6] = b"\xFF\xFF"
    assert tunerpro.calculate_sum10(bytes(stored), 0, 7) == 0x1FE
    assert tunerpro.calculate_sum10(bytes(8), 0, 7) == 0


# --- .adx reading -----------------------------------------------------------


def test_parse_adx_summary():
    xml = """<ADXFORMAT version="1.01">
      <ADXHEADER>
        <baud>8192</baud>
        <connectcmd>CONNECT</connectcmd>
      </ADXHEADER>
      <ADXCSENDCOMMAND title="Mode 1">
        <bytestring>805601</bytestring>
      </ADXCSENDCOMMAND>
    </ADXFORMAT>"""
    parsed = tunerpro.parse_adx_summary(xml)
    assert parsed["version"] == "1.01"
    assert parsed["header"] == {"baud": "8192", "connectcmd": "CONNECT"}
    assert parsed["commands"] == [{"title": "Mode 1", "bytestring": "805601"}]


def test_parse_adx_summary_tolerates_a_missing_header_and_commands():
    parsed = tunerpro.parse_adx_summary("<ADXFORMAT />")
    assert parsed == {"version": "", "header": {}, "commands": []}


def test_parse_adx_summary_skips_a_header_field_with_no_text():
    xml = """<ADXFORMAT version="1.01">
      <ADXHEADER>
        <baud>8192</baud>
        <blank>   </blank>
      </ADXHEADER>
    </ADXFORMAT>"""
    assert tunerpro.parse_adx_summary(xml)["header"] == {"baud": "8192"}


def test_parse_adx_summary_rejects_a_different_root():
    with pytest.raises(ValueError, match="unexpected root tag"):
        tunerpro.parse_adx_summary("<XDFFORMAT version='1.0' />")


# --- inspect_checksum_abi: the MMCS runtime ABI read as data -----------------

ME7_GUID = "9B6FA911-DA49-1953-B6C0-1C7D3A9CF002"
MODE_TITLES = (
    "Only detect compatability",
    "Calculate checksum",
    "Calculate checksum with confirmation",
    "Calculate checksum in debug mode",
)
# HRESULT_FROM_WIN32 values observed in every vendored plug-in's .text.
ABI_ERROR_CODES = (0x8007000D, 0x80070057, 0x8007007A, 0x80070585, 0x80070666)
# The two struct sizes MMCSCalculateChecksum pre-checks (708 = 0x2C4,
# 588 = 0x24C); every plug-in in the pack validates both.
ABI_STRUCT_SIZES = (588, 708)


@needs_pack
def test_checksum_abi_reads_the_me7_identity_block(tmp_path):
    with zipfile.ZipFile(PLUGIN_PACK) as pack:
        info = inspect_abi_bytes(pack.read("BOSCH_VAG_ME7.dll"), tmp_path)
    assert info.internal_name == "TPChecksumPlugin.dll"
    assert info.guid == ME7_GUID
    assert info.version == "0.9.5"
    assert info.company.startswith("MTX Electronics")
    assert info.name == "VAG Bosch ME7"
    assert info.description == "Calculates checksum for VAG Bosch ME7 Algorithm"
    assert info.has_mmcs_abi is True
    assert info.exports == MTX_EXPORTS


@needs_pack
def test_checksum_abi_reads_the_four_calculator_modes(tmp_path):
    with zipfile.ZipFile(PLUGIN_PACK) as pack:
        info = inspect_abi_bytes(pack.read("BOSCH_VAG_ME7.dll"), tmp_path)
    assert info.mode_titles() == MODE_TITLES
    # The host pairs each title with its description; the confirmation mode
    # ships without one, and that absence is part of what the file says.
    modes = dict(info.modes)
    assert "compatible with the currently loaded BIN file" in modes[MODE_TITLES[0]]
    assert modes[MODE_TITLES[2]] == ""
    assert "debugging output" in modes[MODE_TITLES[3]]


@needs_pack
def test_checksum_abi_reads_the_debug_log_format(tmp_path):
    with zipfile.ZipFile(PLUGIN_PACK) as pack:
        info = inspect_abi_bytes(pack.read("BOSCH_VAG_ME7.dll"), tmp_path)
    assert info.log_path.lower().endswith("checksum.log")
    assert info.log_header.startswith("| ## |")
    assert "DESCRIPTION" in info.log_header
    assert any(row.startswith("| -- | Find CRC32 Seed Table Offset")
               for row in info.log_rows)
    assert any("%6X + %6X" in row for row in info.log_rows)
    assert len(info.log_rows) == 15


@needs_pack
def test_checksum_abi_constants_are_uniform_across_the_pack(tmp_path):
    guids = set()
    with zipfile.ZipFile(PLUGIN_PACK) as pack:
        dlls = sorted(n for n in pack.namelist() if n.lower().endswith(".dll"))
        assert len(dlls) == 11
        for entry in dlls:
            info = inspect_abi_bytes(pack.read(entry), tmp_path, Path(entry).name)
            assert info.internal_name == "TPChecksumPlugin.dll", entry
            assert info.guid not in guids, entry
            guids.add(info.guid)
            assert info.error_codes == ABI_ERROR_CODES, entry
            assert info.struct_sizes == ABI_STRUCT_SIZES, entry
            assert info.mode_titles() == MODE_TITLES, entry
            assert info.log_path.lower().endswith("checksum.log"), entry
    assert len(guids) == 11


def test_checksum_abi_on_a_synthetic_pe_invents_nothing(tmp_path):
    """Absent facts come back empty; a plausible-looking guess would be worse.

    The synthetic PE really does carry an internal name — the export
    directory declares one — but no identity block, modes, log format or
    ABI constants exist to find, and none may be invented.
    """
    info = inspect_abi_bytes(build_pe(list(MTX_EXPORTS)), tmp_path)
    assert info.exports == MTX_EXPORTS
    assert info.internal_name == "TPChecksumPlugin.dll"
    assert info.guid is None
    assert info.version is None
    assert info.company is None
    assert info.name is None
    assert info.modes == ()
    assert info.error_codes == ()
    assert info.struct_sizes == ()
    assert info.log_path is None
    assert info.log_rows == ()


def test_checksum_abi_refuses_a_non_pe_file(tmp_path):
    with pytest.raises(ValueError, match="is not a PE executable"):
        inspect_abi_bytes(b"not a PE at all", tmp_path)


def test_checksum_abi_refuses_a_pe32_plus_image(tmp_path):
    with pytest.raises(ValueError, match="PE32"):
        inspect_abi_bytes(build_pe(list(MTX_EXPORTS), pe32_plus=True), tmp_path)
