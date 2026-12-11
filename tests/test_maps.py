"""XDF parsing: a GuzziDiag definition file turned into named tables.

The fixture below mirrors a real TunerPro v5 XDF (format 1.60): the
structure was read from a production GM file, and the GuzziDiag files
published for the IAW families use the same generator. What is exercised:

* header, categories, defaults (endianness / signedness)
* constants with MATH scaling, signed 16-bit little-endian
* 2D tables with static LABEL axes, 8-bit cells
* 3D tables with embedded axes, signed 16-bit big-endian, padded strides
* per-cell address-linked equations -> reported unsupported, never guessed
* BASEOFFSET add and subtract modes
* region vs. device addressing (the 5AM flash read starts at 0x4000)
* named diffs between two images
* the MATH evaluator safety net
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from guzzionboard.firmware import FirmwareImage
from guzzionboard.maps import (
    BUNDLED_XDF_DIR,
    KNOWN_FORMAT_VERSIONS,
    XDF_DIR,
    XdfError,
    XdfFile,
    available_xdfs,
    eval_math,
    load_bundled_xdfs,
    load_xdfs,
)

DEVICE_SIZE = 0x50000          # the 5AM full image including bootloader
REGION_SIZE = 0x4C000          # what a flash read returns
XDF_TITLE = "5AM GuzziDiag One Lambda"


def build_xdf(
    *,
    lsbfirst: int = 0,
    signed: int = 0,
    base_offset: str = 'offset="0" subtract="0"',
    engine_table: bool = True,
) -> str:
    """A realistic XDF: one constant, one 2D and two 3D tables."""
    engine = ""
    if engine_table:
        engine = """
  <XDFTABLE uniqueid="0x2" flags="0x30">
    <title>Ignition advance</title>
    <description>Main spark table, degrees BTDC</description>
    <CATEGORYMEM index="0" category="1" />
    <XDFAXIS id="x" uniqueid="0x0">
      <EMBEDDEDDATA mmedaddress="0x8300" mmedelementsizebits="16" mmedmajorstridebits="0" mmedminorstridebits="0" />
      <units>RPM</units>
      <indexcount>3</indexcount>
      <decimalpl>0</decimalpl>
      <outputtype>2</outputtype>
      <MATH equation="X*100"><VAR id="X" /></MATH>
    </XDFAXIS>
    <XDFAXIS id="y" uniqueid="0x0">
      <EMBEDDEDDATA mmedelementsizebits="8" mmedmajorstridebits="-32" mmedminorstridebits="0" />
      <units>TPS</units>
      <indexcount>2</indexcount>
      <outputtype>2</outputtype>
      <LABEL index="0" value="closed" />
      <LABEL index="1" value="open" />
      <MATH equation="X"><VAR id="X" /></MATH>
    </XDFAXIS>
    <XDFAXIS id="z" uniqueid="0x0">
      <EMBEDDEDDATA mmedtypeflags="0x01" mmedaddress="0x8200" mmedelementsizebits="16" mmedrowcount="2" mmedcolcount="3" mmedmajorstridebits="64" mmedminorstridebits="0" />
      <units>Degrees</units>
      <decimalpl>1</decimalpl>
      <outputtype>1</outputtype>
      <MATH equation="X/45.5"><VAR id="X" /></MATH>
    </XDFAXIS>
  </XDFTABLE>"""
    return f"""<?xml version="1.0" encoding="ISO-8859-1"?>
<!-- Written 2026 by TunerPro test suite -->
<XDFFORMAT version="1.60">
  <XDFHEADER>
    <flags>0x1</flags>
    <fileversion>V1.41</fileversion>
    <deftitle>5AM GuzziDiag One Lambda</deftitle>
    <description>Test definitions for the IAW 5AM</description>
    <BASEOFFSET {base_offset} />
    <DEFAULTS datasizeinbits="16" sigdigits="2" outputtype="1" signed="{signed}" lsbfirst="{lsbfirst}" float="0" />
    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x50000" regionflags="0x0" name="Binary File" desc="Binary File" />
    <CATEGORY index="0x0" name="Fuel" />
    <CATEGORY index="0x1" name="Ignition" />
    <CATEGORY index="0xA" name="Speedo" />
  </XDFHEADER>
  <XDFCONSTANT uniqueid="0x1" flags="0xC">
    <title>Rev limiter</title>
    <description>Cut-off RPM</description>
    <CATEGORYMEM index="0" category="0" />
    <EMBEDDEDDATA mmedtypeflags="0x01" mmedaddress="0x8000" mmedelementsizebits="16" mmedmajorstridebits="0" mmedminorstridebits="0" />
    <units>RPM</units>
    <decimalpl>0</decimalpl>
    <outputtype>1</outputtype>
    <rangehigh>14000</rangehigh>
    <rangelow>0</rangelow>
    <MATH equation="X*25"><VAR id="X" /></MATH>
  </XDFCONSTANT>
  <XDFTABLE uniqueid="0x4" flags="0x30">
    <title>Speedo correction</title>
    <CATEGORYMEM index="0" category="10" />
    <XDFAXIS id="x" uniqueid="0x0">
      <EMBEDDEDDATA mmedelementsizebits="8" mmedmajorstridebits="-32" mmedminorstridebits="0" />
      <indexcount>1</indexcount>
      <outputtype>2</outputtype>
      <MATH equation="X"><VAR id="X" /></MATH>
    </XDFAXIS>
    <XDFAXIS id="y" uniqueid="0x0">
      <EMBEDDEDDATA mmedelementsizebits="8" mmedmajorstridebits="-32" mmedminorstridebits="0" />
      <indexcount>2</indexcount>
      <outputtype>2</outputtype>
      <MATH equation="X"><VAR id="X" /></MATH>
    </XDFAXIS>
    <XDFAXIS id="z" uniqueid="0x0">
      <EMBEDDEDDATA mmedaddress="0x8400" mmedelementsizebits="8" mmedrowcount="2" mmedmajorstridebits="0" mmedminorstridebits="0" />
      <units>Percent</units>
      <decimalpl>0</decimalpl>
      <outputtype>1</outputtype>
      <MATH equation="X"><VAR id="X" /></MATH>
    </XDFAXIS>
  </XDFTABLE>
  <XDFTABLE uniqueid="0x6" flags="0x30">
    <title>Lambda target</title>
    <CATEGORYMEM index="0" category="0" />
    <XDFAXIS id="x" uniqueid="0x0">
      <EMBEDDEDDATA mmedelementsizebits="8" mmedmajorstridebits="-32" mmedminorstridebits="0" />
      <units>RPM</units>
      <indexcount>2</indexcount>
      <outputtype>2</outputtype>
      <LABEL index="0" value="1500" />
      <LABEL index="1" value="4500" />
      <MATH equation="X"><VAR id="X" /></MATH>
    </XDFAXIS>
    <XDFAXIS id="y" uniqueid="0x0">
      <EMBEDDEDDATA mmedelementsizebits="8" mmedmajorstridebits="-32" mmedminorstridebits="0" />
      <indexcount>1</indexcount>
      <MATH equation="X"><VAR id="X" /></MATH>
    </XDFAXIS>
    <XDFAXIS id="z" uniqueid="0x0">
      <EMBEDDEDDATA mmedaddress="0x4F000" mmedelementsizebits="8" mmedrowcount="1" mmedmajorstridebits="0" mmedminorstridebits="0" />
      <units>Lambda</units>
      <decimalpl>3</decimalpl>
      <outputtype>1</outputtype>
      <MATH equation="X/255"><VAR id="X" /></MATH>
    </XDFAXIS>
  </XDFTABLE>{engine}
