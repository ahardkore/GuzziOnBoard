"""Single-state tuner/application/startup/relocated UART and worker experiment.

Explicit successful controller/EEPROM and register-file MMIO model. Timer and
UART events are host inputs, but firmware performs timer decrement and IRQ work.
No physical timing, peripheral-side-effect or recovery guarantee is implied.
"""
from collections import Counter
import hashlib
import json
from pathlib import Path

from a01_m32r_replay import BASE
from a01_prefix_replay import configure_prefix, prefix_functions
from a01_relocated_replay import DELTA
from a01_session_replay import SessionExperiment
from a01_transport_replay import transport_functions
from a01_tuner_bridge import Bridge

FIXTURE = Path(__file__).with_name('a01-unified-functions.json')
FIXTURE_SHA256 = '316521b53cbd06a6469d3c37d2680ecd476f9d2be6dc4336e4c3f793c6c9f929'


def unified_functions():
    raw = FIXTURE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != FIXTURE_SHA256:
        raise ValueError('unreviewed unified fixture')
    return {**transport_functions(), **prefix_functions(), **json.loads(raw)['functions']}


class UnifiedExperiment(SessionExperiment):
    def instruction_functions(self):
        return unified_functions()

    def initial_ram(self, image):
        # No pre-relocated tables or post-entry boot constants.
        return {i: 0xa5 for i in range(-0x4000, 0x2000)}

    def machine_options(self):
        return {'control_state': {'psw': 0, 'spi': 0x809000, 'spu': 0x808800}}

    def __init__(self, image, **kwargs):
        super().__init__(image, **kwargs)
        self.entered = False
        self.events = Counter()
        self.register_writes = Counter()
        self.startup = {}
        self.last_exchange = None
        self.rx_error = False
        cpu = self.cpu
        cpu.run(0x10f4)  # Real RAM test/clear instructions, starting from A5 bytes.
        configure_prefix(cpu, image, [], gate_7e0=1, gate_708=0)
        # Exact MMIO constants in reviewed ranges, no absent peripheral default.
        addresses = set(cpu.write_hooks)-{0x800132}
        for function in self.instruction_functions().values():
            for row in function['instructions']:
                for instruction in row['asm'].split(' -> '):
                    if instruction.startswith('ld24 '):
                        value = int(instruction.split(',')[-1].split(' ')[0], 16)
                        if 0x800000 <= value < 0x804000:
                            addresses.add(value)
        def sink(address):
            def write(value, width):
                if width not in (1, 2):
                    raise ValueError('unreviewed MMIO write width')
                self.register_writes[(address, width)] += 1
                for i, byte in enumerate(value.to_bytes(width, 'big')):
                    cpu.memory[address+i] = byte
            return write
        addresses.discard(0x800132)  # Dedicated UART trace sink owns this register.
        for address in addresses:
            cpu.memory.setdefault(address, 0)
            cpu.write_hooks[address] = sink(address)
        # Source sample hook now observes event count, not a fixed key seed.
        cpu.hooks[0x19e8] = lambda machine: machine.r.__setitem__(0, self.events['timer'])

    def enter_programming(self):
        cpu = self.cpu
        if self.handoff() != 0x52cc:
            raise ValueError('application authentication did not produce handoff')
        # The BL at 659C produced LR=65A0. Preserve it through startup.
        incoming_link = cpu.r[14]
        endpoint = cpu.run(0x52cc, stops=(0x806d48, 0x5514), reset_link=False)
        if endpoint != 0x806d48:
            raise ValueError('startup peripheral gate rejected entry')
        functions = {name: f for name, f in self.instruction_functions().items()
                     if 0x1940 <= f['start'] and f['end'] <= 0x5200}
        cpu.install_relocated(functions, source_start=0x1940, source_end=0x5200, delta=DELTA)
        for address, hook in list(cpu.hooks.items()):
            if 0x1940 <= address < 0x5200:
                cpu.hooks[address+DELTA] = hook
        # Only the actual external ROM constants referenced by initializer.
        for address in (0x3ff30, *range(0x3ff50, 0x3ff56)):
            cpu.memory[address] = self.image[address]
        cpu.run(endpoint, stops=(0x4800+DELTA,), reset_link=False)
        self.startup = {'incoming_link': incoming_link, 'saved_link': cpu.read(cpu.r[15], 4),
                        'spi': cpu.control_read('spi'), 'spu': cpu.control_read('spu'),
                        'timer_714_before_ticks': cpu.read(BASE+0x714),
                        'handoff_mode': cpu.read(BASE+0x6fc)}
        # Enter the actual main-loop frame, then retain it between service slices.
        cpu.run(0x4800+DELTA, stops=(0x4804+DELTA,), reset_link=False)
        self.entered = True
        self.program_calls_start = len(cpu.calls)
        self.service(1)
        return 0x52cc

    def tick(self, count=1):
        if type(count) is not int or not 0 <= count <= 4096:
            raise ValueError('bounded explicit timer events required')
        for _ in range(count):
            self.events['timer'] += 1
            self.cpu.run(0x4fec+DELTA)

    def idle_until(self, offset, *, budget=4096):
        for _ in range(budget):
            if not self.cpu.read(BASE+offset):
                return
            self.tick()
        raise ValueError('timer did not expire within supplied event budget')

    def service(self, passes=3):
        if type(passes) is not int or not 0 <= passes <= 100:
            raise ValueError('bounded explicit worker passes required')
        if not self.entered:
            raise ValueError('workers before programming entry')
        for _ in range(passes):
            self.cpu.run(0x4804+DELTA, stops=(0x4820+DELTA,), limit=2000000)
            self.events['worker_pass'] += 1

    def uart_event(self, byte):
        if type(byte) is not int or not 0 <= byte <= 255:
            raise ValueError('explicit UART byte required')
        self.cpu.memory[0x800135] = byte
        # Explicit error-free received byte; error samples are separately testable.
        self.cpu.memory[0x800136] = int(self.rx_error)
        self.events['uart'] += 1
        self.cpu.run(0x19f4+DELTA)

    def boot_request(self, raw):
        if type(raw) is not bytes or not raw:
            raise ValueError('explicit request bytes required')
        if not self.entered:
            raise ValueError('boot bytes before entry')
        cpu = self.cpu
        if cpu.read(BASE+0x1d8):
            raise ValueError('previous transmission incomplete')
        # Firmware ticks replace direct writes of zero to timers 714 and 71C.
        self.idle_until(0x714)
        self.idle_until(0x71c)
        begin = len(self.uart_writes)
        for byte in raw:
            self.uart_event(byte)
        if len(self.uart_writes) == begin:
            self.last_exchange = {'request': raw.hex(), 'reply': None}
            return None
        for _ in range(256):
            if not cpu.read(BASE+0x1d8):
                break
            # Successful echo/completion input; receiver IRQ executes TX progress.
            self.uart_event(self.uart_writes[-1]['value'])
        else:
            raise ValueError('UART completion budget exhausted')
        writes = self.uart_writes[begin:]
        if any(w['width'] != 2 or not 0 <= w['value'] <= 255 for w in writes):
            raise ValueError('unreviewed transmit-register value')
        reply = bytes(w['value'] for w in writes)
        length = cpu.read(BASE+0x65c)
        if reply != bytes(cpu.read(BASE+0x65b+i) for i in range(length)):
            raise ValueError('UART sequence differs from target reply')
        self.last_exchange = {'request': raw.hex(), 'reply': reply.hex()}
        return reply


