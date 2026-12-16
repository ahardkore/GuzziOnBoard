"""Tests for the clean-room Honda Keihin CB650/CBR650 MPC560x offline editor."""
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
from guzzionboard import honda_keihin_cb650 as cb
from guzzionboard import honda_keihin_cb650_tune as cbt
from guzzionboard import tune_readiness
from guzzionboard.__main__ import main as cli_main
from guzzionboard.maps import XdfFile
from guzzionboard.server import Api


def _make_synthetic(
    part: str,
    *,
    fuel_val: int = 2000,
    ign_val: int = 400,
    ign_ceil_val: int = 350,
    ign_over_clamp: bool = False,
    rev_main: tuple[int, int] | None = None,
    rev_ign_off: int = 500,
    boot_bypass: int = 0x00,
    app_bypass: int | None = None,
) -> bytes:
    prof = next(p for p in cb.PROFILES if p.part_number == part)
    rev = prof.revision
    buf = bytearray(b"\x00" * rev.flash_size)

    buf[rev.mikrth_offset : rev.mikrth_offset + 6] = cb.MIKRTH_MARKER
    buf[rev.ecm_id_offset : rev.ecm_id_offset + 5] = prof.ecm_id_raw
    buf[rev.ecm_id_offset + 5 : rev.ecm_id_offset + 12] = cb.ECMID_SUFFIX
    buf[rev.boot_bypass_offset] = boot_bypass
    buf[rev.app_bypass_offset] = (
        app_bypass if app_bypass is not None else (0x59 if rev.code_rev == "mje_256" else 0x79)
    )

    buf[rev.sw_id_offset - 8 : rev.sw_id_offset] = cb.PRE_SW_ZEROS
    buf[rev.sw_id_offset : rev.sw_id_offset + 8] = prof.sw_id_raw
    buf[rev.sw_id_offset + 8 : rev.footer_offset] = b"\xff" * (
        rev.footer_offset - (rev.sw_id_offset + 8)
    )
    buf[rev.footer_offset : rev.footer_offset + len(cb.TAIL_FOOTER)] = cb.TAIL_FOOTER
    buf[rev.footer_offset + len(cb.TAIL_FOOTER) : rev.checksum_offset] = (
        b"\xff" * cb.TAIL_FOOTER_PAD_LEN
    )
    buf[rev.checksum_offset + 1 : rev.flash_size] = cb.TAIL_SUFFIX

    for off, word in rev.code_words:
        struct.pack_into(">I", buf, off, word)
    for pt in rev.ptr_tables:
        struct.pack_into(f">{len(pt.expected)}I", buf, pt.address, *pt.expected)

    buf[rev.ign_thresh_offset] = prof.ign_thresh_expected[0]
    buf[rev.ign_thresh_offset + 1] = prof.ign_thresh_expected[1]
    struct.pack_into(">6H", buf, rev.ign_ceiling_offsets_addr, *rev.ign_ceiling_offsets_expected)

    for ax in rev.axes:
        base = 800 if ax.name == "rpm_35" else 10
        step = 300 if ax.name == "rpm_35" else 25
        vals = [base + step * i for i in range(ax.count)]
        struct.pack_into(f">{ax.count}H", buf, ax.address, *vals)
        buf[ax.address + ax.count * 2 : ax.address + ax.count * 2 + 2] = b"\x00\x00"

    default_rev = (12900, 13000) if rev.code_rev == "mkn_512" else (11900, 12000)
    rm = rev_main if rev_main is not None else default_rev
    for spec in rev.maps:
        if spec.category in ("fuel_map", "fuel_tps"):
            struct.pack_into(f">{spec.cells}H", buf, spec.z_address, *([fuel_val] * spec.cells))
        elif spec.category == "ign":
            vals = [ign_val] * spec.cells
            if ign_over_clamp:
                vals[-1] = 1030
            struct.pack_into(f">{spec.cells}H", buf, spec.z_address, *vals)
        elif spec.category in ("ign_fallback", "ign_ceiling"):
            struct.pack_into(
                f">{spec.cells}H", buf, spec.z_address, *([ign_ceil_val] * spec.cells)
            )
        elif spec.category == "rev_limit_pair":
            struct.pack_into(">HH", buf, spec.z_address, *rm)
        elif spec.category == "rev_limit_offset":
            struct.pack_into(">H", buf, spec.z_address, rev_ign_off)
        if spec.has_trailing_pad:
            pad_off = spec.z_address + spec.byte_size
            buf[pad_off : pad_off + 2] = b"\x00\x00"

    # Balance read-only 32 KiB bootloader zero-sum using boot_pad_offset
    buf[rev.boot_pad_offset] = 0
    buf[rev.boot_pad_offset] = (-sum(buf[: cb.BOOT_END])) & 0xFF
    assert sum(buf[: cb.BOOT_END]) & 0xFF == 0
    return eic.repair_honda_keihin(bytes(buf))


