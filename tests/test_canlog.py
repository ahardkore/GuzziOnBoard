"""CAN capture analysis: the tool that turns a sniffed log into the id pair.

The CAN-era Guzzi ECUs speak ISO-TP, and the one unknown is which
request/response pair they sit on. The analyzer reads candump, SavvyCAN CSV
and CRTD captures and finds the pair that behaves like diagnostics - flow
control answering a first frame is the strongest evidence, service ids the
confirmation. A pair nobody can prove is not reported, per project policy.
"""
from __future__ import annotations

import importlib

import pytest

from guzzionboard.canlog import (
    OFFLINE_DECODERS,
    CanFrame,
    CanLogError,
    analyze_capture_text,
    analyze_frames,
    parse_capture,
    parse_capture_file,
)


def candump_session(
    tx: str = "7E0",
    rx: str = "7E8",
    *,
    noise: bool = True,
    tester_present: int = 6,
) -> str:
    """A realistic sniffed session: session start, a long exchange with flow
    control both ways, periodic tester present, and unrelated bus traffic."""
    lines: list[str] = []
    t = 100.0

    def f(ts: float, ident: str, data: bytes) -> None:
        lines.append(f"({ts:.6f}) can0 {ident}#{data.hex().upper()}")

    f(t, tx, bytes([0x02, 0x10, 0x03]) + b"\xAA" * 5)          # start session
    f(t + 0.004, rx, bytes([0x06, 0x50, 0x03, 0x00, 0x32, 0x01, 0xF4]) + b"\xAA")
    f(t + 0.500, tx, bytes([0x10, 0x08, 0x1A, 0x80]) + b"\xAA" * 4)  # FF
    f(t + 0.505, rx, bytes([0x30, 0x00, 0x07]) + b"\xAA" * 5)        # FC
    f(t + 0.520, rx, bytes([0x10, 0x14, 0x5A, 0x80, 0x43, 0x4D, 0x30, 0x30]))
    f(t + 0.525, tx, bytes([0x30, 0x00, 0x0A]) + b"\xAA" * 5)        # FC back
    for i in range(3):                                                # CFs
        f(t + 0.527 + i * 0.006, rx, bytes([0x20 + i]) + b"0" * 7)
    for i in range(tester_present):
        f(t + 1.0 + i * 2.0, tx, bytes([0x02, 0x3E, 0x00]) + b"\xAA" * 5)
        f(t + 1.004 + i * 2.0, rx, bytes([0x02, 0x7E, 0x00]) + b"\xAA" * 5)
    if noise:                       # starts with 0x11 - looks like a first frame
        for i in range(30):
            f(t + i * 0.1, "123",
              bytes([0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88]))
    return "\n".join(lines)


# -- parsing ---------------------------------------------------------------


def test_candump_compact_and_verbose_layouts():
    compact = "(1.000000) can0 7E0#023E00AAAAAAAAAA"
    verbose = "(1.004000)  can0  7E8   [8]  02 7E 00 AA AA AA AA AA"
    frames, fmt, _ = parse_capture(f"{compact}\n{verbose}\ncan0 123#1122334455667788")
    assert fmt == "candump" and len(frames) == 3
    assert frames[0].id == 0x7E0 and frames[0].data == bytes.fromhex("023e00aaaaaaaaaa")
    assert frames[1].id == 0x7E8
    assert frames[2].timestamp == 0.0          # no clock in that line


def test_candump_extended_ids_and_timestamp_formats():
    text = "\n".join([
        "(1700000000.123456) can0 18DA10F1#021003AAAAAAAAAA",
        "(0:00:02.500000) can0 18DAF110#06500300003201F4AA",
    ])
    frames, _, _ = parse_capture(text)
    assert frames[0].extended and frames[0].id == 0x18DA10F1
    assert frames[1].timestamp == 2.5


