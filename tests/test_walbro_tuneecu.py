"""Tests for Walbro ECUA-1 (Benelli) TuneECU .hex offline tooling."""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

import pytest

from guzzionboard import ecu_image_checksums as cs
from guzzionboard import maps, resources, server, tune_readiness
from guzzionboard import walbro_tuneecu as wt
from guzzionboard import walbro_tuneecu_tune as wtt
from guzzionboard.__main__ import main as cli_main
from guzzionboard.xdfs.triumph import triumph_keihin as tk

IDENT_E2_DUAL = 0x0000A734   # eAddr[55], eBloc[60], typT=2049, TNT01AL
IDENT_E3_DUAL = 0x277CCC74   # eAddr[60], eBloc[65], typT=2056, TNT101
IDENT_R160 = 0x27E2CC74      # eAddr[60], eBloc[65], typT=2064, TNTR102
IDENT_TREK404 = 0x9DD1CCA2   # eAddr[60], eBloc[66], typT=2056, TREK404
IDENT_899_SINGLE = 0x277DCC74  # eAddr[60], eBloc[65], typT=2058, TNT9101

REPO_ROOT = Path(__file__).resolve().parents[1]
BUNDLED_TRIUMPH_HEX = REPO_ROOT / "guzzionboard/xdfs/triumph/20207Map.hex"


def _corrupt_trailer(raw: bytes, delta: int = 1) -> bytes:
    c = wt.parse_container(raw)
    assert c.trailer_offset is not None and c.trailer_sums is not None
    plain = bytearray(c.plaintext)
    struct.pack_into("<I", plain, c.trailer_offset, (c.trailer_sums[0] + delta) & 0xFFFFFFFF)
    return tk.encrypt(bytes(plain))


def test_catalog_counts_and_geometry_invariants() -> None:
    assert len(wt.WALBRO_MTYPE) == 34
    assert len(wt.WALBRO_EBLOC) == 7
    assert len(wt.WALBRO_IDS) == 52
    assert len(wt.K_REV_MAX) == 10

    dual_count = 0
    single_count = 0
    for ident, (er, eb, _p3, typ_t, p6, p7) in wt.WALBRO_MTYPE.items():
        assert er in range(55, 61)
        assert eb in wt.WALBRO_EBLOC
        assert typ_t in (2049, 2050, 2051, 2053, 2056, 2058, 2064)
        wid = wt._walbro_id_for_p6(p6)
        assert wid, f"missing walbroID for 0x{ident:08X}"
        assert p7 in (0x40, 0x41, 0x42, 0x43)

        layout = wt._build_layout(er, typ_t, p7)
        if typ_t == 2058:
            assert not layout.has_map1
            single_count += 1
        else:
            assert layout.has_map1
            dual_count += 1

        blocks = wt.WALBRO_EBLOC[eb]

        def covered(addr: int, n: int) -> bool:
            return any(bs <= addr and addr + n <= bs + bl for bs, bl in blocks)

        spans: list[tuple[str, int, int]] = [
            ("rpm", layout.rpm_addr, wt.FREV * 2),
            ("tps", layout.tps_addr, wt.MPOS),
            ("rev0", layout.rev_addr_0, 2),
            ("idle0", layout.idle_addr_0, 2),
            ("fan0", layout.fan_addr_0, 2),
        ]
        if layout.has_map1:
            assert layout.rev_addr_1 and layout.idle_addr_1 and layout.fan_addr_1
            spans.extend(
                (
                    ("rev1", layout.rev_addr_1, 2),
                    ("idle1", layout.idle_addr_1, 2),
                    ("fan1", layout.fan_addr_1, 2),
                )
            )
        for sp in layout.tables:
            spans.append((sp.name, sp.addr, sp.rows * sp.cols * sp.elem_bytes))

        for name, addr, n in spans:
            assert wt.CAL_BASE <= addr and addr + n <= wt.CAL_END, (ident, name)
            assert covered(addr, n), f"0x{ident:08X} {name} not covered by eBloc[{eb}]"

        # No overlaps
        for i in range(len(spans)):
            for j in range(i + 1, len(spans)):
                n1, a1, l1 = spans[i]
                n2, a2, l2 = spans[j]
                assert max(a1, a2) >= min(a1 + l1, a2 + l2), (ident, n1, n2)

    assert dual_count == 28
    assert single_count == 6