</XDFFORMAT>
"""


@pytest.fixture
def xdf() -> XdfFile:
    return XdfFile.from_string(build_xdf())


@pytest.fixture
def device_image() -> bytearray:
    """A full-device image with known bytes at every table location."""
    img = bytearray(DEVICE_SIZE)
    img[0x8000:0x8002] = (340).to_bytes(2, "big", signed=True)      # 340*25
    img[0x8200:0x8202] = (-455).to_bytes(2, "big", signed=True)    # row 0 col 0
    img[0x8202:0x8204] = (455).to_bytes(2, "big", signed=True)     # row 0 col 1
    img[0x8204:0x8206] = (910).to_bytes(2, "big", signed=True)     # row 0 col 2
    img[0x8208:0x820A] = (1820).to_bytes(2, "big", signed=True)    # row 1 col 0 (stride!)
    img[0x8400:0x8402] = bytes([30, 34])                           # speedo 2D
    img[0x8300:0x8306] = b"".join(
        v.to_bytes(2, "big") for v in (8, 16, 24)
    )                                                              # rpm axis *100
    img[0x4F000:0x4F002] = bytes([128, 200])                       # lambda 1D
    return img


# -- parsing --------------------------------------------------------------


def test_parses_header_categories_and_defaults(xdf: XdfFile):
    assert xdf.title == "5AM GuzziDiag One Lambda"
    assert xdf.version == "V1.41"
    assert xdf.region_size == DEVICE_SIZE
    assert xdf.base_offset == 0 and not xdf.base_subtract
    assert not xdf.little_endian          # lsbfirst=0 -> big-endian
    assert not xdf.signed_default
    assert xdf.categories == {0x0: "Fuel", 0x1: "Ignition", 0xA: "Speedo"}
    assert len(xdf.tables) == 3 and len(xdf.constants) == 1
    assert not xdf.unsupported


def test_categories_resolve_via_decimal_categorymem(xdf: XdfFile):
    spark = next(t for t in xdf.tables if "Ignition" in t.title)
    speedo = next(t for t in xdf.tables if "Speedo" in t.title)
    const = xdf.constants[0]
    assert spark.category == "Ignition"
    assert speedo.category == "Speedo"    # CATEGORYMEM category="10" == index 0xA
    assert const.category == "Fuel"


def test_rejects_files_that_are_not_xdfs():
    with pytest.raises(XdfError):
        XdfFile.from_string("<html><body>nope</body></html>")
    with pytest.raises(XdfError):
        XdfFile.from_string("<XDFFORMAT></XDFFORMAT>")   # no header, no items


def test_missing_items_make_the_file_useless(tmp_path):
    path = tmp_path / "empty.xdf"
    path.write_text(
        "<XDFFORMAT><XDFHEADER><deftitle>x</deftitle></XDFHEADER></XDFFORMAT>",
        encoding="utf-8",
    )
    with pytest.raises(XdfError, match="no readable tables"):
        XdfFile.from_file(path)


# -- constants -------------------------------------------------------------


def test_constant_with_math_and_signed_little_endian(xdf: XdfFile,
                                                     device_image: bytearray):
    device_image[0x8000:0x8002] = (340).to_bytes(2, "little", signed=True)
    xdf.constants[0].embedded.little_endian = True  # item flag 0x03
    entry = xdf.render(bytes(device_image))["constants"][0]
    assert entry["title"] == "Rev limiter"
    assert entry["raw"] == 340
    assert entry["value"] == 8500        # 340 * 25
    assert entry["units"] == "RPM"
    assert entry["address"] == "0x8000"


def test_signed_values_respect_mmedtypeflags_not_defaults():
    # DEFAULTS signed=0 but the constant carries mmedtypeflags 0x01
    xdf = XdfFile.from_string(build_xdf(signed=0))
    const = xdf.constants[0]
    assert const.embedded.signed
    raw = (-2).to_bytes(2, "big", signed=True)
    assert const.raw(raw + b"\x00" * 8, 0, little_endian=False) == -2


# -- tables ----------------------------------------------------------------


def test_3d_table_embedded_axis_signed_be_with_strides(xdf: XdfFile,
                                                       device_image: bytearray):
    table = next(t for t in xdf.tables if t.title == "Ignition advance")
    assert table.embedded.rows == 2 and table.embedded.cols == 3
    assert table.embedded.major_stride_bits == 64
    assert table.embedded.span_bits == (1 * 64) + (2 * 16) + 16  # 112 bits

    render = xdf.render(bytes(device_image))
    entry = render["tables"][0]
    # order: tables are parsed in file order; find it by title
    entry = next(t for t in render["tables"] if t["title"] == "Ignition advance")
    assert entry["x"] == ["800", "1600", "2400"]     # 8,16,24 * 100
    assert entry["y"] == ["closed", "open"]
    assert entry["values"] == [
        [-10.0, 10.0, 20.0],        # -455, 455, 910 over 45.5
        [40.0, 0.0, 0.0],           # 1820/45.5 = 40; rest of row reads zeros
    ]
    assert entry["units"] == "Degrees"
    assert entry["rows"] == 2 and entry["cols"] == 3
    assert render["address_base"] == 0


def test_2d_table_static_labels_8bit(xdf: XdfFile, device_image: bytearray):
    render = xdf.render(bytes(device_image))
    entry = next(t for t in render["tables"] if t["title"] == "Speedo correction")
    assert entry["x"] == ["0"]              # no labels, no data: plain indexes
    assert entry["y"] == ["0", "1"]
    assert entry["values"] == [[30], [34]]


def test_rowcount_is_reconciled_with_the_y_axis():
    xdf = XdfFile.from_string(build_xdf().replace('mmedrowcount="2"', 'mmedrowcount="9"'))
    table = next(t for t in xdf.tables if t.title == "Ignition advance")
    assert table.embedded.rows == 2          # indexcount wins


def test_missing_colcount_comes_from_the_x_axis():
    xdf = XdfFile.from_string(
        build_xdf().replace('mmedrowcount="2" mmedcolcount="3"', 'mmedrowcount="2"')
    )
    table = next(t for t in xdf.tables if t.title == "Ignition advance")
    assert table.embedded.cols == 3


def test_per_cell_math_is_reported_unsupported_never_guessed():
    # a table with per-cell address-linked VARs
    xdf = XdfFile.from_string(build_xdf(engine_table=False).replace(
        "</XDFFORMAT>",
        """  <XDFTABLE uniqueid="0x5" flags="0x30">
    <title>Segment info</title>
    <XDFAXIS id="x" uniqueid="0x0"><indexcount>1</indexcount>
      <MATH equation="X"><VAR id="X" /></MATH></XDFAXIS>
    <XDFAXIS id="y" uniqueid="0x0"><indexcount>2</indexcount>
      <MATH equation="X"><VAR id="X" /></MATH></XDFAXIS>
    <XDFAXIS id="z">
      <EMBEDDEDDATA mmedaddress="0x504" mmedelementsizebits="16" mmedrowcount="2" mmedmajorstridebits="0" mmedminorstridebits="0" />
      <MATH row="1" col="1" equation="X"><VAR id="X" type="address" address="0x504" sizeinbits="32" /></MATH>
    </XDFAXIS>
  </XDFTABLE>
</XDFFORMAT>"""))
    assert not [t for t in xdf.tables if t.title == "Segment info"]
    assert xdf.unsupported[0]["title"] == "Segment info"
    assert "not supported" in xdf.unsupported[0]["reason"]
    # everything else still parses (Speedo + Lambda)
    assert sorted(t.title for t in xdf.tables) == \
        ["Lambda target", "Speedo correction"]


# -- linked legends ---------------------------------------------------------
#
# TunerPro writes ``<embedinfo type="3" linkobjid="0x7FDD" />`` on an axis
# that has no data of its own: its labels are another item's values. In this
# library that item is always a *legend* table holding the breakpoints, and
# resolving it is what turns a row header from "13" into "82" (°C).


def legend_definition(*, link: str = "0x4ce6", legend_rows: int = 4) -> str:
    """A legend table plus a table whose y axis is its four-row legend."""
    legend_labels = "".join(
        f'\n      <LABEL index="{i}" value="{i + 1}" />' for i in range(legend_rows)
    )
    return f"""
  <XDFTABLE uniqueid="0x4CE6" flags="0x30">
    <title>Legend EngineTemp</title>
    <XDFAXIS id="x" uniqueid="0x0">
      <EMBEDDEDDATA mmedelementsizebits="16" mmedmajorstridebits="-32" mmedminorstridebits="0" />
      <indexcount>1</indexcount>
      <LABEL index="0" value="0" />
      <MATH equation="X"><VAR id="X" /></MATH>
    </XDFAXIS>
    <XDFAXIS id="y" uniqueid="0x0">
      <EMBEDDEDDATA mmedelementsizebits="16" mmedmajorstridebits="-32" mmedminorstridebits="0" />
      <indexcount>{legend_rows}</indexcount>{legend_labels}
      <MATH equation="X"><VAR id="X" /></MATH>
    </XDFAXIS>
    <XDFAXIS id="z" uniqueid="0x0">
      <EMBEDDEDDATA mmedaddress="0x8600" mmedelementsizebits="16" mmedrowcount="{legend_rows}" mmedmajorstridebits="0" mmedminorstridebits="0" />
      <decimalpl>1</decimalpl>
      <MATH equation="X-40"><VAR id="X" /></MATH>
    </XDFAXIS>
  </XDFTABLE>
  <XDFTABLE uniqueid="0x2F84" flags="0x30">
    <title>Ignition engine temperature correction</title>
    <XDFAXIS id="x" uniqueid="0x0">
      <EMBEDDEDDATA mmedelementsizebits="16" mmedmajorstridebits="-32" mmedminorstridebits="0" />
      <indexcount>1</indexcount>
      <LABEL index="0" value="0" />
      <MATH equation="X"><VAR id="X" /></MATH>
    </XDFAXIS>
    <XDFAXIS id="y" uniqueid="0x0">
      <EMBEDDEDDATA mmedelementsizebits="16" mmedmajorstridebits="-32" mmedminorstridebits="0" />
      <units>&#176;C</units>
      <indexcount>4</indexcount>
      <embedinfo type="3" linkobjid="{link}" />
      <MATH equation="X"><VAR id="X" /></MATH>
    </XDFAXIS>
    <XDFAXIS id="z" uniqueid="0x0">
      <EMBEDDEDDATA mmedaddress="0x8700" mmedelementsizebits="16" mmedrowcount="4" mmedmajorstridebits="0" mmedminorstridebits="0" />
      <decimalpl>1</decimalpl>
      <MATH equation="X/10"><VAR id="X" /></MATH>
    </XDFAXIS>
  </XDFTABLE>