def test_registry_invariants_and_disjoint_spans():
    assert len(cb.PROFILES) == 7
    assert len(cb.REVISIONS) == 3
    for p in cb.PROFILES:
        assert len(p.revision.maps) == 30
        assert len(p.reference_sha256) == 64
        assert len(p.reference_md5) == 32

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
            assert spec.z_address >= cb.BOOT_END
            assert spec.z_address + spec.byte_size <= rev.sw_id_offset - 8
            assert not (span & used), f"overlap in {rev.code_rev} {spec.name}"
            used |= span
        for off, _ in rev.code_words:
            assert not (set(range(off, off + 4)) & used)


@pytest.mark.parametrize("part", [p.part_number for p in cb.PROFILES])
def test_all_seven_synthetic_profiles_verify_inspect_and_xdf(part: str):
    raw = _make_synthetic(part, ign_over_clamp=(part == "38770-MJE-D41"))
    rep = cb.verify_image(raw)
    assert rep.ok and rep.editable and rep.repairable
    assert rep.boot_ok and rep.app_ok and rep.bypass_ok and rep.checksum_ok
    assert rep.ecu_id == part
    assert rep.checksum_layout == "tail-end-8-ff"

    info = cb.inspect_image(raw, f"/abs/{part}.bin", map_name="fuel_tps_cyl1")
    assert info["writes_file"] is False
    assert info["flash_ready"] is False
    assert info["hardware_tested"] is False
    assert len(info["maps"]) == 30
    sel = next(m for m in info["maps"] if m["name"] == "fuel_tps_cyl1")
    assert len(sel["grid"]) == 35 and len(sel["grid"][0]) == 25
    assert len(sel["x_values"]) == 25 and len(sel["y_values"]) == 35
    if part == "38770-MJE-D41":
        ign0 = next(m for m in info["maps"] if m["name"] == "ign_cyl1_bank_lo")
        assert ign0["runtime_clamp_max"] == 1024
        assert ign0["cells_above_runtime_clamp"] == 1

    text = cb.format_report(info)
    assert part in text and "30 entries" in text

    xdf_xml = cb.export_xdf(raw)
    root = ET.fromstring(xdf_xml)
    assert len(root.findall("XDFTABLE")) == 29
    assert len(root.findall("XDFCONSTANT")) == 1
    parsed = XdfFile.from_string(xdf_xml)
    assert len(parsed.tables) == 29
    assert len(parsed.constants) == 1


@pytest.mark.parametrize("part", ["38770-MJE-D41", "38770-MJE-TB1", "38770-MKN-T11"])
def test_edits_round_trip_and_checksum_repair(part: str):
    raw = _make_synthetic(part, ign_over_clamp=True)
    base_rev = 13000 if "MKN" in part else 12000
    edits = [
        {"kind": "scale", "map": "fuel_map_cyl1", "pct": 5.0},
        {"kind": "cell", "map": "fuel_tps_cyl2", "row": 10, "col": 5, "raw": 2100},
        {"kind": "offset", "map": "ign_cyl1_bank_lo", "delta_raw": 12},
        {"kind": "cell", "map": "ign_ceiling_gear2", "row": 12, "col": 0, "raw": 380},
        {"kind": "offset", "map": "ign_fallback", "delta_raw": -10},
        {"kind": "rev_limit", "map": "rev_limit_main", "resume_rpm": base_rev + 200,
         "cut_rpm": base_rev + 300},
        {"kind": "scalar", "map": "rev_limit_ign_offset", "raw": 700},
    ]
    res = cb.apply_edits(raw, edits)
    assert not res.byte_identical_to_source
    assert cb.verify_image(res.output_bytes).ok
    assert eic.verify_honda_keihin(res.output_bytes)["ok"]
    assert res.output_bytes[: cb.BOOT_END] == raw[: cb.BOOT_END]
    prof = next(p for p in cb.PROFILES if p.part_number == part)
    # Stock 1030 + 12 = 1042 preserved inside 0..1088
    ign0 = prof.map_by_name["ign_cyl1_bank_lo"]
    assert struct.unpack_from(">H", res.output_bytes, ign0.z_address + ign0.byte_size - 2)[0] == 1042
    # Stale checksum rejected without allow_checksum_repair, accepted with it
    stale = bytearray(res.output_bytes)
    stale[prof.revision.checksum_offset] ^= 0x5A
    rep_stale = cb.verify_image(bytes(stale))
    assert not rep_stale.ok and rep_stale.repairable and rep_stale.boot_ok and not rep_stale.app_ok
    with pytest.raises(cb.HondaKeihinCb650Error, match="allow_checksum_repair"):
        cb.apply_edits(bytes(stale), [])
    fixed = cb.apply_edits(bytes(stale), [], allow_checksum_repair=True)
    assert fixed.output_bytes == res.output_bytes


