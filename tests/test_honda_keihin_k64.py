"""Synthetic tests for offline Honda Keihin CBR250RR MC51 (K64) 1 MiB support.

Zero proprietary binaries or upstream XDFs are bundled. All tests build
minimal 1 MiB synthetic SH7058/SH-2A images containing only reset vectors,
tail envelope, ``MIKRTH`` marker, SH-2 ``mov.l`` literal-pool xrefs, ROM
pointer tables, 20-entry TBW descriptor table, 21-byte TBW key table,
monotonic axes, and populated calibration cells.
"""
from __future__ import annotations

import hashlib
import json
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from guzzionboard import honda_keihin_k64 as k64
from guzzionboard import honda_keihin_k64_tune as k64t
from guzzionboard import server, tune_readiness
from guzzionboard.maps import XdfFile


def _build_synthetic(ecu_id: str) -> bytearray:
    """Synthesize a valid 1 MiB K64 image for the requested profile."""
    prof = k64.PROFILES[ecu_id]
    buf = bytearray(b"\xFF" * k64.FLASH_SIZE)

    # Reset vectors (power-on PC/SP, manual PC/SP).
    struct.pack_into(
        ">4I",
        buf,
        0,
        k64.EXPECTED_RESET_PC,
        k64.EXPECTED_RESET_SP,
        prof.expected_manual_reset_pc,
        k64.EXPECTED_RESET_SP,
    )

    # Bootloader [0, 0x8000) compensating byte at 0x7FFF so boot sum & 0xFF == 0.
    buf[k64.BOOT_END - 1] = 0x00
    buf[k64.BOOT_END - 1] = (-sum(buf[: k64.BOOT_END - 1])) & 0xFF

    # Tail header, 8-byte SW ID, suffix.
    buf[prof.tail_header_offset : prof.tail_header_offset + 12] = k64.TAIL_HEADER_MAGIC
    buf[prof.id_offset : prof.id_offset + 8] = prof.sw_id_raw
    buf[prof.checksum_offset + 1 : prof.checksum_offset + 8] = k64.TAIL_SUFFIX

    # MIKRTH marker & bypass byte (bit 7 clear).
    buf[prof.mikrth_offset : prof.mikrth_offset + 6] = b"MIKRTH"
    buf[prof.bypass_offset] = 0x03

    # Monotonic axes.
    for i in range(k64.TPS_COUNT):
        struct.pack_into(">H", buf, prof.tps_address + i * 2, i * 100)
    for i in range(k64.MAP_COUNT):
        struct.pack_into(">H", buf, prof.map_address + i * 2, 100 + i * 200)
    for i in range(k64.RPM_COUNT):
        struct.pack_into(">H", buf, prof.rpm_address + i * 2, 1000 + i * 400)
    for i in range(k64.TBW_AXIS_COUNT):
        struct.pack_into(">H", buf, prof.tbw_axis_address + i * 2, i * 256)

    # ROM pointer tables.
    for pt in prof.ptr_tables:
        for idx, target in enumerate(pt.entries):
            struct.pack_into(">I", buf, pt.base + idx * 4, target)

    # 20-entry TBW descriptor table & 21-byte key table.
    tbw_base = next(m.z_address for m in prof.maps if m.tbw_key == 0)
    for idx, key in enumerate(k64.TBW_EXPECTED_KEYS):
        off = prof.tbw_desc_offset + idx * k64.TBW_DESC_STRIDE
        struct.pack_into(
            ">III",
            buf,
            off,
            key << 24,
            k64._tbw_map_addr_for_key(tbw_base, key),
            0,
        )
    buf[prof.tbw_key_table_offset : prof.tbw_key_table_offset + len(k64.TBW_KEY_TABLE_EXPECTED)] = (
        k64.TBW_KEY_TABLE_EXPECTED
    )

    # Populate calibration tables and scalars with representative stock-like values.
    for spec in prof.maps:
        if spec.category in ("fuel", "fuel_aux"):
            val = 0 if (ecu_id == "38770-K64-N01" and spec.category == "fuel_aux") else 4000
            for i in range(spec.cells):
                struct.pack_into(">H", buf, spec.z_address + i * 2, val)
        elif spec.category in ("ign", "ign_gear_limit"):
            for i in range(spec.cells):
                struct.pack_into(">H", buf, spec.z_address + i * 2, 240)
        elif spec.category == "soi":
            for i in range(spec.cells):
                buf[spec.z_address + i] = 10
        elif spec.category == "tbw":
            for i in range(spec.cells):
                struct.pack_into(">H", buf, spec.z_address + i * 2, 5000)
        elif spec.category == "rev_limit_scalar":
            struct.pack_into(">H", buf, spec.z_address, 14000)
        elif spec.category == "rev_limit_pair":
            struct.pack_into(">HH", buf, spec.z_address, 13900, 14000)
        elif spec.category == "speed_limit_scalar":
            struct.pack_into(">H", buf, spec.z_address, 18000)
        elif spec.category == "speed_limit_pair":
            struct.pack_into(">HH", buf, spec.z_address, 16320, 16420)

    # Emit SH-2 mov.l @(disp*4, PC), r0 instructions + collision-free literal slots.
    movl_targets: dict[int, int] = {
        prof.bypass_code_ref: prof.bypass_offset,
        prof.tps_code_ref: prof.tps_address,
        prof.map_code_ref: prof.map_address,
        prof.rpm_code_ref: prof.rpm_address,
        prof.tbw_axis_code_ref: prof.tbw_axis_address,
        prof.tbw_desc_code_ref: prof.tbw_desc_offset,
        prof.tbw_key_table_code_ref: prof.tbw_key_table_offset,
    }
    for pt in prof.ptr_tables:
        movl_targets[pt.code_ref] = pt.base
    for spec in prof.maps:
        for i, ref_pc in enumerate(spec.code_refs):
            movl_targets[ref_pc] = spec.z_address + i * 2

    instr_pcs = set(movl_targets)
    used_lits: set[int] = set()
    for pc, target in sorted(movl_targets.items()):
        base = (pc + 4) & ~3
        lit = None
        for disp in range(64, 256):
            cand = base + disp * 4
            if (
                cand not in used_lits
                and cand not in instr_pcs
                and (cand + 2) not in instr_pcs
                and cand + 4 <= (k64.HALF_SIZE if prof.half_populated else k64.FLASH_SIZE)
                and buf[cand : cand + 4] == b"\xFF\xFF\xFF\xFF"
            ):
                lit = cand
                struct.pack_into(">H", buf, pc, 0xD000 | disp)
                struct.pack_into(">I", buf, cand, target)
                used_lits.add(cand)
                break
        assert lit is not None, f"no free literal slot for mov.l @0x{pc:05X}"

    # Application compensating checksum byte so sum([0x8000, 0x100000)) & 0xFF == 0.
    buf[prof.checksum_offset] = 0x00
    buf[prof.checksum_offset] = (-sum(buf[k64.BOOT_END :])) & 0xFF
    return buf


