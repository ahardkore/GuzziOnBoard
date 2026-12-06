"""Extend the no-address-carrying-request census to the 17 family tools.

``verify_tool_request_surface`` covers the three big diagnostics and states in
its own scope note that family tools are excluded, because they express an
address differently. This closes that gap with a census over all of them, and
it establishes why the exclusion was right rather than merely convenient.

Two things made a naive port of the big-tool census wrong, and both cost a
revision here:

1. The family frame is a **global** (``lea ebp,[0x4239d4]`` and friends), but
   ``ebp`` is only a scratch register -- every byte store is preceded by
   ``push ebp`` / ``pop ebp``. So ``[ebp+0]`` is a *local variable*, not frame
   offset zero. A census that accepts ``disp >= 0`` reports a wide store in
   every tool; they are all one shared idiom recompiled 12 times.
2. Widening is not frame construction. ``0x402a01`` in IAWMIUG3Reader widens
   four bytes it *received* into the caller's 32-bit variables (``[ebp]``,
   ``+4``, ``+8``, ``+0xc`` below ``char* p = param``). That is a parse, not a
   request, and a wide-store census keyed on any displacement cannot tell them
   apart.

With the frame identified properly, the answer is clear, but it is narrower than
it first looks: every family request frame is built from **single-byte stores**,
and the only 32-bit quantity that reaches a frame arrives one byte at a time
through ``sar 0x10`` / ``sar 8`` / ``and 0xff``.

Read that carefully, because an earlier revision of this paragraph did not.
Single-byte stores **cannot write an address in one go**, but they plainly *can*
and *do* carry one across several stores -- the shift-split is precisely how the
address gets on the wire. quote: "byte stores cannot carry an address" and then
"the shift-split is how an address gets on the wire" in the same breath is a
contradiction, and the first half of it was quoted downstream as though the
census had established that these tools send no address at all. It had not.

So the census is a negative for **wide stores**, in the sense of a multi-byte
store into a frame, and nothing stronger. The shift-split is the positive proof
that an address is transmitted here.

No code is executed; every value is decoded from the artifact image.
"""
import hashlib
import json
from pathlib import Path
import zipfile

import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, Cs

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).with_name('family-request-surface-results.json')

# Frame globals, each confirmed as the ``lea ebp,[imm]`` with the most sites.
FRAMES = {
    'IAW7SMWriter_V0.08': 0x42f8d0, 'IAW7SMReader_V0.03': 0x421ce8,
    'IAW7SMEEPROMTool_V0.01': 0x423efc, 'IAW5xWriter_V0.24': 0x42d560,
    'IAW5xReader_V0.28': 0x424a14, 'IAW5AMEEPROMTool_V0.04': 0x423e88,
    'IAWMIUG3Writer_V0.06': 0x42d5d8, 'IAWMIUG3Reader_V0.05': 0x4239d4,
    'IAWMIUG3EEPROMTool_V0.02': 0x423e88, 'IAWMIUWriter_V0.01': 0x42d774,
    'IAWMIUReader_V0.01': 0x422d38, 'IAWMBC1Reader_V0.01': 0x423e70,
}
# The three 15x tools and AdapterTest/GearSpeed build no frame in this idiom.
NO_FRAME = ['IAW15xWriter_V0.27', 'IAW15xReader_V0.68', 'IAW15xEEPROMTool_V0.04',
            'AdapterTest_V1.01', 'GearSpeed_V1.55']

MD = Cs(CS_ARCH_X86, CS_MODE_32)
MD.detail = True


def load(name):
    with zipfile.ZipFile(ROOT/'vendor/guzzidiag/tools'/f'{name}.zip') as z:
        exe = next(n for n in z.namelist() if n.lower().endswith('.exe'))
        return z.read(exe)


def code(name):
    data = load(name)
    digest = hashlib.sha256(data).hexdigest()
    pe = pefile.PE(data=data, fast_load=True)
    base = pe.OPTIONAL_HEADER.ImageBase
    img = pe.get_memory_mapped_image()
    ins = []
    for s in pe.sections:
        if s.Name.decode().strip('\x00') not in ('.text', '.code'):
            continue
        lo = base + s.VirtualAddress
        ins += list(MD.disasm(img[lo-base:lo-base+s.Misc_VirtualSize], lo))
    return digest, ins