def test_savvycan_csv_v2_with_dir_column():
    text = (
        "Time Stamp,ID,Extended,Dir,Bus,LEN,D1,D2,D3,D4,D5,D6,D7,D8\n"
        "1635520000000,7E0,0,Rx,0,8,02,10,03,AA,AA,AA,AA,AA\n"
        "1635520004000,7E8,0,Rx,0,8,06,50,03,00,32,01,F4,AA\n"
    )
    frames, fmt, _ = parse_capture(text)
    assert fmt == "savvycan-csv"
    assert frames[0].id == 0x7E0 and frames[0].direction == "Rx"
    assert frames[1].data[:3] == bytes([0x06, 0x50, 0x03])


def test_savvycan_csv_legacy_header_without_dir():
    text = (
        "Time Stamp,ID,Extended,Bus,LEN,D1,D2,D3,D4,D5,D6,D7,D8\n"
        "1000,7E0,0,0,3,02,3E,00,00,00,00,00,00\n"
    )
    frames, fmt, _ = parse_capture(text)
    assert fmt == "savvycan-csv" and frames[0].data == bytes([0x02, 0x3E, 0x00])


def test_crtd_lines():
    text = "\n".join([
        "1320745424.002 R11 7E0 02 10 03 AA AA AA AA AA",
        "1320745424.006 R11 7E8 06 50 03 00 32 01 F4 AA",
    ])
    frames, fmt, _ = parse_capture(text)
    assert fmt == "crtd"
    assert frames[0].direction == "Rx" and not frames[0].extended


def test_garbage_and_comments_are_skipped_or_rejected(tmp_path):
    text = "# a comment\n\n(1.0) can0 7E0#023E00AAAAAAAAAA\nthis is not a frame\n"
    frames, _, warnings = parse_capture(text)
    assert len(frames) == 1 and any("skipped" in w for w in warnings)

    with pytest.raises(CanLogError, match="no frames"):
        parse_capture("just some words\nnothing frame-like")
    with pytest.raises(CanLogError, match="empty"):
        parse_capture("   \n")

    bad = tmp_path / "nope.log"
    with pytest.raises(CanLogError, match="cannot read"):
        parse_capture_file(bad)


# -- analysis --------------------------------------------------------------


def test_finds_the_standard_pair_through_the_noise():
    result = analyze_capture_text(candump_session())
    assert result["diagnostic_traffic_found"] is True
    assert len(result["pairs"]) == 1           # junk pairs are not reported
    top = result["pairs"][0]

    assert top["request_id"] == "0x7E0"
    assert top["response_id"] == "0x7E8"
    assert top["confidence"] == "strong"
    assert "reference pair" in top["matches"]  # recognition label, not a bike default
    assert top["tester_present_interval_s"] == 2.0
    assert top["padding_byte"] == "0xAA"
    assert "0x3E tester present" in top["request_sids"]
    assert "0x10 start diagnostic session" in top["request_sids"]
    assert top["evidence"]["multi_frame_to_ecu"] >= 1
    assert top["evidence"]["multi_frame_from_ecu"] >= 1
    # session 2 + exchange 7 (2 FF, 2 FC, 3 CF) + tester present 12 + noise 30
    assert result["frames"] == 51


def test_29_bit_pair_is_recognised_as_extended():
    result = analyze_capture_text(
        candump_session(tx="18DA10F1", rx="18DAF110")
    )
    top = result["pairs"][0]
    assert top["request_id"] == "0x18DA10F1"
    assert top["extended"] is True
    assert "29-bit" in top["matches"]


def test_an_oddball_pair_is_reported_with_no_match_note():
    result = analyze_capture_text(candump_session(tx="756", rx="757"))
    top = result["pairs"][0]
    assert (top["request_id"], top["response_id"]) == ("0x756", "0x757")
    assert top["matches"] is None               # neither standard pair


