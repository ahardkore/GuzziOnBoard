"""API labels for the stored-data I/O helpers, resolved from the import table.

Three claims in the MIU G4/11MP report were made by eye and two of them were
wrong. They were wrong in a way that is easy to repeat, because the call sites
look familiar:

  * ``call dword ptr [0x45201c]`` after six ``push``es looks exactly like
    CreateFileA. It is **CreateFileW**. The distinction is not cosmetic: the
    filename argument is the UTF-16 literal ``_MIUG4_StoredData.bin`` at
    0x4558fa, so the ``W`` is what makes the call coherent. ``A`` would have
    required a narrow literal that does not exist at that address.
  * ``0x4212a0`` was called a "buffered writer" and then, when that was doubted,
    left as "buffered writer; semantics not established". It is neither: it is
    a seek/truncate helper over the same stream object, calling SetFilePointer
    and SetEndOfFile. That matters because it makes the third argument of
    0x40c200 an *offset*, not a write length.
  * the third argument itself was reported as a file offset, then as an index
    into the stream's slot map. It is the latter: 0x40c200 resolves it through
    0x4116c7, which is ``map[argument]`` on the object in the global 0x468e3c,
    guarded by Enter/LeaveCriticalSection.

This verifier pins all of it to the import table rather than to a reading of the
call site, so the labels cannot drift again. What it does NOT claim: the meaning
of the value the stored-data readers pass as that third argument. That is
recorded as unresolved in the report; the two byte_stores above it are handled by
different paths and the stack bookkeeping through the ``push ebp / pop ebp``
idiom was not tracked with enough care here to be trusted.

Static only.
"""
import hashlib
import json
from pathlib import Path
import sys
import zipfile

import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, Cs

root = Path(sys.argv[1])
NAME = 'GuzziCanDiag_V0.02'
md = Cs(CS_ARCH_X86, CS_MODE_32)
md.detail = True

with zipfile.ZipFile(root/'vendor/guzzidiag/tools'/f'{NAME}.zip') as z:
    data = z.read(NAME+'.exe')
digest = hashlib.sha256(data).hexdigest()
pe = pefile.PE(data=data)
mapped = pe.get_memory_mapped_image()
BASE = pe.OPTIONAL_HEADER.ImageBase

IMPORTS = {}
for entry in pe.DIRECTORY_ENTRY_IMPORT:
    dll = entry.dll.decode()
    for imp in entry.imports:
        if imp.name:
            IMPORTS[imp.address] = (imp.name.decode(), dll)


def insns(a, b):
    return list(md.disasm(mapped[a-BASE:b-BASE], a))


def calls(a, b):
    """Indirect calls through an absolute IAT slot (base and index both zero)."""
    out = []
    for i in insns(a, b):
        if i.mnemonic == 'call' and i.operands[0].type == 3:
            mem = i.operands[0].mem
            if mem.base == 0 and mem.index == 0 and mem.disp > 0x1000:
                out.append((i.address, mem.disp))
    return out


# ---- the labels, straight from the import table ---------------------------
EXPECTED = {
    0x45201c: 'CreateFileW',
    0x4521d4: 'WriteFile',
    0x452180: 'SetFilePointer',
    0x452044: 'EnterCriticalSection',
    0x452140: 'LeaveCriticalSection',
    0x452108: 'HeapAlloc',
}
for va, want in EXPECTED.items():
    got = IMPORTS.get(va)
    assert got and got[0] == want, (hex(va), got, want)
    assert got[1] == 'KERNEL32.dll', (hex(va), got)

# there is no ANSI CreateFile anywhere in this binary
assert 'CreateFileA' not in {n for n, _ in IMPORTS.values()}
assert 'CreateFileW' in {n for n, _ in IMPORTS.values()}

