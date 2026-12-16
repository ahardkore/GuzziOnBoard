"""Synthetic unit and integration tests for Suzuki 256 KiB Denso SH support.

Zero third-party firmware binaries are bundled or required. All fixtures are
constructed in memory with the exact 0x40000 tail layout and Denso 3-D
descriptor structure verified against real factory dumps (see
``docs/SUZUKI_DENSO_SH.md``).
"""
from __future__ import annotations

import json
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from guzzionboard import ecu_image_checksums as eic
from guzzionboard import (
    maps,
    tune_readiness,
)
from guzzionboard import suzuki_denso_sh as sds
from guzzionboard import suzuki_denso_sh_tune as sdst


def _pack_desc3d(kind: int, cols: int, rows: int, x: int, y: int, z: int) -> bytes:
    return struct.pack(">BBBxIIIxxxx", kind, cols, rows, x, y, z)


def _make_g1_image(ecu_id: str = "BB34BB51", *, fix_checksum: bool = True) -> bytes:
    """Build a valid synthetic 256 KiB Hayabusa Gen 1 dump with 48 descriptors."""
    buf = bytearray(sds.FLASH_SIZE)
    # Non-blank code header so blank-image guard accepts it.
    buf[0:4] = b"\x00\x00\x02\x00"
    buf[4:8] = b"\xFF\xFF\x80\x00"

    # Place sentinel bytes at stock scalar addresses.
    for i, val in enumerate((1389, 1376, 1363, 1351, 1402, 1389)):
        struct.pack_into(">H", buf, 0x29576 + i * 2, val)
    buf[0x29586] = 0x80
    buf[0x29587] = 0x12
    buf[0x294FC] = 73
    buf[0x295DF] = 176
    buf[0x2940C] = 0x01
    buf[0x32C78:0x32C7C] = bytes((5, 8, 22, 25))

    # Populate all 48 descriptors using the real Gen 1 data offsets so the
    # fuel_tps_idle_a_cyl1 0x2DAC6 (vs upstream buggy 0x2DA6C) guard is exercised.
    prof = sds.PROFILES[ecu_id]
    cursor = 0x296F4
    for idx, (name, cat, desc_off, exp_kind, cols, rows, x_dec, _compact) in enumerate(
        sds._iter_profile_slots(prof)
    ):
        if cat == "ign" and idx == 32:
            cursor = 0x32C9C
        if name == "fuel_tps_idle_a_cyl1":
            # Force z exactly to 0x2DAC6 (x=0x2DA9C, y=0x2DAB6).
            x_addr = 0x2DA9C
            y_addr = x_addr + cols * 2
            z_addr = y_addr + rows * 2
            assert z_addr == 0x2DAC6
            cursor = x_addr
        elif name == "ign_dwell":
            # Asymmetric kind=0x25: 9x u8 X @ 0x36841, 18x u16be Y @ 0x3684A, 9x18 u8 Z @ 0x3686E.
            x_addr = 0x36841
            y_addr = x_addr + cols
            z_addr = y_addr + rows * 2
            assert z_addr == 0x3686E
            cursor = x_addr
        else:
            if cursor & 1:
                cursor += 1
            x_addr = cursor
            y_addr = x_addr + cols * 2
            z_addr = y_addr + rows * 2

        if name == "ign_dwell":
            for i in range(cols):
                buf[x_addr + i] = 83 + i * 16
        else:
            if x_dec:
                x_vals = [30720 - i * 1024 for i in range(cols)]
            else:
                x_vals = [(55 + i * 7) << 8 for i in range(cols)]
            for i, v in enumerate(x_vals):
                struct.pack_into(">H", buf, x_addr + i * 2, v)
        y_base = 600 if "idle" in cat else 800
        y_vals = [int(round((y_base + i * 200) * 2.56)) for i in range(rows)]
        for i, v in enumerate(y_vals):
            struct.pack_into(">H", buf, y_addr + i * 2, v)

        elem = 1 if cat in ("ign", "ign_dwell") else 2
        if elem == 2:
            for r in range(rows):
                for c in range(cols):
                    struct.pack_into(">H", buf, z_addr + (r * cols + c) * 2, 2400 + r * 10 + c)
        else:
            for r in range(rows):
                for c in range(cols):
                    buf[z_addr + r * cols + c] = 40 + (r % 60)

        buf[desc_off : desc_off + sds.DESC_STRIDE_3D] = _pack_desc3d(
            exp_kind, cols, rows, x_addr, y_addr, z_addr
        )
        cursor = z_addr + rows * cols * elem
        if cursor & 1:
            cursor += 1

    # Tail identity + FF*6
    buf[0x3FFF0:0x3FFF8] = ecu_id.encode("ascii")
    buf[0x3FFFA:0x40000] = b"\xFF" * 6
    raw = bytes(buf)
    return sds.repair_checksum(raw) if fix_checksum else raw


