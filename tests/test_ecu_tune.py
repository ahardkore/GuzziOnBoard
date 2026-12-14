"""Synthetic .cdat contract tests; no vendor corpus or ECU validation."""
import copy
import hashlib
import json

import pytest

from guzzionboard import ecu_tune as tune
from guzzionboard.__main__ import main
from guzzionboard.server import Api


@pytest.fixture
def document():
    return {'deviceConfigVersion': 'CFPT4000003', 'maps': [{
        'componentType': 'table', 'componentId': '10001', 'midPoint': '1000.0',
        'formulaeConversion': 'X/10,XXXX.X', 'tableStart': ['01000', '01010']}]}


@pytest.fixture
def artifact(tmp_path, document):
    path = tmp_path / 'synthetic.cdat'
    path.write_bytes(tune.encode_cdat_bytes(json.dumps(document)))
    return path


def test_codec_known_vector_and_roundtrip():
    assert tune.encode_cdat_bytes('a' * 13) == bytes(v ^ 97 for v in b'yA7e@3r{.K1p9')
    for text in ['', '\ufeff accented é 日本語\r\n', '{"x": 1}']:
        assert tune.decode_cdat_text(tune.encode_cdat_bytes(text)) == text
    with pytest.raises(ValueError, match='UTF-8'):
        tune.decode_cdat_text(bytes([255 ^ tune.CDAT_XOR_KEY[0]]))


def test_inspect(artifact):
    before = artifact.read_bytes()
    result = tune.inspect_ecu_tune(str(artifact))
    assert result['artifact']['sha256'] == hashlib.sha256(before).hexdigest()
    assert result['artifact']['bytes'] == len(before)
    assert result['selected_component'] is None
    assert result['components'][0]['cell_min'] == 1000
    assert result['components'][0]['cell_max'] == 1010
    assert result['components'][0]['cell_width'] == 5
    assert tune.inspect_ecu_tune(str(artifact), '10001')['selected_component']['cells'] == ['01000', '01010']
    assert artifact.read_bytes() == before
    with pytest.raises(ValueError, match='not present'):
        tune.inspect_ecu_tune(str(artifact), '99999')


@pytest.mark.parametrize('key,value', [
    ('componentId', '١٠٠٠١'), ('componentId', '1001'), ('componentType', []),
    ('formulaeConversion', 'X/2'), ('midPoint', '-1'), ('midPoint', 1),
    ('tableStart', []), ('tableStart', ['1', '02']), ('tableStart', ['１２３']),
    ('tableStart', ['1' * 13]), ('tableStart', [True]),
])
def test_invalid_components(document, key, value):
    document['maps'][0][key] = value
    with pytest.raises(ValueError):
        tune.parse_cdat(tune.encode_cdat_bytes(json.dumps(document)))


def test_closed_schema_and_duplicates(document):
    invalid = [None, {}, dict(document, extra=1), dict(document, maps=[]),
               dict(document, deviceConfigVersion='')]
    duplicate = copy.deepcopy(document)
    duplicate['maps'].append(copy.deepcopy(duplicate['maps'][0]))
    invalid.append(duplicate)
    for item in invalid:
        with pytest.raises(ValueError):
            tune.validate_document(item)
    for text in ['not json', '{"maps":[],"maps":[]}', '[' * 2000]:
        with pytest.raises(ValueError):
            tune.parse_cdat(tune.encode_cdat_bytes(text))


def test_file_guards(artifact, tmp_path, monkeypatch):
    link = tmp_path / 'link.cdat'
    link.symlink_to(artifact)
    for path in [str(link), str(tmp_path), 'relative.cdat', '', None, 'bad\x00path']:
        with pytest.raises(ValueError):
            tune.inspect_ecu_tune(path)
    with pytest.raises(OSError):
        tune.inspect_ecu_tune(str(tmp_path / 'missing'))
    monkeypatch.setattr(tune, 'MAX_FILE_BYTES', 4)
    with pytest.raises(ValueError, match='limit'):
        tune.inspect_ecu_tune(str(artifact))
    with pytest.raises(ValueError, match='limit'):
        tune.parse_cdat(b'12345')


def test_replacement_detected(artifact, monkeypatch):
    original = tune.os.open

    def replacing(path, flags):
        artifact.unlink()
        artifact.write_bytes(b'replacement')
        return original(path, flags)

    monkeypatch.setattr(tune.os, 'open', replacing)
    with pytest.raises(ValueError, match='changed'):
        tune.inspect_ecu_tune(str(artifact))


def test_cli_and_api(artifact, capsys):
    assert main(['inspect-ecu-tune', str(artifact), '--component-id', '10001', '--json']) == 0
    assert json.loads(capsys.readouterr().out)['selected_component']['component_id'] == '10001'
    assert main(['inspect-ecu-tune', 'relative']) == 2
    assert 'failed' in capsys.readouterr().err
    assert Api.post_tools_ecu_tune(None, {'path': str(artifact)})[0] == 200
    assert Api.post_tools_ecu_tune(None, {'path': str(artifact), 'write': True})[0] == 400
    assert Api.post_tools_ecu_tune(None, {})[0] == 400
