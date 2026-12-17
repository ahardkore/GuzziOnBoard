"""Clean-room offline parser, verifier, differ, and bounded editor for FarDriver ``.heb`` files.

Nanjing FarDriver motor controllers (ND/WC/EM-style BLDC/FOC series) export and
import compact 696-byte ``.heb`` parameter backups:

* **Main section** (bytes ``0..311``, 312 bytes = 156 little-endian ``uint16``
  words): 26 blocks of 6 words covering logical addresses ``[0x00, 0x36)``,
  ``[0x63, 0x6F)``, and ``[0x7C, 0xD6)`` (excluding fault-counter block
  ``0x5D`` and runtime/telemetry blocks ``0xD6..0xFF``).
* **Extended section** (bytes ``312..695``, 384 bytes = 192 little-endian
  ``uint16`` words): settings/CAN frames 56..87, preserved byte-for-byte.

Note on checksums and ``0xB9``:
    The 696-byte ``.heb`` container itself carries **no** whole-file checksum.
    Word ``0xB9`` (inside the main section) stores a firmware-internal
    deterministic settings digest that the controller recomputes on flash Save
    (command ``88 04`` to ``0xA0``). Its algorithm is not publicly established,
    so this module keeps ``0xB9`` untouched and surfaces ``0xB9`` explicitly as
    read-only / not recomputed.

    Serial/BLE 16-byte status frames and single-word RAM write frames use
    CRC-16/MODBUS (reflected polynomial ``0xA001``, initial value ``0x7F3C``,
    little-endian). Offline write-frame generation is strictly limited to
    changed allowlisted words and refuses ``0xA0`` (system command / Save /
    factory reset), serial, and PIN/binding addresses.

Privacy hygiene:
    Words ``0xAC..0xB1`` (PIN / owner phone-number binding store) and
    ``0xA1..0xAA`` (controller hardware serial) are always redacted in inspect
    and diff outputs so users sharing reports do not leak personal identifiers.

Upstream specifications (independently implemented; zero binaries, keys,
serials, or upstream source copied):
    * ``Utah-E-Moto-Guide/trailtune@12b88a515ff2b24f32a37a0bf6fe0922cb831869``
      (MIT; ``LICENSES/trailtune-MIT.txt``) — ``.heb`` layout, CRC-16/MODBUS
      ``0x7F3C``, 245-field main-section map, safety tiers, and ``HA80``
      (``WC72V150``) hardware verification.
    * ``jackhumbert/fardriver-controllers@7cbc0c95054a9f53e062d32b3621862e5f172a22``
      (MIT; ``LICENSES/fardriver-controllers-MIT.txt``) — ``HEB.bt`` and
      ``FLASH_READ_ADDR[55]`` cross-check.
    * ``madsaks/fardriver@703ea1c80f60930dd981b138eb4e39ccadc87f6e`` —
      cross-check that official compact ``.heb`` uses ranges ``[0,54)``,
      ``[99,111)``, ``[124,214)`` (distinct from non-standard raw-0..155 dumps).

Offline file tool only: ``flash_ready = False``, ``hardware_tested = False``.
"""
from __future__ import annotations

import hashlib
import math
import struct
from dataclasses import dataclass
from typing import Any

UPSTREAM_SOURCE = (
    "Utah-E-Moto-Guide/trailtune@12b88a515ff2b24f32a37a0bf6fe0922cb831869 (MIT); "
    "jackhumbert/fardriver-controllers@7cbc0c95054a9f53e062d32b3621862e5f172a22 (MIT); "
    "cross-checked against madsaks/fardriver@703ea1c80f60930dd981b138eb4e39ccadc87f6e"
)

HEB_SIZE = 696
MAIN_WORD_COUNT = 156
MAIN_SIZE = MAIN_WORD_COUNT * 2  # 312
EXTENDED_WORD_COUNT = 192
EXTENDED_SIZE = EXTENDED_WORD_COUNT * 2  # 384

CRC_POLY = 0xA001
CRC_INIT = 0x7F3C

# 26 compact 6-word blocks packed in ascending logical address order (0x5D omitted).
HEB_BLOCKS: tuple[int, ...] = (
    0x00, 0x06, 0x0C, 0x12, 0x18, 0x1E, 0x24, 0x2A, 0x30,
    0x63, 0x69,
    0x7C, 0x82, 0x88, 0x8E, 0x94, 0x9A, 0xA0, 0xA6, 0xAC, 0xB2, 0xB8, 0xBE, 0xC4, 0xCA, 0xD0,
)
HEB_ADDRS: tuple[int, ...] = tuple(a + k for a in HEB_BLOCKS for k in range(6))
HEB_ADDR_TO_INDEX: dict[int, int] = {a: i for i, a in enumerate(HEB_ADDRS)}
assert len(HEB_ADDRS) == MAIN_WORD_COUNT

# Full 55-entry status-stream frame-id -> start-address table (includes telemetry).
FLASH_READ_ADDR: tuple[int, ...] = (
    0xE2, 0xE8, 0xEE, 0x00, 0x06, 0x0C, 0x12,
    0xE2, 0xE8, 0xEE, 0x18, 0x1E, 0x24, 0x2A,
    0xE2, 0xE8, 0xEE, 0x30, 0x5D, 0x63, 0x69,
    0xE2, 0xE8, 0xEE, 0x7C, 0x82, 0x88, 0x8E,
    0xE2, 0xE8, 0xEE, 0x94, 0x9A, 0xA0, 0xA6,
    0xE2, 0xE8, 0xEE, 0xAC, 0xB2, 0xB8, 0xBE,
    0xE2, 0xE8, 0xEE, 0xC4, 0xCA, 0xD0,
    0xE2, 0xE8, 0xEE, 0xD6, 0xDC, 0xF4, 0xFA,
)

SERIAL_ADDRS = frozenset(range(0xA1, 0xAB))
BINDING_ADDRS = frozenset(range(0xAC, 0xB2))
PIN_CHECK_ADDR = 0xAB
COMMAND_ADDR = 0xA0
DIGEST_ADDR = 0xB9
SAVE_TIME_ADDRS = (0x22, 0x23, 0x24)

VERIFIED_FIRMWARES: dict[str, str] = {
    "HA80": "WC72V150AB_17_1ZHA80 (X-Pro Drax Apex; hardware-verified upstream in trailtune)",
}

PCT128 = 100.0 / 128.0
CURVE_RPMS: tuple[int, ...] = tuple(range(500, 9500, 500))  # 500..9000 RPM (18 pts)

RISK_ORDER = ("comfort", "caution", "high")
KIND_ORDER = (
    "setting", "unknown", "command", "binding",
    "calibration", "identity", "stamp", "counter", "live",
)

THROTTLE_PROFILES = {0: "Line", 1: "Sport", 2: "ECO"}
ENERGY_FEEDBACK_MODES = {
    0: "follow",
    1: "off",
    2: "brake_regen_eabs",
    3: "throttle_off_regen",
}

MAX_EDITS_PER_BATCH = 64


@dataclass(frozen=True)
class FieldDef:
    slug: str
    addr: int
    label: str
    kind: str
    lo: int = 0
    bits: int = 16
    scale: float = 1.0
    offset: float = 0.0
    unit: str = ""
    signed: bool = False
    redacted: bool = False

    def extract_raw(self, word: int) -> int:
        val = (word >> self.lo) & ((1 << self.bits) - 1)
        if self.signed and (val & (1 << (self.bits - 1))):
            val -= 1 << self.bits
        return val

    def insert_raw(self, word: int, raw: int) -> int:
        lo_raw, hi_raw = self.raw_bounds()
        if not lo_raw <= raw <= hi_raw:
            raise ValueError(
                f"{self.slug}: raw value {raw} outside [{lo_raw}, {hi_raw}]"
            )
        mask = ((1 << self.bits) - 1) << self.lo
        encoded = raw & ((1 << self.bits) - 1)
        return (word & ~mask) | (encoded << self.lo)

    def raw_bounds(self) -> tuple[int, int]:
        if self.signed:
            half = 1 << (self.bits - 1)
            return -half, half - 1
        return 0, (1 << self.bits) - 1

    def decode(self, word: int) -> int | float:
        val = self.extract_raw(word) * self.scale + self.offset
        if isinstance(val, float):
            rounded = round(val, 4)
            return int(rounded) if rounded.is_integer() else rounded
        return val


@dataclass(frozen=True)
class EditSpec:
    slug: str
    tier: str  # "comfort" | "caution" | "high"
    lo: float
    hi: float
    step: float | None = None
    requires_nonzero: bool = False
    factory_clamped: bool = False


