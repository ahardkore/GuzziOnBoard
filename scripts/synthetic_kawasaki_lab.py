#!/usr/bin/env python3
"""A synthetic-only Kawasaki-shaped calibration lab.

This module is an exploratory fixture, not Kawasaki support.  It deliberately
uses an invented image format, invented map names/values, and private synthetic
service bytes.  Public KDS/KWP projects inform only the *shape* of the lab
boundary: addressed frames, an 8-bit frame sum, and a separate ECU emulator.
No real Kawasaki image, XDF, ECU identity, security algorithm, or calibration
value is embedded here.

The lab has three useful properties for offline work:

* a deterministic calibration image with a self-describing header and checksum;
* source-locked, in-memory map edits that can be rendered and round-tripped; and
* a capture generator whose frames can be passed to the offline analyzer's
  explicit synthetic lanes; and
* bundle admission that cross-checks generated files, hashes, provenance gates,
  simulated programming results, and readback before a fixture is accepted.

It never opens a serial port or CAN socket, sends a frame, invokes a real
SecurityAccess routine, constructs a real memory request, or writes a device.
The optional ``ninja650-ex650``, ``z650-zr650``, ``zx6r-636``,
``ninja7-hybrid``, ``z1000sx-2013``, ``concours14-2011``, ``w230-2024-26``,
``er6n-2006``, and ``versys-650-2012`` contexts change only the synthetic label
and use private ISO-TP/CAN or addressed K-Line fixture frames; they do not
implement OBD, KWP, KDS3, Z1000SX, Concours, W230, ER-6n, or Versys services.
These contexts are deliberately separate from one another even though the
public research leads are adjacent.
``program_image`` stages bytes only inside this object and labels every result
with ``device_write: false``.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import hmac
import json
import math
from pathlib import Path
import struct
import sys
from typing import Any, Iterable

MAGIC = b"KWSYNTH1"
SCHEMA = "synthetic-kawasaki-lab/v1"
IMAGE_SIZE = 0x400
HEADER_SIZE = 0x80
VERSION = 1
CHECKSUM_OFFSET = 0x7C
CHECKSUM_WIDTH = 2
CHECKSUM_START = 0
CHECKSUM_END = IMAGE_SIZE

# These are lab addresses in an invented file format.  They are not ECU
# addresses and must not be copied into a Kawasaki definition.
RPM_AXIS_OFFSET = 0x80
LOAD_AXIS_OFFSET = 0x90
TABLE_A_OFFSET = 0x100
TABLE_B_OFFSET = 0x180
LIMIT_OFFSET = 0x200
ROWS = 4
COLS = 4

# The only writable bytes in the fixture are the invented table/limit span and
# the synthetic checksum field.  The header, axes, and unused bytes are not
# accepted as arbitrary write targets.
CALIBRATION_START = TABLE_A_OFFSET
CALIBRATION_END = LIMIT_OFFSET + 2
WRITABLE_RANGES = (
    (CHECKSUM_OFFSET, CHECKSUM_OFFSET + CHECKSUM_WIDTH),
    (CALIBRATION_START, CALIBRATION_END),
)
MAX_READ_BYTES = 64
MAX_WRITE_BYTES = 32
SECURITY_DOMAIN = b"REA synthetic-kds-lab security v1"
CONTENT_ARTIFACT_FILES = ("stock.bin", "tuned.bin", "capture.txt", "definition.json")
ARTIFACT_FILES = CONTENT_ARTIFACT_FILES + ("manifest.json",)
SYNTHETIC_FAMILY_CONTEXTS: dict[str, dict[str, Any]] = {
    "ninja650-ex650": {
        "id": "ninja650-ex650-research-shaped",
        "label": "Ninja 650 / EX650 research-shaped synthetic context",
        "source_lane": "ninja650-2025-obd-can",
        "profile_id": "synthetic-ninja650-obd-lab",
        "capture_lane": "synthetic-ninja650-obd",
        "invented_arbitration_ids": {"tx": "0x7E0", "rx": "0x7E8"},
        "real_fitment": False,
        "oem_calibration_evidence": False,
        "warning": "The source lane is read-only evidence; this context does not provide an OEM image or fitment.",
    },
    "z650-zr650": {
        "id": "z650-zr650-research-shaped",
        "label": "Z650 / Z650RS model-listing-shaped synthetic context",
        "source_lane": "modern-kawasaki-z650-listing-research-only",
        "profile_id": "synthetic-z650-can-lab",
        "capture_lane": "synthetic-z650-can",
        "invented_arbitration_ids": {"tx": "0x6A0", "rx": "0x6A8"},
        "real_fitment": False,
        "oem_calibration_evidence": False,
        "warning": "Modern Z650/Z650RS listing evidence does not provide a validated transport, ECU image, or fitment contract.",
    },
    "zx6r-636": {
        "id": "zx6r-636-research-shaped",
        "label": "ZX-6R / 636 model-listing-shaped synthetic context",
        "source_lane": "modern-kawasaki-zx6r-listing-research-only",
        "profile_id": "synthetic-zx6r-can-lab",
        "capture_lane": "synthetic-zx6r-can",
        "invented_arbitration_ids": {"tx": "0x6B0", "rx": "0x6B8"},
        "real_fitment": False,
        "oem_calibration_evidence": False,
        "warning": "Modern ZX-6R/636 listing evidence does not provide a validated transport, ECU image, or fitment contract.",
    },
    "ninja7-hybrid": {
        "id": "ninja7-hybrid-research-shaped",
        "label": "Ninja 7 Hybrid source-lane-shaped synthetic context",
        "source_lane": "ninja7-2024-hybrid-can",
        "profile_id": "synthetic-ninja7-kwp-lab",
        "capture_lane": "synthetic-ninja7-kwp",
        "invented_arbitration_ids": {"tx": "0x6C0", "rx": "0x6C8"},
        "real_fitment": False,
        "oem_calibration_evidence": False,
        "warning": "The Ninja 7 source lane is read-only research evidence; this context does not implement KWP services, SecurityAccess, or fitment.",
    },
    "w230-2024-26": {
        "id": "w230-2024-26-research-shaped",
        "label": "W230 2024–2026 source-lane-shaped synthetic context",
        "source_lane": "w230-2024-26-kline",
        "profile_id": "synthetic-w230-kline-lab",
        "capture_lane": "synthetic-w230-kline",
        "invented_kline_addresses": {"ecu": "0x12", "tester": "0xF3"},
        "real_fitment": False,
        "oem_calibration_evidence": False,
        "warning": "The W230 source lane is read-only research evidence; this context uses invented K-Line addresses and does not provide W230 fitment.",
    },
    "er6n-2006": {
        "id": "er6n-2006-research-shaped",
        "label": "ER-6n 2006 source-lane-shaped synthetic context",
        "source_lane": "er6n-2006-kline",
        "profile_id": "synthetic-er6n-kline-lab",
        "capture_lane": "synthetic-er6n-kline",
        "invented_kline_addresses": {"ecu": "0x13", "tester": "0xF4"},
        "real_fitment": False,
        "oem_calibration_evidence": False,
        "warning": "The ER-6n source lane is read-only research evidence; this context uses invented K-Line addresses and does not provide ER-6n fitment.",
    },
    "versys-650-2012": {
        "id": "versys-650-2012-research-shaped",
        "label": "Versys 650 2012 source-lane-shaped synthetic context",
        "source_lane": "versys-650-2012-kline",
        "profile_id": "synthetic-versys-kline-lab",
        "capture_lane": "synthetic-versys-kline",
        "invented_kline_addresses": {"ecu": "0x14", "tester": "0xF5"},
        "real_fitment": False,
        "oem_calibration_evidence": False,
        "warning": "The Versys source lane is read-only research evidence; this context uses invented K-Line addresses and does not provide Versys fitment.",
    },
    "z1000sx-2013": {
        "id": "z1000sx-2013-research-shaped",
        "label": "Z1000SX / Ninja 1000 2013 source-lane-shaped synthetic context",
        "source_lane": "z1000sx-2013-kline",
        "source_url": "https://github.com/tomnz/kawaduino/tree/02d1278806635b166deaaf3b6f9edfbf58e7ca02",
        "source_commit": "02d1278806635b166deaaf3b6f9edfbf58e7ca02",
        "source_hashes": {
            "README.md": "85a4e055ede2c07473ff2ae9b138e6181de0b21e4fc71dd30420d0b6155281b0",
            "kawaduino.ino": "93fdeb304cdcd3e0dad7da66d53da6fd1726c6278708503bf0687a8cc27a6243",
            "kawaduino.h": "8b3acf69af3efe6f1c0dd45e913c9efebf62b79e8937c8d8d9db890690816825",
        },
        "profile_id": "synthetic-z1000sx-kline-lab",
        "capture_lane": "synthetic-z1000sx-kline",
        "invented_kline_addresses": {"ecu": "0x15", "tester": "0xF6"},
        "real_fitment": False,
        "oem_calibration_evidence": False,
        "warning": "The Z1000SX source lane is a read-only candidate; this context uses invented K-Line addresses and does not provide Z1000SX fitment.",
    },
    "concours14-2011": {
        "id": "concours14-2011-research-shaped",
        "label": "Concours 14 / GTR1400 2011 source-lane-shaped synthetic context",
        "source_lane": "concours14-2011-kds3-can",
        "source_url": "https://github.com/Maxkazoo/Kawasaki-CAN-Torque-Adapter/tree/ce06cf7ab28a81abfcb830a75669240e078e01a6",
        "source_commit": "ce06cf7ab28a81abfcb830a75669240e078e01a6",
        "source_hashes": {
            "README.md": "ed21360fd49be7338d55b646297bc472e1b8e898a280a63300224db852797d4b",
            "CAN_Diag_Via_OBD2/Acquisition_Notes.txt": "a69d6ca60008e8a9d3ca7a3072e0527a826cf7e3e12238a2abb81233026f063c",
            "CAN_Diag_Via_OBD2/CANBus.cpp": "56cbcb031d40dbd2844a988840a72675800d917e1c55d0a80ea34cdf47d08de8",
            "DataConversion.cpp": "8a1e1001bc4f99136fe5163509091eecdc95783b87b99efc53cc50e76fa80169",
            "Version.h": "05cdeddd9fca0843342ef46859126f140bdf10d1dfa13ca141acb2d138930489",
        },
        "profile_id": "synthetic-concours14-can-lab",
        "capture_lane": "synthetic-concours14-can",
        "invented_arbitration_ids": {"tx": "0x6D0", "rx": "0x6D8"},
        "real_fitment": False,
        "oem_calibration_evidence": False,
        "warning": "The Concours 14 source lane is a read-only candidate; this context uses invented CAN identifiers and does not provide Concours fitment.",
    },
}

SYNTHETIC_PRIVATE_SERVICES = ["0xF0 0x01", "0xF0 0x02", "0xF0 0x03"]
PHYSICAL_CAPABILITY_FLAGS = (
    "opens_transport",
    "transmits",
    "physical_security_access",
    "physical_memory_read",
    "physical_ecu_write",
    "physical_recovery",
)


class PhysicalTransportRejected(RuntimeError):
    """The synthetic lab never opens a physical serial/CAN transport."""


class SyntheticSecurityError(RuntimeError):
    """An invented lab security state transition was refused."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _is_sha256_text(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(character in "0123456789abcdefABCDEF" for character in value)
    )


