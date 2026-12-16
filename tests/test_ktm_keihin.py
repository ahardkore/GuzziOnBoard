"""Tests for KTM Keihin TuneECU .hex (hdr[0]=97) offline editing, checksums, CLI, and API."""
from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest

from guzzionboard import ecu_image_checksums as cs
from guzzionboard import ktm_keihin as kk
from guzzionboard import ktm_keihin_tune as kkt
from guzzionboard import maps, resources, server, tune_readiness
from guzzionboard.__main__ import main
from guzzionboard.xdfs.triumph import triumph_keihin as tk

ROOT = Path(__file__).resolve().parent.parent
TRIUMPH_20207 = ROOT / "guzzionboard" / "xdfs" / "triumph" / "20207Map.hex"


def _corrupt_plain_byte(raw: bytes, plain_off: int, value: int) -> bytes:
    plain = bytearray(tk.decrypt(raw))
    plain[plain_off] = value & 0xFF
    return tk.encrypt(bytes(plain))


def test_registry_counts_and_non_ktm_isolation():
    assert "ktm_keihin_hex" in cs.VERIFIERS
    assert "ktm_keihin_hex" in cs.REPAIRERS
    assert "ktm_keihin_hex" in cs.ALGORITHM_METADATA
    assert cs.ALGORITHM_METADATA["ktm_keihin_hex"]["source"].startswith("https://")
    assert len(kk.KTM_MTYPE) == 37
    assert len(kk.LAYOUTS) == 12
    assert len(kk.KTM_EBLOC) == 13
    assert set(kk.KTM_MTYPE).isdisjoint(set(tk.MTYPE_KEIHIN_META))

    # Blank / Triumph / Sagem / Walbro inputs must never be claimed as KTM.
    assert cs.verify_ktm_keihin_hex(b"") == []
    assert cs.verify_ktm_keihin_hex(bytes(0x1000)) == []
    triumph_raw = TRIUMPH_20207.read_bytes()
    assert cs.verify_ktm_keihin_hex(triumph_raw) == []
    assert cs.repair_ktm_keihin_hex(triumph_raw) == triumph_raw
    with pytest.raises(ValueError, match="header type 97"):
        kk.read_image(triumph_raw)
    rep_t = kk.verify_checksums(triumph_raw)
    assert rep_t.ok is False and rep_t.repair_supported is False


def test_all_37_ktm_idents_verify_and_round_trip():
    for ident, (er, _eb, typ_t, _map_id) in kk.KTM_MTYPE.items():
        map_id = f"KM{er}EU0800001FI" if typ_t < 1024 else f"KM{er}EU0800001EP"
        raw = kk.build_synthetic_hex(ident, map_id=map_id)
        # Triumph verifier must ignore KTM containers.
        assert cs.verify_triumph_keihin_hex(raw) == []

        rep = kk.verify_checksums(raw)
        assert rep.ok is True, f"ident=0x{ident:08X} failed: {rep.as_dict()}"
        assert rep.repair_supported is True
        assert rep.eaddr_row == er
        assert rep.typ_t == typ_t
        assert rep.trailer_split == "cal_end"
        assert rep.live_binary_verified is False

        img = kk.read_image(raw)
        assert img.container.map_number == map_id
        assert img.tables
        first_name = next(iter(img.tables))
        first_tbl = img.tables[first_name]
        old_val = first_tbl.grid[1][2]
        new_val = (old_val + 1) & (0xFF if first_tbl.spec.elem_bytes == 1 else 0xFFFF)
        if first_tbl.spec.signed and new_val > 32767:
            new_val = old_val - 1

        # No-op returns byte-identical output.
        noop = kk.apply_edits(raw, [])
        assert noop.byte_identical_to_source is True

        # Single-cell edit preserves 28-byte header (including ASCII map ID) verbatim.
        built = kk.apply_edits(
            raw, [{"kind": "table", "name": first_name, "row": 1, "col": 2, "raw": new_val}]
        )
        assert built.checksums_after.ok is True
        assert tk.decrypt(built.output_bytes)[:28] == tk.decrypt(raw)[:28]
        img2 = kk.read_image(built.output_bytes)
        assert img2.tables[first_name].grid[1][2] == new_val


