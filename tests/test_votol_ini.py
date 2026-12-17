"""Offline unit, CLI, and HTTP tests for VOTOL EM-series 119-line ``.ini`` tools.

Uses purely synthetic 7 x 17-byte ``.ini`` buffers; zero upstream captures are bundled.
"""
from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from guzzionboard import resources
from guzzionboard import votol_ini as vi
from guzzionboard import votol_ini_tune as vit
from guzzionboard.__main__ import main as cli_main
from guzzionboard.server import Api


def _make_synthetic_ini(
    *,
    model_code: int = 20,  # EM-100
    bus_a: int = 65,
    phase_a: int = 150,
    start_a: int = 120,
    ebs: int = 20,
    reserved_p3_low: int = 0x05,
    reserved_p4_bit7: int = 0x80,
) -> bytes:
    """Build a valid synthetic 7 x 17-byte VOTOL EM ``.ini`` file."""
    pages = [bytearray(vi.PAYLOAD_LEN) for _ in range(vi.PAGE_COUNT)]
    # Page 1: identity, battery, currents, factory cal
    pages[0][0] = model_code
    pages[0][1] = 0x22  # brand=2, 72V idx=2
    pages[0][2:4] = (880).to_bytes(2, "big")   # 88.0 V OV
    pages[0][4:6] = (660).to_bytes(2, "big")   # 66.0 V SUV
    pages[0][6] = 10                           # 1.0 V variation
    pages[0][7:9] = (25).to_bytes(2, "big")    # regen 25 A
    pages[0][9:11] = phase_a.to_bytes(2, "big")
    pages[0][11:13] = (630).to_bytes(2, "big")  # 63.0 V UV
    pages[0][13:15] = (1490).to_bytes(2, "big")  # vol_cal (readonly)
    pages[0][15:17] = (81).to_bytes(2, "big")    # cur_cal (readonly)
    # Page 2: currents, gears, flags
    pages[1][0:2] = bus_a.to_bytes(2, "big")
    pages[1][2:5] = bytes([60, 80, 100])
    pages[1][5:7] = (1500).to_bytes(2, "big")
    pages[1][7:9] = (1000).to_bytes(2, "big")
    pages[1][9:11] = start_a.to_bytes(2, "big")
    pages[1][11] = 0x80 | 0x04  # soft_start_enable=True, default_gear=M
    pages[1][12] = 80
    pages[1][13] = 4
    # Page 3: motor, temps, flags with reserved bits, versions
    pages[2][0:2] = (-60).to_bytes(2, "big", signed=True)
    pages[2][2:5] = bytes([120, 140, 150])
    pages[2][5] = 0x35  # rise=5, fall=3
    pages[2][6] = 85
    pages[2][11] = 40
    pages[2][12] = reserved_p3_low  # bits 0..2 reserved; must survive flag edits
    pages[2][13] = 4
    pages[2][14] = ebs
    pages[2][15] = 60  # SW 0.60
    pages[2][16] = 31  # HW 0.31
    # Page 4: drive flags with reserved bit 7, current ratios, KI
    pages[3][0] = reserved_p4_bit7
    pages[3][5:7] = (1200).to_bytes(2, "big")
    pages[3][7:9] = bytes([50, 80])
    pages[3][10:12] = (350).to_bytes(2, "big")
    pages[3][12:14] = (150).to_bytes(2, "big")
    # Pages 5 & 6: distinct GPIO port & CAN bytes (all readonly)
    for i in range(vi.PAYLOAD_LEN):
        pages[4][i] = (0xA0 + i) & 0xFF
        pages[5][i] = (0x50 + i) & 0xFF
    pages[5][16] = 0x12
    # Page 7: throttle + launch + expert motor params
    pages[6][0:4] = bytes([55, 194, 37, 213])  # 1.2, 4.2, 0.81, 4.61 V
    pages[6][4:6] = bytes([50, 80])
    pages[6][6:8] = (100).to_bytes(2, "big")
    pages[6][8:10] = (120).to_bytes(2, "big")
    pages[6][10:17] = bytes([1, 2, 3, 4, 5, 6, 7])
    return vi.serialize_ini(pages)


