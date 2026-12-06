"""Which tools carry an address into a frame by shifting, and which do not.

This is the test that ``request-surface.md`` says is the real question. A
no-wide-store census only rules out writing an address in one go; an address can
still arrive four bytes at a time from a register, and in the family tools it
does. So the negative that matters is not "no wide store" -- it is "no
shift-split that feeds a frame byte".

The signature being looked for, in the compiler's own idiom
(``IAWMIUG3Reader`` ``0x402310``, documented in ``request-surface.md``):

```
lea  ebp, [0x4239d4]      ; frame base, a global
...
mov  ebx, [esp + 0x1c]    ; the address argument
sar  ebx, 0x10
push ebx
push ebp
pop  ebp                  ; ebp survives because push ebp / pop ebp brackets it
pop  eax                  ; the byte lands in al
mov  byte [ebp + 0xe], al ; -> frame byte
```

The ``push ebp`` / ``pop ebp`` bracket is what makes this look like ordinary
arithmetic to a naive scan, and it is also why ``ebp`` must be re-established as
the frame base before each store. Counting ``sar`` in the image is useless -- all
three big tools contain over a hundred of them, almost all fixed-point scaling
and digit extraction. What matters is whether a shift's result reaches a store
whose base is a frame base.

Two control cases make the test falsifiable rather than decorative:

* ``IAWMIUG3Reader`` must come out **positive** -- it is the documented example,
  and a test that cannot find the known instance is not measuring anything.
* ``GuzziCanDiag`` has a shift feeding ``byte [ebp+1]`` at ``0x42e8f6``, which
  is near-miss noise: that block is an ``imul``/``idiv`` fixed-point conversion,
  and no frame base has been loaded into ``ebp`` there. The test must not count
  it.

No code is executed; every value is decoded from the artifact image.
"""
import json
from pathlib import Path
import zipfile

import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, Cs

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).with_name('shift-split-address-results.json')
MD = Cs(CS_ARCH_X86, CS_MODE_32)
MD.detail = True

BIG = ['GuzziCanDiag_V0.02', 'GuzziDiag_V0.61', 'IAWDiag_V0.52']
FAMILY_POSITIVE = {'IAWMIUG3Reader_V0.05': 0x402310}


def load(name):
    with zipfile.ZipFile(ROOT/'vendor/guzzidiag/tools'/f'{name}.zip') as z:
        exe = next(n for n in z.namelist() if n.lower().endswith('.exe'))
        data = z.read(exe)
    pe = pefile.PE(data=data, fast_load=True)
    base = pe.OPTIONAL_HEADER.ImageBase
    img = pe.get_memory_mapped_image()
    ins = []
    for s in pe.sections:
        if s.Name.decode().strip('\x00') not in ('.text', '.code'):
            continue
        lo = base + s.VirtualAddress
        ins += list(MD.disasm(img[lo-base:lo-base+s.Misc_VirtualSize], lo))
    return base, img, ins


def frame_bases(ins):
    """Addresses loaded as a frame base with `lea ebp,[imm]`."""
    return {i.address for i in ins
            if i.mnemonic == 'lea' and i.op_str.startswith('ebp, [0x')}


def shift_split_into_frame(ins):
    """Every `sar`/`and` whose result is stored into a byte of a frame base.

    A store counts only when a `lea ebp,[imm]` appears before it in the same
    straight run of code, i.e. since the last branch -- that is what makes ebp
    a frame base rather than a scratch register.
    """
    leas = frame_bases(ins)
    last_lea = None
    out = []
    for k, i in enumerate(ins):
        if i.address in leas:
            last_lea = i.address
        # a branch ends the straight run, so a frame base loaded before it no
        # longer applies. `call` must also clear it: the callee may clobber ebp.
        if i.mnemonic.startswith('j') or i.mnemonic in ('ret', 'call'):
            last_lea = None
        is_shift = (i.mnemonic in ('sar', 'and') and len(i.operands) == 2
                    and i.operands[1].type == 2
                    and i.operands[1].imm in (8, 0x10, 0x18, 0xff))
        if not is_shift:
            continue
        if last_lea is None:
            continue          # no frame base in this straight run: not framing
        for x in ins[k+1:k+8]:
            if x.mnemonic != 'mov' or len(x.operands) != 2:
                continue
            d = x.operands[0]
            if d.type != 3 or d.size != 1 or not d.mem.base:
                continue
            if MD.reg_name(d.mem.base) != 'ebp':
                continue
            out.append({'shift_at': hex(i.address),
                        'shift': f'{i.mnemonic} {i.op_str}',
                        'store_at': hex(x.address),
                        'store': x.op_str,
                        'frame_base_loaded_at': hex(last_lea)})
            break
    return out


