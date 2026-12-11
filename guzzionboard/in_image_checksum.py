"""Missing in-image checksums, told apart from unimplemented ones.

The readiness report has one word, ``unavailable``, for two very different
situations:

* **unimplemented** - an image carries a checksum field, the field is real, and
  this project has not implemented the algorithm (Kawasaki, most Denso parts);
* **absent** - the hardware has no in-image calibration checksum at all, and
  nothing in the image needs updating after an edit (Buell DDFI EEPROM).

Reporting both as "unavailable" teaches a reader that the first is a gap in this
project when it may be a property of the hardware, and it teaches them that the
second is worth waiting for when there is nothing to wait for.  It also flattens
a safety difference: a family with an unverified checksum field can reject an
edit, and a family with no checksum field cannot be *verified* to accept one -
those are different risks and must not read the same.

This module records a verdict per family, with the evidence for it, and refuses
to let anything be recorded as ``absent`` on one image alone.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SCHEMA = "guzzionboard.in-image-checksum/v1"

#: The only two verdicts a family can carry.  ``unimplemented`` is a statement
#: about this project; ``absent`` is a statement about the hardware and needs
#: far more evidence, because being wrong here means shipping an edit that the
#: ECU will refuse - or worse, accept while it is corrupt.
VERDICTS = ("absent", "unimplemented")

#: How many independent images a family must have before ``absent`` may be
#: recorded.  One image cannot tell "no checksum exists" apart from "this image's
#: checksum happens to be zero, or lives somewhere this scan did not look".
MIN_IMAGES_FOR_ABSENT = 2

CATALOG = Path(__file__).resolve().parent / "catalog" / "in_image_checksum.json"


class ChecksumEvidenceError(ValueError):
    """A recorded verdict does not meet its own evidence bar."""


@dataclass(frozen=True)
class Verdict:
    family: str
    verdict: str
    images_checked: int
    method: str
    evidence: tuple[str, ...]
    limits: tuple[str, ...]
    #: Set when this project ships a working implementation of the family's
    #: algorithm.  ``absent`` and ``unimplemented`` both leave it empty.
    algorithm: str = ""
    #: Byte sizes the algorithm above was actually verified on.  Empty means the
    #: record makes no size claim, which is the honest state for a port tested
    #: only against upstream's images.
    covers_sizes: tuple[int, ...] = ()
    #: Evidence that the family's hardware ships more than one checksum layout.
    #: A definition added for one of these is NOT covered by the family verdict,
    #: however good the algorithm is: the same make can carry a different rule.
    uncovered: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "family": self.family,
            "verdict": self.verdict,
            "images_checked": self.images_checked,
            "method": self.method,
            "evidence": list(self.evidence),
            "limits": list(self.limits),
            "algorithm": self.algorithm or None,
            "covers_sizes": list(self.covers_sizes),
            "uncovered": list(self.uncovered),
            "claim": (
                "this hardware stores no image checksum: an edited EEPROM needs "
                "nothing recomputed, and nothing in this project can certify one"
                if self.verdict == "absent" else
                f"the family's checksum is implemented here ({self.algorithm}) and "
                "can be verified and repaired on a local image"
                if self.algorithm else
                "a checksum field exists and this project has not implemented "
                "its algorithm: an edited image cannot be certified here"
            ),
        }


def _load() -> list[dict[str, Any]]:
    if not CATALOG.exists():
        return []
    return json.loads(CATALOG.read_text(encoding="utf-8"))["families"]


def load_verdicts() -> list[Verdict]:
    """Every recorded verdict, validated against its own evidence bar."""
    out = []
    for row in _load():
        family = str(row.get("family") or "").strip()
        verdict = str(row.get("verdict") or "").strip()
        if verdict not in VERDICTS:
            raise ChecksumEvidenceError(
                f"{family or '<unnamed>'}: verdict {verdict!r} is not one of {VERDICTS}")
        images = row.get("images_checked")
        if not isinstance(images, int) or isinstance(images, bool) or images < 0:
            raise ChecksumEvidenceError(f"{family}: images_checked must be an integer >= 0")
        if verdict == "unimplemented" and images == 0 and len(str(row.get("basis") or "").strip()) < 20:
            raise ChecksumEvidenceError(
                f"{family}: an 'unimplemented' verdict with no image examined must "
                "say in 'basis' how the field's existence is known")
        if verdict == "absent" and images < MIN_IMAGES_FOR_ABSENT:
            raise ChecksumEvidenceError(
                f"{family}: 'absent' needs at least {MIN_IMAGES_FOR_ABSENT} "
                f"independent images, this record has {images}")
        if verdict == "absent" and not row.get("limits"):
            raise ChecksumEvidenceError(
                f"{family}: 'absent' must state what could still be outside the "
                "scan; a claim that nothing exists has to name its own edges")
        method = str(row.get("method") or "").strip()
        if len(method) < 20:
            raise ChecksumEvidenceError(f"{family}: record how the verdict was reached")
        evidence = tuple(str(item) for item in row.get("evidence") or ())
        if not evidence:
            raise ChecksumEvidenceError(f"{family}: a verdict needs at least one source")
        algorithm = str(row.get("algorithm") or "").strip()
        if algorithm:
            if verdict != "unimplemented":
                raise ChecksumEvidenceError(
                    f"{family}: an algorithm is only recorded for an "
                    f"'unimplemented' family, this one is {verdict!r}")
            from . import ecu_image_checksums

            if algorithm not in ecu_image_checksums.VERIFIERS:
                raise ChecksumEvidenceError(
                    f"{family}: {algorithm!r} is not a verifier this build ships")
        covers_sizes = []
        for size in row.get("covers_sizes") or ():
            if not isinstance(size, int) or isinstance(size, bool) or size <= 0:
                raise ChecksumEvidenceError(
                    f"{family}: covers_sizes must be positive byte counts, got {size!r}")
            covers_sizes.append(size)
        uncovered = tuple(str(item) for item in row.get("uncovered") or ())
        if covers_sizes and not algorithm:
            raise ChecksumEvidenceError(
                f"{family}: covers_sizes names what an algorithm was verified on, "
                "so it needs an algorithm")
        if uncovered and not algorithm:
            raise ChecksumEvidenceError(
                f"{family}: 'uncovered' qualifies an algorithm claim and means "
                "nothing without one")
        out.append(Verdict(family=family, verdict=verdict, images_checked=images,
                           method=method, evidence=evidence,
                           limits=tuple(str(item) for item in row.get("limits") or ()),
                           algorithm=algorithm,
                           covers_sizes=tuple(covers_sizes), uncovered=uncovered))
    return out


def verdict_for(family: str) -> Verdict | None:
    """The recorded verdict for one family, or ``None`` if none is recorded."""
    for verdict in load_verdicts():
        if verdict.family == family:
            return verdict
    return None


def summary() -> dict[str, Any]:
    verdicts = load_verdicts()
    return {
        "schema": SCHEMA,
        "families": len(verdicts),
        "absent": [v.family for v in verdicts if v.verdict == "absent"],
        "unimplemented": [v.family for v in verdicts if v.verdict == "unimplemented"],
        # A subset of the line above, listed apart because it is the only case
        # where "unimplemented" would understate this build: the algorithm runs.
        "implemented": {v.family: v.algorithm for v in verdicts if v.algorithm},
        # Families whose algorithm does not cover every image the make ships.
        "partially_covered": {v.family: list(v.uncovered)
                              for v in verdicts if v.uncovered},
        "minimum_images_for_absent": MIN_IMAGES_FOR_ABSENT,
        "note": (
            "'absent' is a claim about the hardware and is held to a higher bar "
            "than 'unimplemented', which is only a claim about this project."
        ),
    }


# -- the scan this project actually ran, kept rerunnable ---------------------

def _prefix_sums(data: bytes) -> tuple[list[int], list[int], list[int]]:
    n = len(data)
    p8 = [0] * (n + 1)
    p16be = [0] * (n + 1)
    p16le = [0] * (n + 1)
    for index, byte in enumerate(data):
        p8[index + 1] = p8[index] + byte
        p16be[index + 1] = p16be[index] + (byte << 8 if index % 2 == 0 else byte)
        p16le[index + 1] = p16le[index] + (byte if index % 2 == 0 else byte << 8)
    return p8, p16be, p16le


def stored_sum_candidates(data: bytes, *, minimum_span: int = 0x40) -> set[tuple[int, int, int, str]]:
    """Every ``(start, checksum_offset, width, algorithm)`` a file satisfies.

    A candidate is a span of at least ``minimum_span`` bytes whose byte sum or
    16-bit word sum, big- or little-endian, equals - or complements to zero - a
    value actually stored at the span's own tail.  Both stored-value conventions
    are tested: the sum of the span *before* the field, and the sum of the whole
    span with the field included.  This is deliberately the loosest
    useful test: a real checksum field is one of these, and the question this
    scan answers is whether *any* survives a cross-image filter.
    """
    n = len(data)
    p8, p16be, p16le = _prefix_sums(data)
    sums = {"sum8": p8, "sum16be": p16be, "sum16le": p16le}
    found: set[tuple[int, int, int, str]] = set()
    for start in range(n):
        for end in range(start + minimum_span, n + 1):
            for offset in (end - 1, end - 2, end - 4):
                if offset < start:
                    continue
                for width in (1, 2, 4):
                    if offset + width > n:
                        continue
                    mod = 1 << (8 * width)
                    value = int.from_bytes(data[offset:offset + width], "big")
                    for name, prefix in sums.items():
                        if name == "sum8" and width != 1:
                            continue
                        if name != "sum8" and width == 1:
                            continue
                        # Both conventions are real: some families store a value
                        # equal to the sum of the bytes *before* the field, and
                        # others store one that makes the sum of the whole span,
                        # field included, come to zero.  Testing only one of them
                        # would let "no checksum exists" mean "no checksum of the
                        # kind I happened to look for".
                        for total in (prefix[offset] - prefix[start],     # exclusive
                                      prefix[end] - prefix[start]):       # inclusive
                            if value == total % mod or (value + total) % mod == 0:
                                found.add((start, offset, width, name))
    return found


def shared_geometry(files: list[bytes]) -> list[tuple[int, int, int, str]]:
    """Candidates whose geometry - relative to each file's own end - is shared.

    Two images of *different* ECMs share a format but not their contents, so a
    stored checksum has to appear at the same distance from the end covering the
    same span in both.  Chance hits dominate any single-file scan; this filter is
    what turns it into a test.
    """
    if len(files) < 2:
        raise ChecksumEvidenceError("a shared-geometry scan needs at least two files")
    keys: list[set[tuple[int, int, int, str]]] = []
    for data in files:
        n = len(data)
        keys.append({(start, n - offset, width, algo)
                     for start, offset, width, algo in stored_sum_candidates(data)})
    common = keys[0]
    for other in keys[1:]:
        common &= other
    return sorted(common)


def random_control(files: list[bytes], *, seed: int = 1) -> int:
    """How many shared geometries random files of the same sizes produce.

    Without this number a shared count means nothing: on the Buell pair 362
    geometries were shared by the real images and 584 by equally sized random
    bytes, i.e. the real files share *fewer* than chance and there is no stored
    checksum to find.
    """
    import random

    rng = random.Random(seed)
    samples = [bytes(rng.randrange(256) for _ in range(len(data))) for data in files]
    return len(shared_geometry(samples))
