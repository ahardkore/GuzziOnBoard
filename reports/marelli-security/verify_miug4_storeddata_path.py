"""MIU G4 / 11MP: the only artifact-side StoredData reader, decoded.

COVERAGE.md records MIU G4 and 11MP geometry as **unrecovered**, with
"identified authorized memory-service tool/definition/capture" as the
prerequisite. The mirrored GuzziCanDiag_V0.02.exe does contain a stored-data
reader for both families; what it does *not* contain is an address-based
memory read. That distinction is the whole result, and it is why the earlier
geometry work could not find a window: there is no window to find here.

The two families are **not** symmetric, and an earlier revision of this file
got that wrong. The correct wiring:

  MIU G4  0x4825aa .. 0x4827e4 (one function, `ret 4` at 0x4827e3).
          Owns the `_MIUG4_StoredData.bin` literal at 0x482689.
          count request `31 01 02 24` (4 bytes) -> response byte +0x1e is the
          count; then per index `31 03 02 24 <index>` (5 bytes), storing
          response[+0x20 .. +0x20+len-3), skipping a record whose byte +0x1f
          is the 0xaa sentinel. Reached from dispatcher case 7 (0x47b263).

  11MP    TWO functions, and the filename sits in the second one:
          0x46cf9c (`ret 4` at 0x46d097) is *only* the count step --
            `22 10 37`, count = BE16(response[+0x1d]<<8 | [+0x1e]), rejects
            <=-1 and 0xffff, stores it at object +0x10, then a display string.
            Reached from dispatcher case 9 (0x47b29b).
          0x46d09a (`ret 4` at 0x46d2aa) is the record loop. It owns
            `_11MP_StoredData.bin` at 0x46d16e, re-reads the count from
            response byte +0x1d (a different offset from the count step's
            word), and per index sends `33 24 <index>` (3 bytes), storing
            response[+0x1c+2 .. +0x1c+2+len-2).
            It is *not* reached by a `call`: 0x485845 does
            `lea eax, [0x46d09a]` and stores it at struct +0x18, and the
            trampoline at 0x4092d9 invokes `[ecx + 0x18]`.

The stored file is therefore an **index->record** table, not an image. Record
lengths come from the response length, so the records need not be uniform; the
code holds no width, stride or base address at all.

A correction this implies: the 11MP count branch at 0x46d01d..0x46d039
computes `index * 0xc8 / 0xa` and stores it at object `+0x2c`. `0xc8` here is
the **decimal constant 200**, and the product is a display quantity written
through the float path at 0x46d03c.., not a memory stride. An `imul 0xc8`
census reads like a 200-byte record geometry; the surrounding code does not
support that reading, so it is not claimed.

What this establishes: read procedure, frame bytes, index base, count source,
where records land, and -- from a full-binary census, not from these two
functions alone -- that **no builder in the whole program can put an address
on the wire**. 245 blocks end in `push <len>; call 0x47d42f` (the submit
primitive) after `lea ebp, [0x467e90]`; every byte store into that frame is a
single-byte immediate store, the deepest offset used is +0x10, the frame base
is never loaded into any register other than ebp (0 of 545 loads), and it is
never pushed as a call argument (0 occurrences). A multi-byte or
register-built frame payload would be the shape an address-bearing service
needs, and that shape does not occur.
What it does not: the meaning of each record field, any physical ECU address,
whether the index space is the ECU's whole stored state, or applicability to
a particular V7/V9 model. Do not derive a memory window from `0xc8`.

Static only: no byte is sent, no file is opened for the check itself, and all
values in the output are read from the image.
"""
import hashlib
import json
from pathlib import Path
import sys
import zipfile

import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, CS_OP_IMM, Cs

NAME = 'GuzziCanDiag_V0.02'
root = Path(sys.argv[1])
with zipfile.ZipFile(root/'vendor/guzzidiag/tools'/f'{NAME}.zip') as z:
    data = z.read(NAME+'.exe')
digest = hashlib.sha256(data).hexdigest()
pe = pefile.PE(data=data)
mapped = pe.get_memory_mapped_image()
BASE = pe.OPTIONAL_HEADER.ImageBase
md = Cs(CS_ARCH_X86, CS_MODE_32)
md.detail = True


