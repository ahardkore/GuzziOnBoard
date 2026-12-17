"""Clean-room offline codec and editor for VESC Tool XML configurations.

Covers VESC Tool ``<MCConfiguration>`` (motor controller) and
``<APPConfiguration>`` (throttle/input/CAN app) XML exports used across
VESC-based electric motorcycles and e-motos (Sur-Ron, Talaria, Onyx, E-Ride,
and custom builds running VESC 6 / 75-300 / 100-250 / Ubox / Trampa / 3Shul /
MakerX / Flipsky firmware).

Researched from ``vedderb/vesc_tool`` (``GPL-3.0``, commit
``070b1dbb48cd8ba26acae3cbf0bb217c8129bc3c``):

* ``configparams.cpp`` (``getXML`` / ``setXML`` / ``saveXml`` / ``loadXml``)
* ``vescinterface.cpp`` (``mcConfigWriteSent`` overcurrent / overmodulation /
  ``l_slow_abs_current`` sanity checks)
* ``packet.cpp`` (CRC-16/XMODEM polynomial ``0x1021``, init ``0x0000``, and
  ``0x02`` / ``0x03`` / ``0x04`` packet framing with trailing ``0x03``)
* ``res/config/6.06/parameters_{mcconf,appconf}.xml`` (optional user-supplied
  schema metadata: ``type`` 1..6, min/max, units, enums, decimals)

**No firmware, parameter schemas, or vehicle configurations are bundled.**
Users supply their own exported ``.xml`` file (and optionally their VESC Tool
``parameters_mcconf.xml`` / ``parameters_appconf.xml`` schema and/or a factory
baseline ``.xml`` to clamp current, power, speed, voltage, and temperature
edits). Unedited parameters, ordering, comments, and XML formatting stay
byte-for-byte identical via span-preserving edits.

Offline only (``flash_ready = false``, ``hardware_tested = false``).
"""
from __future__ import annotations

import hashlib
import math
import re
from typing import Any
from xml.sax.saxutils import escape as _xml_escape
from xml.sax.saxutils import unescape as _xml_unescape

from .aracer_amx import AracerAmxError, _parse_xml_spans, _XmlElem

UPSTREAM_SOURCE = (
    "vedderb/vesc_tool@070b1dbb48cd8ba26acae3cbf0bb217c8129bc3c "
    "(GPL-3.0; no firmware, parameter schemas, or vehicle configs bundled)"
)

MAX_FILE_BYTES = 4 * 1024 * 1024
MAX_PACKET_PAYLOAD = 0xFFFFFF
SUPPORTED_ROOTS = ("MCConfiguration", "APPConfiguration")

_XML_DECL_ENC_RE = re.compile(
    rb"""^\s*<\?xml\b[^?]*\bencoding\s*=\s*["']([^"']+)["']""",
    re.IGNORECASE,
)
_ALLOWED_ENCODINGS: dict[str, str] = {
    "utf-8": "utf-8",
    "utf8": "utf-8",
    "ascii": "ascii",
    "us-ascii": "ascii",
    "iso-8859-1": "iso-8859-1",
    "iso8859-1": "iso-8859-1",
    "latin-1": "iso-8859-1",
    "latin1": "iso-8859-1",
    "windows-1252": "cp1252",
    "cp1252": "cp1252",
}

_SCHEMA_TYPE_NAMES: dict[int, str] = {
    1: "double",
    2: "int",
    3: "string",
    4: "enum",
    5: "bool",
    6: "bitfield",
}

# Hardware-identification, commutation, sensor calibration, and protection-bypass
# parameters that must remain read-only during offline editing.
READONLY_MC_EXACT: frozenset[str] = frozenset({
    "ConfigVersion",
    "motor_type",
    "sensor_mode",
    "comm_mode",
    "pwm_mode",
    "l_slow_abs_current",  # Disables fast overcurrent trip (vescinterface.cpp warns damage)
    "si_motor_poles",
    "m_invert_direction",
    "m_sensor_port_mode",
    "m_encoder_counts",
    "m_ntc_motor_beta",
    "m_ntc_motor_res",
    "m_motor_temp_sens_type",
    "m_out_aux_mode",
    "m_drv8301_oc_mode",
    "m_drv8301_oc_adj",
    "m_drv8301_oc_adj_set",
    "m_mc_temp_comp",
    "m_mc_temp_comp_base_temp",
    "foc_sensor_mode",
    "foc_motor_r",
    "foc_motor_l",
    "foc_motor_ld_lq_diff",
    "foc_motor_flux_linkage",
    "foc_observer_gain",
    "foc_observer_gain_slow",
    "foc_observer_type",
    "foc_current_kp",
    "foc_current_ki",
    "foc_hall_interp_erpm",
    "foc_sl_erpm",
    "foc_f_zv",
    "foc_f_sw",
    "foc_sample_v0_v7",
    "foc_sample_high_current",
    "foc_sat_comp",
    "foc_temp_comp",
    "foc_temp_comp_base_temp",
    "foc_dt_us",
    "foc_cc_decoupling",
    "foc_pll_kp",
    "foc_pll_ki",
    "foc_openloop_rpm",
    "foc_sl_openloop_hyst",
    "foc_sl_openloop_time",
    "foc_sl_openloop_time_lock",
    "foc_sl_openloop_time_ramp",
    "foc_sl_openloop_boost_q",
    "foc_sl_openloop_max_q",
    "foc_short_ls_on_zero_duty",
    "hall_sl_erpm",
    "bms.type",
    "bms.fwd_can_mode",
})
READONLY_MC_PREFIXES: tuple[str, ...] = (
    "foc_hall_table_",
    "foc_encoder_",
    "foc_offsets_",
    "foc_hfi_",
    "hall_table_",
    "m_drv8301_",
    "m_bldc_",
)

