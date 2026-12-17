"""Tests for the clean-room Honda Keihin M16C/R8C (48/64/96 KiB) offline editor."""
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
from guzzionboard import honda_keihin_m16c as m16c
from guzzionboard import honda_keihin_m16c_tune as m16ct
from guzzionboard import tune_readiness
from guzzionboard.__main__ import main as cli_main
from guzzionboard.maps import XdfFile
from guzzionboard.server import Api


def _make_synthetic(
    code_rev: str = "kwwm404",
    *,
    fuel_val: int = 2400,
    ign_val: int = 90,
    rev_rpm: tuple[int, int] = (9050, 9250),
    aux_active: bool = True,
    boot_bypass: int = 0x00,
) -> bytes:
    rev = next(r for r in m16c.REVISIONS if r.code_rev == code_rev)
    buf = bytearray(b"\x00" * rev.flash_size)
    if rev.hdr_offset == 0x7600:
        buf[0x75F8:0x7600] = b"\xff" * 8
    buf[rev.hdr_offset + 1 : rev.hdr_offset + 9] = rev.sw_id_raw
    buf[rev.boot_bypass_offset] = boot_bypass
    buf[rev.boot_csum_xref : rev.boot_csum_xref + len(m16c.BOOT_CSUM_OPCODE)] = (
        m16c.BOOT_CSUM_OPCODE
    )
    for ax in rev.axes:
        pat = rev.expected_eb4f(ax.address)
        buf[ax.xref : ax.xref + 8] = pat
        step = 5 if ax.elem_bytes == 1 else (300 if (ax.unit == "RPM" and not rev.rpm_q16) else 1000 if ax.unit == "RPM" else 20)
        vals = [step * (i + 1) for i in range(ax.count)]
        if not ax.strict:
            vals[-3:] = [vals[-4]] * 3
        struct.pack_into(f"<{ax.count}{'B' if ax.elem_bytes == 1 else 'H'}", buf, ax.address, *vals)
    for spec in rev.maps:
        if spec.category in m16c.INLINE_REV_CATEGORIES:
            o = spec.z_address
            buf[o - 2 : o] = b"\x75\xc1"
            buf[o + 2 : o + 6] = b"\x7e\xbf\x10\x20"
            buf[o + 6 : o + 10] = bytes([spec.jcc_byte, 0x05, 0x75, 0xC1])
            if spec.category == "rev_limit_aux" and not aux_active:
                rr, cr = 65534, 65535
            else:
                rr = int(round(rev_rpm[0] * 65536.0 / 18000.0)) if rev.rpm_q16 else rev_rpm[0]
                cr = int(round(rev_rpm[1] * 65536.0 / 18000.0)) if rev.rpm_q16 else rev_rpm[1]
            assert spec.second_address is not None
            if spec.first_is_cut:
                struct.pack_into("<H", buf, o, cr)
                struct.pack_into("<H", buf, spec.second_address, rr)
            else:
                struct.pack_into("<H", buf, o, rr)
                struct.pack_into("<H", buf, spec.second_address, cr)
        else:
            buf[spec.xref : spec.xref + 8] = rev.expected_eb4f(spec.z_address)
            if spec.category in m16c.SCALE_CATEGORIES:
                struct.pack_into(f"<{spec.cells}H", buf, spec.z_address, *([fuel_val] * spec.cells))
            else:
                buf[spec.z_address : spec.z_address + spec.cells] = bytes([ign_val] * spec.cells)
    pad = rev.boot_end - 1
    buf[pad] = 0
    buf[pad] = (-sum(buf[rev.boot_start : rev.boot_end])) & 0xFF
    return eic.repair_honda_keihin(bytes(buf))


def test_registry_invariants_and_disjoint_spans():
    assert len(m16c.REVISIONS) == 15
    assert len(m16c.PROFILES) == 30
    for rev in m16c.REVISIONS:
        used: set[int] = set()
        boot_span = set(range(rev.boot_start, rev.boot_end))
        for ax in rev.axes:
            s = set(range(ax.address, ax.address + ax.count * ax.elem_bytes))
            assert not (s & used) and not (s & boot_span)
            used |= s
        for spec in rev.maps:
            if spec.category in m16c.INLINE_REV_CATEGORIES:
                assert spec.second_address is not None
                s = set(range(spec.z_address - 2, spec.second_address + 2))
                assert not (s & boot_span)
                used |= s
            else:
                s = set(range(spec.z_address, spec.z_address + spec.byte_size))
                assert not (s & used) and not (s & boot_span)
                used |= s


