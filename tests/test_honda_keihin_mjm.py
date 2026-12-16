"""Tests for the clean-room Honda Keihin VFR800F RC79 (38770-MJM-D14) editor."""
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
from guzzionboard import honda_keihin_mjm as mjm
from guzzionboard import honda_keihin_mjm_tune as mjmt
from guzzionboard import tune_readiness
from guzzionboard.__main__ import main as cli_main
from guzzionboard.maps import XdfFile
from guzzionboard.server import Api


def _make_synthetic(
    *,
    fuel_val: int = 2400,
    ign_val: int = 380,
    rev_main: tuple[int, int] = (12100, 12300),
    rev_ign_off: int = 800,
    boot_bypass: int = 0x00,
    app_bypass: int = 0x55,
) -> bytes:
    buf = bytearray(b"\x00" * mjm.FLASH_SIZE)
    buf[mjm.BOOT_PAD_START : mjm.BOOT_END] = b"\xff" * (mjm.BOOT_END - mjm.BOOT_PAD_START)
    buf[mjm.BOOT_BYPASS_OFFSET] = boot_bypass
    buf[mjm.APP_HEADER_OFFSET : mjm.APP_HEADER_OFFSET + mjm.APP_HEADER_LEN] = (
        mjm.APP_HEADER_EXPECTED
    )
    buf[mjm.APP_BYPASS_OFFSET] = app_bypass
    buf[mjm.PRE_SW_OFFSET : mjm.PRE_SW_OFFSET + len(mjm.PRE_SW_EXPECTED)] = mjm.PRE_SW_EXPECTED
    buf[mjm.SW_ID_OFFSET : mjm.SW_ID_OFFSET + 8] = mjm.SW_ID_RAW
    buf[mjm.POST_SW_FF_START : mjm.TAIL_FOOTER_OFFSET] = b"\xff" * (
        mjm.TAIL_FOOTER_OFFSET - mjm.POST_SW_FF_START
    )
    buf[mjm.TAIL_FOOTER_OFFSET : mjm.TAIL_FOOTER_OFFSET + len(mjm.TAIL_FOOTER)] = mjm.TAIL_FOOTER
    buf[mjm.TAIL_FOOTER_OFFSET + len(mjm.TAIL_FOOTER) : mjm.CHECKSUM_OFFSET] = (
        b"\xff" * mjm.TAIL_FOOTER_PAD_LEN
    )
    buf[mjm.CHECKSUM_OFFSET + 1 : mjm.FLASH_SIZE] = mjm.TAIL_SUFFIX
    buf[mjm.IGN_THRESH_OFFSET : mjm.IGN_THRESH_OFFSET + len(mjm.IGN_THRESH_EXPECTED)] = (
        mjm.IGN_THRESH_EXPECTED
    )
    buf[mjm.IGN_CEIL_HDR_OFFSET : mjm.IGN_CEIL_HDR_OFFSET + len(mjm.IGN_CEIL_HDR_EXPECTED)] = (
        mjm.IGN_CEIL_HDR_EXPECTED
    )
    struct.pack_into(">6H", buf, mjm.IGN_CEIL_STEPS_OFFSET, *mjm.IGN_CEIL_STEPS_EXPECTED)

    for off, word in mjm.CODE_WORDS:
        struct.pack_into(">I", buf, off, word)
    for pt in mjm.PTR_TABLES:
        struct.pack_into(f">{len(pt.expected)}I", buf, pt.address, *pt.expected)
    for ax in mjm.AXES:
        base, step = (800, 300) if ax.unit == "RPM" else (0, 30)
        struct.pack_into(
            f">{ax.count}H", buf, ax.address, *(base + step * i for i in range(ax.count))
        )
        struct.pack_into(">H", buf, ax.pad_offset, 0)
    for spec in mjm.MAPS:
        if spec.category in ("fuel_map", "fuel_tps"):
            struct.pack_into(f">{spec.cells}H", buf, spec.z_address, *([fuel_val] * spec.cells))
        elif spec.category in ("ign", "ign_fallback", "ign_ceiling"):
            struct.pack_into(f">{spec.cells}H", buf, spec.z_address, *([ign_val] * spec.cells))
        elif spec.category == "rev_limit_main":
            struct.pack_into(">HH", buf, spec.z_address, *rev_main)
        elif spec.category == "rev_limit_offset":
            struct.pack_into(">H", buf, spec.z_address, rev_ign_off)
        if spec.has_trailing_pad:
            struct.pack_into(">H", buf, spec.z_address + spec.byte_size, 0)

    buf[mjm.BOOT_CSUM_OFFSET] = 0
    buf[mjm.BOOT_CSUM_OFFSET] = (-sum(buf[: mjm.BOOT_END])) & 0xFF
    return eic.repair_honda_keihin(bytes(buf))


