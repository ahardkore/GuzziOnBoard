"""Pinned selected-method wire probes and strict offline reply parser.

No serial imports, transport, write implementation, or ECU execution. Parser is
an independent candidate policy, not an assertion of device behavior.
"""
import ast
import hashlib
from types import SimpleNamespace

from buell_repo_check import CONNECTION_SHA256


def reply(data=b''):
    """Synthetic stock-address ACK frame using pinned build_pdu XOR convention."""
    frame = bytes((1, 0x42, 0, len(data)+2, 0xff, 2, 6)) + data + b'\x03'
    checksum = 0
    for value in frame[1:]:
        checksum ^= value
    return frame + bytes((checksum,))


def parse_reply(frame, expected_length):
    """Check exact extent, direction, delimiters, ACK and XOR; no authentication.

    ACK frames carry no requested page/offset or transaction identifier. Even a
    valid frame cannot establish that it belongs to this request, nor durability.
    """
    if type(expected_length) is not int or not 0 <= expected_length <= 16:
        raise ValueError('expected payload length must be an integer in 0..16')
    if not isinstance(frame, bytes) or len(frame) != expected_length + 9:
        raise ValueError('reply extent')
    if frame[:6] != bytes((1, 0x42, 0, expected_length+2, 0xff, 2)):
        raise ValueError('reply header')
    if frame[6] != 6 or frame[-2] != 3:
        raise ValueError('reply ACK or terminator')
    checksum = 0
    for value in frame[1:]:
        checksum ^= value
    if checksum:
        raise ValueError('reply XOR')
    return frame[7:-2]


def selected_reader(data):
    """Compile only reviewed AST nodes after digest check, omitting module init."""
    if hashlib.sha256(data).hexdigest() != CONNECTION_SHA256:
        raise ValueError('Unreviewed connection source')
    tree = ast.parse(data)
    owner, = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'DDFI2Connection']
    method, = [n for n in owner.body if isinstance(n, ast.FunctionDef) and n.name == 'read_eeprom_page']
    builder, = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'build_pdu']
    namespace = dict(SOH=1, EOH=255, SOT=2, EOT=3, DROID_ID=0,
                     STOCK_ECM_ID=0x42, CMD_GET=0x52, ACK=6)
    exec(compile(ast.Module(body=[builder, method], type_ignores=[]), '<pinned-buell-reader>', 'exec'), namespace)
    return namespace['read_eeprom_page']


def probe(data):
    read = selected_reader(data)
    good = reply(b'\xa5'*16)
    variants = {'valid': good}
    for name, position in (('bad_xor', -1), ('bad_eot', -2),
                           ('wrong_destination', 2), ('wrong_source', 1)):
        modified = bytearray(good)
        modified[position] ^= 1
        variants[name] = bytes(modified)
    variants['short_payload'] = reply(b'\xa5'*15)
    variants['nack'] = good[:6] + b'\x15' + good[7:]
    cases = []
    for name, frame in variants.items():
        parts = iter((frame[:6], frame[6:]))
        stub = SimpleNamespace(_send=lambda request: None,
                               _read_exact=lambda *args: next(parts),
                               logger=SimpleNamespace(error=lambda *args: None))
        result = read(stub, 1, 0, 16)
        try:
            parse_reply(frame, 16)
            checked = True
        except ValueError:
            checked = False
        cases.append({'case': name, 'pinned_reader_accepted': result is not None,
                      'checked_parser_accepted': checked})
    return {'schema_version': 1, 'source_sha256': CONNECTION_SHA256,
            'scope': 'selected pinned Python reader with in-memory reply stubs',
            'cases': cases, 'physical_behavior_proven': False,
            'same_length_stale_ack_distinguishable': False,
            'calibration_integrity_established': False, 'programming_authorized': False}