"""


def linked_render_tables(**kwargs) -> tuple[XdfFile, bytearray, dict]:
    """The fixture plus known legend and table data, and its render payload."""
    xdf = XdfFile.from_string(
        build_xdf().replace("</XDFFORMAT>", legend_definition(**kwargs) + "</XDFFORMAT>")
    )
    legend = next(t for t in xdf.tables if t.uniqueid == "0x4CE6")
    table = next(t for t in xdf.tables if t.uniqueid == "0x2F84")
    image = bytearray(DEVICE_SIZE)
    for index, raw in enumerate((40, 60, 80, 100)[:legend.embedded.count]):
        legend.embedded.write_one(
            image, xdf.file_offset(legend.embedded.address), index, raw,
            little_endian=xdf.little_endian,
        )
    for index, raw in enumerate((100, 200, 300, 400)):
        table.embedded.write_one(
            image, xdf.file_offset(table.embedded.address), index, raw,
            little_endian=xdf.little_endian,
        )
    render = xdf.render(bytes(image))
    entry = next(t for t in render["tables"] if t["title"] == table.title)
    return xdf, image, entry


def test_a_linked_axis_takes_its_labels_from_the_legend_it_names():
    _, _, table = linked_render_tables()
    # 40, 60, 80, 100 through the legend's own "X-40", not 0..3
    assert table["y"] == ["0", "20", "40", "60"]
    assert table["y_units"] == "°C"
    assert table["axes"]["y"]["legend"] == {
        "id": "0x4CE6", "title": "Legend EngineTemp",
        "count": 4, "applied": 4, "reason": "",
    }
    # it is still a definition, not image data: nothing to edit or write
    assert table["axes"]["y"]["editable"] is False
    assert table["axes"]["y"]["address"] == ""
    assert table["axes"]["y"]["raw_values"] == []
    # and the cell values keep coming from the z data
    assert table["values"] == [[10.0], [20.0], [30.0], [40.0]]


def test_a_dangling_link_falls_back_to_indexes_and_says_so():
    _, _, table = linked_render_tables(link="0x9999")
    assert table["y"] == ["0", "1", "2", "3"]
    assert table["axes"]["y"]["legend"] == {
        "id": "0x9999", "title": "", "count": 0, "applied": 0,
        "reason": "no table in this definition has id 0x9999",
    }


def test_a_legend_shorter_than_its_axis_labels_the_part_it_defines():
    _, _, table = linked_render_tables(legend_rows=2)
    assert table["y"] == ["0", "20", "2", "3"]      # the tail keeps indexes
    legend = table["axes"]["y"]["legend"]
    assert legend["count"] == 2 and legend["applied"] == 2
    assert legend["reason"] == (
        "Legend EngineTemp defines 2 labels for a 4-entry axis"
    )


def test_an_axis_with_its_own_data_keeps_its_own_labels():
    # the definition also names a legend, but this axis stores its breakpoints
    # itself - those are what the map actually reads and edits
    xdf = XdfFile.from_string(build_xdf().replace(
        "</XDFFORMAT>",
        legend_definition().replace(
            '<EMBEDDEDDATA mmedelementsizebits="16" mmedmajorstridebits="-32" '
            'mmedminorstridebits="0" />\n      <units>&#176;C</units>',
            '<EMBEDDEDDATA mmedaddress="0x8800" mmedelementsizebits="16" '
            'mmedmajorstridebits="0" mmedminorstridebits="0" />\n'
            '      <units>&#176;C</units>',
        ) + "</XDFFORMAT>",
    ))
    image = bytearray(DEVICE_SIZE)
    image[0x8800:0x8808] = b"".join(
        value.to_bytes(2, "big") for value in (7, 8, 9, 10)
    )
    render = xdf.render(bytes(image))
    table = next(t for t in render["tables"]
                 if t["title"] == "Ignition engine temperature correction")
    assert table["y"] == ["7", "8", "9", "10"]
    # The legend is still named in the payload, with applied == 0: the reader
    # can see that the definition also offers one, and that it was not used.
    legend = table["axes"]["y"]["legend"]
    assert legend["applied"] == 0
    assert "keeps its own breakpoints at 0x8800" in legend["reason"]


def test_diff_names_rows_with_the_linked_legend():
    xdf, image, _ = linked_render_tables()
    modified = bytearray(image)
    modified[0x8702:0x8704] = (250).to_bytes(2, "big")     # row 1 -> 25.0
    diff = xdf.diff(bytes(image), bytes(modified))
    table = next(t for t in diff["tables"]
                 if t["title"] == "Ignition engine temperature correction")
    assert table["cells"][0]["row"] == 1
    assert table["cells"][0]["y"] == "20"                  # not "1"


def test_the_bundled_5am_definitions_resolve_their_engine_temp_legend():
    """The file the bug report names: `linkobjid="0x7FDD"` on the °C rows."""
    xdf = XdfFile.from_file(
        BUNDLED_XDF_DIR / "aprilia" / "5AM_Aprilia_GP850_V1.00.xdf"
    )
    legend = next(t for t in xdf.tables if t.uniqueid.upper() == "0X7FDD")
    assert legend.title == "4C E 68 Legend EngineTemp"
    image = bytearray(DEVICE_SIZE)
    raws = (40, 60, 80, 100, 120, 140, 160, 180,
            200, 220, 240, 250, 260, 270, 280, 290)
    for index, raw in enumerate(raws):
        legend.embedded.write_one(
            image, xdf.file_offset(legend.embedded.address), index, raw,
            little_endian=xdf.little_endian,
        )
    render = xdf.render(bytes(image))
    table = next(t for t in render["tables"]
                 if t["title"] == "49 4 A0 Ignition Engine Temp correction Idle_1")
    assert table["y"] == [str(raw - 40) for raw in raws]
    assert table["axes"]["y"]["legend"] == {
        "id": "0x7FDD", "title": "4C E 68 Legend EngineTemp",
        "count": 16, "applied": 16, "reason": "",
    }


def test_a_legend_that_is_shorter_than_the_axis_is_reported_not_padded():
    """7SM RSV4 1037 links a nine-value legend to 24-row tables. Only the nine
    labels it defines are used; inventing fifteen more would mislabel rows."""
    xdf = XdfFile.from_file(
        BUNDLED_XDF_DIR / "aprilia" / "7SM_RSV4_1037AH01_V1.03.xdf"
    )
    render = xdf.render(bytes(xdf.data_end() + 16))
    table = next(t for t in render["tables"] if t["title"] == "90 A AA Fuel Main Left 1")
    legend = table["axes"]["y"]["legend"]
    assert legend["id"] == "0x2056" and legend["count"] == 9
    assert legend["applied"] == 9 and table["rows"] == 24
    assert legend["reason"] == (
        "92 F DE RPM 9B Legend defines 9 labels for a 24-entry axis"
    )
    assert table["y"][9:] == [str(index) for index in range(9, 24)]


# -- addressing ------------------------------------------------------------


def test_baseoffset_add_mode():
    xdf = XdfFile.from_string(build_xdf(base_offset='offset="0x100" subtract="0"'))
    assert xdf.file_offset(0x8000) == 0x8100
    assert xdf.data_end() > 0x8400 + 0x100


def test_baseoffset_subtract_mode():
    xdf = XdfFile.from_string(build_xdf(base_offset='offset="0x400000" subtract="1"'))
    assert xdf.file_offset(0x408000) == 0x8000


#: Bundled definitions that declare their offset in the older text form, with
#: the shift each one states and the region size it declares. The GuzziDiag
#: 16M/P7/P8 dumps are region reads of a larger device address space: the 16M
#: 32 KiB file puts its Fuel Map at XDF address 0xF161 and declares
#: ``<baseoffset>-32768</baseoffset>`` for a ``size="0x8000"`` region, so the
#: bytes it names start at image offset 0x7161.
LEGACY_OFFSET_XDFS = (
    ("moto_guzzi/16M_GuzziDiag_32k_V1.23.xdf", -0x8000),
    ("moto_guzzi/P7_GuzziDiag_16k_V1.26.xdf", -0xC000),
    ("moto_guzzi/P8_GuzziDiag_32k_V1.30.xdf", -0x8000),
)


def test_legacy_baseoffset_text_form_is_applied():
    """``<baseoffset>-32768</baseoffset>`` is an offset, not decoration."""
    xdf = XdfFile.from_file(
        BUNDLED_XDF_DIR / "moto_guzzi/16M_GuzziDiag_32k_V1.23.xdf"
    )
    assert (xdf.base_offset, xdf.base_subtract) == (-0x8000, False)
    # 0xF161 is the Fuel Map address the definition itself gives.
    assert xdf.file_offset(0xF161) == 0x7161


@pytest.mark.parametrize(("relative", "shift"), LEGACY_OFFSET_XDFS)
def test_legacy_baseoffset_keeps_the_bundled_addresses_inside_their_region(
        relative: str, shift: int):
    """Every item must land inside the ``<REGION size>`` the file declares."""
    xdf = XdfFile.from_file(BUNDLED_XDF_DIR / relative)
    assert xdf.base_offset == shift
    assert xdf.region_size is not None

    faults = [
        finding for finding in xdf.validate_definition()["findings"]
        if finding["level"] == "fatal"
        and finding["check"] in ("region-bounds", "address")
    ]
    assert faults == []

    # A region-sized image needs no shift on top of the declared offset.
    assert xdf.render(bytes(xdf.region_size))["address_base"] == 0


def test_a_legacy_offset_definition_reads_the_bytes_it_declares():
    """The 16M definition's Fuel Map starts where the file says it does."""
    xdf = XdfFile.from_file(
        BUNDLED_XDF_DIR / "moto_guzzi/16M_GuzziDiag_32k_V1.23.xdf"
    )
    image = bytearray(xdf.region_size)
    image[0x7161] = 0xAB          # 0xF161 - the file's own baseoffset

    render = xdf.render(bytes(image), address_base=0)
    fuel_map = next(t for t in render["tables"] if t["title"] == "Fuel Map")
    assert fuel_map["raw_values"][0][0] == 0xAB


#: The older text form as the vendored files actually write it.
LEGACY_OFFSET_RE = re.compile(
    rb"<baseoffset>\s*(-?(?:0[xX])?[0-9A-Fa-f]+)\s*</baseoffset>"
)


def test_every_declared_legacy_offset_reaches_the_parser():
    """Drift guard over the whole vendored library.

    A definition whose offset the parser drops looks fine and reads the wrong
    bytes, so compare what each file declares with what the parser kept,
    without asking the parser what the declaration was.
    """
    checked = 0
    for xdf in load_bundled_xdfs():
        declared = LEGACY_OFFSET_RE.findall(Path(xdf.path).read_bytes())
        if not declared:
            continue
        assert xdf.base_offset == int(declared[0], 0), xdf.path
        checked += 1
    assert checked >= 40, "the vendored library lost its text-form declarations"


def test_an_equation_failure_does_not_blame_the_address_base():
    """Address advice belongs to address faults, not to a definition's math.

    The 16M definition scales its Rev Limit as ``15000000 / X``; on a zero
    image that equation has no value, and the reason must say so instead of
    suggesting a different address base.
    """
    xdf = XdfFile.from_file(
        BUNDLED_XDF_DIR / "moto_guzzi/16M_GuzziDiag_32k_V1.23.xdf"
    )
    render = xdf.render(bytes(xdf.region_size))
    reason = next(e["reason"] for e in render["errors"] if e["title"] == "Rev Limit")
    assert "15000000 / X" in reason and "division by zero" in reason
    assert "address_base" not in reason


def test_an_out_of_image_read_still_reports_the_address_base():
    xdf = XdfFile.from_file(
        BUNDLED_XDF_DIR / "moto_guzzi/16M_GuzziDiag_32k_V1.23.xdf"
    )
    reason = xdf.render(bytes(0x100))["errors"][0]["reason"]
    assert "falls outside the image" in reason
    assert "outside this 256-byte image" in reason
    assert "address_base=0x4000" in reason


def test_region_dump_gets_base_0x4000(xdf: XdfFile, device_image: bytearray):
    full = xdf.render(bytes(device_image))
    region = bytes(device_image)[0x4000:]
    assert len(region) == REGION_SIZE

    render = xdf.render(region)
    assert render["address_base"] == 0x4000
    by_title = {t["title"]: t for t in render["tables"]}
    full_by_title = {t["title"]: t for t in full["tables"]}
    assert by_title["Ignition advance"]["values"] == \
        full_by_title["Ignition advance"]["values"]
    assert by_title["Lambda target"]["values"] == \
        full_by_title["Lambda target"]["values"]
    assert by_title["Lambda target"]["values"] == [[round(128 / 255, 3), round(200 / 255, 3)]]
    assert render["constants"][0]["value"] == 8500


def test_full_device_dump_gets_base_0(xdf: XdfFile, device_image: bytearray):
    assert xdf.render(bytes(device_image))["address_base"] == 0


def test_items_outside_the_image_are_reported_not_swallowed(
        xdf: XdfFile, device_image: bytearray):
    # force the wrong base: everything lands 0x4000 too low, tables escape
    # the far end of a region-size image
    render = xdf.render(bytes(device_image)[0x4000:], address_base=0)
    assert [e["title"] for e in render["errors"]] == ["Lambda target"]
    assert "outside" in render["errors"][0]["reason"]
    # the low-flash tables still rendered; only the escaped one is missing
    assert sorted(t["title"] for t in render["tables"]) == \
        ["Ignition advance", "Speedo correction"]


