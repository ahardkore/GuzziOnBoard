"""Tests for Yamaha Denso RH850 (Aerox 155 BBP-H594A) offline module (synthetic)."""
from __future__ import annotations

import hashlib
import struct
from pathlib import Path

import pytest

from guzzionboard import ecu_image_checksums as eic
from guzzionboard import maps, resources, server, tune_readiness
from guzzionboard import yamaha_denso_rh850 as ydr
from guzzionboard import yamaha_denso_rh850_tune as ydrt
from guzzionboard.__main__ import main as cli_main


def _make_synthetic_aerox(ecu_id: str = "3X30Y051") -> bytes:
    prof = ydr.PROFILES[ecu_id]
    buf = bytearray(b"\xFF" * ydr.FLASH_SIZE)

    # PBL header markers
    banner = b"PBL_RH_TMC_010B_S Ver1.40r2\x00"
    buf[ydr.PBL_BANNER_OFFSET : ydr.PBL_BANNER_OFFSET + len(banner)] = banner
    buf[ydr.PBL_VENDOR_OFFSET : ydr.PBL_VENDOR_OFFSET + 4] = ydr.PBL_VENDOR_MAGIC
    # Non-trivial payload inside PBL
    struct.pack_into("<I", buf, 0x00000, 0x48080780)
    struct.pack_into("<I", buf, 0x00100, 0x12345678)

    # Balance PBL [0x00000, 0x10000) so sum32be == 0
    struct.pack_into(">I", buf, ydr.PBL_CHECKSUM_OFFSET, 0)
    pbl_other = ydr.sum32be(buf, ydr.PBL_START, ydr.PBL_END)
    struct.pack_into(">I", buf, ydr.PBL_CHECKSUM_OFFSET, (-pbl_other) & 0xFFFFFFFF)

    # App entry word (non-0xFFFFFFFF)
    struct.pack_into("<I", buf, 0x10000, 0x00000780)
    struct.pack_into("<I", buf, ydr.ENTRY_PTR_OFFSET, 0x10000)

    # Build string
    bstr = (prof.build_prefix + "191224-500I-00_20k\x00").encode("ascii")
    buf[ydr.BUILD_STR_OFFSET : ydr.BUILD_STR_OFFSET + len(bstr)] = bstr

    # Self-describing header @0xBF080
    buf[ydr.SW_ID_OFFSET : ydr.SW_ID_OFFSET + 8] = ecu_id.encode("ascii")
    struct.pack_into(f"<{ydr.HEADER_WORDS_COUNT}I", buf, ydr.HEADER_WORDS_OFFSET, *ydr.EXPECTED_HEADER_WORDS)
    buf[ydr.HEADER_TAG_OFFSET : ydr.HEADER_TAG_OFFSET + 2] = ydr.HEADER_TAG_EXPECTED

    # HW ID & variant bytes
    buf[ydr.VARIANT_BYTES_OFFSET : ydr.VARIANT_BYTES_OFFSET + 4] = b"\x12\x4a\x00\x01"
    hw = prof.hw_id.encode("ascii") + b"\x00"
    buf[ydr.HW_ID_OFFSET : ydr.HW_ID_OFFSET + len(hw)] = hw

    # PBL boot stamps
    struct.pack_into("<I", buf, ydr.BOOT_STAMP_0_OFFSET, ydr.BOOT_STAMP_0_VALUE)
    struct.pack_into("<I", buf, ydr.BOOT_STAMP_1_OFFSET, ydr.BOOT_STAMP_1_VALUE)
    struct.pack_into("<I", buf, ydr.BOOT_STAMP_2_OFFSET, ydr.BOOT_STAMP_2_VALUE)
    struct.pack_into("<I", buf, ydr.TAIL_FLAG_OFFSET, ydr.TAIL_FLAG_VALUE)

    # Populate all 10 named 3D maps at their real offsets and pack the
    # 0xA7800 master table (77 3D + 159 2D), p_dup mirror, and 0x082778 flags.
    p3d = [0] * ydr.MASTER_N3D_EXPECTED
    p2d = [0] * ydr.MASTER_N2D_EXPECTED
    flags = bytearray(ydr.MASTER_TOTAL_EXPECTED)
    flag_for = {(2, True): 0x00, (2, False): 0x10, (1, True): 0x01, (1, False): 0x11}

    for spec in ydr.MAP_SPECS.values():
        p3d[spec.table_index] = spec.header_offset
        flags[spec.table_index] = flag_for[(spec.elem_bytes, spec.signed)]
        struct.pack_into("<H", buf, spec.header_offset, spec.cols)
        for c in range(spec.cols):
            val = (1600 + c * 300) if "MAP" in spec.x_unit else (c * 30)
            struct.pack_into("<h", buf, spec.x_address + c * 2, val)
        struct.pack_into("<H", buf, spec.y_header_address, spec.rows)
        for r in range(spec.rows):
            struct.pack_into("<h", buf, spec.y_address + r * 2, 1000 + r * 300)
        for r in range(spec.rows):
            for c in range(spec.cols):
                off = spec.z_address + (r * spec.cols + c) * spec.elem_bytes
                if spec.elem_bytes == 1:
                    # Include a negative signed i8 cell (-2) on pressure_1[0,1]
                    v = -2 if (spec.name == "pressure_1" and r == 0 and c == 1) else 8
                    struct.pack_into("<b", buf, off, v)
                elif spec.signed:
                    if spec.name == "ignition_timing_2" and r == 0 and c == 0:
                        v = -30
                    elif spec.category == "fuel_corr":
                        v = 10000
                    else:
                        v = 150 + r
                    struct.pack_into("<h", buf, off, v)
                else:
                    struct.pack_into("<H", buf, off, 500 + r + c)

    # 67 compact stub 3D tables in unused [0xB0000, 0xB5F00)
    cur3 = 0xB0000
    for i in range(ydr.MASTER_N3D_EXPECTED):
        if p3d[i] != 0:
            continue
        p3d[i] = cur3
        flags[i] = 0x11  # u8
        # Give 3D[5] a negative signed i16le axis (matching real Aerox 3D[5])
        xs = (-100, 0, 100) if i == 5 else (0, 10, 20)
        ys = (1000, 2000, 3000)
        struct.pack_into("<H3hH3h", buf, cur3, 3, *xs, 3, *ys)
        buf[cur3 + 16 : cur3 + 25] = bytes(range(1, 10))
        cur3 = (cur3 + 25 + 3) & ~3

    # 159 compact stub 2D tables in unused [0xA7F8C, 0xA92B0), placing 2D[45]
    # (rev_limit_cut_pattern) at its real offset 0xA8640 (size 29 bytes).
    p2d[45] = 0xA8640
    flags[ydr.MASTER_N3D_EXPECTED + 45] = 0x11
    struct.pack_into("<H9h", buf, 0xA8640, 9, *range(9))
    buf[0xA8640 + 20 : 0xA8640 + 29] = bytes([0xFF, 0xFF, 0xFF, 0xFF, 0x7F, 0x11, 0x01, 0x01, 0x00])
    cur2 = ydr.MASTER_PDUP_END
    for i in range(ydr.MASTER_N2D_EXPECTED):
        if p2d[i] != 0:
            continue
        if cur2 < 0xA8660 and cur2 + 16 > 0xA8640:
            cur2 = 0xA8660
        p2d[i] = cur2
        flags[ydr.MASTER_N3D_EXPECTED + i] = 0x11
        struct.pack_into("<H3h", buf, cur2, 3, 0, 10, 20)
        buf[cur2 + 8 : cur2 + 11] = b"\x01\x02\x03"
        cur2 = (cur2 + 11 + 3) & ~3

    struct.pack_into(
        "<HHII",
        buf,
        ydr.MASTER_HDR_OFFSET,
        ydr.MASTER_N3D_EXPECTED,
        ydr.MASTER_N2D_EXPECTED,
        ydr.MASTER_SCALAR_OFFSET,
        ydr.MASTER_PDUP_OFFSET,
    )
    struct.pack_into(f"<{ydr.MASTER_N3D_EXPECTED}I", buf, ydr.MASTER_P3D_OFFSET, *p3d)
    struct.pack_into(f"<{ydr.MASTER_N2D_EXPECTED}I", buf, ydr.MASTER_P2D_OFFSET, *p2d)
    struct.pack_into(f"<{ydr.MASTER_TOTAL_EXPECTED}I", buf, ydr.MASTER_PDUP_OFFSET, *(p3d + p2d))
    buf[ydr.FLAG_TABLE_OFFSET : ydr.FLAG_TABLE_OFFSET + ydr.MASTER_TOTAL_EXPECTED] = flags

    # Populate verified scalar block entries (0xA7000..0xA77D8)
    struct.pack_into("<H", buf, 0xA70C4, 9000)   # rev_limit_mode0
    struct.pack_into("<H", buf, 0xA70C6, 9900)   # rev_limit_mode1
    struct.pack_into("<H", buf, 0xA70C8, 500)    # rev_limit_ramp_ticks
    struct.pack_into("<H", buf, 0xA70CA, 25)     # rev_limit_step_rpm
    struct.pack_into("<H", buf, 0xA70CC, 12000)  # overrev_latch_rpm
    struct.pack_into("<H", buf, 0xA7512, 9400)   # overrev_counter_reset_rpm
    buf[0xA77B4] = 1 if ecu_id == "3X30Y061" else 0  # abs_present_flag

    # Stamp app checksum word @0xBFBFC
    struct.pack_into(">I", buf, ydr.APP_CHECKSUM_OFFSET, 0)
    app_other = ydr.sum32be(buf, ydr.APP_START, ydr.APP_SUM_END)
    struct.pack_into(">I", buf, ydr.APP_CHECKSUM_OFFSET, (ydr.APP_TARGET - app_other) & 0xFFFFFFFF)
    return bytes(buf)


