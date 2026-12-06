"""Recover KWP2000 request-builder frames from the vendor tool PEs.

The GuzziDiag/IAWDiag family is built without relocations in code: every
call/jmp is an absolute 32-bit target inside the image. That makes a linear
sweep + call-target function map reliable, and it lets request builders be
recovered directly from immediate byte stores.

What this does (read-only, no execution):

* maps ``call``/``jmp`` immediates to functions;
* records every immediate byte store (``mov r/m8, imm8`` family) and
  immediate dword store, grouped by containing function;
* recognises request builders as functions whose immediate stores spell a
  KWP2000 service byte as the first byte, and reconstructs the request layout
  in the order the immediates are written;
* lists calls from each builder so the transmit helper can be identified by
  frequency.

Output is JSON on stdout. Nothing is uploaded or executed.
"""
from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict

import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, CS_OP_IMM, CS_OP_MEM, Cs

SERVICES = {
    0x10: 'start_session',
    0x14: 'clear_dtc',
    0x17: 'read_status',
    0x18: 'read_dtc_by_status',
    0x19: 'read_dtc',
    0x1A: 'read_ecu_id',
    0x20: 'stop_session',
    0x21: 'read_local_id',
    0x22: 'read_local_id_by_number',
    0x23: 'read_memory',
    0x27: 'security_access',
    0x28: 'communication_control',
    0x2E: 'write_local_id',
    0x2F: 'io_control_by_local_id',
    0x30: 'io_control',
    0x31: 'start_routine',
    0x33: 'routine_results',
    0x34: 'request_download',
    0x35: 'request_upload',
    0x36: 'transfer_data',
    0x37: 'transfer_exit',
    0x3B: 'write_memory',
    0x3E: 'tester_present',
    0x71: 'download_uploaded',
    0x72: 'upload_received',
    0x80: 'legacy_session',
    0x81: 'legacy_session',
    0x82: 'legacy_session',
    0x83: 'legacy_timing',
    0x85: 'legacy_control',
}


def image(path):
    pe = pefile.PE(path)
    base = pe.OPTIONAL_HEADER.ImageBase
    data = pe.get_memory_mapped_image()
    code = []
    for s in pe.sections:
        n = s.Name.rstrip(b'\0').decode(errors='replace')
        if n in ('.text', '.code'):
            code.append((base + s.VirtualAddress,
                         base + s.VirtualAddress + s.Misc_VirtualSize))
    return pe, base, data, code


def imm_byte_stores(md, blob, va):
    """Yield (address, dest_kind, dest_offset, value) for immediate byte stores."""
    for ins in md.disasm(blob, va):
        ops = ins.operands
        if not ops:
            continue
        m = ins.mnemonic
        if m == 'mov' and len(ops) == 2 and ops[0].type == CS_OP_MEM \
                and ops[1].type == CS_OP_IMM and ins.bytes and ins.bytes[0] == 0xC6:
            mem = ops[0].mem
            kind = 'abs' if mem.base == 0 and mem.index == 0 else 'rel'
            yield (ins.address, kind, mem.disp, ops[1].imm & 0xFF, 1)
        elif m == 'mov' and len(ops) == 2 and ops[0].type == CS_OP_MEM \
                and ops[1].type == CS_OP_IMM and ins.bytes and ins.bytes[0] == 0xC7:
            mem = ops[0].mem
            kind = 'abs' if mem.base == 0 and mem.index == 0 else 'rel'
            v = ops[1].imm & 0xFFFFFFFF
            yield (ins.address, kind, mem.disp, v, 4)


def main(path):
    pe, base, data, code = image(path)
    md = Cs(CS_ARCH_X86, CS_MODE_32)
    md.detail = True
    calls = []
    bad = 0
    total = 0
    for a, b in code:
        blob = data[a - base:b - base]
        prev_end = a
        for ins in md.disasm(blob, a):
            total += 1
            if ins.address != prev_end:
                bad += 1
            prev_end = ins.address + ins.size
            if ins.mnemonic in ('call', 'jmp') and ins.operands \
                    and ins.operands[0].type == CS_OP_IMM:
                t = ins.operands[0].imm & 0xFFFFFFFF
                if any(x <= t < y for x, y in code):
                    calls.append((ins.address, t, ins.mnemonic))
    # function = target of any call; attribute each store to the closest
    # preceding call target (approximation, good for MSVC without ICF)
    targets = sorted({t for _, t, _ in calls})
    import bisect

    stores = []
    for a, b in code:
        blob = data[a - base:b - base]
        for va, kind, disp, value, width in imm_byte_stores(md, blob, a):
            i = bisect.bisect_right(targets, va) - 1
            fn = targets[i] if i >= 0 else None
            stores.append((fn, va, kind, disp, value, width))
    by_fn = defaultdict(list)
    for row in stores:
        by_fn[row[0]].append(row)
    callers = defaultdict(Counter)
    for site, tgt, kind in calls:
        # attribute the call site to its own function
        i = bisect.bisect_right(targets, site) - 1
        if i >= 0:
            callers[targets[i]][tgt] += 1
    builders = []
    for fn, rows in by_fn.items():
        if fn is None or not rows:
            continue
        first = rows[0]
        if first[5] != 1 or first[4] not in SERVICES:
            continue
        layout = [{'site': f'0x{r[1]:X}', 'kind': r[2], 'dest': r[3] if r[2] == 'abs' else
                   f'0x{r[3]:X}', 'value': r[4], 'width': r[5]} for r in rows[:24]]
        builders.append({
            'function': f'0x{fn:X}',
            'service': f'0x{first[4]:02X}',
            'service_name': SERVICES[first[4]],
            'layout': layout,
            'callees': {f'0x{t:X}': n for t, n in callers[fn].most_common(8)},
        })
    out = {
        'path': str(path),
        'size': len(open(path, 'rb').read()),
        'image_base': f'0x{base:X}',
        'code_instructions': total,
        'disasm_desync': bad,
        'functions_seen': len(targets),
        'builders': sorted(builders, key=lambda r: int(r['function'], 16)),
    }
    return out


if __name__ == '__main__':
    print(json.dumps(main(sys.argv[1]), indent=1))
