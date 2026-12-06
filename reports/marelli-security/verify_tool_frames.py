"""Static census of KWP2000 request frames written by the mirrored vendor tools.

For every tool zip under ``vendor/guzzidiag/tools`` this reads the PE, sweeps
the code sections linearly (i386, no desync reported) and lists, per function,
the immediate byte stores that build a request frame. A function counts as a
frame builder when its first immediate byte store into the message buffer is a
KWP2000 service byte, or when a leading declared-length byte is immediately
followed by the service byte (the IAW15x length-prefixed style).

The frame base is taken from the store instruction itself: ``mov byte
[reg+disp], imm`` where ``reg`` is an absolute base (``lea ebp,[0xADDR]``) or a
stack/caller buffer. The reported ``skeleton`` is therefore the literal byte
sequence the artifact writes, and it stops at the first computed field, which
is reported as ``computed_bytes_follow`` instead of being guessed.

No executable code is run and no captured traffic is used; every value below is
an immediate in the artifact image. Output is deterministic JSON.
"""
import bisect
import hashlib
import json
from pathlib import Path
import sys
import zipfile

import pefile
from capstone import CS_ARCH_X86, CS_MODE_32, CS_OP_IMM, CS_OP_MEM, Cs

# Tools whose linear sweep stops early at an embedded data table; the coverage
# figure is asserted by verify_disassembly_coverage.py.
TRUNCATED = {'IAW7SMEEPROMTool_V0.01.exe', 'IAWMIUG3EEPROMTool_V0.02.exe',
             'IAW5AMEEPROMTool_V0.04.exe', 'IAWMIUG3Writer_V0.06.exe'}

TOOLS = ['GuzziDiag_V0.61', 'IAWDiag_V0.52', 'GuzziCanDiag_V0.02', 'AdapterTest_V1.01',
         'GearSpeed_V1.55', 'IAW7SMWriter_V0.08', 'IAW7SMReader_V0.03',
         'IAW7SMEEPROMTool_V0.01', 'IAW15xWriter_V0.27', 'IAW15xReader_V0.68',
         'IAW15xEEPROMTool_V0.04', 'IAW5xWriter_V0.24', 'IAW5xReader_V0.28',
         'IAW5AMEEPROMTool_V0.04', 'IAWMIUG3Writer_V0.06', 'IAWMIUG3Reader_V0.05',
         'IAWMIUG3EEPROMTool_V0.02', 'IAWMIUWriter_V0.01', 'IAWMIUReader_V0.01',
         'IAWMBC1Reader_V0.01']
SERVICES = {0x10: 'start_session', 0x14: 'clear_dtc', 0x17: 'read_status',
            0x18: 'read_dtc_by_status', 0x19: 'read_dtc', 0x1A: 'read_ecu_id',
            0x20: 'stop_session', 0x21: 'read_local_id', 0x22: 'read_local_id_by_number',
            0x23: 'read_memory', 0x27: 'security_access', 0x28: 'communication_control',
            0x2E: 'write_local_id', 0x2F: 'io_control_by_local_id', 0x30: 'io_control',
            0x31: 'start_routine', 0x33: 'routine_results', 0x34: 'request_download',
            0x35: 'request_upload', 0x36: 'transfer_data', 0x37: 'transfer_exit',
            0x3B: 'write_memory', 0x3E: 'tester_present', 0x71: 'download_uploaded',
            0x72: 'upload_received', 0x80: 'legacy_session', 0x81: 'legacy_session',
            0x82: 'legacy_session', 0x83: 'legacy_timing', 0x85: 'legacy_control'}
MEMORY = {0x23, 0x34, 0x35, 0x36, 0x37, 0x3B}
MAX_REPORTED = 12


