"""Offline request-builder checks, stopping BEFORE any transmit helper executes.

No PE entrypoints, receive paths or device access. Runtime prologue is skipped; writer copy helper uses explicit byte-copy semantics.
Usage: python verify_miug3_memory_builders.py /path/to/GuzziOnBoard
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
    ('IAWMIUG3Reader_V0.05', 0x403cb6, 0x41cb50, 0x401bfe,
     [0x123, 0x23, 0], '3523'),
    ('IAWMIUG3Reader_V0.05', 0x402310, 0x41cb50, 0x401bfe,
     [0x123, 0x23, 0xc00000, 0xf0, 0], '3623c00000f0'),
    ('IAWMIUG3Reader_V0.05', 0x402310, 0x41cb50, 0x401bfe,
     [0x123, 0x23, 0xc7ff80, 0x80, 0], '3623c7ff8080'),
    ('IAWMIUG3Writer_V0.06', 0x402f19, 0x426800, 0x402370,
     [0x123, 0xc20000, 3, 0x60000], '34c2000003060000'),
    ('IAWMIUG3Writer_V0.06', 0x40282a, 0x426800, 0x402370,
     [0x123, 0x1000000, 0x6000, 4], '3600010203'),
    ('IAWMIUG3EEPROMTool_V0.02', 0x403e3f, 0x41d100, 0x401d17,
     [0x123, 0x22, 0], '3522'),
    ('IAWMIUG3EEPROMTool_V0.02', 0x402a22, 0x41d100, 0x401d17,
     [0x123, 0x24], '3424'),
    ('IAWMIUG3EEPROMTool_V0.02', 0x402512, 0x41d100, 0x401d17,
     [0x123, 0x22, 0xfe0, 0x20, 0], '3622000fe020'),
    ('IAWMIUG3EEPROMTool_V0.02', 0x402be3, 0x41d100, 0x401d17,
     [0x123, 0x24, 0x1000000, 0xfe0, 4, 1], '3624000fe00400010203'),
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
    u.mem_write(0x1000fe0, bytes(range(4)))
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
        elif (name == 'IAWMIUG3Writer_V0.06' and address == 0x425a40) or (name == 'IAWMIUG3EEPROMTool_V0.02' and address == 0x41c3d0):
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