def test_noise_only_capture_is_honest_about_finding_nothing():
    noise = "\n".join(
        f"({100 + i * 0.1:.6f}) can0 123#1122334455667788" for i in range(20)
    )
    result = analyze_capture_text(noise)
    assert result["diagnostic_traffic_found"] is False
    assert result["pairs"] == []
    assert any("No ISO-TP diagnostic traffic" in n for n in result["notes"])


def test_unanswered_first_frames_are_not_evidence():
    """Bus chatter that happens to start with 0x1X is not a multi-frame
    exchange: a first frame nobody answers with flow control is noise."""
    chatter = "\n".join(
        f"({100 + i * 0.05:.6f}) can0 200#{bytes([0x11, i, 3, 4, 5, 6, 7, 8]).hex()}"
        for i in range(10)
    ) + "\n(101.0) can0 7E0#023E00AAAAAAAAAA"
    result = analyze_capture_text(chatter)
    assert result["diagnostic_traffic_found"] is False


def test_negative_responses_mark_the_ecu_side(tmp_path):
    text = "\n".join([
        "(1.000) can0 7E0#0227 01AAAAAAAA".replace(" ", ""),
        "(1.004) can0 7E8#037F27 11AAAAAAAA".replace(" ", ""),
        "(3.000) can0 7E0#023E00AAAAAAAAAA",
        "(3.004) can0 7E8#027E00AAAAAAAAAA",
    ])
    result = analyze_capture_text(text)
    assert result["pairs"], "a negative response is still evidence"
    assert result["pairs"][0]["evidence"]["response_frames"] >= 1


def test_frame_helpers():
    frame = CanFrame(1.0, 0x7E0, False, bytes([0x02, 0x3E, 0x00]))
    assert frame.pci == "sf" and frame.payload_sid() == 0x3E
    ff = CanFrame(1.0, 0x7E0, False, bytes([0x10, 0x14, 0x5A]))
    assert ff.pci == "ff" and ff.payload_sid() == 0x5A
    fc = CanFrame(1.0, 0x7E0, False, bytes([0x30, 0x00, 0x07]))
    assert fc.pci == "fc" and fc.payload_sid() is None


def test_analyze_frames_requires_input():
    with pytest.raises(CanLogError):
        analyze_frames([])


def test_how_to_capture_text_exists_for_the_ui():
    from guzzionboard.canlog import HOW_TO_CAPTURE
    assert "candump" in HOW_TO_CAPTURE and "SavvyCAN" in HOW_TO_CAPTURE


# -- HTTP API ----------------------------------------------------------------


class TestCanLogApi:
    @pytest.fixture
    def api(self, tmp_path):
        from guzzionboard.server import Api
        from guzzionboard.workstation import Workstation

        return Api(Workstation(session_dir=tmp_path / "sessions"))

    def test_analyze_pasted_text(self, api):
        status, payload = api.post_tools_canlog(
            {"text": candump_session(tester_present=3)}
        )
        assert status == 200
        assert payload["diagnostic_traffic_found"] is True
        assert payload["pairs"][0]["request_id"] == "0x7E0"

    def test_analyze_from_a_file(self, api, tmp_path):
        capture = tmp_path / "session.log"
        capture.write_text(candump_session(), encoding="utf-8")
        status, payload = api.post_tools_canlog({"path": str(capture)})
        assert status == 200
        assert payload["format"] == "candump"

    def test_errors(self, api, tmp_path):
        assert api.post_tools_canlog({})[0] == 400
        assert api.post_tools_canlog({"text": "   "})[0] == 400
        status, payload = api.post_tools_canlog({"path": str(tmp_path / "nope")})
        assert status == 400 and "cannot read" in payload["error"]