def _w(slug: str, addr: int, label: str, kind: str, **kw: Any) -> FieldDef:
    return FieldDef(slug, addr, label, kind, 0, 16, **kw)


def _lo(slug: str, addr: int, label: str, kind: str, **kw: Any) -> FieldDef:
    return FieldDef(slug, addr, label, kind, 0, 8, **kw)


def _hi(slug: str, addr: int, label: str, kind: str, **kw: Any) -> FieldDef:
    return FieldDef(slug, addr, label, kind, 8, 8, **kw)


def _bits(slug: str, addr: int, lo: int, bits: int, label: str, kind: str, **kw: Any) -> FieldDef:
    return FieldDef(slug, addr, label, kind, lo, bits, **kw)


def _build_fields() -> tuple[FieldDef, ...]:
    items: list[FieldDef] = [
        # 0x00 block: sensing calibration & save count
        _w("batt_voltage_sense_coeff", 0x00, "Battery voltage sense coefficient", "calibration"),
        _w("second_voltage_sense_coeff", 0x01, "Second voltage sense coefficient", "calibration", signed=True),
        _w("phase_a_current_sense_coeff", 0x02, "Phase A current sense coefficient", "calibration"),
        _w("line_current_sense_coeff", 0x03, "Line current sense coefficient", "calibration"),
        _w("phase_c_current_sense_coeff", 0x04, "Phase C current sense coefficient", "calibration"),
        _w("settings_save_count", 0x05, "Settings save count", "counter"),
        # 0x06 block (bits 0 and 3 of 0x06 are unassigned/reserved, preserved untouched)
        _bits("pulse_output_mode", 0x06, 1, 2, "Pulse output mode", "setting"),
        _bits("rs485_protocol", 0x06, 4, 4, "RS485 protocol", "setting"),
        _hi("antitheft_code_byte", 0x06, "Anti-theft code byte", "setting"),
        _lo("speed_loop_ki", 0x07, "Speed loop KI", "setting"),
        _hi("speed_loop_kp", 0x07, "Speed loop KP", "setting"),
        _lo("throttle_closed_v", 0x08, "Throttle closed voltage", "setting", scale=0.05, unit="V"),
        _hi("throttle_full_v", 0x08, "Throttle full voltage", "setting", scale=0.05, unit="V"),
        _w("feature_flags", 0x09, "Feature flags", "setting"),
        _w("accel_curve_interval_ms", 0x0A, "Acceleration curve update interval", "setting", scale=2.0, offset=2.0, unit="ms"),
        _bits("brake_input_mode", 0x0B, 0, 4, "Brake input mode", "setting"),
        _bits("motor_temp_sensor_type", 0x0B, 4, 3, "Motor temperature sensor type", "setting"),
        _bits("phase_exchange", 0x0B, 7, 1, "Phase exchange", "setting"),
        _bits("slowdown_strength", 0x0B, 8, 3, "Slow-down strength", "setting"),
        _bits("race_response", 0x0B, 11, 1, "Race response", "setting"),
        _bits("current_antitheft", 0x0B, 12, 1, "Current anti-theft", "setting"),
        _bits("park_mode", 0x0B, 13, 2, "Park mode", "setting"),
        _bits("motor_direction_reversed", 0x0B, 15, 1, "Motor direction reversed", "setting"),
        # 0x0C block
        _w("learned_phase_offset", 0x0C, "Learned phase offset", "calibration", scale=0.1),
        _w("empty_battery_point", 0x0D, "Empty-battery point", "setting"),
        _w("full_battery_point", 0x0E, "Full-battery point", "setting"),
        _lo("current_loop_start_ki", 0x0F, "Current loop start KI", "setting"),
        _hi("current_loop_mid_ki", 0x0F, "Current loop mid KI", "setting"),
        _lo("current_loop_max_ki", 0x10, "Current loop max KI", "setting"),
        _hi("current_loop_start_kp", 0x10, "Current loop start KP", "setting"),
        _lo("current_loop_mid_kp", 0x11, "Current loop mid KP", "setting"),
        _hi("current_loop_max_kp", 0x11, "Current loop max KP", "setting"),
        # 0x12 block
        _w("motor_inductance_ld", 0x12, "Motor inductance Ld", "calibration"),
        _w("alarm_delay", 0x13, "Alarm delay", "setting"),
        _lo("motor_pole_pairs", 0x14, "Motor pole pairs", "setting"),
        _hi("word_0x14_hi", 0x14, "Word 0x14 high byte", "unknown"),
        _w("high_gear_speed_rpm", 0x15, "High gear speed", "setting", unit="RPM"),
        _w("motor_rated_power_w", 0x16, "Motor rated power", "setting", unit="W"),
        _w("rated_battery_v", 0x17, "Rated battery voltage", "setting", scale=0.1, unit="V"),
        # 0x18 block
        _w("motor_rated_speed_rpm", 0x18, "Motor rated speed", "setting", unit="RPM"),
        _w("high_gear_line_current_a", 0x19, "High gear line current", "setting", scale=0.25, unit="A"),
        _bits("energy_feedback_mode", 0x1A, 0, 2, "Energy feedback mode", "setting"),
        _bits("throttle_response_profile", 0x1A, 2, 2, "Throttle response profile", "setting"),
        _bits("field_weakening_mode", 0x1A, 4, 2, "Field weakening mode", "setting"),
        _bits("config_0x1a_bits_6_7", 0x1A, 6, 2, "Word 0x1A config bits 6-7", "setting"),
        _bits("speed_pulses_per_rev", 0x1A, 8, 5, "Speed pulses per revolution", "setting"),
        _bits("gear_switch_mode", 0x1A, 13, 3, "Gear switch mode", "setting"),
        _w("motor_inductance_lq", 0x1B, "Motor inductance Lq", "calibration"),
        _w("battery_capacity_ah", 0x1C, "Battery capacity", "setting", unit="Ah"),
        _w("battery_internal_resistance", 0x1D, "Battery internal resistance", "setting"),
        # 0x1E block
        _w("fwd_rev_speed_ratio", 0x1E, "Forward/reverse speed ratio", "setting"),
        _w("low_voltage_cutoff_v", 0x1F, "Low-voltage cutoff", "setting", scale=0.1, unit="V"),
        _lo("custom_code_char_0", 0x20, "Custom code character 0", "identity"),
        _hi("custom_code_char_1", 0x20, "Custom code character 1", "identity"),
        _w("relay_delay_interlock_flags", 0x21, "Relay delay and interlock flags", "setting"),
        _lo("last_save_year", 0x22, "Last save year", "stamp", offset=2000.0),
        _hi("last_save_month", 0x22, "Last save month", "stamp"),
        _lo("last_save_day", 0x23, "Last save day", "stamp"),
        _hi("last_save_hour", 0x23, "Last save hour", "stamp"),
        # 0x24 block
        _lo("last_save_minute", 0x24, "Last save minute", "stamp"),
        _hi("last_save_second", 0x24, "Last save second", "stamp"),
        _w("over_voltage_cutoff_v", 0x25, "Over-voltage cutoff", "setting", scale=0.1, unit="V"),
        _w("boost_line_current_a", 0x26, "Boost line current", "setting", scale=0.25, unit="A"),
        _w("boost_phase_current_a", 0x27, "Boost phase current", "setting", scale=0.25, unit="A"),
        _w("low_gear_speed_rpm", 0x28, "Low gear speed", "setting", unit="RPM"),
        _w("reverse_speed_rpm", 0x29, "Reverse speed", "setting", unit="RPM"),
        # 0x2A block
        _w("mid_gear_speed_rpm", 0x2A, "Mid gear speed", "setting", unit="RPM"),
        _w("throttle_decel_step", 0x2B, "Throttle deceleration step", "setting"),
        _lo("throttle_release_response", 0x2C, "Throttle release response", "setting"),
        _hi("word_0x2c_hi", 0x2C, "Word 0x2C high byte", "unknown"),
        _w("high_gear_phase_current_a", 0x2D, "High gear phase current", "setting", scale=0.25, unit="A"),
        _w("analog_speed_output_coeff", 0x2E, "Analog speed output coefficient", "setting"),
        _w("throttle_accel_step", 0x2F, "Throttle acceleration step", "setting"),
        # 0x30 block
        _w("regen_current_normal_a", 0x30, "Regen current (normal)", "setting", unit="A"),
        _w("regen_current_max_a", 0x31, "Regen current (maximum)", "setting", unit="A"),
        _lo("low_gear_line_current_ratio", 0x32, "Low gear line current ratio", "setting", scale=PCT128, unit="%"),
        _hi("mid_gear_line_current_ratio", 0x32, "Mid gear line current ratio", "setting", scale=PCT128, unit="%"),
        _lo("low_gear_phase_current_ratio", 0x33, "Low gear phase current ratio", "setting", scale=PCT128, unit="%"),
        _hi("mid_gear_phase_current_ratio", 0x33, "Mid gear phase current ratio", "setting", scale=PCT128, unit="%"),
        _w("stall_protection_time", 0x34, "Stall protection time", "setting"),
        _w("speed_pulse_calibration", 0x35, "Speed pulse calibration", "setting"),
        # 0x63 block
        _w("second_line_current_limit", 0x63, "Second line current limit", "setting"),
        _w("second_phase_current_limit", 0x64, "Second phase current limit", "setting"),
        _lo("application_motor_type_code", 0x65, "Application / motor type code", "setting"),
        _hi("word_0x65_hi", 0x65, "Word 0x65 high byte", "unknown"),
        _w("temp_sense_coeff", 0x66, "Temperature sense coefficient", "calibration"),
        _w("production_max_voltage_v", 0x67, "Production maximum voltage", "identity", scale=0.1, unit="V"),
        _w("production_max_current_code", 0x68, "Production maximum current (ISMax)", "identity"),
        # 0x69 block
        _bits("boost_input_pin", 0x69, 12, 4, "Boost input pin", "setting"),
        _bits("cruise_input_pin", 0x69, 8, 4, "Cruise input pin", "setting"),
        _bits("sidestand_input_pin", 0x69, 4, 4, "Side-stand input pin", "setting"),
        _bits("park_input_pin", 0x69, 0, 4, "Park input pin", "setting"),
        _bits("forward_input_pin", 0x6A, 12, 4, "Forward input pin", "setting"),
        _bits("reverse_input_pin", 0x6A, 8, 4, "Reverse input pin", "setting"),
        _bits("high_speed_input_pin", 0x6A, 4, 4, "High speed input pin", "setting"),
        _bits("low_speed_input_pin", 0x6A, 0, 4, "Low speed input pin", "setting"),
        _bits("charge_input_pin", 0x6B, 12, 4, "Charge input pin", "setting"),
        _bits("antitheft_input_pin", 0x6B, 8, 4, "Anti-theft input pin", "setting"),
        _bits("seat_input_pin", 0x6B, 4, 4, "Seat input pin", "setting"),
        _bits("voltage_switch_input_pin", 0x6B, 0, 4, "Voltage switch input pin", "setting"),
        _w("speed_limiter_rpm", 0x6C, "Speed limiter target", "setting", unit="RPM"),
        _w("odometer_lo", 0x6D, "Odometer (low word)", "counter"),
        _lo("parameter_set_index", 0x6E, "Parameter set index", "identity"),
        _hi("special_code_char", 0x6E, "Special code character", "identity"),
        # 0x7C block
        _lo("feature_config_0", 0x7C, "Feature config byte 0", "setting"),
        _hi("feature_config_1", 0x7C, "Feature config byte 1", "setting"),
        _w("work_time_lo", 0x7D, "Work time (low word)", "counter"),
        _w("work_time_hi", 0x7E, "Work time (high word)", "counter"),
        _w("info_checksum_lo", 0x7F, "Info checksum (low word)", "identity"),
        _w("info_checksum_hi", 0x80, "Info checksum (high word)", "identity"),
        _w("odometer_hi", 0x81, "Odometer (high word)", "counter"),
        # 0x82 block
        _w("throttle_voltage_live_v", 0x82, "Throttle voltage (live)", "live", scale=0.01, unit="V"),
        _w("over_voltage_restore_v", 0x83, "Over-voltage restore", "setting", scale=0.1, unit="V"),
        _lo("motor_temp_limit_c", 0x84, "Motor temperature limit", "setting", unit="C"),
        _hi("motor_temp_restore_c", 0x84, "Motor temperature restore", "setting", unit="C"),
        _lo("controller_temp_limit_c", 0x85, "Controller temperature limit", "setting", unit="C"),
        _hi("controller_temp_restore_c", 0x85, "Controller temperature restore", "setting", unit="C"),
        _bits("can_config", 0x86, 0, 6, "CAN configuration", "setting"),
        _bits("word_0x86_bits_6_7", 0x86, 6, 2, "Word 0x86 bits 6-7", "unknown"),
        _hi("firmware_char_0", 0x86, "Firmware version character 0", "identity"),
        _lo("firmware_char_1", 0x87, "Firmware version character 1", "identity"),
        _hi("software_version", 0x87, "Software version", "identity"),
        # 0x88..0x91 power curve (0..9000 RPM; 0x91 high byte is unassigned)
        _lo("power_curve_0_rpm", 0x88, "Power curve at 0 RPM", "setting", unit="%"),
    ]
    for i in range(18):
        rpm = 500 * (i + 1)
        addr = 0x88 + (1 + i) // 2
        if (3 + i) % 2:
            items.append(_hi(f"power_curve_{rpm}_rpm", addr, f"Power curve at {rpm} RPM", "setting", unit="%"))
        else:
            items.append(_lo(f"power_curve_{rpm}_rpm", addr, f"Power curve at {rpm} RPM", "setting", unit="%"))
    # 0x92..0x9B regen curve (0..9500 RPM, signed int8 %)
    for i in range(20):
        rpm = 500 * i
        addr = 0x92 + i // 2
        if i % 2 == 0:
            items.append(_lo(f"regen_curve_{rpm}_rpm", addr, f"Regen curve at {rpm} RPM", "setting", unit="%", signed=True))
        else:
            items.append(_hi(f"regen_curve_{rpm}_rpm", addr, f"Regen curve at {rpm} RPM", "setting", unit="%", signed=True))
    items.extend([
        # 0x9C block
        _bits("motor_type_const_an", 0x9C, 0, 5, "Motor type constant AN", "calibration"),
        _bits("relay_output_enabled", 0x9C, 5, 1, "Relay output enabled", "setting"),
        _bits("noload_mode", 0x9C, 6, 2, "No-load mode", "setting"),
        _bits("motor_matching_lm", 0x9C, 8, 6, "Motor matching LM", "calibration"),
        _bits("word_0x9c_bits_14_15", 0x9C, 14, 2, "Word 0x9C bits 14-15", "unknown"),
        _w("initial_voltage", 0x9D, "Initial voltage", "calibration", signed=True),
        _w("turtle_speed_current_coeff", 0x9E, "Turtle-speed current coefficient", "setting"),
        _lo("voltage_selection_ratio", 0x9F, "Voltage selection ratio", "setting"),
        _hi("word_0x9f_hi", 0x9F, "Word 0x9F high byte", "unknown"),
        _lo("command_marker", 0xA0, "Command register marker (0x88)", "command"),
        _hi("command_last", 0xA0, "Command register last system command", "command"),
    ])
    for i, addr in enumerate(range(0xA1, 0xAB)):
        items.append(_w(f"serial_word_{i}", addr, f"Serial number word {i} (redacted)", "identity", redacted=True))
    items.append(_w("pin_check_register", 0xAB, "PIN check register (temporary)", "live", redacted=True))
    for i, addr in enumerate(range(0xAC, 0xB2)):
        items.append(_w(f"binding_word_{i}", addr, f"PIN / phone binding word {i} (redacted)", "binding", redacted=True))
    items.extend([
        _w("word_0xb2", 0xB2, "Word 0xB2", "unknown"),
        _w("word_0xb3", 0xB3, "Word 0xB3", "unknown"),
    ])
    for i in range(8):
        addr = 0xB4 + i // 2
        if i % 2 == 0:
            items.append(_lo(f"onewire_seq_{i}", addr, f"One-wire sequence byte {i}", "setting"))
        else:
            items.append(_hi(f"onewire_seq_{i}", addr, f"One-wire sequence byte {i}", "setting"))
    items.extend([
        _w("onewire_field_positions", 0xB8, "One-wire field positions", "setting"),
        _w("settings_digest_0xb9", 0xB9, "Settings digest (firmware-internal, recomputed on Save)", "identity"),
        _lo("onewire_pulse_width", 0xBA, "One-wire pulse width", "setting"),
        _hi("onewire_pulse_period", 0xBA, "One-wire pulse period", "setting"),
        _w("onewire_current_coeff", 0xBB, "One-wire current coefficient", "setting"),
        _w("park_seat_release_timing", 0xBC, "Park and seat release timing", "setting"),
        _lo("low_soc_limit_stage_1", 0xBD, "Low-SOC limit stage 1", "setting"),
        _hi("low_soc_limit_stage_2", 0xBD, "Low-SOC limit stage 2", "setting"),
        # 0xBE block
        _bits("low_batt_current_limit_method", 0xBE, 0, 8, "Low-battery current limiting method", "setting"),
        _bits("config_0xbe_bits_8_11", 0xBE, 8, 4, "Word 0xBE config bits 8-11", "setting"),
        _bits("eco_accel_coeff", 0xBE, 12, 4, "ECO acceleration coefficient", "setting"),
        _w("boost_duration_s", 0xBF, "Boost duration", "setting", scale=1.0 / 500.0, unit="s"),
        _w("boost_release_delay_s", 0xC0, "Boost release delay", "setting", scale=1.0 / 500.0, unit="s"),
        _w("park_time_s", 0xC1, "Park time", "setting", scale=1.0 / 500.0, unit="s"),
        _w("inverse_time", 0xC2, "Inverse time", "setting"),
        _w("torque_signal_cal", 0xC3, "Torque signal calibration", "calibration"),
        # 0xC4 block
        _w("self_learn_voltage_lo", 0xC4, "Self-learn voltage low", "calibration"),
        _w("self_learn_voltage_hi", 0xC5, "Self-learn voltage high", "calibration"),
        _w("slowdown_rpm", 0xC6, "Slow-down RPM", "setting"),
        _w("start_current", 0xC7, "Start current", "setting"),
        _w("throttle_insert", 0xC8, "Throttle insert", "setting"),
        _lo("exit_follow_speed_rpm", 0xC9, "Exit follow speed", "setting", unit="RPM"),
        _hi("reverse_current_ratio", 0xC9, "Reverse current ratio", "setting"),
        # 0xCA block
        _lo("angle_learn", 0xCA, "Angle learn", "calibration"),
        _bits("speed_limit_input_pin", 0xCA, 8, 4, "Speed limit input pin", "setting"),
        _bits("repair_input_pin", 0xCA, 12, 4, "Repair input pin", "setting"),
        _lo("can_detect_timing", 0xCB, "CAN detect timing", "setting"),
        _hi("gear_temp_mode_bits", 0xCB, "Gear and temperature mode bits", "setting"),
        _lo("learn_throttle", 0xCC, "Learn throttle", "calibration"),
        _hi("speed_limit_min_capacity", 0xCC, "Speed limit minimum capacity", "setting"),
        _lo("speed_limit_start_capacity", 0xCD, "Speed limit start capacity", "setting"),
        _hi("speed_limit_by_capacity", 0xCD, "Speed limit by capacity", "setting"),
        _lo("speed_limit_max_coeff", 0xCE, "Speed limit max coefficient", "setting"),
        _bits("slowdown_coeff", 0xCE, 8, 4, "Slow-down coefficient", "setting"),
        _bits("battery_type_select", 0xCE, 12, 4, "Battery type select", "setting"),
        _w("reverse_accel", 0xCF, "Reverse acceleration", "setting"),
        # 0xD0 block
        _lo("onewire_data_0", 0xD0, "One-wire data byte 0", "setting"),
        _hi("onewire_data_1", 0xD0, "One-wire data byte 1", "setting"),
        _lo("position_sensor_type", 0xD1, "Position sensor type", "setting"),
        _hi("average_power_live_w", 0xD1, "Average power (live)", "live", scale=4.0, unit="W"),
        _lo("tire_aspect_ratio", 0xD2, "Tire aspect ratio", "setting", unit="%"),
        _hi("rim_diameter_in", 0xD2, "Rim diameter", "setting", unit="in"),
        _lo("average_speed_live", 0xD3, "Average speed (live)", "live"),
        _hi("tire_width_mm", 0xD3, "Tire width", "setting", unit="mm"),
        _w("reduction_ratio", 0xD4, "Drivetrain reduction ratio", "setting", scale=0.001),
        _w("onewire_config", 0xD5, "One-wire configuration", "setting"),
    ])
    return tuple(items)


