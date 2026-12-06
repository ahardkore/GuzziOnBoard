"""15x checksum: where the sum starts, and what the two fields are.

The earlier verifier (verify_15x_checksum.py) emulates the arithmetic loop with
a synthetic start value. This one decodes the *selection* of that start from the
artifact and re-derives the caller contract statically, then checks the loop
arithmetic end to end against the same synthetic images.

Two rules are recovered from IAW15xWriter_V0.27.exe (SHA256 pinned):

1. Marker check (0x40377a..0x4037c3): the image's first two bytes at 0xfffe are
   read; unless they equal FA 00 a repair routine at 0x403f20 is called. The sum
   therefore runs over an image whose 0xfffe marker is verified, not assumed.
2. Lower bound (0x4037d4..0x403842): start at 0x1000 and step byte by byte while
   the byte equals 0xff; stop at the first non-0xff byte. That index is rounded
   down to a 0x80 boundary (``and ebx, 0xff80``) and stored in object field +0xc.
   The sum loop then masks the stored bound again with ``0xff00`` at 0x4038b2, so
   the word sum effectively starts on the enclosing 0x100 boundary. If the scan
   yields zero the writer substitutes 0x4000 (0x403848) and logs "15M"
   (0x42735a); otherwise it logs "15RC" (0x42775e). The upper bound is fixed:
   0x4038a1 initialises the cursor to 0xfffe and sums big-endian word pairs
   while ``(bound & 0xff00) <= cursor``, i.e. through word 0xbffe.
3. Repair (0x403903..0x40399b): only when the computed word sum differs from the
   image's stored big-endian word at 0xbffc, the writer prints "Checksum
   corrected" (0x427506) and replaces the big-endian word at 0xbffe with
   ``old + expected - computed`` (mod 2^16).

Everything is static plus synthetic emulation of already-transcribed arithmetic;
no image, capture or ECU is involved and nothing is transmitted.
"""
import hashlib
import json
from pathlib import Path
import random
import struct
import sys
import zipfile

import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, CS_OP_IMM, Cs
from unicorn import UC_ARCH_X86, UC_HOOK_CODE, UC_MODE_32, Uc
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

NAME = 'IAW15xWriter_V0.27'
SHA = '69efcb0fd137931e660fd378a3c568a2cf668b14a9af6521c274ed13f521c022'
root = Path(sys.argv[1])
with zipfile.ZipFile(root/'vendor/guzzidiag/tools'/f'{NAME}.zip') as z:
    data = z.read(NAME+'.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == SHA
pe = pefile.PE(data=data)
mapped = pe.get_memory_mapped_image()
BASE = pe.OPTIONAL_HEADER.ImageBase
md = Cs(CS_ARCH_X86, CS_MODE_32)
md.detail = True


def insns(a, b):
    return list(md.disasm(mapped[a-BASE:b-BASE], a))


def imm_stores(a, b):
    out = []
    for ins in insns(a, b):
        if ins.mnemonic == 'mov' and len(ins.operands) == 2 \
                and ins.operands[0].type == 3 and ins.operands[1].type == CS_OP_IMM:
            out.append((ins.address, ins.op_str, ins.operands[1].imm))
    return out


def wide(va, limit=40):
    out = []
    for i in range(limit):
        v = mapped[va-BASE+2*i] | (mapped[va-BASE+2*i+1] << 8)
        if not v:
            break
        out.append(chr(v))
    return ''.join(out)


# ---- static facts -----------------------------------------------------------
store_4000 = [row for row in imm_stores(0x403839, 0x403869) if row[2] == 0x4000]
assert [row[0] for row in store_4000] == [0x403848]
marker_cmp = [ins for ins in insns(0x40377a, 0x4037c3)
              if ins.mnemonic == 'cmp' and ins.operands[1].type == CS_OP_IMM]
assert [ins.operands[1].imm for ins in marker_cmp] == [0xFA, 0xFA]
mask = [ins for ins in insns(0x403804, 0x403814)
        if ins.mnemonic == 'and' and ins.operands[1].type == CS_OP_IMM]
assert mask and mask[0].operands[1].imm == 0xFF80
limit_store = [ins for ins in insns(0x4037d4, 0x4037de)
               if ins.mnemonic == 'mov' and ins.operands[0].type == 3
               and ins.operands[1].type == CS_OP_IMM]
assert limit_store and limit_store[0].operands[1].imm == 0x1000
upper = [ins for ins in insns(0x403899, 0x4038b0)
         if ins.mnemonic == 'mov' and ins.operands[0].type == 3
         and ins.operands[1].type == CS_OP_IMM]
assert upper and upper[0].operands[1].imm == 0xFFFE
models = {'0x42735a': wide(0x42735a), '0x42775e': wide(0x42775e),
          '0x427506': wide(0x427506), '0x4274f0': wide(0x4274f0)}
assert models['0x42735a'] == '15M' and models['0x42775e'] == '15RC'
assert models['0x427506'].startswith('Checksum corrected')
assert models['0x4274f0'].startswith('Checksum:')


def lower_bound(image):
    """Stored field (+0xc) and the effective sum start (field & 0xff00)."""
    i = 0x1000
    while i <= 0x3FFF and image[i] == 0xFF:
        i += 1
    stored = i & 0xFF80 if i <= 0x3FFF else 0
    if stored == 0:
        stored = 0x4000
    effective = stored & 0xFF00
    return stored, effective


def word_sum(image, bound, upper=0xFFFE):
    return sum((image[o] << 8) | image[o+1] for o in range(bound, upper+1, 2)) & 0xFFFF


# ---- synthetic emulation ----------------------------------------------------
u = Uc(UC_ARCH_X86, UC_MODE_32)
u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage + 4095) & ~4095)
u.mem_write(0x400000, mapped)
u.mem_map(0x1000000, 0x40000)


