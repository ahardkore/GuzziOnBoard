"""15x EEPROMTool: what the 0x1be message field is, and why 446 != 447.

The write path enqueues a PostMessageA event before it touches the file
(0x402620..0x402639) and reports success with the literal
"Writing EEPROM succesfull (only 446 bytes possible)" (0x41d140). The packet
builder that actually runs in the window procedure covers 0xe00..0xfbe, i.e.
447 bytes. The 446/447 discrepancy has been recorded as open; this verifier
closes it from the artifact alone and corrects one field mapping.

Recovered contract, all static (no emulation of any builder, no I/O):

1. Argument order. 0x402620 pushes 0x1be, 1, 0, 0, 0x10001 in that order and
   calls the 5-argument stdcall enqueue 0x40c116 directly. Under stdcall the
   first argument is the *last* push, so [ebp+8] = 0x10001 and
   [ebp+0x18] = 0x1be. 0x40c116 stores argument k into allocation field
   +0x4, +0xc, +0x10, +0x14, +0x18 in call order, therefore:
       +0x4  = 0x10001   +0xc  = 0     +0x10 = 0
       +0x14 = 1         +0x18 = 0x1be
   Any reading that puts 0x1be at +0x4 is transposed.

2. 0x1be is not a byte count. It occurs exactly once as an instruction
   immediate in the image (the push at 0x402620..0x402624) and is never compared,
   subtracted, used as a move length or added into any address. 0x40c116
   ends in PostMessageA (IAT 0x41f760); the target is a PostEventClass window
   registered at 0x40c022 (class name 0x41c268, message name 0x41c278). The
   registered window procedure 0x40c066 reads the five event fields, calls the
   dispatcher 0x40c20a with 1 as an extra flag, then HeapFree's the event. So
   every field, 0x1be included, is a PostMessageA message parameter; the
   dispatcher's only size-sensitive test is `cmp edx, 0x10000` at 0x40c262,
   which inspects the address argument, not the message.

3. 446 is exact arithmetic, 447 is exact emission.
       0xfbe - 0xe00 = 0x1be = 446
   The write loop's last programmed byte is 0xfbe: it starts at 0xe00
   (0x402153), advances by 16 (0x4023fd) while the cursor is below 0xfb0
   (0x40215c..0x402166), and at 0xfb0 emits a 15-byte final block
   (terminal index 14 at 0x402269). 0xfbe - 0xe00 counts the *difference*
   between two addresses; the bytes touched are the inclusive range
   0xe00..0xfbe, which is 447. The dialog's 446 and the message field's
   0x1be are therefore the same off-by-one quantity: last address minus
   first address, not a count of programmed bytes.

What this does not establish: which of the two numbers the vendor intended as
the limit, whether the final 15-byte block is deliberate or truncated, why
0xfbf..0xfff stays outside the loop, or any physical EEPROM geometry. Nothing
here authorizes a write; the recovery stays artifact-derived with independent
ECU confirmation deferred.
"""
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile

import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, CS_OP_IMM, Cs

NAME = 'IAW15xEEPROMTool_V0.04'
root = Path(sys.argv[1])
with zipfile.ZipFile(root/'vendor/guzzidiag/tools'/f'{NAME}.zip') as z:
    data = z.read(NAME+'.exe')
digest = hashlib.sha256(data).hexdigest()
pe = pefile.PE(data=data)
mapped = pe.get_memory_mapped_image()
BASE = pe.OPTIONAL_HEADER.ImageBase
md = Cs(CS_ARCH_X86, CS_MODE_32)
md.detail = True
CODE_SECTIONS = [s for s in pe.sections if b'.code' in s.Name or b'.text' in s.Name]


def insns(a, b):
    return list(md.disasm(mapped[a-BASE:b-BASE], a))


def imports_at(va):
    for entry in pe.DIRECTORY_ENTRY_IMPORT:
        for imp in entry.imports:
            if imp.address == va:
                return entry.dll.decode(), imp.name.decode()
    return None


