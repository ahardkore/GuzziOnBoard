#!/usr/bin/env python3
"""Analyze passive Harley J1850 text logs without opening a transport.

This is a bounded, research-only log analyzer. It accepts text logs containing
J-prefixed hexadecimal frames, colon-delimited hexadecimal frame fields such as
TSM32 RTT logs, lines containing only hexadecimal byte pairs, and legacy
HarleyDroid CSV records. Plain and gzip-compressed text are supported within
separate input and decompression budgets. It verifies J1850 CRC-8 values and
reports observations for known public frame patterns.

It never opens a serial/J1850 device, transmits a frame, derives a security key,
changes an input log, edits an image, or writes an ECU. Identity response
payloads are represented by length and SHA-256 by default; raw identity bytes
require an explicit opt-in because they may contain VINs or other identifiers.
"""

from __future__ import annotations

import argparse
from collections import Counter
import csv
from contextlib import contextmanager
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any, BinaryIO, Iterator

MAX_INPUT_BYTES = 16 * 1024 * 1024
MAX_DECOMPRESSED_BYTES = 64 * 1024 * 1024
MAX_LINE_BYTES = 64 * 1024
MAX_FRAMES = 20_000
MAX_FRAME_BYTES = 12
# The older Harley network evidence reviewed here uses 3-byte headers, so a
# complete frame has at least header + one data byte + CRC.
MIN_FRAME_BYTES = 4

# A logger line from HarleyJ1850GPS uses a leading J followed by bytes without
# separators. TSM32-style logs put the byte sequence after the final colon.
J_PREFIX_RE = re.compile(r"(?<![A-Za-z0-9])J(?P<hex>[0-9A-Fa-f]+)")
BYTE_TOKEN_RE = re.compile(r"(?<![0-9A-Fa-f])([0-9A-Fa-f]{2})(?![0-9A-Fa-f])")
RPM_ANNOTATION_RE = re.compile(r"\bRPM=(?P<value>\d+(?:\.\d+)?)\b")
SPEED_ANNOTATION_RE = re.compile(r"\bSpeed=(?P<value>\d+(?:\.\d+)?)\s*km/h\b")
ODO_ANNOTATION_RE = re.compile(r"\bOdo=(?P<value>\d+)\s*ticks\b")
MIL_ANNOTATION_RE = re.compile(r"\bMIL=(?P<value>ON|off)\b", re.IGNORECASE)
SIL_ANNOTATION_RE = re.compile(r"\bSIL=(?P<value>ON|off)\b", re.IGNORECASE)
DTC_REPLY_ANNOTATION_RE = re.compile(r"\bDTC reply src=0x(?P<source>[0-9A-Fa-f]{2})\b")
DTC_RESPONSE_ANNOTATION_RE = re.compile(
    r"\bDTC response from 0x(?P<source>[0-9A-Fa-f]{2})\s+"
    r"\[(?P<status>[^\]]+)\]\s+\((?P<count>\d+) code"
)
DTC_CODE_ANNOTATION_RE = re.compile(r"(?:^|>)\s*(?P<code>[PCBU]\d{4})\s*$")
HARLEYDROID_TIMESTAMP_RE = re.compile(r"\d{14,17}")
HARLEYDROID_EVENT_TYPES = {
    "VIN",
    "EPN",
    "ECI",
    "ESL",
    "DTC",
    "DTH",
    "RPM",
    "SPD",
    "ETP",
    "ODO",
    "FUL",
    "FGE",
    "CHK",
    "NTR",
    "CLU",
    "GER",
    "TRN",
    "CRC",
    "UNK",
}
HARLEYDROID_NUMERIC_EVENTS = {
    "RPM": "annotated_harleydroid_rpm",
    "SPD": "annotated_harleydroid_speed",
    "ETP": "annotated_harleydroid_engine_temp",
    "ODO": "annotated_harleydroid_odometer",
    "FUL": "annotated_harleydroid_fuel",
    "GER": "annotated_harleydroid_gear",
}
HARLEYDROID_IDENTITY_FIELDS = {
    "VIN": "VIN",
    "EPN": "ECM_part_number",
    "ECI": "ECM_calibration_id",
}
HARLEYDROID_DTC_RE = re.compile(r"\b[PCBU]\d{4}\b", re.IGNORECASE)