FIELDS: tuple[FieldDef, ...] = _build_fields()
FIELDS_BY_SLUG: dict[str, FieldDef] = {f.slug: f for f in FIELDS}
FIELDS_BY_ADDR: dict[int, list[FieldDef]] = {}
for _fld in FIELDS:
    FIELDS_BY_ADDR.setdefault(_fld.addr, []).append(_fld)
assert len(FIELDS_BY_SLUG) == len(FIELDS), "duplicate FarDriver field slug"


def _build_base_edit_specs() -> dict[str, EditSpec]:
    specs: dict[str, EditSpec] = {
        # Comfort (6)
        "throttle_accel_step": EditSpec("throttle_accel_step", "comfort", 2, 224, step=1),
        "throttle_decel_step": EditSpec("throttle_decel_step", "comfort", 4, 224, step=1),
        "throttle_release_response": EditSpec("throttle_release_response", "comfort", 0, 192, step=1),
        "accel_curve_interval_ms": EditSpec("accel_curve_interval_ms", "comfort", 10, 2002, step=2),
        "throttle_response_profile": EditSpec("throttle_response_profile", "comfort", 0, 2, step=1),
        "eco_accel_coeff": EditSpec("eco_accel_coeff", "comfort", 1, 8, step=1, requires_nonzero=True),
        # Caution: gear ratios, boost delay, regen, battery gauge
        "low_gear_line_current_ratio": EditSpec("low_gear_line_current_ratio", "caution", 10.0, 100.0),
        "mid_gear_line_current_ratio": EditSpec("mid_gear_line_current_ratio", "caution", 10.0, 100.0),
        "low_gear_phase_current_ratio": EditSpec("low_gear_phase_current_ratio", "caution", 10.0, 100.0),
        "mid_gear_phase_current_ratio": EditSpec("mid_gear_phase_current_ratio", "caution", 10.0, 100.0),
        "boost_release_delay_s": EditSpec("boost_release_delay_s", "caution", 10.0, 120.0),
        # Only 1 (off) and 2 (brake regen / EABS) are allowed; 0 (undocumented follow)
        # and 3 (throttle-off regen) are excluded by policy.
        "energy_feedback_mode": EditSpec("energy_feedback_mode", "caution", 1, 2, step=1),
        "regen_current_normal_a": EditSpec("regen_current_normal_a", "caution", 0, 10, step=1),
        "regen_current_max_a": EditSpec("regen_current_max_a", "caution", 0, 20, step=1),
        "battery_capacity_ah": EditSpec("battery_capacity_ah", "caution", 20, 250, step=1),
        "empty_battery_point": EditSpec("empty_battery_point", "caution", 768, 1024, step=1),
        "full_battery_point": EditSpec("full_battery_point", "caution", 1024, 1536, step=1),
    }
    for rpm in CURVE_RPMS:
        slug = f"regen_curve_{rpm}_rpm"
        specs[slug] = EditSpec(slug, "caution", -30, 0, step=1)
    return specs


