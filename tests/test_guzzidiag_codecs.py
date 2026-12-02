"""Run the recovered GuzziDiag codec checks as part of the suite.

``docs/re/guzzidiag/test_iaw_codecs.py`` pins the codecs recovered from the
closed writers - the shared upload transform and its magic, and the four
checksum families - to the disassembly facts they were read from. That file
lives outside pytest's configured ``testpaths``, so on its own it never ran in
CI: a check that only runs when someone remembers to invoke it is a check that
is already broken.

This collects those checks into the suite *without* moving or copying them, so
the reverse-engineering bundle stays the single source of truth for what was
recovered and where each fact sits in the binary. The in-tree implementations
these checks describe live in ``guzzionboard/ecu_image_checksums.py`` and are
pinned separately by ``tests/test_marelli_checksums.py``.

The bundle's own ``README.md`` documents two other ways to run the same checks:
``python3 docs/re/guzzidiag/test_iaw_codecs_runner.py`` (no pytest needed) and
``python3 -m pytest docs/re/guzzidiag/test_iaw_codecs.py``. Both still work.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BUNDLE = ROOT / "docs" / "re" / "guzzidiag"
CHECKS = BUNDLE / "test_iaw_codecs.py"

# Written against 16 checks. If the bundle loses or renames one, the gate below
# narrows silently and still reports green, so the count is asserted too.
EXPECTED_CHECKS = 16


def _load_bundle_checks() -> list[tuple[str, object]]:
    """Import the bundle's check module by path and return its ``test_*`` callables.

    The module puts its own directory on ``sys.path`` to import ``iaw_codecs``.
    That entry is removed again afterwards: ``iaw_codecs`` is cached in
    ``sys.modules`` and the checks hold their own reference to it, so leaving a
    path into ``docs/`` on ``sys.path`` for the rest of a 2,000-test session
    would only give an unrelated module a chance to be shadowed.
    """
    spec = importlib.util.spec_from_file_location("guzzidiag_iaw_codec_checks", CHECKS)
    module = importlib.util.module_from_spec(spec)
    saved_path = list(sys.path)
    try:
        spec.loader.exec_module(module)
    finally:
        sys.path[:] = saved_path
    return sorted(
        (name, getattr(module, name))
        for name in vars(module)
        if name.startswith("test_") and callable(getattr(module, name))
    )


CODEC_CHECKS = _load_bundle_checks()


def test_the_re_bundle_is_present_and_still_ships_its_checks():
    """The gate below is only as wide as the bundle, so pin both."""
    assert CHECKS.is_file(), f"missing {CHECKS.relative_to(ROOT)}"
    assert (BUNDLE / "iaw_codecs.py").is_file(), "missing the recovered codecs"
    assert len(CODEC_CHECKS) == EXPECTED_CHECKS, (
        f"expected {EXPECTED_CHECKS} recovered-codec checks, found {len(CODEC_CHECKS)}: "
        f"{[name for name, _ in CODEC_CHECKS]}. Update EXPECTED_CHECKS only if the "
        "bundle deliberately gained or dropped one."
    )


@pytest.mark.parametrize(
    ("name", "check"),
    CODEC_CHECKS,
    ids=[name for name, _ in CODEC_CHECKS],
)
def test_recovered_codec_check(name, check):
    """One recovered codec fact, as pinned by the reverse-engineering bundle."""
    check()
