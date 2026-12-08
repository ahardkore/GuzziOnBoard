"""Original host raw transport and an isolated checked-candidate boundary."""
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from a01_host_transport import BytePipe, VirtualClock, audit, checked_send, transport_methods
from a01_session_replay import frame
from honda_writer_audit import inputs


class HostByteBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source, _ = inputs()

    def link(self, response, *, echo='exact', chunks=(1, 0, 2, 7)):
        ns = transport_methods(self.source)
        pipe = BytePipe(lambda raw: response, echo=echo, chunks=chunks)
        host = SimpleNamespace(dev=pipe)
        host.send = lambda message, ml: ns['send'](host, message, ml)
        return ns, pipe, host

    def test_original_accepts_fragmentation_and_empty_reads(self):
        request, response = frame(0x7e, [1, 2]), frame(0x0e, [2, 0, 0x12, 0x34])
        ns, pipe, host = self.link(response)
        self.assertEqual(bytes(ns['send'](host, request, 1)), response)
        self.assertGreater(pipe.stats['empty_reads'], 0)
        self.assertFalse(pipe.pending)

    def test_original_discards_echo_content_without_validation(self):
        request, response = frame(0x7e, [1, 2]), frame(0x0e, [2, 0, 0x12, 0x34])
        ns, _, host = self.link(response, echo='corrupt')
        self.assertEqual(bytes(ns['send'](host, request, 1)), response)
        ns, pipe, _ = self.link(response, echo='corrupt')
        with self.assertRaisesRegex(ValueError, 'echo differs'):
            checked_send(pipe, ns['time'], request)

    def test_original_accepts_impossible_two_byte_response(self):
        request = frame(0x7e, [1, 2])
        ns, _, host = self.link(b'\x00\x00')
        parsed = ns['send_command'](host, [0x7e], [1, 2], retries=0)
        self.assertEqual(bytes(parsed[0]), b'\x00')
        self.assertEqual(parsed[3], -3)
        ns, pipe, _ = self.link(b'\x00\x00')
        with self.assertRaisesRegex(ValueError, 'minimum extent'):
            checked_send(pipe, ns['time'], request)

    def test_missing_echo_and_truncated_header_or_body_timeout(self):
        request, response = frame(0x7e, [1, 2]), frame(0x0e, [2, 0, 0x12, 0x34])
        for reply, echo in ((response, 'absent'), (b'\x0e', 'exact'), (response[:-1], 'exact'), (None, 'exact')):
            ns, _, host = self.link(reply, echo=echo)
            self.assertIsNone(ns['send'](host, request, 1))
            self.assertLess(ns['time'].now, 0.502)
            ns, pipe, _ = self.link(reply, echo=echo)
            if echo == 'absent':
                # Enough bytes can satisfy echo length but are not the request.
                with self.assertRaisesRegex(ValueError, 'echo differs'):
                    checked_send(pipe, ns['time'], request)
            else:
                self.assertIsNone(checked_send(pipe, ns['time'], request))

    def test_original_retries_timeouts_and_flushes_between_attempts(self):
        ns, pipe, host = self.link(None)
        response = frame(0x0e, [2, 0, 0x12, 0x34])
        pipe.responder = lambda raw: None if pipe.stats['writes'] == 1 else response
        parsed = ns['send_command'](host, [0x7e], [1, 2], retries=2)
        self.assertEqual(bytes(parsed[2]), bytes([2, 0, 0x12, 0x34]))
        self.assertEqual(pipe.stats['writes'], 2)
        self.assertEqual(pipe.stats['flushes'], 2)
        ns, pipe, host = self.link(None)
        with self.assertRaises(ns['MaxRetriesException']):
            ns['send_command'](host, [0x7e], [1, 2], retries=2)
        self.assertEqual(pipe.stats['writes'], 2)

    def test_checked_boundary_valid_responses_bad_checksum_and_short_write(self):
        for kind, response in ((0xfe, frame(0x0e, [0x72])),
                               (0x7d, frame(0x0d, [2, 0])),
                               (0x7e, frame(0x0e, [14]))):
            payload = [0x72] if kind == 0xfe else [1, 14] if kind == 0x7e else [1, 2]
            request = frame(kind, payload)
            ns, pipe, _ = self.link(response)
            self.assertEqual(checked_send(pipe, ns['time'], request), response)
        response = frame(0x0e, [2, 0])
        ns, pipe, _ = self.link(response[:-1]+bytes([response[-1]^1]))
        with self.assertRaisesRegex(ValueError, 'checksum'):
            checked_send(pipe, ns['time'], frame(0x7e, [1, 2]))
        ns, pipe, _ = self.link(response)
        pipe._write = lambda raw: len(raw)-1
        with self.assertRaisesRegex(ValueError, 'incomplete host write'):
            checked_send(pipe, ns['time'], frame(0x7e, [1, 2]))

    def test_command_correlation_and_request_subtype(self):
        request = frame(0x7e, [1, 2])
        unrelated = frame(0x0e, [3, 0])
        ns, _, host = self.link(unrelated)
        parsed = ns['send_command'](host, [0x7e], [1, 2], retries=0)
        self.assertEqual(bytes(parsed[2]), bytes([3, 0]))
        ns, pipe, _ = self.link(unrelated)
        with self.assertRaisesRegex(ValueError, 'command does not match'):
            checked_send(pipe, ns['time'], request)
        for raw in (frame(0xfe, [1, 2]), frame(0x7e, [2, 2]), frame(0x7d, [1])):
            with self.assertRaises(ValueError):
                checked_send(pipe, ns['time'], raw)
        with self.assertRaises(ValueError):
            checked_send(pipe, ns['time'], request, ml=True)

    def test_checked_read_provider_extent_and_policy_bounds(self):
        ns, pipe, _ = self.link(frame(0x0e, [2, 0]))
        pipe._read = lambda count: bytes(count+1)
        with self.assertRaisesRegex(ValueError, 'provider violated'):
            checked_send(pipe, ns['time'], frame(0x7e, [1, 2]))
        for chunks in ((), (True,), (-1,), (4097,)):
            with self.assertRaises(ValueError):
                BytePipe(lambda raw: None, chunks=chunks)
        for step in (True, 0, -1, 2):
            with self.assertRaises(ValueError):
                VirtualClock(step)
        with self.assertRaises(ValueError):
            transport_methods(self.source+b'\n')


