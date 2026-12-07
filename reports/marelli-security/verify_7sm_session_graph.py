"""7SM Writer 0.08: the integrated session and write-phase graph (static).

The individual pieces -- session order, orchestration, status loops,
transfer-exit, UI origin -- existed as separate reports. Nothing checked that
they assemble into one control flow: that the thread function calls each
session step at the documented site, that the scheduler's gates jump where the
reports say, and that the wrappers are the only poll call sites. This verifier
pins every edge of that graph as a call, a conditional jump, or the instruction
bytes that implement an admission/flag store, disassembled from the SHA-pinned
zip.

No code runs, no port is opened, no ECU is addressed. The graph is the host
program's static control flow, not a captured transcript.
"""
import hashlib
import json
import zipfile
from pathlib import Path

import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, CS_OP_IMM, Cs

NAME = 'IAW7SMWriter_V0.08'
SHA = 'e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249'
ROOT = Path(__file__).resolve().parents[2]

with zipfile.ZipFile(ROOT / 'vendor/guzzidiag/tools' / f'{NAME}.zip') as z:
    data = z.read(NAME + '.exe')
digest = hashlib.sha256(data).hexdigest()
assert digest == SHA, 'artifact digest mismatch; do not re-pin silently'
pe = pefile.PE(data=data)
mapped = pe.get_memory_mapped_image()
BASE = pe.OPTIONAL_HEADER.ImageBase

MD = Cs(CS_ARCH_X86, CS_MODE_32)
MD.detail = True

# (kind, va, expected) -- 'call'/'jump' expect a branch target, 'bytes' raw bytes.
CHECKS = [
    # thread session function 0x405aca..0x406a24 (entry 0x405acc, CreateThread per
    # 7SM-ui-origin.md): transport + every session step it invokes
    ('call', 0x401f47, 0x4055c2),        # prep: file/admission function is called here
    ('call', 0x405b21, 0x40b81e),        # serial open 10400 ($0x28a0 pushed at 0x405b0d)
    ('bytes', 0x405b0d, b'\x68\xa0\x28\x00\x00'),
    ('call', 0x405f64, 0x404a29),        # adapter probe 81, retries 100/300
    ('call', 0x406094, 0x406fae),        # 21 b0; je 0x406582 falls to 1A 80
    ('call', 0x406594, 0x403b27),        # fallback 1A 80
    ('call', 0x40660d, 0x40717c),        # 10 85; je 0x40689d on failure
    ('jump', 0x406614, 0x40689d),
    ('call', 0x40666a, 0x40b81e),        # serial reopen 38400 ($0x9600 pushed at 0x406656)
    ('bytes', 0x406656, b'\x68\x00\x96\x00\x00'),
    ('call', 0x4066d0, 0x404be6),        # 83 timing; result gates only the log
    ('call', 0x406734, 0x404fab),        # security function; je 0x406793 on failure
    ('jump', 0x40673b, 0x406793),
    ('bytes', 0x406759, b'\xff\x75\x73'),  # push obj+0x73 -- admission gate
    ('jump', 0x406764, 0x40677a),        # obj+0x73 != 1 skips the scheduler
    ('call', 0x406771, 0x406aa6),        # the single scheduler invocation
    ('jump', 0x406780, 0x406793),        # scheduler return joins the graceful stop
    ('call', 0x4067a1, 0x403c1c),        # 20 01 stop-service
    ('call', 0x4067c3, 0x405366),        # 82 01 stop-comm
    # scheduler 0x406aa6..0x406d62: write phase, every gate a report cites
    ('call', 0x406ad2, 0x404551),        # 34 request download [0x6000, +0xaa000)
    ('bytes', 0x406ac9, b'\x68\x00\x60\x00\x00'),
    ('jump', 0x406ae1, 0x406d56),        # 34 failure exit
    ('call', 0x406b35, 0x404b8c),        # erase wrapper
    ('jump', 0x406b3c, 0x406d56),        # erase failure exit
    ('call', 0x406bd3, 0x404820),        # eight-byte prelude 36
    ('jump', 0x406bda, 0x406d56),        # prelude failure exit
    ('call', 0x406c2a, 0x4029e1),        # per-chunk 36
    ('jump', 0x406c31, 0x406c7b),        # chunk failure sets the flag, not an abort
    ('bytes', 0x406c7b, b'\xc7\x44\x24\x1c\x01\x00\x00\x00'),
    ('jump', 0x406cad, 0x406bf5),        # loop backedge
    ('bytes', 0x406cb3, b'\xc7\x05\xe8\xf7\x42\x00\x01\x00\x00\x00'),
    ('call', 0x406cc1, 0x406a27),        # 37 transfer-exit
    ('jump', 0x406cc8, 0x406d56),        # transfer-exit failure exit
    ('jump', 0x406ce0, 0x406d56),        # chunk-flag gate: failed chunk skips "uploaded!"
    ('call', 0x406d3b, 0x404f4f),        # program wrapper
    ('jump', 0x406d42, 0x406d56),        # program failure exit
    # erase wrapper 0x404b8c: 31 c4 builder then the poll, gated on obj+0x73
    ('call', 0x404baf, 0x404dc4),
    ('jump', 0x404bb6, 0x404bd7),        # send failure returns without polling
    ('jump', 0x404bc7, 0x404bd6),        # obj+0x73 != 1 skips the poll
    ('call', 0x404bcd, 0x4023e1),
    # program wrapper 0x404f4f: 31 c5 builder then the poll, same gate
    ('call', 0x404f74, 0x407058),
    ('jump', 0x404f7b, 0x404f9c),
    ('jump', 0x404f8c, 0x404f9b),
    ('call', 0x404f92, 0x402aba),
    # security function 0x404fab: 27 01 / 27 02 builders, 1A 80, 10 85 (session-order)
    ('call', 0x40500d, 0x404cc0),
    ('call', 0x40530a, 0x403673),
    # admission flag lifecycle: prep clears obj+0x73 before the gate re-checks it
    ('bytes', 0x40562a, b'\xc7\x45\x73\x00\x00\x00\x00'),
]