def synthetic_security_key(seed: bytes) -> bytes:
    """Derive the *invented* lab key; this is not a Kawasaki algorithm."""
    if not isinstance(seed, bytes) or len(seed) != 4:
        raise ValueError("synthetic seed must be exactly four bytes")
    return hashlib.sha256(SECURITY_DOMAIN + b" key " + seed).digest()[:4]


def _u16(data: bytes | bytearray, offset: int) -> int:
    return struct.unpack_from(">H", data, offset)[0]


def _i16(data: bytes | bytearray, offset: int) -> int:
    return struct.unpack_from(">h", data, offset)[0]


def _put_u16(data: bytearray, offset: int, value: int) -> None:
    struct.pack_into(">H", data, offset, value)


def _put_i16(data: bytearray, offset: int, value: int) -> None:
    struct.pack_into(">h", data, offset, value)


def _sum16(data: bytes | bytearray) -> int:
    """The checksum used by this fixture, not an ECU checksum claim."""
    total = 0
    for index, value in enumerate(data):
        if CHECKSUM_OFFSET <= index < CHECKSUM_OFFSET + CHECKSUM_WIDTH:
            continue
        total = (total + value) & 0xFFFF
    return total


@dataclass(frozen=True)
class MapSpec:
    name: str
    offset: int
    rows: int
    cols: int
    signed: bool
    unit: str
    scale: float = 1.0
    description: str = ""

    @property
    def byte_length(self) -> int:
        return self.rows * self.cols * 2

    def _read_raw(self, image: bytes, row: int, col: int) -> int:
        if not (0 <= row < self.rows and 0 <= col < self.cols):
            raise IndexError(f"{self.name}: cell ({row}, {col}) is outside the map")
        offset = self.offset + 2 * (row * self.cols + col)
        return _i16(image, offset) if self.signed else _u16(image, offset)

    def _write_raw(self, image: bytearray, row: int, col: int, value: int) -> None:
        if not (0 <= row < self.rows and 0 <= col < self.cols):
            raise IndexError(f"{self.name}: cell ({row}, {col}) is outside the map")
        offset = self.offset + 2 * (row * self.cols + col)
        if self.signed:
            _put_i16(image, offset, value)
        else:
            _put_u16(image, offset, value)

    def raw_values(self, image: bytes) -> list[list[int]]:
        return [
            [self._read_raw(image, row, col) for col in range(self.cols)]
            for row in range(self.rows)
        ]

    def render(self, image: bytes) -> dict[str, Any]:
        raw = self.raw_values(image)
        return {
            "name": self.name,
            "description": self.description,
            "unit": self.unit,
            "scale": self.scale,
            "signed": self.signed,
            "rows": self.rows,
            "cols": self.cols,
            "address": f"0x{self.offset:X}",
            "raw_values": raw,
            "values": [[round(value * self.scale, 6) for value in row] for row in raw],
        }

    def quantize(self, value: Any) -> tuple[int, float]:
        if isinstance(value, bool):
            raise ValueError(f"{self.name}: boolean is not a numeric lab value")
        try:
            engineering = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"{self.name}: value must be numeric") from exc
        if not math.isfinite(engineering):
            raise ValueError(f"{self.name}: value must be finite")
        if self.scale == 0:
            raise ValueError(f"{self.name}: zero scale cannot encode a value")
        raw = int(round(engineering / self.scale))
        low, high = (-(1 << 15), (1 << 15) - 1) if self.signed else (0, (1 << 16) - 1)
        if not low <= raw <= high:
            raise ValueError(f"{self.name}: encoded raw value {raw} is outside {low}..{high}")
        return raw, raw * self.scale


MAPS: dict[str, MapSpec] = {
    "lab_fuel_like_table": MapSpec(
        "lab_fuel_like_table", TABLE_A_OFFSET, ROWS, COLS, False, "synthetic-fuel-like-count",
        description="Invented unsigned fuel-like table for editor round-trip tests; not fuel calibration data.",
    ),
    "lab_ignition_like_table": MapSpec(
        "lab_ignition_like_table", TABLE_B_OFFSET, ROWS, COLS, True, "synthetic-ignition-like-angle",
        description="Invented signed ignition-like table for signed-value tests; not ignition calibration data.",
    ),
    "lab_limiter": MapSpec(
        "lab_limiter", LIMIT_OFFSET, 1, 1, False, "synthetic-rpm-like-limit",
        description="Invented scalar limiter-like value; not a Kawasaki limiter definition.",
    ),
}


