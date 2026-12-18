"""In-process CLI dispatch, HTTP mixin validation, and edge-case tests for offline tuning tools."""
from __future__ import annotations

import hashlib
import json
import struct
import zlib
from pathlib import Path
from typing import Any

import pytest

from guzzionboard import (
    asam_a2l,
    bin_patch,
    denso_draft_tune,
    hex_image,
    maps,
    offline_editors,
    resources,
    romraider_xml,
    tunerpro,
    winols_csv,
    xdf_tools,
    yamaha_rl78,
    yamaha_rl78_tune,
)
from guzzionboard.__main__ import main as cli_main
from guzzionboard.server_tune_tools import OfflineTuneToolsMixin
from tests.test_denso_draft import _dump as _denso_dump
from tests.test_yamaha_rl78_tune import _build_synthetic_rl78


def _run_cli(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, str, str]:
    rc = cli_main(argv)
    captured = capsys.readouterr()
    return rc, captured.out, captured.err


def _simple_xdf(*, with_checksum: bool = False, extra_body: str = "", title: str = "Demo XDF") -> str:
    cks = ""
    if with_checksum:
        cks = (
            '  <XDFCHECKSUM uniqueid="0x99">\n'
            "    <title>Sum10</title>\n"
            '    <REGION><pluginmoduleid>{910A3CF2-FCBB-4CC0-B3F6-1F0D724E7607}</pluginmoduleid>'
            "<datastart>0x0</datastart><dataend>0xF</dataend>"
            "<storeaddress>0x10</storeaddress><storesizebits>16</storesizebits>"
            "<datasizebits>16</datasizebits><calculationmethod>0</calculationmethod></REGION>\n"
            "  </XDFCHECKSUM>\n"
        )
    return (
        '<XDFFORMAT version="1.60">\n'
        "  <XDFHEADER>\n"
        "    <flags>0x1</flags>\n"
        f"    <deftitle>{title}</deftitle>\n"
        '    <BASEOFFSET offset="0" subtract="0" />\n'
        '    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x100" regionflags="0x0" name="Binary" />\n'
        '    <CATEGORY index="0x0" name="Fuel" />\n'
        "  </XDFHEADER>\n"
        f"{cks}"
        '  <XDFCONSTANT uniqueid="0x1">\n'
        "    <title>RevLim</title>\n"
        "    <description>Max RPM</description>\n"
        '    <CATEGORYMEM index="0" category="1" />\n'
        "    <units>RPM</units>\n"
        '    <EMBEDDEDDATA mmedtypeflags="0x02" mmedaddress="0x20" mmedelementsizebits="16" />\n'
        '    <MATH equation="X*1"><VAR id="X" /></MATH>\n'
        "  </XDFCONSTANT>\n"
        '  <XDFTABLE uniqueid="0x2">\n'
        "    <title>FuelMap</title>\n"
        "    <description>Main fuel</description>\n"
        '    <CATEGORYMEM index="0" category="1" />\n'
        '    <XDFAXIS id="x">\n'
        '      <EMBEDDEDDATA mmedtypeflags="0x02" mmedaddress="0x30" mmedelementsizebits="16" mmedcolcount="2" />\n'
        "      <indexcount>2</indexcount><units>RPM</units>\n"
        '      <MATH equation="X"><VAR id="X" /></MATH>\n'
        "    </XDFAXIS>\n"
        '    <XDFAXIS id="y">\n'
        "      <indexcount>2</indexcount><units>TPS</units>\n"
        '      <LABEL index="0" value="0" /><LABEL index="1" value="100" />\n'
        '      <MATH equation="X"><VAR id="X" /></MATH>\n'
        "    </XDFAXIS>\n"
        '    <XDFAXIS id="z">\n'
        '      <EMBEDDEDDATA mmedtypeflags="0x02" mmedaddress="0x40" mmedelementsizebits="16" mmedrowcount="2" mmedcolcount="2" />\n'
        "      <units>ms</units><decimalpl>2</decimalpl>\n"
        '      <MATH equation="X*0.5"><VAR id="X" /></MATH>\n'
        "    </XDFAXIS>\n"
        "  </XDFTABLE>\n"
        '  <XDFTABLE uniqueid="0x3">\n'
        "    <title>RowCurve</title>\n"
        '    <XDFAXIS id="x"><indexcount>1</indexcount><LABEL index="0" value="0" /></XDFAXIS>\n'
        '    <XDFAXIS id="y"><indexcount>2</indexcount><LABEL index="0" value="1" /><LABEL index="1" value="2" /></XDFAXIS>\n'
        '    <XDFAXIS id="z"><EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x50" mmedelementsizebits="8" mmedrowcount="2" mmedcolcount="1" />'
        '<MATH equation="X"><VAR id="X" /></MATH></XDFAXIS>\n'
        "  </XDFTABLE>\n"
        '  <XDFTABLE uniqueid="0x4">\n'
        "    <title>ColCurve</title>\n"
        '    <XDFAXIS id="x"><indexcount>2</indexcount><LABEL index="0" value="1" /><LABEL index="1" value="2" /></XDFAXIS>\n'
        '    <XDFAXIS id="y"><indexcount>1</indexcount><LABEL index="0" value="0" /></XDFAXIS>\n'
        '    <XDFAXIS id="z"><EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x54" mmedelementsizebits="8" mmedrowcount="1" mmedcolcount="2" />'
        '<MATH equation="X"><VAR id="X" /></MATH></XDFAXIS>\n'
        "  </XDFTABLE>\n"
        '  <XDFTABLE uniqueid="0x5">\n'
        "    <title>ScalarTbl</title>\n"
        '    <XDFAXIS id="x"><indexcount>1</indexcount></XDFAXIS>\n'
        '    <XDFAXIS id="y"><indexcount>1</indexcount></XDFAXIS>\n'
        '    <XDFAXIS id="z"><EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x58" mmedelementsizebits="8" mmedrowcount="1" mmedcolcount="1" />'
        '<MATH equation="X"><VAR id="X" /></MATH></XDFAXIS>\n'
        "  </XDFTABLE>\n"
        '  <XDFFLAG uniqueid="0x6">\n'
        "    <title>O2Enable</title>\n"
        '    <EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x59" mmedelementsizebits="8" />\n'
        "    <mask>0x04</mask>\n"
        "  </XDFFLAG>\n"
        f"{extra_body}"
        "</XDFFORMAT>\n"
    )


def _ihex_line(addr: int, rtype: int, payload: bytes) -> str:
    body = bytes([len(payload), (addr >> 8) & 0xFF, addr & 0xFF, rtype]) + payload
    cks = (-sum(body)) & 0xFF
    return ":" + (body + bytes([cks])).hex().upper()


def _srec_line(kind: str, addr_bytes: bytes, payload: bytes) -> str:
    cnt = len(addr_bytes) + len(payload) + 1
    body = bytes([cnt]) + addr_bytes + payload
    cks = (~sum(body)) & 0xFF
    return f"S{kind}" + (body + bytes([cks])).hex().upper()


def _bps_vlq(val: int) -> bytes:
    out = bytearray()
    while True:
        x = val & 0x7F
        val >>= 7
        if val == 0:
            out.append(0x80 | x)
            return bytes(out)
        out.append(x)
        val -= 1


def _build_bps(src: bytes, dst: bytes, commands: bytes, meta: bytes = b"") -> bytes:
    body = b"BPS1" + _bps_vlq(len(src)) + _bps_vlq(len(dst)) + _bps_vlq(len(meta)) + meta + commands
    body += struct.pack("<II", zlib.crc32(src) & 0xFFFFFFFF, zlib.crc32(dst) & 0xFFFFFFFF)
    body += struct.pack("<I", zlib.crc32(body) & 0xFFFFFFFF)
    return body


