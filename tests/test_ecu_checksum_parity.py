"""Regression tests for upstream parity and repair guards in ecu_image_checksums.

Pins the defects found when comparing ``guzzionboard/ecu_image_checksums.py``
against ``NetworkDir/moto-ecu-checksum@0849357fbdee09779a8b1a910ee3cc29e03325e3``
(MIT, ``LICENSES/Moto-ECU-checksum-MIT.txt``) and sweeping real motorcycle ECU
binaries:

* ``verify_bosch_mse8`` omitted the 8-byte footer signature
  ``12 34 56 78 12 34 10 08`` at ``block + 0x3FFE0``, falsely matching every
  non-zero 256 KiB+ file, hiding calibration blocks behind populated earlier
  blocks, and allowing ``repair_bosch_mse8`` to overwrite ``0x3FFF8..0x3FFFC``.
* ``verify_bosch_mg1`` scanned only a single 256 KiB slice per ``DEADBEEF``
  header (missing multi-block segments), skipped the exact ``0x15C``-byte fill
  length check, and did not exclude an adjacent ``12 34 10 08`` MSE8 footer.
* ``verify_bosch_mse6`` scanned on 2-byte alignment instead of 4-byte alignment
  and read one extra word at ``end`` when ``end`` was even.
* ``verify_dellorto`` searched for its banner only inside ``0x80000..0x921FE``
  instead of the full ``0xC0000`` image, omitted the ``0xC0000`` size and
  ``JL`` prefix checks, and ``repair_dellorto`` wrote ``0x921FE`` unguarded.
* ``verify_qh250`` accepted arbitrary ``>= 0x8000`` buffers instead of the
  ``0x140000`` image size, and ``repair_qh250`` wrote ``0x7FEE`` unguarded.
* ``repair_yamaha_mt`` and ``repair_marelli_15x`` checked size only and did not
  re-check the Yamaha MT ID/trailer or the IAW 15x ``FA 00`` cold jump vector.
* ``_checksum_spans`` carried an unreachable duplicate ``continental_m3c``
  branch with width 4 after the real width-2 branch.
"""
from __future__ import annotations

import sys
import zlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from guzzionboard import ecu_image_checksums as cs

BUNDLED_BINS = (
    ROOT / "docs" / "STOCK ECU OPEN.bin",
    ROOT / "docs" / "Boost map ON Legacy.bin",
    ROOT / "docs" / "Hayabusa gen 3 stock.bin",
    ROOT / "guzzionboard" / "xdfs" / "moto_guzzi" / "hw310-6404DB51-2016Tuono-stock.bin",
)


def _make_mse8(total_size: int = 0x80000, block: int = 0x40000, *, populate_head: bool = True) -> bytearray:
    buf = bytearray(total_size)
    if populate_head and block >= 0x40000:
        buf[0x3FFE0:0x40000] = b"\xAB" * 0x20
        buf[0:8] = b"\x11\x22\x33\x44\x55\x66\x77\x88"
    buf[block:block + 4] = b"\xAA\xBB\xCC\xDD"
    buf[block + cs.BOSCH_MSE8_FOOTER_REL:block + cs.BOSCH_MSE8_FOOTER_REL + 8] = cs.BOSCH_MSE8_FOOTER_SIG
    crc = (zlib.crc32(buf[block:block + cs.BOSCH_MSE8_CRC_REL]) ^ cs.BOSCH_MSE8_XOR) & 0xFFFFFFFF
    buf[block + cs.BOSCH_MSE8_CRC_REL:block + cs.BOSCH_MSE8_CRC_REL + 4] = crc.to_bytes(4, "big")
    return buf


def _make_mg1_block(
    buf: bytearray, start: int, crc_offset: int, *, fill_words: int = 0x57, tail: bytes | None = None
) -> None:
    buf[start:start + 4] = cs.BOSCH_MG1_HEAD
    buf[start + 0x10:start + 0x14] = b"\xCA\xFE\xBA\xBE"
    fill = cs.BOSCH_MG1_FILL * fill_words
    buf[crc_offset - len(fill):crc_offset] = fill
    if tail is not None:
        buf[crc_offset:crc_offset + len(tail)] = tail
    else:
        crc = zlib.crc32(bytes(buf[start:crc_offset]), cs.BOSCH_MG1_SEED) & 0xFFFFFFFF
        buf[crc_offset:crc_offset + 4] = crc.to_bytes(4, "big")


