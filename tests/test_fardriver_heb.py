"""Offline unit, CLI, and HTTP tests for FarDriver compact 696-byte ``.heb`` tools.

Uses purely synthetic 696-byte ``.heb`` buffers and synthetic serial strings;
zero real captures or owner serial numbers are bundled.
"""
from __future__ import annotations

import json
import os
import stat
import struct
from pathlib import Path

import pytest

from guzzionboard import fardriver_heb as fd
from guzzionboard import fardriver_heb_tune as fdt
from guzzionboard import resources
from guzzionboard.__main__ import main as cli_main
from guzzionboard.server import Api


def _set_field(words: dict[int, int], slug: str, raw: int) -> None:
    fld = fd.FIELDS_BY_SLUG[slug]
    mask = ((1 << fld.bits) - 1) << fld.lo
    words[fld.addr] = (words[fld.addr] & ~mask) | ((raw << fld.lo) & mask)


def _make_synthetic_heb(
    *,
    fw_code: str = "HA",
    sw_ver: int = 80,
    serial: str = "SYNTH-FD-TEST-000123",
    binding_word: int = 0x00B0,
    digest_b9: int = 0x1234,
) -> bytes:
    """Build a valid, plausible synthetic 696-byte compact FarDriver ``.heb``."""
    words: dict[int, int] = {a: 0 for a in fd.HEB_ADDRS}
    # Identity: fw_code (0x86 hi, 0x87 lo), sw_ver (0x87 hi), custom code 'TT' (0x20), special 'Z' (0x6E hi)
    words[0x86] = ord(fw_code[0]) << 8
    words[0x87] = ord(fw_code[1]) | (sw_ver << 8)
    words[0x20] = ord("T") | (ord("T") << 8)
    words[0x67] = 720  # 72.0 V
    words[0x6E] = 1 | (ord("Z") << 8)
    words[0x05] = 42  # save count
    # Save stamp 2026-09-01 12:34:56
    words[0x22] = 26 | (9 << 8)
    words[0x23] = 1 | (12 << 8)
    words[0x24] = 34 | (56 << 8)
    words[fd.COMMAND_ADDR] = 0x0488
    words[fd.DIGEST_ADDR] = digest_b9

    # Synthetic serial across 0xA1..0xAA (20 bytes)
    ser_bytes = serial.encode("ascii").ljust(20, b"\x00")[:20]
    for i, addr in enumerate(sorted(fd.SERIAL_ADDRS)):
        words[addr] = struct.unpack_from("<H", ser_bytes, i * 2)[0]
    # Binding store (0xAD = 0x00B0 means empty)
    words[0xAD] = binding_word

    # Plausible base editable fields matching all specs and cross-field invariants
    defaults = {
        "throttle_response_profile": 0,
        "throttle_accel_step": 64,
        "throttle_decel_step": 64,
        "throttle_release_response": 32,
        "eco_accel_coeff": 3,
        "accel_curve_interval_ms": 100,
        "energy_feedback_mode": 1,
        "battery_capacity_ah": 50,
        "empty_battery_point": 800,
        "full_battery_point": 1200,
        "boost_release_delay_s": 30,
        "regen_current_normal_a": 5,
        "regen_current_max_a": 12,
        "low_gear_line_current_ratio": 40,
        "mid_gear_line_current_ratio": 75,
        "low_gear_phase_current_ratio": 45,
        "mid_gear_phase_current_ratio": 80,
    }
    for slug, val in defaults.items():
        fld = fd.FIELDS_BY_SLUG[slug]
        spec = fd.BASE_EDIT_SPECS[slug]
        raw = fd._encode_edit_raw(fld, spec, float(val))
        _set_field(words, slug, raw)
    for rpm in range(500, 9500, 500):
        slug = f"regen_curve_{rpm}_rpm"
        if slug in fd.BASE_EDIT_SPECS:
            raw = fd._encode_edit_raw(fd.FIELDS_BY_SLUG[slug], fd.BASE_EDIT_SPECS[slug], -5.0)
            _set_field(words, slug, raw)

    # Factory-clamped fields (nonzero -> unlocked only when factory_data supplied)
    _set_field(words, "high_gear_line_current_a", 120 * 4)
    _set_field(words, "high_gear_phase_current_a", 300 * 4)
    _set_field(words, "boost_line_current_a", 120 * 4)
    _set_field(words, "boost_phase_current_a", 320 * 4)
    _set_field(words, "boost_duration_s", 10)
    _set_field(words, "low_gear_speed_rpm", 1800)
    _set_field(words, "mid_gear_speed_rpm", 2800)
    _set_field(words, "high_gear_speed_rpm", 4200)
    _set_field(words, "speed_limiter_rpm", 5000)
    for rpm in (500, 1000, 1500, 2000):
        _set_field(words, f"power_curve_{rpm}_rpm", 100)

    ext = bytearray(fd.EXTENDED_SIZE)
    struct.pack_into("<H", ext, 17 * 2, 0xF000)
    return fd.serialize_heb(words, bytes(ext))


