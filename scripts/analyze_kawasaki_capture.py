#!/usr/bin/env python3
"""Analyze saved Kawasaki K-Line/CAN text captures without opening hardware.

This is a bounded, research-only offline analyzer.  The lane is mandatory and
names one source-scoped observation set; there is deliberately no generic
Kawasaki profile.  The analyzer reads text, validates the transport framing it
knows for that lane, and emits candidate observations with provenance and
uncertainty.  It never opens a serial port or CAN socket, sends a request,
tries SecurityAccess, clears a fault, edits a calibration, or writes an ECU.

Supported lanes:

* ``er6n-2006-kline`` - iKawa's source-reported 2006 ER-6n KDS lane;
* ``versys-650-2012-kline`` - Aster94's source-reported Versys lane;
* ``w230-2024-26-kline`` - the W230 source's KDS capture lane;
* ``z1000sx-2013-kline`` - a source-reported 2013 Z1000SX/Ninja 1000
  KDS candidate lane from kawaduino; it has no committed raw transcript;
* ``ninja7-2024-hybrid-can`` - active KWP-on-CAN observations for the Ninja 7 lane;
* ``ninja7-2024-passive-can`` - passive 11-bit CAN broadcast observations for
  the Ninja 7 Hybrid (12 candidate IDs; ECU ID parts digested by default);
* ``concours14-2011-kds3-can`` - source-reported 2011 Concours 14 KDS3
  passive/diagnostic candidates; no raw CAN capture is committed;
* ``ninja650-2025-obd-can`` - the source-reported 2025 Ninja 650/EX650
  standard OBD read-only lane;
* ``kds3-passive-can`` - passive candidate broadcast observations only;
* ``synthetic-kds-lab`` - an invented, in-memory lab lane with no vehicle
  fitment or OEM service semantics; and
* ``synthetic-ninja650-obd`` - invented ISO-TP/CAN frames shaped like the
  source lane, with no OBD or Kawasaki service semantics; and
* ``synthetic-z650-can`` - a separate private ISO-TP/CAN fixture for the
  Z650/Z650RS-shaped lab, with no OBD or Kawasaki service semantics; and
* ``synthetic-zx6r-can`` - a separate private ISO-TP/CAN fixture for the
  ZX-6R/636-shaped lab, with no OBD or Kawasaki service semantics; and
* ``synthetic-ninja7-kwp`` - a separate private ISO-TP/CAN fixture for the
  Ninja 7-shaped lab, with no KWP, SecurityAccess, or Kawasaki service semantics; and
* ``synthetic-z1000sx-kline`` - a separate private addressed K-Line fixture for
  the Z1000SX-shaped lab, with no Z1000SX or Kawasaki service semantics; and
* ``synthetic-concours14-can`` - a separate private ISO-TP/CAN fixture for
  the Concours-shaped lab, with no Concours, KDS3, or Kawasaki service semantics; and
* ``synthetic-w230-kline`` - a separate private addressed K-Line fixture for
  the W230-shaped lab, with no W230 or Kawasaki service semantics; and
* ``synthetic-er6n-kline`` and ``synthetic-versys-kline`` - separate private
  addressed K-Line fixtures for the older ER-6n and Versys-shaped labs, with no
  source local-ID or Kawasaki service semantics.

Input is intentionally a small text interchange rather than a live adapter
format.  Accepted CAN examples include ``RX 7E8#064100BE3EC01155`` and
``(1.0) can0 121#0300``.  Accepted K-Line examples include
``TX 82 11 F2 21 09 AF``.  Raw frame bytes are hashed by default and are only
included with ``--include-raw``.  VIN and other identity-like payloads remain
hashed unless ``--include-sensitive`` is also supplied.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any

MAX_INPUT_BYTES = 16 * 1024 * 1024
MAX_LINE_BYTES = 64 * 1024
MAX_LINES = 100_000
MAX_OBSERVATIONS = 20_000

# The names are intentionally exact lanes, not a vehicle-wide or Kawasaki-wide
# catalog.  Values are source-derived metadata and must not be interpreted as
# live fitment or authorization.
LANES: dict[str, dict[str, Any]] = {
    # These are source/model-scoped observations, not a Kawasaki-wide
    # compatibility matrix. Keep addresses and formulas inside their lane.
    "er6n-2006-kline": {
        "model_claim": "Kawasaki ER-6n 2006",
        "transport": "K-Line/KWP-like",
        "source_protocol": "iKawa KDS",
        "baud": 10250,
        "ecu_address": 0x11,
        "tester_address": 0xF1,
        "kind": "kline",
        "local_lengths": {
            0x02: 1, 0x04: 2, 0x05: 2, 0x06: 1, 0x07: 1,
            0x08: 1, 0x09: 2, 0x0A: 1, 0x0B: 1, 0x0C: 2, 0x44: 4,
        },
    },
    "versys-650-2012-kline": {
        "model_claim": "Kawasaki Versys 650 2012",
        "transport": "K-Line/KWP-like",
        "source_protocol": "Aster94 Keyword-Protocol-2000 KDS",
        "baud": 10400,
        "ecu_address": 0x11,
        "tester_address": 0xF1,
        "kind": "kline",
        "local_lengths": {
            0x04: (1, 2), 0x05: (1,), 0x06: (1,), 0x07: (1,),
            0x09: (2,), 0x0B: (1,), 0x0C: (1, 2),
        },
    },
    "w230-2024-26-kline": {
        "model_claim": "Kawasaki W230 2024-2026",
        "transport": "K-Line/ISO-14230",
        "source_protocol": "digitwolf/w230 KDS",
        "baud": 10400,
        "ecu_address": 0x11,
        "tester_address": 0xF2,
        "kind": "kline",
        "local_lengths": {0x00: 4, 0x03: 2, 0x09: 2, 0x0A: 2, 0x0C: 1},
    },
    "z1000sx-2013-kline": {
        "model_claim": "Kawasaki Z1000SX / Ninja 1000 2013 source context",
        "transport": "K-Line/KDS-like",
        "source_protocol": "tomnz/kawaduino",
        "source_url": "https://github.com/tomnz/kawaduino/tree/02d1278806635b166deaaf3b6f9edfbf58e7ca02",
        "source_commit": "02d1278806635b166deaaf3b6f9edfbf58e7ca02",
        "confidence": "low",
        "evidence_level": "comment-level source-reported candidate from README/comments/code; no committed raw transcript",
        "baud": 10400,
        "ecu_address": 0x11,
        "tester_address": 0xF2,
        "kind": "kline",
        "local_lengths": {
            0x04: 2, 0x05: 2, 0x06: 1, 0x07: 1, 0x08: 2,
            0x09: 2, 0x0A: 1, 0x0B: 1, 0x0C: 2,
        },
    },
    "concours14-2011-kds3-can": {
        "model_claim": "Kawasaki Concours 14 / GTR1400 2011 source context",
        "transport": "11-bit CAN/KWP-like",
        "source_protocol": "Maxkazoo/Kawasaki-CAN-Torque-Adapter",
        "source_url": "https://github.com/Maxkazoo/Kawasaki-CAN-Torque-Adapter/tree/ce06cf7ab28a81abfcb830a75669240e078e01a6",
        "source_commit": "ce06cf7ab28a81abfcb830a75669240e078e01a6",
        "confidence": "low",
        "evidence_level": "source-reported implementation candidates; no raw capture committed in the inspected repository",
        "bitrate": 500000,
        "tx_id": 0x7E4,
        "rx_id": 0x746,
        "broadcast_ids": (0x100, 0x110, 0x120, 0x121, 0x32F),
        "kind": "can-kds3",
    },
    "ninja7-2024-hybrid-can": {
        "model_claim": "Kawasaki Ninja 7 Hybrid 2024+",
        "transport": "11-bit CAN/ISO-TP/KWP",
        "source_protocol": "kawasaki-can-hack",
        "bitrate": 500000,
        "tx_id": 0x764,
        "rx_id": 0x746,
        "kind": "isotp-kwp",
        "local_lengths": {
            0x04: 1, 0x05: 1, 0x06: 1, 0x07: 1, 0x09: 2,
            0x0B: 1, 0x0C: 1, 0x0D: 2, 0x76: 1,
        },
    },
    "ninja7-2024-passive-can": {
        "model_claim": "Kawasaki Ninja 7 Hybrid 2024+ passive CAN observation",
        "transport": "11-bit CAN broadcast",
        "source_protocol": "mgithens1/kawasaki-can-hack (MIT)",
        "source_url": "https://github.com/mgithens1/kawasaki-can-hack/tree/26820ddf88d682c7071b0825252c7fa0b82c709a",
        "source_commit": "26820ddf88d682c7071b0825252c7fa0b82c709a",
        "bitrate": 500000,
        "kind": "ninja7-passive",
    },
    "ninja650-2025-obd-can": {
        "model_claim": "Kawasaki Ninja 650 / EX650 2025 source-reported target",
        "transport": "11-bit CAN/ISO-TP/standard OBD",
        "source_protocol": "kawasaki-can-tools",
        "bitrate": 500000,
        "tx_ids": (0x7DF, 0x7E0),
        "rx_id": 0x7E8,
        "kind": "isotp-obd",
    },
    "kds3-passive-can": {
        "model_claim": "Kawasaki Concours 14 / 1400GTR (2010+) KDS3-era passive CAN observation",
        "transport": "11-bit CAN broadcast",
        "source_protocol": "Arduino forum candidate table (zggtr.org topic 20461.0 via forum.arduino.cc/t/1455097)",
        "kind": "kds3",
        "notes": "Uses 0x120 raw-40 from the Aug 8 forum post; Maxkazoo/Kawasaki-CAN-Torque-Adapter@ce06cf7ab28a (concours14-2011-kds3-can) later uses Data1-60 for 0x120 and BE16/10 for 0x110. Do not assume either without hardware verification.",
    },
    "synthetic-kds-lab": {
        "model_claim": "Synthetic Kawasaki-shaped lab fixture; not a vehicle",
        "transport": "synthetic addressed-frame text fixture",
        "source_protocol": "REA synthetic-kawasaki-lab/v1",
        "baud": 10400,
        "ecu_address": 0x11,
        "tester_address": 0xF1,
        "kind": "synthetic",
    },
    "synthetic-ninja650-obd": {
        "model_claim": "Synthetic Ninja 650 / EX650-shaped lab fixture; not a vehicle",
        "transport": "synthetic 11-bit CAN/ISO-TP text fixture",
        "source_protocol": "REA synthetic-ninja650-obd-lab/v1",
        "bitrate": 500000,
        "tx_ids": (0x7E0,),
        "rx_id": 0x7E8,
        "kind": "synthetic-isotp",
    },
    "synthetic-z650-can": {
        "model_claim": "Synthetic Z650 / Z650RS-shaped lab fixture; not a vehicle",
        "transport": "synthetic private 11-bit CAN/ISO-TP text fixture",
        "source_protocol": "REA synthetic-z650-can-lab/v1",
        "tx_ids": (0x6A0,),
        "rx_id": 0x6A8,
        "kind": "synthetic-isotp",
    },
    "synthetic-zx6r-can": {
        "model_claim": "Synthetic ZX-6R / 636-shaped lab fixture; not a vehicle",
        "transport": "synthetic private 11-bit CAN/ISO-TP text fixture",
        "source_protocol": "REA synthetic-zx6r-can-lab/v1",
        "tx_ids": (0x6B0,),
        "rx_id": 0x6B8,
        "kind": "synthetic-isotp",
    },
    "synthetic-ninja7-kwp": {
        "model_claim": "Synthetic Ninja 7 Hybrid-shaped lab fixture; not a vehicle",
        "transport": "synthetic private 11-bit CAN/ISO-TP text fixture",
        "source_protocol": "REA synthetic-ninja7-kwp-lab/v1",
        "tx_ids": (0x6C0,),
        "rx_id": 0x6C8,
        "kind": "synthetic-isotp",
    },
    "synthetic-z1000sx-kline": {
        "model_claim": "Synthetic Z1000SX / Ninja 1000-shaped lab fixture; not a vehicle",
        "transport": "synthetic private addressed K-Line text fixture",
        "source_protocol": "REA synthetic-z1000sx-kline-lab/v1",
        "ecu_address": 0x15,
        "tester_address": 0xF6,
        "kind": "synthetic",
    },
    "synthetic-concours14-can": {
        "model_claim": "Synthetic Concours 14 / GTR1400-shaped lab fixture; not a vehicle",
        "transport": "synthetic private 11-bit CAN/ISO-TP text fixture",
        "source_protocol": "REA synthetic-concours14-can-lab/v1",
        "tx_ids": (0x6D0,),
        "rx_id": 0x6D8,
        "kind": "synthetic-isotp",
    },
    "synthetic-w230-kline": {
        "model_claim": "Synthetic W230 2024-2026-shaped lab fixture; not a vehicle",
        "transport": "synthetic private addressed K-Line text fixture",
        "source_protocol": "REA synthetic-w230-kline-lab/v1",
        "ecu_address": 0x12,
        "tester_address": 0xF3,
        "kind": "synthetic",
    },
    "synthetic-er6n-kline": {
        "model_claim": "Synthetic ER-6n 2006-shaped lab fixture; not a vehicle",
        "transport": "synthetic private addressed K-Line text fixture",
        "source_protocol": "REA synthetic-er6n-kline-lab/v1",
        "ecu_address": 0x13,
        "tester_address": 0xF4,
        "kind": "synthetic",
    },
    "synthetic-versys-kline": {
        "model_claim": "Synthetic Versys 650 2012-shaped lab fixture; not a vehicle",
        "transport": "synthetic private addressed K-Line text fixture",
        "source_protocol": "REA synthetic-versys-kline-lab/v1",
        "ecu_address": 0x14,
        "tester_address": 0xF5,
        "kind": "synthetic",
    },
}

# No mutation, security exchange, memory read, or control/programming
# service is decoded as an allowed operation. If one appears in a saved
# capture it remains an observation marked blocked.
MUTATING_SERVICES = {
    # 0x10 is a diagnostic-session service in the KWP lanes and is handled as
    # a read-only session observation below. Standard OBD mode 0x10 is not in
    # the selected OBD allowlist and is rejected there.
    0x04, 0x11, 0x14, 0x23, 0x27, 0x28, 0x2C, 0x2E, 0x2F,
    0x30, 0x31, 0x32, 0x33, 0x34, 0x35, 0x36, 0x37, 0x38,
    0x3B, 0x3D, 0x85,
}

DTC_PREFIXES = ("P", "C", "B", "U")


@dataclass(frozen=True)
class CaptureRecord:
    """One direction-labelled raw record parsed from the text interchange."""

    line: int
    direction: str
    transport: str
    data: bytes
    can_id: int | None = None
    extended: bool = False


@dataclass
class IsoTpState:
    expected: int
    payload: bytearray
    next_sequence: int


_DIRECTION_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:TX|TXD|OUT|SEND|REQUEST)(?![A-Za-z0-9])|"
    r"(?<![A-Za-z0-9])(?:RX|RXD|IN|RECV|RECEIVE|RESPONSE)(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_BYTE_RE = re.compile(r"(?<![0-9A-Fa-f])(?:0x)?([0-9A-Fa-f]{2})(?![0-9A-Fa-f])")
_COMPACT_RE = re.compile(r"(?<![0-9A-Fa-f])([0-9A-Fa-f]{4,})(?![0-9A-Fa-f])")
_CAN_HASH_RE = re.compile(
    r"(?<![0-9A-Fa-f])(?:0x)?([0-9A-Fa-f]{1,8})#([0-9A-Fa-f]{0,16})(?![0-9A-Fa-f])",
    re.IGNORECASE,
)
_CAN_BRACKET_RE = re.compile(
    r"(?<![0-9A-Fa-f])(?:0x)?([0-9A-Fa-f]{1,8})\s*\[(\d{1,2})\]\s*"
    r"((?:[0-9A-Fa-f]{2}[\s,]*){0,8})",
    re.IGNORECASE,
)
_CAN_KEY_VALUE_RE = re.compile(
    r"\b(?:id|can_id)\s*[=:]\s*(?:0x)?([0-9A-Fa-f]{1,8}).*?"
    r"\b(?:data|payload)\s*[=:]\s*([0-9A-Fa-f]{0,16})\b",
    re.IGNORECASE,
)


def _direction(line: str) -> str:
    match = _DIRECTION_RE.search(line)
    if match is None:
        if "->" in line:
            return "tx"
        if "<-" in line:
            return "rx"
        return "unknown"
    token = match.group(0).upper()
    return "tx" if token in {"TX", "TXD", "OUT", "SEND", "REQUEST"} else "rx"


def _parse_hex_bytes(line: str) -> bytes | None:
    # Ignore timestamps and logger metadata before the direction marker when
    # one exists. This keeps a value such as ``2026-12-08 TX ...`` from being
    # mistaken for leading frame bytes.
    after = _DIRECTION_RE.search(line)
    candidate = line[after.end() :] if after else line
    tokens = _BYTE_RE.findall(candidate)
    if len(tokens) >= 4:
        return bytes.fromhex("".join(tokens))
    # Some loggers print 8011F22109AF without spaces. Only accept an even,
    # bounded run after a direction marker; do not turn timestamps into bytes.
    runs = [run for run in _COMPACT_RE.findall(candidate) if len(run) % 2 == 0]
    if not runs:
        return None
    value = max(runs, key=len)
    if len(value) > 2 * 64:
        return None
    return bytes.fromhex(value)


def _parse_can(line: str) -> tuple[int, bytes, bool] | None:
    match = _CAN_HASH_RE.search(line)
    if match:
        can_id = int(match.group(1), 16)
        compact = match.group(2)
        if can_id > 0x1FFFFFFF or len(compact) % 2 or len(compact) > 16:
            return None
        return can_id, bytes.fromhex(compact), can_id > 0x7FF or bool(
            re.search(r"\b(?:EXT|EXTENDED)\b", line, re.IGNORECASE)
        )

    match = _CAN_BRACKET_RE.search(line)
    if match:
        can_id = int(match.group(1), 16)
        declared = int(match.group(2))
        tokens = re.findall(r"[0-9A-Fa-f]{2}", match.group(3))
        if can_id > 0x1FFFFFFF or declared > 8 or len(tokens) != declared:
            return None
        return can_id, bytes.fromhex("".join(tokens)), can_id > 0x7FF or bool(
            re.search(r"\b(?:EXT|EXTENDED)\b", line, re.IGNORECASE)
        )

    match = _CAN_KEY_VALUE_RE.search(line)
    if match:
        can_id = int(match.group(1), 16)
        compact = match.group(2)
        if can_id > 0x1FFFFFFF or len(compact) % 2:
            return None
        return can_id, bytes.fromhex(compact), can_id > 0x7FF or bool(
            re.search(r"\b(?:EXT|EXTENDED)\b", line, re.IGNORECASE)
        )
    return None


def parse_capture_line(line: str, line_number: int, lane: str) -> CaptureRecord | None:
    """Parse one supported text line without assigning protocol meaning."""
    definition = LANES[lane]
    direction = _direction(line)
    if definition["kind"] in {"kline", "synthetic"}:
        data = _parse_hex_bytes(line)
        if data is None:
            return None
        transport = "kline-like" if definition["kind"] == "synthetic" else "kline"
        return CaptureRecord(line_number, direction, transport, data)

    parsed = _parse_can(line)
    if parsed is None:
        return None
    can_id, data, extended = parsed
    return CaptureRecord(line_number, direction, "can", data, can_id, extended)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _public_raw(record: CaptureRecord, include_raw: bool) -> dict[str, Any]:
    result: dict[str, Any] = {
        "line": record.line,
        "direction": record.direction,
        "transport": record.transport,
        "length": len(record.data),
        "raw_sha256": _sha256(record.data),
    }
    if record.can_id is not None:
        result["can_id"] = f"0x{record.can_id:03X}"
        result["extended"] = record.extended
    if include_raw:
        result["raw_hex"] = record.data.hex(" ").upper()
    return result


def _lane_observation(
    record: CaptureRecord,
    *,
    status: str,
    include_raw: bool,
    **values: Any,
) -> dict[str, Any]:
    result = _public_raw(record, include_raw)
    result["status"] = status
    result.update(values)
    return result


def _address_ok(record: CaptureRecord, definition: dict[str, Any], target: int, source: int) -> bool:
    if record.direction == "tx":
        return (target, source) == (definition["ecu_address"], definition["tester_address"])
    if record.direction == "rx":
        return (target, source) == (definition["tester_address"], definition["ecu_address"])
    return False


def _kline_frame(data: bytes) -> tuple[dict[str, Any] | None, str | None]:
    """Parse addressed KWP-like length forms used by the source K-Line lanes."""
    if len(data) < 5:
        return None, "frame is shorter than an addressed K-Line frame"
    fmt = data[0]
    if not fmt & 0x80:
        return None, "non-addressed K-Line frame is outside this lane"
    length = fmt & 0x3F
    header = 3
    if length == 0:
        if len(data) < 5:
            return None, "separate-length K-Line header is truncated"
        length = data[3]
        header = 4
    if length < 1 or length > 63:
        return None, "K-Line payload length is outside the bounded range"
    expected = header + length + 1
    if len(data) != expected:
        return None, f"K-Line frame length mismatch: expected {expected}, got {len(data)}"
    computed = sum(data[:-1]) & 0xFF
    if data[-1] != computed:
        return None, f"K-Line checksum mismatch: expected {computed:02X}, got {data[-1]:02X}"
    return {
        "format": fmt,
        "target": data[1],
        "source": data[2],
        "payload": data[header : header + length],
        "checksum_valid": True,
    }, None


def _decode_kline_value(lane: str, local_id: int, data: bytes) -> dict[str, Any] | None:
    definition = LANES[lane]
    lengths = definition["local_lengths"].get(local_id)
    if lengths is None:
        return None
    allowed = (lengths,) if isinstance(lengths, int) else tuple(lengths)
    if len(data) not in allowed:
        return None
    result: dict[str, Any] = {
        "local_id": f"0x{local_id:02X}",
        "raw_data_sha256": _sha256(data),
        "confidence": definition.get("confidence", "source-scoped"),
        "evidence": definition.get("evidence_level", "source-reported candidate; target lane only"),
    }
    # Do not publish a shared/local-ID interpretation.  These formulas are
    # deliberately selected by the exact lane.
    if lane == "er6n-2006-kline":
        if local_id == 0x09:
            result.update(candidate_key="engine_speed", value=data[0] * 100 + data[1], unit="rpm")
        elif local_id == 0x0C:
            result.update(candidate_key="vehicle_speed", value=(data[0] * 100 + data[1]) / 2, unit="km/h")
        elif local_id in (0x06, 0x07):
            result.update(
                candidate_key="coolant_temperature" if local_id == 0x06 else "intake_air_temperature",
                value=(data[0] - 48) / 1.6,
                unit="°C",
            )
        elif local_id == 0x0A:
            result.update(candidate_key="battery_voltage", value=round(data[0] / 12.75, 2), unit="V")
        else:
            result["value"] = None
            result["unit"] = ""
            result["interpretation"] = "raw source candidate; no stable decode promoted"
    elif lane == "versys-650-2012-kline":
        if local_id == 0x09:
            result.update(candidate_key="engine_speed", value=(data[0] * 255 + data[1]) * 100 / 255, unit="rpm")
        elif local_id in (0x05, 0x06):
            result.update(
                candidate_key="intake_air_temperature" if local_id == 0x05 else "coolant_temperature",
                value=(data[0] - 48) / 1.6,
                unit="°C",
            )
            if local_id == 0x05:
                result["note"] = "upstream aster94 ISO.h:81-82 assigns 0x05=IAT (swapped vs iKawa/KDS2Bluetooth/kawasaki-can-hack 0x05=IAP)"
        elif local_id == 0x07:
            result.update(
                candidate_key="intake_pressure",
                value=data[0] * 4 * 0.136,
                unit="kPa",
                note="upstream aster94 ISO.h:81-82 assigns 0x07=IAP (swapped vs iKawa/KDS2Bluetooth/kawasaki-can-hack 0x07=IAT)",
            )
        elif local_id == 0x0C and len(data) == 1:
            result.update(candidate_key="vehicle_speed", value=data[0], unit="km/h")
        else:
            result["value"] = None
            result["unit"] = ""
            result["interpretation"] = "raw source candidate; no stable decode promoted"
    elif lane == "z1000sx-2013-kline":
        if local_id == 0x06:
            result.update(candidate_key="coolant_temperature", value=(data[0] - 48) / 1.6, unit="°C")
        elif local_id == 0x09:
            result.update(candidate_key="engine_speed", value=data[0] * 100 + data[1], unit="rpm")
        elif local_id == 0x0C:
            result.update(candidate_key="vehicle_speed", value=int.from_bytes(data, "big") / 2, unit="km/h")
        else:
            result["value"] = None
            result["unit"] = ""
            result["interpretation"] = "source-listed register; no stable decode promoted"
    else:  # W230
        if local_id == 0x09:
            result.update(candidate_key="engine_speed", value=int.from_bytes(data, "big") / 4, unit="rpm")
        elif local_id == 0x0C:
            result.update(candidate_key="vehicle_speed", value=data[0], unit="km/h")
        elif local_id == 0x0A:
            result.update(candidate_key="battery_voltage", value=int.from_bytes(data, "big") * 0.01, unit="V")
        elif local_id == 0x03:
            result.update(
                candidate_key="interlock",
                value=("neutral_and_clutch_candidate" if data == b"\x00\x00" else
                       "other_static_state_candidate" if data == b"\xff\xff" else None),
                unit="",
            )
        else:
            result["value"] = None
            result["unit"] = ""
            result["interpretation"] = "raw W230 candidate; no stable decode promoted"
    return result


def _decode_synthetic(record: CaptureRecord, lane: str, include_raw: bool) -> dict[str, Any]:
    """Decode only the selected REA fixture, never a real ECU protocol."""
    definition = LANES[lane]
    result: dict[str, Any] = {"transport": "synthetic", "synthetic_only": True}
    if record.transport != "kline-like":
        return _lane_observation(record, status="rejected", include_raw=include_raw, **result,
                                 error="synthetic lab expects addressed text frames")
    if len(record.data) < 5:
        return _lane_observation(record, status="rejected", include_raw=include_raw, **result,
                                 error="synthetic lab frame is truncated")
    if record.data[0] != 0x80:
        return _lane_observation(record, status="rejected", include_raw=include_raw, **result,
                                 error="synthetic lab frame has the wrong invented format marker")
    source, destination, length = record.data[1], record.data[2], record.data[3]
    payload_end = 4 + length
    if length == 0 or len(record.data) != payload_end + 1:
        return _lane_observation(record, status="rejected", include_raw=include_raw, **result,
                                 error="synthetic lab length does not exactly fit the frame")
    payload = record.data[4:payload_end]
    checksum = record.data[payload_end]
    if checksum != sum(record.data[:payload_end]) & 0xFF:
        return _lane_observation(record, status="rejected", include_raw=include_raw, **result,
                                 error="synthetic lab frame sum does not match")
    if record.direction not in {"tx", "rx"}:
        return _lane_observation(record, status="rejected", include_raw=include_raw, **result,
                                 error="synthetic lab direction is required")
    ecu_address = definition["ecu_address"]
    tester_address = definition["tester_address"]
    if (record.direction == "tx" and (source, destination) != (ecu_address, tester_address)) or (
        record.direction == "rx" and (source, destination) != (tester_address, ecu_address)
    ):
        return _lane_observation(record, status="rejected", include_raw=include_raw, **result,
                                 error="synthetic lab addresses do not match the fixture")
    blocked_request = {
        b"\xF0\x10": "synthetic_erase_or_write_request",
        b"\xF0\x11": "synthetic_commit_request",
        b"\xF0\x20": "synthetic_security_seed_request",
        b"\xF0\x21": "synthetic_security_key_request",
    }.get(payload[:2] if record.direction == "tx" else b"")
    if blocked_request is not None:
        result.update(
            operation=blocked_request,
            status_detail="invented mutating or security fixture; offline analysis never authorizes it",
        )
        return _lane_observation(record, status="blocked", include_raw=include_raw, **result)
    operation = {1: "synthetic_identity", 2: "synthetic_image_digest", 3: "synthetic_plan_digest"}.get(
        payload[1] if len(payload) > 1 and payload[0] in (0xF0, 0xF1) else -1,
        "synthetic_unclassified",
    )
    result.update(
        status_detail="invented fixture observation; not Kawasaki evidence",
        operation=operation,
        payload_sha256=_sha256(payload),
    )
    if payload[:1] in (b"\xF0", b"\xF1"):
        result["service"] = f"0x{payload[0]:02X}"
    return _lane_observation(record, status="observed", include_raw=include_raw, **result)


def _decode_kline(record: CaptureRecord, lane: str, include_raw: bool) -> dict[str, Any]:
    definition = LANES[lane]
    parsed, error = _kline_frame(record.data)
    if error:
        return _lane_observation(record, status="rejected", include_raw=include_raw, error=error)
    assert parsed is not None
    if not _address_ok(record, definition, parsed["target"], parsed["source"]):
        return _lane_observation(
            record,
            status="rejected",
            include_raw=include_raw,
            error="address pair does not match the selected exact lane",
            addresses={"target": f"0x{parsed['target']:02X}", "source": f"0x{parsed['source']:02X}"},
        )

    payload: bytes = parsed["payload"]
    result: dict[str, Any] = {
        "service": f"0x{payload[0]:02X}",
        "checksum_valid": True,
        "addresses": {"target": f"0x{parsed['target']:02X}", "source": f"0x{parsed['source']:02X}"},
    }
    service = payload[0]
    if service in MUTATING_SERVICES:
        return _lane_observation(
            record,
            status="blocked",
            include_raw=include_raw,
            **result,
            operation="mutating_or_security_service_seen",
            error="offline analysis does not replay or authorize this service",
        )
    if service in (0x81, 0x10, 0x3E):
        result["operation"] = {
            0x81: "start_communication_candidate",
            0x10: "diagnostic_session_candidate",
            0x3E: "tester_present_candidate",
        }[service]
        result["payload_sha256"] = _sha256(payload)
        return _lane_observation(record, status="observed", include_raw=include_raw, **result)
    if service == 0x7F:
        result["operation"] = "negative_response"
        if len(payload) == 3:
            result["rejected_service"] = f"0x{payload[1]:02X}"
            result["nrc"] = f"0x{payload[2]:02X}"
        else:
            result["error"] = "negative response shape is not three bytes"
        return _lane_observation(record, status="observed", include_raw=include_raw, **result)
    if service == 0x21:
        if len(payload) != 2 or record.direction != "tx":
            return _lane_observation(record, status="rejected", include_raw=include_raw, **result,
                                     error="read-local-identifier request must be a two-byte tester request")
        local_id = payload[1]
        expected = definition["local_lengths"].get(local_id)
        if expected is None:
            return _lane_observation(record, status="rejected", include_raw=include_raw, **result,
                                     error="local identifier is not in the selected lane allowlist",
                                     local_id=f"0x{local_id:02X}")
        result.update(operation="read_local_identifier_request", local_id=f"0x{local_id:02X}")
        return _lane_observation(record, status="observed", include_raw=include_raw, **result)
    if service == 0x61:
        if record.direction != "rx" or len(payload) < 3:
            return _lane_observation(record, status="rejected", include_raw=include_raw, **result,
                                     error="positive local-identifier response is truncated or in the wrong direction")
        local_id = payload[1]
        decoded = _decode_kline_value(lane, local_id, payload[2:])
        if decoded is None:
            return _lane_observation(record, status="rejected", include_raw=include_raw, **result,
                                     error="response length or local identifier is outside selected lane",
                                     local_id=f"0x{local_id:02X}")
        result.update(operation="read_local_identifier_response", **decoded)
        return _lane_observation(record, status="observed", include_raw=include_raw, **result)

    result.update(operation="unclassified_read_only_service", payload_sha256=_sha256(payload))
    return _lane_observation(record, status="observed", include_raw=include_raw, **result)


def _isotp_feed(states: dict[tuple[str, int], IsoTpState], record: CaptureRecord) -> tuple[bytes | None, str | None]:
    """Return a complete ISO-TP payload or a bounded frame-level observation."""
    if not record.data:
        return None, "empty CAN data"
    pci_type = record.data[0] >> 4
    key = (record.direction, record.can_id or -1)
    if pci_type == 0:
        length = record.data[0] & 0x0F
        if length == 0 or length > len(record.data) - 1:
            return None, "invalid ISO-TP single-frame length"
        if key in states:
            del states[key]
        return bytes(record.data[1 : 1 + length]), None
    if pci_type == 1:
        if len(record.data) < 2:
            return None, "truncated ISO-TP first frame"
        expected = ((record.data[0] & 0x0F) << 8) | record.data[1]
        if expected <= 7 or expected > 4095:
            return None, "ISO-TP first-frame length is outside classic CAN bounds"
        states[key] = IsoTpState(expected, bytearray(record.data[2:]), 1)
        return None, "isotp_first_frame"
    if pci_type == 2:
        state = states.get(key)
        if state is None:
            return None, "ISO-TP consecutive frame has no first frame"
        sequence = record.data[0] & 0x0F
        if sequence != state.next_sequence:
            del states[key]
            return None, f"ISO-TP sequence mismatch: expected {state.next_sequence}, got {sequence}"
        state.payload.extend(record.data[1:])
        state.next_sequence = (state.next_sequence + 1) & 0x0F
        if len(state.payload) < state.expected:
            return None, "isotp_consecutive_frame"
        payload = bytes(state.payload[: state.expected])
        del states[key]
        return payload, None
    if pci_type == 3:
        return None, "isotp_flow_control"
    return None, "unknown ISO-TP PCI type"


def _hash_or_value(data: bytes, include_sensitive: bool) -> dict[str, Any]:
    result: dict[str, Any] = {"length": len(data), "sha256": _sha256(data)}
    if include_sensitive:
        try:
            decoded = data.decode("ascii")
        except UnicodeDecodeError:
            decoded = ""
        if decoded and all(32 <= ord(char) <= 126 for char in decoded):
            result["ascii"] = decoded
        else:
            result["hex"] = data.hex().upper()
    return result


def _decode_dtc_bytes(data: bytes) -> list[str]:
    codes: list[str] = []
    if len(data) % 2:
        return codes
    for index in range(0, len(data), 2):
        hi, lo = data[index : index + 2]
        if hi == 0 and lo == 0:
            continue
        prefix = DTC_PREFIXES[(hi >> 6) & 0x03]
        codes.append(f"{prefix}{(hi >> 4) & 0x03}{hi & 0x0F:X}{lo:02X}")
    return codes


def _decode_kwp_payload(payload: bytes, lane: str, include_sensitive: bool) -> tuple[str, dict[str, Any]]:
    if not payload:
        return "rejected", {"error": "empty KWP payload"}
    service = payload[0]
    if service in MUTATING_SERVICES:
        return "blocked", {
            "operation": "mutating_or_security_service_seen",
            "error": "offline analysis does not replay or authorize this service",
        }
    if service == 0x7F:
        values: dict[str, Any] = {"operation": "negative_response"}
        if len(payload) == 3:
            values.update(rejected_service=f"0x{payload[1]:02X}", nrc=f"0x{payload[2]:02X}")
        return "observed", values
    if service == 0x61:
        if len(payload) < 3:
            return "rejected", {"error": "KWP local-identifier response is truncated"}
        local_id = payload[1]
        data = payload[2:]
        expected = LANES[lane]["local_lengths"].get(local_id)
        if expected is None or len(data) != expected:
            return "rejected", {
                "error": "local identifier or response length is outside selected lane",
                "local_id": f"0x{local_id:02X}",
            }
        result: dict[str, Any] = {
            "operation": "read_local_identifier_response",
            "local_id": f"0x{local_id:02X}",
            "raw_data_sha256": _sha256(data),
            "evidence": "source-reported candidate; Ninja 7 lane only",
        }
        if local_id == 0x09:
            result.update(candidate_key="engine_speed", value=int.from_bytes(data, "big") / 4, unit="rpm")
        elif local_id == 0x0C:
            result.update(candidate_key="vehicle_speed", value=data[0], unit="km/h")
        elif local_id == 0x0D:
            result.update(candidate_key="vehicle_speed_alt", value=int.from_bytes(data, "big") / 2, unit="km/h")
        elif local_id in (0x06, 0x07):
            result.update(candidate_key="coolant_temperature" if local_id == 0x06 else "intake_air_temperature",
                          value=data[0] - 40, unit="°C")
        elif local_id == 0x76:
            result.update(candidate_key="battery_voltage", value=data[0] / 8, unit="V")
        else:
            result.update(value=None, unit="", interpretation="raw source candidate; no stable decode promoted")
        return "observed", result
    if service == 0x5A:
        return "observed", {
            "operation": "ecu_identification_candidate",
            "identity_status": "unverified_source_response",
            "value": _hash_or_value(payload[1:], include_sensitive),
        }
    if service == 0x58:
        if payload == b"\x58\x00":
            return "observed", {"operation": "stored_dtc_response_candidate", "dtcs": []}
        if len(payload) >= 3:
            count = int.from_bytes(payload[1:3], "big")
            records = payload[3:]
            if len(records) == count * 3:
                return "observed", {
                    "operation": "stored_dtc_response_candidate",
                    "dtcs": _decode_dtc_bytes(b"".join(records[i : i + 2] for i in range(0, len(records), 3))),
                    "status_bytes": [records[i + 2] for i in range(0, len(records), 3)],
                    "interpretation": "nonzero layout remains source candidate",
                }
        return "rejected", {"error": "Ninja 7 DTC response count or length is inconsistent"}
    if service in (0x10, 0x3E, 0x1A, 0x18, 0x21):
        return "observed", {"operation": "read_only_service_candidate", "payload_sha256": _sha256(payload)}
    return "observed", {"operation": "unclassified_read_only_payload", "payload_sha256": _sha256(payload)}


def _decode_obd_payload(payload: bytes, include_sensitive: bool) -> tuple[str, dict[str, Any]]:
    if not payload:
        return "rejected", {"error": "empty OBD payload"}
    service = payload[0]
    if service in MUTATING_SERVICES or service in (0x44,):
        return "blocked", {
            "operation": "mutating_or_programming_service_seen",
            "error": "offline analysis does not replay or authorize this service",
        }
    if service == 0x7F:
        values: dict[str, Any] = {"operation": "negative_response"}
        if len(payload) == 3:
            values.update(rejected_service=f"0x{payload[1]:02X}", nrc=f"0x{payload[2]:02X}")
        return "observed", values
    if service in (0x41,):
        if len(payload) < 2:
            return "rejected", {"error": "Mode 01 response is truncated"}
        pid = payload[1]
        data = payload[2:]
        expected = {
            0x04: 1, 0x05: 1, 0x06: 1, 0x0B: 1, 0x0C: 2,
            0x0D: 1, 0x0E: 1, 0x0F: 1, 0x11: 1, 0x1F: 2,
            0x20: 4, 0x2F: 1, 0x33: 1, 0x40: 4, 0x42: 2,
            0x5C: 1, 0x5E: 2,
        }.get(pid)
        if expected is not None and len(data) != expected:
            return "rejected", {"error": "Mode 01 PID response length mismatch", "pid": f"0x{pid:02X}"}
        result: dict[str, Any] = {"operation": "mode_01_pid_response", "pid": f"0x{pid:02X}",
                                  "raw_data_sha256": _sha256(data), "evidence": "standard OBD scaling; source lane only"}
        if pid == 0x04 and len(data) == 1:
            result.update(candidate_key="engine_load", value=data[0] * 100 / 255, unit="%")
        elif pid == 0x05 and len(data) == 1:
            result.update(candidate_key="coolant_temperature", value=data[0] - 40, unit="°C")
        elif pid == 0x0B and len(data) == 1:
            result.update(candidate_key="manifold_pressure", value=data[0], unit="kPa")
        elif pid == 0x0C and len(data) == 2:
            result.update(candidate_key="engine_speed", value=int.from_bytes(data, "big") / 4, unit="rpm")
        elif pid == 0x0D and len(data) == 1:
            result.update(candidate_key="vehicle_speed", value=data[0], unit="km/h")
        elif pid in (0x0F, 0x5C) and len(data) == 1:
            result.update(candidate_key="intake_air_temperature" if pid == 0x0F else "oil_temperature",
                          value=data[0] - 40, unit="°C")
        elif pid == 0x11 and len(data) == 1:
            result.update(candidate_key="throttle_position", value=data[0] * 100 / 255, unit="%")
        else:
            result.update(value=None, unit="", interpretation="raw standard PID not decoded by this lane")
        return "observed", result
    if service in (0x43, 0x47):
        return "observed", {
            "operation": "stored_or_pending_dtc_response",
            "mode": f"0x{service - 0x40:02X}",
            "dtcs": _decode_dtc_bytes(payload[1:]),
            "evidence": "standard OBD DTC shape; selected ECU only",
        }
    if service == 0x49:
        if len(payload) < 2:
            return "rejected", {"error": "Mode 09 response is truncated"}
        pid = payload[1]
        value = payload[2:]
        result: dict[str, Any] = {
            "operation": "mode_09_identity_candidate",
            "pid": f"0x{pid:02X}",
            "identity_status": "unverified_obd_response_not_ecu_authentication",
        }
        # VIN and calibration strings are deliberately digested by default.
        if pid == 0x02 and len(value) >= 1:
            result["field"] = "VIN_candidate"
            result["value"] = _hash_or_value(value[1:] if value[0] == 1 else value, include_sensitive)
        elif pid == 0x04 and len(value) >= 1:
            result["field"] = "calibration_id_candidate"
            result["value"] = _hash_or_value(value[1:] if value[0] >= 1 else value, include_sensitive)
        elif pid == 0x06:
            result["field"] = "cvn_candidate"
            result["value"] = _hash_or_value(value, include_sensitive)
        else:
            result["field"] = "mode_09_raw_candidate"
            result["value"] = _hash_or_value(value, include_sensitive)
        return "observed", result
    if service in (0x01, 0x03, 0x07, 0x09):
        return "observed", {"operation": "read_only_obd_request", "mode": f"0x{service:02X}",
                             "payload_sha256": _sha256(payload)}
    return "rejected", {"error": "service is outside the selected standard OBD read-only lane"}


def _decode_kds3(record: CaptureRecord, include_raw: bool) -> dict[str, Any]:
    assert record.can_id is not None
    if record.extended:
        return _lane_observation(record, status="rejected", include_raw=include_raw,
                                 error="passive candidate table is standard 11-bit CAN only")
    if record.direction != "rx":
        return _lane_observation(record, status="ignored", include_raw=include_raw,
                                 operation="transmitted_record_not_decoded_in_passive_lane")
    if 0x700 <= record.can_id <= 0x7FF:
        return _lane_observation(record, status="ignored", include_raw=include_raw,
                                 operation="diagnostic_range_not_decoded")
    lengths = {
        0x010: 8, 0x018: 8, 0x050: 8, 0x058: 8, 0x060: 8,
        0x100: 6, 0x110: 6, 0x120: 6, 0x121: 2, 0x130: 4,
        0x220: 8, 0x221: 8, 0x223: 8, 0x224: 8, 0x225: 8,
        0x227: 8, 0x230: 8, 0x321: 8, 0x695: 8, 0x696: 8,
    }
    expected = lengths.get(record.can_id)
    if expected is None:
        return _lane_observation(record, status="ignored", include_raw=include_raw,
                                 operation="unlisted_passive_broadcast")
    if len(record.data) != expected:
        return _lane_observation(record, status="rejected", include_raw=include_raw,
                                 error=f"candidate frame length mismatch: expected {expected}")
    data = record.data
    values: dict[str, Any]
    button_names = {0x050: "ktrc", 0x058: "kact", 0x060: "mode_eco"}
    bool_status_names = {
        0x220: "ignition_on",
        0x223: "steering_unlocked",
        0x224: "ktrc_enabled",
        0x227: "eco_on",
    }
    if record.can_id == 0x010:
        values = {
            "candidate_key": "wheel_speed_raw",
            "raw_data_sha256": _sha256(data),
            "unit": "raw",
            "interpretation": "front/rear wheel speed; byte layout not specified in source",
        }
        if include_raw:
            values["raw_value"] = data.hex().upper()
    elif record.can_id == 0x018:
        values = {
            "candidate_key": "brake",
            "brake_depressed": data[0] == 0,
            "brake_released": data[0] == 8,
            "unit": "candidate",
        }
    elif record.can_id in button_names:
        values = {
            "candidate_key": "button",
            "button": button_names[record.can_id],
            "raw_value": data[0],
            "unit": "candidate",
        }
    elif record.can_id == 0x100:
        values = {"candidate_key": "engine_speed", "value": int.from_bytes(data[:2], "big"), "unit": "rpm"}
    elif record.can_id == 0x110:
        values = {"candidate_key": "vehicle_speed_raw", "value": int.from_bytes(data[:2], "big"), "unit": "raw"}
    elif record.can_id == 0x120:
        values = {
            "candidate_key": "coolant_temperature",
            "value": int.from_bytes(data[:2], "big") - 40,
            "unit": "°C",
            "note": "forum post #1 uses raw-40; Maxkazoo DataConversion.cpp later uses Data1-60",
        }
    elif record.can_id == 0x121:
        values = {"candidate_key": "gear", "value": data[0], "unit": "candidate", "neutral_flag": bool(data[1])}
    elif record.can_id == 0x130:
        values = {
            "candidate_key": "tpms",
            "front_psi": round(data[0] * 0.2, 1),
            "rear_psi": round(data[1] * 0.2, 1),
            "front_warning": bool(data[2]),
            "rear_warning": bool(data[3]),
            "unit": "candidate",
        }
    elif record.can_id == 0x221:
        values = {"candidate_key": "unlabeled_status", "raw_value": data[0], "unit": "candidate"}
    elif record.can_id == 0x225:
        values = {
            "candidate_key": "kact_mode",
            "raw_value": data[0],
            "low_combined": data[0] == 1,
            "high_combined": data[0] == 2,
            "unit": "candidate",
        }
    elif record.can_id in bool_status_names:
        values = {
            "candidate_key": bool_status_names[record.can_id],
            "value": bool(data[0]),
            "raw_value": data[0],
            "unit": "candidate",
        }
    elif record.can_id == 0x230:
        values = {
            "candidate_key": "ktrc_error_raw",
            "raw_data_sha256": _sha256(data),
            "unit": "raw",
        }
        if include_raw:
            values["raw_value"] = data.hex().upper()
    elif record.can_id == 0x321:
        values = {"candidate_key": "engine_state", "running": data[0] == 1, "stopped": data[0] == 5,
                  "unit": "candidate"}
    else:  # 0x695 / 0x696 TPMS sensor messages (Table 2)
        if record.can_id == 0x695 and data[7] == 0xFF:
            values = {
                "candidate_key": "tpms_sensor",
                "side": "unknown",
                "sensor_id": _hash_or_value(data[:4], include_raw),
                "psi": round(data[5] * 0.2, 1),
                "unit": "candidate",
            }
        elif data[7] == 0x00:
            values = {
                "candidate_key": "tpms_sensor",
                "side": "front" if record.can_id == 0x695 else "rear",
                "psi": round(data[4] * 0.2, 1),
                "counter": data[5],
                "psi_repeat": round(data[6] * 0.2, 1),
                "unit": "candidate",
            }
        else:
            values = {
                "candidate_key": "tpms_sensor",
                "side": "front" if record.can_id == 0x695 else "rear",
                "raw_data_sha256": _sha256(data),
                "unit": "raw",
                "interpretation": "unexpected trailing byte in TPMS sensor frame",
            }
            if include_raw:
                values["raw_value"] = data.hex().upper()
    values["evidence"] = "single forum observation set; passive candidate only"
    return _lane_observation(record, status="observed", include_raw=include_raw, **values)


def _decode_concours14_can(record: CaptureRecord, include_raw: bool) -> dict[str, Any]:
    """Decode only Maxkazoo's source-scoped Concours 14 CAN candidates.

    The inspected source uses ordinary 8-byte CAN frames for both its passive
    broadcast cache and its internally scheduled KWP-like requests.  This is
    deliberately not routed through the ISO-TP or standard-OBD decoders: the
    source does not provide a committed raw transcript that would justify
    promoting either transport interpretation beyond this exact lane.
    """
    definition = LANES["concours14-2011-kds3-can"]
    assert record.can_id is not None
    if record.extended:
        return _lane_observation(record, status="rejected", include_raw=include_raw,
                                 error="selected Concours lane requires standard 11-bit CAN")

    broadcast_ids = set(definition["broadcast_ids"])
    if record.can_id in broadcast_ids:
        if record.direction == "tx":
            return _lane_observation(record, status="ignored", include_raw=include_raw,
                                     operation="transmitted_broadcast_not_decoded_in_passive_candidate_path")
        if len(record.data) < 2:
            return _lane_observation(record, status="rejected", include_raw=include_raw,
                                     error="source broadcast candidate requires at least two data bytes")
        data = record.data
        evidence = definition["evidence_level"]
        if record.can_id == 0x100:
            values = {
                "candidate_key": "engine_speed",
                "value": int.from_bytes(data[:2], "big"),
                "unit": "rpm",
                "formula": "BE16 raw value",
            }
        elif record.can_id == 0x110:
            raw = int.from_bytes(data[:2], "big")
            values = {
                "candidate_key": "vehicle_speed",
                "value": raw / 10,
                "raw_value": raw,
                "unit": "km/h",
                "formula": "BE16 raw / 10",
            }
        elif record.can_id == 0x120:
            values = {
                "candidate_key": "coolant_temperature",
                "value": data[1] - 60,
                "unit": "°C",
                "formula": "Data1 - 60",
            }
        elif record.can_id == 0x121:
            values = {
                "candidate_key": "gear",
                "value": data[0],
                "unit": "candidate",
                "neutral_flag": bool(data[1]),
                "formula": "Data0; Data1 is a source-labelled neutral flag",
            }
        else:  # 0x32F; the source explicitly leaves the physical coefficient provisional.
            values = {
                "candidate_key": "fuel_flow_raw",
                "raw_value": int.from_bytes(data[:2], "big"),
                "unit": "raw",
                "formula": "BE16 Data0:Data1; physical coefficient unconfirmed",
                "interpretation": "provisional fuel-flow candidate; no L/h conversion promoted",
            }
        values["evidence"] = evidence
        return _lane_observation(record, status="observed", include_raw=include_raw, **values)

    if record.can_id not in {definition["tx_id"], definition["rx_id"]}:
        return _lane_observation(record, status="ignored", include_raw=include_raw,
                                 operation="CAN identifier belongs to another lane")
    expected_direction = "tx" if record.can_id == definition["tx_id"] else "rx"
    if record.direction != expected_direction:
        return _lane_observation(record, status="rejected", include_raw=include_raw,
                                 error="diagnostic CAN direction and identifier do not match selected lane")
    if len(record.data) != 8:
        return _lane_observation(record, status="rejected", include_raw=include_raw,
                                 error="source diagnostic implementation emits eight-byte CAN frames")
    frame = record.data
    declared = frame[0]
    if declared == 0 or declared > 7 or declared + 1 > len(frame):
        return _lane_observation(record, status="rejected", include_raw=include_raw,
                                 error="source KWP-like CAN length byte is invalid")
    payload = frame[1 : 1 + declared]
    if any(frame[1 + declared :]):
        return _lane_observation(record, status="rejected", include_raw=include_raw,
                                 error="nonzero bytes follow the source padded KWP-like payload")

    service = payload[0]
    base = {
        "service": f"0x{service:02X}",
        "transport_note": "source-padded KWP-like CAN candidate; not generic ISO-TP",
        "evidence": definition["evidence_level"],
    }
    if service in MUTATING_SERVICES:
        return _lane_observation(record, status="blocked", include_raw=include_raw, **base,
                                 operation="mutating_or_security_service_seen",
                                 error="offline analysis does not replay or authorize this service")
    if record.direction == "tx":
        if service == 0x10 and payload == b"\x10\x80":
            base["operation"] = "diagnostic_session_request_candidate"
            base["session_type"] = "0x80"
            return _lane_observation(record, status="observed", include_raw=include_raw, **base)
        if service == 0x21:
            if len(payload) != 2:
                return _lane_observation(record, status="rejected", include_raw=include_raw, **base,
                                         error="local-identifier request candidate must contain one ID")
            local_id = payload[1]
            if local_id not in {0x04, 0x05, 0x07, 0x08}:
                return _lane_observation(record, status="rejected", include_raw=include_raw, **base,
                                         error="local identifier is outside the source scheduler candidate set",
                                         local_id=f"0x{local_id:02X}")
            base.update(operation="read_local_identifier_request_candidate",
                        local_id=f"0x{local_id:02X}")
            return _lane_observation(record, status="observed", include_raw=include_raw, **base)
        return _lane_observation(record, status="rejected", include_raw=include_raw, **base,
                                 error="request service is outside the selected source read-only candidate set")

    if service == 0x50 and payload == b"\x50\x80":
        base.update(operation="diagnostic_session_response_candidate", session_type="0x80")
        return _lane_observation(record, status="observed", include_raw=include_raw, **base)
    if service == 0x61:
        if len(payload) != 4:
            return _lane_observation(record, status="rejected", include_raw=include_raw, **base,
                                     error="local-identifier response candidate must contain exactly two data bytes")
        local_id = payload[1]
        data = payload[2:]
        if local_id not in {0x04, 0x05, 0x07, 0x08}:
            return _lane_observation(record, status="rejected", include_raw=include_raw, **base,
                                     error="local identifier is outside the source scheduler candidate set",
                                     local_id=f"0x{local_id:02X}")
        base.update(operation="read_local_identifier_response_candidate",
                    local_id=f"0x{local_id:02X}", raw_data_sha256=_sha256(data))
        raw = int.from_bytes(data, "big")
        if local_id == 0x04:
            base.update(candidate_key="throttle_sensor_voltage", raw_value=raw,
                        value=raw * 0.00488, unit="V",
                        formula="raw * 0.00488; source initial calibration only")
        elif local_id == 0x05:
            base.update(candidate_key="intake_pressure", raw_value=raw,
                        value=raw * 0.9277344, unit="mmHg",
                        formula="raw * 0.9277344; source candidate")
        elif local_id == 0x07:
            base.update(candidate_key="intake_air_temperature", raw_value=raw,
                        value=raw - 40, unit="°C",
                        formula="raw - 40; source candidate")
        else:
            base.update(candidate_key="atmospheric_pressure", raw_value=raw,
                        value=raw * 0.9277344, unit="mmHg",
                        formula="raw * 0.9277344; source candidate")
        return _lane_observation(record, status="observed", include_raw=include_raw, **base)
    if service == 0x7F:
        if len(payload) != 3:
            return _lane_observation(record, status="rejected", include_raw=include_raw, **base,
                                     error="negative response candidate must contain service and reason")
        base.update(operation="negative_response_candidate",
                    rejected_service=f"0x{payload[1]:02X}", nrc=f"0x{payload[2]:02X}")
        return _lane_observation(record, status="observed", include_raw=include_raw, **base)
    return _lane_observation(record, status="rejected", include_raw=include_raw, **base,
                             error="response service is outside the selected source read-only candidate set")


def _decode_synthetic_isotp_payload(
    payload: bytes,
    record: CaptureRecord,
    include_raw: bool,
) -> dict[str, Any]:
    """Decode only the private synthetic payloads, never OBD/Kawasaki bytes."""
    result: dict[str, Any] = {
        "transport": "synthetic-isotp",
        "synthetic_only": True,
        "status_detail": "invented ISO-TP fixture; not OBD or Kawasaki evidence",
    }
    if len(payload) < 2 or payload[0] not in (0xF0, 0xF1):
        return _lane_observation(record, status="rejected", include_raw=include_raw, **result,
                                 error="synthetic payload has an unknown private service")
    blocked_request = {
        b"\xF0\x10": "synthetic_erase_or_write_request",
        b"\xF0\x11": "synthetic_commit_request",
        b"\xF0\x20": "synthetic_security_seed_request",
        b"\xF0\x21": "synthetic_security_key_request",
    }.get(payload[:2] if record.direction == "tx" else b"")
    if blocked_request is not None:
        result.update(
            operation=blocked_request,
            status_detail="invented mutating or security fixture; offline analysis never authorizes it",
        )
        return _lane_observation(record, status="blocked", include_raw=include_raw, **result)
    operation = {
        (0xF0, 1): "synthetic_identity_request",
        (0xF0, 2): "synthetic_image_digest_request",
        (0xF0, 3): "synthetic_plan_digest_request",
        (0xF1, 1): "synthetic_identity_response",
        (0xF1, 2): "synthetic_image_digest_response",
        (0xF1, 3): "synthetic_plan_digest_response",
    }.get((payload[0], payload[1]), "synthetic_unclassified")
    result.update(operation=operation, payload_sha256=_sha256(payload))
    result["private_service"] = f"0x{payload[0]:02X}"
    return _lane_observation(record, status="observed", include_raw=include_raw, **result)


def _decode_ninja7_passive(
    record: CaptureRecord,
    include_raw: bool,
    include_sensitive: bool,
) -> dict[str, Any]:
    """Decode Ninja 7 Hybrid (2024+) passive CAN broadcasts (kawasaki-can-hack, MIT)."""
    assert record.can_id is not None
    if record.extended:
        return _lane_observation(record, status="rejected", include_raw=include_raw,
                                 error="passive Ninja 7 table is standard 11-bit CAN only")
    if record.direction != "rx":
        return _lane_observation(record, status="ignored", include_raw=include_raw,
                                 operation="transmitted_record_not_decoded_in_passive_lane")
    min_lengths = {
        0x050: 1, 0x054: 2, 0x121: 2, 0x222: 2,
        0x271: 1, 0x272: 1, 0x273: 1,
        0x280: 6, 0x282: 2, 0x284: 7, 0x720: 8, 0x728: 1,
    }
    minimum = min_lengths.get(record.can_id)
    if minimum is None:
        if 0x700 <= record.can_id <= 0x7FF:
            return _lane_observation(record, status="ignored", include_raw=include_raw,
                                     operation="diagnostic_range_not_decoded")
        return _lane_observation(record, status="ignored", include_raw=include_raw,
                                 operation="unlisted_passive_broadcast")
    if len(record.data) < minimum:
        return _lane_observation(record, status="rejected", include_raw=include_raw,
                                 error=f"candidate frame too short: expected at least {minimum}")
    data = record.data
    fid = record.can_id
    powertrain_states = {
        0x9D: "hybrid",
        0x5D: "ev",
        0x95: "transition_hybrid",
        0x55: "transition_ev",
        0x1D: "startup",
    }
    values: dict[str, Any]
    if fid == 0x050:
        values = {
            "candidate_key": "ride_mode",
            "ride_mode_raw": data[0],
            "value": {0: "eco_off", 1: "hybrid", 2: "sport"}.get(data[0], "unknown"),
            "unit": "candidate",
        }
    elif fid == 0x054:
        values = {
            "candidate_key": "ride_mode_ev",
            "ev_flag_raw": data[0],
            "ev_bit_set": bool(data[0] & 0x40),
            "powertrain_state_candidate": powertrain_states.get(data[0], "unknown"),
            "drive_mode_raw": data[1],
            "drive_mode_candidate": {1: "sport_hybrid", 2: "eco_hybrid", 3: "eco_auto", 6: "walk"}.get(
                data[1], "unknown"
            ),
            "unit": "candidate",
        }
    elif fid == 0x121:
        values = {
            "candidate_key": "gear",
            "gear_raw": (data[0] << 8) | data[1],
            "neutral": data[0] == 0 and data[1] == 0,
            "in_gear": data[0] == 1 and data[1] == 0,
            "unit": "candidate",
        }
    elif fid == 0x222:
        word = (data[0] << 8) | data[1]
        values = {"candidate_key": "status", "status_raw": word, "key_on_candidate": word == 0x0020, "unit": "candidate"}
    elif fid in (0x271, 0x272, 0x273):
        values = {
            "candidate_key": "ecu_id_part",
            "part": {0x271: 1, 0x272: 2, 0x273: 3}[fid],
            "identity_status": "unverified_passive_broadcast_not_ecu_authentication",
            "value": _hash_or_value(data.rstrip(b"\x00"), include_sensitive),
        }
    elif fid == 0x280:
        values = {
            "candidate_key": "full_status",
            "header_raw": data[0],
            "ev_flag_raw": data[1],
            "ev_bit_set": bool(data[1] & 0x40),
            "powertrain_state_candidate": powertrain_states.get(data[1], "unknown"),
            "drive_mode_raw": data[2],
            "drive_mode_candidate": {
                0x11: "sport_hybrid", 0x12: "eco_hybrid", 0x13: "eco_auto", 0x16: "walk", 0x19: "key_off",
            }.get(data[2], "unknown"),
            "gear_flag_raw": data[4],
            "gear_state_candidate": {0x45: "neutral", 0x55: "in_gear"}.get(data[4], "unknown"),
            "engine_flag_raw": data[5],
            "engine_active_candidate": data[5] == 0x04,
            "unit": "candidate",
        }
    elif fid == 0x282:
        values = {"candidate_key": "battery_voltage", "value": data[1] / 8.0, "unit": "V"}
    elif fid == 0x284:
        values = {
            "candidate_key": "temp_tracking_a",
            "drift_raw": data[1],
            "temp_c_candidates": [data[4] - 40, data[5] - 40, data[6] - 40],
            "unit": "°C",
        }
    elif fid == 0x720:
        values = {
            "candidate_key": "temperature_sensors",
            "iat1_c_candidate": round(((data[0] << 8) | data[1]) / 256.0, 2),
            "iat2_c_candidate": round(((data[2] << 8) | data[3]) / 256.0, 2),
            "temp3_c_candidate": data[4] - 40,
            "temp4_c_candidate": data[5] - 40,
            "temp5_c_candidate": data[6] - 40,
            "temp6_c_candidate": data[7] - 40,
            "unit": "°C",
        }
    else:  # 0x728
        values = {"candidate_key": "heartbeat", "heartbeat_raw": data[0], "unit": "raw"}
    values["evidence"] = "single Ninja 7 Hybrid observation set (kawasaki-can-hack MIT); passive candidate only"
    return _lane_observation(record, status="observed", include_raw=include_raw, **values)


def _decode_can_record(
    record: CaptureRecord,
    lane: str,
    states: dict[tuple[str, int], IsoTpState],
    include_raw: bool,
    include_sensitive: bool,
) -> dict[str, Any]:
    definition = LANES[lane]
    if definition["kind"] == "kds3":
        return _decode_kds3(record, include_raw)
    if definition["kind"] == "can-kds3":
        return _decode_concours14_can(record, include_raw)
    if definition["kind"] == "ninja7-passive":
        return _decode_ninja7_passive(record, include_raw, include_sensitive)
    assert record.can_id is not None
    if record.extended:
        return _lane_observation(record, status="rejected", include_raw=include_raw,
                                 error="selected lane requires standard 11-bit CAN")
    expected_ids = set(definition.get("tx_ids", ())) | {definition.get("tx_id", -1), definition["rx_id"]}
    if record.can_id not in expected_ids:
        return _lane_observation(record, status="ignored", include_raw=include_raw,
                                 operation="CAN identifier belongs to another lane")
    if record.direction not in {"tx", "rx"}:
        return _lane_observation(record, status="rejected", include_raw=include_raw,
                                 error="direction is required for an active exact-lane CAN observation")
    if definition["kind"] == "synthetic-isotp":
        if (record.direction == "tx" and record.can_id not in definition["tx_ids"]) or (
            record.direction == "rx" and record.can_id != definition["rx_id"]
        ):
            return _lane_observation(record, status="rejected", include_raw=include_raw,
                                     error="synthetic private CAN direction and identifier do not match the fixture")
        payload, frame_note = _isotp_feed(states, record)
        if payload is None:
            return _lane_observation(record, status="observed" if frame_note in {
                "isotp_first_frame", "isotp_consecutive_frame", "isotp_flow_control"
            } else "rejected", include_raw=include_raw, operation=frame_note,
                                     synthetic_only=True, transport="synthetic-isotp")
        observation = _decode_synthetic_isotp_payload(payload, record, include_raw)
        observation["isotp_payload_sha256"] = _sha256(payload)
        return observation

    if definition["kind"] == "isotp-kwp":

        if (record.direction == "tx" and record.can_id != definition["tx_id"]) or (
            record.direction == "rx" and record.can_id != definition["rx_id"]
        ):
            return _lane_observation(record, status="rejected", include_raw=include_raw,
                                     error="CAN direction and identifier do not match Ninja 7 lane")
        payload, frame_note = _isotp_feed(states, record)
        if payload is None:
            return _lane_observation(record, status="observed" if frame_note in {
                "isotp_first_frame", "isotp_consecutive_frame", "isotp_flow_control"
            } else "rejected", include_raw=include_raw, operation=frame_note)
        status, values = _decode_kwp_payload(payload, lane, include_sensitive)
        return _lane_observation(record, status=status, include_raw=include_raw,
                                 isotp_payload_sha256=_sha256(payload), **values)

    if (record.direction == "tx" and record.can_id not in definition["tx_ids"]) or (
        record.direction == "rx" and record.can_id != definition["rx_id"]
    ):
        return _lane_observation(record, status="rejected", include_raw=include_raw,
                                 error="CAN direction and identifier do not match Ninja 650 OBD lane")
    payload, frame_note = _isotp_feed(states, record)
    if payload is None:
        return _lane_observation(record, status="observed" if frame_note in {
            "isotp_first_frame", "isotp_consecutive_frame", "isotp_flow_control"
        } else "rejected", include_raw=include_raw, operation=frame_note)
    status, values = _decode_obd_payload(payload, include_sensitive)
    return _lane_observation(record, status=status, include_raw=include_raw,
                             isotp_payload_sha256=_sha256(payload), **values)


def _read_text(path: Path) -> tuple[str, int, str]:
    if not path.is_file():
        raise ValueError(f"capture is not a regular file: {path}")
    size = path.stat().st_size
    if size > MAX_INPUT_BYTES:
        raise ValueError(f"capture exceeds the {MAX_INPUT_BYTES // (1024 * 1024)} MiB limit")
    raw = path.read_bytes()
    if len(raw) > MAX_INPUT_BYTES:
        raise ValueError(f"capture exceeds the {MAX_INPUT_BYTES // (1024 * 1024)} MiB limit")
    if b"\x00" in raw:
        raise ValueError("capture must be a text file, not a binary payload")
    return raw.decode("utf-8", "replace"), len(raw), _sha256(raw)


def analyze_text(
    text: str,
    *,
    lane: str,
    source_ref: str,
    input_sha256: str | None = None,
    input_bytes: int | None = None,
    include_raw: bool = False,
    include_sensitive: bool = False,
    target_note: str = "",
) -> dict[str, Any]:
    """Analyze bounded capture text for one explicitly selected source lane."""
    if lane not in LANES:
        raise ValueError(f"unknown source lane: {lane}")
    if not source_ref or not source_ref.strip():
        raise ValueError("source_ref is required; provenance cannot be inferred from a model name")
    encoded_text = text.encode("utf-8", "replace")
    if len(encoded_text) > MAX_INPUT_BYTES:
        raise ValueError(f"capture exceeds the {MAX_INPUT_BYTES // (1024 * 1024)} MiB limit")
    lines = text.splitlines()
    if len(lines) > MAX_LINES:
        raise ValueError(f"capture exceeds the {MAX_LINES} line limit")
    definition = LANES[lane]
    observations: list[dict[str, Any]] = []
    states: dict[tuple[str, int], IsoTpState] = {}
    parsed_count = 0
    unparsed_count = 0
    counts = {"observed": 0, "ignored": 0, "rejected": 0, "blocked": 0}
    for line_number, line in enumerate(lines, 1):
        if len(line.encode("utf-8", "replace")) > MAX_LINE_BYTES:
            raise ValueError(f"line {line_number} exceeds the {MAX_LINE_BYTES} byte limit")
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        record = parse_capture_line(line, line_number, lane)
        if record is None:
            unparsed_count += 1
            continue
        parsed_count += 1
        if definition["kind"] == "kline":
            observation = _decode_kline(record, lane, include_raw)
        elif definition["kind"] == "synthetic":
            observation = _decode_synthetic(record, lane, include_raw)
        else:
            observation = _decode_can_record(record, lane, states, include_raw, include_sensitive)
        status = observation["status"]
        counts[status] = counts.get(status, 0) + 1
        if len(observations) < MAX_OBSERVATIONS:
            observations.append(observation)

    public_lane = {
        "model_claim": definition["model_claim"],
        "transport": definition["transport"],
        "source_protocol": definition["source_protocol"],
    }
    for key in (
        "baud", "bitrate", "ecu_address", "tester_address", "tx_id", "rx_id", "tx_ids",
        "broadcast_ids", "source_url", "source_commit", "confidence", "evidence_level",
    ):
        if key in definition:
            value = definition[key]
            public_lane[key] = list(value) if isinstance(value, tuple) else value

    report: dict[str, Any] = {
        "schema": "kawasaki-offline-capture/v1",
        "authority": "offline-capture-analysis",
        "research_only": True,
        "lane": lane,
        "lane_definition": public_lane,
        "provenance": {
            "source_ref": source_ref.strip(),
            "input_sha256": input_sha256 or _sha256(encoded_text),
            "input_bytes": input_bytes if input_bytes is not None else len(encoded_text),
            "target_note": target_note,
        },
        "capabilities": {
            "opens_transport": False,
            "transmits": False,
            "security_access": False,
            "ecu_identity_authenticated": False,
            "memory_read": False,
            "calibration_edit": False,
            "ecu_write": False,
            "recovery": False,
        },
        "counts": {
            "lines": len(lines),
            "parsed_records": parsed_count,
            "unparsed_lines": unparsed_count,
            "observations_retained": len(observations),
            **counts,
        },
        "observations": observations,
        "limitations": [
            "The selected lane is source-scoped; it is not a Kawasaki-wide profile.",
            "The synthetic-kds-lab, synthetic-ninja650-obd, synthetic-z650-can, synthetic-zx6r-can, "
            "synthetic-ninja7-kwp, synthetic-z1000sx-kline, synthetic-concours14-can, "
            "synthetic-w230-kline, synthetic-er6n-kline, and synthetic-versys-kline "
            "lanes are invented REA test fixtures; they are not Kawasaki evidence and have no vehicle fitment.",
            "Model, year, market, ECU hardware/software, and capture provenance are not authenticated by a frame or VIN-like response.",
            "K-Line sums and ISO-TP framing are transport observations, not calibration checksums or write authorization.",
            "Identity, DTC, and engineering-unit fields are source-reported candidates; raw and sensitive values are omitted unless explicitly requested.",
            "No request is generated or replayed, including state-changing services, SecurityAccess, routine control, or programming services.",
        ],
    }
    if len(observations) < parsed_count:
        report["limitations"].append(f"Observation output is bounded at {MAX_OBSERVATIONS} records.")
    return report


def analyze_file(
    path: str | Path,
    *,
    lane: str,
    source_ref: str,
    include_raw: bool = False,
    include_sensitive: bool = False,
    target_note: str = "",
) -> dict[str, Any]:
    requested = Path(path).expanduser().resolve(strict=True)
    text, size, digest = _read_text(requested)
    report = analyze_text(
        text,
        lane=lane,
        source_ref=source_ref,
        input_sha256=digest,
        input_bytes=size,
        include_raw=include_raw,
        include_sensitive=include_sensitive,
        target_note=target_note,
    )
    report["provenance"]["input_path"] = str(requested)
    return report


def _human_report(report: dict[str, Any]) -> str:
    provenance = report["provenance"]
    counts = report["counts"]
    return "\n".join(
        [
            f"lane: {report['lane']} ({report['lane_definition']['model_claim']})",
            f"source: {provenance['source_ref']}",
            f"input sha256: {provenance['input_sha256']}",
            f"records: {counts['parsed_records']} parsed, {counts['unparsed_lines']} unparsed; "
            f"observed={counts['observed']} blocked={counts['blocked']} rejected={counts['rejected']} ignored={counts['ignored']}",
            "status: offline/source-scoped only; no transport, ECU write, security, or recovery capability",
        ]
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Analyze one explicitly selected Kawasaki capture lane without opening hardware."
    )
    parser.add_argument("capture", help="saved text capture; it is read but never modified")
    parser.add_argument("--lane", choices=tuple(LANES), required=True,
                        help="exact source/model/transport lane; no generic Kawasaki lane exists")
    parser.add_argument("--source-ref", required=True,
                        help="URL, pinned receipt, or other provenance reference for this capture")
    parser.add_argument("--target-note", default="",
                        help="optional private target note; it is copied to JSON and may contain sensitive text")
    parser.add_argument("--include-raw", action="store_true",
                        help="include raw frame bytes in JSON output")
    parser.add_argument("--include-sensitive", action="store_true",
                        help="include printable identity-like payload values; use only for private output")
    parser.add_argument("--json", action="store_true", help="emit the full JSON report")
    parser.add_argument("--output", type=Path, help="write a new JSON report; refuses to overwrite")
    args = parser.parse_args(argv)

    try:
        report = analyze_file(
            args.capture,
            lane=args.lane,
            source_ref=args.source_ref,
            include_raw=args.include_raw,
            include_sensitive=args.include_sensitive,
            target_note=args.target_note,
        )
        if args.output is not None:
            if args.output.exists():
                raise ValueError(f"refusing to overwrite existing output: {args.output}")
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        if args.json or args.output is None:
            json.dump(report, sys.stdout, indent=2, sort_keys=True)
            sys.stdout.write("\n")
        else:
            print(_human_report(report))
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
