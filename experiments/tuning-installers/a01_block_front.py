"""Compatibility entry point for bounded A01 checksum/address-prefix replay.

Uses the same fail-closed instruction owner as the full offline block experiment.
Stops BEFORE decrypt/staging/flash; supplied state is hypothetical, not captured.
"""
from a01_m32r_replay import Machine


def replay_block_front(request, *, expected, started, mode, functions=None):
    if type(request) is not bytes or len(request) != 139:
        raise ValueError('exact 139-byte request required')
    if type(expected) is not int or not 0 <= expected <= 65535:
        raise ValueError('invalid expected pointer')
    if type(started) is not int or not 0 <= started <= 255 or mode not in (0, 1):
        raise ValueError('invalid explicit state')
    ram = {0x670+i: value for i, value in enumerate(request)}
    ram.update({0x210: expected >> 8, 0x211: expected & 255,
                0x22a: started, 0x350: mode})
    cpu = Machine(ram, ranges=('block_front',), functions=functions)
    stops = {0x2cd4: 'reject', 0x2aa0: 'decrypt', 0x2ca0: 'skip'}
    pc = cpu.run(0x2990, stops=stops, limit=2048, trace=True)
    return {'path': stops[pc], 'ram': cpu.ram(), 'trace': cpu.last_trace,
            'current': cpu.r[10], 'next': cpu.r[9]}
