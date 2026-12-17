"""Clean-room offline parser, verifier, differ, and bounded editor for VOTOL EM ``.ini`` files.

VOTOL / SiAECOSYS EM-series FOC motor controllers (EM-30S, EM-50, EM-100,
EM-150, EM-200) store 7 configuration pages of 17 bytes each (119 bytes total).
The manufacturer's ``EM_V60`` / ``LD-EM-V3`` desktop utility exports and imports
these 119 bytes as plain-text ``.ini`` files containing exactly 119 lines of
signed 8-bit decimal integers (``-128..127``, ``\\r\\n`` line endings).

Byte preservation & checksums:
    * The ``.ini`` file carries **no** in-file checksum.
    * Edits update **only** the bytes/bits of the explicitly edited field(s) in
      the 7 × 17 raw page buffers; every untouched byte and reserved bit —
      including factory calibration (``vol_cal``, ``cur_cal``), version bytes
      (``sw_version``, ``hw_version``), all 16 GPIO port assignments, CAN
      configuration, and unedited voltage/throttle bytes — stays bit-for-bit
      identical.
    * Offline 24-byte ``EM_V60`` wire-frame helpers (``0xC9`` host -> controller,
      ``0xC0`` controller -> host, length ``0x14``, XOR checksum at byte 22,
      trailer ``0x0D``) are included for changed-page packet inspection and
      telemetry frame decoding; no serial or CAN port is ever opened.

Upstream specifications (independently implemented; zero binaries or upstream
source copied):
    * ``Musabbarel/votol-studio@7169fee2d1542068c7bc9a5909a70533eb6cc560``
      (GPL-3.0; ``LICENSES/VotolStudio-GPL-3.0.txt``) — 7 × 17-byte page map,
      ``.ini`` signed-int8 encoding, ``EM_V60`` 24-byte XOR framing, schema
      ranges, and fault bitmask (verified byte-for-byte against official
      ``EM_V60`` upstream; checked offline against ``config/ornek_em100_72v.ini``).
    * ``bananu7/votol`` — independent telemetry frame cross-check on a captured
      24-byte ``0xC0 0x14`` response frame.

Offline file tool only: ``flash_ready = False``, ``hardware_tested = False``.
"""
from __future__ import annotations

import hashlib
import math
import re
import struct
from dataclasses import dataclass
from typing import Any

UPSTREAM_SOURCE = (
    "Musabbarel/votol-studio@7169fee2d1542068c7bc9a5909a70533eb6cc560 (GPL-3.0); "
    "telemetry framing cross-checked against bananu7/votol"
)

PAGE_COUNT = 7
PAYLOAD_LEN = 17
TOTAL_BYTES = PAGE_COUNT * PAYLOAD_LEN  # 119

FRAME_LEN = 24
HEADER_PC = 0xC9
HEADER_CTRL = 0xC0
CONTENT_LEN = 0x14
DEVICE_ADDR = 0x02
TRAILER = 0x0D

MODEL_CODES: dict[int, str] = {
    5: "EM-30S",
    10: "EM-50",
    20: "EM-100",
    30: "EM-150",
    40: "EM-200",
}
BATTERY_VOLTAGES: tuple[str, ...] = ("48V", "60V", "72V", "84V", "96V")
GEAR_NAMES: dict[int, str] = {0: "L", 1: "M", 2: "H", 3: "unset"}
TELEMETRY_GEAR_NAMES: tuple[str, ...] = ("L", "M", "H", "S")
CONTROLLER_STATES: tuple[str, ...] = (
    "IDLE", "INIT", "START", "RUN", "STOP", "BRAKE", "WAIT", "FAULT",
)
PORT_NAMES: tuple[str, ...] = (
    "PD0", "JTCK", "SWD", "PA11", "PB3", "PD1", "PA12", "PC15",
    "PA0", "PB9", "PB4", "PA15", "PB2", "PC14", "PB5", "PD15 (CAN)",
)
PORT_BRANCHES: dict[int, str] = {0: "F", 1: "U", 2: "D"}

FAULT_BITS: dict[int, str] = {
    0x00000001: "E_BRAKE_ON",
    0x00000002: "OVER_CURRENT",
    0x00000004: "UNDER_VOLTAGE",
    0x00000008: "HALL_ERROR",
    0x00000010: "OVER_VOLTAGE",
    0x00000020: "MCU_ERROR",
    0x00000040: "MOTOR_BLOCK",
    0x00000080: "FOOTPLATE_ERR",
    0x00000100: "SPEED_CONTROL",
    0x00000200: "WRITING_EEPROM",
    0x00000800: "START_UP_FAILURE",
    0x00001000: "OVERHEAT",
    0x00002000: "OVER_CURRENT1",
    0x00004000: "ACCELERATE_PADAL_ERR",
    0x00008000: "ICS1_ERR",
    0x00010000: "ICS2_ERR",
    0x00020000: "BREAK_ERR",
    0x00040000: "HALL_SEL_ERROR",
    0x00080000: "MOSFET_DRIVER_FAULT",
    0x00100000: "MOSFET_HIGH_SHORT",
    0x00200000: "PHASE_OPEN",
    0x00400000: "PHASE_SHORT",
    0x00800000: "MCU_CHIP_ERROR",
    0x01000000: "PRE_CHARGE_ERROR",
    0x08000000: "OVERHEAT1",
    0x80000000: "SOC_ZERO_ERROR",
}

RISK_ORDER = ("comfort", "caution", "high")
GROUP_ORDER = (
    "identity", "calibration", "battery", "current", "gears",
    "throttle", "launch", "motor", "temperature", "drive",
)
CURRENT_CEILING_KEYS: tuple[str, ...] = (
    "max_bus_current",
    "phase_current",
    "start_phase_current",
    "limit_phase_current",
    "regenerative_current",
)

MAX_EDITS_PER_BATCH = 64
_INT_LINE_RE = re.compile(r"^[+-]?\d{1,4}$")


# --------------------------------------------------------------------------- Low-level codecs


def _f32(x: float) -> float:
    return float(struct.unpack("<f", struct.pack("<f", float(x)))[0])


def _u16be(buf: bytes | bytearray, off: int) -> int:
    return ((buf[off] & 0xFF) << 8) | (buf[off + 1] & 0xFF)


def _s16be(buf: bytes | bytearray, off: int) -> int:
    v = _u16be(buf, off)
    return v - 0x10000 if (v & 0x8000) else v


