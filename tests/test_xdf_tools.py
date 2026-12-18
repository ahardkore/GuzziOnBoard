"""Tests for guzzionboard.xdf_tools (audit, decrypt, diff, relocate, verify-sum10)."""
from __future__ import annotations

import json
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from guzzionboard import maps, resources, tunerpro, xdf_tools
from guzzionboard.server import ROUTES_POST
from guzzionboard.server_tune_tools import OfflineTuneToolsMixin

SAMPLE_XDF = """<XDFFORMAT version="1.60">
  <XDFHEADER>
    <flags>0x0</flags>
    <deftitle>Sample Def</deftitle>
    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x400" regionflags="0x0" name="Bin"/>
  </XDFHEADER>
  <XDFCONSTANT uniqueid="0x1">
    <title>Rev Limit</title>
    <units>RPM</units>
    <EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x10" mmedelementsizebits="16"/>
    <MATH equation="X"><VAR id="X"/></MATH>
  </XDFCONSTANT>
  <XDFTABLE uniqueid="0x2">
    <title>Unique Fuel</title>
    <XDFAXIS id="x">
      <EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x40" mmedelementsizebits="8" mmedcolcount="4"/>
      <indexcount>4</indexcount>
      <MATH equation="X"><VAR id="X"/></MATH>
    </XDFAXIS>
    <XDFAXIS id="y">
      <indexcount>4</indexcount>
      <embedinfo type="1"/>
      <LABEL index="0" value="0"/><LABEL index="1" value="1"/><LABEL index="2" value="2"/><LABEL index="3" value="3"/>
      <MATH equation="X"><VAR id="X"/></MATH>
    </XDFAXIS>
    <XDFAXIS id="z">
      <EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x80" mmedelementsizebits="8" mmedrowcount="4" mmedcolcount="4"/>
      <MATH equation="X*0.5"><VAR id="X"/></MATH>
    </XDFAXIS>
  </XDFTABLE>
  <XDFTABLE uniqueid="0x3">
    <title>Flat Table</title>
    <XDFAXIS id="x"><indexcount>4</indexcount><embedinfo type="1"/><MATH equation="X"><VAR id="X"/></MATH></XDFAXIS>
    <XDFAXIS id="y"><indexcount>4</indexcount><embedinfo type="1"/><MATH equation="X"><VAR id="X"/></MATH></XDFAXIS>
    <XDFAXIS id="z"><EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0xC0" mmedelementsizebits="8" mmedrowcount="4" mmedcolcount="4"/><MATH equation="X"><VAR id="X"/></MATH></XDFAXIS>
  </XDFTABLE>
  <XDFTABLE uniqueid="0x4">
    <title>Dup Table</title>
    <XDFAXIS id="x"><indexcount>4</indexcount><embedinfo type="1"/><MATH equation="X"><VAR id="X"/></MATH></XDFAXIS>
    <XDFAXIS id="y"><indexcount>4</indexcount><embedinfo type="1"/><MATH equation="X"><VAR id="X"/></MATH></XDFAXIS>
    <XDFAXIS id="z"><EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x100" mmedelementsizebits="8" mmedrowcount="4" mmedcolcount="4"/><MATH equation="X"><VAR id="X"/></MATH></XDFAXIS>
  </XDFTABLE>
</XDFFORMAT>
"""


def test_audit_decrypt_inspect_and_diff(tmp_path: Path):
    a = tmp_path / "a.xdf"
    b = tmp_path / "b.xdf"
    a.write_text(SAMPLE_XDF, encoding="utf-8")
    b.write_text(
        SAMPLE_XDF.replace('mmedaddress="0x10"', 'mmedaddress="0x20"').replace("X*0.5", "X*0.25"),
        encoding="utf-8",
    )

    au = xdf_tools.audit_xdf_file(str(a))
    assert au["writes_file"] is False
    assert "verdict" in au and "report" in au

    di = xdf_tools.inspect_xdf_encryption(str(a))
    assert di["is_plain_xdf"] is True and di["is_encrypted"] is False

    df = xdf_tools.diff_xdf_files(str(a), str(b))
    assert df["changed_count"] == 2
    assert df["unchanged_count"] == 2
    rev = next(c for c in df["changed"] if c["title"] == "Rev Limit")
    assert rev["changes"]["address_delta"] == 0x10


