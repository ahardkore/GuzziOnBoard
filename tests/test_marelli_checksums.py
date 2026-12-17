"""Marelli / GuzziDiag checksum families: algorithm, verdict shape and refusals.

Every expectation here traces to a code address in a GuzziDiag writer that ships
in ``vendor/guzzidiag/tools``. The derivation, the addresses and the list of
what is still unconfirmed against real firmware are in
``docs/GUZZIDIAG_BINARY_ANALYSIS.md``.

Most of these tests are written against the *transcription*, on synthetic
images: they prove the transcription is self-consistent, that repair only ever
touches the checksum bytes, and that the report-only families cannot be mistaken
for verified ones. Inventing an image would make the suite pin a guess, so the
synthetic ones stay synthetic.

Since 2026-12-07 the repository does hold one real 7SM read, and the last test
here uses it for the only thing it can prove: that the shipped rule reproduces
that image's own stored word from its own bytes. One hardware family, so it
confirms the arithmetic without confirming the family.
"""
from __future__ import annotations

import hashlib
import random
from pathlib import Path

import pytest

from guzzionboard import ecu_image_checksums as cs


# ---------------------------------------------------------------- 7SM
def _iaw7sm_image(seed: int = 3, size: int = cs.IAW7SM_IMAGE_SIZE) -> bytes:
    rnd = random.Random(seed)
    return bytes(rnd.randrange(256) for _ in range(size))


_STOCK_7SM = (
    Path(__file__).resolve().parents[1]
    / 'guzzionboard'
    / 'xdfs'
    / 'moto_guzzi'
    / 'hw310-6404DB51-2016Tuono-stock.bin'
)
_SKIP_NO_STOCK_7SM = pytest.mark.skipif(
    not _STOCK_7SM.exists(),
    reason='optional OEM 7SM binary fixture hw310-6404DB51-2016Tuono-stock.bin removed from repo',
)


@_SKIP_NO_STOCK_7SM
def test_iaw7sm_rule_reproduces_the_stock_hw310_read():
    # The one real 7SM image in the tree: an Aprilia Tuono V1100 (HW310, drawing
    # 6404DB51). A rule derived from the writer is only confirmed when it
    # reproduces what the ECU itself stored, so this pins the stock case rather
    # than a repaired synthetic one.
    image = (Path(__file__).resolve().parents[1] / 'guzzionboard' / 'xdfs' /
             'moto_guzzi' / 'hw310-6404DB51-2016Tuono-stock.bin').read_bytes()
    assert hashlib.sha256(image).hexdigest() == \
        '680517fbe4aef526e938bb3e0c2671416d7a673d14f352beceec9f851425fe4a'
    record = cs.verify_marelli_7sm(image)
    assert record['ok'] is True
    assert record['stored'] == record['computed'] == 0x8B00
    assert record['stored_complement'] == 0x74FF
    # the two further record pairs the definitions name are ECU-authored and hold
    # the same complement convention
    for first in (0x8FF9E, 0x8FFE2):
        a = int.from_bytes(image[first:first + 2], 'little')
        b = int.from_bytes(image[first + 2:first + 4], 'little')
        assert (a + b) & 0xFFFF == 0xFFFF
    metadata = cs.ALGORITHM_METADATA['marelli_7sm']
    assert 'hw310-6404DB51' in ' '.join(str(v) for v in metadata.values())