def test_bosch_mse8_requires_exact_footer_and_finds_block_behind_populated_head():
    valid = _make_mse8(0x80000, 0x40000, populate_head=True)
    rec = cs.verify_bosch_mse8(bytes(valid))
    assert rec is not None and rec["ok"] is True and rec["block"] == 0x40000
    assert rec["checksum_offset"] == 0x7FFF8

    # Placeholder signature or all-0xFF buffers must not match or be repaired.
    for fake_sig in (b"MSE8SIG!", b"\x01\x00\x00\x00\x00\x00\x00\x00", b"\xFF" * 8):
        bogus = bytearray(0x40000)
        bogus[0x3FFE0:0x3FFE8] = fake_sig
        raw = bytes(bogus)
        assert cs.verify_bosch_mse8(raw) is None
        assert cs.repair_bosch_mse8(raw) == raw

    # A premature signature occurrence too close to the start is skipped.
    with_early_sig = _make_mse8(0x40000, 0x00000, populate_head=False)
    with_early_sig[0x100:0x108] = cs.BOSCH_MSE8_FOOTER_SIG
    crc = (zlib.crc32(with_early_sig[:0x3FFF8]) ^ cs.BOSCH_MSE8_XOR) & 0xFFFFFFFF
    with_early_sig[0x3FFF8:0x3FFFC] = crc.to_bytes(4, "big")
    rec2 = cs.verify_bosch_mse8(bytes(with_early_sig))
    assert rec2 is not None and rec2["ok"] is True and rec2["block"] == 0

    # Repair touches only the 4-byte CRC in the real block, leaving block 0 intact.
    edited = bytearray(valid)
    edited[0x40100] ^= 0x5A
    repaired = cs.repair_bosch_mse8(bytes(edited))
    assert cs.verify_bosch_mse8(repaired)["ok"] is True
    assert repaired[:0x40000] == valid[:0x40000]


def test_bosch_mg1_supports_multiblock_and_rejects_bad_fill_or_mse8_tail():
    # 1.25 MiB image: 512 KiB code block (0x40000..0xBFFF8, no DEADBEEF at 0x80000)
    # plus a single-slice calibration block at 0xC0000..0xC7F18.
    buf = bytearray(0x100000)
    _make_mg1_block(buf, 0x40000, 0xBFFF8)
    _make_mg1_block(buf, 0xC0000, 0xC7F18)
    recs = cs.verify_bosch_mg1(bytes(buf))
    assert [(r["block"], r["crc_offset"], r["ok"]) for r in recs] == [
        (0x40000, 0xBFFF8, True),
        (0xC0000, 0xC7F18, True),
    ]

    # Edit inside the second 256 KiB half of the 512 KiB block -> breaks & repairs.
    edited = bytearray(buf)
    edited[0x90000] ^= 0xFF
    bad = cs.verify_bosch_mg1(bytes(edited))
    assert [r["ok"] for r in bad] == [False, True]
    props = cs.proposals(bytes(buf), bytes(edited))
    assert len(props) == 1 and props[0]["family"] == "bosch_mg1"
    assert props[0]["byte_changes"][0]["offset"] == "0xBFFF8"
    repaired = cs.repair_bosch_mg1(bytes(edited))
    assert all(r["ok"] for r in cs.verify_bosch_mg1(repaired))

    # Too-short fill (0x56 words), too-long fill (0x58 words), and MSE8 continuation
    # (12 34 10 08) must all be ignored.
    bad_buf = bytearray(0xC0000)
    _make_mg1_block(bad_buf, 0x00000, 0x10000, fill_words=0x56)
    _make_mg1_block(bad_buf, 0x40000, 0x50000, fill_words=0x58)
    _make_mg1_block(bad_buf, 0x80000, 0xBFFE4, tail=cs.BOSCH_MG1_MSE8_FOOTER)
    assert cs.verify_bosch_mg1(bytes(bad_buf)) == []
    assert cs.repair_bosch_mg1(bytes(bad_buf)) == bytes(bad_buf)


