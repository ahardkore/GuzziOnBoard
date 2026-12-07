"""The 7SM admission gate and hardware label exist in the writer, and nowhere else.

`verify_7sm_image_admission.py` established what the writer checks. This asks
the complementary question: do the other two 7SM tools in the same vendor pack
check it too? They do not.

| artifact | `cmp ..., 0x1fa` | "IAW7SMHW" | "Boot7SM" | "plain 7SM" |
|---|---|---|---|---|
| `IAW7SMWriter_V0.08.exe` | 1 (0x4056e9) | 3 | 1 | 1 (inside the message) |
| `IAW7SMReader_V0.03.exe` | 0 | 0 | 0 | 0 |
| `IAW7SMEEPROMTool_V0.01.exe` | 0 | 0 | 0 | 0 |

So a dump can be written to disk by the reader without ever being tested, and
the first thing that looks at it is the writer, at write time. The reader does
check the size it received (`0x40303b cmp ebx, 0xb0000`) and requests exactly
`0xB0000` (`0x402f6d`, `0x402f90`); it does not look inside the bytes.

The gate message at `0x42b23e` contains "plain 7SM" at `0x42b264` - exactly 38
bytes in, i.e. nineteen UTF-16 characters, the length of "This file is not a " -
so there is one message, not two.

Practical consequence for this repository: `verify_7sm_image_admission.py`
mirrors the *writer*, which is the only tool that ever refuses a file. A dump
that fails it may be a bad read or a legitimately non-plain image, and those two
are distinguishable only by looking at the bytes (size, then the twenty words),
which is what the two checks here and in the admission verifier do separately.

Nothing is executed beyond reading the archives; nothing is transmitted.
"""
import hashlib
import json
import struct
import sys
import zipfile
from pathlib import Path

import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, Cs

ARTIFACTS = {
    'writer': ('IAW7SMWriter_V0.08',
               'e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249'),
    'reader': ('IAW7SMReader_V0.03',
               '1fa5f785e2f960aa59e32301ab09ae2fbbdf260fc00f069c33a48b0d848bf227'),
    'eeprom': ('IAW7SMEEPROMTool_V0.01',
               '145c6132385b226ec81c4bc513e1894b373373dc27c221ada10a6ddaf32e3e37'),
}
STRINGS = {
    'IAW7SMHW': b'I\x00A\x00W\x007\x00S\x00M\x00H\x00W\x00',
    'Boot7SM': b'B\x00o\x00o\x00t\x007\x00S\x00M\x00',
    'plain 7SM': b'p\x00l\x00a\x00i\x00n\x00 \x007\x00S\x00M\x00',
}
ROOT = Path(sys.argv[1])
md = Cs(CS_ARCH_X86, CS_MODE_32)


def load(name):
    with zipfile.ZipFile(ROOT/'vendor/guzzidiag/tools'/f'{name}.zip') as z:
        exe = next(n for n in z.namelist() if n.lower().endswith('.exe'))
        return exe, z.read(exe)


def vaddr(pe, offset):
    for s in pe.sections:
        if s.PointerToRawData <= offset < s.PointerToRawData + s.SizeOfRawData:
            return pe.OPTIONAL_HEADER.ImageBase + s.VirtualAddress + (offset - s.PointerToRawData)
    return None


