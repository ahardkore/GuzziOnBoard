"""Synthetic offline tests for Harley-Davidson Delphi CAN/J1850 & Centurion .ori."""
from __future__ import annotations

import json
import os
import stat
import struct
from pathlib import Path

import pytest

from guzzionboard import ecu_image_checksums as cs
from guzzionboard import harley_delphi as hd
from guzzionboard import harley_delphi_tune as hdt
from guzzionboard import maps, resources
from guzzionboard.__main__ import main as cli_main
from guzzionboard.server import Api
from guzzionboard.workstation import Workstation

FAKE_VIN_SENTINEL = b"1HD0FAKEVIN000001"  # synthetic sentinel, never real
FAKE_CLOW_SENTINEL = b"OPAQUE_CLOW_MARKER"
FAKE_CMID_SENTINEL = b"OPAQUE_CMID_MARKER"


def _make_ori_header(hdr_id: float = 617.0, fmt_ver: float = 3.0, magic: bytes = b"Delphi\x00") -> bytes:
    hdr = bytearray(hd.ORI_HEADER_SIZE)
    hdr[: len(magic)] = magic
    struct.pack_into("<ff", hdr, hd.ORI_VERSION_OFFSET, hdr_id, fmt_ver)
    hdr[0x66 : 0x66 + len(FAKE_VIN_SENTINEL)] = FAKE_VIN_SENTINEL
    hdr[hd.ORI_FF_PAD_START :] = b"\xff" * (hd.ORI_HEADER_SIZE - hd.ORI_FF_PAD_START)
    return bytes(hdr)


def _populate_can_blk2_maps(b2: bytearray, cal_ver: int) -> None:
    prof = hd.CAN_PROFILES[cal_ver]
    m = prof.map_by_name

    # Main Lambda 17x17
    lam_map = [20, 35, 40, 50, 60, 70, 80, 85, 90] + [100] * 8
    lam_rpm = [750, 1000, 1250, 1500, 1750, 2000, 2250, 2500, 2750, 3000, 3500, 3750, 4000, 4500, 5000, 5500, 6500]
    assert m["main_lambda"].x_offset is not None and m["main_lambda"].y_offset is not None
    struct.pack_into(">17H", b2, m["main_lambda"].x_offset, *(v * 256 for v in lam_map))
    struct.pack_into(">17H", b2, m["main_lambda"].y_offset, *lam_rpm)
    for r in range(17):
        for c in range(17):
            b2[m["main_lambda"].z_offset + r * 17 + c] = 220 if c < 9 else 152

    # VE Front/Rear 27x17
    ve_tps = [2, 3, 5, 7, 10, 15, 20, 25, 30, 40, 60, 80] + [100] * 5
    ve_rpm = [875 + i * 125 for i in range(18)] + [3500, 4000, 4500, 5000, 5500, 6000, 6500, 7000, 8000]
    assert m["ve_front_tps"].x_offset is not None and m["ve_front_tps"].y_offset is not None
    struct.pack_into(">17H", b2, m["ve_front_tps"].x_offset, *(v * 256 for v in ve_tps))
    struct.pack_into(">27H", b2, m["ve_front_tps"].y_offset, *ve_rpm)
    for i in range(27 * 17):
        b2[m["ve_front_tps"].z_offset + i] = 160 + (i % 17)  # 80.0..88.0%
        b2[m["ve_rear_tps"].z_offset + i] = 158 + (i % 17)

    # Spark Front/Rear 21x17
    sp_map = [15, 20, 30, 40, 50, 60, 70, 80, 90, 95] + [100] * 7
    sp_rpm = [750, 1000, 1125, 1250, 1500, 1750, 2000, 2250, 2500, 2750, 3000, 3500, 4000, 4500, 5000, 5500, 6000, 6500, 7000, 7500, 8000]
    assert m["spark_front"].x_offset is not None and m["spark_front"].y_offset is not None
    struct.pack_into(">17H", b2, m["spark_front"].x_offset, *(v * 256 for v in sp_map))
    struct.pack_into(">21H", b2, m["spark_front"].y_offset, *sp_rpm)
    for i in range(21 * 17):
        b2[m["spark_front"].z_offset + i] = 100
        b2[m["spark_rear"].z_offset + i] = 96

    # RPM limits
    assert m["rpm_limit_table"].x_offset is not None
    struct.pack_into(">9H", b2, m["rpm_limit_table"].x_offset, 0, 31, 61, 92, 122, 153, 305, 611, 916)
    struct.pack_into(">9H", b2, m["rpm_limit_table"].z_offset, *([5900] * 9))
    struct.pack_into(">H", b2, m["rpm_limit_secondary"].z_offset, 5100)


def _build_can_blk2(
    cal_ver: int = 617,
    cal_id: str = "41000184F",
    *,
    fp3: bool = False,
    magic: bytes = b"\x23\xe1\xfa\xbc",
) -> bytes:
    b2 = bytearray(hd.CAN_TUNE_SIZE)
    struct.pack_into(">HHII", b2, 0, 0, 2, hd.CAN_BLK2_START, hd.CAN_BLK2_END)
    b2[0x0C:0x10] = magic
    struct.pack_into(">HH", b2, 0x10, cal_ver, hd.CAN_DIAG_ID)
    if fp3:
        tag = f"FP3:{cal_id}".encode("ascii").ljust(16, b" ")[:16]
        b2[0x14:0x24] = tag
    else:
        b2[0x14:0x18] = hd.FLAGS_BLK2
        b2[0x18:0x24] = cal_id.encode("ascii").ljust(12, b" ")[:12]
    if cal_ver in hd.CAN_PROFILES:
        _populate_can_blk2_maps(b2, cal_ver)
    b2[-1] = hd.BLOCK_TAIL_SENTINEL
    cs2 = hd._compute_block_cs(bytes(b2), 0, hd.CAN_TUNE_SIZE)
    struct.pack_into(">H", b2, 0, cs2)
    return bytes(b2)


