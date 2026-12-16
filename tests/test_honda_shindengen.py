"""Synthetic tests for Honda Shindengen ACG V850/RH850 offline tooling."""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

import pytest

from guzzionboard import ecu_image_checksums as cs
from guzzionboard import honda_shindengen as hs
from guzzionboard import honda_shindengen_tune as hst
from guzzionboard import (
    maps,
    server,
    tune_readiness,
)
from guzzionboard.__main__ import main as cli_main


def _build_synthetic(
    part_number: str = "30400-K1A-N01",
    *,
    ecmid_override: str | None = None,
    slot_override: int | None = None,
    extra_slot_at: int | None = None,
    bypass_byte: int = 0x00,
    corrupt_checksum: bool = False,
    break_code_ref: bool = False,
) -> bytes:
    prof = hs.PROFILES[part_number]
    buf = bytearray(b"\xFF" * prof.flash_size)
    # Reset vector jr32 targeting 0x0BB8 (inside boot)
    struct.pack_into("<Hi", buf, 0, hs.RESET_JR32_OPCODE, 0x0BB8)
    # Boot stamp
    stamp = prof.boot_stamp.encode("ascii")
    buf[prof.boot_stamp_offset : prof.boot_stamp_offset + len(stamp)] = stamp
    # Public 3-byte ECMID + 0x00 + opaque placeholder bytes (not real constants) + marker pair
    ecmid_bytes = bytes.fromhex((ecmid_override or prof.ecmid_hex)[:6])
    buf[prof.id_offset : prof.id_offset + 4] = ecmid_bytes + b"\x00"
    buf[prof.id_offset + 4 : prof.id_offset + 10] = b"\xDE\xAD\xBE\xEF\xCA\xFE"
    buf[prof.id_offset + 10 : prof.id_offset + 14] = hs.BANNER_MARKER
    buf[prof.id_offset + 22 : prof.id_offset + 26] = hs.BANNER_MARKER
    # App header & trailer
    struct.pack_into("<I", buf, hs.APP_MAGIC_OFFSET, hs.APP_MAGIC_VALUE)
    buf[hs.BYPASS_FLAG_OFFSET] = bypass_byte
    struct.pack_into("<I", buf, prof.flash_size - 4, hs.TRAILER_MAGIC_VALUE)

    # Shared TPS & RPM axes
    for i in range(prof.tps_count):
        struct.pack_into("<H", buf, prof.tps_address + i * 2, i * 25)
    for i in range(prof.rpm_count):
        rpm = 900 + min(i, 28) * 300
        struct.pack_into("<H", buf, prof.rpm_address + i * 2, rpm)

    def _put_mov(ref: int, target: int) -> None:
        struct.pack_into("<H", buf, ref - 2, hs.MOV_IMM32_OPCODE | 8)
        struct.pack_into("<I", buf, ref, target)

    _put_mov(prof.tps_code_ref, prof.tps_address)
    _put_mov(prof.rpm_code_ref, prof.rpm_address)

    for spec in prof.maps:
        if spec.code_ref is not None:
            _put_mov(
                spec.code_ref,
                spec.z_address + (2 if (break_code_ref and spec.name == "fuel_primary") else 0),
            )
        if spec.category == "rev_limit":
            struct.pack_into("<HH", buf, spec.z_address, 9100, 9200)
        elif spec.elem_bytes == 2:
            for i in range(spec.cells):
                struct.pack_into("<H", buf, spec.z_address + i * 2, 1000 + (i % 50) * 10)
        else:
            val = 128 if spec.category == "trim" else 90
            for i in range(spec.cells):
                buf[spec.z_address + i] = val

    def _write_anchor(slot: int, cal_rev: str) -> None:
        buf[slot - 2 : slot] = b"\x00\x00"
        struct.pack_into("<I", buf, slot, 0)
        buf[slot + 4 : slot + 6] = b"\xd0\x07"
        struct.pack_into("<H", buf, slot + 6, 125)
        struct.pack_into("<HH", buf, slot + 8, 1042, 2084)
        struct.pack_into("<H", buf, slot + 12, 5298)
        buf[slot + 14 : slot + 16] = b"\x01\x00"
        struct.pack_into("<H", buf, slot + 16, 12500)
        buf[slot + 18 : slot + 24] = b"\x11\x22\x33\x44\x55\x66"
        buf[slot + 24 : slot + 26] = bytes.fromhex(cal_rev)
        buf[slot + 26 : slot + 28] = b"\xee\x00"

    slot = slot_override if slot_override is not None else prof.checksum_offset
    _write_anchor(slot, prof.cal_rev_hex)
    if extra_slot_at is not None:
        _write_anchor(extra_slot_at, "0F01")

    if not corrupt_checksum and extra_slot_at is None:
        s = hs.sum32le(buf)
        struct.pack_into("<I", buf, slot, (-s) & 0xFFFFFFFF)
    elif corrupt_checksum:
        struct.pack_into("<I", buf, slot, 0x12345678)
        if hs.sum32le(buf) == 0:
            struct.pack_into("<I", buf, slot, 0x12345679)
    return bytes(buf)


