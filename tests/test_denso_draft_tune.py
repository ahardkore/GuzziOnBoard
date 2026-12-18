"""Tests for denso_draft_tune wrapper, API route, and CLI."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from guzzionboard import denso_draft_tune, maps, resources
from guzzionboard.server import ROUTES_POST
from guzzionboard.server_tune_tools import OfflineTuneToolsMixin
from tests.test_denso_draft import _dump


def test_denso_draft_api_validation_and_symlink(tmp_path: Path):
    assert "/api/tools/denso-draft" in ROUTES_POST
    f = tmp_path / "empty.bin"
    f.write_bytes(b"\x00" * 1024)
    link = tmp_path / "link.bin"
    link.symlink_to(f)
    with pytest.raises((ValueError, OSError)):
        denso_draft_tune.scan_denso_file(str(link))

    api = OfflineTuneToolsMixin()
    for bad in ("nope", ["scan"], {"a": 1}, None):
        code, _ = api.post_tools_denso_draft({"action": bad})
        assert code == 400
    code, _ = api.post_tools_denso_draft({"action": "scan", "path": str(f), "extra": 1})
    assert code == 400
    code, _ = api.post_tools_denso_draft({"action": "scan", "path": "relative.bin"})
    assert code == 400


def test_denso_draft_scan_compare_and_export(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "data"))
    img = bytes(_dump(5))
    stock = tmp_path / "stock.bin"
    stock.write_bytes(img)
    edited_bytes = bytearray(img)
    edited_bytes[-1] ^= 0xFF
    edited = tmp_path / "edited.bin"
    edited.write_bytes(bytes(edited_bytes))

    sc = denso_draft_tune.scan_denso_file(str(stock))
    assert sc["writes_file"] is False and sc["entry_count"] == 5

    cp = denso_draft_tune.compare_denso_files(str(stock), str(edited))
    assert cp["writes_file"] is False

    # Default writes to research/denso-draft/
    ex_def = denso_draft_tune.export_denso_draft_xdf(str(stock))
    assert ex_def["writes_file"] is True and ex_def["installed_to_user_xdfs"] is False
    assert "research/denso-draft/" in ex_def["xdf_path"]

    # Opt-in install_to_user_xdfs writes to data_root()/xdfs/
    ex = denso_draft_tune.export_denso_draft_xdf(str(stock), install_to_user_xdfs=True)
    assert ex["writes_file"] is True and ex["installed_to_user_xdfs"] is True
    assert "/xdfs/" in ex["xdf_path"]
    assert ex["flash_ready"] is False
    xf = maps.XdfFile.from_string(Path(ex["xdf_path"]).read_text(encoding="utf-8"))
    assert len(xf.tables) == 5

    proc = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "denso-draft", "scan", str(stock)],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["entry_count"] == 5

    # Sites action (API + CLI)
    edited_bytes = bytearray(stock.read_bytes())
    edited_bytes[0x10] ^= 0xFF
    edited_p = tmp_path / "edited_sites.bin"
    edited_p.write_bytes(edited_bytes)
    from guzzionboard.server_tune_tools import OfflineTuneToolsMixin
    code, sres = OfflineTuneToolsMixin().post_tools_denso_draft({
        "action": "sites", "path": str(stock), "other_path": str(edited_p), "gap": 4,
    })
    assert code == 200 and sres["writes_file"] is False and "summary_text" in sres
    p2 = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "denso-draft", "sites", str(stock), str(edited_p)],
        capture_output=True, text=True, check=False,
    )
    assert p2.returncode == 0 and "summary_text" in json.loads(p2.stdout)


def test_denso_draft_scan_inline_and_export(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """scan-inline discovers little-endian RH850 inline descriptors and optionally writes a draft XDF."""
    import struct

    from guzzionboard import maps, resources
    from guzzionboard.server_tune_tools import OfflineTuneToolsMixin

    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "home"))
    buf = bytearray(b"\xFF" * 0x400)
    # 3D inline LE descriptor (kind=0x2A -> 16-bit x,y,z) at 0x100; 2D at 0x120
    struct.pack_into("<3H", buf, 0x200, 100, 200, 300)
    struct.pack_into("<2H", buf, 0x210, 1000, 2000)
    struct.pack_into("<6H", buf, 0x220, 10, 20, 30, 40, 50, 60)
    struct.pack_into("<BBBxIIIxxxx", buf, 0x100, 0x2A, 3, 2, 0x200, 0x210, 0x220)
    struct.pack_into("<4H", buf, 0x300, 10, 20, 30, 40)
    struct.pack_into("<4H", buf, 0x310, 1, 2, 3, 4)
    struct.pack_into("<BBxxIIxxxx", buf, 0x120, 0x0A, 4, 0x300, 0x310)
    img = tmp_path / "rh850.bin"
    img.write_bytes(buf)

    res = denso_draft_tune.scan_denso_inline(str(img), start="0x0", end="0x400", byteorder="little")
    assert res["writes_file"] is False and res["entry_count"] == 2
    assert {t["shape"] for t in res["tables"]} == {"2d", "3d"}

    out_xdf = tmp_path / "inline.xdf"
    exp = denso_draft_tune.scan_denso_inline(
        str(img), export_xdf=True, output_path=str(out_xdf), profile="rh850_test"
    )
    assert exp["writes_file"] is True and exp["tables_emitted"] == 2
    xf = maps.XdfFile.from_string(out_xdf.read_text("utf-8"))
    assert len(xf.tables) == 2 and all(t.embedded and t.embedded.little_endian for t in xf.tables)

    code, ares = OfflineTuneToolsMixin().post_tools_denso_draft({
        "action": "scan-inline", "path": str(img), "byteorder": "little",
    })
    assert code == 200 and ares["entry_count"] == 2
    proc = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "denso-draft", "scan-inline", str(img)],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0 and json.loads(proc.stdout)["entry_count"] == 2
