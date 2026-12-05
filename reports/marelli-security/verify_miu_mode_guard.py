"""Original MIU zero-initialization and identity/mode guard; no serial/OS.
Usage: python verify_miu_mode_guard.py /path/to/GuzziOnBoard
No connection or complete entrypoint runs; all paths stop at bounded VAs.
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
name = 'IAWMIUWriter_V0.01'
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools'/(name+'.zip')) as z:
    data = z.read(name+'.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == 'c7e37a07bc447b00be993a8471272e6b23bf62b47bd9e7c1be263696bbe4fe36'
pe = pefile.PE(data=data)
def emulator():
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    return u
sp, obj = 0x11ff000, 0x1100000
u = emulator()
u.mem_write(sp-128, b'\xa5'*128)
def init_hook(uc, address, size, user):
    stack = uc.reg_read(UC_X86_REG_ESP)
    ret = struct.unpack('<I', uc.mem_read(stack, 4))[0]
    uc.reg_write(UC_X86_REG_ESP, stack+4)
    uc.reg_write(UC_X86_REG_EIP, ret)
u.hook_add(UC_HOOK_CODE, init_hook, begin=0x426d90, end=0x426d90)
u.reg_write(UC_X86_REG_ESP, sp)
u.emu_start(0x4042fb, 0x404314, count=1000)
base = sp-72
assert u.reg_read(UC_X86_REG_ESP) == base
assert bytes(u.mem_read(base, 64)) == bytes(64)
rows = []
for match, mode, initial, expected in [(True, 1, 1, 1), (True, 2, 1, 0),
                                      (True, 0, 1, 0), (False, 2, 1, 1),
                                      (False, 2, 0, 0)]:
    u = emulator()
    # Runtime temporary pointer occupies the slot below caller's base SP.
    u.mem_write(sp-4, struct.pack('<I', 0x4299c6 if match else 0x1001000))
    u.mem_write(0x1001000, 'OTHER'.encode('utf-16le')+b'\0\0')
    u.mem_write(sp+0x4c, struct.pack('<I', obj))
    u.mem_write(sp+0x28, struct.pack('<I', initial))
    u.mem_write(obj+0x6b, struct.pack('<I', mode))
    def hook(uc, address, size, user):
        if address in (0x404ccb, 0x404dc5):
            uc.emu_stop()
            return
        assert address not in (0x40282c, 0x4067b4), 'transport forbidden'
        if address not in (0x407040, 0x4070b0):
            return
        stack = uc.reg_read(UC_X86_REG_ESP)
        ret = struct.unpack('<I', uc.mem_read(stack, 4))[0]
        # Synthetic string-temporary base=0, and explicit one-argument cleanup.
        uc.reg_write(UC_X86_REG_EAX, 0)
        uc.reg_write(UC_X86_REG_ESP, stack+(8 if address == 0x4070b0 else 4))
        uc.reg_write(UC_X86_REG_EIP, ret)
    u.hook_add(UC_HOOK_CODE, hook)
    u.reg_write(UC_X86_REG_ESP, sp-4)
    u.emu_start(0x404c82, 0x11fff00, count=10000)
    target = 0x404dc5 if expected else 0x404ccb
    assert u.reg_read(UC_X86_REG_EIP) == target
    assert u.reg_read(UC_X86_REG_ESP) == sp
    actual = struct.unpack('<I', u.mem_read(sp+0x28, 4))[0]
    assert actual == expected
    rows.append({'matches_IAWMIU_literal': match, 'mode': mode, 'initial_local': initial,
                 'result_local': actual, 'stop_va': hex(target), 'matches': True})
print(json.dumps({'artifact': name+'.exe', 'sha256': digest, 'synthetic_only': True,
    'initialization': {'entry_va': '0x4042fb', 'stop_va': '0x404314',
        'zeroed_local_bytes': 64, 'hook': '0x426d90 runtime prologue', 'matches': True},
    'guard_entry_va': '0x404c82', 'literal_va': '0x4299c6',
    'guard_hooks': {'0x407040': 'temporary string base zero', '0x4070b0': 'temporary cleanup pop one argument'},
    'original_utf16_compare_executed': '0x407070', 'guard_cases': rows}, indent=2))
