"""Offline 7SM Writer 0.08 data-transform transcription; no transport code.

VA 0x403d93. Not an ECU acceptance claim or programming implementation.
"""
ROTATIONS = (1, 1, 3, 5, 2, 6, 6, 4)
ADDITIONS = (0x88, 0xC7, 0x26, 0xA5, 0x6C, 0xEB, 0x0A, 0x66)
COMPLEMENT = (True, False, True, True, False, False, True, False)


def encode_transfer_region(data: bytes) -> bytes:
    """Transform a region; position zero is relative to THIS invocation.

    Input additions/subtraction wrap at eight bits before ROR8. Output is
    complemented at positions 0, 2, 3, 6. Caller uses one contiguous region,
    not a new invocation per negotiated transfer block.
    """
    result = bytearray(len(data))
    for index, byte in enumerate(data):
        position = index & 7
        value = (ADDITIONS[position] - byte if position == 7
                 else byte + ADDITIONS[position]) & 0xFF
        count = ROTATIONS[position]
        value = ((value >> count) | (value << (8 - count))) & 0xFF
        result[index] = value ^ (0xFF if COMPLEMENT[position] else 0)
    return bytes(result)