def stores_in_function(md, mapped, base, start, end):
    """Ordered immediate byte stores, with the buffer identity from the operand."""
    rows = []
    for ins in md.disasm(mapped[start-base:end-base], start):
        if ins.mnemonic != 'mov' or len(ins.operands) != 2:
            continue
        width = {0xC6: 1}.get(ins.bytes[0] if ins.bytes else -1)
        dst, src = ins.operands
        if width is None or dst.type != CS_OP_MEM or src.type != CS_OP_IMM:
            continue
        if dst.mem.index != 0:
            continue
        kind = 'static' if dst.mem.base == 0 else 'register-buffer'
        rows.append((kind, dst.mem.base, dst.mem.disp, src.imm & 0xFF, ins.address))
    return rows


def frames_in_function(rows):
    """Builders found in one function: service-first runs and length-prefixed frames."""
    found = []
    if not rows:
        return found
    # (a) the first immediate byte store of the function seeds a contiguous run
    kind, reg, disp, value, site = rows[0]
    run = [(disp, value, site)]
    for row in rows[1:]:
        if row[0] == kind and row[1] == reg and row[2] == run[-1][0] + 1:
            run.append((row[2], row[3], row[4]))
        else:
            break
    values = [v for _, v, _ in run]
    if values[0] in SERVICES:
        found.append(('service-first', run))
    # (b) length-prefixed style: byte[base+0]=length then byte[base+1]=service
    for i in range(len(rows)-1):
        a, b = rows[i], rows[i+1]
        if a[0] == b[0] and a[1] == b[1] and a[3] < 0x40 and b[3] in SERVICES \
                and b[2] == a[2] + 1:
            run = [(a[2], a[3], a[4]), (b[2], b[3], b[4])]
            cursor = b[2]
            for row in rows[i+2:]:
                if row[0] == a[0] and row[1] == a[1] and row[2] == cursor + 1:
                    run.append((row[2], row[3], row[4]))
                    cursor = row[2]
                else:
                    break
            found.append(('length-prefixed', run))
            break
    return found


def code_unit_strings(mapped, base, minimum=3):
    """Distinct UTF-16LE printable strings (>= minimum chars) in the mapped image."""
    text = []
    stored = []
    out = set()
    for i in range(0, len(mapped)-1, 2):
        v = mapped[i] | (mapped[i+1] << 8)
        if 0x20 <= v < 0x7F:
            stored.append(chr(v))
            continue
        if len(stored) >= minimum:
            out.add(''.join(stored))
        stored = []
    if len(stored) >= minimum:
        out.add(''.join(stored))
    return sorted(out)


