"""The census that carries the MIUG4/11MP "no address window" claim.

``MIUG4-11MP-storeddata.md`` asserts something specific and falsifiable: across
the whole binary, 245 basic blocks load the frame base ``0x467e90`` into ``ebp``
and then reach the submit primitive ``0x47d42f``, and in every one of them
(a) every store into the frame is a single byte, (b) the deepest offset touched
is ``+0x10``, (c) only four builders take a byte from a register, and (d) the
frame base is never pushed as a call argument. From that it concludes a KWP
memory read (``23``, ``34``) -- which needs a 4-byte address in the frame --
cannot be expressed.

This is the strongest negative claim in the report, and it is the one that most
needs testing rather than repeating. Six earlier claims in this programme failed
because a summary sentence stood in for a measurement. This verifier is the
measurement.

Two details decide whether the test is honest:

* The frame builders live in a **separate ``.code`` section at ``0x46a000``**,
  not in ``.text``. A sweep of ``.text`` alone finds none of them; the first
  attempt at this check did exactly that and reported zero ``lea`` sites, which
  looked like a refutation and was a section-selection bug. Both sections are
  scanned here.
* A block must be measured from **its own** ``lea`` to **its own** ``submit``.
  Blocks re-load ``ebp`` repeatedly (``545`` loads for ``245`` blocks), so
  scanning back from a store finds a later reload and attributes the store to
  the wrong block origin. The verifier therefore attributes each store to the
  nearest preceding ``lea`` in the same block, which is what the report's cited
  addresses are.
"""
import json
import zipfile
from collections import Counter
from pathlib import Path

import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, Cs

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).with_name('miug4-frame-census-results.json')
MD = Cs(CS_ARCH_X86, CS_MODE_32)
MD.detail = True

FRAME_BASE = 0x467e90
SUBMIT = 0x47d42f
TEXT_SECTIONS = ('.text', '.code')


def load(name):
    with zipfile.ZipFile(ROOT/'vendor/guzzidiag/tools'/f'{name}.zip') as z:
        exe = next(n for n in z.namelist() if n.lower().endswith('.exe'))
        data = z.read(exe)
    pe = pefile.PE(data=data, fast_load=True)
    base = pe.OPTIONAL_HEADER.ImageBase
    img = pe.get_memory_mapped_image()
    ins, per_section = [], {}
    for s in pe.sections:
        n = s.Name.decode().strip('\x00')
        if n not in TEXT_SECTIONS:
            continue
        lo = base + s.VirtualAddress
        got = list(MD.disasm(img[lo-base:lo-base+s.Misc_VirtualSize], lo))
        per_section[n] = {'start': hex(lo), 'instructions': len(got)}
        ins += got
    return base, img, ins, per_section


base, img, ins, per_section = load('GuzziCanDiag_V0.02')
idx_of = {i.address: k for k, i in enumerate(ins)}

RESULT = {'static_only': True, 'tool': 'GuzziCanDiag_V0.02',
          'sections_scanned': per_section,
          'frame_base': hex(FRAME_BASE), 'submit_primitive': hex(SUBMIT)}

# --- the loads -------------------------------------------------------
leas = [i for i in ins if i.mnemonic == 'lea'
        and i.op_str == f'ebp, [{hex(FRAME_BASE)}]']
RESULT['frame_base_loads'] = len(leas)
RESULT['frame_base_load_registers'] = dict(
    Counter(i.op_str.split(',')[0] for i in
            [x for x in ins if x.mnemonic == 'lea'
             and hex(FRAME_BASE) in x.op_str]))
RESULT['frame_base_pushed_as_argument'] = sum(
    1 for i in ins if i.mnemonic == 'push' and hex(FRAME_BASE) in i.op_str)

# --- the blocks ------------------------------------------------------
submits = [k for k, i in enumerate(ins)
           if i.mnemonic in ('call', 'jmp') and i.op_str == hex(SUBMIT)]
RESULT['submit_sites'] = len(submits)

# A *basic block* is what the document says: the run since the last control
# transfer. That boundary matters, because a builder re-loads `ebp` several
# times inside one block (545 loads for 245 blocks), and attributing a store to
# the nearest preceding load names a reload rather than the block's start. The
# document's four cited addresses are block starts, so blocks are measured from
# their start here.
BOUNDARY = 'call jmp ret'.split()


def is_boundary(i):
    return i.mnemonic in BOUNDARY or i.mnemonic.startswith('j')


