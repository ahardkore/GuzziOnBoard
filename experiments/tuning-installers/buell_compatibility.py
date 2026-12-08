"""Read-only Buell image/definition compatibility assessment, not build permission.

Explicit caller version, XDF selector and extent; no filename/length identity
inference, transport, repair, image output or target execution.
"""
import argparse
import json
from pathlib import Path
from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException

from buell_definition_check import compare_definition, parse_xdf
from buell_image_read import ImageReadError, read_exact_image
from buell_layout import identity, inspect_files, installer_xml
from buell_map_check import definition_database, observe_parsed
from buell_snapshot import SnapshotError, snapshot_layout
from xdf_id_census import MAX_XDF_BYTES


class CompatibilityError(ValueError):
    def __init__(self, code, detail):
        super().__init__(detail)
        self.code = code


def map_pairs(parsed, observations):
    """Reject partial/ambiguous owner joins rather than truncate a zip silently."""
    titles = [row['title'] for row in parsed['tables']]
    observed = [row.title for row in observations]
    if len(set(titles)) != len(titles) or titles != observed:
        raise CompatibilityError('map_owner_mismatch', 'Parsed and observed table owners disagree')
    return zip(parsed['tables'], observations)


def decode_maps(image, parsed, normal_size):
    """One boundary for original/candidate decoding and owner/error checks."""
    try:
        observations = observe_parsed(image, parsed, normal_size)
        list(map_pairs(parsed, observations))
        return observations
    except CompatibilityError:
        raise
    except ValueError as error:
        raise CompatibilityError('map_storage', str(error)) from error


def display_facts(observations):
    maps = [row.summary() for row in observations]
    return {'maps': maps,
            'lossless_display_available': bool(maps) and all(
                m['normalization']['status'] == 'available_under_reference_policy' for m in maps),
            'distinct_axis_knots': bool(maps) and all(
                m['strict_axis_interpolation_precondition'] for m in maps)}


def review_candidate(candidate, parsed, normal_size, conflicts, diff):
    """Candidate structural display facts, not calibration or edit approval."""
    facts = display_facts(())
    flags = []
    if conflicts:
        flags.append('definition_declaration_conflict')
    else:
        observations = decode_maps(candidate, parsed, normal_size)
        facts = display_facts(observations)
        if not facts['lossless_display_available']:
            flags.append('candidate_mixed_axis_order')
        elif not facts['distinct_axis_knots']:
            flags.append('candidate_non_distinct_axis_knots')
        if any(m['changed_axis_bytes'] for m in diff['maps']):
            flags.append('axis_bytes_changed')
        if any(m['changed_padding_bytes'] for m in diff['maps']):
            flags.append('row_padding_changed')
        if diff['outside_selected_maps_bytes']:
            flags.append('outside_selected_maps_changed')
    return {'status': 'offline_candidate_display_available' if facts['lossless_display_available']
                     else 'offline_candidate_display_blocked',
            'scope': 'candidate_selected_primary_map_structure_only',
            'candidate': dict(diff['candidate']), **facts, 'review_flags': flags,
            'candidate_semantics_verified': False, 'edit_approved': False,
            'tuning_build_authorized': False, 'programming_authorized': False}


def candidate_diff(original, candidate, parsed, observations):
    """Classify changed byte roles without approving edits or returning raw values.

    Parsed axes and decoded cell offsets belong to the existing definition/map
    owners. Roles may overlap and are counted independently, never inferred from
    a fixed family-wide "safe range" such as 670..1205. None explicitly means
    classification unavailable; an empty/partial observed owner list is invalid.
    """
    if not isinstance(candidate, bytes) or len(candidate) != len(original):
        raise CompatibilityError('candidate_extent', 'Candidate must match the exact input extent')
    changed = {i for i, (before, after) in enumerate(zip(original, candidate)) if before != after}
    if observations is None:
        return {'status': 'unclassified_definition_conflict', 'changed_bytes': len(changed),
                'candidate': identity(candidate), 'candidate_semantics_verified': False,
                'edit_approved': False}
    all_roles = set()
    results = []
    for table, observed in map_pairs(parsed, observations):
        axis_bytes = set()
        for key in ('x', 'y'):
            axis = table['axes'][key]
            axis_bytes.update(range(axis['address'], axis['storage_end']))
        z = table['axes']['z']
        cells = [{at + byte for byte in range(z['element_bytes'])}
                 for row in observed.offsets for at in row]
        cell_bytes = set().union(*cells)
        padding = set(range(z['address'], z['storage_end'])) - cell_bytes
        all_roles.update(axis_bytes | cell_bytes | padding)
        results.append({'table': observed.title,
                        'changed_cells': sum(bool(changed & cell) for cell in cells),
                        'changed_axis_bytes': len(changed & axis_bytes),
                        'changed_padding_bytes': len(changed & padding)})
    return {'status': 'classified_selected_map_roles_only', 'changed_bytes': len(changed),
            'outside_selected_maps_bytes': len(changed - all_roles), 'maps': results,
            'overlapping_roles_count_independently': True, 'candidate': identity(candidate),
            'candidate_semantics_verified': False, 'edit_approved': False}


