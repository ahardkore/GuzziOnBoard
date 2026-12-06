"""Offline original polling + receive parser; synthetic queues, no serial/OS.
Usage: python verify_7sm_status_integration.py /path/to/GuzziOnBoard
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
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools'/(name+'.zip')) as z:
    data = z.read(name+'.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == 'e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249'
pe = pefile.PE(data=data)
def frame(body):
    return body+bytes((sum(body)&255,))
results = []
for family, entry, selector in [('erase', 0x4023e1, 0xc4), ('program', 0x402aba, 0xc5)]:
    positive = frame(bytes((2, 0x73, selector)))
    for label, first, initial, expected_queries in [
        ('valid_negative_busy', frame(bytes.fromhex('037f3321')), b'\xa5\xa5', 2),
        ('bad_checksum_busy', bytes.fromhex('037f332100'), b'\xa5\xa5', 2),
        ('missing_checksum_busy', bytes.fromhex('037f3321'), b'\xa5\xa5', 2),
        ('wrong_echoed_service_busy', frame(bytes.fromhex('037f9921')), b'\xa5\xa5', 2),
        ('marker_only_stale_21', bytes.fromhex('037f'), b'\xa5\x21', 2),
        ('one_data_byte_stale_21', bytes.fromhex('037f33'), b'\xa5\x21', 2),
        ('marker_only_stale_22', bytes.fromhex('037f'), b'\xa5\x22', 1),
        ('bad_checksum_positive', bytes((2, 0x73, selector, 0)), b'\xa5\xa5', 1),
    ]:
        u = Uc(UC_ARCH_X86, UC_MODE_32)
        u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
        u.mem_write(0x400000, pe.get_memory_mapped_image())
        u.mem_map(0x1000000, 0x200000)
        out = 0x42fa1c
        u.mem_write(out, initial+b'\xa5'*254)
        queue = bytearray()
        queries, receives, consumed = [], [], []
        ticks = [0]
        pending_return = [None]
        inject_on_next_available = [False]
        def hook(uc, address, size, user):
            assert address != 0x403fdd, 'transmit forbidden'
            # Observe real parser calls and returns without replacing it.
            if pending_return[0] == address:
                value = uc.reg_read(UC_X86_REG_EAX)
                if value & 0x80000000:
                    value -= 1 << 32
                receives.append({'return': value, 'output_first_two': bytes(uc.mem_read(out, 2)).hex()})
                pending_return[0] = None
                if len(receives) == 1 and expected_queries == 1:
                    inject_on_next_available[0] = True
            if address == 0x403770:
                sp = uc.reg_read(UC_X86_REG_ESP)
                words = struct.unpack('<6I', uc.mem_read(sp, 24))
                assert words[1:] == (0x123, out, 0x33, 0xf1, 1000)
                pending_return[0] = words[0]
                return
            counts = {0x427f80: 0, 0x40b772: 1, 0x40b7ac: 3,
                      0x4155cc: 0, 0x41566d: 1, 0x405579: 3,
                      0x4270e0: 2, 0x417a77: 5, 0x403615: 2}
            if address not in counts:
                return
            sp = uc.reg_read(UC_X86_REG_ESP)
            words = struct.unpack('<'+'I'*(counts[address]+1), uc.mem_read(sp, 4*(counts[address]+1)))
            ret, args = words[0], words[1:]
            value = 0
            if address == 0x403615:
                assert args == (0x123, selector)
                assert not queue
                stream = first if not queries else positive
                queue.extend(stream)
                queries.append({'selector': selector, 'injected_stream': stream.hex()})
            elif address == 0x40b772:
                assert args == (0x123,)
                # A later valid frame can arrive without a new status query.
                if inject_on_next_available[0]:
                    assert not queue
                    queue.extend(positive)
                    inject_on_next_available[0] = False
                value = int(bool(queue))
            elif address == 0x40b7ac:
                handle, dest, length = args
                assert (handle, length) == (0x123, 1) and queue
                byte = queue.pop(0)
                uc.mem_write(dest, bytes((byte,)))
                consumed.append(byte)
                value = 1
            elif address == 0x4155cc:
                value = ticks[0]
                ticks[0] += 100
                uc.reg_write(UC_X86_REG_EDX, 0)
            elif address == 0x4270e0:
                dest, byte = args
                assert out <= dest < out+256
                uc.mem_write(dest, bytes((byte & 255,)))
            uc.reg_write(UC_X86_REG_EAX, value)
            uc.reg_write(UC_X86_REG_ESP, sp+4*len(words))
            uc.reg_write(UC_X86_REG_EIP, ret)
        u.hook_add(UC_HOOK_CODE, hook)
        sp, stop = 0x11ff000, 0x11fff00
        u.mem_write(sp, struct.pack('<II', stop, 0x123))
        u.reg_write(UC_X86_REG_ESP, sp)
        u.emu_start(entry, stop, count=200000)
        assert u.reg_read(UC_X86_REG_EIP) == stop
        assert u.reg_read(UC_X86_REG_ESP) == sp+8
        assert u.reg_read(UC_X86_REG_EAX) == 1
        assert len(queries) == expected_queries, (family, label, queries)
        assert [r['return'] for r in receives] == ([-3, 1] if label == 'bad_checksum_positive' else [-2, 1]), (label, receives)
        assert not queue
        matches = (len(queries) == expected_queries and
                   [r['return'] for r in receives] ==
                   ([-3, 1] if label == 'bad_checksum_positive' else [-2, 1]))
        results.append({'family': family, 'case': label, 'entry_va': hex(entry),
                        'initial_output_first_two': initial.hex(), 'queries': queries,
                        'parser_returns': receives, 'return': 1,
                        'consumed_stream': bytes(consumed).hex(), 'matches': matches})
print(json.dumps({'artifact': name+'.exe', 'sha256': digest, 'synthetic_only': True,
    'clock_model': '100ms per clock call; no real-time delays',
    'original_parser_executed': '0x403770',
    'stubbed_vas': {'0x427f80': 'runtime prologue', '0x40b772': 'queue availability',
        '0x40b7ac': 'read one synthetic byte', '0x4155cc': 'clock', '0x41566d': 'sleep',
        '0x405579': 'receive logging', '0x4270e0': 'write one byte',
        '0x417a77': 'UI', '0x403615': 'status builder/send, inject response queue'},
    'results': results}, indent=2))
