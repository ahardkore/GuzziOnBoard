"""Tests for the clean-room Honda Keihin CBR1000RR SC59 (MFL/MGP) offline editor."""
from __future__ import annotations

import hashlib
import json
import os
import struct
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from guzzionboard import ecu_image_checksums as eic
from guzzionboard import honda_keihin_sc59 as sc59
from guzzionboard import honda_keihin_sc59_tune as sc59t
from guzzionboard.__main__ import main as cli_main
from guzzionboard.maps import XdfFile
from guzzionboard.server import Api


def _make_synthetic(
    part: str,
    *,
    rev_main: tuple[int, int] = (13300, 13400),
    rev_neutral: tuple[int, int] = (13000, 13000),
    speed: tuple[int, int, int] = (4720, 4720, 4720),
    ign_val: int | None = None,
    fuel_val: int = 1000,
    bypass_byte: int = 0x71,
    ecm_override: bytes | None = None,
) -> bytes:
    prof = next(p for p in sc59.PROFILES if p.part_number == part)
    rev = prof.revision
    buf = bytearray(b"\x00" * sc59.FLASH_SIZE)

    struct.pack_into(">I", buf, 0, sc59.RESET_VEC0)
    if rev.boot_prefix_offset is not None:
        buf[rev.boot_prefix_offset : rev.boot_prefix_offset + len(rev.boot_prefix)] = (
            rev.boot_prefix
        )

    buf[rev.mikrth_offset : rev.mikrth_offset + 6] = sc59.MIKRTH_MARKER
    ecm = ecm_override if ecm_override is not None else prof.ecm_id_raw
    buf[rev.ecm_id_offset : rev.ecm_id_offset + 5] = ecm
    buf[rev.ecm_id_offset + 5 : rev.ecm_id_offset + 12] = sc59.ECMID_SUFFIX

    buf[sc59.BYPASS_OFFSET] = bypass_byte
    pre_sw = prof.ecm_id_raw[3:5] if rev.pre_sw_is_ecmid_tail else b"\x00\x00"
    buf[sc59.PRE_SW_OFFSET : sc59.PRE_SW_OFFSET + 2] = pre_sw
    buf[sc59.SW_ID_OFFSET : sc59.SW_ID_OFFSET + 8] = prof.sw_id_raw
    buf[sc59.TAIL_PREFIX_OFFSET : sc59.TAIL_PREFIX_OFFSET + 8] = sc59.TAIL_PREFIX
    buf[sc59.TAIL_SUFFIX_OFFSET : sc59.TAIL_SUFFIX_OFFSET + 7] = rev.tail_suffix

    for pc, target in rev.xrefs:
        struct.pack_into(">I", buf, pc, 0xE0000000 | (target & 0xFFFFFF))
    for pt in rev.ptr_tables:
        struct.pack_into(f">{len(pt.expected)}I", buf, pt.address, *pt.expected)

    buf[rev.ign_thresh_offset : rev.ign_thresh_offset + rev.ign_thresh_len] = bytes(
        prof.ign_thresh_expected
    )
    if rev.ign_thresh_mirror_offset is not None:
        buf[rev.ign_thresh_mirror_offset : rev.ign_thresh_mirror_offset + rev.ign_thresh_len] = (
            bytes(prof.ign_thresh_expected)
        )
    if rev.ign_override_u16_offset is not None and prof.ign_override_expected is not None:
        struct.pack_into(">H", buf, rev.ign_override_u16_offset, prof.ign_override_expected)

    for ax in rev.axes:
        step = 10 if ax.elem_bytes == 1 else 100
        vals = [step * i for i in range(ax.count)]
        fmt = f">{ax.count}{'B' if ax.elem_bytes == 1 else 'H'}"
        struct.pack_into(fmt, buf, ax.address, *vals)

    for spec in rev.maps:
        if spec.category in ("fuel_map", "fuel_tps"):
            struct.pack_into(f">{spec.cells}H", buf, spec.z_address, *([fuel_val] * spec.cells))
        elif spec.category == "injector_balance":
            buf[spec.z_address : spec.z_address + spec.cells] = bytes([100] * spec.cells)
        elif spec.category in ("ign", "ign_fallback"):
            if spec.elem_bytes == 1:
                iv = 80 if ign_val is None else ign_val
                buf[spec.z_address : spec.z_address + spec.cells] = bytes([iv] * spec.cells)
            else:
                iv = 400 if ign_val is None else ign_val
                struct.pack_into(f">{spec.cells}H", buf, spec.z_address, *([iv] * spec.cells))
        elif spec.category == "rev_limit_pair":
            struct.pack_into(">HH", buf, spec.z_address, *rev_main)
        elif spec.category == "rev_limit_ms1_pair":
            struct.pack_into(">HH", buf, spec.z_address, 16000, 16032)
        elif spec.category == "rev_limit_neutral_pair":
            struct.pack_into(">HH", buf, spec.z_address, *rev_neutral)
        elif spec.category == "rev_limit_offset":
            off_v = 2000 if (rev.code_rev == "mgp_r1" and spec.map_set == "ms1") else 500
            struct.pack_into(">H", buf, spec.z_address, off_v)
        elif spec.category == "rev_limit_scalar":
            struct.pack_into(">H", buf, spec.z_address, rev_main[1])
        elif spec.category == "speed_limit_triple":
            struct.pack_into(">3H", buf, spec.z_address, *speed)

    # Zero bootloader byte sum at a scratch byte inside bootloader
    buf[rev.boot_end - 1] = (-sum(buf[: rev.boot_end - 1])) & 0xFF
    assert sum(buf[: rev.boot_end]) & 0xFF == 0
    return eic.repair_honda_keihin(bytes(buf))


