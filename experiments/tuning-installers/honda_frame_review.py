"""Strict offline Honda envelope review, not a programming ACK decoder.

A structurally valid response is not a positive acknowledgment. No known
write/recovery response contract is supplied by this experiment.
"""


def review_frame(raw, expected_type):
    if not isinstance(raw, bytes) or not isinstance(expected_type, bytes) or not expected_type:
        raise ValueError('immutable frame and explicit nonempty type required')
    header = len(expected_type)
    if len(raw) < header + 2 or len(raw) > 255:
        raise ValueError('frame extent outside one-byte length envelope')
    if raw[header] != len(raw):
        raise ValueError('declared length differs from complete frame')
    if raw[:header] != expected_type:
        raise ValueError('unexpected response type')
    if sum(raw) & 255:
        raise ValueError('frame checksum mismatch')
    return {'type_hex': expected_type.hex(), 'length': len(raw),
            'payload_hex': raw[header+1:-1].hex(),
            'envelope_valid': True, 'positive_acknowledgment_established': False}