def test_rc8r_128k_mirrored_second_throttle_and_rev_limit_slots():
    # eAddr[45], typT=92 (2011+ 1190 RC8 R): 0x60000..0x80000, 4x mirrored u8 second_throttle, 4 rev slots
    raw = kk.build_synthetic_hex(
        0x1130EAAB, map_id="KM693EU11B0301FI", model_string="1190 RC8 R", rev_limit_rpm=10800
    )
    img = kk.read_image(raw)
    assert img.checksums.cal_base == 0x60000 and img.checksums.cal_end == 0x80000
    assert img.rev_limit is not None
    assert img.rev_limit.slot_count == 4
    assert img.rev_limit.advisory_max_rpm == 11300
    assert img.tables["second_throttle"].spec.mirror_copies == 4
    assert img.tables["second_throttle"].spec.elem_bytes == 1

    # Put a <= 4096 inactive word in slot 3 and verify it is NOT shifted.
    c = img.container
    plain = bytearray(c.plaintext)
    slot3_off = c.file_offset_for(0x60000 + 0xC0 + 6, 2)
    assert slot3_off is not None
    struct.pack_into(">H", plain, slot3_off, 1200)
    raw_with_inactive = kk.repair_checksums(tk.encrypt(bytes(plain)))

    built = kk.apply_edits(
        raw_with_inactive,
        [
            {"kind": "table", "name": "second_throttle", "row": 3, "col": 4, "raw": 211},
            {"kind": "scalar", "name": "rev_limit", "raw": 11000},
        ],
    )
    assert built.checksums_after.ok is True
    # Verify all 4 mirrored copies updated.
    memo2 = kk.read_image(built.output_bytes).container.memo
    for k in range(4):
        off = 0x60000 + 0x1E574 + k * 640 + (3 * 20 + 4)
        assert memo2[off] == 211
    # Verify slots 0..2 shifted by +200 and slot 3 stayed 1200.
    rl2 = kk.read_image(built.output_bytes).rev_limit
    assert rl2 is not None
    assert rl2.slot_values == (11000, 11050, 11100, 1200)

    # Diverging mirror blocks edits to second_throttle.
    c2 = kk.read_image(built.output_bytes).container
    plain2 = bytearray(c2.plaintext)
    m_off = c2.file_offset_for(0x60000 + 0x1E574 + 640 + 5, 1)
    assert m_off is not None
    plain2[m_off] ^= 0x55
    diverged = kk.repair_checksums(tk.encrypt(bytes(plain2)))
    assert kk.read_image(diverged).tables["second_throttle"].mirrors_match is False
    with pytest.raises(ValueError, match="diverge"):
        kk.apply_edits(
            diverged, [{"kind": "table", "name": "second_throttle", "row": 0, "col": 0, "raw": 10}]
        )

    # HV16 typT=140 has 8 rev slots; EP typT=1025 has no rev_limit.
    hv = kk.read_image(kk.build_synthetic_hex(0x113070DE))
    assert hv.rev_limit is not None and hv.rev_limit.slot_count == 8
    ep = kk.read_image(kk.build_synthetic_hex(0x07307A2B))
    assert ep.rev_limit is None and set(ep.tables) == {"EP_standard", "EP_neutral"}


def test_split_modes_stale_footer_firmware_and_trim_refusals():
    raw_base = kk.build_synthetic_hex(0x07300780, split_mode="cal_base")
    rep = kk.verify_checksums(raw_base)
    assert rep.ok is True and rep.trailer_split == "cal_base"
    # Edit preserves cal_base split.
    built = kk.apply_edits(
        raw_base, [{"kind": "table", "name": "I1", "row": 0, "col": 0, "raw": -25}]
    )
    assert built.checksums_after.trailer_split == "cal_base"
    assert kk.read_image(built.output_bytes).tables["I1"].grid[0][0] == -25

    # Simulate TuneECU encodeHex stale cal_end-2 footer (with valid firmware).
    c = tk.parse_container(raw_base)
    cal_off = c.file_offset_for(0x3FFFE, 2)
    assert cal_off is not None
    stale = _corrupt_plain_byte(raw_base, cal_off, c.plaintext[cal_off] ^ 0xFF)
    assert kk.verify_checksums(stale).footer_cal_ok is False
    with pytest.raises(ValueError, match="allow_checksum_repair"):
        kk.apply_edits(stale, [])
    repaired = kk.apply_edits(stale, [], allow_checksum_repair=True)
    assert repaired.checksums_after.ok is True

    # Corrupted firmware byte refuses repair and edit.
    fw_off = c.file_offset_for(0x6010, 1)
    assert fw_off is not None
    bad_fw = _corrupt_plain_byte(raw_base, fw_off, c.plaintext[fw_off] ^ 0x01)
    assert kk.verify_checksums(bad_fw).fw_ok is False
    with pytest.raises(ValueError, match="firmware"):
        kk.repair_checksums(bad_fw)
    with pytest.raises(ValueError, match="firmware"):
        kk.apply_edits(bad_fw, [], allow_checksum_repair=True)

    # Non-zero >= 12292-byte trim suffix is refused.
    trimmed = tk.encrypt(c.plaintext + b"\x01" + b"\x00" * 12291)
    assert kk.verify_checksums(trimmed).repair_supported is False
    with pytest.raises(ValueError, match="trim"):
        kk.repair_checksums(trimmed)

    # Proposals in ecu_image_checksums report decrypted-container spans & repair cleanly.
    f1_off = c.file_offset_for(0x39494, 2)
    assert f1_off is not None
    cand = _corrupt_plain_byte(raw_base, f1_off, c.plaintext[f1_off] ^ 0x04)
    props = cs.proposals(raw_base, cand)
    assert len(props) == 1
    assert props[0]["family"] == "ktm_keihin_hex"
    assert props[0]["coordinate_space"] == "decrypted-container"
    assert kk.verify_checksums(cs.repair_ktm_keihin_hex(cand)).ok is True