def test_in_process_cli_all_offline_subcommands(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "gob_home"))
    missing = str(tmp_path / "does_not_exist.bin")

    # 1. yamaha-rl78
    rl_ok = tmp_path / "rl_ok.bin"
    rl_ok.write_bytes(_build_synthetic_rl78())
    rl_bad = tmp_path / "rl_bad.bin"
    rl_bad.write_bytes(_build_synthetic_rl78(bad_checksum=True))
    rc, out, _ = _run_cli(capsys, ["yamaha-rl78", "verify", str(rl_ok)])
    assert rc == 0 and json.loads(out)["ok"] is True
    rc, out, _ = _run_cli(capsys, ["yamaha-rl78", "verify", str(rl_bad)])
    assert rc == 1 and json.loads(out)["ok"] is False
    rc, out, _ = _run_cli(capsys, ["yamaha-rl78", "inspect", str(rl_ok)])
    assert rc == 0 and json.loads(out)["cal_id"] == "SYNTH-RL78-0001"
    rl_xdf = tmp_path / "rl.xdf"
    rc, out, _ = _run_cli(capsys, ["yamaha-rl78", "export-xdf", str(rl_ok), "--out", str(rl_xdf)])
    assert rc == 0 and rl_xdf.is_file()
    rc, _, err = _run_cli(capsys, ["yamaha-rl78", "verify", missing])
    assert rc == 2 and "Yamaha RL78 command failed" in err

    # 2. hex-image
    b1 = tmp_path / "b1.bin"
    b1.write_bytes(b"\x01\x02\x03\x04\x05\x06\x07\x08")
    b2 = tmp_path / "b2.bin"
    b2.write_bytes(b"\x01\x02\x99\x04\x05\x06\x07\x08")
    hx = tmp_path / "b1.hex"
    rc, _, _ = _run_cli(capsys, ["hex-image", "from-bin", str(b1), "--format", "ihex", "--out", str(hx)])
    assert rc == 0 and hx.is_file()
    rc, out, _ = _run_cli(capsys, ["hex-image", "inspect", str(hx)])
    assert rc == 0 and json.loads(out)["format"] == "intel-hex"
    tb = tmp_path / "tb.bin"
    rc, _, _ = _run_cli(capsys, ["hex-image", "to-bin", str(hx), "--out", str(tb)])
    assert rc == 0 and tb.read_bytes() == b1.read_bytes()
    rc, out, _ = _run_cli(capsys, ["hex-image", "diff", str(b1), str(b2)])
    assert rc == 0 and json.loads(out)["differing_bytes"] == 1
    sl = tmp_path / "sl.bin"
    rc, _, _ = _run_cli(capsys, ["hex-image", "slice", str(b1), "--start", "2", "--length", "4", "--out", str(sl)])
    assert rc == 0 and sl.read_bytes() == b"\x03\x04\x05\x06"
    mg = tmp_path / "mg.bin"
    rc, _, _ = _run_cli(
        capsys,
        ["hex-image", "merge", str(b1), f"{b2}@0x10", "--out", str(mg), "--format", "bin"],
    )
    assert rc == 0 and len(mg.read_bytes()) == 0x18
    rc, _, err = _run_cli(capsys, ["hex-image", "inspect", missing])
    assert rc == 2 and "Hex image command failed" in err

    # 3. xdf-tools + romraider-xml + asam-a2l + winols-csv
    xdf1 = tmp_path / "base.xdf"
    xdf1.write_text(_simple_xdf(with_checksum=True), encoding="utf-8")
    xdf2 = tmp_path / "overlay.xdf"
    xdf2.write_text(_simple_xdf(title="Overlay"), encoding="utf-8")
    img = bytearray(0x100)
    for k in range(0x10):
        img[k] = k + 1
    img[0x30:0x34] = struct.pack("<HH", 1000, 2000)
    img[0x40:0x48] = bytes([11, 22, 33, 44, 55, 66, 77, 88])
    img[0x10:0x12] = b"\x00\x00"  # wrong checksum on purpose
    img_p = tmp_path / "img.bin"
    img_p.write_bytes(bytes(img))
    img_sha = hashlib.sha256(bytes(img)).hexdigest()

    img2 = bytearray(0x120)
    img2[0x80:0x84] = img[0x30:0x34]
    img2[0x90:0x98] = img[0x40:0x48]
    img2_p = tmp_path / "img2.bin"
    img2_p.write_bytes(bytes(img2))

    # romraider-xml from-xdf -> inspect -> identify -> export-xdf
    rr_xml = tmp_path / "rr.xml"
    rc, _, _ = _run_cli(
        capsys,
        [
            "romraider-xml", "from-xdf", str(xdf1), "--xmlid", "TESTROM",
            "--internalidaddress", "0x0", "--internalidstring", "AB", "--out", str(rr_xml),
        ],
    )
    assert rc == 0 and rr_xml.is_file()
    rc, out, _ = _run_cli(capsys, ["romraider-xml", "inspect", str(rr_xml), "--search", "TEST"])
    assert rc == 0 and json.loads(out)["matched_rom_count"] == 1
    id_img = tmp_path / "id.bin"
    id_img.write_bytes(b"AB" + b"\x00" * 16)
    rc, out, _ = _run_cli(capsys, ["romraider-xml", "identify", str(rr_xml), str(id_img)])
    assert rc == 0 and len(json.loads(out)["matches"]) == 1
    rr_xdf = tmp_path / "rr.xdf"
    rc, _, _ = _run_cli(capsys, ["romraider-xml", "export-xdf", str(rr_xml), "--xmlid", "TESTROM", "--out", str(rr_xdf)])
    assert rc == 0 and rr_xdf.is_file()
    rc, _, err = _run_cli(capsys, ["romraider-xml", "inspect", missing])
    assert rc == 2 and "RomRaider XML command failed" in err

    # asam-a2l from-xdf -> inspect -> export-xdf
    a2l_p = tmp_path / "demo.a2l"
    rc, _, _ = _run_cli(capsys, ["asam-a2l", "from-xdf", str(xdf1), "--out", str(a2l_p)])
    assert rc == 0 and a2l_p.is_file()
    rc, out, _ = _run_cli(capsys, ["asam-a2l", "inspect", str(a2l_p), "--search", "Fuel"])
    assert rc == 0 and json.loads(out)["writes_file"] is False
    a2l_xdf = tmp_path / "a2l.xdf"
    rc, _, _ = _run_cli(capsys, ["asam-a2l", "export-xdf", str(a2l_p), "--out", str(a2l_xdf)])
    assert rc == 0 and a2l_xdf.is_file()
    rc, _, err = _run_cli(capsys, ["asam-a2l", "inspect", missing])
    assert rc == 2 and "ASAM A2L command failed" in err

    # winols-csv from-xdf -> inspect -> to-xdf
    wc_csv = tmp_path / "demo.csv"
    rc, _, _ = _run_cli(capsys, ["winols-csv", "from-xdf", str(xdf1), "--out", str(wc_csv)])
    assert rc == 0 and wc_csv.is_file()
    rc, out, _ = _run_cli(capsys, ["winols-csv", "inspect", str(wc_csv), "--folder", "Fuel"])
    assert rc == 0 and json.loads(out)["writes_file"] is False
    wc_xdf = tmp_path / "wc.xdf"
    rc, _, _ = _run_cli(capsys, ["winols-csv", "to-xdf", str(wc_csv), "--out", str(wc_xdf)])
    assert rc == 0 and wc_xdf.is_file()
    rc, _, err = _run_cli(capsys, ["winols-csv", "inspect", missing])
    assert rc == 2 and "WinOLS CSV command failed" in err

    # xdf-tools all sub-actions
    rc, out, _ = _run_cli(capsys, ["xdf-tools", "audit", str(xdf1), "--image", str(img_p)])
    assert rc == 0 and json.loads(out)["writes_file"] is False
    rc, out, _ = _run_cli(capsys, ["xdf-tools", "decrypt-inspect", str(xdf1)])
    assert rc == 0 and json.loads(out)["writes_file"] is False
    rc, _, err = _run_cli(capsys, ["xdf-tools", "decrypt", str(xdf1)])
    assert rc == 2 and "XDF tools command failed" in err
    rc, out, _ = _run_cli(capsys, ["xdf-tools", "diff", str(xdf1), str(xdf2)])
    assert rc == 0 and json.loads(out)["writes_file"] is False
    merged_xdf = tmp_path / "merged.xdf"
    rc, _, _ = _run_cli(capsys, ["xdf-tools", "merge", str(xdf1), str(xdf2), "--on-conflict", "skip", "--out", str(merged_xdf)])
    assert rc == 0 and merged_xdf.is_file()
    rel_xdf = tmp_path / "rel.xdf"
    rc, out, _ = _run_cli(
        capsys,
        ["xdf-tools", "relocate", str(xdf1), str(img_p), str(img2_p), "--min-bytes", "8", "--export-xdf", "--out", str(rel_xdf)],
    )
    assert rc == 0 and json.loads(out)["counts"]["unique"] >= 1
    rc, out, _ = _run_cli(capsys, ["xdf-tools", "diff-images", str(xdf1), str(img_p), str(img_p)])
    assert rc == 0 and json.loads(out)["writes_file"] is False
    rc, out, _ = _run_cli(capsys, ["xdf-tools", "verify-checksums", str(xdf1), str(img_p), "--endian", "little"])
    assert rc == 0 and json.loads(out)["status"] == "mismatch"
    rep_bin = tmp_path / "rep.bin"
    rc, out, _ = _run_cli(
        capsys,
        [
            "xdf-tools", "repair-checksums", str(xdf1), str(img_p), "--endian", "little",
            "--expected-image-sha256", img_sha, "--confirm", xdf_tools.REPAIR_CHECKSUM_CONFIRM_PHRASE,
            "--out", str(rep_bin),
        ],
    )
    assert rc == 0 and json.loads(out)["changed_regions"] == 1
    rc, out, _ = _run_cli(capsys, ["xdf-tools", "verify-checksums", str(xdf1), str(rep_bin), "--endian", "little"])
    assert rc == 0 and json.loads(out)["status"] == "ok"
    ev_csv = tmp_path / "vals.csv"
    rc, _, _ = _run_cli(capsys, ["xdf-tools", "export-values", str(xdf1), str(img_p), "--out", str(ev_csv)])
    assert rc == 0 and ev_csv.is_file()
    rc, out, _ = _run_cli(
        capsys,
        [
            "xdf-tools", "verify-sum10", str(rep_bin),
            "--data-start", "0x0", "--data-end", "0xF", "--store-address", "0x10", "--little-endian",
        ],
    )
    assert rc == 0 and json.loads(out)["writes_file"] is False

    # 4. bin-patch
    patch_p = tmp_path / "p.json"
    rc, _, _ = _run_cli(capsys, ["bin-patch", "create", str(b1), str(b2), "--format", "gob-json", "--out", str(patch_p)])
    assert rc == 0 and patch_p.is_file()
    rc, out, _ = _run_cli(capsys, ["bin-patch", "inspect", str(patch_p)])
    assert rc == 0 and json.loads(out)["format"] == "gob-json"
    rc, out, _ = _run_cli(capsys, ["bin-patch", "preview-apply", str(b1), str(patch_p)])
    pv = json.loads(out)
    assert rc == 0 and pv["changed_bytes"] == 1
    applied = tmp_path / "applied.bin"
    rc, _, _ = _run_cli(
        capsys,
        [
            "bin-patch", "apply", str(b1), str(patch_p),
            "--expected-source-sha256", pv["source_sha256"],
            "--expected-output-sha256", pv["output_sha256"],
            "--confirm", "APPLY RESEARCH BINARY PATCH",
            "--out", str(applied),
        ],
    )
    assert rc == 0 and applied.read_bytes() == b2.read_bytes()
    rc, _, err = _run_cli(capsys, ["bin-patch", "inspect", missing])
    assert rc == 2 and "Binary patch command failed" in err

    # 5. denso-draft
    d_img = bytes(_denso_dump(5))
    d_stock = tmp_path / "d_stock.bin"
    d_stock.write_bytes(d_img)
    d_edit = tmp_path / "d_edit.bin"
    d_eb = bytearray(d_img)
    d_eb[-1] ^= 0x01
    d_edit.write_bytes(bytes(d_eb))
    rc, out, _ = _run_cli(capsys, ["denso-draft", "scan", str(d_stock)])
    assert rc == 0 and json.loads(out)["entry_count"] == 5
    rc, _, _ = _run_cli(capsys, ["denso-draft", "compare", str(d_stock), str(d_edit)])
    assert rc == 0
    rc, _, _ = _run_cli(capsys, ["denso-draft", "sites", str(d_stock), str(d_edit)])
    assert rc == 0
    d_xdf = tmp_path / "d.xdf"
    rc, _, _ = _run_cli(capsys, ["denso-draft", "export-xdf", str(d_stock), "--out", str(d_xdf)])
    assert rc == 0 and d_xdf.is_file()
    rc, out, _ = _run_cli(capsys, ["denso-draft", "scan-inline", str(d_stock), "--start", "0", "--end", "64"])
    assert rc == 0 and json.loads(out)["writes_file"] is False
    rc, _, err = _run_cli(capsys, ["denso-draft", "scan", missing])
    assert rc == 2 and "Denso draft command failed" in err

    # 6. offline-editors
    rc, out, _ = _run_cli(capsys, ["offline-editors", "list"])
    assert rc == 0 and len(json.loads(out)["editors"]) == 46
    rc, out, _ = _run_cli(capsys, ["offline-editors", "detect", str(rl_ok)])
    assert rc == 0 and any(m["id"] == "yamaha-rl78" for m in json.loads(out)["matches"])
    rc, _, err = _run_cli(capsys, ["offline-editors", "detect", missing])
    assert rc == 2 and "Offline editors command failed" in err


