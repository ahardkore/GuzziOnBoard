"""BMW R 1200 GS (K25 / K255) passive 11-bit CAN broadcast decoder (read-only).

Signal definitions cleanly reimplemented from two explicitly licensed sources
(no upstream XML/XLSX/code vendored):

* ``janimm/RealDash-extras`` @ ``cedfdf491b53`` (2026-05-11),
  ``RealDash-CAN/XML-files/BMW/BMW_R1200GS_K25_CAN.xml`` (author Henri.be,
  2025-02-12), Unlicense — see ``LICENSES/RealDash-Extras-Unlicense.txt``.
* ``4G-Gregg/BMW-GS-CAN-Sniffer`` @ ``6d402668f95d`` (2016-01-29, 2010 R1200GS
  K25), MIT — see ``LICENSES/BMW-GS-CAN-Sniffer-MIT.txt`` (cross-checks
  clutch/ABS-button/high-beam/turn-signal/brake/heated-grips/info-button/ALS).
* Bus/harness notes also cite ``zooo00/esp32-CAN`` @ ``8d6eb6da0b47`` (MIT,
  2010 R1200GS Adventure K255 listen-only): CAN 2.0A, 500 kbit/s; some bikes
  lack CAN on the 10-pin diagnostic socket and expose it on the cluster/ZFE/
  alarm harness instead; K255 may differ in fuel level (33 L tank) and options.

Known 11-bit DLC-8 frames (8 IDs):

* ``0x10C`` (BMSK): TPS %, LE16 RPM (raw & XML-rounded ``floor(V/200)*50``),
  kill switch, clutch lever, ABS button, side stand.
* ``0x130`` (ZFE): high beam, turn signals (``0xCF`` off, ``0xD7`` left,
  ``0xE7`` right, ``0xEF`` hazards).
* ``0x294`` (ABS): front/rear brake switches, ABS warning bit (``1 - b1.5``),
  ABS status bits (``b1.7..6``). Note: ``BMW-GS-CAN-Sniffer`` lists ``b1``
  high nibble ``0x05`` = ABS on, ``0x0B`` = ABS off.
* ``0x2A8`` (ABS 2): wheel speed ``u16le(b2, b3) * 0.0625`` km/h.
* ``0x2BC`` (BMSK 2): oil temp ``b2*0.75 - 24`` °C, gear enum in ``b5`` high
  nibble, oil pressure warning ``1 - b5.2``, intake air temp ``b7*0.75 - 48``.
* ``0x2D0`` (ZFE 2): ambient temp ``b1*0.5 - 40`` °C, fuel level %, ESA
  preload/damping enum in ``b4`` high nibble, info button, heated grips.
* ``0x32F`` (RDC TPMS): front/rear tyre pressure ``b6/50``, ``b7/50`` bar.
* ``0x3FF`` (Cluster 2): ambient light sensor in ``b1`` low nibble
  (``0x07`` light, ``0x0B`` dark; ``BMW-GS-CAN-Sniffer``) and LE24 odometer km
  in ``b5..7`` (``RealDash-extras``). **Source divergence:** ``BMW-GS-CAN-
  Sniffer`` attributes odometer to ``0x3F8`` rather than ``0x3FF``; verify
  against the target cluster.

Passive offline decode only; no diagnostic session, no TX, no vehicle ID.
Synthetic tests only.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .canlog import CanFrame

PROFILE = 'bmw_r1200gs_k25_can'

FRAME_LENGTHS: dict[int, int] = {
    0x10C: 8, 0x130: 8, 0x294: 8, 0x2A8: 8,
    0x2BC: 8, 0x2D0: 8, 0x32F: 8, 0x3FF: 8,
}
MAX_EVENTS = 200

_GEAR_ENUM = {1: 1, 2: 0, 4: 2, 7: 3, 8: 4, 11: 5, 13: 6}
_TURN_ENUM = {0xCF: 'off', 0xD7: 'left', 0xE7: 'right', 0xEF: 'hazards'}
_ESA_PRELOAD = {
    1: 'rider', 2: 'rider', 3: 'rider',
    4: 'rider+luggage', 5: 'rider+luggage', 6: 'rider+luggage',
    7: 'rider+passenger', 8: 'rider+passenger', 9: 'rider+passenger',
    10: 'none', 12: 'none',
}
_ESA_DAMPING = {
    1: 'comfort', 2: 'normal', 3: 'sport',
    4: 'comfort', 5: 'normal', 6: 'sport',
    7: 'comfort', 8: 'normal', 9: 'sport',
    10: 'none', 12: 'none',
}
_INFO_BUTTON = {0: 'none', 1: 'short', 2: 'long'}
_HEATED_GRIPS = {0: 'off', 1: 'low', 2: 'high'}
_ALS_STATE = {0x07: 'light', 0x0B: 'dark'}


def decode_frame(frame_id: int, data: bytes) -> dict[str, Any] | None:
    """Decode one BMW R 1200 GS K25 11-bit frame; None if unknown or bad DLC."""
    if frame_id not in FRAME_LENGTHS or len(data) != FRAME_LENGTHS[frame_id]:
        return None
    if frame_id == 0x10C:
        rpm_raw = data[2] | (data[3] << 8)
        return {
            'tps_pct_candidate': round(data[1] / 255 * 100, 1),
            'rpm_raw_candidate': rpm_raw,
            'rpm_rounded_candidate': (rpm_raw // 200) * 50,
            'kill_switch_bit_candidate': bool(data[4] & 0x01),
            'clutch_lever_in_candidate': bool(data[4] & 0x08),
            'abs_button_pressed_candidate': bool(data[5] & 0x02),
            'side_stand_bit_candidate': bool(data[5] & 0x08),
        }
    if frame_id == 0x130:
        ts = data[7]
        return {
            'high_beam_on_candidate': bool(data[6] & 0x01),
            'turn_signal_left_candidate': ts in (0xD7, 0xEF),
            'turn_signal_right_candidate': ts in (0xE7, 0xEF),
            'turn_signal_state_candidate': _TURN_ENUM.get(ts, f'raw_0x{ts:02X}'),
        }
    if frame_id == 0x294:
        return {
            'brake_front_candidate': bool(data[6] & 0x04),
            'brake_rear_candidate': bool(data[6] & 0x08),
            'abs_warning_candidate': not bool(data[1] & 0x20),
            'abs_status_bits_candidate': (data[1] >> 6) & 0x03,
            'abs_hi_nibble_raw': (data[1] >> 4) & 0x0F,
        }
    if frame_id == 0x2A8:
        raw = data[2] | (data[3] << 8)
        return {'speed_kmh_candidate': round(raw * 0.0625, 2)}
    if frame_id == 0x2BC:
        gear_raw = (data[5] >> 4) & 0x0F
        return {
            'oil_temp_c_candidate': round(data[2] * 0.75 - 24, 2),
            'gear_raw': gear_raw,
            'gear_candidate': _GEAR_ENUM.get(gear_raw),
            'oil_pressure_low_candidate': not bool(data[5] & 0x04),
            'intake_air_temp_c_candidate': round(data[7] * 0.75 - 48, 2),
        }
    if frame_id == 0x2D0:
        esa = (data[4] >> 4) & 0x0F
        info = data[5] & 0x03
        grips = (data[7] >> 4) & 0x03
        return {
            'ambient_temp_c_candidate': round(data[1] * 0.5 - 40, 1),
            'fuel_level_pct_candidate': round(data[3] / 255 * 100, 1),
            'esa_raw_nibble': esa,
            'esa_preload_candidate': _ESA_PRELOAD.get(esa, f'raw_{esa}'),
            'esa_damping_candidate': _ESA_DAMPING.get(esa, f'raw_{esa}'),
            'info_button_candidate': _INFO_BUTTON.get(info, f'raw_{info}'),
            'heated_grips_candidate': _HEATED_GRIPS.get(grips, f'raw_{grips}'),
        }
    if frame_id == 0x32F:
        return {
            'tpms_front_bar_candidate': round(data[6] / 50, 2),
            'tpms_rear_bar_candidate': round(data[7] / 50, 2),
        }
    # 0x3FF Cluster 2 (see source-divergence note re: 0x3F8 vs 0x3FF odometer).
    als = data[1] & 0x0F
    odo = data[5] | (data[6] << 8) | (data[7] << 16)
    return {
        'ambient_light_candidate': _ALS_STATE.get(als, f'raw_0x{als:X}'),
        'odometer_km_candidate': odo,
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