# -- item identity ---------------------------------------------------------


#: The CBR1000RR 2012 US definition gives eight different tables the same
#: declared ``uniqueid``; the addresses below are the ones the file declares.
SHARED_ID = "0x3268"
SHARED_ID_TABLES = (
    ("Cyl1", "TPS vs RPM / Injector Balance", 0x3A6A2),
    ("Cyl2", "TPS vs RPM / Injector Balance", 0x3AE0E),
    ("Cyl3", "TPS vs RPM / Injector Balance", 0x3B57A),
    ("Cyl4", "TPS vs RPM / Injector Balance", 0x3BCE6),
    ("Cyl1", "TPS vs RPM / MAP vs RPM", 0x3C452),
    ("Cyl2", "TPS vs RPM / MAP vs RPM", 0x3CBBE),
    ("Cyl3", "TPS vs RPM / MAP vs RPM", 0x3D32A),
    ("Cyl4", "TPS vs RPM / MAP vs RPM", 0x3DA96),
)


@pytest.fixture(scope="module")
def honda_cbr() -> XdfFile:
    return XdfFile.from_file(
        BUNDLED_XDF_DIR / "honda/CBR1000RR_2012_US.xdf"
    )


def test_a_shared_declared_id_still_addresses_every_table(honda_cbr: XdfFile):
    """Eight tables declare ``0x3268``; each has to stay identifiable."""
    shared = [t for t in honda_cbr.tables if t.uniqueid == SHARED_ID]
    assert [(t.title, t.category, t.embedded.address) for t in shared] == \
        list(SHARED_ID_TABLES)

    ids = [t.item_id for t in honda_cbr.tables]
    assert len(set(ids)) == len(ids), "table ids must be unique within a file"
    for title, _category, address in SHARED_ID_TABLES:
        assert f"{SHARED_ID}@0x{address:X}" in ids

    rendered = honda_cbr.render(bytes(0x40000))
    assert len({table["id"] for table in rendered["tables"]}) == len(rendered["tables"])


def test_a_disambiguated_id_edits_the_table_it_names(honda_cbr: XdfFile):
    """The suffix is the address, so the edit must land on those bytes."""
    image = bytes(0x40000)
    _output, manifest = honda_cbr.apply_changes(
        image,
        [{"kind": "table", "id": "0x3268@0x3AE0E", "row": 0, "col": 0,
          "value": 7, "expected_raw": 0}],
    )
    assert manifest[0]["title"] == "Cyl2"
    assert manifest[0]["image_offset"] == "0x3AE0E"
    assert manifest[0]["after_raw"] == 7


def test_a_shared_id_names_its_candidates_instead_of_failing_obscurely(
        honda_cbr: XdfFile):
    with pytest.raises(XdfError) as caught:
        honda_cbr.apply_changes(
            bytes(0x40000),
            [{"kind": "table", "id": SHARED_ID, "row": 0, "col": 0,
              "value": 1, "expected_raw": 0}],
        )
    message = str(caught.value)
    assert "declared id of 8 tables" in message
    assert "0x3268@0x3AE0E" in message


# -- items the parser cannot read ------------------------------------------

#: Two ways to be unaddressable, plus the two other reasons an item is dropped.
#: A file whose every item is unreadable is rejected outright, so one readable
#: constant keeps this interesting.
UNREADABLE_ITEMS_XDF = """<?xml version="1.0"?>
<XDFFORMAT version="1.80">
 <XDFHEADER><flags>0x1</flags><baseoffset>0</baseoffset>
  <DEFAULTS lsbfirst="0" signed="0" float="0"/></XDFHEADER>
 <XDFCONSTANT uniqueid="0x0F"><title>Readable</title>
  <EMBEDDEDDATA mmedaddress="0x100" mmedelementsizebits="8"
   mmedmajorstridebits="0" mmedminorstridebits="0"/>
  <datatype>0</datatype><MATH equation="X"/></XDFCONSTANT>
 <XDFCONSTANT uniqueid="0x10"><title>No element</title><datatype>0</datatype>
  <MATH equation="X"/></XDFCONSTANT>
 <XDFCONSTANT uniqueid="0x11"><title>No address</title>
  <EMBEDDEDDATA mmedelementsizebits="8" mmedmajorstridebits="0" mmedminorstridebits="0"/>
  <datatype>0</datatype><MATH equation="X"/></XDFCONSTANT>
 <XDFTABLE uniqueid="0x12"><title>No z axis</title>
  <XDFAXIS id="x"><indexcount>2</indexcount><MATH equation="X"/></XDFAXIS>
  <XDFAXIS id="y"><indexcount>2</indexcount><MATH equation="X"/></XDFAXIS>
 </XDFTABLE>
 <XDFTABLE uniqueid="0x13"><title>Spreadsheet equation</title>
  <XDFAXIS id="x"><indexcount>2</indexcount><MATH equation="X"/></XDFAXIS>
  <XDFAXIS id="y"><indexcount>1</indexcount><MATH equation="X"/></XDFAXIS>
  <XDFAXIS id="z"><EMBEDDEDDATA mmedaddress="0x200" mmedelementsizebits="16"
    mmedrowcount="1" mmedcolcount="2" mmedmajorstridebits="0" mmedminorstridebits="0"/>
   <MATH equation="if(X&lt;-0.5;(y-257)/514;X)"><VAR id="X"/><VAR id="y"/></MATH></XDFAXIS>
 </XDFTABLE>
</XDFFORMAT>"""


# -- the declared XDF format ------------------------------------------------


def test_a_definition_records_the_format_it_was_written_to():
    """The format, not the author's <fileversion>, decides how the address
    shift is written - and the two numbers are easy to confuse."""
    old = XdfFile.from_file(BUNDLED_XDF_DIR / "moto_guzzi/P8_GuzziDiag_32k_V1.30.xdf")
    assert old.format_version == "1.50"
    assert old.version == "1.30"
    finding = next(finding for finding in old.validate_definition()["findings"]
                   if finding["check"] == "format-version")
    assert finding["level"] == "ok"
    assert "older text form" in finding["detail"]

    new = XdfFile.from_file(BUNDLED_XDF_DIR / "moto_guzzi/15M_GuzziDiag_V2.32.xdf")
    assert (new.format_version, new.version) == ("1.60", "2.32")
    finding = next(finding for finding in new.validate_definition()["findings"]
                   if finding["check"] == "format-version")
    assert finding["level"] == "ok"
    assert "attribute form" in finding["detail"]


def test_a_format_version_outside_the_evidenced_set_is_reported():
    """A definition from a newer TunerPro is not refused: it is parsed with the
    rules we can justify, and the audit says which rules those were."""
    unknown = XdfFile.from_string(build_xdf().replace('version="1.60"', 'version="1.90"'))
    assert unknown.format_version == "1.90"
    finding = next(finding for finding in unknown.validate_definition()["findings"]
                   if finding["check"] == "format-version")
    assert finding["level"] == "warn"
    assert "declares XDF format 1.90" in finding["detail"]
    assert "ignores fields a newer format adds" in finding["detail"]

    missing = XdfFile.from_string(build_xdf().replace(' version="1.60"', ''))
    assert missing.format_version == ""
    finding = next(finding for finding in missing.validate_definition()["findings"]
                   if finding["check"] == "format-version")
    assert finding["level"] == "warn"
    assert "declares no <XDFFORMAT version>" in finding["detail"]


def test_the_format_version_and_the_address_shift_dialect_agree_everywhere():
    """Measured over the library: 1.40 and 1.50 declare the shift as text,
    1.60/1.70/1.80 as attributes. The claim the audit makes is checked here
    against the XML itself."""
    versions = set()
    for path in sorted(BUNDLED_XDF_DIR.rglob("*.xdf")):
        root = ET.parse(path).getroot()
        header = root.find("XDFHEADER")
        text_form = header.find("baseoffset") is not None
        attribute_form = header.find("BASEOFFSET") is not None
        assert text_form != attribute_form, path.name
        version = root.get("version")
        versions.add(version)
        assert KNOWN_FORMAT_VERSIONS[version] == (
            "text" if text_form else "attribute"), path.name
        assert XdfFile.from_file(path).format_version == version
    assert versions == set(KNOWN_FORMAT_VERSIONS)


# -- TunerPro semantics the definitions rely on ----------------------------


#: `<DEFAULTS datasizeinbits>` is the element width an item inherits when its
#: own <EMBEDDEDDATA> omits mmedelementsizebits (RomRaider's XDF conversion
#: layer, jtownson/xdfbinext and TracqiTechnology/MxT all read it that way).
SIZE_DEFAULT_XDF = """<?xml version="1.0"?>
<XDFFORMAT version="1.80">
 <XDFHEADER><flags>0x1</flags><baseoffset>0</baseoffset>
  <DEFAULTS datasizeinbits="16" lsbfirst="0" signed="0" float="0"/></XDFHEADER>
 <XDFCONSTANT uniqueid="0x1"><title>Inherits the file width</title>
  <EMBEDDEDDATA mmedaddress="0x100" mmedmajorstridebits="0" mmedminorstridebits="0"/>
  <datatype>0</datatype><MATH equation="X"/></XDFCONSTANT>
 <XDFCONSTANT uniqueid="0x2"><title>Says otherwise</title>
  <EMBEDDEDDATA mmedaddress="0x102" mmedelementsizebits="8"
   mmedmajorstridebits="0" mmedminorstridebits="0"/>
  <datatype>0</datatype><MATH equation="X"/></XDFCONSTANT>
</XDFFORMAT>"""


def test_an_element_width_defaults_to_the_files_declared_size():
    xdf = XdfFile.from_string(SIZE_DEFAULT_XDF)
    assert xdf.default_size_bits == 16
    assert [(constant.title, constant.embedded.size_bits)
            for constant in xdf.constants] == [
        ("Inherits the file width", 16), ("Says otherwise", 8)]
    image = bytearray(0x104)
    image[0x100:0x102] = (258).to_bytes(2, "big")
    image[0x102] = 7
    rendered = {constant["title"]: constant for constant in xdf.render(image)["constants"]}
    # A 16-bit element read as 8 bits would have answered 1 (0x01) here.
    assert rendered["Inherits the file width"]["value"] == 258
    assert rendered["Inherits the file width"]["size_bits"] == 16
    assert rendered["Says otherwise"]["value"] == 7


def _legend_table(rendered: dict, title: str) -> dict:
    return next(table for table in rendered["tables"] if table["title"] == title)


