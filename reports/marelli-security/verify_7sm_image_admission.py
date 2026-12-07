"""7SM admission: what makes an image writable, and where its hardware label comes from.

Two gates run in `IAW7SMWriter V0.08` between "file opened" and "checksum
stamped", both read here and then checked against the one stock image in the
tree (`guzzionboard/xdfs/moto_guzzi/hw310-6404DB51-2016Tuono-stock.bin`).

1. **The plain-image gate** (`0x4056c6..0x405715`). With `object+0x73 == 1` it
   reads the **twenty** little-endian words at image offsets `4*i`,
   `i = 1..20`, through a 16-bit load (`0x4271a0` is `movzx eax, word [eax]`),
   and requires every one to equal `0x1FA`. The first mismatch raises
   *"This file is not a plain 7SM image! No valid jump table."* and clears the
   flag at `0x405706`, which disables the write mode. Word 0 at offset 0 is
   **not** checked. This corrects `7SM-session-order.md` §4, which said the
   flagged path checks "only word 1" and that the unflagged path "walks the
   table": twenty entries are checked, and the unflagged path leaves at
   `0x405a8e` without reading an entry.

2. **The hardware label** is taken from the image, not from the file name or a
   live reply. Primary branch (`0x405715..0x405793`): search `0x8FF60..0x8FFFF`
   for `IAW7SMHW` (`0x42b692`) and copy the **eleven** characters starting
   there into `object+0x77` (`0x426f80` with length `0xb`, capacity `0x18`).
   Fallback (`0x405793..0x405834`, entered only when that search fails): search
   `0x5FE0..0x5FFF` for `Boot7SM` (`0x42b4d0`) and compare a two-character field
   with `50` (`0x42b4fc`) and `64` (`0x42b68c`), assigning `IAW7SMHW1xx`
   (`0x42b474`) or `IAW7SMHW3xx` (`0x42bd72`). The polarity is decodable:
   `0x408080` returns 1 on equality, so the `je` after each call is taken when
   the strings *differ*.

On the stock image the gate passes on all twenty entries (offsets `0x4..0x50`
read `fa 01`) and the primary branch finds `IAW7SMHW310` at `0x8FFA2`, so the
label is the image's own hardware string - the same eleven bytes the
identification block records. The `Boot7SM` fallback is present in this image
(`MM Boot7SM 64Mz r02` at `0x5FE0`) but is not consulted.

The fallback reads its two characters eight positions past the marker, which is
exactly where `64` sits in `Boot7SM 64Mz` - the marker is seven characters and
one separator follows it. What is not established: whether `0x404853` returns a
byte pointer or a character pointer into a converted copy (in this image both
readings give the same two characters), what a label other than `IAW7SMHW3xx`
selects downstream, and whether every 7SM image carries both blocks.

Nothing is transmitted; the image is read from the working tree.
"""
import hashlib
import json
import re
import struct
import sys
import zipfile
from pathlib import Path

import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, CS_OP_IMM, Cs

NAME = 'IAW7SMWriter_V0.08'
SHA = 'e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249'
IMAGE_NAME = 'hw310-6404DB51-2016Tuono-stock.bin'
IMAGE_SHA = '680517fbe4aef526e938bb3e0c2671416d7a673d14f352beceec9f851425fe4a'
ROOT = Path(sys.argv[1])

