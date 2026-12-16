"""Documentation-backed authority is neither a bench result nor blanket approval."""
from copy import deepcopy
from dataclasses import replace

import pytest

from guzzionboard.catalog import load_catalog
from guzzionboard.source_tuning import ACKNOWLEDGEMENT, authorization, grant_key


def test_only_reviewed_ecu_and_region_match():
    catalog = load_catalog(overlays=False)
    for profile in catalog.ecus.values():
        report = authorization(profile)
        assert report['eligible'] is (profile.id == '5am')
        assert report['engine_running_allowed'] is False
        assert report['gob_hardware_tested'] is False
        assert report['bench_test_required_for_authorization'] is False
        has_5am_note = any('5AM' in line for line in report['limitations'])
        assert has_5am_note is (profile.id == '5am')
    eeprom_report = authorization(catalog.ecu('5am'), 'eeprom')
    assert not eeprom_report['eligible']
    assert not any('5AM' in line for line in eeprom_report['limitations'])
    assert ACKNOWLEDGEMENT


@pytest.mark.parametrize('part', ['region', 'transfer', 'download', 'security', 'baud'])
def test_catalog_wire_drift_fails_closed(part):
    original = load_catalog(overlays=False).ecu('5am')
    profile = replace(original, memory=deepcopy(original.memory))
    programming = profile.memory['programming']
    if part == 'region':
        profile.memory['regions']['flash']['size'] += 1
    elif part == 'transfer':
        programming['write']['chunk'] = 252
    elif part == 'download':
        programming['write']['request_download'][-1] ^= 1
    elif part == 'security':
        programming['security']['required'] = not programming['security']['required']
    else:
        programming['write']['session']['baud'] = 10400
    assert not authorization(profile)['eligible']
    with pytest.raises(ValueError, match='No matching'):
        grant_key(authorization(profile))


def test_api_accepts_source_basis_and_relocking_revokes_it(tmp_path):
    from guzzionboard.programming import ProgrammingError
    from guzzionboard.server import Api
    from guzzionboard.workstation import Workstation

    api = Api(Workstation(session_dir=tmp_path, record=False))
    api.post_select({'model': 'Griso 1200 8V', 'year': 2012, 'transport': 'simulator'})
    api.post_connect({'mode': 'simulator'})
    try:
        api.get_identify({})
        status, report = api.post_programming_unlock_writer({
            'basis': 'documented-source', 'acknowledgement': ACKNOWLEDGEMENT,
        })
        assert status == 200 and report['source_write_authorization']['enabled']
        assert not report['unverified_hardware_writes_enabled']
        assert not api.ws.gate.allow_programming
        assert api.get_memory({})[1]['capabilities']['source_write_authorization']['enabled']
        api.post_programming_lock_writer({})
        assert not api.get_memory({})[1]['capabilities']['source_write_authorization']['enabled']
        assert api.post_programming_unlock_writer({'basis': 'vendor-says-so'})[0] == 400
        with pytest.raises(ProgrammingError, match='flash only'):
            api.post_programming_unlock_writer({
                'basis': 'documented-source', 'region': ['flash'], 'acknowledgement': ACKNOWLEDGEMENT,
            })
    finally:
        api.post_disconnect({})
