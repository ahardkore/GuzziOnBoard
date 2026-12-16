"""Tests for Suzuki 2 MiB Denso RH850 (R7F701201) offline verifier, editor, and LE descriptors."""
from __future__ import annotations

import json
import struct
from pathlib import Path

import pytest

from guzzionboard import (
    denso_lookup,
    resources,
    server,
    tune_readiness,
)
from guzzionboard import ecu_image_checksums as eic
from guzzionboard import suzuki_denso_rh850 as sdr
from guzzionboard import suzuki_denso_rh850_tune as sdrt
from guzzionboard.__main__ import main as cli_main
from guzzionboard.maps import XdfFile

REPO_ROOT = Path(__file__).resolve().parent.parent
BUNDLED_SCRAMBLED = REPO_ROOT / "docs" / "Hayabusa gen 3 stock.bin"


def _stamp_trailer(
    buf: bytearray,
    *,
    ecu_id: str = "5JCZSJ10",
    header_id: str = "ECM-010L0-0",
    cvn: int = 0xB159,
) -> None:
    buf[sdr.HDR_ID_OFFSET : sdr.HDR_ID_OFFSET + sdr.HDR_ID_LEN] = header_id.encode("ascii")
    struct.pack_into("<IIH", buf, sdr.F1_DESC_OFFSET, sdr.F1_START, sdr.F1_END_INCL, 0)
    for off in sdr.MAGIC_OFFSETS:
        buf[off : off + 4] = sdr.MAGIC_BYTES
    buf[sdr.ECU_ID_OFFSET : sdr.ECU_ID_OFFSET + sdr.ECU_ID_LEN] = ecu_id.encode("ascii")
    struct.pack_into("<H", buf, sdr.CVN_OFFSET, cvn)
    struct.pack_into("<II", buf, sdr.F3_DESC_OFFSET, sdr.F3_START, sdr.F3_END_INCL)
    struct.pack_into("<I", buf, sdr.F3_TAIL_ONE_OFFSET, 1)


def _make_rh850_mapped_image(
    ecu_id: str,
    map_specs: dict[str, sdr.MapSpec],
    scalar_specs: dict[str, sdr.ScalarSpec],
    stock_raw: dict[str, int],
    *,
    cursor_start: int,
    cvn: int,
) -> bytes:
    buf = bytearray(b"\xFF" * sdr.FLASH_SIZE)
    # Non-blank, low-entropy plaintext code header at 0x10000
    buf[0x10000:0x10020] = bytes(range(32))

    cursor = cursor_start
    for spec in map_specs.values():
        x_addr = cursor
        for i in range(spec.cols):
            val = (40000 - i * 800) if spec.x_decreasing else (200 + i * 800)
            struct.pack_into("<H", buf, x_addr + i * 2, val)
        cursor += spec.cols * 2
        if cursor & 1:
            cursor += 1
        y_addr = cursor
        for i in range(spec.rows):
            struct.pack_into("<H", buf, y_addr + i * 2, 2048 + i * 512)
        cursor += spec.rows * 2
        if cursor & 1:
            cursor += 1
        z_addr = cursor
        if spec.kind == 0x29:
            for i in range(spec.rows * spec.cols):
                buf[z_addr + i] = 120 + (i % 10)
            cursor += spec.rows * spec.cols
        else:
            for i in range(spec.rows * spec.cols):
                struct.pack_into("<H", buf, z_addr + i * 2, 2000 + (i % 50))
            cursor += spec.rows * spec.cols * 2
        if cursor & 1:
            cursor += 1
        assert cursor < sdr.CAL_END
        struct.pack_into(
            "<BBBxIIIxxxx",
            buf,
            spec.desc_offset,
            spec.kind,
            spec.cols,
            spec.rows,
            x_addr,
            y_addr,
            z_addr,
        )

    for name, sc in scalar_specs.items():
        struct.pack_into("<H", buf, sc.offset, stock_raw[name])

    _stamp_trailer(buf, ecu_id=ecu_id, cvn=cvn)
    return sdr.repair_checksum(buf)


