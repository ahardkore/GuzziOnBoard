"""The Aprilia 7SM definition builds and verifies, without editing the file.

The vendored RSV4/Tuono 6404 definition names 32 real maps and declares no
``<XDFCHECKSUM>``, so the tuning builder refused every checksum provider for it
even though the shipped verifier reproduced the image's stored words exactly.
The geometry is supplied by an authored overlay instead, because the vendored
file is pinned to its upstream mirror and must stay byte-identical.

The regression these tests exist for is the window shape: the 7SM sum covers
``0x6000..0x7FFF`` *and* ``0x18000..0xAFFFF`` and skips ``0x8000..0x17FFF``, so
one contiguous ``0x6000..0xAFFFF`` declaration would certify a gap the algorithm
never reads.
"""

from __future__ import annotations

import json
import pathlib

import pytest

from guzzionboard import maps
from guzzionboard.ecu_image_checksums import (
    IAW7SM_SUM_RANGES,
    verify_marelli_7sm,
)

HERE = pathlib.Path(__file__).resolve().parent
XDFS = HERE.parent / "guzzionboard" / "xdfs"
DECLARED = XDFS / "aprilia" / "7SM_RSV4_6404XXxx_V0.15.xdf"
CHECKSUM_REGIONS_PATH = maps.CHECKSUM_REGIONS_PATH


def test_the_vendored_file_is_untouched_and_still_declares_nothing():
    """The overlay must not have been achieved by editing the file."""
    text = DECLARED.read_bytes().decode("ISO-8859-1")
    assert "XDFCHECKSUM" not in text


def test_the_definition_loads_with_two_measured_windows():
    definition = maps.XdfFile.from_file(DECLARED)
    assert definition.checksums == ["marelli_7sm"]
    windows = [(r["data_start"], r["data_end"]) for r in definition.measured_checksum_regions]
    assert windows == [(0x6000, 0x7FFF), (0x18000, 0xAFFFF)]
    assert all(r["store_address"] == 0x8FF9A for r in definition.measured_checksum_regions)
    # The definition itself still carries all its maps.
    assert len(definition.tables) == 32


def test_the_declared_windows_are_the_two_the_sum_actually_covers():
    """Pins the reason the windows are split rather than drawn as one span."""
    assert [(a, b) for a, b in IAW7SM_SUM_RANGES] == [
        (0x6000, 0x7FFF),
        (0x18000, 0xAFFFF),
    ]
    definition = maps.XdfFile.from_file(DECLARED)
    declared = [(r["data_start"], r["data_end"]) for r in definition.measured_checksum_regions]
    assert declared == list(IAW7SM_SUM_RANGES)


def test_a_byte_in_the_gap_does_not_change_the_sum():
    """The claim behind the split, measured rather than asserted.

    If a change at ``0x8000..0x17FFF`` moved the sum, the single-span
    declaration would have been defensible. It does not.
    """
    img = bytes(0xB0000)
    base = verify_marelli_7sm(img)
    gap = bytearray(img)
    gap[0x10000] ^= 0xFF              # inside the skipped gap
    in_range = bytearray(img)
    in_range[0x6000] ^= 0xFF          # inside the first window

    assert verify_marelli_7sm(bytes(gap))["computed"] == base["computed"]
    assert verify_marelli_7sm(bytes(in_range))["computed"] != base["computed"]


def test_a_neighbour_definition_still_refuses_a_provider():
    """The overlay grants one file, not the whole directory."""
    others = [
        p for p in XDFS.rglob("*.xdf")
        if p.name != DECLARED.name and not maps.XdfFile.from_file(p).checksums
    ]
    sample = others[0]
    definition = maps.XdfFile.from_file(sample)
    assert definition.measured_checksum_regions == []


def test_the_overlay_never_overrides_a_definition_that_already_declares_one():
    declared = [p for p in XDFS.rglob("*.xdf") if "XDFCHECKSUM" in
                p.read_bytes().decode("ISO-8859-1")]
    assert declared, "the library must ship at least one self-declared checksum"
    before = maps.XdfFile.from_file(declared[0]).checksums
    assert maps.apply_checksum_regions(
        maps.XdfFile.from_file(declared[0]), declared[0]) == []
    assert maps.XdfFile.from_file(declared[0]).checksums == before


def test_the_overlay_file_is_valid_and_every_entry_states_its_evidence():
    payload = json.loads(CHECKSUM_REGIONS_PATH.read_text(encoding="utf-8"))
    assert payload["schema"] == "guzzionboard.checksum-regions/v1"
    for entry in payload["regions"]:
        assert entry["vendor_path"] and entry["family"]
        assert entry["regions"], entry["vendor_path"]
        evidence = entry["evidence"]
        assert len(evidence["image_sha256"]) == 64
        assert evidence["image"]
        for region in entry["regions"]:
            assert region["store_address"] and region["data_start"]


@pytest.mark.parametrize(
    "payload",
    [
        "{not json",
        '{"regions": "not a list"}',
        '{"regions": [{"vendor_path": ""}]}',
        '{"schema": "guzzionboard.checksum-regions/v1"}',
        "[]",
        "",
    ],
    ids=["truncated-json", "regions-not-a-list", "empty-vendor-path",
         "no-regions", "wrong-root", "empty-file"],
)
def test_a_broken_overlay_degrades_to_nothing_measured(payload, tmp_path, monkeypatch):
    """A damaged overlay must not stop definitions from loading.

    The overlay is an *addition*. If it is truncated, malformed, or the wrong
    shape, the correct outcome is exactly the state before it existed: the
    definition parses, and no region is claimed. Loading a 32-table definition
    must never depend on a side file being well formed.
    """
    broken = tmp_path / "checksum_regions.json"
    broken.write_text(payload, encoding="utf-8")
    monkeypatch.setattr(maps, "CHECKSUM_REGIONS_PATH", broken)

    definition = maps.XdfFile.from_file(DECLARED)
    assert definition.checksum_regions == []
    assert definition.measured_checksum_regions == []
    assert len(definition.tables) == 32


def test_a_malformed_region_entry_is_skipped_not_coerced_to_zero(tmp_path, monkeypatch):
    """A region that omits an address must not be read as address zero.

    ``_int(None)`` returns 0, so an entry like ``{}`` would otherwise declare a
    real-looking region at ``0x0`` and claim a checksum at the start of the
    image. Only the fully-stated entry beside it should survive.
    """
    overlay = tmp_path / "checksum_regions.json"
    overlay.write_text(json.dumps({
        "regions": [{
            "vendor_path": "aprilia/7SM_RSV4_6404XXxx_V0.15.xdf",
            "family": "marelli_7sm",
            "title": "marelli_7sm",
            "regions": [
                {},
                {"data_start": "zz", "store_address": 1},
                "not a mapping",
                {"data_start": 0x6000, "data_end": 0x7FFF, "store_address": 0x8FF9A,
                 "store_size_bits": 8, "calculation_method": 1},
            ],
        }]
    }), encoding="utf-8")
    monkeypatch.setattr(maps, "CHECKSUM_REGIONS_PATH", overlay)

    definition = maps.XdfFile.from_file(DECLARED)
    windows = [(r["data_start"], r["data_end"]) for r in definition.checksum_regions]
    assert windows == [(0x6000, 0x7FFF)]
    assert 0 not in [start for start, _ in windows]


def test_the_build_path_accepts_the_provider_the_refusal_used_to_block():
    from guzzionboard.tune_readiness import provider_for_checksums

    definition = maps.XdfFile.from_file(DECLARED)
    provider = provider_for_checksums(["marelli_7sm"])
    assert provider.supports(definition.checksums) is True
