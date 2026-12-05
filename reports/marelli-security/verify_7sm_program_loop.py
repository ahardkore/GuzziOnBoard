"""Original 7SM local program routine with every protocol/UI/OS callee stubbed."""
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
cases = [
    ('normal', 0x6000, 128, None), ('remainder', 0xaff00, 100, None),
    ('last_two_one_byte_chunks', 0xafffe, 1, None),
    ('last_two_two_byte_chunk', 0xafffe, 2, None),
    ('setup_zero', 0x6000, 0, None), ('setup_negative', 0x6000, -1, None),
    ('erase_fail', 0x6000, 128, 'erase'), ('prelude_fail', 0x6000, 128, 'prelude'),
    ('first_block_fail', 0x6000, 128, 'block'),
    ('exit_fail', 0xaff80, 128, 'exit'), ('final_status_fail', 0xaff80, 128, 'final'),
]
rows = []
counts = {0x427f80: 0, 0x404551: 4, 0x41566d: 1, 0x408008: 0,
          0x417a5d: 4, 0x4085cc: 1, 0x404b8c: 2, 0x4053e4: 1,
          0x417a77: 5, 0x404820: 1, 0x4029e1: 4, 0x406a27: 1, 0x404f4f: 2}
for label, start, negotiated, fail in cases:
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    sp, stop, handle, obj, source = 0x11ff000, 0x11fff00, 0x123, 0x1100000, 0x1001000
    u.mem_write(sp, struct.pack('<III', stop, handle, obj))
    u.mem_write(obj+0x5b, struct.pack('<I', start))
    u.mem_write(obj+0x4f, struct.pack('<I', source))
    events, blocks, sleeps = [], [], []
    def hook(uc, address, size, user):
        stack = uc.reg_read(UC_X86_REG_ESP)
        count = counts[address]
        words = struct.unpack('<'+'I'*(count+1), uc.mem_read(stack, 4*(count+1)))
        args = words[1:]
        value = 0
        if address == 0x404551:
            assert args == (handle, 0x6000, 1, 0xaa000)
            value = negotiated
            events.append('download')
        elif address in (0x404b8c, 0x404f4f):
            assert args == (handle, obj)
            event = 'erase' if address == 0x404b8c else 'final'
            events.append(event)
            value = int(fail != event)
        elif address in (0x404820, 0x406a27):
            assert args == (handle,)
            event = 'prelude' if address == 0x404820 else 'exit'
            events.append(event)
            value = int(fail != event)
        elif address == 0x4029e1:
            h, ptr, offset, length = args
            assert (h, ptr) == (handle, source)
            assert 0 < length <= negotiated
            assert offset+length <= 0xb0000
            blocks.append([offset, length])
            value = int(fail != 'block')
        elif address == 0x41566d:
            sleeps.append(args[0])
        uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
        uc.reg_write(UC_X86_REG_ESP, stack+4*(count+1))
        uc.reg_write(UC_X86_REG_EIP, words[0])
    for va in counts:
        u.hook_add(UC_HOOK_CODE, hook, begin=va, end=va)
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x406aa6, stop, count=3000000)
    assert u.reg_read(UC_X86_REG_EIP) == stop
    assert u.reg_read(UC_X86_REG_ESP) == sp+12
    result = u.reg_read(UC_X86_REG_EAX)
    assert result == int(negotiated > 0 and fail is None)
    expected_events = ['download']
    if negotiated > 0:
        expected_events.append('erase')
        if fail != 'erase':
            expected_events.append('prelude')
            if fail != 'prelude':
                expected_events.append('exit')
                if fail not in ('exit', 'block'):
                    expected_events.append('final')
    assert events == expected_events, (label, events)
    expected_blocks = []
    offset = start
    if negotiated > 0 and fail not in ('erase', 'prelude'):
        while True:
            length = min(negotiated, 0xb0000-offset)
            expected_blocks.append([offset, length])
            if fail == 'block':
                break
            offset += length
            if offset >= 0xaffff:
                break
    assert blocks == expected_blocks
    assert sleeps == ([] if negotiated <= 0 else [50]+[50]*len(blocks)+([100] if 'final' in events else []))
    rows.append(dict(case=label, synthetic_start_offset=hex(start), stub_download_result=negotiated,
                     stub_failure=fail, calls=events, block_count=len(blocks),
                     first_block=blocks[0] if blocks else None, last_block=blocks[-1] if blocks else None,
                     bytes_attempted=sum(x[1] for x in blocks), result=result, matches=True))
print(json.dumps(dict(artifact='IAW7SMWriter_V0.08.exe', sha256=digest,
                     entry_va='0x406aa6', synthetic_only=True,
                     stubbed_callees=[hex(x) for x in counts], results=rows), indent=2))
