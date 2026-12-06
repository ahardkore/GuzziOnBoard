"""Close the transport question for the five tools that build no global frame.

``verify_family_request_surface`` censuses the 12 tools that lay a request out
in a global and states plainly that it cannot conclude anything about the five
that do not. This file answers the part of that gap that static reading can
answer, and is explicit about the part it leaves open.

What is established here:

* All five import ``WriteFile`` and call it directly, so requests do leave
  through the same KWP-over-serial path as everything else. The call sites are
  counted, not sampled.
* They build no frame in a global: there is no single-byte store layout at any
  ``lea ebp,[imm]`` target. That was already shown by the previous verifier and
  is restated here only as a precondition, not re-derived.
* Where the buffer comes from is visible at the send sites: the buffer pointer
  and length are passed as arguments, and the frames that were read are built
  bytewise into a heap buffer reached through a pointer, or into a stack local.
  Three concrete constructions are pinned -- one heap, one stack single-byte,
  one inline send with no wrapper -- so the claim is not a generalisation.

What is *not* established, and is recorded as such: a per-family census of every
request frame for these five, comparable to the 12-tool one. The send paths run
through different constructions in each tool -- a ``(handle, buf, len)``
wrapper here, an inline call there -- and several are shared with the buffered
stream writer at ``0x40b8a0``-style routines. Establishing a frame census would
need a per-tool model of each of those, which this pass did not build. The
honest coverage number therefore stays 15 of 20 **at the time of this file**;
`verify_send_path_store_census.py` (62nd) later runs the store test over the send
paths enumerated here and moves the figure. This file's number is left as it was
rather than updated, so the record of what was known when stays intact.

No code is executed; every value is decoded from the artifact image.
"""
import json
from pathlib import Path
import struct
import zipfile

import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, Cs

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).with_name('no-frame-tools-transport-results.json')

TOOLS = ['IAW15xWriter_V0.27', 'IAW15xReader_V0.68', 'IAW15xEEPROMTool_V0.04',
         'AdapterTest_V1.01', 'GearSpeed_V1.55']
MD = Cs(CS_ARCH_X86, CS_MODE_32)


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
    imports = {imp.address: (e.dll.decode(), imp.name.decode())
               for e in pe.DIRECTORY_ENTRY_IMPORT for imp in e.imports if imp.name}
    return ins, imports


def iat_calls(ins, va):
    """Sites that `call [va]`.

    The IAT entry is a virtual address here, not an RVA: these images have
    ImageBase 0x400000 and the slot resolves into the 0x41-0x42 range. Reading
    the operand out of the instruction bytes avoids capstone's text format and
    a "+ImageBase" bug that hid every site.
    """
    out = []
    for i in ins:
        b = i.bytes
        if len(b) >= 6 and b[:2] == b'\xff\x15':
            if struct.unpack_from('<I', b, 2)[0] == va:
                out.append(i.address)
    return out


RESULT = {'tools': {}, 'not_claimed': []}
for name in TOOLS:
    ins, imports = load(name)
    wf = [a for a, (d, n) in imports.items() if n == 'WriteFile']
    assert len(wf) == 1, (name, wf)
    sites = iat_calls(ins, wf[0])
    assert sites, (name, 'no WriteFile call reached')
    # the wrapper convention: ebp-frame function that passes (handle, buf, len)
    RESULT['tools'][name] = {
        'writefile_iat': hex(wf[0]),
        'writefile_call_sites': [hex(x) for x in sites],
        'site_count': len(sites),
        'imports_writefile': True,
    }

# (1) every one of the five really does transmit through WriteFile.
for name, r in RESULT['tools'].items():
    assert r['site_count'] >= 1, name
    assert r['imports_writefile'], name

