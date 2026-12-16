"""Synthetic unit tests for the Honda Keihin VFR1200F SC63 (MGE) offline editor."""
from __future__ import annotations

import hashlib
import json
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from guzzionboard import ecu_image_checksums as cs
from guzzionboard import honda_keihin_mge as mge
from guzzionboard import honda_keihin_mge_tune as mget
from guzzionboard import maps, server


def _make_synthetic(ecu_id: str) -> bytearray:
    """Build a minimal synthetic 1 MiB MGE image passing every structural gate."""
    prof = mge.PROFILES[ecu_id]
    buf = bytearray(b"\xff" * mge.FLASH_SIZE)

    # Reset vectors
    struct.pack_into(">4I", buf, 0, mge.RESET_PC, mge.RESET_SP, prof.app_reset_pc, mge.RESET_SP)
    # Tail header, SW ID, suffix
    buf[mge.TAIL_HDR_OFFSET : mge.TAIL_HDR_OFFSET + len(mge.TAIL_HDR)] = mge.TAIL_HDR
    buf[mge.SW_ID_OFFSET : mge.SW_ID_OFFSET + 8] = prof.sw_id_raw
    buf[mge.TAIL_SUFFIX_OFFSET : mge.TAIL_SUFFIX_OFFSET + len(mge.TAIL_SUFFIX)] = mge.TAIL_SUFFIX
    # MIKRTH, bypass, magic, ECMID + suffix
    buf[prof.mikrth_offset : prof.mikrth_offset + 6] = mge.MIKRTH_MARKER
    buf[prof.bypass_offset] = 0x1D
    buf[prof.bypass_offset + 2 : prof.bypass_offset + 4] = mge.BYPASS_MAGIC
    buf[prof.ecm_id_offset : prof.ecm_id_offset + 5] = prof.ecm_id_raw
    buf[prof.ecm_id_offset + 5 : prof.ecm_id_offset + 10] = prof.ecm_id_suffix

    # Boot & app checksum loop literals
    struct.pack_into(">2I", buf, prof.boot_loop_pc + 0x110, 0, mge.BOOT_END)
    struct.pack_into(">I", buf, prof.boot_loop_pc + 0x138, 0xC301)
    struct.pack_into(">2I", buf, prof.app_loop_pc + 0x110, mge.BOOT_END, mge.FLASH_SIZE)
    struct.pack_into(">I", buf, prof.app_loop_pc + 0x148, 0xC300)

    # Reserve literal positions carefully so mov.l opcodes don't collide with literals
    all_xrefs = ((prof.app_bypass_pc, prof.bypass_offset),) + prof.xrefs
    xref_pcs = {pc for pc, _ in all_xrefs}
    for pc, tgt in all_xrefs:
        base = (pc + 4) & ~3
        placed = False
        for disp in range(1, 256):
            lit = base + disp * 4
            if lit in xref_pcs or (lit + 2) in xref_pcs:
                continue
            cur = struct.unpack_from(">I", buf, lit)[0]
            if cur in (tgt, 0xFFFFFFFF):
                struct.pack_into(">I", buf, lit, tgt)
                buf[pc] = 0xD0
                buf[pc + 1] = disp
                placed = True
                break
        assert placed, f"could not place mov.l @0x{pc:05X}"

    # Pointer tables
    for pt in prof.ptr_tables:
        struct.pack_into(f">{len(pt.expected)}I", buf, pt.address, *pt.expected)

    # Ignition bank thresholds
    buf[prof.ign_thresh_offset : prof.ign_thresh_offset + 3] = bytes(prof.ign_thresh_expected)

    # Axes (strictly increasing; map_25 has trailing zero pad)
    for ax in prof.axes:
        if ax.elem_bytes == 1:
            for i in range(ax.count):
                buf[ax.address + i] = i * 10
            if ax.name == "map_25":
                buf[ax.address + ax.count] = 0
        else:
            step = 20 if ax.name.endswith("_29") else 25
            for i in range(ax.count):
                struct.pack_into(">H", buf, ax.address + i * 2, 100 + i * step)

    # Populate calibration tables with realistic stock-like values
    for spec in prof.maps:
        if spec.category in ("fuel_map", "fuel_tps"):
            for i in range(spec.cells):
                struct.pack_into(">H", buf, spec.z_address + i * 2, 2000 + (i % 50))
        elif spec.category in ("ign", "ign_fallback", "ign_ceil"):
            for i in range(spec.cells):
                buf[spec.z_address + i] = 80
        elif spec.category == "tbw":
            for i in range(spec.cells):
                struct.pack_into(">H", buf, spec.z_address + i * 2, 4000)
        elif spec.category == "etv_rpm_limit":
            for r in range(18):
                struct.pack_into(">HH", buf, spec.z_address + r * 4, 10500 - r * 500, 10000)
            struct.pack_into(">H", buf, spec.z_address + mge.ETV_LIM_DATA_BYTES, 0)
        elif spec.category == "rev_limit_pair":
            res, cut = (9400, 9500) if ecu_id.endswith("701") else (10600, 10700)
            struct.pack_into(">HH", buf, spec.z_address, res, cut)
        elif spec.category == "rev_limit_scalar":
            val = 9500 if ecu_id.endswith("701") else 10700
            struct.pack_into(">H", buf, spec.z_address, val)
        elif spec.category == "rev_limit_offset":
            struct.pack_into(">H", buf, spec.z_address, 2000)
        elif spec.category == "speed_limit_scalar":
            val = 23424 if ecu_id.endswith("701") else 32384
            struct.pack_into(">H", buf, spec.z_address, val)
        elif spec.category == "speed_limit_pair":
            dis, en = (22784, 22912) if ecu_id.endswith("701") else (31680, 31744)
            struct.pack_into(">HH", buf, spec.z_address, dis, en)

    # Balance independent bootloader checksum at boot_pad_offset
    buf[prof.boot_pad_offset] = 0
    buf[prof.boot_pad_offset] = (-sum(buf[: mge.BOOT_END])) & 0xFF
    # Balance app checksum at 0x7FFF8
    buf[mge.CHECKSUM_OFFSET] = 0
    buf[mge.CHECKSUM_OFFSET] = (-sum(buf[mge.BOOT_END :])) & 0xFF
    assert sum(buf[: mge.BOOT_END]) & 0xFF == 0
    assert sum(buf[mge.BOOT_END :]) & 0xFF == 0
    return buf