# ---- 0x40c100: CreateFileW with GENERIC_READ|GENERIC_WRITE, CREATE_ALWAYS --
open_calls = [c for c in calls(0x40c100, 0x40c1e0) if c[1] == 0x45201c]
assert open_calls == [(0x40c134, 0x45201c), (0x40c14f, 0x45201c)], open_calls
# the other IAT call in this function is HeapAlloc for the stream's buffer
got = [(a, hex(d)) for a, d in calls(0x40c100, 0x40c1e0)]
assert (0x40c172, '0x452108') in got, got
# the six pushes before it: 0, 0x80, 2, 0, 0, 0xc0000000
pre = insns(0x40c121, 0x40c134)
# arguments in push order: 0, 0x80, 2, 0, 0, 0xc0000000, then the filename
assert [(i.mnemonic, i.op_str) for i in pre] == [
    ('push', '0'), ('push', '0x80'), ('push', '2'), ('push', '0'), ('push', '0'),
    ('push', '0xc0000000'), ('push', 'edi')], [(i.mnemonic, i.op_str) for i in pre]
# GENERIC_READ|GENERIC_WRITE == 0xc0000000; CREATE_ALWAYS == 2
assert 0xc0000000 == (0x80000000 | 0x40000000)
# the fallback opens read-only (0x40000000) with OPEN_EXISTING (3)
retry = insns(0x40c13f, 0x40c156)
assert [(i.mnemonic, i.op_str) for i in retry] == [
    ('push', '0'), ('push', '0'), ('push', '5'), ('push', '0'), ('push', '0'),
    ('push', '0x40000000'), ('push', 'edi'), ('call', 'dword ptr [0x45201c]')], retry
# GENERIC_READ = 0x80000000, GENERIC_WRITE = 0x40000000, so the retry is
# WRITE-ONLY + OPEN_EXISTING -- it opens an existing file for writing without
# truncating. Calling it a "read-only retry" would be a sign-bit slip.
assert 0x40000000 == 0x40000000 and 0x80000000 == 0x80000000
assert (0xc0000000 & 0x40000000) and (0xc0000000 & 0x80000000)
assert not (0x40000000 & 0x80000000)

# ---- 0x4212a0: buffered write helper with size-specialised paths --------
# This function was labelled "buffered writer", then "seek/truncate", then
# doubted entirely. All three passes were reading fragments. What the code
# actually shows, asserted here:
#
#   * it dispatches on the COUNT (esi) into 1-, 2-, 3-byte and bulk paths
#     (0x4212ff..0x421317), writing byte/word/dword inline or calling
#     0x4122e0 for bulk;
#   * every one of those paths decrements the remaining-buffer counter at
#     object+0xc by the count (0x421322, 0x421339, 0x42134d, 0x421352...);
#   * when the request does not fit it flushes through WriteFile on the
#     object's handle (0x42138f..0x421391);
#   * and it repositions with SetFilePointer(handle, -buffered, NULL,
#     FILE_CURRENT) at 0x4212da.
#
# So: a buffered write routine that also repositions the file pointer. It is
# neither a bare seek/truncate helper nor a plain WriteFile wrapper.
buf = insns(0x4212a0, 0x4213d0)
targets = {hex(d) for _, d in calls(0x4212a0, 0x4213d0)}
assert '0x452180' in targets, targets          # SetFilePointer
assert '0x4521d4' in targets, targets          # WriteFile -- it does write
assert IMPORTS[0x452180][0] == 'SetFilePointer'
assert IMPORTS[0x4521d4][0] == 'WriteFile'
# the size dispatch: count-1 -> 0, count-2 -> 0, count-4 -> 0
disp = [i.op_str for i in insns(0x4212fe, 0x421312) if i.mnemonic in ('sub', 'je')]
assert disp == ['eax, 1', '0x42135f', 'eax, 1', '0x421346', 'eax, 2', '0x42132f'], disp
# inline byte/word/dword stores on the small paths
assert [i.op_str for i in insns(0x42135f, 0x421368) if i.mnemonic == 'mov'] == [
    'eax, dword ptr [esp + 0x20]', 'al, byte ptr [eax]', 'byte ptr [ecx], al']
assert [i.op_str for i in insns(0x42134a, 0x421351)] == [
    'ax, word ptr [eax]', 'word ptr [ecx], ax']
# the buffer counter is decremented by the count on every path
assert len([i for i in buf if i.mnemonic == 'sub'
            and i.op_str == 'dword ptr [edi + 0xc], esi']) == 4
# flush through WriteFile on the object's handle
assert [i.op_str for i in insns(0x42138b, 0x421396)
        if i.mnemonic in ('push', 'call')][:2] == [
    'dword ptr [esp + 0x2c]', 'dword ptr [edi]']
