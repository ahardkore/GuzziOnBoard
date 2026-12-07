"""7SM: the label finder's return contract, and where 0xB0000 comes from.

Three things the earlier reports left open, all decided by the bytes:

1. **`0x404853` returns a byte pointer, and the "+8" in the label fallback is
   eight bytes.** The routine converts the needle (mode argument 0x18 -> helper
   `0x4265a0`, 2 -> `0x4265f0`, 0x19 -> verbatim pointer) and then walks the
   image byte by byte from `image+start` while the cursor is below
   `image+end-needle_length`, testing each position with `0x427120`. That helper
   is `CompareMem`: a dword-wise loop with a byte tail, returning 1 on equality.
   On a match the cursor is stored at `[esp+4]` and returned at `0x404934`; on
   failure `[esp+4]` is still the zero pushed on entry. `ret 0x14` - five
   arguments. So in `verify_7sm_image_admission.py`'s fallback, `+8` is eight
   *bytes* past the marker, which is exactly the `64` of `Boot7SM 64Mz`.

2. **The 0xB0000 buffer is an allocation, not a validation.** The global object
   at `0x42f82c` gets `object+0x4f = GetMem(0xB0000)` (`0x426e10`) at `0x401132`;
   failure shows "Was not able to allocate memory!" (`0x42bacc`) in an `Error`
   box. The file is then read into that buffer with the file's own size as the
   count, and the byte count is compared against the size. Nothing compares the
   file size to 0xB0000 - a short file is read, "matches", and the checksum block
   still touches `0x8FF9A` in the rest of the buffer.

3. **"This file is to small !!!" can never appear.** `0x42b5dc` in an `Info` box
   (`0x42b588`) sits at `0x405a90`, and the only reference to that address in the
   whole code section is `je 0x405a90` at `0x405669`, which tests `object+0x73`
   immediately after `0x405659` set it to 1 with no store in between. The message
   is dead code in this build. A short read fails silently instead: `0x4056a6
   je 0x405a8e` skips to the close-and-return with the result still 0.

It also pins the `0x34` arguments, because they line up with the encoded region
of `verify_7sm_upload_path.py`: `0x404551(object, 0x6000, 1, 0xAA000)` - start,
flag, length - and `0x6000 + 0xAA000 = 0xB0000`.

Nothing is transmitted; the image is read from the working tree.
"""
import hashlib
import json
import struct
import sys
import zipfile
from pathlib import Path

import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, Cs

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


def text(a, b):
    return [(hex(i.address), i.mnemonic, i.op_str)
            for i in md.disasm(mapped[a-BASE:b-BASE], a)]


def wstr(va, limit=80):
    out = []
    for i in range(limit):
        v = struct.unpack_from('<H', mapped, va-BASE+2*i)[0]
        if not v:
            return ''.join(out)
        out.append(chr(v))
    return ''.join(out)


# ---- 1. the finder ------------------------------------------------------
finder = text(0x404853, 0x40494c)
assert ('0x404853', 'push', 'ebx') in finder
assert [op for addr, mn, op in finder if mn == 'push' and op == 'eax'][:6] == ['eax']*6
assert ('0x40485c', 'mov', 'edx, dword ptr [esp + 0x20]') in finder      # needle
assert ('0x404863', 'call', '0x408000') in finder                        # convert it
# the mode argument picks the conversion: 0x18, 2, or verbatim for 0x19
assert ('0x40486c', 'mov', 'ebx, 0x18') in finder
assert ('0x40487a', 'call', '0x4265a0') in finder
assert ('0x404885', 'mov', 'ebx, 2') in finder
assert ('0x404893', 'call', '0x4265f0') in finder
assert ('0x40489e', 'mov', 'ebx, 0x19') in finder
# the window is image+start .. image+end-length, in bytes
assert ('0x4048c4', 'mov', 'ebx, dword ptr [esp + 0x24]') in finder      # image
assert ('0x4048c8', 'add', 'ebx, dword ptr [esp + 0x28]') in finder      # + start
assert ('0x4048f7', 'sub', 'ebx, dword ptr [esp + 8]') in finder         # - length
# the test at each position, and the byte-wise advance
assert ('0x404915', 'call', '0x427120') in finder
assert ('0x40491a', 'and', 'eax, eax') in finder
assert ('0x40491c', 'je', '0x404929') in finder
assert ('0x404923', 'mov', 'dword ptr [esp + 4], eax') in finder         # store the cursor
assert ('0x40492d', 'inc', 'ebx') in finder
# the return value is that slot, so a pointer (or the zero pushed at entry)
assert ('0x404934', 'mov', 'eax, dword ptr [esp + 4]') in finder
assert ('0x40493a', 'xor', 'eax, eax') in finder
assert ('0x404948', 'ret', '0x14') in finder