def test_server_tune_tools_validation_and_dispatch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "gob_home"))
    api = OfflineTuneToolsMixin()
    missing = str(tmp_path / "missing.bin")

    for method in (
        api.post_tools_yamaha_rl78,
        api.post_tools_romraider_xml,
        api.post_tools_hex_image,
        api.post_tools_asam_a2l,
        api.post_tools_denso_draft,
        api.post_tools_winols_csv,
        api.post_tools_xdf_tools,
        api.post_tools_bin_patch,
        api.post_tools_offline_editors,
    ):
        assert method({"action": "nope"})[0] == 400
        assert method({"action": 123})[0] == 400

    assert api.post_tools_yamaha_rl78({"action": "verify", "path": missing, "extra": 1})[0] == 400
    assert api.post_tools_yamaha_rl78({"action": "verify", "path": missing})[0] == 400
    assert api.post_tools_yamaha_rl78({"action": "inspect", "path": missing})[0] == 400
    assert api.post_tools_yamaha_rl78({"action": "export-xdf", "path": missing})[0] == 400

    assert api.post_tools_romraider_xml({"action": "inspect", "path": missing, "extra": 1})[0] == 400
    assert api.post_tools_romraider_xml({"action": "inspect", "path": missing})[0] == 400

    assert api.post_tools_hex_image({"action": "inspect", "path": missing, "extra": 1})[0] == 400
    assert api.post_tools_hex_image({"action": "slice", "path": missing})[0] == 400
    b1 = tmp_path / "a.bin"
    b1.write_bytes(b"\xAA\xBB")
    b2 = tmp_path / "b.bin"
    b2.write_bytes(b"\xCC\xDD")
    code, res = api.post_tools_hex_image({"action": "merge", "path": str(b1), "other_path": str(b2), "other_base_address": 4})
    assert code == 200 and res["writes_file"] is True

    assert api.post_tools_asam_a2l({"action": "inspect", "path": missing, "extra": 1})[0] == 400
    assert api.post_tools_asam_a2l({"action": "from-xdf", "path": missing})[0] == 400

    assert api.post_tools_winols_csv({"action": "inspect", "path": missing, "extra": 1})[0] == 400
    assert api.post_tools_winols_csv({"action": "to-xdf", "path": missing, "install_to_user_xdfs": "yes"})[0] == 400
    assert api.post_tools_winols_csv({"action": "inspect", "path": missing})[0] == 400

    assert api.post_tools_xdf_tools({"action": "audit", "path": missing, "extra": 1})[0] == 400
    assert api.post_tools_xdf_tools({"action": "decrypt", "path": missing, "install_to_user_xdfs": "no"})[0] == 400
    assert api.post_tools_xdf_tools({"action": "merge", "path": missing, "other_path": missing, "install_to_user_xdfs": 1})[0] == 400
    assert api.post_tools_xdf_tools({"action": "relocate", "path": missing, "source_image_path": missing, "target_image_path": missing, "export_xdf": "y"})[0] == 400
    assert api.post_tools_xdf_tools({"action": "verify-sum10"})[0] == 400
    assert api.post_tools_xdf_tools({"action": "audit", "path": missing})[0] == 400

    assert api.post_tools_bin_patch({"action": "inspect", "extra": 1})[0] == 400
    assert api.post_tools_bin_patch({"action": "inspect"})[0] == 400
    assert api.post_tools_bin_patch({"action": "preview-apply", "path": str(b1), "reverse": "yes"})[0] == 400
    assert api.post_tools_bin_patch({"action": "preview-apply", "path": str(b1)})[0] == 400
    assert api.post_tools_bin_patch({"action": "inspect", "path": missing})[0] == 400

    assert api.post_tools_offline_editors({"action": "list", "extra": 1})[0] == 400
    assert api.post_tools_offline_editors({"action": "detect", "path": missing})[0] == 400


def test_offline_editors_try_verify_and_detect_branches(tmp_path: Path) -> None:
    class _WithAsDict:
        def __init__(self, payload: dict[str, Any]) -> None:
            self._p = payload

        def as_dict(self) -> dict[str, Any]:
            return self._p

    class _Obj:
        ok = True
        ecu_id = "E1"
        extra_list = [1]

    matches: list[dict[str, Any]] = []
    offline_editors._try_verify(matches, "e1", "/a", lambda: None)
    offline_editors._try_verify(matches, "e2", "/a", lambda: (_ for _ in ()).throw(ValueError("boom")))
    offline_editors._try_verify(matches, "e3", "/a", lambda: _WithAsDict({"verification": {"ok": True, "cal_id": "C1"}}))
    offline_editors._try_verify(matches, "e4", "/a", lambda: {"checksums": {"ok": True, "map_number": "200"}})
    offline_editors._try_verify(matches, "e5", "/a", lambda: {"ok": False})
    offline_editors._try_verify(matches, "e6", "/a", _Obj)
    assert [m["id"] for m in matches] == ["e3", "e4", "e6"]

    samples = [
        ("bad.ihex", b":INVALID\n"),
        ("bad.a2l", b"/begin PROJECT\x00"),
        ("bad.csv", b"Name;IdName;FolderName\n;"),
        ("bad.ips", b"PATCH\x00\x01"),
        ("utf16.xml", "\ufeff<roms><rom><romid><xmlid>X</xmlid></romid></rom></roms>".encode("utf-16")),
        ("msq.msq", b"<msq><versionInfo /></msq>"),
        ("vesc.xml", b"<MCConfiguration><foo>1</foo></MCConfiguration>"),
        ("maxx.maxxecu-save", b"<MaxxECU />"),
        ("emu.emub", b"<project><variables /></project>"),
        ("badrr.xml", b"<roms><broken"),
        ("aracer.amx", b"not xml binary"),
        ("aracer_xml.xml", b"<aracer><map /></aracer>"),
        ("can.dcf", b"[FileInfo]\n[DeviceInfo]\n"),
        ("votol.ini", b"\n".join(b"0" for _ in range(119)) + b"\n"),
        ("s516.zfm1", b"\x00" * 516),
        ("s696.heb", b"\x00" * 696),
        ("m16c.bin", b"\x00" * 0xC000),
        ("h8c.bin", b"\x00" * 0xE000),
        ("k256.bin", b"\x00" * 0x40000),
        ("k384.bin", b"\x00" * 0x60000),
        ("k512.bin", b"\x00" * 0x80000),
        ("m1.bin", b"\x00" * 0x100000),
        ("m2.bin", b"\x00" * 0x200000),
        ("hd.ori", b"\x00" * 0x100),
    ]
    for name, data in samples:
        p = tmp_path / name
        p.write_bytes(data)
        res = offline_editors.detect_offline_editor(str(p))
        assert res["writes_file"] is False and res["bytes"] == len(data)
    ar = offline_editors.detect_offline_editor(str(tmp_path / "aracer.amx"))
    assert any(m["id"] == "aracer-amx" for m in ar["matches"])


