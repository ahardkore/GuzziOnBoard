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
    if not STOCK.exists():
        pytest.skip(f"optional OEM research binary fixture absent: {STOCK.name}")
    return STOCK.read_bytes()


@pytest.fixture(scope="module")
def edited() -> bytes:
    if not EDITED.exists():
        pytest.skip(f"optional OEM research binary fixture absent: {EDITED.name}")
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
    report = denso_lookup.describe(stock, position=0x530B8)
    assert report["unordered_axes"] == 0
    e_19 = denso_lookup.read_entry(stock, 0x53D90)
    assert (e_19.kind, e_19.x_bits, e_19.y_bits, e_19.z_bits) == (0x19, 16, 8, 8)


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


def test_the_descriptor_chain_ends_where_the_bytes_stop_being_descriptors(stock):
    """The published generator over-reads this image by 171 entries; we must not.

    ``tientuk3/DensoToXDF`` walks the table with no per-record validation - it
    advances by the record size and stops only when the leading kind byte
    exceeds ``0x2A``. On this Hayabusa image that carried it 171 records past the
    real end, into ordinary code, and it reports 482 maps (156 2-D, 326 3-D)
    where the image holds 311 (45 2-D, 266 3-D).

    The record at ``0x54850`` - the first the generator would accept after the
    last real one - states ``z_addr = 0`` and an address of ``0x80653E``, which
    is outside a 1 MiB file. A descriptor that points past the end of the image
    it describes is not a descriptor, so the walk stops there. Pinned because a
    reader that trusted the generator's count would build a definition full of
    tables addressing bytes that do not exist, which is the over-claim this
    module exists to avoid.
    """
    entries = list(denso_lookup.iter_entries(stock, position=0x530B8))
    assert len(entries) == 311
    assert sum(1 for e in entries if e.is_3d) == 266
    assert sum(1 for e in entries if not e.is_3d) == 45

    last_end = entries[-1].offset + 20          # the last record is 3-D
    assert last_end == 0x54850
    head = stock[last_end:last_end + 20]
    assert int.from_bytes(head[12:16], "big") == 0, "z address must be zero"
    assert int.from_bytes(head[8:12], "big") > len(stock), "address must be out of range"

    # Every address the accepted walk does report stays inside the image.
    for entry in entries:
        for address in (entry.x_address, entry.y_address, entry.z_address):
            assert address is None or address < len(stock)


def test_suzuki_hayabusa_gen2_research_declares_offline_session_and_passes_audit():
    """The research-pair ECU profile must carry explicit offline session metadata."""
    import json
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    profile = json.loads(
        (root / "guzzionboard/catalog/ecus/suzuki_hayabusa_gen2_research.json").read_text(
            encoding="utf-8"
        )
    )
    session = profile["session"]
    assert session["protocol"] == "offline-tuning-only"
    assert session["physical_supported"] is False
    assert session["simulator_supported"] is False

    proc = subprocess.run(
        [sys.executable, str(root / "scripts/audit_guzzionboard_catalog.py"), str(root)],
        capture_output=True,
        text=True,
        check=False,
    )
    report = json.loads(proc.stdout)
    assert report["errors"] == []
