"""Offline tests for Delphi MT05.2 (256 KiB XC164CS) checksums, editing and XDF export."""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

import pytest

from guzzionboard import delphi_mt05 as mt05
from guzzionboard import delphi_mt05_tune as dmt
from guzzionboard import ecu_image_checksums as cs
from guzzionboard import maps, resources, server, tune_readiness
from guzzionboard.__main__ import main as cli_main


def _make_synthetic_mt05_2(
    *,
    sw_id: bytes = b"ht007r1504\x00\x00\x00\x00",
    cal_id: bytes = b"D000101 ",
    hw_id: bytes = b"28097344",
    app_magic: int = 0x0000,
    with_tables: bool = True,
) -> bytes:
    """Build a synthetic 256 KiB XC164CS Delphi MT05.2 image containing no vendor data."""
    buf = bytearray(mt05.FLASH_SIZE)
    # 128-slot JMPS (0xFA) vector table; slot 0 resets to 0xC0:0x0A78, plus one ISR.
    for off in range(0, mt05.VECTOR_TABLE_SIZE, mt05.VECTOR_SLOT_SIZE):
        buf[off] = mt05.C166_JMPS_OPCODE
    struct.pack_into("<BBH", buf, 0x000, 0xFA, 0xC0, 0x0A78)
    struct.pack_into("<BBH", buf, 0x010, 0xFA, 0xC0, 0x0F0C)
    # Non-zero boot payload and unchecked regions.
    buf[0x0300:0x0308] = b"\x11\x22\x33\x44\x55\x66\x77\x88"
    buf[0x02100:0x02104] = b"\xDE\xAD\xBE\xEF"
    buf[0x04600:0x04610] = bytes(range(1, 17))
    # Calibration ID.
    buf[mt05.CAL_ID_OFFSET : mt05.CAL_ID_OFFSET + mt05.CAL_ID_LEN] = cal_id.ljust(8, b" ")[:8]
    # Application entry trampoline at 0x10000 -> 0xC1:0x1AA0.
    struct.pack_into("<BBH", buf, mt05.APP_ENTRY_OFFSET, 0xFA, 0xC1, 0x1AA0)
    buf[0x12000:0x12006] = b"\xAA\x55\x01\x02\x03\x04"

    if with_tables:
        prof = mt05.VERIFIED_PROFILES[("ht007r1504", "D000101", "28097344")]
        for idx, spec in enumerate(prof.tables):
            hdr = spec.expected_header
            buf[spec.header_offset : spec.header_offset + len(hdr)] = hdr
            for r in range(spec.rows):
                for c in range(spec.cols):
                    off = spec.data_offset + (r * spec.cols + c) * spec.elem_bytes
                    val = (idx * 7 + r * 11 + c * 3 + 10) & spec.raw_max
                    if spec.elem_bytes == 1:
                        buf[off] = val
                    else:
                        struct.pack_into("<H", buf, off, val + 200)
        for ref in prof.axis_refs:
            struct.pack_into("<3H", buf, ref.offset, ref.expected_count, 100, 1000)

    # Footer metadata & magic.
    buf[mt05.FOOTER_HDR_OFFSET : mt05.FOOTER_HDR_OFFSET + mt05.FOOTER_HDR_LEN] = (
        b"\x0F\x00\x04\x00\x04\x0F"
    )
    buf[mt05.SW_ID_OFFSET : mt05.SW_ID_OFFSET + mt05.SW_ID_LEN] = sw_id.ljust(14, b"\x00")[:14]
    buf[mt05.HW_ID_OFFSET : mt05.HW_ID_OFFSET + mt05.HW_ID_LEN] = hw_id.ljust(8, b"\x00")[:8]
    struct.pack_into("<H", buf, mt05.APP_MAGIC_OFFSET, app_magic)

    # Compute all three BE16-word-sum checksums and store as LE16.
    struct.pack_into("<H", buf, mt05.BOOT_CSUM_OFFSET, mt05.checksum16_be(buf, mt05.BOOT_START, mt05.BOOT_END))
    struct.pack_into("<H", buf, mt05.CAL_CSUM_OFFSET, mt05.checksum16_be(buf, mt05.CAL_START, mt05.CAL_END))
    struct.pack_into("<H", buf, mt05.APP_CSUM_OFFSET, mt05.checksum16_be(buf, mt05.APP_START, mt05.APP_END))
    return bytes(buf)