def test_relocate_unique_ambiguous_uniform_and_export(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "gobhome"))
    xdf_p = tmp_path / "src.xdf"
    xdf_p.write_text(SAMPLE_XDF, encoding="utf-8")

    src = bytearray(0x400)
    dst = bytearray(0x400)
    axis_bytes = bytes([10, 20, 30, 40])
    uniq_bytes = bytes(range(0x11, 0x21))
    flat_bytes = b"\x55" * 16
    dup_bytes = bytes(range(0x90, 0xA0))

    src[0x40:0x44] = axis_bytes
    src[0x80:0x90] = uniq_bytes
    src[0xC0:0xD0] = flat_bytes
    src[0x100:0x110] = dup_bytes

    # In target: unique table shifted +0x100, axis shifted +0x100, dup appears twice
    dst[0x140:0x144] = axis_bytes
    dst[0x180:0x190] = uniq_bytes
    dst[0x200:0x210] = dup_bytes
    dst[0x240:0x250] = dup_bytes

    sp = tmp_path / "src.bin"
    dp = tmp_path / "dst.bin"
    sp.write_bytes(src)
    dp.write_bytes(dst)

    res = xdf_tools.relocate_xdf_tables(str(xdf_p), str(sp), str(dp), export_xdf=True)
    assert res["counts"] == {"unique": 1, "ambiguous": 1, "not_found": 0, "skipped": 1}
    assert res["tables_emitted"] == 1
    out_xdf = maps.XdfFile.from_string(Path(res["xdf_path"]).read_text("utf-8"))
    assert len(out_xdf.tables) == 1
    assert out_xdf.tables[0].embedded.address == 0x180
    assert out_xdf.tables[0].x is not None and out_xdf.tables[0].x.embedded is not None
    assert out_xdf.tables[0].x.embedded.address == 0x140


def test_verify_sum10_api_and_cli(tmp_path: Path):
    assert "/api/tools/xdf-tools" in ROUTES_POST
    img = bytearray(0x20)
    for i in range(0, 0x10, 2):
        struct.pack_into(">H", img, i, 0x100 + i)
    expected = tunerpro.calculate_sum10(bytes(img), 0x0, 0x0F, 16, little_endian=False, mode="sum")
    struct.pack_into(">H", img, 0x18, expected)
    ip = tmp_path / "rom.bin"
    ip.write_bytes(img)

    res = xdf_tools.verify_xdf_sum10(
        str(ip), data_start="0x0", data_end="0xF", store_address="0x18",
        data_size_bits=16, store_size_bits=16, little_endian=False, mode="sum",
    )
    assert res["check"]["ok"] is True

    api_obj = OfflineTuneToolsMixin()
    code, payload = api_obj.post_tools_xdf_tools({
        "action": "verify-sum10", "path": str(ip),
        "data_start": "0", "data_end": "0xF", "store_address": "0x18",
    })
    assert code == 200 and payload["check"]["ok"] is True

    proc = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "xdf-tools", "verify-sum10", str(ip),
         "--data-start", "0", "--data-end", "0xF", "--store-address", "0x18"],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["check"]["ok"] is True


