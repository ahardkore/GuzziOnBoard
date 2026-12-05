"""Emulate isolated arithmetic only. Does not run PE entrypoints or OS/serial code.

Usage: python verify_seed_key.py /path/to/GuzziOnBoard
Requires pefile and unicorn. Generated vectors are NOT captured ECU pairs.
"""
import hashlib
import json
from pathlib import Path
import random
import struct
import sys
import zipfile

import pefile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP
from seed_key import key_from_seed

ROOT = Path(sys.argv[1])
CASES = [
    ('IAW7SMWriter_V0.08', 0x402CAF, 1),
    ('IAW7SMWriter_V0.08', 0x403190, 2),
    ('IAW7SMReader_V0.03', 0x403B56, 1),
]
EXPECTED_SHA256 = {'IAW7SMEEPROMTool_V0.01': '145c6132385b226ec81c4bc513e1894b373373dc27c221ada10a6ddaf32e3e37', 'IAW7SMReader_V0.03': '1fa5f785e2f960aa59e32301ab09ae2fbbdf260fc00f069c33a48b0d848bf227', 'IAW7SMWriter_V0.08': 'e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249'}
results = []
for name, address, variant in CASES:
    archive = ROOT / 'vendor/guzzidiag/tools' / (name + '.zip')
    with zipfile.ZipFile(archive) as z:
        member = next(n for n in z.namelist() if n.lower().endswith('.exe'))
        data = z.read(member)
    assert hashlib.sha256(data).hexdigest() == EXPECTED_SHA256[name], 'Unexpected PE version'
    pe = pefile.PE(data=data)
    uc = Uc(UC_ARCH_X86, UC_MODE_32)
    base = pe.OPTIONAL_HEADER.ImageBase
    uc.mem_map(base, (pe.OPTIONAL_HEADER.SizeOfImage + 4095) & ~4095)
    uc.mem_write(base, pe.get_memory_mapped_image())
    uc.mem_map(0x1000000, 0x20000)
    # ABI: input/output are pointers to pointers to four DWORD byte values.
    inp, out, inref, outref = 0x1001000, 0x1001100, 0x1001200, 0x1001204
    uc.mem_write(inref, struct.pack('<II', inp, out))
    rng = random.Random(0x7A0)
    seeds = [bytes(4), bytes.fromhex('ffffffff'), bytes.fromhex('12345678')]
    seeds += [rng.getrandbits(32).to_bytes(4, 'big') for _ in range(1000)]
    examples = []
    for seed in seeds:
        uc.mem_write(inp, struct.pack('<4I', *seed))
        uc.mem_write(out, bytes(16))
        sp = 0x101F000
        uc.mem_write(sp, struct.pack('<III', 0x101FF00, inref, outref))
        uc.reg_write(UC_X86_REG_ESP, sp)
        uc.emu_start(address, 0x101FF00, count=100000)
        assert uc.reg_read(UC_X86_REG_EIP) == 0x101FF00, 'instruction limit'
        actual = bytes(struct.unpack('<4I', uc.mem_read(out, 16)))
        expected = key_from_seed(seed, variant)
        assert actual == expected, (name, seed.hex(), actual.hex(), expected.hex())
        if len(examples) < 3:
            examples.append({'synthetic_seed': seed.hex(), 'emulated_key': actual.hex()})
    results.append({'archive': archive.name, 'archive_sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
                    'member': member, 'sha256': hashlib.sha256(data).hexdigest(),
                    'va': hex(address), 'variant': variant, 'matching_inputs': len(seeds),
                    'synthetic_examples_not_captures': examples})
print(json.dumps(results, indent=2))