DESTINATION_LABELS = {
    0x10: "ECM_or_gauge",
    0x1B: "RPM",
    0x29: "speedometer",
    0x3B: "gear_and_clutch",
    0x49: "engine_temperature",
    0x69: "odometer",
    0x83: "fuel",
    0x88: "malfunction_indicator",
    0x89: "security_indicator",
    0x93: "security",
    0xDA: "turn_signals",
    0xF1: "scanner_response",
    0xFE: "network_control",
    0xFF: "engine_status",
}

SOURCE_LABELS = {
    0x10: "ECM",
    0x40: "TSM_or_TSSM",
    0x61: "instrument_cluster",
    0x62: "HUD",
    0xF1: "scanner",
}

DIAGNOSTIC_TARGET_LABELS = {
    0x10: "ECM",
    0x40: "TSM_or_TSSM",
    0x60: "instrument_cluster_or_IPC",
}

IDENTITY_FIELDS = {
    0x01: "ECM_part_number_segment_1",
    0x02: "ECM_part_number_segment_2",
    0x03: "ECM_calibration_id_segment_1",
    0x04: "ECM_calibration_id_segment_2",
    0x0B: "ECM_software_level",
    0x0F: "VIN_segment_1",
    0x10: "VIN_segment_2",
    0x11: "VIN_segment_3",
}


def crc1850(data: bytes) -> int:
    """Return the J1850 CRC byte used by the reviewed Harley sources."""
    register = 0xFF
    for value in data:
        shifted = value
        for _ in range(8):
            polynomial = 0x1D if (register ^ shifted) & 0x80 else 0
            register = ((register << 1) & 0xFF) ^ polynomial
            shifted = (shifted << 1) & 0xFF
    return (~register) & 0xFF


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                return digest.hexdigest()
            digest.update(chunk)


def _frame_with_crc(header: int, destination: int, source: int, payload: bytes) -> bytes:
    body = bytes((header, destination, source)) + payload
    return body + bytes((crc1850(body),))


def _extract_frame(line: str) -> tuple[bytes, str] | None:
    """Extract one bounded frame candidate from a supported log-line format."""
    prefixed = J_PREFIX_RE.search(line)
    if prefixed:
        compact = prefixed.group("hex")
        if len(compact) % 2 == 0 and MIN_FRAME_BYTES * 2 <= len(compact) <= MAX_FRAME_BYTES * 2:
            return bytes.fromhex(compact), "J-prefix"
        # A prose mention such as "J1850" is not a frame; continue so a
        # colon-delimited frame later on the same line can still be examined.

    if ":" in line:
        candidate = line.rsplit(":", 1)[1]
        tokens = BYTE_TOKEN_RE.findall(candidate)
        if MIN_FRAME_BYTES <= len(tokens) <= MAX_FRAME_BYTES:
            return bytes.fromhex("".join(tokens)), "colon-hex"
        return None

    stripped = line.strip()
    if re.fullmatch(rf"[0-9A-Fa-f]{{{MIN_FRAME_BYTES * 2},{MAX_FRAME_BYTES * 2}}}", stripped):
        return bytes.fromhex(stripped), "plain-hex"
    tokens = BYTE_TOKEN_RE.findall(stripped)
    # Only accept an unadorned hex line when every non-separator character is a
    # byte token. This prevents timestamps and prose from becoming frames.
    compact = re.sub(r"[\s,]+", "", stripped)
    if (
        MIN_FRAME_BYTES <= len(tokens) <= MAX_FRAME_BYTES
        and compact.lower() == "".join(tokens).lower()
    ):
        return bytes.fromhex("".join(tokens)), "plain-hex"
    return None

