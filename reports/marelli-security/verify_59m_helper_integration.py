"""59M scheduler plus original download/block/exit helpers; lower TX/RX stubbed."""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile
import pefile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP, UC_X86_REG_EAX
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools/IAW5xWriter_V0.24.zip') as z:
    data = z.read('IAW5xWriter_V0.24.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == '77207c5ad99454791718897b5554c4ba2db32bb40227d8854b41ce2725d1df16'
pe = pefile.PE(data=data)
cases = [
    ('normal', 0x3c000, 1, 129, 0, 0, 1),
    ('remainder257', 257, 1, 129, 0, 0, 1),
    ('download_rx_zero', 257, 0, 129, 0, 0, 1),
    ('download_rx_negative', 257, -1, 129, 0, 0, 1),
    ('download_rx_two', 257, 2, 129, 0, 0, 1),
    ('download_capacity_zero', 257, 1, 0, 0, 0, 1),
    ('block_rx_positive', 257, 1, 129, 1, 0, 1),
    ('block_rx_negative', 257, 1, 129, -1, 0, 1),
    ('exit_rx_positive', 257, 1, 129, 0, 1, 1),
    ('exit_rx_negative', 257, 1, 129, 0, -1, 1),
    ('transmit_zero_ignored', 257, 1, 129, 0, 0, 0),
    ('zero_source_length', 0, 1, 129, 0, 0, 1),
]
rows = []
counts = {0x426410: 0, 0x416516: 5, 0x4254e0: 3, 0x4054b6: 7, 0x404c25: 5}
for label, length, download_rx, capacity, block_rx, exit_rx, tx_result in cases:
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    sp, stop, handle, obj, source = 0x11ff000, 0x11fff00, 0x123, 0x1100000, 0x1001000
    image = bytes(range(256))*1024
    u.mem_write(source, image)
    u.mem_write(sp, struct.pack('<III', stop, handle, obj))
    u.mem_write(obj+0x49, struct.pack('<III', source, 0x4000, length))
    sends, receives, blocks, helper_returns = [], [], [], []
    copies = []
    def hook(uc, address, size, user):
        stack = uc.reg_read(UC_X86_REG_ESP)
        if address in (0x4025bf, 0x402614, 0x40269f):
            result = uc.reg_read(UC_X86_REG_EAX)
            result = result-(1 << 32) if result & 0x80000000 else result
            kind = {0x4025bf: 'download', 0x402614: 'block', 0x40269f: 'exit'}[address]
            expected = (capacity if download_rx == 1 else 0) if kind == 'download' else int((block_rx if kind == 'block' else exit_rx) == 0)
            assert result == expected, (label, kind, result, expected)
            helper_returns.append([kind, result])
            return
        if address == 0x402737:
            ret, h, ptr, offset, n = struct.unpack('<5I', uc.mem_read(stack, 20))
            assert (ret, h, ptr) == (0x402614, handle, source)
            blocks.append([offset, n])
            return  # Original helper executes.
        narg = counts[address]
        words = struct.unpack('<'+'I'*(narg+1), uc.mem_read(stack, 4*(narg+1)))
        a, value = words[1:], 0
        if address == 0x4254e0:
            src, dest, n = a
            offset, expected_n = blocks[-1]
            assert (src, dest, n) == (source+offset, 0x42d56d, expected_n)
            uc.mem_write(dest, bytes(uc.mem_read(src, n))) if n else None
            copies.append(n)
        elif address == 0x4054b6:
            h, target, ptr, n, tester, flag, mode = a
            assert (h, target, ptr, tester) == (handle, 2, 0x42d56c, 0xf1)
            packet = bytes(uc.mem_read(ptr, n))
            service = packet[0]
            if service == 0x34:
                assert (packet, flag, mode) == (bytes.fromhex('340040000303c000'), 0, 3)
                assert not sends
            elif service == 0x36:
                offset, expected_n = blocks[-1]
                assert (packet, flag, mode) == (b'\x36'+image[offset:offset+expected_n], 1, 0)
            else:
                assert (packet, flag, mode) == (b'\x37', 1, 3)
            sends.append(packet)
            value = tx_result
        elif address == 0x404c25:
            h, ptr, service, tester, timeout = a
            assert (h, ptr, tester, timeout) == (handle, 0x42d6ac, 0xf1, 1000)
            assert service == sends[-1][0]
            receives.append(service)
            if service == 0x34:
                uc.mem_write(ptr, bytes([capacity]))
                value = download_rx
            else:
                assert service in (0x36, 0x37)
                value = block_rx if service == 0x36 else exit_rx
        uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
        uc.reg_write(UC_X86_REG_ESP, stack+4*(narg+1))
        uc.reg_write(UC_X86_REG_EIP, words[0])
    for va in [*counts, 0x402737, 0x4025bf, 0x402614, 0x40269f]:
        u.hook_add(UC_HOOK_CODE, hook, begin=va, end=va)
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x40253f, stop, count=3000000)
    assert u.reg_read(UC_X86_REG_EIP) == stop
    assert u.reg_read(UC_X86_REG_ESP) == sp+12
    admitted = download_rx == 1 and capacity > 0
    assert u.reg_read(UC_X86_REG_EAX) == int(admitted and block_rx == 0 and exit_rx == 0)
    expected_blocks = []
    if admitted:
        offset = 0x4000
        while True:
            n = min(capacity-1, 0x4000+length-offset)
            expected_blocks.append([offset, n])
            offset += n
            if block_rx != 0 or offset >= 0x4000+length:
                break
    assert blocks == expected_blocks
    assert copies == [n for _, n in blocks]
    assert receives == [0x34]+[0x36]*len(blocks)+([0x37] if admitted else [])
    assert len(helper_returns) == len(receives)
    assert bytes(u.mem_read(source, len(image))) == image
    assert struct.unpack('<I', u.mem_read(0x42d4b4, 4))[0] == int(admitted)
    rows.append(dict(case=label, source_length=length, download_rx_result=download_rx,
                     capacity_byte=capacity, block_rx_result=block_rx, exit_rx_result=exit_rx,
                     transmit_stub_result=tx_result, scheduler_result=u.reg_read(UC_X86_REG_EAX),
                     blocks=len(blocks), data_bytes=sum(copies), first_block=blocks[0] if blocks else None,
                     last_block=blocks[-1] if blocks else None, service_order=','.join(f'{x:02x}' for x in receives[:4])+('...' if len(receives)>4 else ''),
                     helper_return_counts={kind: sum(x[0] == kind for x in helper_returns) for kind in ('download', 'block', 'exit')},
                     first_helper_returns=helper_returns[:3], last_helper_return=helper_returns[-1],
                     packet_stream_sha256=hashlib.sha256(b''.join(sends)).hexdigest(),
                     source_unchanged=True, matches=True))
print(json.dumps(dict(artifact='IAW5xWriter_V0.24.exe', sha256=digest, synthetic_only=True,
                     entry_va='0x40253f', stubbed_callees=[hex(x) for x in counts], cases=rows), indent=2))
