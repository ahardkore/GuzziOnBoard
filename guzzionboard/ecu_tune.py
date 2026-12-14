"""Read-only PowerTRONIC V4 .cdat inspection; format ported from the REA patch.

No vendor maps bundled or hardware validation claimed. XOR is not integrity.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from pathlib import Path

CDAT_XOR_KEY = b'yA7e@3r{.K1p9'
CDAT_XOR_KEY_LENGTH = len(CDAT_XOR_KEY)
MAX_FILE_BYTES = 8 * 1024 * 1024
LIMITATIONS = [
    'Read-only offline inspection; no ECU connection, writes or flashing.',
    'XOR obfuscation provides no authenticity or integrity guarantee.',
    'Component meaning, scaling, fitment and tune safety are not verified.',
    'Synthetic tests only; vendor corpus is not bundled or independently verified.',
]
_CONVERSIONS = {'X/10,XXXX.X', 'No Change', 'X*10', 'X*5', 'X/10', 'X/1000'}
_COMPONENT_KEYS = {'componentType', 'componentId', 'midPoint', 'formulaeConversion', 'tableStart'}


def _xor(data: bytes) -> bytes:
    return bytes(value ^ CDAT_XOR_KEY[i % CDAT_XOR_KEY_LENGTH] for i, value in enumerate(data))


def decode_cdat_text(data: bytes) -> str:
    """Decode the XOR layer and strict UTF-8, without JSON interpretation."""
    try:
        return _xor(data).decode('utf-8')
    except UnicodeDecodeError as exc:
        raise ValueError('Decoded .cdat payload is not valid UTF-8') from exc


def encode_cdat_bytes(text: str) -> bytes:
    """Pure in-memory inverse codec; does not validate, save or flash a tune."""
    return _xor(text.encode('utf-8'))


def _matches(pattern: str, value: object) -> bool:
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def validate_document(document: object) -> dict:
    """Closed schema with unique IDs and uniform cell widths per component."""
    if not isinstance(document, dict) or set(document) != {'deviceConfigVersion', 'maps'}:
        raise ValueError('Expected deviceConfigVersion and maps only')
    if not isinstance(document['deviceConfigVersion'], str) or not document['deviceConfigVersion']:
        raise ValueError('deviceConfigVersion must be a non-empty string')
    maps = document['maps']
    if not isinstance(maps, list) or not maps:
        raise ValueError('maps must be a non-empty array')
    seen = set()
    for component in maps:
        if not isinstance(component, dict) or set(component) != _COMPONENT_KEYS:
            raise ValueError('Invalid component fields')
        if not isinstance(component['componentType'], str) or component['componentType'] not in {'table', 'indexTable', 'mixedData'}:
            raise ValueError('Unknown componentType')
        ident = component['componentId']
        if not _matches(r'[0-9]{5}', ident) or ident in seen:
            raise ValueError('componentId must be five ASCII digits and unique')
        seen.add(ident)
        if not _matches(r'[0-9]+(?:\.[0-9]+)?', component['midPoint']):
            raise ValueError('midPoint must be a decimal string')
        conversion = component['formulaeConversion']
        if not isinstance(conversion, str) or conversion not in _CONVERSIONS:
            raise ValueError('Unknown formulaeConversion')
        cells = component['tableStart']
        if not isinstance(cells, list) or not cells or not all(_matches(r'[0-9]{1,12}', cell) for cell in cells):
            raise ValueError('tableStart must contain decimal cell strings of 1–12 digits')
        if len({len(cell) for cell in cells}) != 1:
            raise ValueError('Cell widths must be uniform within each component')
    return document


def _unique_pairs(pairs: list) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'Duplicate JSON field: {key}')
        result[key] = value
    return result


def parse_cdat(data: bytes) -> dict:
    if len(data) > MAX_FILE_BYTES:
        raise ValueError('Calibration exceeds 8 MiB limit')
    try:
        document = json.loads(decode_cdat_text(data), object_pairs_hook=_unique_pairs)
    except (RecursionError, json.JSONDecodeError) as exc:
        raise ValueError('Decoded .cdat payload is not valid supported JSON') from exc
    return validate_document(document)


def _identity(info: os.stat_result) -> tuple:
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _read_stable(path: Path) -> bytes:
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode):
        raise ValueError('Calibration must be a regular file, not a symlink or device')
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0))
    with os.fdopen(fd, 'rb') as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or _identity(before) != _identity(opened):
            raise ValueError('Calibration changed while opening')
        if opened.st_size > MAX_FILE_BYTES:
            raise ValueError('Calibration exceeds 8 MiB limit')
        data = stream.read(MAX_FILE_BYTES + 1)
        if len(data) > MAX_FILE_BYTES:
            raise ValueError('Calibration exceeds 8 MiB limit')
        if (_identity(opened) != _identity(os.fstat(stream.fileno()))
                or _identity(opened) != _identity(path.lstat()) or len(data) != opened.st_size):
            raise ValueError('Calibration changed while reading')
    return data


def inspect_ecu_tune(path: str, component_id: str | None = None) -> dict:
    """Inspect a bounded local artifact; cells remain exact raw decimal strings."""
    if not isinstance(path, str) or not path or '\x00' in path or not Path(path).is_absolute():
        raise ValueError('path must be an absolute local filesystem path')
    if component_id is not None and not _matches(r'[0-9]{5}', component_id):
        raise ValueError('component_id must be five ASCII digits')
    data = _read_stable(Path(path))
    document = parse_cdat(data)
    components, selected = [], None
    for component in document['maps']:
        cells = component['tableStart']
        common = dict(component_id=component['componentId'], component_type=component['componentType'],
                      mid_point=component['midPoint'], formulae_conversion=component['formulaeConversion'])
        components.append(dict(common, cell_count=len(cells), cell_width=len(cells[0]),
                               cell_min=min(map(int, cells)), cell_max=max(map(int, cells))))
        if component['componentId'] == component_id:
            selected = dict(common, cells=cells)
    if component_id is not None and selected is None:
        raise ValueError(f'component_id {component_id} is not present in this calibration')
    return dict(artifact=dict(path=path, sha256=hashlib.sha256(data).hexdigest(), bytes=len(data)),
                codec=dict(obfuscation='xor-repeating-key', key_length=CDAT_XOR_KEY_LENGTH, payload='utf-8-json'),
                device_config_version=document['deviceConfigVersion'], component_count=len(components),
                components=components, selected_component=selected, limitations=list(LIMITATIONS))
