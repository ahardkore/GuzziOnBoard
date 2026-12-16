"""Synthetic offline tests for Honda Keihin CBR1000RR SC77 (``38770-MKF*``).

Builds clean-room 1 MiB synthetic SH7058 images directly from
:data:`guzzionboard.honda_keihin_mkf.PROFILES` without bundling any proprietary
firmware dumps.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
import struct
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from guzzionboard import __main__ as cli
from guzzionboard import honda_keihin_mkf as mkf
from guzzionboard import honda_keihin_mkf_tune as mkft
from guzzionboard import server, tune_readiness
from guzzionboard.maps import XdfFile


def _emit_movl(buf: bytearray, pc: int, target: int, used_lits: set[int]) -> None:
    """Emit ``mov.l @(disp*4, PC), r1`` at ``pc`` pointing to a free 4-byte literal slot."""
    base = (pc + 4) & ~3
    for disp in range(0xFF, 0, -1):
        lit = base + disp * 4
        if lit + 4 > len(buf):
            continue
        if any(b in used_lits for b in range(lit, lit + 4)):
            continue
        if buf[lit : lit + 4] != b"\xff\xff\xff\xff":
            continue
        # Preserve instruction alignment & don't stomp low code area if another pc lives there.
        struct.pack_into(">H", buf, pc, 0xD100 | disp)
        struct.pack_into(">I", buf, lit, target)
        used_lits.update(range(lit, lit + 4))
        return
    raise AssertionError(f"no free literal slot for mov.l at 0x{pc:05X}")


def _build_synthetic(part_number: str) -> bytes:
    """Create a valid 1 MiB synthetic MKF image matching every verification gate."""
    prof = mkf.PROFILE_BY_ID[part_number]
    buf = bytearray(b"\xff" * mkf.FLASH_SIZE)

    # 1. Reset vectors
    struct.pack_into(
        ">4I",
        buf,
        0,
        mkf.EXPECTED_RESET_PC,
        mkf.EXPECTED_RESET_SP,
        mkf.EXPECTED_MANUAL_RESET_PC,
        mkf.EXPECTED_RESET_SP,
    )

    # 2. Bootloader & application checksum loop prefixes + fixed literals
    buf[mkf.BOOT_LOOP_PC : mkf.BOOT_LOOP_PC + len(mkf.BOOT_LOOP_PREFIX)] = mkf.BOOT_LOOP_PREFIX
    struct.pack_into(">I", buf, 0x0138C, 0x0)
    struct.pack_into(">I", buf, 0x01390, mkf.BOOT_END)
    struct.pack_into(">I", buf, mkf.BOOT_FAULT_LIT, mkf.BOOT_FAULT_CODE)

    buf[mkf.APP_LOOP_PC : mkf.APP_LOOP_PC + len(mkf.APP_LOOP_PREFIX)] = mkf.APP_LOOP_PREFIX
    struct.pack_into(">I", buf, 0x08F24, mkf.BOOT_END)
    struct.pack_into(">I", buf, 0x08F28, mkf.FLASH_SIZE)
    buf[mkf.APP_BYPASS_PC : mkf.APP_BYPASS_PC + len(mkf.APP_BYPASS_PREFIX)] = mkf.APP_BYPASS_PREFIX
    struct.pack_into(">I", buf, 0x08F54, prof.bypass_offset)
    struct.pack_into(">I", buf, 0x08F58, mkf.BYPASS_BIT_MASK)
    struct.pack_into(">I", buf, mkf.APP_FAULT_LIT, mkf.APP_FAULT_CODE)

    # 3. Envelope markers, bypass byte (bit 7 == 0), ECMID + suffix
    buf[mkf.TAIL_HEADER_OFFSET : mkf.TAIL_HEADER_OFFSET + 12] = mkf.TAIL_HEADER_MAGIC
    buf[mkf.SW_ID_OFFSET : mkf.SW_ID_OFFSET + 8] = prof.sw_id_raw
    buf[mkf.CHECKSUM_OFFSET + 1 : mkf.FLASH_SIZE] = mkf.TAIL_SUFFIX
    buf[prof.mikrth_offset : prof.mikrth_offset + 6] = b"MIKRTH"
    buf[prof.bypass_offset] = 0x7D
    buf[prof.ecm_id_offset : prof.ecm_id_offset + 5] = prof.ecm_id_raw
    buf[prof.ecm_id_offset + 5 : prof.ecm_id_offset + 10] = mkf.ECMID_SUFFIX

    # 4. Collect all required mov.l PCs first so literal slots never clobber another PC
    refs: dict[int, int] = {prof.sw_id_code_ref: mkf.SW_ID_OFFSET}
    for bref in prof.byte_refs:
        refs[bref.code_ref] = bref.address
        buf[bref.address] = bref.expected if bref.expected is not None else 2
    for ax in prof.axes:
        refs[ax.code_ref] = ax.address
    for pt in prof.ptr_tables:
        refs[pt.code_ref] = pt.base
    for spec in prof.maps:
        for i, pc in enumerate(spec.code_refs):
            refs[pc] = spec.z_address + i * spec.elem_bytes

    reserved: set[int] = set()
    for pc in refs:
        reserved.update((pc, pc + 1))
    for fixed in (0x0138C, 0x01390, mkf.BOOT_FAULT_LIT, 0x08F24, 0x08F28, 0x08F54, 0x08F58, mkf.APP_FAULT_LIT):
        reserved.update(range(fixed, fixed + 4))
    for pc, target in sorted(refs.items()):
        _emit_movl(buf, pc, target, reserved)

    # 5. Populate strictly monotonic axes (including u8 map_25)
    for ax in prof.axes:
        if ax.elem_bytes == 1:
            for i in range(ax.count):
                buf[ax.address + i] = i * 10
        else:
            step = 100 if ax.unit == "RPM" else 20
            start = 800 if ax.unit == "RPM" else 0
            for i in range(ax.count):
                struct.pack_into(">H", buf, ax.address + i * 2, start + i * step)

    # 6. Populate ROM pointer tables
    for pt in prof.ptr_tables:
        struct.pack_into(f">{len(pt.entries)}I", buf, pt.base, *pt.entries)

    # 7. Populate maps & scalars with realistic synthetic stock values
    is_tk2 = part_number == "38770-MKF-TK2"
    for spec in prof.maps:
        if spec.category == "rev_limit_pair":
            res_rpm, cut_rpm = (12900, 13000) if is_tk2 else (13700, 13800)
            struct.pack_into(">HH", buf, spec.z_address, res_rpm, cut_rpm)
        elif spec.category == "rev_limit_scalar":
            struct.pack_into(">H", buf, spec.z_address, 13800)
        elif spec.category == "rev_limit_offset":
            struct.pack_into(">H", buf, spec.z_address, 500)
        elif spec.category in mkf.OFFSET_CATEGORIES:
            struct.pack_into(f">{spec.cells}H", buf, spec.z_address, *([400] * spec.cells))
        elif spec.category in ("tbw_torque", "torque_limit"):
            struct.pack_into(f">{spec.cells}H", buf, spec.z_address, *([8000] * spec.cells))
        else:
            struct.pack_into(f">{spec.cells}H", buf, spec.z_address, *([2000] * spec.cells))

    # 8. Balance bootloader sum [0, 0x8000) and app sum [0x8000, 0x100000) to 0 mod 256
    buf[0x7FFF] = 0
    buf[0x7FFF] = (-sum(buf[: mkf.BOOT_END])) & 0xFF
    buf[mkf.CHECKSUM_OFFSET] = 0
    buf[mkf.CHECKSUM_OFFSET] = (-sum(buf[mkf.BOOT_END :])) & 0xFF
    return bytes(buf)


@pytest.mark.parametrize(
    ("part_number", "expected_maps"),
    [
        ("38770-MKF-D43", 143),
        ("38770-MKF-L13", 143),
        ("38770-MKFA-D72", 143),
        ("38770-MKF-TK2", 149),
    ],
)
def test_verify_inspect_and_xdf_all_profiles(part_number: str, expected_maps: int):
    raw = _build_synthetic(part_number)
    rep = mkf.verify_image(raw)
    assert rep.ok, rep.errors
    assert rep.boot_ok and rep.app_ok and rep.bypass_ok and rep.checksum_ok
    assert rep.ecu_id == part_number
    assert rep.profile is not None and len(rep.profile.maps) == expected_maps

    # Ensure unreachable eb4/eb5 slots are never exposed
    names = {m.name for m in rep.profile.maps}
    assert "tbw_torque_p1_eb3_g6" in names
    assert "tbw_torque_p1_eb4_g1" not in names
    assert "tbw_torque_p5_eb5_g6" not in names

    insp = mkf.inspect_image(raw, "/synthetic.bin", map_name="fuel_map_cyl1")
    assert insp["profile"]["part_number"] == part_number
    assert insp["profile"]["source_conflict"] is (part_number == "38770-MKF-L13")
    assert insp["axes"]["map_25"]["elem_bytes"] == 1
    assert insp["axes"]["map_25"]["count"] == 25
    assert "grid" in insp["maps"][0]
    assert len(insp["maps"][0]["grid"]) == 38
    assert len(insp["maps"][0]["grid"][0]) == 25
    assert part_number in mkf.format_report(insp)

    xdf_xml = mkf.export_xdf(raw)
    xf = XdfFile.from_string(xdf_xml)
    assert len(xf.tables) + len(xf.constants) == expected_maps
    root = ET.fromstring(xdf_xml)
    t_map = next(el for el in root.findall("XDFTABLE") if el.findtext("title") == "fuel_map_cyl1")
    x_ed = t_map.find("XDFAXIS[@id='x']/EMBEDDEDDATA")
    assert x_ed is not None and x_ed.attrib["mmedelementsizebits"] == "8"


def test_refusals_and_checksum_gates():
    assert not mkf.verify_image(b"\x00" * 16).ok
    raw = _build_synthetic("38770-MKF-D43")
    prof = mkf.PROFILE_BY_ID["38770-MKF-D43"]

    # Unknown SW ID
    bad_sw = bytearray(raw)
    bad_sw[mkf.SW_ID_OFFSET : mkf.SW_ID_OFFSET + 8] = b"MKFZZZZ\x00"
    assert not mkf.verify_image(bytes(bad_sw)).ok

    # Unverified table-only ECMID (0102490501) on MKFA20A
    bad_ecm = bytearray(raw)
    bad_ecm[prof.ecm_id_offset : prof.ecm_id_offset + 5] = bytes.fromhex("0102490501")
    r_ecm = mkf.verify_image(bytes(bad_ecm))
    assert not r_ecm.ok and "unsupported ECMID" in (r_ecm.blocked_reason or "")

    # Bootloader tamper refused even with allow_checksum_repair=True
    bad_boot = bytearray(raw)
    bad_boot[0x7FFE] ^= 0x01
    r_boot = mkf.verify_image(bytes(bad_boot))
    assert not r_boot.ok and not r_boot.boot_ok and not r_boot.repairable
    with pytest.raises(mkf.HondaKeihinMkfError, match="bootloader"):
        mkf.apply_edits(bytes(bad_boot), [], allow_checksum_repair=True)

    # Bypass bit 7 set refused even with allow_checksum_repair=True
    bad_byp = bytearray(raw)
    bad_byp[prof.bypass_offset] |= 0x80
    r_byp = mkf.verify_image(bytes(bad_byp))
    assert not r_byp.ok and not r_byp.bypass_ok and not r_byp.repairable
    with pytest.raises(mkf.HondaKeihinMkfError, match="bypass"):
        mkf.apply_edits(bytes(bad_byp), [], allow_checksum_repair=True)

    # Stale application checksum: refused unless allow_checksum_repair=True
    stale = bytearray(raw)
    stale[mkf.CHECKSUM_OFFSET] ^= 0x13
    r_stale = mkf.verify_image(bytes(stale))
    assert not r_stale.ok and r_stale.repairable and r_stale.boot_ok and not r_stale.app_ok
    with pytest.raises(mkf.HondaKeihinMkfError, match="allow_checksum_repair"):
        mkf.apply_edits(bytes(stale), [])
    repaired = mkf.apply_edits(bytes(stale), [], allow_checksum_repair=True)
    assert repaired.output_bytes == raw

    # Non-monotonic map_25 axis fails layout_ok
    bad_ax = bytearray(raw)
    map_ax = prof.axis_by_name["map_25"]
    bad_ax[map_ax.address + 2] = bad_ax[map_ax.address + 1]
    assert not mkf.verify_image(bytes(bad_ax)).layout_ok

    # Altered EB max != 3 fails layout_ok
    bad_eb = bytearray(raw)
    eb_max = next(b for b in prof.byte_refs if b.label == "eb_max")
    bad_eb[eb_max.address] = 5
    assert not mkf.verify_image(bytes(bad_eb)).layout_ok

    # Corrupted pointer-table slot fails layout_ok
    bad_ptr = bytearray(raw)
    pt = prof.ptr_tables[0]
    struct.pack_into(">I", bad_ptr, pt.base, 0x00012340)
    assert not mkf.verify_image(bytes(bad_ptr)).layout_ok


def test_bounded_edits_and_guards():
    raw = _build_synthetic("38770-MKF-TK2")
    src_sha = hashlib.sha256(raw).hexdigest()

    res = mkf.apply_edits(
        raw,
        [
            {"kind": "cell", "map": "fuel_tps_cyl4", "row": 1, "col": 2, "raw": 2100},
            {"kind": "scale", "map": "torque_limit_g6", "pct": -10.0},
            {"kind": "offset", "map": "ign_ceil_fallback_g2", "delta_raw": 12},
            {"kind": "rev_limit", "map": "rev_limit_fuel", "resume_rpm": 13400, "cut_rpm": 13500},
            {"kind": "scalar", "map": "rev_limit_1a", "raw": 14000},
            {"kind": "scalar", "map": "rev_limit_ign_offset", "raw": 600},
        ],
        expected_source_sha256=src_sha,
    )
    assert mkf.verify_image(res.output_bytes).ok
    assert res.output_bytes[: mkf.BOOT_END] == raw[: mkf.BOOT_END]
    assert res.changed_cells > 0 and not res.byte_identical_to_source

    # Out-of-bounds edits rejected
    with pytest.raises(mkf.HondaKeihinMkfError, match="scale"):
        mkf.apply_edits(raw, [{"kind": "scale", "map": "ign_bank1_cyl1", "pct": 5.0}])
    with pytest.raises(mkf.HondaKeihinMkfError, match="outside"):
        mkf.apply_edits(raw, [{"kind": "scale", "map": "fuel_map_cyl1", "pct": 30.0}])
    with pytest.raises(mkf.HondaKeihinMkfError, match="exceeds"):
        mkf.apply_edits(raw, [{"kind": "offset", "map": "ign_bank1_cyl1", "delta_raw": 200}])
    with pytest.raises(mkf.HondaKeihinMkfError, match="cut_rpm - resume_rpm"):
        mkf.apply_edits(
            raw,
            [{"kind": "rev_limit", "map": "rev_limit_cyl", "resume_rpm": 13000, "cut_rpm": 13010}],
        )
    with pytest.raises(mkf.HondaKeihinMkfError, match="scalar step"):
        mkf.apply_edits(raw, [{"kind": "scalar", "map": "rev_limit_ign_offset", "raw": 1200}])
    with pytest.raises(mkf.HondaKeihinMkfError, match="overlapping"):
        mkf.apply_edits(
            raw,
            [
                {"kind": "cell", "map": "fuel_map_cyl1", "row": 0, "col": 0, "raw": 2010},
                {"kind": "scale", "map": "fuel_map_cyl1", "pct": 1.0},
            ],
        )


def test_api_cli_and_readiness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.setenv("GUZZIONBOARD_DATA_DIR", str(tmp_path / "data"))
    src = tmp_path / "mkf_l13.bin"
    raw = _build_synthetic("38770-MKF-L13")
    src.write_bytes(raw)
    src_sha = hashlib.sha256(raw).hexdigest()

    api = server.Api.__new__(server.Api)
    assert "/api/tools/honda-keihin-mkf" in server.ROUTES_POST

    st, body = api.post_tools_honda_keihin_mkf({"action": "verify", "path": str(src)})
    assert st == 200 and body["verification"]["ok"] and body["verification"]["ecm_id"] == "0102480501"

    st, body = api.post_tools_honda_keihin_mkf({"action": "inspect", "path": str(src)})
    assert st == 200 and body["profile"]["source_conflict"] is True

    edits = [{"kind": "rev_limit", "map": "rev_limit_fuel", "resume_rpm": 13800, "cut_rpm": 13900}]
    st, prev = api.post_tools_honda_keihin_mkf({
        "action": "preview",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": src_sha,
    })
    assert st == 200 and prev["writes_file"] is False
    assert prev["confirm_phrase_required"] == mkft.CONFIRM_BUILD

    # Wrong confirm phrase refused
    st, _ = api.post_tools_honda_keihin_mkf({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": src_sha,
        "expected_output_sha256": prev["output_sha256"],
        "confirm": "NO",
    })
    assert st == 400

    # Valid build writes 0600 bin + manifest under data_root()/research/honda-keihin-mkf/
    st, built = api.post_tools_honda_keihin_mkf({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": src_sha,
        "expected_output_sha256": prev["output_sha256"],
        "confirm": mkft.CONFIRM_BUILD,
    })
    assert st == 200 and built["writes_file"] is True
    out_bin = Path(built["output_path"])
    assert out_bin.is_file() and Path(built["manifest_path"]).is_file()
    assert stat.S_IMODE(os.stat(out_bin).st_mode) == 0o600
    assert mkf.verify_image(out_bin.read_bytes()).ok

    st, xdf_res = api.post_tools_honda_keihin_mkf({"action": "export-xdf", "path": str(src)})
    assert st == 200 and Path(xdf_res["xdf_path"]).is_file()

    # Unknown action / extra fields rejected
    st, _ = api.post_tools_honda_keihin_mkf({"action": "bogus"})
    assert st == 400
    st, _ = api.post_tools_honda_keihin_mkf({"action": "verify", "path": str(src), "extra": 1})
    assert st == 400

    # CLI round-trip (verify, inspect --text, build, export-xdf)
    assert cli.main(["honda-keihin-mkf", "verify", str(src)]) == 0
    assert json.loads(capsys.readouterr().out)["verification"]["ok"] is True

    assert cli.main(["honda-keihin-mkf", "inspect", str(src), "--text"]) == 0
    assert "38770-MKF-L13" in capsys.readouterr().out

    cli_out = tmp_path / "cli_out.bin"
    cli_man = tmp_path / "cli_out.json"
    assert cli.main([
        "honda-keihin-mkf", "build", str(src),
        "--edits", json.dumps(edits),
        "--out", str(cli_out),
        "--manifest", str(cli_man),
    ]) == 0
    assert cli_out.read_bytes() == out_bin.read_bytes()
    assert cli_man.is_file()
    capsys.readouterr()

    cli_xdf = tmp_path / "cli_out.xdf"
    assert cli.main(["honda-keihin-mkf", "export-xdf", str(src), "--out", str(cli_xdf)]) == 0
    assert cli_xdf.is_file()
    capsys.readouterr()

    # Refuse in-place overwrite
    assert cli.main([
        "honda-keihin-mkf", "build", str(src), "--edits", json.dumps(edits), "--out", str(src),
    ]) == 2
    capsys.readouterr()

    # Readiness registration
    rep = tune_readiness.readiness_report()
    editors = {e["id"]: e for e in rep["container_editors"]}
    assert "honda-keihin-mkf" in editors
    assert editors["honda-keihin-mkf"]["editable_map_ids"] == 4
    assert editors["honda-keihin-mkf"]["flash_supported"] is False
    assert editors["honda-keihin-mkf"]["hardware_tested"] is False
