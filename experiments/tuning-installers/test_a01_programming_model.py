"""Target instruction replay with explicitly hypothetical RAM/NOR services."""
import hashlib
import unittest

from a01_m32r_replay import BASE, Machine, decode
from a01_programming_model import (ProgrammingExperiment, ScriptedFlash,
                                   explicit_test_ram, ScriptedPersistent, relocated_tables)
from honda_writer_audit import inputs
from a01_stateful_audit import run_session, audit, request
import json
from pathlib import Path
from test_a01_block_front import packet


def short(command):
    body = bytes([0x7e, 5, 1, command])
    return body + bytes([-sum(body) & 255])


def data_packet(current, following, payload):
    body = current.to_bytes(2, 'big') + payload + following.to_bytes(2, 'big')
    frame = bytes([0x7e, 139, 1, 6]) + body + (-sum(body) & 65535).to_bytes(2, 'big')
    return frame + bytes([-sum(frame) & 255])


class ProgrammingModelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source, cls.image = inputs()
        session = run_session(cls.source, cls.image)
        cls.payloads = session['payloads']
        cls.initial = session['initial']
        cls.backend = session['backend']
        cls.experiment = session['experiment']
        cls.persistent = session['persistent']
        cls.statuses = session['statuses']
        cls.page_boundaries = session['boundaries']
        cls.erase_read_count = session['erase_read_count']
        cls.midpoint = session['midpoint']
        cls.steps = cls.experiment.cpu.steps

    def test_relocated_sector_table_and_metadata_index(self):
        tables = relocated_tables(self.image)
        ends = [int.from_bytes(bytes(tables[0x188+i+j] for j in range(4)), 'big')
                for i in range(0, 36, 4)]
        self.assertEqual(ends, [0x1ffe, 0x2ffe, 0x3ffe, 0x5ffe, 0x7ffe,
                               0xfffe, 0x1fffe, 0x2fffe, 0x3fffe])
        self.assertEqual(explicit_test_ram()[6], 0xbd)
        with self.assertRaises(ValueError):
            relocated_tables(self.image[:-1])

    def test_stateful_all_2048_frames_and_928_pages(self):
        self.assertEqual(self.statuses, [2]*2047+[0])
        self.assertEqual(self.page_boundaries, list(range(0x6100, 0x40001, 256)))
        self.assertEqual(len(self.backend.programs), 928*128)
        self.assertEqual(self.backend.reads[self.erase_read_count:], list(range(0x6000, 0x40000, 256)))
        self.assertEqual(self.backend.erases, [(0x6000, 0x8000), (0x8000, 0x10000),
                                              (0x10000, 0x20000), (0x20000, 0x30000),
                                              (0x30000, 0x40000)])
        self.assertEqual(bytes(self.backend.data), self.image)
        self.assertEqual(self.experiment.cpu.read(BASE+0x217), 1)
        self.assertEqual(self.experiment.cpu.read(BASE+0x22c), 0)
        self.assertEqual(self.experiment.cpu.read(BASE+0x21e), 0x40)

    def test_actual_aggregate_verify_worker(self):
        # Clone state so test ordering cannot affect the class's session state.
        backend = ScriptedFlash(bytes(self.backend.data))
        persistent = ScriptedPersistent(dict(self.persistent.words))
        x = ProgrammingExperiment(self.experiment.cpu.ram(), backend, persistent=persistent)
        self.assertEqual(x.command(short(10)), 0x12)
        self.assertEqual(x.command(short(9)), 0)
        self.assertEqual(x.command(short(10)), 1)
        x.tick_verify()
        self.assertEqual(x.command(short(10)), 0)
        self.assertEqual(backend.reads, list(range(0x6000, 0x40000, 256)))
        self.assertEqual(x.command(short(12)), 0)
        self.assertEqual(x.cpu.read(BASE+0x1d6), 1)
        # Final EEPROM/action worker has NOT run; 0F must not be invented.
        self.assertEqual(x.command(short(13)), 0x12)
        x.tick_finalize()
        self.assertEqual(x.command(short(13)), 0x0f)
        self.assertEqual((persistent.words[2], persistent.words[66]), (0x96, 0x96))
        boot = Machine({}, ranges=('boot_markers',), hooks=persistent.hooks())
        self.assertNotEqual(boot.run(0x184, stops=(0x52cc,)), 0x52cc)

    def test_both_transforms_nonzero_keys_all_byte_values(self):
        plain = bytes(range(256))
        for mode in (0, 1):
            keys = (0x93, 0x57, 0xe1)
            a, b, c = keys
            cipher = bytes((((value+a-b) & 255) ^ c) if mode == 0
                           else (((value+a) & 255) ^ ((b+c) & 255)) for value in plain)
            backend = ScriptedFlash(bytes([255])*0x40000)
            x = ProgrammingExperiment(explicit_test_ram(mode=0, transform=mode, keys=keys), backend)
            self.assertEqual(x.command(data_packet(0, 8, cipher[:128])), 2)
            x.tick_write()
            self.assertEqual(len(backend.programs), 0)  # ACK != persisted
            self.assertEqual(x.command(data_packet(8, 0, cipher[128:])), 0)
            x.tick_write()
            self.assertEqual(bytes(backend.data[:256]), plain)

    def test_queue_backpressure_rejection_expected_pointer(self):
        x = ProgrammingExperiment(explicit_test_ram(mode=0), ScriptedFlash(bytes([255])*0x40000))
        for i in range(4):
            self.assertEqual(x.command(packet(i*8, (i+1)*8, value=i)), 2)
        # No worker ticks: both staging slots full; this frame is rejected.
        self.assertEqual(x.command(packet(32, 40)), 3)
        self.assertEqual(x.cpu.read(BASE+0x65f, 2), 32)
        self.assertEqual(x.cpu.read(BASE+0x204), 6)
        self.assertEqual(len(x.backend.programs), 0)

    def test_scripted_program_poll_and_readback_failures_latch_fb(self):
        cases = ({'program_result': 0}, {'poll_result': 1}, {'read_result': 0},
                 {'corrupt_read_offset': 0}, {'corrupt_read_offset': 255})
        for fault in cases:
            backend = ScriptedFlash(bytes([255])*0x40000, **fault)
            x = ProgrammingExperiment(explicit_test_ram(mode=0), backend)
            x.command(packet(0, 8, value=42))
            x.command(packet(8, 16, value=43))
            x.tick_write()
            self.assertEqual(x.cpu.read(BASE+0x22c), 1, fault)
            self.assertEqual(x.cpu.read(BASE+0x21e), 0xfb, fault)
            self.assertEqual(x.command(packet(16, 24)), 0xfb, fault)
            self.assertEqual(x.cpu.read(BASE+0x217), 0)

    def test_checksum_failure_and_compensated_corruption(self):
        for compensated in (False, True):
            damaged = bytearray(self.image)
            # Pick non-edge values to avoid wraparound ambiguity.
            pos = next(i for i in range(0x6000, 0x3ffff) if damaged[i] < 255 and damaged[i+1] > 0)
            damaged[pos] += 1
            if compensated:
                damaged[pos+1] -= 1
            x = ProgrammingExperiment(self.experiment.cpu.ram(), ScriptedFlash(bytes(damaged)))
            x.command(short(9))
            x.tick_verify()
            self.assertEqual(x.command(short(10)), 0 if compensated else 13)
            self.assertEqual(x.command(short(12)), 0 if compensated else 13)
            self.assertNotEqual(hashlib.sha256(damaged).digest(), hashlib.sha256(self.image).digest())

    def test_restart_does_not_restore_expected_pointer_or_prove_recovery(self):
        backend = ScriptedFlash(self.initial)
        x = ProgrammingExperiment(explicit_test_ram(), backend)
        self.assertEqual(x.command(packet(0x600, 0x608)), 2)
        self.assertEqual(x.cpu.read(BASE+0x210, 2), 0x608)
        # Hypothetical RAM reinitialization loses the in-flight expected pointer.
        restarted = ProgrammingExperiment(explicit_test_ram(), backend)
        self.assertEqual(restarted.cpu.read(BASE+0x210, 2), 0x600)
        self.assertEqual(len(backend.programs), 0)
        self.assertEqual(bytes(backend.data), self.initial)

    def test_boot_marker_selector_all_reviewed_pairs(self):
        for first in (0x69, 0x96, 0, 0xffff):
            for second in (0x69, 0x96, 0, 0xffff):
                persistent = ScriptedPersistent({2: first, 66: second})
                cpu = Machine({}, ranges=('boot_markers',), hooks=persistent.hooks())
                target = cpu.run(0x184, stops=(0x52cc,))
                self.assertEqual(target == 0x52cc, first == second == 0x69)
        # The known in-progress state is still present after all page writes.
        cpu = Machine({}, ranges=('boot_markers',), hooks=self.persistent.hooks())
        self.assertEqual(cpu.run(0x184, stops=(0x52cc,)), 0x52cc)

    def test_finalization_persistent_write_failure(self):
        words = {i: 0 for i in range(256)}
        words[2] = words[66] = 0x69
        persistent = ScriptedPersistent(words, ignore_writes=True)
        ram = explicit_test_ram()
        ram[0x222] = 1  # Explicit successful-verification input for this fault test.
        x = ProgrammingExperiment(ram, ScriptedFlash(self.image), persistent=persistent)
        self.assertEqual(x.command(short(12)), 0)
        x.tick_finalize()
        self.assertEqual(x.command(short(13)), 0x0d)
        self.assertEqual((persistent.words[2], persistent.words[66]), (0x69, 0x69))

    def test_interrupt_at_each_modeled_sector_boundary(self):
        class PowerCut(Exception):
            pass

        class CutFlash(ScriptedFlash):
            def erase_sector(self, cpu):
                if cut == 0:
                    raise PowerCut()
                super().erase_sector(cpu)
                if len(self.erases) == cut:
                    raise PowerCut()

        for cut in range(6):
            ends = [int.from_bytes(self.image[i:i+4], 'big') for i in range(0x528c, 0x52b0, 4)]
            backend = CutFlash(self.image, sector_ends=ends)
            persistent = ScriptedPersistent({i: 0 for i in range(256)})
            persistent.words[2] = persistent.words[66] = 0x96
            ram = explicit_test_ram()
            ram.update(relocated_tables(self.image))
            ram[0x219] = ram[0x21f] = 0
            x = ProgrammingExperiment(ram, backend, persistent=persistent)
            frame = bytes([0x7e, 6, 1, 4, 255])
            frame += bytes([-sum(frame) & 255])
            self.assertEqual(x.command(frame), 0)
            x.tick_erase()  # No TX completion, so no erase is scheduled.
            self.assertEqual(backend.erases, [])
            x.transmit_erase_ack()
            x.tick_erase()  # Initialization pass.
            with self.assertRaises(PowerCut):
                x.tick_erase()
            self.assertEqual(len(backend.erases), cut)
            self.assertEqual(bytes(backend.data[:0x6000]), self.image[:0x6000])
            self.assertEqual((persistent.words[2], persistent.words[66]), (0x69, 0x69))
            reboot = Machine({}, ranges=('boot_markers',), hooks=persistent.hooks())
            self.assertEqual(reboot.run(0x184, stops=(0x52cc,)), 0x52cc)

    def test_rejected_marker_writes_prevent_erase(self):
        persistent = ScriptedPersistent({i: 0x96 for i in range(256)}, ignore_writes=True)
        ram = explicit_test_ram()
        ram.update(relocated_tables(self.image))
        ram[0x219] = ram[0x21f] = 0
        ends = [int.from_bytes(self.image[i:i+4], 'big') for i in range(0x528c, 0x52b0, 4)]
        backend = ScriptedFlash(self.image, sector_ends=ends)
        x = ProgrammingExperiment(ram, backend, persistent=persistent)
        frame = bytes([0x7e, 6, 1, 4, 255])
        frame += bytes([-sum(frame) & 255])
        x.command(frame)
        x.transmit_erase_ack()
        x.tick_erase()
        x.tick_erase()
        self.assertEqual(backend.erases, [])
        self.assertEqual(x.command(short(5)), 0xfa)

    def test_reprogram_after_modeled_interruption(self):
        damaged = bytearray(self.midpoint)
        damaged[0x20000:0x20002] = b'\x12\x34'  # Partial next page, not stock.
        persistent = ScriptedPersistent(dict(self.persistent.words))
        boot = Machine({}, ranges=('boot_markers',), hooks=persistent.hooks())
        self.assertEqual(boot.run(0x184, stops=(0x52cc,)), 0x52cc)
        ends = [int.from_bytes(self.image[i:i+4], 'big') for i in range(0x528c, 0x52b0, 4)]
        ram = explicit_test_ram()
        ram.update(relocated_tables(self.image))
        ram[0x219] = ram[0x21f] = 0
        # Post-entry session/authentication RAM is supplied again, not established
        # by reaching the boot selector; this is conditional modeled recovery.
        x = ProgrammingExperiment(ram, ScriptedFlash(bytes(damaged), sector_ends=ends),
                                  persistent=persistent)
        self.assertEqual(x.command(request(4, b'\xff')), 0)
        x.transmit_erase_ack()
        for _ in range(3):
            x.tick_erase()
        for payload in self.payloads:
            raw = bytes([0x7e, 139]+payload)
            x.command(raw+bytes([-sum(raw) & 255]))
            x.tick_write()
        x.command(request(9))
        x.tick_verify()
        self.assertEqual(x.command(request(10)), 0)
        self.assertEqual(x.command(request(12)), 0)
        x.tick_finalize()
        self.assertEqual(x.command(request(13)), 15)
        self.assertEqual(bytes(x.backend.data), self.image)

    def test_saved_stateful_evidence(self):
        expected = json.loads(Path(__file__).with_name('a01-stateful-evidence.json').read_text())
        self.assertEqual(audit(self.source, self.image), expected)
        for key in ('physical_validation', 'captured_programming_session',
                    'electrical_recovery_established', 'live_programming_enabled'):
            self.assertFalse(expected[key])

    def test_fail_closed_unsupported_memory_calls_and_stalls(self):
        with self.assertRaises(ValueError):
            decode('rte')
        cpu = Machine({}, ranges=('write_worker',))
        with self.assertRaises(KeyError):
            cpu.run(0x2d3c)
        with self.assertRaises(ValueError):
            cpu.write(0, 1)
        for frame in (b'', b'\x7e', short(8)):
            with self.assertRaises(ValueError):
                self.experiment.command(frame)
        # No fabricated interrupt decrements the firmware timer during a busy poll.
        backend = ScriptedFlash(bytes([255])*0x40000, poll_result=0)
        x = ProgrammingExperiment(explicit_test_ram(mode=0), backend)
        x.command(packet(0, 8))
        x.command(packet(8, 16))
        with self.assertRaisesRegex(ValueError, 'budget'):
            x.cpu.run(0x2d3c, limit=10000)


if __name__ == '__main__':
    unittest.main()
