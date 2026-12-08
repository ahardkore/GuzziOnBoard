"""Pinned Honda A01 offline coverage audit; no transport, tune export or advice.

Runs reviewed GuzziOnBoard map/plan/checksum modules only. A private package
bypasses its application initializer. This is not an untrusted-code sandbox.
"""
import argparse
from collections import Counter
from contextlib import contextmanager
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import types
import uuid

from multifamily_check import DEFAULT_CACHE, HERE, verified
from honda_undo import make_receipt, undo

MODULES = ('resources', 'storage', 'firmware', 'maps', 'checksums', 'honda_tuning', 'tuning')


@contextmanager
def pinned_modules(cache=DEFAULT_CACHE, fetch=False, maps_revision='historical'):
    if maps_revision not in ('historical', 'zero-precision-v1'):
        raise ValueError('unreviewed map-module revision')
    entries = json.loads((HERE / 'honda-closure-inputs.json').read_text())
    blobs = {(e['repository'], e['path']): verified(e, cache, fetch) for e in entries}
    root = cache / 'ahardkore/GuzziOnBoard/guzzionboard'
    name = '_honda_audit_' + uuid.uuid4().hex
    package = types.ModuleType(name)
    package.__path__ = []  # No implicit filesystem imports or app __init__.
    sys.modules[name] = package
    try:
        for module_name in MODULES:
            path = root / (module_name + '.py')
            spec = importlib.util.spec_from_loader(name + '.' + module_name, loader=None)
            module = importlib.util.module_from_spec(spec)
            module.__file__ = str(path)
            sys.modules[spec.name] = module
            setattr(package, module_name, module)
            code = blobs['ahardkore/GuzziOnBoard', 'guzzionboard/' + module_name + '.py']
            if module_name == 'maps':
                if maps_revision == 'zero-precision-v1':
                    from honda_precision_fix import candidate_bytes
                    code = candidate_bytes(code)
                package.maps_revision = maps_revision
                package.maps_module_sha256 = hashlib.sha256(code).hexdigest()
            exec(compile(code, str(path), 'exec'), module.__dict__)
        upstream = 'roccofz1/HondaECU'
        xdf_path = cache / upstream / 'definitions/xdf/CBR1000RR_2012_US.xdf'
        xdf_bytes = blobs[upstream, 'definitions/xdf/CBR1000RR_2012_US.xdf']
        xdf = package.maps.XdfFile.from_string(xdf_bytes.decode('ISO-8859-1'))
        xdf.path = str(xdf_path)
        xdf.file_sha256 = hashlib.sha256(xdf_bytes).hexdigest()
        image = blobs[upstream, 'bins/stock/CBR1000RR/2012-2013/38770-MGP-A01.bin']
        yield package, xdf, image
    finally:
        for key in list(sys.modules):
            if key == name or key.startswith(name + '.'):
                del sys.modules[key]


def changed_offsets(before, after):
    if len(before) != len(after):
        raise ValueError('image extent changed')
    return {i for i, (a, b) in enumerate(zip(before, after)) if a != b}


def allowed_offsets(applied):
    result = set()
    for item in applied:
        for entry in item.get('entries', [item]):
            start = int(entry['image_offset'], 0)
            size = len(bytes.fromhex(entry['after_hex']))
            result.update(range(start, start + size))
    return result


def context_for(pkg, changes):
    honda = pkg.honda_tuning
    return {'address_base': 0, 'xdf_sha256': honda.XDF_SHA256,
            'source_sha256': honda.SOURCE_SHA256,
            'declared_checksums': ['Honda Checksum'], 'changes': changes}


def exercise(pkg, xdf, data, change):
    """Independent synthetic case against original historical bytes, in memory."""
    edited, applied = xdf.apply_changes(data, [change], address_base=0)
    source = pkg.firmware.FirmwareImage(data=data)
    output, plan = pkg.tuning.prepare_tune(
        source, xdf, [change], source_is_base_map=True, address_base=0,
        checksum_provider=pkg.honda_tuning.provider())
    expected = bytearray(edited)
    slot = pkg.honda_tuning.CHECKSUM_OFFSET
    expected[slot] = -sum(edited[:slot] + edited[slot+1:]) & 255
    touched = changed_offsets(data, output)
    scope = allowed_offsets(applied) | {slot}
    # These are invariant failures, not expected edit-rejection outcomes.
    if not touched or not touched <= scope or output != bytes(expected) or sum(output) & 255:
        raise AssertionError('offline image mutation/independent checksum invariant failed')
    if source.data != data or pkg.honda_tuning.update(output, context_for(pkg, applied)) != output:
        raise AssertionError('source immutability/checksum idempotence failed')
    repeated, again = pkg.tuning.prepare_tune(
        source, xdf, [change], source_is_base_map=True, address_base=0,
        checksum_provider=pkg.honda_tuning.provider())
    if repeated != output or again['plan_sha256'] != plan['plan_sha256']:
        raise AssertionError('non-deterministic preview')
    receipt = make_receipt(data, output, scope)
    if undo(output, receipt) != data:
        raise AssertionError('byte-exact hash-bound undo failed')
    reverse = {k: v for k, v in change.items() if k != '_audit_probe'}
    record = applied[0]
    if change['kind'] in ('table', 'axis'):
        reverse.update(expected_raw=record['after_raw'], value=record['before'])
    elif change['kind'] == 'flag':
        reverse.update(expected_raw=record['after_raw'], value=not change['value'])
    elif change['kind'] == 'patch':
        reverse.update(expected_hex=[e['after_hex'] for e in record['entries']], value=not change['value'])
    try:
        restored, _ = xdf.apply_changes(edited, [reverse], address_base=0)
        roundtrip = {'byte_exact': restored == data,
                     'different_bytes': len(changed_offsets(data, restored))}
    except pkg.maps.XdfError as exc:
        roundtrip = {'byte_exact': False, 'reason': str(exc)}
    return {'result': 'synthetic_in_memory_pass', 'changed_bytes': len(touched),
            'checksum_valid': True, 'bounded_mutation': True,
            'deterministic_plan': True, 'byte_exact_receipt_undo': True,
            'prechecksum_reverse_edit': roundtrip,
            'output_sha256': plan['output_sha256']}


