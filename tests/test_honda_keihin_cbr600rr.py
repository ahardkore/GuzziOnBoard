"""Tests for the clean-room Honda Keihin CBR600RR (PC37/PC40) offline editor."""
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
from guzzionboard import honda_keihin_cbr600rr as cbr
from guzzionboard import honda_keihin_cbr600rr_tune as cbrt
from guzzionboard.__main__ import main as cli_main
from guzzionboard.maps import XdfFile
from guzzionboard.server import Api


def _make_synthetic(
    part: str,
    *,
    rev_main: tuple[int, int] = (15300, 15500),
    speed_gate: int = 4304,
    top_speed_rpm: int = 15100,
    fuel_val: int = 1000,
    staging_val: int = 230,
    ign8_val: int = 80,
    ign16_val: int = 400,
    bypass_byte: int = 0x71,
) -> bytes:
    prof = next(p for p in cbr.PROFILES if p.part_number == part)
    rev = prof.revision
    buf = bytearray(b"\x00" * cbr.FLASH_SIZE)

    struct.pack_into(">I", buf, 0, rev.reset_vec0)
    buf[rev.mikrth_offset : rev.mikrth_offset + 6] = cbr.MIKRTH_MARKER
    buf[rev.ecm_id_offset : rev.ecm_id_offset + 5] = prof.ecm_id_raw
    buf[rev.ecm_id_offset + 5 : rev.ecm_id_offset + 12] = cbr.ECMID_SUFFIX

    buf[rev.bypass_offset] = bypass_byte
    pre_sw = b"\x00\x00" if rev.pre_sw_zero else prof.ecm_id_raw[3:5]
    buf[rev.pre_sw_offset : rev.pre_sw_offset + 2] = pre_sw
    buf[rev.sw_id_offset : rev.sw_id_offset + 8] = prof.sw_id_raw
    pad_len = rev.checksum_offset - rev.post_sw_pad_offset
    buf[rev.post_sw_pad_offset : rev.checksum_offset] = b"\xff" * pad_len
    buf[rev.checksum_offset + 1 : cbr.FLASH_SIZE] = rev.tail_suffix

    for pc, target in rev.xrefs:
        struct.pack_into(">I", buf, pc, 0xE0000000 | (target & 0xFFFFFF))
    for off, word in rev.code_words:
        struct.pack_into(">I", buf, off, word)
    for pt in rev.ptr_tables:
        struct.pack_into(f">{len(pt.expected)}I", buf, pt.address, *pt.expected)

    buf[rev.ign_thresh_offset : rev.ign_thresh_offset + rev.ign_thresh_len] = bytes(
        prof.ign_thresh_expected
    )
    if rev.ign_thresh_ms1_offset is not None and prof.ign_thresh_ms1_expected is not None:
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
            fmt = f">{spec.cells}{'B' if spec.elem_bytes == 1 else 'H'}"
            struct.pack_into(fmt, buf, spec.z_address, *([staging_val] * spec.cells))
        elif spec.category in ("ign", "ign_fallback"):
            if spec.elem_bytes == 1:
                buf[spec.z_address : spec.z_address + spec.cells] = bytes([ign8_val] * spec.cells)
            else:
                struct.pack_into(
                    f">{spec.cells}H", buf, spec.z_address, *([ign16_val] * spec.cells)
                )
        elif spec.category == "rev_limit_pair":
            if rev.code_rev in ("mjc", "n1a") and spec.map_set == "ms1":
                struct.pack_into(">HH", buf, spec.z_address, 16000, 16032)
            elif rev.code_rev == "n1a" and spec.map_set == "ms0":
                struct.pack_into(">HH", buf, spec.z_address, 15900, 16000)
            elif "ign_cut" in spec.name:
                struct.pack_into(">HH", buf, spec.z_address, 15900, 16000)
            else:
                struct.pack_into(">HH", buf, spec.z_address, *rev_main)
        elif spec.category == "rev_limit_offset":
            if rev.code_rev in ("mjc", "n1a") and spec.map_set == "ms1":
                off_v = 2000
            elif rev.code_rev == "n1a":
                off_v = 100
            else:
                off_v = 500
            struct.pack_into(">H", buf, spec.z_address, off_v)
        elif spec.category == "rev_limit_scalar":
            struct.pack_into(">H", buf, spec.z_address, rev_main[1])
        elif spec.category == "speed_limit_scalar":
            struct.pack_into(">H", buf, spec.z_address, speed_gate)
        elif spec.category == "top_speed_rpm_scalar":
            struct.pack_into(">H", buf, spec.z_address, top_speed_rpm)

    # Set bootloader scratch byte to match expected bootloader byte sum (0x5E, 0xD4, or 0x00)
    cur = sum(buf[: rev.boot_end - 1]) & 0xFF
    buf[rev.boot_end - 1] = (rev.expected_boot_sum - cur) & 0xFF
    assert sum(buf[: rev.boot_end]) & 0xFF == rev.expected_boot_sum
    return eic.repair_honda_keihin(bytes(buf))