READONLY_APP_EXACT: frozenset[str] = frozenset({
    "ConfigVersion",
    "controller_id",
    "app_to_use",
    "can_baud_rate",
    "can_mode",
    "can_status_rate_1",
    "can_status_rate_2",
    "can_status_msgs_r1",
    "can_status_msgs_r2",
    "pairing_done",
    "permanent_uart_enabled",
    "kill_sw_mode",
    "shutdown_mode",
    "safe_start",
    "app_adc_conf.ctrl_type",
    "app_adc_conf.safe_start",
    "app_adc_conf.voltage_start",
    "app_adc_conf.voltage_end",
    "app_adc_conf.voltage_center",
    "app_adc_conf.voltage_min",
    "app_adc_conf.voltage_max",
    "app_adc_conf.voltage2_start",
    "app_adc_conf.voltage2_end",
    "app_adc_conf.voltage_inverted",
    "app_adc_conf.voltage2_inverted",
    "app_ppm_conf.ctrl_type",
    "app_ppm_conf.safe_start",
    "app_ppm_conf.pulse_start",
    "app_ppm_conf.pulse_end",
    "app_ppm_conf.pulse_center",
    "app_nunchuk_conf.ctrl_type",
    "app_pas_conf.ctrl_type",
    "app_pas_conf.safe_start",
    "app_uart_baudrate",
})
READONLY_APP_PREFIXES: tuple[str, ...] = (
    "uavcan_",
    "imu_conf.",
)

# Conservative fallback bounds when no VESC Tool parameter schema XML is supplied.
# Tuple: (kind, min_val, max_val, unit)
MC_DEFAULT_BOUNDS: dict[str, tuple[str, float, float, str]] = {
    "l_current_max": ("double", 0.0, 2000.0, "A"),
    "l_current_min": ("double", -2000.0, 0.0, "A"),
    "l_in_current_max": ("double", 0.0, 1500.0, "A"),
    "l_in_current_min": ("double", -1500.0, 0.0, "A"),
    "l_abs_current_max": ("double", 1.0, 3000.0, "A"),
    "l_current_max_scale": ("double", 0.01, 1.0, ""),
    "l_current_min_scale": ("double", 0.01, 1.0, ""),
    "l_min_erpm": ("double", -500000.0, 0.0, "ERPM"),
    "l_max_erpm": ("double", 100.0, 500000.0, "ERPM"),
    "l_erpm_start": ("double", 0.0, 1.0, ""),
    "l_min_duty": ("double", 0.0, 0.9, ""),
    "l_max_duty": ("double", 0.05, 0.98, ""),
    "l_min_vin": ("double", 3.0, 400.0, "V"),
    "l_max_vin": ("double", 6.0, 500.0, "V"),
    "l_battery_cut_start": ("double", 3.0, 500.0, "V"),
    "l_battery_cut_end": ("double", 3.0, 500.0, "V"),
    "l_battery_regen_cut_start": ("double", 3.0, 2000.0, "V"),
    "l_battery_regen_cut_end": ("double", 3.0, 2000.0, "V"),
    "l_temp_fet_start": ("int", 20, 95, "C"),
    "l_temp_fet_end": ("int", 25, 100, "C"),
    "l_temp_motor_start": ("int", 20, 135, "C"),
    "l_temp_motor_end": ("int", 25, 140, "C"),
    "l_temp_accel_dec": ("double", 0.0, 1.0, ""),
    "l_watt_max": ("double", 0.0, 2_000_000.0, "W"),
    "l_watt_min": ("double", -2_000_000.0, 0.0, "W"),
    "foc_fw_current_max": ("double", 0.0, 500.0, "A"),
    "foc_fw_duty_start": ("double", 0.2, 0.98, ""),
    "foc_fw_ramp_time": ("double", 0.0, 10.0, "s"),
    "foc_overmod_factor": ("double", 1.0, 1.25, ""),
    "si_gear_ratio": ("double", 0.05, 100.0, ""),
    "si_wheel_diameter": ("double", 0.05, 2.0, "m"),
    "si_battery_cells": ("int", 1, 200, "S"),
    "si_battery_ah": ("double", 0.1, 1000.0, "Ah"),
}

APP_DEFAULT_BOUNDS: dict[str, tuple[str, float, float, str]] = {
    "timeout_msec": ("int", 10, 10000, "ms"),
    "timeout_brake_current": ("double", 0.0, 500.0, "A"),
    "app_adc_conf.hyst": ("double", 0.0, 0.5, ""),
    "app_adc_conf.throttle_exp": ("double", -5.0, 5.0, ""),
    "app_adc_conf.throttle_exp_brake": ("double", -5.0, 5.0, ""),
    "app_adc_conf.ramp_time_pos": ("double", 0.0, 10.0, "s"),
    "app_adc_conf.ramp_time_neg": ("double", 0.0, 10.0, "s"),
    "app_ppm_conf.hyst": ("double", 0.0, 0.5, ""),
    "app_ppm_conf.throttle_exp": ("double", -5.0, 5.0, ""),
    "app_ppm_conf.throttle_exp_brake": ("double", -5.0, 5.0, ""),
    "app_ppm_conf.ramp_time_pos": ("double", 0.0, 10.0, "s"),
    "app_ppm_conf.ramp_time_neg": ("double", 0.0, 10.0, "s"),
}

# When a factory baseline XML is supplied, clamp edited limits conservatively.
FACTORY_CEILING_FIELDS: frozenset[str] = frozenset({
    "l_current_max",
    "l_in_current_max",
    "l_abs_current_max",
    "l_current_max_scale",
    "l_current_min_scale",
    "l_max_erpm",
    "l_max_duty",
    "l_max_vin",
    "l_temp_fet_start",
    "l_temp_fet_end",
    "l_temp_motor_start",
    "l_temp_motor_end",
    "l_watt_max",
    "foc_fw_current_max",
    "foc_overmod_factor",
})
FACTORY_FLOOR_FIELDS: frozenset[str] = frozenset({
    "l_current_min",
    "l_in_current_min",
    "l_min_erpm",
    "l_min_vin",
    "l_battery_cut_start",
    "l_battery_cut_end",
    "l_watt_min",
})


class VescXmlError(ValueError):
    """Raised when a VESC XML configuration, schema, or edit is invalid."""


# ---------------------------------------------------------------------------
# Offline VESC packet framing & CRC-16/XMODEM (vedderb/vesc_tool packet.cpp)
# ---------------------------------------------------------------------------

