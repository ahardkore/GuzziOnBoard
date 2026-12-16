"""Tests for the clean-room Honda Keihin CB500/CBR500 MPC560x offline editor."""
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
from guzzionboard import honda_keihin_cb500 as cb
from guzzionboard import honda_keihin_cb500_tune as cbt
from guzzionboard import tune_readiness
from guzzionboard.__main__ import main as cli_main
from guzzionboard.maps import XdfFile
from guzzionboard.server import Api


def _make_synthetic(
    part: str,
    *,
    fuel_val: int = 2000,
    ign_val: int = 400,
    ign_ceil_val: int = 300,
    rev_neutral: tuple[int, int] = (8000, 8500),
    rev_main: tuple[int, int] = (8900, 9100),
    rev_ign_off: int = 500,
    boot_bypass: int = 0x00,
    app_bypass: int = 0x31,
) -> bytes:
    prof = next(p for p in cb.PROFILES if p.part_number == part)
    rev = prof.revision
    buf = bytearray(b"\x00" * cb.FLASH_SIZE)

    buf[rev.mikrth_offset : rev.mikrth_offset + 6] = cb.MIKRTH_MARKER
    buf[rev.ecm_id_offset : rev.ecm_id_offset + 5] = prof.ecm_id_raw
    buf[rev.ecm_id_offset + 5 : rev.ecm_id_offset + 12] = cb.ECMID_SUFFIX
    buf[rev.boot_bypass_offset] = boot_bypass
    buf[rev.app_bypass_offset] = app_bypass

    buf[rev.sw_id_offset - 8 : rev.sw_id_offset] = cb.PRE_SW_ZEROS
    buf[rev.sw_id_offset : rev.sw_id_offset + 8] = prof.sw_id_raw
    buf[rev.sw_id_offset + 8 : cb.TAIL_FOOTER_OFFSET] = b"\xff" * (
        cb.TAIL_FOOTER_OFFSET - (rev.sw_id_offset + 8)
    )
    buf[cb.TAIL_FOOTER_OFFSET : cb.TAIL_FOOTER_OFFSET + len(cb.TAIL_FOOTER)] = cb.TAIL_FOOTER
    buf[cb.TAIL_FOOTER_OFFSET + len(cb.TAIL_FOOTER) : cb.CHECKSUM_OFFSET] = (
        b"\xff" * cb.TAIL_FOOTER_PAD_LEN
    )
    buf[cb.CHECKSUM_OFFSET + 1 : cb.FLASH_SIZE] = cb.TAIL_SUFFIX

    for off, word in rev.code_words:
        struct.pack_into(">I", buf, off, word)
    for pt in rev.ptr_tables:
        struct.pack_into(f">{len(pt.expected)}I", buf, pt.address, *pt.expected)

    buf[rev.ign_thresh_offset] = prof.ign_thresh_expected[0]
    buf[rev.ign_thresh_offset + 1] = prof.ign_thresh_expected[1]
    struct.pack_into(">6H", buf, rev.ign_ceiling_offsets_addr, *rev.ign_ceiling_offsets_expected)

    for ax in rev.axes:
        base = 800 if ax.name == "rpm_35" else 10
        step = 250 if ax.name == "rpm_35" else 25
        vals = [base + step * i for i in range(ax.count)]
        struct.pack_into(f">{ax.count}H", buf, ax.address, *vals)
        buf[ax.address + ax.count * 2 : ax.address + ax.count * 2 + 2] = b"\x00\x00"

    for spec in rev.maps:
        if spec.category in ("fuel_map", "fuel_tps"):
            struct.pack_into(f">{spec.cells}H", buf, spec.z_address, *([fuel_val] * spec.cells))
        elif spec.category == "ign":
            struct.pack_into(f">{spec.cells}H", buf, spec.z_address, *([ign_val] * spec.cells))
        elif spec.category in ("ign_fallback", "ign_ceiling"):
            struct.pack_into(
                f">{spec.cells}H", buf, spec.z_address, *([ign_ceil_val] * spec.cells)
            )
        elif spec.category == "rev_limit_neutral":
            struct.pack_into(">HH", buf, spec.z_address, *rev_neutral)
        elif spec.category == "rev_limit_main":
            struct.pack_into(">HH", buf, spec.z_address, *rev_main)
        elif spec.category == "rev_limit_offset":
            struct.pack_into(">H", buf, spec.z_address, rev_ign_off)
        if spec.has_trailing_pad:
            pad_off = spec.z_address + spec.byte_size
            buf[pad_off : pad_off + 2] = b"\x00\x00"

    buf[rev.boot_pad_offset] = 0
    buf[rev.boot_pad_offset] = (-sum(buf[: cb.BOOT_END])) & 0xFF
    assert sum(buf[: cb.BOOT_END]) & 0xFF == 0
    return eic.repair_honda_keihin(bytes(buf))


