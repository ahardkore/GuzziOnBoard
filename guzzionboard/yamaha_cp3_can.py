"""Yamaha Tracer 9 / CP3 (2021-2024, RN70) passive CAN decoder (read-only).

Attribution (CC BY 4.0 data / MIT code): yamaha-cp3-can contributors,
https://github.com/bratukh/yamaha-cp3-can (commit ``57a36db5119b``, 2026-11-24).
See ``LICENSES/Yamaha-CP3-CAN-MIT-CCBY4.txt``. The upstream DBC
(``dbc/yamaha_cp3_2021-2024.dbc``) is **not** vendored; its 18 ``BO_`` frame
layouts and 48 unsigned Motorola (``@0+``, big-endian) signals are cleanly
reimplemented here with hypothesis signals labeled ``_hypothesis`` and all
values kept candidate-scoped.

Observed on a single 2022 Yamaha Tracer 9 (base, RN70, EU Euro 5, ECU SW
``12165003``) at 500 kbit/s, 11-bit IDs (1071 fps). Other trims (GT/GT+) and
CP3 siblings (MT-09, XSR900, Niken GT) are unchecked. Five IDs (``0x22B``,
``0x22E``, ``0x245``, ``0x25C``, ``0x590``) are observed but undecoded in the
source and reported with ``{'observed_undecoded': True}``.

Passive offline decode only; no TX, no OBD-II/UDS polling, no vehicle ID.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .canlog import CanFrame

PROFILE = 'yamaha_cp3_2021_2024'

FRAME_LENGTHS: dict[int, int] = {
    0x205: 8, 0x209: 6, 0x215: 8, 0x226: 7, 0x22A: 2, 0x22B: 2,
    0x22E: 2, 0x23A: 3, 0x23E: 4, 0x245: 1, 0x250: 8, 0x254: 8,
    0x258: 8, 0x25C: 4, 0x260: 8, 0x268: 6, 0x401: 1, 0x590: 4,
}
UNDECODED_IDS = {0x22B, 0x22E, 0x245, 0x25C, 0x590}
MAX_EVENTS = 200

_RIDE_MODE = {0: 'D-MODE 1', 1: 'D-MODE 2', 2: 'D-MODE 3', 3: 'D-MODE 4'}
_TCS_MODE = {0: 'off_unconfirmed', 1: 'TCS 1', 2: 'TCS 2', 3: 'TCS M'}
_BC_MODE = {1: 'BC1', 2: 'BC2'}
_ACCEL_LEVEL = {0: 0, 1: 4, 2: 2, 3: 6, 4: 1, 5: 5, 6: 3, 7: 7}


def _motorola_u(data: bytes, start_bit: int, length: int) -> int:
    """Extract an unsigned DBC Motorola (``@0+``) bitfield from ``start_bit``."""
    val = 0
    byte_idx = start_bit // 8
    bit_idx = start_bit % 8
    for _ in range(length):
        val = (val << 1) | ((data[byte_idx] >> bit_idx) & 1)
        bit_idx -= 1
        if bit_idx < 0:
            byte_idx += 1
            bit_idx = 7
    return val


def decode_frame(frame_id: int, data: bytes) -> dict[str, Any] | None:
    """Decode one Yamaha CP3 2021-2024 11-bit frame; None if unknown/bad DLC."""
    expected = FRAME_LENGTHS.get(frame_id)
    if expected is None or len(data) != expected:
        return None
    if frame_id in UNDECODED_IDS:
        return {'observed_undecoded': True}
    if frame_id == 0x205:
        front = round(_motorola_u(data, 7, 16) * 0.00990099, 3)
        rear = round(_motorola_u(data, 23, 16) * 0.00990099, 3)
        lvl_raw = _motorola_u(data, 43, 3)
        return {
            'wheel_speed_front_kmh': front,
            'wheel_speed_rear_kmh': rear,
            'wheel_slip_kmh': round(rear - front, 3),
            'accel_level_hypothesis': _ACCEL_LEVEL.get(lvl_raw, lvl_raw),
        }
    if frame_id == 0x209:
        rm = _motorola_u(data, 39, 2)
        return {
            'engine_rpm': round(_motorola_u(data, 7, 16) * 0.390625, 2),
            'gear_actual': _motorola_u(data, 31, 3),
            'tcs_level': _motorola_u(data, 28, 4),
            'start_flag_hypothesis': _motorola_u(data, 24, 1),
            'gear_requested': _motorola_u(data, 34, 3),
            'ride_mode': _RIDE_MODE.get(rm, f'raw_{rm}'),
            'shift_window_bits_hypothesis': _motorola_u(data, 43, 2),
        }
    if frame_id == 0x215:
        rm = _motorola_u(data, 63, 2)
        tm = _motorola_u(data, 33, 2)
        return {
            'throttle_valve_raw_hypothesis': _motorola_u(data, 7, 16),
            'throttle_grip_raw': _motorola_u(data, 23, 16),
            'tcs_mode': _TCS_MODE.get(tm, f'raw_{tm}'),
            'grip_closed': bool(_motorola_u(data, 37, 1)),
            'assist_level_b_hypothesis': _motorola_u(data, 41, 2),
            'qs_down_enabled': bool(_motorola_u(data, 43, 1)),
            'qs_up_enabled': bool(_motorola_u(data, 45, 1)),
            'tcs_level': _motorola_u(data, 50, 2),
            'ride_mode': _RIDE_MODE.get(rm, f'raw_{rm}'),
        }
    if frame_id == 0x226:
        rm = _motorola_u(data, 7, 2)
        tm = _motorola_u(data, 31, 8)
        bc = _motorola_u(data, 41, 2)
        return {
            'ride_mode': _RIDE_MODE.get(rm, f'raw_{rm}'),
            'tcs_level': _motorola_u(data, 3, 2),
            'assist_level_a_hypothesis': _motorola_u(data, 1, 2),
            'qs_down_enabled': bool(_motorola_u(data, 8, 1)),
            'tcs_mode': _TCS_MODE.get(tm, f'raw_{tm}'),
            'bc_mode': _BC_MODE.get(bc, f'raw_{bc}'),
            'assist_level_b_hypothesis': _motorola_u(data, 43, 2),
            'qs_up_enabled': bool(_motorola_u(data, 45, 1)),
        }
    if frame_id == 0x22A:
        return {'brake_switch': bool(_motorola_u(data, 11, 1))}
    if frame_id == 0x23A:
        return {'wake_phase_hypothesis': _motorola_u(data, 7, 8)}
    if frame_id == 0x23E:
        return {
            'coolant_temp_c': round(_motorola_u(data, 7, 8) * 0.625 - 30, 3),
            'ambient_temp_c': round(_motorola_u(data, 15, 8) * 0.625 - 30, 3),
            'load_counter_hypothesis': _motorola_u(data, 23, 16),
        }
    if frame_id == 0x250:
        return {
            'accel_x_g': round(_motorola_u(data, 7, 16) * 0.001008 - 7.056, 4),
            'accel_y_g': round(_motorola_u(data, 23, 16) * 0.001008 - 7.056, 4),
            'accel_z_g': round(_motorola_u(data, 39, 16) * 0.001008 - 7.056, 4),
            'power_up_flags_hypothesis': _motorola_u(data, 55, 8),
        }
    if frame_id == 0x254:
        return {
            'roll_rate_dps': round(_motorola_u(data, 7, 16) * 0.01 - 300, 2),
            'pitch_rate_dps': round(_motorola_u(data, 23, 16) * 0.01 - 300, 2),
            'yaw_rate_dps': round(_motorola_u(data, 39, 16) * 0.01 - 300, 2),
        }
    if frame_id == 0x258:
        return {
            'pitch_rate_level_dps_hypothesis': round(_motorola_u(data, 55, 16) * 0.01 - 300, 2),
        }
    if frame_id == 0x260:
        return {'brake_pressure_front_raw': _motorola_u(data, 7, 16)}
    if frame_id == 0x268:
        bc = _motorola_u(data, 36, 2)
        return {
            'not_moved_since_start_hypothesis': bool(_motorola_u(data, 8, 1)),
            'vehicle_speed_kmh': round(_motorola_u(data, 23, 16) * 0.056497, 3),
            'abs_rear_active': bool(_motorola_u(data, 32, 1)),
            'abs_front_active': bool(_motorola_u(data, 33, 1)),
            'brake_switch': bool(_motorola_u(data, 34, 1)),
            'bc_mode': _BC_MODE.get(bc, f'raw_{bc}'),
        }
    # 0x401 SHUTDOWN_STATE
    return {'after_run_hypothesis': bool(_motorola_u(data, 7, 1))}


def decode_capture(frames: Iterable[CanFrame]) -> dict[str, Any]:
    events: list[dict[str, object]] = []
    recognized = invalid = ignored_tx = 0
    for frame in frames:
        if frame.extended or frame.id not in FRAME_LENGTHS:
            continue
        if (frame.direction or '').lower().startswith('t'):
            ignored_tx += 1
            continue
        data = bytes(frame.data)
        values = decode_frame(frame.id, data)
        if values is None:
            invalid += 1
            continue
        recognized += 1
        if len(events) < MAX_EVENTS:
            events.append({
                'timestamp': frame.timestamp,
                'id': f'0x{frame.id:X}',
                'direction': frame.direction or 'unknown',
                'raw': data.hex().upper(),
                'values': values,
            })
    return {
        'profile': PROFILE,
        'events': events,
        'recognized_frames': recognized,
        'invalid_length_frames': invalid,
        'ignored_tx_frames': ignored_tx,
        'omitted_events': max(0, recognized - len(events)),
    }
