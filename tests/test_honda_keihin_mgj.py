"""Tests for the clean-room Honda Keihin CBF1000F SC64 M32R offline editor."""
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
from guzzionboard import honda_keihin_mgj as mgj
from guzzionboard import honda_keihin_mgj_tune as mgjt
from guzzionboard import tune_readiness
from guzzionboard.__main__ import main as cli_main
from guzzionboard.maps import XdfFile
from guzzionboard.server import Api


def _make_synthetic(
    *,
    fuel_val: int = 2500,
    ign_val: int = 100,
    rev_neutral: tuple[int, int] = (8600, 8800),
    rev_main: tuple[int, int] = (10400, 10500),
    rev_ign_off: int = 1000,
    bypass_byte: int = 0x31,
) -> bytes:
    prof = mgj.PROFILES[0]
    buf = bytearray(b"\x00" * mgj.FLASH_SIZE)

    buf[mgj.ERASED_PRE_START : mgj.ERASED_PRE_END] = b"\xff" * (
        mgj.ERASED_PRE_END - mgj.ERASED_PRE_START
    )
    buf[mgj.ERASED_POST_START : mgj.ERASED_POST_END] = b"\xff" * (
        mgj.ERASED_POST_END - mgj.ERASED_POST_START
    )

    buf[mgj.MIKRTH_OFFSET : mgj.MIKRTH_OFFSET + 6] = mgj.MIKRTH_MARKER
    buf[mgj.ECM_ID_OFFSET : mgj.ECM_ID_OFFSET + 5] = prof.ecm_id_raw
    buf[mgj.ECM_ID_OFFSET + 5 : mgj.ECM_ID_OFFSET + 12] = mgj.ECMID_SUFFIX
    buf[mgj.CYL_GROUP_OFFSET : mgj.CYL_GROUP_OFFSET + 4] = mgj.CYL_GROUP_EXPECTED
    buf[mgj.TAIL_FLAGS_OFFSET : mgj.TAIL_FLAGS_OFFSET + mgj.TAIL_FLAGS_LEN] = (
        mgj.TAIL_FLAGS_EXPECTED
    )
    buf[mgj.BYPASS_OFFSET] = bypass_byte
    buf[mgj.TAIL_MASK_HEADER_OFFSET : mgj.TAIL_MASK_HEADER_OFFSET + 12] = mgj.TAIL_MASK_HEADER
    buf[mgj.PRE_SW_OFFSET : mgj.PRE_SW_OFFSET + 2] = prof.pre_sw_raw
    buf[mgj.SW_ID_OFFSET : mgj.SW_ID_OFFSET + 8] = mgj.SW_ID_RAW
    buf[mgj.SW_ID_OFFSET + 8 : mgj.CHECKSUM_OFFSET] = b"\xff" * mgj.POST_SW_PAD_LEN
    buf[mgj.CHECKSUM_OFFSET + 1 : mgj.FLASH_SIZE] = mgj.TAIL_SUFFIX

    for off, word in mgj.CODE_WORDS:
        struct.pack_into(">I", buf, off, word)

    buf[mgj.IGN_THRESH_OFFSET] = mgj.IGN_THRESH_EXPECTED[0]
    buf[mgj.IGN_THRESH_OFFSET + 1] = mgj.IGN_THRESH_EXPECTED[1]

    for ax in mgj.AXES:
        if ax.elem_bytes == 1:
            buf[ax.address : ax.address + ax.count] = bytes(i * 10 for i in range(ax.count))
        else:
            base = 800 if ax.name == "rpm_35" else 0
            step = 300 if ax.name == "rpm_35" else 30
            struct.pack_into(
                f">{ax.count}H", buf, ax.address, *(base + step * i for i in range(ax.count))
            )

    for spec in mgj.MAPS:
        if spec.category in ("fuel_map", "fuel_tps"):
            struct.pack_into(f">{spec.cells}H", buf, spec.z_address, *([fuel_val] * spec.cells))
        elif spec.category in ("ign", "ign_fallback"):
            buf[spec.z_address : spec.z_address + spec.cells] = bytes([ign_val] * spec.cells)
        elif spec.category == "rev_limit_neutral":
            struct.pack_into(">HH", buf, spec.z_address, *rev_neutral)
        elif spec.category == "rev_limit_main":
            struct.pack_into(">HH", buf, spec.z_address, *rev_main)
        elif spec.category == "rev_limit_offset":
            struct.pack_into(">H", buf, spec.z_address, rev_ign_off)

    buf[0x3FFF] = 0
    buf[0x3FFF] = (-sum(buf[: mgj.BOOT_END])) & 0xFF
    return eic.repair_honda_keihin(bytes(buf))