@_SKIP_NO_STOCK_7SM
def test_iaw7sm_program_sum_and_encoding_of_the_stock_read():
    # The writer sums the program region *after* stamping the checksum and
    # carries that sum in `31 C5` (0x404f6b -> 0x407058). On the stock image the
    # real routine yields 0x5BFE, and the transfer encoding it applies is the
    # 5AM transform, byte for byte (verify_7sm_upload_path.py).
    from guzzionboard import firmware as fw

    image = (Path(__file__).resolve().parents[1] / 'guzzionboard' / 'xdfs' /
             'moto_guzzi' / 'hw310-6404DB51-2016Tuono-stock.bin').read_bytes()
    assert fw.iaw7sm_program_sum(image) == 0x5BFE
    encoded = fw.iaw7sm_upload_region(image)
    assert len(encoded) == 0xAA000
    assert hashlib.sha256(encoded).hexdigest() == \
        'c679648bf8e1d0e950faa443e226c041a0b0d41b642993183fa21911d567d6b4'
    # the checksum words sit inside the summed region, so the sum covers them
    assert fw.iaw7sm_program_sum(cs.repair_marelli_7sm(image)) == \
        fw.iaw7sm_program_sum(image)


@_SKIP_NO_STOCK_7SM
def test_iaw7sm_admission_matches_the_writers_gate_and_label():
    # The writer's own two decisions, surfaced on the record: the twenty-entry
    # jump-table gate and the eleven-character hardware label.
    image = (Path(__file__).resolve().parents[1] / 'guzzionboard' / 'xdfs' /
             'moto_guzzi' / 'hw310-6404DB51-2016Tuono-stock.bin').read_bytes()
    admission = cs.iaw7sm_admission(image)
    assert admission['image_size_ok'] is True
    assert admission['plain_image'] is True
    assert admission['first_bad_index'] is None
    assert admission['hardware_label'] == 'IAW7SMHW310'
    assert admission['hardware_label_source'] == 'identification block'
    assert admission['program_sum'] == 0x5BFE
    assert admission['program_range'] == [0x6000, 0xAFFFF]
    assert cs.verify_marelli_7sm(image)['admission'] == admission


def _iaw7sm_plain_image(seed: int = 11) -> bytearray:
    """A synthetic image that passes the writer's gate (words 1..20 are 0x1FA)."""
    image = bytearray(_iaw7sm_image(seed))
    for index in range(1, 21):
        image[4 * index:4 * index + 2] = cs.IAW7SM_GATE_WORD.to_bytes(2, 'little')
    return image


def test_iaw7sm_admission_rejects_a_bad_table_word_and_a_wrong_size():
    assert cs.iaw7sm_admission(bytes(_iaw7sm_plain_image()))['plain_image'] is True
    bad = _iaw7sm_plain_image()
    bad[4 * 7:4 * 7 + 2] = (0x1FB).to_bytes(2, 'little')
    admission = cs.iaw7sm_admission(bytes(bad))
    assert admission['plain_image'] is False
    assert admission['first_bad_index'] == 7
    # entry 0 is not examined by the writer, so changing it changes nothing
    entry_zero = _iaw7sm_plain_image()
    entry_zero[0:2] = b'\x00\x00'
    assert cs.iaw7sm_admission(bytes(entry_zero))['plain_image'] is True
    small = cs.iaw7sm_admission(bytes(0x1000))
    assert small['image_size_ok'] is False and small['plain_image'] is False
    assert small['hardware_label'] is None and small['program_sum'] is None


def test_iaw7sm_admission_falls_back_to_the_boot_banner():
    image = _iaw7sm_plain_image()
    image[0x8FF60:0x90000] = bytes(0xA0)          # no identification block
    image[0x5FE0:0x6000] = b'\x00' * 12 + b'MM Boot7SM 64Mz r02\x00'
    admission = cs.iaw7sm_admission(bytes(image))
    assert admission['hardware_label'] == 'IAW7SMHW3xx'
    assert admission['hardware_label_source'] == 'boot banner'
    # the marker is seven bytes and one separator follows, so +8 is the token
    image[0x5FEF + 8:0x5FEF + 10] = b'50'
    assert cs.iaw7sm_admission(bytes(image))['hardware_label'] == 'IAW7SMHW1xx'
    # an image with neither block gets no label rather than an invented one
    bare = _iaw7sm_plain_image()
    bare[0x8FF60:0x90000] = bytes(0xA0)
    bare[0x5FE0:0x6000] = bytes(0x20)
    assert cs.iaw7sm_admission(bytes(bare))['hardware_label'] is None