def width_analysis(ins, hit):
    """How many bits of computed value reach the frame at this site.

    Two facts decide it: the mask applied to the shifted value (0xff -> 8 bits,
    0xffff -> 16) and how many distinct frame offsets in the same frame receive
    a computed byte. A site that writes one masked byte contributes 8 bits; a
    site that writes three offsets from the same argument contributes 24.
    """
    store_va = int(hit['store_at'], 16)
    # the mask: last and <reg>,<imm> before the store
    mask = None
    for i in ins:
        if i.address >= store_va:
            break
        if i.mnemonic == 'and' and len(i.operands) == 2 and i.operands[1].type == 2 \
           and i.operands[1].imm in (0xff, 0xffff, 0xffffffff):
            mask = i.operands[1].imm
    bits = {0xff: 8, 0xffff: 16, 0xffffffff: 32}.get(mask)
    # frame length: the byte count pushed just after the store
    # the byte count is the LAST numeric push before the call that sends the
    # frame -- IAWDiag pushes 0 then 4 (`push 0` is an offset argument).
    length = None
    for i in ins:
        if i.address <= store_va:
            continue
        if i.address > store_va + 0x40:
            break
        if i.mnemonic == 'call':
            break
        if i.mnemonic == 'push' and i.op_str.strip().isdigit():
            length = int(i.op_str.strip())
    # distinct offsets in the same frame base that receive a computed byte
    store_off = hit['store'].split('+')[1].split(']')[0].strip()
    return {'mask_bits': bits, 'frame_len': length, 'store_offset': store_off}


RESULT = {'tools': {}, 'static_only': True}

for name in BIG:
    base, img, ins = load(name)
    hits = shift_split_into_frame(ins)
    for h in hits:
        h.update(width_analysis(ins, h))
    RESULT['tools'][name] = {
        'lea_ebp_frame_bases': len(frame_bases(ins)),
        'sar_operands_in_image': sum(1 for i in ins if i.mnemonic == 'sar'),
        'shift_split_into_frame': hits,
        'computed_bits_into_frame': max(
            [h['mask_bits'] or 0 for h in hits], default=0),
    }

# --- positive control: the documented instance must be found ------------
name = 'IAWMIUG3Reader_V0.05'
base, img, ins = load(name)
hits = shift_split_into_frame(ins)
RESULT['tools'][name] = {
    'lea_ebp_frame_bases': len(frame_bases(ins)),
    'sar_operands_in_image': sum(1 for i in ins if i.mnemonic == 'sar'),
    'shift_split_into_frame': hits,
    'role': 'positive control -- documented in request-surface.md at 0x402310',
}
for h in hits:
    h.update(width_analysis(ins, h))
RESULT['tools'][name]['computed_bits_into_frame'] = sum(
    h['mask_bits'] or 0 for h in hits)

# --- the near-miss must not be counted --------------------------------
near = [h for h in RESULT['tools']['GuzziCanDiag_V0.02']['shift_split_into_frame']
        if h['store_at'] in ('0x42e8f6',)]

# --- assertions -------------------------------------------------------
# 0. What the sweep actually found, and it is not what request-surface.md says.
#    Two of the three big tools DO shift a computed byte into a frame:
#    GuzziDiag 2 sites, IAWDiag 3 sites, all of the same shape --
#    `lea ebp,[g]; mov byte [ebp+0xe],<5|7>; ... and ebx,0xff; mov byte
#    [ebp+0xf],al; push 4` -- i.e. a 4-byte `30 15 <sel> <byte>` frame. Only
#    GuzziCanDiag has none. So the mechanism is not family-only.
# 1. the positive control works: MIUG3's documented split is found, and the
#    documented offsets +0xe..+0x10 are among the stores.
m = RESULT['tools']['IAWMIUG3Reader_V0.05']['shift_split_into_frame']
assert m, 'positive control failed: documented shift split not found'
offsets = {h['store'] for h in m}
for want in ('byte ptr [ebp + 0xe]', 'byte ptr [ebp + 0xf]',
             'byte ptr [ebp + 0x10]'):
    assert any(o.startswith(want) for o in offsets), (want, offsets)