def test_verify_repair_and_registry_integration():
    for eid in ("3X30Y051", "3X30Y061"):
        raw = _make_synthetic_aerox(eid)
        rec = eic.verify_yamaha_denso_rh850(raw)
        assert rec is not None and rec["ok"] is True
        assert rec["ecu_id"] == eid
        assert rec["pbl_sum32be"] == 0
        assert rec["app_sum32be"] == ydr.APP_TARGET
        assert rec["full_sum32be"] == ydr.APP_TARGET
        # Strictly disjoint from yamaha_mt and every other verifier.
        all_hits = eic.verify_image(raw)
        assert list(all_hits.keys()) == ["yamaha_denso_rh850"]
        assert eic.verify_yamaha_mt(raw) is None
        assert eic.repair_yamaha_denso_rh850(raw) == raw

    raw = _make_synthetic_aerox("3X30Y051")
    mut = bytearray(raw)
    mut[0x8046D] ^= 0x01
    r_mut = eic.verify_yamaha_denso_rh850(mut)
    assert r_mut is not None and r_mut["ok"] is False and r_mut["app_ok"] is False
    assert r_mut["pbl_ok"] is True and r_mut["repairable"] is True
    fixed = eic.repair_yamaha_denso_rh850(mut)
    r_fix = eic.verify_yamaha_denso_rh850(fixed)
    assert r_fix is not None and r_fix["ok"] is True
    diffs = [i for i, (a, b) in enumerate(zip(mut, fixed)) if a != b]
    assert all(0xBFBFC <= i < 0xBFC00 for i in diffs) and diffs
    assert eic._checksum_spans("yamaha_denso_rh850", [r_mut]) == [(0xBFBFC, 4)]
    props = eic.proposals(raw, bytes(mut))
    assert any(p["family"] == "yamaha_denso_rh850" for p in props)