def test_an_axis_with_its_own_breakpoints_reports_the_legend_it_ignores():
    """15M_GuzziDiag_V2.32 links a legend from axes that also carry their own
    breakpoints. The axis data is what the map stores, so it wins - but the
    definition's other answer is no longer silently dropped."""
    xdf = XdfFile.from_file(BUNDLED_XDF_DIR / "moto_guzzi/15M_GuzziDiag_V2.32.xdf")
    rendered = xdf.render(bytes((i * 7 + 13) % 256 for i in range(0x40000)))
    table = _legend_table(rendered, "Ignition map B4C7")
    legend = table["axes"]["x"]["legend"]
    assert legend["applied"] == 0
    assert legend["id"] == "0xB5E"
    assert legend["title"] == "Throttle map points ignition AF87"
    assert "keeps its own breakpoints at 0xAF87" in legend["reason"]
    assert "the legend's data sits at" not in legend["reason"]
    # The values are the axis' own, and still editable.
    assert table["axes"]["x"]["address"] == "0xAF87"
    assert table["axes"]["x"]["editable"] is True


def test_two_different_sources_for_one_axis_are_reported():
    xdf = XdfFile.from_file(BUNDLED_XDF_DIR / "moto_guzzi/15M_GuzziDiag_V2.32.xdf")
    rendered = xdf.render(bytes((i * 7 + 13) % 256 for i in range(0x40000)))
    legend = _legend_table(rendered, "Accel enrichment map B3C7")["axes"]["x"]["legend"]
    assert legend["applied"] == 0
    assert "the legend's data sits at 0xAFA7" in legend["reason"]

    findings = [finding for finding in xdf.validate_definition()["findings"]
                if finding["check"] == "axis-legend"]
    assert len(findings) == 7
    assert all(finding["level"] == "warn" for finding in findings)
    detail = findings[0]["detail"]
    assert "declares its own breakpoints at 0x" in detail
    assert "the app labels the axis from its own data" in detail


def test_a_legend_stored_at_the_axis_own_address_is_not_a_conflict():
    """106 bundled axes link a legend whose data is the axis' own bytes: there
    is nothing to report, and a file with no dual-source axis at all reports
    nothing either."""
    xdf = XdfFile.from_file(BUNDLED_XDF_DIR / "moto_guzzi/15M_GuzziDiag_V2.32.xdf")
    reported = {finding["item"] for finding in xdf.validate_definition()["findings"]
                if finding["check"] == "axis-legend"}
    assert "Ignition map B4C7" not in reported   # legend data is 0xAF87, the axis' own
    assert "Accel enrichment map B3C7" in reported
    clean = XdfFile.from_file(BUNDLED_XDF_DIR / "honda/CBR1000RR_2012_US.xdf")
    assert not [finding for finding in clean.validate_definition()["findings"]
                if finding["check"] == "axis-legend"]


def test_an_unreadable_item_says_which_declaration_is_missing():
    """"no embedded data" did not distinguish an absent element from one that
    simply declares no address - two different repairs."""
    xdf = XdfFile.from_string(UNREADABLE_ITEMS_XDF)
    reasons = {(item["kind"], item["title"]): item["reason"]
               for item in xdf.unsupported}
    assert reasons[("constant", "No element")] == (
        "No element: declares no <EMBEDDEDDATA>"
    )
    assert reasons[("constant", "No address")] == (
        "No address: <EMBEDDEDDATA> declares no address "
        "(the mmedaddress attribute is missing)"
    )
    assert reasons[("table", "No z axis")] == "No z axis: declares no z axis"
    assert reasons[("table", "Spreadsheet equation")] == (
        "Spreadsheet equation: unsupported equation "
        "'if(X<-0.5;(y-257)/514;X)' (it calls if(...); it uses 'y', "
        "which a cell does not provide)"
    )
    # One unreadable item does not sink the readable ones.
    assert [constant.title for constant in xdf.constants] == ["Readable"]


def test_the_definition_audit_reports_items_the_parser_dropped():
    xdf = XdfFile.from_string(UNREADABLE_ITEMS_XDF)
    findings = [finding for finding in xdf.validate_definition()["findings"]
                if finding["check"] == "unsupported-item"]
    assert [(finding["level"], finding["item"]) for finding in findings] == [
        ("warn", "No z axis"),
        ("warn", "Spreadsheet equation"),
        ("warn", "No element"),
        ("warn", "No address"),
    ]
    for finding in findings:
        assert "missing from the map list" in finding["detail"]
        assert "The rest of the definition is unaffected" in finding["detail"]
    clean = XdfFile.from_file(BUNDLED_XDF_DIR / "honda/CBR1000RR_2012_US.xdf")
    assert clean.unsupported == []
    assert not [finding for finding in clean.validate_definition()["findings"]
                if finding["check"] == "unsupported-item"]


def test_every_bundled_dropped_item_is_explained_by_its_own_declaration():
    """The library's 23 unreadable items are the files' own gaps: each is an
    ``<EMBEDDEDDATA>`` with no ``mmedaddress``, except one spreadsheet-style
    equation. Reading the XML is the oracle, not the parser's opinion."""
    unaddressed: list[tuple[str, str]] = []
    other: list[str] = []
    tags = {"table": "XDFTABLE", "constant": "XDFCONSTANT", "flag": "XDFFLAG"}
    for path in sorted(BUNDLED_XDF_DIR.rglob("*.xdf")):
        xdf = XdfFile.from_file(path)
        if not xdf.unsupported:
            continue
        root = ET.parse(path).getroot()
        for item in xdf.unsupported:
            node = next(
                candidate for candidate in root.findall(tags[item["kind"]])
                if (candidate.findtext("title") or "").strip() == item["title"]
            )
            if item["kind"] != "table" or "mmedaddress" in item["reason"]:
                element = node.find("EMBEDDEDDATA")
                if item["kind"] == "table":
                    element = next(
                        axis for axis in node.findall("XDFAXIS")
                        if axis.get("id") == "z"
                    ).find("EMBEDDEDDATA")
                assert element is not None, item["title"]
                assert element.get("mmedaddress") is None, item["title"]
                assert "declares no address" in item["reason"], item["title"]
                unaddressed.append((path.name, item["title"]))
            else:
                other.append(item["title"])
    assert len(unaddressed) == 23
    assert other == ["Spark Trim Engine Temperatur B5D7"]


def test_a_declared_checksum_region_is_carried_as_the_file_wrote_it():
    """CBR1000RR 2012 US is the only bundled definition that places its checksum."""
    xdf = XdfFile.from_file(BUNDLED_XDF_DIR / "honda/CBR1000RR_2012_US.xdf")
    assert xdf.checksum_regions == [{
        "title": "Honda Checksum",
        "plugin_id": "49524f4e-504f-4e59-524b-000000000000",
        "data_start": 0,
        "data_end": 0x3FFFF,
        "store_address": 0x3FFF8,
        "store_size_bits": 8,
        "calculation_method": 0,
    }]
    detail = next(
        finding["detail"] for finding in xdf.validate_definition()["findings"]
        if finding["check"] == "calibration-checksum"
    )
    assert "at 0x3FFF8 over 0x0..0x3FFFF" in detail
    # A name that matches is not evidence about where a provider writes.
    assert "does not prove a provider writes there" in detail


def test_a_checksum_title_without_a_region_is_not_dressed_up_as_a_location():
    xdf = XdfFile.from_file(BUNDLED_XDF_DIR / "honda/CBR1000RR_MEL_gob.xdf")
    assert xdf.checksums == ["Honda MEL checksum"]
    assert xdf.checksum_regions == []
    detail = next(
        finding["detail"] for finding in xdf.validate_definition()["findings"]
        if finding["check"] == "calibration-checksum"
    )
    assert "Honda MEL checksum" in detail
    assert "locates" not in detail


def test_a_shared_declared_id_is_a_warning_not_a_fatal(honda_cbr: XdfFile):
    findings = [f for f in honda_cbr.validate_definition()["findings"]
                if f["check"] == "unique-id"]
    assert len(findings) == 1
    finding = findings[0]
    assert finding["level"] == "warn"
    assert SHARED_ID in finding["detail"]
    assert "0x3268@0x3AE0E" in finding["detail"]


def test_render_accepts_firmware_images(xdf: XdfFile, device_image: bytearray):
    image = FirmwareImage(data=bytes(device_image), region="flash")
    render = xdf.render(image)
    assert render["image_size"] == DEVICE_SIZE
    assert render["constants"][0]["value"] == 8500


# -- diff ------------------------------------------------------------------


def test_diff_names_changed_cells_and_constants(xdf: XdfFile,
                                                device_image: bytearray):
    modified = bytearray(device_image)
    modified[0x8202:0x8204] = (910).to_bytes(2, "big", signed=True)   # 10 -> 20 deg
    modified[0x8401] = 58                                            # speedo 34 -> 58
    modified[0x8000:0x8002] = (360).to_bytes(2, "big", signed=True)     # 8500 -> 9000

    d = xdf.diff(bytes(device_image), bytes(modified))
    assert d["identical"] is False
    spark = next(t for t in d["tables"] if t["title"] == "Ignition advance")
    assert spark["changed_cells"] == 1
    cell = spark["cells"][0]
    assert cell == {
        "row": 0, "col": 1, "x": "1600", "y": "closed",
        "before": 10.0, "after": 20.0,
    }
    speedo = next(t for t in d["tables"] if t["title"] == "Speedo correction")
    assert speedo["changed_cells"] == 1
    assert d["constants"] == [
        {"title": "Rev limiter", "units": "RPM", "before": 8500, "after": 9000}
    ]


def test_diff_of_identical_images(xdf: XdfFile, device_image: bytearray):
    d = xdf.diff(bytes(device_image), bytes(device_image))
    assert d["identical"] is True
    assert d["tables"] == [] and d["constants"] == []


def test_diff_rejects_mismatched_sizes(xdf: XdfFile, device_image: bytearray):
    with pytest.raises(XdfError, match="differ in size"):
        xdf.diff(bytes(device_image), bytes(device_image)[:-1])


# -- math safety -------------------------------------------------------------


@pytest.mark.parametrize("equation", [
    "X + Y", "X**2", "__import__('os')", "X and X", "len(X)",
    "", "X;X", "lambda: X", "X.__class__",
])
def test_math_rejects_anything_beyond_plain_arithmetic(equation):
    with pytest.raises(XdfError):
        eval_math(equation, 100)