with zipfile.ZipFile(ROOT/'vendor/guzzidiag/tools'/f'{NAME}.zip') as z:
    data = z.read(NAME+'.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == SHA
pe = pefile.PE(data=data)
mapped = pe.get_memory_mapped_image()
BASE = pe.OPTIONAL_HEADER.ImageBase
md = Cs(CS_ARCH_X86, CS_MODE_32)
md.detail = True


def instructions(a, b):
    return list(md.disasm(mapped[a-BASE:b-BASE], a))


def wstr(va, limit=120):
    out = []
    for i in range(limit):
        v = struct.unpack_from('<H', mapped, va-BASE+2*i)[0]
        if not v:
            return ''.join(out)
        out.append(chr(v))
    return ''.join(out)


def u32(v):
    return v & 0xFFFFFFFF


# ---- 1. the admission gate ------------------------------------------------
gate = instructions(0x4056b0, 0x405715)
cmp_sites = [(hex(i.address), i.op_str) for i in gate
             if i.mnemonic == 'cmp' and i.op_str.endswith('0x1fa')]
assert cmp_sites == [('0x4056e9', 'ebx, 0x1fa')], cmp_sites
# the loop bound is 0x14 and the first index is 1
limit = [(hex(i.address), i.op_str) for i in gate if i.mnemonic == 'mov' and i.op_str == 'eax, 0x14']
assert limit == [('0x4056c6', 'eax, 0x14')], limit
start = [(hex(i.address), i.op_str) for i in gate if i.mnemonic == 'mov' and 'dword ptr [esp + 8], 1' in i.op_str]
assert len(start) == 1, start
# the entry address is base + index*4 and the load is 16-bit
entry = [(hex(i.address), i.mnemonic, i.op_str) for i in gate
         if i.address in (0x4056d5, 0x4056dc, 0x4056df)]
assert entry == [('0x4056d5', 'mov', 'ebx, dword ptr [ebp + 0x4f]'),
                 ('0x4056dc', 'shl', 'edi, 2'),
                 ('0x4056df', 'add', 'ebx, edi')], entry
reader = instructions(0x4271a0, 0x4271ac)
assert [(i.mnemonic, i.op_str) for i in reader][:3] == [
    ('mov', 'eax, dword ptr [esp + 4]'),
    ('movzx', 'eax, word ptr [eax]'),
    ('ret', '4')], reader
# failure path: message, box, flag cleared
assert wstr(0x42b23e).startswith('This file is not a plain 7SM image!')
assert any(i.mnemonic == 'mov' and i.op_str == 'dword ptr [ebp + 0x73], 0' for i in
           instructions(0x4056f1, 0x405710))
# the unflagged path leaves the gate without reading an entry
unflagged = instructions(0x405834, 0x405848)
assert [(i.mnemonic, i.op_str) for i in unflagged][:4] == [
    ('mov', 'ebp, dword ptr [esp + 0x30]'),
    ('mov', 'ebx, dword ptr [ebp + 0x73]'),
    ('and', 'ebx, ebx'),
    ('je', '0x405a8e')], unflagged[:4]

# ---- 2. the hardware-family label ---------------------------------------
# Primary branch (0x405715..0x405793): search the identification window for
# "IAW7SMHW" and copy the eleven characters starting there into object+0x77.
primary = instructions(0x405715, 0x405793)
assert [(hex(i.address), i.op_str) for i in primary if i.mnemonic == 'push'
        and i.op_str in ('0x8ff60', '0x8ffff', '0x18')][:3] == [
    ('0x405715', '0x18'), ('0x40571a', '0x8ffff'), ('0x40571f', '0x8ff60')]
assert [(hex(i.address), hex(u32(i.operands[1].imm))) for i in primary
        if i.mnemonic == 'mov' and len(i.operands) == 2 and i.operands[1].type == CS_OP_IMM
        and 0x42b000 <= u32(i.operands[1].imm) < 0x42c000] == [('0x40572b', '0x42b692')]
assert wstr(0x42b692) == 'IAW7SMHW'
assert any(i.mnemonic == 'je' and i.op_str == '0x405793' for i in primary)   # not found -> fallback
copy = [(hex(i.address), i.op_str) for i in primary
        if i.mnemonic == 'push' and i.op_str in ('0xb', '0x18')][-2:]
assert copy == [('0x405761', '0x18'), ('0x405766', '0xb')], copy          # len 11, cap 0x18
assert any(i.mnemonic == 'lea' and i.op_str == 'eax, [ebp + 0x77]' for i in primary)
# object+0x77 is the same slot the fallback writes, and object comes from [esp+0x30]
assert any(i.mnemonic == 'lea' and i.op_str == 'ecx, [ebp + 0x77]' for i in
           instructions(0x405801, 0x405830))

# Fallback branch (0x405793..0x405834), only reached without an identification block.
fallback = instructions(0x405793, 0x405834)
assert [(hex(i.address), i.op_str) for i in fallback if i.mnemonic == 'push'
        and i.op_str in ('0x5fe0', '0x5fff', '0x18')][:3] == [
    ('0x405793', '0x18'), ('0x405798', '0x5fff'), ('0x40579d', '0x5fe0')]
assert [(hex(i.address), hex(u32(i.operands[1].imm))) for i in fallback
        if i.mnemonic == 'mov' and len(i.operands) == 2 and i.operands[1].type == CS_OP_IMM
        and 0x42b000 <= u32(i.operands[1].imm) < 0x42c000] == [
    ('0x4057a9', '0x42b4d0'), ('0x4057f4', '0x42b4fc'),
    ('0x405805', '0x42b474'), ('0x405816', '0x42b68c'), ('0x405827', '0x42bd72')]
assert (wstr(0x42b4d0), wstr(0x42b4fc), wstr(0x42b68c)) == ('Boot7SM', '50', '64')
assert (wstr(0x42b474), wstr(0x42bd72)) == ('IAW7SMHW1xx', 'IAW7SMHW3xx')
# polarity: 0x408080 returns 1 when equal, so `je` after it means "different"
compare_fn = [(i.mnemonic, i.op_str) for i in instructions(0x408092, 0x4080c0)]
assert ('mov', 'eax, 1') in compare_fn and ('xor', 'eax, eax') in compare_fn

# ---- 3. the stock image against both ------------------------------------
image = (ROOT/'guzzionboard/xdfs/moto_guzzi'/IMAGE_NAME).read_bytes()
assert hashlib.sha256(image).hexdigest() == IMAGE_SHA
assert len(image) == 0xB0000


def gate_words(buf):
    return [struct.unpack_from('<H', buf, 4*i)[0] for i in range(1, 21)]


assert gate_words(image) == [0x1FA] * 20, [hex(w) for w in gate_words(image)]
assert struct.unpack_from('<H', image, 0)[0] == 0x00FA      # entry 0 is not checked
broken = bytearray(image)
struct.pack_into('<H', broken, 4*7, 0x1FB)
assert gate_words(bytes(broken)) != [0x1FA] * 20
assert gate_words(bytes(broken))[6] == 0x1FB

# primary branch: the identification window carries the label itself
ident = image[0x8FF60:0x90000]
assert ident.count(b'IAW7SMHW') == 1
ident_at = 0x8FF60 + ident.index(b'IAW7SMHW')
assert ident_at == 0x8FFA2, hex(ident_at)
label = image[ident_at:ident_at+11].decode('ascii')
assert label == 'IAW7SMHW310', label
assert len(label) == 11 and label[:8] == 'IAW7SMHW'

# the fallback window, recorded but not consulted for this image
window = image[0x5FE0:0x6000]
assert window.count(b'Boot7SM') == 1 and 0x5FE0 + window.index(b'Boot7SM') == 0x5FEF
text = ''.join(chr(b) if 32 <= b < 127 else '.' for b in window)
fallback_tokens = [t for t in (wstr(0x42b4fc), wstr(0x42b68c)) if t in text]
assert fallback_tokens == ['64'], (text, fallback_tokens)
# the fallback reads two characters eight positions past the marker (the marker
# is seven characters, then one separator). Whether 0x404853 returns a byte
# pointer or a character pointer is not decoded, but in this image both readings
# land on the same two characters.
assert image[0x5FEF+7:0x5FEF+9] == b' 6'
assert image[0x5FEF+8:0x5FEF+10] == b'64'
outside = [m.start() for m in re.finditer(b'IAW7SMHW', image) if m.start() != ident_at]

print(json.dumps(dict(
    artifact=NAME+'.exe', sha256=digest, static_only=True, transmitted=False,
    image={'name': IMAGE_NAME, 'sha256': IMAGE_SHA, 'size': len(image)},
    admission_gate={
        'loop': '0x4056c6..0x405715',
        'entries_checked': 20, 'first_index': 1, 'last_index': 20,
        'entry_stride': 4, 'read_width': 16, 'required_word': '0x1fa',
        'entry_zero_checked': False,
        'reader': '0x4271a0 (movzx eax, word [eax])',
        'on_mismatch': 'message 0x42b23e, then object+0x73 = 0 at 0x405706',
        'failure_message': wstr(0x42b23e),
        'unflagged_path': '0x405834 -> 0x405a8e (no entry is read)',
        'stock_image_passes': gate_words(image) == [0x1FA] * 20,
    },
    hardware_label={
        'destination': 'object+0x77',
        'primary': {
            'window': [hex(0x8FF60), hex(0x8FFFF)],
            'search_literal': wstr(0x42b692),
            'copied_chars': 11,
            'stock_image_marker_at': hex(ident_at),
            'stock_image_label': label,
        },
        'fallback': {
            'reached_only_if': 'the primary search finds nothing (je 0x405793)',
            'window': [hex(0x5FE0), hex(0x5FFF)],
            'search_literal': wstr(0x42b4d0),
            'comparators': {'50': 'IAW7SMHW1xx', '64': 'IAW7SMHW3xx'},
            'compare_polarity': '0x408080 returns 1 on equality, so `je` after it is taken when the strings differ',
            'stock_image_window_text': text,
            'stock_image_matching_tokens': fallback_tokens,
            'two_chars_at_marker_plus_8': image[0x5FEF+8:0x5FEF+10].decode('ascii'),
            'stock_image_consulted': False,
        },
    },
    negative_controls=[
        {'patch': 'word at 4*7 -> 0x1FB', 'gate_passes': gate_words(bytes(broken)) == [0x1FA] * 20},
    ],
    not_claimed=['the return type of 0x404853 (byte pointer vs character pointer); both readings '
                 'land on the same two characters in the stock image',
                 'what a label other than IAW7SMHW3xx selects in the write path',
                 'that every 7SM image carries both blocks',
                 'ECU acceptance of anything'],
), indent=2))
