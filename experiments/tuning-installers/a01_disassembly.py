"""Reproduce checked-in A01 instruction fixtures using a separately built objdump.

Usage: python a01_disassembly.py /path/to/m32r-objdump /path/to/A01.bin
Writes only research fixtures next to this file; does not execute target code.
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

IMAGE_SHA256 = 'c0fb37e60fbf38a8479166a5ef9ca0fdcc8b4f7c37de97f9dadaab1db0da0764'
DECODER_COMMIT = '36d26e1210fd37d328188a7732b113dce0ba73d3'
RANGES = {
    'boot_markers': (0x184, 0x218),
    'tx_erase': (0x1b00, 0x1b18),
    'tx_commit': (0x1b18, 0x1b30), 'final_worker': (0x23f0, 0x26e4),
    'erase_start': (0x32cc, 0x3384), 'erase_setup': (0x3384, 0x34c0),
    'erase_worker': (0x34c0, 0x3604), 'erase_metadata': (0x3604, 0x3670),
    'sector_lookup': (0x3b80, 0x3bc4), 'erase_primitive': (0x3bc4, 0x3cd0),
    'block': (0x2990, 0x2d3c), 'write_worker': (0x2d3c, 0x2e94),
    'write_complete': (0x2e94, 0x2efc),
    'flash_page': (0x3d28, 0x3e00),
    'verify_worker': (0x3158, 0x31d0), 'sum_pages': (0x3cd0, 0x3d28),
    'block_front': (0x2990, 0x2aa0),
    'poll': (0x3670, 0x36d8), 'finalize': (0x222c, 0x2288),
    'write_gate': (0x289c, 0x2990), 'parameters': (0x2efc, 0x2fb4),
    'reply_checksum': (0x4e5c, 0x4ea4),
    'verify_start': (0x2fb4, 0x306c), 'verify_poll': (0x31d0, 0x3238),
    'commit_start': (0x20c0, 0x2158),
}
EXCERPTS = ((0x120, 0x218), (0x548c, 0x551c), (0x19c0, 0x1b60), (0x20c0, 0x4020),
            (0x46ec, 0x47c0), (0x4930, 0x4eb4))


SESSION_RANGES = {
    'app_wake': (0x1b4e4, 0x1b530),
    'app_rx': (0x1b050, 0x1b0fc), 'app_process': (0x1b310, 0x1b380),
    'app_dispatch': (0x1b380, 0x1b4e4), 'app_reply': (0x1b28c, 0x1b2c0),
    'app_query': (0x1bc4c, 0x1bd98), 'app_auth': (0x1bd98, 0x1be64),
    'app_handoff_flags': (0x1b02c, 0x1b040),
    'app_handoff': (0x6580, 0x65a0),
    'boot_buffers': (0x4778, 0x47ec), 'keepalive': (0x2288, 0x2300),
    'delay_wrapper': (0x4ea4, 0x4eb4),
    'boot_rx': (0x1b7c, 0x1c1c), 'boot_parse': (0x4930, 0x4ab4),
    'boot_dispatch': (0x4ab4, 0x4c08), 'boot_reply': (0x4e5c, 0x4ea4),
    'challenge': (0x26e4, 0x282c), 'challenge_reply': (0x2300, 0x23f0),
    'status': (0x3238, 0x328c), 'metadata_param': (0x328c, 0x32cc),
}


UNIFIED_RANGES = {
    'reset_ram': (0x10f4, 0x1144),
    'irq_mask': (0x1940, 0x1958), 'uart_irq': (0x19f4, 0x1b7c),
    'uart_config': (0x1c1c, 0x1c94), 'timer_decrement': (0x1fe8, 0x2050),
    'watchdog_service': (0x3b38, 0x3b78), 'flash_init': (0x3e00, 0x3e6c),
    'main_loop': (0x4800, 0x48f8), 'timer_service': (0x4f3c, 0x5078),
}

PREFIX_RANGES = {'program_entry': (0x52cc, 0x5514)}

TRANSPORT_RANGES = {'boot_tx': (0x1a64, 0x1b00),
                    'boot_reply_send': (0x48f8, 0x4930)}

STARTUP_RANGES = {'relocation_tail': (0x548c, 0x5514),
                  'program_init': (0x4684, 0x4778),
                  'buffers_and_mode': (0x4778, 0x4800)}

def extract(text, image, ranges=None):
    if hashlib.sha256(image).hexdigest() != IMAGE_SHA256:
        raise ValueError('unreviewed firmware')
    functions = {}
    for name, (start, end) in (RANGES if ranges is None else ranges).items():
        rows = []
        for line in text.splitlines():
            match = re.match(r'\s*([0-9a-f]+):\s*((?:[0-9a-f]{2} ){4})\s*(.+)', line)
            if match and start <= int(match[1], 16) < end:
                pc, raw, asm = int(match[1], 16), match[2].replace(' ', ''), match[3]
                if image[pc:pc+4].hex() != raw:
                    raise ValueError('decoder bytes disagree with image')
                rows.append({'pc': pc, 'hex': raw, 'asm': asm})
        if [r['pc'] for r in rows] != list(range(start, end, 4)):
            raise ValueError('incomplete instruction range')
        functions[name] = {'start': start, 'end': end, 'instructions': rows}
    return {'schema': 1, 'source_image_sha256': IMAGE_SHA256,
            'decoder_commit': DECODER_COMMIT, 'functions': functions}


def main():
    tool, image_path = sys.argv[1:]
    image = Path(image_path).read_bytes()
    if hashlib.sha256(image).hexdigest() != IMAGE_SHA256:
        raise ValueError('unreviewed firmware')
    text = subprocess.run([tool, '-D', '-b', 'binary', '-m', 'm32r', '-EB', image_path],
                          check=True, capture_output=True, text=True).stdout
    root = Path(__file__).parent
    data = extract(text, image)
    root.joinpath('a01-target-functions.json').write_text(json.dumps(data, indent=2) + '\n')
    session = extract(text, image, SESSION_RANGES)
    root.joinpath('a01-session-functions.json').write_text(json.dumps(session, indent=2) + '\n')
    startup = extract(text, image, STARTUP_RANGES)
    root.joinpath('a01-startup-functions.json').write_text(json.dumps(startup, indent=2) + '\n')
    transport = extract(text, image, TRANSPORT_RANGES)
    root.joinpath('a01-transport-functions.json').write_text(json.dumps(transport, indent=2) + '\n')
    prefix = extract(text, image, PREFIX_RANGES)
    root.joinpath('a01-prefix-functions.json').write_text(json.dumps(prefix, indent=2) + '\n')
    unified = extract(text, image, UNIFIED_RANGES)
    root.joinpath('a01-unified-functions.json').write_text(json.dumps(unified, indent=2) + '\n')
    lines = []
    for line in text.splitlines():
        match = re.match(r'\s*([0-9a-f]+):', line)
        if match and any(a <= int(match[1], 16) < b for a, b in EXCERPTS):
            lines.append(line)
    root.joinpath('a01-target-excerpts.disasm').write_text('\n'.join(lines) + '\n')


if __name__ == '__main__':
    main()
