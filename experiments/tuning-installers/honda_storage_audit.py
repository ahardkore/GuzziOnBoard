"""All-cell, in-memory A01 storage audit, not an engineering-value tune builder.

Independent narrow XML storage geometry is compared with the actual pinned
Embedded reader/writer for every data/embedded-axis element. Unknown layouts
reject; this is not another general XDF implementation or an ECU writer.
"""
import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

from honda_closure import (DEFAULT_CACHE, HERE, changed_offsets, context_for,
                           pinned_modules)
from honda_undo import make_receipt, undo


@dataclass(frozen=True)
class Storage:
    address: int
    bits: int
    rows: int
    cols: int
    positions: tuple

    @property
    def size(self):
        return self.bits // 8


def reference_storage(node, image_size):
    """Only unsigned big-endian, contiguous A01 data or scalar-stride vectors.

    Deliberately independent of upstream Embedded.positions/read/write_one.
    Static-label axes have no mmedaddress and return None.
    """
    if node is None or node.get('mmedaddress') is None:
        return None
    allowed = {'mmedaddress', 'mmedelementsizebits', 'mmedrowcount', 'mmedcolcount',
               'mmedmajorstridebits', 'mmedminorstridebits'}
    if set(node.attrib) - allowed:
        raise ValueError('unreviewed storage attributes')
    number = lambda key, default: int(node.get(key, str(default)), 0)
    address = number('mmedaddress', 0)
    bits = number('mmedelementsizebits', 8)
    rows, cols = number('mmedrowcount', 1), number('mmedcolcount', 1)
    major, minor = number('mmedmajorstridebits', 0), number('mmedminorstridebits', 0)
    if bits not in (8, 16) or rows < 1 or cols < 1 or rows*cols > 4096:
        raise ValueError('unreviewed scalar extent')
    if minor != 0 or major not in (0, bits) or (major == bits and rows != 1):
        raise ValueError('unreviewed A01 storage stride')
    size = bits // 8
    positions = tuple(address + i*size for i in range(rows*cols))
    if address < 0 or positions[-1] + size > image_size:
        raise ValueError('storage outside image')
    return Storage(address, bits, rows, cols, positions)


def reference_tables(xml_bytes, image_size):
    if len(xml_bytes) > 128*1024 or b'<!DOCTYPE' in xml_bytes.upper() or b'<!ENTITY' in xml_bytes.upper():
        raise ValueError('unreviewed XML')
    root = ET.fromstring(xml_bytes)
    defaults = root.find('XDFHEADER/DEFAULTS')
    base = root.find('XDFHEADER/BASEOFFSET')
    if (root.tag != 'XDFFORMAT' or defaults is None or base is None
            or defaults.get('lsbfirst') != '0' or defaults.get('signed') != '0'
            or defaults.get('float') != '0' or int(base.get('offset', '-1'), 0) != 0
            or base.get('subtract') != '0'):
        raise ValueError('unreviewed XDF defaults/base')
    result = {}
    for table in root.findall('XDFTABLE'):
        roles = {role: reference_storage(table.find(f"XDFAXIS[@id='{axis}']/EMBEDDEDDATA"), image_size)
                 for role, axis in (('data', 'z'), ('x', 'x'), ('y', 'y'))}
        if roles['data'] is None:
            raise ValueError('missing table storage')
        key = (table.get('uniqueid'), roles['data'].address)
        if key in result:
            raise ValueError('ambiguous XML owner')
        result[key] = {'title': table.findtext('title'), 'roles': roles}
    if not result:
        raise ValueError('no tables')
    return result