def test_registry_invariants_and_disjoint_spans():
    assert len(mgj.PROFILES) == 1
    assert len(mgj.MAPS) == 25
    assert len(mgj.AXES) == 3
    assert len(mgj.CODE_WORDS) == 55
    used: set[int] = set()
    for ax in mgj.AXES:
        span = set(range(ax.address, ax.address + ax.count * ax.elem_bytes))
        assert not (span & used)
        used |= span
    for spec in mgj.MAPS:
        span = set(range(spec.z_address, spec.z_address + spec.byte_size))
        assert not (span & used), spec.name
        assert mgj.BOOT_END <= min(span) and max(span) < mgj.IGN_THRESH_OFFSET
        used |= span


def test_verify_inspect_edits_and_xdf():
    raw = _make_synthetic()
    rep = mgj.verify_image(raw)
    assert rep.ok and rep.editable and rep.ecu_id == "38770-MGJ-D02"

    info = mgj.inspect_image(raw, "/tmp/38770-MGJ-D02.bin", map_name="ign_cyl1_bank_hi")
    assert len(info["maps"]) == 25
    ig_entry = next(m for m in info["maps"] if m["name"] == "ign_cyl1_bank_hi")
    assert len(ig_entry["grid"]) == 35 and ig_entry["elem_bytes"] == 1
    assert "Honda Keihin CBF1000F SC64" in mgj.format_report(info)

    assert mgj.apply_edits(raw, []).output_bytes == raw

    res = mgj.apply_edits(
        raw,
        [
            {"kind": "scale", "map": "fuel_map_cyl1", "pct": 4.0},
            {"kind": "cell", "map": "fuel_tps_cyl4", "row": 0, "col": 0, "raw": 2600},
            {"kind": "offset", "map": "ign_cyl2_bank_lo", "delta_raw": 6},
            {"kind": "cell", "map": "ign_fallback", "row": 5, "col": 0, "raw": 108},
            {"kind": "rev_limit", "map": "rev_limit_neutral", "resume_rpm": 8900, "cut_rpm": 9100},
            {"kind": "rev_limit", "map": "rev_limit_main", "resume_rpm": 10600, "cut_rpm": 10700},
            {"kind": "scalar", "map": "rev_limit_ign_offset", "raw": 800},
        ],
    )
    assert mgj.verify_image(res.output_bytes).ok
    assert res.output_bytes[: mgj.BOOT_END] == raw[: mgj.BOOT_END]
    assert res.output_bytes[mgj.ERASED_POST_START : mgj.ERASED_POST_END] == (
        raw[mgj.ERASED_POST_START : mgj.ERASED_POST_END]
    )
    assert res.output_bytes[mgj.TAIL_FLAGS_OFFSET : mgj.TAIL_FLAGS_OFFSET + 6] == (
        mgj.TAIL_FLAGS_EXPECTED
    )

    xml = mgj.export_xdf(res.output_bytes)
    root = ET.fromstring(xml)
    assert len(root.findall("XDFTABLE")) == 24
    assert len(root.findall("XDFCONSTANT")) == 1
    xdf = XdfFile.from_string(xml)
    assert len(xdf.tables) == 24 and len(xdf.constants) == 1


