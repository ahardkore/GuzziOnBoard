"""Synthetic stand-in for the EcmSpy installer payload; no vendor bytes.

`EcmSpy_Mono_2.0-Setup.exe` is a proprietary installer with no public host, so a
clean checkout cannot extract `data/{app}/*.xml` from it. This module rebuilds
only the *declarations* the archive's readers consume — the `files.xml` selector
table, each database's page geometry, and the four primary map rows with their
x/y axis rows — from evidence this archive already pins:

* `buell-layout-evidence.json` — selector rows and page geometry
* `buell-definition-evidence.json` — which axis row each table references
* `buell-database-evidence.json` — the exact XML field values per row

The result is a fixture that exercises the same parsers on a checkout without the
installer. It is **not** the vendor payload and never claims to be: every result
carries `payload_mode: synthetic-payload`, `vendor_installer_recorded` names the
installer SHA-256 that is *not* being verified, and evidence comparisons in the
tests mask only payload identity (file sizes and hashes), never a declaration.

Rebuild with `python3 synthetic_payload.py --build`; `--check` re-derives the
fixture and fails if the committed bytes drift.
"""
import argparse
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURE = HERE / 'fixtures/synthetic-ecmspy-payload'
INPUT = 'EcmSpy_Mono_2.0-Setup.exe'
MODE = 'synthetic-payload'
PREFIX = 'data/{app}/'
TABLE_NAMES = {'Tab_Spark_Front': 'Timing Table Front', 'Tab_Spark_Rear': 'Timing Table Rear',
               'Tab_Fuel_Front': 'Fuel Map Front', 'Tab_Fuel_Rear': 'Fuel Map Rear'}
FIELDS = ('offset', 'size', 'elements', 'elemsize', 'rows', 'cols', 'skip',
          'scale', 'translate', 'uniqueid', 'type')
PAYLOAD_IDENTITY_KEYS = ('installer', 'input', 'files_xml', 'database_sha256',
                         'payload_mode', 'analysis_mode', 'deferral')


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _evidence(name):
    return json.loads((HERE / name).read_text())


def _xml_text(tag, namespace, blocks):
    head = f'<dataSet xmlns="{namespace}">'
    body = '\n'.join(blocks)
    return (head + '\n' + body + '\n</dataSet>\n').encode('ascii')


def _row(tag, fields):
    inner = ''.join(f'<{name}>{fields[name]}</{name}>' for name in fields)
    return f'<{tag}>{inner}</{tag}>'


def declarations():
    """Return (files.xml bytes, {database name: xml bytes}, provenance counts)."""
    layout = _evidence('buell-layout-evidence.json')
    definition = _evidence('buell-definition-evidence.json')
    database = _evidence('buell-database-evidence.json')

    databases = {row['path']: row for row in layout['databases']}
    # Which axis row each table names, per database, from the XDF comparison rows.
    references = {}
    for row in definition['files']:
        key = PREFIX + row['database']
        for comparison in row['comparisons']:
            if comparison['axis'] in ('x', 'y'):
                references.setdefault(key, {}).setdefault(
                    (comparison['table'], comparison['axis']), set()).add(comparison['source_name'])

    rows = {}
    for selector in database['selectors']:
        key = PREFIX + selector['xml_database']['path']
        target = rows.setdefault(key, {})
        for comparison in selector['comparisons']:
            name = (TABLE_NAMES[comparison['table']] if comparison['axis'] == 'z'
                    else comparison['xml_name'])
            values = {name: comparison['xml_raw'][name] for name in FIELDS}
            previous = target.get(name)
            if previous is not None and previous != values:
                raise ValueError('conflicting declaration for ' + name)
            target[name] = values

    files = {}
    for key, declared in databases.items():
        name = key[len(PREFIX):]
        if key not in rows:
            raise ValueError('no declarations for ' + key)
        for table in TABLE_NAMES.values():
            if table not in rows[key]:
                raise ValueError('missing map row ' + table)
        blocks = [f'<eeprom><pages>{declared["normal_page_count"]}</pages></eeprom>']
        blocks += [_row('pages', {'page': row['page'], 'size': row['size']})
                   for row in declared['pages']]
        for row_name, declared_values in rows[key].items():
            values = dict(declared_values)
            table = _table_of(row_name)
            for axis in ('x', 'y'):
                names = references.get(key, {}).get((table, axis), set()) if table else set()
                if len(names) > 1:
                    raise ValueError('ambiguous axis reference for ' + row_name)
                if names:
                    values[axis + 'axis'] = next(iter(names))
            order = FIELDS + tuple(sorted(k for k in values if k not in FIELDS))
            fields = {'name': row_name, **{k: values[k] for k in order}}
            blocks.append(_row('eeoffsets', fields))
        files[name] = _xml_text('dataSet', name.removesuffix('.xml'), blocks)

    selectors = ''.join(
        _row('ecm', {name: row['raw'][name] for name in ('name', 'dbfile', 'size', 'xsize')})
        for row in layout['selectors'])
    files_xml = _xml_text('dataSet', 'files', [selectors])
    return files_xml, files


