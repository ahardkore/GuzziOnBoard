"""CFMoto 450MT / Ibex 450 CAN broadcast decoder and read-only UDS DTC metadata.

Offline, receive-only decoder for the 500 kbit/s 11-bit CAN broadcast frames
documented in ``embeduin/450mt_dbc`` (commit
``09a43897960914b507a4c73f7f13677df6acec6c``, 2026-11-12; repository declares
no license file — treated as open per ``docs/EXTERNAL_MOTORCYCLE_RESEARCH.md``,
facts reimplemented and cited, ``450mt.dbc`` not vendored) and the companion
write-up ``https://habr.com/ru/articles/1092146/`` (2026-11-12).

Observed by the source author on a single 2026MY CFMoto 450MT (Ibex 450) via
the under-seat 16-pin OBD-II connector (pin 6 CAN-H, pin 14 CAN-L, 500 kbit/s).
Three modules share the bus: ``ECU``, ``ABS``, and ``CLU`` (instrument cluster;
an optional T-Box telematics unit was not fitted on the test motorcycle).

All decoded signals are **candidate** values from community reverse engineering;
they do not identify a motorcycle, establish fitment for other model years or
CFMoto models, or certify safety measurements. Passive decode only: no CAN
transmit/replay, no UDS SecurityAccess (``0x27``) or seed-key handling, and no
``WriteDataByIdentifier`` (``0x2E``) support is implemented here.

Notes on specific frames:
* ``0x110``, ``0x111``, ``0x120``, ``0x123``, ``0x12B``, ``0x12F`` carry a
  4-bit rolling counter and an 8-bit checksum byte. The companion article notes
  SAE J1850 CRC-8 in prose without publishing a complete byte-range/XOR-out
  specification or raw captured frame vectors in ``450mt.dbc``, so the raw
  checksum byte is reported without claiming verification.
* ``0x251`` carries cluster-to-ABS disable-request flags observed passively;
  this module never transmits it.
* ``0x30E`` carries TPMS telemetry; the source notes it was only broadcast after
  optional TPMS sensors were enabled and paired on the cluster.
* ``0x2F3`` and ``0x402`` are present in ``450mt.dbc`` with no defined signals
  and are reported as ``observed_undecoded``. The companion article's fuse-pull
  table also mentions ``0x321`` (CLU, 8 bytes, 500 ms, undecoded), which is
  omitted from ``450mt.dbc`` and therefore not listed in ``FRAME_LENGTHS``.
"""
from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .canlog import CanFrame

PROFILE = "cfmoto_450mt_can_broadcast"
BITRATE = 500000
MAX_EVENTS = 200

#: Source-reported 11-bit DLC-8 frames from ``450mt.dbc`` (14 ``BO_`` entries:
#: 12 decoded carrying 50 signals, plus 2 observed-undecoded).
FRAME_LENGTHS: dict[int, int] = {
    0x110: 8,  # ECU, 10 ms
    0x111: 8,  # ECU, 10 ms
    0x120: 8,  # CLU, 20 ms
    0x123: 8,  # ECU, 20 ms
    0x12B: 8,  # ABS, 10 ms
    0x12F: 8,  # ABS, 20 ms
    0x151: 8,  # CLU, 50 ms
    0x153: 8,  # CLU, 50 ms
    0x154: 8,  # CLU, 50 ms
    0x163: 8,  # CLU, 50 ms
    0x251: 8,  # CLU, 100 ms (passive decode only)
    0x2F3: 8,  # CLU, 200 ms (observed, undecoded)
    0x30E: 8,  # CLU, 500 ms (TPMS when enabled/paired)
    0x402: 8,  # CLU, 1000 ms (observed, undecoded)
}

FRAME_SENDERS: dict[int, str] = {
    0x110: "ECU",
    0x111: "ECU",
    0x120: "CLU",
    0x123: "ECU",
    0x12B: "ABS",
    0x12F: "ABS",
    0x151: "CLU",
    0x153: "CLU",
    0x154: "CLU",
    0x163: "CLU",
    0x251: "CLU",
    0x2F3: "CLU",
    0x30E: "CLU",
    0x402: "CLU",
}

