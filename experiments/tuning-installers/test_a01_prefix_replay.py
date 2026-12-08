"""Search-derived control semantics and continuous prefix/init regressions."""
import json
from pathlib import Path
import unittest

from a01_m32r_replay import Machine
from a01_prefix_replay import audit, prefix_functions, replay_prefix
from honda_writer_audit import inputs


class PrefixReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.image = inputs()

    def test_saved_prefix_and_initializer(self):
        saved = json.loads(Path(__file__).with_name('a01-prefix-evidence.json').read_text())
        self.assertEqual(audit(self.image), saved)
        for row in saved['cases'][:2]:
            self.assertEqual(row['endpoint'], 0x806ec4)
            self.assertEqual(row['stack_at_ram_entry'], 0x80a000)
            self.assertEqual(row['stack_at_endpoint'], 0x809ffc)
            self.assertEqual(row['spu'], 0x809c00)
            self.assertEqual(row['psw'], 0)
            self.assertEqual(row['handoff_mode'], 1)
            self.assertEqual(row['timer_714'], 0x66)
            self.assertTrue(row['mmio_writes'])
        for row in saved['cases'][2:]:
            self.assertEqual(row['endpoint'], 0x5514)

    def test_stack_bank_switch_and_active_stack_writes(self):
        cpu = Machine({}, ranges=(), functions={},
                      control_state={'psw': 0, 'spi': 0x809000, 'spu': 0x808000})
        self.assertEqual(cpu.r[15], 0x809000)
        cpu.control_write('spu', 0x809c00)
        self.assertEqual(cpu.r[15], 0x809000)
        cpu.control_write('psw', 0x81)
        self.assertEqual(cpu.r[15], 0x809c00)
        self.assertEqual(cpu.control_read('spi'), 0x809000)
        self.assertEqual(cpu.control_read('cbr'), 1)
        cpu.control_write('spu', 0x809bf0)
        self.assertEqual(cpu.r[15], 0x809bf0)
        cpu.control_write('psw', 0)
        self.assertEqual(cpu.r[15], 0x809000)
        self.assertEqual(cpu.control_read('spu'), 0x809bf0)

    def test_psw_visible_bits_and_fail_closed_control_state(self):
        cpu = Machine({}, ranges=(), functions={})
        with self.assertRaises(ValueError):
            cpu.control_read('psw')
        with self.assertRaises(ValueError):
            cpu.control_write('psw', 0)
        with self.assertRaises(ValueError):
            Machine({}, ranges=(), functions={}, control_state={'psw': 0})
        cpu = Machine({}, ranges=(), functions={},
                      control_state={'psw': 0xffff, 'spi': 0, 'spu': 0})
        self.assertEqual(cpu.control_read('psw'), 0xc1c1)

    def test_prefix_fixture_bytes(self):
        for function in prefix_functions().values():
            for row in function['instructions']:
                self.assertEqual(self.image[row['pc']:row['pc']+4].hex(), row['hex'])
        for bad in (True, -1, 256):
            with self.assertRaises(ValueError):
                replay_prefix(self.image, gate_7e0=bad, gate_708=0)
        with self.assertRaises(ValueError):
            replay_prefix(self.image[:-1], gate_7e0=1, gate_708=0)


if __name__ == '__main__':
    unittest.main()