def _build_crc16_table() -> tuple[int, ...]:
    table: list[int] = []
    for i in range(256):
        c = i << 8
        for _ in range(8):
            c = ((c << 1) ^ 0x1021) & 0xFFFF if (c & 0x8000) else (c << 1) & 0xFFFF
        table.append(c)
    return tuple(table)


_CRC16_TAB = _build_crc16_table()


def vesc_crc16(data: bytes) -> int:
    """Compute VESC CRC-16/XMODEM (poly ``0x1021``, init ``0x0000``)."""
    cksum = 0
    for b in data:
        cksum = _CRC16_TAB[((cksum >> 8) ^ b) & 0xFF] ^ ((cksum << 8) & 0xFFFF)
    return cksum


def encode_vesc_packet(payload: bytes) -> bytes:
    """Wrap *payload* in a VESC serial/USB packet frame (offline helper only)."""
    if not isinstance(payload, (bytes, bytearray)) or len(payload) == 0:
        raise VescXmlError("VESC packet payload must be non-empty bytes")
    n = len(payload)
    if n > MAX_PACKET_PAYLOAD:
        raise VescXmlError(f"VESC packet payload length {n} exceeds {MAX_PACKET_PAYLOAD}")
    raw = bytes(payload)
    if n <= 255:
        header = bytes((2, n))
    elif n <= 65535:
        header = bytes((3, (n >> 8) & 0xFF, n & 0xFF))
    else:
        header = bytes((4, (n >> 16) & 0xFF, (n >> 8) & 0xFF, n & 0xFF))
    crc = vesc_crc16(raw)
    return header + raw + bytes(((crc >> 8) & 0xFF, crc & 0xFF, 3))


def decode_vesc_packet(frame: bytes) -> bytes:
    """Validate and unwrap a single VESC packet frame."""
    if not isinstance(frame, (bytes, bytearray)) or len(frame) < 6:
        raise VescXmlError("VESC packet frame is too short")
    buf = bytes(frame)
    tag = buf[0]
    if tag == 2:
        hdr_len = 2
        length = buf[1]
    elif tag == 3:
        hdr_len = 3
        length = (buf[1] << 8) | buf[2]
    elif tag == 4:
        if len(buf) < 7:
            raise VescXmlError("VESC extended packet frame is too short")
        hdr_len = 4
        length = (buf[1] << 16) | (buf[2] << 8) | buf[3]
    else:
        raise VescXmlError(f"unsupported VESC packet start byte 0x{tag:02X}")
    if length == 0:
        raise VescXmlError("VESC packet declares zero payload length")
    expected_len = hdr_len + length + 3
    if len(buf) != expected_len:
        raise VescXmlError(f"VESC packet length mismatch: got {len(buf)}, expected {expected_len}")
    if buf[-1] != 3:
        raise VescXmlError(f"VESC packet missing trailing 0x03 stop byte (got 0x{buf[-1]:02X})")
    payload = buf[hdr_len : hdr_len + length]
    got_crc = (buf[-3] << 8) | buf[-2]
    want_crc = vesc_crc16(payload)
    if got_crc != want_crc:
        raise VescXmlError(f"VESC packet CRC-16 mismatch: got 0x{got_crc:04X}, expected 0x{want_crc:04X}")
    return payload


# ---------------------------------------------------------------------------
# Shared XML byte decoding and span-preserving rewrite helpers
# ---------------------------------------------------------------------------

def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def decode_xml_bytes(raw: bytes, *, max_bytes: int = MAX_FILE_BYTES, label: str = "XML") -> tuple[str, str, bytes]:
    """Decode *raw* XML bytes, returning ``(text, encoding_name, bom_bytes)``."""
    if not raw:
        raise ValueError(f"{label} file is empty")
    if len(raw) > max_bytes:
        raise ValueError(f"{label} file size {len(raw)} exceeds safety limit {max_bytes}")
    if b"\x00" in raw:
        raise ValueError(f"{label} file contains NUL bytes")
    bom = b""
    body = raw
    if raw.startswith(b"\xef\xbb\xbf"):
        bom = b"\xef\xbb\xbf"
        body = raw[3:]
    m = _XML_DECL_ENC_RE.match(body[:512])
    enc_raw = m.group(1).decode("ascii", errors="replace").strip().lower() if m else "utf-8"
    if enc_raw not in _ALLOWED_ENCODINGS:
        raise ValueError(f"unsupported {label} encoding {enc_raw!r}")
    enc = _ALLOWED_ENCODINGS[enc_raw]
    try:
        text = body.decode(enc)
    except UnicodeDecodeError as exc:
        raise ValueError(f"{label} is not valid {enc}: {exc}") from exc
    return text, enc, bom


def encode_xml_text(text: str, encoding: str, bom: bytes) -> bytes:
    """Re-encode *text* using its original XML byte encoding and optional BOM."""
    try:
        return bom + text.encode(encoding)
    except UnicodeEncodeError as exc:
        raise ValueError(f"cannot encode edited text as {encoding}: {exc}") from exc


def apply_xml_span_edits(src: str, replacements: list[tuple[_XmlElem, str]]) -> str:
    """Replace inner text spans of selected elements while preserving all other bytes."""
    if not replacements:
        return src
    ordered = sorted(replacements, key=lambda item: item[0].start, reverse=True)
    out = src
    last_start = len(src) + 1
    for elem, new_inner in ordered:
        if elem.end > last_start:
            raise ValueError(f"overlapping XML edits around <{elem.name}>")
        last_start = elem.start
        if elem.inner_start == elem.end:
            # Self-closing element such as <foo a="1"/> -> <foo a="1">...</foo>
            head = src[elem.start : elem.end - 2].rstrip()
            out = f"{out[:elem.start]}{head}>{new_inner}</{elem.name}>{out[elem.end:]}"
        else:
            out = f"{out[:elem.inner_start]}{new_inner}{out[elem.inner_end:]}"
    return out


# ---------------------------------------------------------------------------
# Optional VESC Tool parameter schema XML parser
# ---------------------------------------------------------------------------

