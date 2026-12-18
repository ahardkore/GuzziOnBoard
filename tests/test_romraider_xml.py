"""Tests for clean-room RomRaider ECU XML parser, matcher, and XDF converter."""
from __future__ import annotations

import json
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from guzzionboard import maps, romraider_xml
from guzzionboard.server import ROUTES_POST

SAMPLE_XML = """<?xml version="1.0" encoding="utf-8"?>
<roms>
  <rom>
    <romid>
      <xmlid>BASE_32BE</xmlid>
      <memmodel>SH7058</memmodel>
      <filesize>1024B</filesize>
    </romid>
    <table name="Rev Limit" category="Fuel" type="1D" storagetype="uint16" endian="big">
      <description>Fuel cut RPM</description>
      <scaling units="RPM" toexpr="x*0.5+0x10" format="0.0" />
    </table>
    <table name="Coolant Comp" category="Fuel" type="2D" storagetype="int8" sizey="3">
      <scaling units="%" toexpr="x" format="0" />
      <table name="ECT" type="Static Y Axis" sizey="3">
        <data>-20</data>
        <data>20</data>
        <data>80</data>
      </table>
    </table>
    <table name="Main Fuel" category="Fuel" type="3D" storagetype="float" endian="little" swapxy="true" sizex="2" sizey="2">
      <scaling units="AFR" toexpr="14.7/(1+x)" format="0.00" />
      <table name="Load" type="X Axis" storagetype="uint16" endian="big" sizex="2">
        <scaling units="g/rev" toexpr="x*0.01" format="0.00" />
      </table>
      <table name="RPM" type="Y Axis" storagetype="uint16" endian="big" sizey="2">
        <scaling units="RPM" toexpr="x" format="0" />
      </table>
    </table>
    <table name="Flipped Table" category="Misc" type="2D" storagetype="uint8" sizey="2" flipy="true">
      <scaling units="raw" toexpr="x" format="0" />
    </table>
    <table name="CEL Switch" category="Misc" type="Switch" sizey="2" storageaddress="0x300" />
    <table name="Unmapped Base Only" category="Misc" type="1D" storagetype="uint8" />
    <table name="Blob Table" category="Misc" type="1D" storagetype="bloblist" storageaddress="0x310" />
  </rom>
  <rom base="BASE_32BE">
    <romid>
      <xmlid>LEAF_001</xmlid>
      <internalidaddress>0x100</internalidaddress>
      <internalidstring>ZZR-T006</internalidstring>
      <make>TestMake</make>
      <model>TestModel</model>
      <year>2006</year>
    </romid>
    <table name="Rev Limit" storageaddress="0x10" />
    <table name="Coolant Comp" storageaddress="0x20" />
    <table name="Main Fuel" storageaddress="0x40">
      <table name="Load" storageaddress="0x60" />
      <table name="RPM" storageaddress="0x70" />
    </table>
    <table name="Flipped Table" storageaddress="0x80" />
  </rom>
</roms>
""".encode("utf-8")


def test_to_xdf_equation_preserves_hex_and_identifiers():
    assert romraider_xml.to_xdf_equation("x*0.5+0x10") == "X*0.5+0x10"
    assert romraider_xml.to_xdf_equation("max(x, 0X1f) + x_off") == "max(X, 0X1f) + x_off"
    assert romraider_xml.to_xdf_equation(None) == "X"


def test_rejects_dtd_and_entity():
    for bad in (
        b'<?xml version="1.0"?><!DOCTYPE foo [<!ENTITY xxe "boom">]><roms/>',
        b'<!ENTITY a "b"><roms/>',
    ):
        with pytest.raises(romraider_xml.RomRaiderXmlError, match="DTD/ENTITY"):
            romraider_xml.parse_romraider_xml(bad)


