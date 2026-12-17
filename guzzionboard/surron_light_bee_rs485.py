"""Sur-Ron Light Bee (Greenway LP008 BMS) RS485 offline decoder (read-only).

Protocol framing and parameter layouts cleanly reimplemented from
``patagonaa/surron-light-bee`` @ ``9f66a79d0a35`` (2025-06-30, CC0 1.0
Universal — see ``LICENSES/Surron-Light-Bee-CC0-1.0.txt``). Applies to the
6-pin Greenway LP008 BMS RS485 bus on Light Bee / Firefly (9600 baud, 8N1).
OEM PDFs under the upstream ``docs/`` directory are not bundled or used.

Wire frame envelope::

    [CMD:1] [ADDR_LE:2] [PARAM:1] [LEN:1] [DATA:N] [CHK:1 = sum(prev) & 0xFF]

* ``0x46`` (``read_request``): ``N = 0``; ``LEN`` is the requested reply length
  (total frame length = 6).
* ``0x47`` (``read_response``): ``N = LEN`` (total frame length = ``6 + LEN``).
* ``0x57`` (``status`` / unsolicited): ``N = LEN - 1`` because ``LEN`` counts
  the trailing checksum byte (requires ``LEN >= 1``; total = ``5 + LEN``).

Observed addresses: ``0x0116`` (wire ``16 01``) = BMS, ``0x0183`` (wire
``83 01``) = ESC / controller. Note: this is a 9600 8N1 RS485 serial bus, not
CAN, so it follows ``buell_ddfi2_serial.py`` and is not wired into
``canlog.OFFLINE_DECODERS``.

Strictly passive/read-only: parses already-captured frames only. No request
encoder, no serial port I/O, and no write/wake transmission path.
"""
from __future__ import annotations

import re
import struct
from collections.abc import Iterable
from typing import Any

PROFILE = 'surron_light_bee_rs485'

CMD_READ_REQUEST = 0x46
CMD_READ_RESPONSE = 0x47
CMD_STATUS = 0x57
COMMAND_NAMES = {
    CMD_READ_REQUEST: 'read_request',
    CMD_READ_RESPONSE: 'read_response',
    CMD_STATUS: 'status',
}

ADDR_BMS = 0x0116
ADDR_ESC = 0x0183
ADDRESS_NAMES = {ADDR_BMS: 'bms', ADDR_ESC: 'esc'}

BMS_PARAMETER_NAMES = {
    0: 'unknown_0', 7: 'unknown_7', 8: 'temperatures', 9: 'battery_voltage',
    10: 'battery_current', 13: 'battery_percent', 14: 'battery_health',
    15: 'remaining_capacity', 16: 'total_capacity', 17: 'unknown_17',
    20: 'unknown_20', 21: 'statistics', 22: 'bms_status', 23: 'charge_cycles',
    24: 'designed_capacity', 25: 'designed_voltage', 26: 'versions',
    27: 'manufacturing_date', 28: 'unknown_28', 29: 'rtc_time',
    30: 'unknown_30', 32: 'bms_manufacturer', 33: 'battery_model',
    34: 'cell_type', 35: 'serial_number', 36: 'cell_voltages_1',
    37: 'cell_voltages_2', 38: 'history', 39: 'unknown_39',
    48: 'unknown_48', 120: 'unknown_120', 160: 'unknown_160',
}
ESC_PARAMETER_NAMES = {72: 'display_status', 75: 'unknown_75'}

MAX_EVENTS = 200
_HEX_RE = re.compile(r'^[0-9A-Fa-f]{12,}$')
_TS_RE = re.compile(r'^(\d{2}:\d{2}:\d{2}(?:\.\d+)?)\s*:?$')


def checksum(body: bytes | bytearray | memoryview) -> int:
    """Return the 8-bit additive checksum over header + payload bytes."""
    return sum(body) & 0xFF


def _s8(v: int) -> int:
    return v - 0x100 if v >= 0x80 else v


def _cstr(data: bytes) -> str:
    nul = data.find(0)
    if nul != -1:
        data = data[:nul]
    return data.decode('ascii', errors='replace')


