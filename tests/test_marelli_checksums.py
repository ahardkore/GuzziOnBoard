"""Marelli / GuzziDiag checksum families: algorithm, verdict shape and refusals.

Every expectation here traces to a code address in a GuzziDiag writer that ships
in ``vendor/guzzidiag/tools``. The derivation, the addresses and the list of
what is still unconfirmed against real firmware are in
``docs/GUZZIDIAG_BINARY_ANALYSIS.md``.

These tests are deliberately written against the *transcription*, not against a
stock image: the repository holds no stock Guzzi read, and inventing one would
make the suite pin a guess. What they do prove is that the transcription is
self-consistent, that repair only ever touches the checksum bytes, and that the
report-only families cannot be mistaken for verified ones.
"""
from __future__ import annotations

import random

import pytest

from guzzionboard import ecu_image_checksums as cs


# ---------------------------------------------------------------- 7SM
def _iaw7sm_image(seed: int = 3, size: int = cs.IAW7SM_IMAGE_SIZE) -> bytes:
    rnd = random.Random(seed)
    return bytes(rnd.randrange(256) for _ in range(size))


def test_iaw7sm_repair_produces_the_complement_pair_the_definition_requires():
    # The V85 TT definition states "addition of both must add up to FFFFh" for
    # 0x8FF9A / 0x8FF9C. The writer stamps exactly that (@0x40598d).
    fixed = cs.repair_marelli_7sm(_iaw7sm_image())
    stored = cs._le16(fixed, 0x8FF9A)
    stored_inv = cs._le16(fixed, 0x8FF9C)
    assert (stored + stored_inv) & 0xFFFF == 0xFFFF
    assert stored_inv == (0xFFFF - stored) & 0xFFFF


def test_iaw7sm_verify_accepts_a_repaired_image_and_rejects_the_original():
    original = _iaw7sm_image()
    assert cs.verify_marelli_7sm(original)['ok'] is False
    record = cs.verify_marelli_7sm(cs.repair_marelli_7sm(original))
    assert record['ok'] is True
    assert record['complement_ok'] is True
    assert record['computed'] == record['stored']
    assert record['computed_complement'] == record['stored_complement']


def test_iaw7sm_repair_is_idempotent_and_touches_only_four_bytes():
    original = _iaw7sm_image()
    repaired = cs.repair_marelli_7sm(original)
    assert cs.repair_marelli_7sm(repaired) == repaired
    changed = [i for i, (a, b) in enumerate(zip(original, repaired)) if a != b]
    assert changed == [0x8FF9A, 0x8FF9B, 0x8FF9C, 0x8FF9D]


def test_iaw7sm_sum_skips_the_gap_between_its_two_ranges():
    # The windows are 0x6000-0x7FFF and 0x18000-0xAFFFF (@0x4058de, @0x40591f),
    # so every byte of 0x8000-0x17FFF must be invisible to the checksum.
    base = bytearray(cs.repair_marelli_7sm(_iaw7sm_image()))
    reference = cs.verify_marelli_7sm(bytes(base))['computed']
    for gap_offset in (0x8000, 0x9000, 0x10000, 0x17FFE):
        touched = bytearray(base)
        touched[gap_offset] ^= 0xFF
        assert cs.verify_marelli_7sm(bytes(touched))['computed'] == reference, hex(gap_offset)
    # ...but a byte inside either window must move it.
    for inside_offset in (0x6000, 0x7FFE, 0x18000, 0xAFFFE):
        inside = bytearray(base)
        inside[inside_offset] ^= 0xFF
        assert cs.verify_marelli_7sm(bytes(inside))['computed'] != reference, hex(inside_offset)
def test_iaw7sm_checksum_words_do_not_contribute_to_their_own_sum():
    # The writer zeroes 0x8FF9A/0x8FF9C before accumulating (@0x4058b0/@0x4058c8),
    # so re-stamping a different value must not change the computed sum.
    fixed = cs.repair_marelli_7sm(_iaw7sm_image())
    spoiled = bytearray(fixed)
    spoiled[0x8FF9A:0x8FF9E] = b'\xDE\xAD\xBE\xEF'
    assert cs.verify_marelli_7sm(bytes(spoiled))['computed'] == cs.verify_marelli_7sm(fixed)['computed']
    assert cs.verify_marelli_7sm(bytes(spoiled))['complement_ok'] is False


def test_iaw7sm_rejects_any_other_image_size():
    record = cs.verify_marelli_7sm(bytes(0xAFFFF))
    assert record is None, 'a non-7SM image must not produce a 7SM record'
    with pytest.raises(ValueError):
        cs.repair_marelli_7sm(bytes(0xAFFFF))


def test_iaw7sm_is_reachable_through_verify_image():
    fixed = cs.repair_marelli_7sm(_iaw7sm_image())
    assert cs.verify_image(fixed)['marelli_7sm']['ok'] is True