def hook(uc, address, size, user):
    """Skip only the UI logging call at 0x40391a, balancing its pushed argument."""
    if address == 0x40391A:
        uc.reg_write(UC_X86_REG_ESP, uc.reg_read(UC_X86_REG_ESP) + 4)
        uc.reg_write(UC_X86_REG_EIP, 0x40391F)


u.hook_add(UC_HOOK_CODE, hook)
rng = random.Random(0x15B)
cases = []
for prefix_len in (0, 1, 0x80, 0x100, 0x2000):
    for _ in range(3):
        image = bytearray(rng.randbytes(0x10000))
        image[0xFFFE:0x10000] = b'\xfa\x00'
        image[0x1000:0x1000+prefix_len] = b'\xff'*prefix_len
        if 0x1000+prefix_len < 0x4000:
            image[0x1000+prefix_len] = 0x12 if prefix_len != 0x2000 else 0xFF
        stored_bound, bound = lower_bound(image)
        total = word_sum(image, bound)
        target = int.from_bytes(image[0xBFFC:0xBFFE], 'big')
        old = int.from_bytes(image[0xBFFE:0xC000], 'big')
        expected = (old + target - total) & 0xFFFF
        sp, obj, buf = 0x103F000, 0x1000000, 0x1010000
        u.mem_write(buf, bytes(image))
        u.mem_write(obj, struct.pack('<4I', 0, buf, 0, bound))
        u.mem_write(sp, bytes(0x80))
        u.mem_write(sp + 0x34, struct.pack('<I', obj))
        u.mem_write(sp + 0x10, struct.pack('<I', target))
        u.reg_write(UC_X86_REG_ESP, sp)
        u.emu_start(0x40389A, 0x40399E, count=2000000)
        assert u.reg_read(UC_X86_REG_EIP) == 0x40399E
        actual = int.from_bytes(u.mem_read(buf + 0xBFFE, 2), 'big')
        assert actual == expected, (prefix_len, actual, expected)
        fixed = u.mem_read(buf, 0x10000)
        assert word_sum(fixed, bound) == target
        cases.append({'synthetic_ff_prefix': prefix_len,
                      'stored_bound': hex(stored_bound), 'sum_starts_at': hex(bound),
                      'target': hex(target), 'new_correction': hex(actual), 'matches': True})

print(json.dumps(dict(
    artifact=NAME+'.exe', sha256=digest, synthetic_only=True, executed=True,
    marker_fixup_call='0x403f20 (called when image[0xfffe] != 0xFA)',
    lower_bound_scan='0x4037d4..0x403842 start 0x1000, skip 0xff bytes, mask 0xff80',
    fallback_bound='0x4000 stored at 0x403848 when the scan yields 0',
    upper_bound='0xfffe (word loop at 0x4038a1..0x403901, step -2)',
    model_strings=models,
    bound_masks={'scan_result': 'and 0xff80 at 0x403808 (stored field +0xc)',
                 'sum_loop': 'and 0xff00 at 0x4038b2 (effective word-sum start)'},
    repair_string='0x427506 "Checksum corrected" printed only when computed != stored at 0xbffc',
    correction_field='0xbffe big-endian; new = old + stored_expected - computed',
    comparison_field='0xbffc big-endian; only compared, never rewritten',
    word_order='big-endian words via byte readers 0x4230c0 at off and off+1',
    cases=cases), indent=2))
