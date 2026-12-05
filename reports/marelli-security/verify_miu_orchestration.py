"""Offline MIU post-timing caller gates; all protocol helpers stubbed.
Usage: python verify_miu_orchestration.py /path/to/GuzziOnBoard
Starts after timing setup and executes the final cleanup tail to the enclosing function return; no full entrypoint.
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

name = 'IAWMIUWriter_V0.01'
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools'/(name+'.zip')) as z:
    data = z.read(name+'.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == 'c7e37a07bc447b00be993a8471272e6b23bf62b47bd9e7c1be263696bbe4fe36'
pe = pefile.PE(data=data)
steps = [(0x40340c, 'security', 1), (0x402ce6, 'field_3b98', 2),
         (0x405c37, 'field_3b99', 2), (0x403915, 'range_3102', 2),
         (0x4055b6, 'transfer_loop', 2), (0x4052f7, 'range_3101', 2)]
rows = []
cases = [('all_helpers_positive', None, 1, 0, 1)]
cases += [('fail_'+label, va, 1, 0, 1) for va, label, _ in steps]
cases += [('mode_zero_skips_transfer', None, 0, 0, 1),
          ('mode_two_preloaded_transfer_result', None, 2, 1, 1),
          ('cleanup_zero_after_success', None, 1, 0, 0)]
for label, fail, mode, initial_transfer_result, cleanup_result in cases:
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    sp, obj = 0x11ff000, 0x1100000
    u.mem_write(sp+4, struct.pack('<I', 0x123))
    u.mem_write(sp+0x4c, struct.pack('<I', obj))
    u.mem_write(sp+0x28, struct.pack('<I', initial_transfer_result))
    u.mem_write(sp+0x48, struct.pack('<I', 0x11fff00))
    u.mem_write(sp+0x38, struct.pack('<I', 0))
    u.mem_write(obj+0x63, struct.pack('<III', 0x1002000, 0x1003000, mode))
    calls, sleeps, labels = [], [], []
    counts = {va: count for va, _, count in steps}
    counts.update({0x406495: 1, 0x41499a: 1, 0x4053a2: 1,
                   0x407008: 0, 0x416e89: 4, 0x4075b6: 1,
                   0x426bf0: 0, 0x426cf0: 1, 0x426c30: 2, 0x426df0: 1, 0x40a64e: 1})
    def hook(uc, address, size, user):
        assert address not in (0x40282c, 0x4067b4), 'transport/parser forbidden'
        if address not in counts:
            return
        stack = uc.reg_read(UC_X86_REG_ESP)
        words = struct.unpack('<'+'I'*(counts[address]+1), uc.mem_read(stack, 4*(counts[address]+1)))
        ret, args = words[0], words[1:]
        value = uc.reg_read(UC_X86_REG_EAX) if address == 0x426df0 else 0
        if address in {va for va, _, _ in steps}:
            step = next(s for s in steps if s[0] == address)
            expected_args = ((0x123,) if address == 0x40340c else
                (0x123, 0x1002000) if address == 0x402ce6 else
                (0x123, 0x1003000) if address == 0x405c37 else (0x123, obj))
            assert args == expected_args, (label, step, args)
            value = 0 if address == fail else 1
            calls.append({'step': step[1], 'va': hex(address), 'result': value})
        elif address == 0x406495:
            assert args == (0x123,)
            value = cleanup_result
            calls.append({'step': 'cleanup_20', 'va': hex(address), 'result': value})
        elif address == 0x426c30:
            dest, marker = args
            assert marker == 0
            uc.mem_write(dest, struct.pack('<I', 0x1005000))
        elif address == 0x407008:
            dest = uc.reg_read(UC_X86_REG_ECX)
            uc.mem_write(dest, struct.pack('<I', uc.reg_read(UC_X86_REG_EDX)))
            if dest in (obj+0x73, obj+0x77):
                labels.append([dest-obj, hex(uc.reg_read(UC_X86_REG_EDX))])
        elif address == 0x41499a:
            sleeps.append(args[0])
        uc.reg_write(UC_X86_REG_EAX, value)
        uc.reg_write(UC_X86_REG_ESP, stack+4*len(words))
        uc.reg_write(UC_X86_REG_EIP, ret)
    u.hook_add(UC_HOOK_CODE, hook)
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x404ea0, 0x11fff00, count=100000)
    assert u.reg_read(UC_X86_REG_EIP) == 0x11fff00
    assert u.reg_read(UC_X86_REG_ESP) == sp+0x50
    assert u.reg_read(UC_X86_REG_EAX) == 0
    expected_calls = [s[1] for s in steps]
    if fail is not None:
        expected_calls = expected_calls[:next(i for i, s in enumerate(steps) if s[0] == fail)+1]
    if mode != 1:
        expected_calls.remove('transfer_loop')
        if not initial_transfer_result:
            expected_calls.remove('range_3101')
    assert [c['step'] for c in calls] == expected_calls+['cleanup_20'], (label, calls)
    expected_flag = int(fail is None and (mode == 1 or initial_transfer_result != 0))
    flag = struct.unpack('<I', u.mem_read(sp+0x38, 4))[0]
    assert flag == expected_flag
    assert labels == (([[0x73, '0x429bce'], [0x77, '0x42928a']] if flag else [[0x73, '0x429bde'], [0x77, '0x4294c2']])+[[0x73, '0x42941a']])
    delay_before = {'field_3b98': 200, 'field_3b99': 100, 'range_3102': 100,
                    'transfer_loop': 100, 'range_3101': 300}
    # The mode check skips transfer but occurs after its preceding delay.
    expected_sleeps = [delay_before[s] for s in expected_calls if s in delay_before]
    if mode != 1:
        expected_sleeps.insert(3, 100)
    expected_sleeps.append(100)
    assert sleeps == expected_sleeps, (label, sleeps, expected_sleeps)
    rows.append({'case': label, 'mode_field': mode,
        'preloaded_transfer_result': initial_transfer_result, 'calls': calls,
        'sleep_arguments_ms': sleeps, 'success_local_after_return': flag, 'enclosing_function_return': 0, 'selected_ui_literal_vas': labels, 'matches': True})
print(json.dumps({'artifact': name+'.exe', 'sha256': digest,
    'entry_va': '0x404ea0', 'return_sentinel': '0x11fff00', 'synthetic_only': True,
    'protocol_helpers_all_stubbed': True,
    'additional_hooks': {'0x41499a': 'sleep', '0x4053a2': 'log',
        '0x407008': 'UI string assignment', '0x416e89': 'UI command', '0x4075b6': 'UI refresh',
        '0x426bf0': 'temporary marker zero', '0x426cf0': 'skip string append',
        '0x426c30': 'string assignment placeholder with two arguments',
        '0x426df0': 'free string, preserve EAX', '0x40a64e': 'handle cleanup'},
    'results': rows}, indent=2))
