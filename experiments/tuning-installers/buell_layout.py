"""Statically audit EcmSpy EEPROM geometry and optionally compare a Python literal.

No vendor code, Python baseline code, or ECU operation is executed.
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re

from defusedxml import ElementTree as ET
from refinery.units.formats.archive.xtinno import xtinno
from synthetic_payload import matches

INPUT = 'EcmSpy_Mono_2.0-Setup.exe'
PREFIX = 'data/{app}/'
MAX_XML_BYTES = 8 * 1024 * 1024


def identity(data):
    return {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}


def dataset(data):
    if len(data) > MAX_XML_BYTES:
        raise ValueError('XML size limit exceeded')
    root = ET.fromstring(data)
    if not root.tag.startswith('{') or root.tag.split('}')[-1] != 'dataSet':
        raise ValueError('Expected namespaced dataSet')
    namespace = root.tag.split('}')[0] + '}'
    return root, namespace


def field(row, namespace, name):
    values = row.findall(namespace + name)
    if len(values) != 1 or values[0].text is None:
        raise ValueError(f'Missing or duplicate field: {name}')
    return values[0].text


def integer(text):
    if not re.fullmatch(r'[0-9]+', text):
        raise ValueError(f'Invalid unsigned decimal: {text!r}')
    return int(text)


def geometry(data):
    root, ns = dataset(data)
    declarations = root.findall(ns + 'eeprom')
    if len(declarations) != 1:
        raise ValueError('Expected exactly one EEPROM declaration')
    count = integer(field(declarations[0], ns, 'pages'))
    if not 1 <= count <= 255:
        raise ValueError('Page count outside byte-addressed range')
    pages = {}
    for row in root.findall(ns + 'pages'):
        page = integer(field(row, ns, 'page'))
        size = integer(field(row, ns, 'size'))
        if page in pages or page > count or not 1 <= size <= 256:
            raise ValueError('Duplicate/out-of-range page or invalid page size')
        pages[page] = size
    if set(pages) - {0} != set(range(1, count + 1)):
        raise ValueError('Missing normal page')
    return {'normal_page_count': count,
            'pages': [{'page': p, 'size': pages[p]} for p in sorted(pages)],
            'normal_size': sum(size for p, size in pages.items() if p),
            'page_zero_size': pages.get(0, 0)}


def inspect_files(files):
    data = files['files.xml']
    root, ns = dataset(data)
    rows = []
    names = set()
    definitions = {}
    for row in root.findall(ns + 'ecm'):
        raw = {key: field(row, ns, key) for key in ('name', 'dbfile', 'size', 'xsize')}
        if raw['name'] in names:
            raise ValueError('Duplicate ECM selector')
        names.add(raw['name'])
        if not re.fullmatch(r'[A-Za-z0-9_]+', raw['dbfile']):
            raise ValueError('Unsafe database selector')
        path = raw['dbfile'] + '.xml'
        if path not in definitions:
            blob = files[path]
            definitions[path] = {'path': PREFIX + path, **identity(blob), **geometry(blob)}
        layout = definitions[path]
        normal, extended = integer(raw['size']), integer(raw['xsize'])
        problems = []
        if normal != layout['normal_size']:
            problems.append('size differs from sum of normal pages')
        if extended != layout['normal_size'] + layout['page_zero_size']:
            problems.append('xsize differs from normal pages plus page zero')
        rows.append({'raw': raw, 'normal_size': normal, 'extended_size': extended,
                     'database_path': PREFIX + path, 'issues': problems})
    if not rows:
        raise ValueError('Empty ECM selector table')
    return {'files_xml': {'path': PREFIX + 'files.xml', **identity(data)},
            'selectors': rows, 'databases': list(definitions.values())}


def compare_literal(result, source):
    tree = ast.parse(source)
    assignments = [node.value for node in tree.body if isinstance(node, ast.Assign)
                   and any(isinstance(target, ast.Name) and target.id == 'IMAGE_LAYOUTS'
                           for target in node.targets)]
    if len(assignments) != 1:
        raise ValueError('Expected exactly one IMAGE_LAYOUTS literal')
    baseline = ast.literal_eval(assignments[0])
    definitions = {d['path']: d for d in result['databases']}
    comparisons = []
    for row in result['selectors']:
        name = row['raw']['name']
        definition = definitions[row['database_path']]
        expected = tuple((p['page'], p['size']) for p in definition['pages'])
        # GOB includes page zero first when present; compare ordered pairs, not totals.
        actual = baseline.get(name)
        comparisons.append({'selector': name,
                            'status': 'missing' if actual is None else
                                      ('equal' if actual == expected else 'different')})
    return {'source': identity(source), 'comparison': comparisons,
            'baseline_only_selectors': sorted(set(baseline) - {r['raw']['name'] for r in result['selectors']})}


def installer_xml(root):
    """Single owner for checksum-verified XML extraction from the local installer.

    A checkout without the proprietary installer falls back to the labelled
    synthetic payload in ``fixtures/synthetic-ecmspy-payload``; that payload
    carries ``payload_mode`` so every consumer can report that it is not the
    vendor archive.
    """
    if not (root / INPUT).is_file():
        from synthetic_payload import available, payload
        if available():
            return payload()
        raise FileNotFoundError(root / INPUT)
    source = (root / INPUT).read_bytes()
    files = {}
    for entry in xtinno().unpack(bytearray(source)):
        if not entry.path.startswith(PREFIX) or not entry.path.endswith('.xml'):
            continue
        name = entry.path[len(PREFIX):]
        if name in files:
            raise ValueError('Duplicate archive XML path')
        files[name] = bytes(entry.get_data())
    return {'path': INPUT, **identity(source)}, files


def audit(root, baseline=None):
    source, files = installer_xml(root)
    result = {'schema_version': 1, 'mode': 'static-only',
              'scope': 'files.xml selectors and referenced EEPROM page declarations, not physical geometry',
              'input': source, **inspect_files(files)}
    if baseline:
        result['baseline'] = compare_literal(result, baseline.read_bytes())
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--baseline', type=Path, help='Read IMAGE_LAYOUTS via AST literal evaluation only')
    parser.add_argument('--check', type=Path)
    args = parser.parse_args()
    result = audit(args.root, args.baseline)
    if args.check:
        if not matches(result, json.loads(args.check.read_text())):
            parser.exit(1, 'Buell layout evidence differs from saved inventory\n')
        print('Buell layout evidence matches saved inventory')
    else:
        print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