BASE_EDIT_SPECS: dict[str, EditSpec] = _build_base_edit_specs()

FACTORY_CURRENT_SLUGS: tuple[str, ...] = (
    "high_gear_line_current_a",
    "high_gear_phase_current_a",
    "boost_line_current_a",
    "boost_phase_current_a",
)
FACTORY_SPEED_SLUGS: tuple[str, ...] = (
    "low_gear_speed_rpm",
    "mid_gear_speed_rpm",
    "high_gear_speed_rpm",
    "speed_limiter_rpm",
)
FACTORY_ONLY_SLUGS: frozenset[str] = frozenset(
    FACTORY_CURRENT_SLUGS
    + FACTORY_SPEED_SLUGS
    + ("boost_duration_s",)
    + tuple(f"power_curve_{rpm}_rpm" for rpm in CURVE_RPMS)
)
ALL_EDITABLE_SLUGS: frozenset[str] = frozenset(BASE_EDIT_SPECS) | FACTORY_ONLY_SLUGS
assert all(s in FIELDS_BY_SLUG and FIELDS_BY_SLUG[s].kind == "setting" for s in ALL_EDITABLE_SLUGS)
EDITABLE_ADDRS: frozenset[int] = frozenset(FIELDS_BY_SLUG[s].addr for s in ALL_EDITABLE_SLUGS)
assert COMMAND_ADDR not in EDITABLE_ADDRS
assert DIGEST_ADDR not in EDITABLE_ADDRS
assert PIN_CHECK_ADDR not in EDITABLE_ADDRS
assert not (EDITABLE_ADDRS & SERIAL_ADDRS)
assert not (EDITABLE_ADDRS & BINDING_ADDRS)


# --------------------------------------------------------------------------- CRC & wire frames


def crc16_fardriver(data: bytes, init: int = CRC_INIT) -> int:
    """CRC-16/MODBUS (reflected poly ``0xA001``) seeded with ``0x7F3C``."""
    crc = init & 0xFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 1:
                crc = (crc >> 1) ^ CRC_POLY
            else:
                crc >>= 1
    return crc & 0xFFFF