def test_fail_closed_gates():
    raw = _make_synthetic_aerox("3X30Y051")

    # Wrong sizes (incl. trimmed 768 KiB)
    assert eic.verify_yamaha_denso_rh850(raw[: ydr.ACTIVE_FLASH_SIZE]) is None
    assert "768 KiB" in (ydr.verify_image(raw[: ydr.ACTIVE_FLASH_SIZE]).blocked_reason or "")
    assert eic.verify_yamaha_denso_rh850(b"\xFF" * 32) is None

    # Non-blank tail
    bad_tail = bytearray(raw)
    bad_tail[0xFFFFF] = 0x02
    assert eic.verify_yamaha_denso_rh850(bad_tail) is None

    # Missing PBL banner / vendor magic / unknown SW ID
    for off in (ydr.PBL_BANNER_OFFSET, ydr.PBL_VENDOR_OFFSET, ydr.SW_ID_OFFSET):
        b = bytearray(raw)
        b[off] ^= 0x01
        assert eic.verify_yamaha_denso_rh850(b) is None

    # Corrupted PBL: detected (ok=False), repair REFUSED (never mask via 0xBFBFC)
    bad_pbl = bytearray(raw)
    bad_pbl[0x00100] ^= 0x01
    r = eic.verify_yamaha_denso_rh850(bad_pbl)
    assert r is not None and r["ok"] is False and r["pbl_ok"] is False and r["repairable"] is False
    with pytest.raises(ydr.YamahaDensoRh850Error, match="PBL"):
        eic.repair_yamaha_denso_rh850(bad_pbl)

    # Corrupted boot stamp, header word, entry pointer, HW ID -> repair refused
    for off in (ydr.BOOT_STAMP_0_OFFSET, ydr.BOOT_STAMP_1_OFFSET, ydr.BOOT_STAMP_2_OFFSET,
                ydr.TAIL_FLAG_OFFSET, ydr.HEADER_WORDS_OFFSET, ydr.ENTRY_PTR_OFFSET, ydr.HW_ID_OFFSET):
        b = bytearray(raw)
        b[off] ^= 0x01
        r = eic.verify_yamaha_denso_rh850(b)
        assert r is not None and r["ok"] is False and r["repairable"] is False
        with pytest.raises(ydr.YamahaDensoRh850Error):
            eic.repair_yamaha_denso_rh850(b)


