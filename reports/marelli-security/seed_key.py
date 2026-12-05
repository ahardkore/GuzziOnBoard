"""Offline research transcriptions; no transport, device access or capability enablement."""
MASK = 0xFFFFFFFF


def rol32(value, count):
    return ((value << count) | (value >> (32 - count))) & MASK


def ror32(value, count):
    return ((value >> count) | (value << (32 - count))) & MASK


def key_from_seed(seed: bytes, variant: int = 1) -> bytes:
    """Four wire-order bytes in/out. Variant is a binary selector, not an ECU ID.

    Writer V0.08: 1 -> VA 0x402caf; 2 -> VA 0x403190.
    Not independently capture-validated; never use as flashing authorization.
    """
    if not isinstance(seed, bytes) or len(seed) != 4:
        raise ValueError('seed must be exactly four bytes')
    value = int.from_bytes(seed, 'big')
    if variant == 1:
        for _ in range(7):
            value = rol32((value + 0x0EC253A8) & MASK, 2)
            value = rol32(value ^ 0x32269235, 1)
            if value & 1:
                value = ror32(value, 1) ^ 0x08A3E405
            value ^= 0x0A456B28
    elif variant == 2:
        for _ in range(13):
            value = ror32((value + 0x3A70B52F) & MASK, 14)
            value = rol32(value ^ 0x93257468, 11) ^ 0x84C1C072
    else:
        raise ValueError('unmapped selector')
    return value.to_bytes(4, 'big')


def _signed16(value):
    value &= 0xFFFF
    return value - 0x10000 if value & 0x8000 else value


def _schrage16(value, divisor, multiplier, subtraction, modulus):
    """Literal signed IDIV + 16-bit intermediate behaviour, not Python % semantics."""
    signed = _signed16(value)
    quotient = abs(signed) // divisor * (-1 if signed < 0 else 1)
    remainder = _signed16(signed - quotient * divisor)
    value = (multiplier * remainder - subtraction * quotient) & 0xFFFF
    if value & 0x8000:
        value = (value + modulus) & 0xFFFF
    return value


def miug3_key_from_seed(seed: bytes) -> bytes:
    """Offline candidate, writer 0x403218; no independent accepted ECU pair yet."""
    if not isinstance(seed, bytes) or len(seed) != 4:
        raise ValueError('seed must be exactly four bytes')

    def a(value):
        return _schrage16(value, 178, 170, 63, 30323)

    def b(value):
        return _schrage16(value, 177, 171, 2, 30269)

    def mix(value, constant):
        return (b((a(constant) + b(value)) & 0xFFFF) + a(value)) & 0xFFFF

    high = mix(int.from_bytes(seed[:2], 'big'), 0x1759)
    low = mix(int.from_bytes(seed[2:], 'big'), 0x1215)
    return high.to_bytes(2, 'big') + low.to_bytes(2, 'big')


def five_x_key_from_seed(seed: bytes) -> bytes:
    """5x Writer/Reader and MIU Reader arithmetic; not ECU acceptance evidence."""
    if len(seed) != 4:
        raise ValueError('seed must contain exactly four bytes')
    b0, b1, b2, b3 = seed
    return bytes(((((b3 << 8) | b2) // 0xA1) & 0xFF,
                  (((b0 << 8) | b1) % 0xC8) & 0xFF, 0x69, 0x27))


def mbc1_reader_key_from_seed(seed: bytes) -> bytes:
    """Called MBC1 and MIUG3 reader/EEPROM arithmetic; see MIUG3.md. No ECU confirmation."""
    if len(seed) != 4:
        raise ValueError('seed must contain exactly four bytes')
    b0, b1, b2, b3 = seed
    return bytes(((((b3 << 8) | b2) // 0xB1) & 0xFF,
                  (((b0 << 8) | b1) % 0xC8) & 0xFF, 0x37, 0x54))