def definition(family_context: str | None = None) -> dict[str, Any]:
    """Return the synthetic definition, optionally with a non-fitment family label."""
    if family_context is not None and family_context not in SYNTHETIC_FAMILY_CONTEXTS:
        raise ValueError(f"unknown synthetic family context: {family_context}")
    payload = {
        "schema": SCHEMA,
        "synthetic_only": True,
        "warnings": [
            "All identity, addresses, maps, values, scales, checksum rules, security bytes, and write behavior are "
            "invented test data.",
            "This fixture has no Kawasaki vehicle fitment and must not be used with a physical ECU or transport.",
        ],
        "provenance": {
            "kind": "invented offline test fixture",
            "source": "REA synthetic-kawasaki-lab implementation",
            "oem_calibration_evidence": False,
            "upstream_payload_copied": False,
        },
        "profile": {
            "id": "synthetic-kds-lab",
            "vehicle_mapping": [],
            "session": {
                "physical_supported": False,
                "simulator_supported": True,
                "transport": "in-memory only",
            },
        },
        "identity": {
            "manufacturer": "Kawasaki-shaped lab fixture",
            "model": "not a vehicle",
            "ecu": "synthetic-kds-lab",
            "hardware": "SYNTH-HW-01",
            "software": "SYNTH-SW-01",
        },
        "image": {
            "size": IMAGE_SIZE,
            "header_size": HEADER_SIZE,
            "magic": MAGIC.decode("ascii"),
            "endianness": "big",
        },
        "axes": {
            "rpm_like": {"address": f"0x{RPM_AXIS_OFFSET:X}", "values": [1000, 3000, 5000, 7000]},
            "load_like": {"address": f"0x{LOAD_AXIS_OFFSET:X}", "values": [10, 30, 60, 90]},
        },
        "maps": [
            {
                "name": spec.name,
                "address": f"0x{spec.offset:X}",
                "rows": spec.rows,
                "cols": spec.cols,
                "signed": spec.signed,
                "unit": spec.unit,
                "scale": spec.scale,
                "description": spec.description,
            }
            for spec in MAPS.values()
        ],
        "limit": {
            "name": "lab_limiter",
            "address": f"0x{LIMIT_OFFSET:X}",
            "unit": "synthetic-rpm-like-limit",
            "map": "lab_limiter",
        },
        "checksum": {
            "algorithm": "synthetic-sum16",
            "start": CHECKSUM_START,
            "end_exclusive": CHECKSUM_END,
            "store": CHECKSUM_OFFSET,
            "width": CHECKSUM_WIDTH,
            "endianness": "big",
            "oem_evidence": False,
        },
        "security": {
            "algorithm": "synthetic-sha256-truncated-key",
            "seed_bytes": 4,
            "key_bytes": 4,
            "oem_evidence": False,
        },
        "protocol": {
            "frame": "invented addressed text fixture",
            "read_service": "0xF0 0x02",
            "write_services": ["0xF0 0x10", "0xF0 0x11"],
            "oem_evidence": False,
        },
        "capabilities": {
            "opens_transport": False,
            "transmits": False,
            "physical_security_access": False,
            "physical_memory_read": False,
            "offline_calibration_edit": True,
            "physical_ecu_write": False,
            "physical_recovery": False,
            "simulator_security": True,
            "simulator_read": True,
            "simulator_full_firmware_dump": True,
            "simulator_write": True,
            "simulator_recovery": True,
        },
    }
    if family_context is not None:
        payload["research_context"] = dict(SYNTHETIC_FAMILY_CONTEXTS[family_context])
        if family_context == "ninja650-ex650":
            payload["profile"]["id"] = "synthetic-ninja650-obd-lab"
            payload["identity"]["ecu"] = "synthetic-ninja650-obd-lab"
            payload["protocol"] = {
                "frame": "invented standard-11-bit CAN/ISO-TP text fixture",
                "transport": "in-memory only",
                "private_services": list(SYNTHETIC_PRIVATE_SERVICES),
                "invented_arbitration_ids": dict(SYNTHETIC_FAMILY_CONTEXTS[family_context]["invented_arbitration_ids"]),
                "simulator_dcan_programming": "invented-dcan-programming",
                "simulator_boot_mode": "invented-boot-mode",
                "oem_evidence": False,
            }
            payload["capabilities"].update({
                "simulator_full_firmware_dump": True,
                "simulator_dcan_programming": True,
                "simulator_boot_mode": True,
            })
            payload["capture_lane"] = "synthetic-ninja650-obd"
            payload["warnings"].append(
                "This Ninja 650 / EX650 label is research-shaped metadata only; it is not family fitment."
            )
        elif family_context == "z650-zr650":
            payload["profile"]["id"] = "synthetic-z650-can-lab"
            payload["identity"]["ecu"] = "synthetic-z650-can-lab"
            payload["protocol"] = {
                "frame": "invented standard-11-bit CAN/ISO-TP text fixture",
                "transport": "in-memory only",
                "private_services": list(SYNTHETIC_PRIVATE_SERVICES),
                "invented_arbitration_ids": dict(SYNTHETIC_FAMILY_CONTEXTS[family_context]["invented_arbitration_ids"]),
                "simulator_dcan_programming": "invented-dcan-programming",
                "simulator_boot_mode": "invented-boot-mode",
                "oem_evidence": False,
            }
            payload["capabilities"].update({
                "simulator_full_firmware_dump": True,
                "simulator_dcan_programming": True,
                "simulator_boot_mode": True,
            })
            payload["capture_lane"] = "synthetic-z650-can"
            payload["warnings"].append(
                "This Z650 / Z650RS label is model-listing-shaped metadata only; it is not family fitment and does not inherit Ninja 650 evidence."
            )
        elif family_context == "zx6r-636":
            payload["profile"]["id"] = "synthetic-zx6r-can-lab"
            payload["identity"]["ecu"] = "synthetic-zx6r-can-lab"
            payload["protocol"] = {
                "frame": "invented standard-11-bit CAN/ISO-TP text fixture",
                "transport": "in-memory only",
                "private_services": list(SYNTHETIC_PRIVATE_SERVICES),
                "invented_arbitration_ids": dict(SYNTHETIC_FAMILY_CONTEXTS[family_context]["invented_arbitration_ids"]),
                "simulator_dcan_programming": "invented-dcan-programming",
                "simulator_boot_mode": "invented-boot-mode",
                "oem_evidence": False,
            }
            payload["capabilities"].update({
                "simulator_full_firmware_dump": True,
                "simulator_dcan_programming": True,
                "simulator_boot_mode": True,
            })
            payload["capture_lane"] = "synthetic-zx6r-can"
            payload["warnings"].append(
                "This ZX-6R / 636 label is model-listing-shaped metadata only; it is not family fitment and does not inherit EX650-family evidence."
            )
        elif family_context == "ninja7-hybrid":
            payload["profile"]["id"] = "synthetic-ninja7-kwp-lab"
            payload["identity"]["ecu"] = "synthetic-ninja7-kwp-lab"
            payload["protocol"] = {
                "frame": "invented standard-11-bit CAN/ISO-TP text fixture",
                "transport": "in-memory only",
                "private_services": list(SYNTHETIC_PRIVATE_SERVICES),
                "invented_arbitration_ids": dict(SYNTHETIC_FAMILY_CONTEXTS[family_context]["invented_arbitration_ids"]),
                "simulator_dcan_programming": "invented-dcan-programming",
                "simulator_boot_mode": "invented-boot-mode",
                "oem_evidence": False,
            }
            payload["capabilities"].update({
                "simulator_full_firmware_dump": True,
                "simulator_dcan_programming": True,
                "simulator_boot_mode": True,
            })
            payload["capture_lane"] = "synthetic-ninja7-kwp"
            payload["warnings"].append(
                "This Ninja 7 label is source-lane-shaped metadata only; it is not KWP evidence, SecurityAccess, or family fitment."
            )
        elif family_context == "w230-2024-26":
            payload["profile"]["id"] = "synthetic-w230-kline-lab"
            payload["identity"]["ecu"] = "synthetic-w230-kline-lab"
            payload["protocol"] = {
                "frame": "invented addressed K-Line text fixture",
                "transport": "in-memory only",
                "private_services": list(SYNTHETIC_PRIVATE_SERVICES),
                "invented_kline_addresses": dict(SYNTHETIC_FAMILY_CONTEXTS[family_context]["invented_kline_addresses"]),
                "oem_evidence": False,
            }
            payload["capabilities"].update({
                "simulator_full_firmware_dump": True,
            })
            payload["capture_lane"] = "synthetic-w230-kline"
            payload["warnings"].append(
                "This W230 label is source-lane-shaped metadata only; it is not W230 K-Line evidence or family fitment."
            )
        elif family_context == "er6n-2006":
            payload["profile"]["id"] = "synthetic-er6n-kline-lab"
            payload["identity"]["ecu"] = "synthetic-er6n-kline-lab"
            payload["protocol"] = {
                "frame": "invented addressed K-Line text fixture",
                "transport": "in-memory only",
                "private_services": list(SYNTHETIC_PRIVATE_SERVICES),
                "invented_kline_addresses": dict(SYNTHETIC_FAMILY_CONTEXTS[family_context]["invented_kline_addresses"]),
                "oem_evidence": False,
            }
            payload["capabilities"].update({"simulator_full_firmware_dump": True})
            payload["capture_lane"] = "synthetic-er6n-kline"
            payload["warnings"].append(
                "This ER-6n label is source-lane-shaped metadata only; it is not ER-6n K-Line evidence or family fitment."
            )
        elif family_context == "versys-650-2012":
            payload["profile"]["id"] = "synthetic-versys-kline-lab"
            payload["identity"]["ecu"] = "synthetic-versys-kline-lab"
            payload["protocol"] = {
                "frame": "invented addressed K-Line text fixture",
                "transport": "in-memory only",
                "private_services": list(SYNTHETIC_PRIVATE_SERVICES),
                "invented_kline_addresses": dict(SYNTHETIC_FAMILY_CONTEXTS[family_context]["invented_kline_addresses"]),
                "oem_evidence": False,
            }
            payload["capabilities"].update({"simulator_full_firmware_dump": True})
            payload["capture_lane"] = "synthetic-versys-kline"
            payload["warnings"].append(
                "This Versys label is source-lane-shaped metadata only; it is not Versys K-Line evidence or family fitment."
            )
        elif family_context == "z1000sx-2013":
            payload["profile"]["id"] = "synthetic-z1000sx-kline-lab"
            payload["identity"]["ecu"] = "synthetic-z1000sx-kline-lab"
            payload["protocol"] = {
                "frame": "invented addressed K-Line text fixture",
                "transport": "in-memory only",
                "private_services": list(SYNTHETIC_PRIVATE_SERVICES),
                "invented_kline_addresses": dict(SYNTHETIC_FAMILY_CONTEXTS[family_context]["invented_kline_addresses"]),
                "oem_evidence": False,
            }
            payload["capabilities"].update({"simulator_full_firmware_dump": True})
            payload["capture_lane"] = "synthetic-z1000sx-kline"
            payload["warnings"].append(
                "This Z1000SX label is source-lane-shaped metadata only; it is not Z1000SX K-Line evidence or family fitment."
            )
        elif family_context == "concours14-2011":
            payload["profile"]["id"] = "synthetic-concours14-can-lab"
            payload["identity"]["ecu"] = "synthetic-concours14-can-lab"
            payload["protocol"] = {
                "frame": "invented standard-11-bit CAN/ISO-TP text fixture",
                "transport": "in-memory only",
                "private_services": list(SYNTHETIC_PRIVATE_SERVICES),
                "invented_arbitration_ids": dict(SYNTHETIC_FAMILY_CONTEXTS[family_context]["invented_arbitration_ids"]),
                "oem_evidence": False,
            }
            payload["capabilities"].update({
                "simulator_full_firmware_dump": True,
                "simulator_dcan_programming": True,
                "simulator_boot_mode": True,
            })
            payload["capture_lane"] = "synthetic-concours14-can"
            payload["warnings"].append(
                "This Concours 14 label is source-lane-shaped metadata only; it is not Concours/KDS3 evidence or family fitment."
            )
        else:
            payload["capture_lane"] = "synthetic-kds-lab"
    else:
        payload["capture_lane"] = "synthetic-kds-lab"
    return payload