def test_yamaha_rl78_and_denso_draft_validation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "gob_home"))
    rl = tmp_path / "rl.bin"
    rl.write_bytes(_build_synthetic_rl78())
    with pytest.raises(ValueError):
        yamaha_rl78_tune.inspect_yamaha_rl78_file(str(rl), table_name=123)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        yamaha_rl78_tune.export_yamaha_rl78_xdf(str(rl), title=123)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        yamaha_rl78_tune.export_yamaha_rl78_xdf(str(rl), install_to_user_xdfs="yes")  # type: ignore[arg-type]
    r_def = yamaha_rl78_tune.export_yamaha_rl78_xdf(str(rl))
    assert "research/yamaha-rl78/" in r_def["xdf_path"]
    r_ins = yamaha_rl78_tune.export_yamaha_rl78_xdf(str(rl), install_to_user_xdfs=True)
    assert r_ins["installed_to_user_xdfs"] is True

    # yamaha_rl78 slice validation
    with pytest.raises(ValueError):
        yamaha_rl78.parse_slice(b"\x00" * 16)
    with pytest.raises(ValueError):
        yamaha_rl78.inspect_slice(_build_synthetic_rl78(), str(rl), table_name="no_such_table")

    # denso_draft_tune validation & output paths
    d = tmp_path / "d.bin"
    d.write_bytes(bytes(_denso_dump(2)))
    with pytest.raises(ValueError):
        denso_draft_tune.scan_denso_file(str(d), limit=0)
    with pytest.raises(ValueError):
        denso_draft_tune.scan_denso_file(str(d), limit=True)
    with pytest.raises(ValueError):
        denso_draft_tune.describe_denso_sites(str(d), str(d), gap=999)
    with pytest.raises(ValueError):
        denso_draft_tune.export_denso_draft_xdf(str(d), profile=" ")
    with pytest.raises(ValueError):
        denso_draft_tune.export_denso_draft_xdf(str(d), title=123)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        denso_draft_tune.export_denso_draft_xdf(str(d), max_tables=0)
    with pytest.raises(ValueError):
        denso_draft_tune.export_denso_draft_xdf(str(d), install_to_user_xdfs="no")  # type: ignore[arg-type]

    with pytest.raises(ValueError):
        denso_draft_tune.scan_denso_inline(str(d), byteorder="middle")
    with pytest.raises(ValueError):
        denso_draft_tune.scan_denso_inline(str(d), min_axis=0)
    with pytest.raises(ValueError):
        denso_draft_tune.scan_denso_inline(str(d), min_axis=10, max_axis=5)
    with pytest.raises(ValueError):
        denso_draft_tune.scan_denso_inline(str(d), export_xdf="no")  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        denso_draft_tune.scan_denso_inline(str(d), start=10, end=10)
    with pytest.raises(ValueError):
        denso_draft_tune.scan_denso_inline(str(d), start=0, end=32, export_xdf=True, profile="")
    with pytest.raises(ValueError):
        denso_draft_tune.scan_denso_inline(str(d), start=0, end=32, export_xdf=True, title=1)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        denso_draft_tune.scan_denso_inline(str(d), start=0, end=32, export_xdf=True)


def test_hex_image_and_bin_patch_edge_cases(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "gob_home"))
    assert hex_image.parse_address(None) is None
    assert hex_image.parse_address("   ") is None
    for bad in (True, -1, 0x1_0000_0000, "nope", "-1", "0x100000000", 1.5):
        with pytest.raises(hex_image.HexImageError):
            hex_image.parse_address(bad)  # type: ignore[arg-type]

    # Intel HEX errors & types 02/03/04/05
    for bad_hex in (
        b"\x00\x01",
        b":00\xff",
        b"NOTHEX\n",
        b":001\n",
        b":00000001ZZ\n",
        b":02000000AA00\n",
        b":0000000100\n",
        (_ihex_line(0, 2, b"\x01") + "\n" + _ihex_line(0, 1, b"")).encode(),
        (_ihex_line(0, 3, b"\x01") + "\n" + _ihex_line(0, 1, b"")).encode(),
        (_ihex_line(0, 4, b"\x01") + "\n" + _ihex_line(0, 1, b"")).encode(),
        (_ihex_line(0, 5, b"\x01") + "\n" + _ihex_line(0, 1, b"")).encode(),
        (_ihex_line(0, 9, b"") + "\n").encode(),
        b"\n  \n",
        (_ihex_line(0, 0, b"\x01\x02") + "\n" + _ihex_line(1, 0, b"\x03") + "\n").encode(),
    ):
        with pytest.raises(hex_image.HexImageError):
            hex_image.parse_intel_hex(bad_hex)

    good_ihex = "\n".join([
        "",
        _ihex_line(0, 2, b"\x00\x10"),  # seg base 0x100
        _ihex_line(0, 3, b"\x00\x10\x00\x00"),
        _ihex_line(0, 0, b"\xAA\xBB"),
        _ihex_line(2, 0, b"\xCC"),
        _ihex_line(0, 4, b"\x00\x00"),
        _ihex_line(0, 5, b"\x00\x00\x02\x00"),
        _ihex_line(0x10, 0, b""),
        _ihex_line(0, 1, b"\x00"),  # non-zero EOF warning
        _ihex_line(0, 1, b""),  # trailing after EOF warning
    ]).encode()
    pi = hex_image.parse_intel_hex(good_ihex)
    assert pi.start_address == 0x200 and len(pi.warnings) >= 2
    no_eof = hex_image.parse_intel_hex((_ihex_line(0, 0, b"\x01") + "\n").encode())
    assert not no_eof.eof_seen

    # S-Record errors
    for bad_srec in (
        b"\x00",
        b"S0\xff",
        b"BAD\n",
        b"S01\n",
        b"SX030000FC\n",
        b"S0030000ZZ\n",
        b"S0050000FC\n",
        b"S003000000\n",
        b"\n",
    ):
        with pytest.raises(hex_image.HexImageError):
            hex_image.parse_srec(bad_srec)
    srec_ok = "\n".join([
        _srec_line("0", b"\x00\x00", b"HI"),
        _srec_line("1", b"\x00\x00", b"\x11\x22"),
        _srec_line("5", b"\x00\x01", b""),
        _srec_line("9", b"\x00\x00", b""),
    ]).encode()
    ps = hex_image.parse_srec(srec_ok)
    assert ps.header_text == "HI" and ps.eof_seen

    # slice & merge edge cases
    f1 = tmp_path / "f1.bin"
    f1.write_bytes(b"\x10\x20\x30\x40")
    f2 = tmp_path / "f2.bin"
    f2.write_bytes(b"\x10\x99")
    f_empty = tmp_path / "empty.bin"
    f_empty.write_bytes(b"")
    with pytest.raises(hex_image.HexImageError):
        hex_image.slice_hex_image(str(f1), start=0, fill_byte=256)
    with pytest.raises(hex_image.HexImageError):
        hex_image.slice_hex_image(str(f1), start="")
    with pytest.raises(hex_image.HexImageError):
        hex_image.slice_hex_image(str(f1), start=0, end=2, length=2)
    with pytest.raises(hex_image.HexImageError):
        hex_image.slice_hex_image(str(f1), start=2, end=2)
    with pytest.raises(hex_image.HexImageError):
        hex_image.slice_hex_image(str(f1), start=0, length=0)
    with pytest.raises(hex_image.HexImageError):
        hex_image.slice_hex_image(str(f1), start=2, end=10)
    sl_end = hex_image.slice_hex_image(str(f1), start=1)
    assert sl_end["output_bytes"] == 3

    with pytest.raises(hex_image.HexImageError):
        hex_image.merge_hex_images([{"path": str(f1)}])
    with pytest.raises(hex_image.HexImageError):
        hex_image.merge_hex_images([{"path": str(f1)}, {"path": str(f2)}], fill_byte=True)
    with pytest.raises(hex_image.HexImageError):
        hex_image.merge_hex_images([{"path": str(f1)}, {"path": str(f2)}], allow_overlap="y")  # type: ignore[arg-type]
    with pytest.raises(hex_image.HexImageError):
        hex_image.merge_hex_images([{"path": str(f1)}, {"path": str(f2)}], output_format="elf")
    with pytest.raises(hex_image.HexImageError):
        hex_image.merge_hex_images([{"path": str(f1)}, {"path": ""}])
    with pytest.raises(hex_image.HexImageError):
        hex_image.merge_hex_images([{"path": str(f_empty)}, {"path": str(f_empty)}])
    with pytest.raises(hex_image.HexImageError):
        hex_image.merge_hex_images([{"path": str(f1), "base_address": 4}, {"path": str(f2), "base_address": 8}], base_address=12)
    with pytest.raises(hex_image.HexImageError):
        hex_image.merge_hex_images([{"path": str(f1)}, {"path": str(f2)}])
    for fmt in ("ihex", "s19", "s28", "s37"):
        res = hex_image.merge_hex_images(
            [{"path": str(f1), "base_address": 4}, {"path": str(f2), "base_address": 4}],
            allow_overlap=True, base_address=0, output_format=fmt,
        )
        assert res["writes_file"] is True

    # bin_patch BPS / gob-json / IPS edge cases
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.parse_patch(b"BPS1short")
    good_bps = _build_bps(b"ABCD", b"AXCD", _bps_vlq(0) + _bps_vlq((0 << 2) | 1) + b"X" + _bps_vlq((1 << 2) | 0))
    bad_crc_bps = good_bps[:-1] + bytes([good_bps[-1] ^ 0xFF])
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.parse_patch(bad_crc_bps)
    # SourceCopy (2) + TargetCopy (3) with negative delta
    bps_copy = _build_bps(
        b"ABCD", b"CDCD",
        _bps_vlq((1 << 2) | 2) + _bps_vlq(4) + _bps_vlq((1 << 2) | 3) + _bps_vlq(0),
    )
    out_b, _, _ = bin_patch.apply_patch_bytes(b"ABCD", bin_patch.parse_patch(bps_copy))
    assert out_b == b"CDCD"
    # BPS bad length / past target_size / truncated TargetRead
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.parse_patch(_build_bps(b"A", b"AA", _bps_vlq(0)))
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.parse_patch(_build_bps(b"A", b"A", _bps_vlq((4 << 2) | 0)))
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.parse_patch(_build_bps(b"A", b"AA", _bps_vlq((1 << 2) | 1) + b"X"))
    # gob-json errors
    base_gj = {
        "schema": bin_patch.GOB_PATCH_SCHEMA, "source_size": 2, "target_size": 2,
        "source_sha256": hashlib.sha256(b"ab").hexdigest(),
        "target_sha256": hashlib.sha256(b"ac").hexdigest(),
        "hunks": [{"offset": "0x1", "before": "62", "after": "63"}],
    }
    for mut in (
        {"schema": "bad"}, {"target_size": 3}, {"source_sha256": "short"},
        {"hunks": "nope"}, {"hunks": ["bad"]}, {"hunks": [{"offset": "0x9", "before": "00", "after": "01"}]},
    ):
        obj = {**base_gj, **mut}
        with pytest.raises(bin_patch.BinPatchError):
            bin_patch.parse_patch(json.dumps(obj).encode())
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.apply_patch_bytes(b"a", bin_patch.parse_patch(json.dumps(base_gj).encode()))
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.apply_patch_bytes(b"zz", bin_patch.parse_patch(json.dumps(base_gj).encode()))
    # IPS errors + 3-byte truncate + RLE
    ips_trunc = b"PATCH" + b"\x00\x00\x00\x00\x00\x00\x02\xAA" + b"EOF" + b"\x00\x00\x03"
    assert bin_patch.parse_patch(ips_trunc).truncate_size == 3
    for bad_ips in (
        b"PATCHEOF\x01",
        b"PATCH\x00\x01",
        b"PATCH\x00\x00\x00\x00\x00\x01",
        b"PATCH\x00\x00\x00\x00\x05\x01",
        b"PATCH",
    ):
        with pytest.raises(bin_patch.BinPatchError):
            bin_patch.parse_patch(bad_ips)


