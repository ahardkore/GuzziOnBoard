"""Raw-signature boundary fixtures and the actual local Rexxer corpus."""
from pathlib import Path
import struct
import unittest

from resource_probe import pe_headers, probe
from vendor_artifacts import reason


class SignatureTests(unittest.TestCase):
    def test_bounded_embedded_signature(self):
        data = bytearray(128)
        data[0:2] = b'MZ'
        struct.pack_into('<I', data, 60, 64)
        data[64:68] = b'PE\0\0'
        self.assertEqual(pe_headers(bytes(data)), [0])
        self.assertEqual(pe_headers(b'prefix' + bytes(data)), [6])

    def test_partial_and_unbounded_candidates_are_not_headers(self):
        for data in (b'', b'MZ', b'MZ' + bytes(62), b'MZ' + bytes(58) + b'\xff' * 4):
            with self.subTest(length=len(data)):
                self.assertEqual(pe_headers(data), [])
        data = bytearray(68)
        data[:2] = b'MZ'
        struct.pack_into('<I', data, 60, 64)
        data[64:] = b'PE\0\0'  # No complete COFF header.
        self.assertEqual(pe_headers(data), [])


@unittest.skipUnless(not reason(), reason() or 'vendor installers present')
class RealResourceTests(unittest.TestCase):
    def test_all_emitted_entries_and_clr_spans_are_accounted_for(self):
        evidence = probe(Path(__file__).resolve().parents[2])
        self.assertEqual(evidence['summary'], {'entries': 39, 'installed_payloads': 28,
                                              'embedded_clr_resources': 93,
                                              'external_clr_resources': 0})
        nested = [e['path'] for e in evidence['entries']
                  if any(offset > 0 for offset in e['raw_pe_header_offsets'])]
        self.assertEqual(nested, ['embedded/uninstaller.exe'])
        for entry in evidence['entries']:
            for resource in entry.get('clr_resources') or []:
                self.assertEqual(resource['storage'], 'embedded')
                self.assertEqual(resource['raw_pe_header_offsets'], [])
                self.assertRegex(resource['sha256'], r'^[0-9a-f]{64}$')


if __name__ == '__main__':
    unittest.main()
