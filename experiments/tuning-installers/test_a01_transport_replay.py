"""Transmitted-register sequence versus reply buffers, not hardware UART tests."""
import json
from pathlib import Path
import unittest

from a01_m32r_replay import BASE
from a01_session_replay import frame
from a01_transport_replay import audit, boot, transport_functions
from honda_writer_audit import inputs


class TransportReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _, cls.image = inputs()

    def test_saved_complete_register_sequences(self):
        saved = json.loads(Path(__file__).with_name('a01-transport-evidence.json').read_text())
        self.assertEqual(audit(self.image), saved)
        self.assertEqual(len(saved['exchanges']), 6)
        for row in saved['exchanges']:
            self.assertEqual(row['register_bytes'], row['reply_buffer'])
            self.assertFalse(row['tx_active'])
            self.assertEqual(row['interframe_counter'], 0)
            self.assertEqual(row['supplied_completion_events'], len(bytes.fromhex(row['reply_buffer'])))
        self.assertEqual(saved['exchanges'][3]['register_bytes'], '0e040ee0')

    def test_stalled_transmission_emits_only_first_byte(self):
        x = boot(self.image)
        row = x.boot_exchange(frame(0x7e, [1, 2]), completion_events=0)
        self.assertEqual(row['register_bytes'], '0e')
        self.assertTrue(row['tx_active'])
        with self.assertRaisesRegex(ValueError, 'still active'):
            x.boot_exchange(frame(0x7e, [1, 2]))

    def test_each_supplied_completion_advances_one_byte_then_cleanup(self):
        x = boot(self.image)
        row = x.boot_exchange(frame(0x7e, [1, 2]), completion_events=1)
        self.assertEqual(row['register_bytes'], '0e07')
        self.assertEqual(x.cpu.read(BASE+0x1d7), 2)
        while x.cpu.read(BASE+0x1d8):
            x.cpu.run(0x1a64, stops=(0x1b00,))
        # Application writes are earlier in the same sink, use final seven.
        self.assertEqual(bytes(w['value'] for w in x.uart_writes[-7:]).hex(), row['reply_buffer'])
        self.assertEqual(x.cpu.read(BASE+0x71c), 0)

    def test_malformed_requests_do_not_transmit(self):
        good = frame(0x7e, [1, 2])
        for raw in (good[:-1], good[:-1]+bytes([good[-1]^1]), frame(0x7e, [3, 2])):
            x = boot(self.image)
            count = len(x.uart_writes)
            self.assertIsNone(x.boot_exchange(raw))
            self.assertEqual(len(x.uart_writes), count)

    def test_completion_can_request_uart_reconfiguration(self):
        x = boot(self.image)
        x.cpu.write(BASE+0x1da, 1)
        x.cpu.write(BASE+0x1d3, 1)
        row = x.boot_exchange(frame(0x7e, [1, 2]))
        self.assertFalse(row['tx_active'])
        self.assertEqual(x.cpu.read(BASE+0x1da), 0)
        self.assertEqual(x.cpu.read(BASE+0x1cc), 1)

    def test_bound_inputs_and_instruction_bytes(self):
        for value in (-1, 257, True, None):
            with self.assertRaises(ValueError):
                boot(self.image).boot_exchange(frame(0x7e, [1, 2]), completion_events=value)
        for function in transport_functions().values():
            for row in function['instructions']:
                self.assertEqual(self.image[row['pc']:row['pc']+4].hex(), row['hex'])


if __name__ == '__main__':
    unittest.main()
