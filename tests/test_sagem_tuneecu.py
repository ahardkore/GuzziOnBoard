"""Offline tests for Sagem MC1000/MC2000 TuneECU .hex support (hdr[0]=100)."""
from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest

from guzzionboard import ecu_image_checksums as cs
from guzzionboard import ktm_keihin as kk
from guzzionboard import maps, resources, tune_readiness
from guzzionboard import sagem_tuneecu as st
from guzzionboard import sagem_tuneecu_tune as stt
from guzzionboard.__main__ import main as cli_main
from guzzionboard.server import ROUTES_POST, Api
from guzzionboard.xdfs.triumph import triumph_keihin as tk


def test_tables_counts_disjointness_and_containment():
    assert len(st.SAGEM_MTYPE) == 100
    assert len(st.LAYOUTS) == 13
    assert len(st.SAGEM_EBLOC) == 12
    assert len(st.SAGEM_ID_MAP) == 103
    assert len(st.S_THROTTLE) == 13
    assert all(len(row) == 16 for row in st.S_THROTTLE)
    assert all(len(row) == 16 for row in st.S_LOAD)
    assert len(st.S_TEMP) == 16

    # Make/cylinder counts: 61 Triumph triple + 8 Triumph four + 19 Aprilia + 12 Benelli = 100
    counts = {"t3": 0, "t4": 0, "ap": 0, "be": 0}
    for er, eb, typ, _p6 in st.SAGEM_MTYPE.values():
        assert er in st.LAYOUTS
        assert eb in st.SAGEM_EBLOC
        assert st.LAYOUTS[er].typ_t == typ
        if er in (0, 1, 4, 5):
            counts["t3"] += 1
        elif er in (2, 3, 6):
            counts["t4"] += 1
        elif er in (7, 8, 9, 10, 11):
            counts["ap"] += 1
        elif er == 12:
            counts["be"] += 1
    assert counts == {"t3": 61, "t4": 8, "ap": 19, "be": 12}

    # Disjoint from Triumph Keihin and KTM Keihin
    sagem_ids = set(st.SAGEM_MTYPE)
    assert sagem_ids.isdisjoint(tk.MTYPE_KEIHIN_META)
    assert sagem_ids.isdisjoint(kk.KTM_MTYPE)

    # Every table, axis, and scalar fits inside the calibration block (0x08000..0x10000)
    # and no two tables overlap.
    for ident, (er, eb, typ, _p6) in st.SAGEM_MTYPE.items():
        layout = st.LAYOUTS[er]
        cal_blocks = [b for b in st.SAGEM_EBLOC[eb] if st.CAL_BASE <= b[0] < st.CAL_END]
        assert len(cal_blocks) == 1, f"ident 0x{ident:08X} expected 1 cal block"
        cb_start, cb_len = cal_blocks[0]
        cb_end = cb_start + cb_len

        spans: list[tuple[int, int, str]] = []
        for sp in layout.tables:
            size = sp.rows * sp.cols * sp.elem_bytes
            assert cb_start <= sp.addr and sp.addr + size <= cb_end, (er, eb, sp.name)
            spans.append((sp.addr, sp.addr + size, sp.name))
        spans.sort()
        for (a0, a1, n0), (b0, _b1, n1) in zip(spans, spans[1:]):
            assert a1 <= b0, f"er={er} overlap {n0} and {n1}"

        assert cb_start <= layout.rpm_addr and layout.rpm_addr + layout.frev * 2 <= cb_end
        assert cb_start <= layout.irpm_addr and layout.irpm_addr + st.IREV * 2 <= cb_end
        for o in st._rev_slot_offsets(layout.rev_addr, typ):
            assert cb_start <= o and o + 2 <= cb_end
        for o in st._fan_slot_offsets(layout.fan_addr, typ):
            assert cb_start <= o and o + 1 <= cb_end


