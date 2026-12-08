"""Static comparison of pinned ELM protocol metadata; no adapter execution.

Reports a documentation contradiction, not actual ECU transport or permission.
Third-party Python is parsed as AST only, never imported or executed.
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path

OBD_COMMIT = 'a378bdd81d58c67d08050e4244173a9a7dbda73d'
OBD_SHA256 = '3345448e90124a5bcd6b062e48db7fc7f37d5671c87f1585e36d5e0504911d5e'
PROFILE_HASHES = {'11mp': 'd616bd42d31cd12d57034f1d0b9686c99413195fc9e99307df289dd69b9fa9af',
                  'miug4': 'e769a32180b4cb38f5e8a1c5399dab40937045fa8663bdf9f297d7b17cdf9636'}


def read_pinned(path, digest):
    with Path(path).open('rb') as stream:
        data = stream.read(128 * 1024 + 1)
    if len(data) > 128 * 1024 or hashlib.sha256(data).hexdigest() != digest:
        raise ValueError('Input does not match pinned reviewed bytes')
    return data


def protocol_names(data):
    tree = ast.parse(data)
    classes = [node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'ELM327']
    if len(classes) != 1:
        raise ValueError('Expected one ELM327 owner')
    definitions = [node.value for node in classes[0].body if isinstance(node, ast.Assign)
                   and any(isinstance(target, ast.Name) and target.id == '_SUPPORTED_PROTOCOLS'
                           for target in node.targets)]
    if len(definitions) != 1 or not isinstance(definitions[0], ast.Dict):
        raise ValueError('Expected one literal protocol dictionary')
    result = {}
    for key, value in zip(definitions[0].keys, definitions[0].values):
        if not isinstance(key, ast.Constant) or not isinstance(key.value, str) or not isinstance(value, ast.Name):
            raise ValueError('Unsupported protocol declaration')
        if key.value in result:
            raise ValueError('Duplicate protocol ID')
        result[key.value] = value.id
    return result


def review(obd_source, profiles):
    names = protocol_names(read_pinned(obd_source, OBD_SHA256))
    if names.get('3') != 'ISO_9141_2' or names.get('6') != 'ISO_15765_4_11bit_500k':
        raise ValueError('Protocol source interpretation changed')
    rows = []
    for identity, digest in PROFILE_HASHES.items():
        profile = json.loads(read_pinned(profiles / (identity + '.json'), digest))
        command = profile['can']['protocol_selection']
        if command != 'ATSP 6' or 'ISO 9141' not in profile['notes']:
            raise ValueError('Expected contradiction not present')
        rows.append({'profile': identity, 'sha256': digest, 'command': command,
                     'pinned_description': 'ELM protocol 6 described as ISO 9141-2',
                     'reference_protocol_6': names['6'], 'reference_protocol_3': names['3'],
                     'disposition': 'documentation_contradiction',
                     'actual_ecu_transport': 'unverified',
                     'dialect_commands': profile['can']['dialect'],
                     'physical_supported': profile['session']['physical_supported'],
                     'read_supported': profile['memory']['read_supported'],
                     'write_supported': profile['memory']['write_supported']})
    return {'schema_version': 1, 'mode': 'static-protocol-metadata-comparison',
            'reference': {'repository': 'brendan-w/python-OBD', 'commit': OBD_COMMIT,
                          'path': 'obd/elm327.py', 'sha256': OBD_SHA256},
            'profile_commit': '250a7e7ae45c628d358191cd272e2bfa76615edc',
            'profiles': rows, 'ecu_or_adapter_executed': False,
            'application_protocol_established': False, 'programming_authorized': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('obd_source', type=Path)
    parser.add_argument('profiles', type=Path)
    parser.add_argument('--check', type=Path)
    args = parser.parse_args()
    result = review(args.obd_source, args.profiles)
    if args.check:
        if result != json.loads(args.check.read_text()):
            parser.exit(1, 'ELM protocol review differs\n')
        print('ELM protocol metadata review matches')
    else:
        print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