def crc16_fardriver_bytes(data: bytes) -> bytes:
    """Return the 2-byte little-endian CRC-16/MODBUS-``0x7F3C`` trailer."""
    c = crc16_fardriver(data)
    return bytes((c & 0xFF, c >> 8))


def verify_status_frame(frame: bytes) -> bool:
    """Return True if *frame* is a valid 16-byte new-format ``0xAA`` status frame."""
    return (
        len(frame) == 16
        and frame[0] == 0xAA
        and bool(frame[1] & 0x80)
        and crc16_fardriver_bytes(frame[:14]) == frame[14:16]
    )


def encode_command_frame(cmd: int, sub: int, v1: int, v2: int) -> bytes:
    """Build an 8-byte FarDriver command frame (``AA cmd ~cmd sub v1 v2 sum ~sum``)."""
    for name, val in (("cmd", cmd), ("sub", sub), ("v1", v1), ("v2", v2)):
        if not isinstance(val, int) or isinstance(val, bool) or not 0 <= val <= 0xFF:
            raise ValueError(f"{name} must be an integer in 0..255")
    body = bytes((0xAA, cmd, (~cmd) & 0xFF, sub, v1, v2))
    s = sum(body) & 0xFF
    return body + bytes((s, (~s) & 0xFF))


def encode_write_word_frame(addr: int, value: int) -> bytes:
    """Build an offline 8-byte RAM-only single-word write frame (``AA C6 addr addr lo hi crc``).

    Refuses ``0xA0`` (system commands / Save / factory reset), ``0xB9``
    (firmware-internal digest), serial, PIN/binding, and every address outside
    the editable setting allowlist.
    """
    if not isinstance(addr, int) or isinstance(addr, bool) or addr not in EDITABLE_ADDRS:
        raise ValueError(f"refusing to encode write frame for non-editable address 0x{addr:02X}")
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 0xFFFF:
        raise ValueError("value must be an integer in 0..65535")
    body = bytes((0xAA, 0xC6, addr, addr, value & 0xFF, (value >> 8) & 0xFF))
    return body + crc16_fardriver_bytes(body)


# --------------------------------------------------------------------------- Parsing & identity


@dataclass(frozen=True)
class HebImage:
    raw: bytes
    words: dict[int, int]
    extended: bytes

    @property
    def sha256(self) -> str:
        return hashlib.sha256(self.raw).hexdigest()


def parse_heb(data: bytes) -> HebImage:
    """Parse a 696-byte official compact FarDriver ``.heb`` parameter backup."""
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise ValueError("HEB input must be bytes")
    raw = bytes(data)
    if len(raw) != HEB_SIZE:
        raise ValueError(
            f"invalid FarDriver .heb size: got {len(raw)} bytes, expected exactly {HEB_SIZE} "
            f"({MAIN_SIZE}-byte main section + {EXTENDED_SIZE}-byte extended section)"
        )
    unpacked = struct.unpack(f"<{MAIN_WORD_COUNT}H", raw[:MAIN_SIZE])
    words = dict(zip(HEB_ADDRS, unpacked, strict=True))
    return HebImage(raw=raw, words=words, extended=raw[MAIN_SIZE:])


def serialize_heb(words: dict[int, int], extended: bytes) -> bytes:
    """Serialize 156 main words plus 384 extended bytes into a 696-byte ``.heb``."""
    if len(extended) != EXTENDED_SIZE:
        raise ValueError(f"extended section must be {EXTENDED_SIZE} bytes, got {len(extended)}")
    packed = struct.pack(f"<{MAIN_WORD_COUNT}H", *(words[a] & 0xFFFF for a in HEB_ADDRS))
    return packed + extended


def _ascii_char(code: int) -> str:
    return chr(code) if 32 <= code < 127 else "?"


def extract_identity(words: dict[int, int]) -> dict[str, Any]:
    """Decode non-PII controller identity plus redacted serial/binding metadata."""
    fw0 = _ascii_char((words[0x86] >> 8) & 0xFF)
    fw1 = _ascii_char(words[0x87] & 0xFF)
    sw = (words[0x87] >> 8) & 0xFF
    fw_key = f"{fw0}{fw1}{sw}"
    cc0 = _ascii_char(words[0x20] & 0xFF)
    cc1 = _ascii_char((words[0x20] >> 8) & 0xFF)
    sp = _ascii_char((words[0x6E] >> 8) & 0xFF)

    serial_raw = b"".join(words[a].to_bytes(2, "little") for a in sorted(SERIAL_ADDRS))
    serial_trimmed = serial_raw.split(b"\x00", 1)[0].rstrip(b"\xff")
    serial_present = len(serial_trimmed) > 0
    serial_digest = hashlib.sha256(serial_trimmed).hexdigest()[:12] if serial_present else None

    binding_raw = b"".join(words[a].to_bytes(2, "little") for a in sorted(BINDING_ADDRS))
    # Empty FarDriver binding store holds 0x0000 at 0xAC and 0x00B0 (chr(0xB0+0)) at 0xAD.
    binding_nonempty = any(
        (addr == 0xAD and words[addr] not in (0x0000, 0x00B0, 0xFFFF))
        or (addr != 0xAD and words[addr] not in (0x0000, 0xFFFF))
        for addr in sorted(BINDING_ADDRS)
    )
    binding_digest = hashlib.sha256(binding_raw).hexdigest()[:12]

    sb = [x for a in SAVE_TIME_ADDRS for x in (words[a] & 0xFF, (words[a] >> 8) & 0xFF)]
    stamp_valid = (
        0 <= sb[0] <= 99
        and 1 <= sb[1] <= 12
        and 1 <= sb[2] <= 31
        and sb[3] <= 23
        and sb[4] <= 59
        and sb[5] <= 59
    )
    last_save = (
        f"20{sb[0]:02d}-{sb[1]:02d}-{sb[2]:02d} {sb[3]:02d}:{sb[4]:02d}:{sb[5]:02d}"
        if stamp_valid
        else None
    )

    return {
        "firmware_code": f"{fw0}{fw1}",
        "software_version": sw,
        "firmware_id": fw_key,
        "firmware_verified": fw_key in VERIFIED_FIRMWARES,
        "firmware_note": VERIFIED_FIRMWARES.get(fw_key),
        "custom_code": f"{cc0}{cc1}",
        "special_code": sp,
        "production_max_voltage_v": round(words[0x67] * 0.1, 1),
        "production_max_current_code": words[0x68],
        "parameter_set_index": words[0x6E] & 0xFF,
        "settings_save_count": words[0x05],
        "last_save_timestamp": last_save,
        "command_register_0xa0": f"0x{words[COMMAND_ADDR]:04X}",
        "settings_digest_0xb9": f"0x{words[DIGEST_ADDR]:04X}",
        "settings_digest_0xb9_recomputed": False,
        "serial_present": serial_present,
        "serial_length": len(serial_trimmed),
        "serial_sha256_prefix": serial_digest,
        "binding_store_nonempty": binding_nonempty,
        "binding_store_sha256_prefix": binding_digest,
    }


def _extended_summary(extended: bytes) -> dict[str, Any]:
    ext_words = struct.unpack(f"<{EXTENDED_WORD_COUNT}H", extended)
    nonzero = [[i, v] for i, v in enumerate(ext_words) if v != 0]
    return {
        "byte_length": len(extended),
        "word_count": EXTENDED_WORD_COUNT,
        "nonzero_word_count": len(nonzero),
        "nonzero_words_sample": nonzero[:32],
        "sha256": hashlib.sha256(extended).hexdigest(),
    }


def effective_edit_specs(factory_words: dict[int, int] | None = None) -> dict[str, EditSpec]:
    """Return allowed edit specs; factory-dependent fields are added only with *factory_words*."""
    specs = dict(BASE_EDIT_SPECS)
    if factory_words is None:
        return specs

    lim = int(FIELDS_BY_SLUG["speed_limiter_rpm"].decode(factory_words[0x6C]))
    if lim > 0:
        specs["low_gear_speed_rpm"] = EditSpec(
            "low_gear_speed_rpm", "caution", min(300, lim), lim, step=1, factory_clamped=True
        )
        specs["mid_gear_speed_rpm"] = EditSpec(
            "mid_gear_speed_rpm", "caution", min(300, lim), lim, step=1, factory_clamped=True
        )
        specs["high_gear_speed_rpm"] = EditSpec(
            "high_gear_speed_rpm", "caution", min(500, lim), lim, step=1, factory_clamped=True
        )
        specs["speed_limiter_rpm"] = EditSpec(
            "speed_limiter_rpm", "caution", min(1000, lim), lim, step=1, factory_clamped=True
        )
        for rpm in CURVE_RPMS:
            if rpm < lim:
                slug = f"power_curve_{rpm}_rpm"
                specs[slug] = EditSpec(slug, "high", 0, 100, step=1, factory_clamped=True)

    boost_dur = float(FIELDS_BY_SLUG["boost_duration_s"].decode(factory_words[0xBF]))
    specs["boost_duration_s"] = EditSpec(
        "boost_duration_s", "caution", 0.0, round(2.0 * boost_dur, 3), factory_clamped=True
    )

    for slug in FACTORY_CURRENT_SLUGS:
        fld = FIELDS_BY_SLUG[slug]
        fval = float(fld.decode(factory_words[fld.addr]))
        if fval > 0:
            specs[slug] = EditSpec(
                slug, "high", round(fval / 2.0, 2), fval, step=0.25, factory_clamped=True
            )
    return specs