def test_profile_spans_disjoint_and_in_bounds():
    assert set(mge.PROFILES) == {"38770-MGE-701", "38770-MGE-773", "38770-MGE-D41"}
    for prof in mge.PROFILES.values():
        assert len(prof.maps) == 51
        assert len(prof.map_by_name) == 51
        spans = sorted((s.z_address, s.z_address + s.byte_size, s.name) for s in prof.maps)
        for (_, e1, n1), (s2, _, n2) in zip(spans, spans[1:]):
            assert e1 <= s2, f"{prof.ecu_id}: {n1} overlaps {n2}"
        protected = [
            (prof.bypass_offset, prof.bypass_offset + 1),
            (prof.ecm_id_offset, prof.ecm_id_offset + 10),
            (prof.ign_thresh_offset, prof.ign_thresh_offset + 3),
            (mge.CHECKSUM_OFFSET, mge.CHECKSUM_OFFSET + 1),
        ] + [
            (prof.etv_lim_base + i * mge.ETV_LIM_STRIDE + mge.ETV_LIM_DATA_BYTES,
             prof.etv_lim_base + i * mge.ETV_LIM_STRIDE + mge.ETV_LIM_STRIDE)
            for i in range(8)
        ]
        for s1, e1, name in spans:
            assert mge.BOOT_END <= s1 < e1 <= mge.CHECKSUM_OFFSET, name
            for ps, pe in protected:
                assert e1 <= ps or pe <= s1, f"{name} overlaps 0x{ps:05X}"


