"""How a family tool puts a 32-bit address into a request frame.

The MIU G4/11MP result (`MIUG4-11MP-storeddata.md`) says those paths never send
an address. `request-surface.md` says the three big diagnostic tools cannot
either. Both are negative results, and a negative result is only worth as much
as the positive control next to it. This is that control.

IAWMIUG3Reader is a tool that demonstrably *does* read memory over the window
c00000..c80000. The interesting question is not "does it", it is "by what
mechanism", because that mechanism is what the other tools lack.

The mechanism is a shift-split. The block builder 0x402310 takes the address as
one 32-bit argument and cuts it into frame bytes:

    402333  mov ebx, [esp + 0x1c]     ; address argument
    402337  sar ebx, 0x10             ; byte 2 of the address
    40233b  push ebp / pop ebp        ; (the Delphi frame-reload idiom)
    40233e  mov [ebp + 0xe], al
    402345  and ebx, 0xffff
    40234b  sar ebx, 8
    402352  mov [ebp + 0xf], al       ; byte 1
    402355  and ebx, 0xff
    402363  mov [ebp + 0x10], al      ; byte 0

with the selector at +0xd (from ``[esp+0x18]``) and the count at +0x11 (from
``[esp+0x20]``), pushed as a 6-byte frame (``push 6`` at 0x402381) and sent
through 0x401bfe. The caller sets the window and steps it:

    4026e9  mov [esp + 8], 0xc00000
    4026f6  mov eax, [esp + 0x18]     ; running offset (0, 240, 480, ...)
    4026ff  mov eax, 0x23             ; service: readMemoryByAddress
    402709  call 0x402310

and wraps it to 0xc80000 at 0x402771..0x402785.

So the address reaches the wire **without any wide store into the frame** --
it is shifted in one byte at a time. That is precisely why a request-surface
census that only looks at store width is correct for the tools it covers and
must not be extended to these without checking for this pattern.

A correction this file records: an earlier pass described 0x40458e as a
"parameter-driven body builder" that expands a parameter with length prefixes.
It is not. 0x40458e is a receive-side parser: it accumulates a 64-bit checksum
in a ``dec edx / jne`` loop (0x404590..0x4045a0) and then switches on a field
index 0..5 (0x4046cf..0x40484d), comparing bytes against 0x10, 0x7f, 0x40 and
0xff to decide field widths. Its callers pass ``lea eax, [ebp + 0x14c]`` -- the
RX buffer -- not the TX frame at +0xc. Asserted below.

Static only. No byte is sent.
"""
import hashlib
import json
from pathlib import Path
import sys
import zipfile

import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, CS_OP_IMM, Cs

root = Path(sys.argv[1])
NAME = 'IAWMIUG3Reader_V0.05'
FRAME = 0x4239d4
md = Cs(CS_ARCH_X86, CS_MODE_32)
md.detail = True

with zipfile.ZipFile(root/'vendor/guzzidiag/tools'/f'{NAME}.zip') as z:
    data = z.read(NAME+'.exe')
digest = hashlib.sha256(data).hexdigest()
pe = pefile.PE(data=data, fast_load=True)
mapped = pe.get_memory_mapped_image()
BASE = pe.OPTIONAL_HEADER.ImageBase


def insns(a, b):
    return list(md.disasm(mapped[a-BASE:b-BASE], a))


# ---- 0x402310: address argument split into four frame bytes ----------------
b = insns(0x402310, 0x4023a0)
assert b[0].mnemonic == 'push' and b[0].op_str == 'ebp'
# the selector comes from [esp+0x18] and lands at +0xd
assert [(i.mnemonic, i.op_str) for i in b if i.address in (0x402323, 0x402330)] == [
    ('mov', 'byte ptr [ebp + 0xc], 0x36'), ('mov', 'byte ptr [ebp + 0xd], al')]
# the address argument at [esp+0x1c] is shifted three times
shifts = [(i.address, i.mnemonic, i.op_str) for i in b
          if i.address in (0x402333, 0x402337, 0x402345, 0x40234b, 0x402355, 0x402359)]
