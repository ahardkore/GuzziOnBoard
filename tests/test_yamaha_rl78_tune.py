"""Tests for read-only Yamaha RL78/F13 R5F10PLH inspection & XDF export."""
from __future__ import annotations

import json
import struct
import subprocess
import sys
from pathlib import Path

import pytest

from guzzionboard import ecu_image_checksums as cs
from guzzionboard import maps, yamaha_rl78, yamaha_rl78_tune
from guzzionboard.server import ROUTES_POST


def _build_synthetic_rl78(
    *,
    cal_id: bytes = b"SYNTH-RL78-0001",
    bad_checksum: bool = False,
    pad_byte: int = 0xFF,
) -> bytes:
    buf = bytearray(b"\xFF" * yamaha_rl78.SLICE_SIZE)
    assert len(cal_id) <= 32
    buf[2 : 2 + len(cal_id)] = cal_id
    buf[2 + len(cal_id) : 34] = b"\x00" * (32 - len(cal_id))

    # Build 2 x 3D (one u16le, one odd-cell u8) and 2 x 2D (one u16le, one odd-cell u8)
    blocks: list[bytes] = []
    # 3D #0: 3x2 u16le, negative i16le X axis
    b0 = bytearray()
    b0 += struct.pack("<H", 3) + struct.pack("<3h", -20, 0, 40)
    b0 += struct.pack("<H", 2) + struct.pack("<2h", 1000, 5000)
    b0 += struct.pack("<6H", 100, 200, 300, 400, 500, 600)
    blocks.append(bytes(b0))
    # 3D #1: 3x3 u8 + 1 pad byte (10 bytes total)
    b1 = bytearray()
    b1 += struct.pack("<H", 3) + struct.pack("<3h", 0, 50, 100)
    b1 += struct.pack("<H", 3) + struct.pack("<3h", 1500, 3000, 6000)
    b1 += bytes([1, 2, 3, 4, 5, 6, 7, 8, 9, pad_byte])
    blocks.append(bytes(b1))
    # 2D #0: 4 u16le
    b2 = bytearray()
    b2 += struct.pack("<H", 4) + struct.pack("<4h", -40, -10, 20, 80)
    b2 += struct.pack("<4H", 1000, 1100, 1200, 1300)
    blocks.append(bytes(b2))
    # 2D #1: 5 u8 + 1 pad byte
    b3 = bytearray()
    b3 += struct.pack("<H", 5) + struct.pack("<5h", 0, 10, 20, 30, 40)
    b3 += bytes([11, 22, 33, 44, 55, pad_byte])
    blocks.append(bytes(b3))

    n3, n2 = 2, 2
    total = n3 + n2
    struct.pack_into("<HH", buf, 34, n3, n2)
    dup_off = 38 + 4 * total + 8
    cursor = dup_off + 4 * total
    ptrs: list[int] = []
    for blk in blocks:
        assert len(blk) % 2 == 0
        ptrs.append(yamaha_rl78.FLASH_BASE + cursor)
        buf[cursor : cursor + len(blk)] = blk
        cursor += len(blk)
    scalar_off = cursor
    struct.pack_into(f"<{total}I", buf, 38, *ptrs)
    struct.pack_into("<II", buf, 38 + 4 * total, yamaha_rl78.FLASH_BASE + scalar_off, yamaha_rl78.FLASH_BASE + dup_off)
    struct.pack_into(f"<{total}I", buf, dup_off, *ptrs)
    # Leave trailing 0x6BFE word as arbitrary value included in sum
    struct.pack_into("<H", buf, yamaha_rl78.TRAILER_OFFSET, 0x1234)
    total_sum = sum(struct.unpack_from(f"<{(yamaha_rl78.SLICE_SIZE - 2) // 2}H", buf, 2)) & 0xFFFF
    if bad_checksum:
        total_sum ^= 0x0001
    struct.pack_into("<H", buf, 0, total_sum)
    return bytes(buf)


