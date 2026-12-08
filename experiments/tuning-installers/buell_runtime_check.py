"""Compare hash-pinned Buell captures to installer declarations, offline only."""
import argparse
import csv
from decimal import Decimal, ROUND_HALF_UP
import io
import json
from pathlib import Path

from buell_capture_audit import read_artifact
from buell_layout import dataset, identity, inspect_files, installer_xml
from buell_runtime import records, scalar

CHANNELS = ('Load', 'Load1', 'RPM', 'Seconds', 'TPD', 'Batt. Voltg.', 'CLT', 'MAT')


def image_extent(data, name, inventory):
    row, = [row for row in inventory['selectors'] if row['raw']['name'] == name]
    normal, extended = row['normal_size'], row['extended_size']
    if row['issues'] or len(data) not in (normal, extended):
        raise ValueError('Image does not match an internally consistent declared extent')
    extra = len(data) - normal
    return {'selector': name, 'length': len(data), 'normal_bytes': normal,
            'declared_extra_bytes': extended - normal, 'present_extra_bytes': extra,
            'extra_region_missing': len(data) != extended,
            'sha256': identity(data)['sha256'], 'full_firmware_proven': False}


def channel_rows(xml, family):
    root, ns = dataset(xml)
    selected = {}
    for node in root.findall(ns + 'rtoffsets'):
        row = {child.tag.removeprefix(ns): child.text for child in node}
        if row.get('ddfi') == family and row.get('export') in CHANNELS:
            name = row['export']
            if name in selected:
                raise ValueError('Ambiguous scalar export name')
            selected[name] = row
    if set(selected) != set(CHANNELS):
        raise ValueError('Missing declared runtime comparison channel')
    return selected


def compare_msl(binary, text, declarations):
    clean = [record for record in records(binary, 'BUE2D', 135) if not record.errors]
    rows = list(csv.reader(io.StringIO(text.decode('utf-8-sig')), delimiter='\t'))
    if len(rows) < 3 or 'BUE2D' not in rows[0][0]:
        raise ValueError('Missing BUE2D MSL title/header')
    header = rows[1]
    indices = {}
    for name in ('Time',) + CHANNELS:
        if header.count(name) != 1:
            raise ValueError('Missing or ambiguous MSL column')
        indices[name] = header.index(name)
    values = [row for row in rows[2:] if row and any(row)]
    if not values or len(values) > len(clean):
        raise ValueError('MSL cannot be aligned with available valid frames')
    mismatches = dict.fromkeys(CHANNELS, 0)
    largest_error = dict.fromkeys(CHANNELS, Decimal(0))
    factors = {100: True, 1000: True}
    nearest_integer_mismatches = dict.fromkeys(CHANNELS, 0)
    for record, row in zip(clean, values):
        if len(row) <= max(indices.values()):
            raise ValueError('Short MSL row')
        time = Decimal(row[indices['Time']])
        if not time.is_finite():
            raise ValueError('Nonfinite MSL time')
        for factor in factors:
            factors[factor] &= time == Decimal(record.ticks) / factor
        for name, declaration in declarations.items():
            decoded = scalar(record, declaration)
            # EcmDroid casts format-0 scalars to int, truncating toward zero.
            printed = Decimal(int(decoded)) if declaration['format'] == '0' else decoded
            observed = Decimal(row[indices[name]])
            if not observed.is_finite():
                raise ValueError('Nonfinite MSL scalar')
            if declaration['format'] == '0':
                nearest_integer_mismatches[name] += decoded.quantize(Decimal(1), rounding=ROUND_HALF_UP) != observed
            error = abs(printed - observed)
            largest_error[name] = max(largest_error[name], error)
            mismatches[name] += error > Decimal('0.001')
    return {'records_compared': len(values), 'binary_clean_records': len(clean),
            'comparison': 'MSL rows aligned to first valid binary frames; not independent acquisitions',
            'msl_matching_ticks_per_second': [factor for factor, equal in factors.items() if equal],
            'channels': {name: {'mismatches': mismatches[name], 'maximum_absolute_error': str(largest_error[name]),
                                'nearest_integer_half_up_mismatches_if_format_0': (nearest_integer_mismatches[name]
                                    if declarations[name]['format'] == '0' else None),
                                'row_uniqueid': declarations[name]['uniqueid'],
                                'frame_offset': int(declarations[name]['offset'])}
                         for name in CHANNELS},
            'numeric_tolerance': '0.001 after integer-format truncation',
            'msl_precision_is_not_raw_byte_equivalence': True}


def check(root, cache, catalog):
    source, xmls = installer_xml(root)
    inventory = inspect_files(xmls)
    inputs = []
    def fetch(repo, path):
        entry, = [entry for entry in catalog['artifacts']
                  if entry['repository'] == repo and entry['path'] == path]
        data = read_artifact(cache, entry)
        inputs.append({key: entry[key] for key in ('repository', 'commit', 'path', 'size', 'sha256')})
        return data
    repo = 'ecmdroid/ecmdroid'
    binary = fetch(repo, 'app/src/androidTest/resources/BUE2D_log.bin')
    msl = fetch(repo, 'app/src/androidTest/resources/BUE2D_log.msl')
    images = []
    for repository, path, name in (
        (repo, 'app/src/androidTest/resources/BUEIB.eeprom', 'BUEIB'),
        (repo, 'app/src/androidTest/resources/BUE2D.eeprom', 'BUE2D'),
        ('kz6fittycent/XBTune', 'tests/fixtures/owner/BUEIB_xbtune.xpr', 'BUEIB'),
        ('kz6fittycent/XBTune', 'tests/fixtures/owner/BUEIB_20261014-162837.xpr', 'BUEIB')):
        images.append({'repository': repository, 'path': path,
                       **image_extent(fetch(repository, path), name, inventory)})
    return {'schema_version': 1, 'mode': 'offline-declaration-and-capture-comparison',
            'installer': source, 'rtdata_xml': identity(xmls['rtdata.xml']), 'artifacts': inputs,
            'images': images, 'runtime_msl': compare_msl(binary, msl, channel_rows(xmls['rtdata.xml'], 'DDFI-3')),
            'programming_authorized': False, 'hardware_validation_claimed': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--cache', required=True, type=Path)
    parser.add_argument('--catalog', type=Path, default=Path(__file__).with_name('buell-capture-search.json'))
    parser.add_argument('--check', type=Path)
    args = parser.parse_args()
    result = check(args.root, args.cache, json.loads(args.catalog.read_text()))
    if args.check:
        if result != json.loads(args.check.read_text()):
            parser.exit(1, 'Buell runtime/extent evidence differs from saved output\n')
        print('Buell runtime/extent evidence matches saved output')
    else:
        print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
