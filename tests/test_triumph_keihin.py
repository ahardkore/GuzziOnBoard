"""Triumph Keihin TuneECU .hex — codec, checksum, edit, XDF, CLI, API, and readiness tests."""
from __future__ import annotations

import hashlib
import json
import os
import stat
import struct
from pathlib import Path

import pytest

from guzzionboard import __main__ as cli_main
from guzzionboard import ecu_image_checksums as cs
from guzzionboard import maps, resources, server, tune_readiness
from guzzionboard.triumph_keihin_tune import CONFIRM_BUILD
from guzzionboard.workstation import Workstation
from guzzionboard.xdfs.triumph import triumph_keihin as tk
from guzzionboard.xdfs.triumph.triumph_keihin import NOT_CLAIMED, decrypt, encrypt, read_image

ROOT = Path(__file__).resolve().parent.parent
IMAGE = ROOT / "guzzionboard/xdfs/triumph/20207Map.hex"


@pytest.fixture(scope="module")
def raw_20207() -> bytes:
    data = IMAGE.read_bytes()
    assert hashlib.sha256(data).hexdigest() == tk.BUNDLED_BINARY_SHA256
    return data


@pytest.fixture(scope="module")
def image(raw_20207: bytes) -> tk.Image:
    return read_image(raw_20207, IMAGE.name)


def _mutate_plain(raw: bytes, fn) -> bytes:
    plain = bytearray(decrypt(raw))
    fn(plain)
    return encrypt(bytes(plain))


def _with_cal_end_trailer(raw: bytes) -> bytes:
    c = tk.parse_container(raw)
    rep = tk.verify_checksums(c)
    assert c.trailer_offset is not None and rep.trailer_expected_cal_end is not None

    def _patch(p: bytearray) -> None:
        struct.pack_into("<II", p, c.trailer_offset, *rep.trailer_expected_cal_end)

    return _mutate_plain(raw, _patch)


def _mutate_cal_cell_no_checksum(raw: bytes, ecu_addr: int, new_raw: int) -> bytes:
    c = tk.parse_container(raw)
    f_off = c.file_offset_for(ecu_addr, 2)
    assert f_off is not None

    def _patch(p: bytearray) -> None:
        struct.pack_into(">H", p, f_off, new_raw)

    return _mutate_plain(raw, _patch)


def _retag_ident(raw: bytes, new_ident: int, *, fix_ebloc: bool = False, hdr_type: int = 103) -> bytes:
    """Clone 20207 container with another ident (optionally rewriting EBLOC & checksums)."""
    c = tk.parse_container(raw)
    memo = bytearray(c.memo)
    header = bytearray(c.header)
    header[0] = hdr_type
    struct.pack_into(">I", header, 20, new_ident)

    blocks = list(c.blocks)
    if fix_ebloc and new_ident in tk.MTYPE_TBLK:
        blocks = tk.block_pairs(tk.EBLOC[tk.MTYPE_TBLK[new_ident]])

    parts = [
        bytes(header),
        struct.pack("<H", len(c.description_bytes)),
        c.description_bytes,
        b"nfo",
        bytes((len(blocks),)),
    ]
    for a, ln in blocks:
        parts.append(struct.pack("<II", a, ln))
    for a, ln in blocks:
        parts.append(bytes(memo[a : a + ln]))
    fw_sum = sum(sum(memo[a : a + ln]) for a, ln in blocks if a < 0x50000) & 0xFFFFFFFF
    cal_sum = sum(sum(memo[a : a + ln]) for a, ln in blocks if a >= 0x50000) & 0xFFFFFFFF
    parts.append(struct.pack("<II", fw_sum, cal_sum))
    parts.append(c.trailing_suffix)
    return encrypt(b"".join(parts))


# --- core container, alignment, and tables ---------------------------------


def test_cipher_roundtrip_and_not_self_inverse(raw_20207: bytes):
    plain = decrypt(raw_20207)
    assert encrypt(plain) == raw_20207
    assert decrypt(plain) != raw_20207


def test_container_alignment_and_axes(raw_20207: bytes, image: tk.Image):
    c = tk.parse_container(raw_20207)
    assert c.size == 254923
    assert c.data_offset == 155
    assert c.ebloc_matches is True
    assert c.memo[0x40000] == 0xFF  # gaps are 0xFF-filled, not zero-filled
    assert c.memo[0x535B4] == 1
    assert c.trailing_suffix == b"\x00" * 8
    assert not c.has_nonzero_trim_table

    assert image.hdr_type == 103
    assert image.ident == 0x0203688F
    assert image.map_number == "20207"
    assert image.fw_number == "20203"
    assert image.eaddr_row == 25
    assert image.typ_t == 40
    assert image.valid_mod == 0
    assert image.edit_supported is True
    assert image.bundled_binary_verified is True
    assert image.hardware_tested is False

    # True 16-byte-aligned ECU flash addresses (fixing earlier +0x3D shift).
    assert image.tps_axis == 0x55528
    assert image.rpm_axis == 0x55550
    assert len(image.throttle) == 20 and image.throttle[0] == 0 and image.throttle[-1] == 1000
    assert image.throttle == sorted(image.throttle)
    assert len(image.rpm) == 32 and image.rpm[-1] == 14000
    assert len(image.map_axis) == 20 and image.map_axis[-1] == 1013
    assert len(image.irpm_axis) == 32 and image.irpm_axis[-1] == 14000