def test_profile_registry_and_entry_counts():
    assert len(cbr.PROFILES) == 9
    counts = {p.revision.code_rev: len(p.revision.maps) for p in cbr.PROFILES}
    assert counts == {"mee_0304": 64, "mee_0506": 68, "mfj": 62, "mjc": 43, "n1a": 37}
    for p in cbr.PROFILES:
        assert len(p.reference_sha256) == 64
        assert len(p.reference_md5) == 32


@pytest.mark.parametrize("part", [p.part_number for p in cbr.PROFILES])
def test_all_eight_synthetic_profiles_verify_and_inspect(part: str):
    raw = _make_synthetic(part)
    rep = cbr.verify_image(raw)
    assert rep.ok and rep.layout_ok and rep.checksum_ok and rep.boot_ok and rep.bypass_ok
    assert rep.editable and rep.repairable and rep.full_sum == 0
    info = cbr.inspect_image(raw, f"/tmp/{part}.bin", map_name="fuel_map_cyl1_ms0")
    assert info["writes_file"] is False
    assert info["flash_ready"] is False
    assert info["hardware_tested"] is False
    expected_rows = 35 if rep.code_rev in ("mee_0304", "mee_0506") else 38
    sel = next(m for m in info["maps"] if m["name"] == "fuel_map_cyl1_ms0")
    assert len(sel["grid"]) == expected_rows and len(sel["grid"][0]) == 25
    assert "offline" in cbr.format_report(info).lower()