def test_fail_closed_validation_and_bounds():
    assert not cb.verify_image(b"\x00" * 1024).ok
    assert not cb.verify_image(b"\x00" * cb.FLASH_SIZE_256).ok

    raw = _make_synthetic("38770-MJE-D41")
    prof = next(p for p in cb.PROFILES if p.part_number == "38770-MJE-D41")
    rev = prof.revision

    # Boot corruption refused even with allow_checksum_repair
    bad_boot = bytearray(raw)
    bad_boot[0x100] ^= 0x01
    rep = cb.verify_image(bytes(bad_boot))
    assert not rep.ok and not rep.boot_ok and not rep.repairable
    with pytest.raises(cb.HondaKeihinCb650Error, match="bootloader"):
        cb.apply_edits(bytes(bad_boot), [], allow_checksum_repair=True)

    # Boot bypass byte non-zero (even with re-balanced boot sum) refused
    bad_bb = _make_synthetic("38770-MJE-D41", boot_bypass=0x01)
    assert not cb.verify_image(bad_bb).bypass_ok
    assert not cb.verify_image(bad_bb).repairable

    # App bypass bit 7 set refused
    bad_ab = _make_synthetic("38770-MJE-D41", app_bypass=0xD9)
    assert not cb.verify_image(bad_ab).bypass_ok
    assert not cb.verify_image(bad_ab).repairable

    # Tampered footer, post-SW gap, pre-SW zeros, MIKRTH, ECMID suffix, code word, ptr table, pad
    def _mut(off: int, val: int) -> bytes:
        b = bytearray(raw)
        b[off] = val
        return bytes(b)

    for off, val in [
        (rev.footer_offset, 0x00),
        (rev.sw_id_offset + 16, 0x00),
        (rev.sw_id_offset - 1, 0x01),
        (rev.mikrth_offset, ord("X")),
        (rev.ecm_id_offset + 6, ord("!")),
        (rev.code_words[3][0], 0xFF),
        (rev.ptr_tables[0].address, 0xFF),
        (rev.ign_thresh_offset, 9),
        (rev.ign_ceiling_offsets_addr, 0xFF),
        (rev.axes[0].address + rev.axes[0].count * 2, 0x01),
        (rev.maps[0].z_address + rev.maps[0].byte_size, 0x01),
    ]:
        r = cb.verify_image(_mut(off, val))
        assert not r.layout_ok and not r.repairable, f"expected failure at 0x{off:X}"

    # Bounds & overlaps
    bad_edits = [
        [{"kind": "scale", "map": "fuel_map_cyl1", "pct": 15.1}],
        [{"kind": "scale", "map": "ign_cyl1_bank_lo", "pct": 1.0}],
        [{"kind": "offset", "map": "fuel_map_cyl1", "delta_raw": 1}],
        [{"kind": "offset", "map": "ign_cyl1_bank_lo", "delta_raw": 49}],
        [{"kind": "cell", "map": "ign_ceiling_gear1", "row": 0, "col": 0, "raw": 1025}],
        [{"kind": "cell", "map": "fuel_map_cyl1", "row": 0, "col": 0, "raw": 2500}],
        [{"kind": "rev_limit", "map": "rev_limit_main", "resume_rpm": 12000, "cut_rpm": 12020}],
        [{"kind": "rev_limit", "map": "rev_limit_main", "resume_rpm": 13500, "cut_rpm": 13600}],
        [{"kind": "scalar", "map": "rev_limit_ign_offset", "raw": 50}],
        [{"kind": "scalar", "map": "rev_limit_ign_offset", "raw": 1600}],
        [{"kind": "unknown", "map": "fuel_map_cyl1"}],
        [
            {"kind": "scale", "map": "fuel_map_cyl1", "pct": 1.0},
            {"kind": "cell", "map": "fuel_map_cyl1", "row": 0, "col": 0, "raw": 2010},
        ],
    ]
    for eds in bad_edits:
        with pytest.raises(cb.HondaKeihinCb650Error):
            cb.apply_edits(raw, eds)