def test_checksum16_be_and_le16_storage():
    # Words 0x0102 + 0xFFFE = 0x10100 -> 0x0100 (BE16 words summed, LE16 stored as 00 01).
    sample = b"\x01\x02\xFF\xFE"
    assert mt05.checksum16_be(sample, 0, 4) == 0x0100
    with pytest.raises(ValueError):
        mt05.checksum16_be(sample, 0, 3)

    img = _make_synthetic_mt05_2()
    rep = mt05.verify_image(img)
    assert rep.candidate is True
    assert rep.ok is True
    assert rep.checksums_ok is True
    assert rep.layout_ok is True
    assert rep.headers_ok is True
    assert rep.editable is True
    assert rep.blocked_reason is None
    assert rep.boot is not None and rep.boot.ok
    assert rep.calibration is not None and rep.calibration.ok
    assert rep.application is not None and rep.application.ok
    assert rep.metadata is not None
    assert rep.metadata["sw_id"] == "ht007r1504"
    assert rep.metadata["cal_id"] == "D000101"
    assert rep.metadata["hw_id"] == "28097344"
    assert rep.metadata["active_vectors"] == 2
    assert rep.metadata["magic_bypass"] is False


def test_app_checksum_excludes_0x3fffc_magic_fixing_upstream_bug():
    """Verify 0x3FFFC is excluded from app sum (0x34FFC bytes, not ecu_tool's 0x34FFE)."""
    img_zero = _make_synthetic_mt05_2(app_magic=0x0000)
    img_nonzero = bytearray(img_zero)
    struct.pack_into("<H", img_nonzero, mt05.APP_MAGIC_OFFSET, 0x1234)
    # Without touching 0x3FFFE, app checksum must still verify identically!
    rep = mt05.verify_image(bytes(img_nonzero))
    assert rep.ok is True
    assert rep.application is not None and rep.application.ok is True
    assert rep.metadata is not None and rep.metadata["app_magic_hex"] == "0x1234"
    # By contrast, modifying the last included app word (0x3FFFA) MUST break it.
    img_last = bytearray(img_zero)
    img_last[0x3FFFA] ^= 0x01
    rep_last = mt05.verify_image(bytes(img_last))
    assert rep_last.ok is False
    assert rep_last.application is not None and rep_last.application.ok is False


def test_bypass_magic_0xaa00_is_reported_and_refused():
    img = _make_synthetic_mt05_2(app_magic=mt05.APP_MAGIC_BYPASS)
    rep = mt05.verify_image(img)
    assert rep.candidate is True
    assert rep.checksums_ok is True
    assert rep.magic_bypass is True
    assert rep.ok is False
    assert rep.editable is False
    assert rep.blocked_reason is not None and "0xAA00" in rep.blocked_reason
    with pytest.raises(ValueError, match="0xAA00"):
        mt05.repair_checksums(img)
    assert mt05.repair_checksum_safe(img) == img
    with pytest.raises(ValueError, match="0xAA00"):
        mt05.apply_edits(img, [{"kind": "cell", "map": "ve_load_map", "row": 0, "col": 0, "raw": 5}])


def test_non_candidate_images_and_collisions_refused():
    # 128 KiB MT05 explicitly rejected.
    rep_128 = mt05.verify_image(bytes(0x20000))
    assert rep_128.candidate is False
    assert rep_128.blocked_reason is not None and "128 KiB" in rep_128.blocked_reason
    assert mt05.checksum_records(bytes(0x20000)) == []

    # Blank 256 KiB, 0xFF 256 KiB, Honda-tagged 256 KiB, M3C-style 256 KiB.
    assert mt05.is_candidate(bytes(0x40000)) is False
    assert mt05.is_candidate(bytes([0xFF]) * 0x40000) is False
    honda = bytearray(0x40000)
    honda[0x100:0x10D] = b"38770-MEL-A21"
    assert mt05.is_candidate(honda) is False

    # Missing a single JMPS slot or bad app trampoline fails.
    good = bytearray(_make_synthetic_mt05_2())
    bad_vec = bytearray(good)
    bad_vec[0x1FC] = 0x00
    assert mt05.is_candidate(bad_vec) is False
    bad_app = bytearray(good)
    bad_app[0x10000] = 0x00
    assert mt05.is_candidate(bad_app) is False
    bad_odd = bytearray(good)
    bad_odd[2] = 0x79
    assert mt05.is_candidate(bad_odd) is False

    # Bundled Triumph 20207Map.hex is NOT claimed.
    hex_path = Path("guzzionboard/xdfs/triumph/20207Map.hex")
    if hex_path.exists():
        assert mt05.is_candidate(hex_path.read_bytes()) is False


