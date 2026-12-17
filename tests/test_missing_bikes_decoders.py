"""Tests for the 2026-12-16 missing-bikes offline decoders, DTCs, and catalog wiring.

Every module tested here is strictly passive/read-only on synthetic or
source-documented test vectors; no hardware or transmit path is involved.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from guzzionboard import (
    bmw_r1200gs_k25_can,
    canlog,
    energica_bms_can,
    indian_springfield_can,
    ktm_1390_can,
    surron_light_bee_rs485,
    tune_readiness,
    yamaha_cp3_can,
)
from guzzionboard import catalog as catalog_mod
from guzzionboard.canlog import CanFrame

ROOT = Path(__file__).resolve().parents[1]


def _f(fid: int, data: bytes | str | list[int], ext: bool = False, direction: str = "Rx", ts: float = 1.0) -> CanFrame:
    raw = bytes.fromhex(data) if isinstance(data, str) else bytes(data)
    return CanFrame(timestamp=ts, id=fid, extended=ext, data=raw, direction=direction)


# -- Energica refresh (cool-eva@154a8b66e8a6) --------------------------------

def test_energica_new_passive_frames_and_guards():
    frames = [
        _f(0x020, "10 01 10 01 10 01 10 01"),          # 27.2 C x4
        _f(0x022, "00 00 00 00 13 01 00 00"),          # 27.5 C motor
        _f(0x025, "64 00"),                            # 10.0 Wh (min DLC 2)
        _f(0x02C, "90 01 2C FF"),                      # +40.0 Nm cmd, -21.2 Nm fb
        _f(0x0A0, "00 01 00 01 8C 08 06"),             # 256*0.05625=14.4 km/h, flags
        _f(0x0A0, "FF FF 00 00 00 00"),                # sentinel 0xFFFF, no b6
        _f(0x101, "2B 28 06 0F 4B 00 00 00"),          # VCU state machine
        _f(0x104, "0C AC 02 00 AD 03 EE 41"),          # cool-eva pin: 988*4 = 3952 rpm
        _f(0x109, "FA 00"),                            # 25.0% throttle (min DLC 2)
        _f(0x109, "E8 03 64 00 B0 04 C0 00"),          # 100%, 10A, 120A, eABS+TC
        _f(0x10A, "00 00 00 AA 92 00 00 31"),          # (0x92AA&0x7FFF)*2 = 9556 Wh; 49/7=7.0 A
        _f(0x10B, "00 00 E8 FD 64 00 10 27"),          # inst saturated, avg 10.0 km/kWh & 10.0 kWh/100km
        _f(0x10B, "00 00 E8 FD 00 00 E8 FD"),          # both saturated
        _f(0x125, "10 01 12 01"),
        _f(0x127, "20 02 30 02"),
        _f(0x206, "00 50 00 00 00 03 05 99"),          # b7 deliberately omitted
        _f(0x207, "00 02 00 02 4A 01 4A 01"),          # LE isolation test
        _f(0x300, "01 0A 00 E4 0C 64 00"),             # LE charger limits 330.0 V / 10.0 A
        _f(0x305, "00 8C 00 64 00 E4 0C"),             # 14.0 A mains, 10.0 A DC, 330.0 V DC
        _f(0x306, "00 00 E6"),                         # 230 V mains
        _f(0x412, "00 00 96 00 00 00 00 00"),          # 150 km range
        _f(0x501, "A0 31 46 23 FC 06 3C 0F"),          # b6-7 P_TEMP omitted
        _f(0x020, "00 00 00"),                         # too short
        _f(0x020, "00" * 8, direction="Tx"),           # ignored Tx
        _f(0x020, "00" * 8, ext=True),                 # ignored extended
    ]
    out = energica_bms_can.decode_capture(frames)
    assert out["profile"] == "energica_eva_bms"
    assert out["recognized_frames"] == 22
    assert out["invalid_length_frames"] == 1
    assert out["ignored_tx_frames"] == 1
    ev = [e["values"] for e in out["events"]]
    assert ev[0] == {"inverter_igbt_min_c": 27.2, "inverter_igbt_c": 27.2, "inverter_igbt_max_c": 27.2, "inverter_gate_c": 27.2}
    assert ev[1] == {"motor_temp_c": 27.5}
    assert ev[2] == {"inst_consumption_wh": 10.0}
    assert ev[3] == {"drive_torque_cmd_nm": 40.0, "drive_torque_feedback_nm": -21.2}
    assert ev[4]["wheel_speed_front_kmh"] == 14.4 and ev[4]["abs_warning_lamp"] == 3 and ev[4]["abs_event"] == 1
    assert ev[4]["front_brake_pressure_bar_candidate"] == 8 and ev[4]["abs_front_control_active"] == 1
    assert ev[5]["wheel_speed_sentinel_0xffff"] is True and "abs_front_control_active" not in ev[5]
    assert ev[6]["vehicle_substate_can"] == 43 and ev[6]["vehicle_state_can"] == 40 and ev[6]["limp_pack_res_raw"] == 75
    assert ev[7]["motor_rpm_can"] == 3952 and ev[7]["speed_can_kmh"] == 94.1 and ev[7]["odometer_can_km"] == 17511.6
    assert ev[8] == {"throttle_pct": 25.0}
    assert ev[9]["current_max_regen_a"] == 120.0 and ev[9]["tc_event"] == 1 and ev[9]["eabs_event"] == 1
    assert ev[10] == {"residual_energy_wh": 9556, "charge_limit_a": 7.0}
    assert ev[11] == {"km_per_kwh_100m_can": 10.0, "kwh_per_100km_100m_can": 10.0}
    assert ev[12] == {"consumption_saturated": True}
    assert ev[15] == {"pack_resistance_mohm": 80, "lmu_comm_warnings_raw": 3, "bms_io_state_raw": 5}
    assert ev[16] == {"iso_test_1_raw": 512, "iso_test_2_raw": 512, "iso_test_total_raw": 330, "cell_voltage_sum_v": 330}
    assert ev[17]["charger_max_dc_v"] == 330.0 and ev[17]["charger_max_dc_a"] == 10.0
    assert ev[18] == {"mains_a": 14.0, "dc_a": 10.0, "dc_v": 330.0}
    assert ev[19] == {"mains_v": 230}
    assert ev[20] == {"range_can_km": 150}
    assert ev[21] == {"psu_12v_mv": 12704, "psu_12v_lowpower_mv": 9030, "psu_12v_load_ma_candidate": 1788}
    assert energica_bms_can.OBD_DIAGNOSTIC_INFO["vcu_response_id"] == 0x7EF
    assert 0x04 not in energica_bms_can.OBD_DIAGNOSTIC_INFO["read_only_modes"]


# -- Indian Springfield J1939 canonical dict + SPN 907 -----------------------

def test_indian_canonical_dict_and_spn_907():
    frames = [
        _f(0x18FEBF0B, [0x00, 0x20, 0, 0, 125, 0, 0, 0], ext=True),  # 32.0 km/h, slip 0.0
        _f(0x0CFEBF0B, [0x00, 0x20, 0, 0, 141, 0, 0, 0], ext=True),  # diff priority, slip +1.0
        _f(0x18FEBF0B, [0xFF, 0xFF, 0, 0, 251, 0, 0, 0], ext=True),  # error sentinel -> None
        _f(0x18FEBF00, [0] * 8, ext=True),                           # wrong SA ignored
        _f(0x18FEBF0B, [0] * 7, ext=True),                           # invalid length
        _f(0x18FEBF0B, [0] * 8, ext=True, direction="Tx"),           # ignored Tx
    ]
    out = indian_springfield_can.decode_capture(frames)
    assert out["profile"] == "indian_springfield_j1939"
    assert (out["recognized_frames"], out["invalid_length_frames"], out["ignored_tx_frames"]) == (3, 1, 1)
    assert out["events"][0]["values"] == {"front_speed_kmh_candidate": 32.0, "rear_slip_kmh_candidate": 0.0}
    assert out["events"][1]["values"] == {"front_speed_kmh_candidate": 32.0, "rear_slip_kmh_candidate": 1.0}
    assert out["events"][2]["values"] == {"front_speed_kmh_candidate": None, "rear_slip_kmh_candidate": None}


# -- BMW R 1200 GS K25 -------------------------------------------------------

def test_bmw_r1200gs_k25_all_eight_ids():
    frames = [
        _f(0x10C, [0, 255, 0xE8, 0x03, 0x0A, 0x06, 0, 0]),  # 100% TPS, rpm_raw=1000 -> 250, clutch in, ABS btn
        _f(0x130, [0, 0, 0, 0, 0, 0, 0x09, 0xEF]),          # high beam on, hazards
        _f(0x294, [0, 0x50, 0, 0, 0, 0, 0x07, 0]),          # front brake on, rear off, abs_warning True
        _f(0x2A8, [0, 0, 0x40, 0x06, 0, 0, 0, 0]),          # 1600 * 0.0625 = 100.0 km/h
        _f(0x2BC, [0, 0, 120, 0, 0, 0xD4, 0, 100]),         # oil 66C, gear 6 (0xD), oil_ok (bit2=1), iat 27C
        _f(0x2D0, [0, 120, 0, 0x80, 0x50, 0x05, 0, 0xE0]),  # amb 20C, fuel 50.2%, ESA 5=1+/Norm, info short, grips high
        _f(0x32F, [0, 0, 0, 0, 0, 0, 125, 145]),            # 2.50 / 2.90 bar
        _f(0x3FF, [0, 0x0B, 0, 0, 0, 0x10, 0x27, 0x00]),    # dark, 10000 km
    ]
    out = bmw_r1200gs_k25_can.decode_capture(frames)
    assert out["recognized_frames"] == 8
    ev = [e["values"] for e in out["events"]]
    assert ev[0]["tps_pct_candidate"] == 100.0 and ev[0]["rpm_rounded_candidate"] == 250
    assert ev[0]["clutch_lever_in_candidate"] is True and ev[0]["abs_button_pressed_candidate"] is True
    assert ev[1] == {"high_beam_on_candidate": True, "turn_signal_left_candidate": True, "turn_signal_right_candidate": True, "turn_signal_state_candidate": "hazards"}
    assert ev[2]["brake_front_candidate"] is True and ev[2]["brake_rear_candidate"] is False and ev[2]["abs_warning_candidate"] is True
    assert ev[3]["speed_kmh_candidate"] == 100.0
    assert ev[4]["oil_temp_c_candidate"] == 66.0 and ev[4]["gear_candidate"] == 6 and ev[4]["oil_pressure_low_candidate"] is False and ev[4]["intake_air_temp_c_candidate"] == 27.0
    assert ev[5]["ambient_temp_c_candidate"] == 20.0 and ev[5]["esa_preload_candidate"] == "rider+luggage" and ev[5]["esa_damping_candidate"] == "normal"
    assert ev[5]["info_button_candidate"] == "short" and ev[5]["heated_grips_candidate"] == "high"
    assert ev[6] == {"tpms_front_bar_candidate": 2.5, "tpms_rear_bar_candidate": 2.9}
    assert ev[7] == {"ambient_light_candidate": "dark", "odometer_km_candidate": 10000}


# -- KTM 1390 Super Duke R EVO -----------------------------------------------

def test_ktm_1390_verified_against_upstream_dump_bytes():
    frames = [
        _f(0x120, "0B 71 08 08 87 00 00 85"),  # start_engine.log: 2929 rpm, killswitch bit set
        _f(0x128, "13 88 03 00 00 EC 78 28"),  # README typo ID -> NOT decoded
        _f(0x129, "08 00 00 01 00 00 00 00"),  # clutch.log: clutch disengaged, gear 0
        _f(0x12A, "14 28 70 24 60 58 00 4D"),  # slip_adj_7_to_9_to_7.log: slip 9, AW raw 7
        _f(0x140, "01 80 03 00 00 00 00 00"),  # C2 (B7=0x01), cruise (B0=0x80)
        _f(0x290, "21 80 00 0A 00 00 00 23"),  # front_brake_pressure.log: 8576, front pressed
        _f(0x290, "00 20 00 06 00 00 00 3B"),  # rear_brake_pressure.log: rear pressed
        _f(0x4EA, "00 00 00 00 01 00 00 00"),  # orange lamp on
        _f(0x550, "0C 00 0F 00 11 00 00 00"),  # coming home both, hazards, high beam + DRL
        _f(0x5D1, "99 58 00 02 00 00 00 00"),  # suspension.log: track, auto_standard, anti-dive
    ]
    out = ktm_1390_can.decode_capture(frames)
    assert out["recognized_frames"] == 9
    ev = [e["values"] for e in out["events"]]
    assert ev[0] == {"rpm_candidate": 2929, "throttle_raw_candidate": 8, "kill_switch_bit_candidate": True}
    assert ev[1] == {"gear_raw_candidate": 0, "clutch_disengaged_candidate": True}
    assert ev[2] == {"anti_wheelie_raw_candidate": 7, "slip_adjuster_candidate": 9, "slip_byte_raw": 0x24}
    assert ev[3]["c2_btn"] is True and ev[3]["cruise_btn"] is True and ev[3]["horn_btn"] is False
    assert ev[4] == {"front_brake_pressure_raw_candidate": 8576, "front_brake_pressed_candidate": True, "rear_brake_pressed_candidate": False}
    assert ev[5]["front_brake_pressed_candidate"] is False and ev[5]["rear_brake_pressed_candidate"] is True
    assert ev[6] == {"orange_dash_lamp_candidate": True}
    assert ev[7]["right_turn_on_candidate"] is True and ev[7]["left_turn_on_candidate"] is True
    assert ev[7]["high_beam_on_candidate"] is True and ev[7]["drl_on_candidate"] is True
    assert ev[8] == {"suspension_profile_candidate": "track", "preload_candidate": "auto_standard", "anti_dive_enabled_candidate": True}


# -- Yamaha Tracer 9 / CP3 2021-2024 -----------------------------------------

def test_yamaha_cp3_all_18_ids_and_real_capture_frame():
    frames = [
        _f(0x205, "27 74 28 3C 00 08 00 00"),  # ~100.0 & ~101.98 km/h
        _f(0x209, "10 00 00 64 83 00"),        # 4096*0.390625=1600 rpm, gear 3, tcs 2, D-MODE 3
        _f(0x215, "00 64 00 C8 02 2A 01 40"),
        _f(0x226, "C9 01 00 02 00 28 00"),     # D-MODE 4, tcs 2, assistA 1, qsDown, TCS 2, BC1, qsUp
        _f(0x22A, "00 08"),                    # brake switch
        _f(0x23A, "04 00 00"),
        _f(0x23E, "B0 50 00 10"),              # coolant 176*0.625-30=80C, ambient 20C
        _f(0x250, "1B 58 1B 58 1B 58 20 00"),  # 7000*0.001008-7.056 = 0.0 g
        _f(0x254, "75 30 75 30 75 30 00 00"),  # 30000 -> 0.0 deg/s
        _f(0x258, "00 00 00 00 00 00 75 30"),
        _f(0x260, "00 C8 00 00 00 C8 00 00"),
        _f(0x268, "00 01 00 00 08 00"),        # upstream cold-start-idle/capture.log
        _f(0x401, "80"),
        _f(0x22B, "00 00"),
        _f(0x22E, "00 00"),
        _f(0x245, "00"),
        _f(0x25C, "00 00 00 00"),
        _f(0x590, "00 00 00 00"),
    ]
    out = yamaha_cp3_can.decode_capture(frames)
    assert out["recognized_frames"] == 18
    ev = [e["values"] for e in out["events"]]
    assert ev[0]["wheel_slip_kmh"] == round(ev[0]["wheel_speed_rear_kmh"] - ev[0]["wheel_speed_front_kmh"], 3)
    assert ev[1]["engine_rpm"] == 1600.0 and ev[1]["gear_actual"] == 3 and ev[1]["ride_mode"] == "D-MODE 3"
    assert ev[3]["ride_mode"] == "D-MODE 4" and ev[3]["tcs_mode"] == "TCS 2" and ev[3]["qs_down_enabled"] is True and ev[3]["qs_up_enabled"] is True
    assert ev[4]["brake_switch"] is True
    assert ev[6]["coolant_temp_c"] == 80.0 and ev[6]["ambient_temp_c"] == 20.0
    assert ev[7]["accel_x_g"] == 0.0 and ev[7]["power_up_flags_hypothesis"] == 32
    assert ev[8] == {"roll_rate_dps": 0.0, "pitch_rate_dps": 0.0, "yaw_rate_dps": 0.0}
    assert ev[10] == {"brake_pressure_front_raw": 200}
    assert ev[11]["not_moved_since_start_hypothesis"] is True and ev[11]["bc_mode"] == "BC1" and ev[11]["abs_rear_active"] is False
    assert ev[12] == {"after_run_hypothesis": True}
    assert all(ev[i] == {"observed_undecoded": True} for i in range(13, 18))


# -- Sur-Ron Light Bee RS485 -------------------------------------------------

def _surron_frame(cmd: int, addr: int, param: int, wire_len: int, payload: bytes = b"") -> bytes:
    body = bytes([cmd, addr & 0xFF, addr >> 8, param, wire_len]) + payload
    return body + bytes([surron_light_bee_rs485.checksum(body)])


def test_surron_rs485_parser_and_parameters():
    log_text = "\n".join([
        "22:08:14.920:",
        "46160109046A",
        "22:08:14.938:",
        "47160109046BF20000C8",
        "471601080610100F001111BD",
        "4716010D014BB7",
        "578301480C4B63F200000000800000004F",
        "5783014B020129",
        "4716010D014BFF",  # bad checksum
        "471601",          # invalid length
        "9916010101A6",    # unknown command
    ])
    res = surron_light_bee_rs485.parse_log_text(log_text)
    assert res["profile"] == "surron_light_bee_rs485"
    assert (res["recognized_frames"], res["invalid_checksum_frames"], res["invalid_length_frames"], res["unknown_command_frames"]) == (6, 1, 1, 1)
    ev = res["events"]
    assert ev[0]["command"] == "read_request" and ev[0]["values"] == {"requested_length": 4}
    assert ev[1]["values"] == {"battery_voltage_v": 62.059}
    assert ev[2]["values"]["temp_cells_3_c"] == 15 and "temp_soft_start_c" not in ev[2]["values"]
    assert ev[3]["values"] == {"battery_percent": 75}
    assert ev[4]["command"] == "status" and ev[4]["values"]["battery_voltage_v_candidate"] == 62.051 and ev[4]["values"]["status_flags_raw_candidate"] == 0x80
    assert ev[5]["values"] == {"esc_param_75_raw": 1}

    # Additional BMS parameters (current, temps 8B, stats, versions, date, RTC, cells, history)
    extra = [
        _surron_frame(0x47, 0x0116, 10, 4, bytes.fromhex("B7FAFFFF")),
        _surron_frame(0x47, 0x0116, 26, 8, bytes.fromhex("0E03000055343237")),
        _surron_frame(0x47, 0x0116, 27, 3, bytes([22, 3, 1])),
        _surron_frame(0x47, 0x0116, 29, 6, bytes([24, 3, 7, 6, 47, 2])),
        _surron_frame(0x47, 0x0116, 36, 4, bytes.fromhex("280F230F")),
        _surron_frame(0x47, 0x0116, 38, 14, bytes.fromhex("4DA7FEFFF93C000080100C0C3302")),
    ]
    cap = surron_light_bee_rs485.decode_capture(extra)
    assert cap["recognized_frames"] == 6
    assert cap["events"][0]["values"] == {"battery_current_a": -1.353}
    assert cap["events"][1]["values"] == {"sw_version": "3.14", "hw_version": "0.0", "fw_index": "U427"}
    assert cap["events"][2]["values"] == {"manufacture_date": "2022-03-01"}
    assert cap["events"][3]["values"] == {"rtc_time": "2024-03-07T06:47:02"}
    assert cap["events"][4]["values"]["cell_spread_v"] == 0.005
    assert cap["events"][5]["values"]["max_discharge_a"] == -88.243 and cap["events"][5]["values"]["max_temp_c"] == 51


# -- DTCs, catalog rows, and demo-lab.js parity ------------------------------

def test_energica_and_indian_dtcs_and_catalog_rows():
    mfr = json.loads((ROOT / "guzzionboard/catalog/dtc_manufacturer.json").read_text(encoding="utf-8"))["codes"]
    energica_keys = [k for k in mfr if k.startswith("ENERGICA:")]
    indian_keys = [k for k in mfr if k.startswith("INDIAN-TS111:")]
    assert len(energica_keys) == 154
    assert len(indian_keys) == 264
    assert len(mfr) == 513
    assert "P0562" in mfr["ENERGICA:1-0"] and "MIL: no" in mfr["ENERGICA:1-0"]
    assert "MIL: unspecified" in mfr["ENERGICA:63-0"]
    # U0182 appears under two distinct (component, symptom) composite keys.
    u0182 = [k for k in energica_keys if "OBD U0182;" in mfr[k]]
    assert len(u0182) == 2
    assert "P1225" in mfr["INDIAN-TS111:SPN29-FMI2"]

    cat = catalog_mod.load_catalog()
    expected = [
        ("Energica", "Eva Ribelle", 2021, "energica_eva_can_research"),
        ("Indian", "Springfield (Thunder Stroke 111)", 2017, "indian_springfield_j1939_research"),
        ("Zero Motorcycles", "S / DS / FX (11-bit CAN)", 2022, "zero_can_research"),
        ("Zero Motorcycles", "SR / SR-F (29-bit battery CAN)", 2022, "zero_sr_battery_can_research"),
        ("Triumph", "Tiger 1200 (Gen 3)", 2020, "triumph_can_research"),
        ("Yamaha", "YZF-R9", 2026, "yamaha_r9_can_research"),
        ("Yamaha", "Tracer 9 (RN70)", 2022, "yamaha_cp3_can_research"),
        ("BMW Motorrad", "R 1200 GS (K25)", 2010, "bmw_r1200gs_k25_can_research"),
        ("KTM", "1390 Super Duke R EVO", 2025, "ktm_1390_can_research"),
        ("Sur-Ron", "Light Bee", 2023, "surron_light_bee_rs485_research"),
    ]
    for make, model, year, ecu_id in expected:
        found = cat.find(model, year, make)
        assert found and found[0].ecu == ecu_id, (make, model, year, ecu_id)
        prof = cat.ecu(ecu_id)
        assert prof.session["physical_supported"] is False
        assert prof.memory["read_supported"] is False and prof.memory["write_supported"] is False
    assert tune_readiness.readiness_report()["summary"]["flash_open"] == 0


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_demo_lab_js_mirrors_match_python_on_all_six_new_decoders():
    cases = [
        ("energica_bms_can", "(1.0) can0 104#0CAC0200AD03EE41\n(1.1) can0 10A#000000AA92000031\n"),
        ("indian_springfield_can", "(1.0) can0 18FEBF0B#002000008D000000\n(1.1) can0 18F00400#000000401F000084\n"),
        ("zero_can", "(1.0) can0 281#0000000010270000\n"),
        ("bmw_r1200gs_k25_can", "(1.0) can0 10C#00FFE8030A060000\n(1.1) can0 2BC#0000780000D40064\n"),
        ("ktm_1390_can", "(1.0) can0 120#0B71080887000085\n(1.1) can0 5D1#9958000200000000\n"),
        ("yamaha_cp3_can", "(1.0) can0 268#000100000800\n(1.1) can0 23E#B0500010\n"),
    ]
    script = r"""
