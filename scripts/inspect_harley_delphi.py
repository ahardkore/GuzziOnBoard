#!/usr/bin/env python3
"""Inspect a local Harley Delphi image without executing or modifying it.

This is a bounded, research-only format inspector. It does not connect to an
ECU, decode a J1850 exchange, calculate a checksum, interpret calibration
values, generate an XDF, or write an output image. The candidate coordinates
reported here are source-derived hypotheses from public research and must not
be treated as a fitment or flash specification.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import sys
from pathlib import Path
from typing import BinaryIO

MAX_INPUT_BYTES = 256 * 1024 * 1024
HASH_CHUNK_BYTES = 1024 * 1024
HEADER_SCAN_BYTES = 4096
CANDIDATE_WINDOW_BYTES = 20

# These are deliberately hypotheses, not a parser contract. The public
# research reviewed for this draft described an observed 160 KiB calibration
# span and a 16 KiB tune span for a particular Harley Delphi arrangement.
REGION_HYPOTHESES = (
    {
        "id": "calibration_candidate",
        "file_offset": 0x000000,
        "length": 0x28000,
        "read_address": 0x7D8000,
        "basis": "public Harley Delphi memory research; exact ECU and image mapping unknown",
    },
    {
        "id": "tune_candidate",
        "file_offset": 0x01C000,
        "length": 0x4000,
        "read_address": 0x7F4000,
        "basis": "public Harley Delphi memory research; exact ECU and image mapping unknown",
    },
)


def _sha256_stream(stream: BinaryIO) -> str:
    digest = hashlib.sha256()
    while True:
        chunk = stream.read(HASH_CHUNK_BYTES)
        if not chunk:
            return digest.hexdigest()
        digest.update(chunk)


def _entropy(data: bytes) -> float | None:
    if not data:
        return None
    counts = [0] * 256
    for value in data:
        counts[value] += 1
    size = len(data)
    return round(
        -sum((count / size) * math.log2(count / size) for count in counts if count),
        6,
    )


def _read_range(stream: BinaryIO, offset: int, length: int) -> bytes:
    stream.seek(offset)
    return stream.read(length)


def _header_window(data: bytes, offset: int) -> dict[str, object]:
    window = data[offset : offset + CANDIDATE_WINDOW_BYTES]
    printable = sum(32 <= value <= 126 for value in window)
    letters = sum((65 <= value <= 90) or (97 <= value <= 122) for value in window)
    result: dict[str, object] = {
        "offset": offset,
        "requested_length": CANDIDATE_WINDOW_BYTES,
        "available_length": len(window),
        "printable_bytes": printable,
        "printable_ratio": round(printable / len(window), 4) if window else None,
        "looks_like_text": bool(window) and printable / len(window) >= 0.75 and letters > 0,
        "sha256": hashlib.sha256(window).hexdigest(),
    }
    return result


def _candidate_region(stream: BinaryIO, file_size: int, hypothesis: dict[str, object]) -> dict[str, object]:
    offset = int(hypothesis["file_offset"])
    length = int(hypothesis["length"])
    available = max(0, min(length, file_size - offset)) if offset < file_size else 0
    if available == 0:
        status = "absent"
        content = b""
    else:
        content = _read_range(stream, offset, available)
        status = "available" if available == length else "truncated"
    result = {
        **hypothesis,
        "status": status,
        "available_length": len(content),
        "sha256": hashlib.sha256(content).hexdigest() if content else None,
        "entropy_bits_per_byte": _entropy(content),
    }
    return result


def inspect_file(path: str | Path, *, include_candidate_text: bool = False) -> dict[str, object]:
    """Return observations for one local file; never write to the input path."""
    requested = Path(path)
    resolved = requested.expanduser().resolve(strict=True)
    if not resolved.is_file():
        raise ValueError(f"not a regular file: {resolved}")
    before = resolved.stat()
    if before.st_size > MAX_INPUT_BYTES:
        raise ValueError(
            f"input exceeds the {MAX_INPUT_BYTES // (1024 * 1024)} MiB research limit: {resolved}"
        )

    with resolved.open("rb") as stream:
        digest = _sha256_stream(stream)
        header = _read_range(stream, 0, min(before.st_size, HEADER_SCAN_BYTES))
        marker_offsets = [
            match.start()
            for match in re.finditer(b"delphi", header, flags=re.IGNORECASE)
        ]
        windows = [_header_window(header, offset) for offset in (0x3E, 0x52) if offset < len(header)]
        regions = [_candidate_region(stream, before.st_size, item) for item in REGION_HYPOTHESES]

        if include_candidate_text:
            for window in windows:
                offset = int(window["offset"])
                raw = header[offset : offset + CANDIDATE_WINDOW_BYTES]
                window["candidate_text"] = raw.rstrip(b"\0 \xff").decode("ascii", "replace")

    after = resolved.stat()
    if (before.st_size, before.st_mtime_ns, before.st_ino) != (
        after.st_size,
        after.st_mtime_ns,
        after.st_ino,
    ):
        raise ValueError(f"input changed during inspection: {resolved}")

    return {
        "kind": "harley-delphi-static-observation",
        "research_only": True,
        "input_path": str(resolved),
        "size": before.st_size,
        "sha256": digest,
        "header_scan_bytes": len(header),
        "delphi_marker_offsets": marker_offsets,
        "candidate_header_windows": windows,
        "region_hypotheses": regions,
        "unknowns": [
            "The ECU family, hardware/software identity, market, and fitment are not established.",
            "The candidate coordinates are not a calibration definition or a complete image geometry.",
            "No J1850 transport capture, map definition, checksum/signature algorithm, or recovery procedure is included.",
            "No edit or write operation is performed by this tool.",
        ],
    }


def _human_report(report: dict[str, object]) -> str:
    lines = [
        f"{report['input_path']}",
        f"  size: {report['size']} bytes",
        f"  sha256: {report['sha256']}",
        f"  Delphi marker offsets: {report['delphi_marker_offsets'] or 'none in first 4096 bytes'}",
    ]
    for window in report["candidate_header_windows"]:  # type: ignore[union-attr]
        text = " text candidate" if window["looks_like_text"] else ""
        lines.append(
            f"  header window 0x{window['offset']:X}: "
            f"{window['available_length']}/{window['requested_length']} bytes,"
            f" printable={window['printable_ratio']}{text}"
        )
    for region in report["region_hypotheses"]:  # type: ignore[union-attr]
        lines.append(
            f"  {region['id']}: {region['status']}, "
            f"file 0x{region['file_offset']:X}+0x{region['length']:X}, "
            f"read address 0x{region['read_address']:X}"
        )
    lines.append("  status: research-only; no map/edit/checksum/ECU write capability")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Inspect local Harley Delphi candidates without executing or modifying them."
    )
    parser.add_argument("paths", nargs="+", help="local image paths")
    parser.add_argument(
        "--json",
        action="store_true",
        help="emit a JSON array instead of the bounded human report",
    )
    parser.add_argument(
        "--show-candidate-text",
        action="store_true",
        help="include bounded ASCII candidate-window text; it may contain sensitive identifiers",
    )
    args = parser.parse_args(argv)

    try:
        reports = [
            inspect_file(path, include_candidate_text=args.show_candidate_text)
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