# 0x427120 is CompareMem: dword loop, byte tail, 1 on equality
compare = text(0x427120, 0x42719e)
assert ('0x427160', 'mov', 'edx, dword ptr [esi]') in compare
assert ('0x427162', 'cmp', 'edx, dword ptr [ecx]') in compare
assert ('0x427164', 'jne', '0x427196') in compare
assert ('0x427180', 'mov', 'al, byte ptr [esi + ecx]') in compare
assert ('0x42718d', 'mov', 'eax, 1') in compare
assert ('0x427198', 'xor', 'eax, eax') in compare

# ---- 2. the stock image's two matches -----------------------------------
image = (ROOT/'guzzionboard/xdfs/moto_guzzi'/IMAGE_NAME).read_bytes()
assert hashlib.sha256(image).hexdigest() == IMAGE_SHA and len(image) == 0xB0000
hw_at = image.index(b'IAW7SMHW')
boot_at = image.index(b'Boot7SM')
assert hw_at == 0x8FFA2 and boot_at == 0x5FEF
assert 0x8FF60 <= hw_at <= 0x8FFFF and 0x5FE0 <= boot_at <= 0x5FFF
assert image[hw_at:hw_at+11].decode('ascii') == 'IAW7SMHW310'
# eight bytes past the Boot7SM marker: the marker is 7 bytes, then one separator
assert image[boot_at+8:boot_at+10] == b'64'
assert image[boot_at+7:boot_at+9] == b' 6'

# ---- 3. the 0xB0000 allocation -----------------------------------------
alloc = text(0x401123, 0x401160)
assert ('0x40112d', 'push', '0xb0000') in alloc
assert ('0x401132', 'call', '0x426e10') in alloc
assert ('0x401138', 'lea', 'ebp, [0x42f82c]') in alloc
assert ('0x40113e', 'pop', 'dword ptr [ebp + 0x4f]') in alloc
assert ('0x401146', 'jne', '0x40115e') in alloc
assert wstr(0x42bacc) == 'Was not able to allocate memory!'
# the read uses the file's own size as the count, and the compare is a silent fail
read = text(0x405664, 0x4056b0)
assert ('0x40567f', 'call', '0x417480') in read
assert ('0x40568f', 'cmp', 'ebx, dword ptr [esp + 0xc]') in read
assert ('0x4056a6', 'je', '0x405a8e') in read
close_tail = text(0x405aa1, 0x405acc)
assert ('0x405aa1', 'push', 'dword ptr [esp + 4]') in close_tail
assert ('0x405aa5', 'call', '0x416f30') in close_tail
assert not [1 for addr, mn, op in close_tail if mn == 'call' and op == '0x40ba93']

# ---- 4. "This file is to small !!!" is unreachable ----------------------
assert wstr(0x42b5dc) == 'This file is to small !!!'
assert wstr(0x42b588) == 'Info'
flags = text(0x405655, 0x405680)
assert ('0x405659', 'mov', 'dword ptr [ebp + 0x73], 1') in flags
assert ('0x405669', 'je', '0x405a90') in flags
assert not [1 for addr, mn, op in flags
            if mn == 'mov' and op.startswith('dword ptr [ebp + 0x73]') and addr != '0x405659']
