"""Offline request-builder checks, stopping BEFORE any transmit helper executes.

No PE entrypoints, receive paths or device access. Runtime prologue is skipped; writer copy helper uses explicit byte-copy semantics.
Usage: python verify_memory_builders.py /path/to/GuzziOnBoard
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

root = Path(sys.argv[1])
# Arguments are the recovered stack ABI, not a public flashing API.
cases = [
    ('IAW5xReader_V0.28', 0x4037cf, 0x41dab0, 0x403946,
     [0x123, 0], '100c0c09'),
    ('IAW5xReader_V0.28', 0x401c08, 0x41dab0, 0x403946,
     [0x123, 1], '361100fe020101'),
    ('IAW5xReader_V0.28', 0x401db2, 0x41dab0, 0x403946,
     [0x123, 0x21, 0, 0x20, 1], '362100000020'),
    ('IAW5xReader_V0.28', 0x401db2, 0x41dab0, 0x403946,
     [0x123, 0x21, 0x3ffe0, 0x20, 1], '362103ffe020'),
    ('IAW5xReader_V0.28', 0x4025af, 0x41dab0, 0x403946,
     [0x123, 0xabcd, 0x4000, 0x3ffff], '310100400003ffffabcd'),
    ('IAW5xWriter_V0.24', 0x4031cb, 0x426410, 0x4054b6,
     [0x123, 0x4000, 3, 0x3c000], '340040000303c000'),
    ('IAW5xWriter_V0.24', 0x402737, 0x426410, 0x4054b6,
     [0x123, 0x1000000, 0x4000, 4], '3600010203'),
    ('IAW15xWriter_V0.27', 0x404156, 0x423eb0, 0x4086af,
     [0x123, 0x1000000, 0x1280, 4], '0b720000128000010203010a'),
    ('IAW7SMWriter_V0.08', 0x404551, 0x427f80, 0x403fdd,
     [0x123, 0x6000, 1, 0xaa000], '34006000010aa000'),
    ('IAW7SMReader_V0.03', 0x402175, 0x41bc10, 0x4030b9,
     [0x123, 0, 0xb0000, 0], '35000000000b0000'),
    ('IAW7SMEEPROMTool_V0.01', 0x4042ff, 0x41d450, 0x4038d5,
     [0x123, 0x22, 0], '3522'),
    ('IAW7SMEEPROMTool_V0.01', 0x404410, 0x41d450, 0x4038d5,
     [0x123, 0x24], '3424'),
    ('IAW7SMEEPROMTool_V0.01', 0x4044b1, 0x41d450, 0x4038d5,
     [0x123, 0x22, 0xfe0, 0x20, 0], '3622000fe020'),
    ('IAW7SMWriter_V0.08', 0x407058, 0x427f80, 0x403fdd,
     [0x123, 0xabcd, 0x6000, 0xaffff], '31c50060000affffabcd'),
    ('IAW7SMWriter_V0.08', 0x4029e1, 0x427f80, 0x403fdd,
     [0x123, 0x1000000, 0x6000, 4], '3600010203'),
]
results = []
for name, entry, prologue, transmit, args, expected in cases:
    with zipfile.ZipFile(root/'vendor/guzzidiag/tools'/f'{name}.zip') as z:
        data = z.read(name+'.exe')
    expected_hashes = json.loads((Path(__file__).parent/'expanded-provenance.json').read_text())['artifacts']
    expected_hash = next(a['sha256'] for a in expected_hashes if a['member'] == name+'.exe')
    assert hashlib.sha256(data).hexdigest() == expected_hash, 'Unexpected PE version'
    pe = pefile.PE(data=data)
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    u.mem_write(0x1004000, bytes(range(4)))
    u.mem_write(0x1006000, bytes(range(4)))
    u.mem_write(0x1001280, bytes(range(4)))
    if name == 'IAW15xWriter_V0.27':
        u.mem_write(0x42b51c, struct.pack('<I', 0x1100000))
    observed = []

    def hook(uc, address, size, user):
        sp = uc.reg_read(UC_X86_REG_ESP)
        if address == prologue:
            ret = struct.unpack('<I', uc.mem_read(sp, 4))[0]
            uc.reg_write(UC_X86_REG_ESP, sp+4)
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif (name == 'IAW7SMWriter_V0.08' and address == 0x4270c0) or (name == 'IAW15xWriter_V0.27' and address == 0x4230f0) or (name == 'IAW5xWriter_V0.24' and address == 0x4254e0):
            ret, source, dest, length = struct.unpack('<4I', uc.mem_read(sp, 16))
            uc.mem_write(dest, bytes(uc.mem_read(source, length)))
            uc.reg_write(UC_X86_REG_ESP, sp+16)
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif address == transmit:
            # At helper entry: return, handle, mode, pointer, payload length, ...
            pointer, length = struct.unpack('<II', uc.mem_read(sp+(8 if name == 'IAW15xWriter_V0.27' else 12), 8))
            observed.append(bytes(uc.mem_read(pointer, length)).hex())
            uc.emu_stop()

    u.hook_add(UC_HOOK_CODE, hook)
    sp = 0x11ff000
    u.mem_write(sp, struct.pack('<'+'I'*(len(args)+1), 0x11fff00, *args))
    u.reg_write(UC_X86_REG_ESP, sp)
    try:
        u.emu_start(entry, 0x11fff00, count=100000)
    except Exception as exc:
        raise RuntimeError((name, hex(entry), hex(u.reg_read(UC_X86_REG_EIP)))) from exc
    assert observed == [expected], (name, hex(entry), observed, expected)
    results.append({'artifact': name+'.exe', 'sha256': hashlib.sha256(data).hexdigest(),
                    'entry_va': hex(entry), 'stop_before_transmit_va': hex(transmit),
                    'synthetic_payload': observed[0], 'expected_matches': True,
                    'note': 'synthetic arguments; NOT an ECU capture; transmit helper never executed'})
print(json.dumps(results, indent=2))