FRAME_CYCLE_MS: dict[int, int] = {
    0x110: 10,
    0x111: 10,
    0x120: 20,
    0x123: 20,
    0x12B: 10,
    0x12F: 20,
    0x151: 50,
    0x153: 50,
    0x154: 50,
    0x163: 50,
    0x251: 100,
    0x2F3: 200,
    0x30E: 500,
    0x402: 1000,
}

#: Source-reported 11-bit UDS (ISO 15765-2 / ISO 14229) physical addressing
#: pairs from the companion article (read-only reference metadata only).
UDS_MODULES: dict[str, dict[str, Any]] = {
    "ECU": {
        "tx_id": 0x7E0,
        "rx_id": 0x7E8,
        "note": "Source reports standard OBD-II/UDS access on 0x7E0/0x7E8.",
    },
    "ABS": {
        "tx_id": 0x7E1,
        "rx_id": 0x7E9,
        "note": "Source observed UDS 0x19 02 (may answer 0x7F 19 78 ResponsePending first).",
    },
    "CLU": {
        "tx_id": 0x714,
        "rx_id": 0x794,
        "note": "Instrument cluster; source observed UDS 0x19 02.",
    },
}

#: Source-reported cluster DTC labels (3-byte ISO 15031-6 + FTB, Habr 1092146).
CLUSTER_DTC_DESCRIPTIONS: dict[str, str] = {
    "B110011": "SWC Up key short to GND",
    "B111011": "SWC Down key short to GND",
    "B111716": "Vehicle power supply voltage below threshold",
    "B111717": "Vehicle power supply voltage above threshold",
    "B112011": "SWC Left key short to GND",
    "B113011": "SWC Right key short to GND",
    "B114016": "TPMS low battery",
    "U007388": "CAN bus off fault of BICAN",
    "U114087": "Lost ABS communication",
    "U118087": "Lost T-Box communication",
    "U11C087": "Lost BCM communication",
    "U11C487": "Lost PEPS communication",
    "U220D00": "Limp-home DTC",
}

#: Source-reported ABS DTC labels (3-byte ISO 15031-6 + FTB, Habr 1092146).
ABS_DTC_DESCRIPTIONS: dict[str, str] = {
    "C101500": "ABS pump failure",
    "C101700": "ABS motor failure",
    "C101900": "ABS valve relay failure",
    "C102100": "ABS control unit failure",
    "C102400": "ABS WSS generic failure",
    "C103100": "ABS WSS ohmic failure rear",
    "C103200": "ABS WSS plausibility failure rear",
    "C103300": "ABS WSS ohmic failure front",
    "C103400": "ABS WSS plausibility failure front",
    "C103600": "WSS long-term signal disturbance (suspicious) front",
    "C103700": "WSS long-term signal disturbance (suspicious) rear",
    "C104800": "ABS outlet valve failure front/rear",
    "C104900": "ABS outlet valve failure front",
    "C105200": "ABS inlet valve failure rear",
    "C105400": "ABS inlet valve failure front",
    "C105800": "ABS voltage low",
    "C105900": "ABS voltage high",
    "C110000": "Wrong variant in FEE/NVM",
    "C120000": "Variant out of range in FEE/NVM",
    "U292100": "CAN controller generic failure",
    "U292200": "CAN bus off failure",
    "U292400": "CAN engine frame failure",
    "U292500": "CAN engine signal failure",
    "U292900": "CAN gear frame failure",
    "U293000": "Net under voltage",
    "U293100": "Net over voltage",
    "U293200": "CAN gear signal failure",
    "U293400": "CAN BCM timeout/DLC failure",
    "U294400": "CAN meter info timeout/DLC failure",
}

_DTC_PREFIX = ("P", "C", "B", "U")


