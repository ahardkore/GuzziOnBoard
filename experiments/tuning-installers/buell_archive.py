"""Isolated POSIX local snapshot-archive publication reference.

Explicit local archive directory/name only. No CLI, raw-binary exporter, ECU transport, vendor
execution, automatic rollback, or REA/GuzziOnBoard integration. Tests use synthetic
captures in temporary directories. Requires a cooperative caller-owned directory.
"""
from dataclasses import dataclass
import hashlib
import io
import json
import os
import re
import uuid

from buell_image_read import MAX_IMAGE_BYTES, read_exact_image
from buell_snapshot import (Snapshot, capture_identifier, fields, parse_json_bytes, require,
                            snapshot_layout, validate)

ARCHIVE_KIND = 'offline-eeprom-snapshot-archive'
ARCHIVE_SCHEMA = 1


@dataclass(frozen=True)
class Publication:
    published: bool | None
    content_verified: bool
    file_synced: bool
    directory_synced: bool
    cancelled: bool
    stage: str
    error: str | None
    pending_name: str | None
    pending_state: str
    cleanup_errors: tuple
    retained_descriptors: tuple
    directory_identity: tuple | None

    @property
    def status(self):
        if self.published is None:
            return 'publication_outcome_unknown'
        if self.published:
            if self.error or self.cleanup_errors or not (self.content_verified and self.file_synced and self.directory_synced):
                return 'published_uncertain'
            return 'published_cancelled' if self.cancelled else 'published_and_directory_synced'
        if self.error or self.cleanup_errors:
            return 'not_published_with_error'
        return 'cancelled_before_publication'


def encode(document, expected_version, inventory):
    """Snapshot validation owns geometry/completeness; archive adds no ECU authority."""
    snapshot = validate(document, expected_version, inventory)
    envelope = {'schema_version': ARCHIVE_SCHEMA, 'kind': ARCHIVE_KIND,
                'snapshot': snapshot.summary(), 'data_hex': snapshot.data.hex()}
    data = (json.dumps(envelope, sort_keys=True, separators=(',', ':')) + '\n').encode('ascii')
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError('Archive exceeds local complete-read resource policy')
    return data


@dataclass(frozen=True)
class ArchivedSnapshot:
    """Historical bytes/metadata, never a newly completed pair of acquisitions."""
    recorded: Snapshot

    def summary(self):
        return {**self.recorded.summary(), 'status': 'offline-archive-consistency-only',
                'fresh_acquisition': False, 'repeat_acquisitions_verified': False,
                'acquisition_provenance': 'unverified_archive_metadata'}


def decode(data, expected_version, inventory):
    """Read-only bounded archive consistency, not authenticated recovery/admission.

    The caller supplies complete bytes; this function does not open a path or
    infer missing EOF, reconstruct two captures, write images or program an ECU.
    The inventory must come from the shared installer auditor, not the archive.
    """
    require(isinstance(data, bytes), 'archive_input_type', 'Archive input must be complete bytes')
    require(len(data) <= MAX_IMAGE_BYTES, 'archive_too_large', 'Archive exceeds local resource policy')
    document = parse_json_bytes(data, invalid_code='archive_invalid_json')
    fields(document, ('schema_version', 'kind', 'snapshot', 'data_hex'))
    require(type(document['schema_version']) is int and document['schema_version'] == ARCHIVE_SCHEMA,
            'archive_schema', 'Unsupported archive schema')
    require(document['kind'] == ARCHIVE_KIND, 'archive_kind', 'Unsupported archive kind')
    summary = document['snapshot']
    fields(summary, ('status', 'version', 'capture_ids', 'length', 'sha256', 'regions',
                     'layout_input_sha256', 'identity_authenticated', 'full_firmware_proven',
                     'programming_authorized'))
    require(summary['status'] == 'offline-consistency-only', 'archive_status', 'Unexpected recorded status')
    for flag in ('identity_authenticated', 'full_firmware_proven', 'programming_authorized'):
        require(summary[flag] is False, 'archive_authority_claim', 'Archive may not claim ' + flag)
    plan = snapshot_layout(expected_version, inventory)
    require(summary['version'] == expected_version, 'identity_mismatch', 'Full archived version does not match')
    require(summary['layout_input_sha256'] == plan.input_sha256,
            'archive_layout_mismatch', 'Archive was not recorded against the selected layout source')
    ids = summary['capture_ids']
    require(isinstance(ids, list) and len(ids) == 2, 'archive_capture_ids', 'Two historical capture IDs required')
    ids = tuple(capture_identifier(value) for value in ids)
    require(ids[0] != ids[1], 'reused_capture_id', 'Historical capture IDs must be distinct')
    require(type(summary['length']) is int and summary['length'] == plan.length,
            'archive_length', 'Recorded extent does not match selected layout')
    regions = summary['regions']
    require(isinstance(regions, list) and len(regions) == len(plan.regions),
            'archive_regions', 'Recorded regions must exactly match selected layout')
    observed_regions = []
    for region in regions:
        fields(region, ('page', 'file_offset', 'length'))
        values = tuple(region[key] for key in ('page', 'file_offset', 'length'))
        require(all(type(value) is int for value in values), 'archive_regions', 'Region values must be integers')
        observed_regions.append(values)
    require(tuple(observed_regions) == plan.regions, 'archive_regions', 'Region order/extent does not match layout')
    text = document['data_hex']
    require(isinstance(text, str) and len(text) == plan.length * 2,
            'archive_length', 'Archive data must have the exact selected extent')
    require(re.fullmatch(r'[0-9A-Fa-f]+', text) is not None,
            'archive_invalid_hex', 'Archive data requires hexadecimal byte pairs')
    raw = bytes.fromhex(text)
    require(summary['sha256'] == hashlib.sha256(raw).hexdigest(),
            'archive_digest_mismatch', 'Recorded data digest does not match bytes')
    return ArchivedSnapshot(Snapshot(expected_version, ids, raw, plan.regions, plan.input_sha256))