@pytest.mark.parametrize(
    ("ecu_id", "expected_maps", "expected_cs_off"),
    [
        ("38770-K64-N01", 52, 0x7FFF8),
        ("38770-K64-N04", 52, 0x7FFF8),
        ("38770-K64-ND1", 54, 0xFFFF8),
    ],
)
def test_verify_inspect_and_non_overlapping(
    ecu_id: str, expected_maps: int, expected_cs_off: int
) -> None:
    raw = bytes(_build_synthetic(ecu_id))
    rep = k64.verify_image(raw)
    assert rep.ok is True
    assert rep.layout_ok is True
    assert rep.checksum_ok is True
    assert rep.boot_ok is True
    assert rep.app_ok is True
    assert rep.bypass_ok is True
    assert rep.ecu_id == ecu_id
    assert rep.checksum_offset == expected_cs_off
    assert rep.profile is not None
    assert len(rep.profile.maps) == expected_maps

    # Every map span is strictly disjoint and outside the bootloader.
    spans = sorted((m.z_address, m.z_address + m.byte_size, m.name) for m in rep.profile.maps)
    assert spans[0][0] >= k64.BOOT_END
    for (_, end_a, name_a), (start_b, _, name_b) in zip(spans, spans[1:]):
        assert end_a <= start_b, f"{name_a} overlaps {name_b}"

    # Inspect single map returns grid and axes.
    insp = k64.inspect_image(raw, map_name="fuel_map_cyl1")
    assert insp["writes_file"] is False
    assert len(insp["maps"]) == 1
    assert len(insp["maps"][0]["grid"]) == 35
    assert len(insp["maps"][0]["grid"][0]) == 25
    assert len(insp["maps"][0]["x_values"]) == 25
    assert len(insp["maps"][0]["y_values"]) == 35


