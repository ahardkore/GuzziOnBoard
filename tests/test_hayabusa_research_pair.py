"""Two research images in this repository, finally identified from their bytes.

``docs/STOCK ECU OPEN.bin`` and ``docs/Boost map ON Legacy.bin`` sat in the
repository as unnamed 1 MiB uploads.  They are not unnamed: both carry a Denso
SuperH/M32R descriptor table and a Suzuki part-number string, and the pair
difference is not a calibration edit.

These tests read the committed files directly - no network, no fixture - because
the point is that the repository already held this evidence.
"""
from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from guzzionboard import denso_draft, denso_lookup

STOCK = ROOT / "docs" / "STOCK ECU OPEN.bin"
EDITED = ROOT / "docs" / "Boost map ON Legacy.bin"

STOCK_SHA256 = "c79db2a9adb50ccee224559d087fca3645bf62c59ef838524ecb69937fd1cf67"
EDITED_SHA256 = "b7344fd9f235fd9d55cb70b1dd3cc5ca04e8c99360e28aecbed23eae7a9898c0"


@pytest.fixture(scope="module")
def stock() -> bytes:
    return STOCK.read_bytes()


@pytest.fixture(scope="module")
def edited() -> bytes:
    return EDITED.read_bytes()


def test_the_two_files_are_the_files_this_record_describes(stock, edited):
    assert len(stock) == len(edited) == 1048576
    assert hashlib.sha256(stock).hexdigest() == STOCK_SHA256
    assert hashlib.sha256(edited).hexdigest() == EDITED_SHA256


def test_both_carry_a_denso_descriptor_table(stock, edited):
    for data in (stock, edited):
        assert denso_lookup.find_lookup_table(data) == 0x530B8
        entries = list(denso_lookup.iter_entries(data, position=0x530B8))
        assert len(entries) == 311
        assert sum(1 for entry in entries if entry.is_3d) == 266
        assert sum(entry.cells for entry in entries) == 204269


def test_the_images_name_their_own_part_numbers(stock):
    """A Suzuki part number, inside the file, at a fixed offset.

    ``32920-15H0`` and ``32920-15H10`` are Hayabusa ECUs in public parts
    listings.  The string is the file's own claim; the listing is what makes it
    readable.  Neither is a bench verification of fitment.
    """
    assert b"32920-15H1*" in stock[0x7D0F6:0x7D120]
    assert b"32920-15H0" in stock[0x7D0F6:0x7D120]


def test_no_changed_byte_lies_inside_a_declared_table(stock, edited):
    """The 'boost' file is a code patch, not a calibration edit.

    This is the finding that matters: an XDF built from this ECU's descriptor
    table would show both files as identical, so a definition alone is never a
    tuning claim.
    """
    report = denso_draft.compare_images(stock, edited)
    assert report.differing_bytes == 1843
    assert report.inside_tables == 0
    assert report.tables_changed == 0
    assert report.outside_tables == 1843
    assert report.verdict == "outside-every-declared-table"


def test_the_edited_file_writes_into_a_block_the_stock_file_leaves_erased(stock, edited):
    block = slice(0x55800, 0x55F70)
    assert set(stock[block]) == {0xFF}
    assert edited[block] != stock[block]


def test_the_catalog_routes_this_profile_without_claiming_capability():
    from guzzionboard import tune_readiness

    report = tune_readiness.readiness_report()
    suzuki = next(make for make in report["makes"] if make["make"] == "Suzuki")
    row = next(p for p in suzuki["profiles"]
               if p["profile"] == "suzuki_hayabusa_gen2_research")
    assert row["tunable_now"] is False
    assert row["first_blocker"]["stage"] == "definition"