def _child_text(elem: _XmlElem, src: str, tag: str) -> str | None:
    ch = elem.child(tag)
    if ch is None:
        return None
    return _xml_unescape(ch.inner_text(src))


def parse_vesc_schema(raw: bytes) -> dict[str, dict[str, Any]]:
    """Parse a user-supplied VESC Tool ``parameters_{mc,app}conf.xml`` schema."""
    try:
        text, _, _ = decode_xml_bytes(raw, max_bytes=8 * 1024 * 1024, label="VESC schema XML")
        root = _parse_xml_spans(text)
    except (AracerAmxError, ValueError) as exc:
        raise VescXmlError(f"invalid VESC schema XML: {exc}") from exc
    if root.name != "ConfigParams":
        raise VescXmlError(f"expected <ConfigParams> schema root, got <{root.name}>")
    params_elem = root.child("Params")
    if params_elem is None:
        raise VescXmlError("VESC schema XML missing <Params> element")
    out: dict[str, dict[str, Any]] = {}
    for p in params_elem.children:
        t_raw = _child_text(p, text, "type")
        if t_raw is None:
            continue
        try:
            t_id = int(t_raw.strip())
        except ValueError:
            continue
        t_name = _SCHEMA_TYPE_NAMES.get(t_id, "unknown")
        entry: dict[str, Any] = {
            "name": p.name,
            "type": t_name,
            "long_name": _child_text(p, text, "longName") or "",
            "c_define": _child_text(p, text, "cDefine") or "",
            "unit": _child_text(p, text, "suffix") or "",
            "transmittable": (_child_text(p, text, "transmittable") or "1").strip() != "0",
        }
        if t_name == "double":
            for k_src, k_dst in (
                ("minDouble", "min"),
                ("maxDouble", "max"),
                ("stepDouble", "step"),
                ("editorDecimalsDouble", "decimals"),
            ):
                v = _child_text(p, text, k_src)
                if v is not None:
                    try:
                        entry[k_dst] = int(v) if k_dst == "decimals" else float(v)
                    except ValueError:
                        pass
        elif t_name in ("int", "bitfield"):
            for k_src, k_dst in (("minInt", "min"), ("maxInt", "max"), ("stepInt", "step")):
                v = _child_text(p, text, k_src)
                if v is not None:
                    try:
                        entry[k_dst] = int(v)
                    except ValueError:
                        pass
        if t_name in ("enum", "bitfield"):
            enums = [_xml_unescape(c.inner_text(text)) for c in p.children if c.name == "enumNames"]
            if enums:
                entry["enum_names"] = enums
        if t_name == "string":
            ml = _child_text(p, text, "maxLen")
            if ml is not None:
                try:
                    entry["max_len"] = int(ml)
                except ValueError:
                    pass
        out[p.name] = entry
    if not out:
        raise VescXmlError("VESC schema XML contained zero parameter definitions")
    return out


# ---------------------------------------------------------------------------
# Configuration parsing, classification, validation, and editing
# ---------------------------------------------------------------------------

def is_readonly_param(root_name: str, name: str) -> bool:
    """Return True if *name* is locked read-only for safety during offline edits."""
    if root_name == "MCConfiguration":
        return name in READONLY_MC_EXACT or name.startswith(READONLY_MC_PREFIXES)
    return name in READONLY_APP_EXACT or name.startswith(READONLY_APP_PREFIXES)


def _group_for_param(root_name: str, name: str) -> str:
    if name == "ConfigVersion":
        return "header"
    if root_name == "MCConfiguration":
        if name.startswith(("l_current", "l_in_current", "l_abs_current", "l_slow_abs")):
            return "limits_current"
        if name.startswith(("l_min_vin", "l_max_vin", "l_battery")):
            return "limits_voltage"
        if name.startswith("l_temp"):
            return "limits_temp"
        if name.startswith(("l_min_erpm", "l_max_erpm", "l_erpm", "l_min_duty", "l_max_duty")):
            return "limits_speed_duty"
        if name.startswith("l_watt"):
            return "limits_power"
        if name.startswith("foc_"):
            return "foc"
        if name.startswith(("sl_", "cc_", "hall_", "pwm_", "comm_", "motor_", "sensor_")):
            return "bldc"
        if name.startswith(("s_pid_", "p_pid_", "sp_pid_")):
            return "pid"
        if name.startswith("m_"):
            return "motor_setup"
        if name.startswith("si_"):
            return "vehicle_si"
        if name.startswith("bms."):
            return "bms"
        return "other"
    for prefix, grp in (
        ("app_adc_conf.", "app_adc"),
        ("app_ppm_conf.", "app_ppm"),
        ("app_nunchuk_conf.", "app_nunchuk"),
        ("app_pas_conf.", "app_pas"),
        ("app_uart", "app_uart"),
        ("can_", "can"),
        ("uavcan_", "can"),
        ("imu_conf.", "imu"),
    ):
        if name.startswith(prefix):
            return grp
    return "app_general"


def _parse_scalar(raw_text: str) -> tuple[str, int | float | str]:
    s = raw_text.strip()
    if s == "":
        return "string", ""
    if re.fullmatch(r"[+-]?[0-9]+", s):
        return "int", int(s)
    try:
        fv = float(s)
    except ValueError:
        return "string", s
    if not math.isfinite(fv):
        raise VescXmlError(f"non-finite numeric value {s!r}")
    return "double", fv


