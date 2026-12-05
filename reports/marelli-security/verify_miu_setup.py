"""Bounded original MIU setup helpers with send/parser stubs, no ECU I/O."""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile
import pefile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP, UC_X86_REG_EAX
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools/IAWMIUWriter_V0.01.zip') as z:
    data = z.read('IAWMIUWriter_V0.01.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == 'c7e37a07bc447b00be993a8471272e6b23bf62b47bd9e7c1be263696bbe4fe36'
pe = pefile.PE(data=data)
rows = []
for entry, values in [(0x405bac, []), (0x403bae, [30, 2, 10, 20, 0]),
                      (0x403bae, [0x123, 0xffffffff, 0x100, 0xabc, 0x180])]:
    for send_result in [0, 1]:
        for parser_result in [-2, 0, 1, 2]:
            u = Uc(UC_ARCH_X86, UC_MODE_32)
            u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
            u.mem_write(0x400000, pe.get_memory_mapped_image())
            u.mem_map(0x1000000, 0x200000)
            sp, stop, handle = 0x11ff000, 0x11fff00, 0x1234
            args = [handle, *values]
            u.mem_write(sp, struct.pack('<'+'I'*(len(args)+1), stop, *args))
            calls = []
            payload = bytes([0x83, 3, *(v & 255 for v in values)]) if values else bytes.fromhex('108503')
            def hook(uc, address, size, user):
                stack = uc.reg_read(UC_X86_REG_ESP)
                count = {0x426d90: 0, 0x40282c: 7, 0x4067b4: 5}[address]
                words = struct.unpack('<'+'I'*(count+1), uc.mem_read(stack, 4*(count+1)))
                value = uc.reg_read(UC_X86_REG_EAX)
                if address == 0x40282c:
                    h, transport, ptr, length, target, zero, mode = words[1:]
                    assert (h, transport, length, target, zero, mode) == (handle, 2, len(payload), 0xf1, 0, 3)
                    assert bytes(uc.mem_read(ptr, length)) == payload
                    value = send_result
                    calls.append('send')
                elif address == 0x4067b4:
                    assert words[1:] == (handle, 0x42d8c0, payload[0], 0xf1, 1000)
                    value = parser_result
                    calls.append('parser')
                uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
                uc.reg_write(UC_X86_REG_ESP, stack+4*(count+1))
                uc.reg_write(UC_X86_REG_EIP, words[0])
            for va in [0x426d90, 0x40282c, 0x4067b4]:
                u.hook_add(UC_HOOK_CODE, hook, begin=va, end=va)
            u.reg_write(UC_X86_REG_ESP, sp)
            u.emu_start(entry, stop, count=10000)
            assert u.reg_read(UC_X86_REG_EIP) == stop
            assert u.reg_read(UC_X86_REG_ESP) == sp+4*(len(args)+1)
            result = u.reg_read(UC_X86_REG_EAX)
            assert result == int(parser_result == 1)
            assert calls == ['send', 'parser']
            rows.append(dict(entry_va=hex(entry), input_values=values, payload=payload.hex(),
                             stub_send_result=send_result, stub_parser_result=parser_result,
                             result=result, calls=calls, matches=True))
print(json.dumps(dict(artifact='IAWMIUWriter_V0.01.exe', sha256=digest,
                     synthetic_only=True, hooks=['0x426d90', '0x40282c', '0x4067b4'],
                     results=rows), indent=2))
