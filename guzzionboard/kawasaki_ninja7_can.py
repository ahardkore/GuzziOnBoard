"""Kawasaki Ninja 7 Hybrid (2024+) passive CAN broadcast decoder (offline).

Reimplemented read-only from Matt Githens' MIT-licensed kawasaki-can-hack
(CAN_DECODE.md and scripts/kawasaki_can_monitor.py), revision
26820ddf88d682c7071b0825252c7fa0b82c709a; see
LICENSES/Kawasaki-CAN-Hack-MIT.txt.

Single-motorcycle observation set (key-ON, engine-OFF for most IDs;
GuzziOnBoard has not tested this decoder on hardware). Separate from
kawasaki_kds3_can (2010+ Concours 14 / 1400GTR) and from the active
KWP-on-CAN session in guzzionboard/protocol/kawasaki_ninja7.py.

Broadcast IDs (11-bit classic CAN, 500 kbit/s):
  0x050 ride mode: byte0 (0=eco_off, 1=hybrid, 2=sport)
  0x054 ride mode + EV: byte0 EV flag (bit 6 / 0x40), byte1 mode
        (1=sport_hybrid, 2=eco_hybrid, 3=eco_auto, 6=walk)
  0x121 gear position: bytes 0-1 (00 00=neutral, 01 00=in_gear)
  0x222 status flag: bytes 0-1 BE (0x0020=key_on)
  0x271/0x272/0x273 ASCII ECU ID parts 1-3 (concatenates to 17-char ID/VIN)
  0x280 full status: byte0 constant 0x64, byte1 EV flag, byte2 mode
        (0x11=sport_hybrid, 0x12=eco_hybrid, 0x13=eco_auto, 0x16=walk,
        0x19=key_off), byte4 gear (0x45=neutral, 0x55=in_gear),
        byte5 engine flag (0x04=engine/HEV, 0x00=EV/startup)
  0x282 battery voltage: byte1 / 8.0 V (matches KWP2000 PID 0x76)
  0x284 temp tracking A: byte1 raw drift, bytes 4..6 each (raw - 40) degC
  0x720 6 temperature sensors: IAT1=(b0b1)/256, IAT2=(b2b3)/256,
        T3..T6 = b4..b7 - 40 degC
  0x728 heartbeat: byte0 (observed 0x0E)

Passive only; no diagnostic session, no security access, no write path.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .canlog import CanFrame

PROFILE = 'kawasaki_ninja7_can'

MIN_LENGTH = {
    0x050: 1,
    0x054: 2,
    0x121: 2,
    0x222: 2,
    0x271: 1,
    0x272: 1,
    0x273: 1,
    0x280: 6,
    0x282: 2,
    0x284: 7,
    0x720: 8,
    0x728: 1,
}
_RIDE_MODES_050 = {0: 'eco_off', 1: 'hybrid', 2: 'sport'}
_DRIVE_MODES_054 = {1: 'sport_hybrid', 2: 'eco_hybrid', 3: 'eco_auto', 6: 'walk'}
_DRIVE_MODES_280 = {
    0x11: 'sport_hybrid',
    0x12: 'eco_hybrid',
    0x13: 'eco_auto',
    0x16: 'walk',
    0x19: 'key_off',
}
_POWERTRAIN_STATES = {
    0x9D: 'hybrid',
    0x5D: 'ev',
    0x95: 'transition_hybrid',
    0x55: 'transition_ev',
    0x1D: 'startup',
}
_GEAR_STATES_280 = {0x45: 'neutral', 0x55: 'in_gear'}
_ECU_ID_PARTS = {0x271: 1, 0x272: 2, 0x273: 3}
MAX_EVENTS = 200


def _clean_ascii(raw: bytes) -> str:
    return raw.rstrip(b'\x00').decode('ascii', errors='replace')


def decode_frame(frame: CanFrame) -> dict[str, Any] | None:
    if frame.extended or frame.id not in MIN_LENGTH:
        return None
    data = bytes(frame.data)
    if len(data) < MIN_LENGTH[frame.id]:
        return None
    fid = frame.id
    values: dict[str, Any]
    if fid == 0x050:
        values = {
            'ride_mode_raw': data[0],
            'ride_mode_candidate': _RIDE_MODES_050.get(data[0], 'unknown'),
        }
    elif fid == 0x054:
        values = {
            'ev_flag_raw': data[0],
            'ev_bit_set': bool(data[0] & 0x40),
            'powertrain_state_candidate': _POWERTRAIN_STATES.get(data[0], 'unknown'),
            'drive_mode_raw': data[1],
            'drive_mode_candidate': _DRIVE_MODES_054.get(data[1], 'unknown'),
        }
    elif fid == 0x121:
        values = {
            'gear_raw': (data[0] << 8) | data[1],
            'neutral': data[0] == 0 and data[1] == 0,
            'in_gear': data[0] == 1 and data[1] == 0,
        }
    elif fid == 0x222:
        word = (data[0] << 8) | data[1]
        values = {'status_raw': word, 'key_on_candidate': word == 0x0020}
    elif fid in _ECU_ID_PARTS:
        values = {
            'ecu_id_part': _ECU_ID_PARTS[fid],
            'ecu_id_ascii': _clean_ascii(data),
        }
    elif fid == 0x280:
        values = {
            'header_raw': data[0],
            'ev_flag_raw': data[1],
            'ev_bit_set': bool(data[1] & 0x40),
            'powertrain_state_candidate': _POWERTRAIN_STATES.get(data[1], 'unknown'),
            'drive_mode_raw': data[2],
            'drive_mode_candidate': _DRIVE_MODES_280.get(data[2], 'unknown'),
            'gear_flag_raw': data[4],
            'gear_state_candidate': _GEAR_STATES_280.get(data[4], 'unknown'),
            'engine_flag_raw': data[5],
            'engine_active_candidate': data[5] == 0x04,
        }
    elif fid == 0x282:
        values = {'battery_v_candidate': data[1] / 8.0}
    elif fid == 0x284:
        values = {
            'drift_raw': data[1],
            'temp_c_candidates': [data[4] - 40, data[5] - 40, data[6] - 40],
        }
    elif fid == 0x720:
        values = {
            'iat1_c_candidate': round(((data[0] << 8) | data[1]) / 256.0, 2),
            'iat2_c_candidate': round(((data[2] << 8) | data[3]) / 256.0, 2),
            'temp3_c_candidate': data[4] - 40,
            'temp4_c_candidate': data[5] - 40,
            'temp5_c_candidate': data[6] - 40,
            'temp6_c_candidate': data[7] - 40,
        }
    else:  # 0x728
        values = {'heartbeat_raw': data[0]}
    return {
        'timestamp': frame.timestamp,
        'id': f'0x{fid:X}',
        'direction': frame.direction or 'unknown',
        'raw': data.hex().upper(),
        'values': values,
    }


def decode_capture(frames: Iterable[CanFrame]) -> dict[str, Any]:
    events: list[dict[str, Any]] = []
    recognized = invalid = ignored_tx = 0
    for frame in frames:
        if frame.extended or frame.id not in MIN_LENGTH:
            continue
        if (frame.direction or '').lower().startswith('t'):
            ignored_tx += 1
            continue
        decoded = decode_frame(frame)
        if decoded is None:
            invalid += 1
            continue
        recognized += 1
        if len(events) < MAX_EVENTS:
            events.append(decoded)
    return {
        'profile': PROFILE,
        'events': events,
        'recognized_frames': recognized,
        'invalid_length_frames': invalid,
        'ignored_tx_frames': ignored_tx,
        'omitted_events': max(0, recognized - len(events)),
    }