def test_xdf_tools_export_values_csv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """export-values renders calibrated single-table and combined CSVs from .xdf + .bin."""
    from guzzionboard import resources

    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "home"))
    xdf_p = tmp_path / "m.xdf"
    img_p = tmp_path / "m.bin"
    xdf_p.write_text(
        """<XDFFORMAT version="1.60"><XDFHEADER><deftitle>M</deftitle>
        <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x40" regionflags="0x0" name="B"/></XDFHEADER>
        <XDFCONSTANT><title>Rev</title><units>RPM</units>
        <EMBEDDEDDATA mmedaddress="0x0" mmedelementsizebits="16" mmedtypeflags="0x00"/>
        <MATH equation="X"><VAR id="X"/></MATH></XDFCONSTANT>
        <XDFTABLE><title>Fuel</title>
        <XDFAXIS id="x"><indexcount>2</indexcount><LABEL index="0" value="1000"/><LABEL index="1" value="2000"/><MATH equation="X"><VAR id="X"/></MATH></XDFAXIS>
        <XDFAXIS id="y"><indexcount>2</indexcount><LABEL index="0" value="10"/><LABEL index="1" value="20"/><MATH equation="X"><VAR id="X"/></MATH></XDFAXIS>
        <XDFAXIS id="z"><EMBEDDEDDATA mmedaddress="0x10" mmedelementsizebits="8" mmedrowcount="2" mmedcolcount="2"/>
        <units>ms</units><MATH equation="X*0.5"><VAR id="X"/></MATH></XDFAXIS></XDFTABLE></XDFFORMAT>""",
        encoding="utf-8",
    )
    img_p.write_bytes(bytes([0x10, 0x00] + [0] * 14 + [10, 20, 30, 40] + [0] * 44))

    res_all = xdf_tools.export_xdf_values_csv(str(xdf_p), str(img_p))
    assert res_all["exported_tables"] == 1 and res_all["exported_constants"] == 1
    body = Path(res_all["csv_path"]).read_text("utf-8")
    assert "# Table: Fuel" in body and "10,5,10" in body and "# Constants" in body and "4096" in body

    res_one = xdf_tools.export_xdf_values_csv(str(xdf_p), str(img_p), table="Fuel")
    assert res_one["single_table"] is True and res_one["exported_constants"] == 0
    one_body = Path(res_one["csv_path"]).read_text("utf-8")
    assert "# Table:" not in one_body and "20,15,20" in one_body

    with pytest.raises(xdf_tools.XdfToolsError, match="No rendered table"):
        xdf_tools.export_xdf_values_csv(str(xdf_p), str(img_p), table="Missing")


