"""AST-only replay of pinned HondaECU writer/parser with scripted raw replies.

No source imports, driver initialization, file writes, real time or ECU access.
Raw replies are invented adversarial fixtures, NOT captured ECU responses.
"""
import argparse
import ast
import hashlib
import io
import json
from pathlib import Path
import struct
from types import SimpleNamespace

from multifamily_check import DEFAULT_CACHE, HERE, verified
from honda_frame_review import review_frame


class Clock:
    def __init__(self):
        self.ticks = 0

    def time(self):
        self.ticks += 1
        return float(self.ticks)

    def sleep(self, seconds):
        pass


def load_selected(data):
    entries = json.loads((HERE / 'multifamily-inputs.json').read_text())
    pinned = next(e for e in entries if e['repository'] == 'roccofz1/HondaECU' and e['path'] == 'HondaECU.py')
    if len(data) != pinned['size'] or hashlib.sha256(data).hexdigest() != pinned['sha256']:
        raise ValueError('unreviewed HondaECU source')
    tree = ast.parse(data)
    functions = ('checksum8bitHonda', 'checksum8bit', 'format_message', 'do_write_flash')
    body = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in functions]
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'HondaECU']
    if len(body) != len(functions) or len(classes) != 1:
        raise ValueError('unexpected pinned source structure')
    methods = [n for n in classes[0].body if isinstance(n, ast.FunctionDef) and n.name == 'send_command']
    if len(methods) != 1:
        raise ValueError('missing send_command')
    # Method becomes an unbound function; its AST body/arguments are unchanged.
    body.extend(methods)
    exception = type('MaxRetriesException', (Exception,), {})
    namespace = {'struct': struct, 'time': Clock(),
                 'sys': SimpleNamespace(stdout=io.StringIO(), stderr=io.StringIO(),
                                        exit=lambda code: (_ for _ in ()).throw(SystemExit(code))),
                 'MaxRetriesException': exception}
    exec(compile(ast.fix_missing_locations(ast.Module(body=body, type_ignores=[])),
                 '<pinned-honda-selected-functions>', 'exec'), namespace)
    return namespace


def fixture_frame(body=(0x7e, 5, 1, 0)):
    """An invented length-five reply, not a claimed real positive ACK."""
    return bytes(body) + bytes([-sum(body) & 255])


class ScriptedLink:
    def __init__(self, functions, response=None, fail_write=None):
        self.functions = functions
        self.response = fixture_frame() if response is None else response
        self.fail_write = fail_write
        self.commands = []
        self.raw_attempts = 0
        self.block_count = 0

    def send(self, message, ml):
        self.raw_attempts += 1
        # Model retry timeout after a chosen block. This is not a device emulator.
        if self.fail_write is not None and self.block_count == self.fail_write:
            return None
        return self.response

    def send_command(self, mtype, payload, debug=False):
        is_block = payload[:2] == [1, 6]
        if is_block:
            self.block_count += 1
        self.commands.append((list(mtype), list(payload)))
        return self.functions['send_command'](self, mtype, payload, debug=debug)


def replay(functions, image, response=None, fail_write=None, offset=0):
    link = ScriptedLink(functions, response, fail_write)
    try:
        result = functions['do_write_flash'](link, image, offset=offset)
        outcome = 'returned_none' if result is None else 'returned_value'
    except (Exception, SystemExit) as exc:
        outcome = type(exc).__name__
    blocks = [p for _, p in link.commands if p[:2] == [1, 6]]
    return {'outcome': outcome, 'block_commands': len(blocks),
            'keepalive_commands': sum(p == [1, 8] for _, p in link.commands),
            'raw_reply_attempts': link.raw_attempts,
            'payload_sizes': sorted(set(len(p)-8 for p in blocks)),
            'first_address_units16': int.from_bytes(bytes(blocks[0][2:4]), 'big') if blocks else None,
            'last_address_units16': int.from_bytes(bytes(blocks[-1][2:4]), 'big') if blocks else None,
            'terminal_next_address_zero': blocks[-1][-4:-2] == [0, 0] if blocks else None}, link


def parser_probe(functions, response):
    link = ScriptedLink(functions, response)
    try:
        value = functions['send_command'](link, [0x7e], [1, 6])
        result = {'outcome': 'accepted', 'returned_type_hex': bytes(value[0]).hex(),
                  'declared_length': ord(value[1]), 'payload_bytes': len(value[2]),
                  'reported_payload_length': value[3]}
    except Exception as exc:
        result = {'outcome': type(exc).__name__}
    return {**result, 'attempts': link.raw_attempts}


