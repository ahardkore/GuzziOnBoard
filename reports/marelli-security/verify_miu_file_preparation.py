"""Isolated original MIU file preparation/encoding; no file I/O, OS or ECU.
Usage: python verify_miu_file_preparation.py /path/to/GuzziOnBoard
Preparation starts after file-validation and stops before encoding; encoding
is tested independently. No new checksum acceptance claim is made.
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
from transfer_transform import encode_transfer_region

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
prefix = bytes.fromhex('c20716336febb01d')
preparations = []
for label, original in [('zeros', bytes(0x50000)), ('ff', b'\xff'*0x50000),
                         ('pattern', bytes(range(256))*1280)]:
    u = emulator()
    u.mem_write(source, original)
    u.mem_write(obj+0x49, struct.pack('<I', source))
    u.mem_write(obj+0x6b, struct.pack('<I', 1))
    u.mem_write(sp+0x28, struct.pack('<I', obj))
    u.mem_write(sp+0x0c, struct.pack('<II', 0x50000, 0))
    observed = []
    def prep_hook(uc, address, size, user):
        stack = uc.reg_read(UC_X86_REG_ESP)
        if address == 0x4022fa:
            pointer, length = struct.unpack('<II', uc.mem_read(stack+4, 8))
            observed.append((pointer, length))
            uc.emu_stop()
        elif address == 0x407eb6:
            ret = struct.unpack('<I', uc.mem_read(stack, 4))[0]
            uc.reg_write(UC_X86_REG_ESP, stack+20)
            uc.reg_write(UC_X86_REG_EIP, ret)
        else:
            raise AssertionError('transport forbidden')
    for address in (0x4022fa, 0x407eb6, 0x40282c):
        u.hook_add(UC_HOOK_CODE, prep_hook, begin=address, end=address)
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x405962, stop, count=10000000)
    assert u.reg_read(UC_X86_REG_EIP) == 0x4022fa
    assert observed == [(source+0x1fff8, 0x30008)]
    expected = bytearray(original)
    expected[0x4ffe0:0x4ffe2] = b'\xff\xff'
    expected[0x1fff8:0x20000] = prefix
    assert bytes(u.mem_read(source, len(original))) == expected
    word = struct.unpack('<H', u.mem_read(obj+0x5d, 2))[0]
    assert word == sum(original[0x20000:0x4ffff]) & 0xffff
    fields = [struct.unpack('<I', u.mem_read(obj+offset, 4))[0] for offset in (0x4d, 0x51, 0x55, 0x59)]
    assert fields == [0x1fff8, 0x30008, 0x20000, 0x4ffff]
    preparations.append({'case': label, 'entry_va': '0x405962', 'stop_before_encode': '0x4022fa',
        'host_word_before_overwrite': word, 'prefix_plaintext': prefix.hex(),
        'encoded_source_offset': fields[0], 'encoded_length': fields[1],
        'range_start': fields[2], 'range_end_inclusive': fields[3], 'matches': True})
encodings = []
inputs = [bytes(range(256)), bytes(v for v in range(256) for _ in range(8))]
inputs += [bytes((i*37+11)&255 for i in range(n)) for n in (0, 1, 7, 8, 9, 15, 16, 17, 257)]
for raw in inputs:
    u = emulator()
    u.mem_write(source-16, b'\xa5'*16+raw+b'\x5a'*16)
    def prologue(uc, address, size, user):
        stack = uc.reg_read(UC_X86_REG_ESP)
        ret = struct.unpack('<I', uc.mem_read(stack, 4))[0]
        uc.reg_write(UC_X86_REG_ESP, stack+4)
        uc.reg_write(UC_X86_REG_EIP, ret)
    u.hook_add(UC_HOOK_CODE, prologue, begin=0x426d90, end=0x426d90)
    u.mem_write(sp, struct.pack('<III', stop, source, len(raw)))
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x4022fa, stop, count=1000000)
    assert u.reg_read(UC_X86_REG_EIP) == stop
    assert u.reg_read(UC_X86_REG_ESP) == sp+12
    actual = bytes(u.mem_read(source, len(raw)))
    assert actual == encode_transfer_region(raw)
    assert bytes(u.mem_read(source-16, 16)) == b'\xa5'*16
    assert bytes(u.mem_read(source+len(raw), 16)) == b'\x5a'*16
    encodings.append({'length': len(raw), 'input_sha256': hashlib.sha256(raw).hexdigest(),
        'output_sha256': hashlib.sha256(actual).hexdigest(), 'matches': True})
print(json.dumps({'artifact': name+'.exe', 'sha256': digest, 'synthetic_only': True,
    'preparation_hook': {'0x407eb6': 'UI update only'},
    'encoding_hook': {'0x426d90': 'runtime prologue only'},
    'original_byte_helpers_and_ror_executed': True,
    'shared_transcription': 'transfer_transform.encode_transfer_region',
    'prepared_prefix_encoded': encode_transfer_region(prefix).hex(), 'exhaustive_value_position_pairs': 2048,
    'preparations': preparations, 'encoding_cases': encodings}, indent=2))
