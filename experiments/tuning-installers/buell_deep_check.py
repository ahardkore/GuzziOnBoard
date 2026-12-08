"""Reproducible static tuner and historical-dump research, never device admission."""
import argparse
from collections import Counter
import json
import math
from pathlib import Path

from defusedxml import ElementTree

from buell_capture_audit import read_artifact
from buell_layout import installer_xml, inspect_files, identity
from buell_map_check import definition_database, observe
from buell_text_import import parse_dump, DumpError
from buell_tuner_re import inventory as tuner_inventory, search_index
from synthetic_payload import matches

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CACHE = ROOT/'_reference/tuning/buell-deep-search/downloads'
XDFS = ROOT/'_reference/tuning/gob-snapshot/GuzziOnBoard-250a7e7ae45c628d358191cd272e2bfa76615edc/guzzionboard/xdfs/buell'


def check(root=ROOT, cache=CACHE, xdfs=XDFS):
    manifest = json.loads((HERE/'buell-deep-inputs.json').read_text())
    blobs = {(e['repository'], e['path']): read_artifact(cache, e) for e in manifest['artifacts']}
    if len(blobs) != len(manifest['artifacts']):
        raise ValueError('Duplicate artifact')
    source, files = installer_xml(root)
    inventory = {'input': source, **inspect_files(files)}
    selectors = {s['raw']['name']: s for s in inventory['selectors']}
    method_inventory = tuner_inventory(root)
    search, = [m for m in method_inventory['methods'] if m['name'] == 'SearchIndex']
    imports = []
    for entry in manifest['artifacts']:
        if entry['repository'] != 'fvct5/buell-fuel-maps' or not entry['path'].endswith('.txt'):
            continue
        data = blobs[(entry['repository'], entry['path'])]
        record = {'artifact': {k: entry[k] for k in ('repository', 'commit', 'path', 'sha256')}}
        try:
            imported = parse_dump(data, inventory)
        except DumpError as error:
            imports.append({**record, 'status': 'rejected', 'code': error.code})
            continue
        selector = imported.declared_version[:5]
        selected = selectors[selector]
        # Alias selection is the existing declaration owner, never inferred from length.
        names = []
        for path in sorted(xdfs.glob('*.xdf')):
            try:
                definition_database(inventory, selector, path.stem.removesuffix('_source_research'))
            except ValueError:
                continue
            names.append(path)
        xdf, = names
        xdf_selector = xdf.stem.removesuffix('_source_research')
        definition_database(inventory, selector, xdf_selector)
        observations = observe(imported.data, xdf.read_bytes(), selected['normal_size'])
        axis_runs = []
        for observed in observations:
            for name, axis in (('x', observed.x), ('y', observed.y)):
                outcomes = Counter()
                total = 0
                # Only probe the tuner method on decoded integer axes, not ECU lookup.
                for value in sorted(set((*axis, min(axis)-1, max(axis)+1))):
                    if type(value) is not int:
                        raise ValueError('Unexpected noninteger primary axis')
                    try:
                        result = search_index(search, value, axis)
                        outcomes['returned_finite_weight' if math.isfinite(result['weight'])
                                 else 'returned_nonfinite_weight'] += 1
                    except (IndexError, ZeroDivisionError) as error:
                        outcomes[type(error).__name__] += 1
                    total += 1
                axis_runs.append({'table': observed.title, 'axis': name, 'knot_count': len(axis),
                                  'probes': total, 'outcomes': dict(sorted(outcomes.items()))})
        imports.append({**record, 'status': 'complete_declared_normal_pages',
                        'declared_version': imported.declared_version, 'declared_date': imported.declared_date,
                        'version_authority': 'unverified_historical_text_header',
                        'image': identity(imported.data), 'pages': [list(page) for page in imported.pages],
                        'includes_page_zero': imported.includes_page_zero,
                        'xdf': {'name': xdf.name, **identity(xdf.read_bytes())},
                        'selected_maps_decoded': len(observations), 'tuner_axis_probes': axis_runs,
                        'calibration_integrity_verified': False, 'programming_authorized': False})
    xdf_results = []
    for entry in manifest['artifacts']:
        if not entry['path'].endswith('.xdf'):
            continue
        data = blobs[(entry['repository'], entry['path'])]
        try:
            xml = ElementTree.fromstring(data)
        except ElementTree.ParseError as error:
            xdf_results.append({'repository': entry['repository'], 'path': entry['path'], **identity(data),
                                'status': 'rejected_malformed_xml', 'error_position': list(error.position),
                                'identity_established': False})
            continue
        header = xml.find('XDFHEADER')
        xdf_results.append({'repository': entry['repository'], 'path': entry['path'], **identity(data),
                            'status': 'parsed_not_admitted',
                            'declared_title': header.findtext('deftitle'),
                            'declared_description': header.findtext('description'),
                            'declared_region_bytes': int(header.find('REGION').get('size'), 0),
                            'checksum_objects': len(xml.findall('XDFCHECKSUM')),
                            'constants': len(xml.findall('XDFCONSTANT')),
                            'tables': len(xml.findall('XDFTABLE')),
                            'identity_established': False})
    accepted = [r for r in imports if r['status'] != 'rejected']
    x1, = [r for r in accepted if r['artifact']['path'] == 'X1/2000 X1.txt']
    binary = blobs[('fvct5/buell-fuel-maps', 'X1/2000 X1.epr')]
    x1_pair = {'declared_version': x1['declared_version'], 'binary': identity(binary),
               'text_image_equal': identity(binary) == x1['image'],
               'physical_origin_authenticated': False}
    call_summaries = []
    for method in method_inventory['methods']:
        if method['name'] not in ('SetTableValue', 'SetValue', 'BurnEeprom', 'BurnDiffs', 'BurnByte', 'SendBytes'):
            continue
        call_summaries.append({'assembly': method['assembly'], 'owner': method['owner'],
                               'name': method['name'], 'token': method['token'],
                               'body_sha256': method['body_sha256'],
                               'calls': sorted({i['arg']['name'] for i in method['instructions']
                                                if i['op'] in ('call', 'callvirt')})})
    return {'schema_version': 1, 'scope': 'static tuner IL, selected interpreted host method, historical headers and bytes',
            'verified_selected_artifacts': len(blobs), 'imports': imports,
            'totals': {'dump_inputs': len(imports), 'accepted_normal_dumps': len(accepted),
                       'rejected_dumps': len(imports)-len(accepted),
                       'declared_full_versions': sorted({r['declared_version'] for r in accepted}),
                       'decoded_maps': sum(r['selected_maps_decoded'] for r in accepted),
                       'tuner_axis_probes': sum(a['probes'] for r in accepted for a in r['tuner_axis_probes'])},
            'historical_xdf_comparisons': xdf_results, 'historical_x1_binary_text_pair': x1_pair,
            'selected_host_call_summaries': call_summaries,
            'payload_mode': method_inventory['payload_mode'],
            'ecu_firmware_recovered': False, 'ecu_interpolation_established': False,
            'controller_calibration_integrity_established': False,
            'physical_applicability_established': False, 'programming_authorized': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', type=Path)
    args = parser.parse_args()
    result = check()
    if args.check:
        if not matches(result, json.loads(args.check.read_text())):
            parser.exit(1, 'Deep-search evidence differs\n')
        print('Buell deep-search evidence matches')
    else:
        print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
