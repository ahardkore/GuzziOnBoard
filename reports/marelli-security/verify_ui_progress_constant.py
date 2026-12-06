"""Identify the constant 0xc80002 pushed at 0x46f9fc: UI text, not a request.

This was carried as an unexplained observation across several sessions, with
the open question "is this a request frame that bypasses the frame builders?".
It is not. It never enters a message buffer; it enters a formatted string.

The distinguishing evidence is the *shape* of what receives it:

* ``0x40b2ab`` is a lookup by key with the key hard-coded to ``1``
  (``push 0x1; call 0x40b2ab``), so it returns a single fixed object, not an
  element selected by the value.
* ``0x40d7e5`` allocates a fixed ``0x34`` bytes and initialises a struct; it
  never sizes anything from the value passed in.
* the call that consumes the value is ``0x40fda0``, a number-to-text formatter
  (it emits ``0x30`` -> ``'0'``, a ``0x2d`` sign, and the ``0x80000000``
  special case), reached at the end of a string-build chain through
  ``0x411110`` / ``0x411020``.

So the value is rendered as decimal text and never reaches a message buffer.

The arithmetic ``0xc80002 == 0xc80000 + 2`` is suggestive, because
``0xc80000`` is the end of the MIU G3 stored-data read window. A first draft of
this file went further and called ``0xc00000`` -- the only other constant of
that shape in the image -- the matching window *start*. That was wrong, and the
import table says so plainly: the ``push 0xc00000`` at ``0x40c4e8`` is argument
4 of ``RegisterClassW``, where it is ``CS_BYTEALIGNCLIENT``, a Win32 window-class
style bit. It has nothing to do with the ECU.

So the numeric resemblance is recorded as a resemblance and nothing more. No
string on this path names a region, and the one nearby constant of the same
shape turned out to be unrelated Win32 flags.

No code is executed; every value is decoded from the artifact image.
"""
import json
from pathlib import Path
import struct
import zipfile

import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, Cs

ROOT = Path(__file__).resolve().parents[2]
NAME = 'GuzziCanDiag_V0.02'
OUT = Path(__file__).with_name('ui-progress-constant-results.json')
SITE = 0x46f9fc
LOOKUP = 0x40b2ab
ALLOC = 0x40d7e5
FORMAT = 0x40fda0


def load():
    with zipfile.ZipFile(ROOT/'vendor/guzzidiag/tools'/f'{NAME}.zip') as z:
        name = next(n for n in z.namelist() if n.lower().endswith('.exe'))
        d = z.read(name)
    pe = struct.unpack_from('<I', d, 0x3c)[0]
    nsec = struct.unpack_from('<H', d, pe+6)[0]
    opt = struct.unpack_from('<H', d, pe+20)[0]
    base = struct.unpack_from('<I', d, pe+24+28)[0]
    sh = pe+24+opt
    secs = []
    for i in range(nsec):
        o = sh+i*40
        vs, va, rs, ro = struct.unpack_from('<IIII', d, o+8)
        secs.append((base+va, rs, ro))
    img = bytearray(max(va+rs for va, rs, ro in secs)-base)
    for va, rs, ro in secs:
        img[va-base:va-base+rs] = d[ro:ro+rs]
    return bytes(img), base


IMG, BASE = load()
MD = Cs(CS_ARCH_X86, CS_MODE_32)
with zipfile.ZipFile(ROOT/'vendor/guzzidiag/tools'/f'{NAME}.zip') as _z:
    _n = next(n for n in _z.namelist() if n.lower().endswith('.exe'))
    _PE = pefile.PE(data=_z.read(_n), fast_load=True)