def decode_parameter(address: int, param: int, data: bytes) -> dict[str, Any]:
    """Decode payload bytes for a known BMS (0x0116) or ESC (0x0183) param."""
    n = len(data)
    if address == ADDR_BMS:
        if param == 8 and n >= 6:
            # ESC polls 6 bytes; full BMS table is 8 bytes (b3 is typically 0).
            out: dict[str, Any] = {
                'temp_cells_1_c': _s8(data[0]),
                'temp_cells_2_c': _s8(data[1]),
                'temp_cells_3_c': _s8(data[2]),
                'temp_discharge_fet_c': _s8(data[4]),
                'temp_charge_fet_c': _s8(data[5]),
            }
            if n >= 7:
                out['temp_soft_start_c'] = _s8(data[6])
            return out
        if param == 9 and n >= 4:
            return {'battery_voltage_v': round(struct.unpack_from('<I', data)[0] / 1000, 3)}
        if param == 10 and n >= 4:
            return {'battery_current_a': round(struct.unpack_from('<i', data)[0] / 1000, 3)}
        if param == 13 and n >= 1:
            return {'battery_percent': data[0]}
        if param == 14 and n >= 1:
            return {'battery_health_percent': data[0]}
        if param == 15 and n >= 4:
            return {'remaining_capacity_ah': round(struct.unpack_from('<I', data)[0] / 1000, 3)}
        if param == 16 and n >= 4:
            return {'total_capacity_ah': round(struct.unpack_from('<I', data)[0] / 1000, 3)}
        if param == 21 and n >= 12:
            total, life, cyc = struct.unpack_from('<III', data)
            return {
                'total_capacity_ah': round(total / 1000, 3),
                'lifetime_charged_ah': round(life / 1000, 3),
                'cycle_charged_ah': round(cyc / 1000, 3),
            }
        if param == 22 and n >= 6:
            out = {
                'status_header_hex': data[:2].hex().upper(),
                'error_flags_hex': data[2:6].hex().upper(),
                'raw_hex': data.hex().upper(),
            }
            if n >= 10:
                out['warning_flags_hex'] = data[6:10].hex().upper()
            elif n > 6:
                out['warning_flags_hex'] = data[6:].hex().upper()
            return out
        if param == 23 and n >= 4:
            return {'charge_cycles': struct.unpack_from('<I', data)[0]}
        if param == 24 and n >= 4:
            return {'designed_capacity_ah': round(struct.unpack_from('<I', data)[0] / 1000, 3)}
        if param == 25 and n >= 4:
            return {'designed_voltage_v': round(struct.unpack_from('<I', data)[0] / 1000, 3)}
        if param == 26 and n >= 8:
            return {
                'sw_version': f'{data[1]}.{data[0]}',
                'hw_version': f'{data[3]}.{data[2]}',
                'fw_index': _cstr(data[4:8]),
            }
        if param == 27 and n >= 3:
            y, mo, d = 2000 + data[0], data[1], data[2]
            if 1 <= mo <= 12 and 1 <= d <= 31:
                return {'manufacture_date': f'{y:04d}-{mo:02d}-{d:02d}'}
            return {'manufacture_date_raw_hex': data[:3].hex().upper()}
        if param == 29 and n >= 6:
            y, mo, d, hh, mm, ss = 2000 + data[0], data[1], data[2], data[3], data[4], data[5]
            if 1 <= mo <= 12 and 1 <= d <= 31 and hh <= 23 and mm <= 59 and ss <= 59:
                return {'rtc_time': f'{y:04d}-{mo:02d}-{d:02d}T{hh:02d}:{mm:02d}:{ss:02d}'}
            return {'rtc_time_raw_hex': data[:6].hex().upper()}
        if param == 32:
            return {'bms_manufacturer': _cstr(data)}
        if param == 33:
            return {'battery_model': _cstr(data)}
        if param == 34:
            return {'cell_type': _cstr(data)}
        if param == 35:
            return {'serial_number': _cstr(data)}
        if param in (36, 37) and n >= 2:
            base = 1 if param == 36 else 17
            count = min(16, n // 2)
            cells = [round(struct.unpack_from('<H', data, i * 2)[0] / 1000, 3) for i in range(count)]
            nonzero = [v for v in cells if v > 0]
            out = {f'cell_{base + i:02d}_v': v for i, v in enumerate(cells)}
            if nonzero:
                out['cell_min_v'] = min(nonzero)
                out['cell_max_v'] = max(nonzero)
                out['cell_spread_v'] = round(max(nonzero) - min(nonzero), 3)
            return out
        if param == 38 and n >= 14:
            out_max, in_max, v_max, v_min, t_max, t_min = struct.unpack_from('<iiHHbb', data)
            return {
                'max_discharge_a': round(out_max / 1000, 3),
                'max_charge_a': round(in_max / 1000, 3),
                'max_cell_v': round(v_max / 1000, 3),
                'min_cell_v': round(v_min / 1000, 3),
                'max_temp_c': t_max,
                'min_temp_c': t_min,
            }
    elif address == ADDR_ESC:
        if param == 72 and n >= 8:
            return {
                'battery_percent_candidate': data[0],
                'battery_voltage_v_candidate': round(struct.unpack_from('<I', data, 1)[0] / 1000, 3),
                'brake_status_raw_candidate': data[6],
                'status_flags_raw_candidate': data[7],
            }
        if param == 75 and n >= 1:
            return {'esc_param_75_raw': data[0]}
    return {'raw_hex': data.hex().upper()}


def parse_frame(raw: bytes | bytearray) -> dict[str, Any]:
    """Parse and checksum-verify a single Sur-Ron RS485 frame."""
    buf = bytes(raw)
    if len(buf) < 6:
        raise ValueError(f'frame too short: {len(buf)} bytes (minimum 6)')
    cmd = buf[0]
    if cmd not in COMMAND_NAMES:
        raise ValueError(f'unknown command byte 0x{cmd:02X}')
    expected_chk = checksum(buf[:-1])
    if buf[-1] != expected_chk:
        raise ValueError(f'checksum mismatch: expected 0x{expected_chk:02X}, got 0x{buf[-1]:02X}')
    address = buf[1] | (buf[2] << 8)
    param = buf[3]
    wire_len = buf[4]
    if cmd == CMD_READ_REQUEST:
        data_len = 0
    elif cmd == CMD_STATUS:
        if wire_len < 1:
            raise ValueError('status frame wire length must be >= 1')
        data_len = wire_len - 1
    else:
        data_len = wire_len
    expected_total = 6 + data_len
    if len(buf) != expected_total:
        raise ValueError(f'frame length mismatch: expected {expected_total}, got {len(buf)}')
    payload = buf[5:5 + data_len]
    param_table = BMS_PARAMETER_NAMES if address == ADDR_BMS else ESC_PARAMETER_NAMES if address == ADDR_ESC else {}
    values = (
        {'requested_length': wire_len}
        if cmd == CMD_READ_REQUEST
        else decode_parameter(address, param, payload)
    )
    return {
        'command': COMMAND_NAMES[cmd],
        'command_byte': cmd,
        'address': f'0x{address:04X}',
        'node': ADDRESS_NAMES.get(address, 'unknown'),
        'parameter': param,
        'parameter_name': param_table.get(param, f'unknown_{param}'),
        'data_length': data_len,
        'raw': buf.hex().upper(),
        'values': values,
    }


def parse_log_text(text: str) -> dict[str, Any]:
    """Decode timestamped ``HH:MM:SS.mmm:`` + hex dump text or plain hex lines."""
    events: list[dict[str, Any]] = []
    recognized = invalid_checksum = invalid_length = unknown_cmd = 0
    current_ts: str | None = None
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith('#'):
            continue
        ts_match = _TS_RE.match(line)
        if ts_match:
            current_ts = ts_match.group(1)
            continue
        compact = re.sub(r'[\s:_-]+', '', line)
        if not _HEX_RE.match(compact) or len(compact) % 2 != 0:
            invalid_length += 1
            continue
        buf = bytes.fromhex(compact)
        if buf[0] not in COMMAND_NAMES:
            unknown_cmd += 1
            continue
        try:
            parsed = parse_frame(buf)
        except ValueError as exc:
            if 'checksum' in str(exc):
                invalid_checksum += 1
            else:
                invalid_length += 1
            continue
        recognized += 1
        if len(events) < MAX_EVENTS:
            parsed['timestamp'] = current_ts
            events.append(parsed)
    return {
        'profile': PROFILE,
        'events': events,
        'recognized_frames': recognized,
        'invalid_checksum_frames': invalid_checksum,
        'invalid_length_frames': invalid_length,
        'unknown_command_frames': unknown_cmd,
        'omitted_events': max(0, recognized - len(events)),
    }


def decode_capture(frames: Iterable[bytes | bytearray]) -> dict[str, Any]:
    """Decode an iterable of raw RS485 frame byte strings."""
    events: list[dict[str, Any]] = []
    recognized = invalid_checksum = invalid_length = unknown_cmd = 0
    for raw in frames:
        buf = bytes(raw)
        if buf and buf[0] not in COMMAND_NAMES:
            unknown_cmd += 1
            continue
        try:
            parsed = parse_frame(buf)
        except ValueError as exc:
            if 'checksum' in str(exc):
                invalid_checksum += 1
            else:
                invalid_length += 1
            continue
        recognized += 1
        if len(events) < MAX_EVENTS:
            events.append(parsed)
    return {
        'profile': PROFILE,
        'events': events,
        'recognized_frames': recognized,
        'invalid_checksum_frames': invalid_checksum,
        'invalid_length_frames': invalid_length,
        'unknown_command_frames': unknown_cmd,
        'omitted_events': max(0, recognized - len(events)),
    }