def _extract_harleydroid_csv_annotations(
    line: str,
    *,
    include_sensitive: bool,
) -> list[dict[str, Any]]:
    """Extract source-reported fields from a legacy HarleyDroid CSV line."""
    try:
        fields = next(csv.reader([line]))
    except (csv.Error, StopIteration):
        return []
    if len(fields) < 3 or not HARLEYDROID_TIMESTAMP_RE.fullmatch(fields[0].strip()):
        return []
    event = fields[1].strip().upper()
    if event not in HARLEYDROID_EVENT_TYPES:
        return []

    value = fields[2].strip()
    annotations: list[dict[str, Any]] = []
    identity_field = HARLEYDROID_IDENTITY_FIELDS.get(event)
    if identity_field is not None:
        identity: dict[str, Any] = {
            "kind": "annotated_identity_field",
            "field": identity_field,
            "source_format": "harleydroid-csv",
            "length": len(value),
            "sha256": hashlib.sha256(value.encode("utf-8")).hexdigest(),
        }
        if include_sensitive:
            identity["value_ascii"] = value
        annotations.append(identity)

    numeric_kind = HARLEYDROID_NUMERIC_EVENTS.get(event)
    if numeric_kind is not None:
        try:
            numeric_value = float(value)
        except ValueError:
            numeric_value = None
        if numeric_value is not None:
            annotations.append({"kind": numeric_kind, "value": numeric_value})

    if event in {"DTC", "DTH"}:
        codes = [code.upper() for code in HARLEYDROID_DTC_RE.findall(",".join(fields[2:]))]
        annotations.append(
            {
                "kind": "annotated_harleydroid_dtc",
                "category": "current" if event == "DTC" else "historic",
                "code_count": len(codes),
            }
        )
        annotations.extend({"kind": "annotated_dtc_code", "code": code} for code in codes)

    return annotations


def _extract_annotations(
    line: str,
    *,
    include_sensitive: bool,
) -> list[dict[str, Any]]:
    """Extract already-decoded labels from human-readable capture logs.

    These are deliberately kept separate from raw-frame observations: the
    analyzer cannot independently verify a value that a logger printed without
    the original frame bytes. Legacy HarleyDroid CSV identity values are
    hashed by default and only exposed with the explicit sensitive opt-in.
    """
    annotations = _extract_harleydroid_csv_annotations(
        line,
        include_sensitive=include_sensitive,
    )
    numeric_patterns = (
        ("annotated_rpm", RPM_ANNOTATION_RE),
        ("annotated_speed_kph", SPEED_ANNOTATION_RE),
        ("annotated_odometer_ticks", ODO_ANNOTATION_RE),
    )
    for kind, pattern in numeric_patterns:
        match = pattern.search(line)
        if match:
            annotations.append({"kind": kind, "value": float(match.group("value"))})
    for kind, pattern in (
        ("annotated_mil", MIL_ANNOTATION_RE),
        ("annotated_sil", SIL_ANNOTATION_RE),
    ):
        match = pattern.search(line)
        if match:
            annotations.append({"kind": kind, "value": match.group("value").lower()})
    reply = DTC_REPLY_ANNOTATION_RE.search(line)
    if reply:
        annotations.append(
            {"kind": "annotated_dtc_reply", "source": _hex(int(reply.group("source"), 16))}
        )
    response = DTC_RESPONSE_ANNOTATION_RE.search(line)
    if response:
        annotations.append(
            {
                "kind": "annotated_dtc_response",
                "source": _hex(int(response.group("source"), 16)),
                "status": response.group("status"),
                "count": int(response.group("count")),
            }
        )
    code = DTC_CODE_ANNOTATION_RE.search(line)
    if code:
        annotations.append({"kind": "annotated_dtc_code", "code": code.group("code")})
    return annotations