def test_refuses_wrong_size_and_unknown_sw_id() -> None:
    assert k64.verify_image(b"\xFF" * 1024).ok is False
    buf = _build_synthetic("38770-K64-N04")
    buf[0x7FF5C : 0x7FF64] = b"K64FR04\x00"
    rep = k64.verify_image(buf)
    assert rep.ok is False
    assert rep.sw_id == "K64FR04"
    assert rep.editable is False


def test_refuses_corrupt_bootloader_even_with_repair() -> None:
    buf = _build_synthetic("38770-K64-N04")
    buf[0x100] ^= 0x01
    # Even if we counter-adjust 0x7FFF8 so whole-image sum stays 0, boot sum is non-zero!
    buf[0x7FFF8] = (buf[0x7FFF8] + 0x01) & 0xFF
    rep = k64.verify_image(buf)
    assert rep.boot_ok is False
    assert rep.ok is False
    assert rep.repairable is False
    with pytest.raises(k64.HondaKeihinK64Error, match="bootloader"):
        k64.apply_edits(buf, [], allow_checksum_repair=True)


def test_refuses_bypass_bit_upper_half_and_broken_xrefs() -> None:
    buf = _build_synthetic("38770-K64-N04")
    buf[0x500E7] |= 0x80
    buf[0x7FFF8] = 0
    buf[0x7FFF8] = (-sum(buf[k64.BOOT_END :])) & 0xFF
    rep = k64.verify_image(buf)
    assert rep.bypass_ok is False
    assert rep.ok is False
    assert rep.repairable is False

    buf2 = _build_synthetic("38770-K64-N01")
    buf2[0x80000] = 0xAA
    assert k64.verify_image(buf2).ok is False

    buf3 = _build_synthetic("38770-K64-ND1")
    # Corrupt one pointer-table entry (fuel_map_ptrs[0]).
    struct.pack_into(">I", buf3, 0x4BC14, 0x00000000)
    assert k64.verify_image(buf3).ok is False

    buf4 = _build_synthetic("38770-K64-ND1")
    # Corrupt one SH-2 mov.l opcode.
    struct.pack_into(">H", buf4, 0x0CF4C, 0x0009)
    assert k64.verify_image(buf4).ok is False

    buf5 = _build_synthetic("38770-K64-N04")
    # Corrupt TBW descriptor key table.
    buf5[0x5ABC8] = 99
    assert k64.verify_image(buf5).ok is False