def audit(source, image):
    bridge = Bridge(source, image, target_factory=UnifiedExperiment)
    target = bridge.target
    cpu_identity = id(target.cpu)
    bridge.send_command([0xfe], [0x72], retries=0)
    bridge.functions['do_init_write'](bridge)
    bridge.functions['do_erase'](bridge)
    bridge.functions['do_write_flash'](bridge, image)
    before = [target.persistent.words[2], target.persistent.words[66]]
    bridge.functions['do_post_write'](bridge)
    if id(target.cpu) != cpu_identity:
        raise ValueError('target machine replaced')
    output = bytes(bridge.flash.data)
    if any(0x1940 <= address < 0x5200 for address in target.cpu.calls[target.program_calls_start:]):
        raise ValueError('programming fell back to ROM analysis addresses')
    if output != image:
        raise ValueError('programmed image differs')
    return {'schema': 1, 'evidence_kind': 'single-state application entry/startup/relocated programming/UART IRQ replay',
            'fixture_sha256': FIXTURE_SHA256,
            'image_sha256': hashlib.sha256(image).hexdigest(),
            'source_sha256': hashlib.sha256(source).hexdigest(),
            'exchanges': len(bridge.exchanges), 'startup': target.startup,
            'events': dict(target.events), 'uart_register_writes': len(target.uart_writes),
            'last_exchange': target.last_exchange, 'markers_before_verify': before,
            'output_sha256': hashlib.sha256(output).hexdigest(), 'output_equals_input': True,
            'machine_replaced': False, 'post_entry_ram_seeded': False, 'reset_ram_routine_executed': True,
            'programming_rom_fallback': False,
            'timer_expiry_directly_written': False,
            'assumptions': ['firmware RAM-test/clear executed; application peripheral entry state explicit, not full reset',
                            'explicit successful peripheral register-file and gate samples',
                            'external timer/UART events; no wall-clock or IRQ priority model',
                            'three actual main-loop service slices after each boot request',
                            'successful scripted flash controller and atomic EEPROM services'],
            'hardware_access': False, 'electrical_recovery_established': False}


if __name__ == '__main__':
    from honda_writer_audit import inputs
    print(json.dumps(audit(*inputs()), indent=2))
