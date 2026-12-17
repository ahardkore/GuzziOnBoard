"""Tests for the clean-room Honda Keihin H8C (56 KiB H8/300H) offline editor."""
from __future__ import annotations

import hashlib
import json
import os
import stat
import struct
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from guzzionboard import ecu_image_checksums as eic
from guzzionboard import honda_keihin_h8c as h8c
from guzzionboard import honda_keihin_h8c_tune as h8ct
from guzzionboard import tune_readiness
from guzzionboard.__main__ import main as cli_main
from guzzionboard.maps import XdfFile
from guzzionboard.server import Api


def _make_synthetic(
    code_rev: str = "kpps101",
    *,
    fuel_val: int = 3200,
    ign_val: int = 90,
    rev_rpm: tuple[int, int] = (11300, 11500),
    boot_bypass: int = 0x00,
) -> bytes:
    rev = next(r for r in h8c.REVISIONS if r.code_rev == code_rev)
    buf = bytearray(b"\x00" * h8c.FLASH_SIZE)
    if rev.active_end < h8c.FLASH_SIZE:
        erased_end = rev.aux_boot_span[0] if rev.aux_boot_span is not None else h8c.FLASH_SIZE
        buf[rev.active_end:erased_end] = b"\xff" * (erased_end - rev.active_end)
    if rev.aux_boot_flag_offset is not None:
        buf[rev.aux_boot_flag_offset] = 0xFF
    if rev.aux_boot_span is not None:
        aux_lo, aux_hi = rev.aux_boot_span
        buf[aux_lo:aux_hi] = b"\xff" * (aux_hi - aux_lo)
        buf[aux_lo : aux_lo + 4] = b"\xa8\x06\x54\x70"
        buf[aux_hi - 1] = 0
        buf[aux_hi - 1] = (-sum(buf[aux_lo:aux_hi])) & 0xFF
    if rev.unused_ff_span is not None:
        lo, hi = rev.unused_ff_span
        buf[lo:hi] = b"\xff" * (hi - lo)
    buf[rev.checksum_offset - 15 : rev.checksum_offset] = b"\xff" * 15
    buf[rev.checksum_offset + 1 : rev.checksum_offset + 9] = rev.sw_id_raw
    buf[rev.checksum_offset + 9 : rev.active_end] = h8c.TAIL_SUFFIX
    buf[rev.boot_bypass_offset] = boot_bypass
    for off, word in rev.code_words:
        struct.pack_into(">I", buf, off, word)
    for ax in rev.axes:
        step = 10 if ax.elem_bytes == 1 else (1000 if ax.unit == "RPM" else 40)
        vals = [step * (i + 1) for i in range(ax.count)]
        fmt = f">{ax.count}{'B' if ax.elem_bytes == 1 else 'H'}"
        struct.pack_into(fmt, buf, ax.address, *vals)
    for spec in rev.maps:
        if spec.category in h8c.SCALE_CATEGORIES:
            struct.pack_into(f">{spec.cells}H", buf, spec.z_address, *([fuel_val] * spec.cells))
        elif spec.category in h8c.OFFSET_CATEGORIES:
            buf[spec.z_address : spec.z_address + spec.cells] = bytes([ign_val] * spec.cells)
        elif spec.category in h8c.PAIR_CATEGORIES:
            nr = int(round(rev_rpm[0] * 65536.0 / 18000.0))
            nc = int(round(rev_rpm[1] * 65536.0 / 18000.0))
            struct.pack_into(">HH", buf, spec.z_address, nr, nc)
    buf[rev.boot_csum_offset] = 0
    buf[rev.boot_csum_offset] = (-sum(buf[: rev.boot_end])) & 0xFF
    return eic.repair_honda_keihin(bytes(buf))


def test_registry_invariants_and_disjoint_spans():
    assert len(h8c.REVISIONS) == 6
    assert len(h8c.PROFILES) == 7
    for rev in h8c.REVISIONS:
        cw_used: set[int] = set()
        for off, _ in rev.code_words:
            span = set(range(off, off + 4))
            assert not (span & cw_used), (rev.code_rev, hex(off))
            cw_used |= span
        used: set[int] = set()
        for ax in rev.axes:
            span = set(range(ax.address, ax.address + ax.count * ax.elem_bytes))
            assert not (span & used)
            used |= span
        for spec in rev.maps:
            span = set(range(spec.z_address, spec.z_address + spec.byte_size))
            assert not (span & used), (rev.code_rev, spec.name)
            assert rev.boot_end <= min(span) and max(span) < rev.checksum_offset
            used |= span