def test_fuel_load_ignition_afr_and_scalars(image: tk.Image):
    f1 = image.tables["F1"]
    assert f1.offset == 0x55590
    assert f1.value_range == (219, 6101)
    assert f1.monotone_rows() == 32
    assert len(f1.grid) == 32 and len(f1.grid[0]) == 20
    assert f1.grid[0][:5] == [324, 474, 634, 814, 960]

    for name, delta in (("F2", 0x500), ("F3", 0xA00)):
        copy = image.tables[name]
        assert copy.offset == f1.offset + delta
        assert copy.grid == f1.grid
        assert copy.verified and copy.editable

    for idx, name in enumerate(("L1", "L2", "L3")):
        tbl = image.tables[name]
        assert tbl.offset == 0x56990 + idx * 0x500
        assert tbl.x_axis_name == "MAP"
        assert tbl.value_range == (485, 6077)

    expected_labels = {"I1": "I (1st)", "I2": "I (2nd)", "I3": "I (3-6th)", "I4": "I (N)"}
    for k, name in enumerate(("I1", "I2", "I3", "I4")):
        ig = image.tables[name]
        assert ig.offset == 0x587D0 + k * 0x500
        assert ig.signed is True and ig.scale == 0.1 and ig.unit == "deg"
        assert ig.display_label == expected_labels[name]
        assert ig.x_axis_name == "TPS" and ig.y_axis_name == "iRPM"
        rowmax = [max(r) for r in ig.grid]
        peak = rowmax.index(max(rowmax))
        assert 20 <= peak <= 30
        assert ig.grid[-1][-1] < 0.85 * rowmax[peak]
        assert ig.grid[-1][0] >= 0.9 * rowmax[peak]

    afr = image.tables["AFR"]
    assert afr.offset == 0x5AFD0
    assert afr.scale == 0.01 and afr.unit == "AFR"
    assert afr.value_range == (1275, 1450)

    assert image.scalars["rev_limit"].offset == 0x5061C
    assert image.scalars["rev_limit"].raw == 13325
    assert image.scalars["thermo_fan"].offset == 0x5226E
    assert image.scalars["thermo_fan"].display_value == 103.0
    assert image.scalars["speedo_adjust"].offset == 0x533A2
    assert image.scalars["speedo_adjust"].raw == 3724
    assert image.scalars["speedo_adjust"].display_value == 0.0


def test_editable_ident_table_counts():
    assert len(tk.MTYPE_KEIHIN_META) == 545
    assert len(tk.EADDR_SPECS) == 23
    assert len(tk.EDITABLE_EADDR_ROWS) == 22
    editable = [
        k for k, (er, _) in tk.MTYPE_KEIHIN_META.items()
        if er in tk.EDITABLE_EADDR_ROWS and k != tk.EXCLUDED_IDENT_20256
    ]
    assert len(editable) == 543
    # Every admitted ID resolves through MTYPE_TBLK, EBLOC (non-zero lengths), and _EADDR_LAYOUTS.
    for ident in editable:
        er, _ = tk.MTYPE_KEIHIN_META[ident]
        assert er in tk._EADDR_LAYOUTS
        eb = tk.MTYPE_TBLK[ident]
        pairs = tk.block_pairs(tk.EBLOC[eb])
        assert pairs and all(ln > 0 for _, ln in pairs)
    # 2012 Daytona 675 map 20280 is eAddr[27] valid_mod=3 (now admitted via CHKMAP[2]).
    assert tk.MTYPE_KEIHIN_META[0x02809A65] == (27, 42)
    assert tk.EADDR_SPECS[27][2] == 3
    assert 0x02809A65 in editable
    # 14 Tune258 IDs added across eAddr 21, 30, 33.
    assert tk.MTYPE_KEIHIN_META[0x0832A011] == (21, 24)
    assert tk.MTYPE_KEIHIN_META[0x1062E5FC] == (30, 29)
    assert tk.MTYPE_KEIHIN_META[0x0915DE41] == (33, 75)


# --- checksums & refusals --------------------------------------------------


def test_verify_checksums_20207(raw_20207: bytes):
    rep = tk.verify_checksums(raw_20207)
    assert rep.ok is True
    assert rep.repair_supported is True
    assert rep.cal_computed == 0x10C3
    assert rep.cal_footer_stored == 0x10C3
    assert rep.header_cal_stored == 0x10C3
    assert rep.cal_marker == "aaaa"
    assert rep.fw_computed == 0x688F
    assert rep.fw_footer_stored == 0x688F
    assert rep.header_fw_stored == 0x688F
    assert rep.fw_ok is True
    assert rep.trailer_split == "cal_base"
    assert rep.trailer_stored == (0x016CD88F, 0x00289C69)
    assert rep.trailer_ok is True
    assert rep.hardware_tested is False


def test_repair_checksums_cal_base_and_cal_end(raw_20207: bytes):
    assert tk.repair_checksums(raw_20207) == raw_20207

    # Mutate F1[0][0] without touching checksums (cal_base split).
    dirty = _mutate_cal_cell_no_checksum(raw_20207, 0x55590, 330)
    assert tk.verify_checksums(dirty).ok is False
    fixed = tk.repair_checksums(dirty)
    rep = tk.verify_checksums(fixed)
    assert rep.ok is True and rep.trailer_split == "cal_base"

    # Must match apply_edits byte-for-byte.
    built = tk.apply_edits(raw_20207, [{"kind": "table", "name": "F1", "row": 0, "col": 0, "raw": 330}])
    assert fixed == built.output_bytes

    # Synthesize cal_end split (TuneECU 2.5.5 encodeHex) and ensure it is preserved.
    as_end = _with_cal_end_trailer(raw_20207)
    assert tk.verify_checksums(as_end).trailer_split == "cal_end"
    dirty_end = _mutate_cal_cell_no_checksum(as_end, 0x55590, 330)
    fixed_end = tk.repair_checksums(dirty_end)
    assert tk.verify_checksums(fixed_end).ok is True
    assert tk.verify_checksums(fixed_end).trailer_split == "cal_end"


