"""Read-only replay of five A01 leaf handlers, not a CPU/flash emulator.

RAM is caller-supplied; absent bytes, unknown instructions and outside branches
fail closed. No transport, filesystem mutation, flash or hardware services.
"""
import hashlib
import json
from pathlib import Path

FIXTURE = Path(__file__).with_name('a01-target-functions.json')
FIXTURE_SHA256 = '7fdacdaaf290f8f4deee757b2f61693a30d4fa64679b537d98697fc1a1b10137'


def load_functions():
    raw = FIXTURE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != FIXTURE_SHA256:
        raise ValueError('instruction fixture digest mismatch')
    return json.loads(raw)['functions']


def replay(name, ram, *, functions=None, limit=128):
    from a01_m32r_replay import Machine
    if name not in ('poll', 'finalize', 'verify_start', 'verify_poll', 'commit_start'):
        raise ValueError('handler outside reviewed leaf scope')
    functions = load_functions() if functions is None else functions
    cpu = Machine(ram, ranges=(name,), functions=functions)
    cpu.run(functions[name]['start'], limit=limit, trace=True)
    return {'ram': cpu.ram(), 'trace': cpu.last_trace}
