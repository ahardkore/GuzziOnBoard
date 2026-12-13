"""Triumph Keihin definition - pins every claim the module makes.

The definition is a pure function of (bytes) -> dataclasses, so these tests
need no fixture beyond one real image. The expected numbers were measured
from the format, not chosen to fit the implementation; each one would fail if
the corresponding claim were wrong.
"""
from pathlib import Path

import pytest

from guzzionboard.xdfs.triumph.triumph_keihin import NOT_CLAIMED, read_image

IMAGE = Path(__file__).parent.parent / "guzzionboard/xdfs/triumph/20207Map.hex"


@pytest.fixture(scope="module")
def image():
    return read_image(IMAGE.read_bytes(), IMAGE.name)


def test_container_and_axes(image):
    assert image.size == 254923
    assert image.tps_axis == 0x55565
    assert image.rpm_axis == 0x5558D
    # 20 TPS positions ending exactly at 1000 is what locates the axis at all;
    # IMap.cs:1121 divides the axis by its own last element.
    assert len(image.throttle) == 20
    assert image.throttle[0] == 0 and image.throttle[-1] == 1000
    assert image.throttle == sorted(image.throttle)
    assert len(image.rpm) == 32
    assert image.rpm[-1] == 14000


def test_fuel_table(image):
    f1 = image.tables["F1"]
    assert f1.offset == 0x555CD
    assert f1.value_range == (219, 6101)
    # A fuel table is monotone in rpm by construction; this is the property
    # that proved big-endian over little-endian (BE 32/32 vs LE 0-1/32).
    assert f1.monotone_rows() == 32
    assert len(f1.grid) == 32 and len(f1.grid[0]) == 20
    assert f1.grid[0][:5] == [324, 474, 634, 814, 960]


def test_fuel_is_stored_three_times(image):
    """The format keeps three copies, 0x500 apart, byte-identical."""
    base = image.tables["F1"]
    for name, delta in (("F1.1", 0x500), ("F1.2", 0xA00)):
        copy = image.tables[name]
        assert copy.offset == base.offset + delta
        assert copy.grid == base.grid
        assert copy.verified


def test_ignition_tables(image):
    """Ignition is NOT monotone in rpm, so it gets a different test: it must
    peak in the midrange and then retard at full throttle while holding
    advance at closed throttle. A misaligned table cannot fake that."""
    for name in ("I1", "I2", "I3", "I4"):
        ig = image.tables[name]
        assert ig.verified, name
        rowmax = [max(r) for r in ig.grid]
        peak = rowmax.index(max(rowmax))
        assert 20 <= peak <= 30, f"{name} peak row {peak}"
        retards = ig.grid[-1][-1] < 0.85 * rowmax[peak]
        holds = ig.grid[-1][0] >= 0.9 * rowmax[peak]
        assert retards and holds, f"{name} shape"


def test_ignition_offsets_are_relative_to_throttle(image):
    """I1 sits at throttle + 0x32A8; the four are 0x500 apart. Expressing this
    from the throttle axis rather than an absolute address is what makes it
    survive across images that differ by up to 97 bytes."""
    assert image.tables["I1"].offset == image.tps_axis + 0x32A8
    for k, name in enumerate(("I1", "I2", "I3", "I4")):
        assert image.tables[name].offset == image.tps_axis + 0x32A8 + k * 0x500


def test_grid_is_rpm_major(image):
    """Row stride is MPOS (20), not FREV (32). Getting this backwards makes
    every row look non-monotone - the failure mode that caught the bug."""
    f1 = image.tables["F1"]
    assert len(f1.grid) == 32       # rpm
    assert len(f1.grid[0]) == 20    # tps


def test_wrong_container_is_refused():
    with pytest.raises(ValueError, match="magic"):
        read_image(b"\x00" * 512)


@pytest.mark.parametrize("header,ident,reason", [
    (109, 0x0203688F, "109"),
    (97, 0x02561954, "20256Map"),
])
def test_unsupported_layout_is_refused(header, ident, reason):
    """Change only header metadata, preserving the otherwise valid tables."""
    from guzzionboard.xdfs.triumph.triumph_keihin import decrypt

    plain = bytearray(decrypt(IMAGE.read_bytes()))
    plain[0] = header
    plain[20:24] = ident.to_bytes(4, "big")
    key = int.from_bytes(bytes(plain[0:4]), "little") | 0x80808080
    out = bytearray(plain[:4])
    prev = 0
    for i in range(4, len(plain)):
        k = (key >> (((i - 4) % 4) * 8)) & 0xFF
        out.append(plain[i] ^ prev ^ k)
        prev = out[i]
    with pytest.raises(ValueError, match=reason):
        read_image(bytes(out))


def test_not_claimed_is_shipped():
    """The gaps ship inside the module on purpose: a definition that hides its
    own unknowns invites the next reader to fill them in wrongly."""
    assert "ignition degree scale" in NOT_CLAIMED
    assert "Air/Fuel" in NOT_CLAIMED
    assert "20256Map (typT=66)" in NOT_CLAIMED
    assert "31168Map" in NOT_CLAIMED


@pytest.mark.parametrize('size', [0, 3, 23, 254000])
def test_truncated_input_is_refused(size):
    with pytest.raises(ValueError):
        read_image(IMAGE.read_bytes()[:size])