def test_repair_refuses_corrupt_firmware_and_markers(raw_20207: bytes):
    c = tk.parse_container(raw_20207)

    # Corrupt firmware byte
    fw_off = c.file_offset_for(0x6010, 1)
    assert fw_off is not None
    bad_fw = _mutate_plain(raw_20207, lambda p: p.__setitem__(fw_off, p[fw_off] ^ 0xFF))
    assert tk.verify_checksums(bad_fw).fw_ok is False
    with pytest.raises(ValueError, match="firmware"):
        tk.repair_checksums(bad_fw)

    # Corrupt calibration 0xAAAA marker
    mk_off = c.file_offset_for(0x5FFFC, 2)
    assert mk_off is not None
    bad_mk = _mutate_plain(raw_20207, lambda p: p.__setitem__(mk_off, 0x00))
    with pytest.raises(ValueError, match="marker"):
        tk.repair_checksums(bad_mk)

    # Non-zero >=12,292-byte trim suffix
    with_trim = encrypt(decrypt(raw_20207) + b"\x01" + b"\x00" * 12291)
    assert tk.parse_container(with_trim).has_nonzero_trim_table is True
    with pytest.raises(ValueError, match="trim"):
        tk.repair_checksums(with_trim)

    # Ambiguous corrupted trailer (neither fw_sum matches nor sum_b==0)
    assert c.trailer_offset is not None
    bad_tr = _mutate_plain(
        raw_20207, lambda p: struct.pack_into("<II", p, c.trailer_offset, 0xDEADBEEF, 0x12345678)
    )
    with pytest.raises(ValueError, match="trailer split"):
        tk.repair_checksums(bad_tr)


@pytest.mark.parametrize(
    "ident,hdr,expected_substr",
    [
        (0x02561954, 103, "20256Map"),   # eAddr[39], vm=4 (excluded)
        (0x0005EC9D, 103, "non-uniform"),  # eAddr[29], typT=62 race kit
        (0x01010101, 103, "unknown"),    # unknown ident
        (0x0203688F, 97, "header type"), # KTM Keihin
    ],
)
def test_repair_refuses_excluded_map_families(raw_20207: bytes, ident: int, hdr: int, expected_substr: str):
    cloned = _retag_ident(raw_20207, ident, hdr_type=hdr)
    rep = tk.verify_checksums(cloned)
    assert rep.repair_supported is False
    assert rep.ok is False
    assert expected_substr in rep.repair_blocked_reason
    with pytest.raises(ValueError, match=expected_substr):
        tk.repair_checksums(cloned)


def test_repair_refuses_eaddr29_and_ebloc_mismatch(raw_20207: bytes):
    id_29 = next(k for k, (er, _) in tk.MTYPE_KEIHIN_META.items() if er == 29)
    assert "non-uniform" in tk.verify_checksums(_retag_ident(raw_20207, id_29)).repair_blocked_reason

    # Mismatched EBLOC for an otherwise editable ident (eAddr[16] or eAddr[27] on 20207's blocks)
    id_30k = next(k for k, (er, _) in tk.MTYPE_KEIHIN_META.items() if er == 16)
    assert "EBLOC" in tk.verify_checksums(_retag_ident(raw_20207, id_30k)).repair_blocked_reason
    assert "EBLOC" in tk.verify_checksums(_retag_ident(raw_20207, 0x02809A65)).repair_blocked_reason
    if tk.MTYPE_TBLK[0x04319CC5] != tk.MTYPE_TBLK[0x0203688F]:
        assert "EBLOC" in tk.verify_checksums(_retag_ident(raw_20207, 0x04319CC5)).repair_blocked_reason


def test_wrong_and_truncated_containers(raw_20207: bytes):
    with pytest.raises(ValueError, match="magic"):
        read_image(b"\x00" * 512)
    with pytest.raises(ValueError, match="109"):
        read_image(_retag_ident(raw_20207, 0x0203688F, hdr_type=109))
    with pytest.raises(ValueError, match="20256Map"):
        read_image(_retag_ident(raw_20207, 0x02561954, hdr_type=97))
    for size in (0, 3, 23, 254000):
        with pytest.raises(ValueError):
            read_image(raw_20207[:size])
    # Truncated trailer (4 bytes after data_end)
    c = tk.parse_container(raw_20207)
    trunc_trailer = encrypt(decrypt(raw_20207)[: c.data_end + 4])
    with pytest.raises(ValueError, match="trailer"):
        tk.parse_container(trunc_trailer)


# --- apply_edits -----------------------------------------------------------


