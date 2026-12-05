"""Original 59M/5x session/final helpers plus parser, synthetic wire/clock only."""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile
import pefile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP, UC_X86_REG_EAX, UC_X86_REG_EDX
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools/IAW5xWriter_V0.24.zip') as z:
    data = z.read('IAW5xWriter_V0.24.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == '77207c5ad99454791718897b5554c4ba2db32bb40227d8854b41ce2725d1df16'
pe = pefile.PE(data=data)
def frame(body):
    return body+bytes([sum(body)&255])
helpers = [
    ('session', 0x4044eb, bytes.fromhex('108503'), [], 0, 1000),
    ('range_check', 0x404576, bytes.fromhex('310100400003ffff1234'), [0x1234, 0x4000, 0x3ffff], 1, 5000),
    ('final_poll', 0x406453, bytes.fromhex('3301'), [], 0, 1000),
    ('cleanup20', 0x404841, bytes.fromhex('20'), [], 0, 1000),
    ('cleanup82', 0x404083, bytes.fromhex('82'), [], 0, 1000),
]
counts = {0x426410: 0, 0x4054b6: 7, 0x40a92d: 1, 0x40a967: 3,
          0x414256: 0, 0x414235: 1}
rows = []
for name, entry, request, extra_args, flag, budget in helpers:
    modes = ['one_zero', 'one_ff', 'no_data', 'two_data', 'negative', 'bad_checksum', 'timeout', 'tx_zero']
    if name == 'final_poll':
        modes.append('success_on_attempt50')
    for mode in modes:
        u = Uc(UC_ARCH_X86, UC_MODE_32)
        u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
        u.mem_write(0x400000, pe.get_memory_mapped_image())
        u.mem_map(0x1000000, 0x200000)
        sp, stop, handle = 0x11ff000, 0x11fff00, 0x123
        args = [handle]+extra_args
        u.mem_write(sp, struct.pack('<'+'I'*(1+len(args)), stop, *args))
        queue, sends, responses, ticks, sleeps, parser_entries = bytearray(), [], [], [], [], []
        def hook(uc, address, size, user):
            stack = uc.reg_read(UC_X86_REG_ESP)
            if address == 0x404c25:
                ret, h, ptr, service, tester, timeout = struct.unpack('<6I', uc.mem_read(stack, 24))
                assert (h, ptr, service, tester, timeout) == (handle, 0x42d6ac, request[0], 0xf1, budget)
                parser_entries.append(service)
                return  # Original parser runs, including original output setter.
            narg = counts[address]
            words = struct.unpack('<'+'I'*(narg+1), uc.mem_read(stack, 4*(narg+1)))
            a, value = words[1:], 0
            if address == 0x4054b6:
                h, target, ptr, n, tester, actual_flag, kind = a
                assert (h, target, ptr, n, tester, actual_flag, kind) == (handle, 2, 0x42d56c, len(request), 0xf1, flag, 3)
                assert bytes(uc.mem_read(ptr, n)) == request and not queue
                sends.append(request.hex())
                effective_mode = mode
                if mode == 'success_on_attempt50':
                    effective_mode = 'no_data' if len(sends) < 50 else 'one_zero'
                if effective_mode == 'timeout':
                    response = b''
                elif effective_mode == 'negative':
                    response = frame(bytes([3, 0x7f, request[0], 0x78]))
                else:
                    count = 0 if effective_mode == 'no_data' else (2 if effective_mode == 'two_data' else 1)
                    body = bytes([count+1, request[0]+0x40])+bytes([0xff if effective_mode == 'one_ff' else 0])*count
                    response = frame(body)
                    if effective_mode == 'bad_checksum':
                        response = response[:-1]+bytes([response[-1]^1])
                responses.append(response.hex())
                queue.extend(response)
                value = 0 if mode == 'tx_zero' else 1
            elif address == 0x40a92d:
                assert a == (handle,)
                value = int(bool(queue))
            elif address == 0x40a967:
                h, ptr, n = a
                assert (h, n) == (handle, 1) and queue
                uc.mem_write(ptr, bytes(queue[:1]))
                del queue[:1]
                value = 1
            elif address == 0x414256:
                value = len(ticks)*100
                ticks.append(value)
                uc.reg_write(UC_X86_REG_EDX, 0)
            elif address == 0x414235:
                sleeps.append(a[0])
            uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
            uc.reg_write(UC_X86_REG_ESP, stack+4*(narg+1))
            uc.reg_write(UC_X86_REG_EIP, words[0])
        for va in [*counts, 0x404c25]:
            u.hook_add(UC_HOOK_CODE, hook, begin=va, end=va)
        u.reg_write(UC_X86_REG_ESP, sp)
        u.emu_start(entry, stop, count=3000000)
        success = mode in ('one_zero', 'one_ff', 'tx_zero', 'success_on_attempt50')
        assert u.reg_read(UC_X86_REG_EIP) == stop
        assert u.reg_read(UC_X86_REG_ESP) == sp+4*(1+len(args))
        assert u.reg_read(UC_X86_REG_EAX) == int(success), (name, mode)
        expected_attempts = 50 if name == 'final_poll' and (not success or mode == 'success_on_attempt50') else 1
        assert len(sends) == len(parser_entries) == expected_attempts and not queue
        assert sleeps.count(2000) == (expected_attempts if name == 'final_poll' else 0)
        assert all(x in (1, 2000) for x in sleeps)
        rows.append(dict(helper=name, entry_va=hex(entry), mode=mode, request=request.hex(),
                         result=u.reg_read(UC_X86_REG_EAX), attempts=len(sends), parser_budget=budget,
                         first_response=responses[0], last_response=responses[-1],
                         sleep_2000_count=sleeps.count(2000), parser_sleep_1_count=sleeps.count(1),
                         request_stream_sha256=hashlib.sha256(bytes.fromhex(''.join(sends))).hexdigest(),
                         response_stream_sha256=hashlib.sha256(bytes.fromhex(''.join(responses))).hexdigest(),
                         matches=True))
print(json.dumps(dict(artifact='IAW5xWriter_V0.24.exe', sha256=digest, synthetic_only=True,
                     stubbed_callees=[hex(x) for x in counts], cases=rows), indent=2))