def _build_can_cal(
    cal_ver: int = 617,
    cal_id: str = "41000184F",
    *,
    blk1_ver: int | None = None,
    fp3: bool = False,
    magic: bytes = b"\x23\xe1\xfa\xbc",
) -> bytes:
    cal = bytearray(b"\xfe" * hd.CAN_CAL_SIZE)
    v1 = cal_ver if blk1_ver is None else blk1_ver
    struct.pack_into(">HHII", cal, 0, 0, 1, hd.CAN_BASE_ADDR, hd.CAN_BLK1_END)
    cal[0x0C:0x10] = magic
    struct.pack_into(">HH", cal, 0x10, v1, hd.CAN_DIAG_ID)
    cal[0x14:0x18] = hd.FLAGS_BLK1
    cal[0x200:0x210] = bytes(range(16))
    cal[hd.CAN_BLK0_OFFSET - 4 : hd.CAN_BLK0_OFFSET] = magic[1:] + bytes([hd.BLOCK_TAIL_SENTINEL])

    b2 = _build_can_blk2(cal_ver, cal_id, fp3=fp3, magic=magic)
    cal[hd.CAN_TUNE_OFFSET : hd.CAN_TUNE_OFFSET + hd.CAN_TUNE_SIZE] = b2

    struct.pack_into(">HHII", cal, hd.CAN_BLK0_OFFSET, 0, 0, hd.CAN_BLK0_START, hd.CAN_BLK0_END)
    cal[hd.CAN_BLK0_OFFSET + 0x0C : hd.CAN_BLK0_OFFSET + 0x10] = magic
    struct.pack_into(">HH", cal, hd.CAN_BLK0_OFFSET + 0x10, 0x025F, hd.CAN_DIAG_ID)
    cal[-4:] = b"\xf8\x47\xf8\x51"

    cs1 = hd._compute_block_cs(
        bytes(cal), 0, hd.CAN_BLK0_OFFSET, excluded=(hd.CAN_TUNE_OFFSET, hd.CAN_TUNE_OFFSET + hd.CAN_TUNE_SIZE)
    )
    cs0 = hd._compute_block_cs(bytes(cal), hd.CAN_BLK0_OFFSET, hd.CAN_CAL_SIZE - hd.CAN_BLK0_OFFSET)
    struct.pack_into(">H", cal, 0, cs1)
    struct.pack_into(">H", cal, hd.CAN_BLK0_OFFSET, cs0)
    return bytes(cal)


def _build_can_ori(cal_ver: int = 617, cal_id: str = "41000184F", *, fp3: bool = False) -> bytes:
    clow = bytearray(hd.CAN_CONFIG_LOW_SIZE)
    clow[0x40 : 0x40 + len(FAKE_CLOW_SENTINEL)] = FAKE_CLOW_SENTINEL
    cmid = bytearray(hd.CAN_CONFIG_MID_SIZE)
    cmid[0x20 : 0x20 + len(FAKE_CMID_SENTINEL)] = FAKE_CMID_SENTINEL
    return hd._pack_can_ori(
        _make_ori_header(float(cal_ver), 3.0, b"Delphi "),
        bytes(clow),
        bytes(cmid),
        _build_can_cal(cal_ver, cal_id, fp3=fp3),
    )


