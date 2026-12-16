"""Tests for the clean-room Honda Keihin CB600F/CBR600F PC41 M32R offline editor."""
from __future__ import annotations

import hashlib
import json
import os
import stat
import struct
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from guzzionboard import ecu_image_checksums as eic
from guzzionboard import honda_keihin_mgm as mgm
from guzzionboard import honda_keihin_mgm_tune as mgmt
from guzzionboard import tune_readiness
from guzzionboard.__main__ import main as cli_main
from guzzionboard.maps import XdfFile
from guzzionboard.server import Api


def _make_synthetic(
    *,
    fuel_val: int = 2400,
    ign_val: int = 100,
    rev_main: tuple[int, int] = (13400, 13500),
    rev_ign_off: int = 500,
    speed_en: int = 3648,
    top_rpm: int = 12400,
    vss_rpm: int = 12400,
    bypass_byte: int = 0x31,
) -> bytes:
    prof = mgm.PROFILES[0]
    buf = bytearray(b"\x00" * mgm.FLASH_SIZE)

    buf[mgm.MIKRTH_OFFSET : mgm.MIKRTH_OFFSET + 6] = mgm.MIKRTH_MARKER
    buf[mgm.ECM_ID_OFFSET : mgm.ECM_ID_OFFSET + 5] = prof.ecm_id_raw
    buf[mgm.ECM_ID_OFFSET + 5 : mgm.ECM_ID_OFFSET + 12] = mgm.ECMID_SUFFIX
    buf[mgm.CYL_GROUP_OFFSET : mgm.CYL_GROUP_OFFSET + 4] = mgm.CYL_GROUP_EXPECTED
    buf[mgm.PTR_TERM_OFFSET : mgm.PTR_TERM_OFFSET + 8] = mgm.PTR_TERM_EXPECTED
    buf[mgm.TAIL_FLAGS_OFFSET : mgm.TAIL_FLAGS_OFFSET + mgm.TAIL_FLAGS_LEN] = (
        mgm.TAIL_FLAGS_EXPECTED
    )
    buf[mgm.BYPASS_OFFSET] = bypass_byte
    buf[mgm.TAIL_MASK_HEADER_OFFSET : mgm.TAIL_MASK_HEADER_OFFSET + 12] = mgm.TAIL_MASK_HEADER
    buf[mgm.PRE_SW_OFFSET : mgm.PRE_SW_OFFSET + 2] = prof.pre_sw_raw
    buf[mgm.SW_ID_OFFSET : mgm.SW_ID_OFFSET + 8] = mgm.SW_ID_RAW
    buf[mgm.SW_ID_OFFSET + 8 : mgm.CHECKSUM_OFFSET] = b"\xff" * mgm.POST_SW_PAD_LEN
    buf[mgm.CHECKSUM_OFFSET + 1 : mgm.FLASH_SIZE] = mgm.TAIL_SUFFIX

    for off, word in mgm.CODE_WORDS:
        struct.pack_into(">I", buf, off, word)
    for pp in mgm.PTR_PAIRS:
        struct.pack_into(">II", buf, pp.address, pp.ms0, pp.ms1)

    for thr_off in (mgm.IGN_THRESH_MS0_OFFSET, mgm.IGN_THRESH_MS1_OFFSET):
        buf[thr_off] = mgm.IGN_THRESH_EXPECTED[0]
        buf[thr_off + 1] = mgm.IGN_THRESH_EXPECTED[1]
    for slot_off in (mgm.SOFT_CUT_SLOTS_MS0, mgm.SOFT_CUT_SLOTS_MS1):
        buf[slot_off : slot_off + 12] = mgm.SOFT_CUT_DISABLED_PREFIX

    # Mark read-only all-FF ceiling tables
    buf[0x39FEE:0x3A6C4] = b"\xff" * (0x3A6C4 - 0x39FEE)
    buf[0x3F6C6:0x3FD9C] = b"\xff" * (0x3FD9C - 0x3F6C6)

    for ax in mgm.AXES:
        if ax.elem_bytes == 1:
            buf[ax.address : ax.address + ax.count] = bytes(i * 10 for i in range(ax.count))
        else:
            is_rpm = ax.name.startswith("rpm_35")
            base = 500 if is_rpm else 0
            step = 380 if is_rpm else 30
            struct.pack_into(
                f">{ax.count}H", buf, ax.address, *(base + step * i for i in range(ax.count))
            )

    for spec in mgm.MAPS:
        if spec.category in ("fuel_map", "fuel_tps"):
            struct.pack_into(f">{spec.cells}H", buf, spec.z_address, *([fuel_val] * spec.cells))
        elif spec.category in ("ign", "ign_fallback"):
            buf[spec.z_address : spec.z_address + spec.cells] = bytes([ign_val] * spec.cells)
        elif spec.category == "rev_limit_main":
            struct.pack_into(">HH", buf, spec.z_address, *rev_main)
        elif spec.category == "rev_limit_offset":
            struct.pack_into(">H", buf, spec.z_address, rev_ign_off)
        elif spec.category == "speed_limit_scalar":
            struct.pack_into(">H", buf, spec.z_address, speed_en)
        elif spec.category == "top_speed_rpm_scalar":
            val = vss_rpm if "vss_fault" in spec.name else top_rpm
            struct.pack_into(">H", buf, spec.z_address, val)

    buf[0x3FFF] = 0
    buf[0x3FFF] = (-sum(buf[: mgm.BOOT_END])) & 0xFF
    return eic.repair_honda_keihin(bytes(buf))


