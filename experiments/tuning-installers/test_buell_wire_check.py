"""Offline framing regression checks; no device access."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from buell_capture_audit import read_artifact
from buell_wire_check import parse_reply, probe, reply, selected_reader

HERE = Path(__file__).resolve().parent


class WireTests(unittest.TestCase):
    def test_pinned_reader_evidence(self):
        manifest = json.loads((HERE/'buell-repo-inputs.json').read_text())
        entry, = [e for e in manifest['artifacts'] if e['path'] == 'ecu/connection.py']
        source = read_artifact(HERE.parents[1]/'_reference/tuning/buell-gap-search/downloads', entry)
        result = probe(source)
        self.assertEqual(result, json.loads((HERE/'buell-wire-evidence.json').read_text()))
        for case in result['cases']:
            self.assertEqual(case['pinned_reader_accepted'], case['case'] != 'nack')
            self.assertEqual(case['checked_parser_accepted'], case['case'] == 'valid')

    def test_all_supported_lengths(self):
        for length in range(17):
            data = bytes(range(length))
            self.assertEqual(parse_reply(reply(data), length), data)

    def test_every_single_bit_mutation_rejected(self):
        original = reply(bytes(range(16)))
        for offset in range(len(original)):
            for bit in range(8):
                changed = bytearray(original)
                changed[offset] ^= 1 << bit
                with self.assertRaises(ValueError):
                    parse_reply(bytes(changed), 16)

    def test_extent_and_length_type(self):
        frame = reply(b'a')
        for invalid in (True, -1, 17, '1', None):
            with self.assertRaises(ValueError):
                parse_reply(frame, invalid)
        for changed in (frame[:-1], frame+b'\0', bytearray(frame)):
            with self.assertRaises(ValueError):
                parse_reply(changed, 1)

    def test_balanced_xor_mutation_is_not_authentication(self):
        frame = bytearray(reply(b'ab'))
        frame[7] ^= 1
        frame[8] ^= 1
        self.assertNotEqual(parse_reply(bytes(frame), 2), b'ab')

    def test_unreviewed_source_never_compiled(self):
        with patch('builtins.compile') as compiler:
            with self.assertRaisesRegex(ValueError, 'Unreviewed'):
                selected_reader(b'raise RuntimeError()')
            compiler.assert_not_called()