def test_all_100_synthetic_roundtrip_and_xdf_render():
    seen_er: set[int] = set()
    for ident, (er, eb, typ, p6) in st.SAGEM_MTYPE.items():
        raw = st.build_synthetic_hex(ident)
        rep = st.verify_checksums(raw)
        assert rep.ok is True, f"0x{ident:08X}: {rep.as_dict()}"
        assert rep.eaddr_row == er
        assert rep.ebloc_row == eb
        assert rep.typ_t == typ
        assert rep.p6_expected == p6
        assert rep.header_seed_ok is True
        assert rep.fw_lo_ok is True
        assert rep.header_cal_ok is True
        assert rep.trailer_ok is True
        assert rep.live_binary_verified is False

        # One representative per eAddr row: edit column-major table, rev_limit, fan_temp, XDF render
        if er not in seen_er:
            seen_er.add(er)
            img = st.read_image(raw)
            assert img.layout is not None
            fuel_name = "F1" if "F1" in img.tables else "F"
            old_f = img.tables[fuel_name].grid[3][5]
            old_i = img.tables["I"].grid[2][4]
            old_rev = img.scalars["rev_limit"]["raw"]
            old_fan = img.scalars["fan_temp"]["raw"]

            res = st.apply_edits(
                raw,
                [
                    {"kind": "table", "name": fuel_name, "row": 3, "col": 5, "raw": old_f + 7},
                    {"kind": "table", "name": "I", "row": 2, "col": 4, "raw": (old_i + 1) & 0xFF},
                    {"kind": "scalar", "name": "rev_limit", "raw": old_rev + 200},
                    {"kind": "scalar", "name": "fan_temp", "raw": old_fan - 4},
                ],
            )
            assert res.checksums_after.ok is True
            assert not res.byte_identical_to_source
            img2 = st.read_image(res.output_bytes)
            assert img2.tables[fuel_name].grid[3][5] == old_f + 7
            # Verify neighbor (row=5, col=3) untouched — confirms column-major layout!
            assert img2.tables[fuel_name].grid[5][3] == img.tables[fuel_name].grid[5][3]
            assert img2.tables["I"].grid[2][4] == (old_i + 1) & 0xFF
            assert img2.scalars["rev_limit"]["raw"] == old_rev + 200
            for before, after in zip(
                img.scalars["rev_limit"]["slot_values"],
                img2.scalars["rev_limit"]["slot_values"],
            ):
                assert after == before + 200
            assert len(img2.scalars["fan_temp"]["slot_raw_bytes"]) == (3 if typ >= 8 else 2)
            assert abs(img2.scalars["fan_temp"]["raw"] - (old_fan - 4)) <= 1

            # XDF parses and renders every table cleanly via guzzionboard.maps
            xdf_xml, cal_bytes = st.export_calibration_xdf(res.output_bytes)
            assert len(cal_bytes) == st.CAL_SIZE
            xdf = maps.XdfFile.from_string(xdf_xml)
            rendered = xdf.render(cal_bytes)
            assert len(rendered["tables"]) == len(img2.tables)
            for tbl in xdf.tables:
                emb = tbl.embedded
                assert emb is not None and emb.major_stride_bits == 0
                pos = [p for p, _ in emb.positions(emb.address)]
                n = emb.rows * emb.cols
                assert len(set(pos)) == n
                assert max(pos) - min(pos) == (n - 1) * (emb.size_bits // 8)
            # Check column-major fuel cell matches XDF rendering
            fuel_tbl = next(t for t in rendered["tables"] if fuel_name in t["title"])
            assert fuel_tbl["rows"] == img2.layout.frev
            assert fuel_tbl["cols"] == 16
            expected_phys = ((old_f + 7) - (20000 if typ > 1 else 0)) / 10.0
            assert abs(fuel_tbl["values"][3][5] - expected_phys) < 1e-3

            # Check cal_base split mode preservation too
            raw_cb = st.build_synthetic_hex(ident, split_mode="cal_base")
            assert st.verify_checksums(raw_cb).trailer_split == "cal_base"
            res_cb = st.apply_edits(
                raw_cb,
                [{"kind": "table", "name": "I", "row": 0, "col": 0, "raw": 99}],
            )
            assert res_cb.split_mode == "cal_base"
            assert res_cb.checksums_after.trailer_split == "cal_base"

    assert len(seen_er) == 13


def test_refusals_and_repair_gates():
    ident = 0x09188FA2  # Aprilia er=10 eb=10
    raw = st.build_synthetic_hex(ident)
    plain = bytearray(tk.decrypt(raw))

    # Wrong hdr[0] (Triumph 103, KTM 97, Walbro 104)
    for bad_hdr in (97, 103, 104, 109):
        p = bytearray(plain)
        p[0] = bad_hdr
        with pytest.raises(ValueError):
            st.parse_container(tk.encrypt(bytes(p)))
        assert st.checksum_record(tk.encrypt(bytes(p))) == []

    # Bundled Triumph 20207Map.hex is NOT claimed by sagem_tuneecu_hex
    triumph_hex = Path("guzzionboard/xdfs/triumph/20207Map.hex").read_bytes()
    assert st.checksum_record(triumph_hex) == []

    # Stale header[14:16] can be repaired (and requires allow_checksum_repair=True in apply_edits)
    p_stale = bytearray(plain)
    p_stale[14] ^= 0xFF
    stale = tk.encrypt(bytes(p_stale))
    rep_stale = st.verify_checksums(stale)
    assert rep_stale.ok is False and rep_stale.repair_supported is True
    with pytest.raises(ValueError, match="allow_checksum_repair"):
        st.apply_edits(stale, [])
    repaired = st.repair_checksums(stale)
    assert repaired == raw
    res_rep = st.apply_edits(stale, [], allow_checksum_repair=True)
    assert res_rep.output_bytes == raw

    # Bad p6 seed in header[24:28] refused
    p_seed = bytearray(plain)
    p_seed[24] ^= 0x01
    seed_bad = tk.encrypt(bytes(p_seed))
    assert st.verify_checksums(seed_bad).repair_supported is False
    with pytest.raises(ValueError, match="seed"):
        st.repair_checksums(seed_bad)

    # Corrupted low-firmware byte (< 0x8000) refused
    c = st.parse_container(raw)
    fw_off = c.file_offset_for(0x6000, 1)
    assert fw_off is not None
    p_fw = bytearray(plain)
    p_fw[fw_off] ^= 0x01
    fw_bad = tk.encrypt(bytes(p_fw))
    assert st.verify_checksums(fw_bad).fw_lo_ok is False
    with pytest.raises(ValueError, match="low-firmware"):
        st.repair_checksums(fw_bad)

    # Non-zero >= 12,292-byte trailing trim payload refused
    p_trim = bytearray(plain) + b"\x00" * 12291 + b"\x01"
    trim_bad = tk.encrypt(bytes(p_trim))
    assert st.verify_checksums(trim_bad).repair_supported is False
    with pytest.raises(ValueError, match="trim"):
        st.repair_checksums(trim_bad)

    # Non-checksum header date bytes preserved verbatim
    p_date = bytearray(plain)
    p_date[8:11] = b"\x01\x02\x03"
    p_date[16:19] = b"\x04\x05\x06"
    dated = st.repair_checksums(tk.encrypt(bytes(p_date)))
    dated_edit = st.apply_edits(
        dated, [{"kind": "scalar", "name": "rev_limit", "raw": 10000}]
    ).output_bytes
    dp = tk.decrypt(dated_edit)
    assert dp[8:11] == b"\x01\x02\x03"
    assert dp[16:19] == b"\x04\x05\x06"

    # Reject bools, out-of-range, duplicates, unknown kind, and unknown scalar (no O2/SAI)
    for bad in (
        [{"kind": "table", "name": "F1", "row": True, "col": 0, "raw": 20000}],
        [{"kind": "scalar", "name": "rev_limit", "raw": 20000}],
        [{"kind": "scalar", "name": "fan_temp", "raw": 200}],
        [{"kind": "scalar", "name": "o2_sensor", "raw": 0}],
        [{"kind": "switch", "name": "sai", "raw": 0}],
        [
            {"kind": "scalar", "name": "rev_limit", "raw": 9900},
            {"kind": "scalar", "name": "rev_limit", "raw": 9900},
        ],
    ):
        with pytest.raises(ValueError):
            st.apply_edits(raw, bad)

    # Disjointness on header[20:24] unknown ident
    p_unk = bytearray(plain)
    struct.pack_into(">I", p_unk, 20, 0xDEADBEEF)
    assert st.verify_checksums(tk.encrypt(bytes(p_unk))).repair_supported is False


def test_checksum_registry_proposals_and_inspect():
    raw = st.build_synthetic_hex(0x0084BB5A, header_raw24=0x310122)
    assert st.read_image(raw).container.map_number == "10084"
    c = st.parse_container(raw)
    f_off = c.file_offset_for(0x86CA, 2)
    assert f_off is not None
    plain = bytearray(tk.decrypt(raw))
    plain[f_off] ^= 0x05
    cand = tk.encrypt(bytes(plain))

    props = cs.proposals(raw, cand)
    assert len(props) == 1
    assert props[0]["family"] == "sagem_tuneecu_hex"
    assert props[0]["coordinate_space"] == "decrypted-container"
    assert props[0]["already_valid"] is False
    assert props[0]["output_sha256"] == cs.hashlib.sha256(st.repair_checksums(cand)).hexdigest()

    insp = cs.inspect_and_propose(cand, algorithm="auto")
    fams = [r["family"] for r in insp]
    assert fams == ["sagem_tuneecu_hex"]
    assert insp[0]["coordinate_space"] == "decrypted-container"


def test_tune_workflow_api_and_cli(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
):
    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    src = tmp_path / "aprilia.hex"
    src.write_bytes(st.build_synthetic_hex(0x09188FA2, header_raw24=0x050918))

    # Readiness reports sagem-tuneecu-hex under container_editors
    editors = {e["id"]: e for e in tune_readiness.readiness_report()["container_editors"]}
    assert "sagem-tuneecu-hex" in editors
    assert editors["sagem-tuneecu-hex"]["editable_map_ids"] == 100
    assert editors["sagem-tuneecu-hex"]["hardware_tested"] is False

    assert ROUTES_POST["/api/tools/sagem-hex"] == "post_tools_sagem_hex"
    api = Api.__new__(Api)
    st_code, info = api.post_tools_sagem_hex({"action": "inspect", "path": str(src), "map": "F1"})
    assert st_code == 200
    assert info["map_number"] == "050918"
    assert info["make"] == "Aprilia"
    assert "grid" in info["tables"]["F1"]
    assert "Sagem MC1000/MC2000" in st.format_report(info)

    st_code, ver = api.post_tools_sagem_hex({"action": "verify", "path": str(src)})
    assert st_code == 200 and ver["verification"]["ok"] is True

    edits = [{"kind": "table", "name": "F1", "row": 0, "col": 0, "raw": 20123}]
    st_code, prev = api.post_tools_sagem_hex(
        {"action": "preview", "path": str(src), "edits": edits}
    )
    assert st_code == 200 and prev["writes_file"] is False
    assert prev["confirm_phrase_required"] == stt.CONFIRM_BUILD

    # Wrong confirm phrase rejected
    st_code, err = api.post_tools_sagem_hex(
        {
            "action": "build",
            "path": str(src),
            "edits": edits,
            "expected_source_sha256": prev["source_sha256"],
            "expected_output_sha256": prev["output_sha256"],
            "confirm": "WRONG",
        }
    )
    assert st_code == 400 and "confirmation" in err["error"]

    # Confirmed build writes exclusive .hex + .json manifest
    st_code, built = api.post_tools_sagem_hex(
        {
            "action": "build",
            "path": str(src),
            "edits": edits,
            "expected_source_sha256": prev["source_sha256"],
            "expected_output_sha256": prev["output_sha256"],
            "confirm": stt.CONFIRM_BUILD,
        }
    )
    assert st_code == 200 and built["writes_file"] is True
    out_hex = Path(built["output_path"])
    out_man = Path(built["manifest_path"])
    assert out_hex.is_file() and out_man.is_file()
    assert json.loads(out_man.read_text())["output_sha256"] == prev["output_sha256"]
    assert st.verify_checksums(out_hex.read_bytes()).ok is True

    # Unknown extra field rejected
    st_code, _ = api.post_tools_sagem_hex({"action": "verify", "path": str(src), "bogus": 1})
    assert st_code == 400

    # Export XDF
    st_code, xres = api.post_tools_sagem_hex({"action": "export-xdf", "path": str(src)})
    assert st_code == 200 and xres["bin_size"] == st.CAL_SIZE
    assert Path(xres["xdf_path"]).is_file() and Path(xres["bin_path"]).is_file()

    # In-place overwrite refused in CLI helper
    with pytest.raises(ValueError, match="in place"):
        stt.write_sagem_hex_file(str(src), str(src), edits)

    # CLI subcommand smoke round-trip
    cli_out = tmp_path / "cli-out.hex"
    cli_man = tmp_path / "cli-out.json"
    cli_xdf_dir = tmp_path / "cli-xdf"
    assert cli_main(["sagem-hex", "verify", str(src)]) == 0
    assert cli_main(["sagem-hex", "inspect", str(src), "--text"]) == 0
    assert "Sagem MC1000/MC2000" in capsys.readouterr().out
    assert (
        cli_main(
            [
                "sagem-hex",
                "build",
                str(src),
                "--edits",
                json.dumps(edits),
                "--out",
                str(cli_out),
                "--manifest",
                str(cli_man),
            ]
        )
        == 0
    )
    assert cli_out.is_file() and cli_man.is_file()
    assert st.verify_checksums(cli_out.read_bytes()).ok is True
    assert cli_main(["sagem-hex", "export-xdf", str(src), "--out-dir", str(cli_xdf_dir)]) == 0
    assert (cli_xdf_dir / "sagem-050918.xdf").is_file()
    assert (cli_xdf_dir / "sagem-050918.bin").is_file()
