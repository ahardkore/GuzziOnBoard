"""Read-only comparison of the narrow pinned Buell research XDF profile to XML.

Not a general XDF interpreter, calibration validator or programming admission gate.
"""
import argparse
from decimal import Decimal, InvalidOperation
import hashlib
import json
from pathlib import Path
import re

from buell_layout import dataset, field, inspect_files, installer_xml, integer
from xdf_id_census import MAX_XDF_BYTES, ElementTree
from synthetic_payload import matches

TABLE_NAMES = {'Tab_Spark_Front': 'Timing Table Front', 'Tab_Spark_Rear': 'Timing Table Rear',
               'Tab_Fuel_Front': 'Fuel Map Front', 'Tab_Fuel_Rear': 'Fuel Map Rear'}


def one(node, path):
    values = node.findall(path)
    if len(values) != 1:
        raise ValueError(f'Expected one {path}')
    return values[0]


def number(text):
    if not isinstance(text, str) or not re.fullmatch(r'(?:0x[0-9a-fA-F]+|[0-9]+)', text):
        raise ValueError('Expected unsigned decimal or hexadecimal')
    return int(text, 16 if text.startswith('0x') else 10)


def parse_xdf(data):
    if len(data) > MAX_XDF_BYTES:
        raise ValueError('XDF resource limit exceeded')
    root = ElementTree.fromstring(data)
    if root.tag != 'XDFFORMAT' or any(c.tag not in {'XDFHEADER', 'XDFTABLE'} for c in root):
        raise ValueError('Unsupported XDF root/object profile')
    header = one(root, 'XDFHEADER')
    if one(header, 'BASEOFFSET').attrib != {'offset': '0', 'subtract': '0'}:
        raise ValueError('Unsupported base offset')
    if one(header, 'DEFAULTS').attrib != {'datasizeinbits': '8', 'signed': '0', 'lsbfirst': '1', 'float': '0'}:
        raise ValueError('Unsupported defaults')
    region = one(header, 'REGION')
    if number(region.get('startaddress')) != 0:
        raise ValueError('Unsupported region start')
    extent = number(region.get('size'))
    if not 1 <= extent <= 65536:
        raise ValueError('Region outside local resource policy')
    tables = []
    ids = set()
    titles = set()
    for node in root.findall('XDFTABLE'):
        uid = number(node.get('uniqueid'))
        title = one(node, 'title').text
        if uid in ids or title in titles or title not in TABLE_NAMES:
            raise ValueError('Duplicate or unsupported table identity')
        ids.add(uid)
        titles.add(title)
        axes = {}
        if len(node.findall('XDFAXIS')) != 3:
            raise ValueError('Expected exactly three axes')
        for axis in node.findall('XDFAXIS'):
            key = axis.get('id')
            if key not in {'x', 'y', 'z'} or key in axes or axis.find('embedinfo') is not None:
                raise ValueError('Duplicate/unsupported axis or linked selector')
            desc = one(axis, 'EMBEDDEDDATA')
            allowed = {'mmedaddress', 'mmedtypeflags', 'mmedelementsizebits'}
            if key == 'z':
                allowed |= {'mmedrowcount', 'mmedcolcount', 'mmedmajorstridebits'}
            if set(desc.attrib) != allowed or number(desc.get('mmedtypeflags')) != 2:
                raise ValueError('Unsupported storage attributes/flags')
            width = number(desc.get('mmedelementsizebits'))
            if width not in (8, 16):
                raise ValueError('Unsupported element width')
            address = number(desc.get('mmedaddress'))
            equation = one(axis, 'MATH').get('equation')
            if equation not in ('X', 'X*0.25'):
                raise ValueError('Unsupported equation; never evaluate arbitrary math')
            if key == 'z':
                rows, cols, stride = (number(desc.get(k)) for k in
                                      ('mmedrowcount', 'mmedcolcount', 'mmedmajorstridebits'))
            else:
                rows, cols = 1, number(one(axis, 'indexcount').text)
                stride = cols * width
            if not 1 <= rows <= 65536 or not 1 <= cols <= 65536 or stride % 8 or stride < cols * width:
                raise ValueError('Invalid dimensions/stride')
            last_end = address + ((rows - 1) * stride + cols * width) // 8
            storage_end = address + rows * stride // 8
            if storage_end > extent:
                raise ValueError('Declared storage exceeds region')
            axes[key] = {'address': address, 'element_bytes': width // 8, 'rows': rows,
                         'cols': cols, 'row_stride_bytes': stride // 8, 'last_cell_end': last_end,
                         'storage_end': storage_end, 'equation': equation}
        if axes['z']['cols'] != axes['x']['cols'] or axes['z']['rows'] != axes['y']['cols']:
            raise ValueError('Axis/table dimension mismatch')
        tables.append({'title': title, 'uniqueid': uid, 'axes': axes})
    if titles != set(TABLE_NAMES):
        raise ValueError('Missing required map tables')
    return {'extent': extent, 'tables': tables}


