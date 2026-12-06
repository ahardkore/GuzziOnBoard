"""7SM Writer 0.08: where the key-dispatch selector value comes from.

Offline static + isolated-synthetic verification. No transport, OS API, PE
entrypoint or ECU is touched; the synthetic inputs are not captured data.

Three checks:

1. ``0x405fff..0x40601c`` executes the unconditional ``selector = 1`` store at
   0x406007 and the very next instruction is a branch test on the hardware
   probe result stored at 0x404a29, i.e. both probe outcomes keep selector 1.
   A disassembly scan also proves no other ``mov [0x42f80c], imm`` exists
   between 0x405fff and 0x4060ab besides 0x406007 (1) and 0x4060a1 (1).
2. ``0x40608b..0x4060ab`` links the 0x21 B0 query result to the selector: a
   zero result falls into 0x406582, where the 0x1A 80 identification read is
   attempted and selector 2 is stored unconditionally; a non-zero result
   stores selector 1 at 0x4060a1.
3. The fallback's two-condition compare (0x408080 against the empty label
   0x42b024) selects between one log call (0x4053e4) and two calls, but the
   selector store at 0x4065bd runs in both cases.
"""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile
import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, CS_OP_IMM, CS_OP_MEM, Cs
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EFLAGS, UC_X86_REG_EIP, UC_X86_REG_ESP)

NAME = 'IAW7SMWriter_V0.08'
SHA = 'e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249'
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools'/f'{NAME}.zip') as z:
    data = z.read(NAME+'.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == SHA
pe = pefile.PE(data=data)
mapped = pe.get_memory_mapped_image()
BASE = pe.OPTIONAL_HEADER.ImageBase


def disassemble(start, end):
    md = Cs(CS_ARCH_X86, CS_MODE_32)
    md.detail = True
    return list(md.disasm(mapped[start-BASE:end-BASE], start))


def selector_stores(start, end):
    out = []
    for ins in disassemble(start, end):
        if ins.mnemonic == 'mov' and len(ins.operands) == 2 \
                and ins.operands[0].type == CS_OP_MEM and ins.operands[0].mem.disp == 0x42f80c \
                and ins.operands[1].type == CS_OP_IMM:
            out.append((hex(ins.address), ins.operands[1].imm))
    return out


def emulator():
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095) & ~4095)
    u.mem_write(0x400000, mapped)
    u.mem_map(0x1000000, 0x200000)
    return u


SP, STOP = 0x11f0000, 0x11fff00


def frame(u, slots):
    u.mem_write(SP, struct.pack('<I', STOP))
    for off, value in slots.items():
        u.mem_write(SP+off, struct.pack('<I', value))


def hook_iat(u, va, value):
    def hook(uc, address, size, user):
        uc.reg_write(UC_X86_REG_EAX, value & 0xFFFFFFFF)
        uc.reg_write(UC_X86_REG_EIP, struct.unpack('<I', uc.mem_read(uc.reg_read(UC_X86_REG_ESP), 4))[0])
        uc.reg_write(UC_X86_REG_ESP, uc.reg_read(UC_X86_REG_ESP)+4)
    u.hook_add(UC_HOOK_CODE, hook, begin=va, end=va)


def hook_ret(u, va, nargs, value):
    def hook(uc, address, size, user):
        words = struct.unpack('<'+'I'*(nargs+1), uc.mem_read(uc.reg_read(UC_X86_REG_ESP), 4*(nargs+1)))
        uc.reg_write(UC_X86_REG_EAX, value & 0xFFFFFFFF)
        uc.reg_write(UC_X86_REG_ESP, uc.reg_read(UC_X86_REG_ESP)+4*(nargs+1))
        uc.reg_write(UC_X86_REG_EIP, words[0])
    u.hook_add(UC_HOOK_CODE, hook, begin=va, end=va)