def scalar_array(pkg, embedded, spec, image):
    if (embedded.address != spec.address or embedded.size_bits != spec.bits
            or embedded.rows != spec.rows or embedded.cols != spec.cols
            or embedded.signed or embedded.is_float or embedded.little_endian is True):
        raise ValueError('upstream storage differs from independent declaration')
    original = [int.from_bytes(image[a:a+spec.size], 'big') for a in spec.positions]
    expected_positions = [(a, spec.size) for a in spec.positions]
    if embedded.positions(spec.address) != expected_positions:
        raise AssertionError('upstream element position mismatch')
    if embedded.read(image, spec.address, little_endian=False) != original:
        raise AssertionError('independent raw decode mismatch')
    mutated = bytearray(image)
    expected = bytearray(image)
    spans = []
    scope = set()
    for index, (address, value) in enumerate(zip(spec.positions, original)):
        before = image[address:address+spec.size]
        after = (value ^ 1).to_bytes(spec.size, 'big')
        expected[address:address+spec.size] = after
        observed = embedded.write_one(mutated, spec.address, index, value ^ 1, little_endian=False)
        if observed != (address, before, after):
            raise AssertionError('scalar write receipt mismatch')
        spans.append({'image_offset': hex(address), 'before_hex': before.hex(), 'after_hex': after.hex()})
        scope.update(range(address, address+spec.size))
    if mutated != expected:
        raise AssertionError('all-cell write changed unexpected bytes')
    if embedded.read(bytes(mutated), spec.address, little_endian=False) != [value ^ 1 for value in original]:
        raise AssertionError('all-cell readback mismatch')
    # Actual checksum routine on each entire-array candidate, not one candidate per cell.
    context = context_for(pkg, spans)
    output = pkg.honda_tuning.update(bytes(mutated), context)
    independent = bytearray(expected)
    slot = pkg.honda_tuning.CHECKSUM_OFFSET
    independent[slot] = -sum(expected[:slot] + expected[slot+1:]) & 255
    if output != independent or sum(output) & 255:
        raise AssertionError('whole-array checksum disagreement')
    if not changed_offsets(image, output) <= scope | {slot}:
        raise AssertionError('checksum candidate out-of-scope')
    receipt = make_receipt(image, output, scope | {slot})
    if undo(output, receipt) != image:
        raise AssertionError('whole-array exact undo failure')
    # Boundary failures must reject before mutating the caller's buffer.
    rejections = []
    for name, index, raw in [('negative_index', -1, 0), ('past_last_index', len(original), 0),
                             ('negative_raw', 0, -1), ('overflow_raw', 0, 1 << spec.bits),
                             ('boolean_raw', 0, True), ('fractional_raw', 0, 1.5)]:
        probe = bytearray(image)
        try:
            embedded.write_one(probe, spec.address, index, raw, little_endian=False)
        except pkg.maps.XdfError:
            if probe != image:
                raise AssertionError('rejected write mutated input')
            rejections.append(name)
        else:
            raise AssertionError('invalid scalar write accepted: ' + name)
    truncated = image[:spec.positions[-1] + spec.size - 1]
    for name in ('truncated_read', 'truncated_write'):
        probe = bytearray(truncated)
        try:
            if name == 'truncated_read':
                embedded.read(truncated, spec.address, little_endian=False)
            else:
                embedded.write_one(probe, spec.address, len(original)-1, 0, little_endian=False)
        except pkg.maps.XdfError:
            if probe != truncated:
                raise AssertionError('rejected out-of-bounds write mutated input')
            rejections.append(name)
        else:
            raise AssertionError('truncated storage accepted')
    # Independently reverse every scalar through the actual writer too.
    for index, value in enumerate(original):
        embedded.write_one(mutated, spec.address, index, value, little_endian=False)
    if mutated != image:
        raise AssertionError('all-cell raw restoration mismatch')
    return {'elements': len(original), 'size_bits': spec.bits,
            'rows': spec.rows, 'cols': spec.cols, 'address': hex(spec.address),
            'independent_decode': True, 'every_raw_scalar_written': True,
            'independent_write_bytes': True, 'raw_readback': True,
            'raw_restoration_byte_exact': True, 'checksummed_candidate_undo_byte_exact': True,
            'boundary_rejections': rejections,
            'candidate_sha256': hashlib.sha256(output).hexdigest()}


