"""MIU Writer isolated builders and host loop, no transport/OS/PE startup.
Usage: python verify_miu_writer_memory.py /path/to/GuzziOnBoard
Builder cases STOP before transmit. Host-loop cases stub all protocol helpers.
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
source, obj, sp, stop = 0x1001000, 0x1100000, 0x11ff000, 0x11fff00
synthetic = bytes(range(256))*1280
builders = []
for label, entry, args, expected in [
    ('download', 0x406b7a, [0x123, 0x20000, 0x33, 0x30000], bytes.fromhex('3402000033030000')),
    ('download_byte_order', 0x406b7a, [0x123, 0x123456, 0x7a, 0x789abc], bytes.fromhex('341234567a789abc')),
    ('range_31_02', 0x403c88, [0x123, 0x20000, 0x4ffff], bytes.fromhex('310202000004ffff')),
    ('range_31_01', 0x406389, [0x123, 0x20000, 0x4ffff, 0x1234], bytes.fromhex('310102000004ffff1234')),
    ('transfer_exit', 0x405537, [0x123], b'\x37'),
    ('first_block', 0x405e81, [0x123, source, 0x1fff8, 128, 0], b'\x36'+synthetic[0x1fff8:0x20078]),
    ('last_block', 0x405e81, [0x123, source, 0x4fff8, 8, 0], b'\x36'+synthetic[0x4fff8:0x50000]),
]:
    u = emulator()
    u.mem_write(source, synthetic)
    observed = []
    def hook(uc, address, size, user):
        stack = uc.reg_read(UC_X86_REG_ESP)
        if address == 0x40282c:
            handle, mode, pointer, length = struct.unpack('<4I', uc.mem_read(stack+4, 16))
            assert (handle, mode) == (0x123, 2)
            observed.append(bytes(uc.mem_read(pointer, length)))
            uc.emu_stop()
            return
        if address not in (0x426d90, 0x425fc0):
            return
        ret = struct.unpack('<I', uc.mem_read(stack, 4))[0]
        count = 0
        if address == 0x425fc0:
            src, dest, length = struct.unpack('<3I', uc.mem_read(stack+4, 12))
            uc.mem_write(dest, bytes(uc.mem_read(src, length)))
            count = 3
        uc.reg_write(UC_X86_REG_ESP, stack+4+4*count)
        uc.reg_write(UC_X86_REG_EIP, ret)
    u.hook_add(UC_HOOK_CODE, hook)
    u.mem_write(sp, struct.pack('<'+'I'*(len(args)+1), stop, *args))
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(entry, stop, count=100000)
    assert u.reg_read(UC_X86_REG_EIP) == 0x40282c
    assert observed == [expected]
    builders.append({'case': label, 'entry_va': hex(entry), 'payload': expected.hex(), 'matches': True})
loops = []
for label, negotiated, fail_block, exit_result in [
    ('success_negotiated_1', 1, False, 1),
    ('success_negotiated_255', 255, False, 1),
    ('download_zero', 0, False, 1),
    ('download_negative', -1, False, 1),
    ('first_block_failure', 128, True, 1),
    ('exit_failure', 128, False, 0),
]:
    u = emulator()
    u.mem_write(obj+0x49, struct.pack('<II', source, 0x1fff8))
    blocks, downloads, exits, sleeps = [], [], [], []
    def hook(uc, address, size, user):
        assert address not in (0x40282c, 0x4067b4), 'transport/parser forbidden in host-loop tests'
        counts = {0x426d90: 0, 0x416ea3: 5, 0x406b7a: 4,
                  0x405e81: 5, 0x405537: 1, 0x41499a: 1}
        if address not in counts:
            return
        stack = uc.reg_read(UC_X86_REG_ESP)
        words = struct.unpack('<'+'I'*(counts[address]+1), uc.mem_read(stack, 4*(counts[address]+1)))
        ret, args = words[0], words[1:]
        value = 0
        if address == 0x406b7a:
            assert args == (0x123, 0x20000, 0x33, 0x30000)
            downloads.append(list(args))
            value = negotiated
        elif address == 0x405e81:
            handle, buffer, offset, length, outptr = args
            assert (handle, buffer, outptr) == (0x123, source, 0)
            blocks.append((offset, length))
            value = 0 if fail_block else 1
        elif address == 0x405537:
            assert args == (0x123,)
            exits.append(list(args))
            value = exit_result
        elif address == 0x41499a:
            sleeps.append(args[0])
        uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
        uc.reg_write(UC_X86_REG_ESP, stack+4*len(words))
        uc.reg_write(UC_X86_REG_EIP, ret)
    u.hook_add(UC_HOOK_CODE, hook)
    u.mem_write(sp, struct.pack('<III', stop, 0x123, obj))
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x4055b6, stop, count=1000000)
    assert u.reg_read(UC_X86_REG_EIP) == stop
    assert u.reg_read(UC_X86_REG_ESP) == sp+12
    expected = int(negotiated > 0 and not fail_block and exit_result != 0)
    assert u.reg_read(UC_X86_REG_EAX) == expected
    assert len(downloads) == 1
    if negotiated <= 0:
        assert not blocks and not exits and not sleeps
    else:
        expected_blocks = [(0x1fff8, 128)] if fail_block else [(o, min(128, 0x50000-o)) for o in range(0x1fff8, 0x50000, 128)]
        assert blocks == expected_blocks
        assert len(exits) == 1 and sleeps == [50]
    loops.append({'case': label, 'entry_va': '0x4055b6', 'negotiated_result': negotiated,
        'return': expected, 'block_count': len(blocks),
        'first_block': list(blocks[0]) if blocks else None,
        'last_block': list(blocks[-1]) if blocks else None,
        'total_data_bytes': sum(n for _, n in blocks), 'exit_calls': len(exits),
        'sleep_arguments': sleeps, 'matches': True})
print(json.dumps({'artifact': name+'.exe', 'sha256': digest, 'synthetic_only': True,
    'builder_stop_before_transmit': '0x40282c',
    'builder_hooks': {'0x426d90': 'runtime prologue', '0x425fc0': 'copy bytes'},
    'loop_hooks': {'0x426d90': 'runtime prologue', '0x416ea3': 'UI',
        '0x406b7a': 'download helper synthetic result', '0x405e81': 'block helper synthetic result',
        '0x405537': 'exit helper synthetic result', '0x41499a': 'sleep'},
    'builders': builders, 'loops': loops}, indent=2))
