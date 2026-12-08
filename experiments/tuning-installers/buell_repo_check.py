"""Pinned repository-source verification and explicit chunk-consistency model.

Executes only two hash-pinned reviewed Python methods against in-memory stubs.
The separate model follows selected XBTune read.rs state
transitions, not a complete client/session/vendor emulator or an ECU transport.
"""
import argparse
import ast
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

from buell_capture_audit import read_artifact
from buell_snapshot import snapshot_layout


@dataclass
class ChunkState:
    last: bytes | None = None
    reads: int = 0
    confirmed: bool = False

    def observe(self, data):
        if self.confirmed:
            raise ValueError('A confirmed chunk is not reread by this model')
        if not isinstance(data, bytes) or not data:
            raise ValueError('Expected nonempty immutable chunk bytes')
        self.reads += 1
        if self.last == data:
            self.confirmed = True
        else:
            self.last = data
            if self.reads >= 6:
                return 'unstable'
        return 'confirmed' if self.confirmed else 'pending'


def chunk_ranges(plan):
    """Source-derived 16-byte normal chunks / one-byte page-zero reads.

    Shared SnapshotLayout owns geometry and serialization offsets. Acquisition
    follows XBTune's numeric page order, which puts page zero first, not last.
    """
    return tuple((offset + i, min(step, size - i))
                 for page, offset, size in sorted(plan.regions)
                 for step in (1 if page == 0 else 16,)
                 for i in range(0, size, step))


def consistency_model(image, plan):
    if not isinstance(image, bytes) or len(image) != plan.length:
        raise ValueError('Expected complete immutable source-layout image')
    ranges = chunk_ranges(plan)
    if len(ranges) < 2:
        raise ValueError('Counterexample requires at least two chunks')
    states = [ChunkState() for _ in ranges]
    # First pass: every chunk from generation A, as in read.rs's never-read-first selection.
    for state, (offset, size) in zip(states, ranges):
        state.observe(image[offset:offset + size])
    first_offset, first_size = ranges[0]
    states[0].observe(image[first_offset:first_offset + first_size])
    # Assume a link interruption followed by the SAME reported version but a
    # different calibration state B. Already confirmed chunks are retained.
    changed = bytearray(image)
    for offset, _ in ranges:
        changed[offset] ^= 1
    generation_b = bytes(changed)
    for state, (offset, size) in zip(states[1:], ranges[1:]):
        value = generation_b[offset:offset + size]
        state.observe(value)  # A != B
        state.observe(value)  # B == B, now confirmed
    assembled = bytearray(plan.length)
    for state, (offset, size) in zip(states, ranges):
        if not state.confirmed or len(state.last) != size:
            raise ValueError('Model did not confirm exact chunk extent')
        assembled[offset:offset + size] = state.last
    hybrid = bytes(assembled)
    if hybrid in (image, generation_b):
        raise ValueError('Counterexample did not mix generations')
    # A full new pass against state B would detect the retained A bytes.
    return {'mode': 'source-derived-hypothetical-read-model', 'chunks': len(ranges),
            'all_chunks_confirmed': all(s.confirmed for s in states),
            'hybrid_differs_from_generation_a': hybrid != image,
            'hybrid_differs_from_generation_b': hybrid != generation_b,
            'fresh_full_pass_against_b_would_differ': hybrid != generation_b,
            'confirmed_chunk_rechecked_after_interruption': False,
            'assumed_reconnect_version_equal': True,
            'source_sha256': hashlib.sha256(image).hexdigest(),
            'hypothetical_generation_b_sha256': hashlib.sha256(generation_b).hexdigest(),
            'hybrid_sha256': hashlib.sha256(hybrid).hexdigest(),
            'actual_second_capture': False, 'upstream_runtime_reproduced': False,
            'physical_ecu_behavior_proven': False, 'programming_authorized': False}


CONNECTION_SHA256 = '5ef8e46f02c77a601f88cec26f3f4cc959fcd8f6dcaed91b192e12575fac9a10'