def test_rejects_cyclic_and_missing_base():
    cyc = b'<roms><rom base="B"><romid><xmlid>A</xmlid></romid></rom><rom base="A"><romid><xmlid>B</xmlid></romid></rom></roms>'
    defs = romraider_xml.parse_romraider_xml(cyc)
    with pytest.raises(romraider_xml.RomRaiderXmlError, match="Cyclic"):
        romraider_xml.resolve_rom(defs, "A")

    miss = b'<roms><rom base="NOPE"><romid><xmlid>A</xmlid></romid></rom></roms>'
    with pytest.raises(romraider_xml.RomRaiderXmlError, match="missing base"):
        romraider_xml.resolve_rom(romraider_xml.parse_romraider_xml(miss), "A")


def test_inheritance_conversion_float_endian_and_identify():
    defs = romraider_xml.parse_romraider_xml(SAMPLE_XML)
    assert defs.order == ("BASE_32BE", "LEAF_001")

    xdf_xml, meta = romraider_xml.convert_rom_to_xdf(defs, "LEAF_001")
    assert meta["inheritance"] == ["BASE_32BE", "LEAF_001"]
    assert meta["converted_tables"] == 3
    assert meta["skipped_count"] == 4
    skipped_names = {s["name"] for s in meta["skipped_tables"]}
    assert skipped_names == {"Flipped Table", "CEL Switch", "Unmapped Base Only", "Blob Table"}

    # Verify float on SH7058 (big-endian memmodel) overrides legacy endian="little"
    # and combines with swapxy=true (0x10000 | 0x04 = 0x10004).
    assert 'mmedtypeflags="0x10004"' in xdf_xml
    xf = maps.XdfFile.from_string(xdf_xml)
    assert len(xf.constants) == 1
    assert len(xf.tables) == 2

    # Build matching ROM image & verify identify + float/constant render
    img = bytearray(1024)
    img[0x100:0x108] = b"ZZR-T006"
    struct.pack_into(">H", img, 0x10, 20000)
    struct.pack_into(">4f", img, 0x40, 0.0, 0.1, 0.2, 0.3)
    struct.pack_into(">2H", img, 0x60, 100, 200)
    struct.pack_into(">2H", img, 0x70, 3000, 6000)
    hits = romraider_xml.identify_image(defs, bytes(img))
    assert len(hits) == 1 and hits[0]["xmlid"] == "LEAF_001" and hits[0]["filesize_matches"] is True
    rendered = xf.render(bytes(img))
    assert len(rendered["tables"]) == 2
    assert len(rendered["constants"]) == 1


def test_file_api_and_cli(tmp_path: Path):
    xml_path = tmp_path / "defs.xml"
    xml_path.write_bytes(SAMPLE_XML)
    img_path = tmp_path / "rom.bin"
    img = bytearray(1024)
    img[0x100:0x108] = b"ZZR-T006"
    img_path.write_bytes(bytes(img))
    out_xdf = tmp_path / "leaf.xdf"

    res = romraider_xml.export_romraider_xdf(str(xml_path), xmlid="LEAF_001", output_path=str(out_xdf))
    assert res["converted_tables"] == 3
    assert out_xdf.is_file()

    assert "/api/tools/romraider-xml" in ROUTES_POST
    from guzzionboard.server_tune_tools import OfflineTuneToolsMixin

    api_obj = OfflineTuneToolsMixin()
    for bad in ("build", None, 42):
        code, _ = api_obj.post_tools_romraider_xml({"action": bad, "path": str(xml_path)})
        assert code == 400
    code, payload = api_obj.post_tools_romraider_xml(
        {"action": "identify", "path": str(xml_path), "image_path": str(img_path)}
    )
    assert code == 200 and payload["matches"][0]["xmlid"] == "LEAF_001"

    proc = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "romraider-xml", "inspect", str(xml_path), "--search", "LEAF"],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["matched_rom_count"] == 1


