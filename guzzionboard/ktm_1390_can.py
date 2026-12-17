"""KTM 1390 Super Duke R EVO (2024+) passive CAN broadcast decoder (read-only).

Signal layouts cleanly reimplemented from ``sruon/ktm-1390-can`` @
``c5cdfefc929d`` (2025-02-04, Copyright (c) 2024 sruon, MIT — see
``LICENSES/KTM-1390-CAN-MIT.txt``), cross-checked directly against its raw
``dumps/*.log`` candump recordings (none bundled).

Three discrepancies resolved against the upstream raw dumps:

1. **MSB-0 bit numbering:** upstream README ``B[k]`` indexes bits from MSB
   (``B[0] = 0x80``) to LSB (``B[7] = 0x01``), i.e. ``mask = 1 << (7 - k)``.
   Verified in ``killswitch_toggle.log`` (``0x120`` ``D[3]`` ``0x00↔0x08``),
   ``buttons_merged.log`` (``0x140`` baseline ``D[2]=0x03`` = ``B[6],B[7]``),
   ``front_brake_pressure.log`` / ``rear_brake_pressure.log`` (``0x290``
   ``D[3]`` ``0x02→0x0A`` / ``0x06``), ``startup_killswitch_off.log``
   (``0x4EA`` ``D[4]`` ``0x00→0x01``), ``turn_hazards.log`` (``0x550`` ``D[2]``
   ``0x0C→0x0F``), ``high_beam.log`` (``0x550`` ``D[4]`` ``0x01→0x11``), and
   ``suspension.log`` (``0x5D1`` ``D[3]=0x02``).
2. **Clutch/gear ID is ``0x129``, not ``0x128``:** upstream README labels
   the section ``0x128``, while ``dumps/clutch.log`` holds ``0x128`` constant
   and toggles ``0x129`` ``D[0]`` between ``0x00`` and ``0x08`` (bit ``0x08``,
   matching ``ktm_690_can.py``).
3. **Slip adjuster in ``0x12A`` ``D[3]``:** ``slip_adj_7_to_9_to_7.log``
   moves ``D[3]`` from ``0x1C`` (``7 << 2``) to ``0x24`` (``9 << 2``), so
   ``(D[3] >> 2) & 0x0F`` yields the displayed level (raw byte also emitted).

Known 11-bit DLC-8 frames (8 IDs): ``0x120``, ``0x129``, ``0x12A``, ``0x140``,
``0x290``, ``0x4EA``, ``0x550``, ``0x5D1``. Passive offline decode only;
rolling checksum bytes are not verified; no diagnostic session or TX path.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .canlog import CanFrame

PROFILE = 'ktm_1390_can_broadcast'

FRAME_LENGTHS: dict[int, int] = {
    0x120: 8, 0x129: 8, 0x12A: 8, 0x140: 8,
    0x290: 8, 0x4EA: 8, 0x550: 8, 0x5D1: 8,
}
MAX_EVENTS = 200

_SUSPENSION_PROFILE = {
    0x00: 'automatic',
    0x22: 'sport',
    0x44: 'street',
    0x66: 'comfort',
    0x99: 'track',
    0xAA: 'pro',
    0xBB: 'rain',
}
_PRELOAD = {
    0x00: '0%',
    0x08: '10%',
    0x48: '90%',
    0x50: '100%',
    0x58: 'auto_standard',
    0x60: 'auto_low',
    0x68: 'auto_high',
    0x90: '5%',
    0xD8: '95%',
}


def _msb_bit(byte: int, idx: int) -> bool:
    """Return bit ``idx`` in MSB-0 numbering (0 = 0x80, 7 = 0x01)."""
    return bool(byte & (1 << (7 - idx)))


def decode_frame(frame_id: int, data: bytes) -> dict[str, Any] | None:
    """Decode one KTM 1390 SDR EVO 11-bit frame; None if unknown or bad DLC."""
    if frame_id not in FRAME_LENGTHS or len(data) != FRAME_LENGTHS[frame_id]:
        return None
    if frame_id == 0x120:
        return {
            'rpm_candidate': (data[0] << 8) | data[1],
            'throttle_raw_candidate': data[2],
            'kill_switch_bit_candidate': _msb_bit(data[3], 4),
        }
    if frame_id == 0x129:
        return {
            'gear_raw_candidate': (data[0] >> 4) & 0x0F,
            'clutch_disengaged_candidate': _msb_bit(data[0], 4),
        }
    if frame_id == 0x12A:
        return {
            'anti_wheelie_raw_candidate': (data[2] >> 4) & 0x0F,
            'slip_adjuster_candidate': (data[3] >> 2) & 0x0F,
            'slip_byte_raw': data[3],
        }
    if frame_id == 0x140:
        d0, d1, d2 = data[0], data[1], data[2]
        return {
            'turn_left_btn': _msb_bit(d0, 3),
            'turn_reset_btn': _msb_bit(d0, 4),
            'turn_right_btn': _msb_bit(d0, 5),
            'c1_btn': _msb_bit(d0, 6),
            'c2_btn': _msb_bit(d0, 7),
            'cruise_btn': _msb_bit(d1, 0),
            'res_plus_btn': _msb_bit(d1, 3),
            'set_minus_btn': _msb_bit(d1, 4),
            'horn_btn': _msb_bit(d1, 6),
            'high_beam_btn': _msb_bit(d1, 7),
            'dpad_right_btn': _msb_bit(d2, 0),
            'dpad_left_btn': _msb_bit(d2, 1),
            'dpad_up_btn': _msb_bit(d2, 2),
            'dpad_down_btn': _msb_bit(d2, 3),
            'dpad_center_btn': _msb_bit(d2, 4),
        }
    if frame_id == 0x290:
        return {
            'front_brake_pressure_raw_candidate': (data[0] << 8) | data[1],
            'front_brake_pressed_candidate': _msb_bit(data[3], 4),
            'rear_brake_pressed_candidate': _msb_bit(data[3], 5),
        }
    if frame_id == 0x4EA:
        return {'orange_dash_lamp_candidate': _msb_bit(data[4], 7)}
    if frame_id == 0x550:
        return {
            'coming_home_long_candidate': _msb_bit(data[0], 4),
            'coming_home_short_candidate': _msb_bit(data[0], 5),
            'lighting_not_installed_bits': (data[1] >> 6) & 0x03,
            'right_turn_on_candidate': _msb_bit(data[2], 6),
            'left_turn_on_candidate': _msb_bit(data[2], 7),
            'high_beam_on_candidate': _msb_bit(data[4], 3),
            'drl_on_candidate': _msb_bit(data[4], 7),
        }
    # 0x5D1 semi-active suspension
    return {
        'suspension_profile_candidate': _SUSPENSION_PROFILE.get(data[0], f'raw_0x{data[0]:02X}'),
        'preload_candidate': _PRELOAD.get(data[1], f'raw_0x{data[1]:02X}'),
        'anti_dive_enabled_candidate': _msb_bit(data[3], 6),
    }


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
