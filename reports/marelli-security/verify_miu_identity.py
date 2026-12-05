"""Original MIU identification record helper; synthetic send/parser, no I/O."""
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
for send_result in [0, 1]:
    for parser_result in [-2, 0, 1, 61, 62, 63]:
        u = Uc(UC_ARCH_X86, UC_MODE_32)
        u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
        u.mem_write(0x400000, pe.get_memory_mapped_image())
        u.mem_map(0x1000000, 0x200000)
        sp, stop, handle, dest = 0x11ff000, 0x11fff00, 0x1234, 0x1100000
        u.mem_write(sp, struct.pack('<III', stop, handle, dest))
        u.mem_write(dest-4, b'\xa5'*69)
        # Deliberately contains NUL/non-ASCII: the original copy must be raw.
        record = bytes(range(61))
        response = b'\x80'+record+b'\xee\xff'
        u.mem_write(0x42d8c0, b'\xcc'*80)
        calls = []
        def hook(uc, address, size, user):
            stack = uc.reg_read(UC_X86_REG_ESP)
            count = {0x426d90: 0, 0x40282c: 7, 0x4067b4: 5, 0x4073a5: 3}[address]
            words = struct.unpack('<'+'I'*(count+1), uc.mem_read(stack, 4*(count+1)))
            value = uc.reg_read(UC_X86_REG_EAX)
            if address == 0x40282c:
                h, transport, ptr, length, target, zero, mode = words[1:]
                assert (h, transport, length, target, zero, mode) == (handle, 2, 2, 0xf1, 0, 3)
                assert bytes(uc.mem_read(ptr, length)) == b'\x21\x80'
                value = send_result
                calls.append('send')
            elif address == 0x4067b4:
                assert words[1:] == (handle, 0x42d8c0, 0x21, 0xf1, 1000)
                # Failed/short results can leave arbitrary bytes; helper must not copy.
                uc.mem_write(0x42d8c0, response)
                value = parser_result
                calls.append('parser')
            elif address == 0x4073a5:
                target, source, length = words[1:]
                assert (target, source, length) == (dest, 0x42d8c1, 61)
                uc.mem_write(target, bytes(uc.mem_read(source, length)))
                value = target
            uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
            uc.reg_write(UC_X86_REG_ESP, stack+(4 if address == 0x4073a5 else 4*(count+1)))
            uc.reg_write(UC_X86_REG_EIP, words[0])
        for va in [0x426d90, 0x40282c, 0x4067b4, 0x4073a5]:
            u.hook_add(UC_HOOK_CODE, hook, begin=va, end=va)
        u.reg_write(UC_X86_REG_ESP, sp)
        u.emu_start(0x402eba, stop, count=10000)
        assert u.reg_read(UC_X86_REG_EIP) == stop
        assert u.reg_read(UC_X86_REG_ESP) == sp+12
        result = u.reg_read(UC_X86_REG_EAX)
        admitted = parser_result == 62
        assert result == int(admitted)
        assert calls == ['send', 'parser']
        expected = b'\xa5'*4+(record if admitted else b'\xa5'*61)+b'\xa5'*4
        assert bytes(u.mem_read(dest-4, 69)) == expected
        rows.append(dict(stub_send_result=send_result, stub_parser_result=parser_result,
                         result=result, copied_bytes=61 if admitted else 0,
                         destination_guards_intact=True, matches=True))
print(json.dumps(dict(artifact='IAWMIUWriter_V0.01.exe', sha256=digest,
    synthetic_only=True, entry_va='0x402eba',
    hooks=['0x426d90', '0x40282c', '0x4067b4', '0x4073a5 imported memcpy'],
    original_copy_wrapper_executed='0x425fc0', results=rows), indent=2))
