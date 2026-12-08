"""Static EcmSpy extraction plus bounded interpretation of one reviewed IL method.

Never loads a .NET assembly or executes vendor initialization. Logging is omitted;
only Map.SearchIndex's explicit IL subset is interpreted. Not ECU firmware.
"""
import hashlib
import json
import math
from pathlib import Path
import struct

import dnfile
from dncil.cil.body import CilMethodBody
from dncil.cil.body.reader import CilMethodBodyReaderBytes
from dncil.clr.token import Token, StringToken
from refinery.units.formats.archive.xtinno import xtinno

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
INSTALLER_SHA256 = '3c44f9435bcdbf5e4e69326c0a063fb64328db09fc9a793858154b57769f66b7'
SELECTION = {
    'Eeprom.dll': {'SearchIndex', 'SearchIndexes', 'GetCellValue', 'SetTableValue',
                   'SetValue', 'BurnByte', 'BurnDiffs', 'BurnEeprom', 'BurnUnsupportedEeprom',
                   'ReadDatabase', 'CheckForDatabase', 'FetchEcmType', 'NewEepromFromFile'},
    'SerialLibrary.dll': {'SendBytes', 'SendRequest', 'FetchEcmType'},
}


def extract(root=ROOT):
    data = (root/'EcmSpy_Mono_2.0-Setup.exe').read_bytes()
    if hashlib.sha256(data).hexdigest() != INSTALLER_SHA256:
        raise ValueError('Unreviewed installer')
    methods = []
    payloads = {}
    for entry in xtinno().unpack(bytearray(data)):
        name = entry.path.rsplit('/', 1)[-1]
        if not entry.path.startswith('data/') or name not in SELECTION:
            continue
        if name in payloads:
            raise ValueError('Duplicate assembly')
        content = bytes(entry.get_data())
        payloads[name] = hashlib.sha256(content).hexdigest()
        pe = dnfile.dnPE(data=content)
        try:
            for typ in pe.net.mdtables.TypeDef:
                for index in typ.MethodList:
                    row = index.row
                    if str(row.Name) not in SELECTION[name]:
                        continue
                    body = CilMethodBody(CilMethodBodyReaderBytes(pe.get_data(row.Rva)))
                    instructions = []
                    for ins in body.instructions:
                        arg = ins.operand
                        if isinstance(arg, StringToken):
                            arg = pe.net.user_strings.get(arg.rid).value
                        elif isinstance(arg, Token):
                            target = pe.net.mdtables.tables[arg.table].rows[arg.rid-1]
                            arg = {'token': hex(arg.value), 'name': str(getattr(target, 'Name', ''))}
                        elif hasattr(arg, 'index') and isinstance(arg.index, int):
                            arg = arg.index
                        elif not isinstance(arg, (type(None), str, int, float, list)):
                            raise ValueError('Unsupported operand')
                        instructions.append({'offset': ins.offset, 'op': ins.opcode.name, 'arg': arg})
                    methods.append({'assembly': name, 'owner': str(typ.TypeName),
                                    'name': str(row.Name), 'token': hex(0x6000000+index.row_index),
                                    'rva': hex(row.Rva), 'body_sha256': hashlib.sha256(body.raw_bytes).hexdigest(),
                                    'signature_hex': row.Signature.value.hex(),
                                    'instructions': instructions})
        finally:
            pe.close()
    if set(payloads) != set(SELECTION):
        raise ValueError('Missing assembly')
    for name, expected in SELECTION.items():
        if {r['name'] for r in methods if r['assembly'] == name} != expected:
            raise ValueError('Missing method')
    return {'schema_version': 1, 'installer_sha256': INSTALLER_SHA256,
            'assembly_sha256': payloads, 'methods': methods}


def inventory(root=ROOT):
    """Method inventory: vendor extraction, or the pinned IL evidence when absent.

    The pinned `buell-tuner-functions.json` is the reviewed IL this archive already
    asserts against extraction, so interpreting it is the same subject without the
    proprietary assemblies. It is labelled and never described as extraction.
    """
    from vendor_artifacts import missing, reason
    if not missing(root):
        return {**extract(root), 'payload_mode': 'vendor-installer'}
    evidence = json.loads((HERE/'buell-tuner-functions.json').read_text())
    return {**evidence, 'payload_mode': 'pinned-il-evidence',
            'deferral': {'vendor': 'EcmSpy_Mono_2.0-Setup.exe', 'reason': reason(root)}}


def f32(value):
    return struct.unpack('<f', struct.pack('<f', value))[0]


def at(array, index):
    # Python negative indexing must not change CLR array bounds semantics.
    if not 0 <= index < len(array):
        raise IndexError('CLR array index out of range')
    return array[index]