def _parse_config_doc(raw: bytes) -> dict[str, Any]:
    try:
        text, encoding, bom = decode_xml_bytes(raw, max_bytes=MAX_FILE_BYTES, label="VESC XML")
        root = _parse_xml_spans(text)
    except (AracerAmxError, ValueError) as exc:
        raise VescXmlError(f"invalid VESC XML: {exc}") from exc
    if root.name not in SUPPORTED_ROOTS:
        raise VescXmlError(
            f"unsupported VESC XML root <{root.name}>; expected one of {list(SUPPORTED_ROOTS)}"
        )
    elems: dict[str, _XmlElem] = {}
    values: dict[str, int | float | str] = {}
    raw_texts: dict[str, str] = {}
    inferred_types: dict[str, str] = {}
    errors: list[str] = []
    for ch in root.children:
        if ch.children:
            errors.append(f"unexpected nested child elements inside <{ch.name}>")
            continue
        if ch.name in elems:
            errors.append(f"duplicate parameter element <{ch.name}>")
            continue
        inner = _xml_unescape(ch.inner_text(text))
        try:
            kind, val = _parse_scalar(inner)
        except VescXmlError as exc:
            errors.append(f"<{ch.name}>: {exc}")
            kind, val = "string", inner.strip()
        elems[ch.name] = ch
        raw_texts[ch.name] = inner.strip()
        inferred_types[ch.name] = kind
        values[ch.name] = val
    cv = values.get("ConfigVersion")
    config_version = int(cv) if isinstance(cv, int) else None
    if config_version is None:
        errors.append("missing integer <ConfigVersion> element")
    return {
        "raw": raw,
        "text": text,
        "encoding": encoding,
        "bom": bom,
        "sha256": _sha(raw),
        "root_name": root.name,
        "config_version": config_version,
        "elems": elems,
        "values": values,
        "raw_texts": raw_texts,
        "inferred_types": inferred_types,
        "structural_errors": errors,
    }


def _num(values: dict[str, Any], key: str) -> float | None:
    v = values.get(key)
    if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(float(v)):
        return float(v)
    return None


def _check_safety(
    root_name: str,
    values: dict[str, Any],
    *,
    schema: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[str], list[str]]:
    """Return ``(hard_errors, warnings)`` for cross-field VESC invariants."""
    errors: list[str] = []
    warnings: list[str] = []
    if root_name == "MCConfiguration":
        c_max = _num(values, "l_current_max")
        c_min = _num(values, "l_current_min")
        c_abs = _num(values, "l_abs_current_max")
        in_max = _num(values, "l_in_current_max")
        in_min = _num(values, "l_in_current_min")
        if c_max is not None and c_max < 0:
            errors.append(f"l_current_max ({c_max}) must be >= 0")
        if c_min is not None and c_min > 0:
            errors.append(f"l_current_min ({c_min}) must be <= 0")
        if in_max is not None and in_max < 0:
            errors.append(f"l_in_current_max ({in_max}) must be >= 0")
        if in_min is not None and in_min > 0:
            errors.append(f"l_in_current_min ({in_min}) must be <= 0")
        if c_abs is not None and c_abs <= 0:
            errors.append(f"l_abs_current_max ({c_abs}) must be > 0")
        if c_abs is not None and c_abs > 0:
            peak_phase = max(c_max or 0.0, abs(c_min) if c_min is not None else 0.0)
            if peak_phase > c_abs:
                errors.append(
                    f"peak phase current ({peak_phase:g} A) exceeds l_abs_current_max ({c_abs:g} A)"
                )
            elif peak_phase * 1.3 > c_abs:
                warnings.append(
                    f"l_abs_current_max ({c_abs:g} A) is less than 1.3x peak phase current "
                    f"({peak_phase:g} A); VESC Tool recommends ~1.5x margin to avoid ABS trips"
                )
        slow_abs = _num(values, "l_slow_abs_current")
        if slow_abs is not None and slow_abs != 0:
            warnings.append(
                "l_slow_abs_current is enabled; upstream VESC Tool warns this weakens fast "
                "overcurrent protection and can damage the controller (kept read-only)"
            )
        overmod = _num(values, "foc_overmod_factor")
        if overmod is not None and overmod >= 1.16:
            warnings.append(
                f"foc_overmod_factor ({overmod:g}) >= 1.16; upstream VESC Tool recommends <= 1.15"
            )
        fw_cur = _num(values, "foc_fw_current_max")
        if fw_cur is not None and fw_cur < 0:
            errors.append(f"foc_fw_current_max ({fw_cur}) must be >= 0")
        if fw_cur is not None and c_max is not None and fw_cur > c_max:
            errors.append(
                f"foc_fw_current_max ({fw_cur:g} A) exceeds l_current_max ({c_max:g} A)"
            )
        v_min = _num(values, "l_min_vin")
        v_end = _num(values, "l_battery_cut_end")
        v_start = _num(values, "l_battery_cut_start")
        v_max = _num(values, "l_max_vin")
        if v_min is not None and v_max is not None and v_min >= v_max:
            errors.append(f"l_min_vin ({v_min}) must be < l_max_vin ({v_max})")
        if v_end is not None and v_start is not None and v_end > v_start:
            errors.append(
                f"l_battery_cut_end ({v_end}) must be <= l_battery_cut_start ({v_start})"
            )
        if v_min is not None and v_end is not None and v_end < v_min:
            warnings.append(f"l_battery_cut_end ({v_end}) is below l_min_vin ({v_min})")
        if v_start is not None and v_max is not None and v_start >= v_max:
            errors.append(f"l_battery_cut_start ({v_start}) must be < l_max_vin ({v_max})")
        rc_s = _num(values, "l_battery_regen_cut_start")
        rc_e = _num(values, "l_battery_regen_cut_end")
        if rc_s is not None and rc_e is not None and rc_s > rc_e:
            errors.append(
                f"l_battery_regen_cut_start ({rc_s}) must be <= l_battery_regen_cut_end ({rc_e})"
            )
        for pfx, hi_hard, hi_warn in (("l_temp_fet", 100.0, 85.0), ("l_temp_motor", 140.0, 120.0)):
            ts = _num(values, f"{pfx}_start")
            te = _num(values, f"{pfx}_end")
            if ts is not None and te is not None and ts >= te:
                errors.append(f"{pfx}_start ({ts}) must be < {pfx}_end ({te})")
            if te is not None and te > hi_hard:
                errors.append(f"{pfx}_end ({te} C) exceeds safety ceiling {hi_hard:g} C")
            elif te is not None and te > hi_warn:
                warnings.append(f"{pfx}_end ({te} C) exceeds recommended {hi_warn:g} C")
        d_min = _num(values, "l_min_duty")
        d_max = _num(values, "l_max_duty")
        if d_min is not None and d_max is not None and d_min >= d_max:
            errors.append(f"l_min_duty ({d_min}) must be < l_max_duty ({d_max})")
        if d_max is not None and d_max > 0.98:
            errors.append(f"l_max_duty ({d_max}) exceeds 0.98")
        e_min = _num(values, "l_min_erpm")
        e_max = _num(values, "l_max_erpm")
        if e_min is not None and e_min > 0:
            errors.append(f"l_min_erpm ({e_min}) must be <= 0")
        if e_max is not None and e_max <= 0:
            errors.append(f"l_max_erpm ({e_max}) must be > 0")
        w_min = _num(values, "l_watt_min")
        w_max = _num(values, "l_watt_max")
        if w_max is not None and w_max < 0:
            errors.append(f"l_watt_max ({w_max}) must be >= 0")
        if w_min is not None and w_min > 0:
            errors.append(f"l_watt_min ({w_min}) must be <= 0")
    else:
        tm = _num(values, "timeout_msec")
        if tm is not None and tm <= 0:
            errors.append(f"timeout_msec ({tm}) must be > 0")
        tb = _num(values, "timeout_brake_current")
        if tb is not None and tb < 0:
            errors.append(f"timeout_brake_current ({tb}) must be >= 0")

    if schema:
        for name, val in values.items():
            sdef = schema.get(name)
            if not sdef or not isinstance(val, (int, float)):
                continue
            lo = sdef.get("min")
            hi = sdef.get("max")
            if lo is not None and float(val) < float(lo):
                warnings.append(f"{name} ({val}) is below schema min {lo}")
            if hi is not None and float(val) > float(hi):
                warnings.append(f"{name} ({val}) is above schema max {hi}")
    return errors, warnings