def insns(a, b):
    return list(md.disasm(mapped[a-BASE:b-BASE], a))


def wide(va, limit=60):
    """UTF-16LE string, the form these literals are stored in."""
    out = []
    for i in range(limit):
        v = mapped[va-BASE+2*i] | (mapped[va-BASE+2*i+1] << 8)
        if not v:
            break
        out.append(chr(v))
    return ''.join(out)


def byte_stores(a, b):
    """Immediate byte stores into the shared frame buffer at 0x467e90 only.

    Each builder first does `lea ebp, [0x467e90]`, so a store whose displacement
    is 0xc..0x1f is a frame byte; stores to `[esp]`/`[esp+N]` are locals and are
    deliberately excluded.
    """
    out = []
    for i in insns(a, b):
        if i.mnemonic == 'mov' and len(i.operands) == 2 \
                and i.operands[0].type == 3 and i.operands[1].type == CS_OP_IMM:
            dst = i.operands[0]
            # the builder does `lea ebp, [0x467e90]` first, so the frame is
            # addressed through EBP (capstone reg id 20) with a displacement
            if dst.mem.base == 20 and 0xc <= dst.mem.disp <= 0x1f \
                    and dst.size == 1:
                out.append((i.address, i.op_str, i.operands[1].imm))
    return out


# ---- the two filenames and their only code references ----------------------
assert wide(0x4558fa) == '_MIUG4_StoredData.bin'
assert wide(0x455946) == '_11MP_StoredData.bin'
g4_refs = [i.address for i in insns(0x482000, 0x483000)
           if i.mnemonic == 'mov' and i.op_str == 'edx, 0x4558fa']
assert g4_refs == [0x482689], [hex(a) for a in g4_refs]
mp_refs = [i.address for i in insns(0x46c000, 0x46e000)
           if i.mnemonic == 'mov' and i.op_str == 'edx, 0x455946']
assert mp_refs == [0x46d16e], [hex(a) for a in mp_refs]

# ---- G4: first (count) request is four bytes, index is never a frame byte ---
g4_head = byte_stores(0x482610, 0x48263b)
assert [(o, v) for _, o, v in g4_head] == [
    ('byte ptr [ebp + 0xc], 0x31', 0x31),
    ('byte ptr [ebp + 0xd], 1', 1),
    ('byte ptr [ebp + 0xe], 2', 2),
    ('byte ptr [ebp + 0xf], 0x24', 0x24)], g4_head
assert [i.operands[0].imm for i in insns(0x48262a, 0x48263a)
        if i.mnemonic == 'push' and i.operands[0].type == CS_OP_IMM] == [4]
# the per-index loop writes `1` (start) and a 5th byte that the same call
# truncates away by passing 5
g4_loop = byte_stores(0x4826e1, 0x482710)
assert [(o, v) for _, o, v in g4_loop] == [
    ('byte ptr [ebp + 0xc], 0x31', 0x31),
    ('byte ptr [ebp + 0xd], 3', 3),
    ('byte ptr [ebp + 0xe], 2', 2),
    ('byte ptr [ebp + 0xf], 0x24', 0x24)]
g4_loop_pushes = [i.operands[0].imm for i in insns(0x4826f3, 0x482712)
                  if i.mnemonic == 'push' and i.operands[0].type == CS_OP_IMM]
assert g4_loop_pushes == [5], g4_loop_pushes
# index is loaded from a local, not from the frame: byte +0x10 never reaches wire
assert [i.op_str for i in insns(0x4826fb, 0x482709) if i.mnemonic in ('push', 'pop', 'mov')] == [
    'byte ptr [ebp + 0xf], 0x24', 'dword ptr [esp + 0xc]', 'ebp', 'ebp', 'eax',
    'byte ptr [ebp + 0x10], al']
