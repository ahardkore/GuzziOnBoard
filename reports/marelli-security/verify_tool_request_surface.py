"""Cross-tool request surface for the three big diagnostic tools.

Why this exists
---------------
The per-family reports answer "what does family X send". The coverage table also
needs the converse, and it has to survive the two mistakes already made in this
repository (both recorded in MIUG4-11MP-storeddata.md):

  * a one-byte service byte does not classify a request. GuzziCanDiag sends
    ``22 10 34``, ``22 10 35`` and ``22 10 36``; those read exactly like KWP
    ``34``/``35``/``36`` memory services and are not. The whole ``22 10 0x30..0xa1``
    range is a parameter sweep and the third byte is a table index -- 0x34, 0x35
    and 0x36 are simply numbers in that sweep.
  * grep for a window constant is not attribution. ``0xc00000`` in
    GuzziDiag at 0x448e5e is an x87 control-word bit
    (``and ebx, 0xefffffff`` / ``mov [esp+0x10], 0x80``), not a memory address;
    ``0x20000``/``0x40000``/``0xc00000`` appear in every tool in the set,
    including the 7SM and MIUG3 EEPROM tools that never read memory.

What this asserts
-----------------
For GuzziCanDiag, GuzziDiag and IAWDiag -- the three tools that carry the full
per-family menu and therefore the interesting request surface -- locate every
submit primitive (the function that, having loaded the frame buffer into ebp,
writes a length at frame+0 and the -1 sentinel at frame+4), then walk every block
that calls one of them. Assert:

  * the submit primitives are found (2 / 11 / 14), and
  * **no block that submits ever stores more than one byte into the frame**
    across 245 / 354 / 712 such blocks.

That second point is the portable form of "an address cannot go on the wire
here". A KWP read (23) or upload (34) needs a 4-byte address inside the frame;
that requires either a wide store into the frame or a body-builder helper, and
these three tools have neither. It is stronger than "byte 0x23 does not appear",
because it does not depend on catching every encoding of a service byte.

Scope boundary, stated rather than implied: this says nothing about the family
tools (IAWMIUG3Reader, IAWMIUReader, IAW7SMReader, ...). They place addresses in
frames by a mechanism these three tools lack: IAWMIUG3Reader's block builder
0x402310 takes the address as ONE 32-bit argument and shifts it into four frame
bytes (``sar ebx, 0x10`` -> +0xe, ``sar ebx, 8`` -> +0xf, ``and ebx, 0xff`` ->
+0x10), with +0xd the selector and +0x11 the count, called as ``push 5; call``
for a 6-byte frame. The caller sets the window (``mov [esp+8], 0xc00000`` at
0x4026e9, ``mov eax, 0x23`` at 0x4026ff) and steps it to 0xc80000 in 240-byte
chunks. verify_miug3_read_loop.py emulates exactly that loop, so the window is
executed rather than inferred.

An earlier draft of this file called 0x40458e a "body builder" that expands a
parameter with length prefixes. That is wrong: 0x40458e is a RECEIVE-side
parser (64-bit checksum loop, then a switch on field index 0..5 comparing bytes
against 0x10/0x7f/0x40/0xff to decide field widths), called with
[frame+0x14c], the RX buffer. The address mechanism is the shift-split above.

Static only. No byte is sent, no file is written.
"""
import hashlib
import json
from pathlib import Path
import sys
import zipfile

import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, CS_OP_IMM, Cs

root = Path(sys.argv[1])
BIG = {'GuzziCanDiag_V0.02': 0x467e90,
       'GuzziDiag_V0.61': 0x474384,
       'IAWDiag_V0.52': 0x49558c}
md = Cs(CS_ARCH_X86, CS_MODE_32)
md.detail = True


def load(name):
    with zipfile.ZipFile(root/'vendor/guzzidiag/tools'/f'{name}.zip') as z:
        return z.read(name+'.exe')


