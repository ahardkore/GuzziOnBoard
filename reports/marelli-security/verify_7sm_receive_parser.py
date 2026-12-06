"""Original 7SM receive parser, synthetic byte queues, no serial/OS execution.
Usage: python verify_7sm_receive_parser.py /path/to/GuzziOnBoard
"""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile
import pefile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP, UC_X86_REG_EAX, UC_X86_REG_EDX

name = 'IAW7SMWriter_V0.08'
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools'/(name+'.zip')) as z:
    data = z.read(name+'.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == 'e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249'
pe = pefile.PE(data=data)
def frame(body):
    return body+bytes((sum(body)&255,))
cases = [
    ('short_c4', frame(bytes.fromhex('0273c4')), 0x33, 1, 'c4'),
    ('short_c5', frame(bytes.fromhex('0273c5')), 0x33, 1, 'c5'),
    ('two_output_bytes', frame(bytes.fromhex('0373c412')), 0x33, 2, 'c412'),
    ('no_output_bytes', frame(bytes.fromhex('0173')), 0x33, 0, ''),
    ('addressed', frame(bytes.fromhex('82f11073c4')), 0x33, 1, 'c4'),
    ('explicit_length', frame(bytes.fromhex('80f1100273c4')), 0x33, 1, 'c4'),
    ('wildcard_service', frame(bytes.fromhex('0273c4')), 0xff, 1, 'c4'),
    ('negative_busy', frame(bytes.fromhex('037f3321')), 0x33, -2, '3321'),
    ('negative_other_service', frame(bytes.fromhex('037f9922')), 0x33, -2, '9922'),
    ('bad_checksum_positive', bytes.fromhex('0273c400'), 0x33, -3, 'c4'),
    ('bad_checksum_negative', bytes.fromhex('037f332100'), 0x33, -2, '3321'),
    ('truncated_positive', bytes.fromhex('0273c4'), 0x33, -99, 'c4'),
    ('truncated_negative', bytes.fromhex('037f3321'), 0x33, -2, '3321'),
    ('wrong_service', frame(bytes.fromhex('0274c4')), 0x33, -99, ''),
    ('wrong_target', frame(bytes.fromhex('82f01073c4')), 0x33, -99, 'c4b9'),
    ('wrong_source', frame(bytes.fromhex('82f11173c4')), 0x33, -99, ''),
    ('negative_marker_only', bytes.fromhex('037f'), 0x33, -2, ''),
    ('explicit_255_length', frame(bytes.fromhex('80f110ff73')+bytes(range(254))), 0x33, 254, bytes(range(254)).hex()),
    ('empty', b'', 0x33, -99, ''),
]
results = []
for label, stream, service, expected, expected_output in cases:
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    consumed, ticks, writes = [], [], []
    out = 0x1001000
    u.mem_write(out, b'\xa5'*256)
    def hook(uc, address, size, user):
        assert address != 0x403fdd, 'transmit forbidden'
        counts = {0x427f80: 0, 0x40b772: 1, 0x40b7ac: 3,
                  0x4155cc: 0, 0x41566d: 1, 0x405579: 3, 0x4270e0: 2}
        if address not in counts:
            return
        sp = uc.reg_read(UC_X86_REG_ESP)
        words = struct.unpack('<'+'I'*(counts[address]+1), uc.mem_read(sp, 4*(counts[address]+1)))
        ret, args = words[0], words[1:]
        value = 0
        if address == 0x40b772:
            assert args == (0x123,)
            value = int(len(consumed) < len(stream))
        elif address == 0x40b7ac:
            handle, dest, length = args
            assert (handle, length) == (0x123, 1)
            i = len(consumed)
            assert i < len(stream)
            uc.mem_write(dest, stream[i:i+1])
            consumed.append(stream[i])
            value = 1
        elif address == 0x4155cc:
            value = len(ticks)*100
            ticks.append(value)
            uc.reg_write(UC_X86_REG_EDX, 0)
        elif address == 0x4270e0:
            dest, byte = args
            assert out <= dest < out+256
            uc.mem_write(dest, bytes((byte & 255,)))
            writes.append(byte & 255)
        uc.reg_write(UC_X86_REG_EAX, value)
        uc.reg_write(UC_X86_REG_ESP, sp+4*len(words))
        uc.reg_write(UC_X86_REG_EIP, ret)
    u.hook_add(UC_HOOK_CODE, hook)
    sp, stop = 0x11ff000, 0x11fff00
    u.mem_write(sp, struct.pack('<6I', stop, 0x123, out, service, 0xf1, 1000))
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x403770, stop, count=100000)
    assert u.reg_read(UC_X86_REG_EIP) == stop
    assert u.reg_read(UC_X86_REG_ESP) == sp+24
    actual = u.reg_read(UC_X86_REG_EAX)
    if actual & 0x80000000:
        actual -= 1 << 32
    observed = bytes(writes).hex()
    matches = (actual, observed) == (expected, expected_output)
    assert matches, (label, actual, observed)
    assert bytes(u.mem_read(out+len(writes), 256-len(writes))) == b'\xa5'*(256-len(writes))
    results.append({'case': label, 'synthetic_stream': stream.hex(), 'requested_service': service,
                    'return': actual, 'written_bytes': observed, 'consumed_bytes': len(consumed),
                    'clock_calls': len(ticks), 'matches': matches})
print(json.dumps({'artifact': name+'.exe', 'sha256': digest, 'entry_va': '0x403770',
    'synthetic_only': True, 'clock_model': '100ms per call, deadline refreshed by original code',
    'stubbed_vas': {'0x427f80': 'runtime prologue', '0x40b772': 'queue availability',
        '0x40b7ac': 'read one synthetic byte', '0x4155cc': 'clock', '0x41566d': 'sleep',
        '0x405579': 'receive logging', '0x4270e0': 'write one byte'}, 'results': results}, indent=2))