def test_registry_invariants_and_verify():
    assert len(mjm.PROFILES) == 1 and len(mjm.MAPS) == 50 and len(mjm.AXES) == 3
    assert len(mjm.PTR_TABLES) == 3 and len(mjm.CODE_WORDS) == 36
    raw = _make_synthetic()
    rep = mjm.verify_image(raw)
    assert rep.ok and rep.boot_ok and rep.app_ok and rep.editable
    assert rep.ecu_id == "38770-MJM-D14" and rep.ecm_id == "01017A0103"
    info = mjm.inspect_image(raw, "/tmp/mjm.bin", map_name="ign_bank0_4v_cyl1")
    assert len(info["maps"]) == 50
    assert mjm.apply_edits(raw, []).output_bytes == raw

    res = mjm.apply_edits(raw, [
        {"kind": "scale", "map": "fuel_map_4v_cyl1", "pct": 3.0},
        {"kind": "offset", "map": "ign_bank0_2v_cyl1", "delta_raw": -8},
        {"kind": "rev_limit", "map": "rev_limit_main", "resume_rpm": 12400, "cut_rpm": 12600},
        {"kind": "scalar", "map": "rev_limit_ign_offset", "raw": 600},
    ])
    assert mjm.verify_image(res.output_bytes).ok
    xml = mjm.export_xdf(res.output_bytes)
    root = ET.fromstring(xml)
    assert len(root.findall("XDFTABLE")) == 49 and len(root.findall("XDFCONSTANT")) == 1
    assert len(XdfFile.from_string(xml).tables) == 49


def test_fail_closed_and_bounds():
    raw = _make_synthetic()
    assert not mjm.verify_image(raw[:-4]).ok
    assert not mjm.verify_image(_make_synthetic(boot_bypass=1)).repairable
    assert not mjm.verify_image(_make_synthetic(app_bypass=0xD5)).repairable
    bad_boot = bytearray(raw)
    bad_boot[0x200] ^= 1
    assert not mjm.verify_image(bytes(bad_boot)).repairable
    stale = bytearray(raw)
    stale[mjm.CHECKSUM_OFFSET] ^= 0x22
    assert mjm.verify_image(bytes(stale)).repairable
    assert mjm.apply_edits(bytes(stale), [], allow_checksum_repair=True).output_bytes == raw
    with pytest.raises(mjm.HondaKeihinMjmError):
        mjm.apply_edits(raw, [{"kind": "offset", "map": "ign_neutral", "delta_raw": 49}])


def test_cli_api_and_readiness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.setenv("GUZZIONBOARD_DATA_DIR", str(tmp_path / "data"))
    src = tmp_path / "38770-MJM-D14.bin"
    raw = _make_synthetic()
    src.write_bytes(raw)
    src_sha = hashlib.sha256(raw).hexdigest()
    assert cli_main(["honda-keihin-mjm", "verify", str(src)]) == 0
    assert cli_main(["honda-keihin-mjm", "inspect", str(src), "--text"]) == 0
    capsys.readouterr()
    edits = [{"kind": "scalar", "map": "rev_limit_ign_offset", "raw": 600}]
    out_bin, out_man, out_xdf = tmp_path / "o.bin", tmp_path / "o.json", tmp_path / "o.xdf"
    assert cli_main([
        "honda-keihin-mjm", "build", str(src), "--edits", json.dumps(edits),
        "--out", str(out_bin), "--manifest", str(out_man),
    ]) == 0
    assert cli_main(["honda-keihin-mjm", "export-xdf", str(src), "--out", str(out_xdf)]) == 0
    api = Api.__new__(Api)
    st, prev = api.post_tools_honda_keihin_mjm({"action": "preview", "path": str(src), "edits": edits})
    assert st == 200 and not prev["writes_file"]
    st2, built = api.post_tools_honda_keihin_mjm({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": src_sha, "expected_output_sha256": prev["output_sha256"],
        "confirm": mjmt.CONFIRM_BUILD,
    })
    assert st2 == 200 and built["writes_file"]
    if os.name == "posix":
        assert stat.S_IMODE(Path(built["output_path"]).stat().st_mode) == 0o600
    assert "honda-keihin-mjm" in {e["id"] for e in tune_readiness.readiness_report()["container_editors"]}