def test_api_cli_and_readiness_wiring(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.setenv("GUZZIONBOARD_DATA_DIR", str(tmp_path / "data"))
    raw = _make_synthetic("38770-MKN-T11")
    src = tmp_path / "38770-MKN-T11.bin"
    src.write_bytes(raw)
    src_sha = hashlib.sha256(raw).hexdigest()

    api = Api.__new__(Api)
    st, data = api.post_tools_honda_keihin_cb650({"action": "verify", "path": str(src)})
    assert st == 200 and data["verification"]["ok"]

    st, data = api.post_tools_honda_keihin_cb650({"action": "inspect", "path": str(src)})
    assert st == 200 and len(data["maps"]) == 30

    edits = [{"kind": "scale", "map": "fuel_tps_cyl1", "pct": 2.0}]
    st, prev = api.post_tools_honda_keihin_cb650({
        "action": "preview",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": src_sha,
    })
    assert st == 200 and prev["writes_file"] is False

    # Wrong confirm rejected
    st, err = api.post_tools_honda_keihin_cb650({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": src_sha,
        "expected_output_sha256": prev["output_sha256"],
        "confirm": "NO",
    })
    assert st == 400 and "confirmation" in err["error"]

    # Confirmed export writes 0600 bin + manifest
    st, built = api.post_tools_honda_keihin_cb650({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": src_sha,
        "expected_output_sha256": prev["output_sha256"],
        "confirm": cbt.CONFIRM_BUILD,
    })
    assert st == 200 and built["writes_file"] is True
    out_p = Path(built["output_path"])
    assert out_p.exists() and Path(built["manifest_path"]).exists()
    assert stat.S_IMODE(os.stat(out_p).st_mode) == 0o600
    assert hashlib.sha256(out_p.read_bytes()).hexdigest() == prev["output_sha256"]

    st, xdf_res = api.post_tools_honda_keihin_cb650({"action": "export-xdf", "path": str(src)})
    assert st == 200 and Path(xdf_res["xdf_path"]).exists()

    # Unknown action & extra field
    assert api.post_tools_honda_keihin_cb650({"action": "nope"})[0] == 400
    assert api.post_tools_honda_keihin_cb650({"action": "verify", "path": str(src), "x": 1})[0] == 400

    # CLI verify, inspect --text, build, export-xdf
    assert cli_main(["honda-keihin-cb650", "verify", str(src)]) == 0
    capsys.readouterr()
    assert cli_main(["honda-keihin-cb650", "inspect", str(src), "--text"]) == 0
    assert "38770-MKN-T11" in capsys.readouterr().out
    cli_out = tmp_path / "cli_out.bin"
    cli_man = tmp_path / "cli_out.json"
    assert cli_main([
        "honda-keihin-cb650", "build", str(src),
        "--edits", json.dumps(edits),
        "--out", str(cli_out), "--manifest", str(cli_man),
    ]) == 0
    assert cli_out.read_bytes() == out_p.read_bytes()
    assert json.loads(cli_man.read_text())["output_sha256"] == prev["output_sha256"]
    cli_xdf = tmp_path / "cli.xdf"
    assert cli_main(["honda-keihin-cb650", "export-xdf", str(src), "--out", str(cli_xdf)]) == 0
    assert len(XdfFile.from_string(cli_xdf.read_text()).tables) == 29

    # In-place overwrite refused
    assert cli_main([
        "honda-keihin-cb650", "build", str(src), "--edits", json.dumps(edits), "--out", str(src)
    ]) == 2
    capsys.readouterr()

    # tune_readiness wiring
    rep = tune_readiness.readiness_report()
    by_id = {e["id"]: e for e in rep["container_editors"]}
    assert "honda-keihin-cb650" in by_id
    assert by_id["honda-keihin-cb650"]["editable_map_ids"] == 7