@pytest.mark.parametrize("ecu_id", sorted(mge.PROFILES))
def test_verify_inspect_and_xdf_roundtrip(ecu_id: str):
    raw = bytes(_make_synthetic(ecu_id))
    rep = mge.verify_image(raw)
    assert rep.ok and rep.layout_ok and rep.checksum_ok and rep.boot_ok and rep.app_ok
    assert rep.bypass_ok and rep.repairable and rep.editable
    assert rep.ecu_id == ecu_id
    assert rep.checksum_layout == mge.CHECKSUM_LAYOUT

    hk = cs.verify_honda_keihin(raw)
    assert hk and hk["ok"] and hk["checksum_layout"] == mge.CHECKSUM_LAYOUT

    info = mge.inspect_image(raw, "/tmp/syn.bin", map_name="fuel_map_cyl1")
    assert len(info["maps"]) == 51
    assert info["selected_map"] == "fuel_map_cyl1"
    fm = next(m for m in info["maps"] if m["name"] == "fuel_map_cyl1")
    assert fm["x_axis"] == "map_25" and fm["y_axis"] == "rpm_38"
    assert len(fm["grid"]) == 38 and len(fm["grid"][0]) == 25
    assert "Honda Keihin MGE:" in mge.format_report(info)

    xml_text = mge.export_xdf(raw)
    xdf = maps.XdfFile.from_string(xml_text)
    assert len(xdf.tables) >= 47
    root = ET.fromstring(xml_text)
    assert len(root.findall("XDFCONSTANT")) == 4
    assert len(root.findall("XDFTABLE")) == 47
    # Confirm u8 map_25 X-axis on fuel_map_cyl1 and u16be tps_25 on ign_bank1_cyl1
    fm_x = root.find("XDFTABLE[title='fuel_map_cyl1']/XDFAXIS[@id='x']/EMBEDDEDDATA")
    ig_x = root.find("XDFTABLE[title='ign_bank1_cyl1']/XDFAXIS[@id='x']/EMBEDDEDDATA")
    assert fm_x is not None and fm_x.attrib["mmedelementsizebits"] == "8"
    assert ig_x is not None and ig_x.attrib["mmedelementsizebits"] == "16"


def test_refusals_and_guards():
    raw = _make_synthetic("38770-MGE-773")
    prof = mge.PROFILES["38770-MGE-773"]

    assert not mge.verify_image(raw[:-1]).ok

    # Non-FF upper half
    bad_hi = bytearray(raw)
    bad_hi[0x90000] = 0x00
    assert not mge.verify_image(bad_hi).layout_ok

    # Bootloader corruption -> not repairable
    bad_boot = bytearray(raw)
    bad_boot[0x2000] ^= 0x01
    r = mge.verify_image(bad_boot)
    assert r.layout_ok and not r.boot_ok and not r.repairable
    with pytest.raises(mge.HondaKeihinMgeError, match="bootloader"):
        mge.apply_edits(bad_boot, [], allow_checksum_repair=True)

    # Bypass bit 7 set -> refused
    bad_byp = bytearray(raw)
    bad_byp[prof.bypass_offset] |= 0x80
    r = mge.verify_image(bad_byp)
    assert not r.bypass_ok and not r.repairable

    # ECMID altered -> layout_ok False
    bad_ecm = bytearray(raw)
    bad_ecm[prof.ecm_id_offset] ^= 0xFF
    assert not mge.verify_image(bad_ecm).layout_ok

    # Missing 0x0000 sentinel on etv_rpm_limit -> layout_ok False
    bad_term = bytearray(raw)
    struct.pack_into(">H", bad_term, prof.etv_lim_base + mge.ETV_LIM_DATA_BYTES, 1)
    assert not mge.verify_image(bad_term).layout_ok

    # Stale app checksum -> refused unless allow_checksum_repair=True
    stale = bytearray(raw)
    stale[mge.CHECKSUM_OFFSET] ^= 0x01
    r = mge.verify_image(stale)
    assert r.layout_ok and r.boot_ok and not r.app_ok and r.repairable
    with pytest.raises(mge.HondaKeihinMgeError, match="allow_checksum_repair"):
        mge.apply_edits(stale, [])
    fixed = mge.apply_edits(stale, [], allow_checksum_repair=True)
    assert fixed.output_bytes == bytes(raw)


