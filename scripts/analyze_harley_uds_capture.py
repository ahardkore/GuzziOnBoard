#!/usr/bin/env python3
"""Validate the structure of a saved Harley CAN/ISO-TP text capture.

This is a bounded, research-only analyzer for already-recorded text logs. It
parses lines shaped like ``timestamp CAN_ID DLC DATA`` and checks ISO-TP
message lengths, consecutive-frame sequence numbers, and reassembled UDS
service metadata. It reports hashes and lengths for transfer payloads rather
than retaining or printing their bytes.

It never opens CAN hardware, transmits a frame, derives a security key, calls
repository capture/flash code, edits an image, or writes an ECU. A structurally
complete UDS message is not evidence of ECU fitment, authorization, write
success, checksum/signature behavior, or recovery.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any, Iterable

MAX_INPUT_BYTES = 32 * 1024 * 1024
MAX_LINE_BYTES = 128 * 1024
MAX_FRAMES = 500_000
MAX_CAN_ID = 0x7FF
MAX_ERRORS = 256

LINE_RE = re.compile(
    r"^\s*(?P<timestamp>\d+)\s+0x(?P<can_id>[0-9A-Fa-f]+)\s+"
    r"(?P<dlc>\d+)\s+(?P<data>[0-9A-Fa-f]*)"
)

SERVICE_NAMES = {
    0x10: "DiagnosticSessionControl",
    0x11: "ECUReset",
    0x14: "ClearDiagnosticInformation",
    0x22: "ReadDataByIdentifier",
    0x27: "SecurityAccess",
    0x2E: "WriteDataByIdentifier",
    0x31: "RoutineControl",
    0x34: "RequestDownload",
    0x35: "RequestUpload",
    0x36: "TransferData",
    0x37: "RequestTransferExit",
    0x3E: "TesterPresent",
    0x50: "DiagnosticSessionControl positive",
    0x51: "ECUReset positive",
    0x54: "ClearDiagnosticInformation positive",
    0x62: "ReadDataByIdentifier positive",
    0x67: "SecurityAccess positive",
    0x6E: "WriteDataByIdentifier positive",
    0x71: "RoutineControl positive",
    0x74: "RequestDownload positive",
    0x75: "RequestUpload positive",
    0x76: "TransferData positive",
    0x77: "RequestTransferExit positive",
    0x7F: "NegativeResponse",
}

MUTATING_SERVICES = {
    0x11,
    0x14,
    0x2E,
    0x31,
    0x34,
    0x36,
    0x37,
}


@dataclass(frozen=True)
class Frame:
    line: int
    timestamp: int
    can_id: int
    data: bytes


@dataclass
class IsoTpMessage:
    can_id: int
    start_line: int
    end_line: int
    declared_length: int
    payload: bytes
    frame_count: int
    cf_count: int
    cf_sequence_valid: bool


@dataclass
class PendingMessage:
    can_id: int
    start_line: int
    declared_length: int
    payload: bytearray
    next_sequence: int
    frame_count: int
    cf_count: int
    cf_sequence_valid: bool


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                return digest.hexdigest()
            digest.update(chunk)


def _hex_service(service: int) -> str:
    return f"0x{service:02X}"


def _service_observation(service: int) -> dict[str, Any]:
    return {
        "service": _hex_service(service),
        "name": SERVICE_NAMES.get(service, "unknown_or_unclassified"),
    }


def _bounded_error(errors: list[dict[str, Any]], line: int, code: str) -> None:
    if len(errors) < MAX_ERRORS:
        errors.append({"line": line, "code": code})


def _parse_frame_line(line: str, line_number: int) -> tuple[Frame | None, str | None]:
    """Parse one captured CAN row without interpreting its annotation text."""
    if not line.strip() or line.lstrip().startswith("#"):
        return None, None
    match = LINE_RE.match(line)
    if match is None:
        return None, "unrecognized_line"

    try:
        timestamp = int(match.group("timestamp"))
        can_id = int(match.group("can_id"), 16)
        dlc = int(match.group("dlc"))
    except ValueError:
        return None, "invalid_numeric_field"

    data_hex = match.group("data")
    if can_id > MAX_CAN_ID:
        return None, "can_id_out_of_range"
    if dlc < 0 or dlc > 8:
        return None, "dlc_out_of_range"
    if len(data_hex) != dlc * 2:
        return None, "data_length_does_not_match_dlc"
    try:
        data = bytes.fromhex(data_hex)
    except ValueError:
        return None, "invalid_hex_data"
    return Frame(line_number, timestamp, can_id, data), None


def _reassemble(can_id: int, frames: Iterable[Frame]) -> tuple[list[IsoTpMessage], list[dict[str, Any]], int]:
    """Reassemble one CAN ID and validate ISO-TP PCI/CF structure.

    Flow-control frames are counted but not returned as application messages.
    A pending message is retained as an error at end of input rather than being
    padded or treated as complete.
    """
    messages: list[IsoTpMessage] = []
    errors: list[dict[str, Any]] = []
    pending: PendingMessage | None = None
    flow_control_count = 0

    for frame in frames:
        if not frame.data:
            _bounded_error(errors, frame.line, "empty_can_data")
            continue
        pci_type = frame.data[0] >> 4

        if pci_type == 0x3:
            flow_control_count += 1
            continue

        if pci_type == 0x0:
            length = frame.data[0] & 0x0F
            if length == 0 or length > 7 or len(frame.data) < length + 1:
                _bounded_error(errors, frame.line, "invalid_single_frame_length")
                continue
            if pending is not None:
                _bounded_error(errors, frame.line, "single_frame_interrupted_first_frame")
                pending = None
            messages.append(
                IsoTpMessage(
                    can_id=can_id,
                    start_line=frame.line,
                    end_line=frame.line,
                    declared_length=length,
                    payload=frame.data[1 : 1 + length],
                    frame_count=1,
                    cf_count=0,
                    cf_sequence_valid=True,
                )
            )
            continue

        if pci_type == 0x1:
            if len(frame.data) < 2:
                _bounded_error(errors, frame.line, "short_first_frame")
                continue
            length = ((frame.data[0] & 0x0F) << 8) | frame.data[1]
            if length <= 6 or len(frame.data) < 8:
                _bounded_error(errors, frame.line, "invalid_first_frame_length")
                continue
            if pending is not None:
                _bounded_error(errors, frame.line, "first_frame_interrupted_first_frame")
            pending = PendingMessage(
                can_id=can_id,
                start_line=frame.line,
                declared_length=length,
                payload=bytearray(frame.data[2:8]),
                next_sequence=1,
                frame_count=1,
                cf_count=0,
                cf_sequence_valid=True,
            )
            continue

        if pci_type == 0x2:
            if pending is None:
                _bounded_error(errors, frame.line, "orphan_consecutive_frame")
                continue
            sequence = frame.data[0] & 0x0F
            if sequence != pending.next_sequence:
                pending.cf_sequence_valid = False
                _bounded_error(errors, frame.line, "consecutive_frame_sequence_mismatch")
            pending.next_sequence = (pending.next_sequence + 1) & 0x0F
            pending.payload.extend(frame.data[1:8])
            pending.frame_count += 1
            pending.cf_count += 1
            if len(pending.payload) >= pending.declared_length:
                messages.append(
                    IsoTpMessage(
                        can_id=pending.can_id,
                        start_line=pending.start_line,
                        end_line=frame.line,
                        declared_length=pending.declared_length,
                        payload=bytes(pending.payload[: pending.declared_length]),
                        frame_count=pending.frame_count,
                        cf_count=pending.cf_count,
                        cf_sequence_valid=pending.cf_sequence_valid,
                    )
                )
                pending = None
            continue

        _bounded_error(errors, frame.line, "unsupported_pci_type")

    if pending is not None:
        _bounded_error(errors, pending.start_line, "unterminated_first_frame")

    return messages, errors, flow_control_count


def _parse_request_download(message: IsoTpMessage) -> dict[str, Any] | None:
    payload = message.payload
    if len(payload) < 3 or payload[0] != 0x34:
        return None
    address_length = (payload[2] >> 4) & 0x0F
    size_length = payload[2] & 0x0F
    if not 1 <= address_length <= 4 or not 1 <= size_length <= 4:
        return {
            "can_id": message.can_id,
            "line": message.start_line,
            "service": _hex_service(0x34),
            "format": f"0x{payload[2]:02X}",
            "address": None,
            "length": None,
            "format_valid": False,
        }
    start = 3
    address_end = start + address_length
    size_end = address_end + size_length
    if len(payload) < size_end:
        return {
            "can_id": message.can_id,
            "line": message.start_line,
            "service": _hex_service(0x34),
            "format": f"0x{payload[2]:02X}",
            "address": None,
            "length": None,
            "format_valid": False,
        }
    return {
        "can_id": message.can_id,
        "line": message.start_line,
        "service": _hex_service(0x34),
        "format": f"0x{payload[2]:02X}",
        "address": int.from_bytes(payload[start:address_end], "big"),
        "length": int.from_bytes(payload[address_end:size_end], "big"),
        "format_valid": True,
    }


def _transfer_groups(messages: list[IsoTpMessage]) -> list[dict[str, Any]]:
    transfers = [
        message
        for message in messages
        if len(message.payload) >= 2 and message.payload[0] == 0x36
    ]
    groups: list[list[IsoTpMessage]] = []
    for message in transfers:
        sequence = message.payload[1]
        if groups:
            previous = groups[-1][-1].payload[1]
            if sequence != ((previous + 1) & 0xFF):
                groups.append([])
        else:
            groups.append([])
        groups[-1].append(message)

    result = []
    for group in groups:
        data = b"".join(message.payload[2:] for message in group)
        sequences = [message.payload[1] for message in group]
        result.append(
            {
                "can_id": group[0].can_id,
                "message_count": len(group),
                "first_line": group[0].start_line,
                "last_line": group[-1].end_line,
                "sequence_first": sequences[0],
                "sequence_last": sequences[-1],
                "sequence_contiguous": all(
                    right == ((left + 1) & 0xFF)
                    for left, right in zip(sequences, sequences[1:])
                ),
                "data_bytes": len(data),
                "data_sha256": hashlib.sha256(data).hexdigest(),
                "block_data_lengths": sorted({len(message.payload) - 2 for message in group}),
                "all_messages_complete": all(
                    message.declared_length == len(message.payload) for message in group
                ),
                "all_consecutive_frame_sequences_valid": all(
                    message.cf_sequence_valid for message in group
                ),
            }
        )
    return result


def analyze_file(
    path: str | Path,
    *,
    can_ids: set[int] | None = None,
) -> dict[str, Any]:
    """Analyze one saved text capture without modifying it.

    When ``can_ids`` is supplied, all rows are still hashed and parsed, but
    ISO-TP/service analysis is limited to the selected CAN IDs. This keeps
    mixed telemetry captures from being treated as ISO-TP merely because an
    unrelated CAN payload happens to start with a PCI-like nibble.
    """
    requested = Path(path).expanduser()
    resolved = requested.resolve(strict=True)
    if not resolved.is_file():
        raise ValueError(f"not a regular file: {resolved}")
    before = resolved.stat()
    if before.st_size > MAX_INPUT_BYTES:
        raise ValueError(
            f"input exceeds the {MAX_INPUT_BYTES // (1024 * 1024)} MiB research limit: {resolved}"
        )

    frames: list[Frame] = []
    parse_errors: list[dict[str, Any]] = []
    line_count = 0
    with resolved.open("r", encoding="utf-8", errors="replace") as stream:
        for line_number, line in enumerate(stream, start=1):
            line_count = line_number
            if len(line.encode("utf-8", errors="replace")) > MAX_LINE_BYTES:
                _bounded_error(parse_errors, line_number, "line_exceeds_limit")
                continue
            frame, error = _parse_frame_line(line, line_number)
            if error is not None:
                _bounded_error(parse_errors, line_number, error)
                continue
            if frame is not None:
                if len(frames) >= MAX_FRAMES:
                    raise ValueError(f"input exceeds the {MAX_FRAMES} frame research limit")
                frames.append(frame)

    after = resolved.stat()
    if (before.st_size, before.st_mtime_ns, before.st_ino) != (
        after.st_size,
        after.st_mtime_ns,
        after.st_ino,
    ):
        raise ValueError(f"input changed during inspection: {resolved}")

    analyzed_frames = [
        frame for frame in frames if can_ids is None or frame.can_id in can_ids
    ]
    frames_by_id: dict[int, list[Frame]] = defaultdict(list)
    for frame in analyzed_frames:
        frames_by_id[frame.can_id].append(frame)

    messages: list[IsoTpMessage] = []
    iso_errors: list[dict[str, Any]] = []
    flow_control_counts: dict[str, int] = {}
    message_counts: dict[str, int] = {}
    iso_error_counts: Counter[str] = Counter()
    for can_id, id_frames in sorted(frames_by_id.items()):
        id_messages, id_errors, flow_count = _reassemble(can_id, id_frames)
        messages.extend(id_messages)
        flow_control_counts[f"0x{can_id:03X}"] = flow_count
        message_counts[f"0x{can_id:03X}"] = len(id_messages)
        for error in id_errors:
            iso_error_counts[error["code"]] += 1
        iso_errors.extend(id_errors[: max(0, MAX_ERRORS - len(iso_errors))])

    messages.sort(key=lambda message: (message.start_line, message.can_id))
    service_counts: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    request_downloads: list[dict[str, Any]] = []
    for message in messages:
        if not message.payload:
            continue
        service = message.payload[0]
        key = f"0x{message.can_id:03X}"
        service_counts[key][_hex_service(service)] += 1
        request = _parse_request_download(message)
        if request is not None:
            request_downloads.append(request)

    ordered_service_counts = {
        can_id: dict(sorted(counts.items())) for can_id, counts in sorted(service_counts.items())
    }
    observed_mutating = Counter(
        _hex_service(message.payload[0])
        for message in messages
        if message.payload and message.payload[0] in MUTATING_SERVICES
    )

    report: dict[str, Any] = {
        "kind": "harley-uds-capture-static-observation",
        "research_only": True,
        "input_path": str(resolved),
        "size": before.st_size,
        "sha256": _sha256_file(resolved),
        "line_count": line_count,
        "frame_count": len(frames),
        "analyzed_frame_count": len(analyzed_frames),
        "analyzed_can_ids": (
            [f"0x{can_id:03X}" for can_id in sorted(can_ids)]
            if can_ids is not None
            else [f"0x{can_id:03X}" for can_id in sorted(frames_by_id)]
        ),
        "skipped_frame_count": len(frames) - len(analyzed_frames),
        "can_id_frame_counts": {
            f"0x{can_id:03X}": sum(1 for frame in frames if frame.can_id == can_id)
            for can_id in sorted({frame.can_id for frame in frames})
        },
        "parse_error_count": len(parse_errors),
        "parse_error_codes": dict(sorted(Counter(item["code"] for item in parse_errors).items())),
        "iso_tp": {
            "complete_message_count": len(messages),
            "message_counts_by_can_id": message_counts,
            "flow_control_counts_by_can_id": flow_control_counts,
            "structural_error_count": sum(iso_error_counts.values()),
            "structural_error_codes": dict(sorted(iso_error_counts.items())),
            "structural_errors": iso_errors,
        },
        "service_counts_by_can_id": ordered_service_counts,
        "request_downloads": request_downloads,
        "transfer_groups": _transfer_groups(messages),
        "observed_mutating_service_counts": dict(sorted(observed_mutating.items())),
        "unknowns": [
            "CAN/ISO-TP framing and UDS service numbers do not establish Harley fitment or ECU software identity.",
            "A positive response in a saved log does not establish authorization, physical write completion, ECU state, or readback.",
            "Transfer payload bytes are not emitted; their hashes establish identity for this file only.",
            "No checksum/signature semantics, security-key validity, power-loss behavior, or recovery procedure is inferred.",
            "No transport, capture script, repository tool, hardware, or ECU operation is opened or executed.",
        ],
    }
    return report


def _human_report(report: dict[str, Any]) -> str:
    iso = report["iso_tp"]
    lines = [
        str(report["input_path"]),
        f"  size: {report['size']} bytes",
        f"  sha256: {report['sha256']}",
        f"  lines/frames: {report['line_count']}/{report['frame_count']} "
        f"(analyzed {report['analyzed_frame_count']})",
        f"  analyzed CAN IDs: {', '.join(report['analyzed_can_ids']) or 'none'}",
        f"  complete ISO-TP messages: {iso['complete_message_count']}",
        f"  structural errors: {iso['structural_error_count']}",
        f"  request-download records: {len(report['request_downloads'])}",
        f"  transfer groups: {len(report['transfer_groups'])}",
        "  status: research-only; no transport, write, checksum, or recovery capability",
    ]
    return "\n".join(lines)


def _parse_can_id(value: str) -> int:
    try:
        can_id = int(value, 0)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid CAN ID: {value}") from exc
    if not 0 <= can_id <= MAX_CAN_ID:
        raise argparse.ArgumentTypeError(f"CAN ID outside 11-bit range: {value}")
    return can_id


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate saved Harley CAN/ISO-TP text captures without opening a transport."
    )
    parser.add_argument("paths", nargs="+", help="saved text capture paths")
    parser.add_argument("--json", action="store_true", help="emit JSON reports")
    parser.add_argument(
        "--can-id",
        action="append",
        type=_parse_can_id,
        metavar="ID",
        help="limit ISO-TP/service analysis to one CAN ID; may be repeated",
    )
    args = parser.parse_args(argv)
    selected_ids = set(args.can_id) if args.can_id else None

    try:
        reports = [analyze_file(path, can_ids=selected_ids) for path in args.paths]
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