def _make_gen3_image(ecu_id: str = "5JCZSJ10", cvn: int = 0xB159) -> bytes:
    stock_rpm = {
        "rev_limit_fuel_off": 11100,
        "rev_limit_fuel_on": 11200,
        "rev_limit_neutral_fuel_off": 10700,
        "rev_limit_neutral_fuel_on": 10800,
        "rev_limit_neutral_alt_fuel_off": 10700,
        "rev_limit_neutral_alt_fuel_on": 10800,
        "rev_limit_ign_off": 11900,
        "rev_limit_ign_on": 12000,
    }
    return _make_rh850_mapped_image(
        ecu_id,
        sdr.GEN3_MAPS,
        sdr.GEN3_SCALARS,
        {k: int(round(v * sdr.RPM_SCALE)) for k, v in stock_rpm.items()},
        cursor_start=0x190000,
        cvn=cvn,
    )


def _make_gsxr_m7_image(ecu_id: str = "8J16ST01", cvn: int = 0x3336) -> bytes:
    stock_raw = {
        "rev_limit_prog_s1_off": 36847,
        "rev_limit_prog_s1_on": 36848,
        "rev_limit_prog_s2_off": 36849,
        "rev_limit_prog_s2_on": 36850,
        "rev_limit_prog_s3_off": 36851,
        "rev_limit_prog_s3_on": 36923,
        "rev_limit_prog_s4_off": 36995,
        "rev_limit_prog_s4_on": 37138,
        "rev_limit_prog_cold_s1_off": 25343,
        "rev_limit_prog_cold_s1_on": 25344,
        "rev_limit_prog_cold_s2_off": 25345,
        "rev_limit_prog_cold_s2_on": 25346,
        "rev_limit_prog_cold_s3_off": 25347,
        "rev_limit_prog_cold_s3_on": 25413,
        "rev_limit_prog_cold_s4_off": 25464,
        "rev_limit_prog_cold_s4_on": 25600,
        "rev_limit_neutral_fuel_off": 36365,
        "rev_limit_neutral_fuel_on": 36467,
        "rev_limit_neutral_alt_fuel_off": 25464,
        "rev_limit_neutral_alt_fuel_on": 25600,
        "rev_limit_ign_off": 37499,
        "rev_limit_ign_on": 37647,
    }
    raw = bytearray(_make_rh850_mapped_image(
        ecu_id,
        sdr.GSXR_M7_MAPS,
        sdr.GSXR_M7_SCALARS,
        stock_raw,
        cursor_start=0x176000,
        cvn=cvn,
    ))
    # Disabled factory single in-gear fuel-cut sentinel (25400/25500 RPM)
    struct.pack_into("<HH", raw, 0x154C34, 0xFE00, 0xFF00)
    return sdr.repair_checksum(raw)


def _make_small_inline_image() -> bytes:
    buf = bytearray(b"\xFF" * sdr.FLASH_SIZE)
    buf[0x10000:0x10020] = bytes(range(32))
    # Embed 2 inline LE descriptors (one 3-D, one 2-D)
    struct.pack_into("<3H", buf, 0x160000, 100, 200, 300)
    struct.pack_into("<2H", buf, 0x160010, 1000, 2000)
    struct.pack_into("<6H", buf, 0x160020, 10, 20, 30, 40, 50, 60)
    struct.pack_into("<BBBxIIIxxxx", buf, 0x151000, 0x2A, 3, 2, 0x160000, 0x160010, 0x160020)

    struct.pack_into("<4H", buf, 0x160100, 10, 20, 30, 40)
    struct.pack_into("<4H", buf, 0x160110, 1, 2, 3, 4)
    struct.pack_into("<BBxxIIxxxx", buf, 0x151020, 0x0A, 4, 0x160100, 0x160110)

    _stamp_trailer(buf, ecu_id="8J16ST01", cvn=0x3336)
    return sdr.repair_checksum(buf)


def test_denso_lookup_little_endian_and_inline_scan() -> None:
    raw = _make_small_inline_image()
    entries = denso_lookup.scan_inline_entries(raw, start=sdr.CAL_START, end=sdr.CAL_END)
    assert len(entries) == 2
    e3, e2 = entries
    assert (e3.is_3d, e3.cols, e3.rows, e3.offset) == (True, 3, 2, 0x151000)
    assert (e2.is_3d, e2.cols, e2.rows, e2.offset) == (False, 4, 1, 0x151020)
    assert denso_lookup.read_axis(raw, e3, "x", byteorder="little") == [100.0, 200.0, 300.0]
    assert denso_lookup.check_axes(raw, e3, byteorder="little")["ordered"] is True
    # Non-zero trailing padding byte rejects the 2-D entry
    bad = bytearray(raw)
    bad[0x151020 + 2] = 0x01
    assert len(denso_lookup.scan_inline_entries(bad, start=sdr.CAL_START, end=sdr.CAL_END)) == 1
    with pytest.raises(denso_lookup.DensoLayoutError):
        denso_lookup.read_entry(raw, 0x151000, byteorder="middle")


