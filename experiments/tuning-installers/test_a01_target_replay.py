import copy
import hashlib
import itertools
import unittest

from a01_target_replay import load_functions, replay
from honda_writer_audit import inputs


class TargetReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.functions = load_functions()

    def run_leaf(self, name, ram, **kwargs):
        kwargs.setdefault('functions', self.functions)
        return replay(name, ram, **kwargs)

    def test_poll_all_flag_bytes(self):
        # All byte values in each gate, with the other gates held permissive.
        for offset in (0x219, 0x1cd, 0x21f):
            for value in range(256):
                ram = {0x671: 5, 0x219: 1, 0x1cd: 0, 0x21f: 1}
                ram[offset] = value
                expected = (0x12 if not ram[0x219] else 1 if ram[0x1cd]
                            else 0xfa if not ram[0x21f] else 0)
                result = self.run_leaf('poll', ram)['ram']
                self.assertEqual(result[0x65e], expected)
                self.assertEqual(result[0x204], 4)

    def test_finalize_all_flag_pairs(self):
        for busy, complete in itertools.product(range(256), repeat=2):
            ram = {0x671: 5, 0x21a: busy, 0x1ea: complete}
            result = self.run_leaf('finalize', ram)['ram']
            expected = 0x0d if busy else 0x0f if complete else 0x12
            self.assertEqual(result[0x65e], expected)
            self.assertEqual(result.get(0x1d5), 1 if expected == 0x0f else None)
            self.assertEqual(result[0x204], 4)

    def test_every_invalid_length(self):
        for name in ('poll', 'finalize', 'verify_start', 'verify_poll', 'commit_start'):
            for length in range(256):
                if length != 5:
                    ram = {0x671: length, 0x65e: 0x99}
                    result = self.run_leaf(name, ram)['ram']
                    self.assertEqual(result[0x66f], 1)
                    self.assertEqual(result[0x65e], 0x99)
                    self.assertNotIn(0x204, result)

    def test_verify_start_all_boolean_gates(self):
        offsets = (0x345, 0x1e9, 0x1ea, 0x217, 0x22c, 0x228, 0x222)
        for values in itertools.product((0, 1, 255), repeat=len(offsets)):
            ram = dict(zip(offsets, values))
            ram[0x671] = 5
            expected = (255 if ram[0x345] else 240 if not ram[0x1e9]
                        else 15 if ram[0x1ea] else 13
                        if not ram[0x217] or ram[0x22c] else 0)
            result = self.run_leaf('verify_start', ram)['ram']
            self.assertEqual(result[0x65e], expected)
            if expected == 0 and not ram[0x228] and not ram[0x222]:
                self.assertEqual(result[0x228], 1)
                self.assertEqual(result[0x201], 0)

    def test_verify_poll_and_commit_start(self):
        for done, failed, busy in itertools.product(range(256), (0, 1, 255), (0, 1)):
            ram = {0x671: 5, 0x222: done, 0x22d: failed, 0x228: busy}
            expected = (13 if failed else 0) if done else (1 if busy else 18)
            self.assertEqual(self.run_leaf('verify_poll', ram)['ram'][0x65e], expected)
        offsets = (0x345, 0x1e9, 0x1ea, 0x222, 0x22d)
        for values in itertools.product((0, 1, 255), repeat=len(offsets)):
            ram = dict(zip(offsets, values))
            ram[0x671] = 5
            expected = (255 if ram[0x345] else 240 if not ram[0x1e9]
                        else 15 if ram[0x1ea] else 0
                        if ram[0x222] and not ram[0x22d] else 13)
            result = self.run_leaf('commit_start', ram)['ram']
            self.assertEqual(result[0x65e], expected)
            self.assertEqual(result.get(0x1d6), 1 if expected == 0 else None)

    def test_fail_closed(self):
        with self.assertRaises(KeyError):
            self.run_leaf('poll', {0x671: 5})
        with self.assertRaises(ValueError):
            self.run_leaf('write_gate', {})
        with self.assertRaises(ValueError):
            self.run_leaf('poll', {0x671: 5}, limit=1)
        functions = copy.deepcopy(load_functions())
        functions['poll']['instructions'][0]['asm'] = 'bl 0x3d28'
        with self.assertRaises(ValueError):
            self.run_leaf('poll', {}, functions=functions)
        functions['poll']['instructions'][0]['asm'] = 'bra 0x3d28'
        with self.assertRaises(ValueError):
            self.run_leaf('poll', {}, functions=functions)

    def test_fixture_bound_to_pinned_input(self):
        _, data = inputs()  # Canonical hash-bound input owner; independent of cwd.
        self.assertEqual(hashlib.sha256(data).hexdigest(),
                         'c0fb37e60fbf38a8479166a5ef9ca0fdcc8b4f7c37de97f9dadaab1db0da0764')
        for function in load_functions().values():
            for row in function['instructions']:
                self.assertEqual(data[row['pc']:row['pc']+4].hex(), row['hex'])


if __name__ == '__main__':
    unittest.main()