def _hex(value: int | None) -> str | None:
    return f"0x{value:02X}" if value is not None else None


def _crc_observation(frame: bytes) -> tuple[str, int | None]:
    if len(frame) < MIN_FRAME_BYTES:
        return "too_short", None
    if len(frame) > MAX_FRAME_BYTES:
        return "too_long", None
    expected = crc1850(frame[:-1])
    return ("valid" if expected == frame[-1] else "invalid"), expected


def _decode_dtc(high: int, low: int) -> str:
    prefix = ("P", "C", "B", "U")[(high >> 6) & 0x03]
    return f"{prefix}{(high & 0x30) >> 4}{high & 0x0F}{low >> 4}{low & 0x0F}"


def _identity_observation(
    selector: int,
    value: bytes,
    *,
    include_sensitive: bool,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "field": IDENTITY_FIELDS.get(selector, "unknown_identity_selector"),
        "selector": _hex(selector),
        "length": len(value),
        "sha256": hashlib.sha256(value).hexdigest(),
    }
    if include_sensitive:
        result["value_hex"] = value.hex().upper()
        result["value_ascii"] = value.decode("ascii", "replace")
    return result


def _decode_known(
    frame: bytes,
    *,
    crc_status: str,
    include_sensitive: bool,
) -> dict[str, Any]:
    """Decode only bounded public frame patterns after a valid CRC."""
    if len(frame) < 2:
        return {}

    header = frame[0]
    one_byte_header = bool(header & 0x10)
    header_size = 1 if one_byte_header else 3
    result: dict[str, Any] = {
        "header_size": header_size,
        "priority": header >> 5,
        "destination": _hex(frame[1]),
        "destination_label": DESTINATION_LABELS.get(frame[1], "unknown"),
    }
    if one_byte_header or len(frame) < header_size + 1:
        result["structure"] = "one_byte_header_or_truncated"
        return result

    result["source"] = _hex(frame[2])
    result["source_label"] = SOURCE_LABELS.get(frame[2], "unknown")
    payload = frame[header_size:-1]
    if crc_status != "valid":
        result["semantic_decode"] = "suppressed_until_crc_valid"
        return result

    destination = frame[1]
    if (
        destination in DIAGNOSTIC_TARGET_LABELS
        and len(payload) >= 2
        and payload[0] == 0x3C
    ):
        result.update(
            {
                "kind": "diagnostic_identity_request",
                "service": "0x3C",
                "selector": _hex(payload[1]),
                "target_label": DIAGNOSTIC_TARGET_LABELS[destination],
                "mutates_target": False,
                "disposition": "diagnostic_observation_only",
            }
        )
    elif (
        destination in DIAGNOSTIC_TARGET_LABELS
        and len(payload) >= 2
        and payload[0] == 0x19
        and payload[1] == 0x52
    ):
        result.update(
            {
                "kind": "diagnostic_dtc_request",
                "service": "0x19",
                "subfunction": "0x52",
                "status_mask": _hex(payload[2]) if len(payload) >= 3 else None,
                "target_label": DIAGNOSTIC_TARGET_LABELS[destination],
                "mutates_target": False,
                "disposition": "diagnostic_observation_only",
            }
        )
    elif destination in DIAGNOSTIC_TARGET_LABELS and payload and payload[0] == 0x14:
        result.update(
            {
                "kind": "diagnostic_clear_dtc_request",
                "service": "0x14",
                "target_label": DIAGNOSTIC_TARGET_LABELS[destination],
                "mutates_target": True,
                "safe_to_send": False,
                "disposition": "excluded_mutating_diagnostic_action",
            }
        )
    elif destination == 0xF1 and payload and payload[0] == 0x54:
        result.update(
            {
                "kind": "diagnostic_clear_dtc_response",
                "service": "0x54",
                "mutates_target": False,
                "disposition": "diagnostic_observation_only",
            }
        )
    elif destination == 0x1B and len(payload) >= 3 and payload[0] == 0x02:
        raw = (payload[1] << 8) | payload[2]
        result.update({"kind": "rpm", "raw": raw, "rpm": raw / 4})
    elif destination == 0x29 and len(payload) >= 3 and payload[0] == 0x02:
        raw = (payload[1] << 8) | payload[2]
        result.update({"kind": "speed", "raw": raw, "kph": raw / 128})
    elif destination == 0x3B and payload and payload[0] == 0x03 and len(payload) >= 2:
        flags = payload[1]
        gear_map = {1: 1, 3: 2, 7: 3, 15: 4, 31: 5, 63: 6}
        result.update(
            {
                "kind": "current_gear",
                "gear_flags": _hex(flags),
                "gear": gear_map.get(flags),
            }
        )
    elif destination == 0x3B and payload:
        flags = payload[0]
        result.update(
            {
                "kind": "neutral_clutch_flags",
                "flags": _hex(flags),
                "neutral": bool(flags & 0x20),
                "clutch_engaged": bool(flags & 0x80),
            }
        )
    elif destination == 0x49 and len(payload) >= 2 and payload[0] == 0x10:
        result.update({"kind": "engine_temperature", "engine_temp_f": payload[1]})
    elif destination == 0x69 and len(payload) >= 3 and payload[0] in (0x06, 0x86):
        result.update(
            {
                "kind": "odometer",
                "ticks": (payload[1] << 8) | payload[2],
                "wraparound": bool(payload[0] & 0x80),
            }
        )
    elif destination == 0x83 and len(payload) >= 3 and payload[0] in (0x0A, 0x8A):
        result.update(
            {
                "kind": "fuel_consumption",
                "ticks": (payload[1] << 8) | payload[2],
                "wraparound": bool(payload[0] & 0x80),
            }
        )
    elif destination == 0x83 and len(payload) >= 2 and payload[0] == 0x12:
        result.update({"kind": "fuel_gauge", "level": payload[1] & 0x0F})
    elif destination == 0x88 and payload:
        result.update({"kind": "malfunction_indicator", "on": bool(payload[0] & 0x80)})
    elif destination == 0xDA and len(payload) >= 2 and payload[0] == 0x39:
        turn_state = payload[1] & 0x03
        result.update(
            {
                "kind": "turn_signals",
                "state": {0: "off", 1: "left", 2: "right", 3: "both"}.get(
                    turn_state, "unknown"
                ),
            }
        )
    elif destination == 0x93 and payload and payload[0] == 0x2A:
        result.update({"kind": "security_poll"})
    elif destination == 0xF1 and payload and payload[0] == 0x7C and len(payload) >= 2:
        selector = payload[1]
        result.update(
            {
                "kind": "identity_response",
                "identity": _identity_observation(
                    selector, payload[2:], include_sensitive=include_sensitive
                ),
            }
        )
    elif destination == 0xF1 and payload and payload[0] == 0x59:
        dtc_bytes = payload[1:]
        codes = [
            _decode_dtc(dtc_bytes[index], dtc_bytes[index + 1])
            for index in range(0, len(dtc_bytes) - 1, 2)
        ]
        result.update(
            {
                "kind": "dtc_response",
                "dtc_codes": codes,
                "trailing_status_byte": (
                    _hex(dtc_bytes[-1]) if len(dtc_bytes) % 2 else None
                ),
            }
        )
    else:
        result["kind"] = "unknown_valid_frame"
    return result