def test_profile_registry_and_entry_counts():
    assert len(sc59.PROFILES) == 23
    counts = {p.revision.code_rev: len(p.revision.maps) for p in sc59.PROFILES}
    assert counts == {"mfl_r1": 60, "mfl_r2": 60, "mgp_r1": 41, "mgp_r2": 30}
    for p in sc59.PROFILES:
        assert len(p.reference_sha256) == 64
        assert len(p.reference_md5) == 32


@pytest.mark.parametrize("part,expected_rev,expected_layout,expected_boot", [
    ("38770-MFL-A21", "mfl_r1", "tail-end-8-aaaa", 0x4000),
    ("38770-MFL-702", "mfl_r2", "tail-end-8-aaaa", 0x4000),
    ("38770-MGP-A01", "mgp_r1", "tail-end-8-ff", 0x6000),
    ("38770-MGP-A92", "mgp_r2", "tail-end-8-ff", 0x6000),
    ("38770-MGP-D62", "mgp_r2", "tail-end-8-ff", 0x6000),
])
def test_verify_and_inspect_all_revisions(part, expected_rev, expected_layout, expected_boot):
    raw = _make_synthetic(part)
    rep = sc59.verify_image(raw)
    assert rep.ok and rep.editable and rep.boot_ok and rep.app_ok and rep.bypass_ok
    assert rep.code_rev == expected_rev
    assert rep.checksum_layout == expected_layout
    assert rep.boot_end == expected_boot

    info = sc59.inspect_image(raw, f"/tmp/{part}.bin")
    assert info["profile"]["part_number"] == part
    assert info["flash_ready"] is False and info["hardware_tested"] is False
    if expected_rev == "mgp_r1":
        assert "ms1_note" in info["profile"]
    if expected_rev == "mgp_r2":
        assert info["profile"]["ign_tps_override"] == 252


def test_refuses_corrupted_mfl_631():
    raw = bytearray(_make_synthetic("38770-MFL-622", ecm_override=bytes.fromhex("01005e0801")))
    rep = sc59.verify_image(bytes(raw))
    assert not rep.ok and not rep.repairable
    assert rep.ecm_id == "01005E0801"
    assert "38770-MFL-631" in (rep.blocked_reason or "")
    assert "0x1C6C0" in (rep.blocked_reason or "")