def _table_of(name):
    for table, title in TABLE_NAMES.items():
        if title == name:
            return table
    return None


def build():
    files_xml, databases = declarations()
    FIXTURE.mkdir(parents=True, exist_ok=True)
    written = {'files.xml': files_xml}
    written.update({('databases/' + name): data for name, data in databases.items()})
    manifest = {
        'schema_version': 1,
        'mode': MODE,
        'provenance': 'declarations rebuilt from pinned archive evidence; no vendor bytes copied',
        'sources': ['buell-layout-evidence.json', 'buell-definition-evidence.json',
                    'buell-database-evidence.json'],
        'vendor_installer_recorded': _recorded_installer(),
        'scope': 'selectors, page geometry and the four primary map/axis rows only',
        'files': {path: {'size': len(data), 'sha256': _hash(data)}
                  for path, data in sorted(written.items())},
    }
    for path, data in written.items():
        target = FIXTURE / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    (FIXTURE / 'manifest.json').write_bytes(
        (json.dumps(manifest, indent=2, sort_keys=True) + '\n').encode('ascii'))
    return manifest


def _recorded_installer():
    pins = _evidence('evidence.json')['installers']
    entry, = [row for row in pins if row['path'] == INPUT]
    return {'path': INPUT, 'size': entry['size'], 'sha256': entry['sha256'], 'verified': False}


def available():
    return (FIXTURE / 'manifest.json').is_file()


def manifest():
    return json.loads((FIXTURE / 'manifest.json').read_text())


def payload():
    """Installer-shaped payload the readers consume, labelled as synthetic."""
    files = {'files.xml': (FIXTURE / 'files.xml').read_bytes()}
    for name in manifest()['files']:
        if name == 'files.xml':
            continue
        files[Path(name).name] = (FIXTURE / name).read_bytes()
    blob = b''.join(files[name] for name in sorted(files))
    identity = {'path': 'fixtures/synthetic-ecmspy-payload',
                'size': len(blob),
                'sha256': _hash(blob),
                'payload_mode': MODE,
                'vendor_installer_recorded': manifest()['vendor_installer_recorded']}
    return identity, files


def provenance(result):
    """The payload provenance carried by an audit/check/assessment result."""
    if not isinstance(result, dict):
        return {'payload_mode': 'unknown', 'verified': None}
    for key in ('payload_mode', 'analysis_mode'):
        if isinstance(result.get(key), str):
            return {'payload_mode': result[key], 'verified': result[key] == 'vendor-installer'}
    for key in ('installer', 'input'):
        if isinstance(result.get(key), dict):
            return {'payload_mode': result[key].get('payload_mode', 'vendor-installer'),
                    'verified': result[key].get('payload_mode') != MODE}
    if isinstance(result.get('cases'), list) and result['cases']:
        return provenance(result['cases'][0]['assessment'])
    return {'payload_mode': 'vendor-installer', 'verified': True}


def mask(value):
    """Drop payload identity (installer, files.xml and database sizes/hashes)."""
    if isinstance(value, dict):
        path = value.get('path')
        payload_identity = isinstance(path, str) and (
            path.endswith('.xml') or path == INPUT or path.startswith('fixtures/'))
        out = {}
        for key, item in value.items():
            if key in PAYLOAD_IDENTITY_KEYS:
                continue
            if payload_identity and key in ('size', 'sha256'):
                continue
            out[key] = mask(item)
        return out
    if isinstance(value, list):
        return [mask(item) for item in value]
    return value


def matches(result, expected):
    """Equality where only payload identity may differ from the saved evidence."""
    if provenance(result)['payload_mode'] != 'vendor-installer':
        return mask(result) == mask(expected)
    return result == expected


def assert_evidence(case, result, expected):
    """Assert evidence equality, allowing only payload identity to differ."""
    stats = provenance(result)
    if stats['payload_mode'] != 'vendor-installer':
        case.assertEqual(mask(result), mask(expected))
        case.assertFalse(stats['verified'])
    else:
        case.assertEqual(result, expected)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build', action='store_true', help='rewrite the fixture from pinned evidence')
    parser.add_argument('--check', action='store_true', help='fail if the committed fixture drifted')
    args = parser.parse_args()
    files_xml, databases = declarations()
    if args.build:
        print(json.dumps(build(), indent=2))
        return 0
    expected = {'files.xml': files_xml, **{('databases/' + name): data
                                           for name, data in databases.items()}}
    actual = {path: (FIXTURE / path).read_bytes() for path in expected}
    drift = sorted(path for path in expected if expected[path] != actual.get(path))
    if drift:
        parser.exit(1, 'synthetic payload drifted: ' + ', '.join(drift) + '\n')
    print(json.dumps({'status': 'matches', 'files': len(expected),
                      'payload_mode': MODE}, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