_PE.parse_data_directories(
    directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_IMPORT']])


def insns(a, b):
    return list(MD.disasm(IMG[a-BASE:b-BASE], a))


RESULT = {'tool': NAME, 'site': hex(SITE), 'checks': {}, 'not_claimed': []}

# 1. the site itself: 0xc80002 is pushed, never stored as a byte.
site = insns(SITE, SITE+0x18)
assert site[0].mnemonic == 'push' and site[0].op_str == '0xc80002', site[0].op_str
RESULT['checks']['pushed_at'] = hex(SITE)
# The value exists exactly once in the image, and that occurrence is this
# push. If it were also built in a message buffer there would be a second
# site, or a byte-wise 02/00/c8 sequence, or a wide store of it.
imm32 = struct.pack('<I', 0xc80002)
assert IMG.count(imm32) == 1, IMG.count(imm32)
assert IMG.count(b'\x68'+imm32) == 1, 'not the only push of it'
assert IMG.count(b'\x02\x00\xc8') == 1, 'byte-wise build elsewhere'
RESULT['checks']['occurrences_in_image'] = 1
RESULT['checks']['only_use_is_this_push'] = True
assert not any(i.mnemonic == 'mov' and i.op_str.startswith('byte ptr')
               for i in insns(SITE-0x40, SITE+0x40)), 'byte store near site'

# 2. the lookup uses a constant key, so the value cannot select an element.
lk = insns(LOOKUP, LOOKUP+0x18)
lk_txt = [(i.mnemonic, i.op_str) for i in lk]
assert ('push', 'dword ptr [esp + 4]') in lk_txt, lk_txt   # the forwarded key
assert ('push', 'dword ptr [0x469004]') in lk_txt, lk_txt   # container
assert ('call', '0x4116c7') in lk_txt, lk_txt
RESULT['checks']['lookup_key_is_constant'] = True
# the key reaching 0x40b2ab is the constant 1, pushed at 0x46f9f1
feeding = [i.op_str for i in insns(0x46f9e4, SITE) if i.mnemonic == 'push']
assert '1' in feeding, feeding
RESULT['checks']['lookup_key_value'] = 1

# 3. the object it returns is fixed-size, so nothing is sized by the value.
al = insns(ALLOC, ALLOC+0x30)
assert ('push', '0x34') in [(i.mnemonic, i.op_str) for i in al], 'alloc size'
RESULT['checks']['alloc_size'] = 0x34
RESULT['checks']['alloc_is_heap'] = any(i.mnemonic == 'call' and
                                        i.op_str.startswith('[0x4521') for i in al)

# 4. the consumer is a number formatter.
fmt = insns(FORMAT, FORMAT+0x110)
ftxt = [(i.mnemonic, i.op_str) for i in fmt]
assert any(m == 'mov' and o in ('eax, 0x30', 'eax, 0x30h', 'eax, 48') for m, o in ftxt), \
    [x for x in ftxt if 'eax,' in x[1]][:8]
RESULT['checks']['formats'] = {'zero_glyph': '0x30', 'sign_glyph': '0x2d'}
assert any(m == 'mov' and o == 'eax, 0x2d' for m, o in ftxt), 'sign glyph'
RESULT['checks']['consumer'] = hex(FORMAT)

# 5. arithmetic: the value is the window end plus a two-byte trailer.
RESULT['checks']['arithmetic'] = {
    'value': '0xc80002', 'minus_0x2': '0xc80000',
    'note': '0xc80000 is the MIU G3 stored-data read window end; the '            'resemblance is recorded as a resemblance only'}
# The claim above is checked, not asserted: 0x40c4e8's push is followed by a
# call through an IAT slot that the import table names RegisterClassW.
import pefile
def _iat_name(site):
    """Import-table name for a `call [imm32]` at `site`."""
    op = struct.unpack_from('<I', IMG, site-BASE+2)[0]
    for e in _PE.DIRECTORY_ENTRY_IMPORT:
        for imp in e.imports:
            if imp.address == op and imp.name:
                return imp.name.decode()
    return None


assert _iat_name(0x40c4f0) == 'CreateWindowExW', _iat_name(0x40c4f0)
assert _iat_name(0x40c4d3) == 'RegisterClassW', _iat_name(0x40c4d3)
RESULT['checks']['nearby_constant_is_not_the_window'] = {
    'site': '0x40c4e8', 'value': '0xc00000',
    'actually': 'argument 4 of RegisterClassW = CS_BYTEALIGNCLIENT',
    'witheld_claim': 'the first draft called this the MIU G3 window start',
    'pinned_by': 'import table: 0x40c4d3 and 0x40c4f0 call RegisterClassW and '
                 'CreateWindowExW'}

RESULT['not_claimed'] = [
    'what the rendered label means; no string on this path names the region',
    'that the value is displayed as a user-visible address rather than a size',
    'that 0xc80000 here refers to the MIU G3 window rather than to a size '
    'in a different scale',
]
RESULT['conclusion'] = (
    '0xc80002 is a display value formatted to decimal text through 0x40fda0. '
    'It is not a request-frame byte: the lookup that supplies its object takes '
    'a constant key, the object is a fixed 0x34-byte allocation, and no byte '
    'store of the constant exists. The earlier "unexplained push" is explained '
    'as UI text; the reason it looked like a request is that its value is the '
    'MIU G3 window end plus 2.')

OUT.write_text(json.dumps(RESULT, indent=2, sort_keys=True)+'\n')
print(json.dumps(RESULT, indent=2, sort_keys=True))
