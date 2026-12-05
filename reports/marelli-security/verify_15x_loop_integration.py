"""Original 15x scheduler -> block builder -> parser integration; synthetic I/O only."""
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
replies = {'ok': frame(b'\x09'), 'negative': frame(b'\x0a'),
           'wrong': frame(b'\x42'), 'corrupt': bytes.fromhex('030900ff'),
           'timeout': b'', 'short_send': b''}
cases = [('full_success', 0x4000, [], 'ok'), ('unaligned_success', 0xbf03, [], 'ok'),
         ('five_negative', 0xbf80, [], 'negative'), ('five_corrupt', 0xbf80, [], 'corrupt'),
         ('five_wrong_positive', 0xbf80, [], 'wrong'), ('five_timeouts', 0xbf80, [], 'timeout'),
         ('five_short_sends', 0xbf80, [], 'short_send'),
         ('counter_reset', 0xbf00, ['negative']*4+['ok']+['corrupt']*4+['ok'], 'ok')]
rows = []
for label, start, sequence, default in cases:
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    sp, out, source, obj, handle = 0x11ff000, 0x1101000, 0x1001000, 0x1100000, 0x123
    image = bytes(range(256))*256
    u.mem_write(source, image)
    u.mem_write(out, b'\xa5'*512)
    u.mem_write(0x42b51c, struct.pack('<I', out))
    u.mem_write(sp+0x48, struct.pack('<I', obj))
    u.mem_write(sp+4, struct.pack('<I', handle))
    u.mem_write(obj+4, struct.pack('<I', source))
    u.mem_write(obj+0xc, struct.pack('<I', start))
    echo, queue, attempts, results, sleeps = bytearray(), bytearray(), [], [], []
    counts = {0x423eb0: 0, 0x4086af: 3, 0x4086e8: 1, 0x408722: 3,
              0x4121ee: 1, 0x4230f0: 3, 0x4146c3: 5, 0x40351e: 1,
              0x405008: 0, 0x414691: 3, 0x4055b0: 1}
    def hook(uc, address, size, user):
        if address in (0x402bcf, 0x402ee7):
            uc.emu_stop()
            return
        stack = uc.reg_read(UC_X86_REG_ESP)
        if address == 0x404156:
            # Observe only: execute the real helper, not a return-value stub.
            ret, h, ptr, offset, n = struct.unpack('<5I', uc.mem_read(stack, 20))
            assert (ret, h, ptr) == (0x402a67, handle, source)
            assert n == 128-(offset & 127)
            kind = sequence[len(attempts)] if len(attempts) < len(sequence) else default
            attempts.append([offset, n, kind])
            return
        if address == 0x402a67:
            result = uc.reg_read(UC_X86_REG_EAX)
            result = result-(1 << 32) if result & 0x80000000 else result
            kind = attempts[-1][2]
            expected = 1 if kind == 'ok' else (-1 if kind in ('short_send', 'timeout') else -2)
            assert result == expected
            results.append(result)
            return
        count = counts[address]
        words = struct.unpack('<'+'I'*(count+1), uc.mem_read(stack, 4*(count+1)))
        a, value = words[1:], 0
        if address == 0x4230f0:
            src, dest, n = a
            offset, length, _ = attempts[-1]
            assert (src, dest, n) == (source+offset, out+6, length)
            uc.mem_write(dest, bytes(uc.mem_read(src, n)))
        elif address == 0x4086af:
            h, ptr, n = a
            assert (h, ptr) == (handle, out)
            offset, length, kind = attempts[-1]
            body = b'\x72\0\0'+struct.pack('>H', offset)+image[offset:offset+length]
            packet = bytes([length+7])+body+struct.pack('>H', sum(body)&65535)
            assert bytes(uc.mem_read(ptr, n)) == packet
            assert not echo and not queue
            if kind == 'short_send':
                value = n-1
            else:
                echo.extend(packet)
                queue.extend(replies[kind])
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
            assert a[0] in (1, 100)
            sleeps.append(a[0])
        uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
        uc.reg_write(UC_X86_REG_ESP, stack+4*(count+1))
        uc.reg_write(UC_X86_REG_EIP, words[0])
    for va in [*counts, 0x404156, 0x402a67, 0x402bcf, 0x402ee7]:
        u.hook_add(UC_HOOK_CODE, hook, begin=va, end=va)
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x402a13, 0x11fff00, count=3000000)
    offset, errors, expected_attempts = start, 0, []
    while True:
        n = 128-(offset & 127)
        kind = sequence[len(expected_attempts)] if len(expected_attempts) < len(sequence) else default
        expected_attempts.append([offset, n, kind])
        if kind != 'ok':
            errors += 1
            if errors == 5:
                break
        else:
            errors = 0
            offset += n
            if offset == 0xc000:
                break
    assert attempts == expected_attempts
    assert len(results) == len(attempts)
    target = 0x402ee7 if errors == 5 else 0x402bcf
    assert u.reg_read(UC_X86_REG_EIP) == target
    assert u.reg_read(UC_X86_REG_ESP) == sp
    assert struct.unpack('<I', u.mem_read(sp+0x14, 4))[0] == errors
    assert not echo and not queue
    assert bytes(u.mem_read(source, len(image))) == image
    assert sleeps.count(1) == 100*sum(kind == 'timeout' for _, _, kind in attempts)
    expected_backoffs = sum(kind in ('timeout', 'short_send') for _, _, kind in attempts)
    expected_backoffs -= int(errors == 5 and attempts[-1][2] in ('timeout', 'short_send'))
    assert sleeps.count(100) == expected_backoffs
    rows.append(dict(case=label, synthetic_start=hex(start), attempts=len(attempts),
                     first_attempt=attempts[0], last_attempt=attempts[-1],
                     block_returns=results if len(results) <= 10 else {'one_count': results.count(1)},
                     source_bytes_advanced=offset-start, final_error_counter=errors,
                     sleep_1_count=sleeps.count(1), sleep_100_count=sleeps.count(100),
                     stop_va=hex(target), source_unchanged=True, matches=True))
print(json.dumps(dict(artifact='IAW15xWriter_V0.27.exe', sha256=digest, synthetic_only=True,
    entry_va='0x402a13', original_helpers_executed=['0x404156', '0x4022d3', '0x4230c0'],
    stubbed_callees=[hex(x) for x in counts], results=rows), indent=2))