def _make_d47ase02_image(*, fix_checksum: bool = True) -> bytes:
    """Build a synthetic 256 KiB checksum-only D47ASE02 dump with a small descriptor table."""
    buf = bytearray(sds.FLASH_SIZE)
    buf[0:4] = b"\x00\x00\x02\x00"
    buf[4:8] = b"\xFF\xFF\x90\x00"
    # Write 8 valid 2-D descriptors at 0x2C000 so denso_lookup finds it.
    for i in range(8):
        x_addr = 0x2D000 + i * 0x40
        z_addr = x_addr + 8
        buf[0x2C000 + i * 16 : 0x2C000 + (i + 1) * 16] = struct.pack(
            ">BBxxIIxxxx", 0x09, 4, x_addr, z_addr
        )
        for k in range(4):
            struct.pack_into(">H", buf, x_addr + k * 2, 100 * (k + 1))
            buf[z_addr + k] = 10 + k
    buf[0x3FFF0:0x3FFF8] = b"D47ASE02"
    buf[0x3FFFA:0x40000] = b"\xFF" * 6
    raw = bytes(buf)
    return sds.repair_checksum(raw) if fix_checksum else raw


def test_checksum_verify_repair_and_registry() -> None:
    assert "suzuki_denso_sh" in eic.VERIFIERS
    assert "suzuki_denso_sh" in eic.REPAIRERS
    assert "suzuki_denso_sh" in eic.ALGORITHM_METADATA

    for eid in ("BB34BB51", "BB34BB35"):
        img = _make_g1_image(eid)
        rec = eic.verify_suzuki_denso_sh(img)
        assert rec is not None and rec["ok"] is True
        assert rec["ecu_id"] == eid
        assert rec["sum16"] == 0x5AA5
        assert eic.repair_suzuki_denso_sh(img) == img

        # Corrupt one byte and verify repair restores 0x5AA5 touching only 0x3FFF8..9.
        bad = bytearray(img)
        bad[0x295DF] ^= 0x01
        rec_bad = eic.verify_suzuki_denso_sh(bad)
        assert rec_bad is not None and rec_bad["ok"] is False
        fixed = eic.repair_suzuki_denso_sh(bad)
        diffs = [i for i, (a, b) in enumerate(zip(bad, fixed)) if a != b]
        assert diffs and all(i in (0x3FFF8, 0x3FFF9) for i in diffs)
        assert eic.verify_suzuki_denso_sh(fixed)["ok"] is True
        assert (0x3FFF8, 2) in eic._checksum_spans("suzuki_denso_sh", [rec])


