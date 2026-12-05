"""Isolated MIUG3 key arithmetic, replacing only generic runtime list push/pop.
Usage: python verify_miug3_key.py /path/to/GuzziOnBoard
No OS, PE entrypoint, adapters or serial I/O. Generated pairs are synthetic.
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
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP, UC_X86_REG_EAX
from seed_key import miug3_key_from_seed

root = Path(sys.argv[1])
results = []
for name, entry, prologue, push_va, pop_va in [
    ('IAWMIUG3Writer_V0.06', 0x403218, 0x426800, 0x4039dc, 0x4068e1),
    ('IAWMIUG3Reader_V0.05', 0x40245d, 0x41cb50, 0x40293e, 0x404916),
    ('IAWMIUG3EEPROMTool_V0.02', 0x40265f, 0x41d100, 0x4029ff, 0x404a1c),
]:
    with zipfile.ZipFile(root/'vendor/guzzidiag/tools'/f'{name}.zip') as z:
        data = z.read(name + '.exe')
    expected_hashes = json.loads((Path(__file__).parent/'expanded-provenance.json').read_text())['artifacts']
    expected_hash = next(a['sha256'] for a in expected_hashes if a['member'] == name+'.exe')
    assert hashlib.sha256(data).hexdigest() == expected_hash, 'Unexpected PE version'
    pe = pefile.PE(data=data)
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x20000)
    values = []

    def hook(uc, address, size, user):
        sp = uc.reg_read(UC_X86_REG_ESP)
        if address not in (prologue, push_va, pop_va):
            return
        ret = struct.unpack('<I', uc.mem_read(sp, 4))[0]
        extra = 0
        if address == push_va:
            values.append(struct.unpack('<I', uc.mem_read(sp+4, 4))[0] & 0xFFFF)
            extra = 4
        elif address == pop_va:
            assert values, 'list stack underflow'
            uc.reg_write(UC_X86_REG_EAX, values.pop())
        uc.reg_write(UC_X86_REG_ESP, sp+4+extra)
        uc.reg_write(UC_X86_REG_EIP, ret)

    u.hook_add(UC_HOOK_CODE, hook)
    rng = random.Random(0x6A3)
    seeds = [bytes(4), bytes.fromhex('ffffffff'), bytes.fromhex('12345678')]
    seeds += [rng.getrandbits(32).to_bytes(4, 'big') for _ in range(1000)]
    examples = []
    for seed in seeds:
        values.clear()
        u.mem_write(0x1001200, struct.pack('<II', 0x1001000, 0x1001100))
        u.mem_write(0x1001000, struct.pack('<4I', *seed))
        sp = 0x101f000
        u.mem_write(sp, struct.pack('<III', 0x101ff00, 0x1001200, 0x1001204))
        u.reg_write(UC_X86_REG_ESP, sp)
        u.emu_start(entry, 0x101ff00, count=100000)
        assert u.reg_read(UC_X86_REG_EIP) == 0x101ff00
        assert not values, 'unbalanced list emulation'
        actual = bytes(struct.unpack('<4I', u.mem_read(0x1001100, 16)))
        assert actual == miug3_key_from_seed(seed), (seed.hex(), actual.hex(), miug3_key_from_seed(seed).hex())
        if len(examples) < 3:
            examples.append({'synthetic_seed': seed.hex(), 'emulated_key': actual.hex()})
    results.append({'artifact': name+'.exe', 'sha256': hashlib.sha256(data).hexdigest(),
                    'va': hex(entry), 'matching_inputs': len(seeds),
                    'hooks': {hex(prologue): 'runtime prologue no-op', hex(push_va): '16-bit list push',
                              hex(pop_va): '16-bit list pop'},
                    'synthetic_examples_not_captures': examples})
print(json.dumps(results, indent=2))
