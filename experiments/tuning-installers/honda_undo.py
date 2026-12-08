"""In-memory exact-byte undo receipts for offline research, never ECU writes.

Hashes bind the full source and candidate; optimistic spans preserve exact bytes
rather than inverting rounded engineering values. Not a signature or approval.
"""
import hashlib
import re


def digest(data):
    return hashlib.sha256(data).hexdigest()


def make_receipt(source, candidate, allowed_offsets):
    if len(source) != len(candidate):
        raise ValueError('extent changed')
    changed = [i for i, (a, b) in enumerate(zip(source, candidate)) if a != b]
    if not changed or not set(changed) <= set(allowed_offsets):
        raise ValueError('empty or out-of-scope change')
    runs = []
    for offset in changed:
        if runs and offset == runs[-1][1]:
            runs[-1][1] += 1
        else:
            runs.append([offset, offset + 1])
    return {'schema': 1, 'bytes': len(source), 'source_sha256': digest(source),
            'candidate_sha256': digest(candidate),
            'spans': [{'offset': a, 'before_hex': source[a:b].hex(),
                       'after_hex': candidate[a:b].hex()} for a, b in runs]}


def undo(candidate, receipt):
    if (receipt.get('schema') != 1 or type(receipt.get('bytes')) is not int
            or receipt['bytes'] != len(candidate)
            or receipt.get('candidate_sha256') != digest(candidate)):
        raise ValueError('candidate identity or receipt schema mismatch')
    spans = receipt.get('spans')
    if not isinstance(spans, list) or not spans:
        raise ValueError('missing undo spans')
    result = bytearray(candidate)
    end = 0
    for span in spans:
        if not isinstance(span, dict):
            raise ValueError('invalid span')
        offset = span.get('offset')
        values = []
        for key in ('before_hex', 'after_hex'):
            text = span.get(key)
            if not isinstance(text, str) or not re.fullmatch(r'(?:[0-9a-f]{2})+', text):
                raise ValueError('invalid span bytes')
            values.append(bytes.fromhex(text))
        before, after = values
        if (type(offset) is not int or offset < end or len(before) != len(after)
                or offset + len(after) > len(candidate) or before == after):
            raise ValueError('invalid, overlapping or unordered span')
        end = offset + len(after)
        if candidate[offset:end] != after:
            raise ValueError('span candidate bytes mismatch')
        result[offset:end] = before
    restored = bytes(result)
    if receipt.get('source_sha256') != digest(restored):
        raise ValueError('restored source digest mismatch')
    return restored