def test_xdf_tools_diff_images_verify_checksums_and_csvsafe(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """diff-images, verify-checksums (explicit endianness, third-party plugin), and csvsafe neutralisation."""
    import struct

    from guzzionboard import resources, tunerpro
    from guzzionboard.server_tune_tools import OfflineTuneToolsMixin

    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "home"))
    xdf_p = tmp_path / "c.xdf"
    xdf_p.write_text(
        f"""<XDFFORMAT version="1.60"><XDFHEADER><deftitle>C</deftitle>
        <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x40" regionflags="0x0" name="B"/></XDFHEADER>
        <XDFCHECKSUM uniqueid="0x9"><title>Stock SUM10</title>
          <REGION>
            <pluginmoduleid>{xdf_tools.STOCK_TP_CHECKSUM_PLUGIN_ID}</pluginmoduleid>
            <datastart>0x0</datastart><dataend>0xF</dataend>
            <datasizebits>16</datasizebits><storesizebits>16</storesizebits>
            <calculationmethod>0x0</calculationmethod><storeaddress>0x18</storeaddress>
          </REGION>
        </XDFCHECKSUM>
        <XDFCHECKSUM uniqueid="0xA"><title>Custom</title>
          <REGION>
            <pluginmoduleid>49524f4e-504f-4e59-524b-000000000000</pluginmoduleid>
            <datastart>0x0</datastart><dataend>0xF</dataend>
            <storesizebits>16</storesizebits><storeaddress>0x1A</storeaddress>
          </REGION>
        </XDFCHECKSUM>
        <XDFCONSTANT><title>=HYPERLINK("bad")</title><units>RPM</units>
        <EMBEDDEDDATA mmedaddress="0x0" mmedelementsizebits="16" mmedtypeflags="0x00"/>
        <MATH equation="X"><VAR id="X"/></MATH></XDFCONSTANT>
        </XDFFORMAT>""",
        encoding="utf-8",
    )
    src = bytearray(0x40)
    struct.pack_into(">H", src, 0x0, 500)
    src[0x04] = 7
    s10 = tunerpro.calculate_sum10(bytes(src), 0x0, 0xF, 16, little_endian=False, mode="sum") & 0xFFFF
    struct.pack_into(">H", src, 0x18, s10)
    dst = bytearray(src)
    struct.pack_into(">H", dst, 0x0, 600)
    dst[0x30] = 0xAA  # byte outside any XDF item
    src_p, dst_p = tmp_path / "src.bin", tmp_path / "dst.bin"
    src_p.write_bytes(src)
    dst_p.write_bytes(dst)

    # csvsafe neutralises leading '=' formula cell in export-values
    ev = xdf_tools.export_xdf_values_csv(str(xdf_p), str(src_p))
    assert "'=HYPERLINK" in Path(ev["csv_path"]).read_text("utf-8")

    # diff-images counts both named constant diff and raw changed bytes
    dres = xdf_tools.diff_xdf_images(str(xdf_p), str(src_p), str(dst_p))
    assert dres["changed_constants"] == 1 and dres["changed_tables"] == 0
    assert dres["raw_changed_bytes"] == 3  # 0x00, 0x01 (500->600), and 0x30 (outside XDF)
    assert dres["diff"]["constants"][0]["before"] == 500.0 and dres["diff"]["constants"][0]["after"] == 600.0

    # verify-checksums refuses to guess endianness when omitted
    vc_none = xdf_tools.verify_xdf_checksums(str(xdf_p), str(src_p))
    assert vc_none["status"] == "incomplete"
    assert vc_none["regions"][0]["status"] == "needs_endianness"
    assert vc_none["regions"][1]["status"] == "unsupported_plugin"

    # With explicit little_endian=False (BE), stock region passes on src and mismatches on dst
    vc_ok = xdf_tools.verify_xdf_checksums(str(xdf_p), str(src_p), little_endian=False)
    assert vc_ok["verified_ok"] == 1 and vc_ok["mismatches"] == 0 and vc_ok["unverified"] == 1
    assert vc_ok["regions"][0]["status"] == "ok"
    vc_bad = xdf_tools.verify_xdf_checksums(str(xdf_p), str(dst_p), little_endian=False)
    assert vc_bad["status"] == "mismatch" and vc_bad["regions"][0]["status"] == "mismatch"

    # API & CLI smoke
    mix = OfflineTuneToolsMixin()
    c1, r1 = mix.post_tools_xdf_tools({
        "action": "diff-images", "path": str(xdf_p),
        "source_image_path": str(src_p), "target_image_path": str(dst_p),
    })
    assert c1 == 200 and r1["changed_constants"] == 1
    c2, r2 = mix.post_tools_xdf_tools({
        "action": "verify-checksums", "path": str(xdf_p),
        "image_path": str(src_p), "little_endian": False,
    })
    assert c2 == 200 and r2["verified_ok"] == 1
    pr = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "xdf-tools", "verify-checksums",
         str(xdf_p), str(src_p), "--endian", "big"],
        capture_output=True, text=True, check=False,
    )
    assert pr.returncode == 0 and json.loads(pr.stdout)["verified_ok"] == 1


