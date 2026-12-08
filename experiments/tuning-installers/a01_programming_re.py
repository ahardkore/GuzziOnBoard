"""Pinned A01 static RE and actual eculib-method replay. No ECU transport.

All replay replies are explicit synthetic parsed fixtures, not captured traffic.
A bounded harness demonstrates source nontermination without hanging the audit.
"""
import argparse
import ast
from collections import Counter
import hashlib
import json
import re
from pathlib import Path
from types import SimpleNamespace

from multifamily_check import HERE, DEFAULT_CACHE, verified

CACHE = HERE.parents[1] / '_reference/tuning/a01-programming-search/downloads'
METHODS = ('do_init_write', 'do_init_recover', 'do_erase', 'do_erase_wait', 'do_post_write')


class ReplayBudget(Exception):
    pass


class ParsedFixture:
    def __init__(self, status=0, missing=False, budget=8):
        self.status = status
        self.missing = missing
        self.budget = budget
        self.commands = []
        self.delays = []

    def send_command(self, kind, payload, **kw):
        if len(self.commands) >= self.budget:
            raise ReplayBudget('scripted call budget reached')
        self.commands.append({'type_hex': bytes(kind).hex(), 'payload_hex': bytes(payload).hex(),
                              'requested_delay': kw.get('delay')})
        if self.missing:
            return None
        # Invented already-parsed tuple. Envelope parser/physical I/O are not exercised here.
        return (b'\x0e', b'\x05', bytes([payload[1], self.status]), 2)


def selected(source, expected_sha256):
    if hashlib.sha256(source).hexdigest() != expected_sha256:
        raise ValueError('unreviewed eculib source')
    tree = ast.parse(source)
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'HondaECU')
    methods = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in METHODS]
    if {n.name for n in methods} != set(METHODS):
        raise ValueError('incomplete method selection')
    ns = {'time': SimpleNamespace(sleep=lambda seconds: None)}
    exec(compile(ast.fix_missing_locations(ast.Module(body=methods, type_ignores=[])),
                 '<hash-pinned-selected-eculib-methods>', 'exec'), ns)
    return ns


def replay(method, status=0, missing=False, budget=8):
    fixture = ParsedFixture(status, missing, budget)
    try:
        result = method(fixture)
        outcome = 'returned'
    except ReplayBudget:
        result, outcome = None, 'harness_budget_exhausted'
    return {'outcome': outcome, 'return_value': result, 'commands': fixture.commands,
            'fixture_status': status, 'fixture_missing': missing,
            'reply_provenance': 'synthetic parsed tuple, not an ECU capture'}


def branch24(word, pc):
    if type(word) is not int or type(pc) is not int or pc < 0 or pc % 4:
        raise ValueError('word-aligned unsigned image PC required')
    if not 0 <= word <= 0xffffffff or word >> 24 not in (0xfe, 0xff):
        raise ValueError('only reviewed M32R BL/BRA long forms supported')
    displacement = word & 0xffffff
    if displacement & 0x800000:
        displacement -= 1 << 24
    return {'mnemonic': 'bra.l' if word >> 24 == 0xff else 'bl.l',
            'pc': pc, 'target': pc + displacement*4}


def firmware_observations(image):
    branches = []
    for pc in range(0, 0x100, 4):
        word = int.from_bytes(image[pc:pc+4], 'big')
        if word >> 24 in (0xfe, 0xff):
            decoded = branch24(word, pc)
            decoded['target_inside_image'] = 0 <= decoded['target'] < len(image)
            branches.append(decoded)
    marker = b'MGPA107'
    offsets = [i for i in range(len(image)-len(marker)+1) if image.startswith(marker, i)]
    return {'bytes': len(image), 'whole_image_sum8': sum(image) & 255,
            'marker': marker.decode(), 'marker_offsets': offsets,
            'initial_word': image[:4].hex(), 'first_256_byte_branch_patterns': branches,
            'interpretation': 'conditional on M32R big-endian decode; patterns are not a recovered protocol handler',
            'programming_dispatch_recovered': False, 'bootloader_execution_emulated': False}


def check(manifest, cache=CACHE, fetch=False):
    blobs = {}
    for entry in manifest:
        key = (entry['repository'], entry['path'])
        if key in blobs:
            raise ValueError('duplicate source artifact')
        blobs[key] = verified(entry, cache, fetch)
    # Independently pinned A01 image, never an image guessed from filename alone.
    inputs = json.loads((HERE / 'honda-closure-inputs.json').read_text())
    original = next(e for e in inputs if '38770-MGP-A01.bin' in e['path'])
    image = verified(original, DEFAULT_CACHE, fetch)
    entry = next(e for e in manifest if e['repository'] == 'Pongmi04/eculib' and e['path'] == 'eculib/honda.py')
    if entry['commit'] != 'de0a28a85cd483f05dbba85585378ec4ab7210ff':
        raise ValueError('resolved library does not match pinned gitlink')
    ns = selected(blobs[entry['repository'], entry['path']], entry['sha256'])
    table = blobs['AlexDev-TH/TunerPro-HondaECU', 'src/ecmids.inc'].decode()
    target_lines = [line for line in table.splitlines() if '"38770-MGP-A01"' in line]
    if len(target_lines) != 1:
        raise ValueError('ambiguous A01 table binding')
    identity_bytes = bytes(int(v, 16) for v in re.findall(r'0x([0-9a-fA-F]{2})', target_lines[0]))
    if len(identity_bytes) != 5:
        raise ValueError('unreviewed A01 ID declaration')
    identity_offsets = [i for i in range(len(image)-4) if image.startswith(identity_bytes, i)]
    results = {}
    for name in ('do_init_write', 'do_init_recover', 'do_erase'):
        results[name + '_missing_replies'] = replay(ns[name], missing=True)
    for status in (0, 1, 0xfa):
        results['erase_wait_status_' + hex(status)] = replay(ns['do_erase_wait'], status=status)
    results['erase_wait_missing'] = replay(ns['do_erase_wait'], missing=True)
    for status in (0, 0x0f, 0xfa):
        results['post_write_status_' + hex(status)] = replay(ns['do_post_write'], status=status)
    results['post_write_missing'] = replay(ns['do_post_write'], missing=True)
    return {'schema': 1, 'verified_artifacts': len(blobs),
            'repositories': sorted({e['repository'] for e in manifest}),
            'source_link': {'parent_repository': 'WiseNoodle/honda-moto-ecu-suite',
                            'parent_commit': '85431bd831b2c50a640fac35dccf36c09df20c07',
                            'gitlink_path': 'eculib-source',
                            'gitlink_commit': 'de0a28a85cd483f05dbba85585378ec4ab7210ff',
                            'resolved_repository': 'Pongmi04/eculib',
                            'resolved_commit': entry['commit']},
            'firmware_sha256': original['sha256'], 'firmware': firmware_observations(image),
            'source_table_a01_binding': {'ecmid_hex': identity_bytes.hex(),
                                         'firmware_occurrences': identity_offsets,
                                         'hardware_identity_proven': False},
            'actual_selected_method_replays': results,
            'observed_reply_capture_count': 0,
            'full_source_applications_executed': False, 'hardware_access': False,
            'a01_programming_closed': False, 'a01_recovery_closed': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--fetch', action='store_true')
    args = parser.parse_args()
    print(json.dumps(check(json.loads((HERE / 'a01-programming-inputs.json').read_text()),
                           args.cache, args.fetch), indent=2))
