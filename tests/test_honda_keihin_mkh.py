"""Tests for the clean-room Honda Keihin X-ADV 750 RC95 MPC560x offline editor."""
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
from guzzionboard import honda_keihin_mkh as mkh
from guzzionboard import honda_keihin_mkh_tune as mkht
from guzzionboard import tune_readiness
from guzzionboard.__main__ import main as cli_main
from guzzionboard.maps import XdfFile
from guzzionboard.server import Api


def _make_synthetic(
    *,
    fuel_val: int = 3200,
    ign_val: int = 380,
    rev_main: tuple[int, int] = (7300, 7500),
    rev_ign_off: int = 2000,
    boot_bypass: int = 0x00,
    app_bypass: int = 0x31,
) -> bytes:
    buf = bytearray(b"\x00" * mkh.FLASH_SIZE)
    buf[mkh.BOOT_PAD_START : mkh.BOOT_END] = b"\xff" * (mkh.BOOT_END - mkh.BOOT_PAD_START)
    buf[mkh.BOOT_BYPASS_OFFSET] = boot_bypass

    buf[mkh.APP_FLAGS_OFFSET : mkh.APP_FLAGS_OFFSET + mkh.APP_FLAGS_LEN] = (
        mkh.APP_FLAGS_EXPECTED
    )
    buf[mkh.APP_BYPASS_OFFSET] = app_bypass

    buf[mkh.PRE_SW_OFFSET : mkh.PRE_SW_OFFSET + len(mkh.PRE_SW_EXPECTED)] = mkh.PRE_SW_EXPECTED
    buf[mkh.SW_ID_OFFSET : mkh.SW_ID_OFFSET + 8] = mkh.SW_ID_RAW
    buf[mkh.SW_ID_OFFSET + 8 : mkh.POST_SW_PAD_END] = b"\xff" * (
        mkh.POST_SW_PAD_END - (mkh.SW_ID_OFFSET + 8)
    )
    buf[mkh.PRE_FOOTER_PAD_OFFSET : mkh.TAIL_FOOTER_OFFSET] = b"\xff" * mkh.PRE_FOOTER_PAD_LEN
    buf[mkh.TAIL_FOOTER_OFFSET : mkh.TAIL_FOOTER_OFFSET + len(mkh.TAIL_FOOTER)] = mkh.TAIL_FOOTER
    buf[mkh.TAIL_FOOTER_OFFSET + len(mkh.TAIL_FOOTER) : mkh.CHECKSUM_OFFSET] = (
        b"\xff" * mkh.TAIL_FOOTER_PAD_LEN
    )
    buf[mkh.CHECKSUM_OFFSET + 1 : mkh.FLASH_SIZE] = mkh.TAIL_SUFFIX

    buf[mkh.IGN_THRESH_OFFSET : mkh.IGN_THRESH_OFFSET + 4] = mkh.IGN_THRESH_EXPECTED
    buf[mkh.IGN_CEIL_TIMERS_OFFSET : mkh.IGN_CEIL_TIMERS_OFFSET + 8] = (
        mkh.IGN_CEIL_TIMERS_EXPECTED
    )
    struct.pack_into(">6H", buf, mkh.IGN_CEIL_STEPS_OFFSET, *mkh.IGN_CEIL_STEPS_EXPECTED)

    for off, word in mkh.CODE_WORDS:
        struct.pack_into(">I", buf, off, word)

    for pt in mkh.PTR_TABLES:
        struct.pack_into(f">{len(pt.expected)}I", buf, pt.address, *pt.expected)

    for ax in mkh.AXES:
        base = 600 if ax.name == "rpm_35" else (96 if ax.name == "map_25" else 0)
        step = 200 if ax.name == "rpm_35" else (20 if ax.name == "map_25" else 30)
        struct.pack_into(
            f">{ax.count}H", buf, ax.address, *(base + step * i for i in range(ax.count))
        )
        struct.pack_into(">H", buf, ax.pad_offset, 0)

    for spec in mkh.MAPS:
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

    buf[mkh.BOOT_CSUM_OFFSET] = 0
    buf[mkh.BOOT_CSUM_OFFSET] = (-sum(buf[: mkh.BOOT_END])) & 0xFF
    return eic.repair_honda_keihin(bytes(buf))