def _frame_observation(
    frame: bytes,
    line_number: int,
    source_format: str,
    *,
    include_bytes: bool,
    include_sensitive: bool,
) -> dict[str, Any]:
    crc_status, expected_crc = _crc_observation(frame)
    observation: dict[str, Any] = {
        "line": line_number,
        "format": source_format,
        "byte_count": len(frame),
        "crc_status": crc_status,
        "expected_crc": _hex(expected_crc),
        "observed_crc": _hex(frame[-1]) if frame else None,
    }
    if include_bytes:
        observation["bytes"] = frame.hex(" ").upper()
    observation["decoded"] = _decode_known(
        frame, crc_status=crc_status, include_sensitive=include_sensitive
    )
    return observation

@contextmanager
def _open_log_stream(path: Path) -> Iterator[tuple[BinaryIO, str]]:
    """Open plain or gzip-compressed text while retaining the original file."""
    with path.open("rb") as raw_stream:
        magic = raw_stream.read(2)
        raw_stream.seek(0)
        if magic == b"\x1f\x8b":
            with gzip.GzipFile(fileobj=raw_stream, mode="rb") as decoded_stream:
                yield decoded_stream, "gzip"
        else:
            yield raw_stream, "text"


def _read_log_lines(
    stream: BinaryIO,
    *,
    max_expanded_bytes: int | None = None,
):
    """Yield bounded ``(line_number, text, was_truncated)`` records."""
    if max_expanded_bytes is None:
        max_expanded_bytes = MAX_DECOMPRESSED_BYTES
    line_number = 0
    expanded_bytes = 0
    while True:
        first_chunk = stream.readline(MAX_LINE_BYTES + 1)
        if not first_chunk:
            return
        expanded_bytes += len(first_chunk)
        if expanded_bytes > max_expanded_bytes:
            raise ValueError(
                f"decompressed log exceeds the {max_expanded_bytes // (1024 * 1024)} MiB research limit"
            )
        line_number += 1
        truncated = len(first_chunk) > MAX_LINE_BYTES and not first_chunk.endswith(b"\n")
        if truncated:
            remainder = first_chunk
            while remainder and not remainder.endswith(b"\n"):
                remainder = stream.readline(MAX_LINE_BYTES + 1)
                expanded_bytes += len(remainder)
                if expanded_bytes > max_expanded_bytes:
                    raise ValueError(
                        f"decompressed log exceeds the {max_expanded_bytes // (1024 * 1024)} MiB research limit"
                    )
        yield (
            line_number,
            first_chunk[:MAX_LINE_BYTES].decode("utf-8", "replace"),
            truncated,
        )


