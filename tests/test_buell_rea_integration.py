"""REA handoff regressions: offline decoding, provenance and existing API ownership."""
import copy

import pytest

from guzzionboard import buell_ddfi, buell_ecmspy, buell_epr
from guzzionboard.server import Api
from guzzionboard.workstation import Workstation

PRIMARY = ('Timing Table Front', 'Timing Table Rear', 'Fuel Map Front', 'Fuel Map Rear')


@pytest.mark.parametrize('ecm', tuple(buell_ddfi.IMAGE_LAYOUTS))
def test_all_source_layouts_decode_primary_maps_without_scalar_overflow(ecm):
    size = sum(n for _, n in buell_ddfi.IMAGE_LAYOUTS[ecm])
    image = bytes(i % 256 for i in range(size))
    decoded = buell_ecmspy.decode_eeprom(ecm, image)
    params = {p['name']: p for p in decoded['params']}
    source = {r['name']: r for r in buell_ecmspy._dataset(ecm)['eeoffsets']}
    for name in PRIMARY:
        p, row = params[name], source[name]
        width, cols, rows, skip = (int(row[n]) for n in ('elemsize', 'cols', 'rows', 'skip'))
        assert 'unavailable' not in p
        assert p['computed_cells'] == rows * cols == len(p['values'])
        assert p['declared_elements'] == int(row['elements'])
        assert p['element_count_agrees'] == (int(row['elements']) == rows * cols)
        assert p['row_stride_bytes'] == (cols + skip) * width
        start = int(row['offset']) + (cols + skip) * width
        expected = int.from_bytes(image[start:start+width], 'little') * float(row['scale'])
        assert p['values'][cols] == expected
        assert 'value' not in p and 'raw' not in p


@pytest.mark.parametrize('mutation', [dict(rows='0'), dict(cols='0'), dict(elemsize='0'),
                                     dict(skip='-1'), dict(size='179')])
def test_invalid_map_storage_remains_unavailable(monkeypatch, mutation):
    catalog = copy.deepcopy(buell_ecmspy.load_catalog())
    row = next(r for r in catalog['datasets']['BUE3D']['eeoffsets'] if r['name'] == PRIMARY[0])
    row.update(mutation)
    monkeypatch.setattr(buell_ecmspy, '_DATA', catalog)
    params = {p['name']: p for p in buell_ecmspy.decode_eeprom('BUE3D', bytes(3924))['params']}
    assert params[PRIMARY[0]]['unavailable'] == 'map_storage_declaration_conflict'
    assert 'values' not in params[PRIMARY[0]]
    assert 'raw_hex' in params[PRIMARY[0]]


def text_dump(ecm='BUEIB'):
    lines = [ecm+'310 00-00-00']
    for page, size in buell_ddfi.IMAGE_LAYOUTS[ecm]:
        if page:
            lines += ['Reihe: '+str(page), '00 '*size]
    return '\n'.join(lines)


def test_explicit_selector_conflict_rejected_by_import_api_without_saving(tmp_path, monkeypatch):
    monkeypatch.setenv('GUZZIONBOARD_HOME', str(tmp_path/'data'))
    path = tmp_path/'source.txt'
    path.write_text(text_dump())
    api = Api(Workstation(record=False))
    status, result = api.post_tools_buell_ddfi({'action': 'import', 'path': str(path), 'ecm_id': 'BUEIA'})
    assert status == 400
    assert 'disagrees' in str(result)
    assert not (tmp_path/'data'/'buell-imports').exists()


def test_explicit_binary_provenance_not_misreported_as_length_inference():
    read = buell_epr.parse_binary(bytes(1210), ecm_id='BUEIB')
    report = buell_epr.describe(read)
    assert any('explicit caller selection' in warning for warning in report['warnings'])
    assert not any('byte count alone' in warning for warning in report['warnings'])


