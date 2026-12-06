"""Pin the stored-data write-call contract, anchored on one stack model.

This file exists because the call contract has now been recorded wrong twice in
opposite directions. The first revision said ``0x40c200`` was
``(length, object, key)`` with the key "unresolved". The second said the key was
the loop counter. Both came from reading ``[esp+0xc]`` textually at two sites
that appear in different stack depths, so two *different variables* were
silently treated as one.

The fix is to stop comparing text. Every ``[esp+N]`` here is resolved against a
single depth model anchored at a named point, and the model is validated before
it is used: a loop body must net exactly zero stack change between its top and
its back edge. If a stdcall return size were wrong, that invariant would fail.

Resolved result: ``0x40c200(key, buffer, length)``. Both readers pass, as the
key, the pointer returned by ``0x40c100`` -- the stream object they opened --
which is a distinct variable from the record counter that supplies the frame
index byte. ``0x4116c7`` accepts either a small integer (indexing an array) or
a pointer (validated by a non-null first field), which is why an object pointer
is a legal key.

No code is executed; every value is decoded from the artifact image.
"""
import json
from pathlib import Path
import re
import struct
import zipfile

from capstone import CS_ARCH_X86, CS_MODE_32, Cs

ROOT = Path(__file__).resolve().parents[2]
NAME = 'GuzziCanDiag_V0.02'
OUT = Path(__file__).with_name('storeddata-call-contract-results.json')

WRITE, OPEN, GET, GET_OR_NEW, NEW_NODE = 0x40c200, 0x40c100, 0x4116c7, 0x411632, 0x41159f
BUFFERED, CONTAINER = 0x4212a0, 0x468e3c
G4 = {'top': 0x4826d7, 'back': 0x48274b, 'case': 0x4825aa, 'frame': 0x467e90}
MP = {'top': 0x46d1bc, 'back': 0x46d212, 'case': 0x46cf9c, 'frame': 0x467e90}
ESP_RE = re.compile(r'\[esp(?:\s*\+\s*(0x[0-9a-fA-F]+|\d+))?\]')


def load():
    with zipfile.ZipFile(ROOT/'vendor/guzzidiag/tools'/f'{NAME}.zip') as z:
        name = next(n for n in z.namelist() if n.lower().endswith('.exe'))
        d = z.read(name)
    pe = struct.unpack_from('<I', d, 0x3c)[0]
    nsec = struct.unpack_from('<H', d, pe+6)[0]
    opt = struct.unpack_from('<H', d, pe+20)[0]
    base = struct.unpack_from('<I', d, pe+24+28)[0]
    sh = pe+24+opt
    secs = []
    for i in range(nsec):
        o = sh+i*40
        vs, va, rs, ro = struct.unpack_from('<IIII', d, o+8)
        secs.append((base+va, rs, ro))
    img = bytearray(max(va+rs for va, rs, ro in secs)-base)
    for va, rs, ro in secs:
        img[va-base:va-base+rs] = d[ro:ro+rs]
    return bytes(img), base


IMG, BASE = load()
MD = Cs(CS_ARCH_X86, CS_MODE_32)


def insns(a, b):
    """Half-open [a, b): the end must clear the last instruction's bytes."""
    return list(MD.disasm(IMG[a-BASE:b-BASE], a))


def ret_bytes(a, span=0x1400):
    for i in insns(a, a+span):
        if i.mnemonic == 'ret':
            return int(i.op_str, 0) if i.op_str else 0
    raise AssertionError(f'no ret in {a:#x}')


STDCALL = {WRITE: ret_bytes(WRITE), OPEN: ret_bytes(OPEN), GET: ret_bytes(GET),
           GET_OR_NEW: ret_bytes(GET_OR_NEW), NEW_NODE: ret_bytes(NEW_NODE),
           BUFFERED: ret_bytes(BUFFERED), 0x47d42f: ret_bytes(0x47d42f),
           0x410f40: ret_bytes(0x410f40), 0x410b00: ret_bytes(0x410b00),
           0x40cba9: ret_bytes(0x40cba9), 0x411020: ret_bytes(0x411020),
           0x411110: ret_bytes(0x411110), 0x40bf30: ret_bytes(0x40bf30)}


def walk(a, b):
    """Linear walk emitting (insn, depth, [esp+N] base offsets).

    ``depth`` is the esp displacement relative to esp at ``a``: a push lowers
    it, a stdcall return raises it by the popped argument bytes.
    """
    depth, out = 0, []
    for i in insns(a, b):
        m, o = i.mnemonic, i.op_str
        refs = []
        for mm in ESP_RE.finditer(o):
            n = int(mm.group(1), 0) if mm.group(1) else 0
            refs.append(n + depth)          # offset from esp at `a`
        out.append((i, depth, refs))
        if m == 'push':
            depth -= 4
        elif m == 'pop':
            depth += 4
        elif m == 'call':
            try:
                depth += STDCALL[int(o, 16)]
            except (ValueError, KeyError):
                pass
        elif m in ('sub', 'add') and o.startswith('esp,'):
            v = int(o.split(',')[1], 0)
            depth += v if m == 'add' else -v
    return out, depth