def test_edit_bounds_signed_ignition_and_xdf_roundtrip(tmp_path: Path):
    raw = _make_synthetic_aerox("3X30Y051")
    info = ydr.inspect_image(raw, map_name="ignition_timing_2")
    assert info["verification"]["ok"] is True
    assert info["map_count"] == 10
    assert info["inline_3d_summary"]["total_headers"] == 10
    assert info["maps"]["ignition_timing_2"]["raw_grid"][0][0] == -30
    assert info["maps"]["ignition_timing_2"]["display_grid"][0][0] == -3.0
    assert "Offline only" in ydr.format_report(info)

    # Valid edits: signed cell, offset, scale
    res = ydr.apply_edits(raw, [
        {"kind": "cell", "map": "ignition_timing_2", "row": 0, "col": 0, "raw": -40},
        {"kind": "offset", "map": "ignition_timing_1", "delta_raw": -10},
        {"kind": "scale", "map": "fuel_iap_1", "pct": 5.0},
    ])
    assert ydr.verify_image(res.output_bytes).ok is True
    assert res.pbl_preserved and res.tail_preserved and res.checksum_updated
    after = ydr.inspect_image(res.output_bytes, map_name="ignition_timing_2")
    assert after["maps"]["ignition_timing_2"]["raw_grid"][0][0] == -40

    # Rejected edits: excessive delta, scale on ignition, offset on fuel, overlap, stale source
    with pytest.raises(ValueError, match="exceeds"):
        ydr.apply_edits(raw, [{"kind": "offset", "map": "ignition_timing_1", "delta_raw": 60}])
    with pytest.raises(ValueError, match="offset"):
        ydr.apply_edits(raw, [{"kind": "scale", "map": "ignition_timing_1", "pct": 5.0}])
    with pytest.raises(ValueError, match="ignition"):
        ydr.apply_edits(raw, [{"kind": "offset", "map": "fuel_iap_1", "delta_raw": 5}])
    with pytest.raises(ValueError, match="overlapping"):
        ydr.apply_edits(raw, [
            {"kind": "cell", "map": "fuel_iap_1", "row": 0, "col": 0, "raw": 505},
            {"kind": "scale", "map": "fuel_iap_1", "pct": 1.0},
        ])
    stale = bytearray(raw)
    stale[0x8046D] ^= 0x01
    with pytest.raises(ydr.YamahaDensoRh850Error, match="allow_checksum_repair"):
        ydr.apply_edits(stale, [])
    rep = ydr.apply_edits(stale, [], allow_checksum_repair=True)
    assert ydr.verify_image(rep.output_bytes).ok is True

    # XDF export (compact=8 tables + 2 constants, all_maps=10 tables + 2 constants) & signed round-trip
    xdf_compact = tmp_path / "compact.xdf"
    xdf_compact.write_text(ydr.export_xdf(raw, all_maps=False), encoding="utf-8")
    xf_c = maps.XdfFile.from_file(xdf_compact)
    assert len(xf_c.tables) == 8
    assert len(xf_c.constants) == 2

    xdf_all = tmp_path / "all.xdf"
    xdf_all.write_text(ydr.export_xdf(raw, all_maps=True), encoding="utf-8")
    xf = maps.XdfFile.from_file(xdf_all)
    assert len(xf.tables) == 10
    assert len(xf.constants) == 2
    rend = xf.render(raw)
    ign2 = next(t for t in rend["tables"] if t["title"] == "ignition_timing_2")
    assert ign2["values"][0][0] == -3.0
    p1 = next(t for t in rend["tables"] if t["title"] == "pressure_1")
    assert p1["values"][0][1] == -2
    consts = {c["title"]: c["value"] for c in rend["constants"]}
    assert consts["rev_limit_mode0"] == 9000
    assert consts["rev_limit_mode1"] == 9900


