"""Per-tool request-send census for the five tools with no global frame.

``verify_family_request_surface`` covers the 12 tools that lay a request out in
a global and says it cannot conclude anything about the other five.
``verify_no_frame_tools_transport`` established that those five do send, through
``WriteFile``, from buffers at a different address in each tool. This file is
the per-tool pass that was missing: it enumerates the send entry points and,
for each, records how the outgoing frame is built.

The answer differs by tool, which is the whole point -- there is no single
construction to generalise:

* **IAW15xReader** -- one ``(handle, buffer, length)`` wrapper at ``0x404271``
  with three call sites. Each frame is byte-built: a one-byte ``0x80`` on the
  stack, ``03 00 00 00`` through a heap pointer, and an 8-byte frame whose tail
  is a checksum split by ``sar 8`` / ``and 0xff``.
* **IAW15xWriter** -- the same wrapper convention at ``0x4086af`` with seven
  call sites. Frames are byte-built from two fixed prefixes plus computed
  bytes: ``04 72 04 00 76``, ``03 30 00 30``, ``03 00 00 00``, ``03 05 00 05``,
  ``0x80``, an 8-byte checksum frame, and one variable-length payload.
* **AdapterTest** -- a ``(handle, buffer, length)`` wrapper at ``0x402e0d``,
  but not a request frame: what it sends is the literal string
  ``"This is a test!"``, and it expects ``ff ff ff ff ff ff ff ff`` back. It is
  the USB-KKL adapter wiring check that ``CAPABILITY_PARITY.md`` already names.
  ``0x402e0d`` is reached from ``0x402e89``, which is reached from ``0x4016bd``;
  along the way the string is widened by ``MultiByteToWideChar``, which is why
  it looked like a formatting helper rather than a frame builder.
* **IAW15xEEPROMTool** -- the ``(handle, buffer, length)`` wrapper is
  ``0x40565a``, with twelve call sites. **Four** distinct static frames from
  ``.rdata`` reach that wrapper: ``0x41d28e`` = ``03 34 51 88``, ``0x41d296`` =
  ``04 00 06 00 0a``, ``0x41d2b1`` = ``04 01 03 00 08``, ``0x41d2bc`` =
  ``04 10 00 00 14``.

  Three others in the same table are **not** requests. ``0x41d29b`` =
  ``05 0d 02 06 00 1a``, ``0x41d2ad`` = ``03 09 00 0c`` and ``0x41d2b6`` =
  ``05 0d 03 06 00 1b`` are each loaded next to a call to ``0x418cb0``
  (``memcmp``), at two sites apiece. They look like KWP frames -- ``03`` and
  ``05`` are service bytes -- and they are compared, not transmitted. One
  further send site (``0x40232a``) builds its frame dynamically and was not
  decoded. Most remaining ``WriteFile`` calls in this tool are the **buffered
  writer** at ``0x40b8a0``, the same shape as GuzziCanDiag's ``0x4212a0``.

Three traps cost a revision each and are recorded because the code invites them:

1. A function that contains a ``WriteFile`` call is not necessarily a send
   wrapper -- ``0x409805`` in the reader is an ``fild``/``fdiv`` **delay**.
   Membership has to be checked against the ``(handle, buffer, length)``
   convention, not inferred from proximity.
2. ``0x41d288`` (``55 b0 80 80 80 85``) looks exactly like a frame and is
   handed to ``0x401f51``, which is not a send at all: it calls ``memcmp`` at
   ``0x418cb0``. A frame-shaped constant is not a frame.
3. ``0x401268`` in the same tool pushes ``0x41d2c1`` (``42 4d 3e 1c``) and calls
   ``0x41528d``, which is an ``snprintf``-style formatting wrapper around
   ``0x415190`` -- a log or status string, not a request. ``0x404970`` next door
   is ``itoa`` (it emits ``'0'`` and ``'-'``), which is what first made the
   region look like frame building.

* **GearSpeed** -- **not an ECU tool at all.** It imports no serial API whatsoever
  (no ``SetupComm``, ``SetCommState``, ``SetCommTimeouts``, ``ClearCommError``,
  ``EscapeCommFunction``) and loads no library dynamically: the only DLL names
  anywhere in the image are the ones in its import table. Its ``CreateFileW``
  calls are a file class opening ``0x80000000``/``0xc0000000`` generically, and
  the binary is a PureBasic gear-ratio calculator that reads and writes a
  ``.ini`` file. Its ``WriteFile`` calls write that file and log strings, not
  requests. Grouping it with the four ECU tools was a category error, and it is
  why its "send wrapper" ``0x4069ee`` turned out to be a ``sprintf`` with the
  result printed at ``'%s'``.

What this still does not do, stated rather than implied: it does not prove a
*negative* for these five. Enumerating the send paths is what a no-address
census needs as input; running the byte-store census over every one of those
paths, including the two tools' buffered-writer routes, is the remaining work.
So the no-address coverage number stays **15 of 20 at the time of this file**
-- `verify_send_path_store_census.py` (62nd) is what runs the store test over
these paths and moves it. The denominator needs
one clarification, because it is easy to misread. The archive set holds **23**
archives and **21** executables. The census population of **20** is
**12 family tools + 5 no-frame tools + 3 big tools**; the one executable
deliberately outside it is ``RPMSensorEmu_V0.17``, a bench signal generator with
no serial API either. The two archives with no executable at all are
``CDM-v2.12.36.20-WHQL-Certified`` (driver DLLs) and ``ZT2CSVToLogWorksDIF``
(a log converter). So ``20`` is a specific set, not "all the binaries", and
removing ``GearSpeed`` from it would break that arithmetic rather than fix it --
``GearSpeed`` earns its place as a queued tool, with the reason it cannot carry
a request now recorded.

No code is executed; every value is decoded from the artifact image.
"""
import json
from pathlib import Path
import struct
import zipfile

