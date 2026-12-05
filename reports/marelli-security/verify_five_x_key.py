"""Emulate isolated arithmetic only. Does not run PE entrypoints or OS/serial code.

Usage: python verify_five_x_key.py /path/to/GuzziOnBoard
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
from seed_key import five_x_key_from_seed, mbc1_reader_key_from_seed

ROOT = Path(sys.argv[1])
CASES = [('IAW5xWriter_V0.24', 0x404b2f, 0), ('IAW5xReader_V0.28', 0x4030b8, 0), ('IAWMIUReader_V0.01', 0x4027d9, 0), ('IAWMBC1Reader_V0.01', 0x404560, 1), ('IAWMIUG3Reader_V0.05', 0x4028a0, 1), ('IAWMIUG3EEPROMTool_V0.02', 0x402961, 1)]
EXPECTED_SHA256 = {'IAW5xWriter_V0.24': '77207c5ad99454791718897b5554c4ba2db32bb40227d8854b41ce2725d1df16', 'IAW5xReader_V0.28': 'c46a632275fdee821abf38465546241d96f37d04544297070a070bbe7bc796d9', 'IAWMIUReader_V0.01': '5f1dc70e03d92e7fad223ebe782578193fb61d60362ac819aac11f60b9577d7c'}
EXPECTED_SHA256['IAWMBC1Reader_V0.01'] = 'df7ca34e5012562a036eae636440318eff3d236bf4e7d37a632aa017f79545da'
EXPECTED_SHA256['IAWMIUG3Reader_V0.05'] = 'bd2d9096544ab14b19ad14d4b740c4153eca9c00598446704f71c400a952f69a'
EXPECTED_SHA256['IAWMIUG3EEPROMTool_V0.02'] = '1978d2ad23a5ae9ea086876cff0a5f1d277852113c24c9ba3c248715035efa5c'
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
        expected = (mbc1_reader_key_from_seed if variant else five_x_key_from_seed)(seed)
        assert actual == expected, (name, seed.hex(), actual.hex(), expected.hex())
        if len(examples) < 3:
            examples.append({'synthetic_seed': seed.hex(), 'emulated_key': actual.hex()})
    results.append({'archive': archive.name, 'archive_sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
                    'member': member, 'sha256': hashlib.sha256(data).hexdigest(),
                    'va': hex(address), 'variant': variant, 'matching_inputs': len(seeds),
                    'synthetic_examples_not_captures': examples})
print(json.dumps(results, indent=2))