def analyze_file(
    path: str | Path,
    *,
    include_frames: bool = False,
    include_sensitive: bool = False,
    max_frames: int = MAX_FRAMES,
) -> dict[str, Any]:
    """Analyze one local text log without writing to it or opening a transport."""
    if not 1 <= max_frames <= MAX_FRAMES:
        raise ValueError(f"max_frames must be between 1 and {MAX_FRAMES}")

    requested = Path(path)
    resolved = requested.expanduser().resolve(strict=True)
    if not resolved.is_file():
        raise ValueError(f"not a regular file: {resolved}")
    before = resolved.stat()
    if before.st_size > MAX_INPUT_BYTES:
        raise ValueError(
            f"input exceeds the {MAX_INPUT_BYTES // (1024 * 1024)} MiB research limit: {resolved}"
        )

    line_count = 0
    truncated_line_count = 0
    candidate_line_count = 0
    frame_count = 0
    stored_frame_count = 0
    stored_frames: list[dict[str, Any]] = []
    crc_counts: Counter[str] = Counter()
    destination_counts: Counter[str] = Counter()
    source_counts: Counter[str] = Counter()
    kind_counts: Counter[str] = Counter()
    dtc_counts: Counter[str] = Counter()
    mutating_observed_frame_count = 0
    annotation_counts: Counter[str] = Counter()
    annotation_value_ranges: dict[str, dict[str, float]] = {}
    annotated_dtc_counts: Counter[str] = Counter()
    identity_counts: dict[tuple[str, str, str], dict[str, Any]] = {}
    annotated_identity_counts: dict[tuple[str, str, str], dict[str, Any]] = {}

    with _open_log_stream(resolved) as (stream, input_encoding):
        for line_number, line, was_truncated in _read_log_lines(stream):
            line_count = line_number
            truncated_line_count += int(was_truncated)
            for annotation in _extract_annotations(
                line,
                include_sensitive=include_sensitive,
            ):
                annotation_kind = str(annotation["kind"])
                annotation_counts[annotation_kind] += 1
                if "value" in annotation and isinstance(annotation["value"], (int, float)):
                    value = float(annotation["value"])
                    value_range = annotation_value_ranges.setdefault(
                        annotation_kind, {"min": value, "max": value}
                    )
                    value_range["min"] = min(value_range["min"], value)
                    value_range["max"] = max(value_range["max"], value)
                if annotation_kind == "annotated_dtc_code":
                    annotated_dtc_counts[str(annotation["code"])] += 1
                if annotation_kind == "annotated_identity_field":
                    key = (
                        str(annotation.get("field")),
                        str(annotation.get("source_format")),
                        str(annotation.get("sha256")),
                    )
                    entry = annotated_identity_counts.setdefault(
                        key,
                        {
                            "field": annotation.get("field"),
                            "source_format": annotation.get("source_format"),
                            "length": annotation.get("length"),
                            "sha256": annotation.get("sha256"),
                            "occurrences": 0,
                            "first_line": line_number,
                        },
                    )
                    entry["occurrences"] += 1
                    if include_sensitive and "value_ascii" in annotation:
                        entry["value_ascii"] = annotation["value_ascii"]
            extracted = _extract_frame(line)
            if extracted is None:
                continue
            candidate_line_count += 1
            frame, source_format = extracted
            frame_count += 1
            observation = _frame_observation(
                frame,
                line_number,
                source_format,
                include_bytes=include_frames,
                include_sensitive=include_sensitive,
            )
            crc_status = str(observation["crc_status"])
            crc_counts[crc_status] += 1
            decoded = observation["decoded"]
            destination = decoded.get("destination")
            source = decoded.get("source")
            if destination:
                destination_counts[str(destination)] += 1
            if source:
                source_counts[str(source)] += 1
            kind = decoded.get("kind")
            if kind:
                kind_counts[str(kind)] += 1
            if decoded.get("mutates_target") is True:
                mutating_observed_frame_count += 1
            for code in decoded.get("dtc_codes", []):
                dtc_counts[str(code)] += 1
            identity = decoded.get("identity")
            if isinstance(identity, dict):
                key = (
                    str(identity.get("field")),
                    str(identity.get("selector")),
                    str(identity.get("sha256")),
                )
                entry = identity_counts.setdefault(
                    key,
                    {
                        "field": identity.get("field"),
                        "selector": identity.get("selector"),
                        "length": identity.get("length"),
                        "sha256": identity.get("sha256"),
                        "occurrences": 0,
                        "first_line": line_number,
                    },
                )
                entry["occurrences"] += 1
                if include_sensitive:
                    for sensitive_key in ("value_hex", "value_ascii"):
                        if sensitive_key in identity:
                            entry[sensitive_key] = identity[sensitive_key]
            if include_frames and stored_frame_count < max_frames:
                stored_frames.append(observation)
                stored_frame_count += 1

    digest = _sha256_file(resolved)
    after = resolved.stat()
    if (before.st_size, before.st_mtime_ns, before.st_ino) != (
        after.st_size,
        after.st_mtime_ns,
        after.st_ino,
    ):
        raise ValueError(f"input changed during analysis: {resolved}")

    report: dict[str, Any] = {
        "kind": "harley-j1850-passive-log-analysis",
        "research_only": True,
        "input_path": str(resolved),
        "size": before.st_size,
        "sha256": digest,
        "input_encoding": input_encoding,
        "line_count": line_count,
        "truncated_line_count": truncated_line_count,
        "candidate_line_count": candidate_line_count,
        "frame_count": frame_count,
        "crc_counts": dict(sorted(crc_counts.items())),
        "destination_counts": dict(sorted(destination_counts.items())),
        "source_counts": dict(sorted(source_counts.items())),
        "known_kind_counts": dict(sorted(kind_counts.items())),
        "dtc_code_counts": dict(sorted(dtc_counts.items())),
        "mutating_observed_frame_count": mutating_observed_frame_count,
        "human_annotation_counts": dict(sorted(annotation_counts.items())),
        "human_annotation_value_ranges": dict(sorted(annotation_value_ranges.items())),
        "human_annotation_dtc_counts": dict(sorted(annotated_dtc_counts.items())),
        "identity_observations": sorted(
            identity_counts.values(), key=lambda item: (item["first_line"], item["field"])
        ),
        "human_annotation_identity_observations": sorted(
            annotated_identity_counts.values(),
            key=lambda item: (item["first_line"], item["field"]),
        ),
        "unknowns": [
            "A valid J1850 CRC authenticates frame integrity only; it does not establish ECU identity or calibration meaning.",
            "Frame patterns are public diagnostic/telemetry observations, not a calibration read or write protocol.",
            "A recognized DTC-clear request is reported as an observed mutating frame, never transmitted or replayed.",
            "Human-readable RPM, speed, lamp, DTC, and legacy HarleyDroid CSV annotations are logger claims and cannot be independently checked without raw bytes.",
            "Identity values are hashed by default and may be incomplete across segmented responses or logger fields.",
            "Gzip input is decompressed only within a bounded analysis budget; the compressed input remains unchanged.",
            "No transport, security access, checksum repair, ECU mutation, or flash operation is performed.",
        ],
    }
    if include_frames:
        report["frames"] = stored_frames
        report["stored_frame_count"] = stored_frame_count
        report["frames_truncated"] = frame_count > stored_frame_count
    return report