def test_registry_invariants_and_disjoint_spans():
    assert len(mgm.PROFILES) == 1
    assert len(mgm.MAPS) == 42
    assert len(mgm.AXES) == 6
    assert len(mgm.PTR_PAIRS) == 29
    assert len(mgm.CODE_WORDS) == 46
    used: set[int] = set()
    for ax in mgm.AXES:
        span = set(range(ax.address, ax.address + ax.count * ax.elem_bytes))
        assert not (span & used)
        used |= span
    for pp in mgm.PTR_PAIRS:
        span = set(range(pp.address, pp.address + 8))
        assert not (span & used)
        used |= span
    for ro_start, ro_len in ((0x39FEE, 0x6D6), (0x3F6C6, 0x6D6), (0x22A38, 12), (0x2370C, 12)):
        used |= set(range(ro_start, ro_start + ro_len))
    for spec in mgm.MAPS:
        span = set(range(spec.z_address, spec.z_address + spec.byte_size))
        assert not (span & used), spec.name
        assert mgm.BOOT_END <= min(span) and max(span) < mgm.IGN_THRESH_MS1_OFFSET
        used |= span


def test_verify_inspect_edits_and_xdf():
    raw = _make_synthetic()
    rep = mgm.verify_image(raw)
    assert rep.ok and rep.editable and rep.ecu_id == "38770-MGM-D11"

    info = mgm.inspect_image(raw, "/tmp/38770-MGM-D11.bin", map_name="ign_cyl14_bank_hi_ms0")
    assert len(info["maps"]) == 42
    assert info["profile"]["ms0_equals_ms1_map_block"] is True
    ig_entry = next(m for m in info["maps"] if m["name"] == "ign_cyl14_bank_hi_ms0")
    assert len(ig_entry["grid"]) == 35 and ig_entry["elem_bytes"] == 1
    spd_entry = next(m for m in info["maps"] if m["name"] == "speed_limit_enable_ms0")
    assert spd_entry["value_kmh_at_div16"] == 228.0 and spd_entry["disabled"] is False
    assert "Honda Keihin CB600F/CBR600F PC41" in mgm.format_report(info)

    assert mgm.apply_edits(raw, []).output_bytes == raw

    res = mgm.apply_edits(
        raw,
        [
            {"kind": "scale", "map": "fuel_map_cyl1_ms0", "pct": 3.0},
            {"kind": "cell", "map": "fuel_tps_cyl4_ms1", "row": 0, "col": 0, "raw": 2500},
            {"kind": "offset", "map": "ign_cyl23_bank_lo_ms0", "delta_raw": -4},
            {"kind": "cell", "map": "ign_fallback_ms1", "row": 5, "col": 0, "raw": 106},
            {"kind": "rev_limit", "map": "rev_limit_main_ms0", "resume_rpm": 13600, "cut_rpm": 13700},
            {"kind": "scalar", "map": "rev_limit_ign_offset_ms1", "raw": 700},
            {"kind": "scalar", "map": "speed_limit_enable_ms0", "raw": 0xFFFF},
            {"kind": "scalar", "map": "top_speed_rpm_cut_ms0", "raw": 0xFFFF},
            {"kind": "scalar", "map": "top_speed_rpm_vss_fault_ms1", "raw": 13000},
        ],
    )
    assert mgm.verify_image(res.output_bytes).ok
    assert res.output_bytes[: mgm.BOOT_END] == raw[: mgm.BOOT_END]
    assert res.output_bytes[0x39FEE:0x3A6C4] == raw[0x39FEE:0x3A6C4]
    assert res.output_bytes[0x3F6C6:0x3FD9C] == raw[0x3F6C6:0x3FD9C]

    # Re-enable a disabled 0xFFFF scalar back into range
    res2 = mgm.apply_edits(
        res.output_bytes,
        [{"kind": "scalar", "map": "speed_limit_enable_ms0", "raw": 4000}],
    )
    assert mgm.verify_image(res2.output_bytes).ok

    xml = mgm.export_xdf(res.output_bytes)
    root = ET.fromstring(xml)
    assert len(root.findall("XDFTABLE")) == 34
    assert len(root.findall("XDFCONSTANT")) == 8
    xdf = XdfFile.from_string(xml)
    assert len(xdf.tables) == 34 and len(xdf.constants) == 8


