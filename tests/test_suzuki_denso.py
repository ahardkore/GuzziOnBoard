"""Tests for Suzuki 1 MiB Denso M32R offline checksum, editing, XDF, CLI, and API."""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

import pytest

from guzzionboard import ecu_image_checksums as cs
from guzzionboard import maps, resources, server, tune_readiness
from guzzionboard import suzuki_denso as sd
from guzzionboard import suzuki_denso_tune as sdt
from guzzionboard.__main__ import main

ROOT = Path(__file__).resolve().parent.parent
STOCK = ROOT / "docs" / "STOCK ECU OPEN.bin"
BOOST = ROOT / "docs" / "Boost map ON Legacy.bin"
GEN3 = ROOT / "docs" / "Hayabusa gen 3 stock.bin"


def _stock_k8_bytes() -> bytes:
    """Restore the two K8Advsettings.vb TOS-bug bytes to recover clean K8.bin."""
    if not STOCK.exists():
        pytest.skip(f"optional OEM research binary fixture absent: {STOCK.name}")
    buf = bytearray(STOCK.read_bytes())
    assert buf[0x04069] == 0x9A and buf[0x04761] == 0x9A
    buf[0x04069] = 0x80
    buf[0x04761] = 0x80
    return bytes(buf)


def test_registry_and_non_matching_images_rejected():
    assert "suzuki_denso_m32r" in cs.VERIFIERS
    assert "suzuki_denso_m32r" in cs.REPAIRERS
    assert "suzuki_denso_m32r" in cs.ALGORITHM_METADATA
    assert cs.ALGORITHM_METADATA["suzuki_denso_m32r"]["source"].startswith("https://")
    assert len(sd.PROFILES) == 24
    assert len(sd.CHECKSUM_KNOWN_IDS) == 26
    assert cs.verify_suzuki_denso_m32r(bytes(0x100000)) is None
    assert cs.verify_suzuki_denso_m32r(b"\xFF" * 0x100000) is None
    assert cs.verify_suzuki_denso_m32r(bytes(0x40000)) is None
    if GEN3.exists():
        assert cs.verify_suzuki_denso_m32r(GEN3.read_bytes()) is None
    # 1 MiB image with a Honda marker (no DJ*SE* ID) must never match.
    honda = bytearray(0x100000)
    honda[:8] = b"\x01\x02\x03\x04\x05\x06\x07\x08"
    honda[0xFFFFA:] = b"\xFF" * 6
    honda[0xFFFF0:0xFFFF8] = b"MIKRTH01"
    assert cs.verify_suzuki_denso_m32r(bytes(honda)) is None


def test_bundled_hayabusa_pair_and_recovered_k8_checksum():
    if not STOCK.exists() or not BOOST.exists():
        pytest.skip("optional OEM Hayabusa binary fixtures absent")
    stock_raw = STOCK.read_bytes()
    assert hashlib.sha256(stock_raw).hexdigest() == sd.BUNDLED_STOCK_SHA256
    rec = cs.verify_suzuki_denso_m32r(stock_raw)
    assert rec is not None
    assert rec["ecu_id"] == "DJ18SE11"
    assert rec["stored"] == 0x710D
    assert rec["computed"] == 0x70D9
    assert rec["sum16"] == 0x5AD9
    assert rec["ok"] is False

    # Restoring the 2 K8Advsettings bug bytes yields exact upstream K8.bin with sum16 == 0x5AA5.
    k8 = _stock_k8_bytes()
    assert hashlib.sha256(k8).hexdigest() == sd.UPSTREAM_K8_SHA256
    k8_rec = cs.verify_suzuki_denso_m32r(k8)
    assert k8_rec is not None and k8_rec["ok"] is True
    assert k8_rec["stored"] == 0x710D and k8_rec["sum16"] == 0x5AA5
    assert cs.repair_suzuki_denso_m32r(k8) == k8

    # Repairing STOCK itself updates only 0xFFFF8..0xFFFF9 from 0x710D to 0x70D9.
    repaired = cs.repair_suzuki_denso_m32r(stock_raw)
    diffs = [i for i, (a, b) in enumerate(zip(stock_raw, repaired)) if a != b]
    assert diffs == [0xFFFF8, 0xFFFF9]
    assert struct.unpack_from(">H", repaired, 0xFFFF8)[0] == 0x70D9
    assert cs.verify_suzuki_denso_m32r(repaired)["ok"] is True

    # Inspect catches all 282 slots / 270 unique maps and both diagnostics.
    info = sd.inspect_image(stock_raw, str(STOCK), map_name="fuel_tps_gear_c1_ms0_a")
    assert info["verification"]["layout_ok"] is True
    assert info["verification"]["map_slots"] == 282
    assert info["verification"]["unique_maps"] == 270
    assert info["verification"]["editable"] is False
    assert info["diagnostics"]["k8_advsettings_tos_bug_bytes"] is True
    assert info["diagnostics"]["sum16_if_tos_bytes_0x80"] == "0x5AA5"
    assert info["diagnostics"]["boostfuel_patch_region_populated"] is False
    assert info["scalars"]["fuel_rpm_cut_0"]["raw"] == 0x0554
    assert info["scalars"]["abc_mode_selectable"]["raw"] == 0xFF
    assert len(info["maps"]["fuel_tps_gear_c1_ms0_a"]["raw_grid"]) > 0
    assert "ign_g0_c4_ms0_a" in info["maps"]["ign_g0_c1_ms0_a"]["shared_aliases"]
    assert "hardware_tested=False" in sd.format_report(info)

    boost_info = sd.inspect_image(BOOST.read_bytes(), str(BOOST))
    assert boost_info["verification"]["layout_ok"] is True
    assert boost_info["diagnostics"]["boostfuel_patch_region_populated"] is True
    assert boost_info["scalars"]["abc_mode_selectable"]["raw"] == 0x00