def audit(pkg, xdf, image):
    if (not isinstance(image, bytes) or hashlib.sha256(image).hexdigest() != pkg.honda_tuning.SOURCE_SHA256
            or xdf.file_sha256 != pkg.honda_tuning.XDF_SHA256):
        raise ValueError('only pinned original A01 image and XDF admitted')
    # pinned_modules already verified file identity; verify the reread as well.
    xml_bytes = Path(xdf.path).read_bytes()
    if hashlib.sha256(xml_bytes).hexdigest() != xdf.file_sha256:
        raise ValueError('XDF changed after pin verification')
    independent = reference_tables(xml_bytes, len(image))
    if len(independent) != len(xdf.tables) or xdf.little_endian or xdf.base_offset != 0:
        raise ValueError('incomplete owner census or changed defaults')
    rows = []
    owners = set()
    physical = set()
    role_physical = {'data': set(), 'axis': set()}
    element_counts = Counter()
    static_axes = 0
    for table in xdf.tables:
        key = (table.uniqueid, table.embedded.address)
        if key in owners or key not in independent:
            raise ValueError('missing or duplicate table owner')
        owners.add(key)
        declared = independent[key]
        if table.title != declared['title']:
            raise ValueError('table owner title mismatch')
        for role in ('data', 'x', 'y'):
            embedded = table.embedded if role == 'data' else getattr(table, role).embedded
            spec = declared['roles'][role]
            if spec is None:
                if embedded is not None:
                    raise ValueError('static axis unexpectedly owns storage')
                static_axes += 1
                continue
            if embedded is None:
                raise ValueError('declared embedded storage unavailable')
            facts = scalar_array(pkg, embedded, spec, image)
            rows.append({'id': table.item_id, 'role': role, **facts})
            kind = 'data' if role == 'data' else 'axis'
            element_counts[kind] += facts['elements']
            for address in spec.positions:
                cell = (address, spec.size)
                physical.add(cell)
                role_physical[kind].add(cell)
    if owners != set(independent):
        raise ValueError('unjoined XML table')
    role_bytes = {kind: {b for a, size in cells for b in range(a, a+size)}
                  for kind, cells in role_physical.items()}
    return {'schema': 1, 'target': 'Honda CBR1000RR 2012 US / pinned A01 image',
            'source_sha256': hashlib.sha256(image).hexdigest(), 'xdf_sha256': xdf.file_sha256,
            'table_owners': len(owners), 'arrays_exercised': len(rows), 'static_axes': static_axes,
            'owner_element_counts': dict(sorted(element_counts.items())),
            'unique_physical_cells': len(physical),
            'unique_physical_bytes': len(role_bytes['data'] | role_bytes['axis']),
            'unique_physical_bytes_by_role': {k: len(v) for k, v in role_bytes.items()},
            'data_axis_overlap_bytes': len(role_bytes['data'] & role_bytes['axis']),
            'expected_boundary_rejections': sum(len(row['boundary_rejections']) for row in rows),
            'source_bytes_unchanged': hashlib.sha256(image).hexdigest() == pkg.honda_tuning.SOURCE_SHA256,
            'unique_physical_cells_by_role': {k: len(v) for k, v in role_physical.items()},
            'arrays': rows, 'all_declared_raw_cells_exercised': True,
            'synthetic_model': 'XOR raw bit zero in every scalar, one independent candidate per owner array',
            'engineering_inverse_exhaustive': False, 'all_single_cell_plans_exercised': False,
            'calibration_meaning_verified': False, 'tune_exported': False,
            'ecu_access': False, 'programming_established': False, 'recovery_established': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=DEFAULT_CACHE)
    parser.add_argument('--fetch', action='store_true')
    args = parser.parse_args()
    with pinned_modules(args.cache, args.fetch) as inputs:
        print(json.dumps(audit(*inputs), indent=2))