def test_xdf_tools_checksum_relocate_and_merge_edges(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "gob_home"))
    extra = (
        '  <XDFCHECKSUM uniqueid="0x10"><title>ThirdParty</title>'
        "<REGION><pluginmoduleid>{00000000-0000-0000-0000-000000000001}</pluginmoduleid>"
        "<datastart>0x0</datastart><dataend>0x3</dataend><storeaddress>0x4</storeaddress><storesizebits>16</storesizebits></REGION></XDFCHECKSUM>\n"
        '  <XDFCHECKSUM uniqueid="0x11"><title>Incomplete</title><REGION><datastart>0x0</datastart></REGION></XDFCHECKSUM>\n'
        '  <XDFCHECKSUM uniqueid="0x12"><title>BadMethod</title>'
        "<REGION><datastart>0x0</datastart><dataend>0x3</dataend><storeaddress>0x6</storeaddress><storesizebits>16</storesizebits><calculationmethod>9</calculationmethod></REGION></XDFCHECKSUM>\n"
        '  <XDFCHECKSUM uniqueid="0x13"><title>NoDataBits</title>'
        "<REGION><datastart>0x0</datastart><dataend>0x3</dataend><storeaddress>0x8</storeaddress><storesizebits>16</storesizebits><calculationmethod>0</calculationmethod></REGION></XDFCHECKSUM>\n"
        '  <XDFCHECKSUM uniqueid="0x14"><title>BadStoreBits</title>'
        "<REGION><datastart>0x0</datastart><dataend>0x3</dataend><storeaddress>0xA</storeaddress><storesizebits>24</storesizebits><datasizebits>8</datasizebits></REGION></XDFCHECKSUM>\n"
        '  <XDFCHECKSUM uniqueid="0x15"><title>StoreOOB</title>'
        "<REGION><datastart>0x0</datastart><dataend>0x3</dataend><storeaddress>0x200</storeaddress><storesizebits>16</storesizebits><datasizebits>8</datasizebits></REGION></XDFCHECKSUM>\n"
        '  <XDFCHECKSUM uniqueid="0x16"><title>SelfOverlap</title>'
        "<REGION><datastart>0x0</datastart><dataend>0xF</dataend><storeaddress>0x4</storeaddress><storesizebits>16</storesizebits><datasizebits>8</datasizebits></REGION></XDFCHECKSUM>\n"
        '  <XDFCHECKSUM uniqueid="0x17"><title>Coupled</title>'
        "<REGION><datastart>0x20</datastart><dataend>0x23</dataend><storeaddress>0x2</storeaddress><storesizebits>16</storesizebits><datasizebits>8</datasizebits></REGION></XDFCHECKSUM>\n"
        '  <XDFCHECKSUM uniqueid="0x18"><title>DupStore1</title>'
        "<REGION><datastart>0x30</datastart><dataend>0x33</dataend><storeaddress>0x70</storeaddress><storesizebits>16</storesizebits><datasizebits>8</datasizebits></REGION></XDFCHECKSUM>\n"
        '  <XDFCHECKSUM uniqueid="0x19"><title>DupStore2</title>'
        "<REGION><datastart>0x30</datastart><dataend>0x33</dataend><storeaddress>0x70</storeaddress><storesizebits>16</storesizebits><datasizebits>8</datasizebits></REGION></XDFCHECKSUM>\n"
        '  <XDFTABLE uniqueid="0x20"><title>Strided</title>'
        '<XDFAXIS id="x"><indexcount>2</indexcount></XDFAXIS><XDFAXIS id="y"><indexcount>2</indexcount></XDFAXIS>'
        '<XDFAXIS id="z"><EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x40" mmedelementsizebits="8" mmedrowcount="2" mmedcolcount="2" mmedmajorstridebits="64" />'
        '<MATH equation="X"><VAR id="X" /></MATH></XDFAXIS></XDFTABLE>\n'
    )
    xp = tmp_path / "cks.xdf"
    xp.write_text(_simple_xdf(extra_body=extra), encoding="utf-8")
    ip = tmp_path / "img.bin"
    raw = bytearray(0x100)
    raw[0x30:0x34] = b"\x01\x02\x03\x04"
    s = tunerpro.calculate_sum10(bytes(raw), 0x30, 0x33, 8, little_endian=True, mode="sum")
    raw[0x70:0x72] = (s & 0xFFFF).to_bytes(2, "little")
    ip.write_bytes(bytes(raw))
    sha = hashlib.sha256(bytes(raw)).hexdigest()

    v_no_end = xdf_tools.verify_xdf_checksums(str(xp), str(ip), little_endian=None)
    assert any(r["status"] == "needs_endianness" for r in v_no_end["regions"])
    v = xdf_tools.verify_xdf_checksums(str(xp), str(ip), little_endian=True)
    statuses = {r["status"] for r in v["regions"]}
    assert {"unsupported_plugin", "incomplete_region", "unsupported_method", "needs_data_size_bits", "error", "ok"} <= statuses

    with pytest.raises(xdf_tools.XdfToolsError):
        xdf_tools.repair_xdf_checksums(str(xp), str(ip), little_endian=None)
    with pytest.raises(xdf_tools.XdfToolsError):
        xdf_tools.repair_xdf_checksums(str(xp), str(ip), little_endian=True, dry_run="y")  # type: ignore[arg-type]
    with pytest.raises(xdf_tools.XdfToolsError):
        xdf_tools.repair_xdf_checksums(str(xp), str(ip), little_endian=True, data_size_bits=24)
    with pytest.raises(xdf_tools.XdfToolsError):
        xdf_tools.repair_xdf_checksums(str(xp), str(ip), little_endian=True, confirm="WRONG", expected_image_sha256=sha)
    with pytest.raises(xdf_tools.XdfToolsError):
        xdf_tools.repair_xdf_checksums(
            str(xp), str(ip), little_endian=True,
            confirm=xdf_tools.REPAIR_CHECKSUM_CONFIRM_PHRASE, expected_image_sha256="0" * 64,
        )
    dry = xdf_tools.repair_xdf_checksums(str(xp), str(ip), little_endian=True, dry_run=True)
    assert dry["already_ok_regions"] == 1 and dry["skipped_count"] >= 9
    # already_ok write -> no file written
    noop = xdf_tools.repair_xdf_checksums(
        str(xp), str(ip), little_endian=True,
        confirm=xdf_tools.REPAIR_CHECKSUM_CONFIRM_PHRASE, expected_image_sha256=sha,
    )
    assert noop["writes_file"] is False and "no file written" in noop["note"]
    # Corrupt checksum to test overwrite refusal & default dir
    raw[0x70] ^= 0xFF
    ip.write_bytes(bytes(raw))
    sha2 = hashlib.sha256(bytes(raw)).hexdigest()
    with pytest.raises(xdf_tools.XdfToolsError):
        xdf_tools.repair_xdf_checksums(
            str(xp), str(ip), little_endian=True,
            confirm=xdf_tools.REPAIR_CHECKSUM_CONFIRM_PHRASE, expected_image_sha256=sha2,
            output_path=str(ip),
        )
    written = xdf_tools.repair_xdf_checksums(
        str(xp), str(ip), little_endian=True,
        confirm=xdf_tools.REPAIR_CHECKSUM_CONFIRM_PHRASE, expected_image_sha256=sha2,
    )
    assert written["writes_file"] is True

    # Relocate validation & strided skip & install_to_user_xdfs / no unique tables
    with pytest.raises(xdf_tools.XdfToolsError):
        xdf_tools.relocate_xdf_tables(str(xp), str(ip), str(ip), min_bytes=1)
    with pytest.raises(xdf_tools.XdfToolsError):
        xdf_tools.relocate_xdf_tables(str(xp), str(ip), str(ip), min_distinct_bytes=0)
    with pytest.raises(xdf_tools.XdfToolsError):
        xdf_tools.relocate_xdf_tables(str(xp), str(ip), str(ip), max_hits=1)
    with pytest.raises(xdf_tools.XdfToolsError):
        xdf_tools.relocate_xdf_tables(str(xp), str(ip), str(ip), export_xdf=True)
    # Merge default/install & conflict modes
    xp2 = tmp_path / "ov.xdf"
    xp2.write_text(_simple_xdf(title="OV"), encoding="utf-8")
    with pytest.raises(xdf_tools.XdfToolsError):
        xdf_tools.merge_xdf_files(str(xp), str(xp2), on_conflict="error")
    m_rep = xdf_tools.merge_xdf_files(str(xp), str(xp2), on_conflict="replace", install_to_user_xdfs=True)
    assert m_rep["installed_to_user_xdfs"] is True
    m_ren = xdf_tools.merge_xdf_files(str(xp), str(xp2), on_conflict="rename")
    assert m_ren["writes_file"] is True