@pytest.mark.parametrize("part", sorted(hs.PROFILES))
def test_all_six_profiles_verify_edit_and_export_xdf(part: str) -> None:
    raw = _build_synthetic(part)
    rep = hs.verify_image(raw)
    assert rep.ok and rep.layout_ok and rep.checksum_ok and rep.repairable and rep.editable
    assert rep.ecu_id == part
    assert rep.profile is not None

    # Disambiguate N11 vs N12 cleanly
    if part == "30400-K1A-N12":
        assert rep.cal_rev == "0F02"
    elif part == "30400-K1A-N11":
        assert rep.cal_rev == "0F01"

    # Inspect omits opaque placeholder constants
    info = hs.inspect_image(raw, map_name="fuel_primary")
    assert info["selected_map"] is not None
    dumped = json.dumps(info).lower()
    assert "deadbeefcafe" not in dumped
    assert "112233445566" not in dumped
    assert hs.format_report(info).startswith("File:")

    # Bounded edit + checksum repair + re-verify
    res = hs.apply_edits(
        raw,
        [
            {"kind": "scale", "map": "fuel_primary", "pct": 2.5},
            {"kind": "offset", "map": "ignition_primary", "delta_raw": -2},
            {"kind": "cell", "map": "fuel_secondary", "row": 0, "col": 0, "raw": 1050},
            {"kind": "rev_limit", "resume_rpm": 9500, "cut_rpm": 9700},
        ],
    )
    assert res.checksum_updated
    assert res.bootloader_preserved
    assert res.output_bytes[: hs.BOOT_END] == raw[: hs.BOOT_END]
    assert hs.verify_image(res.output_bytes).ok
    assert hs.sum32le(res.output_bytes) == 0

    # XDF export parses and renders with guzzionboard.maps
    for all_maps in (False, True):
        xml_text = hs.export_xdf(raw, all_maps=all_maps)
        xdf = maps.XdfFile.from_string(xml_text)
        rendered = xdf.render(raw)
        expected_n = sum(1 for m in rep.profile.maps if all_maps or m.compact)
        assert len(rendered["tables"]) == expected_n
        # Every table (including 1xN vectors like rev_limit_primary and fallback curves)
        # must resolve to contiguous, non-overlapping byte addresses.
        spec_by_name = {m.name: m for m in rep.profile.maps}
        for tbl in xdf.tables:
            emb = tbl.embedded
            assert emb is not None
            pos = [p for p, _ in emb.positions(emb.address)]
            eb = emb.size_bits // 8
            n = emb.rows * emb.cols
            assert len(set(pos)) == n, f"{part}/{tbl.title}: overlapping offsets"
            assert max(pos) - min(pos) == (n - 1) * eb, (
                f"{part}/{tbl.title}: non-contiguous span {max(pos) - min(pos)} != {(n - 1) * eb}"
            )
            if tbl.title == "rev_limit_primary":
                sp = spec_by_name[tbl.title]
                expected_vals = [
                    float(struct.unpack_from("<H", raw, sp.z_address + i * 2)[0])
                    for i in range(sp.cols)
                ]
                assert tbl.values(raw, emb.address, little_endian=True) == [expected_vals]


