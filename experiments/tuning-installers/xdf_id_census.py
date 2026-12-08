"""Read-only XDF ID, selector and storage-attribute census, not an interpreter.

Normalization matches GuzziOnBoard maps.py at the documented research baseline;
results do not model native zero-ID allocation or prove image compatibility.
"""
import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from defusedxml import ElementTree

# Same per-file resource ceiling as the compared GuzziOnBoard XDF reader.
MAX_XDF_BYTES = 8 * 1024 * 1024
STORAGE_ATTRIBUTES = ('mmedtypeflags', 'mmedelementsizebits', 'mmedstartbit')


def normalise_id(value):
    text = (value or '').strip().lower()
    digits = text[2:] if text.startswith('0x') else ''
    if digits and all(c in '0123456789abcdef' for c in digits):
        return '0x' + (digits.lstrip('0') or '0')
    return text


def attribute_histograms(histograms):
    """Retain omission separately from empty strings and literal zero spellings."""
    return {attribute: [{'raw_value': value, 'count': count}
                        for value, count in sorted(counts.items(),
                                                   key=lambda pair: (pair[0] is not None, pair[0] or ''))]
            for attribute, counts in histograms.items()}


def inspect_xdf(data):
    if len(data) > MAX_XDF_BYTES:
        raise ValueError('XDF exceeds the compared reader size limit')
    root = ElementTree.fromstring(data)
    if root.tag != 'XDFFORMAT':
        raise ValueError(f'Expected unnamespaced XDFFORMAT root, found {root.tag!r}')
    ids = defaultdict(list)
    links = []
    selectors = {}
    for ordinal, node in enumerate(root):
        raw_id = node.get('uniqueid')
        if raw_id:
            ids[normalise_id(raw_id)].append({
                'ordinal': ordinal, 'kind': node.tag, 'raw_id': raw_id,
                'title': node.findtext('title'),
            })
        for axis in node.iter('XDFAXIS'):
            info = axis.find('embedinfo')
            if info is not None:
                kind = info.get('type')
                row = selectors.setdefault(kind, {
                    'type': kind, 'axes': 0, 'link_attribute_present': 0,
                    'link_attribute_nonempty': 0, 'own_address_attribute_present': 0,
                    'link_and_own_address_present': 0,
                })
                has_link = info.get('linkobjid') is not None
                embedded = axis.find('EMBEDDEDDATA')
                own = embedded is not None and embedded.get('mmedaddress') is not None
                row['axes'] += 1
                row['link_attribute_present'] += has_link
                row['link_attribute_nonempty'] += bool((info.get('linkobjid') or '').strip())
                row['own_address_attribute_present'] += own
                row['link_and_own_address_present'] += has_link and own
            if info is not None and info.get('linkobjid') is not None:
                raw = info.get('linkobjid')
                links.append({'owner_ordinal': ordinal, 'owner_raw_id': raw_id,
                              'axis': axis.get('id'), 'raw_id': raw,
                              'normalised_id': normalise_id(raw), 'type': info.get('type')})
    storage = {attribute: Counter() for attribute in STORAGE_ATTRIBUTES}
    descriptor_count = 0
    for descriptor in root.iter('EMBEDDEDDATA'):
        descriptor_count += 1
        for attribute, histogram in storage.items():
            histogram[descriptor.get(attribute)] += 1
    duplicates = [{'normalised_id': key, 'declarations': declarations}
                  for key, declarations in sorted(ids.items()) if len(declarations) > 1]
    ambiguous = [link for link in links if len(ids.get(link['normalised_id'], [])) > 1]
    return {'object_id_count': sum(map(len, ids.values())), 'axis_link_count': len(links),
            'duplicate_ids': duplicates, 'ambiguous_axis_links': ambiguous,
            'storage_descriptor_count': descriptor_count,
            'storage_attributes': attribute_histograms(storage),
            'axis_selectors': sorted(selectors.values(), key=lambda r: (r['type'] is not None, r['type'] or ''))}


def census(root):
    files = []
    for path in sorted(root.rglob('*.xdf')):
        with path.open('rb') as stream:
            data = stream.read(MAX_XDF_BYTES + 1)
        files.append({'path': path.relative_to(root).as_posix(), 'size': len(data),
                      'sha256': hashlib.sha256(data).hexdigest(), **inspect_xdf(data)})
    if not files:
        raise ValueError('No .xdf files found; refusing an empty census')
    selectors = {}
    storage = {attribute: Counter() for attribute in STORAGE_ATTRIBUTES}
    for file in files:
        for attribute, histogram in file['storage_attributes'].items():
            for entry in histogram:
                storage[attribute][entry['raw_value']] += entry['count']
        for row in file['axis_selectors']:
            total = selectors.setdefault(row['type'], {k: (v if k == 'type' else 0) for k, v in row.items()})
            for key, value in row.items():
                if key != 'type':
                    total[key] += value
    return {'schema_version': 3,
            'scope': 'declared IDs, axis selectors/references and raw EMBEDDEDDATA attribute census only',
            'storage_descriptor_count': sum(f['storage_descriptor_count'] for f in files),
            'storage_attributes': attribute_histograms(storage),
            'axis_selectors': sorted(selectors.values(), key=lambda r: (r['type'] is not None, r['type'] or '')),
            'normalisation': 'GuzziOnBoard maps.py _normalise_id at documented baseline',
            'totals': {'files': len(files),
                       'files_with_duplicate_ids': sum(bool(f['duplicate_ids']) for f in files),
                       'duplicate_id_groups': sum(len(f['duplicate_ids']) for f in files),
                       'ambiguous_axis_links': sum(len(f['ambiguous_axis_links']) for f in files)},
            'files': files}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='local guzzionboard/xdfs directory')
    parser.add_argument('--check', type=Path, help='compare against a saved census without writing')
    args = parser.parse_args()
    actual = census(args.root)
    if args.check:
        if actual != json.loads(args.check.read_text()):
            parser.exit(1, 'XDF ID census differs from saved evidence\n')
        print('XDF ID census matches saved evidence')
    else:
        print(json.dumps(actual, indent=2))


if __name__ == '__main__':
    main()
