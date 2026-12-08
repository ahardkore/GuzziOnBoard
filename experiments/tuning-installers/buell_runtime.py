"""Offline Buell runtime-frame validation derived from pinned protocol evidence.

EcmDroid logs store complete ECU reply frames, not bare payloads. Corresponding
requests and acquisition authenticity are not present. No ECU/target execution.
"""
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal
from functools import reduce
from operator import xor
import struct


@dataclass(frozen=True)
class RuntimeRecord:
    number: int
    ticks: int
    frame: bytes
    errors: tuple


def records(data, prefix, width):
    if type(width) is not int or not 9 <= width <= 262:
        raise ValueError('Runtime frame width outside protocol bounds')
    if len(prefix) != 5 or data[:5] != prefix.encode('ascii'):
        raise ValueError('Unexpected runtime-log prefix')
    count = (len(data) - 5) // (width + 4)
    for index in range(count):
        offset = 5 + index * (width + 4)
        ticks, = struct.unpack_from('>i', data, offset)
        frame = data[offset + 4:offset + 4 + width]
        errors = []
        if frame[:3] != bytes((1, 0x42, 0)):
            errors.append('header_address')
        if frame[3] + 7 != width:
            errors.append('declared_length')
        if frame[4:6] != b'\xff\x02' or frame[-2] != 3:
            errors.append('delimiters')
        if frame[6] != 6:
            errors.append('status')
        if reduce(xor, frame[1:-1], 0) != frame[-1]:
            errors.append('xor')
        yield RuntimeRecord(index + 1, ticks, frame, tuple(errors))


def log_summary(data, prefix, width):
    errors = Counter({key: 0 for key in ('header_address', 'declared_length', 'delimiters', 'status', 'xor')})
    count = clean = backwards = negative = 0
    previous = None
    first = last = low = high = None
    examples = []
    for record in records(data, prefix, width):
        count += 1
        clean += not record.errors
        errors.update(record.errors)
        if previous is not None and record.ticks < previous:
            backwards += 1
            if len(examples) < 16:
                examples.append({'record': record.number, 'previous_ticks': previous, 'ticks': record.ticks})
        negative += record.ticks < 0
        if first is None:
            first = record.ticks
            low = high = first
        last = record.ticks
        low, high = min(low, last), max(high, last)
        previous = record.ticks
    return {'prefix': prefix, 'frame_bytes': width, 'timestamp_bytes': 4,
            'complete_records': count, 'trailing_bytes': (len(data) - 5) % (width + 4),
            'clean_reply_frames': clean, 'frame_error_counts': dict(errors),
            'timestamps': {'signed_big_endian_ticks': True, 'current_converter_ticks_per_second': 100,
                           'first': first, 'last': last, 'minimum': low, 'maximum': high,
                           'negative_count': negative, 'backwards_count': backwards,
                           'backwards_examples': examples},
            'scope': 'complete ECU runtime reply frames, without corresponding requests'}


def scalar(record, row):
    """Decode only a validated record, using full-frame offsets without padding."""
    if not isinstance(record, RuntimeRecord) or record.errors:
        raise ValueError('Scalar requires a validated runtime reply record')
    frame = record.frame
    if row.get('type') != 'Scalar':
        raise ValueError('Only declared Scalar rows supported')
    offset, size = int(row['offset']), int(row['size'])
    if offset < 7 or size not in (1, 2) or offset + size > len(frame) - 2:
        raise ValueError('Scalar outside runtime payload')
    raw = int.from_bytes(frame[offset:offset + size], 'little')
    scale, translate = Decimal(row['scale']), Decimal(row['translate'])
    if not scale.is_finite() or not translate.is_finite():
        raise ValueError('Nonfinite scalar declaration')
    return Decimal(raw) * scale + translate
