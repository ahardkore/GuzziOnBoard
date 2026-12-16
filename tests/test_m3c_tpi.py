"""Synthetic tests for Continental M3C (250/300 TPI) offline tuning support."""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

import pytest

from guzzionboard import ecu_image_checksums as cs
from guzzionboard import m3c_tpi as m3c
from guzzionboard import m3c_tpi_tune as mt
from guzzionboard import maps as gob_maps
from guzzionboard import tune_readiness
from guzzionboard.__main__ import main as cli_main
from guzzionboard.server import ROUTES_POST, Api


def _offset_to_banked(off: int) -> int:
    """Convert a 256 KiB linear offset (16 pages, 0xF0..0xFF) to 0x00PPWWWW."""
    page = 0xF0 + (off // 0x4000)
    win = 0x8000 + (off % 0x4000)
    return (page << 16) | win


def _crc16_patch_word(buf: bytes, patch_index: int, target_crc: int) -> int:
    """Return the u16be word at patch_index so CRC-16/MODBUS(buf) == target_crc."""
    base = bytearray(buf)
    base[patch_index] = 0
    base[patch_index + 1] = 0
    c0 = m3c._crc16_modbus_init(base, 0xFFFF)
    diff = c0 ^ target_crc
    # Linear solve over GF(2) for the 16 input bits (big-endian bit 15..0).
    basis: list[int] = []
    for bit in range(16):
        tmp = bytearray(base)
        val = 1 << bit
        tmp[patch_index] = (val >> 8) & 0xFF
        tmp[patch_index + 1] = val & 0xFF
        basis.append(m3c._crc16_modbus_init(tmp, 0xFFFF) ^ c0)
    # Build 16x16 augmented matrix (row = output bit, col = input bit).
    rows = []
    for out_bit in range(16):
        mask = 0
        for in_bit in range(16):
            if (basis[in_bit] >> out_bit) & 1:
                mask |= 1 << in_bit
        if (diff >> out_bit) & 1:
            mask |= 1 << 16
        rows.append(mask)
    for col in range(16):
        piv = next(r for r in range(col, 16) if (rows[r] >> col) & 1)
        rows[col], rows[piv] = rows[piv], rows[col]
        for r in range(16):
            if r != col and ((rows[r] >> col) & 1):
                rows[r] ^= rows[col]
    word = 0
    for col in range(16):
        if (rows[col] >> 16) & 1:
            word |= 1 << col
    return word


def _write_descriptor(buf: bytearray, desc_off: int, ranges: list[tuple[int, int]]) -> None:
    """Write an FFFFFFFF-prefixed descriptor at desc_off (must be 0x100-aligned + 4)."""
    buf[desc_off - 4 : desc_off] = b"\xFF\xFF\xFF\xFF"
    struct.pack_into(">H", buf, desc_off + 2, len(ranges))
    pos = desc_off + 4
    for start, end in ranges:
        struct.pack_into(">II", buf, pos, _offset_to_banked(start), _offset_to_banked(end))
        pos += 8


def make_synthetic_m3c(
    cal_id: str = "KM557EU2125101",
    *,
    num_descriptors: int = 4,
    vin: str = "VBKGSA20XMM123456",
    engine_minutes: int = 742,
    app_crc_covers_maps: bool = False,
) -> bytes:
    """Build a valid 256 KiB synthetic M3C TPI image passing all 4 verification layers."""
    sw = m3c.VERIFIED_SOFTWARE[cal_id]
    buf = bytearray(b"\x00" * m3c.FLASH_SIZE)

    # Calibration ID and VIN.
    buf[m3c.BIN_CAL_ID_OFFSET : m3c.BIN_CAL_ID_OFFSET + 14] = cal_id.encode("ascii")
    buf[m3c.BIN_VIN_OFFSET : m3c.BIN_VIN_OFFSET + 17] = vin.encode("ascii")

    # Factory scalars matching FACTORY_INFO[cal_id].
    f_off, f_on, f_aft, f_rev, f_cold = m3c.FACTORY_INFO[cal_id]
    buf[m3c.FAN_OFF_OFFSET] = f_off + 40
    buf[m3c.FAN_OFF_OFFSET + 1] = f_on + 40
    buf[m3c.FAN_OFF_OFFSET + 2] = f_aft + 40
    for i, off in enumerate(m3c.REV_LIMIT_OFFSETS):
        struct.pack_into(">H", buf, off, f_rev + i * 250)
    if f_cold is not None:
        buf[m3c.COLD_OIL_TEMP_OFFSET] = f_cold + 40
        struct.pack_into(">H", buf, m3c.COLD_OIL_FLOW_OFFSET, 255 * 256)

    # Engine minutes in slot 1 (and an older valid value in slot 0).
    for slot, val in ((0, engine_minutes - 10), (1, engine_minutes)):
        off = m3c.ENGINE_MINUTES_OFFSETS[slot]
        struct.pack_into(">H", buf, off, val)
        struct.pack_into(">H", buf, off - m3c.ENGINE_MINUTES_CHECK_BEFORE, 0xFFFF - val)
    for slot in (2, 3):
        off = m3c.ENGINE_MINUTES_OFFSETS[slot]
        struct.pack_into(">H", buf, off, 0xFFFF)

    # Put a recognizable sentinel in the static seed/key slot; it must never be returned.
    buf[0x3FE58:0x3FE60] = b"SECRETKY"

    # Populate monotonic axes matching realistic TPI ranges.
    rpm_main = [1000 + i * 350 for i in range(30)]
    for i, v in enumerate(rpm_main):
        struct.pack_into(">H", buf, m3c.AXIS_RPM_MAIN.offset + i * 2, v)
    rpm_lam = [1200 + i * 550 for i in range(18)]
    for i, v in enumerate(rpm_lam):
        struct.pack_into(">H", buf, m3c.AXIS_RPM_LAMBDA.offset + i * 2, v)
    tps = [i * 2560 for i in range(20)]  # 0..95 deg
    for i, v in enumerate(tps):
        struct.pack_into(">H", buf, m3c.AXIS_TPS.offset + i * 2, v)
    air_ign = [640 + i * 640 for i in range(20)]  # 10..200 mg/cyc
    for i, v in enumerate(air_ign):
        struct.pack_into(">H", buf, m3c.AXIS_AIR_IGN.offset + i * 2, v)
    rpm_oil = [20, 40, 60, 80, 100, 120, 140, 160]  # *64 = 1280..10240 RPM
    for i, v in enumerate(rpm_oil):
        buf[m3c.AXIS_RPM_OIL.offset + i] = v
    air_oil = [640, 1920, 3200, 5120, 7680, 10240]
    for i, v in enumerate(air_oil):
        struct.pack_into(">H", buf, m3c.AXIS_AIR_OIL.offset + i * 2, v)

    # Populate the 5 maps with clean mid-range values.
    specs = m3c.MAPS_BY_SOFTWARE[sw.key]
    for name in ("fuel_1", "fuel_2"):
        s = specs[name]
        for i in range(s.byte_size):
            buf[s.offset + i] = 128  # lambda = 1.000
    for name in ("ignition_1", "ignition_2"):
        s = specs[name]
        for i in range(s.byte_size):
            buf[s.offset + i] = 100  # 16.875 deg
    oil = specs["oil"]
    for i in range(oil.rows * oil.cols):
        struct.pack_into(">H", buf, oil.offset + i * 2, 200)  # 200 cc/h

    # Place descriptors on 0x100 boundaries + 4 (non-overlapping with maps/axes).
    # Note: verify_continental_m3c covers ranges within each single 16 KiB page.
    if app_crc_covers_maps:
        app_ranges = [(0x0100, 0x01FF), (0xA4C0, 0xA530)]
    else:
        app_ranges = [(0x0100, 0x01FF)]
    _write_descriptor(buf, 0x0004, app_ranges)
    # Forge 2 bytes at 0x01FE so the 0x0004 descriptor hashes to exact sw.app_crc.
    if not app_crc_covers_maps:
        word = _crc16_patch_word(bytes(buf[0x0100:0x0200]), 0xFE, sw.app_crc)
        struct.pack_into(">H", buf, 0x01FE, word)
    else:
        concat = bytes(buf[0x0100:0x0200]) + bytes(buf[0xA4C0:0xA531])
        word = _crc16_patch_word(concat, 0xFE, sw.app_crc)
        struct.pack_into(">H", buf, 0x01FE, word)

    # Calibration descriptor covering maps in page 0xF1 (0x4000..0x7FFF) and 0xF2 (0x8000..0xBFFF).
    _write_descriptor(
        buf,
        0x1004,
        [(0x68F0, 0x7FFF), (0x8000, 0xAFFF)],
    )
    if num_descriptors >= 3:
        _write_descriptor(buf, 0x2004, [(0xC000, 0xCFFF)])
    if num_descriptors >= 4:
        _write_descriptor(buf, 0x3004, [(0x10000, 0x10FFF)])

    # Repair all descriptor CRC-16 words.
    repaired = cs.repair_continental_m3c(bytes(buf))
    assert struct.unpack_from(">H", repaired, m3c.APP_CRC_OFFSET)[0] == sw.app_crc
    return repaired


def test_verify_all_eight_calibration_ids_and_inspect_info() -> None:
    assert len(m3c.VERIFIED_SOFTWARE) == 8
    for cal_id, sw in m3c.VERIFIED_SOFTWARE.items():
        img = make_synthetic_m3c(cal_id)
        rep = m3c.verify_image(img)
        assert rep.ok and rep.editable, f"{cal_id}: {rep.blocked_reason}"
        assert rep.software == sw
        assert rep.checksum_records and len(rep.checksum_records) == 4
        assert not rep.warnings

    img = make_synthetic_m3c("KM557EU2125104", engine_minutes=915)
    info = m3c.inspect_image(img, "/tmp/fake.bin", map_name="oil")
    assert info["software"] == "Sw2021Plus"
    assert info["vin"] == "VBKGSA20XMM123456"
    assert info["file_info"]["rev_limit_rpm"] == 10500
    assert info["file_info"]["cold_oil_below_c"] == 10
    assert info["file_info"]["cold_oil_cc_h"] == 255
    assert info["file_info"]["engine_minutes"] == 915
    assert info["file_info"]["matches_factory_scalars"] is True
    assert info["stock_maps_match"] is False  # synthetic map values != factory stock
    assert "raw_grid" in info["maps"]["oil"]
    assert "raw_grid" not in info["maps"]["fuel_1"]
    assert "SECRETKY" not in json.dumps(info)
    assert info["flash_ready"] is False and info["hardware_tested"] is False
    assert "KM557EU2125104" in m3c.format_report(info)


def test_maps_do_not_overlap_and_stay_below_ae62_shift() -> None:
    seen: set[int] = set()
    for name in m3c.MAP_ORDER:
        s = m3c.MAPS_BY_SOFTWARE["Sw2020"][name]
        assert s.offset + s.byte_size <= 0xAE62
        rng = set(range(s.offset, s.offset + s.byte_size))
        assert not (seen & rng), f"{name} overlaps another map"
        seen |= rng


def test_four_layer_gate_refusals() -> None:
    # 1. Wrong size.
    assert not m3c.verify_image(b"\x00" * 1024).editable

    # 2. Unknown calibration ID.
    img = bytearray(make_synthetic_m3c("KM557EU2125101"))
    img[m3c.BIN_CAL_ID_OFFSET : m3c.BIN_CAL_ID_OFFSET + 14] = b"KM551EU2125101"
    rep = m3c.verify_image(bytes(img))
    assert not rep.editable and "not in the 8 verified" in rep.blocked_reason

    # 3. Wrong APP_CRC (2020 ID with 2021+ program CRC).
    img = bytearray(make_synthetic_m3c("KM557EU2125101"))
    img[m3c.BIN_CAL_ID_OFFSET : m3c.BIN_CAL_ID_OFFSET + 14] = b"KM557EU2025002"
    rep = m3c.verify_image(bytes(img))
    assert not rep.editable and "0x5196" in rep.blocked_reason

    # 4. Tampered program body (0x0004 descriptor no longer matches stored 0xD52F).
    img = bytearray(make_synthetic_m3c("KM557EU2125101"))
    img[0x0100] ^= 0x01
    rep = m3c.verify_image(bytes(img))
    assert not rep.editable and "program CRC descriptor" in rep.blocked_reason

    # 5. Non-monotonic axis.
    img = bytearray(make_synthetic_m3c("KM557EU2125101"))
    struct.pack_into(">H", img, m3c.AXIS_RPM_LAMBDA.offset + 2, 500)
    repaired = cs.repair_continental_m3c(bytes(img))
    rep = m3c.verify_image(repaired)
    assert not rep.editable and "fuel_1" in rep.blocked_reason

    # 6. Bad calibration checksum.
    img = bytearray(make_synthetic_m3c("KM557EU2125101"))
    img[0x8410] ^= 0x01
    rep = m3c.verify_image(bytes(img))
    assert not rep.editable and "CRC-16/MODBUS" in rep.blocked_reason

    # 7. Unusual descriptor count emits warning but stays valid if 0x0004 passes.
    two = make_synthetic_m3c("KM557EU2025002", num_descriptors=2)
    rep = m3c.verify_image(two)
    assert rep.editable and rep.warnings


def test_edit_math_overlay_detailed_cell_and_zero_touch_guard() -> None:
    img = make_synthetic_m3c("KM557EU2125101")
    src_sha = hashlib.sha256(img).hexdigest()

    # Empty edits return byte-identical output.
    noop = m3c.apply_edits(img, [])
    assert noop.byte_identical_to_source and noop.output_bytes == img

    # Fuel +10% overlay: lambda 1.0 -> 1.0/1.1 = 0.90909 -> (0.40909)*256 = 104.7 -> 105.
    fuel_grid = [[10.0] * 6 for _ in range(5)]
    # Ignition +3.0 deg overlay: 3.0 / 0.46875 = 6.4 -> +6 -> raw 106.
    ign_grid = [[3.0] * 6 for _ in range(5)]
    # Oil cell: 200 -> 220 (+10%, within standard limit).
    res = m3c.apply_edits(
        img,
        [
            {"kind": "overlay", "map": "fuel_1", "grid": fuel_grid},
            {"kind": "overlay", "map": "ignition_1", "grid": ign_grid},
            {"kind": "cell", "map": "oil", "row": 2, "col": 3, "raw": 220},
        ],
        expected_source_sha256=src_sha,
    )
    assert not res.byte_identical_to_source
    assert res.changed_cells == 360 + 600 + 1
    assert res.output_bytes[0x8410] == 105
    assert res.output_bytes[0x7AA5] == 106
    assert struct.unpack_from(">H", res.output_bytes, 0xA4C8 + (2 * 8 + 3) * 2)[0] == 220
    # fuel_2 and ignition_2 untouched; APP_CRC unchanged; calibration CRC updated.
    assert res.output_bytes[0x8578 : 0x8578 + 360] == img[0x8578 : 0x8578 + 360]
    assert struct.unpack_from(">H", res.output_bytes, 0x0004)[0] == 0xD52F
    assert [c["offset"] for c in res.checksum_changes] == ["0x01004"]
    assert m3c.verify_image(res.output_bytes).ok

    # Detailed oil edit flags >5% adjacent spike.
    oil_grid = [[0.0] * 8 for _ in range(6)]
    oil_grid[1][2] = 10.0
    det = m3c.apply_edits(img, [{"kind": "detailed", "map": "oil", "grid": oil_grid}])
    assert "oil" in det.spike_warnings and [1, 2] in det.spike_warnings["oil"]
    assert struct.unpack_from(">H", det.output_bytes, 0xA4C8 + (1 * 8 + 2) * 2)[0] == 220


def test_limits_and_app_crc_protection() -> None:
    img = make_synthetic_m3c("KM557EU2125101")

    # Standard fuel lean limit is -10%; -12% rejected in standard, accepted in expert.
    lean_grid = [[-12.0] * 6 for _ in range(5)]
    with pytest.raises(ValueError, match="outside standard range"):
        m3c.apply_edits(img, [{"kind": "overlay", "map": "fuel_1", "grid": lean_grid}])
    ok_exp = m3c.apply_edits(
        img,
        [{"kind": "overlay", "map": "fuel_1", "grid": lean_grid}],
        limit_range="expert",
    )
    assert ok_exp.changed_cells == 360

    # High-RPM ignition advance cap is +3 deg at 11k RPM even in expert mode.
    hot_ign = [[0.0] * 6 for _ in range(5)]
    hot_ign[0][5] = 4.0
    with pytest.raises(ValueError, match="outside expert range"):
        m3c.apply_edits(
            img, [{"kind": "overlay", "map": "ignition_1", "grid": hot_ign}], limit_range="expert"
        )

    # Cell edit exceeding delta limit or using bool rejected.
    with pytest.raises(ValueError, match="exceeds standard range"):
        m3c.apply_edits(img, [{"kind": "cell", "map": "oil", "row": 0, "col": 0, "raw": 100}])
    with pytest.raises(ValueError, match="integer"):
        m3c.apply_edits(img, [{"kind": "cell", "map": "oil", "row": 0, "col": 0, "raw": True}])

    # Duplicate map target rejected.
    with pytest.raises(ValueError, match="cannot mix|duplicate"):
        m3c.apply_edits(
            img,
            [
                {"kind": "overlay", "map": "fuel_1", "grid": [[0.0] * 6 for _ in range(5)]},
                {"kind": "cell", "map": "fuel_1", "row": 0, "col": 0, "raw": 128},
            ],
        )

    # Refuses if editing a map would alter APP_CRC at 0x0004.
    bad_layout = make_synthetic_m3c("KM557EU2125101", app_crc_covers_maps=True)
    with pytest.raises(ValueError, match="program CRC at 0x0004"):
        m3c.apply_edits(bad_layout, [{"kind": "cell", "map": "oil", "row": 0, "col": 0, "raw": 210}])


def test_xdf_export_roundtrips_with_maps_module() -> None:
    img = make_synthetic_m3c("KM557EU2025002")
    xdf_xml = m3c.export_xdf(img)
    xdf = gob_maps.XdfFile.from_string(xdf_xml)
    assert len(xdf.tables) == 5
    rendered = xdf.render(img)
    assert rendered["errors"] == []
    by_title = {t["title"]: t for t in rendered["tables"]}
    assert set(by_title) == {
        "Fuel Map 1 (Lambda Setpoint)",
        "Fuel Map 2 (Lambda Setpoint)",
        "Ignition Map 1",
        "Ignition Map 2",
        "Oil Pump Map",
    }
    oil_render = by_title["Oil Pump Map"]
    assert len(oil_render["values"]) == 6 and len(oil_render["values"][0]) == 8
    assert oil_render["values"][0][0] == 200.0
    assert by_title["Fuel Map 1 (Lambda Setpoint)"]["values"][0][0] == pytest.approx(1.0)
    assert by_title["Ignition Map 1"]["values"][0][0] == pytest.approx(16.875)


def test_image_fingerprint_vector() -> None:
    assert m3c.image_fingerprint(b"") == 0
    # First half "123456789" -> 0x4B37 under init 0xFFFF.
    data = b"123456789123456789"
    fp = m3c.image_fingerprint(data)
    assert (fp >> 16) == 0x4B37


def test_workflow_http_cli_and_readiness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("guzzionboard.resources.data_root", lambda: tmp_path / "data")
    src = tmp_path / "stock.bin"
    img = make_synthetic_m3c("KM557EU2125101")
    src.write_bytes(img)
    src_sha = hashlib.sha256(img).hexdigest()
    edits = [{"kind": "cell", "map": "oil", "row": 0, "col": 0, "raw": 210}]

    # HTTP API handler (stateless tool route).
    assert ROUTES_POST["/api/tools/m3c-tpi"] == "post_tools_m3c_tpi"
    handler = Api.__new__(Api)
    assert handler.post_tools_m3c_tpi({"action": "bogus"})[0] == 400
    assert handler.post_tools_m3c_tpi({"action": "inspect", "path": str(src), "extra": 1})[0] == 400
    assert handler.post_tools_m3c_tpi({"action": "inspect", "path": "relative.bin"})[0] == 400
    link = tmp_path / "link.bin"
    link.symlink_to(src)
    assert handler.post_tools_m3c_tpi({"action": "inspect", "path": str(link)})[0] == 400
    code, body = handler.post_tools_m3c_tpi({"action": "verify", "path": str(src)})
    assert code == 200 and body["verification"]["ok"]
    code, xbody = handler.post_tools_m3c_tpi({"action": "export-xdf", "path": str(src)})
    assert code == 200 and Path(xbody["xdf_path"]).is_file()

    code, prev = handler.post_tools_m3c_tpi({"action": "preview", "path": str(src), "edits": edits})
    assert code == 200 and prev["writes_file"] is False
    out_sha = prev["output_sha256"]

    # Wrong confirm phrase rejected.
    code, err = handler.post_tools_m3c_tpi({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": src_sha,
        "expected_output_sha256": out_sha,
        "confirm": "NO",
    })
    assert code == 400 and "confirmation phrase" in err["error"]

    # Confirmed build writes 0600 file + manifest.
    code, built = handler.post_tools_m3c_tpi({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": src_sha,
        "expected_output_sha256": out_sha,
        "confirm": mt.CONFIRM_BUILD,
    })
    assert code == 200 and built["writes_file"] is True
    assert Path(built["output_path"]).is_file()
    assert Path(built["manifest_path"]).is_file()
    assert (Path(built["output_path"]).stat().st_mode & 0o777) == 0o600

    # CLI verify, build (refuses in-place overwrite), and export-xdf.
    assert cli_main(["m3c-tpi", "verify", str(src)]) == 0
    assert cli_main(["m3c-tpi", "inspect", str(src), "--text"]) == 0
    assert cli_main(["m3c-tpi", "build", str(src), "--edits", json.dumps(edits), "--out", str(src)]) == 2
    cli_out = tmp_path / "cli_out.bin"
    cli_man = tmp_path / "cli_out.json"
    assert cli_main([
        "m3c-tpi", "build", str(src),
        "--edits", json.dumps(edits),
        "--out", str(cli_out),
        "--manifest", str(cli_man),
    ]) == 0
    assert cli_out.read_bytes() == Path(built["output_path"]).read_bytes()
    assert cli_man.is_file()
    xdf_out = tmp_path / "m3c.xdf"
    assert cli_main(["m3c-tpi", "export-xdf", str(src), "--out", str(xdf_out)]) == 0
    assert xdf_out.is_file()

    # Readiness report exposes entry without altering flat-binary XDF counts.
    rep = tune_readiness.readiness_report()
    ids = {e["id"]: e for e in rep["container_editors"]}
    assert "continental-m3c-tpi" in ids
    assert ids["continental-m3c-tpi"]["kind"] == "gated-flat-flash"
    assert ids["continental-m3c-tpi"]["hardware_tested"] is False
    assert ids["continental-m3c-tpi"]["editable_map_ids"] == 8
