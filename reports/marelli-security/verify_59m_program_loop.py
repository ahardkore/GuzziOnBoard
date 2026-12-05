"""59M/type-1 original local write scheduler with all external callees stubbed."""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile
import pefile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP, UC_X86_REG_EAX
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools/IAW5xWriter_V0.24.zip') as z:
    data = z.read('IAW5xWriter_V0.24.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == '77207c5ad99454791718897b5554c4ba2db32bb40227d8854b41ce2725d1df16'
pe = pefile.PE(data=data)
rows = []
for label, length, negotiated, fail in [
    ('normal', 0x3c000, 129, None), ('remainder', 257, 129, None),
    ('zero_setup', 257, 0, None), ('negative_setup', 257, -1, None),
    ('first_block_failure', 257, 129, 'block'), ('exit_failure', 257, 129, 'exit'),
    ('negotiated_one_bounded', 257, 1, None),
    ('zero_source_length', 0, 129, None),
]:
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    sp, stop, handle, obj, source = 0x11ff000, 0x11fff00, 0x123, 0x1100000, 0x1001000
    u.mem_write(sp, struct.pack('<III', stop, handle, obj))
    u.mem_write(obj+0x49, struct.pack('<III', source, 0x4000, length))
    blocks, events = [], []
    counts = {0x426410: 0, 0x416516: 5, 0x4031cb: 4, 0x402737: 4, 0x4032da: 1}
    def hook(uc, address, size, user):
        stack = uc.reg_read(UC_X86_REG_ESP)
        count = counts[address]
        words = struct.unpack('<'+'I'*(count+1), uc.mem_read(stack, 4*(count+1)))
        args, value = words[1:], 0
        if address == 0x4031cb:
            assert args == (handle, 0x4000, 3, 0x3c000)
            events.append('download')
            value = negotiated
        elif address == 0x402737:
            h, ptr, offset, count_bytes = args
            assert (h, ptr) == (handle, source)
            blocks.append([offset, count_bytes])
            if negotiated == 1 and len(blocks) == 3:
                uc.emu_stop()
                return
            value = int(fail != 'block')
        elif address == 0x4032da:
            assert args == (handle,)
            events.append('exit')
            value = int(fail != 'exit')
        uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
        uc.reg_write(UC_X86_REG_ESP, stack+4*(count+1))
        uc.reg_write(UC_X86_REG_EIP, words[0])
    for va in counts:
        u.hook_add(UC_HOOK_CODE, hook, begin=va, end=va)
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x40253f, stop, count=1000000)
    bounded = negotiated == 1
    if bounded:
        assert blocks == [[0x4000, 0]]*3
        assert events == ['download']
        assert u.reg_read(UC_X86_REG_EIP) == 0x402737
        result = None
    else:
        assert u.reg_read(UC_X86_REG_EIP) == stop
        assert u.reg_read(UC_X86_REG_ESP) == sp+12
        result = u.reg_read(UC_X86_REG_EAX)
        assert result == int(negotiated > 0 and fail is None)
        assert events == ['download']+(['exit'] if negotiated > 0 else [])
        expected = []
        offset, chunk = 0x4000, negotiated-1
        if negotiated > 0:
            while True:
                if 0x4000+length-offset < negotiated:
                    chunk = 0x4000+length-offset
                expected.append([offset, chunk])
                if fail == 'block':
                    break
                offset += chunk
                if offset >= 0x4000+length:
                    break
        assert blocks == expected
    rows.append(dict(case=label, synthetic_source_length=length,
                     stub_download_result=negotiated, stub_failure=fail,
                     calls=events, block_count=len(blocks), first_block=blocks[0] if blocks else None,
                     last_block=blocks[-1] if blocks else None,
                     bytes_attempted=sum(x[1] for x in blocks), bounded_stop=bounded,
                     result=result, matches=True))
print(json.dumps(dict(artifact='IAW5xWriter_V0.24.exe', sha256=digest,
                     entry_va='0x40253f', synthetic_only=True,
                     stubbed_callees=[hex(x) for x in counts], results=rows), indent=2))