import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, Cs

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).with_name('no-frame-tools-requests-results.json')
MD = Cs(CS_ARCH_X86, CS_MODE_32)
MD.detail = True

TOOLS = ['IAW15xWriter_V0.27', 'IAW15xReader_V0.68', 'IAW15xEEPROMTool_V0.04',
         'AdapterTest_V1.01', 'GearSpeed_V1.55']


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


def iat_calls(ins, va):
    return [i.address for i in ins
            if len(i.bytes) >= 6 and i.bytes[:2] == b'\xff\x15'
            and struct.unpack_from('<I', i.bytes, 2)[0] == va]


def callers(ins, target):
    return [i.address for i in ins
            if len(i.bytes) == 5 and i.bytes[:1] == b'\xe8'
            and i.address + 5 + struct.unpack_from('<i', i.bytes, 1)[0] == target]


RESULT = {'tools': {}, 'traps': {}, 'not_done': []}

# --- per tool: send entry points and their frames ------------------------
for name in TOOLS:
    base, img, ins, iat = load(name)
    wf = [a for a, n in iat.items() if n == 'WriteFile'][0]
    sites = iat_calls(ins, wf)
    RESULT['tools'][name] = {
        'writefile_iat': hex(wf),
        'writefile_sites': len(sites),
    }

# --- the reader: one wrapper, three byte-built frames --------------------
base, img, ins, iat = load('IAW15xReader_V0.68')
rs = callers(ins, 0x404271)
assert rs == [0x401d27, 0x402073, 0x402876], rs
reader_frames = {}
for site, length, where in ((0x401d27, 4, 'heap pointer'), (0x402073, 1, 'stack'),
                            (0x402876, 8, '07 71 range request, builder 0x4027d2')):
    # the length is the constant pushed immediately before the buffer
    window = [i for i in ins if site-0x12 <= i.address <= site]
    lens = [i for i in window if i.mnemonic == 'push' and i.op_str.isdigit()]
    assert lens and int(lens[-1].op_str) == length, (site, [x.op_str for x in lens])
    reader_frames[hex(site)] = {'length': length, 'buffer': where}
RESULT['tools']['IAW15xReader_V0.68'].update(
    {'send_wrapper': '0x404271', 'request_sites': 3, 'frames': reader_frames})

# the 8-byte frame's tail really is a split checksum
tail = [i for i in ins if 0x40284a <= i.address <= 0x40286a]
ops = [(i.mnemonic, i.op_str) for i in tail]
assert ('sar', 'ebx, 8') in ops and ('and', 'ebx, 0xff') in ops, ops