def test_registry_invariants_and_disjoint_spans():
    assert len(mkh.PROFILES) == 1
    assert len(mkh.MAPS) == 21
    assert len(mkh.AXES) == 3
    assert len(mkh.PTR_TABLES) == 3
    assert len(mkh.CODE_WORDS) == 35
    cw_used: set[int] = set()
    for off, _ in mkh.CODE_WORDS:
        span = set(range(off, off + 4))
        assert not (span & cw_used), hex(off)
        cw_used |= span
    used: set[int] = set()
    for ax in mkh.AXES:
        span = set(range(ax.address, ax.address + ax.count * ax.elem_bytes + 2))
        assert not (span & used)
        used |= span
    for pt in mkh.PTR_TABLES:
        span = set(range(pt.address, pt.address + len(pt.expected) * 4))
        assert not (span & used)
        used |= span
    for spec in mkh.MAPS:
        extra = 2 if spec.has_trailing_pad else 0
        span = set(range(spec.z_address, spec.z_address + spec.byte_size + extra))
        assert not (span & used), spec.name
        assert 0x6D2F0 <= min(span) and (spec.z_address + spec.byte_size) <= 0x7419C
        used |= span


def test_verify_inspect_edits_and_xdf():
    raw = _make_synthetic()
    rep = mkh.verify_image(raw)
    assert rep.ok and rep.boot_ok and rep.app_ok and rep.bypass_ok
    assert rep.editable and rep.ecu_id == "38770-MKH-D42" and rep.ecm_id is None

    info = mkh.inspect_image(raw, "/tmp/38770-MKH-D42.bin", map_name="ign_bank_hi_cyl1")
    assert len(info["maps"]) == 21
    ig = next(m for m in info["maps"] if m["name"] == "ign_bank_hi_cyl1")
    assert len(ig["grid"]) == 35 and len(ig["grid"][0]) == 25 and ig["elem_bytes"] == 2
    assert "Honda Keihin X-ADV 750 RC95" in mkh.format_report(info)

    assert mkh.apply_edits(raw, []).output_bytes == raw

    res = mkh.apply_edits(
        raw,
        [
            {"kind": "scale", "map": "fuel_map_cyl1", "pct": 4.0},
            {"kind": "cell", "map": "fuel_tps_cyl2", "row": 0, "col": 0, "raw": 3300},
            {"kind": "offset", "map": "ign_aux_cyl1", "delta_raw": 12},
            {"kind": "offset", "map": "ign_ceiling_gear3", "delta_raw": -8},
            {"kind": "cell", "map": "ign_fallback", "row": 5, "col": 0, "raw": 390},
            {"kind": "rev_limit", "map": "rev_limit_main", "resume_rpm": 7500, "cut_rpm": 7700},
            {"kind": "scalar", "map": "rev_limit_ign_offset", "raw": 1500},
        ],
    )
    assert mkh.verify_image(res.output_bytes).ok
    assert res.output_bytes[: mkh.BOOT_END] == raw[: mkh.BOOT_END]
    assert res.output_bytes[mkh.APP_FLAGS_OFFSET : mkh.APP_FLAGS_OFFSET + 8] == (
        mkh.APP_FLAGS_EXPECTED
    )

    xml = mkh.export_xdf(res.output_bytes)
    root = ET.fromstring(xml)
    assert len(root.findall("XDFTABLE")) == 20
    assert len(root.findall("XDFCONSTANT")) == 1
    xdf = XdfFile.from_string(xml)
    assert len(xdf.tables) == 20 and len(xdf.constants) == 1