@pytest.mark.parametrize("part,cs_off,layout,byp_off", [
    ("38770-MEE-612", 0x3FFE0, "tail-end-32-ff", 0x21004),
    ("38770-MEE-F02", 0x3FFFC, "tail-end-4-ff", 0x3FF44),
    ("38770-MFJ-A02", 0x3FFF8, "tail-end-8-aaaa", 0x3FF44),
    ("38770-MJC-A01", 0x3FFF8, "tail-end-8-ff", 0x3FF44),
    ("38770-N1A-D11", 0x3FFF8, "tail-end-8-ff", 0x3FF44),
])
def test_envelope_boot_bypass_and_structural_rejections(
    part: str, cs_off: int, layout: str, byp_off: int
):
    prof = next(p for p in cbr.PROFILES if p.part_number == part)
    rev = prof.revision
    base = _make_synthetic(part)
    assert not cbr.verify_image(base[:-1]).ok
    assert cbr.verify_image(base).checksum_layout == layout

    # Boot tamper refused (not repairable) even when total image sum is kept 0
    b = bytearray(base)
    b[0x100] ^= 0x01
    b[cs_off] = (b[cs_off] - 1) & 0xFF
    rb = cbr.verify_image(bytes(b))
    assert not rb.ok and not rb.boot_ok and not rb.repairable
    with pytest.raises(cbr.HondaKeihinCbr600rrError, match="bootloader"):
        cbr.apply_edits(bytes(b), [], allow_checksum_repair=True)

    # Bypass bit 7 refused at layout-specific offset (0x21004 on mee_0304, 0x3FF44 otherwise)
    byp = _make_synthetic(part, bypass_byte=0xF1)
    assert byp[byp_off] == 0xF1
    rby = cbr.verify_image(byp)
    assert not rby.ok and not rby.bypass_ok and not rby.repairable

    muts = [
        ("vec0", lambda x: struct.pack_into(">I", x, 0, 0xDEADBEEF)),
        ("sw", lambda x: x.__setitem__(slice(rev.sw_id_offset, rev.sw_id_offset + 8), b"BADSW00 ")),
        ("pad", lambda x: x.__setitem__(rev.post_sw_pad_offset, 0x00)),
        ("tail", lambda x: x.__setitem__(cbr.FLASH_SIZE - 1, 0x00)),
        ("pre_sw", lambda x: x.__setitem__(rev.pre_sw_offset, 0x99)),
        ("ecm_unk", lambda x: x.__setitem__(rev.ecm_id_offset + 4, 0x77)),
        ("mikrth", lambda x: x.__setitem__(rev.mikrth_offset, ord("X"))),
        ("ecm_suf", lambda x: x.__setitem__(rev.ecm_id_offset + 6, ord("Z"))),
        ("xref", lambda x: x.__setitem__(rev.xrefs[0][0], 0x00)),
        ("code_word", lambda x: x.__setitem__(rev.code_words[0][0], 0x00)),
        ("ptr", lambda x: x.__setitem__(rev.ptr_table_offset, 0x99)),
        ("thr", lambda x: x.__setitem__(rev.ign_thresh_offset, 9)),
        ("axis", lambda x: struct.pack_into(">H", x, rev.axes[0].address + 2, 0)),
    ]
    if rev.ign_thresh_ms1_offset is not None:
        muts.append(("thr_ms1", lambda x: x.__setitem__(rev.ign_thresh_ms1_offset, 9)))
    for mut_name, mut_fn in muts:
        m = bytearray(base)
        mut_fn(m)
        rm = cbr.verify_image(bytes(m))
        assert not rm.ok and not rm.layout_ok, f"{part} {mut_name}"