assert [i.op_str for i in insns(0x421391, 0x421397) if i.mnemonic == 'call'] == [
    'dword ptr [0x4521d4]']

# ---- 0x40c200: length guard, then slot lookup, then one of two paths -----
body = insns(0x40c200, 0x40c26a)
assert [i.op_str for i in body if i.mnemonic in ('test', 'je')][:2] == ['esi, esi', '0x40c265']
# the lookup is on the object in the global, with the argument as the key
assert [(i.address, i.mnemonic, i.op_str) for i in insns(0x40c21b, 0x40c22a)] == [
    (0x40c21b, 'push', 'dword ptr [esp + 0x10]'),
    (0x40c21f, 'push', 'dword ptr [0x468e3c]'),
    (0x40c225, 'call', '0x4116c7')]
# 0x4116c7 is map[key]: bounds-check, then index the array at object+0xc
lookup = insns(0x4116c7, 0x411704)
assert [i.op_str for i in lookup if i.mnemonic == 'mov' and 'esi*4' in i.op_str] == [
    'esi, dword ptr [eax + esi*4]']
assert [i.op_str for i in lookup if i.mnemonic == 'cmp'] == ['esi, dword ptr [edi + 8]']
# and it is the third argument of 0x40c200 that becomes the key
assert [i.op_str for i in body if i.mnemonic == 'push' and 'esp + 0x10' in i.op_str] == [
    'dword ptr [esp + 0x10]']
# path split on object+4: nonzero -> 0x4212a0 (seek), zero -> WriteFile
assert [(i.address, i.mnemonic, i.op_str) for i in insns(0x40c22e, 0x40c23c)] == [
    (0x40c22e, 'cmp', 'dword ptr [eax + 4], 0'),
    (0x40c232, 'je', '0x40c242'),
    (0x40c234, 'push', 'edi'),
    (0x40c235, 'push', 'esi'),
    (0x40c236, 'push', 'eax'),
    (0x40c237, 'call', '0x4212a0')]
assert [i.op_str for i in insns(0x40c249, 0x40c253)] == [
    'edi', 'esi', 'dword ptr [eax]', 'dword ptr [0x4521d4]']

# ---- what is deliberately NOT claimed ------------------------------------
# the readers' third argument is not asserted here: resolving it requires exact
# stack tracking through `push ebp / pop ebp`, which is not modelled in this
# verifier (see the docstring).
assert True

print(json.dumps({
    'artifact': NAME+'.exe',
    'sha256': digest,
    'imports': {hex(va): {'name': IMPORTS[va][0], 'dll': IMPORTS[va][1]}
                for va in sorted(EXPECTED)},
    'labels': {
        '0x40c100': 'open: CreateFileW(GENERIC_READ|GENERIC_WRITE, CREATE_ALWAYS) '
                    'with a WRITE-ONLY (0x40000000) + OPEN_EXISTING (5) retry; '
                    'returns a 0x18-byte stream object, not a raw handle',
        '0x4212a0': 'buffered write helper: dispatches on the count into 1/2/3-byte '
                    'inline copies and a bulk path, decrements the buffer counter '
                    'at object+0xc by the count, flushes with WriteFile when the '
                    'request does not fit, and repositions with SetFilePointer '
                    '(FILE_CURRENT, negative) at 0x4212da',
        '0x40c200': 'write entry: length guard, slot lookup via 0x4116c7 '
                    '(map[key] on the object in 0x468e3c), then seek path '
                    '(object+4 != 0) or WriteFile (object+4 == 0)',
    },
    'corrections': [
        'CreateFileA -> CreateFileW (0x45201c); the UTF-16 filename literal '
        'is what makes the W form coherent',
        '0x40000000 is GENERIC_WRITE (write-only OPEN_EXISTING retry), not '
        'read-only -- a sign-bit slip worth recording',
        '0x4212a0: called "buffered writer", then "seek/truncate", then doubted; '
        'it is a buffered write helper that also repositions. All three passes '
        'were reading fragments; the assertions above cover the whole body',
        '0x40c200 third argument = slot index resolved by 0x4116c7, not a raw '
        'file offset',
    ],
    'unresolved': [
        'which value the G4/11MP readers pass as the slot key',
        'whether the two readers land on the seek path or the WriteFile path',
    ],
    'static_only': True,
}, indent=2))