def asc(va, limit=80):
    return mapped[va-BASE:va-BASE+limit].split(b'\0')[0].decode('cp1252', 'replace')


# ---- 1. the enqueue call and its argument order ------------------------------
call_site = [i for i in insns(0x402610, 0x402642) if i.mnemonic == 'call']
assert [i.op_str for i in call_site] == ['0x41a640', '0x40c116'], [i.op_str for i in call_site]
enqueue = call_site[1]
pushes = [i for i in insns(0x402620, enqueue.address) if i.mnemonic == 'push']
assert [i.operands[0].imm for i in pushes] == [0x1be, 1, 0, 0, 0x10001]
# pushes run low->high address; stdcall consumes them in reverse
args = [i.operands[0].imm for i in reversed(pushes)]
assert args == [0x10001, 0, 0, 1, 0x1be], args

# ---- 2. the callee's field stores, in call order ----------------------------
callee = insns(0x40c116, 0x40c160)
X86_OP_MEM = 3
field_stores, arg_loads = [], []
for i in callee:
    if i.mnemonic != 'mov' or len(i.operands) != 2:
        continue
    dst, src = i.operands
    if dst.type == X86_OP_MEM and dst.mem.base != 0 and dst.mem.index == 0:
        field_stores.append((dst.mem.disp, i.op_str))
    elif dst.type == 1 and src.type == X86_OP_MEM and src.mem.disp >= 8:
        arg_loads.append(src.mem.disp)
assert [f for f, _ in field_stores] == [4, 0x10, 0xc, 0x14, 0x18], field_stores
assert arg_loads == [8, 0xc, 0x10, 0x14, 0x18], arg_loads
slot_to_arg = {4: 0, 0xc: 1, 0x10: 2, 0x14: 3, 0x18: 4}
delivered = {slot_to_arg[slot]: arg for slot, arg in zip([s for s, _ in field_stores], args)}
assert delivered == {0: 0x10001, 1: 0, 2: 0, 3: 1, 4: 0x1be}, delivered
assert delivered[0] != 0x1be

# ---- 3. the message is delivered to a window, not a length check ------------
assert imports_at(0x41f760) == ('USER32.DLL', 'PostMessageA')
assert [i.op_str for i in insns(0x40c156, 0x40c15c)] == ['dword ptr [0x41f760]']
assert asc(0x41c268) == 'PostEventClass'
assert asc(0x41c278) == 'PB_PostEventMessage'
reg = insns(0x40bfbb, 0x40c02a)
assert [i.op_str for i in reg if i.mnemonic == 'mov' and '0x41c268' in i.op_str] == ['esi, 0x41c268']
assert [i.op_str for i in reg if i.mnemonic == 'call'] == [
    'dword ptr [0x41f730]', 'dword ptr [0x41f6b4]', 'dword ptr [0x41f76c]']
assert imports_at(0x41f730) == ('USER32.DLL', 'RegisterClassA')
assert [i.op_str for i in reg if i.mnemonic == 'mov' and '0x421128' in i.op_str] == ['dword ptr [0x421128], eax']
wndproc = insns(0x40c066, 0x40c0b6)
assert [i.op_str for i in wndproc if i.mnemonic == 'call'][:2] == ['0x40c20a', 'dword ptr [0x41f548]']
assert imports_at(0x41f548) == ('KERNEL32.dll', 'HeapFree')
# the dispatcher's only immediate size test looks at the address argument
nonzero_tests = [i.op_str for i in insns(0x40c20a, 0x40c2d0)
                 if i.mnemonic == 'cmp'
                 and any(o.type == CS_OP_IMM and o.imm for o in i.operands)]
assert nonzero_tests == ['edx, 0x10000'], nonzero_tests

# ---- 4. 0x1be appears exactly once as an instruction immediate --------------
occurrences = []
for offset in range(0, len(mapped)-4):
    if mapped[offset:offset+4] == (0x1be).to_bytes(4, 'little'):
        occurrences.append(BASE+offset)