def test_bosch_mse6_alignment_and_even_vs_odd_end():
    buf = bytearray(0x150000)
    # Misaligned record at +2 is ignored (span 0x1FFF >= MIN_SPAN 0x1000).
    buf[0x140002:0x140012] = (
        (0x140000).to_bytes(4, "big")
        + (0x141FFF).to_bytes(4, "big")
        + (0).to_bytes(4, "big")
        + (0xFFFFFFFF).to_bytes(4, "big")
    )
    assert cs.verify_bosch_mse6(bytes(buf)) == []

    # Even end (0x141000): bytes at 0x141000..0x141001 are NOT part of range(start, end, 2).
    even_buf = bytearray(0x150000)
    even_buf[0x141000:0x141002] = b"\xDE\xAD"
    even_buf[0x140020:0x140030] = (
        (0x140000).to_bytes(4, "big")
        + (0x141000).to_bytes(4, "big")
        + (0).to_bytes(4, "big")
        + (0xFFFFFFFF).to_bytes(4, "big")
    )
    fixed_even = cs.repair_bosch_mse6(bytes(even_buf))
    recs_even = cs.verify_bosch_mse6(fixed_even)
    assert len(recs_even) == 1 and recs_even[0]["ok"] is True
    # Flipping 0x141000 must not perturb the even-end sum.
    even_tweak = bytearray(fixed_even)
    even_tweak[0x141000] ^= 0xFF
    assert cs.verify_bosch_mse6(bytes(even_tweak))[0]["ok"] is True

    # Odd inclusive end (0x141FFF): final byte 0x141FFF IS covered via word 0x141FFE..0x141FFF.
    odd_buf = bytearray(0x150000)
    odd_buf[0x141FFF] = 0x55
    odd_buf[0x140020:0x140030] = (
        (0x140000).to_bytes(4, "big")
        + (0x141FFF).to_bytes(4, "big")
        + (0).to_bytes(4, "big")
        + (0xFFFFFFFF).to_bytes(4, "big")
    )
    fixed_odd = cs.repair_bosch_mse6(bytes(odd_buf))
    assert cs.verify_bosch_mse6(fixed_odd)[0]["ok"] is True
    odd_tweak = bytearray(fixed_odd)
    odd_tweak[0x141FFF] ^= 0x01
    assert cs.verify_bosch_mse6(bytes(odd_tweak))[0]["ok"] is False


def test_dellorto_and_qh250_guards_prevent_blind_writes():
    # Dell'Orto: banner outside 0x80000..0x921FE is accepted when size is 0xC0000 and "JL" sits at 0x80000.
    d = bytearray(cs.DELLORTO_IMAGE_SIZE)
    d[0x80000:0x80002] = b"JL"
    d[0x0400:0x0400 + len(cs.DELLORTO_SIGNATURE)] = cs.DELLORTO_SIGNATURE
    d_fixed = cs.repair_dellorto(bytes(d))
    assert cs.verify_dellorto(d_fixed)["ok"] is True

    # Missing "JL", wrong size, or short buffer are ignored without crashing or modifying bytes.
    no_jl = bytearray(d)
    no_jl[0x80000:0x80002] = b"XX"
    assert cs.verify_dellorto(bytes(no_jl)) is None
    assert cs.repair_dellorto(bytes(no_jl)) == bytes(no_jl)
    wrong_sz = bytearray(0x92200)
    wrong_sz[0x80000:0x80002] = b"JL"
    wrong_sz[0x80010:0x80010 + len(cs.DELLORTO_SIGNATURE)] = cs.DELLORTO_SIGNATURE
    assert cs.verify_dellorto(bytes(wrong_sz)) is None
    assert cs.repair_dellorto(bytes(wrong_sz)) == bytes(wrong_sz)
    assert cs.repair_dellorto(b"short") == b"short"

    # QH250: wrong size or short buffer returns unchanged instead of overwriting 0x7FEE.
    q_small = bytearray(0x8000)
    q_small[0:2] = b"\xAA\xAA"
    q_small[0x7FFC:0x8000] = b"\x55\x54\xAA\x45"
    assert cs.verify_qh250(bytes(q_small)) is None
    assert cs.repair_qh250(bytes(q_small)) == bytes(q_small)
    assert cs.repair_qh250(b"short") == b"short"


