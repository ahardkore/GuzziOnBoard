"""Static pinned SQLite/XML declaration comparison; no ECU or database-file writes.

Known research inputs only, not a hostile database upload service. SQL text is
fixed by this module; target SQL/scripts/extensions are never executed or loaded.
"""
import argparse
from contextlib import contextmanager
from decimal import Decimal
import gzip
import io
import json
from pathlib import Path
import sqlite3

from buell_capture_audit import read_artifact
from buell_definition_check import TABLE_NAMES
from buell_layout import dataset, field, identity, inspect_files, installer_xml, integer
from synthetic_payload import matches

MAX_COMPRESSED_BYTES = 1024 * 1024
MAX_DATABASE_BYTES = 4 * 1024 * 1024  # Local analysis policies, not ECU limits.
NUMERIC_FIELDS = ('offset', 'size', 'elements', 'elemsize', 'rows', 'cols', 'skip')


@contextmanager
def database(data):
    if len(data) > MAX_COMPRESSED_BYTES:
        raise ValueError('Compressed database exceeds local resource policy')
    with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
        raw = stream.read(MAX_DATABASE_BYTES + 1)
    if len(raw) > MAX_DATABASE_BYTES or not raw.startswith(b'SQLite format 3\0'):
        raise ValueError('Invalid or oversized SQLite input')
    conn = sqlite3.connect(':memory:')
    try:
        conn.deserialize(raw)
        conn.execute('PRAGMA trusted_schema=OFF')
        conn.execute('PRAGMA query_only=ON')
        conn.row_factory = sqlite3.Row
        owners = conn.execute("SELECT name, type FROM sqlite_schema WHERE name IN ('eeprom','eeoffsets')").fetchall()
        if sorted(tuple(r) for r in owners) != [('eeoffsets', 'table'), ('eeprom', 'table')]:
            raise ValueError('Missing or non-table definition owners')
        if [tuple(r) for r in conn.execute('PRAGMA quick_check')] != [('ok',)]:
            raise ValueError('SQLite quick_check failed')
        yield conn, identity(raw)
    finally:
        conn.close()


def unique(rows, context):
    rows = list(rows)
    if len(rows) != 1:
        raise ValueError('Missing or ambiguous ' + context)
    return rows[0]


def xml_rows(data):
    root, ns = dataset(data)
    names = {}
    for node in root.findall(ns + 'eeoffsets'):
        name = field(node, ns, 'name')
        names.setdefault(name, []).append(node)
    return names, ns


def compare_row(node, ns, row):
    raw = {name: field(node, ns, name) for name in NUMERIC_FIELDS + ('scale', 'translate', 'uniqueid', 'type')}
    checks = {name: integer(raw[name]) == row[name] for name in NUMERIC_FIELDS}
    checks.update(scale=Decimal(raw['scale']) == Decimal(row['scale']),
                  translate=Decimal(raw['translate']) == Decimal(row['translate']),
                  uniqueid=integer(raw['uniqueid']) == row['uniqueid'], type=raw['type'] == row['type'])
    return {'xml_name': field(node, ns, 'name'), 'database_varname': row['varname'],
            'xml_raw': raw, 'database': {name: row[name] for name in raw}, 'checks': checks}


def compare(conn, xmls, inventory):
    results = []
    for selector in inventory['selectors']:
        name = selector['raw']['name']
        if selector['issues']:
            raise ValueError('Inconsistent installer geometry')
        ee = unique(conn.execute('SELECT name,category,size,xsize FROM eeprom WHERE name=?', (name,)), 'EEPROM selector')
        dbfile = selector['raw']['dbfile'] + '.xml'
        names, ns = xml_rows(xmls[dbfile])
        comparisons = []
        for varname, source_name in TABLE_NAMES.items():
            node = unique(names.get(source_name, []), 'XML map')
            row = unique(conn.execute('SELECT * FROM eeoffsets WHERE category=? AND varname=?',
                                      (ee['category'], varname)), 'database map')
            comparisons.append({'table': varname, 'axis': 'z', **compare_row(node, ns, row)})
            for axis in ('x', 'y'):
                target = unique(names.get(field(node, ns, axis + 'axis'), []), 'XML axis')
                target_row = unique(conn.execute('SELECT * FROM eeoffsets WHERE category=? AND varname=?',
                                                 (ee['category'], row[axis + 'axis'])), 'database axis')
                comparisons.append({'table': varname, 'axis': axis, **compare_row(target, ns, target_row)})
        results.append({'selector': name, 'category': ee['category'],
                        'xml_database': {'path': dbfile, **identity(xmls[dbfile])},
                        'extent_checks': {'normal': ee['size'] == selector['normal_size'],
                                          'extended': ee['xsize'] == selector['extended_size']},
                        'comparisons': comparisons})
    return results


def check(root, cache, manifest):
    entry = unique(manifest['artifacts'], 'database artifact')
    compressed = read_artifact(cache, entry)
    source, xmls = installer_xml(root)
    inventory = inspect_files(xmls)
    with database(compressed) as (conn, db_identity):
        results = compare(conn, xmls, inventory)
        columns = [r['name'] for r in conn.execute('PRAGMA table_info(eeoffsets)')]
    differences = [{'selector': s['selector'], 'xml_database': s['xml_database']['path'],
                  'table': c['table'], 'axis': c['axis'],
                  'fields': [k for k, v in c['checks'].items() if not v],
                  'kind': 'semantic_declaration_difference'
                          if any(not v for k, v in c['checks'].items() if k != 'uniqueid')
                          else 'source_local_identity_only'}
                 for s in results for c in s['comparisons'] if not all(c['checks'].values())]
    return {'schema_version': 1, 'mode': 'static-sqlite-xml-comparison', 'installer': source,
            'database_artifact': entry, 'decompressed_database': db_identity,
            'eeoffsets_columns': columns, 'selectors': results, 'differences': differences,
            'totals': {'selectors': len(results), 'row_comparisons': sum(len(s['comparisons']) for s in results),
                       'row_differences': len(differences),
                       'semantic_row_differences': sum(d['kind'] == 'semantic_declaration_difference' for d in differences),
                       'identity_only_row_differences': sum(d['kind'] == 'source_local_identity_only' for d in differences),
                       'extent_differences': sum(not v for s in results for v in s['extent_checks'].values())},
            'independent_physical_confirmation': False, 'programming_authorized': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--manifest', type=Path, default=Path(__file__).with_name('buell-db-inputs.json'))
    parser.add_argument('--check', type=Path)
    args = parser.parse_args()
    result = check(args.root, args.cache, json.loads(args.manifest.read_text()))
    if args.check:
        if not matches(result, json.loads(args.check.read_text())):
            parser.exit(1, 'Database comparison differs from saved evidence\n')
        print('Buell database comparison matches saved evidence')
    else:
        print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
