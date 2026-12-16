"""Tests for the clean-room Honda Keihin CB1000R SC60 M32R offline editor."""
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
from guzzionboard import honda_keihin_mfn as mfn
from guzzionboard import honda_keihin_mfn_tune as mfnt
from guzzionboard import tune_readiness
from guzzionboard.__main__ import main as cli_main
from guzzionboard.maps import XdfFile
from guzzionboard.server import Api


def _make_synthetic(
    part: str,
    *,
    fuel_val: int = 2500,
    ign_val: int = 100,
    rev_neutral: tuple[int, int] = (9400, 9700),
    rev_main: tuple[int, int] = (10600, 10700),
    rev_ign_off: int = 1000,
    bypass_byte: int = 0x31,
) -> bytes:
    prof = next(p for p in mfn.PROFILES if p.part_number == part)
    buf = bytearray(b"\x00" * mfn.FLASH_SIZE)

    buf[mfn.MIKRTH_OFFSET : mfn.MIKRTH_OFFSET + 6] = mfn.MIKRTH_MARKER
    buf[mfn.ECM_ID_OFFSET : mfn.ECM_ID_OFFSET + 5] = prof.ecm_id_raw
    buf[mfn.ECM_ID_OFFSET + 5 : mfn.ECM_ID_OFFSET + 12] = mfn.ECMID_SUFFIX
    buf[mfn.TAIL_FLAGS_OFFSET : mfn.TAIL_FLAGS_OFFSET + mfn.TAIL_FLAGS_LEN] = (
        mfn.TAIL_FLAGS_EXPECTED
    )
    buf[mfn.BYPASS_OFFSET] = bypass_byte
    buf[mfn.TAIL_MASK_HEADER_OFFSET : mfn.TAIL_MASK_HEADER_OFFSET + 12] = mfn.TAIL_MASK_HEADER
    buf[mfn.PRE_SW_OFFSET : mfn.PRE_SW_OFFSET + 2] = prof.pre_sw_raw
    buf[mfn.SW_ID_OFFSET : mfn.SW_ID_OFFSET + 8] = mfn.SW_ID_RAW
    buf[mfn.SW_ID_OFFSET + 8 : mfn.CHECKSUM_OFFSET] = b"\xff" * mfn.POST_SW_PAD_LEN
    buf[mfn.CHECKSUM_OFFSET + 1 : mfn.FLASH_SIZE] = mfn.TAIL_SUFFIX

    for off, word in mfn.CODE_WORDS:
        struct.pack_into(">I", buf, off, word)
    for pp in mfn.PTR_PAIRS:
        struct.pack_into(">II", buf, pp.address, pp.ms0, pp.ms1)

    buf[mfn.IGN_THRESH_OFFSET] = mfn.IGN_THRESH_EXPECTED[0]
    buf[mfn.IGN_THRESH_OFFSET + 1] = mfn.IGN_THRESH_EXPECTED[1]

    for ax in mfn.AXES:
        if ax.elem_bytes == 1:
            vals = [i * 10 for i in range(ax.count)]
            buf[ax.address : ax.address + ax.count] = bytes(vals)
        else:
            base = 800 if ax.name == "rpm_35" else 0
            step = 280 if ax.name == "rpm_35" else 30
            struct.pack_into(f">{ax.count}H", buf, ax.address, *(base + step * i for i in range(ax.count)))

    for spec in mfn.MAPS:
        if spec.category in ("fuel_map", "fuel_tps"):
            struct.pack_into(f">{spec.cells}H", buf, spec.z_address, *([fuel_val] * spec.cells))
        elif spec.category in ("ign", "ign_fallback"):
            buf[spec.z_address : spec.z_address + spec.cells] = bytes([ign_val] * spec.cells)
        elif spec.category == "rev_limit_neutral":
            struct.pack_into(">HH", buf, spec.z_address, *rev_neutral)
        elif spec.category == "rev_limit_main":
            struct.pack_into(">HH", buf, spec.z_address, *rev_main)
        elif spec.category == "rev_limit_offset":
            struct.pack_into(">H", buf, spec.z_address, rev_ign_off)

    # Mark unreachable MS1 with a recognizable sentinel to verify it is never touched
    buf[0x34764:0x34770] = b"\x5a" * 12

    # Balance read-only 16 KiB bootloader zero-sum
    buf[0x3FFF] = 0
    buf[0x3FFF] = (-sum(buf[: mfn.BOOT_END])) & 0xFF
    assert sum(buf[: mfn.BOOT_END]) & 0xFF == 0
    return eic.repair_honda_keihin(bytes(buf))


