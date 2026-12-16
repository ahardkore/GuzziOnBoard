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

    # Populate all 10 candidate inline 3D maps
    for spec in ydr.MAP_SPECS.values():
        struct.pack_into("<H", buf, spec.header_offset, spec.cols)
        for c in range(spec.cols):
            val = (1600 + c * 300) if "MAP" in spec.x_unit else (c * 30)
            struct.pack_into("<H", buf, spec.x_address + c * 2, val)
        struct.pack_into("<H", buf, spec.y_header_address, spec.rows)
        for r in range(spec.rows):
            struct.pack_into("<H", buf, spec.y_address + r * 2, 1000 + r * 300)
        for r in range(spec.rows):
            for c in range(spec.cols):
                off = spec.z_address + (r * spec.cols + c) * spec.elem_bytes
                if spec.elem_bytes == 1:
                    buf[off] = 8
                elif spec.signed:
                    # Include a negative cell (-30 = -3.0 deg) on ignition_timing_2
                    v = -30 if (spec.name == "ignition_timing_2" and r == 0 and c == 0) else 150 + r
                    struct.pack_into("<h", buf, off, v)
                else:
                    struct.pack_into("<H", buf, off, 10000 if spec.category == "fuel_corr" else 500 + r + c)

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

    # XDF export (compact=8, all_maps=10) & signed round-trip
    xdf_compact = tmp_path / "compact.xdf"
    xdf_compact.write_text(ydr.export_xdf(raw, all_maps=False), encoding="utf-8")
    assert len(maps.XdfFile.from_file(xdf_compact).tables) == 8

    xdf_all = tmp_path / "all.xdf"
    xdf_all.write_text(ydr.export_xdf(raw, all_maps=True), encoding="utf-8")
    xf = maps.XdfFile.from_file(xdf_all)
    assert len(xf.tables) == 10
    rend = xf.render(raw)
    ign2 = next(t for t in rend["tables"] if t["title"] == "ignition_timing_2")
    assert ign2["values"][0][0] == -3.0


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
