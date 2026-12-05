"""7SM original key dispatch and selector-query gate, with explicit stubs only."""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile
import pefile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP, UC_X86_REG_EAX
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools/IAW7SMWriter_V0.08.zip') as z:
    data = z.read('IAW7SMWriter_V0.08.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == 'e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249'
pe = pefile.PE(data=data)
def emulator():
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    return u
sp, stop = 0x11ff000, 0x11fff00
query_rows, dispatch_rows = [], []
for send_result in [0, 1]:
    for parser_result in [-2, 0, 1, 66, 67, 68]:
        u = emulator()
        dest = 0x1100000
        u.mem_write(sp, struct.pack('<III', stop, 0x123, dest))
        u.mem_write(dest-4, b'\xa5'*75)
        calls = []
        record = bytes(range(67))
        counts = {0x427f80: 0, 0x403fdd: 7, 0x403770: 5, 0x4270c0: 3}
        def hook(uc, address, size, user):
            stack = uc.reg_read(UC_X86_REG_ESP)
            count = counts[address]
            words = struct.unpack('<'+'I'*(count+1), uc.mem_read(stack, 4*(count+1)))
            args, value = words[1:], 0
            if address == 0x403fdd:
                h, transport, ptr, length, target, zero, mode = args
                assert (h, transport, length, target, zero, mode) == (0x123, 2, 2, 0xf1, 0, 10)
                assert bytes(uc.mem_read(ptr, length)) == b'\x21\xb0'
                calls.append('send')
                value = send_result
            elif address == 0x403770:
                assert args == (0x123, 0x42fa1c, 0x21, 0xf1, 1000)
                uc.mem_write(0x42fa1c, b'\xb0'+record)
                value = parser_result
                calls.append('parser')
            elif address == 0x4270c0:
                assert args == (0x42fa1d, dest, 67)
                uc.mem_write(dest, bytes(uc.mem_read(args[0], 67)))
                calls.append('copy')
            uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
            uc.reg_write(UC_X86_REG_ESP, stack+4*(count+1))
            uc.reg_write(UC_X86_REG_EIP, words[0])
        for va in counts:
            u.hook_add(UC_HOOK_CODE, hook, begin=va, end=va)
        u.reg_write(UC_X86_REG_ESP, sp)
        u.emu_start(0x406fae, stop, count=10000)
        admitted = parser_result >= 67
        assert u.reg_read(UC_X86_REG_EIP) == stop
        assert u.reg_read(UC_X86_REG_ESP) == sp+12
        assert u.reg_read(UC_X86_REG_EAX) == int(admitted)
        assert bytes(u.mem_read(dest-4, 75)) == b'\xa5'*4+(record if admitted else b'\xa5'*67)+b'\xa5'*4
        assert calls == ['send', 'parser']+(['copy'] if admitted else [])
        query_rows.append(dict(stub_send_result=send_result, stub_parser_result=parser_result,
                               result=int(admitted), copy_bytes=67 if admitted else 0, matches=True))
for selector in [0, 1, 2, 3, 0xffffffff]:
    u = emulator()
    u.mem_write(0x42f80c, struct.pack('<I', selector))
    calls = []
    def dispatch_hook(uc, address, size, user):
        stack = uc.reg_read(UC_X86_REG_ESP)
        ret, seed, key = struct.unpack('<III', uc.mem_read(stack, 12))
        assert (seed, key) == (sp+0x8, sp+0x10)
        calls.append(hex(address))
        uc.reg_write(UC_X86_REG_ESP, stack+12)
        uc.reg_write(UC_X86_REG_EIP, ret)
    for va in [0x402caf, 0x403190]:
        u.hook_add(UC_HOOK_CODE, dispatch_hook, begin=va, end=va)
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x405168, 0x4051a3, count=1000)
    assert u.reg_read(UC_X86_REG_EIP) == 0x4051a3
    assert u.reg_read(UC_X86_REG_ESP) == sp
    assert calls == ({1: ['0x402caf'], 2: ['0x403190']}.get(selector, []))
    dispatch_rows.append(dict(selector=selector, key_calls=calls, matches=True))
print(json.dumps(dict(artifact='IAW7SMWriter_V0.08.exe', sha256=digest,
    synthetic_only=True, query_hooks=['0x427f80', '0x403fdd', '0x403770', '0x4270c0'],
    dispatch_hooks=['0x402caf', '0x403190'], query_cases=query_rows,
    dispatch_cases=dispatch_rows), indent=2))
