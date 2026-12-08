"""Bounded offline binary import reference, not ECU admission or integrity proof.

Caller owns the stream and supplies an independently chosen expected extent.
No writer, vendor execution, transport, format/identity inference or zero padding.
"""
import argparse
import hashlib
import json
from pathlib import Path

MAX_IMAGE_BYTES = 65536  # Local resource policy, not a discovered ECU limit.


class ImageReadError(ValueError):
    def __init__(self, code, observed):
        super().__init__(code)
        self.code = code
        self.observed = observed


def read_exact_image(stream, expected_size):
    """Consume a blocking binary stream through EOF; return immutable complete bytes.

    Does not seek, trust file metadata, close a caller resource, retry exceptions,
    or retain partial output on failure. Underlying blocking time is unbounded;
    this local-file reference is not suitable for sockets or untrusted producers.
    """
    if type(expected_size) is not int or not 1 <= expected_size <= MAX_IMAGE_BYTES:
        raise ImageReadError('invalid_expected_extent', 0)
    data = bytearray()
    while True:
        # One extra byte detects an overlong image without unbounded allocation.
        limit = min(4096, expected_size + 1 - len(data))
        try:
            chunk = stream.read(limit)
        except OSError as error:
            raise ImageReadError('read_failed', len(data)) from error
        if not isinstance(chunk, bytes) or len(chunk) > limit:
            raise ImageReadError('invalid_read_result', len(data))
        if not chunk:
            if len(data) != expected_size:
                raise ImageReadError('premature_eof', len(data))
            return bytes(data)
        data.extend(chunk)
        if len(data) > expected_size:
            raise ImageReadError('excess_data', len(data))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('--expected-size', required=True, type=int)
    args = parser.parse_args()
    try:
        with args.image.open('rb') as stream:
            data = read_exact_image(stream, args.expected_size)
    except (ImageReadError, OSError) as error:
        print(json.dumps({'status': 'rejected',
                          'reason': error.code if isinstance(error, ImageReadError) else 'open_or_close_failed',
                          'observed_bytes': error.observed if isinstance(error, ImageReadError) else None}))
        return 1
    print(json.dumps({'status': 'complete_offline_extent', 'size': len(data),
                      'sha256': hashlib.sha256(data).hexdigest(),
                      'expected_extent_authority': 'caller_supplied',
                      'identity_authenticated': False, 'calibration_integrity_verified': False,
                      'full_firmware_proven': False, 'programming_authorized': False}, sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