def search_index(method, value, axis, initial=0, budget=100000):
    """Execute recovered IL with shared byrefs and bounded recursive frames.

    Float conversions/stores use binary32; intervening arithmetic uses Python
    binary64 (permitted CLR internal precision, not a native CLR parity claim).
    Only caller-provided small Int32 axes are accepted; no arbitrary IL API.
    """
    code_digest = hashlib.sha256(json.dumps(method['instructions'], sort_keys=True,
                                            separators=(',', ':')).encode()).hexdigest()
    if (method['owner'] != 'Map' or method['name'] != 'SearchIndex'
            or method['body_sha256'] != '0df75a78af78c81fe8a6e34e9deedefabc87b740715e9ac21f43f43058eb3176'
            or code_digest != '8380c6de29c876c2a727623c97dde5eee1afcc11da514b6a4b9182c626ae77a0'):
        raise ValueError('Only reviewed SearchIndex can be interpreted')
    if type(value) is not int or not -(2**30) <= value < 2**30:
        raise ValueError('Bounded integer required')
    if axis is not None and (not isinstance(axis, (list, tuple)) or len(axis) > 256 or
                             any(type(v) is not int or not -(2**30) <= v < 2**30 for v in axis)):
        raise ValueError('Bounded integer axis required')
    if type(initial) is not int or type(budget) is not int or budget <= 0:
        raise ValueError('Explicit index and positive budget required')
    instructions = method['instructions']
    lookup = {i['offset']: n for n, i in enumerate(instructions)}
    refs = ([initial], [math.nan])
    args = [{'_name': 'offline-probe'}, value, axis, *refs]
    frames = [([], [0, 0, 0], 0)]
    steps = 0
    visited = set()
    while frames:
        stack, locals_, pc = frames[-1]
        steps += 1
        if steps > budget:
            raise RuntimeError('IL instruction budget exceeded')
        ins = instructions[pc]
        visited.add(ins['offset'])
        op, arg = ins['op'], ins['arg']
        frames[-1] = (stack, locals_, pc+1)
        def jump(target):
            frames[-1] = (stack, locals_, lookup[target])
        if op.startswith('ldc.i4.'):
            stack.append(arg if op == 'ldc.i4.s' else int(op.rsplit('.', 1)[1]))
        elif op == 'ldc.r4': stack.append(f32(arg))
        elif op.startswith('ldarg.'):
            stack.append(args[arg if op == 'ldarg.s' else int(op[-1])])
        elif op.startswith('ldloc.'): stack.append(locals_[int(op[-1])])
        elif op.startswith('stloc.'): locals_[int(op[-1])] = stack.pop()
        elif op == 'ldstr': stack.append(arg)
        elif op == 'ldfld': stack.append(stack.pop()[arg['name']])
        elif op == 'ldlen': stack.append(len(stack.pop()))
        elif op == 'ldelem.i4':
            index = stack.pop(); stack.append(at(stack.pop(), index))
        elif op.startswith('ldind.'): stack.append(stack.pop()[0])
        elif op.startswith('stind.'):
            val = stack.pop(); stack.pop()[0] = f32(val) if op == 'stind.r4' else val
        elif op == 'box': pass
        elif op == 'newarr': stack.append([None]*stack.pop())
        elif op == 'dup': stack.append(stack[-1])
        elif op == 'stelem.ref':
            val, index, array = stack.pop(), stack.pop(), stack.pop()
            at(array, index); array[index] = val
        elif op == 'conv.i4': stack.append(int(stack.pop()))
        elif op == 'conv.r4': stack.append(f32(stack.pop()))
        elif op in ('add', 'sub', 'div'):
            right, left = stack.pop(), stack.pop()
            if op == 'div':
                val = (left/right if right else math.nan if not left else
                       math.copysign(math.inf, left * math.copysign(1.0, right)))
            else:
                val = left+right if op == 'add' else left-right
            stack.append(val)
        elif op in ('brtrue', 'brfalse'):
            val = stack.pop()
            # CLR arrays are non-null even when empty.
            truth = val is not None and (True if isinstance(val, (list, tuple, dict)) else bool(val))
            if truth == (op == 'brtrue'): jump(arg)
        elif op in ('beq', 'bgt', 'ble', 'blt', 'bne.un'):
            right, left = stack.pop(), stack.pop()
            if {'beq': left == right, 'bgt': left > right, 'ble': left <= right,
                'blt': left < right, 'bne.un': left != right}[op]: jump(arg)
        elif op == 'br': jump(arg)
        elif op == 'call':
            token = arg['token']
            if token in ('0xa000002', '0xa000003', '0xa000004') and arg['name'] == 'Log':
                count = 2 if token == '0xa000002' else 3
                del stack[-count:]
            elif token == '0x6000096' and arg['name'] == 'SearchIndex':
                called = stack[-5:]; del stack[-5:]
                if any(a is not b for a, b in zip(called, args)):
                    raise ValueError('Unexpected recursive arguments')
                frames.append(([], [0, 0, 0], 0))
            else: raise ValueError('Unmodeled IL call')
        elif op == 'ret':
            if stack: raise ValueError('Unbalanced IL stack')
            frames.pop()
        else: raise ValueError('Unmodeled IL opcode: '+op)
    return {'index': refs[0][0], 'weight': refs[1][0], 'steps': steps,
            'visited_offsets': sorted(visited)}