def test_adaptation_log_and_boot_ext_are_unchecked():
    img = bytearray(_make_synthetic_mt05_2())
    img[0x04700] ^= 0xFF
    img[0x02500] ^= 0x5A
    rep = mt05.verify_image(bytes(img))
    assert rep.ok is True


def test_unmapped_firmware_is_checksum_only():
    img = _make_synthetic_mt05_2(sw_id=b"other001\x00\x00\x00\x00\x00\x00", cal_id=b"X999999 ", with_tables=False)
    rep = mt05.verify_image(img)
    assert rep.candidate is True
    assert rep.ok is True
    assert rep.profile is None
    assert rep.editable is False
    assert rep.blocked_reason is not None and "unmapped" in rep.blocked_reason

    info = mt05.inspect_image(img, "/tmp/other.bin")
    assert info["maps"] == []
    with pytest.raises(ValueError, match="cannot read map"):
        mt05.inspect_image(img, "/tmp/other.bin", map_name="ve_load_map")
    with pytest.raises(ValueError, match="unmapped"):
        mt05.export_xdf(img)
    with pytest.raises(ValueError, match="unmapped"):
        mt05.apply_edits(img, [{"kind": "cell", "map": "ve_load_map", "row": 0, "col": 0, "raw": 1}])

    # Calibration-only checksum repair STILL works on unmapped MT05.2 images!
    dirty = bytearray(img)
    dirty[0x06000] ^= 0x01
    assert mt05.verify_image(dirty).ok is False
    repaired = mt05.repair_checksums(dirty)
    assert mt05.verify_image(repaired).ok is True


def test_repair_refuses_corrupt_boot_or_app():
    img = _make_synthetic_mt05_2()
    bad_boot = bytearray(img)
    bad_boot[0x0400] ^= 0x01
    with pytest.raises(ValueError, match="boot checksum mismatch"):
        mt05.repair_checksums(bad_boot)
    assert mt05.repair_checksum_safe(bad_boot) == bytes(bad_boot)

    bad_app = bytearray(img)
    bad_app[0x20000] ^= 0x01
    with pytest.raises(ValueError, match="application checksum mismatch"):
        mt05.repair_checksums(bad_app)
    assert mt05.repair_checksum_safe(bad_app) == bytes(bad_app)


def test_table_header_mismatch_blocks_editing_and_xdf():
    img = bytearray(_make_synthetic_mt05_2())
    img[0x0794A] = 8  # corrupt ve_load_map cols header
    struct.pack_into("<H", img, mt05.CAL_CSUM_OFFSET, mt05.checksum16_be(img, mt05.CAL_START, mt05.CAL_END))
    rep = mt05.verify_image(bytes(img))
    assert rep.ok is True
    assert rep.headers_ok is False
    assert rep.editable is False
    with pytest.raises(ValueError, match="header mismatch"):
        mt05.apply_edits(bytes(img), [{"kind": "cell", "map": "ve_load_map", "row": 0, "col": 0, "raw": 1}])
    with pytest.raises(ValueError, match="header mismatch"):
        mt05.export_xdf(bytes(img))