def test_xdf_export_api_cli_and_readiness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    raw = kk.build_synthetic_hex(0x0544ACB9, map_id="KM610EU050E001FI", rev_limit_rpm=9800)
    src = tmp_path / "ktm990.hex"
    src.write_bytes(raw)

    # XDF export parses via maps.XdfFile and renders against the 64 KiB calibration .bin.
    xdf_xml, cal_bin = kk.export_calibration_xdf(raw)
    assert len(cal_bin) == 0x10000
    xf = maps.XdfFile.from_string(xdf_xml)
    assert len(xf.tables) == 9
    assert len(xf.render(cal_bin)["tables"]) == 9
    # Every 32x20 table must address 640 unique contiguous cells (no row overlap).
    img_check = kk.read_image(raw)
    by_label = {t.spec.label: t for t in img_check.tables.values()}
    for tbl in xf.tables:
        emb = tbl.embedded
        assert emb is not None
        pos = [p for p, _ in emb.positions(emb.address)]
        eb = emb.size_bits // 8
        assert len(set(pos)) == 640, f"{tbl.title}: overlapping offsets ({len(set(pos))}/640)"
        assert max(pos) - min(pos) == 639 * eb
        if by_label[tbl.title].spec.equation == "X":
            grid = by_label[tbl.title].grid
            vals = tbl.values(cal_bin, emb.address, little_endian=False)
            assert vals == [[float(v) for v in row] for row in grid]

    # 128 KiB eAddr[45] XDF export.
    rc8_raw = kk.build_synthetic_hex(0x1130EAAB, map_id="KM693EU11B0301FI")
    rc8_xdf, rc8_bin = kk.export_calibration_xdf(rc8_raw)
    assert len(rc8_bin) == 0x20000
    rc8_xf = maps.XdfFile.from_string(rc8_xdf)
    assert len(rc8_xf.tables) == 7
    assert all(len({p for p, _ in t.embedded.positions(t.embedded.address)}) == 640 for t in rc8_xf.tables if t.embedded)

    # Readiness reports ktm-keihin-hex under container_editors.
    rep = tune_readiness.readiness_report()
    editors = {e["id"]: e for e in rep["container_editors"]}
    assert "ktm-keihin-hex" in editors
    assert editors["ktm-keihin-hex"]["editable_map_ids"] == 37
    assert editors["ktm-keihin-hex"]["hardware_tested"] is False

    # HTTP Api route round-trip.
    assert server.ROUTES_POST["/api/tools/ktm-hex"] == "post_tools_ktm_hex"
    api = server.Api.__new__(server.Api)
    st, info = api.post_tools_ktm_hex({"action": "inspect", "path": str(src), "map": "F1"})
    assert st == 200 and "grid" in info["tables"]["F1"]

    st, ver = api.post_tools_ktm_hex({"action": "verify", "path": str(src)})
    assert st == 200 and ver["verification"]["ok"] is True

    edits = [{"kind": "table", "name": "F1", "row": 0, "col": 0, "raw": 777}]
    st, prev = api.post_tools_ktm_hex({"action": "preview", "path": str(src), "edits": edits})
    assert st == 200 and prev["writes_file"] is False and prev["change_count"] == 1

    st, bad = api.post_tools_ktm_hex({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": prev["source_sha256"],
        "expected_output_sha256": prev["output_sha256"],
        "confirm": "WRONG",
    })
    assert st == 400 and "error" in bad

    st, built = api.post_tools_ktm_hex({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": prev["source_sha256"],
        "expected_output_sha256": prev["output_sha256"],
        "confirm": kkt.CONFIRM_BUILD,
    })
    assert st == 200 and built["writes_file"] is True
    assert Path(built["output_path"]).is_file()
    assert Path(built["manifest_path"]).is_file()

    # CLI verify, inspect --text, build, export-xdf.
    assert main(["ktm-hex", "verify", str(src)]) == 0
    assert main(["ktm-hex", "inspect", str(src), "--text"]) == 0
    capsys.readouterr()
    out_hex = tmp_path / "out.hex"
    out_dir = tmp_path / "xdf"
    assert main(["ktm-hex", "build", str(src), "--edits", json.dumps(edits), "--out", str(out_hex)]) == 0
    assert out_hex.is_file()
    assert main(["ktm-hex", "export-xdf", str(src), "--out-dir", str(out_dir)]) == 0
    assert (out_dir / "ktm-keihin-KM610EU050E001FI.xdf").is_file()
    assert (out_dir / "ktm-keihin-KM610EU050E001FI.bin").stat().st_size == 0x10000
