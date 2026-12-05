"""MIUG3 Reader host-loop tests with synthetic responses; no OS or transport.
Usage: python verify_miug3_read_loop.py /path/to/GuzziOnBoard
Includes failure paths to test whether the routine's return means completeness.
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

name = 'IAWMIUG3Reader_V0.05'
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools'/f'{name}.zip') as z:
    data = z.read(name+'.exe')
digest = hashlib.sha256(data).hexdigest()
artifacts = json.loads((Path(__file__).parent/'expanded-provenance.json').read_text())['artifacts']
assert digest == next(a['sha256'] for a in artifacts if a['member'] == name+'.exe')
results = []
for scenario in ('success', 'setup_failure', 'three_block_failures', 'two_failures_then_success'):
    pe = pefile.PE(data=data)
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    buffer, sp, sentinel = 0x1001000, 0x11ff000, 0x11fff00
    attempts, copies, setup = [], [], []
    failures = [0]

    def hook(uc, address, size, user):
        arities = {0x41cb50: 0, 0x403cb6: 3, 0x402310: 5,
                   0x41b250: 3, 0x40dc85: 5}
        if address not in arities:
            return
        stack = uc.reg_read(UC_X86_REG_ESP)
        words = struct.unpack('<'+'I'*(arities[address]+1), uc.mem_read(stack, 4*(arities[address]+1)))
        ret, args = words[0], words[1:]
        if address == 0x403cb6:
            assert args == (0x123, 0x23, 0)
            setup.append(True)
            uc.reg_write(UC_X86_REG_EAX, 0 if scenario == 'setup_failure' else 1)
        elif address == 0x402310:
            handle, selector, addr, count, flag = args
            assert (handle, selector, flag) == (0x123, 0x23, 0)
            assert 0xc00000 <= addr < 0xc80000 and 0 < count <= 240
            fail = scenario == 'three_block_failures' or (scenario == 'two_failures_then_success' and failures[0] < 2)
            if fail:
                failures[0] += 1
            attempts.append((addr, count, not fail))
            uc.mem_write(0x423b25, bytes((addr+i)&255 for i in range(count)))
            uc.reg_write(UC_X86_REG_EAX, 0 if fail else 1)
        elif address == 0x41b250:
            source, dest, length = args
            assert source == 0x423b25
            assert dest == buffer+sum(n for _, n in copies)
            copies.append((dest-buffer, length))
            uc.mem_write(dest, bytes(uc.mem_read(source, length)))
        uc.reg_write(UC_X86_REG_ESP, stack+4*len(words))
        uc.reg_write(UC_X86_REG_EIP, ret)

    u.hook_add(UC_HOOK_CODE, hook)
    u.mem_write(sp, struct.pack('<III', sentinel, 0x123, buffer))
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x4026b6, sentinel, count=10000000)
    assert u.reg_read(UC_X86_REG_EIP) == sentinel
    assert u.reg_read(UC_X86_REG_ESP) == sp+12
    assert setup == [True]
    assert u.reg_read(UC_X86_REG_EAX) == 1, 'observed return is unconditionally success'
    expected = []
    if scenario in ('success', 'two_failures_then_success'):
        expected = [(offset, min(240, 0x80000-offset)) for offset in range(0, 0x80000, 240)]
    assert copies == expected
    assert len(attempts) == {'success': 2185, 'setup_failure': 0,
                              'three_block_failures': 3, 'two_failures_then_success': 2187}[scenario]
    assert [(a-0xc00000, n) for a, n, ok in attempts if ok] == expected
    if scenario == 'three_block_failures':
        assert attempts == [(0xc00000, 240, False)]*3
    if expected:
        assert bytes(u.mem_read(buffer, 0x80000)) == bytes(range(256))*0x800
    results.append({'scenario': scenario, 'attempts': len(attempts),
                    'copied_bytes': sum(n for _, n in copies), 'return_value': 1,
                    'last_successful_request': {'address': hex(attempts[-1][0]), 'count': attempts[-1][1]} if expected else None,
                    'matches': True})
print(json.dumps({'artifact': name+'.exe', 'sha256': digest, 'entry_va': '0x4026b6',
                  'stubs': {'0x41cb50': 'runtime prologue', '0x403cb6': 'synthetic setup response',
                            '0x402310': 'synthetic block response', '0x41b250': 'memory copy',
                            '0x40dc85': 'UI progress no-op'},
                  'no_transport_or_os': True, 'synthetic_only': True, 'results': results}, indent=2))
