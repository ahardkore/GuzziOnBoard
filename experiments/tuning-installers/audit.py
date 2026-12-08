"""Static evidence inventory for the five checked-in tuning installers.

Never loads target assemblies, executes installers, or writes extracted payloads.
Use only on these trusted local research inputs; this is not a hardened archive service.
"""
import argparse
import hashlib
import json
from pathlib import Path

import dnfile
import pefile
from dncil.cil.body import CilMethodBody
from dncil.cil.body.reader import CilMethodBodyReaderBytes
from dncil.clr.token import StringToken, Token
from refinery.units.formats.archive.xtinno import xtinno

from native_axis import inspect_axis

INPUTS = (
    'EcmSpy_Mono_2.0-Setup.exe',
    'SetupRexxer-EVO-User.exe',
    'SetupTunerProFree_v6_0_540.exe',
    'SetupTunerProRT_v6_0_540.exe',
    'setup.exe',
)
# Qualified owners and multiplicities preserve overloads without accepting unrelated names.
METHODS = {
    'SerialLibrary.dll': {('SerialLink', 'SendRequest'): 1,
                          ('SerialLink', 'FetchBytes'): 2,
                          ('SerialLink', 'set_BytesExpected'): 1,
                          ('SerialLink', 'FetchEcmType'): 1, ('SerialLink', 'SendBytes'): 2},
    'Eeprom.dll': {('Map', 'Populate3DByteMap'): 2, ('Ecm', 'FetchEeprom'): 1, ('Ecm', 'CalcPageOffset'): 1,
                   ('Ecm', 'ReadDatabase'): 2, ('Ecm', 'BackupFetchedEeprom'): 1,
                   ('Ecm', 'FetchEcmType'): 1, ('Ecm', 'FetchUnsupportedEeprom'): 1,
                   ('Ecm', 'BurnDiffs'): 1, ('Ecm', 'BurnByte'): 2, ('Ecm', 'FetchByte'): 1,
                   ('Ecm', 'WriteFile'): 1, ('Ecm', 'ReadFile'): 1,
                   ('EepromFile', 'ReadBinary'): 1, ('EepromFile', 'ReadText'): 1,
                   ('EepromFile', '.ctor'): 2,
                   ('EepromFile', 'Open'): 2, ('EepromFile', 'Write'): 1,
                   ('EepromFile', 'WriteBinary'): 1, ('EepromFile', 'Close'): 1},
    'ecmspy_mono.exe': {('EepromEditor', 'FetchUnsupportedEeprom'): 1},
    'PWGChecksum.dll': {('CKS', 'CalcolaChecksum'): 1, ('CKS', 'SetDLLPath'): 1},
    'PWGResources.dll': {('PWGDBDiff', 'ChecksumCorrection'): 1,
                         ('StaticGlobals', 'DownloadDLLs'): 1},
    'setup.exe': {('UpdaterForm', 'InstallApplication'): 1,
                  ('UpdaterForm', 'FadeinTimer_Tick'): 1,
                  ('UpdaterForm', 'iphm_GetManifestCompleted'): 1},
}
REQUIRED_PAYLOADS = {
    INPUTS[0]: {'SerialLibrary.dll', 'Eeprom.dll', 'ecmspy_mono.exe'},
    INPUTS[1]: {'PWGChecksum.dll', 'PWGResources.dll'},
    INPUTS[2]: {'XDFEditor.dll', 'TPChecksumPlugin.dll'},
    INPUTS[3]: {'XDFEditor.dll', 'TPChecksumPlugin.dll'},
}


def require_coverage(expected, observed, context):
    """A missing or ambiguous evidence owner must never look like an empty success."""
    for key, count in expected.items():
        if observed.get(key, 0) != count:
            raise ValueError(f'{context}: expected {count} occurrence(s) of {key!r}, '
                             f'found {observed.get(key, 0)}')



def digest(data):
    return hashlib.sha256(data).hexdigest()


def operand(pe, value):
    if isinstance(value, StringToken):
        return pe.net.user_strings.get(value.rid).value
    if isinstance(value, Token):
        row = pe.net.mdtables.tables[value.table].rows[value.rid - 1]
        return {'token': f'0x{value.value:08x}',
                'name': str(getattr(row, 'Name', getattr(row, 'TypeName', '')))}
    if value is None or isinstance(value, (int, float, str, list)):
        return value
    return str(value)


