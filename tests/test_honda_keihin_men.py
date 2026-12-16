"""Tests for the clean-room Honda Keihin CRF450R PE05 M32R offline editor."""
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
from guzzionboard import honda_keihin_men as men
from guzzionboard import honda_keihin_men_tune as ment
from guzzionboard import tune_readiness
from guzzionboard.__main__ import main as cli_main
from guzzionboard.maps import XdfFile
from guzzionboard.server import Api


def _make_synthetic(
    *,
    fuel_val: int = 3000,
    ign_val: int = 120,
    rev_main: tuple[int, int] = (11250, 11450),
    rev_ign_off: int = 500,
    bypass_byte: int = 0x21,
) -> bytes:
    buf = bytearray(b"\x00" * men.FLASH_SIZE)
    buf[men.ACTIVE_END : men.FLASH_SIZE] = b"\xff" * (men.FLASH_SIZE - men.ACTIVE_END)
    buf[men.ERASED_GAP_START : men.ERASED_GAP_END] = b"\xff" * (
        men.ERASED_GAP_END - men.ERASED_GAP_START
    )

    buf[men.CONFIG_FLAGS_OFFSET : men.CONFIG_FLAGS_OFFSET + men.CONFIG_FLAGS_LEN] = (
        men.CONFIG_FLAGS_EXPECTED
    )
    buf[men.BYPASS_OFFSET] = bypass_byte

    buf[men.TAIL_HEADER_OFFSET : men.TAIL_HEADER_OFFSET + men.TAIL_HEADER_LEN] = (
        men.TAIL_HEADER_EXPECTED
    )
    buf[men.SW_ID_OFFSET : men.SW_ID_OFFSET + 8] = men.SW_ID_RAW
    buf[men.SW_ID_OFFSET + 8 : men.PRE_CSUM_MARKER_OFFSET] = b"\xff" * men.POST_SW_PAD_LEN
    buf[men.PRE_CSUM_MARKER_OFFSET : men.CHECKSUM_OFFSET] = men.PRE_CSUM_MARKER
    buf[men.CHECKSUM_OFFSET + 1 : men.ACTIVE_END] = men.TAIL_SUFFIX

    for off, word in men.CODE_WORDS:
        struct.pack_into(">I", buf, off, word)

    for pair in men.PTR_PAIRS:
        struct.pack_into(">II", buf, pair.address, pair.ms0, pair.ms1)

    for ax in men.AXES:
        if ax.elem_bytes == 1:
            buf[ax.address : ax.address + ax.count] = bytes(i * 12 for i in range(ax.count))
        else:
            base = 1000 if ax.name == "rpm_29" else 0
            step = 350 if ax.name == "rpm_29" else 40
            struct.pack_into(
                f">{ax.count}H", buf, ax.address, *(base + step * i for i in range(ax.count))
            )

    for spec in men.MAPS:
        if spec.category in ("fuel_map", "fuel_tps"):
            struct.pack_into(f">{spec.cells}H", buf, spec.z_address, *([fuel_val] * spec.cells))
        elif spec.category in ("ign", "ign_fallback"):
            buf[spec.z_address : spec.z_address + spec.cells] = bytes([ign_val] * spec.cells)
        elif spec.category == "rev_limit_main":
            struct.pack_into(">HH", buf, spec.z_address, *rev_main)
        elif spec.category == "rev_limit_offset":
            struct.pack_into(">H", buf, spec.z_address, rev_ign_off)

    # Seed recognizable vestigial MS1 sentinel bytes
    for lo, hi in men.MS1_SPANS:
        buf[lo:hi] = bytes([0x5A] * (hi - lo))

    # Balance independent boot [0, 0x4000) and code [0x4000, 0xD000) sums
    buf[men.BOOT_CSUM_OFFSET] = 0
    buf[men.BOOT_CSUM_OFFSET] = (-sum(buf[: men.BOOT_END])) & 0xFF
    buf[men.CODE_CSUM_OFFSET] = 0
    buf[men.CODE_CSUM_OFFSET] = (-sum(buf[men.BOOT_END : men.CODE_END])) & 0xFF
    return eic.repair_honda_keihin(bytes(buf))