def test_parse_serialize_and_wire_frame_helpers():
    assert len(vi.FIELDS) == 77
    assert sum(1 for f in vi.FIELDS if f.risk != "readonly") == 55

    raw = _make_synthetic_ini()
    img = vi.parse_ini(raw)
    assert len(img.pages) == 7
    assert vi.serialize_ini(img.pages) == raw

    # UTF-8 BOM and LF endings accepted
    bom_lf = b"\xef\xbb\xbf" + raw.replace(b"\r\n", b"\n")
    assert vi.parse_ini(bom_lf).payload_bytes == img.payload_bytes

    # Reject wrong line count, out-of-range int8, and non-numeric tokens
    with pytest.raises(ValueError, match="line count"):
        vi.parse_ini(b"0\r\n" * 118)
    with pytest.raises(ValueError, match="signed int8"):
        vi.parse_ini(b"128\r\n" + b"0\r\n" * 118)
    with pytest.raises(ValueError, match="signed integer"):
        vi.parse_ini(b"0x10\r\n" + b"0\r\n" * 118)

    # 24-byte page write frame XOR verification
    pf = vi.encode_page_frame(3, img.pages[2])
    assert len(pf) == 24 and vi.verify_frame(pf)
    bad = bytearray(pf)
    bad[22] ^= 0xFF
    assert not vi.verify_frame(bad)

    # Telemetry frame decoding (including XOR check)
    tf = bytes.fromhex("c0140d594200000000000000008400004bf000000107fb0d")
    assert vi.verify_frame(tf)
    dec = vi.decode_telemetry_frame(tf)
    assert dec["kind"] == "YB" and dec["fault_code"] == "0x00000084"
    assert set(dec["active_faults"]) == {"UNDER_VOLTAGE", "FOOTPLATE_ERR"}
    assert dec["gear"] == "M" and dec["state"] == "FAULT"
    assert dec["controller_temp_c"] == 25


def test_byte_preserving_edits_and_reserved_bits():
    raw = _make_synthetic_ini(reserved_p3_low=0x05, reserved_p4_bit7=0x80)
    before = vi.parse_ini(raw)

    res = vi.apply_edits(raw, [
        {"field": "ebs_ratio", "value": 35},
        {"field": "hhc_enable", "value": True},
        {"field": "cruise_enable", "value": True},
        {"field": "default_gear", "value": 2},
        {"field": "speed_fall", "value": 9},
        {"field": "moving_assist_ratio", "value": 25},
        {"field": "throttle_start_voltage", "value": 1.5},
    ])
    after = vi.parse_ini(res.output_bytes)
    assert res.changed_pages == (2, 3, 4, 7)
    # Untouched pages (1: cal/identity, 5 & 6: 16 GPIO ports + CAN) are bit-for-bit identical
    assert after.pages[0] == before.pages[0]
    assert after.pages[4] == before.pages[4]
    assert after.pages[5] == before.pages[5]
    # Reserved bits preserved alongside mutated flag bits
    assert after.pages[2][12] == (0x05 | 0x08)
    assert after.pages[3][0] == (0x80 | 0x08)
    # Nibble preserved: rise=5 kept, fall=9 set
    assert after.pages[2][5] == 0x95
    # default_gear H=0x02, soft_start_enable 0x80 preserved
    assert after.pages[1][11] == (0x80 | 0x02)
    # moving_assist round-trip and throttle encode
    assert vi.FIELDS_BY_KEY["moving_assist_ratio"].decode(after.pages) == 25
    assert 1.45 <= float(vi.FIELDS_BY_KEY["throttle_start_voltage"].decode(after.pages)) <= 1.55
    # Untouched expert motor params on page 7 unchanged
    assert after.pages[6][10:17] == before.pages[6][10:17]
    # All emitted page frames pass XOR check
    assert len(res.page_write_frames) == 4
    assert all(vi.verify_frame(bytes.fromhex(f["frame_hex"])) for f in res.page_write_frames)


