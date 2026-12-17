"""Kawasaki KDS3-era CAN broadcast decoder (offline, read-only research).

Source: Arduino forum thread "Kawasaki KDS3 CAN protocol"
(forum.arduino.cc/t/1455097, post #3 by ec2021, 2026-08, reposting the
observed message tables from zggtr.org/index.php?topic=20461.0 for the
2010+ Kawasaki Concours 14 / 1400GTR, corroborated on a 2011 Concours 14
by maxkazoo in post #6); cited in docs/CAPTURE_SEARCH_2026-11-03.md Round 25.
No license (forum post); cited as protocol reference only. Candidate-grade:
single-model forum observation set, not a verified capture.

Broadcast IDs (11-bit, classic CAN, 500 kbit/s):
  0x010 front/rear wheel speed (byte layout not specified in source)
  0x018 brake status (byte0: 8=off, 0=depressed)
  0x050 KTRC button, 0x058 KACT button, 0x060 mode/ECO button (Tables 3-5)
  0x100 RPM: bytes 0-1 big-endian, ~1 rpm/bit (DLC 6)
  0x110 vehicle speed: bytes 0-1 big-endian raw (DLC 6; note Maxkazoo's later
        Kawasaki-CAN-Torque-Adapter DataConversion.cpp @ ce06cf7ab28a assumes
        BE16 / 10 km/h and adds 0x32F raw fuel flow)
  0x120 water temp: bytes 0-1 big-endian - 40 degC (DLC 6; per post #1 /
        Table 2 — note Maxkazoo's later DataConversion.cpp @ ce06cf7ab28a uses
        Data1 - 60 degC instead; cross-check against dash/ambient on hardware)
  0x121 gear: byte0 gear (0=N, 1-6), byte1 neutral flag (0x01/0x00) (DLC 2)
  0x130 TPMS display: front/rear pressure in 0.2 PSI + warning bits (DLC 4)
  0x220 ignition status (0=off, 1=on)
  0x221 observed in source Table 1 with no assigned meaning (unlabeled)
  0x223 steering lock status (0=locked, 1=unlocked)
  0x224 KTRC mode (0=disabled, 1=enabled)
  0x225 KACT mode (1=low combined, 2=high combined)
  0x227 ECO mode (0=off, 1=on)
  0x230 KTRC error (raw bytes; bit layout not specified in source)
  0x321 engine status (1=cranking/running, 5=stopped)
  0x695/0x696 front/rear TPMS sensor messages (DLC 8):
    - data[7] == 0x00: data[4] pressure (0.2 PSI), data[5] counter,
      data[6] repeated pressure (0.2 PSI)
    - 0x695 with data[7] == 0xFF ("Unknown Pressure Sensor"):
      data[0..3] sensor ID, data[5] pressure (0.2 PSI)
  0x700-0x7FF diagnostic request/response range (not decoded here)

Passive only; no diagnostic session, no write path.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .canlog import CanFrame

PROFILE = 'kawasaki_kds3_can'

FRAME_LENGTHS = {
    0x010: 8, 0x018: 8, 0x050: 8, 0x058: 8, 0x060: 8,
    0x100: 6, 0x110: 6, 0x120: 6, 0x121: 2, 0x130: 4,
    0x220: 8, 0x221: 8, 0x223: 8, 0x224: 8, 0x225: 8, 0x227: 8, 0x230: 8,
    0x321: 8, 0x695: 8, 0x696: 8,
}
_BUTTON_NAMES = {0x050: 'ktrc', 0x058: 'kact', 0x060: 'mode_eco'}
_BOOL_STATUS_NAMES = {
    0x220: 'ignition_on',
    0x223: 'steering_unlocked',
    0x224: 'ktrc_enabled',
    0x227: 'eco_on',
}
MAX_EVENTS = 200


def _psi_tenths(byte_val: int) -> float:
    return round(byte_val * 0.2, 1)


def decode_frame(frame: CanFrame) -> dict[str, Any] | None:
    if frame.extended or frame.id not in FRAME_LENGTHS:
        return None
    data = bytes(frame.data)
    if len(data) != FRAME_LENGTHS[frame.id]:
        return None
    fid = frame.id
    values: dict[str, Any]
    if fid == 0x010:
        # Source Table 1 lists "Front/Rear Wheel Speed" without byte offsets/scale.
        values = {'wheel_speed_raw': data.hex().upper()}
    elif fid == 0x018:
        values = {'brake_depressed': data[0] == 0, 'brake_released': data[0] == 8}
    elif fid in _BUTTON_NAMES:
        values = {'button': _BUTTON_NAMES[fid], 'button_state_raw': data[0]}
    elif fid == 0x100:
        values = {'rpm_candidate': (data[0] << 8) | data[1]}
    elif fid == 0x110:
        values = {'speed_raw_candidate': (data[0] << 8) | data[1]}
    elif fid == 0x120:
        values = {'coolant_c_candidate': ((data[0] << 8) | data[1]) - 40}
    elif fid == 0x121:
        values = {'gear_candidate': data[0], 'neutral_flag': bool(data[1])}
    elif fid == 0x130:
        values = {
            'tpms_front_psi_candidate': _psi_tenths(data[0]),
            'tpms_rear_psi_candidate': _psi_tenths(data[1]),
            'tpms_front_warn': bool(data[2]),
            'tpms_rear_warn': bool(data[3]),
        }
    elif fid == 0x221:
        # Observed in source Table 1 with an empty usage cell (not steering lock).
        values = {'unlabeled_status_raw': data[0]}
    elif fid == 0x225:
        values = {
            'kact_mode_raw': data[0],
            'kact_low_combined': data[0] == 1,
            'kact_high_combined': data[0] == 2,
        }
    elif fid in _BOOL_STATUS_NAMES:
        values = {_BOOL_STATUS_NAMES[fid]: bool(data[0])}
    elif fid == 0x230:
        values = {'ktrc_error_raw': data.hex().upper()}
    elif fid == 0x321:
        values = {'engine_running': data[0] == 1, 'engine_stopped': data[0] == 5}
    else:  # 0x695 / 0x696 TPMS sensor messages (Table 2)
        if fid == 0x695 and data[7] == 0xFF:
            values = {
                'side': 'unknown',
                'sensor_id_raw': data[:4].hex().upper(),
                'tpms_sensor_psi_candidate': _psi_tenths(data[5]),
            }
        elif data[7] == 0x00:
            values = {
                'side': 'front' if fid == 0x695 else 'rear',
                'tpms_sensor_psi_candidate': _psi_tenths(data[4]),
                'counter': data[5],
                'tpms_sensor_psi_repeat_candidate': _psi_tenths(data[6]),
            }
        else:
            values = {
                'side': 'front' if fid == 0x695 else 'rear',
                'tpms_raw': data.hex().upper(),
            }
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
        if frame.extended or frame.id not in FRAME_LENGTHS:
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