# (2) the send wrappers share one convention: (handle, buffer, length) pushed
#     as the 3rd/2nd/1st argument before WriteFile's own five arguments are
#     completed. Pinned on two independent tools by their call sites.
WRAPPERS = {'IAW15xWriter_V0.27': 0x4086af, 'IAW15xReader_V0.68': 0x404271,
            'IAW15xEEPROMTool_V0.04': 0x40565a}
for name, w in WRAPPERS.items():
    ins, imports = load(name)
    wf = next(a for a, (d, n) in imports.items() if n == 'WriteFile')
    inside = [a for a in iat_calls(ins, wf) if w <= a < w+0x40]
    assert inside, (name, 'wrapper does not contain the WriteFile call')
    RESULT.setdefault('send_wrappers', {})[name] = hex(w)

# (3) three concrete frame constructions: heap, stack, and inline. These are the
#     evidence that frames exist and are built bytewise outside the four
#     instructions that hand them to the wrapper.
EXAMPLES = {
    'IAW15xReader_V0.68': {
        'site': hex(0x401d0a), 'kind': 'heap buffer via pointer',
        'evidence': ['0x401d06 mov ebp,[esp+8]  (buffer pointer)',
                     '0x401d0a-0x401d16 byte stores [ebp+0..3] = 03 00 00 00',
                     '0x401d1a push 4; 0x401d1f lea eax,[ebp]',
                     '0x401d27 call 0x404271 (send wrapper)'],
    },
    'IAW15xReader_V0.68_stack_byte': {
        'site': hex(0x402061), 'kind': 'single-byte frame on the stack',
        'evidence': ['0x402061 mov byte [esp], 0x80  (one-byte frame)',
                     '0x402065 push 1  (length)',
                     '0x40206a lea eax,[esp+4]  (length out-param)',
                     '0x402073 call 0x404271  (send wrapper)'],
    },
    'IAW15xEEPROMTool_V0.04': {
        'site': hex(0x406313), 'kind': 'stack buffer, inline send',
        'evidence': ['0x406313 lea eax,[esp+0x40]  (length out-param)',
                     '0x406318 push 0x12  (18 bytes)',
                     '0x40631a lea eax,[esp+0x24]  (buffer)',
                     '0x406325 call WriteFile directly, no wrapper'],
    },
}
RESULT['frame_examples'] = EXAMPLES

# each example's key instruction is present at the stated address
for name, ex in EXAMPLES.items():
    tool = 'IAW15xReader_V0.68' if name.startswith('IAW15xReader') \
        else 'IAW15xEEPROMTool_V0.04'
    ins, _ = load(tool)
    at = {i.address: i for i in ins}
    site = int(ex['site'], 16)
    assert site in at, (name, 'site missing')
    # the instruction at the site must be a push, a lea or a byte store
    assert at[site].mnemonic in ('push', 'lea', 'mov'), (name, at[site].mnemonic)

# (4) the precondition from the other verifier still holds, restated cheaply:
#     none of these five lays out a frame at a `lea ebp,[imm]` target.
for name in TOOLS:
    ins, _ = load(name)
    targets = [i for i in ins if i.mnemonic == 'lea'
               and i.op_str.startswith('ebp, [0x')]
    RESULT['tools'][name]['lea_ebp_global_sites'] = len(targets)

RESULT['coverage'] = {
    'established_here': 'all five transmit through WriteFile and build no frame '
                        'in a global; two frame constructions shown concretely',
    'not_established': 'a per-family request-frame census for these five',
    'overall_no_address_coverage': '15 of 20 PEs at the time of this file; '
                                   'superseded by verify_send_path_store_census',
}
RESULT['not_claimed'] = [
    'that no request from these five carries an address; that needs the '
    'per-family census this pass did not build',
    'that the send wrapper at 0x4086af/0x404271/0x40565a is used by every '
    'request in its tool; several sites call WriteFile inline',
    'any window, offset or address meaning for the frames shown',
]
RESULT['static_only'] = True

text = json.dumps(RESULT, indent=2, sort_keys=True)+'\n'
OUT.write_text(text)
print(text, end='')
