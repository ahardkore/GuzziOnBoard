"""15x original enclosing callback integration. Synthetic object/API/query inputs.
No PE startup, real transport, OS API, file preparation or ECU operation runs.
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
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools/IAW15xWriter_V0.27.zip') as z:
    data = z.read('IAW15xWriter_V0.27.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == '69efcb0fd137931e660fd378a3c568a2cf668b14a9af6521c274ed13f521c022'
pe = pefile.PE(data=data)
def frame(payload):
    return bytes([len(payload)+2])+payload+struct.pack('>H', sum(payload)&65535)
cases = [
    ('success', [0x1234], 'ok', True),
    ('final_mismatch_then_success', [0x1235, 0x1234], 'ok', True),
    ('three_final_mismatches', [0x1235]*3, 'ok', True),
    ('five_block_negatives', [], 'negative', True),
    ('connection_failure', [], 'ok', False),
    ('command_failure_bounded', [], 'command_failure', True),
]
counts = {0x423eb0: 0, 0x41220f: 0, 0x40875b: 9, 0x40864e: 1,
          0x40344a: 1, 0x403b49: 3, 0x4020b0: 1, 0x401fde: 1, 0x4042d4: 1,
          0x423d10: 0, 0x423e10: 1, 0x423d50: 2, 0x423f10: 1,
          0x422b40: 3, 0x422d80: 3, 0x405052: 0, 0x4050b0: 1,
          0x4146c3: 5, 0x40351e: 1, 0x405008: 0, 0x414691: 3,
          0x4146a9: 4, 0x4055b0: 1, 0x4086af: 3, 0x4086e8: 1,
          0x408722: 3, 0x4121ee: 1, 0x4230f0: 3}
rows = []
for label, final_sums, reply_kind, connected in cases:
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    sp, stop, out, source, obj, handle = 0x11ff000, 0x11fff00, 0x1101000, 0x1001000, 0x1100000, 0x123
    image = bytes(range(256))*256
    u.mem_write(source, image)
    u.mem_write(out, b'\xa5'*512)
    u.mem_write(0x42b51c, struct.pack('<I', out))
    u.mem_write(sp, struct.pack('<II', stop, obj))
    u.mem_write(obj+4, struct.pack('<I', source))
    u.mem_write(obj+0xc, struct.pack('<I', 0x4000))
    u.mem_write(obj+0x10, struct.pack('<HH', 0x1234, 0x5678))
    echo, queue, attempts, events, sleeps, returns = bytearray(), bytearray(), [], [], [], []
    sum_calls, handshakes = [], []
    def hook(uc, address, size, user):
        stack = uc.reg_read(UC_X86_REG_ESP)
        if address == 0x404156:
            ret, h, ptr, offset, n = struct.unpack('<5I', uc.mem_read(stack, 20))
            assert (ret, h, ptr) == (0x402a67, handle, source)
            assert n == 128-(offset & 127)
            attempts.append([offset, n])
            return
        if address == 0x402a67:
            rc = uc.reg_read(UC_X86_REG_EAX)
            rc = rc-(1 << 32) if rc & 0x80000000 else rc
            assert rc == (1 if reply_kind == 'ok' else -2)
            returns.append(rc)
            return
        count = counts[address]
        words = struct.unpack('<'+'I'*(count+1), uc.mem_read(stack, 4*(count+1)))
        a, value = words[1:], uc.reg_read(UC_X86_REG_EAX)
        if address == 0x40875b:
            assert a[0] == 0xffffffff and a[2] == 0x4b00
            events.append('connect')
            value = handle if connected else 0
        elif address == 0x41220f:
            value = 100
            uc.reg_write(UC_X86_REG_EDX, 0)
        elif address == 0x40344a:
            assert a == (handle,)
            events.append('setup')
            value = 1
        elif address == 0x403b49:
            assert a[0] == handle
            if a[1:] == (0xfa00, 0xffff):
                value = 0x5678
                events.append('admission_sum')
            else:
                assert a[1:] == (0x4000, 0xbfff)
                assert len(sum_calls) < len(final_sums)
                value = final_sums[len(sum_calls)]
                sum_calls.append(value)
                events.append('final_sum')
        elif address in (0x4020b0, 0x401fde, 0x4042d4):
            assert a == (handle,)
            if address == 0x401fde and reply_kind == 'command_failure' and events.count('command') == 3:
                uc.emu_stop()
                return
            events.append({0x4020b0: 'status', 0x401fde: 'command', 0x4042d4: 'finish'}[address])
            value = 0x120 if address == 0x4020b0 else (0 if address == 0x401fde and reply_kind == 'command_failure' else 1)
        elif address == 0x4230f0:
            src, dest, n = a
            offset, length = attempts[-1]
            assert (src, dest, n) == (source+offset, out+6, length)
            uc.mem_write(dest, bytes(uc.mem_read(src, n)))
        elif address == 0x4086af:
            h, ptr, n = a
            assert h == handle
            packet = bytes(uc.mem_read(ptr, n))
            assert not echo and not queue
            if n == 1:
                assert packet == b'\x80'
                handshakes.append(packet.hex())
                queue.extend(b'\x80\x55')
            else:
                assert ptr == out
                offset, length = attempts[-1]
                body = b'\x72\0\0'+struct.pack('>H', offset)+image[offset:offset+length]
                expected = bytes([length+7])+body+struct.pack('>H', sum(body)&65535)
                assert packet == expected
                echo.extend(packet)
                queue.extend(frame(b'\x09' if reply_kind == 'ok' else b'\x0a'))
            value = n
        elif address == 0x4086e8:
            assert a == (handle,)
            value = len(echo) if echo else len(queue)
        elif address == 0x408722:
            h, ptr, n = a
            assert h == handle
            stream = echo if echo else queue
            assert len(stream) >= n
            uc.mem_write(ptr, bytes(stream[:n]))
            del stream[:n]
            value = n
        elif address == 0x4121ee:
            sleeps.append(a[0])
            value = 0
        elif address == 0x40864e:
            assert a == (handle,)
            events.append('cleanup')
            value = 0x55
        elif address == 0x405052:
            uc.reg_write(UC_X86_REG_EDX, 0)
        elif address in (0x423d10, 0x422b40, 0x422d80):
            value = 0
        # Free stub preserves EAX, matching the original runtime helper.
        uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
        uc.reg_write(UC_X86_REG_ESP, stack+4*(count+1))
        uc.reg_write(UC_X86_REG_EIP, words[0])
    for va in [*counts, 0x404156, 0x402a67]:
        u.hook_add(UC_HOOK_CODE, hook, begin=va, end=va)
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x402457, stop, count=15000000)
    bounded = reply_kind == 'command_failure'
    assert u.reg_read(UC_X86_REG_EIP) == (0x401fde if bounded else stop)
    assert u.reg_read(UC_X86_REG_ESP) == (sp-0x4c if bounded else sp+8)
    if not bounded:
        assert u.reg_read(UC_X86_REG_EAX) == 0
    assert bytes(u.mem_read(source, len(image))) == image
    assert not echo and not queue
    assert sum_calls == final_sums
    if bounded:
        assert events == ['connect', 'setup', 'admission_sum', 'status']+['command']*3
        assert not attempts and handshakes == ['80']
        assert sleeps == [50, 15], sleeps
        assert struct.unpack('<I', u.mem_read(sp-0x44+0x1c, 4))[0] == 0
    elif not connected:
        assert events == ['connect'] and not attempts and not handshakes
    else:
        assert handshakes == ['80']
        assert events[:4] == ['connect', 'setup', 'admission_sum', 'status']
        assert events[-1] == 'cleanup'
        passes = max(1, len(final_sums))
        expected_attempts = [[0x4000, 128]]*5 if reply_kind != 'ok' else [[offset, 128] for _ in range(passes) for offset in range(0x4000, 0xc000, 128)]
        assert attempts == expected_attempts
        assert events.count('command') == passes
        assert sleeps.count(100) == 101*passes
        assert events.count('finish') == int(bool(final_sums) and final_sums[-1] == 0x1234)
    assert len(returns) == len(attempts)
    rows.append(dict(case=label, stub_final_sums=final_sums, stub_response_kind=reply_kind,
        events=events, handshake_send_count=len(handshakes), block_attempts=len(attempts),
        first_block=attempts[0] if attempts else None, last_block=attempts[-1] if attempts else None,
        sleep_15_count=sleeps.count(15), sleep_50_count=sleeps.count(50), sleep_100_count=sleeps.count(100),
        source_unchanged=True, bounded_stop=bounded, return_value=None if bounded else 0, matches=True))
print(json.dumps(dict(artifact='IAW15xWriter_V0.27.exe', sha256=digest,
    entry_va='0x402457', synthetic_only=True, stubbed_callees=[hex(x) for x in counts],
    original_block_and_receive_executed=True, results=rows), indent=2))