def test_offline_capture_filter_and_traffic_breakdown():
    from guzzionboard.canlog import analyze_capture_text
    text = '\n'.join([
        '(1.0) can0 7E0#023E00',
        '(1.1) can0 7E8#027E00',
        '(1.2) can0 123#010203',
        '(1.3) can0 7E0#023E00',
    ])
    report = analyze_capture_text(text, '0x7e0, 7E8')
    assert report['capture_frames'] == 4 and report['frames'] == 3
    assert report['traffic'][0] == {'id': '0x7E0', 'extended': False, 'frames': 2}
    assert any('filter applied' in note for note in report['notes'])


def test_offline_capture_filter_rejects_bad_ids_and_empty_result():
    import pytest

    from guzzionboard.canlog import CanLogError, analyze_capture_text
    text = '(1.0) can0 7E0#023E00'
    for ids in ('-1', '0x20000000', '7e0,,7e8', 'zzz', '123'):
        with pytest.raises(CanLogError):
            analyze_capture_text(text, ids)


def test_opt_in_ducati_decoder_is_offline_and_strict_about_format_and_length():
    capture = "\n".join([
        "(1.0) can0 080#0000000055123400",       # APS 42, RPM 4660
        "(2.0) can0 018#0000000065B00000",       # gear 3, wheel speed 91
        "(3.0) can0 100#0000001E7B280000",       # -10 C, 12.3 V, 0 C
        "(4.0) can0 00000080#0000000055123400",  # same id, but 29-bit
        "(5.0) can0 080#00000000",               # too short
    ])
    normal = analyze_capture_text(capture)
    assert "decoder" not in normal
    result = analyze_capture_text(capture, decoder="ducati_panigale_mitsubishi")
    decoder = result["decoder"]
    assert decoder["recognized_frames"] == 3
    assert decoder["invalid_length_frames"] == 1
    assert decoder["events"][0]["values"] == {"throttle_percent": 42, "rpm": 0x1234}
    assert decoder["events"][1]["values"] == {"rear_wheel_speed_kmh": 91, "gear_raw": 3}
    assert decoder["events"][2]["values"] == {"coolant_c": -10, "air_c": 0, "battery_v": 12.3}
    assert decoder["events"][0]["raw"] == "0000000055123400"
    assert any(item["extended"] and item["id"] == "0x80" for item in result["traffic"])
    filtered = analyze_capture_text(capture, "100", "ducati_panigale_mitsubishi")
    assert filtered["decoder"]["recognized_frames"] == 1
    with pytest.raises(CanLogError, match="unknown offline telemetry decoder"):
        analyze_capture_text(capture, decoder="guess")


def test_ducati_decoder_ignores_tx_and_caps_research_output():
    lines = ["1.0 T11 080 00 00 00 00 55 12 34 00"]
    lines += [f"{n + 2}.0 R11 080 00 00 00 00 55 12 34 00" for n in range(205)]
    decoder = analyze_capture_text("\n".join(lines), decoder="ducati_panigale_mitsubishi")["decoder"]
    assert decoder["ignored_tx_frames"] == 1
    assert decoder["recognized_frames"] == 205
    assert len(decoder["events"]) == 200 and decoder["omitted_events"] == 5
    assert decoder["events"][0]["direction"] == "Rx"


def test_savvycan_numeric_only_ids_are_hex_and_missing_bytes_are_rejected():
    header = 'Time Stamp,ID,Extended,Dir,Bus,LEN,D1,D2,D3,D4,D5,D6,D7,D8\n'
    capture = header + '1000000,080,0,Rx,0,8,00,00,00,00,55,12,34,00\n'
    result = analyze_capture_text(capture, decoder='ducati_panigale_mitsubishi')
    assert result['decoder']['events'][0]['values']['rpm'] == 0x1234
    with pytest.raises(CanLogError, match='missing SavvyCAN data byte'):
        analyze_capture_text(header + '1000000,080,0,Rx,0,8,00,,00,00,55,12,34,00\n')