def blocks(ins):
    """Split at control flow so a 'block' is one straight run of stores."""
    out, cur = [], []
    for i in ins:
        cur.append(i)
        if i.mnemonic.startswith('j') or i.mnemonic in ('ret', 'call'):
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def census(name, frame):
    digest, ins = code(name)
    want = 'ebp, [0x%x]' % frame
    sites = 0
    byte_offsets = set()
    wide_frame, wide_loaded_base = [], []
    for b in blocks(ins):
        idx = [k for k, x in enumerate(b)
               if x.mnemonic == 'lea' and x.op_str == want]
        if not idx:
            continue
        sites += 1
        tail = b[idx[-1]:]
        # does this block reload ebp before storing? that is a caller object
        reloaded = False
        for x in tail:
            if x.mnemonic == 'mov' and x.op_str.startswith('ebp, dword ptr'):
                reloaded = True
            if x.mnemonic != 'mov' or len(x.operands) != 2:
                continue
            d = x.operands[0]
            if d.type != 3 or not d.mem.base or MD.reg_name(d.mem.base) != 'ebp':
                continue
            if d.mem.disp < 0xc:
                continue        # below the frame: locals / outgoing arguments
            if d.size == 1:
                byte_offsets.add(d.mem.disp)
            elif d.size > 1:
                (wide_loaded_base if reloaded else wide_frame).append(
                    (hex(x.address), f'[ebp+{d.mem.disp:#x}]'))
    return {'sha256': digest, 'frame': hex(frame), 'blocks': sites,
            'byte_store_offsets': sorted(byte_offsets),
            'wide_stores_into_frame': wide_frame,
            'wide_stores_into_loaded_base': wide_loaded_base}


def address_split(name):
    """In blocks that lay an address into a frame, what builds each byte?

    Only blocks that both reference the frame and shift a register before the
    store are considered; ``sar`` elsewhere in the file is unrelated integer
    arithmetic (float scaling, digit extraction) and is not evidence.
    """
    frame = FRAMES[name]
    want = 'ebp, [0x%x]' % frame
    splits = set()
    for b in blocks(code(name)[1]):
        idx = [k for k, x in enumerate(b) if x.mnemonic == 'lea' and x.op_str == want]
        if not idx:
            continue
        tail = b[idx[-1]:]
        if not any(x.mnemonic == 'sar' for x in tail):
            continue
        for x in tail:
            if x.mnemonic == 'sar' and 'ebx' in x.op_str:
                splits.add(x.op_str)
            if x.mnemonic == 'and' and x.op_str.startswith('ebx,'):
                splits.add(x.op_str)
    return sorted(splits)


RESULT = {'tools': {}, 'no_frame': {}}
for name, frame in FRAMES.items():
    RESULT['tools'][name] = census(name, frame)
    RESULT['tools'][name]['address_split'] = address_split(name)
for name in NO_FRAME:
    digest, ins = code(name)
    # These tools do reference one global via ``lea ebp,[imm]``, but they use it
    # as a scratch/state area, not as a request frame: it is written with
    # sub-register ``pop`` and 32-bit ``mov``, and no run of single-byte stores
    # lays out a request in it. Counted, not hand-waved.
    globals_ = {}
    for i in ins:
        if i.mnemonic == 'lea' and i.op_str.startswith('ebp, [0x'):
            tgt = int(i.op_str.split('[')[1].rstrip(']'), 16)
            globals_[tgt] = globals_.get(tgt, 0) + 1
    byte_layout = {}
    for b in blocks(ins):
        for addr, cnt in globals_.items():
            want = 'ebp, [0x%x]' % addr
            idx = [k for k, x in enumerate(b) if x.mnemonic == 'lea'
                   and x.op_str == want]
            if not idx:
                continue
            n = sum(1 for x in b[idx[-1]:] if x.mnemonic == 'mov'
                    and len(x.operands) == 2 and x.operands[0].type == 3
                    and x.operands[0].mem.base
                    and MD.reg_name(x.operands[0].mem.base) == 'ebp'
                    and x.operands[0].size == 1 and x.operands[0].mem.disp >= 0xc)
            if n >= 2:
                byte_layout[addr] = byte_layout.get(addr, 0) + 1
    RESULT['no_frame'][name] = {
        'sha256': digest,
        'lea_ebp_globals': sum(globals_.values()),
        'scratch_globals': sorted(hex(a) for a in globals_),
        'blocks_laying_out_a_frame': byte_layout}

