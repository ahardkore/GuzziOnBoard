"""Synthetic tests for the ECU image checksum families, research preview/export, and /api/tools/ecu-checksum."""
from __future__ import annotations

import hashlib
import zlib

from guzzionboard import ecu_image_checksums as cs
from guzzionboard import resources, server
from guzzionboard.workstation import Workstation


def _make_italjet_suzuki_image(*, valid: bool = True) -> bytes:
    img = bytearray(0x80000)
    img[0x20000:0x20010] = b"CALIBRATION_BODY"
    pos = 0x7FF00
    img[pos:pos + 4] = b"\xAA\x55\xCC\x33"
    img[pos + 4:pos + 16] = b"33950-03K000"  # 12 printable ASCII chars
    loc = pos + 16
    # Put placeholder complement pair first so _find_italjet_suzuki_loc matches
    img[loc:loc + 2] = b"\x00\x00"
    img[loc + 2:loc + 4] = b"\xFF\xFF"
    repaired = bytearray(cs.repair_italjet_suzuki(bytes(img)))
    if not valid:
        repaired[0x20020] ^= 0x37  # mutate payload byte while leaving stored/complement pair intact
    return bytes(repaired)


def _make_continental_m3c_image(*, valid: bool = True) -> bytes:
    # 256 KiB MC9S12X image (16 pages of 0x4000 bytes: PPAGE 0xF0..0xFF)
    img = bytearray(b"\xFF" * 0x40000)
    # Place non-FF payload in page 0xFE (offset (0xFE % 16)*0x4000 = 0x38000)
    # and page 0xFF (offset (0xFF % 16)*0x4000 = 0x3C000)
    for i in range(0x38000, 0x38400):
        img[i] = (i * 7 + 3) & 0xFF
    for i in range(0x3C200, 0x3C600):
        img[i] = (i * 11 + 5) & 0xFF

    # Descriptor 1 at 0x0104 (preceded by FF FF FF FF): covers 0xFE:8000..0xFE:83FF
    d1 = 0x0104
    img[d1:d1 + 2] = b"\x00\x00"
    img[d1 + 2:d1 + 4] = (1).to_bytes(2, "big")
    img[d1 + 4:d1 + 8] = (0x00FE8000).to_bytes(4, "big")
    img[d1 + 8:d1 + 12] = (0x00FE83FF).to_bytes(4, "big")

    # Descriptor 2 at 0x3C104 (inside page 0xFF, preceded by FF FF FF FF):
    # covers two ranges on page 0xFF including 0xFF:8200..0xFF:85FF
    d2 = 0x3C104
    img[d2:d2 + 2] = b"\x00\x00"
    img[d2 + 2:d2 + 4] = (1).to_bytes(2, "big")
    img[d2 + 4:d2 + 8] = (0x00FF8200).to_bytes(4, "big")
    img[d2 + 8:d2 + 12] = (0x00FF85FF).to_bytes(4, "big")

    repaired = bytearray(cs.repair_continental_m3c(bytes(img)))
    if not valid:
        repaired[0x38010] ^= 0x5A
    return bytes(repaired)


def test_italjet_suzuki_verify_and_repair_roundtrip():
    valid = _make_italjet_suzuki_image(valid=True)
    res = cs.verify_italjet_suzuki(valid)
    assert res is not None and res["ok"] is True
    assert res["stored"] == res["computed"] == res["byte_sum_tail"]

    broken = _make_italjet_suzuki_image(valid=False)
    bad = cs.verify_italjet_suzuki(broken)
    assert bad is not None and bad["ok"] is False
    fixed = cs.repair_italjet_suzuki(broken)
    after = cs.verify_italjet_suzuki(fixed)
    assert after is not None and after["ok"] is True


