"""Original 15x handshake with synthetic clock, byte queue and API stubs."""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile
import pefile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP, UC_X86_REG_EAX, UC_X86_REG_EDX
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools/IAW15xWriter_V0.27.zip') as z:
    data = z.read('IAW15xWriter_V0.27.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == '69efcb0fd137931e660fd378a3c568a2cf668b14a9af6521c274ed13f521c022'
pe = pefile.PE(data=data)
expected_imports = {0x429f70: 'Sleep', 0x429f74: 'QueryPerformanceFrequency',
                    0x429f78: 'QueryPerformanceCounter', 0x429f7c: 'GetTickCount',
                    0x42a25c: 'timeBeginPeriod'}
found = {i.address: i.name.decode() for d in pe.DIRECTORY_ENTRY_IMPORT for i in d.imports
         if i.address in expected_imports}
assert found == expected_imports
cases = [
    ('immediate_55', [0x55], [100], 1, False),
    ('echo_then_55', [0x80, 0x55], [100], 1, False),
    ('noise_then_55', [0x12, 0x80, 0x55], [100], 1, False),
    ('send_zero_still_accepts', [0x55], [100], 0, False),
    ('empty_timeout', [], [100, 20101], 1, False),
    ('deadline_equality_retries', [], [100, 20100, 20101], 1, False),
    ('continuous_noise_bounded', [0x12]*16, [100], 1, True),
    ('continuous_echo_bounded', [0x80]*16, [100], 1, True),
]
rows = []
counts = {0x41220f: 0, 0x4086af: 3, 0x4121ee: 1,
          0x4086e8: 1, 0x408722: 3, 0x4146c3: 5}
for label, stream, times, send_result, bounded in cases:
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    sp, handle = 0x11ff000, 0x123
    u.mem_write(sp+4, struct.pack('<I', handle))
    queue = list(stream)
    sends, reads, sleeps, clock_values, displays = [], [], [], [], []
    def hook(uc, address, size, user):
        if address in (0x402753, 0x40314d):
            uc.emu_stop()
            return
        stack = uc.reg_read(UC_X86_REG_ESP)
        count = counts[address]
        words = struct.unpack('<'+'I'*(count+1), uc.mem_read(stack, 4*(count+1)))
        args, value = words[1:], 0
        if address == 0x41220f:
            assert len(clock_values) < len(times), 'unexpected extra clock request'
            value = times[len(clock_values)]
            clock_values.append(value)
            uc.reg_write(UC_X86_REG_EDX, 0)
        elif address == 0x4086af:
            h, ptr, length = args
            assert (h, length) == (handle, 1)
            assert bytes(uc.mem_read(ptr, 1)) == b'\x80'
            sends.append('80')
            value = send_result
        elif address == 0x4121ee:
            assert args == (50,)
            sleeps.append(50)
        elif address == 0x4086e8:
            assert args == (handle,)
            if bounded and not queue:
                uc.emu_stop()
                return
            value = len(queue)
        elif address == 0x408722:
            h, ptr, length = args
            assert (h, length) == (handle, 1)
            value = queue.pop(0)
            reads.append(value)
            uc.mem_write(ptr, bytes([value]))
            value = 1
        elif address == 0x4146c3:
            displays.append(list(args))
        uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
        uc.reg_write(UC_X86_REG_ESP, stack+4*(count+1))
        uc.reg_write(UC_X86_REG_EIP, words[0])
    for va in [*counts, 0x402753, 0x40314d]:
        u.hook_add(UC_HOOK_CODE, hook, begin=va, end=va)
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x402663, 0x11fff00, count=100000)
    target = 0x4086e8 if bounded else (0x402753 if 0x55 in stream else 0x40314d)
    assert u.reg_read(UC_X86_REG_EIP) == target
    assert clock_values == times
    assert reads == stream
    expected_sends = 2 if label == 'deadline_equality_retries' else 1
    assert len(sends) == expected_sends
    assert sleeps == [50]*expected_sends
    # Bounded stop is inside queue helper with one argument plus return address.
    assert u.reg_read(UC_X86_REG_ESP) == sp-(8 if bounded else 0)
    rows.append(dict(case=label, synthetic_bytes=bytes(stream).hex(),
                     synthetic_clock_values=clock_values, stub_send_result=send_result,
                     sends=sends, read_count=len(reads), sleeps=sleeps,
                     progress_display_count=len(displays), stop_va=hex(target),
                     bounded_stop=bounded, handshake_accepted=target == 0x402753, matches=True))
print(json.dumps(dict(artifact='IAW15xWriter_V0.27.exe', sha256=digest,
    entry_va='0x402663', synthetic_only=True,
    checked_imports={hex(k): v for k, v in sorted(found.items())}, stubbed_callees=[hex(x) for x in counts],
    results=rows), indent=2))
