"""Offline 15x reader builders and EEPROM read-request slices. No I/O.
Usage: python verify_15x_read_builders.py /path/to/GuzziOnBoard
Stops BEFORE transmit helper calls; all inputs are synthetic.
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
artifacts = json.loads((Path(__file__).parent/'expanded-provenance.json').read_text())['artifacts']
results = []


def load(name):
    with zipfile.ZipFile(root/'vendor/guzzidiag/tools'/f'{name}.zip') as z:
        data = z.read(name+'.exe')
    digest = hashlib.sha256(data).hexdigest()
    assert digest == next(a['sha256'] for a in artifacts if a['member'] == name+'.exe')
    pe = pefile.PE(data=data)
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    return u, digest


name = 'IAW15xReader_V0.68'
for start, end in [(0, -1), (0x1000, 0x1fff), (0x4000, 0xffff), (0xffff, -1), (0x1234, 0x5678), (None, None)]:
    u, digest = load(name)
    sp, scratch = 0x11ff000, 0x1001000
    observed = []

    def hook(uc, address, size, user):
        stack = uc.reg_read(UC_X86_REG_ESP)
        if address in (0x419120, 0x40ac60):
            ret = struct.unpack('<I', uc.mem_read(stack, 4))[0]
            extra = 0
            if address == 0x40ac60:
                args = struct.unpack('<5I', uc.mem_read(stack+4, 20))
                uc.mem_write(args[4], struct.pack('<I', scratch))
                extra = 20
            uc.reg_write(UC_X86_REG_ESP, stack+4+extra)
            uc.reg_write(UC_X86_REG_EIP, ret)
        elif address == 0x404271:
            handle, pointer, length = struct.unpack('<3I', uc.mem_read(stack+4, 12))
            assert handle == 0x123
            observed.append(bytes(uc.mem_read(pointer, length)))
            uc.emu_stop()

    u.hook_add(UC_HOOK_CODE, hook)
    args = [0x123] if start is None else [0x123, start, end & 0xffffffff]
    u.mem_write(sp, struct.pack('<'+'I'*(len(args)+1), 0x11fff00, *args))
    u.reg_write(UC_X86_REG_ESP, sp)
    entry = 0x401cd3 if start is None else 0x402787
    u.emu_start(entry, 0x11fff00, count=100000)
    if start is None:
        expected = bytes.fromhex('03000000')
    else:
        effective_end = start if end == -1 else end
        prefix = b'\x07\x71'+start.to_bytes(2, 'big')+effective_end.to_bytes(2, 'big')
        expected = prefix+sum(prefix[1:]).to_bytes(2, 'big')
    assert observed == [expected]
    results.append({'artifact': name+'.exe', 'sha256': digest, 'entry_va': hex(entry),
                    'stop_before_transmit_va': '0x404271', 'synthetic_payload': expected.hex(), 'matches': True})

name = 'IAW15xEEPROMTool_V0.04'
for address in range(0xe00, 0x1000, 16):
    u, digest = load(name)
    # Start at packet-building slice, after UI/session work. Explicit local frame.
    sp, scratch = 0x11fe000, 0x1001000
    u.mem_write(sp+4, struct.pack('<H', address))
    u.mem_write(sp+0x10, struct.pack('<I', 0x123))
    u.mem_write(sp+0x34, struct.pack('<I', scratch))
    u.reg_write(UC_X86_REG_ESP, sp)
    # Stop at the CALL instruction itself, before entering any transmit helper.
    u.emu_start(0x402b5c, 0x402c5b, count=100000)
    assert u.reg_read(UC_X86_REG_EIP) == 0x402c5b
    stack = u.reg_read(UC_X86_REG_ESP)
    handle, pointer, length = struct.unpack('<3I', u.mem_read(stack, 12))
    assert (handle, pointer, length) == (0x123, scratch, 7)
    actual = bytes(u.mem_read(pointer, length))
    prefix = b'\x06\x30'+address.to_bytes(2, 'big')+b'\x10'
    expected = prefix+sum(prefix).to_bytes(2, 'big')
    assert actual == expected
    results.append({'artifact': name+'.exe', 'sha256': digest,
                    'entry_va': '0x402b5c packet-building slice',
                    'stop_before_transmit_call_va': '0x402c5b',
                    'synthetic_address': hex(address), 'synthetic_payload': actual.hex(), 'matches': True})
# Static write-builder slices only: never transmit or execute write orchestration.
for address in range(0xe00, 0xfc0, 16):
    u, digest = load(name)
    sp, scratch, image = 0x11fe000, 0x1001000, 0x1100000
    synthetic = bytes(range(256))*2
    u.mem_write(image, synthetic)
    u.mem_write(sp+4, struct.pack('<H', address))
    u.mem_write(sp+0x10, struct.pack('<I', 0x123))
    u.mem_write(sp+0x38, struct.pack('<II', scratch, image))
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x40216c, 0x40232a, count=100000)
    assert u.reg_read(UC_X86_REG_EIP) == 0x40232a
    stack = u.reg_read(UC_X86_REG_ESP)
    handle, pointer, length = struct.unpack('<3I', u.mem_read(stack, 12))
    count = 15 if address == 0xfb0 else 16
    assert (handle, pointer, length) == (0x123, scratch, count+7)
    prefix = bytes((count+6, 0x36, 1))+address.to_bytes(2, 'big')
    prefix += synthetic[address-0xe00:address-0xe00+count]
    expected = prefix+sum(prefix).to_bytes(2, 'big')
    actual = bytes(u.mem_read(pointer, length))
    assert actual == expected
    assert bytes(u.mem_read(image, 512)) == synthetic
    results.append({'artifact': name+'.exe', 'sha256': digest,
                    'entry_va': '0x40216c write-packet-building slice ONLY',
                    'stop_before_transmit_call_va': '0x40232a',
                    'synthetic_address': hex(address), 'count': count,
                    'synthetic_payload': actual.hex(), 'matches': True})
print(json.dumps({'synthetic_only': True,
                  'reader_hooks': {'0x419120': 'runtime prologue', '0x40ac60': 'scratch allocation'},
                  'eeprom_hooks': 'none; original byte stores execute; explicit local frame',
                  'cases': len(results), 'results': results}, indent=2))