def test_layout_counts_and_wire_frame_vectors():
    assert fd.HEB_SIZE == 696
    assert len(fd.HEB_ADDRS) == 156
    assert 0x5D not in fd.HEB_ADDRS
    assert len(fd.FIELDS) == 245
    assert len(fd.BASE_EDIT_SPECS) == 35
    assert len(fd.FACTORY_ONLY_SLUGS) == 27

    # CRC-16/MODBUS init=0x7F3C and 8-byte command vectors
    assert fd.crc16_fardriver_bytes(bytes.fromhex("AAC62F2F4100")) == bytes.fromhex("89A0")
    assert fd.crc16_fardriver_bytes(bytes.fromhex("AAC6A0A08804")) == bytes.fromhex("C50C")
    assert fd.crc16_fardriver_bytes(bytes.fromhex("AAC6A0A08808")) == bytes.fromhex("C509")
    assert fd.encode_command_frame(19, 7, 1, 95) == bytes.fromhex("AA13EC07015F10EF")
    assert fd.encode_command_frame(19, 7, 10, 56) == bytes.fromhex("AA13EC070A38F20D")
    assert fd.encode_write_word_frame(0x2F, 0x0041) == bytes.fromhex("AAC62F2F410089A0")

    # Protected registers refused for offline write-frame encoding
    for forbidden in (fd.COMMAND_ADDR, fd.DIGEST_ADDR, 0xA1, 0xAB, 0xAC):
        with pytest.raises(ValueError):
            fd.encode_write_word_frame(forbidden, 0)


def test_parse_verify_and_serial_binding_redaction():
    raw_serial = "SYNTH-SECRET-998877"
    data = _make_synthetic_heb(serial=raw_serial, binding_word=0xBEEF)
    img = fd.parse_heb(data)
    assert fd.serialize_heb(img.words, img.extended) == data

    ver = fd.verify_heb(data)
    assert ver["ok"] is True
    assert ver["identity"]["firmware_id"] == "HA80"
    assert ver["identity"]["firmware_verified"] is True
    assert ver["identity"]["binding_store_nonempty"] is True
    assert ver["identity"]["settings_digest_0xb9"] == "0x1234"
    assert ver["identity"]["settings_digest_0xb9_recomputed"] is False

    insp = fd.inspect_heb(data)
    other = _make_synthetic_heb(serial="DIFFERENT-SER-112233", binding_word=0x00B0)
    diff = fd.diff_hebs(data, other)
    dump = json.dumps([ver, insp, diff, fd.format_report(insp)])
    assert raw_serial not in dump
    assert "SECRET-998877" not in dump
    assert "DIFFERENT-SER" not in dump
    assert "BEEF" not in dump.upper()
    assert any(r["redacted"] for r in diff["changes_by_kind"]["identity"])
    assert any(r["redacted"] for r in diff["changes_by_kind"]["binding"])

    with pytest.raises(ValueError):
        fd.parse_heb(b"\x00" * 695)


