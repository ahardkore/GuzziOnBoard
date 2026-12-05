"""Isolated 15x checksum-loop experiment; synthetic buffers only, no device I/O.
Run with GuzziOnBoard checkout as argv[1]. Requires pefile, unicorn.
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

archive = Path(sys.argv[1]) / 'vendor/guzzidiag/tools/IAW15xWriter_V0.27.zip'
with zipfile.ZipFile(archive) as z:
    data = z.read(next(n for n in z.namelist() if n.lower().endswith('.exe')))
assert hashlib.sha256(data).hexdigest() == '69efcb0fd137931e660fd378a3c568a2cf668b14a9af6521c274ed13f521c022', 'Unexpected PE version'
pe = pefile.PE(data=data)
u = Uc(UC_ARCH_X86, UC_MODE_32)
u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage + 4095) & ~4095)
u.mem_write(0x400000, pe.get_memory_mapped_image())
u.mem_map(0x1000000, 0x40000)
# Skip ONLY the UI logging call at 0x40391a, balancing its single pushed argument.
def hook(uc, address, size, user):
    if address == 0x40391a:
        uc.reg_write(UC_X86_REG_ESP, uc.reg_read(UC_X86_REG_ESP) + 4)
        uc.reg_write(UC_X86_REG_EIP, 0x40391f)
u.hook_add(UC_HOOK_CODE, hook)
rng = random.Random(0x15)
results = []
for start in (0x1000, 0x1280, 0x3f80, 0x4000):
    for _ in range(6):
        image = bytearray(rng.randbytes(0x10000))
        lower = start & 0xff00
        total = sum(int.from_bytes(image[i:i+2], 'big') for i in range(lower, 0x10000, 2)) & 0xffff
        target = int.from_bytes(image[0xbffc:0xbffe], 'big')
        old = int.from_bytes(image[0xbffe:0xc000], 'big')
        expected = (old + target - total) & 0xffff
        sp, obj, buf = 0x103f000, 0x1000000, 0x1010000
        u.mem_write(buf, bytes(image))
        u.mem_write(obj, struct.pack('<4I', 0, buf, 0, start))
        u.mem_write(sp, bytes(0x80))
        u.mem_write(sp + 0x34, struct.pack('<I', obj))
        u.mem_write(sp + 0x10, struct.pack('<I', target))
        u.reg_write(UC_X86_REG_ESP, sp)
        u.emu_start(0x40389a, 0x40399e, count=2000000)
        assert u.reg_read(UC_X86_REG_EIP) == 0x40399e
        actual = int.from_bytes(u.mem_read(buf + 0xbffe, 2), 'big')
        assert actual == expected, (start, actual, expected)
        modified = u.mem_read(buf, 0x10000)
        assert modified[:0xbffe] == image[:0xbffe] and modified[0xc000:] == image[0xc000:]
        new_total = sum(int.from_bytes(modified[i:i+2], 'big') for i in range(lower, 0x10000, 2)) & 0xffff
        assert new_total == target
        results.append({'synthetic_start': hex(start), 'target': hex(target), 'old_sum': hex(total),
                        'old_correction': hex(old), 'new_correction': hex(actual)})
print(json.dumps({'status': 'synthetic emulation only; no stock read or second tool',
                  'matching_cases': len(results), 'cases': results}, indent=2))
