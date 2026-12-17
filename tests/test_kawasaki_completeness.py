"""Regression checks for the 2026-12-17 Kawasaki completeness pass."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from guzzionboard import (
    canlog,
    in_image_checksum,
    kawasaki_kds3_can,
    kawasaki_ninja7_can,
    tools,
    tune_readiness,
)
from guzzionboard.canlog import CanFrame
from guzzionboard.catalog import ecu_family_document, load_catalog


def _rx(fid: int, data: list[int] | bytes, *, ext: bool = False, direction: str = 'rx') -> CanFrame:
    return CanFrame(timestamp=1.0, id=fid, data=bytes(data), direction=direction, extended=ext)


# -- kawasaki_kds3_can fixes (Concours 14 / 1400GTR forum table) ------------

def test_kds3_can_unlabeled_221_and_steering_lock_223():
    f221 = kawasaki_kds3_can.decode_frame(_rx(0x221, [1, 0, 0, 0, 0, 0, 0, 0]))
    assert f221 is not None
    assert f221['values'] == {'unlabeled_status_raw': 1}
    assert 'steering_unlocked' not in f221['values']

    f223_locked = kawasaki_kds3_can.decode_frame(_rx(0x223, [0, 0, 0, 0, 0, 0, 0, 0]))
    f223_open = kawasaki_kds3_can.decode_frame(_rx(0x223, [1, 0, 0, 0, 0, 0, 0, 0]))
    assert f223_locked is not None and f223_locked['values'] == {'steering_unlocked': False}
    assert f223_open is not None and f223_open['values'] == {'steering_unlocked': True}


def test_kds3_can_kact_mode_distinguishes_low_and_high():
    low = kawasaki_kds3_can.decode_frame(_rx(0x225, [1, 0, 0, 0, 0, 0, 0, 0]))
    high = kawasaki_kds3_can.decode_frame(_rx(0x225, [2, 0, 0, 0, 0, 0, 0, 0]))
    other = kawasaki_kds3_can.decode_frame(_rx(0x225, [0, 0, 0, 0, 0, 0, 0, 0]))
    assert low is not None and low['values'] == {
        'kact_mode_raw': 1, 'kact_low_combined': True, 'kact_high_combined': False,
    }
    assert high is not None and high['values'] == {
        'kact_mode_raw': 2, 'kact_low_combined': False, 'kact_high_combined': True,
    }
    assert other is not None and other['values'] == {
        'kact_mode_raw': 0, 'kact_low_combined': False, 'kact_high_combined': False,
    }


def test_kds3_can_wheel_speed_buttons_brake_ktrc_and_tpms():
    ws = kawasaki_kds3_can.decode_frame(_rx(0x010, [0x01, 0x02, 0, 0, 0, 0, 0, 0]))
    assert ws is not None and ws['values'] == {'wheel_speed_raw': '0102000000000000'}

    btn = kawasaki_kds3_can.decode_frame(_rx(0x050, [0x0E, 0, 0, 0, 0, 0, 0, 0]))
    assert btn is not None and btn['values'] == {'button': 'ktrc', 'button_state_raw': 0x0E}

    brk_off = kawasaki_kds3_can.decode_frame(_rx(0x018, [8, 0, 0, 0, 0, 0, 0, 0]))
    brk_on = kawasaki_kds3_can.decode_frame(_rx(0x018, [0, 0, 0, 0, 0, 0, 0, 0]))
    assert brk_off is not None and brk_off['values'] == {'brake_depressed': False, 'brake_released': True}
    assert brk_on is not None and brk_on['values'] == {'brake_depressed': True, 'brake_released': False}

    err = kawasaki_kds3_can.decode_frame(_rx(0x230, [0xAA, 0, 0, 0, 0, 0, 0, 0]))
    assert err is not None and err['values'] == {'ktrc_error_raw': 'AA00000000000000'}

    # Table 2: data[4]=pressure*0.2, data[5]=counter, data[6]=repeat*0.2, data[7]=0x00
    tpms_front = kawasaki_kds3_can.decode_frame(_rx(0x695, [0, 0, 0, 0, 210, 7, 210, 0x00]))
    assert tpms_front is not None and tpms_front['values'] == {
        'side': 'front',
        'tpms_sensor_psi_candidate': 42.0,
        'counter': 7,
        'tpms_sensor_psi_repeat_candidate': 42.0,
    }
    tpms_rear = kawasaki_kds3_can.decode_frame(_rx(0x696, [0, 0, 0, 0, 180, 3, 180, 0x00]))
    assert tpms_rear is not None and tpms_rear['values']['side'] == 'rear'
    assert tpms_rear['values']['tpms_sensor_psi_candidate'] == 36.0

    # Table 2: 0x695 with data[7]=0xFF is "Unknown Pressure Sensor" (ID bytes 0..3, PSI byte 5)
    tpms_unk = kawasaki_kds3_can.decode_frame(_rx(0x695, [0xDE, 0xAD, 0xBE, 0xEF, 0, 200, 0, 0xFF]))
    assert tpms_unk is not None and tpms_unk['values'] == {
        'side': 'unknown',
        'sensor_id_raw': 'DEADBEEF',
        'tpms_sensor_psi_candidate': 40.0,
    }

    tpms_other = kawasaki_kds3_can.decode_frame(_rx(0x696, [1, 2, 3, 4, 5, 6, 7, 0x55]))
    assert tpms_other is not None and tpms_other['values'] == {
        'side': 'rear', 'tpms_raw': '0102030405060755',
    }


def test_kds3_can_display_tpms_and_filters():
    disp = kawasaki_kds3_can.decode_frame(_rx(0x130, [210, 211, 1, 0]))
    assert disp is not None and disp['values'] == {
        'tpms_front_psi_candidate': 42.0,
        'tpms_rear_psi_candidate': 42.2,
        'tpms_front_warn': True,
        'tpms_rear_warn': False,
    }
    assert kawasaki_kds3_can.decode_frame(_rx(0x100, [0] * 6, ext=True)) is None
    cap = kawasaki_kds3_can.decode_capture([
        _rx(0x100, [0] * 6, direction='tx'),
        _rx(0x100, [0] * 6, ext=True),
        _rx(0x321, [5, 0, 0, 0, 0, 0, 0, 0]),
    ])
    assert cap['ignored_tx_frames'] == 1 and cap['recognized_frames'] == 1
    assert cap['events'][0]['values'] == {'engine_running': False, 'engine_stopped': True}


# -- kawasaki_ninja7_can passive decoder ------------------------------------

def test_ninja7_can_decodes_all_observed_ids_and_registers():
    assert 'kawasaki_ninja7_can' in canlog.OFFLINE_DECODERS
    frames = [
        _rx(0x050, [2]),
        _rx(0x054, [0x9D, 0x01, 0x00, 0x00]),
        _rx(0x121, [0x00, 0x00]),
        _rx(0x222, [0x00, 0x20]),
        _rx(0x271, b'ML5CXGA1'),
        _rx(0x272, b'1RDA0435'),
        _rx(0x273, b'8\x00\x00'),
        _rx(0x280, [0x64, 0x5D, 0x12, 0x00, 0x55, 0x00, 0x00, 0x00]),
        _rx(0x282, [0x00, 100, 0x00, 0x00]),
        _rx(0x284, [0x00, 0xF9, 0x00, 0x00, 60, 65, 70, 0x00]),
        _rx(0x720, [0x0F, 0x00, 0x0F, 0x80, 78, 77, 77, 77]),
        _rx(0x728, [0x0E]),
        _rx(0x282, [0x00], direction='rx'),   # too short
        _rx(0x282, [0x00, 100], direction='tx'),
        _rx(0x282, [0x00, 100], ext=True),
        _rx(0x7FF, [0x00]),
    ]
    cap = kawasaki_ninja7_can.decode_capture(frames)
    assert cap['profile'] == 'kawasaki_ninja7_can'
    assert cap['recognized_frames'] == 12
    assert cap['invalid_length_frames'] == 1
    assert cap['ignored_tx_frames'] == 1
    by_id = {ev['id']: ev['values'] for ev in cap['events']}
    assert by_id['0x50']['ride_mode_candidate'] == 'sport'
    assert by_id['0x54']['powertrain_state_candidate'] == 'hybrid'
    assert by_id['0x54']['drive_mode_candidate'] == 'sport_hybrid'
    assert by_id['0x121'] == {'gear_raw': 0, 'neutral': True, 'in_gear': False}
    assert by_id['0x222'] == {'status_raw': 0x0020, 'key_on_candidate': True}
    assert (
        by_id['0x271']['ecu_id_ascii']
        + by_id['0x272']['ecu_id_ascii']
        + by_id['0x273']['ecu_id_ascii']
    ) == 'ML5CXGA11RDA04358'
    assert by_id['0x280']['powertrain_state_candidate'] == 'ev'
    assert by_id['0x280']['drive_mode_candidate'] == 'eco_hybrid'
    assert by_id['0x280']['gear_state_candidate'] == 'in_gear'
    assert by_id['0x280']['engine_active_candidate'] is False
    assert by_id['0x282'] == {'battery_v_candidate': 12.5}
    assert by_id['0x284'] == {'drift_raw': 0xF9, 'temp_c_candidates': [20, 25, 30]}
    assert by_id['0x720'] == {
        'iat1_c_candidate': 15.0,
        'iat2_c_candidate': 15.5,
        'temp3_c_candidate': 38,
        'temp4_c_candidate': 37,
        'temp5_c_candidate': 37,
        'temp6_c_candidate': 37,
    }
    assert by_id['0x728'] == {'heartbeat_raw': 0x0E}


# -- catalog, readiness, DTCs, gearing, docs --------------------------------

def test_kawasaki_readiness_tracks_all_nine_profiles_and_stays_honest():
    kr = tune_readiness.make_readiness('Kawasaki')
    profile_ids = {p['profile'] for p in kr['profiles']}
    assert profile_ids == {
        'kawasaki_er6n_2006',
        'kawasaki_versys650_2012',
        'kawasaki_kds_research',
        'kawasaki_kds_generic_research',
        'kawasaki_ninja7_hybrid',
        'kawasaki_kds3_can_research',
        'kawasaki_ninja650_2023_2026',
        'kawasaki_z650_2023_2026',
        'kawasaki_zx6r_636_2024_2026',
    }
    assert kr['tunable_now'] is False
    assert in_image_checksum.verdict_for('kawasaki_all').verdict == 'unimplemented'
    assert in_image_checksum.verdict_for('kawasaki_all').images_checked == 0


def test_kawasaki_catalog_displacements_concours14_and_ecu_notes():
    cat = load_catalog()
    kawa = [v for v in cat.vehicles if v.make == 'Kawasaki']
    assert len(kawa) == 56
    assert all(v.displacement for v in kawa), [v.model for v in kawa if not v.displacement]

    _, ecu = cat.resolve('Concours 14 / 1400GTR', 2011, 'Kawasaki')
    assert ecu.id == 'kawasaki_kds3_can_research'
    assert ecu.session['physical_supported'] is False
    assert 'Concours 14' in ecu.years

    v650 = json.loads((ROOT / 'guzzionboard/catalog/ecus/kawasaki_versys650_2012.json').read_text())
    assert 'ISO.h lines 81-82' in v650['notes']
    by_key = {p['key']: p['local_id'] for p in v650['parameters']}
    assert by_key['airtemp'] == 5 and by_key['map'] == 7  # verbatim aster94 preserved

    for fn in ('kawasaki_ninja650_2023_2026', 'kawasaki_z650_2023_2026', 'kawasaki_zx6r_636_2024_2026'):
        ed = json.loads((ROOT / f'guzzionboard/catalog/ecus/{fn}.json').read_text())
        assert 'generic_obd_can_11bit' in ed['notes'], fn

    n7 = json.loads((ROOT / 'guzzionboard/catalog/ecus/kawasaki_ninja7_hybrid.json').read_text())
    assert 'kawasaki_ninja7_can' in n7['notes']

    census = ecu_family_document('Kawasaki')
    assert census is not None
    unresolved = next(f for f in census['families'] if f['id'] == 'unresolved')
    assert 'Concours 14 / 1400GTR' in unresolved['models']


def test_kawasaki_manufacturer_dtcs_and_generation_splits():
    dm = json.loads((ROOT / 'guzzionboard/catalog/dtc_manufacturer.json').read_text())
    codes = dm['codes']
    dfi = {k: v for k, v in codes.items() if k.startswith('KAWASAKI-DFI:')}
    abs_codes = {k: v for k, v in codes.items() if k.startswith('KAWASAKI-ABS:')}
    assert len(dfi) == 35
    assert len(abs_codes) == 19
    assert 'speed sensor' in dfi['KAWASAKI-DFI:24'].lower()
    assert 'P2158' in dfi['KAWASAKI-DFI:24']
    assert 'gear position' in dfi['KAWASAKI-DFI:25'].lower()
    assert 'P0914' in dfi['KAWASAKI-DFI:25']
    assert 'P0170' in dfi['KAWASAKI-DFI:94']
    assert 'oxygen sensor' in dfi['KAWASAKI-DFI:94'].lower()
    assert 'P0443' in dfi['KAWASAKI-DFI:3A']


def test_kawasaki_gearing_presets():
    kawa_presets = {k: v for k, v in tools.GEARING_PRESETS.items() if k.startswith('Kawasaki — ')}
    assert len(kawa_presets) == 8
    assert len(kawa_presets['Kawasaki — KLR650 (2022+)']['gears']) == 5
    g = tools.Gearing(
        primary=71 / 32,
        final_drive=41 / 14,
        gears=kawa_presets['Kawasaki — Ninja 400 / Z400']['gears'],
        tyre='150/60-17',
    )
    spd = g.speed_kmh(10000, 6)
    assert 165.0 < spd < 180.0
    assert g.infer_gear(10000, spd) == 6


def test_kawasaki_docs_consistent_and_indexed():
    fam_doc = (ROOT / 'docs/KAWASAKI_ECU_FAMILIES.md').read_text(encoding='utf-8')
    assert 'Those models sit in `unresolved`' not in fam_doc
    assert 'mitsubishi_mh8xxx' in fam_doc
    assert 'KAWASAKI_COMPLETENESS.md' in fam_doc
    assert (ROOT / 'docs/KAWASAKI_COMPLETENESS.md').is_file()
    assert 'KAWASAKI_COMPLETENESS.md' in (ROOT / 'docs/README.md').read_text(encoding='utf-8')


def test_ninja7_read_dtcs_enriches_catalog_description(tmp_path):
    from types import SimpleNamespace

    from guzzionboard.diagnostics import DiagnosticsService
    from guzzionboard.protocol.kawasaki_ninja7 import KawasakiNinja7Session

    class FakeNinja7(KawasakiNinja7Session):
        def __init__(self):
            pass

        def read_stored_codes(self):
            return [
                {'code': 'P0123', 'status': 'uninterpreted', 'kind': 'uninterpreted',
                 'status_byte': 0x20, 'warning_indicator': None,
                 'description': 'Source-described DTC layout; nonzero records not confirmed'},
                {'code': 'P0999', 'status': 'uninterpreted', 'kind': 'uninterpreted',
                 'status_byte': 0x01, 'warning_indicator': None,
                 'description': 'Source-described DTC layout; nonzero records not confirmed'},
            ]

    cat = load_catalog()
    svc = DiagnosticsService(cat.ecu('kawasaki_ninja7_hybrid'), object(), tmp_path)
    svc.session = FakeNinja7()
    svc.connection = SimpleNamespace(is_open=True)
    res = svc.read_dtcs()
    assert res['format'] == 'kawasaki-ninja7'
    assert 'Throttle' in res['dtcs'][0]['description']
    assert 'candidate layout; nonzero records not confirmed' in res['dtcs'][0]['description']
    assert res['dtcs'][0]['status'] == 'uninterpreted'
    assert res['dtcs'][0]['warning_indicator'] is None
    assert res['dtcs'][1]['description'] == 'Source-described DTC layout; nonzero records not confirmed'