@pytest.mark.parametrize("equation,x,expected", [
    ("X", 5, 5.0),
    ("X*25", 340, 8500.0),
    ("X/45.5", 455, 10.0),
    ("(X-128)*0.05859372", 228, 5.859372),
    ("x * 2", 3, 6.0),            # lowercase variable
    ("X/4096", 8192, 2.0),
])
def test_math_handles_the_tunerpro_vocabulary(equation, x, expected):
    assert eval_math(equation, x) == pytest.approx(expected)


# -- loader ---------------------------------------------------------------


def test_load_xdfs_reads_the_directory_and_skips_broken_files(tmp_path,
                                                              monkeypatch):
    (tmp_path / "good1.xdf").write_text(build_xdf(), encoding="utf-8")
    (tmp_path / "good2.XDF").write_text(build_xdf(), encoding="utf-8")
    (tmp_path / "broken.xdf").write_text("<not-an-xdf/>", encoding="utf-8")
    (tmp_path / "readme.txt").write_text("ignore me", encoding="utf-8")

    loaded = load_xdfs(tmp_path)
    assert len(loaded) == 2
    assert all(isinstance(x, XdfFile) for x in loaded)
    # sorted order, uppercase suffix included
    assert Path(loaded[0].path).name in ("good1.xdf", "good2.XDF")

    assert load_xdfs(tmp_path / "does-not-exist") == []
    assert XDF_DIR.name == "xdfs"


def test_load_xdfs_recursive_walks_brand_subfolders(tmp_path):
    (tmp_path / "moto_guzzi").mkdir()
    (tmp_path / "ducati").mkdir()
    (tmp_path / "moto_guzzi" / "a.xdf").write_text(build_xdf(), encoding="utf-8")
    (tmp_path / "ducati" / "b.xdf").write_text(build_xdf(), encoding="utf-8")
    (tmp_path / "top.xdf").write_text(build_xdf(), encoding="utf-8")

    assert len(load_xdfs(tmp_path)) == 1        # flat glob only sees "top.xdf"
    assert len(load_xdfs(tmp_path, recursive=True)) == 3


def test_bundled_xdf_library_all_parse_and_are_discoverable():
    """Whatever ships under guzzionboard/xdfs/ must actually be valid XDFs -
    a quality gate for anything added via scripts/import_xdfs.py."""
    bundled = load_bundled_xdfs()
    assert BUNDLED_XDF_DIR.is_dir()
    on_disk = list(BUNDLED_XDF_DIR.rglob("*.xdf"))
    assert len(bundled) == len(on_disk), "a vendored file failed to parse"
    assert all(x.tables or x.constants for x in bundled)


def _with_title(xdf_text: str, title: str) -> str:
    return xdf_text.replace(f"<deftitle>{XDF_TITLE}</deftitle>",
                             f"<deftitle>{title}</deftitle>")


def test_available_xdfs_merges_bundled_and_user_override(tmp_path):
    user_only = tmp_path / "Only_In_User.xdf"
    user_only.write_text(_with_title(build_xdf(), "User Override Title"),
                          encoding="utf-8")

    merged = available_xdfs(tmp_path)
    titles = [x.title for x in merged]
    assert "User Override Title" in titles
    # bundled files are still present alongside the user addition
    assert len(merged) == len(load_bundled_xdfs()) + 1


def test_available_xdfs_user_file_overrides_the_same_filename(tmp_path):
    """Filenames, not titles, decide what overrides what.

    XDF titles collide - "15M Marelli" is on several unrelated files, and
    some have no title at all - so a title match must not make one
    definition disappear behind another.
    """
    bundled = load_bundled_xdfs()
    assert bundled, "need at least one bundled xdf for this test to mean anything"
    shadowed = Path(bundled[0].path).name

    shadowing = tmp_path / shadowed
    shadowing.write_text(_with_title(build_xdf(), "My Corrected Copy"), encoding="utf-8")

    merged = available_xdfs(tmp_path)
    matches = [x for x in merged if Path(x.path).name == shadowed]
    assert len(matches) == 1
    assert matches[0].title == "My Corrected Copy"
    assert len(merged) == len(bundled)


def test_a_colliding_title_does_not_hide_a_bundled_definition(tmp_path):
    bundled = load_bundled_xdfs()
    shadow_title = next(x.title for x in bundled if x.title)

    (tmp_path / "shadow.xdf").write_text(
        _with_title(build_xdf(), shadow_title), encoding="utf-8"
    )
    merged = available_xdfs(tmp_path)
    assert len(merged) == len(bundled) + 1
    assert len([x for x in merged if x.title == shadow_title]) >= 2


def test_describe_summarises_the_file(xdf: XdfFile):
    d = xdf.describe()
    assert d["tables"] == 3 and d["constants"] == 1
    assert d["unsupported"] == 0
    assert d["region_size"] == DEVICE_SIZE
    assert "Fuel" in d["categories"]


# -- HTTP API ---------------------------------------------------------------


class TestMapsApi:
    """The Api methods behind GET /api/maps and its two POST neighbours."""

    @pytest.fixture
    def api(self, tmp_path, monkeypatch, xdf):
        from guzzionboard import server
        from guzzionboard.workstation import Workstation

        xdf.path = str(tmp_path / "5am.xdf")     # pretend it came from the dir
        monkeypatch.setattr(server, "available_xdfs", lambda directory=None: [xdf])
        return server.Api(Workstation(session_dir=tmp_path / "sessions"))

    def test_lists_available_xdfs(self, api):
        status, payload = api.get_maps({})
        assert status == 200
        assert payload["directory"].endswith("xdfs")
        entry = next(x for x in payload["xdfs"] if x["title"] == XDF_TITLE)
        assert entry["tables"] == 3 and entry["constants"] == 1

    def test_render_by_title(self, api, tmp_path, device_image):
        image = tmp_path / "5am-flash-read.bin"
        image.write_bytes(bytes(device_image))
        status, payload = api.post_maps_render(
            {"path": str(image), "xdf": XDF_TITLE}
        )
        assert status == 200
        assert payload["address_base"] == 0
        assert len(payload["tables"]) == 3
        assert payload["constants"][0]["value"] == 8500
        assert payload["image"]["path"] == str(image)

    def test_render_by_xdf_path(self, api, tmp_path, device_image):
        xdf_file = tmp_path / "custom.xdf"
        xdf_file.write_text(build_xdf(), encoding="utf-8")
        image = tmp_path / "a.bin"
        image.write_bytes(bytes(device_image))
        status, payload = api.post_maps_render(
            {"path": str(image), "xdf": str(xdf_file)}
        )
        assert status == 200
        assert payload["tables"]

    def test_render_region_read_auto_base(self, api, tmp_path, device_image):
        image = tmp_path / "region.bin"
        image.write_bytes(bytes(device_image)[0x4000:])
        status, payload = api.post_maps_render(
            {"path": str(image), "xdf": XDF_TITLE}
        )
        assert status == 200
        assert payload["address_base"] == 0x4000

    def test_render_rejects_bad_requests(self, api, tmp_path):
        assert api.post_maps_render({})[0] == 400
        assert api.post_maps_render({"path": "/nope"})[0] == 400
        status, payload = api.post_maps_render({"path": "/nope", "xdf": XDF_TITLE})
        assert status == 400 and "error" in payload
        status, payload = api.post_maps_render(
            {"path": "/nope", "xdf": XDF_TITLE, "address_base": "wat"}
        )
        assert status == 400

    def test_diff_between_two_images(self, api, tmp_path, device_image):
        a, b = tmp_path / "a.bin", tmp_path / "b.bin"
        modified = bytearray(device_image)
        modified[0x8401] = 58
        a.write_bytes(bytes(device_image))
        b.write_bytes(bytes(modified))
        status, payload = api.post_maps_diff(
            {"path_a": str(a), "path_b": str(b), "xdf": XDF_TITLE}
        )
        assert status == 200
        assert payload["identical"] is False
        assert payload["tables"][0]["title"] == "Speedo correction"

    def test_diff_of_identical_images(self, api, tmp_path, device_image):
        a, b = tmp_path / "a.bin", tmp_path / "b.bin"
        a.write_bytes(bytes(device_image))
        b.write_bytes(bytes(device_image))
        status, payload = api.post_maps_diff(
            {"path_a": str(a), "path_b": str(b), "xdf": XDF_TITLE}
        )
        assert status == 200 and payload["identical"] is True

    def test_diff_rejects_missing_paths(self, api):
        assert api.post_maps_diff({"xdf": XDF_TITLE})[0] == 400
        assert api.post_maps_diff({"path_a": "/a"})[0] == 400
        assert api.post_maps_diff({"path_a": "/a", "path_b": "/b"})[0] == 400