# ------------------------------------------------ 1. startup store + no branch
assert selector_stores(0x405fbd, 0x40601c) == [('0x406007', 1)]
assert selector_stores(0x40601c, 0x4060ab) == [('0x4060a1', 1)]
startup = []
for probe in (0, 1):
    u = emulator()
    u.mem_write(0x42f80c, struct.pack('<I', 0xDEADBEEF))
    frame(u, {0x28: probe, 0x2c: 0})
    u.reg_write(UC_X86_REG_ESP, SP)
    seen = []
    def track(uc, address, size, user):
        seen.append(address)
    u.hook_add(UC_HOOK_CODE, track, begin=0x406011, end=0x40601c)
    end = 0x40689f if probe == 0 else 0x40601c
    u.emu_start(0x405fff, end, count=64)
    assert u.reg_read(UC_X86_REG_EIP) == end
    selector = struct.unpack('<I', u.mem_read(0x42f80c, 4))[0]
    startup.append({'stub_probe_result': probe,
                    'selector_after_status_store': selector,
                    'first_instructions_after_store': [hex(a) for a in seen[:3]],
                    'matches': selector == 1})
assert all(r['matches'] for r in startup)

# ------------------------------------- 2. query result -> selector 1 or 2 path
query = []
for result in (0, 1):
    u = emulator()
    u.mem_write(0x42f80c, struct.pack('<I', 0))
    frame(u, {0: 0x777, 0x44: 0x1080000})
    calls = []
    def query_hook(uc, address, size, user):
        words = struct.unpack('<III', uc.mem_read(uc.reg_read(UC_X86_REG_ESP), 12))
        # 406094 pushes (buffer at [esp+8], this at [esp+0xc]); the wrapper's
        # own first argument is the destination buffer 0x11f0044.
        calls.append(('query21b0', hex(words[1]), hex(words[2])))
        uc.reg_write(UC_X86_REG_EAX, result)
        uc.reg_write(UC_X86_REG_ESP, uc.reg_read(UC_X86_REG_ESP)+12)
        uc.reg_write(UC_X86_REG_EIP, words[0])
    u.hook_add(UC_HOOK_CODE, query_hook, begin=0x406fae, end=0x406fae)
    def id_hook(uc, address, size, user):
        words = struct.unpack('<IIII', uc.mem_read(uc.reg_read(UC_X86_REG_ESP), 16))
        calls.append(('id_1A80', hex(words[2])))  # push 0x80, push [esp+0xc]
        uc.reg_write(UC_X86_REG_EAX, 1)      # pretend a record was returned
        uc.reg_write(UC_X86_REG_ESP, uc.reg_read(UC_X86_REG_ESP)+16)
        uc.reg_write(UC_X86_REG_EIP, words[0])
    u.hook_add(UC_HOOK_CODE, id_hook, begin=0x403b27, end=0x403b27)
    hook_ret(u, 0x427de0, 1, 0)
    hook_ret(u, 0x427e20, 1, 1)
    hook_ret(u, 0x408080, 2, 1)
    hook_ret(u, 0x408008, 0, 0)
    hook_ret(u, 0x4053e4, 1, 0)
    end = 0x4065c7 if result == 0 else 0x4060ab
    u.reg_write(UC_X86_REG_ESP, SP)
    u.emu_start(0x40608b, end, count=4000)
    assert u.reg_read(UC_X86_REG_EIP) == end
    query.append({'stub_query21b0_result': result,
                  'selector_after_query': struct.unpack('<I', u.mem_read(0x42f80c, 4))[0],
                  'calls': [list(c) for c in calls]})
assert [r['selector_after_query'] for r in query] == [2, 1]
assert query[0]['calls'][0] == ['query21b0', '0x0', '0x11f0044'], query[0]['calls']
assert query[0]['calls'][1][0] == 'id_1A80'
assert query[1]['calls'] == [['query21b0', '0x0', '0x11f0044']], query[1]['calls']