def test_apply_edits_bounds_alias_guard_and_roundtrip():
    if not STOCK.exists():
        pytest.skip(f"optional OEM research binary fixture absent: {STOCK.name}")
    stock_raw = STOCK.read_bytes()
    # Stale checksum is refused without allow_checksum_repair=True.
    with pytest.raises(ValueError, match="allow_checksum_repair"):
        sd.apply_edits(stock_raw, [{"kind": "scalar", "name": "abc_mode_selectable", "raw": 0}])

    k8 = _stock_k8_bytes()
    # Empty edit is byte-identical on a clean image.
    noop = sd.apply_edits(k8, [])
    assert noop.byte_identical_to_source is True
    assert noop.changed_bytes == 0

    # Aliased neutral ignition slots (paired outer cylinders 1 & 4) are rejected.
    with pytest.raises(ValueError, match="conflicting edit"):
        sd.apply_edits(
            k8,
            [
                {"kind": "cell", "map": "ign_g0_c1_ms0_a", "row": 0, "col": 0, "raw": 50},
                {"kind": "cell", "map": "ign_g0_c4_ms0_a", "row": 0, "col": 0, "raw": 51},
            ],
        )

    # Out-of-bounds edits refused.
    with pytest.raises(ValueError, match="outside"):
        sd.apply_edits(k8, [{"kind": "scale", "map": "fuel_tps_gear_c1_ms0_a", "pct": 99.0}])
    with pytest.raises(ValueError, match="exceeds"):
        sd.apply_edits(k8, [{"kind": "offset", "map": "ign_g1_c1_ms0_a", "delta_raw": 40}])
    with pytest.raises(ValueError, match="not in allowed"):
        sd.apply_edits(k8, [{"kind": "scalar", "name": "abc_mode_selectable", "raw": 0x42}])

    # Combined scale + offset + scalar edit updates only targeted bytes + 0xFFFF8.
    res = sd.apply_edits(
        k8,
        [
            {"kind": "scale", "map": "fuel_tps_gear_c1_ms0_a", "pct": 2.0},
            {"kind": "offset", "map": "ign_g1_c1_ms0_a", "delta_raw": -2},
            {"kind": "scalar", "name": "warmup_thermostat", "raw": 0x8F},
        ],
    )
    assert res.hardware_tested is False and res.flash_ready is False
    assert res.changed_scalars == 1
    assert res.changed_cells > 0
    assert res.checksum_updated is True
    assert cs.verify_suzuki_denso_m32r(res.output_bytes)["ok"] is True
    assert res.output_bytes[0x72531] == 0x8F

    # DJ65SE00 profile shifts all five DJ64SE01 pointer bases by +0x14.
    p64 = sd.PROFILES["DJ64SE01"]
    p65 = sd.PROFILES["DJ65SE00"]
    assert (p65.stp_first, p65.ign_first, p65.inj_bal_first, p65.fuel_first, p65.stp_fuel_first) == (
        p64.stp_first + 0x14, p64.ign_first + 0x14, p64.inj_bal_first + 0x14,
        p64.fuel_first + 0x14, p64.stp_fuel_first + 0x14,
    )
    assert p65.ign_groups == 4

    # All 24 profiles carry STP bases (258 or 282 slots) and profile-scoped scalars (12 or 13).
    for eid, prof in sd.PROFILES.items():
        assert prof.stp_first is not None and prof.stp_fuel_first is not None, eid
        assert len(sd._iter_profile_slots(prof)) in (258, 282), eid
        expected_scalars = 12 if prof.family == "hayabusa_gen2" else 13
        assert len(prof.scalars) == expected_scalars, eid
    assert sd.PROFILES["DJE4SE01"].scalars["fuel_rpm_cut_0"].offset == 0x78EA2
    assert sd.PROFILES["DJF4SE00"].scalars["fuel_cut_mode"].offset == 0x790C5
    assert sd.PROFILES["DJ47SE01"].scalars["fuel_cut_mode"].offset == 0x74BC6

    # Gen 2 crossed inverse-RPM ordering is refused (larger raw = lower RPM).
    with pytest.raises(ValueError, match="scalar ordering violated"):
        sd.apply_edits(k8, [{"kind": "scalar", "name": "fuel_rpm_cut_1", "raw": 0x0554}])
    with pytest.raises(ValueError, match="scalar ordering violated"):
        sd.apply_edits(k8, [{"kind": "scalar", "name": "ign_rpm_cut_1", "raw": 0x051E}])

    # Checksum-only ID (DJ65SE10) is refused for editing.
    dj65 = bytearray(k8)
    dj65[0xFFFF0:0xFFFF8] = b"DJ65SE10"
    dj65_rep = cs.repair_suzuki_denso_m32r(bytes(dj65))
    assert cs.verify_suzuki_denso_m32r(dj65_rep)["ok"] is True
    with pytest.raises(ValueError, match="checksum verification only"):
        sd.apply_edits(dj65_rep, [])