def test_continental_m3c_verify_and_repair_roundtrip():
    valid = _make_continental_m3c_image(valid=True)
    recs = cs.verify_continental_m3c(valid)
    assert len(recs) == 2 and all(r["ok"] for r in recs)

    broken = _make_continental_m3c_image(valid=False)
    bad_recs = cs.verify_continental_m3c(broken)
    assert len(bad_recs) == 2 and not bad_recs[0]["ok"] and bad_recs[1]["ok"]
    fixed = cs.repair_continental_m3c(broken)
    assert all(r["ok"] for r in cs.verify_continental_m3c(fixed))

    # Non-power-of-two size or single descriptor is rejected
    assert cs.verify_continental_m3c(b"\xFF" * 0x30000) == []


def test_proposals_require_valid_original_and_avoid_false_positives():
    # Unrelated 256 KiB image filled with 0xFF must NOT propose bosch_mse8
    blank = bytearray(b"\xFF" * 0x40000)
    edited_blank = bytearray(blank)
    edited_blank[0x100] = 0x42
    assert cs.proposals(bytes(blank), bytes(edited_blank)) == []

    # Valid Bosch MSE8 256 KiB block proposes exact 4-byte CRC repair
    mse8 = bytearray(0x40000)
    mse8[0x3FFE0:0x3FFE8] = cs.BOSCH_MSE8_FOOTER_SIG
    crc = (zlib.crc32(mse8[:0x3FFF8]) ^ 0xA18AFC77) & 0xFFFFFFFF
    mse8[0x3FFF8:0x3FFFC] = crc.to_bytes(4, "big")
    edited_mse8 = bytearray(mse8)
    edited_mse8[0x1200] = 0x99
    props = cs.proposals(bytes(mse8), bytes(edited_mse8))
    assert len(props) == 1 and props[0]["family"] == "bosch_mse8"
    assert props[0]["byte_changes"][0]["offset"] == "0x3FFF8"

    # Direct edit to checksum bytes themselves refuses proposal
    touched_cs = bytearray(mse8)
    touched_cs[0x3FFF9] ^= 0x01
    assert cs.proposals(bytes(mse8), bytes(touched_cs)) == []


def test_research_preview_and_export_with_ecu_checksum_candidate(tmp_path, monkeypatch):
    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    orig = bytearray(_make_continental_m3c_image(valid=True))
    orig[0x38020:0x38022] = (1000).to_bytes(2, "big")
    orig_valid = cs.repair_continental_m3c(bytes(orig))
    bin_path = tmp_path / "te300i.bin"
    bin_path.write_bytes(orig_valid)

    xdf_xml = """<XDFFORMAT><XDFHEADER><deftitle>M3C Research</deftitle>
      <DEFAULTS signed="0" lsbfirst="0" float="0"/>
      <REGION size="0x40000"/></XDFHEADER>
      <XDFCONSTANT uniqueid="0x10"><title>FuelTrim</title>
        <EMBEDDEDDATA mmedaddress="0x38020" mmedelementsizebits="16"/>
        <MATH equation="X"/></XDFCONSTANT></XDFFORMAT>"""
    xdf_path = tmp_path / "m3c_user.xdf"
    xdf_path.write_text(xdf_xml, encoding="latin-1")

    api = server.Api(Workstation(session_dir=tmp_path / "sessions"))
    base_body = {
        "path": str(bin_path),
        "xdf": str(xdf_path),
        "address_base": 0,
        "expected_source_sha256": hashlib.sha256(orig_valid).hexdigest(),
        "expected_xdf_sha256": hashlib.sha256(xdf_path.read_bytes()).hexdigest(),
        "changes": [{"kind": "constant", "id": "0x10", "expected_raw": 1000, "value": 1050}],
    }
    status, preview = api.post_maps_research_preview(base_body)
    assert status == 200, preview
    cands = preview["ecu_checksum_candidates"]
    assert len(cands) == 1 and cands[0]["family"] == "continental_m3c"
    cand = cands[0]

    # Missing confirm_ecu_checksum is refused
    status, err = api.post_maps_research_export({
        **base_body,
        "region_start": 0,
        "region_end": len(orig_valid),
        "expected_candidate_sha256": preview["candidate_sha256"],
        "accept_research_only": True,
        "ecu_checksum_family": "continental_m3c",
        "expected_checksum_output_sha256": cand["output_sha256"],
    })
    assert status == 400 and "confirmation" in err["error"]

    # Confirmed export writes verified copy + manifest without mutating source
    status, exported = api.post_maps_research_export({
        **base_body,
        "region_start": 0,
        "region_end": len(orig_valid),
        "expected_candidate_sha256": preview["candidate_sha256"],
        "accept_research_only": True,
        "ecu_checksum_family": "continental_m3c",
        "confirm_ecu_checksum": True,
        "expected_checksum_output_sha256": cand["output_sha256"],
    })
    assert status == 201, exported
    saved_bytes = (tmp_path / exported["path"]).read_bytes()
    assert hashlib.sha256(saved_bytes).hexdigest() == cand["output_sha256"]
    assert all(r["ok"] for r in cs.verify_continental_m3c(saved_bytes))
    assert bin_path.read_bytes() == orig_valid


