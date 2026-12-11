"""Drafts from a descriptor table, and what a pair of images can prove.

Two claims are tested here, and they are different claims:

* a descriptor table can be turned into an editable definition whose addresses,
  shapes and breakpoints are all read out of the image, while its *titles* stay
  honest - a shape and an address, never a function name;
* two images of the same ECU can be compared against that table, which is the
  only way to say whether an edit landed in calibration or somewhere else
  entirely.

The synthetic dumps below are built in the published descriptor layout, the same
one ``tests/test_denso_lookup.py`` pins against a real dump.  A synthetic fixture
is enough for these questions because both answers are "did the code read the
bytes that are there" - neither one depends on which ECU the bytes came from.
"""
from __future__ import annotations

import json
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from guzzionboard import denso_draft, denso_lookup, maps
from guzzionboard.firmware import FirmwareImage

POSITION = 0x1000
SIZE = 0x4000
Z_BASE = 0x2000


def _entry(kind: int, cols: int, rows: int, x_addr: int, z_addr: int,
           y_addr: int | None = None) -> bytes:
    if kind > 0xF:
        return struct.pack(">BBBxIIIxxxx", kind, cols, rows, x_addr, y_addr or 0, z_addr)
    return struct.pack(">BBxxIIxxxx", kind, cols, x_addr, z_addr)


def _dump(entries: int = 5) -> bytearray:
    """A background of 0xFF with a descriptor table and real ordered axes."""
    data = bytearray(b"\xff" * SIZE)
    offset = POSITION
    for index in range(entries):
        cols, rows = 4, 3
        x_addr = 0x1800 + index * 8
        y_addr = 0x1840 + index * 6
        z_addr = Z_BASE + index * 64
        data[offset:offset + 20] = _entry(0x29, cols, rows, x_addr, z_addr, y_addr)
        offset += 20
        for i in range(cols):
            data[x_addr + i * 2:x_addr + i * 2 + 2] = (1000 + i * 500).to_bytes(2, "big")
        for i in range(rows):
            data[y_addr + i * 2:y_addr + i * 2 + 2] = (i * 10).to_bytes(2, "big")
        for cell in range(cols * rows):
            data[z_addr + cell] = 20 + index + cell
    return data


PROVENANCE = ("a synthetic descriptor table built in the published Denso layout "
              "for these tests")
SOURCE = "descriptor table at 0x1000, placed by the test fixture"


def _draft(data: bytes, **kwargs):
    return denso_draft.draft_from_image(
        data, profile="synthetic_denso_pair", family="Synthetic Denso",
        provenance=PROVENANCE, source=SOURCE, **kwargs)


# -- a pair of images -------------------------------------------------------

def test_an_edit_inside_a_declared_table_is_a_calibration_edit():
    stock = _dump()
    edited = bytearray(stock)
    edited[Z_BASE + 3] = 99
    report = denso_draft.compare_images(bytes(stock), bytes(edited))
    assert report.verdict == "calibration-edit"
    assert report.differing_bytes == 1
    assert report.inside_tables == 1
    assert report.outside_tables == 0
    assert report.tables_changed == 1
    assert report.tables_total == 5


def test_an_edit_outside_every_table_is_named_as_such():
    stock = _dump()
    edited = bytearray(stock)
    edited[0x100] = 0x00          # before the descriptor table, in nothing declared
    report = denso_draft.compare_images(bytes(stock), bytes(edited))
    assert report.verdict == "outside-every-declared-table"
    assert report.inside_tables == 0
    assert report.outside_tables == 1
    assert report.tables_changed == 0


def test_an_edit_that_fills_erased_space_is_flagged():
    stock = _dump()
    edited = bytearray(stock)
    for offset in range(0x3000, 0x3010):
        edited[offset] = 0x00
    report = denso_draft.compare_images(bytes(stock), bytes(edited))
    assert report.erased_block_used is True
    assert report.verdict == "outside-every-declared-table"


def test_a_mixed_edit_is_not_called_a_calibration_edit():
    stock = _dump()
    edited = bytearray(stock)
    edited[Z_BASE] = 0x07
    edited[0x100] = 0x00
    report = denso_draft.compare_images(bytes(stock), bytes(edited))
    assert report.verdict == "mixed-calibration-and-other"
    assert (report.inside_tables, report.outside_tables) == (1, 1)


def test_two_identical_files_are_reported_as_identical():
    stock = _dump()
    report = denso_draft.compare_images(bytes(stock), bytes(stock))
    assert report.verdict == "identical"
    assert report.differing_bytes == 0


def test_images_of_different_sizes_are_refused_not_compared():
    with pytest.raises(denso_lookup.DensoLayoutError, match="different sizes"):
        denso_draft.compare_images(bytes(_dump()), bytes(_dump()[: SIZE - 4]))


def test_an_image_without_descriptors_cannot_be_compared():
    with pytest.raises(denso_lookup.DensoLayoutError, match="no map lookup table"):
        denso_draft.compare_images(b"\xff" * SIZE, b"\xff" * (SIZE - 1) + b"\x00")


def test_the_pair_report_carries_both_digests_and_is_json_serialisable():
    stock = _dump()
    report = denso_draft.compare_images(bytes(stock), bytes(stock))
    payload = report.as_dict()
    assert len(payload["stock_sha256"]) == 64
    assert payload["stock_sha256"] == payload["edited_sha256"]
    json.dumps(payload)


# -- a draft from one image -------------------------------------------------

