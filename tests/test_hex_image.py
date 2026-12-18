"""Tests for clean-room Intel HEX & Motorola S-Record codec and CLI/API."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from guzzionboard import hex_image
from guzzionboard.server import ROUTES_POST
from guzzionboard.server_tune_tools import OfflineTuneToolsMixin


@pytest.mark.parametrize("fmt,base", [
    ("ihex", 0x0000),
    ("ihex", 0x08001234),
    ("s19", 0x1000),
    ("s28", 0x020400),
    ("s37", 0x08010000),
])
def test_roundtrip_ihex_and_srec(tmp_path: Path, fmt: str, base: int):
    payload = bytes((i * 37 + 13) & 0xFF for i in range(137))
    bin_in = tmp_path / f"in_{fmt}.bin"
    bin_in.write_bytes(payload)
    hex_out = tmp_path / f"out.{fmt}"
    res_enc = hex_image.convert_bin_to_hex(
        str(bin_in), fmt=fmt, output_path=str(hex_out), base_address=base, bytes_per_line=16
    )
    assert res_enc["writes_file"] is True
    assert res_enc["output_format"] == ("intel-hex" if fmt == "ihex" else f"motorola-{fmt}")

    info = hex_image.inspect_hex_file(str(hex_out))
    assert info["checksums_ok"] is True
    assert info["total_payload_bytes"] == len(payload)
    assert info["min_address"] == f"0x{base:X}"

    bin_out = tmp_path / f"back_{fmt}.bin"
    res_dec = hex_image.convert_hex_to_bin(
        str(hex_out), output_path=str(bin_out), base_address=base, size=len(payload)
    )
    assert res_dec["writes_file"] is True
    assert bin_out.read_bytes() == payload


def test_skip_fill_and_diff(tmp_path: Path):
    raw_a = b"\xFF" * 32 + b"\x01\x02\x03\x04" + b"\xFF" * 12
    raw_b = b"\xFF" * 32 + b"\x01\x99\x03\x04" + b"\xFF" * 12
    fa = tmp_path / "a.bin"
    fb = tmp_path / "b.bin"
    fa.write_bytes(raw_a)
    fb.write_bytes(raw_b)
    ha = tmp_path / "a.hex"
    sb = tmp_path / "b.s19"
    hex_image.convert_bin_to_hex(str(fa), fmt="ihex", output_path=str(ha), skip_fill=0xFF)
    hex_image.convert_bin_to_hex(str(fb), fmt="s19", output_path=str(sb), skip_fill=0xFF)
    data_lines = [ln for ln in ha.read_text().splitlines() if len(ln) >= 9 and ln[7:9] == "00"]
    assert len(data_lines) == 1  # both 0xFF-only 16-byte lines omitted

    diff = hex_image.diff_hex_images(str(ha), str(sb))
    assert diff["identical"] is False
    assert diff["differing_bytes"] == 1
    assert diff["diffs"][0]["address"] == "0x21"


def test_rejects_bad_checksum_overlap_and_symlink(tmp_path: Path):
    bad_chk = ":02000000123400\n:00000001FF\n"
    f_bad = tmp_path / "bad.hex"
    f_bad.write_text(bad_chk, encoding="utf-8")
    with pytest.raises(ValueError, match="checksum"):
        hex_image.inspect_hex_file(str(f_bad))

    # Two data records both writing address 0x0000
    encoded = hex_image.encode_intel_hex(b"\xAA\xBB", base_address=0).splitlines()
    data_line = next(ln for ln in encoded if ln[7:9] == "00")
    overlap = f"{data_line}\n{data_line}\n:00000001FF\n"
    f_ov = tmp_path / "ov.hex"
    f_ov.write_text(overlap, encoding="utf-8")
    with pytest.raises(ValueError, match="(?i)overlap"):
        hex_image.inspect_hex_file(str(f_ov))

    # Symlink rejected
    good = tmp_path / "good.hex"
    good.write_text(hex_image.encode_intel_hex(b"\x01\x02"), encoding="utf-8")
    link = tmp_path / "link.hex"
    link.symlink_to(good)
    with pytest.raises((ValueError, OSError)):
        hex_image.inspect_hex_file(str(link))

    # S-Record bad count rejected
    f_s = tmp_path / "bad.s19"
    f_s.write_text("S1040000010200\n", encoding="utf-8")
    with pytest.raises(ValueError):
        hex_image.inspect_hex_file(str(f_s))


def test_api_and_cli_hex_image(tmp_path: Path):
    assert "/api/tools/hex-image" in ROUTES_POST
    hx = tmp_path / "t.hex"
    hx.write_text(hex_image.encode_intel_hex(b"ABCD", base_address=0x100), encoding="utf-8")
    api = OfflineTuneToolsMixin()
    code, res = api.post_tools_hex_image({"action": "inspect", "path": str(hx)})
    assert code == 200 and res["total_payload_bytes"] == 4
    code, _ = api.post_tools_hex_image({"action": "bogus"})
    assert code == 400
    code, _ = api.post_tools_hex_image({"action": "inspect", "path": str(hx), "extra": 1})
    assert code == 400
    code, _ = api.post_tools_hex_image({"action": ["inspect"]})
    assert code == 400

    proc = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "hex-image", "inspect", str(hx)],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["total_payload_bytes"] == 4


def test_hex_image_slice_and_merge_api_and_cli(tmp_path, monkeypatch):
    from guzzionboard import hex_image as hi
    from guzzionboard import resources
    from guzzionboard.server_tune_tools import OfflineTuneToolsMixin

    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "home"))
    part_a = tmp_path / "a.bin"
    part_b = tmp_path / "b.bin"
    part_a.write_bytes(b"\x01\x02\x03\x04")
    part_b.write_bytes(b"\xAA\xBB")

    api = OfflineTuneToolsMixin()
    code, mres = api.post_tools_hex_image({
        "action": "merge",
        "inputs": [
            {"path": str(part_a), "base_address": "0x100"},
            {"path": str(part_b), "base_address": "0x108"},
        ],
        "fill_byte": 0xFF,
        "output_format": "bin",
    })
    assert code == 200 and mres["base_address"] == "0x100" and mres["span_bytes"] == 10
    merged_path = Path(mres["output_path"])
    assert merged_path.read_bytes() == b"\x01\x02\x03\x04\xFF\xFF\xFF\xFF\xAA\xBB"

    # Reject differing overlap by default; allow when requested
    with pytest.raises(hi.HexImageError, match="^Overlapping"):
        hi.merge_hex_images([
            {"path": str(part_a), "base_address": 0},
            {"path": str(part_b), "base_address": 2},
        ])
    ov = hi.merge_hex_images([
        {"path": str(part_a), "base_address": 0},
        {"path": str(part_b), "base_address": 2},
    ], allow_overlap=True)
    assert ov["overlap_bytes_overwritten"] == 2
    assert Path(ov["output_path"]).read_bytes() == b"\x01\x02\xAA\xBB"

    # Merge to S-Record + slice from S-Record via API and CLI
    m_s19 = hi.merge_hex_images([
        {"path": str(part_a), "base_address": 0x100},
        {"path": str(part_b), "base_address": 0x104},
    ], output_format="s19")
    assert m_s19["output_format"] == "motorola-s19"
    code, sres = api.post_tools_hex_image({
        "action": "slice", "path": m_s19["output_path"], "start": "0x102", "length": "0x4",
    })
    assert code == 200 and Path(sres["output_path"]).read_bytes() == b"\x03\x04\xAA\xBB"

    cli_out = tmp_path / "cli_slice.bin"
    proc = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "hex-image", "slice", m_s19["output_path"],
         "--start", "0x101", "--end", "0x105", "--out", str(cli_out)],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0 and cli_out.read_bytes() == b"\x02\x03\x04\xAA"

    cli_m = tmp_path / "cli_merge.bin"
    proc2 = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "hex-image", "merge",
         f"{part_a}@0x10", f"{part_b}@0x14", "--out", str(cli_m)],
        capture_output=True, text=True, check=False,
    )
    assert proc2.returncode == 0 and cli_m.read_bytes() == b"\x01\x02\x03\x04\xAA\xBB"
