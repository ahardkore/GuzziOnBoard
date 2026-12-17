"""Tests for the clean-room aRacer RC X-series offline tune editor (aracer-amx)."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import stat
from pathlib import Path

import pytest

from guzzionboard import aracer_amx as amx
from guzzionboard import aracer_amx_tune as amxt
from guzzionboard import server
from guzzionboard.__main__ import main as cli_main
from guzzionboard.server import Api

SYNTH_XML = """<?xml version="1.0" encoding="UTF-8"?><AMC_File>\r
<MAP_Type>AMX</MAP_Type>\r
<V_Code>1</V_Code>\r
<C_Code>7</C_Code>\r
<A_Code>1</A_Code>\r
<Table_ID>00_00_138_01</Table_ID>\r
<LastSaveTime>2026-01-01 00:00:00</LastSaveTime>\r
<CarNote>Synthetic test &amp; note</CarNote>\r
<IO_Config>\r
0,0,\r
</IO_Config>\r
<TableValue>\r
<Table name="Fuel_Main" absid="1">\r
100,105,110,\r
102,107,112,\r
</Table>\r
<Table name="RPM_Axis" absid="2">\r
1000,3000,2500,\r
</Table>\r
<Table name="Spark_Main" absid="4">\r
40,45,50,\r
42,47,52,\r
</Table>\r
<Table name="Rev_Limit" absid="5">\r
10500,\r
</Table>\r
<Table name="User_Switch" absid="7">\r
1,\r
</Table>\r
<Table name="Cal_Eeprom" absid="8">\r
12,34,\r
</Table>\r
<Table name="O2_Closed_Loop_Enable" absid="9">\r
1,\r
</Table>\r
</TableValue>\r
<CAMSHAFT mode="1"/>\r
<AccessoryInfo><SYMGU c_version="2" visible="1">\r
<TableValue>\r
<Table name="MGU_Gain" absid="3">\r
50,60,\r
</Table>\r
</TableValue>\r
</SYMGU></AccessoryInfo>\r
</AMC_File>\r
"""

SYNTH_CF_FULL = """<?xml version="1.0" encoding="utf-8"?>
<ECUControlFile>
<ControlFileSerial sn="42"/>
<Parameters>
<Tab name="Fuel_Main" absid="1"><Tinf>1,3,2,1,0,0,Dyna-2-RPM,LOAD-1,200,0,1,1,0,_,%,Fuel_Cal,0,_,_,_,_,_,_,_,_,_</Tinf>
<Ver c_version="7" status="Enable"><Model name="M" mid="10">1</Model></Ver>
</Tab>
<Tab name="RPM_Axis" absid="2"><Tinf>2,3,0,2,0,0,0,0,16000,0,100,1,0,_,rpm,Fuel_Cal,0,_,_,_,_,_,_,_,_,_</Tinf>
<Ver c_version="7" status="Enable"><Model name="M" mid="10">1</Model></Ver>
</Tab>
<Tab name="Spark_Main" absid="4"><Tinf>4,3,2,1,0,0,Dyna-2-RPM,LOAD-1,60,-10,0.5,2,20,_,deg,SA_Cal,1,_,_,_,_,_,_,_,_,_</Tinf>
<Ver c_version="7" status="Enable"><Model name="M" mid="10">1</Model></Ver>
</Tab>
<Tab name="Rev_Limit" absid="5"><Tinf>5,0,0,2,0,0,0,0,16000,3000,100,1,0,_,rpm,RPM_Limiter,0,_,_,_,_,_,_,_,_,_</Tinf>
<Ver c_version="7" status="Enable"><Model name="M" mid="10">1</Model></Ver>
</Tab>
<Tab name="User_Switch" absid="7"><Tinf>7,0,0,1,0,0,0,0,1,0,1,1,0,_,_,Sys_Cal,0,_,_,_,_,_,_,_,_,_</Tinf>
<Ver c_version="7" status="Enable"><Model name="M" mid="10">1</Model></Ver>
</Tab>
<Tab name="Cal_Eeprom" absid="8"><Tinf>8,2,0,1,0,0,0,0,255,0,1,1,0,_,_,EEPROM,0,_,_,_,_,_,_,_,_,_</Tinf>
<Ver c_version="7" status="Enable"><Model name="M" mid="10">1</Model></Ver>
</Tab>
<Tab name="O2_Closed_Loop_Enable" absid="9"><Tinf>9,0,0,1,0,0,0,0,1,0,1,1,0,_,_,Closed_Loop_Fuel,0,_,_,_,_,_,_,_,_,_</Tinf>
<Ver c_version="7" status="Enable"><Model name="M" mid="10">1</Model></Ver>
</Tab>
</Parameters>
</ECUControlFile>
"""

SYNTH_CF_COMPACT = """<ECUControlFile><ControlFileSerial sn="9"/><Parameters>
<Tab n="Fuel_Main" id="1"><D>1,3,2,1,0,0,0,0,200,0,1,1,0,_,%,Fuel_Cal,0,_,_,_,_,_,_,_,_,_</D><V c="7" st="Enable">10-2,11-3</V></Tab>
</Parameters></ECUControlFile>"""

SYNTH_SCALES = """<TableScale><Version>1</Version>
<LOAD><scale size="2" value="20,80">LOAD-1</scale></LOAD>
</TableScale>"""


def test_nist_aes128_cbc_and_rfc6070_pbkdf2():
    # NIST SP 800-38A F.2.1 / F.2.2 (CBC-AES128)
    key = bytes.fromhex("2b7e151628aed2a6abf7158809cf4f3c")
    iv = bytes.fromhex("000102030405060708090a0b0c0d0e0f")
    pt = bytes.fromhex(
        "6bc1bee22e409f96e93d7e117393172aae2d8a571e03ac9c9eb76fac45af8e51"
        "30c81c46a35ce411e5fbc1191a0a52eff69f2445df4f9b17ad2b417be66c3710"
    )
    ct = bytes.fromhex(
        "7649abac8119b246cee98e9b12e9197d5086cb9b507219ee95db113a917678b2"
        "73bed6b8e3c1743b7116e69e222295163ff1caa1681fac09120eca307586e1a7"
    )
    assert amx.aes128_cbc_encrypt(key, iv, pt, padding=False) == ct
    assert amx.aes128_cbc_decrypt(key, iv, ct, padding=False) == pt
    # PKCS#7 round-trip across block-aligned and non-aligned lengths
    for n in (0, 1, 15, 16, 17, 32):
        msg = bytes((i * 7 + 3) & 0xFF for i in range(n))
        enc = amx.aes128_cbc_encrypt(key, iv, msg, padding=True)
        assert len(enc) % 16 == 0 and len(enc) > len(msg)
        assert amx.aes128_cbc_decrypt(key, iv, enc, padding=True) == msg
    # RFC 6070 parity via PBKDF2-HMAC-SHA1
    k, derived_iv = amx.derive_container_key("password", "salt")
    assert len(k) == 16 and len(derived_iv) == 16
    assert (k + derived_iv).hex() == hashlib.pbkdf2_hmac("sha1", b"password", b"salt", 1000, 32).hex()


def test_encrypted_container_bom_whitespace_and_secret_non_leak():
    secret_k1 = "SUPER_SECRET_KEY_ONE_999"
    secret_k2 = "SUPER_SECRET_KEY_TWO_888"
    raw_enc = amx.encode_container(SYNTH_XML, encrypt=True, key1=secret_k1, key2=secret_k2, had_bom=True)
    assert b"\n" not in raw_enc
    # Wrap with BOM and whitespace on decrypt
    wrapped = b"\xef\xbb\xbf  " + raw_enc[:40] + b"\r\n" + raw_enc[40:] + b"\n"
    text, was_enc, had_bom = amx.decode_container(wrapped, key1=secret_k1, key2=secret_k2)
    assert was_enc and had_bom and text == SYNTH_XML

    # Missing or wrong keys never echo secret values
    with pytest.raises(amx.AracerAmxError, match="no keys are bundled"):
        amx.decode_container(raw_enc)
    with pytest.raises(amx.AracerAmxError) as exc_info:
        amx.decode_container(raw_enc, key1="WRONG_KEY_ABC", key2="WRONG_KEY_XYZ")
    assert "WRONG_KEY_ABC" not in str(exc_info.value)
    assert "WRONG_KEY_XYZ" not in str(exc_info.value)
    assert secret_k1 not in str(exc_info.value)
    assert secret_k2 not in str(exc_info.value)


def test_parse_platforms_compact_defs_symgu_and_conversion():
    assert len(amx.PLATFORMS) == 7
    defs = amx.parse_definitions(SYNTH_CF_FULL)
    scales = amx.parse_scale_data(SYNTH_SCALES)
    assert defs.serial == "42"
    compact = amx.parse_definitions(SYNTH_CF_COMPACT)
    assert compact.tables[1].level(7, 10) == 2 and compact.tables[1].level(7, 11) == 3

    # 138 = 0x80 | 10 -> model_id=10, is_300kpa=True
    info = amx.inspect_tune(SYNTH_XML.encode("utf-8"), "/tmp/s.amx", table="Spark_Main", definitions=defs, scales=scales)
    assert info["header"]["model_id"] == 10 and info["header"]["is_300kpa"] is True
    assert info["header"]["car_note"] == "Synthetic test & note"
    assert info["header"]["symgu"]["id_offset"] == amx.SYMGU_ID_OFFSET
    assert any(t["abs_id"] == 2563 and t["attached"] for t in info["tables"])
    assert info["header"]["camshaft"] == {"mode": "1"}

    sp = next(t for t in info["tables"] if t["name"] == "Spark_Main")
    assert sp["physical_grid"] == [[10.0, 12.5, 15.0], [11.0, 13.5, 16.0]]
    # Dynamic RPM axis [1000, 3000, 2500] truncates before first decrease
    assert sp["x_axis"]["values"] == [1000.0, 3000.0]
    assert sp["x_axis"]["truncated_monotonic"] is True
    assert sp["y_axis"]["values"] == [20.0, 80.0]
    assert "aRacer S3" in amx.format_report(info)

    # Round-half-away-from-zero vs banker's rounding
    assert amx.raw_to_physical(5, 2.0, 0.0, min_val=-100.0, max_val=100.0, decimals=0) == 3.0
    assert amx.raw_to_physical(15, 2.0, 20.0, min_val=-100.0, max_val=100.0, decimals=0) == -3.0
    assert amx.physical_to_raw(2.5, 1.0, 0.0, min_val=0.0, max_val=10.0, raw_max=255) == 2

    # All 7 platforms accepted; unknown MAP_Type refused
    for spec in amx.PLATFORMS:
        for mt in spec.map_types:
            mod = SYNTH_XML.replace("<MAP_Type>AMX</MAP_Type>", f"<MAP_Type>{mt}</MAP_Type>").encode("utf-8")
            assert amx.verify_tune(mod)["platform"] == spec.code
    bad_mt = SYNTH_XML.replace("<MAP_Type>AMX</MAP_Type>", "<MAP_Type>NOPE</MAP_Type>").encode("utf-8")
    assert not amx.verify_tune(bad_mt)["ok"]


def test_safety_guards_and_span_preserving_edits():
    raw = SYNTH_XML.encode("utf-8")
    defs = amx.parse_definitions(SYNTH_CF_FULL)

    # No-op is byte-identical
    assert amx.apply_edits(raw, []).output_bytes == raw

    # XXE / DOCTYPE / ENTITY / stylesheet refused (plaintext and encrypted)
    for bad in (
        b'<!DOCTYPE foo><AMC_File/>',
        b'<!ENTITY x "y"><AMC_File/>',
        b'<?xml-stylesheet type="text/xsl" href="x"?><AMC_File/>',
    ):
        with pytest.raises(amx.AracerAmxError):
            amx.decode_container(bad)
        enc_bad = base64.b64encode(
            amx.aes128_cbc_encrypt(*amx.derive_container_key("k1", "k2"), bad)
        )
        with pytest.raises(amx.AracerAmxError):
            amx.decode_container(enc_bad, key1="k1", key2="k2")

    # EEPROM, Option/switch arithmetic, emissions/closed-loop switch, and bounds refused
    with pytest.raises(amx.AracerAmxError, match="EEPROM"):
        amx.apply_edits(raw, [{"kind": "cell", "table": "Cal_Eeprom", "col": 0, "raw": 99}], definitions=defs)
    with pytest.raises(amx.AracerAmxError, match="option/switch"):
        amx.apply_edits(raw, [{"kind": "scale", "table": "User_Switch", "pct": 10}], definitions=defs)
    with pytest.raises(amx.AracerAmxError, match="emissions/closed-loop"):
        amx.apply_edits(raw, [{"kind": "cell", "table": "O2_Closed_Loop_Enable", "raw": 0}], definitions=defs)
    with pytest.raises(amx.AracerAmxError, match="emissions/closed-loop"):
        amx.apply_edits(raw, [{"kind": "cell", "table": "O2_Closed_Loop_Enable", "raw": 0}])
    with pytest.raises(amx.AracerAmxError, match="outside ControlFile"):
        amx.apply_edits(raw, [{"kind": "cell", "table": "Rev_Limit", "value": 25000}], definitions=defs)
    with pytest.raises(amx.AracerAmxError, match="exceeds"):
        amx.apply_edits(raw, [{"kind": "scale", "table": "Fuel_Main", "pct": 30.0}], definitions=defs)

    # Surgical edit preserves CRLF & untouched spans verbatim
    res = amx.apply_edits(
        raw,
        [
            {"kind": "scale", "table": "Fuel_Main", "pct": 10.0},
            {"kind": "offset", "table": "Spark_Main", "delta": -2.0},
            {"kind": "cell", "table": "Rev_Limit", "value": 11000},
        ],
        definitions=defs,
        last_save_time="2026-12-16 09:30:00",
    )
    assert res.changed_tables == 3 and res.changed_cells == 13
    out_s = res.output_bytes.decode("utf-8")
    assert "\r\n" in out_s and "<LastSaveTime>2026-12-16 09:30:00</LastSaveTime>" in out_s
    assert "<Table name=\"Cal_Eeprom\" absid=\"8\">\r\n12,34,\r\n</Table>" in out_s
    assert "<AccessoryInfo><SYMGU" in out_s

    d = amx.diff_tunes(raw, res.output_bytes, definitions=defs)
    assert len(d["changed_tables"]) == 3
    assert "last_save_time" in d["header_diffs"]


def test_cli_and_http_api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys):
    assert server.ROUTES_POST["/api/tools/aracer-amx"] == "post_tools_aracer_amx"
    monkeypatch.setenv("GUZZIONBOARD_DATA_DIR", str(tmp_path / "data"))
    k1, k2 = "CLI_K1_SECRET", "CLI_K2_SECRET"
    src = tmp_path / "demo.amx"
    cf = tmp_path / "cf.xml"
    sd = tmp_path / "scale.xml"
    enc_raw = amx.encode_container(SYNTH_XML, encrypt=True, key1=k1, key2=k2)
    src.write_bytes(enc_raw)
    cf.write_text(SYNTH_CF_FULL, encoding="utf-8")
    sd.write_text(SYNTH_SCALES, encoding="utf-8")
    src_sha = hashlib.sha256(enc_raw).hexdigest()

    monkeypatch.setenv("ARACER_KEY1", k1)
    monkeypatch.setenv("ARACER_KEY2", k2)
    assert cli_main(["aracer-amx", "verify", str(src), "--control-file", str(cf), "--scale-data", str(sd)]) == 0
    assert cli_main(["aracer-amx", "inspect", str(src), "--control-file", str(cf), "--text"]) == 0
    out_txt = capsys.readouterr().out
    assert k1 not in out_txt and k2 not in out_txt

    edits = [{"kind": "cell", "table": "Rev_Limit", "value": 11200}]
    out_amx, out_man = tmp_path / "tuned.amx", tmp_path / "tuned.json"
    assert cli_main([
        "aracer-amx", "build", str(src), "--control-file", str(cf),
        "--edits", json.dumps(edits), "--out", str(out_amx), "--manifest", str(out_man),
    ]) == 0
    # Refuses in-place overwrite
    assert cli_main(["aracer-amx", "build", str(src), "--edits", json.dumps(edits), "--out", str(src)]) == 2
    assert cli_main(["aracer-amx", "diff", str(src), str(out_amx)]) == 0
    man_text = out_man.read_text(encoding="utf-8")
    assert k1 not in man_text and k2 not in man_text

    api = Api.__new__(Api)
    st, prev = api.post_tools_aracer_amx({
        "action": "preview", "path": str(src), "control_file": str(cf),
        "edits": edits, "key1": k1, "key2": k2,
    })
    assert st == 200 and not prev["writes_file"]
    st2, built = api.post_tools_aracer_amx({
        "action": "build", "path": str(src), "control_file": str(cf),
        "edits": edits, "key1": k1, "key2": k2,
        "expected_source_sha256": src_sha, "expected_output_sha256": prev["output_sha256"],
        "confirm": amxt.CONFIRM_BUILD,
    })
    assert st2 == 200 and built["writes_file"]
    assert k1 not in json.dumps(built) and k2 not in json.dumps(built)
    if os.name == "posix":
        assert stat.S_IMODE(Path(built["output_path"]).stat().st_mode) == 0o600
    # Unknown field rejected
    st3, _ = api.post_tools_aracer_amx({"action": "verify", "path": str(src), "bogus": 1})
    assert st3 == 400
