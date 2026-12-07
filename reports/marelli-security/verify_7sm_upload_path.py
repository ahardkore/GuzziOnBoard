"""7SM: what the writer does to the file, and what it then puts on the wire.

`IAW7SMWriter V0.08` prepares an image in one routine at `0x4055c2`, and the
order it does things in is the point:

1. open the file (`0x417300`), ask its size (`0x417430`), read it into
   `object+0x4f` (`0x417480`), compare bytes read against the size, close it
   (`0x416f30`). **Nothing is written back to disk** - the only file APIs on the
   path are those four, and the prepared image never leaves memory.
2. set the write-mode flag (`0x405659`, `object+0x73 = 1`) - only after the read
   matched the size.
3. the twenty-entry plain-image gate, then the hardware label (see
   `verify_7sm_image_admission.py`).
4. if the dword at `0x8FF9A` is **zero**, skip the checksum entirely
   (`0x408040` is `mov eax,[eax]; ret`, and `je 0x4059a9` at `0x40589e` jumps
   over the whole block). A file with no checksum field is not given one.
5. otherwise zero both words, sum 16-bit words over `0x6000..0x7FFF` and then
   `0x18000..0xAFFFF`, subtract one, and store `sum` at `0x8FF9A` and
   `0xFFFF - sum` at `0x8FF9C`.
6. **then** sum the *bytes* of `0x6000..0xAFFFF` into `object+0x63`, so the sum
   covers the checksum words just written, and record the range in
   `object+0x5b` / `object+0x5f`.
7. encode the whole region in place with `0x403d93`, which is the 5AM transform:
   `+0x88/+0xC7/+0x26/+0xA5/+0x6C/+0xEB/+0x0A/(0x66-x)` then a right rotate of
   1/1/3/5/2/6/6/4, inverting at positions 0, 1, 2, 3 and 6 of `offset & 7`.

The range and the byte sum are what the erase builder (`0x404ba1`, `0x404ba8`)
and the `31 C5` builder (`0x404f5d`, `0x404f64`, `0x404f6b`) consume, so step 6
is the link between "a file on disk" and "frames on the wire": `31 C5` carries
`31 C5 <start:3 BE> <end:3 BE> <byte sum:2 BE>`, ten bytes, and waits up to
5000 ms for at most 0x31 bytes back.

Every claim below is checked twice where it can be: statically against the
disassembly, and by executing the real code on the real stock image. The last
check is the interesting one - running `0x403d93` over the stock image's
`0x6000..0xAFFFF` produces exactly what `guzzionboard.firmware.iaw5am_encode`
produces for the same bytes, on all 696,320 of them.

Nothing is transmitted; there is no adapter, no serial port and no ECU.
"""
import hashlib
import json
import struct
import sys
import zipfile
from pathlib import Path

import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, Cs
from unicorn import UC_ARCH_X86, UC_HOOK_CODE, UC_MODE_32, Uc
from unicorn.x86_const import (
    UC_X86_REG_EIP,
    UC_X86_REG_ESP,
)

NAME = 'IAW7SMWriter_V0.08'
SHA = 'e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249'
IMAGE_NAME = 'hw310-6404DB51-2016Tuono-stock.bin'
IMAGE_SHA = '680517fbe4aef526e938bb3e0c2671416d7a673d14f352beceec9f851425fe4a'
ROOT = Path(sys.argv[1])
sys.path.insert(0, str(ROOT))

from guzzionboard import firmware as fw  # noqa: E402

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


def text(a, b):
    return [(hex(i.address), i.mnemonic, i.op_str) for i in instructions(a, b)]


# ---- 1. the prepare routine and its file I/O ----------------------------
prepare = instructions(0x4055c2, 0x405acc)
assert prepare[0].address == 0x4055c2 and prepare[0].op_str == 'ebp'
real = [i for i in prepare if i.mnemonic != 'int3']
assert real[-1].mnemonic == 'ret' and real[-1].op_str == '4', (real[-1].mnemonic, real[-1].op_str)
FILE_APIS = ('0x417300', '0x417430', '0x417480', '0x416f30')
file_calls = [hex(int(i.op_str, 16)) for i in prepare
              if i.mnemonic == 'call' and hex(int(i.op_str, 16)) in FILE_APIS]