def scan(name, expected_sha=None):
    exe, data = load(name)
    digest = hashlib.sha256(data).hexdigest()
    if expected_sha:
        assert digest == expected_sha, (name, digest)
    pe = pefile.PE(data=data)
    mapped = pe.get_memory_mapped_image()
    base = pe.OPTIONAL_HEADER.ImageBase
    gate = []
    for section in [s for s in pe.sections if s.Name.rstrip(b'\0') in (b'.code', b'.text')]:
        a = base + section.VirtualAddress
        b = a + section.Misc_VirtualSize
        for ins in md.disasm(mapped[a-base:b-base], a):
            if '0x1fa' in ins.op_str:
                gate.append((hex(ins.address), ins.mnemonic, ins.op_str))
    found = {}
    for label, pattern in STRINGS.items():
        hits, i = [], data.find(pattern)
        while i != -1:
            hits.append(hex(vaddr(pe, i)))
            i = data.find(pattern, i+1)
        found[label] = hits
    sizes = []
    for section in [s for s in pe.sections if s.Name.rstrip(b'\0') in (b'.code', b'.text')]:
        a = base + section.VirtualAddress
        b = a + section.Misc_VirtualSize
        for ins in md.disasm(mapped[a-base:b-base], a):
            if '0xb0000' in ins.op_str:
                sizes.append((hex(ins.address), ins.mnemonic, ins.op_str))
    return {'exe': exe, 'sha256': digest, 'size': len(data),
            'gate_sites': gate, 'strings': found, 'size_sites': sizes}


writer = scan(*ARTIFACTS['writer'])
reader = scan(*ARTIFACTS['reader'])
eeprom = scan(*ARTIFACTS['eeprom'])

# the writer is the only one with a gate, and it has exactly one
assert writer['gate_sites'] == [('0x4056e9', 'cmp', 'ebx, 0x1fa')], writer['gate_sites']
assert reader['gate_sites'] == [], reader['gate_sites']
assert eeprom['gate_sites'] == [], eeprom['gate_sites']

# ...and the only one that carries the label literals
assert writer['strings']['IAW7SMHW'] == ['0x42b474', '0x42b692', '0x42bd72']
assert writer['strings']['Boot7SM'] == ['0x42b4d0']
assert writer['strings']['plain 7SM'] == ['0x42b264']
for other in (reader, eeprom):
    assert all(v == [] for v in other['strings'].values()), other['strings']

# one message, not two: "plain 7SM" sits 38 bytes into the gate message
assert 0x42b264 - 0x42b23e == 38
# read the full message the gate shows
exe, raw = load(ARTIFACTS['writer'][0])
pe = pefile.PE(data=raw)
mapped = pe.get_memory_mapped_image()
base = pe.OPTIONAL_HEADER.ImageBase


def wide(va, limit=80):
    out = []
    for i in range(limit):
        v = struct.unpack_from('<H', mapped, va-base+2*i)[0]
        if not v:
            return ''.join(out)
        out.append(chr(v))
    return ''.join(out)


assert wide(0x42b23e).startswith('This file is not a')
assert wide(0x42b264).startswith('plain 7SM')

# the reader checks the size it received and asks for the same size
reader_sites = dict((addr, (mn, op)) for addr, mn, op in reader['size_sites'])
assert reader_sites['0x40303b'] == ('cmp', 'ebx, 0xb0000')
assert reader_sites['0x402f6d'] == ('push', '0xb0000')
assert reader_sites['0x402f90'] == ('push', '0xb0000')
assert eeprom['size_sites'] == []

print(json.dumps(dict(
    question='do the reader and the EEPROM tool apply the writer\'s admission gate?',
    answer='no - the gate and the label literals exist only in the writer',
    artifacts={key: {'exe': v['exe'], 'sha256': v['sha256'], 'size': v['size'],
                     'gate_sites': v['gate_sites'],
                     'strings': {k: x for k, x in v['strings'].items()},
                     'size_sites': v['size_sites'][:6],
                     'size_site_count': len(v['size_sites'])}
               for key, v in (('writer', writer), ('reader', reader), ('eeprom', eeprom))},
    gate_message={'va': '0x42b23e', 'text': wide(0x42b23e, 60),
                  'substring_at': '0x42b264', 'offset': 38,
                  'note': 'nineteen UTF-16 characters in, so one message, not two'},
    consequence='the reader dumps any 0xB0000 answer from the ECU without looking '
                'inside it; the writer is where a file is first refused',
    not_claimed=['that a reader dump is ever wrong in practice',
                 'that the ECU validates anything the reader returns',
                 'that another tool version gates where 0.03 does not'],
), indent=2))