def test_verify_rejection_guards():
    assert not sc59.verify_image(b"\x00" * 1024).ok

    base = _make_synthetic("38770-MGP-A01")

    # Non-zero boot sum: repair refused even with allow_checksum_repair
    bad_boot = bytearray(base)
    bad_boot[0x200] ^= 0x01
    rep = sc59.verify_image(bytes(bad_boot))
    assert not rep.ok and not rep.boot_ok and not rep.repairable and rep.layout_ok
    with pytest.raises(sc59.HondaKeihinSc59Error, match="bootloader"):
        sc59.apply_edits(bytes(bad_boot), [], allow_checksum_repair=True)

    # Bypass bit 7 set: refused
    bad_byp = _make_synthetic("38770-MFL-A21", bypass_byte=0xF1)
    rep_byp = sc59.verify_image(bad_byp)
    assert not rep_byp.ok and not rep_byp.bypass_ok and not rep_byp.repairable
    assert "bypass bit 7" in (rep_byp.blocked_reason or "")

    # Stale app sum: rejected without flag, repaired with allow_checksum_repair=True
    stale = bytearray(base)
    stale[sc59.CHECKSUM_OFFSET] ^= 0x11
    rep_st = sc59.verify_image(bytes(stale))
    assert not rep_st.ok and rep_st.layout_ok and rep_st.boot_ok and rep_st.repairable
    with pytest.raises(sc59.HondaKeihinSc59Error, match="allow_checksum_repair"):
        sc59.apply_edits(bytes(stale), [])
    fixed = sc59.apply_edits(bytes(stale), [], allow_checksum_repair=True)
    assert sc59.verify_image(fixed.output_bytes).ok
    assert fixed.output_bytes == base

    # Bad ld24 xref
    bad_xr = bytearray(base)
    struct.pack_into(">I", bad_xr, 0x11D30, 0xE0012345)
    assert not sc59.verify_image(bytes(bad_xr)).layout_ok

    # Bad pointer table
    bad_pt = bytearray(base)
    struct.pack_into(">I", bad_pt, 0x3EAEC, 0x0002E162)
    assert not sc59.verify_image(bytes(bad_pt)).layout_ok

    # Non-monotonic axis
    bad_ax = bytearray(base)
    struct.pack_into(">H", bad_ax, 0x2E160 + 4, 0)
    assert not sc59.verify_image(bytes(bad_ax)).layout_ok

    # MGP-rev2 ign threshold mismatch
    a92 = bytearray(_make_synthetic("38770-MGP-A92"))
    a92[0x3822C] = 4
    assert not sc59.verify_image(bytes(a92)).layout_ok

    # MFL MS1 ign threshold mismatch
    mfl = bytearray(_make_synthetic("38770-MFL-A21"))
    mfl[0x33171 + sc59.MFL_MS1_DELTA] = 5
    assert not sc59.verify_image(bytes(mfl)).layout_ok

    # MFL pre-SW byte mismatch
    mfl2 = bytearray(_make_synthetic("38770-MFL-A21"))
    mfl2[sc59.PRE_SW_OFFSET] ^= 0xFF
    assert not sc59.verify_image(bytes(mfl2)).layout_ok

    # MGP boot prefix mismatch
    bad_bp = bytearray(base)
    bad_bp[0x5FF2] ^= 0x01
    assert not sc59.verify_image(bytes(bad_bp)).layout_ok