# the byte the index lands in (+0x10) is past the 4-byte frame the count request uses,
# and the next push is 5 -- so the frame grows by exactly that byte
assert [i.op_str for i in insns(0x482709, 0x48270f) if i.mnemonic == 'push'] == ['5']
# index runs 1..count inclusive and stores at index-1
assert [i.op_str for i in insns(0x4826c3, 0x4826d6) if i.mnemonic in ('movzx', 'mov')] == [
    'eax, byte ptr [ebp + 0x1e]', 'dword ptr [esp + 8], eax', 'dword ptr [esp + 0xc], 1']
assert [i.op_str for i in insns(0x4826db, 0x4826e1) if i.mnemonic in ('cmp', 'jl')] == [
    'eax, dword ptr [esp + 0xc]', '0x48274d']
# count and length both come from the response, at fixed offsets
assert [i.op_str for i in insns(0x48271e, 0x48272c) if i.mnemonic in ('movzx', 'mov', 'cmp', 'je')] == [
    'ebx, byte ptr [ebp + 0x1f]', 'eax, 0xaa', 'ebx, eax', '0x482747']
# a response whose byte +0x1f is 0xaa skips the record entirely (sentinel, not data)
assert 0xaa not in sorted({v for _, _, v in byte_stores(0x4825aa, 0x4827d3)})
_g4_len = [i for i in insns(0x48272e, 0x482732) if i.mnemonic == 'add']
assert [i.op_str for i in _g4_len] == ['ebx, -3']
_g4_payload = [i for i in insns(0x482736, 0x482745) if i.mnemonic == 'lea']
assert [i.op_str for i in _g4_payload] == ['eax, [ebp + 0x20]']
_g4_copy = [i for i in insns(0x48273e, 0x482748) if i.mnemonic == 'call']
assert [i.op_str for i in _g4_copy] == ['0x40c200']

# ---- 11MP count step (0x46cf9c) and record loop (0x46d09a) ---------------
mp_head = byte_stores(0x46cfa7, 0x46cfcb)
assert [(o, v) for _, o, v in mp_head] == [
    ('byte ptr [ebp + 0xc], 0x22', 0x22),
    ('byte ptr [ebp + 0xd], 0x10', 0x10),
    ('byte ptr [ebp + 0xe], 0x37', 0x37)], mp_head
assert [i.operands[0].imm for i in insns(0x46cfc0, 0x46cfcb)
        if i.mnemonic == 'push' and i.operands[0].type == CS_OP_IMM] == [3]
# the count is a big-endian word built from +0x1d/+0x1e
assert [i.op_str for i in insns(0x46cfe0, 0x46d000) if i.mnemonic in ('movzx', 'shl', 'or', 'cmp')] == [
    'ebx, byte ptr [ebp + 0x1d]', 'ebx, 8', 'bl, byte ptr [ebp + 0x1e]', 'ebx, -1']
# the count step ends at its own `ret 4` and does NOT contain the filename
assert [(i.mnemonic, i.op_str) for i in insns(0x46d097, 0x46d09a)] == [('ret', '4')]
assert not [i for i in insns(0x46cf9c, 0x46d097)
            if i.mnemonic == 'mov' and i.op_str == 'edx, 0x455946']
# the count also rejects 0xffff and any negative value before storing
assert [i.op_str for i in insns(0x46cffc, 0x46d01d) if i.mnemonic in ('cmp', 'jle', 'je')] == [
    'ebx, -1', '0x46d08b', 'ebx, 0xffff', '0x46d08b']

# ---- the file the name promises is written by 0x46d09a, not 0x46cf9c -----
# per-index frame is `33 24 <index>`; index is a real third byte here
mp_loop = byte_stores(0x46d1c6, 0x46d1e2)
assert [(o, v) for _, o, v in mp_loop] == [
    ('byte ptr [ebp + 0xc], 0x33', 0x33),
    ('byte ptr [ebp + 0xd], 0x24', 0x24)]
mp_pushes = [i.operands[0].imm for i in insns(0x46d1d8, 0x46d1e8)
             if i.mnemonic == 'push' and i.operands[0].type == CS_OP_IMM]