def _populate_j1850_blk2_maps(b2: bytearray, ver: int) -> None:
    prof = hd.J1850_PROFILES[ver]
    m = prof.map_by_name

    map_x = bytes([0, 26, 53, 67, 80, 108, 135, 162, 189, 216, 230] + [243] * 6)
    tps_x = bytes([0, 5, 11, 16, 22, 33, 44, 55, 66, 88, 132, 176] + [220] * 5)

    for spec in prof.maps:
        if spec.category == "lambda":
            assert spec.x_offset is not None and spec.y_offset is not None
            b2[spec.x_offset : spec.x_offset + 17] = bytes([26]) + map_x[1:]
            top = 11000 if ver == 127 else 6000
            ys = [750 + i * ((top - 750) // 16) for i in range(16)] + [top]
            struct.pack_into(">17H", b2, spec.y_offset, *ys)
            base = 213 if ver == 9 else (140 if ver == 141 else 138)
            for i in range(spec.cells):
                b2[spec.z_offset + i] = base
        elif spec.category == "ve":
            assert spec.x_offset is not None and spec.y_offset is not None
            b2[spec.x_offset : spec.x_offset + 17] = map_x if spec.x_kind == "map_j1850" else tps_x
            top = 11000 if ver == 127 else 6500
            ys = [750 + i * ((top - 750) // (spec.rows - 1)) for i in range(spec.rows - 1)] + [top]
            struct.pack_into(f">{spec.rows}H", b2, spec.y_offset, *ys)
            base = 160 if "front" in spec.name else 156
            for i in range(spec.cells):
                b2[spec.z_offset + i] = base + (i % 17)
        elif spec.category == "spark":
            assert spec.x_offset is not None and spec.y_offset is not None
            b2[spec.x_offset : spec.x_offset + 17] = bytes([13]) + map_x[1:]
            top = 11000 if ver == 127 else (8000 if ver == 9 else 6000)
            ys = [750 + i * ((top - 750) // (spec.rows - 1)) for i in range(spec.rows - 1)] + [top]
            struct.pack_into(f">{spec.rows}H", b2, spec.y_offset, *ys)
            base = 96 if "front" in spec.name else 92
            for i in range(spec.cells):
                b2[spec.z_offset + i] = base
        elif spec.name == "rpm_limit_table":
            if spec.x_offset is not None:
                struct.pack_into(">9H", b2, spec.x_offset, *(i * 32 for i in range(9)))
            val = 6400 if ver == 9 else 6200
            struct.pack_into(">9H", b2, spec.z_offset, *([val] * 9))
        elif spec.name == "rpm_limit_secondary":
            val = 5700 if ver == 9 else 6200
            struct.pack_into(">H", b2, spec.z_offset, val)

    if prof.rpm_pre_desc is not None:
        p_off, p_cnt = prof.rpm_pre_desc
        struct.pack_into(f">{p_cnt}H", b2, p_off, *(500 - i * 60 for i in range(p_cnt)))
    if prof.rpm_hyst_offset is not None:
        struct.pack_into(">HH", b2, prof.rpm_hyst_offset, 200, 100 if ver == 141 else 50)
    assert m


def _build_j1850_cal(
    *,
    blk1_off: int = 0x4000,
    blk2_len: int = 0x1800,
    ver: int = 141,
    blk1_ver: int | None = None,
    cal_id: str = "34232-06",
    populate_maps: bool = False,
) -> bytes:
    cal = bytearray(b"\xff" * hd.J1850_CAL_SIZE)
    magic = b"\x23\xe1\xde\x81" if blk1_off == 0x4000 else b"\x23\xe1\xea\x7f"
    struct.pack_into(">HH", cal, blk1_off, 0, 1)
    cal[blk1_off + 4 : blk1_off + 8] = hd.FLAGS_BLK1
    cal[blk1_off + 8] = ver if blk1_ver is None else blk1_ver
    struct.pack_into(">II", cal, blk1_off + 10, hd.J1850_BASE_ADDR + blk1_off, hd.J1850_BLK1_END)
    cal[blk1_off + 0x12 : blk1_off + 0x16] = magic
    cal[blk1_off + 0x100 : blk1_off + 0x110] = bytes(range(16))
    cal[hd.J1850_BLK6_OFFSET - 4 : hd.J1850_BLK6_OFFSET] = magic[1:] + bytes([hd.BLOCK_TAIL_SENTINEL])

    b2_off = hd.J1850_BLK2_OFFSET
    b2 = bytearray(blk2_len)
    struct.pack_into(">HH", b2, 0, 0, 2)
    b2[4:8] = hd.FLAGS_BLK2
    b2[8] = ver
    struct.pack_into(">II", b2, 10, hd.J1850_BLK2_START, hd.J1850_BLK2_START + blk2_len - 1)
    b2[0x12:0x1E] = cal_id.encode("ascii").ljust(12, b" ")[:12]
    b2[0x40:0x50] = b"\x11\x22\x33\x44" * 4
    if populate_maps and ver in hd.J1850_PROFILES:
        _populate_j1850_blk2_maps(b2, ver)
    b2[-1] = hd.BLOCK_TAIL_SENTINEL
    cs2 = hd._compute_block_cs(bytes(b2), 0, blk2_len)
    struct.pack_into(">H", b2, 0, cs2)
    cal[b2_off : b2_off + blk2_len] = b2

    b6_off = hd.J1850_BLK6_OFFSET
    struct.pack_into(">HH", cal, b6_off, 0, 6)
    cal[b6_off + 4 : b6_off + 8] = magic
    struct.pack_into(">II", cal, b6_off + 10, hd.J1850_BLK6_START, hd.J1850_BLK6_END)
    cal[-4:] = b"\xf8\x23\xf8\x2b"

    cs1 = hd._compute_block_cs(bytes(cal), blk1_off, b6_off - blk1_off, excluded=(b2_off, b2_off + blk2_len))
    struct.pack_into(">H", cal, blk1_off, cs1)
    cs6 = hd._compute_block_cs(bytes(cal), b6_off, hd.J1850_CAL_SIZE - b6_off)
    struct.pack_into(">H", cal, b6_off, cs6)
    return bytes(cal)


def _build_j1850_ori(**kwargs) -> bytes:
    clow = bytearray(hd.J1850_CONFIG_LOW_SIZE)
    clow[0x10 : 0x10 + len(FAKE_CLOW_SENTINEL)] = FAKE_CLOW_SENTINEL
    return hd._pack_j1850_ori(_make_ori_header(float(kwargs.get("ver", 141)), 3.0), bytes(clow), _build_j1850_cal(**kwargs))


@pytest.mark.parametrize("cal_ver", [617, 621])
def test_can_all_three_formats_verify_edit_and_xdf(cal_ver: int) -> None:
    ori = _build_can_ori(cal_ver, "SYNTH001A", fp3=(cal_ver == 617))
    cal = _build_can_cal(cal_ver, "SYNTH001A")
    tune = _build_can_blk2(cal_ver, "SYNTH001A")

    for raw, exp_fmt, xdf_target in [
        (ori, "centurion-can-ori", hd.extract_raw_calibration(ori)[1]),
        (cal, "raw-can-cal", cal),
        (tune, "raw-can-tune", tune),
    ]:
        rep = hd.verify_image(raw)
        assert rep.ok and rep.checksum_ok and rep.editable and rep.fmt == exp_fmt
        assert hd.repair_checksum(raw) == raw

        res = hd.apply_edits(
            raw,
            [
                {"kind": "cell", "map": "main_lambda", "row": 0, "col": 0, "raw": 212},
                {"kind": "scale", "map": "ve_front_tps", "pct": 10.0},
                {"kind": "offset", "map": "spark_rear", "delta_raw": -8},
                {"kind": "set_all", "map": "rpm_limit_table", "rpm": 6200},
                {"kind": "set_scalar", "map": "rpm_limit_secondary", "rpm": 5400},
            ],
        )
        assert not res.byte_identical_to_source
        assert hd.verify_image(res.output_bytes).ok
        if not rep.is_standalone_tune:
            # BLK1 and BLK0 checksums must remain unchanged when only BLK2 changes.
            assert res.blocks_before[0]["stored"] == res.blocks_after[0]["stored"]
            assert res.blocks_before[2]["stored"] == res.blocks_after[2]["stored"]

        xml = hd.export_xdf(raw)
        xdf = maps.XdfFile.from_string(xml)
        rendered = xdf.render(xdf_target)
        assert len(rendered["tables"]) == 7
        by_title = {t["title"]: t for t in rendered["tables"]}
        assert by_title["rpm_limit_secondary"]["values"][0][0] == 5100
        assert by_title["ve_front_tps"]["values"][0][0] == pytest.approx(80.0)


def test_privacy_sentinel_never_leaked_and_preserved_verbatim() -> None:
    ori = _build_can_ori(617, "41000184F")
    info = hd.inspect_image(ori, "/abs/safe.ori", map_name="rpm_limit_secondary")
    rep = hd.verify_image(ori)
    txt = hd.format_report(info)
    xml = hd.export_xdf(ori)
    res = hd.apply_edits(ori, [{"kind": "set_scalar", "rpm": 5400}])

    for blob in (json.dumps(info), json.dumps(rep.as_dict()), txt, xml, json.dumps(res.metadata_dict())):
        assert "FAKEVIN" not in blob
        assert "OPAQUE_CLOW" not in blob
        assert "OPAQUE_CMID" not in blob

    _, raw_cal = hd.extract_raw_calibration(ori)
    assert len(raw_cal) == hd.CAN_CAL_SIZE
    assert FAKE_VIN_SENTINEL not in raw_cal
    assert FAKE_CLOW_SENTINEL not in raw_cal
    assert FAKE_CMID_SENTINEL not in raw_cal

    p_before = hd.parse_image(ori)
    p_after = hd.parse_image(res.output_bytes)
    assert p_after.ori_header == p_before.ori_header
    assert p_after.config_low == p_before.config_low
    assert p_after.config_mid == p_before.config_mid


def test_j1850_unregistered_layouts_verify_repair_and_stay_checksum_only() -> None:
    for kw in (
        {"blk1_off": 0x4000, "blk2_len": 0x1800, "ver": 105, "cal_id": "105NG002"},
        {"blk1_off": 0x0000, "blk2_len": 0x2000, "ver": 200, "cal_id": "UNREG-J200"},
    ):
        ori = _build_j1850_ori(**kw)
        rep = hd.verify_image(ori)
        assert rep.ok and rep.repairable and not rep.editable and rep.fmt == "centurion-j1850-ori"
        parsed, cal = hd.extract_raw_calibration(ori)
        assert FAKE_VIN_SENTINEL not in cal and FAKE_CLOW_SENTINEL not in cal
        assert hd.verify_image(cal).ok
        b2 = cal[parsed.blk2_offset : parsed.blk2_offset + parsed.blk2_length]
        assert hd.verify_image(b2).ok

        # Stale BLK1 repairs cleanly without altering BLK2 checksum
        bad = bytearray(cal)
        bad[kw["blk1_off"] + 0x100] ^= 0x55
        assert not hd.verify_image(bytes(bad)).ok
        fixed = hd.repair_checksum(bytes(bad))
        assert hd.verify_image(fixed).ok
        assert fixed[0x8000:0x8002] == cal[0x8000:0x8002]

        with pytest.raises(hd.HarleyDelphiError, match="checksum-only"):
            hd.apply_edits(ori, [{"kind": "set_scalar", "rpm": 5500}])
        with pytest.raises(hd.HarleyDelphiError, match="XDF export refused"):
            hd.export_xdf(ori)


@pytest.mark.parametrize(
    ("ver", "blk1_off", "blk2_len", "cal_id", "fuel_map", "ve_map", "exp_tables"),
    [
        (9, 0x0000, 0x2000, "34427-10C", "main_lambda", "ve_front_map", 7),
        (127, 0x4000, 0x1800, "127NG002-000", "main_fuel_ratio", "ve_front_tps", 5),
        (141, 0x4000, 0x1800, "34232-06", "main_afr", "ve_front_tps", 7),
    ],
)
def test_j1850_all_three_formats_verify_edit_and_xdf(
    ver: int,
    blk1_off: int,
    blk2_len: int,
    cal_id: str,
    fuel_map: str,
    ve_map: str,
    exp_tables: int,
) -> None:
    ori = _build_j1850_ori(
        blk1_off=blk1_off, blk2_len=blk2_len, ver=ver, cal_id=cal_id, populate_maps=True
    )
    parsed, cal = hd.extract_raw_calibration(ori)
    tune = cal[parsed.blk2_offset : parsed.blk2_offset + parsed.blk2_length]

    for raw, exp_fmt, xdf_target in [
        (ori, "centurion-j1850-ori", cal),
        (cal, "raw-j1850-cal", cal),
        (tune, "raw-j1850-tune", tune),
    ]:
        rep = hd.verify_image(raw)
        assert rep.ok and rep.checksum_ok and rep.editable and rep.layout_ok and rep.fmt == exp_fmt
        assert hd.repair_checksum(raw) == raw

        info = hd.inspect_image(raw, "/abs/safe_j1850", map_name=ve_map)
        assert info["map_count"] == exp_tables
        assert "FAKEVIN" not in json.dumps(info) and "OPAQUE_CLOW" not in json.dumps(info)

        fuel_base = 213 if ver == 9 else (140 if ver == 141 else 138)
        edits: list[dict[str, object]] = [
            {"kind": "cell", "map": fuel_map, "row": 0, "col": 0, "raw": fuel_base - 4},
            {"kind": "scale", "map": ve_map, "pct": 5.0},
            {"kind": "offset", "map": "spark_rear", "delta_raw": -8},
        ]
        if ver in (9, 141):
            edits.append({"kind": "set_all", "rpm": 6000})
            edits.append({"kind": "set_scalar", "rpm": 5600 if ver == 9 else 6000})
        res = hd.apply_edits(raw, edits)
        assert not res.byte_identical_to_source
        assert hd.verify_image(res.output_bytes).ok
        if not rep.is_standalone_tune:
            assert res.blocks_before[0]["stored"] == res.blocks_after[0]["stored"]  # BLK1
            assert res.blocks_before[2]["stored"] == res.blocks_after[2]["stored"]  # BLK6

        if rep.is_container:
            p_after = hd.parse_image(res.output_bytes)
            assert p_after.ori_header == parsed.ori_header
            assert p_after.config_low == parsed.config_low

        xml = hd.export_xdf(raw)
        assert "FAKEVIN" not in xml and "OPAQUE_CLOW" not in xml
        assert "J1850" in xml and "BLK6" in xml
        xdf = maps.XdfFile.from_string(xml)
        rendered = xdf.render(xdf_target)
        assert len(rendered["tables"]) == exp_tables
        by_title = {t["title"]: t for t in rendered["tables"]}
        assert by_title[ve_map]["values"][0][0] == pytest.approx(80.0)
        assert by_title[ve_map]["x"][-1] == ("243" if ver == 9 else "220")
        if ver == 141:
            assert by_title["rpm_limit_table"]["x"] == [str(i) for i in range(9)]
            assert by_title["rpm_limit_secondary"]["values"][0][0] == 6200
        elif ver == 9:
            assert by_title["rpm_limit_table"]["x"][-1] == "256"
            assert by_title["rpm_limit_secondary"]["values"][0][0] == 5700

    if ver == 127:
        for bad in ({"kind": "set_all", "rpm": 6000}, {"kind": "set_scalar", "rpm": 6000}):
            with pytest.raises(hd.HarleyDelphiError, match="not supported on this profile"):
                hd.apply_edits(ori, [bad])


def test_j1850_registered_fail_closed_and_proposals() -> None:
    # Registered J1850 versions with blank BLK2 fail closed (still repairable).
    for ver, blk1_off, blk2_len in ((9, 0x0000, 0x2000), (127, 0x4000, 0x1800), (141, 0x4000, 0x1800)):
        blank = _build_j1850_cal(blk1_off=blk1_off, blk2_len=blk2_len, ver=ver, populate_maps=False)
        rep = hd.verify_image(blank)
        assert rep.ok and rep.repairable and not rep.editable and not rep.layout_ok
        assert rep.blocked_reason and "layout check failed" in rep.blocked_reason

        # Wrong BLK2 length fails closed.
        wrong_len = 0x1800 if blk2_len == 0x2000 else 0x2000
        bad_sz = _build_j1850_cal(blk1_off=blk1_off, blk2_len=wrong_len, ver=ver, populate_maps=False)
        rep_sz = hd.verify_image(bad_sz)
        assert rep_sz.ok and not rep_sz.editable

        # BLK1/BLK2 version mismatch fails closed.
        mm = _build_j1850_cal(
            blk1_off=blk1_off, blk2_len=blk2_len, ver=ver, blk1_ver=ver + 1, populate_maps=True
        )
        assert hd.verify_image(mm).ok and not hd.verify_image(mm).editable

    # Corrupt 141 hysteresis anchor -> layout check fails closed.
    cal141 = bytearray(_build_j1850_cal(ver=141, populate_maps=True))
    struct.pack_into(">HH", cal141, hd.J1850_BLK2_OFFSET + 0x0A3D, 0, 0)
    cal141 = bytearray(hd.repair_checksum(bytes(cal141)))
    assert hd.verify_image(bytes(cal141)).ok and not hd.verify_image(bytes(cal141)).editable

    # Corrupt 141 pre-rev-limit strictly decreasing anchor -> layout check fails closed.
    cal141b = bytearray(_build_j1850_cal(ver=141, populate_maps=True))
    struct.pack_into(">H", cal141b, hd.J1850_BLK2_OFFSET + 0x0A13, 100)
    cal141b = bytearray(hd.repair_checksum(bytes(cal141b)))
    assert hd.verify_image(bytes(cal141b)).ok and not hd.verify_image(bytes(cal141b)).editable

    # proposals() accepts J1850 BLK2 body edit and rejects VIN/config/header/tail/BLK6.
    jori = _build_j1850_ori(blk1_off=0x0000, blk2_len=0x2000, ver=9, cal_id="34427-10C", populate_maps=True)
    base = hd.ORI_HEADER_SIZE + hd.J1850_CONFIG_LOW_SIZE
    cand_ok = bytearray(jori)
    cand_ok[base + hd.J1850_BLK2_OFFSET + 0x200] ^= 0x03
    assert any(p["family"] == "harley_delphi" for p in cs.proposals(jori, bytes(cand_ok)))

    for bad_pos in (
        0x70,  # VIN slot
        hd.ORI_HEADER_SIZE + 0x10,  # config_low
        base + hd.J1850_BLK2_OFFSET,  # BLK2 checksum word
        base + hd.J1850_BLK2_OFFSET + 0x10,  # BLK2 header
        base + hd.J1850_BLK2_OFFSET + 0x2000 - 1,  # 0x55 sentinel
        base + hd.J1850_BLK6_OFFSET + 0x20,  # read-only BLK6
    ):
        cand_bad = bytearray(jori)
        cand_bad[bad_pos] ^= 0x01
        assert not any(p["family"] == "harley_delphi" for p in cs.proposals(jori, bytes(cand_bad))), hex(bad_pos)


def test_read_only_blocks_and_excluded_formats_refused() -> None:
    # Corrupt BLK0 (CAN)
    cal = bytearray(_build_can_cal(617))
    cal[hd.CAN_BLK0_OFFSET + 0x30] ^= 1
    rep = hd.verify_image(bytes(cal))
    assert not rep.ok and not rep.repairable and not rep.editable
    with pytest.raises(hd.HarleyDelphiError, match="read-only"):
        hd.repair_checksum(bytes(cal))
    with pytest.raises(hd.HarleyDelphiError, match="read-only"):
        hd.apply_edits(bytes(cal), [], allow_checksum_repair=True)

    # Corrupt BLK6 (J1850)
    jcal = bytearray(_build_j1850_cal())
    jcal[hd.J1850_BLK6_OFFSET + 0x30] ^= 1
    assert not hd.verify_image(bytes(jcal)).repairable

    # Excluded / malformed containers
    assert cs.verify_harley_delphi(b"NOTDELPHI" + bytes(196854)) is None
    assert cs.verify_harley_delphi(_make_ori_header() + bytes(110892 - hd.ORI_HEADER_SIZE)) is None
    assert cs.verify_harley_delphi(_make_ori_header() + bytes(65904 - hd.ORI_HEADER_SIZE)) is None

    bad_pad = bytearray(_build_can_ori())
    bad_pad[0x120] = 0x00
    assert not hd.verify_image(bytes(bad_pad)).ok

    bad_pref = bytearray(_build_can_ori())
    bad_pref[hd.ORI_HEADER_SIZE + 0x10] ^= 0x01
    assert not hd.verify_image(bytes(bad_pref)).ok

    bad_sep = bytearray(_build_can_ori())
    bad_sep[hd.ORI_HEADER_SIZE + hd.CAN_PREFIX_SIZE + 256] ^= 0x01
    assert not hd.verify_image(bytes(bad_sep)).ok

    bad_ver = bytearray(_build_can_ori())
    struct.pack_into("<f", bad_ver, 0x24, 2.0)
    assert not hd.verify_image(bytes(bad_ver)).ok

    # Unregistered CAN cal_ver -> checksum-only
    unk = _build_can_cal(700, "UNREG001")
    assert hd.verify_image(unk).ok and not hd.verify_image(unk).editable

    # Mismatched BLK1/BLK2 cal_version -> not editable
    mm = _build_can_cal(617, blk1_ver=621)
    assert hd.verify_image(mm).ok and not hd.verify_image(mm).editable

    # Non-FF byte in erased J1850 [0x0000, 0x4000) prefix
    bad_j = bytearray(_build_j1850_cal(blk1_off=0x4000))
    bad_j[0x100] = 0x00
    assert cs.verify_harley_delphi(bytes(bad_j)) is None


def test_edit_bounds_and_proposals_protection() -> None:
    ori = _build_can_ori(617)
    for bad_edits in (
        [{"kind": "offset", "map": "spark_front", "delta_raw": 17}],
        [{"kind": "scale", "map": "ve_front_tps", "pct": 16.0}],
        [{"kind": "set_scalar", "rpm": 5800}],  # +700 > 600
        [{"kind": "set_all", "rpm": 7600}],
        [
            {"kind": "cell", "map": "main_lambda", "row": 0, "col": 0, "raw": 218},
            {"kind": "scale", "map": "main_lambda", "pct": -1.0},
        ],
    ):
        with pytest.raises(hd.HarleyDelphiError):
            hd.apply_edits(ori, bad_edits)

    # proposals() accepts BLK2 body edit and rejects wrapper/config/header/checksum/BLK0
    cand_ok = bytearray(ori)
    cand_ok[hd._can_cal_to_file_offset(hd.CAN_TUNE_OFFSET + 0x100)] ^= 0x07
    assert any(p["family"] == "harley_delphi" for p in cs.proposals(ori, bytes(cand_ok)))

    for bad_pos in (
        0x70,  # VIN slot
        hd.ORI_HEADER_SIZE + hd.CAN_PREFIX_SIZE + 0x20,  # config_low
        hd.ORI_HEADER_SIZE + hd.CAN_PREFIX_SIZE + 256,  # page separator
        hd._can_cal_to_file_offset(hd.CAN_TUNE_OFFSET),  # BLK2 checksum word
        hd._can_cal_to_file_offset(hd.CAN_TUNE_OFFSET + 0x10),  # BLK2 header
        hd._can_cal_to_file_offset(hd.CAN_TUNE_OFFSET + hd.CAN_TUNE_SIZE - 1),  # 0x55 sentinel
        hd._can_cal_to_file_offset(hd.CAN_BLK0_OFFSET + 0x40),  # read-only BLK0
    ):
        cand_bad = bytearray(ori)
        cand_bad[bad_pos] ^= 0x01
        assert not any(p["family"] == "harley_delphi" for p in cs.proposals(ori, bytes(cand_bad))), hex(bad_pos)


def test_api_and_cli_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir = tmp_path / "data"
    monkeypatch.setattr(resources, "data_root", lambda: data_dir)

    src = tmp_path / "sample.ori"
    src.write_bytes(_build_can_ori(617, "41000184F"))
    api = Api(Workstation(record=False))

    st, body = api.post_tools_harley_delphi({"action": "bogus"})
    assert st == 400
    st, body = api.post_tools_harley_delphi({"action": "verify", "path": str(src), "extra": 1})
    assert st == 400
    st, body = api.post_tools_harley_delphi({"action": "verify", "path": str(src)})
    assert st == 200 and body["verification"]["ok"] and body["vin_not_read"]

    edits = [{"kind": "set_scalar", "rpm": 5400}]
    st, prev = api.post_tools_harley_delphi({"action": "preview", "path": str(src), "edits": edits})
    assert st == 200 and prev["writes_file"] is False and prev["changed_cells"] == 1

    # Missing/wrong confirm refused
    st, _ = api.post_tools_harley_delphi({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": prev["source_sha256"],
        "expected_output_sha256": prev["output_sha256"],
        "confirm": "WRONG",
    })
    assert st == 400

    st, built = api.post_tools_harley_delphi({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": prev["source_sha256"],
        "expected_output_sha256": prev["output_sha256"],
        "confirm": hdt.CONFIRM_BUILD,
    })
    assert st == 200 and built["writes_file"] is True
    out_p = Path(built["output_path"])
    assert out_p.suffix == ".ori" and out_p.is_file()
    assert stat.S_IMODE(os.stat(out_p).st_mode) == 0o600
    assert Path(built["manifest_path"]).is_file()

    # extract-raw requires confirm over HTTP
    st, _ = api.post_tools_harley_delphi({"action": "extract-raw", "path": str(src)})
    assert st == 400
    st, ext = api.post_tools_harley_delphi({
        "action": "extract-raw",
        "path": str(src),
        "confirm": hdt.CONFIRM_EXTRACT,
    })
    assert st == 200 and ext["raw_size"] == hd.CAN_CAL_SIZE and ext["header_and_config_stripped"]
    assert Path(ext["output_path"]).is_file()

    st, xdf_res = api.post_tools_harley_delphi({"action": "export-xdf", "path": str(src)})
    assert st == 200 and Path(xdf_res["xdf_path"]).is_file()

    # CLI checks
    cli_raw = tmp_path / "cli_raw.bin"
    cli_out = tmp_path / "cli_out.ori"
    cli_xdf = tmp_path / "cli.xdf"
    assert cli_main(["harley-delphi", "inspect", str(src), "--text"]) == 0
    assert cli_main(["harley-delphi", "verify", str(src)]) == 0
    assert cli_main(["harley-delphi", "extract-raw", str(src), "--out", str(cli_raw)]) == 0
    assert cli_raw.read_bytes() == hd.extract_raw_calibration(src.read_bytes())[1]
    assert cli_main(["harley-delphi", "build", str(src), "--edits", json.dumps(edits), "--out", str(cli_out)]) == 0
    assert cli_out.is_file()
    assert cli_main(["harley-delphi", "export-xdf", str(cli_raw), "--out", str(cli_xdf)]) == 0
    assert cli_xdf.is_file()

    # J1850 CLI/API roundtrip
    jsrc = tmp_path / "sample_j1850.ori"
    jsrc.write_bytes(_build_j1850_ori(blk1_off=0x0000, blk2_len=0x2000, ver=9, cal_id="34427-10C", populate_maps=True))
    jedits = [{"kind": "set_scalar", "rpm": 5600}, {"kind": "scale", "map": "ve_front_map", "pct": 2.0}]
    st, jprev = api.post_tools_harley_delphi({"action": "preview", "path": str(jsrc), "edits": jedits})
    assert st == 200 and jprev["bus"] == "j1850" and jprev["changed_cells"] > 1
    st, jxdf = api.post_tools_harley_delphi({"action": "export-xdf", "path": str(jsrc)})
    assert st == 200 and Path(jxdf["xdf_path"]).is_file()
    jout = tmp_path / "cli_j1850_out.ori"
    assert cli_main(["harley-delphi", "build", str(jsrc), "--edits", json.dumps(jedits), "--out", str(jout)]) == 0
    assert hd.verify_image(jout.read_bytes()).ok


def _build_j1850_early_flash(
    ver: int = 105,
    cal_id: str = "BHB10503-000",
    *,
    populate_maps: bool = True,
) -> bytes:
    flash = bytearray(hd.J1850_EARLY_FLASH_SIZE)
    flash[0] = 0x02
    flash[3:7] = hd.FLAGS_BLK1
    flash[7] = ver
    id_bytes = cal_id.encode("ascii").ljust(12, b" ")
    flash[8:20] = id_bytes
    flash[20:32] = id_bytes

    if populate_maps and ver in hd.J1850_PROFILES and hd.J1850_PROFILES[ver].is_early_j1850:
        prof = hd.J1850_PROFILES[ver]
        m = prof.map_by_name
        for d_off, zp, ny, yp, nx, xp in prof.early_descriptors:
            struct.pack_into(">HBHBH", flash, d_off, zp, ny, yp, nx, xp)
        for b_off, val in prof.early_byte_anchors:
            flash[b_off] = val
        assert prof.rpm_pre_desc is not None
        p_off, p_cnt = prof.rpm_pre_desc
        struct.pack_into(f">{p_cnt}H", flash, p_off, 1250, 701, 431, 293, 218, 169, 133)
        assert prof.early_zero_words is not None
        z_off, z_cnt = prof.early_zero_words
        struct.pack_into(f">{z_cnt}H", flash, z_off, *([0] * z_cnt))
        assert prof.early_marker is not None
        struct.pack_into(">H", flash, prof.early_marker[0], prof.early_marker[1])

        afr_x = [26, 53, 80, 108, 121, 135, 148, 162, 175, 189, 216] + [243] * 6
        afr_y = [750, 1000, 1250, 1500, 1750, 2000, 2250, 2500, 3000, 3500, 4000, 4500, 5000, 5500, 6000, 6500, 7000]
        assert m["main_fuel_ratio"].x_offset is not None and m["main_fuel_ratio"].y_offset is not None
        flash[m["main_fuel_ratio"].x_offset : m["main_fuel_ratio"].x_offset + 17] = bytes(afr_x)
        struct.pack_into(">17H", flash, m["main_fuel_ratio"].y_offset, *afr_y)
        for r in range(17):
            for c in range(17):
                flash[m["main_fuel_ratio"].z_offset + r * 17 + c] = 132 if c < 12 else 151

        ve_x = [0, 5, 11, 16, 22, 33, 44, 55, 66, 88, 132, 176] + [220] * 5
        ve_y = [750, 1000, 1125, 1250, 1500, 1750, 2000, 2250, 2500, 2750, 3000, 3500, 4000, 4500, 5000, 5500, 6000, 6500] + [7000] * 13
        assert m["ve_front_tps"].x_offset is not None and m["ve_front_tps"].y_offset is not None
        flash[m["ve_front_tps"].x_offset : m["ve_front_tps"].x_offset + 17] = bytes(ve_x)
        struct.pack_into(">31H", flash, m["ve_front_tps"].y_offset, *ve_y)
        for r in range(19):
            for c in range(13):
                flash[m["ve_front_tps"].z_offset + r * 17 + c] = 150 + (c % 5)
                flash[m["ve_rear_tps"].z_offset + r * 17 + c] = 155 + (c % 5)

        spk_x = [13, 26, 53, 80, 108, 135, 162, 189, 216, 230] + [243] * 7
        spk_y = [750, 1000, 1250, 1500, 1750, 2000, 2250, 2500, 2750, 3000, 3500, 4000, 4500, 5000, 5500, 6000, 7000]
        assert m["spark_front"].x_offset is not None and m["spark_front"].y_offset is not None
        flash[m["spark_front"].x_offset : m["spark_front"].x_offset + 17] = bytes(spk_x)
        struct.pack_into(">17H", flash, m["spark_front"].y_offset, *spk_y)
        for i in range(17 * 17):
            flash[m["spark_front"].z_offset + i] = 104
            flash[m["spark_rear"].z_offset + i] = 108

        struct.pack_into(">4H", flash, m["rpm_limit_front"].z_offset, 6500, 6400, 8000, 8000)
        struct.pack_into(">4H", flash, m["rpm_limit_rear"].z_offset, 6700, 6600, 8000, 8000)

    # Boot markers & reset vector (CPU12 0xF7FB..0xF804 & 0xFFFE)
    flash[hd.J1850_EARLY_BOOT_MAGIC_A : hd.J1850_EARLY_BOOT_MAGIC_A + 4] = b"\x00\x8f\x4c\xd8"
    flash[hd.J1850_EARLY_BOOT_SENTINEL_OFF] = hd.BLOCK_TAIL_SENTINEL
    flash[hd.J1850_EARLY_BOOT_HEADER_OFF] = 0x01
    flash[hd.J1850_EARLY_BOOT_MAGIC_B : hd.J1850_EARLY_BOOT_MAGIC_B + 4] = b"\x00\x8f\x4c\xd8"
    struct.pack_into(">H", flash, hd.J1850_EARLY_RESET_VEC_OFF, 0xF81E)

    # Positive u16be byte sum at +1 (CPU12 ROM 0xF62F..0xF66B)
    cs_val = sum(flash[3:]) & 0xFFFF
    struct.pack_into(">H", flash, 1, cs_val)
    return bytes(flash)


def _build_j1850_early_ori(ver: int = 105, cal_id: str = "BHB10503-000", *, populate_maps: bool = True) -> bytes:
    hdr = _make_ori_header(hdr_id=float(ver), fmt_ver=3.0, magic=b"Delphi ")
    prefix = bytearray(hd.J1850_EARLY_FILL_WORD * (hd.J1850_EARLY_PREFIX_SIZE // 2))
    # Synthetic EEPROM PN/VIN sentinels at [0x0920, 0x0939) & opaque marker in [0x0900, 0x0D00)
    prefix[0x0920:0x0928] = b"99999-99"
    prefix[0x0928 : 0x0928 + len(FAKE_VIN_SENTINEL)] = FAKE_VIN_SENTINEL
    prefix[0x0A00 : 0x0A00 + len(FAKE_CLOW_SENTINEL)] = FAKE_CLOW_SENTINEL
    trailer = b"\xff" * hd.J1850_EARLY_TRAILER_SIZE
    flash = _build_j1850_early_flash(ver=ver, cal_id=cal_id, populate_maps=populate_maps)
    return hdr + bytes(b ^ hd.ORI_XOR_KEY for b in bytes(prefix) + flash + trailer)


def test_j1850_early_verify_privacy_edit_proposals_and_xdf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    flash = _build_j1850_early_flash()
    ori = _build_j1850_early_ori()
    assert len(flash) == hd.J1850_EARLY_FLASH_SIZE == 0x8000
    assert len(ori) == hd.J1850_EARLY_ORI_SIZE == 65904

    for payload, exp_fmt, exp_cs_off in (
        (ori, "centurion-j1850-early-ori", hd.ORI_HEADER_SIZE + hd.J1850_EARLY_PREFIX_SIZE + 1),
        (flash, "raw-j1850-early", 1),
    ):
        rep = hd.verify_image(payload)
        assert rep.ok and rep.checksum_ok and rep.repairable and rep.editable and rep.layout_ok
        assert rep.fmt == exp_fmt and rep.bus == "j1850" and rep.cal_version == 105
        assert rep.cal_id == "BHB10503-000" and len(rep.blocks) == 1
        assert rep.blocks[0].file_offset == exp_cs_off
        assert rep.blocks[0].stored == sum(flash[3:]) & 0xFFFF

        # Verify positive checksum record in ecu_image_checksums
        rec = cs.verify_harley_delphi(payload)
        assert rec is not None and rec["ok"] and rec["checksum_offset"] == exp_cs_off
        assert rec["checksum_spans"] == [(exp_cs_off, 2)]

        # Inspection never leaks header VIN, EEPROM VIN, or opaque markers
        info = hd.inspect_image(payload, map_name="rpm_limit_front")
        blob = json.dumps(info).encode("utf-8") + hd.format_report(info).encode("utf-8")
        for sentinel in (FAKE_VIN_SENTINEL, FAKE_CLOW_SENTINEL, b"99999-99"):
            assert sentinel not in blob
        assert info["map_count"] == 7

        # No-op build is byte-identical
        noop = hd.apply_edits(payload, [])
        assert noop.byte_identical_to_source and noop.output_bytes == payload

        # Bounded edits: scale VE (zero padding stays 0), offset spark, cell rev limits
        edits = [
            {"kind": "scale", "map": "ve_front_tps", "pct": 5.0},
            {"kind": "offset", "map": "spark_rear", "delta_raw": -4},
            {"kind": "cell", "map": "rpm_limit_front", "row": 0, "col": 0, "raw": 6600},
            {"kind": "cell", "map": "rpm_limit_rear", "row": 0, "col": 1, "raw": 6650},
        ]
        res = hd.apply_edits(payload, edits)
        assert not res.byte_identical_to_source and res.edits_applied == 4
        assert hd.verify_image(res.output_bytes).ok
        # Adjacent high-mode [8000, 8000] words and zero-padded VE row 19 untouched
        after_parsed = hd.parse_image(res.output_bytes)
        assert struct.unpack_from(">HH", after_parsed.cal, 0x0AB8) == (8000, 8000)
        assert struct.unpack_from(">HH", after_parsed.cal, 0x0AC0) == (8000, 8000)
        assert after_parsed.cal[0x01CA + 19 * 17 : 0x01CA + 20 * 17] == b"\x00" * 17

        # Post-edit cut < resume and set_all/set_scalar refused
        with pytest.raises(hd.HarleyDelphiError, match="cut RPM"):
            hd.apply_edits(payload, [{"kind": "cell", "map": "rpm_limit_front", "row": 0, "col": 0, "raw": 6300}])
        with pytest.raises(hd.HarleyDelphiError, match="not supported"):
            hd.apply_edits(payload, [{"kind": "set_all", "rpm": 6200}])
        with pytest.raises(hd.HarleyDelphiError, match="not supported"):
            hd.apply_edits(payload, [{"kind": "set_scalar", "rpm": 6200}])

        # XDF export parses cleanly via maps.XdfFile.from_string
        xdf_text = hd.export_xdf(payload)
        assert "0x8000..0xFFFF" in xdf_text and "sum(bytes[3:])" in xdf_text
        parsed_xdf = maps.XdfFile.from_string(xdf_text)
        assert len(parsed_xdf.tables) == 7
        by_title = {t.title: t for t in parsed_xdf.tables}
        assert by_title["rpm_limit_front"].embedded is not None
        assert by_title["rpm_limit_rear"].embedded is not None
        assert by_title["rpm_limit_front"].values(
            flash, by_title["rpm_limit_front"].embedded.address, little_endian=False
        ) == [[6500.0, 6400.0]]
        assert by_title["rpm_limit_rear"].values(
            flash, by_title["rpm_limit_rear"].embedded.address, little_endian=False
        ) == [[6700.0, 6600.0]]

    # extract-raw strips header + EEPROM/VIN prefix + 0xFF trailer
    _, extracted = hd.extract_raw_calibration(ori)
    assert extracted == flash
    assert FAKE_VIN_SENTINEL not in extracted and FAKE_CLOW_SENTINEL not in extracted

    # Proposals allowed only inside calibration [0x0020, 0x1600)
    base_flash_off = hd.ORI_HEADER_SIZE + hd.J1850_EARLY_PREFIX_SIZE
    cand_ok = bytearray(ori)
    cand_ok[base_flash_off + 0x0500] ^= 0x01
    props = [p for p in cs.proposals(ori, bytes(cand_ok)) if p["family"] == "harley_delphi"]
    assert props
    repaired = cs.repair_harley_delphi(bytes(cand_ok))
    assert hd.verify_image(repaired).ok
    for bad_pos in (
        0x10,  # Centurion header
        hd.ORI_HEADER_SIZE + 0x0930,  # EEPROM VIN slot
        base_flash_off + 0x0005,  # flash header flags
        base_flash_off + hd.J1850_EARLY_CAL_END,  # start of read-only code/vectors
        base_flash_off + 0x77FF,  # boot sentinel
        len(ori) - 1,  # 0xFF trailer
    ):
        cand_bad = bytearray(ori)
        cand_bad[bad_pos] ^= 0x01
        assert not any(p["family"] == "harley_delphi" for p in cs.proposals(ori, bytes(cand_bad))), hex(bad_pos)

    # Structural / layout tamper refusals
    for desc_off in (0x0173, 0x03D9, 0x062A, 0x0786, 0x0B17):
        bad = bytearray(flash)
        bad[desc_off + 2] ^= 0x01
        struct.pack_into(">H", bad, 1, sum(bad[3:]) & 0xFFFF)
        rep = hd.verify_image(bytes(bad))
        assert rep.ok and rep.repairable and not rep.editable

    for off in (0x0172, 0x0629, 0x0B16, 0x0AC4, 0x0AAA):
        bad = bytearray(flash)
        bad[off] ^= 0x01
        struct.pack_into(">H", bad, 1, sum(bad[3:]) & 0xFFFF)
        assert not hd.verify_image(bytes(bad)).editable

    bad_cut = bytearray(flash)
    struct.pack_into(">HH", bad_cut, 0x0AB4, 6300, 6400)
    struct.pack_into(">H", bad_cut, 1, sum(bad_cut[3:]) & 0xFFFF)
    assert not hd.verify_image(bytes(bad_cut)).editable

    for bad_hdr_off in (0, 3, 20, hd.J1850_EARLY_BOOT_SENTINEL_OFF, hd.J1850_EARLY_BOOT_MAGIC_A):
        bad = bytearray(flash)
        bad[bad_hdr_off] ^= 0x01
        assert cs.verify_harley_delphi(bytes(bad)) is None

    for bad_ori_off in (hd.ORI_HEADER_SIZE + 0x10, hd.ORI_HEADER_SIZE + 0x1000, len(ori) - 10):
        bad = bytearray(ori)
        bad[bad_ori_off] ^= 0x01
        assert cs.verify_harley_delphi(bytes(bad)) is None

    # Unknown early cal_version -> checksum-only
    unk = _build_j1850_early_flash(ver=106, cal_id="BHB10600-000", populate_maps=False)
    urep = hd.verify_image(unk)
    assert urep.ok and urep.repairable and not urep.editable

    # Newer J1850 with cal_ver=105 must NOT cross-match early profile
    newer_105 = _build_j1850_cal(ver=105, cal_id="NEW10500-000", populate_maps=False)
    nrep = hd.verify_image(newer_105)
    assert nrep.ok and nrep.fmt == "raw-j1850-cal" and not nrep.editable

    # API & CLI roundtrip
    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    api = Api(Workstation())
    src = tmp_path / "early.ori"
    src.write_bytes(ori)
    st, ext = api.post_tools_harley_delphi({
        "action": "extract-raw",
        "path": str(src),
        "confirm": hdt.CONFIRM_EXTRACT,
    })
    assert st == 200 and ext["raw_format"] == "raw-j1850-early" and ext["raw_size"] == 0x8000
    assert Path(ext["output_path"]).read_bytes() == flash
