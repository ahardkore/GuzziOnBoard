"""52CC prefix -> copied initializer on one machine, explicit register-file MMIO.

MMIO stores are retained/read back, not a model of peripheral side effects.
Control-register semantics are derived from pinned GNU sim/m32r/m32r.c.
"""
import hashlib
import json
from pathlib import Path

from a01_disassembly import IMAGE_SHA256
from a01_m32r_replay import BASE, Machine
from a01_programming_model import ScriptedPersistent
from a01_relocated_replay import DELTA, prepare
from a01_startup_replay import startup_functions

FIXTURE = Path(__file__).with_name('a01-prefix-functions.json')
FIXTURE_SHA256 = 'a8b6d89ddba52590d6449b08e5ec5c6da950885f7809cc92c300c104739f3599'


def prefix_functions():
    raw = FIXTURE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != FIXTURE_SHA256:
        raise ValueError('unreviewed prefix fixture')
    return {**startup_functions(), **json.loads(raw)['functions']}


def configure_prefix(cpu, image, writes, *, gate_7e0, gate_708):
    """Explicit MMIO register file; shared by isolated and unified replay."""
    functions = prefix_functions()
    # Exact constant-address operands in reviewed prefix. No global MMIO permit.
    addresses = {int(row['asm'].split(',')[-1], 16)
                 for row in functions['program_entry']['instructions']
                 if row['asm'].startswith(('ld24 r0,', 'ld24 r1,'))
                 and 0x800000 <= int(row['asm'].split(',')[-1], 16) < 0x804000}
    peripheral = {address: 0 for address in addresses}
    peripheral.update({0x8007e0: gate_7e0, 0x800708: gate_708})
    def sink(address):
        def write(value, width):
            if width not in (1, 2):
                raise ValueError('unexpected prefix MMIO width')
            writes.append({'address': address, 'value': value, 'width': width})
            for i, byte in enumerate(value.to_bytes(width, 'big')):
                cpu.memory[address+i] = byte
        return write
    cpu.write_hooks.update({a: sink(a) for a in addresses})
    cpu.memory.update(peripheral)
    cpu.memory.update({i: image[i] for i in range(0x1940, 0x52cc)})


def replay_prefix(image, *, gate_7e0, gate_708, initial_psw=0):
    if hashlib.sha256(image).hexdigest() != IMAGE_SHA256:
        raise ValueError('unreviewed image')
    for value in (gate_7e0, gate_708, initial_psw):
        if type(value) is not int or not 0 <= value <= 255:
            raise ValueError('explicit byte samples required')
    functions = prefix_functions()
    writes = []
    persistent = ScriptedPersistent({i: 0 for i in range(256)})
    cpu = Machine({i: 0 for i in range(-0x4000, 0x2000)},
                  ranges=tuple(functions), functions=functions,
                  hooks=persistent.hooks(), ram_window=(0x804000, 0x80a000),
                  control_state={'psw': initial_psw, 'spi': 0x809000, 'spu': 0x808800})
    configure_prefix(cpu, image, writes, gate_7e0=gate_7e0, gate_708=gate_708)
    cpu.write(BASE+0x6fc, 1)  # Explicit input from prior application handoff experiment.
    entry = cpu.run(0x52cc, stops=(0x806d48, 0x5514), trace=True)
    stack_at_entry = cpu.r[15]
    endpoint = entry
    if entry == 0x806d48:
        prepare(cpu, image)
        endpoint = cpu.run(entry, stops=(0x4800+DELTA,), trace=True)
    return cpu, {'schema': 1, 'image_sha256': IMAGE_SHA256,
                 'fixture_sha256': FIXTURE_SHA256,
                 'inputs': {'gate_7e0': gate_7e0, 'gate_708': gate_708,
                            'initial_psw': initial_psw},
                 'entry_endpoint': entry, 'endpoint': endpoint,
                 'stack_at_ram_entry': stack_at_entry,
                 'stack_at_endpoint': cpu.r[15],
                 'psw': cpu.control_read('psw'), 'spi': cpu.control_read('spi'),
                 'spu': cpu.control_read('spu'), 'mmio_writes': writes,
                 'handoff_mode': cpu.read(BASE+0x6fc),
                 'timer_714': cpu.read(BASE+0x714),
                 'mmio_model': 'explicit zero register file plus two gate samples; no side effects',
                 'hardware_access': False}


def audit(image):
    return {'schema': 1, 'evidence_kind': 'startup prefix and copied initializer with explicit MMIO',
            'cases': [replay_prefix(image, gate_7e0=a, gate_708=b, initial_psw=p)[1]
                      for a, b, p in ((1, 0, 0), (1, 0, 0x80), (0, 0, 0), (1, 0x40, 0))],
            'limitations': ['peripheral side effects not modeled', 'inherited RAM explicit zero',
                            'handoff flag supplied from separate experiment',
                            'EEPROM scripted zero', 'worker loop/IRQ/UART not executed here',
                            'not full reset-to-wire or electrical recovery']}


if __name__ == '__main__':
    from honda_writer_audit import inputs
    _, image = inputs()
    print(json.dumps(audit(image), indent=2))