def test_apply_edits_cell_scale_offset_and_guards():
    img = _make_synthetic_mt05_2()
    orig_adapt = img[mt05.ADAPT_START : mt05.ADAPT_END]
    orig_boot = img[mt05.BOOT_START : mt05.BOOT_EXT_END]
    orig_app = img[mt05.APP_START :]

    res = mt05.apply_edits(
        img,
        [
            {"kind": "cell", "map": "ve_load_map", "row": 0, "col": 0, "raw": 99},
            {"kind": "cell", "map": "calc_limit_shared", "row": 0, "col": 2, "raw": 1234},
            {"kind": "scale", "map": "calc_limit2_a", "percent": 10},
            {"kind": "offset", "map": "calc_limit3_b", "delta_raw": -5},
        ],
        expected_source_sha256=hashlib.sha256(img).hexdigest(),
    )
    assert res.changed_cells > 0
    assert res.cal_checksum_updated is True
    out = res.output_bytes
    assert out[0x0794D] == 99
    assert struct.unpack_from("<H", out, 0x07914 + 4)[0] == 1234
    assert out[mt05.ADAPT_START : mt05.ADAPT_END] == orig_adapt
    assert out[mt05.BOOT_START : mt05.BOOT_EXT_END] == orig_boot
    assert out[mt05.APP_START :] == orig_app
    # All 10 table headers strictly unchanged.
    prof = mt05.VERIFIED_PROFILES[("ht007r1504", "D000101", "28097344")]
    for spec in prof.tables:
        assert out[spec.header_offset : spec.data_offset] == spec.expected_header
    assert mt05.verify_image(out).ok is True

    # Overlapping edit rejected.
    with pytest.raises(ValueError, match="overlapping edit"):
        mt05.apply_edits(
            img,
            [
                {"kind": "cell", "map": "ve_load_map", "row": 1, "col": 1, "raw": 10},
                {"kind": "cell", "map": "ve_load_map", "row": 1, "col": 1, "raw": 11},
            ],
        )
    # Bounds & bool rejection.
    with pytest.raises(ValueError, match="exceeds"):
        mt05.apply_edits(img, [{"kind": "scale", "map": "ve_load_map", "percent": 30}])
    with pytest.raises(ValueError, match="integer"):
        mt05.apply_edits(img, [{"kind": "cell", "map": "ve_load_map", "row": True, "col": 0, "raw": 1}])
    with pytest.raises(ValueError, match="outside"):
        mt05.apply_edits(img, [{"kind": "cell", "map": "ve_load_map", "row": 0, "col": 0, "raw": 256}])

    # Stale cal checksum refused unless allow_checksum_repair=True.
    stale = bytearray(img)
    stale[mt05.CAL_CSUM_OFFSET] ^= 0xFF
    with pytest.raises(ValueError, match="allow_checksum_repair"):
        mt05.apply_edits(bytes(stale), [])
    repaired_res = mt05.apply_edits(bytes(stale), [], allow_checksum_repair=True)
    assert mt05.verify_image(repaired_res.output_bytes).ok is True


def test_ecu_image_checksums_registry_and_proposals():
    assert "delphi_mt05_2" in cs.VERIFIERS
    assert "delphi_mt05_2" in cs.REPAIRERS
    assert "delphi_mt05_2" in cs.ALGORITHM_METADATA

    img = _make_synthetic_mt05_2()
    found = cs.verify_image(img)
    assert "delphi_mt05_2" in found
    recs = found["delphi_mt05_2"]
    assert len(recs) == 3
    assert all(r["ok"] for r in recs)

    cand = bytearray(img)
    cand[0x0794D] = (cand[0x0794D] + 5) & 0xFF
    props = cs.proposals(img, bytes(cand))
    fams = [p["family"] for p in props]
    assert fams == ["delphi_mt05_2"]
    assert [bc["offset"] for bc in props[0]["byte_changes"]] == ["0xAFFE"]

    # inspect_and_propose works standalone on delphi_mt05_2.
    insp = cs.inspect_and_propose(bytes(cand), algorithm="delphi_mt05_2")
    assert len(insp) == 1
    assert insp[0]["ok"] is False
    assert insp[0]["repaired_ok"] is True

    # Editing app code does NOT produce a repair proposal (code is never re-signed).
    bad_app = bytearray(img)
    bad_app[0x15000] ^= 0x01
    assert [p["family"] for p in cs.proposals(img, bytes(bad_app))] == []


def test_xdf_export_round_trips_through_maps():
    img = _make_synthetic_mt05_2()
    xml = mt05.export_xdf(img)
    xdf = maps.XdfFile.from_string(xml)
    assert len(xdf.tables) == 10
    assert {t.title for t in xdf.tables} == {
        t.name for t in mt05.VERIFIED_PROFILES[("ht007r1504", "D000101", "28097344")].tables
    }
    full = xdf.render(img)
    by_title = {t["title"]: t for t in full["tables"]} if isinstance(full, dict) else {t["title"]: t for t in full}
    ve = by_title["ve_load_map"]
    assert len(ve["values"]) == 9 and len(ve["values"][0]) == 9
    assert int(ve["values"][0][0]) == img[0x0794D]
    # Verify LE16 tbl16 and 1D u8 tables read with contiguous per-element strides!
    shared = by_title["calc_limit_shared"]
    assert [int(x) for x in shared["values"][0][:3]] == list(struct.unpack_from("<3H", img, 0x07914))
    assert int(shared["values"][0][0]) >= 200
    curve = by_title["calc_limit2_a"]
    assert [int(x) for x in curve["values"][0]] == list(img[0x0784E : 0x0784E + 17])