assert occurrences == [0x402621], [hex(o) for o in occurrences]  # 0x402620 push opcode+imm
push_1be = [i.address for i in insns(0x402610, 0x40263a)
            if i.mnemonic == 'push' and i.operands[0].type == CS_OP_IMM and i.operands[0].imm == 0x1be]
assert push_1be == [0x402620], push_1be
const_tests = []
for sec in CODE_SECTIONS:
    const_tests += [i for i in insns(BASE+sec.VirtualAddress, BASE+sec.VirtualAddress+sec.Misc_VirtualSize)
                    if i.mnemonic in ('cmp', 'sub') and any(o.type == CS_OP_IMM and o.imm == 0x1be for o in i.operands)]
assert const_tests == [], [i.op_str for i in const_tests]

# ---- 5. the two numbers are the same expression -----------------------------
first, bound, stride, final_count = 0xe00, 0xfb0, 0x10, 15
moves = [i for i in insns(0x402153, 0x40215c) if i.mnemonic == 'mov']
assert moves and moves[0].op_str == 'word ptr [esp + 4], 0xe00'
assert [i.op_str for i in insns(0x40215c, 0x40216c) if i.mnemonic == 'mov'] == ['eax, 0xfb0']
starts = list(range(first, bound+1, stride))
last_byte = bound+final_count-1
assert len(starts) == 28
assert last_byte == 0xfbe
assert last_byte - first == 0x1be == 446
assert sum(16 if s != bound else final_count for s in starts) == 447
assert last_byte - first + 1 == 447
# the terminal-count selection is exactly the same last-minus-point expression
branch = insns(0x40225b, 0x40227b)
seq = [(i.mnemonic, i.op_str) for i in branch if i.mnemonic in ('cmp', 'jne', 'jmp', 'mov')]
assert seq == [('mov', 'eax, 0xfb0'),
               ('cmp', 'ebx, eax'),
               ('jne', '0x402273'),
               ('mov', 'dword ptr [esp + 0x30], 0xe'),
               ('jmp', '0x40227b'),
               ('mov', 'dword ptr [esp + 0x30], 0xf')], seq

# ---- 6. the dialog literal names the same number ----------------------------
assert asc(0x41d140) == 'Writing EEPROM succesfull (only 446 bytes possible)'
assert [m.start() for m in re.finditer(b'446', mapped)] == [0x41d160-BASE]
assert len(re.findall(b'44[67]', mapped)) == 1

print(json.dumps({
    'artifact': NAME+'.exe',
    'sha256': digest,
    'enqueue_va': hex(enqueue.address),
    'enqueue_callee': '0x40c116',
    'argument_map_corrected': {f'+0x{s:x}': hex(v) for s, v in sorted(zip([s for s, _ in field_stores], args))},
    'message_field_0x1be': {'slot': '+0x18', 'argument_index': 4,
                            'instruction_immediates_in_image': 1, 'immediate_va': '0x402620',
                            'consumer': 'PostMessageA -> PostEventClass window 0x40c066 -> 0x40c20a',
                            'is_byte_count': False},
    'dispatcher_size_test': '0x40c262 cmp edx, 0x10000 (address argument only)',
    'extent': {'first_byte': hex(first), 'last_byte': hex(last_byte),
               'starts': len(starts), 'final_count': final_count,
               'emitted_bytes': 447,
               'difference_last_minus_first': 446,
               'difference_in_hex': hex(0x1be)},
    'dialog_literal': '0x41d140 Writing EEPROM succesfull (only 446 bytes possible)',
    'reconciliation': '446 = 0xfbe-0xe00 (difference); 447 = inclusive byte count',
    'resolved': ['argument field order', '0x1be is a message parameter, not a count',
                 'source of the 446 and 447 values identified as one last-minus-first expression'],
    'still_open': ['vendor intent for the 15-byte final block',
                   'why 0xfbf..0xfff is outside the loop',
                   'physical EEPROM geometry'],
    'synthetic_only': True,
}, indent=2))
