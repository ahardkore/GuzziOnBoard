"""Startup-tail evidence; deliberately separate from full reset claims."""
import json
from pathlib import Path
import unittest

from a01_m32r_replay import BASE, Machine, decode
from a01_startup_replay import audit, initialize, replay, startup_functions
from honda_writer_audit import inputs


class StartupReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.image = inputs()

    def test_saved_gate_matrix_and_copy_evidence(self):
        saved = json.loads(Path(__file__).with_name('a01-startup-evidence.json').read_text())
        self.assertEqual(audit(self.image), saved)
        for case in saved['cases']:
            a, b = case['inputs']['gate_7e0'], case['inputs']['gate_708']
            self.assertEqual(case['endpoint'], 0x806d48 if a & 1 and not b & 0xc0 else 0x5514)
            self.assertTrue(all(c['matches_image'] for c in case['copies']))
            self.assertTrue(case['boot_mode_preserved'])
            self.assertFalse(case['relocated_code_executed'])

    def test_copy_boundaries_and_nonzero_surrounding_ram(self):
        cpu, _ = replay(self.image, gate_7e0=1, gate_708=0)
        for address in (0x8078c4, 0x8080ff, 0x8081c8, BASE+0x6fc):
            self.assertEqual(cpu.read(address), 0xa5)
        self.assertEqual(cpu.read(0x804004, 4), int.from_bytes(self.image[0x1940:0x1944], 'big'))
        self.assertEqual(cpu.read(0x8078c0, 4), int.from_bytes(self.image[0x51fc:0x5200], 'big'))
        # The RAM branch target aliases ROM 4684, not the following instruction.
        self.assertEqual(cpu.read(0x806d48, 4), int.from_bytes(self.image[0x4684:0x4688], 'big'))

    def test_logical_initializer_and_preserved_handoff_flag(self):
        cpu, _ = replay(self.image, gate_7e0=1, gate_708=0, ram_fill=0)
        cpu.write(BASE+0x6fc, 1)
        self.assertEqual(initialize(cpu, self.image), 0x4800)
        for offset, expected in ((6, 0xbd), (8, 1), (0x34f, 1), (0x350, 1),
                                 (0x66e, 1), (0x718, 55), (0x6fc, 1)):
            self.assertEqual(cpu.read(BASE+offset), expected)
        self.assertEqual(cpu.read(BASE, 4), 0)
        self.assertEqual(cpu.read(BASE+0x1e9), 0)
        self.assertEqual(cpu.read(BASE+0x346), 0)

    def test_explicit_inherited_mode_changes_initializer(self):
        cpu, _ = replay(self.image, gate_7e0=1, gate_708=0, ram_fill=0)
        cpu.write(BASE+0x1c8, 1)
        initialize(cpu, self.image)
        self.assertEqual(cpu.read(BASE+0x1e9), 1)
        self.assertEqual(cpu.read(BASE+0x346), 1)

    def test_initialization_does_not_clear_all_ram(self):
        cpu, _ = replay(self.image, gate_7e0=1, gate_708=0, ram_fill=0xa5)
        initialize(cpu, self.image)
        self.assertEqual(cpu.read(BASE+0x6fc), 0xa5)
        self.assertEqual(cpu.read(BASE+0x714), 0x66)
        self.assertEqual(cpu.read(BASE+0x1e9), 1)

    def test_watchdog_sample_and_fail_closed_inputs(self):
        _, result = replay(self.image, gate_7e0=1, gate_708=0, watchdog=0xa5)
        self.assertEqual(result['watchdog_writes'][0]['value'], 0xb5)
        for bad in (True, -1, 256, None):
            with self.assertRaises(ValueError):
                replay(self.image, gate_7e0=bad, gate_708=0)
        with self.assertRaises(ValueError):
            replay(self.image[:-1], gate_7e0=1, gate_708=0)

    def test_fixture_bytes_and_update_mode_bounds(self):
        for f in startup_functions().values():
            for row in f['instructions']:
                self.assertEqual(self.image[row['pc']:row['pc']+4].hex(), row['hex'])
        self.assertEqual(decode('ld r0,@r5+'), ('ld_update', 0, 5))
        self.assertEqual(decode('st r0,@+r4'), ('st_update', 0, 4))
        for text in ('ld r0,@+r5', 'st r0,@r4+'):
            with self.assertRaises(ValueError):
                decode(text)
        # Aliased register-update semantics are deliberately outside this subset.
        funcs = {'x': {'instructions': [{'pc': 0, 'asm': 'ld r0,@r0+'}]}}
        cpu = Machine({}, ranges=('x',), functions=funcs)
        with self.assertRaisesRegex(ValueError, 'aliased'):
            cpu.run(0)


if __name__ == '__main__':
    unittest.main()