def test_master_table_flags_and_pdup_gate():
    raw = _make_synthetic_aerox("3X30Y051")
    mt = ydr.parse_master_table(raw)
    assert mt["ok"] is True
    assert mt["count_3d"] == 77 and mt["count_2d"] == 159 and mt["total_tables"] == 236
    assert mt["pdup_ok"] is True and mt["flag_table_ok"] is True
    assert mt["tables_3d"][5]["x_raw_range"] == [-100, 100]
    assert mt["tables_3d"][7]["name"] == "pressure_1" and mt["tables_3d"][7]["dtype"] == "i8"
    assert mt["tables_2d"][45]["name"] == "rev_limit_cut_pattern"
    assert mt["tables_2d"][45]["header_offset"] == "0xA8640"

    # p_dup mismatch (checked by firmware 0x3D4E6) fails closed
    bad_dup = bytearray(raw)
    bad_dup[ydr.MASTER_PDUP_OFFSET] ^= 0x04
    bad_dup_bytes = ydr.repair_checksum(bad_dup)
    rep = ydr.verify_image(bad_dup_bytes)
    assert rep.ok is False and rep.layout_ok is False and "p_dup" in (rep.blocked_reason or "")
    with pytest.raises(ydr.YamahaDensoRh850Error, match="p_dup"):
        ydr.apply_edits(bad_dup_bytes, [])

    # Unknown flag byte at 0x082778 fails closed
    bad_flag = bytearray(raw)
    bad_flag[ydr.FLAG_TABLE_OFFSET + 10] = 0x22
    bad_flag_bytes = ydr.repair_checksum(bad_flag)
    rep_f = ydr.verify_image(bad_flag_bytes)
    assert rep_f.ok is False and "flag" in (rep_f.blocked_reason or "")

    # Flag mismatch against named MapSpec (e.g. pressure_1 marked u8 0x11 instead of i8 0x01)
    wrong_flag = bytearray(raw)
    wrong_flag[ydr.FLAG_TABLE_OFFSET + 7] = 0x11
    wrong_flag_bytes = ydr.repair_checksum(wrong_flag)
    rep_w = ydr.verify_image(wrong_flag_bytes)
    assert rep_w.ok is False and "pressure_1" in (rep_w.blocked_reason or "")