# ---------------------------------------------------------------- 15x
def _iaw15x_image(seed: int = 7, size: int = cs.IAW15X_IMAGE_SIZE) -> bytes:
    rnd = random.Random(seed)
    img = bytearray(rnd.randrange(256) for _ in range(size))
    # The FA 00 cold jump vector at 0xFFFE is the writer's admission gate
    # (@0x40377a): without it the file never reaches the checksum routine.
    img[cs.IAW15X_MARKER_OFFSET:cs.IAW15X_MARKER_OFFSET + 2] = cs.IAW15X_MARKER
    return bytes(img)


def test_iaw15x_verify_accepts_a_repaired_image_and_rejects_the_original():
    original = _iaw15x_image()
    assert cs.verify_marelli_15x(original)['ok'] is False
    record = cs.verify_marelli_15x(cs.repair_marelli_15x(original))
    assert record['ok'] is True
    assert record['computed'] == record['stored']
    assert record['target_offset'] == 0xBFFC


def test_iaw15x_repair_follows_the_writers_formula_and_touches_two_bytes():
    # Writer @0x403926..0x403999: new = (old + target - sum) & 0xFFFF, and
    # only the correction word at 0xBFFE..0xBFFF is written.
    original = _iaw15x_image()
    before = cs.verify_marelli_15x(original)
    repaired = cs.repair_marelli_15x(original)
    expected = (before['correction'] + before['stored'] - before['computed']) & 0xFFFF
    assert int.from_bytes(repaired[0xBFFE:0xC000], 'big') == expected
    changed = [i for i, (a, b) in enumerate(zip(original, repaired)) if a != b]
    assert changed and all(0xBFFE <= i < 0xC000 for i in changed)
    assert cs.repair_marelli_15x(repaired) == repaired


def test_iaw15x_scan_bound_is_stored_0xff80_and_summed_0xff00():
    # First non-FF byte at 0x1081 -> bound 0x1080 (&0xFF80) but the sum still
    # starts at 0x1000 (&0xFF00): the two masks are not the same operation.
    img = bytearray(_iaw15x_image())
    img[0x1000:0x1081] = b'\xFF' * 0x81
    if img[0x1081] == 0xFF:
        img[0x1081] = 0x01
    record = cs.verify_marelli_15x(bytes(img))
    assert record['bound'] == 0x1080
    assert record['start'] == 0x1000

    # An all-FF window falls back to 0x4000, logged as "15M" by the writer.
    img = bytearray(_iaw15x_image())
    img[0x1000:0x4000] = b'\xFF' * 0x3000
    record = cs.verify_marelli_15x(bytes(img))
    assert record['bound'] == 0x4000
    assert record['start'] == 0x4000


def test_iaw15x_sum_window_ignores_everything_below_the_bound():
    img = bytearray(_iaw15x_image())
    img[0x1000:0x4000] = b'\xFF' * 0x3000  # forces the 0x4000 fallback
    baseline = cs.verify_marelli_15x(bytes(img))['computed']
    img[0x0000:0x1000] = bytes(0x1000)  # below both bound and scan window
    img[0x0000:0x0100] = b'\xAA' * 0x100
    assert cs.verify_marelli_15x(bytes(img))['computed'] == baseline


def test_iaw15x_target_and_correction_words_are_inside_the_sum():
    # Both fields sit in [bound, 0x10000), so changing either changes the sum
    # by exactly the same delta - the property the repair formula relies on.
    img = bytearray(_iaw15x_image())
    baseline = cs.verify_marelli_15x(bytes(img))['computed']
    img2 = bytearray(img)
    img2[0xBFFC] = (img2[0xBFFC] + 1) & 0xFF
    assert cs.verify_marelli_15x(bytes(img2))['computed'] == (baseline + 0x100) & 0xFFFF
    img3 = bytearray(img)
    img3[0xBFFF] = (img3[0xBFFF] + 1) & 0xFF
    assert cs.verify_marelli_15x(bytes(img3))['computed'] == (baseline + 1) & 0xFFFF


def test_iaw15x_recognises_only_admitted_images():
    # Wrong size: not a 15x image at all.
    assert cs.verify_marelli_15x(bytes(0x40000)) is None
    assert cs.verify_marelli_15x(bytes(0x10001)) is None
    with pytest.raises(ValueError):
        cs.repair_marelli_15x(bytes(0x40000))
    # Right size but no cold jump vector: the writer rejects the file before
    # the checksum routine runs ("No valid cold jump vector."), so there is
    # no verdict to give.
    img = bytearray(_iaw15x_image())
    img[0xFFFE:0x10000] = b'\x00\x00'
    assert cs.verify_marelli_15x(bytes(img)) is None
    # A marker-only image still fails the size gate when encoded differently.
    assert cs.verify_marelli_15x(cs.IAW15X_MARKER) is None