def _implausible_base_fields(words: dict[int, int]) -> list[str]:
    bad: list[str] = []
    for slug, spec in BASE_EDIT_SPECS.items():
        fld = FIELDS_BY_SLUG[slug]
        val = float(fld.decode(words[fld.addr]))
        if spec.requires_nonzero and val == 0:
            continue
        if not (spec.lo - 1e-6 <= val <= spec.hi + 1e-6):
            bad.append(f"{slug}={val} (expected {spec.lo}..{spec.hi})")
    return bad


def check_invariants(
    words: dict[int, int],
    *,
    factory_words: dict[int, int] | None = None,
    touched_slugs: set[str] | None = None,
) -> list[str]:
    """Check cross-field safety invariants; if *touched_slugs* is set, check touched groups."""
    issues: list[str] = []

    def want(group: set[str]) -> bool:
        return touched_slugs is None or bool(touched_slugs & group)

    def val(slug: str) -> float:
        f = FIELDS_BY_SLUG[slug]
        return float(f.decode(words[f.addr]))

    if want(set(FACTORY_CURRENT_SLUGS)):
        if factory_words is not None:
            for slug in FACTORY_CURRENT_SLUGS:
                f = FIELDS_BY_SLUG[slug]
                fval = float(f.decode(factory_words[f.addr]))
                if val(slug) > fval + 1e-6:
                    issues.append(f"{slug} ({val(slug)} A) exceeds factory ceiling ({fval} A)")
        if val("boost_line_current_a") < val("high_gear_line_current_a") - 1e-6:
            issues.append("boost_line_current_a must not be below high_gear_line_current_a")
        if val("boost_phase_current_a") < val("high_gear_phase_current_a") - 1e-6:
            issues.append("boost_phase_current_a must not be below high_gear_phase_current_a")

    if want(set(FACTORY_SPEED_SLUGS)):
        lo_s = val("low_gear_speed_rpm")
        mid_s = val("mid_gear_speed_rpm")
        hi_s = val("high_gear_speed_rpm")
        lim = val("speed_limiter_rpm")
        top = (
            float(FIELDS_BY_SLUG["speed_limiter_rpm"].decode(factory_words[0x6C]))
            if factory_words is not None
            else lim
        )
        if not (lo_s <= mid_s <= hi_s <= lim <= top):
            issues.append(
                f"gear speeds must satisfy low ({lo_s}) <= mid ({mid_s}) <= "
                f"high ({hi_s}) <= limiter ({lim}) <= ceiling ({top}) RPM"
            )

    if want({"regen_current_normal_a", "regen_current_max_a"}):
        if val("regen_current_max_a") < val("regen_current_normal_a"):
            issues.append("regen_current_max_a must not be below regen_current_normal_a")

    if want({"empty_battery_point", "full_battery_point"}):
        if val("empty_battery_point") >= val("full_battery_point"):
            issues.append("empty_battery_point must be strictly below full_battery_point")

    pc_group = {f"power_curve_{r}_rpm" for r in CURVE_RPMS} | {"speed_limiter_rpm"}
    if want(pc_group):
        top_rpm = (
            int(FIELDS_BY_SLUG["speed_limiter_rpm"].decode(factory_words[0x6C]))
            if factory_words is not None
            else int(val("speed_limiter_rpm"))
        )
        rpms = [r for r in CURVE_RPMS if r <= top_rpm]
        pts = [val(f"power_curve_{r}_rpm") for r in rpms]
        for i in range(1, len(pts)):
            if pts[i] > pts[i - 1]:
                issues.append(
                    f"power curve must not rise with RPM "
                    f"({rpms[i - 1]} RPM {pts[i - 1]}% -> {rpms[i]} RPM {pts[i]}%)"
                )
                break
    return issues


# --------------------------------------------------------------------------- Verify / Inspect / Diff


def verify_heb(
    data: bytes,
    *,
    factory_data: bytes | None = None,
) -> dict[str, Any]:
    """Verify structure, layout plausibility, and cross-field invariants of a ``.heb`` file."""
    img = parse_heb(data)
    factory_img = parse_heb(factory_data) if factory_data is not None else None
    ident = extract_identity(img.words)
    errors: list[str] = []
    warnings: list[str] = []

    if all(b == 0 for b in img.raw) or all(b == 0xFF for b in img.raw):
        errors.append("HEB image is blank (all 0x00 or all 0xFF)")

    fw_code = ident["firmware_code"]
    if not (fw_code[0].isalnum() and fw_code[1].isalnum()):
        warnings.append(
            f"firmware code {fw_code!r} at 0x86..0x87 is not alphanumeric; "
            "file may use a non-standard raw-0..155 export layout instead of official compact HEB"
        )
    if (img.words[COMMAND_ADDR] & 0xFF) not in (0x00, 0x88):
        warnings.append(
            f"command register 0xA0 low byte is 0x{img.words[COMMAND_ADDR] & 0xFF:02X} "
            "(expected 0x88 or 0x00 on compact HEB)"
        )
    if not ident["firmware_verified"]:
        warnings.append(
            f"firmware {ident['firmware_id']!r} is not on the hardware-verified list "
            f"({', '.join(sorted(VERIFIED_FIRMWARES))}); edits require allow_untested_firmware"
        )

    implausible = _implausible_base_fields(img.words)
    if implausible:
        warnings.append(
            f"{len(implausible)} allowlisted base setting(s) sit outside typical ranges "
            f"(first 4: {', '.join(implausible[:4])})"
        )

    invariants = check_invariants(
        img.words, factory_words=factory_img.words if factory_img else None
    )
    warnings.extend(f"invariant: {msg}" for msg in invariants)

    if factory_img is not None:
        f_ident = extract_identity(factory_img.words)
        if f_ident["firmware_id"] != ident["firmware_id"]:
            errors.append(
                f"factory HEB firmware {f_ident['firmware_id']!r} does not match "
                f"source firmware {ident['firmware_id']!r}"
            )

    warnings.append(
        "FarDriver .heb carries no whole-file checksum; word 0xB9 is a firmware-internal "
        "settings digest recomputed by the controller on Save (not recomputed offline)."
    )

    return {
        "ok": len(errors) == 0,
        "format": "fardriver-heb-compact-696",
        "size": len(img.raw),
        "sha256": img.sha256,
        "container_checksum": "absent",
        "settings_digest_0xb9": ident["settings_digest_0xb9"],
        "settings_digest_0xb9_recomputed": False,
        "identity": ident,
        "extended_section": _extended_summary(img.extended),
        "implausible_base_fields": implausible,
        "invariant_issues": invariants,
        "errors": errors,
        "warnings": warnings,
    }


def _field_risk(slug: str, specs: dict[str, EditSpec]) -> str:
    if slug in specs:
        return specs[slug].tier
    if slug in FACTORY_ONLY_SLUGS:
        return "factory_required"
    return "readonly"