def test_candidate_rejections_and_bundled_non_sh_files() -> None:
    good = _make_g1_image("BB34BB51")
    # Wrong size
    assert sds.checksum_record(good[:-1]) is None
    assert sds.repair_checksum(good[:-1]) == good[:-1]
    assert not sds.verify_image(good[:-1]).ok

    # Unknown ECU ID
    unk = bytearray(good)
    unk[0x3FFF0:0x3FFF8] = b"BB34BB99"
    assert sds.checksum_record(unk) is None
    assert sds.repair_checksum(unk) == bytes(unk)

    # Bad FF trailer
    bad_ff = bytearray(good)
    bad_ff[0x3FFFF] = 0xFE
    assert sds.checksum_record(bad_ff) is None

    # Blank 0x00 header
    blank = bytearray(sds.FLASH_SIZE)
    blank[0x3FFF0:0x3FFF8] = b"BB34BB51"
    blank[0x3FFFA:0x40000] = b"\xFF" * 6
    assert sds.is_candidate(blank) is False

    # Bundled repo binaries must not match suzuki_denso_sh
    for rel in (
        "docs/STOCK ECU OPEN.bin",
        "docs/Hayabusa gen 3 stock.bin",
        "guzzionboard/xdfs/moto_guzzi/hw310-6404DB51-2016Tuono-stock.bin",
    ):
        p = ROOT / rel
        if p.exists():
            assert eic.verify_suzuki_denso_sh(p.read_bytes()) is None


def test_d47ase02_checksum_only_and_descriptor_summary() -> None:
    raw = _make_d47ase02_image()
    rec = eic.verify_suzuki_denso_sh(raw)
    assert rec is not None and rec["ok"] is True and rec["ecu_id"] == "D47ASE02"

    rep = sds.verify_image(raw)
    assert rep.ok is False
    assert rep.editable is False
    assert rep.checksum is not None and rep.checksum["ok"] is True
    assert "checksum verification only" in rep.blocked_reason

    info = sds.inspect_image(raw, "32920-41G00.bin")
    assert info["map_count"] == 0
    assert info["descriptor_summary"]["lookup_table_offset"] == "0x2C000"
    assert info["descriptor_summary"]["descriptors"] == 8
    assert "D47ASE02" in sds.format_report(info)

    with pytest.raises(ValueError, match="checksum verification only"):
        sds.apply_edits(raw, [])
    with pytest.raises(ValueError, match="checksum verification only"):
        sds.export_xdf(raw)


def test_descriptor_validation_rejects_corruption() -> None:
    good = _make_g1_image()

    # Wrong kind byte
    b = bytearray(good)
    b[0x28304] = 0x29
    assert "kind" in sds.verify_image(sds.repair_checksum(b)).blocked_reason

    # Wrong shape
    b = bytearray(good)
    b[0x28305] = 20
    assert "shape" in sds.verify_image(sds.repair_checksum(b)).blocked_reason

    # z pointer inside code region (< 0x28000)
    b = bytearray(good)
    struct.pack_into(">I", b, 0x28304 + 12, 0x20000)
    assert "outside calibration region" in sds.verify_image(sds.repair_checksum(b)).blocked_reason

    # Overlapping z spans (point F01 descriptor at F00 z)
    b = bytearray(good)
    b[0x28318 : 0x28318 + 20] = b[0x28304 : 0x28304 + 20]
    assert "overlaps" in sds.verify_image(sds.repair_checksum(b)).blocked_reason

    # Non-monotonic X axis (flip first two IAP points of F00)
    b = bytearray(good)
    w0, w1 = struct.unpack_from(">HH", b, 0x296F4)
    struct.pack_into(">HH", b, 0x296F4, w1 - 500, w0)
    assert "monotonic" in sds.verify_image(sds.repair_checksum(b)).blocked_reason


