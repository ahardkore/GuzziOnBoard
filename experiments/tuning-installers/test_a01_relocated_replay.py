"""Relocated instruction identity, PC-relative execution and negative boundaries."""
import copy
import json
from pathlib import Path
import unittest

from a01_m32r_replay import BASE
from a01_relocated_replay import DELTA, SOURCE_START, SOURCE_END, audit, prepare
from a01_startup_replay import replay, startup_functions
from honda_writer_audit import inputs


class RelocatedReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.image = inputs()

    def cpu(self):
        cpu, _ = replay(self.image, gate_7e0=1, gate_708=0, ram_fill=0)
        return cpu

    def test_saved_relocated_and_rom_parity(self):
        saved = json.loads(Path(__file__).with_name('a01-relocated-evidence.json').read_text())
        self.assertEqual(audit(self.image), saved)
        for case in saved['cases']:
            logical, relocated = case['runs']
            self.assertTrue(case['ram_equal'])
            self.assertEqual(logical['initializer_instruction_words'], relocated['initializer_instruction_words'])
            self.assertEqual(relocated['endpoint'], 0x4800+DELTA)
            self.assertIn(0x4120+DELTA, relocated['calls'])
            self.assertNotIn(0x4120, relocated['calls'])
            self.assertEqual(relocated['state']['0x714'], 0x66)
            self.assertEqual(relocated['state']['0x6fc'], 1)

    def test_relative_targets_rebased_absolute_constants_not_rebased(self):
        cpu = self.cpu()
        prepare(cpu, self.image)
        self.assertEqual(cpu.code[0x4684+DELTA], (('push', 14), ('bl', 0x4698+DELTA)))
        self.assertEqual(cpu.code[0x47ec+DELTA], (('ld24', 0, 0x3ff30),))
        cpu.run(0x4684+DELTA, stops=(0x4800+DELTA,), trace=True)
        self.assertTrue(all(pc >= 0x804004 for pc in cpu.last_trace))
        self.assertEqual(cpu.read(BASE+0x350), self.image[0x3ff30] & 1)
        self.assertEqual(cpu.r[15], 0x900000-4)  # initializer frame still active at loop entry
        self.assertEqual(cpu.read(cpu.r[15], 4), 0xfffffffc)

    def test_mutated_copied_bytes_reject_installation_atomically(self):
        cpu = self.cpu()
        cpu.write(0x47fc+DELTA, 0, 4)
        before = dict(cpu.code)
        with self.assertRaisesRegex(ValueError, 'bytes disagree'):
            prepare(cpu, self.image)
        self.assertEqual(cpu.code, before)
        self.assertFalse(cpu.code_bytes)

    def test_mutation_after_install_fails_at_fetch(self):
        cpu = self.cpu()
        prepare(cpu, self.image)
        cpu.write(0x4684+DELTA, 0, 4)
        with self.assertRaisesRegex(ValueError, 'instruction bytes changed'):
            cpu.run(0x4684+DELTA, stops=(0x4800+DELTA,))

    def test_missing_scripted_relocated_leaf_fails_closed(self):
        cpu = self.cpu()
        prepare(cpu, self.image, scripted_eeprom=False)
        with self.assertRaisesRegex(ValueError, 'outside reviewed code'):
            cpu.run(0x4684+DELTA, stops=(0x4800+DELTA,))
        self.assertIn(0x4120+DELTA, cpu.calls)

    def test_invalid_image_and_unbound_worker_loop(self):
        cpu = self.cpu()
        with self.assertRaisesRegex(ValueError, 'unreviewed image'):
            prepare(cpu, self.image[:-1])
        prepare(cpu, self.image)
        with self.assertRaisesRegex(ValueError, 'outside reviewed code'):
            cpu.run(0x4800+DELTA)

    def test_relative_target_must_be_within_copied_extent(self):
        cpu = self.cpu()
        functions = {'x': copy.deepcopy(startup_functions()['program_init'])}
        # Alter decoded producer to test target-extent validation, not firmware RE.
        cpu.code[0x4684] = (('bl', SOURCE_END),)
        before = dict(cpu.code)
        with self.assertRaisesRegex(ValueError, 'target outside'):
            cpu.install_relocated(functions, source_start=SOURCE_START,
                                  source_end=SOURCE_END, delta=DELTA)
        self.assertEqual(cpu.code, before)
        self.assertFalse(cpu.code_bytes)


if __name__ == '__main__':
    unittest.main()