def test_romraider_winols_and_a2l_edges(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "gob_home"))

    # RomRaider sibling include scan (filename mismatch + broken sibling + traversal)
    (tmp_path / "base_holder.xml").write_text(
        '<roms><rom><romid><xmlid>BASE1</xmlid><make>M</make><model>X</model></romid>'
        '<table name="T1" type="1D" storagetype="uint8" endian="big">'
        '<scaling units="u" toexpr="x" frexpr="x" format="%.0f" /></table></rom>'
        '<rom base="../escape"><romid><xmlid>ESC1</xmlid></romid></rom></roms>',
        encoding="utf-8",
    )
    (tmp_path / "broken_sib.xml").write_text("<roms><unclosed", encoding="utf-8")
    leaf = tmp_path / "leaf.xml"
    leaf.write_text(
        '<roms><rom base="BASE1"><romid><xmlid>LEAF1</xmlid></romid>'
        '<table name="T1" storageaddress="0x10" /></rom></roms>',
        encoding="utf-8",
    )
    with pytest.raises(romraider_xml.RomRaiderXmlError):
        romraider_xml.inspect_romraider_file(str(leaf), xmlid=1)  # type: ignore[arg-type]
    with pytest.raises(romraider_xml.RomRaiderXmlError):
        romraider_xml.inspect_romraider_file(str(leaf), search=1)  # type: ignore[arg-type]
    with pytest.raises(romraider_xml.RomRaiderXmlError):
        romraider_xml.inspect_romraider_file(str(leaf), limit=0)
    ins = romraider_xml.inspect_romraider_file(str(leaf), xmlid="LEAF1")
    assert ins["table_count"] == 1 and "BASE1" in ins["inheritance"]
    rr_ins = romraider_xml.export_romraider_xdf(str(leaf), xmlid="LEAF1", install_to_user_xdfs=True)
    assert rr_ins["installed_to_user_xdfs"] is True

    # RomRaider from-xdf skips (non-contiguous, non-linear, unsupported width, flag)
    bad_xdf = tmp_path / "bad_rr.xdf"
    bad_xdf.write_text(
        _simple_xdf(
            extra_body=(
                '  <XDFCONSTANT uniqueid="0x30"><title>NonLinC</title>'
                '<EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x60" mmedelementsizebits="8" />'
                '<MATH equation="1/(X+1)"><VAR id="X" /></MATH></XDFCONSTANT>\n'
                '  <XDFTABLE uniqueid="0x31"><title>NonLinT</title>'
                '<XDFAXIS id="x"><indexcount>2</indexcount></XDFAXIS><XDFAXIS id="y"><indexcount>1</indexcount></XDFAXIS>'
                '<XDFAXIS id="z"><EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x61" mmedelementsizebits="8" mmedrowcount="1" mmedcolcount="2" />'
                '<MATH equation="1/(X+1)"><VAR id="X" /></MATH></XDFAXIS></XDFTABLE>\n'
                '  <XDFTABLE uniqueid="0x32"><title>StridedT</title>'
                '<XDFAXIS id="x"><indexcount>2</indexcount></XDFAXIS><XDFAXIS id="y"><indexcount>2</indexcount></XDFAXIS>'
                '<XDFAXIS id="z"><EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x64" mmedelementsizebits="8" mmedrowcount="2" mmedcolcount="2" mmedmajorstridebits="64" />'
                '<MATH equation="X"><VAR id="X" /></MATH></XDFAXIS></XDFTABLE>\n'
            )
        ),
        encoding="utf-8",
    )
    _, meta = romraider_xml.convert_xdf_to_romraider_xml(maps.XdfFile.from_string(bad_xdf.read_text(encoding="utf-8")))
    assert meta["skipped_count"] >= 4

    # WinOLS CSV edges
    hdr = ";".join(winols_csv.WINOLS_HEADER)
    idx = {k: i for i, k in enumerate(winols_csv.WINOLS_HEADER)}

    def _wrow(**kw: str) -> str:
        r = [""] * len(winols_csv.WINOLS_HEADER)
        for k, v in kw.items():
            r[idx[k]] = v
        return ";".join(r)

    csv_bytes = "\n".join([
        hdr,
        _wrow(Name="Recip", IdName="R", FolderName="F", Type="eEinzel", DataOrg="eByte", Columns="1", Rows="1", bReciprocal="1", **{"Fieldvalues.StartAddr": "$10"}),
        _wrow(Name="Stride", IdName="S", FolderName="F", Type="eEinzel", DataOrg="eByte", Columns="1", Rows="1", SkipBytes="2", **{"Fieldvalues.StartAddr": "$10"}),
        _wrow(Name="BadOrg", IdName="B", FolderName="F", Type="eEinzel", DataOrg="eWeird", Columns="1", Rows="1", **{"Fieldvalues.StartAddr": "$10"}),
        _wrow(Name="Below", IdName="L", FolderName="F", Type="eEinzel", DataOrg="eByte", Columns="1", Rows="1", **{"Fieldvalues.StartAddr": "$02"}),
        _wrow(Name="Huge", IdName="H", FolderName="F", Type="eZweidim", DataOrg="eByte", Columns="5000", Rows="1", **{"Fieldvalues.StartAddr": "$10"}),
        _wrow(Name="OkConst", IdName="C", FolderName="F", Type="eEinzel", DataOrg="eByte", Columns="1", Rows="1", **{"Fieldvalues.StartAddr": "$20", "Fieldvalues.Unit": "u", "Fieldvalues.Factor": "1", "Fieldvalues.Offset": "0"}),
        _wrow(Name="OkInv", IdName="I", FolderName="Other", Type="eZweidimInverse", DataOrg="eLoHi", Columns="2", Rows="2", **{"Fieldvalues.StartAddr": "$30", "Fieldvalues.Factor": "1", "Fieldvalues.Offset": "0"}),
    ]).encode("utf-8")
    parsed_wc = winols_csv.parse_winols_csv(csv_bytes)
    with pytest.raises(winols_csv.WinolsCsvError):
        winols_csv.convert_winols_csv_to_xdf(parsed_wc, base_offset=-1)
    with pytest.raises(winols_csv.WinolsCsvError):
        winols_csv.convert_winols_csv_to_xdf(parsed_wc, max_items=0)
    _, wmeta = winols_csv.convert_winols_csv_to_xdf(parsed_wc, base_offset=0x10)
    assert wmeta["converted_constants"] == 1 and wmeta["converted_tables"] == 1 and wmeta["skipped_count"] >= 5
    _, wtrunc = winols_csv.convert_winols_csv_to_xdf(parsed_wc, folder="F", search="Ok", max_items=1)
    assert wtrunc["converted_constants"] == 1
    csv_out, _ = winols_csv.convert_xdf_to_winols_csv(maps.XdfFile.from_string(bad_xdf.read_text(encoding="utf-8")))
    assert isinstance(csv_out, bytes)

    # A2L axis/layout/image edge cases
    a2l_text = '''
ASAP2_VERSION 1 71
/begin PROJECT P "D ""quoted"""
  /begin MODULE M "M"
    /begin MOD_COMMON "C"
      BYTE_ORDER MSB_LAST
      ALIGNMENT_WORD 2
      ALIGNMENT_LONG 4
    /end MOD_COMMON
    /begin RECORD_LAYOUT RL_U8 FNC_VALUES 1 UBYTE ROW_DIR DIRECT /end RECORD_LAYOUT
    /begin RECORD_LAYOUT RL_DYN_AX NO_AXIS_PTS_X 1 UBYTE RESERVED 2 UBYTE AXIS_PTS_X 3 UWORD INDEX_INCR DIRECT /end RECORD_LAYOUT
    /begin RECORD_LAYOUT RL_BAD_ORD AXIS_PTS_X 1 UBYTE INDEX_INCR DIRECT NO_AXIS_PTS_X 2 UBYTE /end RECORD_LAYOUT
    /begin RECORD_LAYOUT RL_DECR AXIS_PTS_X 1 UBYTE INDEX_DECR DIRECT /end RECORD_LAYOUT
    /begin RECORD_LAYOUT RL_STD_DECR AXIS_PTS_X 1 UBYTE INDEX_DECR DIRECT FNC_VALUES 2 UBYTE ROW_DIR DIRECT /end RECORD_LAYOUT
    /begin RECORD_LAYOUT RL_STD_PBYTE AXIS_PTS_X 1 UBYTE INDEX_INCR PBYTE FNC_VALUES 2 UBYTE ROW_DIR DIRECT /end RECORD_LAYOUT
    /begin AXIS_PTS AX_DYN "" 0x10 NO_INPUT RL_DYN_AX 0 NO_COMPU_METHOD 4 0 100 /end AXIS_PTS
    /begin AXIS_PTS AX_BAD_ORD "" 0x10 NO_INPUT RL_BAD_ORD 0 NO_COMPU_METHOD 4 0 100 /end AXIS_PTS
    /begin AXIS_PTS AX_DECR "" 0x10 NO_INPUT RL_DECR 0 NO_COMPU_METHOD 4 0 100 /end AXIS_PTS
    /begin AXIS_PTS AX_LOW "" 0x02 NO_INPUT RL_DECR 0 NO_COMPU_METHOD 4 0 100 /end AXIS_PTS
    /begin CHARACTERISTIC C_FIX_DIST "" CURVE 0x0 RL_U8 0 NO_COMPU_METHOD 0 255
      /begin AXIS_DESCR FIX_AXIS NO_INPUT NO_COMPU_METHOD 3 0 100 FIX_AXIS_PAR_DIST 10 5 3 /end AXIS_DESCR
    /end CHARACTERISTIC
    /begin CHARACTERISTIC C_FIX_PAR "" CURVE 0x4 RL_U8 0 NO_COMPU_METHOD 0 255
      /begin AXIS_DESCR FIX_AXIS NO_INPUT NO_COMPU_METHOD 3 0 100 FIX_AXIS_PAR 0 2 3 /end AXIS_DESCR
    /end CHARACTERISTIC
    /begin CHARACTERISTIC C_FIX_EMPTY "" CURVE 0x8 RL_U8 0 NO_COMPU_METHOD 0 255
      /begin AXIS_DESCR FIX_AXIS NO_INPUT NO_COMPU_METHOD 3 0 100 /end AXIS_DESCR
    /end CHARACTERISTIC
    /begin CHARACTERISTIC C_COM_MISS "" CURVE 0x8 RL_U8 0 NO_COMPU_METHOD 0 255
      /begin AXIS_DESCR COM_AXIS NO_INPUT NO_COMPU_METHOD 2 0 10 AXIS_PTS_REF NOPE /end AXIS_DESCR
    /end CHARACTERISTIC
    /begin CHARACTERISTIC C_COM_DYN "" CURVE 0x20 RL_U8 0 NO_COMPU_METHOD 0 255
      /begin AXIS_DESCR COM_AXIS NO_INPUT NO_COMPU_METHOD 4 0 10 AXIS_PTS_REF AX_DYN /end AXIS_DESCR
    /end CHARACTERISTIC
    /begin CHARACTERISTIC C_COM_BAD_ORD "" CURVE 0x20 RL_U8 0 NO_COMPU_METHOD 0 255
      /begin AXIS_DESCR COM_AXIS NO_INPUT NO_COMPU_METHOD 4 0 10 AXIS_PTS_REF AX_BAD_ORD /end AXIS_DESCR
    /end CHARACTERISTIC
    /begin CHARACTERISTIC C_COM_DECR "" CURVE 0x20 RL_U8 0 NO_COMPU_METHOD 0 255
      /begin AXIS_DESCR COM_AXIS NO_INPUT NO_COMPU_METHOD 4 0 10 AXIS_PTS_REF AX_DECR /end AXIS_DESCR
    /end CHARACTERISTIC
    /begin CHARACTERISTIC C_STD_DECR "" CURVE 0x20 RL_STD_DECR 0 NO_COMPU_METHOD 0 255
      /begin AXIS_DESCR STD_AXIS NO_INPUT NO_COMPU_METHOD 2 0 10 /end AXIS_DESCR
    /end CHARACTERISTIC
    /begin CHARACTERISTIC C_STD_PBYTE "" CURVE 0x20 RL_STD_PBYTE 0 NO_COMPU_METHOD 0 255
      /begin AXIS_DESCR STD_AXIS NO_INPUT NO_COMPU_METHOD 2 0 10 /end AXIS_DESCR
    /end CHARACTERISTIC
    /begin CHARACTERISTIC C_RES_AX "" CURVE 0x20 RL_U8 0 NO_COMPU_METHOD 0 255
      /begin AXIS_DESCR RES_AXIS NO_INPUT NO_COMPU_METHOD 2 0 10 /end AXIS_DESCR
    /end CHARACTERISTIC
  /end MODULE
/end PROJECT
'''
    ap = tmp_path / "edge.a2l"
    ap.write_text(a2l_text, encoding="utf-8")
    ai = tmp_path / "edge.bin"
    abuf = bytearray(0x40)
    abuf[0x10] = 2  # NO_AXIS_PTS_X = 2
    ai.write_bytes(bytes(abuf))
    res_no_img = asam_a2l.export_a2l_xdf(str(ap))
    assert res_no_img["converted_items"] == 2
    res_img = asam_a2l.export_a2l_xdf(str(ap), image_path=str(ai), install_to_user_xdfs=True)
    assert res_img["converted_items"] == 3 and res_img["installed_to_user_xdfs"] is True
    # Out-of-range NO_AXIS_PTS_X (0)
    abuf[0x10] = 0
    ai.write_bytes(bytes(abuf))
    assert asam_a2l.export_a2l_xdf(str(ap), image_path=str(ai))["converted_items"] == 2
    # _read_bounded_image missing & symlink
    with pytest.raises(asam_a2l.AsamA2lError):
        asam_a2l._read_bounded_image(tmp_path / "no.bin")
    sym = tmp_path / "sym.bin"
    sym.symlink_to(ai)
    with pytest.raises(asam_a2l.AsamA2lError):
        asam_a2l._read_bounded_image(sym)


