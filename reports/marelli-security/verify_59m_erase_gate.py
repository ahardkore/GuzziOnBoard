"""59M type-1 pre-program gate, original dispatcher/helpers/parser; synthetic I/O."""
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
cases = [
    ('normal', 'one', '73025a', 1, 1, 1),
    ('arbitrary_trailing_byte', 'one', '7302ff', 1, 1, 1),
    ('no_status_bytes', 'one', '', 1, 1, 1),
    ('wrong_status_pair', 'one', '73035a', 1, 1, 1),
    ('lone73', 'one', '73', 1, 1, 1),
    ('missing_trailing_byte_bounded', 'one', '7302', 1, 1, 1),
    ('raw_read_count_zero', 'one', '73025a', 1, 1, 0),
    ('prep_zero_data', 'zero', '', 1, 1, 1),
    ('prep_two_data', 'two', '', 1, 1, 1),
    ('prep_negative', 'negative', '', 1, 1, 1),
    ('prep_bad_checksum', 'bad_checksum', '', 1, 1, 1),
    ('prep_tx_zero_ignored', 'one', '73025a', 0, 1, 1),
    ('status_tx_zero', 'one', '', 1, 0, 1),
]
counts = {0x426410: 0, 0x416516: 5, 0x4054b6: 7, 0x40a92d: 1,
          0x40a967: 3, 0x414256: 0, 0x414235: 1}