def test_scalar_rev_limiter_and_signed_pressure():
    raw = _make_synthetic_aerox("3X30Y051")
    info = ydr.inspect_image(raw, map_name="pressure_1")
    assert info["maps"]["pressure_1"]["signed"] is True
    assert info["maps"]["pressure_1"]["dtype"] == "i8"
    assert info["maps"]["pressure_1"]["raw_grid"][0][1] == -2
    assert info["maps"]["fuel_correction_1"]["dtype"] == "i16le"
    assert info["scalar_count"] == 7
    assert info["scalars"]["rev_limit_mode0"]["raw"] == 9000
    assert info["scalars"]["rev_limit_mode1"]["raw"] == 9900
    assert info["scalars"]["abs_present_flag"]["raw"] == 0

    info_abs = ydr.inspect_image(_make_synthetic_aerox("3X30Y061"))
    assert info_abs["scalars"]["abs_present_flag"]["raw"] == 1

    # Valid rev-limiter edit (both raw and rpm forms) + signed negative i8 edit
    res = ydr.apply_edits(raw, [
        {"kind": "scalar", "name": "rev_limit_mode0", "raw": 9500},
        {"kind": "scalar", "name": "rev_limit_mode1", "rpm": 10500},
        {"kind": "cell", "map": "pressure_1", "row": 0, "col": 1, "raw": -5},
    ])
    assert ydr.verify_image(res.output_bytes).ok is True
    after = ydr.inspect_image(res.output_bytes, map_name="pressure_1")
    assert after["scalars"]["rev_limit_mode0"]["raw"] == 9500
    assert after["scalars"]["rev_limit_mode1"]["raw"] == 10500
    assert after["maps"]["pressure_1"]["raw_grid"][0][1] == -5

    # mode0 > mode1 rejected (prevents unsigned underflow in 0x31264 zxh(mode1 - mode0))
    with pytest.raises(ValueError, match="exceeds rev_limit_mode1"):
        ydr.apply_edits(raw, [
            {"kind": "scalar", "name": "rev_limit_mode0", "rpm": 10000},
        ])

    # Delta > +-1000 RPM rejected
    with pytest.raises(ValueError, match="exceeds"):
        ydr.apply_edits(raw, [
            {"kind": "scalar", "name": "rev_limit_mode1", "rpm": 11000},
        ])

    # Read-only scalar rejected
    with pytest.raises(ValueError, match="read-only"):
        ydr.apply_edits(raw, [
            {"kind": "scalar", "name": "rev_limit_step_rpm", "raw": 30},
        ])

    # Overlapping scalar edit rejected
    with pytest.raises(ValueError, match="overlapping"):
        ydr.apply_edits(raw, [
            {"kind": "scalar", "name": "rev_limit_mode1", "rpm": 10100},
            {"kind": "scalar", "name": "rev_limit_mode1", "rpm": 10200},
        ])

    # u16le lookup table edit > 32767 rejected (0x52B5C loads 16-bit via ld.h)
    hi_u16 = bytearray(raw)
    struct.pack_into("<H", hi_u16, ydr.MAP_SPECS["fuel_iap_1"].z_address, 32000)
    hi_u16_bytes = ydr.repair_checksum(hi_u16)
    with pytest.raises(ValueError, match="outside 0..32767"):
        ydr.apply_edits(hi_u16_bytes, [
            {"kind": "cell", "map": "fuel_iap_1", "row": 0, "col": 0, "raw": 33000},
        ])


def test_api_cli_and_readiness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    raw = _make_synthetic_aerox("3X30Y061")
    src = tmp_path / "aerox11.bin"
    src.write_bytes(raw)
    src_sha = hashlib.sha256(raw).hexdigest()

    app = server.Api.__new__(server.Api)
    edits = [{"kind": "cell", "map": "fuel_tps_1", "row": 1, "col": 2, "raw": 510}]
    st, prev = app.post_tools_yamaha_denso_rh850({"action": "preview", "path": str(src), "edits": edits})
    assert st == 200 and prev["writes_file"] is False and prev["flash_ready"] is False

    # Wrong confirmation rejected
    st, _bad = app.post_tools_yamaha_denso_rh850({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": src_sha,
        "expected_output_sha256": prev["output_sha256"],
        "confirm": "WRONG",
    })
    assert st == 400

    st, built = app.post_tools_yamaha_denso_rh850({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": src_sha,
        "expected_output_sha256": prev["output_sha256"],
        "confirm": ydrt.CONFIRM_BUILD,
    })
    assert st == 200 and built["writes_file"] is True
    assert Path(built["output_path"]).is_file() and Path(built["manifest_path"]).is_file()
    assert ydr.verify_image(Path(built["output_path"]).read_bytes()).ok is True

    # CLI verify & export-xdf
    out_xdf = tmp_path / "cli.xdf"
    assert cli_main(["yamaha-denso-rh850", "verify", str(src)]) == 0
    assert cli_main(["yamaha-denso-rh850", "export-xdf", str(src), "--out", str(out_xdf)]) == 0
    assert out_xdf.is_file()

    # In-place overwrite refused
    with pytest.raises(ValueError, match="in place"):
        ydrt.write_yamaha_denso_rh850_file(str(src), str(src), edits)

    # Readiness report exposes yamaha-denso-rh850 under container_editors
    editors = {e["id"]: e for e in tune_readiness.readiness_report()["container_editors"]}
    assert "yamaha-denso-rh850" in editors
    assert editors["yamaha-denso-rh850"]["flash_supported"] is False
    assert editors["yamaha-denso-rh850"]["hardware_tested"] is False