def test_fail_closed_and_bounds():
    raw = _make_synthetic()
    assert not mgj.verify_image(raw[:-2]).ok
    assert not mgj.verify_image(_make_synthetic(bypass_byte=0xB1)).repairable

    bad_boot = bytearray(raw)
    bad_boot[0x200] ^= 0x01
    assert not mgj.verify_image(bytes(bad_boot)).repairable

    bad_immo = bytearray(raw)
    bad_immo[mgj.IMMO_OFFSET] ^= 0x01
    assert not mgj.verify_image(eic.repair_honda_keihin(bytes(bad_immo))).layout_ok

    bad_gap = bytearray(raw)
    bad_gap[0x35000] = 0x00
    assert not mgj.verify_image(eic.repair_honda_keihin(bytes(bad_gap))).layout_ok

    stale = bytearray(raw)
    stale[mgj.CHECKSUM_OFFSET] ^= 0x33
    assert mgj.verify_image(bytes(stale)).repairable
    with pytest.raises(mgj.HondaKeihinMgjError):
        mgj.apply_edits(bytes(stale), [])
    assert mgj.apply_edits(bytes(stale), [], allow_checksum_repair=True).output_bytes == raw

    with pytest.raises(mgj.HondaKeihinMgjError):
        mgj.apply_edits(raw, [{"kind": "offset", "map": "ign_cyl1_bank_hi", "delta_raw": 17}])
    with pytest.raises(mgj.HondaKeihinMgjError):
        mgj.apply_edits(raw, [{"kind": "scale", "map": "ign_cyl1_bank_hi", "pct": 1.0}])
    with pytest.raises(mgj.HondaKeihinMgjError):
        mgj.apply_edits(
            raw,
            [{"kind": "rev_limit", "map": "rev_limit_main", "resume_rpm": 10600, "cut_rpm": 10610}],
        )


def test_cli_api_and_readiness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.setenv("GUZZIONBOARD_DATA_DIR", str(tmp_path / "data"))
    src = tmp_path / "38770-MGJ-D02.bin"
    raw = _make_synthetic()
    src.write_bytes(raw)
    src_sha = hashlib.sha256(raw).hexdigest()

    assert cli_main(["honda-keihin-mgj", "verify", str(src)]) == 0
    assert cli_main(["honda-keihin-mgj", "inspect", str(src), "--text"]) == 0
    capsys.readouterr()

    out_bin = tmp_path / "mgj_mod.bin"
    out_man = tmp_path / "mgj_mod.json"
    out_xdf = tmp_path / "mgj_mod.xdf"
    edits = [{"kind": "scalar", "map": "rev_limit_ign_offset", "raw": 800}]
    assert (
        cli_main([
            "honda-keihin-mgj",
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
    assert cli_main(["honda-keihin-mgj", "export-xdf", str(src), "--out", str(out_xdf)]) == 0

    with pytest.raises(ValueError):
        mgjt.write_honda_keihin_mgj_file(str(src), str(src), edits, force=True)

    api = Api.__new__(Api)
    st, prev = api.post_tools_honda_keihin_mgj(
        {"action": "preview", "path": str(src), "edits": edits}
    )
    assert st == 200 and not prev["writes_file"]

    st_ok, built = api.post_tools_honda_keihin_mgj({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": src_sha,
        "expected_output_sha256": prev["output_sha256"],
        "confirm": mgjt.CONFIRM_BUILD,
    })
    assert st_ok == 200 and built["writes_file"]
    if os.name == "posix":
        assert stat.S_IMODE(Path(built["output_path"]).stat().st_mode) == 0o600

    st_x, xres = api.post_tools_honda_keihin_mgj({"action": "export-xdf", "path": str(src)})
    assert st_x == 200 and Path(xres["xdf_path"]).is_file()

    rep = tune_readiness.readiness_report()
    assert "honda-keihin-mgj" in {e["id"] for e in rep["container_editors"]}