def numeric_change(pkg, xdf, data, table, axis=None, last=False, raw_step=None):
    item = getattr(table, axis) if axis else table
    embedded = item.embedded
    if embedded is None:
        return None
    index = embedded.count - 1 if last else 0
    raw = embedded.read(data, xdf.file_offset(embedded.address), little_endian=xdf.little_endian)[index]
    # One representable raw step, not an engine/calibration recommendation.
    maximum = (1 << (embedded.size_bits - int(embedded.signed))) - 1
    row, col = divmod(index, embedded.cols)
    equation = item.math if axis else xdf._cell_equation(table, data, row, col, address_base=0)
    unchanged_probes = []
    for step in ([raw_step] if raw_step is not None else (1, 2, 4, 8, 16, 32, 64)):
        wanted = raw + step if raw + step <= maximum else raw - step
        value = pkg.maps.eval_math(equation, wanted)
        encoded, _ = pkg.maps.inverse_math(
            equation, value, size_bits=embedded.size_bits, signed=embedded.signed,
            decimalpl=None if axis else item.decimalpl, prior_raw=raw)
        if encoded != raw or raw_step is not None:
            break
        unchanged_probes.append(step)
    else:
        raise ValueError('no nontrivial representable synthetic probe in bounded search')
    change = {'kind': 'axis' if axis else 'table', 'id': table.item_id,
              'expected_raw': raw, 'value': value,
              '_audit_probe': {'raw_step': step, 'unchanged_probe_steps': unchanged_probes}}
    if axis:
        change.update(axis=axis, index=index)
    else:
        change.update(row=row, col=col)
    return change


def rejection_matrix(pkg, xdf, data):
    change = numeric_change(pkg, xdf, data, xdf.tables[0])
    source = pkg.firmware.FirmwareImage(data=data)
    provider = pkg.honda_tuning.provider()
    def prepare(changes=None, **kw):
        args = dict(source_is_base_map=True, address_base=0, checksum_provider=provider)
        args.update(kw)
        return pkg.tuning.prepare_tune(source, xdf, [change] if changes is None else changes, **args)
    changed_source = bytearray(data)
    changed_source[0] ^= 1
    stale = {**change, 'expected_raw': change['expected_raw'] + 1}
    missing = dict(change)
    missing.pop('expected_raw')
    cases = {
        'missing_provider': lambda: prepare(checksum_provider=None),
        'wrong_base': lambda: prepare(address_base=0x4000),
        'stale_raw': lambda: prepare([stale]),
        'missing_raw': lambda: prepare([missing]),
        'duplicate_cell': lambda: prepare([change, change]),
        'out_of_range_cell': lambda: prepare([{**change, 'row': 9999}]),
        'ambiguous_duplicate_id': lambda: prepare([{**change, 'id': '0x3268'}]),
        'empty_changes': lambda: prepare([]),
        'unknown_item': lambda: prepare([{**change, 'id': 'not-an-item'}]),
        'nonfinite_value': lambda: prepare([{**change, 'value': float('nan')}]),
    }
    for table in xdf.tables:
        if table.item_id in ('0x3A59', '0x3A5A', '0x3A5B', '0x8B4'):
            endpoints = (False, True) if table.item_id == '0x8B4' else (True,)
            for last in endpoints:
                probe = numeric_change(pkg, xdf, data, table, last=last, raw_step=1)
                cases['quantized_noop_' + table.item_id + ('_last' if last else '_first')] = lambda c=probe: prepare([c])
    collision = bytearray(data)
    collision[0] = (collision[0] + 1) & 255
    collision[1] = (collision[1] - 1) & 255
    cases['same_sum_foreign_source'] = lambda: pkg.tuning.prepare_tune(
        pkg.firmware.FirmwareImage(data=bytes(collision)), xdf, [change],
        source_is_base_map=True, address_base=0, checksum_provider=provider)
    # Provider admission tested separately; these context changes do not forge hashes.
    base = context_for(pkg, [])
    for key, value in [('address_base', 1), ('xdf_sha256', '0'*64),
                       ('source_sha256', hashlib.sha256(changed_source).hexdigest()),
                       ('declared_checksums', ['Other Checksum'])]:
        cases['provider_rejects_' + key] = lambda k=key, v=value: pkg.honda_tuning.update(data, {**base, k: v})
    for size in (0, len(data)-1, len(data)+1):
        cases['provider_rejects_size_' + str(size)] = lambda n=size: pkg.honda_tuning.update(bytes(n), base)
    cases['provider_rejects_checksum_overlap'] = lambda: pkg.honda_tuning.update(data, {
        **base, 'changes': [{'image_offset': '0x3FFF8', 'after_hex': '00'}]})
    results = []
    for name, operation in cases.items():
        try:
            operation()
        except (pkg.tuning.TuningError, pkg.checksums.ChecksumUnavailable, pkg.maps.XdfError) as exc:
            results.append({'case': name, 'rejected': True, 'reason': str(exc)})
        else:
            results.append({'case': name, 'rejected': False})
    return results