def test_ecuflash_include_traversal_and_install_xdf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from guzzionboard import resources

    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "data"))
    defs_dir = tmp_path / "defs"
    defs_dir.mkdir()
    outside = tmp_path / "SECRET_BASE.xml"
    outside.write_text("<rom><romid><xmlid>SECRET_BASE</xmlid></romid></rom>", encoding="utf-8")

    # Sibling filename does NOT match xmlid exactly (mirrors real EcuFlash definitions)
    (defs_dir / "BASE_EcuFlash.xml").write_text(
        """<rom>
  <romid><xmlid>BASE_ID</xmlid><memmodel endian="big">SH7058</memmodel><checksummodule>subarudbw</checksummodule></romid>
  <scaling name="u16" units="raw" toexpr="x" frexpr="x" format="%d" storagetype="uint16" endian="big" />
  <table name="Fuel" type="2D" scaling="u16">
    <table name="RPM" type="Y Axis" elements="3" scaling="u16" />
  </table>
</rom>""",
        encoding="utf-8",
    )
    leaf = defs_dir / "LEAF_EcuFlash.xml"
    leaf.write_text(
        """<rom>
  <romid><xmlid>LEAF_EF</xmlid></romid>
  <include>BASE_ID</include>
  <table name="Fuel" address="1000">
    <table name="RPM" address="1010" />
  </table>
</rom>""",
        encoding="utf-8",
    )
    res = romraider_xml.export_romraider_xdf(str(leaf), install_to_user_xdfs=True)
    assert res["installed_to_user_xdfs"] is True
    assert "/xdfs/" in res["xdf_path"]
    assert res["converted_tables"] == 1
    assert res["inheritance"] == ["BASE_ID", "LEAF_EF"]

    # Path traversal <include> must NOT read outside sibling directory
    evil = defs_dir / "evil.xml"
    evil.write_text(
        "<rom><romid><xmlid>EVIL</xmlid></romid><include>../SECRET_BASE</include></rom>",
        encoding="utf-8",
    )
    with pytest.raises(romraider_xml.RomRaiderXmlError, match="missing base"):
        romraider_xml.export_romraider_xdf(str(evil))


def test_romraider_from_xdf_round_trip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Exporting a TunerPro .xdf back to RomRaider XML preserves 1D/2D/3D tables, axes, and swapxy."""
    from guzzionboard import resources

    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "home"))
    xdf_text = """<?xml version="1.0" encoding="utf-8"?>
<XDFFORMAT version="1.60">
  <XDFHEADER>
    <deftitle>Test Bike XDF</deftitle>
    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x400" regionflags="0x0" name="Flash" />
  </XDFHEADER>
  <XDFCONSTANT uniqueid="0x1">
    <title>Rev Limit</title>
    <units>RPM</units>
    <decimalpl>0</decimalpl>
    <EMBEDDEDDATA mmedaddress="0x10" mmedelementsizebits="16" mmedtypeflags="0x00" />
    <MATH equation="X*0.5+100"><VAR id="X" /></MATH>
  </XDFCONSTANT>
  <XDFTABLE uniqueid="0x2">
    <title>Main Fuel</title>
    <XDFAXIS id="x">
      <EMBEDDEDDATA mmedaddress="0x60" mmedelementsizebits="16" mmedcolcount="2" mmedtypeflags="0x00" />
      <indexcount>2</indexcount>
      <units>RPM</units>
      <MATH equation="X"><VAR id="X" /></MATH>
    </XDFAXIS>
    <XDFAXIS id="y">
      <indexcount>2</indexcount>
      <LABEL index="0" value="10" /><LABEL index="1" value="80" />
      <MATH equation="X"><VAR id="X" /></MATH>
    </XDFAXIS>
    <XDFAXIS id="z">
      <EMBEDDEDDATA mmedaddress="0x40" mmedelementsizebits="32" mmedrowcount="2" mmedcolcount="2" mmedtypeflags="0x10004" />
      <units>ms</units>
      <decimalpl>3</decimalpl>
      <MATH equation="X"><VAR id="X" /></MATH>
    </XDFAXIS>
  </XDFTABLE>