def test_registry_invariants_and_disjoint_spans():
    assert len(mfn.PROFILES) == 2
    assert len(mfn.MAPS) == 25
    assert len({(p.sw_id_raw, p.ecm_id_raw) for p in mfn.PROFILES}) == 2
    used: set[int] = set()
    for ax in mfn.AXES:
        span = set(range(ax.address, ax.address + ax.count * ax.elem_bytes))
        assert not (span & used)
        used |= span
    for pp in mfn.PTR_PAIRS:
        span = set(range(pp.address, pp.address + 8))
        assert not (span & used)
        used |= span
    for spec in mfn.MAPS:
        span = set(range(spec.z_address, spec.z_address + spec.byte_size))
        assert not (span & used), spec.name
        assert mfn.BOOT_END <= min(span) and max(span) < 0x34764
        used |= span


@pytest.mark.parametrize("part", ["38770-MFN-D01", "38770-MFN-F01"])
def test_verify_inspect_edits_and_xdf(part: str):
    raw = _make_synthetic(part)
    rep = mfn.verify_image(raw)
    assert rep.ok and rep.editable and rep.ecu_id == part

    info = mfn.inspect_image(raw, f"/tmp/{part}.bin", map_name="ign_cyl1_bank_hi")
    assert len(info["maps"]) == 25
    ign_entry = next(m for m in info["maps"] if m["name"] == "ign_cyl1_bank_hi")
    assert len(ign_entry["grid"]) == 35 and ign_entry["elem_bytes"] == 1
    assert "Honda Keihin CB1000R SC60" in mfn.format_report(info)

    assert mfn.apply_edits(raw, []).output_bytes == raw

    res = mfn.apply_edits(
        raw,
        [
            {"kind": "scale", "map": "fuel_map_cyl1", "pct": 4.0},
            {"kind": "cell", "map": "fuel_tps_cyl4", "row": 0, "col": 0, "raw": 2600},
            {"kind": "offset", "map": "ign_cyl2_bank_lo", "delta_raw": 6},
            {"kind": "cell", "map": "ign_fallback", "row": 5, "col": 0, "raw": 108},
            {"kind": "rev_limit", "map": "rev_limit_neutral", "resume_rpm": 9600, "cut_rpm": 9900},
            {"kind": "rev_limit", "map": "rev_limit_main", "resume_rpm": 10800, "cut_rpm": 10900},
            {"kind": "scalar", "map": "rev_limit_ign_offset", "raw": 800},
        ],
    )
    assert mfn.verify_image(res.output_bytes).ok
    assert res.output_bytes[: mfn.BOOT_END] == raw[: mfn.BOOT_END]
    assert res.output_bytes[0x34764:0x3ABE8] == raw[0x34764:0x3ABE8]
    assert res.output_bytes[mfn.TAIL_FLAGS_OFFSET : mfn.TAIL_FLAGS_OFFSET + 6] == (
        mfn.TAIL_FLAGS_EXPECTED
    )

    xml = mfn.export_xdf(res.output_bytes)
    root = ET.fromstring(xml)
    assert len(root.findall("XDFTABLE")) == 24
    assert len(root.findall("XDFCONSTANT")) == 1
    # Check u8 map_25 axis & u8 ign vs u16be fuel
    fm = next(t for t in root.findall("XDFTABLE") if t.findtext("title") == "fuel_map_cyl1")
    assert fm.find("XDFAXIS[@id='x']/EMBEDDEDDATA").attrib["mmedelementsizebits"] == "8"
    assert fm.find("XDFAXIS[@id='y']/EMBEDDEDDATA").attrib["mmedelementsizebits"] == "16"
    assert fm.find("XDFAXIS[@id='z']/EMBEDDEDDATA").attrib["mmedelementsizebits"] == "16"
    ig = next(t for t in root.findall("XDFTABLE") if t.findtext("title") == "ign_cyl1_bank_hi")
    assert ig.find("XDFAXIS[@id='z']/EMBEDDEDDATA").attrib["mmedelementsizebits"] == "8"
    xdf = XdfFile.from_string(xml)
    assert len(xdf.tables) == 24 and len(xdf.constants) == 1


