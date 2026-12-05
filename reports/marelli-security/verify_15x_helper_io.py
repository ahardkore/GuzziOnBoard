"""Original 15x helper I/O boundaries. Synthetic queues/counts only; no ECU APIs."""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile
import pefile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP, UC_X86_REG_EAX
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools/IAW15xWriter_V0.27.zip') as z:
    data = z.read('IAW15xWriter_V0.27.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == '69efcb0fd137931e660fd378a3c568a2cf668b14a9af6521c274ed13f521c022'
pe = pefile.PE(data=data)
def frame(payload):
    return bytes([len(payload)+2])+payload+struct.pack('>H', sum(payload)&65535)
# Existing packet/checksum vocabulary reused; no algorithm rederivation.
helpers = [
    ('setup', 0x40344a, bytes.fromhex('03000000'), b'\x0d', 500, 1),
    ('range', 0x403b49, bytes.fromhex('0771fa00ffff0369'), b'\x8e\x56\x78', 62, 0x5678),
    ('status', 0x4020b0, bytes.fromhex('03300030'), b'\xcf\x01\x20', 50, 0x120),
    ('command', 0x401fde, bytes.fromhex('0472040076'), b'\x09', 200, 1),
    ('finish', 0x4042d4, bytes.fromhex('03050005'), b'\x09', 200, 1),
]
counts = {0x423eb0: 0, 0x4156d8: 5, 0x41582b: 1,
          0x4086af: 3, 0x4086e8: 1, 0x408722: 3, 0x4121ee: 1}
rows = []
for name, entry, request, payload, budget, normal_result in helpers:
    for mode in ('normal', 'send_zero', 'read_zero', 'response_timeout', 'no_echo', 'short_echo'):
        u = Uc(UC_ARCH_X86, UC_MODE_32)
        u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
        u.mem_write(0x400000, pe.get_memory_mapped_image())
        u.mem_map(0x1000000, 0x200000)
        sp, stop, scratch, handle = 0x11ff000, 0x11fff00, 0x1001000, 0x123
        args = [handle, 0xfa00, 0xffff] if name == 'range' else [handle]
        u.mem_write(sp, struct.pack('<'+'I'*(1+len(args)), stop, *args))
        echo, queue = bytearray(), bytearray()
        sends, reads, sleeps, parser_calls, frees, echo_polls = [], [], [], [], [], []
        def hook(uc, address, size, user):
            stack = uc.reg_read(UC_X86_REG_ESP)
            if address == 0x4022d3:
                a = struct.unpack('<4I', uc.mem_read(stack, 16))
                assert a[1:] == (handle, scratch, budget), (name, a)
                parser_calls.append(budget)
                return  # Original parser executes, including its empty-queue loop.
            narg = counts[address]
            words = struct.unpack('<'+'I'*(narg+1), uc.mem_read(stack, 4*(narg+1)))
            a, value = words[1:], uc.reg_read(UC_X86_REG_EAX)
            if address == 0x4156d8:
                assert a[:4] == (1, 0x11, 0x18, 0)
                uc.mem_write(a[4], struct.pack('<I', scratch))
                uc.mem_write(scratch, b'\xa5'*512)
                value = 0
            elif address == 0x41582b:
                assert a == (scratch,)
                frees.append(scratch)
            elif address == 0x4086af:
                h, ptr, n = a
                packet = bytes(uc.mem_read(ptr, n))
                assert (h, ptr, packet) == (handle, scratch, request), (name, packet.hex())
                sends.append(packet.hex())
                if mode == 'short_echo':
                    echo.extend(packet[:-1])
                elif mode != 'no_echo':
                    echo.extend(packet)
                if mode not in ('response_timeout', 'no_echo', 'short_echo'):
                    queue.extend(frame(payload))
                value = 0 if mode == 'send_zero' else n
            elif address == 0x4086e8:
                assert a == (handle,)
                if mode in ('no_echo', 'short_echo'):
                    echo_polls.append(len(echo))
                    if len(echo_polls) == 16:
                        uc.emu_stop()
                        return
                value = len(echo) if echo else len(queue)
            elif address == 0x408722:
                h, ptr, n = a
                assert h == handle
                stream = echo if echo else queue
                assert len(stream) >= n
                uc.mem_write(ptr, bytes(stream[:n]))
                del stream[:n]
                reads.append(n)
                # Bytes supplied despite count0: tests count checking, not real API fidelity.
                value = 0 if mode == 'read_zero' else n
            elif address == 0x4121ee:
                assert a == (1,)
                sleeps.append(1)
                value = 0
            uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
            uc.reg_write(UC_X86_REG_ESP, stack+4*(narg+1))
            uc.reg_write(UC_X86_REG_EIP, words[0])
        for va in [*counts, 0x4022d3]:
            u.hook_add(UC_HOOK_CODE, hook, begin=va, end=va)
        u.reg_write(UC_X86_REG_ESP, sp)
        u.emu_start(entry, stop, count=2000000)
        bounded = mode in ('no_echo', 'short_echo')
        result = u.reg_read(UC_X86_REG_EAX)
        result = result-(1 << 32) if result & 0x80000000 else result
        assert sends == [request.hex()]
        if bounded:
            assert u.reg_read(UC_X86_REG_EIP) == 0x4086e8
            assert len(echo_polls) == 16 and len(set(echo_polls)) == 1
            assert echo_polls[0] == (0 if mode == 'no_echo' else len(request)-1)
            assert not reads and not sleeps and not parser_calls and not frees
        else:
            assert u.reg_read(UC_X86_REG_EIP) == stop
            assert u.reg_read(UC_X86_REG_ESP) == sp+4*(1+len(args))
            assert len(frees) == 1
            expected = normal_result
            if mode == 'send_zero' and name == 'finish':
                expected = -1
                assert not parser_calls and not reads and not sleeps
                assert bytes(echo) == request and bytes(queue) == frame(payload)
            else:
                assert parser_calls == [budget]
                assert not echo and not queue
                if mode == 'response_timeout':
                    expected = 1 if name == 'finish' else -1
                    assert reads == [len(request)] and len(sleeps) == budget
                else:
                    assert reads[0] == len(request) and sum(reads[1:]) == len(frame(payload))
                    assert not sleeps
            assert result == expected, (name, mode, result, expected)
        rows.append(dict(helper=name, entry_va=hex(entry), mode=mode, request=request.hex(),
                         result=None if bounded else result, bounded_stop=bounded,
                         echo_poll_observations=echo_polls, read_lengths=reads,
                         parser_budgets=parser_calls, sleep_1_count=len(sleeps),
                         scratch_free_count=len(frees), matches=True))
print(json.dumps(dict(artifact='IAW15xWriter_V0.27.exe', sha256=digest,
                     synthetic_only=True, echo_poll_bound=16,
                     stubbed_callees=[hex(x) for x in counts], cases=rows), indent=2))