def test_fail_closed_and_bounds():
    raw = _make_synthetic()
    assert not mkh.verify_image(raw[:-4]).ok
    assert not mkh.verify_image(_make_synthetic(boot_bypass=0x01)).repairable
    assert not mkh.verify_image(_make_synthetic(app_bypass=0xB1)).repairable

    bad_boot = bytearray(raw)
    bad_boot[0x400] ^= 0x01
    assert not mkh.verify_image(bytes(bad_boot)).repairable

    bad_pad = bytearray(raw)
    struct.pack_into(">H", bad_pad, 0x6D2F0 + mkh.MAP_2D_BYTES, 0x0001)
    assert not mkh.verify_image(eic.repair_honda_keihin(bytes(bad_pad))).layout_ok

    bad_steps = bytearray(raw)
    struct.pack_into(">H", bad_steps, mkh.IGN_CEIL_STEPS_OFFSET, 6)
    assert not mkh.verify_image(eic.repair_honda_keihin(bytes(bad_steps))).layout_ok

    stale = bytearray(raw)
    stale[mkh.CHECKSUM_OFFSET] ^= 0x22
    assert mkh.verify_image(bytes(stale)).repairable
    with pytest.raises(mkh.HondaKeihinMkhError):
        mkh.apply_edits(bytes(stale), [])
    assert mkh.apply_edits(bytes(stale), [], allow_checksum_repair=True).output_bytes == raw

    with pytest.raises(mkh.HondaKeihinMkhError):
        mkh.apply_edits(raw, [{"kind": "offset", "map": "ign_bank_hi_cyl1", "delta_raw": 49}])
    with pytest.raises(mkh.HondaKeihinMkhError):
        mkh.apply_edits(raw, [{"kind": "scale", "map": "ign_bank_hi_cyl1", "pct": 1.0}])
    with pytest.raises(mkh.HondaKeihinMkhError):
        mkh.apply_edits(
            raw,
            [{"kind": "rev_limit", "map": "rev_limit_main", "resume_rpm": 7500, "cut_rpm": 7510}],
        )


def test_cli_api_and_readiness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.setenv("GUZZIONBOARD_DATA_DIR", str(tmp_path / "data"))
    src = tmp_path / "38770-MKH-D42.bin"
    raw = _make_synthetic()
    src.write_bytes(raw)
    src_sha = hashlib.sha256(raw).hexdigest()

    assert cli_main(["honda-keihin-mkh", "verify", str(src)]) == 0
    assert cli_main(["honda-keihin-mkh", "inspect", str(src), "--text"]) == 0
    capsys.readouterr()

    out_bin = tmp_path / "mkh_mod.bin"
    out_man = tmp_path / "mkh_mod.json"
    out_xdf = tmp_path / "mkh_mod.xdf"
    edits = [{"kind": "scalar", "map": "rev_limit_ign_offset", "raw": 1500}]
    assert (
        cli_main([
            "honda-keihin-mkh",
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
    assert cli_main(["honda-keihin-mkh", "export-xdf", str(src), "--out", str(out_xdf)]) == 0

    with pytest.raises(ValueError):
        mkht.write_honda_keihin_mkh_file(str(src), str(src), edits, force=True)

    api = Api.__new__(Api)
    st, prev = api.post_tools_honda_keihin_mkh(
        {"action": "preview", "path": str(src), "edits": edits}
    )
    assert st == 200 and not prev["writes_file"]

    st_ok, built = api.post_tools_honda_keihin_mkh({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": src_sha,
        "expected_output_sha256": prev["output_sha256"],
        "confirm": mkht.CONFIRM_BUILD,
    })
    assert st_ok == 200 and built["writes_file"]
    if os.name == "posix":
        assert stat.S_IMODE(Path(built["output_path"]).stat().st_mode) == 0o600

    st_x, xres = api.post_tools_honda_keihin_mkh({"action": "export-xdf", "path": str(src)})
    assert st_x == 200 and Path(xres["xdf_path"]).is_file()

    rep = tune_readiness.readiness_report()
    assert "honda-keihin-mkh" in {e["id"] for e in rep["container_editors"]}
