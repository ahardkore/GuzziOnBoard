"""Tests for the clean-room Honda Keihin CBR1000RR SC57 (MEL) offline editor."""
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
from guzzionboard import honda_keihin_sc57 as sc57
from guzzionboard import honda_keihin_sc57_tune as sc57t
from guzzionboard.__main__ import main as cli_main
from guzzionboard.maps import XdfFile
from guzzionboard.server import Api


def _make_synthetic(
    part: str,
    *,
    rev_main: tuple[int, int] = (12400, 12500),
    speed_gate: int = 4592,
    top_speed_rpm: int = 12200,
    ign_val: int = 80,
    fuel_val: int = 1000,
    staging_val: int = 230,
    bypass_byte: int = 0x31,
    ecm_override: bytes | None = None,
) -> bytes:
    prof = next(p for p in sc57.PROFILES if p.part_number == part)
    rev = prof.revision
    buf = bytearray(b"\x00" * sc57.FLASH_SIZE)

    struct.pack_into(">I", buf, 0, sc57.RESET_VEC0)
    buf[rev.mikrth_offset : rev.mikrth_offset + 6] = sc57.MIKRTH_MARKER
    ecm = ecm_override if ecm_override is not None else prof.ecm_id_raw
    buf[rev.ecm_id_offset : rev.ecm_id_offset + 5] = ecm
    buf[rev.ecm_id_offset + 5 : rev.ecm_id_offset + 12] = sc57.ECMID_SUFFIX

    buf[sc57.BYPASS_OFFSET] = bypass_byte
    buf[sc57.PRE_SW_OFFSET : sc57.PRE_SW_OFFSET + 2] = prof.ecm_id_raw[3:5]
    buf[sc57.SW_ID_OFFSET : sc57.SW_ID_OFFSET + 8] = prof.sw_id_raw
    pad_len = rev.checksum_offset - sc57.POST_SW_PAD_OFFSET
    buf[sc57.POST_SW_PAD_OFFSET : rev.checksum_offset] = b"\xff" * pad_len
    buf[rev.checksum_offset + 1 : sc57.FLASH_SIZE] = rev.tail_suffix

    for pc, target in rev.xrefs:
        struct.pack_into(">I", buf, pc, 0xE0000000 | (target & 0xFFFFFF))
    for off, word in rev.code_words:
        struct.pack_into(">I", buf, off, word)
    for pt in rev.ptr_tables:
        struct.pack_into(f">{len(pt.expected)}I", buf, pt.address, *pt.expected)

    buf[rev.ign_thresh_offset : rev.ign_thresh_offset + rev.ign_thresh_len] = bytes(
        prof.ign_thresh_expected
    )
    buf[rev.ign_thresh_ms1_offset : rev.ign_thresh_ms1_offset + rev.ign_thresh_len] = bytes(
        prof.ign_thresh_ms1_expected
    )

    for ax in rev.axes:
        step = 10 if ax.elem_bytes == 1 else 100
        vals = [step * i for i in range(ax.count)]
        fmt = f">{ax.count}{'B' if ax.elem_bytes == 1 else 'H'}"
        struct.pack_into(fmt, buf, ax.address, *vals)

    for spec in rev.maps:
        if spec.category in ("fuel_map", "fuel_tps"):
            struct.pack_into(f">{spec.cells}H", buf, spec.z_address, *([fuel_val] * spec.cells))
        elif spec.category == "injector_balance":
            struct.pack_into(f">{spec.cells}H", buf, spec.z_address, *([staging_val] * spec.cells))
        elif spec.category in ("ign", "ign_fallback"):
            buf[spec.z_address : spec.z_address + spec.cells] = bytes([ign_val] * spec.cells)
        elif spec.category == "rev_limit_pair":
            struct.pack_into(">HH", buf, spec.z_address, *rev_main)
        elif spec.category == "rev_limit_offset":
            off_v = 2000 if rev.code_rev == "mel_0405" else 1500
            struct.pack_into(">H", buf, spec.z_address, off_v)
        elif spec.category == "rev_limit_scalar":
            struct.pack_into(">H", buf, spec.z_address, rev_main[1])
        elif spec.category == "speed_limit_scalar":
            struct.pack_into(">H", buf, spec.z_address, speed_gate)
        elif spec.category == "top_speed_rpm_scalar":
            struct.pack_into(">H", buf, spec.z_address, top_speed_rpm)

    # Set bootloader scratch byte to match expected bootloader byte sum (0xD4 or 0x00)
    cur = sum(buf[: rev.boot_end - 1]) & 0xFF
    buf[rev.boot_end - 1] = (rev.expected_boot_sum - cur) & 0xFF
    assert sum(buf[: rev.boot_end]) & 0xFF == rev.expected_boot_sum
    return eic.repair_honda_keihin(bytes(buf))