def analyse(name, frame):
    data = load(name)
    digest = hashlib.sha256(data).hexdigest()
    pe = pefile.PE(data=data, fast_load=True)
    mapped = pe.get_memory_mapped_image()
    base = pe.OPTIONAL_HEADER.ImageBase
    ins = []
    for s in pe.sections:
        if s.Name.decode().strip('\x00') not in ('.text', '.code'):
            continue
        lo = base + s.VirtualAddress
        ins += list(md.disasm(mapped[lo-base:lo-base+s.Misc_VirtualSize], lo))

    # a submit primitive writes the frame header: length at +0, -1 at +4
    submit = set()
    for n, i in enumerate(ins):
        if i.mnemonic == 'lea' and i.op_str == 'ebp, [0x%x]' % frame:
            win = ins[n+1:n+7]
            has_len = any(x.mnemonic == 'mov'
                          and x.op_str.startswith('dword ptr [ebp]') for x in win[:3])
            has_sentinel = any(x.mnemonic == 'mov'
                               and x.op_str == 'dword ptr [ebp + 4], 0xffffffff'
                               for x in win[:5])
            if has_len and has_sentinel:
                start = i.address
                for j in range(n - 1, max(0, n - 80), -1):
                    if ins[j].mnemonic == 'ret':
                        break
                    if ins[j].mnemonic == 'push' and ins[j].op_str == 'ebp':
                        start = ins[j].address
                        break
                submit.add(start)
    assert len(submit) >= 2, (name, len(submit))

    blocks, cur = [], []
    for i in ins:
        cur.append(i)
        if i.mnemonic.startswith('j') or i.mnemonic in ('ret', 'call'):
            blocks.append(cur)
            cur = []
    if cur:
        blocks.append(cur)

    names = {hex(s) for s in submit}
    builders = 0
    wide = []
    prefixes = {}
    for b in blocks:
        if not any(x.mnemonic == 'call' and x.op_str in names for x in b):
            continue
        idx = [k for k, x in enumerate(b)
               if x.mnemonic == 'lea' and x.op_str == 'ebp, [0x%x]' % frame]
        if not idx:
            continue
        builders += 1
        pref = []
        for x in b[idx[-1]:]:
            if x.mnemonic == 'mov' and x.op_str.startswith('ebp, dword ptr'):
                break
            # a call to anything other than the submit primitive ends the
            # frame-building prologue; warm-up calls (GetTickCount etc.) do not
            if x.mnemonic == 'call' and x.op_str in names:
                break
            if x.mnemonic == 'mov' and len(x.operands) == 2 \
                    and x.operands[0].type == 3 and x.operands[0].mem.base == 20 \
                    and x.operands[0].mem.disp >= 0xc:
                d = x.operands[0]
                if d.size > 1:
                    wide.append((hex(x.address), x.op_str))
                elif 0xc <= d.mem.disp <= 0x10:
                    # keep the *offset* as well as the value: a prefix is only
                    # meaningful if the bytes are laid down in frame order
                    pref.append((d.mem.disp,
                                 x.operands[1].imm
                                 if x.operands[1].type == CS_OP_IMM else None))
        if pref:
            k = ' '.join('%02x=%s' % (o, '??' if v is None else '%02x' % v)
                         for o, v in pref)
            prefixes[k] = prefixes.get(k, 0) + 1
    return {'sha256': digest, 'frame': hex(frame), 'submit_primitives': len(submit),
            'builders': builders, 'wide_stores': len(wide), 'prefixes': prefixes}


RESULT = {name: analyse(name, frame) for name, frame in BIG.items()}

# (1) the submit primitives are where the family reports say the frame is
assert RESULT['GuzziCanDiag_V0.02']['submit_primitives'] == 2
assert RESULT['GuzziDiag_V0.61']['submit_primitives'] == 11
assert RESULT['IAWDiag_V0.52']['submit_primitives'] == 14

# (2) the load-bearing claim: not one wide store into a submitted frame
for name in BIG:
    assert RESULT[name]['wide_stores'] == 0, (name, RESULT[name]['wide_stores'])
assert RESULT['GuzziCanDiag_V0.02']['builders'] == 245
assert RESULT['GuzziDiag_V0.61']['builders'] == 354
assert RESULT['IAWDiag_V0.52']['builders'] == 712

# (3) the 22 10 sweep in GuzziCanDiag: 0x34/0x35/0x36 are sweep values, not
#     subfunctions. The sweep must be contiguous-ish and wide enough that
#     reading 0x34 as "upload" is obviously wrong.
# prefix keys are `offset=value`, e.g. `0c=22 0d=10 0e=37`
sweep = sorted(int(tok.split('=')[1], 16)
               for p in RESULT['GuzziCanDiag_V0.02']['prefixes']
               if p.count('=') == 3 and p.startswith('0c=22 0d=10 0e=')
               for tok in p.split()[2:])
assert len(sweep) >= 60, len(sweep)
assert sweep[0] <= 0x31 and sweep[-1] >= 0xa0, (hex(sweep[0]), hex(sweep[-1]))
assert 0x34 in sweep and 0x35 in sweep and 0x36 in sweep

print(json.dumps({
    'tools': RESULT,
    'assertions': {
        'submit_primitives': {k: v['submit_primitives'] for k, v in RESULT.items()},
        'builders': {k: v['builders'] for k, v in RESULT.items()},
        'wide_frame_stores': {k: v['wide_stores'] for k, v in RESULT.items()},
        'guzzicandiag_22_10_sweep': {'lo': hex(sweep[0]), 'hi': hex(sweep[-1]),
                                     'count': len(sweep)},
    },
    'scope': {
        'covers': ['GuzziCanDiag_V0.02', 'GuzziDiag_V0.61', 'IAWDiag_V0.52'],
        'excludes': 'family tools (IAW*Reader/Writer/EEPROMTool); they shift a '
                    '32-bit address argument into four frame bytes (0x402310 in '
                    'IAWMIUG3Reader: sar/sar/and -> +0xe/+0xf/+0x10) with the '
                    'selector at +0xd and count at +0x11. The family reports '
                    'own those windows; verify_miug3_read_loop.py emulates the '
                    'MIUG3 one.',
    },
    'not_claimed': [
        'that any window constant found by grep is a memory map',
        'that 0xc00000 in GuzziDiag is a memory address (it is an x87 control-word bit)',
        'that these three tools have no memory capability for any family',
    ],
    'static_only': True,
}, indent=2))