def _header(data: bytearray) -> None:
    data[:8] = MAGIC
    _put_u16(data, 0x08, VERSION)
    _put_u16(data, 0x0A, HEADER_SIZE)
    struct.pack_into(">I", data, 0x0C, IMAGE_SIZE)
    data[0x10:0x30] = b"SYNTHETIC-KDS-LAB".ljust(32, b"\x00")
    data[0x30:0x40] = b"SYNTH-SW-01".ljust(16, b"\x00")
    struct.pack_into(">I", data, 0x40, TABLE_A_OFFSET)
    struct.pack_into(">I", data, 0x44, TABLE_B_OFFSET)
    data[0x48] = ROWS
    data[0x49] = COLS
    struct.pack_into(">I", data, 0x4A, RPM_AXIS_OFFSET)
    struct.pack_into(">I", data, 0x4E, LOAD_AXIS_OFFSET)
    struct.pack_into(">I", data, 0x52, LIMIT_OFFSET)
    struct.pack_into(">I", data, 0x56, CHECKSUM_OFFSET)
    struct.pack_into(">I", data, 0x5A, CHECKSUM_START)
    struct.pack_into(">I", data, 0x5E, CHECKSUM_END)


def _rewrite_checksum(data: bytearray) -> None:
    _put_u16(data, CHECKSUM_OFFSET, 0)
    _put_u16(data, CHECKSUM_OFFSET, _sum16(data))


def stock_image() -> bytes:
    """Create the deterministic invented stock image used by tests."""
    data = bytearray(IMAGE_SIZE)
    _header(data)
    for index, value in enumerate((1000, 3000, 5000, 7000)):
        _put_u16(data, RPM_AXIS_OFFSET + index * 2, value)
    for index, value in enumerate((10, 30, 60, 90)):
        _put_u16(data, LOAD_AXIS_OFFSET + index * 2, value)
    for row in range(ROWS):
        for col in range(COLS):
            MAPS["lab_fuel_like_table"]._write_raw(data, row, col, 100 + row * 10 + col)
            MAPS["lab_ignition_like_table"]._write_raw(data, row, col, -12 + row * 2 + col)
    MAPS["lab_limiter"]._write_raw(data, 0, 0, 11000)
    _rewrite_checksum(data)
    return bytes(data)


@dataclass(frozen=True)
class SyntheticImage:
    data: bytes

    @classmethod
    def from_bytes(cls, data: bytes | bytearray) -> "SyntheticImage":
        image = bytes(data)
        report = validate_image(image)
        if not report["ok"]:
            raise ValueError("invalid synthetic image: " + "; ".join(report["errors"]))
        return cls(image)

    @classmethod
    def stock(cls) -> "SyntheticImage":
        return cls.from_bytes(stock_image())

    @property
    def sha256(self) -> str:
        return _sha256(self.data)

    def render(self) -> dict[str, Any]:
        return {
            "schema": SCHEMA,
            "synthetic_only": True,
            "image_sha256": self.sha256,
            "maps": {name: spec.render(self.data) for name, spec in MAPS.items()},
            "limit_raw": _u16(self.data, LIMIT_OFFSET),
        }

    def edit(self, changes: Iterable[dict[str, Any]]) -> tuple["SyntheticImage", list[dict[str, Any]]]:
        output = bytearray(self.data)
        applied: list[dict[str, Any]] = []
        touched: set[tuple[str, int, int]] = set()
        for change in changes:
            if not isinstance(change, dict):
                raise ValueError("each synthetic change must be an object")
            name = str(change.get("map") or "")
            spec = MAPS.get(name)
            if spec is None:
                raise ValueError(f"unknown synthetic map: {name!r}")
            try:
                row = int(change["row"])
                col = int(change["col"])
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"{name}: row and col are required integers") from exc
            key = (name, row, col)
            if key in touched:
                raise ValueError(f"{name}: cell ({row}, {col}) is changed more than once")
            touched.add(key)
            before = spec._read_raw(output, row, col)
            if "expected_raw" not in change or int(change["expected_raw"]) != before:
                raise ValueError(f"{name}: source changed at ({row}, {col}); expected_raw is stale")
            after_raw, after_value = spec.quantize(change.get("value"))
            if after_raw == before:
                raise ValueError(f"{name}: requested change leaves the source unchanged")
            spec._write_raw(output, row, col, after_raw)
            applied.append({
                "map": name,
                "row": row,
                "col": col,
                "unit": spec.unit,
                "before_raw": before,
                "after_raw": after_raw,
                "after_value": after_value,
                "synthetic_only": True,
            })
        _rewrite_checksum(output)
        candidate = SyntheticImage.from_bytes(output)
        return candidate, applied


def validate_image(data: bytes | bytearray) -> dict[str, Any]:
    image = bytes(data)
    errors: list[str] = []
    if len(image) != IMAGE_SIZE:
        errors.append(f"image must be exactly {IMAGE_SIZE} bytes")
        return {"ok": False, "errors": errors, "sha256": _sha256(image)}
    if image[:8] != MAGIC:
        errors.append("synthetic magic does not match")
    if _u16(image, 0x08) != VERSION:
        errors.append("unsupported synthetic version")
    if _u16(image, 0x0A) != HEADER_SIZE or struct.unpack_from(">I", image, 0x0C)[0] != IMAGE_SIZE:
        errors.append("header geometry does not match the fixture")
    if _u16(image, CHECKSUM_OFFSET) != _sum16(image):
        errors.append("synthetic sum16 does not match")
    rpm = [_u16(image, RPM_AXIS_OFFSET + index * 2) for index in range(COLS)]
    load = [_u16(image, LOAD_AXIS_OFFSET + index * 2) for index in range(COLS)]
    if any(right <= left for left, right in zip(rpm, rpm[1:])):
        errors.append("rpm-like axis is not strictly increasing")
    if any(right <= left for left, right in zip(load, load[1:])):
        errors.append("load-like axis is not strictly increasing")
    return {
        "ok": not errors,
        "errors": errors,
        "sha256": _sha256(image),
        "checksum": _u16(image, CHECKSUM_OFFSET),
        "size": len(image),
    }


def _frame(
    direction: str,
    payload: bytes,
    *,
    ecu_address: int = 0x11,
    tester_address: int = 0xF1,
) -> str:
    """Build a private synthetic addressed frame; no real K-Line service is encoded."""
    if direction not in {"tx", "rx"}:
        raise ValueError("synthetic frame direction must be tx or rx")
    target, source = (
        (ecu_address, tester_address)
        if direction == "tx"
        else (tester_address, ecu_address)
    )
    body = bytes((0x80, target, source, len(payload))) + payload
    return f"{direction.upper()} {body.hex(' ').upper()} {(sum(body) & 0xFF):02X}"