def test_profile_registry_and_entry_counts():
    assert len(sc57.PROFILES) == 9
    counts = {p.revision.code_rev: len(p.revision.maps) for p in sc57.PROFILES}
    assert counts == {"mel_0405": 70, "mel_0607": 62}
    for p in sc57.PROFILES:
        assert len(p.reference_sha256) == 64
        assert len(p.reference_md5) == 32


@pytest.mark.parametrize("part", [p.part_number for p in sc57.PROFILES])
def test_all_nine_synthetic_profiles_verify_and_inspect(part: str):
    raw = _make_synthetic(part)
    rep = sc57.verify_image(raw)
    assert rep.ok and rep.layout_ok and rep.checksum_ok and rep.boot_ok and rep.bypass_ok
    assert rep.editable and rep.repairable
    assert rep.full_sum == 0
    info = sc57.inspect_image(raw, f"/tmp/{part}.bin", map_name="fuel_map_cyl1_ms0")
    assert info["writes_file"] is False
    assert info["flash_ready"] is False
    assert info["hardware_tested"] is False
    assert len(info["maps"]) == (70 if rep.code_rev == "mel_0405" else 62)
    sel = next(m for m in info["maps"] if m["name"] == "fuel_map_cyl1_ms0")
    assert len(sel["grid"]) == 35 and len(sel["grid"][0]) == 25
    assert "Offline" in sc57.format_report(info) or "offline" in sc57.format_report(info)


def test_refuses_corrupted_a21_and_spoofed_ecmid_code_words():
    raw_a21 = _make_synthetic("38770-MEL-A22", ecm_override=bytes.fromhex("01002b0401"))
    rep = sc57.verify_image(raw_a21)
    assert not rep.ok and not rep.layout_ok and not rep.repairable
    assert "01002B0401" in (rep.blocked_reason or "")
    assert sc57.REFUSED_A21_SHA256 in (rep.blocked_reason or "")

    # Spoofing ECMID to A22 with the 8 A21 +0x80 flips (sum cancels mod 256!) is still caught
    spoof = bytearray(_make_synthetic("38770-MEL-A22"))
    for off in (0x03451, 0x03455, 0x082FC, 0x082FE, 0x172A8, 0x1BF00, 0x22720, 0x22722):
        spoof[off] ^= 0x80
    assert sum(spoof[:0x4000]) & 0xFF == 0
    assert sum(spoof[0x4000:]) & 0xFF == 0
    rep_spoof = sc57.verify_image(bytes(spoof))
    assert not rep_spoof.ok and not rep_spoof.layout_ok
    assert sum("bit-flip" in e for e in rep_spoof.errors) == 6


