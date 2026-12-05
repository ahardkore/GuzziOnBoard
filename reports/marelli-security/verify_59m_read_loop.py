"""Offline 5x Reader type-1 (59M) loop checks with SYNTHETIC read responses.

Usage: python verify_59m_read_loop.py /path/to/GuzziOnBoard
No transmit/receive or OS API runs. This tests host control flow only, not ECU
acceptance. Stops at 0x4024ad before checksum/report/verification paths.
"""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile

import pefile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP, UC_X86_REG_EAX

name = 'IAW5xReader_V0.28'
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools'/f'{name}.zip') as z:
    data = z.read(name+'.exe')
provenance = json.loads((Path(__file__).parent/'expanded-provenance.json').read_text())
digest = hashlib.sha256(data).hexdigest()
assert digest == next(a['sha256'] for a in provenance['artifacts'] if a['member'] == name+'.exe')
results = []
for scenario in ('success', 'two_failures_then_success', 'three_failures_abort', 'separated_failures_reset'):
    pe = pefile.PE(data=data)
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    buffer = 0x1001000
    requests, copies, delays = [], [], []
    attempts = {}
    stopped = []

    def hook(uc, address, size, user):
        if address == 0x4024ad:
            stopped.append(address)
            uc.emu_stop()
            return
        arities = {0x41dab0: 0, 0x40ea95: 5, 0x401db2: 5,
                   0x41c040: 3, 0x40cce9: 1}
        if address not in arities:
            return
        sp = uc.reg_read(UC_X86_REG_ESP)
        words = struct.unpack('<'+'I'*(arities[address]+1), uc.mem_read(sp, 4*(arities[address]+1)))
        ret, args = words[0], words[1:]
        if address == 0x401db2:
            handle, selector, offset, count, flag = args
            assert (handle, selector, count, flag) == (0x123, 0x21, 32, 1)
            attempts[offset] = attempts.get(offset, 0)+1
            fail = ((scenario == 'two_failures_then_success' and offset == 0x40 and attempts[offset] <= 2)
                    or (scenario == 'three_failures_abort' and offset == 0x40)
                    or (scenario == 'separated_failures_reset' and offset in (0x40, 0x80) and attempts[offset] <= 2))
            requests.append((offset, not fail))
            uc.reg_write(UC_X86_REG_EAX, 0 if fail else 1)
            uc.mem_write(0x424b65, bytes((offset+i)&255 for i in range(32)))
        elif address == 0x41c040:
            source, destination, length = args
            assert source == 0x424b65 and length == 32
            copies.append(destination-buffer)
            uc.mem_write(destination, bytes(uc.mem_read(source, length)))
        elif address == 0x40cce9:
            delays.append(args[0])
        uc.reg_write(UC_X86_REG_ESP, sp+len(words)*4)
        uc.reg_write(UC_X86_REG_EIP, ret)

    u.hook_add(UC_HOOK_CODE, hook)
    sp = 0x11ff000
    u.mem_write(sp, struct.pack('<III', 0x11fff00, 0x123, buffer))
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x4023a0, 0x11fff00, count=10000000)
    assert stopped == [0x4024ad], 'did not stop at loop boundary'
    expected_offsets = list(range(0, 0x40000, 32)) if scenario != 'three_failures_abort' else [0, 32]
    assert copies == expected_offsets
    assert delays == [10]*len(copies)
    assert len(requests) == {'success': 8192, 'two_failures_then_success': 8194,
                             'three_failures_abort': 5, 'separated_failures_reset': 8196}[scenario]
    if scenario == 'three_failures_abort':
        assert requests[-3:] == [(0x40, False)]*3
    for offset in copies:
        assert bytes(u.mem_read(buffer+offset, 32)) == bytes((offset+i)&255 for i in range(32))
    results.append({'scenario': scenario, 'synthetic_requests': len(requests),
                    'successful_copies': len(copies), 'first_offset': hex(copies[0]),
                    'last_offset': hex(copies[-1]), 'delay_arguments': sorted(set(delays)),
                    'matches': True})
print(json.dumps({'artifact': name+'.exe', 'sha256': digest,
                  'entry_va': '0x4023a0', 'stop_va': '0x4024ad',
                  'stubs': {'0x41dab0': 'runtime prologue', '0x40ea95': 'UI progress no-op',
                            '0x401db2': 'synthetic block response; NO transport',
                            '0x41c040': 'byte copy', '0x40cce9': 'record delay; NO sleep/OS'},
                  'results': results, 'synthetic_only': True}, indent=2))