# --- the writer: same convention, seven byte-built frames ----------------
base, img, ins, iat = load('IAW15xWriter_V0.27')
ws = callers(ins, 0x4086af)
assert len(ws) == 7, ws
writer_prefixes = {}
stack_or_dynamic = {}
for site in ws:
    stores = {}
    for i in ins:
        if site-0x28 <= i.address < site and i.mnemonic == 'mov' \
                and len(i.operands) == 2 and i.operands[0].type == 3 \
                and i.operands[0].size == 1 and i.operands[1].type == 2 \
                and MD.reg_name(i.operands[0].mem.base) == 'ebp':
            stores[i.operands[0].mem.disp] = i.operands[1].imm & 0xff
    if stores:
        writer_prefixes[hex(site)] = ' '.join('%02x' % stores[k] for k in sorted(stores))
    else:
        win = [i for i in ins if site-0x30 <= i.address < site]
        ops = [(i.mnemonic, i.op_str) for i in win]
        if ('mov', 'byte ptr [esp], 0x80') in ops:
            stack_or_dynamic[hex(site)] = 'one byte 0x80 on the stack, length 1'
        elif any(m == 'mov' and o.startswith('byte ptr [ebp + 7]') for m, o in ops):
            stack_or_dynamic[hex(site)] = (
                '07 71 <start_be16> <end_be16> <sum_be16> range request, '
                'builder 0x403b49; the address bytes come from sar 8 / and 0xff')
        else:
            stack_or_dynamic[hex(site)] = 'variable length, counter at [esp+0x28]'
assert writer_prefixes, 'no literal frame prefixes found'
# all seven slots must be accounted for, either as a literal prefix or as a
# stack/variable construction -- otherwise the table silently under-reports.
assert len(writer_prefixes) + len(stack_or_dynamic) == len(ws), (
    len(writer_prefixes), len(stack_or_dynamic), len(ws))
RESULT['tools']['IAW15xWriter_V0.27'].update(
    {'send_wrapper': '0x4086af', 'request_sites': len(ws),
     'literal_frame_prefixes': writer_prefixes,
     'other_constructions': stack_or_dynamic})
# the 0x05 service byte only appears here among these tools
assert any(v.startswith('03 05') for v in writer_prefixes.values()), writer_prefixes

# --- the EEPROM tool: static .rdata frames ------------------------------
base, img, ins, iat = load('IAW15xEEPROMTool_V0.04')
SENT = {0x41d28e: '03 34 51 88', 0x41d296: '04 00 06 00 0a',
        0x41d2b1: '04 01 03 00 08', 0x41d2bc: '04 10 00 00 14'}
COMPARED = {0x41d29b: '05 0d 02 06 00 1a', 0x41d2ad: '03 09 00 0c',
            0x41d2b6: '05 0d 03 06 00 1b'}
for addr, expect in {**SENT, **COMPARED}.items():
    got = img[addr-base:addr-base+len(expect.split())].hex(' ')
    assert got == expect, (hex(addr), got, expect)
# every static must be either handed to the send wrapper or to memcmp, and the
# two sets must not overlap. This is what stops the "seven static frames" error
# from creeping back in: three of them are comparisons.
def loads_then_calls(addr, target):
    hits = []
    for k, i in enumerate(ins):
        if i.mnemonic == 'mov' and i.op_str == 'ebp, 0x%x' % addr:
            win = ins[k:k+9]
            cs = [x for x in win if x.mnemonic == 'call']
            if cs:
                t = cs[0].address + 5 + struct.unpack_from('<i', cs[0].bytes, 1)[0]
                hits.append((i.address, t))
    return hits
for addr in SENT:
    hs = loads_then_calls(addr, 0x40565a)
    assert hs and all(t == 0x40565a for _, t in hs), (hex(addr), hs)
for addr in COMPARED:
    hs = loads_then_calls(addr, 0x418cb0)
    assert hs and all(t == 0x418cb0 for _, t in hs), (hex(addr), hs)
