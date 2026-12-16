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


def _build_j1850_cal(*, blk1_off: int = 0x4000, blk2_len: int = 0x1800, ver: int = 141, cal_id: str = "34232-06") -> bytes:
    cal = bytearray(b"\xff" * hd.J1850_CAL_SIZE)
    magic = b"\x23\xe1\xde\x81"
    struct.pack_into(">HH", cal, blk1_off, 0, 1)
    cal[blk1_off + 4 : blk1_off + 8] = hd.FLAGS_BLK1
    cal[blk1_off + 8] = ver
    struct.pack_into(">II", cal, blk1_off + 10, hd.J1850_BASE_ADDR + blk1_off, hd.J1850_BLK1_END)
    cal[blk1_off + 0x12 : blk1_off + 0x16] = magic
    cal[blk1_off + 0x100 : blk1_off + 0x110] = bytes(range(16))
    cal[hd.J1850_BLK6_OFFSET - 4 : hd.J1850_BLK6_OFFSET] = magic[1:] + bytes([hd.BLOCK_TAIL_SENTINEL])

    b2_off = hd.J1850_BLK2_OFFSET
    struct.pack_into(">HH", cal, b2_off, 0, 2)
    cal[b2_off + 4 : b2_off + 8] = hd.FLAGS_BLK2
    cal[b2_off + 8] = ver
    struct.pack_into(">II", cal, b2_off + 10, hd.J1850_BLK2_START, hd.J1850_BLK2_START + blk2_len - 1)
    cal[b2_off + 0x12 : b2_off + 0x1E] = cal_id.encode("ascii").ljust(12, b" ")[:12]
    cal[b2_off + 0x40 : b2_off + 0x50] = b"\x11\x22\x33\x44" * 4
    cal[b2_off + blk2_len - 1] = hd.BLOCK_TAIL_SENTINEL

    b6_off = hd.J1850_BLK6_OFFSET
    struct.pack_into(">HH", cal, b6_off, 0, 6)
    cal[b6_off + 4 : b6_off + 8] = magic
    struct.pack_into(">II", cal, b6_off + 10, hd.J1850_BLK6_START, hd.J1850_BLK6_END)
    cal[-4:] = b"\xf8\x23\xf8\x2b"

    cs2 = hd._compute_block_cs(bytes(cal), b2_off, blk2_len)
    struct.pack_into(">H", cal, b2_off, cs2)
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


def test_j1850_layouts_verify_repair_and_stay_checksum_only() -> None:
    for kw in (
        {"blk1_off": 0x4000, "blk2_len": 0x1800, "ver": 141, "cal_id": "34232-06"},
        {"blk1_off": 0x0000, "blk2_len": 0x2000, "ver": 9, "cal_id": "34427-10C"},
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
