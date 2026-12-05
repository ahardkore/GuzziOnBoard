"""15x original checksum comparison, outer repeat decision and common tail.
Starts at the final range-query stage, with an explicit synthetic frame.
All external helpers stubbed. No ECU/OS/transport code executes.
"""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile
import pefile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP, UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools/IAW15xWriter_V0.27.zip') as z:
    data = z.read('IAW15xWriter_V0.27.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == '69efcb0fd137931e660fd378a3c568a2cf668b14a9af6521c274ed13f521c022'
pe = pefile.PE(data=data)
image = pe.get_memory_mapped_image()
literals = {}
for va, expected in [(0x4273c2, 'Info'), (0x42714a, 'Switch off ignition.'),
                     (0x427ab0, 'Programming Ok! (done and verified)'),
                     (0x4272b6, 'Sorry! Something went wrong.')]:
    actual = image[va-0x400000:va-0x400000+500].decode('utf-16le', errors='replace').split('\0')[0]
    assert actual == expected
    literals[hex(va)] = actual
rows = []
cases = [('matching_sum', 0x1234, 0, 1), ('matching_sum_finish_fails', 0x1234, 0, -1),
         ('mismatch_first_pass', 0x1235, 0, 1), ('mismatch_second_pass', 0x1235, 1, 1),
         ('mismatch_third_pass', 0x1235, 2, 1), ('negative_first_pass', -1, 0, 1),
         ('negative_third_pass', -1, 2, 1)]
counts = {0x4042d4: 1, 0x405008: 0, 0x4146a9: 4, 0x4055b0: 1,
          0x423d10: 0, 0x422b40: 3, 0x423e10: 1, 0x423d50: 2,
          0x40351e: 1, 0x414691: 3, 0x40864e: 1, 0x423f10: 1,
          0x403b49: 3, 0x422d80: 3, 0x405052: 0, 0x4050b0: 1}
for label, remote, prior, finish_result in cases:
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    sp, stop, obj, handle = 0x11ff000, 0x11fff00, 0x1100000, 0x123
    for offset, value in [(4, handle), (0xc, remote & 0xffffffff), (0x1c, prior),
                          (0x38, 0x111), (0x3c, 0x222), (0x40, 0x333),
                          (0x44, stop), (0x48, obj)]:
        u.mem_write(sp+offset, struct.pack('<I', value))
    u.mem_write(obj+0xc, struct.pack('<I', 0x4000))
    u.mem_write(obj+0x10, struct.pack('<H', 0x1234))
    events, assignments = [], []
    def hook(uc, address, size, user):
        if address == 0x40283b:
            uc.emu_stop()
            return
        stack = uc.reg_read(UC_X86_REG_ESP)
        count = counts[address]
        words = struct.unpack('<'+'I'*(count+1), uc.mem_read(stack, 4*(count+1)))
        value = uc.reg_read(UC_X86_REG_EAX)
        if address == 0x403b49:
            assert words[1:] == (handle, 0x4000, 0xbfff)
            events.append('range_query')
            value = remote
        elif address == 0x405052:
            uc.reg_write(UC_X86_REG_EDX, 0)
        elif address == 0x4042d4:
            assert words[1:] == (handle,)
            events.append('finish_helper')
            value = finish_result
        elif address == 0x405008:
            dest, literal = uc.reg_read(UC_X86_REG_ECX), uc.reg_read(UC_X86_REG_EDX)
            assignments.append([hex(dest-obj), hex(literal)])
        elif address in (0x423d10, 0x422b40, 0x422d80):
            value = 0
        elif address == 0x423d50:
            # Runtime concatenation/assignment: placeholder only, not text semantics.
            pass
        elif address == 0x40864e:
            assert words[1:] == (handle,)
            events.append('handle_cleanup')
            value = 0x55  # Must be cleared by the original caller.
        elif address == 0x423f10:
            events.append('string_free')
            # Original free helper preserves EAX; runtime allocation is not modeled.
        uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
        uc.reg_write(UC_X86_REG_ESP, stack+4*(count+1))
        uc.reg_write(UC_X86_REG_EIP, words[0])
    for va in [*counts, 0x40283b]:
        u.hook_add(UC_HOOK_CODE, hook, begin=va, end=va)
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x402bcf, stop, count=100000)
    counter = struct.unpack('<I', u.mem_read(sp+0x1c, 4))[0]
    matched = remote == 0x1234
    expected_counter = 4 if matched else prior+1
    assert counter == expected_counter
    retry = not matched and expected_counter < 3
    target = 0x40283b if retry else stop
    assert u.reg_read(UC_X86_REG_EIP) == target
    assert u.reg_read(UC_X86_REG_ESP) == (sp if retry else sp+0x4c), (label, hex(u.reg_read(UC_X86_REG_ESP)), hex(sp))
    assert ('finish_helper' in events) == matched
    assert ('handle_cleanup' in events) == (not retry)
    if not retry:
        assert u.reg_read(UC_X86_REG_EAX) == 0
        assert events[-2:] == ['handle_cleanup', 'string_free']
        assert assignments[-2:] == [['0x18', '0x4273c2'], ['0x1c', '0x42714a']]
    rows.append(dict(case=label, synthetic_remote_sum=remote, prior_pass_counter=prior,
                     stub_finish_result=finish_result, final_pass_counter=counter,
                     repeats_from_command_gate=retry, stop_va=hex(target),
                     events=events, direct_ui_assignments=assignments,
                     final_return=None if retry else 0, matches=True))
print(json.dumps(dict(artifact='IAW15xWriter_V0.27.exe', sha256=digest,
    synthetic_only=True, entry_va='0x402bcf', checked_ui_literals=literals, stubbed_callees=[hex(x) for x in counts],
    results=rows), indent=2))