# (1) every family frame is built by byte stores only.
for name, r in RESULT['tools'].items():
    assert r['wide_stores_into_frame'] == [], (name, r['wide_stores_into_frame'])
    assert r['byte_store_offsets'], (name, 'no byte stores')
    assert min(r['byte_store_offsets']) >= 0xc, name
    # frames of the write/read families reach +0x15; the readers stop at +0x12.
    # Anything beyond +0x15 would mean a longer address or a payload field.
    assert max(r['byte_store_offsets']) <= 0x15, (name, r['byte_store_offsets'])

# (2) the offsets are the same field set in every tool: selector, two bytes,
#     a four-byte address span, a count. 0x12 appears in two readers.
common = set.intersection(*(set(r['byte_store_offsets'])
                            for r in RESULT['tools'].values()))
assert common >= {0xc, 0xd, 0xe, 0xf, 0x10, 0x11}, common
RESULT['common_field_offsets'] = sorted(common)

# (3) the 32-bit quantity is split, not stored: every tool that lays an address
#     into a frame shifts it down before each byte store. The address is three
#     bytes here (sar 0x10 -> sar 8 -> and 0xff), not four.
for name, r in RESULT['tools'].items():
    assert 'ebx, 0x10' in r['address_split'], (name, r['address_split'])
    assert 'ebx, 8' in r['address_split'], (name, r['address_split'])
    assert 'ebx, 0xff' in r['address_split'], (name, r['address_split'])

# (4) the widening trap is real and was hit: it is recorded, not suppressed.
widened = {n: r['wide_stores_into_loaded_base'] for n, r in RESULT['tools'].items()
           if r['wide_stores_into_loaded_base']}
assert widened, 'the widening path should still be visible'
RESULT['widening_recorded'] = {n: len(v) for n, v in widened.items()}

# (5) the five tools with no request frame in this idiom: they touch a global
#     through ebp, but never lay a byte request out in it.
for name, r in RESULT['no_frame'].items():
    assert r['blocks_laying_out_a_frame'] == {}, (name, r['blocks_laying_out_a_frame'])
RESULT['no_frame_note'] = (
    'The 15x tools and AdapterTest/GearSpeed do reference a global via '
    'lea ebp,[imm], but as scratch state written with sub-register pop and '
    '32-bit mov. They build no byte request frame there, so the census '
    'reaches no conclusion about how they transmit requests.')

RESULT['scope'] = {
    'covers': sorted(FRAMES),
    'no_frame_in_this_idiom': NO_FRAME,
    'excluded_deliberately': 'the three big tools; verify_tool_request_surface '
                             'already censuses them and this file does not '
                             'restate its numbers',
}
RESULT['coverage'] = {
    'censused_with_a_frame': sorted(FRAMES),
    'no_frame_in_this_idiom': NO_FRAME,
    'pe_total': 20,
    'covered': len(FRAMES) + 3,      # + the three big tools, censused elsewhere
    'note': 'The three big tools are counted as covered because '
            'verify_tool_request_surface censuses them; their numbers are not '
            'restated here. The five no-frame tools are NOT covered: this '
            'census cannot say whether they carry an address, only that they '
            'do not do it by laying a request out in a global.'}
