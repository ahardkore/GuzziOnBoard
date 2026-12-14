"""Offline protocol vectors from pinned source review; not hardware validation."""
import pytest

from guzzionboard import experimental_writers as builders
from guzzionboard import iaw_5am_write as five
from guzzionboard.protocol.kwp2000 import encode_request

TOKEN = builders.CONFIRM_TOKEN


def test_5am_session_timing_and_download_match_documented_pdus():
    session, timing = five.write_session_frames(confirm_token=TOKEN)
    assert session == encode_request(bytes.fromhex('10 85 03'), force_long=True)
    assert timing == encode_request(bytes.fromhex('83 03 1e 02 0a 14 00'), force_long=True)
    assert five.download_frame(0x4000, 0x4c000, confirm_token=TOKEN) == encode_request(
        bytes.fromhex('34 00 40 00 33 04 c0 00'), force_long=True)


def test_5am_transfer_has_no_invented_counter_or_length_prefix():
    blob = bytes(range(255)) + b'\x42'
    frames = five.transfer_data_frames(blob, confirm_token=TOKEN)
    assert len(frames) == 2
    assert frames[0] == encode_request(b'\x36' + blob[:254], force_long=True)
    assert frames[1] == encode_request(b'\x36' + blob[254:], force_long=True)
    assert b''.join(frame[5:-1] for frame in frames) == blob


def test_5am_default_records_match_pinned_source():
    frames = five.full_write_plan(bytes(0x50000), bytes.fromhex('27882789'), confirm_token=TOKEN)
    records = [frame[4:-1] for frame in frames if frame[4] == 0x3b]
    assert records == [bytes.fromhex('3b 98 20'), bytes.fromhex('3b 99 20 18 01 01')]
    assert all(frame[-1] == sum(frame[:-1]) & 255 for frame in frames)


def test_kwp_builder_rejects_length_overflow():
    with pytest.raises(ValueError, match='length'):
        builders._kwp2000_frame(0x36, bytes(255), confirm_token=TOKEN)


def test_uds_download_alfid_encodes_independent_field_widths():
    assert builders.uds_request_download(0, 0x8000, 0x1000, confirm_token=TOKEN) == bytes.fromhex(
        '07 34 00 22 80 00 10 00')
    assert builders.uds_request_download(0, 0x80, 0x1000, confirm_token=TOKEN) == bytes.fromhex(
        '06 34 00 21 80 10 00')
    with pytest.raises(ValueError, match='segmentation'):
        builders.uds_request_download(0, 0x100000, 0x100000, confirm_token=TOKEN)
    with pytest.raises(ValueError):
        builders.uds_request_download(0, 0, 0, confirm_token=TOKEN)
    with pytest.raises(ValueError, match='segmentation'):
        builders.uds_frame(0x36, bytes(64), confirm_token=TOKEN)


def test_miug4_and_11mp_selector_correction_does_not_enable_hardware():
    from guzzionboard.catalog import load_catalog

    for name in ('miug4', '11mp'):
        profile = load_catalog(overlays=False).ecu(name)
        assert profile.session['physical_supported'] is False
        assert profile.memory['write_supported'] is False
        assert profile.memory['read_supported'] is False
        assert 'ISO 15765-4' in profile.notes
        assert 'selector 3' in profile.notes or 'selector 3' in profile.notes.lower()
        assert 'ISO 9141-2, not ISO-TP' not in profile.notes