@pytest.mark.parametrize("part,cs_off,layout", [
    ("38770-MEL-643", 0x3FFFC, "tail-end-4-ff"),
    ("38770-MEL-A22", 0x3FFF8, "tail-end-8-aaaa"),
])
def test_envelope_boot_bypass_and_structural_rejections(part: str, cs_off: int, layout: str):
    base = _make_synthetic(part)
    assert not sc57.verify_image(base[:-1]).ok
    assert sc57.verify_image(base).checksum_layout == layout

    # Boot tamper refused (not repairable) even when total image sum is kept 0
    b = bytearray(base)
    b[0x100] ^= 0x01
    b[cs_off] = (b[cs_off] - 1) & 0xFF
    rb = sc57.verify_image(bytes(b))
    assert not rb.ok and not rb.boot_ok and not rb.repairable
    with pytest.raises(sc57.HondaKeihinSc57Error, match="bootloader"):
        sc57.apply_edits(bytes(b), [], allow_checksum_repair=True)

    # Bypass bit 7 refused
    byp = _make_synthetic(part, bypass_byte=0xB1)
    rby = sc57.verify_image(byp)
    assert not rby.ok and not rby.bypass_ok and not rby.repairable

    # Reset vector, SW ID, post-SW pad, tail suffix, pre-SW, MIKRTH, ECMID suffix, xref, ptr, axis, thr
    for mut_name, mut_fn in [
        ("vec0", lambda x: struct.pack_into(">I", x, 0, 0xFF000048)),
        ("sw", lambda x: x.__setitem__(slice(sc57.SW_ID_OFFSET, sc57.SW_ID_OFFSET + 8), b"MELXXXX ")),
        ("pad", lambda x: x.__setitem__(sc57.POST_SW_PAD_OFFSET, 0x00)),
        ("tail", lambda x: x.__setitem__(sc57.FLASH_SIZE - 1, 0x00)),
        ("pre_sw", lambda x: x.__setitem__(sc57.PRE_SW_OFFSET, 0x99)),
        ("ecm_unk", lambda x: x.__setitem__(
            next(p for p in sc57.PROFILES if p.part_number == part).revision.ecm_id_offset + 4, 0x77
        )),
        ("mikrth", lambda x: x.__setitem__(
            next(p for p in sc57.PROFILES if p.part_number == part).revision.mikrth_offset, ord("X")
        )),
        ("ecm_suf", lambda x: x.__setitem__(
            next(p for p in sc57.PROFILES if p.part_number == part).revision.ecm_id_offset + 6, ord("Z")
        )),
        ("xref", lambda x: x.__setitem__(
            next(p for p in sc57.PROFILES if p.part_number == part).revision.xrefs[0][0], 0x00
        )),
        ("ptr", lambda x: x.__setitem__(sc57.PTR_TABLE_OFFSET, 0x99)),
        ("thr_ms0", lambda x: x.__setitem__(
            next(p for p in sc57.PROFILES if p.part_number == part).revision.ign_thresh_offset, 9
        )),
        ("thr_ms1", lambda x: x.__setitem__(
            next(p for p in sc57.PROFILES if p.part_number == part).revision.ign_thresh_ms1_offset, 9
        )),
        ("axis", lambda x: struct.pack_into(
            ">H", x, next(p for p in sc57.PROFILES if p.part_number == part).revision.axes[0].address + 2, 0
        )),
    ]:
        m = bytearray(base)
        mut_fn(m)
        rm = sc57.verify_image(bytes(m))
        assert not rm.ok and not rm.layout_ok, f"{part} {mut_name}"