def test_iaw7sm_inspection_carries_the_admission_block():
    image = cs.repair_marelli_7sm(bytes(_iaw7sm_plain_image()))
    rows = {r['family']: r for r in cs.inspect_and_propose(image)}
    assert rows['marelli_7sm']['admission']['plain_image'] is True
    # the admission block is a 7SM fact and stays absent for every other family
    assert all(r['admission'] is None for name, r in rows.items() if name != 'marelli_7sm')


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
    with pytest.raises(ValueError, match='cold jump vector'):
        cs.repair_marelli_15x(bytes(img))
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


# ---------------------------------------------------------------- MIU1

def _miu1_image(seed: int = 7, size: int = cs.MIU1_IMAGE_SIZE) -> bytearray:
    """A synthetic image carrying the writer's own upload header.

    The magic at 0x1FFF8 is not decoration: it is the admission gate
    :func:`verify_marelli_miu1` uses to tell a MIU1 file from a 0x50000 image
    of another family, so a fixture without it would be testing nothing.
    """
    rnd = random.Random(seed)
    img = bytearray(rnd.randrange(256) for _ in range(size))
    img[cs.MIU1_UPLOAD_MAGIC_OFFSET:cs.MIU1_UPLOAD_MAGIC_OFFSET + 8] = cs.MIU1_UPLOAD_MAGIC
    return img


def test_iawmiu1_sums_the_window_the_writer_walks():
    # IAWMIUWriter V0.01: 0x20000..0x4FFFE accumulated (@0x4059a5-@0x4059d9),
    # so 0x20000..0x4FFFD are the summed bytes. Words at 0x4FFFE are the
    # writer's own marker and value, and must not count.
    img = _miu1_image()
    record = cs.verify_marelli_miu1(bytes(img))
    assert record['computed'] == sum(img[0x20000:0x4FFFE]) & 0xFFFF
    assert record['start'] == 0x20000 and record['end'] == 0x4FFFD
    assert record['verdict'] == 'report-only'
    assert 'ok' not in record


def test_iawmiu1_ignores_everything_outside_its_window():
    img = bytearray(cs.MIU1_IMAGE_SIZE)
    img[cs.MIU1_UPLOAD_MAGIC_OFFSET:cs.MIU1_UPLOAD_MAGIC_OFFSET + 8] = cs.MIU1_UPLOAD_MAGIC
    img[0x00000:cs.MIU1_UPLOAD_MAGIC_OFFSET] = b'\xFF' * cs.MIU1_UPLOAD_MAGIC_OFFSET
    img[0x4FFFE:0x50000] = b'\xFF\xFF'
    assert cs.verify_marelli_miu1(bytes(img))['computed'] == 0


def test_iawmiu1_refuses_a_0x50000_file_it_cannot_prove_is_a_miu1():
    # A 0x50000 5AM image is the same size and its own sum window starts at
    # 0x4000, so size alone cannot separate the families. Without the writer's
    # upload magic the file is not claimed - and 5x still recognises it.
    plain = bytearray(0x50000)
    assert cs.verify_marelli_miu1(bytes(plain)) is None
    assert cs.verify_marelli_5x(bytes(plain)) is not None


def test_iawmiu1_rejects_a_size_the_writer_never_writes():
    # The writer's own geometry is 0x50000; 0x80000 is MIU G3's device.
    assert cs.verify_marelli_miu1(bytes(0x80000)) is None
    assert cs.verify_marelli_miu1(bytes(0x4C000)) is None


def test_the_miu1_window_is_the_miug3_window_one_device_smaller():
    # The two rules are the same writer lineage, so pin the relationship rather
    # than letting a later edit drift one of them silently.
    assert cs.MIU1_SUM_START == cs.MIUG3_SUM_START
    assert cs.MIUG3_IMAGE_SIZE - cs.MIUG3_SUM_END == 1
    assert cs.MIU1_IMAGE_SIZE - cs.MIU1_SUM_END == 3   # 0x4FFFE/0x4FFFF excluded
    assert cs.MIU1_IMAGE_SIZE == 0x50000


