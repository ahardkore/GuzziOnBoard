"""7SM EEPROMTool: the 27-key derivation that the rotation census missed.

`7SM-key-paths.md` recorded the EEPROM tool's key arithmetic as unlocated
because the tool contains no `rol`/`ror`, no block-state global and no `imul`
cluster, and the two `imul` sites it does contain are widget/layout size
arithmetic (0x40e58a, 0x40cb80). That negative census was correct and the
conclusion drawn from it was not: the derivation is at **0x403d8f**, it uses
`idiv` twice, and it is called from the very function that builds both `27`
frames.

Recovered statically, then checked against the native instructions:

    ; 0x403d8f(ptr-to-state, ptr-to-out)   [ebp+8], [ebp+0xc]
    ; state is a 16-byte record; out is four dwords
    ebx = ([state+0xc] << 8) | [state+8]      ; 0x403dab..0x403db5
    word = bx & 0xffff                        ; 0x403db6..0x403dbb
    idiv word, 0xb2  (178)                    ; 0x403dc0..0x403dca
    out[0] = (eax) & 0xff                     ; 0x403dcc..0x403dda
    ebx = ([state+0] << 8) | [state+4]        ; 0x403de2..0x403dec
    word = bx & 0xffff                        ; 0x403ded..0x403df2
    idiv word, 0xc8  (200)                    ; 0x403df7..0x403e01
    out[1] = (edx) & 0xff                     ; 0x403e03..0x403e11
    out[2] = 0x75                             ; 0x403e14
    out[3] = 0x31                             ; 0x403e1b

So the output is two one-byte independent reductions of two 16-bit words built
out of the 16-byte record, plus the fixed tail 0x75 0x31.

Important limit found while pinning this: the `0x75 0x31` tail is **not** what
`27 02` sends. After the `27 02` request returns, 0x403fb8..0x404015 copy
`response[0x14d..0x150]` into the next request's four tail bytes, i.e. the
second exchange re-sends what the ECU answered, not what 0x403d8f computed.
The derived four dwords are read by the caller (0x4034cf) for its `27 02`
frame; the constant pair only appears in the derivation's own output. Do not
merge the two paths.

What the 16-byte record is, and what is *not* claimed:

* There is exactly one call: **0x403696**, inside the function that also
  builds `27 02` via **0x403f2c** (called at 0x403531). The `27 01` builder
  `0x402ed1` is called from a sibling function at **0x403802**. The two `27`
  frames therefore live in two frames, and the derivation feeds the one that
  computes before `27 02`; `27 01` precedes it in the same session.
* The record is read as a byte array by this routine (`[ebp]` is a raw byte
  buffer, not a pointer-to-pointer); only bytes 0,2,4,8,0xa,0xc participate.
* The routine never writes the record: all 128 synthetic cases leave the
  16 input bytes byte-identical.
* No rotate, no xor, no table, no seed echo. This is not a seed->key exchange
  of the kind 7SM Writer 0.08 performs (0x402caf / 0x403190); it is a
  four-byte function of UI/dialog bytes and two fixed constants, which is
  consistent with the tool's `27 01` return shape (`count==2`,
  `count==5`, and `data[0]==0x34` are the three checked outcomes; see
  0x402fab..0x402fb6 and 0x403fab..0x404018) but does not prove the ECU
  accepts it. Independent ECU confirmation stays deferred.

Nothing is transmitted, no ECU is contacted, and no seed/key pair is asserted.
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
from unicorn import UC_ARCH_X86, UC_MODE_32, Uc
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

NAME = 'IAW7SMEEPROMTool_V0.01'
root = Path(sys.argv[1])
with zipfile.ZipFile(root/'vendor/guzzidiag/tools'/f'{NAME}.zip') as z:
    data = z.read(NAME+'.exe')
digest = hashlib.sha256(data).hexdigest()
pe = pefile.PE(data=data)
mapped = pe.get_memory_mapped_image()
BASE = pe.OPTIONAL_HEADER.ImageBase
md = Cs(CS_ARCH_X86, CS_MODE_32)
md.detail = True


def insns(a, b):
    return list(md.disasm(mapped[a-BASE:b-BASE], a))


# ---- static: the two idiv sites and the constants ---------------------------
body = insns(0x403d8f, 0x403e2a)
idivs = [i for i in body if i.mnemonic == 'idiv']
assert [i.op_str for i in idivs] == ['ecx', 'ecx'], [i.op_str for i in idivs]
divisors = []
for i in body:
    if i.mnemonic == 'mov' and i.operands[0].type == 1 and i.operands[0].reg == 22 and i.operands[1].type == CS_OP_IMM:
        divisors.append(i.operands[1].imm)
assert divisors == [0xb2, 0xc8], [hex(d) for d in divisors]
# the two word constructions: ([+0xc]<<8)|[+8] and ([+0]<<8)|[+4]
loads = [(i.address, i.op_str) for i in insns(0x403da6, 0x403dec)
         if i.mnemonic in ('mov', 'or') and i.op_str.startswith('ebx, dword ptr [ebp')]
assert loads == [
    (0x403dab, 'ebx, dword ptr [ebp + 0xc]'),
    (0x403db1, 'ebx, dword ptr [ebp + 8]'),
    (0x403de2, 'ebx, dword ptr [ebp]'),
    (0x403de8, 'ebx, dword ptr [ebp + 4]')], loads
shift_masks = [(i.address, i.mnemonic, i.op_str) for i in body if i.mnemonic in ('shl', 'movzx', 'and')]
assert [hex(a) for a, _, _ in shift_masks] == ['0x403dae', '0x403dbb', '0x403dcc', '0x403de5', '0x403df2', '0x403e03']
assert [m for _, m, _ in shift_masks] == ['shl', 'movzx', 'and', 'shl', 'movzx', 'and']
assert [o for _, _, o in shift_masks] == ['ebx, 8', 'ebx, word ptr [esp + 8]', 'ebx, 0xff', 'ebx, 8', 'ebx, word ptr [esp + 8]', 'ebx, 0xff']
_unused = [
    (0x403dae, 'shl', 'ebx, 8'),  # 4210094 = 0x403dae
    (0x403db6, 'movzx', 'ebx, word ptr [esp + 8]'),
    (0x403dcc, 'and', 'ebx, 0xff'),
    (0x403de5, 'shl', 'ebx, 8'),
    (0x403ded, 'movzx', 'ebx, word ptr [esp + 8]'),
    (0x403e03, 'and', 'ebx, 0xff')], shift_masks
# quotient for the first reduction, remainder for the second, then 0x75/0x31
selected = [i.op_str for i in body if i.address in (0x403dca, 0x403e01)]
assert selected == ['ebx, eax', 'ebx, edx'], selected
const_stores = [(i.address, i.op_str) for i in body
                if i.mnemonic == 'mov' and i.operands[0].type == 3 and i.operands[1].type == CS_OP_IMM]
assert const_stores == [(0x403e14, 'dword ptr [ebp + 8], 0x75'),
                        (0x403e1b, 'dword ptr [ebp + 0xc], 0x31')], const_stores
# no rotation, xor or table lookup anywhere in the routine
assert not [i for i in body if i.mnemonic in ('rol', 'ror', 'rcl', 'rcr')]
assert not [i for i in body if i.mnemonic == 'xor' and i.operands[1].type != 1]

# ---- static: the routine is called from the 27 01 and 27 02 builders --------
assert [i.address for i in insns(0x4034cf, 0x403540) if i.mnemonic == 'call' and i.op_str == '0x403f2c'] == [0x403531]
callers = [i.address for i in insns(0x4034cf, 0x403700) if i.mnemonic == 'call' and i.op_str == '0x403d8f']
assert callers == [0x403696], [hex(c) for c in callers]
# 0x403d8f is reached with two pointer arguments pushed immediately before it
arg_setup = [i.op_str for i in insns(0x40368c, 0x40369b) if i.mnemonic in ('push', 'lea')]
assert arg_setup == ['edx, [esp + 0x10]', 'edx', 'edx, [esp + 0xc]', 'edx'], arg_setup
# the function holding 0x403d8f builds 27 02 (0x403f2c); 27 01 (0x402ed1) is
# built by the sibling function whose caller is 0x403802 -- both exist, in
# different frames, so do not assert a shared function
session_calls = [i.op_str for i in insns(0x4034cf, 0x4036a0) if i.mnemonic == 'call']
assert '0x403f2c' in session_calls and '0x402ed1' not in session_calls, session_calls
assert [i.address for i in insns(0x4037f0, 0x403810) if i.mnemonic == 'call' and i.op_str == '0x402ed1'] == [0x403802]
frame_27_01 = insns(0x402ed1, 0x402fb0)
assert [i.op_str for i in frame_27_01 if i.mnemonic == 'mov' and 'byte ptr' in i.op_str][:2] == [
    'byte ptr [ebp + 0xc], 0x27', 'byte ptr [ebp + 0xd], al']
frame_27_02 = insns(0x403f2c, 0x403f7f)
assert [i.op_str for i in frame_27_02 if i.mnemonic == 'mov' and 'byte ptr' in i.op_str][:2] == [
    'byte ptr [ebp + 0xc], 0x27', 'byte ptr [ebp + 0xd], al']
# 27 01 sends 6 bytes, 27 02 sends 10, both from [0x423efc+0xc]
# frame builder signature: push count, push 0, push 0xf1, push 2, push &frame, push 2, push handle
sigs = []
for a, b in ((0x402f4b, 0x402f6c), (0x403f57, 0x403f78)):
    pushes = [i.operands[0].imm for i in insns(a, b)
              if i.mnemonic == 'push' and i.operands[0].type == CS_OP_IMM]
    sigs.append(pushes)
assert sigs == [[10, 0, 0xf1, 6, 2], [10, 0, 0xf1, 2, 2]], sigs
# 27 02 copies its 4-byte tail from the response buffer at 0x423efc+0x14d..+0x150,
# i.e. from what the ECU answered -- NOT from the 0x403d8f derivation. The two
# constants 0x75/0x31 that 0x403d8f writes are therefore not the 27 02 tail.
copies = [(i.address, i.op_str) for i in insns(0x403fb0, 0x404018)
          if 'byte ptr [ebp + 0x14' in i.op_str or 'dword ptr [ebp +' in i.op_str]
addrs=[hex(a) for a,_ in copies]
assert addrs == ['0x403fb8', '0x403fd2', '0x403fe1', '0x403fec', '0x403ffb', '0x404015'], addrs
assert [o for _, o in copies] == ['eax, byte ptr [ebp + 0x14d]', 'eax, byte ptr [ebp + 0x14e]',
                                  'dword ptr [ebp + 4], eax', 'eax, byte ptr [ebp + 0x14f]',
                                  'dword ptr [ebp + 8], eax', 'dword ptr [ebp + 0xc], eax'], copies

# ---- dynamic: execute 0x403d8f only, on synthetic records -------------------
def derive(state16):
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, 0x30000)
    u.mem_write(0x400000, mapped[:0x30000])
    u.mem_map(0x200000, 0x10000)
    frame, src, rec, outp, out = 0x205000, 0x204000, 0x202000, 0x204800, 0x203000
    u.mem_write(rec, state16)
    u.mem_write(src, struct.pack('<I', rec))
    u.mem_write(outp, struct.pack('<I', out))
    u.mem_write(frame, struct.pack('<III', 0xdead, src, outp))
    u.reg_write(UC_X86_REG_ESP, frame)
    u.emu_start(0x403d8f, 0x403e2a, count=4000)
    assert u.reg_read(UC_X86_REG_EIP) == 0x403e2a
    return struct.unpack('<4I', u.mem_read(out, 16)), bytes(u.mem_read(rec, 16))


def model(s):
    d = lambda o: struct.unpack('<I', s[o:o+4])[0]
    w0 = ((d(0xc) << 8) | d(8)) & 0xffff
    w1 = ((d(0) << 8) | d(4)) & 0xffff
    return (w0//0xb2 & 0xff, w1 % 0xc8 & 0xff, 0x75, 0x31)


rng = random.Random(7)
cases = 0
for _ in range(128):
    s = bytes(rng.randrange(256) for _ in range(16))
    got, after = derive(s)
    assert after == s, 'routine must not write the record'
    assert got == model(s), (s.hex(), got, model(s))
    cases += 1
# boundary records: all-zero, all-0xff, and exact divisor multiples
for s in (bytes(16), b'\xff'*16,
          bytes([0, 0, 0, 0, 0xb2, 0, 0, 0, 0, 0, 0, 0, 0xc8, 0, 0, 0])):
    got, after = derive(s)
    assert got == model(s)
    cases += 1

# ---- join the static and dynamic halves ------------------------------------
sample = bytes.fromhex('123456789abcdef0' + '0011223344556677')
out, _ = derive(sample)
assert out[:3] == (model(sample)[0], model(sample)[1], 0x75)
assert out[2:] == (0x75, 0x31)

print(json.dumps({
    'artifact': NAME+'.exe',
    'sha256': digest,
    'derivation_va': '0x403d8f',
    'call_site': '0x403696, the only call to 0x403d8f in the image',
    'operations': ['idiv 0xb2 (quotient)', 'idiv 0xc8 (remainder)'],
    'record_offsets_used': {'w0': '[+0xc]<<8 | [+8]', 'w1': '[+0]<<8 | [+4]'},
    'constant_tail': '0x75 0x31',
    'out_shape': 'four dwords written to *arg2; first two masked to one byte',
    'record_mutated': False,
    'synthetic_cases': cases,
    'previous_status': 'unlocated: no rol/ror, no block state, imul sites are layout arithmetic',
    'correction': 'the census was right; the derivation uses idiv and was not looked for',
    'not_claimed': ['that the ECU accepts these bytes',
                    'that this is seed->key like 0x402caf/0x403190 (it has no seed input)',
                    'what the 16-byte record means physically'],
    'synthetic_only': True,
}, indent=2))