def test_registry_invariants_and_disjoint_spans():
    assert len(men.PROFILES) == 1
    assert len(men.MAPS) == 8
    assert len(men.AXES) == 3
    assert len(men.PTR_PAIRS) == 12
    assert len(men.CODE_WORDS) == 26
    used: set[int] = set()
    for ax in men.AXES:
        span = set(range(ax.address, ax.address + ax.count * ax.elem_bytes))
        assert not (span & used)
        used |= span
    for pair in men.PTR_PAIRS:
        span = set(range(pair.address, pair.address + 8))
        assert not (span & used)
        used |= span
    ms1_all: set[int] = set()
    for lo, hi in men.MS1_SPANS:
        ms1_all |= set(range(lo, hi))
    for spec in men.MAPS:
        span = set(range(spec.z_address, spec.z_address + spec.byte_size))
        assert not (span & used), spec.name
        assert not (span & ms1_all), spec.name
        assert men.CODE_END <= min(span) and max(span) < men.ERASED_GAP_START
        used |= span


def test_verify_inspect_edits_and_xdf():
    raw = _make_synthetic()
    rep = men.verify_image(raw)
    assert rep.ok and rep.boot_ok and rep.code_ok and rep.cal_ok and rep.upper_ok
    assert rep.editable and rep.ecu_id == "38770-MEN-E21" and rep.ecm_id is None

    info = men.inspect_image(raw, "/tmp/38770-MEN-E21.bin", map_name="ign_state1")
    assert len(info["maps"]) == 8
    ig = next(m for m in info["maps"] if m["name"] == "ign_state1")
    assert len(ig["grid"]) == 29 and len(ig["grid"][0]) == 18
    assert "Honda Keihin CRF450R PE05" in men.format_report(info)

    assert men.apply_edits(raw, []).output_bytes == raw

    res = men.apply_edits(
        raw,
        [
            {"kind": "scale", "map": "fuel_map", "pct": 3.5},
            {"kind": "cell", "map": "fuel_tps", "row": 0, "col": 0, "raw": 3100},
            {"kind": "offset", "map": "ign_state3", "delta_raw": -4},
            {"kind": "cell", "map": "ign_fallback", "row": 10, "col": 0, "raw": 126},
            {"kind": "rev_limit", "map": "rev_limit_main", "resume_rpm": 11450, "cut_rpm": 11650},
            {"kind": "scalar", "map": "rev_limit_ign_offset", "raw": 700},
        ],
    )
    assert men.verify_image(res.output_bytes).ok
    assert res.output_bytes[: men.CODE_END] == raw[: men.CODE_END]
    assert res.output_bytes[men.ACTIVE_END :] == raw[men.ACTIVE_END :]
    for lo, hi in men.MS1_SPANS:
        assert res.output_bytes[lo:hi] == raw[lo:hi]

    xml = men.export_xdf(res.output_bytes)
    root = ET.fromstring(xml)
    assert len(root.findall("XDFTABLE")) == 7
    assert len(root.findall("XDFCONSTANT")) == 1
    xdf = XdfFile.from_string(xml)
    assert len(xdf.tables) == 7 and len(xdf.constants) == 1