def test_iaw15x_is_reachable_through_verify_image():
    fixed = cs.repair_marelli_15x(_iaw15x_image())
    assert cs.verify_image(fixed)['marelli_15x']['ok'] is True


# ------------------------------------------------- 5x / MIU G3 (report-only)
def test_iaw5x_reports_the_value_the_program_frame_carries():
    # 0x50000-byte 5AM: byte sum of 0x4000..0x4FFFD (@0x405c19-@0x405c47).
    img = bytearray(0x50000)
    img[0x4000:0x4003] = b'\x01\x02\x03'
    record = cs.verify_marelli_5x(bytes(img))
    assert record['computed'] == 0x01 + 0x02 + 0x03
    assert record['start'] == 0x4000 and record['end'] == 0x4FFFD
    assert record['checksum_offset'] is None
    assert record['verdict'] == 'report-only'


def test_iaw5x_sum_ignores_the_boot_header_and_the_last_two_bytes():
    img = bytearray(0x50000)
    img[0x0000:0x4000] = b'\xFF' * 0x4000
    img[0x4FFFE:0x50000] = b'\xFF\xFF'
    assert cs.verify_marelli_5x(bytes(img))['computed'] == 0


def test_iaw5x_picks_the_window_from_the_device_size():
    assert cs.verify_marelli_5x(bytes(0x40000))['end'] == 0x3FFFD
    assert cs.verify_marelli_5x(bytes(0x50000))['end'] == 0x4FFFD
    # Bytes between the two window ends belong to the long window only.
    long_only = bytearray(0x50000)
    long_only[0x4FFF0] = 0x05
    assert cs.verify_marelli_5x(bytes(long_only))['computed'] == 0x05
    short = bytearray(0x40000)
    short[0x3FFF0] = 0x05
    assert cs.verify_marelli_5x(bytes(short))['computed'] == 0x05
    # 0x4C000 is a 5AM flash payload, not a device image, so it is not recognised.
    assert cs.verify_marelli_5x(bytes(0x4C000)) is None


def test_iawmiug3_reports_the_value_the_program_frame_carries():
    # 0x20000..0x7FFFF byte sum (@0x40550c-@0x405542).
    img = bytearray(cs.MIUG3_IMAGE_SIZE)
    img[0x20000:0x20003] = b'\x10\x20\x30'
    record = cs.verify_marelli_miug3(bytes(img))
    assert record['computed'] == 0x10 + 0x20 + 0x30
    assert record['start'] == 0x20000 and record['end'] == 0x7FFFF
    assert record['verdict'] == 'report-only'


def test_iawmiug3_ignores_everything_outside_its_window():
    img = bytearray(cs.MIUG3_IMAGE_SIZE)
    img[0x00000:0x20000] = b'\xFF' * 0x20000
    assert cs.verify_marelli_miug3(bytes(img))['computed'] == 0


def test_iawmiug3_rejects_an_image_of_the_wrong_size():
    assert cs.verify_marelli_miug3(bytes(0x40000)) is None


# ------------------------------------------------------- registry invariants
def test_report_only_families_are_not_dressed_up_as_verifiers():
    # A VERIFIERS entry implies a stored value and a repairer. The program-frame
    # families have neither, so they must live only in PROGRAM_FRAME_CHECKS.
    assert 'marelli_5x' not in cs.VERIFIERS
    assert 'marelli_miug3' not in cs.VERIFIERS
    assert set(cs.PROGRAM_FRAME_CHECKS) == {'marelli_5x', 'marelli_miug3'}
    assert set(cs.REPAIRERS) == set(cs.VERIFIERS)


def test_every_marelli_family_carries_its_confirmation_status():
    for family in ('marelli_7sm', 'marelli_5x', 'marelli_miug3', 'marelli_15x'):
        assert family in cs.ALGORITHM_METADATA
        meta = cs.ALGORITHM_METADATA[family]
        assert meta['tested'] == '', f'{family} has no bench-tested image yet'
        assert meta['confirmation'], f'{family} must say what confirmed the algorithm'
        assert 'disassembly' in meta['confirmation']


def test_registry_sizes_match_the_re_targets_workbench_row():
    # docs/REVERSE_ENGINEERING_TARGETS.md quotes these counts in its workbench
    # row; when a family is added, both that row and this pin must move together.
    assert len(cs.VERIFIERS) == 11
    assert len(cs.PROGRAM_FRAME_CHECKS) == 2
    assert set(cs.REPAIRERS) == set(cs.VERIFIERS)


def test_verify_image_reports_program_frame_families_without_an_ok_verdict():
    records = cs.verify_image(bytes(0x50000))
    assert 'marelli_5x' in records
    assert 'ok' not in records['marelli_5x']
