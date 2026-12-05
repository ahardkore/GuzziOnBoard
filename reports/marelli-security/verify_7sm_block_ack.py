"""Offline data-block acknowledgement + original parser, no transmit/OS calls.
Usage: python verify_7sm_block_ack.py /path/to/GuzziOnBoard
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
ack = frame(bytes.fromhex('0176'))
positive_pending = frame(bytes.fromhex('0376aa78'))
cases = [
    ('zero_data_ack', [ack], b'\xa5\xa5', 1),
    ('negative_pending', [frame(bytes.fromhex('037f3678'))], b'\xa5\xa5', 0),
    ('negative_pending_bad_checksum', [bytes.fromhex('037f367800')], b'\xa5\xa5', 0),
    ('bad_positive_checksum', [bytes.fromhex('017600')], b'\xa5\xa5', 0),
    ('empty_timeout', [b''], b'\xa5\xa5', 0),
    ('positive_one_byte', [frame(bytes.fromhex('0276aa'))], b'\xa5\xa5', 0),
    ('positive_one_byte_stale_78', [frame(bytes.fromhex('0276aa')), ack], b'\xa5\x78', 1),
    ('positive_two_bytes_pending', [positive_pending, ack], b'\xa5\xa5', 1),
    ('three_positive_pending', [positive_pending]*3+[ack], b'\xa5\xa5', 1),
]
results = []
for label, streams, initial, expected in cases:
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    out, source = 0x42fa1c, 0x1001000
    u.mem_write(out, initial+b'\xa5'*254)
    u.mem_write(source, bytes.fromhex('102030405060'))
    queue = bytearray()
    sends, receives = [], []
    clock = [0]
    pending_return = [None]
    def hook(uc, address, size, user):
        if pending_return[0] == address:
            value = uc.reg_read(UC_X86_REG_EAX)
            if value & 0x80000000:
                value -= 1 << 32
            receives.append({'return': value, 'output_first_two': bytes(uc.mem_read(out, 2)).hex()})
            pending_return[0] = None
        if address == 0x403770:
            assert not queue
            assert len(receives) < len(streams), 'unexpected extra receive'
            queue.extend(streams[len(receives)])
            sp = uc.reg_read(UC_X86_REG_ESP)
            words = struct.unpack('<6I', uc.mem_read(sp, 24))
            assert words[1:] == (0x123, out, 0x36, 0xf1, 1000)
            pending_return[0] = words[0]
            return
        counts = {0x427f80: 0, 0x40b772: 1, 0x40b7ac: 3,
                  0x4155cc: 0, 0x41566d: 1, 0x405579: 3,
                  0x4270e0: 2, 0x4270c0: 3, 0x403fdd: 7}
        if address not in counts:
            return
        sp = uc.reg_read(UC_X86_REG_ESP)
        words = struct.unpack('<'+'I'*(counts[address]+1), uc.mem_read(sp, 4*(counts[address]+1)))
        ret, args = words[0], words[1:]
        value = 0
        if address == 0x403fdd:
            handle, mode, pointer, length, target, flag, delay = args
            assert (handle, mode, target, flag, delay) == (0x123, 2, 0xf1, 1, 0)
            payload = bytes(uc.mem_read(pointer, length))
            assert payload == bytes.fromhex('36304050')
            sends.append(payload.hex())
        elif address == 0x4270c0:
            src, dest, length = args
            uc.mem_write(dest, bytes(uc.mem_read(src, length)))
        elif address == 0x40b772:
            assert args == (0x123,)
            value = int(bool(queue))
        elif address == 0x40b7ac:
            handle, dest, length = args
            assert (handle, length) == (0x123, 1) and queue
            uc.mem_write(dest, bytes((queue.pop(0),)))
            value = 1
        elif address == 0x4155cc:
            value = clock[0]
            clock[0] += 100
            uc.reg_write(UC_X86_REG_EDX, 0)
        elif address == 0x4270e0:
            dest, byte = args
            assert out <= dest < out+256
            uc.mem_write(dest, bytes((byte & 255,)))
        uc.reg_write(UC_X86_REG_EAX, value)
        uc.reg_write(UC_X86_REG_ESP, sp+4*len(words))
        uc.reg_write(UC_X86_REG_EIP, ret)
    u.hook_add(UC_HOOK_CODE, hook)
    sp, stop = 0x11ff000, 0x11fff00
    u.mem_write(sp, struct.pack('<5I', stop, 0x123, source, 2, 3))
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x4029e1, stop, count=200000)
    assert u.reg_read(UC_X86_REG_EIP) == stop
    assert u.reg_read(UC_X86_REG_ESP) == sp+20
    assert u.reg_read(UC_X86_REG_EAX) == expected, (label, receives)
    assert sends == ['36304050'] and len(receives) == len(streams)
    assert not queue
    expected_returns = ([2]*3+[0] if label == 'three_positive_pending' else
        [2, 0] if label == 'positive_two_bytes_pending' else
        [1, 0] if label == 'positive_one_byte_stale_78' else
        [-2] if label.startswith('negative_') else
        [-3] if label == 'bad_positive_checksum' else
        [-99] if label == 'empty_timeout' else
        [1] if label == 'positive_one_byte' else [0])
    assert [r['return'] for r in receives] == expected_returns
    results.append({'case': label, 'synthetic_streams': [s.hex() for s in streams],
        'initial_output_first_two': initial.hex(), 'stubbed_send_payloads': sends,
        'parser_returns': receives, 'return': expected, 'matches': True})
print(json.dumps({'artifact': name+'.exe', 'sha256': digest, 'entry_va': '0x4029e1',
    'original_parser_executed': '0x403770', 'synthetic_only': True,
    'clock_model': '100ms per clock call; no real-time delays',
    'stubbed_vas': {'0x427f80': 'runtime prologue', '0x40b772': 'queue availability',
        '0x40b7ac': 'read one synthetic byte', '0x4155cc': 'clock', '0x41566d': 'sleep',
        '0x405579': 'receive logging', '0x4270e0': 'write one byte',
        '0x4270c0': 'copy bytes', '0x403fdd': 'capture payload; return zero without sending'},
    'results': results}, indent=2))
