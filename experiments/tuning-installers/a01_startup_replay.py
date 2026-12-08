"""Bounded relocation tail and logical-ROM initializer replay; no live I/O.

Does not execute 52CC..5488 control-register/peripheral setup or run relocated
instructions. Peripheral gate samples are supplied explicitly, not discovered.
"""
import hashlib
import json
from pathlib import Path

from a01_disassembly import IMAGE_SHA256
from a01_m32r_replay import BASE, Machine
from a01_programming_model import ScriptedPersistent

FIXTURE = Path(__file__).with_name('a01-startup-functions.json')
FIXTURE_SHA256 = 'efb73564c768b4758605014410a4cb969e534ff564d9a7b75a88287a47971d19'


def startup_functions():
    raw = FIXTURE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != FIXTURE_SHA256:
        raise ValueError('unreviewed startup fixture')
    return json.loads(raw)['functions']


def replay(image, *, gate_7e0, gate_708, watchdog=0, ram_fill=0xa5):
    if hashlib.sha256(image).hexdigest() != IMAGE_SHA256:
        raise ValueError('unreviewed image')
    for value in (gate_7e0, gate_708, watchdog, ram_fill):
        if type(value) is not int or not 0 <= value <= 255:
            raise ValueError('explicit byte inputs required')
    functions = startup_functions()
    writes = []
    peripheral = {0x800706: watchdog}

    def watchdog_write(value, width):
        if width != 1:
            raise ValueError('unexpected watchdog access width')
        peripheral[0x800706] = value
        writes.append({'address': 0x800706, 'value': value, 'width': width})

    persistent = ScriptedPersistent({i: 0 for i in range(256)})
    cpu = Machine({i: ram_fill for i in range(-0x4000, 0x2000)},
                  ranges=tuple(functions), functions=functions,
                  hooks=persistent.hooks(), ram_window=(0x804000, 0x80a000),
                  write_hooks={0x800706: watchdog_write})
    cpu.memory.update({i: image[i] for i in range(0x1940, 0x52cc)})
    cpu.memory.update({0x800706: watchdog, 0x8007e0: gate_7e0,
                       0x800708: gate_708})
    # Boundary stops before privileged control-register write at 5514.
    endpoint = cpu.run(0x548c, stops=(0x806d48, 0x5514))
    copies = []
    for source, destination, length in ((0x1940, 0x804004, 0x38c0),
                                        (0x5204, 0x808100, 0xc8),
                                        (0x5200, 0x804000, 4)):
        copied = bytes(cpu.read(destination+i) for i in range(length))
        copies.append({'source': source, 'destination': destination,
                       'length': length, 'matches_image': copied == image[source:source+length],
                       'sha256': hashlib.sha256(copied).hexdigest()})
    return cpu, {'schema': 1, 'image_sha256': IMAGE_SHA256,
                 'fixture_sha256': FIXTURE_SHA256,
                 'start_pc': 0x548c, 'endpoint': endpoint,
                 'inputs': {'gate_7e0': gate_7e0, 'gate_708': gate_708,
                            'watchdog': watchdog, 'ram_fill': ram_fill},
                 'copies': copies, 'watchdog_writes': writes,
                 'boot_mode_preserved': cpu.read(BASE+0x6fc) == ram_fill,
                 'peripheral_setup_executed': False,
                 'relocated_code_executed': False, 'hardware_access': False}


def initialize(cpu, image):
    """Original logical-ROM addresses, not execution at their RAM aliases."""
    for address in (0x3ff30, *range(0x3ff50, 0x3ff56)):
        cpu.memory[address] = image[address]
    return cpu.run(0x4684, stops=(0x4800,))


def audit(image):
    cases = []
    for a, b in ((0, 0), (1, 0), (1, 0x40), (1, 0x80), (1, 0xc0), (2, 0), (0xff, 0x3f)):
        _, report = replay(image, gate_7e0=a, gate_708=b)
        cases.append(report)
    initializers = []
    for inherited in (0, 1):
        cpu, _ = replay(image, gate_7e0=1, gate_708=0, ram_fill=0)
        cpu.write(BASE+0x6fc, 1)
        cpu.write(BASE+0x1c8, inherited)
        endpoint = initialize(cpu, image)
        initializers.append({'inherited_1c8': inherited, 'endpoint': endpoint,
                             'logical_rom_addresses': True,
                             'ram': {hex(i): cpu.read(BASE+i) for i in
                                     (6, 8, 0x34f, 0x350, 0x66e, 0x6fc,
                                      0x714, 0x718, 0x1e9, 0x346)}})
    return {'schema': 1, 'evidence_kind': 'instruction replay from explicit startup-tail boundary',
            'cases': cases, 'logical_initializers': initializers,
            'limitations': ['52CC..5488 not executed', 'explicit peripheral samples',
                            'relocated instructions not executed', 'not full reset or electrical proof']}


if __name__ == '__main__':
    from honda_writer_audit import inputs
    _, image = inputs()
    print(json.dumps(audit(image), indent=2))
