"""Source-documentation authorization, separate from synthetic/bench validation.

This registry admits only reviewed operations and exact catalog wire contracts.
It does not authorize an ECU by model name or certify recovery/calibration safety.
"""
from __future__ import annotations

import hashlib
import json

from .catalog import EcuProfile

ACKNOWLEDGEMENT = 'I accept the documented source path, stopped-engine operation and recovery risk'
SOURCE_5AM = 'https://github.com/denandz/5am_util/blob/73ba179513bf750004e9e06e6262d94d6c300260/main.c'
# Reviewed wire configuration; change only alongside source-parity tests/review.
FIVE_AM_CONTRACT_SHA256 = '52dc92d8696c9bed804ba87f58fd262a1a9ce2775e1088c9c80e9af9d12fabb2'


def _wire(value):
    if isinstance(value, dict):
        return {key: _wire(item) for key, item in value.items()
                if key not in ('note', 'confidence', 'writable') and not key.endswith('_note')}
    if isinstance(value, list):
        return [_wire(item) for item in value]
    return value


def contract_sha256(profile: EcuProfile, region: str) -> str:
    memory = profile.memory or {}
    contract = _wire({
        'ecu': profile.id, 'transport': profile.transport,
        'kline': profile.kline, 'session': profile.session,
        'read_supported': memory.get('read_supported'),
        'research_read_only': bool(memory.get('research_read_only')),
        'image_size': memory.get('image_size'),
        'region_name': region, 'region': (memory.get('regions') or {}).get(region),
        'programming': memory.get('programming'),
    })
    return hashlib.sha256(json.dumps(contract, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def authorization(profile: EcuProfile, region: str = 'flash') -> dict:
    """Eligibility, not a session unlock; no physical-test flag is consulted."""
    digest = contract_sha256(profile, region)
    eligible = profile.id == '5am' and region == 'flash' and digest == FIVE_AM_CONTRACT_SHA256
    return {
        'basis': 'documented-source' if eligible else 'not-authorized',
        'eligible': eligible, 'ecu': profile.id, 'region': region,
        'contract_sha256': digest, 'engine_running_allowed': False,
        'gob_hardware_tested': False, 'bench_test_required_for_authorization': False,
        'source': SOURCE_5AM if eligible else None,
        'reason': ('Reviewed 5am_util flash-programming sequence; explicit session acceptance required.'
                   if eligible else 'No reviewed source authorization matches this ECU/region/wire contract.'),
        'limitations': [
            'Exact ECU/image compatibility, backup and recovery remain operator responsibilities.',
            *(
                ['Default physical 5AM readback skips four blocks; incomplete readback is not verified success.']
                if eligible
                else []
            ),
            'No engine-running map writes, hardware-tested claim or automatic recovery.',
        ],
    }


def grant_key(report: dict) -> tuple[str, str, str]:
    if report.get('eligible') is not True:
        raise ValueError('No matching documented-source writer is authorized')
    return report['ecu'], report['region'], report['contract_sha256']