def decode_uds_dtc(dtc_bytes: bytes | bytearray, module: str | None = None) -> dict[str, Any]:
    """Decode one 3-byte UDS DTC (2-byte ISO 15031-6 code + 1-byte FTB).

    ``module`` may be ``"CLU"``, ``"ABS"``, or ``None`` (checks both tables).
    Returns an unverified candidate description when the code is listed above,
    or ``None`` for unlisted codes (no guessing).
    """
    raw = bytes(dtc_bytes)
    if len(raw) != 3:
        raise ValueError("UDS DTC must be exactly 3 bytes")
    prefix = _DTC_PREFIX[(raw[0] >> 6) & 0x03]
    code = f"{prefix}{(raw[0] >> 4) & 0x03}{raw[0] & 0x0F:X}{raw[1]:02X}{raw[2]:02X}"
    ftb = f"{raw[2]:02X}"
    mod = module.upper() if isinstance(module, str) else None
    if mod == "CLU":
        description = CLUSTER_DTC_DESCRIPTIONS.get(code)
    elif mod == "ABS":
        description = ABS_DTC_DESCRIPTIONS.get(code)
    elif mod is None:
        description = CLUSTER_DTC_DESCRIPTIONS.get(code) or ABS_DTC_DESCRIPTIONS.get(code)
    else:
        description = None
    return {
        "code": code,
        "base_code": code[:5],
        "ftb": ftb,
        "raw": raw.hex().upper(),
        "module": mod,
        "description_candidate": description,
    }


