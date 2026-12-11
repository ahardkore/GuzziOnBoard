"""The `vendor/guzzidiag/` mirror and what was imported out of it.

These tests are integrity checks on third-party content, not on behaviour:
they fail if the mirrored archive drifts from its manifest, if a vendored
XDF no longer matches the bytes recorded in PROVENANCE.json, or if an
imported file stops parsing with this project's own parser.
"""
from __future__ import annotations

import hashlib
import json
import re
import zipfile
from pathlib import Path

import pytest

from guzzionboard.maps import XdfFile, load_bundled_xdfs

REPO_ROOT = Path(__file__).resolve().parent.parent
VENDOR_ROOT = REPO_ROOT / "vendor" / "guzzidiag"
MANIFEST_PATH = VENDOR_ROOT / "MANIFEST.json"
IES2_ROOT = REPO_ROOT / "vendor" / "ies2"
XDF_ROOT = REPO_ROOT / "guzzionboard" / "xdfs"


def load(path: Path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(scope="module")
def manifest():
    if not MANIFEST_PATH.exists():
        pytest.skip("vendor mirror not present in this checkout")
    return load(MANIFEST_PATH)


def test_manifest_matches_the_files_on_disk(manifest):
    listed = {e["path"] for e in manifest["files"]}
    actual = {
        str(p.relative_to(REPO_ROOT))
        for section in ("xdf", "tools")
        for p in (VENDOR_ROOT / section).iterdir()
        if p.is_file()
    }
    assert listed == actual, (
        "run python3 scripts/vendor_manifest.py after changing the mirror"
    )


def test_every_mirrored_file_hashes_as_recorded(manifest):
    for entry in manifest["files"]:
        data = (REPO_ROOT / entry["path"]).read_bytes()
        assert len(data) == entry["bytes"], entry["filename"]
        assert hashlib.sha256(data).hexdigest() == entry["sha256"], \
            entry["filename"]


def test_xdf_section_holds_xdfs_and_tools_section_does_not(manifest):
    for entry in manifest["files"]:
        if entry["section"] != "xdf":
            continue
        names = [c["name"].lower() for c in entry["contents"]]
        assert any(n.endswith(".xdf") for n in names), entry["filename"]


def test_no_duplicate_archives_in_the_mirror(manifest):
    by_hash: dict[str, list[str]] = {}
    for entry in manifest["files"]:
        by_hash.setdefault(entry["sha256"], []).append(entry["filename"])
    dupes = {h: n for h, n in by_hash.items() if len(n) > 1}
    assert not dupes, f"duplicate downloads in the mirror: {dupes}"


def test_every_mirrored_xdf_zip_was_imported(manifest):
    provenance = load(XDF_ROOT / "PROVENANCE.json")
    imported = {e["origin_zip"].lower() for e in provenance.values()
                if e.get("origin_zip")}
    missing = sorted(
        e["filename"] for e in manifest["files"]
        if e["section"] == "xdf" and e["filename"].lower() not in imported
    )
    assert not missing, (
        "mirrored but not imported — run "
        f"scripts/import_xdfs.py --source vendor/guzzidiag/xdf: {missing}"
    )


def test_vendored_xdfs_match_provenance_hashes():
    provenance = load(XDF_ROOT / "PROVENANCE.json")
    assert provenance, "nothing vendored"
    for vendor_path, entry in provenance.items():
        data = (XDF_ROOT / vendor_path).read_bytes()
        assert hashlib.sha256(data).hexdigest() == entry["sha256"], vendor_path


def test_vendored_xdfs_came_out_of_the_mirror_bytes_unchanged(manifest):
    provenance = load(XDF_ROOT / "PROVENANCE.json")
    mirrored = {e["filename"].lower(): REPO_ROOT / e["path"]
                for e in manifest["files"] if e["section"] == "xdf"}
    checked = 0
    for vendor_path, entry in provenance.items():
        zip_path = mirrored.get(str(entry.get("origin_zip", "")).lower())
        if zip_path is None:
            continue
        with zipfile.ZipFile(zip_path) as zf:
            member = next(m for m in zf.namelist()
                          if m.lower().endswith(".xdf")
                          and "__macosx" not in m.lower())
            assert zf.read(member) == (XDF_ROOT / vendor_path).read_bytes(), \
                vendor_path
        checked += 1
    assert checked, "no vendored file could be traced back to the mirror"


def test_ies2_evidence_snapshot_matches_upstream_hashes():
    sums = IES2_ROOT / "SHA256SUMS"
    assert (IES2_ROOT / "LICENSE.txt").is_file()
    assert (IES2_ROOT / "PROVENANCE.md").is_file()
    assert sums.is_file()
    checked = 0
    for line in sums.read_text(encoding="utf-8").splitlines():
        expected, relative = line.split("  ", 1)
        path = IES2_ROOT / relative.removeprefix("./")
        assert path.is_file(), relative
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, relative
        checked += 1
    assert checked >= 10


def test_every_bundled_xdf_still_parses():
    files = load_bundled_xdfs()
    assert len(files) >= 88
    assert all(isinstance(f, XdfFile) for f in files)
    assert sum(len(f.tables) for f in files) >= 3587


def test_catalog_entries_are_consistent_with_what_is_vendored():
    catalog = load(XDF_ROOT / "catalog.json")
    provenance = load(XDF_ROOT / "PROVENANCE.json")
    for vendor_path in provenance:
        if vendor_path.startswith("unsorted/"):
            continue
        assert any(e["vendor_path"] == vendor_path for e in catalog), (
            f"{vendor_path} is vendored but absent from catalog.json"
        )


def test_a_malformed_hex_region_size_is_read_as_its_decimal_magnitude():
    """Three Honda definitions write a decimal size under a hex prefix.

    ``size="0x262144"`` is 262144 decimal bytes - 0x40000, a 256 KiB PGM-FI
    calibration - not 2,498,884.  Read literally the consequence ran backwards:
    a real 256 KiB MEL image reported ``definition_matches_size: False`` while a
    non-existent 2.5 MB file reported ``True``.  The files themselves stay
    byte-identical to the archive (PROVENANCE.json is the integrity contract),
    so the correction lives in the parser.
    """
    from guzzionboard import maps

    assert maps._size_int("0x262144") == 0x40000
    assert maps._size_int("0x65536") == 0x10000
    assert maps._size_int("0x8192") == 0x2000

    # A genuine hex size is never reinterpreted, including the powers of two
    # whose decimal reading would also be plausible.
    for literal in ("0x100000", "0x40000", "0x80000", "0xC0000", "0x1FFFF", "0x50000"):
        assert maps._size_int(literal) == int(literal, 16), literal

    # ...and the four files carrying the mistake now parse to their real size.
    for vendor_path, expected in (
        ("honda/38770-MEL.xdf", 0x40000),
        ("honda/CBR1000RR_MEL_gob.xdf", 0x40000),
        ("honda/38770-KYK-D12.xdf", 0x10000),
        ("honda/CRF110F_KYK_D12_gob.xdf", 0x10000),
        ("honda/38770-MKE-DataSettings.xdf", 0x2000),
    ):
        assert XdfFile.from_file(XDF_ROOT / vendor_path).region_size == expected, vendor_path


def test_the_region_size_correction_touches_only_the_files_that_need_it():
    """The correction must be surgical, not a reinterpretation of the library."""
    from guzzionboard import maps

    corrected = []
    for path in XDF_ROOT.rglob("*.xdf"):
        raw = re.search(r'<REGION[^>]*size="([^"]+)"', path.read_text(errors="replace"))
        if raw and maps._size_int(raw.group(1)) != maps._int(raw.group(1)):
            corrected.append(path.name)
    assert sorted(corrected) == sorted([
        "38770-MEL.xdf", "CBR1000RR_MEL_gob.xdf", "38770-KYK-D12.xdf",
        "CRF110F_KYK_D12_gob.xdf", "38770-MKE-DataSettings.xdf",
    ])