def test_stale_checksum_repair_and_edits_and_bounds():
    base = _make_synthetic("38770-MEL-643", rev_main=(12050, 12150), staging_val=230)
    stale = bytearray(base)
    stale[0x31000] ^= 0x03
    rs = sc57.verify_image(bytes(stale))
    assert not rs.ok and rs.layout_ok and rs.repairable and not rs.checksum_ok
    with pytest.raises(sc57.HondaKeihinSc57Error, match="allow_checksum_repair"):
        sc57.apply_edits(bytes(stale), [])
    repaired = sc57.apply_edits(bytes(stale), [], allow_checksum_repair=True)
    assert sc57.verify_image(repaired.output_bytes).ok and repaired.changed_bytes == 1

    # Valid edits incl. staging +15% clamp to 256 (230 * 1.15 = 264.5 -> 256)
    res = sc57.apply_edits(base, [
        {"kind": "cell", "map": "fuel_map_cyl1_ms0", "row": 0, "col": 0, "raw": 1100},
        {"kind": "scale", "map": "fuel_tps_bank0_cyl2_ms1", "pct": 10.0},
        {"kind": "scale", "map": "injector_balance_ms0", "pct": 15.0},
        {"kind": "offset", "map": "ign_cyl1_bank_hi_ms0", "delta_raw": -5},
        {"kind": "offset", "map": "ign_fallback_cyl4_ms1", "delta_raw": 4},
        {"kind": "rev_limit", "map": "rev_limit_main_ms0", "resume_rpm": 12250, "cut_rpm": 12350},
        {"kind": "scalar", "map": "rev_limit_ign_offset_ms0", "raw": 1500},
        {"kind": "scalar", "map": "rev_limit_guard2_ms0", "raw": 12350},
        {"kind": "scalar", "map": "speed_limit_enable_ms0", "raw": 0xFFFF},
        {"kind": "scalar", "map": "top_speed_rpm_start_ms0", "raw": 0xFFFF},
    ])
    assert sc57.verify_image(res.output_bytes).ok
    assert res.checksum_offset == 0x3FFFC
    ins = sc57.inspect_image(res.output_bytes, "/tmp/out.bin")
    by_n = {m["name"]: m for m in ins["maps"]}
    assert by_n["injector_balance_ms0"]["raw_range"] == [256, 256]
    assert by_n["speed_limit_enable_ms0"]["disabled"] is True
    assert by_n["speed_limit_enable_ms0"]["value_kmh"] is None
    assert by_n["top_speed_rpm_start_ms0"]["disabled"] is True

    # Re-enable from 0xFFFF on F21
    f21 = _make_synthetic("38770-MEL-F21", speed_gate=0xFFFF, top_speed_rpm=0xFFFF)
    res_f = sc57.apply_edits(f21, [
        {"kind": "scalar", "map": "speed_limit_enable_ms0", "raw": 4592},
        {"kind": "scalar", "map": "top_speed_rpm_cut_ms0", "raw": 12200},
    ])
    ins_f = sc57.inspect_image(res_f.output_bytes, "/tmp/f.bin")
    by_f = {m["name"]: m for m in ins_f["maps"]}
    assert by_f["speed_limit_enable_ms0"]["value_kmh"] == 287.0
    assert by_f["speed_limit_enable_ms0"]["disabled"] is False

    # Bound rejections
    bad_edits = [
        [{"kind": "scale", "map": "fuel_map_cyl1_ms0", "pct": 16.0}],
        [{"kind": "scale", "map": "ign_cyl1_bank_hi_ms0", "pct": 1.0}],
        [{"kind": "offset", "map": "ign_cyl1_bank_hi_ms0", "delta_raw": 13}],
        [{"kind": "offset", "map": "fuel_map_cyl1_ms0", "delta_raw": 1}],
        [{"kind": "cell", "map": "injector_balance_ms0", "row": 0, "col": 0, "raw": 257}],
        [{"kind": "cell", "map": "fuel_map_cyl1_ms0", "row": 35, "col": 0, "raw": 1000}],
        [{"kind": "cell", "map": "fuel_map_cyl1_ms0", "row": 0, "col": 0, "raw": 1500}],
        [{"kind": "rev_limit", "map": "rev_limit_main_ms0", "resume_rpm": 12100, "cut_rpm": 12120}],
        [{"kind": "rev_limit", "map": "rev_limit_main_ms0", "resume_rpm": 14000, "cut_rpm": 14100}],
        [{"kind": "rev_limit", "map": "rev_limit_main_ms0", "resume_rpm": 5000, "cut_rpm": 5100}],
        [{"kind": "scalar", "map": "rev_limit_ign_offset_ms0", "raw": 50}],
        [{"kind": "scalar", "map": "rev_limit_ign_offset_ms0", "raw": 3500}],
        [{"kind": "scalar", "map": "rev_limit_guard1_ms0", "raw": 0xFFFF}],
        [{"kind": "scalar", "map": "speed_limit_enable_ms0", "raw": 1000}],
        [{"kind": "scalar", "map": "speed_limit_enable_ms0", "raw": 2000}],
        [{"kind": "bogus", "map": "fuel_map_cyl1_ms0"}],
        [{"kind": "cell", "map": "fuel_map_cyl1_ms0", "row": 0, "col": 0, "raw": 1001, "x": 1}],
        [
            {"kind": "cell", "map": "fuel_map_cyl1_ms0", "row": 0, "col": 0, "raw": 1001},
            {"kind": "scale", "map": "fuel_map_cyl1_ms0", "pct": 1.0},
        ],
    ]
    for ed in bad_edits:
        with pytest.raises(sc57.HondaKeihinSc57Error):
            sc57.apply_edits(base, ed)

    # SHA-256 mismatch rejected
    with pytest.raises(sc57.HondaKeihinSc57Error, match="SHA-256"):
        sc57.apply_edits(base, [], expected_source_sha256="0" * 64)


@pytest.mark.parametrize("part,exp_tbl,exp_const,map_ax,tps_ax", [
    ("38770-MEL-643", 54, 16, "0x34AAE", "0x2F158"),
    ("38770-MEL-A22", 48, 14, "0x34A1E", "0x30C20"),
])
def test_xdf_export_parses_and_fixes_axes(
    part: str, exp_tbl: int, exp_const: int, map_ax: str, tps_ax: str
):
    raw = _make_synthetic(part)
    xml = sc57.export_xdf(raw)
    root = ET.fromstring(xml)
    tables = root.findall("XDFTABLE")
    consts = root.findall("XDFCONSTANT")
    assert len(tables) == exp_tbl
    assert len(consts) == exp_const
    assert len(XdfFile.from_string(xml).tables) == exp_tbl
    by_t = {t.findtext("title"): t for t in tables}
    assert by_t["fuel_map_cyl1_ms0"].find("XDFAXIS[@id='x']/EMBEDDEDDATA").attrib["mmedaddress"] == map_ax
    assert by_t["ign_cyl1_bank_hi_ms0"].find("XDFAXIS[@id='x']/EMBEDDEDDATA").attrib["mmedaddress"] == tps_ax
    assert by_t["injector_balance_ms0"].find("XDFAXIS[@id='z']/max").text == "256"
    # No duplicate titles and no immobilizer flag
    assert len(by_t) == exp_tbl
    assert root.findall("XDFFLAG") == []