assert shifts == [
    (0x402333, 'mov', 'ebx, dword ptr [esp + 0x1c]'),
    (0x402337, 'sar', 'ebx, 0x10'),
    (0x402345, 'and', 'ebx, 0xffff'),
    (0x40234b, 'sar', 'ebx, 8'),
    # the low byte re-loads the argument rather than reusing the masked value
    (0x402355, 'mov', 'ebx, dword ptr [esp + 0x1c]'),
    (0x402359, 'and', 'ebx, 0xff')], shifts
# ...and written as four single bytes at +0xe, +0xf, +0x10, then the count at +0x11
frame_writes = [(i.address, i.op_str) for i in b
                if i.mnemonic == 'mov' and i.operands[0].type == 3
                and i.operands[0].mem.base == 20 and 0xc <= i.operands[0].mem.disp <= 0x11]
assert [w[0] for w in frame_writes] == [0x402323, 0x402330, 0x40233e, 0x402352,
                                        0x402363, 0x40236f], [hex(w[0]) for w in frame_writes]
assert all(i.operands[0].size == 1 for i in b
           if i.mnemonic == 'mov' and i.operands[0].type == 3
           and i.operands[0].mem.base == 20 and i.operands[0].mem.disp >= 0xc)
# the frame is six bytes, and it goes out through the send primitive
# immediate pushes only; `push eax` carries the literal 1 through a register
assert [i.operands[0].imm for i in insns(0x402372, 0x402390)
        if i.mnemonic == 'push' and i.operands[0].type == CS_OP_IMM] == [3, 6, 2]
assert [(i.address, i.op_str) for i in insns(0x40237b, 0x402382)] == [
    (0x40237b, 'eax, 1'), (0x402380, 'eax')]
assert [i.op_str for i in insns(0x40238a, 0x402398) if i.mnemonic == 'call'] == ['0x401bfe']

# ---- the caller supplies the window and steps it --------------------------
caller = insns(0x4026b6, 0x402800)
assert [i.operands[1].imm for i in caller
        if i.mnemonic == 'mov' and i.op_str == 'dword ptr [esp + 8], 0xc00000'] == [0xc00000]
assert [i.address for i in caller
        if i.mnemonic == 'mov' and i.op_str == 'dword ptr [esp + 8], 0xc00000'] == [0x4026e9]
assert [i.op_str for i in insns(0x4026ff, 0x40270e) if i.mnemonic in ('mov', 'push', 'call')] == [
    'eax, 0x23', 'eax', 'dword ptr [esp + 0x34]', '0x402310']
# chunk size 0xf0 and the wrap at 0xc80000
assert [i.operands[1].imm for i in caller
        if i.mnemonic == 'mov' and i.op_str == 'dword ptr [esp + 0x14], 0xf0'] == [0xf0]
assert [i.op_str for i in insns(0x40276d, 0x402772) if i.mnemonic == 'add'] == [
    'ebx, dword ptr [esp + 0x14]']
assert [i.operands[1].imm for i in insns(0x402771, 0x402778) if i.mnemonic == 'cmp'] == [0xc80000]

# ---- 0x40458e is an RX parser, not a TX body builder ----------------------
rx = insns(0x40458e, 0x404890)
# 64-bit checksum accumulator initialised negative and incremented in a loop
assert [(i.address, i.mnemonic, i.op_str) for i in rx[:8]] == [
    (0x40458e, 'push', 'ebx'), (0x40458f, 'push', 'edi'),
    (0x404590, 'mov', 'edx, 0xb'), (0x404595, 'sub', 'esp, 4'),
    (0x404598, 'mov', 'dword ptr [esp], 0'), (0x40459f, 'dec', 'edx'),
    (0x4045a0, 'jne', '0x404595'), (0x4045a2, 'mov', 'dword ptr [esp + 8], 0xffffff9d')]
# the field index is a loop counter, not an immediate: the switch is
#   mov ebx, N ; cmp ebx, dword ptr [esp]
# cases 1..6 are explicit; the first field is handled before the dispatch chain
assert [i.operands[1].imm for i in rx
        if i.mnemonic == 'mov' and i.op_str.startswith('ebx, ')
        and i.operands[1].type == CS_OP_IMM and i.operands[1].imm <= 6] == [1, 2, 3, 4, 5, 6]