def test_refuses_bypass_flag_ambiguous_slot_and_bad_refs() -> None:
    # Non-zero bypass byte 0x10004
    byp = _build_synthetic("30400-K1A-N01", bypass_byte=0x01)
    rep = hs.verify_image(byp)
    assert not rep.ok and not rep.repairable and not rep.editable
    with pytest.raises(hs.HondaShindengenError, match="bypass"):
        hs.repair_checksum(byp)

    # Ambiguous slot anchor
    amb = _build_synthetic("30400-K97G-N01", extra_slot_at=0x37000)
    rep_a = hs.verify_image(amb)
    assert not rep_a.ok and not rep_a.repairable
    assert rep_a.checksum is not None and rep_a.checksum["slot_candidates"] == 2
    with pytest.raises(hs.HondaShindengenError, match="unique"):
        hs.repair_checksum(amb)

    # Broken mov imm32 code pointer blocks editing but stays checksum-repairable
    bad_ref = _build_synthetic("30400-K60R-B71", break_code_ref=True)
    rep_r = hs.verify_image(bad_ref)
    assert not rep_r.ok and not rep_r.editable and rep_r.checksum_ok
    with pytest.raises(hs.HondaShindengenError, match="editing refused"):
        hs.apply_edits(bad_ref, [{"kind": "scale", "map": "fuel_primary", "pct": 1.0}])

    # Unregistered ECMID is checksum-only (editing refused, repair allowed)
    unk = _build_synthetic("30400-K1A-N01", ecmid_override="0103FF0000", corrupt_checksum=True)
    rep_u = hs.verify_image(unk)
    assert not rep_u.ok and not rep_u.editable and rep_u.repairable
    fixed = hs.repair_checksum(unk)
    assert hs.verify_image(fixed).checksum_ok
    with pytest.raises(hs.HondaShindengenError, match="editing refused"):
        hs.apply_edits(
            unk,
            [{"kind": "scale", "map": "fuel_primary", "pct": 1.0}],
            allow_checksum_repair=True,
        )

    # Wrong size / blank / Keihin PPC BAM ignored
    assert hs.checksum_record(b"\xFF" * 0x10000) is None
    assert hs.checksum_record(b"\xFF" * 0x40000) is None
    bam = bytearray(b"\xFF" * 0x40000)
    bam[0:4] = b"\x00\x5a\x00\x5a"
    assert hs.checksum_record(bytes(bam)) is None


def test_edit_bounds_and_rev_limit_invariants() -> None:
    raw = _build_synthetic("30400-K1A-N01")
    for bad in (
        [{"kind": "scale", "map": "fuel_primary", "pct": 20.0}],
        [{"kind": "scale", "map": "ignition_primary", "pct": 1.0}],
        [{"kind": "offset", "map": "fuel_primary", "delta_raw": 1}],
        [{"kind": "offset", "map": "ignition_primary", "delta_raw": 25}],
        [{"kind": "cell", "map": "rev_limit_primary", "row": 0, "col": 0, "raw": 9200}],
        [{"kind": "rev_limit", "resume_rpm": 9500, "cut_rpm": 9500}],
        [{"kind": "rev_limit", "resume_rpm": 9500, "cut_rpm": 9520}],
        [{"kind": "rev_limit", "resume_rpm": 12000, "cut_rpm": 12200}],
        [{"kind": "scale", "map": "fuel_primary", "pct": 1.0}, {"kind": "cell", "map": "fuel_primary", "row": 0, "col": 0, "raw": 1005}],
    ):
        with pytest.raises(hs.HondaShindengenError):
            hs.apply_edits(raw, bad)