def _put16be(buf: bytearray, off: int, val: int) -> None:
    v = int(val) & 0xFFFF
    buf[off] = (v >> 8) & 0xFF
    buf[off + 1] = v & 0xFF


def _encode_deci_volt(volts: float) -> int:
    return int(math.trunc(_f32(_f32(volts) * _f32(10.0))))


def _decode_throttle_volt(raw: int) -> float:
    return math.floor((raw * 550) // 255 + 2.2) / 100.0


def _encode_throttle_volt(volts: float) -> int:
    return int(math.trunc(_f32(_f32(volts) * _f32(255.0)) / 5.5)) & 0xFF


def _decode_moving_assist(raw: int) -> int:
    return (raw * 100 + 99) >> 15


def _encode_moving_assist(ratio: int) -> int:
    return min(0xFFFF, ((int(ratio) & 0xFFFFFFFF) << 15) // 100)


# --------------------------------------------------------------------------- 24-byte wire frames


def frame_checksum(frame: bytes | bytearray) -> int:
    """XOR of bytes ``0..21`` of a 24-byte VOTOL ``EM_V60`` frame."""
    if len(frame) < 22:
        raise ValueError(f"frame must be at least 22 bytes, got {len(frame)}")
    acc = 0
    for b in frame[:22]:
        acc ^= b
    return acc & 0xFF


def verify_frame(frame: bytes | bytearray) -> bool:
    """Return True if *frame* is a valid 24-byte ``EM_V60`` packet."""
    return (
        len(frame) == FRAME_LEN
        and frame[0] in (HEADER_PC, HEADER_CTRL)
        and frame[1] == CONTENT_LEN
        and frame[23] == TRAILER
        and frame[22] == frame_checksum(frame)
    )


def encode_page_frame(page: int, payload: bytes) -> bytes:
    """Encode an offline 24-byte host-to-controller page-write frame (``'P'``)."""
    if not isinstance(page, int) or isinstance(page, bool) or not 1 <= page <= PAGE_COUNT:
        raise ValueError(f"page must be 1..{PAGE_COUNT}, got {page!r}")
    if len(payload) != PAYLOAD_LEN:
        raise ValueError(f"page payload must be {PAYLOAD_LEN} bytes, got {len(payload)}")
    buf = bytearray(FRAME_LEN)
    buf[0] = HEADER_PC
    buf[1] = CONTENT_LEN
    buf[2] = DEVICE_ADDR
    buf[3] = ord("P")
    buf[4] = page
    buf[5:22] = payload
    buf[22] = frame_checksum(buf)
    buf[23] = TRAILER
    return bytes(buf)


def decode_telemetry_frame(frame: bytes) -> dict[str, Any]:
    """Decode a 24-byte ``0xC0 0x14`` ``YB``/``E1``/``E2`` telemetry response frame."""
    if not verify_frame(frame):
        raise ValueError("invalid 24-byte VOTOL EM_V60 frame (header/length/trailer/XOR mismatch)")
    if frame[0] != HEADER_CTRL:
        raise ValueError(f"expected controller header 0x{HEADER_CTRL:02X}, got 0x{frame[0]:02X}")
    kind = frame[3:5].decode("ascii", errors="replace")
    if kind not in ("YB", "E1", "E2"):
        raise ValueError(f"expected telemetry frame kind YB/E1/E2, got {kind!r}")
    fault_word = (frame[10] << 24) | (frame[11] << 16) | (frame[12] << 8) | frame[13]
    faults = [name for mask, name in FAULT_BITS.items() if fault_word & mask]
    g = frame[20]
    state_idx = frame[21]
    return {
        "kind": kind,
        "device_byte": f"0x{frame[2]:02X}",
        "voltage_v": round(_u16be(frame, 5) / 10.0, 1),
        "current_a": round(_s16be(frame, 7) / 10.0, 1),
        "fault_code": f"0x{fault_word:08X}",
        "active_faults": faults,
        "rpm": _s16be(frame, 14),
        "controller_temp_c": frame[16] - 50,
        "motor_temp_c": frame[17] - 50,
        "temp_coefficient": _u16be(frame, 18),
        "gear_index": g & 0x03,
        "gear": TELEMETRY_GEAR_NAMES[g & 0x03],
        "status_flags_byte": f"0x{g:02X}",
        "status_flags_em_v60_active_low": {
            "reverse": not bool(g & 0x04),
            "park": not bool(g & 0x08),
            "brake": not bool(g & 0x10),
            "antitheft": not bool(g & 0x20),
            "sidestand": not bool(g & 0x40),
            "regen": not bool(g & 0x80),
        },
        "state_index": state_idx,
        "state": CONTROLLER_STATES[state_idx] if state_idx < len(CONTROLLER_STATES) else f"UNKNOWN({state_idx})",
        "polarity_note": (
            "EM_V60 / VotolStudio treats byte 20 bits 2..7 as active-low; verify against "
            "status_flags_byte on your controller variant (some community docs invert bits 2..7)."
        ),
    }


# --------------------------------------------------------------------------- Field definitions


@dataclass(frozen=True)
class FieldSpec:
    key: str
    page: int       # 1..7
    offset: int     # 0..16 within page
    codec: str      # u8, u16, s16, volt16, volt8, thr8, ver8, bit, bit_inv, lo_nib, hi_nib, gear2, assist16
    group: str
    label: str
    risk: str       # "readonly" | "comfort" | "caution" | "high"
    unit: str = ""
    bit: int = 0    # bit mask for "bit"/"bit_inv"
    lo: float | None = None
    hi: float | None = None

    @property
    def byte_width(self) -> int:
        return 2 if self.codec in ("u16", "s16", "volt16", "assist16") else 1

    def read_raw(self, pages: tuple[bytes, ...] | list[bytearray]) -> int:
        p = pages[self.page - 1]
        c = self.codec
        if c in ("u8", "volt8", "thr8", "ver8"):
            return p[self.offset]
        if c in ("u16", "volt16", "assist16"):
            return _u16be(p, self.offset)
        if c == "s16":
            return _s16be(p, self.offset)
        if c == "bit":
            return 1 if (p[self.offset] & self.bit) else 0
        if c == "bit_inv":
            return 0 if (p[self.offset] & self.bit) else 1
        if c == "lo_nib":
            return p[self.offset] & 0x0F
        if c == "hi_nib":
            return (p[self.offset] >> 4) & 0x0F
        if c == "gear2":
            fl = p[self.offset]
            if fl & 0x08:
                return 0
            if fl & 0x04:
                return 1
            if fl & 0x02:
                return 2
            return 3
        raise AssertionError(f"unknown codec {c}")

    def decode(self, pages: tuple[bytes, ...] | list[bytearray]) -> int | float | bool:
        raw = self.read_raw(pages)
        c = self.codec
        if c in ("bit", "bit_inv"):
            return bool(raw)
        if c in ("volt16", "volt8"):
            return round(raw / 10.0, 1)
        if c == "thr8":
            return _decode_throttle_volt(raw)
        if c == "ver8":
            return round(raw / 100.0, 2)
        if c == "assist16":
            return _decode_moving_assist(raw)
        return raw

    def write_value(self, pages: list[bytearray], value: Any) -> int:
        """Encode *value* into *pages* in place (only touching this field's bytes/bits)."""
        p = pages[self.page - 1]
        c = self.codec
        if c in ("bit", "bit_inv"):
            if not isinstance(value, bool):
                raise ValueError(f"{self.key}: expected boolean")
            set_bit = value if c == "bit" else (not value)
            if set_bit:
                p[self.offset] |= self.bit
            else:
                p[self.offset] &= (~self.bit) & 0xFF
            return 1 if value else 0

        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{self.key}: expected a number")
        fval = float(value)
        if not math.isfinite(fval):
            raise ValueError(f"{self.key}: value must be finite")
        if self.lo is not None and fval < self.lo - 1e-9:
            raise ValueError(f"{self.key}: value {value} below minimum {self.lo}")
        if self.hi is not None and fval > self.hi + 1e-9:
            raise ValueError(f"{self.key}: value {value} above maximum {self.hi}")

        if c in ("u8", "u16", "s16", "lo_nib", "hi_nib", "gear2", "assist16"):
            if not fval.is_integer():
                raise ValueError(f"{self.key}: expected an integer value")
            ival = int(fval)
            if c == "u8":
                p[self.offset] = ival & 0xFF
                return ival
            if c in ("u16", "s16"):
                _put16be(p, self.offset, ival)
                return ival
            if c == "lo_nib":
                p[self.offset] = (p[self.offset] & 0xF0) | (ival & 0x0F)
                return ival
            if c == "hi_nib":
                p[self.offset] = (p[self.offset] & 0x0F) | ((ival & 0x0F) << 4)
                return ival
            if c == "gear2":
                mask = {0: 0x08, 1: 0x04, 2: 0x02}.get(ival)
                if mask is None:
                    raise ValueError(f"{self.key}: expected 0 (L), 1 (M), or 2 (H)")
                p[self.offset] = (p[self.offset] & 0xF1) | mask
                return ival
            # assist16
            raw = _encode_moving_assist(ival)
            _put16be(p, self.offset, raw)
            return raw

        if c == "volt16":
            raw = _encode_deci_volt(fval)
            if not 0 <= raw <= 0xFFFF:
                raise ValueError(f"{self.key}: encoded raw {raw} outside 0..65535")
            _put16be(p, self.offset, raw)
            return raw
        if c == "volt8":
            raw = _encode_deci_volt(fval)
            if not 0 <= raw <= 0xFF:
                raise ValueError(f"{self.key}: encoded raw {raw} outside 0..255")
            p[self.offset] = raw
            return raw
        if c == "thr8":
            raw = _encode_throttle_volt(fval)
            p[self.offset] = raw
            return raw
        raise AssertionError(f"non-writable codec {c}")


FIELDS: tuple[FieldSpec, ...] = (
    # Page 1: identity, battery protection, calibration
    FieldSpec("model_code", 1, 0, "u8", "identity", "Controller model code", "readonly"),
    FieldSpec("battery_voltage_idx", 1, 1, "lo_nib", "identity", "Nominal battery voltage index", "readonly"),
    FieldSpec("brand", 1, 1, "hi_nib", "identity", "Brand code", "readonly"),
    FieldSpec("over_voltage", 1, 2, "volt16", "battery", "Over-voltage cutoff", "high", "V", lo=20.0, hi=150.0),
    FieldSpec("soft_under_voltage", 1, 4, "volt16", "battery", "Soft under-voltage threshold", "high", "V", lo=10.0, hi=150.0),
    FieldSpec("under_voltage_variation", 1, 6, "volt8", "battery", "Under-voltage hysteresis", "high", "V", lo=0.0, hi=6.0),
    FieldSpec("regenerative_current", 1, 7, "u16", "current", "Regenerative current limit", "caution", "A", lo=0, hi=500),
    FieldSpec("phase_current", 1, 9, "u16", "current", "Phase current limit", "high", "A", lo=0, hi=2000),
    FieldSpec("under_voltage", 1, 11, "volt16", "battery", "Under-voltage cutoff", "high", "V", lo=10.0, hi=150.0),
    FieldSpec("vol_cal", 1, 13, "u16", "calibration", "Factory voltage calibration", "readonly"),
    FieldSpec("cur_cal", 1, 15, "u16", "calibration", "Factory current calibration", "readonly"),
    # Page 2: currents, gears, flux weakening, flags
    FieldSpec("max_bus_current", 2, 0, "u16", "current", "Max bus (battery) current", "high", "A", lo=0, hi=2000),
    FieldSpec("low_speed_ratio", 2, 2, "u8", "gears", "Low gear speed ratio", "comfort", "%", lo=0, hi=100),
    FieldSpec("mid_speed_ratio", 2, 3, "u8", "gears", "Mid gear speed ratio", "comfort", "%", lo=0, hi=100),
    FieldSpec("high_speed_ratio", 2, 4, "u8", "gears", "High gear speed ratio", "comfort", "%", lo=0, hi=100),
    FieldSpec("flux_weakening", 2, 5, "u16", "current", "Flux weakening", "high", lo=0, hi=5000),
    FieldSpec("kp", 2, 7, "u16", "current", "Current loop KP", "caution", lo=0, hi=65535),
    FieldSpec("start_phase_current", 2, 9, "u16", "current", "Start phase current", "high", "A", lo=0, hi=2000),
    FieldSpec("soft_start_enable", 2, 11, "bit", "launch", "Soft start enable", "comfort", bit=0x80),
    FieldSpec("motor_noise_reduction", 2, 11, "bit", "motor", "Motor noise reduction", "comfort", bit=0x40),
    FieldSpec("switch_3speed", 2, 11, "bit", "gears", "3-speed switch (true=switch, false=button)", "readonly", bit=0x20),
    FieldSpec("motor_type_v", 2, 11, "bit", "motor", "Magnet type (true=V-type, false=surface)", "readonly", bit=0x10),
    FieldSpec("default_gear", 2, 11, "gear2", "gears", "Default gear (0=L, 1=M, 2=H)", "comfort", lo=0, hi=2),
    FieldSpec("speed_limit_enable", 2, 11, "bit", "gears", "Speed limit enable", "comfort", bit=0x01),
    FieldSpec("speed_ratio", 2, 12, "u8", "gears", "Speed limit ratio", "comfort", "%", lo=0, hi=100),
    FieldSpec("soft_start_grade", 2, 13, "u8", "launch", "Soft start grade", "comfort", lo=1, hi=16),
    FieldSpec("logout_time", 2, 14, "u8", "drive", "Sport mode auto-logout time", "comfort", "s", lo=0, hi=255),
    FieldSpec("recovery_time", 2, 15, "u8", "drive", "Sport mode recovery time", "comfort", "s", lo=0, hi=255),
    FieldSpec("mtpa", 2, 16, "u8", "current", "MTPA angle", "caution", lo=0, hi=255),
    # Page 3: motor, temperature protection, versions
    FieldSpec("hall_shift_angle", 3, 0, "s16", "motor", "Hall shift angle", "readonly", "deg"),
    FieldSpec("initial_temp", 3, 2, "u8", "temperature", "Motor temp derate start", "high", "C", lo=0, hi=255),
    FieldSpec("over_temp", 3, 3, "u8", "temperature", "Motor temp stage 2", "high", "C", lo=0, hi=255),
    FieldSpec("max_temp", 3, 4, "u8", "temperature", "Motor temp cutoff", "high", "C", lo=0, hi=255),
    FieldSpec("speed_rise", 3, 5, "lo_nib", "motor", "Speed rise grade (0..15)", "comfort", lo=0, hi=15),
    FieldSpec("speed_fall", 3, 5, "hi_nib", "motor", "Speed fall grade (0..15)", "comfort", lo=0, hi=15),
    FieldSpec("tc1", 3, 6, "u8", "temperature", "Controller temp derate (T.C.1)", "high", "C", lo=0, hi=255),
    FieldSpec("damping", 3, 7, "u16", "motor", "Damping", "comfort", lo=0, hi=65535),
    FieldSpec("display_speed_adj", 3, 9, "u16", "drive", "Display speed adjustment / TCS", "comfort", lo=0, hi=65535),
    FieldSpec("reverse_speed_limit", 3, 11, "u8", "gears", "Reverse speed limit ratio", "comfort", "%", lo=0, hi=100),
    FieldSpec("direction_rev", 3, 12, "bit", "motor", "Motor direction reversed", "readonly", bit=0x80),
    FieldSpec("auto_logout_enable", 3, 12, "bit", "drive", "Sport mode auto-logout enable", "comfort", bit=0x40),
    FieldSpec("exchange_hall", 3, 12, "bit", "motor", "Exchange hall yellow/blue", "readonly", bit=0x20),
    FieldSpec("exchange_phase", 3, 12, "bit", "motor", "Exchange phase blue/green", "readonly", bit=0x10),
    FieldSpec("hhc_enable", 3, 12, "bit", "drive", "Hill hold control (HHC) enable", "comfort", bit=0x08),
    FieldSpec("pole_pairs", 3, 13, "u8", "motor", "Motor pole pairs", "readonly"),
    FieldSpec("ebs_ratio", 3, 14, "u8", "drive", "EBS regenerative braking ratio", "comfort", "%", lo=0, hi=100),
    FieldSpec("sw_version", 3, 15, "ver8", "identity", "Firmware version", "readonly"),
    FieldSpec("hw_version", 3, 16, "ver8", "identity", "Hardware version", "readonly"),
    # Page 4: drive features, current ratios, KI, RPM limit
    FieldSpec("moving_assist", 4, 0, "bit", "drive", "Walk/moving assist enable", "comfort", bit=0x01),
    FieldSpec("constant_speed", 4, 0, "bit", "drive", "Constant speed mode", "comfort", bit=0x02),
    FieldSpec("speedometer_hall", 4, 0, "bit_inv", "drive", "Speedometer hall mode (false=one-line)", "readonly", bit=0x04),
    FieldSpec("cruise_enable", 4, 0, "bit", "drive", "Cruise control enable", "comfort", bit=0x08),
    FieldSpec("double_voltage", 4, 0, "bit", "battery", "Double-voltage mode enable", "readonly", bit=0x10),
    FieldSpec("double_voltage_high", 4, 0, "bit", "battery", "Double-voltage default high", "readonly", bit=0x20),
    FieldSpec("secure_boot", 4, 0, "bit", "identity", "Secure boot flag", "readonly", bit=0x40),
    FieldSpec("moving_assist_ratio", 4, 1, "assist16", "drive", "Walk/moving assist ratio", "comfort", "%", lo=0, hi=100),
    FieldSpec("booster_torque", 4, 3, "u16", "drive", "Walk/moving assist torque", "comfort", lo=0, hi=65535),
    FieldSpec("max_limited_rpm", 4, 5, "u16", "gears", "Max limited RPM", "high", "rpm", lo=0, hi=65535),
    FieldSpec("low_speed_current_ratio", 4, 7, "u8", "gears", "Low gear current ratio", "comfort", "%", lo=0, hi=100),
    FieldSpec("mid_speed_current_ratio", 4, 8, "u8", "gears", "Mid gear current ratio", "comfort", "%", lo=0, hi=100),
    FieldSpec("over_modulation", 4, 9, "u8", "current", "Over-modulation", "caution", lo=0, hi=100),
    FieldSpec("ki", 4, 10, "u16", "current", "Current loop KI", "caution", lo=100, hi=1200),
    FieldSpec("limit_phase_current", 4, 12, "u16", "current", "Limited phase current", "high", "A", lo=0, hi=2000),
    FieldSpec("protect_time", 4, 14, "s16", "current", "Phase current protection time", "high", lo=-32768, hi=32767),
    FieldSpec("weak_flux", 4, 16, "u8", "current", "Weak flux", "caution", lo=0, hi=255),
    # Page 7: throttle curve, launch torque, expert motor params (readonly)
    FieldSpec("throttle_start_voltage", 7, 0, "thr8", "throttle", "Throttle start voltage", "caution", "V", lo=0.0, hi=5.52),
    FieldSpec("throttle_end_voltage", 7, 1, "thr8", "throttle", "Throttle end voltage", "caution", "V", lo=0.0, hi=5.52),
    FieldSpec("throttle_low_protect", 7, 2, "thr8", "throttle", "Throttle low-protect voltage", "caution", "V", lo=0.0, hi=5.52),
    FieldSpec("throttle_high_protect", 7, 3, "thr8", "throttle", "Throttle high-protect voltage", "caution", "V", lo=0.0, hi=5.52),
    FieldSpec("rate_of_decline", 7, 4, "u8", "launch", "Throttle rate of decline", "comfort", lo=10, hi=200),
    FieldSpec("rate_of_rise", 7, 5, "u8", "launch", "Throttle rate of rise", "comfort", lo=10, hi=255),
    FieldSpec("start_torque", 7, 6, "u16", "launch", "Start torque", "comfort", lo=0, hi=65535),
    FieldSpec("combinative_torque", 7, 8, "u16", "launch", "Combinative torque delay", "comfort", lo=0, hi=350),
    FieldSpec("motor_r", 7, 10, "u16", "motor", "Motor resistance R (expert)", "readonly"),
    FieldSpec("motor_l", 7, 12, "u16", "motor", "Motor inductance L (expert)", "readonly"),
    FieldSpec("motor_psi", 7, 14, "u16", "motor", "Motor flux linkage psi (expert)", "readonly"),
    FieldSpec("motor_sf", 7, 16, "u8", "motor", "Motor S_F (expert)", "readonly"),
)
FIELDS_BY_KEY: dict[str, FieldSpec] = {f.key: f for f in FIELDS}
assert len(FIELDS_BY_KEY) == len(FIELDS), "duplicate VOTOL field key"


# --------------------------------------------------------------------------- Parsing & serialization


@dataclass(frozen=True)
class VotolImage:
    raw_text_bytes: bytes
    pages: tuple[bytes, ...]

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.raw_text_bytes).hexdigest()

    @property
    def payload_bytes(self) -> bytes:
        return b"".join(self.pages)

    @property
    def payload_sha256(self) -> str:
        return hashlib.sha256(self.payload_bytes).hexdigest()


def parse_ini(data: bytes) -> VotolImage:
    """Strictly parse a 119-line signed-int8 VOTOL ``.ini`` parameter file."""
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise ValueError("VOTOL .ini input must be bytes")
    raw = bytes(data)
    if len(raw) > 8192:
        raise ValueError(f"VOTOL .ini file too large ({len(raw)} bytes; expected ~400-700 bytes)")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError(f"VOTOL .ini is not valid UTF-8/ASCII text: {exc}") from exc

    tokens = [line.strip() for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n") if line.strip()]
    if len(tokens) != TOTAL_BYTES:
        raise ValueError(
            f"invalid VOTOL .ini line count: got {len(tokens)} values, expected exactly {TOTAL_BYTES} "
            f"({PAGE_COUNT} pages x {PAYLOAD_LEN} bytes)"
        )
    vals = bytearray(TOTAL_BYTES)
    for i, tok in enumerate(tokens):
        if not _INT_LINE_RE.match(tok):
            raise ValueError(f"VOTOL .ini line {i + 1}: expected signed integer, got {tok!r}")
        num = int(tok, 10)
        if not -128 <= num <= 127:
            raise ValueError(
                f"VOTOL .ini line {i + 1}: value {num} outside signed int8 range [-128, 127]"
            )
        vals[i] = num & 0xFF
    pages = tuple(bytes(vals[i * PAYLOAD_LEN : (i + 1) * PAYLOAD_LEN]) for i in range(PAGE_COUNT))
    return VotolImage(raw_text_bytes=raw, pages=pages)


def serialize_ini(pages: tuple[bytes, ...] | list[bytes] | list[bytearray]) -> bytes:
    """Serialize 7 × 17-byte pages as 119 signed int8 lines with ``\\r\\n`` endings."""
    if len(pages) != PAGE_COUNT or any(len(p) != PAYLOAD_LEN for p in pages):
        raise ValueError(f"expected {PAGE_COUNT} pages of {PAYLOAD_LEN} bytes each")
    lines = [
        str(b - 256 if b > 127 else b)
        for page in pages
        for b in page
    ]
    return ("\r\n".join(lines) + "\r\n").encode("ascii")


def _decode_ports(pages: tuple[bytes, ...] | list[bytearray]) -> list[dict[str, Any]]:
    ports: list[dict[str, Any]] = []
    for idx in range(16):
        page_idx = 4 if idx < 8 else 5
        off = (idx % 8) * 2
        w = _u16be(pages[page_idx], off)
        branch = (w >> 9) & 0x03
        ports.append({
            "index": idx,
            "name": PORT_NAMES[idx],
            "raw_hex": f"0x{w:04X}",
            "func_index": w & 0x7F,
            "io": (w >> 7) & 1,
            "sw": (w >> 8) & 1,
            "branch_index": branch,
            "branch": PORT_BRANCHES.get(branch, f"unknown({branch})"),
            "la": (w >> 11) & 1,
        })
    return ports


def _decode_can_byte(pages: tuple[bytes, ...] | list[bytearray]) -> dict[str, Any]:
    b = pages[5][16]
    return {
        "raw_hex": f"0x{b:02X}",
        "can_id_index": b & 0x0F,
        "can_baud_index": (b >> 4) & 0x03,
        "can_auto_baud": bool((b >> 4) & 0x08),
    }


def extract_identity(pages: tuple[bytes, ...] | list[bytearray]) -> dict[str, Any]:
    model_code = pages[0][0]
    v_idx = pages[0][1] & 0x0F
    return {
        "model_code": model_code,
        "model_name": MODEL_CODES.get(model_code, f"unknown({model_code})"),
        "model_known": model_code in MODEL_CODES,
        "battery_voltage_idx": v_idx,
        "battery_voltage_label": BATTERY_VOLTAGES[v_idx] if v_idx < len(BATTERY_VOLTAGES) else f"unknown({v_idx})",
        "brand": (pages[0][1] >> 4) & 0x0F,
        "sw_version": round(pages[2][15] / 100.0, 2),
        "hw_version": round(pages[2][16] / 100.0, 2),
        "vol_cal": _u16be(pages[0], 13),
        "cur_cal": _u16be(pages[0], 15),
        "secure_boot": bool(pages[3][0] & 0x40),
    }


def check_invariants(
    pages: tuple[bytes, ...] | list[bytearray],
    *,
    factory_pages: tuple[bytes, ...] | None = None,
    touched_keys: set[str] | None = None,
) -> list[str]:
    """Check cross-field safety invariants across *pages*."""
    issues: list[str] = []

    def want(group: set[str]) -> bool:
        return touched_keys is None or bool(touched_keys & group)

    def val(key: str) -> float:
        return float(FIELDS_BY_KEY[key].decode(pages))

    if want({"under_voltage", "soft_under_voltage", "over_voltage", "under_voltage_variation"}):
        uv = val("under_voltage")
        suv = val("soft_under_voltage")
        ov = val("over_voltage")
        hyst = val("under_voltage_variation")
        if not (uv <= suv < ov):
            issues.append(
                f"voltages must satisfy under ({uv} V) <= soft_under ({suv} V) < over ({ov} V)"
            )
        if uv + hyst >= ov:
            issues.append(
                f"under_voltage + under_voltage_variation ({uv + hyst:.1f} V) must be below over_voltage ({ov} V)"
            )

    if want({"throttle_low_protect", "throttle_start_voltage", "throttle_end_voltage", "throttle_high_protect"}):
        tlo = val("throttle_low_protect")
        ts = val("throttle_start_voltage")
        te = val("throttle_end_voltage")
        thi = val("throttle_high_protect")
        if not (tlo <= ts < te <= thi):
            issues.append(
                f"throttle voltages must satisfy low_protect ({tlo} V) <= start ({ts} V) "
                f"< end ({te} V) <= high_protect ({thi} V)"
            )

    if want({"low_speed_ratio", "mid_speed_ratio", "high_speed_ratio"}):
        lo_r, mid_r, hi_r = val("low_speed_ratio"), val("mid_speed_ratio"), val("high_speed_ratio")
        if not (lo_r <= mid_r <= hi_r):
            issues.append(
                f"gear speed ratios must satisfy low ({lo_r}%) <= mid ({mid_r}%) <= high ({hi_r}%)"
            )

    if want({"low_speed_current_ratio", "mid_speed_current_ratio"}):
        if val("low_speed_current_ratio") > val("mid_speed_current_ratio"):
            issues.append("low_speed_current_ratio must not exceed mid_speed_current_ratio")

    if want({"start_phase_current", "phase_current"}):
        if val("start_phase_current") > val("phase_current"):
            issues.append("start_phase_current must not exceed phase_current")

    if want({"initial_temp", "over_temp", "max_temp"}):
        ti, to, tm = val("initial_temp"), val("over_temp"), val("max_temp")
        if not (ti <= to <= tm):
            issues.append(
                f"motor temp limits must satisfy initial ({ti} C) <= over ({to} C) <= max ({tm} C)"
            )

    if factory_pages is not None:
        for key in CURRENT_CEILING_KEYS:
            if touched_keys is not None and key not in touched_keys:
                continue
            fval = float(FIELDS_BY_KEY[key].decode(factory_pages))
            cval = val(key)
            if cval > fval:
                issues.append(f"{key} ({cval} A) exceeds factory baseline ({fval} A)")

    return issues


# --------------------------------------------------------------------------- Verify / Inspect / Diff


def verify_ini(
    data: bytes,
    *,
    factory_data: bytes | None = None,
) -> dict[str, Any]:
    """Verify structure and cross-field invariants of a VOTOL EM ``.ini`` file."""
    img = parse_ini(data)
    factory_img = parse_ini(factory_data) if factory_data is not None else None
    ident = extract_identity(img.pages)
    errors: list[str] = []
    warnings: list[str] = []

    if all(b == 0 for b in img.payload_bytes):
        errors.append("VOTOL .ini payload is all zeros")
    if not ident["model_known"]:
        warnings.append(
            f"model code {ident['model_code']} is outside the known EM-30S/50/100/150/200 table"
        )
    if ident["battery_voltage_idx"] >= len(BATTERY_VOLTAGES):
        warnings.append(
            f"battery_voltage_idx {ident['battery_voltage_idx']} is outside 0..4 (48V..96V)"
        )
    if factory_img is not None:
        f_ident = extract_identity(factory_img.pages)
        if f_ident["model_code"] != ident["model_code"]:
            errors.append(
                f"factory model_code {f_ident['model_code']} does not match source {ident['model_code']}"
            )

    invariants = check_invariants(
        img.pages, factory_pages=factory_img.pages if factory_img else None
    )
    warnings.extend(f"invariant: {msg}" for msg in invariants)
    warnings.append(
        "VOTOL .ini files carry no in-file checksum (only 24-byte EM_V60 wire frames carry XOR checksums)."
    )

    return {
        "ok": len(errors) == 0,
        "format": "votol-em-ini-119",
        "size": len(img.raw_text_bytes),
        "payload_size": TOTAL_BYTES,
        "sha256": img.sha256,
        "payload_sha256": img.payload_sha256,
        "container_checksum": "absent",
        "identity": ident,
        "invariant_issues": invariants,
        "errors": errors,
        "warnings": warnings,
    }


def inspect_ini(
    data: bytes,
    source_path: str | None = None,
    *,
    group: str | None = None,
    editable_only: bool = False,
    include_ports: bool = False,
    factory_data: bytes | None = None,
) -> dict[str, Any]:
    """Read-only decoded inspection of a VOTOL EM ``.ini`` file."""
    if group is not None and group not in GROUP_ORDER:
        raise ValueError(f"unknown group {group!r}; expected one of {', '.join(GROUP_ORDER)}")
    img = parse_ini(data)
    factory_img = parse_ini(factory_data) if factory_data is not None else None
    verification = verify_ini(data, factory_data=factory_data)

    rows: list[dict[str, Any]] = []
    for fld in FIELDS:
        if group is not None and fld.group != group:
            continue
        if editable_only and fld.risk == "readonly":
            continue
        row: dict[str, Any] = {
            "field": fld.key,
            "page": fld.page,
            "offset": fld.offset,
            "width": fld.byte_width,
            "group": fld.group,
            "label": fld.label,
            "risk": fld.risk,
            "value": fld.decode(img.pages),
            "raw": fld.read_raw(img.pages),
            "unit": fld.unit,
        }
        if fld.key == "default_gear":
            row["meaning"] = GEAR_NAMES.get(int(row["raw"]), "unknown")
        elif fld.key == "model_code":
            row["meaning"] = verification["identity"]["model_name"]
        elif fld.key == "battery_voltage_idx":
            row["meaning"] = verification["identity"]["battery_voltage_label"]
        if fld.lo is not None or fld.hi is not None:
            hi = fld.hi
            if factory_img is not None and fld.key in CURRENT_CEILING_KEYS and hi is not None:
                hi = min(hi, float(fld.decode(factory_img.pages)))
            row["limits"] = {"min": fld.lo, "max": hi}
        rows.append(row)

    out: dict[str, Any] = {
        "writes_file": False,
        "format": "votol-em-ini-119",
        "path": source_path,
        "size": len(img.raw_text_bytes),
        "sha256": img.sha256,
        "payload_sha256": img.payload_sha256,
        "factory_sha256": factory_img.sha256 if factory_img else None,
        "identity": verification["identity"],
        "can_config": _decode_can_byte(img.pages),
        "verification": {
            "ok": verification["ok"],
            "errors": verification["errors"],
            "warnings": verification["warnings"],
        },
        "field_count_total": len(FIELDS),
        "field_count_shown": len(rows),
        "editable_count": sum(1 for f in FIELDS if f.risk != "readonly"),
        "fields": rows,
        "flash_ready": False,
        "hardware_tested": False,
        "upstream_source": UPSTREAM_SOURCE,
    }
    if include_ports:
        out["ports"] = _decode_ports(img.pages)
    return out


def diff_inis(data_a: bytes, data_b: bytes) -> dict[str, Any]:
    """Compare two VOTOL EM ``.ini`` files across named fields, GPIO ports, CAN, and raw bytes."""
    img_a = parse_ini(data_a)
    img_b = parse_ini(data_b)

    field_diffs: list[dict[str, Any]] = []
    for fld in FIELDS:
        ra, rb = fld.read_raw(img_a.pages), fld.read_raw(img_b.pages)
        if ra != rb:
            field_diffs.append({
                "field": fld.key,
                "page": fld.page,
                "offset": fld.offset,
                "group": fld.group,
                "label": fld.label,
                "unit": fld.unit,
                "old": fld.decode(img_a.pages),
                "new": fld.decode(img_b.pages),
                "old_raw": ra,
                "new_raw": rb,
            })

    ports_a = _decode_ports(img_a.pages)
    ports_b = _decode_ports(img_b.pages)
    port_diffs = [
        {"index": i, "name": PORT_NAMES[i], "old": ports_a[i], "new": ports_b[i]}
        for i in range(16)
        if ports_a[i]["raw_hex"] != ports_b[i]["raw_hex"]
    ]
    can_a, can_b = _decode_can_byte(img_a.pages), _decode_can_byte(img_b.pages)
    byte_diffs = [
        {
            "page": p + 1,
            "offset": o,
            "old": f"0x{img_a.pages[p][o]:02X}",
            "new": f"0x{img_b.pages[p][o]:02X}",
        }
        for p in range(PAGE_COUNT)
        for o in range(PAYLOAD_LEN)
        if img_a.pages[p][o] != img_b.pages[p][o]
    ]

    return {
        "writes_file": False,
        "format": "votol-em-ini-119",
        "sha256_a": img_a.sha256,
        "sha256_b": img_b.sha256,
        "payload_sha256_a": img_a.payload_sha256,
        "payload_sha256_b": img_b.payload_sha256,
        "payload_identical": img_a.payload_bytes == img_b.payload_bytes,
        "identity_a": extract_identity(img_a.pages),
        "identity_b": extract_identity(img_b.pages),
        "changed_byte_count": len(byte_diffs),
        "changed_field_count": len(field_diffs),
        "field_diffs": field_diffs,
        "port_diffs": port_diffs,
        "can_diff": None if can_a == can_b else {"old": can_a, "new": can_b},
        "byte_diffs": byte_diffs,
        "flash_ready": False,
        "hardware_tested": False,
        "upstream_source": UPSTREAM_SOURCE,
    }


# --------------------------------------------------------------------------- Bounded editing


@dataclass(frozen=True)
class EditResult:
    source_sha256: str
    output_sha256: str
    source_payload_sha256: str
    output_payload_sha256: str
    output_bytes: bytes
    factory_sha256: str | None
    identity: dict[str, Any]
    applied_edits: tuple[dict[str, Any], ...]
    changed_pages: tuple[int, ...]
    changed_byte_count: int
    highest_risk_tier: str | None
    page_write_frames: tuple[dict[str, Any], ...]
    warnings: tuple[str, ...]

    def metadata_dict(self) -> dict[str, Any]:
        return {
            "format": "votol-em-ini-119",
            "source_sha256": self.source_sha256,
            "output_sha256": self.output_sha256,
            "source_payload_sha256": self.source_payload_sha256,
            "output_payload_sha256": self.output_payload_sha256,
            "factory_sha256": self.factory_sha256,
            "size": len(self.output_bytes),
            "byte_identical_to_source": self.source_sha256 == self.output_sha256,
            "payload_identical_to_source": self.source_payload_sha256 == self.output_payload_sha256,
            "changed_byte_count": self.changed_byte_count,
            "changed_pages": list(self.changed_pages),
            "highest_risk_tier": self.highest_risk_tier,
            "identity": self.identity,
            "container_checksum": "absent",
            "applied_edits": list(self.applied_edits),
            "page_write_frames": list(self.page_write_frames),
            "warnings": list(self.warnings),
            "flash_ready": False,
            "hardware_tested": False,
            "upstream_source": UPSTREAM_SOURCE,
        }


def apply_edits(
    data: bytes,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    factory_data: bytes | None = None,
) -> EditResult:
    """Apply bounded, byte-preserving edits to allowlisted VOTOL EM ``.ini`` parameters."""
    if not isinstance(edits, list):
        raise ValueError("edits must be a JSON list of edit objects")
    if len(edits) > MAX_EDITS_PER_BATCH:
        raise ValueError(f"too many edits ({len(edits)}); maximum is {MAX_EDITS_PER_BATCH}")

    img = parse_ini(data)
    if expected_source_sha256 is not None:
        if not isinstance(expected_source_sha256, str) or not expected_source_sha256.strip():
            raise ValueError("expected_source_sha256 must be a non-empty hex string or null")
        want_sha = expected_source_sha256.strip().lower()
        if img.sha256 != want_sha:
            raise ValueError(f"source SHA-256 mismatch: expected {want_sha}, got {img.sha256}")

    if all(b == 0 for b in img.payload_bytes):
        raise ValueError("refusing to edit an all-zero VOTOL .ini payload")

    factory_img = parse_ini(factory_data) if factory_data is not None else None
    ident = extract_identity(img.pages)
    if factory_img is not None:
        f_ident = extract_identity(factory_img.pages)
        if f_ident["model_code"] != ident["model_code"]:
            raise ValueError(
                f"factory model_code {f_ident['model_code']} does not match source {ident['model_code']}"
            )

    pages = [bytearray(p) for p in img.pages]
    seen: set[str] = set()
    applied: list[dict[str, Any]] = []
    highest_idx = -1

    for idx, item in enumerate(edits):
        if not isinstance(item, dict):
            raise ValueError(f"edit[{idx}] must be an object")
        extra = set(item) - {"field", "value", "delta"}
        if extra:
            raise ValueError(f"edit[{idx}] has unknown keys: {sorted(extra)}")
        key = item.get("field")
        if not isinstance(key, str) or not key:
            raise ValueError(f"edit[{idx}].field must be a non-empty string")
        if key in seen:
            raise ValueError(f"duplicate edit for field {key!r}")
        seen.add(key)

        fld = FIELDS_BY_KEY.get(key)
        if fld is None:
            raise ValueError(f"unknown VOTOL field {key!r}")
        if fld.risk == "readonly":
            raise ValueError(f"field {key!r} ({fld.group}) is read-only and cannot be edited")

        modes = [k for k in ("value", "delta") if k in item]
        if len(modes) != 1:
            raise ValueError(f"edit[{idx}] ({key}) must specify exactly one of value or delta")

        old_raw = fld.read_raw(pages)
        old_val = fld.decode(pages)
        if modes[0] == "delta":
            if fld.codec in ("bit", "bit_inv"):
                raise ValueError(f"{key}: delta is not supported for boolean fields")
            d = item["delta"]
            if isinstance(d, bool) or not isinstance(d, (int, float)) or not math.isfinite(float(d)):
                raise ValueError(f"{key}: delta must be a finite number")
            target: Any = round(float(old_val) + float(d), 4)
        else:
            target = item["value"]

        new_raw = fld.write_value(pages, target)
        new_val = fld.decode(pages)
        highest_idx = max(highest_idx, RISK_ORDER.index(fld.risk))
        applied.append({
            "field": key,
            "page": fld.page,
            "offset": fld.offset,
            "tier": fld.risk,
            "unit": fld.unit,
            "old_raw": old_raw,
            "new_raw": new_raw,
            "old_value": old_val,
            "new_value": new_val,
            "changed": old_raw != new_raw,
        })

    invariant_issues = check_invariants(
        pages,
        factory_pages=factory_img.pages if factory_img else None,
        touched_keys=seen,
    )
    if invariant_issues:
        raise ValueError("safety invariant violation: " + "; ".join(invariant_issues))

    out_pages = tuple(bytes(p) for p in pages)
    out_bytes = serialize_ini(out_pages)
    out_payload = b"".join(out_pages)
    changed_pages = tuple(i + 1 for i in range(PAGE_COUNT) if out_pages[i] != img.pages[i])
    changed_byte_count = sum(1 for a, b in zip(img.payload_bytes, out_payload, strict=True) if a != b)

    frames = [
        {
            "page": pno,
            "frame_hex": encode_page_frame(pno, out_pages[pno - 1]).hex().upper(),
        }
        for pno in changed_pages
    ]

    warnings: list[str] = []
    if highest_idx >= RISK_ORDER.index("high"):
        warnings.append(
            "One or more high-risk current/voltage/temperature/RPM/flux fields were modified. "
            "Verify against your controller, motor, and battery ratings before importing."
        )
    if not ident["model_known"]:
        warnings.append(f"Unknown VOTOL model_code {ident['model_code']}; verify layout against EM_V60.")

    return EditResult(
        source_sha256=img.sha256,
        output_sha256=hashlib.sha256(out_bytes).hexdigest(),
        source_payload_sha256=img.payload_sha256,
        output_payload_sha256=hashlib.sha256(out_payload).hexdigest(),
        output_bytes=out_bytes,
        factory_sha256=factory_img.sha256 if factory_img else None,
        identity=ident,
        applied_edits=tuple(applied),
        changed_pages=changed_pages,
        changed_byte_count=changed_byte_count,
        highest_risk_tier=RISK_ORDER[highest_idx] if highest_idx >= 0 else None,
        page_write_frames=tuple(frames),
        warnings=tuple(warnings),
    )


def format_report(report: dict[str, Any]) -> str:
    """Render a compact human-readable summary of :func:`inspect_ini` output."""
    ident = report["identity"]
    lines = [
        f"VOTOL EM INI ({report['format']}, {TOTAL_BYTES} bytes across {PAGE_COUNT} pages)",
        f"  SHA-256:   {report['sha256']} (payload {report['payload_sha256'][:16]}...)",
        f"  Model:     {ident['model_name']} (code={ident['model_code']})   Nominal: {ident['battery_voltage_label']}   Brand: {ident['brand']}",
        f"  Versions:  SW {ident['sw_version']:.2f}   HW {ident['hw_version']:.2f}   Cal: vol={ident['vol_cal']} cur={ident['cur_cal']}",
        f"  Fields:    {report['field_count_shown']}/{report['field_count_total']} shown ({report['editable_count']} editable)",
    ]
    for w in report["verification"]["warnings"]:
        lines.append(f"  WARN: {w}")
    for row in report["fields"]:
        unit = f" {row['unit']}" if row["unit"] else ""
        lines.append(
            f"  P{row['page']}+{row['offset']:02d} [{row['group']:11s}|{row['risk']:8s}] {row['field']:28s} = {row['value']}{unit}"
        )
    return "\n".join(lines)
