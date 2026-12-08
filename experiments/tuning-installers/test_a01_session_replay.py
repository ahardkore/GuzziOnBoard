"""Actual tuner-source/target-instruction integration, explicitly modeled I/O."""
import json
from pathlib import Path
import unittest

from a01_m32r_replay import BASE
from a01_programming_model import ScriptedFlash
from a01_session_replay import SessionExperiment, frame, session_functions
from a01_tuner_bridge import audit, tuner_functions
from honda_writer_audit import inputs


class SessionReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source, cls.image = inputs()
        cls.report = audit(cls.source, cls.image)

    def boot(self, **kwargs):
        x = SessionExperiment(self.image, **kwargs)
        self.assertIsNotNone(x.application_request(frame(0x7d, [1, 2, 80, 71, 77])))
        self.assertIsNotNone(x.application_request(frame(0x7d, [1, 3, 45, 70, 73])))
        self.assertEqual(x.handoff(), 0x52cc)
        x.initialize_boot_inputs()
        return x

    def test_saved_complete_source_target_evidence(self):
        saved = json.loads(Path(__file__).with_name('a01-session-evidence.json').read_text())
        self.assertEqual(self.report, saved)
        self.assertEqual(saved['exchanges'], 3098)
        self.assertEqual(saved['boot_command_counts']['6'], 2048)
        self.assertEqual(saved['boot_command_counts']['8'], 1024)
        self.assertTrue(saved['application_handoff_reached'])
        self.assertTrue(saved['output_equals_input'])
        final = next(x for x in saved['nonbulk_exchanges'] if x['request'] == '7e05010d6f')
        self.assertEqual(final['reply'], '0e050d0fd1')
        self.assertFalse(saved['hardware_access'])
        self.assertFalse(saved['captured_traffic'])
        self.assertFalse(saved['electrical_recovery_established'])

    def test_actual_wake_sets_diagnostic_ready_from_zero(self):
        x = SessionExperiment(self.image, diagnostic_ready=False)
        self.assertEqual(x.cpu.read(BASE-13744), 0)
        self.assertIsNone(x.application_request(frame(0x7d, [1, 2, 80, 71, 77])))
        reply = x.application_request(frame(0xfe, [0x72]))
        self.assertEqual(reply.hex(), '0e04727c')
        self.assertEqual(x.cpu.read(BASE-13744), 1)
        self.assertEqual(x.application_request(frame(0x7d, [1, 2, 80, 71, 77])).hex(), '0d050200ec')

    def test_actual_keepalive_changes_markers_before_verify(self):
        # This deliberately differs from the older block-only packet experiment.
        self.assertEqual(self.report['last_keepalive']['request'], '7e05010874')
        self.assertEqual(self.report['last_keepalive']['reply'], '0e050800e5')
        self.assertEqual(self.report['markers_after_writer_before_verify'], [0x96, 0x96])

    def test_application_auth_requires_both_ordered_literals(self):
        x = SessionExperiment(self.image)
        self.assertEqual(x.application_request(frame(0x7d, [1, 3, 45, 70, 73])).hex(), '0d05031fcc')
        self.assertEqual(x.handoff(), 0x65a0)
        self.assertEqual(x.application_request(frame(0x7d, [1, 2, 80, 71, 77])).hex(), '0d050200ec')
        self.assertEqual(x.application_request(frame(0x7d, [1, 3, 45, 70, 73])).hex(), '0d050300eb')
        self.assertEqual(x.handoff(), 0x52cc)

    def test_each_literal_byte_rejects_when_changed(self):
        for position in range(6):
            first, second = [1, 2, 80, 71, 77], [1, 3, 45, 70, 73]
            if position < 3:
                first[position+2] ^= 1
            else:
                second[position-1] ^= 1
            x = SessionExperiment(self.image)
            x.application_request(frame(0x7d, first))
            x.application_request(frame(0x7d, second))
            self.assertEqual(x.cpu.read(BASE-13810), 0)
            self.assertEqual(x.handoff(), 0x65a0)

    def test_bad_application_checksum_and_truncation(self):
        good = frame(0x7d, [1, 2, 80, 71, 77])
        for raw in (good[:-1], good[:-1]+bytes([good[-1]^1])):
            x = SessionExperiment(self.image)
            self.assertIsNone(x.application_request(raw))
            self.assertEqual(x.cpu.read(BASE-13787), 0)

    def test_wrong_application_subtype_and_length(self):
        for raw in (frame(0x7d, [0, 2, 80, 71, 77]),
                    frame(0x7d, [1, 2, 80, 71, 77, 0]),
                    frame(0x7d, [1, 2]+[0]*16)):
            x = SessionExperiment(self.image)
            self.assertIsNone(x.application_request(raw))
            self.assertEqual(x.cpu.read(BASE-13787), 0)
        self.assertEqual(self.image[0x2903c], 19)

    def test_boot_protocol_requires_programming_mode_flag(self):
        x = SessionExperiment(self.image)
        x.initialize_boot_inputs()
        self.assertIsNone(x.boot_request(frame(0x7e, [1, 2])))

    def test_boot_rx_checksum_truncation_and_subtype_reject(self):
        good = frame(0x7e, [1, 2])
        for raw in (good[:-1], good[:-1]+bytes([good[-1]^1]), frame(0x7e, [3, 2])):
            x = self.boot()
            self.assertIsNone(x.boot_request(raw))
            self.assertEqual(x.cpu.read(BASE+0x1e9), 0)

    def test_challenge_timer_samples_and_zero_parameters(self):
        for timer in (0, 1, 0x1234, 0xffff):
            x = self.boot(timer_sample=timer)
            response = x.boot_request(frame(0x7e, [1, 2]))
            self.assertEqual(response[:4], bytes.fromhex('0e070200'))
            self.assertEqual(int.from_bytes(response[4:6], 'big'), timer or 0x1234)
            self.assertEqual(sum(response) & 255, 0)
            self.assertEqual(x.boot_request(frame(0x7e, [1, 3, 0, 0])).hex(), '0e050300ea')
            self.assertEqual(x.cpu.read(BASE+0x1e9), 1)

    def test_wrong_challenge_reply_latches_error(self):
        x = self.boot()
        x.boot_request(frame(0x7e, [1, 2]))
        self.assertEqual(x.boot_request(frame(0x7e, [1, 3, 0, 1])).hex(), '0e0503f1f9')
        self.assertEqual(x.cpu.read(BASE+0x345), 1)
        response = x.boot_request(frame(0x7e, [1, 11, 0, 0, 0, 255, 255, 255]))
        self.assertEqual(response[3], 255)

    def test_checksum_failure_restores_programming_markers_after_keepalive_window(self):
        x = self.boot()
        x.boot_request(frame(0x7e, [1, 2]))
        x.boot_request(frame(0x7e, [1, 3, 0, 0]))
        # Explicit completed-write input, separately covered by full source replay.
        x.cpu.write(BASE+0x217, 1)
        x.cpu.write(BASE+0x208, 0x6000, 4)
        damaged = bytearray(self.image)
        damaged[0x6000] ^= 1
        backend = ScriptedFlash(bytes(damaged))
        x.cpu.hooks.update(backend.hooks())
        self.assertEqual([x.persistent.words[2], x.persistent.words[66]], [0x96, 0x96])
        self.assertEqual(x.boot_request(frame(0x7e, [1, 9]))[3], 0)
        # Before scheduling, the cleared-marker interval still exists.
        self.assertEqual([x.persistent.words[2], x.persistent.words[66]], [0x96, 0x96])
        x.service()
        self.assertEqual(x.boot_request(frame(0x7e, [1, 10]))[3], 13)
        self.assertEqual([x.persistent.words[2], x.persistent.words[66]], [0x69, 0x69])
        self.assertEqual(x.boot_request(frame(0x7e, [1, 12]))[3], 13)
        self.assertEqual(x.boot_request(frame(0x7e, [1, 13]))[3], 18)
        self.assertEqual(x.cpu.run(0x184, stops=(0x52cc,)), 0x52cc)

    def test_all_session_instruction_bytes_bound_to_image(self):
        functions = session_functions()
        for function in functions.values():
            for row in function['instructions']:
                self.assertEqual(self.image[row['pc']:row['pc']+4].hex(), row['hex'])
        with self.assertRaises(ValueError):
            SessionExperiment(self.image[:-1])
        with self.assertRaises(ValueError):
            tuner_functions(self.source+b'\nraise RuntimeError()')


if __name__ == '__main__':
    unittest.main()