def test_post_tools_ecu_checksum_inspect_and_opt_in_repair(tmp_path, monkeypatch):
    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    broken = _make_italjet_suzuki_image(valid=False)
    bin_path = tmp_path / "dragster.bin"
    bin_path.write_bytes(broken)

    api = server.Api(Workstation(session_dir=tmp_path / "sessions"))
    status, inspected = api.post_tools_ecu_checksum({"path": str(bin_path)})
    assert status == 200, inspected
    assert inspected["writes_file"] is False
    assert "continental_m3c" in inspected["families"]
    match = next(m for m in inspected["matches"] if m["family"] == "italjet_suzuki")
    assert match["ok"] is False and match["repaired_ok"] is True

    # Repair without confirmation phrase is refused
    assert api.post_tools_ecu_checksum({
        "path": str(bin_path),
        "family": "italjet_suzuki",
        "repair": True,
        "expected_source_sha256": inspected["source"]["sha256"],
        "expected_output_sha256": match["output_sha256"],
    })[0] == 400

    # Repair with explicit confirmation phrase creates verified copy
    status, repaired = api.post_tools_ecu_checksum({
        "path": str(bin_path),
        "family": "italjet_suzuki",
        "repair": True,
        "confirm": "APPLY RESEARCH ECU CHECKSUM",
        "expected_source_sha256": inspected["source"]["sha256"],
        "expected_output_sha256": match["output_sha256"],
    })
    assert status == 201, repaired
    out_bytes = (tmp_path / repaired["path"]).read_bytes()
    assert cs.verify_italjet_suzuki(out_bytes)["ok"] is True
    assert bin_path.read_bytes() == broken


def _make_mg1_keep_image(*, block_len: int = 0x7F18, busy_slot: bool = False) -> tuple[bytes, int]:
    crc_off = 0x80000 + block_len
    buf = bytearray(0x90000)
    buf[0x80000:0x80004] = cs.BOSCH_MG1_HEAD
    buf[0x80020:0x80024] = b"\x11\x22\x33\x44"
    if busy_slot:
        buf[0x879FC:0x87A00] = b"\x01\x02\x03\x04"
    buf[0x87A00:0x87A08] = cs.BOSCH_MG1_SIG_MARKER
    fill = cs.BOSCH_MG1_FILL * 0x57
    buf[crc_off - len(fill):crc_off] = fill
    crc = zlib.crc32(bytes(buf[0x80000:crc_off]), cs.BOSCH_MG1_SEED) & 0xFFFFFFFF
    buf[crc_off:crc_off + 4] = crc.to_bytes(4, "big")
    buf[0x80020] ^= 0x7F  # introduce a mismatch to repair
    return bytes(buf), crc_off