def test_apply_edits_roundtrip_and_isolation(raw_20207: bytes):
    noop = tk.apply_edits(raw_20207, [{"kind": "scalar", "name": "rev_limit", "raw": 13325}])
    assert noop.byte_identical_to_source is True
    assert noop.output_bytes == raw_20207
    assert noop.changes == ()

    edits = [
        {"kind": "table", "name": "F1", "row": 0, "col": 0, "raw": 350},
        {"kind": "table", "name": "I1", "row": 0, "col": 0, "raw": -25},
        {"kind": "table", "name": "AFR", "row": 5, "col": 10, "raw": 1320},
        {"kind": "scalar", "name": "rev_limit", "raw": 13500},
        {"kind": "scalar", "name": "thermo_fan", "raw": 980},
        {"kind": "scalar", "name": "speedo_adjust", "raw": 3800},
    ]
    res = tk.apply_edits(raw_20207, edits, expected_source_sha256=tk.BUNDLED_BINARY_SHA256)
    assert len(res.changes) == 6
    assert res.checksums_after.ok is True
    assert res.flash_ready is False and res.hardware_tested is False

    img = read_image(res.output_bytes)
    assert img.tables["F1"].grid[0][0] == 350
    assert img.tables["I1"].grid[0][0] == -25
    assert img.tables["AFR"].grid[5][10] == 1320
    assert img.scalars["rev_limit"].raw == 13500
    assert img.scalars["thermo_fan"].display_value == 98.0
    assert img.scalars["speedo_adjust"].raw == 3800

    # Firmware, 0x535B4, and axes remain untouched.
    c0 = tk.parse_container(raw_20207)
    c1 = tk.parse_container(res.output_bytes)
    assert c0.memo[:0x50000] == c1.memo[:0x50000]
    assert c0.memo[0x535B4] == c1.memo[0x535B4] == 1
    assert c0.memo[0x55500:0x55590] == c1.memo[0x55500:0x55590]


@pytest.mark.parametrize(
    "bad_edit",
    [
        {"kind": "table", "name": "NOPE", "row": 0, "col": 0, "raw": 1},
        {"kind": "table", "name": "F1", "row": 32, "col": 0, "raw": 1},
        {"kind": "table", "name": "F1", "row": 0, "col": 0, "raw": -1},
        {"kind": "table", "name": "F1", "row": 0, "col": 0, "raw": 65536},
        {"kind": "table", "name": "I1", "row": 0, "col": 0, "raw": -32769},
        {"kind": "table", "name": "F1", "row": True, "col": 0, "raw": 1},
        {"kind": "table", "name": "F1", "row": 0, "col": 0, "raw": 1.5},
        {"kind": "table", "name": "F1", "row": 0, "col": 0, "raw": 1, "extra": 2},
        {"kind": "scalar", "name": "speedo_adjust", "raw": 0},
        {"kind": "scalar", "name": "unknown", "raw": 1},
        {"kind": "axis", "name": "TPS", "raw": 1},
    ],
)
def test_apply_edits_rejects_invalid_inputs(raw_20207: bytes, bad_edit: dict):
    with pytest.raises(ValueError):
        tk.apply_edits(raw_20207, [bad_edit])


def test_apply_edits_rejects_duplicates_and_bad_sha(raw_20207: bytes):
    with pytest.raises(ValueError, match="duplicate"):
        tk.apply_edits(
            raw_20207,
            [
                {"kind": "scalar", "name": "rev_limit", "raw": 13400},
                {"kind": "scalar", "name": "rev_limit", "raw": 13500},
            ],
        )
    with pytest.raises(ValueError, match="SHA-256"):
        tk.apply_edits(raw_20207, [], expected_source_sha256="0" * 64)
    dirty = _mutate_cal_cell_no_checksum(raw_20207, 0x55590, 330)
    with pytest.raises(ValueError, match="checksum"):
        tk.apply_edits(dirty, [])


# --- XDF export ------------------------------------------------------------


def test_export_calibration_xdf_roundtrips_through_maps(raw_20207: bytes):
    built = tk.apply_edits(raw_20207, [{"kind": "table", "name": "I1", "row": 0, "col": 0, "raw": -25}])
    xdf_xml, cal_bin = tk.export_calibration_xdf(built.output_bytes)
    assert len(cal_bin) == 0x10000
    xf = maps.XdfFile.from_string(xdf_xml)
    assert len(xf.tables) == 11
    assert len(xf.constants) == 3
    rendered = xf.render(cal_bin)
    assert rendered["errors"] == []
    by_title = {t["title"]: t for t in rendered["tables"]}
    assert by_title["F1"]["values"][0][:5] == [324.0, 474.0, 634.0, 814.0, 960.0]
    assert by_title["AFR"]["values"][0][0] == 14.5
    assert by_title["I1 - I (1st)"]["values"][0][0] == -2.5
    consts = {c["title"]: c["value"] for c in rendered["constants"]}
    assert consts == {"Rev Limit": 13325.0, "Thermo Fan": 103.0, "Speedo Adjust": 3724.0}


# --- ecu_image_checksums integration ---------------------------------------


def test_ecu_image_checksums_registry_and_proposals(raw_20207: bytes):
    assert "triumph_keihin_hex" in cs.VERIFIERS
    assert "triumph_keihin_hex" in cs.REPAIRERS
    assert "triumph_keihin_hex" in cs.ALGORITHM_METADATA
    assert cs.verify_triumph_keihin_hex(b"\x00" * 1024) == []

    matches = cs.inspect_and_propose(raw_20207, algorithm="auto")
    th = [m for m in matches if m["family"] == "triumph_keihin_hex"]
    assert len(th) == 1
    assert th[0]["ok"] is True
    assert th[0]["coordinate_space"] == "decrypted-container"
    assert "OpenShimFTDI" in th[0]["source"]

    dirty = _mutate_cal_cell_no_checksum(raw_20207, 0x55590, 330)
    props = [p for p in cs.proposals(raw_20207, dirty) if p["family"] == "triumph_keihin_hex"]
    assert len(props) == 1
    assert props[0]["coordinate_space"] == "decrypted-container"
    expected_sha = tk.apply_edits(
        raw_20207, [{"kind": "table", "name": "F1", "row": 0, "col": 0, "raw": 330}]
    ).output_sha256
    assert props[0]["output_sha256"] == expected_sha
    assert len(props[0]["byte_changes"]) == 3  # header[14:16], cal footer, trailer

    # Directly editing header[14:16] checksum byte is excluded from proposals.
    dirty_hdr = _mutate_plain(raw_20207, lambda p: p.__setitem__(14, p[14] ^ 0x01))
    assert not [p for p in cs.proposals(raw_20207, dirty_hdr) if p["family"] == "triumph_keihin_hex"]