def _compute_derived_metrics(root_name: str, values: dict[str, Any]) -> dict[str, Any]:
    if root_name != "MCConfiguration":
        return {}
    out: dict[str, Any] = {}
    erpm = _num(values, "l_max_erpm")
    poles = _num(values, "si_motor_poles")
    gear = _num(values, "si_gear_ratio")
    diam = _num(values, "si_wheel_diameter")
    if erpm and poles and poles >= 2:
        motor_rpm = erpm / (poles / 2.0)
        out["max_motor_rpm"] = round(motor_rpm, 1)
        if gear and gear > 0 and diam and diam > 0:
            wheel_rpm = motor_rpm / gear
            kmh = wheel_rpm * math.pi * diam * 60.0 / 1000.0
            out["max_wheel_rpm"] = round(wheel_rpm, 1)
            out["estimated_max_speed_kmh"] = round(kmh, 1)
            out["estimated_max_speed_mph"] = round(kmh * 0.621371, 1)
    cells = _num(values, "si_battery_cells")
    if cells and cells >= 1:
        v_s = _num(values, "l_battery_cut_start")
        v_e = _num(values, "l_battery_cut_end")
        if v_s is not None:
            out["cut_start_v_per_cell"] = round(v_s / cells, 3)
        if v_e is not None:
            out["cut_end_v_per_cell"] = round(v_e / cells, 3)
        btype = _num(values, "si_battery_type")
        if btype in (None, 0.0):
            nom_v = cells * 3.6
            out["nominal_pack_v"] = round(nom_v, 1)
            in_max = _num(values, "l_in_current_max")
            in_min = _num(values, "l_in_current_min")
            if in_max is not None:
                out["estimated_nominal_discharge_w"] = round(nom_v * in_max, 0)
            if in_min is not None:
                out["estimated_nominal_regen_w"] = round(nom_v * abs(in_min), 0)
    return out


def _format_value(val: int | float | str, kind: str, decimals: int | None = None) -> str:
    if kind == "string":
        return _xml_escape(str(val))
    if kind in ("int", "enum", "bool", "bitfield"):
        return str(int(val))
    fv = float(val)
    if decimals is not None and decimals >= 0:
        s = f"{fv:.{decimals}f}"
        if "." in s:
            s = s.rstrip("0").rstrip(".")
        return "0" if s == "-0" else s
    if fv == int(fv) and abs(fv) < 1e12:
        return str(int(fv))
    return f"{fv:.6g}"


def _param_entry(
    root_name: str,
    name: str,
    val: int | float | str,
    inferred_type: str,
    schema: dict[str, dict[str, Any]] | None,
) -> dict[str, Any]:
    sdef = schema.get(name) if schema else None
    defaults = MC_DEFAULT_BOUNDS if root_name == "MCConfiguration" else APP_DEFAULT_BOUNDS
    ddef = defaults.get(name)
    entry: dict[str, Any] = {
        "name": name,
        "value": val,
        "type": sdef["type"] if sdef else (ddef[0] if ddef else inferred_type),
        "group": _group_for_param(root_name, name),
        "editable": not is_readonly_param(root_name, name),
    }
    if sdef:
        if sdef.get("long_name"):
            entry["long_name"] = sdef["long_name"]
        if sdef.get("unit"):
            entry["unit"] = sdef["unit"]
        if "min" in sdef:
            entry["min"] = sdef["min"]
        if "max" in sdef:
            entry["max"] = sdef["max"]
        if "enum_names" in sdef:
            entry["enum_names"] = sdef["enum_names"]
    elif ddef:
        entry["min"] = ddef[1]
        entry["max"] = ddef[2]
        if ddef[3]:
            entry["unit"] = ddef[3]
    return entry


