"""Original 5x writer security flow; synthetic queues, key oracle reused, no ECU I/O.
Two UI-only string/log instruction spans are explicitly skipped at boundaries.
"""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile
import pefile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP, UC_X86_REG_EAX, UC_X86_REG_EDX
from seed_key import five_x_key_from_seed
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools/IAW5xWriter_V0.24.zip') as z:
    data = z.read('IAW5xWriter_V0.24.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == '77207c5ad99454791718897b5554c4ba2db32bb40227d8854b41ce2725d1df16'
pe = pefile.PE(data=data)
def frame(body):
    return body+bytes([sum(body)&255])
cases = ['normal', 'two_seed_failures_then_success', 'ten_seed_failures',
         'seed_bad_checksum', 'seed_negative', 'key_failure_then_success',
         'key_failures_bounded', 'key_eleven_failures_then_success', 'key_failure_then_nine_seed_failures',
         'unvalidated_seed_selector', 'unvalidated_key_selector']
counts = {0x426410: 0, 0x4177d9: 5, 0x41792c: 1, 0x4054b6: 7,
          0x40a92d: 1, 0x40a967: 3, 0x414256: 0, 0x414235: 1}
rows = []
for label in cases:
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    sp, stop, handle = 0x11ff000, 0x11fff00, 0x123
    u.mem_write(sp, struct.pack('<II', stop, handle))
    queue, sends, responses, ticks, sleeps, allocations, frees = bytearray(), [], [], [], [], [], []
    seed_calls, key_calls, counter_observations, key_checks, skipped_logs = [], [], [], [], []
    seed = bytes.fromhex('12345678')
    expected_key = five_x_key_from_seed(seed)
    def hook(uc, address, size, user):
        stack = uc.reg_read(UC_X86_REG_ESP)
        if address in (0x4020cb, 0x402228):
            assert stack == sp-0x20
            skipped_logs.append(hex(address))
            uc.reg_write(UC_X86_REG_EIP, 0x402219 if address == 0x4020cb else 0x402376)
            return
        if address == 0x4067f9:
            ret, h, selector, ref = struct.unpack('<4I', uc.mem_read(stack, 16))
            assert (ret, h, selector) == (0x4020c3, handle, 1)
            counter = struct.unpack('<I', uc.mem_read(sp-0x1c, 4))[0]
            counter_observations.append(counter)
            if label == 'key_failures_bounded' and len(seed_calls) == 12:
                uc.emu_stop()
                return
            seed_calls.append(ref)
            return
        if address == 0x404b2f:
            ret, seed_ref, key_ref = struct.unpack('<3I', uc.mem_read(stack, 12))
            assert ret == 0x402228
            inp = struct.unpack('<I', uc.mem_read(seed_ref, 4))[0]
            assert struct.unpack('<4I', uc.mem_read(inp, 16)) == tuple(seed)
            key_checks.append(key_ref)
            return  # Recovered original key arithmetic executes, not rederived.
        if address == 0x4029fc:
            ret, h, selector, ref = struct.unpack('<4I', uc.mem_read(stack, 16))
            assert (ret, h, selector) == (0x402394, handle, 2)
            ptr = struct.unpack('<I', uc.mem_read(ref, 4))[0]
            assert bytes(struct.unpack('<4I', uc.mem_read(ptr, 16))) == expected_key
            key_calls.append(ref)
            return
        narg = counts[address]
        words = struct.unpack('<'+'I'*(narg+1), uc.mem_read(stack, 4*(narg+1)))
        a, value = words[1:], uc.reg_read(UC_X86_REG_EAX)
        if address == 0x4177d9:
            assert a[:4] == (4, 4, 0x15, 0)
            ptr = 0x1101000+len(allocations)*0x100
            uc.mem_write(ptr, b'\xa5'*16)
            uc.mem_write(a[4], struct.pack('<I', ptr))
            allocations.append(ptr)
            value = 0
        elif address == 0x41792c:
            assert a[0] in allocations and a[0] not in frees
            frees.append(a[0])
        elif address == 0x4054b6:
            h, target, ptr, n, tester, flag, mode = a
            assert (h, target, ptr, tester, flag, mode) == (handle, 2, 0x42d56c, 1, 0, 3)
            assert not queue
            packet = bytes(uc.mem_read(ptr, n))
            if packet == bytes.fromhex('2701'):
                attempt = len(seed_calls)
                fail = label in ('ten_seed_failures', 'seed_bad_checksum', 'seed_negative')
                fail |= label == 'two_seed_failures_then_success' and attempt <= 2
                fail |= label == 'key_failure_then_nine_seed_failures' and attempt > 1
                if label == 'seed_negative':
                    body = bytes.fromhex('037f2737')
                elif fail and label != 'seed_bad_checksum':
                    body = bytes.fromhex('0167')
                else:
                    body = bytes([6, 0x67, 0xff if label == 'unvalidated_seed_selector' else 1])+seed
                response = frame(body)
                if label == 'seed_bad_checksum':
                    response = response[:-1]+bytes([response[-1]^1])
            else:
                assert packet == b'\x27\x02'+expected_key
                fail = label in ('key_failures_bounded', 'key_failure_then_nine_seed_failures')
                fail |= label == 'key_failure_then_success' and len(key_calls) == 1
                fail |= label == 'key_eleven_failures_then_success' and len(key_calls) <= 11
                body = bytes([3, 0x67, 0xff if label == 'unvalidated_key_selector' else 2, 0x35 if fail else 0x34])
                response = frame(body)
            sends.append(packet.hex())
            responses.append(response.hex())
            queue.extend(response)
            value = 1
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
            value = 0
        uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
        uc.reg_write(UC_X86_REG_ESP, stack+4*(narg+1))
        uc.reg_write(UC_X86_REG_EIP, words[0])
    for va in [*counts, 0x4020cb, 0x402228, 0x4067f9, 0x404b2f, 0x4029fc]:
        u.hook_add(UC_HOOK_CODE, hook, begin=va, end=va)
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x40205c, stop, count=3000000)
    bounded = label == 'key_failures_bounded'
    assert not queue and len(key_checks) == len(key_calls)
    if bounded:
        assert u.reg_read(UC_X86_REG_EIP) == 0x4067f9
        assert len(seed_calls) == len(key_calls) == 12
        assert not frees and sleeps.count(1500) == 12
        result = None
    else:
        assert u.reg_read(UC_X86_REG_EIP) == stop
        assert u.reg_read(UC_X86_REG_ESP) == sp+8
        result = u.reg_read(UC_X86_REG_EAX)
        failure = label in ('ten_seed_failures', 'seed_bad_checksum', 'seed_negative', 'key_failure_then_nine_seed_failures')
        assert result == int(not failure)
        assert frees == allocations and len(frees) == 2
        if label in ('ten_seed_failures', 'seed_bad_checksum', 'seed_negative'):
            assert len(seed_calls) == 10 and not key_calls and sleeps.count(1500) == 10
        elif label == 'key_failure_then_nine_seed_failures':
            assert len(seed_calls) == 10 and len(key_calls) == 1 and sleeps.count(1500) == 10
        else:
            expected_seeds = 3 if label == 'two_seed_failures_then_success' else (2 if label == 'key_failure_then_success' else (12 if label == 'key_eleven_failures_then_success' else 1))
            assert len(seed_calls) == expected_seeds
            assert sleeps.count(1500) == expected_seeds-1
    if bounded:
        assert counter_observations == [10]+[9]*12
    elif label == 'key_eleven_failures_then_success':
        assert counter_observations == [10]+[9]*11
    else:
        assert counter_observations == list(range(10, 10-len(seed_calls), -1))
    assert sleeps.count(100) == len(key_calls)
    assert len(skipped_logs) == 2*len(key_calls)
    rows.append(dict(case=label, bounded_stop=bounded, result=result, seed_requests=len(seed_calls),
                     key_requests=len(key_calls), original_key_calls=len(key_checks),
                     counter_at_seed_entries=counter_observations, sleep_100_count=sleeps.count(100),
                     sleep_1500_count=sleeps.count(1500), parser_sleep_1_count=sleeps.count(1),
                     allocated_arrays=len(allocations), freed_arrays=len(frees),
                     synthetic_seed=seed.hex(), synthetic_key=expected_key.hex(),
                     request_payloads=sends, response_fixtures=responses, skipped_log_entries=skipped_logs,
                     matches=True))
print(json.dumps(dict(artifact='IAW5xWriter_V0.24.exe', sha256=digest, synthetic_only=True,
                     entry_va='0x40205c', stubbed_callees=[hex(x) for x in counts],
                     skipped_ui_spans=['0x4020cb..0x402219', '0x402228..0x402376'], cases=rows), indent=2))