@pytest.mark.parametrize("ident", sorted(wt.WALBRO_MTYPE))
def test_all_34_ids_round_trip_and_xdf(ident: int) -> None:
    raw = wt.build_synthetic_hex(ident)
    img = wt.read_image(raw)
    assert img.checksums.ok is True
    assert img.checksums.repair_supported is True
    assert img.checksums.trailer_split == "cal_end"
    assert img.checksums.live_binary_verified is False

    # Edit one F0 cell, one I0 cell, and verify only targeted bytes + 8-byte trailer move.
    old_f0 = img.tables["F0"].grid[3][5]
    old_i0 = img.tables["I0"].grid[7][2]
    edits = [
        {"kind": "table", "name": "F0", "row": 3, "col": 5, "raw": old_f0 + 17},
        {"kind": "table", "name": "I0", "row": 7, "col": 2, "raw": (old_i0 + 9) & 0xFF},
    ]
    res = wt.apply_edits(raw, edits)
    assert res.checksums_after.ok is True
    assert res.changed_plaintext_byte_count <= 3 + 8
    assert wt.read_image(res.output_bytes).tables["F0"].grid[3][5] == old_f0 + 17
    assert wt.read_image(res.output_bytes).tables["I0"].grid[7][2] == (old_i0 + 9) & 0xFF
    assert tk.decrypt(res.output_bytes)[: tk.HEADER_SIZE] == tk.decrypt(raw)[: tk.HEADER_SIZE]

    # Repair idempotence and XDF export sanity.
    assert wt.repair_checksums(res.output_bytes) == res.output_bytes
    xdf_xml, cal_bin = wt.export_calibration_xdf(raw)
    assert len(cal_bin) == wt.CAL_SIZE
    xdf = maps.XdfFile.from_string(xdf_xml)
    expected_tables = 4 if img.checksums.has_map1 else 2
    assert len(xdf.tables) == expected_tables


def test_column_major_be_and_xdf_render_parity() -> None:
    raw = wt.build_synthetic_hex(IDENT_E2_DUAL)
    img = wt.read_image(raw)
    xdf_xml, cal_bin = wt.export_calibration_xdf(raw)
    xdf = maps.XdfFile.from_string(xdf_xml)
    rendered = xdf.render(cal_bin)
    by_title = {t["title"]: t for t in rendered["tables"]}

    f0_r = by_title["F (Map 0)"]
    i0_r = by_title["I (Map 0)"]
    f1_r = by_title["F (Map 1)"]
    i1_r = by_title["I (Map 1)"]
    assert f0_r["rows"] == 32 and f0_r["cols"] == 16
    for r in (0, 5, 31):
        for c in (0, 7, 15):
            assert f0_r["values"][r][c] == img.tables["F0"].grid[r][c]
            assert f1_r["values"][r][c] == img.tables["F1"].grid[r][c]
            assert i0_r["values"][r][c] == pytest.approx(img.tables["I0"].grid[r][c] * 0.25 - 10.0)
            assert i1_r["values"][r][c] == pytest.approx(img.tables["I1"].grid[r][c] * 0.25 - 10.0)