# ---------------------------- 3. fallback store executes for both compare sides
fallback = []
for label_cell in (0x42b024, 0x1020100):
    u = emulator()
    u.mem_write(0x42f80c, struct.pack('<I', 0))
    u.mem_write(0x1020100, struct.pack('<I', 0x1020200))      # cell -> text
    u.mem_write(0x1020200, b'IAW7SMHW1xx\x00')
    frame(u, {0xc: 0x777})
    calls = []

    def text_hook(uc, address, size, user):
        words = struct.unpack('<II', uc.mem_read(uc.reg_read(UC_X86_REG_ESP), 8))
        calls.append('cell_text')
        uc.reg_write(UC_X86_REG_EAX, 0x1020100)               # fixed cell
        uc.reg_write(UC_X86_REG_ESP, uc.reg_read(UC_X86_REG_ESP)+8)
        uc.reg_write(UC_X86_REG_EIP, words[0])
    u.hook_add(UC_HOOK_CODE, text_hook, begin=0x427de0, end=0x427de0)

    def id_hook2(uc, address, size, user):
        words = struct.unpack('<IIII', uc.mem_read(uc.reg_read(UC_X86_REG_ESP), 16))
        calls.append('id_read_1A80')
        uc.reg_write(UC_X86_REG_EAX, 1)
        uc.reg_write(UC_X86_REG_ESP, uc.reg_read(UC_X86_REG_ESP)+16)
        uc.reg_write(UC_X86_REG_EIP, words[0])
    u.hook_add(UC_HOOK_CODE, id_hook2, begin=0x403b27, end=0x403b27)

    def conv(uc, address, size, user):
        words = struct.unpack('<II', uc.mem_read(uc.reg_read(UC_X86_REG_ESP), 8))
        calls.append('convert')
        # the destination cell is [esp+4]; write the source text pointer into it
        u.mem_write(words[1], struct.pack('<I', 0x1020200))
        uc.reg_write(UC_X86_REG_EAX, 1)
        uc.reg_write(UC_X86_REG_ESP, uc.reg_read(UC_X86_REG_ESP)+8)
        uc.reg_write(UC_X86_REG_EIP, words[0])
    u.hook_add(UC_HOOK_CODE, conv, begin=0x427e20, end=0x427e20)

    def cmp_hook(uc, address, size, user):
        # 0x408080 is a wide-string compare taking ecx/edx (no stack args,
        # no meaningful EAX result); return ZF=1 for "same" and ZF=0 for
        # "different". Model the two distinct text values directly.
        left, right = uc.reg_read(UC_X86_REG_ECX), uc.reg_read(UC_X86_REG_EDX)
        calls.append('compare:' + ('equal' if label_cell == 0x42b024 else 'different')
                     + f'({left:#x},{right:#x})')
        zf = 1 if label_cell == 0x42b024 else 0
        uc.reg_write(UC_X86_REG_EFLAGS,
                     (uc.reg_read(UC_X86_REG_EFLAGS) & ~0x40) | (0x40 if zf else 0))
        uc.reg_write(UC_X86_REG_EIP, struct.unpack('<I', uc.mem_read(uc.reg_read(UC_X86_REG_ESP), 4))[0])
        uc.reg_write(UC_X86_REG_ESP, uc.reg_read(UC_X86_REG_ESP)+4)
    u.hook_add(UC_HOOK_CODE, cmp_hook, begin=0x408080, end=0x408080)
    hook_ret(u, 0x4053e4, 1, 0)
    u.reg_write(UC_X86_REG_ESP, SP)
    u.emu_start(0x406582, 0x4065c7, count=4000)
    assert u.reg_read(UC_X86_REG_EIP) == 0x4065c7
    fallback.append({'compare_left_stub': hex(label_cell),
                     'selector_after_fallback': struct.unpack('<I', u.mem_read(0x42f80c, 4))[0],
                     'calls': calls})