def test_readonly_guards_invariants_and_factory_cap():
    raw = _make_synthetic_ini(bus_a=65, phase_a=150, start_a=120)
    for ro_key, val in (
        ("vol_cal", 1500),
        ("cur_cal", 80),
        ("sw_version", 1.0),
        ("model_code", 30),
        ("pole_pairs", 16),
        ("hall_shift_angle", 0),
        ("direction_rev", True),
        ("exchange_hall", True),
        ("exchange_phase", True),
        ("double_voltage", True),
        ("motor_r", 10),
    ):
        with pytest.raises(ValueError, match="read-only"):
            vi.apply_edits(raw, [{"field": ro_key, "value": val}])

    # Cross-field invariants
    with pytest.raises(ValueError, match="voltages"):
        vi.apply_edits(raw, [{"field": "under_voltage", "value": 70.0}])
    with pytest.raises(ValueError, match="gear speed"):
        vi.apply_edits(raw, [{"field": "low_speed_ratio", "value": 90}])
    with pytest.raises(ValueError, match="start_phase_current"):
        vi.apply_edits(raw, [{"field": "start_phase_current", "value": 160}])
    with pytest.raises(ValueError, match="temp limits"):
        vi.apply_edits(raw, [{"field": "over_temp", "value": 100}])

    # Factory current cap & model_code check
    ok_down = vi.apply_edits(raw, [{"field": "max_bus_current", "value": 55}], factory_data=raw)
    assert ok_down.changed_byte_count == 1
    with pytest.raises(ValueError, match="exceeds factory"):
        vi.apply_edits(raw, [{"field": "max_bus_current", "value": 70}], factory_data=raw)
    other_model = _make_synthetic_ini(model_code=30)
    with pytest.raises(ValueError, match="model_code"):
        vi.apply_edits(raw, [{"field": "ebs_ratio", "value": 25}], factory_data=other_model)


def test_cli_and_http_api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    src = tmp_path / "em100.ini"
    src.write_bytes(_make_synthetic_ini())
    src_sha = vi.parse_ini(src.read_bytes()).sha256

    assert cli_main(["votol-ini", "verify", str(src)]) == 0
    assert json.loads(capsys.readouterr().out)["verification"]["ok"] is True

    assert cli_main(["votol-ini", "inspect", str(src), "--ports", "--group", "current"]) == 0
    insp = json.loads(capsys.readouterr().out)
    assert len(insp["ports"]) == 16 and insp["identity"]["model_name"] == "EM-100"

    assert cli_main(["votol-ini", "inspect", str(src), "--editable-only", "--text"]) == 0
    assert "EM-100" in capsys.readouterr().out

    edits = [{"field": "ebs_ratio", "delta": 10}]
    out_ini = tmp_path / "tuned.ini"
    out_man = tmp_path / "tuned.json"
    assert cli_main([
        "votol-ini", "build", str(src), "--edits", json.dumps(edits),
        "--out", str(out_ini), "--manifest", str(out_man),
    ]) == 0
    assert out_ini.is_file() and out_man.is_file()
    capsys.readouterr()

    # Refuses in-place overwrite
    assert cli_main(["votol-ini", "build", str(src), "--edits", json.dumps(edits), "--out", str(src)]) == 2
    assert cli_main(["votol-ini", "diff", str(src), str(out_ini)]) == 0
    assert json.loads(capsys.readouterr().out)["changed_byte_count"] == 1

    api = Api.__new__(Api)
    st, prev = api.post_tools_votol_ini({"action": "preview", "path": str(src), "edits": edits})
    assert st == 200 and prev["writes_file"] is False and prev["changed_byte_count"] == 1
    st_bad, _ = api.post_tools_votol_ini({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": src_sha, "expected_output_sha256": prev["output_sha256"],
        "confirm": "NOPE",
    })
    assert st_bad == 400
    st_ok, built = api.post_tools_votol_ini({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": src_sha, "expected_output_sha256": prev["output_sha256"],
        "confirm": vit.CONFIRM_BUILD,
    })
    assert st_ok == 200 and built["writes_file"] is True
    if os.name == "posix":
        assert stat.S_IMODE(Path(built["output_path"]).stat().st_mode) == 0o600
    st_extra, _ = api.post_tools_votol_ini({"action": "verify", "path": str(src), "bogus": 1})
    assert st_extra == 400