class TestUnlockedXdfCapabilities:
    def test_xdf_flags_parse_render_compose_and_guard_bitmasks(self):
        xml = """<?xml version="1.0"?>
<XDFFORMAT version="1.70">
  <XDFHEADER>
    <deftitle>Flag Test</deftitle>
    <BASEOFFSET offset="0" subtract="0" />
    <DEFAULTS datasizeinbits="8" sigdigits="2" lsbfirst="0" float="0" />
    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x100" />
  </XDFHEADER>
  <XDFFLAG uniqueid="0x10">
    <title>Lambda Enable</title>
    <EMBEDDEDDATA mmedaddress="0x20" mmedelementsizebits="8" />
    <mask>0x01</mask>
  </XDFFLAG>
  <XDFFLAG uniqueid="0x11">
    <title>Immobiliser Enable</title>
    <EMBEDDEDDATA mmedaddress="0x20" mmedelementsizebits="8" />
    <mask>0x04</mask>
  </XDFFLAG>
  <XDFFLAG uniqueid="0x12">
    <title>Overlapping Bit</title>
    <EMBEDDEDDATA mmedaddress="0x20" mmedelementsizebits="8" />
    <mask>0x05</mask>
  </XDFFLAG>
</XDFFORMAT>"""
        xdf = XdfFile.from_string(xml)
        assert len(xdf.flags) == 3
        raw_img = bytearray(0x100)
        raw_img[0x20] = 0x81  # bit 7 + bit 0 set
        rendered = xdf.render(bytes(raw_img))
        assert rendered["flags"][0]["value"] is True
        assert rendered["flags"][1]["value"] is False

        # Non-overlapping flags in the same byte compose cleanly while preserving bit 7!
        updated, changes = xdf.apply_changes(bytes(raw_img), [
            {"kind": "flag", "id": "0x10", "expected_raw": 0x81, "value": False},
            {"kind": "flag", "id": "0x11", "expected_raw": 0x81, "value": True},
        ])
        assert updated[0x20] == 0x84
        assert [c["after"] for c in changes] == [False, True]
        diff = xdf.diff(bytes(raw_img), updated)
        assert len(diff["flags"]) == 2

        # Overlapping bitmasks in the same batch are rejected
        with pytest.raises(XdfError, match="overlapping byte/bit writes"):
            xdf.apply_changes(bytes(raw_img), [
                {"kind": "flag", "id": "0x10", "expected_raw": 0x81, "value": False},
                {"kind": "flag", "id": "0x12", "expected_raw": 0x81, "value": True},
            ])

        # Source-lock mismatch is rejected
        with pytest.raises(XdfError, match="expected raw"):
            xdf.apply_changes(bytes(raw_img), [
                {"kind": "flag", "id": "0x10", "expected_raw": 0x00, "value": False},
            ])

    def test_xdf_patches_apply_revert_and_enforce_basedata(self):
        xml = """<?xml version="1.0"?>
<XDFFORMAT version="1.70">
  <XDFHEADER>
    <deftitle>Patch Test</deftitle>
    <BASEOFFSET offset="0" subtract="0" />
    <DEFAULTS datasizeinbits="8" sigdigits="2" lsbfirst="0" float="0" />
    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x100" />
  </XDFHEADER>
  <XDFPATCH uniqueid="0x20">
    <title>Disable Exhaust Valve</title>
    <XDFPATCHENTRY name="hook" address="0x40" datasize="0x2" patchdata="EA00" basedata="1020" />
  </XDFPATCH>
  <XDFPATCH uniqueid="0x21">
    <title>One-Way Patch</title>
    <XDFPATCHENTRY name="jump" address="0x50" datasize="0x2" patchdata="NOP?" />
  </XDFPATCH>
</XDFFORMAT>"""
        # Valid hex for second patch
        xml = xml.replace("NOP?", "0009")
        xdf = XdfFile.from_string(xml)
        assert len(xdf.patches) == 2

        img = bytearray(0x100)
        img[0x40:0x42] = bytes.fromhex("1020")
        img[0x50:0x52] = bytes.fromhex("ABCD")
        rendered = xdf.render(bytes(img))
        assert rendered["patches"][0]["state"] == "unapplied"
        assert rendered["patches"][0]["has_basedata"] is True
        assert rendered["patches"][1]["has_basedata"] is False

        patched, applied = xdf.apply_changes(bytes(img), [
            {"kind": "patch", "id": "0x20", "expected_hex": ["1020"], "value": True},
        ])
        assert patched[0x40:0x42] == bytes.fromhex("EA00")
        assert applied[0]["after"] is True
        assert xdf.render(patched)["patches"][0]["state"] == "applied"
        assert len(xdf.diff(bytes(img), patched)["patches"]) == 1

        reverted, rev_applied = xdf.apply_changes(patched, [
            {"kind": "patch", "id": "0x20", "expected_hex": ["ea00"], "value": False},
        ])
        assert reverted[0x40:0x42] == bytes.fromhex("1020")
        assert rev_applied[0]["after"] is False

        # Base mismatch rejected unless allow_base_mismatch is True
        weird = bytearray(img)
        weird[0x40:0x42] = bytes.fromhex("FFFF")
        with pytest.raises(XdfError, match="do not match patch basedata"):
            xdf.apply_changes(bytes(weird), [
                {"kind": "patch", "id": "0x20", "expected_hex": ["ffff"], "value": True},
            ])
        forced, _ = xdf.apply_changes(bytes(weird), [
            {"kind": "patch", "id": "0x20", "expected_hex": ["ffff"], "value": True,
             "allow_base_mismatch": True},
        ])
        assert forced[0x40:0x42] == bytes.fromhex("EA00")

        # Patch without basedata cannot be reverted
        patched_one_way, _ = xdf.apply_changes(bytes(img), [
            {"kind": "patch", "id": "0x21", "expected_hex": ["abcd"], "value": True},
        ])
        with pytest.raises(XdfError, match="defines no basedata"):
            xdf.apply_changes(patched_one_way, [
                {"kind": "patch", "id": "0x21", "expected_hex": ["0009"], "value": False},
            ])

    def test_ieee754_float_tables_constants_and_axes_roundtrip(self):
        import struct
        xml = """<?xml version="1.0"?>
<XDFFORMAT version="1.70">
  <XDFHEADER>
    <deftitle>Float ECU</deftitle>
    <BASEOFFSET offset="0" subtract="0" />
    <DEFAULTS datasizeinbits="32" sigdigits="4" lsbfirst="1" float="1" />
    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x100" />
  </XDFHEADER>
  <XDFCONSTANT uniqueid="0x1">
    <title>Stoich Target</title>
    <EMBEDDEDDATA mmedtypeflags="0x10002" mmedaddress="0x10" mmedelementsizebits="32" />
    <MATH equation="X"><VAR id="X" /></MATH>
  </XDFCONSTANT>
  <XDFTABLE uniqueid="0x2">
    <title>VE Table</title>
    <XDFAXIS id="x">
      <indexcount>2</indexcount>
      <EMBEDDEDDATA mmedtypeflags="0x10002" mmedaddress="0x20" mmedelementsizebits="32" mmedcolcount="2" />
      <MATH equation="X"><VAR id="X" /></MATH>
    </XDFAXIS>
    <XDFAXIS id="y">
      <indexcount>1</indexcount>
      <LABEL index="0" value="100" />
    </XDFAXIS>
    <XDFAXIS id="z">
      <EMBEDDEDDATA mmedtypeflags="0x10002" mmedaddress="0x40" mmedelementsizebits="64" mmedrowcount="1" mmedcolcount="2" />
      <decimalpl>3</decimalpl>
      <MATH equation="X * 2.0"><VAR id="X" /></MATH>
    </XDFAXIS>
  </XDFTABLE>
</XDFFORMAT>"""
        xdf = XdfFile.from_string(xml)
        xdf.path = Path("5AM_Float_Test.xdf")
        img = bytearray(0x100)
        img[0x10:0x14] = struct.pack("<f", 14.7)
        img[0x20:0x28] = struct.pack("<2f", 1000.0, 2000.0)
        img[0x40:0x50] = struct.pack("<2d", 42.25, 45.5)

        report = xdf.validate_definition(bytes(img))
        assert report["ok"] is True

        rendered = xdf.render(bytes(img))
        const = rendered["constants"][0]
        assert const["is_float"] is True
        assert const["value"] == pytest.approx(14.7, rel=1e-5)
        table = rendered["tables"][0]
        assert table["is_float"] is True
        assert table["axes"]["x"]["is_float"] is True
        assert table["values"] == [[84.5, 91.0]]

        updated, applied = xdf.apply_changes(bytes(img), [
            {"kind": "constant", "id": "0x1", "expected_raw": const["raw"], "value": 13.2},
            {"kind": "axis", "id": "0x2", "axis": "x", "index": 1,
             "expected_raw": table["axes"]["x"]["raw_values"][1], "value": 2500.0},
            {"kind": "table", "id": "0x2", "row": 0, "col": 0,
             "expected_raw": table["raw_values"][0][0], "value": 90.0},
        ])
        assert len(applied) == 3
        after_render = xdf.render(updated)
        assert after_render["constants"][0]["value"] == pytest.approx(13.2, rel=1e-5)
        assert after_render["tables"][0]["axes"]["x"]["values"][1] == "2500"
        assert after_render["tables"][0]["values"][0][0] == pytest.approx(90.0, rel=1e-6)

    def test_hex_literals_bit_shifts_and_that_cross_table_chains(self):
        # 1. Bit-shift preservation on CBR1000RR-style X >> 4
        xml = """<?xml version="1.0"?>
<XDFFORMAT version="1.70">
  <XDFHEADER>
    <deftitle>Shift And Hex</deftitle>
    <BASEOFFSET offset="0" subtract="0" />
    <DEFAULTS datasizeinbits="16" sigdigits="2" lsbfirst="0" float="0" />
    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x100" />
  </XDFHEADER>
  <XDFCONSTANT uniqueid="0x1">
    <title>Hex Magic</title>
    <EMBEDDEDDATA mmedaddress="0x10" mmedelementsizebits="16" />
    <MATH equation="0x55AA - X"><VAR id="X" /></MATH>
  </XDFCONSTANT>
  <XDFCONSTANT uniqueid="0x2">
    <title>Top Speed Limit</title>
    <EMBEDDEDDATA mmedaddress="0x12" mmedelementsizebits="16" />
    <MATH equation="X &gt;&gt; 4"><VAR id="X" /></MATH>
  </XDFCONSTANT>
</XDFFORMAT>"""
        xdf = XdfFile.from_string(xml)
        img = bytearray(0x100)
        img[0x10:0x12] = (0x55AA).to_bytes(2, "big")
        img[0x12:0x14] = ((300 << 4) | 0x0A).to_bytes(2, "big")
        rendered = xdf.render(bytes(img))
        assert rendered["constants"][0]["value"] == 0
        assert rendered["constants"][1]["value"] == 300
        updated, _ = xdf.apply_changes(bytes(img), [
            {"kind": "constant", "id": "0x2", "expected_raw": (300 << 4) | 0x0A, "value": 299},
        ])
        # Low 4 bits (0x0A) preserved!
        assert int.from_bytes(updated[0x12:0x14], "big") == ((299 << 4) | 0x0A)

        # 2. Bundled 2-level THAT(...) chain in 15M_GuzziDiag_V2.32.xdf (0x612 -> 0x531 -> 0x40a3)
        guzzi_15m = XdfFile.from_file(BUNDLED_XDF_DIR / "moto_guzzi" / "15M_GuzziDiag_V2.32.xdf")
        base_tbl = next(t for t in guzzi_15m.tables if t.uniqueid.lower() == "0x612")
        mid_tbl = next(t for t in guzzi_15m.tables if t.uniqueid.lower() == "0x531")
        leaf_tbl = next(t for t in guzzi_15m.tables if t.uniqueid.lower() == "0x40a3")
        assert mid_tbl.that_refs and leaf_tbl.that_refs

        rom = bytearray(guzzi_15m.region_size)
        rom[guzzi_15m.file_offset(base_tbl.embedded.address)] = 100
        rom[guzzi_15m.file_offset(mid_tbl.embedded.address)] = 138   # 100 + (138 - 128) = 110
        rom[guzzi_15m.file_offset(leaf_tbl.embedded.address)] = 123
        r0 = guzzi_15m.render(bytes(rom), address_base=0)
        by_id = {t["id"].lower(): t for t in r0["tables"]}
        assert by_id["0x612"]["values"][0][0] == 100
        assert by_id["0x531"]["values"][0][0] == 110
        leaf_initial = by_id["0x40a3"]["values"][0][0]

        # Edit leaf BEFORE base in input list: topological ordering applies base -> mid -> leaf!
        target_leaf = round(leaf_initial + 30, 1)
        rom_after, _ = guzzi_15m.apply_changes(bytes(rom), [
            {"kind": "table", "id": leaf_tbl.item_id, "row": 0, "col": 0, "expected_raw": 123, "value": target_leaf},
            {"kind": "table", "id": mid_tbl.item_id, "row": 0, "col": 0, "expected_raw": 138, "value": 135},
            {"kind": "table", "id": base_tbl.item_id, "row": 0, "col": 0, "expected_raw": 100, "value": 120},
        ], address_base=0)
        r1 = {t["id"].lower(): t for t in guzzi_15m.render(rom_after, address_base=0)["tables"]}
        assert r1["0x612"]["values"][0][0] == 120
        assert r1["0x531"]["values"][0][0] == 135
        assert r1["0x40a3"]["values"][0][0] == pytest.approx(target_leaf, abs=0.2)

        # 3. Cycle guard quarantines cyclic THAT(...) tables into unsupported
        cyclic_xml = """<?xml version="1.0"?>
<XDFFORMAT version="1.70">
  <XDFHEADER><deftitle>Cycle</deftitle><REGION startaddress="0x0" size="0x40" /></XDFHEADER>
  <XDFCONSTANT uniqueid="0x9"><title>Valid</title>
    <EMBEDDEDDATA mmedaddress="0x2" mmedelementsizebits="8" />
    <MATH equation="X"><VAR id="X" /></MATH>
  </XDFCONSTANT>
  <XDFTABLE uniqueid="0x1"><title>A</title>
    <XDFAXIS id="x"><indexcount>1</indexcount></XDFAXIS>
    <XDFAXIS id="y"><indexcount>1</indexcount></XDFAXIS>
    <XDFAXIS id="z"><EMBEDDEDDATA mmedaddress="0x0" mmedelementsizebits="8" mmedrowcount="1" mmedcolcount="1" />
      <MATH equation="X + THAT(0x2;ROW();COL();TRUE)"><VAR id="X" /></MATH></XDFAXIS>
  </XDFTABLE>
  <XDFTABLE uniqueid="0x2"><title>B</title>
    <XDFAXIS id="x"><indexcount>1</indexcount></XDFAXIS>
    <XDFAXIS id="y"><indexcount>1</indexcount></XDFAXIS>
    <XDFAXIS id="z"><EMBEDDEDDATA mmedaddress="0x1" mmedelementsizebits="8" mmedrowcount="1" mmedcolcount="1" />
      <MATH equation="X + THAT(0x1;ROW();COL();TRUE)"><VAR id="X" /></MATH></XDFAXIS>
  </XDFTABLE>
</XDFFORMAT>"""
        cyclic_xdf = XdfFile.from_string(cyclic_xml)
        assert cyclic_xdf.tables == []
        assert len(cyclic_xdf.unsupported) == 2
        assert all("cyclic THAT" in u["reason"] for u in cyclic_xdf.unsupported)




