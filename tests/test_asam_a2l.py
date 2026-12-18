"""Tests for clean-room ASAM MCD-2 MC (.a2l) parser and XDF exporter."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from guzzionboard import asam_a2l, maps, resources
from guzzionboard.server import ROUTES_POST
from guzzionboard.server_tune_tools import OfflineTuneToolsMixin

SAMPLE_A2L = r'''
ASAP2_VERSION 1 71
/* Block comment containing /begin FAKE and "quoted /* text" */
/begin PROJECT DemoProj "Sample motorcycle ECU A2L"
  /begin MODULE ECU1 "Primary"
    /begin MOD_COMMON "Common"
      BYTE_ORDER MSB_FIRST
    /end MOD_COMMON

    /begin MOD_PAR "Module params"
      /begin MEMORY_SEGMENT CAL "Calibration flash" DATA FLASH INTERN 0x80000 0x10000 -1 -1 -1 -1 -1
      /end MEMORY_SEGMENT
    /end MOD_PAR

    /begin COMPU_METHOD CM_RPM "Engine speed"
      RAT_FUNC "%6.1" "rpm"
      COEFFS 0 2 0 0 0 1
    /end COMPU_METHOD

    /begin COMPU_METHOD CM_LIN "Scaled angle"
      LINEAR "%5.2" "deg"
      COEFFS_LINEAR 0.5 -10.0
    /end COMPU_METHOD

    /begin COMPU_METHOD CM_QUAD "Unsupported quadratic"
      RAT_FUNC "%5.2" "x"
      COEFFS 1 2 3 0 0 1
    /end COMPU_METHOD

    /begin RECORD_LAYOUT RL_U16
      FNC_VALUES 1 UWORD COLUMN_DIR DIRECT
    /end RECORD_LAYOUT

    /begin RECORD_LAYOUT RL_AX_U16
      AXIS_PTS_X 1 UWORD INDEX_INCR DIRECT
    /end RECORD_LAYOUT

    /begin RECORD_LAYOUT RL_STD_CURVE
      AXIS_PTS_X 1 UBYTE INDEX_INCR DIRECT
      FNC_VALUES 2 SWORD COLUMN_DIR DIRECT
    /end RECORD_LAYOUT

    /begin AXIS_PTS AX_RPM "RPM axis" 0x80100 NO_INPUT RL_AX_U16 0 CM_RPM 4 0 16000
    /end AXIS_PTS

    /begin AXIS_PTS AX_TPS "TPS axis" 0x80110 NO_INPUT RL_AX_U16 0 NO_COMPU_METHOD 2 0 100
    /end AXIS_PTS

    /begin CHARACTERISTIC Rev_Limit "Soft rev limiter" VALUE 0x80010 RL_U16 0 CM_RPM 0 16000
    /end CHARACTERISTIC

    /begin CHARACTERISTIC Ign_Main "Main ignition map" MAP 0x80200 RL_U16 0 CM_LIN -10 50
      /begin AXIS_DESCR COM_AXIS NO_INPUT CM_RPM 4 0 16000
        AXIS_PTS_REF AX_RPM
      /end AXIS_DESCR
      /begin AXIS_DESCR COM_AXIS NO_INPUT NO_COMPU_METHOD 2 0 100
        AXIS_PTS_REF AX_TPS
      /end AXIS_DESCR
    /end CHARACTERISTIC

    /begin CHARACTERISTIC Fix_Curve "Fixed-axis curve" CURVE 0x80300 RL_U16 0 NO_COMPU_METHOD 0 1000
      /begin AXIS_DESCR FIX_AXIS NO_INPUT NO_COMPU_METHOD 3 0 100
        FIX_AXIS_PAR_DIST 10 20 3
      /end AXIS_DESCR
    /end CHARACTERISTIC

    /begin CHARACTERISTIC Std_Curve "Inline fixed STD_AXIS curve" CURVE 0x80400 RL_STD_CURVE 0 NO_COMPU_METHOD -100 100
      /begin AXIS_DESCR STD_AXIS NO_INPUT NO_COMPU_METHOD 3 0 255
      /end AXIS_DESCR
    /end CHARACTERISTIC

    /begin CHARACTERISTIC Quad_Skip "Skipped quadratic" VALUE 0x80500 RL_U16 0 CM_QUAD 0 10
    /end CHARACTERISTIC

    /begin CHARACTERISTIC Str_Skip "Skipped ASCII" ASCII 0x80510 RL_U16 0 NO_COMPU_METHOD 0 255
      NUMBER 8
    /end CHARACTERISTIC

    /begin GROUP Ignition "Ignition group"
      /begin REF_CHARACTERISTIC Ign_Main /end REF_CHARACTERISTIC
    /end GROUP
  /end MODULE
/end PROJECT
'''


def test_parse_and_export_a2l_to_xdf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "data"))
    a2l_file = tmp_path / "demo.a2l"
    a2l_file.write_text(SAMPLE_A2L, encoding="utf-8")

    info = asam_a2l.inspect_a2l_file(str(a2l_file))
    assert info["project"] == "DemoProj"
    assert info["counts"]["characteristics"] == 6
    assert len(info["memory_segments"]) == 1
    assert "Ignition" in info["groups"]

    # Default export goes to research/asam-a2l/
    res = asam_a2l.export_a2l_xdf(str(a2l_file), base_offset="0x80000")
    assert res["writes_file"] is True
    assert res["installed_to_user_xdfs"] is False
    assert "research/asam-a2l/" in res["xdf_path"]
    assert res["converted_items"] == 4
    assert res["skipped_count"] == 2
    skipped_names = {s["name"] for s in res["skipped_items"]}
    assert skipped_names == {"Quad_Skip", "Str_Skip"}

    # Verify generated XDF parses cleanly with guzzionboard.maps.XdfFile
    xf = maps.XdfFile.from_string(Path(res["xdf_path"]).read_text(encoding="utf-8"))
    assert len(xf.constants) == 1
    assert len(xf.tables) == 3
    rev = xf.constants[0]
    assert rev.embedded.address == 0x10
    ign = next(t for t in xf.tables if t.title == "Ign_Main")
    assert ign.embedded.address == 0x200
    assert ign.x.embedded is not None and ign.x.embedded.address == 0x100
    assert ign.y.embedded is not None and ign.y.embedded.address == 0x110
    std = next(t for t in xf.tables if t.title == "Std_Curve")
    assert std.x.embedded is not None and std.x.embedded.address == 0x400
    assert std.embedded.address == 0x403  # 3 ubyte axis pts followed by sword values

    # Opt-in install_to_user_xdfs writes to data_root()/xdfs/
    res_inst = asam_a2l.export_a2l_xdf(
        str(a2l_file), base_offset=0x80000, group="Ignition", install_to_user_xdfs=True
    )
    assert res_inst["installed_to_user_xdfs"] is True
    assert "/xdfs/" in res_inst["xdf_path"]
    assert res_inst["converted_items"] == 1


def test_a2l_api_cli_and_symlink(tmp_path: Path):
    assert "/api/tools/asam-a2l" in ROUTES_POST
    f = tmp_path / "d.a2l"
    f.write_text(SAMPLE_A2L, encoding="utf-8")
    link = tmp_path / "l.a2l"
    link.symlink_to(f)
    with pytest.raises((ValueError, OSError)):
        asam_a2l.inspect_a2l_file(str(link))

    api = OfflineTuneToolsMixin()
    code, res = api.post_tools_asam_a2l({"action": "inspect", "path": str(f), "search": "Ign"})
    assert code == 200 and res["matched_count"] == 1
    code, _ = api.post_tools_asam_a2l({"action": ["inspect"]})
    assert code == 400
    code, _ = api.post_tools_asam_a2l({"action": "inspect", "path": str(f), "bad": 1})
    assert code == 400

    proc = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "asam-a2l", "inspect", str(f)],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["counts"]["characteristics"] == 6


def test_a2l_short_record_layout_unclosed_quote_and_small_decimal():
    raw = (
        b'/begin PROJECT P ""\n'
        b'/begin MODULE M ""\n'
        b'  /begin MOD_PAR ""\n'
        b'    EPK "43/1/ME7.1.1C3/5/S1103A \n'
        b'    CPU_TYPE "S80166"\n'
        b'  /end MOD_PAR\n'
        b'  /begin COMPU_METHOD tiny "" LINEAR "%8.6" "-" COEFFS_LINEAR 0.00006103515625 0 /end COMPU_METHOD\n'
        b'  /begin RECORD_LAYOUT Scalar FNC_VALUES 1 UBYTE /end RECORD_LAYOUT\n'
        b'  /begin CHARACTERISTIC Val "small" VALUE 0x100 Scalar 0 tiny 0 1 /end CHARACTERISTIC\n'
        b'/end MODULE\n'
        b'/end PROJECT\n'
    )
    parsed = asam_a2l.parse_a2l(raw)
    assert len(parsed.characteristics) == 1
    xdf_xml, meta = asam_a2l.convert_a2l_to_xdf(parsed)
    assert meta["converted_items"] == 1
    assert "e-" not in xdf_xml.lower() or "baseoffset" in xdf_xml.lower()
    from guzzionboard import maps
    xf = maps.XdfFile.from_string(xdf_xml)
    assert len(xf.constants) == 1 and len(xf.unsupported) == 0


def test_a2l_runtime_no_axis_pts_with_paired_image(tmp_path: Path) -> None:
    """NO_AXIS_PTS_X/Y on CURVE, MAP, and COM_AXIS resolve against a paired .bin (with ALIGNMENT_WORD)."""
    import struct

    raw = (
        b"ASAP2_VERSION 1 51\n"
        b'/begin PROJECT P ""\n/begin MODULE M ""\n'
        b'/begin MOD_COMMON "" BYTE_ORDER MSB_LAST ALIGNMENT_WORD 2 ALIGNMENT_LONG 4 /end MOD_COMMON\n'
        b"/begin RECORD_LAYOUT RL_CURVE NO_AXIS_PTS_X 1 UBYTE AXIS_PTS_X 2 UWORD INDEX_INCR DIRECT FNC_VALUES 3 UBYTE COLUMN_DIR DIRECT /end RECORD_LAYOUT\n"
        b"/begin RECORD_LAYOUT RL_MAP NO_AXIS_PTS_X 1 UBYTE NO_AXIS_PTS_Y 2 UBYTE AXIS_PTS_X 3 UBYTE INDEX_INCR DIRECT AXIS_PTS_Y 4 UBYTE INDEX_INCR DIRECT FNC_VALUES 5 UBYTE ROW_DIR DIRECT /end RECORD_LAYOUT\n"
        b"/begin RECORD_LAYOUT RL_COM NO_AXIS_PTS_X 1 UBYTE AXIS_PTS_X 2 UBYTE INDEX_INCR DIRECT /end RECORD_LAYOUT\n"
        b"/begin RECORD_LAYOUT RL_VAL FNC_VALUES 1 UBYTE ROW_DIR DIRECT /end RECORD_LAYOUT\n"
        b'/begin AXIS_PTS AP_RPM "rpm" 0x800080 RPM RL_COM 0 NO_COMPU_METHOD 8 0 10000 /end AXIS_PTS\n'
        b'/begin CHARACTERISTIC DynCurve "c" CURVE 0x800010 RL_CURVE 0 NO_COMPU_METHOD 0 255 /begin AXIS_DESCR STD_AXIS X NO_COMPU_METHOD 8 0 1000 /end AXIS_DESCR /end CHARACTERISTIC\n'
        b'/begin CHARACTERISTIC DynMap "m" MAP 0x800030 RL_MAP 0 NO_COMPU_METHOD 0 255 /begin AXIS_DESCR STD_AXIS X NO_COMPU_METHOD 6 0 255 /end AXIS_DESCR /begin AXIS_DESCR STD_AXIS Y NO_COMPU_METHOD 6 0 255 /end AXIS_DESCR /end CHARACTERISTIC\n'
        b'/begin CHARACTERISTIC ComCurve "cc" CURVE 0x800060 RL_VAL 0 NO_COMPU_METHOD 0 255 /begin AXIS_DESCR COM_AXIS RPM NO_COMPU_METHOD 8 0 10000 AXIS_PTS_REF AP_RPM /end AXIS_DESCR /end CHARACTERISTIC\n'
        b'/begin CHARACTERISTIC BadCurve "bc" CURVE 0x8000A0 RL_CURVE 0 NO_COMPU_METHOD 0 255 /begin AXIS_DESCR STD_AXIS X NO_COMPU_METHOD 4 0 100 /end AXIS_DESCR /end CHARACTERISTIC\n'
        b"/end MODULE\n/end PROJECT\n"
    )
    img = bytearray(0x100)
    # DynCurve at 0x10: count=3 (UBYTE), 1 pad byte for ALIGNMENT_WORD 2 -> X at 0x12 (3*u16=6B), Z at 0x18 (3*u8)
    img[0x10] = 3
    struct.pack_into("<3H", img, 0x12, 100, 200, 300)
    img[0x18:0x1B] = bytes([10, 20, 30])
    # DynMap at 0x30: nx=2, ny=3 -> X at 0x32 (2B), Y at 0x34 (3B), Z at 0x37 (6B)
    img[0x30] = 2
    img[0x31] = 3
    # AP_RPM at 0x80: nx=4 -> X at 0x81 (4B)
    img[0x80] = 4
    # BadCurve at 0xA0: count=9 > max_axis_points=4 -> skipped
    img[0xA0] = 9

    parsed = asam_a2l.parse_a2l(raw)
    assert parsed.align_word == 2 and parsed.align_long == 4

    # Without image: all 4 dynamic items are skipped
    _, m0 = asam_a2l.convert_a2l_to_xdf(parsed, base_offset=0x800000)
    assert m0["converted_items"] == 0 and m0["skipped_count"] == 4

    # With image: 3 resolve cleanly, BadCurve rejected
    a2l_p = tmp_path / "dyn.a2l"
    bin_p = tmp_path / "dyn.bin"
    out_p = tmp_path / "dyn.xdf"
    a2l_p.write_bytes(raw)
    bin_p.write_bytes(bytes(img))
    res = asam_a2l.export_a2l_xdf(
        str(a2l_p), base_offset="0x800000", image_path=str(bin_p), output_path=str(out_p)
    )
    assert res["converted_items"] == 3
    assert res["runtime_resolved_items"] == 3
    assert res["skipped_count"] == 1
    assert res["skipped_items"][0]["name"] == "BadCurve"
    assert res["image_bytes"] == 0x100

    from guzzionboard import maps
    xf = maps.XdfFile.from_string(out_p.read_text("utf-8"))
    by_title = {t.title: t for t in xf.tables}
    dc = by_title["DynCurve"]
    assert dc.embedded is not None and dc.embedded.address == 0x18 and dc.embedded.cols == 3
    assert dc.x is not None and dc.x.embedded is not None and dc.x.embedded.address == 0x12
    dm = by_title["DynMap"]
    assert dm.embedded is not None and dm.embedded.address == 0x37 and dm.embedded.cols == 2 and dm.embedded.rows == 3
    cc = by_title["ComCurve"]
    assert cc.x is not None and cc.x.embedded is not None and cc.x.embedded.address == 0x81 and cc.embedded.cols == 4


def test_a2l_s_rec_layout_damos_alignment_and_override() -> None:
    """S_REC_LAYOUT DAMOS defaults align_word=2, align_long=2 unless explicitly overridden."""
    raw = (
        b'/begin PROJECT P "" /begin MODULE M "" '
        b'/begin MOD_COMMON "" BYTE_ORDER MSB_LAST S_REC_LAYOUT DAMOS /end MOD_COMMON '
        b'/begin RECORD_LAYOUT C NO_AXIS_PTS_X 1 UBYTE AXIS_PTS_X 2 UBYTE INDEX_INCR DIRECT FNC_VALUES 3 UWORD COLUMN_DIR DIRECT /end RECORD_LAYOUT '
        b'/begin CHARACTERISTIC C1 "" CURVE 0x800010 C 0 NO_COMPU_METHOD 0 65535 '
        b'/begin AXIS_DESCR STD_AXIS x NO_COMPU_METHOD 4 0 255 /end AXIS_DESCR /end CHARACTERISTIC '
        b"/end MODULE /end PROJECT\n"
    )
    parsed = asam_a2l.parse_a2l(raw)
    assert parsed.align_word == 2 and parsed.align_long == 2
    # count=2 -> 1 (count) + 2 (x) = 3 -> padded to 4 (0x14) for UWORD FNC_VALUES
    img = bytearray(0x40)
    img[0x10] = 2
    xml_out, meta = asam_a2l.convert_a2l_to_xdf(parsed, base_offset=0x800000, image=bytes(img))
    assert meta["converted_items"] == 1
    from guzzionboard import maps
    t = maps.XdfFile.from_string(xml_out).tables[0]
    assert t.embedded is not None and t.embedded.address == 0x14

    raw_ovr = raw.replace(b"S_REC_LAYOUT DAMOS", b"ALIGNMENT_WORD 1 S_REC_LAYOUT DAMOS ALIGNMENT_LONG 4")
    p2 = asam_a2l.parse_a2l(raw_ovr)
    assert p2.align_word == 1 and p2.align_long == 4


def test_asam_a2l_from_xdf_roundtrip_api_and_cli(tmp_path, monkeypatch):
    from guzzionboard import asam_a2l as a2l
    from guzzionboard import resources
    from guzzionboard.server_tune_tools import OfflineTuneToolsMixin

    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "home"))
    xdf_xml = '''<?xml version="1.0" encoding="utf-8"?>
<XDFFORMAT version="1.60">
  <XDFHEADER>
    <deftitle>Demo ECU</deftitle>
    <CATEGORY index="0x0" name="Fuel" />
    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x1000" name="Flash" />
  </XDFHEADER>
  <XDFCONSTANT uniqueid="0x1">
    <title>Rev Limit</title>
    <CATEGORYMEM index="0" category="1" />
    <EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x10" mmedelementsizebits="16" />
    <units>rpm</units>
    <decimalpl>0</decimalpl>
    <MATH equation="X*10+100"><VAR id="X" /></MATH>
  </XDFCONSTANT>
  <XDFTABLE uniqueid="0x2">
    <title>VE Main</title>
    <CATEGORYMEM index="0" category="1" />
    <XDFAXIS id="x" uniqueid="0x0">
      <EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x20" mmedelementsizebits="16" mmedcolcount="2" />
      <indexcount>2</indexcount>
      <units>rpm</units>
      <MATH equation="X*100"><VAR id="X" /></MATH>
    </XDFAXIS>
    <XDFAXIS id="y" uniqueid="0x0">
      <indexcount>2</indexcount>
      <LABEL index="0" value="10" />
      <LABEL index="1" value="80" />
      <units>%</units>
    </XDFAXIS>
    <XDFAXIS id="z">
      <EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x40" mmedelementsizebits="8" mmedrowcount="2" mmedcolcount="2" />
      <units>ms</units>
      <decimalpl>2</decimalpl>
      <MATH equation="X*0.25"><VAR id="X" /></MATH>
    </XDFAXIS>
  </XDFTABLE>
</XDFFORMAT>
'''
    xp = tmp_path / "demo.xdf"
    xp.write_text(xdf_xml, "utf-8")

    api = OfflineTuneToolsMixin()
    code, res = api.post_tools_asam_a2l({
        "action": "from-xdf", "path": str(xp), "project": "DEMO_PRJ", "base_offset": "0x80000",
    })
    assert code == 200, res
    assert res["exported_constants"] == 1 and res["exported_tables"] == 1
    assert res["axis_pts_count"] == 1 and res["groups"] == 1
    a2l_text = Path(res["a2l_path"]).read_text("utf-8")
    assert "ASAP2_VERSION 1 51" in a2l_text
    assert "0x80040" in a2l_text
    assert "FIX_AXIS_PAR_LIST 10 80" in a2l_text
    reparsed = a2l.parse_a2l(a2l_text.encode("utf-8"))
    assert len(reparsed.characteristics) == 2

    cli_out = tmp_path / "cli.a2l"
    proc = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "asam-a2l", "from-xdf", str(xp),
         "--base-offset", "0x80000", "--out", str(cli_out)],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0 and cli_out.is_file()

    # Non-linear table & multi-bit XDFFLAG are skipped transparently; single-bit XDFFLAG exports with BIT_MASK
    xdf_skip = xdf_xml.replace(
        "</XDFFORMAT>",
        '''  <XDFCONSTANT uniqueid="0x3"><title>NonLin</title>
    <EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x50" mmedelementsizebits="8" />
    <MATH equation="X*X"><VAR id="X" /></MATH></XDFCONSTANT>
  <XDFFLAG uniqueid="0x4"><title>FlagA</title>
    <EMBEDDEDDATA mmedaddress="0x51" mmedelementsizebits="8" /><mask>0x01</mask></XDFFLAG>
  <XDFFLAG uniqueid="0x5"><title>FlagMulti</title>
    <EMBEDDEDDATA mmedaddress="0x52" mmedelementsizebits="8" /><mask>0x03</mask></XDFFLAG>
</XDFFORMAT>''',
    )
    xp2 = tmp_path / "skip.xdf"
    xp2.write_text(xdf_skip, "utf-8")
    res2 = a2l.export_xdf_to_a2l(str(xp2))
    assert res2["exported_flags"] == 1 and res2["exported_items"] == 3 and res2["skipped_count"] == 2


def test_asam_a2l_record_layout_reserved_padding():
    from guzzionboard import asam_a2l as a2l
    from guzzionboard import maps

    src = '''ASAP2_VERSION 1 51
/begin PROJECT P ""
  /begin MODULE M ""
    /begin MOD_COMMON ""
      BYTE_ORDER MSB_LAST
      ALIGNMENT_BYTE 1
      ALIGNMENT_WORD 1
      ALIGNMENT_LONG 1
    /end MOD_COMMON
    /begin RECORD_LAYOUT RL_RES
      RESERVED 1 WORD
      AXIS_PTS_X 2 UBYTE INDEX_INCR DIRECT
      RESERVED 3 BYTE
      FNC_VALUES 4 UWORD ROW_DIR DIRECT
    /end RECORD_LAYOUT
    /begin RECORD_LAYOUT RL_BAD_RES
      RESERVED 1 QWORD
      FNC_VALUES 2 UBYTE ROW_DIR DIRECT
    /end RECORD_LAYOUT
    /begin CHARACTERISTIC C_RES "with padding"
      CURVE 0x100 RL_RES 0 NO_COMPU_METHOD 0 65535
      /begin AXIS_DESCR STD_AXIS NO_INPUT_QUANTITY NO_COMPU_METHOD 2 0 255 /end AXIS_DESCR
    /end CHARACTERISTIC
    /begin CHARACTERISTIC C_BAD "bad reserved"
      VALUE 0x200 RL_BAD_RES 0 NO_COMPU_METHOD 0 255
    /end CHARACTERISTIC
  /end MODULE
/end PROJECT
'''
    parsed = a2l.parse_a2l(src.encode("utf-8"))
    xdf_text, meta = a2l.convert_a2l_to_xdf(parsed)
    assert meta["converted_items"] == 1 and meta["skipped_count"] == 1
    xf = maps.XdfFile.from_string(xdf_text)
    tbl = xf.tables[0]
    # 0x100 + 2 (WORD) = 0x102 for 2x UBYTE axis -> +2 = 0x104 + 1 (BYTE) = 0x105 for Z
    assert tbl.x.embedded is not None and tbl.x.embedded.address == 0x102
    assert tbl.embedded is not None and tbl.embedded.address == 0x105


def test_asam_a2l_rejects_alternate_and_indirect_and_inherits_endian():
    from guzzionboard import asam_a2l as a2l
    from guzzionboard import maps

    src = '''ASAP2_VERSION 1 51
/begin PROJECT P "" /begin MODULE M ""
  /begin RECORD_LAYOUT RL_ALT
    AXIS_PTS_X 1 UBYTE INDEX_INCR DIRECT
    FNC_VALUES 2 UBYTE ALTERNATE_WITH_X DIRECT
  /end RECORD_LAYOUT
  /begin RECORD_LAYOUT RL_PTR
    FNC_VALUES 1 UBYTE ROW_DIR PWORD
  /end RECORD_LAYOUT
  /begin CHARACTERISTIC C_ALT "" CURVE 0x10 RL_ALT 0 NO_COMPU_METHOD 0 255
    /begin AXIS_DESCR STD_AXIS NO_INPUT_QUANTITY NO_COMPU_METHOD 2 0 255 /end AXIS_DESCR
  /end CHARACTERISTIC
  /begin CHARACTERISTIC C_PTR "" VALUE 0x20 RL_PTR 0 NO_COMPU_METHOD 0 255 /end CHARACTERISTIC
/end MODULE /end PROJECT'''
    _, meta = a2l.convert_a2l_to_xdf(a2l.parse_a2l(src.encode("utf-8")))
    assert meta["converted_items"] == 0 and meta["skipped_count"] == 2
    reasons = [s["reason"] for s in meta["skipped_items"]]
    assert any("ALTERNATE_WITH_X" in r for r in reasons)
    assert any("PWORD" in r for r in reasons)

    # Inherited lsbfirst="1" and contiguous explicit major_stride_bits (14 * 8 = 112)
    xdf_xml = '''<?xml version="1.0" encoding="utf-8"?>
<XDFFORMAT version="1.60">
  <XDFHEADER><deftitle>Inherit</deftitle>
    <DEFAULTS datasizeinbits="8" signed="0" lsbfirst="1" float="0" />
    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x100" name="Flash" />
  </XDFHEADER>
  <XDFTABLE uniqueid="0x1"><title>Packed</title>
    <XDFAXIS id="x"><indexcount>4</indexcount></XDFAXIS>
    <XDFAXIS id="y"><indexcount>2</indexcount></XDFAXIS>
    <XDFAXIS id="z"><EMBEDDEDDATA mmedaddress="0x10" mmedelementsizebits="16" mmedrowcount="2" mmedcolcount="4" mmedmajorstridebits="64" />
      <MATH equation="X"><VAR id="X" /></MATH></XDFAXIS>
  </XDFTABLE>
</XDFFORMAT>'''
    xf = maps.XdfFile.from_string(xdf_xml)
    assert xf.tables[0].embedded.is_contiguous() is True
    a2l_txt, am = a2l.convert_xdf_to_a2l(xf)
    assert am["exported_tables"] == 1
    assert "BYTE_ORDER MSB_LAST" in a2l_txt


def test_asam_a2l_bit_mask_roundtrip_and_guards():
    from guzzionboard import asam_a2l as a2l
    from guzzionboard import maps

    src = '''ASAP2_VERSION 1 51
/begin PROJECT P "" /begin MODULE M ""
  /begin MOD_COMMON "" BYTE_ORDER MSB_LAST /end MOD_COMMON
  /begin RECORD_LAYOUT RL_U8 FNC_VALUES 1 UBYTE ROW_DIR DIRECT /end RECORD_LAYOUT
  /begin RECORD_LAYOUT RL_U16 FNC_VALUES 1 UWORD ROW_DIR DIRECT /end RECORD_LAYOUT
  /begin RECORD_LAYOUT RL_F32 FNC_VALUES 1 FLOAT32_IEEE ROW_DIR DIRECT /end RECORD_LAYOUT
  /begin COMPU_METHOD CM_SC "" LINEAR "%6.2" "raw" COEFFS_LINEAR 2 0 /end COMPU_METHOD
  /begin CHARACTERISTIC F_ONE "bit2" VALUE 0x10 RL_U8 0 NO_COMPU_METHOD 0 1 BIT_MASK 0x04 /end CHARACTERISTIC
  /begin CHARACTERISTIC F_FULL "" VALUE 0x11 RL_U8 0 NO_COMPU_METHOD 0 255 BIT_MASK 0xFF /end CHARACTERISTIC
  /begin CHARACTERISTIC F_MULTI "" VALUE 0x12 RL_U8 0 NO_COMPU_METHOD 0 3 BIT_MASK 0x0C /end CHARACTERISTIC
  /begin CHARACTERISTIC F_SCALED "" VALUE 0x13 RL_U8 0 CM_SC 0 2 BIT_MASK 0x01 /end CHARACTERISTIC
  /begin CHARACTERISTIC F_FLT "" VALUE 0x14 RL_F32 0 NO_COMPU_METHOD 0 1 BIT_MASK 0x01 /end CHARACTERISTIC
  /begin CHARACTERISTIC F_ZERO "" VALUE 0x18 RL_U8 0 NO_COMPU_METHOD 0 1 BIT_MASK 0x00 /end CHARACTERISTIC
  /begin CHARACTERISTIC F_HI "" VALUE 0x1A RL_U16 0 NO_COMPU_METHOD 0 1 BIT_MASK 0x0200 /end CHARACTERISTIC
/end MODULE /end PROJECT'''
    xdf_xml, meta = a2l.convert_a2l_to_xdf(a2l.parse_a2l(src.encode("utf-8")))
    assert meta["converted_flags"] == 2 and meta["converted_items"] == 3 and meta["skipped_count"] == 4
    xf = maps.XdfFile.from_string(xdf_xml)
    assert len(xf.flags) == 2 and len(xf.constants) == 1
    by_title = {f.title: f for f in xf.flags}
    assert by_title["F_ONE"].mask == 0x04 and by_title["F_HI"].mask == 0x0200
    assert by_title["F_HI"].embedded.little_endian is True

    # Round-trip XDF -> A2L -> XDF preserves both flags and the constant
    a2l_out, em = a2l.convert_xdf_to_a2l(xf)
    assert em["exported_flags"] == 2 and em["exported_constants"] == 1 and em["exported_items"] == 3
    assert "BIT_MASK 0x4" in a2l_out and "BIT_MASK 0x200" in a2l_out
    xdf_rt, rm = a2l.convert_a2l_to_xdf(a2l.parse_a2l(a2l_out.encode("utf-8")))
    assert rm["converted_flags"] == 2 and rm["converted_items"] == 3