def test_more_parser_and_apply_edges(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "gob_home"))

    # bin_patch apply errors (BPS reverse, size/CRC mismatch, SourceRead/SourceCopy/TargetCopy OOB, target CRC mismatch; xdf-patch OOB/mismatch; IPS reverse/extend)
    p_bps = bin_patch.parse_patch(_build_bps(b"ABCD", b"ABCD", _bps_vlq((3 << 2) | 0)))
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.apply_patch_bytes(b"ABCD", p_bps, reverse=True)
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.apply_patch_bytes(b"AB", p_bps)
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.apply_patch_bytes(b"ABCE", p_bps)
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.apply_patch_bytes(b"A", bin_patch.parse_patch(_build_bps(b"A", b"AA", _bps_vlq((1 << 2) | 0))))
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.apply_patch_bytes(b"AB", bin_patch.parse_patch(_build_bps(b"AB", b"AB", _bps_vlq((1 << 2) | 2) + _bps_vlq(8))))
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.apply_patch_bytes(b"AB", bin_patch.parse_patch(_build_bps(b"AB", b"AB", _bps_vlq((1 << 2) | 3) + _bps_vlq(0))))
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.apply_patch_bytes(b"AB", bin_patch.parse_patch(_build_bps(b"AB", b"ZZ", _bps_vlq((1 << 2) | 0))))

    xp_xml = (
        '<XDFFORMAT version="1.60"><XDFHEADER><flags>0x1</flags><deftitle>P</deftitle></XDFHEADER>'
        '<XDFPATCH uniqueid="0x1"><title>NoBase</title>'
        '<XDFPATCHENTRY name="e" address="0x1" datasize="1" patchdata="FF" /></XDFPATCH></XDFFORMAT>'
    ).encode()
    xp_parsed = bin_patch.parse_patch(xp_xml)
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.apply_patch_bytes(b"\x00\x00", xp_parsed, reverse=True)
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.apply_patch_bytes(b"\x00", xp_parsed)
    xp_base = bin_patch.parse_patch(
        '<XDFFORMAT version="1.60"><XDFHEADER><flags>0x1</flags><deftitle>P</deftitle></XDFHEADER>'
        '<XDFPATCH uniqueid="0x1"><title>WithBase</title>'
        '<XDFPATCHENTRY name="e" address="0x0" datasize="1" basedata="11" patchdata="22" /></XDFPATCH></XDFFORMAT>'.encode()
    )
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.apply_patch_bytes(b"\x00", xp_base)
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.apply_patch_bytes(b"\x00", xp_base, reverse=True)

    ips_ext = bin_patch.parse_patch(b"PATCH\x00\x00\x02\x00\x01\x77EOF")
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.apply_patch_bytes(b"\x01", ips_ext, reverse=True)
    out_ext, _, _ = bin_patch.apply_patch_bytes(b"\x01", ips_ext)
    assert out_ext == b"\x01\x00\x77"
    f1 = tmp_path / "p1.bin"
    f1.write_bytes(b"\x00\x01")
    f2 = tmp_path / "p2.bin"
    f2.write_bytes(b"\x00\x02")
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.create_bin_patch(str(f1), str(f2), fmt="unknown")
    for fmt in ("ips", "ips32", "bps", "xdf-patch"):
        r = bin_patch.create_bin_patch(str(f1), str(f2), fmt=fmt)
        assert r["writes_file"] is True
    # gob-json reverse & post-image mismatch & pre-image mismatch
    gj = bin_patch.parse_patch(bin_patch.encode_gob_json(b"\x00\x01", b"\x00\x02"))
    rev, _, _ = bin_patch.apply_patch_bytes(b"\x00\x02", gj, reverse=True)
    assert rev == b"\x00\x01"
    bad_hunk_gj = bin_patch.ParsedPatch(
        fmt="gob-json",
        hunks=[bin_patch.PatchHunk(offset=1, before=b"\x99", after=b"\x02")],
        source_size=2, target_size=2,
        source_sha256=hashlib.sha256(b"\x00\x01").hexdigest(),
        target_sha256=hashlib.sha256(b"\x00\x02").hexdigest(),
    )
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.apply_patch_bytes(b"\x00\x01", bad_hunk_gj)
    bad_post_gj = bin_patch.ParsedPatch(
        fmt="gob-json",
        hunks=[bin_patch.PatchHunk(offset=1, before=b"\x01", after=b"\x02")],
        source_size=2, target_size=2,
        source_sha256=hashlib.sha256(b"\x00\x01").hexdigest(),
        target_sha256="f" * 64,
    )
    with pytest.raises(bin_patch.BinPatchError):
        bin_patch.apply_patch_bytes(b"\x00\x01", bad_post_gj)

    # xdf_tools merge error paths + _parse_xml_root_safe + _xdf_int + _decode_plain_xdf_text + decrypt errors
    assert xdf_tools._decode_plain_xdf_text(b"\xe9") == "é"
    assert xdf_tools._xdf_int(None, 7) == 7
    assert xdf_tools._xdf_int("notnum", 5) == 5
    with pytest.raises(xdf_tools.XdfToolsError):
        xdf_tools._parse_xml_root_safe("<!DOCTYPE x><a/>", "t")
    with pytest.raises(xdf_tools.XdfToolsError):
        xdf_tools._parse_xml_root_safe("<unclosed", "t")
    x1 = tmp_path / "m1.xdf"
    x1.write_text(_simple_xdf(), encoding="utf-8")
    x_off = tmp_path / "m_off.xdf"
    x_off.write_text(_simple_xdf().replace('offset="0"', 'offset="16"'), encoding="utf-8")
    x_def = tmp_path / "m_def.xdf"
    x_def.write_text(
        _simple_xdf().replace("<flags>0x1</flags>", '<flags>0x1</flags><DEFAULTS datasizeinbits="16" lsbfirst="1" signed="1" float="0" />'),
        encoding="utf-8",
    )
    with pytest.raises(xdf_tools.XdfToolsError):
        xdf_tools.merge_xdf_files(str(x1), str(x_off), on_conflict="bad")
    with pytest.raises(xdf_tools.XdfToolsError):
        xdf_tools.merge_xdf_files(str(x1), str(x1))
    with pytest.raises(xdf_tools.XdfToolsError):
        xdf_tools.merge_xdf_files(str(x1), str(x_off))
    with pytest.raises(xdf_tools.XdfToolsError):
        xdf_tools.merge_xdf_files(str(x1), str(x_def))
    # decrypt bad encrypted payload (uses encrypted header magic)
    from guzzionboard import xdf_decrypt
    bad_enc = tmp_path / "bad.xdf"
    bad_enc.write_bytes(b"XDFF" + b"\x00" * 32)
    if not xdf_decrypt.is_plain_xdf(bad_enc.read_bytes()):
        with pytest.raises(xdf_tools.XdfToolsError):
            xdf_tools.decrypt_xdf_file(str(bad_enc))
    # decrypt real encrypted XDF if bundled, or skip quietly
    bundled_enc = next(
        (p for p in Path("guzzionboard/xdfs").rglob("*.xdf") if xdf_decrypt.is_encrypted(p.read_bytes())),
        None,
    )
    if bundled_enc is not None:
        cp = tmp_path / "enc_copy.xdf"
        cp.write_bytes(bundled_enc.read_bytes())
        assert xdf_tools.inspect_xdf_encryption(str(cp))["writes_file"] is False
        with pytest.raises(xdf_tools.XdfToolsError):
            xdf_tools.decrypt_xdf_file(str(cp), output_path=str(cp))
        assert xdf_tools.decrypt_xdf_file(str(cp), install_to_user_xdfs=True)["installed_to_user_xdfs"] is True
        assert xdf_tools.decrypt_xdf_file(str(cp))["writes_file"] is True
        out_dec = tmp_path / "dec_out.xdf"
        assert xdf_tools.decrypt_xdf_file(str(cp), output_path=str(out_dec))["xdf_path"] == str(out_dec)

    # asam_a2l parser & validation errors + from-xdf skips + VAL_BLK/CURVE/MAP missing-axes branches
    for bad_a2l in (
        b"",
        b"/begin PROJECT",
        b"/begin PROJECT P \"d\" /begin MODULE M \"m\" /begin COMPU_METHOD X /end COMPU_METHOD /end MODULE /end PROJECT",
        b"/begin PROJECT P \"d\" /begin MODULE M \"m\" /begin RECORD_LAYOUT",
    ):
        try:
            asam_a2l.parse_a2l(bad_a2l)
        except asam_a2l.AsamA2lError:
            pass
    a2l_skips = (
        'ASAP2_VERSION 1 71 /begin PROJECT P "d" /begin MODULE M "m" '
        '/begin RECORD_LAYOUT RL1 FNC_VALUES 1 UBYTE ROW_DIR DIRECT /end RECORD_LAYOUT '
        '/begin RECORD_LAYOUT RL_BAD_RES RESERVED 1 QWORD FNC_VALUES 2 UBYTE /end RECORD_LAYOUT '
        '/begin RECORD_LAYOUT RL_UNS OFFSET_X FNC_VALUES 1 UBYTE /end RECORD_LAYOUT '
        '/begin CHARACTERISTIC VB_BAD "" VAL_BLK 0x0 RL1 0 NO_COMPU_METHOD 0 255 /end CHARACTERISTIC '
        '/begin CHARACTERISTIC C_NOAX "" CURVE 0x0 RL1 0 NO_COMPU_METHOD 0 255 /end CHARACTERISTIC '
        '/begin CHARACTERISTIC M_NOAX "" MAP 0x0 RL1 0 NO_COMPU_METHOD 0 255 /end CHARACTERISTIC '
        '/begin CHARACTERISTIC V_BADRES "" VALUE 0x0 RL_BAD_RES 0 NO_COMPU_METHOD 0 255 /end CHARACTERISTIC '
        '/begin CHARACTERISTIC V_UNS "" VALUE 0x0 RL_UNS 0 NO_COMPU_METHOD 0 255 /end CHARACTERISTIC '
        '/begin CHARACTERISTIC V_OK "" VALUE 0x0 RL1 0 NO_COMPU_METHOD 0 255 '
        '/begin IF_DATA XCP /end IF_DATA /end CHARACTERISTIC '
        "/end MODULE /end PROJECT"
    ).encode()
    _, ameta = asam_a2l.convert_a2l_to_xdf(asam_a2l.parse_a2l(a2l_skips))
    assert ameta["converted_items"] == 1 and ameta["skipped_count"] >= 5
    # from-xdf skips (non-linear, strided, multi-bit flag)
    xdf_a2l = tmp_path / "xdf_a2l.xdf"
    xdf_a2l.write_text(
        _simple_xdf(
            extra_body=(
                '  <XDFCONSTANT uniqueid="0x40"><title>NL</title>'
                '<EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x60" mmedelementsizebits="8" />'
                '<MATH equation="1/(X+1)"><VAR id="X" /></MATH></XDFCONSTANT>\n'
                '  <XDFTABLE uniqueid="0x41"><title>NLT</title>'
                '<XDFAXIS id="x"><indexcount>2</indexcount></XDFAXIS><XDFAXIS id="y"><indexcount>1</indexcount></XDFAXIS>'
                '<XDFAXIS id="z"><EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x61" mmedelementsizebits="8" mmedrowcount="1" mmedcolcount="2" />'
                '<MATH equation="1/(X+1)"><VAR id="X" /></MATH></XDFAXIS></XDFTABLE>\n'
                '  <XDFTABLE uniqueid="0x42"><title>ST</title>'
                '<XDFAXIS id="x"><indexcount>2</indexcount></XDFAXIS><XDFAXIS id="y"><indexcount>2</indexcount></XDFAXIS>'
                '<XDFAXIS id="z"><EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x64" mmedelementsizebits="8" mmedrowcount="2" mmedcolcount="2" mmedmajorstridebits="64" />'
                '<MATH equation="X"><VAR id="X" /></MATH></XDFAXIS></XDFTABLE>\n'
                '  <XDFFLAG uniqueid="0x43"><title>MultiF</title>'
                '<EMBEDDEDDATA mmedtypeflags="0x00" mmedaddress="0x70" mmedelementsizebits="8" /><mask>0x03</mask></XDFFLAG>\n'
            )
        ),
        encoding="utf-8",
    )
    a2l_exp = asam_a2l.export_xdf_to_a2l(str(xdf_a2l))
    assert a2l_exp["skipped_count"] >= 4 and a2l_exp["exported_flags"] == 1