assert len([i for i in rx if i.op_str == 'ebx, dword ptr [esp]']) >= 6
# width bytes are loaded into eax and compared indirectly, not as cmp immediates
widths = [i.operands[1].imm for i in rx
          if i.mnemonic == 'mov' and i.op_str.startswith('eax, ')
          and i.operands[1].type == CS_OP_IMM and i.operands[1].imm in (0x10, 0x7f, 0x40, 0xff)]
assert set(widths) >= {0x10, 0x7f, 0x40, 0xff}, widths
assert any(i.op_str == 'ebx, eax' for i in rx), 'width comparison is cmp ebx, eax'
# it is called with the RX buffer (frame+0x14c), never frame+0xc
rx_call_args = [i.op_str for i in insns(0x403d16, 0x403d21) if i.mnemonic == 'lea']
assert rx_call_args == ['eax, [ebp + 0x14c]'], rx_call_args
assert [i.op_str for i in insns(0x403d10, 0x403d26) if i.mnemonic == 'call'] == ['0x40458e']
# and it never writes the TX frame's service byte
assert not [i for i in rx if i.mnemonic == 'mov' and i.operands[0].type == 3
            and i.operands[0].mem.base == 20 and i.operands[0].mem.disp == 0xc]

# ---- the 0x35 setup builder sends `35 23` with no address -----------------
setup = insns(0x403cb6, 0x403cff)
assert [(i.address, i.op_str) for i in setup
        if i.mnemonic == 'mov' and i.operands[0].type == 3
        and i.operands[0].mem.base == 20] == [
    (0x403cc9, 'byte ptr [ebp + 0xc], 0x35'),
    (0x403cd6, 'byte ptr [ebp + 0xd], al')]
# 0 (mode) and 1 (via eax) are pushed as well; immediates are 0 and 2, 2
assert [i.operands[0].imm for i in insns(0x403cd9, 0x403cf6)
        if i.mnemonic == 'push' and i.operands[0].type == CS_OP_IMM] == [0, 2, 2]
assert [(i.address, i.op_str) for i in insns(0x403ce2, 0x403ce9)] == [
    (0x403ce2, 'eax, 1'), (0x403ce7, 'eax')]

print(json.dumps({
    'artifact': NAME+'.exe',
    'sha256': digest,
    'address_mechanism': {
        'prep_function': '0x403cb6',
        'prep_request': '35 23 (2 bytes, no address)',
        'block_function': '0x402310',
        'block_frame': '6 bytes: +0xc=0x36, +0xd=selector, +0xe..+0x10=address '
                       'big-endian, +0x11=count',
        'address_split': ['sar ebx, 0x10 -> +0xe', 'sar ebx, 8 -> +0xf',
                          'and ebx, 0xff -> +0x10'],
        'send_primitive': '0x401bfe',
        'caller_move_va': '0x4026e9',
        'window': {'start': '0xc00000', 'end': '0xc80000', 'chunk': 0xf0},
    },
    'why_this_matters': 'the address reaches the frame one byte at a time from a '
                        'register, so a store-width census sees only 1-byte stores '
                        'and still the request carries an address. Store width '
                        'alone does not prove no-address -- it must be combined '
                        'with "no shift-split of an address argument".',
    'rx_parser': {
        'function': '0x40458e',
        'kind': 'receive-side field/checksum parser, not a TX body builder',
        'called_with': 'lea eax, [ebp + 0x14c]  (RX buffer)',
        'switch': 'field index 0..5, width bytes 0x10 / 0x7f / 0x40 / 0xff',
    },
    'correction': 'an earlier draft of request-surface.md called 0x40458e a '
                  'length-prefixed body builder; it is an RX parser',
    'not_claimed': ['that the 0x36 frame is accepted by the ECU',
                    'that 0xf0 is the ECU maximum chunk',
                    'that other families use the same opcode shape'],
    'static_only': True,
}, indent=2))