def selected_method_checks(data, plan):
    """Execute exactly two reviewed owner methods; no module imports/init/I/O.

    Source digest is checked before AST compilation. Only selected function
    definitions enter a small namespace, and every self/transport dependency is
    an in-memory stub. This is not a sandbox for arbitrary uploaded Python.
    """
    if hashlib.sha256(data).hexdigest() != CONNECTION_SHA256:
        raise ValueError('Unreviewed connection source')
    tree = ast.parse(data)
    owner, = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'DDFI2Connection']
    names = {'read_full_eeprom', '_write_full_eeprom_impl'}
    methods = [n for n in owner.body if isinstance(n, ast.FunctionDef) and n.name in names]
    if {n.name for n in methods} != names:
        raise ValueError('Missing reviewed method')
    pages = [(page, offset, size) for page, offset, size in plan.regions if page != 0]
    length = sum(size for _, _, size in pages)
    namespace = {'__builtins__': {'bytes': bytes, 'bytearray': bytearray, 'sum': sum,
                                 'len': len, 'range': range, 'all': all, 'min': min,
                                 'Exception': Exception, 'int': int, 'dict': dict},
                 'get_eeprom_pages': lambda version: pages}
    exec(compile(ast.Module(body=methods, type_ignores=[]), '<pinned-selected-buell-methods>', 'exec'), namespace)
    logger = SimpleNamespace(info=lambda *args: None, debug=lambda *args: None, error=lambda *args: None)
    stub = SimpleNamespace(_ecu_version='BUEIB SIMULATED', logger=logger)
    calls = []
    def short_reply(page, offset, size):
        calls.append((page, offset, size))
        return b'\xa5' * (size - (1 if len(calls) == 1 else 0))
    stub.read_eeprom_page = short_reply
    read = namespace['read_full_eeprom'](stub)
    if read is None or len(read) != length or read.count(0) != 1:
        raise ValueError('Short-reply counterexample changed')
    memory = bytearray(length)
    writes = []
    stub.read_full_eeprom = lambda: bytes(memory)
    def write(page, offset, value):
        start = next(start for nr, start, _ in pages if nr == page)
        memory[start + offset:start + offset + len(value)] = value
        writes.append(len(value))
        return True
    stub.write_eeprom_page = write
    target = bytearray(length)
    for offset in (670, 674, 678, 682, 686):
        target[offset] = 1
    result = namespace['_write_full_eeprom_impl'](stub, bytes(target))
    if writes != [17] or not result['verified']:
        raise ValueError('Oversized-chunk counterexample changed')
    # Consumer treats verified as full proposed-image equality, but the owner
    # checks only its configured safe range; outside-range changes can be skipped.
    memory[:] = bytes(length)
    writes.clear()
    target = bytearray(length)
    target[0] = 1
    skipped = namespace['_write_full_eeprom_impl'](stub, bytes(target))
    if writes or not skipped['verified'] or bytes(memory) == bytes(target):
        raise ValueError('Verification-scope counterexample changed')
    return {'source_sha256': CONNECTION_SHA256,
            'execution_scope': 'two_selected_python_methods_with_in_memory_transport_stubs',
            'short_reply_returned_full_length': len(read), 'short_reply_zero_filled_bytes': read.count(0),
            'oversized_write_chunk_lengths': [17], 'stated_chunk_limit': 16,
            'outside_safe_zone_verified_true_without_full_image_equality': skipped['verified'],
            'serial_or_ecu_access': False, 'upstream_application_executed': False,
            'physical_behavior_reproduced': False}


def check(manifest, cache, capture_catalog, capture_cache, inventory):
    seen = set()
    verified = {}
    for entry in manifest['artifacts']:
        key = (entry['repository'], entry['path'])
        if key in seen:
            raise ValueError('Duplicate source artifact')
        seen.add(key)
        verified[key] = read_artifact(cache, entry)
    # Guard the selected model's source assumptions against the pinned owner.
    source = verified[('kz6fittycent/XBTune', 'crates/xbtune-core/src/read.rs')].decode()
    for anchor in ('pub const MAX_READS_PER_CHUNK: u32 = 6;',
                   '.position(|c| c.reads == 0)', '.position(|c| !c.confirmed)',
                   'st.last.as_ref() == Some(&data)', 'st.confirmed = true;'):
        if anchor not in source:
            raise ValueError('Selected model assumption no longer present')
    entry, = [e for e in capture_catalog['artifacts'] if e['repository'] == 'kz6fittycent/XBTune'
              and e['path'] == 'tests/fixtures/owner/BUEIB_xbtune.xpr']
    image = read_artifact(capture_cache, entry)
    plan = snapshot_layout('BUEIB REPLAY', inventory)
    return {'schema_version': 1, 'mode': 'offline-repository-evidence-and-model',
            'verified_source_artifacts': len(verified),
            'repository_pins': manifest['repositories'],
            'model_input': {k: entry[k] for k in ('repository', 'commit', 'path', 'size', 'sha256')},
            'consistency_model': consistency_model(image, plan),
            'selected_method_checks': selected_method_checks(verified[('pacdavid1/buell-xb12x-logger',
                                                                      'ecu/connection.py')], plan),
            'layout_input_sha256': plan.input_sha256,
            'downloaded_module_or_application_executed': False,
            'selected_reviewed_python_methods_executed': True, 'calibration_checksum_recovered': False,
            'authenticated_identity_established': False, 'recovery_established': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--capture-cache', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, default=Path(__file__).with_name('buell-repo-inputs.json'))
    parser.add_argument('--check', type=Path)
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    result = check(json.loads(args.manifest.read_text()), args.cache,
                   json.loads((here / 'buell-capture-search.json').read_text()), args.capture_cache,
                   json.loads((here / 'buell-layout-evidence.json').read_text()))
    if args.check:
        if result != json.loads(args.check.read_text()):
            parser.exit(1, 'Buell repository/model evidence differs\n')
        print('Buell source artifacts and hypothetical chunk model match saved evidence')
    else:
        print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