RESULT = {'tool': NAME, 'stdcall': {hex(k): v for k, v in STDCALL.items()},
          'checks': {}, 'corrections': {}, 'unresolved': []}

# --- model validation: a loop body must net zero -------------------------
for name, L in (('miug4', G4), ('mp11', MP)):
    _, net = walk(L['top'], L['back'])
    assert net == 0, (name, 'loop body nets', net)
RESULT['checks']['loop_body_net_zero'] = True

# --- callee: a1/a2/a3 on one model --------------------------------------
assert STDCALL[WRITE] == 0xc                      # three stack arguments
body, _ = walk(WRITE, WRITE+0xc0)
reads = {i.address: refs[0] for i, d, refs in body
         if i.mnemonic == 'mov' and refs and i.op_str.startswith(('esi, ', 'edi, '))}
# [esp+4]=a1 [esp+8]=a2 [esp+0xc]=a3 at entry, i.e. offsets 4/8/0xc here.
assert reads[0x40c202] == 8, reads[0x40c202]     # buffer, null-checked
assert reads[0x40c213] == 12, reads[0x40c213]    # length -> WriteFile nBytes
RESULT['checks']['buffer_is_arg'] = 2
RESULT['checks']['length_is_arg'] = 3

# a1 is the key handed to the container resolver.
key_arg = None
for i, d, refs in body:
    if i.mnemonic == 'call' and i.op_str == hex(GET):
        key_arg = prev_refs[-1]
        break
    if i.mnemonic == 'push' and refs:
        prev_refs = refs
assert key_arg == 4, key_arg                      # a1
RESULT['checks']['key_is_arg'] = 1

# --- resolver semantics: index for small ints, pointer for anything else --
g, _ = walk(GET, GET+0x40)
txt = [(i.mnemonic, i.op_str) for i, d, refs in g]
assert ('cmp', 'esi, dword ptr [edi + 8]') in txt      # array bound
assert any('mov' == m and '[eax + esi*4]' in o for m, o in txt)   # element load
assert any(m == 'and' and o == 'esi, ecx' for m, o in txt)        # keep-or-null
RESULT['checks']['0x4116c7_key_modes'] = [
    'in [0, container+8): element at [container+0x0c][key]',
    'outside that range: the key itself, kept only if [key]!=0']
RESULT['checks']['0x4116c7_ret'] = STDCALL[GET]

# --- both readers: the key is the opened stream, not the counter ---------
for name, L in (('miug4', G4), ('mp11', MP)):
    rows, _ = walk(L['case'], L['back'])
    # the open() return is stored into a local; remember which slot
    stream, counter, count = None, None, None
    prev_call = None
    for i, d, refs in rows:
        if i.mnemonic == 'call':
            prev_call = int(i.op_str, 16) if i.op_str.startswith('0x') else None
        if i.mnemonic == 'mov' and refs and i.op_str.startswith('dword ptr [esp'):
            slot, val = refs[0], i.op_str.split(', ')[1]
            if val in ('1', '0x1'):
                counter = slot
            elif val == 'eax' and prev_call == OPEN and stream is None:
                stream = slot            # first store after open(); later
                                         # stores of eax are other call results
    assert counter is not None and stream is not None, (name, counter, stream)
    assert stream != counter, (name, 'key and counter collapsed to one slot')
    pushed_key = None
    for i, d, refs in rows:
        if i.mnemonic == 'call' and i.op_str == hex(WRITE):
            pushed_key = prev[0]
            break
        if i.mnemonic == 'push' and refs:
            prev = refs
    assert pushed_key == stream, (name, 'key slot', pushed_key, 'stream', stream)
    RESULT['checks'][f'{name}_slots'] = {
        'stream_local': f'esp{stream:+d}', 'counter_local': f'esp{counter:+d}',
        'key_pushed_is_stream': True}

RESULT['corrections']['signature'] = {
    'was_twice': ['(length, object, key) with the key unresolved',
                  'then: the key is the loop counter'],
    'now': '(key, buffer, length) -> bytes written, key = the opened stream',
    'why': 'the two [esp+0xc] references sit at different stack depths; '
           'anchored, one is the record counter and the other is the stream '
           'pointer, so conflating them produced both errors'}
RESULT['conclusion'] = (
    '0x40c200 is (key, buffer, length). Both stored-data readers pass the '
    'pointer returned by 0x40c100 as the key, so it is a stream object, not a '
    'record index. 0x4116c7 accepts an index or a pointer, which is what makes '
    'an object a legal key. "Which key" is answered: the opened stream.')

OUT.write_text(json.dumps(RESULT, indent=2, sort_keys=True)+'\n')
print(json.dumps(RESULT, indent=2, sort_keys=True))
