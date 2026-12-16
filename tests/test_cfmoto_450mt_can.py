"""Tests for CFMoto 450MT/Ibex CAN broadcast decoder, UDS DTC helper, and catalog wiring."""
from __future__ import annotations

import json
import random
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest

from guzzionboard import canlog, harley_hdlan_listen, tune_readiness
from guzzionboard import cfmoto_450mt_can as cf
from guzzionboard.canlog import CanFrame
from guzzionboard.catalog import load_catalog

ROOT = Path(__file__).resolve().parents[1]


def _extract_dbc(data: bytes, start: int, length: int, byte_order: int) -> int:
    """Independent DBC unsigned bit extractor (byte_order 1=Intel LE, 0=Motorola BE sawtooth)."""
    if byte_order == 1:
        val = 0
        for i in range(length):
            bit_pos = start + i
            bit = (data[bit_pos // 8] >> (bit_pos % 8)) & 1
            val |= bit << i
        return val
    if byte_order == 0:
        val = 0
        b = start // 8
        bit_in_byte = start % 8
        for _ in range(length):
            val = (val << 1) | ((data[b] >> bit_in_byte) & 1)
            if bit_in_byte == 0:
                b += 1
                bit_in_byte = 7
            else:
                bit_in_byte -= 1
        return val
    raise AssertionError(byte_order)


# Every signal specification copied from embeduin/450mt_dbc@09a438979609 (50 signals).
# Tuple: (key, start, length, byte_order, scale, offset, kind)
DBC_SPECS: dict[int, list[tuple[str, int, int, int, float, float, str]]] = {
    0x110: [
        ("checksum_raw", 0, 8, 1, 1, 0, "int"),
        ("counter", 8, 4, 1, 1, 0, "int"),
        ("rpm_candidate", 16, 8, 1, 64, 0, "int"),
        ("engine_temp_c_candidate", 32, 8, 1, 0.75, -48.0, "float"),
        ("fuel_rate_ul_s_candidate", 47, 16, 0, 1, 0, "int"),
        ("side_stand_up_candidate", 59, 1, 1, 1, 0, "bool"),
        ("clutch_lever_pressed_candidate", 61, 1, 1, 1, 0, "bool"),
        ("neutral_selected_candidate", 63, 1, 1, 1, 0, "bool"),
    ],
    0x111: [
        ("checksum_raw", 0, 8, 1, 1, 0, "int"),
        ("throttle_pct_candidate", 8, 8, 1, 0.5, 0, "float"),
        ("voltage_v_candidate", 48, 8, 1, 0.1, 0, "r1"),
        ("counter", 57, 4, 1, 1, 0, "int"),
    ],
    0x120: [
        ("gear_candidate", 40, 4, 1, 1, 0, "int"),
        ("counter", 52, 4, 1, 1, 0, "int"),
        ("checksum_raw", 56, 8, 1, 1, 0, "int"),
    ],
    0x123: [
        ("torque_request_driver_pct_candidate", 7, 16, 0, 0.5, -2500.0, "float"),
        ("torque_request_applied_pct_candidate", 23, 16, 0, 0.5, -2500.0, "float"),
        ("counter", 52, 4, 1, 1, 0, "int"),
        ("checksum_raw", 56, 8, 1, 1, 0, "int"),
    ],
    0x12B: [
        ("wheel_speed_front_kmh_candidate", 3, 12, 0, 0.05625, 0, "r5"),
        ("wheel_speed_rear_kmh_candidate", 19, 12, 0, 0.05625, 0, "r5"),
        ("counter", 36, 4, 1, 1, 0, "int"),
        ("torque_limit_traction_pct_candidate", 47, 16, 0, 0.5, -2500.0, "float"),
        ("checksum_raw", 56, 8, 1, 1, 0, "int"),
    ],
    0x12F: [
        ("abs_front_braking_candidate", 16, 1, 1, 1, 0, "bool"),
        ("abs_rear_braking_candidate", 17, 1, 1, 1, 0, "bool"),
        ("abs_not_checked_candidate", 19, 1, 1, 1, 0, "bool"),
        ("regular_braking_candidate", 21, 1, 1, 1, 0, "bool"),
        ("tc_disable_ack_candidate", 29, 1, 1, 1, 0, "bool"),
        ("abs_rear_disable_ack_candidate", 31, 1, 1, 1, 0, "bool"),
        ("counter", 52, 4, 1, 1, 0, "int"),
        ("checksum_raw", 56, 8, 1, 1, 0, "int"),
    ],
    0x151: [
        ("mileage_total_km_candidate", 31, 24, 0, 0.1, 0, "r1"),
        ("general_speed_kmh_candidate", 56, 8, 1, 1, 0, "int"),
    ],
    0x153: [
        ("fuel_level_pct_candidate", 7, 8, 0, 1, 0, "int"),
        ("mileage_trip1_km_candidate", 13, 14, 0, 0.1, 0, "r1"),
        ("mileage_trip2_km_candidate", 31, 14, 0, 0.1, 0, "r1"),
        ("high_beam_on_candidate", 41, 1, 1, 1, 0, "bool"),
    ],
    0x154: [
        ("mileage_until_service_km_candidate", 55, 16, 0, 1, 0, "int"),
    ],
    0x163: [
        ("time_trip1_min_candidate", 7, 16, 0, 1, 0, "int"),
        ("time_trip2_min_candidate", 23, 16, 0, 1, 0, "int"),
        ("time_total_min_candidate", 39, 24, 0, 1, 0, "int"),
    ],
    0x251: [
        ("tc_disable_cmd_candidate", 5, 1, 1, 1, 0, "bool"),
        ("abs_rear_disable_cmd_candidate", 7, 1, 1, 1, 0, "bool"),
    ],
    0x30E: [
        ("tpms_pressure_front_kpa_candidate", 7, 10, 0, 1, 0, "int"),
        ("tpms_pressure_rear_kpa_candidate", 9, 10, 0, 1, 0, "int"),
        ("tpms_temp_front_c_candidate", 24, 8, 1, 1, -40, "int"),
        ("tpms_temp_rear_c_candidate", 32, 8, 1, 1, -40, "int"),
        ("tpms_warning_front_candidate", 41, 1, 1, 1, 0, "bool"),
        ("tpms_warning_rear_candidate", 45, 1, 1, 1, 0, "bool"),
    ],
}


def test_frame_tables_cover_14_dbc_ids_and_50_signals():
    assert len(cf.FRAME_LENGTHS) == 14
    assert set(cf.FRAME_LENGTHS) == set(cf.FRAME_SENDERS) == set(cf.FRAME_CYCLE_MS)
    assert all(length == 8 for length in cf.FRAME_LENGTHS.values())
    assert sum(len(specs) for specs in DBC_SPECS.values()) == 50
    assert set(DBC_SPECS) | {0x2F3, 0x402} == set(cf.FRAME_LENGTHS)


def test_decode_frame_matches_independent_dbc_extractor_on_random_and_boundary_bytes():
    rng = random.Random(450)
    samples = [bytes([0] * 8), bytes([0xFF] * 8), bytes([0xA5, 0x5A, 0xF0, 0x0F, 0x3C, 0xC3, 0x81, 0x7E])]
    samples.extend(bytes(rng.getrandbits(8) for _ in range(8)) for _ in range(30))
    for fid, specs in DBC_SPECS.items():
        for payload in samples:
            decoded = cf.decode_frame(CanFrame(1.25, fid, False, payload, "Rx"))
            assert decoded is not None
            assert decoded["id"] == f"0x{fid:X}"
            assert decoded["sender"] == cf.FRAME_SENDERS[fid]
            assert decoded["raw"] == payload.hex().upper()
            vals = decoded["values"]
            assert set(vals) == {spec[0] for spec in specs}
            for key, start, length, order, scale, offset, kind in specs:
                raw = _extract_dbc(payload, start, length, order)
                phys = raw * scale + offset
                if kind == "bool":
                    assert vals[key] is bool(raw), (hex(fid), key)
                elif kind == "int":
                    assert vals[key] == int(phys) and type(vals[key]) is int, (hex(fid), key)
                elif kind == "r1":
                    assert vals[key] == round(phys, 1), (hex(fid), key)
                elif kind == "r5":
                    assert vals[key] == round(phys, 5), (hex(fid), key)
                else:
                    assert vals[key] == phys, (hex(fid), key)


def test_concrete_signal_values_and_undecoded_and_rejections():
    # 0x110: checksum=0xAB, counter=5 (hi nibble ignored), rpm=100*64=6400,
    # temp=176*0.75-48=84.0 C, fuel=465 uL/s (0x01D1), side_stand+neutral (bits 3,7 = 0x88)
    ev110 = cf.decode_frame(CanFrame(0.5, 0x110, False, bytes([0xAB, 0xF5, 100, 0, 176, 0x01, 0xD1, 0x88]), "Rx"))
    assert ev110 is not None
    assert ev110["values"] == {
        "rpm_candidate": 6400,
        "engine_temp_c_candidate": 84.0,
        "fuel_rate_ul_s_candidate": 465,
        "side_stand_up_candidate": True,
        "clutch_lever_pressed_candidate": False,
        "neutral_selected_candidate": True,
        "counter": 5,
        "checksum_raw": 0xAB,
    }
    # 0x12B: front=1000*0.05625=56.25 km/h (0x03E8), rear=0, counter=9 (0x90), torque_limit=5000*0.5-2500=0.0
    ev12b = cf.decode_frame(CanFrame(0.6, 0x12B, False, bytes([0xF3, 0xE8, 0x00, 0x00, 0x9F, 0x13, 0x88, 0x77]), "Rx"))
    assert ev12b is not None
    assert ev12b["values"] == {
        "wheel_speed_front_kmh_candidate": 56.25,
        "wheel_speed_rear_kmh_candidate": 0.0,
        "torque_limit_traction_pct_candidate": 0.0,
        "counter": 9,
        "checksum_raw": 0x77,
    }
    # 0x30E: front=250 kPa (0b00111110_10), rear=290 kPa (0b01_00100010), unused bits 5..2 in B1 set (0x3C)
    b1 = ((250 & 0x03) << 6) | 0x3C | ((290 >> 8) & 0x03)
    ev30e = cf.decode_frame(CanFrame(0.7, 0x30E, False, bytes([250 >> 2, b1, 290 & 0xFF, 62, 65, 0x20, 0, 0]), "Rx"))
    assert ev30e is not None
    assert ev30e["values"] == {
        "tpms_pressure_front_kpa_candidate": 250,
        "tpms_pressure_rear_kpa_candidate": 290,
        "tpms_temp_front_c_candidate": 22,
        "tpms_temp_rear_c_candidate": 25,
        "tpms_warning_front_candidate": False,
        "tpms_warning_rear_candidate": True,
    }
    # Undecoded IDs
    for fid in (0x2F3, 0x402):
        ev = cf.decode_frame(CanFrame(1.0, fid, False, bytes(8), "Rx"))
        assert ev is not None and ev["values"] == {"observed_undecoded": True}
    # Rejections: extended ID, wrong length, unknown ID, TX ignored, cap at MAX_EVENTS
    assert cf.decode_frame(CanFrame(0.0, 0x110, True, bytes(8), "Rx")) is None
    assert cf.decode_frame(CanFrame(0.0, 0x110, False, bytes(7), "Rx")) is None
    assert cf.decode_frame(CanFrame(0.0, 0x321, False, bytes(8), "Rx")) is None
    frames = [
        CanFrame(0.0, 0x110, False, bytes(8), "Tx"),
        CanFrame(0.1, 0x110, False, bytes(7), "Rx"),
        CanFrame(0.2, 0x110, True, bytes(8), "Rx"),
        CanFrame(0.3, 0x999, False, bytes(8), "Rx"),
    ] + [CanFrame(1.0 + i * 0.01, 0x154, False, bytes([0, 0, 0, 0, 0, 0, 0x13, 0x88]), "Rx") for i in range(205)]
    cap = cf.decode_capture(frames)
    assert cap["profile"] == "cfmoto_450mt_can_broadcast"
    assert cap["ignored_tx_frames"] == 1
    assert cap["invalid_length_frames"] == 1
    assert cap["recognized_frames"] == 205
    assert len(cap["events"]) == cf.MAX_EVENTS == 200
    assert cap["omitted_events"] == 5
    assert cap["events"][0]["values"] == {"mileage_until_service_km_candidate": 5000}


def test_decode_uds_dtc_matches_source_article_examples():
    assert len(cf.CLUSTER_DTC_DESCRIPTIONS) == 13
    assert len(cf.ABS_DTC_DESCRIPTIONS) == 29
    # CLU 0x794 reply: 59 02 09 C0 73 88 08
    clu = cf.decode_uds_dtc(bytes.fromhex("C07388"), module="CLU")
    assert clu["code"] == "U007388" and clu["base_code"] == "U0073" and clu["ftb"] == "88"
    assert clu["description_candidate"] == "CAN bus off fault of BICAN"
    # ABS 0x7E9 reply: 59 02 2F 50 34 00 28 E9 32 00 28
    abs1 = cf.decode_uds_dtc(bytes.fromhex("503400"), module="ABS")
    abs2 = cf.decode_uds_dtc(bytes.fromhex("E93200"), module="ABS")
    assert abs1["code"] == "C103400" and "front" in (abs1["description_candidate"] or "").lower()
    assert abs2["code"] == "U293200" and "gear" in (abs2["description_candidate"] or "").lower()
    # Module scoping and unknown code fail closed to None
    assert cf.decode_uds_dtc(bytes.fromhex("C07388"), module="ABS")["description_candidate"] is None
    assert cf.decode_uds_dtc(bytes.fromhex("010200"))["code"] == "P010200"
    assert cf.decode_uds_dtc(bytes.fromhex("010200"))["description_candidate"] is None
    with pytest.raises(ValueError, match="exactly 3 bytes"):
        cf.decode_uds_dtc(b"\x01\x02")


def test_canlog_and_socketcan_listener_integration(monkeypatch):
    capture = "(1.0) can0 111#12C800000000840A\n(1.1) can0 120#0000000000043099\n"
    report = canlog.analyze_capture_text(capture, decoder="cfmoto_450mt_can")
    dec = report["decoder"]
    assert dec["profile"] == cf.PROFILE
    assert dec["recognized_frames"] == 2
    assert dec["events"][0]["values"] == {
        "throttle_pct_candidate": 100.0,
        "voltage_v_candidate": 13.2,
        "counter": 5,
        "checksum_raw": 0x12,
    }
    assert dec["events"][1]["values"] == {"gear_candidate": 4, "counter": 3, "checksum_raw": 0x99}

    # Receive-only SocketCAN listener
    class FakeMsg:
        def __init__(self, cid, data, is_rx=True, ext=False):
            self.arbitration_id = cid
            self.data = bytes(data)
            self.timestamp = 2.0
            self.is_rx = is_rx
            self.is_extended_id = ext
            self.is_remote_frame = False
            self.is_error_frame = False
            self.is_fd = False

    class FakeBus:
        def __init__(self, msgs):
            self._msgs = list(msgs)
            self.sent = False
            self.closed = False

        def recv(self, timeout=None):
            return self._msgs.pop(0) if self._msgs else None

        def send(self, *args, **kwargs):
            self.sent = True
            raise AssertionError("listen must never transmit")

        def shutdown(self):
            self.closed = True

    calls = []
    bus = FakeBus([
        FakeMsg(0x151, [0, 0, 0, 0x00, 0x30, 0x39, 0x00, 58]),
        FakeMsg(0x151, [0] * 7),
        FakeMsg(0x151, [0] * 8, is_rx=False),
        FakeMsg(0x151, [0] * 8, ext=True),
    ])
    fake_can = types.SimpleNamespace(
        interface=types.SimpleNamespace(Bus=lambda **kw: (calls.append(kw), bus)[1])
    )
    monkeypatch.setattr(harley_hdlan_listen, "_require_can", lambda: fake_can)
    monkeypatch.setitem(sys.modules, "can", fake_can)
    out = harley_hdlan_listen.listen("can0", "cfmoto_450mt_can")
    assert {f["can_id"] for f in calls[0]["can_filters"]} == set(cf.FRAME_LENGTHS)
    assert all(not f["extended"] and f["can_mask"] == 0x7FF for f in calls[0]["can_filters"])
    assert out["invalid_length_frames"] == 1
    assert out["events"][0]["values"] == {
        "mileage_total_km_candidate": 1234.5,
        "general_speed_kmh_candidate": 58,
    }
    assert not bus.sent and bus.closed


def test_catalog_and_readiness_route_cfmoto_honestly():
    catalog = load_catalog()
    assert {"cfmoto_450mt_can_research", "cfmoto_bosch_mse6_offline"} <= set(catalog.ecus)
    assert "CFMoto" in catalog.makes()
    row = tune_readiness.make_readiness("CFMoto")
    assert row["tunable_now"] is False
    assert row["startable"] is False
    by_id = {p["profile"]: p for p in row["profiles"]}
    assert set(by_id) == {"cfmoto_bosch_mse6_offline", "cfmoto_450mt_can_research"}
    mse_stages = {s["stage"]: s["status"] for s in by_id["cfmoto_bosch_mse6_offline"]["stages"]}
    assert mse_stages["checksum"] == "available"
    assert mse_stages["flash"] == "blocked"
    assert by_id["cfmoto_bosch_mse6_offline"]["first_blocker"]["stage"] == "definition"


def test_demo_lab_js_decoder_matches_python_on_all_14_ids():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    rng = random.Random(2026)
    frames = []
    for idx, fid in enumerate(sorted(cf.FRAME_LENGTHS)):
        payload = bytes(rng.getrandbits(8) for _ in range(8))
        frames.append(CanFrame(float(idx + 1), fid, False, payload, "Rx"))
    frames.extend([
        CanFrame(98.0, 0x110, False, bytes(8), "Tx"),
        CanFrame(99.0, 0x110, False, bytes.fromhex("001122"), "Rx"),
    ])
    py_dec = cf.decode_capture(frames)

    script = r"""
const fs = require('fs');
const vm = require('vm');
const src = fs.readFileSync('web/demo-lab.js', 'utf8');
const start = src.indexOf('function decodeCfmoto450mtCanCapture');
const end = src.indexOf('// Raw per-byte observations only:', start);
const fnSrc = src.slice(start, end) + '\nmodule.exports = decodeCfmoto450mtCanCapture;';
const mod = { exports: {} };
vm.runInNewContext(fnSrc, { module: mod, Object, String, Number, Math });
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(mod.exports(input)));
"""
    js_input = [
        {"timestamp": f.timestamp, "id": f.id, "extended": f.extended,
         "data": list(f.data), "direction": f.direction}
        for f in frames
    ]
    proc = subprocess.run(
        [node, "-e", script], input=json.dumps(js_input),
        text=True, capture_output=True, cwd=ROOT, check=True,
    )
    js_dec = json.loads(proc.stdout)
    assert js_dec == py_dec
    demo_src = (ROOT / "web" / "demo-lab.js").read_text(encoding="utf-8")
    assert "body.decoder !== 'cfmoto_450mt_can'" in demo_src
    assert "decodeCfmoto450mtCanCapture(parsed.frames)" in demo_src