rows = []
for label, prep_reply, raw_hex, prep_tx, status_tx, raw_read_result in cases:
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    sp, stop, handle, obj = 0x11ff000, 0x11fff00, 0x123, 0x1100000
    u.mem_write(sp, struct.pack('<III', stop, handle, obj))
    u.mem_write(obj+0x55, struct.pack('<II', 0x4000, 0x3ffff))
    u.mem_write(obj+0x6b, struct.pack('<I', 1))
    u.mem_write(0x42d4b4, struct.pack('<I', 0xa5a5a5a5))
    queue, sent, ticks, sleeps, raw_reads, ui, helper_returns = bytearray(), [], [], [], [], [], []
    prep_result, trailing_polls, type1_entries, elapsed_checks, poll_elapsed = [], [], [], [], []
    def hook(uc, address, size, user):
        stack = uc.reg_read(UC_X86_REG_ESP)
        assert address != 0x40624b, 'type-2 status helper forbidden'
        if address == 0x4043f8:
            elapsed_checks.append(struct.unpack('<I', uc.mem_read(stack+0x10, 4))[0])
            return
        if address == 0x4042f6:
            type1_entries.append(address)
            return
        if address == 0x4067dc:
            value = uc.reg_read(UC_X86_REG_EAX)
            value = value-(1 << 32) if value & 0x80000000 else value
            expected = {'one': 1, 'zero': 0, 'two': 2, 'negative': -2, 'bad_checksum': -3}[prep_reply]
            assert value == expected
            prep_result.append(value)
            return
        if address in (0x4026ec, 0x40270a):
            helper_returns.append([hex(address), uc.reg_read(UC_X86_REG_EAX)])
            return
        narg = counts[address]
        words = struct.unpack('<'+'I'*(narg+1), uc.mem_read(stack, 4*(narg+1)))
        a, value = words[1:], 0
        if address == 0x4054b6:
            h, target, ptr, n, tester, flag, mode = a
            assert (h, target, ptr, tester, flag, mode) == (handle, 2, 0x42d56c, 0xf1, 0, 3)
            packet = bytes(uc.mem_read(ptr, n))
            if not sent:
                assert packet == bytes.fromhex('310200400003ffff')
                body = {'one': bytes.fromhex('027100'), 'zero': bytes.fromhex('0171'),
                        'two': bytes.fromhex('03710000'), 'negative': bytes.fromhex('037f3178'),
                        'bad_checksum': bytes.fromhex('027100')}[prep_reply]
                response = frame(body)
                if prep_reply == 'bad_checksum':
                    response = response[:-1]+bytes([response[-1]^1])
                queue.extend(response)
                value = prep_tx
            else:
                assert packet == bytes.fromhex('3302')
                assert elapsed_checks[-1] >= 1000
                poll_elapsed.append(elapsed_checks[-1])
                if len(sent) == 1:
                    queue.extend(bytes.fromhex(raw_hex))
                value = status_tx
            sent.append(packet.hex())
        elif address == 0x40a92d:
            assert a == (handle,)
            if words[0] == 0x4044a9:
                trailing_polls.append(len(queue))
                if label == 'missing_trailing_byte_bounded' and len(trailing_polls) == 16:
                    uc.emu_stop()
                    return
            value = int(bool(queue))
        elif address == 0x40a967:
            h, ptr, n = a
            assert (h, n) == (handle, 1) and queue
            byte = queue.pop(0)
            uc.mem_write(ptr, bytes([byte]))
            if words[0] in (0x40438d, 0x4044c0):
                raw_reads.append(byte)
                value = raw_read_result
            else:
                value = 1
        elif address == 0x414256:
            value = len(ticks)*1000
            ticks.append(value)
            uc.reg_write(UC_X86_REG_EDX, 0)
        elif address == 0x414235:
            sleeps.append(a[0])
        elif address == 0x416516:
            ui.append(list(a))
        uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
        uc.reg_write(UC_X86_REG_ESP, stack+4*(narg+1))
        uc.reg_write(UC_X86_REG_EIP, words[0])
    for va in [*counts, 0x4043f8, 0x4042f6, 0x40624b, 0x4067dc, 0x4026ec, 0x40270a]:
        u.hook_add(UC_HOOK_CODE, hook, begin=va, end=va)
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x4026cb, stop, count=2000000)
    bounded = label == 'missing_trailing_byte_bounded'
    admitted = prep_reply == 'one'
    success = admitted and raw_hex.startswith('7302') and not bounded
    assert type1_entries == ([0x4042f6] if admitted else [])
    assert prep_result == [{'one': 1, 'zero': 0, 'two': 2, 'negative': -2, 'bad_checksum': -3}[prep_reply]]
    if bounded:
        assert u.reg_read(UC_X86_REG_EIP) == 0x40a92d
        assert trailing_polls == [0]*16 and raw_reads == [0x73, 2]
        assert not queue and len(helper_returns) == 1
        assert sleeps[-15:] == [1]*15
        result = None
    else:
        assert u.reg_read(UC_X86_REG_EIP) == stop
        assert u.reg_read(UC_X86_REG_ESP) == sp+12
        result = u.reg_read(UC_X86_REG_EAX)
        assert result == int(success), (label, result)
        assert not queue
        assert raw_reads == list(bytes.fromhex(raw_hex))
        assert len(helper_returns) == (2 if admitted else 1)
    assert struct.unpack('<I', u.mem_read(0x42d4b4, 4))[0] == 0xa5a5a5a5
    if admitted:
        assert ui[0] == [0x10001, 0, 0, 1, 60000]
        assert ui[-1] == [0x10001, 0, 0, 2, 0]
        if success or bounded:
            assert poll_elapsed == [1000, 2000]
        assert all(x in (1, 100) for x in sleeps)
        if not success and not bounded:
            assert elapsed_checks[-2:] == [60000, 61000]
            assert len(sent) == 61  # One preparation request plus60 status polls.
    else:
        assert not ui and len(sent) == 1 and not raw_reads
    rows.append(dict(case=label, entry_va='0x4026cb', constructed_range_fields=['0x4000', '0x3ffff'],
                     prep_parser_result=prep_result[0], raw_status_stream=raw_hex, raw_reads=bytes(raw_reads).hex(),
                     transmitted_payloads=sent, status_poll_elapsed=poll_elapsed,
                     last_elapsed_checks=elapsed_checks[-2:], clock_calls=len(ticks), sleep_1_count=sleeps.count(1),
                     sleep_100_count=sleeps.count(100), trailing_queue_polls=len(trailing_polls),
                     bounded_stop=bounded, result=result, original_helper_returns=helper_returns,
                     global_42d4b4_unchanged=True, matches=True))
print(json.dumps(dict(artifact='IAW5xWriter_V0.24.exe', sha256=digest, synthetic_only=True,
                     stubbed_callees=[hex(x) for x in counts], cases=rows), indent=2))
