"""15x original bounded image-block loop; all helpers stubbed, no device I/O."""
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
pe = pefile.PE(data=data)
assert digest == '69efcb0fd137931e660fd378a3c568a2cf668b14a9af6521c274ed13f521c022'
rows = []
cases = [('normal', 0x4000, [], 1), ('unaligned_start', 0x4003, [], 1),
         ('zero_result_advances', 0xbf80, [], 0), ('other_positive_advances', 0xbf80, [], 99),
         ('five_minus_two', 0xbf80, [-2]*5, 1), ('five_minus_three', 0xbf80, [-3]*5, 1),
         ('five_minus_one', 0xbf80, [-1]*5, 1),
         ('mixed_errors_accumulate', 0xbf80, [-2, -3, -1, -2, -3], 1),
         ('success_resets_counter', 0xbf00, [-2]*4+[1]+[-3]*4+[1], 1)]
for label, start, responses, default in cases:
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    sp, obj, source, handle = 0x11ff000, 0x1100000, 0x1001000, 0x123
    u.mem_write(sp+0x48, struct.pack('<I', obj))
    u.mem_write(sp+4, struct.pack('<I', handle))
    u.mem_write(obj+4, struct.pack('<I', source))
    u.mem_write(obj+0xc, struct.pack('<I', start))
    calls, sleeps = [], []
    counts = {0x4146c3: 5, 0x404156: 4, 0x40351e: 1, 0x405008: 0,
              0x414691: 3, 0x4055b0: 1, 0x4121ee: 1, 0x4086e8: 1, 0x408722: 3}
    def hook(uc, address, size, user):
        if address in (0x402bcf, 0x402ee7):
            uc.emu_stop()
            return
        stack = uc.reg_read(UC_X86_REG_ESP)
        count = counts[address]
        words = struct.unpack('<'+'I'*(count+1), uc.mem_read(stack, 4*(count+1)))
        args, value = words[1:], 0
        if address == 0x404156:
            h, ptr, offset, length = args
            assert (h, ptr) == (handle, source)
            assert length == 128-(offset & 127)
            assert offset+length <= 0xc000
            value = responses[len(calls)] if len(calls) < len(responses) else default
            calls.append([offset, length, value])
        elif address == 0x4121ee:
            sleeps.append(args[0])
        elif address == 0x4086e8:
            assert args == (handle,)
            value = 0  # Synthetic empty receive queue after timeout.
        elif address == 0x408722:
            raise AssertionError('synthetic queue is empty; no drain read expected')
        uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
        uc.reg_write(UC_X86_REG_ESP, stack+4*(count+1))
        uc.reg_write(UC_X86_REG_EIP, words[0])
    for va in [*counts, 0x402bcf, 0x402ee7]:
        u.hook_add(UC_HOOK_CODE, hook, begin=va, end=va)
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x402a13, 0x11fff00, count=1000000)
    expected, offset, errors = [], start, 0
    while True:
        length = 128-(offset & 127)
        rc = responses[len(expected)] if len(expected) < len(responses) else default
        expected.append([offset, length, rc])
        if rc in (-1, -2, -3):
            errors += 1
            if errors == 5:
                break
        else:
            errors = 0
            offset += length
            if offset == 0xc000:
                break
    assert calls == expected
    stop = 0x402ee7 if errors == 5 else 0x402bcf
    assert u.reg_read(UC_X86_REG_EIP) == stop
    assert u.reg_read(UC_X86_REG_ESP) == sp
    assert struct.unpack('<I', u.mem_read(sp+0x14, 4))[0] == errors
    expected_sleeps = sum(rc == -1 for _, _, rc in expected) - int(errors == 5 and expected[-1][2] == -1)
    assert sleeps == [100]*expected_sleeps
    rows.append(dict(case=label, synthetic_start=hex(start), attempts=len(calls),
                     first_attempt=calls[0], last_attempt=calls[-1],
                     accepted_bytes=sum(n for _, n, rc in calls if rc not in (-1, -2, -3)),
                     final_error_counter=errors, stop_va=hex(stop), sleep_100_count=len(sleeps), matches=True))
gate_rows = []
for label, replies, target in [
    ('all_gates_pass', [1, 0x1234, 0x120, 1], 0x40284f),
    ('setup_fail', [0], 0x403100),
    ('remote_checksum_differs', [1, 0x1235], 0x4030b1),
    ('status_word_differs', [1, 0x1234, 0x121], 0x402f91),
    ('command_ack_fail', [1, 0x1234, 0x120, 0], 0x402e0c),
    ('command_ack_not_exact_one', [1, 0x1234, 0x120, 2], 0x402e0c),
]:
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    sp, obj, handle = 0x11ff000, 0x1100000, 0x123
    u.mem_write(sp+0x48, struct.pack('<I', obj))
    u.mem_write(sp+4, struct.pack('<I', handle))
    u.mem_write(obj+0x12, struct.pack('<H', 0x1234))
    observed = []
    gates = {0x40344a: 1, 0x403b49: 3, 0x4020b0: 1, 0x401fde: 1}
    def gate_hook(uc, address, size, user):
        if address in (0x40284f, 0x403100, 0x4030b1, 0x402f91, 0x402e0c):
            uc.emu_stop()
            return
        stack = uc.reg_read(UC_X86_REG_ESP)
        count = gates[address]
        words = struct.unpack('<'+'I'*(count+1), uc.mem_read(stack, 4*(count+1)))
        expected_args = (handle, 0xfa00, 0xffff) if address == 0x403b49 else (handle,)
        assert words[1:] == expected_args
        value = replies[len(observed)]
        observed.append(hex(address))
        uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
        uc.reg_write(UC_X86_REG_ESP, stack+4*(count+1))
        uc.reg_write(UC_X86_REG_EIP, words[0])
    for va in [*gates, 0x40284f, 0x403100, 0x4030b1, 0x402f91, 0x402e0c]:
        u.hook_add(UC_HOOK_CODE, gate_hook, begin=va, end=va)
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x4027df, 0x11fff00, count=10000)
    assert u.reg_read(UC_X86_REG_EIP) == target
    assert u.reg_read(UC_X86_REG_ESP) == sp
    assert len(observed) == len(replies)
    gate_rows.append(dict(case=label, stub_replies=replies, calls=observed,
                          stop_va=hex(target), matches=True))
print(json.dumps(dict(artifact='IAW15xWriter_V0.27.exe', sha256=digest,
                     entry_va='0x402a13', synthetic_only=True,
                     stubbed_callees=[hex(x) for x in counts], results=rows, gate_cases=gate_rows), indent=2))