RESULT['conclusion'] = (
    'In the 12 family tools that build a request frame in a global, no frame '
    'receives a multi-byte store. Every frame byte is a single-byte store at '
    'offsets 0xc-0x15, so no single store can write a multi-byte address into '
    'a frame. That is a statement about STORE WIDTH, not about whether a frame '
    'carries an address -- an earlier revision of this string said "so no frame '
    'can carry an address" and then, in the same sentence, that the address '
    'arrives one byte per store. Those two clauses contradict each other, and '
    'the first is the one that got quoted downstream as if it were established. '
    'In fact the address travels as three bytes, one per store, via sar 0x10 / '
    'sar 8 / and 0xff, so these frames DO carry an address. What the census '
    'proves is that no wide store exists; the negative on address carriage '
    'comes from a different observation and is not what this file establishes. '
    'Together with the big-tool census that is 15 of 20 PEs with a positive '
    'no-wide-store result at the time of this file; '
    'verify_send_path_store_census later covers the other four serial tools. '
    'The remaining five (three 15x tools, AdapterTest, GearSpeed) build no '
    'frame this way and are NOT covered by this conclusion.')
RESULT['not_claimed'] = [
    'that 0xc-0x12 is a documented KWP2000 layout; it is where this '
    'compiler put the fields, not a protocol definition',
    'that the five no-frame tools issue no requests at all; they issue them '
    'through a different construction path not censused here',
    'any physical address, window or sector derived from these offsets',
]
# (6) the coverage arithmetic must add up, so it cannot drift silently.
assert RESULT['coverage']['covered'] == len(FRAMES) + 3
assert RESULT['coverage']['covered'] + len(NO_FRAME) == RESULT['coverage']['pe_total']

# (6b) ...and it must add up against the archive set on disk, not just against
# constants in this file. The population was stated as 20 for several turns
# without anyone recording how it was derived, so an executable could have been
# missing from it and the arithmetic would still have passed. Pin the derivation
# here: every archive is either in the population or is named as excluded, with
# the reason, and the reason is true of the bytes.
ARCHIVES = {p.stem: p for p in (ROOT/'vendor/guzzidiag/tools').glob('*.zip')}
_pop = set(FRAMES) | set(NO_FRAME) | {'GuzziCanDiag_V0.02', 'GuzziDiag_V0.61',
                                      'IAWDiag_V0.52'}
EXCLUDED = {
    'RPMSensorEmu_V0.17': 'bench phonic-wheel generator; opens no serial port',
    'CDM-v2.12.36.20-WHQL-Certified': 'FTDI driver DLLs, no executable',
    'ZT2CSVToLogWorksDIF_V0.71': 'log converter, no executable',
}
assert len(_pop) == RESULT['coverage']['pe_total'], len(_pop)
assert _pop | set(EXCLUDED) == set(ARCHIVES), (
    sorted(set(ARCHIVES) - _pop - set(EXCLUDED)),
    sorted((_pop | set(EXCLUDED)) - set(ARCHIVES)))
assert not (_pop & set(EXCLUDED))
# the exclusions must be true of the bytes, not just asserted in a dict
SERIAL = {'SetupComm', 'SetCommState', 'SetCommTimeouts', 'ClearCommError',
          'EscapeCommFunction', 'PurgeComm', 'SetCommMask', 'WaitCommEvent'}


def _imports(zpath):
    import zipfile
    with zipfile.ZipFile(zpath) as z:
        exe = [n for n in z.namelist() if n.lower().endswith(('.exe', '.dll'))]
        if not exe:
            return None
        data = z.read(exe[0])
    q = pefile.PE(data=data, fast_load=True)
    q.parse_data_directories(
        directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_IMPORT']])
    return {imp.name.decode() for e in q.DIRECTORY_ENTRY_IMPORT
            for imp in e.imports if imp.name}


for _name in ('RPMSensorEmu_V0.17', 'CDM-v2.12.36.20-WHQL-Certified',
              'ZT2CSVToLogWorksDIF_V0.71'):
    _im = _imports(ARCHIVES[_name])
    assert not (_im and (SERIAL & _im)), (_name, sorted(SERIAL & (_im or set())))
RESULT['population'] = {
    'archives': len(ARCHIVES),
    'pe_total': RESULT['coverage']['pe_total'],
    'derivation': '12 family tools + 5 no-frame tools + 3 big tools',
    'excluded': EXCLUDED,
    'note': 'Each excluded archive is verified above to import no serial API or '
            'to carry no executable, so the exclusions are facts about the '
            'bytes rather than a hand-kept list.'}
RESULT['static_only'] = True

text = json.dumps(RESULT, indent=2, sort_keys=True)+'\n'
OUT.write_text(text)
print(text, end='')
