"""Read-only primary-map observations from pinned images and research XDFs.

Not a writer, vendor emulator, calibration recommendation or identity assertion.
Raw owner map/axis arrays are not emitted by the CLI or saved report.
"""
import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path

from buell_capture_audit import read_artifact
from buell_definition_check import compare_definition, parse_xdf
from buell_layout import identity, inspect_files, installer_xml
from buell_runtime_check import image_extent
from xdf_id_census import MAX_XDF_BYTES
from synthetic_payload import matches


def ordering(values):
    """Separate reversibility from strict interpolation-knot eligibility."""
    if not values:
        raise ValueError('Empty axis')
    if len(values) == 1:
        return 'singleton'
    up = down = equal = False
    for a, b in zip(values, values[1:]):
        up |= a < b
        down |= a > b
        equal |= a == b
    if up and down:
        return 'mixed_order'
    if not up and not down:
        return 'constant'
    if up:
        return 'nondecreasing' if equal else 'strictly_increasing'
    return 'nonincreasing' if equal else 'strictly_decreasing'


def display_reversal(order, ascending):
    if order == 'mixed_order':
        raise ValueError('Axis order is mixed; normalization unavailable')
    # A constant/singleton axis has no preferred direction: preserve identity.
    return order in (('strictly_decreasing', 'nonincreasing') if ascending
                     else ('strictly_increasing', 'nondecreasing'))


def sequence_digest(values):
    # Explicit canonical encoding for decoded values, not an ECU checksum.
    return hashlib.sha256(json.dumps(values, separators=(',', ':')).encode('ascii')).hexdigest()


@dataclass(frozen=True)
class MapObservation:
    title: str
    x: tuple
    y: tuple
    cells: tuple
    padding: bytes
    offsets: tuple

    def normalized(self):
        """Lossless display reversal only; repeats survive, mixed-order axes reject."""
        reverse_x = display_reversal(ordering(self.x), ascending=True)
        reverse_y = display_reversal(ordering(self.y), ascending=False)
        cells, offsets = self.cells, self.offsets
        if reverse_x:
            cells = tuple(tuple(reversed(row)) for row in cells)
            offsets = tuple(tuple(reversed(row)) for row in offsets)
        if reverse_y:
            cells, offsets = tuple(reversed(cells)), tuple(reversed(offsets))
        return (tuple(reversed(self.x)) if reverse_x else self.x,
                tuple(reversed(self.y)) if reverse_y else self.y, cells, offsets)

    def summary(self):
        axes = {key: {'count': len(values), 'ordering': ordering(values),
                      'minimum': min(values), 'maximum': max(values),
                      'zero_count': values.count(0),
                      'equal_adjacent_pairs': sum(a == b for a, b in zip(values, values[1:])),
                      'decoded_sequence_sha256': sequence_digest(values)}
                for key, values in (('x', self.x), ('y', self.y))}
        try:
            _, _, cells, offsets = self.normalized()
            normalized = {'status': 'available_under_reference_policy',
                          'scope': 'lossless_display_only',
                          'cells_sha256': sequence_digest(cells),
                          'cell_offsets_sha256': sequence_digest(offsets)}
        except ValueError:
            normalized = {'status': 'unavailable_mixed_axis_order'}
        flat = tuple(v for row in self.cells for v in row)
        return {'title': self.title, 'axes': axes, 'rows': len(self.cells), 'columns': len(self.cells[0]),
                'cell_count': len(flat), 'cell_minimum': min(flat), 'cell_maximum': max(flat),
                'raw_order_cells_sha256': sequence_digest(self.cells),
                'padding_bytes': len(self.padding), 'padding_sha256': identity(self.padding)['sha256'],
                'normalization': normalized,
                'strict_axis_interpolation_precondition': all(
                    ordering(values) in ('strictly_increasing', 'strictly_decreasing')
                    for values in (self.x, self.y)),
                'interpolation_authorized': False}


def observe(image, xdf_data, normal_size):
    """Interpret only the parsed narrow profile; normal extent authority is caller-owned."""
    return observe_parsed(image, parse_xdf(xdf_data), normal_size)