@pytest.mark.parametrize("ecu_id", ["38770-K64-N01", "38770-K64-N04", "38770-K64-ND1"])
def test_apply_edits_and_xdf_export(ecu_id: str) -> None:
    raw = bytes(_build_synthetic(ecu_id))
    edits: list[dict[str, object]] = [
        {"kind": "scale", "map": "fuel_map_cyl1", "pct": 5.0},
        {"kind": "offset", "map": "ign_bank1_cyl1", "delta_raw": -10},
        {"kind": "cell", "map": "tbw_g1_m2", "row": 5, "col": 6, "raw": 5200},
        {"kind": "cell", "map": "soi_table", "row": 2, "col": 3, "raw": 14},
        {"kind": "rev_limit", "map": "rev_limit_5", "resume_rpm": 14100, "cut_rpm": 14300},
        {"kind": "scalar", "map": "rev_limit_1a", "raw": 14250},
    ]
    if ecu_id == "38770-K64-ND1":
        edits.append({"kind": "speed_limit", "map": "speed_limit_2_hyst", "resume_raw": 17000, "cut_raw": 17200})
        edits.append({"kind": "scalar", "map": "speed_limit_2_ceiling", "raw": 19000})
    else:
        edits.append({"kind": "speed_limit", "map": "speed_limit_hyst", "resume_raw": 17000, "cut_raw": 17200})
        edits.append({"kind": "scalar", "map": "speed_limit_ceiling", "raw": 19000})

    res = k64.apply_edits(raw, edits)
    assert res.byte_identical_to_source is False
    assert res.output_bytes[: k64.BOOT_END] == raw[: k64.BOOT_END]
    assert k64.verify_image(res.output_bytes).ok is True

    # No-op edit is byte-identical.
    noop = k64.apply_edits(raw, [])
    assert noop.byte_identical_to_source is True
    assert noop.output_sha256 == noop.source_sha256

    # Clean-room XDF parses back via XdfFile.from_string.
    xml = k64.export_xdf(raw)
    xdf = XdfFile.from_string(xml)
    if ecu_id == "38770-K64-ND1":
        assert len(xdf.tables) == 48 and len(xdf.constants) == 6
    else:
        assert len(xdf.tables) == 47 and len(xdf.constants) == 5
    # Verify excluded items are absent.
    all_titles = {t.title for t in xdf.tables} | {c.title for c in xdf.constants}
    assert "RL6" not in all_titles
    assert not any("immo" in t.lower() or "o2" in t.lower() or "ais" in t.lower() for t in all_titles)


def test_edit_bounds_and_checksum_repair() -> None:
    buf = _build_synthetic("38770-K64-N04")
    # Stale app checksum requires allow_checksum_repair=True.
    buf[0x7FFF8] ^= 0x10
    with pytest.raises(k64.HondaKeihinK64Error, match="allow_checksum_repair"):
        k64.apply_edits(buf, [])
    repaired = k64.apply_edits(buf, [], allow_checksum_repair=True)
    assert k64.verify_image(repaired.output_bytes).ok is True

    raw = repaired.output_bytes
    # Overlapping edits rejected.
    with pytest.raises(k64.HondaKeihinK64Error, match="overlapping"):
        k64.apply_edits(
            raw,
            [
                {"kind": "scale", "map": "fuel_map_cyl1", "pct": 1.0},
                {"kind": "cell", "map": "fuel_map_cyl1", "row": 0, "col": 0, "raw": 4010},
            ],
        )
    # Out-of-bounds scale/offset/rev/speed rejected.
    with pytest.raises(k64.HondaKeihinK64Error):
        k64.apply_edits(raw, [{"kind": "scale", "map": "fuel_map_cyl1", "pct": 30.0}])
    with pytest.raises(k64.HondaKeihinK64Error):
        k64.apply_edits(raw, [{"kind": "offset", "map": "ign_bank1_cyl1", "delta_raw": 120}])
    with pytest.raises(k64.HondaKeihinK64Error):
        k64.apply_edits(
            raw, [{"kind": "rev_limit", "map": "rev_limit_2", "resume_rpm": 14000, "cut_rpm": 14020}]
        )
    with pytest.raises(k64.HondaKeihinK64Error):
        k64.apply_edits(raw, [{"kind": "cell", "map": "rev_limit_1a", "row": 0, "col": 0, "raw": 14000}])