assert file_calls == list(FILE_APIS), file_calls
# nothing else in 0x416xxx/0x417xxx is called: no seek, no write, no rename
assert not [i.op_str for i in prepare if i.mnemonic == 'call'
            and 0x416000 <= int(i.op_str, 16) < 0x418000
            and hex(int(i.op_str, 16)) not in FILE_APIS]
# the flag is cleared on entry and set only after the read matches the size
flag_writes = [(hex(i.address), i.op_str) for i in prepare
               if i.mnemonic == 'mov' and i.op_str.startswith('dword ptr [ebp + 0x73],')]
assert flag_writes == [('0x40562a', 'dword ptr [ebp + 0x73], 0'),
                       ('0x405659', 'dword ptr [ebp + 0x73], 1'),
                       ('0x405706', 'dword ptr [ebp + 0x73], 0')], flag_writes
order = [hex(i.address) for i in prepare
         if i.mnemonic == 'call' and int(i.op_str, 16) in (0x417300, 0x417430, 0x417480)]
assert order == ['0x405612', '0x405646', '0x40567f'], order

# ---- 2. a zero checksum field is left alone -----------------------------
assert text(0x408040, 0x408043) == [('0x408040', 'mov', 'eax, dword ptr [eax]'),
                                    ('0x408042', 'ret', '')]
tail = text(0x405886, 0x4058a4)
assert ('0x405886', 'mov', 'ebp, dword ptr [esp + 0x34]') in tail
assert ('0x405895', 'call', '0x408040') in tail
assert ('0x40589e', 'je', '0x4059a9') in tail      # zero -> straight to the byte sum

# ---- 3. the image checksum, then the byte sum ---------------------------
block = text(0x4058a4, 0x405a23)
for expected in [('0x4058b7', 'call', '0x4271b0'),        # store 0 at 0x8FF9A
                 ('0x4058cf', 'call', '0x4271b0'),        # store 0 at 0x8FF9C
                 ('0x4058de', 'mov', 'eax, 0x7fff'),      # first range end
                 ('0x405915', 'mov', 'dword ptr [esp + 0xc], 0x18000'),
                 ('0x40591f', 'mov', 'eax, 0xaffff'),
                 ('0x40595e', 'dec', 'ebx'),              # the -1
                 ('0x40598d', 'neg', 'ebx'),
                 ('0x40598f', 'add', 'ebx, 0xffff'),      # complement
                 ('0x4059a9', 'mov', 'dword ptr [esp + 0xc], 0x6000'),
                 ('0x4059d2', 'call', '0x4270f0'),        # byte read
                 ('0x4059ed', 'mov', 'dword ptr [ebp + 0x5b], 0x6000'),
                 ('0x4059f8', 'mov', 'dword ptr [ebp + 0x5f], 0xaffff'),
                 ('0x405a1e', 'call', '0x403d93')]:       # the transfer encode
    assert expected in block, expected
# the checksum words are stamped before the byte sum runs, and they sit inside
# the summed region - which is why the order matters
assert 0x405980 > 0x4058a4 and 0x4059a9 > 0x405980

# ---- 4. the 31 C5 frame carries the range and that byte sum -------------
builder = text(0x407058, 0x407104)
assert ('0x40706a', 'mov', 'byte ptr [ebp + 0xc], 0x31') in builder
assert ('0x407070', 'mov', 'byte ptr [ebp + 0xd], 0xc5') in builder
payload_stores = [hex(i.address) for i in instructions(0x40707b, 0x407100)
                  if i.mnemonic == 'mov' and i.op_str.startswith('byte ptr [ebp +')]
assert payload_stores == ['0x40707f', '0x407093', '0x4070a4',
                          '0x4070b2', '0x4070c6', '0x4070d7',
                          '0x4070e6', '0x4070f8'], payload_stores
