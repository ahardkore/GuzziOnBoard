"""Original 15x file admission/preparation; synthetic filesystem, no file/ECU APIs."""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile
import pefile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP, UC_X86_REG_EAX, UC_X86_REG_EDX
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools/IAW15xWriter_V0.27.zip') as z:
    data = z.read('IAW15xWriter_V0.27.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == '69efcb0fd137931e660fd378a3c568a2cf668b14a9af6521c274ed13f521c022'
pe = pefile.PE(data=data)
# Build inverse fixture tables from the original decoder, not a new codec claim.
# Every byte in each of its eight positions is exercised; inversion is used
# only to manufacture encoded synthetic inputs for the whole-file test below.
fixture_uc = Uc(UC_ARCH_X86, UC_MODE_32)
fixture_uc.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
fixture_uc.mem_write(0x400000, pe.get_memory_mapped_image())
fixture_uc.mem_map(0x1000000, 0x200000)
def fixture_prologue(uc, address, size, user):
    stack = uc.reg_read(UC_X86_REG_ESP)
    ret = struct.unpack('<I', uc.mem_read(stack, 4))[0]
    uc.reg_write(UC_X86_REG_ESP, stack+4)
    uc.reg_write(UC_X86_REG_EIP, ret)
fixture_uc.hook_add(UC_HOOK_CODE, fixture_prologue, begin=0x423eb0, end=0x423eb0)
inverse = [{} for _ in range(8)]
for value in range(256):
    fixture_uc.mem_write(0x1001000, bytes([value])*8)
    fixture_uc.mem_write(0x11ff000, struct.pack('<III', 0x11fff00, 0x1001000, 8))
    fixture_uc.reg_write(UC_X86_REG_ESP, 0x11ff000)
    fixture_uc.emu_start(0x403f20, 0x11fff00, count=10000)
    assert fixture_uc.reg_read(UC_X86_REG_EIP) == 0x11fff00
    assert fixture_uc.reg_read(UC_X86_REG_ESP) == 0x11ff00c
    for position, decoded in enumerate(fixture_uc.mem_read(0x1001000, 8)):
        assert decoded not in inverse[position]
        inverse[position][decoded] = value
assert all(len(table) == 256 for table in inverse)

rows = []
counts = {0x423eb0: 0, 0x406022: 3, 0x413f80: 2, 0x414040: 1,
          0x414090: 3, 0x413bb0: 1, 0x405eb0: 4, 0x40351e: 1,
          0x4089a0: 2, 0x423d10: 0, 0x423e10: 1, 0x422d80: 3,
          0x405052: 0, 0x422e00: 4, 0x423de0: 0, 0x4050b0: 1}
boundary_offsets = {'scan_first1000': 0x1000, 'scan_end_page107f': 0x107f,
                    'scan_next_page1080': 0x1080, 'scan_last3fff': 0x3fff,
                    'scan_before0fff': 0xfff, 'scan_after4000': 0x4000}
for label in ['raw_start4000', 'raw_start1280', 'already_corrected',
              'encoded_start4000', 'encoded_start1280', 'encoded_already_corrected',
              'open_failure', 'wrong_size', 'high_size_word', 'short_read', 'bad_marker',
              *boundary_offsets, 'zero_size', 'zero_read', 'negative_read']:
    original = bytearray(b'\xff'*0x10000)
    if label in ('raw_start1280', 'encoded_start1280'):
        original[0x1283] = 0x11
    original[0x4000:0x5000] = bytes(range(256))*16
    original[0xbffc:0xc000] = bytes.fromhex('12345678')
    original[0xfffe:0x10000] = b'\xfa\0'
    if label == 'bad_marker':
        original[:] = bytes(0x10000)
    expected_start = 0x1280 if label in ('raw_start1280', 'encoded_start1280') else 0x4000
    if label in boundary_offsets:
        offset = boundary_offsets[label]
        original[offset] = 0x11
        expected_start = (offset & 0xff80) if 0x1000 <= offset <= 0x3fff else 0x4000
    lower = expected_start & 0xff00
    target = int.from_bytes(original[0xbffc:0xbffe], 'big')
    def corrected(buf):
        # Reuse the existing 15x checksum test's transcription as an oracle.
        total = sum(int.from_bytes(buf[i:i+2], 'big') for i in range(lower, 0x10000, 2)) & 65535
        old = int.from_bytes(buf[0xbffe:0xc000], 'big')
        result = bytearray(buf)
        result[0xbffe:0xc000] = ((old+target-total)&65535).to_bytes(2, 'big')
        return result
    if label in ('already_corrected', 'encoded_already_corrected'):
        original = corrected(original)
    decoded_input = bytes(original)
    encoded = label.startswith('encoded_')
    if encoded:
        original = bytearray(inverse[i & 7][byte] for i, byte in enumerate(original))
        assert original[0xfffe:0x10000] != b'\xfa\0'
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    sp, stop, obj, source, handle = 0x11ff000, 0x11fff00, 0x1100000, 0x1001000, 0x123
    u.mem_write(sp, struct.pack('<II', stop, obj))
    u.mem_write(obj+4, struct.pack('<I', source))
    u.mem_write(obj+0xc, struct.pack('<IHH', 0xdeadbeef, 0xcccc, 0xdddd))
    u.mem_write(source, b'\xa5'*0x10000)
    reads, closes, decode_entries, corrections = [], [], [], []
    def hook(uc, address, size, user):
        if address == 0x403f20:
            decode_entries.append(hex(address))
            return  # Run the original decoder; do not substitute its output.
        if address == 0x40391a:
            corrections.append(hex(address))
            return
        stack = uc.reg_read(UC_X86_REG_ESP)
        count = counts[address]
        words = struct.unpack('<'+'I'*(count+1), uc.mem_read(stack, 4*(count+1)))
        a, value = words[1:], uc.reg_read(UC_X86_REG_EAX)
        if address == 0x413f80:
            value = 0 if label == 'open_failure' else handle
        elif address == 0x414040:
            assert a == (handle,)
            value = 0 if label == 'zero_size' else (0x10001 if label == 'wrong_size' else 0x10000)
            uc.reg_write(UC_X86_REG_EDX, int(label == 'high_size_word'))
        elif address == 0x414090:
            assert a == (handle, source, 0x10000)
            value = {'short_read': 0xffff, 'zero_read': 0, 'negative_read': -1}.get(label, 0x10000)
            if value > 0:
                u.mem_write(source, bytes(original[:value]))
            reads.append(value)
        elif address == 0x413bb0:
            assert a == (handle,)
            closes.append(handle)
        elif address in (0x423d10, 0x422d80, 0x422e00):
            value = 0
        elif address == 0x405052:
            uc.reg_write(UC_X86_REG_EDX, 0)
        uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
        uc.reg_write(UC_X86_REG_ESP, stack+4*(count+1))
        uc.reg_write(UC_X86_REG_EIP, words[0])
    for va in [*counts, 0x403f20, 0x40391a]:
        u.hook_add(UC_HOOK_CODE, hook, begin=va, end=va)
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x4036b3, stop, count=15000000)
    assert u.reg_read(UC_X86_REG_EIP) == stop
    assert u.reg_read(UC_X86_REG_ESP) == sp+8
    accepted = label in ('raw_start4000', 'raw_start1280', 'already_corrected',
                         'encoded_start4000', 'encoded_start1280', 'encoded_already_corrected') or label in boundary_offsets
    result = u.reg_read(UC_X86_REG_EAX)
    assert result == int(accepted), (label, result)
    assert len(closes) == int(label != 'open_failure')
    actual = bytes(u.mem_read(source, 0x10000))
    start, program_sum, admission_sum = struct.unpack('<IHH', u.mem_read(obj+0xc, 8))
    if accepted:
        expected = corrected(decoded_input)
        assert actual == expected
        assert start == expected_start
        assert program_sum == sum(expected[start:0xc000]) & 65535
        assert admission_sum == sum(expected[0xfa00:0x10000]) & 65535
        total_before = sum(int.from_bytes(decoded_input[i:i+2], 'big') for i in range(lower, 0x10000, 2)) & 65535
        assert len(corrections) == int(total_before != target)
        assert len(decode_entries) == int(encoded)
    elif label == 'bad_marker':
        assert len(decode_entries) == 1 and not corrections
        assert int.from_bytes(actual[0xfffe:0x10000], 'little') != 0xfa
        assert (start, program_sum, admission_sum) == (0xdeadbeef, 0xcccc, 0xdddd)
    else:
        expected = bytearray(b'\xa5'*0x10000)
        if reads and reads[0] > 0:
            expected[:reads[0]] = original[:reads[0]]
        assert actual == expected
        assert (start, program_sum, admission_sum) == (0xdeadbeef, 0xcccc, 0xdddd)
    rows.append(dict(case=label, result=result, read_counts=reads, file_close_count=len(closes),
                     original_decoder_calls=len(decode_entries), correction_log_count=len(corrections),
                     object_start=hex(start), object_program_sum=hex(program_sum),
                     object_admission_sum=hex(admission_sum), matches=True))
print(json.dumps(dict(artifact='IAW15xWriter_V0.27.exe', sha256=digest,
    entry_va='0x4036b3', synthetic_only=True,
    fixture_mapping='inverse tables obtained from original decoder, not independent confirmation',
    fixture_byte_position_pairs=2048, stubbed_callees=[hex(x) for x in counts],
    results=rows), indent=2))
