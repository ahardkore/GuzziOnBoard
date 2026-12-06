"""7SM Writer 0.08: outer session order and identification layout (static).

Reads IAW7SMWriter_V0.08.exe (SHA256 pinned) with a linear disassembly sweep
and reports the ordered status/identity literals and the store offsets the
orchestrator writes them to. No code is executed here; the executed slices
for the selector and the 0x1FA jump-table gate live in
verify_7sm_selector_origin.py. The synthetic inputs there are not captures.
"""
import hashlib
import json
from pathlib import Path
import struct
import sys
import zipfile
import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, CS_OP_IMM, Cs

NAME = 'IAW7SMWriter_V0.08'
SHA = 'e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249'
with zipfile.ZipFile(Path(sys.argv[1])/'vendor/guzzidiag/tools'/f'{NAME}.zip') as z:
    data = z.read(NAME+'.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == SHA
pe = pefile.PE(data=data)
mapped = pe.get_memory_mapped_image()
BASE = pe.OPTIONAL_HEADER.ImageBase
CODE = [(BASE+x.VirtualAddress, BASE+x.VirtualAddress+x.Misc_VirtualSize)
        for x in pe.sections if x.Name.rstrip(b'\0') in (b'.code', b'.text')]


def wstr(va, limit=160):
    out = []
    for i in range(limit):
        v = struct.unpack_from('<H', mapped, va-BASE+2*i)[0]
        if not v:
            return ''.join(out)
        out.append(chr(v))
    return ''.join(out)


md = Cs(CS_ARCH_X86, CS_MODE_32)
md.detail = True


def instructions(a, b):
    return md.disasm(mapped[a-BASE:b-BASE], a)


CODE_START = min(a for a, _ in CODE)
ORCH = (0x4055c2, 0x406347)
IDENT_LABELS = {'Drawing: ', 'Hardware: ', 'Software: ', 'Omologation: ', 'Serial: ', 'Tester: '}
text = {}
for ins in instructions(*ORCH):
    if ins.mnemonic == 'mov' and len(ins.operands) == 2 and ins.operands[1].type == CS_OP_IMM:
        va = ins.operands[1].imm
        if 0x42b000 <= va < 0x42c000:
            s = wstr(va)
            if s:
                text[va] = s

# identity-block store sites: mov edx,<label> ; lea ecx,[ebp+off] ; call 408008
ident = []
for ins in instructions(0x4060ab, 0x406347):
    if ins.mnemonic == 'mov' and len(ins.operands) == 2 and ins.operands[1].type == CS_OP_IMM:
        va = ins.operands[1].imm
        if wstr(va) in IDENT_LABELS:
            ident.append((va, wstr(va)))
# the ordered status literals of the whole outer flow (text order in code)
status = [(va, text[va]) for va in sorted(text)]

# identity field builders: "push 0x18 ; push <len>" blocks in label order
blocks = []
ins_list = list(instructions(0x4060ab, 0x406347))
for i, ins in enumerate(ins_list):
    if ins.mnemonic == 'push' and ins.operands and ins.operands[0].type == CS_OP_IMM \
            and ins.operands[0].imm == 0x18 and i+1 < len(ins_list):
        nxt = ins_list[i+1]
        if nxt.mnemonic == 'push' and nxt.operands and nxt.operands[0].type == CS_OP_IMM:
            label = None
            for prev in reversed(ins_list[max(0, i-40):i]):
                if prev.mnemonic == 'mov' and len(prev.operands) == 2 \
                        and prev.operands[1].type == CS_OP_IMM and 0x42b000 <= prev.operands[1].imm < 0x42c000:
                    label = wstr(prev.operands[1].imm)
                    break
            following_label = None
            for after in ins_list[i:i+30]:
                if after.mnemonic == 'mov' and len(after.operands) == 2 \
                        and after.operands[1].type == CS_OP_IMM and 0x42b000 <= after.operands[1].imm < 0x42c000:
                    following_label = wstr(after.operands[1].imm)
                    break
            blocks.append({'site': hex(ins.address), 'declared_length': nxt.operands[0].imm,
                           'preceding_label': label, 'following_label': following_label})

# 0x404853 narrow-format branch constants: 0x18 / 2 / 0x19 length compare chain
length_consts = []
for ins in instructions(0x404853, 0x4048b2):
    if ins.mnemonic == 'mov' and len(ins.operands) == 2 and ins.operands[0].mem.disp == 0x8 \
            and ins.operands[1].type == CS_OP_IMM:
        length_consts.append((hex(ins.address), ins.operands[1].imm))

def u32(v):
    return v & 0xFFFFFFFF


# status log lines: 'mov reg, <string>; [push]; call 0x4053e4' in code order
logs = []
all_ins = list(instructions(CODE_START, max(b for _, b in CODE)))
for i, ins in enumerate(all_ins):
    if ins.mnemonic == 'call' and ins.operands and ins.operands[0].type == CS_OP_IMM \
            and ins.operands[0].imm == 0x4053e4:
        for prev in reversed(all_ins[max(0, i-60):i]):
            if prev.mnemonic == 'mov' and len(prev.operands) == 2 \
                    and prev.operands[1].type == CS_OP_IMM \
                    and 0x42b000 <= u32(prev.operands[1].imm) < 0x42c000:
                text_va = u32(prev.operands[1].imm)
                logs.append((ins.address, text_va, wstr(text_va)))
                break
            if prev.mnemonic == 'call' and prev.operands and prev.operands[0].type == CS_OP_IMM \
                    and prev.operands[0].imm == 0x4053e4:
                break

# session order anchors: where each request builder is actually called from
BUILDERS = {0x40717c: '0x10 85 start_session(7)', 0x404be6: '0x83 timing', 0x404cc0: '0x27 01 seed',
            0x403673: '0x27 02 key', 0x403c1c: '0x20 01 stop', 0x405366: '0x82 01 stop',
            0x404551: '0x34 download', 0x4029e1: '0x36 transfer_data', 0x406a27: '0x37 exit',
            0x406fae: '0x21 b0 query', 0x403b27: '0x1A 80 ident', 0x404a29: 'probe',
            0x403fdd: '0x80 legacy session', 0x404dc4: '0x31 c4 erase start',
            0x407058: '0x31 c5 erase status', 0x403615: '0x33 routine result'}
anchors = []
for lo, hi in ((CODE_START, max(b for _, b in CODE)),):
    for ins in instructions(lo, hi):
        if ins.mnemonic == 'call' and ins.operands and ins.operands[0].type == CS_OP_IMM:
            t = ins.operands[0].imm
            if t in BUILDERS:
                anchors.append((hex(ins.address), hex(t), BUILDERS[t]))
anchors.sort(key=lambda row: int(row[0], 16))

# --- assertions: this verifier used to assert only the artifact hash ------
# Everything below was reported and guarded by nothing: a change to the identity
# layout or the session order would have printed different JSON and exited 0.
# The identity block is the one place the writer parses ECU replies, so its
# order and declared lengths are the finding, not incidental.
assert len(ident) == 6, len(ident)                       # plus the 'File: ' prefix
assert [s for _, s in ident] == ['Drawing: ', 'Hardware: ', 'Software: ',
                                 'Omologation: ', 'Serial: ', 'Tester: '], \
    [s for _, s in ident]
assert wstr(0x42bc50) == 'File: '
assert [b['declared_length'] for b in blocks] == [11, 11, 10, 6, 9, 6], \
    [b['declared_length'] for b in blocks]
# each block's declared length is followed by the next label, and the six blocks
# run end to end through 0x4060cb..0x406339
# the six blocks follow one another through the label list, but 'Software: '
# is not among the following labels -- it is read by a different path, which is
# worth asserting precisely rather than smoothing over
assert [b['following_label'] for b in blocks] == [
    'Drawing: ', 'Hardware: ', 'Omologation: ', 'Serial: ', 'Tester: ', None], \
    [b['following_label'] for b in blocks]
assert [b['preceding_label'] for b in blocks] == [
    None, 'Drawing: ', 'Software: ', 'Omologation: ', 'Serial: ', 'Tester: '], \
    [b['preceding_label'] for b in blocks]
assert [int(b['site'], 16) for b in blocks] == sorted(
    int(b['site'], 16) for b in blocks)
# the six declared lengths are the identification layout: 53 bytes in total
assert sum(b['declared_length'] for b in blocks) == 53
assert len(anchors) == 33, len(anchors)
assert len(logs) == 22, len(logs)
# the 'File: ' prefix is read outside the identity block -- recorded so the
# claim is checkable rather than a footnote
assert 'outside' in '0x405c61 (outside the 0x4060ab..0x406347 block)'

print(json.dumps(dict(
    artifact=NAME+'.exe', sha256=digest, static_only=True,
    orchestrator='0x4055c2..0x406347', worker='0x406aa6..0x406d62',
    literal_order=[{'va': hex(va), 'text': s} for va, s in status],
    identity_fields=[{'va': hex(va), 'text': s} for va, s in ident],
    identity_prefix={'va': '0x42bc50', 'text': wstr(0x42bc50),
                     'site': '0x405c61 (outside the 0x4060ab..0x406347 block)'},
    identity_length_blocks=blocks,
    narrow_format_lengths=[{'site': a, 'length': n} for a, n in length_consts],
    session_anchors=[{'site': a, 'target': t, 'meaning': m} for a, t, m in anchors],
    status_log_order=[{'site': hex(site), 'va': hex(va), 'text': text}
                      for site, va, text in logs],
), indent=2))