def managed(data, name, disassemble=False):
    pe = dnfile.dnPE(data=data)
    if not pe.net:
        raise ValueError(f'{name}: expected a managed assembly')
    imports = []
    if pe.net.mdtables.ImplMap:
        for row in pe.net.mdtables.ImplMap:
            imports.append({'method': str(row.MemberForwarded.row.Name),
                            'module': str(row.ImportScope.row.Name),
                            'entrypoint': str(row.ImportName),
                            'rva': row.MemberForwarded.row.Rva,
                            'signature_hex': row.MemberForwarded.row.Signature.value.hex(),
                            'stdcall': row.MappingFlags.pmCallConvStdcall})
    methods = []
    found = {}
    for typ in pe.net.mdtables.TypeDef:
        for index in typ.MethodList:
            row = index.row
            key = (str(typ.TypeName), str(row.Name))
            if key not in METHODS[name]:
                continue
            if not row.Rva:
                raise ValueError(f'{name}: selected method {key!r} has no body')
            found[key] = found.get(key, 0) + 1
            body = CilMethodBody(CilMethodBodyReaderBytes(pe.get_data(row.Rva)))
            instructions = [
                {'offset': f'0x{i.offset:04x}', 'op': i.opcode.name,
                 'operand': operand(pe, i.operand)}
                for i in body.instructions
                if disassemble or name in ('PWGChecksum.dll', 'PWGResources.dll', 'ecmspy_mono.exe')
                or (name == 'SerialLibrary.dll' and key in {('SerialLink', 'FetchEcmType'), ('SerialLink', 'SendBytes')})
                or (name == 'Eeprom.dll' and key not in {('Ecm', 'FetchEeprom'), ('Ecm', 'CalcPageOffset')})
                or i.opcode.name in ('call', 'callvirt', 'ldstr', 'switch')
            ]
            methods.append({'type': str(typ.TypeName), 'method': str(row.Name),
                            'token': f'0x{0x06000000 + index.row_index:08x}',
                            'rva': f'0x{row.Rva:x}',
                            'body_sha256': digest(body.raw_bytes),
                            'signature_hex': row.Signature.value.hex(),
                            'parameters': [{'sequence': p.row.Sequence, 'name': str(p.row.Name)}
                                           for p in row.ParamList],
                            'header_size': body.header_size,
                            'code_size': body.code_size,
                            'exception_handlers': [
                                {'kind': h.exception_type,
                                 'try_start': h.try_start, 'try_end': h.try_end,
                                 'handler_start': h.handler_start, 'handler_end': h.handler_end,
                                 'filter_start': h.filter_start,
                                 'catch_type': operand(pe, h.catch_type)}
                                for h in body.exception_handlers
                            ],
                            'instructions': instructions})
    require_coverage(METHODS[name], found, name)
    static_data = []
    if name == 'SerialLibrary.dll':
        initializers = [r for r in pe.net.mdtables.FieldRva if r.Field.row_index == 0x24]
        if len(initializers) != 1 or str(initializers[0].Field.row.Name) != '$field-0':
            raise ValueError('Missing or ambiguous identity request initializer')
        initializer = initializers[0]
        raw = pe.get_data(initializer.Rva, 9)  # Nine-byte allocation in selected IL.
        if len(raw) != 9:
            raise ValueError('Truncated identity request initializer')
        static_data.append({'purpose': 'FetchEcmType request template before address/checksum replacement',
                            'field_token': '0x04000024', 'rva': hex(initializer.Rva),
                            'size': len(raw), 'hex': raw.hex(), 'sha256': digest(raw)})
    pe.close()
    result = {'pinvoke': imports, 'methods': methods}
    if static_data:
        result['static_data'] = static_data
    return result


def audit(root, disassemble=False):
    result = {'schema_version': 3, 'mode': 'static-only', 'installers': []}
    for name in INPUTS:
        data = (root / name).read_bytes()
        item = {'path': name, 'size': len(data), 'sha256': digest(data)}
        if name == 'setup.exe':
            item['managed'] = managed(data, name, disassemble)
        else:
            files = []
            paths = set()
            owners = {}
            for entry in xtinno().unpack(bytearray(data)):
                # Synthetic installer metadata is not an installed payload.
                if not entry.path.startswith('data/'):
                    continue
                if entry.path in paths:
                    raise ValueError(f'duplicate archive path: {entry.path}')
                paths.add(entry.path)
                content = bytes(entry.get_data())  # validates the archive checksum
                record = {'path': entry.path, 'size': len(content), 'sha256': digest(content)}
                basename = entry.path.rsplit('/', 1)[-1]
                owners[basename] = owners.get(basename, 0) + 1
                if basename in {'XDFEditor.dll', 'TPChecksumPlugin.dll'}:
                    pe = pefile.PE(data=content)
                    record['sections'] = [
                        {'name': s.Name.rstrip(b'\0').decode('ascii'),
                         'rva': s.VirtualAddress, 'sha256': digest(s.get_data())}
                        for s in pe.sections
                    ]
                    pe.close()
                if basename == 'XDFEditor.dll':
                    record['axis_evidence'] = inspect_axis(content)
                if basename in METHODS:
                    record['managed'] = managed(content, basename, disassemble)
                files.append(record)
            require_coverage({n: 1 for n in REQUIRED_PAYLOADS[name]}, owners, name)
            item['payloads'] = sorted(files, key=lambda f: f['path'])
        result['installers'].append(item)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--disassemble', action='store_true', help='include all selected IL instructions')
    parser.add_argument('--check', type=Path, help='compare against a saved inventory (no writes)')
    args = parser.parse_args()
    actual = audit(args.root, args.disassemble)
    if args.check:
        if actual != json.loads(args.check.read_text()):
            parser.exit(1, 'Installer evidence differs from saved inventory\n')
        print('Installer evidence matches saved inventory')
    else:
        print(json.dumps(actual, indent=2, ensure_ascii=True))


if __name__ == '__main__':
    main()