def test_tune_cli_and_api_round_trip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.setenv("GUZZIONBOARD_DATA_DIR", str(tmp_path / "data"))
    src = tmp_path / "sc57_a22.bin"
    raw = _make_synthetic("38770-MEL-A22")
    src.write_bytes(raw)
    src_sha = hashlib.sha256(raw).hexdigest()

    # Relative path rejected
    with pytest.raises(ValueError):
        sc57t.verify_honda_keihin_sc57("relative.bin")

    # API inspect / verify / preview / build / export-xdf
    api = Api.__new__(Api)
    code, v = api.post_tools_honda_keihin_sc57({"action": "verify", "path": str(src)})
    assert code == 200 and v["verification"]["ok"] is True

    code, ins = api.post_tools_honda_keihin_sc57({
        "action": "inspect", "path": str(src), "map": "rev_limit_main_ms0",
    })
    assert code == 200 and ins["selected_map"] == "rev_limit_main_ms0"

    edits = [{"kind": "rev_limit", "map": "rev_limit_main_ms0", "resume_rpm": 12500, "cut_rpm": 12600}]
    code, prev = api.post_tools_honda_keihin_sc57({
        "action": "preview", "path": str(src), "edits": edits,
        "expected_source_sha256": src_sha,
    })
    assert code == 200 and prev["writes_file"] is False and prev["changed_cells"] == 2

    # Wrong confirm rejected
    code, _ = api.post_tools_honda_keihin_sc57({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": src_sha, "expected_output_sha256": prev["output_sha256"],
        "confirm": "NO",
    })
    assert code == 400

    # Valid confirmed build writes 0600 bin + json
    code, built = api.post_tools_honda_keihin_sc57({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": src_sha, "expected_output_sha256": prev["output_sha256"],
        "confirm": sc57t.CONFIRM_BUILD,
    })
    assert code == 200 and built["writes_file"] is True
    out_p = Path(built["output_path"])
    assert out_p.is_file() and Path(built["manifest_path"]).is_file()
    assert stat.S_IMODE(os.stat(out_p).st_mode) == 0o600
    assert hashlib.sha256(out_p.read_bytes()).hexdigest() == prev["output_sha256"]

    code, xdf_res = api.post_tools_honda_keihin_sc57({"action": "export-xdf", "path": str(src)})
    assert code == 200 and Path(xdf_res["xdf_path"]).is_file()

    # Unknown action / extra field / bad bool / bad body
    assert api.post_tools_honda_keihin_sc57({"action": "nope"})[0] == 400
    assert api.post_tools_honda_keihin_sc57({"action": "verify", "path": str(src), "z": 1})[0] == 400
    assert api.post_tools_honda_keihin_sc57({
        "action": "preview", "path": str(src), "edits": [], "allow_checksum_repair": "yes",
    })[0] == 400
    assert api.post_tools_honda_keihin_sc57("bad")[0] == 400  # type: ignore[arg-type]

    # Refuses overwriting source in place
    with pytest.raises(ValueError, match="in place"):
        sc57t.write_honda_keihin_sc57_file(str(src), str(src), edits)

    # CLI verify / inspect / build / export-xdf
    assert cli_main(["honda-keihin-sc57", "verify", str(src)]) == 0
    assert json.loads(capsys.readouterr().out)["verification"]["ok"] is True

    assert cli_main(["honda-keihin-sc57", "inspect", str(src), "--text"]) == 0
    assert "38770-MEL-A22" in capsys.readouterr().out

    cli_out = tmp_path / "cli_out.bin"
    cli_man = tmp_path / "cli_out.json"
    assert cli_main([
        "honda-keihin-sc57", "build", str(src),
        "--edits", json.dumps(edits), "--out", str(cli_out), "--manifest", str(cli_man),
    ]) == 0
    assert cli_out.is_file() and cli_man.is_file()
    capsys.readouterr()

    cli_xdf = tmp_path / "cli_out.xdf"
    assert cli_main(["honda-keihin-sc57", "export-xdf", str(src), "--out", str(cli_xdf)]) == 0
    assert cli_xdf.is_file()
