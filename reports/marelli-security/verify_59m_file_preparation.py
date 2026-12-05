"""Original 59M/5AM local file preparation; file/UI boundaries synthetic.
Existing byte-sum expectations reused; original encoders execute unmodified.
Type1 (0x40000-byte, IAW59M-size) and type2 (0x50000-byte, IAW5AM-size) paths,
plus the 'Proceed anyway?' dialog admission branch with emulated answers.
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
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools/IAW5xWriter_V0.24.zip') as z:
    data = z.read('IAW5xWriter_V0.24.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == '77207c5ad99454791718897b5554c4ba2db32bb40227d8854b41ce2725d1df16'
pe = pefile.PE(data=data)
counts = {0x426410: 0, 0x408028: 3, 0x415dd0: 2, 0x415e90: 1,
          0x415ee0: 3, 0x415a00: 1, 0x407eb6: 4, 0x40aa43: 2, 0x426470: 1}
type1_marker = bytes.fromhex('2333faff80eb26a8')
type2_marker = bytes.fromhex('c20716336febb01d')

def fixture(label, size):
    if label == 'all_zero':
        src = bytearray(size)
    elif label == 'all_ff':
        src = bytearray(b'\xff'*size)
    else:
        src = bytearray(bytes(range(256))*(size//256))
    if size == 0x50000 and 'bad_marker' not in label and 'all_zero' not in label and 'all_ff' not in label and 'short_read' not in label:
        # Twenty-one 0x00fa words at stride 4 (indices 0..0x14): the original
        # loop compares against 0x14 and exits only when index > 0x14.
        for i in range(0, 0x54, 4):
            struct.pack_into('<H', src, i, 0x00fa)
    if label == 'type2_marker_fail':
        struct.pack_into('<H', src, 0x50, 0x00fb)
    return src

labels = ('pattern', 'all_zero', 'all_ff', 'open_failure', 'wrong_size', 'high_size_word',
          'short_read', 'negative_read',
          'type2_pattern', 'type2_all_zero', 'type2_all_ff', 'type2_marker_fail', 'type2_short_read',
          'wrong_size_dialog_yes', 'wrong_size_dialog_yes_bad_marker', 'wrong_size_dialog_no')

def current_type_sentinel(u, obj, label):
    value = struct.unpack('<I', u.mem_read(obj+0x6b, 4))[0]
    expect = {'open_failure': 0xdddddddd,
              'wrong_size': 0, 'high_size_word': 0, 'wrong_size_dialog_no': 0,
              'short_read': 1, 'negative_read': 1, 'type2_short_read': 2,
              'type2_all_zero': 0, 'type2_all_ff': 0, 'type2_marker_fail': 0,
              'wrong_size_dialog_yes_bad_marker': 0}[label]
    return value == expect

def expected_source_failure_state(reads, fixture_bytes, size, label):
    expected = bytearray(b'\xa5'*size)
    if reads and reads[0] > 0:
        expected[:reads[0]] = fixture_bytes[:reads[0]]
    return bytes(expected)

rows = []
for label in labels:
    type2 = label.startswith('type2_') or label in ('wrong_size_dialog_yes', 'wrong_size_dialog_yes_bad_marker', 'wrong_size_dialog_no')
    size = 0x50000 if type2 else 0x40000
    fixture_bytes = fixture(label, size)
    dialog_yes = label == 'wrong_size_dialog_yes' or label == 'wrong_size_dialog_yes_bad_marker'
    dialog_reached = label in ('high_size_word', 'wrong_size_dialog_yes', 'wrong_size_dialog_yes_bad_marker', 'wrong_size_dialog_no')
    expected_size = 0x60000 if dialog_reached and label != 'high_size_word' else (0x40001 if label in ('wrong_size', 'high_size_word') else size)
    expected_size_hi = int(label == 'high_size_word')
    read_return = {'short_read': 0x3ffff, 'negative_read': -1, 'type2_short_read': 0x4ffff}.get(label, 0x50000 if type2 else 0x40000)
    read_requested = 0x50000 if (type2 or dialog_yes) else 0x40000
    accepted = {'pattern': 1, 'all_zero': 1, 'all_ff': 1, 'type2_pattern': 2, 'wrong_size_dialog_yes': 2}.get(label)
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    sp, stop, obj, source, handle = 0x11ff000, 0x11fff00, 0x1100000, 0x1001000, 0x123
    u.mem_write(sp, struct.pack('<II', stop, obj))
    u.mem_write(obj+0x49, struct.pack('<I', source))
    u.mem_write(obj+0x4d, b'\xcc'*0x12)
    u.mem_write(obj+0x6b, struct.pack('<I', 0xdddddddd))
    u.mem_write(source, b'\xa5'*size)
    reads, closes, encoders, logs, messages, dialog_answers = [], [], [], [], [], []
    patched = bytearray(fixture_bytes)
    if accepted == 1:
        patched[0x3ff8:0x4000] = type1_marker
        patched[0x3ff8e:0x3ff92] = b'\xff'*4
    elif accepted == 2:
        patched[0x3ff8:0x4000] = type2_marker
    def hook(uc, address, size, user):
        stack = uc.reg_read(UC_X86_REG_ESP)
        if address == 0x405a7a:
            assert stack == sp-0x24
            logs.append(hex(address))
            # UI string-build/dialog preamble bypass: emulate the dialog result
            # at the branch point right after the original call site.
            answer = 6 if dialog_yes else 0
            dialog_answers.append(answer)
            uc.reg_write(UC_X86_REG_EAX, answer)
            uc.reg_write(UC_X86_REG_EIP, 0x405aea)
            return
        if address == 0x405f51:
            assert stack == sp-0x24
            logs.append(hex(address))
            uc.reg_write(UC_X86_REG_EIP, 0x405fb4)
            return  # Explicit checksum-format/UI-only span bypass.
        if address in (0x4027cf, 0x402afb):
            which = 'type1' if address == 0x4027cf else 'type2'
            args = struct.unpack('<4I', uc.mem_read(stack, 16))
            expect_len = 0x3c008 if address == 0x4027cf else 0x4c008
            assert accepted == (1 if address == 0x4027cf else 2)
            assert args[:3] == (0x405dca if address == 0x4027cf else 0x405f50, source+0x3ff8, expect_len)
            assert bytes(uc.mem_read(source, len(fixture_bytes))) == bytes(patched)
            if address == 0x4027cf:
                assert struct.unpack('<H', uc.mem_read(obj+0x5d, 2))[0] == sum(fixture_bytes[0x4000:]) & 65535
            else:
                assert struct.unpack('<H', uc.mem_read(obj+0x5d, 2))[0] == sum(fixture_bytes[0x4000:0x4fffe]) & 65535
            encoders.append([hex(args[1]), args[2], which])
            return  # Original encoder and original byte getters/setters execute.
        narg = counts[address]
        words = struct.unpack('<'+'I'*(narg+1), uc.mem_read(stack, 4*(narg+1)))
        a, value = words[1:], uc.reg_read(UC_X86_REG_EAX)
        if address == 0x415dd0:
            value = 0 if label == 'open_failure' else handle
        elif address == 0x415e90:
            assert a == (handle,)
            value = expected_size
            uc.reg_write(UC_X86_REG_EDX, expected_size_hi)
        elif address == 0x415ee0:
            assert a == (handle, source, read_requested)
            value = read_return
            if value > 0:
                uc.mem_write(source, bytes(fixture_bytes[:value]))
            reads.append(value)
        elif address == 0x415a00:
            assert a == (handle,)
            closes.append(handle)
        elif address == 0x40aa43:
            messages.append(list(a))
            value = 0
        elif address == 0x407eb6:
            assert a[2] in (0x429066, 0x4296ae), [hex(x) for x in a]
            logs.append(('log', hex(a[2])))
        uc.reg_write(UC_X86_REG_EAX, value & 0xffffffff)
        uc.reg_write(UC_X86_REG_ESP, stack+4*(narg+1))
        uc.reg_write(UC_X86_REG_EIP, words[0])
    for va in [*counts, 0x405a7a, 0x405f51, 0x4027cf, 0x402afb]:
        u.hook_add(UC_HOOK_CODE, hook, begin=va, end=va)
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x405970, stop, count=30000000)
    assert u.reg_read(UC_X86_REG_EIP) == stop
    assert u.reg_read(UC_X86_REG_ESP) == sp+8
    result = u.reg_read(UC_X86_REG_EAX)
    fields = struct.unpack('<4IH', u.mem_read(obj+0x4d, 18))
    selected = struct.unpack('<I', u.mem_read(obj+0x6b, 4))[0]
    actual = bytes(u.mem_read(source, size))
    if accepted:
        assert result == 1
        assert selected == accepted
        if accepted == 1:
            assert fields == (0x3ff8, 0x3c008, 0x4000, 0x3ffff, sum(fixture_bytes[0x4000:]) & 65535)
        else:
            assert fields == (0x3ff8, 0x4c008, 0x4000, 0x4ffff, sum(fixture_bytes[0x4000:0x4fffe]) & 65535)
        assert len(encoders) == 1 and encoders[0][2] == ('type1' if accepted == 1 else 'type2')
        assert actual[:0x3ff8] == fixture_bytes[:0x3ff8]
        assert actual[0x3ff8:] != bytes(patched[0x3ff8:])
        assert actual[0x4000:] != fixture_bytes[0x4000:]
    else:
        assert result == 0
        assert current_type_sentinel(u, obj, label)
        assert bytes(u.mem_read(source, size)) == expected_source_failure_state(reads, fixture_bytes, size, label)
    if label == 'open_failure':
        assert reads == [] and closes == [] and selected == 0xdddddddd and fields == (0xcccccccc,)*4+(0xcccc,)
    else:
        assert len(closes) == 1
        if accepted:
            assert len(closes) == 1
        elif label in ('wrong_size', 'high_size_word', 'wrong_size_dialog_no'):
            assert selected == 0 and fields == (0xcccccccc,)*4+(0xcccc,) and not encoders
            assert any(0x42945c in m for m in messages)
        elif label in ('short_read', 'negative_read'):
            assert selected == 1 and fields == (0xcccccccc,)*4+(0xcccc,) and not encoders
        elif label == 'type2_short_read':
            assert selected == 2 and fields == (0xcccccccc,)*4+(0xcccc,) and not encoders
        elif label in ('type2_all_zero', 'type2_all_ff', 'type2_marker_fail', 'wrong_size_dialog_yes_bad_marker'):
            assert selected == 0 and fields == (0xcccccccc,)*4+(0xcccc,) and not encoders
            assert any(0x42937c in m for m in messages)
        else:
            raise AssertionError(label)
    rows.append(dict(case=label, result=result, file_read_counts=reads, closes=len(closes), selected_type=hex(selected),
                     source_start=hex(fields[0]), source_length=hex(fields[1]), range_begin=hex(fields[2]),
                     range_end=hex(fields[3]), pre_transform_byte_sum=hex(fields[4]),
                     original_encoder_calls=encoders, output_sha256=hashlib.sha256(actual).hexdigest(),
                     ui_dialog_answers=dialog_answers, messages=messages,
                     skipped_ui_spans=logs, matches=True))

print(json.dumps(dict(artifact='IAW5xWriter_V0.24.exe', sha256=digest, entry_va='0x405970',
                     synthetic_only=True, stubbed_callees=[hex(x) for x in counts],
                     skipped_ui_spans=['0x405a7a..0x405aea (string-build/dialog preamble; dialog result emulated at the branch)',
                                       '0x405f51..0x405fb4 (checksum-format/UI-only span)'],
                     cases=rows), indent=2))
