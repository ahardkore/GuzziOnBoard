"""End-to-end check of the separately identified zero-precision candidate.

Produces a report only. Historical module, XDF and source bytes stay unchanged.
"""
import argparse
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

from honda_closure import DEFAULT_CACHE, HERE, pinned_modules
from honda_engineering_audit import audit as engineering_audit, forward
from honda_precision_fix import CANDIDATE_SHA256, ORIGINAL_SHA256, REVISION
from honda_storage_audit import audit as storage_audit, reference_tables
from multifamily_check import verified

REFERENCE_CACHE = HERE.parents[1] / '_reference/tuning/honda-precision-search/downloads'


def render_projection(xdf, image):
    xml = Path(xdf.path).read_bytes()
    if hashlib.sha256(xml).hexdigest() != xdf.file_sha256:
        raise ValueError('XDF changed during precision review')
    specs = reference_tables(xml, len(image))
    declarations = {(node.get('uniqueid'), int(node.find("XDFAXIS[@id='z']/EMBEDDEDDATA").get('mmedaddress'), 0)):
                    node.find("XDFAXIS[@id='z']") for node in ET.fromstring(xml).findall('XDFTABLE')}
    rows = {}
    for table in xdf.tables:
        key = (table.uniqueid, table.embedded.address)
        spec = specs[key]['roles']['data']
        axis = declarations[key]
        precision = int(axis.findtext('decimalpl')) if axis.findtext('decimalpl') is not None else None
        equation = axis.find('MATH').get('equation')
        expected = []
        for address in spec.positions:
            value = forward(equation, int.from_bytes(image[address:address+spec.size], 'big'))
            expected.append(round(value, precision) if precision is not None else value)
        actual = [v for row in table.values(image, spec.address, little_endian=False) for v in row]
        if len(actual) != len(expected):
            raise AssertionError('incomplete rendered cell census')
        rows[table.item_id] = {'actual': actual, 'declared': expected,
                               'precision_preserved': table.decimalpl == precision}
    return rows


def check(cache=DEFAULT_CACHE, fetch=False):
    references = json.loads((HERE / 'honda-precision-references.json').read_text())['artifacts']
    for entry in references:
        verified(entry, REFERENCE_CACHE, fetch)
    with pinned_modules(cache, fetch) as (pkg, xdf, image):
        if pkg.maps_module_sha256 != ORIGINAL_SHA256:
            raise ValueError('unexpected historical revision')
        baseline = render_projection(xdf, image)
    with pinned_modules(cache, fetch, maps_revision=REVISION) as (pkg, xdf, image):
        if pkg.maps_module_sha256 != CANDIDATE_SHA256:
            raise ValueError('unexpected precision candidate')
        corrected = render_projection(xdf, image)
        engineering = engineering_audit(pkg, xdf, image)
        storage = storage_audit(pkg, xdf, image)
    if set(baseline) != set(corrected):
        raise AssertionError('precision comparison owner census changed')
    comparison = []
    for key, before in baseline.items():
        after = corrected[key]
        comparison.append({'id': key, 'cells': len(after['actual']),
                           'historical_declared_render_mismatches': sum(a != b for a, b in zip(before['actual'], before['declared'])),
                           'corrected_declared_render_mismatches': sum(a != b for a, b in zip(after['actual'], after['declared'])),
                           'rendered_cells_changed': sum(a != b for a, b in zip(before['actual'], after['actual'])),
                           'declared_precision_preserved': after['precision_preserved']})
    # The candidate is a separate experimental interpretation, never a silent cache patch.
    manifest = json.loads((HERE / 'honda-closure-inputs.json').read_text())
    maps_entry = next(e for e in manifest if e['path'] == 'guzzionboard/maps.py')
    cached_hash = hashlib.sha256((cache / maps_entry['repository'] / maps_entry['path']).read_bytes()).hexdigest()
    closed = (all(r['declared_precision_preserved'] and not r['corrected_declared_render_mismatches'] for r in comparison)
              and engineering['definition_precision_preserved'] and not engineering['global_oracle_raw_mismatches']
              and engineering['all_candidates_exact_receipt_undo'] and storage['all_declared_raw_cells_exercised']
              and cached_hash == ORIGINAL_SHA256)
    return {'schema': 1, 'revision': REVISION, 'verified_reference_artifacts': len(references), 'historical_maps_sha256': ORIGINAL_SHA256,
            'candidate_maps_sha256': CANDIDATE_SHA256, 'historical_cache_unchanged': cached_hash == ORIGINAL_SHA256,
            'render_comparison': comparison, 'engineering': engineering,
            'storage_summary': {k: v for k, v in storage.items() if k != 'arrays'},
            'declared_zero_precision_gap_closed_in_candidate': closed,
            'upstream_repository_modified': False, 'application_integrated': False,
            'vendor_gui_parity_established': False, 'tune_exported': False,
            'programming_established': False, 'recovery_established': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=DEFAULT_CACHE)
    parser.add_argument('--fetch', action='store_true')
    args = parser.parse_args()
    print(json.dumps(check(args.cache, args.fetch), indent=2))
