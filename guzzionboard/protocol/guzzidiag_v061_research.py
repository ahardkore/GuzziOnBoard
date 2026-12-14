"""Offline-only observations from GuzziDiag V0.61; not a protocol driver.

No wire encoder, response parser, I/O or ECU operation is provided. Offsets
refer to the in-memory transaction descriptor, not an ECU response. See
``docs/research/guzzidiag-v061/README.md`` for evidence and limitations.
"""
from __future__ import annotations

# O: immediates assigned by traced request builders. DID semantics are unknown.
TRACED_LOCAL_IDENTIFIERS = frozenset((0x33, 0x34, 0x36, 0x37, 0x58, 0x82, 0x97))


def local_identifier_payload(identifier: int) -> bytes:
    """Build the two bytes in the descriptor, *not* a complete wire frame.

    O: service 0x21 and the specified identifier were stored at +0x0c and
    +0x0d by separate builders. Caller input is restricted to traced examples.
    """
    if isinstance(identifier, bool) or not isinstance(identifier, int):
        raise TypeError("identifier must be an integer")
    if identifier not in TRACED_LOCAL_IDENTIFIERS:
        raise ValueError("identifier is not among the traced examples")
    return bytes((0x21, identifier))


def descriptor_value(descriptor: bytes) -> int:
    """Extract the observed big-endian word at descriptor offsets 0x1d/0x1e.

    This does not parse a response or check success, freshness, length fields,
    source, integrity, or meaning. Accept only snapshots from an independent
    source that has established those preconditions; the descriptor may extend
    beyond the initially enumerated 28-byte portion.
    """
    if len(descriptor) < 0x1f:
        raise ValueError("descriptor snapshot must include offsets 0x1d and 0x1e")
    return int.from_bytes(descriptor[0x1d:0x1f], "big")


def container_magic(prefix: bytes) -> str:
    """Identify an observed four-byte file magic; do not validate the image.

    O: file validator 0x43f5e4 reads four bytes and compares these values.
    This is not proof that remaining content is valid, safe, or compatible.
    """
    magic = bytes(prefix[:4])
    if magic not in (b"1zlp", b"2zlp"):
        raise ValueError("unrecognised or incomplete four-byte magic")
    return magic.decode("ascii")


def mode2_accumulator(data: bytes) -> int:
    """Model observed 0x10 + byte sum modulo 256, not a wire checksum.

    O/D: byte-wise accumulation in the 0x40aa3d mode-2 path. Its location
    relative to the actual transmitted bytes and its role are unresolved.
    """
    return (0x10 + sum(data)) & 0xff