def test_inspect_edits_upstream_bug_guards_and_xdf(tmp_path: Path) -> None:
    raw = _make_g1_image("BB34BB35")
    info = sds.inspect_image(raw, "g1us.bin", map_name="fuel_tps_idle_a_cyl1")
    assert info["verification"]["ok"] is True
    assert info["map_count"] == 49
    assert len(info["scalars"]) == 14
    assert info["scalars"]["clutch_use_neutral_map"]["raw"] == 1
    dwell_info = sds.inspect_image(raw, "g1us.bin", map_name="ign_dwell")["maps"]["ign_dwell"]
    assert dwell_info["z_offset"] == "0x3686E" and dwell_info["cols"] == 9 and dwell_info["rows"] == 18
    assert dwell_info["x_axis"][:3] == [83.0, 99.0, 115.0]
    assert info["diagnostics"]["fuel_tps_idle_a_cyl1_z_offset"] == "0x2DAC6"
    assert info["diagnostics"]["limiters_vb_word_write_detected"] is False
    assert info["diagnostics"]["map_a_vs_b_differing_tables"] == 0
    assert info["scalars"]["fuel_cut_mode"]["label"] == "soft+hard"
    assert info["scalars"]["clt_min"]["temp_c"] == 80.0
    assert info["scalars"]["solenoid_on_low"]["rpm"] == 500

    # Edit fuel_tps_idle_a_cyl1 (0,0), verify 0x2DA6C..0x2DAC5 untouched, and
    # edit fuel_cut_mode 0x80->0xFF preserving adjacent 0x29587 == 0x12.
    res = sds.apply_edits(raw, [
        {"kind": "cell", "map": "fuel_tps_idle_a_cyl1", "row": 0, "col": 0, "raw": 3000},
        {"kind": "scale", "map": "fuel_iap_a_cyl1", "pct": 5.0},
        {"kind": "offset", "map": "ign_a_g56_a", "delta_raw": -3},
        {"kind": "scalar", "name": "fuel_cut_mode", "raw": 0xFF},
        {"kind": "scalar", "name": "fuel_rpm_cut_0", "raw": 1350},
        {"kind": "scalar", "name": "clutch_use_neutral_map", "raw": 0},
        {"kind": "scale", "map": "ign_dwell", "pct": 10.0},
    ])
    out = res.output_bytes
    assert struct.unpack_from(">H", out, 0x2DAC6)[0] == 3000
    assert out[0x2DA6C:0x2DAC6] == raw[0x2DA6C:0x2DAC6]
    assert out[0x29586] == 0xFF and out[0x29587] == 0x12
    assert struct.unpack_from(">H", out, 0x29576)[0] == 1350
    assert out[0x2940C] == 0
    assert out[0x3686E] == 44
    assert sds.verify_image(out).ok is True
    assert res.changed_scalars == 3

    # Detect upstream Limiters.vb 16-bit word overwrite 0x0080.
    buggy = bytearray(raw)
    buggy[0x29586:0x29588] = b"\x00\x80"
    assert sds.inspect_image(bytes(buggy))["diagnostics"]["limiters_vb_word_write_detected"] is True

    # Bounds & validation refusals
    with pytest.raises(ValueError, match="outside"):
        sds.apply_edits(raw, [{"kind": "scale", "map": "fuel_iap_a_cyl1", "pct": 75.0}])
    with pytest.raises(ValueError, match="offset"):
        sds.apply_edits(raw, [{"kind": "scale", "map": "ign_a_g1_a", "pct": 1.0}])
    with pytest.raises(ValueError, match="ignition maps only"):
        sds.apply_edits(raw, [{"kind": "offset", "map": "fuel_tps_a_cyl1", "delta_raw": 1}])
    with pytest.raises(ValueError, match="exceeds"):
        sds.apply_edits(raw, [{"kind": "offset", "map": "ign_a_g1_a", "delta_raw": 40}])
    with pytest.raises(ValueError, match="exceeds"):
        sds.apply_edits(raw, [{"kind": "cell", "map": "ign_a_g1_a", "row": 0, "col": 0, "raw": 100}])
    with pytest.raises(ValueError, match="overlapping"):
        sds.apply_edits(raw, [
            {"kind": "cell", "map": "fuel_tps_a_cyl1", "row": 0, "col": 0, "raw": 2401},
            {"kind": "cell", "map": "fuel_tps_a_cyl1", "row": 0, "col": 0, "raw": 2402},
        ])
    with pytest.raises(ValueError, match="not in allowed"):
        sds.apply_edits(raw, [{"kind": "scalar", "name": "fuel_cut_mode", "raw": 0x00}])

    # Stale checksum requires allow_checksum_repair=True
    stale = bytearray(raw)
    stale[0x3FFF8] ^= 0x01
    with pytest.raises(ValueError, match="allow_checksum_repair"):
        sds.apply_edits(bytes(stale), [])
    repaired = sds.apply_edits(bytes(stale), [], allow_checksum_repair=True)
    assert repaired.output_bytes == raw

    # XDF export & GuzziOnBoard XdfFile round-trip
    xdf_compact = sds.export_xdf(raw, all_maps=False)
    xdf_all = sds.export_xdf(raw, all_maps=True)
    root_all = ET.fromstring(xdf_all)
    assert len(ET.fromstring(xdf_compact).findall("XDFTABLE")) == 25
    assert len(root_all.findall("XDFTABLE")) == 49
    addrs = {
        t.findtext("title"): t.find("./XDFAXIS[@id='z']/EMBEDDEDDATA").attrib["mmedaddress"]
        for t in root_all.findall("XDFTABLE")
    }
    assert addrs["fuel_tps_idle_a_cyl1"] == "0x2DAC6"
    assert addrs["ign_dwell"] == "0x3686E"
    xdf_path = tmp_path / "g1.xdf"
    xdf_path.write_text(xdf_all, encoding="utf-8")
    loaded = maps.XdfFile.from_file(xdf_path)
    assert len(loaded.tables) == 49


