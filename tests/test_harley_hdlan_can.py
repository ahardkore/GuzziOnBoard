"""Direct unit tests for guzzionboard.harley_hdlan_can."""
from __future__ import annotations

from guzzionboard.canlog import CanFrame
from guzzionboard.harley_hdlan_can import MAX_EVENTS, MIN_LENGTH, PROFILE, decode_capture


def _frame(can_id: int, data: bytes | list[int], *, direction: str = "Rx", extended: bool = False, ts: float = 1.0):
    return CanFrame(timestamp=ts, id=can_id, extended=extended, data=bytes(data), direction=direction)


def test_decodes_all_six_hdlan_ids_including_fallbacks():
    frames = [
        _frame(0x521, [0x00, 88, 0x00]),                        # primary byte 1
        _frame(0x521, [0x00, 0x00, 64]),                        # fallback byte 2
        _frame(0x521, [0x00, 0x00]),                            # 2-byte zero (no fallback)
        _frame(0x5C0, [0, 0, 0, 0, 0, 0x01, 0x23, 0x45]),       # odometer BE24
        _frame(0x541, [0, 0, 0, 0, 0, 92]),                     # engine temp
        _frame(0x550, [0x01]),                                  # clutch pulled
        _frame(0x550, [0x00]),                                  # clutch released
        _frame(0x530, [0, 0, 0x80]),                            # neutral
        _frame(0x530, [0, 0, 0x02]),                            # not neutral
        _frame(0x5C1, [0x1F, 0x40]),                            # RPM 2000 @ bytes 0..1
        _frame(0x5C1, [0x00, 0x00, 0x0F, 0xA0]),                # RPM 1000 @ bytes 2..3 fallback
        _frame(0x5C1, [0xFF, 0xFF, 0x00, 0x00]),                # out-of-range -> None
    ]
    res = decode_capture(frames)
    assert res["profile"] == PROFILE
    assert res["recognized_frames"] == 12
    assert res["invalid_length_frames"] == 0
    assert res["ignored_tx_frames"] == 0
    assert res["omitted_events"] == 0

    vals = [ev["values"] for ev in res["events"]]
    assert vals[0] == {"speed_kmh_candidate": 88, "source_byte_index": 1}
    assert vals[1] == {"speed_kmh_candidate": 64, "source_byte_index": 2}
    assert vals[2] == {"speed_kmh_candidate": 0, "source_byte_index": 1}
    assert vals[3] == {"odometer_km_candidate": 0x012345}
    assert vals[4] == {"engine_temp_c_candidate": 92}
    assert vals[5] == {"clutch_candidate": True}
    assert vals[6] == {"clutch_candidate": False}
    assert vals[7] == {"neutral_candidate": True, "status_byte": 0x80}
    assert vals[8] == {"neutral_candidate": False, "status_byte": 0x02}
    assert vals[9] == {"rpm_candidate": 2000, "source_byte_index": 0}
    assert vals[10] == {"rpm_candidate": 1000, "source_byte_index": 2}
    assert vals[11] == {"rpm_candidate": None, "source_byte_index": 2}
    assert set(MIN_LENGTH) == {0x521, 0x5C0, 0x541, 0x550, 0x530, 0x5C1}


def test_filters_invalid_lengths_tx_extended_and_unknown_ids():
    frames = [
        _frame(0x521, [0x01], direction=""),          # too short
        _frame(0x550, bytes(9)),                      # > 8 bytes (invalid classic CAN)
        _frame(0x550, [0x01], direction="Tx"),        # TX ignored
        _frame(0x550, [0x01], direction="tx"),        # lowercase tx ignored
        _frame(0x550, [0x01], extended=True),         # extended ignored
        _frame(0x123, [0x01, 0x02]),                  # unknown ignored
        _frame(0x550, [0x01], direction=""),          # unknown direction accepted
    ]
    res = decode_capture(frames)
    assert res["recognized_frames"] == 1
    assert res["invalid_length_frames"] == 2
    assert res["ignored_tx_frames"] == 2
    assert res["events"][0]["direction"] == "unknown"


def test_caps_events_at_max_events():
    total = MAX_EVENTS + 15
    res = decode_capture(_frame(0x550, [0x01], ts=float(i)) for i in range(total))
    assert res["recognized_frames"] == total
    assert len(res["events"]) == MAX_EVENTS
    assert res["omitted_events"] == 15
