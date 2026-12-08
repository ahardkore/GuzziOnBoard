"""Offline target-state experiment with an EXPLICITLY SCRIPTED flash backend.

Block, queue, page programming/readback and checksum routines execute the pinned
A01 instructions. The selected flash-controller leaf services are modeled, NOT
captured or established hardware behavior. No transport or live target services.
"""
import hashlib
from a01_disassembly import IMAGE_SHA256
from a01_m32r_replay import BASE, Machine


def relocated_tables(image):
    """ROM 5204 -> RAM 808100, from copy loop 54A8..54C0 (preincrement st)."""
    if hashlib.sha256(image).hexdigest() != IMAGE_SHA256:
        raise ValueError('unreviewed table image')
    return {0x100+i: value for i, value in enumerate(image[0x5204:0x52cc])}


class ScriptedPersistent:
    """Hypothetical word EEPROM, immediate atomic word writes; NOT hardware."""
    def __init__(self, words, *, ignore_writes=False):
        if any(type(k) is not int or not 0 <= k < 256 or type(v) is not int
               or not 0 <= v <= 65535 for k, v in words.items()):
            raise ValueError('explicit EEPROM words required')
        self.words = dict(words)
        self.ignore_writes = ignore_writes
        self.writes = []
        self.bus_calls = 0

    def read(self, cpu):
        cpu.r[0] = self.words[cpu.r[4]]

    def write(self, cpu):
        index, value = cpu.r[4], cpu.r[5] & 65535
        if index not in self.words:
            raise ValueError('EEPROM write outside supplied words')
        self.writes.append((index, value))
        if not self.ignore_writes:
            self.words[index] = value

    def bus(self, cpu):
        self.bus_calls += 1

    def hooks(self):
        return {0x160c: self.read, 0x4120: self.read, 0x4320: self.write,
                0x3fb0: self.bus, 0x449c: self.bus, 0x4518: self.bus}

RANGES = ('write_gate', 'block', 'write_worker', 'write_complete', 'flash_page',
          'verify_start', 'verify_worker', 'sum_pages', 'verify_poll',
          'commit_start', 'finalize', 'boot_markers', 'tx_erase', 'tx_commit', 'final_worker',
          'erase_start', 'erase_setup', 'erase_worker', 'erase_metadata',
          'sector_lookup', 'erase_primitive', 'poll')


class ScriptedFlash:
    def __init__(self, image, *, program_result=1, poll_result=3,
                 read_result=1, corrupt_read_offset=None, sector_ends=None):
        if type(image) is not bytes or len(image) != 0x40000:
            raise ValueError('explicit 256 KiB initial flash required')
        self.data = bytearray(image)
        self.sector_ends = sector_ends
        self.erases = []
        self.program_result = program_result
        self.poll_result = poll_result
        self.read_result = read_result
        self.corrupt_read_offset = corrupt_read_offset
        self.programs = []
        self.reads = []

    def program_halfword(self, cpu):
        destination, source = cpu.r[4], cpu.r[5]
        if destination % 2 or not 0 <= destination <= len(self.data)-2:
            raise ValueError('out-of-range modeled halfword write')
        self.programs.append(destination)
        if self.program_result:
            value = cpu.read(source, 2)
            # Explicit NOR assumption: only clear bits; erase is NOT emulated.
            self.data[destination] &= value >> 8
            self.data[destination+1] &= value & 255
        cpu.r[0] = self.program_result

    def poll(self, cpu):
        cpu.r[0] = self.poll_result

    def read_page(self, cpu):
        destination, source = cpu.r[4], cpu.r[5]
        if not 0 <= source <= len(self.data)-256:
            raise ValueError('out-of-range modeled page read')
        self.reads.append(source)
        if self.read_result:
            for i, byte in enumerate(self.data[source:source+256]):
                if i == self.corrupt_read_offset:
                    byte ^= 1
                cpu.write(destination+i, byte)
        cpu.r[0] = self.read_result

    def ready(self, cpu):
        cpu.r[0] = 1

    def erase_sector(self, cpu):
        if self.sector_ends is None:
            raise ValueError('no explicit sector table')
        address = cpu.r[4]
        index = self.sector_ends.index(address)
        start = 0 if index == 0 else self.sector_ends[index-1]+2
        end = address+2
        if not 0 <= start < end <= len(self.data):
            raise ValueError('invalid modeled erase extent')
        self.erases.append((start, end))
        self.data[start:end] = bytes([255])*(end-start)

    def hooks(self):
        return {0x3e6c: self.ready, 0x3f40: self.erase_sector, 0x3ec8: self.program_halfword, 0x3f04: self.poll,
                0x3e80: self.read_page}


def explicit_test_ram(*, mode=1, transform=0, keys=(0, 0, 0)):
    """Hypothetical post-entry/post-erase RAM, NOT a reset-state derivation."""
    if mode not in (0, 1) or transform not in (0, 1):
        raise ValueError('invalid explicit mode')
    if len(keys) != 3 or any(type(k) is not int or not 0 <= k <= 255 for k in keys):
        raise ValueError('invalid explicit keys')
    # Deliberately restricted modeled RAM window; no absent memory default.
    ram = {i: 0 for i in range(0x1c0, 0x750)}
    ram.update({i: 255 for i in range(0x351, 0x651)})
    ram.update({6: 0xbd, 0x1e9: 1, 0x1fc: 1, 0x219: 1, 0x21f: 1,
                0x349: 1, 0x350: mode, 0x346: transform})
    for i, value in enumerate(keys):
        ram[0x1fd+i] = value
    expected = 0x600 if mode else 0
    ram[0x210], ram[0x211] = expected >> 8, expected & 255
    for i, value in enumerate((0x6000 if mode else 0).to_bytes(4, 'big')):
        ram[0x208+i] = value
    return ram


class ProgrammingExperiment:
    def __init__(self, ram, backend, *, persistent=None):
        self.backend = backend
        self.persistent = persistent
        hooks = backend.hooks()
        if persistent is not None:
            hooks.update(persistent.hooks())
        self.cpu = Machine(ram, ranges=RANGES, hooks=hooks)

    def command(self, frame):
        if type(frame) is not bytes or len(frame) < 5 or len(frame) != frame[1]:
            raise ValueError('bad explicit request extent')
        if frame[0] != 0x7e or frame[2] != 1 or sum(frame) & 255:
            raise ValueError('bad modeled request envelope')
        entries = {4: 0x32cc, 5: 0x3670, 6: 0x289c, 9: 0x2fb4, 10: 0x31d0, 12: 0x20c0, 13: 0x222c}
        if frame[3] not in entries:
            raise ValueError('command outside experiment')
        for i, value in enumerate(frame):
            self.cpu.write(BASE+0x670+i, value)
        self.cpu.run(entries[frame[3]])
        return self.cpu.read(BASE+0x65e)

    def tick_write(self):
        self.cpu.run(0x2d3c)
        self.cpu.run(0x2e94)

    def tick_verify(self):
        self.cpu.run(0x3158, limit=2000000)

    def tick_erase(self):
        self.cpu.run(0x34c0, limit=2000000)

    def tick_finalize(self):
        # Explicitly simulate the reviewed TX-completion action promotion.
        self.cpu.run(0x1b18, stops=(0x1b30,))
        self.cpu.run(0x23f0)

    def boot_marker_path(self):
        pc = self.cpu.run(0x184, stops=(0x52cc,))
        return 'programming_entry' if pc == 0x52cc else 'return_to_startup'

    def transmit_erase_ack(self):
        self.cpu.run(0x1b00, stops=(0x1b18,))