assert [r['selector_after_fallback'] for r in fallback] == [2, 2]
assert fallback[0]['calls'][-1].startswith('compare:equal'), fallback[0]['calls']
assert fallback[1]['calls'][-1].startswith('compare:different'), fallback[1]['calls']

# ------------------- 4. image jump-table gate at 0x4056c6 (obj+0x73 flag)
gate = []
for bad_index, mode_flag in ((None, 1), (7, 1), (7, 0)):
    u = emulator()
    image = 0x1040000
    table = bytearray(0x54)
    for i in range(1, 0x15):
        struct.pack_into('<H', table, 4*i, 0x1FA)
    if bad_index is not None:
        struct.pack_into('<H', table, 4*bad_index, 0x1FB)
    u.mem_write(image, bytes(table))
    self_object = 0x1010000
    u.mem_write(self_object+0x73, struct.pack('<I', mode_flag))
    u.mem_write(self_object+0x4f, struct.pack('<I', image))
    frame(u, {0x30: self_object, 8: 1})
    dialogs = []
    def dialog(uc, address, size, user):
        words = struct.unpack('<IIII', uc.mem_read(uc.reg_read(UC_X86_REG_ESP), 16))
        # 0x4056f1 pushes the message 0x42b23e first, then the box id 0x42bd02
        dialogs.append([hex(words[2]), hex(words[1])])
        uc.reg_write(UC_X86_REG_ESP, uc.reg_read(UC_X86_REG_ESP)+12)
        uc.reg_write(UC_X86_REG_EIP, words[0])
    u.hook_add(UC_HOOK_CODE, dialog, begin=0x40ba93, end=0x40ba93)
    hook_ret(u, 0x4053e4, 1, 0)
    u.reg_write(UC_X86_REG_ESP, SP)
    u.emu_start(0x4056c6, 0x405715, count=5000)
    assert u.reg_read(UC_X86_REG_EIP) == 0x405715
    gate.append({'bad_index': bad_index, 'obj73_mode_flag': mode_flag, 'dialogs': dialogs,
                 'plain_image_check_ran': bool(dialogs), 'obj73_after': struct.unpack('<I', u.mem_read(self_object+0x73, 4))[0]})
assert gate[0]['dialogs'] == [] and gate[0]['plain_image_check_ran'] is False
assert gate[1]['dialogs'] == [['0x42b23e', '0x42bd02']] and gate[1]['plain_image_check_ran'] is True
assert gate[2]['dialogs'] == [['0x42b23e', '0x42bd02']] and gate[2]['plain_image_check_ran'] is True

print(json.dumps(dict(
    artifact=NAME+'.exe', sha256=digest, synthetic_only=True,
    selector_global='0x42f80c',
    startup_store='0x406007 (=1, before the probe-result branch at 0x406011)',
    probe_call='0x404a29 (result tested at 0x406011 via [esp+0x28])',
    query_call='0x406fae (0x21 B0)', query_false_target='0x406582',
    identity_read='0x403b27 (service 0x1A, 0x80)', fallback_store='0x4065bd (=2)',
    success_store='0x4060a1 (=1)',
    jump_table_gate='0x4056c6..0x405715; image_le16[4*i]==0x1FA for i=1..0x14 (20 entries)',
    startup_cases=startup, query_cases=query, fallback_cases=fallback, jump_table_cases=gate,
    evidence_strings={'hw1': 'IAW7SMHW1xx @0x42b474', 'hw3': 'IAW7SMHW3xx @0x42bd72',
                      'prefix': 'IAW7SMHW @0x42b692', 'not_found': 'not found @0x4857ce',
                      'empty_label': '0x42b024',
                      'hw_code_compare_left': '0x42b4fc ("50")', 'hw_code_compare_right': '0x42b68c ("64")',
                      'hw_codes': '0x32 = IAW7SMHW1xx @0x42b474, 0x96 = IAW7SMHW3xx @0x42bd72'},
), indent=2))