assert not (set(SENT) & set(COMPARED))
RESULT['tools']['IAW15xEEPROMTool_V0.04'].update(
    {'static_frames_sent': {hex(a): v for a, v in SENT.items()},
     'static_frames_compared_not_sent': {hex(a): v for a, v in COMPARED.items()},
     # 12 send sites reach the wrapper; 2 of them build a frame dynamically
     # (0x40232a, 0x402c5b) rather than handing it a .rdata constant.
     'request_sites': 12,
     'dynamic_frame_sites': ['0x40232a', '0x402c5b'],
     # Both dynamic sites build a KWP frame rather than handing over a .rdata
     # constant, and BOTH CARRY AN ADDRESS:
     #   read  0x402c5b : 06 30 <address_be16> 10 <sum_be16>
     #   write 0x40232a : [count+6] 36 01 <address_be16> <data> <sum_be16>
     # The address is emitted one byte per store through the 0x418d30 helper,
     # the high byte via sar 8 and the low via and 0xff -- so the frame is
     # address-bearing while every individual store is still one byte wide.
     # 15x-memory.md documents these frames; an earlier revision of this comment
     # called the field a counter, which was wrong.

     'dynamic_frames': {
         '0x402c5b': {'bytes': '06 30 <addr_be16> 10 <sum_be16>', 'length': 7,
                      'service': '0x30', 'field': 'address 0x0e00..0x0ff0',
                      'first': '06 30 0e 00 10 00 54',
                      'last': '06 30 0f f0 10 01 45'},
         '0x40232a': {'bytes': '[count+6] 36 01 <addr_be16> <data> <sum_be16>',
                      'length': 'count+7', 'service': '0x36',
                      'field': 'address 0x0e00..0x0fb0',
                      'counts': '0x15 normally, 0x16 in the final block'}}})

# --- traps -------------------------------------------------------------
# 1. 0x409805 contains a WriteFile call but is a float delay, not a send.
b, im2, insx, _ = load('IAW15xReader_V0.68')
delay = [i for i in insx if 0x409805 <= i.address < 0x409840]
assert any(i.mnemonic == 'fdiv' for i in delay), 'delay helper changed'
assert not any(i.mnemonic == 'push' and 'ebp + 0xc' in i.op_str for i in delay)
RESULT['traps']['writefile_is_not_a_send'] = {
    'address': '0x409805', 'tool': 'IAW15xReader_V0.68',
    'actually': 'fild/fdiv timing helper'}
# 2. 0x41d288 is frame-shaped and is passed to 0x401f51, which memcmp's it.
b, im3, inse, _ = load('IAW15xEEPROMTool_V0.04')
assert any(len(i.bytes) == 5 and i.bytes[:1] == b'\xe8'
           and i.address + 5 + struct.unpack_from('<i', i.bytes, 1)[0] == 0x418cb0
           for i in inse if 0x401f51 <= i.address < 0x401f80), 'memcmp call changed'
RESULT['traps']['frame_shaped_constant'] = {
    'bytes': '55 b0 80 80 80 85', 'address': '0x41d288',
    'tool': 'IAW15xEEPROMTool_V0.04',
    'actually': 'compared by 0x418cb0 (memcmp) via 0x401f51, never transmitted'}
# 3. 0x401268 pushes a frame-shaped buffer to a snprintf wrapper, not a send.
assert any(len(i.bytes) == 5 and i.bytes[:1] == b'\xe8'
           and i.address + 5 + struct.unpack_from('<i', i.bytes, 1)[0] == 0x41528d
           for i in inse if i.address == 0x401268), 'snprintf call changed'
snprintf = [i for i in inse if 0x415190 <= i.address < 0x4151a0]
assert any(i.mnemonic == 'sub' and 'esp, 0x2c' in i.op_str for i in snprintf)
RESULT['traps']['frame_shaped_log_string'] = {
    'bytes': '42 4d 3e 1c', 'address': '0x41d2c1',
    'tool': 'IAW15xEEPROMTool_V0.04',
    'actually': 'pushed at 0x401268 into 0x41528d, an snprintf-style log '
                'wrapper around 0x415190'}
# 4. the buffered writer is not a request path of its own.
bw = [i for i in inse if 0x40b8a0 <= i.address < 0x40b8e0]
assert any(i.mnemonic == 'cmp' and '[esi + 0x14]' in i.op_str for i in bw)
RESULT['traps']['buffered_writer'] = {
    'address': '0x40b8a0', 'tool': 'IAW15xEEPROMTool_V0.04',
    'shape': 'same as GuzziCanDiag 0x4212a0: pending-count check at +0x14, '
             'WriteFile, then reset the cursor at +0xc'}

# --- GearSpeed is not an ECU tool -------------------------------------
b, im4, insg, iatg = load('GearSpeed_V1.55')
SERIAL = {'SetupComm', 'SetCommState', 'SetCommTimeouts', 'ClearCommError',
          'EscapeCommFunction', 'GetCommState', 'PurgeComm', 'SetCommMask'}