def test_workflow_server_cli_and_readiness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from guzzionboard import resources, server

    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    src = tmp_path / "g1eu.bin"
    src.write_bytes(_make_g1_image("BB34BB51"))

    edits = [{"kind": "scalar", "name": "iap_tps_switch_tps", "raw": 80}]
    meta, out_bytes = sdst.preview_suzuki_denso_sh_build(str(src), edits)
    assert meta["writes_file"] is False and meta["flash_ready"] is False
    assert out_bytes[0x294FC] == 80

    # Server route checks
    api = server.Api.__new__(server.Api) if hasattr(server, "Api") else server.AppState.__new__(server.AppState)
    code, body = api.post_tools_suzuki_denso_sh({"action": "verify", "path": str(src)})
    assert code == 200 and body["verification"]["ok"] is True

    code, body = api.post_tools_suzuki_denso_sh({"action": "verify", "path": str(src), "bogus": 1})
    assert code == 400 and "Unknown fields" in body["error"]

    code, body = api.post_tools_suzuki_denso_sh({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": meta["source_sha256"],
        "expected_output_sha256": meta["output_sha256"],
        "confirm": "WRONG",
    })
    assert code == 400 and "confirmation phrase" in body["error"]

    code, body = api.post_tools_suzuki_denso_sh({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": meta["source_sha256"],
        "expected_output_sha256": meta["output_sha256"],
        "confirm": sdst.CONFIRM_BUILD,
    })
    assert code == 200 and body["writes_file"] is True
    assert Path(body["output_path"]).read_bytes() == out_bytes
    assert Path(body["manifest_path"]).exists()

    # Refuse in-place overwrite
    with pytest.raises(ValueError, match="in place"):
        sdst.write_suzuki_denso_sh_file(str(src), str(src), edits)

    # CLI verify + build + export-xdf
    proc = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "suzuki-denso-sh", "verify", str(src)],
        capture_output=True, text=True, check=False, cwd=str(ROOT),
    )
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["verification"]["ecu_id"] == "BB34BB51"

    xdf_out = tmp_path / "cli.xdf"
    proc2 = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "suzuki-denso-sh", "export-xdf", str(src), "--out", str(xdf_out)],
        capture_output=True, text=True, check=False, cwd=str(ROOT),
    )
    assert proc2.returncode == 0 and xdf_out.exists()

    # Readiness catalog entry
    summary = tune_readiness.readiness_report()
    editors = {e["id"]: e for e in summary.get("container_editors", [])}
    assert "suzuki-denso-sh" in editors
    assert editors["suzuki-denso-sh"]["flash_supported"] is False
    assert editors["suzuki-denso-sh"]["hardware_tested"] is False