def test_post_tools_ecu_checksum_bosch_mg1_keep_mode(tmp_path, monkeypatch):
    import json

    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    broken, crc_off = _make_mg1_keep_image(block_len=0x7F18, busy_slot=False)
    orig_crc = broken[crc_off:crc_off + 4]
    bin_path = tmp_path / "ns200.bin"
    bin_path.write_bytes(broken)
    api = server.Api(Workstation(session_dir=tmp_path / "sessions"))

    st_u, upd = api.post_tools_ecu_checksum({"path": str(bin_path), "family": "bosch_mg1"})
    st_k, kept = api.post_tools_ecu_checksum({
        "path": str(bin_path), "family": "bosch_mg1", "repair_mode": "keep",
    })
    assert st_u == 200 and st_k == 200
    m_u, m_k = upd["matches"][0], kept["matches"][0]
    assert m_u["repair_mode"] == "update" and m_k["repair_mode"] == "keep"
    assert m_k["repaired_ok"] is True and m_k["repairable"] is True
    assert [(c["offset"], c["length"]) for c in m_k["byte_changes"]] == [("0x879FC", 4)]
    assert m_k["output_sha256"] != m_u["output_sha256"]

    # Mode-mismatched output hash is refused.
    assert api.post_tools_ecu_checksum({
        "path": str(bin_path), "family": "bosch_mg1", "repair_mode": "keep",
        "repair": True, "confirm": "APPLY RESEARCH ECU CHECKSUM",
        "expected_source_sha256": kept["source"]["sha256"],
        "expected_output_sha256": m_u["output_sha256"],
    })[0] == 400

    # Matching keep-mode export preserves stored CRC and records repair_mode.
    st_r, rep = api.post_tools_ecu_checksum({
        "path": str(bin_path), "family": "bosch_mg1", "repair_mode": "keep",
        "repair": True, "confirm": "APPLY RESEARCH ECU CHECKSUM",
        "expected_source_sha256": kept["source"]["sha256"],
        "expected_output_sha256": m_k["output_sha256"],
    })
    assert st_r == 201, rep
    out_bytes = (tmp_path / rep["path"]).read_bytes()
    assert out_bytes[crc_off:crc_off + 4] == orig_crc
    assert all(r["ok"] for r in cs.verify_bosch_mg1(out_bytes))
    manifest = json.loads((tmp_path / rep["manifest_path"]).read_text(encoding="utf-8"))
    assert manifest["repair_mode"] == "keep"

    # keep mode rejected on auto, other families, or unknown modes.
    for bad_req in (
        {"path": str(bin_path), "repair_mode": "keep"},
        {"path": str(bin_path), "family": "yamaha_mt", "repair_mode": "keep"},
        {"path": str(bin_path), "family": "bosch_mg1", "repair_mode": "bogus"},
    ):
        assert api.post_tools_ecu_checksum(bad_req)[0] == 400

    # Ineligible non-0x7F18 block: inspect returns 200 with diagnostics; repair returns 400.
    busy, _ = _make_mg1_keep_image(block_len=0x8938, busy_slot=True)
    busy_path = tmp_path / "duke390.bin"
    busy_path.write_bytes(busy)
    st_bi, bi = api.post_tools_ecu_checksum({
        "path": str(busy_path), "family": "bosch_mg1", "repair_mode": "keep",
    })
    assert st_bi == 200
    bm = bi["matches"][0]
    assert bm["ok"] is False and bm["repaired_ok"] is False and bm["repairable"] is False
    assert bm["output_sha256"] is None and bm["byte_changes"] == []
    assert "keep mode" in bm["repair_error"]
    st_br, br = api.post_tools_ecu_checksum({
        "path": str(busy_path), "family": "bosch_mg1", "repair_mode": "keep",
        "repair": True, "confirm": "APPLY RESEARCH ECU CHECKSUM",
        "expected_source_sha256": bi["source"]["sha256"],
        "expected_output_sha256": "0" * 64,
    })
    assert st_br == 400 and "keep mode" in br["error"]