def test_apply_edits_all_kinds_and_guards():
    raw_mfl = _make_synthetic(
        "38770-MFL-702",
        rev_main=(12300, 12400),
        rev_neutral=(6590, 6590),
        speed=(2752, 2816, 2864),
        bypass_byte=0x31,
    )
    res = sc59.apply_edits(raw_mfl, [
        {"kind": "scale", "map": "fuel_tps_cyl1_ms0", "pct": 5.0},
        {"kind": "cell", "map": "injector_balance_ms1", "row": 0, "col": 0, "raw": 115},
        {"kind": "offset", "map": "ign_cyl1_bank_hi_ms0", "delta_raw": -4},
        {"kind": "rev_limit", "map": "rev_limit_main_ms0", "resume_rpm": 13300, "cut_rpm": 13400},
        {"kind": "rev_limit", "map": "rev_limit_neutral_ms0", "resume_rpm": 7000, "cut_rpm": 7000},
        {"kind": "speed_limit", "map": "speed_limit_ms0", "release_raw": 4720, "enter_raw": 4720,
         "high_raw": 4720},
        {"kind": "scalar", "map": "rev_limit_ign_offset_ms0", "raw": 600},
        {"kind": "scalar", "map": "rev_limit_guard1_ms0", "raw": 13400},
    ])
    assert sc59.verify_image(res.output_bytes).ok
    assert res.checksum_layout == "tail-end-8-aaaa"
    assert res.output_bytes[:0x4000] == raw_mfl[:0x4000]
    assert struct.unpack_from(">H", res.output_bytes, 0x2DF8E)[0] == 1050
    assert res.output_bytes[0x3010D] == 76
    assert res.output_bytes[0x2FD57 + sc59.MFL_MS1_DELTA] == 115
    assert struct.unpack_from(">3H", res.output_bytes, 0x272C0) == (4720, 4720, 4720)

    # FR disabled sentinel 0xFFFF round-trip on MGP-F63
    raw_fr = _make_synthetic(
        "38770-MGP-F63",
        rev_main=(12200, 12300),
        rev_neutral=(65535, 65535),
        speed=(65535, 65535, 65535),
    )
    res_fr = sc59.apply_edits(raw_fr, [
        {"kind": "rev_limit", "map": "rev_limit_neutral", "resume_rpm": 13000, "cut_rpm": 13000},
        {"kind": "speed_limit", "map": "speed_limit", "release_raw": 4720, "enter_raw": 4720,
         "high_raw": 4720},
        {"kind": "offset", "map": "ign_cyl2_bank_mid", "delta_raw": 24},
    ])
    assert struct.unpack_from(">H", res_fr.output_bytes, 0x31D70 + 4 * sc59.IGN16_STRIDE)[0] == 424
    # Re-disable
    res_dis = sc59.apply_edits(res_fr.output_bytes, [
        {"kind": "rev_limit", "map": "rev_limit_neutral", "resume_rpm": 65535, "cut_rpm": 65535},
        {"kind": "speed_limit", "map": "speed_limit", "release_raw": 65535, "enter_raw": 65535,
         "high_raw": 65535},
    ])
    assert struct.unpack_from(">HH", res_dis.output_bytes, 0x24D32) == (65535, 65535)
    assert struct.unpack_from(">3H", res_dis.output_bytes, 0x24D2C) == (65535, 65535, 65535)

    # MGP-rev1 MS1 rev limit can be lowered from 16000/16032 to 13300/13400
    raw_a01 = _make_synthetic("38770-MGP-A01")
    res_ms1 = sc59.apply_edits(raw_a01, [
        {"kind": "rev_limit", "map": "rev_limit_main_ms1", "resume_rpm": 13300, "cut_rpm": 13400},
    ])
    assert struct.unpack_from(">HH", res_ms1.output_bytes, 0x29EB8) == (13300, 13400)

    # Guard rejections: overlap, >15%, >+-12 on u8 ign, >+-48 on u16 ign, inverted speed, small hyst
    with pytest.raises(sc59.HondaKeihinSc59Error, match="overlapping"):
        sc59.apply_edits(raw_mfl, [
            {"kind": "cell", "map": "fuel_tps_cyl1_ms0", "row": 0, "col": 0, "raw": 1005},
            {"kind": "scale", "map": "fuel_tps_cyl1_ms0", "pct": 1.0},
        ])
    with pytest.raises(sc59.HondaKeihinSc59Error, match="outside"):
        sc59.apply_edits(raw_mfl, [{"kind": "scale", "map": "fuel_tps_cyl1_ms0", "pct": 16.0}])
    with pytest.raises(sc59.HondaKeihinSc59Error, match="exceeds"):
        sc59.apply_edits(raw_mfl, [{"kind": "offset", "map": "ign_cyl1_bank_hi_ms0",
                                    "delta_raw": 13}])
    with pytest.raises(sc59.HondaKeihinSc59Error, match="exceeds"):
        sc59.apply_edits(raw_a01, [{"kind": "offset", "map": "ign_cyl1_bank_hi", "delta_raw": 49}])
    with pytest.raises(sc59.HondaKeihinSc59Error, match="release_raw <="):
        sc59.apply_edits(raw_a01, [{"kind": "speed_limit", "map": "speed_limit",
                                    "release_raw": 4800, "enter_raw": 4700, "high_raw": 4900}])
    with pytest.raises(sc59.HondaKeihinSc59Error, match="cut_rpm - resume_rpm"):
        sc59.apply_edits(raw_a01, [{"kind": "rev_limit", "map": "rev_limit_main_ms0",
                                    "resume_rpm": 13380, "cut_rpm": 13400}])
    with pytest.raises(sc59.HondaKeihinSc59Error, match="SHA-256"):
        sc59.apply_edits(raw_a01, [], expected_source_sha256="0" * 64)