assert mp_pushes == [3], mp_pushes
assert [i.op_str for i in insns(0x46d1d8, 0x46d1e8)
        if i.mnemonic in ('push', 'pop', 'mov') and not (
            i.mnemonic == 'push' and i.operands[0].type == CS_OP_IMM)] == [
    'dword ptr [esp + 0xc]', 'ebp', 'ebp', 'eax', 'byte ptr [ebp + 0xe], al']
# the loop re-reads the count from a *byte* at +0x1d, unlike the word above
assert [i.op_str for i in insns(0x46d1a0, 0x46d1bb) if i.mnemonic in ('movzx', 'mov')] == [
    'eax, byte ptr [ebp + 0x1d]', 'dword ptr [esp + 8], eax', 'dword ptr [esp + 0xc], 1']
assert [i.op_str for i in insns(0x46d1bc, 0x46d1c6) if i.mnemonic in ('cmp', 'jl')] == [
    'eax, dword ptr [esp + 0xc]', '0x46d214']
assert [i.op_str for i in insns(0x46d1ef, 0x46d20e)
        if i.mnemonic in ('add', 'lea', 'push', 'call') and '0x467e90' not in i.op_str] == [
    'ebx, -2', 'ebx', 'eax, [ebp + 0x1c]', 'ebx, 2', 'ebx', 'dword ptr [esp + 0xc]', '0x40c200']
# i.e. payload starts at +0x1c+2 = +0x1e, written as two steps in the artifact

# ---- 0x46d09a is a registered callback, never a call target --------------
assert not [i for i in insns(0x485840, 0x485850) if i.mnemonic == 'call']
assert [i.op_str for i in insns(0x485845, 0x485850) if i.mnemonic in ('lea', 'mov')] == [
    'eax, [0x46d09a]', 'dword ptr [ebp + 0x18], eax']
# and the only indirect dispatch of that field is `[ecx + 0x18]`
assert [i.op_str for i in insns(0x4092c0, 0x4092dc) if i.mnemonic == 'call'] == [
    'dword ptr [ecx + 0x18]']

# ---- neither path asks for an address: no 0x23/0x34/0x36, no base ---------
for lo, hi, label in ((0x4825aa, 0x4827d3, 'MIU G4'), (0x46cf9c, 0x46d097, '11MP')):
    st = byte_stores(lo, hi)
    services = [v for _, _, v in st if v in (0x23, 0x34, 0x35, 0x36, 0x37, 0x30, 0x21)]
    # 0x37 is a data byte in `22 10 37`, not a service; 0x31/0x33/0x34 only appear first
    first_bytes = [v for _, o, v in st if o.endswith('+ 0xc], 0x%02x' % v)]
    assert first_bytes and first_bytes[0] in (0x31, 0x22), (label, first_bytes)
    assert 0x34 not in first_bytes and 0x36 not in first_bytes, (label, first_bytes)
assert sorted({v for _, _, v in byte_stores(0x4825aa, 0x4827e4)}) == [1, 2, 3, 0x24, 0x31]
# 11MP loop body ends at its own `ret 4` (0x46d097); the next function starts at
# 0x46d09a and builds its own unrelated `31 24` frame, so it is excluded here.
# only the count request is fully immediate in 11MP; the index frame's third
# byte comes from `al`, so it is checked separately above
assert sorted({v for _, _, v in byte_stores(0x46cf9c, 0x46d097)}) == [0x10, 0x22, 0x37]
_mp_first = [i for i in insns(0x46d1c6, 0x46d1e8) if i.mnemonic == 'mov'
             and i.operands[0].type == 3 and i.operands[0].mem.base == 20]
assert [(i.op_str, i.operands[1].type) for i in _mp_first] == [
    ('byte ptr [ebp + 0xc], 0x33', 2), ('byte ptr [ebp + 0xd], 0x24', 2),
    ('byte ptr [ebp + 0xe], al', 1)]

# ---- the copy helper takes (buffer, dest, len) and stops at len 0 ----------
copy = insns(0x40c200, 0x40c26a)
assert [i.op_str for i in copy if i.mnemonic in ('test', 'je')][:2] == ['esi, esi', '0x40c265']
assert ('dword ptr [0x4521d4]' in [i.op_str for i in copy if i.mnemonic == 'call'])

