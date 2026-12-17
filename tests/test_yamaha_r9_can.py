"""Direct unit tests for guzzionboard.yamaha_r9_can."""
from __future__ import annotations

import pytest

from guzzionboard.canlog import CanFrame
from guzzionboard.yamaha_r9_can import FRAME_LENGTHS, MAX_EVENTS, PROFILE, decode_capture


def _frame(can_id: int, data: bytes | list[int], *, direction: str = "Rx", extended: bool = False, ts: float = 1.0):
    return CanFrame(timestamp=ts, id=can_id, extended=extended, data=bytes(data), direction=direction)


def test_decodes_rpm_mode_and_temperature_frames():
    frames = [
        # 0x27C (7 bytes): rpm=((0x10*256+0x00)*100)//256 = 1600, tcs=(0x0A>>1)&15=5, gear=0xC3&7=3, pwr=(0xC3>>6)+1=4
        _frame(0x27C, [0x10, 0x00, 0x00, 0x0A, 0xC3, 0x00, 0x00]),
        # 0x512 (4 bytes): coolant=((0xA0*25)//4-300)/10 = 70.0, air=((0x50*25)//4-300)/10 = 20.0
        _frame(0x512, [0xA0, 0x50, 0x00, 0x00]),
        # Sub-zero / fractional scaling check: ((0x00*25)//4-300)/10 = -30.0, ((0x01*25)//4-300)/10 = -29.4
        _frame(0x512, [0x00, 0x01, 0x00, 0x00]),
    ]
    res = decode_capture(frames)
    assert res["profile"] == PROFILE
    assert FRAME_LENGTHS == {0x27C: 7, 0x512: 4}
    assert res["recognized_frames"] == 3
    assert res["invalid_length_frames"] == 0
    assert res["ignored_tx_frames"] == 0
    assert res["omitted_events"] == 0
    assert res["events"][0]["values"] == {
        "rpm_candidate": 1600,
        "gear_raw_candidate": 3,
        "tcs_setting_candidate": 5,
        "pwr_setting_candidate": 4,
    }
    assert res["events"][1]["values"] == {"coolant_c_candidate": 70.0, "air_c_candidate": 20.0}
    assert res["events"][2]["values"]["coolant_c_candidate"] == pytest.approx(-30.0)
    assert res["events"][2]["values"]["air_c_candidate"] == pytest.approx(-29.4)


def test_filters_wrong_lengths_tx_extended_and_unknown_ids():
    frames = [
        _frame(0x27C, bytes(6)),                  # too short (needs exact 7)
        _frame(0x27C, bytes(8)),                  # too long (needs exact 7)
        _frame(0x512, bytes(3)),                  # too short (needs exact 4)
        _frame(0x512, bytes(5)),                  # too long (needs exact 4)
        _frame(0x512, bytes(4), direction="Tx"),
        _frame(0x512, bytes(4), direction="tx"),
        _frame(0x512, bytes(4), extended=True),
        _frame(0x123, bytes(4)),
        _frame(0x512, [0x50, 0x50, 0, 0], direction=""),
    ]
    res = decode_capture(frames)
    assert res["recognized_frames"] == 1
    assert res["invalid_length_frames"] == 4
    assert res["ignored_tx_frames"] == 2
    assert res["events"][0]["direction"] == "unknown"


def test_caps_events_at_max_events():
    total = MAX_EVENTS + 10
    res = decode_capture(_frame(0x512, [0x50, 0x50, 0, 0], ts=float(i)) for i in range(total))
    assert res["recognized_frames"] == total
    assert len(res["events"]) == MAX_EVENTS
    assert res["omitted_events"] == 10