@pytest.mark.parametrize("part,n_tables,n_consts", [
    ("38770-MFL-A21", 52, 8),
    ("38770-MGP-A01", 36, 5),
    ("38770-MGP-A92", 26, 4),
])
def test_export_xdf_parses_and_checks_axes(part, n_tables, n_consts):
    raw = _make_synthetic(part)
    xml = sc59.export_xdf(raw)
    root = ET.fromstring(xml)
    assert len(root.findall("XDFTABLE")) == n_tables
    assert len(root.findall("XDFCONSTANT")) == n_consts
    parsed = XdfFile.from_string(xml)
    assert len(parsed.tables) == n_tables

    if part == "38770-MGP-A01":
        by_title = {t.findtext("title"): t for t in root.findall("XDFTABLE")}
        # MAP fuel uses u8 MAP axis 0x37E42, NOT u16 TPS 0x2E160
        fm_x = by_title["fuel_map_cyl1_ms0"].find("XDFAXIS[@id='x']/EMBEDDEDDATA")
        assert fm_x is not None and fm_x.attrib["mmedaddress"] == "0x37E42"
        assert fm_x.attrib["mmedelementsizebits"] == "8"
        # Injector balance uses u16 TPS axis 0x2E160, NOT u8 MAP 0x37E42
        ib_x = by_title["injector_balance_ms0"].find("XDFAXIS[@id='x']/EMBEDDEDDATA")
        assert ib_x is not None and ib_x.attrib["mmedaddress"] == "0x2E160"
        assert ib_x.attrib["mmedelementsizebits"] == "16"
        assert "ign_cyl1_bank_hi" in by_title and "ign_cyl4_bank_lo" in by_title


def test_cli_and_http_api_workflow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.setenv("GUZZIONBOARD_DATA_DIR", str(tmp_path / "data"))
    src = tmp_path / "a01.bin"
    raw = _make_synthetic("38770-MGP-A01")
    src.write_bytes(raw)
    src_sha = hashlib.sha256(raw).hexdigest()

    assert cli_main(["honda-keihin-sc59", "verify", str(src)]) == 0
    v_out = json.loads(capsys.readouterr().out)
    assert v_out["verification"]["ok"] is True

    assert cli_main(["honda-keihin-sc59", "inspect", str(src), "--text"]) == 0
    assert "38770-MGP-A01" in capsys.readouterr().out

    xdf_out = tmp_path / "a01.xdf"
    assert cli_main(["honda-keihin-sc59", "export-xdf", str(src), "--out", str(xdf_out)]) == 0
    capsys.readouterr()
    assert xdf_out.is_file()

    # In-place overwrite refused
    with pytest.raises(ValueError, match="in place"):
        sc59t.write_honda_keihin_sc59_file(str(src), str(src), [])

    api = Api.__new__(Api)
    edits = [{"kind": "scale", "map": "fuel_tps_cyl1_ms0", "pct": 3.0}]
    st, prev = api.post_tools_honda_keihin_sc59({
        "action": "preview", "path": str(src), "edits": edits,
        "expected_source_sha256": src_sha,
    })
    assert st == 200 and prev["writes_file"] is False and prev["changed_cells"] == 950

    st_bad, _ = api.post_tools_honda_keihin_sc59({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": src_sha,
        "expected_output_sha256": prev["output_sha256"],
        "confirm": "WRONG",
    })
    assert st_bad == 400

    st_ok, built = api.post_tools_honda_keihin_sc59({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": src_sha,
        "expected_output_sha256": prev["output_sha256"],
        "confirm": sc59t.CONFIRM_BUILD,
    })
    assert st_ok == 200 and built["writes_file"] is True
    out_p = Path(built["output_path"])
    assert out_p.is_file() and (os.stat(out_p).st_mode & 0o777) == 0o600
    assert Path(built["manifest_path"]).is_file()

    st_x, xres = api.post_tools_honda_keihin_sc59({"action": "export-xdf", "path": str(src)})
    assert st_x == 200 and Path(xres["xdf_path"]).is_file()

    st_u, _ = api.post_tools_honda_keihin_sc59({"action": "bogus", "path": str(src)})
    assert st_u == 400
