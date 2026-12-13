"""The program-frame route computes a value and never claims a verdict.

Three Marelli families store no checksum in the image: the value is computed
from the flash payload and sent in the ``31 01`` routine-control frame that
precedes the write. That makes it computable and displayable, and it makes it
unverifiable offline -- only the ECU can accept or reject the frame. These tests
pin both halves, plus the ambiguity that made a naive implementation lie.
"""

from __future__ import annotations

import pytest

from guzzionboard import ecu_image_checksums as checks
from guzzionboard.tune_readiness import (
    _PROGRAM_FRAME_ALGORITHMS,
    program_frame_checksum,
)

#: The MIU1 upload marker at 0x1FFF8. A 0x50000 image carrying it is a valid
#: MIU1 window *and* a valid 5AM window, with different sums.
MIU1_MAGIC = bytes.fromhex("C20716336FEBB01D")
MAGIC_AT = 0x1FFF8


def _miu1_image() -> bytes:
    img = bytearray(0x50000)
    img[MAGIC_AT:MAGIC_AT + len(MIU1_MAGIC)] = MIU1_MAGIC
    return bytes(img)


def test_every_family_it_knows_is_a_program_frame_family():
    assert set(_PROGRAM_FRAME_ALGORITHMS) == set(checks.PROGRAM_FRAME_CHECKS)
    # Deliberate: these carry no ``ok`` verdict, so they must not be verifiers.
    assert not (set(_PROGRAM_FRAME_ALGORITHMS) & set(checks.VERIFIERS))


def test_a_5am_image_reports_a_value_and_refuses_to_be_verifiable():
    result = program_frame_checksum(bytes(0x40000))
    assert result["algorithm"] == "marelli_5x"
    assert result["ambiguous"] is False
    assert result["computed"] is not None
    assert result["verifiable_offline"] is False
    assert "only the ECU can confirm" in result["reason"]


def test_a_miug3_image_is_recognised_by_its_size():
    result = program_frame_checksum(bytes(0x80000))
    assert result["algorithm"] == "marelli_miug3"
    assert result["verifiable_offline"] is False


def test_an_image_no_family_recognises_computes_nothing():
    result = program_frame_checksum(bytes(0xB0000))
    assert result["algorithm"] is None
    assert result["computed"] is None
    assert result["candidates"] == []


def test_an_empty_image_computes_nothing():
    result = program_frame_checksum(b"")
    assert result["computed"] is None
    assert result["verifiable_offline"] is False


def test_an_ambiguous_image_reports_every_candidate_and_no_value():
    """The bug this replaces: a 0x50000 image was silently labelled 5AM.

    Both families legitimately claim these bytes, and their sums differ, so
    returning either one alone would report a number belonging to another ECU.
    """
    image = _miu1_image()
    result = program_frame_checksum(image)

    assert result["ambiguous"] is True
    assert result["algorithm"] is None
    assert result["computed"] is None
    assert result["verifiable_offline"] is False
    assert "more than one" in result["reason"]

    named = {c["algorithm"] for c in result["candidates"]}
    assert named == {"marelli_5x", "marelli_miu1"}


def test_the_two_candidate_sums_genuinely_differ():
    """If they agreed, picking one would be harmless and the guard pointless."""
    image = _miu1_image()
    result = program_frame_checksum(image)
    sums = {c["algorithm"]: c["computed"] for c in result["candidates"]}
    assert sums["marelli_5x"] != sums["marelli_miu1"]


def test_a_plain_0x50000_image_is_not_ambiguous():
    """The MIU1 verifier requires its magic, so a zero image is 5AM-only.

    Pinned because it is the case a zero-filled test fixture would get wrong:
    the ambiguity test above depends on the marker actually being written.
    """
    result = program_frame_checksum(bytes(0x50000))
    assert result["ambiguous"] is False
    assert result["algorithm"] == "marelli_5x"


def test_the_reported_windows_are_the_constants_not_a_second_copy():
    """The readiness label must quote the shipped windows, not restate them.

    These were hand-written once and two of the three were wrong (5AM claimed
    ``0x4000..end of the region`` and MIU1 claimed ``..0x4FFFE``). Quoting the
    constants makes that class of drift impossible rather than merely fixed.
    """
    five = _PROGRAM_FRAME_ALGORITHMS["marelli_5x"]
    assert f"0x{checks.IAW5X_SUM_START:04X}" in five
    for end in checks.IAW5X_SUM_WINDOWS.values():
        assert f"0x{end:04X}" in five

    miu1 = _PROGRAM_FRAME_ALGORITHMS["marelli_miu1"]
    assert f"0x{checks.MIU1_SUM_START:05X}" in miu1
    assert f"0x{checks.MIU1_SUM_END:05X}" in miu1

    miug3 = _PROGRAM_FRAME_ALGORITHMS["marelli_miug3"]
    assert f"0x{checks.MIUG3_SUM_START:05X}" in miug3
    assert f"0x{checks.MIUG3_SUM_END:05X}" in miug3


@pytest.mark.parametrize("family", sorted(_PROGRAM_FRAME_ALGORITHMS))
def test_no_family_can_ever_be_verifiable_offline(family):
    """A blanket assertion, because the tempting "fix" is to set it True."""
    for size in (0x40000, 0x50000, 0x80000):
        result = program_frame_checksum(bytes(size))
        if result.get("algorithm") == family:
            assert result["verifiable_offline"] is False
        for candidate in result.get("candidates", []):
            assert candidate["verifiable_offline"] is False
