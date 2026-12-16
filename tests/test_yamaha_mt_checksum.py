"""The Yamaha MT checksum: the only Yamaha calibration facts this project holds.

Upstream registers this algorithm as **confirmed** on five named images (MT-25
2019, MT-07 2014-16, MT-07 2020 at 896 KiB, MT-07 2021, MT-09 SP 2019), and this
project ships a port of it - which, until now, had no test.  Two defects were
found by writing them, and both are pinned below so they cannot come back:

* the verifier reported the *stored* word next to the target, and the stored word
  is ``target - sum(every other word)``, not the target.  A corrected image
  therefore read as "stored 0xC6AF, target 0x5AA5, ok" - which is correct and
  looks broken.  It now reports ``computed`` as well and compares the two.
* ``repair_yamaha_mt`` indexed its target table by image size without checking
  it, so any other size raised ``KeyError`` instead of refusing.

The fixtures are synthetic: the algorithm is a structural relation over the whole
image, so a synthetic image tests it exactly as well as a real one, and no
third-party calibration is needed to do it.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from guzzionboard import ecu_image_checksums as cs

#: The two sizes and targets upstream records.  The 896 KiB target is upstream's
#: own note: confirmed on the MT-07 2020 image only.
TARGETS = {0x100000: 0x5AA5, 0xE0000: 0xE81F}


def _image(size: int, *, ident: bytes = b"MT07A04E") -> bytearray:
    """A Yamaha-MT-shaped image: plausible body, 8-char ID, 0x64 0x02 trailer."""
    img = bytearray(size)
    for i in range(min(size // 2, 0x40000)):
        img[i] = (i * 7 + 11) & 0xFF
    n = size
    img[n - 16:n - 8] = ident
    img[n - 12] = 0x59                      # 'Y', the marker upstream checks
    img[n - 6], img[n - 5] = 0x64, 0x02
    return img


@pytest.mark.parametrize("size,target", sorted(TARGETS.items()))
def test_a_repaired_image_verifies_and_says_what_it_should_be(size, target):
    img = cs.repair_yamaha_mt(bytes(_image(size)))
    report = cs.verify_yamaha_mt(img)
    assert report["ok"] is True
    assert report["target"] == target
    # The stored word equals `computed`, and the whole-image sum is the target.
    assert report["stored"] == report["computed"]
    assert report["word_sum"] == target


def test_the_stored_word_is_not_the_target_and_is_reported_honestly():
    """The defect this test was written for.

    On a real image the stored word is whatever makes the sum come out, so it is
    almost never 0x5AA5.  A reader who compares `stored` to `target` must be able
    to see `computed` beside it and get the same answer the verifier does.
    """
    report = cs.verify_yamaha_mt(cs.repair_yamaha_mt(bytes(_image(0x100000))))
    assert report["stored"] != report["target"], "this fixture should not sum to zero"
    assert report["computed"] == report["stored"]
    assert report["ok"] == (report["stored"] == report["computed"])


def test_one_edited_byte_breaks_it_and_repair_restores_it():
    fixed = cs.repair_yamaha_mt(bytes(_image(0x100000)))
    edited = bytearray(fixed)
    edited[0x1000] ^= 0xFF                  # a calibration byte, well inside the body
    assert cs.verify_yamaha_mt(bytes(edited))["ok"] is False
    again = cs.repair_yamaha_mt(bytes(edited))
    assert cs.verify_yamaha_mt(again)["ok"] is True
    assert again[0x1000] == edited[0x1000], "the repair must touch only the word"
    assert again[:0x1000] == fixed[:0x1000]


def test_the_repair_only_writes_the_two_checksum_bytes():
    fixed = cs.repair_yamaha_mt(bytes(_image(0xE0000)))
    stub = bytearray(fixed)
    stub[-8:-6] = b"\x00\x00"
    assert cs.verify_yamaha_mt(bytes(stub))["ok"] is False
    assert cs.repair_yamaha_mt(bytes(stub)) == fixed


def test_an_image_of_another_size_is_refused_not_crashed():
    """The second defect: KeyError instead of a refusal."""
    with pytest.raises(ValueError, match="not a Yamaha MT image"):
        cs.repair_yamaha_mt(bytes(0x80000))


def test_an_image_of_another_size_is_not_verified_at_all():
    """verify_* returns None for "not this family" - it never guesses."""
    assert cs.verify_yamaha_mt(bytes(0x80000)) is None


def test_a_missing_software_id_is_not_treated_as_a_yamaha_image():
    img = _image(0x100000)
    img[-16:-8] = b"--------"               # not the 0x30..0x5A character class
    assert cs.verify_yamaha_mt(bytes(img)) is None


def test_a_missing_y_marker_is_not_treated_as_a_yamaha_image():
    img = _image(0x100000)
    img[-12] = 0x00
    assert cs.verify_yamaha_mt(bytes(img)) is None


def test_a_missing_trailer_is_not_treated_as_a_yamaha_image():
    for offset, value in ((-6, 0x00), (-5, 0x00)):
        img = _image(0x100000)
        img[offset] = value
        assert cs.verify_yamaha_mt(bytes(img)) is None, (offset, value)
        with pytest.raises(ValueError, match="not a Yamaha MT image"):
            cs.repair_yamaha_mt(bytes(img))


def test_repair_refuses_right_size_image_without_id_or_y_marker():
    for size in TARGETS:
        with pytest.raises(ValueError, match="not a Yamaha MT image"):
            cs.repair_yamaha_mt(bytes(size))
        no_y = _image(size)
        no_y[-12] = ord("S")
        with pytest.raises(ValueError, match="not a Yamaha MT image"):
            cs.repair_yamaha_mt(bytes(no_y))


def test_the_family_is_registered_for_both_directions():
    assert cs.VERIFIERS["yamaha_mt"] is cs.verify_yamaha_mt
    assert cs.REPAIRERS["yamaha_mt"] is cs.repair_yamaha_mt
