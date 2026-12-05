"""15x original receive routine and block-helper integration; no real I/O."""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile
import pefile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP, UC_X86_REG_EAX
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools/IAW15xWriter_V0.27.zip') as z:
    data = z.read('IAW15xWriter_V0.27.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == '69efcb0fd137931e660fd378a3c568a2cf668b14a9af6521c274ed13f521c022'
pe = pefile.PE(data=data)
def frame(payload):
    return bytes([len(payload)+2])+payload+struct.pack('>H', sum(payload)&65535)
# Length byte excludes itself. Source vocabulary/checksum are reused, not a new algorithm.
ack = frame(b'\x09')
cases = [('ack09', ack, 1), ('negative0a', frame(b'\x0a'), -2),
         ('negative0b', frame(b'\x0b'), -2), ('other_positive', frame(b'\x42'), 1),
         ('bad_checksum', ack[:-1]+b'\xff', -2), ('empty_timeout', b'', -1),
         ('partial_timeout', ack[:-1], -1), ('extra_byte_left', ack+b'\xaa', 1),
         ('length_zero', b'\0', -1), ('length_one', b'\x01\0', -2),
         ('length_two', b'\x02\0\0', 1)]
rows = []
for integrated in (False, True):
    selected = cases[:8]+[('short_send', ack, -1)] if integrated else cases
    for label, response, expected in selected:
        u = Uc(UC_ARCH_X86, UC_MODE_32)
        u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
        u.mem_write(0x400000, pe.get_memory_mapped_image())
        u.mem_map(0x1000000, 0x200000)
        sp, stop, out, source, handle = 0x11ff000, 0x11fff00, 0x1100000, 0x1001000, 0x123
        u.mem_write(out, b'\xa5'*512)
        u.mem_write(source+0x4000, b'\x10\x20\x30\x40')
        u.mem_write(0x42b51c, struct.pack('<I', out))
        args = (handle, source, 0x4000, 4) if integrated else (handle, out, 3)
        u.mem_write(sp, struct.pack('<'+'I'*(len(args)+1), stop, *args))
        queue, echo, sent, sleeps = bytearray(response), bytearray(), [], []
        counts = {0x423eb0: 0, 0x4086af: 3, 0x4086e8: 1, 0x408722: 3,
                  0x4121ee: 1, 0x4230f0: 3}
        def hook(uc, address, size, user):
            stack = uc.reg_read(UC_X86_REG_ESP)
            count = counts[address]
            words = struct.unpack('<'+'I'*(count+1), uc.mem_read(stack, 4*(count+1)))
            a, value = words[1:], 0
            if address == 0x4230f0:
                src, dest, n = a
                assert (src, dest, n) == (source+0x4000, out+6, 4)
                uc.mem_write(dest, bytes(uc.mem_read(src, n)))
            elif address == 0x4086af:
                h, ptr, n = a
                assert h == handle
                packet = bytes(uc.mem_read(ptr, n))
                assert packet == bytes.fromhex('0b7200004000102030400152')
                sent.append(packet.hex())
                echo.extend(packet)
                value = n-1 if label == 'short_send' else n
            elif address == 0x4086e8:
                assert a == (handle,)
                value = len(echo) if echo else len(queue)
            elif address == 0x408722:
                h, ptr, n = a
                assert h == handle
                stream = echo if echo else queue
                assert len(stream) >= n
                uc.mem_write(ptr, bytes(stream[:n]))
                del stream[:n]
                value = n
            elif address == 0x4121ee:
                assert a == (1,)
                sleeps.append(1)
            uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
            uc.reg_write(UC_X86_REG_ESP, stack+4*(count+1))
            uc.reg_write(UC_X86_REG_EIP, words[0])
        for va in counts:
            u.hook_add(UC_HOOK_CODE, hook, begin=va, end=va)
        u.reg_write(UC_X86_REG_ESP, sp)
        u.emu_start(0x404156 if integrated else 0x4022d3, stop, count=100000)
        assert u.reg_read(UC_X86_REG_EIP) == stop
        assert u.reg_read(UC_X86_REG_ESP) == sp+4*(len(args)+1)
        result = u.reg_read(UC_X86_REG_EAX)
        if result & 0x80000000:
            result -= 1 << 32
        wanted = -2 if integrated and label == 'other_positive' else expected
        assert result == wanted, (integrated, label, result, wanted)
        if not integrated:
            assert bytes(u.mem_read(out, len(response)-int(label == 'extra_byte_left'))) == response[:len(response)-int(label == 'extra_byte_left')]
        if label == 'extra_byte_left':
            assert bytes(queue) == b'\xaa'
        elif label != 'short_send':
            assert not queue
        if not integrated and label in ('empty_timeout', 'partial_timeout', 'length_zero'):
            assert len(sleeps) == 3
        rows.append(dict(case=label, original_block_helper_integrated=integrated,
                         synthetic_response=response.hex(), result=result,
                         one_ms_sleep_count=len(sleeps), unread_response=bytes(queue).hex(),
                         transmitted_to_stub=sent, output_prefix=bytes(u.mem_read(out, 8)).hex(),
                         matches=True))
print(json.dumps(dict(artifact='IAW15xWriter_V0.27.exe', sha256=digest, synthetic_only=True,
    parser_entry_va='0x4022d3', block_helper_entry_va='0x404156',
    stubbed_callees=[hex(x) for x in counts], results=rows), indent=2))
