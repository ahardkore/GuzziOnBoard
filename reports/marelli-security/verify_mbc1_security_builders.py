"""Offline MBC1 security payload checks; stop BEFORE transmit, never receive.

Usage: python verify_mbc1_security_builders.py /path/to/GuzziOnBoard
Synthetic keys only. This is not a programming sequence or accepted capture.
"""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile
import pefile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP

name = 'IAWMBC1Reader_V0.01'
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools'/f'{name}.zip') as z:
    data = z.read(name+'.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == 'df7ca34e5012562a036eae636440318eff3d236bf4e7d37a632aa017f79545da'
results = []
for entry, subfunction, expected in [(0x4048ba, 9, '2709'),
                                     (0x401af8, 10, '270a12343754')]:
    pe = pefile.PE(data=data)
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x20000)
    ref, slots = 0x1001000, 0x1001100
    u.mem_write(ref, struct.pack('<I', slots))
    u.mem_write(slots, struct.pack('<4I', 0x12, 0x34, 0x37, 0x54))
    observed = []

    def hook(uc, address, size, user):
        sp = uc.reg_read(UC_X86_REG_ESP)
        if address == 0x41d6b0:
            ret = struct.unpack('<I', uc.mem_read(sp, 4))[0]
            uc.reg_write(UC_X86_REG_ESP, sp+4)
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif address == 0x4040a6:
            pointer, length = struct.unpack('<II', uc.mem_read(sp+12, 8))
            observed.append(bytes(uc.mem_read(pointer, length)).hex())
            uc.emu_stop()

    u.hook_add(UC_HOOK_CODE, hook)
    sp = 0x101f000
    u.mem_write(sp, struct.pack('<4I', 0x101ff00, 0x123, subfunction, ref))
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(entry, 0x101ff00, count=100000)
    assert observed == [expected], (hex(entry), observed)
    assert u.reg_read(UC_X86_REG_EIP) == 0x4040a6
    # `matches` is computed from the comparison above, not asserted into
    # existence: a hardcoded True here would survive any change to `expected`
    matches = observed == [expected]
    assert matches, (hex(entry), observed, expected)
    results.append({'entry_va': hex(entry), 'stop_before_transmit_va': '0x4040a6',
                    'synthetic_payload': observed[0],
                    'expected': expected, 'matches': matches})

# The payloads are the emitted 27-service request, not the key: the seed->key
# arithmetic is transcribed in seed_key.py and checked against emulation by
# verify_seed_key.py over 1003 seeds. Two emulated cases here is thin, and the
# result states what they do and do not show rather than implying coverage.
assert len(results) == 2
assert [r['synthetic_payload'] for r in results] == ['2709', '270a12343754']
print(json.dumps({'artifact': name+'.exe', 'sha256': digest,
                  'hook': '0x41d6b0 runtime prologue only',
                  'not_captures': True, 'results': results}, indent=2))