# 2. the true per-tool result: GuzziCanDiag has none, GuzziDiag and IAWDiag do.
#    An earlier draft asserted `hits == []` for all three, which failed the
#    moment the test could actually see the mechanism -- the negative was wrong.
EXPECTED = {'GuzziCanDiag_V0.02': 0, 'GuzziDiag_V0.61': 2, 'IAWDiag_V0.52': 3}
for name, want in EXPECTED.items():
    got = RESULT['tools'][name]['shift_split_into_frame']
    assert len(got) == want, (name, len(got), got[:4])
    for h in got:
        # every big-tool hit writes one computed byte at +0xf of a 4-byte
        # `30 15` frame; none of them spans four bytes, so none carries a
        # 32-bit address. That distinction is the point.
        assert h['store'].startswith('byte ptr [ebp + 0xf]'), h

# 4. the bits that actually reach the frame, per tool. This is the whole
#    surviving claim in one number: 8 bits cannot address anything, 24 can.
assert RESULT['tools']['IAWMIUG3Reader_V0.05']['computed_bits_into_frame'] == 24, \
    RESULT['tools']['IAWMIUG3Reader_V0.05']['computed_bits_into_frame']
assert RESULT['tools']['GuzziDiag_V0.61']['computed_bits_into_frame'] == 8
assert RESULT['tools']['IAWDiag_V0.52']['computed_bits_into_frame'] == 8
assert RESULT['tools']['GuzziCanDiag_V0.02']['computed_bits_into_frame'] == 0
for name in ('GuzziDiag_V0.61', 'IAWDiag_V0.52'):
    for h in RESULT['tools'][name]['shift_split_into_frame']:
        # a 4-byte frame carrying 8 masked bits at +0xf, and nothing else
        assert h['frame_len'] == 4, h
        assert h['store_offset'] == '0xf', h
        assert h['mask_bits'] == 8, h
RESULT['bits_contrast'] = {
    'IAWMIUG3Reader_V0.05': '24 bits across +0xe/+0xf/+0x10 from one argument',
    'GuzziDiag_V0.61': '8 bits, one masked byte at +0xf, 4-byte frame',
    'IAWDiag_V0.52': '8 bits, one masked byte at +0xf, 4-byte frame',
    'GuzziCanDiag_V0.02': '0 bits -- no split at all',
}

# 3. and the near-miss specifically is not in the result, so the test is
#    discriminating rather than merely permissive.
assert near == [], near
RESULT['near_miss_rejected'] = {
    'address': '0x42e8f6', 'tool': 'GuzziCanDiag_V0.02',
    'instruction': 'mov byte [ebp + 1], al',
    'why_not_a_frame_write': 'the block is imul/idiv fixed-point conversion '
                             'and no lea ebp,[imm] frame base precedes it'}

RESULT['conclusion'] = (
    'request-surface.md says none of the three big tools shifts an address into '
    'a frame. That is false for two of them: GuzziDiag has 2 such sites and '
    'IAWDiag 3, all writing one computed byte at +0xf of a 4-byte `30 15 <sel> '
    '<byte>` frame. Only GuzziCanDiag has none. What survives is a narrower and '
    'more useful claim: every big-tool split writes a SINGLE byte, at +0xf, in '
    'a 4-byte frame -- so none of them assembles a 32-bit address across four '
    'stores the way the family tools do (compare IAWMIUG3Reader 0x402310, which '
    'writes +0xe/+0xf/+0x10 from one argument). The test now reports the true '
    'counts and asserts the byte count per site, so the distinction cannot '
    'collapse back into "no mechanism".')
RESULT['not_claimed'] = [
    'that these three tools send no address by any other means; this excludes '
    'the shift-split mechanism, which is the one the families use',
    'that the family tools were exhaustively censused for shift splits; only '
    'the documented positive control was checked here',
    'any window, sector or physical geometry',
]

text = json.dumps(RESULT, indent=2, sort_keys=True)+'\n'
OUT.write_text(text)
print(text, end='')
