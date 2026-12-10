"""Changed bytes, located and classified - and never interpreted.

The last two tests are the point of this module's ``NOTE``.  This project's own
notes once described the Hayabusa pair's changed bytes as "SH-2 opcodes" because
the ECU is a SuperH part.  Disassembling them shows that is not what they are.
If someone writes that sentence again, the pinning test here fails only if the
bytes change - so the assumption is recorded in prose too, in
``docs/DYNOAI_AND_UPLOADS.md``.  What the tests *can* enforce is that the module
never grows a decoder of its own.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from guzzionboard import changed_sites, denso_draft, denso_lookup

SIZE = 0x6000
TABLE = 0x1000
Z_BASE = 0x3000
CONTEXT = changed_sites.CONTEXT


def _entry(cols: int, rows: int, x_addr: int, y_addr: int, z_addr: int) -> bytes:
    import struct

    return struct.pack(">BBBxIIIxxxx", 0x29, cols, rows, x_addr, y_addr, z_addr)


def _dump(entries: int = 6) -> bytearray:
    data = bytearray(b"\xff" * SIZE)
    offset = TABLE
    for index in range(entries):
        x_addr, y_addr = 0x1800 + index * 8, 0x1840 + index * 6
        z_addr = Z_BASE + index * 64
        data[offset:offset + 20] = _entry(4, 3, x_addr, y_addr, z_addr)
        offset += 20
        for i in range(4):
            data[x_addr + i * 2:x_addr + i * 2 + 2] = (1000 + i * 500).to_bytes(2, "big")
        for i in range(3):
            data[y_addr + i * 2:y_addr + i * 2 + 2] = (i * 10).to_bytes(2, "big")
        for cell in range(12):
            data[z_addr + cell] = 20 + index + cell
    # Some "program" bytes, so the 0xFF fill is not the only non-table content.
    data[0x400:0x420] = bytes(range(0x20))
    return data


def test_one_changed_byte_is_one_site_of_length_one():
    stock = _dump()
    edited = bytearray(stock)
    edited[Z_BASE + 2] = 0x00
    sites = changed_sites.find_sites(bytes(stock), bytes(edited))
    assert len(sites) == 1
    assert sites[0].offset == Z_BASE + 2
    assert sites[0].length == 1
    assert sites[0].changed == 1


def test_nearby_changes_form_one_site_and_distant_ones_do_not():
    stock = _dump()
    edited = bytearray(stock)
    edited[Z_BASE + 1] = 0x00
    edited[Z_BASE + 3] = 0x00                 # 2 bytes away: same site
    edited[0x4000] = 0x00                     # far away: its own site
    sites = changed_sites.find_sites(bytes(stock), bytes(edited))
    assert [site.offset for site in sites] == [Z_BASE + 1, 0x4000]
    assert sites[0].length == 3


def test_context_is_kept_separate_so_bytes_are_never_counted_twice():
    """Overlapping context windows used to inflate the total by 15 bytes."""
    stock = _dump()
    edited = bytearray(stock)
    for offset in (0x4000, 0x4002):
        edited[offset] = 0x00
    payload = changed_sites.describe_sites(bytes(stock), bytes(edited))
    listed = sum(site["changed_bytes"] for site in payload["sites"])
    assert listed == payload["total_changed_bytes"] == 2
    site = payload["sites"][0]
    assert len(site["context_before_hex"].split()) == CONTEXT
    assert site["run_before_hex"] == stock[0x4000:0x4003].hex(" ")


def test_a_calibration_change_is_classified_and_names_its_descriptor():
    stock = _dump()
    edited = bytearray(stock)
    edited[Z_BASE + 5] = 0x01
    payload = changed_sites.describe_sites(bytes(stock), bytes(edited))
    site = payload["sites"][0]
    assert site["kind"] == "calibration"
    assert site["descriptor_offset"] == TABLE
    assert payload["site_counts"]["calibration"] == 1


def test_writing_into_erased_space_is_its_own_kind():
    stock = _dump()
    edited = bytearray(stock)
    edited[0x5000] = 0x00
    payload = changed_sites.describe_sites(bytes(stock), bytes(edited))
    assert payload["sites"][0]["kind"] == "erased-in-stock"
    assert payload["sites"][0]["descriptor_offset"] is None


def test_a_change_in_neither_is_program_and_claims_nothing():
    stock = _dump()
    edited = bytearray(stock)
    edited[0x410] = 0x7F
    payload = changed_sites.describe_sites(bytes(stock), bytes(edited))
    site = payload["sites"][0]
    assert site["kind"] == "program"
    assert "instruction" in payload["note"]
    # No field in the report names an architecture, a function or a purpose.
    # The note is checked separately: it is the one place allowed to say that
    # this module does not identify an instruction set.
    sites = json.dumps(payload["sites"]).lower()
    for banned in ("opcode", "opcodes", "superh", "sh-2", "instruction",
                   "mnemonic", "torque", "limiter", "checksum"):
        assert banned not in sites
    assert "does not identify an instruction set" in payload["note"].lower()


def test_different_sizes_are_refused():
    with pytest.raises(denso_lookup.DensoLayoutError, match="different sizes"):
        changed_sites.find_sites(b"\xff" * SIZE, b"\xff" * (SIZE - 2))


def test_identical_files_have_no_sites():
    stock = _dump()
    payload = changed_sites.describe_sites(bytes(stock), bytes(stock))
    assert payload["sites"] == []
    assert payload["total_changed_bytes"] == 0


def test_the_report_agrees_with_the_pair_verdict():
    """Two modules, one answer: the same bytes, counted the same way."""
    stock = _dump()
    edited = bytearray(stock)
    edited[Z_BASE] = 0x00
    edited[0x5000] = 0x00
    payload = changed_sites.describe_sites(bytes(stock), bytes(edited))
    pair = denso_draft.compare_images(bytes(stock), bytes(edited))
    assert payload["total_changed_bytes"] == pair.differing_bytes
    assert payload["changed_byte_counts"]["calibration"] == pair.inside_tables


# -- the bench command ------------------------------------------------------

def _bench():
    sys.path.insert(0, str(ROOT / "scripts"))
    import tune_bench

    return tune_bench


def test_the_bench_lists_sites_and_marks_the_changed_bytes(tmp_path, capsys):
    stock = _dump()
    edited = bytearray(stock)
    edited[0x410] = 0x7F
    a, b = tmp_path / "a.bin", tmp_path / "b.bin"
    a.write_bytes(bytes(stock))
    b.write_bytes(bytes(edited))
    assert _bench().main(["sites", "--stock", str(a), "--edited", str(b)]) == 0
    out = capsys.readouterr().out
    assert "1 site(s)" in out
    assert "program" in out
    assert "[7f]" in out          # the changed run is bracketed in the hex dump
    assert "does not identify an instruction set" in out


def test_the_bench_can_show_only_one_kind(tmp_path, capsys):
    stock = _dump()
    edited = bytearray(stock)
    edited[Z_BASE] = 0x00
    edited[0x5000] = 0x00
    a, b = tmp_path / "a.bin", tmp_path / "b.bin"
    a.write_bytes(bytes(stock))
    b.write_bytes(bytes(edited))
    assert _bench().main(["sites", "--stock", str(a), "--edited", str(b),
                          "--only", "calibration"]) == 0
    out = capsys.readouterr().out
    assert "0x3000" in out
    assert "0x5000" not in out
