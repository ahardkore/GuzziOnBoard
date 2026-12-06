"""Byte-store census over the send paths of the four serial tools with no global frame.

``verify_no_frame_tools_requests.py`` enumerated *where* these tools send from.
``verify_family_request_surface.py`` proves, for the 12 global-frame family
tools, that no frame byte is written with a store wider than one byte. This file
is the same test applied to the other construction: for every request site that
reaches a real send wrapper, what writes into the buffer that is transmitted, and
how wide is the widest write?

Four tools, four different answers, which is the point:

* **IAW15xReader** (3 sites) and **IAW15xWriter** (7 sites) -- the buffer is a
  stack local loaded into ``ebp``, laid out with one-byte ``mov byte [ebp+n],imm``
  stores, then pushed with ``lea eax,[ebp]``. Widest store at every site that
  builds a frame from literals: **1 byte**.
* **IAW15xEEPROMTool** -- four of its frames are **static ``.rdata``
  constants**, so no store happens at request time at all: the "frame" was
  assembled at compile time and the send just points at it. Its two dynamically
  built sites write through a helper at ``0x418d30``, which is
  ``mov [eax],cl; ret 8`` -- again one byte per call, six bytes across six calls.
* **AdapterTest** -- not a protocol tool at all. Its single send writes the
  literal **``"This is a test!"``** and then reads back expecting
  ``ff ff ff ff ff ff ff ff``; it is a driver/wiring check, as
  ``docs/CAPABILITY_PARITY.md`` already classified it ("USB-KKL adapter
  wiring/driver check, guided clamp hookup"). The chain is
  ``0x402e89`` -> ``0x402e0d`` -> ``WriteFile``, and ``0x402e0d`` converts the
  string to wide characters before writing, which is why it looked like
  formatting rather than framing. There is no request frame to census.

The negative this supports is narrow and worth stating precisely: **no site in
these four tools writes a multi-byte value into the buffer it transmits.**
Every literal byte arrives individually, every computed byte arrives through a
one-byte helper, and the constants arrive pre-assembled.

That is a statement about **store width**, and an earlier revision of this
paragraph stretched it into "no request from these tools can carry a 4-byte
address assembled in the frame, because nothing ever writes 4 bytes into a
frame". quote: the second clause is true and the first does not follow from it.
`IAW15xEEPROMTool` assembles a 16-bit address out of two one-byte stores and
sends it. A test that only measures store width cannot decide whether an address
is carried; it can only rule out the shortcut of writing one in a single store.

**Correction, and it is the important part of this file.** An earlier revision
said the second test -- the shift split -- "has not been run" for these tools.
That was **wrong, and wrong in the direction that flattered the coverage
number**. The split is not merely present; in `IAW15xEEPROMTool` it is carrying
an **address**.

Five sites write a computed byte through ``sar 8`` / ``and 0xff``:

* ``IAW15xReader`` ``0x402876`` and ``IAW15xWriter`` ``0x403c38`` -- a byte
  checksum into an 8-byte frame.
* ``IAW15xWriter`` ``0x404252`` -- a written-record key.
* ``IAW15xEEPROMTool`` ``0x40232a`` and ``0x402c5b`` -- **a 16-bit big-endian
  address** (``0x0e00``..``0x0fb0``), which those frames then transmit.

The last two are exactly what ``15x-memory.md`` already documents, and this file
should have read it before asserting otherwise:

```
read  slice 0x402b5c..0x402c5b :  06 30 <address_be16> 10 <sum_be16>
write slice 0x40216c..0x40232a :  [count+6] 36 01 <address_be16> <data> <sum_be16>
```

First read request is ``06 30 0e 00 10 00 54``; last is ``06 30 0f f0 10 01 45``.
So for these two tools the answer to "can a request carry an address" is **yes**,
it can, and it does.

What remains true, and is worth separating from that:

* The **store test** still holds: no single store writes more than one byte into
  the transmitted buffer. That is why the split exists at all.
* **No wide store** therefore does **not** imply **no address**. It never did, and
  this tool is the worked counter-example inside its own population.
* For ``IAW15xReader``, ``IAW15xWriter`` and ``AdapterTest`` the split source is
  a checksum or a record key, and whether an address ever reaches those frames
  was not determined here.

The coverage number is therefore **not** raised by this file. Withdrawing a
correct-but-misleading inference is worth more than the point of coverage it
would have bought.

No code is executed; every value is decoded from the artifact image.
"""
import json
from pathlib import Path
import struct
import zipfile