def test_savvycan_fd_and_flexray_are_not_decoded_as_classic_can():
    header = 'Time Stamp,ID,Extended,Dir,Bus,LEN,D1,D2,D3,D4,D5,D6,D7,D8\n'
    for flag in ('FD+BRS', 'FR'):
        text = header + f'1000000,00000080,false,Rx,0,8,00,00,00,00,55,12,34,00,{flag},\n'
        with pytest.raises(CanLogError, match='CAN-FD and FlexRay'):
            analyze_capture_text(text, decoder='ducati_panigale_mitsubishi')


def test_byte_statistics_are_opt_in_filtered_and_split_by_format_and_direction():
    capture = '\n'.join([
        '1.0 R11 567 00 01',
        '2.0 R11 567 03 01',
        '3.0 R11 567 01',
        '4.0 R11 567 01 81',
        '5.0 T11 567 FF 10',
        '6.0 R29 567 FF 20',
        '7.0 R11 568 04 09',
    ])
    assert 'byte_stats' not in analyze_capture_text(capture)
    with pytest.raises(CanLogError, match='explicit CAN ID filter'):
        analyze_capture_text(capture, byte_stats=True)
    with pytest.raises(CanLogError, match='true or false'):
        analyze_capture_text(capture, '567', byte_stats='false')
    result = analyze_capture_text(capture, '567', byte_stats=True)
    stats = result['byte_stats']
    assert len(stats['groups']) == 3 and stats['omitted_groups'] == 0
    first, tx, ext = stats['groups']
    assert (first['id'], first['extended'], first['direction'], first['frames'], first['lengths']) == ('0x567', False, 'Rx', 4, [1, 2])
    assert first['bytes'] == [
        {'index': 1, 'samples': 4, 'minimum': 0, 'maximum': 3, 'changes': 2, 'varying_mask': 3},
        {'index': 2, 'samples': 3, 'minimum': 1, 'maximum': 129, 'changes': 1, 'varying_mask': 128},
    ]
    assert tx['direction'] == 'Tx' and not tx['extended']
    assert ext['direction'] == 'Rx' and ext['extended']
    assert result['frames'] == 6


def test_byte_statistics_ignore_empty_or_oversized_frames_and_bound_output():
    from guzzionboard.canlog import summarize_payload_bytes
    frames = [CanFrame(0, 1, False, b'\x01'), CanFrame(1, 1, False, b''),
              CanFrame(2, 1, False, b'\x02' * 9)]
    frames += [CanFrame(0, i, False, b'\x00') for i in range(2, 111)]
    result = summarize_payload_bytes(frames)
    assert len(result['groups']) == 100 and result['omitted_groups'] == 10
    first = result['groups'][0]
    assert first['frames'] == 3 and first['skipped_frames'] == 2
    assert first['lengths'] == [0, 1, 9] and first['bytes'][0]['samples'] == 1


def test_harley_hdlan_community_candidates_are_opt_in_and_bounded():
    capture = "\n".join([
        "1.0 R11 521 00 64 00 00 00 00 00 00",
        "2.0 R11 5C0 00 00 00 00 00 00 13 88",
        "3.0 R11 541 00 00 00 00 00 50 00 00",
        "4.0 R11 550 01 00 00 00 00 00",
        "5.0 R11 530 00 00 81 00 00 00 00 00",
        "6.0 R11 5C1 1D 74 00 00 00 00 00 00",
        "7.0 T11 521 00 FF 00 00 00 00 00 00",
        "8.0 R29 00000521 00 64 00 00 00 00 00 00",
        "9.0 R11 5C0 00 01",
    ])
    assert "decoder" not in analyze_capture_text(capture)
    result = analyze_capture_text(capture, decoder="harley_hdlan_community")["decoder"]
    assert result["recognized_frames"] == 6
    assert result["ignored_tx_frames"] == 1 and result["invalid_length_frames"] == 1
    assert [event["values"] for event in result["events"]] == [
        {"speed_kmh_candidate": 100, "source_byte_index": 1},
        {"odometer_km_candidate": 5000}, {"engine_temp_c_candidate": 80},
        {"clutch_candidate": True}, {"neutral_candidate": True, "status_byte": 0x81},
        {"rpm_candidate": 1885, "source_byte_index": 0},
    ]
    assert result["events"][0]["raw"] == "0064000000000000"
    assert analyze_capture_text(capture, "521", "harley_hdlan_community")["decoder"]["recognized_frames"] == 1