def test_single_map_899_rejects_map1_targets() -> None:
    raw = wt.build_synthetic_hex(IDENT_899_SINGLE)
    img = wt.read_image(raw)
    assert img.checksums.has_map1 is False
    assert sorted(img.tables) == ["F0", "I0"]
    assert sorted(img.scalars) == ["fan_temp_0", "idle_rpm_0", "rev_limit_0"]

    for bad_edit in (
        {"kind": "table", "name": "F1", "row": 0, "col": 0, "raw": 100},
        {"kind": "table", "name": "I1", "row": 0, "col": 0, "raw": 10},
        {"kind": "scalar", "name": "rev_limit_1", "raw": 11000},
        {"kind": "scalar", "name": "fan_temp_1", "raw": 98},
        {"kind": "scalar", "name": "idle_rpm_1", "raw": 1350},
    ):
        with pytest.raises(ValueError, match="unknown"):
            wt.apply_edits(raw, [bad_edit])


def test_scalar_edits_and_map1_fan_hysteresis_fix() -> None:
    raw = wt.build_synthetic_hex(
        IDENT_E3_DUAL,
        rev_limit_0=9800,
        rev_limit_1=10100,
        fan_temp_0=100,
        fan_hyst_0_c=5,   # Map 0 fan-off = 95 C
        fan_temp_1=102,
        fan_hyst_1_c=9,   # Map 1 fan-off = 93 C (distinct from Map 0!)
        idle_rpm_0=1300,
        idle_rpm_1=1450,
    )
    edits = [
        {"kind": "scalar", "name": "rev_limit_0", "raw": 10050},
        {"kind": "scalar", "name": "rev_limit_1", "raw": 10300},
        {"kind": "scalar", "name": "idle_rpm_0", "raw": 1350},
        {"kind": "scalar", "name": "idle_rpm_1", "raw": 1500},
        {"kind": "scalar", "name": "fan_temp_1", "raw": 97},  # -5 C shift -> off = 88 C (NOT 90 C!)
    ]
    res = wt.apply_edits(raw, edits)
    after = wt.read_image(res.output_bytes)
    assert after.scalars["rev_limit_0"]["raw"] == 10050
    assert after.scalars["rev_limit_1"]["raw"] == 10300
    assert after.scalars["idle_rpm_0"]["raw"] == 1350
    assert after.scalars["idle_rpm_1"]["raw"] == 1500
    assert after.scalars["fan_temp_0"]["raw"] == 100
    assert wt._fan_raw_to_c(after.scalars["fan_temp_0"]["slot_raw_bytes"][1]) == 95
    assert after.scalars["fan_temp_1"]["raw"] == 97
    assert wt._fan_raw_to_c(after.scalars["fan_temp_1"]["slot_raw_bytes"][1]) == 88

    # Flash calibration checksum updates accurately on BE16 word edit.
    assert res.checksums_after.flash_cal_checksum != res.checksums_before.flash_cal_checksum
    expected_flash = tk._u16be_sum(after.container.memo, wt.CAL_BASE, wt.FLASH_CHECKSUM_ADDR)
    assert res.checksums_after.flash_cal_checksum == expected_flash


def test_rev_limit_low_guard_and_zero_tps_axis() -> None:
    raw = wt.build_synthetic_hex(IDENT_E2_DUAL, rev_limit_0=4000)
    with pytest.raises(ValueError, match="4096"):
        wt.apply_edits(raw, [{"kind": "scalar", "name": "rev_limit_0", "raw": 9500}])

    # Zeroed TPS axis must not divide by zero.
    assert wt._scale_tps_axis([0] * 16) == [0] * 16