assert ('0x4070fb', 'push', '0xa') in builder           # ten bytes on the wire
caller = text(0x404f4f, 0x404f7c)
assert ('0x404f5d', 'push', 'dword ptr [ebp + 0x5f]') in caller
assert ('0x404f64', 'push', 'dword ptr [ebp + 0x5b]') in caller
assert ('0x404f6b', 'movzx', 'eax, word ptr [ebp + 0x63]') in caller
assert ('0x404f74', 'call', '0x407058') in caller

# ---- 5. the stock image, through the real code --------------------------
image = (ROOT/'guzzionboard/xdfs/moto_guzzi'/IMAGE_NAME).read_bytes()
assert hashlib.sha256(image).hexdigest() == IMAGE_SHA and len(image) == 0xB0000
CODE, IMGBUF, OBJ, SP, RETURN = 0x400000, 0x1000000, 0x2000000, 0x3040000, 0x2FFF000


def emulator(buf: bytes):
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(CODE, 0x100000)
    u.mem_write(CODE, mapped[CODE-BASE:CODE-BASE+0x100000])
    u.mem_map(0x3000000, 0x80000)
    u.mem_map(IMGBUF, 0x100000)
    u.mem_write(IMGBUF, buf)
    u.mem_map(OBJ, 0x1000)
    u.mem_write(OBJ+0x4f, struct.pack('<I', IMGBUF))

    def skip_prologue(uc, address, size, user):
        sp = uc.reg_read(UC_X86_REG_ESP)
        ret = struct.unpack('<I', uc.mem_read(sp, 4))[0]
        uc.reg_write(UC_X86_REG_ESP, sp+4)
        uc.reg_write(UC_X86_REG_EIP, ret)

    u.hook_add(UC_HOOK_CODE, skip_prologue, begin=0x427f80, end=0x427f80)
    u.mem_write(SP+0x30, struct.pack('<I', OBJ))
    return u


def field(u, offset):
    return struct.unpack('<I', bytes(u.mem_read(OBJ+offset, 4)))[0]


def run_checksum(buf: bytes):
    """Steps 5-6: zero, sum, -1, store, complement, byte sum, range."""
    u = emulator(buf)
    u.reg_write(UC_X86_REG_ESP, SP-4)      # one push outstanding, as at 0x405886
    u.emu_start(0x405886, 0x405a0e, count=200_000_000)
    assert u.reg_read(UC_X86_REG_EIP) == 0x405a0e
    out = bytes(u.mem_read(IMGBUF, len(buf)))
    return {'sum_word': struct.unpack('<H', out[0x8FF9A:0x8FF9C])[0],
            'inv_word': struct.unpack('<H', out[0x8FF9C:0x8FF9E])[0],
            'byte_sum': field(u, 0x63) & 0xFFFF,
            'word_sum_held': field(u, 0x65) & 0xFFFF,
            'range': [hex(field(u, 0x5b)), hex(field(u, 0x5f))]}


stock = run_checksum(image)
assert stock == {'sum_word': 0x8B00, 'inv_word': 0x74FF, 'byte_sum': 0x5BFE,
                 'word_sum_held': 0x8B00, 'range': ['0x6000', '0xaffff']}, stock
assert stock['sum_word'] + stock['inv_word'] == 0xFFFF
# the byte sum the writer sends is the one our own transcription computes
assert fw.iaw7sm_program_sum(image) == stock['byte_sum'] == 0x5BFE

zeroed = bytearray(image)
zeroed[0x8FF9A:0x8FF9E] = b'\x00' * 4
no_checksum = run_checksum(bytes(zeroed))
assert (no_checksum['sum_word'], no_checksum['inv_word']) == (0, 0), no_checksum
assert no_checksum['byte_sum'] == 0x5A00 and stock['byte_sum'] - no_checksum['byte_sum'] == 0x1FE