def test_api_cli_workflow_and_readiness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    src = tmp_path / "mt05_2.bin"
    img = _make_synthetic_mt05_2()
    src.write_bytes(img)
    src_sha = hashlib.sha256(img).hexdigest()

    assert server.ROUTES_POST["/api/tools/delphi-mt05"] == "post_tools_delphi_mt05"
    api = server.Api.__new__(server.Api)

    code, body = api.post_tools_delphi_mt05({"action": "verify", "path": str(src)})
    assert code == 200 and body["verification"]["ok"] is True

    code, body = api.post_tools_delphi_mt05({"action": "inspect", "path": str(src), "map": "ve_load_map"})
    assert code == 200 and len(body["maps"]) == 10 and body["selected_map"]["rows"] == 9

    edits = [{"kind": "cell", "map": "ve_load_map", "row": 2, "col": 3, "raw": 77}]
    code, prev = api.post_tools_delphi_mt05({
        "action": "preview",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": src_sha,
    })
    assert code == 200 and prev["changed_cells"] == 1
    out_sha = prev["output_sha256"]

    # Wrong confirm phrase fails.
    code, _ = api.post_tools_delphi_mt05({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": src_sha,
        "expected_output_sha256": out_sha,
        "confirm": "NOPE",
    })
    assert code == 400

    # Valid confirmed build writes bin + manifest under data_root()/research/delphi-mt05/.
    code, built = api.post_tools_delphi_mt05({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": src_sha,
        "expected_output_sha256": out_sha,
        "confirm": dmt.CONFIRM_BUILD,
    })
    assert code == 200 and built["writes_file"] is True
    out_bin = Path(built["output_path"])
    out_man = Path(built["manifest_path"])
    assert out_bin.is_file() and out_man.is_file()
    assert json.loads(out_man.read_text(encoding="utf-8"))["output_sha256"] == out_sha

    code, xdf_res = api.post_tools_delphi_mt05({"action": "export-xdf", "path": str(src)})
    assert code == 200 and Path(xdf_res["xdf_path"]).is_file()

    # Unknown action / extra fields rejected.
    assert api.post_tools_delphi_mt05({"action": "nope"})[0] == 400
    assert api.post_tools_delphi_mt05({"action": "verify", "path": str(src), "extra": 1})[0] == 400

    # CLI subcommands.
    cli_out = tmp_path / "cli_out.bin"
    cli_man = tmp_path / "cli_out.json"
    cli_xdf = tmp_path / "cli_out.xdf"
    assert cli_main(["delphi-mt05", "verify", str(src)]) == 0
    assert cli_main(["delphi-mt05", "inspect", str(src), "--text"]) == 0
    assert cli_main(["delphi-mt05", "build", str(src), "--edits", json.dumps(edits)]) == 0
    assert cli_main([
        "delphi-mt05", "build", str(src),
        "--edits", json.dumps(edits),
        "--out", str(cli_out),
        "--manifest", str(cli_man),
    ]) == 0
    assert cli_out.read_bytes() == out_bin.read_bytes()
    assert cli_main(["delphi-mt05", "export-xdf", str(src), "--out", str(cli_xdf)]) == 0
    assert cli_xdf.is_file()

    # In-place overwrite refused; invalid image verify exits 1.
    assert cli_main(["delphi-mt05", "build", str(src), "--edits", json.dumps(edits), "--out", str(src)]) == 2
    bad = tmp_path / "bad.bin"
    bad.write_bytes(bytes(0x20000))
    assert cli_main(["delphi-mt05", "verify", str(bad)]) == 1

    # tune_readiness exposes delphi-mt05-2 under container_editors.
    report = tune_readiness.readiness_report()
    by_id = {e["id"]: e for e in report["container_editors"]}
    assert "delphi-mt05-2" in by_id
    assert by_id["delphi-mt05-2"]["checksum_family"] == "delphi_mt05_2"
    assert by_id["delphi-mt05-2"]["hardware_tested"] is False
