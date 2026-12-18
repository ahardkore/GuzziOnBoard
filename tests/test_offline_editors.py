"""Tests for unified offline editor catalog, readiness fixes, and auto-detect."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from guzzionboard import offline_editors, tune_readiness
from guzzionboard.server import ROUTES_POST


def test_readiness_xdf_export_bundled_binary_and_aftermarket():
    rep = tune_readiness.readiness_report()
    oem = rep["container_editors"]
    assert len(oem) == 29
    # Every registered OEM container editor wires export-xdf (including all 17 honda-keihin-*)
    assert all(e.get("xdf_export") is True for e in oem)
    # Stale removed docs/STOCK ECU OPEN.bin must no longer be referenced as bundled
    m32r = next(e for e in oem if e["id"] == "suzuki-denso-m32r")
    assert m32r["bundled_binary"] is None
    # Aftermarket editors listed separately (never folded into container_editors)
    am = rep["aftermarket_editors"]
    assert len(am) == 9
    assert {e["id"] for e in am} == {
        "aracer-amx", "bazzaz-zfm", "canopen-dcf", "emublack-xml",
        "fardriver-heb", "maxxecu-save", "tunerstudio-msq", "vesc-xml", "votol-ini",
    }


def test_catalog_counts_and_routes():
    cat = offline_editors.editor_catalog()
    assert cat["counts"]["oem"] == 29
    assert cat["counts"]["aftermarket"] == 9
    assert cat["counts"]["utility"] == 8
    assert cat["counts"]["total"] == 46
    assert cat["counts"]["oem_editable_map_ids"] == 890
    ids = [e["id"] for e in cat["editors"]]
    assert len(ids) == len(set(ids))
    for uid in ("yamaha-rl78", "romraider-xml", "asam-a2l", "hex-image", "denso-draft", "winols-csv", "xdf-tools", "bin-patch"):
        assert uid in ids
    for ed in cat["editors"]:
        route = ed["api"].replace("POST ", "", 1)
        assert route in ROUTES_POST, f"missing route {route} for {ed['id']}"
        if ed.get("editable"):
            assert ed.get("edit_schema"), f"missing edit_schema on {ed['id']}"


def test_detect_offline_editor_on_real_triumph_and_synthetics(tmp_path: Path):
    # Bundled Triumph 20207Map.hex
    triumph_hex = Path("guzzionboard/xdfs/triumph/20207Map.hex").resolve()
    assert triumph_hex.is_file()
    res = offline_editors.detect_offline_editor(str(triumph_hex))
    assert any(m["id"] == "triumph-keihin-hex" and m["confidence"] == "verified" for m in res["matches"])

    # Synthetic RomRaider XML
    rr_xml = tmp_path / "rr.xml"
    rr_xml.write_text("<roms><rom><romid><xmlid>X1</xmlid></romid></rom></roms>", encoding="utf-8")
    res_rr = offline_editors.detect_offline_editor(str(rr_xml))
    assert any(m["id"] == "romraider-xml" for m in res_rr["matches"])

    # Synthetic Intel HEX and ASAM A2L
    from guzzionboard import hex_image
    ihx = tmp_path / "flash.hex"
    ihx.write_text(hex_image.encode_intel_hex(b"\x10\x20\x30\x40", base_address=0x8000), encoding="utf-8")
    res_ihx = offline_editors.detect_offline_editor(str(ihx))
    assert any(m["id"] == "hex-image" and m["confidence"] == "verified" for m in res_ihx["matches"])

    a2l = tmp_path / "ecu.a2l"
    a2l.write_text('ASAP2_VERSION 1 61\n/begin PROJECT P "" /begin MODULE M "" /end MODULE /end PROJECT\n', encoding="utf-8")
    res_a2l = offline_editors.detect_offline_editor(str(a2l))
    assert any(m["id"] == "asam-a2l" and m["confidence"] == "verified" for m in res_a2l["matches"])

    # Synthetic Yamaha RL78/F13 27,648-byte slice (reusing test builder)
    from tests.test_yamaha_rl78_tune import _build_synthetic_rl78

    rl = tmp_path / "slice.bin"
    rl.write_bytes(_build_synthetic_rl78())
    res_rl = offline_editors.detect_offline_editor(str(rl))
    assert any(m["id"] == "yamaha-rl78" for m in res_rl["matches"])

    # Synthetic WinOLS CSV, IPS patch, and plain XDF
    wols = tmp_path / "maps.csv"
    wols.write_text("Name;IdName;FolderName;Fieldvalues.StartAddr;DataOrg;Columns;Rows\r\nA;A;F;$10;eByte;1;1\r\n", encoding="utf-8")
    assert any(m["id"] == "winols-csv" for m in offline_editors.detect_offline_editor(str(wols))["matches"])

    ips = tmp_path / "delta.ips"
    ips.write_bytes(b"PATCH\x00\x00\x10\x00\x01\xAAEOF")
    assert any(m["id"] == "bin-patch" for m in offline_editors.detect_offline_editor(str(ips))["matches"])

    xdf_p = tmp_path / "def.xdf"
    xdf_p.write_text('<XDFFORMAT version="1.60"><XDFHEADER><deftitle>T</deftitle></XDFHEADER></XDFFORMAT>', encoding="utf-8")
    assert any(m["id"] == "xdf-tools" for m in offline_editors.detect_offline_editor(str(xdf_p))["matches"])

    # Synthetic symlink must be rejected
    link = tmp_path / "link.xml"
    link.symlink_to(rr_xml)
    with pytest.raises((ValueError, OSError)):
        offline_editors.detect_offline_editor(str(link))

    # Relative path must be rejected
    with pytest.raises(ValueError):
        offline_editors.detect_offline_editor("relative.hex")


def test_api_and_cli_offline_editors():
    assert "/api/tools/offline-editors" in ROUTES_POST
    from guzzionboard.server_tune_tools import OfflineTuneToolsMixin

    api_obj = OfflineTuneToolsMixin()
    code, payload = api_obj.post_tools_offline_editors({"action": "list"})
    assert code == 200 and payload["counts"]["total"] == 46
    for bad in ("unknown", None, 123):
        code, _ = api_obj.post_tools_offline_editors({"action": bad})
        assert code == 400
    code, _ = api_obj.post_tools_offline_editors({"action": "list", "extra": 1})
    assert code == 400

    proc = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "offline-editors", "list"],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["counts"]["total"] == 46
