"""Energica Eva Ribelle (2021) passive CAN broadcast decoder (read-only).

Layouts reimplemented from ``danieltroger/cool-eva`` (AGPL-3.0, matching this
repository's ``LICENSE``), pinned at commit ``154a8b66e8a6`` (2026-12-12) in
``docs/EXTERNAL_MOTORCYCLE_RESEARCH.md`` and
``docs/audits/2026-12-16-missing-bikes-research.md``.

* **LiBAL s-BMS frames** (``src/can/decode-bms.ts``): derived from the bike's
  decrypted BMS config cross-referenced with the LiBAL application manual.
  Big-endian except ``0x207`` and ``0x300``, which are little-endian.
  - ``0x200`` (20 Hz, 8B): ``b0``/``b3`` pack temp lo/hi as seen by the VCU
    (signed; custom-flashed BMS configs may shift these non-linearly above
    28 °C to delay DC-charge derating), ``b1`` SOC %, ``b2`` SOH %, ``b4-5``
    pack volts /10, ``b6-7`` pack amps signed /10.
  - ``0x201`` (10 Hz, 8B): ``b0`` system state bitfield (bit 0 discharge,
    bit 4 idle), ``b1-4`` error flags BE32, ``b5-7`` warning flags BE24.
  - ``0x202`` (10 Hz, 8B): ``b4-5`` allowed discharge A /10, ``b6-7`` allowed
    regen A /10 (``b0-3`` are stock config constants, not live data).
  - ``0x203`` (20 Hz, 8B): ``b0-1`` avg cell mV, ``b2`` lowest-cell index,
    ``b3`` highest-cell index, ``b4-5`` min cell mV, ``b6-7`` max cell mV.
  - ``0x205`` (1 Hz, 8B): ``b0-1`` remaining energy raw (unscaled — bus read
    disagrees with the 1 kWh manual scale), ``b2-3`` cell deviation mV,
    ``b4-5`` remaining Ah /10 (candidate), ``b6-7`` cells connected.
  - ``0x206`` (1 Hz, >=7B): ``b0-1`` pack resistance mOhm, ``b2-5`` LMU comm
    warnings BE32, ``b6`` BMS I/O state (``b7`` omitted — config-dependent
    duplicate of ``0x200`` ``b0``).
  - ``0x207`` (10 Hz, 8B, LE): isolation test ADC counts (512 ideal) and
    cell-voltage sum V.
  - ``0x300`` (10 Hz, >=7B, LE): charger enable, post-processor 1 raw, max DC
    charge V/A /10.
  - ``0x660-0x665``: extended-config frames (only emitted with an extended BMS
    config flashed); kept as raw ``extended_config_frame`` markers.
* **VCU / inverter / ABS / PSU / charger frames** (``src/can/{decode,drive,
  abs,psu,cluster-range,consumption,vehicle-status}.ts``, 11-bit, 500 kbit/s,
  LE): ``0x020``, ``0x022``, ``0x025``, ``0x02C``, ``0x0A0``, ``0x101``,
  ``0x104``, ``0x109``, ``0x10A``, ``0x10B``, ``0x125``, ``0x127``, ``0x305``,
  ``0x306``, ``0x412``, ``0x501``. On ``0x501``, ``b6-7`` (``P_TEMP``) is
  deliberately omitted because the vendor scaling yields ~390 °C on a cold bike.
  On ``0x10B``, saturated values (``0`` or ``>= 65000``) are omitted rather
  than emitted as false readings.

Passive offline broadcast decode only — no CAN transmit, no charge/mode
commands, no OBD-II Mode 04 DTC clear, and no SecurityAccess (``0x27``).
OBD-II read-only Modes ``03``/``07``/``0A`` are noted as metadata only (VCU
responds on ``0x7EF``, not ``0x7E8``). 154 component/symptom DTC labels from
``cool-eva/src/diagnostics/dtc-table.ts`` are indexed in
``catalog/dtc_manufacturer.json`` under ``ENERGICA:<component>-<symptom>``.
Single source bike; synthetic tests only; does not identify a vehicle.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .canlog import CanFrame

PROFILE = 'energica_eva_bms'

#: Read-only OBD-II diagnostic metadata (no transmit implemented here).
OBD_DIAGNOSTIC_INFO = {
    'functional_request_id': 0x7DF,
    'physical_request_id': 0x7E7,
    'vcu_response_id': 0x7EF,
    'read_only_modes': (0x03, 0x07, 0x0A),
    'note': 'VCU replies on 0x7EF (not 0x7E8); reference only, no TX path.',
}

EXTENDED_IDS = {0x660, 0x661, 0x662, 0x663, 0x664, 0x665}

#: Minimum accepted DLC (max is always 8 for classic CAN).
MIN_LENGTHS: dict[int, int] = {
    0x020: 8, 0x022: 6, 0x025: 2, 0x02C: 4, 0x0A0: 6,
    0x101: 8, 0x104: 8, 0x109: 2, 0x10A: 8, 0x10B: 8,
    0x125: 4, 0x127: 4,
    0x200: 8, 0x201: 8, 0x202: 8, 0x203: 8, 0x205: 8, 0x206: 7, 0x207: 8,
    0x300: 7, 0x305: 7, 0x306: 3, 0x412: 8, 0x501: 6,
    **{fid: 8 for fid in EXTENDED_IDS},
}
KNOWN_IDS = set(MIN_LENGTHS)
MAX_EVENTS = 200
_WHEEL_SPEED_KMH_PER_COUNT = 0.05625
_CONSUMPTION_SATURATED_HIGH = 65000


def _u16be(data: bytes, off: int) -> int:
    return (data[off] << 8) | data[off + 1]


def _i16be(data: bytes, off: int) -> int:
    v = _u16be(data, off)
    return v - 0x10000 if v >= 0x8000 else v


def _u16le(data: bytes, off: int) -> int:
    return data[off] | (data[off + 1] << 8)


def _i16le(data: bytes, off: int) -> int:
    v = _u16le(data, off)
    return v - 0x10000 if v >= 0x8000 else v


def _s8(v: int) -> int:
    return v - 0x100 if v >= 0x80 else v


def _bitfield_le(data: bytes, start_bit: int, length: int) -> int:
    raw = int.from_bytes(data, 'little')
    return (raw >> start_bit) & ((1 << length) - 1)


def _saturated(raw: int) -> bool:
    return raw == 0 or raw >= _CONSUMPTION_SATURATED_HIGH


def decode_frame(frame_id: int, data: bytes) -> dict[str, Any] | None:
    """Decode one Energica 11-bit broadcast frame; None if unknown or short."""
    min_len = MIN_LENGTHS.get(frame_id)
    if min_len is None or len(data) < min_len or len(data) > 8:
        return None

    # --- LiBAL s-BMS core frames (BE unless noted) ---
    if frame_id == 0x200:
        return {'batt_temp_lo_vcu_c': _s8(data[0]), 'soc_percent': data[1],
                'soh_percent': data[2], 'batt_temp_hi_vcu_c': _s8(data[3]),
                'pack_v': _u16be(data, 4) / 10, 'pack_a': _i16be(data, 6) / 10}
    if frame_id == 0x201:
        err = int.from_bytes(data[1:5], 'big')
        warn = int.from_bytes(data[5:8], 'big')
        return {'charge_state_raw': data[0],
                'bms_discharge': 1 if data[0] & 0x01 else 0,
                'bms_idle': 1 if data[0] & 0x10 else 0,
                'bms_error_flags_raw': err, 'bms_warning_flags_raw': warn,
                'err_cell_overvoltage': 1 if err & 0x1 else 0,
                'err_cell_undervoltage': 1 if err & 0x2 else 0,
                'err_leak_detected': 1 if err & 0x10000 else 0,
                'err_leak_detect_failed': 1 if err & 0x20000 else 0,
                'warn_low_soc': 1 if warn & 0x10000 else 0,
                'warn_balancing_required': 1 if warn & 0x20000 else 0}
    if frame_id == 0x202:
        return {'allowed_discharge_a': _u16be(data, 4) / 10,
                'allowed_regen_a': _u16be(data, 6) / 10}
    if frame_id == 0x203:
        lo_mv, hi_mv = _u16be(data, 4), _u16be(data, 6)
        return {'cell_avg_mv': _u16be(data, 0), 'cell_lowest_v_idx': data[2],
                'cell_highest_v_idx': data[3], 'cell_min_mv': lo_mv,
                'cell_max_mv': hi_mv, 'cell_spread_mv': hi_mv - lo_mv}
    if frame_id == 0x205:
        return {'bms_remaining_energy_raw': _u16be(data, 0),
                'cell_deviation_mv': _u16be(data, 2),
                'remaining_ah_candidate': _u16be(data, 4) / 10,
                'cells_connected_candidate': _u16be(data, 6)}
    if frame_id == 0x206:
        return {'pack_resistance_mohm': _u16be(data, 0),
                'lmu_comm_warnings_raw': int.from_bytes(data[2:6], 'big'),
                'bms_io_state_raw': data[6]}
    if frame_id == 0x207:
        return {'iso_test_1_raw': _u16le(data, 0),
                'iso_test_2_raw': _u16le(data, 2),
                'iso_test_total_raw': _u16le(data, 4),
                'cell_voltage_sum_v': _u16le(data, 6)}
    if frame_id == 0x300:
        return {'charger_enabled': data[0],
                'bms_post_processor_1_raw': _u16le(data, 1),
                'charger_max_dc_v': _u16le(data, 3) / 10,
                'charger_max_dc_a': _u16le(data, 5) / 10}
    if frame_id in EXTENDED_IDS:
        return {'extended_config_frame': True}

    # --- VCU / inverter / ABS / PSU / charger frames (LE) ---
    if frame_id == 0x020:
        return {'inverter_igbt_min_c': _i16le(data, 0) / 10,
                'inverter_igbt_c': _i16le(data, 2) / 10,
                'inverter_igbt_max_c': _i16le(data, 4) / 10,
                'inverter_gate_c': _i16le(data, 6) / 10}
    if frame_id == 0x022:
        return {'motor_temp_c': _i16le(data, 4) / 10}
    if frame_id == 0x025:
        return {'inst_consumption_wh': _u16le(data, 0) / 10}
    if frame_id == 0x02C:
        return {'drive_torque_cmd_nm': _i16le(data, 0) / 10,
                'drive_torque_feedback_nm': _i16le(data, 2) / 10}
    if frame_id == 0x0A0:
        f_raw, r_raw = _u16le(data, 0), _u16le(data, 2)
        values: dict[str, Any] = {
            'wheel_speed_front_kmh': round(f_raw * _WHEEL_SPEED_KMH_PER_COUNT, 4),
            'wheel_speed_rear_kmh': round(r_raw * _WHEEL_SPEED_KMH_PER_COUNT, 4),
            'abs_warning_lamp': (data[4] & 0x0C) >> 2,
            'abs_front_sensor_fault': 1 if data[4] & 0x10 else 0,
            'abs_rear_sensor_fault': 1 if data[4] & 0x20 else 0,
            'abs_event': 1 if data[4] & 0x80 else 0,
            'front_brake_pressure_bar_candidate': data[5],
        }
        if f_raw == 0xFFFF or r_raw == 0xFFFF:
            values['wheel_speed_sentinel_0xffff'] = True
        if len(data) >= 7:
            values['abs_front_pressure_validity'] = 1 if data[6] & 0x01 else 0
            values['abs_front_control_active'] = 1 if data[6] & 0x02 else 0
            values['abs_rear_control_active'] = 1 if data[6] & 0x04 else 0
        return values
    if frame_id == 0x101:
        flags = data[3]
        return {'vehicle_substate_can': data[0],
                'vehicle_state_can': data[1],
                'drive_vsm': data[2],
                'drive_vsm_b3': flags & 0x03,
                'limp_mode_status': 1 if flags & 0x04 else 0,
                'limp_res_valid': 1 if flags & 0x08 else 0,
                'vehicle_status_flags_raw': flags,
                'limp_pack_res_raw': _u16le(data, 4),
                'limp_module_word_raw': _u16le(data, 6)}
    if frame_id == 0x104:
        return {'odometer_can_km': int.from_bytes(data[0:4], 'little') / 10,
                'speed_can_kmh': _bitfield_le(data, 32, 15) / 10,
                'motor_rpm_can': _bitfield_le(data, 47, 15) * 4,
                'odometer_pulse': _bitfield_le(data, 62, 1),
                'rolling_backwards': _bitfield_le(data, 63, 1)}
    if frame_id == 0x109:
        values = {'throttle_pct': _u16le(data, 0) / 10}
        if len(data) >= 8:
            values['current_max_out_a'] = _u16le(data, 2) / 10
            values['current_max_regen_a'] = _u16le(data, 4) / 10
            values['eabs_event'] = 1 if data[6] & 0x40 else 0
            values['tc_event'] = 1 if data[6] & 0x80 else 0
        return values
    if frame_id == 0x10A:
        return {'residual_energy_wh': (_u16le(data, 3) & 0x7FFF) * 2,
                'charge_limit_a': round(data[7] / 7, 1)}
    if frame_id == 0x10B:
        values = {}
        i_km, i_kwh = _u16le(data, 0), _u16le(data, 2)
        if not _saturated(i_km) and not _saturated(i_kwh):
            values['km_per_kwh_can'] = i_km / 10
            values['kwh_per_100km_can'] = i_kwh / 1000
        a_km, a_kwh = _u16le(data, 4), _u16le(data, 6)
        if not _saturated(a_km) and not _saturated(a_kwh):
            values['km_per_kwh_100m_can'] = a_km / 10
            values['kwh_per_100km_100m_can'] = a_kwh / 1000
        if not values:
            values['consumption_saturated'] = True
        return values
    if frame_id == 0x125:
        return {'speed_redundant_a_raw': _u16le(data, 0),
                'speed_redundant_b_raw': _u16le(data, 2)}
    if frame_id == 0x127:
        return {'throttle_sensor_a_raw': _u16le(data, 0),
                'throttle_sensor_b_raw': _u16le(data, 2)}
    if frame_id == 0x305:
        return {'mains_a': data[1] / 10,
                'dc_a': _u16le(data, 3) / 10,
                'dc_v': _u16le(data, 5) / 10}
    if frame_id == 0x306:
        return {'mains_v': data[2]}
    if frame_id == 0x412:
        return {'range_can_km': _u16le(data, 2)}
    # 0x501 PSU_MONITOR (b6-7 P_TEMP omitted — vendor scaling refuted)
    return {'psu_12v_mv': _u16le(data, 0),
            'psu_12v_lowpower_mv': _u16le(data, 2),
            'psu_12v_load_ma_candidate': _u16le(data, 4)}


def decode_capture(frames: Iterable[CanFrame]) -> dict[str, Any]:
    events: list[dict[str, object]] = []
    recognized = invalid = ignored_tx = 0
    for frame in frames:
        if frame.extended or frame.id not in KNOWN_IDS:
            continue
        if (frame.direction or '').lower().startswith('t'):
            ignored_tx += 1
            continue
        values = decode_frame(frame.id, bytes(frame.data))
        if values is None:
            invalid += 1
            continue
        recognized += 1
        if len(events) < MAX_EVENTS:
            events.append({'timestamp': frame.timestamp, 'id': f'0x{frame.id:X}',
                           'direction': frame.direction or 'unknown',
                           'raw': bytes(frame.data).hex().upper(),
                           'values': values})
    return {'profile': PROFILE, 'events': events, 'recognized_frames': recognized,
            'invalid_length_frames': invalid, 'ignored_tx_frames': ignored_tx,
            'omitted_events': max(0, recognized - len(events))}