class HostFullSourceTests(unittest.TestCase):
    def test_saved_original_raw_transport_through_unified_target(self):
        source, image = inputs()
        saved = json.loads(Path(__file__).with_name('a01-host-transport-evidence.json').read_text())
        self.assertEqual(audit(source, image), saved)
        self.assertEqual(saved['exchanges'], 3098)
        self.assertEqual(saved['pipe']['writes'], 3098)
        self.assertEqual(saved['pipe']['discarded_bytes'], 0)
        self.assertGreater(saved['pipe']['empty_reads'], 0)
        self.assertTrue(saved['output_equals_input'])
        self.assertEqual(saved['last_target_exchange']['reply'], '0e05010fdd')
        self.assertFalse(saved['hardware_access'])
        candidate = json.loads(Path(__file__).with_name('a01-host-checked-evidence.json').read_text())
        self.assertEqual(audit(source, image, checked=True), candidate)
        self.assertEqual(candidate['exchanges'], saved['exchanges'])
        self.assertEqual(candidate['target_events'], saved['target_events'])
        self.assertEqual(candidate['image_sha256'], saved['image_sha256'])
        self.assertTrue(candidate['output_equals_input'])
        self.assertFalse(candidate['raw_serial_method_executed'])
        self.assertEqual(candidate['transport_owner'], 'checked offline candidate')


if __name__ == '__main__':
    unittest.main()