@pytest.mark.parametrize("code_rev,exp_maps,exp_tbl", [
    ("kpps101", 5, 4), ("kppp206", 5, 4), ("kyja203", 5, 4),
    ("kyta101", 4, 3), ("kylg102", 5, 4), ("kwwa101", 5, 4),
])
def test_all_revisions_verify_edit_and_xdf(code_rev: str, exp_maps: int, exp_tbl: int):
    raw = _make_synthetic(code_rev)
    rep = h8c.verify_image(raw)
    assert rep.ok and rep.boot_ok and rep.app_ok and rep.editable
    info = h8c.inspect_image(raw, f"/tmp/{code_rev}.bin", map_name="fuel_map")
    assert len(info["maps"]) == exp_maps
    assert "Honda Keihin H8C" in h8c.format_report(info)
    assert h8c.apply_edits(raw, []).output_bytes == raw

    res = h8c.apply_edits(raw, [
        {"kind": "scale", "map": "fuel_map", "pct": 3.0},
        {"kind": "cell", "map": "fuel_tps", "row": 0, "col": 0, "raw": 3300},
        {"kind": "offset", "map": "ign_main", "delta_raw": -4},
        {"kind": "rev_limit", "map": "rev_limit_main", "resume_rpm": 11600, "cut_rpm": 11800},
    ])
    assert h8c.verify_image(res.output_bytes).ok

    xml = h8c.export_xdf(res.output_bytes)
    root = ET.fromstring(xml)
    assert len(root.findall("XDFTABLE")) == exp_tbl
    assert len(root.findall("XDFCONSTANT")) == 2
    for emb_node in root.findall(".//EMBEDDEDDATA"):
        assert emb_node.get("mmedtypeflags") == "0x00"
    assert len(XdfFile.from_string(xml).tables) == exp_tbl


def test_fail_closed_and_bounds():
    raw = _make_synthetic("kpps101")
    assert not h8c.verify_image(raw[:-2]).ok
    assert not h8c.verify_image(_make_synthetic("kpps101", boot_bypass=1)).repairable

    bad_boot = bytearray(raw)
    bad_boot[0x200] ^= 1
    assert not h8c.verify_image(bytes(bad_boot)).repairable

    bad_ff = bytearray(raw)
    bad_ff[0xAF74] = 0x00
    assert not h8c.verify_image(eic.repair_honda_keihin(bytes(bad_ff))).layout_ok

    kyl = bytearray(_make_synthetic("kylg102"))
    kyl[0x8000] = 0x00
    assert not h8c.verify_image(bytes(kyl)).layout_ok

    kww = _make_synthetic("kwwa101", rev_rpm=(9800, 10000))
    bad_aux = bytearray(kww)
    bad_aux[0xD500] ^= 1
    ra = h8c.verify_image(bytes(bad_aux))
    assert not ra.ok and not ra.boot_ok and not ra.repairable
    bad_flag = bytearray(kww)
    bad_flag[0x07FD] = 0x00
    bad_flag[0x07FF] = (-sum(bad_flag[:0x07FF])) & 0xFF
    assert not h8c.verify_image(bytes(bad_flag)).layout_ok

    stale = bytearray(raw)
    stale[0xDFEF] ^= 0x11
    assert h8c.verify_image(bytes(stale)).repairable
    with pytest.raises(h8c.HondaKeihinH8cError):
        h8c.apply_edits(bytes(stale), [])
    assert h8c.apply_edits(bytes(stale), [], allow_checksum_repair=True).output_bytes == raw

    with pytest.raises(h8c.HondaKeihinH8cError):
        h8c.apply_edits(raw, [{"kind": "offset", "map": "ign_main", "delta_raw": 13}])
    with pytest.raises(h8c.HondaKeihinH8cError):
        h8c.apply_edits(
            raw, [{"kind": "rev_limit", "map": "rev_limit_main", "resume_rpm": 11500, "cut_rpm": 11510}]
        )


def test_cli_api_and_readiness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.setenv("GUZZIONBOARD_DATA_DIR", str(tmp_path / "data"))
    src = tmp_path / "38770-KPP-T03.bin"
    raw = _make_synthetic("kppp206")
    src.write_bytes(raw)
    src_sha = hashlib.sha256(raw).hexdigest()

    assert cli_main(["honda-keihin-h8c", "verify", str(src)]) == 0
    assert cli_main(["honda-keihin-h8c", "inspect", str(src), "--text"]) == 0
    capsys.readouterr()
    edits = [{"kind": "offset", "map": "ign_main", "delta_raw": 2}]
    out_bin, out_man, out_xdf = tmp_path / "o.bin", tmp_path / "o.json", tmp_path / "o.xdf"
    assert cli_main([
        "honda-keihin-h8c", "build", str(src), "--edits", json.dumps(edits),
        "--out", str(out_bin), "--manifest", str(out_man),
    ]) == 0
    assert cli_main(["honda-keihin-h8c", "export-xdf", str(src), "--out", str(out_xdf)]) == 0

    api = Api.__new__(Api)
    st, prev = api.post_tools_honda_keihin_h8c({"action": "preview", "path": str(src), "edits": edits})
    assert st == 200 and not prev["writes_file"]
    st2, built = api.post_tools_honda_keihin_h8c({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": src_sha, "expected_output_sha256": prev["output_sha256"],
        "confirm": h8ct.CONFIRM_BUILD,
    })
    assert st2 == 200 and built["writes_file"]
    if os.name == "posix":
        assert stat.S_IMODE(Path(built["output_path"]).stat().st_mode) == 0o600
    assert "honda-keihin-h8c" in {e["id"] for e in tune_readiness.readiness_report()["container_editors"]}
