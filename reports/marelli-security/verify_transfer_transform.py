"""Hash-guarded offline 7SM transform verification. No OS or transport execution.

Usage: python verify_transfer_transform.py /path/to/GuzziOnBoard
Only runtime prologue 0x427f80 is skipped. Byte read/write and ROR8 execute
unaltered from the PE. Tests are synthetic, not captures or stock images.
"""
import hashlib
import json
from pathlib import Path
import random
import struct
import sys
import zipfile

import pefile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP
from transfer_transform import encode_transfer_region

root = Path(sys.argv[1])
name = 'IAW7SMWriter_V0.08'
with zipfile.ZipFile(root/'vendor/guzzidiag/tools'/f'{name}.zip') as archive:
    data = archive.read(name+'.exe')
expected_hash = 'e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249'
assert hashlib.sha256(data).hexdigest() == expected_hash, 'Unexpected PE version'
pe = pefile.PE(data=data)
u = Uc(UC_ARCH_X86, UC_MODE_32)
u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
u.mem_write(0x400000, pe.get_memory_mapped_image())
u.mem_map(0x1000000, 0x200000)


def skip_prologue(uc, address, size, user):
    sp = uc.reg_read(UC_X86_REG_ESP)
    ret = struct.unpack('<I', uc.mem_read(sp, 4))[0]
    uc.reg_write(UC_X86_REG_ESP, sp+4)
    uc.reg_write(UC_X86_REG_EIP, ret)


u.hook_add(UC_HOOK_CODE, skip_prologue, begin=0x427f80, end=0x427f80)
ptr, sp, sentinel = 0x1000103, 0x11ff000, 0x11fff00
rng = random.Random(0x7A07)
cases = [(f'all_positions_byte_{value:02x}', bytes([value])*8) for value in range(256)]
cases += [(f'length_{length}', bytes(rng.getrandbits(8) for _ in range(length)))
          for length in (0, 1, 2, 7, 8, 9, 15, 16, 17, 127, 128, 129, 1023)]
cases.append(('full_synthetic_window_6000_affff', bytes(range(256))*0xaa0))
results = []
for label, original in cases:
    u.mem_write(ptr-16, b'\xa5'*16 + original + b'\x5a'*16)
    u.mem_write(sp, struct.pack('<III', sentinel, ptr, len(original)))
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x403d93, sentinel, count=100000000)
    assert u.reg_read(UC_X86_REG_EIP) == sentinel, (label, 'instruction limit')
    assert u.reg_read(UC_X86_REG_ESP) == sp+12, (label, 'stack imbalance')
    actual = bytes(u.mem_read(ptr, len(original))) if original else b''
    expected = encode_transfer_region(original)
    assert actual == expected, label
    assert bytes(u.mem_read(ptr-16, 16)) == b'\xa5'*16, label
    assert bytes(u.mem_read(ptr+len(original), 16)) == b'\x5a'*16, label
    results.append({'case': label, 'length': len(original), 'matches': True,
                    'output_sha256': hashlib.sha256(actual).hexdigest()})
print(json.dumps({'artifact': name+'.exe', 'sha256': expected_hash,
                  'entry_va': '0x403d93', 'rotate_va': '0x405568',
                  'hook': '0x427f80 runtime prologue only',
                  'byte_helpers_executed_unmodified': ['0x4270e0', '0x4270f0'],
                  'exhaustive_byte_position_pairs': 2048,
                  'buffer_cases': len(results), 'synthetic_only': True,
                  'results': results}, indent=2))