def _isotp_frames(direction: str, can_id: int, payload: bytes) -> list[str]:
    """Build private synthetic ISO-TP frames; no OBD service is encoded."""
    if not payload or len(payload) > 4095:
        raise ValueError("synthetic ISO-TP payload must be between 1 and 4095 bytes")
    frames: list[bytes] = []
    if len(payload) <= 7:
        frames.append(bytes((len(payload),)) + payload)
    else:
        frames.append(bytes((0x10 | ((len(payload) >> 8) & 0x0F), len(payload) & 0xFF)) + payload[:6])
        sequence = 1
        offset = 6
        while offset < len(payload):
            frames.append(bytes((0x20 | (sequence & 0x0F),)) + payload[offset : offset + 7])
            sequence += 1
            offset += 7
    return [
        f"{direction.upper()} {can_id:03X}#{frame.hex().upper().ljust(16, '0')}"
        for frame in frames
    ]


class SyntheticKdsLab:
    """In-memory ECU state machine; it has no physical side effect."""

    def __init__(self, image: SyntheticImage | None = None) -> None:
        if image is not None and not isinstance(image, SyntheticImage):
            raise TypeError("synthetic lab image must be a SyntheticImage")
        self._image = image or SyntheticImage.stock()
        self.connected = False
        self._state = "disconnected"
        self._seed: bytes | None = None
        self._staging: bytearray | None = None
        self._write_count = 0

    @property
    def image(self) -> SyntheticImage:
        return self._image

    @property
    def state(self) -> str:
        return self._state

    @property
    def write_count(self) -> int:
        return self._write_count

    def connect(self, transport: str = "in-memory") -> None:
        """Enter the lab session; every non-memory transport is rejected."""
        if transport != "in-memory":
            raise PhysicalTransportRejected(
                "synthetic-kds-lab accepts only the in-memory transport; physical access is disabled"
            )
        self.connected = True
        self._state = "default"
        self._seed = None
        self._staging = None
        self._write_count = 0

    def disconnect(self) -> None:
        if self._state in {"programming", "synthetic-bootloader"}:
            raise RuntimeError("cannot disconnect during an active synthetic programming state")
        self.connected = False
        self._state = "disconnected"
        self._seed = None
        self._staging = None

    def _require_connected(self) -> None:
        if not self.connected or self._state == "disconnected":
            raise RuntimeError("synthetic lab is disconnected")

    @staticmethod
    def _bounded_request(offset: int, length: int, *, maximum: int) -> None:
        if isinstance(offset, bool) or isinstance(length, bool):
            raise ValueError("synthetic offsets and lengths must be integers")
        if not isinstance(offset, int) or not isinstance(length, int):
            raise ValueError("synthetic offsets and lengths must be integers")
        if offset < 0 or length <= 0 or length > maximum or offset + length > IMAGE_SIZE:
            raise ValueError(f"synthetic memory request must fit within {maximum} bytes")

    def read_memory(self, offset: int, length: int) -> bytes:
        """Read a bounded slice from the committed in-memory image."""
        self._require_connected()
        self._bounded_request(offset, length, maximum=MAX_READ_BYTES)
        return self._image.data[offset : offset + length]

    def read_calibration(self) -> bytes:
        """Read the committed image through bounded in-memory requests."""
        self._require_connected()
        chunks = [
            self.read_memory(offset, min(MAX_READ_BYTES, IMAGE_SIZE - offset))
            for offset in range(0, IMAGE_SIZE, MAX_READ_BYTES)
        ]
        return b"".join(chunks)

    def read_synthetic_full_firmware_dump(self) -> bytes:
        """Return the complete invented image; never a real ECU firmware dump."""
        return self.read_calibration()

    def request_seed(self) -> bytes:
        """Issue an invented four-byte challenge; not Kawasaki SecurityAccess."""
        self._require_connected()
        if self._state != "default":
            raise SyntheticSecurityError("synthetic seed is available only in the default state")
        self._seed = hashlib.sha256(
            SECURITY_DOMAIN + b" seed " + bytes.fromhex(self._image.sha256)
        ).digest()[:4]
        return self._seed

    def unlock(self, seed: bytes, key: bytes) -> dict[str, Any]:
        """Accept only the invented key for the most recent synthetic seed."""
        self._require_connected()
        if self._state != "default" or self._seed is None:
            raise SyntheticSecurityError("request a synthetic seed before unlocking")
        if (
            not isinstance(seed, bytes)
            or not isinstance(key, bytes)
            or seed != self._seed
            or not hmac.compare_digest(key, synthetic_security_key(self._seed))
        ):
            raise SyntheticSecurityError("synthetic security key rejected")
        self._state = "unlocked"
        return {"synthetic_only": True, "unlocked": True, "oem_evidence": False}

    @staticmethod
    def _in_writable_range(offset: int, length: int) -> bool:
        return any(start <= offset and offset + length <= end for start, end in WRITABLE_RANGES)

    def begin_programming(self) -> None:
        self._require_connected()
        if self._state != "unlocked":
            raise SyntheticSecurityError("synthetic programming requires the invented unlock state")
        self._staging = bytearray(self._image.data)
        self._write_count = 0
        self._state = "programming"

    def erase_region(self, offset: int, length: int) -> None:
        """Erase only the invented calibration span in the staging image."""
        self._require_connected()
        if self._state != "programming" or self._staging is None:
            raise RuntimeError("synthetic erase requires programming state")
        if not (CALIBRATION_START <= offset and offset + length <= CALIBRATION_END):
            raise ValueError("synthetic erase is limited to the calibration span")
        self._bounded_request(offset, length, maximum=IMAGE_SIZE)
        self._staging[offset : offset + length] = b"\xFF" * length

    def write_chunk(self, offset: int, data: bytes) -> dict[str, Any]:
        """Write one bounded chunk to staging, never to a physical target."""
        self._require_connected()
        if self._state != "programming" or self._staging is None:
            raise RuntimeError("synthetic write requires programming state")
        if not isinstance(offset, int) or isinstance(offset, bool):
            raise ValueError("synthetic write offset must be an integer")
        if not isinstance(data, bytes) or not data:
            raise ValueError("synthetic write data must be non-empty bytes")
        if len(data) > MAX_WRITE_BYTES or not self._in_writable_range(offset, len(data)):
            raise ValueError("synthetic write is outside a permitted bounded range")
        self._staging[offset : offset + len(data)] = data
        self._write_count += 1
        return {
            "synthetic_only": True,
            "offset": offset,
            "length": len(data),
            "write_index": self._write_count,
            "device_write": False,
        }

    def read_staged_memory(self, offset: int, length: int) -> bytes:
        """Read staging for simulator verification, with the same read bound."""
        self._require_connected()
        if self._state != "programming" or self._staging is None:
            raise RuntimeError("synthetic staging is unavailable outside programming state")
        self._bounded_request(offset, length, maximum=MAX_READ_BYTES)
        return bytes(self._staging[offset : offset + length])

    def verify_staged(self, expected_sha256: str) -> dict[str, Any]:
        self._require_connected()
        if self._state != "programming" or self._staging is None:
            raise RuntimeError("synthetic staging is unavailable outside programming state")
        data = bytes(self._staging)
        validation = validate_image(data)
        digest = _sha256(data)
        matches_expected = _is_sha256_text(expected_sha256) and hmac.compare_digest(
            digest, expected_sha256
        )
        return {
            "synthetic_only": True,
            "valid_image": validation["ok"],
            "validation_errors": validation["errors"],
            "sha256": digest,
            "matches_expected": matches_expected,
            "device_write": False,
        }

    def commit(self, expected_sha256: str) -> dict[str, Any]:
        verification = self.verify_staged(expected_sha256)
        if not verification["valid_image"] or not verification["matches_expected"]:
            raise ValueError("synthetic staged image failed checksum or digest admission")
        assert self._staging is not None
        before = self._image.sha256
        self._image = SyntheticImage.from_bytes(bytes(self._staging))
        self._staging = None
        self._seed = None
        self._state = "default"
        return {
            "synthetic_only": True,
            "status": "committed",
            "before_sha256": before,
            "after_sha256": self._image.sha256,
            "device_write": False,
        }

    def interrupt_programming(self) -> dict[str, Any]:
        self._require_connected()
        if self._state != "programming":
            raise RuntimeError("synthetic programming is not active")
        self._state = "interrupted"
        return {
            "synthetic_only": True,
            "status": "interrupted",
            "committed_sha256": self._image.sha256,
            "staged_write_count": self._write_count,
            "device_write": False,
        }

    def recover(self) -> dict[str, Any]:
        """Discard staging after interruption; committed image remains unchanged."""
        self._require_connected()
        if self._state != "interrupted":
            raise RuntimeError("synthetic recovery requires an interrupted programming session")
        self._staging = None
        self._seed = None
        self._state = "default"
        return {
            "synthetic_only": True,
            "status": "recovered",
            "image_sha256": self._image.sha256,
            "device_write": False,
        }

    def program_image(self, image: SyntheticImage, *, interrupt_after_chunks: int | None = None) -> dict[str, Any]:
        """Exercise the complete invented unlock/erase/write/verify path."""
        if not isinstance(image, SyntheticImage):
            raise TypeError("synthetic program target must be a SyntheticImage")
        if interrupt_after_chunks is not None and (
            isinstance(interrupt_after_chunks, bool)
            or not isinstance(interrupt_after_chunks, int)
            or interrupt_after_chunks <= 0
        ):
            raise ValueError("interrupt_after_chunks must be a positive integer or None")
        if not validate_image(image.data)["ok"]:
            raise ValueError("refusing invalid synthetic image")
        self._require_connected()
        if self._state != "default":
            raise RuntimeError("synthetic programming starts from the default state")
        seed = self.request_seed()
        self.unlock(seed, synthetic_security_key(seed))
        self.begin_programming()
        try:
            self.erase_region(CALIBRATION_START, CALIBRATION_END - CALIBRATION_START)
            for start, end in WRITABLE_RANGES:
                for offset in range(start, end, MAX_WRITE_BYTES):
                    length = min(MAX_WRITE_BYTES, end - offset)
                    self.write_chunk(offset, image.data[offset : offset + length])
                    if interrupt_after_chunks is not None and self._write_count >= interrupt_after_chunks:
                        return self.interrupt_programming()
            verification = self.verify_staged(image.sha256)
            if not verification["valid_image"] or not verification["matches_expected"]:
                raise ValueError("synthetic staged image failed admission")
            result = self.commit(image.sha256)
            result.update({
                "security": "synthetic-sha256-truncated-key",
                "chunks": self._write_count,
                "readback": self.readback_verify(image),
            })
            return result
        except Exception:
            if self._state == "programming":
                self.interrupt_programming()
            raise

    def readback_verify(self, expected: SyntheticImage) -> dict[str, Any]:
        self._require_connected()
        actual = self.read_calibration()
        return {
            "synthetic_only": True,
            "matches": hmac.compare_digest(actual, expected.data),
            "sha256": _sha256(actual),
            "device_write": False,
        }

    def write_in_memory(self, image: SyntheticImage) -> dict[str, Any]:
        """Compatibility alias for the full synthetic state-machine write."""
        return self.program_image(image)

    def capture(self, *, plan_sha256: str = "") -> str:
        """Return a deterministic, non-replayable provenance fixture."""
        self._require_connected()
        plan_hash = plan_sha256 or "0" * 64
        if not _is_sha256_text(plan_hash):
            raise ValueError("synthetic plan hash must be a SHA-256 hex string")
        lines = [
            _frame("tx", b"\xF0\x01"),
            _frame("rx", b"\xF1\x01SYNTHETIC-KDS-LAB"),
            _frame("tx", b"\xF0\x02"),
            _frame("rx", b"\xF1\x02" + bytes.fromhex(self._image.sha256)),
            _frame("tx", b"\xF0\x03"),
            _frame("rx", b"\xF1\x03" + bytes.fromhex(plan_hash)),
        ]
        return "\n".join(lines) + "\n"