def test_harley_hdlan_rpm_fallback_and_output_limit():
    lines = ["1.0 R11 5C1 00 00 0F A0", "2.0 R11 5C1 00 00"]
    lines += [f"{i + 3}.0 R11 521 00 00 64 00" for i in range(205)]
    result = analyze_capture_text("\n".join(lines), decoder="harley_hdlan_community")["decoder"]
    assert result["events"][0]["values"] == {"rpm_candidate": 1000, "source_byte_index": 2}
    assert result["events"][1]["values"]["rpm_candidate"] is None
    assert result["events"][2]["values"] == {"speed_kmh_candidate": 100, "source_byte_index": 2}
    assert len(result["events"]) == 200 and result["omitted_events"] == 7


def test_yamaha_r9_source_decoder_is_opt_in_and_uses_exact_frames():
    from guzzionboard.canlog import analyze_capture_text
    capture = '\n'.join(['(1.0) can0 27C#0C80000A830000', '(2.0) can0 512#A0500000',
                         '(3.0) can0 27C#0102', '(4.0) can0 0000027C#0C80000A830000',
                         '5.0 T11 27C 0C 80 00 0A 83 00 00'])
    assert 'decoder' not in analyze_capture_text(capture)
    result = analyze_capture_text(capture, decoder='yamaha_r9_2026')['decoder']
    assert (result['recognized_frames'], result['invalid_length_frames'], result['ignored_tx_frames']) == (2, 1, 1)
    assert result['events'][0]['values'] == {'rpm_candidate': 1250, 'gear_raw_candidate': 3,
                                             'tcs_setting_candidate': 5, 'pwr_setting_candidate': 3}
    assert result['events'][1]['values'] == {'coolant_c_candidate': 70, 'air_c_candidate': 20}