def test_existing_import_api_decodes_bue3d_without_overflow(tmp_path, monkeypatch):
    monkeypatch.setenv('GUZZIONBOARD_HOME', str(tmp_path/'data'))
    size = sum(n for _, n in buell_ddfi.IMAGE_LAYOUTS['BUE3D'])
    path = tmp_path/'BUE3D.xpr'
    path.write_bytes(bytes(i % 256 for i in range(size)))
    status, result = Api(Workstation(record=False)).post_tools_buell_ddfi({'action': 'import', 'path': str(path), 'ecm_id': 'BUE3D'})
    assert status == 200
    rows = {p['name']: p for p in result['eeprom']['params']}
    assert rows['Fuel Map Front']['computed_cells'] == 320
    assert rows['Fuel Map Front']['declared_elements'] == 1
    assert not rows['Fuel Map Front']['element_count_agrees']


def test_zero_decimal_precision_stays_distinct_from_omission_in_python_and_browser(tmp_path):
    import json
    import shutil
    import subprocess
    from pathlib import Path

    from guzzionboard.maps import XdfFile

    # No dependency on public ECU bytes: one constant, one linked axis and
    # its table use synthetic 0.25 engineering values with explicit precision 0.
    assert shutil.which('node'), 'Node is required for the integration parity check'
    text = '''<XDFFORMAT version="1.60"><XDFHEADER>
    <DEFAULTS datasizeinbits="8" signed="0" lsbfirst="1" float="0"/>
    <BASEOFFSET offset="0" subtract="0"/>
    <REGION type="0xFFFFFFFF" startaddress="0" size="8"/>
    </XDFHEADER>
    <XDFCONSTANT uniqueid="0x1"><title>C</title>
    <EMBEDDEDDATA mmedaddress="0" mmedelementsizebits="8"/>
    <decimalpl>0</decimalpl><MATH equation="X*0.25"/></XDFCONSTANT>
    <XDFTABLE uniqueid="0x2"><title>T</title>
    <XDFAXIS id="x"><indexcount>1</indexcount><embedinfo type="3" linkobjid="0x3"/></XDFAXIS>
    <XDFAXIS id="y"><indexcount>1</indexcount><LABEL index="0" value="r"/></XDFAXIS>
    <XDFAXIS id="z"><EMBEDDEDDATA mmedaddress="1" mmedelementsizebits="8" mmedrowcount="1" mmedcolcount="1"/>
    <decimalpl>0</decimalpl><MATH equation="X*0.25"/></XDFAXIS></XDFTABLE>
    <XDFTABLE uniqueid="0x3"><title>A</title>
    <XDFAXIS id="x"><indexcount>1</indexcount><LABEL index="0" value="c"/></XDFAXIS>
    <XDFAXIS id="y"><indexcount>1</indexcount><LABEL index="0" value="r"/></XDFAXIS>
    <XDFAXIS id="z"><EMBEDDEDDATA mmedaddress="2" mmedelementsizebits="8" mmedrowcount="1" mmedcolcount="1"/>
    <decimalpl>0</decimalpl><MATH equation="X*0.25"/></XDFAXIS></XDFTABLE></XDFFORMAT>'''
    root = Path(__file__).resolve().parents[1]
    for name, definition, expected in [('zero', text, 0), ('omitted', text.replace('<decimalpl>0</decimalpl>', ''), .25)]:
        path = tmp_path/(name+'.xdf')
        path.write_text(definition)
        image = tmp_path/(name+'.bin')
        image.write_bytes(bytes([1]*8))
        rendered = XdfFile.from_file(path).render(image.read_bytes())
        assert rendered['constants'][0]['value'] == expected
        assert rendered['tables'][0]['values'] == [[expected]]
        output = tmp_path/(name+'.json')
        subprocess.run(['node', str(root/'tests/demo_xdf_parity.mjs'), str(path), str(image), str(output)], check=True)
        assert json.loads(output.read_text()) == json.loads(json.dumps(rendered))
