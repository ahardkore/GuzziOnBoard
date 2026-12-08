"""Offline stream boundary tests; fault streams do not emulate real controllers."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from buell_image_read import ImageReadError, MAX_IMAGE_BYTES, read_exact_image


class Chunked(io.BytesIO):
    def read(self, size=-1):
        return super().read(min(size, 3))


class Scripted:
    def __init__(self, *results):
        self.results = iter(results)

    def read(self, size):
        result = next(self.results)
        if isinstance(result, Exception):
            raise result
        return result


class ImageReadTests(unittest.TestCase):
    def reject(self, code, stream, size):
        with self.assertRaises(ImageReadError) as caught:
            read_exact_image(stream, size)
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def test_fragmented_reads_are_not_padded(self):
        data = bytes(range(251)) * 20
        stream = Chunked(data)
        self.assertEqual(read_exact_image(stream, len(data)), data)
        self.assertFalse(stream.closed)

    def test_short_read_counterexample(self):
        data = b'ABCDEFGH'
        stream = Chunked(data)
        padded = bytearray(len(data))
        chunk = stream.read(len(data))
        padded[:len(chunk)] = chunk
        self.assertEqual(padded, b'ABC\0\0\0\0\0')
        self.assertNotEqual(padded, data)
        self.assertEqual(read_exact_image(Chunked(data), len(data)), data)

    def test_premature_eof_preserves_count_without_result(self):
        error = self.reject('premature_eof', Chunked(b'abc'), 8)
        self.assertEqual(error.observed, 3)
        self.reject('premature_eof', io.BytesIO(), 1)

    def test_excess_data_is_not_silently_truncated(self):
        stream = io.BytesIO(b'abcdefgh')
        error = self.reject('excess_data', stream, 3)
        self.assertEqual(error.observed, 4)
        self.assertEqual(stream.tell(), 4)

    def test_io_failure_does_not_publish_partial_or_retry(self):
        error = self.reject('read_failed', Scripted(b'a', OSError('fault')), 2)
        self.assertEqual(error.observed, 1)
        self.assertIsInstance(error.__cause__, OSError)

    def test_invalid_producer_results_are_rejected(self):
        for value in (None, 'abc', bytearray(b'a'), b'toolong', 0):
            with self.subTest(value=value):
                self.reject('invalid_read_result', Scripted(value), 2)

    def test_resource_extent_policy(self):
        for size in (True, False, 0, -1, MAX_IMAGE_BYTES + 1, 1.5, '3'):
            with self.subTest(size=size):
                self.reject('invalid_expected_extent', Scripted(), size)
        data = b'\xff' * MAX_IMAGE_BYTES
        self.assertEqual(read_exact_image(io.BytesIO(data), len(data)), data)

    def test_late_error_during_eof_check_is_not_success(self):
        error = self.reject('read_failed', Scripted(b'ab', OSError('late fault')), 2)
        self.assertEqual(error.observed, 2)

    def test_prior_result_is_immutable_and_not_reused(self):
        result = read_exact_image(io.BytesIO(b'ab'), 2)
        self.assertIsInstance(result, bytes)
        self.reject('premature_eof', io.BytesIO(b'x'), 2)
        self.assertEqual(result, b'ab')

    def test_cli_success_and_rejection_do_not_write_image(self):
        script = Path(__file__).with_name('buell_image_read.py')
        with tempfile.TemporaryDirectory() as directory:
            image = Path(directory) / 'synthetic.bin'
            image.write_bytes(b'abcd')
            for size, status, exit_code in ((4, 'complete_offline_extent', 0),
                                            (3, 'rejected', 1), (5, 'rejected', 1)):
                run = subprocess.run([sys.executable, str(script), str(image),
                                      '--expected-size', str(size)], capture_output=True, text=True)
                self.assertEqual(run.returncode, exit_code, run.stderr)
                report = json.loads(run.stdout)
                self.assertEqual(report['status'], status)
                if exit_code == 0:
                    self.assertEqual(report['sha256'], hashlib.sha256(b'abcd').hexdigest())
                    self.assertFalse(report['programming_authorized'])
                    self.assertFalse(report['calibration_integrity_verified'])
            self.assertEqual(list(Path(directory).iterdir()), [image])
            self.assertEqual(image.read_bytes(), b'abcd')
            image.unlink()
            run = subprocess.run([sys.executable, str(script), str(image), '--expected-size', '4'],
                                 capture_output=True, text=True)
            self.assertEqual(run.returncode, 1)
            self.assertEqual(json.loads(run.stdout)['reason'], 'open_or_close_failed')


if __name__ == '__main__':
    unittest.main()