def test_proposals_and_inspect_handle_unrepairable_family_errors(tmp_path, monkeypatch):
    from test_honda_shindengen import _build_synthetic as build_hs
    from test_yamaha_denso_rh850 import _make_synthetic_aerox as build_aerox

    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    api = server.Api(Workstation(session_dir=tmp_path / "sessions"))

    # Yamaha Denso RH850: PBL, boot-stamp, and tail edits must not raise.
    aerox = build_aerox()
    for off in (0x100, 0xBF9F8, 0xC0000):
        mut = bytearray(aerox)
        mut[off] ^= 1
        assert cs.proposals(aerox, bytes(mut)) == []
        insp = cs.inspect_and_propose(bytes(mut))
        if off != 0xC0000:
            row = next(r for r in insp if r["family"] == "yamaha_denso_rh850")
            assert row["ok"] is False and row["repaired_ok"] is False and row["repairable"] is False
            assert row["records"] and row["output_sha256"] is None and row["repair_error"]

    # Honda Shindengen: non-zero 0x10004 bypass flag inspects as 200 with repair_error.
    hs_mut = bytearray(build_hs())
    hs_mut[0x10004] = 0x01
    hs_path = tmp_path / "beat_bypass.bin"
    hs_path.write_bytes(hs_mut)
    st, body = api.post_tools_ecu_checksum({"path": str(hs_path)})
    assert st == 200, body
    row = next(r for r in body["matches"] if r["family"] == "honda_shindengen")
    assert row["repaired_ok"] is False and row["repairable"] is False
    assert "0x10004" in row["repair_error"]

    # Marelli 15x: flipped FA 00 cold jump vector must not raise in proposals().
    m15 = bytearray(b"\xFF" * 0x10000)
    m15[0xFFFE:0x10000] = b"\xFA\x00"
    m15[0xBFFC:0xBFFE] = b"\x12\x34"
    m15_ok = cs.repair_marelli_15x(bytes(m15))
    m15_bad = bytearray(m15_ok)
    m15_bad[0xFFFE] ^= 1
    assert cs.proposals(m15_ok, bytes(m15_bad)) == []

    # Yamaha MT: flipped ID / 64 02 trailer must not crash proposals() or research preview.
    ymt = bytearray(b"\xFF" * 0x100000)
    ymt[0x100000 - 16:0x100000 - 8] = b"MT07Y04E"
    ymt[0x100000 - 6:0x100000 - 4] = b"\x64\x02"
    ymt_ok = cs.repair_yamaha_mt(bytes(ymt))
    for off in (0x100000 - 12, 0x100000 - 6):
        ymt_bad = bytearray(ymt_ok)
        ymt_bad[off] ^= 1
        assert cs.proposals(ymt_ok, bytes(ymt_bad)) == []

    ymt_path = tmp_path / "mt07.bin"
    ymt_path.write_bytes(ymt_ok)
    xdf_path = tmp_path / "mt07.xdf"
    xdf_path.write_text(
        "<XDFFORMAT><XDFHEADER><deftitle>MT</deftitle>"
        '<DEFAULTS signed="0" lsbfirst="0" float="0"/>'
        '<REGION size="0x100000"/></XDFHEADER>'
        '<XDFCONSTANT uniqueid="0x1"><title>Trailer</title>'
        '<EMBEDDEDDATA mmedaddress="0xFFFFA" mmedelementsizebits="8"/>'
        '<MATH equation="X"/></XDFCONSTANT></XDFFORMAT>',
        encoding="latin-1",
    )
    st_p, prev = api.post_maps_research_preview({
        "path": str(ymt_path),
        "xdf": str(xdf_path),
        "address_base": 0,
        "expected_source_sha256": hashlib.sha256(ymt_ok).hexdigest(),
        "expected_xdf_sha256": hashlib.sha256(xdf_path.read_bytes()).hexdigest(),
        "changes": [{"kind": "constant", "id": "0x1", "expected_raw": 0x64, "value": 0x65}],
    })
    assert st_p == 200, prev
    assert prev["ecu_checksum_candidates"] == []


