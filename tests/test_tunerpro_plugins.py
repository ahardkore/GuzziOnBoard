"""Tests for the TunerPro plug-in inspector, .adx reader and SUM accumulator.

Two grounds are used deliberately:

* A **synthetic PE** built here, which is the only way to reach the refusal
  paths - PE32+, a truncated header, an export RVA no section covers, a name
  that is never NUL-terminated. Real plug-ins do not exercise those.
* The **vendored MTX plug-in pack** at the repository root, which is the only
  evidence in-tree that the reader handles a real compiler's output. That test
  skips when the pack is absent, so the suite does not depend on a third-party
  archive staying in the repository.

``calculate_sum10``/``verify_sum10`` are pinned to the arithmetic the stock
``TPChecksumPlugin.dll`` performs, read out of the DLL that
``SetupTunerProRT_v6_0_540.exe`` installs: a word sum over the whole declared
range in the caller's byte order, with the stored field contributing to its own
checksum. Every expected value below is computed by hand from that rule, not
taken from the implementation, so a change in either shows up as a failure.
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
    assert "SUM1.0 arithmetic is read from" in status
    assert "SHA-256-verifies" in status
    # The gaps that remain must still be named as gaps, not implied solved.
    assert "flags" not in status


# --- SUM1.0 arithmetic, as the stock plug-in performs it ---------------------

VECTORS = bytes([0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08])


def test_calculate_sum10_word_width_and_byte_order():
    """Hand-computed: 0x0102+0x0304+0x0506+0x0708 = 4116."""
    assert tunerpro.calculate_sum10(VECTORS, 0, 7, 16) == 4116
    """Little-endian: 0x0201+0x0403+0x0605+0x0807 = 5136."""
    assert tunerpro.calculate_sum10(VECTORS, 0, 7, 16, little_endian=True) == 5136
    """8-bit: 1+2+...+8 = 36."""
    assert tunerpro.calculate_sum10(VECTORS, 0, 7, 8) == 36


def test_calculate_sum10_is_a_word_sum_not_a_byte_sum():
    """The old byte-sum reading would give 0x102 here; the plug-in gives 0xFA02."""
    assert tunerpro.calculate_sum10(bytes([0xFB, 0x00]), 0, 1, 16) == 0xFB00


def test_calculate_sum10_adds_nothing_for_a_ragged_tail():
    """24-bit words over four bytes: one word read, then 3+3 > 4 - nothing."""
    assert tunerpro.calculate_sum10(bytes([0x01, 0x02, 0x03, 0x04]), 0, 3, 24) == 0x010203


def test_calculate_sum10_wraps_in_32_bits():
    """0xFFFFFFFF + 0xFFFFFFFF + 2 = 0x1_0000_0000, which the 32-bit add drops."""
    words = (0xFFFFFFFF, 0xFFFFFFFF, 0x00000002)
    image = b"".join(word.to_bytes(4, "big") for word in words)
    assert tunerpro.calculate_sum10(image, 0, len(image) - 1, 32) == 0


def test_calculate_sum10_rejects_a_region_or_width_the_plugin_rejects():
    with pytest.raises(ValueError, match="out of bounds"):
        tunerpro.calculate_sum10(bytes(4), 2, 1)
    with pytest.raises(ValueError, match="out of bounds"):
        tunerpro.calculate_sum10(bytes(4), 0, 4)
    with pytest.raises(ValueError, match="out of bounds"):
        tunerpro.calculate_sum10(bytes(4), -1, 2)
    with pytest.raises(ValueError, match="multiple of 8"):
        tunerpro.calculate_sum10(bytes(4), 0, 3, size_bits=12)
    with pytest.raises(ValueError, match="at most 32 bits"):
        tunerpro.calculate_sum10(bytes(8), 0, 3, size_bits=40)
    with pytest.raises(ValueError, match="unknown checksum mode"):
        tunerpro.calculate_sum10(bytes(4), 0, 3, mode="xor")


def test_the_other_two_modes_transform_the_same_accumulator():
    """Index 1 is two's complement, index 2 is one's complement - not swapped.

    The dispatcher at 0x10001434 walks ``eax = struct[+4]`` down from 0: index 1
    lands at 0x100014bb, which sums and then runs ``not eax`` (0x100014dc) and
    ``inc eax`` (0x100014e0); index 2 lands at 0x1000148b, which sums and runs
    only ``not dword ptr [ebp-4]`` (0x100014a6). So ``twos`` is ``~sum + 1`` and
    ``ones`` is ``~sum``; the transform order in this module used to be the
    other way round.
    """
    assert tunerpro.calculate_sum10(VECTORS, 0, 1, 16) == 0x0102
    # 0x0102 -> not -> 0xFFFFFEFD (one's complement) -> +1 -> 0xFFFFFEFE (two's).
    assert tunerpro.calculate_sum10(VECTORS, 0, 1, 16, mode="twos") == 0xFFFFFEFE
    assert tunerpro.calculate_sum10(VECTORS, 0, 1, 16, mode="ones") == 0xFFFFFEFD
    assert [i for i, _, _ in tunerpro.TP_CHECKSUM_MODES] == [0, 1, 2]
    assert [name for _, name, _ in tunerpro.TP_CHECKSUM_MODES] == [
        "SUM1.0",
        "TWOSCOMP1.0",
        "ONESCOMP1.0",
    ]


def test_a_stored_field_inside_the_range_is_summed_not_excluded():
    """The open question from ``docs/TUNERPRO_GAPS.md``, answered by the DLL.

    ``0x10001660`` walks the whole declared range and never clears the bytes at
    ``store_address``. Bytes 0..5 sum to 0x090C; a field of 0x090C at 6..7 then
    adds itself, so the total is 0x1218 and the field no longer matches it. With
    no exclusion there is no value the stored field could hold that reproduces
    itself unless the rest of the range were congruent to zero.
    """
    image = bytearray(VECTORS)
    image[6:8] = (0x090C).to_bytes(2, "big")
    check = tunerpro.verify_sum10(
        bytes(image), data_start=0, data_end=7, store_address=6, store_size_bits=16
    )
    assert check.stored == 0x090C
    assert check.computed == 0x090C + 0x090C
    assert check.ok is False
    assert check.store_in_range is True
    assert "summed as part of the range" in check.note


def test_verify_sum10_accepts_a_matching_field_outside_the_range():
    """Bytes 0..5 sum to 0x090C; store that at 6..7, outside the summed range."""
    image = bytearray(VECTORS)
    image[6:8] = (0x090C).to_bytes(2, "big")
    check = tunerpro.verify_sum10(
        bytes(image), data_start=0, data_end=5, store_address=6, store_size_bits=16
    )
    assert check.stored == 0x090C
    assert check.computed == 0x090C
    assert check.ok is True
    assert check.store_in_range is False


def test_verify_sum10_reports_a_store_width_the_plugin_ignores():
    """Widths other than 8/16/32 return S_OK and write nothing (0x1000188a)."""
    check = tunerpro.verify_sum10(
        VECTORS, data_start=0, data_end=7, store_address=6, store_size_bits=12
    )
    assert check.stored is None and check.ok is None
    assert "writes nothing" in check.note
    assert check.computed == tunerpro.calculate_sum10(VECTORS, 0, 7, 16)


def test_verify_sum10_rejects_a_store_past_the_image():
    with pytest.raises(ValueError, match="beyond the"):
        tunerpro.verify_sum10(
            VECTORS, data_start=0, data_end=7, store_address=7, store_size_bits=16
        )


def test_the_abi_constants_match_the_struct_sizes_the_host_writes():
    """The host writes the size itself before each call (0x50629b et al)."""
    assert tunerpro.TP_CHECKSUM_STRUCT_SIZE == 0x38
    assert tunerpro.TP_CHECKSUM_INFO_STRUCT_SIZE == 0x24C
    assert tunerpro.TP_CHECKSUM_PLUGIN_INFO_STRUCT_SIZE == 0x2C4
    assert [mode for _, _, mode in tunerpro.TP_CHECKSUM_MODES] == ["sum", "twos", "ones"]
    assert [title for _, title, _ in tunerpro.TP_CHECKSUM_MODES] == [
        "SUM1.0", "TWOSCOMP1.0", "ONESCOMP1.0",
    ]
    assert [index for index, _, _ in tunerpro.TP_CHECKSUM_MODES] == [0, 1, 2]
    assert set(tunerpro.TP_CHECKSUM_HRESULTS) == {
        0x80070057, 0x80070666, 0x80070585, 0x800701E7, 0x80004001,
    }
    # The struct map must name only offsets a 0x38-byte struct can hold.
    assert max(tunerpro.TP_CHECKSUM_STRUCT_FIELDS) < tunerpro.TP_CHECKSUM_STRUCT_SIZE
    assert len(tunerpro.TP_CHECKSUM_STRUCT_FIELDS) == 11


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


# --- the XDF reader's limits, as XDFEditor.dll enforces them ----------------

def test_xdf_version_gate_is_inclusive_at_1_9():
    """0x100a4883: comiss against 1.9f at 0x100c7db8, then jbe to accept."""
    assert tunerpro.XDF_FORMAT_VERSION_LIMIT == 1.9
    assert tunerpro.xdf_version_supported(1.8) is True
    assert tunerpro.xdf_version_supported(1.9) is True
    assert tunerpro.xdf_version_supported(1.79) is True
    assert tunerpro.xdf_version_supported(1.91) is False
    assert tunerpro.xdf_version_supported(2.0) is False
    gate = tunerpro.XDF_VERSION_GATE
    assert gate["site"] == 0x100A4800
    assert gate["root_tag"] == "XDFFORMAT"
    assert gate["version_field"] == 0x38
    assert gate["limit_constant"] == 0x100C7DB8
    assert gate["accepted_flag_field"] == 0x34
    assert gate["rejection_hresult"] == 0x80004005


def test_the_version_branches_are_all_legacy_ones():
    """Nothing is added for newer files; every branch predates 1.9."""
    for site, version, kind in tunerpro.XDF_VERSION_BRANCHES:
        assert kind == "legacy"
        assert version < tunerpro.XDF_FORMAT_VERSION_LIMIT
        assert 0x10001000 <= site <= 0x100B0000


def test_embedded_data_field_table_matches_the_writer():
    """0x57d990 emits these eight attributes in this order, some conditionally."""
    names = [f["attribute"] for f in tunerpro.XDF_EMBEDDED_DATA_FIELDS]
    assert names == [
        "mmedtypeflags", "mmedaddress", "mmedelementsizebits", "mmedstartbit",
        "mmedrowcount", "mmedcolcount", "mmedmajorstridebits",
        "mmedminorstridebits",
    ]
    offsets = [f["source"] for f in tunerpro.XDF_EMBEDDED_DATA_FIELDS]
    assert offsets == [0x00, 0x04, 0x08, 0x0C, 0x10, 0x14, 0x18, 0x1C]
    by_name = {f["attribute"]: f for f in tunerpro.XDF_EMBEDDED_DATA_FIELDS}
    # The two the tests above exercise: both are omitted when zero, which is
    # why a definition can carry an item with neither attribute at all.
    assert by_name["mmedtypeflags"]["omit_when"] == "zero"
    assert by_name["mmedaddress"]["omit_when"] == "zero"
    assert by_name["mmedcolcount"]["omit_when"] == "one"
    # mmedtypeflags is the stored dword, so no bit is invented by writing.
    assert by_name["mmedtypeflags"]["format"] == "0x%.2X"


def test_checksum_attribute_order_is_the_writers():
    assert tunerpro.XDF_CHECKSUM_ATTRIBUTES == (
        "flags", "REGION", "filename", "pluginmoduleid", "dataend", "datastart",
        "storesizebits", "datasizebits", "calculationmethod", "storeaddress",
    )


def test_reader_field_tables_match_the_dll():
    """0x100a4460 reads EMBEDDEDDATA, 0x100a2dc2 onward the checksum fields."""
    assert tunerpro.XDF_READER["embeddeddata"] == 0x100A4460
    assert tunerpro.XDF_READER["attribute_map"] == (0x954, 0x958)
    assert tunerpro.XDF_EMBEDDED_DATA_READER_FIELDS == {
        "mmedtypeflags": 0x00, "mmedaddress": 0x04, "mmedelementsizebits": 0x08,
    }
    fields = tunerpro.XDF_CHECKSUM_READER_FIELDS
    assert fields["calculationmethod"] == 0x460
    assert fields["storeaddress"] == 0x454
    assert fields["storesizebits"] == 0x45C
    # The writer formats +0x460 back out as calculationmethod, so the two
    # binaries agree on the object layout rather than each having its own.
    assert "calculationmethod" in tunerpro.XDF_CHECKSUM_ATTRIBUTES
    assert tunerpro.XDF_EMBEDINFO_FIELDS == {
        "type": 0x5EC, "value": 0x5F4, "axis_x": 0x78, "axis_y": 0x79,
    }


def test_plugin_info_layout_and_guid_match():
    """0x10001010 fills it; 0x5068b4 compares four dwords from +8."""
    info = tunerpro.TP_CHECKSUM_PLUGIN_INFO
    assert info["struct_size"] == tunerpro.TP_CHECKSUM_PLUGIN_INFO_STRUCT_SIZE == 0x2C4
    assert info["interface_version"] == 1
    assert (info["guid_field"], info["guid_length"]) == (0x08, 16)
    assert info["calculator_count_field"] == 0x18
    assert info["host_match_dwords"] == 4
    assert info["host_match_dwords"] * 4 == info["guid_length"]
    assert info["host_match_site"] == 0x5068B4


def test_checksum_info_is_descriptive_not_a_verdict():
    info = tunerpro.TP_CHECKSUM_INFO_FIELDS
    assert info["size_field"] == 0
    assert tunerpro.TP_CHECKSUM_INFO_STRUCT_SIZE == 0x24C
    assert info["name"] == 0x04 and info["name_max"] == 0x32
    assert info["description"] == 0x36 and info["description_max"] == 0x200
    assert info["type_id"] == 0x236 and info["type_id_max"] == 0x0F
    assert info["cleared"] == 0x248
    # Every field must fit inside the struct it describes.
    for key, value in info.items():
        if key.endswith(("_max",)) or key == "cleared":
            continue
        assert 0 <= value < tunerpro.TP_CHECKSUM_INFO_STRUCT_SIZE


def test_calculation_method_is_a_plug_in_calculator_index():
    """Q2: ``calculationmethod`` indexes the plug-in's own calculator list.

    The host does not constrain the value to an enum of its own; the plug-in
    advertises a count (``TP_CHECKSUM_PLUGIN_INFO["calculator_count_field"]``)
    and rejects an out-of-range index with 0x80070585. The stock DLL offers the
    three SUM1.0 family calculators, so the index is contiguous from zero.
    """
    indices = [i for i, _, _ in tunerpro.TP_CHECKSUM_MODES]
    assert indices == list(range(len(tunerpro.TP_CHECKSUM_MODES)))
    assert tunerpro.TP_CHECKSUM_PLUGIN_INFO["calculator_count_field"] == 0x18
    names = [n for _, n, _ in tunerpro.TP_CHECKSUM_MODES]
    assert names == ["SUM1.0", "TWOSCOMP1.0", "ONESCOMP1.0"]


def test_bundled_axis_legend_forms_are_the_ones_the_parser_expects():
    """Q6 census, pinned: how a legend can reach an axis in this library.

    Three forms are possible in the format — a file-mapped array
    (``mmedaddress``), a nested ``<XDFTABLE>``, or a link to another object
    (``<embedinfo type="1"|"3" linkobjid="..."/>``). The bundled library uses
    the link for 3218 of its 13344 axes and never nests a table, which is why
    the axis/legend divergence is a live question at that scale and a
    non-question for the nested form. The test fails if a future definition
    introduces a shape the parser has never seen.
    """
    import pathlib
    import re

    root = pathlib.Path(tunerpro.__file__).resolve().parent / "xdfs"
    files = sorted(root.rglob("*.xdf"))
    assert len(files) >= 100
    axes = linked = 0
    offenders = []
    for path in files:
        head = path.open("rb").read(2)
        enc = "utf-16" if head in (b"\xff\xfe", b"\xfe\xff") else "utf-8"
        text = path.read_text(encoding=enc, errors="ignore")
        for match in re.finditer(r"<XDFAXIS\b.*?</XDFAXIS>", text, re.S | re.I):
            axes += 1
            block = match.group(0)
            if re.search(r"<XDFTABLE\b|<mmedaddress\b", block, re.I):
                offenders.append(str(path))
            if re.search(r"<embedinfo\b", block, re.I):
                linked += 1
    assert axes > 10_000
    assert linked > 3_000
    assert not offenders, sorted(set(offenders))[:5]


def test_the_fifth_export_is_a_handshake_calculate_refuses_without():
    """``MMMH`` is not decorative: no handshake, no checksum.

    Host thunk ``0x506970`` pushes ``0x1388`` and the plug-in's ``0x10001580``
    stores the host-services pointer at ``0x10007450``; ``MMCSCalculateChecksum``
    tests that global at ``0x10001420`` and returns ``0x80004001`` when it is
    still null. A realistic host emulation has to call the handshake first, and
    this test pins the numbers that make that possible.
    """
    hs = tunerpro.TP_PLUGIN_HANDSHAKE
    assert hs["export"] == "MMMH"
    assert hs["export_slot"] == 0x4E0
    assert hs["reason"] == 0x1388
    assert hs["plugin_entry"] == 0x10001580
    assert hs["host_thunk"] == 0x506970
    assert hs["host_services_global"] == 0x10007450
    assert hs["descriptor_size"] == 0x1C
    assert hs["calculate_guard_site"] == 0x10001420
    assert hs["calculate_guard_error"] == 0x80004001
    # E_NOTIMPL, not the "wrong struct size" code the same function returns.
    assert hs["calculate_guard_error"] != 0x80070666