def test_fail_closed_and_bounds():
    raw = _make_synthetic("38770-MFN-D01")
    assert not mfn.verify_image(raw[:-2]).ok
    assert not mfn.verify_image(_make_synthetic("38770-MFN-D01", bypass_byte=0xB1)).repairable

    bad_boot = bytearray(raw)
    bad_boot[0x200] ^= 0x01
    assert not mfn.verify_image(bytes(bad_boot)).repairable

    bad_immo = bytearray(raw)
    bad_immo[mfn.IMMO_OFFSET] ^= 0x01
    assert not mfn.verify_image(eic.repair_honda_keihin(bytes(bad_immo))).layout_ok

    stale = bytearray(raw)
    stale[mfn.CHECKSUM_OFFSET] ^= 0x33
    assert mfn.verify_image(bytes(stale)).repairable
    with pytest.raises(mfn.HondaKeihinMfnError):
        mfn.apply_edits(bytes(stale), [])
    assert mfn.apply_edits(bytes(stale), [], allow_checksum_repair=True).output_bytes == raw

    with pytest.raises(mfn.HondaKeihinMfnError):
        mfn.apply_edits(raw, [{"kind": "offset", "map": "ign_cyl1_bank_hi", "delta_raw": 17}])
    with pytest.raises(mfn.HondaKeihinMfnError):
        mfn.apply_edits(raw, [{"kind": "scale", "map": "ign_cyl1_bank_hi", "pct": 1.0}])
    with pytest.raises(mfn.HondaKeihinMfnError):
        mfn.apply_edits(
            raw,
            [{"kind": "rev_limit", "map": "rev_limit_main", "resume_rpm": 10800, "cut_rpm": 10810}],
        )


def test_cli_api_and_readiness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.setenv("GUZZIONBOARD_DATA_DIR", str(tmp_path / "data"))
    src = tmp_path / "38770-MFN-D01.bin"
    raw = _make_synthetic("38770-MFN-D01")
    src.write_bytes(raw)
    src_sha = hashlib.sha256(raw).hexdigest()

    assert cli_main(["honda-keihin-mfn", "verify", str(src)]) == 0
    assert cli_main(["honda-keihin-mfn", "inspect", str(src), "--text"]) == 0
    capsys.readouterr()

    out_bin = tmp_path / "mfn_mod.bin"
    out_man = tmp_path / "mfn_mod.json"
    out_xdf = tmp_path / "mfn_mod.xdf"
    edits = [{"kind": "scalar", "map": "rev_limit_ign_offset", "raw": 800}]
    assert (
        cli_main([
            "honda-keihin-mfn",
            "build",
            str(src),
            "--edits",
            json.dumps(edits),
            "--out",
            str(out_bin),
            "--manifest",
            str(out_man),
        ])
        == 0
    )
    assert out_bin.is_file() and out_man.is_file()
    assert cli_main(["honda-keihin-mfn", "export-xdf", str(src), "--out", str(out_xdf)]) == 0

    with pytest.raises(ValueError):
        mfnt.write_honda_keihin_mfn_file(str(src), str(src), edits, force=True)

    api = Api.__new__(Api)
    st, prev = api.post_tools_honda_keihin_mfn(
        {"action": "preview", "path": str(src), "edits": edits}
    )
    assert st == 200 and not prev["writes_file"]

    st_ok, built = api.post_tools_honda_keihin_mfn({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": src_sha,
        "expected_output_sha256": prev["output_sha256"],
        "confirm": mfnt.CONFIRM_BUILD,
    })
    assert st_ok == 200 and built["writes_file"]
    if os.name == "posix":
        assert stat.S_IMODE(Path(built["output_path"]).stat().st_mode) == 0o600

    st_x, xres = api.post_tools_honda_keihin_mfn({"action": "export-xdf", "path": str(src)})
    assert st_x == 200 and Path(xres["xdf_path"]).is_file()

    rep = tune_readiness.readiness_report()
    assert "honda-keihin-mfn" in {e["id"] for e in rep["container_editors"]}
