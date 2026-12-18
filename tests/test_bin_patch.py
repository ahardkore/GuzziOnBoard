"""Tests for guzzionboard.bin_patch (gob-json, IPS, IPS32)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from guzzionboard import bin_patch, resources
from guzzionboard.server import ROUTES_POST
from guzzionboard.server_tune_tools import OfflineTuneToolsMixin


def test_gob_json_roundtrip_and_reverse(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "gobhome"))
    src = bytes(range(256)) * 4
    dst = bytearray(src)
    dst[0x10:0x14] = b"\xDE\xAD\xBE\xEF"
    dst[0x200] = 0x99
    sp = tmp_path / "stock.bin"
    dp = tmp_path / "mod.bin"
    sp.write_bytes(src)
    dp.write_bytes(dst)

    created = bin_patch.create_bin_patch(str(sp), str(dp), fmt="gob-json", note="test delta")
    assert created["hunk_count"] == 2 and created["patched_bytes"] == 5 and created["reversible"] is True
    pp = created["patch_path"]
    assert bin_patch.detect_patch_format(Path(pp).read_bytes()) == "gob-json"

    insp = bin_patch.inspect_bin_patch(pp)
    assert insp["hunk_count"] == 2 and insp["has_sha256_pins"] is True

    pv = bin_patch.preview_apply_bin_patch(str(sp), pp)
    assert pv["output_sha256"] == created["target_sha256"] and pv["changed_bytes"] == 5

    # Missing confirm phrase rejected
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.apply_bin_patch(str(sp), pp, expected_source_sha256=pv["source_sha256"], expected_output_sha256=pv["output_sha256"], confirm="wrong")

    applied = bin_patch.apply_bin_patch(
        str(sp), pp,
        expected_source_sha256=pv["source_sha256"],
        expected_output_sha256=pv["output_sha256"],
        confirm=bin_patch.APPLY_CONFIRM_PHRASE,
    )
    assert Path(applied["output_path"]).read_bytes() == bytes(dst)
    assert sp.read_bytes() == src  # source untouched

    # Reverse patch back to stock
    rev_pv = bin_patch.preview_apply_bin_patch(str(dp), pp, reverse=True)
    assert rev_pv["output_sha256"] == created["source_sha256"]

    # Wrong base ROM rejected via SHA-256
    wrong = tmp_path / "wrong.bin"
    wrong.write_bytes(b"\x00" * len(src))
    with pytest.raises(bin_patch.BinPatchError, match="SHA-256"):
        bin_patch.preview_apply_bin_patch(str(wrong), pp)


def test_ips_and_ips32_including_rle_and_eof_sentinel():
    # IPS + RLE decode
    raw_ips = b"PATCH" + (0x10).to_bytes(3, "big") + b"\x00\x00" + b"\x00\x05" + b"\xAB" + b"EOF"
    parsed = bin_patch.parse_patch(raw_ips)
    assert parsed.fmt == "ips" and parsed.hunks[0].is_rle is True
    out, changed, _ = bin_patch.apply_patch_bytes(b"\x00" * 0x20, parsed)
    assert out[0x10:0x15] == b"\xAB" * 5 and changed == 5
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.apply_patch_bytes(out, parsed, reverse=True)

    # IPS 0x454F46 EOF sentinel offset safety (4.6 MB buffer)
    src = bytearray(0x454F50)
    dst = bytearray(src)
    dst[0x454F46] = 0x77
    patch_bytes = bin_patch.encode_ips(bytes(src), bytes(dst), ips32=False)
    rebuilt, _, _ = bin_patch.apply_patch_bytes(bytes(src), bin_patch.parse_patch(patch_bytes))
    assert rebuilt == bytes(dst)

    # IPS32 round-trip
    s32 = b"\x01" * 100
    d32 = bytearray(s32)
    d32[50:54] = b"\x11\x22\x33\x44"
    p32 = bin_patch.encode_ips(s32, bytes(d32), ips32=True)
    assert bin_patch.detect_patch_format(p32) == "ips32"
    r32, ch32, _ = bin_patch.apply_patch_bytes(s32, bin_patch.parse_patch(p32))
    assert r32 == bytes(d32) and ch32 == 4


def test_bin_patch_api_and_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "gobhome"))
    assert "/api/tools/bin-patch" in ROUTES_POST
    sp = tmp_path / "a.bin"
    dp = tmp_path / "b.bin"
    sp.write_bytes(b"\x00" * 32)
    dp.write_bytes(b"\x00" * 16 + b"\xFF" + b"\x00" * 15)

    api_obj = OfflineTuneToolsMixin()
    code, res = api_obj.post_tools_bin_patch({"action": "create", "path": str(sp), "other_path": str(dp), "format": "ips"})
    assert code == 200 and res["format"] == "ips"
    code, _ = api_obj.post_tools_bin_patch({"action": "inspect", "path": res["patch_path"], "extra": 1})
    assert code == 400

    proc = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "bin-patch", "inspect", res["patch_path"]],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["patched_bytes"] == 1


def test_xdf_patch_roundtrip_reverse_api_and_cli(tmp_path, monkeypatch):
    from guzzionboard import bin_patch as bp
    from guzzionboard import maps, offline_editors, resources
    from guzzionboard.server_tune_tools import OfflineTuneToolsMixin

    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "home"))
    src = bytes(range(256))
    dst = bytearray(src)
    dst[0x10:0x14] = b"\xAA\xBB\xCC\xDD"
    dst[0x80] = 0x55
    sp, dp = tmp_path / "src.bin", tmp_path / "dst.bin"
    sp.write_bytes(src)
    dp.write_bytes(bytes(dst))

    api_obj = OfflineTuneToolsMixin()
    code, created = api_obj.post_tools_bin_patch({
        "action": "create", "path": str(sp), "other_path": str(dp),
        "format": "xdf-patch", "note": "unit test",
    })
    assert code == 200 and created["format"] == "xdf-patch" and created["reversible"] is True
    pp = Path(created["patch_path"])
    assert pp.name.endswith(".patch.xdf")
    xf = maps.XdfFile.from_string(pp.read_text("utf-8"))
    assert len(xf.patches) == 1 and len(xf.patches[0].entries) == 2

    det = offline_editors.detect_offline_editor(str(pp))
    bp_match = [m for m in det["matches"] if m["id"] == "bin-patch"][0]
    assert bp_match["summary"]["format"] == "xdf-patch" and bp_match["summary"]["reversible"] is True

    parsed = bp.parse_patch(pp.read_bytes())
    fwd, n_fwd, warns = bp.apply_patch_bytes(src, parsed)
    assert fwd == bytes(dst) and n_fwd == 5 and warns
    rev, n_rev, _ = bp.apply_patch_bytes(bytes(dst), parsed, reverse=True)
    assert rev == src and n_rev == 5

    bad = bytearray(src)
    bad[0x10] ^= 0xFF
    with pytest.raises(bp.BinPatchError, match="basedata mismatch"):
        bp.apply_patch_bytes(bytes(bad), parsed)

    # CLI create + inspect
    cli_out = tmp_path / "cli.patch.xdf"
    proc = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "bin-patch", "create", str(sp), str(dp),
         "--format", "xdf-patch", "--out", str(cli_out)],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0 and cli_out.is_file()
    proc2 = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "bin-patch", "inspect", str(cli_out)],
        capture_output=True, text=True, check=False,
    )
    assert proc2.returncode == 0 and json.loads(proc2.stdout)["reversible"] is True

    # >4096-byte run splits into two <=4096-byte XDFPATCHENTRY chunks
    big_a = bytes(5000)
    big_b = b"\x00" * 10 + b"\x77" * 4500 + b"\x00" * 490
    big_xml = bp.encode_xdf_patch(big_a, big_b)
    big_parsed = bp.parse_patch(big_xml)
    assert len(big_parsed.hunks) == 2
    assert len(big_parsed.hunks[0].after) == 4096 and len(big_parsed.hunks[1].after) == 404
    out_big, n_big, _ = bp.apply_patch_bytes(big_a, big_parsed)
    assert out_big == big_b and n_big == 4500

    # Omitting basedata blocks reverse
    no_base = pp.read_text("utf-8")
    import re
    no_base = re.sub(r' basedata="[^"]*"', "", no_base)
    nb_parsed = bp.parse_patch(no_base.encode("utf-8"))
    with pytest.raises(bp.BinPatchError, match="cannot be reversed"):
        bp.apply_patch_bytes(bytes(dst), nb_parsed, reverse=True)


def test_xdf_patch_past_8k_multi_select_and_api_cli(tmp_path, monkeypatch):
    from guzzionboard import bin_patch as bp
    from guzzionboard import offline_editors, resources
    from guzzionboard.server_tune_tools import OfflineTuneToolsMixin

    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "home"))
    pad = "<!-- " + ("x" * 10000) + " -->\n"
    xml = f'''<?xml version="1.0" encoding="utf-8"?>
<XDFFORMAT version="1.60">
  <XDFHEADER><deftitle>Multi</deftitle>
    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x20" name="Flash" />
  </XDFHEADER>
  {pad}
  <XDFPATCH uniqueid="0x1"><title>Patch Alpha</title>
    <XDFPATCHENTRY name="e1" address="0x0" datasize="0x1" basedata="00" patchdata="AA" />
  </XDFPATCH>
  <XDFPATCH uniqueid="0x2"><title>Patch Beta</title>
    <XDFPATCHENTRY name="e2" address="0x1" datasize="0x1" basedata="00" patchdata="BB" />
  </XDFPATCH>
</XDFFORMAT>'''
    xp = tmp_path / "multi.xdf"
    xp.write_text(xml, "utf-8")
    assert bp.detect_patch_format(xp.read_bytes()) == "xdf-patch"

    # detect_offline_editor & inspect succeed and list both patches
    det = offline_editors.detect_offline_editor(str(xp))
    bm = [m for m in det["matches"] if m["id"] == "bin-patch"][0]
    assert bm["summary"]["patch_count"] == 2
    api = OfflineTuneToolsMixin()
    code, ins = api.post_tools_bin_patch({"action": "inspect", "patch_path": str(xp)})
    assert code == 200 and len(ins["available_patches"]) == 2

    # parse without selector refuses ambiguity
    with pytest.raises(bp.BinPatchError, match="specify patch_index or patch_name"):
        bp.parse_patch(xp.read_bytes())

    # select by name & by index
    sp = tmp_path / "src.bin"
    sp.write_bytes(bytes(0x20))
    code, pv = api.post_tools_bin_patch({
        "action": "preview-apply", "path": str(sp), "patch_path": str(xp), "patch_name": "Patch Beta",
    })
    assert code == 200 and pv["changed_bytes"] == 1
    proc = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "bin-patch", "inspect", str(xp), "--patch-index", "0"],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0 and json.loads(proc.stdout)["selected_patch"] == "Patch Alpha"


def test_bps_roundtrip_resize_copy_crc_api_and_cli(tmp_path, monkeypatch):
    import struct
    import zlib

    from guzzionboard import bin_patch as bp
    from guzzionboard import offline_editors, resources
    from guzzionboard.server_tune_tools import OfflineTuneToolsMixin

    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "home"))
    src = b"Hello world! " + bytes(range(32))
    dst_grow = b"Hello GUZZI! " + bytes(range(32)) + b"EXTRA"
    dst_shrink = b"Hi"

    for dst in (dst_grow, dst_shrink):
        patch = bp.encode_bps(src, dst, metadata="unit")
        assert bp.detect_patch_format(patch) == "bps"
        parsed = bp.parse_patch(patch)
        assert parsed.note == "unit" and parsed.source_size == len(src) and parsed.target_size == len(dst)
        out, changed, _ = bp.apply_patch_bytes(src, parsed)
        assert out == dst and changed > 0

    # Reverse refused, wrong source & corrupted patch CRC-32 rejected
    patch = bp.encode_bps(src, dst_grow)
    parsed = bp.parse_patch(patch)
    with pytest.raises(bp.BinPatchError, match="cannot be reversed"):
        bp.apply_patch_bytes(dst_grow, parsed, reverse=True)
    with pytest.raises(bp.BinPatchError, match="CRC-32 mismatch"):
        bp.apply_patch_bytes(b"X" + src[1:], parsed)
    bad_patch = bytearray(patch)
    bad_patch[5] ^= 0x01
    with pytest.raises(bp.BinPatchError, match="patch CRC-32 mismatch"):
        bp.parse_patch(bytes(bad_patch))

    # Hand-crafted SourceCopy + overlapping TargetCopy RLE decode
    s2 = b"ABCD1234"
    t2 = b"1234AAAA"
    body = bytearray(b"BPS1")
    body += bp._bps_vlq_encode(len(s2)) + bp._bps_vlq_encode(len(t2)) + bp._bps_vlq_encode(0)
    body += bp._bps_vlq_encode(((4 - 1) << 2) | 2) + bp._bps_vlq_encode(4 << 1)  # SourceCopy +4 len 4 -> "1234"
    body += bp._bps_vlq_encode(((1 - 1) << 2) | 1) + b"A"  # TargetRead "A"
    body += bp._bps_vlq_encode(((3 - 1) << 2) | 3) + bp._bps_vlq_encode(4 << 1)  # TargetCopy +4 (pos 4='A') len 3 -> "AAA"
    body += struct.pack("<II", zlib.crc32(s2) & 0xFFFFFFFF, zlib.crc32(t2) & 0xFFFFFFFF)
    body += struct.pack("<I", zlib.crc32(body) & 0xFFFFFFFF)
    out2, _, _ = bp.apply_patch_bytes(s2, bp.parse_patch(bytes(body)))
    assert out2 == t2

    # API + detect + CLI
    sp, dp = tmp_path / "s.bin", tmp_path / "d.bin"
    sp.write_bytes(src)
    dp.write_bytes(dst_grow)
    api = OfflineTuneToolsMixin()
    code, cr = api.post_tools_bin_patch({"action": "create", "path": str(sp), "other_path": str(dp), "format": "bps"})
    assert code == 200 and cr["format"] == "bps" and cr["reversible"] is False
    code, ins = api.post_tools_bin_patch({"action": "inspect", "patch_path": cr["patch_path"]})
    assert code == 200 and ins["has_crc32_pins"] is True and len(ins["source_crc32"]) == 8
    det = offline_editors.detect_offline_editor(cr["patch_path"])
    assert any(m["id"] == "bin-patch" and m["summary"]["format"] == "bps" for m in det["matches"])
    cli_out = tmp_path / "cli.bps"
    proc = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "bin-patch", "create", str(sp), str(dp), "--format", "bps", "--out", str(cli_out)],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0 and cli_out.is_file()