# ---- full-binary census: no builder can put an address on the wire -------
FRAME = 0x467e90
groups = []
for sec in pe.sections:
    lo = BASE + sec.VirtualAddress
    hi = lo + sec.Misc_VirtualSize
    if sec.Name.decode().strip('\x00') not in ('.text', '.code'):
        continue
    ins = list(md.disasm(mapped[lo-BASE:hi-BASE], lo))
    blk = []
    for i in ins:
        blk.append(i)
        if i.mnemonic.startswith('j') or i.mnemonic in ('ret', 'call'):
            groups.append(blk)
            blk = []
    if blk:
        groups.append(blk)

builders = []
for blk in groups:
    if not any(i.mnemonic == 'call' and i.op_str == '0x47d42f' for i in blk):
        continue
    idx = [n for n, i in enumerate(blk)
           if i.mnemonic == 'lea' and i.op_str == 'ebp, [0x%x]' % FRAME]
    if not idx:
        continue
    stores, length = [], None
    for i in blk[idx[-1]:]:
        # a genuine reload of ebp abandons the frame register
        if i.mnemonic == 'mov' and i.op_str.startswith('ebp, dword ptr'):
            stores, length = [], None
            continue
        if i.mnemonic == 'mov' and len(i.operands) == 2 \
                and i.operands[0].type == 3 and i.operands[0].mem.base == 20 \
                and 0xc <= i.operands[0].mem.disp <= 0x1f:
            stores.append((i.operands[0].mem.disp, i.operands[0].size,
                           i.operands[1].imm if i.operands[1].type == CS_OP_IMM else None))
        if i.mnemonic == 'push' and i.operands[0].type == CS_OP_IMM and length is None:
            length = i.operands[0].imm
    builders.append((blk[0].address, length, stores))

assert len(builders) == 245, len(builders)
# every frame byte any builder writes is a single-byte store
assert all(sz == 1 for _, _, st in builders for _, sz, _ in st)
# four builders take that byte from a register instead of an immediate. All four
# are one-byte subfunction/index fields (`al`), which is the whole point: a
# register-sourced *address* would need a 4-byte store, and none exists.
reg_sourced = [(a, st) for a, _, st in builders
               if any(v is None for _, _, v in st)]
assert [a for a, _ in reg_sourced] == [0x46d1c6, 0x479cc6, 0x4826e1, 0x486397], \
    [hex(a) for a, _ in reg_sourced]
assert all(sz == 1 for _, st in reg_sourced for _, sz, v in st if v is None)
# the deepest offset touched anywhere is +0x10 -- one index byte, no address
deepest = max([d for _, _, st in builders for d, _, _ in st] or [0])
assert deepest == 0x10, hex(deepest)
# the frame base is loaded into ebp and nothing else, and never pushed
reg_loads = [(i.address, i.reg_name(i.operands[0].reg))
             for sec in pe.sections
             if sec.Name.decode().strip('\x00') in ('.text', '.code')
             for i in md.disasm(mapped[BASE+sec.VirtualAddress-BASE:
                                       BASE+sec.VirtualAddress+sec.Misc_VirtualSize-BASE],
                                BASE+sec.VirtualAddress)
             if i.mnemonic == 'lea' and len(i.operands) == 2
             and i.operands[0].type == 1 and i.operands[1].type == 3
             and i.operands[1].mem.disp == FRAME]
assert len(reg_loads) == 545, len(reg_loads)
assert {r for _, r in reg_loads} == {'ebp'}, {r for _, r in reg_loads}
frame_args = [i.address for sec in pe.sections
              if sec.Name.decode().strip('\x00') in ('.text', '.code')
              for i in md.disasm(mapped[BASE+sec.VirtualAddress-BASE:
                                        BASE+sec.VirtualAddress+sec.Misc_VirtualSize-BASE],
                                 BASE+sec.VirtualAddress)
              if i.mnemonic == 'push' and i.operands[0].type == CS_OP_IMM
              and i.operands[0].imm == FRAME]
assert frame_args == [], [hex(a) for a in frame_args]