def decode_frame(frame: CanFrame) -> dict[str, Any] | None:
    """Decode one standard 11-bit 8-byte CFMoto 450MT candidate CAN frame."""
    if frame.extended or frame.id not in FRAME_LENGTHS:
        return None
    d = bytes(frame.data)
    if len(d) != FRAME_LENGTHS[frame.id]:
        return None
    fid = frame.id
    values: dict[str, Any]
    if fid == 0x110:
        # 0|8@1+ checksum, 8|4@1+ counter, 16|8@1+ (64,0) RPM,
        # 32|8@1+ (0.75,-48) C, 47|16@0+ uL/s, 59/61/63|1@1+ switches
        values = {
            "rpm_candidate": d[2] * 64,
            "engine_temp_c_candidate": d[4] * 0.75 - 48.0,
            "fuel_rate_ul_s_candidate": (d[5] << 8) | d[6],
            "side_stand_up_candidate": bool((d[7] >> 3) & 1),
            "clutch_lever_pressed_candidate": bool((d[7] >> 5) & 1),
            "neutral_selected_candidate": bool((d[7] >> 7) & 1),
            "counter": d[1] & 0x0F,
            "checksum_raw": d[0],
        }
    elif fid == 0x111:
        # 0|8@1+ checksum, 8|8@1+ (0.5,0) %, 48|8@1+ (0.1,0) V, 57|4@1+ counter
        values = {
            "throttle_pct_candidate": d[1] * 0.5,
            "voltage_v_candidate": round(d[6] * 0.1, 1),
            "counter": (d[7] >> 1) & 0x0F,
            "checksum_raw": d[0],
        }
    elif fid == 0x120:
        # 40|4@1+ gear, 52|4@1+ counter, 56|8@1+ checksum
        values = {
            "gear_candidate": d[5] & 0x0F,
            "counter": (d[6] >> 4) & 0x0F,
            "checksum_raw": d[7],
        }
    elif fid == 0x123:
        # 7|16@0+ (0.5,-2500) %, 23|16@0+ (0.5,-2500) %, 52|4@1+ counter, 56|8@1+ checksum
        values = {
            "torque_request_driver_pct_candidate": ((d[0] << 8) | d[1]) * 0.5 - 2500.0,
            "torque_request_applied_pct_candidate": ((d[2] << 8) | d[3]) * 0.5 - 2500.0,
            "counter": (d[6] >> 4) & 0x0F,
            "checksum_raw": d[7],
        }
    elif fid == 0x12B:
        # 3|12@0+ (0.05625,0) km/h, 19|12@0+ (0.05625,0) km/h,
        # 36|4@1+ counter, 47|16@0+ (0.5,-2500) %, 56|8@1+ checksum
        ws_f = ((d[0] & 0x0F) << 8) | d[1]
        ws_r = ((d[2] & 0x0F) << 8) | d[3]
        values = {
            "wheel_speed_front_kmh_candidate": round(ws_f * 0.05625, 5),
            "wheel_speed_rear_kmh_candidate": round(ws_r * 0.05625, 5),
            "torque_limit_traction_pct_candidate": ((d[5] << 8) | d[6]) * 0.5 - 2500.0,
            "counter": (d[4] >> 4) & 0x0F,
            "checksum_raw": d[7],
        }
    elif fid == 0x12F:
        # 16/17/19/21/29/31|1@1+ flags, 52|4@1+ counter, 56|8@1+ checksum
        values = {
            "abs_front_braking_candidate": bool(d[2] & 1),
            "abs_rear_braking_candidate": bool((d[2] >> 1) & 1),
            "abs_not_checked_candidate": bool((d[2] >> 3) & 1),
            "regular_braking_candidate": bool((d[2] >> 5) & 1),
            "tc_disable_ack_candidate": bool((d[3] >> 5) & 1),
            "abs_rear_disable_ack_candidate": bool((d[3] >> 7) & 1),
            "counter": (d[6] >> 4) & 0x0F,
            "checksum_raw": d[7],
        }
    elif fid == 0x151:
        # 31|24@0+ (0.1,0) km, 56|8@1+ (1,0) km/h
        odo_raw = (d[3] << 16) | (d[4] << 8) | d[5]
        values = {
            "mileage_total_km_candidate": round(odo_raw * 0.1, 1),
            "general_speed_kmh_candidate": d[7],
        }
    elif fid == 0x153:
        # 7|8@0+ %, 13|14@0+ (0.1,0) km, 31|14@0+ (0.1,0) km, 41|1@1+ flag
        trip1_raw = ((d[1] & 0x3F) << 8) | d[2]
        trip2_raw = (d[3] << 6) | (d[4] >> 2)
        values = {
            "fuel_level_pct_candidate": d[0],
            "mileage_trip1_km_candidate": round(trip1_raw * 0.1, 1),
            "mileage_trip2_km_candidate": round(trip2_raw * 0.1, 1),
            "high_beam_on_candidate": bool((d[5] >> 1) & 1),
        }
    elif fid == 0x154:
        # 55|16@0+ (1,0) km
        values = {
            "mileage_until_service_km_candidate": (d[6] << 8) | d[7],
        }
    elif fid == 0x163:
        # 7|16@0+ min, 23|16@0+ min, 39|24@0+ min
        values = {
            "time_trip1_min_candidate": (d[0] << 8) | d[1],
            "time_trip2_min_candidate": (d[2] << 8) | d[3],
            "time_total_min_candidate": (d[4] << 16) | (d[5] << 8) | d[6],
        }
    elif fid == 0x251:
        # 5|1@1+, 7|1@1+ (passive decode only)
        values = {
            "tc_disable_cmd_candidate": bool((d[0] >> 5) & 1),
            "abs_rear_disable_cmd_candidate": bool((d[0] >> 7) & 1),
        }
    elif fid == 0x30E:
        # 7|10@0+ kPa, 9|10@0+ kPa, 24|8@1+ (1,-40) C, 32|8@1+ (1,-40) C, 41/45|1@1+
        values = {
            "tpms_pressure_front_kpa_candidate": (d[0] << 2) | (d[1] >> 6),
            "tpms_pressure_rear_kpa_candidate": ((d[1] & 0x03) << 8) | d[2],
            "tpms_temp_front_c_candidate": d[3] - 40,
            "tpms_temp_rear_c_candidate": d[4] - 40,
            "tpms_warning_front_candidate": bool((d[5] >> 1) & 1),
            "tpms_warning_rear_candidate": bool((d[5] >> 5) & 1),
        }
    else:
        # 0x2F3, 0x402: present in 450mt.dbc with no defined signals.
        values = {"observed_undecoded": True}
    return {
        "timestamp": frame.timestamp,
        "id": f"0x{fid:X}",
        "sender": FRAME_SENDERS[fid],
        "direction": frame.direction or "unknown",
        "raw": d.hex().upper(),
        "values": values,
    }


def decode_capture(frames: Iterable[CanFrame]) -> dict[str, Any]:
    """Decode matching standard-ID frames from a parsed CAN capture."""
    events: list[dict[str, Any]] = []
    recognized = invalid = ignored_tx = 0
    for frame in frames:
        if frame.extended or frame.id not in FRAME_LENGTHS:
            continue
        if (frame.direction or "").lower().startswith("t"):
            ignored_tx += 1
            continue
        decoded = decode_frame(frame)
        if decoded is None:
            invalid += 1
            continue
        recognized += 1
        if len(events) < MAX_EVENTS:
            events.append(decoded)
    return {
        "profile": PROFILE,
        "events": events,
        "recognized_frames": recognized,
        "invalid_length_frames": invalid,
        "ignored_tx_frames": ignored_tx,
        "omitted_events": max(0, recognized - len(events)),
    }