def test_checksum_roundtrip_spans_and_cvn_preservation() -> None:
    assert sdr.crc16_ccitt_false(b"123456789") == 0x29B1
    raw = _make_gen3_image("5JCZSJB0", cvn=0xB9B9)
    rec = eic.verify_suzuki_denso_rh850(raw)
    assert rec is not None and rec["ok"] is True and rec["ecu_id"] == "5JCZSJB0"
    assert rec["cvn_constant"] == 0xB9B9 and rec["cvn_untouched"] is True

    # Mutate a calibration byte and verify computed fields & proposals
    mut = bytearray(raw)
    mut[0x1542C4] ^= 0x01
    r_mut = eic.verify_suzuki_denso_rh850(mut)
    assert r_mut is not None and r_mut["ok"] is False
    fixed = eic.repair_suzuki_denso_rh850(mut)
    r_fix = eic.verify_suzuki_denso_rh850(fixed)
    assert r_fix is not None and r_fix["ok"] is True
    assert r_fix["field1_stored"] == r_mut["field1_computed"]
    assert r_fix["field3_w0_stored"] == r_mut["field3_w0_computed"]
    assert r_fix["field3_w1_stored"] == r_mut["field3_w1_computed"]
    assert fixed[sdr.CVN_OFFSET : sdr.CVN_OFFSET + 2] == raw[sdr.CVN_OFFSET : sdr.CVN_OFFSET + 2]

    # Verify _checksum_spans covers exactly the 10 bytes (0x1FFAFE..FF + 0x1FFEF8..FF)
    assert eic._checksum_spans("suzuki_denso_rh850", [r_mut]) == [(0x1FFAFE, 2), (0x1FFEF8, 8)]
    props = eic.proposals(raw, bytes(mut))
    assert any(p["family"] == "suzuki_denso_rh850" for p in props)

    # Reject unknown ECU ID, wrong size, blank code header, or bad trailer
    assert eic.verify_suzuki_denso_rh850(b"\xFF" * 16) is None
    unk = bytearray(raw)
    unk[sdr.ECU_ID_OFFSET : sdr.ECU_ID_OFFSET + 8] = b"ZZZZ9999"
    assert eic.verify_suzuki_denso_rh850(unk) is None
    blank = bytearray(raw)
    blank[0x10000:0x10100] = b"\xFF" * 0x100
    assert eic.verify_suzuki_denso_rh850(blank) is None


def test_bundled_scrambled_hayabusa_gen3_refused() -> None:
    if not BUNDLED_SCRAMBLED.is_file():
        pytest.skip("bundled docs/Hayabusa gen 3 stock.bin absent")
    raw = BUNDLED_SCRAMBLED.read_bytes()
    rec = eic.verify_suzuki_denso_rh850(raw)
    assert rec is not None
    assert rec["ecu_id"] == "5JCXSJ10"
    assert rec["ok"] is False
    assert rec["code_region_plaintext"] is False
    assert rec["boot_region_erased_ff"] is False
    assert rec["code_entropy_0x10000"] > 7.9
    # Repair refuses scrambled reads without changing a single byte
    assert eic.repair_suzuki_denso_rh850(raw) == raw
    rep = sdr.verify_image(raw)
    assert rep.ok is False and rep.editable is False
    assert "non-plaintext" in rep.blocked_reason
    info = sdr.inspect_image(raw, BUNDLED_SCRAMBLED.name)
    assert info["descriptor_summary"]["descriptors"] == 748
    assert info["descriptor_summary"]["overlapping_data"] is False