def verify_vesc_xml(
    raw: bytes,
    *,
    schema_data: bytes | None = None,
    factory_data: bytes | None = None,
) -> dict[str, Any]:
    """Verify structure and cross-field safety invariants of a VESC XML file."""
    schema = parse_vesc_schema(schema_data) if schema_data is not None else None
    doc = _parse_config_doc(raw)
    errors = list(doc["structural_errors"])
    safety_errors, warnings = _check_safety(doc["root_name"], doc["values"], schema=schema)
    errors.extend(safety_errors)
    factory_sha = None
    if factory_data is not None:
        fdoc = _parse_config_doc(factory_data)
        if fdoc["root_name"] != doc["root_name"]:
            raise VescXmlError(
                f"factory baseline root <{fdoc['root_name']}> does not match <{doc['root_name']}>"
            )
        factory_sha = fdoc["sha256"]
    return {
        "ok": len(errors) == 0,
        "format": "vesc-xml",
        "config_type": doc["root_name"],
        "config_version": doc["config_version"],
        "encoding": doc["encoding"],
        "size_bytes": len(raw),
        "sha256": doc["sha256"],
        "parameter_count": len(doc["values"]),
        "editable_count": sum(1 for k in doc["values"] if not is_readonly_param(doc["root_name"], k)),
        "readonly_count": sum(1 for k in doc["values"] if is_readonly_param(doc["root_name"], k)),
        "schema_loaded": schema is not None,
        "schema_parameter_count": len(schema) if schema is not None else 0,
        "factory_baseline_sha256": factory_sha,
        "checksum": {"present": False, "note": "VESC Tool XML exports carry no in-file checksum"},
        "errors": errors,
        "warnings": warnings,
        "hardware_tested": False,
        "flash_ready": False,
        "upstream_source": UPSTREAM_SOURCE,
    }


def inspect_vesc_xml(
    raw: bytes,
    source_path: str | None = None,
    *,
    group: str | None = None,
    editable_only: bool = False,
    schema_data: bytes | None = None,
    factory_data: bytes | None = None,
) -> dict[str, Any]:
    """Read-only inspection of a VESC Tool XML configuration."""
    schema = parse_vesc_schema(schema_data) if schema_data is not None else None
    doc = _parse_config_doc(raw)
    ver = verify_vesc_xml(raw, schema_data=schema_data, factory_data=factory_data)
    params: list[dict[str, Any]] = []
    groups: dict[str, int] = {}
    for name, val in doc["values"].items():
        ent = _param_entry(doc["root_name"], name, val, doc["inferred_types"][name], schema)
        groups[ent["group"]] = groups.get(ent["group"], 0) + 1
        if group is not None and ent["group"] != group:
            continue
        if editable_only and not ent["editable"]:
            continue
        params.append(ent)
    return {
        "path": source_path,
        "identity": {
            "config_type": doc["root_name"],
            "config_version": doc["config_version"],
            "controller_id": doc["values"].get("controller_id"),
            "encoding": doc["encoding"],
        },
        "verification": ver,
        "derived_metrics": _compute_derived_metrics(doc["root_name"], doc["values"]),
        "groups": dict(sorted(groups.items())),
        "parameters": params,
    }


def diff_vesc_xml(raw_a: bytes, raw_b: bytes) -> dict[str, Any]:
    """Compare two VESC Tool XML configurations of the same root type."""
    doc_a = _parse_config_doc(raw_a)
    doc_b = _parse_config_doc(raw_b)
    if doc_a["root_name"] != doc_b["root_name"]:
        raise VescXmlError(
            f"cannot diff <{doc_a['root_name']}> against <{doc_b['root_name']}>"
        )
    all_keys = sorted(set(doc_a["values"]) | set(doc_b["values"]))
    changes: list[dict[str, Any]] = []
    only_a: list[str] = []
    only_b: list[str] = []
    for k in all_keys:
        if k not in doc_b["values"]:
            only_a.append(k)
        elif k not in doc_a["values"]:
            only_b.append(k)
        elif doc_a["values"][k] != doc_b["values"][k]:
            changes.append({
                "name": k,
                "group": _group_for_param(doc_a["root_name"], k),
                "editable": not is_readonly_param(doc_a["root_name"], k),
                "before": doc_a["values"][k],
                "after": doc_b["values"][k],
            })
    return {
        "config_type": doc_a["root_name"],
        "sha256_a": doc_a["sha256"],
        "sha256_b": doc_b["sha256"],
        "identical_bytes": raw_a == raw_b,
        "change_count": len(changes),
        "changes": changes,
        "only_in_a": only_a,
        "only_in_b": only_b,
    }