def test_registry_invariants_and_disjoint_spans():
    assert len(cb.PROFILES) == 9
    assert len(cb.REVISIONS) == 3
    for p in cb.PROFILES:
        assert len(p.revision.maps) == 21
        assert len(p.reference_sha256) == 64
        assert len(p.reference_md5) == 32
    assert len({(p.sw_id_raw, p.ecm_id_raw) for p in cb.PROFILES}) == 9

    for rev in cb.REVISIONS:
        used: set[int] = set()
        for pt in rev.ptr_tables:
            span = set(range(pt.address, pt.address + len(pt.expected) * 4))
            assert not (span & used), f"overlap in {rev.code_rev} {pt.label}"
            used |= span
        for ax in rev.axes:
            span = set(range(ax.address, ax.address + ax.count * 2 + 2))
            assert not (span & used), f"overlap in {rev.code_rev} {ax.name}"
            used |= span
        for spec in rev.maps:
            extra = 2 if spec.has_trailing_pad else 0
            span = set(range(spec.z_address, spec.z_address + spec.byte_size + extra))
            assert not (span & used), f"overlap in {rev.code_rev} {spec.name}"
            assert min(span) >= cb.BOOT_END and max(span) < rev.sw_id_offset - 8
            used |= span
        # Dead cylinder 3/4 stub slots must not be exposed
        names = {m.name for m in rev.maps}
        assert "fuel_map_cyl3" not in names and "ign_cyl3_bank_lo" not in names


@pytest.mark.parametrize("part", [p.part_number for p in cb.PROFILES])
def test_verify_inspect_and_noop_all_profiles(part: str):
    raw = _make_synthetic(part)
    rep = cb.verify_image(raw)
    assert rep.ok and rep.editable and rep.ecu_id == part
    info = cb.inspect_image(raw, f"/tmp/{part}.bin", map_name="fuel_map_cyl1")
    assert len(info["maps"]) == 21
    assert len(info["maps"][0]["grid"]) == 35
    assert "Honda Keihin CB500/CBR500" in cb.format_report(info)

    noop = cb.apply_edits(raw, [])
    assert noop.byte_identical_to_source and noop.output_bytes == raw


@pytest.mark.parametrize("part", ["38770-MGZ-A03", "38770-MJW-D51", "38770-MJW-AQ1"])
def test_edits_xdf_and_guards(part: str):
    raw = _make_synthetic(part)
    res = cb.apply_edits(
        raw,
        [
            {"kind": "scale", "map": "fuel_map_cyl1", "pct": 5.0},
            {"kind": "cell", "map": "fuel_tps_cyl2", "row": 1, "col": 2, "raw": 2100},
            {"kind": "offset", "map": "ign_cyl1_bank_hi", "delta_raw": 10},
            {"kind": "offset", "map": "ign_ceiling_gear2", "delta_raw": -5},
            {"kind": "rev_limit", "map": "rev_limit_neutral", "resume_rpm": 8200, "cut_rpm": 8700},
            {"kind": "rev_limit", "map": "rev_limit_main", "resume_rpm": 9100, "cut_rpm": 9300},
            {"kind": "scalar", "map": "rev_limit_ign_offset", "raw": 600},
        ],
    )
    assert not res.byte_identical_to_source
    assert cb.verify_image(res.output_bytes).ok
    assert res.output_bytes[: cb.BOOT_END] == raw[: cb.BOOT_END]

    # XDF export parses with ElementTree and repo XdfFile
    xml = cb.export_xdf(res.output_bytes)
    root = ET.fromstring(xml)
    assert len(root.findall("XDFTABLE")) == 20
    assert len(root.findall("XDFCONSTANT")) == 1
    assert root.find("XDFHEADER/DEFAULTS").attrib["lsbfirst"] == "0"
    xdf = XdfFile.from_string(xml)
    assert len(xdf.tables) == 20 and len(xdf.constants) == 1

    # Negative guards
    with pytest.raises(cb.HondaKeihinCb500Error):
        cb.apply_edits(raw, [{"kind": "scale", "map": "fuel_map_cyl1", "pct": 16.0}])
    with pytest.raises(cb.HondaKeihinCb500Error):
        cb.apply_edits(raw, [{"kind": "offset", "map": "ign_cyl1_bank_hi", "delta_raw": 49}])
    with pytest.raises(cb.HondaKeihinCb500Error):
        cb.apply_edits(
            raw, [{"kind": "rev_limit", "map": "rev_limit_main", "resume_rpm": 9100, "cut_rpm": 9120}]
        )
    with pytest.raises(cb.HondaKeihinCb500Error):
        cb.apply_edits(raw, [{"kind": "scalar", "map": "rev_limit_ign_offset", "raw": 1600}])
    with pytest.raises(cb.HondaKeihinCb500Error):
        cb.apply_edits(
            raw,
            [
                {"kind": "cell", "map": "fuel_map_cyl1", "row": 0, "col": 0, "raw": 2001},
                {"kind": "cell", "map": "fuel_map_cyl1", "row": 0, "col": 0, "raw": 2002},
            ],
        )


