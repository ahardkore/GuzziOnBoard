"""Indian Springfield 2017 J1939 broadcast candidates; not ECU diagnosis.

Adapted from ``firmware/src/main.cpp``, ``Prinsessen/indian-thunderstroke-canbus``,
commit ``f28cbfba61ff`` (2026-12-11, Copyright (c) 2026 Nanna Agesen, MIT;
updated from ``15799596e463`` to add PGN 65215 byte 4 / SPN 907 rear wheel slip
and canonical offline capture return dict). See
``LICENSES/Indian-Thunderstroke-CAN-MIT.txt``.

250 kbit/s extended (29-bit) SAE J1939 frames. Five source-scoped PGN/SA pairs
(synced with ``web/brand-tools.js`` ``INDIAN_PGN_SOURCE``):

* PGN 61444 (``0xF004``), SA 0 (ECM): RPM ``(b3|b4<<8)/8``, engine demand
  ``b7 - 125`` %.
* PGN 65262 (``0xFEEE``), SA 0 (ECM): cylinder-head temperature ``b0 - 40`` °C
  (air-cooled engine; not coolant or oil).
* PGN 65265 (``0xFEF1``), SA 11 (ABS): rear wheel speed ``(b1|b2<<8)/256`` km/h.
* PGN 65276 (``0xFEFC``), SA 0 (ECM): fuel level ``b1 * 0.4`` %.
* PGN 65215 (``0xFEBF``), SA 11 (ABS): front wheel speed ``(b0|b1<<8)/256`` km/h,
  plus SPN 907 rear-minus-front slip ``(b4 - 125) / 16`` km/h when ``b4 <= 250``
  (``251-255`` are J1939 error/not-available).

Thunder Stroke 111 SPN/FMI trouble-code labels from ``Dtc.kt`` (same commit)
are indexed in ``catalog/dtc_manufacturer.json`` under
``INDIAN-TS111:SPN<spn>-FMI<fmi>``. Passive decode only; one source bike;
synthetic tests only. Frames may vary between ECUs and motorcycles.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

PROFILE = 'indian_springfield_j1939'

# PGN and source address, without CAN priority. Extended J1939 only.
PGN_SOURCE = {(61444, 0), (65262, 0), (65265, 11), (65276, 0), (65215, 11)}
MASK = 0x03FFFFFF
FILTER_IDS = {(pgn << 8) | source for pgn, source in PGN_SOURCE}
MAX_EVENTS = 200


def decode_capture(frames: Iterable[Any]) -> dict[str, Any]:
    events: list[dict[str, object]] = []
    recognized = invalid = ignored_tx = 0
    for frame in frames:
        if not frame.extended:
            continue
        key = frame.id & MASK
        if key not in FILTER_IDS:
            continue
        if (frame.direction or '').lower().startswith('t'):
            ignored_tx += 1
            continue
        d = bytes(frame.data)
        if len(d) != 8:
            invalid += 1
            continue
        pgn, source = key >> 8, key & 0xFF
        values: dict[str, Any]
        if pgn == 61444:
            raw = d[3] | (d[4] << 8)
            values = {'rpm_candidate': None if raw == 0xFFFF else raw / 8,
                      'engine_demand_percent_candidate': None if d[7] == 0xFF else d[7] - 125}
        elif pgn == 65262:
            # This source motorcycle is air-cooled; upstream calls this
            # cylinder-head temperature, not coolant or oil temperature.
            values = {'cylinder_head_c_candidate': None if d[0] == 0xFF else d[0] - 40}
        elif pgn == 65276:
            values = {'fuel_percent_candidate': None if d[1] == 0xFF else d[1] * 0.4}
        elif pgn == 65265:
            raw = d[1] | (d[2] << 8)
            values = {'rear_speed_kmh_candidate': None if raw == 0xFFFF else raw / 256}
        else:
            raw = d[0] | (d[1] << 8)
            values = {
                'front_speed_kmh_candidate': None if raw == 0xFFFF else raw / 256,
                'rear_slip_kmh_candidate': (d[4] - 125) / 16 if d[4] <= 250 else None,
            }
        recognized += 1
        if len(events) < MAX_EVENTS:
            events.append({'timestamp': frame.timestamp, 'id': f'0x{frame.id:X}',
                           'direction': frame.direction or 'unknown', 'raw': d.hex().upper(),
                           'pgn': pgn, 'source_address': source, 'values': values})
    return {'profile': PROFILE, 'events': events, 'recognized_frames': recognized,
            'invalid_length_frames': invalid, 'ignored_tx_frames': ignored_tx,
            'omitted_events': max(0, recognized - len(events))}
