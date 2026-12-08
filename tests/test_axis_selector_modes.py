"""Axis source-selection declarations are preserved, not collapsed.

TunerPro writes ``<embedinfo type linkobjid>`` on each axis. The census in
``docs/TUNING_ID_RESOLUTION_FINDINGS.md`` found 3,218 selectors in the bundled
corpus, only 2,863 of them with an id, and eight ``type="1"`` axes that carry an
id anyway. Treating "has a link id" as the whole story loses the rest, so the
parser keeps the declaration verbatim and :attr:`Axis.selector_mode` is the one
place that interprets it.
"""
from __future__ import annotations

from pathlib import Path

import pytest
from test_maps import DEVICE_SIZE, build_xdf

from guzzionboard.maps import Axis, XdfFile

REPO = Path(__file__).resolve().parents[1]
P8 = REPO / "guzzionboard" / "xdfs" / "moto_guzzi" / "P8_GuzziDiag_32k_V1.30.xdf"


def axis_with(embedinfo: str, *, ident: str = "y") -> Axis:
    """Parse one axis node carrying the given ``<embedinfo>`` markup."""
    node = _element(
        f'<XDFAXIS id="{ident}"><indexcount>3</indexcount>'
        f"<EMBEDDEDDATA mmedelementsizebits=\"16\" mmedmajorstridebits=\"-32\" "
        f'mmedminorstridebits="0" />{embedinfo}'
        f'<MATH equation="X"><VAR id="X" /></MATH></XDFAXIS>'
    )
    return Axis.parse(node, signed_default=False)


def _element(markup: str):
    import xml.etree.ElementTree as ET

    return ET.fromstring(markup)


def definition_with(embedinfo: str, legend: bool = True) -> str:
    """A definition whose y axis carries the given ``<embedinfo>`` markup."""
    legend_table = ""
    if legend:
        legend_table = """
  <XDFTABLE uniqueid="0x4CE6" flags="0x30">
    <title>Legend EngineTemp</title>
    <XDFAXIS id="x" uniqueid="0x0"><indexcount>1</indexcount>
      <LABEL index="0" value="0" />
      <MATH equation="X"><VAR id="X" /></MATH></XDFAXIS>
    <XDFAXIS id="y" uniqueid="0x0"><indexcount>1</indexcount>
      <LABEL index="0" value="0" />
      <MATH equation="X"><VAR id="X" /></MATH></XDFAXIS>
    <XDFAXIS id="z" uniqueid="0x0">
      <EMBEDDEDDATA mmedaddress="0x8600" mmedelementsizebits="16" mmedrowcount="1"
        mmedmajorstridebits="0" mmedminorstridebits="0" />
      <MATH equation="X-40"><VAR id="X" /></MATH>
    </XDFAXIS>
  </XDFTABLE>"""
    return build_xdf(engine_table=False).replace(
        "</XDFFORMAT>",
        legend_table
        + f"""
  <XDFTABLE uniqueid="0x2F84" flags="0x30">
    <title>Ignition engine temperature correction</title>
    <XDFAXIS id="x" uniqueid="0x0"><indexcount>1</indexcount>
      <LABEL index="0" value="0" />
      <MATH equation="X"><VAR id="X" /></MATH></XDFAXIS>
    <XDFAXIS id="y" uniqueid="0x0">
      <EMBEDDEDDATA mmedelementsizebits="16" mmedmajorstridebits="-32"
        mmedminorstridebits="0" />
      <indexcount>3</indexcount>{embedinfo}
      <MATH equation="X"><VAR id="X" /></MATH></XDFAXIS>
    <XDFAXIS id="z" uniqueid="0x0">
      <EMBEDDEDDATA mmedaddress="0x8700" mmedelementsizebits="16" mmedrowcount="3"
        mmedmajorstridebits="0" mmedminorstridebits="0" />
      <MATH equation="X/10"><VAR id="X" /></MATH>
    </XDFAXIS>
  </XDFTABLE>
</XDFFORMAT>""",
    )


# -- the model keeps every declaration ---------------------------------------