def test_bosch_mg1_keep_mode_preserves_crc_and_refuses_ineligible_blocks():
    # Multi-block image: untouched code block (no FA*8 marker) + 0x7F18 cal block
    # with FA*8 at +0x7A00 and zeroed compensating slot at +0x79FC (NS200 shape).
    buf = bytearray(0x90000)
    _make_mg1_block(buf, 0x40000, 0x41000)
    buf[0x87A00:0x87A08] = cs.BOSCH_MG1_SIG_MARKER
    buf[0x80020:0x80024] = b"\x01\x02\x03\x04"
    _make_mg1_block(buf, 0x80000, 0x87F18)
    orig_crc = bytes(buf[0x87F18:0x87F1C])
    recs = cs.verify_bosch_mg1(bytes(buf))
    assert recs[0]["keep_slot"] is None and recs[0]["keep_eligible"] is False
    assert recs[1]["keep_slot"] == 0x879FC and recs[1]["keep_eligible"] is True
    assert cs._checksum_spans("bosch_mg1", recs, repair_mode="keep") == [(0x879FC, 4)]

    # Mutate cal block only -> keep mode leaves code block and stored CRC untouched.
    edited = bytearray(buf)
    edited[0x80020] ^= 0x5A
    kept = cs.repair_bosch_mg1(bytes(edited), mode="keep")
    assert all(r["ok"] for r in cs.verify_bosch_mg1(kept))
    assert kept[0x87F18:0x87F1C] == orig_crc
    assert kept[0x87A00:0x87A08] == cs.BOSCH_MG1_SIG_MARKER
    assert kept[0x40000:0x80000] == bytes(buf[0x40000:0x80000])
    changed = {i for i, (a, b) in enumerate(zip(edited, kept)) if a != b}
    assert changed and changed <= set(range(0x879FC, 0x87A00))

    # Re-editing an already-compensated 0x7F18 block (non-zero slot) still works.
    assert kept[0x879FC:0x87A00] != b"\x00\x00\x00\x00"
    edited2 = bytearray(kept)
    edited2[0x80021] ^= 0xC3
    kept2 = cs.repair_bosch_mg1(bytes(edited2), mode="keep")
    assert all(r["ok"] for r in cs.verify_bosch_mg1(kept2))
    assert kept2[0x87F18:0x87F1C] == orig_crc

    # Non-0x7F18 block (e.g. 0x8938): eligible only when the slot is zeroed.
    duke = bytearray(0x90000)
    duke[0x87A00:0x87A08] = cs.BOSCH_MG1_SIG_MARKER
    _make_mg1_block(duke, 0x80000, 0x88938)
    duke_zero_crc = bytes(duke[0x88938:0x8893C])
    duke_ed = bytearray(duke)
    duke_ed[0x80030] ^= 0x11
    duke_kept = cs.repair_bosch_mg1(bytes(duke_ed), mode="keep")
    assert cs.verify_bosch_mg1(duke_kept)[0]["ok"] is True
    assert duke_kept[0x88938:0x8893C] == duke_zero_crc

    duke_busy = bytearray(0x90000)
    duke_busy[0x879FC:0x87A00] = b"\xDE\xAD\x00\x01"
    duke_busy[0x87A00:0x87A08] = cs.BOSCH_MG1_SIG_MARKER
    _make_mg1_block(duke_busy, 0x80000, 0x88938)
    assert cs.verify_bosch_mg1(bytes(duke_busy))[0]["keep_eligible"] is False
    duke_busy[0x80030] ^= 0x11
    with pytest.raises(ValueError, match="keep mode"):
        cs.repair_bosch_mg1(bytes(duke_busy), mode="keep")
    assert cs.verify_bosch_mg1(cs.repair_bosch_mg1(bytes(duke_busy), mode="update"))[0]["ok"]

    # FA*8 too close to DEADBEEF header (marker < base + 8) must never overlap header.
    for marker_rel in (4, 5, 7):
        tight = bytearray(0x10000)
        tight[marker_rel:marker_rel + 8] = cs.BOSCH_MG1_SIG_MARKER
        _make_mg1_block(tight, 0x00000, 0x1000)
        rec = cs.verify_bosch_mg1(bytes(tight))[0]
        assert rec["keep_slot"] is None and rec["keep_eligible"] is False

    # Invalid mode and non-MG1 image handling.
    with pytest.raises(ValueError, match="repair mode"):
        cs.repair_bosch_mg1(bytes(buf), mode="bogus")
    assert cs.repair_bosch_mg1(b"\x00" * 0x1000, mode="keep") == b"\x00" * 0x1000


def test_checksum_spans_widths():
    assert cs._checksum_spans("continental_m3c", [{"checksum_offset": 0x6804}]) == [(0x6804, 2)]
    assert cs._checksum_spans("italjet_suzuki", [{"checksum_offset": 0x20100}]) == [(0x20100, 4)]
    assert cs._checksum_spans("bosch_mse8", [{"checksum_offset": 0x3FFF8}]) == [(0x3FFF8, 4)]
    assert cs._checksum_spans("bosch_mg1", [{"crc_offset": 0x87F18}]) == [(0x87F18, 4)]


@pytest.mark.parametrize("path", BUNDLED_BINS, ids=lambda p: p.name)
def test_bundled_binaries_have_no_false_bosch_dellorto_qh250_hits(path: Path):
    if not path.exists():
        pytest.skip(f"bundled binary absent: {path}")
    raw = path.read_bytes()
    results = cs.verify_image(raw)
    for fam in ("bosch_mse6", "bosch_mse8", "bosch_mg1", "dellorto", "qh250", "yamaha_mt"):
        assert fam not in results, f"unexpected {fam} hit on {path.name}"
        if fam == "yamaha_mt":
            with pytest.raises(ValueError):
                cs.REPAIRERS[fam](raw)
        else:
            assert cs.REPAIRERS[fam](raw) == raw
    proposed_families = {m["family"] for m in cs.inspect_and_propose(raw)}
    assert "bosch_mse8" not in proposed_families