def test_fail_closed_and_bounds():
    raw = _make_synthetic()
    assert not mgm.verify_image(raw[:-1]).ok
    assert not mgm.verify_image(_make_synthetic(bypass_byte=0xB1)).repairable

    bad_boot = bytearray(raw)
    bad_boot[0x200] ^= 0x01
    assert not mgm.verify_image(bytes(bad_boot)).repairable

    bad_immo = bytearray(raw)
    bad_immo[mgm.IMMO_OFFSET] ^= 0x01
    assert not mgm.verify_image(eic.repair_honda_keihin(bytes(bad_immo))).layout_ok

    bad_grp = bytearray(raw)
    bad_grp[mgm.CYL_GROUP_OFFSET] = 1
    assert not mgm.verify_image(eic.repair_honda_keihin(bytes(bad_grp))).layout_ok

    stale = bytearray(raw)
    stale[mgm.CHECKSUM_OFFSET] ^= 0x55
    assert mgm.verify_image(bytes(stale)).repairable
    with pytest.raises(mgm.HondaKeihinMgmError):
        mgm.apply_edits(bytes(stale), [])
    assert mgm.apply_edits(bytes(stale), [], allow_checksum_repair=True).output_bytes == raw

    with pytest.raises(mgm.HondaKeihinMgmError):
        mgm.apply_edits(raw, [{"kind": "offset", "map": "ign_cyl14_bank_hi_ms0", "delta_raw": 17}])
    with pytest.raises(mgm.HondaKeihinMgmError):
        mgm.apply_edits(raw, [{"kind": "scalar", "map": "rev_limit_ign_offset_ms0", "raw": 0xFFFF}])
    with pytest.raises(mgm.HondaKeihinMgmError):
        mgm.apply_edits(raw, [{"kind": "scalar", "map": "speed_limit_enable_ms0", "raw": 6400}])
    with pytest.raises(mgm.HondaKeihinMgmError):
        mgm.apply_edits(
            raw,
            [{"kind": "rev_limit", "map": "rev_limit_main_ms0", "resume_rpm": 13500, "cut_rpm": 13510}],
        )


def test_cli_api_and_readiness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.setenv("GUZZIONBOARD_DATA_DIR", str(tmp_path / "data"))
    src = tmp_path / "38770-MGM-D11.bin"
    raw = _make_synthetic()
    src.write_bytes(raw)
    src_sha = hashlib.sha256(raw).hexdigest()

    assert cli_main(["honda-keihin-mgm", "verify", str(src)]) == 0
    assert cli_main(["honda-keihin-mgm", "inspect", str(src), "--text"]) == 0
    capsys.readouterr()

    out_bin = tmp_path / "mgm_mod.bin"
    out_man = tmp_path / "mgm_mod.json"
    out_xdf = tmp_path / "mgm_mod.xdf"
    edits = [{"kind": "scalar", "map": "rev_limit_ign_offset_ms0", "raw": 750}]
    assert (
        cli_main([
            "honda-keihin-mgm",
            "build",
            str(src),
            "--edits",
            json.dumps(edits),
            "--out",
            str(out_bin),
            "--manifest",
            str(out_man),
        ])
        == 0
    )
    assert out_bin.is_file() and out_man.is_file()
    assert cli_main(["honda-keihin-mgm", "export-xdf", str(src), "--out", str(out_xdf)]) == 0

    with pytest.raises(ValueError):
        mgmt.write_honda_keihin_mgm_file(str(src), str(src), edits, force=True)

    api = Api.__new__(Api)
    st, prev = api.post_tools_honda_keihin_mgm(
        {"action": "preview", "path": str(src), "edits": edits}
    )
    assert st == 200 and not prev["writes_file"]

    st_ok, built = api.post_tools_honda_keihin_mgm({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": src_sha,
        "expected_output_sha256": prev["output_sha256"],
        "confirm": mgmt.CONFIRM_BUILD,
    })
    assert st_ok == 200 and built["writes_file"]
    if os.name == "posix":
        assert stat.S_IMODE(Path(built["output_path"]).stat().st_mode) == 0o600

    st_x, xres = api.post_tools_honda_keihin_mgm({"action": "export-xdf", "path": str(src)})
    assert st_x == 200 and Path(xres["xdf_path"]).is_file()

    rep = tune_readiness.readiness_report()
    assert "honda-keihin-mgm" in {e["id"] for e in rep["container_editors"]}