# --- HTTP API & CLI & readiness --------------------------------------------


def test_http_api_triumph_hex_and_ecu_checksum(tmp_path: Path, raw_20207: bytes, monkeypatch):
    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    src = tmp_path / "20207Map.hex"
    src.write_bytes(raw_20207)
    api = server.Api(Workstation())

    # Reject unknown fields and relative paths.
    assert api.post_tools_triumph_hex({"action": "inspect", "path": str(src), "write": True})[0] == 400
    assert api.post_tools_triumph_hex({"action": "inspect", "path": "relative.hex"})[0] == 400

    # Reject symlinks.
    link = tmp_path / "link.hex"
    link.symlink_to(src)
    assert api.post_tools_triumph_hex({"action": "inspect", "path": str(link)})[0] == 400

    # Inspect + verify.
    code, body = api.post_tools_triumph_hex({"action": "inspect", "path": str(src), "table": "F1"})
    assert code == 200 and body["map_number"] == "20207" and body["writes_file"] is False
    assert len(body["tables"]["F1"]["grid"]) == 32
    code, vbody = api.post_tools_triumph_hex({"action": "verify", "path": str(src)})
    assert code == 200 and vbody["checksums"]["ok"] is True

    # Preview + gated build export.
    edits = [{"kind": "scalar", "name": "rev_limit", "raw": 13500}]
    code, prev = api.post_tools_triumph_hex({"action": "preview", "path": str(src), "edits": edits})
    assert code == 200 and prev["writes_file"] is False and prev["change_count"] == 1

    # Wrong confirm or wrong output hash rejected.
    assert api.post_tools_triumph_hex({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": prev["source_sha256"],
        "expected_output_sha256": prev["output_sha256"],
        "confirm": "WRONG",
    })[0] == 400
    assert api.post_tools_triumph_hex({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": prev["source_sha256"],
        "expected_output_sha256": "f" * 64,
        "confirm": CONFIRM_BUILD,
    })[0] == 400

    code, built = api.post_tools_triumph_hex({
        "action": "build",
        "path": str(src),
        "edits": edits,
        "expected_source_sha256": prev["source_sha256"],
        "expected_output_sha256": prev["output_sha256"],
        "confirm": CONFIRM_BUILD,
    })
    assert code == 200 and built["writes_file"] is True and built["hardware_tested"] is False
    out_hex = Path(built["output_path"])
    out_man = Path(built["manifest_path"])
    assert out_hex.is_file() and out_man.is_file()
    assert stat.S_IMODE(os.stat(out_hex).st_mode) == 0o600
    assert read_image(out_hex.read_bytes()).scalars["rev_limit"].raw == 13500

    # Export XDF.
    code, xbody = api.post_tools_triumph_hex({"action": "export-xdf", "path": str(src)})
    assert code == 200 and Path(xbody["xdf_path"]).is_file() and Path(xbody["bin_path"]).stat().st_size == 0x10000

    # /api/tools/ecu-checksum repair writes a .hex file for triumph_keihin_hex.
    dirty_src = tmp_path / "dirty.hex"
    dirty_src.write_bytes(_mutate_cal_cell_no_checksum(raw_20207, 0x55590, 330))
    code, prev_cs = api.post_tools_ecu_checksum({"path": str(dirty_src), "family": "triumph_keihin_hex"})
    assert code == 200 and prev_cs["matches"][0]["repaired_ok"] is True
    code, rep_cs = api.post_tools_ecu_checksum({
        "path": str(dirty_src),
        "family": "triumph_keihin_hex",
        "repair": True,
        "confirm": "APPLY RESEARCH ECU CHECKSUM",
        "expected_source_sha256": prev_cs["source"]["sha256"],
        "expected_output_sha256": prev_cs["matches"][0]["output_sha256"],
    })
    assert code == 201 and rep_cs["path"].endswith(".hex")
    assert tk.verify_checksums(Path(rep_cs["path"]).read_bytes()).ok is True


