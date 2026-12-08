"""A01 application authentication and boot-protocol byte replay, not live I/O.

Session fixture extends the same reviewed instruction owner. Explicit idle gaps,
expired timers, timer sample and application-ready state are model assumptions.
Only the first UART transmit-register write is captured; replies are complete
firmware-built buffers, not electrically transmitted/captured responses.
"""
import hashlib
import json
from pathlib import Path

from a01_disassembly import IMAGE_SHA256
from a01_m32r_replay import BASE, Machine
from a01_target_replay import load_functions
from a01_programming_model import ScriptedPersistent, relocated_tables

FIXTURE = Path(__file__).with_name('a01-session-functions.json')
FIXTURE_SHA256 = 'eeaf759281fce34153a3d0c19423f01bea606953678e141575ee54a711c00f85'


def session_functions():
    raw = FIXTURE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != FIXTURE_SHA256:
        raise ValueError('unreviewed session instructions')
    return {**load_functions(), **json.loads(raw)['functions']}


def frame(kind, payload):
    body = bytes([kind, len(payload)+3])+bytes(payload)
    return body+bytes([-sum(body) & 255])


class SessionExperiment:
    def instruction_functions(self):
        return session_functions()

    def initial_ram(self, image):
        ram = {i: 0 for i in range(-0x4000, 0x800)}
        ram.update(relocated_tables(image))
        return ram

    def machine_options(self):
        return {}

    def __init__(self, image, *, timer_sample=0x1234, diagnostic_ready=True):
        if hashlib.sha256(image).hexdigest() != IMAGE_SHA256:
            raise ValueError('unreviewed image')
        if type(timer_sample) is not int or not 0 <= timer_sample <= 0xffffffff:
            raise ValueError('invalid explicit timer sample')
        if type(diagnostic_ready) is not bool:
            raise ValueError('explicit diagnostic-ready Boolean required')
        functions = self.instruction_functions()
        self.uart_writes = []
        self.delays = []
        self.timer_sample = timer_sample
        persistent = ScriptedPersistent({i: 0 for i in range(256)})
        persistent.words[2] = persistent.words[66] = 0x96
        self.persistent = persistent
        hooks = persistent.hooks()
        hooks.update({0x4668: self.delay, 0x19e8: self.timer,
                      0x18f4: lambda cpu: None})
        ram = self.initial_ram(image)
        ram[-13744] = int(diagnostic_ready)  # Explicit application diagnostic-ready state.
        self.cpu = Machine(ram, ranges=tuple(functions), functions=functions,
                           hooks=hooks, ram_window=(0x804000, 0x80a000),
                           write_hooks={0x800132: self.uart_write}, **self.machine_options())
        # Map only constants referenced by the reviewed application paths.
        # Other ROM reads remain unknown; none of these addresses is writable.
        rom_addresses = (0x2903c, 0x290bf, *range(0x2908f, 0x29095))
        self.cpu.memory.update({address: image[address] for address in rom_addresses})
        self.image = image

    def uart_write(self, value, width):
        self.uart_writes.append({'value': value, 'width': width})

    def delay(self, cpu):
        self.delays.append(cpu.r[4])  # No elapsed time or peripheral progression.

    def timer(self, cpu):
        cpu.r[0] = self.timer_sample

    def application_request(self, raw):
        if type(raw) is not bytes or not raw:
            raise ValueError('explicit nonempty bytes required')
        cpu = self.cpu
        # Explicit inter-frame idle; not a guessed microsecond-to-counter mapping.
        cpu.write(BASE-13753, 0)
        for byte in raw:
            cpu.r[4] = byte
            cpu.run(0x1b050)
        if not cpu.read(BASE-13935):
            return None
        cpu.write(BASE-13877, 1)
        cpu.run(0x1b310)
        cpu.write(BASE-13935, 0)  # Same cleanup as service wrapper 1B2F4.
        if cpu.read(BASE-13877):
            return None
        count = cpu.read(BASE-13865)
        return bytes(cpu.read(BASE-13866+i) for i in range(count))

    def handoff(self):
        cpu = self.cpu
        cpu.run(0x1b02c, stops=(0x1b040,))
        return cpu.run(0x6580, stops=(0x52cc, 0x65a0))

    def enter_programming(self):
        endpoint = self.handoff()
        if endpoint == 0x52cc:
            self.initialize_boot_inputs()
        return endpoint

    def initialize_boot_inputs(self):
        """Derived constants + explicit expired timers, not execution of 52CC."""
        self.cpu.run(0x4778)
        for i in range(6):
            self.cpu.write(BASE+i, self.image[0x3ff50+i])
        self.cpu.write(BASE+6, 0xbd)
        self.cpu.write(BASE+0x350, self.image[0x3ff30] & 1)
        self.cpu.write(BASE+0x66e, 1)
        self.cpu.write(BASE+0x714, 0)

    def boot_request(self, raw):
        if type(raw) is not bytes or not raw:
            raise ValueError('explicit nonempty bytes required')
        cpu = self.cpu
        cpu.write(BASE+0x71c, 0)  # Explicit idle gap.
        cpu.write(BASE+0x1ce, 0)
        cpu.write(BASE+0x66f, 0)
        for byte in raw:
            cpu.r[4] = byte
            cpu.run(0x1b7c)
        if not cpu.read(BASE+0x1ce):
            return None
        cpu.run(0x4930)
        if cpu.read(BASE+0x66f):
            return None
        count = cpu.read(BASE+0x65c)
        return bytes(cpu.read(BASE+0x65b+i) for i in range(count))

    def service(self, passes=3):
        """Explicit scheduler policy, not elapsed-time emulation."""
        for _ in range(passes):
            self.cpu.run(0x1b00, stops=(0x1b18,))
            self.cpu.run(0x1b18, stops=(0x1b30,))
            self.cpu.run(0x34c0, limit=2000000)
            self.cpu.run(0x2d3c)
            self.cpu.run(0x2e94)
            self.cpu.run(0x3158, limit=2000000)
            self.cpu.run(0x23f0)