</XDFFORMAT>
"""
    xdf_p = tmp_path / "bike.xdf"
    xdf_p.write_text(xdf_text, encoding="utf-8")
    res = romraider_xml.export_xdf_to_romraider_xml(str(xdf_p), xmlid="BIKE_TEST_01", make="TestMake")
    assert res["exported_constants"] == 1
    assert res["exported_tables"] == 1
    assert res["skipped_count"] == 0
    xml_bytes = Path(res["xml_path"]).read_bytes()
    defs = romraider_xml.parse_romraider_xml(xml_bytes)
    rid, tables, _ = romraider_xml.resolve_rom(defs, "BIKE_TEST_01")
    assert rid.make == "TestMake" and rid.filesize == 0x400
    by_name = {t["name"]: t for t in tables}
    assert by_name["Rev Limit"]["type"] == "1D"
    assert by_name["Rev Limit"]["storageaddress"].lower() == "0x10"
    assert by_name["Rev Limit"]["storagetype"] == "uint16"
    mf = by_name["Main Fuel"]
    assert mf["type"] == "3D" and mf["storagetype"] == "float" and mf["swapxy"] == "true"
    assert mf["axes"]["X Axis"]["storageaddress"].lower() == "0x60"
    assert mf["axes"]["Y Axis"]["static_data"] == ["10", "80"]


def test_romraider_xml_from_xdf_contiguous_stride_and_inherited_endian():
    from guzzionboard import maps
    from guzzionboard import romraider_xml as rr

    xdf_xml = '''<?xml version="1.0" encoding="utf-8"?>
<XDFFORMAT version="1.60">
  <XDFHEADER><deftitle>Inh</deftitle>
    <DEFAULTS datasizeinbits="8" signed="0" lsbfirst="1" float="0" />
    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x100" name="Flash" />
  </XDFHEADER>
  <XDFTABLE uniqueid="0x1"><title>T1</title>
    <XDFAXIS id="x"><indexcount>2</indexcount></XDFAXIS>
    <XDFAXIS id="y"><indexcount>2</indexcount></XDFAXIS>
    <XDFAXIS id="z"><EMBEDDEDDATA mmedaddress="0x10" mmedelementsizebits="16" mmedrowcount="2" mmedcolcount="2" mmedmajorstridebits="32" />
      <MATH equation="X"><VAR id="X" /></MATH></XDFAXIS>
  </XDFTABLE>
</XDFFORMAT>'''
    xml_txt, meta = rr.convert_xdf_to_romraider_xml(maps.XdfFile.from_string(xdf_xml))
    assert meta["exported_tables"] == 1 and 'endian="little"' in xml_txt


def test_romraider_xml_bitwise_switch_to_xdf_flags():
    from guzzionboard import maps
    from guzzionboard import romraider_xml as rr

    xml = '''<?xml version="1.0" encoding="utf-8"?>
<roms>
  <rom>
    <romid><xmlid>BASE</xmlid><internalidaddress>0</internalidaddress><internalidstring>TEST</internalidstring><memmodel>SH7058</memmodel></romid>
    <table name="DTC_Enable" category="Diagnostics" type="BitwiseSwitch" storagetype="uint8" endian="big">
      <bit position="0" name="P0420" />
      <bit position="5" name="P0137" />
      <bit position="9" name="OutOfRange" />
      <bit position="0" name="Dup" />
    </table>
    <table name="EmptySw" category="Diagnostics" type="BitwiseSwitch" storagetype="uint8" endian="big" />
  </rom>
  <rom base="BASE">
    <romid><xmlid>CHILD</xmlid><internalidaddress>0</internalidaddress><internalidstring>TEST2</internalidstring></romid>
    <table name="DTC_Enable" storageaddress="0x100" />
    <table name="EmptySw" storageaddress="0x101" />
    <table name="Scalar" type="1D" storagetype="uint8" endian="big" storageaddress="0x102" />
  </rom>
</roms>'''
    defs = rr.parse_romraider_xml(xml.encode("utf-8"))
    xdf_xml, meta = rr.convert_rom_to_xdf(defs, "CHILD")
    assert meta["converted_flags"] == 2 and meta["skipped_count"] == 3
    xf = maps.XdfFile.from_string(xdf_xml)
    masks = {f.title: f.mask for f in xf.flags}
    assert masks == {"DTC_Enable: P0420": 0x01, "DTC_Enable: P0137": 0x20}