def assess(image, expected_version, xdf_data, xdf_selector, inventory, xmls, candidate=None):
    """Pure assessment of complete bytes and caller-supplied audited layout facts.

    Extent matching and source-declaration agreement are not authentication.
    Unknown integrity/recovery/fitment cannot be overridden by report inputs.
    """
    try:
        plan = snapshot_layout(expected_version, inventory)
    except SnapshotError as error:
        raise CompatibilityError(error.code, str(error)) from error
    selector = expected_version[:5]
    selected, = [r for r in inventory['selectors'] if r['raw']['name'] == selector]
    if not isinstance(image, bytes) or len(image) not in (selected['normal_size'], plan.length):
        raise CompatibilityError('image_extent', 'Expected complete selected normal or extended image bytes')
    if not isinstance(xdf_selector, str):
        raise CompatibilityError('definition_selector', 'Expected explicit source definition selector')
    try:
        database = definition_database(inventory, selector, xdf_selector)
    except ValueError as error:
        raise CompatibilityError('definition_selector', str(error)) from error
    if not isinstance(xdf_data, bytes):
        raise CompatibilityError('definition_profile', 'Expected complete immutable XDF bytes')
    try:
        parsed = parse_xdf(xdf_data)
    except (ValueError, ParseError, DefusedXmlException) as error:
        # XML parser errors are also rejected, never treated as a missing map.
        # Do not catch BaseException (cancellation and interpreter exit).
        raise CompatibilityError('definition_profile', str(error)) from error
    if parsed['extent'] != plan.length:
        raise CompatibilityError('definition_extent', 'XDF extent differs from selected extended layout')
    if database not in xmls:
        raise CompatibilityError('definition_source_missing', 'Selected source database is unavailable')
    try:
        comparisons = compare_definition(parsed, xmls[database], selected['normal_size'])
    except ValueError as error:
        raise CompatibilityError('definition_source', str(error)) from error
    conflicts = [{'table': row['table'], 'axis': row['axis'],
                  'failed_checks': sorted(k for k, value in row['checks'].items() if not value)}
                 for row in comparisons if not all(row['checks'].values())]
    observations = None
    if not conflicts:
        observations = decode_maps(image, parsed, selected['normal_size'])
    diff = candidate_diff(image, candidate, parsed, observations) if candidate is not None else None
    preview = display_facts(observations or ())
    maps = preview['maps']
    candidate_review = (review_candidate(candidate, parsed, selected['normal_size'], conflicts, diff)
                        if candidate is not None else None)
    display = preview['lossless_display_available']
    complete = len(image) == plan.length
    blockers = ['identity_not_authenticated', 'full_version_applicability_unverified',
                'calibration_integrity_algorithm_unverified', 'full_firmware_not_proven',
                'programming_and_recovery_contract_unverified', 'calibration_quality_unverified']
    if not complete:
        blockers.append('page_zero_region_missing')
    if conflicts:
        blockers.append('definition_declaration_conflict')
    if maps and not display:
        blockers.append('mixed_axis_order')
    return {'schema_version': 2, 'assessment_target': 'original_image',
            'status': 'offline_preview_available' if display else 'offline_preview_blocked',
            'scope': 'selected_primary_maps_only',
            'expected_version': expected_version, 'version_authority': 'caller_assertion_not_observed',
            'selector': selector, 'xdf_selector': xdf_selector,
            'image': identity(image), 'xdf': identity(xdf_data),
            'installer': dict(inventory['input']),
            'definition_database': {'path': database, **identity(xmls[database])},
            'normal_bytes': selected['normal_size'], 'extended_bytes': plan.length,
            'complete_eeprom_extent': complete, 'repeat_acquisitions_verified': False,
            'definition_declarations_agree': not conflicts, 'definition_conflicts': conflicts,
            'lossless_display_available': display,
            'distinct_axis_knots': preview['distinct_axis_knots'],
            'maps': maps, 'blockers': blockers, 'candidate_diff': diff, 'candidate_review': candidate_review,
            'identity_authenticated': False, 'calibration_integrity_verified': False,
            'full_firmware_proven': False, 'interpolation_authorized': False,
            'tuning_build_authorized': False, 'programming_authorized': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('xdf', type=Path)
    parser.add_argument('--candidate', type=Path, help='Optional same-extent candidate for byte-role diff and separate structural display review')
    parser.add_argument('--expected-version', required=True)
    parser.add_argument('--xdf-selector', required=True)
    parser.add_argument('--extent', required=True, choices=('normal', 'extended'))
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[2])
    args = parser.parse_args()
    try:
        source, xmls = installer_xml(args.root)
        inventory = {'input': source, **inspect_files(xmls)}
        plan = snapshot_layout(args.expected_version, inventory)
        selected, = [r for r in inventory['selectors'] if r['raw']['name'] == args.expected_version[:5]]
        size = plan.length if args.extent == 'extended' else selected['normal_size']
        with args.image.open('rb') as stream:
            image = read_exact_image(stream, size)
        with args.xdf.open('rb') as stream:
            xdf = stream.read(MAX_XDF_BYTES + 1)
        candidate = None
        if args.candidate is not None:
            with args.candidate.open('rb') as stream:
                candidate = read_exact_image(stream, len(image))
        result = assess(image, args.expected_version, xdf, args.xdf_selector, inventory, xmls, candidate)
    except (OSError, CompatibilityError, SnapshotError, ImageReadError) as error:
        print(json.dumps({'status': 'rejected', 'code': getattr(error, 'code', 'local_io_error'),
                          'detail': str(error)}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
