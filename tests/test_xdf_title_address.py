"""A definition that names its own address in the title, and gets it wrong.

Several Marelli definitions label every table with the table's own address - the
title reads ``C7 B6 06 Legend TPS10 B`` for the table at ``0x7B606``, where the
leading byte is the flash segment rather than part of the offset. That makes the
title an independent statement of where the table lives, so the two can be
checked against each other without an image of the bike in front of you.

This matters because the bundled BMW C600 definition got it wrong: it declared
``0xC7B606`` for the table titled ``C7 B6 06``, which is the title's digits
concatenated with the segment byte left on. The declared address sat 12 MB
outside a 512 KiB file, so the table could not be read at all - and it failed
when someone opened the map, not before.

The correction is an override applied at load time, not an edit to the file: a
vendored XDF has to stay byte-identical to the zip it came from, which
``tests/test_vendor_mirror.py`` enforces. The override is keyed by the upstream
sha256, so it can only ever apply to the file it was written against, and the
audit reports it so nobody has to guess why the app reads a different address
than the file on disk says.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from guzzionboard import maps
from guzzionboard.firmware import FirmwareImage

XDF_ROOT = ROOT / "guzzionboard" / "xdfs"
BMW = XDF_ROOT / "bmw" / "MBC1_BMW_C600_V1.01.xdf"

UPSTREAM_SHA256 = "99510771a9792b06b575aacd38166c4b23d0952455b62222527a63b30f5b9dcb"
CORRECTIONS = ROOT / "guzzionboard" / "xdf_corrections.json"


def _finding(report, check):
    return [item for item in report["findings"] if item["check"] == check]


def _is_segment_title(title: str) -> bool:
    head = (title or "").split(" ")
    return len(head) >= 3 and all(
        len(part) == 2 and all(c in "0123456789ABCDEF" for c in part)
        for part in head[:3]
    )


def test_the_c600_table_is_where_its_title_says_it_is():
    """The corrected address, and the arithmetic that leaves no gap."""
    xdf = maps.XdfFile.from_file(BMW)
    table = next(t for t in xdf.tables if t.title == "C7 B6 06 Legend TPS10 B")
    assert table.embedded.address == 0x7B606
    # 10 rows of 16 bits ends exactly where the next table begins: a byte-count
    # typo would not land on that boundary.
    assert table.embedded.address + table.embedded.rows * 2 == 0x7B61A


def test_the_c600_table_renders_on_an_image_of_the_declared_size():
    """Before the correction this raised XdfRangeError, mid-edit."""
    xdf = maps.XdfFile.from_file(BMW)
    image = FirmwareImage(data=bytes(xdf.region_size))
    rendered = xdf.render(image)
    assert len(rendered["tables"]) == 34
    assert not [t for t in rendered["tables"] if t.get("error")]
    entry = next(t for t in rendered["tables"] if "TPS10 B" in t["title"])
    assert entry["address"] == "0x7B606"


def test_the_c600_definition_no_longer_has_a_fatal_finding():
    report = maps.XdfFile.from_file(BMW).validate_definition()
    assert report["fatal"] == 0
    assert report["ok"] is True


def test_the_mistyped_address_is_named_as_a_title_mismatch_not_just_a_bound():
    """Read without the override and the audit explains the cause, not the effect.

    from_string() takes the file as written, so this is the upstream defect; the
    override only applies where a sha256 keys it.
    """
    raw = BMW.read_bytes().decode("ISO-8859-1")
    assert 'mmedaddress="0xC7B606"' in raw
    report = maps.XdfFile.from_string(raw).validate_definition()

    mismatch = _finding(report, "title-address")
    assert len(mismatch) == 1
    assert mismatch[0]["level"] == "fatal"
    assert mismatch[0]["item"] == "C7 B6 06 Legend TPS10 B"
    assert "0x7B606" in mismatch[0]["detail"]
    assert "0xC7B606" in mismatch[0]["detail"]
    # The bounds check still fires too: the new check does not replace it.
    assert _finding(report, "region-bounds")


def test_every_bundled_segment_titled_table_agrees_with_its_address():
    """No false positives: every table carrying such a title is already right."""
    checked = 0
    for path in sorted(XDF_ROOT.glob("*/*.xdf")):
        try:
            xdf = maps.XdfFile.from_file(path)
        except maps.XdfError:
            continue
        assert not _finding(xdf.validate_definition(), "title-address"), path.name
        checked += sum(1 for table in xdf.tables if _is_segment_title(table.title))
    assert checked >= 68


def test_a_definition_whose_titles_are_not_addresses_is_left_alone():
    """'New Table 24 6x8' is a name, not a claim about where the table lives."""
    checked = 0
    for path in sorted(XDF_ROOT.glob("*/*.xdf")):
        try:
            xdf = maps.XdfFile.from_file(path)
        except maps.XdfError:
            continue
        if not any(_is_segment_title(t.title) for t in xdf.tables):
            assert not _finding(xdf.validate_definition(), "title-address"), path.name
        checked += 1
    assert checked >= 100


def test_the_file_on_disk_is_left_exactly_as_upstream_shipped_it():
    """A vendored definition stays byte-identical; the fix is at load time."""
    assert hashlib.sha256(BMW.read_bytes()).hexdigest() == UPSTREAM_SHA256
    raw = BMW.read_bytes().decode("ISO-8859-1")
    assert 'mmedaddress="0xC7B606"' in raw


def test_the_override_is_keyed_by_the_upstream_hash_and_says_what_it_did():
    record = json.loads(CORRECTIONS.read_text())
    group = record["corrections"][UPSTREAM_SHA256]
    assert group["vendor_path"] == "bmw/MBC1_BMW_C600_V1.01.xdf"
    override = group["overrides"][0]
    assert override["uniqueid"] == "0x1FE7"
    assert override["declared"] == "0xC7B606"
    assert override["corrected"] == "0x7B606"
    assert override["reason"]


def test_an_override_only_applies_to_the_file_it_was_written_against():
    """Keyed by sha256: a different file is never corrected."""
    xdf = maps.XdfFile.from_string(BMW.read_bytes().decode("ISO-8859-1"))
    maps.apply_corrections(xdf, "0" * 64)
    assert xdf.corrections == []
    table = next(t for t in xdf.tables if t.title == "C7 B6 06 Legend TPS10 B")
    assert table.embedded.address == 0xC7B606


def test_the_correction_is_reported_rather_than_applied_silently():
    report = maps.XdfFile.from_file(BMW).validate_definition()
    told = [f for f in report["findings"] if f["check"] == "address-corrected"]
    assert len(told) == 1
    assert told[0]["item"] == "C7 B6 06 Legend TPS10 B"
    assert "0xC7B606" in told[0]["detail"] and "0x7B606" in told[0]["detail"]


def test_no_other_bundled_definition_is_rewritten_on_load():
    """One correction, applied to one file: nothing else is touched."""
    applied = 0
    for path in sorted(XDF_ROOT.glob("*/*.xdf")):
        try:
            xdf = maps.XdfFile.from_file(path)
        except maps.XdfError:
            continue
        applied += len(xdf.corrections)
        if path != BMW:
            assert xdf.corrections == [], path.name
    assert applied == 1