def test_all_hayabusa_gen3_profiles_verified_and_editable() -> None:
    expected = {
        "5JCZSJ00": "32990-10L0*",
        "5JCZSJ10": "32990-10L1*",
        "5JCZSJ20": "32990-10L2*",
        "5JCZSJ30": "32990-10L3*",
        "5JCZSJ40": "32990-10L4*",
        "5JCZSJA0": "32920-10LA*",
        "5JCZSJB0": "32920-10LB*",
        "5JCZSNC0": "32920-10LC*",
    }
    assert len(sdr.PROFILES) == 12
    assert len(sdr.CHECKSUM_KNOWN_IDS) == 13
    for eid, part_hint in expected.items():
        raw = _make_gen3_image(eid, cvn=0x8333)
        rec = eic.verify_suzuki_denso_rh850(raw)
        assert rec is not None and rec["ok"] is True and rec["ecu_id"] == eid
        rep = sdr.verify_image(raw)
        assert rep.ok is True and rep.editable is True and rep.map_count == 43
        assert rep.profile is not None
        assert rep.profile.family == "hayabusa_gen3"
        assert rep.profile.part_hint == part_hint
        res = sdr.apply_edits(raw, [{"kind": "scalar", "name": "rev_limit_fuel_on", "rpm": 11250}])
        assert res.cvn_preserved and res.checksum_updated
        assert sdr.verify_image(res.output_bytes).ok is True
        xdf_text = sdr.export_xdf(raw, all_maps=False)
        if eid in sdr.EXT_STOCK_IDS:
            assert sdr.EXT_STOCK_COMMIT[:8] in xdf_text
        else:
            assert sdr.EXT_STOCK_COMMIT[:8] not in xdf_text
        xf = XdfFile.from_string(xdf_text)
        assert len(xf.tables) == 29 and len(xf.constants) == 8


def test_gsxr_m7_editable_maps_scalars_bounds_and_xdf() -> None:
    for eid in ("8J16ST01", "8J16ST11", "8J16ST21", "8J16ST30"):
        raw = _make_gsxr_m7_image(eid)
        rec = eic.verify_suzuki_denso_rh850(raw)
        assert rec is not None and rec["ok"] is True
        rep = sdr.verify_image(raw)
        assert rep.ok is True and rep.editable is True and rep.map_count == 43
        assert rep.profile is not None and rep.profile.family == "gsxr1000_m7"

    raw = _make_gsxr_m7_image("8J16ST01", cvn=0x3336)
    info = sdr.inspect_image(raw, "32990-48L00.bin", map_name="etv_pwr1_g2")
    assert info["map_count"] == 43
    assert len(info["scalars"]) == 22
    assert "rev_limit_fuel_on" not in info["scalars"]
    assert info["scalars"]["rev_limit_prog_s1_off"]["rpm"] == 14393.4
    assert info["scalars"]["rev_limit_prog_s4_on"]["rpm"] == 14507.0
    assert info["scalars"]["rev_limit_prog_cold_s4_on"]["rpm"] == 10000.0
    assert info["scalars"]["rev_limit_ign_on"]["rpm"] == 14705.9
    assert "8J16ST01" in sdr.format_report(info)

    # Bounded edits succeed up to 16500 RPM; shifting a 4-stage progressive ladder
    # in one batch works, while disabled sentinel 0x154C34..37 stays untouched.
    prog_shift = [
        {"kind": "scalar", "name": f"rev_limit_prog_s{s}_{side}", "raw": raw_v + 256}
        for s, (off_v, on_v) in enumerate(
            ((36847, 36848), (36849, 36850), (36851, 36923), (36995, 37138)), start=1
        )
        for side, raw_v in (("off", off_v), ("on", on_v))
    ]
    res = sdr.apply_edits(raw, [
        {"kind": "cell", "map": "etv_pwr1_g2", "row": 0, "col": 0, "raw": 2150},
        {"kind": "scale", "map": "fuel_iap_cyl1", "pct": 3.0},
        {"kind": "offset", "map": "ign_adv_cyl1", "delta_raw": 2},
        *prog_shift,
        {"kind": "scalar", "name": "rev_limit_ign_off", "rpm": 14900},
        {"kind": "scalar", "name": "rev_limit_ign_on", "rpm": 15000},
    ])
    assert res.cvn_preserved and res.checksum_updated and res.changed_scalars == 10
    assert res.output_bytes[0x154C34:0x154C38] == struct.pack("<HH", 0xFE00, 0xFF00)
    assert struct.unpack_from("<H", res.output_bytes, 0x154C22)[0] == 37138 + 256
    assert sdr.verify_image(res.output_bytes).ok is True

    # Contiguous stage boundary (s1_on == s2_off) is allowed; crossing stages is refused
    res_eq = sdr.apply_edits(raw, [
        {"kind": "scalar", "name": "rev_limit_prog_s1_on", "raw": 36849},
    ])
    assert struct.unpack_from("<H", res_eq.output_bytes, 0x154C16)[0] == 36849
    with pytest.raises(ValueError, match="stage ordering"):
        sdr.apply_edits(raw, [
            {"kind": "scalar", "name": "rev_limit_prog_s1_on", "raw": 36850},
        ])
    with pytest.raises(ValueError, match="stage ordering"):
        sdr.apply_edits(raw, [
            {"kind": "scalar", "name": "rev_limit_prog_cold_s3_on", "raw": 25465},
        ])
    with pytest.raises(ValueError, match="hysteresis"):
        sdr.apply_edits(raw, [
            {"kind": "scalar", "name": "rev_limit_prog_s4_off", "raw": 37138},
        ])

    # Disabled single in-gear slot, out-of-range RPM, hysteresis, and missing descriptors refused
    with pytest.raises(ValueError, match="unknown scalar"):
        sdr.apply_edits(raw, [{"kind": "scalar", "name": "rev_limit_fuel_on", "rpm": 14500}])
    with pytest.raises(ValueError, match="outside 4000..16500"):
        sdr.apply_edits(raw, [{"kind": "scalar", "name": "rev_limit_ign_on", "rpm": 16600}])
    with pytest.raises(ValueError, match="hysteresis"):
        sdr.apply_edits(raw, [{"kind": "scalar", "name": "rev_limit_neutral_alt_fuel_off", "rpm": 10000}])
    # Hayabusa Gen 3 still enforces 13500 RPM ceiling
    gen3 = _make_gen3_image()
    with pytest.raises(ValueError, match="outside 4000..13500"):
        sdr.apply_edits(gen3, [{"kind": "scalar", "name": "rev_limit_ign_on", "rpm": 14000}])

    # Incomplete 8J16ST01 image fails closed on descriptor resolution
    small = _make_small_inline_image()
    assert sdr.verify_image(small).editable is False
    with pytest.raises(ValueError, match="descriptor"):
        sdr.apply_edits(small, [])

    # XDF export: 29 compact / 43 all tables + 22 rev-limiter constants
    xdf_compact = XdfFile.from_string(sdr.export_xdf(raw, all_maps=False))
    xdf_all = XdfFile.from_string(sdr.export_xdf(raw, all_maps=True))
    assert len(xdf_compact.tables) == 29 and len(xdf_compact.constants) == 22
    assert len(xdf_all.tables) == 43 and len(xdf_all.constants) == 22


