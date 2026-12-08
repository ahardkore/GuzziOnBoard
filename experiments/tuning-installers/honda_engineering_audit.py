"""All-cell A01 engineering probes against a finite-domain independent oracle.

One representable request per original scalar, batched by owner array. This is
not all possible engineering values, engine validation, or a programming tool.
"""
import argparse
from bisect import bisect_left, bisect_right
from functools import lru_cache
import hashlib
import json
import math
from pathlib import Path
import xml.etree.ElementTree as ET

from honda_closure import DEFAULT_CACHE, HERE, changed_offsets, pinned_modules
from honda_storage_audit import reference_tables
from honda_undo import make_receipt, undo


def forward(equation, raw):
    # Explicit observed equations only; no upstream evaluator or eval().
    if equation == 'X':
        return float(raw)
    if equation == '(X*0.08829398)-14.91206232':
        return raw*0.08829398-14.91206232
    if equation == '(X/255)*100':
        return (raw/255)*100
    if equation == 'X >> 4':
        return float(raw >> 4)
    if equation == 'X/7.99':
        return raw/7.99
    if equation == '(250*X/799)+10':
        return (250*raw/799)+10
    if equation == 'X/16':
        return raw/16
    raise ValueError('unreviewed engineering equation')


@lru_cache(maxsize=16)
def domain(equation, bits, precision):
    if bits not in (8, 16) or precision not in (None, 0, 1, 2):
        raise ValueError('unreviewed engineering domain')
    values = tuple(round(forward(equation, raw), precision) if precision is not None
                   else forward(equation, raw) for raw in range(1 << bits))
    if not all(math.isfinite(v) for v in values) or any(a > b for a, b in zip(values, values[1:])):
        raise ValueError('oracle domain must be finite and nondecreasing')
    return values


def nearest_raw(values, wanted, prior):
    if not math.isfinite(wanted) or not 0 <= prior < len(values):
        raise ValueError('invalid finite-domain request')
    insertion = bisect_left(values, wanted)
    candidates = set()
    for index in (insertion-1, insertion):
        if 0 <= index < len(values):
            value = values[index]
            first, last = bisect_left(values, value), bisect_right(values, value)-1
            candidates.add(min(last, max(first, prior)))
    if not candidates:
        raise ValueError('empty engineering domain')
    return min(candidates, key=lambda raw: (abs(values[raw]-wanted), abs(raw-prior), raw))


def probe_request(values, prior):
    # Next distinct displayed value, or previous at the upper endpoint.
    right = bisect_right(values, values[prior])
    if right < len(values):
        wanted = values[right]
    else:
        left = bisect_left(values, values[prior])-1
        if left < 0:
            raise ValueError('constant engineering domain has no nontrivial probe')
        wanted = values[left]
    raw = nearest_raw(values, wanted, prior)
    if raw == prior:
        raise AssertionError('oracle probe unexpectedly unchanged')
    return wanted, raw


