"""Tests for the clean-room Honda Keihin BeAT POP eSP (30400-K61-601) editor."""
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
from guzzionboard import honda_keihin_k61 as k61
from guzzionboard import honda_keihin_k61_tune as k61t
from guzzionboard import tune_readiness
from guzzionboard.__main__ import main as cli_main
from guzzionboard.maps import XdfFile
from guzzionboard.server import Api


def _make_synthetic(
    *,
    fuel_val: int = 3200,
    ign_val: int = 420,
    rev_main: tuple[int, int] = (9400, 9500),
    rev_ign_off: int = 1500,
    boot_bypass: int = 0x00,
    app_bypass: int = 0x04,
) -> bytes:
    buf = bytearray(b"\x00" * k61.FLASH_SIZE)
    buf[k61.BOOT_DESC_OFFSET : k61.BOOT_DESC_OFFSET + len(k61.BOOT_DESC_EXPECTED)] = (
        k61.BOOT_DESC_EXPECTED
    )
    buf[k61.BOOT_BYPASS_OFFSET] = boot_bypass
    buf[k61.APP_FLAGS_OFFSET : k61.APP_FLAGS_OFFSET + k61.APP_FLAGS_LEN] = k61.APP_FLAGS_EXPECTED
    buf[k61.APP_BYPASS_OFFSET] = app_bypass
    buf[k61.PRE_SW_OFFSET : k61.PRE_SW_OFFSET + len(k61.PRE_SW_EXPECTED)] = k61.PRE_SW_EXPECTED
    buf[k61.SW_ID_OFFSET : k61.SW_ID_OFFSET + 8] = k61.SW_ID_RAW
    buf[k61.GAP1_START : k61.GAP1_END] = b"\xff" * (k61.GAP1_END - k61.GAP1_START)
    buf[k61.GAP2_START : k61.CHECKSUM_OFFSET] = b"\xff" * (k61.CHECKSUM_OFFSET - k61.GAP2_START)
    buf[k61.CHECKSUM_OFFSET + 1 : k61.FLASH_SIZE] = k61.TAIL_SUFFIX

    for off, word in k61.CODE_WORDS:
        struct.pack_into(">I", buf, off, word)
    for ax in k61.AXES:
        base, step = (800, 300) if ax.unit == "RPM" else (0, 30)
        struct.pack_into(
            f">{ax.count}H", buf, ax.address, *(base + step * i for i in range(ax.count))
        )
        struct.pack_into(">H", buf, ax.pad_offset, 0)
    for spec in k61.MAPS:
        if spec.category in ("fuel_tps", "fuel_fallback"):
            struct.pack_into(f">{spec.cells}H", buf, spec.z_address, *([fuel_val] * spec.cells))
        elif spec.category in ("ign", "ign_fallback"):
            struct.pack_into(f">{spec.cells}H", buf, spec.z_address, *([ign_val] * spec.cells))
        elif spec.category == "rev_limit_main":
            struct.pack_into(">HH", buf, spec.z_address, *rev_main)
        elif spec.category == "rev_limit_offset":
            struct.pack_into(">H", buf, spec.z_address, rev_ign_off)
        if spec.has_trailing_pad:
            struct.pack_into(">H", buf, spec.z_address + spec.byte_size, 0)

    buf[k61.BOOT_CSUM_OFFSET] = 0
    buf[k61.BOOT_CSUM_OFFSET] = (-sum(buf[: k61.BOOT_END])) & 0xFF
    return eic.repair_honda_keihin(bytes(buf))


def test_registry_invariants_and_verify():
    assert len(k61.PROFILES) == 1 and len(k61.MAPS) == 7 and len(k61.AXES) == 2
    assert len(k61.CODE_WORDS) == 34
    raw = _make_synthetic()
    rep = k61.verify_image(raw)
    assert rep.ok and rep.boot_ok and rep.app_ok and rep.editable
    assert rep.ecu_id == "30400-K61-601"
    info = k61.inspect_image(raw, "/tmp/k61.bin", map_name="fuel_main")
    assert len(info["maps"]) == 7 and len(info["maps"][1]["grid"]) == 29
    assert k61.apply_edits(raw, []).output_bytes == raw

    res = k61.apply_edits(raw, [
        {"kind": "scale", "map": "fuel_main", "pct": 3.0},
        {"kind": "offset", "map": "ign_main", "delta_raw": 8},
        {"kind": "rev_limit", "map": "rev_limit_main", "resume_rpm": 9600, "cut_rpm": 9700},
        {"kind": "scalar", "map": "rev_limit_ign_offset", "raw": 1200},
    ])
    assert k61.verify_image(res.output_bytes).ok
    xml = k61.export_xdf(res.output_bytes)
    root = ET.fromstring(xml)
    assert len(root.findall("XDFTABLE")) == 6 and len(root.findall("XDFCONSTANT")) == 1
    assert len(XdfFile.from_string(xml).tables) == 6


def test_fail_closed_and_bounds():
    raw = _make_synthetic()
    assert not k61.verify_image(raw[:-4]).ok
    assert not k61.verify_image(_make_synthetic(boot_bypass=1)).repairable
    assert not k61.verify_image(_make_synthetic(app_bypass=0x84)).repairable
    bad_boot = bytearray(raw)
    bad_boot[0x200] ^= 1
    assert not k61.verify_image(bytes(bad_boot)).repairable
    stale = bytearray(raw)
    stale[k61.CHECKSUM_OFFSET] ^= 0x11
    assert k61.verify_image(bytes(stale)).repairable
    assert k61.apply_edits(bytes(stale), [], allow_checksum_repair=True).output_bytes == raw
    with pytest.raises(k61.HondaKeihinK61Error):
        k61.apply_edits(raw, [{"kind": "offset", "map": "ign_main", "delta_raw": 49}])


def test_cli_api_and_readiness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.setenv("GUZZIONBOARD_DATA_DIR", str(tmp_path / "data"))
    src = tmp_path / "30400-K61-601.bin"
    raw = _make_synthetic()
    src.write_bytes(raw)
    src_sha = hashlib.sha256(raw).hexdigest()
    assert cli_main(["honda-keihin-k61", "verify", str(src)]) == 0
    assert cli_main(["honda-keihin-k61", "inspect", str(src), "--text"]) == 0
    capsys.readouterr()
    edits = [{"kind": "scalar", "map": "rev_limit_ign_offset", "raw": 1200}]
    out_bin, out_man, out_xdf = tmp_path / "o.bin", tmp_path / "o.json", tmp_path / "o.xdf"
    assert cli_main([
        "honda-keihin-k61", "build", str(src), "--edits", json.dumps(edits),
        "--out", str(out_bin), "--manifest", str(out_man),
    ]) == 0
    assert cli_main(["honda-keihin-k61", "export-xdf", str(src), "--out", str(out_xdf)]) == 0
    api = Api.__new__(Api)
    st, prev = api.post_tools_honda_keihin_k61({"action": "preview", "path": str(src), "edits": edits})
    assert st == 200 and not prev["writes_file"]
    st2, built = api.post_tools_honda_keihin_k61({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": src_sha, "expected_output_sha256": prev["output_sha256"],
        "confirm": k61t.CONFIRM_BUILD,
    })
    assert st2 == 200 and built["writes_file"]
    if os.name == "posix":
        assert stat.S_IMODE(Path(built["output_path"]).stat().st_mode) == 0o600
    assert "honda-keihin-k61" in {e["id"] for e in tune_readiness.readiness_report()["container_editors"]}