def test_descriptor_validation_rejects_corruption() -> None:
    good = _make_gen3_image()
    b = bytearray(good)
    b[0x155A40] = 0x29
    assert "kind" in sdr.verify_image(sdr.repair_checksum(b)).blocked_reason

    b = bytearray(good)
    b[0x155A40 + 1] = 29
    assert "shape" in sdr.verify_image(sdr.repair_checksum(b)).blocked_reason

    b = bytearray(good)
    struct.pack_into("<I", b, 0x155A40 + 12, 0x100000)
    assert "outside calibration region" in sdr.verify_image(sdr.repair_checksum(b)).blocked_reason

    # Overlap fuel_iap_cyl2 Z onto fuel_iap_cyl1 Z
    b = bytearray(good)
    b[0x155A40 + 6 * 0x58 : 0x155A40 + 6 * 0x58 + 20] = b[0x155A40 : 0x155A40 + 20]
    assert "overlaps" in sdr.verify_image(sdr.repair_checksum(b)).blocked_reason

    # Non-zero trailing padding byte
    b = bytearray(good)
    b[0x155A40 + 19] = 0x01
    assert "padding" in sdr.verify_image(sdr.repair_checksum(b)).blocked_reason


def test_edits_bounds_hysteresis_xdf_and_workflow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    raw = _make_gen3_image("5JCZSJ10")
    info = sdr.inspect_image(raw, "gen3.bin", map_name="fuel_iap_cyl1")
    assert info["verification"]["ok"] is True
    assert info["map_count"] == 43
    assert len(info["scalars"]) == 8
    assert info["scalars"]["rev_limit_fuel_on"]["rpm"] == 11200.0

    res = sdr.apply_edits(raw, [
        {"kind": "cell", "map": "fuel_tps_cyl1", "row": 0, "col": 0, "raw": 2200},
        {"kind": "scale", "map": "fuel_iap_cyl1", "pct": 5.0},
        {"kind": "offset", "map": "ign_adv_cyl1", "delta_raw": -3},
        {"kind": "scalar", "name": "rev_limit_fuel_off", "rpm": 11300},
        {"kind": "scalar", "name": "rev_limit_fuel_on", "rpm": 11400},
    ])
    assert res.cvn_preserved and res.checksum_updated and res.changed_scalars == 2
    assert sdr.verify_image(res.output_bytes).ok is True

    # Bounds & hysteresis refusals
    with pytest.raises(ValueError, match="outside"):
        sdr.apply_edits(raw, [{"kind": "scale", "map": "fuel_iap_cyl1", "pct": 50.0}])
    with pytest.raises(ValueError, match="offset"):
        sdr.apply_edits(raw, [{"kind": "scale", "map": "ign_adv_cyl1", "pct": 1.0}])
    with pytest.raises(ValueError, match="ignition maps only"):
        sdr.apply_edits(raw, [{"kind": "offset", "map": "etv_pwr1_g1", "delta_raw": 1}])
    with pytest.raises(ValueError, match="hysteresis"):
        sdr.apply_edits(raw, [{"kind": "scalar", "name": "rev_limit_fuel_off", "rpm": 11200}])
    with pytest.raises(ValueError, match="overlapping"):
        sdr.apply_edits(raw, [
            {"kind": "cell", "map": "fuel_tps_cyl1", "row": 0, "col": 0, "raw": 2001},
            {"kind": "cell", "map": "fuel_tps_cyl1", "row": 0, "col": 0, "raw": 2002},
        ])

    # XDF export & parsing (verify little-endian axis & values)
    xdf_compact = XdfFile.from_string(sdr.export_xdf(raw, all_maps=False))
    xdf_all = XdfFile.from_string(sdr.export_xdf(raw, all_maps=True))
    assert len(xdf_compact.tables) == 29 and len(xdf_compact.constants) == 8
    assert len(xdf_all.tables) == 43 and len(xdf_all.constants) == 8
    t = next(tb for tb in xdf_all.tables if tb.title == "fuel_iap_cyl1")
    assert t.embedded.little_endian is True and t.embedded.rows == 50 and t.embedded.cols == 30
    assert t.values(raw, t.embedded.address, little_endian=True)[0][0] == 2000.0

    # Stale checksum requires allow_checksum_repair=True
    stale = bytearray(raw)
    stale[sdr.F1_CRC_OFFSET] ^= 0xFF
    with pytest.raises(ValueError, match="allow_checksum_repair"):
        sdr.apply_edits(bytes(stale), [])
    assert sdr.verify_image(sdr.apply_edits(bytes(stale), [], allow_checksum_repair=True).output_bytes).ok

    # HTTP API + CLI + tune_readiness wiring
    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    src = tmp_path / "gen3.bin"
    src.write_bytes(raw)
    app = server.Api.__new__(server.Api)
    edits = [{"kind": "scalar", "name": "rev_limit_ign_on", "rpm": 12200}]
    st, prev = app.post_tools_suzuki_denso_rh850({"action": "preview", "path": str(src), "edits": edits})
    assert st == 200 and prev["writes_file"] is False
    st, bad = app.post_tools_suzuki_denso_rh850({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": prev["source_sha256"],
        "expected_output_sha256": prev["output_sha256"],
        "confirm": "WRONG",
    })
    assert st == 400 and "confirmation phrase" in bad["error"]
    st, built = app.post_tools_suzuki_denso_rh850({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": prev["source_sha256"],
        "expected_output_sha256": prev["output_sha256"],
        "confirm": sdrt.CONFIRM_BUILD,
    })
    assert st == 200 and built["writes_file"] is True
    assert Path(built["output_path"]).is_file() and Path(built["manifest_path"]).is_file()

    assert cli_main(["suzuki-denso-rh850", "verify", str(src)]) == 0
    out_xdf = tmp_path / "cli.xdf"
    assert cli_main(["suzuki-denso-rh850", "export-xdf", str(src), "--out", str(out_xdf)]) == 0
    assert out_xdf.is_file()

    editors = {e["id"]: e for e in tune_readiness.readiness_report()["container_editors"]}
    assert "suzuki-denso-rh850" in editors
    assert editors["suzuki-denso-rh850"]["editable_map_ids"] == 12
    assert editors["suzuki-denso-rh850"]["hardware_tested"] is False
    assert editors["suzuki-denso-rh850"]["flash_supported"] is False
    assert json.loads(Path(built["manifest_path"]).read_text())["cvn_preserved"] is True