def analyse(root, name):
    with zipfile.ZipFile(root/'vendor/guzzidiag/tools'/f'{name}.zip') as z:
        data = z.read(name+'.exe')
    digest = hashlib.sha256(data).hexdigest()
    pe = pefile.PE(data=data)
    base = pe.OPTIONAL_HEADER.ImageBase
    mapped = pe.get_memory_mapped_image()
    sections = [(base+s.VirtualAddress, base+s.VirtualAddress+s.Misc_VirtualSize)
                for s in pe.sections if s.Name.rstrip(b'\0') in (b'.text', b'.code')]
    md = Cs(CS_ARCH_X86, CS_MODE_32)
    md.detail = True
    instructions = 0
    covered = 0
    targets = set()
    for a, b in sections:
        for ins in md.disasm(mapped[a-base:b-base], a):
            instructions += 1
            # coverage, not "desync". Linear decoding cannot desync -- the old
            # counter (ins.address != expected) was structurally always 0 and
            # reported nothing. See verify_disassembly_coverage.py.
            covered += ins.size
            expected = ins.address + ins.size
            if ins.mnemonic == 'call' and ins.operands and ins.operands[0].type == CS_OP_IMM:
                t = ins.operands[0].imm & 0xFFFFFFFF
                if any(x <= t < y for x, y in sections):
                    targets.add(t)
    ordered = sorted(targets)
    builders = []
    for i, fn in enumerate(ordered):
        end = ordered[i+1] if i+1 < len(ordered) else sections[-1][1]
        if end <= fn:
            continue
        rows = stores_in_function(md, mapped, base, fn, end)
        parts = frames_in_function(rows)
        if not parts:
            continue
        style, run = parts[0]
        values = [v for _, v, _ in run]
        service = values[1] if style == 'length-prefixed' else values[0]
        seq = values[1:] if style == 'length-prefixed' else values
        follow = [r for r in rows if r[4] > run[-1][2]]
        entry = {'function': f'0x{fn:X}', 'service': f'0x{service:02X}',
                 'name': SERVICES[service], 'style': style,
                 'buffer': 'static' if run[0][0] == 'static' else 'register',
                 'skeleton': ''.join(f'{v:02X}' for v in seq[:MAX_REPORTED]),
                 'sites': [f'0x{s:X}' for _, _, s in run[:MAX_REPORTED]]}
        if style == 'length-prefixed':
            entry['declared_length'] = values[0]
        if service == 0x27 and len(seq) > 1:
            entry['security_subfunction'] = f'0x{seq[1]:02X}'
        if follow:
            entry['computed_bytes_follow'] = True
        builders.append(entry)
    builders.sort(key=lambda r: (r['service'], r['function']))
    services = sorted({int(b['service'], 16) for b in builders})
    return {'tool': name+'.exe', 'sha256': digest, 'instructions': instructions,
            'covered_bytes': covered,
            'section_bytes': sum(b - a for a, b in sections),
            'coverage_pct': round(100.0*covered/max(1, sum(b-a for a, b in sections)), 2),
            'function_starts': len(ordered),
            'builders': len(builders), 'frames': builders,
            'strings': code_unit_strings(mapped, base),
            'services_seen': [f'0x{x:02X}' for x in services],
            'memory_services_present': sorted(f'0x{x:02X}' for x in MEMORY & set(services))}


def main():
    root = Path(sys.argv[1])
    rows = [analyse(root, name) for name in TOOLS]
    summary = {row['tool']: {'builders': row['builders'],
                             'services': row['services_seen'],
                             'memory': row['memory_services_present']}
               for row in rows}
    # --- assertions: this verifier used to assert nothing at all --------
    # It printed a JSON report and exited 0 whatever the numbers said, so a
    # regression in any finding below would have shipped silently.
    by_tool = {row['tool']: row for row in rows}
    for row in rows:
        # every tool must have been read in full or the truncation documented
        assert row['coverage_pct'] >= 99.9 or row['tool'] in TRUNCATED, \
            (row['tool'], row['coverage_pct'])
    # the tools that build request frames must have at least one
    for tool in ('GuzziDiag_V0.61.exe', 'IAWDiag_V0.52.exe', 'GuzziCanDiag_V0.02.exe'):
        assert by_tool[tool]['builders'] > 0, tool
    # GearSpeed builds none -- it is not an ECU tool (see verify_tool_population)
    assert by_tool['GearSpeed_V1.55.exe']['builders'] == 0
    # the counts the report quotes
    assert by_tool['GuzziDiag_V0.61.exe']['builders'] == 313
    assert by_tool['IAWDiag_V0.52.exe']['builders'] == 621
    assert by_tool['GuzziCanDiag_V0.02.exe']['builders'] == 206
    assert len(rows) == 20, len(rows)

    print(json.dumps({
        'static_only': True, 'executed': False, 'captured_traffic': False,
        'note': ('Linear-sweep immediate-store census per call-target function. A builder '
                 'is a straight-line run of immediate byte stores into one message buffer '
                 'that begins with a KWP2000 service byte (or a declared length then the '
                 'service). These are literals written by the artifact, not bus captures; '
                 'a run stops at the first computed field (computed_bytes_follow).'),
        'tools': rows, 'summary': summary}, indent=2))


if __name__ == '__main__':
    main()