def test_ecu_checksum_api_rejects_non_string_path_and_supports_centurion_ori(
    tmp_path, monkeypatch
):
    import importlib.util
    from pathlib import Path

    # Load sibling tests/test_harley_delphi.py explicitly; earlier tests (e.g.
    # test_demo_mode.py) prepend scripts/ to sys.path, which shadows it with
    # scripts/test_harley_delphi.py.
    hd_path = Path(__file__).resolve().with_name("test_harley_delphi.py")
    spec = importlib.util.spec_from_file_location("_tests_test_harley_delphi", hd_path)
    assert spec is not None and spec.loader is not None
    hd_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(hd_mod)
    _build_can_ori = hd_mod._build_can_ori

    from guzzionboard import harley_delphi as hd

    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "appdata")
    api = server.Api(Workstation(session_dir=tmp_path / "sessions", record=False))

    for bad_path in (123, ["a"], {"p": "x"}, True, "   "):
        st, body = api.post_tools_ecu_checksum({"path": bad_path})
        assert st == 400 and "path" in body["error"], (bad_path, st, body)

    ori = bytearray(_build_can_ori())
    # Corrupt BLK2's stored checksum byte inside the CAN Centurion .ori wrapper.
    parsed = hd.parse_image(bytes(ori))
    blk2 = next(b for b in parsed.blocks if b.name == "BLK2")
    ori[blk2.file_offset] ^= 0x01
    ori_path = tmp_path / "synthetic_hd.ori"
    ori_path.write_bytes(bytes(ori))

    st_i, insp = api.post_tools_ecu_checksum({"path": str(ori_path), "family": "harley_delphi"})
    assert st_i == 200, insp
    assert len(insp["matches"]) == 1
    match = insp["matches"][0]
    assert match["family"] == "harley_delphi"
    assert match["ok"] is False and match["repaired_ok"] is True

    st_r, rep = api.post_tools_ecu_checksum({
        "path": str(ori_path),
        "family": "harley_delphi",
        "repair": True,
        "confirm": "APPLY RESEARCH ECU CHECKSUM",
        "expected_source_sha256": insp["source"]["sha256"],
        "expected_output_sha256": match["output_sha256"],
    })
    assert st_r == 201, rep
    assert rep["path"].endswith(".ori")
    repaired_bytes = (tmp_path / "appdata" / "research" / "ecu-checksum" / rep["path"].split("/")[-1]).read_bytes()
    assert hd.verify_image(repaired_bytes).ok