def array_probe(pkg, xdf, image, table, role, spec):
    item = table if role == 'data' else getattr(table, role)
    if table.that_refs:
        raise ValueError('unreviewed cross-table engineering equation')
    precision = table.decimalpl if role == 'data' else None
    values = domain(item.math, spec.bits, precision)
    original = [int.from_bytes(image[a:a+spec.size], 'big') for a in spec.positions]
    changes, expected_raws = [], []
    for index, before in enumerate(original):
        wanted, expected_raw = probe_request(values, before)
        change = {'kind': 'table' if role == 'data' else 'axis', 'id': table.item_id,
                  'expected_raw': before, 'value': wanted}
        if role == 'data':
            change.update(row=index//spec.cols, col=index % spec.cols)
        else:
            change.update(axis=role, index=index)
        changes.append(change)
        expected_raws.append(expected_raw)
    if len(changes) > 4096:
        raise ValueError('array exceeds actual planner change limit')
    source = pkg.firmware.FirmwareImage(data=image)
    output, plan = pkg.tuning.prepare_tune(source, xdf, changes, source_is_base_map=True,
                                         address_base=0, checksum_provider=pkg.honda_tuning.provider())
    applied = plan['changes']
    if len(applied) != len(changes):
        raise AssertionError('partial engineering application')
    expected_bytes = bytearray(image)
    reference_bytes = bytearray(image)
    reverse = []
    mismatches = []
    suboptimal = []
    quantized = 0
    for index, (address, before, wanted_raw, record) in enumerate(zip(spec.positions, original, expected_raws, applied)):
        actual_raw = record['after_raw']
        after = actual_raw.to_bytes(spec.size, 'big')
        if (record['before_raw'] != before or int(record['image_offset'], 0) != address
                or record['id'] != table.item_id or record['after_hex'] != after.hex()
                or record['before_hex'] != image[address:address+spec.size].hex()
                or not math.isclose(record['after'], values[actual_raw], rel_tol=1e-12, abs_tol=1e-9)):
            raise AssertionError('engineering manifest differs from independent bytes/equation')
        expected_bytes[address:address+spec.size] = after
        reference_bytes[address:address+spec.size] = wanted_raw.to_bytes(spec.size, 'big')
        if actual_raw != wanted_raw:
            mismatches.append(index)
            actual_rank = (abs(values[actual_raw]-changes[index]['value']), abs(actual_raw-before))
            expected_rank = (abs(values[wanted_raw]-changes[index]['value']), abs(wanted_raw-before))
            if actual_rank > expected_rank:
                suboptimal.append(index)
        quantized += record['quantized']
        reverse.append({**changes[index], 'expected_raw': actual_raw, 'value': values[before]})
    slot = pkg.honda_tuning.CHECKSUM_OFFSET
    for candidate in (expected_bytes, reference_bytes):
        candidate[slot] = -sum(candidate[:slot]+candidate[slot+1:]) & 255
    scope = {b for address in spec.positions for b in range(address, address+spec.size)} | {slot}
    if output != expected_bytes or sum(output) & 255 or not changed_offsets(image, output) <= scope:
        raise AssertionError('engineering candidate bytes/checksum/scope mismatch')
    if undo(output, make_receipt(image, output, scope)) != image or source.data != image:
        raise AssertionError('engineering candidate not exactly undoable or source changed')
    # Use actual editor on a pre-checksum candidate to isolate reverse precision.
    prechecksum = bytearray(expected_bytes)
    prechecksum[slot] = image[slot]
    restored, _ = xdf.apply_changes(bytes(prechecksum), reverse, address_base=0)
    differing_elements = sum(restored[a:a+spec.size] != image[a:a+spec.size] for a in spec.positions)
    return {'id': table.item_id, 'role': role, 'elements': len(original),
            'equation': item.math, 'precision': precision, 'all_requests_applied': True,
            'global_oracle_raw_mismatches': len(mismatches),
            'global_oracle_strictly_better_rank': len(suboptimal),
            'first_mismatch_indices': mismatches[:8], 'quantized_requests': quantized,
            'reverse_original_display_nonidentical_elements': differing_elements,
            'reverse_original_display_byte_exact': restored == image,
            'exact_receipt_undo': True, 'checksum_valid': True,
            'matches_global_reference_bytes': output == reference_bytes,
            'output_sha256': hashlib.sha256(output).hexdigest()}


def audit(pkg, xdf, image):
    if (hashlib.sha256(image).hexdigest() != pkg.honda_tuning.SOURCE_SHA256
            or xdf.file_sha256 != pkg.honda_tuning.XDF_SHA256):
        raise ValueError('only pinned A01 source/XDF admitted')
    xml = Path(xdf.path).read_bytes()
    if hashlib.sha256(xml).hexdigest() != xdf.file_sha256:
        raise ValueError('XDF changed after verification')
    refs = reference_tables(xml, len(image))
    xml_owners = {(node.get('uniqueid'), int(node.find("XDFAXIS[@id='z']/EMBEDDEDDATA").get('mmedaddress'), 0)): node
                  for node in ET.fromstring(xml).findall('XDFTABLE')}
    precision_findings = []
    seen = set()
    rows = []
    for table in xdf.tables:
        key = (table.uniqueid, table.embedded.address)
        if key in seen or key not in refs or refs[key]['title'] != table.title:
            raise ValueError('incomplete or ambiguous engineering owner join')
        seen.add(key)
        for role, spec in refs[key]['roles'].items():
            embedded = table.embedded if role == 'data' else getattr(table, role).embedded
            if (spec is None) != (embedded is None):
                raise ValueError('engineering storage ownership disagreement')
            if spec is not None:
                item = table if role == 'data' else getattr(table, role)
                axis_node = xml_owners[key].find(f"XDFAXIS[@id='{'z' if role == 'data' else role}']")
                if axis_node.find('MATH').get('equation') != item.math:
                    raise ValueError('upstream equation differs from pinned XML')
                if role == 'data':
                    token = axis_node.findtext('decimalpl')
                    declared = None if token is None else int(token)
                    if declared != table.decimalpl:
                        if declared != 0 or table.decimalpl is not None:
                            raise ValueError('unreviewed precision normalization')
                        raw_values = [int.from_bytes(image[a:a+spec.size], 'big') for a in spec.positions]
                        affected = sum(forward(table.math, raw) != round(forward(table.math, raw), declared)
                                       for raw in raw_values)
                        precision_findings.append({'id': table.item_id, 'declared_precision': declared,
                                                   'upstream_precision': table.decimalpl,
                                                   'original_cells_differing_under_declared_rounding': affected})
                rows.append(array_probe(pkg, xdf, image, table, role, spec))
    if seen != set(refs):
        raise ValueError('unjoined engineering XML owner')
    return {'schema': 1, 'target': 'Honda CBR1000RR 2012 US / pinned A01 source',
            'source_sha256': hashlib.sha256(image).hexdigest(), 'xdf_sha256': xdf.file_sha256,
            'arrays': rows, 'arrays_exercised': len(rows),
            'precision_findings': precision_findings,
            'definition_precision_preserved': not precision_findings,
            'engineering_preview_approved': False,
            'owner_element_counts': {role: sum(r['elements'] for r in rows if ('data' if r['role']=='data' else 'axis') == role)
                                     for role in ('data', 'axis')},
            'oracle_precision_policy': 'upstream parsed precision; pinned XML declaration compared separately',
            'preview_blockers': (['declared_zero_precision_not_preserved'] if precision_findings else []) +
                                (['display_value_reversal_not_byte_exact'] if any(
                                    r['reverse_original_display_nonidentical_elements'] for r in rows) else []),
            'original_cells_affected_by_zero_precision_normalization': sum(
                f['original_cells_differing_under_declared_rounding'] for f in precision_findings),
            'global_oracle_raw_mismatches': sum(r['global_oracle_raw_mismatches'] for r in rows),
            'global_oracle_strictly_better_rank': sum(r['global_oracle_strictly_better_rank'] for r in rows),
            'reverse_original_display_nonidentical_elements': sum(r['reverse_original_display_nonidentical_elements'] for r in rows),
            'all_candidates_exact_receipt_undo': all(r['exact_receipt_undo'] for r in rows),
            'coverage': 'one next-distinct-display request per original scalar, independent array batches',
            'all_engineering_values_exercised': False, 'independent_single_cell_plans_exercised': False,
            'tune_exported': False, 'calibration_semantics_verified': False,
            'ecu_access': False, 'programming_established': False, 'recovery_established': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=DEFAULT_CACHE)
    parser.add_argument('--fetch', action='store_true')
    args = parser.parse_args()
    with pinned_modules(args.cache, args.fetch) as inputs:
        print(json.dumps(audit(*inputs), indent=2))