def apply_vesc_xml_edits(
    raw: bytes,
    edits: list[dict[str, Any]],
    *,
    schema_data: bytes | None = None,
    factory_data: bytes | None = None,
    expected_source_sha256: str | None = None,
) -> tuple[dict[str, Any], bytes]:
    """Validate and apply bounded span-preserving edits to a VESC XML file."""
    if not isinstance(edits, list):
        raise VescXmlError("edits must be a JSON list of {name, value} objects")
    schema = parse_vesc_schema(schema_data) if schema_data is not None else None
    doc = _parse_config_doc(raw)
    if doc["structural_errors"]:
        raise VescXmlError(f"refusing structurally invalid VESC XML: {doc['structural_errors'][0]}")
    if expected_source_sha256 is not None:
        exp = expected_source_sha256.strip().lower()
        if doc["sha256"] != exp:
            raise VescXmlError(f"source SHA-256 mismatch: expected {exp}, got {doc['sha256']}")

    factory_values: dict[str, Any] | None = None
    factory_sha: str | None = None
    if factory_data is not None:
        fdoc = _parse_config_doc(factory_data)
        if fdoc["root_name"] != doc["root_name"]:
            raise VescXmlError(
                f"factory baseline root <{fdoc['root_name']}> does not match <{doc['root_name']}>"
            )
        factory_values = fdoc["values"]
        factory_sha = fdoc["sha256"]

    root_name = doc["root_name"]
    defaults = MC_DEFAULT_BOUNDS if root_name == "MCConfiguration" else APP_DEFAULT_BOUNDS
    new_values = dict(doc["values"])
    replacements: list[tuple[_XmlElem, str]] = []
    seen: set[str] = set()
    applied: list[dict[str, Any]] = []

    for idx, item in enumerate(edits):
        if not isinstance(item, dict):
            raise VescXmlError(f"edit[{idx}] must be an object with 'name' and 'value'")
        extra = set(item) - {"name", "value"}
        if extra:
            raise VescXmlError(f"edit[{idx}] has unknown fields: {sorted(extra)}")
        name = item.get("name")
        if not isinstance(name, str) or not name:
            raise VescXmlError(f"edit[{idx}].name must be a non-empty string")
        if "value" not in item:
            raise VescXmlError(f"edit[{idx}] ({name}) missing 'value'")
        if name in seen:
            raise VescXmlError(f"duplicate edit for parameter {name!r}")
        seen.add(name)
        if name not in doc["elems"]:
            raise VescXmlError(f"parameter {name!r} is not present in <{root_name}>")
        if is_readonly_param(root_name, name):
            raise VescXmlError(f"parameter {name!r} is read-only for safety and cannot be edited offline")

        sdef = schema.get(name) if schema else None
        ddef = defaults.get(name)
        target_type = sdef["type"] if sdef else (ddef[0] if ddef else doc["inferred_types"][name])
        val = item["value"]

        if target_type == "bool":
            if isinstance(val, bool):
                parsed: int | float | str = int(val)
            elif isinstance(val, int) and val in (0, 1):
                parsed = val
            else:
                raise VescXmlError(f"{name} expects boolean (0/1 or true/false)")
        elif target_type in ("int", "enum", "bitfield"):
            if isinstance(val, bool) or not isinstance(val, int):
                raise VescXmlError(f"{name} expects an integer value")
            parsed = val
            if target_type == "enum" and sdef and "enum_names" in sdef:
                if not (0 <= parsed < len(sdef["enum_names"])):
                    raise VescXmlError(
                        f"{name}={parsed} out of enum range 0..{len(sdef['enum_names']) - 1}"
                    )
        elif target_type == "double":
            if isinstance(val, bool) or not isinstance(val, (int, float)):
                raise VescXmlError(f"{name} expects a numeric value")
            fv = float(val)
            if not math.isfinite(fv):
                raise VescXmlError(f"{name} must be finite")
            parsed = fv
        else:
            if not isinstance(val, str):
                raise VescXmlError(f"{name} expects a string value")
            if sdef and "max_len" in sdef and len(val.encode("utf-8")) > int(sdef["max_len"]):
                raise VescXmlError(f"{name} exceeds schema maxLen {sdef['max_len']}")
            parsed = val

        if isinstance(parsed, (int, float)):
            lo = sdef.get("min") if (sdef and "min" in sdef) else (ddef[1] if ddef else None)
            hi = sdef.get("max") if (sdef and "max" in sdef) else (ddef[2] if ddef else None)
            if lo is not None and float(parsed) < float(lo):
                raise VescXmlError(f"{name}={parsed} is below minimum {lo}")
            if hi is not None and float(parsed) > float(hi):
                raise VescXmlError(f"{name}={parsed} exceeds maximum {hi}")
            if factory_values is not None and name in factory_values:
                fv_base = _num(factory_values, name)
                if fv_base is not None:
                    if name in FACTORY_CEILING_FIELDS and float(parsed) > fv_base:
                        raise VescXmlError(
                            f"{name}={parsed} exceeds factory baseline ceiling {fv_base:g}"
                        )
                    if name in FACTORY_FLOOR_FIELDS and float(parsed) < fv_base:
                        raise VescXmlError(
                            f"{name}={parsed} is below factory baseline floor {fv_base:g}"
                        )

        before = doc["values"][name]
        new_values[name] = parsed
        decimals = sdef.get("decimals") if sdef else None
        changed = parsed != before
        if changed:
            formatted = _format_value(parsed, target_type, decimals=decimals)
            replacements.append((doc["elems"][name], formatted))
        applied.append({
            "name": name,
            "before": before,
            "after": parsed,
            "changed": changed,
        })

    safety_errors, warnings = _check_safety(root_name, new_values, schema=schema)
    if safety_errors:
        raise VescXmlError("edited configuration violates safety invariant: " + "; ".join(safety_errors))

    new_text = apply_xml_span_edits(doc["text"], replacements)
    out_bytes = encode_xml_text(new_text, doc["encoding"], doc["bom"]) if replacements else raw
    # Re-parse output to prove well-formedness when changed.
    if replacements:
        _parse_config_doc(out_bytes)

    meta = {
        "format": "vesc-xml",
        "config_type": root_name,
        "config_version": doc["config_version"],
        "identity": {"config_type": root_name, "config_version": doc["config_version"]},
        "source_sha256": doc["sha256"],
        "output_sha256": _sha(out_bytes),
        "source_size_bytes": len(raw),
        "output_size_bytes": len(out_bytes),
        "payload_identical_to_source": out_bytes == raw,
        "edit_count": len(applied),
        "changed_count": sum(1 for e in applied if e["changed"]),
        "edits": applied,
        "derived_metrics": _compute_derived_metrics(root_name, new_values),
        "schema_loaded": schema is not None,
        "factory_baseline_sha256": factory_sha,
        "warnings": warnings,
        "writes_file": False,
        "hardware_tested": False,
        "flash_ready": False,
        "upstream_source": UPSTREAM_SOURCE,
    }
    return meta, out_bytes


def format_inspect_text(report: dict[str, Any]) -> str:
    """Render a compact human-readable summary of :func:`inspect_vesc_xml`."""
    ver = report["verification"]
    ident = report["identity"]
    lines = [
        f"VESC XML: <{ident['config_type']}> v{ident['config_version']} "
        f"({ver['size_bytes']} B, {ver['parameter_count']} params, "
        f"{ver['editable_count']} editable, ok={ver['ok']})",
        f"SHA-256:  {ver['sha256']}",
    ]
    dm = report.get("derived_metrics") or {}
    if dm:
        parts = [f"{k}={v}" for k, v in dm.items()]
        lines.append("Derived:  " + ", ".join(parts))
    for w in ver.get("warnings", []):
        lines.append(f"WARN:     {w}")
    for e in ver.get("errors", []):
        lines.append(f"ERROR:    {e}")
    return "\n".join(lines)


def load_edits_arg(raw_arg: str) -> list[dict[str, Any]]:
    """Parse ``--edits`` CLI argument (JSON file path or inline JSON list)."""
    import json
    from pathlib import Path

    p = Path(raw_arg)
    text = p.read_text(encoding="utf-8") if p.is_file() else raw_arg
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise VescXmlError(f"invalid --edits JSON: {exc}") from exc
    if not isinstance(data, list):
        raise VescXmlError("--edits must decode to a JSON list")
    return data