def test_edits_gates_factory_clamping_and_0xb9_preserved():
    base = _make_synthetic_heb(digest_b9=0x29CB)
    # Single byte edit at word 0x2F (throttle_accel_step 64 -> 65, byte offset 0x5E)
    res = fd.apply_edits(base, [{"field": "throttle_accel_step", "value": 65}])
    assert res.changed_byte_count == 1
    assert res.output_bytes[0x5E] == 65
    assert base[0x5E] == 64
    assert res.output_bytes[:0x5E] == base[:0x5E]
    assert res.output_bytes[0x5F:] == base[0x5F:]
    assert fd.parse_heb(res.output_bytes).words[fd.DIGEST_ADDR] == 0x29CB
    assert res.metadata_dict()["settings_digest_0xb9_recomputed"] is False
    assert res.ram_write_frames[0]["frame_hex"] == "AAC62F2F410089A0"

    # Factory-only field blocked without factory_data
    with pytest.raises(ValueError, match="factory"):
        fd.apply_edits(base, [{"field": "high_gear_line_current_a", "value": 100}])
    # Allowed at or below factory (120 A -> 100 A), blocked above (125 A)
    res_f = fd.apply_edits(base, [{"field": "high_gear_line_current_a", "value": 100}], factory_data=base)
    assert res_f.highest_risk_tier == "high"
    with pytest.raises(ValueError, match="outside allowed range"):
        fd.apply_edits(base, [{"field": "high_gear_line_current_a", "value": 125}], factory_data=base)
    # Zero power curve slot remains non-editable even with factory
    with pytest.raises(ValueError):
        fd.apply_edits(base, [{"field": "power_curve_8000_rpm", "value": 50}], factory_data=base)

    # Untested firmware gate (opt-in required)
    other_fw = _make_synthetic_heb(fw_code="HB", sw_ver=91)
    with pytest.raises(ValueError, match="allow_untested_firmware"):
        fd.apply_edits(other_fw, [{"field": "throttle_accel_step", "value": 65}])
    ok_opt = fd.apply_edits(
        other_fw, [{"field": "throttle_accel_step", "value": 65}], allow_untested_firmware=True
    )
    assert ok_opt.changed_byte_count == 1

    # Flat/all-zero (Worthless-style) rejected even with allow_untested_firmware
    with pytest.raises(ValueError):
        fd.apply_edits(
            b"\x00" * fd.HEB_SIZE,
            [{"field": "throttle_accel_step", "value": 65}],
            allow_untested_firmware=True,
        )


def test_cli_and_http_api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]):
    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    src = tmp_path / "base.heb"
    src.write_bytes(_make_synthetic_heb())
    src_sha = fd.parse_heb(src.read_bytes()).sha256

    assert cli_main(["fardriver-heb", "verify", str(src)]) == 0
    assert json.loads(capsys.readouterr().out)["verification"]["ok"] is True

    assert cli_main(["fardriver-heb", "inspect", str(src), "--kind", "identity", "--text"]) == 0
    txt = capsys.readouterr().out
    assert "SYNTH-FD-TEST" not in txt
    assert "0xB9" in txt

    edits = [{"field": "throttle_accel_step", "delta": 2}]
    out_heb = tmp_path / "tuned.heb"
    out_man = tmp_path / "tuned.json"
    assert cli_main([
        "fardriver-heb", "build", str(src), "--edits", json.dumps(edits),
        "--out", str(out_heb), "--manifest", str(out_man),
    ]) == 0
    assert out_heb.is_file() and out_man.is_file()
    capsys.readouterr()

    # Refuses in-place overwrite
    assert cli_main(["fardriver-heb", "build", str(src), "--edits", json.dumps(edits), "--out", str(src)]) == 2
    assert cli_main(["fardriver-heb", "diff", str(src), str(out_heb)]) == 0
    assert json.loads(capsys.readouterr().out)["changed_byte_count"] == 1

    api = Api.__new__(Api)
    st, prev = api.post_tools_fardriver_heb({"action": "preview", "path": str(src), "edits": edits})
    assert st == 200 and prev["writes_file"] is False and prev["changed_byte_count"] == 1
    st_bad, _ = api.post_tools_fardriver_heb({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": src_sha, "expected_output_sha256": prev["output_sha256"],
        "confirm": "WRONG",
    })
    assert st_bad == 400
    st_ok, built = api.post_tools_fardriver_heb({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": src_sha, "expected_output_sha256": prev["output_sha256"],
        "confirm": fdt.CONFIRM_BUILD,
    })
    assert st_ok == 200 and built["writes_file"] is True
    if os.name == "posix":
        assert stat.S_IMODE(Path(built["output_path"]).stat().st_mode) == 0o600
    st_extra, _ = api.post_tools_fardriver_heb({"action": "verify", "path": str(src), "bogus": 1})
    assert st_extra == 400