def test_xdf_export_renders_via_maps_module():
    if not STOCK.exists():
        pytest.skip(f"optional OEM research binary fixture absent: {STOCK.name}")
    stock_raw = STOCK.read_bytes()
    compact_xml = sd.export_xdf(stock_raw)
    xf = maps.XdfFile.from_string(compact_xml)
    assert 15 <= len(xf.tables) <= 30
    rendered = xf.render(stock_raw)
    assert len(rendered["tables"]) == len(xf.tables)

    full_xml = sd.export_xdf(stock_raw, all_maps=True)
    xf_full = maps.XdfFile.from_string(full_xml)
    assert len(xf_full.tables) == 270


def test_api_cli_and_readiness_container_editor(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    src = tmp_path / "k8.bin"
    k8 = _stock_k8_bytes()
    src.write_bytes(k8)

    # Readiness lists suzuki-denso-m32r under container_editors.
    rep = tune_readiness.readiness_report()
    editors = {e["id"]: e for e in rep["container_editors"]}
    assert "suzuki-denso-m32r" in editors
    assert editors["suzuki-denso-m32r"]["hardware_tested"] is False

    # Server route wired & preview -> confirmed build round-trip.
    assert server.ROUTES_POST["/api/tools/suzuki-denso"] == "post_tools_suzuki_denso"
    api = server.Api.__new__(server.Api)
    st, info = api.post_tools_suzuki_denso({"action": "verify", "path": str(src)})
    assert st == 200 and info["verification"]["ok"] is True

    edits = [{"kind": "scalar", "name": "abc_mode_selectable", "raw": 0x00}]
    st, prev = api.post_tools_suzuki_denso({"action": "preview", "path": str(src), "edits": edits})
    assert st == 200 and prev["writes_file"] is False and prev["changed_scalars"] == 1

    st, bad = api.post_tools_suzuki_denso({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": prev["source_sha256"],
        "expected_output_sha256": prev["output_sha256"],
        "confirm": "WRONG",
    })
    assert st == 400 and "error" in bad

    st, built = api.post_tools_suzuki_denso({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": prev["source_sha256"],
        "expected_output_sha256": prev["output_sha256"],
        "confirm": sdt.CONFIRM_BUILD,
    })
    assert st == 200 and built["writes_file"] is True
    assert Path(built["output_path"]).is_file()
    assert Path(built["manifest_path"]).is_file()

    # CLI verify (exit 0 on clean K8, exit 1 on stale STOCK) + build + export-xdf.
    assert main(["suzuki-denso", "verify", str(src)]) == 0
    capsys.readouterr()
    assert main(["suzuki-denso", "verify", str(STOCK)]) == 1
    capsys.readouterr()
    out_bin = tmp_path / "out.bin"
    out_xdf = tmp_path / "out.xdf"
    assert main(["suzuki-denso", "build", str(src), "--edits", json.dumps(edits), "--out", str(out_bin)]) == 0
    assert out_bin.is_file()
    assert main(["suzuki-denso", "export-xdf", str(src), "--out", str(out_xdf)]) == 0
    assert out_xdf.is_file()


def test_sibling_scalar_edit_and_ordering_synthetic():
    """Verify non-Gen-2 sibling inspect/edit/refusals without bundling proprietary dumps."""
    import struct as _st

    prof = sd.PROFILES["DJE4SE01"]
    buf = bytearray(sd.FLASH_SIZE)
    buf[0:4] = b"SYN1"  # non-blank header for is_candidate()
    buf[sd.ECU_ID_OFFSET:sd.ECU_ID_OFFSET + 8] = b"DJE4SE01"
    buf[0xFFFFA:sd.FLASH_SIZE] = b"\xFF" * 6
    # Build minimal valid 3-D descriptors + monotonic axes + distinct data spans.
    x_inc, x_dec, y_inc = 0x90000, 0x90020, 0x90040
    _st.pack_into(">2H", buf, x_inc, 0x4000, 0x8000)
    _st.pack_into(">2H", buf, x_dec, 0x8000, 0x4000)
    _st.pack_into(">2H", buf, y_inc, 0x1000, 0x2000)
    desc_cursor, data_cursor = 0x80000, 0xA0000
    for _name, _cat, ptr_off, bits, is_dec, _compact in sd._iter_profile_slots(prof):
        kind = 0x2A if bits == 16 else 0x29
        _st.pack_into(">BBBxIIIxxxx", buf, desc_cursor, kind, 2, 2, x_dec if is_dec else x_inc, y_inc, data_cursor)
        _st.pack_into(">I", buf, ptr_off, desc_cursor)
        sz = 4 * (bits // 8)
        buf[data_cursor:data_cursor + sz] = b"\x00\x80" * 4 if bits == 16 else b"\x80" * 4
        desc_cursor += 20
        data_cursor += sz

    # Populate stock-like GSX-R600 L1+ limiters + adjacent 0x12 byte after fuel_cut_mode.
    _st.pack_into(">8H", buf, 0x78EA2, 972, 971, 969, 968, 1132, 1128, 997, 993)
    _st.pack_into(">2H", buf, 0x7434C, 959, 955)
    buf[0x790C5:0x790CA] = bytes((0x80, 0x12, 0xFF, 0x00, 0x80))
    img = cs.repair_suzuki_denso_m32r(bytes(buf))

    info = sd.inspect_image(img, "synth_dje4se01.bin")
    assert info["verification"]["ok"] is True
    assert info["verification"]["map_slots"] == 282
    assert len(info["scalars"]) == 13
    assert info["scalars"]["fuel_cut_mode"]["label"] == "soft+hard"

    # Valid edit updates fuel_cut_mode (1 byte only, leaving 0x12 intact) + neutral limiter + STP cell.
    res = sd.apply_edits(img, [
        {"kind": "scalar", "name": "fuel_cut_mode", "raw": 0xFF},
        {"kind": "scalar", "name": "fuel_rpm_cut_neutral_on", "raw": 990},
        {"kind": "scalar", "name": "fuel_gear_limiter", "raw": 0x80},
        {"kind": "cell", "map": "stp_open_g0_ms0_a", "row": 0, "col": 0, "raw": 0x90},
    ])
    assert res.changed_scalars == 3 and res.changed_cells == 1
    assert res.output_bytes[0x790C5] == 0xFF and res.output_bytes[0x790C6] == 0x12
    assert res.output_bytes[0x790C7] == 0xFF and res.output_bytes[0x790C8] == 0x80
    assert cs.verify_suzuki_denso_m32r(res.output_bytes)["ok"] is True

    # Gen 2-only scalar, out-of-range RPM, and crossed hysteresis pair are refused.
    with pytest.raises(ValueError, match="unknown scalar"):
        sd.apply_edits(img, [{"kind": "scalar", "name": "abc_mode_selectable", "raw": 0}])
    with pytest.raises(ValueError, match="outside"):
        sd.apply_edits(img, [{"kind": "scalar", "name": "fuel_rpm_cut_3", "raw": 500}])
    with pytest.raises(ValueError, match="scalar ordering violated"):
        sd.apply_edits(img, [{"kind": "scalar", "name": "fuel_rpm_cut_neutral_on", "raw": 997}])
    with pytest.raises(ValueError, match="scalar ordering violated"):
        sd.apply_edits(img, [{"kind": "scalar", "name": "fuel_rpm_cut_5", "raw": 1132}])