def test_xdf_tools_repair_checksums_api_and_cli(tmp_path, monkeypatch):
    from guzzionboard import resources
    from guzzionboard import xdf_tools as xt
    from guzzionboard.server_tune_tools import OfflineTuneToolsMixin

    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "home"))
    xdf_xml = '''<?xml version="1.0" encoding="utf-8"?>
<XDFFORMAT version="1.60">
  <XDFHEADER>
    <deftitle>Checksum Test</deftitle>
    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x40" name="Flash" />
  </XDFHEADER>
  <XDFCONSTANT uniqueid="0x99">
    <title>Dummy</title>
    <EMBEDDEDDATA mmedaddress="0x3E" mmedelementsizebits="8" />
    <MATH equation="X"><VAR id="X" /></MATH>
  </XDFCONSTANT>
  <XDFCHECKSUM uniqueid="0x1">
    <title>Disjoint SUM1.0</title>
    <REGION>
      <pluginmoduleid>910A3CF2-FCBB-4CC0-B3F6-1F0D724E7607</pluginmoduleid>
      <datastart>0x0</datastart>
      <dataend>0x0F</dataend>
      <datasizebits>16</datasizebits>
      <storeaddress>0x20</storeaddress>
      <storesizebits>16</storesizebits>
      <calculationmethod>0x0</calculationmethod>
    </REGION>
  </XDFCHECKSUM>
  <XDFCHECKSUM uniqueid="0x2">
    <title>In-range refused</title>
    <REGION>
      <pluginmoduleid>910A3CF2-FCBB-4CC0-B3F6-1F0D724E7607</pluginmoduleid>
      <datastart>0x10</datastart>
      <dataend>0x1F</dataend>
      <datasizebits>16</datasizebits>
      <storeaddress>0x18</storeaddress>
      <storesizebits>16</storesizebits>
      <calculationmethod>0x0</calculationmethod>
    </REGION>
  </XDFCHECKSUM>
  <XDFCHECKSUM uniqueid="0x3">
    <title>Third-party plugin</title>
    <REGION>
      <pluginmoduleid>11111111-2222-3333-4444-555555555555</pluginmoduleid>
      <datastart>0x0</datastart>
      <dataend>0x0F</dataend>
      <datasizebits>16</datasizebits>
      <storeaddress>0x30</storeaddress>
      <storesizebits>16</storesizebits>
      <calculationmethod>0x0</calculationmethod>
    </REGION>
  </XDFCHECKSUM>
</XDFFORMAT>
'''
    xp = tmp_path / "cs.xdf"
    xp.write_text(xdf_xml, "utf-8")
    img = bytearray(0x40)
    for i in range(0x10):
        img[i] = i + 1
    ip = tmp_path / "rom.bin"
    ip.write_bytes(bytes(img))

    api = OfflineTuneToolsMixin()
    # Missing little_endian rejected
    code, err = api.post_tools_xdf_tools({"action": "repair-checksums", "path": str(xp), "image_path": str(ip), "dry_run": True})
    assert code == 400 and "little_endian" in err["error"]

    # Dry run succeeds without writing
    code, dry = api.post_tools_xdf_tools({
        "action": "repair-checksums", "path": str(xp), "image_path": str(ip),
        "little_endian": True, "dry_run": True,
    })
    assert code == 200, dry
    assert dry["writes_file"] is False and dry["changed_regions"] == 1 and dry["skipped_count"] == 2
    assert any("overlaps its own summed range" in s["reason"] for s in dry["skipped_regions"])
    assert any("third-party plugin" in s["reason"] for s in dry["skipped_regions"])

    # Writing without confirm rejected
    code, _ = api.post_tools_xdf_tools({
        "action": "repair-checksums", "path": str(xp), "image_path": str(ip),
        "little_endian": True, "expected_image_sha256": dry["image_sha256"],
    })
    assert code == 400

    # Writing with confirm & matching hash repairs disjoint region and leaves source untouched
    code, rep = api.post_tools_xdf_tools({
        "action": "repair-checksums", "path": str(xp), "image_path": str(ip),
        "little_endian": True,
        "expected_image_sha256": dry["image_sha256"],
        "confirm": xt.REPAIR_CHECKSUM_CONFIRM_PHRASE,
    })
    assert code == 200 and rep["writes_file"] is True and rep["output_sha256"] == dry["output_sha256"]
    assert ip.read_bytes() == bytes(img)
    ver = xt.verify_xdf_checksums(str(xp), rep["output_path"], little_endian=True)
    assert ver["regions"][0]["status"] == "ok"

    # CLI dry-run
    proc = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "xdf-tools", "repair-checksums",
         str(xp), str(ip), "--endian", "little", "--dry-run"],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0 and json.loads(proc.stdout)["changed_regions"] == 1