def test_fail_closed_three_regions_and_bounds():
    raw = _make_synthetic()
    assert not men.verify_image(raw[:-4]).ok
    assert not men.verify_image(_make_synthetic(bypass_byte=0xA1)).repairable

    bad_boot = bytearray(raw)
    bad_boot[0x200] ^= 0x01
    r_boot = men.verify_image(bytes(bad_boot))
    assert not r_boot.boot_ok and not r_boot.repairable

    # Corrupt independent [0x04000, 0x0D000) code region: MUST refuse repair!
    bad_code = bytearray(raw)
    bad_code[0x6000] ^= 0x01
    r_code = men.verify_image(bytes(bad_code))
    assert r_code.boot_ok and not r_code.code_ok and not r_code.repairable
    with pytest.raises(men.HondaKeihinMenError):
        men.apply_edits(bytes(bad_code), [], allow_checksum_repair=True)

    # Corrupt upper 128 KiB erased half: MUST reject
    bad_upper = bytearray(raw)
    bad_upper[0x20000] = 0x00
    assert not men.verify_image(bytes(bad_upper)).upper_ok

    # Non-matching SW ID (e.g. EKCK102) rejected fail-closed
    bad_sw = bytearray(raw)
    bad_sw[men.SW_ID_OFFSET : men.SW_ID_OFFSET + 8] = b"EKCK102 "
    assert not men.verify_image(bytes(bad_sw)).ok

    # Stale 0x1FFFA checksum byte is repairable only with explicit flag
    stale = bytearray(raw)
    stale[men.CHECKSUM_OFFSET] ^= 0x55
    r_stale = men.verify_image(bytes(stale))
    assert r_stale.repairable and not r_stale.cal_ok
    with pytest.raises(men.HondaKeihinMenError):
        men.apply_edits(bytes(stale), [])
    assert men.apply_edits(bytes(stale), [], allow_checksum_repair=True).output_bytes == raw

    with pytest.raises(men.HondaKeihinMenError):
        men.apply_edits(raw, [{"kind": "offset", "map": "ign_state3", "delta_raw": 17}])
    with pytest.raises(men.HondaKeihinMenError):
        men.apply_edits(raw, [{"kind": "scale", "map": "ign_state3", "pct": 1.0}])
    with pytest.raises(men.HondaKeihinMenError):
        men.apply_edits(
            raw,
            [{"kind": "rev_limit", "map": "rev_limit_main", "resume_rpm": 11500, "cut_rpm": 11510}],
        )


def test_cli_api_and_readiness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.setenv("GUZZIONBOARD_DATA_DIR", str(tmp_path / "data"))
    src = tmp_path / "38770-MEN-E21.bin"
    raw = _make_synthetic()
    src.write_bytes(raw)
    src_sha = hashlib.sha256(raw).hexdigest()

    assert cli_main(["honda-keihin-men", "verify", str(src)]) == 0
    assert cli_main(["honda-keihin-men", "inspect", str(src), "--text"]) == 0
    capsys.readouterr()

    out_bin = tmp_path / "men_mod.bin"
    out_man = tmp_path / "men_mod.json"
    out_xdf = tmp_path / "men_mod.xdf"
    edits = [{"kind": "scalar", "map": "rev_limit_ign_offset", "raw": 700}]
    assert (
        cli_main([
            "honda-keihin-men",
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
    assert cli_main(["honda-keihin-men", "export-xdf", str(src), "--out", str(out_xdf)]) == 0

    with pytest.raises(ValueError):
        ment.write_honda_keihin_men_file(str(src), str(src), edits, force=True)

    api = Api.__new__(Api)
    st, prev = api.post_tools_honda_keihin_men(
        {"action": "preview", "path": str(src), "edits": edits}
    )
    assert st == 200 and not prev["writes_file"]

    st_ok, built = api.post_tools_honda_keihin_men({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": src_sha,
        "expected_output_sha256": prev["output_sha256"],
        "confirm": ment.CONFIRM_BUILD,
    })
    assert st_ok == 200 and built["writes_file"]
    if os.name == "posix":
        assert stat.S_IMODE(Path(built["output_path"]).stat().st_mode) == 0o600

    st_x, xres = api.post_tools_honda_keihin_men({"action": "export-xdf", "path": str(src)})
    assert st_x == 200 and Path(xres["xdf_path"]).is_file()

    rep = tune_readiness.readiness_report()
    assert "honda-keihin-men" in {e["id"] for e in rep["container_editors"]}
