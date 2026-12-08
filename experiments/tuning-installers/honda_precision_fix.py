"""Reviewed zero-precision candidate for the pinned offline map module.

Never modifies the reference cache. A closed revision selector loads these
exact transformed bytes in the existing private experimental package only.
"""
import hashlib

REVISION = 'zero-precision-v1'
ORIGINAL_SHA256 = '0fd9675396222119338ad48c6e1d88620b4d24d1900ca15501f45e3aba9ae0a0'
CANDIDATE_SHA256 = '6381c00115d4729a00cd5b960a8d86551241d1676e1a36123800f799123afc76'
REPLACEMENTS = (
    ('decimalpl=_int(z_node.findtext("decimalpl")) or None',
     'decimalpl=_int(z_node.findtext("decimalpl"))'),
    ('decimalpl=_int(node.findtext("decimalpl")) or None',
     'decimalpl=_int(node.findtext("decimalpl"))'),
    ('round(value, self.decimalpl) if self.decimalpl else value',
     'round(value, self.decimalpl) if self.decimalpl is not None else value'),
)


def candidate_bytes(original):
    if hashlib.sha256(original).hexdigest() != ORIGINAL_SHA256:
        raise ValueError('precision candidate requires exact reviewed historical module')
    text = original.decode('utf-8')
    for before, after in REPLACEMENTS:
        if text.count(before) != 1:
            raise ValueError('unexpected precision producer/consumer shape')
        text = text.replace(before, after, 1)
    result = text.encode('utf-8')
    if hashlib.sha256(result).hexdigest() != CANDIDATE_SHA256:
        raise ValueError('precision candidate identity mismatch')
    return result
