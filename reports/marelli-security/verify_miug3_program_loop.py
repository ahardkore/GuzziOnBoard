"""Original MIUG3 local program scheduler; synthetic protocol/UI/OS results only."""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile
import pefile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP, UC_X86_REG_EAX
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools/IAWMIUG3Writer_V0.06.zip') as z:
    data = z.read('IAWMIUG3Writer_V0.06.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == '4774de85239504d021a0a9f934e6b04c9f679833f1798b1aa09f721dec2e3248'
pe = pefile.PE(data=data)
rows = []
for label, start, negotiated, fail in [
    ('normal', 0x1fff8, 127, None), ('capacity_ignored', 0x1fff8, 1, None),
    ('zero_setup', 0x1fff8, 0, None), ('negative_setup', 0x1fff8, -1, None),
    ('prefix_failure', 0x1fff8, 127, 'prefix'),
    ('first_data_failure', 0x1fff8, 127, 'block'),
    ('exit_failure', 0x7ff78, 127, 'exit'),
]:
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    sp, stop, handle, obj, source = 0x11ff000, 0x11fff00, 0x123, 0x1100000, 0x1001000
    u.mem_write(sp, struct.pack('<III', stop, handle, obj))
    u.mem_write(obj+0x49, struct.pack('<II', source, start))
    blocks, events, sleeps = [], [], []
    counts = {0x426800: 0, 0x416923: 5, 0x402f19: 4, 0x40282a: 4,
              0x40526e: 1, 0x414527: 1}
    def hook(uc, address, size, user):
        stack = uc.reg_read(UC_X86_REG_ESP)
        count = counts[address]
        words = struct.unpack('<'+'I'*(count+1), uc.mem_read(stack, 4*(count+1)))
        args, value = words[1:], 0
        if address == 0x402f19:
            assert args == (handle, 0xc20000, 3, 0x60000)
            events.append('download')
            value = negotiated
        elif address == 0x40282a:
            h, ptr, offset, count_bytes = args
            assert (h, ptr) == (handle, source)
            event = 'prefix' if not blocks else 'block'
            blocks.append([offset, count_bytes])
            value = int(fail != event)
        elif address == 0x40526e:
            assert args == (handle,)
            events.append('exit')
            value = int(fail != 'exit')
        elif address == 0x414527:
            sleeps.append(args[0])
        uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
        uc.reg_write(UC_X86_REG_ESP, stack+4*(count+1))
        uc.reg_write(UC_X86_REG_EIP, words[0])
    for va in counts:
        u.hook_add(UC_HOOK_CODE, hook, begin=va, end=va)
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x403028, stop, count=1000000)
    assert u.reg_read(UC_X86_REG_EIP) == stop
    assert u.reg_read(UC_X86_REG_ESP) == sp+12
    result = u.reg_read(UC_X86_REG_EAX)
    assert result == int(negotiated > 0 and fail is None)
    assert events == ['download']+(['exit'] if negotiated > 0 else [])
    expected = []
    if negotiated > 0:
        expected.append([start, 8])
        if fail != 'prefix':
            offset = start+8
            while True:
                chunk = min(126, 0x80000-offset)
                expected.append([offset, chunk])
                if fail == 'block':
                    break
                offset += chunk
                if offset >= 0x7ffff:
                    break
    assert blocks == expected
    assert all(x == 50 for x in sleeps)
    rows.append(dict(case=label, synthetic_start=hex(start), stub_download_result=negotiated,
                     stub_failure=fail, calls=events, block_count=len(blocks),
                     first_block=blocks[0] if blocks else None, last_block=blocks[-1] if blocks else None,
                     bytes_attempted=sum(x[1] for x in blocks), sleep_50_count=len(sleeps),
                     result=result, matches=True))
print(json.dumps(dict(artifact='IAWMIUG3Writer_V0.06.exe', sha256=digest,
                     entry_va='0x403028', synthetic_only=True,
                     stubbed_callees=[hex(x) for x in counts], results=rows), indent=2))