def test_parse_verify_inspect_and_xdf_roundtrip():
    raw = _build_synthetic_rl78()
    assert "yamaha_rl78" in cs.VERIFY_ONLY
    assert "yamaha_rl78" not in cs.REPAIRERS

    ver = yamaha_rl78.verify_slice(raw)
    assert ver["ok"] is True
    assert ver["structure_ok"] is True
    assert ver["repairable"] is False
    assert ver["editable"] is False
    assert ver["table_count_3d"] == 2
    assert ver["table_count_2d"] == 2
    assert ver["warnings"] == []

    insp = yamaha_rl78.inspect_slice(raw, "mem.bin", table_name="map3d_000")
    assert insp["read_only"] is True
    assert insp["selected_map"]["x_axis_i16"] == [-20, 0, 40]
    assert insp["selected_map"]["y_axis_i16"] == [1000, 5000]
    assert insp["selected_map"]["values"] == [[100, 200, 300], [400, 500, 600]]
    assert insp["selected_map"]["z_type"] == "u16le_raw"

    insp_u8 = yamaha_rl78.inspect_slice(raw, "mem.bin", table_name="map3d_001")
    assert insp_u8["selected_map"]["z_type"] == "u8_raw"
    assert insp_u8["selected_map"]["pad_byte"] == "0xFF"
    assert insp_u8["selected_map"]["values"] == [[1, 2, 3], [4, 5, 6], [7, 8, 9]]

    xdf_xml = yamaha_rl78.export_xdf(raw)
    xf = maps.XdfFile.from_string(xdf_xml)
    assert len(xf.tables) == 4
    rendered = xf.render(raw)
    assert len(rendered["tables"]) == 4
    t0 = rendered["tables"][0]
    assert t0["title"] == "map3d_000"
    assert t0["values"] == [[100, 200, 300], [400, 500, 600]]


def test_stale_checksum_and_non_ff_pad_still_inspectable_with_warnings():
    raw = _build_synthetic_rl78(bad_checksum=True, pad_byte=0x00)
    ver = yamaha_rl78.verify_slice(raw)
    assert ver["ok"] is False
    assert ver["structure_ok"] is True
    assert len(ver["warnings"]) >= 2


def test_rejects_wrong_size_and_corrupt_block():
    with pytest.raises(yamaha_rl78.YamahaRl78Error):
        yamaha_rl78.parse_slice(b"\x00" * 1024)
    raw = bytearray(_build_synthetic_rl78())
    # Corrupt nx of first 3D table beyond block end
    first_off = struct.unpack_from("<I", raw, 38)[0] - yamaha_rl78.FLASH_BASE
    struct.pack_into("<H", raw, first_off, 200)
    with pytest.raises(yamaha_rl78.YamahaRl78Error):
        yamaha_rl78.parse_slice(bytes(raw))


def test_file_helpers_and_cli_and_read_only_api(tmp_path: Path):
    src = tmp_path / "slice.bin"
    src.write_bytes(_build_synthetic_rl78())
    out_xdf = tmp_path / "slice.xdf"

    res = yamaha_rl78_tune.export_yamaha_rl78_xdf(str(src), output_path=str(out_xdf))
    assert res["writes_file"] is True
    assert res["read_only_export"] is True
    assert res["table_count_total"] == 4
    assert out_xdf.is_file()
    assert len(maps.XdfFile.from_string(out_xdf.read_text(encoding="utf-8")).tables) == 4

    # Refuse relative paths
    with pytest.raises(ValueError):
        yamaha_rl78_tune.verify_yamaha_rl78_file("relative.bin")

    # API route registered and strictly rejects preview/build/non-string actions
    assert "/api/tools/yamaha-rl78" in ROUTES_POST
    from guzzionboard.server_tune_tools import OfflineTuneToolsMixin

    api_obj = OfflineTuneToolsMixin()
    for bad in ("preview", "build", "repair", None, 123, ["verify"]):
        code, payload = api_obj.post_tools_yamaha_rl78({"action": bad, "path": str(src)})
        assert code == 400 and "error" in payload
    code, payload = api_obj.post_tools_yamaha_rl78({"action": "verify", "path": str(src), "repair": True})
    assert code == 400
    code, payload = api_obj.post_tools_yamaha_rl78({"action": "verify", "path": str(src)})
    assert code == 200 and payload["ok"] is True

    # CLI verify exit 0 on ok, 1 on stale checksum
    proc = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "yamaha-rl78", "verify", str(src)],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["cal_id"] == "SYNTH-RL78-0001"

    bad_src = tmp_path / "bad.bin"
    bad_src.write_bytes(_build_synthetic_rl78(bad_checksum=True))
    proc_bad = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "yamaha-rl78", "verify", str(bad_src)],
        capture_output=True, text=True, check=False,
    )
    assert proc_bad.returncode == 1