def test_ecu_checksum_cli_list_inspect_verify_repair_and_guards(tmp_path, capsys):
    import json

    from test_ecu_checksum_parity import _make_mg1_block
    from test_yamaha_rl78_checksum import _make_rl78

    from guzzionboard.__main__ import main as cli_main

    # 1. list
    assert cli_main(["ecu-checksum", "list"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert "bosch_mg1" in listed["families"]
    assert "yamaha_rl78" in listed["verify_only_families"]
    assert listed["repair_modes"]["bosch_mg1"] == ["update", "keep"]

    # 2. yamaha_rl78 verify-only: verify ok -> 0, repair -> 2
    rl78_path = tmp_path / "rl78.bin"
    rl78_path.write_bytes(_make_rl78())
    assert cli_main(["ecu-checksum", "verify", str(rl78_path)]) == 0
    ver_rl = json.loads(capsys.readouterr().out)
    assert ver_rl["matches"][0]["family"] == "yamaha_rl78"
    assert ver_rl["matches"][0]["ok"] is True
    assert cli_main([
        "ecu-checksum", "repair", str(rl78_path),
        "--family", "yamaha_rl78", "--out", str(tmp_path / "rl78_out.bin"),
    ]) == 2
    assert "verify-only" in capsys.readouterr().err

    # 3. bosch_mg1 keep-mode repair + manifest + guards
    buf = bytearray(0xC0000)
    base = 0x80000
    crc_off = base + 0x1000
    marker = base + 0x0800
    _make_mg1_block(buf, base, crc_off)
    buf[marker:marker + 8] = b"\xFA" * 8
    buf[marker - 4:marker] = b"\x00" * 4
    good = cs.repair_bosch_mg1(bytes(buf), mode="update")
    orig_crc = good[crc_off:crc_off + 4]
    bad = bytearray(good)
    bad[base + 0x100] ^= 0x55
    bad_path = tmp_path / "mg1_bad.bin"
    bad_path.write_bytes(bytes(bad))

    # verify fails -> 1; inspect succeeds -> 0
    assert cli_main(["ecu-checksum", "verify", str(bad_path), "--family", "bosch_mg1"]) == 1
    _ = capsys.readouterr()
    assert cli_main([
        "ecu-checksum", "inspect", str(bad_path),
        "--family", "bosch_mg1", "--repair-mode", "keep",
    ]) == 0
    insp = json.loads(capsys.readouterr().out)
    assert insp["writes_file"] is False
    assert insp["matches"][0]["repair_mode"] == "keep"
    assert insp["matches"][0]["repaired_ok"] is True

    # In-place overwrite refused even with --force; SHA mismatch refused; auto refused
    assert cli_main([
        "ecu-checksum", "repair", str(bad_path),
        "--family", "bosch_mg1", "--out", str(bad_path), "--force",
    ]) == 2
    assert "in place" in capsys.readouterr().err
    assert cli_main([
        "ecu-checksum", "repair", str(bad_path),
        "--family", "auto", "--out", str(tmp_path / "out.bin"),
    ]) == 2
    _ = capsys.readouterr()
    assert cli_main([
        "ecu-checksum", "repair", str(bad_path),
        "--family", "bosch_mg1", "--out", str(tmp_path / "out.bin"),
        "--expected-source-sha256", "0" * 64,
    ]) == 2
    _ = capsys.readouterr()

    out_path = tmp_path / "mg1_keep.bin"
    man_path = tmp_path / "mg1_keep.json"
    assert cli_main([
        "ecu-checksum", "repair", str(bad_path),
        "--family", "bosch_mg1", "--repair-mode", "keep",
        "--out", str(out_path), "--manifest", str(man_path),
        "--expected-source-sha256", insp["source"]["sha256"],
    ]) == 0
    res = json.loads(capsys.readouterr().out)
    assert res["writes_file"] is True
    assert res["manifest"]["repair_mode"] == "keep"
    assert res["manifest"]["flash_ready"] is False
    repaired = out_path.read_bytes()
    assert repaired[crc_off:crc_off + 4] == orig_crc
    assert repaired[marker - 4:marker] != b"\x00" * 4
    assert json.loads(man_path.read_text(encoding="utf-8"))["output_sha256"] == res["manifest"]["output_sha256"]

    # Existing output refused without --force; already-valid file refused on repair & passes verify
    assert cli_main([
        "ecu-checksum", "repair", str(bad_path),
        "--family", "bosch_mg1", "--out", str(out_path),
    ]) == 2
    _ = capsys.readouterr()
    assert cli_main(["ecu-checksum", "verify", str(out_path), "--family", "bosch_mg1"]) == 0
    _ = capsys.readouterr()
    assert cli_main([
        "ecu-checksum", "repair", str(out_path),
        "--family", "bosch_mg1", "--out", str(tmp_path / "again.bin"),
    ]) == 2
    assert "no repair needed" in capsys.readouterr().err