def test_every_offered_decoder_dispatches_and_every_decoder_is_offered():
    """The UI <option> list and OFFLINE_DECODERS must not drift apart.

    Regression: the panel offered Kawasaki, KTM, Triumph and Zero decoders that
    _capture_report rejected outright with "unknown offline telemetry decoder",
    so picking one of them failed instead of decoding.
    """
    import re
    from pathlib import Path
    html = (Path(__file__).resolve().parent.parent / "web" / "index.html").read_text()
    select = re.search(r'<select id="canlogDecoder">(.*?)</select>', html, re.S)
    assert select, "the offline decoder select is missing from web/index.html"
    offered = set(re.findall(r'<option value="([^"]*)"', select.group(1))) - {""}
    assert offered == set(OFFLINE_DECODERS), offered ^ set(OFFLINE_DECODERS)
    assert f"The {len(OFFLINE_DECODERS)} optional offline decoders" in html, (
        f"web/index.html prose decoder count drifted from len(OFFLINE_DECODERS)={len(OFFLINE_DECODERS)}"
    )

    root = Path(__file__).resolve().parent.parent
    demo_js = (root / "web" / "demo-lab.js").read_text(encoding="utf-8")
    demo_block = re.search(r"var DEMO_OFFLINE_DECODERS = \{(.*?)\};", demo_js, re.S)
    assert demo_block, "DEMO_OFFLINE_DECODERS map is missing from web/demo-lab.js"
    demo_keys = set(re.findall(r"\b([a-z0-9_]+)\s*:", demo_block.group(1)))
    assert demo_keys == set(OFFLINE_DECODERS), demo_keys ^ set(OFFLINE_DECODERS)

    app_js = (root / "web" / "app.js").read_text(encoding="utf-8")
    ecu_map_block = re.search(r"const ECU_OFFLINE_DECODER = \{(.*?)\};", app_js, re.S)
    assert ecu_map_block, "ECU_OFFLINE_DECODER map is missing from web/app.js"
    ecu_dir = root / "guzzionboard" / "catalog" / "ecus"
    for ecu_id, dec_key in re.findall(r"\b([a-z0-9_]+)\s*:\s*'([^']+)'", ecu_map_block.group(1)):
        assert (ecu_dir / f"{ecu_id}.json").is_file(), f"unknown ECU {ecu_id} in ECU_OFFLINE_DECODER"
        assert dec_key in OFFLINE_DECODERS, f"unknown decoder {dec_key} in ECU_OFFLINE_DECODER"
    required_top = {
        "profile", "events", "recognized_frames",
        "invalid_length_frames", "ignored_tx_frames", "omitted_events",
    }
    required_event = {"timestamp", "id", "direction", "raw", "values"}
    sample_lines = {
        "bmw_r1200gs_k25_can": "1.0 R11 10C 00 00 00 00 00 00 00 00\n",
        "cfmoto_450mt_can": "1.0 R11 110 00 00 00 00 00 00 00 00\n",
        "ducati_panigale_mitsubishi": "1.0 R11 100 00 00 00 00 00 00 00 00\n",
        "energica_bms_can": "1.0 R11 200 1E 2B 62 21 0C E4 FF 9C\n",
        "harley_hdlan_community": "1.0 R11 1F0 00 00 00 00 00 00 00 00\n",
        "indian_springfield_can": "1.0 R29 18F00400 00 00 00 40 1F 00 00 84\n",
        "kawasaki_kds3_can": "1.0 R11 100 1B 58 00 00 00 00\n",
        "kawasaki_ninja7_can": "1.0 R11 282 00 64 00 00 00 00 00 00\n",
        "ktm_1390_can": "1.0 R11 120 0B 71 08 08 87 00 00 85\n",
        "ktm_690_can": "1.0 R11 120 1B 58 00 00 00 00 00 00\n",
        "triumph_can": "1.0 R11 540 00 00 00 00 00 00 00 00\n",
        "yamaha_cp3_can": "1.0 R11 268 00 01 00 00 08 00\n",
        "yamaha_r9_2026": "1.0 R11 27C 00 00 00 00 00 00 00\n",
        "zero_can": "1.0 R11 281 00 00 00 00 10 27 00 00\n",
        "zero_sr_battery_can": "1.0 R29 0B57ED14 00 00 00 00 00 00 00 00\n",
    }
    for key, module_name in OFFLINE_DECODERS.items():
        module = importlib.import_module(f"guzzionboard.{module_name}")
        assert callable(module.decode_capture), module_name
        # Derive a guaranteed-matching frame when not listed explicitly above.
        line = sample_lines.get(key)
        if hasattr(module, "MIN_LENGTH") and key == "harley_hdlan_community":
            fid, flen = next(iter(module.MIN_LENGTH.items()))
            line = f"1.0 R11 {fid:X} " + " ".join(["00"] * flen) + "\n"
        assert line is not None, f"add sample_lines entry for {key}"
        result = analyze_capture_text(line, decoder=key)
        dec = result["decoder"]
        assert dec["profile"] == module.PROFILE
        assert required_top <= set(dec), (key, set(dec))
        assert dec["recognized_frames"] == 1, key
        ev = dec["events"][0]
        assert required_event <= set(ev), (key, set(ev))
        assert isinstance(ev["id"], str) and ev["id"].startswith("0x"), (key, ev["id"])
        assert isinstance(ev["raw"], str) and isinstance(ev["values"], dict), key
        if key != "ducati_panigale_mitsubishi":
            assert f"'{module.PROFILE}'" in app_js, f"web/app.js missing label for {module.PROFILE}"