def test_edits_bounds_and_workflow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("GUZZIONBOARD_DATA_DIR", str(tmp_path / "data"))
    raw = bytes(_make_synthetic("38770-MGE-701"))
    src_sha = hashlib.sha256(raw).hexdigest()

    edits = [
        {"kind": "scale", "map": "fuel_map_cyl1", "pct": 5.0},
        {"kind": "offset", "map": "ign_ceil_g1", "delta_raw": 4},
        {"kind": "cell", "map": "tbw_g1", "row": 0, "col": 0, "raw": 4200},
        {"kind": "cell", "map": "etv_rpm_limit_g1", "row": 0, "col": 0, "raw": 10600},
        {"kind": "cell", "map": "etv_rpm_limit_g1", "row": 0, "col": 1, "raw": 10500},
        {"kind": "rev_limit", "map": "rev_limit_fuel", "resume_rpm": 10600, "cut_rpm": 10700},
        {"kind": "scalar", "map": "rev_limit_guard_1", "raw": 10700},
        {"kind": "scalar", "map": "rev_limit_ign_offset", "raw": 1800},
        {"kind": "scalar", "map": "speed_limit_target", "raw": 32384},
        {"kind": "speed_limit", "map": "speed_limit_enable", "disable_raw": 31680, "enable_raw": 31744},
    ]
    res = mge.apply_edits(raw, edits, expected_source_sha256=src_sha)
    assert res.changed_cells > 0 and not res.byte_identical_to_source
    assert mge.verify_image(res.output_bytes).ok
    assert res.output_bytes[: mge.BOOT_END] == raw[: mge.BOOT_END]
    assert res.output_bytes[mge.ACTIVE_END :] == raw[mge.ACTIVE_END :]

    # Non-descending ETV RPM rejected
    with pytest.raises(mge.HondaKeihinMgeError, match="descending"):
        mge.apply_edits(raw, [{"kind": "cell", "map": "etv_rpm_limit_g1", "row": 0, "col": 0, "raw": 9900}])
    # Speed hysteresis < 64 rejected
    with pytest.raises(mge.HondaKeihinMgeError, match=">= 64"):
        mge.apply_edits(raw, [{"kind": "speed_limit", "map": "speed_limit_enable", "disable_raw": 22900, "enable_raw": 22912}])
    # Overlapping cell rejected
    with pytest.raises(mge.HondaKeihinMgeError, match="overlapping"):
        mge.apply_edits(raw, [
            {"kind": "cell", "map": "tbw_g1", "row": 0, "col": 0, "raw": 4100},
            {"kind": "cell", "map": "tbw_g1", "row": 0, "col": 0, "raw": 4150},
        ])
    # Excess ignition offset rejected
    with pytest.raises(mge.HondaKeihinMgeError, match="ignition|delta_raw"):
        mge.apply_edits(raw, [{"kind": "offset", "map": "ign_neutral", "delta_raw": 13}])

    # HTTP handler end-to-end (preview -> build -> export-xdf)
    src = tmp_path / "mge701.bin"
    src.write_bytes(raw)
    api = server.Api.__new__(server.Api)
    code, body = api.post_tools_honda_keihin_mge({"action": "verify", "path": str(src)})
    assert code == 200 and body["verification"]["ok"]
    code, prev = api.post_tools_honda_keihin_mge({
        "action": "preview", "path": str(src), "edits": edits,
    })
    assert code == 200 and prev["writes_file"] is False
    code, _ = api.post_tools_honda_keihin_mge({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": src_sha,
        "expected_output_sha256": prev["output_sha256"],
        "confirm": "WRONG",
    })
    assert code == 400
    code, built = api.post_tools_honda_keihin_mge({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": src_sha,
        "expected_output_sha256": prev["output_sha256"],
        "confirm": mget.CONFIRM_BUILD,
    })
    assert code == 200 and built["writes_file"] is True
    assert Path(built["output_path"]).read_bytes() == res.output_bytes
    assert json.loads(Path(built["manifest_path"]).read_text())["output_sha256"] == prev["output_sha256"]
    code, xdf_res = api.post_tools_honda_keihin_mge({"action": "export-xdf", "path": str(src)})
    assert code == 200 and Path(xdf_res["xdf_path"]).is_file()
