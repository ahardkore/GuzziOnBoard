"""Offline tests: these examples are not ECU captures or hardware validation."""
import unittest

from guzzionboard.protocol.guzzidiag_v061_research import (
    TRACED_LOCAL_IDENTIFIERS,
    container_magic,
    descriptor_value,
    local_identifier_payload,
    mode2_accumulator,
)


class TestGuzziDiagResearch(unittest.TestCase):
    def test_descriptor_payloads_are_not_frames(self):
        for did in TRACED_LOCAL_IDENTIFIERS:
            with self.subTest(did=did):
                self.assertEqual(local_identifier_payload(did), bytes((0x21, did)))
        with self.assertRaises(ValueError):
            local_identifier_payload(0xff)
        for value in (True, 51.0, "33"):
            with self.subTest(value=value), self.assertRaises(TypeError):
                local_identifier_payload(value)

    def test_descriptor_offsets_not_wire_offsets(self):
        descriptor = bytearray(0x1f)
        descriptor[0x1d:0x1f] = b"\x12\x34"
        self.assertEqual(descriptor_value(descriptor), 0x1234)
        descriptor[0x1d:0x1f] = b"\xff\xff"
        self.assertEqual(descriptor_value(descriptor), 0xffff)
        with self.assertRaises(ValueError):
            descriptor_value(bytes(0x1e))

    def test_magic_is_not_whole_container_validation(self):
        self.assertEqual(container_magic(b"1zlp"), "1zlp")
        self.assertEqual(container_magic(b"2zlpremainder"), "2zlp")
        for data in (b"", b"2zl", b"3zlp", b"2ZLP"):
            with self.subTest(data=data), self.assertRaises(ValueError):
                container_magic(data)

    def test_accumulator_is_not_a_checksum_assertion(self):
        self.assertEqual(mode2_accumulator(b"\x21\x97"), 0xc8)
        self.assertEqual(mode2_accumulator(b""), 0x10)
        self.assertEqual(mode2_accumulator(b"\xff\xff"), 0x0e)


if __name__ == "__main__":
    unittest.main()