def test_non_eaddr25_scalar_opt_in_and_cylinder_labels(raw_20207: bytes):
    """eAddr[17] uses I1/I2/I3/I (N) labels and gates scalars behind opt-in."""
    ident = 0x04319CC5  # eAddr[17], typT=20, valid_mod=0
    cloned = _retag_ident(raw_20207, ident, fix_ebloc=True)
    # Recompute firmware checksum word in header/footer so cloned container is fully valid.
    c = tk.parse_container(cloned)
    fw_blocks = [a for a, _ in c.blocks if a < 0x50000]
    fw_start = min(fw_blocks)
    memo = bytearray(c.memo)
    memo[0x4FFFC:0x4FFFE] = b"\xaa\xaa"
    target_fw = ident & 0xFFFF
    # Adjust one firmware word at 0x6000 so BE16 sum matches ident's low 16 bits.
    cur_fw = tk._u16be_sum(memo, fw_start, 0x4FFFE)
    w0 = struct.unpack_from(">H", memo, fw_start)[0]
    struct.pack_into(">H", memo, fw_start, (w0 + target_fw - cur_fw) & 0xFFFF)
    struct.pack_into(">H", memo, 0x4FFFE, target_fw)
    plain = bytearray(c.plaintext)
    # Write matching fw footer + rebuild checksums via repair_checksums
    for a, ln, foff in c.block_file_offsets:
        plain[foff : foff + ln] = memo[a : a + ln]
    exp_base, _ = tk._trailer_sums_for_memo(memo, c.blocks, 0x50000, 0x60000)
    assert c.trailer_offset is not None
    struct.pack_into("<II", plain, c.trailer_offset, *exp_base)
    valid_e17 = tk.repair_checksums(encrypt(bytes(plain)))

    img = read_image(valid_e17)
    assert img.eaddr_row == 17 and img.bundled_binary_verified is False
    assert [img.tables[n].display_label for n in ("I1", "I2", "I3", "I4")] == [
        "I1", "I2", "I3", "I (N)"
    ]
    # Table edits work directly; scalar edits require allow_source_derived_scalars=True.
    assert tk.apply_edits(valid_e17, [{"kind": "table", "name": "F1", "row": 0, "col": 0, "raw": 330}]).checksums_after.ok
    with pytest.raises(ValueError, match="allow_source_derived_scalars"):
        tk.apply_edits(valid_e17, [{"kind": "scalar", "name": "rev_limit", "raw": 10000}])
    ok_sc = tk.apply_edits(
        valid_e17,
        [{"kind": "scalar", "name": "rev_limit", "raw": 10000}],
        allow_source_derived_scalars=True,
    )
    assert ok_sc.checksums_after.ok and read_image(ok_sc.output_bytes).scalars["rev_limit"].raw == 10000


def test_cli_triumph_hex(tmp_path: Path, raw_20207: bytes, capsys):
    src = tmp_path / "20207.hex"
    src.write_bytes(raw_20207)

    assert cli_main.main(["triumph-hex", "verify", str(src)]) == 0
    assert json.loads(capsys.readouterr().out)["checksums"]["ok"] is True

    assert cli_main.main(["triumph-hex", "inspect", str(src), "--text"]) == 0
    assert "hardware_tested=False" in capsys.readouterr().out

    dirty = tmp_path / "dirty.hex"
    dirty.write_bytes(_mutate_cal_cell_no_checksum(raw_20207, 0x55590, 330))
    assert cli_main.main(["triumph-hex", "verify", str(dirty)]) == 1
    assert json.loads(capsys.readouterr().out)["checksums"]["ok"] is False

    out_hex = tmp_path / "out.hex"
    out_man = tmp_path / "out.json"
    edits_json = json.dumps([{"kind": "scalar", "name": "thermo_fan", "raw": 990}])
    assert cli_main.main([
        "triumph-hex", "build", str(src), "--edits", edits_json,
        "--out", str(out_hex), "--manifest", str(out_man),
    ]) == 0
    capsys.readouterr()
    assert read_image(out_hex.read_bytes()).scalars["thermo_fan"].display_value == 99.0

    # Refuse overwriting existing file or source in place.
    assert cli_main.main([
        "triumph-hex", "build", str(src), "--edits", edits_json, "--out", str(out_hex),
    ]) == 2
    capsys.readouterr()
    assert cli_main.main([
        "triumph-hex", "build", str(src), "--edits", edits_json, "--out", str(src), "--force",
    ]) == 2
    capsys.readouterr()

    xdir = tmp_path / "xdf"
    assert cli_main.main(["triumph-hex", "export-xdf", str(src), "--output-dir", str(xdir)]) == 0
    capsys.readouterr()
    assert (xdir / "triumph-keihin-20207.xdf").is_file()
    assert (xdir / "triumph-keihin-20207.bin").stat().st_size == 0x10000


def test_readiness_lists_container_editor_without_conflating_xdf():
    live = tune_readiness.readiness_report()
    editors = live.get("container_editors") or []
    th = [e for e in editors if e["id"] == "triumph-keihin-hex"]
    assert len(th) == 1
    assert th[0]["editable_map_ids"] == 543
    assert th[0]["flash_supported"] is False
    assert th[0]["hardware_tested"] is False

    triumph = next(m for m in live["makes"] if m["make"] == "Triumph")
    assert triumph["tunable_now"] is False

    demo = json.loads((ROOT / "web/demo-data.json").read_text(encoding="utf-8"))
    assert demo["tune_readiness"]["container_editors"] == editors


def test_not_claimed_is_shipped():
    assert "ECU physical acceptance / flashing" in NOT_CLAIMED
    assert "ValidMod != 0 maps" in NOT_CLAIMED
    assert "20256Map (typT=66)" in NOT_CLAIMED
    assert "31168Map / Sagem / Walbro" in NOT_CLAIMED
    assert "synthetic" in NOT_CLAIMED["ValidMod != 0 maps"].lower()