def inspect_heb(
    data: bytes,
    source_path: str | None = None,
    *,
    kind: str | None = None,
    editable_only: bool = False,
    factory_data: bytes | None = None,
) -> dict[str, Any]:
    """Read-only decoded inspection of a 696-byte FarDriver ``.heb`` file."""
    if kind is not None and kind not in KIND_ORDER:
        raise ValueError(f"unknown kind {kind!r}; expected one of {', '.join(KIND_ORDER)}")
    img = parse_heb(data)
    factory_img = parse_heb(factory_data) if factory_data is not None else None
    specs = effective_edit_specs(factory_img.words if factory_img else None)
    verification = verify_heb(data, factory_data=factory_data)

    rows: list[dict[str, Any]] = []
    for fld in FIELDS:
        risk = _field_risk(fld.slug, specs)
        if kind is not None and fld.kind != kind:
            continue
        if editable_only and risk == "readonly":
            continue
        spec = specs.get(fld.slug)
        if fld.redacted:
            value: Any = "<redacted>"
            raw_val: Any = None
        else:
            value = fld.decode(img.words[fld.addr])
            raw_val = fld.extract_raw(img.words[fld.addr])
        row: dict[str, Any] = {
            "slug": fld.slug,
            "addr": f"0x{fld.addr:02X}",
            "word_index": HEB_ADDR_TO_INDEX[fld.addr],
            "byte_offset": HEB_ADDR_TO_INDEX[fld.addr] * 2,
            "lo_bit": fld.lo,
            "bits": fld.bits,
            "label": fld.label,
            "kind": fld.kind,
            "risk": risk,
            "value": value,
            "raw": raw_val,
            "unit": fld.unit,
        }
        if fld.slug == "throttle_response_profile" and isinstance(raw_val, int):
            row["meaning"] = THROTTLE_PROFILES.get(raw_val, "unknown")
        elif fld.slug == "energy_feedback_mode" and isinstance(raw_val, int):
            row["meaning"] = ENERGY_FEEDBACK_MODES.get(raw_val, "unknown")
        if spec is not None:
            row["limits"] = {
                "min": spec.lo,
                "max": spec.hi,
                "step": spec.step,
                "requires_nonzero": spec.requires_nonzero,
                "factory_clamped": spec.factory_clamped,
            }
        rows.append(row)

    return {
        "writes_file": False,
        "format": "fardriver-heb-compact-696",
        "path": source_path,
        "size": len(img.raw),
        "sha256": img.sha256,
        "factory_sha256": factory_img.sha256 if factory_img else None,
        "identity": verification["identity"],
        "extended_section": verification["extended_section"],
        "verification": {
            "ok": verification["ok"],
            "errors": verification["errors"],
            "warnings": verification["warnings"],
        },
        "field_count_total": len(FIELDS),
        "field_count_shown": len(rows),
        "editable_count_active": len(specs),
        "editable_count_factory_only": len(FACTORY_ONLY_SLUGS),
        "fields": rows,
        "flash_ready": False,
        "hardware_tested": False,
        "upstream_source": UPSTREAM_SOURCE,
    }


def diff_hebs(data_a: bytes, data_b: bytes) -> dict[str, Any]:
    """Compare two 696-byte FarDriver ``.heb`` files field-by-field (redacting PII)."""
    img_a = parse_heb(data_a)
    img_b = parse_heb(data_b)
    changes_by_kind: dict[str, list[dict[str, Any]]] = {}
    total_field_changes = 0
    for addr in HEB_ADDRS:
        wa, wb = img_a.words[addr], img_b.words[addr]
        if wa == wb:
            continue
        covered_mask = 0
        for fld in FIELDS_BY_ADDR.get(addr, ()):
            covered_mask |= ((1 << fld.bits) - 1) << fld.lo
            ra, rb = fld.extract_raw(wa), fld.extract_raw(wb)
            if ra == rb:
                continue
            total_field_changes += 1
            entry: dict[str, Any] = {
                "slug": fld.slug,
                "addr": f"0x{addr:02X}",
                "label": fld.label,
                "kind": fld.kind,
                "unit": fld.unit,
                "redacted": fld.redacted,
            }
            if fld.redacted:
                entry["changed"] = True
            else:
                entry["old"] = fld.decode(wa)
                entry["new"] = fld.decode(wb)
                entry["old_raw"] = ra
                entry["new_raw"] = rb
            changes_by_kind.setdefault(fld.kind, []).append(entry)
        gap_mask = 0xFFFF & ~covered_mask
        if gap_mask and (wa & gap_mask) != (wb & gap_mask):
            total_field_changes += 1
            changes_by_kind.setdefault("unknown", []).append({
                "slug": f"word_0x{addr:02x}_reserved_bits",
                "addr": f"0x{addr:02X}",
                "label": f"Reserved/unassigned bits (mask 0x{gap_mask:04X})",
                "kind": "unknown",
                "unit": "",
                "redacted": False,
                "old": f"0x{wa & gap_mask:04X}",
                "new": f"0x{wb & gap_mask:04X}",
            })

    ext_a = struct.unpack(f"<{EXTENDED_WORD_COUNT}H", img_a.extended)
    ext_b = struct.unpack(f"<{EXTENDED_WORD_COUNT}H", img_b.extended)
    ext_diffs = [
        {"index": i, "old": ext_a[i], "new": ext_b[i]}
        for i in range(EXTENDED_WORD_COUNT)
        if ext_a[i] != ext_b[i]
    ]
    byte_diffs = sum(1 for a, b in zip(img_a.raw, img_b.raw, strict=True) if a != b)

    return {
        "writes_file": False,
        "format": "fardriver-heb-compact-696",
        "sha256_a": img_a.sha256,
        "sha256_b": img_b.sha256,
        "identity_a": extract_identity(img_a.words),
        "identity_b": extract_identity(img_b.words),
        "byte_identical": img_a.raw == img_b.raw,
        "changed_byte_count": byte_diffs,
        "changed_field_count": total_field_changes,
        "changes_by_kind": {k: changes_by_kind[k] for k in KIND_ORDER if k in changes_by_kind},
        "extended_section_changed_words": len(ext_diffs),
        "extended_section_diffs": ext_diffs[:64],
        "flash_ready": False,
        "hardware_tested": False,
        "upstream_source": UPSTREAM_SOURCE,
    }


# --------------------------------------------------------------------------- Bounded editing


@dataclass(frozen=True)
class EditResult:
    source_sha256: str
    output_sha256: str
    output_bytes: bytes
    factory_sha256: str | None
    identity: dict[str, Any]
    applied_edits: tuple[dict[str, Any], ...]
    changed_word_addrs: tuple[int, ...]
    changed_byte_count: int
    highest_risk_tier: str | None
    ram_write_frames: tuple[dict[str, Any], ...]
    warnings: tuple[str, ...]

    def metadata_dict(self) -> dict[str, Any]:
        return {
            "format": "fardriver-heb-compact-696",
            "source_sha256": self.source_sha256,
            "output_sha256": self.output_sha256,
            "factory_sha256": self.factory_sha256,
            "size": len(self.output_bytes),
            "byte_identical_to_source": self.source_sha256 == self.output_sha256,
            "changed_byte_count": self.changed_byte_count,
            "changed_word_addrs": [f"0x{a:02X}" for a in self.changed_word_addrs],
            "highest_risk_tier": self.highest_risk_tier,
            "identity": self.identity,
            "settings_digest_0xb9_recomputed": False,
            "container_checksum": "absent",
            "applied_edits": list(self.applied_edits),
            "ram_write_frames": list(self.ram_write_frames),
            "warnings": list(self.warnings),
            "flash_ready": False,
            "hardware_tested": False,
            "upstream_source": UPSTREAM_SOURCE,
        }


def _check_finite_number(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{label} must be a number")
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f"{label} must be finite")
    return f


def _encode_edit_raw(fld: FieldDef, spec: EditSpec, target_display: float) -> int:
    if not (spec.lo - 1e-9 <= target_display <= spec.hi + 1e-9):
        raise ValueError(
            f"{fld.slug}: value {target_display} outside allowed range [{spec.lo}, {spec.hi}]"
        )
    if spec.step is not None:
        steps = (target_display - spec.lo) / spec.step
        if abs(steps - round(steps)) > 1e-6:
            raise ValueError(
                f"{fld.slug}: value {target_display} must align to step {spec.step} from {spec.lo}"
            )
    raw = int(round((target_display - fld.offset) / fld.scale))
    lo_raw, hi_raw = fld.raw_bounds()
    if not lo_raw <= raw <= hi_raw:
        raise ValueError(f"{fld.slug}: encoded raw {raw} outside [{lo_raw}, {hi_raw}]")
    readback = raw * fld.scale + fld.offset
    if not (spec.lo - 1e-6 <= readback <= spec.hi + 1e-6):
        raise ValueError(
            f"{fld.slug}: quantized value {readback:.4f} falls outside [{spec.lo}, {spec.hi}]"
        )
    return raw