def verify(fd, expected):
    os.lseek(fd, 0, os.SEEK_SET)
    with io.FileIO(fd, mode='r', closefd=False) as stream:
        observed = read_exact_image(stream, len(expected))
    if observed != expected:
        raise ValueError('Archive byte comparison failed')


def publish(document, expected_version, inventory, directory, name, cancelled=lambda: False):
    """Exclusive hard-link publication, never replace/append or reuse a previous result.

    Receipt separates visibility, verified content, sync completion and cancellation.
    A published name is never deleted on later failure. No retry/rollback is
    attempted. Retained descriptors after failed close need human/OS-specific
    attention: close failure can be ambiguous; never blindly retry a numeric fd.
    """
    published = verified = file_synced = directory_synced = was_cancelled = False
    stage, error, pending, directory_identity = 'admission', None, None, None
    pending_state = 'none'
    pending_fd = directory_fd = final_fd = None
    cleanup_attempted = cancellation_started = False
    cleanup_errors, retained = [], []

    def checkpoint():
        nonlocal was_cancelled, cancellation_started
        cancellation_started = True
        try:
            value = cancelled()
        except Exception as exc:
            raise ValueError('Cancellation probe failed: ' + type(exc).__name__ + ': ' + str(exc)) from exc
        if type(value) is not bool:
            raise ValueError('Cancellation probe must return bool')
        was_cancelled |= value
        return was_cancelled

    try:
        if os.name != 'posix' or not all(hasattr(os, flag) for flag in ('O_DIRECTORY', 'O_NOFOLLOW')):
            raise ValueError('POSIX directory/no-follow operations required; no unsafe fallback')
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,95}\.snapshot\.json', name):
            raise ValueError('Expected a bounded basename ending .snapshot.json')
        data = encode(document, expected_version, inventory)
        if not checkpoint():
            stage = 'open_directory'
            directory_fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            stat = os.fstat(directory_fd)
            directory_identity = (stat.st_dev, stat.st_ino)
            pending = '.pending-' + uuid.uuid4().hex
            stage = 'create_pending'
            pending_state = 'creation_unknown'
            try:
                pending_fd = os.open(pending, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                     0o600, dir_fd=directory_fd)
            except FileExistsError:
                pending, pending_state = None, 'none'  # Foreign collision, never our cleanup.
                raise
            pending_state = 'owned'
            stage = 'write'
            offset = 0
            while offset < len(data):
                if checkpoint():
                    break
                count = os.write(pending_fd, data[offset:])
                if not 0 < count <= len(data) - offset:
                    raise ValueError('Write made invalid/no progress')
                offset += count
            if not was_cancelled:
                stage = 'verify_pending'
                verify(pending_fd, data)
                stage = 'sync_file'
                os.fsync(pending_fd)
                file_synced = True
                if not checkpoint():
                    stage = 'publish_link'
                    published = None  # A failed mutating call can have an ambiguous outcome.
                    try:
                        os.link(pending, name, src_dir_fd=directory_fd,
                                dst_dir_fd=directory_fd, follow_symlinks=False)
                    except FileExistsError:
                        published = False  # Exclusive destination collision: not our publication.
                        raise
                    published = True
                    checkpoint()  # Too late to undo publication; finish accounting.
                    stage = 'verify_published'
                    final_fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW, dir_fd=directory_fd)
                    a, b = os.fstat(pending_fd), os.fstat(final_fd)
                    if (a.st_dev, a.st_ino) != (b.st_dev, b.st_ino):
                        raise ValueError('Published name no longer identifies the prepared inode')
                    verify(final_fd, data)
                    verified = True
                    stage = 'remove_pending'
                    cleanup_attempted = True
                    pending_state = 'removal_unknown'
                    os.unlink(pending, dir_fd=directory_fd)
                    pending, pending_state = None, 'removed'
                    stage = 'sync_directory'
                    os.fsync(directory_fd)
                    directory_synced = True
                    stage = 'complete'
                    checkpoint()
    except (OSError, ValueError) as exc:
        error = type(exc).__name__ + ': ' + str(exc)
    finally:
        # Only remove a pending name we successfully created, never a collided name.
        if pending is not None and pending_fd is not None and not cleanup_attempted:
            try:
                pending_state = 'removal_unknown'
                os.unlink(pending, dir_fd=directory_fd)
                pending, pending_state = None, 'removed'
            except OSError as exc:
                cleanup_errors.append(('pending_unlink', str(exc)))
        for kind, fd in (('published_read', final_fd), ('pending', pending_fd), ('directory', directory_fd)):
            if fd is not None:
                try:
                    os.close(fd)
                except OSError as exc:
                    cleanup_errors.append((kind + '_close', str(exc)))
                    retained.append((kind, fd))
    if cancellation_started:
        try:
            checkpoint()  # Capture cancellation raised while closing owned resources.
        except (OSError, ValueError) as exc:
            if error is None:
                stage, error = 'completion_probe', type(exc).__name__ + ': ' + str(exc)
    return Publication(published, verified, file_synced, directory_synced, was_cancelled,
                       stage, error, pending, pending_state, tuple(cleanup_errors), tuple(retained), directory_identity)