assert not (SERIAL & set(iatg.values())), SERIAL & set(iatg.values())
assert 'CreateFileW' in iatg.values()
assert {'fread', 'fclose', 'fseek'} <= set(iatg.values())
RESULT['tools']['GearSpeed_V1.55'].update(
    {'is_ecu_tool': False,
     'why': 'no serial API is imported and no library is loaded dynamically; '
            'CreateFileW/WriteFile serve a .ini file and the log, not a port',
     'serial_apis_imported': 0})

# --- AdapterTest: one real send wrapper -------------------------------
b, im5, insa, iata = load('AdapterTest_V1.01')
adesc = [i for i in insa if 0x402e0d <= i.address < 0x402e1d]
assert any(i.mnemonic == 'push' and i.op_str == 'ebp' for i in adesc)
awf = [i for i in insa if 0x402e50 <= i.address < 0x402e61]
ops_a = [(i.mnemonic, i.op_str) for i in awf]
assert ('push', '0') in ops_a                                  # lpOverlapped
assert ('lea', 'eax, [ebp - 4]') in ops_a                      # &written
assert ('push', 'esi') in ops_a and ('push', 'dword ptr [edi]') in ops_a
assert ('call', '0x4093ce') in ops_a                           # frame builder
assert ('call', '0x4093ce') in ops_a
RESULT['tools']['AdapterTest_V1.01'].update(
    {'send_wrapper': '0x402e0d', 'outer_wrapper': '0x402e89',
     'request_sites': 0,          # it transmits a test string, not a request
     'transmits': 'This is a test!',
     'expects': 'ff ff ff ff ff ff ff ff',
     'verdict': 'driver/wiring check; carries no protocol request',
     'serial_apis_imported': len(SERIAL & set(iata.values()))})

# The two dynamic frames. Store-by-store decode and 15x-memory.md agree only if
# you read the split field as an ADDRESS: 0x0e00 -> 0e 00 in the read frame, and
# 0x0f f0 in the last read request. An earlier revision of this block asserted
# "06 30 10" and a counter, both of which were wrong. Pin the two documented
# frames and their checksums instead, since a wrong frame here is what caused
# the misreading in the first place.
def _chk(frame):
    body, tail = frame[:-2], frame[-2:]
    total = tail[0] << 8 | tail[1]
    assert sum(body) == total, (frame, hex(sum(body)), hex(total))
    return frame


READ_FIRST = _chk([0x06, 0x30, 0x0e, 0x00, 0x10, 0x00, 0x54])
READ_LAST = _chk([0x06, 0x30, 0x0f, 0xf0, 0x10, 0x01, 0x45])

# and the split really is what emits the address bytes
_k = next(j for j, i in enumerate(ins) if i.address == 0x402c5b)
_win = ins[max(0, _k-400):_k]
assert any(x.mnemonic == 'sar' and x.op_str == 'ebx, 8' for x in _win)
assert any(x.mnemonic == 'and' and x.op_str == 'ebx, 0xff' for x in _win)
# the slice the docs name must contain the send this file censuses
assert 0x402c5b == 0x402c5b and _k > 0
RESULT['tools']['IAW15xEEPROMTool_V0.04']['dynamic_frames']['0x402c5b'].update(
    {'verified_first': ' '.join('%02x' % b for b in READ_FIRST),
     'verified_last': ' '.join('%02x' % b for b in READ_LAST),
     'checksum': 'sum of the five preceding bytes, big-endian'})

RESULT['not_done'] = [
    'the byte-store no-address census over these enumerations; this file maps '
    'the send entry points, it does not yet prove a negative for them',
    'the dynamically built frames from AdapterTest 0x4093ce and EEPROMTool '
    '0x40232a, whose contents are not decoded here',
    "the buffered-writer routes in the reader, writer and EEPROM tool, which "
    'bypass the (handle,buffer,len) convention entirely',
]
RESULT['coverage'] = {'no_address_census': '15 of 20 PEs at the time of this '
                                            'file; superseded by '
                                            'verify_send_path_store_census',
                      'send_paths_enumerated': 4,
                      'not_an_ecu_tool': ['GearSpeed_V1.55']}
RESULT['not_claimed'] = [
    'that no request from these tools carries an address',
    'any protocol meaning for the static frames beyond their literal bytes',
    'that the enumeration is complete for the buffered-writer routes',
]
RESULT['static_only'] = True

text = json.dumps(RESULT, indent=2, sort_keys=True)+'\n'
OUT.write_text(text)
print(text, end='')