class SyntheticPrivateCanLab(SyntheticKdsLab):
    """Shared in-memory programming surfaces for private CAN fixtures."""

    def program_synthetic_dcan(
        self,
        image: SyntheticImage,
        *,
        interrupt_after_chunks: int | None = None,
    ) -> dict[str, Any]:
        """Exercise an invented D-CAN-like write label entirely in memory."""
        result = self.program_image(image, interrupt_after_chunks=interrupt_after_chunks)
        result.update({
            "protocol": "invented-dcan-programming",
            "transport": "in-memory synthetic D-CAN shape",
            "physical_transport": False,
        })
        return result

    def enter_synthetic_boot_mode(self) -> dict[str, Any]:
        """Enter an invented bootloader state; no boot pin or ECU is touched."""
        self._require_connected()
        if self._state != "default":
            raise RuntimeError("synthetic boot mode requires the default state")
        self._state = "synthetic-bootloader"
        return {
            "synthetic_only": True,
            "status": "bootloader-entered",
            "protocol": "invented-boot-mode",
            "physical_transport": False,
            "device_write": False,
        }

    def boot_mode_read(self, offset: int, length: int) -> bytes:
        """Read a bounded slice while in the invented bootloader state."""
        self._require_connected()
        if self._state != "synthetic-bootloader":
            raise RuntimeError("synthetic bootloader is not active")
        return self.read_memory(offset, length)

    def program_synthetic_boot_mode(
        self,
        image: SyntheticImage,
        *,
        interrupt_after_chunks: int | None = None,
    ) -> dict[str, Any]:
        """Program through the invented bootloader using only the in-memory image."""
        self._require_connected()
        if self._state != "synthetic-bootloader":
            raise RuntimeError("synthetic bootloader is not active")
        self._state = "default"
        result = self.program_image(image, interrupt_after_chunks=interrupt_after_chunks)
        result.update({
            "protocol": "invented-boot-mode",
            "physical_transport": False,
        })
        return result

    def leave_synthetic_boot_mode(self) -> dict[str, Any]:
        self._require_connected()
        if self._state != "synthetic-bootloader":
            raise RuntimeError("synthetic bootloader is not active")
        self._state = "default"
        return {
            "synthetic_only": True,
            "status": "bootloader-left",
            "physical_transport": False,
            "device_write": False,
        }


class SyntheticNinja650ObdLab(SyntheticPrivateCanLab):
    """Ninja 650-shaped CAN/ISO-TP fixture using private synthetic services."""

    def capture(self, *, plan_sha256: str = "") -> str:
        self._require_connected()
        plan_hash = plan_sha256 or "0" * 64
        if not _is_sha256_text(plan_hash):
            raise ValueError("synthetic plan hash must be a SHA-256 hex string")
        transactions = (
            (b"\xF0\x01", b"\xF1\x01SYNTHETIC-NINJA650-LAB"),
            (b"\xF0\x02", b"\xF1\x02" + bytes.fromhex(self._image.sha256)),
            (b"\xF0\x03", b"\xF1\x03" + bytes.fromhex(plan_hash)),
        )
        lines: list[str] = []
        for request, response in transactions:
            lines.extend(_isotp_frames("tx", 0x7E0, request))
            lines.extend(_isotp_frames("rx", 0x7E8, response))
        return "\n".join(lines) + "\n"


class SyntheticZ650CanLab(SyntheticPrivateCanLab):
    """Z650/Z650RS-shaped private CAN fixture with no OBD semantics."""

    def capture(self, *, plan_sha256: str = "") -> str:
        self._require_connected()
        plan_hash = plan_sha256 or "0" * 64
        if not _is_sha256_text(plan_hash):
            raise ValueError("synthetic plan hash must be a SHA-256 hex string")
        transactions = (
            (b"\xF0\x01", b"\xF1\x01SYNTHETIC-Z650-LAB"),
            (b"\xF0\x02", b"\xF1\x02" + bytes.fromhex(self._image.sha256)),
            (b"\xF0\x03", b"\xF1\x03" + bytes.fromhex(plan_hash)),
        )
        lines: list[str] = []
        for request, response in transactions:
            lines.extend(_isotp_frames("tx", 0x6A0, request))
            lines.extend(_isotp_frames("rx", 0x6A8, response))
        return "\n".join(lines) + "\n"


class SyntheticZx6rCanLab(SyntheticPrivateCanLab):
    """ZX-6R/636-shaped private CAN fixture with no OBD semantics."""

    def capture(self, *, plan_sha256: str = "") -> str:
        self._require_connected()
        plan_hash = plan_sha256 or "0" * 64
        if not _is_sha256_text(plan_hash):
            raise ValueError("synthetic plan hash must be a SHA-256 hex string")
        transactions = (
            (b"\xF0\x01", b"\xF1\x01SYNTHETIC-ZX6R-LAB"),
            (b"\xF0\x02", b"\xF1\x02" + bytes.fromhex(self._image.sha256)),
            (b"\xF0\x03", b"\xF1\x03" + bytes.fromhex(plan_hash)),
        )
        lines: list[str] = []
        for request, response in transactions:
            lines.extend(_isotp_frames("tx", 0x6B0, request))
            lines.extend(_isotp_frames("rx", 0x6B8, response))
        return "\n".join(lines) + "\n"


