"""Synthetic tests for offline CANopen CiA 306 .dcf codec, workflow, CLI, and HTTP."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from guzzionboard import __main__ as cli_main
from guzzionboard import canopen_dcf as dcf
from guzzionboard import canopen_dcf_tune as dcft
from guzzionboard import resources
from guzzionboard.server import Api

SYNTH_DCF = (
    "[FileInfo]\r\n"
    "FileName=bike.dcf\r\n"
    "FileVersion=1\r\n"
    "EDSVersion=4.0\r\n"
    "Description=Synthetic\r\n"
    "\r\n"
    "[DeviceInfo]\r\n"
    "VendorName=BorgWarner (SEVCON)\r\n"
    "ProductName=Gen4\r\n"
    "VendorNumber=0x0000001e\r\n"
    "RevisionNumber=0x00010001\r\n"
    "\r\n"
    "[DeviceComissioning]\r\n"
    "NodeID=1\r\n"
    "Baudrate=500\r\n"
    "\r\n"
    "[1000]\r\n"
    "ParameterName=Device type\r\n"
    "ParameterValue=0x00020192\r\n"
    "ObjectType=7\r\n"
    "DataType=7\r\n"
    "AccessType=rw\r\n"
    "\r\n"
    "[1200sub1]\r\n"
    "ParameterName=SDO rx\r\n"
    "ParameterValue=$NODEID+0x600\r\n"
    "ObjectType=7\r\n"
    "DataType=7\r\n"
    "AccessType=rw\r\n"
    "\r\n"
    "[2870sub3]\r\n"
    "ParameterName=Max battery recharge current\r\n"
    "ParameterValue=0xfda8\r\n"
    "ObjectType=7\r\n"
    "DataType=3\r\n"
    "AccessType=rw\r\n"
    "LowLimit=-32768\r\n"
    "HighLimit=0\r\n"
    "DefaultValue=-100\r\n"
    ";SEVCONFIELD UNITS=A\r\n"
    ";SEVCONFIELD CATEGORY=BATTERY\r\n"
    "\r\n"
    "[4600]\r\n"
    "ParameterName=Mode select\r\n"
    "ParameterValue=1\r\n"
    "ObjectType=7\r\n"
    "DataType=5\r\n"
    "AccessType=rww\r\n"
    "LowLimit=0\r\n"
    "HighLimit=2\r\n"
    ";SEVCONFIELD 0=Eco\r\n"
    ";SEVCONFIELD 1=Sport\r\n"
    ";SEVCONFIELD SPLIT=1\r\n"
    ";SEVCONFIELD SCALING=999\r\n"
    "\r\n"
    "[5000sub2]\r\n"
    "ParameterName=Password Entry\r\n"
    "ParameterValue=0x0000\r\n"
    "ObjectType=7\r\n"
    "DataType=6\r\n"
    "AccessType=rw\r\n"
    "\r\n"
    "[5620]\r\n"
    "ParameterName=Configuration Checksum\r\n"
    "ParameterValue=0x1234\r\n"
    "ObjectType=7\r\n"
    "DataType=6\r\n"
    "AccessType=ro\r\n"
    ";SEVCONFIELD OBJECT=CONFIG_CHECKSUM\r\n"
    "\r\n"
    "[6076]\r\n"
    "ParameterName=Peak torque\r\n"
    "ParameterValue=0x000186a0\r\n"
    "ObjectType=7\r\n"
    "DataType=7\r\n"
    "AccessType=rw\r\n"
    "LowLimit=0\r\n"
    "HighLimit=2000000\r\n"
    "DefaultValue=25000\r\n"
    ";SEVCONFIELD SCALING=0.001\r\n"
    ";SEVCONFIELD UNITS=Nm\r\n"
    ";SEVCONFIELD ACCESS_LEVEL=4\r\n"
    ";SEVCONFIELD WRITE_IN_PREOPERATIONAL_ONLY=1\r\n"
    ";SEVCONFIELD DESCRIPTION=Peak motor torque \u2014 synthetic\r\n"
    ";SEVCONFIELD CATEGORY=CONFIGURATION\r\n"
    "\r\n"
    "[6077]\r\n"
    "ParameterName=Motor label\r\n"
    "ParameterValue=PMAC\r\n"
    "ObjectType=7\r\n"
    "DataType=9\r\n"
    "AccessType=rw\r\n"
    "\r\n"
    "[6080sub0]\r\n"
    "ParameterName=Number of entries\r\n"
    "ParameterValue=0x02\r\n"
    "ObjectType=7\r\n"
    "DataType=5\r\n"
    "AccessType=rw\r\n"
    "\r\n"
    "[6081]\r\n"
    "ParameterName=Flag locked\r\n"
    "ParameterValue=0x01\r\n"
    "ObjectType=7\r\n"
    "DataType=1\r\n"
    "AccessType=rw\r\n"
    "ObjFlags=0x1\r\n"
    "\r\n"
    "[6082]\r\n"
    "ParameterName=Bool enable\r\n"
    "ParameterValue=0x01\r\n"
    "ObjectType=7\r\n"
    "DataType=1\r\n"
    "AccessType=rw\r\n"
    "\r\n"
    "[6090]\r\n"
    "ParameterName=Record head\r\n"
    "ObjectType=9\r\n"
    "\r\n"
    "[1800sub2]\r\n"
    "ParameterName=TPDO type\r\n"
    "ParameterValue=0x01\r\n"
    "ObjectType=7\r\n"
    "DataType=5\r\n"
    "AccessType=rw\r\n"
).encode("utf-8")


def test_parse_inspect_verify_and_normalize() -> None:
    assert dcf.normalize_object_id("6076") == "6076"
    assert dcf.normalize_object_id("0x6076") == "6076"
    assert dcf.normalize_object_id("2870:3") == "2870sub3"
    assert dcf.normalize_object_id("4611sub0a") == "4611subA"
    for bad in ("", "xyz", "1:2:3", "10000:0", "2870:zz"):
        with pytest.raises(dcf.CanopenDcfError):
            dcf.normalize_object_id(bad)

    info = dcf.inspect_dcf(SYNTH_DCF, object_id="6076")
    assert info["family"] == "sevcon-gen4"
    assert info["line_ending"] == "crlf"
    assert info["ok"] is True
    assert info["hardware_tested"] is False
    obj = info["objects"][0]
    assert obj["raw"] == 100000
    assert obj["scaled"] == 100.0
    assert obj["units"] == "Nm"
    assert obj["access_level"] == 4
    assert "synthetic" in obj["description"]
    assert len(obj["warnings"]) == 2

    # SPLIT stops top-level SCALING inheritance
    m = dcf.inspect_dcf(SYNTH_DCF, object_id="4600")["objects"][0]
    assert m["scaling"] is None
    assert m["enum_label"] == "Sport"

    # Two's-complement signed hex
    s = dcf.inspect_dcf(SYNTH_DCF, object_id="2870sub3")["objects"][0]
    assert s["raw"] == -600

    # Filters + text formatting
    all_info = dcf.inspect_dcf(SYNTH_DCF, editable_only=True, category="battery", search="recharge")
    assert [o["id"] for o in all_info["objects"]] == ["2870sub3"]
    assert "CANopen DCF" in dcf.format_inspect_text(dcf.inspect_dcf(SYNTH_DCF))

    v = dcf.verify_dcf(SYNTH_DCF)
    assert v["ok"] is True
    assert v["out_of_limit_count"] == 0


def test_edits_roundtrip_and_guards() -> None:
    meta, noop = dcf.apply_dcf_edits(SYNTH_DCF, [])
    assert noop == SYNTH_DCF
    assert meta["payload_identical_to_source"] is True

    meta, edited = dcf.apply_dcf_edits(
        SYNTH_DCF,
        [
            {"id": "6076", "value": 150.0},
            {"id": "2870:3", "raw": -500},
            {"id": "4600", "raw": 2},
            {"id": "6082", "raw": 0},
            {"id": "1800sub2", "raw": 254},
        ],
    )
    assert b"ParameterValue=0x000249f0\r\n" in edited
    assert b"ParameterValue=0xfe0c\r\n" in edited
    assert b"ParameterValue=2\r\n" in edited
    assert b"ParameterValue=0x00\r\n" in edited
    assert b"ParameterValue=0xfe\r\n" in edited
    assert any("1800sub2" in w for w in meta["warnings"])

    diff = dcf.diff_dcf(SYNTH_DCF, edited)
    assert diff["changed_count"] == 5
    assert diff["identical_bytes"] is False

    # Round-trip back is byte-identical
    _, back = dcf.apply_dcf_edits(
        edited,
        [
            {"id": "6076", "raw": 100000},
            {"id": "2870sub3", "raw": -600},
            {"id": "4600", "raw": 1},
            {"id": "6082", "raw": 1},
            {"id": "1800sub2", "raw": 1},
        ],
    )
    assert back == SYNTH_DCF

    # Read-only objects rejected
    for ro_id in ("1000", "1200sub1", "5000sub2", "5620", "6077", "6080sub0", "6081", "6090"):
        with pytest.raises(dcf.CanopenDcfError):
            dcf.apply_dcf_edits(SYNTH_DCF, [{"id": ro_id, "raw": 1}])

    # Bounds / typing / duplicates / hash mismatch rejected
    for bad in (
        [{"id": "6076", "raw": -1}],
        [{"id": "6076", "raw": 2000001}],
        [{"id": "2870sub3", "raw": 1}],
        [{"id": "6082", "raw": 2}],
        [{"id": "6076", "raw": True}],
        [{"id": "4600", "value": 1.0}],
        [{"id": "6076", "raw": 1, "value": 1.0}],
        [{"id": "6076", "raw": 1}, {"id": "0x6076", "raw": 2}],
        [{"id": "9999", "raw": 1}],
        [{"id": "6076", "raw": 1, "extra": 2}],
    ):
        with pytest.raises(dcf.CanopenDcfError):
            dcf.apply_dcf_edits(SYNTH_DCF, bad)  # type: ignore[arg-type]

    with pytest.raises(dcf.CanopenDcfError):
        dcf.apply_dcf_edits(SYNTH_DCF, [], expected_source_sha256="0" * 64)


def test_parse_errors_and_families() -> None:
    for bad in (b"", b"\x00abc", b"[FileInfo]\nFileVersion=1\n", b"[FileInfo]\n[DeviceInfo]\n"):
        with pytest.raises(dcf.CanopenDcfError):
            dcf.parse_dcf(bad)

    curtis = (
        b"[FileInfo]\n[DeviceInfo]\nVendorName=Curtis Instruments\n"
        b"[2000]\nParameterName=Speed\nParameterValue=0x0A\nDataType=5\nAccessType=rw\n"
        b"LowLimit=0\nHighLimit=100\n"
        b"[2001]\nParameterName=Gain\nParameterValue=1.5\nDataType=8\nAccessType=rw\n"
    )
    doc = dcf.parse_dcf(curtis)
    assert doc.family == "curtis-canopen"
    assert doc.by_id["2001"].raw_value == 1.5
    assert not doc.by_id["2001"].editable
    _, ed = dcf.apply_dcf_edits(curtis, [{"id": "2000", "raw": 15}])
    assert b"ParameterValue=0x0F\n" in ed

    # Generic + Latin-1 + duplicate/bad hex/out-of-limit
    bad_dcf = (
        b"[FileInfo]\n[DeviceInfo]\nVendorName=Other\n"
        b"[2000]\nParameterName=Caf\xe9\nParameterValue=0x1FF\nDataType=5\nAccessType=rw\nLowLimit=10\nHighLimit=20\n"
        b"[2000]\nParameterName=Dup\nParameterValue=1\nDataType=5\nAccessType=rw\n"
    )
    doc2 = dcf.parse_dcf(bad_dcf)
    assert doc2.family == "canopen-cia306"
    assert doc2.encoding == "latin-1"
    assert len(doc2.errors) >= 2
    assert dcf.verify_dcf(bad_dcf)["ok"] is False
    with pytest.raises(dcf.CanopenDcfError):
        dcf.apply_dcf_edits(bad_dcf, [])


def test_tune_cli_and_http(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    src = tmp_path / "bike.dcf"
    src.write_bytes(SYNTH_DCF)
    out = tmp_path / "bike_out.dcf"
    man = tmp_path / "bike_out.json"
    edits_json = json.dumps([{"id": "6076", "value": 150.0}])

    assert cli_main.main(["canopen-dcf", "verify", str(src)]) == 0
    assert cli_main.main(["canopen-dcf", "inspect", str(src), "--text"]) == 0
    assert cli_main.main(["canopen-dcf", "build", str(src), "--edits", edits_json]) == 0
    assert cli_main.main(["canopen-dcf", "build", str(src), "--edits", edits_json, "--out", str(out), "--manifest", str(man)]) == 0
    assert out.is_file() and man.is_file()
    assert cli_main.main(["canopen-dcf", "diff", str(src), str(out)]) == 0
    # In-place overwrite refused
    assert cli_main.main(["canopen-dcf", "build", str(src), "--edits", edits_json, "--out", str(src)]) == 2
    assert cli_main.main(["canopen-dcf", "build", str(src), "--edits", "not-json"]) == 2
    capsys.readouterr()

    api = Api.__new__(Api)
    st, body = api.post_tools_canopen_dcf({"action": "preview", "path": str(src), "edits": [{"id": "6076", "value": 150.0}]})
    assert st == 200
    st, _ = api.post_tools_canopen_dcf({"action": "inspect", "path": str(src), "object_id": "6076"})
    assert st == 200
    st, _ = api.post_tools_canopen_dcf({"action": "verify", "path": str(src)})
    assert st == 200
    st, _ = api.post_tools_canopen_dcf({"action": "diff", "path_a": str(src), "path_b": str(out)})
    assert st == 200
    # Bad confirm / unknown action / extra field
    assert api.post_tools_canopen_dcf({"action": "bogus"})[0] == 400
    assert api.post_tools_canopen_dcf({"action": "verify", "path": str(src), "x": 1})[0] == 400
    assert api.post_tools_canopen_dcf({"action": "build", "path": str(src), "edits": [{"id": "6076", "value": 150.0}], "expected_source_sha256": body["source_sha256"], "expected_output_sha256": body["output_sha256"], "confirm": "WRONG"})[0] == 400
    st, built = api.post_tools_canopen_dcf({
        "action": "build",
        "path": str(src),
        "edits": [{"id": "6076", "value": 150.0}],
        "expected_source_sha256": body["source_sha256"],
        "expected_output_sha256": body["output_sha256"],
        "confirm": dcft.CONFIRM_BUILD,
    })
    assert st == 200
    assert Path(built["output_path"]).is_file()
    assert Path(built["manifest_path"]).is_file()

    # Tune wrapper edge guards & rollback
    with pytest.raises(ValueError):
        dcft.inspect_dcf_file(str(src), category=123)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        dcft.inspect_dcf_file(str(src), editable_only="yes")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        dcft.preview_dcf_build(str(src), [], expected_source_sha256=123)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        dcft.export_dcf_build(str(src), [], expected_source_sha256=body["source_sha256"], expected_output_sha256=body["output_sha256"], confirm=dcft.CONFIRM_BUILD)
    with pytest.raises(ValueError):
        dcft.export_dcf_build(str(src), [{"id": "6076", "raw": 100000}], expected_source_sha256="", expected_output_sha256="x", confirm=dcft.CONFIRM_BUILD)
    with pytest.raises(ValueError):
        dcft.export_dcf_build(str(src), [{"id": "6076", "raw": 100000}], expected_source_sha256=body["source_sha256"], expected_output_sha256="", confirm=dcft.CONFIRM_BUILD)
    with pytest.raises(ValueError):
        dcft.export_dcf_build(str(src), [{"id": "6076", "raw": 100000}], expected_source_sha256=body["source_sha256"], expected_output_sha256=body["source_sha256"], confirm=dcft.CONFIRM_BUILD)
    with pytest.raises(ValueError):
        dcft.export_dcf_build(str(src), [{"id": "6076", "value": 150.0}], expected_source_sha256=body["source_sha256"], expected_output_sha256="0" * 64, confirm=dcft.CONFIRM_BUILD)
    with pytest.raises(ValueError):
        dcft.write_dcf_file(str(src), str(tmp_path / "x.dcf"), [], manifest_path=str(src))
    dcft.write_dcf_file(str(src), str(tmp_path / "noman.dcf"), [])