def test_split_modes_repair_and_refusals() -> None:
    # cal_base split preserved on edit.
    raw_base = wt.build_synthetic_hex(IDENT_TREK404, split_mode="cal_base")
    rep_base = wt.verify_checksums(raw_base)
    assert rep_base.ok and rep_base.trailer_split == "cal_base"
    res_base = wt.apply_edits(raw_base, [{"kind": "table", "name": "I0", "row": 0, "col": 0, "raw": 99}])
    assert res_base.split_mode == "cal_base"
    assert res_base.checksums_after.trailer_split == "cal_base"

    # Corrupt trailer refused unless allow_checksum_repair=True; repair_checksums restores cal_end.
    raw = wt.build_synthetic_hex(IDENT_R160)
    bad = _corrupt_trailer(raw, delta=7)
    assert wt.verify_checksums(bad).ok is False
    with pytest.raises(ValueError, match="allow_checksum_repair"):
        wt.apply_edits(bad, [{"kind": "table", "name": "I0", "row": 0, "col": 0, "raw": 77}])
    fixed = wt.repair_checksums(bad)
    assert fixed == raw
    assert wt.verify_checksums(fixed).ok is True

    # Non-zero >=12292 trim suffix refused.
    trim = bytearray(tk.TRIM_TABLE_MIN_BYTES)
    trim[10] = 1
    raw_trim = wt.build_synthetic_hex(IDENT_E2_DUAL, trailing_suffix=bytes(trim))
    rep_trim = wt.verify_checksums(raw_trim)
    assert rep_trim.ok is False and rep_trim.repair_supported is False
    assert wt.repair_checksum_safe(raw_trim) == raw_trim

    # Missing trailer refused.
    c = wt.parse_container(raw)
    assert c.trailer_offset is not None
    no_trailer = tk.encrypt(c.plaintext[: c.trailer_offset])
    rep_nt = wt.verify_checksums(no_trailer)
    assert rep_nt.ok is False and rep_nt.repair_supported is False

    # Unknown ident refused.
    plain_unk = bytearray(c.plaintext)
    struct.pack_into(">I", plain_unk, 20, 0xDEADBEEF)
    unk = tk.encrypt(bytes(plain_unk))
    rep_unk = wt.verify_checksums(unk)
    assert rep_unk.ok is False and rep_unk.repair_supported is False

    # Bundled Triumph 20207Map.hex (hdr[0]=103) ignored by Walbro verifier.
    triumph_raw = BUNDLED_TRIUMPH_HEX.read_bytes()
    assert wt.checksum_record(triumph_raw) == []
    assert wt.repair_checksum_safe(triumph_raw) == triumph_raw
    with pytest.raises(ValueError, match="header type 104"):
        wt.parse_container(triumph_raw)


def test_registry_integration_and_inspect_and_propose() -> None:
    assert "walbro_tuneecu_hex" in cs.VERIFIERS
    assert "walbro_tuneecu_hex" in cs.REPAIRERS
    assert "walbro_tuneecu_hex" in cs.ALGORITHM_METADATA

    raw = wt.build_synthetic_hex(IDENT_E3_DUAL)
    bad = _corrupt_trailer(raw, delta=13)
    found = cs.verify_image(raw)
    assert "walbro_tuneecu_hex" in found
    assert found["walbro_tuneecu_hex"][0]["ok"] is True

    # Does not fire Triumph/KTM/Sagem verifiers.
    for other in ("triumph_keihin_hex", "ktm_keihin_hex", "sagem_tuneecu_hex"):
        assert other not in found

    proposals = cs.inspect_and_propose(bad)
    assert len(proposals) == 1
    insp = proposals[0]
    assert insp["family"] == "walbro_tuneecu_hex"
    assert insp["coordinate_space"] == "decrypted-container"
    assert insp["repaired_ok"] is True
    assert sum(b["length"] for b in insp["byte_changes"]) == 8
    repaired = cs.REPAIRERS["walbro_tuneecu_hex"](bad)
    assert repaired == raw