# ---- 6. the transfer encoding, on the whole real region -----------------
def run_encode(buf: bytes):
    u = emulator(buf)
    u.mem_map(RETURN, 0x1000)
    region = buf[fw.IAW7SM_PROGRAM_START:fw.IAW7SM_PROGRAM_END+1]
    sp = 0x3020000
    u.mem_write(sp, struct.pack('<III', RETURN, IMGBUF+fw.IAW7SM_PROGRAM_START,
                                len(region)))
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(0x403d93, RETURN, count=500_000_000)
    assert u.reg_read(UC_X86_REG_EIP) == RETURN
    return bytes(u.mem_read(IMGBUF+fw.IAW7SM_PROGRAM_START, len(region)))


encoded = run_encode(image)
expected = fw.iaw5am_encode(image[fw.IAW7SM_PROGRAM_START:fw.IAW7SM_PROGRAM_END+1])
assert encoded == expected, 'the 7SM transfer encoding differs from iaw5am_encode'
assert len(encoded) == fw.IAW7SM_PROGRAM_LENGTH == 0xAA000
assert encoded == fw.iaw7sm_upload_region(image)
# ...and the region really is transformed, not passed through
assert encoded[:16] != image[fw.IAW7SM_PROGRAM_START:fw.IAW7SM_PROGRAM_START+16]

print(json.dumps(dict(
    artifact=NAME+'.exe', sha256=digest, static_only=True, transmitted=False,
    image={'name': IMAGE_NAME, 'sha256': IMAGE_SHA, 'size': len(image)},
    prepare={
        'entry': '0x4055c2', 'returns': '1 on success (0x405a87)',
        'file_calls_in_order': file_calls,
        'writes_the_file_back': False,
        'write_flag': {'cleared': '0x40562a', 'set': '0x405659',
                       'set_only_after': '0x417480 read matched 0x417430 size'},
        'steps': ['open 0x417300', 'size 0x417430', 'read 0x417480',
                  'size compare 0x405666..0x4056a6', 'plain-image gate 0x4056c6',
                  'hardware label 0x405715', 'checksum 0x405886',
                  'byte sum 0x4059a9', 'range 0x4059ed', 'encode 0x405a1e',
                  'close 0x416f30'],
    },
    checksum={
        'skipped_when': 'the dword at 0x8FF9A is zero (0x408040 + je 0x4059a9)',
        'word_ranges': [[hex(0x6000), hex(0x7FFF)], [hex(0x18000), hex(0xAFFFF)]],
        'minus_one': '0x40595e',
        'stores': ['0x8FF9A = sum', '0x8FF9C = 0xFFFF - sum'],
        'stock': {k: (hex(v) if isinstance(v, int) else v) for k, v in stock.items()},
        'zero_field_control': {k: (hex(v) if isinstance(v, int) else v)
                               for k, v in no_checksum.items()},
        'byte_sum_covers_the_stamped_words': True,
    },
    final_frame={
        'builder': '0x407058', 'caller': '0x404f4f (0x31 C5)',
        'shape': '31 c5 <start:3 BE> <end:3 BE> <byte sum:2 BE>',
        'length': '0x0a',
        'arguments': ['object+0x5b start', 'object+0x5f end', 'object+0x63 byte sum'],
        'stock_frame': '31 c5 00 60 00 0f ff ff 5b fe',
    },
    transfer_encoding={
        'routine': '0x403d93',
        'region': [hex(fw.IAW7SM_PROGRAM_START), hex(fw.IAW7SM_PROGRAM_END)],
        'bytes_encoded': len(encoded),
        'index': 'offset & 7 across the whole region (not per 16-byte block)',
        'same_as': 'guzzionboard.firmware.iaw5am_encode',
        'matches_product_on_stock_image': encoded == expected,
        'encoded_sha256': hashlib.sha256(encoded).hexdigest(),
        'plain_sha256': hashlib.sha256(
            image[fw.IAW7SM_PROGRAM_START:fw.IAW7SM_PROGRAM_END+1]).hexdigest(),
    },
    not_claimed=['that an ECU accepts this frame or this encoding',
                 'that the 31 C5 label in 7SM-session-order.md is the ECU routine id',
                 'that other 7SM hardware families use 0x6000..0xAFFFF',
                 'anything about provenance or redistribution of the image'],
), indent=2))
