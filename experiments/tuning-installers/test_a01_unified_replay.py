"""Continuous offline integration, including explicit event and fault boundaries."""
import json
from pathlib import Path
import unittest

from a01_m32r_replay import BASE
from a01_persistence_cuts import audit as cut_audit
from a01_relocated_replay import DELTA
from a01_session_replay import frame
from a01_tuner_bridge import Bridge
from a01_unified_replay import UnifiedExperiment, audit, unified_functions
from honda_writer_audit import inputs


class UnifiedReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source, cls.image = inputs()
        cls.report = audit(cls.source, cls.image)

    def boot(self):
        bridge = Bridge(self.source, self.image, target_factory=UnifiedExperiment)
        bridge.send_command([0xfe], [0x72], retries=0)
        bridge.functions['do_init_write'](bridge)
        return bridge.target

    def test_saved_continuous_tuner_evidence(self):
        saved = json.loads(Path(__file__).with_name('a01-unified-evidence.json').read_text())
        self.assertEqual(self.report, saved)
        self.assertEqual(saved['exchanges'], 3098)
        self.assertTrue(saved['output_equals_input'])
        self.assertFalse(saved['machine_replaced'])
        self.assertFalse(saved['post_entry_ram_seeded'])
        self.assertFalse(saved['programming_rom_fallback'])
        self.assertFalse(saved['timer_expiry_directly_written'])
        self.assertTrue(saved['reset_ram_routine_executed'])
        self.assertEqual(saved['startup']['incoming_link'], 0x65a0)
        self.assertEqual(saved['startup']['saved_link'], 0x65a0)
        self.assertEqual(saved['startup']['timer_714_before_ticks'], 0x66)
        self.assertEqual(saved['events']['timer'], 2040)
        self.assertEqual(saved['markers_before_verify'], [0x96, 0x96])
        self.assertEqual(saved['last_exchange']['reply'], '0e05010fdd')

    def test_ram_clear_before_application_and_no_preloaded_tables(self):
        x = UnifiedExperiment(self.image, diagnostic_ready=False)
        self.assertEqual(x.cpu.read(BASE+0x100, 4), 0)
        self.assertEqual(x.cpu.read(0x807f90, 4), 0x804000)
        self.assertEqual(x.cpu.read(BASE+0x6fc), 0)
        self.assertEqual(x.cpu.read(BASE-13744), 0)
        with self.assertRaises(ValueError):
            x.boot_request(frame(0x7e, [1, 2]))

    def test_firmware_ticks_expire_timer_without_underflow(self):
        x = self.boot()
        self.assertEqual(x.cpu.read(BASE+0x714), 0x66)
        with self.assertRaisesRegex(ValueError, 'did not expire'):
            x.idle_until(0x714, budget=1)
        x.idle_until(0x714)
        self.assertEqual(x.events['timer'], 2040)
        x.tick(20)
        self.assertEqual(x.cpu.read(BASE+0x714), 0)

    def test_malformed_rx_and_error_sample_do_not_produce_reply(self):
        good = frame(0x7e, [1, 2])
        for raw in (good[:-1], good[:-1]+bytes([good[-1]^1])):
            x = self.boot()
            self.assertIsNone(x.boot_request(raw))
        x = self.boot()
        x.rx_error = True
        self.assertIsNone(x.boot_request(good))

    def test_relocated_fetch_and_no_direct_buffer_return(self):
        x = self.boot()
        x.idle_until(0x714)
        before = len(x.uart_writes)
        reply = x.boot_request(frame(0x7e, [1, 2]))
        self.assertEqual(reply, bytes(w['value'] for w in x.uart_writes[before:]))
        self.assertEqual(len(reply), 7)
        x.cpu.write(0x19f4+DELTA, 0, 4)
        with self.assertRaisesRegex(ValueError, 'bytes changed'):
            x.boot_request(frame(0x7e, [1, 2]))

    def test_explicit_event_bounds_and_tx_stall(self):
        x = self.boot()
        for bad in (True, -1, 4097):
            with self.assertRaises(ValueError):
                x.tick(bad)
        x.cpu.write(BASE+0x1d8, 1)
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            x.boot_request(frame(0x7e, [1, 2]))

    def test_injected_partial_persistence_and_selector(self):
        saved = json.loads(Path(__file__).with_name('a01-persistence-cut-evidence.json').read_text())
        self.assertEqual(cut_audit(), saved)
        self.assertEqual(len(saved['cases']), 16)
        for case in saved['cases']:
            pair = case['persistent_pair']
            self.assertEqual(case['forced_programming'], pair == [0x69, 0x69])
            self.assertEqual(case['marker_error_flags'], [0, 0] if case['forced_programming'] else
                             [int(pair[0] != 0x96), int(pair[1] != 0x96)])
        mixed = next(c for c in saved['cases'] if c['requested'] == 0x69
                     and c['cut_write'] == 2 and c['applied_mask'] == 0)
        self.assertEqual(mixed['persistent_pair'], [0x69, 0x96])
        self.assertFalse(mixed['forced_programming'])

    def test_fixture_bytes(self):
        for function in unified_functions().values():
            for row in function['instructions']:
                self.assertEqual(self.image[row['pc']:row['pc']+4].hex(), row['hex'])


if __name__ == '__main__':
    unittest.main()