def test_edits_clamps_bounds_and_checksum_repair():
    # mee_0506: stale checksum + u16be staging clamp 256 + dual TPS bank + 0xFFFF disable
    base = _make_synthetic("38770-MEE-F02", rev_main=(15100, 15300), staging_val=230)
    stale = bytearray(base)
    stale[0x30000] ^= 0x05
    rs = cbr.verify_image(bytes(stale))
    assert not rs.ok and rs.layout_ok and rs.repairable and not rs.checksum_ok
    with pytest.raises(cbr.HondaKeihinCbr600rrError, match="allow_checksum_repair"):
        cbr.apply_edits(bytes(stale), [])
    repaired = cbr.apply_edits(bytes(stale), [], allow_checksum_repair=True)
    assert cbr.verify_image(repaired.output_bytes).ok and repaired.changed_bytes == 1

    res = cbr.apply_edits(base, [
        {"kind": "cell", "map": "fuel_map_cyl1_ms0", "row": 0, "col": 0, "raw": 1100},
        {"kind": "scale", "map": "fuel_tps_bank0_cyl2_ms1", "pct": 10.0},
        {"kind": "scale", "map": "injector_balance_ms0", "pct": 15.0},
        {"kind": "offset", "map": "ign_cyl1_bank_hi_ms0", "delta_raw": -5},
        {"kind": "rev_limit", "map": "rev_limit_main_ms0", "resume_rpm": 15300, "cut_rpm": 15500},
        {"kind": "scalar", "map": "rev_limit_ign_offset_ms0", "raw": 800},
        {"kind": "scalar", "map": "rev_limit_guard1_ms0", "raw": 15500},
        {"kind": "scalar", "map": "speed_limit_enable_ms0", "raw": 0xFFFF},
        {"kind": "scalar", "map": "top_speed_rpm_cut_ms0", "raw": 0xFFFF},
    ])
    assert cbr.verify_image(res.output_bytes).ok and res.checksum_offset == 0x3FFFC
    by_n = {m["name"]: m for m in cbr.inspect_image(res.output_bytes, "/tmp/o.bin")["maps"]}
    assert by_n["injector_balance_ms0"]["raw_range"] == [256, 256]
    assert by_n["speed_limit_enable_ms0"]["disabled"] is True

    # mjc: u8 staging clamp 255 + u16be shared ign offset +48 clamped 1024 + MS1 32-RPM hyst
    mjc = _make_synthetic("38770-MJC-A01", staging_val=230, ign16_val=1000)
    res_m = cbr.apply_edits(mjc, [
        {"kind": "scale", "map": "injector_balance_ms0", "pct": 15.0},
        {"kind": "offset", "map": "ign_cyl1_bank_hi", "delta_raw": 48},
        {"kind": "rev_limit", "map": "rev_limit_main_ms1", "resume_rpm": 15300, "cut_rpm": 15332},
        {"kind": "rev_limit", "map": "rev_limit_aux_cut", "resume_rpm": 15500, "cut_rpm": 15700},
        {"kind": "scalar", "map": "rev_limit_ign_offset_ms1", "raw": 500},
        {"kind": "scalar", "map": "speed_limit_enable", "raw": 4800},
    ])
    assert cbr.verify_image(res_m.output_bytes).ok and res_m.checksum_offset == 0x3FFF8
    by_m = {m["name"]: m for m in cbr.inspect_image(res_m.output_bytes, "/tmp/m.bin")["maps"]}
    assert by_m["injector_balance_ms0"]["raw_range"] == [255, 255]
    assert by_m["ign_cyl1_bank_hi"]["raw_range"] == [1024, 1024]
    assert by_m["speed_limit_enable"]["value_kmh"] == 300.0
    assert by_m["rev_limit_main_ms1"]["cut_raw"] == 15332

    # mee_0304: 18000 RPM stock top-speed cut + ign_cut pair + re-enable from 0xFFFF
    mee = _make_synthetic("38770-MEE-612", top_speed_rpm=18000, speed_gate=0xFFFF)
    res_e = cbr.apply_edits(mee, [
        {"kind": "rev_limit", "map": "rev_limit_ign_cut_ms0", "resume_rpm": 16100, "cut_rpm": 16200},
        {"kind": "scalar", "map": "top_speed_rpm_cut_ms0", "raw": 15100},
        {"kind": "scalar", "map": "top_speed_rpm_arm_ms0", "raw": 0xFFFF},
        {"kind": "scalar", "map": "speed_limit_enable_ms0", "raw": 4400},
    ])
    assert cbr.verify_image(res_e.output_bytes).ok and res_e.checksum_offset == 0x3FFE0

    # Rejections
    bad = [
        (base, [{"kind": "scale", "map": "fuel_map_cyl1_ms0", "pct": 16.0}]),
        (base, [{"kind": "scale", "map": "ign_cyl1_bank_hi_ms0", "pct": 1.0}]),
        (base, [{"kind": "offset", "map": "ign_cyl1_bank_hi_ms0", "delta_raw": 13}]),
        (base, [{"kind": "offset", "map": "fuel_map_cyl1_ms0", "delta_raw": 1}]),
        (base, [{"kind": "cell", "map": "injector_balance_ms0", "row": 0, "col": 0, "raw": 257}]),
        (mjc, [{"kind": "cell", "map": "injector_balance_ms0", "row": 0, "col": 0, "raw": 256}]),
        (mjc, [{"kind": "offset", "map": "ign_cyl1_bank_hi", "delta_raw": 49}]),
        (base, [{"kind": "cell", "map": "fuel_map_cyl1_ms0", "row": 35, "col": 0, "raw": 1000}]),
        (base, [{"kind": "cell", "map": "fuel_map_cyl1_ms0", "row": 0, "col": 0, "raw": 1500}]),
        (base, [{"kind": "rev_limit", "map": "rev_limit_main_ms0", "resume_rpm": 15200, "cut_rpm": 15220}]),
        (base, [{"kind": "rev_limit", "map": "rev_limit_main_ms0", "resume_rpm": 17000, "cut_rpm": 17100}]),
        (base, [{"kind": "scalar", "map": "rev_limit_ign_offset_ms0", "raw": 50}]),
        (base, [{"kind": "scalar", "map": "rev_limit_ign_offset_ms0", "raw": 2000}]),
        (base, [{"kind": "scalar", "map": "rev_limit_guard1_ms0", "raw": 0xFFFF}]),
        (base, [{"kind": "scalar", "map": "speed_limit_enable_ms0", "raw": 1000}]),
        (base, [{"kind": "bogus", "map": "fuel_map_cyl1_ms0"}]),
        (base, [
            {"kind": "cell", "map": "fuel_map_cyl1_ms0", "row": 0, "col": 0, "raw": 1001},
            {"kind": "scale", "map": "fuel_map_cyl1_ms0", "pct": 1.0},
        ]),
    ]
    for img, ed in bad:
        with pytest.raises(cbr.HondaKeihinCbr600rrError):
            cbr.apply_edits(img, ed)

    with pytest.raises(cbr.HondaKeihinCbr600rrError, match="SHA-256"):
        cbr.apply_edits(base, [], expected_source_sha256="0" * 64)