def _human_report(report: dict[str, Any]) -> str:
    lines = [
        str(report["input_path"]),
        f"  size: {report['size']} bytes",
        f"  sha256: {report['sha256']}",
        f"  input encoding: {report['input_encoding']}",
        f"  lines: {report['line_count']} (truncated: {report['truncated_line_count']})",
        f"  parsed frames: {report['frame_count']} from {report['candidate_line_count']} candidate lines",
        f"  CRC: {report['crc_counts'] or 'none'}",
        f"  destinations: {report['destination_counts'] or 'none'}",
        f"  known observations: {report['known_kind_counts'] or 'none'}",
        f"  DTC codes: {report['dtc_code_counts'] or 'none'}",
        f"  observed mutating diagnostic frames: {report['mutating_observed_frame_count']} (not sent)",
        f"  human annotations: {report['human_annotation_counts'] or 'none'}",
        f"  identity observations: {len(report['identity_observations'])} hashed segments",
        f"  CSV identity annotations: {len(report['human_annotation_identity_observations'])} hashed fields",
        "  status: research-only; passive text analysis only; no transport or ECU mutation",
    ]
    if "frames" in report:
        lines.append(
            f"  stored frames: {report['stored_frame_count']}"
            + (" (bounded/truncated)" if report["frames_truncated"] else "")
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Analyze passive Harley J1850 text logs without opening a transport."
    )
    parser.add_argument("paths", nargs="+", help="local text log paths")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of a human report")
    parser.add_argument(
        "--include-frames",
        action="store_true",
        help="include bounded parsed frame records, including raw bytes",
    )
    parser.add_argument(
        "--show-sensitive",
        action="store_true",
        help="include identity response bytes and ASCII; may expose VINs or identifiers",
    )
    parser.add_argument(
        "--max-frames",
        type=int,
        default=MAX_FRAMES,
        help=f"maximum frame records retained per input (1-{MAX_FRAMES})",
    )
    args = parser.parse_args(argv)

    try:
        reports = [
            analyze_file(
                path,
                include_frames=args.include_frames,
                include_sensitive=args.show_sensitive,
                max_frames=args.max_frames,
            )
            for path in args.paths
        ]
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        json.dump(reports, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        print("\n\n".join(_human_report(report) for report in reports))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