def audit(pkg, xdf, data):
    validation = xdf.validate_definition(data, address_base=0)
    rows = []
    for table in xdf.tables:
        for axis in (None, 'x', 'y'):
            for last in (False, True):
                change = numeric_change(pkg, xdf, data, table, axis, last)
                if change is None:
                    rows.append({'id': table.item_id, 'role': axis or 'data',
                                 'endpoint': 'last' if last else 'first', 'result': 'static_axis_not_editable'})
                    continue
                record = {'id': table.item_id, 'role': axis or 'data',
                          'endpoint': 'last' if last else 'first',
                          'probe_selection': change['_audit_probe']}
                try:
                    record.update(exercise(pkg, xdf, data, change))
                except (pkg.maps.XdfError, pkg.tuning.TuningError) as exc:
                    record.update(result='blocked', reason=str(exc))
                rows.append(record)
    for flag in xdf.flags:
        raw = flag.raw_word(data, xdf.file_offset(flag.embedded.address), little_endian=xdf.little_endian)
        rows.append({'id': flag.item_id, 'role': 'flag', **exercise(pkg, xdf, data, {
            'kind': 'flag', 'id': flag.item_id, 'expected_raw': raw,
            'value': not flag.is_set(data, xdf.file_offset(flag.embedded.address), little_endian=xdf.little_endian)})})
    for patch in xdf.patches:
        info = patch.inspect(data, file_offset_fn=xdf.file_offset, address_base=0)
        record = {'id': patch.item_id, 'role': 'patch', 'source_state': info['state'],
                  'has_basedata': info['has_basedata'], 'revert_defined': info['can_revert']}
        change = {'kind': 'patch', 'id': patch.item_id, 'value': not info['applied'],
                  'expected_hex': [e['current_hex'] for e in info['entries']]}
        try:
            record.update(exercise(pkg, xdf, data, change))
        except (pkg.maps.XdfError, pkg.tuning.TuningError) as exc:
            record.update(result='blocked', reason=str(exc))
        rows.append(record)
    rendered = validation['render']
    rejections = rejection_matrix(pkg, xdf, data)
    return {'schema': 1, 'target': 'Honda CBR1000RR 2012 US / repository A01 image',
            'source_sha256': hashlib.sha256(data).hexdigest(), 'xdf_sha256': xdf.file_sha256,
            'definition': {'tables': len(xdf.tables), 'flags': len(xdf.flags), 'patches': len(xdf.patches),
                           'constants': len(xdf.constants), 'unsupported': len(xdf.unsupported),
                           'region_size': xdf.region_size, 'actual_image_size': len(data)},
            'structural_validation': {'fatal': validation['fatal'], 'warnings': validation['warnings'],
                                     'findings_by_check': dict(sorted(Counter(f['check'] for f in validation['findings']).items())),
                                     'render_errors': rendered['errors']},
            'synthetic_cases': rows, 'case_results': dict(sorted(Counter(r['result'] for r in rows).items())),
            'rejections': rejections, 'all_expected_rejections_observed': all(r['rejected'] for r in rejections),
            'offline_audit_cases_complete': not any(r['result'] == 'blocked' for r in rows),
            'all_cells_exercised': False, 'calibration_semantics_verified': False,
            'application_integration': False, 'tune_exported': False,
            'hardware_identity_verified': False, 'programming_established': False,
            'recovery_established': False, 'family_fully_closed': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=DEFAULT_CACHE)
    parser.add_argument('--fetch', action='store_true')
    args = parser.parse_args()
    with pinned_modules(args.cache, args.fetch) as inputs:
        print(json.dumps(audit(*inputs), indent=2))