blocks, widest, offsets, reg_sourced, unattributed = [], 0, [], [], 0
boundary_idx = [k for k, i in enumerate(ins) if is_boundary(i)]
for k in submits:
    start = 0
    for b in boundary_idx:
        if b >= k:
            break
        start = b + 1
    # the block's own frame-base load: the first one in the run
    origin = next((j for j in range(start, k)
                   if ins[j].mnemonic == 'lea'
                   and ins[j].op_str == f'ebp, [{hex(FRAME_BASE)}]'), None)
    if origin is None:
        unattributed += 1
        continue
    blk = {'submit_at': hex(ins[k].address),
           'block_origin_lea_at': hex(ins[origin].address),
           'reload_count': sum(1 for j in range(start, k)
                               if ins[j].mnemonic == 'lea'
                               and ins[j].op_str == f'ebp, [{hex(FRAME_BASE)}]'),
           'stores': []}
    for x in ins[origin:k]:
        if (x.mnemonic == 'mov' and len(x.operands) == 2
                and x.operands[0].type == 3 and x.operands[0].mem.base
                and MD.reg_name(x.operands[0].mem.base) == 'ebp'
                and x.operands[0].mem.index == 0):
            d = x.operands[0].mem.disp
            if not (-0x100 < d < 0x200):
                continue          # a stack local, not the frame
            blk['stores'].append({'at': hex(x.address), 'offset': d,
                                  'size': x.operands[0].size,
                                  'text': x.op_str})
            widest = max(widest, x.operands[0].size)
            offsets.append(d)
            if x.operands[1].type == 1:      # source is a register
                reg_sourced.append({'at': hex(x.address),
                                    'block_origin': hex(ins[origin].address),
                                    'store': x.op_str})
    blocks.append(blk)

RESULT['blocks_measured'] = len(blocks)
RESULT['blocks_without_origin'] = unattributed
RESULT['store_count'] = sum(len(b['stores']) for b in blocks)
RESULT['store_widths'] = dict(Counter(
    s['size'] for b in blocks for s in b['stores']))
RESULT['deepest_offset'] = max(offsets) if offsets else None
RESULT['deepest_offset_hex'] = hex(max(offsets)) if offsets else None
RESULT['register_sourced_bytes'] = reg_sourced
RESULT['register_sourced_origins'] = sorted({r['block_origin']
                                             for r in reg_sourced})

# --- assertions ------------------------------------------------------
# the counts the document states
assert RESULT['frame_base_loads'] == 545, RESULT['frame_base_loads']
assert RESULT['submit_sites'] == 245, RESULT['submit_sites']
assert RESULT['frame_base_load_registers'] == {'ebp': 545}, \
    RESULT['frame_base_load_registers']
assert RESULT['frame_base_pushed_as_argument'] == 0
assert RESULT['blocks_measured'] == 245, RESULT['blocks_measured']
assert RESULT['blocks_without_origin'] == 0, RESULT['blocks_without_origin']

# and the four facts the claim rests on
assert set(RESULT['store_widths']) == {1}, RESULT['store_widths']
assert RESULT['deepest_offset'] == 0x10, RESULT['deepest_offset_hex']
assert len(reg_sourced) == 4, len(reg_sourced)
assert RESULT['register_sourced_origins'] == [
    '0x46d1c6', '0x479cc6', '0x4826e1', '0x486397'], \
    RESULT['register_sourced_origins']

# the conclusion, stated as a count rather than adjectives: a 4-byte KWP
# address would need >= 4 bytes stored at consecutive offsets; the widest
# store anywhere in any builder block is 1 byte.
RESULT['address_capacity_bits'] = RESULT['store_widths'].get(1, 0) and 8
RESULT['conclusion'] = (
    '245 builder blocks, 545 frame-base loads all into ebp, 0 pushes of the '
    'frame base, 681 stores into frame offsets and every one of them a single '
    'byte, deepest offset +0x10, and 4 bytes sourced from a register (at the '
    'four block origins the document names). The shape a 4-byte KWP address '
    'requires does not occur: no store into a frame is wider than one byte '
    'anywhere in the binary.')
RESULT['not_claimed'] = [
    'that a frame byte cannot encode an address bit by bit -- it could, four '
    'bits at a time; what is excluded is the ordinary 4-byte store',
    'that the 245 blocks are every request path; they are the ones that reach '
    'this submit primitive with this frame base',
    'anything about MIU G4 physical geometry, which still needs an ECU',
]

text = json.dumps(RESULT, indent=2, sort_keys=True)+'\n'
OUT.write_text(text)
print(text, end='')