def compare_definition(parsed, xml, normal_size):
    root, ns = dataset(xml)
    names = {}
    for node in root.findall(ns + 'eeoffsets'):
        name = field(node, ns, 'name')
        names.setdefault(name, []).append(node)
    comparisons = []
    for table in parsed['tables']:
        source_name = TABLE_NAMES[table['title']]
        matches = names.get(source_name, [])
        if len(matches) != 1:
            raise ValueError('Missing or ambiguous source map')
        source = matches[0]
        for key, axis in table['axes'].items():
            target = source
            if key != 'z':
                references = names.get(field(source, ns, key + 'axis'), [])
                if len(references) != 1:
                    raise ValueError('Missing or ambiguous source axis')
                target = references[0]
            get = lambda name: integer(field(target, ns, name))
            offset, size, width, count = (get(n) for n in ('offset', 'size', 'elemsize', 'elements'))
            checks = {'address': axis['address'] == offset, 'width': axis['element_bytes'] == width,
                      'elements': axis['rows'] * axis['cols'] == count,
                      'storage_size': axis['storage_end'] - axis['address'] == size,
                      'normal_region': axis['storage_end'] <= normal_size}
            if key == 'z':
                checks.update(rows=axis['rows'] == get('rows'), cols=axis['cols'] == get('cols'),
                              stride=axis['row_stride_bytes'] == (get('cols') + get('skip')) * width)
            try:
                scale, translate = (Decimal(field(target, ns, n)) for n in ('scale', 'translate'))
            except InvalidOperation as error:
                raise ValueError('Invalid source affine conversion') from error
            checks['affine_math'] = translate == 0 and scale == Decimal('0.25' if axis['equation'] == 'X*0.25' else '1')
            comparisons.append({'table': table['title'], 'axis': key,
                                'source_name': field(target, ns, 'name'),
                                'source': {'offset': offset, 'size': size, 'element_bytes': width,
                                           'elements': count, 'scale': str(scale), 'translate': str(translate)},
                                'checks': checks})
    return comparisons


def audit(root, xdf_root):
    source, files = installer_xml(root)
    layout = inspect_files(files)
    rows = []
    paths = sorted(xdf_root.glob('*.xdf'))
    if not paths:
        raise ValueError('No XDF inputs')
    for path in paths:
        selector = path.name.removesuffix('_source_research.xdf')
        matches = [s for s in layout['selectors'] if s['raw']['name'] == selector]
        if len(matches) != 1 or matches[0]['issues']:
            raise ValueError('Unknown/ambiguous/inconsistent source selector')
        selected = matches[0]
        with path.open('rb') as stream:
            data = stream.read(MAX_XDF_BYTES + 1)
        parsed = parse_xdf(data)
        db = selected['raw']['dbfile'] + '.xml'
        comparisons = compare_definition(parsed, files[db], selected['normal_size'])
        rows.append({'path': path.name, 'size': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
                     'selector': selector, 'database': db, 'database_sha256': hashlib.sha256(files[db]).hexdigest(),
                     'extent_equal': parsed['extent'] == selected['extended_size'],
                     **parsed, 'comparisons': comparisons})
    return {'schema_version': 1, 'mode': 'static-only', 'installer': source,
            'scope': 'narrow research XDF storage and affine declarations versus installer XML; not physical semantics',
            'files': rows, 'totals': {'files': len(rows), 'tables': sum(len(r['tables']) for r in rows),
                                     'axes': sum(len(r['comparisons']) for r in rows),
                                     'failed_checks': sum(not v for r in rows for c in r['comparisons'] for v in c['checks'].values())
                                                      + sum(not r['extent_equal'] for r in rows)},
            'programming_authorized': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('xdf_root', type=Path)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--check', type=Path)
    args = parser.parse_args()
    actual = audit(args.root, args.xdf_root)
    if args.check:
        if not matches(actual, json.loads(args.check.read_text())):
            parser.exit(1, 'Definition evidence differs\n')
        print('Buell definition evidence matches saved output')
    else:
        print(json.dumps(actual, indent=2))


if __name__ == '__main__':
    main()