def test_the_draft_names_shapes_and_addresses_but_no_function():
    draft = _draft(bytes(_dump()))
    titles = [table["title"] for table in draft.tables]
    assert titles
    for title in titles:
        assert " at 0x" in title
        assert "descriptor 0x" in title
        for banned in ("fuel", "ignition", "limiter", "spark", "injection"):
            assert banned not in title.lower()


def test_the_draft_is_labelled_unreviewed_and_says_what_it_cannot_prove():
    draft = _draft(bytes(_dump()))
    assert draft.payload["confidence"] == "authored-not-reviewed"
    assert draft.payload["evidence"]["method"] == "denso-descriptor-table"
    assert draft.payload["evidence"]["descriptors"] == 5
    assert draft.payload["evidence"]["tables_emitted"] == len(draft.tables)
    assert len(draft.payload["unverified"]) >= 3
    assert any("fitment" in line for line in draft.payload["unverified"])
    assert any("checksum" in line for line in draft.payload["unverified"])


def test_the_draft_refuses_to_render_itself_as_more_than_a_draft():
    draft = _draft(bytes(_dump()))
    payload = dict(draft.payload)
    payload["confidence"] = "verified"
    with pytest.raises(ValueError, match="cannot carry confidence"):
        denso_draft.DraftDefinition(payload=payload).to_xdf()


def test_the_draft_xdf_renders_the_images_own_bytes(tmp_path):
    data = _dump()
    draft = _draft(bytes(data))
    path = tmp_path / "draft.xdf"
    path.write_text(draft.to_xdf(), encoding="utf-8")
    definition = maps.XdfFile.from_file(path)
    out = definition.render(FirmwareImage(data=bytes(data)))
    assert out["errors"] == []
    assert len(out["tables"]) == len(draft.tables)
    # The first cell of the first table is the byte at the descriptor's address.
    assert out["tables"][0]["values"][0][0] == data[Z_BASE]


def test_max_tables_truncates_the_draft_and_records_it():
    draft = _draft(bytes(_dump()), max_tables=2)
    assert len(draft.tables) == 2
    assert draft.payload["evidence"]["tables_emitted"] == 2
    assert draft.payload["evidence"]["descriptors"] == 5


def test_an_empty_image_yields_no_draft():
    with pytest.raises(denso_lookup.DensoLayoutError):
        _draft(b"\xff" * SIZE)


def test_the_draft_needs_a_provenance_and_a_source():
    with pytest.raises(denso_lookup.DensoLayoutError, match="where the layout came from"):
        denso_draft.draft_from_image(bytes(_dump()), profile="p", family="f",
                                     provenance=PROVENANCE, source="   ")


# -- the bench commands -----------------------------------------------------

def _bench():
    sys.path.insert(0, str(ROOT / "scripts"))
    import tune_bench

    return tune_bench


def test_the_bench_explains_a_code_only_edit(tmp_path, capsys):
    stock = _dump()
    edited = bytearray(stock)
    edited[0x100] = 0x00
    stock_path = tmp_path / "stock.bin"
    edited_path = tmp_path / "edited.bin"
    stock_path.write_bytes(bytes(stock))
    edited_path.write_bytes(bytes(edited))
    code = _bench().main(["pair", "--stock", str(stock_path),
                          "--edited", str(edited_path)])
    out = capsys.readouterr().out
    assert code == 0
    assert "outside every declared table" in out
    assert "no XDF for this calibration would show it" in out


def test_the_bench_reports_a_calibration_edit_as_one(tmp_path, capsys):
    stock = _dump()
    edited = bytearray(stock)
    edited[Z_BASE + 3] = 42
    stock_path = tmp_path / "stock.bin"
    edited_path = tmp_path / "edited.bin"
    stock_path.write_bytes(bytes(stock))
    edited_path.write_bytes(bytes(edited))
    assert _bench().main(["pair", "--stock", str(stock_path),
                          "--edited", str(edited_path)]) == 0
    assert "the edit is a calibration change" in capsys.readouterr().out


def test_the_bench_refuses_to_compare_different_sizes(tmp_path):
    stock_path = tmp_path / "stock.bin"
    edited_path = tmp_path / "edited.bin"
    stock_path.write_bytes(bytes(_dump()))
    edited_path.write_bytes(bytes(_dump()[:SIZE - 4]))
    assert _bench().main(["pair", "--stock", str(stock_path),
                          "--edited", str(edited_path)]) == 2


def test_the_bench_writes_a_draft_and_audits_what_it_wrote(tmp_path, capsys):
    image = tmp_path / "dump.bin"
    image.write_bytes(bytes(_dump()))
    out = tmp_path / "draft.xdf"
    code = _bench().main([
        "draft", "--image", str(image), "--profile", "synthetic_denso_pair",
        "--family", "Synthetic Denso", "--provenance", PROVENANCE,
        "--source", SOURCE, "--out", str(out)])
    assert code == 0
    assert out.is_file()
    streamed = capsys.readouterr().out
    assert "structurally-plausible" in streamed
    assert "never" not in streamed.lower() or "does not pretend" in streamed


def test_the_bench_emits_the_draft_payload_as_json(tmp_path, capsys):
    image = tmp_path / "dump.bin"
    image.write_bytes(bytes(_dump()))
    assert _bench().main([
        "draft", "--image", str(image), "--profile", "synthetic_denso_pair",
        "--family", "Synthetic Denso", "--provenance", PROVENANCE,
        "--source", SOURCE, "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["confidence"] == "authored-not-reviewed"
    assert payload["evidence"]["method"] == "denso-descriptor-table"