@pytest.mark.parametrize("part,exp_tbl,exp_const,map_ax,tps_ax,ign_name,stg_max", [
    ("38770-MEE-612", 48, 16, "0x2AC9A", "0x26E84", "ign_cyl1_bank_hi_ms0", "256"),
    ("38770-MEE-F02", 54, 14, "0x34876", "0x2EF08", "ign_cyl1_bank_hi_ms0", "256"),
    ("38770-MFJ-A02", 48, 14, "0x3381E", "0x2FC40", "ign_cyl1_bank_hi_ms0", "255"),
    ("38770-MJC-A01", 35, 8, "0x37E42", "0x2E160", "ign_cyl1_bank_hi", "255"),
    ("38770-N1A-D11", 33, 4, "0x376D6", "0x2E160", "ign_cyl1_bank_hi", "255"),
])
def test_xdf_export_parses_all_four_layouts(
    part: str, exp_tbl: int, exp_const: int, map_ax: str, tps_ax: str, ign_name: str, stg_max: str
):
    xml = cbr.export_xdf(_make_synthetic(part))
    root = ET.fromstring(xml)
    tables = root.findall("XDFTABLE")
    consts = root.findall("XDFCONSTANT")
    assert len(tables) == exp_tbl and len(consts) == exp_const
    assert len(XdfFile.from_string(xml).tables) == exp_tbl
    by_t = {t.findtext("title"): t for t in tables}
    assert len(by_t) == exp_tbl
    assert by_t["fuel_map_cyl1_ms0"].find("XDFAXIS[@id='x']/EMBEDDEDDATA").attrib["mmedaddress"] == map_ax
    assert by_t[ign_name].find("XDFAXIS[@id='x']/EMBEDDEDDATA").attrib["mmedaddress"] == tps_ax
    assert by_t["injector_balance_ms0"].find("XDFAXIS[@id='z']/max").text == stg_max
    assert root.findall("XDFFLAG") == []