def test_xdf_merge_policies_categories_and_guards(tmp_path, monkeypatch):
    from guzzionboard import definition_authoring as da
    from guzzionboard import maps, resources
    from guzzionboard import xdf_tools as xt
    from guzzionboard.server_tune_tools import OfflineTuneToolsMixin

    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "home"))
    base_xml = '''<?xml version="1.0" encoding="utf-8"?>
<XDFFORMAT version="1.60">
  <XDFHEADER><deftitle>Base</deftitle>
    <BASEOFFSET offset="0x0" subtract="0" />
    <DEFAULTS datasizeinbits="8" signed="0" lsbfirst="1" float="0" />
    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x100" name="Flash" />
    <CATEGORY index="0x0" name="Fuel" />
  </XDFHEADER>
  <XDFCONSTANT uniqueid="0x1"><title>Shared</title>
    <CATEGORYMEM index="0" category="1" />
    <EMBEDDEDDATA mmedaddress="0x10" mmedelementsizebits="8" />
    <MATH equation="X"><VAR id="X" /></MATH></XDFCONSTANT>
  <XDFCONSTANT uniqueid="0x2"><title>OnlyBase</title>
    <CATEGORYMEM index="0" category="1" />
    <EMBEDDEDDATA mmedaddress="0x11" mmedelementsizebits="8" />
    <MATH equation="X"><VAR id="X" /></MATH></XDFCONSTANT>
</XDFFORMAT>'''
    over_xml = '''<?xml version="1.0" encoding="utf-8"?>
<XDFFORMAT version="1.60">
  <XDFHEADER><deftitle>Over</deftitle>
    <BASEOFFSET offset="0x0" subtract="0" />
    <DEFAULTS datasizeinbits="8" signed="0" lsbfirst="1" float="0" />
    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x200" name="Flash" />
    <CATEGORY index="0x0" name="Fuel" />
    <CATEGORY index="0x1" name="Ignition" />
  </XDFHEADER>
  <XDFCONSTANT uniqueid="0x1"><title>Shared</title>
    <CATEGORYMEM index="0" category="1" />
    <EMBEDDEDDATA mmedaddress="0x20" mmedelementsizebits="8" />
    <MATH equation="X"><VAR id="X" /></MATH></XDFCONSTANT>
  <XDFCONSTANT uniqueid="0x2"><title>OnlyOver</title>
    <CATEGORYMEM index="0" category="2" />
    <EMBEDDEDDATA mmedaddress="0x21" mmedelementsizebits="8" />
    <MATH equation="X"><VAR id="X" /></MATH></XDFCONSTANT>
</XDFFORMAT>'''
    bp = tmp_path / "base.xdf"
    op = tmp_path / "over.xdf"
    bp.write_text(base_xml, "utf-8")
    op.write_text(over_xml, "utf-8")

    # skip (default) via API
    api = OfflineTuneToolsMixin()
    code, res = api.post_tools_xdf_tools({"action": "merge", "path": str(bp), "other_path": str(op), "title": "Combined"})
    assert code == 200 and res["added_items"] == 1 and res["skipped_items"] == 1 and res["added_categories"] == 1
    mxf = maps.XdfFile.from_string(Path(res["xdf_path"]).read_text("utf-8"))
    assert mxf.title == "Combined" and mxf.region_size == 0x200
    by_t = {c.title: c for c in mxf.constants}
    assert by_t["Shared"].embedded.address == 0x10 and by_t["OnlyOver"].embedded.address == 0x21
    assert len({c.uniqueid for c in mxf.constants}) == 3

    # replace & rename & error
    r_rep = xt.merge_xdf_files(str(bp), str(op), on_conflict="replace")
    assert r_rep["replaced_items"] == 1
    m_rep = {c.title: c for c in maps.XdfFile.from_string(Path(r_rep["xdf_path"]).read_text("utf-8")).constants}
    assert m_rep["Shared"].embedded.address == 0x20

    r_ren = xt.merge_xdf_files(str(bp), str(op), on_conflict="rename")
    assert r_ren["renamed_items"] == 1 and r_ren["merged_counts"]["constants"] == 4

    with pytest.raises(xt.XdfToolsError, match="conflict"):
        xt.merge_xdf_files(str(bp), str(op), on_conflict="error")

    # BASEOFFSET and DEFAULTS mismatch refused
    bad_off = tmp_path / "badoff.xdf"
    bad_off.write_text(over_xml.replace('offset="0x0"', 'offset="0x8000"'), "utf-8")
    with pytest.raises(xt.XdfToolsError, match="BASEOFFSET mismatch"):
        xt.merge_xdf_files(str(bp), str(bad_off))
    bad_def = tmp_path / "baddef.xdf"
    bad_def.write_text(over_xml.replace('lsbfirst="1"', 'lsbfirst="0"'), "utf-8")
    with pytest.raises(xt.XdfToolsError, match="DEFAULTS mismatch"):
        xt.merge_xdf_files(str(bp), str(bad_def))

    # relocate accepts contiguous explicit stride and preserves inherited lsbfirst="1"
    rel_xml = '''<?xml version="1.0" encoding="utf-8"?>
<XDFFORMAT version="1.60">
  <XDFHEADER><deftitle>Rel</deftitle>
    <DEFAULTS datasizeinbits="8" signed="0" lsbfirst="1" float="0" />
    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x40" name="Flash" />
  </XDFHEADER>
  <XDFTABLE uniqueid="0x1"><title>Packed</title>
    <XDFAXIS id="x"><indexcount>4</indexcount></XDFAXIS>
    <XDFAXIS id="y"><indexcount>2</indexcount></XDFAXIS>
    <XDFAXIS id="z"><EMBEDDEDDATA mmedaddress="0x04" mmedelementsizebits="16" mmedrowcount="2" mmedcolcount="4" mmedmajorstridebits="64" />
      <MATH equation="X"><VAR id="X" /></MATH></XDFAXIS>
  </XDFTABLE>
</XDFFORMAT>'''
    rp = tmp_path / "rel.xdf"
    rp.write_text(rel_xml, "utf-8")
    payload = bytes(range(0x10, 0x20))
    sp, dp = tmp_path / "src.bin", tmp_path / "dst.bin"
    sp.write_bytes(b"\x00" * 4 + payload + b"\x00" * 44)
    dp.write_bytes(b"\x00" * 16 + payload + b"\x00" * 32)
    rrel = xt.relocate_xdf_tables(str(rp), str(sp), str(dp), min_bytes=8, min_distinct_bytes=4, export_xdf=True)
    assert rrel["counts"]["unique"] == 1
    rxf = maps.XdfFile.from_string(Path(rrel["xdf_path"]).read_text("utf-8"))
    assert rxf.tables[0].embedded.address == 0x10 and rxf.tables[0].embedded.little_endian is True

    # CLI merge
    cli_out = tmp_path / "cli_merged.xdf"
    proc = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "xdf-tools", "merge", str(bp), str(op), "--out", str(cli_out)],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0 and cli_out.is_file()

    # definition_authoring: address=0 accepted, column_major + axis metadata emitted, bad equation rejected
    out_da = da.render_definition({
        "title": "ZeroAddr", "family": "test_family",
        "provenance": "Bench dump trace verification 2026-12-18",
        "tables": [{
            "title": "T0", "address": 0, "rows": 2, "cols": 2, "element_bytes": 2,
            "little_endian": False, "signed": True, "column_major": True,
            "equation": "X*0.5", "units": "deg", "source": "bench trace 2026",
            "x_axis": {"address": 0x40, "element_bytes": 2, "signed": True, "equation": "X*10", "units": "RPM"},
        }],
    })
    dxf = maps.XdfFile.from_string(out_da)
    assert dxf.tables[0].embedded.address == 0 and dxf.tables[0].embedded.column_major is True
    assert dxf.tables[0].x.embedded.signed is True and dxf.tables[0].x.units == "RPM"
    with pytest.raises(da.DefinitionError, match="unsupported equation"):
        da._check_tables([{
            "title": "Bad", "address": 0, "rows": 1, "cols": 1, "element_bytes": 1,
            "equation": "X**2", "source": "bench trace 2026",
        }])