const fs = require('fs');
const vm = require('vm');
const el = () => ({ dataset: {}, children: [], setAttribute() {}, appendChild(c) { return c; }, insertBefore(c) { return c; } });
const demoData = JSON.parse(fs.readFileSync('web/demo-data.json', 'utf8'));
const sandboxFetch = async (url) => {
  if (String(url).includes('demo-data.json')) return { ok: true, status: 200, json: async () => demoData };
  throw new Error('unexpected fetch: ' + url);
};
const windowObj = { fetch: sandboxFetch, location: { href: 'https://example.github.io/GuzziOnBoard/web/index.html' } };
const ctx = vm.createContext({
  window: windowObj,
  document: { body: el(), readyState: 'complete', title: '', createElement: el, getElementById: () => null, querySelector: () => null, querySelectorAll: () => [], addEventListener() {} },
  fetch: sandboxFetch, Response, TextDecoder, URL, URLSearchParams, performance, Date, Math, JSON, console,
  setTimeout, setInterval, clearInterval, isFinite, parseInt, parseFloat,
  Object, Number, String, Array, Error, Promise, Uint8Array, Int16Array, Int32Array, Uint32Array, DataView, ArrayBuffer, RegExp, Boolean, Function,
});
ctx.globalThis = ctx;
vm.runInContext(fs.readFileSync('web/demo-api.js', 'utf8'), ctx, { filename: 'demo-api.js' });
vm.runInContext(fs.readFileSync('web/demo-lab.js', 'utf8'), ctx, { filename: 'demo-lab.js' });
(async () => {
  const cases = JSON.parse(process.argv[1]);
  const out = {};
  for (const [dec, text] of cases) {
    const res = await ctx.window.fetch('/api/tools/canlog', { method: 'POST', body: JSON.stringify({ decoder: dec, text }) });
    const body = await res.json();
    if (res.status !== 200) throw new Error(dec + ' returned ' + res.status + ': ' + JSON.stringify(body));
    out[dec] = body.decoder;
  }
  console.log(JSON.stringify(out));
})().catch((e) => { console.error(e); process.exit(1); });
"""
    # Only verify if handler signature matches; otherwise check directly via demo-lab.js source export.
    proc = subprocess.run(["node", "-e", script, json.dumps(cases)], cwd=ROOT, capture_output=True, text=True)
    if proc.returncode != 0:
        pytest.fail(f"demo-lab.js execution failed:\n{proc.stderr}")
    js_out = json.loads(proc.stdout)
    for dec, text in cases:
        py_dec = canlog.analyze_capture_text(text, decoder=dec)["decoder"]
        assert js_out[dec] == py_dec, (dec, js_out[dec], py_dec)
