"""Tests for verify-only Yamaha RL78/F13 R5F10PLH 27,648-byte calibration verification."""

from __future__ import annotations

import hashlib
import struct
from pathlib import Path

from guzzionboard import ecu_image_checksums as cs
from guzzionboard.server import Api
from guzzionboard.workstation import Workstation

SIZE = 0x6C00
BASE = 0x3000


def _make_rl78(
    cal_id: str = "TEST-260101-500-00",
    *,
    n_3d: int = 2,
    n_2d: int = 3,
    trailer_word: int = 0x1234,
    splice_tail: bool = False,
    corrupt_dup: bool = False,
    bad_dup_ptr: bool = False,
    fix_checksum: bool = True,
) -> bytes:
    buf = bytearray([0xFF] * SIZE)
    id_b = cal_id.encode("ascii")
    assert len(id_b) < 32
    buf[2:34] = id_b + b"\x00" * (32 - len(id_b))
    struct.pack_into("<HH", buf, 0x22, n_3d, n_2d)
    total = n_3d + n_2d
    mid = 0x26 + total * 4
    dup_off = mid + 8
    body_start = dup_off + total * 4
    ptrs = [BASE + body_start + i * 0x20 for i in range(total)]
    scalar_ptr = BASE + body_start + total * 0x20
    dup_ptr = (BASE + dup_off + 4) if bad_dup_ptr else (BASE + dup_off)
    struct.pack_into(f"<{total}I", buf, 0x26, *ptrs)
    struct.pack_into("<II", buf, mid, scalar_ptr, dup_ptr)
    struct.pack_into(f"<{total}I", buf, dup_off, *ptrs)
    if corrupt_dup:
        buf[dup_off] ^= 0x04
    # Populate a small valid inline 2x2 table at ptrs[0] - BASE
    struct.pack_into("<HHHHHHHHHH", buf, body_start, 2, 10, 20, 2, 100, 200, 1, 2, 3, 4)
    if splice_tail:
        buf[0x4C00:0x6C00] = bytes((i * 37 + 13) & 0xFF for i in range(0x2000))
    else:
        struct.pack_into("<H", buf, 0x6BFE, trailer_word)
    total_sum = sum(struct.unpack("<13823H", buf[2:])) & 0xFFFF
    struct.pack_into("<H", buf, 0, total_sum if fix_checksum else (total_sum ^ 0x00FF))
    return bytes(buf)


def test_registry_separation_and_metadata() -> None:
    assert "yamaha_rl78" in cs.VERIFY_ONLY
    assert "yamaha_rl78" not in cs.VERIFIERS
    assert "yamaha_rl78" not in cs.REPAIRERS
    assert "yamaha_rl78" not in cs.PROGRAM_FRAME_CHECKS
    meta = cs.ALGORITHM_METADATA["yamaha_rl78"]
    assert meta["source"].startswith("https://github.com/m44rif/")
    assert "verify-only" in meta["caveat"].lower()


def test_valid_and_tampered_images() -> None:
    good = _make_rl78(trailer_word=0xA976)
    rec = cs.verify_yamaha_rl78(good)
    assert rec is not None
    assert rec["ok"] is True
    assert rec["repairable"] is False
    assert rec["cal_id"] == "TEST-260101-500-00"
    assert rec["n_3d"] == 2 and rec["n_2d"] == 3
    assert rec["trailer_word"] == 0xA976
    assert rec["trailer_padded"] is True
    assert rec["stored"] == rec["computed"]

    # Matches verify_image() and inspect_and_propose(), with no repair proposal.
    assert "yamaha_rl78" in cs.verify_image(good)
    insp = cs.inspect_and_propose(good, algorithm="auto")
    assert len(insp) == 1
    assert insp[0]["family"] == "yamaha_rl78"
    assert insp[0]["ok"] is True
    assert insp[0]["repairable"] is False
    assert insp[0]["repaired_ok"] is False
    assert insp[0]["byte_changes"] == []
    assert insp[0]["output_sha256"] is None

    # Explicit algorithm selection also works.
    insp_exp = cs.inspect_and_propose(good, algorithm="yamaha_rl78")
    assert len(insp_exp) == 1 and insp_exp[0]["ok"] is True

    # Single-byte edit breaks the checksum and still yields zero repair proposals.
    bad = bytearray(good)
    bad[0x100] ^= 0x01
    bad_b = bytes(bad)
    rec_bad = cs.verify_yamaha_rl78(bad_b)
    assert rec_bad is not None and rec_bad["ok"] is False and rec_bad["trailer_padded"] is True
    assert cs.proposals(good, bad_b) == []


def test_spliced_tail_flagged() -> None:
    spliced = _make_rl78(splice_tail=True, fix_checksum=False)
    rec = cs.verify_yamaha_rl78(spliced)
    assert rec is not None
    assert rec["ok"] is False
    assert rec["trailer_padded"] is False
    assert "non-0xFF" in rec["note"]


def test_structural_rejections() -> None:
    assert cs.verify_yamaha_rl78(b"") is None
    assert cs.verify_yamaha_rl78(bytes(SIZE)) is None
    assert cs.verify_yamaha_rl78(bytes([0xFF] * SIZE)) is None
    assert cs.verify_yamaha_rl78(bytes(0x8000)) is None  # 32 KiB M16C size
    assert cs.verify_yamaha_rl78(_make_rl78(corrupt_dup=True)) is None
    assert cs.verify_yamaha_rl78(_make_rl78(bad_dup_ptr=True)) is None

    # Non-zero byte after NUL terminator in 32-byte ID slot -> rejected.
    bad_pad = bytearray(_make_rl78())
    bad_pad[33] = 0x41
    assert cs.verify_yamaha_rl78(bytes(bad_pad)) is None

    # Unaligned pointer -> rejected.
    bad_align = bytearray(_make_rl78())
    struct.pack_into("<I", bad_align, 0x26, struct.unpack_from("<I", bad_align, 0x26)[0] | 1)
    assert cs.verify_yamaha_rl78(bytes(bad_align)) is None

    # Non-monotonic pointer -> rejected.
    bad_order = bytearray(_make_rl78())
    p0, p1 = struct.unpack_from("<II", bad_order, 0x26)
    struct.pack_into("<II", bad_order, 0x26, p1, p0)
    struct.pack_into("<II", bad_order, 0x26 + 5 * 4 + 8, p1, p0)
    assert cs.verify_yamaha_rl78(bytes(bad_order)) is None


def test_server_api_inspects_and_refuses_repair(tmp_path: Path) -> None:
    raw = _make_rl78(fix_checksum=False)
    p = tmp_path / "rl78_cal.bin"
    p.write_bytes(raw)
    sha = hashlib.sha256(raw).hexdigest()
    api = Api(Workstation(session_dir=tmp_path / "sessions"))

    status, body = api.post_tools_ecu_checksum({"path": str(p)})
    assert status == 200
    assert "yamaha_rl78" in body["verify_only_families"]
    assert "yamaha_rl78" not in body["families"]
    assert len(body["matches"]) == 1
    assert body["matches"][0]["family"] == "yamaha_rl78"
    assert body["matches"][0]["ok"] is False
    assert body["matches"][0]["repairable"] is False

    status_rep, body_rep = api.post_tools_ecu_checksum({
        "path": str(p),
        "family": "yamaha_rl78",
        "repair": True,
        "confirm": "APPLY RESEARCH ECU CHECKSUM",
        "expected_source_sha256": sha,
    })
    assert status_rep == 400
    assert "verify-only" in body_rep["error"]