def test_api_cli_and_readiness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    assert server.ROUTES_POST["/api/tools/walbro-hex"] == "post_tools_walbro_hex"

    raw = wt.build_synthetic_hex(IDENT_E3_DUAL)
    src = tmp_path / "tnt101.hex"
    src.write_bytes(raw)
    src_sha = hashlib.sha256(raw).hexdigest()

    api = server.Api.__new__(server.Api)
    code, insp = api.post_tools_walbro_hex({"action": "inspect", "path": str(src), "map": "F0"})
    assert code == 200 and insp["walbro_id"] == "TNT101" and "grid" in insp["tables"]["F0"]

    code, ver = api.post_tools_walbro_hex({"action": "verify", "path": str(src)})
    assert code == 200 and ver["verification"]["ok"] is True

    edits = [{"kind": "table", "name": "F0", "row": 1, "col": 1, "raw": 1234}]
    code, prev = api.post_tools_walbro_hex(
        {"action": "preview", "path": str(src), "edits": edits, "expected_source_sha256": src_sha}
    )
    assert code == 200 and prev["writes_file"] is False and prev["change_count"] == 1

    # Wrong confirm refused.
    code, _ = api.post_tools_walbro_hex(
        {
            "action": "build",
            "path": str(src),
            "edits": edits,
            "expected_source_sha256": src_sha,
            "expected_output_sha256": prev["output_sha256"],
            "confirm": "NO",
        }
    )
    assert code == 400

    # Confirmed build writes .hex + manifest.
    code, built = api.post_tools_walbro_hex(
        {
            "action": "build",
            "path": str(src),
            "edits": edits,
            "expected_source_sha256": src_sha,
            "expected_output_sha256": prev["output_sha256"],
            "confirm": wtt.CONFIRM_BUILD,
        }
    )
    assert code == 200 and Path(built["output_path"]).is_file() and Path(built["manifest_path"]).is_file()
    assert wt.verify_checksums(Path(built["output_path"]).read_bytes()).ok is True

    code, xdf_res = api.post_tools_walbro_hex({"action": "export-xdf", "path": str(src)})
    assert code == 200 and Path(xdf_res["xdf_path"]).is_file() and Path(xdf_res["bin_path"]).is_file()

    # Unknown action / extra field refused.
    assert api.post_tools_walbro_hex({"action": "nope"})[0] == 400
    assert api.post_tools_walbro_hex({"action": "verify", "path": str(src), "bogus": 1})[0] == 400

    # CLI commands.
    assert cli_main(["walbro-hex", "verify", str(src)]) == 0
    assert cli_main(["walbro-hex", "inspect", str(src), "--text"]) == 0
    assert cli_main(["walbro-hex", "build", str(src), "--edits", json.dumps(edits)]) == 0
    out_hex = tmp_path / "out.hex"
    out_man = tmp_path / "out.json"
    assert (
        cli_main(
            [
                "walbro-hex",
                "build",
                str(src),
                "--edits",
                json.dumps(edits),
                "--out",
                str(out_hex),
                "--manifest",
                str(out_man),
            ]
        )
        == 0
    )
    assert out_hex.is_file() and out_man.is_file()
    assert cli_main(["walbro-hex", "build", str(src), "--edits", json.dumps(edits), "--out", str(src)]) == 2
    xdf_dir = tmp_path / "xdf"
    assert cli_main(["walbro-hex", "export-xdf", str(src), "--out-dir", str(xdf_dir)]) == 0
    assert (xdf_dir / "walbro-TNT101.xdf").is_file() and (xdf_dir / "walbro-TNT101.bin").is_file()

    bad = tmp_path / "bad.hex"
    bad.write_bytes(_corrupt_trailer(raw))
    assert cli_main(["walbro-hex", "verify", str(bad)]) == 1

    # Readiness report exposes walbro-tuneecu-hex under container_editors.
    rep = tune_readiness.readiness_report()
    by_id = {e["id"]: e for e in rep["container_editors"]}
    assert "walbro-tuneecu-hex" in by_id
    assert by_id["walbro-tuneecu-hex"]["checksum_family"] == "walbro_tuneecu_hex"
    assert by_id["walbro-tuneecu-hex"]["editable_map_ids"] == 34
    assert by_id["walbro-tuneecu-hex"]["hardware_tested"] is False