def observe_parsed(image, parsed, normal_size):
    """Decode the existing parser owner's facts without reparsing XDF bytes."""
    if not isinstance(image, bytes) or type(normal_size) is not int or not 1 <= normal_size <= parsed['extent'] or len(image) not in (normal_size, parsed['extent']):
        raise ValueError('Image must have the selected normal or extended extent')
    result = []
    for table in parsed['tables']:
        for axis in table['axes'].values():
            if axis['storage_end'] > normal_size:
                raise ValueError('Map storage is outside the selected normal region')
        axes = {}
        for key in ('x', 'y'):
            axis = table['axes'][key]
            width, start = axis['element_bytes'], axis['address']
            factor = 0.25 if axis['equation'] == 'X*0.25' else 1
            axes[key] = tuple(int.from_bytes(image[start+i*width:start+(i+1)*width], 'little') * factor
                              for i in range(axis['cols']))
        z = table['axes']['z']
        width, stride = z['element_bytes'], z['row_stride_bytes']
        cells, offsets = [], []
        padding = bytearray()
        factor = 0.25 if z['equation'] == 'X*0.25' else 1
        for row in range(z['rows']):
            start = z['address'] + row * stride
            indices = tuple(start + col * width for col in range(z['cols']))
            cells.append(tuple(int.from_bytes(image[i:i+width], 'little') * factor for i in indices))
            offsets.append(indices)
            padding.extend(image[start+z['cols']*width:start+stride])
        result.append(MapObservation(table['title'], axes['x'], axes['y'], tuple(cells),
                                     bytes(padding), tuple(offsets)))
    return tuple(result)



def definition_database(inventory, selector, xdf_selector):
    """Aliases require the same source database, never merely the same byte length."""
    selected = []
    for name in (selector, xdf_selector):
        matches = [r for r in inventory['selectors'] if r['raw']['name'] == name]
        if len(matches) != 1 or matches[0]['issues']:
            raise ValueError('Unknown or inconsistent definition selector')
        selected.append(matches[0])
    if selected[0]['database_path'] != selected[1]['database_path']:
        raise ValueError('XDF selector does not share the selected source database')
    return selected[0]['raw']['dbfile'] + '.xml'


def check(root, cache, xdf_root, catalog):
    source, xmls = installer_xml(root)
    inventory = inspect_files(xmls)
    images = []
    for repo, path, selector, xdf_name in (
        ('ecmdroid/ecmdroid', 'app/src/androidTest/resources/BUEIB.eeprom', 'BUEIB', 'BUEIB'),
        ('ecmdroid/ecmdroid', 'app/src/androidTest/resources/BUE2D.eeprom', 'BUE2D', 'B3R2D'),
        ('kz6fittycent/XBTune', 'tests/fixtures/owner/BUEIB_xbtune.xpr', 'BUEIB', 'BUEIB'),
        ('kz6fittycent/XBTune', 'tests/fixtures/owner/BUEIB_20261014-162837.xpr', 'BUEIB', 'BUEIB')):
        entry, = [e for e in catalog['artifacts'] if e['repository'] == repo and e['path'] == path]
        image = read_artifact(cache, entry)
        extent = image_extent(image, selector, inventory)
        xdf_path = xdf_root / (xdf_name + '_source_research.xdf')
        with xdf_path.open('rb') as stream:
            xdf_data = stream.read(MAX_XDF_BYTES + 1)
        database = definition_database(inventory, selector, xdf_name)
        parsed = parse_xdf(xdf_data)
        comparisons = compare_definition(parsed, xmls[database], extent['normal_bytes'])
        if parsed['extent'] != extent['normal_bytes'] + extent['declared_extra_bytes']:
            raise ValueError('XDF and selected source extents differ')
        maps = observe(image, xdf_data, extent['normal_bytes'])
        images.append({'artifact': {k: entry[k] for k in ('repository', 'commit', 'path', 'size', 'sha256')},
                       'selected_extent': extent, 'xdf': {'path': xdf_path.name, **identity(xdf_data)},
                       'definition_database': {'path': database, **identity(xmls[database])},
                       'declaration_conflicts': [c for c in comparisons if not all(c['checks'].values())],
                       'maps': [m.summary() for m in maps]})
    return {'schema_version': 2, 'mode': 'offline-map-observation', 'installer': source,
            'scope': 'caller-selected research XDF interpretation, not independent physical semantics',
            'normalization_policy': 'weakly monotonic display axes; X nondecreasing, Y nonincreasing; repeats retained; cells and offsets move together',
            'images': images, 'totals': {'images': len(images), 'maps': sum(len(i['maps']) for i in images),
                                        'mixed_order_maps': sum(m['normalization']['status'] == 'unavailable_mixed_axis_order' for i in images for m in i['maps']),
                                        'duplicate_axis_maps': sum(any(a['ordering'] in ('nondecreasing', 'nonincreasing', 'constant') for a in m['axes'].values()) for i in images for m in i['maps'])},
            'identity_authenticated': False, 'calibration_integrity_verified': False,
            'programming_authorized': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('xdf_root', type=Path)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--catalog', type=Path, default=Path(__file__).with_name('buell-capture-search.json'))
    parser.add_argument('--check', type=Path)
    args = parser.parse_args()
    result = check(args.root, args.cache, args.xdf_root, json.loads(args.catalog.read_text()))
    if args.check:
        if not matches(result, json.loads(args.check.read_text())):
            parser.exit(1, 'Map observations differ\n')
        print('Buell map observations match saved evidence')
    else:
        print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
