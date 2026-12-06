"""Offline original-code status loops; all transport, clock, sleep and UI stubbed.
Usage: python verify_7sm_status_loops.py /path/to/GuzziOnBoard
No PE entry point, Windows API or ECU access. Synthetic responses only.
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

name = 'IAW7SMWriter_V0.08'
with zipfile.ZipFile(Path(sys.argv[1]) / 'vendor/guzzidiag/tools' / (name+'.zip')) as z:
    data = z.read(name+'.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == 'e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249'
pe = pefile.PE(data=data)
results = []
for family, entry, selector in [('erase', 0x4023e1, 0xc4), ('program', 0x402aba, 0xc5)]:
    # rc, first byte, second byte. These are helper outputs, not wire frames.
    for label, replies, expected, count in [
        ('positive_one', [(1, selector, 0)], 1, 1),
        ('positive_two', [(2, selector, 0)], 1, 1),
        ('wrong_selector', [(1, selector ^ 1, 0), (1, selector, 0)], 0, 1),
        ('negative_busy_then_positive', [(-2, 0, 0x21), (1, selector, 0)], 1, 2),
        ('negative_other_then_positive', [(-2, 0, 0x22), (1, selector, 0)], 1, 2),
        ('zero_then_positive', [(0, 0, 0), (1, selector, 0)], 1, 2),
        ('minus_one_then_positive', [(-1, 0, 0), (1, selector, 0)], 1, 2),
        ('timeout', [], 0, 6),
        ('exact_60000_allows_receive', [(1, selector, 0)], 1, 1),
        ('over_60000_stops_before_receive', [(1, selector, 0)], 0, 0),
    ]:
        u = Uc(UC_ARCH_X86, UC_MODE_32)
        u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
        u.mem_write(0x400000, pe.get_memory_mapped_image())
        u.mem_map(0x1000000, 0x200000)
        events, ticks, receives = [], [], []
        def hook(uc, address, size, user):
            assert address not in (0x403fdd, 0x40b6cf, 0x40b772), 'unexpected transport'
            counts = {0x427f80: 0, 0x4155cc: 0, 0x41566d: 1,
                      0x417a77: 5, 0x403615: 2, 0x403770: 5}
            if address not in counts:
                return
            sp = uc.reg_read(UC_X86_REG_ESP)
            words = struct.unpack('<'+'I'*(counts[address]+1), uc.mem_read(sp, 4*(counts[address]+1)))
            ret, args = words[0], words[1:]
            value = 0
            if address == 0x4155cc:
                step = 60000 if label == 'exact_60000_allows_receive' else (60001 if label == 'over_60000_stops_before_receive' else 10000)
                value = len(ticks)*step
                ticks.append(value)
                uc.reg_write(UC_X86_REG_EDX, 0)
            elif address == 0x41566d:
                events.append({'sleep_argument': args[0]})
            elif address == 0x403615:
                assert args == (0x123, selector)
                events.append({'stubbed_status_builder': list(args)})
            elif address == 0x403770:
                handle, output, service, target, timeout = args
                assert (handle, service, target, timeout) == (0x123, 0x33, 0xf1, 1000)
                i = len(receives)
                value, first, second = replies[i] if i < len(replies) else (0, 0, 0)
                uc.mem_write(output, bytes((first, second)))
                receives.append({'result': value, 'bytes': bytes((first, second)).hex()})
            uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
            uc.reg_write(UC_X86_REG_ESP, sp+4*len(words))
            uc.reg_write(UC_X86_REG_EIP, ret)
        u.hook_add(UC_HOOK_CODE, hook)
        sp, stop = 0x11ff000, 0x11fff00
        u.mem_write(sp, struct.pack('<II', stop, 0x123))
        u.reg_write(UC_X86_REG_ESP, sp)
        u.emu_start(entry, stop, count=100000)
        assert u.reg_read(UC_X86_REG_EIP) == stop
        assert u.reg_read(UC_X86_REG_ESP) == sp+8
        actual = u.reg_read(UC_X86_REG_EAX)
        assert (actual, len(receives)) == (expected, count), (family, label, actual, receives)
        matches = (actual, len(receives)) == (expected, count) and sum(
            'stubbed_status_builder' in e for e in events) == (
            2 if label == 'negative_busy_then_positive' else 1)
        assert matches, (family, label, actual, receives, events)
        results.append({'family': family, 'case': label, 'entry_va': hex(entry),
                        'return': actual, 'receives': receives, 'clock_values_ms': ticks,
                        'events': events, 'matches': matches})
print(json.dumps({'artifact': name+'.exe', 'sha256': digest, 'synthetic_only': True,
                  'clock_model': 'initial 0; step 10000ms, or 60000/60001ms for named boundary cases; no wall clock',
                  'stubbed_vas': {'0x427f80': 'runtime prologue', '0x4155cc': 'clock',
                    '0x41566d': 'sleep', '0x417a77': 'UI', '0x403615': 'status builder/send',
                    '0x403770': 'receive helper'}, 'results': results}, indent=2))