# ------------------------------------------------------- registry invariants
def test_report_only_families_are_not_dressed_up_as_verifiers():
    # A VERIFIERS entry implies a stored value and a repairer. The program-frame
    # families have neither, so they must live only in PROGRAM_FRAME_CHECKS.
    assert 'marelli_5x' not in cs.VERIFIERS
    assert 'marelli_miug3' not in cs.VERIFIERS
    assert 'marelli_miu1' not in cs.VERIFIERS
    assert set(cs.PROGRAM_FRAME_CHECKS) == {
        'marelli_5x', 'marelli_miug3', 'marelli_miu1'}
    assert set(cs.REPAIRERS) == set(cs.VERIFIERS)


def test_every_marelli_family_carries_its_confirmation_status():
    for family in ('marelli_7sm', 'marelli_5x', 'marelli_miug3', 'marelli_miu1',
                   'marelli_15x'):
        assert family in cs.ALGORITHM_METADATA
        meta = cs.ALGORITHM_METADATA[family]
        assert meta['tested'] == '', f'{family} has no bench-tested image yet'
        assert meta['confirmation'], f'{family} must say what confirmed the algorithm'
        assert 'disassembly' in meta['confirmation']


def test_registry_sizes_match_the_re_targets_workbench_row():
    # docs/REVERSE_ENGINEERING_TARGETS.md quotes these counts in its workbench
    # row; when a family is added, both that row and this pin must move together.
    assert len(cs.VERIFIERS) == 22
    assert len(cs.VERIFY_ONLY) == 1
    assert set(cs.VERIFY_ONLY) == {'yamaha_rl78'}
    assert len(cs.PROGRAM_FRAME_CHECKS) == 3
    assert set(cs.REPAIRERS) == set(cs.VERIFIERS)
    assert not (set(cs.VERIFY_ONLY) & set(cs.VERIFIERS))
    assert not (set(cs.VERIFY_ONLY) & set(cs.PROGRAM_FRAME_CHECKS))


def test_verify_image_reports_program_frame_families_without_an_ok_verdict():
    records = cs.verify_image(bytes(0x50000))
    assert 'marelli_5x' in records
    assert 'ok' not in records['marelli_5x']


def test_the_m3c_crc_matches_the_standard_modbus_vector():
    """An independent M3C implementation must agree on the same bytes.

    ``hardlinetek/OpenM3C`` verifies Continental M3C images with CRC-16/MODBUS
    over its descriptors and asserts ``0x4B37`` for ``b"123456789"``
    (``crates/m3c-core/src/checksum.rs``). That is the canonical check value for
    the algorithm, so this pins that our own table-driven version is the same
    CRC and not merely a CRC that happens to match on our fixtures.
    """
    from guzzionboard.ecu_image_checksums import _crc16_modbus

    assert _crc16_modbus(b"123456789", [(0, 8)]) == 0x4B37


def test_m3c_descriptors_are_found_only_in_a_size_that_fits_a_page_multiple():
    """A size is not an identity: the descriptor walk refuses what cannot be one.

    ``OpenM3C`` fixes the M3C flash size at 256 KiB. This project's walker is
    deliberately looser (it accepts any power-of-two multiple of the 0x4000 page),
    so the constraint worth stating is the one both agree on - the geometry.
    """
    from guzzionboard.ecu_image_checksums import _find_continental_m3c, _m3c_to_offset

    # A 256 KiB buffer of markers with no descriptor table finds nothing.
    assert _find_continental_m3c(b"\xff" * 0x40000) == []
    # A banked address maps into the window, and one outside it does not.
    assert _m3c_to_offset(0x00E08000, 0x40000) == 0
    assert _m3c_to_offset(0x00E07FFF, 0x40000) == -1
    assert _m3c_to_offset(0x01008000, 0x40000) == -1