def apply_edits(
    data: bytes,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    factory_data: bytes | None = None,
    allow_untested_firmware: bool = False,
) -> EditResult:
    """Apply bounded, bit-preserving edits to allowlisted FarDriver ``.heb`` settings."""
    if not isinstance(edits, list):
        raise ValueError("edits must be a JSON list of edit objects")
    if len(edits) > MAX_EDITS_PER_BATCH:
        raise ValueError(f"too many edits ({len(edits)}); maximum is {MAX_EDITS_PER_BATCH}")
    if not isinstance(allow_untested_firmware, bool):
        raise ValueError("allow_untested_firmware must be a boolean")

    img = parse_heb(data)
    if expected_source_sha256 is not None:
        if not isinstance(expected_source_sha256, str) or not expected_source_sha256.strip():
            raise ValueError("expected_source_sha256 must be a non-empty hex string or null")
        want_sha = expected_source_sha256.strip().lower()
        if img.sha256 != want_sha:
            raise ValueError(f"source SHA-256 mismatch: expected {want_sha}, got {img.sha256}")

    if all(b == 0 for b in img.raw) or all(b == 0xFF for b in img.raw):
        raise ValueError("refusing to edit a blank HEB image (all 0x00 or all 0xFF)")

    factory_img = parse_heb(factory_data) if factory_data is not None else None
    ident = extract_identity(img.words)
    if factory_img is not None:
        f_ident = extract_identity(factory_img.words)
        if f_ident["firmware_id"] != ident["firmware_id"]:
            raise ValueError(
                f"factory HEB firmware {f_ident['firmware_id']!r} does not match "
                f"source firmware {ident['firmware_id']!r}"
            )

    if not ident["firmware_verified"]:
        if not allow_untested_firmware:
            raise ValueError(
                f"firmware {ident['firmware_id']!r} is not on the hardware-verified list "
                f"({', '.join(sorted(VERIFIED_FIRMWARES))}); pass allow_untested_firmware=true "
                "only after confirming the memory layout matches"
            )
        bad = _implausible_base_fields(img.words)
        if bad:
            raise ValueError(
                f"untested firmware {ident['firmware_id']!r} has {len(bad)} base setting(s) "
                f"outside expected ranges ({'; '.join(bad[:4])}); refusing edits even with "
                "allow_untested_firmware"
            )

    specs = effective_edit_specs(factory_img.words if factory_img else None)
    words = dict(img.words)
    seen: set[str] = set()
    applied: list[dict[str, Any]] = []
    highest_idx = -1

    for idx, item in enumerate(edits):
        if not isinstance(item, dict):
            raise ValueError(f"edit[{idx}] must be an object")
        extra = set(item) - {"field", "value", "delta", "raw"}
        if extra:
            raise ValueError(f"edit[{idx}] has unknown keys: {sorted(extra)}")
        slug = item.get("field")
        if not isinstance(slug, str) or not slug:
            raise ValueError(f"edit[{idx}].field must be a non-empty string")
        if slug in seen:
            raise ValueError(f"duplicate edit for field {slug!r}")
        seen.add(slug)

        fld = FIELDS_BY_SLUG.get(slug)
        if fld is None:
            raise ValueError(f"unknown FarDriver field {slug!r}")
        if slug in FACTORY_ONLY_SLUGS and slug not in specs:
            if factory_img is None:
                raise ValueError(
                    f"field {slug!r} requires a factory reference .heb file (factory_path / --factory)"
                )
            raise ValueError(
                f"field {slug!r} is outside the factory speed limiter / non-positive baseline ceiling"
            )
        spec = specs.get(slug)
        if spec is None:
            raise ValueError(f"field {slug!r} (kind={fld.kind}) is read-only and cannot be edited")

        modes = [k for k in ("value", "delta", "raw") if k in item]
        if len(modes) != 1:
            raise ValueError(f"edit[{idx}] ({slug}) must specify exactly one of value, delta, or raw")

        old_word = words[fld.addr]
        old_raw = fld.extract_raw(old_word)
        old_val = fld.decode(old_word)

        if spec.requires_nonzero and old_raw == 0:
            raise ValueError(
                f"{slug}: current value is 0 (disabled in this firmware); refusing to enable it"
            )

        mode = modes[0]
        if mode == "raw":
            raw_in = item["raw"]
            if isinstance(raw_in, bool) or not isinstance(raw_in, int):
                raise ValueError(f"edit[{idx}] ({slug}).raw must be an integer")
            lo_raw, hi_raw = fld.raw_bounds()
            if not lo_raw <= raw_in <= hi_raw:
                raise ValueError(f"{slug}: raw {raw_in} outside [{lo_raw}, {hi_raw}]")
            readback = raw_in * fld.scale + fld.offset
            if not (spec.lo - 1e-6 <= readback <= spec.hi + 1e-6):
                raise ValueError(
                    f"{slug}: raw {raw_in} decodes to {readback:.4f}, outside [{spec.lo}, {spec.hi}]"
                )
            new_raw = raw_in
        elif mode == "delta":
            delta = _check_finite_number(item["delta"], f"edit[{idx}] ({slug}).delta")
            new_raw = _encode_edit_raw(fld, spec, float(old_val) + delta)
        else:
            target = _check_finite_number(item["value"], f"edit[{idx}] ({slug}).value")
            new_raw = _encode_edit_raw(fld, spec, target)

        new_word = fld.insert_raw(old_word, new_raw)
        words[fld.addr] = new_word
        new_val = fld.decode(new_word)
        highest_idx = max(highest_idx, RISK_ORDER.index(spec.tier))
        applied.append({
            "field": slug,
            "addr": f"0x{fld.addr:02X}",
            "byte_offset": HEB_ADDR_TO_INDEX[fld.addr] * 2,
            "lo_bit": fld.lo,
            "bits": fld.bits,
            "tier": spec.tier,
            "unit": fld.unit,
            "old_raw": old_raw,
            "new_raw": new_raw,
            "old_value": old_val,
            "new_value": new_val,
            "changed": old_raw != new_raw,
        })

    invariant_issues = check_invariants(
        words,
        factory_words=factory_img.words if factory_img else None,
        touched_slugs=seen,
    )
    if invariant_issues:
        raise ValueError("safety invariant violation: " + "; ".join(invariant_issues))

    out_bytes = serialize_heb(words, img.extended)
    out_sha = hashlib.sha256(out_bytes).hexdigest()
    changed_addrs = tuple(a for a in HEB_ADDRS if words[a] != img.words[a])
    changed_byte_count = sum(1 for a, b in zip(img.raw, out_bytes, strict=True) if a != b)

    frames: list[dict[str, Any]] = []
    for addr in changed_addrs:
        frame = encode_write_word_frame(addr, words[addr])
        frames.append({
            "addr": f"0x{addr:02X}",
            "value_hex": f"0x{words[addr]:04X}",
            "frame_hex": frame.hex().upper(),
            "persistence": "ram_only_until_controller_save",
        })

    warnings: list[str] = []
    if changed_addrs:
        warnings.append(
            "Word 0xB9 (firmware-internal settings digest) was NOT recomputed. "
            "FarDriver HA80 recomputes 0xB9 when the controller executes Save (0xA0); "
            "ram_write_frames contain only RAM-only single-word writes (no Save frame)."
        )
    if not ident["firmware_verified"]:
        warnings.append(
            f"Built with allow_untested_firmware=true for firmware {ident['firmware_id']!r}."
        )

    return EditResult(
        source_sha256=img.sha256,
        output_sha256=out_sha,
        output_bytes=out_bytes,
        factory_sha256=factory_img.sha256 if factory_img else None,
        identity=ident,
        applied_edits=tuple(applied),
        changed_word_addrs=changed_addrs,
        changed_byte_count=changed_byte_count,
        highest_risk_tier=RISK_ORDER[highest_idx] if highest_idx >= 0 else None,
        ram_write_frames=tuple(frames),
        warnings=tuple(warnings),
    )


def format_report(report: dict[str, Any]) -> str:
    """Render a compact human-readable summary of :func:`inspect_heb` output."""
    ident = report["identity"]
    lines = [
        f"FarDriver HEB ({report['format']}, {report['size']} B)",
        f"  SHA-256:   {report['sha256']}",
        f"  Firmware:  {ident['firmware_id']} (verified={ident['firmware_verified']}, custom={ident['custom_code']!r})",
        f"  Max V:     {ident['production_max_voltage_v']} V   Saves: {ident['settings_save_count']}   Last save: {ident['last_save_timestamp'] or 'n/a'}",
        f"  Digest:    0xB9={ident['settings_digest_0xb9']} (not recomputed offline)   Cmd 0xA0={ident['command_register_0xa0']}",
        f"  Serial:    present={ident['serial_present']} (redacted)   Binding: nonempty={ident['binding_store_nonempty']} (redacted)",
        f"  Extended:  {report['extended_section']['nonzero_word_count']}/{EXTENDED_WORD_COUNT} non-zero words",
        f"  Fields:    {report['field_count_shown']}/{report['field_count_total']} shown ({report['editable_count_active']} editable now)",
    ]
    for w in report["verification"]["warnings"]:
        lines.append(f"  WARN: {w}")
    for row in report["fields"]:
        unit = f" {row['unit']}" if row["unit"] else ""
        lines.append(
            f"  {row['addr']} [{row['kind']:11s}|{row['risk']:16s}] {row['slug']:34s} = {row['value']}{unit}"
        )
    return "\n".join(lines)