def _build_synthetic_hex(
    ident: int,
    *,
    split_mode: str = "cal_base",
    vm_ptrs: tuple[int, int, int, int] = (0x04, 0x05, 0x06, 0x07),
) -> bytes:
    """Construct a valid encrypted Triumph Keihin .hex container for ``ident``."""
    er, _ = tk.MTYPE_KEIHIN_META[ident]
    eb = tk.MTYPE_TBLK[ident]
    blocks = tk.block_pairs(tk.EBLOC[eb])
    cal_base, cal_end, valid_mod, rev_off, spd_off, fan_off = tk.EADDR_SPECS[er]
    (rel_map, rel_tps, rel_rpm, rel_irpm), table_specs = tk._EADDR_LAYOUTS[er]

    memo = bytearray(b"\xff" * tk.MEMORY_SIZE)
    for addr, length in blocks:
        memo[addr : addr + length] = bytes(length)

    for i in range(tk.MPOS):
        struct.pack_into(">H", memo, cal_base + rel_map + i * 2, 200 + i * 45)
        tps_val = 1000 if i == tk.MPOS - 1 else i * 50
        struct.pack_into(">H", memo, cal_base + rel_tps + i * 2, tps_val)
    for i in range(tk.FREV):
        rpm_val = 1000 + i * 400
        struct.pack_into(">H", memo, cal_base + rel_rpm + i * 2, rpm_val)
        struct.pack_into(">H", memo, cal_base + rel_irpm + i * 2, rpm_val)

    for t_idx, spec in enumerate(table_specs):
        addr = cal_base + spec[1]
        for r in range(tk.FREV):
            for c_idx in range(tk.MPOS):
                val = 100 + t_idx * 10 + (r + c_idx) % 7
                struct.pack_into(">H", memo, addr + (r * tk.MPOS + c_idx) * 2, val)

    struct.pack_into(">H", memo, cal_base + rev_off, 12500)
    struct.pack_into(">H", memo, cal_base + fan_off, 1020)
    if spd_off:
        struct.pack_into(">H", memo, cal_base + spd_off, 3724)

    if valid_mod in tk.VALID_MOD_CLASSES and tk.CHKMAP[valid_mod - 1][0] != 0x8000:
        ptr_base = tk.CHKMAP[valid_mod - 1][1]
        memo[cal_base + ptr_base : cal_base + ptr_base + 4] = bytes(vm_ptrs)

    fw_start = min(a for a, _ in blocks)
    struct.pack_into(">H", memo, cal_base - 4, 0xAAAA)
    struct.pack_into(">H", memo, cal_end - 4, 0xAAAA)
    struct.pack_into(">H", memo, fw_start, 0)
    fw_sum_rest = tk._u16be_sum(memo, fw_start, cal_base - 2)
    target_fw = ident & 0xFFFF
    struct.pack_into(">H", memo, fw_start, (target_fw - fw_sum_rest) & 0xFFFF)
    struct.pack_into(">H", memo, cal_base - 2, target_fw)

    header = bytearray(tk.HEADER_SIZE)
    struct.pack_into("<I", header, 0, tk.BLOCK_MAGIC | (103 & 0xF))
    header[19] = 0x02
    struct.pack_into(">H", header, 12, (ident >> 16) & 0xFFFF)
    struct.pack_into(">I", header, 20, ident)
    header[27] = 7
    desc = f"Synthetic eAddr[{er}] 0x{ident:08X}".encode("ascii")

    plain = bytearray(header)
    plain += struct.pack("<H", len(desc))
    plain += desc
    plain += b"nfo" + bytes([len(blocks)])
    for addr, length in blocks:
        plain += struct.pack("<II", addr, length)
    for addr, length in blocks:
        plain += memo[addr : addr + length]
    plain += bytes(8)

    return tk.repair_checksums(encrypt(bytes(plain)), split_mode=split_mode)


def _sample_ident_for_row(er: int) -> int:
    return next(
        k for k, (row, _) in tk.MTYPE_KEIHIN_META.items()
        if row == er and k != tk.EXCLUDED_IDENT_20256
    )


@pytest.mark.parametrize("er", sorted(tk.EDITABLE_EADDR_ROWS))
def test_all_22_editable_eaddr_rows_synthetic_roundtrip_and_xdf(er: int):
    ident = _sample_ident_for_row(er)
    raw = _build_synthetic_hex(ident)
    rep = tk.verify_checksums(raw)
    assert rep.ok is True, f"eAddr[{er}] failed verify: {rep.repair_blocked_reason}"
    assert rep.repair_supported is True
    assert rep.bundled_binary_verified is (er in tk.BUNDLED_BINARY_VERIFIED_EADDR_ROWS)

    cal_base, cal_end, valid_mod, _, spd_off, _ = tk.EADDR_SPECS[er]
    assert rep.valid_mod_ok is (True if valid_mod else None)

    img = read_image(raw)
    assert img.edit_supported is True
    expected_tables = 13 if er in (35, 36) else (9 if er in (32, 33, 34) else 11)
    assert len(img.tables) == expected_tables
    expected_i1 = "I (1st)" if er in tk.GEAR_IGNITION_EADDR_ROWS else "I1"
    assert img.tables["I1"].display_label == expected_i1
    assert ("speedo_adjust" in img.scalars) is (spd_off != 0)

    res = tk.apply_edits(raw, [{"kind": "table", "name": "F1", "row": 1, "col": 2, "raw": 999}])
    assert tk.verify_checksums(res.output_bytes).ok is True
    assert read_image(res.output_bytes).tables["F1"].grid[1][2] == 999

    if er != 25:
        with pytest.raises(ValueError, match="allow_source_derived_scalars"):
            tk.apply_edits(raw, [{"kind": "scalar", "name": "rev_limit", "raw": 12700}])
    sres = tk.apply_edits(
        raw,
        [{"kind": "scalar", "name": "rev_limit", "raw": 12700}],
        allow_source_derived_scalars=True,
    )
    assert tk.verify_checksums(sres.output_bytes).ok is True
    assert read_image(sres.output_bytes).scalars["rev_limit"].raw == 12700

    xml, cal_bytes = tk.export_calibration_xdf(raw)
    assert len(cal_bytes) == cal_end - cal_base == 0x10000
    xdf = maps.XdfFile.from_string(xml)
    assert len(xdf.tables) == expected_tables
    rendered = xdf.render(cal_bytes)
    assert rendered["errors"] == []
    by_title = {t["title"]: t for t in rendered["tables"]}
    assert by_title["F1"]["values"][1][2] == float(img.tables["F1"].grid[1][2])