# -- library index (the Tools bench table finder) ---------------------------

def test_library_index_describes_every_bundled_definition():
    from guzzionboard.maps import library_index, load_bundled_xdfs

    bundled = load_bundled_xdfs()
    rows = library_index()
    assert len(rows) == len(bundled) >= 121
    assert {row["filename"] for row in rows} == {Path(x.path).name for x in bundled}
    for row in rows:
        assert row["tables"], f"{row['filename']} exposes no tables"
        assert row["brand"], row["filename"]
        for table in row["tables"]:
            assert isinstance(table["title"], str) and table["title"]
            assert table["address"] is None or isinstance(table["address"], int)
            assert table["rows"] >= 1 and table["cols"] >= 1
            assert table["size_bits"] in (0, 1, 8, 16, 32, 64)


def test_library_index_is_sorted_by_brand_and_carries_no_cell_values():
    from guzzionboard.maps import library_index

    rows = library_index()
    order = [(row["brand_label"].lower(), row["label"].lower()) for row in rows]
    assert order == sorted(order)
    fields = set()
    for row in rows:
        for table in row["tables"]:
            fields.update(table)
    assert fields == {"title", "category", "units", "address", "rows", "cols",
                      "size_bits", "signed", "is_float", "equation"}


def test_library_payload_is_repository_relative_and_counted():
    from guzzionboard.maps import library_payload

    payload = library_payload()
    assert payload["directory"] == "guzzionboard/xdfs"
    assert payload["definitions"] == len(payload["xdfs"])
    assert payload["tables"] == sum(len(row["tables"]) for row in payload["xdfs"])
    for row in payload["xdfs"]:
        assert not Path(row["path"]).is_absolute(), row["path"]
        assert row["path"].startswith("guzzionboard/xdfs/")


def test_a_definition_that_labels_a_checksum_states_where_it_lives():
    """Titles are not regions, but they are not nothing either.

    The 7SM definitions title ordinary constants "checksum" and point at the
    records that way. Before this, the audit answered "declares no checksum"
    for a file that names three of them at stated addresses.
    """
    from guzzionboard.maps import load_bundled_xdfs

    by_name = {Path(item.path).name: item for item in load_bundled_xdfs()}
    declarations = by_name["7SM_MotoGuzzi_V85TT_7621XXxx_V1.07.xdf"].checksum_declarations()
    records = [item for item in declarations if not item["is_complement"]]
    assert [(item["address"], item["size_bits"]) for item in records] == [
        (0x8FF9A, 16), (0x8FF9E, 16), (0x8FFE2, 16),
    ]
    # Each record has a declared ones-complement two bytes later, and the pair
    # is found by address, not by how the author spelled the title.
    complements = {item["address"]: item["complement_of"] for item in declarations
                   if item["is_complement"]}
    assert complements == {
        0x8FF9C: "8F F 9A Complete BIN checksum",
        0x8FFA0: "8F F 9E Hardware Checksum",
        0x8FFE4: "8F F E2 Checksum (unkown device)",
    }


def test_a_definition_with_no_checksum_title_says_so():
    from guzzionboard.maps import load_bundled_xdfs

    by_name = {Path(item.path).name: item for item in load_bundled_xdfs()}
    assert by_name["15M_GuzziDiag_V2.32.xdf"].checksum_declarations() == []


def test_the_audit_names_the_labelled_checksum_instead_of_reporting_silence():
    from guzzionboard.maps import load_bundled_xdfs

    by_name = {Path(item.path).name: item for item in load_bundled_xdfs()}
    report = by_name["7SM_MotoGuzzi_V85TT_7621XXxx_V1.07.xdf"].validate_definition()
    text = " ".join(entry["detail"] for entry in report["findings"]
                    if entry["check"] == "calibration-checksum")
    assert "declares no calibration checksum region" in text
    for address in ("0x8FF9A", "0x8FF9E", "0x8FFE2"):
        assert address in text
    assert "no algorithm for them is known" in text
    # The old blanket sentence - no checksum at all, full stop - is gone.
    assert "declares no calibration checksum; this" not in text


def _minimal_xdf(title: str = "Table") -> str:
    """A one-table XDF, enough to prove a file parsed rather than just opened."""
    return (
        '<XDFFORMAT version="1.70"><XDFHEADER><flags>0x1</flags>'
        '<BASEOFFSET offset="0" subtract="0" /></XDFHEADER>'
        f'<XDFTABLE uniqueid="0x1" flags="0x0"><title>{title}</title>'
        '<XDFAXIS id="x" uniqueid="0x0">'
        '<EMBEDDEDDATA mmedaddress="0x100" mmedelementsizebits="8" '
        'mmedcolcount="2" mmedmajorstridebits="0" mmedminorstridebits="0" />'
        '<indexcount>2</indexcount><datatype>0</datatype><unittype>0</unittype>'
        '<MATH equation="X"><VAR id="X" /></MATH></XDFAXIS>'
        '<XDFAXIS id="y" uniqueid="0x0">'
        '<EMBEDDEDDATA mmedelementsizebits="8" mmedmajorstridebits="-32" '
        'mmedminorstridebits="0" /><indexcount>1</indexcount>'
        '<datatype>0</datatype><unittype>0</unittype>'
        '<MATH equation="X"><VAR id="X" /></MATH></XDFAXIS>'
        '<XDFAXIS id="z"><EMBEDDEDDATA mmedaddress="0x100" '
        'mmedelementsizebits="8" mmedrowcount="1" mmedcolcount="2" '
        'mmedmajorstridebits="0" /><decimalpl>2</decimalpl>'
        '<MATH equation="X"><VAR id="X" /></MATH></XDFAXIS></XDFTABLE></XDFFORMAT>'
    )


def test_a_definition_saved_with_a_byte_order_mark_still_parses(tmp_path):
    """A Windows editor saving an XDF as UTF-8-with-BOM used to make it unreadable.

    ``from_file`` decodes ISO-8859-1, which turned the three BOM bytes into
    ``Ã¯Â»Â¿`` in front of ``<XDFFORMAT>`` - a hard XML failure at line 1,
    column 1.  Nothing bundled has a BOM, so the library never noticed; the
    first third-party definition saved by an editor would have been refused with
    "not valid XDF/XML" and no clue why.  UTF-16 is the same story one step
    further along, and both are what a generator emits.
    """
    from guzzionboard import maps

    body = _minimal_xdf()
    for label, raw in (
        ("no BOM (unchanged path)", body.encode("utf-8")),
        ("UTF-8 BOM", b"\xef\xbb\xbf" + body.encode("utf-8")),
        ("UTF-16 LE", body.encode("utf-16")),
        ("UTF-16 BE", body.encode("utf-16-be")),
    ):
        path = tmp_path / "d.xdf"
        path.write_bytes(raw if label != "UTF-16 BE" else b"\xfe\xff" + raw)
        parsed = maps.XdfFile.from_file(path)
        assert len(parsed.tables) == 1, label
        assert parsed.tables[0].title == "Table", label

    # A latin-1 file whose body merely contains 0xFF must not be reinterpreted
    # as UTF-16 just because that byte can start such a BOM.
    plain = tmp_path / "plain.xdf"
    plain.write_bytes(body.encode("latin-1"))
    assert len(maps.XdfFile.from_file(plain).tables) == 1


def test_from_string_strips_a_leading_byte_order_mark():
    """A caller that decodes the file itself hands us the marker, not bytes."""
    from guzzionboard import maps

    body = _minimal_xdf()
    assert len(maps.XdfFile.from_string("\ufeff" + body).tables) == 1
    assert len(maps.XdfFile.from_string(body).tables) == 1