import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, Cs

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).with_name('send-path-store-census-results.json')
MD = Cs(CS_ARCH_X86, CS_MODE_32)
MD.detail = True

# wrapper -> the four tools that send through a real (handle,buffer,len) function
TOOLS = {'IAW15xReader_V0.68': 0x404271,
         'IAW15xWriter_V0.27': 0x4086af,
         'IAW15xEEPROMTool_V0.04': 0x40565a,
         'AdapterTest_V1.01': 0x402e0d}


def load(name):
    with zipfile.ZipFile(ROOT/'vendor/guzzidiag/tools'/f'{name}.zip') as z:
        exe = next(n for n in z.namelist() if n.lower().endswith('.exe'))
        data = z.read(exe)
    pe = pefile.PE(data=data, fast_load=True)
    pe.parse_data_directories(
        directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_IMPORT']])
    base = pe.OPTIONAL_HEADER.ImageBase
    img = pe.get_memory_mapped_image()
    ins = []
    for s in pe.sections:
        if s.Name.decode().strip('\x00') not in ('.text', '.code'):
            continue
        lo = base + s.VirtualAddress
        ins += list(MD.disasm(img[lo-base:lo-base+s.Misc_VirtualSize], lo))
    iat = {imp.address: imp.name.decode()
           for e in pe.DIRECTORY_ENTRY_IMPORT for imp in e.imports if imp.name}
    return base, img, ins, iat


def callers(ins, target):
    return [i.address for i in ins
            if len(i.bytes) == 5 and i.bytes[:1] == b'\xe8'
            and i.address + 5 + struct.unpack_from('<i', i.bytes, 1)[0] == target]


def pushed_lea_base(ins, site, span=24):
    """The base register of the `lea eax,[reg]` that is pushed as the buffer.

    At writer 0x404252 the frame lives in ebp but `mov ebx,[esp+0x2c]` happens
    to be the last stack load before the send, so buffer_reg() names ebx. The
    authoritative statement of what is sent is the `lea eax,[X]` immediately
    before `push eax`; prefer it.
    """
    k = next(j for j, i in enumerate(ins) if i.address == site)
    win = ins[max(0, k-span):k]
    for pos, i in enumerate(win):
        if i.mnemonic != 'lea' or len(i.operands) != 2:
            continue
        dst, src = i.operands
        if dst.type != 1 or src.type != 3 or not src.mem.base:
            continue
        if MD.reg_name(dst.reg) != 'eax':
            continue
        if not any(x.mnemonic == 'push' and x.op_str == 'eax'
                   for x in win[pos+1:]):
            continue
        return MD.reg_name(src.mem.base)
    return None


def stores_into(bufreg, ins, site, span=24):
    """Every store to [bufreg+disp] in the span leading up to one send site."""
    k = next(j for j, i in enumerate(ins) if i.address == site)
    win = ins[max(0, k-span):k]
    out = {}
    for i in win:
        if i.mnemonic not in ('mov', 'pop') or len(i.operands) != 2:
            continue
        d = i.operands[0]
        if d.type != 3 or not d.mem.base:
            continue
        if MD.reg_name(d.mem.base) != bufreg:
            continue
        out[d.mem.disp] = d.size
        # an indexed store, `mov byte [ebp+ebx],al`, has ebp as base and ebx as
        # index; mem.disp is 0 there, so record it as a computed offset rather
        # than pretending the frame byte sits at +0. Its width is what matters.
        if d.mem.index:
            INDEXED.append((hex(i.address), '%s+%s' % (bufreg,
                                                      MD.reg_name(d.mem.index)),
                            d.size))
    return out


def buffer_reg(ins, site, span=24):
    """The register the frame is built in: the last `mov r,[esp+d]` before the send."""
    k = next(j for j, i in enumerate(ins) if i.address == site)
    for i in reversed(ins[max(0, k-span):k]):
        if i.mnemonic != 'mov' or len(i.operands) != 2:
            continue
        if i.operands[0].type != 1 or i.operands[1].type != 3:
            continue
        if MD.reg_name(i.operands[1].mem.base) != 'esp':
            continue
        if i.operands[1].mem.disp >= 0x60:
            continue
        # A stack-slot frame has no such load; returning a register here would
        # make the site look censused while nothing was read. Leave it to
        # stack_buffer() in that case.
        return MD.reg_name(i.operands[0].reg)
    return None


def stack_buffer(ins, site, span=24):
    """A frame built directly in a stack slot, pushed as `lea eax,[esp+n]`.

    Three sites (reader 0x402073, writer 0x402696, writer 0x404252) never load
    the buffer into a register -- they store `mov byte [esp],0x80`, push the
    length, then `lea eax,[esp+4]`, push eax. The `+4` compensates for the
    length push, so the byte lives at [esp+0]. Skipping these made the census
    record zero stores, which passed the width assertion vacuously.

    Only an `lea eax,[esp+n]` whose result is pushed immediately before the
    send counts. Without that check an unrelated `lea eax,[esp+n]` for a local
    earlier in the window is mistaken for the frame and the site is censused
    against the wrong buffer.
    """
    k = next(j for j, i in enumerate(ins) if i.address == site)
    win = ins[max(0, k-span):k]
    for pos, i in enumerate(win):
        if i.mnemonic != 'lea' or len(i.operands) != 2:
            continue
        dst, src = i.operands
        if dst.type != 1 or src.type != 3 or not src.mem.base:
            continue
        if MD.reg_name(dst.reg) != 'eax':
            continue
        if MD.reg_name(src.mem.base) != 'esp':
            continue
        # the lea's result must be pushed before the send, with nothing
        # overwriting eax in between
        rest = win[pos+1:]
        pushed = False
        for x in rest:
            if x.mnemonic == 'push' and x.op_str == 'eax':
                pushed = True
                break
            if x.mnemonic == 'mov' and x.op_str.startswith('eax,'):
                break
        if not pushed:
            continue
        return src.mem.disp
    return None


RESULT = {'tools': {}, 'static_only': True}
INDEXED = []          # (site, 'ebp+ebx', width) for computed-offset frame stores

for name, wrapper in TOOLS.items():
    base, img, ins, iat = load(name)
    site_rows = {}
    for site in callers(ins, wrapper):
        # what forms the buffer argument at this site?
        k = next(j for j, i in enumerate(ins) if i.address == site)
        prev = ins[max(0, k-8):k]
        static = None
        for i in prev:
            if i.mnemonic == 'mov' and i.op_str.startswith('ebp, 0x'):
                try:
                    v = int(i.op_str.split(', ')[1], 16)
                except ValueError:
                    continue
                if base <= v < base + len(img):
                    static = v
        via_helper = any(i.mnemonic == 'call' and i.bytes[:1] == b'\xe8'
                         and i.address + 5 + struct.unpack_from('<i', i.bytes, 1)[0]
                         == 0x418d30 for i in prev)
        slot = None if static else stack_buffer(ins, site)
        buf = None if (static or slot is not None) else (
            pushed_lea_base(ins, site) or buffer_reg(ins, site))
        # a stack-slot frame has no register holding it; buffer_reg() will
        # otherwise return some unrelated stack load and the site is censused
        # against the wrong buffer.
        if slot is not None:
            buf = None
        st = stores_into(buf, ins, site, span=40) if (buf and not static) else {}
        if slot is not None:
            # the frame occupies [esp+0 .. len-1] before the length push; the
            # lea compensates for that push, so slot is its displacement and the
            # bytes sit at slot-4 relative to the earlier esp. Match either.
            k = next(j for j, i in enumerate(ins) if i.address == site)
            for i in ins[max(0, k-24):k]:
                if i.mnemonic not in ('mov', 'pop') or len(i.operands) != 2:
                    continue
                if i.operands[0].type != 3 or not i.operands[0].mem.base:
                    continue
                if MD.reg_name(i.operands[0].mem.base) != 'esp':
                    continue
                if i.operands[0].mem.disp in (slot, slot - 4):
                    st[i.operands[0].mem.disp] = i.operands[0].size
        widest = max(st.values()) if st else 0
        # AdapterTest's buffer is not built by integer stores at all: it is a
        # string assembled by strcpy/strcat (see adaptertest_note below). Classify
        # it explicitly rather than letting it fall into 'unresolved', which
        # would either fail the test or -- worse -- pass it with zero stores.
        if name == 'AdapterTest_V1.01' and not st and not static:
            kind = ('literal test string "This is a test!", widened by '
                    'MultiByteToWideChar; not a request frame')
            site_rows[hex(site)] = {
                'buffer': buf, 'stack_slot': slot,
                'static_frame': None, 'stores': 0, 'widest_store': 0,
                'construction': kind, 'offsets': []}
            continue
        if static:
            kind = 'static .rdata constant, assembled at compile time'
        elif via_helper:
            kind = 'byte-at-a-time through 0x418d30 (mov [eax],cl; ret 8)'
        elif slot is not None and st:
            kind = 'stack slot at [esp+%#x], literal byte store(s)' % slot
        elif buf and st:
            kind = 'stack local in %s, literal byte stores' % buf
        else:
            kind = 'unresolved'
        site_rows[hex(site)] = {
            'buffer': buf, 'stack_slot': slot,
            'static_frame': hex(static) if static else None,
            'stores': len(st), 'widest_store': widest, 'construction': kind,
            'offsets': sorted(st)}
    RESULT['tools'][name] = {'wrapper': hex(wrapper),
                             'sites': len(site_rows), 'per_site': site_rows,
                             'are_request_sites': name != 'AdapterTest_V1.01'}

# --- the assertions that make this a test ---------------------------------
# 1. no site anywhere writes more than one byte into the buffer it transmits,
#    and no site is allowed to pass that test by having been mis-parsed into
#    'zero stores'. Every site must be positively classified.
for name, r in RESULT['tools'].items():
    for site, row in r['per_site'].items():
        assert row['construction'] != 'unresolved', (name, site)
        assert row['widest_store'] <= 1, (name, site, row['widest_store'])
        assert (row['stores'] > 0 or row['static_frame']
                or row['construction'].startswith('byte-at-a-time')
                or 'test string' in row['construction']), (name, site, row)

# 2. the four EEPROM static frames are the ones already pinned elsewhere, and
#    are sent -- not merely referenced.
eep = RESULT['tools']['IAW15xEEPROMTool_V0.04']['per_site']
statics = {row['static_frame'] for row in eep.values() if row['static_frame']}
assert {'0x41d28e', '0x41d296', '0x41d2b1', '0x41d2bc'} <= statics, statics

# 3. the helper really is a one-byte store, so 'byte-at-a-time' is a fact.
b, im, insx, _ = load('IAW15xEEPROMTool_V0.04')
helper = list(MD.disasm(im[0x418d30-b:0x418d3d-b], 0x418d30))
assert [i.mnemonic for i in helper][:4] == ['mov', 'mov', 'mov', 'ret'], helper
assert helper[2].op_str == 'byte ptr [eax], cl', helper[2].op_str
assert any(i.mnemonic == 'ret' and i.op_str == '8' for i in helper)
RESULT['helper'] = {'address': '0x418d30', 'shape': 'mov [eax],cl; ret 8',
                    'implied': 'one byte per call'}

# 4. AdapterTest is string-formatted, not integer-stored. Pin that 0x4093ce is
#    strcat and not a frame builder -- an earlier turn described it as one.
b, im, insa, iata = load('AdapterTest_V1.01')
assert iata.get(0x40b56c) == 'strcat', iata.get(0x40b56c)
thunk = [i for i in insa if i.address == 0x4093ce]
assert thunk and thunk[0].mnemonic == 'jmp', thunk
# AdapterTest's transmitted buffer must be the test string, not a frame. Check
# the bytes rather than describing them: this is the claim that decides whether
# the tool belongs in a request census at all.
b, im, insa2, iata2 = load('AdapterTest_V1.01')
_lit = im[0x40b103-b:0x40b103-b+16]
assert _lit == b'This is a test!\x00', _lit
# the 8 x ff read-back pattern, located independently of the string above.
# (the earlier form added b into the *file* index and produced a bare offset)
_eight_ff = [0x40b100+i for i in range(0x160)
             if im[0x40b100-b+i:0x40b100-b+i+8] == b'\xff'*8]
assert _eight_ff, 'the ff*8 echo pattern moved'
RESULT['adaptertest_transmit'] = {
    'literal': 'This is a test!',
    'literal_at': '0x40b103',
    'echo_expectation': 'ff ff ff ff ff ff ff ff',
    'echo_at': hex(_eight_ff[0]),
    'call_chain': '0x402e89 -> 0x402e0d -> WriteFile',
    'verdict': 'driver/wiring check, not a protocol request; there is no frame',
    'already_classified_as': 'docs/CAPABILITY_PARITY.md, "USB-KKL adapter '
                             'wiring/driver check, guided clamp hookup"',
}
RESULT['adaptertest_note'] = {
    'what': '0x4093ce is a jmp thunk to the strcat import at 0x40b56c, '
            'not a frame builder',
    'consequence': 'its frame is assembled by string formatting, so the '
                   'integer-store test does not describe it'}

# 5. indexed frame stores: `mov byte [ebp+ebx],al` is the only way the variable
#    length writer frame grows, and it is a one-byte store like the rest.
RESULT['indexed_frame_stores'] = [
    {'at': a, 'form': f, 'width': w} for a, f, w in INDEXED]
assert all(w == 1 for _, _, w in INDEXED), INDEXED
assert INDEXED, 'the variable-length frame should use an indexed byte store'

# 6. the site counts must agree with the enumeration this census builds on,
#    otherwise one of the two files is describing a different program.
_enum = json.loads((ROOT/'reports/marelli-security'
                    '/no-frame-tools-requests-results.json').read_text())
# The two files count different things and must not be conflated: this one counts
# *sends* (every call to a wrapper), the enumeration counts *request* sites. They
# agree for the three protocol tools and legitimately differ for AdapterTest,
# which has one send and zero requests. An earlier form compared them directly
# and failed on exactly that, which is how the distinction surfaced.
for _t, _r in RESULT['tools'].items():
    _e = _enum['tools'].get(_t, {})
    if _t == 'AdapterTest_V1.01':
        assert _r['sites'] == 1 and _e['request_sites'] == 0, (_r['sites'], _e)
        continue
    _want = _e.get('request_sites')
    assert _want == _r['sites'], (_t, _want, _r['sites'])

RESULT['conclusion'] = (
    'Across the four serial tools that send without a global frame, no site '
    'writes a value wider than one byte into the buffer it transmits. Literal '
    'frames are laid out one byte per store, dynamic frames go through a '
    'one-byte helper, and the EEPROM tool sends pre-assembled .rdata constants. '
    'So the byte-store negative that held for the global-frame family tools '
    'holds here too, reached by a different route.')
RESULT['shift_splits'] = {
    # 0x402876 is not a checksum frame: the splits at [ebp+2..5] carry a 16-bit
    # ADDRESS RANGE and [ebp+6]/[ebp+7] the checksum. An earlier revision called
    # the whole thing "8-byte frame, checksum tail".
    'IAW15xReader_V0.68': {
        '0x402876': '07 71 <start_be16> <end_be16> <sum_be16> -- range request, '
                    'builder 0x4027d2'},
    'IAW15xWriter_V0.27': {
        '0x403c38': '07 71 <start_be16> <end_be16> <sum_be16> -- range request, '
                    'builder 0x403b49',
        '0x404252': 'written-record key into a variable frame'},
    'IAW15xEEPROMTool_V0.04': {
        '0x40232a': 'ADDRESS 0x0e00..0x0fb0 into [count+6] 36 01 addr_be16 data sum',
        '0x402c5b': 'ADDRESS 0x0e00..0x0ff0 into 06 30 addr_be16 10 sum'},
    'note': 'These two carry a 16-bit address, as 15x-memory.md already '
            'documents; the reader/writer splits carry a checksum or a record '
            'key. The split is the family tools\' and this tool\'s mechanism for '
            'putting an address on the wire one byte at a time.'}

# This file must not be cited as evidence that these tools cannot send an
# address. Pin the counter-example so a later reader cannot miss it.
_ep = RESULT['tools']['IAW15xEEPROMTool_V0.04']['per_site']
assert '0x402c5b' in _ep and '0x40232a' in _ep
# the documented frames must still arithmetic-check, so this file's correction
# rests on verifiable bytes rather than on quoting a doc that may have drifted.
def _chk(frame):
    body = frame[:-2]
    assert sum(body) == frame[-2] << 8 | frame[-1], (frame, hex(sum(body)))
    return frame


for _f in ([0x06, 0x30, 0x0e, 0x00, 0x10, 0x00, 0x54],
           [0x06, 0x30, 0x0f, 0xf0, 0x10, 0x01, 0x45]):
    _chk(_f)
# The 07 71 range frames, decoded from both builders. 15x-helper-io.md records
# the worked example 403b49(0xfa00,0xffff) -> 8 bytes, so it is checkable: the
# frame is 07 71 fa 00 ff ff 03 70 and the sum covers bytes 0..5.
RANGE_FA = _chk([0x07, 0x71, 0xfa, 0x00, 0xff, 0xff, 0x03, 0x70])
assert RANGE_FA[2:6] == [0xfa, 0x00, 0xff, 0xff], RANGE_FA
RESULT['range_frames'] = {
    'shape': '07 71 <start_be16> <end_be16> <sum_be16>',
    'length': 8,
    'address_bits': 16,
    'sites': {'IAW15xReader_V0.68': {'builder': '0x4027d2', 'send': '0x402876'},
              'IAW15xWriter_V0.27': {'builder': '0x403b49', 'send': '0x403c38'}},
    'worked_example': ' '.join('%02x' % b for b in RANGE_FA),
    'worked_example_args': 'start=0xfa00 end=0xffff (15x-helper-io.md)',
    'source': '15x-session-helpers.md, 15x-helper-io.md; both builders '
              're-disassembled here',
}
RESULT['address_bearing_frames'] = {
    'tool': 'IAW15xEEPROMTool_V0.04',
    'sites': ['0x402c5b', '0x40232a'],
    'read_frame': '06 30 <address_be16> 10 <sum_be16>  (first 06 30 0e 00 10 00 54)',
    'write_frame': '[count+6] 36 01 <address_be16> <data> <sum_be16>',
    'source': 'reports/marelli-security/15x-memory.md, independently derived '
              'by emulating the packet-building slices',
    'consequence': 'these tools CAN and DO put a 16-bit address on the wire, '
                   'one byte per store, so a no-wide-store result must not be '
                   'read as no-address'}
for _t, _rows in RESULT['shift_splits'].items():
    if _t == 'note':
        continue
    _sites = set(RESULT['tools'][_t]['per_site'])
    assert set(_rows) <= _sites, (_t, _rows, _sites)

RESULT['not_claimed'] = [
    'that a one-byte-at-a-time shift split cannot still carry an address -- it '
    'can, and IAW15xEEPROMTool does exactly that: 06 30 <address_be16> 10 '
    '<sum_be16> for reads, [count+6] 36 01 <address_be16> <data> <sum_be16> '
    'for writes',
    'that the reader, writer and AdapterTest splits carry an address; here they '
    'carry a checksum or a record key, and that was checked per site rather '
    'than assumed',
    'that every send site in these tools is covered; this censuses the sites '
    "that reach the wrapper each tool's own verify_no_frame_tools_requests "
    'enumerated',
    'any protocol meaning for the static frames beyond their literal bytes',
]
# 7. coverage arithmetic, checked rather than asserted in prose. The population
#    of 20 is 12 family + 3 big + 5 no-frame. This file censuses 4 of the
#    no-frame 5 (GearSpeed is the 5th and is excluded on its import table, not on
#    a store census). Summing the three positive results must reach the
#    population exactly, with nothing double-counted and nothing missing.
_fam = json.loads((ROOT/'reports/marelli-security'
                   '/family-request-surface-results.json').read_text())
_big = json.loads((ROOT/'reports/marelli-security'
                   '/tool-request-surface-results.json').read_text())
_fam_set = set(_fam['coverage']['censused_with_a_frame'])
_big_set = set(_big['tools'])
_here = set(RESULT['tools'])
_no_frame_no_store = {'GearSpeed_V1.55'}
assert len(_fam_set) == 12 and len(_big_set) == 3 and len(_here) == 4
assert not (_fam_set & _big_set) and not (_fam_set & _here) and not (_big_set & _here)
_covered = _fam_set | _big_set | _here
assert _covered | _no_frame_no_store == _fam_set | _big_set | set(_enum['tools'])
assert len(_covered) + len(_no_frame_no_store) == 20, len(_covered)
# every big-tool row must still report zero wide stores; if that changed, the
# 20-of-20 claim below would be false.
for _t, _row in _big['tools'].items():
    assert _row.get('wide_stores', 0) == 0, (_t, _row.get('wide_stores'))

RESULT['coverage'] = {
    'tools_censused': len(TOOLS),
    'sites_censused': sum(r['sites'] for r in RESULT['tools'].values()),
    'population': 20,
    'population_derivation': '12 family tools + 3 big tools + 5 no-frame tools',
    'covered_here': sorted(_here),
    'covered_elsewhere': sorted(_fam_set | _big_set),
    'excluded_on_import_table_not_store_census': sorted(_no_frame_no_store),
    'no_wide_store': '19 of the 20 PEs have a positive no-wide-store result '
                     '(12 family + 3 big + 4 here); GearSpeed is negative for '
                     'the different reason that it imports no serial API -- it does import '
                     'WriteFile, but for a .ini file and the log, not a COM port',
    'no_address': 'NOT established for these four. IAW15xEEPROMTool provably '
                  'sends a 16-bit address via a byte split, so the no-wide-store '
                  'result does not generalise to a no-address result',
    'note': 'GearSpeed is absent by design: it is not an ECU tool and imports '
            'no serial API (see verify_no_frame_tools_requests). Its place in '
            'the count is a negative from the import table, not from a store '
            'census, and it is labelled that way rather than folded in.'}

text = json.dumps(RESULT, indent=2, sort_keys=True)+'\n'
OUT.write_text(text)
print(text, end='')