def test_valid_mod_indirect_daytona_20280_verify_repair_and_guard():
    # 2012 Daytona 675 VIN 381275-564947: map 20280, eAddr[27], valid_mod=3
    raw = _build_synthetic_hex(0x02809A65, vm_ptrs=(0x10, 0x15, 0x20, 0x25))
    rep = tk.verify_checksums(raw)
    assert rep.ok is True and rep.valid_mod == 3 and rep.valid_mod_ok is True
    assert len(rep.plaintext_checksum_spans) == 7  # header + 4 vm bytes + cal footer + trailer

    c = tk.parse_container(raw)
    vm_hi_addr = 0x50000 + 0x365C + 0x10
    vm_lo_addr = 0x50000 + 0x365C + 0x15
    orig_hi, orig_lo = c.memo[vm_hi_addr], c.memo[vm_lo_addr]

    # Edit summed word 0x58DAC (I2 0x58CD0 + 0xDC = 110 words = row 5, col 10)
    edited = tk.apply_edits(raw, [{"kind": "table", "name": "I2", "row": 5, "col": 10, "raw": 0x1234}])
    assert tk.verify_checksums(edited.output_bytes).ok is True
    c2 = tk.parse_container(edited.output_bytes)
    assert (c2.memo[vm_hi_addr], c2.memo[vm_lo_addr]) != (orig_hi, orig_lo)

    # Corrupt a single ValidMod byte and repair via both triumph_keihin and ecu_image_checksums
    vm_foff = c2.file_offset_for(vm_hi_addr, 1)
    assert vm_foff is not None
    corrupt = _mutate_plain(edited.output_bytes, lambda p: p.__setitem__(vm_foff, p[vm_foff] ^ 0x01))
    bad_rep = tk.verify_checksums(corrupt)
    assert bad_rep.ok is False and bad_rep.valid_mod_ok is False and bad_rep.repair_supported is True
    assert tk.repair_checksums(corrupt) == edited.output_bytes
    assert cs.REPAIRERS["triumph_keihin_hex"](corrupt) == edited.output_bytes

    # Colliding ValidMod pointer bytes must be refused
    ptr_foff = c.file_offset_for(0x50000 + 0x369C, 2)
    assert ptr_foff is not None
    colliding = _mutate_plain(raw, lambda p: p.__setitem__(ptr_foff + 1, p[ptr_foff]))
    col_rep = tk.verify_checksums(colliding)
    assert col_rep.repair_supported is False and "colliding" in col_rep.repair_blocked_reason
    with pytest.raises(ValueError, match="colliding"):
        tk.repair_checksums(colliding)

    # Pointer overlapping pointer table itself (out_base + 0x40 == ptr_base) must be refused
    self_ov = _mutate_plain(raw, lambda p: p.__setitem__(ptr_foff, 0x40))
    ov_rep = tk.verify_checksums(self_ov)
    assert ov_rep.repair_supported is False and "overlaps" in ov_rep.repair_blocked_reason


@pytest.mark.parametrize(
    "ident,expected_vm,expected_hi,expected_lo",
    [
        (0x0832A011, 11, 0x53701, 0x5371C),  # Tune258 Speed Triple 1050 eAddr[21]
        (0x1062E5FC, 12, 0x53707, 0x53722),  # Tune258 Tiger 800 ABS eAddr[30] (EBLOC[32])
        (0x0915DE41, 9, 0x536EA, 0x53711),   # Tune258 twin eAddr[33]
    ],
)
def test_valid_mod_range_sum_tune258_ids(ident: int, expected_vm: int, expected_hi: int, expected_lo: int):
    raw = _build_synthetic_hex(ident, split_mode="cal_end")
    rep = tk.verify_checksums(raw)
    assert rep.ok is True and rep.valid_mod == expected_vm and rep.valid_mod_ok is True
    assert rep.trailer_split == "cal_end"
    assert len(rep.plaintext_checksum_spans) == 5  # header + 2 vm bytes + cal footer + trailer

    c = tk.parse_container(raw)
    hi_foff = c.file_offset_for(expected_hi, 1)
    assert hi_foff is not None
    corrupt = _mutate_plain(raw, lambda p: p.__setitem__(hi_foff, p[hi_foff] ^ 0x55))
    assert tk.verify_checksums(corrupt).valid_mod_ok is False
    assert cs.REPAIRERS["triumph_keihin_hex"](corrupt) == raw


def test_export_xdf_reports_0x30000_cal_window(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    from guzzionboard import triumph_keihin_tune as tkt

    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    src = tmp_path / "d600_synth.hex"
    src.write_bytes(_build_synthetic_hex(_sample_ident_for_row(35)))
    res = tkt.export_triumph_xdf(str(src))
    assert res["cal_window"] == "0x30000..0x40000"
    assert res["bin_size"] == 0x10000
    assert Path(res["xdf_path"]).is_file()