def test_mode_owns_the_interpretation_of_every_declaration():
    cases = {
        '<embedinfo type="1" linkobjid="0x4CE6" />': "native",
        '<embedinfo type="1" />': "native",
        '<embedinfo type="3" linkobjid="0x4CE6" />': "link",
        '<embedinfo type="3" />': "link_without_id",
        '<embedinfo type="" linkobjid="0x4CE6" />': "empty",
        '<embedinfo type="9" />': "unknown",
        "<embedinfo />": "undeclared",
        "": "undeclared",
    }
    for markup, expected in cases.items():
        assert axis_with(markup).selector_mode == expected, markup


def test_omitted_empty_and_unknown_types_stay_distinct():
    omitted = axis_with("<embedinfo />")
    empty = axis_with('<embedinfo type="" />')
    unknown = axis_with('<embedinfo type="9" />')
    assert (omitted.selector_type, empty.selector_type, unknown.selector_type) == (
        None, "", "9")
    assert omitted.link_declared is False
    assert not (omitted.link_declared or empty.link_declared or unknown.link_declared)


def test_declared_link_without_id_is_not_a_link():
    axis = axis_with('<embedinfo type="3" linkobjid="" />')
    assert axis.link_declared is True
    assert axis.link_id == ""
    assert axis.selector_mode == "link_without_id"


def test_native_axis_that_also_names_a_legend_is_reported_as_native():
    axis = axis_with('<embedinfo type="1" linkobjid="0x4CE6" />')
    assert axis.selector_mode == "native"
    assert axis.link_declared is True and axis.link_id == "0x4CE6"
    assert axis.selector_attributes == (("linkobjid", "0x4CE6"), ("type", "1"))


def test_legend_provenance_payload_shape_is_unchanged():
    # The selector is reported through selector_provenance(), so the existing
    # render payload keeps its exact legend keys.
    xdf = XdfFile.from_string(definition_with('<embedinfo type="3" linkobjid="0x4CE6" />'))
    table = next(t for t in xdf.render(bytes(DEVICE_SIZE), address_base=0x0)["tables"]
                 if t["title"] == "Ignition engine temperature correction")
    assert set(table["axes"]["y"]["legend"]) == {
        "id", "title", "count", "applied", "reason"}


def test_selector_provenance_reports_the_producing_boundary():
    xdf = XdfFile.from_string(definition_with('<embedinfo type="1" linkobjid="0x4CE6" />'))
    rows = {(row["table"], row["axis"]): row for row in xdf.selector_provenance()}
    native = rows[("Ignition engine temperature correction", "y")]
    assert native["mode"] == "native"
    assert native["type_declared"] is True and native["type"] == "1"
    assert native["link_declared"] is True and native["link_resolved"] is True
    assert native["attributes"] == {"linkobjid": "0x4CE6", "type": "1"}
    plain = rows[("Speedo correction", "x")]
    assert plain["mode"] == "undeclared" and plain["type_declared"] is False


def test_bundled_corpus_still_carries_every_selector():
    # docs/TUNING_ID_RESOLUTION_FINDINGS.md: 292 type-1 axes, 8 of them with an
    # id; every other selector is type 3. Nothing here is inferred from a size.
    xdf = XdfFile.from_file(P8)
    rows = [axis for table in xdf.tables for axis in (table.x, table.y)]
    assert len(rows) == 92
    assert sum(axis.selector_mode == "native" for axis in rows) == 12
    assert sum(axis.selector_mode == "link" for axis in rows) == 2
    assert sum(axis.selector_mode == "undeclared" for axis in rows) == 78
    # The eight type-1-with-id axes this document calls out, no more, no less.
    assert sum(1 for axis in rows if axis.selector_mode == "native"
               and axis.link_declared) == 8
    native_links = [axis for axis in rows
                    if axis.selector_mode == "native" and axis.link_declared]
    # Four legends, each named by an x and a y axis: native data and a
    # declared link on the same axis, kept apart instead of chosen between.
    assert {axis.link_id for axis in native_links} == {
        "0x592F", "0x1070", "0x7612", "0x20E0"}
    assert all(axis.target is not None for axis in native_links)


def test_the_written_type_is_preserved_verbatim():
    xdf = XdfFile.from_file(P8)
    axis = next(axis for table in xdf.tables for axis in (table.x, table.y)
                if axis.selector_mode == "native")
    assert axis.selector_type == "1"
    assert dict(axis.selector_attributes)["type"] == "1"