def test_fail_closed_boot_bypass_pad_and_repair():
    raw = _make_synthetic("38770-MJW-AQ1")
    prof = next(p for p in cb.PROFILES if p.part_number == "38770-MJW-AQ1")
    rev = prof.revision

    assert not cb.verify_image(raw[:-1]).ok
    assert not cb.verify_image(_make_synthetic("38770-MJW-AQ1", boot_bypass=0x01)).repairable
    assert not cb.verify_image(_make_synthetic("38770-MJW-AQ1", app_bypass=0x80 | 0x31)).repairable

    bad_boot = bytearray(raw)
    bad_boot[0x100] ^= 0x01
    assert not cb.verify_image(bytes(bad_boot)).repairable

    bad_pad = bytearray(raw)
    bad_pad[rev.maps[0].z_address + rev.maps[0].byte_size] = 0x01
    assert not cb.verify_image(bytes(bad_pad)).layout_ok

    # Stale checksum byte repair requires allow_checksum_repair=True
    stale = bytearray(raw)
    stale[cb.CHECKSUM_OFFSET] ^= 0x55
    srep = cb.verify_image(bytes(stale))
    assert not srep.ok and srep.repairable
    with pytest.raises(cb.HondaKeihinCb500Error):
        cb.apply_edits(bytes(stale), [])
    fixed = cb.apply_edits(bytes(stale), [], allow_checksum_repair=True)
    assert fixed.output_bytes == raw


def test_cli_api_and_readiness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.setenv("GUZZIONBOARD_DATA_DIR", str(tmp_path / "data"))
    src = tmp_path / "38770-MGZ-A03.bin"
    raw = _make_synthetic("38770-MGZ-A03")
    src.write_bytes(raw)
    src_sha = hashlib.sha256(raw).hexdigest()

    assert cli_main(["honda-keihin-cb500", "verify", str(src)]) == 0
    assert cli_main(["honda-keihin-cb500", "inspect", str(src), "--text"]) == 0
    capsys.readouterr()

    out_bin = tmp_path / "mod.bin"
    out_man = tmp_path / "mod.json"
    out_xdf = tmp_path / "mod.xdf"
    edits = [{"kind": "rev_limit", "map": "rev_limit_main", "resume_rpm": 9100, "cut_rpm": 9300}]
    assert (
        cli_main([
            "honda-keihin-cb500",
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
    assert cli_main(["honda-keihin-cb500", "export-xdf", str(src), "--out", str(out_xdf)]) == 0
    assert out_xdf.is_file()

    # In-place overwrite refused
    with pytest.raises(ValueError):
        cbt.write_honda_keihin_cb500_file(str(src), str(src), edits, force=True)

    api = Api.__new__(Api)
    st, prev = api.post_tools_honda_keihin_cb500(
        {"action": "preview", "path": str(src), "edits": edits}
    )
    assert st == 200 and not prev["writes_file"]

    st_bad, _ = api.post_tools_honda_keihin_cb500({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": src_sha,
        "expected_output_sha256": prev["output_sha256"],
        "confirm": "WRONG",
    })
    assert st_bad == 400

    st_ok, built = api.post_tools_honda_keihin_cb500({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": src_sha,
        "expected_output_sha256": prev["output_sha256"],
        "confirm": cbt.CONFIRM_BUILD,
    })
    assert st_ok == 200 and built["writes_file"]
    if os.name == "posix":
        assert stat.S_IMODE(Path(built["output_path"]).stat().st_mode) == 0o600

    st_x, xres = api.post_tools_honda_keihin_cb500({"action": "export-xdf", "path": str(src)})
    assert st_x == 200 and Path(xres["xdf_path"]).is_file()

    rep = tune_readiness.readiness_report()
    ids = {e["id"] for e in rep["container_editors"]}
    assert "honda-keihin-cb500" in ids