targets = []
for section in [s for s in pe.sections if s.Name.rstrip(b'\0') in (b'.code', b'.text')]:
    a = BASE + section.VirtualAddress
    b = a + section.Misc_VirtualSize
    for ins in md.disasm(mapped[a-BASE:b-BASE], a):
        if '0x405a90' in ins.op_str:
            targets.append((hex(ins.address), ins.mnemonic, ins.op_str))
assert targets == [('0x405669', 'je', '0x405a90')], targets

# ---- 5. the 0x34 arguments line up with the encoded region --------------
download = text(0x406abf, 0x406ad8)
assert ('0x406abf', 'push', '0xaa000') in download
assert ('0x406ac4', 'push', '1') in download
assert ('0x406ac9', 'push', '0x6000') in download
assert ('0x406ad2', 'call', '0x404551') in download
assert fw.IAW7SM_PROGRAM_START + fw.IAW7SM_PROGRAM_LENGTH == fw.IAW7SM_IMAGE_SIZE
assert fw.IAW7SM_PROGRAM_LENGTH == 0xAA000 == len(fw.iaw7sm_upload_region(image))

print(json.dumps(dict(
    artifact=NAME+'.exe', sha256=digest, static_only=True, transmitted=False,
    image={'name': IMAGE_NAME, 'sha256': IMAGE_SHA, 'size': len(image)},
    finder={
        'entry': '0x404853', 'returns': 'ret 0x14',
        'result': 'byte pointer into the image, or 0',
        'needle_conversion': {'0x18': '0x4265a0', '2': '0x4265f0',
                              '0x19': 'verbatim pointer'},
        'window': 'image+start .. image+end-needle_length',
        'compare_helper': {'address': '0x427120', 'kind': 'CompareMem',
                           'returns': '1 on equality, 0 otherwise'},
        'cursor_store': '0x404923 (mov [esp+4], eax)',
        'cursor_return': '0x404934 (mov eax, [esp+4])',
        'stock_matches': {'IAW7SMHW': hex(hw_at), 'Boot7SM': hex(boot_at)},
        'fallback_offset_is_bytes': {'marker_plus_8': image[boot_at+8:boot_at+10].decode(),
                                     'marker_plus_7': image[boot_at+7:boot_at+9].decode()},
    },
    buffer={
        'size': '0x0b0000', 'allocator': '0x426e10 (GetMem)',
        'allocated_at': '0x401132', 'stored_at': 'object+0x4f',
        'object': '0x42f82c (global)', 'allocation_failure_message': wstr(0x42bacc),
        'file_size_validated_against_it': False,
        'short_read': 'silent: 0x4056a6 je 0x405a8e closes and returns 0',
    },
    dead_dialog={
        'text': wstr(0x42b5dc), 'box': wstr(0x42b588), 'site': '0x405a90',
        'only_reference': '0x405669 je 0x405a90',
        'why_unreachable': 'object+0x73 was set to 1 at 0x405659 with no store before the test',
    },
    request_download={
        'builder': '0x404551', 'arguments': ['object', '0x6000', '1', '0xAA000'],
        'start': hex(fw.IAW7SM_PROGRAM_START),
        'length': hex(fw.IAW7SM_PROGRAM_LENGTH),
        'start_plus_length': hex(fw.IAW7SM_PROGRAM_START + fw.IAW7SM_PROGRAM_LENGTH),
        'equals_image_size': True,
    },
    not_claimed=['what the 0x34 argument 1 (the constant 1) means to the ECU',
                 'that a short file is accepted by the ECU rather than by this tool',
                 'that the dead dialog was ever reachable in an older build',
                 'that other 7SM families share 0x6000..0xAFFFF'],
), indent=2))