def audit(source, image):
    functions = load_selected(source)
    normal, link = replay(functions, image)
    # Independently check all 2048 block payloads against original historical bytes.
    blocks = [p for _, p in link.commands if p[:2] == [1, 6]]
    correct = len(blocks) == len(image)//128
    for i, payload in enumerate(blocks):
        current = (i*8).to_bytes(2, 'big')
        following = ((i+1)*8 if i+1 < len(blocks) else 0).to_bytes(2, 'big')
        chunk = image[i*128:(i+1)*128]
        expected_body = list(current + chunk + following)
        total = sum(expected_body)
        expected = [1, 6] + expected_body + [255-((total-1) >> 8), -total & 255]
        correct &= payload == expected
    altered, _ = replay(functions, image, fixture_frame((0x99, 5, 0xde, 0xad)))
    bad_checksum = bytearray(fixture_frame())
    bad_checksum[-1] ^= 1
    bad, _ = replay(functions, image, bytes(bad_checksum))
    interrupted, _ = replay(functions, image, fail_write=3)
    restarted, _ = replay(functions, image)
    partial, _ = replay(functions, image[:129])
    empty, _ = replay(functions, b'')
    beyond, _ = replay(functions, image, offset=len(image)//128)
    negative, _ = replay(functions, image, offset=-1)
    resumed, _ = replay(functions, image, offset=1)
    # Explicitly examine the actual top-level write/finalize path without running it.
    tree = ast.parse(source)
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and
             isinstance(n.func, ast.Name) and n.func.id == 'do_write_flash']
    strict_reviews = []
    for name, frame in [('nominal_fixture', fixture_frame()),
                        ('wrong_type', fixture_frame((0x99, 5, 0xde, 0xad))),
                        ('length_mismatch', fixture_frame((0x7e, 5, 1, 0, 0))),
                        ('bad_checksum', bytes(bad_checksum)), ('empty', b'')]:
        try:
            strict_reviews.append({'fixture': name, 'review': review_frame(frame, b'\x7e')})
        except ValueError as exc:
            strict_reviews.append({'fixture': name, 'rejected': True, 'reason': str(exc)})
    return {'schema': 1, 'mode': 'actual-selected-AST-functions/scripted-raw-replies',
            'strict_offline_envelope_reviews': strict_reviews,
            'source_sha256': hashlib.sha256(source).hexdigest(),
            'image_sha256': hashlib.sha256(image).hexdigest(),
            'reply_provenance': 'invented adversarial fixtures, not ECU captures',
            'normal_script': normal, 'all_block_bytes_match_independent_expression': bool(correct),
            'wrong_type_and_status_same_length': altered, 'bad_reply_checksum': bad,
            'timeout_on_third_block': interrupted, 'fresh_restart_after_timeout': restarted,
            'nonaligned_129_bytes': partial, 'empty_image': empty,
            'offset_at_end': beyond, 'negative_offset': negative, 'offset_one': resumed,
            'parser_wrong_type': parser_probe(functions, fixture_frame((0x99, 5, 0xde, 0xad))),
            'parser_length_mismatch': parser_probe(functions, fixture_frame((0x7e, 5, 1, 0, 0))),
            'parser_empty_raw_reply': parser_probe(functions, b''),
            'static_top_level_writer_call_count': len(calls),
            'full_source_program_executed': False, 'serial_or_ecu_access': False,
            'physical_timing_reproduced': False, 'programming_established': False,
            'readback_verification_established': False, 'recovery_established': False}


def inputs(cache=DEFAULT_CACHE, fetch=False):
    entries = json.loads((HERE / 'multifamily-inputs.json').read_text())
    selected = {e['path']: verified(e, cache, fetch) for e in entries
                if e['repository'] == 'roccofz1/HondaECU' and
                (e['path'] == 'HondaECU.py' or '38770-MGP-A01.bin' in e['path'])}
    return selected['HondaECU.py'], selected['bins/stock/CBR1000RR/2012-2013/38770-MGP-A01.bin']


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=DEFAULT_CACHE)
    parser.add_argument('--fetch', action='store_true')
    args = parser.parse_args()
    print(json.dumps(audit(*inputs(args.cache, args.fetch)), indent=2))