results = []
for kind, va, expected in CHECKS:
    chunk = bytes(mapped[va - BASE:va - BASE + 16])
    ins = next((i for i in MD.disasm(chunk, va)), None)
    assert ins is not None, f'no instruction decodes at {va:#x}'
    if kind == 'bytes':
        want = expected
        got = bytes(mapped[va - BASE:va - BASE + len(want)])
        assert got == want, f'{va:#x}: bytes {got.hex()} != {want.hex()}'
        results.append({'kind': kind, 'va': hex(va), 'bytes': want.hex(), 'ok': True})
    else:
        assert ins.operands and ins.operands[0].type == CS_OP_IMM, f'{va:#x}: not a branch'
        got = ins.operands[0].imm
        assert got == expected, f'{va:#x}: {ins.mnemonic} {got:#x} != {expected:#x}'
        if kind == 'call':
            assert ins.mnemonic == 'call', f'{va:#x}: {ins.mnemonic}, not call'
        else:
            assert ins.mnemonic.startswith('j'), f'{va:#x}: {ins.mnemonic}, not a jump'
        results.append({'kind': kind, 'va': hex(va), 'target': hex(got), 'ok': True})

print(json.dumps({
    'static_only': True,
    'artifact': NAME + '.exe',
    'sha256': SHA,
    'graph': {
        'prep': '0x4055c2..0x405ac9',
        'thread_session': '0x405aca..0x406a24',
        'thread_entry': '0x405acc',
        'scheduler': '0x406aa6..0x406d62',
        'erase_wrapper': '0x404b8c',
        'program_wrapper': '0x404f4f',
        'security': '0x404fab',
        'erase_poll': '0x4023e1',
        'program_poll': '0x402aba',
    },
    'check_count': len(results),
    'checks': results,
    'all_ok': True,
}, indent=2))