def test_tune_cli_and_api_round_trip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.setenv("GUZZIONBOARD_DATA_DIR", str(tmp_path / "data"))
    src = tmp_path / "mfj_a02.bin"
    raw = _make_synthetic("38770-MFJ-A02")
    src.write_bytes(raw)
    src_sha = hashlib.sha256(raw).hexdigest()

    with pytest.raises(ValueError):
        cbrt.verify_honda_keihin_cbr600rr("relative.bin")

    api = Api.__new__(Api)
    code, v = api.post_tools_honda_keihin_cbr600rr({"action": "verify", "path": str(src)})
    assert code == 200 and v["verification"]["ok"] is True

    code, ins = api.post_tools_honda_keihin_cbr600rr({
        "action": "inspect", "path": str(src), "map": "rev_limit_main_ms0",
    })
    assert code == 200 and ins["selected_map"] == "rev_limit_main_ms0"

    edits = [{"kind": "rev_limit", "map": "rev_limit_main_ms0", "resume_rpm": 15400, "cut_rpm": 15600}]
    code, prev = api.post_tools_honda_keihin_cbr600rr({
        "action": "preview", "path": str(src), "edits": edits,
        "expected_source_sha256": src_sha,
    })
    assert code == 200 and prev["writes_file"] is False and prev["changed_cells"] == 2

    code, _ = api.post_tools_honda_keihin_cbr600rr({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": src_sha, "expected_output_sha256": prev["output_sha256"],
        "confirm": "NO",
    })
    assert code == 400

    code, built = api.post_tools_honda_keihin_cbr600rr({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": src_sha, "expected_output_sha256": prev["output_sha256"],
        "confirm": cbrt.CONFIRM_BUILD,
    })
    assert code == 200 and built["writes_file"] is True
    out_p = Path(built["output_path"])
    assert out_p.is_file() and Path(built["manifest_path"]).is_file()
    assert stat.S_IMODE(os.stat(out_p).st_mode) == 0o600
    assert hashlib.sha256(out_p.read_bytes()).hexdigest() == prev["output_sha256"]

    code, xdf_res = api.post_tools_honda_keihin_cbr600rr({"action": "export-xdf", "path": str(src)})
    assert code == 200 and Path(xdf_res["xdf_path"]).is_file()

    assert api.post_tools_honda_keihin_cbr600rr({"action": "nope"})[0] == 400
    assert api.post_tools_honda_keihin_cbr600rr({"action": "verify", "path": str(src), "z": 1})[0] == 400
    assert api.post_tools_honda_keihin_cbr600rr({
        "action": "preview", "path": str(src), "edits": [], "allow_checksum_repair": "yes",
    })[0] == 400
    assert api.post_tools_honda_keihin_cbr600rr("bad")[0] == 400  # type: ignore[arg-type]

    with pytest.raises(ValueError, match="in place"):
        cbrt.write_honda_keihin_cbr600rr_file(str(src), str(src), edits)

    assert cli_main(["honda-keihin-cbr600rr", "verify", str(src)]) == 0
    assert json.loads(capsys.readouterr().out)["verification"]["ok"] is True

    assert cli_main(["honda-keihin-cbr600rr", "inspect", str(src), "--text"]) == 0
    assert "38770-MFJ-A02" in capsys.readouterr().out

    cli_out = tmp_path / "cli_out.bin"
    cli_man = tmp_path / "cli_out.json"
    assert cli_main([
        "honda-keihin-cbr600rr", "build", str(src),
        "--edits", json.dumps(edits), "--out", str(cli_out), "--manifest", str(cli_man),
    ]) == 0
    assert cli_out.is_file() and cli_man.is_file()
    capsys.readouterr()

    cli_xdf = tmp_path / "cli_out.xdf"
    assert cli_main(["honda-keihin-cbr600rr", "export-xdf", str(src), "--out", str(cli_xdf)]) == 0
    assert cli_xdf.is_file()