@pytest.mark.parametrize("rev", [r.code_rev for r in m16c.REVISIONS])
def test_all_twelve_revisions_verify_edit_and_xdf(rev: str):
    raw = _make_synthetic(rev)
    rep = m16c.verify_image(raw)
    assert rep.ok and rep.boot_ok and rep.app_ok and rep.editable
    info = m16c.inspect_image(raw, f"/tmp/{rev}.bin", map_name="fuel_tps")
    assert "Honda Keihin M16C/R8C" in m16c.format_report(info)
    assert m16c.apply_edits(raw, []).output_bytes == raw

    edits = [
        {"kind": "scale", "map": "fuel_tps", "pct": 2.5},
        {"kind": "rev_limit", "map": "rev_limit_ign", "resume_rpm": 9500, "cut_rpm": 9700},
        {"kind": "rev_limit", "map": "rev_limit_fuel", "resume_rpm": 9500, "cut_rpm": 9700},
    ]
    res = m16c.apply_edits(raw, edits)
    assert m16c.verify_image(res.output_bytes).ok
    # Confirm intervening 7e bf opcode bytes untouched
    rspec = next(r for r in m16c.REVISIONS if r.code_rev == rev)
    rf = rspec.map_by_name["rev_limit_fuel"]
    assert res.output_bytes[rf.z_address + 2 : rf.z_address + 10] == raw[rf.z_address + 2 : rf.z_address + 10]

    xml = m16c.export_xdf(res.output_bytes)
    root = ET.fromstring(xml)
    exp_tbl = sum(1 for m in rspec.maps if m.category not in m16c.INLINE_REV_CATEGORIES)
    exp_c = 6 if rev == "kwwm404" else 4
    assert len(root.findall("XDFTABLE")) == exp_tbl
    assert len(root.findall("XDFCONSTANT")) == exp_c
    assert len(XdfFile.from_string(xml).tables) == exp_tbl


def test_fail_closed_aux_disabled_and_bounds():
    raw = _make_synthetic("kwwm404", aux_active=False)
    assert len(ET.fromstring(m16c.export_xdf(raw)).findall("XDFCONSTANT")) == 4
    with pytest.raises(m16c.HondaKeihinM16cError, match="disabled"):
        m16c.apply_edits(
            raw, [{"kind": "rev_limit", "map": "rev_limit_fuel_aux", "resume_rpm": 9000, "cut_rpm": 9200}]
        )

    assert not m16c.verify_image(raw[:-1]).ok
    assert not m16c.verify_image(_make_synthetic("kwwm404", boot_bypass=1)).repairable

    bad_boot = bytearray(raw)
    bad_boot[0xA100] ^= 1
    assert not m16c.verify_image(bytes(bad_boot)).repairable

    bad_boot64 = bytearray(_make_synthetic("k03s203"))
    bad_boot64[0x6100] ^= 1
    assert not m16c.verify_image(bytes(bad_boot64)).repairable

    stale = bytearray(raw)
    stale[0x7600] ^= 0x33
    assert m16c.verify_image(bytes(stale)).repairable
    with pytest.raises(m16c.HondaKeihinM16cError):
        m16c.apply_edits(bytes(stale), [])
    assert m16c.apply_edits(bytes(stale), [], allow_checksum_repair=True).output_bytes == raw

    with pytest.raises(m16c.HondaKeihinM16cError):
        m16c.apply_edits(raw, [{"kind": "offset", "map": "ign_main", "delta_raw": 13}])


def test_cli_api_and_readiness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys):
    monkeypatch.setenv("GUZZIONBOARD_DATA_DIR", str(tmp_path / "data"))
    src = tmp_path / "38770-K26-B13.bin"
    raw = _make_synthetic("k03s203")
    src.write_bytes(raw)
    src_sha = hashlib.sha256(raw).hexdigest()

    assert cli_main(["honda-keihin-m16c", "verify", str(src)]) == 0
    assert cli_main(["honda-keihin-m16c", "inspect", str(src), "--text"]) == 0
    capsys.readouterr()
    edits = [{"kind": "offset", "map": "ign_main", "delta_raw": -2}]
    out_bin, out_man, out_xdf = tmp_path / "o.bin", tmp_path / "o.json", tmp_path / "o.xdf"
    assert cli_main([
        "honda-keihin-m16c", "build", str(src), "--edits", json.dumps(edits),
        "--out", str(out_bin), "--manifest", str(out_man),
    ]) == 0
    assert cli_main(["honda-keihin-m16c", "export-xdf", str(src), "--out", str(out_xdf)]) == 0

    api = Api.__new__(Api)
    st, prev = api.post_tools_honda_keihin_m16c({"action": "preview", "path": str(src), "edits": edits})
    assert st == 200 and not prev["writes_file"]
    st2, built = api.post_tools_honda_keihin_m16c({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": src_sha, "expected_output_sha256": prev["output_sha256"],
        "confirm": m16ct.CONFIRM_BUILD,
    })
    assert st2 == 200 and built["writes_file"]
    if os.name == "posix":
        assert stat.S_IMODE(Path(built["output_path"]).stat().st_mode) == 0o600
    assert "honda-keihin-m16c" in {e["id"] for e in tune_readiness.readiness_report()["container_editors"]}