class SyntheticNinja7KwpLab(SyntheticPrivateCanLab):
    """Ninja 7-shaped private CAN fixture with no KWP semantics."""

    def capture(self, *, plan_sha256: str = "") -> str:
        self._require_connected()
        plan_hash = plan_sha256 or "0" * 64
        if not _is_sha256_text(plan_hash):
            raise ValueError("synthetic plan hash must be a SHA-256 hex string")
        transactions = (
            (b"\xF0\x01", b"\xF1\x01SYNTHETIC-NINJA7-LAB"),
            (b"\xF0\x02", b"\xF1\x02" + bytes.fromhex(self._image.sha256)),
            (b"\xF0\x03", b"\xF1\x03" + bytes.fromhex(plan_hash)),
        )
        lines: list[str] = []
        for request, response in transactions:
            lines.extend(_isotp_frames("tx", 0x6C0, request))
            lines.extend(_isotp_frames("rx", 0x6C8, response))
        return "\n".join(lines) + "\n"


class SyntheticConcours14CanLab(SyntheticPrivateCanLab):
    """Concours-shaped private CAN fixture with no KDS3 or Kawasaki semantics."""

    def capture(self, *, plan_sha256: str = "") -> str:
        self._require_connected()
        plan_hash = plan_sha256 or "0" * 64
        if not _is_sha256_text(plan_hash):
            raise ValueError("synthetic plan hash must be a SHA-256 hex string")
        transactions = (
            (b"\xF0\x01", b"\xF1\x01SYNTHETIC-CONCOURS14-LAB"),
            (b"\xF0\x02", b"\xF1\x02" + bytes.fromhex(self._image.sha256)),
            (b"\xF0\x03", b"\xF1\x03" + bytes.fromhex(plan_hash)),
        )
        lines: list[str] = []
        for request, response in transactions:
            lines.extend(_isotp_frames("tx", 0x6D0, request))
            lines.extend(_isotp_frames("rx", 0x6D8, response))
        return "\n".join(lines) + "\n"


class SyntheticPrivateKlineLab(SyntheticKdsLab):
    """Shared in-memory base for private addressed K-Line fixtures."""

    context_key: str
    identity_label: bytes

    def capture(self, *, plan_sha256: str = "") -> str:
        self._require_connected()
        plan_hash = plan_sha256 or "0" * 64
        if not _is_sha256_text(plan_hash):
            raise ValueError("synthetic plan hash must be a SHA-256 hex string")
        addresses = SYNTHETIC_FAMILY_CONTEXTS[self.context_key]["invented_kline_addresses"]
        ecu_address = int(addresses["ecu"], 16)
        tester_address = int(addresses["tester"], 16)
        transactions = (
            (b"\xF0\x01", b"\xF1\x01" + self.identity_label),
            (b"\xF0\x02", b"\xF1\x02" + bytes.fromhex(self._image.sha256)),
            (b"\xF0\x03", b"\xF1\x03" + bytes.fromhex(plan_hash)),
        )
        lines: list[str] = []
        for request, response in transactions:
            lines.append(
                _frame(
                    "tx",
                    request,
                    ecu_address=ecu_address,
                    tester_address=tester_address,
                )
            )
            lines.append(
                _frame(
                    "rx",
                    response,
                    ecu_address=ecu_address,
                    tester_address=tester_address,
                )
            )
        return "\n".join(lines) + "\n"


class SyntheticW230KlineLab(SyntheticPrivateKlineLab):
    """W230-shaped private addressed K-Line fixture with no W230 semantics."""

    context_key = "w230-2024-26"
    identity_label = b"SYNTHETIC-W230-LAB"


class SyntheticEr6nKlineLab(SyntheticPrivateKlineLab):
    """ER-6n-shaped private addressed K-Line fixture with no ER-6n semantics."""

    context_key = "er6n-2006"
    identity_label = b"SYNTHETIC-ER6N-LAB"


class SyntheticVersysKlineLab(SyntheticPrivateKlineLab):
    """Versys-shaped private addressed K-Line fixture with no Versys semantics."""

    context_key = "versys-650-2012"
    identity_label = b"SYNTHETIC-VERSYS-LAB"


class SyntheticZ1000sxKlineLab(SyntheticPrivateKlineLab):
    """Z1000SX-shaped private addressed K-Line fixture with no Z1000SX semantics."""

    context_key = "z1000sx-2013"
    identity_label = b"SYNTHETIC-Z1000SX-LAB"


def build_plan(changes: Iterable[dict[str, Any]], source: SyntheticImage | None = None) -> dict[str, Any]:
    original = source or SyntheticImage.stock()
    requested = [dict(change) for change in changes]
    candidate, applied = original.edit(requested)
    body = {
        "schema": SCHEMA,
        "synthetic_only": True,
        "source_sha256": original.sha256,
        "output_sha256": candidate.sha256,
        "requested_changes": requested,
        "changes": applied,
        "checksum": validate_image(candidate.data)["checksum"],
        "device_write": False,
    }
    plan_hash = _sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode())
    return {**body, "plan_sha256": plan_hash, "image": candidate}


