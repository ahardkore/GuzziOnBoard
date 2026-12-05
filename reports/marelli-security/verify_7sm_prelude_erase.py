"""Offline 7SM prelude/erase builders. STOP before transmit; no ECU/OS calls.
Usage: python verify_7sm_prelude_erase.py /path/to/GuzziOnBoard
ASCII tail cases only. WideCharToMultiByte is explicitly replaced by ASCII
semantics, not a validation of locale-dependent/non-ASCII Windows conversion.
"""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile
import pefile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32, UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ESP, UC_X86_REG_EIP, UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX

name = 'IAW7SMWriter_V0.08'
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools'/f'{name}.zip') as z:
    data = z.read(name+'.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == 'e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249'
pe = pefile.PE(data=data)
wc_iat = next(sym.address for dll in pe.DIRECTORY_ENTRY_IMPORT for sym in dll.imports
              if sym.name == b'WideCharToMultiByte')
results = []
for label, tail in [('prelude', None), ('null_tail', None), ('empty_tail', ''),
                    ('one_char', 'A'), ('six_chars', 'ABC123'),
                    ('over_six', 'ABC123XYZ'), ('ascii_space', ' A B C D '), ('status_erase', None), ('status_program', None)]:
    u = Uc(UC_ARCH_X86, UC_MODE_32)
    u.mem_map(0x400000, (pe.OPTIONAL_HEADER.SizeOfImage+4095)&~4095)
    u.mem_write(0x400000, pe.get_memory_mapped_image())
    u.mem_map(0x1000000, 0x200000)
    # Redirect only the conversion import to an explicit local stub.
    u.mem_write(wc_iat, struct.pack('<I', 0x100f000))
    string, temporary = 0x1001000, 0x1002000
    if tail is not None:
        u.mem_write(string, tail.encode('utf-16le')+b'\0\0')
    observed, conversions = [], []

    def wide(ptr):
        if not ptr:
            return ''
        out = bytearray()
        for i in range(128):
            pair = bytes(u.mem_read(ptr+2*i, 2))
            if pair == b'\0\0':
                return out.decode('utf-16le')
            out.extend(pair)
        raise AssertionError('unterminated test string')

    def hook(uc, address, size, user):
        stack = uc.reg_read(UC_X86_REG_ESP)
        if address == 0x403fdd:
            pointer, length = struct.unpack('<II', uc.mem_read(stack+12, 8))
            observed.append(bytes(uc.mem_read(pointer, length)))
            uc.emu_stop()
            return
        hooks = {0x427f80: 0, 0x408000: 0, 0x4270c0: 3,
                 0x427de0: 0, 0x4266b0: 3, 0x427e20: 2, 0x100f000: 8}
        if address not in hooks:
            return
        count = hooks[address]
        words = struct.unpack('<'+'I'*(count+1), uc.mem_read(stack, 4*(count+1)))
        ret, args = words[0], words[1:]
        if address == 0x408000:
            uc.mem_write(uc.reg_read(UC_X86_REG_ECX), struct.pack('<I', uc.reg_read(UC_X86_REG_EDX)))
        elif address == 0x4270c0:
            source, dest, length = args
            uc.mem_write(dest, bytes(uc.mem_read(source, length)))
        elif address == 0x427de0:
            uc.reg_write(UC_X86_REG_EAX, 0)
        elif address == 0x4266b0:
            pointer, limit, marker = args
            assert limit == 6
            uc.mem_write(temporary, wide(pointer)[:limit].encode('utf-16le')+b'\0\0')
            uc.reg_write(UC_X86_REG_EAX, temporary)
        elif address == 0x427e20:
            outref, marker = args
            uc.mem_write(outref, struct.pack('<I', temporary))
        elif address == 0x100f000:
            codepage, flags, src, nchars, dest, capacity, default, used = args
            assert (codepage, flags, default, used) == (0, 0, 0, 0)
            text = wide(src)
            raw = text.encode('ascii')
            if nchars == 0xffffffff:
                raw += b'\0'
            else:
                raw = raw[:nchars]
            if dest:
                assert capacity >= len(raw)
                uc.mem_write(dest, raw)
            conversions.append({'source': text, 'nchars': nchars, 'output_length': len(raw)})
            uc.reg_write(UC_X86_REG_EAX, len(raw))
        uc.reg_write(UC_X86_REG_ESP, stack+4*len(words))
        uc.reg_write(UC_X86_REG_EIP, ret)

    u.hook_add(UC_HOOK_CODE, hook)
    sp = 0x11ff000
    entry = 0x403615 if label.startswith('status_') else (0x404820 if label == 'prelude' else 0x404dc4)
    args = ([0x123, 0xc4 if label == 'status_erase' else 0xc5] if label.startswith('status_') else ([0x123] if label == 'prelude' else [0x123, 0x6000, 0xaffff, string if tail is not None else 0]))
    u.mem_write(sp, struct.pack('<'+'I'*(len(args)+1), 0x11fff00, *args))
    u.reg_write(UC_X86_REG_ESP, sp)
    u.emu_start(entry, 0x11fff00, count=100000)
    expected = (bytes((0x33, 0xc4 if label == 'status_erase' else 0xc5)) if label.startswith('status_') else (bytes.fromhex('36da677839f65b1594') if label == 'prelude' else bytes.fromhex('31c40060000affff')+(tail or '')[:6].encode('ascii')))
    assert observed == [expected], (label, observed, expected)
    results.append({'case': label, 'entry_va': hex(entry), 'synthetic_tail': tail,
                    'observed_payload': expected.hex(), 'conversion_stub_calls': conversions, 'matches': True})
print(json.dumps({'artifact': name+'.exe', 'sha256': digest,
                  'stop_before_transmit_va': '0x403fdd', 'synthetic_only': True,
                  'hooks': {'0x427f80': 'runtime prologue', '0x408000': 'local string reference assignment',
                            '0x4270c0': 'byte copy', '0x427de0': 'temporary arena marker',
                            '0x4266b0': 'UTF16 substring at most six code units (ASCII tests)',
                            '0x427e20': 'temporary string assignment', hex(wc_iat): 'WideCharToMultiByte ASCII-only stub'},
                  'results': results}, indent=2))
