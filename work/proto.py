"""Reference sketch of the GuzziDiag V0.61 transaction layer.

NOT TESTED, NOT A PORT. This module exists only to make the byte-level
contract in SPEC.md executable: it shows how the frame struct, the purge
step and the DID read are wired together, and it marks the two places
where the binaries do not give enough information (the write framing and
the response envelope).

Derived from `GuzziDiag_V0.61.exe`; see `SPEC.md` for the evidence grade
of every constant below. Nothing here is hardware-tested. The service
vocabulary is corroborated by an external IAW 5AM capture (`SPEC.md`
§14); the write path is not, and remains the open part of the contract.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

# --- constants (SPEC.md §1, §10) -------------------------------------------
BAUD = 1200                      # generic bring-up, divisor 0x4b0 in 0x43d4a0
TYPE5_BAUD = 10400               # 0x28a0 pushed by 0x41a4fc
BLOCK5_BAUD = 7812               # 0x1e84 pushed by 0x405497
READ_TIMEOUT_MS = 100            # SetCommTimeouts field 0x64
PURGE_RETRY_MS = 10              # Sleep in 0x40d18c / 0x403ef4
HANDSHAKE_SLEEP_MS = 28          # Sleep after magic, 0x43f5ba
PRE_COMMAND_SLEEP_MS = 555       # Sleep(0x22b), 0x40521b
READBACK_DUMP_LEN = 350          # 0x15e, 0x4055e5

# --- handshake magic (SPEC.md §5.3) ----------------------------------------
MAGIC_V2 = b"2zlp"               # 0x706c7a32, transmitted by 0x43f580
MAGIC_V1 = b"1zlp"               # 0x706c7a31, accepted from ECU/file

# --- transaction struct (SPEC.md §4) ---------------------------------------
FRAME_LEN = 28


@dataclass
class Transaction:
    """Mirror of the 28-byte global at 0x474384.

    Only ``payload`` and the length fields are meaningful on the wire; the
    rest of the struct is bookkeeping the firmware uses internally.
    """

    length: int = 0          # +0x00, overwritten by the transmit helper
    status: int = 0xFFFFFFFF  # +0x04, 0xffffffff = no error
    declared_len: int = 0    # +0x08, set by frame builders
    service: int = 0         # +0x0c
    did: int = 0             # +0x0d
    third: int = 0           # +0x0e
    arg1: int = 0xFFFFFFFF   # +0x10
    arg2: int = 0xFFFFFFFF   # +0x14
    sequence: int = 0        # +0x18
    write_len: int = 0       # +0x1c

    # -- frame construction -------------------------------------------------
    def build(self, service: int, did: int | None = None, third: int | None = None,
              payload: bytes | None = None) -> bytes:
        """Return the exact byte string handed to WriteFile.

        O: builders set +0x08 and +0x0c/+0x0d (e.g. 0x403901, 0x40c213).
        D: only the payload bytes are written, not the 28-byte struct.
        """
        if payload is not None:
            return payload
        body = bytearray([service])
        if did is not None:
            body.append(did)
        if third is not None:
            body.append(third)
        self.declared_len = len(body)
        self.length = len(body)
        self.service = service
        self.did = did or 0
        self.third = third or 0
        return bytes(body)

    def to_wire(self) -> bytes:
        """Payload bytes as they appear on the serial line."""
        return self.build(self.service, self.did, self.third)


# --- transaction steps ------------------------------------------------------
def purge(handle, read_clear_comm_error, escape_comm_function,
          sleep, retries: int = 5) -> bool:
    """0x403e43 / 0x40d0db: purge both directions, then wait for in-queue 0."""
    escape_comm_function(handle, 0x0002)          # PURGE_RXABORT|PURGE_TXABORT
    for _ in range(retries):
        pending = read_clear_comm_error(handle)
        if pending == 0:
            return True
        sleep(PURGE_RETRY_MS)
    return False


# The two primitives below are intentionally abstract: the firmware reaches
# them through the driver object (SPEC.md §2.3), so a port binds its own
# implementation rather than calling these stubs.
def write_exact(handle, data: bytes) -> None:
    """Port hook for 0x43d67b (WriteFile of the payload bytes)."""
    raise NotImplementedError("bind to your serial driver")


def read_exact(handle, length: int) -> bytes:
    """Port hook for 0x43d467 (ReadFile of `length` bytes)."""
    raise NotImplementedError("bind to your serial driver")


def read_did(handle, did: int, purge_fn) -> int:
    """One ReadDataByLocalIdentifier exchange; returns the 16-bit value.

    O: request `21 <DID>` (0x403901); the response value is assembled
       big-endian from response[0x1d] and response[0x1e] (0x403930-0x403944).
    U: the leading bytes of the response envelope are not decoded, so a
       real implementation must keep the raw buffer to validate framing.
    """
    if not purge_fn():
        raise RuntimeError("purge failed")
    tx = Transaction()
    tx.build(0x21, did)
    write_exact(handle, tx.to_wire())
    response = read_exact(handle, 0x20)   # envelope is at least 0x1f bytes
    return (response[0x1D] << 8) | response[0x1E]


# --- identification sequence ------------------------------------------------
IDENTIFICATION_DIDS = (0x97, 0x82, 0x36, 0x37, 0x33, 0x34)

# --- explicitly unresolved -------------------------------------------------
# 1. Write framing. No 0x36 (or other write-memory) service byte appears in
#    the frame builder; the write path is board-driver specific and emits
#    0x0F / 0xAA / 0xCC control bytes plus block writes of `count` bytes
#    from a destination buffer + 4 (SPEC.md §7).
# 2. Security access. No 0x27 seed/key exchange is evidenced (SPEC.md §8).
# 3. Integrity. An additive accumulator exists in the block transform but
#    is not tied to a comparison (SPEC.md §9).