def validate_bundle(root: str | Path) -> dict[str, Any]:
    """Admit a generated bundle only when all hashes and synthetic gates agree."""
    directory = Path(root).expanduser()
    errors: list[str] = []
    if not directory.is_dir():
        return {
            "ok": False,
            "synthetic_only": True,
            "root": str(directory),
            "errors": [f"fixture directory does not exist: {directory}"],
        }
    paths = {name: directory / name for name in ARTIFACT_FILES}
    for name, path in paths.items():
        if not path.is_file():
            errors.append(f"missing fixture artifact: {name}")
    if errors:
        return {"ok": False, "synthetic_only": True, "root": str(directory), "errors": errors}

    try:
        content = {name: paths[name].read_bytes() for name in CONTENT_ARTIFACT_FILES}
    except OSError as exc:
        return {
            "ok": False,
            "synthetic_only": True,
            "root": str(directory),
            "errors": [f"fixture artifact read failed: {exc}"],
        }
    try:
        stock = SyntheticImage.from_bytes(content["stock.bin"])
    except (UnicodeError, ValueError) as exc:
        return {
            "ok": False,
            "synthetic_only": True,
            "root": str(directory),
            "errors": [f"stock.bin admission failed: {exc}"],
        }
    try:
        tuned = SyntheticImage.from_bytes(content["tuned.bin"])
    except (UnicodeError, ValueError) as exc:
        return {
            "ok": False,
            "synthetic_only": True,
            "root": str(directory),
            "errors": [f"tuned.bin admission failed: {exc}"],
        }
    try:
        definition_payload = json.loads(content["definition.json"].decode("utf-8"))
        manifest = json.loads(paths["manifest.json"].read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError, json.JSONDecodeError) as exc:
        return {
            "ok": False,
            "synthetic_only": True,
            "root": str(directory),
            "errors": [f"JSON artifact admission failed: {exc}"],
        }

    if not isinstance(definition_payload, dict) or not isinstance(manifest, dict):
        return {
            "ok": False,
            "synthetic_only": True,
            "root": str(directory),
            "errors": ["definition and manifest must be JSON objects"],
        }

    file_hashes = {name: _sha256(data) for name, data in content.items()}
    if definition_payload.get("schema") != SCHEMA or definition_payload.get("synthetic_only") is not True:
        errors.append("definition is not the expected synthetic schema")
    profile = definition_payload.get("profile", {})
    if not isinstance(profile, dict):
        errors.append("definition profile is not an object")
        profile = {}
    session = profile.get("session", {})
    if not isinstance(session, dict):
        errors.append("definition session is not an object")
        session = {}
    research_context = definition_payload.get("research_context")
    expected_profile_id = "synthetic-kds-lab"
    expected_capture_lane = "synthetic-kds-lab"
    expected_context: dict[str, Any] | None = None
    if research_context is not None:
        if isinstance(research_context, dict):
            expected_context = next(
                (
                    context
                    for context in SYNTHETIC_FAMILY_CONTEXTS.values()
                    if context.get("id") == research_context.get("id")
                ),
                None,
            )
        if expected_context is None:
            errors.append("definition research context is not a recognized synthetic context")
        else:
            expected_profile_id = str(expected_context["profile_id"])
            expected_capture_lane = str(expected_context["capture_lane"])
            for key in ("source_url", "source_commit", "source_hashes"):
                if key in expected_context and research_context.get(key) != expected_context[key]:
                    errors.append(f"definition research receipt does not match {key}")
            source_hashes = research_context.get("source_hashes")
            if source_hashes is not None and (
                not isinstance(source_hashes, dict)
                or not source_hashes
                or not all(_is_sha256_text(value) for value in source_hashes.values())
            ):
                errors.append("definition research receipt has invalid source hashes")
    if (
        profile.get("id") != expected_profile_id
        or profile.get("vehicle_mapping") != []
        or session.get("physical_supported") is not False
        or session.get("simulator_supported") is not True
    ):
        errors.append("definition profile does not preserve the synthetic-only session gates")
    if definition_payload.get("capture_lane") != expected_capture_lane:
        errors.append("definition capture lane does not match its synthetic context")
    provenance = definition_payload.get("provenance", {})
    if not isinstance(provenance, dict) or provenance.get("oem_calibration_evidence") is not False:
        errors.append("definition does not explicitly reject OEM calibration provenance")
    if research_context is not None and (
        not isinstance(research_context, dict)
        or research_context.get("real_fitment") is not False
        or research_context.get("oem_calibration_evidence") is not False
    ):
        errors.append("family context does not preserve synthetic-only fitment and provenance gates")

    capabilities = definition_payload.get("capabilities", {})
    if not isinstance(capabilities, dict):
        errors.append("definition capabilities are not an object")
    else:
        exposed_physical = [
            name for name in PHYSICAL_CAPABILITY_FLAGS if capabilities.get(name) is not False
        ]
        if exposed_physical:
            errors.append(
                "definition exposes a physical capability: " + ", ".join(exposed_physical)
            )
        if capabilities.get("offline_calibration_edit") is not True:
            errors.append("definition does not preserve offline-only calibration editing")
        if any(name in capabilities for name in ("physical_supported", "simulator_supported")):
            errors.append("definition mixes session gates into the capability boundary")

    if expected_context is not None:
        protocol = definition_payload.get("protocol", {})
        expected_ids = expected_context.get("invented_arbitration_ids")
        expected_addresses = expected_context.get("invented_kline_addresses")
        if not isinstance(protocol, dict):
            errors.append("definition private protocol is not an object")
        elif expected_ids is not None and (
            protocol.get("transport") != "in-memory only"
            or protocol.get("private_services") != SYNTHETIC_PRIVATE_SERVICES
            or protocol.get("invented_arbitration_ids") != expected_ids
            or protocol.get("oem_evidence") is not False
        ):
            errors.append("definition private CAN protocol is not the expected synthetic-only contract")
        elif expected_addresses is not None and (
            protocol.get("frame") != "invented addressed K-Line text fixture"
            or protocol.get("transport") != "in-memory only"
            or protocol.get("private_services") != SYNTHETIC_PRIVATE_SERVICES
            or protocol.get("invented_kline_addresses") != expected_addresses
            or protocol.get("oem_evidence") is not False
        ):
            errors.append("definition private K-Line protocol is not the expected synthetic-only contract")
        elif expected_ids is None and expected_addresses is None:
            errors.append("definition research context has no private transport contract")

    if manifest.get("schema") != SCHEMA or manifest.get("synthetic_only") is not True:
        errors.append("manifest is not the expected synthetic schema")
    if manifest.get("capture_lane") != definition_payload.get("capture_lane"):
        errors.append("manifest capture lane does not match the definition")
    if manifest.get("device_write") is not False:
        errors.append("manifest does not prove device_write is false")
    declared_artifacts = manifest.get("artifacts")
    if not isinstance(declared_artifacts, dict):
        errors.append("manifest is missing content artifact hashes")
    else:
        for name, digest in file_hashes.items():
            if declared_artifacts.get(name) != digest:
                errors.append(f"manifest hash mismatch for {name}")

    plan = manifest.get("plan")
    if not isinstance(plan, dict):
        errors.append("manifest is missing the synthetic build plan")
    else:
        if plan.get("source_sha256") != stock.sha256:
            errors.append("plan source hash does not match stock.bin")
        if plan.get("output_sha256") != tuned.sha256:
            errors.append("plan output hash does not match tuned.bin")
        declared_plan_hash = plan.get("plan_sha256")
        plan_body = {key: value for key, value in plan.items() if key != "plan_sha256"}
        if not _is_sha256_text(declared_plan_hash) or _sha256(
            json.dumps(plan_body, sort_keys=True, separators=(",", ":")).encode()
        ) != declared_plan_hash:
            errors.append("synthetic plan hash is invalid")

    capture_hash = _sha256(content["capture.txt"])
    if manifest.get("capture_sha256") != capture_hash:
        errors.append("manifest capture hash does not match capture.txt")
    program = manifest.get("program")
    readback = program.get("readback", {}) if isinstance(program, dict) else {}
    if not isinstance(readback, dict):
        readback = {}
    if (
        not isinstance(program, dict)
        or program.get("status") != "committed"
        or program.get("after_sha256") != tuned.sha256
        or program.get("device_write") is not False
        or readback.get("matches") is not True
    ):
        errors.append("manifest program/readback admission is incomplete or not simulator-only")
    render = manifest.get("render")
    if not isinstance(render, dict) or render.get("image_sha256") != tuned.sha256:
        errors.append("manifest render does not match tuned.bin")
    return {
        "ok": not errors,
        "synthetic_only": True,
        "root": str(directory),
        "errors": errors,
        "artifacts": file_hashes,
        "stock_sha256": stock.sha256,
        "tuned_sha256": tuned.sha256,
        "capture_sha256": capture_hash,
    }


def _write_new(path: Path, content: bytes | str) -> None:
    if path.exists():
        raise ValueError(f"refusing to overwrite existing synthetic output: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(content, str):
        path.write_text(content, encoding="utf-8")
    else:
        path.write_bytes(content)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate or verify an invented Kawasaki-shaped ECU lab fixture.")
    output_group = parser.add_mutually_exclusive_group()
    output_group.add_argument("--output-dir", type=Path, help="write new fixture files under this directory")
    output_group.add_argument("--verify-dir", type=Path, help="admit an existing generated fixture directory")
    parser.add_argument(
        "--family-context",
        choices=tuple(SYNTHETIC_FAMILY_CONTEXTS),
        help="optional research-shaped label; it never adds fitment or OEM evidence",
    )
    args = parser.parse_args(argv)
    try:
        if args.verify_dir is not None:
            report = validate_bundle(args.verify_dir)
            json.dump(report, sys.stdout, indent=2, sort_keys=True)
            sys.stdout.write("\n")
            return 0 if report["ok"] else 2

        plan = build_plan([
            {"map": "lab_fuel_like_table", "row": 1, "col": 2, "expected_raw": 112, "value": 119},
            {"map": "lab_ignition_like_table", "row": 2, "col": 1, "expected_raw": -7, "value": -5},
            {"map": "lab_limiter", "row": 0, "col": 0, "expected_raw": 11000, "value": 11200},
        ])
        definition_payload = definition(args.family_context)
        lab = (
            SyntheticNinja650ObdLab()
            if args.family_context == "ninja650-ex650"
            else SyntheticZ650CanLab()
            if args.family_context == "z650-zr650"
            else SyntheticZx6rCanLab()
            if args.family_context == "zx6r-636"
            else SyntheticNinja7KwpLab()
            if args.family_context == "ninja7-hybrid"
            else SyntheticW230KlineLab()
            if args.family_context == "w230-2024-26"
            else SyntheticEr6nKlineLab()
            if args.family_context == "er6n-2006"
            else SyntheticVersysKlineLab()
            if args.family_context == "versys-650-2012"
            else SyntheticZ1000sxKlineLab()
            if args.family_context == "z1000sx-2013"
            else SyntheticConcours14CanLab()
            if args.family_context == "concours14-2011"
            else SyntheticKdsLab()
        )
        lab.connect()
        program = lab.program_image(plan["image"])
        capture = lab.capture(plan_sha256=plan["plan_sha256"])
        result = {
            "schema": SCHEMA,
            "synthetic_only": True,
            "definition": definition_payload,
            "plan": {key: value for key, value in plan.items() if key != "image"},
            "program": program,
            "render": lab.image.render(),
            "capture_lane": definition_payload["capture_lane"],
            "capture_sha256": _sha256(capture.encode()),
            "device_write": False,
        }
        if args.output_dir is not None:
            root = args.output_dir.expanduser()
            definition_text = json.dumps(definition_payload, indent=2, sort_keys=True) + "\n"
            content = {
                "stock.bin": stock_image(),
                "tuned.bin": plan["image"].data,
                "capture.txt": capture.encode("utf-8"),
                "definition.json": definition_text.encode("utf-8"),
            }
            for name, payload in content.items():
                _write_new(root / name, payload)
            result["artifacts"] = {name: _sha256(payload) for name, payload in content.items()}
            _write_new(root / "manifest.json", json.dumps(result, indent=2, sort_keys=True) + "\n")
            admission = validate_bundle(root)
            if not admission["ok"]:
                raise ValueError("generated synthetic bundle failed admission: " + "; ".join(admission["errors"]))
            result["bundle_admission"] = admission
            result["output_dir"] = str(root)
        json.dump(result, sys.stdout, indent=2, sort_keys=True, default=str)
        sys.stdout.write("\n")
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
