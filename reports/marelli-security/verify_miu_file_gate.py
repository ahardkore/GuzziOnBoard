"""Original MIU file-validation/preparation routine with synthetic file API stubs.
Usage: python verify_miu_file_gate.py /path/to/GuzziOnBoard
No files are opened by the emulated PE, no OS/ECU/transport executes.
"""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile
import pefile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP, UC_X86_REG_EAX, UC_X86_REG_EDX, UC_X86_REG_ECX
from transfer_transform import encode_transfer_region

name = 'IAWMIUWriter_V0.01'
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools'/(name+'.zip')) as z:
    data = z.read(name+'.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == 'c7e37a07bc447b00be993a8471272e6b23bf62b47bd9e7c1be263696bbe4fe36'
pe = pefile.PE(data=data)
rows = []
for label in ['valid_synthetic', 'first_signature_failure', 'last_signature_failure',
              'short_read', 'open_failure', 'size_rejected']:
    original = bytearray(bytes(range(256))*1280)
    for i in range(1, 11):
        original[0x20000+4*i] = 0xda
    if label == 'first_signature_failure':
        original[0x20004] = 0
    if label == 'last_signature_failure':
        original[0x20028] = 0
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    source, obj, sp, stop = 0x1001000, 0x1100000, 0x11ff000, 0x11fff00
    u.mem_write(source, b'\xa5'*0x50000)
    u.mem_write(obj+0x49, struct.pack('<I', source))
    reads, closes, messages = [], [], []
    hooks = {0x426d90: 0, 0x408028: 3, 0x416750: 2, 0x416810: 1,
             0x416860: 3, 0x416380: 1, 0x407008: 0, 0x407eb6: 4,
             0x426bf0: 0, 0x426cf0: 1, 0x426c30: 2, 0x426cc0: 0,
             0x407052: 0, 0x4070b0: 1, 0x425a90: 3, 0x426df0: 1,
             0x40aa43: 2, 0x40aa12: 3}
    def hook(uc, address, size, user):
        if address in (0x40282c, 0x4067b4):
            raise AssertionError('transport forbidden')
        if address not in hooks:
            return
        stack = uc.reg_read(UC_X86_REG_ESP)
        words = struct.unpack('<'+'I'*(hooks[address]+1), uc.mem_read(stack, 4*(hooks[address]+1)))
        ret, args = words[0], words[1:]
        value = uc.reg_read(UC_X86_REG_EAX)
        if address == 0x416750:
            value = 0 if label == 'open_failure' else 0x123
        elif address == 0x416810:
            assert args == (0x123,), (label, hex(address), args, hex(stack), hex(sp-36))
            value = 0x40000 if label == 'size_rejected' else 0x50000
            uc.reg_write(UC_X86_REG_EDX, 0)
        elif address == 0x416860:
            assert args == (0x123, source, 0x50000)
            value = 0x4ffff if label == 'short_read' else 0x50000
            uc.mem_write(source, bytes(original[:value]))
            reads.append(value)
        elif address == 0x416380:
            assert args == (0x123,), (label, hex(address), args, hex(stack), hex(sp-36))
            closes.append(args[0])
        elif address == 0x407008:
            uc.mem_write(uc.reg_read(UC_X86_REG_ECX), struct.pack('<I', uc.reg_read(UC_X86_REG_EDX)))
        elif address == 0x426bf0:
            value = 0
        elif address == 0x426c30:
            dest, marker = args
            assert marker == 0
            uc.mem_write(dest, struct.pack('<I', 0x1000800))
        elif address == 0x407052:
            uc.reg_write(UC_X86_REG_EDX, 0)
        elif address == 0x425a90:
            value = 0x1000800
        elif address in (0x40aa43, 0x40aa12):
            messages.append(hex(address))
            value = 7  # Synthetic decline; no interactive dialog is created.
        uc.reg_write(UC_X86_REG_EAX, value)
        uc.reg_write(UC_X86_REG_ESP, stack+4*len(words))
        uc.reg_write(UC_X86_REG_EIP, ret)
    # Narrow hooks keep the original long sum/encoding loops fast and untouched.
    for address in [*hooks, 0x40282c, 0x4067b4]:
        u.hook_add(UC_HOOK_CODE, hook, begin=address, end=address)
    u.mem_write(sp, struct.pack('<II', stop, obj))
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x40575e, stop, count=30000000)
    assert u.reg_read(UC_X86_REG_EIP) == stop
    assert u.reg_read(UC_X86_REG_ESP) == sp+8
    result = u.reg_read(UC_X86_REG_EAX)
    assert result == int(label == 'valid_synthetic'), (label, result)
    mode = struct.unpack('<I', u.mem_read(obj+0x6b, 4))[0]
    expected_mode = int(label in ('valid_synthetic', 'short_read'))
    assert mode == expected_mode, (label, mode)
    assert len(closes) == int(label != 'open_failure')
    if label == 'valid_synthetic':
        expected = bytearray(original)
        expected[0x4ffe0:0x4ffe2] = b'\xff\xff'
        expected[0x1fff8:0x20000] = bytes.fromhex('c20716336febb01d')
        expected[0x1fff8:0x50000] = encode_transfer_region(bytes(expected[0x1fff8:0x50000]))
        assert bytes(u.mem_read(source, 0x50000)) == expected
        assert struct.unpack('<H', u.mem_read(obj+0x5d, 2))[0] == sum(original[0x20000:0x4ffff]) & 65535
    elif reads:
        expected = bytearray(b'\xa5'*0x50000)
        expected[:reads[0]] = original[:reads[0]]
        assert bytes(u.mem_read(source, 0x50000)) == expected
    else:
        assert bytes(u.mem_read(source, 0x50000)) == b'\xa5'*0x50000
    matches = True   # every branch above asserts before reaching this line
    rows.append({'case': label, 'return': result, 'mode_field': mode,
                 'synthetic_read_counts': reads, 'file_close_calls': len(closes),
                 'stubbed_dialog_calls': messages, 'matches': matches})
print(json.dumps({'artifact': name+'.exe', 'sha256': digest, 'entry_va': '0x40575e',
    'synthetic_only': True, 'file_and_ui_runtime_hooks': [hex(x) for x in hooks],
    'original_sum_encoding_and_byte_helpers_executed': True,
    'results': rows}, indent=2))