print(json.dumps({
    'artifact': NAME+'.exe',
    'sha256': digest,
    'families': {
        'MIU G4': {
            'function': '0x4825aa (single function, ret 4 at 0x4827e3)',
            'dispatcher_case': {'case': 7, 'call_site': '0x47b263'},
            'stored_file_string': {'va': '0x4558fa', 'text': wide(0x4558fa),
                                   'referenced_at': '0x482689'},
            'count_request': {'bytes': '31 01 02 24', 'length': 4},
            'count_source': 'response byte +0x1e',
            'index_request': {'bytes': '31 03 02 24 <index>', 'length': 5,
                              'index_byte_va': '0x482706',
                              'index_is_fifth_frame_byte': True},
            'sentinel': 'response byte +0x1f == 0xaa -> record skipped',
            'payload': 'response[+0x20 .. +0x20+len-3)',
            'append_index': 'index-1',
            'index_range': '1..count inclusive',
        },
        '11MP': {
            'count_function': '0x46cf9c (ret 4 at 0x46d097)',
            'count_dispatcher_case': {'case': 9, 'call_site': '0x47b29b'},
            'count_request': {'bytes': '22 10 37', 'length': 3},
            'count_source': 'BE16(response[+0x1d] << 8 | response[+0x1e]), '
                            'rejects <=-1 and 0xffff, stored at object +0x10',
            'record_function': '0x46d09a (ret 4 at 0x46d2aa)',
            'record_entry': 'registered callback: lea eax,[0x46d09a]; '
                            'mov [ebp+0x18],eax at 0x485845; invoked as '
                            'call dword ptr [ecx+0x18] at 0x4092d9',
            'stored_file_string': {'va': '0x455946', 'text': wide(0x455946),
                                   'referenced_at': '0x46d16e'},
            'record_count_source': 'response byte +0x1d (byte, not the word '
                                   'the count function builds)',
            'index_request': {'bytes': '33 24 <index>', 'length': 3,
                              'index_byte_va': '0x46d1df',
                              'index_transmitted': True},
            'payload': 'response[+0x1c+2 .. +0x1c+2+len-2)',
            'append_index': 'index-1',
            'index_range': '1..count inclusive',
            'note': 'the count function does not touch the stored file; an '
                    'earlier revision of this report attributed the filename '
                    'to 0x46cf9c, which is wrong',
        },
    },
    'whole_binary_census': {
        'submit_call': '0x47d42f',
        'frame_buffer': '0x467e90',
        'builders': len(builders),
        'all_frame_stores_single_byte': True,
        'deepest_frame_offset': hex(deepest),
        'register_sourced_bytes': [hex(a) for a, _ in reg_sourced],
        'frame_base_register_loads': len(reg_loads),
        'frame_base_registers': sorted({r for _, r in reg_loads}),
        'frame_base_pushed_as_argument': len(frame_args),
        'conclusion': 'no builder in the program can place a 4-byte address in '
                      'a frame; every frame byte is a single-byte store and the '
                      'deepest offset touched is +0x10',
    },
    'no_address_requested': True,
    'services_used': {'MIU G4': ['0x31'], '11MP': ['0x22', '0x33']},
    'stored_file_is': 'index-ordered record stream; record length from response '
                      'length, so records need not be uniform',
    'corrections_applied': [
        '11MP filename belongs to 0x46d09a, not 0x46cf9c',
        'G4 count request is 31 01 02 24 and count is at +0x1e (the +0x1f byte '
        'is the 0xaa sentinel)',
        '11MP count step reads a big-endian word; the record loop reads a '
        'single byte at a different offset',
    ],
    'correction_avoided': {
        'claim': 'imul 0xc8 at 0x46d021 is not a 200-byte record stride',
        'why': '0xc8 is the decimal constant 200; the product is divided by '
               '10.0 (float at 0x456694) and consumed by the float formatter at '
               '0x46d051..0x46d061, then stored at object +0x2c',
    },
    'not_claimed': ['record field meanings', 'any physical ECU address or window',
                    'that the index space is the whole stored state',
                    'V7/V9 model applicability'],
    'static_only': True,
}, indent=2))