def test_checksum_registry_and_proposals_guards() -> None:
    assert "honda_shindengen" in cs.VERIFIERS
    assert "honda_shindengen" in cs.REPAIRERS
    assert "honda_shindengen" in cs.ALGORITHM_METADATA

    raw = _build_synthetic("30400-K97G-N31")
    matched = [name for name, fn in cs.VERIFIERS.items() if fn(raw)]
    assert matched == ["honda_shindengen"]
    all_v = cs.verify_image(raw)
    assert all_v["honda_shindengen"]["ok"] is True

    # Normal calibration edit produces a single verified proposal
    cand = bytearray(raw)
    cand[0x196BC] ^= 0x01
    props = cs.proposals(raw, bytes(cand))
    assert [p["family"] for p in props] == ["honda_shindengen"]
    assert props[0]["byte_changes"][0]["offset_int"] == 0x1C354

    # Bootloader edit (< 0x10000), bypass flag (0x10004), or trailer magic refuses proposal
    for off in (0x01234, 0x10004, len(raw) - 4):
        bad = bytearray(raw)
        bad[off] ^= 0x01
        assert [p for p in cs.proposals(raw, bytes(bad)) if p["family"] == "honda_shindengen"] == []


def test_api_cli_and_readiness_integration(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GUZZIONBOARD_DATA_DIR", str(tmp_path / "data"))
    src = tmp_path / "beat.bin"
    raw = _build_synthetic("30400-K1A-N12")
    src.write_bytes(raw)
    src_sha = hashlib.sha256(raw).hexdigest()

    api = server.Api.__new__(server.Api)
    code, v = api.post_tools_honda_shindengen({"action": "verify", "path": str(src)})
    assert code == 200 and v["verification"]["ok"] and v["verification"]["ecu_id"] == "30400-K1A-N12"

    edits = [{"kind": "rev_limit", "resume_rpm": 9300, "cut_rpm": 9500}]
    code, prev = api.post_tools_honda_shindengen(
        {"action": "preview", "path": str(src), "edits": edits, "expected_source_sha256": src_sha}
    )
    assert code == 200 and prev["changed_cells"] == 2 and prev["writes_file"] is False

    # Wrong confirm fails
    code, _ = api.post_tools_honda_shindengen(
        {
            "action": "build",
            "path": str(src),
            "edits": edits,
            "expected_source_sha256": src_sha,
            "expected_output_sha256": prev["output_sha256"],
            "confirm": "NO",
        }
    )
    assert code == 400

    # Correct confirm writes .bin + .json manifest
    code, built = api.post_tools_honda_shindengen(
        {
            "action": "build",
            "path": str(src),
            "edits": edits,
            "expected_source_sha256": src_sha,
            "expected_output_sha256": prev["output_sha256"],
            "confirm": hst.CONFIRM_BUILD,
        }
    )
    assert code == 200 and Path(built["output_path"]).is_file() and Path(built["manifest_path"]).is_file()
    assert hs.verify_image(Path(built["output_path"]).read_bytes()).ok

    # CLI verify + build + export-xdf
    assert cli_main(["honda-shindengen", "verify", str(src)]) == 0
    out_xdf = tmp_path / "k1a.xdf"
    assert cli_main(["honda-shindengen", "export-xdf", str(src), "--out", str(out_xdf)]) == 0
    assert out_xdf.is_file()

    # Readiness report exposes honda-shindengen under container_editors
    editors = {e["id"]: e for e in tune_readiness.readiness_report()["container_editors"]}
    assert "honda-shindengen" in editors
    assert editors["honda-shindengen"]["editable_map_ids"] == 6
    assert editors["honda-shindengen"]["flash_supported"] is False