def test_http_api_cli_and_readiness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GUZZIONBOARD_DATA_DIR", str(tmp_path / "data"))
    src = tmp_path / "k64_n04.bin"
    raw = bytes(_build_synthetic("38770-K64-N04"))
    src.write_bytes(raw)
    src_sha = hashlib.sha256(raw).hexdigest()

    app = server.Api.__new__(server.Api)
    code, body = app.post_tools_honda_keihin_k64({"action": "verify", "path": str(src)})
    assert code == 200 and body["verification"]["ok"] is True

    code, body = app.post_tools_honda_keihin_k64({"action": "bogus", "path": str(src)})
    assert code == 400
    code, body = app.post_tools_honda_keihin_k64({"action": "verify", "path": str(src), "extra": 1})
    assert code == 400

    edits = [{"kind": "scalar", "map": "rev_limit_1a", "raw": 14100}]
    code, prev = app.post_tools_honda_keihin_k64(
        {"action": "preview", "path": str(src), "edits": edits}
    )
    assert code == 200 and prev["writes_file"] is False

    # Wrong confirm phrase fails.
    code, _ = app.post_tools_honda_keihin_k64(
        {
            "action": "build",
            "path": str(src),
            "edits": edits,
            "expected_source_sha256": src_sha,
            "expected_output_sha256": prev["output_sha256"],
            "confirm": "NOPE",
        }
    )
    assert code == 400

    # Valid build writes .bin + .json manifest.
    code, built = app.post_tools_honda_keihin_k64(
        {
            "action": "build",
            "path": str(src),
            "edits": edits,
            "expected_source_sha256": src_sha,
            "expected_output_sha256": prev["output_sha256"],
            "confirm": k64t.CONFIRM_BUILD,
        }
    )
    assert code == 200 and built["writes_file"] is True
    assert Path(built["output_path"]).is_file()
    assert Path(built["manifest_path"]).is_file()
    assert k64.verify_image(Path(built["output_path"]).read_bytes()).ok is True

    # export-xdf via HTTP API.
    code, xdf_res = app.post_tools_honda_keihin_k64({"action": "export-xdf", "path": str(src)})
    assert code == 200 and Path(xdf_res["xdf_path"]).is_file()

    # CLI verify + inspect --text + build + export-xdf.
    out_bin = tmp_path / "out.bin"
    out_xdf = tmp_path / "out.xdf"
    r = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "honda-keihin-k64", "verify", str(src)],
        capture_output=True, text=True, check=False,
    )
    assert r.returncode == 0
    assert json.loads(r.stdout)["verification"]["ecu_id"] == "38770-K64-N04"

    r = subprocess.run(
        [
            sys.executable, "-m", "guzzionboard", "honda-keihin-k64", "build",
            str(src), "--edits", json.dumps(edits), "--out", str(out_bin),
        ],
        capture_output=True, text=True, check=False,
    )
    assert r.returncode == 0 and out_bin.is_file()

    r = subprocess.run(
        [
            sys.executable, "-m", "guzzionboard", "honda-keihin-k64", "export-xdf",
            str(src), "--out", str(out_xdf),
        ],
        capture_output=True, text=True, check=False,
    )
    assert r.returncode == 0 and out_xdf.is_file()

    # In-place overwrite refused.
    r = subprocess.run(
        [
            sys.executable, "-m", "guzzionboard", "honda-keihin-k64", "build",
            str(src), "--edits", json.dumps(edits), "--out", str(src), "--force",
        ],
        capture_output=True, text=True, check=False,
    )
    assert r.returncode == 2

    # Readiness report exposes honda-keihin-k64 with flash_supported=False, hardware_tested=False.
    rep = tune_readiness.readiness_report()
    entry = next(e for e in rep["container_editors"] if e["id"] == "honda-keihin-k64")
    assert entry["editable_map_ids"] == 3
    assert entry["flash_supported"] is False
    assert entry["hardware_tested"] is False
